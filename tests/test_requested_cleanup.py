import unicodedata
import unittest
import pandas as pd
from coffee_economics.countries import COUNTRIES,country_names
from coffee_economics.normalization import varieties,places
from coffee_economics.scrape import parse_weight,product_rows,resolved_weight,is_coffee
from coffee_economics.publish import table_records

class RequestedCleanupTests(unittest.TestCase):
    def test_roast_batch_weight_is_not_retail_quantity(self):
        label='Experimental 3kg Profile - 100g (3.5oz) / Extra Light'
        self.assertEqual(parse_weight(label),100)
        self.assertEqual(resolved_weight({'Variant':label,'Weight (g)':3000,'Weight source':'variant label'}),(100,'variant label'))
        self.assertEqual(parse_weight('3kg roast batch'),0)
        self.assertEqual(parse_weight('3kg'),3000)
        p={'title':'Roast Experiment Gesha','variants':[{'title':label,'price':'11.25','available':True}]}
        rows=product_rows(p,{'name':'A','url':'https://a.test','coffee_collection':True},'USD','now')
        self.assertEqual(table_records(pd.DataFrame(rows),[])[0]['price_per_250g'],28.125)

    def test_cases_are_rejected_in_live_and_retained_catalogues(self):
        p={'title':'Cold Brew Blend','product_type':'Coffee','variants':[
            {'title':'12 oz - Ground','price':'19','available':True},
            {'title':'Case (6/12oz bags) - Ground','price':'101.95','available':True},
            {'title':'Case (6, 12oz bags) - Whole Bean','price':'107.95','available':True}]}
        rows=product_rows(p,{'name':'A','url':'https://a.test'},'USD','now')
        self.assertEqual(len(rows),1)
        legacy={**rows[0],'Variant':'Case (6/12oz bags) - Ground','Weight (g)':14.175,'Price ($)':101.95}
        self.assertEqual(len(table_records(pd.DataFrame(rows+[legacy]),[])),1)
        self.assertAlmostEqual(table_records(pd.DataFrame(rows),[])[0]['price_per_250g'],13.962621,places=3)

    def test_reported_cultivar_spellings_and_accents(self):
        aliases={'San Bernando':'San Bernardo','Sarchimo':'Sarchimor','Sudán Rumé':'Sudan Rume','Wolicho':'Wolisho',
                 'Cauwery':'Cauvery','Ccaturra':'Caturra','Catimore':'Catimor','Catomos':'Catimor','Catimos':'Catimor',
                 'Castilo':'Castillo','Yellow Icat':'Yellow Icatu','Yellow Catuaí':'Yellow Catuai',
                 'Red Catuaí Process':'Red Catuai','Variadad Columbia':'Colombia','Variety Columbia':'Colombia',
                 'Cenicafé (1)':'Cenicafé 1','USDA-762':'USDA 762','Anacafe14':'Anacafé 14'}
        for source,expected in aliases.items():
            for text in [source,source.upper(),unicodedata.normalize('NFD',source)]:
                with self.subTest(text=text):self.assertEqual(varieties(text),[expected])
        for source in ['Selective Local Varieties','Seasonal Varieties','Bold']:
            self.assertEqual(varieties(source),[])
        self.assertEqual(varieties('Catimor, Catimor 129'),['Catimor','Catimor 129'])
        self.assertEqual(varieties('Selection 9, SL9'),['Selection 9','SL9'])
        self.assertEqual(varieties('Anacafe, Anacafe 14'),['Anacafé','Anacafé 14'])
        self.assertEqual(varieties('Cenicafe, Cenicafe (1)'),['Cenicafé','Cenicafé 1'])
        self.assertEqual(varieties('Red Catuaí, Yellow Catuaí'),['Red Catuai','Yellow Catuai'])

    def test_reviewed_retail_net_weight_declarations_and_wholesale_tags(self):
        from coffee_economics.scrape import variant_weight
        self.assertEqual(variant_weight({'body_html':'<p>250g Whole Bean Coffee</p>'},{})[0],250)
        self.assertEqual(variant_weight({'body_html':'<p>250g of whole bean coffee</p>'},{})[0],250)
        self.assertAlmostEqual(variant_weight({'tags':['12oz','Coffee'],'variants':[{'title':'Whole Bean'},{'title':'Aeropress'}]}, {'title':'Whole Bean'})[0],340.194,places=3)
        self.assertEqual(variant_weight({'tags':['12oz','5lbs']},{})[1],'unknown')
        self.assertTrue(is_coffee({'title':'Colombia','product_type':'Coffee','tags':['Retail Wholebean Coffee','wholesale']},True))
        self.assertFalse(is_coffee({'title':'Wholesale Coffee','product_type':'Coffee','tags':['wholesale']},True))

    def test_new_mixed_names_and_period_separated_varieties(self):
        for original,expected in [('paraneima micro lot','Parainema'),('parainma','Parainema'),('Ombligoon','Ombligón'),
            ('Mundo Nuovo','Mundo Novo'),('Mundo Nomo','Mundo Novo'),('Mundo Nuova','Mundo Novo'),
            ('Mundo Noma','Mundo Novo'),('Mundo Nove','Mundo Novo'),('mixed - bourbon','Bourbon'),('mixed bourbon','Bourbon')]:
            self.assertEqual(varieties(original),[expected])
        self.assertEqual(varieties('Herlloom, 74112. 74148'),['74112','74148','Heirloom'])
        self.assertEqual(varieties('Heirloom - Eithiopian Landrace'),['Ethiopian Landrace'])
        self.assertEqual(varieties('mixed bourbon and typica'),['Bourbon','Typica'])

    def test_equipment_and_call_to_order_catalog_entries_are_not_coffee(self):
        for title,tags in [('OPERA',['call-to-order']),('BUNN SINGLE AXIOM 15,1G/3.8L 1LWR',['Equipment & Accessories: Satellite Coffee Brewers']),('Luxus Thermal Servers',['Serving','Accessories'])]:
            self.assertFalse(is_coffee({'title':title,'tags':tags},True))
        self.assertTrue(is_coffee({'title':'Gesha','product_type':'Coffee','tags':['Espresso']},True))

    def test_full_iso_country_vocabulary_without_long_name_collisions(self):
        self.assertEqual(len(COUNTRIES),249)
        for country in COUNTRIES:
            with self.subTest(country=country):self.assertEqual(country_names(country),[country])
        self.assertEqual(places({'Origin':'Australia, Nepal, Ecuador'})['origin_countries'],['Australia','Ecuador','Nepal'])
        self.assertEqual(places({'Origin':'Ivory Coast'})['origin_country'],'Côte d’Ivoire')
        self.assertEqual(places({'Origin':'Papua New Guinea'})['origin_country'],'Papua New Guinea')
        self.assertEqual(places({'Origin':'DR Congo'})['origin_country'],'Democratic Republic of the Congo')
        self.assertEqual(places({'Origin':'CO'})['origin_country'],'Colombia')
        self.assertEqual(places({'Farm':'La India'})['origin_country'],'')
        self.assertEqual(places({'Origin':'United States','Region':'Georgia'})['origin_countries'],['United States'])

if __name__=='__main__':unittest.main()
