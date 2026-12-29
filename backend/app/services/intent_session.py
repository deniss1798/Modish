"""Intent creation: durable claim, read-only ranking, short publication.

Intent constraints and exclusions retain their own policy; feed rules are not
added here. Edits still use the protected service until separately converted.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select, text as sql_text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker

from ..models import FitProfile, Product, ShoppingIntent, User
from ..schemas.api_product import personal_product_to_api
from ..schemas.shopping_intent import IntentSpec
from . import shopping_intent_service as service
from .activation_service import require_warm_feed
from .intent_eligibility import intent_product_problem
from .intent_outfits import build_intent_outfits, outfit_problem, serialize_outfit
from .product_identity import product_identity_keys
from .profile_repository import ensure_style_profile, ensure_taste_profile
from .recommendation_publication import identity_projection, identity_signature, lock_catalogue, product_evidence
from .recommendation_revision import RecommendationOwnerMissing, RecommendationSnapshotChanged, owner_mutation, profile_input_signature
from .recommendation_budget import begin_ranking, check_ranking_budget, RecommendationRankingTimeout, TIMEOUT_MESSAGE
from .shopping_intent_service import item_results

PENDING_LEASE_SECONDS = 120
CONFLICT_MESSAGE = 'Параметры или каталог изменились во время подбора. Повторите запрос.'
_RETRYABLE_SQLSTATES = {'55P03', '57014', '40001', '40P01'}


@dataclass(frozen=True)
class IntentClaim:
    intent_id: str
    version: int
    generation: int
    claim_id: str


@dataclass(frozen=True)
class IntentAdmission:
    intent_id: str
    claim: IntentClaim | None = None
    response: dict | None = None


@dataclass(frozen=True)
class IntentFinalist:
    product_id: str
    source_id: str | None
    evidence: str
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class IntentProposal:
    claim: IntentClaim
    revision: int
    profile_signature: str
    constraints: str
    finalists: tuple[IntentFinalist, ...]
    stats: tuple[tuple[str, int], ...]
    excluded_ids: tuple[str, ...]
    excluded_identity_signature: str
    outfits: tuple[tuple[tuple[str, str], ...], ...] = ()


def _now():
    return datetime.now(timezone.utc)


def _generation(intent):
    value = (intent.context_json or {}).get(service.GENERATION_KEY)
    return value if isinstance(value, dict) else {}


def _constraints(intent):
    return json.dumps(intent.constraints_json, sort_keys=True, ensure_ascii=True, separators=(',', ':'))


def _result_exclusions(intent):
    context = intent.context_json or {}
    ids = set(context.get('excluded_product_ids', []))
    if (intent.constraints_json or {}).get('intent_type') == 'outfit':
        ids.update((context.get('replacement') or {}).get('excluded_ids', []))
    return tuple(sorted(ids))


def _active(intent):
    if intent is None:
        raise service.IntentError('Запрос не найден', 404)
    if not intent.active or service._utc(intent.expires_at) <= _now():
        raise service.IntentError('Этот запрос завершён. Создайте новый.', 410)


def _same_claim(intent, claim):
    generation = _generation(intent)
    return (intent.version == claim.version and generation.get('intent_version') == claim.version
        and generation.get('state') == 'pending' and generation.get('generation') == claim.generation
        and generation.get('claim_id') == claim.claim_id)


def _initialize(sessions, user_id):
    with sessions() as db:
        user = db.get(User, user_id)
        if user is None:
            raise RecommendationOwnerMissing()
        # Legacy warm admission/history is evaluated outside the owner lock.
        require_warm_feed(db, user)
        ensure_style_profile(db, user_id)
        ensure_taste_profile(db, user_id)
        db.commit()


def _import_look(db, user, intent, source_id):
    """Seed an editable task without mutating the saved or generated look."""
    from ..models import Outfit
    from .catalog.rule_filters import load_rules_by_source_id, product_passes_source_rules
    source = db.get(Outfit, source_id)
    if not source or source.user_id != user.id:
        raise service.IntentError('Образ не найден.', 404)
    spec = (IntentSpec.model_validate(source.intent_constraints_json) if source.intent_constraints_json
            else IntentSpec(intent_type='outfit', occasion=source.style_direction or 'daily'))
    fit = db.scalar(select(FitProfile).where(FitProfile.user_id == user.id))
    products = {slot: db.get(Product, pid) for slot, pid in source.items_json.items()}
    rules = load_rules_by_source_id(db)
    if (any(p is None or not product_passes_source_rules(p, rules) for p in products.values())
            or outfit_problem(products, fit, spec)):
        raise service.IntentError('Цена или наличие изменились. Обновите подборку.', 409)
    intent.constraints_json = spec.model_dump()
    intent.context_json = {'source_outfit_id': source_id}
    row = serialize_outfit(products, fit, spec, intent_id=intent.id, version=1)
    service.remember_results(db, user, intent, spec, fit, [], [row], {})
    db.flush()


def _admit(sessions, user_id, *, text, request_id, saved_product_id=None, source_outfit_id=None):
    with sessions() as db:
        if db.get_bind().dialect.name == 'postgresql':
            db.execute(sql_text("SET LOCAL lock_timeout = '750ms'"))
        with owner_mutation(db, user_id) as mutation:
            user = mutation.owner
            intent = db.scalar(select(ShoppingIntent).where(ShoppingIntent.user_id == user_id,
                ShoppingIntent.request_id == request_id).with_for_update().execution_options(populate_existing=True))
            if intent is None:
                intent = service.create_intent(db, user, text=text, request_id=request_id, now=_now())
                if source_outfit_id:
                    if saved_product_id:
                        raise service.IntentError('Выберите только одну основу образа.')
                    _import_look(db, user, intent, source_outfit_id)
                if saved_product_id:
                    service.anchor_saved_product(db, user, intent, saved_product_id)
            elif (intent.free_text != text.strip()
                  or (intent.context_json or {}).get('saved_product_id') != saved_product_id
                  or (intent.context_json or {}).get('source_outfit_id') != source_outfit_id):
                raise service.IntentError('Ключ запроса уже использован', 409)
            _active(intent)
            context = intent.context_json or {}
            if context.get('result_version') == intent.version and ('product_ids' in context or 'outfits' in context):
                outcome = IntentAdmission(intent.id)
            else:
                spec = IntentSpec.model_validate(intent.constraints_json)
                if db.get_bind().dialect.name == 'postgresql':
                    db.execute(sql_text("SET LOCAL statement_timeout = '2000ms'"))
                if spec.unresolved:
                    # Clarification needs no catalogue search.
                    response = service.intent_response(db, user, intent, remember=True)
                    outcome = IntentAdmission(intent.id, response=response)
                else:
                    previous = _generation(intent)
                    if service.generation_pending(intent):
                        lease = datetime.fromisoformat(previous['lease_until'])
                        if service._utc(lease) > _now():
                            raise service.pending_error()
                    generation = int(previous.get('generation') or 0) + 1
                    claim = IntentClaim(intent.id, intent.version, generation, str(uuid4()))
                    intent.context_json = {**context, service.GENERATION_KEY: {
                        'state': 'pending', 'generation': generation, 'claim_id': claim.claim_id,
                        'intent_version': intent.version,
                        'lease_until': (_now() + timedelta(seconds=PENDING_LEASE_SECONDS)).isoformat()}}
                    intent.updated_at = _now()
                    outcome = IntentAdmission(intent.id, claim)
        db.commit()
        return outcome


def _prepare(sessions, user_id, claim):
    with sessions() as db:
        if db.get_bind().dialect.name == 'postgresql':
            db.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
            db.execute(sql_text('SET TRANSACTION READ ONLY'))
        db.info.update(recommendation_read_only=True, recommendation_as_of=_now())
        begin_ranking(db)
        user = db.get(User, user_id)
        if user is None:
            raise RecommendationOwnerMissing()
        require_warm_feed(db, user)
        intent = db.scalar(select(ShoppingIntent).where(ShoppingIntent.id == claim.intent_id,
            ShoppingIntent.user_id == user_id))
        _active(intent)
        if not _same_claim(intent, claim):
            raise service.IntentError('Запрос уже изменён. Обновите результат.', 409)
        signature = profile_input_signature(db, user_id)
        spec = IntentSpec.model_validate(intent.constraints_json)
        excluded_ids = _result_exclusions(intent)
        excluded_keys = set()
        if excluded_ids:
            with db.execute(identity_projection(excluded_ids)) as identities:
                for row in identities:
                    excluded_keys.update(product_identity_keys(row))
        stats = {}
        finalists, outfits = [], ()
        if spec.intent_type == 'single_item':
            rows = item_results(db, user, spec, excluded_ids=excluded_ids, stats=stats)
            selected = [(row['product']['id'], tuple(row['reasons'])) for row in rows]
        else:
            replacement = (intent.context_json or {}).get('replacement') or {}
            locked = {slot: db.get(Product, pid) for slot, pid in replacement.get('locked', {}).items()}
            rows = [] if any(p is None for p in locked.values()) else build_intent_outfits(
                db, user, spec, intent_id=intent.id, version=intent.version, locked=locked,
                excluded_ids=excluded_ids, stats=stats)
            outfits = tuple(tuple(sorted(row['items'].items())) for row in rows)
            selected = [(pid, ()) for pid in dict.fromkeys(pid for row in rows for pid in row['items'].values())]
        for pid, reasons in selected:
            product = db.get(Product, pid)
            finalists.append(IntentFinalist(product.id, product.source_id, product_evidence(product), reasons))
        check_ranking_budget(db)
        return IntentProposal(claim, user.recommendation_revision, signature, _constraints(intent),
            tuple(finalists), tuple(stats.items()), excluded_ids, identity_signature(excluded_keys), outfits)


def _publish(sessions, user_id, proposal):
    with sessions() as db:
        catalogue = lock_catalogue(db, proposal.finalists, excluded_ids=proposal.excluded_ids,
            excluded_identity_signature=proposal.excluded_identity_signature, include_source_rules=False)
        with owner_mutation(db, user_id) as mutation:
            intent = db.scalar(select(ShoppingIntent).where(ShoppingIntent.id == proposal.claim.intent_id,
                ShoppingIntent.user_id == user_id).with_for_update().execution_options(populate_existing=True))
            _active(intent)
            if not _same_claim(intent, proposal.claim):
                raise service.IntentError('Запрос уже изменён. Обновите результат.', 409)
            if (_constraints(intent) != proposal.constraints or
                    _result_exclusions(intent) != proposal.excluded_ids):
                raise service.IntentError('Запрос уже изменён. Обновите результат.', 409)
            if mutation.owner.recommendation_revision != proposal.revision or profile_input_signature(db, user_id) != proposal.profile_signature:
                raise RecommendationSnapshotChanged()
            spec = IntentSpec.model_validate(intent.constraints_json)
            fit = db.scalar(select(FitProfile).where(FitProfile.user_id == user_id))
            products = []
            for finalist in proposal.finalists:
                product = catalogue.products.get(finalist.product_id)
                if (product is None or catalogue.evidence[product.id] != finalist.evidence
                        or intent_product_problem(product, fit, spec)):
                    raise RecommendationSnapshotChanged()
                if spec.intent_type == 'single_item':
                    products.append({'product': personal_product_to_api(product, fit), 'reasons': list(finalist.reasons)})
            outfits = []
            for items in proposal.outfits:
                group = {slot: catalogue.products[pid] for slot, pid in items}
                if outfit_problem(group, fit, spec):
                    raise RecommendationSnapshotChanged()
                outfits.append(serialize_outfit(group, fit, spec, intent_id=intent.id, version=intent.version))
            service.remember_results(db, mutation.owner, intent, spec, fit, products, outfits, dict(proposal.stats))
            generation = _generation(intent)
            intent.context_json = {**intent.context_json, service.GENERATION_KEY: {
                **generation, 'state': 'ready', 'lease_until': None}}
            intent.updated_at = _now()
            response = service.response_payload(intent, spec, fit, products, outfits)
        db.commit()
        return response


def _release_claim(sessions, user_id, claim):
    """Only the current unfinished claimant may make its lease recoverable."""
    with sessions() as db:
        if db.get_bind().dialect.name == 'postgresql':
            db.execute(sql_text("SET LOCAL lock_timeout = '750ms'"))
            db.execute(sql_text("SET LOCAL statement_timeout = '2000ms'"))
        with owner_mutation(db, user_id):
            intent = db.scalar(select(ShoppingIntent).where(ShoppingIntent.id == claim.intent_id,
                ShoppingIntent.user_id == user_id).with_for_update().execution_options(populate_existing=True))
            if intent is None or not _same_claim(intent, claim):
                return
            intent.context_json = {**intent.context_json, service.GENERATION_KEY: {
                **_generation(intent), 'lease_until': _now().isoformat()}}
        db.commit()


def _replay(sessions, user_id, intent_id):
    with sessions() as db:
        user = db.get(User, user_id)
        if user is None:
            raise RecommendationOwnerMissing()
        require_warm_feed(db, user)
        intent = service.get_intent(db, user, intent_id)
        original = (intent.context_json or {}).get('original_result')
        if original and intent.version > 1:
            # Detached value only. A replay must not roll the current task back.
            from types import SimpleNamespace
            intent = SimpleNamespace(id=intent.id, version=1, free_text=intent.free_text,
                expires_at=intent.expires_at, constraints_json=original['constraints'],
                context_json=original['context'])
        return service.issued_intent_response(db, user, intent)


def build_intent_response(bind, user_id, *, text, request_id, saved_product_id=None, source_outfit_id=None):
    sessions = sessionmaker(bind=bind, autoflush=False, expire_on_commit=False)
    claim, completed = None, False
    try:
        _initialize(sessions, user_id)
        admission = _admit(sessions, user_id, text=text, request_id=request_id,
                           **({'saved_product_id': saved_product_id} if saved_product_id else {}),
                           **({'source_outfit_id': source_outfit_id} if source_outfit_id else {}))
        claim = admission.claim
        if admission.response is not None:
            return admission.response
        if claim is None:
            return _replay(sessions, user_id, admission.intent_id)
        for attempt in range(2):
            preparing = True
            try:
                proposal = _prepare(sessions, user_id, claim)
                preparing = False
                response = _publish(sessions, user_id, proposal)
                completed = True
                return response
            except RecommendationSnapshotChanged:
                pass
            except DBAPIError as error:
                if preparing and getattr(error.orig, 'sqlstate', None) == '57014':
                    raise RecommendationRankingTimeout() from error
                if getattr(error.orig, 'sqlstate', None) not in _RETRYABLE_SQLSTATES:
                    raise
            if attempt == 1:
                raise service.IntentError(CONFLICT_MESSAGE, 409)
    except service.IntentError as error:
        raise HTTPException(status_code=error.status, detail=str(error), headers=error.headers) from error
    except RecommendationOwnerMissing as error:
        raise HTTPException(status_code=401, detail='Войдите снова, чтобы продолжить.') from error
    except RecommendationRankingTimeout as error:
        raise HTTPException(status_code=409, detail=TIMEOUT_MESSAGE) from error
    except DBAPIError as error:
        if getattr(error.orig, 'sqlstate', None) in _RETRYABLE_SQLSTATES:
            raise HTTPException(status_code=409, detail=CONFLICT_MESSAGE) from error
        raise
    finally:
        if claim is not None and not completed:
            try:
                _release_claim(sessions, user_id, claim)
            except (DBAPIError, RecommendationOwnerMissing):
                # A failed cleanup leaves a bounded lease, never another owner.
                pass
