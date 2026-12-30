"""Refresh catalogs and write a preference-ranked weekly coffee feed."""

from coffee_economics.paths import CONFIG, ROOT

import argparse
from collections import defaultdict
from functools import lru_cache
from statistics import median as price_median
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import unicodedata

import pandas as pd

from coffee_economics.scrape import collect, load_roasters, save_snapshot, resolved_weight, variant_labels_by_url
from coffee_economics.roaster_identity import name_aliases, rename_inventory, rename_statuses
from coffee_economics.coffee_metadata import (DATE_COLUMNS, METADATA_COLUMNS, extract_metadata,
                             process_group, variety_key)
from coffee_economics.publish import DEFAULT_SITE, publish

SEARCH_COLUMNS = ["Bean Name", "Description", "Description_Snippet", "Tags", "Origin", "Region", "Variety", "Process", "Notes", "Producer", "Farm"]
FEED_COLUMNS = ["Roaster", "Bean Name", "Variant", "Matched preferences", "Change", "Price ($)", "Currency",
                "Weight (g)", "Bag group", "Coffee type", "Variety", "Process", "Process group",
                "Origin", "Region", "Producer", "Farm", "Elevation", "Notes", "Roast level", "Harvest",
                "Roast date", "Rest guidance", "Rested listing", "Roast schedule", *DATE_COLUMNS,
                "Catalog age (days)", "Freshness", "Metadata evidence", "Price /250g", "Vs peers (%)", "Value", "Comparison",
                "Peer coffees", "Peer roasters", "Peer median /250g", "URL"]


def normalize(text):
    text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().lower()
    text = re.sub(r"(?<=[a-z])(?=\d)|(?<=\d)(?=[a-z])", " ", text)
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def read_preferences(path=CONFIG / "pref.txt"):
    return [line.split("#", 1)[0].strip() for line in Path(path).read_text().splitlines()
            if line.split("#", 1)[0].strip()]


def matches(text, preference):
    haystack = f" {normalize(text)} "
    return any(f" {normalize(alias)} " in haystack for alias in preference.split("|") if normalize(alias))


def available(series):
    return series.fillna("").astype(str).str.strip().str.lower().isin(["true", "1", "1.0", "yes"])


def prepare_inventory(raw, max_age_days=7, now=None):
    df = raw.copy()
    # Older snapshots can recover description metadata, but never gain a new check date.
    for column in ["Roaster", "Bean Name", "URL", "Variant ID", "Currency", *SEARCH_COLUMNS, *METADATA_COLUMNS, *DATE_COLUMNS]:
        if column not in df:
            df[column] = ""
        df[column] = df[column].fillna("").astype(str)
    variant_labels = variant_labels_by_url(df)
    for index, row in df.iterrows():
        weight, source = resolved_weight(row, variant_labels.get(row['URL'], ()))
        df.at[index, 'Weight (g)'] = float('nan') if source == 'Shopify grams' else weight
        df.at[index, 'Weight source'] = source
        if not row["Coffee type"]:
            metadata = extract_metadata(title=row["Bean Name"], tags=row["Tags"], description=row["Description"])
            for key, value in metadata.items():
                if not row[key]:
                    df.at[index, key] = value
    df["Process group"] = df["Process"].map(process_group)
    df["_varieties"] = df["Variety"].map(variety_key)
    checked = pd.to_datetime(df["Fetched At"], utc=True, errors="coerce", format="mixed")
    now = pd.Timestamp(now or datetime.now(timezone.utc))
    if now.tzinfo is None:
        now = now.tz_localize("UTC")
    df["Catalog age (days)"] = (now - checked).dt.total_seconds() / 86400
    df["Freshness"] = df["Catalog age (days)"].map(
        lambda days: "Unknown check date" if pd.isna(days) else "Future check date" if days < -0.01
        else "STALE catalog" if days > max_age_days else "Recent catalog check")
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


