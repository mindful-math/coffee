"""Test and import public Shopify, Squarespace, Square Online and WooCommerce coffee catalogs."""

from coffee_economics.paths import CONFIG, ROOT

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import pandas as pd
import requests

from coffee_economics.publish import DEFAULT_SITE, current_inventory, publish, table_records
from coffee_economics.scrape import fetch_roaster, make_session, save_snapshot
from coffee_economics.weekly import prior_inventory, read_preferences, write_reports
from coffee_economics.storefronts import discover
from coffee_economics.roaster_rules import review_issues, validate_overrides
from coffee_economics.roaster_locations import refresh as refresh_location
from coffee_economics.roaster_identity import website_domains
from coffee_economics.catalogue_scope import countries_for_site
from coffee_economics.normalization import roaster_place


def host(url):
    return (urlsplit(url).hostname or "").lower().removeprefix("www.")


class UnusableCatalog(ValueError):
    def __init__(self, roaster, raw):
        super().__init__('No available coffees with a usable price and bag size; registry and table were preserved')
        self.roaster, self.raw = roaster, raw


def probe(url, registry, name=None, details=True):
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise ValueError("Use a public HTTPS storefront or coffee collection URL")
    if parts.path.startswith('/products/') or '/p/' in parts.path:
        raise ValueError("Use the storefront or shop collection URL, not a single product")
    url = urlunsplit((parts.scheme, parts.netloc, parts.path.rstrip("/"), "", ""))
    existing = next((r for r in registry if host(url) in website_domains(r)), None)
    if existing and existing.get('enabled') is False and existing.get('excluded_reason'):
        raise ValueError(existing['excluded_reason'])
    with make_session() as session:
        roaster = dict(existing) if existing else discover(url, session, name)
        if not existing and any(r["name"] == roaster["name"] for r in registry):
            raise ValueError("Another store already uses this name; supply --name")
        # Reuse configured coffee-only collections when testing an existing store.
        rows = fetch_roaster(roaster, session, details=details)
    raw = pd.DataFrame(rows)
    if not roaster.get('city') and 'Roaster city' in raw and not raw.empty:
        roaster['city'] = str(raw.iloc[0]['Roaster city'])
    usable = [r for r in table_records(raw, [roaster]) if r["bag_quantity_g"]]
    if not usable:
        raise UnusableCatalog(roaster, raw)
    return roaster, raw, existing is None


