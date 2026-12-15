"""User Twin v2: accumulated taste features with confidence and decay."""
from __future__ import annotations

from datetime import datetime, timezone
from dataclasses import dataclass, fields
from math import exp
from uuid import uuid4
from types import SimpleNamespace

from sqlalchemy import select, tuple_
from sqlalchemy.orm import Session

from ..catalog_normalize import normalize_category, normalize_product_colors
from ..models import Product, TasteProfile, UserTasteFeature, User
from .profile_repository import ensure_taste_profile as _ensure_taste_profile
from .catalog.product_dna import RULE_VERSION as DNA_RULE_VERSION, reliable_taste_features
from .recommendation_config import (
  GENERIC_DISLIKE_FEATURE_MULTIPLIER,
  USER_TWIN_CONFIDENCE_EVIDENCE_SCALE,
  USER_TWIN_STRONG_HALF_LIFE_DAYS,
  USER_TWIN_WEAK_HALF_LIFE_DAYS,
  dislike_reason_from_meta,
  normalize_event_type,
  user_twin_event_signal,
)


TASTE_FEATURE_TYPES = frozenset(
  {
    "category",
    "brand",
    "color",
    "style",
    "silhouette",
    "fit",
    "material",
    "pattern", "length", "sleeve", "neckline", "rise", "texture",
    "occasion",
    "price_band",
    "item",
  }
)

DNA_TASTE_DIMENSIONS = frozenset({"material", "fit", "silhouette", "pattern", "length", "sleeve", "neckline", "rise", "texture"})
DNA_TASTE_PREFIX = DNA_RULE_VERSION + ":"


def current_taste_feature(feature_type: str, feature_value: str) -> bool:
  """Legacy construction confidence is kept for history, not reused as proof."""
  return feature_type not in DNA_TASTE_DIMENSIONS or feature_value.startswith(DNA_TASTE_PREFIX)


def _now() -> datetime:
  return datetime.now(timezone.utc)


def _clamp(value: float, low: float, high: float) -> float:
  return max(low, min(high, float(value)))


def _norm(value: object) -> str:
  return str(value or "").strip().lower()


def _price_band(price: int | float | None) -> str:
  amount = float(price or 0)
  if amount <= 0:
    return ""
  if amount < 2_000:
    return "budget"
  if amount < 6_000:
    return "mid"
  if amount < 15_000:
    return "premium"
  return "luxury"


def _category_values(product: Product) -> set[str]:
  out: set[str] = set()
  for raw in (product.category_name, product.category):
    value = normalize_category(str(raw or "").strip())
    if value:
      out.add(value)
  return out


def product_taste_features(product: Product, *, dna_features: dict[str, set[str]] | None = None) -> dict[str, set[str]]:
  colors = set(normalize_product_colors(list(product.colors or [])))
  colors |= {_norm(c) for c in (product.colors or []) if _norm(c)}
  if getattr(product, "color_family", None):
    colors.add(_norm(product.color_family))
  if getattr(product, "color_original", None):
    colors |= set(normalize_product_colors([product.color_original]))
    colors.add(_norm(product.color_original))

  features: dict[str, set[str]] = {
    "item": {str(product.id)} if product.id else set(),
    "category": _category_values(product),
    "brand": {_norm(product.brand)} if _norm(product.brand) else set(),
    "color": {c for c in colors if c},
    "style": {_norm(t) for t in (product.style_tags or []) if _norm(t)},
    "occasion": {_norm(product.occasion)} if _norm(product.occasion) else set(),
    "price_band": {_price_band(product.price)} if _price_band(product.price) else set(),
  }
  # First DNA rollout is bounded to construction/composition. Raw composition
  # strings and guessed legacy fields do not become learned facts. Both event
  # updates and MIE read these same canonical keys; styles/colors keep their
  # current path until catalogue coverage for those dimensions is validated.
  dna = dna_features if dna_features is not None else reliable_taste_features(product, dimensions=tuple(DNA_TASTE_DIMENSIONS))
  for dimension, values in dna.items():
    if dimension not in DNA_TASTE_DIMENSIONS:
      continue
    features[dimension] = {DNA_TASTE_PREFIX + value for value in values}
  return {k: v for k, v in features.items() if v}


