"""Public Squarespace commerce adapter and storefront discovery."""

from datetime import datetime, timezone
import re
from html import unescape
import time
from urllib.parse import urljoin, urlsplit, urlencode, parse_qsl, urlunsplit

from bs4 import BeautifulSoup
import requests


def json_url(url):
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query))
    query['format'] = 'json'
    return urlunsplit((*parts[:3], urlencode(query), ''))


def squarespace_catalog(payload):
    return (isinstance(payload, dict) and isinstance(payload.get('items'), list)
            and payload.get('collection', {}).get('type') == 13)


def discover(url, session, name=None):
    """Probe platform metadata, then published storefront links; never crawl a site."""
    from coffee_economics.scrape import get_base_url
    base = get_base_url(url)
    response = session.get(base + '/meta.json', timeout=30)
    shop = None
    try:
        response.raise_for_status()
        shop = response.json()
    except (requests.RequestException, ValueError):
        pass
    if isinstance(shop, dict) and shop.get('name'):
        path = urlsplit(url).path
        return {'name': (name or shop['name']).strip(), 'url': url if path.startswith('/collections/') else base,
                'city': shop.get('city', ''), 'state': shop.get('province', ''), 'country': shop.get('country', ''),
                'location_source': base + '/meta.json'}
    response = session.get(url, timeout=30)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, 'html.parser')
    text = response.text.lower()
    if 'squarespace' in text:
        candidates = [url]
        for link in soup.select('a[href]'):
            candidate = urljoin(url, link['href']).split('#')[0].split('?')[0]
            if (urlsplit(candidate).netloc == urlsplit(url).netloc
                    and re.search(r'/(?:shop|store|coffee-shop|coffees?)/?$', urlsplit(candidate).path)):
                candidates.append(candidate)
        for candidate in list(dict.fromkeys(candidates))[:8]:
            result = session.get(json_url(candidate), timeout=30)
            try:
                result.raise_for_status()
                payload = result.json()
            except (requests.RequestException, ValueError):
                continue
            if squarespace_catalog(payload):
                title = payload.get('website', {}).get('siteTitle', '').strip()
                result = {'name': name or title or urlsplit(url).hostname,
                          'url': candidate, 'type': 'squarespace'}
                location = payload.get('website', {}).get('location') or {}
                from coffee_economics.roaster_locations import coordinates_valid
                if (location.get('addressLine1') or location.get('addressLine2')) and coordinates_valid(location.get('mapLat'), location.get('mapLng')):
                    result.update(latitude=location['mapLat'], longitude=location['mapLng'],
                                  location_accuracy='storefront map', location_source=json_url(candidate))
                address = location.get('addressLine2', '').split(',')
                if len(address) >= 2:
                    result.update(city=address[0].strip(), state=address[1].strip(),
                                  country=location.get('addressCountry', ''))
                if result.get('country') and not re.fullmatch(r'[A-Za-z]{2}',str(result['country'])):
                    if re.fullmatch(r'\d{5}(?:-\d{4})?',str(result['country'])):
                        result['postal_code'] = str(result['country'])
                    result['country'] = ''
                return result
        raise ValueError('Squarespace detected, but no public shop collection was found; supply its shop URL')
    if '__bootstrap_state__' in text and ('square' in text or 'weebly' in text):
        raise ValueError('Square Online detected; its catalog needs a separate adapter. No supported priced bean catalog was found; nothing added')
    if 'woocommerce' in text:
        endpoint = base + '/wp-json/wc/store/v1/products'
        result = session.get(endpoint, params={'per_page': 1}, timeout=30)
        result.raise_for_status()
        if not isinstance(result.json(), list):
            raise ValueError('WooCommerce detected, but no public Store API catalog found')
        site_name = soup.select_one('meta[property="og:site_name"]')
        return {'name': name or (site_name.get('content') if site_name else urlsplit(url).hostname),
                'url': base, 'type': 'woocommerce'}
    raise ValueError('No supported public catalog found (supported: Shopify, Squarespace and WooCommerce Store API); a platform adapter is needed')


def iso_date(value):
    try:
        return datetime.fromtimestamp(float(value) / 1000, timezone.utc).isoformat()
    except (ValueError, TypeError, OverflowError):
        return ''


