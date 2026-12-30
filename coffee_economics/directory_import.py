"""Check saved directory leads and add supported catalogs without LLM extraction."""

from coffee_economics.paths import ROOT

import argparse
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from datetime import datetime, timezone
import json
import re
from pathlib import Path
import time

import pandas as pd
import requests

from coffee_economics.coffeebeaned import domain, write_json
from coffee_economics.coverage_report import coverage_records, merge_coverage
from coffee_economics.publish import publish, table_records
from coffee_economics.scrape import COLUMNS, fetch_roaster, save_snapshot
from coffee_economics.storefronts import discover
from coffee_economics.weekly import prior_inventory
from coffee_economics.roaster_identity import registered_hosts
from coffee_economics.normalization import roaster_place

STATES = dict(pair.split(':',1) for pair in ('AK:Alaska|AL:Alabama|AR:Arkansas|AZ:Arizona|CA:California|CO:Colorado|CT:Connecticut|DC:District of Columbia|DE:Delaware|FL:Florida|GA:Georgia|HI:Hawaii|IA:Iowa|ID:Idaho|IL:Illinois|IN:Indiana|KS:Kansas|KY:Kentucky|LA:Louisiana|MA:Massachusetts|MD:Maryland|ME:Maine|MI:Michigan|MN:Minnesota|MO:Missouri|MS:Mississippi|MT:Montana|NC:North Carolina|ND:North Dakota|NE:Nebraska|NH:New Hampshire|NJ:New Jersey|NM:New Mexico|NV:Nevada|NY:New York|OH:Ohio|OK:Oklahoma|OR:Oregon|PA:Pennsylvania|RI:Rhode Island|SC:South Carolina|SD:South Dakota|TN:Tennessee|TX:Texas|UT:Utah|VA:Virginia|VT:Vermont|WA:Washington|WI:Wisconsin|WV:West Virginia|WY:Wyoming').split('|'))


def now():
    return datetime.now(timezone.utc).isoformat()


class ProbeSession(requests.Session):
    """Bound a first-pass store check; failures remain retryable discovery leads."""
    def __init__(self, budget=90):
        super().__init__()
        self.headers['User-Agent'] = 'CoffeeEconomics/2.0 (public coffee catalog import)'
        self.deadline = time.monotonic() + budget

    def request(self, method, url, **kwargs):
        remaining = self.deadline-time.monotonic()
        if remaining <= 0:
            raise requests.Timeout('First-pass catalog check time budget exceeded; can retry later')
        kwargs['timeout'] = (min(5, remaining), min(20, remaining))
        return super().request(method, url, **kwargs)


def check_candidate(candidate, directory, details=False):
    """Use the same storefront adapters, coffee filters and weight rules as ./coffee test."""
    host = domain(candidate['url'])
    checked = now()
    result = {'domain':host, 'url':candidate['url'], 'checked_at':checked, 'status':'failed'}
    # The catalog importer requires HTTPS; preserve the directory's literal URL.
    url = 'https://' + candidate['url'].split('://',1)[-1]
    try:
        with ProbeSession(180 if details else 90) as session:
            roaster = discover(url, session, candidate['name'])
            roaster['discovered_from'] = candidate['discovered_from']
            roaster['directory_states'] = candidate['directory_states']
            roaster['directory_names'] = candidate['directory_names']
            country = roaster_place('', '', roaster.get('country',''))[2]
            result['reported_country'] = country
            if (candidate.get('directory_country')=='US' or candidate['directory_states']) and country and country != 'US':
                raise ValueError(f'US directory listing points to a storefront reporting {country}; identity/location review required')
            rows = fetch_roaster(roaster, session, details=details)
        raw = pd.DataFrame(rows, columns=COLUMNS)
        snapshot = directory / f'{host}.csv'
        raw.to_csv(snapshot,index=False)
        result['snapshot']=str(snapshot)
        records = table_records(raw, [roaster])
        if not any(row['bag_quantity_g'] is not None for row in records):
            raise ValueError('No available priced coffee with a verified net bag size; retained as a directory lead')
        if not roaster.get('country'):
            roaster['country'] = 'US'
            roaster['directory_location_source'] = candidate['discovered_from']
        if not roaster.get('state') and len(candidate['directory_states']) == 1:
            roaster['state'] = STATES[candidate['directory_states'][0]]
            roaster['directory_location_source'] = candidate['discovered_from']
        snapshot = directory / f'{host}.csv'
        raw.to_csv(snapshot, index=False)
        result.update(status='ok', roaster=roaster, snapshot=str(snapshot), variants=len(raw),
                      offers=len(records), catalog_fetched_at=raw.iloc[0]['Fetched At'])
    except Exception as error:
        result['error'] = str(error)
        result['error_type'] = type(error).__name__
    write_json(directory / f'{host}.json', result)
    return result