def _targets_for_event(event_type: str, meta: dict | None) -> set[str]:
  event_type = normalize_event_type(event_type)
  if event_type == "impression":
    return set()
  if event_type == "view":
    return {"category", "style"}
  if event_type == "skip":
    return {"category", "style"}
  if event_type in {
    "like",
    "save",
    "open_product",
    "affiliate_click",
    "purchase",
    "post_purchase_positive",
  }:
    targets = set(DNA_TASTE_DIMENSIONS) | {
      "category",
      "brand",
      "color",
      "style",
      "silhouette",
      "fit",
      "material",
      "price_band",
    }
    if (meta or {}).get('taste_only'):
      targets.discard('price_band')
    return targets
  if event_type == "unsave":
    return {"category", "brand", "color", "style"}
  if event_type in {"dislike", "post_purchase_negative"}:
    reason = dislike_reason_from_meta(meta)
    if reason == "dont_like_color":
      return {"item", "color"}
    if reason == "dont_like_category":
      return {"item", "category"}
    if reason == "dont_like_brand":
      return {"item", "brand"}
    if reason in {"not_my_style", "dont_like_design"}:
      return {"item", "style", "category"}
    if reason == "dont_like_fit":
      return {"item", "fit", "silhouette"}
    if reason == "not_for_context":
      return {"item"}
    if reason == "too_expensive":
      return {"item", "price_band"}
    if reason in {"already_have_similar", "other"}:
      return {"item"}
    return {"item", "category", "style"}
  return set()


def _target_multiplier(event_type: str, meta: dict | None, feature_type: str) -> float:
  if event_type in {"dislike", "post_purchase_negative"}:
    reason = dislike_reason_from_meta(meta)
    if reason is None and feature_type != "item":
      return GENERIC_DISLIKE_FEATURE_MULTIPLIER
  return 1.0


def _new_feature(
  *,
  user_id: str,
  feature_type: str,
  feature_value: str,
  as_of: datetime,
) -> UserTasteFeature:
  return UserTasteFeature(
    id=str(uuid4()),
    user_id=user_id,
    feature_type=feature_type,
    feature_value=feature_value,
    preference_score=0.0,
    confidence=0.0,
    positive_count=0,
    negative_count=0,
    last_signal_at=None,
    last_decay_at=None,
    created_at=as_of,
    updated_at=as_of,
  )


def update_confidence(feature: UserTasteFeature) -> float:
  positive = int(feature.positive_count or 0)
  negative = int(feature.negative_count or 0)
  total = positive + negative
  if total <= 0:
    feature.confidence = 0.0
    return 0.0
  consistency = abs(positive - negative) / total
  evidence = 1.0 - exp(-total / USER_TWIN_CONFIDENCE_EVIDENCE_SCALE)
  confidence = evidence * (0.55 + 0.45 * consistency)
  feature.confidence = _clamp(confidence, 0.0, 1.0)
  return float(feature.confidence)


def _decay_multiplier(*, days: float, half_life_days: float) -> float:
  if days <= 0:
    return 1.0
  return 0.5 ** (days / max(1.0, half_life_days))