def rank_coffees(raw, preferences, bag_group="Standard offers", max_age_days=7):
    df = prepare_inventory(raw, max_age_days=max_age_days)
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
    # Index peer cohorts once. Re-filtering the full catalogue for every coffee
    # made report generation quadratic as the roaster registry grew.
    groups = defaultdict(lambda: defaultdict(list))
    def base_key(row):
        return (row['Currency'], row['Bag group'], row['Decaf'], row['Coffee type'])
    def cohort_keys(row):
        base = base_key(row)
        result = []
        if row['_varieties'] and row['Process group'] != 'Unknown':
            result.append((f"Variety + process: {row['Variety']} / {row['Process group']}",
                           (*base, 'both', row['_varieties'], row['Process group'])))
        if row['_varieties']:
            result.append((f"Variety: {row['Variety']} (process may differ)", (*base, 'variety', row['_varieties'])))
        if row['Process group'] != 'Unknown':
            result.append((f"Process: {row['Process group']} (variety may differ)", (*base, 'process', row['Process group'])))
        result += [(f'Keyword: {p}', (*base, 'keyword', p)) for p in row['_matches']]
        return result
    for _, row in df.iterrows():
        if row['Freshness'] == 'Recent catalog check' and row['Currency'] != 'Unknown':
            keys = [(*base_key(row), 'all'), *[key for _, key in cohort_keys(row)]]
            for key in keys:
                groups[key][row['Roaster']].append(row['Price /250g'])
    aggregates = {key: {roaster: (len(prices), price_median(prices)) for roaster, prices in members.items()}
                  for key, members in groups.items()}
    @lru_cache(maxsize=None)
    def peer_stats(key, own_roaster):
        members = [stats for roaster, stats in aggregates.get(key, {}).items() if roaster != own_roaster]
        return (sum(count for count, _ in members), len(members),
                price_median([price for _, price in members]) if members else float('nan'))
    for index, row in df.iterrows():
        if row["Freshness"] != "Recent catalog check":
            df.at[index, "Comparison"] = row["Freshness"] + "; refresh before comparing"
            df.at[index, "Value"] = "Not rated: " + row["Freshness"]
            continue
        if row["Currency"] == "Unknown":
            df.at[index, "Comparison"] = "Currency unknown"
            df.at[index, "Value"] = "Not rated: currency unknown"
            continue
        comparison = f"{row['Coffee type']} / size band (variety/process uncontrolled)"
        stats = peer_stats((*base_key(row), 'all'), row['Roaster'])
        for label, key in cohort_keys(row):
            candidate = peer_stats(key, row['Roaster'])
            if candidate[0] >= 3 and candidate[1] >= 2:
                comparison, stats = label, candidate
                break
        df.at[index, "Comparison"] = comparison
        count, roasters, median = stats
        if count < 3 or roasters < 2:
            continue
        # Equal weight per roaster, rather than letting a large catalog dominate.
        delta = (row["Price /250g"] / median - 1) * 100
        df.at[index, "Vs peers (%)"] = delta
        df.at[index, "Peer median /250g"] = median
        df.at[index, "Peer coffees"] = count
        df.at[index, "Peer roasters"] = roasters
        df.at[index, "Value"] = "Lower price" if delta <= -15 else "Higher price" if delta >= 15 else "Near peers"
    return df.sort_values(["Preference score", "Vs peers (%)", "Price /250g", "Roaster", "Bean Name"],
                          ascending=[False, True, True, True, True], na_position="last").drop(columns="_distance")


def roaster_summary(feed):
    return (feed.groupby(["Currency", "Bag group", "Coffee type", "Process group", "Freshness", "Roaster"], as_index=False)
            .agg(**{"Coffees": ("Bean Name", "size"), "Median /250g": ("Price /250g", "median"),
                    "Median vs peers (%)": ("Vs peers (%)", "median"),
                    "Lower priced coffees": ("Value", lambda values: (values == "Lower price").sum()),
                    "Preference matches": ("Preference score", lambda values: (values > 0).sum())})
            .sort_values(["Currency", "Bag group", "Coffee type", "Process group", "Median vs peers (%)", "Median /250g"]))


