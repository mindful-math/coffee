import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import pandas as pd

from coffee_economics.publish import current_inventory, publish, table_records
from coffee_economics.test_roaster import main as import_roaster, probe
from coffee_economics.coffee_metadata import clean_field, extract_metadata
from coffee_economics.notify import notify
from coffee_economics.catalogue_data import unpack_payload


def offer(name="Coffee", **extra):
    return {"Roaster": "A", "Bean Name": name, "Available": True, "Price ($)": 18,
            "Weight (g)": 150, "Currency": "USD", "URL": "https://a.test/products/coffee",
            "Fetched At": "2026-12-13T12:00:00Z", "Variety": "Pink Bourbon", "Process": "Honey",
            **extra}


class ExportTests(unittest.TestCase):
    def test_all_sizes_prices_and_latest_duplicate_date(self):
        records = table_records(pd.DataFrame([
            offer(**{"Fetched At": "2026-12-01T12:00:00Z"}), offer(),
            offer(**{"Variant ID": "other-grind"}), offer(**{"Weight (g)": 250, "Price ($)": 25}),
            offer(**{"Price ($)": 20}), offer(Available=False),
        ]), [{"name": "A", "url": "https://a.test/collections/coffee"}])
        self.assertEqual(len(records), 3)
        row = records[0]
        self.assertEqual(row["date_fetched"], "2026-12-13T12:00:00Z")
        self.assertEqual(row["price_per_250g_usd"], 30)
        self.assertEqual(row["roaster_url"], "https://a.test/collections/coffee")

    def test_harvest_preserves_disclosed_precision_and_does_not_split_grind_duplicates(self):
        values = ['March 2025', '2025', 'March', '2024/25', 'Spring 2025',
                  'December 2025–January 2026', 'May - July Export: August - October',
                  'Processing: Honey', 'Varies', '']
        records = table_records(pd.DataFrame([
            offer(f'Coffee {i}', Harvest=value) for i, value in enumerate(values)
        ]), [])
        by_name = {row['coffee']:row for row in records}
        expected = values[:6] + ['May - July', '', '', '']
        for i, value in enumerate(expected):
            self.assertEqual(by_name[f'Coffee {i}']['harvest'], value)
        self.assertEqual(by_name['Coffee 9']['date_fetched'], '2026-12-13T12:00:00Z')
        duplicates = table_records(pd.DataFrame([
            offer(Harvest='March 2025'), offer(Harvest='March 2025', **{'Variant ID':'ground'}),
        ]), [])
        self.assertEqual(len(duplicates), 1)
        self.assertEqual(duplicates[0]['harvest'], 'March 2025')
        recovered = table_records(pd.DataFrame([
            offer(Description='Harvest: March 2025 Process: Washed')
        ]), [])[0]
        self.assertEqual(recovered['harvest'], 'March 2025')

    def test_no_currency_conversion_no_invented_origin_and_unknown_weights(self):
        records = table_records(pd.DataFrame([
            offer(Currency="CAD", Country="Canada", State="Ontario"),
            offer("Unknown weight", **{"Weight (g)": 0}),
            offer("Invalid", **{"Price ($)": float("inf")}),
        ]), [])
        self.assertEqual(len(records), 2)
        cad = next(r for r in records if r["currency"] == "CAD")
        self.assertIsNone(cad["bag_price_usd"])
        self.assertIsNone(cad["price_per_250g_usd"])
        self.assertEqual(cad["bag_price"], 18)
        self.assertEqual(cad["location"], "")  # Roaster address is not the coffee origin.
        unweighted = next(r for r in records if r["coffee"] == "Unknown weight")
        self.assertIsNone(unweighted["price_per_250g"])

    def test_shipping_weights_never_become_net_bag_quantities(self):
        row = table_records(pd.DataFrame([offer(**{"Weight (g)": 800, "Weight source": "Shopify grams"})]), [])[0]
        self.assertEqual(row["shipping_weight_g"], 800)
        self.assertIsNone(row["bag_quantity_g"])
        self.assertIsNone(row["price_per_250g_usd"])

    def test_metadata_stops_at_inline_labels_and_rejects_narrative(self):
        self.assertEqual(clean_field("Variety", "Ethiopian Landrace REGION Gedeb ALTITUDE 2180"), "Ethiopian Landrace")
        self.assertEqual(clean_field("Variety", "Gesha represents a caliber of coffee"), "")
        self.assertEqual(clean_field("Process", "Natural Roasted for: Filter"), "Natural")
        metadata = extract_metadata('<div>VARIETAL Ethiopian Landrace REGION Gedeb ALTITUDE 2180</div>')
        self.assertEqual(metadata["Variety"], "Ethiopian Landrace")

    def test_gear_drinks_and_assortments_do_not_enter_table(self):
        records = table_records(pd.DataFrame([
            offer("EPF", Description="Paper filters for espresso"),
            offer("Cold Brew on Tap", Description="Ready to drink. 96 fl oz."),
            offer("Tier 3", Description="This bundle includes twenty-four boxes."),
            offer("Holiday Box"), offer("Cold Brew Blend", Description="Roasted whole bean coffee"),
        ]), [])
        self.assertEqual([r["coffee"] for r in records], ["Cold Brew Blend"])

    def test_complete_catalog_replacement_removes_old_offers_and_keeps_failed_stores(self):
        old = pd.DataFrame([offer("Gone"), offer("Failed store", Roaster="B"), offer("Not checked", Roaster="C")])
        now = pd.DataFrame([offer("New")])
        statuses = [{"roaster": "A", "status": "ok"}, {"roaster": "B", "status": "failed"}]
        merged = current_inventory(now, old, statuses)
        self.assertEqual(set(merged["Bean Name"]), {"New", "Failed store", "Not checked"})

    def test_publishing_twice_keeps_history_unique_and_emits_only_disclosed_summary(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root/'config').mkdir(exist_ok=True)
            site = root / "site"
            site.mkdir()
            (site / "index.html").write_text("Coffee")
            (site / "config.json").write_text(json.dumps({"site_url": "https://example.test/coffee/"}))
            before = pd.DataFrame([offer("Old", **{"Fetched At": "2026-12-01T12:00:00Z"})])
            raw = pd.DataFrame([offer("Old", Harvest="March 2025"), offer("New", URL="https://a.test/products/new")])
            statuses = [{"roaster": "A", "status": "ok"}]
            for _ in range(2):
                payload = publish(raw, statuses, before, [], Path("raw_data_test.csv"), root / "reports", site)
            history = pd.read_csv(root / "reports/table_history.csv")
            self.assertEqual(len(history), 2)
            self.assertEqual(history.loc[history.coffee.eq("Old"), "harvest"].iloc[0], "March 2025")
            exported = unpack_payload(json.loads((site / "data.json").read_text()))["offers"]
            self.assertEqual(next(row for row in exported if row["coffee"] == "Old")["harvest"], "March 2025")
            self.assertEqual(next(row for row in exported if row["coffee"] == "New")["harvest"], "")
            self.assertEqual(payload["summary"]["new_coffees"][0]["coffee"], "New")
            self.assertEqual(len(json.loads((site / "updates.json").read_text())), 1)
            self.assertIn("https://a.test/products/new", (site / "feed.xml").read_text())
            self.assertEqual((site / "table.csv").read_bytes(), (root / "reports/table.csv").read_bytes())


