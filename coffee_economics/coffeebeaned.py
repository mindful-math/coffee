"""Import CoffeeBeaned's public US roaster directory with resumable pagination."""

from coffee_economics.paths import ROOT

import argparse
from datetime import datetime, timezone
import hashlib
from html import unescape
import json
from pathlib import Path
import re
import time
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

from bs4 import BeautifulSoup
import requests

BASE = 'https://coffeebeaned.com'
INDEX = BASE + '/coffee-roaster-list/'
USER_AGENT = 'CoffeeEconomics/2.0 (public coffee directory import)'
STATE_PATH = re.compile(r'^/coffee-roaster-list/us-([a-z]{2})/?$')


def now():
    return datetime.now(timezone.utc).isoformat()


def write_json(path, value, *, compact=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, **({'separators':(',', ':')} if compact else {'indent':2})) + '\n')
    temporary.replace(path)


def public_url(value):
    parts = urlsplit(value.strip())
    if parts.scheme not in {'https', 'http'} or not parts.hostname or parts.username or parts.password:
        raise ValueError(f'Invalid public website URL: {value}')
    hostname = parts.hostname.casefold().rstrip('.')
    if '.' not in hostname or hostname.endswith('.local') or re.fullmatch(r'[\d.]+', hostname):
        raise ValueError(f'Invalid public website host: {hostname}')
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path.rstrip('/'), parts.query, ''))


def domain(url):
    return (urlsplit(url).hostname or '').casefold().removeprefix('www.').rstrip('.')


def state_links(html):
    soup = BeautifulSoup(html, 'html.parser')
    links = {}
    for anchor in soup.select('a[href]'):
        url = urljoin(INDEX, anchor['href'])
        parts = urlsplit(url)
        match = STATE_PATH.fullmatch(parts.path)
        if domain(url) == domain(BASE) and match:
            links[match[1].upper()] = urlunsplit(('https', 'coffeebeaned.com', parts.path, '', ''))
    if not links:
        raise ValueError('No US state directory links found')
    return dict(sorted(links.items()))


def parse_page(html, state, page_url, fetched_at):
    soup = BeautifulSoup(html, 'html.parser')
    container = soup.select_one('.crd-rdu')
    if container is None or container.get('data-state', '').upper() != state.upper():
        raise ValueError(f'{state}: missing or mismatched directory container')
    count = container.select_one('.crd-rdu-count')
    match = re.search(r'Showing\s+([\d,]+)\s*[–—-]\s*([\d,]+)\s+of\s+([\d,]+)', count.get_text(' ', strip=True) if count else '', re.I)
    records = []
    for item in container.select('.crd-rdu-list .crd-rdu-item'):
        title = item.select_one('.crd-rdu-item-name')
        anchor = title.select_one('a[href]') if title else None
        if anchor is None:
            raise ValueError(f'{state}: directory listing has no website link')
        url = public_url(urljoin(page_url, anchor['href']))
        maps = item.select_one('.crd-rdu-item-links a[href]')
        maps_url = urljoin(page_url, maps['href']) if maps else ''
        query = unescape(parse_qs(urlsplit(maps_url).query).get('query', [''])[0])
        records.append({'name':title.get_text(' ',strip=True), 'url':url,
                        'directory_state':state.upper(), 'directory_country':'US',
                        'discovered_from':page_url, 'directory_checked_at':fetched_at,
                        'map_url':maps_url, 'map_query':query})
    if match:
        start, end, total = [int(x.replace(',', '')) for x in match.groups()]
    else:
        selected = container.select_one('select[name="crd_pp"] option[selected]')
        requested_page = int(parse_qs(urlsplit(page_url).query).get('crd_page', ['1'])[0])
        if (requested_page != 1 or container.select_one('.crd-rdu-page') or
                selected is None or len(records) >= int(selected['value']) or
                container.select_one('.crd-rdu-list') is None):
            raise ValueError(f'{state}: missing pagination totals')
        if not records and not re.search(r'\bNo results found\b', container.get_text(' ', strip=True), re.I):
            raise ValueError(f'{state}: empty directory without an explicit no-results message')
        total = end = len(records)
        start = 1 if records else 0
    if len(records) != (end-start+1 if total else 0) or end > total:
        raise ValueError(f'{state}: pagination says {start}–{end} of {total}, but parsed {len(records)} rows')
    current = container.select_one('.crd-rdu-page.is-current')
    page = int(current.get('data-page', current.get_text(strip=True))) if current else 1
    return {'records':records, 'start':start, 'end':end, 'total':total, 'page':page}


def deduplicate(records):
    """One import target per website; retain every listing/name/state as evidence."""
    grouped = {}
    for row in records:
        host = domain(row['url'])
        if host not in grouped:
            grouped[host] = {'name':row['name'], 'url':row['url'], 'directory':'CoffeeBeaned',
                'discovered_from':row['discovered_from'], 'directory_checked_at':row['directory_checked_at'],
                'directory_names':[], 'directory_states':[], 'directory_listings':[]}
        item = grouped[host]
        if row['name'] not in item['directory_names']:
            item['directory_names'].append(row['name'])
        if row['directory_state'] not in item['directory_states']:
            item['directory_states'].append(row['directory_state'])
        item['directory_listings'].append(row)
    return sorted(grouped.values(), key=lambda r:(r['name'].casefold(), domain(r['url'])))


