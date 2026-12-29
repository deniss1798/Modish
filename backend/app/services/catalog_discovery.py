"""Explicit browse-only catalogue; unknown size never becomes a fit claim.

This read service does not initialize profiles, log recommendation exposures or
train taste. Its only relaxed admission rule is exact size matching, and only
callers of the dedicated discovery routes use it.
"""
from __future__ import annotations
from ..money import as_rubles

import base64
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import re

from sqlalchemy import String, cast, func, select

from ..models import ActivationSession, FitProfile, Product, StyleProfile, UserProductState
from ..schemas.api_product import product_to_api
from .activation_policy import EXCLUDED_SOURCES, SEGMENT_BUDGETS
from .catalog.catalog_quality import product_is_feed_eligible
from .catalog.rule_filters import load_rules_by_source_id, product_gender_compatible, product_passes_source_rules
from .catalog.size_resolver import resolve_product_sizes
from .catalog.stock_freshness import availability_snapshot, available_product_conditions
from .garment_roles import product_role
from .outfit_quality import is_sports_item
from .product_identity import product_identity_keys
from .product_search import search_conditions, matches_search_product

DISCOVERY_FEATURE = 'catalogue_discovery_v1'
SIZE_NOTICE = 'Размер нужно уточнить у магазина'
MAX_PRICE = 25000
MIN_PRICE = 300
MAX_PAGE_SIZE = 40
BATCH_SIZE = 200
_ROLES = {'shoes': 'shoes', 'outerwear': 'outerwear', 'tops': 'top',
          'bottoms': 'bottom', 'dresses': 'one_piece'}
_ALLOWED_ROLES = frozenset(_ROLES.values())
_ALIASES = {'обувь': 'shoes', 'верхняя одежда': 'outerwear',
            'верхняя_одежда': 'outerwear', 'верхний_слой': 'outerwear',
            'платья': 'dresses'}


class DiscoveryError(ValueError):
  def __init__(self, message, *, status=422):
    super().__init__(message)
    self.status = status


@dataclass(frozen=True)
class DiscoveryScope:
  gender_target: str | None
  gender_basis: str
  budget_max: int
  budget_basis: str


def _scope(db, user):
  # Browsing never invents a gender or fills in an unconfirmed profile.
  fit = db.scalar(select(FitProfile).where(FitProfile.user_id == user.id))
  gender = getattr(fit, 'gender_target', None)
  gender_confirmed = gender in {'womenswear', 'menswear', 'unisex'}
  budget = getattr(fit, 'budget_max', None)
  if budget is not None and int(budget) > 0:
    maximum, basis = min(MAX_PRICE, int(budget)), 'profile'
  else:
    profile = db.scalar(select(StyleProfile).where(StyleProfile.user_id == user.id))
    segment = getattr(profile, 'price_segment', None)
    maximum = SEGMENT_BUDGETS.get(segment, SEGMENT_BUDGETS['mass'])
    basis = 'profile_segment' if segment in SEGMENT_BUDGETS else 'catalogue_default'
  return DiscoveryScope(gender if gender_confirmed else None,
      'profile' if gender_confirmed else 'missing', maximum, basis)


def _gender_targets(scope):
  if scope.gender_target == 'unisex':
    return {'womenswear', 'menswear', 'unisex'}
  return {scope.gender_target, 'unisex'} if scope.gender_target else set()


def _category(value):
  value = str(value or '').strip().lower()
  value = _ALIASES.get(value, value)
  if value and value not in _ROLES:
    raise DiscoveryError('Неизвестная категория каталога')
  return value


def _hidden(db, user, now):
  ids = set(db.scalars(select(UserProductState.product_id).where(
      UserProductState.user_id == user.id, UserProductState.hidden_until.is_not(None),
      UserProductState.hidden_until > now)))
  activation = db.get(ActivationSession, user.id)
  ids.update(pid for pid, reaction in (getattr(activation, 'swipes_json', None) or {}).items()
             if reaction in {'dislike', 'unavailable'})
  return ids


def _hidden_keys(db, hidden):
  keys = set()
  ids = sorted(hidden)
  for offset in range(0, len(ids), BATCH_SIZE):
    with db.execute(select(Product.id, Product.original_url, Product.source,
            Product.group_id, Product.vendor_code, Product.image_url)
            .where(Product.id.in_(ids[offset:offset + BATCH_SIZE]))) as rows:
      for row in rows:
        keys.update(product_identity_keys(row))
  return keys


def _allowed(product, scope, rules, now, *, category='', minimum=MIN_PRICE, maximum=None):
  source = str(product.source or '').strip().lower()
  if not source or source in EXCLUDED_SOURCES:
    return False
  if str(product.currency or '').upper() not in {'RUB', 'RUR'}:
    return False
  if not minimum <= as_rubles(product.price) <= (scope.budget_max if maximum is None else maximum):
    return False
  if product.gender_target not in _gender_targets(scope) or not product_gender_compatible(product, scope.gender_target):
    return False
  role = product_role(product)
  if role not in _ALLOWED_ROLES or (category and role != _ROLES[category]):
    return False
  return (product_is_feed_eligible(product, checked_at=now)
      and availability_snapshot(product, checked_at=now).available
      and product_passes_source_rules(product, rules) and not is_sports_item(product))


