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
  password, is where sources live. News and Transcripts show the publisher beside each item.)

## The pages

The top bar on every page: the AlphaBox mark (back to the home), **Market Overview · Research · Watchlist · Rankings · Macro · IPOs · Heatmap · Gamma · Markets · Bonds · Shipping · Portfolio risk**, and "Prices as of <date>". The Data page is not in the bar. A search box on Market Overview, Research and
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
- **Insider buying, short selling and most held by funds:** the last 30 days' insider buying at companies over $300M; the most
  shorted companies; and companies worth over $300M with the most value of shares held by US mutual funds and ETFs, from
  quarterly reports that lag.
- **Compare** (`#:compare?t=AAPL,MSFT`): up to five companies side by side, the best in each row marked, their returns on one
  chart.
- **Company screens:** the list of codes.

### Research (a company's sheet, `company.html#AAPL`)

A bar with the ticker, price, 1-year change and name, and on the right **☆ Add to watchlist** and **⇄ Compare** (on a phone
these sit with the notes on the Summary). Each screen has a code (Bloomberg's own where one exists); a number key jumps between
them:

| Screen | Code | What it shows |
|---|---|---|
| Summary | DES | "What stands out": the case for (In its favour) and against (Worth a question), each with "Why →" to the figure; the 1-year return; key data; the lens scores; the price chart; your notes; near results, what Kalshi and Polymarket expect for the next quarter |
| Factor lenses | LENS | Six lens scores (below), each open to its measures, their workings, history and full peer ranking |
| Latest quarter | ERN | The latest results against the quarter before and the year before, how the price reacted to past results, and near the next results what Kalshi and Polymarket expect (earnings, revenue, guidance, results date), with every threshold priced |
| Valuation | VAL | Multiples now and in history, and the growth today's price needs |
| Valuation models | MOD | WACC, dividend discount model, five-year free cash flow model with projection and sensitivity tables, enterprise-value-to-equity bridge, implied growth and multiples, with every assumption editable (`web/models.js`); models worked out from reported figures, not forecasts |
| Financials | FA | The accounts by quarter or year; any row drawn as a chart |
| Debt and accounts | DEBT | Debt, cash, where the money went, warning scores (Piotroski and others); every bond the company has sold (coupon, maturity, price, conversion price, amount, what falls due each year); financing filings; likely convertibles; debt by quarter; other listed share classes |
| Price | GP | A TradingView-style chart (candles, volume, 50/200-day averages, day/week/month bars, ranges 3M to All back to 1998, log scale, the S&P 500 to compare), returns and risk against the S&P 500, short selling and dark pools (FINRA off-exchange share of trading, recent days and short sales within it), and liquidation levels: if the price falls or rises to a level, the call price for a 1.5×, 2×, 3× or 4× long or short from today's close at standard upkeep (25% long, 30% short), with how often the stock has fallen that far from a high (or risen that far from a low) |
| Volatility | VOL | Worked out in the browser from the daily bars (`web/vol.js`), not option prices: the vol cone (1 week to 1 year against the past 10 years), a heatmap of volatility at each horizon over 5 years or since 1998, five estimators (close-to-close, Parkinson, Garman-Klass, Rogers-Satchell, Yang-Zhang), and a model surface: GARCH(1,1) sets each expiry's level, options priced on 10,000 paths replaying the stock's own past moves give the smile. Labelled as not market prices |
| Options | OPT | `web/options.js`: listed US stock options front and centre. The expiry calendar highlights triple/quadruple witching dates (third Friday of March, June, September and December, moved to Thursday on a holiday) and shows this stock's own witching-day volume and moves; option pricing with a payoff picture and the volatility smile; a **Layman / Professional** switch (Greeks, Black-Scholes inputs, full chain); **Model / Market quotes** source switch (real listed quotes for the liquid names from `stock-data/options/`, or a model from GARCH + filtered historical simulation for every company); leveraged liquidation levels with a simulated path fan marking major expiry dates; and open interest and gamma by strike, max pain. A compact **crypto perpetuals** panel at the bottom is a supporting check only: recent forced liquidations on OKX stock perpetuals with Hyperliquid open interest and funding |
| Macro | MAC | How the price has moved with rates, credit, the dollar, oil, gold and inflation expectations beyond the market, beside its sector fund, and whether that link is stable (see Macro below) |
| Peers | RV | Every peer, sorted any way, and a plot of any two measures |
| Filings | CF | What the company has told the SEC: 8-K events in plain words, flagged when bad; insider trading from Form 4; and share purchases and sales members of Congress disclosed, with amounts as ranges, disclosure dates and filing links |
| Summary | DES | "What stands out": the case for (In its favour) and against (Worth a question), each with "Why →" to the figure; the 1-year return; key data; the lens scores; the price chart; your notes |
| Profile | PRO | Company description, employee count, headquarters, website, phone, key executives and directors with age and reported pay, and governance risk scores (`web/profile.js`) |
| Factor lenses | LENS | Six lens scores (below), each open to its measures, their workings, history and full peer ranking |
| Latest quarter | ERN | The latest results against the quarter before and the year before, and how the price reacted to past results |
| Analysts | ANR | Analyst consensus: price targets (mean, median, high, low) against the last close; rating counts now and one and three months ago; earnings-a-share and revenue estimates for the current and next quarter and year with forward price to earnings; earnings estimate revisions over 90 days and raised/cut counts; past results against estimates; next results date and time; recent rating and price-target changes (`web/estimates.js`) |
| Valuation | VAL | Multiples now and in history, and the growth today's price needs |
| Valuation models | MOD | WACC, dividend discount model, five-year free cash flow model with projection and sensitivity tables, enterprise-value-to-equity bridge, implied growth and multiples, with every assumption editable (`web/models.js`); models worked out from reported figures, not forecasts |
| Financials | FA | The accounts by quarter or year; any row drawn as a chart |
| Debt and accounts | DEBT | Debt, cash, where the money went, warning scores (Piotroski and others); every bond the company has sold (coupon, maturity, price, conversion price, amount, what falls due each year); financing filings; likely convertibles; debt by quarter; other listed share classes |
| Dividends | DVD | What it pays a share (the last four consecutive quarters added together when they cover about a year and end near the latest accounts, otherwise the latest full year), dividend yield, shareholder yield (dividends plus net buybacks), payout against earnings and free cash flow, dividend safety checks with the figures and thresholds shown, yield and payout against its peers, earnings and dividend growth over one, three and five years, the run of increases in the last ten years, dividends a share by fiscal year and quarter, and a fiscal-year table of dividends, earnings a share and payout (`web/div.js`) |
| Price | GP | A TradingView-style chart (candles, volume, 50/200-day averages, day/week/month bars, ranges 3M to All back to 1998, log scale, the S&P 500 to compare), returns and risk against the S&P 500; an **Intraday** box loaded on request with the latest quote, the day's 5-minute bars in New York time, volume, the previous close as a guide line, and pre- and post-market prices when available (`web/intraday.js`; quotes may be delayed, and the box shows a plain fallback when the route or feed is unavailable); trading liquidity; short interest and short volume |
| Volatility | VOL | Worked out in the browser from the daily bars (`web/vol.js`), not option prices: the vol cone (1 week to 1 year against the past 10 years), a heatmap of volatility at each horizon over 5 years or since 1998, five estimators (close-to-close, Parkinson, Garman-Klass, Rogers-Satchell, Yang-Zhang), and a model surface: GARCH(1,1) sets each expiry's level, options priced on 10,000 paths replaying the stock's own past moves give the smile. Labelled as not market prices |
| Technicals | TECH | Worked out in the browser from the same daily bars and volume (`web/tech.js`): where the price sits against its 20-, 50-, 100- and 200-day averages and its 52-week range with high and low dates and distances; the 50-day against the 200-day average, last cross and days since, and the 200-day average's 20-day slope; RSI, MACD, Bollinger bands, stochastic, ATR, ADX; volume against its 50-day average, the 20-day volume-weighted average price and on-balance volume over 20 days; price relative to the S&P 500 with relative returns over 1, 3, 6 and 12 months, price only; classic and Fibonacci pivot levels from the last day, last completed week and last completed month; conditions leaning up or down listed by name, with charts of relative strength, RSI, MACD, price against its averages and Bollinger bands. Not signals |
| Seasonality | SEAS | Worked out in the browser from the daily bars (`web/season.js`): a calendar-month chart of average price change with one-standard-deviation whiskers, a heatmap of each month's price change by calendar year, a table by calendar month (average, median, share up, standard deviation, margin of error, best, worst, years), the strongest and weakest month only with at least three complete years, the worst fall inside a month, and average daily change by weekday; over 5, 10 or 20 years or all. Price only, adjusted for splits, not dividends; the latest month is marked MTD when current or PARTIAL when the data is older, and is left out of the averages |
| Peers | RV | Every peer, sorted any way, and a plot of any two measures |
| Filings | CF | What the company has told the SEC: 8-K events in plain words, flagged when bad, and insider buying and selling in the market from Form 4 |
| News | NEWS | Recent company headlines, newest first: published time (UTC), publisher, headline linked to the publisher's page; "No recent news on file" when none is stored (`web/news.js`) |
| Transcripts | TRNS | Recent earnings-call transcripts, newest first: date, publisher, title linked to the publisher's page; "Opens the transcript on the publisher's page."; "No earnings-call transcripts on file." when none is stored (`web/transcripts.js`) |
| Fund holders | OWN | US mutual funds and ETFs holding the shares: how many, the reported value, how much of that value sits with the 5 and 10 largest holders, total shares when every fund reports them, estimated share of shares outstanding where single-class, and the largest holders by value, from quarterly reports that lag (`web/holders.js`) |
| Institutions | INST | Who among large managers reports holding the company's shares: total reported value, number of filers, latest report date, the share of reported value in the ten largest holders, and the 20 largest holders with shares and change on the prior quarter (`web/inst.js`) |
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

- **Alerts:** per-company rules kept in the browser: price above or below a figure, a day move of at least X% up or down, a new
  filing or 8-K, a lens score that moved at least X points (from when the rule was added or last fired), or an upcoming earnings,
  ex-dividend or dividend payment date within N days, counted from today (`calendar.json`; without it, event rules stay quiet).
  **Alerts triggered** at the top lists what fired, why and the current figure, until acknowledged. Rules can be edited or
  removed. A rule fires again only on new data: the price crosses the level again, a new filing or calendar event arrives, the
  lens score moves again, or a later trading day has a big move. **Enable browser notifications** asks for permission on click
  and sends a notification for new alerts while the browser allows it. Alerts are checked when the page is opened; there is no
  server, email or background check.
- **Calendar reminders:** **Add events to calendar (.ics)** downloads the watchlist's upcoming earnings, ex-dividend and dividend
  payment dates as a calendar file, with unique IDs, all-day dates and timed earnings in UTC plus a reminder, so a phone
  calendar can notify even when the site is closed. Estimated dates are marked; dates can change.
- **What's new since your last visit:** for each company, new filings and accounts, a move of 5% or more in a day or 10% since
  the last visit, a lens score that moved 10 points or more, new warnings, new congressional or insider purchases, and new
  unusual option activity; bad news and falls in red. The first visit shows the last two weeks.
- **Your companies:** price; change over a day, a week, a month and a year; change since you added it; four lens scores; your
  note; a button to take it off; "Compare them side by side".
- **Recent filings** of your companies over 90 days.
- **Sync & backup:** **Create sync code** packs your watchlist, notes, saved screens, recent lookups, seen and alert state,
  alerts, chart choices, risk settings and saved portfolios into a compact compressed URL-safe code to copy to another device;
  **Download backup (.json)** saves the same as a file; paste a code or import a file and confirm to replace. Only those
  personal keys are included (unrelated browser keys and any large caches are not). Everything stays in the browser, with no
  server involved; the code holds data in readable form, not encrypted.
- **The tab's count:** every page's Watchlist tab shows "N new" until you open the page.
- All of it stays in the browser (localStorage); moving it to another device uses the sync code or backup file.

### Recent IPOs (`ipos.html`)

Companies still listed that first traded in the past three years and have a research sheet: listing date, first-day close,
first-day open-to-close move, price now, total return since the first close, last year's return, market value and sector.
Filter by period (3 months to 3 years) and sector; sort any column; tiles show the count, median return, share above their
first-day close and the best and weakest since listing, with a chart of listings by month. Includes ordinary IPOs, SPACs,
direct listings and up-listings; companies since delisted or bought out are not in the data.

### Markets (`markets.html`)

Market-wide heat maps and movers (`markets.json`, `scripts/build_markets.py`), built from the site's existing files. Period controls
(1M/3M/6M/YTD/1Y); summary tiles for the S&P 500's return and best/worst sectors; sector and industry heat maps; best and worst
companies by period; factor performance tables; market breadth overall and by market-value bucket; and selected rates and
volatility readings from the Economy data. Missing inputs leave only their own section empty.

### Bonds (`bonds.html`)

When the bonds of listed US companies fall due, across the market (`bond-expiries.json`, `scripts/build_bond_expiries.py`).
Tiles show bonds due in the next 12 months and their reported amount sold, convertible bonds due within 3 years, and companies
with bonds due in the next 12 months. A chart switches between amount sold in US dollars and number of bonds by maturity year
(next 10 years and later), split into other bonds and convertibles. The screener filters by maturity year range, coupon range,
currency, floating-rate, convertible, in-default and ticker/company search, with a Companies view summarising each issuer's
bonds, amount sold, US fund holdings and next maturity. Each bond has a yield-to-maturity, current-yield and Treasury-spread
calculator, with an editable price per 100 and dashes when a figure cannot be worked out. The table shows due date (or year
only), company, coupon, type, amount sold, US fund holdings and price; each company opens its Debt screen. The address holds
the filters. The data is the same SEC bond records as the Debt screen: bonds no US fund holds
and with no term sheet in the past year are missing, and fund holdings lag.

### Shipping (`shipping.html`)

Daily ship traffic and estimated cargo volume through the Strait of Hormuz and 27 other maritime chokepoints
(`chokepoints.json`, `scripts/build_chokepoints.py`; from IMF PortWatch's public feed). A chokepoint selector (Hormuz first)
and 3-month, 1-year or 2-year period; tiles show ships and tankers on the latest day, 7-day averages, tanker shares of
ships and cargo volume, the change in ships from the week before and the 7-day average cargo volume. Two daily charts show
ships (all ships and tankers) and cargo volume in metric tons (all ships and tankers). Vessel types add a latest-day mix
table with 7-day and 30-day averages and change against the previous week, a daily ships-by-type chart and a tanker-share
chart for ships and cargo volume. Comparison views show the top and bottom three chokepoints by ships a day, tanker share
and cargo volume a day, a 14-day ships-a-day heatmap of all chokepoints, and a table of every chokepoint sortable on any
column; picking a chokepoint shows it above. The address holds the chokepoint, period and sort. Without a stored snapshot
the page shows an empty state.

### Rankings (`rankings.html`)

- **All lenses** and one tab per lens: every company ranked, scored against the whole market or its own industry, by sector and
  size, sortable on any column, downloadable as CSV. A **Chart** button under any row opens its price chart.
- **Performance:** which factors (top fifth against bottom fifth), sectors and industries have been doing well.
- **Funds & ETFs** (`#funds`): the 122 funds and ETFs on Portfolio risk, sortable and filterable by group, category, ticker or
  name. Columns: ticker and name, category and group, expense ratio, assets, yield, 1-year return, 3-year and 5-year returns a
  year, volatility a year and worst drawdown. A row opens to show the family and inception date, top 10 holdings with weights,
  asset and sector mix, bond credit ratings, duration and maturity, returns by period, and a monthly total-return chart against
  the S&P 500 over 1, 3, 5 years or all. Tick up to four funds to compare them in a table and one chart. Download as CSV.
- **Calendar** (`#calendar`): upcoming company events over the next 60 days, from `calendar.json` (`scripts/build_estimates.py`):
  earnings dates and times in US Eastern time, marked estimated when they are not confirmed, plus ex-dividend dates and dividend
  payment dates. Grouped by date with Today/date headings; filter by All, Earnings, Ex-dividend or Dividend payments, next 7, 30 or
  60 days, ticker or company name, and market value. Tiles count the earnings and ex-dividend dates in the next 7 days and name
  the next event. A ticker opens the company page (the Analysts screen for earnings). Shows "No upcoming events on file yet" when
  no calendar has been built (`web/calendar.js`).
- **Economy** (`#economy`): the latest Treasury yield curve against a month and a year earlier, by maturity, with a table;
  tiles for the federal funds rate, 10-year Treasury yield, 10-year real yield, 10-year breakeven inflation, 10-year minus
  2-year spread, consumer prices year over year, unemployment and real gross domestic product growth; charts of the real
  yield and breakeven inflation, Baa-rated corporate minus 10-year credit spread, high-yield spread, consumer prices,
  initial jobless claims, unemployment, retail sales, real consumer spending, consumer sentiment and housing starts; and a
  key indicators table with every reading's latest value, prior value, change and date (including capacity utilization,
  personal consumption, trade balance and M2). Shows the latest data date, the fetch date, and notes when some readings are
  older than usual; a missing figure shows as a dash. With no stored snapshot the tab shows an empty state (`web/economy.js`).

### Macro (`macro.html`)

Read from the Portfolio risk data already served (daily total returns of the funds since 2007), so it adds no file; worked out in
the browser by `web/macro.js`, with the regressions from `web/risk-math.js`. Macro ideas are measured by funds, not official figures:
rates by Treasury bond funds, credit by high-yield bonds against Treasuries (HYG/IEF), the dollar (UUP), oil (USO), gold (GLD),
inflation expectations (TIP against IEF).
- **The dashboard:** a one-line read of the past month and week, each fund's move over a day to a year shaded by how unusual it is,
  and a year's chart of rates, credit, currencies, commodities, world stocks and fear (VXX).
- **What moves stocks:** the S&P 500, each sector fund and six style funds against all the macro ideas at once (weekly returns,
  Newey-West errors), as the move in a typical month of each idea; over 3 years, 1 year or since 2007.
- **In different conditions:** average monthly returns since 2007 in months when each idea had risen or fallen over 6 months.

A company's **Macro** tab (`MAC`) does the same for its own weekly returns, beside its sector fund's, with how sure each figure is
and a chart of each one over every past year. Past links, not a forecast.

### Liquidation heatmap (`heatmap.html`)

A cross-stock cascade map: rows are companies, columns are price moves ±2%, ±5%, ±10% and ±20% from the last price, and each
cell is how much gets forced out if the stock moves that far (pink for longs on a fall, teal for shorts on a rise). Tradfi
venues come first:

- **Tradfi venues:** real open interest by strike from Yahoo option chains (expiries up to 120 days), FINRA short interest and
  Yahoo float shares. Cells are the dollar value of stock behind puts whose strike a fall reaches, or calls a rise reaches. US
  brokers do not publish per-stock margin balances, so this is option open interest, not forced margin selling. Below the
  heatmap, **Short squeeze watch** shows a squeeze chance score 0 to 100 (40% short interest as a share of float, 25% days to
  cover, 20% short-interest change since the last report, 15% smaller float), a scatter map, top setups and a sortable table
  with float available, float value, short shares and short dollars.
- **Crypto venues:** real open interest, funding and maximum leverage from Binance, Bitget, Bybit, Gate, Hyperliquid (xyz and
  HIP-3 perpetual dexes), KuCoin, MEXC and OKX stock perpetuals. The venue filter defaults to **All venues** and lists every
  exchange individually. Estimated liquidation notional uses mmflow's leverage mix capped at each market's maximum leverage.
  A separate table lists OKX's actual forced closes in the last 24 hours.

### Gamma squeeze (`gamma.html`)

Where listed call and put gamma sit against the float and short interest, worked out from real Yahoo option open interest and
implied volatility (expiries up to 60 days), Black-Scholes gamma with a 4% rate. Shows a gamma squeeze map, top setups, a
sortable table of call gamma dollars per 1% move, near-spot call open interest as a share of float, call/put open interest,
call and put walls, short % of float, days to cover and float available, plus gamma by strike for any stock. The gamma squeeze
score 0 to 100 is 35% call gamma as a share of float value, 30% near-spot call open interest against float, 20% short % of
float and 15% days to cover. A model of hedging pressure, not dealer positions.

### Portfolio risk (`risk.html`)

Paste or drop in a portfolio: CSV, plain text, a broker's Excel export, or add holdings one at a time; export reads back in
the same. Several portfolios can be saved and compared. All the maths runs in the browser (`risk-math.js`), so a portfolio
never reaches a server. Stocks, funds and coins are covered.

- **Holdings & P&L** (`#ledger`, `ledger.js`): a transaction ledger for each tracked portfolio, kept in the browser
  (`localStorage`, `risk-ledger`). Buys, sells and cash dividends with ticker, date, shares, price, optional fee and note;
  add, edit and delete rows; import and export transactions as CSV, or paste rows. Cost basis uses first-in, first-out lots;
  fees are added to buy cost and taken off sell proceeds and dividends; market value, weights, realized and unrealized
  profit, total return, open lots and per-ticker totals use the latest close from the risk-page prices. Long only; trades
  are as entered, with no split adjustment. A button fills the portfolio box with net shares.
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

Each source's freshness, what arrived each day, what's on the site now (including the fund count and prices date), and the
refresh runs. Not linked from the bar; the trading project's home page links to it. The browser remembers the password for 30
days.

### API (`/api/v1`)

The same data and sums as the pages, for programs (an MCP server, a notebook, a spreadsheet). No key yet; the owner shares a
private document describing it.

| Call | Gives |
|---|---|
| `GET /api/v1/meta` | Data dates, lenses, metric definitions, sections, factors, fund count and dates, economy dates |
| `GET /api/v1/search?q=apple` | Tickers by ticker or name (BRK-B finds BRK.B) |
| `GET /api/v1/stocks/{ticker}` | A company: profile, price, figures, metrics with percentiles, lens scores, returns, findings |
| `GET /api/v1/stocks/{ticker}/{section}` | summary, financials, valuation, prices?days=N, peers, filings, insiders, liquidity, short, congress, predictions, quality, raw |
| `GET /api/v1/stocks/{ticker}/{section}` | summary, profile, financials, valuation, prices?days=N, peers, filings, news, transcripts, insiders, institutions, liquidity, short, fund_holders, analysts, quality, raw |
| `GET /api/v1/stocks/{ticker}/analysts` | Analyst estimates, price targets, rating distribution and trend, revisions, surprises and recent rating changes |
| `GET /api/v1/stocks/{ticker}/institutions` | Quarterly institutional holdings: report dates, total reported value, filers, the 20 largest holders and their share changes on the prior quarter |
| `GET /api/v1/stocks/{ticker}/fund_holders` | US mutual funds and ETFs holding the shares: quarter, value, funds, top holders and concentration |
| `GET /api/v1/stocks/{ticker}/profile` | Company description, employees, headquarters, executives/pay and governance scores |
| `GET /api/v1/stocks/{ticker}/news` | Recent company headlines with publisher, UTC time and link |
| `GET /api/v1/stocks/{ticker}/transcripts` | Recent earnings-call transcript dates, titles, publisher and links |
| `GET /api/v1/rankings?lens=value&vs=peer&...` | Companies ranked by a lens, metric, size or return |
| `GET /api/v1/funds?group=Bonds&category=...&q=...&sort=return_1y&order=desc&limit=50&offset=0` | Funds and ETFs: expense ratio, size, yield, returns and risk; filters, sorting and paging |
| `GET /api/v1/funds/{ticker}` | One fund: facts, top holdings, allocation, sector weights, bond ratings, monthly total-return index |
| `GET /api/v1/economy` | US economy: Treasury yield curve (latest, a month and a year earlier), indicators with prior readings, and chart histories |
| `GET /api/v1/markets` | Market heat maps, sector and industry returns, movers, factor performance, breadth, summary and economy readings |
| `GET /api/v1/shipping` | Daily ship traffic and cargo volume through major maritime chokepoints (latest day, averages, histories) |
| `GET /api/v1/bond-expiries` | Upcoming bond maturities by year and company; filters: `year` (a year or `next12`), `ticker`, `q`, `convertible`, `sort` (`soonest`, `amount`, `held`), `limit`, `offset` |
| `GET /api/v1/intraday/{ticker}` (alias `/quote/{ticker}`) | Latest quote and one day of 5-minute bars (regular, pre-market and after-hours with a session flag), cached 60 seconds; unofficial, may be delayed or rate-limited |
| `POST /api/v1/portfolio/risk` | The risk page's sums for a posted portfolio (also a broker export); keeps nothing |

## What it doesn't do (by the owner's choice so far)

No accounts or sign-in, no server-side sync and no email or background push alerts. Watchlist alerts are checked in the browser when the Watchlist page is opened; browser notifications appear only then, and the calendar file handles reminders outside the site. No full article or transcript text (news and transcripts show headlines or titles, publishers, dates and links to the publishers' pages). The daily prices are closes; the Price screen's optional Intraday box loads delayed 5-minute bars on request when the Cloudflare route can reach the feed, and otherwise shows plain words. It's not commercial and has no licence yet.

Sources and limits worth knowing: shipping counts and cargo volume are daily estimates from satellite ship signals and the latest days can be revised; bond maturities come from US fund reports and companies' term sheets, so a bond no US fund holds and with no recent term sheet is missing and amounts sold are only where a term sheet reports them; analyst estimates are consensus figures from Yahoo (unofficial, can be missing or stale, not
every company has them); calendar dates come from company and analyst indications and can change, estimated earnings dates are
not confirmed, and ex-dividend and payment dates are missing for some companies; news keeps only headline, publisher, time and
link; company profiles come from Yahoo and pay is as reported; intraday quotes and 5-minute bars come from Yahoo's public chart
endpoint through the Cloudflare Worker, are unofficial, can be delayed, missing or rate-limited, and are never stored;
transcripts are links to public Motley Fool pages and keep only the date, title and link (not every company has them, coverage
varies, and the page structure can change); institutions counts long share positions reported on quarterly Form 13F filings by
managers with over $100 million in US-listed shares (filings can lag up to 45 days, options, bonds and non-matching share classes
are left out, some owners do not have to report, and shared discretion can count the same shares more than once); fund holders come
from quarterly Form N-PORT reports by US mutual funds and ETFs and lag a few months; fund facts are Yahoo's latest reported profile
data and some fields are often missing; economy figures come from the St. Louis Fed's public CSV downloads (yields and rates daily,
prices and jobs monthly, GDP quarterly), lag their period, are revised, and a missing reading shows as a dash.
