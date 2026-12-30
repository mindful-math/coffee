"""Export source-backed offers for the static mindful-math coffee page."""

from coffee_economics.paths import CONFIG, ROOT

from datetime import datetime, timezone
import hashlib
import json
import math
import re
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

import pandas as pd

from coffee_economics.coffee_metadata import clean_field, extract_metadata, process_group, known_varieties, disclosed_harvest
from coffee_economics.scrape import MULTIPACK, EXCLUDE_VARIANT, is_coffee, parse_weight, resolved_weight, variant_labels_by_url
from coffee_economics.normalization import places, process as normalize_process, varieties, roast_level, roaster_place, blend_status, multiple_varieties
from coffee_economics.coverage_report import coverage_records, merge_coverage
from coffee_economics.roaster_rules import corrected_metadata, variety_conflict, extracted_metadata, active_override
from coffee_economics.roaster_locations import coordinates_valid
from coffee_economics.roaster_identity import name_aliases, rename_inventory, rename_statuses
from coffee_economics.catalogue_scope import scoped_roasters, scoped_discovery
from coffee_economics.audit_catalogue import audit_issues
from coffee_economics.catalogue_data import pack_payload, unpack_payload

DEFAULT_SITE = ROOT.parent / "mindful-math" / "coffee"
FIELDS = ["roaster", "roaster_url", "coffee", "coffee_url", "date_fetched",
          "bag_price_usd", "bag_quantity_g", "price_per_250g_usd", "location", "varietal", "process",
          "currency", "bag_price", "price_per_250g", "weight_source", "coffee_type", "process_group", "shipping_weight_g",
          "bag_label", "varietals", "origin_country", "origin_countries", "origin_city", "origin_region", "origin_farm", "location_source",
          "page_status", "page_checked_at", "listing_status", "metadata_review", "roast_level", "roast_level_source", "blend",
          "roaster_location", "roaster_city", "roaster_region", "roaster_country", "roaster_latitude", "roaster_longitude", "roaster_location_accuracy",
          "roaster_location_source", "roaster_geocoding_source", "blend_kind", "blend_evidence", "multiple_varieties",
          "origin_regions", "varietal_source", "varietal_declared", "process_source", "harvest"]
# Only the requested comparison facts define a duplicate. IDs, grind options,
# page-check times and packaging evidence must not create extra price offers.
IDENTITY = [f for f in FIELDS if f not in {"date_fetched", "weight_source", "coffee_type", "process_group", "shipping_weight_g",
                                         "bag_label", "varietals", "origin_countries", "location_source", "page_status", "page_checked_at", "listing_status", "metadata_review",
                                         "roast_level_source", "roaster_latitude", "roaster_longitude", "roaster_location_accuracy", "roaster_location_source", "roaster_geocoding_source",
                                         "blend_kind", "blend_evidence", "multiple_varieties", "origin_regions", "varietal_source", "varietal_declared", "process_source", "harvest"}]


def safe_url(value):
    value = str(value or "")
    parts = urlsplit(value)
    return value if parts.scheme == "https" and parts.hostname and not parts.username else ""


def number(value):
    try:
        value = float(value)
        return round(value, 6) if math.isfinite(value) and value > 0 else None
    except (ValueError, TypeError):
        return None


@lru_cache(maxsize=4096)
def timestamp(value):
    parsed = pd.to_datetime(value, utc=True, errors="coerce")
    return parsed.value if not pd.isna(parsed) else -1


def deduplicate(records):
    newest = {}
    for row in records:
        key = tuple(row.get(field) for field in IDENTITY)
        if key not in newest or timestamp(row.get("date_fetched")) >= timestamp(newest[key].get("date_fetched")):
            newest[key] = row
    return sorted(newest.values(), key=lambda row: (row["roaster"].casefold(), row["coffee"].casefold(), row["bag_quantity_g"] or 0, row["bag_price"] or 0))


def repair_history_weights(history, observations):
    """Correct derived sizes for the exact dated bag/price, never another variant."""
    def identity(row):
        return (row.get('roaster'), row.get('coffee_url'), timestamp(row.get('date_fetched')),
                row.get('bag_label', ''), number(row.get('bag_price')), row.get('currency'))
    checked = {identity(row): row for row in observations}
    fields = ['bag_quantity_g', 'price_per_250g', 'price_per_250g_usd', 'weight_source', 'shipping_weight_g']
    for row in history:
        correction = checked.get(identity(row))
        if correction:
            row.update({field: correction.get(field) for field in fields})
        elif str(row.get('weight_source', '')).endswith('description package size'):
            # The broad historical "X kg bags" match cannot establish a retail
            # size without its original description. Keep price/date, withhold ratio.
            row.update(bag_quantity_g=None, price_per_250g=None, price_per_250g_usd=None,
                       weight_source='unknown: historical package size needs revalidation')
    return history


