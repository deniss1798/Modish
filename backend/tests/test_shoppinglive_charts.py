from types import SimpleNamespace
import unittest

from app.services import shoppinglive_charts as sl
from app.services.measurement_sizes import measurement_label, estimate_basis, estimates


class MerchantChartTests(unittest.TestCase):
    def setUp(self):
        self.fit = SimpleNamespace(gender_target='womenswear',
            body_measurements_json={'chest_cm':92, 'waist_cm':72, 'hips_cm':100, 'foot_length_cm':24.1})

    def item(self, brand, size, article='', title='Рубашка'):
        return SimpleNamespace(brand=brand, source='shoppinglive', title=title,
            available_sizes=[size], external_id=article + '001')

    def test_ranges_are_reachable_and_conflicting_measurements_do_not_average(self):
        for charts in (sl.CHARTS, sl.LETTER_CHARTS):
            for brand, rows in charts.items():
                for label, bounds in rows:
                    with self.subTest(brand=brand, label=label):
                        axes = tuple(i for i, span in enumerate(bounds) if span is not None)
                        point = tuple(sum(span) / 2 if span else None for span in bounds)
                        self.assertEqual(sl._clothing_label(rows, axes, point), label)
        dress = self.item('Monari', '44', title='Платье')
        self.assertEqual(measurement_label(self.fit, dress), '')
        self.fit.body_measurements_json['waist_cm'] = 75
        self.assertEqual(measurement_label(self.fit, dress), '44')
        del self.fit.body_measurements_json['hips_cm']
        self.assertIsNone(measurement_label(self.fit, dress))
        self.assertEqual(measurement_label(self.fit, self.item('Monari','44',title='Пальто')), '44')

    def test_known_exceptions_are_local_to_their_article_and_label(self):
        self.assertEqual(measurement_label(self.fit, self.item('Monari', '44', '214399')), '44')
        exception = self.item('Monari', '46', '203463')
        self.assertEqual(measurement_label(self.fit, exception), '46')
        self.assertEqual(estimate_basis(exception), 'grouped')
        self.assertEqual(estimate_basis(self.item('Lia Berti', 'M')), 'brand')
        self.assertEqual(estimate_basis(self.item('Lia Berti', '46')), 'reference')
        self.assertIsNone(measurement_label(self.fit, self.item('Unknown', '46')))
        self.fit.gender_target = 'menswear'
        self.assertFalse(estimates(self.fit))

    def test_article_requires_exact_brand_and_nine_digit_variant(self):
        shoe = self.item('Suave', '36', '201906', title='Туфли')
        self.fit.body_measurements_json = {'foot_length_cm':22.5}
        self.assertEqual(measurement_label(self.fit, shoe), '36')
        self.assertEqual(estimate_basis(shoe), 'derived')
        self.assertEqual(estimate_basis(shoe, '37'), 'insole')
        self.fit.body_measurements_json = {'foot_length_cm': 22.3}
        self.assertEqual(measurement_label(self.fit, shoe), '')
        self.fit.body_measurements_json = {'foot_length_cm': 22.5}
        shoe.external_id += '0'
        self.assertEqual(estimate_basis(shoe), 'reference')
        shoe.external_id = '201906001'
        shoe.brand = 'Caprice'
        self.assertEqual(estimate_basis(shoe), 'brand')
        self.assertEqual(measurement_label(self.fit, shoe), '35.5')
        for (brand, article), lengths in sl.INSOLES.items():
            with self.subTest(brand=brand, article=article):
                item = self.item(brand, '38', article, 'Лоферы')
                expected = 'derived' if '38' in sl.DERIVED_INSOLES.get((brand, article), ()) else 'insole'
                self.assertEqual(estimate_basis(item), expected)
                self.fit.body_measurements_json = {'foot_length_cm':(max(x for x in lengths if x) - 7) / 10}
                self.assertTrue(measurement_label(self.fit, item))

    def test_all_article_rows_are_reachable_and_use_valid_dimensions(self):
        for (brand, model), rows in sl.MODEL_CHARTS.items():
            slot = sl.MODEL_SLOTS.get((brand, model))
            axes = {'top': (0,), 'bottom': (1, 2), 'one_piece': (0, 1, 2)}.get(slot, (0, 1, 2))
            for label, bounds in rows:
                with self.subTest(brand=brand, model=model, label=label):
                    point = tuple(sum(span) / 2 if span else None for span in bounds)
                    self.assertTrue(all(bounds[i] and bounds[i][0] <= bounds[i][1] for i in axes))
                    self.assertEqual(sl._clothing_label(rows, axes, point), label)
        for key, lengths in sl.MODEL_INSOLES.items():
            first = sl.FIRST_SIZE.get(key, 36)
            previous = 0
            for index, length in enumerate(lengths):
                if length is None:
                    continue
                self.assertGreater(length, previous, key)
                self.assertEqual(sl._insole_label(key[0], lengths, length - 7, first), str(first + index), key)
                previous = length
            for label in sl.DERIVED_INSOLES.get(key, ()):
                self.assertTrue(lengths[int(label) - first], key)

    def test_insole_start_gaps_clearance_and_inferred_rows(self):
        shoe = self.item("Donna D'Oro", '34', '196288', 'Туфли')
        for foot, expected in ((21, ''), (21.1, '34'), (21.6, '34'), (21.7, ''), (21.8, '35')):
            self.fit.body_measurements_json = {'foot_length_cm': foot}
            self.assertEqual(measurement_label(self.fit, shoe), expected)
        shoe = self.item('Covani', '37', '202194', 'Туфли')
        self.fit.body_measurements_json = {'foot_length_cm': 23.7}
        self.assertEqual(measurement_label(self.fit, shoe), '37')
        self.assertEqual(estimate_basis(shoe), 'derived')
        self.assertEqual(estimate_basis(shoe, '39'), 'insole')
        shoe.external_id = '202194'
        self.assertEqual(estimate_basis(shoe), 'reference')

    def test_numeric_extensions_are_bounded_and_article_specific(self):
        for brand, article, title, size, values, basis in (
            ('Barbara Lebek', '200760', 'Юбка', '58', (125, 110, 132), 'brand'),
            ('UNQ', '191807', 'Брюки', '56', (112, 96, 122), 'derived'),
            ('Glenfield', '219533', 'Брюки', '56', (115, 94, 120), 'derived'),
            ('PAIS', '181166', 'Джемпер', '38', (78, 60, 86), 'derived'),
            ('Mitica Luna', '191513', 'Джинсы', '38', (88, 72, 90), 'garment'),
            ('Bluebeery', '204885', 'Жакет', '58', (120, 104, 130), 'brand'),
            ('Bluebeery', '216319', 'Блузка', '56', (120, 104, 130), 'brand'),
            ('Bluebeery', '216319', 'Блузка', '58', (126, 104, 130), 'derived'),
            ('Maria Bellentani', '177230', 'Брюки', '50', (100, 82, 108), 'waist_only'),
        ):
            with self.subTest(brand=brand, article=article, size=size):
                item = self.item(brand, size, article, title)
                self.fit.body_measurements_json = dict(zip(('chest_cm','waist_cm','hips_cm'), values))
                self.assertEqual(measurement_label(self.fit, item), size)
                self.assertEqual(estimate_basis(item), basis)
        self.fit.body_measurements_json = {'waist_cm': 96, 'hips_cm': 122}
        self.assertEqual(measurement_label(self.fit, self.item('UNQ', '56', '999997', 'Брюки')), '')
        dress = self.item('Serginnetti', '56', title='Платье')
        dress.source = 'serginnetti'
        self.fit.body_measurements_json = {'chest_cm':112, 'waist_cm':94, 'hips_cm':120}
        self.assertEqual(measurement_label(self.fit, dress), '56')
        self.assertEqual(estimate_basis(dress), 'derived')
        self.assertEqual(estimate_basis(dress, '54'), 'brand')
        self.fit.body_measurements_json['chest_cm'] = 115
        self.assertEqual(measurement_label(self.fit, dress), '')

    def test_garment_cut_and_ambiguous_names(self):
        tunic = self.item('Fabretti', '48', '217822', 'Туника с ярусной юбкой')
        self.fit.body_measurements_json = {'chest_cm': 96}
        self.assertEqual(measurement_label(self.fit, tunic), '48')
        self.assertEqual(estimate_basis(tunic), 'garment')
        tunic.title = 'Юбка к тунике'
        self.assertIsNone(measurement_label(self.fit, tunic))
        self.assertEqual(estimate_basis(tunic), 'reference')
        # No 48 in this cut. Do not select either neighbour.
        self.assertEqual(measurement_label(self.fit, self.item('Fabretti', '46', '217823')), '')
        self.fit.body_measurements_json = {'chest_cm': 92}
        self.assertEqual(measurement_label(self.fit, self.item('Eiszeit', '48', '216796')), '48')
        self.assertEqual(measurement_label(self.fit, self.item('Fabretti', '46', '217823')), '46')
        self.assertIsNone(measurement_label(self.fit, self.item('Eiszeit', '52', '198662', 'Платье')))
