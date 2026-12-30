# Catalogue normalization and retail scope

Aliases correct spelling, capitalization, punctuation and accents. They do not claim that different breeding lines are interchangeable. Source variety/process declarations remain in CSV evidence fields. The implementation is `coffee_economics/normalization.py`; regression cases are in `tests/test_requested_cleanup.py`.

## Cultivars

| Source spelling | Canonical display |
|---|---|
| Red Catuaí, Red Catuai Process | Red Catuai |
| Yellow Catuaí, Yellow Catuaia | Yellow Catuai |
| San Bernando | San Bernardo |
| Sarchimo, Sarchiimor | Sarchimor |
| Sudán Rumé and combining-accent equivalents | Sudan Rume |
| Wolicho, Welicho, Walisho | Wolisho |
| Yellow Icat | Yellow Icatu |
| Ccaturra | Caturra |
| Cauwery | Cauvery |
| Catimore, Catimos, Catomos | Catimor |
| Castilo | Castillo |
| Variadad Columbia, Variedad Columbia, Variety Columbia | Colombia |
| Cenicafe (1) | Cenicafé 1 |
| USDA-762, USDA762 | USDA 762 |
| Anacafe14 | Anacafé 14 |

Accents are folded before tokenization and alias lookup, including decomposed combining marks. Canonical display accents are restored where defined. Mixed cultivars retain each component. “Selective local varieties,” “seasonal varieties,” and “bold” do not identify cultivars and become unknown.

Keep these distinctions:

- **Selection 9 / SLN-9** is an Indian selection; **SL9** is the Scott Labs designation used for a different coffee. They are not merged. See the [Indian producer's cultivar list](https://kelachandracoffee.com/varieties/) and [SL9 reference](https://ppmgauge.com/library/varieties/sl9).
- **Catimor 129** is a named selection, retained separately from an unspecified Catimor family declaration. See [World Coffee Research](https://varieties.worldcoffeeresearch.org/es/variedades/catimor-129).
- **USDA 762** is a coffee cultivar, not an organic-certification fragment. See [Royal Coffee's Indonesian cultivar reference](https://cdn.royalcoffee.com/wp-content/uploads/2025/10/02083855/Indonesian-Cultivars-v2.1-blog-ready.pdf).
- A bare **Anacafé** or **Cenicafé** declaration does not establish a missing numeric identifier. Numbered **Anacafé 14** and **Cenicafé 1** remain specific. See [World Coffee Research](https://varieties.worldcoffeeresearch.org/varieties/anacafe-14) and [Cenicafé's release paper](https://publicaciones.cenicafe.org/index.php/avances_tecnicos/article/view/191).
- Wolicho/Welicho transliterations consolidate under **Wolisho**. See [Trabocca](https://www.trabocca.com/variety/welicho/) and [Cafe Imports](https://www.cafeimports.com/north-america/coffee-variety-glossary).

## Countries

`config/countries.json` contains all 249 ISO 3166-1 country/territory entries, based on IANA's public-domain `iso3166.tab`, with explicit English display names and aliases. It does not equate ISO territory counts with a count of sovereign countries. The country filter lists only origins present in matching offers; its option count is not the parser's vocabulary size.

Names match whole words, with the longest names consumed first so Papua New Guinea does not also become Guinea and the Democratic Republic of the Congo does not also become the Republic of the Congo. Two-letter codes are accepted only as whole fields/segments. Explicit origin takes precedence over ambiguous region names. The older coffee-producing-country list is used only for conservative title fallback, not to restrict explicitly disclosed origins.

## Prices and exclusions

Great Lakes' `Case (6/12oz bags)` and `Case (6, 12oz bags)` variants are case packs, excluded before whole-bean/grind selection and in retained exports/history. The slash inside that case label is not the net size of one bag.

Base Coat's `Experimental 3kg Profile - 100g (3.5oz)` describes a roasting profile and a 100g retail bag. Profile/batch weights are ignored while reading net retail sizes. An ordinary `3kg` bag remains 3kg. Historical observations keep their recorded price and fetch date while derived weights and normalized prices are corrected from their labels. A fresh fetch records the current source price separately.

Coffee & Tea Collective is disabled at the catalogue owner's request and excluded from discovery reimports. This is not a claim that its entire website is offline. Equipment/accessory category tags and call-to-order entries are excluded from the retail coffee comparison.

## Website filters

Process group is the primary table column/filter. Detailed normalized methods remain optional as Process detail, with the source declaration in tooltips. Roaster city appears only when its additional column is selected.

Price per 250g uses one track with two handles. Selecting Bag price under Show additional data reveals another independent track with two handles. Both ranges filter together. Numeric inputs allow exact amounts, saved links retain both ranges, and unchecking Bag price clears only that range. Reset applies no price, bag-size or fetch-age limits.


Further spelling cleanup maps Paraneima micro lot to **Parainema**, Ombligoon to **Ombligón**, and Mundo Nuovo/Nuova/Nomo/Noma/Nove to **Mundo Novo**. Mixed Bourbon and Mixed Typica identify their named cultivar components; the original declaration still supplies blend evidence separately. “Herlloom, 74112. 74148” yields three declared components (generic Heirloom and the two named codes), while “Heirloom – Eithiopian Landrace” is one combined descriptor normalized to Ethiopian Landrace. Heirloom/Landrace alone is not counted as a specific named cultivar.

Reviewed retail size evidence now includes a complete short declaration such as “250g Whole Bean Coffee” and a single exact size tag such as “12oz,” only when no variant declares another size and no conflicting package evidence exists. Shipping grams remain unverified. An explicit Retail Wholebean Coffee category can coexist with a wholesale tag; wholesale-only products remain excluded. These rules recovered priced offers from Apiary, Devoción and Elm during the Loffee Labs review.
