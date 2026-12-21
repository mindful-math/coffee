"""Approximate roaster coordinates using disclosed cities and Open-Meteo/GeoNames."""

from coffee_economics.paths import CONFIG, ROOT

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import unicodedata
from urllib.parse import urlsplit
import re

import requests

from coffee_economics.scrape import get_base_url, make_session

GEOCODER = 'https://geocoding-api.open-meteo.com/v1/search'


def key(value):
    return unicodedata.normalize('NFKD', str(value)).encode('ascii', 'ignore').decode().casefold().strip()


def city_key(value, region, country):
    value = key(value)
    if key(country) == 'us' and key(region) == 'district of columbia' and re.sub(r'[^a-z]', '', value) in {'washington', 'washingtondc'}:
        return 'washington'
    return value


def coordinates_valid(latitude, longitude):
    try:
        return math.isfinite(float(latitude)) and math.isfinite(float(longitude)) and -90 <= float(latitude) <= 90 and -180 <= float(longitude) <= 180
    except (ValueError, TypeError):
        return False


def locate(roaster, session):
    roaster = dict(roaster)
    if coordinates_valid(roaster.get('latitude'), roaster.get('longitude')):
        return roaster
    city, region, country = roaster.get('city', ''), roaster.get('state', ''), roaster.get('country', '')
    if not city or not region or len(country) != 2:
        return roaster
    response = session.get(GEOCODER, params={'name': f'{city}, {region}', 'countryCode': country,
                                            'count': 10, 'language': 'en', 'format': 'json'}, timeout=20)
    response.raise_for_status()
    results = response.json().get('results', [])
    matches = [r for r in results if key(r.get('country_code')) == key(country)
               and key(r.get('admin1')) == key(region) and city_key(r.get('name'), region, country) == city_key(city, region, country)
               and coordinates_valid(r.get('latitude'), r.get('longitude'))]
    if len(matches) > 1 and roaster.get('postal_code'):
        postal_matches = [r for r in matches if str(roaster['postal_code']) in r.get('postcodes', [])]
        if postal_matches:
            matches = postal_matches
    if len(matches) > 1:
        # A city/county seat can share its name with an unrelated neighborhood.
        # Use the unique administrative city center, never the first search hit.
        cities = [r for r in matches if str(r.get('feature_code', '')).startswith('PPLA')]
        if len(cities) == 1:
            matches = cities
    if len(matches) == 1:
        roaster.update(latitude=matches[0]['latitude'], longitude=matches[0]['longitude'],
                       location_accuracy='city', geocoding_source=GEOCODER,
                       location_checked_at=datetime.now(timezone.utc).isoformat())
    return roaster


def refresh(roaster):
    result = dict(roaster)
    overrides_path = CONFIG / 'roaster_location_overrides.json'
    overrides = json.loads(overrides_path.read_text()) if overrides_path.exists() else {}
    domain = (urlsplit(result.get('url', '')).hostname or '').removeprefix('www.')
    override = {**overrides.get(domain, {}), **result.get('location_override', {})}
    if override:
        if any(result.get(k) != override[k] for k in ['city', 'state', 'country'] if k in override):
            result.pop('latitude', None); result.pop('longitude', None)
        result.update({k:v for k,v in override.items() if k in {'city','state','country','postal_code','location_source',
                      'latitude','longitude','location_accuracy','geocoding_source'}})
    try:
        with make_session() as session:
            if not result.get('city') and result.get('type', 'shopify') == 'shopify':
                endpoint = get_base_url(result['url']) + '/meta.json'
                response = session.get(endpoint, timeout=25)
                response.raise_for_status()
                shop = response.json()
                result.update(city=shop.get('city', ''), state=shop.get('province', result.get('state', '')),
                              country=shop.get('country', result.get('country', '')), location_source=endpoint)
            from coffee_economics.normalization import roaster_place
            city, state, country = roaster_place(result.get('city',''),result.get('state',''),result.get('country',''))
            result.update(city=city,state=state,country=country)
            return locate(result, session)
    except (requests.RequestException, ValueError) as error:
        print(f'{result["name"]}: location not resolved ({error})', flush=True)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--roasters', type=Path, default=CONFIG / 'roasters.json')
    args = parser.parse_args()
    registry = json.loads(args.roasters.read_text())
    with ThreadPoolExecutor(max_workers=2) as executor:
        updated = list(executor.map(refresh, registry))
    args.roasters.write_text(json.dumps(updated, indent=2, ensure_ascii=False) + '\n')
    print(f'Approximate city coordinates verified for {sum(coordinates_valid(r.get("latitude"), r.get("longitude")) for r in updated)}/{len(updated)} roasters. Re-export with ./coffee weekly --from-csv PATH.')


if __name__ == '__main__':
    main()