def identity_registry(roasters=None):
    if roasters is not None:
        return roasters
    path = CONFIG / 'roasters.json'
    return json.loads(path.read_text()) if path.exists() else []


def read_snapshot(path, roasters=None):
    raw = pd.read_csv(path, dtype={"Product ID": str, "Variant ID": str})
    return rename_inventory(raw, name_aliases(identity_registry(roasters)))


def prior_inventory(directory, current=None, *, roasters=None):
    """Use each roaster's latest successful check, skipping failures in recent runs."""
    registry = identity_registry(roasters)
    aliases = name_aliases(registry)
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
        successful = {aliases.get(s["roaster"], s["roaster"]) for s in statuses if s["status"] == "ok"} - found
        if not successful:
            continue
        df = read_snapshot(path, registry)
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


def timing_text(row):
    def value(key):
        return row.get(key, "") or "Not disclosed"
    checked = row.get("Fetched At", "") or "Unknown"
    age = row.get("Catalog age (days)")
    age_text = f" ({age:.1f}d ago)" if pd.notna(age) else ""
    parts = [f"Catalog checked: {checked}{age_text} — {row.get('Freshness', '')}",
             f"Page: {row.get('Page status') or 'Not checked'}; checked: {row.get('Page Checked At') or 'Unknown'}",
             f"Listing published: {value('Published At')}; updated: {value('Updated At')}",
             f"Harvest: {value('Harvest')}; roast date (as listed): {value('Roast date')}",
             f"Rest: {value('Rest guidance')}"]
    if row.get("Variant"):
        parts.append(f"Selected offer: {row['Variant']}")
    if row.get("Rested listing") == "Yes":
        parts.append("Sold as rested; batch age unverified")
    if row.get("Roast schedule"):
        parts.append(f"Schedule (as listed): {row['Roast schedule']}")
    return " · ".join(parts)


