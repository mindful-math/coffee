"""Conservative, source-backed coffee metadata extraction (no inferred batch dates)."""

import re
import unicodedata
from functools import lru_cache

from bs4 import BeautifulSoup

FIELDS = {
    "Variety": r"variet(?:y|ies|al|als)|cultivars?",
    "Process": r"process(?:ing)?(?: method| type)?|preparation(?: method)?",
    "Origin": r"origin|country",
    "Region": r"region|area|location",
    "City": r"city|town|municipality",
    "Producer": r"producers?|farmers?",
    "Farm": r"farms?(?:\(s\))?(?: name)?|estates?(?: name)?|finca|fazenda|hacienda",
    "Elevation": r"(?:growing )?(?:elevations?|altitudes?)(?: \(meters above sea level\))?",
    "Harvest": r"harvest(?:ed| (?:date|year|month|season|period|time))?|crop(?: (?:date|year|month|season|period))?",
    "Roast level": r"roast (?:level|profile)",
    "Notes": r"tastes like|tasting notes|flavou?r notes|notes",
    "Roast date": r"roast date|roasted on|next roast(?: date)?|upcoming roast",
    "Rest guidance": r"recommended rest|rest(?:ing)?(?: time| period)?|best after",
}
METADATA_COLUMNS = [*FIELDS, "Coffee type", "Metadata evidence", "Roast schedule", "Rested listing"]
DATE_COLUMNS = ["Published At", "Updated At", "Fetched At", "Page Checked At", "Page status"]
LABELS = ("|".join(FIELDS.values()) + r"|location|farm size|lot(?: size| number)?|decaf method|filter|espresso|"
          r"roasted for|farmer\(s\)|import(?:[ -]export)? partners?|masl|sourced by|we taste|microorganism|"
          r"harvest time|harvested|traceability|traceable to|availability|available|milling|mill|cultivation|fermentation|drying|village|body|station|importer|"
          r"certifications?|species|grade|cupping(?: score| notes)?|soil|ingredients?|production method|decaffeination|"
          r"appearance|drying method|recommended brew method|brew method|tasting profile|sensory|barrel|cask condition|net (?:wt\.?|weight)|"
          r"growing conditions|strength|diversification|exporter|coop|best for|package size|category|roast(?! date)|size|screen")
VARIETIES = ["Pink Bourbon", "Red Bourbon", "Yellow Bourbon", "Red Gesha", "Gesha", "Geisha",
             "Bourbon", "Typica Mejorado", "Mejorado", "Typica", "Caturra", "Catuai", "Castillo",
             "Colombia", "Pacamara", "Pacas", "Sidra", "Java", "Ombligon", "Wush Wush",
             "SL28", "SL34", "SL9", "74158", "74110", "74112", "Topazio", "Landrace", "Heirloom"]


def clean(value):
    return " ".join(str(value).split()).strip(" :;|–-")


