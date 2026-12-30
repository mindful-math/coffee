# Adding and checking roasters

## Import the CoffeeBeaned directory

```sh
./coffee import-directory
./coffee import-directory --retry-failed  # retry previously failed website checks
```

This collects all state links published at [CoffeeBeaned](https://coffeebeaned.com/coffee-roaster-list/) using 100 listings per page. It validates each page against the site's pagination totals and stops at the declared last page. A repeated, missing or mismatched page fails the state instead of silently treating a truncated list as complete. Ads and the separate closed/down-site list are excluded.

The collector respects the site's robots.txt crawl delay (currently 30 seconds), caches pages and checkpoints every page. A fresh full crawl takes roughly half an hour. Interrupting and rerunning reuses cached pages and completed website checks. To fetch a fresh directory, delete `reports/coffeebeaned/cache/` first. To refresh registered catalogues, use the usual `./coffee weekly`; this directory importer only probes new domains.

All listings, names, state memberships, map links and source URLs are retained in `reports/coffeebeaned/directory.json` and the `coffeebeaned` field of `config/roaster_candidates.json`. Website domains are deduplicated across states; different published names for the same website remain in `directory_names` and `directory_listings`. State membership supplies a missing roaster state, with its directory source recorded. It never supplies a guessed city or bean origin.

New websites are checked directly with the existing Shopify, Squarespace, Square Online and WooCommerce adapters, with eight concurrent website checks by default. This first pass uses catalogues and their descriptions, skipping optional individual product-page enrichment; unchecked details stay unknown. Use `--details` for product-page checks on newly attempted websites, or `./coffee test URL --review` for a deeper check of any store. Failed checks remain retryable leads with the actual error; they are not registered as priced catalogues. A supported catalogue needs at least one available priced coffee with a verified net bag size. Existing registry entries, reviewed corrections and original catalogue fetch dates are preserved.

Every unique directory website appears in the on-page coverage table, including failed or unsupported leads. Only verified offers enter the comparison table. `reports/coffeebeaned/import-summary.json` records completion and import counts; per-domain CSVs and results live in `reports/coffeebeaned/checks/`. Extraction, deduplication, validation and integration are deterministic Python scripts; there are no runtime LLM calls. The command updates local exports only.
## Award-list additions and renamed roasters

`seeds/roaster-seeds-roast-awards.txt` contains the US additions and requested retries from the December 16, 2026 review of Roast magazine's award list. Driftaway, Kafiex, Bridge City and Metropolis are included. Peerless and Crimson Cup passed retries; Crimson Cup uses `shop.crimsoncup.com`. Portola was unsupported at that check; the newer Square Online adapter has not yet been verified against Portola, Coda requires a nopCommerce adapter, and Higher Ground's original website returns an error while its alternate official store has an empty public catalogue. Diagnostics are in `reports/roast-awards/`.

Huckleberry's retained December 13 snapshot marked all 69 variants unavailable, so the table correctly displayed zero offers for that snapshot. A fresh catalogue fetch restored 57 available comparison offers without changing stock flags manually. The catalogue is now US-only. Previously checked foreign stores remain archived in the registry with `enabled: false`; public offers and coverage exclude them. `coffee/config.json` stores `roaster_countries: ["US"]`, which also governs later exports and rejects explicit non-US storefront imports.

Wonderstate Coffee and Taylor Lane use their current names. Registry `previous_names` aliases connect old snapshots, corrections, comparison history and saved filter links to the current name without rewriting source CSVs or their fetch times. `previous_urls` connects old domains and marketing sites to the canonical storefront, preventing a later directory import or `./coffee test` of an old link from creating another store. Original directory names and links remain in the recorded source evidence.
## Check catalogue metadata

```sh
./coffee audit
```

This offline audit checks every exported varietal, process, roaster country and city for invalid values, metadata fragments, noncanonical spellings and violations of the US-only scope. It writes `reports/metadata-audit/audit.json` and `issues.csv`, including example source links, and exits nonzero if it finds problems. The publisher runs the same checks before replacing public data. Regression fixtures cover the actual elevation, crop, certification, process-rating, inline-span and ZIP-code failures found in the December 16 audit.

Varietal parsing stops at adjacent metadata headings. Certifications, bag sizes, elevations, crop years, species-only names and placeholders such as Varies become unknown. Genuine codes such as USDA 762, SL28 and JARC 74110 remain valid; unfamiliar explicitly disclosed cultivar names are retained without guessing a replacement. The [WCR catalogue](https://varieties.worldcoffeeresearch.org/about-the-catalog/whats-included) is not exhaustive; [Royal Coffee documents USDA 762](https://royalcoffee.com/blogs/blog/indonesian-coffee-cultivars-and-varieties). Stored descriptions cannot overwrite a better bounded source field with following tasting notes.

Processes exclude ratings, roast instructions, certifications and other adjacent fields. Routine synonyms/drying boilerplate normalize to the named method; meaningful fermentation durations and experimental protocols remain distinct. `process_source` retains the declaration in CSV and the process-cell tooltip. Explicit wine, spirits, tea, cacao and equipment categories are excluded from coffee comparisons.

Roaster cities normalize case, punctuation and unambiguous local spelling variants. Countries accept country codes rather than ZIPs; Copper Horse stays Ithaca, New York, US, with 14850 stored as its postal code. Source-backed location overrides persist on refresh. No missing city is invented. The cleanup report records location changes, excluded foreign stores and before/after facet values. Source snapshots, coffee prices, weights and original fetch times stay intact.

## Square Online and Allelo

Allelo moved from Squarespace's `/coffee-shop` collection to Square Online. Its registry now points to `https://www.allelocoffee.com` with `type: square_online`. The adapter reads the public storefront bootstrap, anonymous shipping catalog, product details and each SKU's actual price, labeled net bag size and stock flags. It validates pagination totals and rejects missing SKU prices, ambiguous shipping locations and partial catalogs. The live verification returned five coffees and ten size offers. It does not substitute product price ranges or shipping weights for variant prices and net coffee weights. Undisclosed farm/process/origin details remain unknown.

Use `./coffee test URL --check-only --review` to inspect first, then `./coffee test URL` to update the registry, snapshot and local site. `./test URL` and `./test.sh URL` are compatibility shortcuts. Square Online support currently requires one explicitly declared shipping location; unsupported configurations fail with diagnostics.
