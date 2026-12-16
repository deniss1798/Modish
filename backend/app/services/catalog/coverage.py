"""Read-only, on-demand inventory gap report, outside request-time ranking."""
from collections import Counter, defaultdict
from sqlalchemy import select
from ...catalog_normalize import normalize_category
from ...models import Product
from ..product_identity import product_identity_keys
from .catalog_quality import product_is_feed_eligible
from .size_resolver import resolve_product_sizes
from .stock_freshness import availability_snapshot


def coverage_report(db, *, checked_at):
    totals = Counter()
    counts = Counter()
    gaps = Counter()
    seen = set()
    seen_by_size = defaultdict(set)
    # Keep the cheapest eligible offer per size, independently of the order
    # in which single-size SKU rows arrived from the merchant.
    query = select(Product).where(Product.source != 'demo',
        Product.gender_target.in_(['womenswear', 'unisex'])).order_by(Product.price, Product.id)
    for p in db.scalars(query.execution_options(yield_per=250)):
        totals['examined'] += 1
        stock = availability_snapshot(p, checked_at=checked_at)
        if not stock.available:
            totals[stock.reason or 'unknown'] += 1
            continue
        if p.currency not in {'RUB', 'RUR'} or not product_is_feed_eligible(p, checked_at=checked_at):
            totals['quality'] += 1
            continue
        category = normalize_category(p.category or p.category_name)
        sizes = {(s.size_system, s.normalized_size) for s in resolve_product_sizes(p)
                 if s.known and s.availability == 'available'}
        if not sizes:
            totals['unconfirmed_size'] += 1
            gaps[p.source, category] += 1
            continue
        keys = product_identity_keys(p)
        if keys & seen:
            totals['duplicates'] += 1
        else:
            seen.update(keys)
            totals['distinct'] += 1
        for system, size in sizes:
            offers = seen_by_size[category, system, size]
            if not keys.isdisjoint(offers):
                continue
            offers.update(keys)
            for maximum in (5000, 10000, 25000):
                counts[category, system, size, maximum] += int(p.price <= maximum)
    return {'as_of': checked_at.isoformat(), 'totals': dict(totals),
            'unconfirmed_rows': [dict(source=m, category=c, count=n)
                                 for (m, c), n in sorted(gaps.items())],
            'cells': [dict(category=c, system=s, size=z, budget_max=b, count=n)
                      for (c, s, z, b), n in sorted(counts.items())]}
