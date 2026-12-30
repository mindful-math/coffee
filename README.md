# Coffee Economics

Available coffees and bag prices from registered US roasters. Data comes from public storefronts and ETL is deterministic Python. There is nothing to be said about a roast quality here as this is quite subjective - the repo is exclusively for economic diff'ing and presumes roasters are not lying (bad assumption in this day and age I know).


## Start here

```sh
python3 -m venv venv
venv/bin/python -m pip install -r requirements.txt
./coffee weekly
```

Read `reports/latest.md` for the preference feed.

## Commands

| Command | Purpose |
| --- | --- |
| `./coffee weekly` | Refresh roasters, reports and the local comparison page |
| `./coffee test URL [URL ...]` | Check/import shops; add `--check-only --review` to inspect first |
| `./coffee test --file seeds/roaster-seeds-dmv.txt` | Check/import a list of roasters |
| `./coffee audit` | Audit the current exported catalogue offline |
| `./coffee triage` | Report saved-data issues and record review decisions |
| `./coffee triage-ui` | Open the local review desk on port 8502 |
| `./coffee locations` | Resolve missing roaster coordinates |
| `./coffee collect-loffee` / `import-loffee` | Collect Loffee Labs US leads / check missing stores and integrate |
| `./coffee import-directory` | Collect CoffeeBeaned, check new leads and integrate |
| `./coffee collect-directory` / `check-directory FILE` | Run directory collection/checking separately |
| `./coffee scrape` | Save catalog snapshots without reports |
| `./coffee dashboard` | Open the local preference dashboard on port 8501 |
| `./coffee check` | Run the offline regression suite |

Use `./coffee COMMAND --help` for options. The launcher uses `venv/bin/python` when available. It works from any working directory: defaults stay anchored to this checkout, while paths you provide are relative to your current directory.

## Where things live

```text
coffee                 Main command
coffee_economics/      Python application and reusable modules
  ui/                  Streamlit apps and their stylesheet
config/                Roaster registry, preferences, corrections and review ledger
seeds/                 URL lists for batch imports
scripts/               Compatibility launchers and macOS review-desk shortcut
docs/                  Detailed workflows and methodology
tests/                 Offline regression fixtures and tests
data/                  Local fetched snapshots
reports/               Generated reports, diagnostics and email delivery state
venv/                  Local dependencies
```

Edit `config/pref.txt` for preference keywords and `config/roasters.json` for registered roasters. Source-backed location corrections live in `config/roaster_location_overrides.json`; reviewed triage decisions live in `config/triage_notes.json`. These editable files remain tracked.

## Guides

- [Refreshes, offline recovery and cron](docs/refresh.md)
- [Adding roasters, directory imports and audits](docs/roasters.md)
- [Triage, corrections and the review desk](docs/triage.md)
- [Comparison fields, filters and methodology](https://github.com/mindful-math/mindful-math.github.io/blob/main/coffee/README.md)
- [Development, module map and path migration](docs/development.md)

`./weekly.sh`, `./test` and `./test.sh` remain compatibility shortcuts. Other old launchers now live under `scripts/`; for example `scripts/triage-ui.command` opens the review desk on macOS. Prefer `./coffee` for new commands and cron jobs. Direct Python execution uses modules, for example `venv/bin/python -m coffee_economics.weekly --help`.

- [Normalization, countries and retail scope](docs/normalization.md)
