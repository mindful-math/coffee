# Coffee Economics

A weekly coffee shopping feed: available coffees from registered US roasters, your preferred varieties and tasting notes first, and straightforward price comparisons across roasters. No API keys or AI parsing required.

The goal is to see what roasters actually charge without relying on search rankings. Prices measure cost, not cup quality.

## Public coffee table

`./weekly.sh` also updates `../mindful-math/coffee/`, the **Comparing Roasters** page in the personal site. No server or API key is needed by the page. All single-bag sizes and distinct prices are included, independently of the preference feed's `--bag-group` setting. Case packs and other multipacks are excluded. Every column can be sorted; roaster, individual varieties, processes, process groups, country, city, region/locality, farm and coffee type have independent select/deselect filters. Currency is a single selection (USD by default), and search includes coffee origins and farms.

The bag-grams filter supports `=`, `<`, `≤`, `>` and `≥` with a user-entered threshold. It starts at **Any size**, with no threshold prefilled; reset also clears it. Unknown net weights cannot match a numeric condition. Equality uses the same 0.1g precision shown in the table. Saved view links include the selected comparison and threshold. Filtering changes which bag offers are shown, including normalized-price sorting; source prices and quantities remain unchanged.

Open **Sources & comparison notes** for the per-roaster coverage table, or download `coffee/coverage.csv` (`reports/coverage.csv` locally). It shows the original catalog fetch time, the number of currently displayed coffees whose product pages were checked, available offers and country coverage. Unknown origin metadata can mean not checked, not extracted or not disclosed. The parser supports technical definition lists, table cells, adjacent labels and Onyx's value-before-label layout. It does not invent cities from geographic locality names.

Explicit labeled catalog fields take precedence over looser product-page text; pages fill missing fields and title-based fallbacks. Retained descriptions can be reparsed without changing their original fetch dates. Pipe/slash-delimited metadata and Sweet Bloom's product summary fields are supported. Country/region/city/farm filters keep published localities separate from explicitly labeled cities. The coverage table also counts non-current or inaccessible product listings excluded from the comparison.

Onyx also requires membership in its current storefront's product cards, configured with `current_product_selector` in `roasters.json`. Stock flags in a catalog alone do not establish a current listing. Archive tags/templates, explicit archive redirects, locked pages and redirects to a different product cannot enter the current table. A broken current-collection adapter fails the source check instead of silently trusting its stock flags; old Onyx snapshots without current-listing evidence are excluded from the public table. Archive links in site navigation are not treated as evidence that a live product is archived.

Roast Local is linked for discovery, not used as a price or freshness authority. `roaster_candidates.json` records the small set individually reviewed, with source profile URLs and adapter-check dates. Acoustic Java and Snowy Owl were verified directly and imported on December 13, 2026; Honeysuckle did not expose supported Shopify metadata. The directory's thousands of other listings have not all been checked or imported. Each enabled US roaster is rechecked by the weekly run; its actual dates appear in the coverage download.

The comparison exports are `reports/table.csv` and `reports/table.json`. Columns include linked roaster and coffee names via separate URL fields, original `date_fetched`, `bag_price_usd`, `bag_quantity_g`, `price_per_250g_usd`, original `bag_label`, `location`, `varietal`, and `process`. `varietals` is a list: Pink Bourbon / Caturra matches **either** selected component. Names normalize case, percentages, Geisha/Gesha, SL numbers and 74-110/74110, while retaining unfamiliar cultivars. Process names normalize casing and known typos such as Natraul, and exclude rest advice; composite process descriptions remain distinct from their broader process group. CSV list fields are JSON arrays.

Location has normalized `origin_country`, `origin_countries`, `origin_city`, `origin_region` (region/locality) and `origin_farm` fields, with the source text preserved in `location_source`. Columbia/Colombia map to Colombia for coffee origin. Unlabeled place names remain locality rather than being guessed as cities. Roaster addresses never supply bean origins. Non-USD offers retain their original currency and prices in `currency`, `bag_price` and `price_per_250g`; their USD fields stay empty. There is no currency conversion. Missing metadata and weights are never invented.

Exact duplicate comparison facts collapse to the newest fetch date, including duplicate grind options. `reports/table_history.csv` retains distinct historical facts (including price changes), with the latest fetch date for each duplicate. The public table uses the latest successful **complete catalog per roaster**, so removed sizes and sold-out coffees do not remain as current offers. Failed or untested roasters retain older records with their original dates; the page marks stale checks and offers a recent-only filter. Raw snapshots retain full variant evidence. For this public comparison, unverified Shopify shipping weights are recorded separately in `shipping_weight_g` and are **never used as net bag weight or normalized prices**. Only explicitly labeled net weights are compared. The local legacy preference feed still allows its documented Shopify-weight fallback.

