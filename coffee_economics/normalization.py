"""Conservative canonical names for comparison facets, preserving mixed lots."""

import re
import unicodedata
from functools import lru_cache

from coffee_economics.coffee_metadata import clean_field, extract_metadata, named_farm
from coffee_economics.countries import COUNTRIES, country_names


def key(value):
    return ' '.join(unicodedata.normalize('NFKD', str(value)).encode('ascii', 'ignore').decode().casefold().split())


def name(value):
    value = ' '.join(str(value or '').split()).strip(' ,;:.|-–')
    if not re.search(r'\w', value):
        return ''
    if key(value) in {'', '?', '?????', 'unknown', 'n/a', 'not disclosed', 'not specified', 'none'}:
        return ''
    return value.lower().title()


# Aliases are spelling/format corrections, not a closed list of allowed cultivars.
VARIETY_ALIASES = {
    'geisha':'Gesha', 'giesha':'Gesha', 'gesha (green tip)':'Green Tip Gesha',
    'green-tip gesha':'Green Tip Gesha', 'borbon':'Bourbon', 'bourbon':'Bourbon',
    'bourbom':'Bourbon', 'bour bon':'Bourbon', 'burbon':'Bourbon',
    'cataui':'Catuai', 'catua i':'Catuai', 'catuia':'Catuai', 'catui':'Catuai',
    'cattura':'Caturra', 'catura':'Caturra', 'catimore':'Catimor',
    'batain':'Batian', 'baitan':'Batian', 'tipica':'Typica',
    'typical':'Typica', 'mundonovo':'Mundo Novo', 'mondo novo':'Mundo Novo',
    'mondo nuovo':'Mundo Novo', 'mundo nuovo':'Mundo Novo', 'mundo nomo':'Mundo Novo', 'mundo noma':'Mundo Novo', 'mundo nuova':'Mundo Novo', 'mundo nove':'Mundo Novo', 'brazil mundo novo':'Mundo Novo', 'mundo nuevo':'Mundo Novo', 'undo novo':'Mundo Novo',
    'v.colombia':'Colombia', 'v. colombia':'Colombia', 'variedad colombia':'Colombia',
    'columbia':'Colombia', 'colombia hybrid':'Colombia', 'colombia blend':'Colombia',
    'mejorado':'Typica Mejorado', 'typica mejorado':'Typica Mejorado',
    'anacafe 14':'Anacafé 14', 'cenicafe':'Cenicafé', 'cenicafe 1':'Cenicafé 1',
    'ihcafe90':'IHCAFE 90', 'ihcafe-90':'IHCAFE 90', 'ihcafe 90':'IHCAFE 90', 'ih90':'IHCAFE 90',
    's-795':'S795', 's.795':'S795', 's795':'S795', 'lini s-795':'S795',
    's.lini':'Lini S', 's lini':'Lini S', 'riuru 11':'Ruiru 11', 'ruiru ii':'Ruiru 11',
    'usda 762':'USDA 762', 'cr95':'Costa Rica 95', 'cr-95':'Costa Rica 95',
    'paranaima':'Parainema', 'parainma':'Parainema', 'paraneima micro lot':'Parainema', 'paraneima':'Parainema', 'oro axteca':'Oro Azteca',
    'oro aztec':'Oro Azteca', 'catigua':'Catiguá', 'arara':'Arara', 'arará':'Arara',
    'pache':'Pache', 'paches':'Pache', 'paca':'Pacas', 'lempiras':'Lempira',
    'kents':'Kent', 'bor bor':'Borbor', 'andungsari':'Andung Sari',
    'h1 centroamericano f1 hybrid':'Centroamericano', 'f1 centroamerican hybrid':'Centroamericano',
    'acaia':'Acaiá', 'acaua':'Acauã', 'catucai':'Catucaí', 'ombligon':'Ombligón',
    'ombligoon':'Ombligón', 'obata':'Obatã', 'topazio':'Topazio', 'villa sarchi':'Villa Sarchi',
    'herloom':'Heirloom', 'heirloom arabica':'Heirloom', 'ethiopia landacres':'Ethiopian Landrace',
    'castillo':'Castillo', 'caturra':'Caturra', 'typica':'Typica',
    'maragogype':'Maragogipe', 'dos mill':'Dos Mil',
    'heirlooms':'Heirloom', 'landraces':'Landrace', 'hierloom':'Heirloom',
    'h1':'H1', 'h1 centroamericano':'Centroamericano',
    'catuai':'Catuai', 'catuaia':'Catuai', 'icatu':'Icatu', 'icat':'Icatu',
    'sudan rume':'Sudan Rume', 'san bernando':'San Bernardo', 'san bernardo':'San Bernardo',
    'sarchimo':'Sarchimor', 'sarchimor':'Sarchimor', 'sarchiimor':'Sarchimor',
    'wolicho':'Wolisho', 'welicho':'Wolisho', 'walisho':'Wolisho', 'wolisho':'Wolisho',
    'ccaturra':'Caturra', 'cauwery':'Cauvery', 'cauvery':'Cauvery',
    'catimos':'Catimor', 'catomos':'Catimor', 'catimor':'Catimor', 'castilo':'Castillo',
    'variadad columbia':'Colombia', 'variedad columbia':'Colombia',
    'variety columbia':'Colombia', 'variety colombia':'Colombia',
    'anacafe':'Anacafé', 'selection 9':'Selection 9', 'sln 9':'Selection 9', 'sln-9':'Selection 9',

}

