"""Rule-based activation: durable taste learning and honest first 20 cards."""
from __future__ import annotations
from ..money import as_rubles

from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta, timezone
from math import ceil
import heapq
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import String, case, cast, func, or_, select

from ..catalog_normalize import normalize_category, normalize_size_token
from ..models import ActivationSession, ActivationExposure, FitProfile, Product, RecommendationEventV2, StyleProfile, User
from .catalog.rule_filters import load_rules_by_source_id
from .catalog.candidate_scan import iter_size_candidates
from .catalog.size_resolver import may_match_flat_size
from .catalog.stock_freshness import fresh_stock_conditions
from .garment_roles import product_role
from .measurement_sizes import apply_measurements, covered_slots, estimate_reason
from .fit_size_profile import requested_size_for_product
from .product_identity import product_identity_keys

# Keep the original policy/scoring names available to existing callers.
from .activation_policy import (
    STYLES, STYLE_LABELS, CATEGORIES, SEGMENT_BUDGETS, EXCLUDED_SOURCES,
    features, confirmed_size, product_ok, activation_ceiling,
)
from .profile_repository import load_preferences as _preferences
from .personalization_scoring import AffinityScorer, affinity_score as _affinity, load_ranking_seen_counts
from .recommendation_revision import profile_input_writer, accept_personal_change, owner_mutation
from .recommendation_budget import check_ranking_budget
from .outfit_policy import MAX_RECOMMENDED_OUTFITS, EMPTY_OUTFITS_MESSAGE
from .affordable_candidates import AffordableCandidates
from .recommendation_capabilities import recommendation_features

CLOTHING_CHOICES = ['XXS', 'XS', 'S', 'M', 'L', 'XL', 'XXL', 'XXXL',
                    *(str(n) for n in range(38, 63, 2))]
SHOE_CHOICES = [f'{n / 2:g}' for n in range(68, 95)]

MIN_SWIPES = 15
SWIPE_TARGET = 20


def rated_count(session):
    return sum(r in {'like', 'dislike'} for r in (session.swipes_json or {}).values())


def can_complete(session):
    return rated_count(session) >= MIN_SWIPES and 'like' in (session.swipes_json or {}).values()


def lock_user(db, user):
    db.execute(select(User.id).where(User.id == user.id).with_for_update()).scalar_one()


def legacy_has_taste(db, user, profile=None):
    profile = profile or db.scalar(select(StyleProfile).where(StyleProfile.user_id == user.id))
    if not profile or not profile.completed_at:
        return False
    count = db.scalar(select(func.count(func.distinct(RecommendationEventV2.product_id))).where(
        RecommendationEventV2.user_id == user.id,
        RecommendationEventV2.event_type.in_(['like', 'save', 'dislike', 'skip']),
    )) or 0
    return count >= MIN_SWIPES


def require_warm_feed(db, user):
    from .fit_size_profile import missing_fit_requirements
    fit = db.scalar(select(FitProfile).where(FitProfile.user_id == user.id))
    if missing_fit_requirements(fit):
        raise HTTPException(status_code=409, detail='Подтвердите рост и размеры в профиле. Ваши предпочтения сохранены.')
    session = db.get(ActivationSession, user.id)
    if (session and session.completed_at) or (not session and legacy_has_taste(db, user)):
        return session
    raise HTTPException(status_code=409, detail='Сначала настройте стиль и оцените хотя бы 15 вещей в Style Swipe.')


def _required_roles_available(db, *, required_roles, conditions, hidden, hidden_keys,
                              fit, session, rules, filters, context):
    """Prove mandatory-role absence before loading/ranking other garments.

    This probe never selects candidates or changes identity order. A positive
    result continues through the original full-catalog ranking; no capped or
    approximate category query may establish that a role is unavailable.
    """
    query = select(Product.id, Product.title, Product.category, Product.category_name,
                   Product.subcategory, Product.source, Product.brand, Product.external_id, Product.available_sizes).where(*conditions)
    if hidden:
        query = query.where(Product.id.notin_(hidden))
    loaded = {value.id: value for value in db.identity_map.values()
              if isinstance(value, Product)}

    def role_available(role):
        pending = []

        def admitted_batch():
            with db.scalars(select(Product).where(*conditions, Product.id.in_(pending))) as products:
                for product in products:
                    # Recheck classification on the full read: catalog updates
                    # between projections cannot fill a wrong role.
                    if product_role(product) != role or hidden_keys & product_identity_keys(product):
                        continue
                    if not product_ok(product, fit, session, rules=rules):
                        continue
                    if filters and filters.active and not filters.matches(product):
                        continue
                    if context is not None and not context.allows(product):
                        continue
                    return True
            return False

        with db.execute(query.execution_options(yield_per=500)) as role_rows:
            for row in role_rows:
                check_ranking_budget(db)
                evidence = loaded.get(row.id, row)
                if product_role(evidence) != role:
                    continue
                requested, system = requested_size_for_product(fit, evidence)
                if not may_match_flat_size(evidence, requested, requested_system=system):
                    continue
                pending.append(row.id)
                if len(pending) >= 200:
                    if admitted_batch():
                        return True
                    pending.clear()
            return bool(pending) and admitted_batch()

    # Shoes are shared by current outfit templates. Even when a scenario also
    # requires top/bottom, missing footwear must not load full clothing rows.
    return all(role_available(role) for role in sorted(set(required_roles),
        key=lambda role: (role != 'shoes', role)))