def check_directory(report_path, registry, output, *, watch=False, workers=8, details=False, retry_failed=False):
    """Resume per-domain checks; a watch run can keep up with a paced directory crawl."""
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    registered = registered_hosts(registry)
    done, pending, candidates = {}, {}, {}
    with ThreadPoolExecutor(max_workers=workers) as executor:
        while True:
            if report_path.exists():
                report = json.loads(report_path.read_text())
                candidates.update({domain(r['url']):r for r in report['roasters']})
            else:
                report = {}
            for host, candidate in candidates.items():
                if host in done or host in pending:
                    continue
                if host in registered:
                    done[host] = {'domain':host, 'status':'existing', 'roaster':registered[host]}
                    continue
                checkpoint = output / f'{host}.json'
                saved = json.loads(checkpoint.read_text()) if checkpoint.exists() else None
                if saved and (not retry_failed or saved['status'] == 'ok'):
                    done[host] = saved
                    continue
                pending[host] = executor.submit(check_candidate, candidate, output, details)
            if pending:
                completed, _ = wait(list(pending.values()), timeout=2, return_when=FIRST_COMPLETED)
                for host, future in list(pending.items()):
                    if future in completed:
                        done[host] = future.result()
                        del pending[host]
                        outcome = done[host]
                        print(f'{len(done)}/{len(candidates)} {outcome["status"]}: {candidate_name(candidates[host])}' +
                              (f' ({outcome["offers"]} offers)' if outcome['status']=='ok' else ''), flush=True)
            elif not watch or report.get('finished_at') or report.get('complete'):
                break
            else:
                time.sleep(2)
            if not watch and len(done) == len(candidates):
                break
    return candidates, done


def candidate_name(candidate):
    return candidate['name']


def merge_candidates(existing, discovered, outcomes, roasters=()):
    registered = registered_hosts(roasters)
    by_host = {}
    for original in existing:
        row = dict(original)
        target = registered.get(domain(row['url']))
        if target:
            row.update(name=target['name'], url=target['url'])
        by_host[domain(row['url'])] = row
    for host, lead in discovered.items():
        target = registered.get(host)
        canonical_host = domain(target['url']) if target else host
        row = by_host.setdefault(canonical_host, {'name':target['name'] if target else lead['name'],
                                                'url':target['url'] if target else lead['url']})
        # Source information is additive; retain previous manual checks/corrections.
        row['loffeelabs' if lead.get('directory')=='Loffee Labs' else 'coffeebeaned'] = lead
        row.setdefault('discovered_from', lead['discovered_from'])
        row.setdefault('country',lead.get('directory_country',''))
        result = outcomes.get(host, {})
        if result.get('status') == 'ok':
            row.update(checked_at=result['checked_at'], adapter_status='Live catalog verified and imported')
        elif result.get('status') == 'failed':
            reported=result.get('reported_country') or (match[1] if (match:=re.search(r'storefront reporting ([A-Z]{2})',result.get('error',''))) else '')
            if reported:row['country']=reported
            row.update(checked_at=result['checked_at'], adapter_status=result['error'])
        elif result.get('status') == 'existing':
            row.setdefault('adapter_status', 'Already registered; original catalog dates retained')
        else:
            row.setdefault('adapter_status', 'CoffeeBeaned directory lead; catalog not checked')
        row.setdefault('checked_at', lead['directory_checked_at'])
    return sorted(by_host.values(), key=lambda row:(row['name'].casefold(),domain(row['url'])))


