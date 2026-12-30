"""Fetch public coffee catalogs. No API keys or language model required."""

from coffee_economics.paths import CONFIG, ROOT

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from functools import lru_cache
import json
from pathlib import Path
import re
import time
import unicodedata
from fractions import Fraction
from urllib.parse import urlparse, urljoin, unquote

from bs4 import BeautifulSoup
import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from coffee_economics.coffee_metadata import DATE_COLUMNS, METADATA_COLUMNS, FIELDS, extract_metadata, variant_roast_date

USER_AGENT = "CoffeeEconomics/2.0 (personal coffee availability comparison)"
COLUMNS = ["Roaster", "State", "Country", "Roaster city", "Bean Name", "Product type", "Product ID", "Variant ID", "Variant", "Price ($)",
           "Currency", "Weight (g)", "Weight source", "Price/Gram", "Available", "URL",
           "Description_Snippet", "Description", "Tags", "Listing status", *METADATA_COLUMNS, *DATE_COLUMNS]
WEIGHT_RE = re.compile(r"(?<![\w./])(\d+\s+\d+/\d+|\d+/\d+|\d+\s*[¼½¾]|[¼½¾]|\d+(?:\.\d+)?|\.\d+)\s*-?\s*(kilograms?|kilos?|kg|grams?|gms?|grs?|g|ounces?|oz|pounds?|lbs?)\b", re.I)
EXCLUDE = re.compile(
    r"\b(subscription|coffee\s+club|give\s+(?:(?:a|one)\s+year|\d+\s+months?)|instant|teas?|matcha|cascara|chocolate|cocoa|soda|milk|"
    r"candles?|merch(?:andise)?|apparel|(?:t[ -]?|sweat)?shirts?|long sleeves?|handbooks?|unroasted|containers?|greeting cards?|hoodies?|hats?|caps?|mugs?|cups?|"
    r"brewers?|grinders?|kettles?|filters?|drippers?|accessor(?:y|ies)|equipment|"
    r"stickers?|posters?|totes?|spoons?|gift(?:\s*(?:cards?|sets?))?|bundles?|samplers?|samples?\s+sets?|"
    r"sets?|packs?|box(?:es|ed)?|trios?|duos?|flights?|kits?|part(?:y|ies)|experiences?|classes?|workshops?|tickets?|green\s+coffee|"
    r"wholesale\w*|dropship|ws|tees?|crewnecks?|socks?|tumblers?|canisters?|carafes?|scales?|pins?|pens?|"
    r"notebooks?|books?|syrups?|toffee|donations?|donate|magnets?|latte|beanie|"
    r"pitchers?|frothing|tampers?|repairs?|brush(?:es)?|gaskets?|cleaners?|soap|jars?|growlers?|capsules?|pods?|cards?|charms?|"
    r"backflush|descal(?:e|er|ing)|quinoa|chia|(?:black|red|pinto|kidney|garbanzo) beans?|chickpeas?|"
    r"aeropress|moccamaster|technivorm|v60|kalita\s+wave|coffee\s+servers?|french\s+press|espresso\s+machines?|coffee\s+makers?|"
    r"jute|steeped|sachets?|single[ -]+serve|concentrate|honor\s+cart|tin\s+sign|can\s+glass|third\s+wave\s+water|"
    r"cold\s+brew\s+(?:cans?|pouches|keg)|coffee\s+blossom\s+honey|minerals?|baristatears|naviduo|roasters?\s+choice)\b", re.I)
EXCLUDE_TYPE = re.compile(r"\b(gear|brewing|drinkware|ceramics?|supplies|logoware|collateral|vinyl|wearables|education|cleaning|pastry|events?|referral|sundry|rtd|chilled|foods?|groceries|grocery|legumes|art|hardware|wines?|spirits?|beers?|teas?|cacao|wares?|parts?|service|nuts?|hoppers?|burrs?|portafilters?|boilers?|solenoids?|valves?|motors?|pumps?|thermostats?|sensors?|green|unroasted)\b", re.I)
MULTIPACK = re.compile(r"\b(?:case\b(?:\s*pack)?|\d+\s*-?\s*(?:bags?\b|p[ak](?:ck)?\b|[x×]\s*-?\s*\d))", re.I)
EXCLUDE_VARIANT = re.compile(r'\b(?:single[ -]+serve|capsules?|pods?|k[ -]?cups?)\b', re.I)


