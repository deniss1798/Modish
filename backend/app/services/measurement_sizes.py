"""Garment-specific estimates from body measurements in cm, not unit conversions.

See docs/modish2/measurement-sizes.md and shoppinglive-charts.md for scope and sources.
An absent key means no applicable chart or insufficient measurements.
A present empty result means the measurements rule this chart out.
"""
from bisect import bisect_left
from math import isfinite

from ..catalog_normalize import normalize_category
from .garment_roles import product_role
from . import shoppinglive_charts as sl

# Label, bust, waist and hips. Numeric denim variants have their own chart below.
_CLOTHING = {
    ('serginnetti', 'serginnetti'): (
        ('40', 80, 62, 88), ('42', 84, 66, 92), ('44', 88, 70, 96),
        ('46', 92, 74, 100), ('48', 96, 78, 104), ('50', 100, 82, 108),
        ('52', 104, 86, 112), ('54', 108, 90, 116),
        ('56', 112, 94, 120)),  # One inferred step beyond the published table.
    ('baon', 'baon'): (
        ('XXS', 80, 60, 88), ('XS', 84, 64, 92), ('S', 88, 68, 96),
        ('M', 92, 70, 100), ('L', 96, 74, 104), ('XL', 100, 79, 108),
        ('XXL', 104, 83, 112), ('XXXL', 108, 88, 116),
        ('4XL', 112, 93, 120), ('5XL', 116, 98, 124)),
    ('postmeridiem', 'post meridiem'): (
        ('XS', 81, 61, 89), ('S', 85, 65, 93), ('M', 89, 69, 97),
        ('L', 93, 73, 101), ('XL', 97, 77, 105)),
}

# Foot length, not insole length. Preserve brand-specific half steps.
_SHOES = {
    'peter kaiser': ((21.4, 21.8, 22.2, 22.6, 23.1, 23.5, 23.9, 24.3,
                      24.8, 25.2, 25.6, 26.4, 26.5, 26.9, 27.3),
                     (34.5, 35, 35.5, 36, 37, 37.5, 38, 38.5, 39,
                      40, 40.5, 41, 42, 42.5, 43)),
    'ara': ((21.8, 22.3, 22.8, 23.2, 23.7, 24.1, 24.5, 25, 25.4, 25.8,
             26.3, 26.6, 27, 27.5, 28, 28.3, 28.8, 29.1, 29.7, 30),
            (35, 35.5, 36, 37, 37.5, 38, 38.5, 39, 40, 41,
             41.5, 42, 42.5, 43, 43.5, 44, 45, 45.5, 46, 47)),
    'caprice': ((22.5, 22.9, 23.6, 23.9, 24.4, 24.7, 25.1, 25.7, 26, 26.4, 27),
                (35.5, 36, 37, 37.5, 38, 38.5, 39, 40, 40.5, 41, 42)),
    'tamaris': ((21.8, 22.5, 23.1, 23.8, 24.5, 25.1, 25.8, 26.5, 27.1, 27.8, 28.5),
                range(35, 46)),
    'marco tozzi': ((21.8, 22.5, 23.2, 23.8, 24.5, 25.1, 25.8, 26.5, 27.2, 27.8, 28.5, 29.5),
                    range(35, 47)),
}
_FIELDS = ('chest_cm', 'waist_cm', 'hips_cm', 'foot_length_cm')
_AXES = {'top': (0,), 'bottom': (1, 2), 'one_piece': (0, 1, 2)}


def _closest(rows, axes, values):
    # Stay inside the published domain. Reject incompatible proportions
    # instead of averaging a tight waist and loose hips into a false match.
    if any(not rows[0][i+1] <= values[i] <= rows[-1][i+1] for i in axes):
        return ''
    def distance(row):
        errors = [abs(row[i+1] - values[i]) for i in axes]
        return max(errors), sum(errors), -row[axes[0]+1]
    row = min(rows, key=distance)
    return row[0] if distance(row)[0] <= 2 else ''


# Primary BAON denim labels only. The published rows have unequal
# lengths at the high end, so stop at 32, the last label in this feed.
_DENIM = tuple((str(25+i), None, 60 + i*2.5, 88 + i*2.5) for i in range(8))


DENIM_PAIRS = dict(zip((r[0] for r in _DENIM), ('40','42','42','44','46','46','48','50'), strict=True))


