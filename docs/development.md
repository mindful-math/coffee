# Development and path migration

Run `./coffee check`, or `venv/bin/python -m unittest discover -s tests -v` from the repository root. Tests mock network/email calls and use temporary configuration and snapshots; the Streamlit tests use AppTest without starting a server. Run the site's JavaScript checks separately with `node --test ../mindful-math/tests/*.cjs`.

## Python modules

All application code is in the `coffee_economics` package. Use absolute package imports and run command modules with `python -m coffee_economics.MODULE`; Python files are no longer top-level scripts.

| Modules under `coffee_economics/` | Responsibility |
| --- | --- |
| `cli.py`, `__main__.py` | Dispatch the `./coffee` and module commands |
| `paths.py` | Anchor configuration, snapshots, reports and sibling site paths |
| `weekly.py`, `test_roaster.py`, `audit_catalogue.py` | Refresh, importer and audit workflows |
| `scrape.py`, `storefronts.py` | Catalog adapters, availability, variants and product-page checks |
| `coffee_metadata.py`, `normalization.py`, `roaster_rules.py` | Extraction, canonical values and reviewed corrections |
| `roaster_identity.py`, `roaster_locations.py`, `catalogue_scope.py` | Names, location evidence and country scope |
| `publish.py`, `catalogue_data.py`, `coverage_report.py`, `notify.py` | Exports, lossless public encoding, coverage and optional delivery |
| `coffeebeaned.py`, `directory_import.py` | Directory collection and resumable store checks |
| `triage.py`, `ui/triage_app.py`, `ui/triage.css` | Shared review logic and Streamlit review desk |
| `ui/app.py` | Local preference dashboard |

The browser reader lives in the sibling `mindful-math/coffee/coffee.js`. Public JSON uses schema 4 dictionary columns; `coffee_economics.catalogue_data.unpack_payload` accepts both this format and legacy offer objects. `reports/table.json` keeps ordinary schema 3 rows. Deploy a changed public encoding with its matching browser reader; the CSV remains the complete readable export.

## Moved paths

| Previous path | Current path or command |
| --- | --- |
| Top-level `*.py` | `coffee_economics/`, with Streamlit apps under `ui/` |
| `roasters.json`, `pref.txt` | `config/roasters.json`, `config/pref.txt` |
| `roaster_candidates.json`, `roaster_location_overrides.json`, `triage_notes.json` | Same filenames under `config/` |
| `roaster-seeds*.txt` | Same filenames under `seeds/` |
| `triage`, `triage-ui`, `audit-catalogue`, `locations.sh`, `scrape.sh`, `visualize.sh`, `import-coffeebeaned` | Compatibility launchers under `scripts/`; prefer `./coffee COMMAND` |
| `triage-ui.command` | `scripts/triage-ui.command` |
| `weekly.sh`, `test`, `test.sh` | Still available at the root |

Default paths use the checkout containing `coffee_economics/paths.py`, never the process working directory. The sibling export target remains `../mindful-math/coffee/`. Explicit `--site-dir`, `--data-dir`, `--output-dir`, `--roasters` and `--prefs` paths still work. When using an alternate triage root through `COFFEE_TRIAGE_ROOT` or a directory-import `--root`, put its registry/ledger in `ROOT/config/` and its snapshots in `ROOT/data/`.

Update external cron jobs, editor tasks and bookmarks that used moved launchers. Existing jobs calling the root `weekly.sh` continue to work. The guides use `./coffee` as the canonical interface.

## Local state and secrets

Keep local snapshots and `reports/notifications.json` between runs: they preserve comparison and delivery history. Six legacy public catalog CSVs remain tracked in `data/`; they are not refresh baselines without successful-status evidence.

SMTP credentials belong in process environment variables, never tracked JSON, source code or public exports. `.env` files, common credential/private-key files and Streamlit secrets are ignored; the application does not load `.env` automatically. Credential-free example environment files may be committed. Ignore rules do not remove files already tracked or erase history.