```sh
./test https://montacoffeeco.com/
./test https://www.allelocoffee.com/coffee-shop --check-only --review
./test https://neighborscoffee.shop/ https://laluzcoffee.com/ --review
./test --file roaster-seeds.txt --review
./test.sh https://example.com/collections/coffee --name "Example Coffee"
./weekly.sh --site-dir /path/to/mindful-math/coffee
./weekly.sh --no-site  # comparison exports and local reports only
```

`./test` and `./test.sh` are equivalent. They discover a store's platform, name and currency, check its catalog and product pages, and add a supported store to `roasters.json` and its available offers to the public table. Shopify, public Squarespace commerce collections, and WooCommerce public Store API catalogs are supported by both this command and the weekly refresh. Square Online needs a separate adapter. Existing domains reuse their configured collection and name, including www/non-www variants. Other roasters' dated offers remain intact. At least one available priced coffee with a verified net bag size is required to register a store; other available offers with unknown sizes remain explicit unknowns, without normalized prices. Failed stores do not get registered. Batch runs continue after failures and return a nonzero exit status if any shop fails.

`--check-only` saves diagnostics without changing the registry, snapshots or website. Each URL gets `reports/tests/HOST/result.json` and `review.md`; `--review` also saves `raw.csv`, `normalized.csv`, and a ready-to-use agent review task in `review.md`. It flags uncertain weights, failed/archived pages and cultivar contradictions. Case/known typo normalization runs automatically. When a specific cultivar in a product name conflicts with the variety field, the name supplies the filter value with a visible source-conflict note; both claims remain in varietal_source/varietal_declared and the source rows stay intact. For example, Allelo's Topazio and Yellow Bourbon descriptions currently declare Geisha. The review packet is input for Codex or another agent; this CLI does not start an LLM or silently rewrite source claims.

For a source-backed metadata correction, first import the store, then create an overrides JSON keyed by exact product URL:

```json
{
  "https://example.com/products/coffee": {
    "fields": {"Variety": "Pink Bourbon", "Roast level": "Light"},
    "source_url": "https://example.com/products/coffee",
    "note": "Explain the published evidence that establishes this correction."
  }
}
```

Run `./test https://example.com --overrides corrections.json --check-only --review` to inspect, then repeat without `--check-only` to persist. Corrections are stored in the roaster registry, apply to weekly exports, and take precedence over extracted metadata. Prices and weights cannot be overridden this way; fix their extraction against actual variant evidence. No overrides were guessed for contradictory sources.

A successful import stores a dated snapshot. `--no-details`, `--no-site`, `--data-dir`, `--output-dir` and `--roasters` are also supported. `--no-details` skips optional enrichment; WooCommerce still reads purchase forms when needed for exact variant prices. This imports data; the automated test suite remains the unittest command below.

The page also displays and filters **roast level** and **Blend?**. Roast levels preserve disclosed descriptions with casing/range normalization, not an assumed cross-roaster calibration. Blend includes explicitly identified field blends and community/regional lots combining producers. Single geographic origin and blend are independent: Neighbors' Jinotega is a single-origin Nicaraguan community lot pooled from several producers. Several cultivars from one farm do not by themselves prove separate lots were blended. A separate **Multiple varieties?** facet selects named cultivar mixtures, with bullets and shared color names expanded (Red and Yellow Caturra → two varieties). Blend values include supporting evidence in a tooltip/CSV; an origin or cultivar label alone leaves blend status unknown. Unknown is selectable. **Missing data** starts at Show all rows. Its optional modes require price/weight, country/varietal/process, or every displayed comparison field except distance. Every-field mode also needs city, farm, roast level and blend status, so it may remove all rows. A live summary reports matching counts and the most commonly missing fields. Reset restores Show all rows and clears bag-size/radius conditions; old hide_unknowns links retain the explicit every-field meaning.

**Roasters near a location** searches cities/postal codes through Open-Meteo/GeoNames, lets readers select a pin and enter miles or km, and enables a radius only when explicitly checked. Device location is optional and used locally in the tab. Location/radius are not included in shared view URLs. Distances use straight lines to published storefront coordinates or approximate roaster city centers, not driving distances or an inventory of cafés. Unknown coordinates are excluded only during radius filtering. Roaster country, state/region and city are also regular facets, separate from bean origin. `./locations.sh` fills missing roaster cities from public Shopify metadata and geocodes unambiguous city/region/country matches; importer runs resolve new roaster cities too. Coordinates and source references persist in `roasters.json`; they are not inferred from coffee origin or updated to the reader's location.

