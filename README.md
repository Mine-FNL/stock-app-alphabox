# Stock app

Pages for reading about US companies and portfolios:

- **Market Overview** (`web/index.html`), the home: the market at a glance, a screener over every company, your watchlist and notes, companies side by side, the filings worth a look, insider buying, short selling and the companies most held by funds. Shared search code is in `web/find.js`, the home's tools in `web/research.js`.
- **Research** (`web/company.html`): a research sheet on any US-listed company, laid out like a terminal. Screens cover the summary and profile, six lenses (value, quality, growth, momentum, stability, payout), latest quarter, analyst estimates and price targets, valuation, financials, debt and bonds, dividends and safety checks, price (with an optional Intraday box, loaded on request, showing the latest quote and 5-minute bars), volatility, technicals, seasonality, peers, filings, news, earnings-call transcript links, fund holders and institutional holdings (SEC Form 13F), plus a full report.
- **Watchlist** (`web/watchlist.html`, `web/watchlist.js`, `web/alerts.js`, `web/sync.js`): the companies you starred. **Alerts** are per-company rules kept in the browser (price above or below, day move of at least X%, new filing or 8-K, lens score moved at least X points, or an upcoming earnings/ex-dividend/dividend date within N days from `calendar.json` when present); triggered alerts appear at the top with the reason and current figure until acknowledged, and re-trigger only on new data. **Enable browser notifications** asks on click and notifies for new alerts while the browser allows it; alerts are checked when the page is opened, with no server or email. **Add events to calendar (.ics)** downloads the watchlist's upcoming events as an `.ics` file with unique IDs, timed earnings in UTC and alarms. **Sync & backup** creates a compressed URL-safe sync code or `.json` backup of personal data (watchlist, notes, screens, recent, seen/alert state, alerts, chart choices, risk settings and saved portfolios) and applies a pasted code or imported file after confirmation; it stays in the browser, no server is involved. At the top, what changed since your last visit: new filings and accounts, a move of 5% or more in a day or 10% since the last visit, a lens score that moved 10 points or more, and new warnings. Then each company's price changes, the change since you added it, its lens scores and your note, and their recent filings. Every page's Watchlist tab shows how many items are new (`web/ui.js` loads `watchlist.js` for it). It all stays in the browser: nothing about a watchlist reaches a server.
- **Rankings** (`web/rankings.html`): every company ranked by lens or by measure. Its Performance tab shows which factors, sectors and industries have been doing well; its Funds & ETFs tab lists the 122 funds and ETFs on the risk page with fees, size, yield, returns, volatility, drawdown, holdings, allocation and a compare view; its Calendar tab lists upcoming earnings, ex-dividend and dividend payment dates for the next 60 days, grouped by date and filterable by event type, days ahead, ticker or name and market value (`web/calendar.js`); its Economy tab (`#economy`) shows the Treasury yield curve against a month and a year earlier, the policy rate, inflation, unemployment, jobs and growth, with credit spread, inflation and unemployment charts and a key indicators table (`web/economy.js`).
- **Arbitrage** (`web/arbitrage.html`): 98 companies listed in New York and abroad (ADRs and their home shares, New York and Toronto, dual listings). For each, how far the US share sits from the other listing in dollars, against its usual gap, with two years of history. Prices from Yahoo (`stockapp/crosslist.py`, `raw/yahoo-crosslist/`), the US side checked day by day against Sharadar; `scripts/build_arbitrage.py` drops or flags any pair that fails its checks and says why.
- **Portfolio risk** (`web/risk.html`): paste or drop in a portfolio (CSV, text or a broker's Excel export) and get a full risk breakdown. That covers volatility, VaR, factor exposures, holdings that move together, crash correlations, stress episodes, drawdown and liquidity. All the maths runs in the browser (`web/risk-math.js`), so a portfolio never reaches the server. Its **Holdings & P&L** tab (`web/ledger.js`) keeps a transaction ledger for each tracked portfolio in the browser (`localStorage`, `risk-ledger`): buys, sells and cash dividends, first-in first-out cost basis with fees, realized and unrealized profit at the latest close, open lots, per-ticker totals and weights, CSV import/export, and a button to fill the portfolio box with net shares. Long only; trades are as entered, with no split adjustment. This adds local portfolio tracking in the browser, reversing the earlier decision that monitoring stays in the trading project for local tracking only; there are still no accounts or server.

The pages are static. Their data is JSON built on your machine from Sharadar, Yahoo, the SEC, Kenneth French's factor library and public Motley Fool quote pages (earnings-call transcript links), then uploaded to Cloudflare. Nothing refreshes on its own. The only live item is the Price screen's optional Intraday box, which asks the Cloudflare Worker for a quote only after you load it.

## What you need

| | Notes |
|---|---|
| Python 3.11+ | Tested on 3.13. `make setup` builds `.venv` from `requirements.txt` |
| Node 18+ | Only for the tests (`tests/test_risk_math.py` runs `risk-math.js` in node) |
| Disk | About 2.3 GB for the raw Sharadar zips and 0.7 GB for what is built from them. Each new fetch adds another dated copy |
| Memory | The company build has been run on a 16 GB Mac |
| **Sharadar API key** (paid, monthly) | Company data comes from Sharadar's US bundle (tables TICKERS, SF1, SEP, DAILY, EVENTS), bought at sharadar.com (about $69 a month) or through Nasdaq Data Link. Export the key in the shell as `NASDAQ_DATA_LINK_API_KEY`, the name the trading project uses (`SHARADAR_API_KEY` also works). It is never written to disk. Without a key the app still runs on data already fetched; it just can't refresh |
| AWS CLI and a key for the bucket | The raw data is shared through the S3 bucket in `settings.toml`, the trading project's, in the same layout. The key needs list, read and add (`aws configure`) |
| A Cloudflare account (for the website) | Free. `npx wrangler login` once; Node provides `npx` |
| An email for the SEC | `SEC_CONTACT` (not stored): the SEC refuses automated requests without one. It goes to www.sec.gov only |

The free sources need no account. Yahoo Finance is reached through `yfinance`, which is unofficial and can break when Yahoo changes. Kenneth French's factors come from Dartmouth and are updated monthly, a few weeks behind.

## Run it locally

```sh
make setup                          # Python environment
make pull                           # the raw data already on S3 (about 2.2 GB the first time)
make data                           # extract and build both data sets into data/derived/ (about 6 minutes)
make serve                          # http://localhost:8800/
make test
```

## Get the data (ingest)

Ingesting is its own step, apart from building. It fetches into `data/raw/<source>/<UTC time>/` and stores the new folders on S3:

```sh
export NASDAQ_DATA_LINK_API_KEY=... # your Sharadar key, this shell only
make ingest                         # Sharadar (a few GB, slow) + Yahoo funds + French factors, then push to S3
make ingest-daily                   # Sharadar's newest prices and valuations (a few MB), then push
make ingest-free                    # just Yahoo funds, cross-listed companies and French factors, then push
SEC_CONTACT=you@example.com make ingest-bonds   # bonds from the SEC (about 1.4 GB the first time, then small, with about 500 MB more each new quarter), then push
SEC_CONTACT=you@example.com make ingest-8k      # new 8-K texts from the SEC, then push
SEC_CONTACT=you@example.com make ingest-form4   # new insider trading forms (Form 4) from the SEC, then push
make ingest-short                   # new FINRA short interest and short volume, then push
SEC_CONTACT=you@example.com make ingest-13f     # the newest two Form 13F institutional holdings data sets from the SEC (about 100 MB each), then push
make ingest-estimates               # analyst estimates, ratings and price targets from Yahoo, then push
make ingest-news                    # recent company headlines from Yahoo, then push
make ingest-profile                 # company profiles from Yahoo, then push
make ingest-fundsmeta               # fund facts (fees, size, holdings) from Yahoo, then push
make ingest-economy                 # US economy series from the St. Louis Fed's public CSV downloads, then push
make ingest-transcripts             # recent earnings-call transcript links from public Motley Fool quote pages, then push
```

The bucket is shared with the trading project. This app also stores `raw/sec-nport/` (bonds and fund holders), `raw/sec-13f/`, `raw/sec-8k/`, `raw/sec-form4/`, `raw/finra-short/`, `raw/yahoo-crosslist/`, `raw/yahoo-estimates/`, `raw/yahoo-news/`, `raw/yahoo-profile/`, `raw/yahoo-funds/`, `raw/fred/` (US economy series) and `raw/transcripts/` (earnings-call transcript links) there. Both write `raw/sharadar/`, `raw/yahoo-risk-funds/` and `raw/french-factors/`, and each fetch makes a new folder named by its time, so neither ever overwrites the other. `make pull` brings down whatever either has stored, and the builders use the newest whole-market folder of each table. Nothing is deleted on either side.

Sharadar is fetched the trading project's way (its `feeds/sharadar.py` and `scripts/fetch_sharadar_all.py`, ported to `stockapp/sharadar.py`). Each table is asked for whole, one zip. If Sharadar refuses that, the fetch falls back to pages of 30 tickers from 2003 on (`sep-001-p01.csv` and so on), which takes hours. TICKERS is always fetched whole. Each snapshot also gets `requests.json` (what was asked, and how) and `fetch-log.jsonl` (one line per request). A paged snapshot counts as the whole market only when its `requests.json` gives `names` as a count. The trading project's S&P 500-only snapshots list their names, so the builders and `make pull` skip them. `--tables SEP,DAILY` fetches only some tables, and the builders take each table from the newest snapshot that has it.

**Daily prices.** `make ingest-daily` (`fetch.py sharadar --daily`) fetches TICKERS whole, plus every SEP and DAILY row from a week before the newest stored data. Those land as `sep-delta-p01.csv` and `daily-delta-p01.csv` in a new snapshot, whose `requests.json` gives each table's start under `since`. It doesn't re-download the history. The builders read the newest full snapshot, then each daily fetch after it in order, and the newest copy of a day wins. A split or dividend changes every earlier `close` and `closeadj` in Sharadar, so older rows are rescaled to the newer copy's adjustment. That happens only when the ratio between the two copies is the same on every day both hold, and the one-week overlap is there to check it. A ratio that changes from day to day is Sharadar correcting single prices, so the newer copy replaces just those days. A daily fetch that would leave a gap is left out, with a warning. The monthly full fetch (`make ingest`) starts a new base and brings SF1 and EVENTS. GitHub Actions runs the daily fetch Tue–Sat at 10:00 UTC (`.github/workflows/refresh.yml`).

**Bonds and fund holders.** `make ingest-bonds` (`fetch.py bonds`) covers every company at once, from two free SEC sources. Form N-PORT lists every bond US funds hold, with coupon, maturity, value and conversion terms. It comes out quarterly, so prices are three to eight months old. The same N-PORT files show which US mutual funds and ETFs hold each company's shares (`scripts/build_holders.py`, `stockapp/fundholders.py`): latest filing per series including amendments, concentration and total shares. Form FWP holds the companies' own term sheets, filed the day a bond is sold, with the exact amount. Each run stores only what isn't stored yet. The SEC refuses automated requests without a contact, so `SEC_CONTACT` must hold an email address. It goes to www.sec.gov and is never stored. `extract.py bonds` turns the files into one row per bond (`stockapp/bonds.py` says how bonds are matched to companies). GitHub Actions runs the fetch on Mondays if the repository has a `SEC_CONTACT` secret. Without any bond data the site still builds, and the bond list and fund holders are left out. What it misses: bank loans, bonds no US fund holds, older amounts sold, and the amounts of convertibles sold privately.

**Institutional holdings.** `make ingest-13f` (`fetch.py 13f`) stores the newest two quarterly SEC Form 13F data sets (about 100 MB each, and the one before for quarter-on-quarter changes) in `raw/sec-13f/`. `scripts/build_13f.py` reads them with `stockapp/thirteenf.py`: it streams the large holdings table in PyArrow blocks, matches CUSIPs to listed companies, keeps long share positions only (options, bonds and principal amounts are left out), uses each manager's latest restatement or original plus later amendments that add holdings, and writes the total reported value, filer count and top 20 holders into each company's page data. Filings lag up to 45 days; some owners do not have to report, and shared discretion can count the same shares twice. GitHub Actions checks for new data sets on the 10th of each month if `SEC_CONTACT` is set (`.github/workflows/sec-13f.yml`); the next refresh pulls and builds them. Without stored 13F data the site still builds and the Institutions screen says no data is on file.

**Analyst estimates.** `make ingest-estimates` (`fetch.py estimates`) fetches one compact gzipped JSON snapshot for the active US stocks in the newest Sharadar TICKERS file (table stocks, not delisted, not preferred or funds, priced in the last 45 days; about 5,500 companies) into `raw/yahoo-estimates/<UTC time>/estimates.json.gz`. Each ticker stores price targets, consensus rating counts by month, earnings-a-share and revenue estimates for the current and next quarter and year, the earnings estimate trend and raised/cut counts over 7 and 30 days, past results against estimates, the next earnings date in US Eastern time, the next ex-dividend and dividend payment dates (ISO dates when Yahoo has them), and the last 30 rating and price-target changes. Six requests run at a time; failures are skipped and partial results kept. GitHub Actions fetches it separately on Mondays and Thursdays at 05:30 UTC (`.github/workflows/yahoo-estimates.yml`), so it never slows the main refresh; the next refresh builds each company's `est` data and the market-wide `calendar.json` for the Rankings Calendar with `scripts/build_estimates.py`. Snapshots taken before dividend dates were added have no ex-dividend or payment dates until the next estimates fetch; earnings dates already in `est.next` show straight away. `--tickers AAPL,MSFT` or `--limit` runs a quick check without pushing from the workflow.

**Company news.** `make ingest-news` (`fetch.py news`) fetches recent headlines for the site's listed US stocks from Yahoo and stores one gzipped snapshot, `raw/yahoo-news/<UTC time>/news.json.gz`: the last 90 days, newest first, duplicates removed, at most 25 per company, with only the headline, publisher, UTC time and link (no thumbnails, summaries or article text). It uses six workers and keeps partial results when some tickers fail. GitHub Actions runs it weekday mornings (`.github/workflows/yahoo-news.yml`); the next refresh builds each company's latest 20 headlines into its page JSON (`scripts/build_news.py`). Without a stored snapshot the page says no recent news is on file.

**Company profiles.** `make ingest-profile` (`fetch.py profile`) fetches a profile for every listed US stock from Yahoo into `raw/yahoo-profile/<UTC time>/profiles.json.gz`: business description (capped at 1,200 characters in built data), employees, address, website and phone, up to 12 company officers with title, age and reported total pay, and governance risk scores. GitHub Actions runs it Sundays 06:00 UTC (`.github/workflows/yahoo-profile.yml`); the next refresh builds `prof` with `scripts/build_profile.py`. Missing figures are null and show as dashes.

**Fund facts.** `make ingest-fundsmeta` (`fetch.py fundsmeta`) fetches Yahoo facts for the 122 funds and ETFs already on the risk page into `raw/yahoo-funds/<UTC time>/funds.json.gz`: name, category, family, legal type, assets, expense ratio, yield, turnover, inception, beta, top holdings, asset and sector mix, and bond ratings, duration and maturity. `scripts/build_funds.py` joins them with the risk-page returns and writes one `funds.json` for the Funds & ETFs screen and API. The Monday refresh runs the fetch (`continue-on-error`, so Yahoo being down leaves the last snapshot and the build goes on).

**Economy.** `make ingest-economy` (`fetch.py economy`) downloads a compact set of US series without an account or key from the St. Louis Fed's public CSV files (`fredgraph.csv`) into `raw/fred/<UTC time>/economy.json.gz`: Treasury constant-maturity yields from 1 month to 30 years, the 10-year minus 2-year and 10-year minus 3-month spreads, the Baa corporate minus 10-year credit spread, the effective fed funds rate, consumer prices (headline and core), personal consumption prices, unemployment, nonfarm payrolls, real GDP, industrial production, the VIX and WTI crude oil. Each series keeps its observation dates and values for five years (six for monthly and quarterly ones, so year-over-year changes cover five years); blank and "." values are skipped, failures are retried and listed under `errors`, and a partial snapshot is saved when some series fail. `scripts/build_economy.py` writes `economy.json` for the Economy tab and API: the latest yield curve plus the curves one month and one year earlier (or the nearest earlier day), each key indicator with its prior reading and change, and rounded history series (weekly for daily data, all monthly and quarterly points) for charts; missing figures are null. Without a stored snapshot the economy data is left out and the page shows an empty state. GitHub Actions runs the fetch Saturdays 05:00 UTC (`.github/workflows/fred-economy.yml`) so the next refresh builds it.

**Transcript links.** `make ingest-transcripts` (`fetch.py transcripts`) reads public Motley Fool quote pages for the listed US stocks in the newest Sharadar TICKERS file (exchange first, other exchange paths if a page is missing) and stores one compact gzipped snapshot, `raw/transcripts/<UTC time>/transcripts.json.gz`: for each ticker, at most 8 recent earnings-call transcripts, newest first, as `[date, title, link]`, with duplicates removed and titles capped. The date comes from the link, the title from an anchor, the page's embedded headline or the slug; the transcript article page is never fetched and no transcript text, summaries or other page content is stored. It asks five pages at a time with a polite User-Agent, retries failures with backoff, keeps partial results, and notes tickers with no quote page or no transcripts separately (about 10 minutes for all ~5,500 tickers). GitHub Actions runs it Mondays 05:00 UTC (`.github/workflows/fool-transcripts.yml`), so Monday's refresh builds each company's latest 8 links into its page JSON (`scripts/build_transcripts.py`). Without a stored snapshot the page says no earnings-call transcripts are on file. Coverage is partial: some companies have no transcripts on the publisher's site, and its page layout can change.

The IAM user `stock-app-refresh` needs `raw/fred/*` and `raw/transcripts/*` added to its inline policy to match `.github/aws-policy.json` before the new workflows can store their snapshots.

Already hold the Sharadar zips (`tickers.zip sf1.zip sep.zip daily.zip events.zip` in one folder)? `python scripts/fetch.py sharadar --import <folder>` stores them without downloading. On the same disk it hard-links them.

## Where things are

| Path | What |
|---|---|
| `web/` | The pages, served as they are (`_headers` sets Cloudflare's caching) |
| `stockapp/` | Paths and the raw store (`__init__.py`), plus one module per source: `sharadar.py`, `yahoo.py`, `french.py`, `economy.py`, `nport.py`, `bonds.py`, `fundholders.py`, `form4.py`, `finra.py`, `sec8k.py`, `thirteenf.py`, `estimates.py`, `news.py`, `transcripts.py`, `profile.py`, `fundsmeta.py` |
| `scripts/fetch.py` | Fetches into `data/raw/<source>/<UTC time>/`. Raw files are written once, made read-only and listed in `manifest.json` with a hash |
| `scripts/extract.py` | Cuts the newest Sharadar snapshot of each table (a zip or pages) down to listed companies and the years the pages use, written to `data/derived/stock-lookup/*.parquet`. Also `bonds.parquet`, one row per bond |
| `scripts/build_stock_pages.py` | One JSON file per company plus rankings and an index, written to `data/derived/stock-lookup/site/` (served as `stock-data/`) |
| `scripts/build_estimates.py` | Analyst estimates, ratings, price targets, revisions, next results date, next ex-dividend and dividend payment dates and recent rating changes, added as `est` to each company JSON; writes `calendar.json` (upcoming events for the next 60 days) for the Rankings Calendar |
| `scripts/build_news.py` | Latest 20 headlines for each company (`news`) and the fetch time in `index.json` |
| `scripts/build_transcripts.py` | Latest 8 earnings-call transcript links for each company (`tr`) and the fetch time in `index.json`; left out when no snapshot is stored |
| `scripts/build_profile.py` | Company description, employees, address, executives, pay and governance scores (`prof`) |
| `scripts/build_liquidity.py` | Trading liquidity figures (`liq`) |
| `scripts/build_insiders.py` | Insider buying and selling from Form 4 (`ins`) and the market's recent insider buying |
| `scripts/build_short.py` | Short interest and short volume from FINRA (`short`) and the most-shorted list |
| `scripts/build_holders.py` | US mutual funds and ETFs holding each company (`own`), concentration and total shares, and the market's most held list |
| `scripts/build_13f.py` | 13F institutional holdings: total reported value, filer count, top 20 holders and prior-quarter share changes (`inst`) |
| `scripts/build_performance.py` | Returns of factor baskets, sectors and industries over the past year, written to `performance.json` in the same folder. Run it after `build_stock_pages.py`, which replaces that folder |
| `scripts/build_debt.py` | Each company's bonds, filings that report financing, debt by quarter and other listed share classes for each company, written to `debt/` in the same folder. Run it after `build_stock_pages.py` too |
| `scripts/build_risk_data.py` | Daily returns per stock, fund and coin, plus the factor series, written to `data/derived/risk-page/site/` (served as `risk-data/`) |
| `scripts/build_funds.py` | Fund facts joined with risk returns and risk, written to `funds.json` |
| `scripts/build_economy.py` | US economy yields, spreads, indicators and chart histories, written to `economy.json` |
| `scripts/build_status.py` | The Data page's status |
| `scripts/serve.sh` | Lays out `dist/` the way the website does and serves it |
| `scripts/sync_s3.sh` | `pull` or `push` the raw folders the app reads, to or from the shared bucket |
| `scripts/deploy_cloudflare.sh` | The pages and both data sets to Cloudflare (a Worker serving static files) as one deployment; `--staging` to the staging Worker |
| `cloudflare/` | The Worker's own code: `worker.js` (Data page password and routing), `api.js` (the JSON API at `/api/v1`, including the intraday route) and `intraday.js` (fetches Yahoo's public chart endpoint, compacts one day of 5-minute bars and caches them for 60 seconds) |
| `scripts/redirect.sh` | Makes the old server address (`/stocks/` on the trading server) send each visitor to the same page on Cloudflare |
| `settings.toml` | The bucket, the Cloudflare project and address, and the path (`base`) the old server redirects from |

`data/` and `dist/` are git-ignored. Everything in `data/derived/` can be rebuilt from `data/raw/`. Set `STOCK_APP_DATA` to keep data somewhere else.

## Put it online

The site runs on Cloudflare only. The pages and both data sets go up as one deployment to a Cloudflare Worker that only serves static files, now https://stock-app.tmp-r-9-u-y0.workers.dev/. Cloudflare's current wrangler hands new Pages sites to Workers this way; the free limits are the same. Cloudflare uploads only the files that changed and switches over in one step, and each version is labelled with its commit, so you can roll back in the dashboard. No server is involved. Pages open without `.html` (`/rankings`, `/risk`); the old names redirect.

```sh
npx wrangler login     # once, in a browser
make cloudflare        # pages from git HEAD (commit first) + data/derived; checks the free plan's 20,000-file and 25 MiB limits
```

**Staging first, then live by hand.** Staging is a copy of the site at https://stock-app-staging.tmp-r-9-u-y0.workers.dev/ (a second Worker, `stock-app-staging`), the same as the live site, Data page password included. Pushing any commit to the branch `staging` deploys it there with the data the live site serves, in a few minutes (`.github/workflows/staging.yml`):

```sh
git push -f origin HEAD:staging          # or <commit>:staging, <branch>:staging
make staging REF=<commit>                # the same from your machine, with your data/derived/
```

A commit from before staging existed has no staging workflow of its own, so push-to-staging does nothing for it: use Actions > Deploy staging > Run workflow and give its hash. Staging never changes the live site. Its Data password is its own Worker secret: `npx wrangler secret put DATA_PASSWORD --name stock-app-staging`.

**Nobody pushes to main.** Changes go in through a pull request that the owner merges: `git push origin HEAD:<branch> && gh pr create`. The hook `.githooks/pre-push` refuses a push to main; `make setup` turns it on in a clone (`git config core.hooksPath .githooks`). GitHub itself can't enforce this on a private repo without GitHub Pro (Settings > Branches would then add a rule for main requiring a pull request).

**A push to main deploys nothing.** To put main live, run Actions > Deploy pages > Run workflow (`.github/workflows/deploy.yml`, a few minutes): it tests, then deploys main's pages with the data the site already serves. Or `make cloudflare` from your machine, with your own data. Each live deploy stores its commit on S3, and the data refresh redeploys that commit's pages with the new data, so main's newer pages never go live by themselves.

**Intraday quotes.** The Worker answers `GET /api/v1/intraday/{ticker}` (alias `/quote/{ticker}`): it validates the ticker against `stock-data/index.json` (aliases such as BRK.A resolve, BRK.B becomes Yahoo's BRK-B), fetches one day of 5-minute bars from Yahoo Finance's public chart endpoint with query2 and query1 as fallback hosts, compacts the answer and caches it for 60 seconds in Cloudflare's cache. It uses no key, adds no `data/raw/` folder, S3 path or workflow, and stores nothing. The route runs only on Cloudflare; `scripts/serve.sh` serves static files only, so the Intraday box shows its fallback there. Yahoo's endpoint is unofficial and may delay or rate-limit quotes; failures come back as clean JSON errors (404 for an unknown ticker, 502 for the upstream) and the page shows a plain fallback.

To use your own domain, open the project in the Cloudflare dashboard (Workers & Pages > stock-app > Settings > Domains & Routes) and add it. A domain already on Cloudflare is set up in one click; for one elsewhere, Cloudflare tells you the CNAME record to add. To make it private, put Cloudflare Access (Zero Trust, free for up to 50 people) in front of it with an email login.

**Redirect.** The app's earlier address now only redirects: each old link goes to the same page on Cloudflare. The server holds no copy of the app. If the Cloudflare address changes (a new domain, a renamed subdomain), set `cloudflare_url` in `settings.toml` and run `REDIRECT_SERVER=user@host make redirect` (the trading server's ssh address, kept out of git). It uses a 302, not a 301, so browsers don't keep the old target forever.

## Refreshing

1. `make ingest-daily` and `make ingest-free` for the newest prices, `make ingest` once a month for a full snapshot (accounts and filings too). On another machine, `make pull` instead.
2. `make data`
3. `make cloudflare`

Separate scheduled workflows keep the slower sources fresh on S3; the next refresh builds them into the pages: analyst estimates Mondays and Thursdays 05:30 UTC (`.github/workflows/yahoo-estimates.yml`), company news weekday mornings (`.github/workflows/yahoo-news.yml`), company profiles Sundays 06:00 UTC (`.github/workflows/yahoo-profile.yml`), economy series Saturdays 05:00 UTC (`.github/workflows/fred-economy.yml`), earnings-call transcript links Mondays 05:00 UTC (`.github/workflows/fool-transcripts.yml`), Form 13F data sets on the 10th of each month (`.github/workflows/sec-13f.yml`), and fund facts in the Monday refresh. All of them, and the other raw folders they write, need the IAM user `stock-app-refresh` inline policy kept the same as `.github/aws-policy.json`; the economy and transcript fetches add `raw/fred/*` and `raw/transcripts/*` to that policy.

## A new machine

Clone the repo, run `make setup`, `aws configure` and `npx wrangler login`, then `make pull`, `make data` and `make cloudflare`. The building is done on that machine; Cloudflare only serves the files.

The builders always read the newest dated folder of each source, so an older fetch stays as it was. Delete old folders under `data/raw/` by hand when you no longer want them.

## Figures, briefly

Accounts are as first reported (Sharadar's ARQ/ART/ARY rows), never restated. Amounts stay in the company's reporting currency, and anything compared with market value is converted to dollars first. A figure that can't be worked out shows as a dash, never as zero. A company's industry comparison group is every company in the industry worth at least $100M, provided there are at least 12 of them. Analyst estimates are consensus figures from Yahoo (unofficial, can be missing or stale); intraday quotes and 5-minute bars are from Yahoo's public chart endpoint through the Cloudflare Worker and may be delayed, missing or rate-limited; calendar dates come from company and analyst indications and can change, with estimated earnings dates marked; news and transcripts show headlines or titles, publishers, dates and outbound links only (no article or transcript text, and transcript coverage varies); 13F and fund-holder figures are quarterly and lag; economy figures come from the St. Louis Fed's public CSV downloads, lag their period and are revised; none of this is advice.