def table_records(raw, roasters):
    registry = {r["name"]: r for r in roasters}
    raw = rename_inventory(raw, name_aliases(roasters))
    variant_labels = variant_labels_by_url(raw)
    records = []
    for row in raw.fillna("").to_dict("records"):
        settings = registry.get(row.get('Roaster'), {})
        if settings.get('enabled') is False:
            continue
        if settings.get('public_variant_selector') and row.get('Listing status') != 'Public purchase option':
            continue
        if str(row.get("Available", "")).lower() not in {"true", "1", "1.0", "yes"}:
            continue
        if registry.get(row.get('Roaster'),{}).get('current_product_selector') and row.get('Listing status') != 'Current collection':
            continue
        if row.get('Listing status') in ['Archived','Not in current collection','Unavailable page','Redirected listing']:
            continue
        if str(row.get('Page status','')).startswith(('Excluded:', 'Failed: Product page redirected')):
            continue
        if re.match(r'^Failed: (?:404|410)\b',str(row.get('Page status',''))):
            continue
        if re.search(r'/(?:pages|collections)/(?:coffee-)?archiv(?:e|ed)(?:/|$)',str(row.get('URL','')),re.I):
            continue
        if not is_coffee({"title": row.get("Bean Name", ""), "body_html": row.get("Description", ""),
                          'product_type':row.get('Product type', ''), "tags":row.get('Tags','')}, trusted_collection=True):
            continue
        if MULTIPACK.search(str(row.get("Variant", ""))) or EXCLUDE_VARIANT.search(str(row.get('Variant', ''))):
            continue
        row = extracted_metadata(row)
        declared_varietals = varieties(row.get('Variety', ''))
        correction = active_override(row, registry.get(row.get('Roaster'), {}))
        row = corrected_metadata(row, registry.get(row.get('Roaster'), {}))
        resolved, weight_source = resolved_weight(row, variant_labels.get(row.get('URL'), ()))
        row['Weight source'] = weight_source
        price, weight = number(row.get("Price ($)")), number(resolved)
        labeled_weight = parse_weight(row.get('Variant', '')) or parse_weight(row.get('Bean Name', ''))
        if labeled_weight and row.get('Weight source') in {'unknown', 'Shopify grams', ''}:
            weight = round(labeled_weight, 3)
            row['Weight source'] = 'variant label' if parse_weight(row.get('Variant', '')) else 'product title'
        shipping_weight = weight if row.get("Weight source") == "Shopify grams" else None
        if shipping_weight:
            weight = None  # Shipping weight is not verified net coffee quantity.
        if price is None:
            continue
        url = safe_url(row.get("URL"))
        base = urlsplit(url)
        roaster_url = safe_url(registry.get(row.get("Roaster"), {}).get("url")) or (f"{base.scheme}://{base.netloc}" if url else "")
        currency = str(row.get("Currency", "")).upper() or "Unknown"
        normalized = round(price / weight * 250, 6) if weight else None
        cleared_fields = {field for field, value in correction['fields'].items() if not value} if correction else ()
        location = places(row, cleared_fields=cleared_fields)
        varietals, process = varieties(row.get("Variety", "")), normalize_process(row.get("Process", ""))
        if not varietals or not process:
            explicit = extract_metadata(title=row.get('Bean Name',''), tags=row.get('Tags',''))
            varietals = varietals or varieties(explicit['Variety'])
            process = process or normalize_process(explicit['Process'])
        metadata_review = ''
        varietal_source = 'Declared variety' if declared_varietals else 'Product name / tags' if varietals else ''
        if correction and 'Variety' in correction['fields']:
            varietal_source = f'Reviewed correction: {correction["source_url"]}'
            if correction.get('note'):
                varietal_source += f' — {correction["note"]}'
        elif variety_conflict(row):
            varietals = varieties(', '.join(known_varieties(row.get('Bean Name', ''))))
            varietal_source = 'Product name (conflicting variety field)'
            metadata_review = f'Product name: {", ".join(varietals)}. Declared variety: {", ".join(declared_varietals)}. Using the product name for filtering; source needs review.'
        record = dict(zip(FIELDS[:18], [
            str(row.get("Roaster", "")), roaster_url, str(row.get("Bean Name", "")), url,
            str(row.get("Fetched At", "")), price if currency == "USD" else None, weight,
            normalized if currency == "USD" else None, location['location'],
            ', '.join(varietals), process, currency, price, normalized,
            str(row.get("Weight source", "")), str(row.get("Coffee type", "")), process_group(process), shipping_weight,
        ]))
        record.update(location, varietals=varietals, bag_label=str(row.get("Variant", "")),
                      harvest=disclosed_harvest(row.get("Harvest", "")))
        record.update(varietal_source=varietal_source, varietal_declared=', '.join(declared_varietals), process_source=str(row.get('Process','')))
        record.update(page_status=str(row.get('Page status','Not checked')),
                      page_checked_at=str(row.get('Page Checked At','')), listing_status=str(row.get('Listing status','Catalog only')),
                      metadata_review=metadata_review)
        source = registry.get(row.get('Roaster'), {})
        city, region, country = source.get('city') or row.get('Roaster city', ''), source.get('state') or row.get('State', ''), source.get('country') or row.get('Country', '')
        city, region, country = roaster_place(city, region, country)
        latitude, longitude = source.get('latitude'), source.get('longitude')
        has_coordinates = coordinates_valid(latitude, longitude)
        level = row.get('Roast level', '')
        if not level:
            level = extract_metadata(title=row.get('Bean Name', ''), tags=row.get('Tags', ''))['Roast level']
        blend, blend_kind, blend_evidence = blend_status(row)
        record.update(roast_level=roast_level(level), roast_level_source=level,
                      blend=blend, blend_kind=blend_kind, blend_evidence=blend_evidence, multiple_varieties=multiple_varieties(varietals),
                      roaster_location=', '.join(dict.fromkeys(filter(None, [city, region, country]))),
                      roaster_city=city, roaster_region=region, roaster_country=country,
                      roaster_latitude=float(latitude) if has_coordinates else None,
                      roaster_longitude=float(longitude) if has_coordinates else None,
                      roaster_location_accuracy=source.get('location_accuracy', '') if has_coordinates else '',
                      roaster_location_source=source.get('location_source', ''), roaster_geocoding_source=source.get('geocoding_source', ''))
        records.append(record)
    return deduplicate(records)


