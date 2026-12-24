# Architecture: from raw data to pages, and why

## The shape of it

```
Sharadar (paid) ─┐
Yahoo Finance ───┤  ingest: fetch.py ─► data/raw/<source>/<UTC time>/  ─► S3 (shared with the trading project)
Ken French ──────┤                         written once, never edited
SEC (N-PORT, FWP)┘
                          build: extract.py ─► build_*.py ─► data/derived/  (JSON, rebuildable any time)
                          deploy: deploy_cloudflare.sh ─► Cloudflare Worker "stock-app": web/ + data as static files,
                                                          plus worker.js (Data page password, /api/v1)
Browser: plain JS pages read the JSON; portfolio risk, watchlist and notes are worked out and kept in the browser.
```

No database, no server of its own, no framework, no build step for the pages. Python builds the data; the pages are hand-written
HTML and JavaScript (`web/`). That keeps it cheap (free hosting), fast (static files at the edge) and private (nothing personal
is sent anywhere).

## Sources

| Source | What | How often | Notes |
|---|---|---|---|
| Sharadar (Nasdaq Data Link) | TICKERS, SF1 (fundamentals), SEP (daily prices, OHLC and volume), DAILY (valuations), EVENTS (8-K items) | Full snapshot monthly; SEP and DAILY daily | Paid, about $69 a month, key `NASDAQ_DATA_LINK_API_KEY`. Accounts as first reported (ARQ/ART/ARY), never restated |
| Yahoo Finance (`yfinance`) | Funds and coins for the risk page; option chains for the liquid names (Options screen) | Weekly; options after the US close | Unofficial; can break |
| OKX and Hyperliquid public APIs | Stock perpetuals: open interest, funding, recent OKX forced liquidations (Options screen) | After the US close | Free, no key |
| Kalshi and Polymarket public APIs | Open next-results markets: earnings, revenue, guidance, results date, and other quarterly figures | Every refresh | Free, no key; markets open near the results date and finalise around the release |
| Kenneth French's library | Factor returns (Fama-French five, momentum) | Weekly check; updated monthly upstream | Free |
| SEC EDGAR | Form N-PORT (every bond US funds hold), Form FWP (term sheets), 8-K text | Weekly | Free; needs a contact address (`SEC_CONTACT`) that goes only to sec.gov |
| House Clerk and Senate eFD | Periodic transaction reports: members' share purchases and sales, amounts as disclosed ranges, public filing links | Every run, when the public dataset changes | Free, no key; read from the audited `austin-starks/congressional-stock-trades` dataset |
| FINRA | Short interest, short sale volume, and daily off-exchange (TRF/ADF/ORF) volume, which gives the dark-pool and off-exchange share of trading | Short interest twice a month; daily files every run | Free, no key; FINRA reports dark pools and wholesalers' internalised trades together |

**Sharadar is fetched the trading project's way:** each table whole as one zip; if refused, pages of 30 tickers from 2003. Each
snapshot keeps `requests.json` and `fetch-log.jsonl`. **Daily deltas** fetch TICKERS whole plus a week of SEP and DAILY on top
of the newest data; the builders chain the newest full snapshot with every delta after it. A split or dividend rescales older
rows only when the ratio between the two copies is the same on every shared day; a ratio that varies means Sharadar corrected
single days, and only those days are replaced. A gap in the chain stops it with a warning.

## Build

- `scripts/extract.py`: newest snapshot of each table → trimmed parquet (`data/derived/stock-lookup/*.parquet`), including
  `bars.parquet` (OHLC, volume, unadjusted close from 1998) and `bonds.parquet`.
- `scripts/build_stock_pages.py`: one JSON per company (`<TICKER>.json`, about 50 KB: profile, figures, lenses, ranks, returns,
  5 years of closes, events, warnings, peers), one price-chart file per company (`ohlc/<TICKER>.json`: day gaps and OHLCV arrays,
  prices to the cent, 4 decimals under $1), `ranks.json` (every company's measures), `index.json` (the company list, metric
  definitions, notable filings, data dates), group files.
