from __future__ import annotations
from fit_fixtures import confirmed_fit

import unittest
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.api.deps import create_access_token
from app.api.recommendations import EventRequest, recommendations_events
from app.db import Base
from app.models import (
  FitProfile,
  MetricEvent,
  Product,
  RecommendationEventV2,
  TasteProfile,
  User,
  UserProductState,
  UserTasteFeature,
)
from app.services.recommendation_config import ALGORITHM_VERSION, event_weight, normalize_event_type
from app.services.recommendation_engine import ensure_taste_profile, score_product


def _product(*, title: str = "White minimal shirt", product_id: str | None = None) -> Product:
  return Product(
    id=product_id or str(uuid4()),
    external_id=str(uuid4()),
    source="test-shop",
    title=title,
    brand="test-brand",
    category="рубашки",
    price=2990,
    image_url="https://example.test/image.jpg",
    product_url="https://example.test/product",
    affiliate_url="https://example.test/affiliate",
    available_sizes=["M"],
    colors=["white"],
    gender_target="womenswear",
    style_tags=["minimalism"],
    is_available=1, availability_status='in_stock',
    is_active=1,
    is_deleted_from_feed=0,
    last_seen_in_feed_at=datetime.now(timezone.utc),
  )


class FeedbackSemanticsTests(unittest.TestCase):
  def setUp(self) -> None:
    self.engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(self.engine)
    self.Session = sessionmaker(bind=self.engine, autoflush=False, future=True)
    self.db = self.Session()
    self.user = User(id=str(uuid4()), email="feedback@test.io", password_hash="x")
    self.db.add(self.user)
    self.db.flush()
    self.db.add(
      confirmed_fit(
        id=str(uuid4()),
        user_id=self.user.id,
        height_cm=170,
        gender_target="womenswear",
        clothing_size="M",
        budget_min=0,
        budget_max=10_000,
        interest_categories=[],
        style_scenarios=["minimalism"],
      )
    )
    self.product = _product()
    self.db.add(self.product)
    self.db.flush()
    self.credentials = HTTPAuthorizationCredentials(
      scheme="Bearer",
      credentials=create_access_token(self.user.id),
    )

  def tearDown(self) -> None:
    self.db.close()
    self.engine.dispose()

  def _send(self, event_type: str, meta: dict | None = None) -> dict:
    return recommendations_events(
      EventRequest(event_type=event_type, product_id=self.product.id, meta=meta),
      db=self.db,
      credentials=self.credentials,
    )

  def test_concurrent_first_view_and_open_share_one_state_on_file_sqlite(self):
    from concurrent.futures import ThreadPoolExecutor
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from threading import Barrier
    from sqlalchemy.engine import URL
    from app.services.product_event_service import record_product_event

    with TemporaryDirectory() as root:
      engine = create_engine(URL.create('sqlite', database=str(Path(root) / 'actions.db')))
      try:
        Base.metadata.create_all(engine)
        sessions = sessionmaker(bind=engine, autoflush=False)
        with sessions.begin() as db:
          db.add(User(id='test-owner', email='view@example.test', password_hash='unused'))
          db.add(_product(product_id='same-product'))
        gate = Barrier(2, timeout=10)

        def send(action):
          with sessions() as db:
            owner = db.get(User, 'test-owner')
            gate.wait()
            return record_product_event(db, owner, EventRequest(
              event_type=action, product_id='same-product', client_event_id='device-action-' + action))

        with ThreadPoolExecutor(max_workers=2) as workers:
          results = list(workers.map(send, ['view', 'open_product']))
        self.assertEqual(len(results), 2)
        with sessions() as db:
          self.assertEqual(list(db.scalars(select(UserProductState.product_id))), ['same-product'])
          self.assertCountEqual(db.scalars(select(RecommendationEventV2.event_type)), ['view', 'open_product'])
          self.assertEqual(db.get(User, 'test-owner').recommendation_revision, 2)
      finally:
        engine.dispose()

  def _taste(self) -> TasteProfile:
    row = self.db.execute(
      select(TasteProfile).where(TasteProfile.user_id == self.user.id)
    ).scalar_one()
    return row

  def _keyed(self, key, event='like', **meta):
    return recommendations_events(EventRequest(event_type=event, product_id=self.product.id,
      client_event_id=key, meta=meta), db=self.db, credentials=self.credentials)

  def test_delivery_key_is_scoped_and_replay_changes_no_personal_evidence(self):
    key = 'feedback-0001'
    self._keyed(key, surface='feed', scenario='daily')
    def snapshot():
      return (self.user.recommendation_revision, self._taste().updated_at,
              self.db.scalar(select(UserProductState)).event_strength,
              sorted((f.id, f.positive_count, f.preference_score, f.confidence)
                     for f in self.db.scalars(select(UserTasteFeature))),
              set(self.db.scalars(select(MetricEvent.id))),
              set(self.db.scalars(select(RecommendationEventV2.id))))
    before = snapshot()
    self.assertTrue(before[3])
    replay = self._keyed(key, scenario='daily', surface='feed')
    self.assertTrue(replay['idempotent'])
    self.assertEqual(replay['weight'], 0)
    for event, surface in [('like', 'other'), ('dislike', 'feed')]:
      with self.assertRaises(HTTPException) as error:
        self._keyed(key, event, surface=surface, scenario='daily')
      self.assertEqual(error.exception.status_code, 409)
      self.db.rollback()
    self.assertEqual(before, snapshot())
    self._keyed('feedback-0002', surface='feed', scenario='daily')
    self.assertEqual(len(snapshot()[-1]), 2)
    other = User(id=str(uuid4()), email='second@example.test', password_hash='unused')
    self.db.add(other)
    self.db.flush()
    self.credentials = HTTPAuthorizationCredentials(scheme='Bearer', credentials=create_access_token(other.id))
    self.assertEqual(self._keyed(key, surface='feed')['total_events'], 1)

  def test_undo_replays_following_view_and_never_resurrects_duplicate(self):
    from app.services.reaction_undo import undo_swipe
    action = self._keyed('feedback-undo', surface='feed')
    self._keyed('another-view', 'view', surface='feed')
    owner = self.user.id
    undo_swipe(self.db, owner, action['undo_id'])
    self.db.commit()
    self.assertTrue(undo_swipe(self.db, owner, action['undo_id'])['idempotent'])
    self.assertTrue(self._keyed('feedback-undo', surface='feed')['idempotent'])
    self.assertEqual(self._taste().style_weights, {'minimalism': 0.1})
    self.assertEqual(self._taste().brand_weights, {})
    self.assertEqual(self.db.scalar(select(UserProductState)).event_strength, 0.1)
    self.assertIsNone(self.db.scalar(select(UserProductState)).hidden_until)
    features = list(self.db.scalars(select(UserTasteFeature)))
    self.assertTrue(features)
    for row in features:
      self.assertEqual(row.positive_count, 1)
      self.assertAlmostEqual(row.preference_score, 0.02)

  def test_undo_rejects_nonlatest_or_foreign_event(self):
    from app.services.reaction_undo import undo_swipe
    action = self._keyed('feedback-undo', surface='feed')
    self._keyed('second-like', surface='feed')
    other = User(id=str(uuid4()), email='another@example.test', password_hash='unused')
    self.db.add(other)
    self.db.commit()
    for owner, code in [(other.id, 404), (self.user.id, 409)]:
      with self.assertRaises(HTTPException) as error:
        undo_swipe(self.db, owner, action['undo_id'])
      self.assertEqual(error.exception.status_code, code)
      self.db.rollback()

  def test_late_redundant_save_cannot_reverse_a_later_unsave(self):
    self._keyed('saving-001', 'save')
    self.assertTrue(self._keyed('saving-002', 'save')['idempotent'])
    self._keyed('saving-003', 'unsave')
    for key in ('saving-001', 'saving-002'):
      self.assertTrue(self._keyed(key, 'save')['idempotent'])
    self.assertEqual(sorted(self.db.scalars(select(RecommendationEventV2.event_type))), ['save', 'unsave'])

  def test_event_config_weights_and_aliases(self) -> None:
    self.assertEqual(normalize_event_type("buy_click"), "affiliate_click")
    self.assertGreater(event_weight("skip"), event_weight("dislike"))
    self.assertLess(event_weight("view"), 0.25)
    self.assertLess(event_weight("open_product"), event_weight("save"))
    self.assertLess(event_weight("like"), event_weight("save"))
    self.assertGreater(event_weight("purchase"), event_weight("like"))

  def test_skip_is_weak_and_not_dislike(self) -> None:
    res = self._send("skip")

    self.assertEqual(res["event_type"], "skip")
    self.assertAlmostEqual(float(res["weight"]), -0.5)

    ev = self.db.execute(select(RecommendationEventV2)).scalar_one()
    self.assertEqual(ev.event_type, "skip")
    self.assertAlmostEqual(float(ev.event_weight), -0.5)
    self.assertEqual(ev.meta_json["algorithm_version"], ALGORITHM_VERSION)
    self.assertEqual(ev.meta_json["ranking_algorithm"], "ranking_v4")

    tp = self._taste()
    self.assertEqual(tp.disliked_categories, [])
    self.assertEqual(tp.disliked_brands, [])
    self.assertEqual(tp.disliked_colors, [])
    self.assertAlmostEqual(float(tp.category_weights["рубашки"]), -0.5)

    st = self.db.execute(select(UserProductState)).scalar_one()
    self.assertAlmostEqual(float(st.event_strength), -0.5)

  def test_dislike_reason_is_stored_without_global_color_blacklist(self) -> None:
    before = score_product(self.db, self.user, self.product).final_score
    res = self._send("dislike", {"reason": "dont_like_color"})

    self.assertEqual(res["event_type"], "dislike")
    self.assertAlmostEqual(float(res["weight"]), -3.0)
    ev = self.db.execute(select(RecommendationEventV2)).scalar_one()
    self.assertEqual(ev.meta_json["reason"], "dont_like_color")

    tp = self._taste()
    self.assertEqual(tp.disliked_colors, [])
    self.assertNotIn("рубашки", tp.disliked_categories)
    self.assertAlmostEqual(float(tp.color_weights["white"]), -3.0)
    self.assertNotIn("рубашки", tp.category_weights)

    after = score_product(self.db, self.user, self.product).final_score
    self.assertGreater(after, 0.0)
    self.assertLess(after, before)

  def test_legacy_buy_click_is_saved_as_affiliate_click(self) -> None:
    res = self._send("buy_click")

    self.assertEqual(res["event_type"], "affiliate_click")
    ev = self.db.execute(select(RecommendationEventV2)).scalar_one()
    self.assertEqual(ev.event_type, "affiliate_click")
    self.assertEqual(ev.meta_json["legacy_event_type"], "buy_click")
    self.assertAlmostEqual(float(ev.event_weight), 5.0)

  def test_positive_event_does_not_write_legacy_liked_lists(self) -> None:
    self._send("like")

    tp = self._taste()
    self.assertEqual(tp.liked_categories, [])
    self.assertEqual(tp.liked_brands, [])
    self.assertEqual(tp.liked_colors, [])
    self.assertEqual(tp.liked_styles, [])
    self.assertGreater(float(tp.category_weights["рубашки"]), 0.0)

    category_feature = self.db.execute(
      select(UserTasteFeature).where(
        UserTasteFeature.user_id == self.user.id,
        UserTasteFeature.feature_type == "category",
        UserTasteFeature.feature_value == "рубашки",
      )
    ).scalar_one()
    self.assertGreater(category_feature.preference_score, 0.0)
    self.assertLess(category_feature.confidence, 0.3)

  def test_view_is_weak_and_does_not_touch_brand_or_color(self) -> None:
    res = self._send("view")

    self.assertEqual(res["event_type"], "view")
    self.assertAlmostEqual(float(res["weight"]), 0.1)

    tp = self._taste()
    self.assertIn("рубашки", tp.category_weights)
    self.assertIn("minimalism", tp.style_weights)
    self.assertEqual(tp.brand_weights, {})
    self.assertEqual(tp.color_weights, {})

  def test_reasonless_dislike_is_item_level_and_soft_legacy_signal(self) -> None:
    self._send("dislike")

    tp = self._taste()
    self.assertAlmostEqual(float(tp.category_weights["рубашки"]), -0.75)
    self.assertEqual(tp.brand_weights, {})
    self.assertEqual(tp.color_weights, {})

    item_feature = self.db.execute(
      select(UserTasteFeature).where(
        UserTasteFeature.user_id == self.user.id,
        UserTasteFeature.feature_type == "item",
        UserTasteFeature.feature_value == self.product.id,
      )
    ).scalar_one()
    category_feature = self.db.execute(
      select(UserTasteFeature).where(
        UserTasteFeature.user_id == self.user.id,
        UserTasteFeature.feature_type == "category",
        UserTasteFeature.feature_value == "рубашки",
      )
    ).scalar_one()
    self.assertLess(item_feature.preference_score, category_feature.preference_score)
    self.assertAlmostEqual(float(item_feature.preference_score), -0.28)


if __name__ == "__main__":
  unittest.main()
