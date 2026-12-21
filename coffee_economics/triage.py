"""Offline data triage with persistent notes and guarded, source-backed corrections."""

from coffee_economics.paths import CONFIG, ROOT

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import tempfile
from urllib.parse import urlsplit

from coffee_economics.publish import table_records
from coffee_economics.roaster_locations import coordinates_valid
from coffee_economics.roaster_rules import OVERRIDE_FIELDS, active_override, extracted_metadata, validate_overrides
from coffee_economics.weekly import prior_inventory

LOCATION_FIELDS = {'city', 'state', 'country', 'postal_code', 'latitude', 'longitude'}


def host(url):
    return (urlsplit(url).hostname or '').lower().removeprefix('www.')


def read_json(path, default):
    return json.loads(path.read_text()) if path.exists() else default


def write_json(path, value):
    """Replace one file atomically; source catalogs are never modified."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False, encoding='utf-8') as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write('\n')
        temporary = Path(handle.name)
    temporary.replace(path)


def issue(kind, roaster, url, evidence, **extra):
    observation = {'kind': kind, 'roaster': roaster, 'url': url, 'evidence': evidence, **extra}
    # Fetch dates, variant prices and offer counts do not create new issue IDs.
    identity = json.dumps([kind, roaster, url, evidence], sort_keys=True, ensure_ascii=False)
    observation['id'] = hashlib.sha256(identity.encode()).hexdigest()[:16]
    return observation


def scan(raw, registry):
    findings = []
    for roaster in registry:
        if not roaster.get('enabled', True):
            continue
        missing = [key for key in ['city', 'state', 'country'] if not roaster.get(key)]
        if missing or not coordinates_valid(roaster.get('latitude'), roaster.get('longitude')):
            evidence = {key: roaster.get(key) for key in ['city', 'state', 'country', 'latitude', 'longitude']}
            findings.append(issue('roaster_location', roaster['name'], roaster['url'], evidence,
                                  problem='Missing ' + ', '.join(missing or ['coordinates'])))
    records = table_records(raw, registry) if not raw.empty else []
    sources = {}
    for original in raw.fillna('').to_dict('records'):
        if str(original.get('Available', '')).casefold() in {'true', '1', '1.0', 'yes'}:
            row = extracted_metadata(original)
            sources.setdefault((row.get('Roaster'), row.get('URL')), row)
    products = {}
    for record in records:
        products.setdefault((record['roaster'], record['coffee_url']), []).append(record)
    by_name = {r['name']: r for r in registry}
    for key, product in products.items():
        row = product[0]
        source = sources.get(key, {})
        source_fields = {k: str(source.get(k, '')) for k in sorted(OVERRIDE_FIELDS | {'Bean Name'})}
        common = {'coffee': row['coffee'], 'source_fields': source_fields}
        if row.get('metadata_review'):
            findings.append(issue('varietal_conflict', *key,
                {'title': source_fields['Bean Name'], 'declared': source_fields['Variety'], 'displayed': row['varietal']},
                problem=row['metadata_review'], **common))
        stale = by_name.get(row['roaster'], {}).get('metadata_overrides', {}).get(row['coffee_url'])
        if stale and stale.get('when') and not active_override(source, by_name[row['roaster']]):
            findings.append(issue('correction_changed', *key, source_fields,
                problem='Source values changed; the previous correction was not applied. Review it again.', **common))
        missing = [k for k in ['origin_country', 'varietal', 'process'] if not row.get(k) or row[k].casefold() in {'unknown', 'not disclosed'}]
        if missing:
            findings.append(issue('missing_metadata', *key, {k: source_fields[k] for k in ['Bean Name','Origin','Variety','Process']},
                                  problem='Missing ' + ', '.join(missing), **common))
        # Check every offer for missing weight, even when another size is known.
        unweighted = [r for r in product if r['bag_quantity_g'] is None]
        if unweighted:
            findings.append(issue('bag_weight', *key, {'labels': sorted({r['bag_label'] for r in unweighted})},
                coffee=row['coffee'], problem='No verified net bag weight for one or more offers; fix the parser, not the price or weight manually.'))
        if str(row.get('page_status', '')).startswith(('Failed:', 'Excluded:')):
            findings.append(issue('product_page', *key, {'status': row['page_status']},
                                  coffee=row['coffee'], problem=row['page_status']))
    return sorted(findings, key=lambda r: (r['roaster'].casefold(), r['kind'], r['url']))


def annotate(findings, notes):
    return [{**item, 'status': notes.get(item['id'], {}).get('status', 'open'),
             'note': notes.get(item['id'], {}).get('note', '')} for item in findings]


def save_report(findings, notes, directory):
    directory.mkdir(parents=True, exist_ok=True)
    report = {'generated_at': datetime.now(timezone.utc).isoformat(), 'issues': annotate(findings, notes),
              'previous_decisions': [dict(id=key, **value) for key, value in notes.items() if key not in {r['id'] for r in findings}]}
    write_json(directory / 'triage.json', report)
    lines = ['# Coffee data triage', '', 'Offline checks of the latest successful catalog per roaster. No network or LLM calls.', '']
    for item in report['issues']:
        lines += [f'## {item["id"]} · {item["status"]} · {item["kind"]}', '',
                  f'{item["roaster"]} — {item.get("coffee", "Roaster location")}', '', item['url'], '', item['problem'], '']
        if item['note']:
            lines += ['Note: ' + item['note'], '']
    if not findings:
        lines += ['No current findings. This does not certify source accuracy.', '']
    (directory / 'triage.md').write_text('\n'.join(lines), encoding='utf-8')
    return report


def apply_fix(item, changes, source_url, note, registry):
    if not changes or not valid_source(source_url):
        raise ValueError('Corrections require --set and a public HTTPS --source URL')
    result = json.loads(json.dumps(registry))
    roaster = next((r for r in result if r['name'] == item['roaster']), None)
    if roaster is None or host(roaster['url']) != host(item['url']):
        raise ValueError('Issue URL does not belong to its registered roaster')
    if item['kind'] == 'roaster_location':
        if not set(changes) <= LOCATION_FIELDS:
            raise ValueError('Location corrections accept city, state, country, postal_code, latitude and longitude')
        supplied_coordinates = {'latitude', 'longitude'} & changes.keys()
        if supplied_coordinates and supplied_coordinates != {'latitude', 'longitude'}:
            raise ValueError('Supply latitude and longitude together')
        place = {**roaster.get('location_override', {}), **changes, 'location_source': source_url, 'note': note}
        if any(k in changes and str(changes[k]) != str(roaster.get(k, '')) for k in ['city','state','country','postal_code']):
            for k in ['latitude','longitude','location_accuracy','geocoding_source']:
                roaster.pop(k, None)
                if k not in changes:
                    place.pop(k, None)
        if supplied_coordinates:
            lat, lon = float(changes['latitude']), float(changes['longitude'])
            if not coordinates_valid(lat, lon):
                raise ValueError('Coordinates must be finite and within latitude/longitude bounds')
            place.update(latitude=lat, longitude=lon, location_accuracy='city', geocoding_source=source_url)
        if 'country' in place and (len(place['country']) != 2 or not place['country'].isalpha()):
            raise ValueError('Country must be a two-letter code, for example US')
        if 'country' in place:
            place['country'] = place['country'].upper()
        roaster['location_override'] = place
        roaster.update({k: v for k, v in place.items() if k != 'note'})
    elif item['kind'] in {'varietal_conflict', 'missing_metadata', 'correction_changed'}:
        if not set(changes) <= OVERRIDE_FIELDS:
            raise ValueError('Only source metadata can be corrected; price and weight require a parser fix')
        existing = roaster.get('metadata_overrides', {}).get(item['url'], {})
        fields = {**existing.get('fields', {}), **changes}
        # Include only the reviewed source fields and title. Changed observations
        # invalidate the rule instead of silently applying it to a different lot.
        when = {k: item['source_fields'][k] for k in fields.keys() | {'Bean Name'}}
        rule = {'fields': fields, 'when': when, 'source_url': source_url, 'note': note}
        validate_overrides({item['url']: rule})
        roaster.setdefault('metadata_overrides', {})[item['url']] = rule
    else:
        raise ValueError('This issue needs a parser/source fix; use note or ignore to record your review')
    return result


def valid_source(url):
    parts = urlsplit(url)
    return parts.scheme == 'https' and bool(parts.hostname) and not parts.username and not parts.password


def save_decision(action, issue_id, roasters_path, data_dir, notes_path, *, changes=None, source_url='', note=''):
    """Shared CLI/UI save path; recheck current files before applying a decision."""
    if action not in {'note', 'ignore', 'fix', 'reopen'}:
        raise ValueError('Unknown review action')
    registry = json.loads(roasters_path.read_text())
    raw = prior_inventory(data_dir)
    findings = scan(raw, registry)
    ledger = read_json(notes_path, {'schema_version': 1, 'issues': {}})
    notes = ledger['issues']
    item = next((row for row in findings if row['id'] == issue_id), None)
    if action == 'reopen':
        if issue_id not in notes:
            raise ValueError('No saved review decision to reopen')
        notes.pop(issue_id)
    else:
        if item is None:
            raise ValueError('Issue is no longer current or ID is unknown; rescan and use a current issue')
        if action == 'note' and not note.strip():
            raise ValueError('Enter a note to save')
        if action == 'fix':
            registry = apply_fix(item, changes or {}, source_url, note, registry)
            write_json(roasters_path, registry)
        notes[item['id']] = {'status': {'fix':'corrected','note':'noted','ignore':'ignored'}[action],
            'note': note, 'source_url': source_url, 'kind': item['kind'], 'url': item['url'],
            'changes': (changes or {}) if action == 'fix' else {},
            'roaster': item['roaster'], 'coffee': item.get('coffee', ''),
            'reviewed_at': datetime.now(timezone.utc).isoformat()}
    write_json(notes_path, ledger)
    return scan(raw, registry), ledger


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', nargs='?', choices=['scan','note','ignore','fix','reopen'], default='scan')
    parser.add_argument('issue_id', nargs='?')
    parser.add_argument('--url', help='Limit the report to one roaster domain')
    parser.add_argument('--kind', action='append', choices=['roaster_location','varietal_conflict','correction_changed','missing_metadata','bag_weight','product_page'],
                        help='Limit the report to an issue type; repeat to include several types')
    parser.add_argument('--set', action='append', default=[], metavar='FIELD=VALUE', dest='changes')
    parser.add_argument('--source', default='')
    parser.add_argument('--note', default='')
    parser.add_argument('--roasters', type=Path, default=CONFIG / 'roasters.json')
    parser.add_argument('--data-dir', type=Path, default=ROOT / 'data')
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'reports')
    parser.add_argument('--notes', type=Path, default=CONFIG / 'triage_notes.json')
    args = parser.parse_args(argv)
    try:
        if args.action != 'scan':
            changes = {}
            for change in args.changes:
                key, separator, value = change.partition('=')
                if not separator or not key.strip():
                    raise ValueError('--set must be FIELD=VALUE')
                changes[key.strip()] = value.strip()
            findings, ledger = save_decision(args.action, args.issue_id, args.roasters, args.data_dir, args.notes,
                                             changes=changes, source_url=args.source, note=args.note)
        else:
            registry = json.loads(args.roasters.read_text())
            findings = scan(prior_inventory(args.data_dir), registry)
            ledger = read_json(args.notes, {'schema_version': 1, 'issues': {}})
        notes = ledger['issues']
        if args.url:
            findings = [r for r in findings if host(r['url']) == host(args.url)]
        if args.kind:
            findings = [r for r in findings if r['kind'] in args.kind]
        report = save_report(findings, notes, args.output_dir)
        counts = Counter(r['status'] for r in report['issues'])
        print(f'{len(findings)} current issues' + (': ' + ', '.join(f'{value} {key}' for key, value in sorted(counts.items())) if counts else ''))
        for item in report['issues']:
            print(f'{item["id"]}  {item["status"]:7}  {item["kind"]:20}  {item["roaster"]} — {item.get("coffee", "location")}')
        print(f'Report: {args.output_dir / "triage.md"}\nEditable decisions: {args.notes}')
        if args.action == 'fix':
            print('Correction saved. The next ./coffee test URL or ./coffee weekly applies it automatically. No network request, catalog edit, deployment or email was performed.')
        if args.action == 'reopen':
            print('Review note removed. Saved registry corrections remain; edit metadata_overrides/location_override to withdraw a correction.')
        return 0
    except (ValueError, OSError, KeyError, TypeError) as error:
        parser.exit(1, f'Triage: {error}\n')


if __name__ == '__main__':
    raise SystemExit(main())
