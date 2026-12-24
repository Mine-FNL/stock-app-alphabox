// The JSON API at /api/v1/: the same data and sums as the pages, for programs (an MCP server, a notebook, a spreadsheet),
// plus the latest quote and 5-minute bars (/intraday/{ticker}, also /quote/{ticker}) fetched by the Worker on request and
// cached for a minute (cloudflare/intraday.js). Read-only except POST /portfolio/risk, which works out a portfolio and keeps
// nothing. The data files are the site's own (stock-data/, risk-data/), read through the ASSETS binding and parsed once per
// Worker instance.
import RISK from "../web/risk-math.js";
import RUN from "../web/risk-run.js";
import BROKERS from "../web/brokers.js";
import INTRADAY from "./intraday.js";

const V = "v1", BASE = `/api/${V}`;
const LENSES = {value: "How cheap it is for what it earns and owns", quality: "How much it earns on what it uses, and whether profit is cash", growth: "How fast sales and margins are rising", momentum: "How the share price has done lately", stability: "How steady the price is, and how little debt it carries", payout: "What it hands back to shareholders"};
const FACTOR = {MKT: "US stock market", SMB: "Small minus large", HML: "Value", RMW: "Profitability", CMA: "Investment", MOM: "Momentum", RATES: "Treasury bonds", CREDIT: "Credit"};
// the pages' short keys, named
const FIG = {pe: "price_to_earnings", evebitda: "ev_to_ebitda", evsales: "ev_to_sales", ps: "price_to_sales", pb: "price_to_book", pfcf: "price_to_free_cash_flow", pffo: "price_to_ffo",
  netdebt: "net_debt", cash: "cash", debt: "debt", debt_soon: "debt_due_within_a_year", equity: "equity", nd_ebitda: "net_debt_to_ebitda", cover: "interest_cover", current: "current_ratio", eq_assets: "equity_to_assets", goodwill: "goodwill_to_assets",
  revenue: "revenue_ttm", ebitda: "ebitda_ttm", netinc: "net_income_ttm", opinc: "operating_income_ttm", fcf: "free_cash_flow_ttm", tax: "tax_rate", gm: "gross_margin", nm: "net_margin", fcfm: "free_cash_flow_margin", conv: "cash_conversion",
  sbc: "stock_comp_to_revenue", rnd: "rnd_to_revenue", capexs: "capex_to_revenue", payout: "payout_ratio", recv_g: "receivables_growth_1y", inv_g: "inventory_growth_1y", inv_s: "inventory_to_revenue", shares_g: "share_count_change_1y", shares_g3: "share_count_change_3y_yearly",
  eps_g: "eps_growth_1y", fcf_c3: "free_cash_flow_growth_3y_yearly", shares: "shares_outstanding", ent: "enterprise_value", local: "market_cap_local_currency"};
const ROW = {end: "period_end", label: "label", revenue: "revenue", gp: "gross_profit", opinc: "operating_income", netinccmn: "net_income", epsdil: "eps_diluted", ncfo: "operating_cash_flow", capex: "capital_expenditure", fcf: "free_cash_flow",
  sbcomp: "stock_based_compensation", rnd: "research_and_development", sgna: "selling_general_admin", cashneq: "cash", debt: "debt", equity: "equity", shareswadil: "diluted_shares", dps: "dividends_per_share"};