Nearby results show only imported roasters with available offers and known coordinates, after any other active filters. They are not a complete directory of local businesses. `./test URL` imports a new supported store automatically; `./test --file roaster-seeds-dmv.txt --review` imports/refreshes the verified Northern Virginia/DC seed list. Caffè Amouri, Rare Bird and Foundation were also checked directly; their current storefronts need Square Online or Wix adapters and are discovery leads rather than priced comparison rows.

City matching accepts Washington / Washington D.C. in the District of Columbia and prefers a unique administrative city over unrelated same-named neighborhoods. Ambiguous cities otherwise stay unresolved. `roaster_location_overrides.json` records source-backed city/region/country/ZIP corrections for stores without public location metadata; Cervantes' published ZIP disambiguates Springfield, and Café Kreyol's contact page supplies its Manassas location. Sources remain recorded in the registry and comparison CSV. These are approximate city centers, not street-address geocoding.

Each refresh generates `reports/newsletter.md` and an email-ready `reports/newsletter.eml`, a short deterministic summary of newly available coffee listings and bag price changes, using only disclosed metadata. One entry represents a coffee, even if it has several bag sizes. The first check establishes a baseline. A newly available coffee can be a restock; this is not a release-date claim. Normal refreshes send no email.

The page's **Subscribe by email** button opens a blank email to `coffee-economics+subscribe@googlegroups.com`. Readers send it from their intended address and follow Google's confirmation reply. The address is also shown for readers without a configured mail app. A separate link opens [coffee-economics on Google Groups](https://groups.google.com/g/coffee-economics) for web joining and membership settings. The static site does not store email addresses or claim to add people automatically. The group must allow visitors to join or request membership and be visible on the web; see [Google's join instructions](https://support.google.com/groups/answer/1067205) and [group settings](https://support.google.com/groups/answer/2464926). Group visibility was corrected on December 13, 2026; conversation and member-list visibility can stay private.

Varietal/process preferences apply to the website. **Copy filtered view** saves those selections, search, currency, date filter and sorting in a URL; bookmarks restore them. All group members receive the same update.

For optional automatic group posting, configure SMTP credentials in the process environment, then explicitly enable notifications:

```sh
export COFFEE_SMTP_HOST=smtp.gmail.com
export COFFEE_SMTP_PORT=587
export COFFEE_SMTP_USER=your-sending-address
export COFFEE_SMTP_FROM=your-sending-address
# Set COFFEE_SMTP_PASSWORD securely in your environment (for Gmail, an app password).
./weekly.sh --notify
```

The sender must have permission to post to `coffee-economics@googlegroups.com`. SMTP uses STARTTLS; credentials are never written into site files. For Gmail, use an [app password with 2-Step Verification](https://support.google.com/accounts/answer/185833), if your account supports it; do not use your normal account password. This opt-in command sends one shared message for new coffees or bag price changes, skips the initial baseline/no-change runs, and records accepted update IDs in `reports/notifications.json` to avoid repeating the same snapshot. SMTP acceptance does not prove group or inbox delivery; Google may moderate posts. Keep this state file between cron runs, and run one job at a time. No real email was sent during implementation. Before enabling a scheduled sender, verify group join access and delivery with your account. SMTP credentials and a scheduled sender are not configured by this repo.

`subscribe_email`, `signup_url`, `group_email` and the canonical `site_url` are in `mindful-math/coffee/config.json`. The default URL is `https://mindful-math.github.io/coffee/`.

Site files are local changes. Commit and push the updated `mindful-math` checkout through its normal publishing workflow to update the live GitHub Pages site. A cron run updates the local checkout and reports; deployment must be added separately if desired. `weekly.sh` and `test.sh` do not commit or push either repository.

If a run prints `Feed: .../reports/latest.md` and then fails its catalogue facet audit, the local feed and fetched snapshot were saved, but the site export was blocked. Fix the reported extraction issue, then rerun `./weekly.sh --from-csv data/raw_data_YYYYMMDD_HHMMSS_microseconds.csv` with that run's snapshot to regenerate offline. Original fetch dates remain unchanged, and the audit still checks the repaired values before replacing site data.

## Import the CoffeeBeaned directory

```sh
./import-coffeebeaned
./import-coffeebeaned --retry-failed  # retry previously failed website checks
```

This collects all state links published at [CoffeeBeaned](https://coffeebeaned.com/coffee-roaster-list/), including DC, using 100 listings per page. It validates each page against the site's pagination totals and stops at the declared last page. A repeated, missing or mismatched page fails the state instead of silently treating a truncated list as complete. Ads and the separate closed/down-site list are excluded.

The collector respects the site's robots.txt crawl delay (currently 30 seconds), caches pages and checkpoints every page. A fresh full crawl takes roughly half an hour. Interrupting and rerunning reuses cached pages and completed website checks. To fetch a fresh directory, delete `reports/coffeebeaned/cache/` first. To refresh registered catalogues, use the usual `./weekly.sh`; this directory importer only probes new domains.

All listings, names, state memberships, map links and source URLs are retained in `reports/coffeebeaned/directory.json` and the `coffeebeaned` field of `roaster_candidates.json`. Website domains are deduplicated across states; different published names for the same website remain in `directory_names` and `directory_listings`. State membership supplies a missing roaster state, with its directory source recorded. It never supplies a guessed city or bean origin.

New websites are checked directly with the existing Shopify, Squarespace and WooCommerce adapters, with eight concurrent website checks by default. This first pass uses catalogues and their descriptions, skipping optional individual product-page enrichment; unchecked details stay unknown. Use `--details` for product-page checks on newly attempted websites, or `./test URL --review` for a deeper check of any store. Failed checks remain retryable leads with the actual error; they are not registered as priced catalogues. A supported catalogue needs at least one available priced coffee with a verified net bag size. Existing registry entries, reviewed corrections and original catalogue fetch dates are preserved.

Every unique directory website appears in the on-page coverage table, including failed or unsupported leads. Only verified offers enter the comparison table. `reports/coffeebeaned/import-summary.json` records completion and import counts; per-domain CSVs and results live in `reports/coffeebeaned/checks/`. Extraction, deduplication, validation and integration are deterministic Python scripts; there are no runtime LLM calls. The command updates local exports only.

## Award-list additions and renamed roasters

`roaster-seeds-roast-awards.txt` contains the US additions and requested retries from the December 16, 2026 review of Roast magazine's award list. Driftaway, Kafiex, Bridge City and Metropolis are included. Peerless and Crimson Cup passed retries; Crimson Cup uses `shop.crimsoncup.com`. Portola still requires a Square Online adapter, Coda requires a nopCommerce adapter, and Higher Ground's original website returns an error while its alternate official store has an empty public catalogue. Diagnostics are in `reports/roast-awards/`.

Huckleberry's retained December 13 snapshot marked all 69 variants unavailable, so the table correctly displayed zero offers for that snapshot. A fresh catalogue fetch restored 57 available comparison offers without changing stock flags manually. The catalogue is now US-only. Previously checked foreign stores remain archived in the registry with `enabled: false`; public offers and coverage exclude them. `coffee/config.json` stores `roaster_countries: ["US"]`, which also governs later exports and rejects explicit non-US storefront imports.

Wonderstate Coffee and Taylor Lane use their current names. Registry `previous_names` aliases connect old snapshots, corrections, comparison history and saved filter links to the current name without rewriting source CSVs or their fetch times. `previous_urls` connects old domains and marketing sites to the canonical storefront, preventing a later directory import or `./test` of an old link from creating another store. Original directory names and links remain in the recorded source evidence.

## Check catalogue metadata

```sh
./audit-catalogue
```

This offline audit checks every exported varietal, process, roaster country and city for invalid values, metadata fragments, noncanonical spellings and violations of the US-only scope. It writes `reports/metadata-audit/audit.json` and `issues.csv`, including example source links, and exits nonzero if it finds problems. The publisher runs the same checks before replacing public data. Regression fixtures cover the actual elevation, crop, certification, process-rating, inline-span and ZIP-code failures found in the December 16 audit.

Varietal parsing stops at adjacent metadata headings. Certifications, bag sizes, elevations, crop years, species-only names and placeholders such as Varies become unknown. Genuine codes such as USDA 762, SL28 and JARC 74110 remain valid; unfamiliar explicitly disclosed cultivar names are retained without guessing a replacement. The [WCR catalogue](https://varieties.worldcoffeeresearch.org/about-the-catalog/whats-included) is not exhaustive; [Royal Coffee documents USDA 762](https://royalcoffee.com/blogs/blog/indonesian-coffee-cultivars-and-varieties). Stored descriptions cannot overwrite a better bounded source field with following tasting notes.

Processes exclude ratings, roast instructions, certifications and other adjacent fields. Routine synonyms/drying boilerplate normalize to the named method; meaningful fermentation durations and experimental protocols remain distinct. `process_source` retains the declaration in CSV and the process-cell tooltip. Explicit wine, spirits, tea, cacao and equipment categories are excluded from coffee comparisons.

Roaster cities normalize case, punctuation and unambiguous local spelling variants. Countries accept country codes rather than ZIPs; Copper Horse stays Ithaca, New York, US, with 14850 stored as its postal code. Source-backed location overrides persist on refresh. No missing city is invented. The cleanup report records location changes, excluded foreign stores and before/after facet values. Source snapshots, coffee prices, weights and original fetch times stay intact.

## Triage errors and remember decisions

For a local browser interface, run:

```sh
./triage-ui
```

On macOS you can also double-click `triage-ui.command` in Finder. The launcher opens **Coffee triage** at `http://127.0.0.1:8502`; leave its terminal running and use Ctrl-C to stop it. It reuses the installed Streamlit dependency. To use another port, set `COFFEE_TRIAGE_PORT` before launching.

The queue starts with **All issues**, including every issue type. Choose **Needs review** to focus on variety conflicts, unknown roaster locations and changed correction sources; filter further by roaster, status or coffee name. **Open source page** opens the roaster page. The editor shows the extracted evidence beside editable metadata/location fields, with shortcuts to use the title or declared variety. Edit the value and choose **Save correction & next**. The source URL is prefilled; notes are optional under **Add a note**. **Save note & next** inside that expander keeps a follow-up note; **Mark reviewed & next** hides the unchanged issue from the open queue. **Saved decisions** shows the review history. Change the status filter to find noted/reviewed issues and reopen them.

The GUI and CLI share the same save path, `roasters.json` correction rules and `triage_notes.json` ledger. Saves recheck the current catalog before accepting a decision. Unchanged problems reuse corrections on future imports; changed source evidence returns for review. The interface reads saved snapshots; **Rescan** reloads those files without fetching stores. Saving a correction does not regenerate or deploy the public website; use the usual importer/weekly command to export it. It does not send email or start an LLM. `COFFEE_TRIAGE_ROOT` can point at a separate fixture directory for isolated UI testing.

Run `./triage` after imports or weekly updates. It reads the latest successful saved catalog for each roaster, runs the same normalization as the public table, and writes `reports/triage.md` and `reports/triage.json`. It makes no network or LLM calls and does not refresh or deploy the website. Findings include missing roaster locations/coordinates, conflicting cultivars, missing country/variety/process, unverified bag weights, failed product pages, and source changes that invalidate an earlier correction. Variants are grouped by product URL; a missing weight in any offered size is still reported.

```sh
./triage
./triage --url https://example.com
./triage --kind roaster_location --kind varietal_conflict
./triage note ISSUE_ID --note 'Asked the roaster to confirm the variety'
./triage ignore ISSUE_ID --note 'Source does not disclose this; reviewed'
./triage reopen ISSUE_ID
```

Notes and ignore decisions persist in `triage_notes.json`, keyed to the subject and its observed evidence. An unchanged issue keeps the same ID across fetch dates, price changes and bag variants. Changed evidence gets a new ID and returns as open. Ignoring or noting an issue never changes the coffee data. `reopen` removes the review decision; it does not withdraw a saved correction. To withdraw one, remove its entry from `metadata_overrides` or `location_override` in `roasters.json` (and restore/re-resolve the roaster location fields when withdrawing a location correction).

Record a reviewed correction with the ID printed by the scan:

```sh
./triage fix ISSUE_ID --set 'Variety=Pink Bourbon' \
  --source https://example.com/products/coffee --note 'Roaster confirmed the variety'
./triage fix LOCATION_ISSUE_ID --set 'city=Reston' --set 'state=Virginia' --set 'country=US' \
  --source https://example.com/contact --note 'Published roastery address'
# Optionally add both --set latitude=... and --set longitude=... from a verified location source.
./test https://example.com
```

Product corrections are stored in that roaster's `metadata_overrides`, keyed by exact product URL. Notes are optional for corrections and for marking an issue reviewed; the changed fields are recorded automatically in the review ledger. Each rule includes the title and original values of corrected fields in `when`, so it applies automatically when the same source inconsistency recurs. If the title or those source fields change, the correction stops applying and `correction_changed` asks for another review. A reviewed variety can prefer either the title or declared field; the original declared variety stays in the CSV and the variety tooltip cites the correction. Existing overrides without `when` retain their explicitly unconditional behavior.

Roaster location corrections are stored in a per-roaster `location_override` and in its current registry fields. They take precedence over older external location corrections during `./test` and `./locations.sh`. Changing a city/state/country/ZIP clears stale coordinates; either supply both verified coordinates, or let the next `./test URL` / `./locations.sh` resolve the corrected city. Weekly exports reuse the registry location. A city-only correction can therefore leave a separate coordinates issue until geocoding succeeds.

`./triage fix` changes the registry and review ledger only. Future `./test URL` and `./weekly.sh` exports reuse those corrections. Commit `roasters.json` and `triage_notes.json` to keep/share your reviewed rules; generated reports can be recreated. Source snapshots remain intact, and prices/weights cannot be manually overridden: those issues require a parser fix. Parser fixes should include an offline regression fixture so future refreshes repeat the corrected extraction.

The public `mindful-math/coffee/data.json` uses schema 4 dictionary columns to store repeated values once, reducing downloads and Git file size without losing offer fields or precision. The page expands these columns into the same rows before filtering. Local `reports/table.json` retains ordinary schema 3 offer objects, and the complete public CSV is unchanged. Python tools can read either format with `catalogue_data.unpack_payload`; audits, directory imports and subsequent exports support both formats.

## Repository layout

The root scripts are kept together so the shell commands work without installing a Python package:

| Files | Purpose |
| --- | --- |
| `weekly.sh`, `weekly.py` | Refresh catalogs, build local reports and export the site table |
| `test`, `test.sh`, `test_roaster.py` | Check or import roasters, including batch URLs and review packets |
| `scrape.py`, `storefronts.py` | Catalog adapters, product-page checks and variant extraction |
| `coffee_metadata.py`, `normalization.py`, `roaster_rules.py` | Extract, normalize and correct source metadata |
| `roaster_locations.py`, `locations.sh`, `coverage_report.py` | Roaster coordinates and source coverage |
| `triage`, `triage.py`, `triage_notes.json` | Offline issue reports, persistent review notes and source-backed corrections |
| `triage-ui`, `triage-ui.command`, `triage_app.py` | Local browser interface for the same triage queue and corrections |
| `publish.py`, `notify.py`, `app.py` | Static exports, opt-in email delivery and the local dashboard |
| `roasters.json`, `roaster-seeds*.txt`, `roaster_candidates.json`, `roaster_location_overrides.json` | Public roaster configuration, discovery leads and sourced location corrections |
| `tests/` | Offline regression tests using temporary files and mocked network/email calls |
| `data/`, `reports/`, `venv/` | Local snapshots, generated output/delivery state and installed dependencies |

New generated CSVs, status files and reports are ignored. Six legacy catalog CSVs remain tracked under `data/`; they contain public shopping data and are not refresh baselines without successful-status evidence. Keep snapshots and `reports/notifications.json` locally between runs: they preserve comparison history and delivery state. The public page, its configuration and its generated CSV/JSON exports belong in the sibling `mindful-math/coffee/` directory.

SMTP credentials belong in the process environment, never in `roasters.json`, source-backed overrides, source code or public exports. Local `.env` files, common private-key/credential files and Streamlit secrets are ignored; the scripts do not load `.env` automatically. Credential-free `.env.example` and `.env.sample` files may be committed. Git ignore rules do not remove files already tracked or erase history; inspect staged changes before committing.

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

Matches search the name, **full description**, tags, and extracted coffee metadata (including variety and process). They are case insensitive, accent insensitive, and match complete words/phrases. `SL9`, `SL-9`, and `SL 9` match each other; `JavaScript` does not match `java`. Blank lines and `#` comments are ignored. Matches promote coffees rather than hiding everything else. Coffees matching more preference lines come first, then lower relative prices. An empty preferences file produces a price-ranked feed.

Preview edits in the dashboard or regenerate from an existing snapshot without contacting any stores:

```sh
./weekly.sh --from-csv data/raw_data_YYYYMMDD_HHMMSS_microseconds.csv
./weekly.sh --prefs my-preferences.txt --bag-group small
```

`--bag-group` accepts `standard` (default), `retail` (over 150g through 500g), `small` (up to 150g), `bulk` (over 500g), or `all`. Standard offers selects one bag per coffee, preferring retail bags, then small-only releases, then bulk-only offers. That keeps limited 100g releases in the feed without filling it with every bulk option. `all` includes one offer per coffee in each size band. All comparisons keep these size bands separate.

## What counts as a good price?

- Normalize each bag price to a **250g equivalent**, showing the actual price, bag weight and currency alongside it.
- Compare with coffees from **other roasters** in the same currency, size band, decaf status, and declared coffee type. **Blends, field blends, single-origin lots and unknown types stay separate.** Currencies are never mixed; no exchange rate is assumed.
- Prefer matching **variety + process**, then variety alone, then process alone, then a shared preference. Each cohort needs at least **3 peer coffees from 2 other roasters**. Otherwise use the same coffee type in the size band. The comparison column explicitly labels broader fallbacks and uncontrolled metadata. Variety comparisons use the complete declared value, with Geisha/Gesha and SL-number spellings normalized; mixed varieties are not silently reduced to one recognized cultivar.
- Calculate each peer roaster's median price, then take the median of those medians. This gives each roaster equal weight, regardless of catalog size.
- Show the percentage above/below that benchmark, peer counts and the comparison used. **Negative means cheaper.** At least 15% below is “Lower price”; at least 15% above is “Higher price”; otherwise “Near peers.” Small peer groups receive no value rating.

Within a size band, the available offer nearest 250g is selected, with lower unit price breaking size-distance ties. Whole beans are preferred when grind choices exist. Labeled variant weights take precedence over Shopify's `grams`, which often includes packaging. If there is no labeled weight, Shopify grams are used and the raw snapshot records the weight source. Unknown weights are excluded from price comparisons and listed separately in the dashboard.

The roaster table splits median equivalent prices and median relative prices by coffee type and process group. Its catalog mix still matters: varieties, rare lots, roast, origin and quality are not fully controlled for. A lower price is a shopping signal, not a claim that two roasters sell identical coffee. Shipping, taxes, subscriptions, discount codes and free-shipping thresholds are excluded. Confirm final availability and pricing at checkout.

## Coffee details and dates

Every available coffee includes variety, processing, origin/region, producer/farm, elevation, roast level and tasting notes where disclosed. Product-page checks run by default because stores such as SEY and September omit important details from catalog JSON. Each in-stock product page is fetched once, regardless of bag variants; four roasters are checked concurrently, with sequential paced requests per store. Detail failures retain valid catalog offers and show a failed page status. These checks take longer than a catalog-only run:

```sh
./weekly.sh --no-details       # faster catalog-only refresh; pages marked Not checked
./weekly.sh --max-age-days 3   # tighten the default seven-day catalog freshness threshold
```

The Markdown report and CSV distinguish:

- **Fetched At / catalog age**: when the public catalog was retrieved. Checks older than seven days (configurable), unknown timestamps and future timestamps cannot receive or influence price ratings. Old listings remain visible with their status. Offline regeneration preserves original timestamps.
- **Page Checked At / Page status**: whether and when the product page was retrieved. A successful fetch verifies retrieval, not stock accuracy or bean freshness.
- **Published At / Updated At**: Shopify listing timestamps. Inventory changes can update these; neither is a roast date.
- **Harvest**: the green coffee crop date or season, kept at the published precision (day, month, year or window). The static site exposes this under **Show additional data**, off by default, with an optional filter. Missing dates stay unknown; arrival dates, roast dates and listing timestamps never supply a harvest date. Narrative text and empty placeholders are excluded.
- **Roast date**: a disclosed product date or the selected variant's roast-date option, kept verbatim. An omitted year stays unknown; schedules and harvest dates never supply one.
- **Rest guidance / Rested listing / Roast schedule**: the source's advice or claims. A rested label alone does not establish batch age. A published schedule may be stale and does not promise a particular roast date.

Missing details display as “Not disclosed”; unchecked pages display as “Not checked”. Metadata is extracted from labeled fields, explicit product names and tags, with evidence retained in the CSV. Narrative mentions of other varieties are not assigned to the coffee. Classification is heuristic; an unmarked blend may still be unknown or classified as a lot. Open the linked product page before ordering. The dashboard adds coffee type, variety, process and recent-check filters; these display filters do not change benchmarks.

## Weekly changes and reliability

Each run stores a complete snapshot per successful roaster, including sold-out variants. Subsequent feeds flag new listings, restocks and bag price changes; they also list variants no longer available. The first run establishes a baseline. Changes are since each roaster's last successful check, so missed weeks and temporary failures do not become false sold-out notices.

Requests have timeouts and retries. Catalog pagination continues until a short or empty page, with a repeated-page guard. If a catalog page fails, the whole roaster is excluded for that run. Source coverage, check timestamps, page-check counts and failures appear in the report and dashboard. If every source fails, existing reports are preserved. Exit codes: `0` complete catalog coverage, `2` partial catalog coverage with a usable report, `1` no catalogs fetched or invalid invocation. Product-page failures are reported separately and retain valid catalog listings. Older snapshots without currency and stable variant IDs are not used as change baselines.

## Schedule weekly

Run `crontab -e` and add a Monday 8am job, using the absolute path to your checkout:

```cron
0 8 * * 1 /absolute/path/to/coffee/weekly.sh >> /absolute/path/to/coffee/weekly.log 2>&1
```

The computer must be awake with network access. This repo provides the command; it does not install a cron job automatically or send emails. Use `--prefs`, `--roasters`, `--data-dir` and `--output-dir` to override paths when needed.

## Roaster coverage

The editable registry is `roasters.json`, with state/country metadata and public Shopify catalog endpoints. Catalog and page-check recency are recorded on each run and exposed in the coverage download. This is a starter registry, not an exhaustive directory of US roasters.

| Northeast state | Roasters |
|---|---|
| Maine | Tandem, Coffee By Design |
| New Hampshire | Flight |
| Vermont | Abracadabra, Uncommon |
| Massachusetts | Little Wolf, Gracenote, Broadsheet, George Howell, Atomic, Tiny Arms, Acoustic Java, Snowy Owl |
| Rhode Island | New Harvest |
| Connecticut | Ilse |
| New York | Sey, Regalia, Touchy, Parlor, Partners, Joe, Gimme |
| New Jersey | Modcup, Black River, Royal Mile |
| Pennsylvania | Passenger, Elixr, ReAnimator |

Other US coverage includes Onyx, Verve, Prodigal, Hydrangea, B&W, Counter Culture, Brandywine, Flower Child, Heart, Ceremony, Proud Mary, Luminous, Little Waves, Methodical, Huckleberry, Sweet Bloom, Metric, Ruby, Madcap, Botz, Perc, Dune, Kuma, Anchorhead, and Go Get Em Tiger. Moonwake and Minmax add US specialty and explicitly dated roast listings. September, Colorfull, Traffic, Subtext, Rogue Wave and Rabbit Hole are retained as separate CAD comparisons. The four additions (Moonwake, Minmax, Rogue Wave and Rabbit Hole) were checked against public catalogs on December 13, 2026; each run rechecks availability.

The scraper currently supports Shopify only. Roasters such as [Vivid](https://vividcoffee.com/), [Bolt](https://www.boltcoffeeco.com/), and [Wayfarer](https://www.wayfarerroasters.com/) have storefronts that need another adapter. Some other stores block public catalog requests. These are gaps, rather than evidence that the roasters have no coffee available.

To add a supported store:

```json
{"name": "Example", "url": "https://example.com/collections/coffee", "coffee_collection": true, "state": "Massachusetts", "country": "US"}
```

Prefer a coffee-only collection. For a whole-store URL, leave out `coffee_collection` so products require coffee evidence. Product names, types and tags filter out merchandise, subscriptions, wholesale-only listings, sets, ready-to-drink products, and equipment. Heuristics can miss unusual listings. Add `"enabled": false` to temporarily skip a store; unsupported scraper types fail configuration validation.

## Checks

```sh
venv/bin/python -m unittest discover -s tests -v
node --test ../mindful-math/tests/test_coffee.cjs
```

Tests cover preference matching, labeled weights, product filtering, pagination failures, availability, currency/size/decaf/type separation, variety/process cohorts, peer weighting, stale/unknown/future checks, metadata boundaries, variant roast dates, detail failures, restocks, price changes, historical baselines, and offline reports that preserve their original dates.

Canonical cultivar labels include Typica Mejorado (also sold as Mejorado), Ruiru 11, Tim Tim, Anacafé 14 and SL28/SL34. Empty/percentage-only parentheses are removed, and SL28. Batian becomes two selections. Existing facet links migrate through exported aliases. Bounded technical HTML fields survive export rather than being overwritten by flattened prose. Recognizable farm addresses are separated from farm names; a Brazilian farm/city/state/country address such as Guariroba supplies the city and state, while ambiguous geography remains locality. Region/locality facets can match either the disclosed region or address state via origin_regions. Original source text and fetch dates remain intact.