def apply_decay(
  feature: UserTasteFeature,
  *,
  as_of: datetime | None = None,
  half_life_days: float | None = None,
) -> UserTasteFeature:
  as_of = as_of or _now()
  last = feature.last_decay_at or feature.last_signal_at or feature.updated_at or feature.created_at
  if last is None:
    return feature
  if last.tzinfo is None:
    last = last.replace(tzinfo=timezone.utc)
  total = int(feature.positive_count or 0) + int(feature.negative_count or 0)
  default_half_life = (
    USER_TWIN_STRONG_HALF_LIFE_DAYS
    if total >= 8 or float(feature.confidence or 0.0) >= 0.75
    else USER_TWIN_WEAK_HALF_LIFE_DAYS
  )
  half_life = float(half_life_days or default_half_life)
  days = max(0.0, (as_of - last).total_seconds() / 86_400)
  score_decay = _decay_multiplier(days=days, half_life_days=half_life)
  confidence_decay = _decay_multiplier(days=days, half_life_days=half_life * 2)
  feature.preference_score = _clamp(float(feature.preference_score or 0.0) * score_decay, -1.0, 1.0)
  feature.confidence = _clamp(float(feature.confidence or 0.0) * confidence_decay, 0.0, 1.0)
  feature.last_decay_at = as_of
  return feature


def _apply_signal(feature: UserTasteFeature, *, signal: float, as_of: datetime) -> None:
  if signal == 0:
    return
  apply_decay(feature, as_of=as_of)
  feature.preference_score = _clamp(float(feature.preference_score or 0.0) + signal, -1.0, 1.0)
  if signal > 0:
    feature.positive_count = int(feature.positive_count or 0) + 1
    feature.last_positive_at = as_of
  elif signal < 0:
    feature.negative_count = int(feature.negative_count or 0) + 1
    feature.last_negative_at = as_of
  update_confidence(feature)
  feature.last_signal_at = as_of
  feature.last_decay_at = as_of
  feature.updated_at = as_of


@dataclass(frozen=True)
class TasteFeatureSnapshot:
  """Immutable feature data; never attached to a SQLAlchemy Session."""
  id: str | None
  user_id: str
  feature_type: str
  feature_value: str
  preference_score: float
  confidence: float
  positive_count: int
  negative_count: int
  last_positive_at: datetime | None
  last_negative_at: datetime | None
  last_signal_at: datetime | None
  last_decay_at: datetime | None
  created_at: datetime
  updated_at: datetime

  def copy_values(self):
    return SimpleNamespace(**{field.name: getattr(self, field.name) for field in fields(self)})


@dataclass(frozen=True)
class UserTwinPreview:
  features: tuple[TasteFeatureSnapshot, ...]
  touched: tuple[tuple[str, str], ...]


def preview_user_twin_features(rows, *, user_id, product, event_type, meta=None, occurred_at):
  """Reduce a signal on transient copies using the exact persistence maths."""
  existing = {}
  names = tuple(field.name for field in fields(TasteFeatureSnapshot))
  for row in rows:
    if row.user_id != user_id:
      raise ValueError('Feature preview owner mismatch')
    existing[(row.feature_type, row.feature_value)] = SimpleNamespace(
      **{name: getattr(row, name) for name in names})
  event_type = normalize_event_type(event_type)
  signal, targets = user_twin_event_signal(event_type), _targets_for_event(event_type, meta)
  features = product_taste_features(product) if targets and signal else {}
  keys = sorted((kind, value) for kind in targets if kind in TASTE_FEATURE_TYPES
    for value in features.get(kind, set())) if signal else []
  for feature_type, feature_value in keys:
    row = existing.get((feature_type, feature_value))
    if row is None:
      row = SimpleNamespace(id=None, user_id=user_id, feature_type=feature_type,
        feature_value=feature_value, preference_score=0.0, confidence=0.0,
        positive_count=0, negative_count=0, last_positive_at=None, last_negative_at=None,
        last_signal_at=None, last_decay_at=None, created_at=occurred_at, updated_at=occurred_at)
      existing[(feature_type, feature_value)] = row
    _apply_signal(row, signal=signal * _target_multiplier(event_type, meta, feature_type), as_of=occurred_at)
  return UserTwinPreview(tuple(TasteFeatureSnapshot(**{name: getattr(row, name) for name in names})
    for _, row in sorted(existing.items())), tuple(keys))


