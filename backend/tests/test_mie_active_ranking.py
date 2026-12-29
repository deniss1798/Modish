"""Five-factor ranking on active surfaces, after admission and before composition."""
from collections import Counter
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import patch

from sqlalchemy import create_engine, event, insert, select
from sqlalchemy.orm import Session

from app.db import Base
from app.models import ActivationExposure, FitProfile, Product, RecommendationEventV2, TasteProfile, User
from app.schemas.shopping_intent import IntentSpec
from app.services import activation_service as activation
from app.services import intent_outfits, shopping_intent_service as intents
from app.services.personalization_scoring import AffinityScorer
from app.services.catalog_filters import CatalogFilters
from app.services.recommendation_config import FINAL_SCORE_WEIGHTS
from app.services.user_twin_service import DNA_TASTE_PREFIX


class ActiveMIERankingTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite:///:memory:')
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine, autoflush=False)
        self.addCleanup(self.engine.dispose)
        self.addCleanup(self.db.close)
        self.user = User(id='active-mie-user', email='active-mie@example.test', password_hash='unused')
        self.db.add(self.user); self.db.flush()
        self.session = activation.configure(self.db, self.user, gender_target='womenswear', age_group='25-34', height=168,
            clothing_size='48', clothing_size_system='RU', shoe_size='38', shoe_size_system='EU',
            styles=['casual', 'minimalism'], price_segment='mid')
        self.session.completed_at = datetime.now(timezone.utc)
        self.fit = self.db.scalar(select(FitProfile).where(FitProfile.user_id == self.user.id))
        self.db.commit()

    def fields(self, pid, **changes):
        values = dict(id=pid, external_id=pid, source='baon', brand='BAON', title='Брюки', category='брюки',
            gender_target='womenswear', price=2000, currency='RUB', available_sizes=['48'],
            colors=['black'], style_tags=['casual'],
            feed_raw_json={'size_system': 'RU', 'color': 'black', 'fit': 'regular', 'silhouette': 'straight'},
            image_url=f'https://catalog.example.test/{pid}.jpg', product_url=f'https://catalog.example.test/p/{pid}',
            is_active=1, is_available=1, availability_status='in_stock', is_deleted_from_feed=0,
            last_seen_in_feed_at=datetime.now(timezone.utc))
        values.update(changes)
        return values

    def add(self, pid, **changes):
        product = Product(**self.fields(pid, **changes))
        self.db.add(product); self.db.flush()
        return product

    def test_explicit_shop_sizes_reach_swipes_and_complete_outfits(self):
        from app.services.catalog.stock_freshness import availability_snapshot
        from app.services.fit_size_profile import update_size_profile
        from app.services.personal_size_gate import evaluate_personal_size
        from app.services.catalog.size_resolver import exact_size_match
        def offer(pid, source, title, category, label, stock='2', **extra):
            raw = {'available':'true', 'sizes':label, 'param_размер':label, **extra}
            if source == 'shoppinglive':
                raw['param_остаток'] = stock
            return self.add(pid, source=source, title=title, category=category, size_original=label,
                            available_sizes=[label], feed_raw_json=raw)
        update_size_profile(self.fit, sizes={slot:{'value':'L','system':'LETTER'}
                                           for slot in ('top','bottom','one_piece')})
        self.fit.interest_categories = []
        top = offer('shirt', 'serginnetti', 'Рубашка', 'рубашки', '48')
        offer('pants', 'shoppinglive', 'Брюки', 'брюки', '50')
        offer('pair', 'shoppinglive', 'Лоферы', 'обувь', '38,5')
        offer('wrong-shop', 'shoppinglive', 'Рубашка', 'рубашки', '48')
        offer('wrong-slot', 'serginnetti', 'Брюки', 'брюки', '48')
        offer('wrong-size', 'shoppinglive', 'Лоферы', 'обувь', '38')
        zero = offer('zero', 'shoppinglive', 'Лоферы', 'обувь', '38,5', stock='0')
        offer('mismatch', 'serginnetti', 'Рубашка', 'рубашки', '48', param_размер='50')
        offer('explicit-unit', 'serginnetti', 'Рубашка', 'рубашки', '48', size_system='EU')
        offer('unknown-stock', 'shoppinglive', 'Брюки', 'брюки', '50', stock=None)
        sold = offer('sold', 'shoppinglive', 'Брюки', 'брюки', '50')
        sold.available_sizes_detailed = [{'raw_size':'50','availability':'unavailable'}]
        self.db.commit()
        def feed():
            return activation.personalized_feed(self.db, self.user, self.session, publish=False)
        self.assertFalse(feed())
        self.assertFalse(availability_snapshot(zero).available)
        from app.schemas.api_product import product_to_api
        self.assertEqual(product_to_api(zero)['availability_status'], 'out_of_stock')
        self.fit.style_constraints = {'shop_sizes': {'serginnetti': {'top':'48'},
                                      'shoppinglive': {'bottom':'50','shoes':'38.5'}}}
        self.db.commit()
        self.assertTrue(evaluate_personal_size(top, self.fit).eligible)
        self.assertFalse(exact_size_match(top, '48', requested_system='RU'))
        rows = feed()
        self.assertEqual({row.product.id for row in rows}, {'shirt','pants','pair'})
        self.assertTrue(all('Маркировка магазина' in ' '.join(r.reasons) for r in rows))
        def looks():
            return intent_outfits.build_intent_outfits(self.db, self.user,
                IntentSpec(intent_type='outfit', budget_max=10000), intent_id='store', version=1, require_shoes=True)
        result = looks()[0]
        self.assertEqual(result['items'], {'top':'shirt','bottom':'pants','shoes':'pair'})
        self.assertEqual(result['shop_size_labels'], {'top':'48','bottom':'50','shoes':'38.5'})
        self.assertNotEqual(result['confidence']['fit'], 'confirmed')
        offer('coat', 'serginnetti', 'Пальто', 'верхний_слой', '48')
        self.db.commit()
        self.assertIn('coat', {row.product.id for row in feed()})
        self.fit.interest_categories = ['брюки']
        self.db.commit()
        self.assertEqual([row.product.id for row in feed()], ['pants'])
        self.fit.interest_categories = []
        self.fit.style_constraints = {}
        self.db.commit()
        self.assertFalse(feed())
        self.assertFalse(looks())

    def test_brand_letters_do_not_change_other_shops_or_categories(self):
        from app.services.personal_size_gate import evaluate_personal_size
        self.fit.style_constraints = {'shop_sizes': {'baon': {'bottom':'M'}, 'postmeridiem': {'top':'S'}}}
        pants = self.add('letter', available_sizes=['M', '46'], feed_raw_json={'sizes':'M|46'})
        wrong = self.add('wrong', source='postmeridiem', available_sizes=['M'], feed_raw_json={})
        shirt = self.add('blouse', title='Рубашка', category='рубашки', source='postmeridiem',
                         available_sizes=['S'], feed_raw_json={})
        self.assertTrue(evaluate_personal_size(pants, self.fit).eligible)
        self.assertTrue(evaluate_personal_size(shirt, self.fit).eligible)
        self.assertFalse(evaluate_personal_size(wrong, self.fit).eligible)
        self.fit.style_constraints = {}
        self.assertFalse(evaluate_personal_size(pants, self.fit).eligible)

    def test_shop_profile_roundtrip_and_validation(self):
        from app.api.fit_profile import fit_profile_patch, FitProfilePatchRequest
        from app.api.deps import create_access_token
        from fastapi.security import HTTPAuthorizationCredentials
        from pydantic import ValidationError
        auth = HTTPAuthorizationCredentials(scheme='Bearer', credentials=create_access_token(self.user.id))
        def patch_sizes(**changes):
            return fit_profile_patch(FitProfilePatchRequest(height=168, gender_target='womenswear',
                budget_max=25000, **changes), self.db, auth)
        labels = {'shoppinglive':{'shoes':'38.5'},'baon':{'top':'M'}}
        self.assertEqual(patch_sizes(shop_sizes=labels)['shop_sizes'],labels)
        self.assertEqual(patch_sizes()['shop_sizes'],labels)
        self.assertEqual(patch_sizes(shop_sizes={})['shop_sizes'],{})
        for invalid in ({'serginnetti':{'shoes':'38'}}, {'shoppinglive':{'shoes':'EU38'}},
                        {'other':{'top':'48'}}, {'baon':{'bottom':'999'}}):
            with self.assertRaises(ValidationError):
                patch_sizes(shop_sizes=invalid)

    def test_one_profile_yields_distinct_brand_sizes_and_no_guess_outside_chart(self):
        from app.services.measurement_sizes import estimates
        from app.services.fit_size_profile import missing_fit_requirements
        self.fit.size_profile_json = {'height_confirmed': True}
        self.fit.body_measurements_json = {'chest_cm':92, 'waist_cm':72, 'hips_cm':100, 'foot_length_cm':24.1}
        sizes = estimates(self.fit)
        self.assertEqual({brand: label for (source, brand, slot), label in sizes.items()
                          if slot == 'one_piece' and source in {'serginnetti','baon','postmeridiem'}},
                         {'baon':'M', 'post meridiem':'L', 'serginnetti':'46'})
        self.assertEqual({brand: label for (source, brand, slot), label in sizes.items()
                          if slot == 'shoes' and source == 'shoppinglive'},
                         {'ara':'38', 'caprice':'38', 'tamaris':'39', 'marco tozzi':'39', 'peter kaiser':'38.5'})
        self.fit.body_measurements_json['chest_cm'] = 108
        self.assertFalse(missing_fit_requirements(self.fit))
        self.assertFalse(any(value for key,value in estimates(self.fit).items() if key[-1]=='one_piece'))
        self.fit.body_measurements_json['foot_length_cm'] = 33
        self.assertIn('shoes', missing_fit_requirements(self.fit))

    def test_model_and_brand_measurements_require_real_stock(self):
        from app.schemas.api_product import personal_product_to_api
        from app.services.measurement_sizes import measurement_label
        from app.services.personal_size_gate import evaluate_personal_size
        self.fit.size_profile_json = {'height_confirmed': True}
        self.fit.interest_categories = []
        self.fit.body_measurements_json = {'chest_cm':92, 'waist_cm':72, 'hips_cm':100, 'foot_length_cm':24.1}

        def offer(pid, brand, size, *, shoes=False, stock='2'):
            return self.add(pid, brand=brand, source='shoppinglive', category='обувь' if shoes else 'рубашки',
                title='Лоферы' if shoes else 'Рубашка', size_original=size, available_sizes=[size],
                feed_raw_json={'available':'true', 'sizes':size, 'param_размер':size, 'param_остаток':stock})

        def allowed(p):
            return evaluate_personal_size(p, self.fit).eligible

        for pid, brand, size in [('214399001','Monari','44'), ('214825001','Rabe','46'),
                                 ('201869001','Helena Vera','M')]:
            p = offer(pid, brand, size)
            self.assertTrue(allowed(p))
            self.assertEqual(personal_product_to_api(p, self.fit)['size_basis'], 'brand')
        self.assertFalse(allowed(offer('214399002', 'Monari', '46')))
        self.assertFalse(allowed(offer('201869002', 'Helena Vera', 'M', stock='0')))
        self.assertFalse(allowed(offer('201869003', 'Helena Vera', 'M', stock=None)))
        conflict = offer('201869004', 'Helena Vera', 'M')
        conflict.raw_params_json = {'param_размер':'S'}
        self.assertFalse(allowed(conflict))
        self.assertFalse(allowed(offer('unknown', 'Unknown', '46')))
        tunic = offer('217823001', 'Fabretti', '46')
        self.assertEqual(personal_product_to_api(tunic, self.fit)['size_basis'], 'garment')
        self.assertFalse(allowed(offer('217823002', 'Fabretti', '46', stock='0')))
        self.assertFalse(allowed(offer('217823003', 'Fabretti', '50')))
        ref = offer('999991001', 'Fabretti', '46')
        self.assertEqual(personal_product_to_api(ref, self.fit)['size_basis'], 'reference')

        for model, label in [('200438','38'), ('194695','37'), ('200281','39'), ('191214','39')]:
            p = offer(model+'001', "Donna D'Oro", label, shoes=True)
            self.assertTrue(allowed(p))
            self.assertEqual(personal_product_to_api(p, self.fit)['size_basis'], 'insole')
        dress = offer('214825003', 'Rabe', '46')
        dress.title, dress.category = 'Платье', 'платья'
        self.add('denim-feed', category='джинсы', title='Джинсы', available_sizes=['30','46'],
            size_original='30', feed_raw_json={'available':'true','sizes':'30|46','param_размер':'30'})
        pk = offer('999999002', 'Peter Kaiser', '38,5', shoes=True)
        self.assertEqual(personal_product_to_api(pk, self.fit)['estimated_size'], '38,5')
        model_pk = offer('204961001', 'Peter Kaiser', '39', shoes=True)
        self.assertEqual(personal_product_to_api(model_pk, self.fit)['size_basis'], 'insole')
        generic = offer('999999001', "Donna D'Oro", '39', shoes=True)
        self.assertIn('По общей сетке', personal_product_to_api(generic, self.fit)['size_notice'])
        self.assertFalse(allowed(offer('200281002', "Donna D'Oro", '38', shoes=True)))
        self.db.commit()
        self.db.expire_all()
        ids = {row.product.id for row in activation.personalized_feed(self.db, self.user, self.session, publish=False)}
        # A page can contain at most five shoes, so read the next page too.
        more = activation.personalized_feed(self.db, self.user, self.session, publish=False, exclude_ids=tuple(ids))
        ids.update(row.product.id for row in more)
        self.assertEqual(ids, {'214399001','214825001','201869001','217823001','999991001','200438001',
                               '194695001','200281001','191214001','999999001','999999002','204961001',
                               '214825003','denim-feed'})
        self.fit.body_measurements_json = {'foot_length_cm': 26}
        # 26 cm is at the end of this insole table, without toe clearance.
        self.assertEqual(measurement_label(self.fit, p), '')
        self.assertFalse(allowed(p))

    def test_baon_denim_is_one_variant_and_requires_both_measurements(self):
        from app.services.personal_size_gate import evaluate_personal_size
        from app.schemas.api_product import personal_product_to_api
        self.fit.body_measurements_json = {'waist_cm':75, 'hips_cm':103}
        p = self.add('denim', category='джинсы', title='Джинсы', available_sizes=['31','48'],
            size_original='31', feed_raw_json={'available':'true','sizes':'31|48','param_размер':'31'})
        self.assertEqual(personal_product_to_api(p, self.fit)['estimated_size'], '31')
        p.raw_params_json = {'param_размер':'30'}
        self.assertFalse(evaluate_personal_size(p, self.fit).eligible)
        p.raw_params_json = {'param_размер':'31'}
        p.available_sizes_detailed = [{'raw_size':'31','availability':'unavailable'}]
        self.assertFalse(evaluate_personal_size(p, self.fit).eligible)
        p.available_sizes_detailed = []
        p.available_sizes = ['31','42']
        p.feed_raw_json['sizes'] = '31|42'
        self.assertFalse(evaluate_personal_size(p, self.fit).eligible)
        p.available_sizes = ['31','48']
        p.feed_raw_json['sizes'] = '31|48'
        self.fit.body_measurements_json = {'waist_cm':75}
        self.assertFalse(evaluate_personal_size(p, self.fit).eligible)

    def test_measurements_select_by_brand_rebuild_feed_and_clear(self):
        from app.api.fit_profile import fit_profile_patch, FitProfilePatchRequest
        from app.api.deps import create_access_token
        from fastapi.security import HTTPAuthorizationCredentials
        from pydantic import ValidationError
        auth = HTTPAuthorizationCredentials(scheme='Bearer', credentials=create_access_token(self.user.id))
        def save(changes):
            return fit_profile_patch(FitProfilePatchRequest(height=168, gender_target='womenswear',
                budget_max=25000, body_measurements=changes), self.db, auth)
        def feed():
            return {row.product.id: row for row in activation.personalized_feed(
                self.db, self.user, self.session, publish=False)}
        def insert(pid, brand, size, stock='2'):
            self.add(pid, brand=brand, source='shoppinglive', category='обувь', title='Лоферы',
                available_sizes=[size], size_original=size, feed_raw_json={'available':'true',
                'param_размер':size, 'sizes':size, 'param_остаток':stock})
        self.fit.interest_categories = []
        insert('ara-half', 'Ara', '38,5')
        insert('ara-next', 'Ara', '39')
        insert('tamaris', 'Tamaris', '39')
        insert('other', 'Other', '39')
        insert('sold', 'Caprice', '38.5', '0')
        self.db.commit()
        self.assertFalse(feed())
        values = {'foot_length_cm':24.5, 'hips_cm':99}
        self.assertEqual(save(values)['body_measurements'], values)
        rows = feed()
        self.assertEqual(set(rows), {'ara-half','tamaris'})
        self.assertIn('По вашим меркам ≈ 38,5', ' '.join(rows['ara-half'].reasons))
        self.assertEqual(save({'foot_length_cm':25})['body_measurements']['hips_cm'], 99)
        self.assertEqual(set(feed()), {'ara-next'})
        self.assertNotIn('foot_length_cm', save({'foot_length_cm':None})['body_measurements'])
        self.assertFalse(feed())
        for invalid in ({'foot_length_cm':245}, {'waist_cm': 'abc'}, {'chest_cm':False},
                        {'foot_length_cm':float('nan')}, {'wrong_cm':50}):
            with self.assertRaises(ValidationError):
                save(invalid)

    def test_measurements_follow_slot_chart_and_reject_wrong_proportions(self):
        from app.services.measurement_sizes import measurement_label
        from app.services.personal_size_gate import evaluate_personal_size
        self.fit.body_measurements_json = {'chest_cm':89, 'waist_cm':69, 'hips_cm':97}
        dress = self.add('post', source='postmeridiem', brand='Post Meridiem', title='Платье',
            category='платья', available_sizes=['M'], feed_raw_json={'sizes':'M'})
        self.assertTrue(evaluate_personal_size(dress, self.fit).eligible)
        self.assertEqual(measurement_label(self.fit, dress), 'M')
        self.fit.body_measurements_json['waist_cm'] = 77
        self.assertFalse(evaluate_personal_size(dress, self.fit).eligible)
        self.assertEqual(measurement_label(self.fit, dress), '')
        pants = self.add('baon', available_sizes=['XL', '50'], feed_raw_json={'sizes':'XL|50'})
        self.fit.body_measurements_json = {'chest_cm':96, 'waist_cm':79, 'hips_cm':108}
        self.assertEqual(measurement_label(self.fit, pants), 'XL')
        self.assertTrue(evaluate_personal_size(pants, self.fit).eligible)
        pants.category = 'джинсы'
        self.assertIsNone(measurement_label(self.fit, pants))
        self.fit.gender_target = 'menswear'
        self.assertIsNone(measurement_label(self.fit, dress))

    def test_opt_in_cold_profile_keeps_hard_constraints_and_rejections(self):
        self.fit.interest_categories = []
        self.session.swipes_json = {'rejected': 'dislike'}
        self.add('rejected')
        self.add('new')
        self.add('too-expensive', price=100000)
        self.add('bad-size', available_sizes=['46'])
        self.add('no-stock', is_available=0)
        self.add('outside-styles', style_tags=['romantic'])
        self.db.flush()
        def feed():
            return activation.personalized_feed(self.db, self.user, self.session, publish=False)
        with patch.dict('os.environ', {'MODISH_MIE_EXPERIMENTS': ''}):
            self.assertFalse(feed())
        with patch.dict('os.environ', {'MODISH_MIE_EXPERIMENTS': 'cold_start'}):
            rows = feed()
            self.assertEqual([row.product.id for row in rows], ['new'])
            self.assertIn('profile_style_pool', rows[0].candidate_sources)
            self.fit.interest_categories = ['платья']
            self.assertFalse(feed())

    def test_nearby_alternative_breaks_merchant_streak_without_dropping_stock(self):
        from app.services.activation_service import diverse_products
        products = [self.add(f'p-{index}', source='a' if index < 5 else 'b') for index in range(6)]
        rows = diverse_products(products, 6, allow_category_fallback=True)
        self.assertEqual([p.source for p in rows[:3]], ['a', 'a', 'b'])
        self.assertEqual(set(rows), set(products))

    def test_first_feed_reports_real_five_factor_breakdown_and_does_not_record_delivery_as_exposure(self):
        self.fit.interest_categories = ['брюки']; self.db.flush()
        for index in range(25):
            self.add(f'first-{index:03d}')
        rows = activation.personalized_feed(self.db, self.user, self.session, limit=20)
        self.assertTrue(rows)
        for row in rows:
            self.assertEqual(set(row.breakdown), set(FINAL_SCORE_WEIGHTS))
            self.assertEqual(row.breakdown['fit_score'], .5, 'Confirmed size is eligibility, not perfect soft Fit')
            self.assertAlmostEqual(row.final_score, sum(FINAL_SCORE_WEIGHTS[key] * value for key, value in row.breakdown.items()))
        self.assertEqual(list(self.db.scalars(select(RecommendationEventV2))), [])

    def test_eighty_twenty_slate_uses_common_ranked_alternatives_and_keeps_exploitation_order(self):
        pool = [Product(**self.fields(f'rank-{index:03d}')) for index in range(60)]
        sources = {}
        result = activation.diverse_products(pool, 20, exploration=True,
            allow_category_fallback=True, selection_sources=sources)
        self.assertEqual(len(result), 20)
        self.assertEqual(len({product.id for product in result}), 20)
        self.assertEqual([index for index, product in enumerate(result)
            if sources[product.id] == 'soft_exploration'], [4, 9, 14, 19])
        remaining = list(pool)
        for product in result:
            index = remaining.index(product)
            if sources[product.id] == 'soft_exploration':
                self.assertGreaterEqual(index, len(remaining)//2)
                self.assertGreater(index, 0, 'Discovery selects an actual softer-ranked alternative')
            else:
                self.assertEqual(index, 0, 'Exploitation consumes the strongest remaining common-ranked choice')
            remaining.remove(product)

    def test_small_first_session_pages_preserve_twenty_percent_discovery_without_admitting_rejected_cards(self):
        for index in range(40):
            self.add(f'page-{index:03d}')
        bad_ids = {'bad-size', 'bad-stock', 'bad-gender'}
        self.add('bad-size', available_sizes=['46'], description='Подробная карточка')
        self.add('bad-stock', availability_status='unknown', description='Подробная карточка')
        self.add('bad-gender', gender_target='menswear', description='Подробная карточка')
        shown = []
        for limit in (7, 7, 6):
            page = activation.personalized_feed(self.db, self.user, self.session, limit=limit,
                exclude_ids=[row.product.id for row in shown], filters=CatalogFilters(categories=('bottoms',)))
            self.assertEqual(len(page), limit)
            for row in page:
                self.assertNotIn(row.product.id, bad_ids)
                self.assertEqual(set(row.breakdown), set(FINAL_SCORE_WEIGHTS))
                self.assertTrue(activation.product_ok(row.product, self.fit, self.session))
                activation.record_exposure_event(self.db, self.user, row.product.id, 'view', surface='feed')
            self.db.flush()
            shown.extend(page)
        self.assertEqual(len({row.product.id for row in shown}), 20)
        self.assertEqual([index for index, row in enumerate(shown)
            if 'soft_exploration' in row.candidate_sources], [4, 9, 14, 19])
        self.assertEqual(len(list(self.db.scalars(select(ActivationExposure)))), 20)

    def test_sparse_discovery_slot_falls_back_without_false_source_label_or_padding(self):
        product = Product(**self.fields('only-eligible'))
        sources = {}
        result = activation.diverse_products([product], 20, exploration=True,
            exploration_offset=4, allow_category_fallback=True, selection_sources=sources)
        self.assertEqual(result, [product])
        self.assertEqual(sources, {product.id: 'taste_match'})

    def test_replay_keeps_issued_ids_without_scoring_and_temporary_context_does_not_write_profiles(self):
        white = self.add('white', feed_raw_json={'size_system': 'RU', 'color': 'white'})
        black = self.add('black')
        taste = self.db.scalar(select(TasteProfile).where(TasteProfile.user_id == self.user.id))
        before = deepcopy((taste.category_weights, taste.color_weights, taste.style_weights,
            self.fit.recommended_silhouettes, self.fit.style_constraints))
        intent = intents.create_intent(self.db, self.user, text='Брюки до 7000, желательно чёрные', request_id='five-factor-intent-0001')
        issued = intents.intent_response(self.db, self.user, intent, remember=True)
        self.assertEqual(issued['products'][0]['product']['id'], black.id)
        self.assertIn(white.id, [row['product']['id'] for row in issued['products']])
        self.add('new-stronger-card', description='Полное описание товара')
        with patch.object(AffinityScorer, 'score', side_effect=AssertionError('GET must revalidate issued snapshot without ranking')):
            replay = intents.intent_response(self.db, self.user, intent)
        self.assertEqual([row['product']['id'] for row in replay['products']],
            [row['product']['id'] for row in issued['products']])
        self.assertEqual(before, (taste.category_weights, taste.color_weights, taste.style_weights,
            self.fit.recommended_silhouettes, self.fit.style_constraints))

    def test_cold_pool_keeps_early_retrieval_bound_and_skips_dna_without_semantic_inputs(self):
        self.db.execute(insert(Product), [self.fields(f'cold-{index:04d}') for index in range(1200)])
        self.db.flush()
        scored = []
        real_score = AffinityScorer.score
        def counted(scorer, product):
            scored.append(product.id)
            return real_score(scorer, product)
        with (patch.object(AffinityScorer, 'score', autospec=True, side_effect=counted),
              patch('app.services.personalization_scoring.reliable_taste_features', side_effect=AssertionError('Cold finalists do not need DNA'))):
            pool = activation.candidate_pool(self.db, self.user, self.session, taste_features={})
        self.assertEqual(len(pool), 50)
        self.assertEqual(len(scored), 50)
        self.assertEqual(scored, [f'cold-{index:04d}' for index in range(50)])

    def test_fifteen_thousand_candidates_have_bounded_cache_no_per_item_sql_and_late_winner(self):
        self.fit.recommended_silhouettes = ['straight']
        self.fit.avoid_silhouettes = ['wide']
        self.db.flush()
        early, late = 'a-early-winner', 'z-late-winner'
        rows = []
        for index in range(15001):
            pid = early if index == 0 else late if index == 15000 else f'mid-{index:05d}'
            winner = pid in {early, late}
            rows.append(self.fields(pid, description='Подробное описание' if winner else '',
                feed_raw_json={'size_system': 'RU', 'color': 'black',
                    'silhouette': 'straight' if winner else 'wide',
                    'material': 'cotton' if winner else 'linen'}))
        rejected = ['wrong-size', 'stale-stock', 'over-budget']
        rows.extend([self.fields(rejected[0], available_sizes=['46']),
            self.fields(rejected[1], last_seen_in_feed_at=datetime.now(timezone.utc)-timedelta(hours=73)),
            self.fields(rejected[2], price=7001)])
        self.db.execute(insert(Product), rows); self.db.commit(); self.db.expunge_all()
        user = self.db.get(User, 'active-mie-user')
        counts, scorers, statements = Counter(), [], []
        class CountingScorer(AffinityScorer):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs); scorers.append(self)
            def score(self, product):
                counts[product.id] += 1
                return super().score(product)
        def executed(_conn, _cursor, statement, _parameters, _context, _many):
            statements.append(statement)
        event.listen(self.engine, 'before_cursor_execute', executed)
        try:
            learned = {('material', DNA_TASTE_PREFIX + 'cotton'): (1, 1),
                ('material', DNA_TASTE_PREFIX + 'linen'): (-1, 1)}
            with (patch.object(intents, 'AffinityScorer', CountingScorer),
                  patch.object(intents, 'load_user_taste_feature_map', return_value=learned)):
                result = intents.item_results(self.db, user, IntentSpec(requested_categories=['брюки'], budget_max=7000))
        finally:
            event.remove(self.engine, 'before_cursor_execute', executed)
        self.assertEqual(len(counts), 15001, 'No arbitrary retrieval cutoff may hide late eligible matches')
        self.assertEqual(set(counts.values()), {1})
        self.assertFalse(set(rejected) & set(counts), 'Ranking cannot compensate for size, stock or budget failure')
        self.assertEqual(result[0]['product']['id'], late)
        self.assertIn(early, [row['product']['id'] for row in result])
        self.assertLessEqual(scorers[0].cached_products, 512)
        self.assertLessEqual(len(statements), 15, 'History/preferences are loaded once, not per candidate')

    def test_outfit_composition_reuses_early_and_cheap_finalist_scores_after_cache_eviction(self):
        self.fit.recommended_silhouettes = ['straight']; self.db.flush()
        early = 'a-early-top'
        tops = [self.fields(early if index == 0 else f'top-{index:04d}', category='рубашки', title='Рубашка',
            feed_raw_json={'size_system': 'RU', 'color': 'black', 'silhouette': 'straight' if index == 0 else 'wide'})
            for index in range(650)]
        self.db.execute(insert(Product), tops)
        self.add('bottom')
        self.add('shoes', category='обувь', title='Лоферы', available_sizes=['38'],
            feed_raw_json={'size_system': 'EU', 'color': 'black'})
        counts = Counter()
        real_score = AffinityScorer.score
        def counted(scorer, product):
            counts[product.id] += 1
            return real_score(scorer, product)
        with patch.object(AffinityScorer, 'score', autospec=True, side_effect=counted):
            result = intent_outfits.build_intent_outfits(self.db, self.user, IntentSpec(intent_type='outfit', budget_max=10000),
                intent_id='score-reuse-intent', version=1)
        self.assertTrue(result)
        self.assertEqual(result[0]['items']['top'], early)
        self.assertEqual(len(counts), 652)
        self.assertEqual(set(counts.values()), {1}, 'Composition must reuse retained common scores, including cheap finalists')


if __name__ == '__main__':
    unittest.main()
