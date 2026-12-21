import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import pandas as pd
from coffee_economics.coffee_metadata import extract_metadata
from coffee_economics.normalization import varieties,process,roaster_place
from coffee_economics.publish import table_records,publish
from coffee_economics.scrape import is_coffee
from test_publish import offer


class MetadataQualityTests(unittest.TestCase):
    def test_joined_variety_processing_heading_keeps_the_two_fields_separate(self):
        html = '''<main><details><summary><strong>Variety / Processing</strong></summary>
          <div><p>Various / Washed</p><button>Read more</button></div></details></main>'''
        metadata = extract_metadata(html)
        self.assertEqual(varieties(metadata['Variety']), [])
        self.assertEqual(process(metadata['Process']), 'Washed')
        named = extract_metadata(html.replace('Various / Washed', 'F6 / Anaerobic Natural'))
        self.assertEqual(varieties(named['Variety']), ['F6'])
        self.assertEqual(process(named['Process']), 'Anaerobic Natural')

    def test_retained_joined_heading_is_repaired_without_refetching_or_dropping_offer(self):
        source = offer("Owl's Howl", Variety='Processing Various / Washed Read more', Process='',
                       Description='Our flagship espresso blend.',
                       **{'Metadata evidence': '; Page: Variety: Processing Various / Washed Read more'})
        with TemporaryDirectory() as directory:
            root = Path(directory)
            payload = publish(pd.DataFrame([source]), [{'roaster':'A','status':'ok'}], pd.DataFrame(),
                              [{'name':'A','url':'https://a.test'}], root/'snapshot.csv', root/'reports', None)
        self.assertEqual(len(payload['offers']), 1)
        row = payload['offers'][0]
        self.assertEqual(row['varietals'], [])
        self.assertEqual(row['process'], 'Washed')
        self.assertEqual(row['bag_price'], source['Price ($)'])
        self.assertEqual(row['bag_quantity_g'], source['Weight (g)'])
        self.assertEqual(row['date_fetched'], source['Fetched At'])
        self.assertEqual(source['Variety'], 'Processing Various / Washed Read more')

    def test_elevation_crop_certification_and_placeholders_are_not_varieties(self):
        for value in ['000 Feet','1','2026 Crop','USDA','USDA Organic','Organic','Varies','Various','1700 - 1800 MASL','12oz','500 Meters','0.25/5']:
            with self.subTest(value=value):self.assertEqual(varieties(value),[])
        self.assertEqual(varieties('Bourbon Growing elevations: 5,000 feet/1,500 meters'),['Bourbon'])
        self.assertEqual(varieties('Caturra, Bourbon, Gesha, Catuaí Grade: 1 · 2026 crop'),['Bourbon','Catuai','Caturra','Gesha'])
        self.assertEqual(varieties('F6 Preparation – Natural'),['F6'])
        self.assertEqual(varieties('Organic, Bourbon, Pacas, Pacamara'),['Bourbon','Pacamara','Pacas'])
        self.assertEqual(varieties('Various CERTIFICATIONS // USDA Organic + Swiss Water Decaf'),[])

    def test_real_identifiers_and_unfamiliar_declared_cultivars_survive(self):
        self.assertEqual(varieties('USDA 762, S795, 74110, SL-28, F6, F8'),['74110','F6','F8','S795','SL28','USDA 762'])
        self.assertEqual(varieties('74/110, 74-112'),['74110','74112'])
        self.assertEqual(varieties('Adons, Dawaery, Kimono'),['Adons','Dawaery','Kimono'])
        self.assertEqual(varieties('F1 Hybrid by crossing Rumesudan & Villa Sarchi'),[])

    def test_shared_colors_punctuation_and_code_parentheses_do_not_create_fragments(self):
        self.assertEqual(varieties('Red and Yellow Catucai'),['Red Catucaí','Yellow Catucaí'])
        self.assertEqual(varieties('Catuai Red and Yellow'),['Red Catuai','Yellow Catuai'])
        self.assertEqual(varieties('Caturra.Garnica'),['Caturra','Garnica'])
        self.assertEqual(varieties('Bourbon, Mundo, Novo'),['Bourbon','Mundo Novo'])

    def test_flattened_notes_do_not_overwrite_a_bounded_declared_variety(self):
        source=offer(Variety='Heirloom',Description='Variety: Heirloom Lychee, Blackberry, Puer Tea, Red Grape',
                     **{'Metadata evidence':'Variety: Heirloom; Process: Anaerobic Natural'})
        row=table_records(pd.DataFrame([source]),[])[0]
        self.assertEqual(row['varietals'],['Heirloom'])
        self.assertEqual(row['bag_price'],18)
        self.assertEqual(row['date_fetched'],source['Fetched At'])

    def test_inline_spans_cannot_replace_the_whole_variety_field(self):
        value=extract_metadata('<p><b>Varietal:</b> caturra, g<span>árnica</span></p><p>Altitude: 1300m</p>')
        self.assertEqual(varieties(value['Variety']),['Caturra','Garnica'])
        source=offer(Variety='árnica',Description='Varietal: caturra, g árnica Altitude: 1300m',
                     **{'Metadata evidence':'Variety from technical label: árnica'})
        self.assertEqual(table_records(pd.DataFrame([source]),[])[0]['varietals'],['Caturra','Garnica'])

    def test_process_removes_other_fields_but_preserves_meaningful_method_details(self):
        for value in ['0.25/5','Organic','USDA Organic','Varies','Various','Medium Dark Roast','Chocolate and Hazelnut']:
            with self.subTest(value=value):self.assertEqual(process(value),'')
        self.assertEqual(process('Washed Roast: Light Certification: USDA Organic'),'Washed')
        self.assertEqual(process('Wet Process (Washed) Appearance: 17-18 Screen'),'Washed')
        self.assertEqual(process('/ Natural Process Certifications // USDA Organic We Recommend'),'Natural')
        self.assertEqual(process('120 Hour Anaerobic Natural'),'120 Hour Anaerobic Natural')
        self.assertEqual(process('Fully Washed - Grade 1'),'Washed')
        self.assertEqual(process('Grade – Natural Process, dried on raised beds 802'),'Natural')
        self.assertEqual(process('Natural Notes From Our Farm'),'Natural')
        self.assertEqual(process('Washed Elevation 1200-1750 MASL'),'Washed')
        self.assertEqual(process('Giling Basah'),'Wet Hulled')
        self.assertEqual(process('Swiss Water Process'),'Swiss Water Decaf')

    def test_noncoffee_product_types_do_not_enter_a_trusted_collection(self):
        for title,kind,description in [('Hugel Gentil','Wine','variety: Riesling'),('Black Bourbon','Spirits','bourbon'),
                                      ('Fitting','Parts & Service','Espresso coffee equipment'),('Silver Needles','Teas','variety: Camellia taliensis'),
                                      ('ECUADOR SUPERIOR SELECTO CACAO','','variety: EET-95'),('Black Gold','Coffees','Variety: Yunnan large leaf')]:
            with self.subTest(title=title):self.assertFalse(is_coffee({'title':title,'product_type':kind,'body_html':description},True))
        self.assertTrue(is_coffee({'title':'Wine Yeast Cacao Co-fermented Gesha','product_type':'Coffee','body_html':'Gesha coffee'},True))

    def test_roaster_country_rejects_postcodes_and_city_spellings_collapse(self):
        self.assertEqual(roaster_place('Ithaca','NY','14850'),('Ithaca','NY',''))
        self.assertEqual(roaster_place('salt lake city','UT','USA'),('Salt Lake City','Utah','US'))
        self.assertEqual(roaster_place('Saint Louis,','MO','US'),('St. Louis','Missouri','US'))
        self.assertEqual(roaster_place('McLean','VA','US'),('McLean','Virginia','US'))
        self.assertEqual(roaster_place('Kailua Kona','HI','US'),('Kailua-Kona','Hawaii','US'))

    def test_us_scope_removes_foreign_catalogues_and_discovery_on_future_exports(self):
        with TemporaryDirectory() as directory:
            root=Path(directory);site=root/'site';site.mkdir()
            (site/'index.html').write_text('Coffee');(site/'config.json').write_text(json.dumps({'site_url':'https://example.test/coffee/','roaster_countries':['US']}))
            registry=[{'name':'A','url':'https://a.test','country':'US'},{'name':'Canadian','url':'https://ca.test','country':'CA'}]
            raw=pd.DataFrame([offer(),offer(Roaster='Canadian',URL='https://ca.test/coffee')])
            payload=publish(raw,[{'roaster':name,'status':'ok'} for name in ['A','Canadian']],pd.DataFrame(),registry,
                            root/'snapshot.csv',root/'reports',site,discovery=[{'name':'UK lead','url':'https://gb.test','country':'GB'},
                            {'name':'US lead','url':'https://us.test','country':'US'}])
            self.assertEqual({r['roaster'] for r in payload['offers']},{'A'})
            self.assertEqual({r['roaster'] for r in payload['coverage']},{'A','US lead'})
            self.assertEqual({r['roaster'] for r in payload['statuses']},{'A'})


