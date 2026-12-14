"""Probe the deployed ranker using transient preferences in a read-only session.

Run inside the application container with Python on stdin. The ID is random,
no existing account is selected and only aggregate counts are returned.
This tests candidate selection rather than HTTP onboarding or exposure writes.
"""
import json
import os
import signal
import sys
from collections import Counter
from datetime import datetime, timezone
from uuid import uuid4


def check_selection():
    if os.getenv("APP_ENV") not in {"production", "test"}:
        raise RuntimeError("expected an explicitly configured deployment")

    from sqlalchemy import text
    from sqlalchemy.orm import Session
    from app.db import engine
    from app.models import ActivationSession, FitProfile, StyleProfile, TasteProfile, User
    from app.services.activation_service import candidate_pool, diverse_products
    from app.services.catalog_filters import CatalogFilters
    from app.services.fit_size_profile import submitted_sizes, update_size_profile
    from app.services.garment_roles import product_role
    from app.services.product_eligibility import evaluate_eligibility
    from app.services.product_identity import product_identity_keys
    from app.services.recommendation_budget import begin_ranking

    if engine.dialect.name != "postgresql":
        raise RuntimeError("PostgreSQL required")
    owner = str(uuid4())
    now = datetime.now(timezone.utc)
    user = User(id=owner)
    fit = FitProfile(user_id=owner, height_cm=166, weight_kg=53,
                     gender_target="womenswear", clothing_size="L", budget_max=100000)
    update_size_profile(fit, sizes=submitted_sizes(
        clothing_size="L", clothing_system="LETTER", shoe_size="38", shoe_system="EU"
    ), height_confirmed=True)
    styles = ["casual", "minimalism"]
    profile = StyleProfile(user_id=owner, style_target="minimalism",
                           style_preferences=styles, completed_at=now)
    categories = ["рубашки", "брюки", "юбки", "платья", "джемперы"]
    taste = TasteProfile(user_id=owner, liked_styles=styles, liked_categories=categories,
                         category_weights=dict.fromkeys(categories, 1.0),
                         style_weights={"casual": 2.0, "minimalism": 1.5}, price_max=100000)
    activation = ActivationSession(user_id=owner, shoe_size="38", completed_at=now,
                                   swipes_json={}, swipe_product_ids=[], issued_feed_ids=[])

    result = {}
    with Session(engine, autoflush=False) as db:
        db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        db.execute(text("SET LOCAL lock_timeout = '250ms'"))
        if db.scalar(text("SHOW transaction_read_only")) != "on":
            raise RuntimeError("read-only transaction required")
        for group in ("daily", "outerwear", "shoes"):
            begin_ranking(db)
            filters = None if group == "daily" else CatalogFilters(categories=(group,))
            pool = candidate_pool(db, user, activation, restrict_categories=True,
                                  preferences=(profile, fit, taste), filters=filters)
            selection = diverse_products(pool, 20, exploration=True,
                                         allow_category_fallback=filters is not None)
            seen = set()
            for product in selection:
                if not evaluate_eligibility(product, fit, filters=filters).eligible:
                    raise RuntimeError("ineligible product")
                keys = product_identity_keys(product)
                if seen.intersection(keys):
                    raise RuntimeError("duplicate product")
                seen.update(keys)
            result[group] = {"selected": len(selection),
                             "roles": dict(Counter(map(product_role, selection)))}
        db.rollback()
    return result


if __name__ == "__main__":
    signal.alarm(60)
    try:
        result = check_selection()
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        sys.exit(2)
    print(json.dumps(result, sort_keys=True))
    sys.exit(0 if result["daily"]["selected"] else 1)
