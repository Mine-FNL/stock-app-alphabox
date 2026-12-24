# Architecture: from raw data to pages, and why

## The shape of it

```
Sharadar (paid) ──────────┐
Yahoo Finance ────────────┤  ingest: fetch.py ─► data/raw/<source>/<UTC time>/  ─► S3 (shared with the trading project)
Ken French ───────────────┤                         written once, never edited
St. Louis Fed ────────────┤
SEC (N-PORT, FWP, 13F, 8-K, Form 4) ┤
Motley Fool quote pages ──┘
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
| OKX and Hyperliquid public APIs | Stock perpetuals: open interest, funding, recent OKX forced liquidations (a supporting panel on the Options screen) | After the US close | Free, no key |
| Kalshi and Polymarket public APIs | Open next-results markets: earnings, revenue, guidance, results date, and other quarterly figures | Every refresh | Free, no key; markets open near the results date and finalise around the release |
| Kenneth French's library | Factor returns (Fama-French five, momentum) | Weekly check; updated monthly upstream | Free |
| SEC EDGAR | Form N-PORT (every bond US funds hold), Form FWP (term sheets), 8-K text | Weekly | Free; needs a contact address (`SEC_CONTACT`) that goes only to sec.gov |
| House Clerk and Senate eFD | Periodic transaction reports: members' share purchases and sales, amounts as disclosed ranges, public filing links | Every run, when the public dataset changes | Free, no key; read from the audited `austin-starks/congressional-stock-trades` dataset |
| FINRA | Short interest, short sale volume, and daily off-exchange (TRF/ADF/ORF) volume, which gives the dark-pool and off-exchange share of trading | Short interest twice a month; daily files every run | Free, no key; FINRA reports dark pools and wholesalers' internalised trades together |
| Yahoo Finance (`yfinance`) | Funds and coins for the risk page; cross-listed prices; fund facts for the 122 funds on the risk page | Weekly / each run | Unofficial; can break. Fund facts live in `raw/yahoo-funds/` |
| Yahoo Finance estimates (`yfinance`) | Analyst estimates, ratings, price targets, revisions, next results dates, next ex-dividend and dividend payment dates and recent rating changes for US-listed companies | Twice weekly (Mon/Thu 05:30 UTC) | Unofficial; one quoteSummary request per ticker; one compact gzipped snapshot in `raw/yahoo-estimates/` |
| Yahoo Finance news (`yfinance`) | Recent company headlines: title, publisher, UTC time, link (no article text, summaries or thumbnails) | Weekday mornings | Unofficial; one compact gzipped snapshot in `raw/yahoo-news/` |
| Yahoo Finance profiles (`yfinance`) | Company description, employees, address, executives and reported pay, governance risk scores | Sundays 06:00 UTC | Unofficial; one compact gzipped snapshot in `raw/yahoo-profile/` |
| Yahoo Finance chart (live proxy) | Latest quote and one day of 5-minute bars (pre, regular and post market), fetched only when asked | On demand from the Worker, cached 60 seconds in Cloudflare's cache | Unofficial; not stored in `data/raw/` or S3; may be delayed or rate-limited; only on Cloudflare (`cloudflare/intraday.js`) |
| Motley Fool quote pages | Recent earnings-call transcript links: date, title and link only (never the article page or transcript text) | Weekly (Mondays 05:00 UTC) | Free, public pages; unofficial and page markup can change. One compact gzipped snapshot in `raw/transcripts/`; coverage is partial |
| Kenneth French's library | Factor returns (Fama-French five, momentum) | Weekly check; updated monthly upstream | Free |
| St. Louis Fed (FRED) | US Treasury constant-maturity yields, curve and credit spreads, fed funds rate, consumer prices, unemployment, payrolls, real GDP, industrial production, VIX and WTI crude oil | Weekly (Saturdays 05:00 UTC) | Free, keyless CSV downloads; one compact gzipped snapshot in `raw/fred/` |
| IMF PortWatch | Daily ship transits by vessel type and estimated cargo volume through 28 major maritime chokepoints (Shipping page) | Every refresh (updates weekly upstream) | Free, keyless public ArcGIS feed; one compact gzipped snapshot in `raw/chokepoints/` (`stockapp/chokepoints.py`) |
| SEC EDGAR | Form N-PORT (fund holdings: bonds and stocks), Form FWP (term sheets), 8-K text, Form 4 insider trades | Weekly / daily as configured | Free; needs a contact address (`SEC_CONTACT`) that goes only to sec.gov |
| SEC EDGAR (Form 13F) | Quarterly holdings of managers over $100 million in US-listed shares (`INFOTABLE`, `SUBMISSION`, `COVERPAGE`) | Monthly check on the 10th; data sets quarterly | Free; needs `SEC_CONTACT`. The newest two data sets are kept; `INFOTABLE` is streamed in PyArrow blocks |
| FINRA | Short interest and daily short sale volume | Twice a month | Free; stored in `raw/finra-short/` |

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
  prices to the cent, 4 decimals under $1), `ranks.json` (every company's measures, plus the day's change and the month, three-month,
  this-year and one-year returns the Map page sizes and colours by), `index.json` (the company list, metric
  definitions, notable filings, data dates), group files.
- `scripts/build_market.py`: the market's breadth for the Map page (`market.json` in the same folder, from `sep.parquet`): advancers
  against decliners on the latest day, new 52-week highs and lows, and the share of companies above their 50- and 200-day averages.
- `build_performance.py` (factor, sector and industry returns), `build_debt.py` (bonds, financing filings, share classes), `build_bond_expiries.py` (market-wide bond maturities by year and company for the Bonds page, from the same `bonds.parquet`), `build_chokepoints.py` (Shipping page data: latest day, 7/30-day averages and weekly change for each chokepoint from `raw/chokepoints/`),
  `build_ipos.py` (recent listings: listing date, first-day move, return since first close and latest year, in `stock-data/ipos.json`),
  `build_options.py` (option quotes and crypto perpetuals bundled by first letter in `stock-data/options/`, plus the home's
  options activity feed in `index.json`),
  `build_predictions.py` (Kalshi and Polymarket next-results expectations added as `pred` to each company's file), `build_congress.py`
  (House and Senate share disclosures added as `cong` to each company's file, plus the home's latest and most-bought feeds), `build_dark.py`
  (FINRA off-exchange volume against daily share volume added as `dark` to each company's file, plus the home's market share and most
  off-exchange feed), `build_heatmap.py` (liquidation heatmap: stock perpetuals across eight crypto venues, listed options open
  interest, float and the short squeeze watch in `heatmap.json`), `build_gamma.py` (listed option gamma by strike, float and
  short interest in `gamma.json`), `build_risk_data.py`
  (daily returns per stock, fund and coin, in 1,024 bundles, and the factor series).
- `scripts/build_status.py`: the Data page's status.
- Builders that add to each company JSON after `build_stock_pages.py` (and run in this order in `make data`):
  `build_estimates.py` (analyst estimates, ratings, price targets, next ex-dividend and payment dates and recent changes as `est`,
  plus the compact market-wide `calendar.json` of upcoming earnings and dividend events for the next 60 days), `build_news.py` (latest 20
  headlines as `news`), `build_transcripts.py` (latest 8 earnings-call transcript links as `tr`: date, title and link only),
  `build_profile.py` (company description, people and governance as `prof`), `build_liquidity.py` (`liq`),
  `build_insiders.py` (Form 4 market buys and sells as `ins`, plus the market-wide insider buying list), `build_short.py`
  (FINRA short interest and short volume as `short`, plus the most-shorted list), `build_holders.py` (US mutual funds and ETFs
  holding each company from Form N-PORT as `own`: latest filing per series including amendments, concentration and total shares),
  `build_13f.py` (institutional holdings as `inst`: total reported value, filer count, top 20 holders and prior-quarter share
  changes).
- `build_performance.py` (factor, sector and industry returns), `build_arbitrage.py` (cross-listed gaps), `build_debt.py` (bonds,
  financing filings, share classes), `build_bond_expiries.py` (Bonds page: upcoming maturities, screener, issuer summaries and currencies), `build_chokepoints.py` (Shipping page: chokepoint traffic summaries, vessel mix and tanker shares), `build_markets.py` (Markets page: heat maps, breadth, movers, factors and summary), `build_risk_data.py` (daily returns per stock, fund and coin in 1,024 bundles, plus factor
  series), `build_funds.py` (fund facts joined with risk returns, one `funds.json`), `build_economy.py` (latest yield curve,
  month- and year-earlier curves, indicators with priors, rounded chart histories, one `economy.json`; left out without raw data),
  `build_status.py` (the Data page's status).
- The whole build takes about 11 minutes on the runner and must stay under its 7.7 GB of memory (chunk big tables, as
  `write_bars` does in 500-ticker slices). Form 13F's `INFOTABLE` has millions of rows: `stockapp/thirteenf.py` streams it in
  16 MB PyArrow blocks, filters to the site's CUSIPs and the two report periods, groups each block, and keeps only small integer
  ids and totals, so the full table never lands in memory. `stockapp/fundholders.py` streams N-PORT holdings once in blocks and
  keeps per-fund/company totals; a broken zip warns and leaves fund holders out.

## Hosting and deploy

- **Cloudflare Worker `stock-app`,** free plan: at most **20,000 files** (about 12,100 used) and 25 MiB a file. Hence: two files
  per company at most, and anything per asset is bundled (the risk page's 6,300 price files go out in 1,024 bundles). The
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
- **Intraday quotes** are the one live route: `GET /api/v1/intraday/{ticker}` (alias `/quote/{ticker}`) validates the ticker
  through the site index and aliases, turns a dotted class (BRK.B) into Yahoo's symbol (BRK-B), fetches one day of 5-minute
  bars from Yahoo's public chart endpoint in the Worker (`cloudflare/intraday.js`; query2 with query1 as fallback, retries,
  browser-like User-Agent, 5-second timeout and clean 502/404 JSON errors), compacts the answer (quote, day figures, optional
  pre/post prices, session-flagged bar arrays) and caches it for 60 seconds in `caches.default` per ticker and interval. It uses
  no key or secret, writes nothing to S3 or `data/raw/`, and needs no workflow or new file per company. `scripts/serve.sh` only
  serves static files, so the route exists on Cloudflare only and the page shows a plain fallback locally.
- Pages answer without `.html` (`/rankings`); the `.html` names redirect.
- **The old address** on the trading server only redirects here (302, so browsers don't cache it forever).

## The refresh job (`.github/workflows/refresh.yml`)

Mondays: Yahoo, French, and the SEC's bonds when the repository has a `SEC_CONTACT` secret. Tuesday to Saturday 10:00 UTC: Sharadar daily prices. The 2nd of the month: a full
Sharadar snapshot. Also by hand. Each run: pull from S3 (only what the build reads, chosen by `scripts/pick_raw.py` with the
builders' own rule), ingest, test, build, switch to the pages of the commit now live, deploy, record the result in the run log. A failed
run leaves the site as it was. About 17 minutes. Listed option quotes and crypto stock perpetuals are fetched separately after the US close
(`.github/workflows/options.yml`, Mon-Fri 22:30 UTC) into `raw/yahoo-options/` and `raw/crypto-perps/`, together with stock
perpetuals on all crypto venues and Yahoo float shares into `raw/liquidation-heatmap/`, and the next refresh builds them into the
Options, Liquidation heatmap and Gamma squeeze pages.
Each refresh also fetches Kalshi and Polymarket's next-results markets into `raw/prediction-markets/` (`make ingest-predictions`).
Mondays: Yahoo, French, fund facts (when Yahoo is up), and the SEC's bonds when the repository has a `SEC_CONTACT` secret.
Tuesday to Saturday 10:00 UTC: Sharadar daily prices. The 2nd of the month: a full Sharadar snapshot. Also by hand. Each run:
pull from S3 (only what the build reads, chosen by `scripts/pick_raw.py` with the builders' own rule), ingest, test, build,
switch to the pages of the commit now live, deploy, record the result in the run log. A failed run leaves the site as it was.
About 17 minutes.

Separate scheduled workflows keep the slower or newer sources on S3; the next refresh builds them into the pages:

- `.github/workflows/sec-13f.yml` checks for new Form 13F data sets on the 10th of each month and stores them.
- `.github/workflows/yahoo-estimates.yml` runs Mondays and Thursdays at 05:30 UTC. It downloads only the newest Sharadar TICKERS
  zip for the company list, fetches Yahoo's estimates into `raw/yahoo-estimates/` and pushes the snapshot to S3.
- `.github/workflows/yahoo-news.yml` fetches company news weekday mornings into `raw/yahoo-news/` and pushes it.
- `.github/workflows/yahoo-profile.yml` fetches company profiles Sundays 06:00 UTC into `raw/yahoo-profile/` and pushes it.
- `.github/workflows/fred-economy.yml` fetches the St. Louis Fed's public CSV series Saturdays 05:00 UTC into `raw/fred/` and
  pushes the snapshot; no new secrets (existing AWS key only).
- `.github/workflows/fool-transcripts.yml` fetches Motley Fool earnings-call transcript links Mondays 05:00 UTC into
  `raw/transcripts/` and pushes the snapshot; existing AWS key only. Coverage is partial and the page layout can change.
- `refresh.yml` fetches the IMF PortWatch shipping chokepoints daily (free, no key) alongside the other free sources into
  `raw/chokepoints/`; the next build writes `chokepoints.json` for the Shipping page.

Secrets live in GitHub Actions (AWS key of the IAM user `stock-app-refresh`, limited by `.github/aws-policy.json` to list, read
and add on the raw folders, never delete; Cloudflare token and account; the Sharadar key; `SEC_CONTACT`). The IAM user's inline
policy must be kept the same as `.github/aws-policy.json`; the economy, transcript and shipping workflows add `raw/fred/*`,
`raw/transcripts/*` and `raw/chokepoints/*` to the policy file, which the owner must also add to the IAM user before they can store snapshots.

## In the browser

- `ui.js` (building blocks, formats, charts, the site frame and the Watchlist tab's count), `find.js` (search and screen codes),
  `research.js` (the home's tools), `company.html` (the sheet), `watchlist.js`, `pricechart.js` (Lightweight Charts),
  `performance.js`, `debt.js`, `bonds.js` (Bonds page: market-wide bond maturity wall, screener and yield calculator),
  `shipping.js` (Shipping page: chokepoint traffic, vessel mix and comparisons), `markets.js` (Markets page: heat maps,
  movers, factors and breadth), `models.js` (Research Valuation models screen), `vol.js` (the Volatility screen), `options.js` (the Options screen), `margin.js` (the Price screen's liquidation levels),
  `ipos.html` (the Recent IPOs page), `heatmap.html` / `heatmap.js` (Liquidation heatmap), `gamma.html` / `gamma.js`
  (Gamma squeeze), `risk-math.js` / `risk-run.js` / `brokers.js` / `xlsx.js` (the risk page).
  `intraday.js` (the Price screen's optional Intraday box: Load intraday/Refresh, tiles, SVG candles and volume in New York
  time, previous-close guide line, plain fallback when the route or feed is unavailable), `transcripts.js` (the Transcripts screen),
  `profile.js`, `div.js`, `tech.js`, `season.js`, `holders.js`, `estimates.js`, `inst.js`, `news.js`, `performance.js`, `debt.js`,
  `funds.js` (the Funds & ETFs screen on Rankings), `calendar.js` (the Calendar screen on Rankings), `economy.js` (the Economy screen on Rankings), `vol.js`, `risk-math.js` /
  `risk-run.js` / `brokers.js` / `xlsx.js` (the risk page).
- Everything personal is in `localStorage`: `research-watch`, `research-notes`, `research-screens`, `watch-since`,
  `watch-seen`, `watch-count`, `stocks-recent`, and the risk page's saved portfolios.
- Text always goes into the page as text, never as markup (`h()` in `ui.js`).

## Tests (`make test`, about 6 seconds)

Sharadar fetch and merge (chains, rescaling, corrections, gaps), the risk maths in node against numpy and scipy, broker imports
against sample files, bonds and N-PORT parsing, filings categories, debt, performance, risk bundles, volatility, options (pricing,
Greeks, witching dates, chain analytics, fetch/bundle parsing), prediction market parsing and company matching, and margin maths.
Node is needed.
against sample files, bonds and N-PORT parsing, Form 13F reading, CUSIP matching, amendments, fund-holder matching, filings
categories, debt, performance, risk bundles, analyst estimate and dividend-date parsing, the calendar builder, economy CSV parsing,
fetch/retry and partial snapshots, year-over-year and change sums, yield-curve date selection, the economy builder and missing
categories, debt, performance, risk bundles, analyst estimate and dividend-date parsing, the calendar builder, economy CSV parsing,
fetch/retry and partial snapshots, year-over-year and change sums, yield-curve date selection, the economy builder and missing
raw case, news parsing, transcript link parsing and formatting, profiles, fund facts, intraday parsing, host fallback, timeout and
cache behaviour, the API intraday route with a mocked Worker binding and the intraday screen's formats, and the maths and
formatting of the Dividends, Technicals, Seasonality, Analysts, Institutions, Funds, Calendar, Economy and Transcripts screens. Node is needed.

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
| Keep only the newest two Form 13F data sets; stream `INFOTABLE` in blocks | About 100 MB each and millions of rows; two gives quarter-on-quarter changes while staying well inside the runner's 7.7 GB |
| Yahoo sources fetched separately and stored as snapshots; pages degrade to dashes when absent | Keeps the main refresh fast and the build working if Yahoo is down |
| Intraday quotes proxied live by the Worker, cached 60 seconds, loaded only on request | No paid feed or key and nothing stored; Cloudflare-only route with a phone-friendly fallback when the unofficial upstream is delayed, rate-limited or absent |
| No API key yet | Owner's choice (12-23); the API shares only what the site already shows |
