"""Public catalogue geography is explicit and survives future refreshes."""
import json
from pathlib import Path
from coffee_economics.normalization import roaster_place
from coffee_economics.roaster_identity import registered_hosts, website_host


def countries_for_site(site):
    path = Path(site)/'config.json'
    return set(json.loads(path.read_text()).get('roaster_countries', [])) if path.exists() else set()


def scoped_roasters(roasters, countries):
    return [r for r in roasters if r.get('enabled',True) and
            (not countries or roaster_place('', '', r.get('country',''))[2] in countries)]


def scoped_discovery(discovery, roasters, countries):
    if not countries:
        return discovery
    registered = registered_hosts(roasters)
    rows = []
    for row in discovery:
        if row.get('excluded_from_catalogue'):
            continue
        target = registered.get(website_host(row['url']))
        if target:
            country = roaster_place('', '', target.get('country',''))[2]
            if not target.get('enabled',True) or country not in countries:
                continue
        else:
            country = roaster_place('', '', row.get('country',''))[2]
            if not country and row.get('coffeebeaned',{}).get('directory_states'):
                country = 'US'
            if country not in countries:
                continue
        rows.append(row)
    return rows
