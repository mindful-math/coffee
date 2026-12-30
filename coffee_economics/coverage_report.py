"""Expose actual catalog and product-page checks, separately from directory discovery."""

import pandas as pd
from urllib.parse import urlsplit
from coffee_economics.scrape import is_coffee, MULTIPACK, EXCLUDE_VARIANT


def coverage_records(inventory, offers, roasters):
    records = []
    for roaster in roasters:
        name = roaster['name']
        frame = inventory[inventory['Roaster'] == name] if not inventory.empty else pd.DataFrame()
        listed = [row for row in offers if row['roaster'] == name]
        urls = {row['coffee_url'] for row in listed}
        available = frame[frame['URL'].isin(urls)].drop_duplicates('URL') if not frame.empty else frame
        checked = pd.to_datetime(frame.get('Fetched At',pd.Series(dtype=str)),utc=True,errors='coerce',format='mixed').dropna()
        checked_pages = available[available['Page status'].eq('Checked')] if not available.empty and 'Page status' in available else pd.DataFrame()
        eligible = set()
        if not frame.empty:
            for row in frame.fillna('').to_dict('records'):
                if row.get('URL') in eligible:
                    continue
                if str(row.get('Available','')).lower() not in {'true','1','1.0','yes'}:
                    continue
                if MULTIPACK.search(str(row.get('Variant',''))) or EXCLUDE_VARIANT.search(str(row.get('Variant',''))):
                    continue
                if row.get('Listing status') in {'Archived','Not in current collection','Unavailable page','Redirected listing','Not in public purchase form'} or str(row.get('Page status','')).startswith('Excluded:'):
                    continue
                if is_coffee({'title':row.get('Bean Name',''),'product_type':row.get('Product type',''),
                              'tags':row.get('Tags',''),'body_html':row.get('Description','')},True):
                    eligible.add(row['URL'])
        excluded = frame[frame['Listing status'].isin(['Archived','Not in current collection','Unavailable page','Redirected listing'])]['URL'].nunique() if not frame.empty and 'Listing status' in frame else 0
        records.append({'roaster':name,'roaster_url':roaster['url'],
                        'catalog_fetched_at':checked.max().isoformat() if not checked.empty else '',
                        'available_coffees':len(urls),'available_offers':len(listed),
                        'pages_checked':len(checked_pages),
                        'missing_listings':len(eligible-urls) if not frame.empty else None,
                        'pages_unchecked':max(0,len(urls)-len(checked_pages)) if not frame.empty else None,
                        'excluded_coffees':excluded,
                        'country_known_offers':sum(bool(row['origin_country']) for row in listed),
                        'discovered_from':roaster.get('discovered_from','')})
    return sorted(records,key=lambda row:row['roaster'].casefold())


def merge_coverage(coverage, discovery=(), statuses=()):
    """Keep every checked roaster visible without inventing catalog/stock facts."""
    def domain(url):
        return (urlsplit(url).hostname or '').casefold().removeprefix('www.')

    def latest(*values):
        dates = pd.to_datetime(pd.Series([v for v in values if v]), utc=True, errors='coerce', format='mixed').dropna()
        return dates.max().isoformat() if not dates.empty else ''

    sources = {domain(row['url']): row for row in discovery}
    checks = {row['roaster']: row for row in statuses}
    records, imported = [], set()
    for original in coverage:
        row = dict(original)
        host = domain(row['roaster_url'])
        imported.add(host)
        source, check = sources.get(host, {}), checks.get(row['roaster'], {})
        row['checked_at'] = latest(row.get('checked_at'), row.get('catalog_fetched_at'), source.get('checked_at'), check.get('checked_at'))
        if check.get('status') == 'failed':
            row['coverage_status'] = ('Fetch failed; retained catalog' if row.get('catalog_fetched_at') else 'Fetch failed; no imported catalog')
            if check.get('error'):
                row['coverage_status'] += ': ' + str(check['error'])
        else:
            row['coverage_status'] = 'Catalog imported' if row.get('catalog_fetched_at') else source.get('adapter_status', 'No imported catalog')
        records.append(with_triage(row))
    for host, source in sources.items():
        if host in imported:
            continue
        records.append(with_triage({'roaster':source['name'], 'roaster_url':source['url'],
            'checked_at':source.get('checked_at', ''), 'catalog_fetched_at':'',
            'coverage_status':source.get('adapter_status', 'Discovery check only'),
            'available_coffees':None, 'available_offers':None, 'pages_checked':None,
            'excluded_coffees':None, 'country_known_offers':None,
            'discovered_from':source.get('discovered_from', ''), 'missing_listings':None, 'pages_unchecked':None}))
    return sorted(records, key=lambda row:row['roaster'].casefold())


def with_triage(row):
    row=dict(row)
    if str(row.get('coverage_status','')).startswith('Fetch failed'):
        priority,label=0,'Retry failed fetch'
    elif not row.get('catalog_fetched_at'):
        priority,label=1,'Adapter / catalog needed'
    elif row.get('missing_listings',0):
        priority,label=2,'Review missing listings'
    elif row.get('pages_unchecked',0):
        priority,label=3,'Check product pages'
    else:
        priority,label=4,'Page checks complete'
    row.update(triage_priority=priority,triage_status=label)
    return row
