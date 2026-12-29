"""Explicit per-shop Fit choices. Never infer a national size from a numeral."""
from ..catalog_normalize import normalize_category
from .measurement_sizes import DENIM_PAIRS, estimates, measurement_label
from .catalog.size_resolver import resolve_product_sizes
from .catalog.stock_freshness import positive_shop_stock

_CLOTHES = ('top', 'bottom', 'one_piece')
_LETTERS = ['XXS', 'XS', 'S', 'M', 'L', 'XL', 'XXL', 'XXXL']
# Selectable labels, not conversions or promises of stock.
SHOP_OPTIONS = {
    'shoppinglive': {**{slot: [str(i) for i in range(38, 63, 2)] for slot in _CLOTHES},
                     'shoes': [f'{i / 2:g}' for i in range(68, 95)]},
    'serginnetti': {slot: [str(i) for i in range(40, 57, 2)] for slot in _CLOTHES},
    'baon': {slot: _LETTERS for slot in _CLOTHES},
    'postmeridiem': {slot: _LETTERS for slot in _CLOTHES},
}


def valid_shop_label(source, slot, label):
    return isinstance(label, str) and label in SHOP_OPTIONS.get(source, {}).get(slot, ())


def shop_choices(fit):
    constraints = getattr(fit, 'style_constraints', None)
    data = constraints.get('shop_sizes') if isinstance(constraints, dict) else None
    return data if isinstance(data, dict) else {}


def shop_tokens(fit):
    yield from getattr(estimates(fit), 'tokens', ())
    for source, slots in shop_choices(fit).items():
        if isinstance(slots, dict):
            for slot, label in slots.items():
                if valid_shop_label(source, slot, label):
                    yield label


def selected_label(fit, product, slot):
    estimated = measurement_label(fit, product, slot)
    if estimated is not None:
        return estimated
    source = getattr(product, 'source', None)
    choices = shop_choices(fit).get(source)
    if not isinstance(choices, dict):
        return None
    if slot == 'outerwear':
        slot = 'top'
    label = choices.get(slot)
    return label if valid_shop_label(source, slot, label) else None


def _clean(value):
    return str(value or '').strip().replace(',', '.')


def _params_agree(product, label):
    params = getattr(product, 'raw_params_json', None)
    if params is None:
        return True
    return isinstance(params, dict) and all(
        _clean(params[key]) == label for key in ('param_размер', 'Размер') if key in params)


def verified_sl_variant(product, label):
    raw = getattr(product, 'feed_raw_json', None)
    if not isinstance(raw, dict) or str(raw.get('available')).lower() not in ('true', '1'):
        return False
    sizes = getattr(product, 'available_sizes', None)
    if not isinstance(sizes, (tuple, list)) or len(sizes) != 1 or positive_shop_stock(product) is not True:
        return False
    evidence = (sizes[0], raw.get('sizes'), raw.get('param_размер'),
                getattr(product, 'size_original', None))
    return all(_clean(value) == label for value in evidence) and _params_agree(product, label)


def numeric_offer_label(product):
    """Validate one merchant variant without treating linked labels as separate stock."""
    source = getattr(product, 'source', None)
    if source not in ('shoppinglive', 'serginnetti', 'baon'):
        return None
    raw = getattr(product, 'feed_raw_json', None)
    if not isinstance(raw, dict) or str(raw.get('available')).lower() not in ('true', '1'):
        return None
    sizes = resolve_product_sizes(product)
    if source == 'baon':
        # The paired field is a single variant, not two interchangeable
        # labels. Use only its corroborated primary denim number.
        if len(sizes) != 2 or any(s.reason != 'size_system_unknown' or
                s.availability != 'available' for s in sizes):
            return None
        first, second = (s.raw_size for s in sizes)
        if (normalize_category(product.category or '') not in {'джинсы', 'шорты'}
                or str(getattr(product, 'brand', '')).strip().casefold() != 'baon'
                or DENIM_PAIRS.get(first) != second or not _params_agree(product, first)
                or raw.get('sizes') != first + '|' + second
                or str(raw.get('param_размер')) != first
                or str(getattr(product, 'size_original', '')) != first):
            return None
        return first
    if len(sizes) != 1:
        return None
    size = sizes[0]
    if size.reason != 'size_system_unknown' or size.availability != 'available':
        return None
    label = _clean(size.raw_size)
    if source == 'shoppinglive':
        return label if verified_sl_variant(product, label) else None
    if any(_clean(value) != label for value in (raw.get('sizes'), raw.get('param_размер'),
            getattr(product, 'size_original', None))):
        return None
    return label