def report_markdown(feed, summary, statuses, preferences, gone, source, max_age_days=7):
    lines = ["# Weekly coffee feed", "", f"Generated: {datetime.now(timezone.utc).isoformat()}",
             f"Source: `{source.name}`", "", f"Preferences: {', '.join(preferences) or '(none)'}", "",
             "Available coffees only. Prices exclude shipping, tax, subscriptions and discounts. "
             "250g prices are equivalents; check the actual bag size. USD and CAD are compared separately.", "",
             "**Value method:** compare against other roasters in the same currency, size band, decaf status and declared coffee type. "
             "Blends, field blends, single-origin lots and unknown types stay separate. Prefer variety + process, then variety, "
             "then process, then a shared preference, then the same coffee type in the size band. "
             "Each benchmark needs at least 3 coffees from 2 other roasters; broader fallbacks disclose what is uncontrolled. "
             "The benchmark is the median of each other roaster's median price. Negative percentages are cheaper. "
             "±15% marks lower/higher prices; this measures price, not quality or identical lots.", "",
             f"**Dates:** catalog checks older than {max_age_days:g} days, unknown checks and future checks receive no price rating "
             "and cannot influence peers. A recent catalog/page check confirms retrieval, not bean freshness. "
             "Listing updates may reflect inventory changes. Harvest is the green crop date, never the roast date. "
             "Roast dates and rest advice are reproduced only when disclosed; omitted years remain omitted. "
             "Schedules are statements from the page, not a promised batch date. ‘Rested’ does not verify age. "
             "Not disclosed / Not checked means freshness could not be established. Offline regeneration retains original check dates.", "",
             "**Metadata coverage:** " + "; ".join(f"{label}: {feed[key].ne('').sum()}/{len(feed)}" for key, label in
                 [("Variety", "variety"), ("Process", "process"), ("Harvest", "harvest"), ("Roast date", "roast date as listed"), ("Rest guidance", "rest advice")]) + ".", "",
             "## Source coverage", ""]
    for status in statuses:
        detail = f"{status.get('variants', 0)} variants" if status["status"] == "ok" else f"FAILED — {status.get('error', '')}"
        if status["status"] == "ok" and "available" in status:
            detail += f", {status['available']} in stock"
        if status.get("checked_at"):
            detail += f"; checked {status['checked_at']}"
        if "pages_checked" in status:
            detail += f"; {status['pages_checked']} product pages checked, {status.get('pages_failed', 0)} failed"
        lines.append(f"- {cell(status['roaster'])}: {cell(detail)}")
    lines += ["", "Failed sources are excluded, not treated as sold out. First checks establish a baseline; "
              "subsequent checks report changes since that roaster's last successful fetch.", "", "## Roaster comparison", "",
              "Medians are split by coffee type, process and check freshness; varieties and lots can still differ within each row. Stale rows show historical snapshot prices.", "",
              "| Currency | Size | Type | Process | Freshness | Roaster | Coffees | Median /250g | Median vs peers | Lower priced |", "|---|---|---|---|---|---|---:|---:|---:|---:|"]
    for _, row in summary.iterrows():
        relative = f"{row['Median vs peers (%)']:+.0f}%" if pd.notna(row["Median vs peers (%)"]) else "—"
        lines.append(f"| {row['Currency']} | {row['Bag group']} | {cell(row['Coffee type'])} | {cell(row['Process group'])} | {cell(row['Freshness'])} | {cell(row['Roaster'])} | {row['Coffees']} | {row['Median /250g']:.2f} | {relative} | {row['Lower priced coffees']} |")
    for title, subset in [("Your preference matches", feed[feed["Preference score"] > 0]),
                          ("Other available coffees", feed[feed["Preference score"] == 0])]:
        lines += ["", f"## {title}", "", "| Roaster / coffee | Coffee details | Dates / rest | Match | Change | Bag price | Per 250g | Vs peers | Comparison (coffees / roasters) |", "|---|---|---|---|---|---:|---:|---:|---|"]
        if subset.empty:
            lines.append("| No coffees found | | | | | | | | |")
        for _, row in subset.iterrows():
            relative = f"{row['Vs peers (%)']:+.0f}% · {row['Value']}" if pd.notna(row["Vs peers (%)"]) else row["Value"]
            name = cell(f"{row['Roaster']} — {row['Bean Name']}").replace("[", "\\[").replace("]", "\\]")
            details = " · ".join([row["Coffee type"]] + [f"{key}: {row[key] or 'Not disclosed'}" for key in
                                 ["Variety", "Process", "Origin"]] + [f"{key}: {row[key]}" for key in
                                 ["Region", "Producer", "Farm", "Elevation", "Roast level", "Notes"] if row[key]])
            lines.append(f"| [{name}](<{row['URL']}>) | {cell(details)} | {cell(timing_text(row))} | {cell(row['Matched preferences'])} | {cell(row['Change'])} | {row['Price ($)']:.2f} {row['Currency']} / {row['Weight (g)']:g}g | {row['Price /250g']:.2f} {row['Currency']} | {relative} | {cell(row['Comparison'])} ({row['Peer coffees']} / {row['Peer roasters']}) |")
    if not gone.empty:
        lines += ["", "## No longer available since last successful check", ""]
        for _, row in gone.iterrows():
            lines.append(f"- {cell(row['Roaster'])} — {cell(row['Bean Name'])} ({cell(row.get('Variant', ''))})")
    return "\n".join(lines) + "\n"