def write_review(output, url, roaster=None, raw=None, error=None, detailed=False):
    directory = output / 'tests' / (host(url) or 'invalid-url')
    directory.mkdir(parents=True, exist_ok=True)
    records = table_records(raw, [roaster]) if roaster else []
    issues = review_issues(raw, roaster) if roaster else []
    result = {'url': url, 'status': 'failed' if error else 'ok', 'error': error,
              'checked_at': str(raw.iloc[0]['Fetched At']) if raw is not None and not raw.empty else datetime.now(timezone.utc).isoformat(),
              'roaster': roaster, 'offers': len(records), 'issues': issues}
    (directory / 'result.json').write_text(json.dumps(result, indent=2, ensure_ascii=False) + '\n')
    lines = [f'# Test: {url}', '', f'Status: {result["status"]}', '']
    if error:
        lines += [error, '']
    else:
        lines += [f'{len(raw)} source variants; {len(records)} available comparison offers.', '',
                  '## Review findings', '']
        lines += [f'- [{item["coffee"]}]({item["url"]}): {item["issue"]}' for item in issues] or ['No automated warnings. This does not certify source accuracy.']
    if detailed and roaster:
        raw.to_csv(directory / 'raw.csv', index=False)
        pd.DataFrame(records).to_csv(directory / 'normalized.csv', index=False)
        lines += ['', '## Agent-assisted review', '',
                  'Read raw.csv, normalized.csv and result.json. Verify warnings against the linked live product pages. '
                  'Check every bag size, price, stock, currency and metadata label. Preserve fetch timestamps and source evidence. '
                  'Fix a parser with a regression test when extraction is wrong. If the source itself is inconsistent, '
                  'record uncertainty or use a source-backed metadata override; never infer prices, quantities, origins or cultivars. '
                  'Rerun ./coffee test URL --check-only --review after a fix, inspect the diff, then ./coffee test URL to import. '
                  'Do not commit, publish or send emails as part of review.']
    (directory / 'review.md').write_text('\n'.join(lines) + '\n')
    return result, directory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", nargs='*', help='One or more public storefront/shop URLs')
    parser.add_argument('--file', type=Path, help='Text file with one URL per line (# comments allowed)')
    parser.add_argument("--name", help="Override the discovered name for a new store")
    parser.add_argument('--check-only', action='store_true', help='Write diagnostics without changing registry, snapshots or site')
    parser.add_argument('--review', action='store_true', help='Also save raw/normalized CSV and an agent-assisted review packet')
    parser.add_argument('--overrides', type=Path, help='Source-backed metadata overrides JSON for one existing store')
    parser.add_argument("--roasters", type=Path, default=CONFIG / "roasters.json")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "reports")
    parser.add_argument("--site-dir", type=Path, default=DEFAULT_SITE)
    parser.add_argument("--no-site", action="store_true")
    parser.add_argument("--no-details", action="store_true")
    args = parser.parse_args()
    urls = args.url[:]
    if args.file:
        urls += [line.split('#', 1)[0].strip() for line in args.file.read_text().splitlines()]
    urls = list(dict.fromkeys(url for url in urls if url))
    if not urls:
        parser.error('Supply at least one URL or --file')
    if (args.name or args.overrides) and len(urls) != 1:
        parser.error('--name and --overrides require exactly one URL')
    registry = json.loads(args.roasters.read_text())
    if args.overrides:
        overrides = validate_overrides(json.loads(args.overrides.read_text()))
        existing = next((r for r in registry if host(r['url']) == host(urls[0])), None)
        if not existing:
            parser.error('Import the store first, then apply reviewed metadata overrides')
        registry = [dict(r, metadata_overrides={**r.get('metadata_overrides', {}), **overrides})
                    if r is existing else r for r in registry]
    updated_registry = list(registry)
    frames, statuses, results, failed = [], [], [], False
    for url in urls:
        print(f'Testing {url}…', flush=True)
        try:
            roaster, raw, is_new = probe(url, updated_registry, args.name, not args.no_details)
            countries = countries_for_site(args.site_dir) if not args.no_site else set()
            country = roaster_place('', '', roaster.get('country',''))[2]
            if countries and country and country not in countries:
                raise ValueError(f'Outside the catalogue country scope: {country}')
            if roaster.get('city'):
                roaster = refresh_location(roaster)
        except (requests.RequestException, ValueError, TypeError, KeyError) as error:
            failed = True
            result, directory = write_review(args.output_dir, url, getattr(error, 'roaster', None),
                                             getattr(error, 'raw', None), error=str(error), detailed=args.review)
            results.append(result)
            print(f'  Not imported: {error}\n  Review: {directory / "review.md"}', flush=True)
            continue
        result, directory = write_review(args.output_dir, url, roaster, raw, detailed=args.review)
        results.append(result)
        print(f'  {roaster["name"]}: {result["offers"]} offers; {len(result["issues"])} review warnings. '
              f'{"New store" if is_new else "Existing store"}. Review: {directory / "review.md"}', flush=True)
        roaster.pop('enabled', None)
        updated_registry = updated_registry + [roaster] if is_new else [
            roaster if host(r['url']) == host(roaster['url']) else r for r in updated_registry]
        frames = [frame for frame in frames if not frame['Roaster'].eq(roaster['name']).all()]
        frames.append(raw)
        statuses = [status for status in statuses if status['roaster'] != roaster['name']]
        statuses.append({'roaster': roaster['name'], 'status': 'ok', 'variants': len(raw),
                         'currency': raw.iloc[0]['Currency'], 'checked_at': raw.iloc[0]['Fetched At']})
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / 'test-results.json').write_text(json.dumps(results, indent=2, ensure_ascii=False) + '\n')
    if args.check_only:
        print('Check only: registry, snapshots and site unchanged.')
        return 1 if failed else 0
    if not frames:
        return 1
    raw = pd.concat(frames, ignore_index=True)
    previous = prior_inventory(args.data_dir)
    source = save_snapshot(raw, statuses, args.data_dir)
    active = [r for r in updated_registry if r.get("enabled", True)]
    # Validate and export before adding a new registry entry.
    publish(raw, statuses, previous, active, source, args.output_dir, None if args.no_site else args.site_dir)
    args.roasters.write_text(json.dumps(updated_registry, indent=2, ensure_ascii=False) + "\n")
    # Keep the original local preference feed up to date as well.
    write_reports(current_inventory(raw, previous, statuses), statuses, read_preferences(), previous,
                  source, args.output_dir, "Standard offers")
    print(f'Imported/refreshed {len(set(raw["Roaster"]))} stores. Registry and comparison table updated; no deployment or email sent.')
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
