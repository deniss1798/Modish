"""Reproducible, isolated smoke benchmark using the actual post-onboarding feed."""
import argparse
import hashlib
import json
import statistics
from unittest.mock import patch
import time
import tracemalloc
from collections import Counter
from datetime import datetime, timedelta, timezone
from math import ceil
from pathlib import Path

from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session

from ..db import Base
from ..models import FitProfile, Product, User
from ..schemas.product_event import EventRequest
from ..services import activation_service as activation
from ..services.product_event_service import record_product_event
from ..services.recommendation_config import MIE_EXPERIMENTS, feed_experiments, recommendation_algorithm_metadata
from .feed_evaluation import assess
from .offline_benchmark import BenchmarkCase

SEGMENTS = ('new_user', 'few_events', 'established', 'new_item', 'rare_category',
            'tight_budget', 'missing_size', 'low_stock')
CATEGORIES = ('рубашки', 'брюки', 'джинсы', 'платья', 'юбки')
STYLES = ('casual', 'minimalism', 'romantic', 'elegant')
K = 10


def _seed(db, now):
    products, catalogue = {}, {}
    for i in range(84):
        pid = f'item-{i:03}'
        category, style = CATEGORIES[i % 5], STYLES[i % 4]
        brand = f'brand-{i % 7}'
        fields = dict(id=pid, external_id=pid, source='baon', brand=brand, title=category.capitalize(),
            gender_target='womenswear', price=1200 + 300 * (i % 9), currency='RUB',
            category=category, colors=['black' if i % 2 else 'blue'], style_tags=[style],
            feed_raw_json={'size_system': 'RU'}, available_sizes=['48'],
            image_url=f'https://fixture.invalid/{pid}.jpg', product_url=f'https://fixture.invalid/p/{pid}',
            is_active=1, is_available=1, availability_status='in_stock', is_deleted_from_feed=0,
            last_seen_in_feed_at=now, description='Хлопок' if i % 3 else '')
        fields.update({80: dict(available_sizes=['46']), 81: dict(is_available=0),
                       82: dict(price=1000000), 83: dict(gender_target='menswear')}.get(i, {}))
        products[pid] = Product(**fields)
        catalogue[pid] = {'category': [category], 'style': [style], 'brand': [brand],
                          'price': fields['price'], 'sizes': fields['available_sizes']}
    db.add_all(products.values())
    db.flush()
    users, history, training = [], [], []
    for index, name in enumerate(SEGMENTS):
        user = User(id=f'fixture-{index}', email=f'u{index}@example.test', password_hash='unused')
        db.add(user)
        db.flush()
        session = activation.configure(db, user, gender_target='womenswear', age_group='25-34',
            height=168, clothing_size='48', clothing_size_system='RU', shoe_size='38',
            shoe_size_system='EU', styles=['casual', 'minimalism'], price_segment='mid')
        session.completed_at = now - timedelta(days=14)
        fit = db.scalar(select(FitProfile).where(FitProfile.user_id == user.id))
        fit.interest_categories = list(CATEGORIES)
        if name == 'tight_budget':
            fit.budget_max = 1600
        if name == 'missing_size':
            fit.clothing_size = '52'
        db.flush()
        excluded = set()
        for i in range({'new_user': 0, 'few_events': 2, 'established': 22}.get(name, 6)):
            pid = f'item-{(i * 3 + index % 2):03}'
            kind = ('like', 'skip', 'save', 'dislike')[i % 4]
            record_product_event(db, user, EventRequest(event_type=kind, product_id=pid,
                client_event_id=f'fixture-{index}-{i}', meta={'surface': 'feed'}),
                commit=False, occurred_at=now - timedelta(hours=40-i, minutes=10-index))
            training.append((index, i, pid, kind))
            excluded.add(pid)
            if kind in ('like', 'save'):
                history.append(pid)
        if name == 'rare_category':
            excluded.update(p for p, facts in catalogue.items() if facts['category'] != ['юбки'])
        if name == 'low_stock':
            excluded.update(list(products)[2:80])
        if name == 'missing_size':
            # Exercise the actual confirmed-size gate on an incompatible selection.
            excluded.update(list(products)[:80])
        eligible = {pid for pid in list(products)[:80] if pid not in excluded
                    and catalogue[pid]['price'] <= fit.budget_max}
        positive = {p for p in eligible if catalogue[p]['style'][0] in ('casual', 'minimalism')}
        if name == 'new_item':
            positive = {p for p in positive if int(p[-3:]) >= 64}
        users.append((name, user, session, excluded, eligible, positive))
    db.commit()
    return catalogue, users, history, training


