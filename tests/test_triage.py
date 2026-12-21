import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pandas as pd

from coffee_economics.publish import table_records
from coffee_economics.roaster_locations import refresh
from coffee_economics.roaster_rules import active_override, extracted_metadata, review_issues
from coffee_economics.triage import apply_fix, annotate, main, scan


def fixture(**extra):
    return pd.DataFrame([{'Roaster':'A', 'Bean Name':'Topazio Coffee', 'URL':'https://a.test/products/coffee',
        'Available':True, 'Price ($)':20, 'Weight (g)':250, 'Weight source':'variant label', 'Variant':'250g',
        'Currency':'USD', 'Variety':'Gesha', 'Process':'Washed', 'Origin':'Brazil',
        'Description':'Variety: Gesha', 'Fetched At':'2026-12-14T12:00:00Z', **extra}])


def registry():
    return [{'name':'A', 'url':'https://a.test', 'city':'Reston', 'state':'Virginia', 'country':'US',
             'latitude':38.96, 'longitude':-77.35}]


class TriageTests(unittest.TestCase):
    def conflict(self, raw=None, roasters=None):
        return next(r for r in scan(fixture() if raw is None else raw, registry() if roasters is None else roasters)
                    if r['kind'] == 'varietal_conflict')

    def test_issues_deduplicate_bag_sizes_and_have_stable_ids_across_refreshes(self):
        raw = pd.concat([fixture(), fixture(**{'Variant':'500g','Weight (g)':500})],ignore_index=True)
        findings = [r for r in scan(raw,registry()) if r['kind']=='varietal_conflict']
        self.assertEqual(len(findings),1)
        self.assertEqual(findings[0]['id'],self.conflict(fixture(**{'Fetched At':'2027-01-01T12:00:00Z', 'Price ($)':25}))['id'])
        other = self.conflict(fixture(Variety='Caturra', Description='Variety: Caturra'))
        self.assertNotEqual(findings[0]['id'],other['id'])

    def test_manual_decision_can_prefer_declared_variety_over_title_and_survive_refresh(self):
        item = self.conflict()
        corrected = apply_fix(item,{'Variety':'Gesha'},'https://a.test/correction','Roaster confirmed Gesha; title is incorrect',registry())
        for raw in [fixture(), fixture(**{'Price ($)':22, 'Fetched At':'2027-01-01T12:00:00Z'})]:
            row = table_records(raw,corrected)[0]
            self.assertEqual(row['varietals'],['Gesha'])
            self.assertEqual(row['varietal_declared'],'Gesha')
            self.assertEqual(row['metadata_review'],'')
            self.assertIn('Roaster confirmed',row['varietal_source'])
            self.assertFalse(any(r['kind']=='varietal_conflict' for r in scan(raw,corrected)))
            self.assertFalse(any('conflicts' in r['issue'] for r in review_issues(raw,corrected[0])))
        self.assertNotIn('metadata_overrides',registry()[0])

    def test_changed_source_or_reused_product_url_reopens_review(self):
        corrected = apply_fix(self.conflict(),{'Variety':'Topazio'},'https://a.test/correction','Confirmed Topazio',registry())
        self.assertEqual(table_records(fixture(),corrected)[0]['varietal_declared'],'Gesha')
        for raw in [fixture(Variety='Caturra',Description='Variety: Caturra'), fixture(**{'Bean Name':'New lot Topazio Coffee'})]:
            findings = scan(raw,corrected)
            self.assertTrue(any(r['kind']=='correction_changed' for r in findings))
            self.assertTrue(any(r['kind']=='varietal_conflict' for r in findings))
            source = extracted_metadata(raw.fillna('').to_dict('records')[0])
            self.assertIsNone(active_override(source,corrected[0]))

    def test_missing_metadata_fix_reapplies_only_while_source_is_unchanged(self):
        raw = fixture(Process='',Variety='Topazio',Description='')
        item = next(r for r in scan(raw,registry()) if r['kind']=='missing_metadata')
        corrected = apply_fix(item,{'Process':'Honey'},'https://a.test/coffee','Published process label',registry())
        self.assertEqual(table_records(raw,corrected)[0]['process'],'Honey')
        changed = fixture(Process='Natural',Variety='Topazio',Description='')
        self.assertEqual(table_records(changed,corrected)[0]['process'],'Natural')
        self.assertTrue(any(r['kind']=='correction_changed' for r in scan(changed,corrected)))

    def test_location_corrections_override_old_location_rules_and_clear_stale_coordinates(self):
        roasters = registry()
        roasters[0].pop('city')
        item = next(r for r in scan(fixture(),roasters) if r['kind']=='roaster_location')
        corrected = apply_fix(item,{'city':'Vienna','latitude':'38.90','longitude':'-77.26'},
                              'https://a.test/contact','Published roastery location',roasters)
        with patch('coffee_economics.roaster_locations.make_session') as session:
            result = refresh(corrected[0])
            session.return_value.__enter__.return_value.get.assert_not_called()
        self.assertEqual(result['city'],'Vienna')
        self.assertEqual(result['latitude'],38.9)
        self.assertFalse(any(r['kind']=='roaster_location' for r in scan(fixture(),corrected)))
        city_only = apply_fix(item,{'city':'Vienna'},'https://a.test/contact','Published city',roasters)
        self.assertNotIn('latitude',city_only[0])
        self.assertNotIn('longitude',city_only[0])

    def test_notes_do_not_suppress_changed_observations_and_prices_cannot_be_overridden(self):
        item = self.conflict()
        notes = {item['id']:{'status':'ignored','note':'Waiting on roaster'}}
        self.assertEqual(annotate([item],notes)[0]['status'],'ignored')
        changed = self.conflict(fixture(Variety='Caturra',Description='Variety: Caturra'))
        self.assertEqual(annotate([changed],notes)[0]['status'],'open')
        with self.assertRaisesRegex(ValueError,'price and weight'):
            apply_fix(item,{'Price ($)':'1'},'https://a.test/correction','Not allowed',registry())
        for source,note in [('http://a.test','Evidence'),('https://secret@a.test','Evidence')]:
            with self.assertRaises(ValueError):
                apply_fix(item,{'Variety':'Topazio'},source,note,registry())

    def test_cli_scan_note_fix_and_later_scan_are_offline_and_persistent(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root/'config').mkdir(exist_ok=True)
            roasters = root/'config/roasters.json'; roasters.write_text(json.dumps(registry()))
            notes = root/'notes.json'
            options = ['--roasters',str(roasters),'--notes',str(notes),'--output-dir',str(root/'reports')]
            with patch('coffee_economics.triage.prior_inventory',return_value=fixture()), patch('requests.sessions.Session.request',side_effect=AssertionError('Network not allowed')):
                self.assertEqual(main(['scan',*options]),0)
                item = self.conflict()
                self.assertEqual(main(['note',item['id'],'--note','Checking source',*options]),0)
                self.assertEqual(main(['scan',*options]),0)
                self.assertEqual(json.loads((root/'reports/triage.json').read_text())['issues'][0]['status'],'noted')
                self.assertEqual(main(['fix',item['id'],'--set','Variety=Topazio','--source','https://a.test/source',*options]),0)
                self.assertEqual(main(['scan',*options]),0)
                self.assertEqual(json.loads((root/'reports/triage.json').read_text())['issues'],[])
                self.assertEqual(json.loads(notes.read_text())['issues'][item['id']]['status'],'corrected')


if __name__ == '__main__':
    unittest.main()
