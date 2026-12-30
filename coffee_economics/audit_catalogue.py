"""Check exported facets for extraction debris; no network or LLM calls."""

from coffee_economics.paths import ROOT

import argparse
from collections import Counter
import csv,json,re
from pathlib import Path
from coffee_economics.normalization import varieties,process,roaster_place
from coffee_economics.catalogue_data import unpack_payload
from coffee_economics.coffee_metadata import clean_field


def audit_issues(offers,countries=()):
    problems={}
    for row in offers:
        def add(field,value,reason):
            key=(field,value,reason)
            item=problems.setdefault(key,{'field':field,'value':value,'reason':reason,'offers':0,
                'example_roaster':row.get('roaster',''),'example_coffee_url':row.get('coffee_url','')})
            item['offers']+=1
        for value in row.get('varietals',[]):
            if re.search(r'\b(?:feet|meters?|metres?|masl|crop|organic|certifications?|varies|varied|various|growing|cupping|elevations?|altitude|washing)\b',value,re.I):
                add('varietal',value,'Non-varietal metadata in cultivar facet')
            elif re.fullmatch(r'\d+',value) and not re.fullmatch(r'74\d{3}',value):
                add('varietal',value,'Unqualified numeric fragment')
            elif varieties(value)!=[value]:
                add('varietal',value,'Noncanonical or unusable cultivar value')
        value=row.get('process','')
        if value and (process(value)!=value or re.search(r'\b(?:certifi\w*|growing elevations?|appearance|roast\w*|elevations?|altitude|cupping|notes|varietals?|species|crop|grade)\b',value,re.I)):
            add('process',value,'Unusable method or adjacent metadata in process facet')
        farm=row.get('origin_farm','')
        if farm and not clean_field('Farm',farm):
            add('origin_farm',farm,'Unusable farm name or adjacent metadata in farm facet')
        country=row.get('roaster_country','')
        if country and not re.fullmatch(r'[A-Z]{2}',country):
            add('roaster_country',country,'Country must be an ISO country code, never a ZIP')
        elif countries and country not in countries:
            add('roaster_country',country,'Outside catalogue country scope')
        city=row.get('roaster_city','')
        if city and roaster_place(city,row.get('roaster_region',''),country)[0]!=city:
            add('roaster_city',city,'Noncanonical city spelling/case/punctuation')
    return sorted(problems.values(),key=lambda x:(x['field'],x['value']))


def main(argv=None):
    root=ROOT
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',type=Path,default=root.parent/'mindful-math/coffee/data.json')
    parser.add_argument('--output',type=Path,default=root/'reports/metadata-audit')
    parser.add_argument('--country',action='append',default=None)
    args=parser.parse_args(argv)
    data=unpack_payload(json.loads(args.input.read_text()))
    config=args.input.parent/'config.json'
    countries=args.country or (json.loads(config.read_text()).get('roaster_countries',[]) if config.exists() else [])
    issues=audit_issues(data['offers'],countries)
    facets={field:sorted({v for row in data['offers'] for v in (row.get('varietals',[]) if field=='varietal' else [row.get(field,'')]) if v})
            for field in ['varietal','process','roaster_country','roaster_city']}
    unique={(row.get('roaster'),row.get('coffee_url')):row for row in data['offers']}
    def completeness(rows):
        total=len(rows);missing=sum(not row.get('origin_farm') for row in rows)
        return {'total':total,'known':total-missing,'missing':missing,'missing_percent':round(missing/total*100,2) if total else 0}
    farm_coverage={'bag_offers':completeness(data['offers']),'unique_coffees':completeness(list(unique.values()))}
    report={'farm_coverage':farm_coverage,'offers':len(data['offers']),'country_scope':countries,'facet_counts':{k:len(v) for k,v in facets.items()},'issues':issues,'facets':facets}
    args.output.mkdir(parents=True,exist_ok=True)
    (args.output/'audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    with (args.output/'issues.csv').open('w') as f:
        writer=csv.DictWriter(f,fieldnames=['field','value','reason','offers','example_roaster','example_coffee_url']);writer.writeheader();writer.writerows(issues)
    print(f"{len(data['offers'])} offers; {len(issues)} invalid facet values. Report: {args.output/'audit.json'}")
    print(f"Farm missing: {farm_coverage['unique_coffees']['missing_percent']}% of unique coffees; {farm_coverage['bag_offers']['missing_percent']}% of bag offers (unfiltered).")
    return bool(issues)

if __name__=='__main__':raise SystemExit(main())
