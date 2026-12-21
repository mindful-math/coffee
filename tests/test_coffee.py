import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import pandas as pd
import requests

from coffee_economics.scrape import COLUMNS, collect, enrich_pages, fetch_roaster, is_coffee, parse_weight, product_rows, variant_weight
from coffee_economics.coffee_metadata import extract_metadata, process_group, variety_key
from coffee_economics.weekly import (add_changes, matches, prior_inventory, rank_coffees, read_preferences,
                    roaster_summary, write_reports)


def offer(roaster="A", name="Pink Bourbon", price=20, weight=250, **extra):
    row = {"Roaster": roaster, "Bean Name": name, "Price ($)": price, "Weight (g)": weight,
           "Available": True, "Currency": "USD", "Variant ID": f"{roaster}-{name}-{weight}",
           "URL": f"https://{roaster}.test/products/{name.replace(' ', '-')}",
           "Description": "", "Variant": f"{weight}g", "Variety": "Pink Bourbon",
           "Coffee type": "Single origin / lot", "Fetched At": datetime.now(timezone.utc).isoformat()}
    row.update(extra)
    return row


class PreferencesTests(unittest.TestCase):
    def test_case_accents_boundaries_and_hyphens(self):
        self.assertTrue(matches("Juicy PINK-BOURBON • SL-9", "pink bourbon"))
        self.assertTrue(matches("SL9", "sl-9"))
        self.assertFalse(matches("SL98 JavaScript", "sl9"))
        self.assertFalse(matches("JavaScript", "java"))
        self.assertTrue(matches("Gésha", "gesha | geisha"))

    def test_comments_and_empty_preferences(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "prefs.txt"
            path.write_text("# hi\n\njava # variety\njuicy\n")
            self.assertEqual(read_preferences(path), ["java", "juicy"])


class ScrapeTests(unittest.TestCase):
    def test_labeled_weight_beats_shipping_weight(self):
        self.assertEqual(variant_weight({"title": "Coffee"}, {"title": "250g / Whole Bean", "grams": 340}), (250, "variant label"))
        self.assertAlmostEqual(parse_weight("2 lb (0.9kg)"), 907.18474)
        self.assertAlmostEqual(parse_weight("8oz"), 226.796185)
        self.assertEqual(parse_weight("1.5 kilograms"), 1500)
        self.assertEqual(parse_weight("250gms"), 250)
        self.assertEqual(parse_weight("SL9"), 0)

    def test_unknown_weight_is_not_invented(self):
        self.assertEqual(variant_weight({"title": "Coffee"}, {"grams": 0}), (0, "unknown"))
        self.assertEqual(variant_weight({}, {"grams": 300}), (300, "Shopify grams"))

    def test_filters_dont_reject_flavor_notes(self):
        self.assertTrue(is_coffee({"title": "Sweet Escape", "product_type": "Coffee", "body_html": "Chocolate and tea notes"}))
        self.assertFalse(is_coffee({"title": "Coffee Mug", "body_html": "For coffee"}))
        self.assertFalse(is_coffee({"title": "Espresso Trio", "product_type": "Gift Set"}))
        self.assertFalse(is_coffee({"title": "Coffee Subscription", "product_type": "Coffee"}, True))
        self.assertFalse(is_coffee({"title": "Holiday Party", "body_html": "Coffee tasting"}, True))
        self.assertFalse(is_coffee({"title": "Creamery", "product_type": "Coffee", "tags": ["Wholesale"]}))
        self.assertFalse(is_coffee({"title": "Village Blend", "product_type": "Coffee", "tags": ["wholesale-only"]}))
        self.assertFalse(is_coffee({"title": "Drift & Bloom", "product_type": "Ceramics", "body_html": "Espresso cups"}))

    def test_blank_names_and_sweatshirts_are_not_coffee_even_in_trusted_collections(self):
        for title in ['', '   ', 'Coffee Plant Roaster Zip-Up Sweatshirt', 'Coffee Hoodies']:
            self.assertFalse(is_coffee({'title':title,'product_type':'Coffee','body_html':'Whole bean coffee'},True))
        self.assertTrue(is_coffee({'title':'Sweater Weather Blend','product_type':'Coffee'},True))

    def test_variants_keep_sizes_availability_and_full_description(self):
        product = {"id": 1, "title": "Test coffee", "handle": "test", "body_html": "<p>" + "a " * 200 + "java</p>",
                   "variants": [{"id": 2, "title": "250g / Whole Bean", "grams": 340, "price": "20", "available": True},
                                {"id": 3, "title": "250g / Ground", "grams": 340, "price": "20", "available": True},
                                {"id": 4, "title": "1kg / Whole Bean", "price": "60", "available": False}]}
        rows = product_rows(product, {"name": "A", "url": "https://a.test"}, "USD", "today")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["Weight (g)"], 250)
        self.assertTrue(rows[0]["Description"].endswith("java"))
        self.assertFalse(rows[1]["Available"])

    def test_pagination_and_failure_dont_publish_partial_catalog(self):
        products = [{"id": i, "title": "Coffee", "variants": []} for i in range(250)]
        session = Mock()
        session.get.side_effect = [Mock(json=lambda: {"currency": "USD"}), Mock(json=lambda: {"products": products}),
                                   Mock(raise_for_status=Mock(side_effect=requests.HTTPError("503")))]
        with self.assertRaises(requests.HTTPError):
            fetch_roaster({"name": "A", "url": "https://a.test/collections/coffee"}, session, delay=0)
        self.assertIn("/collections/coffee/products.json", session.get.call_args_list[1].args[0])

    def test_collect_continues_after_one_source_fails(self):
        def fetch(roaster, *args, **kwargs):
            if roaster["name"] == "A":
                raise requests.HTTPError("404")
            return [offer("B")]
        with patch("coffee_economics.scrape.fetch_roaster", side_effect=fetch):
            raw, statuses = collect([{"name": "A"}, {"name": "B"}], delay=0)
        self.assertEqual(raw["Roaster"].tolist(), ["B"])
        self.assertEqual([s["status"] for s in statuses], ["failed", "ok"])

    def test_short_final_catalog_page_does_not_require_an_empty_page(self):
        session = Mock()
        product = {"id": 1, "title": "Pink Bourbon", "product_type": "Coffee", "handle": "pink",
                   "variants": [{"id": 2, "title": "250g", "price": 25, "available": True}]}
        session.get.side_effect = [Mock(json=lambda: {"currency": "USD"}),
                                   Mock(json=lambda: {"products": [product]})]
        rows = fetch_roaster({"name": "A", "url": "https://a.test"}, session, delay=0, details=False)
        self.assertEqual(len(rows), 1)
        self.assertEqual(session.get.call_count, 2)


