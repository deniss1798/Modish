"""Opt-in ranking on already eligible feed candidates. Never writes user state."""
from dataclasses import dataclass
from datetime import timedelta, timezone
from math import exp, isfinite, log
from typing import Protocol

from sqlalchemy import case, distinct, func, select

from ..models import RecommendationEventV2 as Event
from .behavior_profile import EXPOSURE_EVENTS
from .recommendation_config import FINAL_SCORE_WEIGHTS
from .user_twin_service import _new_feature, _apply_signal, apply_decay

STRONG = frozenset({'like', 'save', 'affiliate_click', 'purchase', 'post_purchase_positive'})
SOURCES = ('adjacent', 'discovery', 'soft_exploration')


@dataclass(frozen=True)
class RarityConfig:
    days: int = 60
    min_viewers: int = 10
    min_positive: int = 3
    maximum: float = 1.5

    def __post_init__(self):
        if min(self.days, self.min_viewers, self.min_positive) < 1 or not 1 <= self.maximum <= 1.5:
            raise ValueError('Unsafe rarity parameters')


def rarity_weight(users, viewers, positive, config=RarityConfig()):
    if not (users >= viewers >= config.min_viewers and config.min_positive <= positive <= viewers):
        return 1.
    idf = log((users + 1) / (positive + 1)) + 1
    return 1 + (config.maximum - 1) * (idf - 1) / log(users + 1)


def prior_weight(db, product_id, at, config=RarityConfig()):
    """Strictly prior unique visible users. One query per eligible positive, never per candidate."""
    match = Event.product_id == product_id
    counts = db.execute(select(func.count(distinct(Event.user_id)),
        func.count(distinct(case((match, Event.user_id)))),
        func.count(distinct(case((match & Event.event_type.in_(STRONG), Event.user_id)))))
        .where(Event.created_at >= at - timedelta(days=config.days), Event.created_at < at,
               Event.event_type.in_(EXPOSURE_EVENTS), Event.product_id.is_not(None))).one()
    return rarity_weight(*counts, config)


def _utc(value):
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def replay_signals(rows, as_of, *, boosted=False):
    """Replay immutable feature deltas, never re-extract from a changed catalogue."""
    result = {}
    seen = set()
    owner = None
    for row in sorted(rows, key=lambda e: (_utc(e.created_at), e.id)):
        if owner is None:
            owner = row.user_id
        if row.user_id != owner:
            raise ValueError('Replay must be scoped to one owner')
        stamp = _utc(row.created_at)
        if stamp > _utc(as_of) or row.id in seen or row.event_type in ('undone', 'impression'):
            continue
        seen.add(row.id)
        meta = row.meta_json or {}
        factor = meta.get('_rarity', 1.) if boosted and row.event_type in STRONG else 1.
        if not isinstance(factor, (float, int)) or not 1 <= factor <= 1.5:
            factor = 1.
        signals = meta.get('_twin_signals_v1', ())
        if not isinstance(signals, list):
            continue
        for entry in signals:
            if not isinstance(entry, list) or len(entry) != 3:
                continue
            kind, value, signal = entry
            if (not isinstance(kind, str) or not isinstance(value, str)
                    or not isinstance(signal, (float, int)) or not isfinite(signal)):
                continue
            key = (kind, value)
            if key not in result:
                result[key] = _new_feature(user_id=row.user_id, feature_type=kind,
                                           feature_value=value, as_of=stamp)
            _apply_signal(result[key], signal=signal * (factor if signal > 0 else 1.), as_of=stamp)
    return {key: apply_decay(row, as_of=_utc(as_of)).preference_score for key, row in result.items()}


def recent_evidence(db, owner, now):
    return db.execute(select(Event.user_id, Event.id, Event.product_id, Event.event_type,
                             Event.meta_json, Event.created_at).where(Event.user_id == owner,
        Event.product_id.is_not(None), Event.event_type.in_(EXPOSURE_EVENTS),
        Event.created_at.between(now - timedelta(days=90), now))
        .order_by(Event.created_at.desc(), Event.id.desc()).limit(300)).all()


def apply_rarity_delta(features, rows, now):
    """Bounded overlay. The baseline Twin and manual overrides remain intact."""
    if not any((row.meta_json or {}).get('_rarity', 1.) != 1. for row in rows):
        return
    plain = replay_signals(rows, now)
    weighted = replay_signals(rows, now, boosted=True)
    for key in plain.keys() & features.keys():
        pref, confidence = features[key]
        if confidence < 1 and key[0] != 'brand' and pref > 0:
            features[key] = (min(1., pref + max(0., weighted[key] - plain[key])), confidence)


