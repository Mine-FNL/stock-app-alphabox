# The product: what AlphaBox is and what each page does

## In one paragraph

AlphaBox is a website for reading about US-listed companies and portfolios, built for one owner who trades and researches
markets, at the level an analyst or a family office would expect from an equity research report, laid out like a market
terminal (Bloomberg, Godel). It describes companies and portfolios; it gives no trading signal and no advice. It is static: the
data is built once a day into JSON files and served from Cloudflare, and everything personal (a portfolio, a watchlist, notes)
is worked out and kept in the visitor's own browser. Live at https://stock-app.tmp-r-9-u-y0.workers.dev. The name has been
"Stock app", then "Ballast", and is now "AlphaBox" (`APP` in `web/ui.js`).

## Who it's for and what it should feel like

- **The reader:** the owner first; someone who knows markets but wants plain words, not jargon. Every figure that can't be
  worked out shows as a dash, never as a zero.
- **The feel:** dense and fast like a terminal, but readable like a research report. A summary first, then a screen for each
  topic, and every figure opens to how it is worked out, its history and how every peer ranks.
- **Little explanatory text.** The owner had most of it cut on 2026-12-23. What remains says what a chart asks and how to read
  it, briefly.
- **No disclaimers, no "not investment advice" footer, no naming of data sources on the pages.** (The Data page, behind a
  password, is where sources live.)

## The pages

The top bar on every page: the AlphaBox mark (back to the home), **Market Overview · Research · Watchlist · Rankings · IPOs · Portfolio risk**, and "Prices as of <date>". The Data page is not in the bar. A search box on Market Overview, Research and
Watchlist takes a ticker, a name, or a ticker plus a screen code (`AAPL RV`); `/` focuses it and `?` lists the codes.

### Market Overview (the home, `index.html`)

- **Recent** companies you opened (or a few to try).
- **The market** over 1 month, 3 months, this year or 1 year: the S&P 500's return, the best and worst sectors, the best
  factor, how many companies over $2B are up on the year, and the price-to-earnings of companies over $2B together. A chart of
  the S&P 500 (candles, with a line as a choice).
- **Your watchlist** (short form; the Watchlist page has the full one).
- **Screens:** presets (Cheap and profitable, Fast growing, High dividend, ...), your saved screens, and "Build your own": any
  measure between two values, by sector, industry and size. The address holds the screen, so it can be bookmarked or shared.
- **Filings worth a look:** the market's recent 8-Ks and ownership filings, filterable by All, Bad news, Activist stakes,
  Deals.
- **Dark pools and off-exchange trading:** the market's off-exchange share of trading and the companies with the most, with each
  company's own daily history on its Price screen. FINRA reports dark pools, wholesalers and other off-exchange venues together.
- **Options activity:** estimated premium traded across the liquid names from the latest option quotes, the largest contracts,
  contracts whose volume is high against open interest, and a per-company summary, each opening the company's Options screen.
- **Insider buying, most shorted and Congress trading:** market-wide feeds of insider purchases, the most shorted companies and
  the latest share purchases and sales members of Congress disclosed, each opening the company's sheet.
- **Compare** (`#:compare?t=AAPL,MSFT`): up to five companies side by side, the best in each row marked, their returns on one
  chart.
- **Company screens:** the list of codes.

### Research (a company's sheet, `company.html#AAPL`)

