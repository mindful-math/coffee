"""Refresh catalogs and write a preference-ranked weekly coffee feed."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import unicodedata

import pandas as pd

from scrape import ROOT, collect, load_roasters, save_snapshot

SEARCH_COLUMNS = ["Bean Name", "Description", "Description_Snippet", "Tags", "Origin", "Process", "Notes"]
FEED_COLUMNS = ["Roaster", "Bean Name", "Matched preferences", "Change", "Price ($)", "Currency",
                "Weight (g)", "Bag group", "Price /250g", "Vs peers (%)", "Value", "Comparison",
                "Peer coffees", "Peer roasters", "Peer median /250g", "URL"]


def normalize(text):
    text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().lower()
    text = re.sub(r"(?<=[a-z])(?=\d)|(?<=\d)(?=[a-z])", " ", text)
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def read_preferences(path=ROOT / "pref.txt"):
    return [line.split("#", 1)[0].strip() for line in Path(path).read_text().splitlines()
            if line.split("#", 1)[0].strip()]


def matches(text, preference):
    haystack = f" {normalize(text)} "
    return any(f" {normalize(alias)} " in haystack for alias in preference.split("|") if normalize(alias))


def available(series):
    return series.fillna("").astype(str).str.strip().str.lower().isin(["true", "1", "1.0", "yes"])


def prepare_inventory(raw):
    df = raw.copy()
    for column in ["Roaster", "Bean Name", "URL", "Variant ID", "Currency", *SEARCH_COLUMNS]:
        if column not in df:
            df[column] = ""
        df[column] = df[column].fillna("").astype(str)
    df["Currency"] = df["Currency"].str.upper().replace("", "Unknown")
    for column in ["Price ($)", "Weight (g)"]:
        if column not in df:
            df[column] = float("nan")
        df[column] = pd.to_numeric(df[column], errors="coerce")
    df["Available"] = available(df.get("Available", pd.Series(False, index=df.index)))
    df["Price /250g"] = df["Price ($)"] / df["Weight (g)"] * 250
    df["Bag group"] = df["Weight (g)"].map(lambda w: "Small (≤150g)" if w <= 150 else "Retail (150–500g)" if w <= 500 else "Bulk (>500g)")
    text = df[SEARCH_COLUMNS].apply(lambda row: " ".join(row), axis=1) if not df.empty else pd.Series(index=df.index, dtype=str)
    df["Decaf"] = text.str.contains(r"\b(?:decaf|decaffeinated|decaffeination)\b", case=False, regex=True)
    return df


def rank_coffees(raw, preferences, bag_group="Standard offers"):
    df = prepare_inventory(raw)
    df = df[df["Available"] & df["Price ($)"].gt(0) & df["Price ($)"].lt(float("inf"))
            & df["Weight (g)"].gt(0) & df["Weight (g)"].lt(float("inf"))].copy()
    if bag_group not in ["All", "Standard offers"]:
        df = df[df["Bag group"] == bag_group].copy()
    # One offer per coffee per size band, nearest 250g. Grind options cannot inflate a benchmark.
    df["_distance"] = (df["Weight (g)"] - 250).abs()
    df = df.sort_values(["_distance", "Price /250g", "Variant ID"]).drop_duplicates(["Roaster", "URL", "Bag group"])
    if bag_group == "Standard offers":
        # Keep every coffee: prefer retail bags, then small-only releases, then bulk-only offers.
        df["_band_order"] = df["Bag group"].map({"Retail (150–500g)": 0, "Small (≤150g)": 1, "Bulk (>500g)": 2})
        df = df.sort_values(["_band_order", "_distance", "Price /250g"]).drop_duplicates(["Roaster", "URL"]).drop(columns="_band_order")
    df = df.reset_index(drop=True)
    df["_matches"] = [tuple(p for p in preferences if matches(" ".join(row[SEARCH_COLUMNS]), p))
                      for _, row in df.iterrows()]
    df["Matched preferences"] = df["_matches"].map(", ".join)
    df["Preference score"] = df["_matches"].map(len)
    df["Vs peers (%)"] = float("nan")
    df["Peer median /250g"] = float("nan")
    df["Peer coffees"] = 0
    df["Peer roasters"] = 0
    df["Comparison"] = "Insufficient peers"
    df["Value"] = "Insufficient peers"
    for index, row in df.iterrows():
        if row["Currency"] == "Unknown":
            df.at[index, "Comparison"] = "Currency unknown"
            continue
        peers = df[(df["Roaster"] != row["Roaster"]) & (df["Currency"] == row["Currency"])
                   & (df["Bag group"] == row["Bag group"]) & (df["Decaf"] == row["Decaf"])]
        # Use the narrowest supported shared preference, otherwise disclose the broad baseline.
        cohorts = [(p, peers[peers["_matches"].map(lambda values: p in values)]) for p in row["_matches"]]
        cohorts = [(p, cohort) for p, cohort in cohorts if len(cohort) >= 3 and cohort["Roaster"].nunique() >= 2]
        if cohorts:
            label, peers = min(cohorts, key=lambda item: len(item[1]))
            comparison = f"Keyword: {label}"
        else:
            comparison = "All coffees in size band"
        if len(peers) < 3 or peers["Roaster"].nunique() < 2:
            continue
        # Equal weight per roaster, rather than letting a large catalog dominate.
        median = peers.groupby("Roaster")["Price /250g"].median().median()
        delta = (row["Price /250g"] / median - 1) * 100
        df.at[index, "Vs peers (%)"] = delta
        df.at[index, "Peer median /250g"] = median
        df.at[index, "Peer coffees"] = len(peers)
        df.at[index, "Peer roasters"] = peers["Roaster"].nunique()
        df.at[index, "Comparison"] = comparison
        df.at[index, "Value"] = "Lower price" if delta <= -15 else "Higher price" if delta >= 15 else "Near peers"
    return df.sort_values(["Preference score", "Vs peers (%)", "Price /250g", "Roaster", "Bean Name"],
                          ascending=[False, True, True, True, True], na_position="last").drop(columns="_distance")


def roaster_summary(feed):
    return (feed.groupby(["Currency", "Bag group", "Roaster"], as_index=False)
            .agg(**{"Coffees": ("Bean Name", "size"), "Median /250g": ("Price /250g", "median"),
                    "Median vs peers (%)": ("Vs peers (%)", "median"),
                    "Lower priced coffees": ("Value", lambda values: (values == "Lower price").sum()),
                    "Preference matches": ("Preference score", lambda values: (values > 0).sum())})
            .sort_values(["Currency", "Bag group", "Median vs peers (%)", "Median /250g"]))


def read_snapshot(path):
    return pd.read_csv(path, dtype={"Product ID": str, "Variant ID": str})


def prior_inventory(directory, current=None):
    """Use each roaster's latest successful check, skipping failures in recent runs."""
    previous, found = [], set()
    for path in sorted(Path(directory).glob("raw_data_*.csv"), reverse=True):
        if current is not None and path.resolve() == Path(current).resolve():
            continue
        if current is not None and Path(current).name.startswith("raw_data_") and path.name >= Path(current).name:
            continue  # Browsing an older snapshot must not compare it with the future.
        status_path = path.with_suffix(".status.json")
        if not status_path.exists():
            continue  # Old files lack currency, stable variants and coverage evidence.
        statuses = json.loads(status_path.read_text())
        successful = {s["roaster"] for s in statuses if s["status"] == "ok"} - found
        if not successful:
            continue
        df = read_snapshot(path)
        if not {"Currency", "Variant ID"}.issubset(df.columns):
            continue
        previous.append(df[df["Roaster"].isin(successful)])
        found.update(successful)
    return pd.concat(previous, ignore_index=True) if previous else pd.DataFrame()