def clean_field(field, value):
    """Stop at the next technical label; reject narrative masquerading as a cultivar."""
    value = clean(value)
    value = re.split(r'\b(?:size\s+choose|choose\s+an\s+option|add\s+to\s+cart|product\s+variants|quantity\s*[-+])\b', value, maxsplit=1, flags=re.I)[0].strip()
    if field == 'Process':
        value = re.split(r'\s+(?=(?:Fazenda|Finca|Hacienda|The farm|Our farm|This farm)\b.{0,140}\b(?:is|was|has|won|winner)\b)', value, maxsplit=1, flags=re.I)[0]
    value = re.split(r"[\u2600-\u27BF\U0001F300-\U0001FAFF]", value, maxsplit=1)[0]
    value = re.split(rf"\s+(?:{LABELS})\s*[:|/–—-]", value, maxsplit=1, flags=re.I)[0]
    # Some pages place uppercase labels beside values with no colon or block boundary.
    value = re.split(rf"\s+(?:{LABELS.upper()})\s+(?=\S)", value, maxsplit=1)[0]
    if field == "Variety":
        # A joined "Variety / Processing" heading can leak into retained values.
        # Processing is a field label, never the start of a cultivar name.
        value = re.split(rf'\b(?:{FIELDS["Process"]})\b\s*:?\s+', value, maxsplit=1, flags=re.I)[0].strip()
        value = re.split(r'\s+(?:produced by|harvested|grown (?:at|in)|from (?:finca|the farm))\b', value, maxsplit=1, flags=re.I)[0]
        value = re.sub(r'\s+(?:origin|altitude|elevations?|cupping|certifications?|growing|grade|species|washing|decaffeination|screen)\s*$', '', value, flags=re.I)
        if re.match(rf"(?:{LABELS})\s*:", value, re.I):
            return ""
        if re.search(r"\b(?:represents|originally|collected|grows|grown|cultivated|is|was|were|this|these|the|our|we|they|breeders|crossed|develop|combines|cup|acidity|florality|tastes?|silky|sorbet|finish|notes|stonefruits|flavor|flavour|chocolate|caramel|jasmine|peach|bergamot|panela|blueberry|raspberry|mulled|stewed)\b", value, re.I):
            return ""
        value = re.sub(r"[,\s]+Milling$", "", value, flags=re.I)
    if field == 'Process' and len(value) > 100 and re.search(r'^(?:For|This|The|In|Our|We)\b|[.!?]\s',value,re.I):
        return ''
    if field == 'Farm':
        # Keep the explicitly named farm before a sentence about its owner or
        # geography. Do not turn the rest of that sentence into a farm facet.
        value = re.split(r'[.!?]\s+(?=[A-Z])', value, maxsplit=1)[0]
        value = re.split(r'\s+(?:is|was|has|covers|spans|located|situated|nestled)\b', value, maxsplit=1, flags=re.I)[0]
        value = re.split(r'\s+The\s+.+?\s+Family\b', value, maxsplit=1, flags=re.I)[0]
        value = re.sub(r'[,;/&]\s*(?:mixed|various|unknown)\s*$', '', value, flags=re.I)
        if (re.search(r'[$€£]|\b(?:regular price|sale price|add to cart|quantity|coffee heritage|coffee business|fresh chicken|food supplies|shelters|varietals?|variet(?:y|ies)|elevation|altitude|aroma|flavou?r|acidity|to[ -]cup|sanctuary|dedicated|preserving|smallholder|cooperative|farmers|washing station|wet mill|coffee company|process(?:ing)?|processes cherries|brings in|co[ -]?op|coop|collective|group|growers|cup|direct trade|not specified)\b', value, re.I)
                or len(value) > 100 or re.search(r'\b\d+(?:\.\d+)?\s*(?:lbs?|oz|kg|grams?)\b',value,re.I)
                or re.fullmatch(r'(?:natural|washed|honey|anaerobic|wet hulled)',value,re.I)):
            return ''
        if re.match(r'^Producer\s*:', value, re.I):
            return ''
        if re.match(r'^(?:mixed|various|multiple|smallholders?|blend|pronounced)\b', value, re.I):
            return ''
        if re.search(r'\b(?:owns|operates|lives|sits|lies|pronounced|growing in|coffee growing|coffee producer)\b', value, re.I):
            return ''
    if field in ['Origin','Region','City','Farm'] and re.search(r'\b(?:is|was|were|has|have|their|our|we|located|situated|nestled|where|which|this|these)\b',value,re.I):
        return ''
    if field == 'Harvest':
        return disclosed_harvest(value)
    return clean(value)


def named_farm(value):
    """Recover an explicitly named farm, not an unlabelled place or a person."""
    match = re.search(r'\b(Finca|Fazenda|Hacienda)\s+(.+)', str(value), re.I)
    if not match or len(re.findall(r'\b(?:Finca|Fazenda|Hacienda)\s+', str(value), re.I)) > 1:
        return ''  # Several farms require a bounded declaration, not a guessed first one.
    tail = re.split(r'[,;:|()/]|[–—]|\s+-\s*|[.!?](?:\s|$)', match[2], maxsplit=1)[0]
    stops = {'origin','region','country','producer','elevation','altitude','variety','varietal','varieties',
             'gesha','geisha','bourbon','caturra','catuai','pacamara','sidra','typica','washed','natural',
             'honey','anaerobic','process','coffee','roast','roasted','whole','filter','espresso','in','is',
             'was','has','from','with','and','by','for','this','a','the','when','where','sits',
             'pink','red','yellow','cold','lychee','peach','dual','fermentation','thermal','shock',
             'pulped','macerated','argon','lot','microlot','micro-lot','blend','bag','organic',
             'shb','shg','ep','ss','fc','reserve','light','medium','dark','garnica','parainema'}
    stops.update(word.casefold() for variety in VARIETIES for word in variety.split())
    articles = {'el','la','los','las','de','del','do','dos','da','das'}
    words = []
    for word in tail.split():
        token = word.strip('.–—-"“”')
        if not token or token.casefold() in stops or re.search(r'\d',token):
            break
        if not token[0].isupper() and token.casefold() not in articles:
            break
        words.append(token)
        if len(words) > 6:
            return ''
    while words and words[-1].casefold() in articles | {'y'}:
        words.pop()
    if not words or all(word.casefold() in articles for word in words):
        return ''
    return clean_field('Farm', match[1].title() + ' ' + ' '.join(words))


