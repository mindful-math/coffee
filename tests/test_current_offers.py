import unittest
from unittest.mock import Mock

from bs4 import BeautifulSoup
import pandas as pd
import requests

from coffee_economics.coffee_metadata import extract_metadata
from coffee_economics.coffee_metadata import declared_catalog_fields
from coffee_economics.scrape import current_collection_handles, enrich_pages, is_coffee, page_listing_status
from coffee_economics.publish import table_records
from coffee_economics.coverage_report import coverage_records


class CurrentOfferTests(unittest.TestCase):
    def test_archive_redirect_and_locked_pages_override_json_stock(self):
        for html,final,expected in [
            ('<main><h1>Archive</h1></main>','https://a.test/collections/coffee-archive','Archived'),
            ('<main><h1>Locked</h1></main>','https://a.test/products/coffee','Unavailable page'),
            ('<link rel="canonical" href="https://a.test/products/different"><main><h1>Other</h1></main>',
             'https://a.test/products/coffee','Redirected listing')]:
            rows=[{'URL':'https://a.test/products/coffee','Available':True}]
            session=Mock();session.get.return_value=Mock(text=html,url=final)
            enrich_pages(rows,session,0)
            self.assertFalse(rows[0]['Available'])
            self.assertEqual(rows[0]['Listing status'],expected)
        # Archive navigation is present on live product pages too.
        self.assertEqual(page_listing_status(BeautifulSoup('<nav><a>Archive</a></nav><main><h1>Current coffee</h1></main>','html.parser'), 'https://a.test/products/coffee'),'')
        soup=BeautifulSoup('<link rel="canonical" href="https://a.test/products/coffee-%f0%9f%92%a8"><main><h1>Coffee</h1></main>','html.parser')
        self.assertEqual(page_listing_status(soup,'https://a.test/products/coffee-💨','https://a.test/products/coffee-%F0%9F%92%A8'),'')

    def test_shop_cards_not_recommendations_or_stock_flags_define_current_collection(self):
        session=Mock();session.get.return_value=Mock(text='<main><div class="product-image"><a href="/products/current">Coffee</a></div><a href="/products/old">Archived recommendation</a></main>')
        config={'name':'A','url':'https://a.test/collections/coffee','current_product_selector':'.product-image > a'}
        self.assertEqual(current_collection_handles(config,session),{'current'})
        raw=pd.DataFrame([{'Roaster':'A','Bean Name':'Old','Available':True,'Price ($)':20,'Currency':'USD',
                           'Weight (g)':250,'URL':'https://a.test/products/old','Listing status':'Not in current collection'}])
        self.assertEqual(table_records(raw,[config]),[])
        session.get.return_value=Mock(text='<main>Could not load collection</main>')
        with self.assertRaisesRegex(ValueError,'refusing unverified catalog'):
            current_collection_handles(config,session)

    def test_retail_and_wholesale_shared_catalog_tags_keep_single_bags(self):
        self.assertTrue(is_coffee({'title':'Monarch','product_type':'Coffee','tags':['wholesale-coffee','type:blend']},True))
        self.assertFalse(is_coffee({'title':'Old Coffee','product_type':'Coffee','tags':['archived']},True))

    def test_definite_missing_product_is_not_treated_like_a_temporary_detail_failure(self):
        session=Mock()
        response=Mock(status_code=404)
        session.get.side_effect=requests.HTTPError('404 Client Error',response=response)
        rows=[{'URL':'https://a.test/products/gone','Available':True}]
        enrich_pages(rows,session,0)
        self.assertFalse(rows[0]['Available'])
        session.get.side_effect=requests.HTTPError('503 Server Error',response=Mock(status_code=503))
        rows=[{'URL':'https://a.test/products/current','Available':True}]
        enrich_pages(rows,session,0)
        self.assertTrue(rows[0]['Available'])

    def test_technical_metadata_value_first_definition_list_and_spans(self):
        result=extract_metadata('<p>Field Blend<br><label>VARIETY</label></p><p>Colombia<br><label>ORIGIN</label></p>'
                                '<p>Red Honey<br><label>PROCESS METHOD</label></p>')
        self.assertEqual((result['Variety'],result['Origin'],result['Process']),('Field Blend','Colombia','Red Honey'))
        result=extract_metadata('<dl><dt>Country</dt><dd>Kenya</dd><dt>City</dt><dd>Embu</dd></dl>'
                                '<div><span>Farm</span><span>El Diviso</span><span>Variety</span><span>Pink Bourbon</span></div>')
        self.assertEqual((result['Origin'],result['City'],result['Farm'],result['Variety']),('Kenya','Embu','El Diviso','Pink Bourbon'))
        result=extract_metadata(tags=['origin:Colombia','origin:Ethiopia'])
        self.assertEqual(result['Origin'],'Colombia, Ethiopia')

    def test_coverage_uses_fetch_dates_not_generation_dates(self):
        raw=pd.DataFrame([{'Roaster':'A','URL':'https://a.test/coffee','Fetched At':'2026-01-01T12:00:00Z','Page status':'Checked'}])
        offers=[{'roaster':'A','coffee_url':'https://a.test/coffee','origin_country':'Colombia'}]
        result=coverage_records(raw,offers,[{'name':'A','url':'https://a.test'},{'name':'B','url':'https://b.test'}])
        self.assertEqual(result[0]['catalog_fetched_at'],'2026-01-01T12:00:00+00:00')
        self.assertEqual(result[0]['pages_checked'],1)
        self.assertEqual(result[1]['catalog_fetched_at'],'')

    def test_product_origin_summary_and_pipe_delimited_fields(self):
        result=extract_metadata('<div class="product__head"><p class="product__origin">Santa Barbara, Honduras</p>'
                                '<h4 class="product__subtitle">pacamara variety</h4><p class="product__process">washed process</p></div>')
        self.assertEqual((result['Origin'],result['Variety'],result['Process']),('Santa Barbara, Honduras','pacamara','washed'))
        result=extract_metadata('<div><p>Origin</p><h4>Córdoba, Veracruz, México</h4></div>'
                                '<p>Variety | Bourbon, Typica Processing | Washed Body | Rich</p>')
        self.assertEqual((result['Origin'],result['Variety'],result['Process']),('Córdoba, Veracruz, México','Bourbon, Typica','Washed'))
        result=extract_metadata('<h3>Variety</h3><p>Breeders in El Salvador crossed Pacas with Maragogipe to develop Pacamara. The variety combines compact growth and large beans.</p>',title='Pacamara - Natural')
        self.assertEqual(result['Variety'],'Pacamara')
        result=extract_metadata(description='Country / Ethiopia Producer / Gigesa Location / Danbi Uddo, Guji Zone Process / Washed Variety / Ethiopian Landraces Altitude / 1800 masl')
        self.assertEqual((result['Origin'],result['Region'],result['Process'],result['Variety']),('Ethiopia','Danbi Uddo, Guji Zone','Washed','Ethiopian Landraces'))
        self.assertEqual(extract_metadata('<h4>Variety</h4><p>honey, papaya, mango sorbet, minty finish</p>')['Variety'],'')
        rows=[{'URL':'https://a.test/products/coffee','Available':True,'Bean Name':'Coffee','Tags':'','Roast date':'',
               'Origin':'Pitalito, Colombia','Variety':'74110 & 74112','Metadata evidence':'Origin: Pitalito, Colombia; Variety: 74110 & 74112'}]
        session=Mock();session.get.return_value=Mock(text='<main><h1>Coffee</h1><p>Origin: Colombia</p><p>Variety: Bourbon</p></main>')
        enrich_pages(rows,session,0)
        self.assertEqual((rows[0]['Origin'],rows[0]['Variety']),('Pitalito, Colombia','74110 & 74112'))
        fields=declared_catalog_fields('Origin: Pitalito, Colombia Variety: 74110 & 74112 Process: Experimental','Coffee')
        self.assertEqual(fields['Origin'],'Pitalito, Colombia')
        self.assertEqual(fields['Variety'],'74110 & 74112')
        self.assertNotIn('Origin',declared_catalog_fields('We visited farms in Colombia last summer.','Coffee'))
