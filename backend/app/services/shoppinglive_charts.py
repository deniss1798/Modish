"""Shopping Live women's label evidence. See docs/modish2/shoppinglive-charts.md.

Rows refer to the displayed Russian column, never to the German column.
Bounds are centimetres. A single nominal measurement has a 2 cm tolerance.
"""
from bisect import bisect_left
from statistics import median

from .shoppinglive_models import DERIVED_INSOLES, FIRST_SIZE, GARMENT_WIDTHS, MODEL_INSOLES


# Reference garment charts, indexed by a representative store article.
# Numbers in each row are chest, waist and hips. Exclude apparent misprints.
def _rows(start, text):
    def extent(token):
        if token == '?':
            return None
        parts = token.split('-')
        if len(parts) == 1:
            return float(token) - 2, float(token) + 2
        low, high = map(float, parts)
        if low > high:
            raise ValueError(token)
        return low, high

    rows = []
    for i, line in enumerate(text.strip().splitlines()):
        fields = line.split()
        if len(fields) != 3:
            raise ValueError(line)
        label = str(start + 2*i) if isinstance(start, int) else start[i]
        rows.append((label, tuple(map(extent, fields))))
    return tuple(rows)


# One shop publishes the same numeric and grouped charts on many labels.
STANDARD = _rows(42, """
84 66 92
88 70 96
92 74 100
96 78 104
100 82 108
104 86 112
108 90 116
112 94 120
116 98 124
120 102 128
""")
LETTERS = ('S', 'M', 'L', 'XL', 'XXL', 'XXXL')
GROUPED = _rows(LETTERS, """
84-89 66-71 92-97
90-97 72-79 98-105
98-105 80-87 106-113
106-113 88-95 114-121
114-120 96-102 122-128
""")
SHARED = {
    'helena vera': 201869, 'nominee': 207112, 'calin doux': 200257,
    'lilly bennet': 214141, 'passegiata': 200661, 'la lindeza': 216532,
    'a la tete': 201571, 'sei tu': 217112, 'eva cambru': 211672,
    'harmonia sensuum': 191905, 'mitica luna': 185393, 'kioro by shopping live': 208483,
    'soufflé': 191505, 'villosa': 184943, 'pill': 185058, 'pais': 181166,
    'pais verde': 181285,
}
# Partial or grouped Russian labels alone cannot distinguish the individual
# numeric variants. Use an explicitly identified shop reference in that case.
REFERENCE_ONLY = {'eiszeit', 'fabretti', 'maria bellentani', 'peruzzi', 'lia berti', "donna d'oro"}
CHARTS = {
    'monari': _rows(40, """
79-83 63-67 86-90
84-88 68-72 91-95
89-93 73-77 96-100
94-98 78-82 101-105
99-103 83-87 106-110
104-109 88-93 111-116
110-115 94-99 117-122
"""),
    'rabe': _rows(42, """
84 68 90
88 72 94
92 74 98
96 80 102
100 84 106
104 88 110
110 94 116
116 100 122
122 106 128
128 112 134
"""),
    'bulmer': _rows(44, """
86-90 68-72 94-98
90-94 72-76 98-102
94-98 76-80 102-106
98-102 80-84 106-110
102-106 84-88 110-114
106-110 88-92 114-118
110-116 ? 118-122
"""),
    'barbara lebek': _rows(42, """
84-88 67-72 92-96
89-92 73-76 97-100
93-96 77-81 101-104
97-100 82-86 105-108
101-104 87-91 109-112
105-110 91-95 113-116
111-116 96-101 117-122
117-122 102-107 123-128
123-128 108-113 129-134
"""),
    'olsen': _rows(44, """
88-91 70-73 96-99
92-95 74-77 100-103
97-101 78-82 104-108
102-106 83-87 109-113
107-111 88-93 114-118
112-116 94-98 119-123
"""),
    'lecomte': _rows(42, """
83-87 65-69 86-90
88-92 70-74 91-95
93-97 75-79 96-100
98-102 80-84 101-105
103-107 85-89 106-110
108-112 90-95 111-116
114-119 96-101 117-122
120-126 102-108 123-129
127-133 109-115 130-136
134-140 116-122 137-143
141-147 123-129 144-150
"""),
    'frapp': _rows(50, """
99-103 85-89 109-113
104-108 90-94 114-118
109-113 95-99 119-123
114-119 100-105 124-129
120-124 106-110 130-134
125-129 111-115 135-139
130-134 116-120 140-144
"""),
    'bianca': _rows(44, """
84-87 71-73 94-96
88-92 74-76 97-99
93-97 77-80 100-103
98-102 81-85 104-108
103-107 86-90 109-113
108-113 91-95 114-118
114-119 96-101 119-123
"""),
    'smashed lemon': _rows(42, """
83-85 66-68 90-92
87-89 70-72 94-96
91-93 74-76 98-100
95-98 78-80 102-105
100-103 82-85 107-110
105-108 87-90 112-115
110-113 92-95 117-120
115-118 97-98 122-125
"""),
    'frieda & freddies': _rows(42, """
83-86 67-70 93-95
87-90 71-74 96-99
91-94 75-78 100-103
95-98 79-82 104-107
99-102 83-86 108-111
103-107 87-90 112-116
108-113 91-96 117-122
114-119 97-102 123-128
"""),
    'glenfield': _rows(44, """
86-89 66-70 92-96
90-93 70-74 96-100
94-97 74-78 100-104
98-102 78-82 104-108
103-107 82-86 108-112
108-112 87-91 113-117
"""),
    'bluebeery': _rows(46, """
93-96 77-80 100-103
97-100 81-85 104-108
102-106 86-90 109-113
107-112 91-96 114-119
113-118 97-102 120-126
119-124 103-108 126-131
"""),
    'mat fashion': _rows(48, """
94-98 74-78 102-106
98-102 78-82 106-110
103-106 82-86.5 110-114
106-110 86.5-91.5 114-118
110-114 91.5-96.5 118-122
114-118 96.5-101.5 122-126
118-122 101.5-106.5 126-130
122-126 106.5-111.5 130-134
"""),
    'riani': _rows(42, """
86 70 94
90 74 98
95 79 103
100 84 108
106 90 114
112 96 120
118.5 102.5 126.5
"""),
    'sani blu': _rows(40, """
84-88 67-72 92-96
88-92 72-76 96-100
92-96 76-80 100-104
96-100 80-86 104-108
100-106 86-92 108-114
106-112 92-98 114-120
112-118 98-104 120-128
"""),
    'district': _rows(44, """
88-91 72-75 96-99
92-95 76-79 100-102
96-99 80-84 103-105
100-103 85-88 106-108
104-109 89-95 109-113
109-113 96-100 114-117
113-116 100-105 118-121
"""),
    'milestone': _rows(42, """
78-81 63-65 88-91
82-85 66-69 92-95
86-89 70-73 96-98
90-93 74-77 99-101
94-97 78-81 102-104
98-102 82-85 105-108
103-106 86-89 109-117
"""),
    'unq': _rows(40, """
80-84 62-66 88-92
84-88 66-70 92-96
88-92 70-74 96-100
92-96 74-78 100-104
96-100 78-82 104-108
100-104 82-86 108-112
104-108 86-90 112-116
108-112 90-94 116-120
"""),
}
CHARTS['doris streich'] = CHARTS['fiora blue'] = CHARTS['lecomte']
CHARTS['via appia due'] = CHARTS['frapp']
CHARTS.update(dict.fromkeys(SHARED.keys() | REFERENCE_ONLY, STANDARD))
LETTER_CHARTS = dict.fromkeys(SHARED, GROUPED)
LETTER_CHARTS['lia berti'] = _rows(LETTERS, """
84-88 64-68 92-96
92-96 72-76 100-104
100-104 80-84 108-112
108-112 89-94 116-120
116-120 99-104 124-128
""")
LETTER_CHARTS["donna d'oro"] = _rows(LETTERS, """
86-90 66-70 94-98
94-98 74-78 102-106
102-106 82-86 110-114
110-114 90-94 118-122
118-122 98-102 126-130
""")
# Here the feed uses only the first number of each paired label.
CHARTS['schlankstutz'] = _rows(('42','46','50','54','58','62'), """
83-92 65-74 86-95
93-102 75-84 95-105
103-113 85-95 106-116
114-126 96-108 117-129
127-140 109-122 130-143
141-147 123-129 144-150
""")
LETTER_CHARTS['schlankstutz'] = tuple(zip(LETTERS, (bounds for _, bounds in CHARTS['schlankstutz'])))