@dataclass(frozen=True)
class Evidence:
    confidence: float
    novelty_response: float = 0.
    repetition: float = 0.


def evidence(rows, confidence, now):
    effective, views, reactions = {}, set(), {}
    for row in rows:
        meta = row.meta_json or {}
        kind = row.event_type
        age = (_utc(now) - _utc(row.created_at)).total_seconds() / 86400
        if age < 0:
            continue
        if kind in STRONG or kind == 'dislike':
            effective[row.product_id] = max(effective.get(row.product_id, 0.), exp(-age / 45))
        if meta.get('attributed') and meta.get('impression_id') and meta.get('selection_source') in SOURCES:
            token = meta.get('impression_id')
            if kind == 'view':
                views.add(token)
            elif kind in STRONG or kind in ('skip', 'dislike'):
                reactions.setdefault(token, 1 if kind in STRONG else -1)
    response = sum(reactions.get(x, 0) for x in views) / (len(views) + 5)
    repetition = 1 - len({r.product_id for r in rows}) / max(1, len(rows)) if rows else 0.
    return Evidence(min(1., confidence * (1 - exp(-sum(effective.values()) / 8))), response, repetition)


class WeightProvider(Protocol):
    """Contract for a future trained feature-weighted stacker."""
    def weights(self, evidence: Evidence, completeness: float) -> dict[str, float]: ...


def normalize(weights, available):
    values = {k: v for k, v in weights.items() if k in available and isfinite(v) and v > 0}
    total = sum(values.values())
    if not total:
        raise ValueError('No available ranking factor')
    return {k: v / total for k, v in values.items()}


@dataclass(frozen=True)
class AdaptiveWeights:
    def weights(self, evidence, completeness):
        t = min(1., max(0., evidence.confidence * (.5 + .5 * completeness))) * 2
        cold = (.15, .40, .25, .15, .05)
        medium = (.35, .30, .20, .10, .05)
        mature = (.50, .25, .15, .05, .05)
        lo, hi, ratio = (cold, medium, t) if t <= 1 else (medium, mature, t - 1)
        return {key: a * (1 - ratio) + b * ratio
                for key, a, b in zip(FINAL_SCORE_WEIGHTS, lo, hi, strict=True)}


@dataclass(frozen=True)
class SlatePolicy:
    evidence: Evidence
    styles: frozenset
    adjacent: float = .15
    discovery: float = .05

    def __post_init__(self):
        if not (0 <= self.adjacent <= .4 and 0 <= self.discovery <= .4
                and self.adjacent + self.discovery <= .4):
            raise ValueError('Invalid discovery shares')

    def requested(self, slot):
        e = self.evidence
        scale = max(.5, min(1.5, 1.2 - .4 * e.confidence + .4 * e.novelty_response + .2 * e.repetition))
        share = (self.adjacent + self.discovery) * scale
        n = int((slot + 1) * share + 1e-9)
        if n == int(slot * share + 1e-9):
            return 'taste_match'
        fraction = self.discovery / (self.adjacent + self.discovery)
        # Round cumulative quota to the nearest slot. Deferring the first
        # discovery to card 20 starves short pages of any unfamiliar style.
        return 'discovery' if int(n * fraction + .5) > int((n - 1) * fraction + .5) else 'adjacent'

    def order(self, remaining, slot, chosen=()):
        requested = self.requested(slot)
        indexes = list(range(len(remaining)))
        if requested == 'taste_match' or len(remaining) < 2:
            return indexes, {}, len(indexes)
        # Stay inside the admitted pool. Unknown style is not proof of novelty.
        preferred = []
        for i, product in enumerate(remaining[1:], 1):
            styles = set(product.style_tags or ())
            if not styles or not self.styles:
                continue
            if (requested == 'adjacent') == bool(styles & self.styles):
                preferred.append(i)
        # A nearby alternative should add variety when possible, not just
        # swap the two best-ranked variants of an already represented style.
        if preferred and chosen:
            from collections import Counter
            represented = Counter(s for item in chosen for s in (item.style_tags or ()))
            brands = {item.brand for item in chosen}
            preferred.sort(key=lambda i: (
                min(represented[s] for s in remaining[i].style_tags),
                remaining[i].brand in brands))
        selected = {i: requested for i in preferred}
        return preferred + [i for i in indexes if i not in selected], selected, len(preferred)