NON_VARIETAL = {
    'árnica', 'arnica', 'melange', 'ken', 'novo', 'lin', 'jarc 7410', 'by crossing',
    'coffee', 'central', 'beans from south america', 'blend from three different continents',
    'ft flo', 'usa', 'mixed s', 'process brazil', 'typica process', 'vietnamese arabica',
    'robusta tropical', 'community lot', 'indigenous', 'indigenous cultivars', 'indigenous ethiopia',
    'ihcafe', 'kenya', 'hdt', 'hario', 'grapefruit', 'champagne medium', 'yellow varietals',
    '', 'varies', 'varied', 'various', 'multiple', 'mixed', 'misc', 'others', 'other', 'etc',
    'blend', 'field blend', 'field blends', 'varietal blend', 'mixed varietal', 'mixed varietals',
    'various varieties', 'multiple varieties', 'multi varietals', 'varietal', 'variety',
    'cultivar', 'cultivars', 'varietals', 'varieties', 'botanical cultivars',
    'organic', 'usda', 'usda organic', 'rainforest alliance certified', 'fair trade',
    'seasonal', 'rotates', 'rotating varieties', 'varied based on seasonality', 'varies by season',
    'traditional', 'old type', 'modern hybrids', 'regionally dependent', 'see product page',
    'local selected variety', 'locally selected cultivars', 'common costa rican varieties',
    'mixed high-altitude varieties', 'various other', 'other various', 'species mixed',
    'arabica', 'robusta', 'blended arabica', 'mixed arabica', 'mixed arabicas',
    'peaberry', 'red', 'yellow', 'pink', 'orange', 'south', 'central american',
    'african coffees', 'central american coffees', 'south american', 'south american coffee',
    'south american coffees', 'blend of central', 'blend of south american coffees',
    'brazil', 'costa rica', 'ethiopia', 'guatemala', 'nicaragua', 'peru', 'sumatra',
    'natural', 'honey', 'decaf', 'barrel-aged', 'giling basah', 'swiss water decaf',
    'swp water decaf', 'washing', 'washing station', 'process', 'mill', 'traceability',
    'small-batch', 'roasted coffee', 'hand picked', 'fruit trees', 'complex flavors',
    'bergamont', 'blackberry', 'passionfruit', 'red grape', 'raisin', 'spice',
    'camellia taliensis', 'yunnan large leaf', 'puer tea', 'forestero', 'eet-95', 'eet-96',
    'jarc selections', 'jarc varietals', 'jarc varieties', 'jarc yirgacheffe specialty varieties',
    'sl varieties', 'sl base selections', 'sl', 'ecotourism average',
    'selective local varieties', 'seasonal varieties', 'bold',
}


def _canonical_variety(part):
    part = name(re.sub(r'^[^\w]+|[^\w]+$', '', part))
    if not part:
        return ''
    part = re.sub(r'\bSl(\d+)\b', r'SL\1', part)
    part = re.sub(r'\bKp(\d+)\b', r'KP\1', part)
    normalized = key(part)
    if normalized in NON_VARIETAL:
        return ''
    # Measurements, crop years, snippets of headings and prose cannot be cultivars.
    if re.search(r'\b(?:feet|meters?|metres?|masl|ounces?|lbs?|crop|certifi\w*|cupping|grade|harvest\w*|altitude|elevations?|roast|tasting|profile|sensory|ingredients?|preparation|species|traceable|availability|washing|washed|component|crossing|sourced|organically|screen|exporter|growing|soil|barrel|cask|net wt|brew|condition|produced|for richness|for fruit|for body|for finesse|known for|typically includes|usually|fairly traded|recommended)\b', part, re.I):
        return ''
    if re.search(r'\b\d+(?:\.\d+)?\s*(?:g|kg|oz|lb)\b|\b(?:19|20)\d{2}\b|[\[\]_:|]', part, re.I):
        return ''
    if not re.search(r'[^\W\d_]', part) and not re.fullmatch(r'74\d{3}', part):
        return ''
    if len(part) <= 2 and not re.fullmatch(r'[A-Z]\d+', part):
        return ''
    if len(part) > 55 or len(part.split()) > 7:
        return ''
    # Preserve unfamiliar, explicitly declared short cultivar names.
    color = re.fullmatch(r'(Red|Yellow|Pink|Orange) (.+)', part)
    if color:
        base = VARIETY_ALIASES.get(key(color[2]), color[2])
        return color[1] + ' ' + base
    return VARIETY_ALIASES.get(normalized, part)