class ProbeTests(unittest.TestCase):
    @patch("coffee_economics.test_roaster.fetch_roaster")
    @patch("coffee_economics.test_roaster.make_session")
    def test_discovers_name_and_reuses_existing_domain(self, make_session, fetch):
        session = make_session.return_value.__enter__.return_value
        session.get.return_value = Mock(json=lambda: {"name": "Monta", "country": "US", "province": "Virginia"})
        fetch.return_value = [offer()]
        roaster, raw, is_new = probe("https://montacoffeeco.com/", [])
        self.assertEqual(roaster["name"], "Monta")
        self.assertTrue(is_new)
        existing = {"name": "Existing", "url": "https://www.montacoffeeco.com/collections/coffee"}
        roaster, _, is_new = probe("https://montacoffeeco.com/", [existing])
        self.assertFalse(is_new)
        self.assertEqual(roaster, existing)

    @patch("coffee_economics.test_roaster.fetch_roaster", return_value=[])
    @patch("coffee_economics.test_roaster.make_session")
    def test_no_usable_offers_rejects_import(self, make_session, fetch):
        session = make_session.return_value.__enter__.return_value
        session.get.return_value = Mock(json=lambda: {"name": "Example"})
        with self.assertRaisesRegex(ValueError, "No available coffees"):
            probe("https://a.test/", [])

    def test_invalid_urls_rejected_before_network(self):
        for url in ["http://a.test", "https://a.test/products/coffee", "https://user:password@a.test/"]:
            with self.assertRaises(ValueError):
                probe(url, [])

    def test_successful_import_registers_only_after_export_and_reenables_stores(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root/'config').mkdir(exist_ok=True)
            registry = root/"config/roasters.json"
            registry.write_text(json.dumps([{"name": "A", "url": "https://a.test", "enabled": False}]))
            args = ["test_roaster.py", "https://a.test", "--roasters", str(registry), "--data-dir", str(root),
                    "--output-dir", str(root / "reports"), "--no-site"]
            with patch("sys.argv", args), patch("coffee_economics.test_roaster.probe", return_value=(
                    {"name": "A", "url": "https://a.test", "enabled": False}, pd.DataFrame([offer()]), False)), \
                 patch("coffee_economics.test_roaster.publish") as export, patch("coffee_economics.test_roaster.write_reports"):
                self.assertEqual(import_roaster(), 0)
                self.assertNotIn("enabled", json.loads(registry.read_text())[0])
                self.assertEqual(export.call_count, 1)
            registry.write_text("[]")
            with patch("sys.argv", args), patch("coffee_economics.test_roaster.probe", return_value=(
                    {"name": "A", "url": "https://a.test"}, pd.DataFrame([offer()]), True)), \
                 patch("coffee_economics.test_roaster.publish", side_effect=ValueError("Page missing")):
                with self.assertRaisesRegex(ValueError, "Page missing"):
                    import_roaster()
                self.assertEqual(json.loads(registry.read_text()), [])