# A pair such as 46/48 can appear as either one offer (46) or two
# distinct labels. Never infer which format is used from current stock.
def _paired(rows, split):
    result = []
    for i, (_, bounds) in enumerate(rows):
        label = 42 + i * 4
        if not split:
            result.append((str(label), bounds))
            continue
        result.append((str(label), tuple((lo, (lo + hi) / 2) for lo, hi in bounds)))
        result.append((str(label + 2), tuple(((lo + hi) / 2, hi) for lo, hi in bounds)))
    return tuple(result)


def _garment_rows(slot, widths):
    # A garment includes ease. Estimate the typical allowance per axis
    # across this cut, then blend its grading with the RU size centres.
    # Limit corrections to 2 cm and keep missing axes at their RU bounds.
    standard = dict(STANDARD)
    labels = [str(row[0]) for row in widths]
    bounds = [list(standard[label]) for label in labels]
    axes = {'top': (0,), 'bottom': (1, 2), 'one_piece': (0, 1)}[slot]
    for column, axis in enumerate(axes, 1):
        centres = [sum(row[axis]) / 2 for row in bounds]
        offsets = [2 * row[column] - base if row[column] is not None else None
                   for row, base in zip(widths, centres)]
        allowance = median(value for value in offsets if value is not None)
        for i, value in enumerate(offsets):
            if value is not None:
                centres[i] += max(-2, min(2, (value - allowance) / 2))
                if axis != 1 and widths[i][column] is not None:
                    # No evidence of stretch at bust or hips. The garment
                    # circumference caps this estimate even on narrow cuts.
                    centres[i] = min(centres[i], 2 * widths[i][column] - 2)
        for i, centre in enumerate(centres):
            # Leave gaps for absent rows. A missing size must not increase
            # the chance of recommending its neighbour.
            lo, hi = centre - 2, centre + 2
            if i and widths[i][0] == widths[i-1][0] + 2:
                lo = (centres[i-1] + centre) / 2
            if i + 1 < len(widths) and widths[i+1][0] == widths[i][0] + 2:
                hi = (centre + centres[i+1]) / 2
            if axis != 1 and widths[i][column] is not None:
                hi = min(hi, 2 * widths[i][column])
            bounds[i][axis] = lo, hi
    return tuple((label, tuple(row)) for label, row in zip(labels, bounds))


