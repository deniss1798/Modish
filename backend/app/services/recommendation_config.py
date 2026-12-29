"""Configuration for product feedback semantics.

Phase 1 of MIE keeps the existing API, but gives every event a clear
meaning and configurable weight.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any


ALGORITHM_VERSION = "mie_phase7_outfit_engine_v2"
DEFAULT_RANKING_ALGORITHM = "ranking_v4"
SUPPORTED_RANKING_ALGORITHMS = ("ranking_v3", "ranking_v4")
EMBEDDING_MODEL_VERSION = "modish_local_hash_embedding_v1"
OUTFIT_ENGINE_VERSION = "outfit_engine_v2"

EVENT_ALIASES = {
  "buy_click": "affiliate_click",
}

EVENT_WEIGHTS: dict[str, float] = {
  "impression": 0.0,
  "view": 0.1,
  "skip": -0.5,
  "dislike": -3.0,
  "like": 2.0,
  "save": 4.0,
  "unsave": -2.0,
  "open_product": 1.0,
  "affiliate_click": 5.0,
  "purchase": 10.0,
  "post_purchase_positive": 15.0,
  "post_purchase_negative": -10.0,
}

VALID_EVENT_TYPES = frozenset(EVENT_WEIGHTS)

VALID_DISLIKE_REASONS = frozenset(
  {
    "not_my_style",
    "dont_like_color",
    "dont_like_fit",
    "dont_like_category",
    "dont_like_brand",
    "too_expensive",
    "already_have_similar",
    "dont_like_design",
    "not_for_context",
    "other",
  }
)

LAST_SEEN_EVENTS = frozenset(
  {
    "impression",
    "view",
    "open_product",
    "affiliate_click",
  }
)

POSITIVE_LIST_EVENTS = frozenset()

LEGACY_FULL_FEATURE_POSITIVE_EVENTS = frozenset(
  {
    "like",
    "save",
    "affiliate_click",
    "purchase",
    "post_purchase_positive",
  }
)

NEGATIVE_LIST_EVENTS = frozenset()

USER_TWIN_EVENT_SIGNALS: dict[str, float] = {
  "impression": 0.0,
  "view": 0.02,
  "skip": -0.04,
  "dislike": -0.28,
  "like": 0.08,
  "save": 0.16,
  "unsave": -0.10,
  "open_product": 0.04,
  "affiliate_click": 0.22,
  "purchase": 0.42,
  "post_purchase_positive": 0.65,
  "post_purchase_negative": -0.55,
}

USER_TWIN_CONFIDENCE_EVIDENCE_SCALE = 5.0
USER_TWIN_WEAK_HALF_LIFE_DAYS = 75.0
USER_TWIN_STRONG_HALF_LIFE_DAYS = 365.0
GENERIC_DISLIKE_FEATURE_MULTIPLIER = 0.25

FIT_MIN_THRESHOLD = 0.45

FINAL_SCORE_WEIGHTS: dict[str, float] = {
  "taste_score": 0.40,
  "fit_score": 0.30,
  "context_score": 0.15,
  "quality_score": 0.10,
  "exploration_score": 0.05,
}

OUTFIT_SCORE_WEIGHTS: dict[str, float] = {
  "personal_score": 0.55,
  "compatibility_score": 0.35,
  "novelty_score": 0.10,
}

TASTE_UPDATE_EVENTS = frozenset(
  {
    "view",
    "skip",
    "dislike",
    "like",
    "save",
    "unsave",
    "open_product",
    "affiliate_click",
    "purchase",
    "post_purchase_positive",
    "post_purchase_negative",
  }
)

HIDE_FOR: dict[str, timedelta] = {
  "skip": timedelta(days=1),
  "dislike": timedelta(days=3650),
  "like": timedelta(hours=6),
  "save": timedelta(days=3650),
  "unsave": timedelta(hours=6),
  "affiliate_click": timedelta(days=3650),
  "purchase": timedelta(days=3650),
  "post_purchase_positive": timedelta(days=3650),
  "post_purchase_negative": timedelta(days=3650),
}


def normalize_event_type(raw: str) -> str:
  value = (raw or "").strip().lower()
  value = EVENT_ALIASES.get(value, value)
  if value not in VALID_EVENT_TYPES:
    allowed = ", ".join(sorted(VALID_EVENT_TYPES | frozenset(EVENT_ALIASES)))
    raise ValueError(f"Unsupported event_type: {raw!r}. Allowed: {allowed}")
  return value


def event_weight(event_type: str) -> float:
  return float(EVENT_WEIGHTS[normalize_event_type(event_type)])


def user_twin_event_signal(event_type: str) -> float:
  return float(USER_TWIN_EVENT_SIGNALS[normalize_event_type(event_type)])


def dislike_reason_from_meta(meta: dict[str, Any] | None) -> str | None:
  if not isinstance(meta, dict):
    return None
  reason = str(meta.get("reason") or "").strip()
  if not reason:
    return None
  if reason not in VALID_DISLIKE_REASONS:
    raise ValueError(f"Unsupported dislike reason: {reason!r}")
  return reason


def normalized_event_meta(
  *,
  event_type: str,
  meta: dict[str, Any] | None,
  original_event_type: str | None = None,
) -> dict[str, Any]:
  out = dict(meta or {})
  if original_event_type and original_event_type != event_type:
    out["legacy_event_type"] = original_event_type
  if event_type in ("dislike", "post_purchase_negative"):
    reason = dislike_reason_from_meta(out)
    if reason:
      out["reason"] = reason
  return out


def feature_targets_for_event(event_type: str, meta: dict[str, Any]) -> set[str]:
  """Which product features should this feedback update in legacy taste weights."""
  if event_type == "impression":
    return set()
  if event_type in LEGACY_FULL_FEATURE_POSITIVE_EVENTS or event_type in {
    "open_product",
    "unsave",
  }:
    return {"category", "brand", "color", "style"}
  if event_type == "view":
    return {"category", "style"}
  if event_type == "skip":
    return {"category", "style"}
  if event_type in ("dislike", "post_purchase_negative"):
    reason = dislike_reason_from_meta(meta)
    if reason == "dont_like_color":
      return {"color"}
    if reason == "dont_like_category":
      return {"category"}
    if reason == "dont_like_brand":
      return {"brand"}
    if reason in ("not_my_style", "dont_like_design"):
      return {"style", "category"}
    if reason in ("dont_like_fit", "too_expensive", "already_have_similar", "not_for_context"):
      return set()
    return {"category", "style"}
  return set()


def legacy_feature_signal_multiplier(event_type: str, meta: dict[str, Any]) -> float:
  if event_type in ("dislike", "post_purchase_negative") and dislike_reason_from_meta(meta) is None:
    return GENERIC_DISLIKE_FEATURE_MULTIPLIER
  return 1.0


def recommendation_algorithm_metadata(
  *,
  ranking_algorithm: str = DEFAULT_RANKING_ALGORITHM,
  scenario: str | None = None,
) -> dict[str, Any]:
  meta: dict[str, Any] = {
    "algorithm_version": ALGORITHM_VERSION,
    "ranking_algorithm": ranking_algorithm,
    "supported_ranking_algorithms": list(SUPPORTED_RANKING_ALGORITHMS),
    "embedding_model": EMBEDDING_MODEL_VERSION,
    "outfit_engine": OUTFIT_ENGINE_VERSION,
    "final_score_weights": dict(FINAL_SCORE_WEIGHTS),
    "outfit_score_weights": dict(OUTFIT_SCORE_WEIGHTS),
    "fit_min_threshold": FIT_MIN_THRESHOLD,
  }
  if scenario:
    meta["scenario"] = (scenario or "daily").strip().lower() or "daily"
  return meta


# Separate from the existing recent-category arm. Only implemented feed
# policies can be selected. No setting changes MFI or the offline label set.
MIE_EXPERIMENTS = frozenset({'inverse_popularity', 'adaptive_ranking', 'adaptive_exploration', 'cold_start'})


def feed_experiments() -> frozenset[str]:
  from os import getenv
  requested = {name.strip() for name in getenv('MODISH_MIE_EXPERIMENTS', '').split(',')}
  return MIE_EXPERIMENTS.intersection(requested)