def current_inventory(raw, previous, statuses):
    """Replace whole successful catalogs, retaining dated records for failed stores."""
    successful = {s["roaster"] for s in statuses if s["status"] == "ok"}
    if not successful:
        successful = set(raw.get("Roaster", []))
    retained = previous[~previous["Roaster"].isin(successful)] if not previous.empty else previous
    return pd.concat([retained, raw], ignore_index=True)


def change_summary(records, previous, source):
    old_coffees = {(r["roaster"], r["coffee_url"] or r["coffee"]) for r in previous}
    new, seen = [], set()
    for row in records:
        key = (row["roaster"], row["coffee_url"] or row["coffee"])
        if key not in old_coffees and key not in seen:
            new.append({k: row[k] for k in ["roaster", "coffee", "coffee_url", "location", "varietal", "process"]})
            seen.add(key)
    # An initial refresh establishes a baseline rather than claiming every coffee is new.
    if not previous:
        new = []
    price_key = lambda r: (r["roaster"], r["coffee_url"] or r["coffee"], r["bag_quantity_g"], r["currency"])
    prices = {}
    for row in previous:
        prices.setdefault(price_key(row), set()).add(row["bag_price"])
    changed = sum(price_key(r) in prices and r["bag_price"] not in prices[price_key(r)] for r in records)
    title = (f"{len(new)} new coffees; {changed} bag price changes" if previous else "Coffee table baseline")
    dates = [r["date_fetched"] for r in records if timestamp(r["date_fetched"]) >= 0]
    fetched = max(dates, key=timestamp) if dates else ""
    event_id = hashlib.sha256((Path(source).name + fetched).encode()).hexdigest()[:20]
    return {"id": event_id, "date_fetched": fetched, "title": title, "new_coffees": new,
            "price_changes": changed, "baseline": not previous}