def varieties(value):
    return list(_varieties(str(value or '')))


@lru_cache(maxsize=8192)
def _varieties(value):
    # Fold both composed and combining accents before aliases and tokenization.
    # Canonical display accents are restored by the alias map; source declarations
    # remain available separately for inspection.
    value = ''.join(c for c in unicodedata.normalize('NFKD', value) if not unicodedata.combining(c))
    value = re.sub(r'[\x00-\x1f\ufeff]', ' ', value)
    value = re.sub(r'\bcenicafe\s*\(\s*1\s*\)', 'Cenicafe 1', value, flags=re.I)
    value = re.sub(r'\busda[ -]?762\b', 'USDA 762', value, flags=re.I)
    value = re.sub(r'\b(?:variedad|variadad|variety)\s+columbi?a\b', 'Colombia', value, flags=re.I)
    value = clean_field('Variety', value)
    if re.search(r'\b(?:hybrid by crossing|cross of)\b',value,re.I):
        return ()
    value = re.sub(r'\(\s*(?:(?:about|approx(?:imately)?\.?)\s*)?\d+(?:\.\d+)?\s*%\s*\)', '', value, flags=re.I)
    value = re.sub(r'\b\d+(?:\.\d+)?\s*%\s*', '', value)
    value = re.sub(r'\(\s*(?:about|approx(?:imately)?\.?)?\s*\)', '', value, flags=re.I)
    value = re.sub(r'^\s*field[ -]blend(?:\s+of)?\s*(?=[(:]|\bSL)', '', value, flags=re.I).strip()
    value = re.sub(r'\b74[ /-](\d{3})\b', r'74\1', value)
    value = re.sub(r'\b74(\d{3})\s*/\s*(\d{3})\b', r'74\1, 74\2', value)
    value = re.sub(r'\bsl[ -]?(\d+)\b', r'SL\1', value, flags=re.I)
    value = re.sub(r'\b(SL\d+)\.\s*(?=[A-Za-z])', r'\1, ', value, flags=re.I)
    value = re.sub(r'\bSL(\d+)\s*(?:&|and)\s*(\d+)\b', r'SL\1, SL\2', value, flags=re.I)
    value = re.sub(r'\bruiru[ -]?(\d+)\b', r'Ruiru \1', value, flags=re.I)
    value = re.sub(r'\btim[ -]*tim\b', 'Tim Tim', value, flags=re.I)
    value = re.sub(r'\banacaf[eé][ -]?14\b', 'Anacafé 14', value, flags=re.I)
    value = re.sub(r'\bMundo\s+(?:Novo|Nuovo|Nomo|Noma|Nuova|Nove)\s+(?:Dry|Proc(?:ess)?\s+Method)\b','Mundo Novo',value,flags=re.I)
    value = re.sub(r'\bgeisha\b', 'Gesha', value, flags=re.I)
    value = re.sub(r'\bgesha\s*\(\s*green\s+tip\s*\)?', 'Green Tip Gesha', value, flags=re.I)
    value = re.sub(r'\b(?:mundo|mondo)\s*,\s*novo\b', 'Mundo Novo', value, flags=re.I)
    value = re.sub(r'\((?:[^()]*(?:lineage|mutation|hybrid|selection|grade|auction|predominantly|variety|cultivar|organic)[^()]*|Semper Dilectio)\)', '', value, flags=re.I)
    value = re.sub(r'\b(?:mostly|primarily|predominantly|with|mix of|blend of)\s+', '', value, flags=re.I)
    value = re.sub(r'\b(?:local|indigenous|heirloom)\s+(?=(?:Typica|Bourbon|Kurume|Korume)\b)', '', value, flags=re.I)
    value = re.sub(r'\bHeirloom\s+(?:Lychee|Native To Ethiopia|Variety)\b', 'Heirloom', value, flags=re.I)
    value = re.sub(r'\s+(?:(?:wet|natural|washed)\s+)?process\s*$', '', value, flags=re.I)
    value = re.sub(r'\s+(?:natural|washed)(?:\s+process)?\s*$', '', value, flags=re.I)
    value = re.sub(r'\b(?:fully\s+)?washed\b', '', value, flags=re.I)
    value = re.sub(r'\b(?:Herloom|Herlloom|Heriloom)\b','Heirloom',value,flags=re.I)
    value = re.sub(r'\bg\s+arnica\b','Garnica',value,flags=re.I)
    value = re.sub(r'\b(?:organic|peaberry)\b', '', value, flags=re.I)
    value = re.sub(r'\b(?:natural|arabica)\s*[:–-]?\s*(?=[A-Za-z0-9])', '', value, flags=re.I)
    value = re.sub(r'\b(?:Borb[oó]n|Bourbom|Borbom|Bourbōn|Bour Bon|Burbon)\b', 'Bourbon', value, flags=re.I)
    value = re.sub(r'\bCatuca[ií]\b','Catucai',value,flags=re.I)
    value = re.sub(r'\b(?:Catua[iíì]|Cataui|Catua\s+Í)\b', 'Catuai', value, flags=re.I)
    value = re.sub(r'\b(?:Red|Yellow|Pink|Orange)\s+(?:Bourbons)\b', lambda m:m[0][:-1], value, flags=re.I)
    # Shared colors can appear before or after the cultivar name.
    colors=r'(Red|Yellow|Pink|Orange)'
    family=r'(Bourbon|Caturra|Catuai|Catucai|Icatu|Pache|Gesha|Pacamara|Obata|Castillo|Colombia)'
    conjunction=r'\s*(?:&|and|e|y|/|,)\s*'
    value = re.sub(r'\b'+colors+conjunction+colors+r'\s+'+family+r'\b',r'\1 \3, \2 \3',value,flags=re.I)
    value = re.sub(r'\b'+family+r'\s+'+colors+conjunction+colors+r'\b',r'\2 \1, \3 \1',value,flags=re.I)
    value = re.sub(r'\b'+family+r'\s+(Red|Yellow|Pink|Orange)\b',r'\2 \1',value,flags=re.I)
    value = re.sub(r'\b(?:Ethiopia|Ethiopian)\s+heirlooms?(?:\s+(?:varietals?|varieties))?\b', 'Ethiopian Heirloom',value,flags=re.I)
    value = re.sub(r'\bheirloom\s+Ethiopi(?:a|an)(?:\s+(?:cultivar|varietals?|varieties|variatels))?\b','Ethiopian Heirloom',value,flags=re.I)
    value = re.sub(r'\b(?:Ethiopia|Ethiopian)\s+landraces?\b','Ethiopian Landrace',value,flags=re.I)
    value = re.sub(r'\b(?:mixed |various |wild |local |indigenous |regional |unnamed )+(?=(?:heirloom|landrace))','',value,flags=re.I)
    value = re.sub(r'\bheirloom\s+(?:indigenous|landraces?)\b','Heirloom',value,flags=re.I)
    value = re.sub(r'\b(Heirloom|Landrace)s?\s+(?:varietals?|varieties|cultivars?|types|selections|native to Ethiopia)\b',r'\1',value,flags=re.I)
    value = re.sub(r'\b(Bourbon|Caturra|Catimor|Colombia|Typica)\s+(?:cultivars?|varieties|variedad|types)\b',r'\1',value,flags=re.I)
    value = re.sub(r'\b(?:JARC|Ethiopian(?: (?:Landrace|Heirloom))?|Heirloom)\s+(74\d{3})\b',r'\1',value,flags=re.I)
    value = re.sub(r'\b(74\d{3})\s+(?:Heirlooms?|JARC|Field Blend)\b',r'\1',value,flags=re.I)
    value = re.sub(r'\b(SL\d+)\s+(?:AA|AB|Field Blend)\b',r'\1',value,flags=re.I)
    value = re.sub(r'\bS\.Lin\b|\bLini[ -]+S\b','Lini S',value,flags=re.I)
    value = re.sub(r'\bJARC selections including [^,;]*?\b(74\d{3})\b',r'\1',value,flags=re.I)
    value = re.sub(r'\bHeirloom Native To Ethiopia\b','Ethiopian Heirloom',value,flags=re.I)
    value = re.sub(r'(?<=[A-Za-z0-9])\.(?=\s*(?:[A-Z]|74\d{3}\b))',', ',value)
    value = re.sub(r'\b(?:mixed\s*[-–—]?\s+)(?=(?:Bourbon|Typica|Caturra|Catuai|Castillo|Colombia)\b)', '', value, flags=re.I)
    value = re.sub(r'\b(?:Heirloom|Ethiopian Heirloom)\s*[-–—]\s*E(?:thiopian|ithiopian)\s+Landrace\b', 'Ethiopian Landrace', value, flags=re.I)
    value = re.sub(r'\bEithiopian\b','Ethiopian',value,flags=re.I)
    value = re.sub(r'\bKenya\s*[-–]?\s*(SL\d+)\b', r'\1', value, flags=re.I)
    value = re.sub(r'\b(SL\d+)\s+Kenia\b', r'\1', value, flags=re.I)
    # Parentheses enclosing actual codes/lists are separators, not part of a name.
    value = value.replace('(',' , ').replace(')',' , ')
    result=set()
    for part in re.split(r'[,/&;+•·|]|\b(?:and|y|e)\b',value,flags=re.I):
        part=part.strip(' .–-')
        if not part:
            continue
        part=re.sub(r'^(?:Peru|Guatemala)\s+[^,]*?(?=\b(?:Bourbon|Catimor|Catuai|Caturra|Pache)\b)', '', part, flags=re.I)
        part=re.sub(r'\s+(?:Peru|Guatemala)\b.*$', '', part, flags=re.I)
        part=re.sub(r'^(?:Cultivars?|alongside|or)\s+','',part,flags=re.I)
        # Split separator-free lists only when every word matches known names.
        roots=['Mundo Novo','Red Catuai','Yellow Catuai','Bourbon','Typica','Caturra','Catuai','Castillo','Colombia','Tabi','Parainema','Obata','Catimor']
        pattern=r'(?:'+ '|'.join(re.escape(x) for x in roots)+r')'
        if re.fullmatch(pattern+r'(?:[ -]+'+pattern+r')+',part,re.I):
            for item in re.findall(pattern,part,re.I):
                canonical=_canonical_variety(item)
                if canonical:result.add(canonical)
        else:
            canonical=_canonical_variety(part)
            if canonical:result.add(canonical)
    return tuple(sorted(result,key=key))