def candidate_pool(db, user, session, *, exclude_ids=(), restrict_categories=False, filters=None,
                   context=None, taste_features=None, scorer=None, preferences=None, source=None,
                   required_roles=(), outfit_scenario=None, outfit_evaluations=None,
                   outfit_excluded_keys=(), taste_only=False, diagnostics=None):
    """Full-catalog queries per category; no fresh-item cutoff or embeddings."""
    profile, fit, taste = preferences or _preferences(db, user)
    from .mie_scoring import load_user_taste_feature_map
    from .user_twin_service import DNA_TASTE_DIMENSIONS
    if taste_features is None:
        taste_features = load_user_taste_feature_map(db, user_id=user.id)
    semantic_ranking = any(kind in DNA_TASTE_DIMENSIONS for kind, _ in taste_features)
    if not fit or not fit.budget_max:
        return []
    seen_counts = load_ranking_seen_counts(db, user_id=user.id,
        as_of=db.info.get('recommendation_as_of') or datetime.now(timezone.utc)) if scorer is None or not scorer.seen_counts_loaded else None
    if scorer is None:
        scorer = AffinityScorer(profile, taste, fit=fit, seen_counts=seen_counts,
            taste_features=taste_features, context=context)
    else:
        # Outfit/feed callers share this scorer with their later composition.
        # Bind actual Fit and action history before its first candidate score.
        scorer.bind_admission_context(fit=fit, seen_counts=seen_counts)
    # With autoflush disabled, full ORM reads retain pending product changes
    # that a thin database projection cannot see. Preserve that existing path
    # instead of making an absence claim from stale role/identity fields.
    probe_roles = required_roles if not any(isinstance(row, Product) for row in db.dirty) else ()
    rules = load_rules_by_source_id(db)
    hidden = set(map(str, exclude_ids))
    hidden.update(pid for pid, reaction in (session.swipes_json or {}).items() if reaction in {'dislike', 'unavailable'})
    keys = set(outfit_excluded_keys) if outfit_scenario is not None else set()
    if hidden:
        # A mandatory-role probe needs only identity fields of rejected items;
        # do not materialize unrelated clothing merely to exclude its aliases.
        identity_query = (select(Product.id, Product.original_url, Product.source, Product.group_id,
                                 Product.vendor_code, Product.image_url) if probe_roles else select(Product))
        hidden_rows = db.execute(identity_query.where(Product.id.in_(hidden)))
        for product in (hidden_rows if probe_roles else hidden_rows.scalars()):
            keys.update(product_identity_keys(product))
    interests = {normalize_category(str(c)) for c in (fit.interest_categories or [])}
    interests.update(normalize_category(str(c)) for c in (taste.liked_categories or []))
    interests.update(normalize_category(str(c)) for c, value in (taste.category_weights or {}).items() if float(value) > 0)
    # An explicit category expresses current intent. Learned interests rank the
    # selection, but must not veto a request to explore shoes or outerwear.
    restrict_categories = restrict_categories and not (filters and filters.categories)
    # A previously unavailable category (notably footwear) cannot have accrued
    # likes yet. Only the chosen source/slot may supplement learned interests.
    from .shop_sizes import selected_label, shop_choices
    allow_shop = bool(restrict_categories and not fit.interest_categories and (shop_choices(fit) or covered_slots(fit)))
    wanted = set(profile.style_preferences or []) | set(taste.liked_styles or [])
    style_conditions = [cast(Product.style_tags, String).ilike(f'%"{s}"%') for s in sorted(wanted & STYLES)]
    style_match = or_(*style_conditions) if style_conditions else Product.id.is_(None)
    # Rank the SQL pool by learned signals BEFORE taking each category's 50
    # candidates; otherwise liked brands/colors beyond that cutoff never enter.
    affinity_order = case((style_match, .35), else_=0.0)
    for kind, column, scale in [('style', Product.style_tags, .22), ('color', Product.colors, .08), ('brand', Product.brand, .05)]:
        weights = getattr(taste, f'{kind}_weights') or {}
        for value, weight in sorted(weights.items(), key=lambda pair: abs(float(pair[1])), reverse=True)[:30]:
            condition = func.lower(column) == str(value).lower() if kind == 'brand' else cast(column, String).ilike(f'%"{value}"%')
            affinity_order += case((condition, scale * max(-1., min(1., float(weight) / 6))), else_=0.0)
    # Popularity is scoped to women and the same price segment by the outer query.
    popularity_at = db.info.get('recommendation_as_of') or datetime.now(timezone.utc)
    popularity = select(RecommendationEventV2.product_id.label('pid'), func.count().label('n')).where(
        RecommendationEventV2.event_type.in_(['like', 'save']),
        RecommendationEventV2.created_at.between(popularity_at - timedelta(days=60), popularity_at),
    ).group_by(RecommendationEventV2.product_id).subquery()
    # Legacy feeds store merchant category paths, not just canonical labels.
    # Resolve the small category vocabulary first, without a recency cutoff.
    stable_conditions = [
        Product.is_deleted_from_feed == 0,
        Product.is_active == 1, Product.is_available == 1,
        Product.gender_target == fit.gender_target,
        Product.price.between(300, activation_ceiling(fit, taste_only=taste_only)),
        func.lower(Product.source).notin_(EXCLUDED_SOURCES),
    ]
    if source:
        stable_conditions.append(Product.source == source)
    if filters and filters.active:
        stable_conditions.extend(filters.sql_conditions())
        if diagnostics is not None:
            diagnostics.price_conflict = (
                (filters.min_price or 0) > activation_ceiling(fit, taste_only=taste_only)
                or (filters.max_price is not None and filters.max_price < 300))
    base_conditions = [*fresh_stock_conditions(), *stable_conditions]
    if probe_roles and not _required_roles_available(db, required_roles=probe_roles,
            conditions=base_conditions, hidden=hidden, hidden_keys=keys, fit=fit, session=session,
            rules=rules, filters=filters, context=context):
        return []
    from .catalog.stock_freshness import availability_snapshot
    from .wow_candidate_replay import candidate_replay_plan, capture_candidate_replay, finish_candidate_replay
    replay, capture = candidate_replay_plan(db, user, scenario=outfit_scenario,
        context=context, hidden=hidden, keys=keys, stable_conditions=stable_conditions,
        restrict_categories=restrict_categories, filters=filters, source=source,
        required_roles=required_roles, scorer=scorer)
    cohort = replay if replay is not None else capture[1] if capture is not None else None
    vocabulary = ([] if replay is not None else
        db.execute(select(Product.category, Product.category_name).where(*base_conditions).distinct()).all())
    category_values = {category: (set(), set()) for category in CATEGORIES}
    for raw_category, raw_name in vocabulary:
        for i, raw in enumerate((raw_category, raw_name)):
            normalized = normalize_category(raw)
            if raw and normalized in category_values:
                category_values[normalized][i].add(raw)
    pool = []
    finalist_scores = {}
    for category in CATEGORIES:
        if restrict_categories and not allow_shop and category not in interests:
            continue
        if replay is None and not any(category_values[category]):
            continue
        conditions = [*base_conditions,
                      or_(Product.category.in_(category_values[category][0]), Product.category_name.in_(category_values[category][1]))]
        if hidden: conditions.append(Product.id.notin_(hidden))
        query = select(Product).outerjoin(popularity, Product.id == popularity.c.pid).where(*conditions).order_by(
            affinity_order.desc(), func.coalesce(popularity.c.n, 0).desc(), Product.id)
        taken = 0
        best = []
        affordable = AffordableCandidates(limit=50) if outfit_scenario is not None else None
        # Close the thin cursor even when the nonsemantic category is full.
        if replay is not None:
            candidates = (product for product in replay.rows.get(category, ()))
        elif (outfit_scenario and db.info.get('recommendation_read_only') and diagnostics is None
              and db.get_bind().dialect.name == 'postgresql' and not db.dirty):
            from .catalog.candidate_scan import ordered_outfit_candidates
            candidates = ordered_outfit_candidates(db, select(Product).where(*conditions), query, fit)
        else:
            candidates = iter_size_candidates(db, query, fit, diagnostics=diagnostics)
        with closing(candidates) as candidates:
            for product in candidates:
                check_ranking_budget(db)
                if product.id in hidden: continue
                if outfit_scenario and diagnostics is None and product_role(product) == 'outerwear':
                    continue
                if replay is not None:
                    # Same owner, inputs and read-only transaction. Stock can
                    # expire between batches. Publication rechecks finalists.
                    if not availability_snapshot(product).available:
                        continue
                elif not product_ok(product, fit, session, rules=rules, taste_only=taste_only,
                                    diagnostics=diagnostics):
                    continue
                if capture is not None:
                    capture_candidate_replay(db, capture, category, product)
                if restrict_categories and not (features(product)['category'] & interests):
                    label = selected_label(fit, product, product_role(product)) if allow_shop else None
                    if not label or requested_size_for_product(fit, product)[0] != label:
                        continue
                if filters and filters.active and not filters.matches(product):
                    if diagnostics is not None:
                        diagnostics.filters_rejected = True
                    continue
                if context is not None and not context.allows(product):
                    if diagnostics is not None:
                        diagnostics.context_rejected = True
                    continue
                if outfit_scenario is not None:
                    from .outfit_quality import scenario_product_ok
                    if (product_role(product) not in {'top', 'bottom', 'one_piece', 'shoes'}
                            or not scenario_product_ok(product, outfit_scenario)):
                        continue
                # Rejected garments never reserve an identity. Avoid URL/image
                # normalization until all admission gates have passed.
                identity = cohort.identities.get(product.id) if cohort is not None else None
                if identity is None:
                    identity = product_identity_keys(product)
                    if cohort is not None and not cohort.overflow:
                        cohort.identities[product.id] = identity
                if keys & identity:
                    if diagnostics is not None:
                        diagnostics.duplicate = True
                    continue
                keys.update(identity)
                if semantic_ranking or context is not None or affordable is not None:
                    # Score before the category cutoff. A matching fabric/fit beyond
                    # the first 50 IDs must be able to enter the candidate pool.
                    if affordable is not None:
                        evaluation = (replay.evaluations.get((context, product.id)) if replay is not None else None)
                        if evaluation is None:
                            if cohort is not None and not cohort.overflow:
                                evaluation = scorer.evaluate(product, feature_cache=cohort.features)
                            else:
                                evaluation = scorer.evaluate(product)
                        if capture is not None and not capture[1].overflow:
                            capture[1].evaluations[context, product.id] = evaluation
                        if replay is not None:
                            replay.evaluations[context, product.id] = evaluation
                        affordable.add((product, evaluation), key=product.id,
                            score=evaluation.affinity, price=as_rubles(product.price))
                    else:
                        entry = (scorer.score(product), product.id, product)
                        if len(best) < 50: heapq.heappush(best, entry)
                        elif entry[:2] > best[0][:2]: heapq.heapreplace(best, entry)
                else:
                    pool.append(product)
                taken += 1
                if taken >= 50 and not (semantic_ranking or context is not None or affordable is not None): break
        for score, _, value in affordable.ranked() if affordable is not None else best:
            if affordable is not None:
                product, evaluation = value
                if outfit_evaluations is not None:
                    outfit_evaluations[product] = evaluation
            else:
                product = value
            pool.append(product)
            finalist_scores[product] = score
    # At most 50 finalists per category; do not reparse early winners after
    # the request's bounded scorer cache has evicted them during the full scan.
    pool.sort(key=lambda p: (-finalist_scores[p] if p in finalist_scores else -scorer.score(p), p.id))
    finish_candidate_replay(db, capture)
    return pool


