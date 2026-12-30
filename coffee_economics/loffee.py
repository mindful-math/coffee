"""Collect public US roaster leads from Loffee Labs, not third-party bean prices."""
import argparse
from datetime import datetime,timezone
import json
import math
from pathlib import Path
import re
import time
from urllib.parse import urljoin

from bs4 import BeautifulSoup
import requests
from coffee_economics.paths import REPORTS
from coffee_economics.coffeebeaned import domain,public_url,write_json

BASE='https://loffeelabs.com'
PAGE=BASE+'/bean-base/roasters'
SOURCE=BASE+'/bean-base/search?f1=AND%3Aroaster-country%3AUSA'


def action_id(script):
    match=re.search(r'createServerReference\)\("([a-f0-9]+)",[^()]{0,200}?"getRoasters"\)',script)
    if not match:raise ValueError('Published read-only roaster request changed; review the public page')
    return match[1]


def page_payload(text):
    for line in text.splitlines():
        if re.match(r'^\w+:\{',line):
            try:value=json.loads(line.split(':',1)[1])
            except ValueError:continue
            if isinstance(value.get('roasters'),list) and isinstance(value.get('total'),int):return value
    raise ValueError('No complete roaster-page data returned')


def leads(rows,checked):
    from coffee_economics.directory_import import STATES
    state_names={value.casefold():code for code,value in STATES.items()}
    grouped={}
    for row in rows:
        if row.get('country')!='USA':raise ValueError('US-filtered directory returned another country')
        url=public_url(row.get('link',''))
        host=domain(url);name=str(row.get('roaster','')).strip()
        if not name:raise ValueError('Roaster directory row has no name')
        locality=str(row.get('locality','')).strip();state=locality.rsplit(',',1)[-1].strip()
        states=[state_names[state.casefold()]] if state.casefold() in state_names else [state] if state in STATES else []
        record=grouped.setdefault(host,{'name':name,'url':url,'directory':'Loffee Labs','directory_country':'US',
            'directory_states':[],'directory_names':[],'directory_checked_at':checked,'discovered_from':SOURCE})
        record['directory_states']=sorted(set(record['directory_states']+states))
        record['directory_names']=list(dict.fromkeys(record['directory_names']+[name]))
    return sorted(grouped.values(),key=lambda row:row['name'].casefold())


def collect(session,output,pause=3):
    response=session.get(PAGE,timeout=(5,20));response.raise_for_status()
    soup=BeautifulSoup(response.text,'html.parser')
    script=next((node['src'] for node in soup.select('script[src]') if '/bean-base/roasters/page-' in node['src']),None)
    if not script:raise ValueError('No published roaster-page script')
    response=session.get(urljoin(BASE,script),timeout=(5,20));response.raise_for_status();action=action_id(response.text)
    all_rows=[];total=None;seen=set()
    for page in range(1,101):
        if page>1:time.sleep(pause)
        args={'search':'','region':'','country':'USA','favoritesOnly':False,'favoriteList':[],
              'sortKey':'roaster','sortDir':'asc','page':page,'limit':25}
        response=session.post(PAGE,headers={'Next-Action':action,'Accept':'text/x-component',
            'Content-Type':'text/plain;charset=UTF-8','Origin':BASE,'Referer':PAGE},data=json.dumps([args]),timeout=(5,25))
        response.raise_for_status();payload=page_payload(response.text)
        if total is None:total=payload['total']
        if payload['total']!=total:raise ValueError('Directory total changed during pagination; retry')
        expected=min(25,max(0,total-len(all_rows)));rows=payload['roasters']
        if len(rows)!=expected:raise ValueError(f'Incomplete directory page {page}: {len(rows)} of {expected}')
        ids={r['_id'] for r in rows}
        if len(ids)!=len(rows) or seen&ids:raise ValueError('Repeated directory rows/pages')
        seen|=ids;all_rows+=rows
        print(f'Loffee Labs US roasters: {len(all_rows)}/{total}',flush=True)
        if len(all_rows)==total:break
    else:raise ValueError('Directory pagination exceeded 100 pages')
    checked=datetime.now(timezone.utc).isoformat();roasters=leads(all_rows,checked)
    result={'directory':'Loffee Labs','source':SOURCE,'complete':True,'finished_at':checked,
            'source_roasters':total,'states':[],'listings':roasters,'roasters':roasters}
    write_json(Path(output),result)
    return result


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=REPORTS/'loffeelabs/directory.json')
    args=parser.parse_args(argv)
    with requests.Session() as session:
        session.headers['User-Agent']='CoffeeEconomics/2.0 (public roaster discovery; storefront prices fetched directly)'
        result=collect(session,args.output)
    print(f"Saved {len(result['roasters'])} unique storefront leads to {args.output}")
    return 0

if __name__=='__main__':raise SystemExit(main())
