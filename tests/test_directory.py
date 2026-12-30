import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import pandas as pd

from coffee_economics.coffeebeaned import crawl, deduplicate, parse_page, public_url, state_links
from coffee_economics.directory_import import check_candidate, integrate, merge_candidates


def page(state='CA', names=('A','B'), total=None, start=1, current=1, ads=True):
    pager = '' if total is None else f'<div class="crd-rdu-count">Showing {start}–{start+len(names)-1} of {total}</div><button class="crd-rdu-page is-current" data-page="{current}">{current}</button>'
    rows = ''.join(f'<div class="crd-rdu-item"><div class="crd-rdu-item-name"><a href="https://{name.lower()}.test">{name} Coffee</a></div><div class="crd-rdu-item-links"><a href="https://www.google.com/maps/search/?query={name}+Coffee+Town+CA">Map</a></div></div>' for name in names)
    return f'<div class="crd-rdu" data-state="{state}"><select name="crd_pp"><option selected value="100">100</option></select>{pager}<div class="crd-asin-ad"><a href="https://ads.test">Advertised coffee</a></div><div class="crd-rdu-list">{rows}</div></div><div class="closed-roasters-list"><a href="https://closed.test">Closed coffee</a></div>'


def lead(name='A', state='CA', host='a.test'):
    return {'name':name, 'url':f'https://{host}', 'directory_state':state, 'directory_country':'US',
            'discovered_from':f'https://coffeebeaned.com/coffee-roaster-list/us-{state.lower()}/?crd_pp=100&crd_page=1',
            'directory_checked_at':'2026-12-16T12:00:00Z','map_url':'','map_query':''}


def raw_offer():
    return pd.DataFrame([{'Roaster':'A', 'Bean Name':'Coffee', 'Available':True, 'Price ($)':20,
        'Weight (g)':250, 'Weight source':'variant label', 'Variant':'250g', 'Variant ID':'one', 'Product ID':'one',
        'Currency':'USD', 'URL':'https://a.test/products/coffee', 'Fetched At':'2026-12-16T12:00:00Z',
        'Variety':'Bourbon','Process':'Washed','Origin':'Brazil'}])


