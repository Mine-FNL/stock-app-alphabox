PY := .venv/bin/python

.PHONY: setup fetch fetch-free data serve test deploy deploy-data

setup:            ## make the Python environment
	python3 -m venv .venv && $(PY) -m pip install -q --upgrade pip && $(PY) -m pip install -q -r requirements.txt

fetch: fetch-free ## everything: Sharadar (needs SHARADAR_API_KEY) plus the free sources
	$(PY) scripts/fetch.py sharadar

fetch-free:       ## Yahoo funds and French factors only
	$(PY) scripts/fetch.py funds
	$(PY) scripts/fetch.py factors

data:             ## work out every page's data from what was fetched
	$(PY) scripts/extract.py
	$(PY) scripts/build_stock_pages.py
	$(PY) scripts/build_risk_data.py

serve:            ## run it locally on http://localhost:8800/
	scripts/serve.sh

test:
	$(PY) -m pytest -q tests

deploy:           ## the pages, from git HEAD
	scripts/deploy.sh pages

deploy-data:      ## both data sets
	scripts/deploy.sh stock-data
	scripts/deploy.sh risk-data
