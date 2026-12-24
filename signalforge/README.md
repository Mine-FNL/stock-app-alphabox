# AlphaBox Terminal

A research workspace over the site's stored company data, served as one static page at `web/signalforge.html`. It has no server, no database and no accounts. Everything it shows comes from the JSON files the site already builds, and personal choices (watchlist, settings, chart drawings, saved backtest settings and lesson progress) stay in this browser.

## Pages

- **Overview**: the S&P 500 return for 1M, 3M, 6M, 1Y or this year, how many companies over $2B are up over a year, the median 1-year return, market signals (recent filings, insider buying, short interest, unusual options activity, heavy off-exchange trading), your watchlist, market leaders, sector returns, recent filings, insider buying, most shorted companies and market-wide options activity when the site has stored it.
- **Screener**: every company in `ranks.json`. Filter by name, sector, market value and preset minimums (cheap and profitable, fast growing, high dividend, strong momentum), sort by any score or measure, export CSV.
- **Charts**: daily price history from `ohlc/<ticker>.json` with 9- and 21-day averages, 20-day volume-weighted average price, 20-day bands (2 standard deviations) and volume. Draw horizontal levels and trendlines; drawings are saved in this browser.
- **Options**: listed option quotes from `options/<letter>.json` for a company: volume, open interest, implied volatility, volume against open interest, estimated premium at the midpoint of the bid and ask, and estimated premium by expiry.
- **Off-exchange**: the share of a company's trading reported off-exchange (dark pools and wholesalers' internalised orders) over 20 and 63 days, the change, the short share, the typical day, its rank among companies and the daily history; plus the market-wide list when stored.
- **Strategy lab**: tests three rules (momentum breakout, pullback in an uptrend, relative strength) on stored daily bars. Signals are checked at a day's close and trades open at the next day's open, with slippage, commissions, stop loss, target, maximum hold and risk-based position sizing. Shows the equity curve, stats, every trade and a per-company breakdown; saved runs stay in this browser.
- **News & ratings**: company headlines with links to the publishers, analyst price targets, consensus, earnings and revenue estimates, rating and target changes, and SEC filings from the company's stored record.
- **Academy**: short lessons and a glossary; progress stays in this browser.
- **Settings**: display choices, a local data export and reset, and where the figures come from.

## Data it reads

All paths are relative to the site root:

| File | Used for |
|---|---|
| `stock-data/index.json` | Prices date, company list, aliases, notable filings, insider buying, most shorted, options activity (`flow`), off-exchange list (`dark`) and totals |
| `stock-data/ranks.json` | Screener rows and lens scores |
| `stock-data/performance.json` | S&P 500 and sector returns on the Overview |
| `stock-data/<ticker>.json` | Company facts, findings, returns, 52-week range, off-exchange history, news, analyst estimates and filings |
| `stock-data/ohlc/<ticker>.json` | Daily bars for Charts and the Strategy lab |
| `stock-data/options/<letter>.json` | Option chains for the Options page |

When a section is not on the site yet, the page shows a dash or an empty state; a missing figure is never shown as zero. Option data is not currently present on the live site, so the Options page says no quotes are on file until the options build stores them. The Off-exchange, News and analyst tabs likewise appear once those snapshots are built into the company files.

## Develop and build

```sh
cd signalforge
npm ci
npm run dev       # http://localhost:3000/signalforge.html, /stock-data proxied to the live site
npm test          # unit tests (Vitest)
npm run check     # TypeScript
npm run build     # builds and publishes flat files into ../web
```

From the repository root, `make signalforge` runs `npm ci`, the tests and the build; `make test-signalforge` runs only the tests.

`npm run build` writes the built files to `dist/public`, then `scripts/publish.mjs` copies them into `web/` as flat files (the site's deploy script flattens `web/` by file name), removes the files it published last time and updates `.published-files.json`. Commit the changed `web/` files with the source.

## How it fits the site

- The page is `web/signalforge.html` with hashed JavaScript, CSS and font files beside it in `web/`. Every page's navigation links to it as **Terminal** (`web/ui.js`).
- The site's deploy script copies `web/` to Cloudflare as static files, so the Terminal deploys with the rest of the site and needs no Worker route or extra service.
- It uses hash routing (`signalforge.html#/screener`), so reloading any page works on static hosting.
- It reads the same stored data as the existing pages, so no new ingest or build step is needed. Data refreshes appear at the next refresh.

## Limits

- Prices and figures are stored, not live. The page does not fetch intraday quotes.
- Daily bars are adjusted for splits, not dividends.
- The Strategy lab fills stops and targets at their price; gaps can make real fills worse. It does not model borrow costs, dividends, taxes or market impact. Past results do not predict future returns.
- Option premium is the bid/ask midpoint (or last trade when there is no two-sided quote) times volume times 100, an estimate. It does not show whether a trade was a buy or a sell.
- Off-exchange data is an aggregate share of trading; it does not identify individual prints, buyers or sellers.
- Nothing here is investment advice.

## Tests

- `npm test`: 22 tests on bar decoding, rank parsing, option contract maths, market-wide flow mapping, ticker lookup, signal building and the backtest (next-open entry, risk sizing, stop-first ordering, commissions, short trades, pullback and relative strength signals, null stats).
- `tests/test_signalforge.py` (run by `make test`): checks the built page, its assets, fonts, manifest and navigation link, and that no server dependencies remain.
- The site's CI workflows run the Terminal's tests beside `make test`.
