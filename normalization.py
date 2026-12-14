"""Conservative canonical names for comparison facets, preserving mixed lots."""

import re
import unicodedata

from coffee_metadata import clean_field, extract_metadata


def key(value):
    return ' '.join(unicodedata.normalize('NFKD', str(value)).encode('ascii', 'ignore').decode().casefold().split())


def name(value):
    value = ' '.join(str(value or '').split()).strip(' ,;:.|-–')
    if not re.search(r'\w', value):
        return ''
    if key(value) in {'', '?', '?????', 'unknown', 'n/a', 'not disclosed', 'not specified', 'none'}:
        return ''
    return value.lower().title()


def varieties(value):
    value = clean_field('Variety', value)
    value = re.sub(r'\(\s*(?:(?:about|approx(?:imately)?\.?)\s*)?\d+(?:\.\d+)?\s*%\s*\)', '', value, flags=re.I)
    value = re.sub(r'\b\d+(?:\.\d+)?\s*%\s*', '', value)
    value = re.sub(r'\(\s*(?:about|approx(?:imately)?\.?)?\s*\)', '', value, flags=re.I)
    value = re.sub(r'^\s*field[ -]blend(?:\s+of)?\s*(?=[(:]|\bSL)', '', value, flags=re.I).strip()
    if value.startswith('(') and value.endswith(')'):
        value = value[1:-1]
    value = re.sub(r'\b74[ -](\d{3})\b', r'74\1', value)
    value = re.sub(r'\bsl[ -]?(\d+)\b', r'SL\1', value, flags=re.I)
    value = re.sub(r'\b(SL\d+)\.\s*(?=[A-Za-z])', r'\1, ', value, flags=re.I)
    value = re.sub(r'\bSL(\d+)\s*(?:&|and)\s*(\d+)\b', r'SL\1, SL\2', value, flags=re.I)
    value = re.sub(r'\bruiru[ -]?(\d+)\b', r'Ruiru \1', value, flags=re.I)
    value = re.sub(r'\btim[ -]*tim\b', 'Tim Tim', value, flags=re.I)
    value = re.sub(r'\banacaf[eé][ -]?14\b', 'Anacafé 14', value, flags=re.I)
    value = re.sub(r'\bgeisha\b', 'Gesha', value, flags=re.I)
    value = re.sub(r'\bgesha\s*\(\s*green\s+tip\s*\)?', 'Green Tip Gesha', value, flags=re.I)
    value = re.sub(r'\s*\(\s*typica type cultivar\s*\)?', '', value, flags=re.I)
    value = re.sub(r'\((?:field blend|organic certified|certified organic)\)', '', value, flags=re.I)
    # Expand a shared cultivar after color names before splitting the list.
    value = re.sub(r'\b(Red|Yellow|Pink)\s*(?:&|and)\s*(Red|Yellow|Pink)\s+(Bourbon|Caturra|Catuai)\b',
                   r'\1 \3, \2 \3', value, flags=re.I)
    aliases = {'gesha (green tip)': 'Green Tip Gesha', 'ethiopian landraces': 'Ethiopian Landrace',
               'ethiopia landrace': 'Ethiopian Landrace', 'ethiopia landraces': 'Ethiopian Landrace',
               'v.colombia': 'Colombia', 'v. colombia': 'Colombia', 'variedad colombia': 'Colombia',
               'colombia blend': 'Colombia', 'ethiopia heirloom varieties': 'Ethiopian Heirloom',
               'ethiopia heirloom': 'Ethiopian Heirloom', 'mejorado': 'Typica Mejorado',
               'typica mejorado': 'Typica Mejorado'}
    result = set()
    for part in re.split(r'[,/&;+•·]|\band\b', value, flags=re.I):
        part = part.strip()
        if part.startswith('(') and part.count('(') > part.count(')'):
            part = part.lstrip('(')
        if part.endswith(')') and part.count(')') > part.count('('):
            part = part.rstrip(')')
        part = name(part)
        if not part:
            continue
        if re.search(r'\b(?:washed|submerged|drying|fermentation|component)\b', part, re.I):
            continue
        part = re.sub(r'^Mostly\s+', '', part)
        part = re.sub(r'^Cultivars?\s+', '', part)
        part = re.sub(r'\bCatuaí\b', 'Catuai', part)
        number = re.fullmatch(r'(?:(?:Jarc|Ethiopian(?: Landrace)?)\s+)?(74\d{3})(?:\s+(?:Heirlooms?|Jarc)|\s+\(Ethiopian Landraces\))?',part)
        if number:
            part = number[1]
        part = re.sub(r'\bSl(\d+)\b', r'SL\1', part)
        part = re.sub(r'^(SL\d+)\s+(?:Aa|Ab)$', r'\1', part)
        result.add(aliases.get(key(part), part))
    return sorted(result, key=key)


