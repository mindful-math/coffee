"""Local review desk for saved coffee catalog issues."""

from coffee_economics.paths import ROOT

import json
import os
from pathlib import Path
from html import escape

import pandas as pd
import streamlit as st

from coffee_economics.triage import annotate, read_json, save_decision, scan, valid_source
from coffee_economics.weekly import prior_inventory

KINDS = {'varietal_conflict':'Varietal conflict', 'roaster_location':'Roaster location',
         'correction_changed':'Changed source', 'missing_metadata':'Missing metadata',
         'bag_weight':'Bag weight', 'product_page':'Product page'}
FIELDS = {'Variety':'Varietal(s)', 'Process':'Process', 'Origin':'Country / origin',
          'Region':'Region', 'City':'Origin city', 'Farm':'Farm', 'Producer':'Producer',
          'Elevation':'Elevation', 'Roast level':'Roast level'}
LOCATION = {'city':'Roaster city', 'state':'State / region', 'country':'Country code',
            'postal_code':'Postal code', 'latitude':'Latitude', 'longitude':'Longitude'}


@st.cache_data(show_spinner=False)
def saved_inventory(directory, signature):
    return prior_inventory(directory)


@st.cache_data(show_spinner=False)
def current_findings(raw, registry):
    return scan(raw, registry)


def snapshot_signature(directory):
    return tuple((p.name, p.stat().st_mtime_ns, p.stat().st_size)
                 for p in sorted(directory.glob('raw_data_*')) if p.suffix in {'.csv', '.json'})


