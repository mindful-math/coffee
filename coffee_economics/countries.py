"""All ISO countries/territories, with whole-name matching and explicit aliases."""
import json
import re
import unicodedata
from coffee_economics.paths import CONFIG


def country_key(value):
    folded=unicodedata.normalize('NFKD',str(value)).encode('ascii','ignore').decode().casefold()
    return ' '.join(re.findall(r'[a-z0-9]+',folded))

COUNTRY_ROWS=json.loads((CONFIG/'countries.json').read_text())['countries']
COUNTRIES=tuple(sorted(row['name'] for row in COUNTRY_ROWS))
CODES={row['code']:row['name'] for row in COUNTRY_ROWS}
ALIASES={country_key(label):row['name'] for row in COUNTRY_ROWS for label in [row['name'],*row['aliases']]}
PATTERNS=[(re.compile(r'\b'+re.escape(label)+r'\b'),canonical) for label,canonical in sorted(ALIASES.items(),key=lambda pair:-len(pair[0]))]


def country_names(value):
    # Accept a code only as a complete field/segment, never letters inside prose.
    found={CODES[part.strip()] for part in re.split(r'[,;/|]',str(value)) if part.strip() in CODES}
    text=country_key(value)
    for pattern,canonical in PATTERNS:
        if pattern.search(text):
            found.add(canonical)
            text=pattern.sub(' ',text)  # Congo/Guinea must not double-count longer names.
    return sorted(found)
