# stock-app

A website for reading about US companies and portfolios: **Market Overview** (the home, `web/index.html`: the market, a screener,
a watchlist and companies side by side), **Research** (a research sheet per company, `web/company.html`, with profile, analysts,
dividends, valuation models, technicals, seasonality, news, transcripts, fund holders, institutions, options and other screens), **Watchlist**
(`web/watchlist.html`: what changed, local alert rules and browser notifications checked when the page is opened, an optional
live check of the price and day-move alerts every minute while the page is open — this browser only, off by default, on the
deployed site only — an `.ics`
calendar export, and a local Sync & backup code/file with no server), **Rankings** (every company
by lens or measure, the Funds & ETFs screen and the upcoming-events Calendar), **Markets** (`web/markets.html`: sector and
industry heat maps, movers, factor performance and breadth), **Bonds** (`web/bonds.html`: when listed
companies' bonds fall due, with a screener, issuer summaries and a yield calculator, from the SEC bond records) and **Shipping** (`web/shipping.html`: daily ship
transit and cargo-volume traffic through the Strait of Hormuz and other maritime chokepoints, from IMF PortWatch), **Terminal** (`web/signalforge.html`: a research
workspace over the same stored data, source in `signalforge/`, built flat into `web/` with `make signalforge`), **Recent
IPOs** (companies that first traded in the past three years, `web/ipos.html`), **Liquidation heatmap** (`web/heatmap.html`), **Gamma squeeze** (`web/gamma.html`), **Arbitrage** (companies listed in New York and abroad, plus crypto listings of US stocks, `web/arbitrage.html`), **Portfolio risk** (a full risk breakdown plus a local **Holdings & P&L** transaction ledger, both worked out in the browser, so a portfolio never reaches a
server), and **Data** (each source's freshness and the refresh runs). There is also a JSON API at `/api/v1`. The owner moved it
out of the trading repo on 2026-12-23 to make it a self-contained project. It describes companies and portfolios. It is not a
trading signal, and the trading project's studies never read it. `README.md` covers setup and every command; this file covers
what an agent must know before changing anything.

## Where it runs

- **Cloudflare only.** It is a Worker named `stock-app` (`settings.toml` `cloudflare_project`) that serves `web/` and the built
  data as static files, at https://stock-app.tmp-r-9-u-y0.workers.dev. `cloudflare/worker.js` is its only code: it asks for a
  password on the Data page and `status.json` (the Worker secret `DATA_PASSWORD`), and it answers the API (`cloudflare/api.js`),
  including the intraday quote route (`cloudflare/intraday.js`, which calls Yahoo's public chart endpoint from the Worker and
  caches the answer for 60 seconds). `make cloudflare` deploys the pages from git HEAD (commit first) together with
  `data/derived/`, as one version. The intraday route runs on Cloudflare only; local `scripts/serve.sh` serves static files
  without `/api`, so the Price screen shows its fallback there.
- **Nobody pushes to main** (owner, 2026-12-23): push a branch and open a pull request (`gh pr create`); the owner merges it.
  `.githooks/pre-push` refuses a push to main (turned on by `make setup`); never get round it. GitHub can't enforce it on this
  private repo without GitHub Pro.
- **Pushes go to staging; main goes live by hand** (owner, 2026-12-23). A push to the branch `staging` deploys that commit to the
  Worker `stock-app-staging` (https://stock-app-staging.tmp-r-9-u-y0.workers.dev, the same as the live site, Data page password
  included) with the live data (`.github/workflows/staging.yml`; any older commit: Actions > Deploy staging with its hash, or
  `make staging REF=<commit>`). A push to main deploys nothing: the live site changes only when the owner runs Actions > Deploy pages
  (`.github/workflows/deploy.yml`: tests, then main's pages with the data the site already serves, which `scripts/live_data.py`
  downloads from the site and checks against the list each deploy stores on S3, `stock-app/status/site-files.txt.gz`) or asks for
  `make cloudflare`. Each live deploy stores its commit (`stock-app/status/live-commit.txt`), and the refresh redeploys that commit's
  pages with the new data, never main's newest. A change to how data is built (`scripts/`, `stockapp/`) shows at the next refresh.
- **The app's earlier address** on the trading server only redirects here (302, made by `make redirect`, which reaches
  the server given in the environment variable `REDIRECT_SERVER`, user@host, kept out of git). The server holds no copy.
  When the Cloudflare address changes, set `cloudflare_url` in `settings.toml` and run `REDIRECT_SERVER=... make redirect`.
  The trading repo's home page links to the site and to its Data page (`pages/site/site.toml` there).