class ValueTests(unittest.TestCase):
    def test_blends_field_blends_and_unknown_types_never_cross_benchmarks(self):
        rows = [offer("A", price=30, Process="Washed"),
                offer("B", price=30, Process="Washed"), offer("C", price=30, Process="Washed"),
                offer("D", price=30, Process="Washed")]
        rows += [offer(f"Cheap{i}", price=1, **{"Coffee type": kind, "Process": "Washed"})
                 for i, kind in enumerate(["Blend", "Field blend", "Unknown"])]
        feed = rank_coffees(pd.DataFrame(rows), [])
        a = feed[feed["Roaster"] == "A"].iloc[0]
        self.assertEqual(a["Peer median /250g"], 30)
        self.assertEqual(a["Peer coffees"], 3)
        self.assertTrue(a["Comparison"].startswith("Variety + process:"))
        summary = roaster_summary(feed)
        self.assertIn("Coffee type", summary)
        self.assertIn("Process group", summary)

    def test_prefer_variety_and_process_and_disclose_broad_fallback(self):
        rows = [offer(name, price=30, Process="Washed") for name in "ABCD"]
        rows += [offer(f"Other{i}", price=2, Variety="Caturra", Process="Natural") for i in range(5)]
        feed = rank_coffees(pd.DataFrame(rows), [])
        a = feed[feed["Roaster"] == "A"].iloc[0]
        self.assertEqual(a["Peer median /250g"], 30)
        self.assertEqual(a["Peer coffees"], 3)
        fallback = rank_coffees(pd.DataFrame([offer(n, Variety=n) for n in "ABCD"]), [])
        self.assertIn("variety/process uncontrolled", fallback.iloc[0]["Comparison"])

    def test_old_missing_and_future_checks_cannot_receive_or_distort_value(self):
        now = datetime.now(timezone.utc)
        rows = [offer(n, price=30) for n in "ABCD"]
        rows += [offer("Old", price=1, **{"Fetched At": (now - timedelta(days=8)).isoformat()}),
                 offer("Unknown", price=1, **{"Fetched At": ""}),
                 offer("Future", price=1, **{"Fetched At": (now + timedelta(days=1)).isoformat()})]
        feed = rank_coffees(pd.DataFrame(rows), []).set_index("Roaster")
        self.assertEqual(feed.loc["A", "Peer median /250g"], 30)
        self.assertEqual(feed.loc["A", "Peer coffees"], 3)
        self.assertTrue(feed.loc[["Old", "Unknown", "Future"], "Vs peers (%)"].isna().all())
        self.assertEqual(feed.loc["Old", "Freshness"], "STALE catalog")
        self.assertEqual(rank_coffees(pd.DataFrame(rows), [], max_age_days=10).set_index("Roaster").loc["Old", "Freshness"], "Recent catalog check")

    def test_standard_offers_include_small_only_releases_without_bulk_duplicates(self):
        rows = [offer("A", "Retail", weight=250), offer("A", "Retail", weight=1000),
                offer("B", "Rare", weight=100), offer("C", "Bulk only", weight=1000)]
        standard = rank_coffees(pd.DataFrame(rows), [])
        self.assertEqual(len(standard), 3)
        self.assertEqual(standard.set_index("Bean Name").loc["Retail", "Weight (g)"], 250)
        self.assertIn("Rare", standard["Bean Name"].tolist())
        self.assertEqual(len(rank_coffees(pd.DataFrame(rows), [], "All")), 4)

    def test_weight_normalized_and_balanced_across_roasters(self):
        rows = [offer("A", price=10), offer("B", "B1", price=20), offer("B", "B2", price=20),
                offer("B", "B3", price=20), offer("C", price=60)]
        feed = rank_coffees(pd.DataFrame(rows), [])
        a = feed[feed["Roaster"] == "A"].iloc[0]
        self.assertEqual(a["Peer median /250g"], 40)
        self.assertEqual(a["Vs peers (%)"], -75)
        self.assertEqual(a["Value"], "Lower price")

    def test_currency_bulk_decaf_and_soldout_cannot_distort_comparison(self):
        rows = [offer("A"), offer("B", "1", price=30), offer("B", "2", price=30), offer("C", price=30),
                offer("D", price=1, Currency="CAD"), offer("E", price=1, weight=1000),
                offer("F", price=1, Available="false"), offer("G", "Decaf", price=1)]
        feed = rank_coffees(pd.DataFrame(rows), [])
        a = feed[feed["Roaster"] == "A"].iloc[0]
        self.assertEqual(a["Peer median /250g"], 30)
        self.assertEqual(a["Peer coffees"], 3)
        self.assertNotIn("F", feed["Roaster"].tolist())

    def test_keyword_cohort_and_preferences_at_top(self):
        rows = [offer("A", price=22, Description="x " * 300 + "juicy"), offer("B", price=30),
                offer("C", price=30), offer("D", price=30), offer("E", "Ordinary", price=1)]
        feed = rank_coffees(pd.DataFrame(rows), ["pink bourbon", "juicy"])
        self.assertEqual(feed.iloc[0]["Roaster"], "A")
        self.assertEqual(feed.iloc[0]["Comparison"], "Variety: Pink Bourbon (process may differ)")
        self.assertEqual(feed.iloc[0]["Peer median /250g"], 30)
        self.assertEqual(feed.iloc[0]["Preference score"], 2)

    def test_sparse_peers_unknown_currency_empty_and_duplicate_sizes(self):
        rows = [offer("A"), offer("A", weight=500), offer("B", Currency=""), offer("C", weight=0)]
        feed = rank_coffees(pd.DataFrame(rows), [])
        self.assertEqual(len(feed), 2)
        self.assertTrue(feed["Vs peers (%)"].isna().all())
        empty = rank_coffees(pd.DataFrame(columns=COLUMNS), [])
        self.assertTrue(empty.empty)
        self.assertTrue(roaster_summary(empty).empty)