def load_roasters(path=CONFIG / "roasters.json"):
    roasters = json.loads(Path(path).read_text())
    names = set()
    for roaster in roasters:
        if not roaster.get("enabled", True):
            continue
        if roaster.get("type", "shopify") not in {"shopify", "squarespace", "woocommerce", "square_online"}:
            raise ValueError(f"Unsupported scraper for {roaster.get('name')}")
        if not roaster.get("name") or roaster["name"] in names:
            raise ValueError("Roaster names must be nonempty and unique")
        if urlparse(roaster["url"]).scheme != "https":
            raise ValueError("Roaster URLs must use HTTPS")
        names.add(roaster["name"])
    return [r for r in roasters if r.get("enabled", True)]


def get_base_url(url):
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}"


def parse_weight(text):
    # Roast-machine/batch profiles are not the selected retail bag's net size.
    text = re.sub(WEIGHT_RE.pattern + r'\s+(?:profile|(?:roast(?:ing)?\s+)?batch(?:\s+(?:size|profile))?)\b', ' ', str(text), flags=re.I)
    match = WEIGHT_RE.search(text)
    if not match:
        return 0.0
    value, unit = match[1].strip(), match[2].lower()
    try:
        if value[-1] in '¼½¾':
            amount = float(value[:-1].strip() or 0) + {'¼': .25, '½': .5, '¾': .75}[value[-1]]
        else:
            amount = sum(float(Fraction(part)) for part in value.split())
    except (ValueError, ZeroDivisionError):
        return 0.0
    multiplier = 1000 if unit.startswith("k") else 28.349523125 if unit.startswith(("oz", "ounce")) else 453.59237 if unit.startswith(("lb", "pound")) else 1
    return amount * multiplier


def variant_weight(product, variant):
    # Shopify grams can include packaging, or even be identical for every bag size.
    for value, source in [(variant.get("title", ""), "variant label"),
                          (product.get("title", ""), "product title")]:
        weight = parse_weight(value)
        if weight:
            return weight, source
    if any(parse_weight(other.get('title', '')) for other in product.get('variants', [])):
        # A generic description cannot assign another size's weight to this option.
        return 0.0, 'unknown'
    weight, source = description_weight(product.get('body_html') or '', product.get('title', ''))
    if weight:
        return weight, source
    if source == 'ambiguous package size':
        return 0.0, 'unknown'
    tags=product.get('tags') or []
    if isinstance(tags,str):tags=tags.split(',')
    declared={round(parse_weight(tag.strip()),3) for tag in tags if WEIGHT_RE.fullmatch(tag.strip())}
    if len(declared)==1:
        return declared.pop(), 'net weight tag'
    try:
        weight = float(variant.get("grams") or 0)
        return (weight, "Shopify grams") if weight > 0 else (0.0, "unknown")
    except (ValueError, TypeError):
        return 0.0, "unknown"


def package_weight(value):
    """Read one declared size, preferring an equivalent explicit metric amount."""
    first = WEIGHT_RE.match(value.strip())
    if not first:
        return 0.0
    weight = parse_weight(first[0])
    equivalent = re.match(r'\s*(?:\(\s*|/\s*|=\s*)(' + WEIGHT_RE.pattern + r')', value.strip()[first.end():])
    if not equivalent:
        return weight
    second = WEIGHT_RE.fullmatch(equivalent[1])
    other = parse_weight(second[0])
    if not weight or abs(weight - other) / weight > 0.05:
        return 0.0  # Multiple sizes or contradictory units, not one net weight.
    return other if second[2].lower().startswith(('g', 'k')) else weight