def add_changes(feed, current, previous):
    result = feed.copy()
    result["Change"] = "First check"
    if previous.empty or not {"Variant ID", "Currency"}.issubset(previous.columns):
        return result, pd.DataFrame()
    old, now = prepare_inventory(previous), prepare_inventory(current)
    old_rows = {(r["Roaster"], r["Variant ID"]): r for _, r in old.iterrows()}
    known_roasters = set(old["Roaster"])
    for index, row in result.iterrows():
        if row["Roaster"] not in known_roasters:
            continue
        prior = old_rows.get((row["Roaster"], row["Variant ID"]))
        if prior is None:
            change = "New listing"
        elif not prior["Available"]:
            change = "Back in stock"
        elif prior["Currency"] != row["Currency"] or abs(prior["Weight (g)"] - row["Weight (g)"]) > 1:
            change = "Bag/currency changed"
        elif abs(prior["Price ($)"] - row["Price ($)"]) >= 0.005:
            delta = (row["Price ($)"] / prior["Price ($)"] - 1) * 100
            change = f"Price {delta:+.1f}% (was {prior['Price ($)']:.2f} {prior['Currency']})"
        else:
            change = "Unchanged"
        result.at[index, "Change"] = change
    checked = set(now["Roaster"])
    in_stock = {(r["Roaster"], r["Variant ID"]) for _, r in now[now["Available"]].iterrows()}
    gone = old[old["Available"] & old["Roaster"].isin(checked)].copy()
    gone = gone.loc[[ (r["Roaster"], r["Variant ID"]) not in in_stock for _, r in gone.iterrows() ]]
    return result, gone