def _sequence_capacity(capacities, *, last_category=None, last_run=0):
    """Maximum suffix length with at most two consecutive cards of a category.

    Other categories provide separators, each allowing two more cards of a
    dominant category. An existing tail consumes part of its first slot.
    """
    total = sum(capacities.values())
    maximum = total
    for category, count in capacities.items():
        slots = 2 * (total - count + 1) - (last_run if category == last_category else 0)
        maximum = min(maximum, total - max(0, count - slots))
    return maximum


def diverse_products(products, limit, *, exploration=False, allow_category_fallback=False,
                     exploration_offset=0, selection_sources=None, policy=None):
    remaining = list(products)
    result = []
    categories, brands = Counter(), Counter()
    category_cap = max(3, ceil(limit / 4))
    remaining_categories = Counter(normalize_category(p.category or '') for p in remaining)
    capacities = {category: min(count, category_cap) for category, count in remaining_categories.items()}
    target = limit if allow_category_fallback else min(limit, _sequence_capacity(capacities))
    brand_cap = max(4, ceil(limit / 3), ceil(limit / max(1, len({p.brand for p in products}))))
    while remaining and len(result) < target:
        # Every fifth card comes from a softer-ranked alternative in the same
        # allowed categories. Quality constraints have already been applied.
        indexes = list(range(len(remaining)))
        explore = exploration and (exploration_offset + len(result)) % 5 == 4
        midpoint = len(indexes)//2
        if policy is not None:
            indexes, labels, preferred = policy.order(remaining, exploration_offset + len(result), result)
        elif explore:
            indexes = indexes[midpoint:] + indexes[:midpoint]
        # Prefer another merchant among nearby qualified candidates, without
        # crossing the exploration boundary or making a seller mandatory.
        if len(result) >= 2:
            def seller(p):
                return getattr(p, 'source_id', None) or getattr(p, 'source', None)
            last = seller(result[-1])
            if last and last == seller(result[-2]):
                end = min(8, (preferred or len(indexes)) if policy else
                          (len(indexes) - midpoint if explore else len(indexes)))
                indexes[:end] = sorted(indexes[:end], key=lambda i: seller(remaining[i]) in (None, last))
        chosen = None
        # Brand variety is a preference, not an availability constraint. A
        # dominant affordable brand must not strand onboarding below 15 cards
        # when enough size/budget-qualified garments exist in other categories.
        constraints = [(True, True), (True, False)]
        if allow_category_fallback:
            # A filtered category may legitimately fill the whole page. Prefer
            # variety while possible, then fill from the already eligible pool.
            constraints += [(False, True), (False, False)]
        for enforce_category_cap, enforce_brand_cap in constraints:
            for i in indexes:
                p = remaining[i]; cat = normalize_category(p.category or '')
                if enforce_category_cap and categories[cat] >= category_cap: continue
                if enforce_brand_cap and brands[p.brand] >= brand_cap: continue
                if enforce_category_cap and len(result) >= 2 and all(normalize_category(q.category or '') == cat for q in result[-2:]): continue
                if enforce_category_cap and not allow_category_fallback:
                    # Do not spend the last separator while a complete diverse
                    # slate is still possible. This retains both existing caps;
                    # a genuinely sparse pool keeps its achievable short page.
                    after = {category: min(count - int(category == cat),
                        category_cap - categories[category] - int(category == cat))
                        for category, count in remaining_categories.items()}
                    tail = 2 if result and normalize_category(result[-1].category or '') == cat else 1
                    if _sequence_capacity(after, last_category=cat, last_run=tail) < target - len(result) - 1:
                        continue
                chosen = i; break
            if chosen is not None: break
        if chosen is None: break
        if selection_sources is not None:
            # A sparse/diversity-constrained pool may only offer its strongest
            # remaining choice. Do not label that fallback as softer discovery.
            selection_sources[remaining[chosen].id] = (
                labels.get(chosen, 'taste_match') if policy else
                'soft_exploration' if explore and len(remaining) > 1 and chosen >= midpoint else 'taste_match')
        p = remaining.pop(chosen)
        cat = normalize_category(p.category or '')
        remaining_categories[cat] -= 1
        result.append(p); categories[cat] += 1; brands[p.brand] += 1
    return result


