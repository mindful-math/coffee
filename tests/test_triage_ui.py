import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pandas as pd
from streamlit.testing.v1 import AppTest

from coffee_economics.publish import table_records
from coffee_economics.triage import save_decision, scan
from test_triage import fixture, registry


class TriageUITests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        (self.root/'config').mkdir(exist_ok=True)
        (self.root/'data').mkdir()
        self.roasters = registry() + [{**registry()[0], 'name':'B', 'url':'https://b.test'}]
        (self.root/'config/roasters.json').write_text(json.dumps(self.roasters))
        self.raw = pd.concat([fixture(), fixture(Roaster='B',URL='https://b.test/products/coffee')],ignore_index=True)
        self.snapshot = self.root/'data/raw_data_20261214_120000.csv'
        self.raw.assign(**{'Variant ID':['one','two']}).to_csv(self.snapshot,index=False)
        self.snapshot.with_suffix('.status.json').write_text(json.dumps([{'roaster':name,'status':'ok'} for name in ['A','B']]))
        self.environment = patch.dict(os.environ, {'COFFEE_TRIAGE_ROOT':str(self.root)})
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.app = Path(__file__).resolve().parents[1]/'coffee_economics/ui/triage_app.py'

    def start(self):
        app = AppTest.from_file(str(self.app)).run(timeout=20)
        self.assertEqual(len(app.exception),0)
        return app

    def test_save_note_advances_and_survives_a_new_session(self):
        app = self.start()
        item = scan(self.raw,self.roasters)[0]
        app.text_area(key=f'{item["id"]}_note').set_value('Asked roaster to confirm').run()
        app.button(key=f'{item["id"]}_note_save').click().run(timeout=20)
        self.assertEqual(len(app.exception),0)
        notes = json.loads((self.root/'config/triage_notes.json').read_text())['issues']
        self.assertEqual(notes[item['id']]['status'],'noted')
        self.assertEqual(app.selectbox(key='issue_picker').value,scan(self.raw,self.roasters)[1]['id'])
        self.assertEqual(json.loads((self.root/'config/roasters.json').read_text()),self.roasters)
        reopened = self.start()
        self.assertNotEqual(reopened.selectbox(key='issue_picker').value,item['id'])

    def test_declared_variety_correction_saves_guarded_rule_and_clears_conflict(self):
        app = self.start()
        item = scan(self.raw,self.roasters)[0]
        app.button(key=f'{item["id"]}_declared').click().run()
        app.text_area(key=f'{item["id"]}_note').set_value('Reviewed source; retain declared Gesha').run()
        app.button(key=f'{item["id"]}_save').click().run(timeout=20)
        self.assertEqual(len(app.exception),0)
        corrected = json.loads((self.root/'config/roasters.json').read_text())
        rule = corrected[0]['metadata_overrides'][item['url']]
        self.assertEqual(rule['fields']['Variety'],'Gesha')
        self.assertEqual(rule['when']['Bean Name'],'Topazio Coffee')
        row = next(r for r in table_records(self.raw,corrected) if r['roaster']=='A')
        self.assertEqual(row['varietals'],['Gesha'])
        self.assertFalse(row['metadata_review'])
        self.assertEqual(len(scan(self.raw,corrected)),1)

    def test_correction_saves_without_note_and_records_the_edit(self):
        app = self.start()
        item = scan(self.raw,self.roasters)[0]
        app.button(key=f'{item["id"]}_title').click().run()
        app.button(key=f'{item["id"]}_save').click().run(timeout=20)
        self.assertEqual(len(app.exception),0)
        self.assertEqual(len(app.error),0)
        updated = json.loads((self.root/'config/roasters.json').read_text())
        rule = updated[0]['metadata_overrides'][item['url']]
        self.assertEqual(rule['fields'],{'Variety':'Topazio'})
        self.assertEqual(rule['note'],'')
        self.assertEqual(rule['when']['Variety'],'Gesha')
        decision = json.loads((self.root/'config/triage_notes.json').read_text())['issues'][item['id']]
        self.assertEqual(decision['changes'],{'Variety':'Topazio'})
        self.assertEqual(decision['note'],'')
        self.assertNotEqual(app.selectbox(key='issue_picker').value,item['id'])
        row = next(r for r in table_records(self.raw,updated) if r['roaster']=='A')
        self.assertEqual(row['varietal_source'],f'Reviewed correction: {item["url"]}')

    def test_mark_reviewed_does_not_require_a_note_or_change_catalog_data(self):
        app = self.start()
        item = scan(self.raw,self.roasters)[0]
        app.button(key=f'{item["id"]}_ignore').click().run(timeout=20)
        self.assertEqual(len(app.exception),0)
        self.assertEqual(len(app.error),0)
        decision = json.loads((self.root/'config/triage_notes.json').read_text())['issues'][item['id']]
        self.assertEqual(decision['status'],'ignored')
        self.assertEqual(decision['note'],'')
        self.assertEqual(json.loads((self.root/'config/roasters.json').read_text()),self.roasters)

    def test_stale_issue_is_rejected_after_another_refresh(self):
        item = scan(self.raw,self.roasters)[0]
        changed = self.raw.copy()
        changed.loc[changed['Roaster']=='A','Variety']='Caturra'
        changed.loc[changed['Roaster']=='A','Description']='Variety: Caturra'
        changed.assign(**{'Variant ID':['one','two']}).to_csv(self.snapshot,index=False)
        with self.assertRaisesRegex(ValueError,'no longer current'):
            save_decision('fix',item['id'],self.root/'config/roasters.json',self.root/'data',self.root/'config/triage_notes.json',
                          changes={'Variety':'Gesha'},source_url=item['url'],note='Old review')
        self.assertNotIn('metadata_overrides',json.loads((self.root/'config/roasters.json').read_text())[0])

    def test_location_editor_saves_coordinates_and_source_for_future_refreshes(self):
        roasters = json.loads((self.root/'config/roasters.json').read_text())
        for field in ['city','latitude','longitude']:
            roasters[0].pop(field)
        (self.root/'config/roasters.json').write_text(json.dumps(roasters))
        item = next(row for row in scan(self.raw,roasters) if row['kind']=='roaster_location')
        app = self.start()
        self.assertEqual(app.selectbox(key='issue_picker').value,item['id'])
        for field,value in [('city','Reston'),('latitude','38.96'),('longitude','-77.35')]:
            app.text_input(key=f'{item["id"]}_{field}').set_value(value).run()
        app.text_area(key=f'{item["id"]}_note').set_value('Published roastery location').run()
        app.button(key=f'{item["id"]}_save').click().run(timeout=20)
        self.assertEqual(len(app.exception),0)
        corrected = json.loads((self.root/'config/roasters.json').read_text())[0]
        self.assertEqual(corrected['city'],'Reston')
        self.assertEqual(corrected['latitude'],38.96)
        self.assertEqual(corrected['location_override']['location_source'],item['url'])


if __name__ == '__main__':
    unittest.main()
