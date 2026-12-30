"""Retail scope, declared net weights and conservative farm regression cases."""
import unittest
from unittest.mock import Mock
import pandas as pd
from coffee_economics.scrape import parse_weight, resolved_weight, variant_weight, is_coffee, enrich_pages, product_rows
from coffee_economics.publish import table_records
from coffee_economics.normalization import roaster_place, places
from coffee_economics.coffee_metadata import clean_field, extract_metadata
from coffee_economics.audit_catalogue import audit_issues


class CatalogueQualityTests(unittest.TestCase):
    def test_fractional_sizes_repair_retained_weights(self):
        for label, expected in [('1/2LB (8oz)',226.796185),('1/4 lb',113.3980925),('1 1/2 lb',680.388555),('1½ lb',680.388555)]:
            with self.subTest(label=label):
                self.assertAlmostEqual(parse_weight(label), expected, places=5)
        self.assertEqual(parse_weight('1/0 lb'),0)
        self.assertEqual(resolved_weight({'Variant':'1/2LB (8oz)','Weight (g)':907.185,'Weight source':'variant label'}), (226.796,'variant label'))

    def test_quote_only_and_green_products_are_not_roasted_retail_offers(self):
        for tags in [['quoteOnly'], ['offline-only'], ['All Green Coffee Beans']]:
            self.assertFalse(is_coffee({'title':'Brazil Coffee','tags':tags},True))
        self.assertTrue(is_coffee({'title':'Bali Blue Krishna','product_type':'Varietal','tags':['green'], 'body_html':'Roasted coffee beans'},True))
        for title in ['E2E Test','Oatly Barista Edition Oatmilk','Granulated Sugar','Monin Caramel Sauce (64oz Bottle)','Fat Free French Vanilla Cappuccino Mix 2 lb','Give A Year of Coffee','Give 6 Months of Coffee',"Roaster's Choice Coffee Club"]:
            self.assertFalse(is_coffee({'title':title},True))

    def test_bisbee_net_pound_and_public_purchase_variants(self):
        product={'title':'Bali Blue Krishna','product_type':'Coffee','handle':'bali',
                 'body_html':'<h4>One Real 16oz. Pound</h4><p>Get this in a 5 pound bag</p>',
                 'variants':[{'id':1,'title':'Whole Bean','price':21.99,'available':True},
                             {'id':2,'title':'Whole Bean (loc)','price':12.99,'available':True}]}
        self.assertAlmostEqual(variant_weight(product,product['variants'][0])[0],453.592,places=3)
        store={'name':'Bisbee','url':'https://a.test','public_variant_selector':'form[action="/cart/add"] option[value]'}
        rows=product_rows(product,store,'USD','2026-12-30T00:00:00Z')
        response=Mock(text='<main><h1>Bali Blue Krishna</h1><form action="/cart/add"><select><option value="1">Whole Bean</option></select></form></main>',url='https://a.test/products/bali')
        session=Mock();session.get.return_value=response
        enrich_pages(rows,session,0,store)
        self.assertTrue(rows[0]['Available']);self.assertFalse(rows[1]['Available'])
        public=table_records(pd.DataFrame(rows),[store])
        self.assertEqual(len(public),1)
        self.assertEqual(public[0]['bag_price'],21.99)
        self.assertAlmostEqual(public[0]['price_per_250g'],12.1197,places=3)
        self.assertEqual(table_records(pd.DataFrame(product_rows(product,store,'USD','today')),[store]),[])
        session.get.return_value=Mock(text='<main><h1>Bali Blue Krishna</h1></main>')
        with self.assertRaisesRegex(ValueError,'Public purchase'):
            enrich_pages(rows,session,0,store)

    def test_live_sample_table_cells_and_estate_prose(self):
        html='<table><tr><td>Farm</td><td>El Vergel</td></tr><tr><td>Variety</td><td>Caturra</td></tr></table>'
        self.assertEqual(extract_metadata(html)['Farm'],'El Vergel')
        self.assertEqual(places({'Description':'Info Origin Colombia Producer Elias & Shady Bayter Farm El Vergel Variety Caturra Altitude 1500 MT'})['origin_farm'],'El Vergel')
        story="Grown at Peter Mbature’s Kamavindi Estate. He received seeds from Finca Nuguo in Panama."
        self.assertEqual(places({'Bean Name':'Kenya Kamavindi Gesha','Description':story})['origin_farm'],'Kamavindi Estate')
        self.assertEqual(places({'Bean Name':'Unrelated Coffee','Description':story})['origin_farm'],'')
        self.assertEqual(places({'Bean Name':'Kenya Kamavindi Gesha','Description':story},cleared_fields=['Farm'])['origin_farm'],'')
        self.assertFalse(is_coffee({'title':'Breville Espresso Cleaning Tablets, 8ct'},True))

    def test_state_postcode_is_separated(self):
        self.assertEqual(roaster_place('Grand Junction','CO 81501','US'),('Grand Junction','Colorado','US'))

    def test_farm_recovery_requires_a_named_farm(self):
        result=places({'Origin':'Hacienda La Esmeralda, Chiriquí, Panama'})
        self.assertEqual(result['origin_farm'],'Hacienda La Esmeralda')
        self.assertEqual(result['origin_region'],'Chiriquí')
        self.assertEqual(result['origin_country'],'Panama')
        self.assertEqual(places({'Bean Name':'Colombia Gesha - Finca El Paraiso'})['origin_farm'],'El Paraiso')
        self.assertEqual(places({'Bean Name':'Finca El Diviso— Ombligon Natural'})['origin_farm'],'El Diviso')
        self.assertEqual(places({'Bean Name':'Finca el Paraiso Lychee Peach Dual Fermentation Thermal Shock'})['origin_farm'],'El Paraiso')
        self.assertEqual(places({'Bean Name':'Panama Finca Deborah Aether Argon Macerated Washed Gesha',
                                 'Description':'Finca Deborah sits above 1,900 meters.'})['origin_farm'],'Deborah')
        self.assertEqual(places({'Bean Name':'Panama Hacienda Esmeralda Leon Gesha',
                                 'Description':'Few producers have shaped coffee quite like Hacienda La Esmeralda. Since 2004.'})['origin_farm'],'Hacienda La Esmeralda')
        self.assertEqual(places({'Bean Name':'Fazenda Blend'})['origin_farm'],'')
        self.assertEqual(places({'Bean Name':'Tres Montes', 'Producer':'Jhon – Finca Las Brisas Diego Horta – Finca El Rincón'})['origin_farm'],'')
        self.assertEqual(places({'Producer':'Maria Lopez','Origin':'Palencia, Guatemala'})['origin_farm'],'')
        self.assertEqual(places({'Bean Name':'Coffee - Finca El Paraiso'},cleared_fields=['Farm'])['origin_farm'],'')
        for value in ['Natural','To Cup Kona Coffee','Direct Trade - Washed','1 Lb (16 Oz) From 7900 0 / Per','Warmikuna Women’s Coop Cup: Brown Sugar','Sourcing Fazenda Paraíso Morcego Process Natural Variety Yellow Catuai','Producer: Kamwangi','Musa Abalulesa’s Coffee Heritage The Story Of Musa Abalulesa Coffee Business',
                      'Red Honey From $27.95','Fresh Chicken, Local Produce, And Uncooked Food Supplies To Shelters']:
            self.assertEqual(clean_field('Farm',value),'')
            self.assertTrue(any(x['field']=='origin_farm' for x in audit_issues([{'origin_farm':value}])))
        result=places({'Farm':'Fazenda Guariroba, Santo Antônio do Amparo, Minas Gerais, Brazil'})
        self.assertEqual(result['origin_farm'],'Fazenda Guariroba')
        self.assertEqual(result['origin_city'],'Santo Antônio do Amparo')
        self.assertEqual(result['origin_region'],'Minas Gerais')

if __name__=='__main__':unittest.main()