if __name__=='__main__':unittest.main()

class CatalogueAuditTests(unittest.TestCase):
    def test_audit_reports_each_corrupt_facet_with_a_source_example(self):
        from coffee_economics.audit_catalogue import audit_issues
        rows=[{'roaster':'A','coffee_url':'https://a.test/coffee','varietals':['000 Feet','USDA 762'],
               'process':'0.25/5','roaster_country':'14850','roaster_city':'ithaca','roaster_region':'NY'}]
        issues=audit_issues(rows,{'US'})
        self.assertEqual({r['field'] for r in issues},{'varietal','process','roaster_country'})
        self.assertTrue(all(r['example_coffee_url']=='https://a.test/coffee' for r in issues))
        self.assertFalse(any(r['value']=='USDA 762' for r in issues))

    def test_metadata_cleanup_keeps_the_existing_update_event_and_fetch_date(self):
        with TemporaryDirectory() as directory:
            root=Path(directory);site=root/'site';site.mkdir()
            (site/'index.html').write_text('Coffee');(site/'config.json').write_text(json.dumps({'site_url':'https://example.test/coffee/'}))
            registry=[{'name':'A','url':'https://a.test'}];raw=pd.DataFrame([offer()])
            first=publish(raw,[{'roaster':'A','status':'ok'}],pd.DataFrame(),registry,root/'first.csv',root/'reports',site)
            cleaned=publish(raw,[{'roaster':'A','status':'ok'}],raw,registry,root/'another-name.csv',root/'reports',site,metadata_only=True)
            self.assertEqual(cleaned['summary']['id'],first['summary']['id'])
            self.assertEqual(len(json.loads((site/'updates.json').read_text())),1)
            self.assertEqual(cleaned['offers'][0]['date_fetched'],first['offers'][0]['date_fetched'])

    def test_export_quality_gate_preserves_previous_site_if_an_extractor_regresses(self):
        from unittest.mock import patch
        with TemporaryDirectory() as directory:
            root=Path(directory);site=root/'site';site.mkdir()
            (site/'index.html').write_text('Coffee');(site/'config.json').write_text(json.dumps({'site_url':'https://example.test/coffee/'}))
            (site/'data.json').write_text('{"offers":[]}')
            bad={'roaster':'A','coffee':'Coffee','coffee_url':'https://a.test/coffee','varietals':['2026 Crop'],'process':'','roaster_country':'US'}
            with patch('coffee_economics.publish.table_records',return_value=[bad]),self.assertRaisesRegex(ValueError,'facet audit') as error:
                publish(pd.DataFrame([offer()]),[],pd.DataFrame(),[{'name':'A','url':'https://a.test'}],root/'snapshot.csv',root/'reports',site)
            self.assertIn('https://a.test/coffee', str(error.exception))
            self.assertEqual((site/'data.json').read_text(),'{"offers":[]}')