# Compiled once. Model keys always include the brand. Separate the source of
# each label from its bounds so an inferred endpoint cannot regrade a series.
MODEL_CHARTS = {(brand, model): _garment_rows(slot, widths)
                for (brand, model, slot), widths in GARMENT_WIDTHS.items()}
MODEL_SLOTS = {(brand, model): slot for brand, model, slot in GARMENT_WIDTHS}
MODEL_BASIS = dict.fromkeys(MODEL_CHARTS, 'garment')
LABEL_BASIS = {('eiszeit', '216615', '52'): 'derived',
               ('eiszeit', '198662', '58'): 'derived'}


def _register(brand, articles, rows, basis, *, slot=None, endpoint=None):
    for model in articles.split():
        key = brand, model
        if key in MODEL_CHARTS:
            raise ValueError(key)
        MODEL_CHARTS[key] = rows
        MODEL_BASIS[key] = basis
        if slot:
            MODEL_SLOTS[key] = slot
        if endpoint:
            LABEL_BASIS[brand, model, rows[-1][0]] = endpoint


_lia = LETTER_CHARTS['lia berti']
_register('lia berti', '182969 180857 182162 184590 171117 174406', _paired(_lia, False), 'grouped')
_register('lia berti', '182970 176957 183136 174405', _paired(_lia, True), 'grouped')
_register('monari', '203463', _paired(_lia, True), 'grouped')
_register('peruzzi', '217170', _paired(_lia, True), 'grouped')
_register("donna d'oro", '191793 184598 191848 191853 185775 187922 188611 191845 184602 188606 191020 191792 192159',
          _paired(LETTER_CHARTS["donna d'oro"], False), 'grouped')