def _digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def measure(rounds=3):
    now = datetime.now(timezone.utc).replace(microsecond=0)
    engine = create_engine('sqlite:///:memory:')
    Base.metadata.create_all(engine)
    calls = []
    @event.listens_for(engine, 'before_cursor_execute')
    def count(*args):
        calls.append(1)
    times, queries, sources, rankings = [], [], Counter(), {}
    cases, eligible, segments = [], {}, {}
    try:
        with Session(engine, autoflush=False, expire_on_commit=False) as db:
            db.info['recommendation_as_of'] = now
            catalogue, users, history, training = _seed(db, now)
            for name, user, session, excluded, allowed, positives in users:
                case = BenchmarkCase(user.id, frozenset(positives),
                    fit_positive_product_ids=frozenset(allowed))
                cases.append(case)
                eligible[user.id] = allowed
                for run in range(rounds + 1):
                    calls.clear()
                    start = time.perf_counter()
                    rows = activation.personalized_feed(db, user, session, limit=K,
                        exclude_ids=sorted(excluded), publish=False)
                    elapsed = (time.perf_counter() - start) * 1000
                    order = [row.product.id for row in rows]
                    if run:
                        if order != rankings[user.id]:
                            raise RuntimeError('Unstable feed on frozen input')
                        times.append(elapsed)
                        queries.append(len(calls))
                    else:
                        rankings[user.id] = order
                        sources.update(row.candidate_sources[1] for row in rows)
                segments[name] = assess([case], rankings, catalogue=catalogue, eligible={user.id: allowed},
                    history=history, k=K, algorithm='activation')
            tracemalloc.start()
            for _, user, session, excluded, _, _ in users:
                activation.personalized_feed(db, user, session, limit=K, exclude_ids=sorted(excluded), publish=False)
            peak = tracemalloc.get_traced_memory()[1]
            tracemalloc.stop()
    finally:
        engine.dispose()
    metrics = assess(cases, rankings, catalogue=catalogue, eligible=eligible, history=history, k=K, algorithm='activation')
    return {'dataset': 'synthetic-activation-v1', 'experiments': sorted(feed_experiments()), 'catalogue_sha256': _digest(catalogue),
            'labels_sha256': _digest([(c.user_id, sorted(c.positive_product_ids), sorted(eligible[c.user_id])) for c in cases]),
            'history_sha256': _digest(training), 'ranking_sha256': _digest(rankings),
            'config': recommendation_algorithm_metadata(ranking_algorithm='first_session_feed'),
            'pipeline': 'activation_rules_v3_mie', 'k': K, 'segments': segments,
            'metrics': metrics, 'sources': sources, 'samples': len(times),
            'latency_ms': {f'p{q}': round(sorted(times)[ceil(q * len(times) / 100) - 1], 3) for q in (50, 95, 99)},
            'sql_mean': statistics.mean(queries), 'python_peak_bytes': peak}


def comparison(baseline, rounds):
    fields = ('dataset', 'catalogue_sha256', 'labels_sha256', 'history_sha256', 'k', 'config', 'pipeline')
    runs = {'before': baseline}
    variants = {'control': '', **{key: key for key in sorted(MIE_EXPERIMENTS)},
                'combined': ','.join(sorted(MIE_EXPERIMENTS))}
    for name, flags in variants.items():
        with patch.dict('os.environ', {'MODISH_MIE_EXPERIMENTS': flags, 'MODISH_LEARNING_EXPERIMENT': ''}):
            run = measure(rounds)
        if any(run[key] != baseline[key] for key in fields):
            raise ValueError(f'Cannot compare changed input or configuration for {name}')
        if name == 'control' and run['ranking_sha256'] != baseline['ranking_sha256']:
            raise ValueError('Control ranking changed')
        if run['metrics']['violations'] or run['metrics']['empty'] > baseline['metrics']['empty']:
            raise ValueError(f'Eligibility or coverage regression for {name}')
        run['delta'] = {key: round(value - baseline['metrics'][key], 6)
                        for key, value in run['metrics'].items()
                        if value is not None and baseline['metrics'][key] is not None}
        runs[name] = run
    return runs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--rounds', type=int, default=3)
    parser.add_argument('--compare', type=Path, help='Recorded control JSON from the same fixture')
    args = parser.parse_args()
    if args.compare:
        baseline = json.loads(args.compare.read_text(encoding='utf8'))
        runs = comparison(baseline, max(1, args.rounds))
        args.output.write_text(json.dumps(runs, indent=2, sort_keys=True) + '\n', encoding='utf8')
        for label, run in runs.items():
            print(label, run['metrics']['MAP@10'], run['metrics']['NDCG@10'], run['latency_ms'])
        return
    with patch.dict('os.environ', {'MODISH_MIE_EXPERIMENTS': '', 'MODISH_LEARNING_EXPERIMENT': ''}):
        result = measure(max(1, args.rounds))
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True) + '\n', encoding='utf8')
    print(result['metrics'], result['latency_ms'], result['ranking_sha256'])
    if result['metrics']['violations']:
        raise SystemExit('eligibility regression')


if __name__ == '__main__':
    main()