def multiple_varieties(values):
    named = [v for v in values if not re.search(r'heirloom|landrace|mixed|blend|variet(?:y|ies)|multiple|various|unnamed|unknown', v, re.I)]
    return 'Yes' if len(named) > 1 else 'No' if len(named) == 1 and len(values) == 1 else ''


def blend_status(row):
    """Origin, cultivar count and deliberate mixing are independent facts."""
    title, tags, text = str(row.get('Bean Name', '')), str(row.get('Tags', '')), str(row.get('Description', ''))
    source = ' '.join([title, tags, text[:2000]])
    community = re.search(r'\b(?:community|regional|cooperative) (?:lot|blend)\b|\bfrom (?:several|multiple|different) (?:producers|farms|estates)\b', source, re.I)
    if community:
        return 'Yes', 'Community / regional lot', community[0]
    if row.get('Coffee type') == 'Field blend' or re.search(r'\bfield[ -]blend\b', source, re.I):
        return 'Yes', 'Field blend', 'Explicitly described as a field blend'
    if row.get('Coffee type') == 'Blend':
        return 'Yes', 'Roaster / lot blend', 'Source describes a blend; this can still be a single geographic origin'
    single = re.search(r'\b(?:single[ -](?:(?:farm|estate|producer)[ -])?lot|micro[ -]lot|not a blend|unblended)\b', source, re.I)
    if single:
        return 'No', 'Single / unblended lot', single[0]
    return '', '', 'Single-origin and multiple-variety labels alone do not establish whether separate lots were blended'


