# Stock app

Three pages for reading about US companies and portfolios:

- **Lookup** (`web/index.html`): a research sheet on any US-listed company, laid out like a terminal. It covers fundamentals, six lenses (value, quality, growth, momentum, stability, payout) now and a quarter ago, peers, Piotroski checks and 8-K events.
- **Rankings** (`web/rankings.html`): every company ranked by lens or by measure.
- **Portfolio risk** (`web/risk.html`): paste or drop in a portfolio (CSV, text or a broker's Excel export) and get a full risk breakdown. That covers volatility, VaR, factor exposures, holdings that move together, crash correlations, stress episodes, drawdown and liquidity. All the maths runs in the browser (`web/risk-math.js`), so a portfolio never reaches the server.

The pages are static. Their data is JSON built on your machine from Sharadar, Yahoo and Kenneth French's factor library, then copied to the server. Nothing refreshes on its own.

## What you need

| | Notes |
|---|---|
| Python 3.11+ | Tested on 3.13. `make setup` builds `.venv` from `requirements.txt` |
| Node 18+ | Only for the tests (`tests/test_risk_math.py` runs `risk-math.js` in node) |
| Disk | About 2.3 GB for the raw Sharadar zips and 0.7 GB for what is built from them. Each new fetch adds another dated copy |
| Memory | The company build has been run on a 16 GB Mac |
| **Sharadar API key** (paid, monthly) | Company data comes from Sharadar's US bundle (tables TICKERS, SF1, SEP, DAILY, EVENTS), bought at sharadar.com (about $69 a month) or through Nasdaq Data Link. Export the key in the shell as `SHARADAR_API_KEY`. It is never written to disk. Without a key the app still runs on data already fetched; it just can't refresh |
| AWS CLI and a key for the bucket | The raw data is shared through the S3 bucket in `settings.toml`, the trading project's, in the same layout. The key needs list, read and add (`aws configure`) |
| A Cloudflare account (for the website) | Free. `npx wrangler login` once; Node provides `npx` |
| A server (optional) | Only for the second copy on your own box: any Ubuntu/Debian machine you can `ssh` into as root, ports 80 and 443 open. `server/setup.sh` installs Caddy, which gets the HTTPS certificate itself |

The free sources need no account. Yahoo Finance is reached through `yfinance`, which is unofficial and can break when Yahoo changes. Kenneth French's factors come from Dartmouth and are updated monthly, a few weeks behind.

## Run it locally

```sh
make setup                          # Python environment
make pull                           # the raw data already on S3 (about 2.2 GB the first time)
make data                           # extract and build both data sets into data/derived/ (about 4 minutes)
make serve                          # http://localhost:8800/
make test
```

## Get the data (ingest)

Ingesting is its own step, apart from building. It fetches into `data/raw/<source>/<UTC time>/` and stores the new folders on S3:

```sh
export SHARADAR_API_KEY=...         # your key, this shell only
make ingest                         # Sharadar (a few GB, slow) + Yahoo funds + French factors, then push to S3
make ingest-free                    # just Yahoo and French, then push
```

The bucket is shared with the trading project. Both write `raw/sharadar/`, `raw/yahoo-risk-funds/` and `raw/french-factors/`, and each fetch makes a new folder named by its time, so neither ever overwrites the other. `make pull` brings down whatever either has stored, and the builders use the newest folder of each table. Nothing is deleted on either side.

Already hold the Sharadar zips (`tickers.zip sf1.zip sep.zip daily.zip events.zip` in one folder)? `python scripts/fetch.py sharadar --import <folder>` stores them without downloading. On the same disk it hard-links them.

## Where things are

| Path | What |
|---|---|
| `web/` | The pages, served as they are (`_headers` sets Cloudflare's caching) |
| `stockapp/` | Paths and the raw store (`__init__.py`), plus one module per source: `sharadar.py`, `yahoo.py`, `french.py` |
| `scripts/fetch.py` | Fetches into `data/raw/<source>/<UTC time>/`. Raw files are written once, made read-only and listed in `manifest.json` with a hash |
| `scripts/extract.py` | Cuts the newest Sharadar zips down to listed companies and the years the pages use, written to `data/derived/stock-lookup/*.parquet` |
| `scripts/build_stock_pages.py` | One JSON file per company plus rankings and an index, written to `data/derived/stock-lookup/site/` (served as `stock-data/`) |
| `scripts/build_risk_data.py` | Daily returns per stock, fund and coin, plus the factor series, written to `data/derived/risk-page/site/` (served as `risk-data/`) |
| `scripts/serve.sh` | Lays out `dist/` the way the server does and serves it |
| `scripts/sync_s3.sh` | `pull` or `push` the raw folders the app reads, to or from the shared bucket |
| `scripts/deploy_cloudflare.sh` | The pages and both data sets to Cloudflare (a Worker serving static files) as one deployment |
| `scripts/deploy.sh` | Copies the pages (from git HEAD) or a data set to the server |
| `server/setup.sh` | Runs on the server: Caddy routes, optional password, and the switch to the new version |
| `settings.toml` | The bucket, the Cloudflare project, and the server with its host name and path |

`data/` and `dist/` are git-ignored. Everything in `data/derived/` can be rebuilt from `data/raw/`. Set `STOCK_APP_DATA` to keep data somewhere else.

## Put it online

It can go to two places, each deployed separately.

**Cloudflare: the website.** The pages and both data sets go up as one deployment to a Cloudflare Worker that only serves static files, now https://stock-app.tmp-r-9-u-y0.workers.dev/. Cloudflare's current wrangler hands new Pages sites to Workers this way; the free limits are the same. Cloudflare uploads only the files that changed and switches over in one step, and each version is labelled with its commit, so you can roll back in the dashboard. No server is involved. Pages open without `.html` (`/rankings`, `/risk`); the old names redirect.

```sh
npx wrangler login     # once, in a browser
make cloudflare        # pages from git HEAD (commit first) + data/derived; checks the free plan's 20,000-file and 25 MiB limits
```

To use your own domain, open the project in the Cloudflare dashboard (Workers & Pages > stock-app > Settings > Domains & Routes) and add it. A domain already on Cloudflare is set up in one click; for one elsewhere, Cloudflare tells you the CNAME record to add. To make it private, put Cloudflare Access (Zero Trust, free for up to 50 people) in front of it with an email login.

**Your own server: the second copy.**

```sh
make deploy        # pages from git HEAD, so commit first
make deploy-data   # stock-data and risk-data; refuses a partial build (fewer than 4,000 files)
```

This copy is served at `https://<host><base>/`, by default `https://165-227-215-72.sslip.io/stocks/`. Each data set is switched over in one step, so readers never see a mix of old and new files.

The password is **off** unless you deploy with `PASSWORD=on make deploy`. The first run with it on makes a password and leaves it in `/root/stocks-app-password.txt` on the server, for you to read once and delete. The sign-in name is `owner`.

On a fresh server, `setup.sh` writes the Caddyfile for `host`. On a server whose Caddyfile already serves something else, it only adds this app's routes through `import /etc/caddy/apps/*.caddy`. If it can't place that line, it says where to add it and changes nothing.

## Refreshing

1. `make ingest`, or `make ingest-free` when there's no new Sharadar data. On another machine, `make pull` instead.
2. `make data`
3. `make cloudflare` and/or `make deploy-data`

## A new machine

Clone the repo, run `make setup`, `aws configure` and `npx wrangler login`, then `make pull`, `make data` and `make cloudflare`. The building is done on that machine; Cloudflare only serves the files.

The builders always read the newest dated folder of each source, so an older fetch stays as it was. Delete old folders under `data/raw/` by hand when you no longer want them.

## Figures, briefly

Accounts are as first reported (Sharadar's ARQ/ART/ARY rows), never restated. Amounts stay in the company's reporting currency, and anything compared with market value is converted to dollars first. A figure that can't be worked out shows as a dash, never as zero. A company's industry comparison group is every company in the industry worth at least $100M, provided there are at least 12 of them. None of this is advice.