A bar with the ticker, price, 1-year change and name, and on the right **☆ Add to watchlist** and **⇄ Compare** (on a phone
these sit with the notes on the Summary). Ten screens, each with a code (Bloomberg's own where one exists); a number key
jumps between them:

| Screen | Code | What it shows |
|---|---|---|
| Summary | DES | "What stands out": the case for (In its favour) and against (Worth a question), each with "Why →" to the figure; the 1-year return; key data; the lens scores; the price chart; your notes; near results, what Kalshi and Polymarket expect for the next quarter |
| Factor lenses | LENS | Six lens scores (below), each open to its measures, their workings, history and full peer ranking |
| Latest quarter | ERN | The latest results against the quarter before and the year before, how the price reacted to past results, and near the next results what Kalshi and Polymarket expect (earnings, revenue, guidance, results date), with every threshold priced |
| Valuation | VAL | Multiples now and in history, and the growth today's price needs |
| Financials | FA | The accounts by quarter or year; any row drawn as a chart |
| Debt and accounts | DEBT | Debt, cash, where the money went, warning scores (Piotroski and others); every bond the company has sold (coupon, maturity, price, conversion price, amount, what falls due each year); financing filings; likely convertibles; debt by quarter; other listed share classes |
| Price | GP | A TradingView-style chart (candles, volume, 50/200-day averages, day/week/month bars, ranges 3M to All back to 1998, log scale, the S&P 500 to compare), returns and risk against the S&P 500, short selling and dark pools (FINRA off-exchange share of trading, recent days and short sales within it), and liquidation levels: if the price falls or rises to a level, the call price for a 1.5×, 2×, 3× or 4× long or short from today's close at standard upkeep (25% long, 30% short), with how often the stock has fallen that far from a high (or risen that far from a low) |
| Volatility | VOL | Worked out in the browser from the daily bars (`web/vol.js`), not option prices: the vol cone (1 week to 1 year against the past 10 years), a heatmap of volatility at each horizon over 5 years or since 1998, five estimators (close-to-close, Parkinson, Garman-Klass, Rogers-Satchell, Yang-Zhang), and a model surface: GARCH(1,1) sets each expiry's level, options priced on 10,000 paths replaying the stock's own past moves give the smile. Labelled as not market prices |
| Options | OPT | `web/options.js`: the expiry calendar with triple/quadruple witching dates highlighted (third Friday of March, June, September and December, moved to Thursday on a holiday) and this stock's own witching-day volume and moves; option pricing with a payoff picture and the volatility smile; a **Layman / Professional** switch (Greeks, Black-Scholes inputs, full chain); **Model / Market quotes** source switch (model from GARCH + filtered historical simulation, or real quotes for the liquid names from `stock-data/options/`); leveraged liquidation levels and the selected position on a simulated path fan with major expiry dates marked; open interest and gamma by strike, max pain; and recent forced liquidations on OKX stock perpetuals with Hyperliquid open interest and funding |
| Peers | RV | Every peer, sorted any way, and a plot of any two measures |
| Filings | CF | What the company has told the SEC: 8-K events in plain words, flagged when bad; insider trading from Form 4; and share purchases and sales members of Congress disclosed, with amounts as ranges, disclosure dates and filing links |
| Full report | ALL | Everything on one page, to read through or print |

**The six lenses** and their measures (each scored as a percentile, 0 to 100, against the company's industry, or its sector
when the industry is small, and against the whole market):

- **Value:** earnings yield, free cash flow yield, EBITDA / enterprise value, sales / enterprise value, book / price.
- **Quality:** return on invested capital before tax, return on equity, gross profit / assets, operating margin, return on
  assets, profit not yet in cash / assets (lower is better).
- **Growth:** revenue growth over 12 months, over 3 years a year, last quarter; change in operating margin.
- **Momentum:** return over 12 months skipping the last; return over 6 months.
- **Stability:** volatility, beta to the S&P 500, deepest fall in a year, debt / assets.
- **Payout:** dividend yield, net buyback yield.

Book / price, return on equity and return on assets count only for banks (`banks_only` in `index.json`), where the usual
measures don't apply.

### Watchlist (`watchlist.html`)

- **What's new since your last visit:** for each company, new filings and accounts, a move of 5% or more in a day or 10% since
  the last visit, a lens score that moved 10 points or more, new warnings, new congressional or insider purchases, and new
  unusual option activity; bad news and falls in red. The first visit shows the last two weeks.
- **Your companies:** price; change over a day, a week, a month and a year; change since you added it; four lens scores; your
  note; a button to take it off; "Compare them side by side".
- **Recent filings** of your companies over 90 days.
- **The tab's count:** every page's Watchlist tab shows "N new" until you open the page.
- All of it stays in the browser (localStorage); another device keeps its own list.

### Recent IPOs (`ipos.html`)

Companies still listed that first traded in the past three years and have a research sheet: listing date, first-day close,
first-day open-to-close move, price now, total return since the first close, last year's return, market value and sector.
Filter by period (3 months to 3 years) and sector; sort any column; tiles show the count, median return, share above their
first-day close and the best and weakest since listing, with a chart of listings by month. Includes ordinary IPOs, SPACs,
direct listings and up-listings; companies since delisted or bought out are not in the data.

### Rankings (`rankings.html`)

- **All lenses** and one tab per lens: every company ranked, scored against the whole market or its own industry, by sector and
  size, sortable on any column, downloadable as CSV. A **Chart** button under any row opens its price chart.
- **Performance:** which factors (top fifth against bottom fifth), sectors and industries have been doing well.

### Portfolio risk (`risk.html`)

Paste or drop in a portfolio: CSV, plain text, a broker's Excel export, or add holdings one at a time; export reads back in
the same. Several portfolios can be saved and compared. All the maths runs in the browser (`risk-math.js`), so a portfolio
never reaches a server. Stocks, funds and coins are covered.

- **Portfolio:** the holdings, broker imports, the account, and **Test a trade** (what buying or selling does to the risk).
- **Overview** first, then grouped detail:
  - Exposure: **Positions**, **Factor exposure** (Fama-French five factors with momentum, plus rates and credit), **Correlation**
    (now and over time, groups of holdings that act as one bet, correlations in the market's worst months against usual).
  - Downside: **Value at Risk** (with backtests), **Stress tests** (past crises replayed), **Historical performance**
    (drawdown).
  - Concentration: **Risk attribution** (what each holding adds), **Liquidity**.
  - **Methodology** (with the papers it follows) and **Full report**.
- **Compare portfolios:** one against another, or against the benchmark.
- Its sums are checked in tests against numpy and scipy.

### Data (`/data`, behind a password)

Each source's freshness, what arrived each day, what's on the site now, and the refresh runs. Not linked from the bar; the
trading project's home page links to it. The browser remembers the password for 30 days.

### API (`/api/v1`)

The same data and sums as the pages, for programs (an MCP server, a notebook, a spreadsheet). No key yet; the owner shares a
private document describing it.

| Call | Gives |
|---|---|
| `GET /api/v1/meta` | Data dates, lenses, metric definitions, sections, factors |
| `GET /api/v1/search?q=apple` | Tickers by ticker or name (BRK-B finds BRK.B) |
| `GET /api/v1/stocks/{ticker}` | A company: profile, price, figures, metrics with percentiles, lens scores, returns, findings |
| `GET /api/v1/stocks/{ticker}/{section}` | summary, financials, valuation, prices?days=N, peers, filings, insiders, liquidity, short, congress, predictions, quality, raw |
| `GET /api/v1/rankings?lens=value&vs=peer&...` | Companies ranked by a lens, metric, size or return |
| `POST /api/v1/portfolio/risk` | The risk page's sums for a posted portfolio (also a broker export); keeps nothing |

## What it doesn't do (by the owner's choice so far)

No accounts or sign-in, no email or push alerts, no analysts' forecasts or price targets, no news, no insider trading or
ownership tables, no short interest, no intraday prices. Prices are daily closes. It's not commercial and has no licence yet.
