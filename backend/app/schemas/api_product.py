"""Сериализация Product для REST API."""
from __future__ import annotations

from typing import Any
from html import unescape
import hashlib
import json

from ..models import Product
from ..money import as_rubles, json_rubles
from ..catalog_normalize import product_gender_from_model
from ..services.catalog.affiliate_link_service import resolve_outbound_url
from ..services.garment_roles import product_role
from ..services.shop_sizes import numeric_offer_label
from ..services.catalog.stock_freshness import availability_snapshot, stock_observation_problem

# Человекочитаемые названия витрин (source code → подпись в приложении).
_SHOP_LABEL_BY_SOURCE: dict[str, str] = {
  "demo": "Демо",
  "lamoda": "Lamoda",
  "lamoda_ru": "Lamoda",
  "wildberries": "Wildberries",
  "wb": "Wildberries",
  "admitad": "Партнёрский каталог",
  "befree": "Befree",
  "fable": "FABLE",
  "aimclo": "Aim Clo",
  "sportmaster": "Спортмастер",
  "shoppinglive": "Shopping Live",
  "postmeridiem": "Post Meridiem",
  "baon": "BAON",
  "mongolshop": "MONGOLSHOP",
  "serginnetti": "SERGINNETTI",
  "demix": "Demix",
  "tsumoutlet": "TSUM Outlet",
  "vipavenue": "VIP Avenue",
}


def _api_discount_percent(p: Product) -> int | None:
  """Процент скидки для API: из БД или из old_price/price."""
  if p.discount_percent is not None:
    return int(p.discount_percent)
  op = p.old_price
  pr = p.price
  if op is not None and pr is not None and op > pr > 0:
    return int(round(100 * (as_rubles(op) - as_rubles(pr)) / as_rubles(op)))
  return None


def shop_label_for_product(p: Product) -> str:
  code = (p.source or "").strip().lower()
  if code in _SHOP_LABEL_BY_SOURCE:
    return _SHOP_LABEL_BY_SOURCE[code]
  brand = (p.brand or "").strip()
  if brand:
    return brand
  if code:
    return code.replace("_", " ").strip().title() or "Магазин"
  return "Магазин"


def personal_product_to_api(p: Product, fit) -> dict[str, Any]:
  # Only private, revalidated recommendations receive an estimated label.
  from ..services.measurement_sizes import measurement_label, estimate_reason, estimate_basis
  from ..services.personal_size_gate import evaluate_personal_size
  from ..catalog_normalize import normalize_size_token
  item = product_to_api(p)
  label = measurement_label(fit, p)
  if label and item['is_available'] and evaluate_personal_size(p, fit).eligible:
    raw = next((str(v) for v in item['available_sizes']
                if normalize_size_token(str(v).replace(',', '.')) == label), None)
    if raw:
      item['estimated_size'] = raw
      item['size_basis'] = estimate_basis(p, label)
      item['size_notice'] = estimate_reason(fit, p) + {
          'reference': '. Точной сетки модели нет. Сверьте размер перед покупкой.',
          'derived': '. Данные магазина неполные. Уточните размер перед покупкой.',
          'garment': '. На посадку влияют крой и эластичность ткани.',
          'grouped': '. Магазин указывает одну мерку для двух размеров. Сверьте посадку.',
          'waist_only': '. Уточните у магазина обхват бёдер.',
      }.get(item['size_basis'], '. Сверьте посадку с таблицей бренда.')
  return item


def product_to_api(p: Product) -> dict[str, Any]:
  # Saved items and direct links remain accessible, but an old feed snapshot
  # cannot keep advertising availability after its observation expires.
  stock_problem = stock_observation_problem(p)
  availability = availability_snapshot(p)
  label = numeric_offer_label(p) if availability.available else None
  return {
    **({'size_notice': 'Маркировка магазина ' + label.replace('.', ',') +
        '. Перед покупкой сверьте размер с таблицей бренда.'} if label else {}),
    "id": p.id,
    "external_id": p.external_id,
    "offer_id": p.external_id,
    "source": p.source,
    "source_id": p.source_id,
    "title": unescape(p.title or ""),
    "brand": p.brand,
    "category": p.category,
    "outfit_slot": product_role(p),
    "subcategory": p.subcategory,
    "price": json_rubles(p.price),
    "old_price": json_rubles(p.old_price) if p.old_price is not None else None,
    "discount_percent": _api_discount_percent(p),
    "currency": p.currency,
    "availability_status": ("out_of_stock" if stock_problem == "out_of_stock" else
                            "unknown" if stock_problem else p.availability_status),
    "availability_state": availability.state,
    "availability_confidence": availability.confidence,
    "image_url": p.image_url,
    "product_url": resolve_outbound_url(p),
    "outbound_url": resolve_outbound_url(p),
    "affiliate_url": p.affiliate_url,
    "original_url": p.original_url,
    "merchant_category": p.merchant_category,
    "merchant_subcategory": p.merchant_subcategory,
    "available_sizes": p.available_sizes or [],
    "available_sizes_detailed": p.available_sizes_detailed or [],
    "size_system": p.size_system,
    "colors": p.colors or [],
    "color_family": p.color_family,
    "material": p.material,
    "season": p.season,
    "occasion": p.occasion,
    "gender_target": product_gender_from_model(p),
    "fit": p.fit,
    "silhouette": p.silhouette,
    "style_tags": p.style_tags or [],
    "image_quality_score": p.image_quality_score,
    "is_available": availability.available,
    "availability_reason": availability.reason,
    "last_checked_at": p.last_checked_at.isoformat() if p.last_checked_at else None,
    "is_active": bool(p.is_active),
    "last_seen_in_feed_at": p.last_seen_in_feed_at.isoformat() if p.last_seen_in_feed_at else None,
    "is_deleted_from_feed": bool(p.is_deleted_from_feed),
    "shop_label": shop_label_for_product(p),
    "group_id": p.group_id,
    "description": p.description,
    "image_urls": p.image_urls or [],
    "barcode": p.barcode,
    "vendor_code": p.vendor_code,
    "category_external_id": p.category_external_id,
    "category_name": p.category_name,
    "raw_params_json": p.raw_params_json or {},
    # Opaque proof version lets the client invalidate explanations when raw
    # merchant evidence changes without exposing the raw feed to the client.
    "recommendation_evidence_version": hashlib.sha256(json.dumps({
      "feed": p.feed_raw_json or {},
      "params": p.raw_params_json or {},
      "size_options": p.available_sizes_detailed or [],
    }, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode()).hexdigest(),
    "size_original": p.size_original,
    "color_original": p.color_original,
  }
