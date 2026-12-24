# Stock app

Pages for reading about US companies and portfolios:

- **Market Overview** (`web/index.html`), the home: the market at a glance, the screener over every company, your watchlist and notes, companies side by side, filings worth a look, and market-wide feeds of dark pools and off-exchange trading, options activity, insider buying, short interest and congressional trading. Shared search code is in `web/find.js`, the home's tools in `web/research.js`.
- **Research** (`web/company.html`): a research sheet on any US-listed company, laid out like a terminal. It covers fundamentals, six lenses (value, quality, growth, momentum, stability, payout) now and a quarter ago, peers, Piotroski checks and 8-K events. Its Price screen has the chart, trading, short selling and liquidation levels (if the price falls or rises to a level, where a leveraged long or short is liquidated, and how often the stock has moved that far before). Its Options screen (`web/options.js`) covers the expiry calendar with triple/quadruple witching dates highlighted, option pricing and the volatility smile, a Layman/Professional switch, a model priced from the stock's history or real listed option quotes when stored (for the liquid names), leveraged liquidation levels with a path fan, open interest and gamma by strike, and recent crypto perpetual liquidations. Near a company's results, Summary and Latest quarter show what Kalshi and Polymarket expect for the next quarter (beating earnings, revenue, guidance, results date).
- **Watchlist** (`web/watchlist.html`, `web/watchlist.js`): the companies you starred. At the top, what changed since your last visit: new filings and accounts, a move of 5% or more in a day or 10% since the last visit, a lens score that moved 10 points or more, and new warnings. Then each company's price changes, the change since you added it, its lens scores and your note, and their recent filings. Every page's Watchlist tab shows how many items are new (`web/ui.js` loads `watchlist.js` for it). It all stays in the browser: nothing about a watchlist reaches a server.
- **Rankings** (`web/rankings.html`): every company ranked by lens or by measure. Its Performance tab shows which factors, sectors and industries have been doing well.
- **Recent IPOs** (`web/ipos.html`): companies that first traded in the past three years and still have a research sheet: listing date, first-day close and open-to-close move, price now, return since the first close, last year's return, market value and sector, filterable by period and sector and sortable on any column. `scripts/build_ipos.py` writes `stock-data/ipos.json` from the same extracted data as the company pages.
- **Arbitrage** (`web/arbitrage.html`): 98 companies listed in New York and abroad (ADRs and their home shares, New York and Toronto, dual listings), plus crypto listings of US stocks: stock perpetuals on Hyperliquid, xStocks tokens on Bybit, Gate, KuCoin and MEXC, OKX tokenized stocks, and Binance bStocks. For each, how far the US share sits from the other listing in dollars, against its usual gap, with about two years of history; crypto rows also show each venue's order-book depth within 1% and estimated slippage on a $10,000 order. Cross-listed prices come from Yahoo (`stockapp/crosslist.py`, `raw/yahoo-crosslist/`); crypto prices and order-book snapshots from the venues' public APIs (`stockapp/crypto_stocks.py`, `raw/crypto-stocks/`); Coinbase is checked and currently lists no tokenized stocks. The US side is checked day by day against Sharadar; `scripts/build_arbitrage.py` drops or flags any pair that fails its checks and says why. Congressional trading comes from the House and Senate share disclosures, stored under `raw/congress-trades/` (`stockapp/congress.py`) and added to each company's page data and the home's feeds by `scripts/build_congress.py`.
- **Portfolio risk** (`web/risk.html`): paste or drop in a portfolio (CSV, text or a broker's Excel export) and get a full risk breakdown. That covers volatility, VaR, factor exposures, holdings that move together, crash correlations, stress episodes, drawdown and liquidity. All the maths runs in the browser (`web/risk-math.js`), so a portfolio never reaches the server.

The pages are static. Their data is JSON built on your machine from Sharadar, Yahoo, the crypto venues' public APIs and Kenneth French's factor library, then uploaded to Cloudflare. Nothing refreshes on its own.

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
make ingest-free                    # just Yahoo and French, then push
make ingest-options                 # listed option quotes for the liquid names (Yahoo, free), then push
make ingest-perps                   # OKX and Hyperliquid stock perpetuals and recent liquidations (free), then push
make ingest-predictions             # Kalshi and Polymarket expectations for the next quarterly results (free), then push
make ingest-congress                # House and Senate share disclosures (free), then push
SEC_CONTACT=you@example.com make ingest-bonds   # bonds from the SEC (about 1.4 GB the first time, then small, with about 500 MB more each new quarter), then push
```

The bucket is shared with the trading project. This app also stores `raw/sec-nport/` there. Both write `raw/sharadar/`, `raw/yahoo-risk-funds/` and `raw/french-factors/`, and each fetch makes a new folder named by its time, so neither ever overwrites the other. `make pull` brings down whatever either has stored, and the builders use the newest whole-market folder of each table. Nothing is deleted on either side.

Sharadar is fetched the trading project's way (its `feeds/sharadar.py` and `scripts/fetch_sharadar_all.py`, ported to `stockapp/sharadar.py`). Each table is asked for whole, one zip. If Sharadar refuses that, the fetch falls back to pages of 30 tickers from 2003 on (`sep-001-p01.csv` and so on), which takes hours. TICKERS is always fetched whole. Each snapshot also gets `requests.json` (what was asked, and how) and `fetch-log.jsonl` (one line per request). A paged snapshot counts as the whole market only when its `requests.json` gives `names` as a count. The trading project's S&P 500-only snapshots list their names, so the builders and `make pull` skip them. `--tables SEP,DAILY` fetches only some tables, and the builders take each table from the newest snapshot that has it.

**Daily prices.** `make ingest-daily` (`fetch.py sharadar --daily`) fetches TICKERS whole, plus every SEP and DAILY row from a week before the newest stored data. Those land as `sep-delta-p01.csv` and `daily-delta-p01.csv` in a new snapshot, whose `requests.json` gives each table's start under `since`. It doesn't re-download the history. The builders read the newest full snapshot, then each daily fetch after it in order, and the newest copy of a day wins. A split or dividend changes every earlier `close` and `closeadj` in Sharadar, so older rows are rescaled to the newer copy's adjustment. That happens only when the ratio between the two copies is the same on every day both hold, and the one-week overlap is there to check it. A ratio that changes from day to day is Sharadar correcting single prices, so the newer copy replaces just those days. A daily fetch that would leave a gap is left out, with a warning. The monthly full fetch (`make ingest`) starts a new base and brings SF1 and EVENTS. GitHub Actions runs the daily fetch Tue–Sat at 10:00 UTC (`.github/workflows/refresh.yml`).

**Bonds.** `make ingest-bonds` (`fetch.py bonds`) covers every company at once, from two free SEC sources. Form N-PORT lists every bond US funds hold, with coupon, maturity, value and conversion terms. It comes out quarterly, so prices are three to eight months old. Form FWP holds the companies' own term sheets, filed the day a bond is sold, with the exact amount. Each run stores only what isn't stored yet. The SEC refuses automated requests without a contact, so `SEC_CONTACT` must hold an email address. It goes to www.sec.gov and is never stored. `extract.py bonds` turns the files into one row per bond (`stockapp/bonds.py` says how bonds are matched to companies). GitHub Actions runs the fetch on Mondays if the repository has a `SEC_CONTACT` secret. Without any bond data the site still builds, and the bond list is left out.

What it misses: bank loans, bonds no US fund holds, older amounts sold (term sheets go back a year from the first fetch), and the amounts of convertibles sold privately, which have no term sheet.

Already hold the Sharadar zips (`tickers.zip sf1.zip sep.zip daily.zip events.zip` in one folder)? `python scripts/fetch.py sharadar --import <folder>` stores them without downloading. On the same disk it hard-links them.

## Where things are

| Path | What |
|---|---|
| `web/` | The pages, served as they are (`_headers` sets Cloudflare's caching) |
| `stockapp/` | Paths and the raw store (`__init__.py`), plus one module per source: `sharadar.py`, `yahoo.py`, `crosslist.py`, `crypto_stocks.py`, `options.py` (listed option chains), `crypto_perps.py` (OKX and Hyperliquid stock perpetuals), `predictions.py` (Kalshi and Polymarket next-results markets), `congress.py` (House and Senate share disclosures), `french.py`, `nport.py` (the SEC's bond data; `bonds.py` reads it) |
| `scripts/fetch.py` | Fetches into `data/raw/<source>/<UTC time>/`. Raw files are written once, made read-only and listed in `manifest.json` with a hash |
| `scripts/extract.py` | Cuts the newest Sharadar snapshot of each table (a zip or pages) down to listed companies and the years the pages use, written to `data/derived/stock-lookup/*.parquet`. Also `bonds.parquet`, one row per bond |
| `scripts/build_stock_pages.py` | One JSON file per company plus rankings and an index, written to `data/derived/stock-lookup/site/` (served as `stock-data/`) |
| `scripts/build_options.py` | Option quotes and crypto perpetuals bundled by first letter for the Options screen (`stock-data/options/`) |
| `scripts/build_congress.py` | Congressional trades from House and Senate disclosures: `cong` in each company's page data, plus the home's latest-trades and most-bought feeds |
| `scripts/build_dark.py` | Dark pools and off-exchange trading from FINRA's daily TRF volume and the daily bars: `dark` in each company's page data, plus the home's market share and most off-exchange feed |
| `scripts/build_predictions.py` | Kalshi and Polymarket expectations for each company's next quarterly results, added to each company's page data (`pred`) |
| `scripts/build_ipos.py` | Recent listings for the IPOs page: first trading day, first-day move, return since the first close, latest year's return, market value and sector, written to `ipos.json` in the same folder. Run it after `build_stock_pages.py` |
| `scripts/build_performance.py` | Returns of factor baskets, sectors and industries over the past year, written to `performance.json` in the same folder. Run it after `build_stock_pages.py`, which replaces that folder |
| `scripts/build_debt.py` | Each company's bonds, filings that report financing, debt by quarter and other listed share classes for each company, written to `debt/` in the same folder. Run it after `build_stock_pages.py` too |
| `scripts/build_risk_data.py` | Daily returns per stock, fund and coin, plus the factor series, written to `data/derived/risk-page/site/` (served as `risk-data/`) |
| `scripts/serve.sh` | Lays out `dist/` the way the website does and serves it |
| `scripts/sync_s3.sh` | `pull` or `push` the raw folders the app reads, to or from the shared bucket |
| `scripts/deploy_cloudflare.sh` | The pages and both data sets to Cloudflare (a Worker serving static files) as one deployment; `--staging` to the staging Worker |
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

To use your own domain, open the project in the Cloudflare dashboard (Workers & Pages > stock-app > Settings > Domains & Routes) and add it. A domain already on Cloudflare is set up in one click; for one elsewhere, Cloudflare tells you the CNAME record to add. To make it private, put Cloudflare Access (Zero Trust, free for up to 50 people) in front of it with an email login.

**Redirect.** The app's earlier address now only redirects: each old link goes to the same page on Cloudflare. The server holds no copy of the app. If the Cloudflare address changes (a new domain, a renamed subdomain), set `cloudflare_url` in `settings.toml` and run `REDIRECT_SERVER=user@host make redirect` (the trading server's ssh address, kept out of git). It uses a 302, not a 301, so browsers don't keep the old target forever.

## Refreshing

1. `make ingest-daily` and `make ingest-free` for the newest prices, `make ingest` once a month for a full snapshot (accounts and filings too). On another machine, `make pull` instead. Option quotes and crypto perpetuals are fetched after the US close by the Fetch option quotes workflow (`.github/workflows/options.yml`, Mon-Fri 22:30 UTC); the next refresh builds them.
2. `make data`
3. `make cloudflare`

## A new machine

Clone the repo, run `make setup`, `aws configure` and `npx wrangler login`, then `make pull`, `make data` and `make cloudflare`. The building is done on that machine; Cloudflare only serves the files.

The builders always read the newest dated folder of each source, so an older fetch stays as it was. Delete old folders under `data/raw/` by hand when you no longer want them.

## Figures, briefly

Accounts are as first reported (Sharadar's ARQ/ART/ARY rows), never restated. Amounts stay in the company's reporting currency, and anything compared with market value is converted to dollars first. A figure that can't be worked out shows as a dash, never as zero. A company's industry comparison group is every company in the industry worth at least $100M, provided there are at least 12 of them. None of this is advice.