def newsletter(summary):
    lines = ["# Coffee table update", "", summary["title"], "", f"Latest catalog fetch: {summary['date_fetched'] or 'Unknown'}", ""]
    for row in summary["new_coffees"]:
        details = "; ".join(row[k] for k in ["varietal", "process", "location"] if row[k])
        line = f"- {row['roaster']} — {row['coffee']}" + (f": {details}" if details else "")
        lines.append(line.rstrip() + f"\n  {row['coffee_url']}")
    if not summary["new_coffees"]:
        lines.append("No newly listed coffees identified in this comparison.")
    lines += ["", "Summaries use disclosed catalog metadata. Shipping and taxes are excluded.",
              "Compare and filter coffees: " + summary.get("table_url", "https://mindful-math.github.io/coffee/")]
    return "\n".join(lines) + "\n"


def write_feed(updates, directory, site_url):
    # The configured canonical URL also makes this work on custom domains/subpaths.
    ns = "http://www.w3.org/2005/Atom"
    ET.register_namespace("", ns)
    tag = lambda name: f"{{{ns}}}{name}"
    feed = ET.Element(tag("feed"))
    ET.SubElement(feed, tag("id")).text = site_url
    ET.SubElement(feed, tag("title")).text = "Coffee prices · ikigai"
    ET.SubElement(feed, tag("link"), href=site_url)
    ET.SubElement(feed, tag("link"), href=site_url + "feed.xml", rel="self")
    ET.SubElement(ET.SubElement(feed, tag("author")), tag("name")).text = "mindful-math"
    ET.SubElement(feed, tag("updated")).text = (updates[0]["date_fetched"] if updates else "") or "1970-01-01T00:00:00Z"
    for update in updates:
        entry = ET.SubElement(feed, tag("entry"))
        ET.SubElement(entry, tag("id")).text = f"urn:coffee-update:{update['id']}"
        ET.SubElement(entry, tag("title")).text = update["title"]
        ET.SubElement(entry, tag("updated")).text = update["date_fetched"] or "1970-01-01T00:00:00Z"
        ET.SubElement(entry, tag("link"), href=site_url)
        ET.SubElement(entry, tag("content"), type="text").text = newsletter(update)
    (directory / "feed.xml").write_bytes(ET.tostring(feed, encoding="utf-8", xml_declaration=True))