# The retailer only gives paired waist ranges for these trousers.
_register('maria bellentani', '177230',
          _rows(42, """
? 66-68 92
? 68-70 96
? 74-76 100
? 76-78 104
? 82-84 108
? 84-86 112
? 90-92 116
? 92-94 120
? 98-100 124
? 100-102 128
"""),
          'waist_only', slot='bottom')

# These nine Russian columns start two labels higher than the usual chart.
_register('bluebeery', '204885 204886 204887 204888 204889 204890 204891 204892 204893',
          _rows(48, """
93-96 77-80 100-103
97-100 81-85 104-108
102-106 86-90 109-113
107-112 91-96 114-119
113-118 97-102 120-126
119-124 103-108 127-132
"""), 'brand')
_register('bluebeery', '216308 216319 216320 216323 216336 216344',
          CHARTS['bluebeery'] + _rows(58, '125-128 ? ?'), 'brand', slot='top', endpoint='derived')
_register('unq', '191807 191809 191815 191816',
          CHARTS['unq'] + _rows(56, '? 94-98 120-124'), 'brand', slot='bottom', endpoint='derived')
_register('glenfield', '219523 219533 219534 219587 219590',
          CHARTS['glenfield'] + _rows(56, '113-118 92-96 118-123'), 'brand', endpoint='derived')

# Paired knitwear labels, using the first number of each pair.
_pair_tops = _rows(('38', '42', '46', '50'), """
74-81 ? ?
82-89 ? ?
90-97 ? ?
98-105 ? ?
""")
_register('pais', '181166 181169', _pair_tops, 'derived', slot='top')
_register('pais verde', '179464', _pair_tops, 'derived', slot='top')
# Explicit relaxed/stretched waistband and hip widths. Allow up to 4 cm
# of hip ease. The usual numeric shop grid is a poor match for this cut.
_register('mitica luna', '191513', _rows(38, """
? 69-78 88-92
? 72-81 92-96
? 75-84 96-100
? 78-87 100-104
? 82-91 104-108
? 86-95 108-112
? 90-99 112-116
? 94-103 116-120
? 98-107 120-124
? 102-111 124-128
"""), 'garment', slot='bottom')


# Model measurements in millimetres. Never promote one insole to a brand rule.
# Keys use the six-digit article prefix of the nine-digit SL offer ID.
INSOLES = {
    ("donna d'oro", "200438"): (237,242,247,252,257,262),
    ("donna d'oro", "194695"): (241,247,254,260,267,273),
    ("donna d'oro", "191214"): (235,240,245,250,255,260),
    ("donna d'oro", "200281"): (229,235,241,247,253,259),
    ('covani', '217287'): (238,243,248,253,258,263),
    ('covani', '198069'): (239,244,250,254,261,266),
    ('suave', '195704'): (223,232,240,249,257,266,274),
    ('suave', '201902'): (229,236,245,250,255,259,265),
    **MODEL_INSOLES,
    ('la giostra', '212105'): (240,247,254,261,268,275),
    ('la giostra', '199606'): (232,240,248,256,264,272),
    ('villosa', '215399'): (234,241,248,255,262,269),
    ('villosa', '215395'): (234,240,246,252,258,264),
    ('axa', '218013'): (210,220,230,240,250,260,270),
    ('axa', '218019'): (210,220,230,240,250,260,270),
    ('axa', '214128'): (225,230,235,240,245,250),
    ('dfc relax', '201273'): (235,242,249,256,263,270,277),
    ('piesanto', '216836'): (242,249,257,263,274,278),
    ('elena', '215313'): (231,238,245,252,259,266,273),
    ('парижская коммуна', '198312'): (240,246,253,259,266,272),
    ('grunberg', '190908'): (238,244,250,255,262,268),
    ('passegiata', '183890'): (240,245,250,255,260,265),
    ('calin doux', '187801'): (237,241,247,251,257,262),
    ('mitica luna', '184390'): (240,245,250,255,260,265),
    ('nominee', '187759'): (236,240,245,251,256,260),
    ('pais', '163653'): (240,245,250,255,260,265),
    ('vibro walk', '120655'): (None,225),
    ('peter kaiser', '204961'): (235,238,241,244,248,252,256,260,266),
}
SHOE_BRANDS = {brand for brand, _ in INSOLES} - {'peter kaiser'}
_PETER_KAISER = ('37','37.5','38','38.5','39','40','40.5','41','42')
# Indicative, whole-label European grading only. No relabelling of raw
# merchant data. Restrict to reviewed sources, never use as a universal gate.
_REFERENCE_MM = (215, 220, 225, 235, 240, 245, 255, 260, 265, 275, 280, 285, 295, 300)