def squarespace_product(item, base, currency):
    """Translate declared variant prices/stock; shipping weight is deliberately unused."""
    content = item.get('structuredContent') or {}
    variants = []
    ordering = content.get('variantOptionOrdering') or list((next(iter(content.get('variants', [])), {}).get('attributes') or {}).keys())
    for variant in content.get('variants', []):
        sale = variant.get('onSale') is True
        money = variant.get('salePriceMoney' if sale else 'priceMoney')
        if money:
            if money.get('currency') != currency:
                raise ValueError('Variant currency does not match store currency')
            price = money.get('value')
        else:
            cents = variant.get('salePrice' if sale else 'price')
            price = float(cents) / 100 if cents is not None else None
        labels = [str(option.get('value', '')) for option in variant.get('optionValues', [])]
        if not labels:
            labels = list(map(str, (variant.get('attributes') or {}).values()))
        attributes = dict(variant.get('attributes') or {})
        attributes.update({v.get('optionName'):v.get('value') for v in variant.get('optionValues', [])})
        variants.append({'id': variant.get('id', ''), 'title': ' / '.join(labels), 'price': price,
                         'available': variant.get('unlimited') is True or float(variant.get('qtyInStock') or 0) > 0,
                         **{f'option{index}':attributes.get(name, '') for index, name in enumerate(ordering, 1)}})
    source_url = urljoin(base, item.get('fullUrl', ''))
    if urlsplit(source_url).netloc != urlsplit(base).netloc or not item.get('fullUrl'):
        raise ValueError('Product URL missing or changed host')
    return {'id': item.get('id'), 'title': item.get('title', ''), 'source_url': source_url,
            'product_type': item.get('coffee_product_type', ''),
            'options': [{'name': name, 'position': index} for index, name in enumerate(ordering, 1)],
            'body_html': item.get('excerpt') or item.get('body') or '', 'variants': variants,
            'tags': item.get('tags') or [], 'published_at': iso_date(item.get('publishOn')),
            'updated_at': iso_date(item.get('updatedOn'))}


def fetch_squarespace(roaster, session, delay=0.5, details=True):
    from coffee_economics.scrape import enrich_pages, get_base_url, product_rows
    url, seen_pages, seen_products, rows = roaster['url'], set(), set(), []
    base = get_base_url(url)
    fetched = datetime.now(timezone.utc).isoformat()
    for _ in range(100):
        endpoint = json_url(url)
        if endpoint in seen_pages or get_base_url(endpoint) != base:
            raise ValueError('Squarespace pagination repeated a page or changed host')
        seen_pages.add(endpoint)
        response = session.get(endpoint, timeout=30)
        response.raise_for_status()
        payload = response.json()
        if not squarespace_catalog(payload):
            raise ValueError('Not a public Squarespace shop collection')
        currency = payload.get('websiteSettings', {}).get('storeSettings', {}).get('defaultCurrency', '')
        if not re.fullmatch(r'[A-Z]{3}', currency):
            raise ValueError('Missing Squarespace store currency')
        coffee_categories = set()
        def visit(categories):
            for category in categories:
                if re.fullmatch(r'(?:retail )?coffees?|single origins?|blends', category.get('displayName', ''), re.I):
                    coffee_categories.add(category['id'])
                visit(category.get('children', []))
        visit((payload.get('nestedCategories') or {}).get('categories', []))
        for item in payload['items']:
            if item.get('id') in seen_products:
                raise ValueError('Squarespace repeated products during pagination')
            seen_products.add(item.get('id'))
            if coffee_categories.intersection(item.get('categoryIds', [])):
                item = dict(item, coffee_product_type='Coffee')
            rows.extend(product_rows(squarespace_product(item, base, currency), roaster, currency, fetched))
        pagination = payload.get('pagination') or {}
        next_page = pagination.get('nextPageUrl') or pagination.get('nextPage')
        if not next_page:
            if details:
                enrich_pages(rows, session, delay)
            return rows
        if not isinstance(next_page, str):
            raise ValueError('Unrecognized Squarespace pagination; refusing a partial catalog')
        url = urljoin(url, next_page)
        time.sleep(delay)
    raise ValueError('Squarespace catalog exceeded 100 pages')