PROCESS_WORDS = re.compile(r'\b(?:washed|wash|washing|natural|honey|ferment\w*|hulled|hulling|pulped|dry\w*|wet|decaf\w*|sugar[ -]?cane|ethyl acetate|ea|carbonic|anaerobic|aerobic|oxygen\w*|thermal|shock|infus\w*|co[ -]?ferment\w*|maceration|hydro\w*|mossto|monsoon\w*|unwashed|lactic|experimental|zeodration|freeze|frozen|vacuum|swiss water|mountain water|water process|swp|mwp|koji|giling basah|gilling basah)\b',re.I)


def process(value):
    return _process(str(value or ''))


@lru_cache(maxsize=8192)
def _process(value):
    value = clean_field('Process', value)
    value = re.sub(r'^Grade\s*(?:\d+\s*)?[-–—:/]\s*', '',value,flags=re.I)
    value = re.sub(r'^Comprised Of\s+', '',value,flags=re.I)
    value = re.sub(r'\s+\d+(?:Cupping.*)?$', '',value,flags=re.I)
    value = re.split(r'\s+(?:please note|special note|we recommend|we detect|with notes|notes(?:\s+(?:of|from))?|tasting notes|flavou?r(?:\s+(?:profile|notes))?|aroma|cupping|grade|screen|score|crop|harvest|organic|origin|region|country|sourcing|source partner|sourced|imported by|learn more|other|single origin|roast(?:ed|ing)?(?:\s+(?:in|level|profile))?|certifi\w*|altitudes?|elevations?|growing|brew it|this is)\b',value,maxsplit=1,flags=re.I)[0]
    value = re.split(r'\b(?:best\s+)?rest(?:ed|ing)?\b|\b(?:recommended rest|roasted for)\b',value,maxsplit=1,flags=re.I)[0]
    value = value.strip(' /•|,:;.-–—" ')
    value = re.sub(r'^(?:(?:SL\d+|Bourbon|Caturra|Catuai|Typica|Castillo|Colombia)[, /]+)+(?=(?:Washed|Natural|Honey)\b)','',value,flags=re.I)
    value = re.sub(r'^Both Origins Are (Natural|Washed)(?: Process)?$',r'\1',value,flags=re.I)
    if re.match(r'^(?:roast(?:ed|ing)?|brew(?:ing)?|filter|espresso|(?:light|medium|dark)(?:[ -](?:light|medium|dark))? roast(?:ed|ing)?)\b',value,re.I):
        return ''
    value = re.sub(r'\b(?:natraul|natrual|natual|nautral)\b','Natural',value,flags=re.I)
    value = re.sub(r'\bwased\b','Washed',value,flags=re.I)
    value = re.sub(r'\bnaturally processed(?: coffees)?\b','Natural',value,flags=re.I)
    value = re.sub(r'\bFully Washed Coffees\b','Washed',value,flags=re.I)
    value = re.sub(r'\b(?:wet-hauled|wet-hulling|wet hulling)\b','Wet Hulled',value,flags=re.I)
    value = re.sub(r',?\s+An Organic Compound.*$', '',value,flags=re.I)
    value = re.sub(r'\b(?:Arabica|Robusta)\b', '',value,flags=re.I)
    value = re.sub(r'^Organic\s*[, -]*\s*','',value,flags=re.I)
    value = re.sub(r'\s*(?:&|\band\b)\s*',' & ',value,flags=re.I)
    value = re.sub(r'\s*\(\s*\)\s*','',value)
    if not PROCESS_WORDS.search(value) or re.search(r'\b(?:varies|varied|various|unknown|not (?:disclosed|specified))\b',value,re.I):
        return ''
    aliases={'fully washed':'Washed','full washed':'Washed','washed process':'Washed','washed processing':'Washed',
             'wet process':'Washed','wet processed':'Washed','wet-processed':'Washed','wet-process':'Washed',
             'wet process (washed)':'Washed','washing':'Washed','natural processed coffees':'Natural','natural processed':'Natural','natural process':'Natural','natural processing':'Natural',
             'full natural':'Natural','fully natural':'Natural','dry process':'Natural','dry processed':'Natural',
             'dry-processed':'Natural','sun dried natural':'Natural','sun-dried natural':'Natural',
             'honey process':'Honey','honey processing':'Honey','giling basah':'Wet Hulled','gilling basah':'Wet Hulled',
             'wet-hulled':'Wet Hulled','wet-hulled (giling basah)':'Wet Hulled','semi washed':'Semi-Washed','semi-washed':'Semi-Washed',
             'swiss water process':'Swiss Water Decaf','swiss water processed':'Swiss Water Decaf','swiss water':'Swiss Water Decaf',
             'swp':'Swiss Water Decaf','ethyl acetate':'Ethyl Acetate Decaf','sugarcane':'Sugarcane Decaf','sugar cane':'Sugarcane Decaf'}
    if key(value) in aliases:
        return aliases[key(value)]
    # Routine drying boilerplate does not create another enum option; retain
    # the complete declaration in process_source. Timed/experimental protocols stay distinct.
    if not re.search(r'\d|\b(?:ferment\w*|anaerobic|aerobic|carbonic|thermal|yeast|co[ -]?ferment\w*|mossto)\b',value,re.I):
        for pattern,canonical in [(r'(?:fully |full )?washed','Washed'),(r'(?:fully |full )?natural(?: process(?:ed|ing)?)?','Natural'),
                                  (r'wet[ -]hulled','Wet Hulled'),(r'semi[ -]washed','Semi-Washed')]:
            match=re.match(r'^'+pattern+r'(?: coffee)?[, ]*(?:&|,)?\s*(?:sun[ -]?dried|sundried|dried|drying)\b',value,re.I)
            if match and not re.search(r'\b(?:washed|natural|honey|hulled|hulling|pulped)\b',value[match.end():],re.I):
                return canonical
    components=re.split(r'\s*(?:&|\+|/|,)\s*',value)
    simple={'natural':'Natural','washed':'Washed','honey':'Honey','wet hulled':'Wet Hulled','semi-washed':'Semi-Washed','pulped natural':'Pulped Natural'}
    if len(components)>1 and all(key(v) in simple for v in components):
        return ' & '.join(sorted({simple[key(v)] for v in components}))
    return name(value)



