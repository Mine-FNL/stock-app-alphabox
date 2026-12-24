PY := .venv/bin/python

.PHONY: setup pull ingest ingest-daily ingest-free ingest-profile ingest-fundsmeta ingest-bonds ingest-8k ingest-form4 ingest-13f ingest-short ingest-congress ingest-estimates ingest-news ingest-economy ingest-transcripts ingest-chokepoints ingest-options ingest-tape ingest-perps ingest-heatmap ingest-predictions ingest-world fetch fetch-free data serve test cloudflare staging redirect

setup:            ## make the Python environment, and turn on the hook that refuses pushes to main (.githooks/pre-push)
	git config core.hooksPath .githooks
	python3 -m venv .venv && $(PY) -m pip install -q --upgrade pip && $(PY) -m pip install -q -r requirements.txt

pull:             ## bring the raw data down from S3 (what the trading project and earlier ingests stored)
	scripts/sync_s3.sh pull

ingest: fetch     ## fetch everything, then store it on S3
	scripts/sync_s3.sh push

ingest-daily:     ## Sharadar's newest prices and valuations (needs NASDAQ_DATA_LINK_API_KEY), then store them on S3
	$(PY) scripts/fetch.py sharadar --daily
	scripts/sync_s3.sh push

ingest-free: fetch-free  ## fetch the free sources, then store them on S3
	scripts/sync_s3.sh push

ingest-profile:   ## company profiles for every listed stock from Yahoo (about 45 minutes), then store them on S3
	$(PY) scripts/fetch.py profile
	scripts/sync_s3.sh push

ingest-fundsmeta: ## fund facts (fees, size, yield, holdings) from Yahoo, then store them on S3
	$(PY) scripts/fetch.py fundsmeta
	scripts/sync_s3.sh push

ingest-bonds:     ## new bond term sheets and fund holdings from the SEC (needs SEC_CONTACT, an email address), then store them on S3
	$(PY) scripts/fetch.py bonds
	scripts/sync_s3.sh push

ingest-8k:        ## new 8-K filings from the SEC, with the words of the "other events" ones (needs SEC_CONTACT), then store them on S3
	$(PY) scripts/fetch.py 8k --days $(or $(DAYS),30) --minutes $(or $(MINUTES),8)
	scripts/sync_s3.sh push

ingest-form4:     ## insider trading (Form 4) from the SEC, not stored yet (needs SEC_CONTACT), then store it on S3
	$(PY) scripts/fetch.py form4 --minutes $(or $(MINUTES),8)
	scripts/sync_s3.sh push

ingest-13f:       ## institutional holdings (Form 13F) data sets from the SEC, not stored yet (needs SEC_CONTACT), then store them on S3
	$(PY) scripts/fetch.py 13f
	scripts/sync_s3.sh push

ingest-short:     ## short interest and short volume from FINRA, not stored yet, then store them on S3
	$(PY) scripts/fetch.py short
	scripts/sync_s3.sh push

ingest-congress:  ## House and Senate share disclosures, free, then store them on S3
	$(PY) scripts/fetch.py congress
	scripts/sync_s3.sh push

ingest-estimates: ## analyst estimates, ratings, price targets and next event dates from Yahoo, then store them on S3
	$(PY) scripts/fetch.py estimates
	scripts/sync_s3.sh push

ingest-news:      ## recent company headlines from Yahoo for the Research News screen, then store them on S3
	$(PY) scripts/fetch.py news
	scripts/sync_s3.sh push

ingest-economy:   ## US economy series from the St. Louis Fed's free CSV downloads (yields, rates, inflation, jobs, growth), then store them on S3
	$(PY) scripts/fetch.py economy
	scripts/sync_s3.sh push

ingest-transcripts: ## recent earnings-call transcript links from public Motley Fool quote pages for the Research Transcripts screen, then store them on S3
	$(PY) scripts/fetch.py transcripts --workers 5
	scripts/sync_s3.sh push

ingest-chokepoints: ## daily ship traffic and cargo volume through major chokepoints (IMF PortWatch, free), then store on S3
	$(PY) scripts/fetch.py chokepoints
	scripts/sync_s3.sh push

