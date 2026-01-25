import requests
import pandas as pd
import json
import time
from bs4 import BeautifulSoup
from datetime import datetime

# --- CONFIGURATION ---
# Add your roasters here. 
# 'type': 'shopify' is the easy path. 'type': 'custom' requires you to write code in the function below.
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
    # Example of a non-Shopify site you'd need to manually code:
    # {'name': 'Blue Bottle', 'url': 'https://bluebottlecoffee.com', 'type': 'custom_bluebottle'}, 
]

USER_AGENT = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'

def scrape_shopify(roaster):
    """
    Scrapes a standard Shopify site using the hidden /products.json endpoint.
    This avoids complex HTML parsing for many sites.
    """
    products_url = f"{roaster['url']}/products.json?limit=250"
    print(f"Scraping {roaster['name']} via API...")
    
    try:
        r = requests.get(products_url, headers={'User-Agent': USER_AGENT}, timeout=10)
        if r.status_code != 200:
            print(f"Failed to fetch {roaster['name']}")
            return []
            
        data = r.json()
        extracted_beans = []

        for product in data.get('products', []):
            # FILTER: We only want coffee beans, not merch/subscriptions
            # This keyword check is basic; you might need to tune it per roaster.
            title = product.get('title', '').lower()
            product_type = product.get('product_type', '').lower()
            tags = [t.lower() for t in product.get('tags', [])]
            
            # Skip if it looks like merch, subscription, or instant coffee
            if 'subscription' in title or 'merch' in product_type or 'instant' in title:
                continue
                
            # Attempt to extract fields
            # Note: "Notes", "Process", and "Variety" are often buried in the HTML body_html
            # or tags. This requires text parsing.
            
            body_html = product.get('body_html', '') or ''
            soup = BeautifulSoup(body_html, 'html.parser')
            text_description = soup.get_text(separator=' ', strip=True)

            # Get Variant Price (taking the first variant usually)
            variants = product.get('variants', [])
            if not variants:
                continue
                
            price_str = variants[0].get('price', '0')
            weight_grams = variants[0].get('grams', 0)
            
            price = float(price_str)
            price_per_gram = round(price / weight_grams, 4) if weight_grams > 0 else 0

            bean = {
                'Roaster': roaster['name'],
                'Bean Name': product.get('title'),
                'Price ($)': price,
                'Weight (g)': weight_grams,
                'Price/Gram': price_per_gram,
                'URL': f"{roaster['url']}/products/{product.get('handle')}",
                'Description_Snippet': text_description[:200] # Save snippet to manually check notes later
            }
            extracted_beans.append(bean)
            
        return extracted_beans

    except Exception as e:
        print(f"Error scraping {roaster['name']}: {e}")
        return []

def run_scraper():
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
    
    # Simple data cleaning (optional)
    if not df.empty:
        df = df.sort_values(by=['Roaster', 'Price/Gram'])
        timestamp = datetime.now().strftime("%Y%m%d")
        filename = f'data/raw_data_{timestamp}.csv'
        df.to_csv(filename, index=False)
        print(f"Success! Scraped {len(df)} beans. Saved to {filename}")
    else:
        print("No data found.")

if __name__ == "__main__":
    run_scraper()
