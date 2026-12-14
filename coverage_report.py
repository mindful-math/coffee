"""Expose actual catalog and product-page checks, separately from directory discovery."""

import pandas as pd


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
        excluded = frame[frame['Listing status'].isin(['Archived','Not in current collection','Unavailable page','Redirected listing'])]['URL'].nunique() if not frame.empty and 'Listing status' in frame else 0
        records.append({'roaster':name,'roaster_url':roaster['url'],
                        'catalog_fetched_at':checked.max().isoformat() if not checked.empty else '',
                        'available_coffees':len(urls),'available_offers':len(listed),
                        'pages_checked':len(checked_pages),
                        'excluded_coffees':excluded,
                        'country_known_offers':sum(bool(row['origin_country']) for row in listed),
                        'discovered_from':roaster.get('discovered_from','')})
    return sorted(records,key=lambda row:row['roaster'].casefold())
