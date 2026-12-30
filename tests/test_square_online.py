import json
import unittest
from unittest.mock import Mock

from coffee_economics.scrape import fetch_roaster
from coffee_economics.storefronts import discover


def bootstrap():
    return 'window.__BOOTSTRAP_STATE__ = ' + json.dumps({
        'siteData': {'user': {'id': 123}, 'site': {'properties': {'classicSiteID': '456'}}},
        'storeInfo': {'currency': 'USD', 'shipping_location_ids': ['LOCATION']},
        'featureFlags': {'ecom.square-online-published-catalog-cache-version': '2026-03-25'},
    }) + ';'


def page(items, total=None, pages=1):
    return Mock(json=lambda: {'data': items, 'meta': {'pagination': {
        'total': len(items) if total is None else total, 'current_page': 1, 'total_pages': pages}}})


def responses():
    item = {'id': 'COFFEE', 'visibility': 'visible', 'name': 'Retail Yellow Bourbon',
            'absolute_site_link': 'https://a.test/product/yellow/COFFEE', 'fulfillable': True,
            'category': {'data': {'name': 'Beans', 'ancestors': [{'name': 'Retail Beans'}]}}}
    skus = [{'id': str(i), 'name': name, 'price': {'current': price},
             'sold_out': sold, 'sellable': True, 'fulfillable': True}
            for i, (name, price, sold) in enumerate([('100 g', 10, False), ('250 g', 20, False), ('1 kg', 65, True)])]
    return [Mock(text=bootstrap()), page([item]), Mock(json=lambda: {'data': item}), page(skus)]


class SquareOnlineTests(unittest.TestCase):
    def test_discovers_square_and_uses_each_skus_price_size_and_stock(self):
        session = Mock()
        session.get.side_effect = [Mock(json=lambda: {}), Mock(text='<title>A Coffee</title>' + bootstrap())]
        roaster = discover('https://a.test', session)
        self.assertEqual(roaster['type'], 'square_online')
        session.get.side_effect = responses()
        rows = fetch_roaster(roaster, session, delay=0)
        self.assertEqual([r['Price ($)'] for r in rows], [10, 20, 65])
        self.assertEqual([r['Weight (g)'] for r in rows], [100, 250, 1000])
        self.assertEqual([r['Available'] for r in rows], [True, True, False])
        self.assertTrue(all(r['Page status'] == 'Checked' for r in rows))
        self.assertTrue(all(r['Farm'] == '' for r in rows))
        self.assertIn('/skus', session.get.call_args.args[0])

    def test_incomplete_catalog_or_unpriced_sku_cannot_replace_old_offers(self):
        roaster = {'name': 'A', 'url': 'https://a.test', 'type': 'square_online'}
        session = Mock()
        response = responses()
        response[1] = page([], total=5)
        session.get.side_effect = response
        with self.assertRaisesRegex(ValueError, 'Incomplete Square Online catalog'):
            fetch_roaster(roaster, session, delay=0)
        response = responses()
        response[-1].json()['data'][1]['price'] = {}
        session.get.side_effect = response
        with self.assertRaisesRegex(ValueError, 'SKU prices'):
            fetch_roaster(roaster, session, delay=0)


if __name__ == '__main__':
    unittest.main()