// --- answers ---
const HEAD = {"Content-Type": "application/json; charset=utf-8", "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "GET, POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type"};
const json = (body, status = 200, extra = {}) => new Response(JSON.stringify(body, (k, v) => ArrayBuffer.isView(v) ? Array.from(v) : typeof v === "number" && !Number.isFinite(v) ? null : v), {status, headers: {...HEAD, "Cache-Control": status === 200 ? "public, max-age=300" : "no-store", ...extra}});
const fail = (status, code, message, more = {}) => json({error: {code, message, ...more}}, status);
class Fail extends Error { constructor(status, code, message, more) { super(message); this.status = status; this.code = code; this.more = more; } }
const toNum = v => v == null || v === "" ? null : Number.isFinite(+v) ? +v : NaN;
const round = (v, d = 6) => typeof v === "number" && Number.isFinite(v) ? +v.toFixed(d) : v ?? null;

// --- the data, once per instance ---
const memo = new Map();
async function file(env, origin, path) {
  if (!memo.has(path)) memo.set(path, env.ASSETS.fetch(new URL("/" + path, origin)).then(r => { if (r.status === 404) return null; if (!r.ok) throw new Error(`${path}: ${r.status}`); return r.json(); }).catch(e => { memo.delete(path); throw e; }));
  return memo.get(path);
}
const stockIndex = (env, o) => file(env, o, "stock-data/index.json");
async function riskCtx(env, o) {
  if (!memo.has("ctx")) memo.set("ctx", file(env, o, "risk-data/index.json").then(ix => RUN.prepare(ix, RISK)).catch(e => { memo.delete("ctx"); throw e; }));
  return memo.get("ctx");
}
async function stock(env, o, raw) {
  const ix = await stockIndex(env, o), t = String(raw || "").toUpperCase();
  if (!memo.has("tickers")) memo.set("tickers", new Map(ix.list.map(r => [RUN.squash(r[0]), r[0]])));
  const real = ix.list.some(r => r[0] === (ix.alias[t] || t)) ? ix.alias[t] || t : memo.get("tickers").get(RUN.squash(ix.alias[t] || t));
  if (!real || !/^[A-Z0-9.\-]{1,12}$/.test(real)) throw new Fail(404, "unknown_ticker", `No company data for ${t}. Search with ${BASE}/search?q=…`);
  if (memo.size > 400) for (const k of [...memo.keys()].filter(k => (k.startsWith("stock-data/") || k.startsWith("risk-data/p/")) && !k.endsWith("index.json") && !k.endsWith("ranks.json")).slice(0, 200)) memo.delete(k);
  return {ix, c: await file(env, o, `stock-data/${encodeURIComponent(real)}.json`), ticker: real};
}

// --- shaping ---
const named = (obj, names) => Object.fromEntries(Object.entries(obj || {}).map(([k, v]) => [names[k] || k, round(v)]));
const rows = (cols, names = ROW) => { const keys = Object.keys(cols || {}); if (!keys.length) return []; return cols[keys[0]].map((_, i) => Object.fromEntries(keys.map(k => [names[k] || k, round(cols[k][i])]))); };
const one = (r, names = ROW) => r ? named(r, names) : null;
function metricsOf(ix, c) {
  return Object.fromEntries(Object.entries(ix.metrics).filter(([k]) => c.m[k] != null).map(([k, [lens, name, format, higher]]) => [k, {name, lens, value: round(c.m[k]), format, higher_is_better: higher,
    peer_percentile: c.rank[k]?.[0] ?? null, market_percentile: c.rank[k]?.[1] ?? null, peer_median: round(c.rank[k]?.[2])}]));
}
function summary(ix, c) {
  return {ticker: c.t, name: c.name, sector: c.sector, industry: c.industry, exchange: c.exchange, location: c.location, kind: c.kind, financial: c.financial, currency: c.currency, website: c.site, sec_filings_url: c.sec,
    price: {close: c.close, date: c.price_date, high_52w: c.high, low_52w: c.low}, market_cap_usd: c.cap, dollar_volume_typical: c.dollar_volume,
    accounts: {period_end: c.period, filed: c.filed, stale: c.stale},
    peer_group: c.group && {name: c.group.name, level: c.group.level, companies: c.group.n},
    lenses: Object.fromEntries(Object.entries(c.lens || {}).map(([k, [peer, market]]) => [k, {peer_percentile: peer, market_percentile: market, three_months_ago: c.then?.lens?.[k] ?? null}])),
    figures: named(c.x, FIG), metrics: metricsOf(ix, c),
    returns: Object.fromEntries(Object.entries(c.returns || {}).map(([k, [s, b]]) => [k, {total_return: round(s), sp500_total_return: round(b)}])),
    findings: {positives: (c.read?.good || []).map(r => r[0]), negatives: (c.read?.bad || []).map(r => r[0])},
    data_as_of: {prices: ix.prices, filings: ix.filings}};
}
const SECTIONS = {
  summary: (ix, c) => summary(ix, c),
  // company description, executives and their reported pay, governance risk scores (scripts/build_profile.py)
  profile: (ix, c) => { const P = c.prof; if (!P) return {ticker: c.t, profile: null};
    return {ticker: c.t, profile: {as_of: P.asof, description: P.desc, employees: P.employees, headquarters: P.address, website: P.website, phone: P.phone,
      pay_currency: P.currency, officers: (P.officers || []).map(([name, title, age, pay]) => ({name, title, age, pay})),
      governance_risk: P.risks ? {audit: P.risks.audit ?? null, board: P.risks.board ?? null, compensation: P.risks.compensation ?? null,
        shareholder_rights: P.risks.shareholder_rights ?? null, overall: P.risks.overall ?? null} : null}}; },
  financials: (ix, c) => ({ticker: c.t, currency: c.currency, latest_quarter: one(c.q), prior_quarter: one(c.qp), year_ago_quarter: one(c.qy), quarters: rows(c.quarters), years: rows(c.years)}),
  valuation: (ix, c) => ({ticker: c.t, current: named(Object.fromEntries(["pe", "evebitda", "evsales", "ps", "pb", "pfcf", "pffo"].map(k => [k, c.x[k]])), FIG), monthly_history: rows(c.hist, {end: "month", pe: "price_to_earnings", ps: "price_to_sales", pb: "price_to_book", evebitda: "ev_to_ebitda"})}),
  prices: (ix, c, q) => { const n = Math.max(1, Math.min(c.px.end.length, toNum(q.get("days")) || 252)); return {ticker: c.t, note: "Total-return index (dividends reinvested, splits adjusted), daily closes.", prices: c.px.end.slice(-n).map((d, i) => ({date: d, total_return_index: round(c.px.v[c.px.v.length - n + i])}))}; },
  peers: (ix, c) => ({ticker: c.t, peer_group: c.group?.name ?? null, peers: (c.peers || []).map(p => ({ticker: p.t, name: p.name, market_cap_usd: p.cap, price_to_earnings: round(p.pe), ev_to_ebitda: round(p.evebitda), ev_to_sales: round(p.evsales), price_to_book: round(p.pb), revenue_growth_1y: round(p.rev_g), return_1y: round(p.y1), operating_margin: round(p.opm), return_on_capital: round(p.roic), return_on_equity: round(p.roe)}))}),
  filings: (ix, c) => ({ticker: c.t, sec_filings_url: c.sec, filings: (c.events || []).map(([date, items, flag, form = "8-K", url]) => ({date, form: {"13G": "SC 13G", "13D": "SC 13D", NT: "NT 10-K/10-Q", TO: "SC TO"}[form] || form, items, often_negative: !!flag, url: url || null}))}),
  // recent company headlines (scripts/build_news.py): links go to the publishers' pages; only headlines, publishers and times are stored
  news: (ix, c) => ({ticker: c.t, data_as_of: ix.news ?? null, news: (Array.isArray(c.news) ? c.news : []).filter(r => Array.isArray(r) && r.length >= 4 && /^https?:/i.test(String(r[3]))).map(([published, title, publisher, url]) => ({published, title, publisher, url}))}),
  // recent earnings-call transcript links (scripts/build_transcripts.py): titles, dates and links to the publisher's pages only
  transcripts: (ix, c) => ({ticker: c.t, data_as_of: ix.transcripts ?? null, transcripts: (Array.isArray(c.tr) ? c.tr : []).filter(r => Array.isArray(r) && r.length >= 3 && /^https:\/\//i.test(String(r[2]))).map(([date, title, url]) => ({date, title, publisher: "Motley Fool", url}))}),
  // how easily the shares trade (scripts/build_liquidity.py); the price move uses the square-root rule at a fifth of each day's trading
  liquidity: (ix, c) => { const L = c.liq; if (!L) return {ticker: c.t, liquidity: null}; const move = q => c.m?.vol ? round(c.m.vol / Math.sqrt(252) * Math.sqrt(q / L.adv)) : null;
    return {ticker: c.t, dollars_traded_a_day: L.adv, share_of_company_traded_a_day: L.turn, price_move_per_1m_traded: L.impact, this_month_vs_past_year: L.rel, share_of_days_without_trades: L.quiet,
      percentile_among_companies: {dollars_traded: L.pr.adv, share_traded: L.pr.turn, price_move_per_1m: L.pr.impact}, monthly_dollars_traded_a_day: L.months.end.map((month, i) => ({month, dollars: L.months.v[i]})),
      orders: [1e6, 1e7, 1e8].map(q => ({dollars: q, share_of_a_day: round(q / L.adv), days_at_20pct_of_volume: round(q / (.2 * L.adv)), likely_price_move: move(q)}))}; },
  // insider trading from Form 4 (scripts/build_insiders.py): buying (P) and selling (S) in the market, the last two years
  insiders: (ix, c) => { const I = c.ins; if (!I) return {ticker: c.t, insiders: null};
    return {ticker: c.t, last_12_months: {dollars_bought: I.y.bought, dollars_sold: I.y.sold, buyers: I.y.buyers, sellers: I.y.sellers, share_of_selling_under_10b5_1_plan: I.y.planned},
      last_cluster_buy: I.cluster, monthly: I.months.end.map((month, i) => ({month, dollars_bought: I.months.bought[i], dollars_sold: I.months.sold[i]})),
      trades: I.rows.map(([date, who, role, code, shares, price, dollars, held_after, under_plan, url]) => ({date, who, role, trade: {P: "buy", S: "sell"}[code] || code, shares, price, dollars, held_after, under_plan, url}))}; },
  // dark pools and off-exchange trading from FINRA off-exchange volume and daily bars (scripts/build_dark.py)
  dark: (ix, c) => { const D = c.dark; if (!D) return {ticker: c.t, dark_pool: null};
    return {ticker: c.t, as_of: D.at, off_exchange_share_last_20_days: D.r20, off_exchange_share_last_63_days: D.r63, change_from_prior_20_days: D.chg ?? null,
      short_share_of_off_exchange_last_20_days: D.sr20 ?? null, median_day_last_year: D.med ?? null, percentile_among_companies: D.pr ?? null,
      daily: D.hist.d.map((date, i) => ({date, off_exchange_share: D.hist.v[i]}))}; },
  // institutional holdings from SEC Form 13F (scripts/build_13f.py): long share positions reported by managers, latest quarter
  institutions: (ix, c) => { const I = c.inst; if (!I) return {ticker: c.t, institutions: null};
    const total = I.value, prev = I.prev || null;
    return {ticker: c.t, report_date: I.date, previous_report_date: prev, total_reported_value_usd: total, filers: I.filers,
      previous_total_reported_value_usd: I.prev_value ?? null, previous_filers: I.prev_filers ?? null,
      holders: (I.top || []).map(([name, value, shares, prevShares], i) => ({rank: i + 1, name, value_usd: value, shares,
        share_of_reported_value: total > 0 ? round(value / total) : null,
        change_in_shares_vs_previous_quarter: prev && prevShares != null && prevShares > 0 ? round(shares / prevShares - 1) : null,
        new_position_since_previous_quarter: !!(prev && prevShares == null)}))}; },
  // short selling from FINRA (scripts/build_short.py): short interest twice a month, and short sales' share of trading on the venues reporting to FINRA
  // analyst estimates, ratings and price targets (scripts/build_estimates.py)
  analysts: (ix, c) => { const E = c.est; if (!E) return {ticker: c.t, analysts: null};
    const P = {"0q": "current_quarter", "+1q": "next_quarter", "0y": "current_year", "+1y": "next_year"};
    const counts = a => Array.isArray(a) ? {strong_buy: a[0], buy: a[1], hold: a[2], sell: a[3], strong_sell: a[4], total: a.reduce((x, y) => x + (y ?? 0), 0)} : null;
    const growth = v => v && v.avg != null && v.ya != null && v.ya > 0 && v.avg >= 0 ? round(v.avg / v.ya - 1) : round(v?.g);
    const est = block => block ? Object.fromEntries(Object.entries(block).map(([p, v]) => [P[p] || p, {period_end: v.end ?? null, average: round(v.avg), low: round(v.low), high: round(v.high),
      analysts: v.n ?? null, year_before: round(v.ya), growth: growth(v)}])) : null;
    const fpe = v => v && v.avg != null && v.avg > 0 && c.close > 0 ? round(c.close / v.avg) : null;
    const px = E.px ? {mean: round(E.px.mean), median: round(E.px.median), high: round(E.px.high), low: round(E.px.low), analysts: E.px.n ?? null,
      implied_change_vs_close: E.px.mean != null && c.close > 0 ? round(E.px.mean / c.close - 1) : null} : null;
    return {ticker: c.t, as_of: E.at ?? null, price_targets: px,
      consensus: E.rat ? {mean_score: round(E.rat.mean), key: E.rat.key ?? null, current: counts(E.rat.now), one_month_ago: counts(E.rat.m1), three_months_ago: counts(E.rat.m3)} : null,
      estimates: {currency: E.cur || null, earnings_per_share: est(E.eps), revenue: est(E.rev)},
      forward_price_to_earnings: {current_year: fpe(E.eps?.["0y"]), next_year: fpe(E.eps?.["+1y"])},
      estimate_trend: E.tr ? Object.fromEntries(Object.entries(E.tr).map(([p, v]) => [P[p] || p, {current: round(v.cur), days_7: round(v.d7), days_30: round(v.d30), days_60: round(v.d60), days_90: round(v.d90)}])) : null,
      revision_counts: E.rv ? Object.fromEntries(Object.entries(E.rv).map(([p, v]) => [P[p] || p, {raised_7_days: v.u7 ?? null, cut_7_days: v.d7 ?? null, raised_30_days: v.u30 ?? null, cut_30_days: v.d30 ?? null}])) : null,
      earnings_surprises: (E.surp || []).map(([quarter_end, reported, estimated, surprise]) => ({quarter_end, reported, estimated,
        difference: reported != null && estimated != null ? round(reported - estimated) : null, surprise: round(surprise)})),
      next_earnings: E.next ? {date: E.next.d ?? null, time_et: E.next.t ?? null, estimated: !!E.next.est} : null,
      rating_changes: (E.ud || []).map(([date, firm, action, from, to, targetAction, target, prior]) => ({date, firm, action, from_grade: from, to_grade: to,
        price_target_action: targetAction, price_target: target, prior_price_target: prior}))}; },
  short: (ix, c) => { const Q = c.short; if (!Q) return {ticker: c.t, short: null}; const V = Q.vol;
    return {ticker: c.t, short_interest: Q.date ? {settlement_date: Q.date, shares_short: Q.shares, share_of_shares_outstanding: Q.pct ?? null, days_to_cover: Q.cover ?? null, change_since_previous: Q.chg ?? null, percentile_among_companies: Q.pr ?? null,
        history: Q.hist.d.map((settlement_date, i) => ({settlement_date, shares_short: Q.hist.v[i]}))} : null,
      short_volume: V ? {share_short_last_20_days: V.r20, share_short_last_63_days: V.r63, median_day_last_year: V.med, monthly: V.months.end.map((month, i) => ({month, share_short: V.months.r[i]}))} : null}; },
  // congressional trading from House and Senate disclosures (scripts/build_congress.py); amounts are the middle of the disclosed range
  congress: (ix, c) => { const Q = c.cong; if (!Q) return {ticker: c.t, congress: null};
    return {ticker: c.t, disclosure_as_of: Q.at, last_12_months: {estimated_dollars_bought: Q.y.bought, estimated_dollars_sold: Q.y.sold, purchases: Q.y.buys, sales: Q.y.sells, members_buying: Q.y.buyers, members_selling: Q.y.sellers},
      monthly: Q.m.end.map((month, i) => ({month, estimated_dollars_bought: Q.m.bought[i], estimated_dollars_sold: Q.m.sold[i]})),
      trades: Q.rows.map(([date, member, chamber, owner, action, low, high, filed, url]) => ({transaction_date: date, member, chamber, owner, action: action === "B" ? "buy" : "sell", amount_low: low, amount_high: high, disclosure_date: filed, url}))}; },
  // prediction markets for the next quarterly results from Kalshi and Polymarket (scripts/build_predictions.py)
  predictions: (ix, c) => { const P = c.pred; if (!P) return {ticker: c.t, prediction_markets: null};
    return {ticker: c.t, fetched_at: P.at, groups: (P.g || []).map(g => ({venue: g.v, category: g.k, name: g.n, period: g.q, type: g.t, unit: g.u,
      market_end_date: g.d ?? null, url: g.url ?? null, median: round(g.med), volume: round(g.vol),
      contracts: (g.rows || []).map(([lo, hi, p, label]) => ({low: round(lo), high: round(hi), probability: round(p), label}))}))}; },
  // fund holders from Form N-PORT (scripts/build_holders.py): US mutual funds and ETFs that reported holding the company's shares
  fund_holders: (ix, c) => { const O = c.own;
    return {ticker: c.t, built: "own" in c, fund_holders: O ? {quarter: O.q ?? null, report_date: O.date ?? null, funds: O.funds, reported_value_usd: O.value,
      shares_reported: O.shares ?? null, top_5_share_of_value: O.top5 ?? null, top_10_share_of_value: O.top10 ?? null,
      share_of_shares_outstanding: O.pct ?? null,
      top_holders: (O.top || []).map(([name, value_usd, shares]) => ({name, value_usd, shares: shares ?? null}))} : null}; },
  quality: (ix, c) => ({ticker: c.t, piotroski: c.scores?.piotroski ? {score: c.scores.piotroski.filter(x => x[1]).length, of: c.scores.piotroski.length, checks: c.scores.piotroski.map(([check, pass]) => ({check, pass}))} : null, altman_z: round(c.scores?.altman), beneish_m: round(c.scores?.beneish), alarms: c.alarms || [], dupont: c.dupont}),
  raw: (ix, c) => c,
};

// --- rankings ---
async function rankings(env, o, q) {
  const [ix, R_] = await Promise.all([stockIndex(env, o), file(env, o, "stock-data/ranks.json")]);
  if (!memo.has("rankRows")) memo.set("rankRows", R_.rows.map(r => Object.fromEntries(R_.cols.map((c, i) => [c, r[i]]))));
  const all = memo.get("rankRows"), lens = q.get("lens") || "all", vs = q.get("vs") === "peer" ? "peer" : "all", sector = q.get("sector") || "", minCap = toNum(q.get("min_market_cap")) ?? 2e9, order = q.get("order") === "asc" ? 1 : -1;
  if (lens !== "all" && !LENSES[lens]) throw new Fail(400, "bad_lens", `lens must be all or one of ${Object.keys(LENSES).join(", ")}`);
  const score = (r, z = lens) => { if (z !== "all") return r[`${z}_${vs}`]; const v = Object.keys(LENSES).map(k => r[`${k}_${vs}`]).filter(x => x != null); return v.length >= 5 ? v.reduce((a, b) => a + b, 0) / v.length : null; };
  const sort = q.get("sort") || "score", key = sort === "score" ? r => score(r) : sort === "market_cap" ? r => r.cap : sort === "return_1y" ? r => r.y1 : LENSES[sort] ? r => score(r, sort) : ix.metrics[sort] ? r => r[sort] : null;
  if (!key) throw new Fail(400, "bad_sort", `sort must be score, market_cap, return_1y, a lens, or a metric key from ${BASE}/meta`);
  const pool = all.filter(r => r.cap >= minCap && (!sector || r.sector === sector) && key(r) != null).sort((a, b) => order * (key(a) - key(b)) || b.cap - a.cap);
  const limit = Math.max(1, Math.min(500, toNum(q.get("limit")) || 50)), offset = Math.max(0, toNum(q.get("offset")) || 0);
  return {lens, scored_against: vs === "peer" ? "own industry or sector" : "whole market", sector: sector || null, min_market_cap: minCap, sort, order: order === 1 ? "asc" : "desc", total: pool.length, offset, limit,
    sectors: [...new Set(all.map(r => r.sector).filter(Boolean))].sort(),
    results: pool.slice(offset, offset + limit).map((r, i) => ({rank: offset + i + 1, ticker: r.t, name: r.name, sector: r.sector, industry: r.industry, market_cap_usd: r.cap, return_1y: round(r.y1),
      score: round(score(r), 2), lenses: Object.fromEntries(Object.keys(LENSES).map(k => [k, r[`${k}_${vs}`] ?? null])), metrics: lens !== "all" ? Object.fromEntries(Object.keys(ix.metrics).filter(k => ix.metrics[k][0] === lens).map(k => [k, round(r[k])])) : undefined}))};
}

// --- funds and ETFs (scripts/build_funds.py) ---
const FUND_SORT = {
  ticker: f => f.t, name: f => f.name, category: f => f.category || "", group: f => f.group || "",
  expense_ratio: f => f.expense, assets: f => f.assets, yield: f => f.yield,
  return_1m: f => f.returns?.["1M"], return_3m: f => f.returns?.["3M"], return_6m: f => f.returns?.["6M"],
  return_ytd: f => f.returns?.YTD, return_1y: f => f.returns?.["1Y"], return_3y: f => f.returns?.["3Y"],
  return_5y: f => f.returns?.["5Y"], volatility: f => f.vol, sharpe: f => f.sharpe,
  max_drawdown: f => f.max_drawdown, inception: f => f.inception
};
async function fundsFile(env, o) {
  const d = await file(env, o, "stock-data/funds.json");
  if (!d) throw new Fail(404, "no_funds", "No fund data is on this site yet.");
  return d;
}
const fundReturns = r => Object.fromEntries(Object.entries(r || {}).map(([k, v]) => [k, round(v)]));
async function fundsList(env, o, q) {
  const D = await fundsFile(env, o), group = q.get("group") || "", category = q.get("category") || "", search = (q.get("q") || "").trim().toLowerCase();
  const sort = q.get("sort") || "assets", key = FUND_SORT[sort];
  if (!key) throw new Fail(400, "bad_sort", `sort must be one of ${Object.keys(FUND_SORT).join(", ")}`);
  const order = q.get("order") === "asc" ? 1 : -1;
  const pool = D.funds.filter(f => (!group || f.group === group) && (!category || (f.category || "") === category) &&
      (!search || [f.t, f.name, f.category, f.group, f.family].some(s => (s || "").toLowerCase().includes(search))))
    .sort((a, b) => { const x = key(a), y = key(b), hx = x != null, hy = y != null; if (!hx && !hy) return a.t.localeCompare(b.t);
      if (!hx) return 1; if (!hy) return -1; const d = typeof x === "string" ? x.localeCompare(y) : x - y; return order * d || a.t.localeCompare(b.t); });
  const limit = Math.max(1, Math.min(500, toNum(q.get("limit")) || 100)), offset = Math.max(0, toNum(q.get("offset")) || 0);
  const groups = [...new Set(D.funds.map(f => f.group).filter(Boolean))].sort(), categories = [...new Set(D.funds.map(f => f.category).filter(Boolean))].sort();
  return {as_of: D.as_of, facts_fetched: D.facts ?? null, total: pool.length, offset, limit, sort, order: order === 1 ? "asc" : "desc", groups, categories,
    results: pool.slice(offset, offset + limit).map(f => ({ticker: f.t, name: f.name, group: f.group, category: f.category, family: f.family,
      expense_ratio: round(f.expense), assets: round(f.assets, 2), yield: round(f.yield), inception: f.inception, returns: fundReturns(f.returns),
      volatility: round(f.vol), sharpe: round(f.sharpe), max_drawdown: round(f.max_drawdown), drawdown_from: f.dd_from ?? null, drawdown_to: f.dd_to ?? null}))};
}
async function fundOne(env, o, raw) {
  const D = await fundsFile(env, o), t = String(raw || "").toUpperCase(), f = D.funds.find(x => x.t === t);
  if (!f) throw new Fail(404, "unknown_fund", `No fund data for ${t}. List funds with ${BASE}/funds.`);
  return {as_of: D.as_of, facts_fetched: D.facts ?? null, fund: {
    ticker: f.t, name: f.name, group: f.group, category: f.category, family: f.family, legal_type: f.legal_type,
    expense_ratio: round(f.expense), assets: round(f.assets, 2), yield: round(f.yield), turnover: round(f.turnover),
    inception: f.inception, price: round(f.price, 4), returns: fundReturns(f.returns), volatility: round(f.vol), sharpe: round(f.sharpe),
    max_drawdown: round(f.max_drawdown), drawdown: {from: f.dd_from ?? null, to: f.dd_to ?? null},
    holdings: (f.holdings || []).map(([symbol, name, weight]) => ({symbol, name, weight: round(weight)})),
    allocation: f.allocation || {}, sectors: f.sectors || {}, bond_ratings: f.bond_ratings || {},
    bond_duration: round(f.bond_duration), bond_maturity: round(f.bond_maturity),
    monthly_total_return: D.months.map((month, i) => ({month, index: round(f.monthly?.[i] ?? null, 4)})).filter(x => x.index != null)}};
}

// --- economy (scripts/build_economy.py) ---
async function economyFile(env, o) {
  const d = await file(env, o, "stock-data/economy.json");
  if (!d) throw new Fail(404, "no_economy", "No economy data is on this site yet.");
  return d;
}

// --- markets (scripts/build_markets.py) ---
async function marketsFile(env, o) {
  const d = await file(env, o, "stock-data/markets.json");
  if (!d) throw new Fail(404, "no_markets", "No market data is on this site yet.");
  return d;
}

// --- shipping (scripts/build_chokepoints.py) ---
async function shippingFile(env, o) {
  const d = await file(env, o, "stock-data/chokepoints.json");
  if (!d) throw new Fail(404, "no_shipping", "No shipping data is on this site yet.");
  return d;
}

// --- bond expiries (scripts/build_bond_expiries.py) ---
function boolParam(v) {
  const s = String(v || "").trim().toLowerCase();
  return ["true", "1", "yes"].includes(s) ? true : ["false", "0", "no"].includes(s) ? false : null;
}
function bondIssuerSummary(pool) {
  const m = new Map();
  for (const r of pool) {
    let d = m.get(r.ticker);
    if (!d) { d = {ticker: r.ticker, name: r.name, bonds: 0, usd: 0, usdKnown: 0, held: 0, heldKnown: 0, nextDue: null, nextYear: r.maturity_year, nextKey: null}; m.set(r.ticker, d); }
    d.bonds += 1;
    if (r.amount_sold_usd != null) { d.usdKnown += 1; d.usd += r.amount_sold_usd; }
    if (r.held_by_us_funds_usd != null) { d.heldKnown += 1; d.held += r.held_by_us_funds_usd; }
    const key = r.due || `${r.maturity_year}-12-31`;
    if (d.nextKey === null || key < d.nextKey) { d.nextKey = key; d.nextDue = r.due; d.nextYear = r.maturity_year; }
  }
  return [...m.values()].map(d => ({ticker: d.ticker, name: d.name, bonds: d.bonds,
    amount_sold_usd: d.usdKnown ? round(d.usd, 2) : null, held_by_us_funds_usd: d.heldKnown ? round(d.held, 2) : null,
    next_due: d.nextDue, next_maturity_year: d.nextYear}))
    .sort((a, b) => String(a.next_due || `${a.next_maturity_year}-12-31`).localeCompare(String(b.next_due || `${b.next_maturity_year}-12-31`)) || a.ticker.localeCompare(b.ticker));
}
async function bondExpiries(env, o, q) {
  const d = await file(env, o, "stock-data/bond-expiries.json");
  if (!d) throw new Fail(404, "no_bonds", "No bond maturity data is on this site yet.");
  const rows = (d.bonds || []).map(r => ({ticker: r[0], name: r[1], due: r[2] ?? null, maturity_year: r[3], coupon: round(r[4], 4),
    floating_rate: !!r[5], convertible: !!r[6], currency: r[7] ?? null, amount_sold: round(r[8], 2), amount_sold_usd: round(r[9], 2),
    held_by_us_funds_usd: round(r[10], 2), price: round(r[11], 4), issuer: r[12] ?? null, in_default: !!r[13]}));
  const year = (q.get("year") || "").trim(), ticker = (q.get("ticker") || "").trim().toUpperCase(), search = (q.get("q") || "").trim().toLowerCase();
  const yearFrom = (q.get("year_from") || "").trim(), yearTo = (q.get("year_to") || "").trim();
  const couponMinRaw = (q.get("coupon_min") || "").trim(), couponMaxRaw = (q.get("coupon_max") || "").trim();
  const currency = (q.get("currency") || "").trim().toUpperCase();
  const convertible = boolParam(q.get("convertible")), floating = boolParam(q.get("floating")), inDefault = boolParam(q.get("in_default"));
  const sort = ["soonest", "amount", "held"].includes(q.get("sort")) ? q.get("sort") : "soonest";
  if (year && year !== "next12" && !/^\d{4}$/.test(year)) throw new Fail(400, "bad_year", "year must be next12 or a four-digit year.");
  for (const v of [yearFrom, yearTo]) if (v && !/^\d{4}$/.test(v)) throw new Fail(400, "bad_year", "year_from and year_to must be four-digit years.");
  const parseCoupon = raw => {
    if (!raw) return null;
    const n = toNum(raw);
    if (n === null || !Number.isFinite(n)) throw new Fail(400, "bad_coupon", "coupon_min and coupon_max must be numbers.");
    return n;
  };
  const couponMin = parseCoupon(couponMinRaw), couponMax = parseCoupon(couponMaxRaw);
  const asOf = d.as_of || null, addYears = (iso, n) => { const x = new Date(iso + "T00:00:00Z"); x.setUTCFullYear(x.getUTCFullYear() + n); return x.toISOString().slice(0, 10); };
  const end12 = year === "next12" && asOf ? addYears(asOf, 1) : null;
  const byDue = (a, b) => String(a.due || `${a.maturity_year}-12-31`).localeCompare(String(b.due || `${b.maturity_year}-12-31`)) || a.ticker.localeCompare(b.ticker);
  const pool = rows.filter(r => {
    if (year === "next12") { if (!end12 || !r.due || r.due < asOf || r.due > end12) return false; }
    else if (year && String(r.maturity_year) !== year) return false;
    if (yearFrom && r.maturity_year < +yearFrom) return false;
    if (yearTo && r.maturity_year > +yearTo) return false;
    if (ticker && r.ticker !== ticker) return false;
    if (convertible !== null && r.convertible !== convertible) return false;
    if (floating !== null && r.floating_rate !== floating) return false;
    if (currency && r.currency !== currency) return false;
    if (inDefault !== null && r.in_default !== inDefault) return false;
    if (couponMin !== null || couponMax !== null) {
      if (r.floating_rate || r.coupon == null) { if (floating !== true) return false; }
      else {
        if (couponMin !== null && r.coupon < couponMin) return false;
        if (couponMax !== null && r.coupon > couponMax) return false;
      }
    }
    if (search && ![r.ticker, r.name, r.issuer].some(x => String(x || "").toLowerCase().includes(search))) return false;
    return true;
  }).sort((a, b) => {
    if (sort === "amount" || sort === "held") {
      const x = sort === "amount" ? a.amount_sold_usd : a.held_by_us_funds_usd, y = sort === "amount" ? b.amount_sold_usd : b.held_by_us_funds_usd;
      const hx = x != null, hy = y != null; if (!hx && !hy) return byDue(a, b); if (!hx) return 1; if (!hy) return -1;
      return y - x || byDue(a, b);
    }
    return byDue(a, b);
  });
  const limit = Math.max(1, Math.min(500, toNum(q.get("limit")) || 100)), offset = Math.max(0, toNum(q.get("offset")) || 0);
  const out = {as_of: asOf, summary: d.summary || {}, years: d.years || [],
    filters: {year: year || null, year_from: yearFrom || null, year_to: yearTo || null, ticker: ticker || null,
      convertible, floating, in_default: inDefault, coupon_min: couponMin, coupon_max: couponMax,
      currency: currency || null, q: search || null, sort},
    total: pool.length, offset, limit, results: pool.slice(offset, offset + limit)};
  const view = (q.get("view") || "").trim().toLowerCase(), summary = (q.get("summary") || "").trim().toLowerCase();
  if (view === "issuers" || summary === "issuers") out.issuers = bondIssuerSummary(pool);
  return out;
}

// --- portfolio risk ---
function holdingsText(b) {
  if (typeof b.holdings === "string") return b.holdings;
  if (!Array.isArray(b.holdings) || !b.holdings.length) throw new Fail(400, "no_holdings", "Send holdings: a string (CSV, a broker export, or 'AAPL 100' lines) or a list of {ticker, shares|weight|value}.");
  const kinds = ["value", "weight", "shares"].filter(k => b.holdings.some(h => h[k] != null));
  if (kinds.length > 1) throw new Fail(400, "mixed_amounts", "Give every holding the same kind of amount: all shares, all weights, or all values.");
  const k = kinds[0]; return k ? `Ticker,${k === "value" ? "Value" : k === "weight" ? "Weight" : "Shares"}\n` + b.holdings.map(h => `${String(h.ticker || "").trim()},${h[k]}`).join("\n") : b.holdings.map(h => h.ticker).join(",");
}
async function risk(env, o, b) {
  const ctx = await riskCtx(env, o), R = RISK;
  let text = holdingsText(b), notes = [];
  const br = BROKERS.read(text); if (br?.error) throw new Fail(422, "not_positions", br.error, {broker: br.broker}); if (br) { text = br.text; notes.push(`Read as an export from ${br.broker}.`, ...br.notes); }
  const kind = ["weight", "shares", "value", "equal"].includes(b.amounts) ? b.amounts : "";
  const look = [252, 504, 756, 1260, 2520].includes(+b.window_days) ? +b.window_days : 756, conf = +b.confidence === .95 ? .95 : .99, bench = String(b.benchmark || "SPY").toUpperCase(), cut = Math.min(.9, Math.max(.2, toNum(b.group_threshold) ?? .5));
  if (!ctx.X[bench]) throw new Fail(400, "bad_benchmark", `${bench} isn't in the data.`);
  const hl = RUN.holdings(ctx, text, kind); if (hl.error) throw new Fail(422, "bad_holdings", hl.error, {unknown: hl.unknown || []});
  const load = t => { const {path, key} = RUN.file(ctx.IX, t); return file(env, o, `risk-data/${path}`).then(f => { f = f && key ? f[key] : f; if (!f) throw new Fail(500, "missing_prices", `No price file for ${t}.`); return RUN.decode(ctx, f); }); };
  const [r, bs] = await Promise.all([Promise.all(hl.w.t.map(load)), load(bench)]);
  const m = RUN.measure(ctx, hl, r, look); if (m.error) throw new Fail(422, "too_short", m.error);
  const A = m.A, value = toNum(b.account_value) || hl.w.value || 1e6, P = {value, bench: bs};
  RUN.work(ctx, A, P, {conf, cut});
  const ix = ctx.IX, date = i => { const x = ix.dates[i]; return x && `${x.slice(0, 4)}-${x.slice(4, 6)}-${x.slice(6)}`; }, K = R.FACTORS;
  const atRisk = c => Object.fromEntries(Object.entries(A.risk[c]).map(([k, v]) => [k === "hist" ? "historical" : k === "bent" ? "cornish_fisher" : k === "now" ? "filtered_historical" : k, {var: round(v.var), es: round(v.es), ...(v.bad ? {unreliable: true} : {})}]));
  const rec = x => x && {cagr: round(x.cagr), volatility: round(x.vol), sharpe: round(x.sharpe), sharpe_standard_error: round(x.sharpe_se), sortino: round(x.sortino), skew: round(x.skew), excess_kurtosis: round(x.kurt), max_drawdown: round(x.path?.worst), days: x.n};
  const shock = s => { const z = R.shock(A.Fc, A.beta, Object.fromEntries(Object.entries(s).map(([k, v]) => [K.indexOf(k), v])), true); return round(z.total); };
  if (hl.unknown.length) notes.push(`Not in the data, left out: ${hl.unknown.join(", ")}.`);
  if (A.left.length) notes.push(`Too new to measure (under 126 days), left out: ${A.left.join(", ")}.`);
  notes.push(...hl.got.notes.map(n => n.replace(/ If they are dollars or weights, change Amounts under Portfolio\./, " Send amounts: \"value\" or \"weight\" if they are dollars or weights.")));
  if (A.filled > .005) notes.push(`${round(A.filled * 100, 1)}% of the window had no price for some holdings; those days are simulated from factor exposures.`);
  return {
    as_of: date(ix.dates.length - 1), window: {days: look, from: date(A.a), to: date(ix.dates.length - 1)}, benchmark: bench, confidence: conf, account_value: value, account_value_assumed: !toNum(b.account_value) && !hl.w.value, notes,
    portfolio: {positions: A.H.length, gross_exposure: round(A.gross), net_exposure: round(A.net), cash: round(A.cash), effective_positions: round(A.names, 2),
      volatility: {selected: round(A.vol.lw), sample: round(A.vol.plain), recent_ewma: round(A.vol.now), factor_model: round(A.vol.factor), undiversified: round(A.alone)},
      diversification_ratio: round(A.ratio), average_correlation: A.H.length > 1 ? round(A.lw.corr) : null,
      value_at_risk: {"0.95": atRisk(.95), "0.975": atRisk(.975), "0.99": atRisk(.99)},
      vs_benchmark: {beta: round(A.b.beta), correlation: round(A.b.corr), tracking_error: round(A.b.te), active_return: round(A.b.active), benchmark_volatility: round(A.b.vol)},
      factors: {exposures: Object.fromEntries(K.map((k, i) => [k, {name: FACTOR[k], beta: round(A.reg.b[i]), t_stat: round(A.reg.t?.[i], 3), variance_share: round(A.parts[i])}])), unexplained_variance_share: round(A.own), r_squared: round(A.reg.r2)},
      var_backtest: A.test ? {days: A.test.days, expected_breaks: round(A.test.expect, 2), basel_zone_last_250_days: A.test.m?.now?.zone ?? null, breaks_last_250_days: A.test.m?.now?.year ?? null} : null,
      historical: {portfolio: rec(A.rec), benchmark: rec(A.recB)},
      crash_correlation: A.crash ? {usual: round(A.crash.usual), worst_months: round(A.crash.worst)} : null},
    positions: A.H.map((x, i) => ({ticker: x.t, name: A.meta[i][1], group: A.meta[i][2], type: A.meta[i][4], weight: round(x.w), value: round(x.w * value, 2), volatility: round(A.vols[i]), risk_share: round(A.share[i]), marginal_risk: round(A.marginal[i]),
      tail_loss_share: round(A.tail[i]), days_to_sell_20pct_volume: round(A.days[i], 3), factor_betas: Object.fromEntries(K.map((k, j) => [k, round(x.fit.b[j])])), factor_r_squared: round(x.fit.r2)})),
    sectors: Object.fromEntries(Object.entries(A.sect).map(([k, v]) => [k, {weight: round(v.w), risk_share: round(v.risk)}])),
    groups: A.groups.map(g => ({holdings: g.at.map(i => A.H[i].t), kind: g.kind, weight: round(g.w), risk_share: round(g.risk), average_correlation: round(g.usual), crash_correlation: round(g.rough)})),
    correlation: {tickers: A.H.map(x => x.t), matrix: A.corr.map(r => Array.from(r, v => round(v, 4)))},
    stress_tests: {historical: A.past.map(p => ({scenario: p.n, from: date(p.i), to: date(p.j), portfolio_return: round(p.total), benchmark_return: round(p.b), estimated_share: round(p.proxied)})),
      factor_shocks: RUN.SHOCKS.map(([n, s]) => ({scenario: n, portfolio_return: shock(s)}))},
  };
}

// --- search and meta ---
async function search(env, o, q) {
  const ix = await stockIndex(env, o), s = (q.get("q") || "").trim().toUpperCase(), limit = Math.max(1, Math.min(50, toNum(q.get("limit")) || 10));
  if (!s) throw new Fail(400, "no_query", "Give q, a ticker or part of a company name.");
  const alias = ix.alias[s], key = RUN.squash(s), exact = ix.list.filter(r => r[0] === s || r[0] === alias || RUN.squash(r[0]) === key), starts = ix.list.filter(r => r[0].startsWith(s) && !exact.includes(r)), names = ix.list.filter(r => !exact.includes(r) && !starts.includes(r) && r[1].toUpperCase().includes(s));
  return {query: s, results: [...exact, ...starts, ...names].slice(0, limit).map(([ticker, name, industry, cap]) => ({ticker, name, industry, market_cap_usd: cap}))};
}
async function meta(env, o) {
  const ix = await stockIndex(env, o), ctx = await riskCtx(env, o), fd = await file(env, o, "stock-data/funds.json"),
    ec = await file(env, o, "stock-data/economy.json"), sc = await file(env, o, "stock-data/chokepoints.json"),
    be = await file(env, o, "stock-data/bond-expiries.json"), mk = await file(env, o, "stock-data/markets.json");
  return {version: V, data_as_of: {prices: ix.prices, filings: ix.filings, news: ix.news ?? null, transcripts: ix.transcripts ?? null, portfolio_prices: ctx.IX.prices, factors: ctx.IX.factors_to},
    companies: ix.list.length, portfolio_assets: ctx.IX.assets.length,
    funds: fd ? {count: fd.funds.length, prices: fd.as_of, facts_fetched: fd.facts ?? null} : null,
    economy: ec ? {as_of: ec.as_of ?? null, fetched: ec.fetched ?? null} : null,
    shipping: sc ? {as_of: sc.as_of ?? null, fetched: sc.fetched ?? null, chokepoints: (sc.chokepoints || []).length} : null,
    bond_expiries: be ? {as_of: be.as_of ?? null, bonds: be.summary?.bonds ?? (be.bonds || []).length} : null,
    markets: mk ? {as_of: mk.as_of ?? null, sectors: (mk.sectors || []).length, industries: (mk.industries || []).length} : null,
    lenses: LENSES, metrics: Object.fromEntries(Object.entries(ix.metrics).map(([k, [lens, name, format, higher]]) => [k, {name, lens, format, higher_is_better: higher}])), banks_only_metrics: ix.banks_only,
    stock_sections: Object.keys(SECTIONS), factors: FACTOR, benchmarks: ["SPY", "VTI", "QQQ", "IWM", "ACWI", "AGG"], brokers: BROKERS.GUIDES.map(([id, name]) => ({id, name}))};
}
const ENDPOINTS = [
  ["GET", `${BASE}/meta`, "Data dates, lenses, metric definitions, sections, factors"],
  ["GET", `${BASE}/search?q=apple&limit=10`, "Find tickers by ticker or company name"],
  ["GET", `${BASE}/stocks/{ticker}`, "A company: profile, price, figures, metrics with percentiles, lens scores, returns, findings"],
  ["GET", `${BASE}/stocks/{ticker}/{section}`, "summary, profile, financials, valuation, prices?days=N, peers, filings, news, transcripts, insiders, institutions, liquidity, short, dark, congress, fund_holders, analysts, predictions, quality, raw"],
  ["GET", `${BASE}/rankings?lens=value&vs=peer&sector=Technology&min_market_cap=2e9&sort=score&order=desc&limit=50&offset=0`, "Companies ranked by a lens, metric, size or return"],
  ["GET", `${BASE}/funds?group=Bonds&category=Intermediate%20Core%20Bond&q=agg&sort=return_1y&order=desc&limit=50&offset=0`, "Funds and ETFs: expenses, size, yield, returns and risk"],
  ["GET", `${BASE}/funds/{ticker}`, "One fund: facts, top holdings, allocation, bond ratings and monthly total-return index"],
  ["GET", `${BASE}/economy`, "US economy: Treasury yield curve, policy rate, inflation, jobs, growth and market indicators"],
  ["GET", `${BASE}/markets`, "Market heat maps, sector and industry returns, movers, factor performance, breadth and summary"],
  ["GET", `${BASE}/shipping`, "Daily ship traffic and cargo volume through major maritime chokepoints"],
  ["GET", `${BASE}/bond-expiries?year=2027&year_from=2027&year_to=2030&convertible=true&floating=false&in_default=false&coupon_min=2&coupon_max=6&currency=USD&ticker=AAPL&q=&sort=amount&view=issuers&limit=100&offset=0`, "Bonds of listed companies due today or later: filter by maturity year or range, coupon range, currency, convertible, floating, default and company; per-issuer totals with view=issuers"],
  ["GET", `${BASE}/intraday/{ticker}`, "Latest quote and one day of 5-minute bars (also /quote/{ticker}); may be delayed"],
  ["POST", `${BASE}/portfolio/risk`, "Body {holdings, amounts?, account_value?, window_days?, confidence?, benchmark?}: the full risk report"],
];

export async function api(request, env) {
  const url = new URL(request.url), path = url.pathname.replace(/\/+$/, ""), o = url.origin;
  if (request.method === "OPTIONS") return new Response(null, {status: 204, headers: HEAD});
  try {
    if (path === "/api" || path === BASE) return json({name: "AlphaBox API", version: V, endpoints: ENDPOINTS.map(([method, path, what]) => ({method, path, what}))});
    if (!path.startsWith(BASE + "/")) throw new Fail(404, "not_found", `Unknown path. See /api for the endpoints.`);
    const p = path.slice(BASE.length + 1).split("/").map(decodeURIComponent);
    if (p[0] === "portfolio" && p[1] === "risk" && p.length === 2) {
      if (request.method !== "POST") throw new Fail(405, "method", "POST a JSON body to this endpoint.");
      const text = await request.text(); if (text.length > 2e6) throw new Fail(413, "too_large", "Body over 2 MB.");
      let body; try { body = JSON.parse(text); } catch { throw new Fail(400, "bad_json", "The body isn't valid JSON."); }
      return json(await risk(env, o, body || {}), 200, {"Cache-Control": "no-store"});
    }
    if (request.method !== "GET" && request.method !== "HEAD") throw new Fail(405, "method", "Only GET here.");
    if (p[0] === "meta" && p.length === 1) return json(await meta(env, o));
    if (p[0] === "search" && p.length === 1) return json(await search(env, o, url.searchParams));
    if (p[0] === "rankings" && p.length === 1) return json(await rankings(env, o, url.searchParams));
    if (p[0] === "funds" && p.length === 1) return json(await fundsList(env, o, url.searchParams));
    if (p[0] === "funds" && p.length === 2) return json(await fundOne(env, o, p[1]));
    if (p[0] === "economy" && p.length === 1) return json(await economyFile(env, o));
    if (p[0] === "markets" && p.length === 1) return json(await marketsFile(env, o));
    if (p[0] === "shipping" && p.length === 1) return json(await shippingFile(env, o));
    if (p[0] === "bond-expiries" && p.length === 1) return json(await bondExpiries(env, o, url.searchParams));
    if ((p[0] === "intraday" || p[0] === "quote") && p.length === 2) {
      const {c, ticker} = await stock(env, o, p[1]);
      const out = await INTRADAY.quote({t: c?.t || ticker, name: c?.name || null}, url.searchParams, {origin: o});
      if (!out.ok) throw new Fail(out.status, out.code, out.message, out.more);
      return json(out.body, 200, {"Cache-Control": out.cacheControl || INTRADAY.CACHE_CONTROL});
    }
    if (p[0] === "stocks" && (p.length === 2 || p.length === 3)) {
      const sec = p[2] || "summary"; if (!SECTIONS[sec]) throw new Fail(404, "unknown_section", `Sections: ${Object.keys(SECTIONS).join(", ")}`);
      const {ix, c} = await stock(env, o, p[1]); return json(SECTIONS[sec](ix, c, url.searchParams));
    }
    throw new Fail(404, "not_found", "Unknown path. See /api for the endpoints.");
  } catch (e) {
    if (e instanceof Fail) return fail(e.status, e.code, e.message, e.more);
    console.error(e); return fail(500, "internal", "Something went wrong working this out.");
  }
}
