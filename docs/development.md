# Development and path migration

Run `./coffee check`, or `venv/bin/python -m unittest discover -s tests -v` from the repository root. Tests mock network/email calls and use temporary configuration and snapshots; the Streamlit tests use AppTest without starting a server. Run the site's JavaScript checks separately with `node --test ../mindful-math/tests/*.cjs` (personal site in sibling directory).

## Python modules

All application code is in the `coffee_economics` package. Use absolute package imports and run command modules with `python -m coffee_economics.MODULE`.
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

The browser reader lives in the sibling `mindful-math/coffee/coffee.js`. Public JSON uses schema 4 dictionary columns; `coffee_economics.catalogue_data.unpack_payload` accepts both this format and legacy offer objects. `reports/table.json` keeps ordinary schema 3 rows.

## Local state and secrets

Keep local snapshots and `reports/notifications.json` between runs: they preserve comparison and delivery history. Six legacy public catalog CSVs remain tracked in `data/`; they are not refresh baselines without successful-status evidence.

SMTP credentials belong in process environment variables, never tracked JSON, source code or public exports. `.env` files, common credential/private-key files and Streamlit secrets are ignored; the application does not load `.env` automatically. Credential-free example environment files may be committed. Ignore rules do not remove files already tracked or erase history.