def roast_level(value):
    value = name(value)
    if not value:
        return ''
    cleaned = re.sub(r'\broast(?:ed|ing)?(?: level| profile)?\b', '', value, flags=re.I).strip(' :,-')
    # Keep the full source label separately. Agtron and unlabeled brand scales
    # cannot establish a calibrated level across roasters.
    for pattern, label in [(r'\b(?:light[\s/–-]+medium|medium[\s/–-]+light)\b', 'Light-Medium'),
                           (r'\b(?:medium[\s/–-]+dark|dark[\s/–-]+medium)\b', 'Medium-Dark'),
                           (r'\b(?:ultra|super)[ -]?light\b', 'Ultra Light'),
                           (r'\b(?:very|extra)[ -]light\b', 'Very Light'),
                           (r'\b(?:very|extra)[ -]dark\b', 'Very Dark'),
                           (r'\blight\b', 'Light'), (r'\bmedium\b', 'Medium'), (r'\bdark\b', 'Dark'),
                           (r'\bfull[ -]city\b', 'Full City'), (r'\bcity\b', 'City'),
                           (r'\bfrench\b', 'French'), (r'\bitalian\b', 'Italian'),
                           (r'\bnordic\b', 'Nordic'), (r'\bcinnamon\b', 'Cinnamon'),
                           (r'\bmoderate\b', 'Moderate')]:
        if re.search(pattern, cleaned, re.I):
            return label
    return ''


