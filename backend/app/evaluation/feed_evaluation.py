"""Offline measurements on a frozen catalogue and pre-cutoff eligible sets."""
from collections import Counter, defaultdict
from datetime import datetime
from math import log2
from statistics import mean

from .offline_benchmark import evaluate_rankings
from .ranking_metrics import intra_list_diversity, _top_k


def temporal_split(events, validation_start: datetime, test_start: datetime, end: datetime):
    """Use UTC-aware timestamps and disjoint half-open intervals."""
    if not validation_start < test_start < end or any(
            x.utcoffset() is None for x in (validation_start, test_start, end)):
        raise ValueError('Expected ordered timezone-aware cutoffs')
    train, validation, test = [], [], []
    for row in sorted(events, key=lambda x: x['at']):
        ts = row['at']
        if ts < end:
            (train if ts < validation_start else validation if ts < test_start else test).append(row)
    return train, validation, test


def action_rates(events, *, purchases_verified=False):
    """Only attributed visible impressions count. Never turn prefetch into a view."""
    visible, actions = set(), defaultdict(set)
    for row in events:
        key = row.get('impression_id')
        if not key:
            continue
        key = (row['user'], row['product'], key)
        if row['event'] == 'view':
            visible.add(key)
        actions[row['event']].add(key)
    rates = {}
    for kind, name in [('save', 'SaveRate'), ('like', 'LikeRate'), ('affiliate_click', 'ClickOutRate'),
                       ('purchase', 'PurchaseConversionRate')]:
        if kind == 'purchase' and not purchases_verified:
            continue
        rates[name] = len(visible & actions[kind]) / len(visible) if visible else None
    return {'views': len(visible), **rates}


def descriptor(row, dimensions=('brand', 'style', 'category')):
    return {f'{dimension}:{value}': 1. for dimension in dimensions
            for value in row.get(dimension, ()) if value}


def assess(cases, rankings, *, catalogue, eligible, history, k, algorithm):
    """History contains training positives only. Each user has a personal eligible set."""
    cases = list(cases)
    metrics = evaluate_rankings(cases, rankings, k=k, ranking_algorithm=algorithm).metrics
    universe = set().union(*eligible.values())
    if not universe <= catalogue.keys():
        raise ValueError('Unknown eligible product')
    seen = set()
    support = Counter(p for p in history if p in universe)
    total = sum(support.values()) + len(universe)
    head = set()
    threshold = .8 * sum(support.values())
    running = 0
    for p, count in sorted(support.items(), key=lambda item: (-item[1], item[0])):
        if running >= threshold:
            break
        head.add(p)
        running += count
    values = defaultdict(list)
    empty = violations = 0
    for case in cases:
        ranked = rankings.get(case.user_id, [])
        top = _top_k(ranked, k)
        violations += len(set(top) - eligible[case.user_id]) + len(ranked[:k]) - len(set(ranked[:k]))
        empty += not top
        valid = [p for p in top if p in eligible[case.user_id]]
        seen.update(valid)
        for dimension in ('brand', 'style', 'category', None):
            dims = (dimension,) if dimension else ('brand', 'style', 'category')
            name = dimension.title() + 'Diversity' if dimension else 'ILD'
            distance = intra_list_diversity(descriptor(catalogue[p], dims) for p in valid)
            if distance is not None:
                values[name].append(distance)
        values['Novelty'].extend(-log2((support[p] + 1) / total) for p in valid
                                 if support and p in case.positive_product_ids and p not in head)
    for key in ('ILD', 'CategoryDiversity', 'StyleDiversity', 'BrandDiversity', 'Novelty'):
        metrics[key] = round(mean(values[key]), 6) if values[key] else None
    tail = universe - head
    metrics.update(CatalogCoverage=len(seen) / len(universe) if universe else None,
                   LongTailCoverage=len(seen & tail) / len(tail) if tail and support else None,
                   UserCoverage=1 - empty / len(cases) if cases else None,
                   violations=violations, empty=empty)
    return metrics


def compare_snapshots(events, snapshots, *, validation_start, test_start, end, k=10):
    """Evaluate rankings exported at the two cutoffs, never today's mutable rows."""
    from .offline_benchmark import BenchmarkCase
    train, validation, test = temporal_split(events, validation_start, test_start, end)
    reports = {}
    for split, cutoff, past, labels in (
            ('validation', validation_start, train, validation),
            ('test', test_start, train + validation, test)):
        snapshot = snapshots[split]
        if snapshot['at'] != cutoff or snapshot['trained_until'] > cutoff:
            raise ValueError('Snapshot does not match cutoff')
        if not snapshot.get('catalogue_version') or not snapshot.get('dataset_version'):
            raise ValueError('Unversioned input')
        users = snapshot['eligible']
        positive, negative = defaultdict(set), defaultdict(set)
        for row in labels:
            if row['event'] in ('like', 'save'):
                positive[row['user']].add(row['product'])
            elif row['event'] == 'dislike':
                negative[row['user']].add(row['product'])
        cases = [BenchmarkCase(u, frozenset(positive[u]), frozenset(negative[u])) for u in users]
        history = [row['product'] for row in past if row['event'] in ('like', 'save')]
        versions = {version: assess(cases, ranks, catalogue=snapshot['catalogue'], eligible=users,
                    history=history, k=k, algorithm=version) for version, ranks in snapshot['rankings'].items()}
        reports[split] = {'versions': versions, 'business': action_rates(labels),
                          'catalogue_version': snapshot['catalogue_version'],
                          'dataset_version': snapshot['dataset_version']}
    return reports
