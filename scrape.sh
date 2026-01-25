rm -rf venv build
python -m venv venv
source venv/bin/activate
pip install requests pandas beautifulsoup4
python scrape.py