class HistoryTests(unittest.TestCase):
    def test_new_restock_price_changes_and_failed_source_not_soldout(self):
        before = pd.DataFrame([offer("A", "Price", price=25), offer("A", "Restock", Available=False),
                               offer("A", "Gone"), offer("Failed", "Old")])
        now = pd.DataFrame([offer("A", "Price", price=20), offer("A", "Restock"), offer("A", "New"), offer("B")])
        feed, gone = add_changes(rank_coffees(now, []), now, before)
        changes = feed.set_index("Bean Name")["Change"]
        self.assertTrue(changes["Price"].startswith("Price -20.0%"))
        self.assertEqual(changes["Restock"], "Back in stock")
        self.assertEqual(changes["New"], "New listing")
        self.assertEqual(gone["Bean Name"].tolist(), ["Gone"])

    def test_history_skips_failed_runs_and_future_snapshots(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for stamp, rows, statuses in [
                ("20260101", [offer("A"), offer("B")], [{"roaster": "A", "status": "ok"}, {"roaster": "B", "status": "ok"}]),
                ("20260108", [offer("B", price=40)], [{"roaster": "A", "status": "failed"}, {"roaster": "B", "status": "ok"}]),
                ("20260115", [offer("A", price=99)], [{"roaster": "A", "status": "ok"}])]:
                path = root / f"raw_data_{stamp}.csv"
                pd.DataFrame(rows).to_csv(path, index=False)
                path.with_suffix(".status.json").write_text(json.dumps(statuses))
            old = prior_inventory(root, root / "raw_data_20260115.csv").set_index("Roaster")
            self.assertEqual(old.loc["A", "Price ($)"], 20)
            self.assertEqual(old.loc["B", "Price ($)"], 40)
            earliest = prior_inventory(root, root / "raw_data_20260101.csv")
            self.assertTrue(earliest.empty)

    def test_report_artifacts_and_empty_feed(self):
        with TemporaryDirectory() as directory:
            feed = write_reports(pd.DataFrame([offer(Available=False)]), [], [], pd.DataFrame(),
                                 Path("raw_data_20260101.csv"), directory, "Retail (150–500g)")
            self.assertTrue(feed.empty)
            self.assertIn("No coffees found", (Path(directory) / "latest.md").read_text())
            self.assertIn("Vs peers (%)", pd.read_csv(Path(directory) / "latest.csv").columns)


class MetadataTests(unittest.TestCase):
    def test_green_coffee_rest_and_empty_roast_template_are_not_batch_dates(self):
        result = extract_metadata('<p>Roast date: Batch: Technician: Charge Temp:</p>'
                                  '<p>Once processed, coffees undergo a period of rest before exportation, which may take thirty days.</p>'
                                  '<p>The cherries dry for 15 days and rest for three months in sealed bags.</p>', 'Coffee')
        self.assertEqual(result["Roast date"], "")
        self.assertEqual(result["Rest guidance"], "")

    def test_tasting_section_with_icon_is_searchable_metadata(self):
        result = extract_metadata('<h2><img alt="tasting"/>In the cup</h2><p>Juicy peach, plum and tea.</p>', 'Coffee')
        self.assertEqual(result["Notes"], "Juicy peach, plum and tea.")

    def test_variety_keys_normalize_aliases_but_keep_every_declared_component(self):
        self.assertEqual(variety_key("Geisha, SL-28"), variety_key("SL28 & Gesha"))
        self.assertNotEqual(variety_key("Caturra, Colombia"), variety_key("Caturra"))
        self.assertNotEqual(variety_key("Pink Bourbon, Tabi"), variety_key("Pink Bourbon"))
        self.assertEqual(variety_key("Field Blend"), ())

    def test_harvest_dates_and_windows_keep_published_precision(self):
        values = ['March 2025', '2025', 'March', '2024/25', 'Spring 2025',
                  'December 2025–January 2026', 'July-Aug 2026', '2025-03-12',
                  "December '25-January '26", 'November–January, April–May', 'Year-round']
        for value in values:
            with self.subTest(value=value):
                self.assertEqual(extract_metadata(f'<dt>Harvest</dt><dd>{value}</dd>')['Harvest'], value)
        for label in ['Harvest year', 'Harvest month', 'Crop year', 'Crop season', 'Harvested']:
            with self.subTest(label=label):
                self.assertEqual(extract_metadata(f'<p>{label}: March 2025</p>')['Harvest'], 'March 2025')
        for value in ['Processing: Honey', 'Rotating Microlots', 'Varies', 'Main',
                      'a certified day care', 'old crop Milds blended to perfection', 'Selective Mechanical']:
            with self.subTest(value=value):
                self.assertEqual(extract_metadata(f'<p>Harvest: {value}</p>')['Harvest'], '')
        result = extract_metadata('<p>Harvest: May - July Export: August - October</p>')
        self.assertEqual(result['Harvest'], 'May - July')

    def test_inline_and_technical_labels_without_narrative_contamination(self):
        html = ('<li><span>Variety</span>: Pink Bourbon</li><li>Process: Anaerobic Washed</li>'
                '<div><span>HARVEST</span><p>May 2026</p></div><p>Origin: Huila, Colombia</p>'
                '<p>Producer: Ana Perez</p><p>Notes: Peach, tea</p>'
                '<p>The farm also grows java and caturra. Coffee ferments for 72 hours.</p>')
        result = extract_metadata(html, "Test")
        self.assertEqual(result["Variety"], "Pink Bourbon")
        self.assertEqual(result["Process"], "Anaerobic Washed")
        self.assertEqual(result["Harvest"], "May 2026")
        self.assertEqual(result["Roast date"], "")
        self.assertEqual(result["Rest guidance"], "")
        self.assertEqual(result["Notes"], "Peach, tea")
        self.assertEqual(process_group(result["Process"]), "Experimental / fermentation")

    def test_field_blend_and_title_process_and_missing_year_stay_explicit(self):
        result = extract_metadata('<div>VARIETAL <p>Field Blend</p></div>'
                                  '<span class="coffeeTitle_varietyProcess">FIELD BLEND - WASHED</span>', "Umoco")
        self.assertEqual(result["Coffee type"], "Field blend")
        self.assertEqual(result["Process"], "WASHED")
        result = extract_metadata(title="[Rested] Gesha - Natural - Roasted 12/02")
        self.assertEqual(result["Roast date"], "12/02")
        self.assertEqual(result["Rested listing"], "Yes")
        self.assertEqual(result["Rest guidance"], "")

    def test_variant_batch_dates_survive_page_enrichment(self):
        product = {"title": "Pink Bourbon", "handle": "pink", "product_type": "Coffee",
                   "body_html": "<p>Harvest: May 2026</p>",
                   "published_at": "2026-01-01T00:00:00Z", "updated_at": "2026-12-12T00:00:00Z",
                   "options": [{"name": "Roast Date", "position": 2}],
                   "variants": [{"id": 1, "title": "250g / Dec 1, 2026", "option2": "Dec 1, 2026", "price": 30, "available": True},
                                {"id": 2, "title": "250g / Dec 8, 2026", "option2": "Dec 8, 2026", "price": 30, "available": True}]}
        rows = product_rows(product, {"name": "A", "url": "https://a.test"}, "USD", "original-check")
        session = Mock()
        session.get.return_value = Mock(text='<main><h1>Pink Bourbon</h1><p>Variety: Pink Bourbon</p><p>Rest: 2–3 weeks</p></main>')
        enrich_pages(rows, session, delay=0)
        self.assertEqual(session.get.call_count, 1)
        self.assertEqual([r["Roast date"] for r in rows], ["Dec 1, 2026", "Dec 8, 2026"])
        self.assertEqual(rows[0]["Rest guidance"], "2–3 weeks")
        self.assertEqual(rows[0]["Fetched At"], "original-check")
        self.assertTrue(rows[0]["Page Checked At"])

    def test_failed_details_retain_catalog_and_offline_report_never_redates(self):
        rows = [offer(**{"Fetched At": "2020-01-01T00:00:00Z", "Page Checked At": "2020-01-01T00:00:01Z"})]
        session = Mock()
        session.get.side_effect = requests.HTTPError("503")
        enrich_pages(rows, session, delay=0)
        self.assertTrue(rows[0]["Available"])
        self.assertTrue(rows[0]["Page status"].startswith("Failed:"))
        with TemporaryDirectory() as directory:
            write_reports(pd.DataFrame(rows), [], [], pd.DataFrame(), Path("old.csv"), directory, "Standard offers")
            report = (Path(directory) / "latest.md").read_text()
            csv = pd.read_csv(Path(directory) / "latest.csv")
            self.assertIn("STALE catalog", report)
            self.assertIn("Not disclosed", report)
            self.assertIn("2020-01-01T00:00:00Z", report)
            self.assertEqual(csv.iloc[0]["Fetched At"], "2020-01-01T00:00:00Z")
            self.assertIn("Harvest", csv)


if __name__ == "__main__":
    unittest.main()
