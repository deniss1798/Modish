from datetime import datetime, timezone, timedelta
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from app.services.mie_policy import AdaptiveWeights, Evidence, normalize, rarity_weight, replay_signals, SlatePolicy
from app.services.recommendation_config import feed_experiments


class PolicyTests(unittest.TestCase):
    def test_opt_in_and_normalization(self):
        with patch.dict('os.environ', {'MODISH_MIE_EXPERIMENTS': 'typo,unknown'}):
            self.assertFalse(feed_experiments())
        for confidence, expected in ((0, .15), (.5, .35), (1, .50)):
            weights = AdaptiveWeights().weights(Evidence(confidence), 1)
            self.assertEqual(weights['taste_score'], expected)
            self.assertAlmostEqual(sum(weights.values()), 1)
            subset = normalize(weights, {'taste_score', 'quality_score'})
            self.assertAlmostEqual(sum(subset.values()), 1)
            self.assertNotIn('fit_score', subset)

    def test_no_boost_for_sparse_unseen_or_negative(self):
        self.assertEqual(rarity_weight(1000, 5, 1), 1)
        self.assertEqual(rarity_weight(1000, 400, 0), 1)
        self.assertEqual(rarity_weight(100, 100, 100), 1)
        self.assertGreater(rarity_weight(100, 20, 3), rarity_weight(100, 20, 15))
        self.assertLessEqual(rarity_weight(100000, 30, 3), 1.5)
        now = datetime.now(timezone.utc)
        def entry(eid, kind, value, days=0):
            return SimpleNamespace(id=eid, user_id='u', event_type=kind,
                created_at=now+timedelta(days=days), meta_json={'_rarity': 1.5,
                '_twin_signals_v1': [['style','casual',value]]})
        rows = [entry('a','like',.2),entry('b','dislike',-.1),entry('c','undone',.3),entry('d','save',1,1)]
        key = ('style','casual')
        self.assertAlmostEqual(replay_signals(rows, now)[key], .1)
        self.assertAlmostEqual(replay_signals(rows, now, boosted=True)[key], .2)
        self.assertLess(replay_signals(rows[:1], now+timedelta(days=90), boosted=True)[key], .2)

    def test_rare_positive_uses_prior_unique_people_not_duplicate_or_future_events(self):
        from app.services.mie_policy import prior_weight, apply_rarity_delta
        from app.models import RecommendationEventV2 as Event
        from app.db import Base
        from sqlalchemy import create_engine
        from sqlalchemy.orm import Session
        now = datetime.now(timezone.utc)
        engine = create_engine('sqlite:///:memory:')
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            for i in range(12):
                for event, when in [('like' if i < 3 else 'view', now - timedelta(days=1)),
                                    ('like', now + timedelta(seconds=1))]:
                    db.add(Event(id=f'{i}-{when}', user_id=str(i), product_id='p',
                        created_at=when, event_type=event, event_weight=1, meta_json={}))
            db.add(Event(id='repeat', user_id='1', product_id='p', event_type='like', event_weight=1,
                         created_at=now-timedelta(seconds=1), meta_json={}))
            db.flush()
            factor = prior_weight(db, 'p', now)
            self.assertAlmostEqual(factor, rarity_weight(12, 12, 3))
            self.assertGreater(factor, 1)
            features = {('style','casual'): (.2, .5)}
            row = SimpleNamespace(id='a', user_id='u', event_type='like', created_at=now,
                meta_json={'_rarity': factor, '_twin_signals_v1': [['style','casual',.2]]})
            apply_rarity_delta(features, [row, row], now)
            self.assertAlmostEqual(features['style','casual'][0], .2*factor)

    def test_schedule_and_sparse_fallback(self):
        policy = SlatePolicy(Evidence(.5), frozenset({'casual'}))
        slots = [policy.requested(i) for i in range(20)]
        self.assertEqual(slots.count('adjacent'), 3)
        self.assertEqual(slots.count('discovery'), 1)
        products = [SimpleNamespace(style_tags=[tag]) for tag in ('casual','romantic','casual')]
        self.assertIn('discovery', slots[:10])
        self.assertEqual(policy.order(products, 9)[0][0], 1)
        self.assertEqual(policy.order(products, 4)[0][0], 2)
        self.assertEqual(policy.order(products[:1], 9)[1], {})