def cell(value):
    return str(value).replace("|", "\\|").replace("\n", " ").replace("\r", " ")


def report_markdown(feed, summary, statuses, preferences, gone, source):
    lines = ["# Weekly coffee feed", "", f"Generated: {datetime.now(timezone.utc).isoformat()}",
             f"Source: `{source.name}`", "", f"Preferences: {', '.join(preferences) or '(none)'}", "",
             "Available coffees only. Prices exclude shipping, tax, subscriptions and discounts. "
             "250g prices are equivalents; check the actual bag size. USD and CAD are compared separately.", "",
             "**Value method:** compare against other roasters in the same currency, size band and decaf status. "
             "Use a shared preference when at least 3 coffees from 2 other roasters match; otherwise use the whole size band. "
             "The benchmark is the median of each other roaster's median price. Negative percentages are cheaper. "
             "±15% marks lower/higher prices; this measures price, not quality or identical lots.", "",
             "## Source coverage", ""]
    for status in statuses:
        detail = f"{status.get('variants', 0)} variants" if status["status"] == "ok" else f"FAILED — {status.get('error', '')}"
        if status["status"] == "ok" and "available" in status:
            detail += f", {status['available']} in stock"
        lines.append(f"- {cell(status['roaster'])}: {cell(detail)}")
    lines += ["", "Failed sources are excluded, not treated as sold out. First checks establish a baseline; "
              "subsequent checks report changes since that roaster's last successful fetch.", "", "## Roaster comparison", "",
              "| Currency | Size | Roaster | Coffees | Median /250g | Median vs peers | Lower priced |", "|---|---|---|---:|---:|---:|---:|"]
    for _, row in summary.iterrows():
        relative = f"{row['Median vs peers (%)']:+.0f}%" if pd.notna(row["Median vs peers (%)"]) else "—"
        lines.append(f"| {row['Currency']} | {row['Bag group']} | {cell(row['Roaster'])} | {row['Coffees']} | {row['Median /250g']:.2f} | {relative} | {row['Lower priced coffees']} |")
    for title, subset in [("Your preference matches", feed[feed["Preference score"] > 0]),
                          ("Other available coffees", feed[feed["Preference score"] == 0])]:
        lines += ["", f"## {title}", "", "| Roaster / coffee | Match | Change | Bag price | Per 250g | Vs peers | Comparison (coffees / roasters) |", "|---|---|---|---:|---:|---:|---|"]
        if subset.empty:
            lines.append("| No coffees found | | | | | | |")
        for _, row in subset.iterrows():
            relative = f"{row['Vs peers (%)']:+.0f}% · {row['Value']}" if pd.notna(row["Vs peers (%)"]) else "Insufficient peers"
            name = cell(f"{row['Roaster']} — {row['Bean Name']}").replace("[", "\\[").replace("]", "\\]")
            lines.append(f"| [{name}](<{row['URL']}>) | {cell(row['Matched preferences'])} | {row['Change']} | {row['Price ($)']:.2f} {row['Currency']} / {row['Weight (g)']:g}g | {row['Price /250g']:.2f} {row['Currency']} | {relative} | {cell(row['Comparison'])} ({row['Peer coffees']} / {row['Peer roasters']}) |")
    if not gone.empty:
        lines += ["", "## No longer available since last successful check", ""]
        for _, row in gone.iterrows():
            lines.append(f"- {cell(row['Roaster'])} — {cell(row['Bean Name'])} ({cell(row.get('Variant', ''))})")
    return "\n".join(lines) + "\n"