def discovery_product_to_api(product):
  sizes = []
  for size in resolve_product_sizes(product):
    sizes.append({'raw_size': size.raw_size,
        'normalized_size': size.normalized_size if size.known else None,
        'size_system': size.size_system if size.known else 'UNKNOWN',
        'availability': size.availability})
  known_systems = {size['size_system'] for size in sizes}
  # A denormalized legacy system column must not override current evidence.
  system = next(iter(known_systems)) if len(known_systems) == 1 and 'UNKNOWN' not in known_systems else None
  return {**product_to_api(product), 'size_system': system, 'catalogue_discovery': True,
      'size_verification': 'not_verified', 'merchant_sizes': sizes,
      'size_notice': SIZE_NOTICE}


def _variant_key(p):
  # Sharing a photo, URL, group or vendor code alone is not evidence that
  # two offers describe the same colourway at the same price.
  if (p.source not in {'shoppinglive', 'serginnetti'} or not p.original_url
      or not p.original_url.strip() or not p.brand.strip() or not p.title.strip()
      or not isinstance(p.colors, list) or not all(isinstance(c, str) for c in p.colors)):
    return None
  return (p.source_id, p.source, p.brand, p.title, p.original_url, p.image_url,
          p.price, p.currency, tuple(p.colors), p.color_original, p.gender_target,
          p.category, p.group_id, p.vendor_code, product_role(p))


def _unverified_labels(p):
  sizes = resolve_product_sizes(p)
  if not sizes or any(s.reason != 'size_system_unknown' or s.availability != 'available'
                      or not re.fullmatch(r'[0-9]{1,2}(?:[.,]5)?', s.raw_size) for s in sizes):
    return set()
  return {s.raw_size.replace('.', ',') for s in sizes}


def _discovery_cards(db, products, scope, rules, now, hidden_keys):
  """Offer labels for comparison only. Never change stock or fit on the SKU."""
  cards = [discovery_product_to_api(p) for p in products]
  groups = {}
  images = set()
  for product, card in zip(products, cards):
    key = _variant_key(product)
    if key is not None and product_role(product) in _ALLOWED_ROLES:
      labels = _unverified_labels(product)
      if labels:
        groups[key] = (card, labels)
        images.add(product.image_url)
  if not groups:
    return cards
  # One lookup for a page (or detail), even when offers straddle page boundaries.
  query = select(Product).where(Product.source.in_(['shoppinglive', 'serginnetti']),
      Product.image_url.in_(images), *available_product_conditions(checked_at=now))
  with db.scalars(query.execution_options(yield_per=BATCH_SIZE)) as rows:
    for offer in rows:
      group = groups.get(_variant_key(offer))
      if group is None or group[0]['id'] == offer.id:
        continue
      if (not product_identity_keys(offer).isdisjoint(hidden_keys)
          or not _allowed(offer, scope, rules, now)):
        continue
      group[1].update(_unverified_labels(offer))
  for card, labels in groups.values():
    if len(labels) > 1:
      card['catalogue_size_labels'] = sorted(labels, key=lambda s: float(s.replace(',', '.')))
  return cards


def _fingerprint(user, scope, category, q, source, minimum, maximum, hidden):
  values = {'user': user.id, 'gender': scope.gender_target,
      'category': category, 'q': q, 'source': source, 'min': minimum,
      'max': maximum, 'hidden': sorted(hidden)}
  return hashlib.sha256(json.dumps(values, sort_keys=True,
      ensure_ascii=True, separators=(',', ':')).encode()).hexdigest()


def _cursor(after, fingerprint):
  raw = json.dumps({'v': 1, 'after': after, 'scope': fingerprint}, separators=(',', ':')).encode()
  return base64.urlsafe_b64encode(raw).decode().rstrip('=')


def _read_cursor(value, fingerprint):
  if not value:
    return None
  try:
    raw = base64.b64decode(value + '=' * (-len(value) % 4), altchars=b'-_', validate=True)
    data = json.loads(raw)
    if (not isinstance(data, dict) or set(data) != {'v', 'after', 'scope'}
        or data['v'] != 1 or data['scope'] != fingerprint
        or not isinstance(data['after'], str) or not 1 <= len(data['after']) <= 36):
      raise ValueError('Invalid cursor scope')
    return data['after']
  except (ValueError, TypeError, UnicodeDecodeError) as error:
    raise DiscoveryError('Страница каталога изменилась. Обновите каталог.') from error


def _store_label(value):
  return str(value or '').strip().upper().replace(',', '.')


def _has_store_label(product, label):
  # Compare only the literal merchant label, before model deduplication.
  # Never infer the buyer's size system or use these matches for ranking.
  return any(s.availability == 'available' and (s.known or s.reason == 'size_system_unknown')
             and _store_label(s.raw_size) == label for s in resolve_product_sizes(product))


