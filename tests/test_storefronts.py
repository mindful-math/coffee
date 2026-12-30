import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import pandas as pd

from coffee_economics.normalization import places, roast_level, varieties, blend_status, multiple_varieties
from coffee_economics.coffee_metadata import extract_metadata, clean_field
from coffee_economics.publish import table_records
from coffee_economics.roaster_rules import validate_overrides
from coffee_economics.scrape import fetch_roaster, load_roasters, is_coffee, variant_weight, enrich_pages, product_rows
from coffee_economics.storefronts import discover, woo_variants
from coffee_economics.roaster_locations import locate
from bs4 import BeautifulSoup
from coffee_economics.test_roaster import main


def squarespace_payload():
    return {'collection': {'type': 13}, 'website': {'siteTitle': 'Test Coffee'},
            'websiteSettings': {'storeSettings': {'defaultCurrency': 'USD'}},
            'items': [{'id': '1', 'title': 'Topazio Coffee', 'fullUrl': '/coffee-shop/p/coffee',
                       'excerpt': '<p>Variety: Geisha</p><p>Process: natural</p>',
                       'structuredContent': {'variants': [
                           {'id': 'a', 'attributes': {'Weight': '100 g'}, 'weight': 1,
                            'price': 900, 'salePrice': 700, 'onSale': False, 'qtyInStock': 2},
                           {'id': 'b', 'optionValues': [{'value': '250 g'}], 'weight': 1,
                            'priceMoney': {'currency': 'USD', 'value': '18.00'},
                            'salePriceMoney': {'currency': 'USD', 'value': '15.00'},
                            'onSale': True, 'unlimited': True},
                           {'id': 'c', 'attributes': {'Weight': '1 kg'}, 'price': 4000, 'qtyInStock': 0},
                           {'id': 'd', 'weight': 8, 'price': 1000, 'qtyInStock': 1}]}}]}


def raw_offer():
    return pd.DataFrame([{'Roaster': 'A', 'Bean Name': 'Coffee', 'Available': True,
                          'Weight (g)': 250, 'Weight source': 'variant label',
                          'Price ($)': 20, 'Currency': 'USD', 'URL': 'https://a.test/products/coffee',
                          'Fetched At': '2026-12-13T12:00:00Z'}])


