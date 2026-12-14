"""Auditable metadata corrections and conservative conflict diagnostics."""

from urllib.parse import urlsplit

from coffee_metadata import known_varieties
from normalization import varieties

OVERRIDE_FIELDS = {'Variety', 'Process', 'Origin', 'Region', 'City', 'Farm', 'Producer', 'Elevation', 'Roast level'}


def validate_overrides(overrides):
    if not isinstance(overrides, dict):
        raise ValueError('Overrides must be an object keyed by exact product URL')
    for url, rule in overrides.items():
        if not isinstance(rule, dict):
            raise ValueError('Each override needs fields, source_url and note')
        fields = rule.get('fields')
        source = urlsplit(str(rule.get('source_url', '')))
        if (urlsplit(url).scheme != 'https' or source.scheme != 'https' or not source.hostname
                or not rule.get('note') or not isinstance(fields, dict) or not fields
                or not set(fields) <= OVERRIDE_FIELDS or not all(isinstance(v, str) for v in fields.values())):
            raise ValueError('Overrides require HTTPS product/source URLs, a note, and metadata fields only; price/weight corrections need a parser fix')
    return overrides


def corrected_metadata(row, roaster):
    row = dict(row)
    rule = roaster.get('metadata_overrides', {}).get(row.get('URL'))
    if rule:
        validate_overrides({row['URL']: rule})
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
        row = corrected_metadata(original, roaster)
        if str(row.get('Available', '')).casefold() not in {'true', '1', '1.0', 'yes'}:
            continue
        messages = []
        if variety_conflict(row):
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
