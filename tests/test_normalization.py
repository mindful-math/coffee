import unittest

import pandas as pd

from coffee_economics.normalization import places, process, varieties
from coffee_economics.publish import table_records
from coffee_economics.scrape import product_rows


class NormalizationTests(unittest.TestCase):
    def test_cultivar_aliases_percentages_and_mixtures(self):
        for value in ['pink bourbon', 'Pink bourbon', 'Pink Bourbon', '100% pink bourbon']:
            self.assertEqual(varieties(value), ['Pink Bourbon'])
        self.assertEqual(varieties('Pink Bourbon, Caturra'), ['Caturra', 'Pink Bourbon'])
        self.assertEqual(varieties('50% Pink Bourbon & 50% Caturra'), ['Caturra', 'Pink Bourbon'])
        self.assertEqual(varieties('74-110, 74110, 74-112, SL-28'), ['74110', '74112', 'SL28'])
        self.assertEqual(varieties('100% red bourbon'), ['Red Bourbon'])
        self.assertEqual(varieties('Gesha, Geisha'), ['Gesha'])
        self.assertEqual(varieties('Red & Yellow Caturra'), ['Red Caturra', 'Yellow Caturra'])

    def test_reported_enum_duplicates_collapse_without_losing_mixtures(self):
        for original, expected in [('Mejorado','Typica Mejorado'),('Typica Mejorado','Typica Mejorado'),
            ('Pacas ()','Pacas'),('Parainema ()','Parainema'),('Ruiru11','Ruiru 11'),('Ruiru-11','Ruiru 11'),
            ('SL34 (about 90%)','SL34'),('SL34 (About )','SL34'),('Tim-Tim','Tim Tim'),
            ('Tim Tim','Tim Tim'),('Anacafe14','Anacafé 14'),('Anacafe 14','Anacafé 14')]:
            with self.subTest(original=original):self.assertEqual(varieties(original),[expected])
        self.assertEqual(varieties('SL28. Batian'),['Batian','SL28'])
        self.assertEqual(varieties('SL28 & 34'),['SL28','SL34'])
        self.assertEqual(varieties('Field blend of SL-28, SL-34, Batian and Ruiru'),['Batian','Ruiru','SL28','SL34'])
        self.assertEqual(varieties('Pacas, Pacamara'),['Pacamara','Pacas'])
        self.assertEqual(varieties('Gesha (green tip)'),['Green Tip Gesha'])

    def test_bounded_html_fields_survive_export_and_farm_address_is_split(self):
        html='<p><strong>Variety:</strong> Pink Bourbon</p><p><strong>Process:</strong> aerobic + anaerobic/natural</p><p>Fazenda Guariroba is a past winner of the Cup of Excellence.</p>'
        metadata=__import__('coffee_economics.coffee_metadata', fromlist=['*']).extract_metadata(html)
        row={'Roaster':'A','Bean Name':'Pink Bourbon','Available':True,'URL':'https://a.test/coffee',
             'Currency':'USD','Price ($)':18,'Weight (g)':250,'Weight source':'variant label',
             'Description':'Variety: Pink Bourbon Process: aerobic + anaerobic/natural Fazenda Guariroba is a past winner of the Cup of Excellence.',
             **metadata,'Farm':'Fazenda Guariroba, Santo Antônio do Amparo, Minas Gerais, Brazil','Region':'Campos das Vertentes'}
        result=table_records(pd.DataFrame([row]),[])[0]
        self.assertEqual(result['process'],'Aerobic + Anaerobic/Natural')
        self.assertEqual(result['origin_farm'],'Fazenda Guariroba')
        self.assertEqual(result['origin_city'],'Santo Antônio do Amparo')
        self.assertEqual(result['origin_country'],'Brazil')
        self.assertEqual(result['origin_regions'],['Campos das Vertentes','Minas Gerais'])
        self.assertEqual(process('aerobic + anaerobic/natural Fazenda Guariroba is a past winner of the Cup of Excellence.'),'Aerobic + Anaerobic/Natural')

    def test_process_typos_case_and_rest_advice(self):
        for value in ['Natraul', 'natural', 'Natural', 'Natrual']:
            self.assertEqual(process(value), 'Natural')
        self.assertEqual(process('BEST RESTED 6-8 days'), '')
        self.assertEqual(process('Honey BEST RESTED 6-8 days'), 'Honey')
        self.assertEqual(process('Natural & Washed'), 'Natural & Washed')
        self.assertEqual(process('ANAEROBIC WASHED'), 'Anaerobic Washed')

    def test_locations_normalize_without_guessing_admin_levels(self):
        for value in ['columbia', 'colombia', 'COLOMBIA']:
            result = places({'Origin': value, 'City': 'PITALITO', 'Farm': 'FINCA EL DIVISO'})
            self.assertEqual(result['origin_countries'], ['Colombia'])
            self.assertEqual(result['origin_city'], 'Pitalito')
            self.assertEqual(result['origin_farm'], 'El Diviso')
        self.assertEqual(places({'Origin':'Huila, Colombia'})['origin_city'], '')
        self.assertEqual(places({'Country':'US', 'State':'New York'})['origin_country'], '')
        self.assertEqual(places({'Farm':'La India'})['origin_country'], '')
        self.assertEqual(places({'Origin':'Colombia & Brazil'})['origin_countries'], ['Brazil','Colombia'])
        self.assertEqual(places({'Description':'City: Pitalito Country: Colombia'})['origin_city'], 'Pitalito')

    def test_onyx_case_pack_regression(self):
        product = {'id':7787778965602, 'title':'Colombia Aponte Village Honey',
                   'handle':'colombia-aponte-village-honey-26', 'product_type':'Coffee',
                   'variants': [
                       {'id':1,'title':'10oz','price':'24.00','available':True},
                       {'id':2,'title':'5lbs','price':'144.00','available':True},
                       {'id':3,'title':'10oz Case Pack (6)','price':'136.80','available':True},
                       {'id':4,'title':'5lbs Case Pack (8)','price':'1094.40','available':True},
                   ]}
        rows = product_rows(product, {'name':'Onyx','url':'https://onyxcoffeelab.com'}, 'USD', '2026-12-13T12:00:00Z')
        self.assertEqual([r['Price ($)'] for r in rows], [24,144])
        # Previously captured snapshots also receive the variant guard at export.
        legacy = dict(rows[0], Variant='10oz Case Pack (6)', **{'Price ($)':136.8})
        records = table_records(pd.DataFrame(rows + [legacy]), [])
        self.assertEqual(len(records),2)
        self.assertAlmostEqual(records[0]['price_per_250g_usd'], 21.1644, places=4)
        self.assertAlmostEqual(records[1]['price_per_250g_usd'], 15.8733, places=4)
