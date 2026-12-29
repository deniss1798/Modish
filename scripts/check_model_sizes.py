"""Replay the 6,208 affected offers offline with synthetic measurements and positive stock."""

import csv
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / 'docs' / 'modish2' / 'model-size-sources.csv'
CATEGORIES = {
    'top': ('Рубашка', 'рубашки'), 'bottom': ('Брюки', 'брюки'),
    'outerwear': ('Пальто', 'пальто'), 'one_piece': ('Платье', 'платья'),
    'shoes': ('Лоферы', 'обувь'),
}


def offer(row, label):
    title, category = CATEGORIES[row['slot']]
    return SimpleNamespace(
        source=row['source'], brand=row['brand'], external_id=row['article'] + '001',
        title=title, category=category, category_name=category,
        size_original=label, available_sizes=[label],
        raw_params_json={'param_размер': label},
        feed_raw_json={'available': 'true', 'sizes': label, 'param_размер': label, 'param_остаток': '1'},
    )


def profiles(ms):
    # Exercise public selection at row centres and every millimetre of foot
    # length. Build a reverse index so we needn't scan every offer for every fit.
    probes = {(None, None, None, mm / 10) for mm in range(190, 325)}
    for rows in (*ms.sl.CHARTS.values(), *ms.sl.MODEL_CHARTS.values()):
        for _, bounds in rows:
            probes.add(tuple(round(sum(pair) / 2, 1) if pair else default
                             for pair, default in zip(bounds, (92, 74, 100))) + (None,))
    for _, chest, waist, hips in ms._CLOTHING['serginnetti', 'serginnetti']:
        probes.add((chest, waist, hips, None))
    result = {}
    for point in sorted(probes, key=str):
        fit = SimpleNamespace(gender_target='womenswear', size_profile_json={},
                              body_measurements_json=dict(zip(ms._FIELDS, point)), _sa_instance_state=True)
        for key, label in ms.estimates(fit).items():
            if label:
                result.setdefault((key, label), fit)
    return result


def check():
    from app.services import measurement_sizes as ms
    from app.services.personal_size_gate import evaluate_personal_size

    lookup = profiles(ms)
    counts = defaultdict(Counter)
    with SNAPSHOT.open(encoding='utf8', newline='') as source:
        for row in csv.DictReader(source):
            slot = 'top' if row['slot'] == 'outerwear' else row['slot']
            brand = row['brand'].casefold()
            for variant in row['variants'].split():
                label, count = variant.split('=')
                product = offer(row, label)
                key = (ms.sl.chart_key(product, brand, slot) if product.source == 'shoppinglive'
                       else (product.source, brand, slot))
                fit = lookup.get((key, label))
                if not fit or not evaluate_personal_size(product, fit).eligible:
                    raise ValueError(f'Unreachable variant {key} {label}')
                basis = ms.estimate_basis(product, label)
                if basis == 'reference':
                    raise ValueError(f'Generic fallback {key} {label}')
                counts[row['previous']][basis] += int(count)
    totals = {group: sum(bases.values()) for group, bases in counts.items()}
    for group, bases in counts.items():
        print(group, totals[group], dict(sorted(bases.items())))
    if totals != {'unmatched': 132, 'reference': 6076}:
        raise ValueError(totals)


if __name__ == '__main__':
    sys.path.insert(0, str(ROOT / 'backend'))
    with patch.dict(os.environ, {'APP_ENV': 'test', 'DATABASE_URL': 'sqlite:///:memory:',
                                 'JWT_SECRET': 'SYNTHETIC_ISOLATED_JWT',
                                 'PYTHON_DOTENV_DISABLED': '1'}, clear=True):
        check()