@profile_input_writer('user')
def configure(db, user, *, age_group, clothing_size, shoe_size, styles, price_segment,
              clothing_size_system=None, shoe_size_system=None, height=None, sizes=None, gender_target=None, shop_sizes=None, body_measurements=None):
    from .onboarding_service import apply_step1, apply_step3
    if gender_target not in {'menswear', 'womenswear', 'unisex'}:
        raise HTTPException(status_code=400, detail='Явно выберите гардероб.')
    if gender_target != 'womenswear':
        raise HTTPException(status_code=400, detail='Новый подбор пока доступен для женского гардероба.')
    lock_user(db, user)
    profile, fit, taste = _preferences(db, user)
    styles = list(dict.fromkeys(styles))
    if len(styles) not in (2, 3) or not set(styles) <= STYLES:
        raise HTTPException(status_code=400, detail='Выберите два или три стиля.')
    if price_segment not in SEGMENT_BUDGETS:
        raise HTTPException(status_code=400, detail='Выберите бюджет: economy, mass или mid.')
    if age_group not in {'18-24', '25-34', '35-44', '45+'}:
        raise HTTPException(status_code=400, detail='Укажите возрастную группу.')
    size = normalize_size_token(clothing_size)
    shoe = normalize_size_token(shoe_size).replace(',', '.')
    from types import SimpleNamespace
    measurements = {**(getattr(fit, 'body_measurements_json', None) or {}), **(body_measurements or {})}
    covered = covered_slots(SimpleNamespace(gender_target=gender_target, body_measurements_json=measurements))
    if ((size not in CLOTHING_CHOICES and (size or not {'top', 'bottom'} <= covered))
            or (shoe not in SHOE_CHOICES and (shoe or 'shoes' not in covered))):
        if measurements and (not size or not shoe):
            raise HTTPException(status_code=400, detail='Недостаточно данных для подбора по меркам.')
        raise HTTPException(status_code=400, detail='Укажите размер одежды и обуви.')
    session = db.get(ActivationSession, user.id)
    if session and session.completed_at:
        raise HTTPException(status_code=409, detail='Первая настройка завершена. Измените параметры в профиле.')
    if session is None:
        session = ActivationSession(user_id=user.id)
        db.add(session)
    # Changed preferences invalidate the deck; reactions still inform the taste
    # model, but the new configuration needs its own reviewed selection.
    systems={'clothing_size_system':clothing_size_system,'shoe_size_system':shoe_size_system}
    same = (fit is not None and fit.gender_target == gender_target and fit.clothing_size == size and session.shoe_size == shoe
            and all((fit.style_constraints or {}).get(k)==v for k,v in systems.items())
            and set(profile.style_preferences or []) == set(styles) and profile.price_segment == price_segment)
    apply_step1(db, user=user, profile=profile, gender=gender_target, age_group=age_group)
    apply_step3(db, user=user, profile=profile, style_preferences=styles, price_segment=price_segment)
    fit = db.scalar(select(FitProfile).where(FitProfile.user_id == user.id))
    fit.clothing_size = size
    from .fit_size_profile import submitted_sizes, update_size_profile
    update_size_profile(fit, sizes=submitted_sizes(clothing_size=size, clothing_system=clothing_size_system,
        shoe_size=shoe, shoe_system=shoe_size_system, overrides=sizes), height_confirmed=height is not None)
    if height is not None:
        fit.height_cm = height
        user.height_cm = height
    constraints = {**(fit.style_constraints or {}), **systems}
    measurements_changed = apply_measurements(fit, body_measurements)
    if measurements_changed:
        constraints.pop('shop_sizes', None)
        session.swipe_product_ids = list((session.swipes_json or {}).keys())
    if shop_sizes is not None and constraints.get('shop_sizes', {}) != shop_sizes:
        if shop_sizes:
            constraints['shop_sizes'] = shop_sizes
        else:
            constraints.pop('shop_sizes', None)
        # Rebuild the remaining deck while retaining already rated identities.
        session.swipe_product_ids = list((session.swipes_json or {}).keys())
    fit.style_constraints = constraints
    # Old onboarding inferred categories from tags. The first feed must use
    # categories the person actually liked, then explicit profile interests.
    fit.interest_categories = []
    session.shoe_size = shoe
    if not same:
        session.swipe_product_ids = []
        session.swipes_json = {}
    session.updated_at = datetime.now(timezone.utc)
    db.flush()
    return session