def publish(raw, statuses, previous, roasters, source, output, site_dir=DEFAULT_SITE, *, discovery=None, metadata_only=False):
    config, site_url = {}, "https://mindful-math.github.io/coffee/"
    if site_dir is not None:
        site_dir = Path(site_dir)
        if not (site_dir / "index.html").exists():
            raise ValueError(f"Coffee page not found: {site_dir / 'index.html'}; use --no-site for reports only")
        config = json.loads((site_dir / "config.json").read_text())
        site_url = safe_url(config.get("site_url"))
        if not site_url or not site_url.endswith("/"):
            raise ValueError("config.json site_url must be an HTTPS URL ending in /")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    aliases = name_aliases(roasters)
    raw, previous = rename_inventory(raw, aliases), rename_inventory(previous, aliases)
    statuses = rename_statuses(statuses, aliases)
    countries = set(config.get('roaster_countries', []))
    all_roasters = roasters
    if countries:
        roasters = scoped_roasters(roasters, countries)
        allowed = {r['name'] for r in roasters}
        raw = raw[raw['Roaster'].isin(allowed)] if not raw.empty else raw
        previous = previous[previous['Roaster'].isin(allowed)] if not previous.empty else previous
        statuses = [s for s in statuses if s['roaster'] in allowed]
    inventory = current_inventory(raw, previous, statuses)
    records = table_records(inventory, roasters)
    issues = audit_issues(records, countries)
    if issues:
        sample = '; '.join(f"{r['field']}: {r['value']} ({r['example_roaster']}: {r['example_coffee_url']})" for r in issues[:5])
        raise ValueError(f'Catalogue facet audit failed ({len(issues)} values): {sample}')
    if discovery is None:
        discovery_path = CONFIG / 'roaster_candidates.json'
        discovery = json.loads(discovery_path.read_text()) if discovery_path.exists() else []
    discovery = scoped_discovery(discovery, all_roasters, countries)
    coverage = merge_coverage(coverage_records(inventory,records,roasters), discovery, statuses)
    facet_aliases = {}
    if site_dir is not None and (site_dir / 'data.json').exists():
        old_payload = unpack_payload(json.loads((site_dir / 'data.json').read_text()))
        facet_aliases = old_payload.get('facet_aliases', {})
        cultivar_aliases = facet_aliases.setdefault('varietal', {})
        for old in list(cultivar_aliases):
            canonical = varieties(old)
            if canonical:
                cultivar_aliases[old] = canonical
        farm_aliases = facet_aliases.setdefault('origin_farm', {})
        current_farms = {r['coffee_url']:r['origin_farm'] for r in records}
        for old in old_payload.get('offers', []):
            for value in old.get('varietals', []):
                canonical = varieties(value)
                if canonical and canonical != [value]:
                    cultivar_aliases[value] = canonical
            old_farm, new_farm = old.get('origin_farm'), current_farms.get(old.get('coffee_url'))
            if old_farm and new_farm and old_farm != new_farm:
                farm_aliases[old_farm] = [new_farm]
    if site_dir is not None and (site_dir / 'data.json').exists():
        current_places = {r['name']:roaster_place(r.get('city',''),r.get('state',''),r.get('country','')) for r in roasters}
        for old in old_payload.get('offers', []):
            place = current_places.get(aliases.get(old['roaster'],old['roaster']))
            if place:
                for field,new in zip(['roaster_city','roaster_region','roaster_country'],place):
                    previous_value = old.get(field) or 'Unknown'
                    if new and previous_value != new:
                        facet_aliases.setdefault(field, {})[previous_value] = [new]
            old_process = old.get('process','')
            new_process = normalize_process(old_process)
            if old_process and old_process != new_process:
                facet_aliases.setdefault('process', {})[old_process] = [new_process] if new_process else []
    if aliases:
        facet_aliases.setdefault('roaster', {}).update({old:[new] for old,new in aliases.items()})
    pd.DataFrame(coverage).convert_dtypes().to_csv(output / 'coverage.csv',index=False)
    previous_records = table_records(previous, roasters)
    history_path = output / "table_history.csv"
    history = pd.read_csv(history_path, keep_default_na=False).to_dict("records") if history_path.exists() else []
    registry = {r['name']:r for r in roasters}
    if countries:
        history = [row for row in history if aliases.get(row.get('roaster'), row.get('roaster')) in registry]
    for row in history:
        if row.get('roaster') in aliases:
            row['roaster'] = aliases[row['roaster']]
            row['roaster_url'] = registry[row['roaster']]['url']
    same_fetch = {(r['roaster'], r['coffee_url'], r['date_fetched']):r for r in records}
    for row in history:
        corrected = same_fetch.get((row.get('roaster'), row.get('coffee_url'), row.get('date_fetched')))
        if corrected:
            # Correct derived facets for the same retained source observation.
            # Prices, quantities and older observations remain their own facts.
            row.update({key:corrected.get(key, '') for key in ['varietal','varietals','varietal_source','varietal_declared','metadata_review',
                       'process','location','origin_country','origin_countries','origin_city','origin_region','origin_regions','origin_farm','location_source',
                       'blend','blend_kind','blend_evidence','multiple_varieties','process_source','harvest']})
    if history and 'bag_label' not in history[0]:
        # Old exports dropped variant labels, so case packs cannot be repaired
        # from that CSV alone. Rebuild from the retained source snapshots.
        snapshots = []
        for path in sorted(Path(source).parent.glob('raw_data_*.csv')):
            status_path = path.with_suffix('.status.json')
            if not status_path.exists():
                continue
            successful = {s['roaster'] for s in json.loads(status_path.read_text()) if s['status'] == 'ok'}
            frame = pd.read_csv(path, dtype={'Product ID': str, 'Variant ID': str})
            snapshots.extend(table_records(frame[frame['Roaster'].isin(successful)], roasters))
        if snapshots:
            history = snapshots
    # Public-form-only stores cannot retain private feed-only variants in exports.
    scoped_labels = {}
    for row in records:
        if registry.get(row['roaster'], {}).get('public_variant_selector'):
            scoped_labels.setdefault(row['roaster'], set()).add((row['coffee_url'], row.get('bag_label', '')))
    history = [row for row in history if not registry.get(row.get('roaster'), {}).get('public_variant_selector')
               or (row.get('coffee_url'), row.get('bag_label', '')) in scoped_labels.get(row.get('roaster'), set())]
    history = [row for row in history if not MULTIPACK.search(str(row.get('bag_label', '')))
               and not EXCLUDE_VARIANT.search(str(row.get('bag_label', '')))]
    history = repair_history_weights(history, previous_records + records)
    for row in history:
        city, region, country = roaster_place(row.get('roaster_city',''),row.get('roaster_region',''),row.get('roaster_country',''))
        if not country and row.get('roaster') in registry:
            country = roaster_place('', '', registry[row['roaster']].get('country',''))[2]
        row.update(roaster_city=city,roaster_region=region,roaster_country=country)
        for field in ["bag_price_usd", "bag_quantity_g", "price_per_250g_usd", "bag_price", "price_per_250g", "shipping_weight_g"]:
            row[field] = number(row.get(field))
        row['varietals'] = varieties(row.get('varietal', ''))
        row['varietal'] = ', '.join(row['varietals'])
        row['harvest'] = disclosed_harvest(row.get('harvest', ''))
        row['process'] = normalize_process(row.get('process', ''))
        row['process_group'] = process_group(row['process'])
        row['roast_level'] = roast_level(row.get('roast_level_source') or row.get('roast_level', ''))
        for field in ['origin_country', 'origin_city', 'origin_region', 'origin_farm', 'location_source', 'bag_label']:
            row.setdefault(field, '')
        if not isinstance(row.get('origin_countries'), list):
            try:
                row['origin_countries'] = json.loads(row.get('origin_countries') or '[]')
            except (ValueError, TypeError):
                row['origin_countries'] = []
        if not isinstance(row.get('origin_regions'), list):
            try:
                row['origin_regions'] = json.loads(row.get('origin_regions') or '[]')
            except (ValueError, TypeError):
                row['origin_regions'] = []
    def csv(records, path):
        frame = pd.DataFrame(records, columns=FIELDS)
        for field in ['varietals', 'origin_countries', 'origin_regions']:
            frame[field] = frame[field].map(lambda value: json.dumps(value, ensure_ascii=False))
        frame.to_csv(path, index=False)
    csv(deduplicate(history + records), history_path)
    csv(records, output / 'table.csv')
    summary = change_summary(records, previous_records, source)
    if metadata_only and site_dir is not None and (site_dir/'data.json').exists():
        # Metadata repairs update an existing event; they are not a new stock/price observation.
        summary = dict(old_payload.get('summary', summary))
        current = {(r['roaster'],r['coffee_url']):r for r in records}
        retained = []
        for coffee in summary.get('new_coffees', []):
            row = current.get((aliases.get(coffee['roaster'],coffee['roaster']),coffee['coffee_url']))
            if row:
                retained.append({key:row[key] for key in ['roaster','coffee','coffee_url','location','varietal','process']})
        summary['new_coffees'] = retained
        dates = [r['date_fetched'] for r in records if timestamp(r['date_fetched'])>=0]
        summary['date_fetched'] = max(dates,key=timestamp) if dates else ''
        summary['title'] = 'Coffee table baseline' if summary.get('baseline') else f"{len(retained)} new coffees; {summary.get('price_changes',0)} bag price changes"
    summary["table_url"] = site_url
    (output / "newsletter.md").write_text(newsletter(summary), encoding="utf-8")
    if config.get("group_email"):
        from coffee_economics.notify import draft
        (output / "newsletter.eml").write_bytes(draft(summary, config["group_email"]).as_bytes())
    payload = {"schema_version": 3, "generated_at": datetime.now(timezone.utc).isoformat(), "source": Path(source).name,
               "statuses": statuses, "summary": summary, "coverage":coverage, "discovery":discovery, "facet_aliases":facet_aliases, "offers": records}
    (output / "table.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if site_dir is not None:
        updates_path = site_dir / "updates.json"
        updates = json.loads(updates_path.read_text()) if updates_path.exists() else []
        for update in updates:
            if countries:
                update['new_coffees'] = [r for r in update.get('new_coffees',[]) if aliases.get(r['roaster'],r['roaster']) in registry]
            for coffee in update.get('new_coffees', []):
                coffee['roaster'] = aliases.get(coffee['roaster'], coffee['roaster'])
                coffee['varietal'] = ', '.join(varieties(coffee.get('varietal','')))
                coffee['process'] = normalize_process(coffee.get('process',''))
        if metadata_only:
            updates = [summary if u['id']==summary['id'] else u for u in updates]
        if summary["baseline"] or summary["new_coffees"] or summary["price_changes"]:
            updates = [summary] + [u for u in updates if u["id"] != summary["id"]]
        updates = updates[:30]
        (site_dir / "data.json").write_text(json.dumps(pack_payload(payload), ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        (site_dir / "table.csv").write_bytes((output / "table.csv").read_bytes())
        (site_dir / 'coverage.csv').write_bytes((output / 'coverage.csv').read_bytes())
        updates_path.write_text(json.dumps(updates, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        write_feed(updates, site_dir, site_url)
        print(f"Updated local coffee site: {len(records)} distinct available bag offers in {site_dir}")
        print("Commit and deploy the site repository to update the live website.")
    return payload