- **The refresh job** is `.github/workflows/refresh.yml`, on GitHub Actions:
  - Mondays: Yahoo, French, fund facts (Yahoo) and the SEC's bonds when `SEC_CONTACT` is set.
  - Tuesday to Saturday: Sharadar's daily prices.
  - The 2nd of each month: a full Sharadar snapshot.
  - Mon-Fri 22:30 UTC (separate workflow `.github/workflows/options.yml`): listed option quotes, crypto stock perpetuals, stock perpetuals on all crypto venues and Yahoo float shares, stored on S3; the next refresh builds them into the Options, Liquidation heatmap and Gamma squeeze pages.
  - The 10th of each month: the SEC's Form 13F data sets not stored yet (`.github/workflows/sec-13f.yml`), about 100 MB each,
    kept on S3 for the next refresh to build into the Institutions screen.
  - Analyst estimates (`.github/workflows/yahoo-estimates.yml`, Mon/Thu 05:30 UTC), company news (`.github/workflows/yahoo-news.yml`,
    weekday mornings), company profiles (`.github/workflows/yahoo-profile.yml`, Sundays 06:00 UTC), US economy series
    (`.github/workflows/fred-economy.yml`, Saturdays 05:00 UTC) and earnings-call transcript links
    (`.github/workflows/fool-transcripts.yml`, Mondays 05:00 UTC) are fetched separately and stored on S3, so they don't slow the
    main refresh; the next refresh builds them into the pages.
  - By hand: Actions > Refresh data.
  Each run pulls from S3, ingests, tests, builds, deploys, and records its result in the run log (`scripts/runs.sh`). A failed
  run leaves the site as it was. A run takes about 17 minutes, 11 of them the build. The runner has 7.7 GB of memory, so keep
  the build under that.

## Data

- **Shared with the trading project.** Raw data lives in its S3 bucket (`settings.toml` `bucket`), in the same layout:
  `raw/sharadar/`, `raw/yahoo-risk-funds/`, `raw/french-factors/`, and this app's own `raw/sec-nport/` (bonds and fund holders),
  `raw/sec-13f/` (institutional holdings), `raw/sec-8k/`, `raw/sec-form4/` (insider trading), `raw/finra-short/` (short selling,
  short volume and dark-pool/off-exchange volume), `raw/yahoo-crosslist/` (the Arbitrage page's prices), `raw/crypto-stocks/`,
  `raw/yahoo-options/` (listed option quotes), `raw/crypto-perps/` (stock perpetuals and recent liquidations, a supporting check), `raw/liquidation-heatmap/`
  (stock perpetuals on eight crypto venues and Yahoo float shares), `raw/prediction-markets/`
  (Kalshi and Polymarket next-results markets), `raw/congress-trades/` (House and Senate share disclosures), `raw/yahoo-estimates/`
  (analyst estimates, ratings, price targets and next event dates), `raw/yahoo-news/` (company headlines), `raw/yahoo-profile/`
  (company profiles, people and governance), `raw/yahoo-funds/` (fund facts for the Funds & ETFs screen), `raw/fred/` (US economy
  series from the St. Louis Fed's free CSV downloads, for the Economy tab on Rankings), `raw/chokepoints/` (daily ship transits
  and cargo volume through major maritime chokepoints from IMF PortWatch, for the Shipping page) and `raw/transcripts/` (earnings-call
  transcript links from public Motley Fool quote pages, for the Research Transcripts screen). Each fetch is a new `<UTC time>/`
  folder, written once. Never overwrite, rename or delete a raw file, here or on S3. The trading repo reads the other shared folders;
  it never reads `raw/fred/`, `raw/chokepoints/` or `raw/transcripts/`.
- **Ingest is its own step,** kept apart from the build: `make ingest`, `make ingest-daily`, `make ingest-free`, `make ingest-bonds`,
  `make ingest-8k`, `make ingest-form4`, `make ingest-short`, `make ingest-congress`, `make ingest-13f`, `make ingest-estimates`,
  `make ingest-news`, `make ingest-profile`, `make ingest-fundsmeta`, `make ingest-economy`, `make ingest-transcripts`,
  `make ingest-chokepoints`, `make ingest-options`, `make ingest-perps`, `make ingest-heatmap` and `make ingest-predictions` fetch into `data/raw/` and then push to S3.
  `make data` builds `data/derived/`, which can always be rebuilt.
- **`make pull` downloads only what the build reads.** `scripts/pick_raw.py` chooses it by the builders' own rule
  (`stockapp.sharadar_parts`, `stockapp.newest`). If you change how Sharadar snapshots or daily fetches are named or chained,
  change `pick_raw.py` in the same commit, or the runner won't download the new files. `pull --all` downloads everything;
  `pull --prune` is only for the runner.
- **Bonds and fund holders** come from the SEC (`stockapp/nport.py` fetches; `stockapp/bonds.py` and `stockapp/fundholders.py`
  read). The fetch needs `SEC_CONTACT`, an email address the owner supplies. It goes to www.sec.gov only: never write it down,
  log it or send it elsewhere.
- **Institutional holdings** come from the SEC's Form 13F data sets (`stockapp/thirteenf.py` fetches and reads, `scripts/build_13f.py`
  writes `inst`). The newest two data sets are kept for quarter-on-quarter changes; `INFOTABLE` is streamed in PyArrow blocks.
  Only long share positions whose CUSIP matches a listed company are counted; options, principal amounts and other securities are
  left out, and each manager's latest restatement or original plus later new-holdings amendments counts for a period.
