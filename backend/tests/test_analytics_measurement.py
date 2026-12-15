"""Separate delivery/request telemetry from actual first-session actions."""
import unittest
from decimal import Decimal
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException, Request
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.api.affiliate import affiliate_click
from app.api.products import _feed_scored_items
from app.api.recommendations import EventRequest, record_product_event
from app.db import Base
from app.models import ActivationSession, AffiliateClick, Product, ProductImpression, User
from app.services.activation_service import activation_metrics, record_exposure_event
from app.services.product_analytics_service import analytics_summary, log_feed_impressions
from app.services.recommendation_engine import ScoredProduct


class AnalyticsMeasurementTests(unittest.TestCase):
    def test_mobile_onboarding_event_accepts_version_but_not_free_text(self):
        from app.api.profile import MetricEventRequest
        from pydantic import ValidationError
        self.assertEqual(MetricEventRequest(name='onboarding_v2_completed').name, 'onboarding_v2_completed')
        for invalid in ('2event', 'bad event', 'a', 'a' * 65, 'completed\n'):
            with self.assertRaises(ValidationError):
                MetricEventRequest(name=invalid)

    def setUp(self):
        self.engine = create_engine('sqlite:///:memory:')
        Base.metadata.create_all(self.engine)
        self.db = sessionmaker(bind=self.engine, autoflush=False)()
        self.addCleanup(self.engine.dispose)
        self.addCleanup(self.db.close)
        self.user = User(id=str(uuid4()), email='measurement@example.test', password_hash='unused')
        pid = str(uuid4())
        self.product = Product(id=pid, external_id=pid, source='baon', title='Женская рубашка',
            brand='BAON', category='рубашки', price=2000, gender_target='womenswear',
            available_sizes=['M'], image_url='https://shop.example/shirt.jpg',
            product_url='https://shop.example/shirt', last_seen_in_feed_at=datetime.now(timezone.utc),
            is_active=1, is_available=1, availability_status='in_stock')
        self.db.add_all([self.user, self.product])
        self.db.flush()
        self.db.add(ActivationSession(user_id=self.user.id, completed_at=datetime.now(timezone.utc),
            issued_feed_ids=[pid]))
        self.db.flush()

    def test_retention_uses_mature_registrations_and_distinct_real_exposures(self):
        from app.services.learning_metrics import learning_arm, learning_report
        from app.models import RecommendationEventV2 as Event
        now = datetime(2026, 12, 15, 16, tzinfo=timezone.utc)
        self.user.created_at = now - timedelta(days=2)
        self.db.add(User(id='inactive', email='inactive@example.test', password_hash='unused',
                         created_at=self.user.created_at))
        for index, event in enumerate(('view', 'like', 'save', 'undone')):
            self.db.add(Event(id=str(uuid4()), user_id=self.user.id, product_id=self.product.id,
                event_type=event, created_at=self.user.created_at + timedelta(days=1, seconds=index),
                meta_json={'surface': 'feed', 'learning_arm': 'standard'}))
        self.db.flush()
        result = learning_report(self.db, now - timedelta(days=7), now)
        self.assertEqual(result['retention_utc']['D1'], {'eligible': 2, 'returned': 1, 'rate': .5})
        self.assertIsNone(result['retention_utc']['D7']['rate'])
        self.assertEqual(result['first_positive']['median_seconds'], 86401)
        self.assertEqual(result['feed_by_arm']['standard']['accepted'], 1)
        self.assertIsNone(result['confirmed_purchases'])
        with patch.dict('os.environ', {'MODISH_LEARNING_EXPERIMENT': 'recent_v1'}):
            self.assertEqual({learning_arm(str(i)) for i in range(50)}, {'control', 'recent_v1'})

    def request_url(self, expected_price=None):
        request = Request({'type': 'http', 'client': ('127.0.0.1', 12345)})
        with patch('app.api.affiliate.user_from_token', return_value=self.user):
            return affiliate_click(self.product.id, request, self.db, credentials=None, user_agent='test',
                                   expected_price=expected_price)

    def test_changed_price_rejects_link_before_click_even_for_one_kopeck(self):
        self.product.price = Decimal('2000.01')
        self.db.flush()
        with self.assertRaises(HTTPException) as error:
            self.request_url(Decimal('2000.00'))
        self.assertEqual(error.exception.status_code, 409)
        self.assertIsNone(self.db.scalar(select(AffiliateClick)))
        self.assertTrue(self.request_url(Decimal('2000.01'))['click_id'])

    def test_recheck_stock_before_resolving_link_or_counting_click(self):
        for field, value in [('last_seen_in_feed_at', datetime.now(timezone.utc) - timedelta(hours=73)),
                             ('last_seen_in_feed_at', None), ('is_deleted_from_feed', 1),
                             ('is_available', 0), ('availability_status', 'unknown'),
                             ('availability_status', 'out_of_stock')]:
            with self.subTest(field=field, value=value):
                previous = getattr(self.product, field)
                setattr(self.product, field, value)
                self.db.flush()
                with patch('app.api.affiliate.resolve_outbound_url') as resolve:
                    with self.assertRaises(HTTPException) as error:
                        self.request_url()
                    self.assertEqual(error.exception.status_code, 404)
                    resolve.assert_not_called()
                setattr(self.product, field, previous)
        self.db.flush()
        self.assertEqual(self.db.scalar(select(func.count()).select_from(AffiliateClick)), 0)

    def test_url_request_keeps_raw_click_but_only_launch_event_updates_first_session(self):
        record_exposure_event(self.db, self.user, self.product.id, 'view', surface='feed')
        for _ in range(2):
            response = self.request_url()
            self.assertEqual(response['url'], self.product.product_url)
            self.assertTrue(response['click_id'])
        self.assertEqual(self.db.scalar(select(func.count()).select_from(AffiliateClick)), 2)
        self.assertEqual(activation_metrics(self.db)['affiliate_click'], 0)
        # Browser failure produces no confirmation. Success uses the existing
        # recommendation event route; retries must not count the SKU twice.
        for _ in range(2):
            record_product_event(self.db, self.user, EventRequest(
                product_id=self.product.id, event_type='affiliate_click'))
        metrics = activation_metrics(self.db)
        self.assertEqual(metrics['unique_first20_views'], 1)
        self.assertEqual(metrics['affiliate_click'], 1)
        self.assertEqual(metrics['affiliate_click_rate'], 100)

    def test_served_algorithm_version_matches_persisted_delivery_metadata(self):
        scored = ScoredProduct(product=self.product, final_score=0.9, breakdown={'fit_score': 1},
            reason='В вашем стиле', reasons=['В вашем стиле'], candidate_sources=['style_category_pool'],
            algorithm_version='activation_rules_v1', ranking_algorithm='first_session_feed')
        with patch('app.services.activation_service.require_warm_feed'), \
                patch('app.api.products.generate_feed', return_value=[scored]):
            response = _feed_scored_items(self.db, self.user, limit=20)
        delivery = self.db.scalar(select(ProductImpression))
        self.assertEqual(delivery.algorithm_version, response[0]['algorithm_version'])
        self.assertEqual(delivery.algorithm_version, 'activation_rules_v1')
        self.assertEqual(delivery.ranking_meta_json['algorithm_version'], 'activation_rules_v1')
        self.assertEqual(delivery.ranking_meta_json['ranking_algorithm'], 'first_session_feed')
        self.assertEqual(delivery.rank_position, 1)
        self.assertEqual(activation_metrics(self.db)['unique_first20_views'], 0)

    def test_legacy_summary_retains_raw_counts_and_labels_its_denominator(self):
        for _ in range(2):
            log_feed_impressions(self.db, user_id=self.user.id,
                product_ids=[self.product.id, self.product.id])
        self.db.flush()
        for _ in range(3):
            self.request_url()
        summary = analytics_summary(self.db)
        self.assertEqual(summary['impressions'], 4)
        self.assertEqual(summary['clicks'], 3)
        self.assertEqual(summary['ctr_percent'], 75)
        self.assertIn('prefetch and repeats', summary['basis'])
        self.assertIn('/analytics/first-session', summary['basis'])
        self.assertEqual(activation_metrics(self.db)['unique_first20_views'], 0)


if __name__ == '__main__':
    unittest.main()