def multiple_varieties(values):
    named = [v for v in values if not re.search(r'heirloom|landrace|mixed|blend|variet(?:y|ies)|multiple|various|unnamed|unknown', v, re.I)]
    return 'Yes' if len(named) > 1 else 'No' if len(named) == 1 and len(values) == 1 else ''


def blend_status(row):
    """Origin, cultivar count and deliberate mixing are independent facts."""
    title, tags, text = str(row.get('Bean Name', '')), str(row.get('Tags', '')), str(row.get('Description', ''))
    source = ' '.join([title, tags, text[:2000]])
    community = re.search(r'\b(?:community|regional|cooperative) (?:lot|blend)\b|\bfrom (?:several|multiple|different) (?:producers|farms|estates)\b', source, re.I)
    if community:
        return 'Yes', 'Community / regional lot', community[0]
    if row.get('Coffee type') == 'Field blend' or re.search(r'\bfield[ -]blend\b', source, re.I):
        return 'Yes', 'Field blend', 'Explicitly described as a field blend'
    if row.get('Coffee type') == 'Blend':
        return 'Yes', 'Roaster / lot blend', 'Source describes a blend; this can still be a single geographic origin'
    single = re.search(r'\b(?:single[ -](?:(?:farm|estate|producer)[ -])?lot|micro[ -]lot|not a blend|unblended)\b', source, re.I)
    if single:
        return 'No', 'Single / unblended lot', single[0]
    return '', '', 'Single-origin and multiple-variety labels alone do not establish whether separate lots were blended'


def process(value):
    value = clean_field('Process', value)
    value = re.split(r'\b(?:best\s+)?rest(?:ed|ing)?\b|\b(?:recommended rest|roasted for)\b', value, maxsplit=1, flags=re.I)[0]
    if re.match(r'^(?:roast(?:ed)?|brew(?:ing)?|filter|espresso|light roast|medium roast|dark roast)\b', value, re.I):
        return ''
    value = re.sub(r'\b(?:natraul|natrual|natual|nautral)\b', 'Natural', value, flags=re.I)
    value = re.sub(r'\bwased\b', 'Washed', value, flags=re.I)
    value = re.sub(r'\s*(?:&|\band\b)\s*', ' & ', value, flags=re.I)
    return name(value)


def roast_level(value):
    value = name(value)
    if not value:
        return ''
    cleaned = re.sub(r'\broast(?:ed|ing)?(?: level| profile)?\b', '', value, flags=re.I).strip(' :,-')
    # Keep the full source label separately. Agtron and unlabeled brand scales
    # cannot establish a calibrated level across roasters.
    for pattern, label in [(r'\b(?:light[\s/–-]+medium|medium[\s/–-]+light)\b', 'Light-Medium'),
                           (r'\b(?:medium[\s/–-]+dark|dark[\s/–-]+medium)\b', 'Medium-Dark'),
                           (r'\b(?:ultra|super)[ -]?light\b', 'Ultra Light'),
                           (r'\b(?:very|extra)[ -]light\b', 'Very Light'),
                           (r'\b(?:very|extra)[ -]dark\b', 'Very Dark'),
                           (r'\blight\b', 'Light'), (r'\bmedium\b', 'Medium'), (r'\bdark\b', 'Dark'),
                           (r'\bfull[ -]city\b', 'Full City'), (r'\bcity\b', 'City'),
                           (r'\bfrench\b', 'French'), (r'\bitalian\b', 'Italian'),
                           (r'\bnordic\b', 'Nordic'), (r'\bcinnamon\b', 'Cinnamon'),
                           (r'\bmoderate\b', 'Moderate')]:
        if re.search(pattern, cleaned, re.I):
            return label
    return ''


def roaster_place(city, region, country):
    country = {'united states': 'US', 'united states of america': 'US', 'usa': 'US',
               'canada': 'CA', 'united kingdom': 'GB', 'uk': 'GB', 'australia': 'AU',
               'singapore': 'SG', 'south korea': 'KR'}.get(key(country), str(country).upper().strip())
    states = dict(zip('AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY'.split(),
        ['Alabama','Alaska','Arizona','Arkansas','California','Colorado','Connecticut','Delaware','District of Columbia',
         'Florida','Georgia','Hawaii','Idaho','Illinois','Indiana','Iowa','Kansas','Kentucky','Louisiana','Maine','Maryland',
         'Massachusetts','Michigan','Minnesota','Mississippi','Missouri','Montana','Nebraska','Nevada','New Hampshire',
         'New Jersey','New Mexico','New York','North Carolina','North Dakota','Ohio','Oklahoma','Oregon','Pennsylvania',
         'Rhode Island','South Carolina','South Dakota','Tennessee','Texas','Utah','Vermont','Virginia','Washington',
         'West Virginia','Wisconsin','Wyoming']))
    region = str(region).strip()
    if country == 'US':
        region = states.get(region.upper(), region)
    return str(city).strip(), region, country