def woo_variants(product, soup):
    """Prices for variable products must come from their actual purchase form."""
    import json
    if product.get('type') == 'variable':
        form = soup.select_one('[data-product_variations]')
        variants = json.loads(form.get('data-product_variations', 'null')) if form else None
        if not isinstance(variants, list) or not variants:
            raise ValueError(f'No public variant prices for {product["name"]}; refusing a partial catalog')
        rows = []
        for variant in variants:
            # PHP encodes an empty attribute map as [] on some storefronts.
            attributes = variant.get('attributes') or {}
            if not isinstance(attributes, dict):
                raise ValueError(f'Unrecognized variant attributes for {product["name"]}; refusing a partial catalog')
            rows.append({'id':variant['variation_id'], 'title':' / '.join(str(value) for value in attributes.values()),
                         'price':variant.get('display_price'), 'available':product.get('is_in_stock') is True and
                         variant.get('is_in_stock') is True and variant.get('variation_is_active') is True and variant.get('is_purchasable') is True})
        return rows
    prices = product['prices']
    return [{'id': product['id'], 'title': product.get('variation', ''),
             'price': float(prices['price']) / 10 ** int(prices['currency_minor_unit']),
             'available': product.get('is_in_stock') is True and product.get('is_purchasable') is True}]


def fetch_woocommerce(roaster, session, delay=0.5, details=True):
    from coffee_economics.coffee_metadata import extract_metadata
    from coffee_economics.scrape import EXCLUDE, get_base_url, is_coffee, page_listing_status, product_rows
    base, rows, seen = get_base_url(roaster['url']), [], set()
    fetched = datetime.now(timezone.utc).isoformat()
    for page in range(1, 101):
        response = session.get(base + '/wp-json/wc/store/v1/products', params={'per_page': 100, 'page': page}, timeout=30)
        response.raise_for_status()
        products = response.json()
        if not isinstance(products, list):
            raise ValueError('No public WooCommerce Store API products list')
        for product in products:
            product['name'] = unescape(product['name'])
            if product['id'] in seen:
                raise ValueError('WooCommerce pagination repeated products')
            seen.add(product['id'])
            if product.get('parent') or EXCLUDE.search(product['name']):
                continue
            url = product['permalink']
            if get_base_url(url) != base:
                raise ValueError('WooCommerce product changed host')
            detail = session.get(url, timeout=30)
            detail.raise_for_status()
            soup = BeautifulSoup(detail.text, 'html.parser')
            status = page_listing_status(soup, url, detail.url if isinstance(detail.url, str) else url)
            if status:
                continue
            # Isolate technical product fields, excluding recipes and related products.
            content = soup.select_one('.woocommerce-product-details__short-description')
            if not content:
                label = soup.find(string=re.compile(r'^\s*Roast\s*Level\s*:?\s*$', re.I))
                content = label.find_parent('div') if label else None
            body = (product.get('short_description') or '') + (product.get('description') or '') + str(content or '')
            categories = [category.get('slug', '') for category in product.get('categories', [])]
            kind = 'Coffee' if any(re.fullmatch(r'cof+e+s?|coffee-beans|roasted-coffee', category, re.I) for category in categories) else ''
            translated = {'id': product['id'], 'title': product['name'], 'source_url': url,
                          'body_html': body, 'product_type': kind,
                          'tags': [tag.get('name', '') for tag in product.get('tags', [])]}
            if not is_coffee(translated):
                continue
            currency = product['prices']['currency_code']
            if not re.fullmatch(r'[A-Z]{3}', currency):
                raise ValueError('Missing WooCommerce currency')
            translated['variants'] = woo_variants(product, soup)
            offers = product_rows(translated, roaster, currency, fetched)
            actual = extract_metadata(str(content or soup.find('main') or soup), product['name'], translated['tags']) if details else {}
            for offer in offers:
                # Labeled catalog values remain authoritative.
                for field, value in actual.items():
                    if value and not offer.get(field):
                        offer[field] = value
                offer.update({'Page status': 'Checked', 'Page Checked At': fetched})
            rows.extend(offers)
            time.sleep(delay)
        pages = response.headers.get('X-WP-TotalPages')
        if pages and page >= int(pages) or len(products) < 100:
            return rows
    raise ValueError('WooCommerce catalog exceeded 100 pages')