def apply_event_to_user_twin(
  db: Session,
  *,
  user_id: str,
  product: Product,
  event_type: str,
  meta: dict | None = None,
  occurred_at: datetime | None = None,
  undo_checkpoint=None,
  view_signals=None,
) -> list[UserTasteFeature]:
  occurred_at = occurred_at or _now()
  event_type = normalize_event_type(event_type)
  signal = user_twin_event_signal(event_type)
  targets = _targets_for_event(event_type, meta)
  if not targets or signal == 0:
    return []

  features = product_taste_features(product)
  keys = sorted((kind, value) for kind in targets if kind in TASTE_FEATURE_TYPES
                for value in features.get(kind, set()))
  if not keys:
    return []
  # Serialize all writers for this account, including callers outside the API.
  # The existing user row also protects creation of previously absent features.
  db.execute(select(User.id).where(User.id == user_id).with_for_update()).scalar_one()
  existing = {(row.feature_type, row.feature_value): row for row in db.scalars(
    select(UserTasteFeature).where(UserTasteFeature.user_id == user_id,
      tuple_(UserTasteFeature.feature_type, UserTasteFeature.feature_value).in_(keys))
    .execution_options(populate_existing=True))}
  if undo_checkpoint is not None:
    from .reaction_undo import capture_features
    capture_features(undo_checkpoint, keys, existing)
  touched: list[UserTasteFeature] = []
  for feature_type, feature_value in keys:
    multiplier = _target_multiplier(event_type, meta, feature_type)
    feature_signal = signal * multiplier
    if view_signals is not None:
      view_signals.append([feature_type, feature_value, feature_signal])
    row = existing.get((feature_type, feature_value))
    if row is None:
      row = _new_feature(user_id=user_id, feature_type=feature_type,
                         feature_value=feature_value, as_of=occurred_at)
      db.add(row)
    _apply_signal(row, signal=feature_signal, as_of=occurred_at)
    touched.append(row)

  if touched:
    taste = _ensure_taste_profile(db, user_id, as_of=occurred_at)
    # An ORM profile may predate the lock; increment in SQL to avoid losing
    # a version committed by another worker while this session was waiting.
    taste.profile_version = TasteProfile.profile_version + 1
    taste.updated_at = occurred_at
  db.flush()
  if touched:
    from .recommendation_revision import accept_personal_change
    accept_personal_change(db, user_id)
  return touched


def get_user_taste_features(
  db: Session,
  *,
  user_id: str,
  feature_type: str | None = None,
  min_confidence: float = 0.0,
) -> list[UserTasteFeature]:
  conds = [UserTasteFeature.user_id == user_id]
  if feature_type:
    conds.append(UserTasteFeature.feature_type == feature_type)
  rows = db.execute(select(UserTasteFeature).where(*conds)).scalars().all()
  rows = [r for r in rows if float(r.confidence or 0.0) >= min_confidence]
  rows.sort(key=lambda r: (float(r.confidence or 0.0), abs(float(r.preference_score or 0.0))), reverse=True)
  return rows


def get_feature_preference(
  db: Session,
  *,
  user_id: str,
  feature_type: str,
  feature_value: str,
  apply_time_decay: bool = False,
  as_of: datetime | None = None,
) -> UserTasteFeature | None:
  query = select(UserTasteFeature).where(
      UserTasteFeature.user_id == user_id,
      UserTasteFeature.feature_type == feature_type,
      UserTasteFeature.feature_value == _norm(feature_value),
    )
  if not apply_time_decay:
    return db.scalar(query)
  from .recommendation_revision import owner_mutation
  with owner_mutation(db, user_id) as mutation:
    row = db.scalar(query.execution_options(populate_existing=True))
    if row:
      clock = row.last_decay_at
      if clock is not None and clock.tzinfo is None:
        clock = clock.replace(tzinfo=timezone.utc)
      before = (row.preference_score, row.confidence, clock)
      apply_decay(row, as_of=as_of)
      db.flush()
      if before != (row.preference_score, row.confidence, row.last_decay_at):
        mutation.mark_changed()
    return row
