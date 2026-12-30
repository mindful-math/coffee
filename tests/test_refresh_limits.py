import unittest
from unittest.mock import Mock, patch

import requests

from coffee_economics.scrape import CatalogSession, FetchBudgetExceeded, enrich_pages, make_session, is_coffee
from coffee_economics.coffee_metadata import extract_metadata, clean_field
from coffee_economics.normalization import places


class RefreshLimitsTests(unittest.TestCase):
    def test_bona_brewing_equipment_does_not_become_coffee(self):
        for title in ['Stainless Steel Coffee Server', 'Kalita Wave 185']:
            self.assertFalse(is_coffee({'title': title}, trusted_collection=True))

    def test_requests_cap_read_and_connect_timeouts_without_read_retries(self):
        with patch('requests.Session.request', return_value=Mock()) as request:
            with make_session() as session:
                session.get('https://a.test', timeout=30)
                self.assertEqual(request.call_args.kwargs['timeout'], (5, 20))
                retries = session.adapters['https://'].max_retries
                self.assertEqual(retries.read, 0)
                self.assertEqual(retries.status, 0)
                self.assertFalse(retries.respect_retry_after_header)

    def test_budget_stops_network_and_optional_enrichment_preserves_prices(self):
        with CatalogSession(0) as session:
            with patch('requests.Session.request') as request:
                with self.assertRaises(FetchBudgetExceeded):
                    session.get('https://a.test')
                request.assert_not_called()
            rows = [{'URL': 'https://a.test/coffee', 'Available': True,
                     'Price ($)': 20, 'Page status': 'Not checked'}]
            enrich_pages(rows, session, delay=0)
        self.assertEqual(rows[0]['Price ($)'], 20)
        self.assertTrue(rows[0]['Available'])
        self.assertEqual(rows[0]['Page status'], 'Not checked: roaster fetch budget exhausted')

    def test_farm_labels_recover_names_without_narratives_or_producer_guesses(self):
        for label in ['Farm(s)', 'Farms', 'Farm name', 'Estate', 'Finca']:
            html = f'<p>{label}: Las Tres Peñas is located in Honduras.</p>'
            self.assertEqual(extract_metadata(html)['Farm'], 'Las Tres Peñas')
            result = places({'Description': f'{label}: Las Tres Peñas City: Las Vegas Country: Honduras'})
            self.assertEqual(result['origin_farm'], 'Las Tres Peñas')
            self.assertEqual(result['origin_city'], 'Las Vegas')
        self.assertEqual(extract_metadata(description='He acquired five more farms: A, B and C.')['Farm'], '')
        self.assertEqual(extract_metadata(description="Estate - pronounced 'Esstartay' is our espresso blend.")['Farm'], '')
        self.assertEqual(extract_metadata(description='Farms: Mixed Elevation: 1350 masl')['Farm'], '')
        for narrative in ['Raul Rodriguez, a coffee producer, owns and operates the farm.',
                          'Mount Elgon sits along the border of Uganda and Kenya',
                          '“Coffee growing in Carmo de Minas']:
            self.assertEqual(clean_field('Farm', narrative), '')
        self.assertEqual(clean_field('Farm', 'La Laja and Finca El Mirador. After depulping, the coffee'),
                         'La Laja and Finca El Mirador')
        self.assertEqual(places({'Description': 'Producer: Juan Perez'})['origin_farm'], '')
        self.assertEqual(places({'Description': 'Producer: Finca El Diviso'})['origin_farm'], 'El Diviso')
        self.assertEqual(places({'Description': 'Farm: El Diviso City: Pitalito'},
                                cleared_fields={'Farm', 'City'})['origin_farm'], '')
        first = places({'Origin': 'Colombia', 'Farm': 'El Diviso'})
        first['origin_countries'].append('Brazil')
        self.assertEqual(places({'Origin': 'Colombia', 'Farm': 'El Diviso'})['origin_countries'], ['Colombia'])


if __name__ == '__main__':
    unittest.main()
