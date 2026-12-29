"""Каталог: список товаров и рекомендованная выдача."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Product, User, UserProductState, FitProfile, RecommendationEventV2
from ..schemas.api_product import product_to_api
from ..services.recommendation_engine import generate_feed
from ..services.catalog_filters import CatalogFilters, CATEGORY_GROUPS
from ..services.catalog.stock_freshness import fresh_stock_conditions
from .deps import auth_scheme, get_db, user_from_token, require_alpha_catalogue_access

router = APIRouter(tags=["products"], dependencies=[Depends(require_alpha_catalogue_access)])


@router.get('/catalog/status')
def catalog_status(response: Response, db: Session = Depends(get_db)) -> dict[str, Any]:
  from ..services.catalog_status import catalogue_status
  response.headers['Cache-Control'] = 'no-store'
  return catalogue_status(db)


def _independent_feed_response(db, user, **options):
  """Release the authentication read before taking another pooled connection."""
  from ..services.feed_session import build_feed_response
  user_id, bind = user.id, db.get_bind()
  if db.new or db.dirty or db.deleted:
    raise RuntimeError('Feed request cannot own uncommitted writes')
  db.close()
  return build_feed_response(bind, user_id, **options)


def _independent_product_read(db, user, **options):
  from ..services.product_read_session import build_product_read_response
  user_id, bind = user.id, db.get_bind()
  if db.new or db.dirty or db.deleted:
    raise RuntimeError('Product read request cannot own uncommitted writes')
  db.close()
  return build_product_read_response(bind, user_id, **options)


def _feed_scored_items(
  db: Session,
  user: User,
  *,
  limit: int,
  source: str | None = None,
  scenario: str = "daily",
  filters: CatalogFilters | None = None,
  exclude_ids: list[str] | None = None,
) -> list[dict[str, Any]]:
  from datetime import datetime, timezone, timedelta

  from fastapi import HTTPException

  now = datetime.now(timezone.utc)

  from ..services.activation_service import require_warm_feed
  require_warm_feed(db, user)
  hidden_ids = set(
    db.execute(
      select(UserProductState.product_id).where(
        UserProductState.user_id == user.id,
        UserProductState.hidden_until.is_not(None),
        UserProductState.hidden_until > now,
      )
  ).scalars()
  )
  hidden_ids.update(exclude_ids or [])
  # Covers old short cooldowns too, including feedback from another device.
  hidden_ids.update(db.scalars(select(RecommendationEventV2.product_id).where(
    RecommendationEventV2.user_id == user.id,
    RecommendationEventV2.product_id.is_not(None),
    RecommendationEventV2.event_type.in_(['like', 'dislike', 'skip', 'save']),
    RecommendationEventV2.created_at >= now - timedelta(days=30),
  ).distinct()))
  try:
    scored = generate_feed(
      db,
      user,
      limit=limit,
      exclude_product_ids=set(map(str, hidden_ids)),
      source=source,
      scenario=scenario,
      filters=filters,
    )
  except Exception as exc:
    db.rollback()
    raise HTTPException(
      status_code=500,
      detail="Не удалось загрузить ленту. Попробуйте обновить её через несколько секунд.",
    ) from exc

  from ..services.feed_delivery import serialize_feed_delivery
  out = serialize_feed_delivery(db, user_id=user.id, scored=scored, source=source, scenario=scenario)
  db.commit()
  return out


@router.get("/products")
def products_list(
  limit: int = 50,
  offset: int = Query(default=0, ge=0, le=5000),
  category: str | None = None,
  source: str | None = None,
  brand: str | None = None,
  q: str | None = Query(default=None, max_length=160),
  db: Session = Depends(get_db),
  credentials: HTTPAuthorizationCredentials | None = Depends(auth_scheme),
) -> list[dict[str, Any]]:
  from ..services.candidate_retrieval_service import _fit_gender_condition
  from ..services.catalog.rule_filters import product_gender_compatible
  from ..services.catalog.catalog_quality import product_is_feed_eligible
  from ..services.product_eligibility import evaluate_eligibility
  fit = None
  user = None
  if credentials:
    user = user_from_token(credentials, db)
    fit = db.execute(select(FitProfile).where(FitProfile.user_id == user.id)).scalar_one_or_none()
  from ..services.product_search import search_conditions, matches_search_product
  search_query = q
  query = select(Product).where(Product.is_active == 1, *fresh_stock_conditions())
  gender_condition = _fit_gender_condition(fit)
  if gender_condition is not None:
    query = query.where(gender_condition)
  if category:
    query = query.where(Product.category == category)
  if source and source.strip().lower() == "demo":
    query = query.where(Product.source == "demo")
  else:
    query = query.where(Product.source != "demo")
    if source and source.strip():
      query = query.where(Product.source == source.strip())
  if brand and brand.strip():
    query = query.where(Product.brand.ilike(f"%{brand.strip()}%"))
  if isinstance(search_query, str) and search_query.strip():
    query = query.where(*search_conditions(search_query))
  query = query.order_by(Product.created_at.desc(), Product.id)
  from ..models import ActivationSession
  if user and isinstance(search_query, str) and search_query.strip():
    activation = db.get(ActivationSession, user.id)
    if activation and activation.completed_at:
      # Current query is explicit intent. It does not train or overwrite taste.
      return _independent_product_read(db, user, operation='search', q=search_query,
        category=category, source=source, brand=brand, limit=limit,
        offset=offset if isinstance(offset, int) else 0)
  rows = []
  skipped = 0
  offset = offset if isinstance(offset, int) else 0
  for p in db.execute(query.execution_options(yield_per=200)).scalars():
    if not matches_search_product(p, search_query if isinstance(search_query, str) else None):
      continue
    if user and not evaluate_eligibility(p, fit).eligible:
      continue
    if not product_is_feed_eligible(p) or not product_gender_compatible(p, fit.gender_target if fit else None):
      continue
    if skipped < max(0, offset):
      skipped += 1
      continue
    rows.append(product_to_api(p))
    if len(rows) >= min(200, max(1, limit)):
      break
  return rows


@router.get("/products/brands")
def products_brands(
  limit: int = 80,
  db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
  """Список брендов с количеством товаров (быстрый GROUP BY)."""
  cap = min(200, max(1, limit))
  rows = db.execute(
    select(Product.brand, func.count(Product.id))
    .where(
      *fresh_stock_conditions(),
      Product.is_active == 1,
      Product.is_available == 1,
      Product.is_deleted_from_feed == 0,
      Product.source != "demo",
      Product.brand.is_not(None),
      Product.brand != "",
    )
    .group_by(Product.brand)
    .order_by(func.count(Product.id).desc())
    .limit(cap)
  ).all()
  return [{"brand": str(b).strip(), "count": int(c)} for b, c in rows if str(b).strip()]


@router.get("/products/recommended")
def products_recommended(
  limit: int = 30,
  source: str | None = None,
  scenario: str = "daily",
  db: Session = Depends(get_db),
  credentials: HTTPAuthorizationCredentials | None = Depends(auth_scheme),
) -> list[dict[str, Any]]:
  u = user_from_token(credentials, db)
  return _independent_feed_response(db, u, limit=limit, source=source, scenario=scenario)


@router.get("/feed")
def feed(
  limit: int = 30,
  source: str | None = None,
  scenario: str = "daily",
  min_price: int | None = Query(default=None, ge=0),
  max_price: int | None = Query(default=None, ge=0),
  categories: list[str] = Query(default=[]),
  sizes: list[str] = Query(default=[]),
  colors: list[str] = Query(default=[]),
  exclude_ids: list[str] = Query(default=[], max_length=120),
  with_impressions: bool = False,
  response: Response = None,
  db: Session = Depends(get_db),
  credentials: HTTPAuthorizationCredentials | None = Depends(auth_scheme),
) -> list[dict[str, Any]]:
  u = user_from_token(credentials, db)
  if min_price is not None and max_price is not None and min_price > max_price:
    raise HTTPException(status_code=422, detail="Минимальная цена больше максимальной")
  if any(c not in CATEGORY_GROUPS for c in categories):
    raise HTTPException(status_code=422, detail="Неизвестная категория")
  filters = CatalogFilters(min_price, max_price, tuple(categories), tuple(sizes), tuple(colors))
  def report_empty(reason):
    if response is not None:
      response.headers['X-Modish-Feed-Empty'] = reason

  return _independent_feed_response(db, u, limit=limit, source=source, scenario=scenario,
      filters=filters, exclude_ids=exclude_ids, on_empty=report_empty,
      **({"with_impressions": True} if with_impressions else {}))


@router.get("/products/{product_id}")
def products_get(product_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
  p = db.execute(select(Product).where(Product.id == product_id)).scalar_one_or_none()
  if p is None:
    raise HTTPException(status_code=404, detail="Товар не найден")
  return product_to_api(p)


@router.get("/products/{product_id}/complements")
def product_complements(
  product_id: str,
  limit: int = Query(default=6, ge=1, le=12),
  db: Session = Depends(get_db),
  credentials: HTTPAuthorizationCredentials | None = Depends(auth_scheme),
) -> list[dict[str, Any]]:
  user = user_from_token(credentials, db)
  return _independent_product_read(db, user, operation='complements', product_id=product_id, limit=limit)
