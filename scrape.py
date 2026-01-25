import requests
import pandas as pd
import json
import time
from bs4 import BeautifulSoup
from datetime import datetime
from urllib.parse import urlparse
import os

# --- CONFIGURATION ---
ROASTER_LIST = [
    {'name': 'Onyx', 'url': 'https://onyxcoffeelab.com/collections/coffee', 'type': 'shopify'},
    {'name': 'Sey', 'url': 'https://www.seycoffee.com/collections/coffee', 'type': 'shopify'},
    {'name': 'Verve', 'url': 'https://www.vervecoffee.com/collections/all-coffee', 'type': 'shopify'},
    {'name': 'Prodigal', 'url': 'https://getprodigal.com/collections/roasted-coffee', 'type': 'shopify'},
    {'name': 'Hydrangea', 'url': 'https://hydrangea.coffee/', 'type': 'shopify'},
    {'name': 'B&W', 'url': 'https://www.blackwhiteroasters.com/collections/all-coffee', 'type': 'shopify'},
    {'name': 'Counter Culture', 'url': 'https://counterculturecoffee.com/collections/coffee', 'type': 'shopify'},
    {'name': 'September', 'url': 'https://september.coffee/en-us/collections/coffee', 'type': 'shopify'},
    {'name': 'Brandywine', 'url': 'https://www.brandywinecoffeeroasters.com/collections/all-coffee-1', 'type': 'shopify'},
    {'name': 'Colorfull', 'url': 'https://colorfullcoffee.com/collections/all', 'type': 'shopify'},
    {'name': 'Traffic', 'url': 'https://www.trafficcoffee.com/collections/coffee', 'type': 'shopify'}
]

USER_AGENT = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'

def get_base_url(url):
    """Extract base URL (scheme + netloc) from a full URL."""
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}"

def scrape_shopify(roaster):
    """
    Scrapes a standard Shopify site using the /products.json endpoint.
    Handles pagination to get all products.
    """
    base_url = get_base_url(roaster['url'])
    extracted_beans = []
    page = 1
    
    print(f"\n{'='*60}")
    print(f"Scraping {roaster['name']}...")
    print(f"{'='*60}")
    
    while True:
        products_url = f"{base_url}/products.json?limit=250&page={page}"
        print(f"  Fetching page {page}: {products_url}")
        
        try:
            r = requests.get(products_url, headers={'User-Agent': USER_AGENT}, timeout=15)
            
            if r.status_code != 200:
                print(f"  ⚠️  Status {r.status_code} for {roaster['name']} (page {page})")
                break
                
            data = r.json()
            products = data.get('products', [])
            
            if not products:
                print(f"  ✓ No more products on page {page}")
                break
            
            print(f"  → Found {len(products)} products on page {page}")

            for product in products:
                # FILTER: We only want coffee beans, not merch/subscriptions
                title = product.get('title', '').lower()
                product_type = product.get('product_type', '').lower()
                
                # Skip unwanted items
                skip_keywords = ['subscription', 'instant', 'gift card', 'merch', 'apparel', 
                                'mug', 'cup', 'brewer', 'grinder', 'equipment', 'accessory']
                
                if any(keyword in title for keyword in skip_keywords):
                    continue
                if any(keyword in product_type for keyword in ['subscription', 'merchandise', 
                                                                'gift', 'apparel', 'equipment']):
                    continue
                    
                # Get variants
                variants = product.get('variants', [])
                if not variants:
                    continue
                
                # Try to find an available variant, otherwise use first
                available_variants = [v for v in variants if v.get('available', False)]
                variant = available_variants[0] if available_variants else variants[0]
                
                # Extract price and weight
                try:
                    price_str = variant.get('price', '0')
                    price = float(price_str)
                except (ValueError, TypeError):
                    print(f"    ⚠️  Invalid price for {product.get('title')}: {price_str}")
                    continue
                
                weight_grams = variant.get('grams', 0)
                if weight_grams == 0:
                    # Try to extract from title (e.g., "Coffee Name - 12oz")
                    import re
                    title_text = product.get('title', '')
                    
                    # Look for weight patterns
                    oz_match = re.search(r'(\d+\.?\d*)\s*oz', title_text, re.IGNORECASE)
                    g_match = re.search(r'(\d+)\s*g', title_text, re.IGNORECASE)
                    
                    if oz_match:
                        weight_grams = float(oz_match.group(1)) * 28.3495
                    elif g_match:
                        weight_grams = float(g_match.group(1))
                
                price_per_gram = round(price / weight_grams, 4) if weight_grams > 0 else 0

                # Extract description
                body_html = product.get('body_html', '') or ''
                soup = BeautifulSoup(body_html, 'html.parser')
                text_description = soup.get_text(separator=' ', strip=True)

                bean = {
                    'Roaster': roaster['name'],
                    'Bean Name': product.get('title'),
                    'Price ($)': price,
                    'Weight (g)': round(weight_grams, 2),
                    'Price/Gram': price_per_gram,
                    'Available': variant.get('available', False),
                    'URL': f"{base_url}/products/{product.get('handle')}",
                    'Description_Snippet': text_description[:200]
                }
                extracted_beans.append(bean)
            
            # Move to next page
            page += 1
            time.sleep(1)  # Be polite between pages
            
        except requests.exceptions.Timeout:
            print(f"  ⚠️  Timeout for {roaster['name']} on page {page}")
            break
        except requests.exceptions.RequestException as e:
            print(f"  ❌ Network error for {roaster['name']}: {e}")
            break
        except json.JSONDecodeError as e:
            print(f"  ❌ JSON error for {roaster['name']}: {e}")
            break
        except Exception as e:
            print(f"  ❌ Unexpected error for {roaster['name']}: {e}")
            break
    
    print(f"  ✓ Extracted {len(extracted_beans)} coffee beans from {roaster['name']}")
    return extracted_beans

def run_scraper():
    print("\n" + "="*60)
    print("COFFEE ROASTER SCRAPER")
    print("="*60)
    
    all_data = []
    
    for roaster in ROASTER_LIST:
        if roaster['type'] == 'shopify':
            data = scrape_shopify(roaster)
            all_data.extend(data)
        elif roaster['type'] == 'custom':
            # Insert custom function calls here
            pass
        
        # Be polite! Don't hammer servers.
        time.sleep(2) 

    # Save to CSV
    df = pd.DataFrame(all_data)
    
    if not df.empty:
        # Sort and save
        df = df.sort_values(by=['Roaster', 'Price/Gram'])
        
        # Create data directory if it doesn't exist
        os.makedirs('data', exist_ok=True)
        
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f'data/raw_data_{timestamp}.csv'
        df.to_csv(filename, index=False)
        
        print("\n" + "="*60)
        print("SCRAPING COMPLETE")
        print("="*60)
        print(f"Total beans scraped: {len(df)}")
        print(f"Saved to: {filename}")
        print("\nBreakdown by roaster:")
        print(df.groupby('Roaster').size().to_string())
        print("="*60)
    else:
        print("\n⚠️  No data found.")

if __name__ == "__main__":
    run_scraper()
