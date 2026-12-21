# Reviewing extraction issues

## Triage errors and remember decisions

For a local browser interface, run:

```sh
./coffee triage-ui
```

On macOS you can also double-click `triage-ui.command` in Finder. The launcher opens **Coffee triage** at `http://127.0.0.1:8502`; leave its terminal running and use Ctrl-C to stop it. It reuses the installed Streamlit dependency. To use another port, set `COFFEE_TRIAGE_PORT` before launching.

The queue starts with **All issues**, including every issue type. Choose **Needs review** to focus on variety conflicts, unknown roaster locations and changed correction sources; filter further by roaster, status or coffee name. **Open source page** opens the roaster page. The editor shows the extracted evidence beside editable metadata/location fields, with shortcuts to use the title or declared variety. Edit the value and choose **Save correction & next**. The source URL is prefilled; notes are optional under **Add a note**. **Save note & next** inside that expander keeps a follow-up note; **Mark reviewed & next** hides the unchanged issue from the open queue. **Saved decisions** shows the review history. Change the status filter to find noted/reviewed issues and reopen them.

The GUI and CLI share the same save path, `config/roasters.json` correction rules and `config/triage_notes.json` ledger. Saves recheck the current catalog before accepting a decision. Unchanged problems reuse corrections on future imports; changed source evidence returns for review. The interface reads saved snapshots; **Rescan** reloads those files without fetching stores. Saving a correction does not regenerate or deploy the public website; use the usual importer/weekly command to export it. It does not send email or start an LLM. `COFFEE_TRIAGE_ROOT` can point at a separate fixture directory for isolated UI testing.

Run `./coffee triage` after imports or weekly updates. It reads the latest successful saved catalog for each roaster, runs the same normalization as the public table, and writes `reports/triage.md` and `reports/triage.json`. It makes no network or LLM calls and does not refresh or deploy the website. Findings include missing roaster locations/coordinates, conflicting cultivars, missing country/variety/process, unverified bag weights, failed product pages, and source changes that invalidate an earlier correction. Variants are grouped by product URL; a missing weight in any offered size is still reported.

```sh
./coffee triage
./coffee triage --url https://example.com
./coffee triage --kind roaster_location --kind varietal_conflict
./coffee triage note ISSUE_ID --note 'Asked the roaster to confirm the variety'
./coffee triage ignore ISSUE_ID --note 'Source does not disclose this; reviewed'
./coffee triage reopen ISSUE_ID
```

Notes and ignore decisions persist in `config/triage_notes.json`, keyed to the subject and its observed evidence. An unchanged issue keeps the same ID across fetch dates, price changes and bag variants. Changed evidence gets a new ID and returns as open. Ignoring or noting an issue never changes the coffee data. `reopen` removes the review decision; it does not withdraw a saved correction. To withdraw one, remove its entry from `metadata_overrides` or `location_override` in `config/roasters.json` (and restore/re-resolve the roaster location fields when withdrawing a location correction).

Record a reviewed correction with the ID printed by the scan:

```sh
./coffee triage fix ISSUE_ID --set 'Variety=Pink Bourbon' \
  --source https://example.com/products/coffee --note 'Roaster confirmed the variety'
./coffee triage fix LOCATION_ISSUE_ID --set 'city=Reston' --set 'state=Virginia' --set 'country=US' \
  --source https://example.com/contact --note 'Published roastery address'
# Optionally add both --set latitude=... and --set longitude=... from a verified location source.
./coffee test https://example.com
```

Product corrections are stored in that roaster's `metadata_overrides`, keyed by exact product URL. Notes are optional for corrections and for marking an issue reviewed; the changed fields are recorded automatically in the review ledger. Each rule includes the title and original values of corrected fields in `when`, so it applies automatically when the same source inconsistency recurs. If the title or those source fields change, the correction stops applying and `correction_changed` asks for another review. A reviewed variety can prefer either the title or declared field; the original declared variety stays in the CSV and the variety tooltip cites the correction. Existing overrides without `when` retain their explicitly unconditional behavior.

Roaster location corrections are stored in a per-roaster `location_override` and in its current registry fields. They take precedence over older external location corrections during `./coffee test` and `./coffee locations`. Changing a city/state/country/ZIP clears stale coordinates; either supply both verified coordinates, or let the next `./coffee test URL` / `./coffee locations` resolve the corrected city. Weekly exports reuse the registry location. A city-only correction can therefore leave a separate coordinates issue until geocoding succeeds.

`./coffee triage fix` changes the registry and review ledger only. Future `./coffee test URL` and `./coffee weekly` exports reuse those corrections. Commit `config/roasters.json` and `config/triage_notes.json` to keep/share your reviewed rules; generated reports can be recreated. Source snapshots remain intact, and prices/weights cannot be manually overridden: those issues require a parser fix. Parser fixes should include an offline regression fixture so future refreshes repeat the corrected extraction.

The public `mindful-math/coffee/data.json` uses schema 4 dictionary columns to store repeated values once, reducing downloads and Git file size without losing offer fields or precision. The page expands these columns into the same rows before filtering. Local `reports/table.json` retains ordinary schema 3 offer objects, and the complete public CSV is unchanged. Python tools can read either format with `coffee_economics.catalogue_data.unpack_payload`; audits, directory imports and subsequent exports support both formats.