def main():
    st.set_page_config(page_title='Coffee triage', page_icon='☕', layout='wide')
    st.html('<style>' + Path(__file__).with_name('triage.css').read_text() + '</style>')
    root = Path(os.environ.get('COFFEE_TRIAGE_ROOT', str(ROOT)))
    registry_path, notes_path, data_dir = root/'config/roasters.json', root/'config/triage_notes.json', root/'data'
    title, reload = st.columns([4, 1], vertical_alignment='center')
    title.title('Coffee triage')
    if reload.button('Rescan', width='stretch'):
        saved_inventory.clear()
        current_findings.clear()
    if 'notice' in st.session_state:
        st.success(st.session_state.pop('notice'))
    try:
        registry = json.loads(registry_path.read_text())
        notes = read_json(notes_path, {'schema_version':1, 'issues':{}})['issues']
        raw = saved_inventory(str(data_dir), snapshot_signature(data_dir))
        findings = annotate(current_findings(raw, registry), notes)
    except (OSError, ValueError, KeyError, TypeError) as error:
        st.error(f'Could not load saved catalogs: {error}')
        st.stop()

    review, history = st.tabs(['Review', 'Saved decisions'])
    with history:
        if not notes:
            st.info('No decisions saved yet.')
        else:
            history_rows = [{'Roaster':row.get('roaster', ''), 'Coffee':row.get('coffee', ''),
                'Issue':KINDS.get(row['kind'], row['kind']), 'Decision':row['status'],
                'Correction':', '.join(f'{key}: {value}' for key,value in row.get('changes', {}).items()),
                'Note':row['note'], 'Source':row.get('source_url', ''), 'Reviewed':row.get('reviewed_at', '')}
                for row in sorted(notes.values(), key=lambda row:row.get('reviewed_at', ''), reverse=True)]
            st.dataframe(pd.DataFrame(history_rows), hide_index=True, width='stretch')
    st.sidebar.header('Queue')
    scope = st.sidebar.radio('Issues', ['All issues', 'Needs review'], key='scope')
    defaults = ['varietal_conflict', 'roaster_location', 'correction_changed'] if scope == 'Needs review' else list(KINDS)
    kinds = st.sidebar.multiselect('Issue types', list(KINDS), default=defaults, format_func=KINDS.get, key=f'kinds_{scope}')
    status = st.sidebar.multiselect('Status', ['open','noted','ignored'], default=['open'], format_func=str.title)
    roasters = sorted({r['roaster'] for r in findings})
    roaster = st.sidebar.selectbox('Roaster', ['All roasters', *roasters])
    search = st.sidebar.text_input('Search coffees or notes').strip().casefold()
    items = [r for r in findings if r['kind'] in kinds and r['status'] in status
             and (roaster == 'All roasters' or r['roaster'] == roaster)
             and (not search or search in ' '.join([r['roaster'],r.get('coffee',''),r['note'],r['problem']]).casefold())]
    st.sidebar.caption(f'{len(items)} in this queue · {len(findings)} total findings')
    with review:
        if raw.empty:
            st.info('No saved catalog snapshots yet. Import a roaster or run ./coffee weekly first.')
        if not items:
            st.info('No issues match this queue.')
            return
        by_id = {r['id']:r for r in items}
        pending = st.session_state.pop('pending_issue', None)
        if pending in by_id:
            st.session_state.issue_picker = pending
        elif st.session_state.get('issue_picker') not in by_id:
            st.session_state.issue_picker = items[0]['id']
        selected = st.selectbox('Issue', list(by_id),
            format_func=lambda key:f'{by_id[key]["roaster"]} — {by_id[key].get("coffee", "Location")} · {KINDS[by_id[key]["kind"]]}',
            key='issue_picker')
        item = by_id[selected]
        index = list(by_id).index(selected)
        previous, position, next_button = st.columns([1, 3, 1], vertical_alignment='center')
        if previous.button('← Previous', disabled=index == 0, width='stretch'):
            st.session_state.pending_issue = items[index-1]['id']
            st.rerun()
        position.caption(f'{index+1} of {len(items)} · {item["status"].title()}')
        if next_button.button('Next →', disabled=index == len(items)-1, width='stretch'):
            st.session_state.pending_issue = items[index+1]['id']
            st.rerun()
        st.subheader(item.get('coffee') or item['roaster'])
        st.write(item['problem'])
        if valid_source(item['url']):
            st.link_button('Open source page ↗', item['url'])
        evidence, editor = st.columns([1, 2], gap='large')
        with evidence:
            st.markdown('**Source values**')
            rows = ''.join(f'<tr><th scope="row">{escape(key.replace("_", " ").title())}</th><td>{escape(str(value) if value is not None else "Unknown")}</td></tr>'
                           for key,value in item['evidence'].items())
            st.html(f'<table class="source-values"><tbody>{rows}</tbody></table>')
            if item.get('source_fields'):
                with st.expander('All extracted metadata'):
                    st.json(item['source_fields'])
        prefix = item['id']
        with editor:
            editable = item['kind'] in {'roaster_location','varietal_conflict','missing_metadata','correction_changed'}
            changes = {}
            if editable:
                st.markdown('**Correction**')
                if item['kind'] == 'roaster_location':
                    current = next(r for r in registry if r['name'] == item['roaster'])
                    columns = st.columns(2)
                    location_values = {}
                    for i,(field,label) in enumerate(LOCATION.items()):
                        initial = '' if current.get(field) is None else str(current[field])
                        value = columns[i%2].text_input(label, value=initial, key=f'{prefix}_{field}')
                        location_values[field] = value.strip()
                        if value.strip() != initial:
                            changes[field] = value.strip()
                    if {'latitude', 'longitude'} & changes.keys():
                        changes.update({key:location_values[key] for key in ['latitude', 'longitude']})
                else:
                    if item['kind'] == 'varietal_conflict':
                        title_choice, declared_choice = st.columns(2)
                        if title_choice.button('Use title variety', key=f'{prefix}_title'):
                            st.session_state[f'{prefix}_Variety'] = item['evidence']['displayed']
                        if declared_choice.button('Use declared variety', key=f'{prefix}_declared'):
                            st.session_state[f'{prefix}_Variety'] = item['source_fields']['Variety']
                    fields = ['Variety'] if item['kind'] == 'varietal_conflict' else st.multiselect(
                        'Fields to correct', list(FIELDS), default=missing_fields(item), format_func=FIELDS.get, key=f'{prefix}_fields')
                    for field in fields:
                        field_key = f'{prefix}_{field}'
                        st.session_state.setdefault(field_key, item['source_fields'].get(field, ''))
                        value = st.text_input(FIELDS[field], key=field_key)
                        changes[field] = value.strip()
                source = st.text_input('Evidence URL', value=item['url'], key=f'{prefix}_source')
            else:
                source = ''
                st.info('This issue needs a parser or source fix. Save a note or mark it reviewed below.')
            with st.expander('Add a note (optional)'):
                note = st.text_area('Note', value=item.get('note',''), key=f'{prefix}_note')
                if st.button('Save note & next', key=f'{prefix}_note_save'):
                    persist('note', item, items, index, root, source=source, note=note)
            if item['status'] != 'open' and st.button('Reopen issue', key=f'{prefix}_reopen'):
                persist('reopen', item, items, index, root)
            fix, ignore = st.columns(2)
            if fix.button('Save correction & next', type='primary', disabled=not editable, key=f'{prefix}_save', width='stretch'):
                if not changes:
                    st.error('Change a field before saving a correction.')
                else:
                    persist('fix', item, items, index, root, changes=changes, source=source, note=note)
            if ignore.button('Mark reviewed & next', key=f'{prefix}_ignore', width='stretch'):
                persist('ignore', item, items, index, root, source=source, note=note)


def missing_fields(item):
    if item['kind'] == 'correction_changed':
        return ['Variety']
    return [field for source,field in [('origin_country','Origin'),('varietal','Variety'),('process','Process')]
            if source in item['problem']] or ['Variety']


def persist(action, item, items, index, root, *, changes=None, source='', note=''):
    try:
        save_decision(action, item['id'], root/'config/roasters.json', root/'data', root/'config/triage_notes.json',
                      changes=changes, source_url=source.strip(), note=note.strip())
    except (ValueError, OSError, KeyError, TypeError) as error:
        st.error(str(error))
        return
    if len(items) > 1:
        st.session_state.pending_issue = items[(index+1)%len(items)]['id']
    st.session_state.notice = 'Correction saved for future imports and weekly exports.' if action == 'fix' else 'Review saved.'
    st.rerun()


if __name__ == '__main__':
    main()