class NotifyTests(unittest.TestCase):
    @patch("coffee_economics.notify.smtplib.SMTP")
    @patch.dict("os.environ", {"COFFEE_SMTP_HOST": "smtp.example.test", "COFFEE_SMTP_USER": "owner",
                              "COFFEE_SMTP_PASSWORD": "test-only", "COFFEE_SMTP_FROM": "owner@example.test"})
    def test_explicit_delivery_goes_only_to_group_and_is_not_repeated(self, smtp):
        summary = {"id": "123", "title": "1 new coffee", "baseline": False, "price_changes": 0,
                   "date_fetched": "2026-12-13T12:00:00Z", "new_coffees": [{"roaster": "A", "coffee": "New",
                    "coffee_url": "https://a.test/new", "varietal": "", "process": "", "location": ""}]}
        with TemporaryDirectory() as directory:
            self.assertTrue(notify(summary, directory, "coffee-economics@googlegroups.com"))
            self.assertFalse(notify(summary, directory, "coffee-economics@googlegroups.com"))
        message = smtp.return_value.__enter__.return_value.send_message.call_args.args[0]
        self.assertEqual(message["To"], "coffee-economics@googlegroups.com")
        self.assertEqual(smtp.call_count, 1)

    @patch("coffee_economics.notify.smtplib.SMTP")
    def test_no_changes_never_sends(self, smtp):
        self.assertFalse(notify({"baseline": False, "new_coffees": [], "price_changes": 0}, "/unused", "coffee-economics@googlegroups.com"))
        smtp.assert_not_called()


if __name__ == "__main__":
    unittest.main()