def known_varieties(value):
    found = []
    remaining = value
    for name in VARIETIES:
        # Colombia alone is usually a country, not evidence of a cultivar.
        if name == "Colombia":
            continue
        pattern = r"\b" + re.escape(name).replace("SL", r"SL[ -]?") + r"s?\b"
        if re.search(pattern, remaining, re.I):
            found.append("Gesha" if name == "Geisha" else name)
            remaining = re.sub(pattern, " ", remaining, flags=re.I)
    return sorted(set(found))


def variety_key(value):
    """Normalize declared values without dropping unfamiliar varieties in mixed lots."""
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode().lower()
    if re.fullmatch(r"\s*(?:(?:field )?blend|mixed(?: varieties)?|various|unknown|not specified)\s*", value):
        return ()
    from coffee_economics.normalization import varieties
    values = varieties(value)
    normalized = [unicodedata.normalize('NFKD', part).encode('ascii', 'ignore').decode().lower() for part in values]
    return tuple(sorted({" ".join(re.sub(r"[^a-z0-9]+", " ", part).split()) for part in normalized if part.strip()}))


def disclosed_harvest(value):
    """Retain an explicit harvest date/window without supplying missing precision."""
    value = clean(value).lstrip('/ ').strip()
    month = (r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
             r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\b\.?")
    year = r"(?:19|20)\d{2}\b"
    short_year = rf"(?:{year}|['’]\d{{2}}\b)"
    day = r"(?:0?[1-9]|[12]\d|3[01])(?:st|nd|rd|th)?\b"
    atom = (rf"(?:{year}/\d{{2}}\b|{year}[-/](?:0?[1-9]|1[0-2])(?:[-/](?:0?[1-9]|[12]\d|3[01]))?\b|"
            rf"\d{{1,2}}/\d{{1,2}}/{year}|(?:0?[1-9]|1[0-2])/{year}|"
            rf"{day}\s+{month}(?:\s+{short_year})?|"
            rf"{month}(?:\s+{day}(?!\d))?(?:,?\s+{short_year})?|"
            rf"(?:spring|summer|autumn|fall|winter)\b(?:\s+{short_year})?|{year})")
    atom = rf"(?:(?:early|mid|late)\s*[-–—]?\s*)?{atom}"
    match = re.match(rf"(?:year[ -]round\b|{atom}(?:\s*(?:[-–—/,;&]|\b(?:to|and|through)\b)\s*{atom})*)", value, re.I)
    return match[0].strip() if match else ''


def disclosed_roast_date(value):
    # Reject empty template labels and "Upcoming Roast" without an actual date.
    has_date = re.search(r"\b\d{1,4}[-/]\d{1,2}(?:[-/]\d{1,4})?\b|"
                         r"\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
                         r"Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+\d{1,2}", value, re.I)
    return value if has_date or re.search(r"\b(?:today|tomorrow)\b", value, re.I) else ""


def process_group(value):
    if not value:
        return "Unknown"
    if re.search(r"co[ -]?ferment|infus|thermal shock|inoculat|yeast|carbonic|anaerobic|experimental|ty[ -]?oxy", value, re.I):
        return "Experimental / fermentation"
    groups = [name for name, pattern in [("Washed", r"\bwashed\b|\bwet[ -]process"),
               ("Natural", r"\bnatural\b|\bdry[ -]process"), ("Honey", r"\bhoney\b|\bpulped natural\b")]
              if re.search(pattern, value, re.I)]
    return groups[0] if len(groups) == 1 else "Mixed / other" if groups else "Unknown"


def split_variety_process(value, *, retained=False):
    """Recover joined labels/values, including the old retained heading fragment."""
    value = clean(value)
    heading = rf'(?:{FIELDS["Variety"]})\s*/\s*(?:{FIELDS["Process"]})'
    match = re.search(rf'\b{heading}\s*:?\s+(.+)', value, re.I)
    if not match and retained:
        match = re.match(rf'^(?:{FIELDS["Process"]})\s*:?\s+(.+)', value, re.I)
    if not match or '/' not in match[1]:
        return {}
    cultivar, method = match[1].split('/', 1)
    method = re.split(r'\bread more\b', method, maxsplit=1, flags=re.I)[0]
    return {'Variety': clean_field('Variety', cultivar), 'Process': clean_field('Process', method)}


def extract_metadata(html="", title="", tags="", description=""):
    soup = BeautifulSoup(html, "html.parser")
    for element in soup(["script", "style", "nav", "footer", "header"]):
        element.decompose()
    text = soup.get_text(" ", strip=True) if html else description
    text = clean(text)
    result = {field: "" for field in METADATA_COLUMNS}
    evidence = []
    # Preserve block boundaries, while keeping labels split across inline spans intact.
    blocks = [clean(e.get_text(" ", strip=True)) for e in soup.find_all(["p", "li", "tr", "div"])
              if len(e.get_text(" ", strip=True)) < 500]
    blocks.append(text)
    for block in blocks:
        combined = split_variety_process(block)
        if combined:
            result.update(combined)
            evidence.extend(f'{field} from technical label: {value}' for field, value in combined.items() if value)
            break
    technical_labels = []
    for element in soup.find_all(['label','dt','th','td','strong','b','h2','h3','h4','p','span','div']):
        label_text = clean(element.get_text(' ',strip=True))
        if 0 < len(label_text) <= 45 and any(re.fullmatch(aliases,label_text,re.I) for aliases in FIELDS.values()):
            technical_labels.append((element,label_text))
    for field, aliases in FIELDS.items():
        if result[field]:
            continue
        # Technical fields can use definition lists, tables, adjacent spans,
        # or Onyx's value-before-label layout. Match complete labels only.
        for label,label_text in technical_labels:
            if not re.fullmatch(aliases, label_text, re.I):
                continue
            candidates = []
            if label.name in ['dt','th','td']:
                sibling = label.find_next_sibling('dd' if label.name == 'dt' else 'td')
                if sibling:
                    candidates.append(sibling.get_text(' ', strip=True))
            sibling = label.find_next_sibling()
            if sibling and sibling.name in ['p','span','div','dd','h2','h3','h4','h5'] and not sibling.find(['select','input']):
                candidates.append(sibling.get_text(' ', strip=True))
            parent = label.parent
            if parent and parent.name in ['p','li','div','td'] and not parent.find(['select','input']):
                parent_text = clean(parent.get_text(' ', strip=True))
                if parent_text.endswith(label_text):
                    candidates.append(parent_text[:-len(label_text)])
                if parent_text.startswith(label_text):
                    candidates.append(parent_text[len(label_text):])
            if parent and parent.name in ['p','li','div','td'] and not parent.find(['select','input']):
                parent_text = clean(parent.get_text(' ', strip=True))
                if parent_text.startswith(label_text) and len(parent_text) > len(label_text) and not any(other is not label and other.parent is parent for other,_ in technical_labels) and (field == 'Variety' or not any(re.search(rf'\b(?:{aliases})\b', parent_text[len(label_text):], re.I) for aliases in FIELDS.values())):
                    candidates.insert(0, parent_text[len(label_text):])
            for candidate in candidates:
                if not 0 < len(clean(candidate)) <= 220:
                    continue
                value = clean_field(field, candidate)
                if field == 'Roast date':
                    value = disclosed_roast_date(value)
                if value:
                    result[field] = value
                    evidence.append(f'{field} from technical label: {value}')
                    break
            if result[field]:
                break
        if result[field]:
            continue
        for block in blocks:
            match = re.search(rf"\b(?:{aliases})\s*[:|/–—-]\s*(.+?)(?=\s+(?:{LABELS})\s*[:|/–—-]|$)", block, re.I)
            if field == 'Farm':
                # Embedded dash text such as "Pacas Estate – Finca ..." is
                # prose. Embedded technical fields need an explicit colon.
                match = re.search(rf'\b(?:{aliases})\s*:\s*(.+?)(?=\s+(?:{LABELS})\s*[:|/–—-]|$)', block, re.I) or re.match(rf'(?:{aliases})\s+[|–—-]\s+(.+)', block, re.I)
            if match and field == 'Farm' and match.start() and not re.search(rf'\b(?:{LABELS})\s*:', block[:match.start()], re.I):
                # "He acquired five more farms: ..." is a narrative, not a
                # declaration that this particular coffee comes from each one.
                match = None
            if not match and field == 'Farm':
                # Retained descriptions flatten HTML table cells into adjacent
                # title-case labels. Bound the value with the next metadata label.
                match = re.search(r'\bFarm(?: Name)?\s+([^:]{1,100}?)(?=\s+(?:Variet(?:y|al)|Altitude|Elevation|Process(?:ing)?|Region|Origin|Producer)\s*(?::|\s))', block)
            if not match:
                # Technical detail headings, e.g. SEY's VARIETAL <p>Field Blend</p>.
                match = re.match(rf"(?:{aliases.upper()})\s+(.+)$", block)
            if match:
                value = clean_field(field, match[1])
                if field == "Roast date":
                    value = disclosed_roast_date(value)
                if value and len(value) <= 220:
                    result[field] = value
                    evidence.append(f"{field}: {value}")
                    break
    # Sweet Bloom's product head declares origin/cultivar/process without labels.
    for field,selector,suffix in [
        ('Origin','.product__head .product__origin',None),
        ('Variety','.product__head .product__subtitle',r'\s+variet(?:y|ies)$'),
        ('Process','.product__head .product__process',r'\s+process(?:ing)?$'),
    ]:
        node = soup.select_one(selector)
        if node:
            value = clean(node.get_text(' ',strip=True))
            if suffix:
                value = re.sub(suffix,'',value,flags=re.I)
            value = clean_field(field,value)
            if value and len(value) <= 220:
                result[field] = value
                evidence.append(f'{field} from product summary: {value}')
    tag_text = ", ".join(tags) if isinstance(tags, list) else str(tags or "")
    # Multiple declared origin tags describe blends; retain every declared country.
    origin_tags = re.findall(r'(?:^|,)\s*(?:origin|country)\s*:\s*([^,]+)',tag_text,re.I)
    if not result['Origin'] and origin_tags:
        result['Origin'] = ', '.join(dict.fromkeys(clean(value) for value in origin_tags))
        evidence.append('Origin from catalog tags')
    # Explicit product name/tags only: narrative may mention other lots or varieties.
    if not result["Variety"]:
        result["Variety"] = ", ".join(known_varieties(title))
        if result["Variety"]:
            evidence.append("Variety from product name")
    if not result["Process"]:
        technical_heading = " ".join(e.get_text(" ", strip=True) for e in soup.select(".coffeeTitle_varietyProcess"))
        for value in [title, technical_heading, tag_text]:
            parts = re.findall(r"\b(?:(?:anaerobic|advanced|double|fully|semi)[ -]+)?(?:washed|natural|honey|thermal shock|co[ -]?fermented|carbonic maceration)\b", value, re.I)
            if parts:
                result["Process"] = ", ".join(dict.fromkeys(parts))
                evidence.append("Process from product name/tags")
                break
    if not result["Roast date"]:
        match = re.search(r"\broasted(?: on)?\s+(\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}(?:/\d{2,4})?|[A-Za-z]+\s+\d{1,2}(?:,?\s+\d{4})?)\b", title, re.I)
        if match:
            result["Roast date"] = match[1]
            evidence.append("Roast date from product name (verbatim)")
    if not result["Origin"]:
        match = re.search(r"\borigin\s*:\s*([^,]+)", tag_text, re.I)
        if match:
            result["Origin"] = clean(match[1])
        else:
            countries = re.findall(r"\b(?:Colombia|Ethiopia|Burundi|Rwanda|Kenya|Panama|Ecuador|Peru|Brazil|"
                                   r"Guatemala|Costa Rica|El Salvador|Honduras|Nicaragua|Mexico|Yemen|Indonesia|"
                                   r"Bolivia|Uganda|Tanzania|India|China|Thailand|Vietnam)\b", title, re.I)
            if len(set(country.lower() for country in countries)) == 1:
                result["Origin"] = countries[0]
                evidence.append("Origin from product name")
    if not result["Notes"]:
        heading = soup.find(lambda element: element.name in ["h2", "h3", "h4"]
                            and clean(element.get_text(" ", strip=True)).lower() == "in the cup")
        paragraph = heading.find_next_sibling("p") if heading else None
        if paragraph:
            result["Notes"] = clean(paragraph.get_text(" ", strip=True))[:400]
            evidence.append("Notes from In the cup section")
    if not result['Roast level']:
        short_labels = [block for block in blocks if len(block) < 70]
        for value in ([title, *tags] if isinstance(tags, list) else [title, tag_text]) + short_labels:
            level = re.search(r'\b((?:(?:ultra|very|super|extra)[ -])?(?:light[ -]medium|medium[ -]dark|light|medium|dark))\s+roast\b', str(value), re.I)
            if level:
                result['Roast level'] = level[1]
                evidence.append('Roast level from explicit product label: ' + str(value))
                break
    identity = f"{title} {tag_text} {result['Variety']}"
    if re.search(r"\bfield[ -]blend\b", identity, re.I):
        result["Coffee type"] = "Field blend"
    elif re.search(r"\bblend\b", identity, re.I) or re.search(r"\b(?:our|this|a) (?:\w+ )?blend\b|\b(?:light|medium|dark)(?:[ -](?:light|medium|dark))? roast blend\b", text[:1400], re.I):
        result["Coffee type"] = "Blend"
    elif result["Variety"] or result["Origin"] or re.search(r"single[ -]origin", identity, re.I):
        result["Coffee type"] = "Single origin / lot"
    else:
        result["Coffee type"] = "Unknown"
    # A field blend is not the same thing as a roaster's multi-lot blend.
    result["Rested listing"] = "Yes" if re.search(r"\brested\b", title + " " + tag_text, re.I) else ""
    sentences = [*blocks[:-1], *re.split(r"(?<=[.!?])\s+|[\n\r]+", text)]
    for sentence in sentences:
        if len(sentence) > 400:
            continue
        if (not result["Rest guidance"] and re.search(r"\brest(?:ing)?\b", sentence, re.I)
                and re.search(r"\b(?:days?|weeks?|months?)\b", sentence, re.I)
                and re.search(r"recommend|(?:after|off|from) (?:the )?roast|before brewing|for best results", sentence, re.I)):
            result["Rest guidance"] = sentence
        if not result["Roast schedule"] and re.search(r"\broast(?:ed|ing)?\b", sentence, re.I) and re.search(r"\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|orders?|shipping)\b", sentence, re.I):
            result["Roast schedule"] = sentence
    result["Roast date"] = disclosed_roast_date(result["Roast date"])
    result["Metadata evidence"] = "; ".join(evidence)
    return result


def variant_roast_date(product, variant, metadata):
    """Keep the selected option verbatim; never supply an omitted year."""
    for option in product.get("options", []):
        if re.search(r"roast.*date|date.*roast", option.get("name", ""), re.I):
            return disclosed_roast_date(str(variant.get(f"option{option.get('position')}") or ""))
    match = re.search(r"\(([^()]*roast date[^()]*)\)", product.get("title", ""), re.I)
    return disclosed_roast_date(match[1]) if match else metadata.get("Roast date", "")


@lru_cache(maxsize=4096)
def declared_catalog_fields(description, title='', tags=''):
    """Recover explicit fields from retained source descriptions, not prose mentions."""
    result = extract_metadata(description=description,title=title,tags=tags)
    fields = {field:result[field] for field in FIELDS if result[field] and
              re.search(rf'(?:^|;\s*){re.escape(field)}:',result['Metadata evidence'])}
    if result['Roast level']:
        fields['Roast level'] = result['Roast level']
    if result['Coffee type'] in {'Blend', 'Field blend'}:
        fields['Coffee type'] = result['Coffee type']
    return fields
