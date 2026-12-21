import json
import unittest

from coffee_economics.catalogue_data import pack_payload, unpack_payload


class CatalogueDataTests(unittest.TestCase):
    def test_round_trip_preserves_types_unicode_order_missing_values_and_metadata(self):
        payload = {'schema_version':3, 'summary':{'title':'Unchanged'}, 'offers':[
            {'roaster':'Café', 'price':18.0, 'varietals':['SL28','Batian'], 'value':None},
            {'roaster':'Café', 'price':18.0, 'varietals':[], 'value':True},
            {'roaster':'Other', 'price':22.5, 'value':1, 'extra':'new field'},
        ]}
        packed = pack_payload(payload)
        self.assertNotIn('offers', packed)
        self.assertEqual(packed['offer_columns']['roaster']['values'], ['Café','Other'])
        self.assertEqual(unpack_payload(json.loads(json.dumps(packed))), payload)
        self.assertEqual(pack_payload(packed), packed)
        self.assertEqual(unpack_payload(payload), payload)

    def test_empty_catalogue_and_invalid_indices(self):
        self.assertEqual(unpack_payload(pack_payload({'schema_version':3,'offers':[]}))['offers'], [])
        packed = pack_payload({'schema_version':3,'offers':[{'coffee':'A'}]})
        for indices in [[1], [0,0], ['0'], [-2], [True]]:
            with self.subTest(indices=indices), self.assertRaises(ValueError):
                unpack_payload(dict(packed, offer_columns={'coffee':{'values':['A'],'indices':indices}}))