COUNTRIES = ('Bolivia', 'Brazil', 'Burundi', 'China', 'Colombia', 'Costa Rica', 'Cuba',
             'Democratic Republic of the Congo', 'Dominican Republic', 'Ecuador', 'El Salvador',
             'Ethiopia', 'Guatemala', 'Haiti', 'Honduras', 'India', 'Indonesia', 'Jamaica', 'Kenya',
             'Laos', 'Madagascar', 'Malawi', 'Malaysia', 'Mexico', 'Myanmar', 'Nepal', 'Nicaragua',
             'Panama', 'Papua New Guinea', 'Peru', 'Philippines', 'Rwanda', 'South Sudan', 'Taiwan',
             'Tanzania', 'Thailand', 'Timor-Leste', 'Uganda', 'United States', 'Venezuela', 'Vietnam',
             'Yemen', 'Zambia', 'Zimbabwe')


def places(row):
    origin = clean_field('Origin', row.get('Origin', ''))
    region = clean_field('Region', row.get('Region', ''))
    city = clean_field('City', row.get('City', '') or extract_metadata(description=row.get('Description', ''))['City'])
    farm = clean_field('Farm', row.get('Farm', ''))
    raw = ' · '.join(filter(None, [origin, city, region, farm]))
    text = key(origin + ' ' + region)
    text = re.sub(r'\bcolumbia\b', 'colombia', text)
    text = re.sub(r'\b(?:drc|dr congo|congo dr)\b', 'democratic republic of the congo', text)
    countries = [country for country in COUNTRIES if re.search(r'\b' + re.escape(key(country)) + r'\b', text)]
    if not countries and ',' in farm:
        # A country explicitly at the end of a farm address is usable geography.
        # A farm merely named "La India" is not evidence of an Indian origin.
        tail = key(farm.rsplit(',', 1)[-1])
        countries = [country for country in COUNTRIES if key(country) == tail]
    if not countries:
        title = re.sub(r'\bcolumbia\b', 'colombia', key(row.get('Bean Name', '')))
        countries = [country for country in COUNTRIES if re.search(r'\b' + re.escape(key(country)) + r'\b', title)]
    address_regions = []
    parts = [p.strip() for p in farm.split(',')]
    if len(parts) >= 3 and re.match(r'^(?:fazenda|finca|hacienda|estate|farm)\b', parts[0], re.I) and any(key(parts[-1]) == key(c) for c in COUNTRIES):
        farm = parts[0]
        address_regions = parts[1:-1]
        brazil_states = {'minas gerais','sao paulo','bahia','espirito santo','rio de janeiro','parana','goias','rondonia'}
        if len(parts) == 4 and key(parts[-1]) == 'brazil' and key(parts[-2]) in brazil_states:
            city = city or parts[1]
            address_regions = [parts[2]]
    if not region:
        # Preserve an origin's unlabeled place names as locality, never as city.
        region = re.sub(r'\bcolumbia\b', 'Colombia', origin, flags=re.I)
        for country in countries:
            region = re.sub(r'\b' + re.escape(country) + r'\b', '', region, flags=re.I)
        region = re.sub(r'\b\d+%|[&/]', '', region).strip(' ,;:-')
    # Administrative levels are not guessed from unlabeled origin strings.
    def place(value):
        value = re.sub(r'\bcolumbia\b', 'Colombia', value, flags=re.I)
        value = re.sub(r'^\d+%\s*', '', value)
        return re.sub(r'(?<=\s)(De|Do|Dos|Da|Das)\b', lambda m:m[0].lower(), name(value))
    farm = re.sub(r'^(?:finca|farm|estate)\s*:?\s+', '', farm, flags=re.I)
    farm = re.sub(r'\s*\([^)]*\bhectares?[^)]*\)', '', farm, flags=re.I)
    region, city, farm = place(region), place(city), place(farm)
    regions = list(dict.fromkeys(filter(None, [region, *map(place, address_regions)])))
    region = ', '.join(regions)
    return {'origin_country': ', '.join(countries), 'origin_countries': countries,
            'origin_city': city, 'origin_region': region, 'origin_regions': regions, 'origin_farm': farm,
            'location': ' · '.join(dict.fromkeys(filter(None, [', '.join(countries), city, region, farm]))),
            'location_source': raw}
