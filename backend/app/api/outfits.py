from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4
from pydantic import BaseModel

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import FitProfile, Outfit, Product, User, UserPreference
from ..money import as_rubles, json_rubles
from ..services.outfit_engine_v2 import SCENARIO_SLOT_OPTIONS, _hard_ok, _scenario_key, product_slot
from ..services.outfit_quality import scenario_product_ok, outfit_compatible
from ..services.product_identity import product_identity_keys
from ..services.catalog.rule_filters import load_rules_by_source_id
from ..services.recommendation_revision import owner_mutation
from ..services.outfit_policy import MAX_RECOMMENDED_OUTFITS, outfit_total_within_budget, is_clothing_base, outfit_completeness
from .deps import auth_scheme, get_db, user_from_token
from .serializers import outfit_to_api
from ..schemas.api_product import product_to_api, personal_product_to_api

router = APIRouter(tags=["outfits"])


def _outfit_products(db: Session, o: Outfit) -> dict[str, Any]:
  products: dict[str, Any] = {}
  for slot, pid in (o.items_json or {}).items():
    if slot not in {"one_piece", "top", "bottom", "shoes"}:
      continue
    p = db.execute(select(Product).where(Product.id == str(pid))).scalar_one_or_none()
    if p is not None:
      products[str(slot)] = product_to_api(p)
  return products


def visible_outfits(db: Session, user: User, rows: list[Outfit], *, rules=None) -> list[dict[str, Any]]:
  """Validate older stored outfits too, without deleting saved user data."""
  fit = db.execute(select(FitProfile).where(FitProfile.user_id == user.id)).scalar_one_or_none()
  rules = load_rules_by_source_id(db) if rules is None else rules
  from ..models import ActivationSession
  from ..services.activation_service import product_ok
  activation = db.get(ActivationSession, user.id)
  ids = {str(pid) for row in rows for pid in (row.items_json or {}).values() if pid}
  products = {p.id: p for p in db.execute(select(Product).where(Product.id.in_(ids))).scalars()} if ids else {}
  ratings = dict(db.execute(select(UserPreference.key, UserPreference.score).where(
      UserPreference.user_id == user.id, UserPreference.category == 'outfit_reaction',
      UserPreference.key.in_([r.id for r in rows]))).all()) if rows else {}
  result = []
  previous_keys: list[tuple[str, set[str]]] = []
  for row in rows:
    scenario = _scenario_key(row.style_direction)
    slots = {s: products.get(str(pid)) for s, pid in (row.items_json or {}).items() if s in {"one_piece", "top", "bottom", "shoes"}}
    if not (any(set(slots) == set(option) for option in SCENARIO_SLOT_OPTIONS[scenario]) or is_clothing_base(slots)):
      continue
    if any(p is None or product_slot(p) != s or not scenario_product_ok(p, scenario) or not _hard_ok(p, fit=fit, rules_by_source=rules) for s, p in slots.items()):
      continue
    if not outfit_compatible(list(slots.values())):
      continue
    if row.intent_constraints_json:
      from ..schemas.shopping_intent import IntentSpec
      from ..services.intent_outfits import outfit_problem
      if outfit_problem(slots, fit, IntentSpec.model_validate(row.intent_constraints_json)):
        continue
    total = sum((as_rubles(p.price) for p in slots.values()), as_rubles(0))
    if not outfit_total_within_budget(total, fit):
      continue
    if activation and any(not product_ok(p, fit, activation, rules=rules) for p in slots.values()):
      continue
    keys = set().union(*(product_identity_keys(p) for p in slots.values()))
    if any(sum(bool(product_identity_keys(p) & old) for p in slots.values()) > len(slots) - min(len(slots), 2 if old_scenario == scenario else 1) for old_scenario, old in previous_keys):
      continue
    previous_keys.append((scenario, keys))
    item = outfit_to_api(row, {s: personal_product_to_api(p, fit) for s, p in slots.items()})
    item["items"] = {s: p.id for s, p in slots.items()}
    item.update(outfit_completeness(slots))
    if row.id in ratings:
      item["reaction"] = ratings[row.id]
    item["total_price"] = json_rubles(total)
    result.append(item)
  return result