def catalogue_page(db, user, *, category=None, q=None, source=None, merchant_size=None,
                   min_price=None, max_price=None, cursor=None, limit=20):
  merchant_size = _store_label(merchant_size)
  if merchant_size and not re.fullmatch(r'[0-9]{1,2}(?:\.5)?|XXXS|XXS|XS|S|M|L|XL|XXL|XXXL|[2-6]XL', merchant_size):
    raise DiscoveryError('Укажите маркировку магазина, например 48, 38,5 или XL')
  if not 1 <= limit <= MAX_PAGE_SIZE:
    raise DiscoveryError('Размер страницы должен быть от 1 до 40')
  if min_price is not None and min_price < 0 or max_price is not None and max_price < 0:
    raise DiscoveryError('Цена не может быть отрицательной')
  if min_price is not None and max_price is not None and min_price > max_price:
    raise DiscoveryError('Минимальная цена больше максимальной')
  if len(str(q or '')) > 160 or len(str(source or '')) > 64 or len(str(cursor or '')) > 1024:
    raise DiscoveryError('Параметр каталога слишком длинный')
  category, q, source = _category(category), ' '.join(str(q or '').lower().split()), str(source or '').strip().lower()
  scope = _scope(db, user)
  minimum = max(MIN_PRICE, min_price or 0)
  maximum = min(scope.budget_max, max_price if max_price is not None else scope.budget_max)
  if scope.gender_target is None:
    return {'products': [], 'next_cursor': None, 'has_more': False,
        'size_verification': 'not_verified', 'mode': 'catalogue_discovery', 'personalized': False,
        'scope': {'gender_target': None, 'gender_basis': scope.gender_basis,
                  'budget_max': maximum, 'budget_basis': scope.budget_basis}}
  now = datetime.now(timezone.utc)
  hidden = _hidden(db, user, now)
  fingerprint = _fingerprint(user, scope, category, q, source, minimum, maximum, hidden)
  if merchant_size:
    fingerprint = hashlib.sha256(f'{fingerprint}:{merchant_size}'.encode()).hexdigest()
  after = _read_cursor(cursor, fingerprint)
  query = select(Product).where(*available_product_conditions(checked_at=now),
      Product.gender_target.in_(_gender_targets(scope)),
      Product.price.between(minimum, maximum),
      func.upper(Product.currency).in_(['RUB', 'RUR']),
      func.lower(func.trim(Product.source)).not_in(EXCLUDED_SOURCES))
  if merchant_size:
    # Narrow the streamed candidates in SQL. Full evidence is checked below.
    token = merchant_size.split('.')[0]
    query = query.where(func.upper(cast(Product.available_sizes, String)).contains(token))
  if source:
    query = query.where(func.lower(func.trim(Product.source)) == source)
  if q:
    query = query.where(*search_conditions(q))
  rules = load_rules_by_source_id(db)
  hidden_keys = _hidden_keys(db, hidden)
  seen = hidden_keys.copy()
  products = []
  cursor_valid = after is None
  last_id = None
  has_more = False
  # Reconstruct prior visible identities in bounded ORM batches rather than
  # carrying an ever-growing client cursor or a process-local pagination cache.
  # Identity strings are O(admitted prefix), and late pages rescan that prefix.
  with db.scalars(query.order_by(Product.id).execution_options(yield_per=BATCH_SIZE)) as rows:
    for product in rows:
      if not matches_search_product(product, q):
        continue
      if product.id in hidden or not _allowed(product, scope, rules, now,
          category=category, minimum=minimum, maximum=maximum):
        continue
      if merchant_size and not _has_store_label(product, merchant_size):
        continue
      keys = product_identity_keys(product)
      if keys & seen:
        continue
      seen.update(keys)
      if after is not None and product.id <= after:
        if product.id == after:
          cursor_valid = True
        continue
      if not cursor_valid:
        raise DiscoveryError('Страница каталога изменилась. Обновите каталог.')
      if len(products) == limit:
        has_more = True
        break
      products.append(product)
      last_id = product.id
  if not cursor_valid:
    raise DiscoveryError('Страница каталога изменилась. Обновите каталог.')
  cards = _discovery_cards(db, products, scope, rules, now, hidden_keys)
  return {'merchant_size': merchant_size, 'products': cards, 'next_cursor': _cursor(last_id, fingerprint) if has_more else None,
      'has_more': has_more, 'size_verification': 'not_verified',
      'mode': 'catalogue_discovery', 'personalized': False,
      'scope': {'gender_target': scope.gender_target, 'gender_basis': scope.gender_basis,
                'budget_max': maximum, 'budget_basis': scope.budget_basis}}


def catalogue_detail(db, user, product_id):
  scope = _scope(db, user)
  now = datetime.now(timezone.utc)
  product = db.get(Product, product_id)
  rules = load_rules_by_source_id(db)
  if product is None or not _allowed(product, scope, rules, now):
    raise DiscoveryError('Товар временно недоступен', status=404)
  hidden = _hidden(db, user, now)
  hidden_keys = _hidden_keys(db, hidden)
  if product.id in hidden or product_identity_keys(product) & hidden_keys:
    raise DiscoveryError('Товар временно недоступен', status=404)
  return _discovery_cards(db, [product], scope, rules, now, hidden_keys)[0]
