# Coffee Economics

A weekly coffee shopping feed: available coffees from 55 roasters, your preferred varieties and tasting notes first, and straightforward price comparisons across roasters. No API keys or AI parsing required.

The goal is to see what roasters actually charge without relying on search rankings. Prices measure cost, not cup quality.

## Run it

```sh
python3 -m venv venv
venv/bin/python -m pip install -r requirements.txt
./weekly.sh
```

Open `reports/latest.md` for the feed, `reports/latest.csv` for individual coffees, or `reports/roasters.csv` for the roaster comparison. Timestamped snapshots and reports are retained for future comparisons. Generated files are ignored by Git.

```sh
./visualize.sh  # local Streamlit feed; automatically opens the latest snapshot
./scrape.sh     # catalogs only, without generating a report
```

The dashboard replaces the old graphs with preference matches, a roaster comparison, and a sortable table of available coffees. It includes a Northeast-only filter. Display filters do not change the underlying price benchmarks. No CSV upload is needed, but older scraper CSVs can still be uploaded; currency comparisons are disabled when currency metadata is missing.

The scripts work from any directory and reuse the virtual environment. They do not delete or reinstall it on each run.

## Preferences

Edit `pref.txt`, one keyword or phrase per line:

```text
pink bourbon
juicy
java
sl9
# Optional aliases count as a single preference:
gesha | geisha
```

Matches search the name, **full description**, and tags. They are case insensitive, accent insensitive, and match complete words/phrases. `SL9`, `SL-9`, and `SL 9` match each other; `JavaScript` does not match `java`. Blank lines and `#` comments are ignored. Matches promote coffees rather than hiding everything else. Coffees matching more preference lines come first, then lower relative prices. An empty preferences file produces a price-ranked feed.

Preview edits in the dashboard or regenerate from an existing snapshot without contacting any stores:

```sh
./weekly.sh --from-csv data/raw_data_YYYYMMDD_HHMMSS_microseconds.csv
./weekly.sh --prefs my-preferences.txt --bag-group small
```

`--bag-group` accepts `standard` (default), `retail` (over 150g through 500g), `small` (up to 150g), `bulk` (over 500g), or `all`. Standard offers selects one bag per coffee, preferring retail bags, then small-only releases, then bulk-only offers. That keeps limited 100g releases in the feed without filling it with every bulk option. `all` includes one offer per coffee in each size band. All comparisons keep these size bands separate.

## What counts as a good price?

- Normalize each bag price to a **250g equivalent**, showing the actual price, bag weight and currency alongside it.
- Compare with coffees from **other roasters** in the same currency, size band, and decaf status. USD and CAD are never mixed; no exchange rate is assumed.
- Prefer a shared preference (for example, pink bourbon) when there are at least **3 peer coffees from 2 other roasters**. Otherwise, explicitly label the broader comparison as “All coffees in size band.”
- Calculate each peer roaster's median price, then take the median of those medians. This gives each roaster equal weight, regardless of catalog size.
- Show the percentage above/below that benchmark, peer counts and the comparison used. **Negative means cheaper.** At least 15% below is “Lower price”; at least 15% above is “Higher price”; otherwise “Near peers.” Small peer groups receive no value rating.

Within a size band, the available offer nearest 250g is selected, with lower unit price breaking size-distance ties. Whole beans are preferred when grind choices exist. Labeled variant weights take precedence over Shopify's `grams`, which often includes packaging. If there is no labeled weight, Shopify grams are used and the raw snapshot records the weight source. Unknown weights are excluded from price comparisons and listed separately in the dashboard.

The roaster table shows median equivalent prices and median relative prices across its coffees. Its catalog mix still matters: rare lots, process, roast, origin and quality are not fully controlled for. A lower price is a shopping signal, not a claim that two roasters sell identical coffee. Shipping, taxes, subscriptions, discount codes and free-shipping thresholds are excluded. Confirm final availability and pricing at checkout.

## Weekly changes and reliability

Each run stores a complete snapshot per successful roaster, including sold-out variants. Subsequent feeds flag new listings, restocks and bag price changes; they also list variants no longer available. The first run establishes a baseline. Changes are since each roaster's last successful check, so missed weeks and temporary failures do not become false sold-out notices.

Requests have timeouts and retries. Catalog pagination continues until an empty page, with a repeated-page guard. If a page fails, the whole roaster is excluded for that run. Source coverage and failures appear in the report and dashboard. If every source fails, existing reports are preserved. Exit codes: `0` complete, `2` partial coverage with a usable report, `1` no catalogs fetched or invalid invocation. Older snapshots without currency and stable variant IDs are not used as change baselines.

## Schedule weekly

Run `crontab -e` and add a Monday 8am job, using the absolute path to your checkout:

```cron
0 8 * * 1 /absolute/path/to/coffee/weekly.sh >> /absolute/path/to/coffee/weekly.log 2>&1
```

The computer must be awake with network access. This repo provides the command; it does not install a cron job automatically or send emails. Use `--prefs`, `--roasters`, `--data-dir` and `--output-dir` to override paths when needed.

## Roaster coverage

The editable registry is `roasters.json`. It has 55 roasters, including 26 in the nine Northeast states, with state/country metadata and **live-checked public Shopify catalog endpoints**. This is a broad starter registry, not an exhaustive directory of US roasters.

| Northeast state | Roasters |
|---|---|
| Maine | Tandem, Coffee By Design |
| New Hampshire | Flight |
| Vermont | Abracadabra, Uncommon |
| Massachusetts | Little Wolf, Gracenote, Broadsheet, George Howell, Atomic, Tiny Arms |
| Rhode Island | New Harvest |
| Connecticut | Ilse |
| New York | Sey, Regalia, Touchy, Parlor, Partners, Joe, Gimme |
| New Jersey | Modcup, Black River, Royal Mile |
| Pennsylvania | Passenger, Elixr, ReAnimator |

Other US coverage includes Onyx, Verve, Prodigal, Hydrangea, B&W, Counter Culture, Brandywine, Flower Child, Heart, Ceremony, Proud Mary, Luminous, Little Waves, Methodical, Huckleberry, Sweet Bloom, Metric, Ruby, Madcap, Botz, Perc, Dune, Kuma, Anchorhead, and Go Get Em Tiger. September, Colorfull, Traffic and Subtext are retained as separate CAD comparisons.

The scraper currently supports Shopify only. Roasters such as [Vivid](https://vividcoffee.com/), [Bolt](https://www.boltcoffeeco.com/), and [Wayfarer](https://www.wayfarerroasters.com/) have storefronts that need another adapter. Some other stores block public catalog requests. These are gaps, rather than evidence that the roasters have no coffee available.

To add a supported store:

```json
{"name": "Example", "url": "https://example.com/collections/coffee", "coffee_collection": true, "state": "Massachusetts", "country": "US"}
```

Prefer a coffee-only collection. For a whole-store URL, leave out `coffee_collection` so products require coffee evidence. Product names, types and tags filter out merchandise, subscriptions, wholesale-only listings, sets, ready-to-drink products, and equipment. Heuristics can miss unusual listings. Add `"enabled": false` to temporarily skip a store; unsupported scraper types fail configuration validation.

## Checks

```sh
venv/bin/python -m unittest discover -s tests -v
```

Tests cover preference matching, labeled weights, product filtering, pagination failures, availability, currency/size/decaf separation, peer weighting, sparse groups, restocks, price changes, source failures, historical baselines, and empty reports.
