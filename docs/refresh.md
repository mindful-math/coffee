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

The scripts work from any directory and reuse the virtual environment. They do not delete or reinstall it on each run.

## Schedule weekly

Run `crontab -e` and add a Monday 8am job, using the absolute path to your checkout:

```cron
0 8 * * 1 /absolute/path/to/coffee/coffee weekly >> /absolute/path/to/coffee/weekly.log 2>&1
```

The computer must be awake with network access. This repo provides the command; it does not install a cron job automatically or send emails. Use `--prefs`, `--roasters`, `--data-dir` and `--output-dir` to override paths when needed.