def integrate(report, outcomes_dir, root, site):
    """Persist all leads and validated catalogs once, preserving existing dated offers."""
    registry_path = root/'config/roasters.json'
    registry = json.loads(registry_path.read_text())
    candidates = {domain(row['url']):row for row in report['roasters']}
    outcomes = {domain(row['url']):row for p in outcomes_dir.glob('*.json') if (row:=json.loads(p.read_text())).get('domain') in candidates}
    previous = prior_inventory(root/'data', roasters=registry)
    existing_hosts = registered_hosts(registry)
    names = {r['name'] for r in registry}
    owners={}
    if not previous.empty:
        shopify={r['name']:r for r in registry if r.get('type','shopify')=='shopify'}
        for name,identifier in zip(previous['Roaster'],previous.get('Product ID',pd.Series('',index=previous.index))):
            identifier=str(identifier)
            if name in shopify and identifier.isdigit() and len(identifier)>=10:
                owners.setdefault(identifier,set()).add(name)
    frames, statuses, added = [], [], []
    for host, result in sorted(outcomes.items()):
        if result['status'] != 'ok' or host in existing_hosts:
            continue
        roaster = dict(result['roaster'])
        raw = pd.read_csv(result['snapshot'], dtype={'Product ID':str, 'Variant ID':str}, keep_default_na=False)
        identifiers={str(value) for value in raw.get('Product ID',[]) if str(value).isdigit() and len(str(value))>=10}
        matches={name:sum(name in owners.get(identifier,set()) for identifier in identifiers) for name in names}
        identity=max(matches,key=matches.get) if matches else None
        if roaster.get('type','shopify')=='shopify' and identity and matches[identity]>=2:
            target=next(r for r in registry if r['name']==identity)
            target['previous_urls']=list(dict.fromkeys([*target.get('previous_urls',[]),result['url']]))
            existing_hosts[host]=target
            continue
        if roaster['name'] in names:
            roaster['name'] += f' ({host})'
        raw['Roaster'] = roaster['name']
        if not any(r['bag_quantity_g'] is not None for r in table_records(raw,[roaster])):
            raise ValueError(f'{host}: saved catalog no longer passes validation')
        names.add(roaster['name'])
        registry.append(roaster)
        existing_hosts[host] = roaster
        frames.append(raw)
        statuses.append({'roaster':roaster['name'], 'status':'ok', 'variants':len(raw),
                         'checked_at':result['checked_at'], 'currency':raw.iloc[0]['Currency']})
        added.append(roaster['name'])
    candidates_path = root/'config/roaster_candidates.json'
    existing = json.loads(candidates_path.read_text()) if candidates_path.exists() else []
    merged = merge_candidates(existing, candidates, outcomes, registry)
    # Include existing stores without falsely recording a new catalog fetch.
    for row in merged:
        if domain(row['url']) in existing_hosts and domain(row['url']) not in outcomes:
            row.setdefault('adapter_status', 'Already registered; original catalog dates retained')
    if frames:
        raw = pd.concat(frames, ignore_index=True)
        source = save_snapshot(raw, statuses, root/'data')
        payload = publish(raw, statuses, previous, [r for r in registry if r.get('enabled',True)], source, root/'reports', site, discovery=merged)
    else:
        # Directory-only changes do not create fresh price/catalog observations.
        from coffee_economics.catalogue_data import pack_payload, unpack_payload
        payload = unpack_payload(json.loads((site/'data.json').read_text()))
        base_coverage = coverage_records(previous,payload['offers'],registry)
        payload['coverage'] = merge_coverage(base_coverage,merged,payload['statuses'])
        payload['discovery'] = merged
        write_json(site/'data.json', pack_payload(payload), compact=True)
        pd.DataFrame(payload['coverage']).convert_dtypes().to_csv(site/'coverage.csv', index=False)
    write_json(candidates_path, merged)
    write_json(registry_path, registry)
    summary = {'directory_complete':report['complete'], 'state_count':len(report['states']),
        'directory_listings':len(report['listings']), 'unique_websites':len(candidates),
        'new_registered_roasters':len(added), 'new_roasters':added,
        'checks_ok':sum(r['status']=='ok' for r in outcomes.values()),
        'checks_failed':sum(r['status']=='failed' for r in outcomes.values()),
        'unattempted':len(set(candidates)-set(outcomes)-set(registered_hosts(registry))),
        'available_offers':len(payload['offers'])}
    write_json(root/('reports/loffeelabs/import-summary.json' if report.get('directory')=='Loffee Labs' else 'reports/coffeebeaned/import-summary.json'), summary)
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path)
    parser.add_argument('--output',type=Path,default=ROOT/'reports/coffeebeaned/checks')
    parser.add_argument('--root',type=Path,default=ROOT)
    parser.add_argument('--site',type=Path,default=ROOT.parent/'mindful-math/coffee')
    parser.add_argument('--watch',action='store_true')
    parser.add_argument('--workers',type=int,default=8)
    parser.add_argument('--details',action='store_true',help='Also fetch individual product pages (slower)')
    parser.add_argument('--retry-failed',action='store_true')
    parser.add_argument('--integrate',action='store_true',help='Persist leads/catalogs and refresh local site exports')
    args = parser.parse_args(argv)
    if not 1 <= args.workers <= 12:
        parser.error('--workers must be between 1 and 12')
    registry = json.loads((args.root/'config/roasters.json').read_text())
    _, outcomes = check_directory(args.directory,registry,args.output,watch=args.watch,workers=args.workers,details=args.details,retry_failed=args.retry_failed)
    print(f'{len(outcomes)} website checks available.',flush=True)
    if args.integrate:
        print(json.dumps(integrate(json.loads(args.directory.read_text()),args.output,args.root,args.site),indent=2),flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