class StorefrontTests(unittest.TestCase):
    def test_community_lot_can_be_single_origin_and_a_blend_with_six_varieties(self):
        value='Red and Yellow Caturra • Red and Yellow Catuai • Bourbon • Pache'
        self.assertEqual(varieties(value), ['Bourbon','Pache','Red Catuai','Red Caturra','Yellow Catuai','Yellow Caturra'])
        self.assertEqual(multiple_varieties(varieties(value)), 'Yes')
        self.assertEqual(multiple_varieties(['Ethiopian Heirloom']), '')
        row={'Coffee type':'Single origin / lot', 'Bean Name':'Jinotega - Single Origin Coffee Beans',
             'Variety':value,'Description':'This community lot brings together varieties from several producers throughout the region.'}
        self.assertEqual(blend_status(row)[0], 'Yes')
        row['Description']='Single farm lot from Finca A, with Red and Yellow Caturra.'
        self.assertEqual(blend_status(row)[0], 'No')
        row['Description']=''
        self.assertEqual(blend_status(row)[0], '')
        raw=raw_offer();raw['Bean Name']=row['Bean Name'];raw['Variety']=value;raw['Coffee type']='Single origin / lot'
        raw['Description']='This community lot brings together coffee from several producers in Nicaragua.'
        record=table_records(raw,[])[0]
        self.assertEqual(record['blend'], 'Yes')
        self.assertEqual(record['multiple_varieties'], 'Yes')
        self.assertEqual(len(record['varietals']),6)

    def test_geocoding_prefers_unique_administrative_city_but_rejects_ambiguity(self):
        session=Mock()
        city={'name':'Alexandria','admin1':'Virginia','country_code':'US','latitude':38.80484,'longitude':-77.04692,'feature_code':'PPLA2'}
        district={**city,'latitude':36.77,'longitude':-76.2,'feature_code':'PPL'}
        session.get.return_value=Mock(json=lambda:{'results':[district,city]})
        roaster={'city':'Alexandria','state':'Virginia','country':'US'}
        self.assertEqual(locate(roaster,session)['latitude'],38.80484)
        district['feature_code']='PPLA2'
        self.assertNotIn('latitude',locate(roaster,session))

    def test_zip_and_dc_name_alias_resolve_location_without_guessing_first_hit(self):
        session=Mock()
        city={'name':'Springfield','admin1':'Virginia','country_code':'US','latitude':38.79,'longitude':-77.19,'feature_code':'PPL','postcodes':['22153']}
        other={**city,'latitude':37.6,'postcodes':[]}
        session.get.return_value=Mock(json=lambda:{'results':[other,city]})
        self.assertEqual(locate({'city':'Springfield','state':'Virginia','country':'US','postal_code':'22153'},session)['latitude'],38.79)
        session.get.return_value=Mock(json=lambda:{'results':[{'name':'Washington D.C.','admin1':'District of Columbia',
                       'country_code':'US','latitude':38.9,'longitude':-77.03,'feature_code':'PPLC'}]})
        self.assertEqual(locate({'city':'Washington','state':'District of Columbia','country':'US'},session)['latitude'],38.9)

    def test_grind_axis_not_size_text_selects_whole_bean_price(self):
        product = {'title': 'Coffee', 'product_type': 'Coffee', 'handle': 'coffee',
                   'options': [{'name': 'Select Grind', 'position': 1}, {'name': 'Size', 'position': 2}],
                   'variants': [
                       {'title': 'Whole Bean / 12oz', 'option1': 'Whole Bean', 'option2': '12oz', 'price': 19, 'available': True},
                       {'title': 'Whole Bean / 5lb - Whole Bean', 'option1': 'Whole Bean', 'option2': '5lb - Whole Bean', 'price': 100, 'available': True},
                       {'title': 'Auto Drip / 5lb - Whole Bean', 'option1': 'Auto Drip', 'option2': '5lb - Whole Bean', 'price': 19, 'available': True}]}
        rows = product_rows(product, {'name': 'A', 'url': 'https://a.test'}, 'USD', 'today')
        self.assertEqual([row['Price ($)'] for row in rows], [19, 100])
        self.assertEqual(len(table_records(pd.DataFrame(rows), [])), 2)
        self.assertFalse(is_coffee({'title': 'Boxed Coffee', 'body_html': '128 oz of freshly brewed coffee'}))

    def test_squarespace_prices_stock_net_weights_urls_and_conflicts(self):
        roaster = {'name': 'A', 'url': 'https://a.test/coffee-shop', 'type': 'squarespace'}
        session = Mock()
        session.get.return_value = Mock(json=lambda: squarespace_payload())
        rows = fetch_roaster(roaster, session, delay=0, details=False)
        self.assertEqual([row['Price ($)'] for row in rows], [9, 15, 40, 10])
        self.assertEqual([row['Available'] for row in rows], [True, True, False, True])
        self.assertEqual([row['Weight (g)'] for row in rows], [100, 250, 1000, 0])
        self.assertTrue(all(row['URL'] == 'https://a.test/coffee-shop/p/coffee' for row in rows))
        records = table_records(pd.DataFrame(rows), [roaster])
        self.assertEqual(len(records), 3)
        self.assertTrue(all(row['varietals']==['Topazio'] and row['metadata_review'] for row in records))
        self.assertTrue(all(row['varietal_declared']=='Gesha' and 'Product name' in row['varietal_source'] for row in records))
        self.assertIsNone(next(row for row in records if row['bag_quantity_g'] is None)['price_per_250g'])

    def test_squarespace_pagination_repetition_and_currency_fail_closed(self):
        roaster = {'name': 'A', 'url': 'https://a.test/coffee-shop', 'type': 'squarespace'}
        payload = squarespace_payload()
        payload['pagination'] = {'nextPageUrl': '/coffee-shop?offset=1'}
        session = Mock()
        session.get.return_value = Mock(json=lambda: payload)
        with self.assertRaisesRegex(ValueError, 'repeated products'):
            fetch_roaster(roaster, session, delay=0, details=False)
        payload.pop('pagination')
        payload['items'][0]['structuredContent']['variants'][1]['salePriceMoney']['currency'] = 'CAD'
        with self.assertRaisesRegex(ValueError, 'currency'):
            fetch_roaster(roaster, session, delay=0, details=False)

    def test_discovers_squarespace_shop_and_rejects_incomplete_square_bootstrap(self):
        session = Mock()
        session.get.side_effect = [Mock(json=lambda: {}),
                                   Mock(text='<meta content="Squarespace"><a href="/coffee-shop">Shop</a>'),
                                   Mock(json=lambda: {}), Mock(json=lambda: squarespace_payload())]
        result = discover('https://a.test', session)
        self.assertEqual(result, {'name': 'Test Coffee', 'url': 'https://a.test/coffee-shop', 'type': 'squarespace'})
        session.get.side_effect = [Mock(json=lambda: {}), Mock(text='window.__BOOTSTRAP_STATE__ = {"square":true}')]
        with self.assertRaisesRegex(ValueError, 'Square Online public storefront bootstrap is incomplete'):
            discover('https://a.test', session)

    def test_source_backed_override_wins_over_declared_field_and_can_clear_it(self):
        raw = raw_offer()
        raw['Bean Name'] = 'Topazio Coffee'
        raw['Description'] = 'Variety: Geisha'
        raw['Variety'] = 'Geisha'
        overrides = {'https://a.test/products/coffee': {'fields': {'Variety': 'Topazio'},
                     'source_url': 'https://a.test/correction', 'note': 'Roaster confirmed cultivar'}}
        validate_overrides(overrides)
        roaster = {'name': 'A', 'url': 'https://a.test', 'metadata_overrides': overrides}
        self.assertEqual(table_records(raw, [roaster])[0]['varietals'], ['Topazio'])
        overrides['https://a.test/products/coffee']['fields'] = {'Price ($)': '1'}
        with self.assertRaisesRegex(ValueError, 'price/weight'):
            validate_overrides(overrides)

    def test_explicit_country_in_farm_address_is_used_without_guessing_city(self):
        self.assertEqual(places({'Farm': 'Fazenda Guariroba, Minas Gerais, Brazil'})['origin_country'], 'Brazil')
        self.assertEqual(places({'Farm': 'La India'})['origin_country'], '')
        self.assertEqual(places({'Farm': 'Fazenda Guariroba, Minas Gerais, Brazil'})['origin_city'], '')

    def test_weekly_registry_accepts_both_adapters(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'roasters.json'
            path.write_text(json.dumps([{'name': 'A', 'url': 'https://a.test', 'type': 'squarespace'}]))
            self.assertEqual(load_roasters(path)[0]['type'], 'squarespace')

    def test_coffee_categories_admit_generic_blends_and_exclude_cleaner(self):
        payload = squarespace_payload()
        item = payload['items'][0]
        item.update(title='Golden Hour', excerpt='<p>Medium Roast Blend</p>', categoryIds=['coffee'])
        payload['nestedCategories'] = {'categories': [{'id': 'coffee', 'displayName': 'Coffee'}]}
        session = Mock()
        session.get.return_value = Mock(json=lambda: payload)
        rows = fetch_roaster({'name': 'A', 'url': 'https://a.test/shop', 'type': 'squarespace'}, session, delay=0, details=False)
        row = table_records(pd.DataFrame(rows), [])[0]
        self.assertEqual(row['roast_level'], 'Medium')
        self.assertEqual(row['blend'], 'Yes')
        self.assertFalse(is_coffee({'title': 'PuroCaff', 'body_html': 'Espresso parts cleaner 15oz'}))
        self.assertFalse(is_coffee({'title': 'Coffee Origins', 'body_html': 'Lineage Academy (84 Pages) All about coffee'}))
        self.assertFalse(is_coffee({'title': 'Green Espresso (Unroasted)', 'product_type': 'Coffee'}))

    def test_explicit_size_labels_are_supported_but_recipe_weights_are_not(self):
        self.assertAlmostEqual(variant_weight({'title':'Coffee'}, {'title':'12-oz'})[0],340.1942775,places=3)
        self.assertEqual(variant_weight({'title':'Coffee 1 Kilo'}, {'title':'Default Title'})[0],1000)
        for html, expected in [('<p>8.8 oz</p><p>Roast Level: Medium</p>', 249.4758035),
                               ('<p>All Tubes Are 40g</p>', 40),
                               ('<p>12oz bag</p>', 340.1942775),
                               ('<div>Shipping weight:<p>340g</p></div>', 0),
                               ('<p>Brew 20g coffee with 300g water.</p>', 0)]:
            self.assertAlmostEqual(variant_weight({'title': 'Coffee', 'body_html': html}, {})[0], expected, places=3)

    def test_grocery_gear_pods_and_subscription_packs_do_not_enter_bag_comparison(self):
        for title in ['Organic Black Beans','Barista Basics Frothing Pitcher 32oz','Coffee Pods',
                      'Coffee Croc Charms','Espresso Tamper','Donate A Coffee Tree','32oz Cold Brew Growler']:
            self.assertFalse(is_coffee({'title':title,'product_type':'Coffee','body_html':'Enjoy fresh coffee'}),title)
        self.assertFalse(is_coffee({'title':'The Known Universe','body_html':'All 6 of our signature blends of freshly roasted coffee'}))
        self.assertFalse(is_coffee({'title':"Roaster's Pick",'body_html':'You can choose either two 12 oz bags or a 5 lb bag monthly subscription.'}))
        product={'title':'Coffee','body_html':'Available in 5lb bags', 'variants':[
            {'title':'5lb'},{'title':'Single Serve - Single Box'},{'title':'Small Tin'}]}
        self.assertEqual(variant_weight(product,product['variants'][2]),(0,'unknown'))
        product['variants']=[{'title':label,'price':20,'available':True} for label in ['250g / Whole Bean','2-x-12oz','Single Serve - Single Box','Case of 6']]
        self.assertEqual(len(product_rows(product,{'name':'A','url':'https://a.test'},'USD','today')),1)

    def test_recommended_product_size_is_not_used_as_parent_net_weight(self):
        row = raw_offer().iloc[0].to_dict()
        row.update({'Bean Name': 'Coffee', 'Variant': 'Default Title', 'Weight (g)': 0, 'Weight source': 'unknown',
                    'Tags': '', 'Roast date': '', 'Metadata evidence': ''})
        session = Mock()
        session.get.return_value = Mock(text='<main><h1>Coffee</h1><div class="product__description">Washed coffee</div>'
                                             '<product-recommendations><p>250g</p></product-recommendations></main>',
                                        url=row['URL'])
        enrich_pages([row], session, delay=0)
        self.assertEqual(row['Weight (g)'], 0)

    def test_roast_level_is_from_explicit_labels_and_normalized(self):
        self.assertEqual(clean_field('Process','Decaf Swiss Water Size Choose An Option 12 oz 2 lb Add to cart'), 'Decaf Swiss Water')
        self.assertEqual(roast_level('MEDIUM / LIGHT ROAST'), 'Light-Medium')
        self.assertEqual(roast_level('espresso'), '')
        self.assertEqual(roast_level('Espresso roast'), '')
        self.assertEqual(roast_level('3'), '')
        self.assertEqual(roast_level('Experience'), '')
        self.assertEqual(roast_level('Light Agtron #128'), 'Light')
        self.assertEqual(roast_level('Medium Dark Blend'), 'Medium-Dark')
        self.assertEqual(extract_metadata('<p>Dark chocolate and honey notes</p>')['Roast level'], '')
        self.assertEqual(extract_metadata('<p>Medium Roast Blend</p>')['Roast level'], 'Medium')

    def test_woocommerce_accepts_empty_attribute_arrays_but_rejects_unknown_structures(self):
        import json
        product={'type':'variable','name':'Coffee','is_in_stock':True}
        soup=BeautifulSoup('<form data-product_variations=""></form>','html.parser')
        variant={'variation_id':1,'attributes':[],'display_price':20,'is_in_stock':True,'variation_is_active':True,'is_purchasable':True}
        soup.form['data-product_variations']=json.dumps([variant])
        self.assertEqual(woo_variants(product,soup)[0]['price'],20)
        variant['attributes']=['unrecognized']
        soup.form['data-product_variations']=json.dumps([variant])
        with self.assertRaisesRegex(ValueError,'Unrecognized variant attributes'):
            woo_variants(product,soup)

    def test_woocommerce_uses_variation_price_not_subscription_or_parent_minimum(self):
        product = {'name': 'Coffee', 'type': 'variable', 'is_in_stock': True,
                   'prices': {'price': '999', 'currency_minor_unit': 2}}
        variants = [{'variation_id': 1, 'attributes': {'attribute_size': '250g', 'attribute_grind': 'Whole Bean'},
                     'display_price': 21.99, 'display_regular_price': 25, 'is_in_stock': True,
                     'variation_is_active': True, 'is_purchasable': True},
                    {'variation_id': 2, 'attributes': {'attribute_size': '1kg'}, 'display_price': 70,
                     'is_in_stock': False, 'variation_is_active': True, 'is_purchasable': True}]
        soup = BeautifulSoup('<form></form>', 'html.parser')
        soup.form['data-product_variations'] = json.dumps(variants)
        rows = woo_variants(product, soup)
        self.assertEqual([row['price'] for row in rows], [21.99, 70])
        self.assertEqual([row['available'] for row in rows], [True, False])
        soup.form['data-product_variations'] = 'false'
        with self.assertRaisesRegex(ValueError, 'No public variant prices'):
            woo_variants(product, soup)

    def test_location_geocoding_requires_matching_city_region_and_country(self):
        roaster = {'city': 'Portland', 'state': 'Maine', 'country': 'US'}
        session = Mock()
        session.get.return_value = Mock(json=lambda: {'results': [
            {'name': 'Portland', 'admin1': 'Oregon', 'country_code': 'US', 'latitude': 45, 'longitude': -122},
            {'name': 'Portland', 'admin1': 'Maine', 'country_code': 'US', 'latitude': 43.66, 'longitude': -70.25}]})
        result = locate(roaster, session)
        self.assertEqual(result['latitude'], 43.66)
        self.assertEqual(result['location_accuracy'], 'city')
        session.get.return_value = Mock(json=lambda: {'results': []})
        self.assertNotIn('latitude', locate(roaster, session))


class BatchTests(unittest.TestCase):
    def test_check_only_leaves_registry_snapshots_and_site_unchanged(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            registry = root / 'registry.json'
            registry.write_text('[]')
            args = ['test', 'https://a.test', '--check-only', '--review', '--roasters', str(registry),
                    '--output-dir', str(root / 'reports'), '--data-dir', str(root / 'data')]
            with patch('sys.argv', args), patch('coffee_economics.test_roaster.probe', return_value=(
                    {'name': 'A', 'url': 'https://a.test'}, raw_offer(), True)), \
                 patch('coffee_economics.test_roaster.publish') as export, patch('coffee_economics.test_roaster.save_snapshot') as snapshot:
                self.assertEqual(main(), 0)
            self.assertEqual(registry.read_text(), '[]')
            export.assert_not_called()
            snapshot.assert_not_called()
            self.assertTrue((root / 'reports/tests/a.test/raw.csv').exists())

    def test_partial_failure_imports_usable_stores_but_returns_failure(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            registry = root / 'registry.json'
            registry.write_text('[]')
            args = ['test', 'https://bad.test', 'https://a.test', '--no-site', '--roasters', str(registry),
                    '--output-dir', str(root / 'reports'), '--data-dir', str(root / 'data')]
            with patch('sys.argv', args), patch('coffee_economics.test_roaster.probe', side_effect=[ValueError('Unsupported'),
                    ({'name': 'A', 'url': 'https://a.test'}, raw_offer(), True)]), \
                 patch('coffee_economics.test_roaster.publish') as export, patch('coffee_economics.test_roaster.write_reports'):
                self.assertEqual(main(), 1)
            self.assertEqual(len(json.loads(registry.read_text())), 1)
            self.assertEqual(export.call_count, 1)


if __name__ == '__main__':
    unittest.main()
