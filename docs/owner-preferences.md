# The owner's preferences and decisions

What the owner has asked for, chosen or rejected, by area, with the date and (in quotes) the owner's own words where they
help. Use it to make the choice the owner would make. When a new question isn't covered here, ask the owner: don't guess,
and add the answer here afterwards. All dates are 2026.

## How the owner works with agents

- **Short, direct requests,** often typed fast ("yes, commit, push and deploy"). Read for intent, not spelling.
- **Ask when unsure, briefly, with a recommendation.** The owner picks from 2 to 4 options and usually takes the recommended one.
  Bundle questions; don't ask what the code or a sensible default answers. ("anything you are not sure about you can ask and
  refer to me", 12-23.)
- **Big changes get flagged before they happen** ("if there is anything that is a big change let me know", 12-23).
- **Done means deployed and checked live.** The usual cycle is build → "commit, push and deploy" → "check the live site once
  it's deployed". Report what was checked, plainly.
- **Cost-aware:** asks what a change costs or risks before committing to it ("i would be ok with pulling all of the data just
  prefer to know if the indexing process makes it more expensive or what other issues that could arise", 12-23). Stay on free
  plans (Cloudflare free, GitHub Actions); Sharadar is the one paid source.
- **Data jobs never hold up a page change** ("i want to make sure any data related jobs do not block UI change", 12-23). A push
  deploys the pages on its own (`deploy.yml`); never put it in the refresh's queue or make it build data.
- **Avoid scope creep, but cover the basics** ("i want to avoid scope creep but i do want the basics", 12-23, on bonds and share
  classes).
- **Keep everything up to date across repos:** pull every related repo before working ("i want to make sure it's pulling the
  latest from all repos", 12-23).
- **Visibility:** wants big work logged on the Central Ops board (a separate project) with links.
- **Privacy:** keep the server's address, keys and personal details out of git, docs and logs (12-23: had the old server
  address removed from the README, CLAUDE.md, both repos' settings and the trading repo's files).

## Writing and the look of the pages

- **Plain words, no unexplained shorthand.** **One short line per chart** saying what it asks and how to read it (confirmed
  12-23: "one short line per chart is fine"); no more than that.
- **Less text.** 12-23: "cut down the explanatory text" on every page (risk, lookup, rankings, data); removed the lookup intro,
  the "What this page doesn't have" list, the "What it can't tell you" section, the methods tab's data table, source column and
  dates.
- **"Make it look less AI generated in terms of text"** (12-23). No filler, no hedging boilerplate, no marketing tone.
- **No disclaimers:** removed the disclaimer and the "not investment advice" footer (12-23).
- **Don't name data sources on the pages** ("remove the explanation of the source of data (sharadar)", "just take sharadar out
  of the risk page table", 12-23). Sources belong on the private Data page.
- **Terminal-like navigation:** "refer to equity research reports and also terminals like bloomberg or godel" (12-18); screen
  codes, keyboard shortcuts, dense tables.
- **Buttons must look like buttons:** "Add to watchlist" and "Compare" looked "like part of the title", so they got their own
  group (12-23).
- **Desktop first; phones are secondary** (12-23). Pages must still work on a phone (nothing cut off or unusable), but
  layout effort goes to the desktop.
- **Names:** the app went Stock app → Ballast ("use Ballast", 12-23) → AlphaBox (12-23). The home is **Market Overview**, the
  company page is **Research** (formerly Lookup), 12-23.

## Company research (the Research page)

- **The original ask (12-18):** "a page where I can lookup a US stock ticker and get a bunch of data on it, especially
  fundamental important finance factors and financial lenses on the stock currently and over the last quarter that would be
  useful for an analyst or family office similar to an equity research report."
- **Easy to dig in:** every lens opens to its measures, workings, history and peer ranking (12-18).
- **The home as its own page** (12-23: "make the default page for research as a separate page"; chose "home at root").
- **Side-by-side comparison** of companies (12-23).
- **Fixed income matters:** "the fixed income debt is pretty important and i want those events and sources available"
  (12-23, using MSTR as the example); wants ordinary public bonds too, and the debt companies like GOOG and META took on;
  other share classes of a ticker, "the basics".
- **Filings in plain words:** 8-K events categorized, including the catch-all "8.01 other events", read from the SEC text with
  **rules only** (no LLM), backfilled one year, run on GitHub Actions (12-23).
- **Watchlist with updates:** "it would be nice to have an easy place to access or get updates on it" → a Watchlist tab with a
  count of what's new (12-23). **No alerts for now** (no email or push; 12-23): the count on the tab is the only notice.
- **Local-first workarounds approved (12-24):** owner asked for practical workarounds for alerts and cross-device use without
  accounts or a server. Approved: per-company alert rules stored in the browser and checked when the Watchlist page is opened,
  browser notifications enabled only by a button click (new alerts only, no background check), an `.ics` calendar export of
  watchlist events for phone reminders, and a manual **Sync & backup** sync code or `.json` backup file to move personal data
  between devices. Still **no accounts, no server, no email or background push**. Alerts stay in an "Alerts triggered" section
  until acknowledged and re-trigger only on new data (later day, crossing again, new filing/event, lens move). Sync covers the
  explicitly listed personal keys (watchlist, notes, screens, recent lookups, seen/alert state, alerts, chart choices, risk
  settings and saved portfolios), not unrelated keys; the sync code is readable, not encrypted.

## Prices and charts

- **Daily price updates** ("i want daily price updates to be built", 12-23).
- **OHLC with volume, like TradingView** ("it would be good to have a chart similar to tradingview or just implement that",
  12-23). Built on TradingView's Lightweight Charts (Apache-2.0, its logo kept).
- **Full history** ("is it possible to grab all of the data?", 12-23): every day Sharadar has, from 1998; ranges up to 5Y and
  All.
- **Candlesticks everywhere a price is drawn, with a line only as an option; the S&P 500 to compare** (12-23).
- **Charts on Rankings too** (12-23).
- **Axis labels must be clean:** month names not bare day numbers, no "0.0000" or "-50.00" (fixed 12-23).

## Portfolio risk

- **"A full risk analysis breakdown that follows the quant standards"** (12-18), from an imported sample portfolio or list of
  assets.
- **Import and export easily** (CSV, text, Excel, drag and drop, brokers' layouts), add a holding, correlation over time
  (12-18).
- **Several portfolios, compared side by side,** including after changes ("i want to ability to compare portfolios if i make
  changes to them", 12-23); an overview first with grouped detail tabs (12-23).
- **Overview is a bird's eye view** ("I want something easier to see birds eye view, for Overview", 12-23): pictures before words. One
  strip of key numbers, the holdings as tiles (size: share of the account, colour: risk for that size), then two small charts.
- **The portfolio never leaves the browser.**
- **Local portfolio tracking in the browser is wanted** (owner, 2026-12-24): a Holdings & P&L ledger on Portfolio risk keeps
  transactions for each tracked portfolio in localStorage, with first-in, first-out cost basis, latest-close profit, CSV
  import/export and a button to fill the portfolio risk box with net shares. This reverses the earlier decision that
  **portfolio monitoring and execution stay in the trading project** (owner, 2026-12-23) for local tracking only: still no
  server, no accounts, and no execution recommendations. The watchlist stays for research, not monitoring.
- **Longer-term direction** (12-19, said of the trading project's stack): exploratory research → risk management → portfolio
  monitoring → execution recommendation → a decision process for a board / humans. The stock app covers research, risk and
  local portfolio tracking; execution stays in the trading project.

## Data

- **Sharadar is the core source; keep buying it monthly** ("the most important is sharadar anyway", "i would continue buying",
  12-23). Fetch it **the trading project's original way** ("the data needs to be sourced using the original method i had in
  /trading", 12-23).
- **Same S3 bucket as the trading project for now, with the ingest jobs kept separate** (12-23).
- **Pull only what the build needs** ("pull only the newest snapshots", 12-23).
- **Raw data is never edited or deleted.**

## Hosting, access and sharing

- **A separate private repo** (github.com/aurtistictrader/stock-app), **fresh history**, self-contained (12-23).
- **Cloudflare only** ("cloudflare only, redirect /stocks/ there", 12-23); the old trading-server address only redirects.
- **The site stays public, except the Data page** (confirmed 12-23: "keep the site public"). The Data page has a simple password and is out of the nav bar (12-23). The browser
  remembers it (12-23: "cache the password for /data").
- **A JSON API that a separate MCP server or other tool can use; no API key for now; a private document describing it**
  ("forgo the api key for now, just build the api and give me a private doc for it", 12-23).
- **No licence, nothing commercial for now** (12-23, confirmed again the same day). If that changes, check Sharadar's licence
  and the bundled libraries' terms first.
- **The refresh runs on GitHub Actions** with its own AWS user, `stock-app-refresh` ("create the dedicated stock-app-refresh
  key", 12-23).

## Market-wide pages

- **Intuitive terminal pages (12-24):** the owner asked for pages like Bloomberg's intuitive ones, naming Hormuz ship movement and
  bond expiries. Shipped as the Bonds page (`web/bonds.html`, upcoming bond maturities by year and company from the existing SEC
  bond records) and the Shipping page (`web/shipping.html`, daily transit and cargo volume through Strait of Hormuz and other
  chokepoints from IMF PortWatch's free feed), with daily ingest, CLI and API endpoints.
- **Still no accounts or server:** the preferred local-first setup stands (12-24); real-time streaming data would need a paid
  licensed feed and is not used.

## Open questions to ask the owner

None open as of 2026-12-23. Add new ones here as they come up, and move each answer into its section once given.