def _require_activation_gender(fit):
    if not fit or fit.gender_target != 'womenswear':
        raise HTTPException(status_code=409, detail='Явно выберите женский гардероб в настройках.')


def swipe_card(product, fit, *, taste_only):
    from ..schemas.api_product import personal_product_to_api
    item = personal_product_to_api(product, fit)
    if taste_only and as_rubles(product.price) > as_rubles(fit.budget_max):
        item['above_budget'] = True
    return item


def swipe_deck(db, user, session, *, read_only=False, taste_only=False):
    if not read_only:
        lock_user(db, user)
    profile, fit, _ = _preferences(db, user)
    _require_activation_gender(fit)
    rules = load_rules_by_source_id(db)
    ids = list(session.swipe_product_ids or [])
    rated = session.swipes_json or {}
    products = {p.id: p for p in db.scalars(select(Product).where(Product.id.in_(ids)))} if ids else {}
    seen = set().union(*(product_identity_keys(products[pid]) for pid in rated if pid in products))
    remaining = []
    for pid in ids:
        product = products.get(pid)
        if pid in rated or product is None or not product_ok(product, fit, session, rules=rules, taste_only=taste_only):
            continue
        keys = product_identity_keys(product)
        if keys & seen:
            continue
        remaining.append(product)
        seen.update(keys)
    count = rated_count(session)
    target = 30 if count >= MIN_SWIPES and not can_complete(session) else SWIPE_TARGET
    need = max(0, target - count - len(remaining))
    if need:
        pool = candidate_pool(db, user, session, exclude_ids=ids, taste_only=taste_only)
        extra = diverse_products(pool, need, exploration=taste_only, exploration_offset=count + len(remaining))
        remaining.extend(extra)
        ids = ids + [p.id for p in extra]
    if read_only:
        db.info['prepared_swipe_product_ids'] = tuple(ids)
    else:
        session.swipe_product_ids = ids
    return {'products': [swipe_card(p, fit, taste_only=taste_only) for p in remaining], 'rated': count, 'target': target,
            'minimum': MIN_SWIPES, 'can_continue': can_complete(session)}