def roaster_place(city, region, country):
    country = {'united states': 'US', 'united states of america': 'US', 'usa': 'US',
               'canada': 'CA', 'united kingdom': 'GB', 'uk': 'GB', 'australia': 'AU',
               'singapore': 'SG', 'south korea': 'KR'}.get(key(country), str(country).upper().strip())
    states = dict(zip('AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY'.split(),
        ['Alabama','Alaska','Arizona','Arkansas','California','Colorado','Connecticut','Delaware','District of Columbia',
         'Florida','Georgia','Hawaii','Idaho','Illinois','Indiana','Iowa','Kansas','Kentucky','Louisiana','Maine','Maryland',
         'Massachusetts','Michigan','Minnesota','Mississippi','Missouri','Montana','Nebraska','Nevada','New Hampshire',
         'New Jersey','New Mexico','New York','North Carolina','North Dakota','Ohio','Oklahoma','Oregon','Pennsylvania',
         'Rhode Island','South Carolina','South Dakota','Tennessee','Texas','Utah','Vermont','Virginia','Washington',
         'West Virginia','Wisconsin','Wyoming']))
    region = str(region).strip()
    if country == 'US':
        region = re.sub(r'[,\s]+\d{5}(?:-\d{4})?$', '', region).strip()
        region = states.get(region.upper(), region)
    if not re.fullmatch(r'[A-Z]{2}',country) or country in {'XX','ZZ'}:
        country = ''
    city = ' '.join(str(city).split()).strip(' ,;.-')
    if key(city) in {'unknown','not disclosed','n/a','none'} or re.fullmatch(r'[\d -]+',city):
        city = ''
    if city and country == 'US':
        city = re.sub(r'\s*,\s*(?:'+re.escape(region)+r'|'+ '|'.join(states)+r')(?:\s+\d{5}(?:-\d{4})?)?$', '',city,flags=re.I)
        city = city.title()
        city = re.sub(r'\bMc([a-z])',lambda m:'Mc'+m[1].upper(),city)
        if region == 'Missouri' and re.sub(r'[^a-z]','',key(city)) in {'saintlouis','stlouis'}:
            city = 'St. Louis'
        if region == 'District of Columbia' and re.sub(r'[^a-z]','',key(city)) in {'washington','washingtondc'}:
            city = 'Washington'
        if region == 'Hawaii' and key(city).replace('-',' ') == 'kailua kona':
            city = 'Kailua-Kona'
        if region == 'New York' and key(city) in {'nyc','new york city'}:
            city = 'New York'
    return city, region, country


TITLE_COUNTRIES = ('Bolivia', 'Brazil', 'Burundi', 'China', 'Colombia', 'Costa Rica', 'Cuba',
             'Democratic Republic of the Congo', 'Dominican Republic', 'Ecuador', 'El Salvador',
             'Ethiopia', 'Guatemala', 'Haiti', 'Honduras', 'India', 'Indonesia', 'Jamaica', 'Kenya',
             'Laos', 'Madagascar', 'Malawi', 'Malaysia', 'Mexico', 'Myanmar', 'Nepal', 'Nicaragua',
             'Panama', 'Papua New Guinea', 'Peru', 'Philippines', 'Rwanda', 'South Sudan', 'Taiwan',
             'Tanzania', 'Thailand', 'Timor-Leste', 'Uganda', 'United States', 'Venezuela', 'Vietnam',
             'Yemen', 'Zambia', 'Zimbabwe')


@lru_cache(maxsize=8192)
def description_places(description):
    metadata = extract_metadata(description=description)
    farm = metadata['Farm']
    if not farm and re.match(r'^(?:Finca|Fazenda|Hacienda|Estate|Farm)\s+\S', metadata['Producer'], re.I):
        farm = clean_field('Farm', metadata['Producer'])
    return metadata['City'], farm