@router.post("/outfits/generate")
def outfits_generate(
  count: int = 3,
  scenario: str = "daily",
  db: Session = Depends(get_db),
  credentials: HTTPAuthorizationCredentials | None = Depends(auth_scheme),
) -> list[dict[str, Any]]:
  user = user_from_token(credentials, db)
  from ..services.outfit_session import build_outfits_response
  user_id, bind = user.id, db.get_bind()
  if db.new or db.dirty or db.deleted:
    raise RuntimeError('Outfit request cannot own uncommitted writes')
  db.close()
  try:
    return build_outfits_response(bind, user_id, count=count, scenario=scenario)
  except HTTPException:
    raise
  except Exception as exc:
    db.rollback()
    raise HTTPException(
      status_code=500,
      detail="Не удалось собрать образы. Попробуйте ещё раз через несколько секунд.",
    ) from exc


@router.get("/outfits")
def outfits_list(
  scenario: str | None = None,
  saved_only: bool = False,
  db: Session = Depends(get_db),
  credentials: HTTPAuthorizationCredentials | None = Depends(auth_scheme),
) -> list[dict[str, Any]]:
  user = user_from_token(credentials, db)
  q = select(Outfit).where(Outfit.user_id == user.id)
  if saved_only:
    q = q.where(Outfit.is_saved == 1)
  if scenario and scenario.strip():
    q = q.where(Outfit.style_direction == scenario.strip().lower())
  rows = db.execute(q.order_by(Outfit.created_at.desc()).limit(50)).scalars().all()
  response = visible_outfits(db, user, rows)
  return response if saved_only else response[:MAX_RECOMMENDED_OUTFITS]


@router.post("/outfits/save")
def outfits_save(
  outfit_id: str,
  db: Session = Depends(get_db),
  credentials: HTTPAuthorizationCredentials | None = Depends(auth_scheme),
) -> dict[str, Any]:
  user = user_from_token(credentials, db)
  return _set_saved(db, user.id, outfit_id, True)


@router.post("/outfits/unsave")
def outfits_unsave(
  outfit_id: str,
  db: Session = Depends(get_db),
  credentials: HTTPAuthorizationCredentials | None = Depends(auth_scheme),
) -> dict[str, Any]:
  user = user_from_token(credentials, db)
  return _set_saved(db, user.id, outfit_id, False)


def _set_saved(db, user_id, outfit_id, saved):
  # Saved rows survive a refresh and therefore affect its rotation inputs.
  with owner_mutation(db, user_id) as mutation:
    o = db.scalar(select(Outfit).where(Outfit.id == outfit_id, Outfit.user_id == user_id))
    if o is None:
      raise HTTPException(status_code=404, detail="Образ не найден. Обновите список образов.")
    if bool(o.is_saved) != saved:
      o.is_saved = int(saved)
      o.updated_at = datetime.now(timezone.utc)
      mutation.mark_changed()
  db.commit()
  return {"status": "ok", "outfit_id": outfit_id}


class LookReaction(BaseModel):
  value: Literal[-1, 0, 1]


@router.post('/outfits/{outfit_id}/reaction')
def rate_look(outfit_id: str, payload: LookReaction, db: Session = Depends(get_db),
              credentials: HTTPAuthorizationCredentials | None = Depends(auth_scheme)):
  user = user_from_token(credentials, db)
  with owner_mutation(db, user.id) as mutation:
    look = db.get(Outfit, outfit_id)
    if not look or look.user_id != user.id:
      raise HTTPException(404, 'Образ не найден.')
    if payload.value and ('shoes' not in look.items_json or not visible_outfits(db, user, [look])):
      raise HTTPException(409, 'Образ больше недоступен. Обновите подборку.')
    rating = db.scalar(select(UserPreference).where(UserPreference.user_id == user.id,
        UserPreference.category == 'outfit_reaction', UserPreference.key == outfit_id))
    if (rating.score if rating else 0) != payload.value:
      if rating is None:
        rating = UserPreference(id=str(uuid4()), user_id=user.id, category='outfit_reaction',
                                key=outfit_id, source='outfit')
        db.add(rating)
      rating.score = payload.value
      mutation.mark_changed()
  db.commit()
  return {'reaction': payload.value}