@profile_input_writer('user')
def swipe_feedback(db, user, session, product_id, reaction, *, taste_only=False):
    from ..schemas.product_event import EventRequest
    from .product_event_service import record_product_event
    lock_user(db, user)
    fit = db.scalar(select(FitProfile).where(FitProfile.user_id == user.id))
    _require_activation_gender(fit)
    if session.completed_at:
        raise HTTPException(status_code=409, detail='Настройка вкуса уже завершена.')
    if reaction not in {'like', 'dislike', 'unavailable'} or product_id not in (session.swipe_product_ids or []):
        raise HTTPException(status_code=400, detail='Оцените вещь из текущей подборки Style Swipe.')
    ratings = dict(session.swipes_json or {})
    accepted = {}
    if product_id not in ratings:
        if reaction != 'unavailable':
            product = db.get(Product, product_id)
            if product is None or not product_ok(product, fit, session, rules=load_rules_by_source_id(db), taste_only=taste_only):
                raise HTTPException(status_code=409, detail='Карточка больше не подходит вашим параметрам. Обновите подборку.')
            accepted = record_product_event(db, user, EventRequest(product_id=product_id, event_type=reaction,
                meta={'surface':'style_swipe', 'activation_version':1}), commit=False, taste_only=taste_only)
        ratings[product_id] = reaction
        session.swipes_json = ratings
        session.updated_at = datetime.now(timezone.utc)
        db.flush()
    count = rated_count(session)
    return {'rated': count, 'minimum': MIN_SWIPES, 'target': SWIPE_TARGET, 'can_continue': can_complete(session),
            **({'undo_id': accepted['undo_id']} if 'undo_id' in accepted else {})}


def _matched_confirmed_size(product, fit):
    """Return exact available merchant evidence for this garment's Fit slot."""
    from .fit_size_profile import requested_size_for_product
    from .catalog.size_resolver import resolve_size, resolve_product_sizes
    from .catalog.stock_freshness import availability_snapshot
    from .personal_size_gate import evaluate_personal_size
    if product is None:
        return None
    if not evaluate_personal_size(product, fit).eligible:
        return None
    requested, system = requested_size_for_product(fit, product)
    if not requested:
        return None
    wanted = resolve_size(requested, size_system=system,
        category=product.category or product.category_name or '')
    if not wanted.known:
        return None
    if not availability_snapshot(product).available:
        return None
    return next((size for size in resolve_product_sizes(product)
        if size.known and size.availability == 'available'
        and size.normalized_size == wanted.normalized_size
        and size.size_system == wanted.size_system), None)


def reasons_for(product, profile, fit, taste, session):
    f = features(product)
    matches = sorted(f['style'] & set(getattr(profile, 'style_preferences', None) or []))
    reason = STYLE_LABELS[matches[0]] + ' — вы выбрали этот стиль' if matches else ''
    category = normalize_category(product.category)
    if not reason and category in f['category'] and float(
            (getattr(taste, 'category_weights', None) or {}).get(category, 0)) > 0:
        reason = f'Вам нравились вещи из категории «{category.replace("_", " ")}»'
    facts = []
    matched = _matched_confirmed_size(product, fit)
    size, system = requested_size_for_product(fit, product)
    estimated = estimate_reason(fit, product)
    if estimated and confirmed_size(product, fit, session):
        facts.append(estimated)
    elif system == 'SHOP' and confirmed_size(product, fit, session):
        facts.append(f'Маркировка магазина {size.replace(".", ",")}')
    elif matched is not None:
        facts.append(f'Ваш размер {matched.normalized_size}' if matched.size_system in {'LETTER', 'WAIST'}
                     else f'Есть размер {matched.normalized_size} {matched.size_system}')
    maximum = getattr(fit, 'budget_max', None)
    if maximum and 0 < as_rubles(product.price) <= as_rubles(maximum):
        facts.append(f'в бюджете до {maximum} ₽')
    return ([reason] if reason else []) + ([' · '.join(facts)] if facts else [])


def _wow_explanation(products, profile, fit):
    """Describe current slot evidence; never reuse general legacy sizes."""
    styles = set().union(*(features(p)['style'] for p in products if p is not None))
    matches = styles & set(getattr(profile, 'style_preferences', None) or [])
    parts = [STYLE_LABELS[sorted(matches)[0]]] if matches else []
    maximum = getattr(fit, 'budget_max', None)
    if products and all(p is not None for p in products) and maximum:
        total = sum((as_rubles(p.price) for p in products), as_rubles(0))
        if 0 < total <= as_rubles(maximum):
            parts.append(f'до {maximum} ₽')
    if any(p is not None and estimate_reason(fit, p) for p in products):
        parts.append('Размеры подобраны по меркам, посадка может отличаться')
    elif products and all(_matched_confirmed_size(p, fit) is not None for p in products):
        parts.append('Размеры указаны в наличии')
    return ' · '.join(parts)