@lru_cache(maxsize=2048)
def description_weight(html, title=''):
    soup = BeautifulSoup(html, 'html.parser')
    text = soup.get_text(' ', strip=True)
    if re.search(r'\b(?:one|1)\s+real\s+(?:16\s*oz\.?\s+)?(?:pound|lb)\b', text, re.I):
        return 453.592, 'description net weight'
    labels = list(re.finditer(r'\b(?:net\s*(?:weight|wt\.?)|(?:bag|package|pack)\s*(?:size|weight)|all (?:bags|tins|tubes) (?:are|contain))\s*[:=-]?\s*(?=\d|\.\d)', text, re.I))
    if labels:
        sizes = {round(package_weight(text[label.end():]), 3) for label in labels
                 if not re.search(r'\bshipping\s*$', text[max(0,label.start()-20):label.start()], re.I)}
        if len(sizes) == 1 and 0 not in sizes:
            return sizes.pop(), 'description net weight'
        return 0.0, 'ambiguous package size'
    standalone = {round(parse_weight(el.get_text(' ', strip=True)), 6)
                  for el in soup.find_all(['p', 'li', 'h3', 'h4'])
                  if WEIGHT_RE.fullmatch(el.get_text(' ', strip=True).strip(' .'))
                  and not re.search(r'\b(?:shipping|recipe|brew guide|dose|water)\b', el.parent.get_text(' ', strip=True)[:200], re.I)}
    # A complete, short package declaration is usable; a sentence about buying
    # green coffee in 60kg sacks or other available sizes is not the retail SKU.
    blocks = [el.get_text(' ', strip=True) for el in soup.find_all(['p', 'li', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6'])
              if not re.search(r'\b(?:shipping|recipe|brew guide|dose|water)\b', el.parent.get_text(' ', strip=True)[:200], re.I)]
    if not blocks:
        blocks = [text]
    packages = {round(parse_weight(block), 6) for block in blocks if re.fullmatch(
        WEIGHT_RE.pattern + r'\s*(?:bags?|tins?|tubes?|(?:of\s+)?whole[ -]+bean\s+coffee)\.?', block, re.I)}
    sizes = standalone | packages
    if len(sizes) == 1:
        return sizes.pop(), 'description size label' if standalone else 'description package label'
    if len(sizes) > 1:
        return 0.0, 'ambiguous package size'
    first = soup.find(['p', 'h1', 'h2', 'h3'])
    opening = first.get_text(' ', strip=True) if first else text[:120]
    title = title.strip()
    if title and opening.casefold().startswith(title.casefold()):
        suffix = opening[len(title):].strip(' -–:|')
        if WEIGHT_RE.match(suffix):
            return parse_weight(suffix), 'description product heading'
    return 0.0, 'unknown'


def variant_labels_by_url(raw):
    labels = {}
    if 'Variant' in raw and 'URL' in raw:
        for url, label in zip(raw['URL'].fillna(''), raw['Variant'].fillna('')):
            labels.setdefault(url, set()).add(str(label))
    return labels


def resolved_weight(row, variant_labels=()):
    """Revalidate retained description-derived sizes without changing observations."""
    source = str(row.get('Weight source', '') or '')
    original = row.get('Weight (g)', 0)
    labeled = parse_weight(row.get('Variant', ''))
    if labeled:
        return round(labeled, 3), 'variant label'
    if source == 'product title' and parse_weight(row.get('Bean Name', '')):
        return round(parse_weight(row['Bean Name']), 3), source
    if source in {'', 'unknown', 'Shopify grams'} or 'description' in source:
        product = {'title': str(row.get('Bean Name', '') or ''),
                   'body_html': str(row.get('Description', '') or ''),
                   'tags':str(row.get('Tags','') or ''),
                   'variants': [{'title': label} for label in variant_labels]}
        weight, evidence = variant_weight(product, {'title': str(row.get('Variant', '') or '')})
        if weight:
            return round(weight, 3), evidence
        if (source.endswith('description package size') or
                description_weight(product['body_html'], product['title'])[1] == 'ambiguous package size'):
            return 0.0, 'unknown'  # The old broad narrative match is not evidence.
    return original, source


def is_coffee(product, trusted_collection=False):
    title = str(product.get("title") or "").strip()
    if not title:
        return False
    kind = product.get("product_type", "") or ""
    tags = product.get("tags") or []
    if isinstance(tags, str):
        tags = tags.split(",")
    excluded_tags = {"wholesale", "bundles", "bundle", "classes", "events", "ceramics", "merch", "subscriptions", "subscription", 'archive', 'archived', 'coffee-archive', 'equipment', 'accessory', 'accessories', 'serving'}
    normalized_tags = {str(tag).strip().lower() for tag in tags}
    if any(re.sub(r'[^a-z0-9]', '', tag) in {'quoteonly', 'offlineonly', 'requestquote', 'calltoorder'} for tag in normalized_tags):
        return False
    if any(re.match(r'^(?:equipment(?: & accessories)?|espresso machines?|coffee brewers?)\s*:',tag,re.I) for tag in normalized_tags):
        return False
    if re.search(r'\b(?:green[ _-]+coffee|unroasted)\b', f'{title} {kind} {" ".join(tags)}', re.I):
        return False
    if any(re.fullmatch(r'retail (?:whole[ -]?bean )?coffee',tag) for tag in normalized_tags):
        normalized_tags.discard('wholesale')
    if normalized_tags & excluded_tags or any(tag.startswith(("wholesale-only", "dropship")) for tag in normalized_tags):
        return False
    if re.search(r'archiv',str(product.get('template_suffix','')),re.I):
        return False
    if re.search(r'\b(?:e2e[ -]+test|(?:espresso[ -]+)?cleaning[ -]+tablets?|cappuccino[ -]+mix|oatmilk|oat[ -]+milk|granulated[ -]+sugar|coffee[ -]+creamer|(?:caramel|chocolate)[ -]+sauce)\b', title, re.I):
        return False
    if EXCLUDE.search(title) or EXCLUDE.search(kind) or EXCLUDE_TYPE.search(kind) or MULTIPACK.search(title):
        return False
    if re.search(r'\bcacao\b',title,re.I) and not re.search(r'\bcoffees?\b',kind,re.I):
        return False
    text = BeautifulSoup(product.get("body_html") or "", "html.parser").get_text(" ", strip=True)
    if re.search(r'\b(?:mineral concentrates?|water mineral drops?)\b', text[:400], re.I):
        return False
    if re.search(r'\b(?:Camellia (?:sinensis|taliensis)|Yunnan large leaf)\b', text, re.I):
        return False
    if re.search(r'\b(?:local shops? use only|this (?:class|course|workshop)|in this (?:class|course|workshop))\b', title + ' ' + text, re.I):
        return False
    if re.search(r'\(\d+\s+pages\)', text[:120], re.I):
        return False
    if (re.search(r'\bbooks?\b', text[:400], re.I) and
            re.search(r'\b(?:series [ivx]+|hardcover|paperback|isbn)\b', text[:400], re.I)):
        return False
    if re.search(r'\b(?:espresso (?:parts )?cleaner|coffee equipment cleaner|cleaning (?:powder|tablets?))\b', text, re.I):
        return False
    if re.search(r'\byou can choose either\b.{0,160}\bmonthly subscription\b', text, re.I):
        return False
    if re.search(r'\b(?:includes|contains|containing|all)\s+(?:two|three|four|five|six|\d+).{0,70}\b(?:bags|packs|signature blends)\b', text, re.I):
        return False
    if re.search(r"\b(?:ready[ -]to[ -]drink|freshly brewed coffee|ready to serve|paper filters?|(?:bundle|box|set) (?:includes|contains)|\d+\s*[×x]\s*\d+\s*(?:g|kg)\b)", text, re.I):
        return False
    if trusted_collection or re.search(r"\b(coffee|beans?|espresso)\b", kind, re.I):
        return True
    # Blank product types are common. Require coffee evidence, not just a weight.
    tags = " ".join(tags)
    return bool(re.search(r"\b(coffee|espresso|roasted|variet(?:y|ies)|cultivar|washed|gesha|bourbon)\b", f"{title} {tags} {text}", re.I))


def product_rows(product, roaster, currency, fetched_at):
    if not is_coffee(product, roaster.get("coffee_collection", False)):
        return []
    description = BeautifulSoup(product.get("body_html") or "", "html.parser").get_text(" ", strip=True)
    metadata = extract_metadata(product.get("body_html") or "", product.get("title", ""), product.get("tags", []))
    variants = [v for v in product.get("variants", []) if not MULTIPACK.search(v.get("title", ""))
                and not EXCLUDE_VARIANT.search(v.get("title", ""))]
    # Prefer whole bean over grind choices; retain all bag sizes and sold-out variants.
    whole = re.compile(r"\bwhole(?:[\s-]*beans?)?\b", re.I)
    grind_positions = [option.get('position', index) for index, option in enumerate(product.get('options', []), 1)
                       if re.search(r'\bgrind\b', option.get('name', ''), re.I)]
    positions = [position for position in grind_positions
                 if any(whole.search(str(v.get(f'option{position}', ''))) for v in variants)]
    if not positions:
        positions = [option.get('position', index) for index, option in enumerate(product.get('options', []), 1)
                     if any(whole.fullmatch(str(v.get(f'option{option.get("position", index)}', '')).strip()) for v in variants)]
    if positions:
        variants = [v for v in variants if all(whole.search(str(v.get(f'option{position}', ''))) for position in positions)]
    elif any(whole.search(v.get("title", "")) for v in variants):
        variants = [v for v in variants if whole.search(v.get("title", ""))]
    rows = []
    for variant in variants:
        if MULTIPACK.search(variant.get("title", "")) or EXCLUDE_VARIANT.search(variant.get('title', '')):
            continue
        try:
            price = float(variant.get("price") or 0)
        except (ValueError, TypeError):
            continue
        if not 0 < price < float("inf"):
            continue
        weight, weight_source = variant_weight(product, variant)
        tags = product.get("tags") or []
        rows.append({
            "Roaster": roaster["name"], "State": roaster.get("state", ""),
            "Product type": product.get('product_type', ''),
            "Roaster city": roaster.get('city', ''),
            "Country": roaster.get("country", ""), "Bean Name": product.get("title", ""),
            "Product ID": str(product.get("id", product.get("handle", ""))),
            "Variant ID": str(variant.get("id", variant.get("title", ""))),
            "Variant": variant.get("title", ""), "Price ($)": price, "Currency": currency,
            "Weight (g)": round(weight, 3), "Weight source": weight_source,
            "Price/Gram": price / weight if weight else None,
            "Available": variant.get("available") is True,
            "Listing status": 'Catalog only',
            "URL": product.get("source_url") or f"{get_base_url(roaster['url'])}/products/{product.get('handle', '')}",
            "Description_Snippet": description[:200], "Description": description,
            "Tags": ", ".join(tags) if isinstance(tags, list) else tags,
            **metadata,
            "Roast date": variant_roast_date(product, variant, metadata),
            "Published At": product.get("published_at", ""), "Updated At": product.get("updated_at", ""),
            "Fetched At": fetched_at, "Page Checked At": "", "Page status": "Not checked",
        })
    return rows


class FetchBudgetExceeded(requests.Timeout):
    """The per-roaster request budget has been used up."""


class CatalogSession(requests.Session):
    def __init__(self, budget_seconds=180):
        super().__init__()
        self.deadline = time.monotonic() + budget_seconds

    def request(self, method, url, **kwargs):
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise FetchBudgetExceeded('Roaster fetch budget exhausted')
        # Bound both connection setup and reads; do not repeat a timed-out read.
        requested = kwargs.get('timeout', 20)
        connect, read = requested if isinstance(requested, tuple) else (5, requested)
        kwargs['timeout'] = (min(connect, 5, remaining), min(read, 20, remaining))
        return super().request(method, url, **kwargs)


def make_session(budget_seconds=180):
    session = CatalogSession(budget_seconds)
    session.headers["User-Agent"] = USER_AGENT
    retry = Retry(total=1, connect=1, read=0, status=0, backoff_factor=0.5,
                  allowed_methods=["GET"], respect_retry_after_header=False)
    session.mount("https://", HTTPAdapter(max_retries=retry))
    return session


def fetch_roaster(roaster, session, delay=0.5, details=True):
    """Return a complete catalog or raise; never publish a half-fetched catalog."""
    if roaster.get('type') == 'square_online':
        from coffee_economics.storefronts import fetch_square_online
        return fetch_square_online(roaster, session, delay, details)
    if roaster.get("type") == "squarespace":
        from coffee_economics.storefronts import fetch_squarespace
        return fetch_squarespace(roaster, session, delay, details)
    if roaster.get('type') == 'woocommerce':
        from coffee_economics.storefronts import fetch_woocommerce
        return fetch_woocommerce(roaster, session, delay, details)
    base = get_base_url(roaster["url"])
    metadata = session.get(f"{base}/meta.json", timeout=30)
    metadata.raise_for_status()
    shop = metadata.json()
    currency = str(shop.get("currency", "")).upper()
    roaster = dict(roaster, city=shop.get('city', ''), state=shop.get("province", ""), country=shop.get("country", ""))
    if not re.fullmatch(r"[A-Z]{3}", currency):
        raise ValueError("Missing catalog currency")
    path = urlparse(roaster["url"]).path.rstrip("/")
    current_handles = current_collection_handles(roaster, session) if roaster.get('current_product_selector') else None
    catalog = f"{base}{path}/products.json" if "/collections/" in path else f"{base}/products.json"
    seen, rows = set(), []
    fetched_at = datetime.now(timezone.utc).isoformat()
    for page in range(1, 101):
        response = session.get(catalog, params={"limit": 250, "page": page}, timeout=30)
        response.raise_for_status()
        products = response.json().get("products")
        if not isinstance(products, list):
            raise ValueError("Catalog did not contain a products list")
        if not products:
            if page == 1:
                raise ValueError("Empty catalog; check the configured collection URL")
            if details or roaster.get('public_variant_selector'):
                enrich_pages(rows, session, delay, roaster)
            return rows
        ids = {str(p["id"]) for p in products}
        if ids & seen:
            raise ValueError("Catalog repeated products during pagination")
        seen.update(ids)
        for product in products:
            offers = product_rows(product, roaster, currency, fetched_at)
            if current_handles is not None:
                for row in offers:
                    listed = product.get('handle') in current_handles
                    row['Listing status'] = 'Current collection' if listed else 'Not in current collection'
                    if not listed:
                        row['Available'] = False
            rows.extend(offers)
        time.sleep(delay)
        if len(products) < 250:
            if details or roaster.get('public_variant_selector'):
                enrich_pages(rows, session, delay, roaster)
            return rows
    raise ValueError("Catalog exceeded 100 pages")


def current_collection_handles(roaster, session):
    """Optional storefront adapter: a current shop card, not JSON stock, gates listings."""
    url, seen, handles = roaster['url'], set(), set()
    for _ in range(50):
        if url in seen:
            raise ValueError('Current collection repeated a page')
        seen.add(url)
        response = session.get(url, timeout=30)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, 'html.parser')
        main = soup.find('main') or soup
        links = main.select(roaster['current_product_selector'])
        page_handles = {urlparse(link.get('href','')).path.split('/products/',1)[1].strip('/')
                        for link in links if '/products/' in urlparse(link.get('href','')).path}
        if not page_handles:
            raise ValueError('No current shop product cards found; refusing unverified catalog')
        handles.update(page_handles)
        next_page = main.select_one('a[rel="next"]')
        if not next_page:
            return handles
        url = urljoin(url,next_page['href'])
        if get_base_url(url) != get_base_url(roaster['url']):
            raise ValueError('Current collection pagination changed host')
    raise ValueError('Current collection exceeded 50 pages')


def page_listing_status(soup, requested_url, final_url=None):
    """Definite archive, redirect or locked-page signals override catalog availability."""
    canonical = soup.find('link',rel='canonical')
    urls = [final_url or requested_url, canonical.get('href','') if canonical else '']
    if any(re.search(r'/(?:pages|collections)/(?:coffee-)?archiv(?:e|ed)(?:/|$)',urlparse(url).path,re.I) for url in urls):
        return 'Archived'
    normalize_path = lambda value: unicodedata.normalize('NFC',unquote(urlparse(value).path)).rstrip('/')
    requested_path = normalize_path(requested_url)
    for url in urls:
        if url and normalize_path(url) != requested_path:
            return 'Redirected listing'
    main = soup.find('main') or soup
    headings = [element.get_text(' ',strip=True) for element in main.find_all(['h1','h2'])]
    if any(re.search(r'^(?:archived(?: coffee)?|coffee archive|locked|this coffee is no longer available)$',text,re.I) for text in headings):
        return 'Archived' if any('archiv' in text.lower() for text in headings) else 'Unavailable page'
    if re.search(r"you (?:don't|do not) have permission to (?:view|access) this (?:page|content)",main.get_text(' ',strip=True),re.I):
        return 'Unavailable page'
    return ''


def enrich_pages(rows, session, delay, roaster=None):
    """Fetch stocked products; configured purchase-form verification is mandatory."""
    by_url = {}
    public_selector = (roaster or {}).get('public_variant_selector')
    for row in rows:
        by_url.setdefault(row["URL"], []).append(row)
    for url, offers in by_url.items():
        if not any(row["Available"] for row in offers):
            continue
        try:
            response = session.get(url, timeout=20)
            response.raise_for_status()
            soup = BeautifulSoup(response.text, "html.parser")
            if public_selector:
                public_ids = {option.get('value') for option in soup.select(public_selector) if option.get('value')}
                if not public_ids:
                    raise ValueError('Public purchase variants could not be verified')
                for row in offers:
                    listed = row['Variant ID'] in public_ids
                    row['Listing status'] = 'Public purchase option' if listed else 'Not in public purchase form'
                    if not listed:
                        row['Available'] = False
            # Avoid recommendations, cart contents, and site navigation contaminating metadata.
            main = soup.find("main")
            content = main or soup
            for widget in content.select('product-recommendations, .product-recommendations, [data-product-recommendations], .related-products, .related.products, .complementary-products, cart-drawer, .cart-drawer'):
                widget.decompose()
            final_url = response.url if isinstance(getattr(response,'url',None),str) else url
            listing_status = page_listing_status(soup,url,final_url)
            if listing_status:
                for row in offers:
                    row['Available'] = False
                    row['Listing status'] = listing_status
                    row['Page status'] = 'Excluded: ' + listing_status
                    row['Page Checked At'] = datetime.now(timezone.utc).isoformat()
                continue
            canonical = soup.find("link", rel="canonical")
            if canonical and not urlparse(canonical.get("href", "")).path.rstrip("/").endswith(urlparse(url).path.rstrip("/")):
                raise ValueError("Product page redirected to a different listing")
            if not canonical and not content.find(["h1", "h2"]) and not soup.select_one('meta[property="og:type"][content="product"]'):
                raise ValueError("No product heading; page could not be verified")
            actual = extract_metadata(str(content), offers[0]["Bean Name"], offers[0]["Tags"])
            checked_at = datetime.now(timezone.utc).isoformat()
            for row in offers:
                if row.get('Weight source') in {'unknown', 'Shopify grams', ''} and not any(parse_weight(other.get('Variant', '')) for other in offers):
                    description = content.select_one('.product__description, .product-description, .product-item-description, .product-single__description, .product-meta__description, [data-product-description]') or content
                    weight, source = variant_weight({'title': row['Bean Name'], 'body_html': str(description)}, {'title': row['Variant']})
                    if weight and source != 'Shopify grams':
                        row.update({'Weight (g)': round(weight, 3), 'Weight source': 'product page: ' + source,
                                    'Price/Gram': row['Price ($)'] / weight})
                catalog_evidence = str(row.get('Metadata evidence',''))
                for key, value in actual.items():
                    if key in FIELDS and row.get(key) and re.search(rf'(?:^|;\s*){re.escape(key)}(?::| from (?:technical label|product summary):)',catalog_evidence):
                        continue
                    if value and (key != "Roast date" or not row[key]):
                        row[key] = catalog_evidence + '; Page: ' + value if key == 'Metadata evidence' else value
                row["Page Checked At"] = checked_at
                row["Page status"] = "Checked"
        except FetchBudgetExceeded:
            if public_selector:
                raise ValueError('Request budget exhausted before required public purchase checks completed')
            # Catalog prices/stock are complete. Only optional page enrichment stops.
            for remaining_offers in by_url.values():
                for row in remaining_offers:
                    if row.get('Page status') == 'Not checked':
                        row['Page status'] = 'Not checked: roaster fetch budget exhausted'
            return
        except (requests.RequestException, ValueError) as error:
            if public_selector:
                raise ValueError(f'Required public purchase check failed for {url}: {error}') from error
            for row in offers:
                row["Page status"] = f"Failed: {error}"
                response = getattr(error,'response',None)
                if response is not None and response.status_code in [404,410]:
                    row['Available'] = False
                    row['Listing status'] = 'Unavailable page'
                    row['Page Checked At'] = datetime.now(timezone.utc).isoformat()
        time.sleep(delay)


def collect(roasters, delay=0.5, details=True, workers=8, roaster_timeout=180):
    if not 1 <= workers <= 16 or not 0 < roaster_timeout < float('inf'):
        raise ValueError('Use 1–16 workers and a positive finite roaster timeout')
    def check(roaster):
        started = time.monotonic()
        with make_session(roaster_timeout) as session:
            try:
                result = fetch_roaster(roaster, session, delay, details=details)
                if not result:
                    raise ValueError("No coffee variants found; check filters or collection")
                status = {"roaster": roaster["name"], "status": "ok", "variants": len(result),
                                 "available": sum(r["Available"] for r in result), "currency": result[0]["Currency"],
                                 "checked_at": datetime.now(timezone.utc).isoformat(),
                                 "pages_checked": len({r["URL"] for r in result if r.get("Page status") == "Checked"}),
                                 "pages_failed": len({r["URL"] for r in result if r.get("Page status", "").startswith("Failed:")}),
                                 "pages_skipped": len({r["URL"] for r in result if r.get('Page status', '').endswith('fetch budget exhausted')}),
                                 "elapsed_seconds": round(time.monotonic() - started, 1)}
                return result, status
            except (requests.RequestException, ValueError, TypeError, KeyError) as error:
                return [], {"roaster": roaster["name"], "status": "failed", "error": str(error),
                            "checked_at": datetime.now(timezone.utc).isoformat(),
                            "elapsed_seconds": round(time.monotonic() - started, 1)}
    rows, statuses = [], []
    print(f'Fetching {len(roasters)} roasters with {workers} workers; {roaster_timeout:g}s request budget per roaster…', flush=True)
    # Independent sessions; each host still receives sequential, paced requests.
    completed = {}
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {executor.submit(check, roaster): index for index, roaster in enumerate(roasters)}
        for future in as_completed(futures):
            result, status = future.result()
            completed[futures[future]] = result, status
            detail = (f"{status['variants']} variants; {status['pages_checked']} pages checked; "
                      f"{status['pages_failed']} failed; {status['pages_skipped']} skipped") if status['status'] == 'ok' else status['error']
            print(f"[{len(completed)}/{len(roasters)}] {status['roaster']}: {detail} ({status['elapsed_seconds']:g}s)", flush=True)
    for index in sorted(completed):
        result, status = completed[index]
        rows.extend(result)
        statuses.append(status)
    return pd.DataFrame(rows, columns=COLUMNS), statuses


def save_snapshot(df, statuses, directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
    path = directory / f"raw_data_{stamp}.csv"
    df.to_csv(path, index=False)
    path.with_suffix(".status.json").write_text(json.dumps(statuses, indent=2) + "\n")
    return path


def run_scraper():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--roasters", type=Path, default=CONFIG / "roasters.json")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--no-details", action="store_true", help="Catalog only; skip product-page metadata checks")
    parser.add_argument('--workers', type=int, choices=range(1, 17), default=8, metavar='1..16')
    parser.add_argument('--roaster-timeout', type=float, default=180, help='Per-roaster request budget in seconds (default: 180)')
    args = parser.parse_args()
    if not 0 < args.roaster_timeout < float('inf'):
        parser.error('--roaster-timeout must be positive and finite')
    df, statuses = collect(load_roasters(args.roasters), details=not args.no_details,
                           workers=args.workers, roaster_timeout=args.roaster_timeout)
    if df.empty:
        print(json.dumps(statuses, indent=2))
        return 1
    print(f"Saved {len(df)} variants to {save_snapshot(df, statuses, args.data_dir)}")
    return 2 if any(s["status"] == "failed" for s in statuses) else 0


if __name__ == "__main__":
    raise SystemExit(run_scraper())