def article(product):
    raw = str(getattr(product, 'external_id', '') or '')
    return raw[:6] if len(raw) == 9 and raw.isascii() and raw.isdigit() else ''


def _insole_label(brand, lengths, foot, first_size=36):
    # The shop advises 5–10 mm of clearance. Prefer the middle, then larger.
    candidates = [(abs(mm - foot - 7.5), -mm, i) for i, mm in enumerate(lengths)
                  if mm is not None and 5 <= mm - foot <= 10]
    if not candidates:
        return ''
    index = min(candidates)[2]
    return _PETER_KAISER[index] if brand == 'peter kaiser' else str(first_size + index)


def _clothing_label(rows, axes, values):
    # Match the entire measurement vector to one row, without averaging
    # incompatible sizes. On a shared boundary prefer the larger label.
    for label, bounds in reversed(rows):
        if all(bounds[i] is not None and bounds[i][0] <= values[i] <= bounds[i][1] for i in axes):
            return label
    return ''


def add_estimates(result, values, slot_axes):
    for slot, axes in slot_axes.items():
        if any(values[i] is None for i in axes):
            continue
        result['sl_reference', '*', slot] = _clothing_label(STANDARD, axes, values)
        for key, rows in MODEL_CHARTS.items():
            if MODEL_SLOTS.get(key, slot) == slot:
                result['sl_cut', key, slot] = _clothing_label(rows, axes, values)
        for family, charts in (('sl_numeric', CHARTS), ('sl_letter', LETTER_CHARTS)):
            for brand, rows in charts.items():
                result[family, brand, slot] = _clothing_label(rows, axes, values)
    if values[-1] is not None:
        foot = round(values[-1] * 10, 6)
        for key, lengths in INSOLES.items():
            result['sl_model', key, 'shoes'] = _insole_label(key[0], lengths, foot, FIRST_SIZE.get(key, 36))
        if _REFERENCE_MM[0] <= foot <= _REFERENCE_MM[-1]:
            label = str(34 + bisect_left(_REFERENCE_MM, foot))
        else:
            label = ''
        result['sl_reference', '*', 'shoes'] = label


def chart_key(product, brand, slot):
    if slot == 'shoes':
        key = (brand, article(product))
        if key in INSOLES:
            return 'sl_model', key, slot
        if brand in SHOE_BRANDS:
            return 'sl_reference', '*', slot
        return 'shoppinglive', brand, slot
    sizes = getattr(product, 'available_sizes', None)
    if isinstance(sizes, (tuple, list)) and len(sizes) == 1 and str(sizes[0]).isalpha():
        return 'sl_letter', brand, slot
    key = brand, article(product)
    if key in MODEL_CHARTS and MODEL_SLOTS.get(key, slot) == slot:
        return 'sl_cut', key, slot
    return 'sl_numeric', brand, slot