- **Yahoo sources** (funds, cross-listed prices, estimates, news, profiles, fund facts) use `yfinance`, which is unofficial and can
  break; each stores a compact gzipped snapshot in its own `raw/yahoo-*/` folder. Pages degrade to dashes or empty states when a
  snapshot is absent. Analyst estimates are consensus figures, calendar dates can change (estimated earnings dates are flagged),
  news keeps headlines/publishers/times/links only, fund facts are Yahoo's latest reported profile data.
- **Intraday quotes are live, not stored.** `GET /api/v1/intraday/{ticker}` (alias `/quote/{ticker}`) resolves the ticker
  through the site index and aliases (BRK.B becomes Yahoo's BRK-B), fetches one day of 5-minute bars from Yahoo's public chart
  endpoint in the Worker and caches the compact answer for 60 seconds in Cloudflare's cache (`cloudflare/intraday.js`). No key,
  no secret, no S3 or `data/raw/` folder, no workflow and no file per company. Yahoo's endpoint is unofficial and may delay,
  omit or rate-limit quotes; errors come back as clean 502/404 JSON and the Price screen's optional Intraday box (loaded only on
  request, `web/intraday.js`) shows a plain fallback.
- **Earnings-call transcript links** come from public Motley Fool quote pages (`stockapp/transcripts.py`): one compact gzipped
  snapshot in `raw/transcripts/<UTC time>/` keeps only the date (from the link), title and https link per company, newest first,
  at most 8; the article page and transcript text are never fetched or stored. `scripts/build_transcripts.py` adds `tr` to each
  company JSON; without a snapshot it is left out and the Transcripts screen says no transcripts are on file. Coverage is partial
  and the publisher's page layout can change; a polite User-Agent, five requests at a time, retries and partial results.
- **The app's own data (no key):** Shipping traffic comes from IMF PortWatch's public ArcGIS feed (`stockapp/chokepoints.py`, `raw/chokepoints/`); the daily refresh fetches it and `scripts/build_chokepoints.py` writes `chokepoints.json`. The Bonds page's market-wide maturity wall (`scripts/build_bond_expiries.py`, `stock-data/bond-expiries.json`) is built from the same SEC bond records as each company's Debt screen. Both pages show what is stored and say so plainly when nothing is.
- **US economy series** come from the St. Louis Fed's public CSV downloads (`fredgraph.csv`, free, no key): Treasury yields
  across the curve, curve and credit spreads, the fed funds rate, consumer prices, unemployment, payrolls, real GDP, industrial
  production, the VIX and WTI crude oil. `stockapp/economy.py` stores one compact gzipped snapshot in `raw/fred/<UTC time>/`,
  written once with a manifest; missing values are skipped, failures retried and partial snapshots kept. `scripts/build_economy.py`
  writes `economy.json` with the latest curve, one month and one year earlier, each indicator's latest reading and prior, and
  rounded chart histories; without a snapshot the file is left out and the Economy tab shows an empty state. The page names no
  source; the Data page lists the source.
