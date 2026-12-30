import json
import unittest
from coffee_economics.loffee import action_id,page_payload,leads

class LoffeeTests(unittest.TestCase):
    def test_selects_read_only_roaster_action_without_crossing_adjacent_references(self):
        script='let k=(0,w.createServerReference)("aaaa",w.callServer,void 0,w.findSourceMapURL,"getFilterOptions"),N=(0,w.createServerReference)("bbbb",w.callServer,void 0,w.findSourceMapURL,"getRoasters")'
        self.assertEqual(action_id(script),'bbbb')
        with self.assertRaises(ValueError):action_id('unrecognized page')
    def test_reads_streamed_public_roaster_page_and_validates_us_leads(self):
        payload={'roasters':[{'roaster':'Example','country':'USA','link':'https://example.com/','locality':'Reston, Virginia'}],'total':1}
        self.assertEqual(page_payload('0:{"a":"$@1"}\n1:'+json.dumps(payload))['total'],1)
        result=leads(payload['roasters'],'2026-12-30')[0]
        self.assertEqual(result['directory_states'],['VA'])
        self.assertEqual(result['directory'],'Loffee Labs')
        with self.assertRaises(ValueError):leads([{**payload['roasters'][0],'country':'Canada'}],'today')
        with self.assertRaises(ValueError):page_payload('{}')
