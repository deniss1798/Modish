"""Aggregate learning diagnostics. No raw identifiers leave this module."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import os
from statistics import median

from sqlalchemy import select
from ..models import RecommendationEventV2 as Event, User


def learning_arm(owner):
    if os.getenv('MODISH_LEARNING_EXPERIMENT') != 'recent_v1':
        return 'standard'
    return ('control', 'recent_v1')[sha256(('recent_v1:' + owner).encode()).digest()[0] % 2]


def _utc(value):
    return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _ratio(n, d):
    return round(n / d, 4) if d else None


def learning_report(db, since, now):
    # For DN, the UTC return date must be complete and in the observation
    # window. Include non-returning registrations in the denominator.
    today = _utc(now).date()
    first_day = _utc(since).date()
    start = datetime.combine(first_day - timedelta(days=30), datetime.min.time(), timezone.utc)
    signups = {uid: _utc(ts) for uid, ts in db.execute(select(User.id, User.created_at)
        .where(User.created_at >= start, User.created_at <= now).execution_options(yield_per=500))}
    eligible = {n: {uid for uid, ts in signups.items()
                   if first_day <= ts.date() + timedelta(days=n) < today} for n in (1, 7, 30)}
    returned = {n: set() for n in eligible}
    positive = {}
    exposed, accepted = defaultdict(set), defaultdict(set)
    query = select(Event.user_id, Event.product_id, Event.created_at, Event.event_type,
        Event.meta_json['surface'].as_string(), Event.meta_json['learning_arm'].as_string()).where(
        Event.created_at >= start + timedelta(days=30), Event.created_at <= now,
        Event.event_type.in_(('like', 'save', 'dislike', 'skip', 'open_product', 'affiliate_click', 'view')))
    for uid, pid, stamp, event, surface, arm in db.execute(query.execution_options(yield_per=500)):
        at = _utc(stamp)
        registered = signups.get(uid)
        if registered and registered <= at:
            day = (at.date() - registered.date()).days
            if day in eligible and uid in eligible[day]:
                returned[day].add(uid)
            if registered >= since and surface in ('feed', 'shopping_intent') and event in ('save', 'like', 'affiliate_click'):
                elapsed = (at - registered).total_seconds()
                positive[uid] = min(positive.get(uid, elapsed), elapsed)
        if at >= since and surface == 'feed' and pid and arm in ('control', 'standard', 'recent_v1'):
            exposed[arm].add((uid, pid))
            if event in ('like', 'save'):
                accepted[arm].add((uid, pid))
    return {'retention_utc': {f'D{n}': {'eligible': len(ids), 'returned': len(returned[n]),
                'rate': _ratio(len(returned[n]), len(ids))} for n, ids in eligible.items()},
            'first_positive': {'registered': sum(ts >= since for ts in signups.values()),
                'converted': len(positive), 'median_seconds': median(positive.values()) if positive else None},
            'feed_by_arm': {arm: {'exposed': len(keys), 'accepted': len(accepted[arm]),
                'acceptance_rate': _ratio(len(accepted[arm]), len(keys))} for arm, keys in exposed.items()},
            'confirmed_purchases': None}
