"""Fetch public Shopify catalogs. No API keys or language model required."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import time
from urllib.parse import urlparse

from bs4 import BeautifulSoup
import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

ROOT = Path(__file__).resolve().parent
USER_AGENT = "CoffeeEconomics/2.0 (personal coffee availability comparison)"
COLUMNS = ["Roaster", "State", "Country", "Bean Name", "Product ID", "Variant ID", "Variant", "Price ($)",
           "Currency", "Weight (g)", "Weight source", "Price/Gram", "Available", "URL",
           "Description_Snippet", "Description", "Tags", "Fetched At"]
WEIGHT_RE = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s*(kilograms?|kg|grams?|gms?|grs?|g|ounces?|oz|pounds?|lbs?)\b", re.I)
EXCLUDE = re.compile(
    r"\b(subscription|instant|tea|matcha|cascara|chocolate|cocoa|soda|milk|"
    r"merch(?:andise)?|apparel|t-?shirts?|hoodie|hats?|caps?|mugs?|cups?|"
    r"brewers?|grinders?|kettles?|filters?|drippers?|accessor(?:y|ies)|equipment|"
    r"stickers?|posters?|totes?|spoons?|gift(?:\s*(?:cards?|sets?))?|bundles?|samplers?|samples?\s+sets?|"
    r"sets?|packs?|boxes|trios?|duos?|flights?|kits?|part(?:y|ies)|experiences?|classes?|workshops?|tickets?|green\s+coffee|"
    r"wholesale\w*|dropship|ws|tees?|crewnecks?|socks?|tumblers?|canisters?|carafes?|scales?|pins?|pens?|"
    r"notebooks?|books?|syrups?|toffee|donations?|magnets?|latte|beanie|"
    r"aeropress|moccamaster|technivorm|v60|french\s+press|espresso\s+machines?|coffee\s+makers?|"
    r"jute|steeped|sachets?|single\s+serve|concentrate|honor\s+cart|tin\s+sign|can\s+glass|third\s+wave\s+water|"
    r"cold\s+brew\s+(?:cans?|pouches|keg)|coffee\s+blossom\s+honey)\b", re.I)
EXCLUDE_TYPE = re.compile(r"\b(gear|brewing|drinkware|ceramics?|supplies|logoware|collateral|vinyl|wearables|cleaning|pastry|events?|referral|sundry|rtd|chilled)\b", re.I)
MULTIPACK = re.compile(r"\b\d+\s*(?:bags?\b|p[ak](?:ck)?\b|[x×]\s*\d)", re.I)


def load_roasters(path=ROOT / "roasters.json"):
    roasters = json.loads(Path(path).read_text())
    names = set()
    for roaster in roasters:
        if not roaster.get("enabled", True):
            continue
        if roaster.get("type", "shopify") != "shopify":
            raise ValueError(f"Unsupported scraper for {roaster.get('name')}")
        if not roaster.get("name") or roaster["name"] in names:
            raise ValueError("Roaster names must be nonempty and unique")
        if urlparse(roaster["url"]).scheme != "https":
            raise ValueError("Roaster URLs must use HTTPS")
        names.add(roaster["name"])
    return [r for r in roasters if r.get("enabled", True)]


def get_base_url(url):
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}"


def parse_weight(text):
    match = WEIGHT_RE.search(str(text))
    if not match:
        return 0.0
    amount, unit = float(match[1]), match[2].lower()
    multiplier = 1000 if unit.startswith("k") else 28.349523125 if unit.startswith(("oz", "ounce")) else 453.59237 if unit.startswith(("lb", "pound")) else 1
    return amount * multiplier


def variant_weight(product, variant):
    # Shopify grams can include packaging, or even be identical for every bag size.
    for value, source in [(variant.get("title", ""), "variant label"),
                          (product.get("title", ""), "product title")]:
        weight = parse_weight(value)
        if weight:
            return weight, source
    try:
        weight = float(variant.get("grams") or 0)
        return (weight, "Shopify grams") if weight > 0 else (0.0, "unknown")
    except (ValueError, TypeError):
        return 0.0, "unknown"


def is_coffee(product, trusted_collection=False):
    title = product.get("title", "")
    kind = product.get("product_type", "") or ""
    tags = product.get("tags") or []
    if isinstance(tags, str):
        tags = tags.split(",")
    excluded_tags = {"wholesale", "bundles", "bundle", "classes", "events", "ceramics", "merch", "subscriptions", "subscription"}
    normalized_tags = {str(tag).strip().lower() for tag in tags}
    if normalized_tags & excluded_tags or any(tag.startswith(("wholesale", "dropship")) for tag in normalized_tags):
        return False
    if EXCLUDE.search(title) or EXCLUDE.search(kind) or EXCLUDE_TYPE.search(kind) or MULTIPACK.search(title):
        return False
    if trusted_collection or re.search(r"\b(coffee|beans?|espresso)\b", kind, re.I):
        return True
    # Blank product types are common. Require coffee evidence, not just a weight.
    text = BeautifulSoup(product.get("body_html") or "", "html.parser").get_text(" ", strip=True)
    tags = " ".join(tags)
    return bool(re.search(r"\b(coffee|espresso|roasted|variet(?:y|ies)|cultivar|washed|gesha|bourbon)\b", f"{title} {tags} {text}", re.I))


def product_rows(product, roaster, currency, fetched_at):
    if not is_coffee(product, roaster.get("coffee_collection", False)):
        return []
    description = BeautifulSoup(product.get("body_html") or "", "html.parser").get_text(" ", strip=True)
    variants = product.get("variants") or []
    # Prefer whole bean over grind choices; retain all bag sizes and sold-out variants.
    whole = re.compile(r"\bwhole(?:[\s-]*beans?)?\b", re.I)
    if any(whole.search(v.get("title", "")) for v in variants):
        variants = [v for v in variants if whole.search(v.get("title", ""))]
    rows = []
    for variant in variants:
        if MULTIPACK.search(variant.get("title", "")):
            continue
        try:
            price = float(variant.get("price") or 0)
        except (ValueError, TypeError):
            continue
        if not 0 < price < float("inf"):
            continue
        weight, weight_source = variant_weight(product, variant)
        tags = product.get("tags") or []
        rows.append({
            "Roaster": roaster["name"], "State": roaster.get("state", ""),
            "Country": roaster.get("country", ""), "Bean Name": product.get("title", ""),
            "Product ID": str(product.get("id", product.get("handle", ""))),
            "Variant ID": str(variant.get("id", variant.get("title", ""))),
            "Variant": variant.get("title", ""), "Price ($)": price, "Currency": currency,
            "Weight (g)": round(weight, 3), "Weight source": weight_source,
            "Price/Gram": price / weight if weight else None,
            "Available": variant.get("available") is True,
            "URL": f"{get_base_url(roaster['url'])}/products/{product.get('handle', '')}",
            "Description_Snippet": description[:200], "Description": description,
            "Tags": ", ".join(tags) if isinstance(tags, list) else tags,
            "Fetched At": fetched_at,
        })
    return rows


def make_session():
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    retry = Retry(total=2, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504],
                  allowed_methods=["GET"], respect_retry_after_header=True)
    session.mount("https://", HTTPAdapter(max_retries=retry))
    return session


def fetch_roaster(roaster, session, delay=0.5):
    """Return a complete catalog or raise; never publish a half-fetched catalog."""
    base = get_base_url(roaster["url"])
    metadata = session.get(f"{base}/meta.json", timeout=30)
    metadata.raise_for_status()
    shop = metadata.json()
    currency = str(shop.get("currency", "")).upper()
    roaster = dict(roaster, state=shop.get("province", ""), country=shop.get("country", ""))
    if not re.fullmatch(r"[A-Z]{3}", currency):
        raise ValueError("Missing catalog currency")
    path = urlparse(roaster["url"]).path.rstrip("/")
    catalog = f"{base}{path}/products.json" if "/collections/" in path else f"{base}/products.json"
    seen, rows = set(), []
    fetched_at = datetime.now(timezone.utc).isoformat()
    for page in range(1, 101):
        response = session.get(catalog, params={"limit": 250, "page": page}, timeout=30)
        response.raise_for_status()
        products = response.json().get("products")
        if not isinstance(products, list):
            raise ValueError("Catalog did not contain a products list")
        if not products:
            if page == 1:
                raise ValueError("Empty catalog; check the configured collection URL")
            return rows
        ids = {str(p["id"]) for p in products}
        if ids & seen:
            raise ValueError("Catalog repeated products during pagination")
        seen.update(ids)
        for product in products:
            rows.extend(product_rows(product, roaster, currency, fetched_at))
        time.sleep(delay)
    raise ValueError("Catalog exceeded 100 pages")


def collect(roasters, delay=0.5):
    rows, statuses = [], []
    with make_session() as session:
        for roaster in roasters:
            print(f"Fetching {roaster['name']}…", flush=True)
            try:
                result = fetch_roaster(roaster, session, delay)
                if not result:
                    raise ValueError("No coffee variants found; check filters or collection")
                rows.extend(result)
                statuses.append({"roaster": roaster["name"], "status": "ok", "variants": len(result),
                                 "available": sum(r["Available"] for r in result), "currency": result[0]["Currency"]})
            except (requests.RequestException, ValueError, TypeError, KeyError) as error:
                statuses.append({"roaster": roaster["name"], "status": "failed", "error": str(error)})
                print(f"  Failed: {error}", flush=True)
            time.sleep(delay)
    return pd.DataFrame(rows, columns=COLUMNS), statuses


def save_snapshot(df, statuses, directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
    path = directory / f"raw_data_{stamp}.csv"
    df.to_csv(path, index=False)
    path.with_suffix(".status.json").write_text(json.dumps(statuses, indent=2) + "\n")
    return path


def run_scraper():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--roasters", type=Path, default=ROOT / "roasters.json")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    args = parser.parse_args()
    df, statuses = collect(load_roasters(args.roasters))
    if df.empty:
        print(json.dumps(statuses, indent=2))
        return 1
    print(f"Saved {len(df)} variants to {save_snapshot(df, statuses, args.data_dir)}")
    return 2 if any(s["status"] == "failed" for s in statuses) else 0


if __name__ == "__main__":
    raise SystemExit(run_scraper())
