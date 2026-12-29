"""Offline P2 contracts. No serving path, no implicit negatives and no training."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import combinations
from math import exp, sqrt
from typing import Protocol

from ..services.recommendation_config import USER_TWIN_EVENT_SIGNALS


class PairwiseRanker(Protocol):
    def fit(self, examples, *, validation): ...
    def score(self, features: dict[str, float]) -> float: ...


@dataclass
class EvidenceSet:
    matrix: dict
    positives: dict
    negatives: dict
    seen: set
    sessions: dict

    def diagnostics(self):
        users = set(self.matrix)
        products = {p for values in self.matrix.values() for p in values}
        pairs = sum(len(items) for items in self.matrix.values())
        both = sum(bool(self.positives.get(u) and self.negatives.get(u)) for u in users)
        return {'users': len(users), 'items': len(products), 'observations': pairs,
                'density': pairs / (len(users) * len(products)) if products else 0.,
                'users_with_both': both, 'visible_pairs': len(self.seen),
                'training_enabled': False}

    def triples(self):
        # Unseen, merely delivered, viewed and skipped items are never sampled.
        for user in sorted(self.positives):
            for positive in sorted(self.positives[user]):
                for negative in sorted(self.negatives.get(user, ())):
                    yield user, positive, negative


def training_evidence(events, cutoff):
    """Call only on owner-scoped, canonical, deduplicated event exports."""
    latest, seen, sessions, ids = {}, set(), defaultdict(set), set()
    for row in sorted(events, key=lambda x: (x['at'], x['id'])):
        user, pid, kind = row['user'], row['product'], row['event']
        if not user or not pid or row['at'] >= cutoff or (user, row['id']) in ids:
            continue
        ids.add((user, row['id']))
        if kind in ('impression', 'undone') or kind not in USER_TWIN_EVENT_SIGNALS:
            continue
        seen.add((user, pid))
        if kind in ('view', 'skip'):
            continue
        if kind == 'unsave':
            latest.pop((user, pid), None)
            continue
        if kind == 'dislike' and row.get('reason') in ('too_expensive', 'not_for_context'):
            continue
        if kind == 'open_product' and (user, pid) in latest:
            continue
        latest[user, pid] = row
    matrix, positive, negative = defaultdict(dict), defaultdict(set), defaultdict(set)
    for (user, pid), row in latest.items():
        kind = row['event']
        age = (cutoff - row['at']).total_seconds() / 86400
        matrix[user][pid] = USER_TWIN_EVENT_SIGNALS[kind] * exp(-age / 90)
        if kind == 'open_product':
            continue
        if matrix[user][pid] > 0:
            positive[user].add(pid)
            if row.get('session'):
                sessions[user, row['session']].add(pid)
        else:
            negative[user].add(pid)
    return EvidenceSet(matrix, positive, negative, seen, sessions)


def association_counts(sessions, *, min_support):
    """Directed statistics on positive baskets, with singletons in the denominator."""
    if min_support < 2:
        raise ValueError('Require repeat observations')
    counts, pairs = Counter(), Counter()
    for basket in sessions.values():
        counts.update(set(basket))
        pairs.update(combinations(sorted(set(basket)), 2))
    n = len(sessions)
    for (a, b), count in pairs.items():
        if count >= min_support:
            for x, y in ((a,b), (b,a)):
                yield x, y, {'support': count/n, 'confidence': count/counts[x],
                             'lift': count*n/(counts[x]*counts[y])}


def item_similarity(matrix, left, right, *, min_overlap, shrinkage):
    if min_overlap < 2 or shrinkage < 0:
        raise ValueError('Invalid overlap or shrinkage')
    a = {u: m[left] for u, m in matrix.items() if left in m}
    b = {u: m[right] for u, m in matrix.items() if right in m}
    common = a.keys() & b.keys()
    if len(common) < min_overlap:
        return None
    scale = sqrt(sum(x*x for x in a.values()) * sum(y*y for y in b.values()))
    if not scale:
        return None
    return {'cosine': sum(a[u]*b[u] for u in common)/scale * len(common)/(len(common)+shrinkage),
            'jaccard': len(common)/len(a.keys() | b.keys())}
