"""One reversible swipe per account, serialized by the existing owner lock.

Only the latest checkpoint is retained. The immutable event ID remains a
delivery receipt even after cancellation. A following visible card may train
the same style, so replay its original signals rather than subtracting a weight.
"""
from datetime import datetime, timezone
from uuid import NAMESPACE_URL, uuid5

from fastapi import HTTPException
from sqlalchemy import select, tuple_

from ..models import (ActivationExposure, ActivationSession, MetricEvent, RecommendationEventV2,
                      TasteProfile, UserProductState, UserTasteFeature)
from .legacy_taste_reducer import LIST_FIELDS, WEIGHT_FIELDS, LegacyProductFacts, reduce_legacy_taste
from .recommendation_revision import owner_mutation
from .user_twin_service import _apply_signal

CONFLICT = 'Оценка уже изменилась. Обновите подборку.'
FEATURE_FIELDS = ('preference_score', 'confidence', 'positive_count', 'negative_count',
                  'last_positive_at', 'last_negative_at', 'last_signal_at', 'last_decay_at', 'updated_at')


def _key(owner):
    return str(uuid5(NAMESPACE_URL, 'modish:last-swipe:' + owner))


def _snapshot(row, names):
    if row is None:
        return None
    return {key: value.isoformat() if isinstance(value := getattr(row, key), datetime) else value
            for key in names}


def _restore(row, data):
    for key, value in data.items():
        setattr(row, key, datetime.fromisoformat(value) if value and key.endswith(('_at', '_until')) else value)


def _exposure(db, owner, pid):
    return db.scalar(select(ActivationExposure).where(
        ActivationExposure.user_id == owner, ActivationExposure.product_id == pid))


def checkpoint(db, user, event_id, product_id, state, taste, *, onboarding):
    row = db.get(MetricEvent, _key(user.id))
    if row is None:
        row = MetricEvent(id=_key(user.id), name='last_swipe_checkpoint', user_id=user.id)
        db.add(row)
    exposure = _exposure(db, user.id, product_id)
    row.created_at = datetime.now(timezone.utc)
    row.meta_json = dict(event_id=event_id, revision=user.recommendation_revision + 1,
        onboarding=onboarding, state=_snapshot(state, ('hidden_until', 'last_seen_at', 'event_strength')),
        exposure=_snapshot(exposure, ('reaction', 'saved')), taste=_snapshot(taste, LIST_FIELDS + WEIGHT_FIELDS),
        features=[])
    return row


def capture_features(checkpoint_row, keys, existing):
    if checkpoint_row is not None:
        checkpoint_row.meta_json = {**checkpoint_row.meta_json, 'features': [
            [kind, value, _snapshot(existing.get((kind, value)), FEATURE_FIELDS)] for kind, value in keys]}


def undo_swipe(db, owner, event_id):
    from .activation_service import rated_count, can_complete
    with owner_mutation(db, owner) as mutation:
        row = db.get(MetricEvent, _key(owner))
        event = db.get(RecommendationEventV2, event_id)
        if event is None or event.user_id != owner:
            raise HTTPException(404, 'Оценка не найдена.')
        if event.event_type == 'undone':
            return {'status': 'ok', 'idempotent': True}
        data = row.meta_json if row and row.user_id == owner else {}
        if data.get('event_id') != event_id:
            raise HTTPException(409, CONFLICT)
        delta = mutation.owner.recommendation_revision - data['revision']
        if not 0 <= delta <= 10:
            raise HTTPException(409, CONFLICT)
        later = list(db.scalars(select(RecommendationEventV2).where(
            RecommendationEventV2.user_id == owner, RecommendationEventV2.created_at >= event.created_at,
            RecommendationEventV2.id != event_id).order_by(RecommendationEventV2.created_at).limit(11)))
        if len(later) != delta or any(e.event_type != 'view' or not e.meta_json.get('_view_signals')
                                      or e.created_at == event.created_at for e in later):
            raise HTTPException(409, CONFLICT)
        pid = event.product_id
        session = db.get(ActivationSession, owner)
        if data['onboarding']:
            if not session or session.completed_at or (session.swipes_json or {}).get(pid) != event.event_type:
                raise HTTPException(409, CONFLICT)
            session.swipes_json = {key: value for key, value in session.swipes_json.items() if key != pid}
            session.swipe_product_ids = [pid, *(key for key in session.swipe_product_ids if key != pid)]
        exposure = _exposure(db, owner, pid)
        if exposure and not data['onboarding']:
            _restore(exposure, data['exposure'] or {'reaction': None, 'saved': 0})
        state = db.scalar(select(UserProductState).where(
            UserProductState.user_id == owner, UserProductState.product_id == pid))
        if state is None:
            raise HTTPException(409, CONFLICT)
        _restore(state, data['state'] or {'hidden_until': None, 'last_seen_at': None, 'event_strength': 0.0})
        for view in later:
            if view.product_id == pid:
                state.event_strength += view.event_weight
                state.last_seen_at = view.created_at
        profile = db.scalar(select(TasteProfile).where(TasteProfile.user_id == owner))
        _restore(profile, data['taste'])
        profile.profile_version += 1
        keys = {(kind, value): old for kind, value, old in data['features']}
        features = {(f.feature_type, f.feature_value): f for f in db.scalars(select(UserTasteFeature).where(
            UserTasteFeature.user_id == owner, tuple_(UserTasteFeature.feature_type,
                UserTasteFeature.feature_value).in_(list(keys))))} if keys else {}
        if features.keys() != keys.keys():
            raise HTTPException(409, CONFLICT)
        for key, feature in features.items():
            _restore(feature, keys[key] or dict(preference_score=0., confidence=0., positive_count=0,
                negative_count=0, last_positive_at=None, last_negative_at=None, last_signal_at=None, last_decay_at=None))
        for view in later:
            signals = view.meta_json['_view_signals']
            facts = LegacyProductFacts(**signals['facts'])
            _restore(profile, reduce_legacy_taste(profile, facts, event_type='view', meta={}, weight=view.event_weight))
            for kind, value, signal in signals['features']:
                feature = features.get((kind, value))
                if feature is not None:
                    _apply_signal(feature, signal=signal, as_of=view.created_at.replace(tzinfo=timezone.utc)
                                  if view.created_at.tzinfo is None else view.created_at)
        # Discard only derived rows created by this vote, never the source history.
        for key, feature in features.items():
            if keys[key] is None and not feature.positive_count and not feature.negative_count:
                db.delete(feature)
        event.meta_json = {**event.meta_json, 'cancelled_action': event.event_type}
        event.event_type, event.event_weight = 'undone', 0.
        row.meta_json = {}
        mutation.mark_changed()
        db.flush()
        return {'status': 'ok', 'product_id': pid, 'rated': rated_count(session) if session else 0,
                'can_continue': bool(session and can_complete(session))}