class DirectoryTests(unittest.TestCase):
    def test_state_index_uses_published_links_and_deduplicates_navigation(self):
        html='<a href="/coffee-roaster-list/us-ca/">CA</a><a href="https://coffeebeaned.com/coffee-roaster-list/us-ca/">CA</a><a href="/coffee-roaster-list/us-dc/">DC</a><a href="https://elsewhere.test/coffee-roaster-list/us-ny/">Ad</a>'
        self.assertEqual(list(state_links(html)),['CA','DC'])

    def test_parses_only_live_roaster_rows_and_retains_map_evidence(self):
        result=parse_page(page(total=3), 'CA',lead()['discovered_from'],'2026-12-16T12:00:00Z')
        self.assertEqual([row['name'] for row in result['records']],['A Coffee','B Coffee'])
        self.assertEqual(result['records'][0]['map_query'],'A Coffee Town CA')
        self.assertEqual(result['total'],3)

    def test_single_page_without_pager_is_supported_but_missing_later_pager_fails(self):
        result=parse_page(page(), 'CA',lead()['discovered_from'],'date')
        self.assertEqual(result['total'],2)
        with self.assertRaisesRegex(ValueError,'pagination'):
            parse_page(page(),'CA',lead()['discovered_from'].replace('crd_page=1','crd_page=2'),'date')
        with self.assertRaisesRegex(ValueError,'mismatched'):
            parse_page(page(state='TX'),'CA',lead()['discovered_from'],'date')

    def test_empty_state_requires_an_explicit_no_results_message(self):
        empty=page(names=())
        with self.assertRaisesRegex(ValueError,'explicit no-results'):
            parse_page(empty,'CA',lead()['discovered_from'],'date')
        explicit=empty.replace('<div class="crd-rdu-list">','<div class="crd-rdu-list">No results found.')
        self.assertEqual(parse_page(explicit,'CA',lead()['discovered_from'],'date')['total'],0)

    def test_cross_state_deduplication_retains_all_names_and_listing_sources(self):
        records=deduplicate([lead(),lead('A alias','TX','www.a.test')])
        self.assertEqual(len(records),1)
        self.assertEqual(records[0]['directory_states'],['CA','TX'])
        self.assertEqual(records[0]['directory_names'],['A','A alias'])
        self.assertEqual(len(records[0]['directory_listings']),2)

    def test_crawl_checks_declared_totals_and_refuses_repeated_pages(self):
        client=Mock()
        client.get.side_effect=[{'html':'<a href="/coffee-roaster-list/us-ca/">CA</a>'},
            {'html':page(total=3),'fetched_at':'date'}, {'html':page(total=3),'fetched_at':'date'}]
        with TemporaryDirectory() as directory:
            result=crawl(client,Path(directory)/'directory.json')
        self.assertFalse(result['complete'])
        self.assertIn('requested page 2',result['states']['CA']['error'])
        self.assertEqual(len(result['listings']),2)

    def test_candidate_merge_keeps_previous_review_and_location_details(self):
        existing=[{'name':'Reviewed A','url':'https://www.a.test','note':'manual note','checked_at':'old','adapter_status':'Previous check'}]
        candidate=deduplicate([lead()])[0]
        merged=merge_candidates(existing,{'a.test':candidate},{})
        self.assertEqual(merged[0]['name'],'Reviewed A')
        self.assertEqual(merged[0]['note'],'manual note')
        self.assertEqual(merged[0]['checked_at'],'old')
        self.assertEqual(merged[0]['coffeebeaned']['directory_states'],['CA'])

    def test_invalid_or_nonpublic_links_do_not_enter_the_import_queue(self):
        for url in ['file:///private/data','https://user:secret@a.test','http://127.0.0.1','http://localhost']:
            with self.assertRaises(ValueError): public_url(url)

    def test_checked_catalog_uses_existing_weight_rules(self):
        candidate=deduplicate([lead()])[0]
        with TemporaryDirectory() as directory, patch('coffee_economics.directory_import.discover',return_value={'name':'A','url':'https://a.test'}), patch('coffee_economics.directory_import.fetch_roaster',return_value=raw_offer().to_dict('records')):
            result=check_candidate(candidate,Path(directory))
            self.assertEqual(result['status'],'ok')
            self.assertEqual(result['roaster']['state'],'California')
        bad=raw_offer();bad['Weight source']='Shopify grams';bad['Variant']='Default Title'
        with TemporaryDirectory() as directory, patch('coffee_economics.directory_import.discover',return_value={'name':'A','url':'https://a.test'}), patch('coffee_economics.directory_import.fetch_roaster',return_value=bad.to_dict('records')):
            result=check_candidate(candidate,Path(directory))
            self.assertEqual(result['status'],'failed')

    def test_unexpected_store_schema_failure_is_saved_without_aborting_the_batch(self):
        candidate=deduplicate([lead()])[0]
        with TemporaryDirectory() as directory, patch('coffee_economics.directory_import.discover',side_effect=AttributeError('Unexpected source shape')):
            result=check_candidate(candidate,Path(directory))
            self.assertEqual(result['status'],'failed')
            self.assertEqual(result['error_type'],'AttributeError')
            self.assertEqual(json.loads((Path(directory)/'a.test.json').read_text())['error'],'Unexpected source shape')

    def test_integration_adds_catalog_and_discovery_without_replacing_older_roasters(self):
        with TemporaryDirectory() as directory:
            root=Path(directory);site=root/'site';checks=root/'checks'
            (root/'config').mkdir(exist_ok=True)
            site.mkdir();checks.mkdir();(root/'data').mkdir()
            (root/'config/roasters.json').write_text(json.dumps([{'name':'Existing','url':'https://existing.test','metadata_overrides':{}}]))
            (root/'config/roaster_candidates.json').write_text('[]')
            (site/'index.html').write_text('Coffee')
            (site/'config.json').write_text(json.dumps({'site_url':'https://example.test/coffee/'}))
            snapshot=checks/'a.test.csv';raw_offer().to_csv(snapshot,index=False)
            (checks/'a.test.json').write_text(json.dumps({'domain':'a.test','url':'https://a.test','status':'ok',
                'roaster':{'name':'A','url':'https://a.test'},'snapshot':str(snapshot),'checked_at':'2026-12-16T12:00:00Z'}))
            (checks/'b.test.json').write_text(json.dumps({'domain':'b.test','url':'https://b.test','status':'failed','error':'Adapter needed','checked_at':'2026-12-16T12:00:00Z'}))
            report={'complete':True,'states':{'CA':{}},'listings':[lead(),lead('B',host='b.test')],
                    'roasters':deduplicate([lead(),lead('B',host='b.test')])}
            summary=integrate(report,checks,root,site)
            self.assertEqual(summary['new_registered_roasters'],1)
            self.assertEqual([r['name'] for r in json.loads((root/'config/roasters.json').read_text())],['Existing','A'])
            from coffee_economics.catalogue_data import unpack_payload
            payload=unpack_payload(json.loads((site/'data.json').read_text()))
            self.assertIn('b.test',{row['roaster_url'].split('://')[-1] for row in payload['coverage']})
            self.assertEqual(payload['offers'][0]['date_fetched'],'2026-12-16T12:00:00Z')
            self.assertEqual(payload['offers'][0]['bag_quantity_g'],250)
            self.assertEqual(summary['unattempted'],0)


if __name__ == '__main__':
    unittest.main()

class DirectoryAliasTests(unittest.TestCase):
    def test_shared_global_shopify_product_ids_record_alias_without_duplicate_store(self):
        with TemporaryDirectory() as directory:
            root=Path(directory);site=root/'site';checks=root/'checks'
            (root/'config').mkdir();(root/'reports').mkdir();site.mkdir();checks.mkdir()
            registry=[{'name':'Existing A','url':'https://a.test','country':'US'}]
            (root/'config/roasters.json').write_text(json.dumps(registry))
            (root/'config/roaster_candidates.json').write_text('[]')
            (site/'data.json').write_text(json.dumps({'offers':[],'coverage':[],'statuses':[]}))
            raw=pd.concat([raw_offer().assign(**{'Product ID':'111111111111','Roaster':'Existing A'}),
                           raw_offer().assign(**{'Product ID':'222222222222','Roaster':'Existing A'})],ignore_index=True)
            snapshot=checks/'alias.csv';raw.to_csv(snapshot,index=False)
            result={'domain':'alias.test','url':'https://alias.test','status':'ok','checked_at':'2026-12-30',
                    'roaster':{'name':'Alias A','url':'https://alias.test','country':'US'},'snapshot':str(snapshot)}
            (checks/'alias.test.json').write_text(json.dumps(result))
            report={'complete':True,'states':[],'listings':[],'roasters':[{
                'name':'Alias A','url':'https://alias.test','directory_states':[],'directory_names':['Alias A'],
                'directory_country':'US','directory':'Loffee Labs','discovered_from':'https://directory.test','directory_checked_at':'today'}]}
            with patch('coffee_economics.directory_import.prior_inventory',return_value=raw):
                summary=integrate(report,checks,root,site)
            saved=json.loads((root/'config/roasters.json').read_text())
            self.assertEqual(len(saved),1)
            self.assertIn('https://alias.test',saved[0]['previous_urls'])
            self.assertEqual(summary['new_registered_roasters'],0)