def personalized_feed(db, user, session, *, limit=20, exclude_ids=(), filters=None, source=None,
                      scenario='daily', context=None, publish=True, diagnostics=None):
    from .recommendation_engine import ScoredProduct
    profile, fit, taste = _preferences(db, user)
    from .mie_scoring import load_user_taste_feature_map
    from .recommendation_context import context_for
    context = context or (context_for(scenario) if scenario != 'daily' else None)
    from .recommendation_config import feed_experiments
    from .mie_policy import AdaptiveWeights, SlatePolicy, apply_rarity_delta, evidence, recent_evidence
    from .mie_scoring import profile_confidence
    flags = feed_experiments()
    taste_features = load_user_taste_feature_map(db, user_id=user.id)
    policy = signal = provider = None
    if flags:
        now = db.info.get('recommendation_as_of') or datetime.now(timezone.utc)
        history = (recent_evidence(db, user.id, now) if flags - {'cold_start'} else [])
        if 'inverse_popularity' in flags:
            apply_rarity_delta(taste_features, history, now)
        signal = evidence(history, profile_confidence(taste_features), now)
        if 'adaptive_ranking' in flags:
            provider = AdaptiveWeights()
        if 'adaptive_exploration' in flags:
            styles = set(profile.style_preferences or ())
            styles.update(value for (kind, value), (pref, conf) in taste_features.items()
                          if kind == 'style' and pref > 0 and conf >= .25)
            policy = SlatePolicy(signal, frozenset(styles))
    scorer = AffinityScorer(profile, taste, fit=fit, weight_provider=provider, evidence=signal,
        seen_counts=load_ranking_seen_counts(db, user_id=user.id,
            as_of=db.info.get('recommendation_as_of') or datetime.now(timezone.utc)),
        taste_features=taste_features, context=context)
    # A missing interest list is distinct from an explicitly chosen category.
    # Do not broaden an existing profile or bypass the onboarding endpoint.
    cold_styles = set(profile.style_preferences or ()) & STYLES
    cold = bool('cold_start' in flags and cold_styles and session.completed_at
                and not (fit.interest_categories or taste.liked_categories or taste.category_weights)
                and not (filters and filters.categories))
    pool = candidate_pool(db, user, session, exclude_ids=exclude_ids, restrict_categories=not cold,
                          filters=filters, context=context, taste_features=taste_features,
                          scorer=scorer, preferences=(profile, fit, taste), source=source,
                          diagnostics=diagnostics)
    if cold:
        pool = [p for p in pool if features(p)['style'] & cold_styles]
    viewed = db.scalar(select(func.count()).select_from(ActivationExposure).where(ActivationExposure.user_id == user.id)) or 0
    first = viewed < 20
    cap = min(max(1, limit), 20 - viewed) if first else min(max(1, limit), 30)
    # Keep the requested 80/20 slate policy after common five-factor ranking.
    # Only already-admitted alternatives participate; small first-session pages
    # continue the schedule from actual visible exposures, not prefetch counts.
    selection_sources = {}
    offset = viewed
    if policy and not first:
        # ActivationExposure intentionally stops at twenty. Continue using
        # attributable visible deliveries, never the number of prefetched rows.
        offset = max(viewed, len({r.meta_json['impression_id'] for r in history
            if r.event_type == 'view' and (r.meta_json or {}).get('attributed') and r.meta_json.get('impression_id')}))
    chosen = diverse_products(pool, cap, exploration=True, exploration_offset=offset,
                              allow_category_fallback=bool(filters and filters.categories),
                              selection_sources=selection_sources, policy=policy)
    if publish:
        issued = list(session.issued_feed_ids or [])
        session.issued_feed_ids = list(dict.fromkeys(issued + [p.id for p in chosen]))[-200:]
    rows = []
    for i, p in enumerate(chosen):
        reasons = reasons_for(p, profile, fit, taste, session)[:2]
        evaluation = scorer.evaluate(p)
        if evaluation.taste_reasons and evaluation.taste_score > .6:
            reasons = [evaluation.taste_reasons[0], *reasons[-1:]]
        rows.append(ScoredProduct(product=p, final_score=evaluation.affinity,
            breakdown=evaluation.breakdown, weights=evaluation.weights, experiments=tuple(sorted(flags)),
            reason=reasons[0] if reasons else 'Подборка для вас', reasons=reasons,
            candidate_sources=['profile_style_pool' if cold else 'style_category_pool', selection_sources[p.id],
                *(['exploration_prior'] if evaluation.exploration_reasons else [])],
            algorithm_version='activation_rules_v3_mie', ranking_algorithm='first_session_feed' if first else 'segment_rules_v3_mie'))
    return rows


def record_exposure_event(db, user, product_id, event_type, *, surface=None, occurred_at=None):
    if surface == 'style_swipe':
        return
    with owner_mutation(db, user.id):
        _apply_exposure_event(db, user, product_id, event_type, surface=surface, occurred_at=occurred_at)


def _apply_exposure_event(db, user, product_id, event_type, *, surface=None, occurred_at=None):
    session = db.get(ActivationSession, user.id)
    if not session or not session.completed_at: return
    row = db.scalar(select(ActivationExposure).where(ActivationExposure.user_id == user.id, ActivationExposure.product_id == product_id))
    before = None if row is None else (row.reaction, row.saved, row.opened, row.clicked)
    if row is None:
        # Only actual feed interactions start first-session exposures.
        if surface != 'feed' or product_id not in (session.issued_feed_ids or []): return
        if event_type not in {'view','like','dislike','skip','save','open_product','affiliate_click'}: return
        count = db.scalar(select(func.count()).select_from(ActivationExposure).where(ActivationExposure.user_id == user.id)) or 0
        if count >= 20: return
        row = ActivationExposure(id=str(uuid4()), user_id=user.id, product_id=product_id,
            position=count+1, shown_at=occurred_at or datetime.now(timezone.utc))
        db.add(row)
    if event_type in {'like','dislike','skip'}: row.reaction = event_type
    if event_type in {'save','unsave'}: row.saved = int(event_type == 'save')
    if event_type == 'open_product': row.opened = 1
    if event_type == 'affiliate_click': row.clicked = 1
    db.flush()
    if before != (row.reaction, row.saved, row.opened, row.clicked):
        accept_personal_change(db, user.id)


