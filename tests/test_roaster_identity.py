import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest

import pandas as pd

from coffee_economics.publish import publish, table_records
from coffee_economics.roaster_identity import name_aliases, registered_hosts
from coffee_economics.weekly import prior_inventory
from test_publish import offer


class RoasterIdentityTests(unittest.TestCase):
    def registry(self):
        return [{'name':'New Name','url':'https://a.test','previous_names':['Old Name'],
                 'metadata_overrides':{'https://a.test/products/coffee':{
                     'fields':{'Variety':'Bourbon'},'source_url':'https://a.test/products/coffee'}}}]

    def test_alias_keeps_source_date_price_and_reviewed_correction(self):
        raw=pd.DataFrame([offer(Roaster='Old Name')])
        result=table_records(raw,self.registry())[0]
        self.assertEqual(result['roaster'],'New Name')
        self.assertEqual(result['varietal'],'Bourbon')
        self.assertEqual(result['bag_price'],18)
        self.assertEqual(result['date_fetched'],'2026-12-13T12:00:00Z')
        self.assertEqual(raw.iloc[0]['Roaster'],'Old Name')

    def test_alias_cannot_steal_an_existing_roaster_or_another_alias(self):
        with self.assertRaisesRegex(ValueError,'Ambiguous'):
            name_aliases(self.registry()+[{'name':'Old Name'}])
        with self.assertRaisesRegex(ValueError,'Ambiguous'):
            name_aliases(self.registry()+[{'name':'Other','previous_names':['Old Name']}])

    def test_latest_whole_catalog_replaces_old_named_catalog_without_rewriting_sources(self):
        with TemporaryDirectory() as directory:
            root=Path(directory)
            for stamp,name,coffee in [('20260101','Old Name','Removed coffee'),('20260102','New Name','Current coffee')]:
                path=root/f'raw_data_{stamp}.csv'
                pd.DataFrame([offer(coffee,Roaster=name,**{'Variant ID':coffee})]).to_csv(path,index=False)
                path.with_suffix('.status.json').write_text(json.dumps([{'roaster':name,'status':'ok'}]))
            before=(root/'raw_data_20260101.csv').read_bytes()
            result=prior_inventory(root,roasters=self.registry())
            self.assertEqual(result['Bean Name'].tolist(),['Current coffee'])
            self.assertEqual(result['Roaster'].tolist(),['New Name'])
            self.assertEqual((root/'raw_data_20260101.csv').read_bytes(),before)

    def test_previous_website_uses_existing_configuration_and_does_not_register_twice(self):
        from coffee_economics.test_roaster import probe
        registry=self.registry()
        registry[0]['previous_urls']=['https://legacy.test']
        self.assertIs(registered_hosts(registry)['legacy.test'],registry[0])
        with patch('coffee_economics.test_roaster.fetch_roaster',return_value=[offer(Roaster='New Name')]), patch('coffee_economics.test_roaster.discover') as discover:
            roaster,raw,is_new=probe('https://legacy.test',registry,details=False)
        self.assertFalse(is_new)
        self.assertEqual(roaster['url'],'https://a.test')
        discover.assert_not_called()

    def test_directory_merge_retains_original_source_but_links_canonical_shop(self):
        from coffee_economics.directory_import import merge_candidates,check_directory
        from coffee_economics.coffeebeaned import deduplicate
        from test_directory import lead
        registry=self.registry()
        registry[0]['previous_urls']=['https://legacy.test']
        source=deduplicate([lead(host='legacy.test')])[0]
        merged=merge_candidates([],{'legacy.test':source},{},registry)
        self.assertEqual(merged[0]['name'],'New Name')
        self.assertEqual(merged[0]['url'],'https://a.test')
        self.assertEqual(merged[0]['coffeebeaned']['url'],'https://legacy.test')
        with TemporaryDirectory() as directory:
            root=Path(directory);report=root/'directory.json'
            report.write_text(json.dumps({'complete':True,'roasters':[source]}))
            with patch('coffee_economics.directory_import.check_candidate') as check:
                _,outcomes=check_directory(report,registry,root/'checks')
            check.assert_not_called()
            self.assertEqual(outcomes['legacy.test']['status'],'existing')

    def test_publish_renames_history_and_saved_views_without_announcing_old_coffee_as_new(self):
        with TemporaryDirectory() as directory:
            root=Path(directory);site=root/'site';output=root/'reports';site.mkdir();output.mkdir()
            (site/'index.html').write_text('Coffee')
            (site/'config.json').write_text(json.dumps({'site_url':'https://example.test/coffee/'}))
            previous=pd.DataFrame([offer(Roaster='Old Name')])
            history=table_records(previous,[{'name':'Old Name','url':'https://a.test'}])
            pd.DataFrame(history).to_csv(output/'table_history.csv',index=False)
            payload=publish(pd.DataFrame(columns=previous.columns),[{'roaster':'Old Name','status':'failed'}],
                            previous,self.registry(),root/'raw_data_20260103.csv',output,site,discovery=[])
            self.assertEqual(payload['offers'][0]['roaster'],'New Name')
            self.assertEqual(payload['statuses'][0]['roaster'],'New Name')
            self.assertEqual(payload['summary']['new_coffees'],[])
            self.assertEqual(payload['facet_aliases']['roaster']['Old Name'],['New Name'])
            saved=pd.read_csv(output/'table_history.csv',keep_default_na=False)
            self.assertEqual(set(saved['roaster']),{'New Name'})


if __name__=='__main__':
    unittest.main()
