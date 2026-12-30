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

This offline audit checks every exported varietal, process, farm, roaster country and city for invalid values, metadata fragments, noncanonical spellings and violations of the US-only scope. It writes `reports/metadata-audit/audit.json` and `issues.csv`, including example source links, and exits nonzero if it finds problems. The publisher runs the same checks before replacing public data. Regression fixtures cover the actual elevation, crop, certification, process-rating, inline-span and ZIP-code failures found in the December 16 audit.

Varietal parsing stops at adjacent metadata headings. Certifications, bag sizes, elevations, crop years, species-only names and placeholders such as Varies become unknown. Genuine codes such as USDA 762, SL28 and JARC 74110 remain valid; unfamiliar explicitly disclosed cultivar names are retained without guessing a replacement. The [WCR catalogue](https://varieties.worldcoffeeresearch.org/about-the-catalog/whats-included) is not exhaustive; [Royal Coffee documents USDA 762](https://royalcoffee.com/blogs/blog/indonesian-coffee-cultivars-and-varieties). Stored descriptions cannot overwrite a better bounded source field with following tasting notes.

Processes exclude ratings, roast instructions, certifications and other adjacent fields. Routine synonyms/drying boilerplate normalize to the named method; meaningful fermentation durations and experimental protocols remain distinct. `process_source` retains the declaration in CSV and the process-cell tooltip. Explicit wine, spirits, tea, cacao and equipment categories are excluded from coffee comparisons.

Roaster cities normalize case, punctuation and unambiguous local spelling variants. Countries accept country codes rather than ZIPs; Copper Horse stays Ithaca, New York, US, with 14850 stored as its postal code. Source-backed location overrides persist on refresh. No missing city is invented. The cleanup report records location changes, excluded foreign stores and before/after facet values. Source snapshots, coffee prices, weights and original fetch times stay intact.

## Square Online and Allelo

Allelo moved from Squarespace's `/coffee-shop` collection to Square Online. Its registry now points to `https://www.allelocoffee.com` with `type: square_online`. The adapter reads the public storefront bootstrap, anonymous shipping catalog, product details and each SKU's actual price, labeled net bag size and stock flags. It validates pagination totals and rejects missing SKU prices, ambiguous shipping locations and partial catalogs. The live verification returned five coffees and ten size offers. It does not substitute product price ranges or shipping weights for variant prices and net coffee weights. Undisclosed farm/process/origin details remain unknown.

Use `./coffee test URL --check-only --review` to inspect first, then `./coffee test URL` to update the registry, snapshot and local site. `./test URL` and `./test.sh URL` are compatibility shortcuts. Square Online support currently requires one explicitly declared shipping location; unsupported configurations fail with diagnostics.

## Retail net weights

Prices per 250g use `bag price / verified net grams * 250`. Size labels on the selected variant take precedence; descriptions must disclose a net/bag/package-size label or a complete short package declaration. Equivalent dual units such as `10 oz (280 g)` use the explicitly stated metric amount. Conflicting units and lists of sizes remain unknown. Farm/import narratives (`we bought two 60kg bags`), recipes and offers of other sizes do not establish the selected retail SKU's weight. Shopify grams remain unverified shipping weight unless a separate net-size declaration supports the bag quantity.

Saved description-derived package weights are revalidated when building the table and weekly feed, so old parsing errors cannot survive an offline rebuild or a failed-store fallback. Historical derived sizes are corrected only for the exact roaster, URL, fetch time, bag label, price and currency; unsupported old narrative matches have their normalized price withheld. Source prices, fetch dates and original snapshots remain intact. The December 29 regression fixture covers Kafiex Rwanda: $22 / 280g × 250 = $19.642857.


## Retail scope and purchase forms

Green/unroasted coffee and quote-only importer catalogues are excluded. Royal Coffee and Copan Trade are disabled in the registry with product URLs recording the reason; directory leads also retain the exclusion so discovery does not add them back. A test of an explicitly excluded store reports the exclusion. Products tagged quoteOnly/offline-only or explicitly green coffee are rejected across storefronts. A bare color tag such as green is not sufficient evidence.

`public_variant_selector` is available for stores whose public JSON also exposes private purchase variants. Old Bisbee uses its public cart form's option IDs. Those pages are mandatory even with `--no-details`: absent forms or failed requests fail the refresh, and unverified cached variants cannot enter the table. Only current public product/variant labels can remain in comparison history for these stores. Public prices are retained unchanged. A labeled real pound is 453.592g; $21.99 normalizes to $12.12 per 250g. Subscription gifts and clubs are excluded.

Fractional weight labels (`1/2LB`, `1 1/2 lb`, `1½ lb`) are parsed before ordinary decimal quantities. Variant labels are revalidated on export, so retained Pangea half-pound observations become 226.796g rather than 907.185g. US state fields strip ZIPs before expanding abbreviations. Pangea's published Grand Junction, CO 81501 address overrides its stale Golden-area map; coordinates are resolved for the verified city.

## Farm evidence

Farm normalization rejects price widgets, narrative fragments, producer labels without a farm, and collectives or washing stations. Explicit Finca/Fazenda/Hacienda names can be recovered from origin, locality, producer or product title, with the source field recorded in `location_source`. Existing explicit corrections that clear Farm remain authoritative. Recognized farm/city/state/country addresses are separated; unlabeled place names remain locality rather than a guessed city. Missing farm values are not filled with producer names or geographic guesses.

`./coffee audit` also reports farm missingness across all bag offers and unique `(roaster, product URL)` coffees in `reports/metadata-audit/audit.json`. These figures use the unfiltered catalogue; missing does not prove the roaster withheld information, because unchecked pages and unrecognized layouts also cause gaps. The audit rejects farm values containing prices, processing instructions, producer collectives or metadata fragments before an export replaces site data.

## Live unknown-farm sample review

A fixed-seed random sample of 24 unknown-farm product URLs was checked against live pages, with four separate diagnostic cases. Of the random sample, 19 pages did not name a growing farm (including three producer-group lots), two had extraction misses, one explicitly labeled a cooperative as Farm but was excluded by current farm-only normalization, one was a cleaning product, and one was a soft 404. Linked PDFs and image-only disclosures were not checked. The small sample does not establish population proportions. Local page-level evidence and findings are in `reports/farm-live-sample/review.md` and `review.json`.

The parser now recognizes `td` metadata labels and bounded adjacent farm labels in flattened descriptions, recovering Free Space's El Vergel. A prose estate name is accepted only when the product title independently identifies it, recovering Wonderstate's Kamavindi Estate without confusing a seed-donor farm with the producing estate. Explicit Farm-clearing overrides remain authoritative. The website keeps Farm optional under Show additional data while coverage is sparse; country, varietal and process remain the initial missing-data requirements.


## Loffee Labs discovery and coverage work

`./coffee import-loffee` collects the public US roaster directory from [Loffee Labs](https://loffeelabs.com/bean-base/search?f1=AND%3Aroaster-country%3AUSA), checks websites absent from the registry, and integrates verified retail catalogs. `./coffee collect-loffee` only saves leads; `./coffee check-directory reports/loffeelabs/directory.json --output reports/loffeelabs/checks --integrate` resumes existing checks. Use `--retry-failed` to retry failed checks. Coffee prices and stock are fetched from roasters themselves; Loffee Labs supplies discovery names, links and US classification only. Storefront-reported foreign countries override directory classification. Attribution remains in site notes and coverage links.

The collector discovers the public page's current read-only roaster request, follows every declared US page at a paced rate, checks totals and duplicate IDs, and refuses incomplete directory responses. No API key, member account, private data or bean dataset is required. Only minimal lead metadata is retained. Results and failed-check reasons are saved under `reports/loffeelabs/`. Similar names alone are not enough to merge stores: alternate Shopify storefront URLs are joined only when at least two globally unique product IDs match an existing catalog.

Coverage counts **available beans** as distinct product URLs, separately from size/grind offers. **Pages checked** counts available product pages actually checked. **Missing listings** is the number of eligible, available coffee URLs observed in a fetched catalog but absent from comparison rows; it excludes known archive/case-pack/non-coffee entries. It is a lower bound and cannot measure products the parser never discovered. A missing count for an unsupported/unfetched store remains unknown, not zero. **Date fetched** is the retained successful catalog timestamp. Fresh directory checks do not change it.

The website's Work remaining order prioritizes failed fetches, missing catalogs/adapters, known missing listings and unchecked product pages. Every displayed coverage column can also be sorted in either direction. Detailed errors remain visible under each roaster or in its tooltip. Selecting a missing-data requirement reveals and selects that column; hiding an additional column removes its corresponding requirement.