class DirectoryClient:
    def __init__(self, cache, delay=30):
        self.cache, self.delay, self.last_request = Path(cache), max(30, delay), 0
        self.cache.mkdir(parents=True, exist_ok=True)
        self.session = requests.Session()
        self.session.headers['User-Agent'] = USER_AGENT
        self.robots = RobotFileParser()

    def get(self, url):
        if domain(url) != domain(BASE):
            raise ValueError('The directory client only fetches CoffeeBeaned pages')
        key = hashlib.sha256(url.encode()).hexdigest()
        cached = self.cache / f'{key}.json'
        if cached.exists():
            return json.loads(cached.read_text())
        for attempt in range(3):
            wait = self.delay - (time.monotonic()-self.last_request)
            if wait > 0:
                time.sleep(wait)
            self.last_request = time.monotonic()
            try:
                response = self.session.get(url, timeout=(10, 45))
                if response.status_code in {429, 500, 502, 503, 504} and attempt < 2:
                    continue
                response.raise_for_status()
            except requests.RequestException:
                if attempt < 2:
                    continue
                raise
            value = {'url':url, 'fetched_at':now(), 'html':response.text}
            write_json(cached, value)
            return value
        raise RuntimeError('Directory request failed')

    def read_robots(self):
        payload = self.get(BASE + '/robots.txt')
        self.robots.parse(payload['html'].splitlines())
        if not self.robots.can_fetch(USER_AGENT, INDEX):
            raise ValueError('CoffeeBeaned robots.txt does not allow the directory crawl')
        self.delay = max(self.delay, self.robots.crawl_delay(USER_AGENT) or self.robots.crawl_delay('*') or 0)


def crawl(client, output, only_states=None):
    output = Path(output)
    client.read_robots()
    links = state_links(client.get(INDEX)['html'])
    if only_states:
        wanted = {s.upper() for s in only_states}
        if wanted - links.keys():
            raise ValueError(f'Unknown states: {sorted(wanted-links.keys())}')
        links = {state:url for state,url in links.items() if state in wanted}
    report = {'source':INDEX, 'started_at':now(), 'complete':False, 'states':{}, 'listings':[], 'roasters':[]}
    def checkpoint():
        report['updated_at'] = now()
        report['roasters'] = deduplicate(report['listings'])
        write_json(output, report)
    for state, url in links.items():
        page, seen, total = 1, set(), None
        state_report = {'url':url, 'pages':0, 'rows':0, 'complete':False}
        report['states'][state] = state_report
        try:
            while True:
                page_url = url + '?' + urlencode({'crd_pp':100, 'crd_page':page})
                payload = client.get(page_url)
                parsed = parse_page(payload['html'], state, page_url, payload['fetched_at'])
                if parsed['page'] != page:
                    raise ValueError(f'{state}: requested page {page}, received page {parsed["page"]}')
                if total is not None and parsed['total'] != total:
                    raise ValueError(f'{state}: listing total changed during pagination')
                total = state_report['expected_rows'] = parsed['total']
                fingerprint = tuple((r['name'],r['url']) for r in parsed['records'])
                if fingerprint in seen:
                    raise ValueError(f'{state}: repeated page; incomplete pagination')
                seen.add(fingerprint)
                if parsed['records'] and parsed['start'] != state_report['rows']+1:
                    raise ValueError(f'{state}: skipped or overlapping result range')
                report['listings'].extend(parsed['records'])
                state_report['pages'] += 1
                state_report['rows'] += len(parsed['records'])
                print(f'{state} page {page}: {state_report["rows"]}/{total} listings', flush=True)
                if parsed['end'] >= total:
                    state_report['complete'] = state_report['rows'] == total
                    checkpoint()
                    break
                checkpoint()
                page += 1
        except (requests.RequestException, ValueError) as error:
            state_report['error'] = str(error)
            print(f'{state}: {error}', flush=True)
            checkpoint()
    report['complete'] = all(r['complete'] for r in report['states'].values())
    report['finished_at'] = now()
    checkpoint()
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=ROOT/'reports/coffeebeaned/cache')
    parser.add_argument('--output', type=Path, default=ROOT/'reports/coffeebeaned/directory.json')
    parser.add_argument('--state', action='append', help='Optional state abbreviation; repeat for several states')
    args = parser.parse_args(argv)
    try:
        report = crawl(DirectoryClient(args.cache), args.output, args.state)
    except (requests.RequestException, ValueError) as error:
        parser.exit(1, f'Directory import: {error}\n')
    print(f'{len(report["listings"])} listings; {len(report["roasters"])} unique website targets; {sum(r["complete"] for r in report["states"].values())}/{len(report["states"])} states complete.', flush=True)
    return 0 if report['complete'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
