"""Owner-scoped settings and complete-look evidence, independent of merchant stock."""
from collections import Counter
from itertools import combinations
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select

from ..models import UserPreference
from .recommendation_revision import owner_mutation

FIELDS = {'favorite_brands': ('manual_brand', 1), 'avoid_brands': ('manual_brand', -1),
          'favorite_styles': ('manual_style', 1), 'avoid_styles': ('manual_style', -1)}


def manual_rows(db, owner):
    return db.scalars(select(UserPreference).where(UserPreference.user_id == owner,
        UserPreference.category.in_(('manual_brand', 'manual_style')))).all()


def manual_settings(db, owner):
    rows = manual_rows(db, owner)
    return {field: sorted(row.key for row in rows if (row.category, row.score) == pair)
            for field, pair in FIELDS.items()}


def update_manual(db, owner, settings):
    desired = {}
    for field, (category, score) in FIELDS.items():
        for raw in settings[field]:
            key = ' '.join(raw.lower().split())
            if not key or len(key) > 100 or desired.get((category, key), score) != score:
                raise HTTPException(422, 'Проверьте названия и уберите совпадения между списками.')
            desired[category, key] = score
    with owner_mutation(db, owner) as mutation:
        for row in manual_rows(db, owner):
            score = desired.pop((row.category, row.key), 0)
            if row.score != score:
                row.score = score
                mutation.mark_changed()
        for (category, key), score in desired.items():
            db.add(UserPreference(id=str(uuid4()), user_id=owner, category=category, key=key,
                                  source='profile', score=score))
            mutation.mark_changed()
        db.flush()


def related_styles(db, settings):
    """Use documented catalogue styles, including archived brand examples.

    Never infer a brand identity from its spelling. Unknown brands without
    examples remain stored, with no transfer to unrelated sellers.
    """
    from sqlalchemy import func
    from ..models import Product
    brands = {s.key for s in settings if s.category == 'manual_brand' and s.score > 0}
    if not brands:
        return set()
    evidence = Counter()
    query = select(Product.style_tags).where(Product.source != 'demo',
        func.lower(Product.brand).in_(brands), Product.gender_target.in_(['womenswear', 'unisex'])
    ).order_by(Product.id).limit(120)
    for tags in db.scalars(query):
        if isinstance(tags, list):
            evidence.update({str(t).lower().strip() for t in tags if t})
    return {key for key, count in sorted(evidence.items(), key=lambda item: (-item[1], item[0]))[:3]
            if count >= 2}


def pair_scores(db, owner):
    """Only score pairs that appeared together. A rejection is not an item dislike."""
    from ..models import Outfit
    rows = db.execute(select(Outfit.items_json, UserPreference.score)
        .join(UserPreference, UserPreference.key == Outfit.id)
        .where(Outfit.user_id == owner, UserPreference.user_id == owner,
               UserPreference.category == 'outfit_reaction', UserPreference.score != 0)
        .order_by(UserPreference.updated_at.desc(), UserPreference.id).limit(100))
    evidence = Counter()
    for items, score in rows:
        for pair in combinations(sorted(items.values()), 2):
            evidence[pair] += score
    return evidence


def pair_bonus(scores, ids):
    if not scores:
        return 0
    return max(-.08, min(.08, .025 * sum(scores[pair] for pair in combinations(sorted(ids), 2))))
