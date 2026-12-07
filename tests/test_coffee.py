import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import pandas as pd
import requests

from scrape import COLUMNS, collect, fetch_roaster, is_coffee, parse_weight, product_rows, variant_weight
from weekly import (add_changes, matches, prior_inventory, rank_coffees, read_preferences,
                    roaster_summary, write_reports)


def offer(roaster="A", name="Pink Bourbon", price=20, weight=250, **extra):
    row = {"Roaster": roaster, "Bean Name": name, "Price ($)": price, "Weight (g)": weight,
           "Available": True, "Currency": "USD", "Variant ID": f"{roaster}-{name}-{weight}",
           "URL": f"https://{roaster}.test/products/{name.replace(' ', '-')}",
           "Description": "", "Variant": f"{weight}g"}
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
        product = {"id": 1, "title": "Coffee", "variants": []}
        session = Mock()
        session.get.side_effect = [Mock(json=lambda: {"currency": "USD"}), Mock(json=lambda: {"products": [product]}),
                                   Mock(raise_for_status=Mock(side_effect=requests.HTTPError("503")))]
        with self.assertRaises(requests.HTTPError):
            fetch_roaster({"name": "A", "url": "https://a.test/collections/coffee"}, session, delay=0)
        self.assertIn("/collections/coffee/products.json", session.get.call_args_list[1].args[0])

    def test_collect_continues_after_one_source_fails(self):
        with patch("scrape.fetch_roaster", side_effect=[requests.HTTPError("404"), [offer("B")]]):
            raw, statuses = collect([{"name": "A"}, {"name": "B"}], delay=0)
        self.assertEqual(raw["Roaster"].tolist(), ["B"])
        self.assertEqual([s["status"] for s in statuses], ["failed", "ok"])


class ValueTests(unittest.TestCase):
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
        self.assertEqual(feed.iloc[0]["Comparison"], "Keyword: pink bourbon")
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


if __name__ == "__main__":
    unittest.main()