- **Sharadar is paid, and the owner buys it monthly.** The key is `NASDAQ_DATA_LINK_API_KEY`. It is read from the environment
  and never written down. Accounts are as first reported (ARQ/ART/ARY rows), never restated.
- **Cloudflare's free plan serves at most 20,000 files a site; about 12,100 are used.** Each company has two files (its page and its
  price chart); the risk page's 6,300 price files go out in 1,024 bundles (`scripts/build_risk_data.py` `shard`, read by
  `web/risk-run.js` `file`). Never add another file per company or per asset: bundle it the same way. The deploy warns past 18,000.
- **A figure that can't be worked out is null and shows as a dash, never as zero.**

## Secrets and keys

- **GitHub Actions secrets:** `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`,
  `NASDAQ_DATA_LINK_API_KEY`, `SEC_CONTACT`.
- **The AWS key belongs to the IAM user `stock-app-refresh`.** Its policy is `.github/aws-policy.json`: list, read and add the
  app's raw folders (including `raw/sec-13f/`, `raw/yahoo-estimates/`, `raw/yahoo-news/`, `raw/yahoo-profile/`,
  `raw/yahoo-funds/`, `raw/fred/`, `raw/chokepoints/` and `raw/transcripts/`) and `stock-app/status/`, and nothing else, with no delete. Widen it
  only on the owner's word, and keep the file and AWS the same. In AWS it is the managed policy `stock-app-refresh-raw-and-run-log`
  attached to the user (2026-12-24: the folder list outgrew the 2,048-byte limit on a user's inline policies; a managed policy
  allows 6,144). To apply the file: `aws iam create-policy-version --policy-arn arn:aws:iam::264663828013:policy/stock-app-refresh-raw-and-run-log
  --policy-document file://.github/aws-policy.json --set-as-default` (AWS keeps at most five versions: delete the oldest first).
- **Never put a key in git, a log or a message.** Pass it straight from the environment into `gh secret set` or
  `wrangler secret put`.

## Working here

- **Pull every related repo before working, and again before a change that spans repos:** `/Users/brank/trading/scripts/pull_repos.sh`.
  It only fast-forwards, and it reports any repo it couldn't update.
- **Local portfolio tracking is in scope now** (owner, 2026-12-24): the **Holdings & P&L** tab on Portfolio risk keeps a
  transaction ledger per tracked portfolio in the browser (`localStorage` key `risk-ledger`; pure sums in `web/ledger.js`,
  tests in `tests/test_portfolio_ledger.py`), with first-in first-out lots, fees, cash dividends and CSV import/export. This
  reverses the earlier decision that portfolio monitoring stays in the trading project, for local tracking only: still no
  server, no accounts and no execution recommendations.
- **Never fake data** (owner, 2026-12-24): never invent, alter or mock figures, prices, dates, rows or results and present them as
  real. Tests and previews may use clearly labelled sample fixtures, but never show them as the site's data or describe a mock
  preview as real. If real data isn't built, say so and show the empty state or a dash.
- **Other sessions often edit this repo at the same time.** Stage only your own paths (`git add <paths>`, never `-A` or `.`).
  Leave other people's edits alone, and say so if one looks wrong.
- **End commit messages with** `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Run `make test` before committing.
  It needs Node: the risk maths runs in node against numpy and scipy, and broker imports run against `tests/brokers/`.
- **A change to the pages isn't done until it is on staging** (`git push -f origin HEAD:staging`) and checked there; tell the owner,
  who puts it live. Data changes show at the next refresh. Don't deploy the live site without the owner's word.
- **Write for the owner:** plain words and no unexplained shorthand. Each chart gets one short line saying what it asks and
  how to read it, and no more (owner, 2026-12-23). The site stays public, apart from the Data page. The Intraday box never
  names its data source; its chart line says 5-minute bars in New York time may be delayed and include pre/post market when
  available.
