import unittest

import pandas as pd

from coffee_economics.scrape import variant_weight, product_rows, resolved_weight, is_coffee
from coffee_economics.publish import table_records, repair_history_weights
from coffee_economics.weekly import prepare_inventory


RWANDA = '''<p>Light roast. Limited Modern release.</p>
<p><strong>Variety:</strong> Red Bourbon<br><strong>Package Size:</strong> 10 oz (280 g)<br>
<strong>Format:</strong> Whole Bean</p>
<p>We brought two 60 kg bags of this lot to our roastery in Vancouver.</p>
<p>V60 Brew Guide: Dose: 15 g Water: 225 g Bloom with 35 g.</p>'''


class NetWeightTests(unittest.TestCase):
    def test_kafiex_mineral_concentrate_is_not_a_bag_of_coffee(self):
        self.assertFalse(is_coffee({'title': 'APAX LAB KONFLUX 20 mL',
            'body_html': 'Enhance your coffee with this limited-edition mineral concentrate.'}, True))

    def test_kafiex_retail_label_wins_over_import_sacks_and_shipping_weight(self):
        product = {'title': 'Rwanda – Natural Anaerobic Twist', 'product_type': 'Coffee',
                   'handle': 'rwanda', 'body_html': RWANDA,
                   'variants': [{'title': 'Default Title', 'price': 22, 'grams': 298, 'available': True}]}
        raw = pd.DataFrame(product_rows(product, {'name': 'Kafiex', 'url': 'https://a.test'}, 'USD', '2026-12-29T20:25:44Z'))
        self.assertEqual(raw.iloc[0]['Weight (g)'], 280)
        record = table_records(raw, [])[0]
        self.assertEqual(record['bag_price'], 22)
        self.assertEqual(record['bag_quantity_g'], 280)
        self.assertAlmostEqual(record['price_per_250g'], 19.642857, places=6)

    def test_narrative_sacks_other_sizes_and_recipes_are_not_retail_sizes(self):
        for html in ['<p>We brought two 60 kg bags to our roastery.</p>',
                     '<p>This coffee arrived in 60kg bags.</p>',
                     '<p>Also available in 5lb bags.</p>',
                     '<p>Brew 20g coffee with 300g water.</p>']:
            self.assertEqual(variant_weight({'title': 'Coffee', 'body_html': html}, {})[0], 0)
        self.assertAlmostEqual(variant_weight({'body_html': '<p>12oz bag</p>'}, {})[0], 340.1942775, places=3)

    def test_equivalent_metric_units_are_preferred_and_multiple_sizes_are_ambiguous(self):
        for value in ['10 oz (280 g)', '280 g / 10 oz']:
            self.assertEqual(variant_weight({'body_html': f'<p>Package Size: {value}</p>'}, {})[0], 280)
        for value in ['250g / 1kg', '10 oz (2kg)']:
            self.assertEqual(variant_weight({'body_html': f'<p>Package Size: {value}</p>'}, {})[0], 0)
        self.assertEqual(variant_weight({'body_html': '<p>Package Size: 250g</p><p>Bag size: 1kg</p>'}, {})[0], 0)
        self.assertEqual(variant_weight({'body_html': '<p>250g</p><p>1kg bag</p>'}, {})[0], 0)
        self.assertEqual(variant_weight({'body_html': '<div><h3>Brew guide</h3><p>20g</p></div>'}, {})[0], 0)
        self.assertEqual(resolved_weight({'Weight (g)': 250, 'Weight source': 'description net weight',
                         'Description': 'Package Size: 250g / 1kg'}), (0, 'unknown'))

    def test_new_bounded_package_evidence_survives_flattened_snapshot_description(self):
        product = {'title': 'Coffee', 'product_type': 'Coffee', 'body_html': '<p>Washed coffee.</p><p>12oz bag</p>',
                   'variants': [{'title': 'Default Title', 'price': 20, 'available': True}]}
        raw = pd.DataFrame(product_rows(product, {'name': 'A', 'url': 'https://a.test'}, 'USD', 'today'))
        self.assertEqual(raw.iloc[0]['Weight source'], 'description package label')
        self.assertAlmostEqual(table_records(raw, [])[0]['bag_quantity_g'], 340.194, places=3)

    def test_retained_bad_weights_are_repaired_or_withheld_in_table_and_feed(self):
        row = {'Roaster': 'A', 'Bean Name': 'Rwanda Coffee', 'Variant': 'Default Title',
               'Price ($)': 22, 'Currency': 'USD', 'Available': True, 'Weight (g)': 60000,
               'Weight source': 'description package size', 'URL': 'https://a.test/products/rwanda',
               'Description': 'Package Size: 10 oz (280 g) Format: Whole Bean. We bought two 60 kg bags.',
               'Fetched At': '2026-12-29T20:25:44Z'}
        record = table_records(pd.DataFrame([row]), [])[0]
        self.assertEqual(record['bag_quantity_g'], 280)
        self.assertEqual(record['date_fetched'], row['Fetched At'])
        self.assertEqual(prepare_inventory(pd.DataFrame([row])).iloc[0]['Weight (g)'], 280)
        row['Description'] = 'We brought two 60 kg bags of this lot to the roastery.'
        self.assertEqual(resolved_weight(row), (0, 'unknown'))
        self.assertIsNone(table_records(pd.DataFrame([row]), [])[0]['price_per_250g'])
        self.assertEqual(prepare_inventory(pd.DataFrame([row])).iloc[0]['Weight (g)'], 0)

    def test_unsized_variant_cannot_inherit_another_variants_bag_size(self):
        row = {'Bean Name': 'Coffee', 'Variant': 'Small tin', 'Weight (g)': 60000,
               'Weight source': 'description package size', 'Description': 'Package Size: 250g'}
        self.assertEqual(resolved_weight(row, ['Small tin', '1kg']), (0, 'unknown'))

    def test_history_repair_matches_exact_bag_and_preserves_observed_price_and_date(self):
        base = {'roaster': 'A', 'coffee_url': 'https://a.test/coffee', 'date_fetched': '2026-12-29T20:25:44Z',
                'bag_price': 22, 'currency': 'USD', 'bag_label': 'Default Title',
                'bag_quantity_g': 60000, 'price_per_250g': .091667, 'weight_source': 'description package size'}
        corrected = {**base, 'bag_quantity_g': 280, 'price_per_250g': 19.642857,
                     'price_per_250g_usd': 19.642857, 'weight_source': 'description net weight'}
        history = [dict(base), {**base, 'bag_label': 'Another size'},
                   {**base, 'date_fetched': '2026-12-20T20:25:44Z'}]
        repair_history_weights(history, [corrected])
        self.assertEqual(history[0]['bag_quantity_g'], 280)
        self.assertEqual(history[0]['bag_price'], 22)
        self.assertEqual(history[0]['date_fetched'], base['date_fetched'])
        self.assertIsNone(history[1]['price_per_250g'])
        self.assertIsNone(history[2]['price_per_250g'])


if __name__ == '__main__':
    unittest.main()