def activation_metrics(db, days=7):
    days = max(1, min(90, days))
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    cohort = list(db.scalars(select(ActivationSession).where(
        ActivationSession.completed_at >= since, ActivationSession.completed_at <= now)))
    ids = [s.user_id for s in cohort]
    rows = list(db.scalars(select(ActivationExposure).join(ActivationSession,
        ActivationSession.user_id == ActivationExposure.user_id).where(
        ActivationExposure.user_id.in_(ids), ActivationExposure.position.between(1, 20),
        ActivationExposure.shown_at >= ActivationSession.completed_at,
        ActivationExposure.shown_at <= now))) if ids else []
    n = len(rows)
    counts = Counter(row.user_id for row in rows)
    def rate(value, denominator): return round(100 * value / denominator, 2) if denominator else None
    positive = sum(row.reaction == 'like' or bool(row.saved) for row in rows)
    negative = sum(row.reaction == 'dislike' for row in rows)
    opened = sum(bool(row.opened) for row in rows)
    clicked = sum(bool(row.clicked) for row in rows)
    reached = sum(count >= 10 for count in counts.values())
    started = len(counts)
    from .first_session_metrics import first_session_dislike_reasons
    dislike_reasons = first_session_dislike_reasons(db, exposures=rows, since=since, now=now)
    return {'days': days, 'completed_onboarding_users': len(ids), 'started_feed_users': started, 'unique_first20_views': n,
            'like_or_save': positive, 'dislike': negative, 'open_product': opened, 'affiliate_click': clicked,
            'reached_card10_users': reached, 'like_save_rate': rate(positive,n), 'dislike_rate': rate(negative,n),
            'open_product_rate': rate(opened,n), 'affiliate_click_rate': rate(clicked,n),
            'reached_card10_rate': rate(reached,started),
            'onboarding_to_card10_rate': rate(reached,len(ids)),
            'dislike_reasons': dislike_reasons,
            'targets_percent': {'like_save_rate_min':25, 'dislike_rate_max':35, 'open_product_rate_min':20,
                                'affiliate_click_rate_min':3, 'reached_card10_rate_min':60},
            'basis':'Actual unique card views, excluding Style Swipe and server prefetch. Like/Save counted as a union. Card-10 reach is among users who started the feed; onboarding-to-card-10 uses all completed onboarding users in the cohort.'}


@profile_input_writer('user')
def complete_wow(db, user, session):
    from ..models import Outfit
    from ..api.outfits import visible_outfits
    from .outfit_engine_v2 import generate_outfits_v2
    lock_user(db, user)
    profile, fit, taste = _preferences(db, user)
    _require_activation_gender(fit)
    if rated_count(session) < MIN_SWIPES:
        raise HTTPException(status_code=409, detail='Оцените хотя бы 15 вещей, чтобы мы поняли ваш вкус.')
    if not can_complete(session):
        raise HTTPException(status_code=409, detail='Пока ничего не понравилось. Найдите хотя бы одну подходящую вещь или измените предпочтения.')
    if not session.completed_at:
        specs = [('daily', 'На каждый день'), ('evening', 'На выход'),
                 ('daily', 'Похоже на ваши лайки' if 'like' in (session.swipes_json or {}).values() else 'Ваш стиль')]
        snapshots = []
        used = set()
        for scenario, title in specs:
            rows = generate_outfits_v2(db, user, count=1, scenario=scenario, replace_existing=False)
            for row in rows:
                products = [db.get(Product, pid) for pid in row.items_json.values()]
                keys = set().union(*(product_identity_keys(p) for p in products))
                if used & keys:
                    db.delete(row)
                    continue
                # Only describe similarities if a positive category/style signal
                # actually matches; broad defaults alone do not prove a like.
                if title == 'Похоже на ваши лайки' and not any(
                    any(float((taste.category_weights or {}).get(cat, 0)) > 0 for cat in features(p)['category']) for p in products):
                    title = 'Ваш стиль'
                used.update(keys)
                explanation = _wow_explanation(products, profile, fit)
                snapshots.append({'id': row.id, 'title': title, 'explanation': explanation})
        session.wow_json = snapshots
        session.completed_at = datetime.now(timezone.utc)
        profile.completed_at = session.completed_at
        profile.onboarding_step = 4
        db.flush()
    return wow_response(db, user, session, profile, fit)


def wow_response(db, user, session, profile, fit, *, rules=None):
    """Read only the completed issued snapshot; never regenerate on replay."""
    from ..models import Outfit
    from ..api.outfits import visible_outfits
    result = []
    for snapshot in session.wow_json or []:
        row = db.get(Outfit, snapshot['id'])
        visible = visible_outfits(db, user, [row], rules=rules) if row else []
        if visible:
            products = [db.get(Product, pid) for pid in visible[0]['items'].values()]
            # Old completed sessions retain v23 snapshots. Revalidated products
            # must not receive stale general-size/budget claims from that text.
            result.append({**visible[0], **snapshot,
                'explanation': _wow_explanation(products, profile, fit)})
            if len(result) >= MAX_RECOMMENDED_OUTFITS:
                break
    completed_at = session.completed_at
    completed_at = completed_at.replace(tzinfo=timezone.utc) if completed_at.tzinfo is None else completed_at.astimezone(timezone.utc)
    return {'completed': True, 'outfits': result, 'completed_at': completed_at.isoformat(),
            'message': None if result else EMPTY_OUTFITS_MESSAGE,
            'recommendation_features': recommendation_features(activation=True),
            'activation_version': 1, 'first_session_feed': True}
