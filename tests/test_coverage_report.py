import unittest

from coffee_economics.coverage_report import merge_coverage


class CoverageReportTests(unittest.TestCase):
    def test_discovery_only_roasters_appear_without_fabricated_catalog_counts(self):
        discovery = [{'name':'Caffè Amouri','url':'https://www.caffeamouri.com/',
                      'checked_at':'2026-12-14T00:07:01Z','adapter_status':'Platform adapter needed'}]
        row = merge_coverage([], discovery)[0]
        self.assertEqual(row['roaster'],'Caffè Amouri')
        self.assertEqual(row['coverage_status'],'Platform adapter needed')
        self.assertEqual(row['checked_at'],'2026-12-14T00:07:01Z')
        self.assertEqual(row['catalog_fetched_at'],'')
        for key in ['available_offers','available_coffees','pages_checked','country_known_offers','excluded_coffees']:
            self.assertIsNone(row[key])

    def test_imported_roasters_are_deduplicated_by_domain_and_keep_original_fetch_dates(self):
        coverage = [{'roaster':'A','roaster_url':'https://a.test/collections/coffee',
                     'catalog_fetched_at':'2026-12-01T12:00:00Z','available_offers':10}]
        discovery = [{'name':'A discovery name','url':'https://www.a.test/',
                      'checked_at':'2026-12-13T12:00:00Z','adapter_status':'Previously unsupported'}]
        checks = [{'roaster':'A','status':'failed','checked_at':'2026-12-14T12:00:00Z','error':'Timeout'}]
        rows = merge_coverage(coverage,discovery,checks)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['roaster'],'A')
        self.assertEqual(rows[0]['available_offers'],10)
        self.assertEqual(rows[0]['catalog_fetched_at'],'2026-12-01T12:00:00Z')
        self.assertEqual(rows[0]['checked_at'],'2026-12-14T12:00:00+00:00')
        self.assertEqual(rows[0]['coverage_status'],'Fetch failed; retained catalog: Timeout')
        self.assertNotIn('checked_at',coverage[0])

    def test_repeated_merge_does_not_duplicate_or_convert_discovery_rows_into_imported_catalogs(self):
        discovery = [{'name':'Rare Bird','url':'https://rarebirdcoffee.com','adapter_status':'No supported catalog'}]
        rows = merge_coverage([],discovery)
        rows = merge_coverage(rows,discovery)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['coverage_status'],'No supported catalog')
        self.assertIsNone(rows[0]['available_offers'])


if __name__ == '__main__':
    unittest.main()

class CoverageWorkTests(unittest.TestCase):
    def test_missing_listings_count_only_eligible_seen_coffees(self):
        import pandas as pd
        from coffee_economics.coverage_report import coverage_records,with_triage
        base={'Roaster':'A','Bean Name':'Coffee','Product type':'Coffee','Variant':'250g','Available':True,
              'Tags':'','Description':'','Page status':'Not checked','Listing status':'Catalog only','Fetched At':'2026-12-30T00:00:00Z'}
        raw=pd.DataFrame([{**base,'URL':'https://a.test/listed','Page status':'Checked'},
                          {**base,'URL':'https://a.test/missed'},
                          {**base,'URL':'https://a.test/gear','Product type':'Equipment','Tags':'Equipment'},
                          {**base,'URL':'https://a.test/archive','Listing status':'Archived'}])
        coverage=coverage_records(raw,[{'roaster':'A','coffee_url':'https://a.test/listed','origin_country':'Brazil'}],
                                  [{'name':'A','url':'https://a.test'}])[0]
        self.assertEqual(coverage['available_coffees'],1)
        self.assertEqual(coverage['pages_checked'],1)
        self.assertEqual(coverage['missing_listings'],1)
        self.assertEqual(with_triage(coverage)['triage_status'],'Review missing listings')
        self.assertEqual(with_triage({'catalog_fetched_at':''})['triage_priority'],1)
        self.assertEqual(with_triage({'coverage_status':'Fetch failed: Timeout'})['triage_priority'],0)