- `build_performance.py` (factor, sector and industry returns), `build_debt.py` (bonds, financing filings, share classes),
  `build_ipos.py` (recent listings: listing date, first-day move, return since first close and latest year, in `stock-data/ipos.json`),
  `build_options.py` (option quotes and crypto perpetuals bundled by first letter in `stock-data/options/`, plus the home's
  options activity feed in `index.json`),
  `build_predictions.py` (Kalshi and Polymarket next-results expectations added as `pred` to each company's file), `build_congress.py`
  (House and Senate share disclosures added as `cong` to each company's file, plus the home's latest and most-bought feeds), `build_dark.py`
  (FINRA off-exchange volume against daily share volume added as `dark` to each company's file, plus the home's market share and most
  off-exchange feed), `build_risk_data.py`
  (daily returns per stock, fund and coin, in 1,024 bundles, and the factor series).
- `scripts/build_status.py`: the Data page's status.
- The whole build takes about 11 minutes on the runner and must stay under its 7.7 GB of memory (chunk big tables, as
  `write_bars` does in 500-ticker slices).

## Hosting and deploy

- **Cloudflare Worker `stock-app`,** free plan: at most **20,000 files** (about 12,100 used) and 25 MiB a file. Hence: two files
  per company at most, and anything per asset is bundled (the risk page's 6,300 price files go out as 1,024 bundles). The
  deploy warns past 18,000.
- `make cloudflare` deploys the pages **from git HEAD** (commit first) with `data/derived/` as one version. Cloudflare uploads
  only changed files; each version is labelled with its commit and can be rolled back.
- **Staging, then live by hand** (owner, 2026-12-23). `deploy_cloudflare.sh --staging [commit]` puts any commit on the Worker
  `stock-app-staging`, built the same as the live one (its own `DATA_PASSWORD`). A push to the branch `staging` runs it with the
  live data (`.github/workflows/staging.yml`, which takes any hash when run by hand; it tests the staged commit with its own tests).
  Staging skips `live_data.py record` and the live-commit file, so it never touches what the live deploys use.
- **Live deploys are by hand only**: Actions > Deploy pages (`.github/workflows/deploy.yml`, main's pages with the data the site
  serves now: `scripts/live_data.py` downloads it from the site and checks each file against the list the last deploy stored on S3,
  so it never brings back older data; it waits while a refresh deploys) or `make cloudflare`. A push to main deploys nothing. Each
  live deploy stores its commit in `stock-app/status/live-commit.txt`; the refresh redeploys that commit's pages with its new data.
- `cloudflare/worker.js` runs first on every request: Basic-auth password on `/data` and `status.json` (Worker secret
  `DATA_PASSWORD`, remembered by a signed 30-day cookie), and the API (`cloudflare/api.js`), which reads the same JSON through
  the assets binding and reuses the browser's risk maths (`risk-math.js`, `risk-run.js`, `brokers.js`).
- Pages answer without `.html` (`/rankings`); the `.html` names redirect.
- **The old address** on the trading server only redirects here (302, so browsers don't cache it forever).

## The refresh job (`.github/workflows/refresh.yml`)

Mondays: Yahoo, French, and the SEC's bonds when the repository has a `SEC_CONTACT` secret. Tuesday to Saturday 10:00 UTC: Sharadar daily prices. The 2nd of the month: a full
Sharadar snapshot. Also by hand. Each run: pull from S3 (only what the build reads, chosen by `scripts/pick_raw.py` with the
builders' own rule), ingest, test, build, switch to the pages of the commit now live, deploy, record the result in the run log. A failed
run leaves the site as it was. About 17 minutes. Listed option quotes and crypto stock perpetuals are fetched separately after the US close
(`.github/workflows/options.yml`, Mon-Fri 22:30 UTC) into `raw/yahoo-options/` and `raw/crypto-perps/`, and the next refresh builds them.
Each refresh also fetches Kalshi and Polymarket's next-results markets into `raw/prediction-markets/` (`make ingest-predictions`).

Secrets live in GitHub Actions (AWS key of the IAM user `stock-app-refresh`, limited by `.github/aws-policy.json` to list, read
and add on the raw folders, never delete; Cloudflare token and account; the Sharadar key).

## In the browser

- `ui.js` (building blocks, formats, charts, the site frame and the Watchlist tab's count), `find.js` (search and screen codes),
  `research.js` (the home's tools), `company.html` (the sheet), `watchlist.js`, `pricechart.js` (Lightweight Charts),
  `performance.js`, `debt.js`, `vol.js` (the Volatility screen), `options.js` (the Options screen), `margin.js` (the Price screen's liquidation levels),
  `ipos.html` (the Recent IPOs page), `risk-math.js` / `risk-run.js` / `brokers.js` / `xlsx.js` (the risk page).
- Everything personal is in `localStorage`: `research-watch`, `research-notes`, `research-screens`, `watch-since`,
  `watch-seen`, `watch-count`, `stocks-recent`, and the risk page's saved portfolios.
- Text always goes into the page as text, never as markup (`h()` in `ui.js`).

## Tests (`make test`, about 3 seconds)

Sharadar fetch and merge (chains, rescaling, corrections, gaps), the risk maths in node against numpy and scipy, broker imports
against sample files, bonds and N-PORT parsing, filings categories, debt, performance, risk bundles, volatility, options (pricing,
Greeks, witching dates, chain analytics, fetch/bundle parsing), prediction market parsing and company matching, and margin maths.
Node is needed.

## Decisions and why

| Decision | Why |
|---|---|
| Static files, no server | Free, fast, nothing to patch; personal data never leaves the browser |
| Cloudflare, not the trading server | Owner's choice (12-23); keeps the trading server for trading |
| Raw data written once, shared S3 with the trading project | Reproducible builds; both projects read the same history; neither can damage the other's |
| Sharadar fetched the trading project's way | Owner's choice; proven fallback for when bulk download is refused |
| Steady-ratio rescaling of daily deltas | A median-ratio rule wrongly shifted about 150 tickers that Sharadar had corrected on single days |
| Bundled risk files | Cloudflare's 20,000-file limit |
| Rules, not an LLM, for filing categories | Owner's choice (12-23): repeatable and free |
| No API key yet | Owner's choice (12-23); the API shares only what the site already shows |