def places(row, *, cleared_fields=()):
    origin = clean_field('Origin', row.get('Origin', ''))
    region = clean_field('Region', row.get('Region', ''))
    city, farm = clean_field('City', row.get('City', '')), clean_field('Farm', row.get('Farm', ''))
    if not city or not farm:
        disclosed_city, disclosed_farm = description_places(str(row.get('Description', '') or ''))
        city = city or (disclosed_city if 'City' not in cleared_fields else '')
        farm = farm or (disclosed_farm if 'Farm' not in cleared_fields else '')
    farm_evidence = ''
    if not farm and 'Farm' not in cleared_fields:
        candidates = [(field, row.get(field, '')) for field in ['Origin', 'Region', 'Producer']]
        title = str(row.get('Bean Name', ''))
        if re.search(r'\b(?:Finca|Fazenda|Hacienda)\s+', title, re.I):
            # A bounded description name avoids appending lot/process names from
            # the product title. Require its meaningful words to occur in that title.
            disclosed = named_farm(row.get('Description', ''))
            words = set(key(disclosed).split()) - {'finca','fazenda','hacienda','el','la','los','las','de','del','do','dos','da','das'}
            if words and words <= set(key(title).split()):
                candidates.append(('Description', disclosed))
        candidates.append(('Bean Name', title))
        for field, value in candidates:
            explicit = named_farm(value)
            if explicit:
                farm, farm_evidence = explicit, f'Farm explicitly named in {field}: {explicit}'
                break
    if not farm and 'Farm' not in cleared_fields:
        # A suffix estate name in prose is usable only when the product title
        # independently identifies that estate. Seed donors and nearby estates
        # mentioned in the story must not become this coffee's origin.
        title_words = set(re.findall(r'\w+', key(row.get('Bean Name', ''))))
        for match in re.finditer(r"\b([A-Z][\w’'-]*(?:\s+[A-Z][\w’'-]*){0,4})\s+Estate\b", str(row.get('Description', ''))):
            estate = re.split(r"[’']s\s+", match[1])[-1]
            words = set(re.findall(r'\w+', key(estate)))
            if words and words <= title_words and not words & {'our','this','the','their','his','her'}:
                farm = clean_field('Farm', estate + ' Estate')
                if farm:
                    farm_evidence = f'Farm explicitly named in Description and product title: {farm}'
                    break
    result = place_fields(origin, region, city, farm, str(row.get('Bean Name', '')), 'City' in cleared_fields)
    # Cached values must not become shared mutable lists between exported rows.
    result = {field: list(value) if isinstance(value, list) else value for field, value in result.items()}
    if farm_evidence:
        result['location_source'] += ' · ' + farm_evidence
    return result


@lru_cache(maxsize=8192)
def place_fields(origin, region, city, farm, title, cleared_city):
    raw = ' · '.join(filter(None, [origin, city, region, farm]))
    text = key(origin + ' ' + region)
    text = re.sub(r'\bcolumbia\b', 'colombia', text)
    text = re.sub(r'\b(?:drc|dr congo|congo dr)\b', 'democratic republic of the congo', text)
    countries = country_names(origin) or country_names(region)
    if not countries and ',' in farm:
        # A country explicitly at the end of a farm address is usable geography.
        # A farm merely named "La India" is not evidence of an Indian origin.
        tail = key(farm.rsplit(',', 1)[-1])
        countries = [country for country in COUNTRIES if key(country) == tail]
    if not countries:
        title = re.sub(r'\bcolumbia\b', 'colombia', key(title))
        countries = [country for country in TITLE_COUNTRIES if re.search(r'\b' + re.escape(key(country)) + r'\b', title)]
    address_regions = []
    parts = [p.strip() for p in farm.split(',')]
    if len(parts) >= 3 and re.match(r'^(?:fazenda|finca|hacienda|estate|farm)\b', parts[0], re.I) and any(key(parts[-1]) == key(c) for c in COUNTRIES):
        farm = parts[0]
        address_regions = parts[1:-1]
        brazil_states = {'minas gerais','sao paulo','bahia','espirito santo','rio de janeiro','parana','goias','rondonia'}
        if len(parts) == 4 and key(parts[-1]) == 'brazil' and key(parts[-2]) in brazil_states:
            if not cleared_city:
                city = city or parts[1]
            address_regions = [parts[2]]
    if not region:
        # Preserve an origin's unlabeled place names as locality, never as city.
        region = re.sub(r'\bcolumbia\b', 'Colombia', origin, flags=re.I)
        for country in countries:
            region = re.sub(r'\b' + re.escape(country) + r'\b', '', region, flags=re.I)
        if farm:
            region = re.sub(r'^' + re.escape(farm) + r'\s*[,;:-]?\s*', '', region, flags=re.I)
        region = re.sub(r'\b\d+%|[&/]', '', region).strip(' ,;:-')
    # Administrative levels are not guessed from unlabeled origin strings.
    def place(value):
        value = re.sub(r'\bcolumbia\b', 'Colombia', value, flags=re.I)
        value = re.sub(r'^\d+%\s*', '', value)
        return re.sub(r'(?<=\s)(De|Do|Dos|Da|Das)\b', lambda m:m[0].lower(), name(value))
    farm = re.sub(r'^(?:finca|farm|estate)\s*:?\s+', '', farm, flags=re.I)
    farm = re.sub(r'\s*\([^)]*\bhectares?[^)]*\)', '', farm, flags=re.I)
    region, city, farm = place(region), place(city), place(farm)
    regions = list(dict.fromkeys(filter(None, [region, *map(place, address_regions)])))
    region = ', '.join(regions)
    return {'origin_country': ', '.join(countries), 'origin_countries': countries,
            'origin_city': city, 'origin_region': region, 'origin_regions': regions, 'origin_farm': farm,
            'location': ' · '.join(dict.fromkeys(filter(None, [', '.join(countries), city, region, farm]))),
            'location_source': raw}
