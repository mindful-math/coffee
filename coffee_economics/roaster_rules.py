"""Auditable metadata corrections and conservative conflict diagnostics."""

from urllib.parse import urlsplit

from coffee_economics.coffee_metadata import known_varieties, declared_catalog_fields, split_variety_process, FIELDS as METADATA_FIELDS
from coffee_economics.normalization import varieties, process
import re

OVERRIDE_FIELDS = {'Variety', 'Process', 'Origin', 'Region', 'City', 'Farm', 'Producer', 'Elevation', 'Roast level'}


def validate_overrides(overrides):
    if not isinstance(overrides, dict):
        raise ValueError('Overrides must be an object keyed by exact product URL')
    for url, rule in overrides.items():
        if not isinstance(rule, dict):
            raise ValueError('Each override needs fields and source_url')
        fields = rule.get('fields')
        source = urlsplit(str(rule.get('source_url', '')))
        if (urlsplit(url).scheme != 'https' or source.scheme != 'https' or not source.hostname
                or not isinstance(rule.get('note', ''), str) or not isinstance(fields, dict) or not fields
                or not set(fields) <= OVERRIDE_FIELDS or not all(isinstance(v, str) for v in fields.values())):
            raise ValueError('Overrides require HTTPS product/source URLs and metadata fields only; price/weight corrections need a parser fix')
        when = rule.get('when')
        if when is not None and (not isinstance(when, dict) or not when or
                not set(when) <= OVERRIDE_FIELDS | {'Bean Name'} or not all(isinstance(v, str) for v in when.values())):
            raise ValueError('Override conditions must be nonempty source metadata strings or Bean Name')
    return overrides


def extracted_metadata(row):
    """Recover retained catalog fields identically for exports and triage."""
    row = dict(row)
    combined = split_variety_process(str(row.get('Variety', '')), retained=True)
    recovered = declared_catalog_fields(str(row.get('Description', '')), str(row.get('Bean Name', '')), str(row.get('Tags', '')))
    for field, value in recovered.items():
        if (field in METADATA_FIELDS and row.get(field) and
                re.search(rf'(?:^|;\s*){re.escape(field)} from (?:technical label|product summary):', str(row.get('Metadata evidence', '')))):
            if field != 'Variety' or varieties(row[field]):
                continue
        if field == 'Variety' and row.get(field) and varieties(row[field]) and re.search(r'(?:^|;\s*)Variety:', str(row.get('Metadata evidence', ''))):
            # Flattened retained descriptions lose paragraph boundaries. Do not
            # replace an explicitly bounded source field with following notes.
            continue
        if field == 'Process' and row.get(field) and process(row[field]) and re.search(r'(?:^|;\s*)Process:',str(row.get('Metadata evidence',''))):
            continue
        row[field] = value
    if combined:
        row['Variety'] = combined['Variety']
        if not process(row.get('Process', '')):
            row['Process'] = combined['Process']
    return row


def active_override(row, roaster):
    rule = roaster.get('metadata_overrides', {}).get(row.get('URL'))
    if rule:
        validate_overrides({row['URL']: rule})
        if all(str(row.get(key, '')) == expected for key, expected in rule.get('when', {}).items()):
            return rule
    return None


def corrected_metadata(row, roaster):
    row = dict(row)
    rule = active_override(row, roaster)
    if rule:
        row.update(rule['fields'])
    return row


def variety_conflict(row):
    # A specific named cultivar may conflict with an explicitly declared one.
    named = set(varieties(', '.join(known_varieties(row.get('Bean Name', '')))))
    declared = set(varieties(row.get('Variety', '')))
    generic = {'Heirloom', 'Landrace', 'Bourbon', 'Colombia', 'Java'}
    named -= generic
    return bool(named and declared and not named & declared and not any(
        a.casefold() in b.casefold() or b.casefold() in a.casefold() for a in named for b in declared))


def review_issues(raw, roaster):
    issues, seen = [], set()
    for original in raw.fillna('').to_dict('records'):
        original = extracted_metadata(original)
        rule = active_override(original, roaster)
        row = corrected_metadata(original, roaster)
        if str(row.get('Available', '')).casefold() not in {'true', '1', '1.0', 'yes'}:
            continue
        messages = []
        if variety_conflict(row) and not (rule and 'Variety' in rule['fields']):
            messages.append('Cultivar in product name conflicts with declared variety; displayed using the product name with a source-conflict flag')
        if row.get('Weight source') in {'unknown', 'Shopify grams', ''}:
            messages.append('No verified net bag weight; normalized price unavailable')
        if str(row.get('Page status', '')).startswith(('Failed:', 'Excluded:')):
            messages.append(str(row['Page status']))
        for message in messages:
            key = (row.get('URL'), message)
            if key not in seen:
                issues.append({'coffee': row.get('Bean Name'), 'url': row.get('URL'), 'issue': message,
                               'declared_variety': row.get('Variety', '')})
                seen.add(key)
    return issues
