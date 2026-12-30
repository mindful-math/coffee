# Refreshing and scheduling

## Run it

```sh
python3 -m venv venv
venv/bin/python -m pip install -r requirements.txt
./coffee weekly
```

Open `reports/latest.md` for the feed, `reports/latest.csv` for individual coffees, or `reports/roasters.csv` for the roaster comparison. Timestamped snapshots and reports are retained for future comparisons. Generated files are ignored by Git.

```sh
./coffee dashboard  # local Streamlit feed; automatically opens the latest snapshot
./coffee scrape     # catalogs only, without generating a report
```

The dashboard replaces the old graphs with preference matches, a roaster comparison, and a sortable table of available coffees. It includes a Northeast-only filter. Display filters do not change the underlying price benchmarks. No CSV upload is needed, but older scraper CSVs can still be uploaded; currency comparisons are disabled when currency metadata is missing.

A full refresh of more than 1,100 roasters makes thousands of catalog and product-page requests, so it can take a while. The command now uses eight independent workers, with sequential requests and a 0.5-second pause within each roaster. Each completed roaster prints progress, elapsed seconds, variant counts and checked/failed/skipped page counts. Reports and site exports are written after collection finishes; a running fetch does not progressively update the page.

```sh
./coffee weekly --workers 8 --roaster-timeout 180
./coffee weekly --no-details  # faster catalog-only pass; missing page metadata stays unknown
./coffee test https://www.allelocoffee.com/ --check-only --review
./coffee test https://www.allelocoffee.com/  # refresh this store and local exports
```

`--workers` accepts 1–16 (default 8). `--roaster-timeout` is a per-roaster request budget in seconds (default 180), checked between requests, rather than a hard process-kill timer. Connection attempts are capped at 5 seconds and reads at 20 seconds; timed-out reads and HTTP error responses are not retried automatically. One connection retry is allowed. A failed or incomplete catalog retains its prior successful observations and original dates. Once a complete catalog has been fetched, exhausted budgets stop optional page enrichment and explicitly mark skipped pages. Required variant-price requests must complete; partial prices are never published. Use a larger budget for a large store when full page enrichment is important.

HTTP 403 means the storefront refused access. A timeout means it did not answer in time. These remain recorded failures; they do not become an empty or fresh catalog. Bona initially returned HTTP 403 during this repair, then a retry succeeded in about 14 seconds. Review also removed two brewing-equipment listings; the imported catalog contains 24 available coffee offers. Check its current state with `./coffee test https://bonacoffeeroasters.com/ --check-only --review`.

Changes to the code apply to the next command invocation. An already running weekly process keeps its loaded parser and request settings. Let it finish before starting another writer to the same reports/site directories. Then run a single-store test/import to apply a new adapter without repeating the entire refresh.

The scripts work from any directory and reuse the virtual environment. They do not delete or reinstall it on each run.

## Schedule weekly

Run `crontab -e` and add a Monday 8am job, using the absolute path to your checkout:

```cron
0 8 * * 1 /absolute/path/to/coffee/coffee weekly >> /absolute/path/to/coffee/weekly.log 2>&1
```

The computer must be awake with network access. This repo provides the command; it does not install a cron job automatically or send emails. Use `--prefs`, `--roasters`, `--data-dir` and `--output-dir` to override paths when needed.