ingest-options:   ## listed option chains from Yahoo for the Options screen (a few minutes, free), then store them on S3
	$(PY) scripts/fetch.py options
	scripts/sync_s3.sh push

ingest-tape:      ## real option prints from the Unusual Whales public archive, the last few sessions (free, no key), then store on S3
	$(PY) scripts/fetch.py tape
	scripts/sync_s3.sh push

ingest-perps:     ## stock perpetuals and recent liquidations from OKX and Hyperliquid (a minute, free), then store them on S3
	$(PY) scripts/fetch.py perps
	scripts/sync_s3.sh push

ingest-heatmap:   ## stock perpetuals on 8 crypto venues and Yahoo float shares for the heatmap and gamma screens, then store them on S3 (free)
	$(PY) scripts/fetch.py heatmap
	scripts/sync_s3.sh push

ingest-predictions: ## Kalshi and Polymarket expectations for the next quarterly results (free), then store them on S3
	$(PY) scripts/fetch.py predictions
	scripts/sync_s3.sh push

ingest-world:     ## world markets, the dollar, Treasury yields and commodities from Yahoo (free), then store them on S3
	$(PY) scripts/fetch.py world
	scripts/sync_s3.sh push

fetch: fetch-free ## everything: Sharadar (needs NASDAQ_DATA_LINK_API_KEY) plus the free sources
	$(PY) scripts/fetch.py sharadar

fetch-free:       ## Yahoo funds and cross-listed companies, crypto stock listings, and French factors
	$(PY) scripts/fetch.py funds
	$(PY) scripts/fetch.py crosslist
	$(PY) scripts/fetch.py crypto
	$(PY) scripts/fetch.py factors

data:             ## work out every page's data from what was fetched
	$(PY) scripts/extract.py
	$(PY) scripts/build_stock_pages.py
	$(PY) scripts/build_market.py
	$(PY) scripts/build_estimates.py
	$(PY) scripts/build_news.py
	$(PY) scripts/build_transcripts.py
	$(PY) scripts/build_profile.py
	$(PY) scripts/build_liquidity.py
	$(PY) scripts/build_insiders.py
	$(PY) scripts/build_short.py
	$(PY) scripts/build_heatmap.py
	$(PY) scripts/build_gamma.py
	$(PY) scripts/build_dark.py
	$(PY) scripts/build_congress.py
	$(PY) scripts/build_options.py
	$(PY) scripts/build_tape.py --write
	$(PY) scripts/build_predictions.py
	$(PY) scripts/build_holders.py
	$(PY) scripts/build_13f.py
	$(PY) scripts/build_performance.py
	$(PY) scripts/build_arbitrage.py
	$(PY) scripts/build_debt.py
	$(PY) scripts/build_bond_expiries.py
	$(PY) scripts/build_ipos.py
	$(PY) scripts/build_world.py
	$(PY) scripts/build_risk_data.py
	$(PY) scripts/build_funds.py
	$(PY) scripts/build_economy.py
	$(PY) scripts/build_chokepoints.py
	$(PY) scripts/build_markets.py
	$(PY) scripts/build_status.py

serve:            ## run it locally on http://localhost:8800/
	scripts/serve.sh

signalforge:      ## build the Terminal page (source in signalforge/) into web/
	cd signalforge && npm ci --no-audit --no-fund && npm test && npm run build

test-signalforge: ## run the Terminal's tests (source in signalforge/)
	cd signalforge && npm ci --no-audit --no-fund && npm test

test:
	$(PY) -m pytest -q tests


cloudflare:       ## pages and both data sets to Cloudflare, the website
	scripts/deploy_cloudflare.sh
	scripts/runs.sh add ok "deployed by hand"

staging:          ## the same to the staging Worker (<project>-staging), to try a version first; any commit: make staging REF=<commit>
	scripts/deploy_cloudflare.sh --staging $(or $(REF),HEAD)

redirect:         ## make the old server address (<server>/stocks/; needs REDIRECT_SERVER=user@host) send visitors to the Cloudflare site
	scripts/redirect.sh
