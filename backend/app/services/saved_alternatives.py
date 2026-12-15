"""Replacements are computed on demand, never once for every saved row."""
from sqlalchemy import select

from ..models import FitProfile, Product, RecommendationEventV2 as Event
from .catalog.stock_freshness import available_product_conditions
from .garment_roles import product_role
from .intent_eligibility import intent_facts
from .product_eligibility import evaluate_eligibility
from .product_identity import product_identity_keys


def saved_by(db, user_id, product_id):
    return db.scalar(select(Event.event_type).where(
        Event.user_id == user_id, Event.product_id == product_id, Event.event_type.in_(['save', 'unsave'])
    ).order_by(Event.created_at.desc(), Event.id.desc()).limit(1)) == 'save'


def alternatives(db, user_id, source):
    fit = db.scalar(select(FitProfile).where(FitProfile.user_id == user_id))
    if not fit or not fit.budget_max or not source.category:
        return []
    role = product_role(source)
    if not role:
        return []
    wanted = intent_facts(source)
    seen = product_identity_keys(source)
    rejected = select(Event.product_id).where(Event.user_id == user_id,
        Event.product_id.is_not(None), Event.event_type == 'dislike')
    candidates = select(Product).where(
        Product.category == source.category, Product.id != source.id,
        Product.source != 'demo', Product.currency.in_(['RUB', 'RUR']),
        Product.price > 0, Product.price <= fit.budget_max,
        Product.id.not_in(rejected), *available_product_conditions()
    ).order_by(Product.id).execution_options(yield_per=100)
    # Keep lightweight keys while streaming large categories. Load only the
    # selected rows for serialization and recheck stock at that point.
    ranked = []
    for product in db.scalars(candidates):
        if product_role(product) != role or not evaluate_eligibility(product, fit).eligible:
            continue
        features = intent_facts(product)
        if wanted.get('footwear_type') and not wanted['footwear_type'].intersection(features.get('footwear_type', ())):
            continue
        matches = sum(bool(wanted.get(key, set()).intersection(features.get(key, ())))
                      for key in ('style', 'color', 'silhouette', 'material', 'fit'))
        ranked.append((-matches, abs(product.price - (source.price or 0)), product.id, product_identity_keys(product)))
    result = []
    for _, _, pid, keys in sorted(ranked):
        if keys.isdisjoint(seen):
            result.append(pid)
            seen.update(keys)
            if len(result) == 6:
                break
    selected = {p.id: p for p in db.scalars(select(Product).where(
        Product.id.in_(result), Product.category == source.category,
        Product.currency.in_(['RUB', 'RUR']), *available_product_conditions()
    ).execution_options(populate_existing=True)) if evaluate_eligibility(p, fit).eligible}
    return [selected[pid] for pid in result if pid in selected]