def write_reports(raw, statuses, preferences, previous, source, output, bag_group):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    feed = rank_coffees(raw, preferences, bag_group)
    feed, gone = add_changes(feed, raw, previous)
    summary = roaster_summary(feed)
    stamp = source.stem.removeprefix("raw_data_")
    # Preserve past reports alongside convenient latest files.
    markdown = report_markdown(feed, summary, statuses, preferences, gone, source)
    inventory = prepare_inventory(raw)
    unweighted = inventory[inventory["Available"] & (~inventory["Weight (g)"].gt(0) | inventory["Weight (g)"].eq(float("inf")))]
    if not unweighted.empty:
        markdown += (f"\n## Listings without usable bag weights\n\n{len(unweighted)} available variants are excluded from price comparisons. "
                     "These can include listings that the coffee filter could not classify. Check their product pages.\n\n")
        for _, row in unweighted.drop_duplicates(["Roaster", "URL"]).iterrows():
            name = cell(f"{row['Roaster']} — {row['Bean Name']}").replace("[", "\\[").replace("]", "\\]")
            markdown += f"- [{name}](<{row['URL']}>)\n"
    for name in [f"weekly_{stamp}.md", "latest.md"]:
        (output / name).write_text(markdown)
    for name in [f"weekly_{stamp}.csv", "latest.csv"]:
        feed.reindex(columns=FEED_COLUMNS).to_csv(output / name, index=False)
    summary.to_csv(output / "roasters.csv", index=False)
    print(f"{len(feed)} available coffees; {(feed['Preference score'] > 0).sum()} preference matches")
    print(f"Feed: {output / 'latest.md'}")
    return feed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prefs", type=Path, default=ROOT / "pref.txt")
    parser.add_argument("--roasters", type=Path, default=ROOT / "roasters.json")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "reports")
    parser.add_argument("--from-csv", type=Path, help="Regenerate a feed offline from a snapshot")
    parser.add_argument("--previous", type=Path, help="Explicit baseline (otherwise latest successful check per roaster)")
    parser.add_argument("--bag-group", choices=["standard", "retail", "small", "bulk", "all"], default="standard")
    args = parser.parse_args()
    preferences = read_preferences(args.prefs)
    previous = read_snapshot(args.previous) if args.previous else prior_inventory(args.data_dir, args.from_csv)
    if args.from_csv:
        source, raw = args.from_csv, read_snapshot(args.from_csv)
        status_path = source.with_suffix(".status.json")
        statuses = json.loads(status_path.read_text()) if status_path.exists() else [
            {"roaster": name, "status": "ok", "variants": len(group)} for name, group in raw.groupby("Roaster")]
    else:
        raw, statuses = collect(load_roasters(args.roasters))
        if raw.empty:
            print(json.dumps(statuses, indent=2))
            print("No catalogs fetched; existing reports were preserved.")
            return 1
        source = save_snapshot(raw, statuses, args.data_dir)
    bag_group = {"standard": "Standard offers", "retail": "Retail (150–500g)", "small": "Small (≤150g)", "bulk": "Bulk (>500g)", "all": "All"}[args.bag_group]
    write_reports(raw, statuses, preferences, previous, source, args.output_dir, bag_group)
    return 2 if any(s["status"] == "failed" for s in statuses) else 0


if __name__ == "__main__":
    raise SystemExit(main())