def write_reports(raw, statuses, preferences, previous, source, output, bag_group, max_age_days=7):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    feed = rank_coffees(raw, preferences, bag_group, max_age_days=max_age_days)
    feed, gone = add_changes(feed, raw, previous)
    summary = roaster_summary(feed)
    stamp = source.stem.removeprefix("raw_data_")
    # Preserve past reports alongside convenient latest files.
    markdown = report_markdown(feed, summary, statuses, preferences, gone, source, max_age_days=max_age_days)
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
    print("Metadata: " + "; ".join(f"{label} {feed[key].ne('').sum()}/{len(feed)}" for key, label in
          [("Variety", "variety"), ("Process", "process"), ("Roast date", "roast date as listed"), ("Rest guidance", "rest advice")]))
    print(f"Feed: {output / 'latest.md'}")
    return feed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prefs", type=Path, default=CONFIG / "pref.txt")
    parser.add_argument("--roasters", type=Path, default=CONFIG / "roasters.json")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "reports")
    parser.add_argument("--from-csv", type=Path, help="Regenerate a feed offline from a snapshot")
    parser.add_argument("--previous", type=Path, help="Explicit baseline (otherwise latest successful check per roaster)")
    parser.add_argument("--bag-group", choices=["standard", "retail", "small", "bulk", "all"], default="standard")
    parser.add_argument("--no-details", action="store_true", help="Skip product-page checks; use catalog metadata only")
    parser.add_argument('--workers', type=int, choices=range(1, 17), default=8, metavar='1..16')
    parser.add_argument('--roaster-timeout', type=float, default=180, help='Per-roaster request budget in seconds (default: 180)')
    parser.add_argument("--max-age-days", type=float, default=7, help="Maximum catalog age eligible for price ratings (default: 7)")
    parser.add_argument("--site-dir", type=Path, default=DEFAULT_SITE, help="Static coffee page directory")
    parser.add_argument("--no-site", action="store_true", help="Write comparison exports without updating the site")
    parser.add_argument("--notify", action="store_true", help="Submit a shared change summary to the Google Group using configured SMTP")
    args = parser.parse_args()
    if not 0 < args.max_age_days < float("inf"):
        parser.error("--max-age-days must be positive and finite")
    if not 0 < args.roaster_timeout < float('inf'):
        parser.error('--roaster-timeout must be positive and finite')
    preferences = read_preferences(args.prefs)
    roasters = load_roasters(args.roasters)
    previous = read_snapshot(args.previous, roasters) if args.previous else prior_inventory(args.data_dir, args.from_csv, roasters=roasters)
    if args.from_csv:
        source, raw = args.from_csv, read_snapshot(args.from_csv, roasters)
        status_path = source.with_suffix(".status.json")
        statuses = json.loads(status_path.read_text()) if status_path.exists() else [
            {"roaster": name, "status": "ok", "variants": len(group)} for name, group in raw.groupby("Roaster")]
    else:
        raw, statuses = collect(roasters, details=not args.no_details,
                                workers=args.workers, roaster_timeout=args.roaster_timeout)
        if raw.empty:
            print(json.dumps(statuses, indent=2))
            print("No catalogs fetched; existing reports were preserved.")
            return 1
        source = save_snapshot(raw, statuses, args.data_dir)
    statuses = rename_statuses(statuses, name_aliases(roasters))
    bag_group = {"standard": "Standard offers", "retail": "Retail (150–500g)", "small": "Small (≤150g)", "bulk": "Bulk (>500g)", "all": "All"}[args.bag_group]
    write_reports(raw, statuses, preferences, previous, source, args.output_dir, bag_group, max_age_days=args.max_age_days)
    payload = publish(raw, statuses, previous, roasters, source, args.output_dir,
                      site_dir=None if args.no_site else args.site_dir)
    if args.notify:
        from coffee_economics.notify import notify
        config = json.loads((args.site_dir / "config.json").read_text())
        notify(payload["summary"], args.output_dir, config.get("group_email"))
    return 2 if any(s["status"] == "failed" for s in statuses) else 0


if __name__ == "__main__":
    raise SystemExit(main())