class ChartEstimates(dict):
    # The thin pass needs only the union of possible labels, not one SQL
    # condition per brand or a scan over every chart for every product.
    tokens = ()


def _compute(values):
    result = ChartEstimates()
    for slot, axes in _AXES.items():
        if all(values[i] is not None for i in axes):
            for (source, brand), rows in _CLOTHING.items():
                result[source, brand, slot] = _closest(rows, axes, values)
    foot = values[-1]
    if foot is not None:
        for brand, (lengths, labels) in _SHOES.items():
            label = str(labels[bisect_left(lengths, foot)]) if lengths[0] <= foot <= lengths[-1] else ''
            result['shoppinglive', brand, 'shoes'] = label
    if values[1] is not None and values[2] is not None:
        result['baon_denim', 'baon', 'bottom'] = _closest(_DENIM, (1, 2), values)
    sl.add_estimates(result, values, _AXES)
    result.tokens = tuple(sorted(set(result.values()) - {''}))
    return result


def estimates(fit):
    data = getattr(fit, 'body_measurements_json', None)
    if not data or not isinstance(data, dict) or getattr(fit, 'gender_target', None) != 'womenswear':
        return {}
    values = tuple(data.get(k) for k in _FIELDS)
    if any(v is not None and (type(v) not in (int, float) or not isfinite(v)) for v in values):
        return {}
    # Only cache on this request's profile instance. Never put body data in
    # a shared LRU, a recommendation payload, analytics or a product record.
    cache = getattr(fit, '_chart_estimates', None)
    if cache and cache[0] == values:
        return cache[1]
    result = _compute(values)
    if hasattr(fit, '_sa_instance_state'):
        fit._chart_estimates = (values, result)
    return result


def covered_slots(fit):
    return {slot for (_, _, slot), label in estimates(fit).items() if label}


def measurement_label(fit, product, slot=None):
    labels = estimates(fit)
    if not labels:
        return None
    source = getattr(product, 'source', None)
    brand = ' '.join(str(getattr(product, 'brand', '') or '').casefold().split())
    slot = slot or product_role(product)
    if slot == 'outerwear':
        slot = 'top'
    if source == 'shoppinglive':
        return labels.get(sl.chart_key(product, brand, slot))
    if source == 'baon' and slot == 'bottom':
        category = normalize_category(product.category or '')
        sizes = getattr(product, 'available_sizes', None)
        if category in {'джинсы', 'шорты'} and isinstance(sizes, (tuple, list)) and sizes:
            if str(sizes[0]) in DENIM_PAIRS:
                return labels.get(('baon_denim', brand, slot))
        if category == 'джинсы':
            return None
    return labels.get((source, brand, slot))


def estimate_basis(product, label=None):
    sizes = getattr(product, 'available_sizes', None)
    if label is None and isinstance(sizes, (tuple, list)) and len(sizes) == 1:
        label = str(sizes[0])
    brand = ' '.join((product.brand or '').casefold().split())
    if product.source != 'shoppinglive':
        if product.source == brand == 'serginnetti' and label == '56':
            return 'derived'
        return 'brand'
    slot = product_role(product)
    family, key, _ = sl.chart_key(product, brand, 'top' if slot == 'outerwear' else slot)
    if family == 'sl_model':
        return 'derived' if label in sl.DERIVED_INSOLES.get(key, ()) else 'insole'
    if family == 'sl_cut':
        return sl.LABEL_BASIS.get((*key, label), sl.MODEL_BASIS[key])
    if family == 'sl_reference' or (family == 'sl_numeric' and brand in sl.REFERENCE_ONLY):
        return 'reference'
    return 'brand'


def estimate_reason(fit, product):
    label = measurement_label(fit, product)
    if label:
        basis = estimate_basis(product, label)
        prefix = {
            'reference': 'По общей сетке',
            'insole': 'По стельке модели',
            'derived': 'Расчётный размер',
            'garment': 'По обмерам вещи и сетке',
            'grouped': 'По сдвоенному размеру',
            'waist_only': 'По талии и общей сетке бёдер',
        }.get(basis, 'По вашим меркам')
        return prefix + ' ≈ ' + label.replace('.', ',')
    return None


def apply_measurements(fit, changes):
    if changes is None:
        return False
    current = fit.body_measurements_json or {}
    updated = {**current, **changes}
    updated = {key: value for key, value in updated.items() if value is not None}
    fit.body_measurements_json = updated
    return current != updated
