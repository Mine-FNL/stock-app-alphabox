// Intraday quotes for the JSON API (cloudflare/api.js). The Worker fetches one day of 5-minute bars from Yahoo Finance's
// public chart endpoint (unofficial, may be delayed or rate limited), compacts the answer and caches it for a minute in
// Cloudflare's cache. No key, no storage. The page (web/intraday.js) loads it only when the reader asks.
"use strict";
const INTRADAY = (() => {
  const HOSTS = ["query2.finance.yahoo.com", "query1.finance.yahoo.com"];
  const INTERVALS = ["1m", "5m", "15m", "30m", "60m"];
  const DEFAULT_INTERVAL = "5m";
  const DEFAULT_TIMEOUT_MS = 5000;
  const ATTEMPTS_PER_HOST = 2;
  const CACHE_CONTROL = "public, max-age=60";
  const HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/json,text/plain,*/*"
  };

  const finite = v => typeof v === "number" && Number.isFinite(v);
  const num = v => v == null || v === "" || typeof v === "boolean" ? null : Number.isFinite(+v) ? +v : null;
  const round = (v, d = 4) => finite(v) ? +v.toFixed(d) : null;
  const fail = (status, code, message, more) => ({ok: false, status, code, message, ...(more ? {more} : {})});

  // The site's tickers use a dot for a share class where Yahoo uses a dash (BRK.B -> BRK-B).
  function yahooSymbol(ticker) {
    return String(ticker || "").toUpperCase().replace(/\./g, "-");
  }
  function normalizeInterval(raw) {
    const v = raw == null || raw === "" ? DEFAULT_INTERVAL : String(raw);
    return INTERVALS.includes(v) ? v : null;
  }

  // Trading periods: meta.tradingPeriods holds the periods of the bar day (pre, regular, post); currentTradingPeriod is the
  // next or current session and serves as a fallback when tradingPeriods is absent. Returns flat [start, end] pairs.
  function intervals(v) {
    const out = [];
    const walk = x => {
      if (Array.isArray(x)) x.forEach(walk);
      else if (x && typeof x === "object" && x.start != null && x.end != null) {
        const a = num(x.start), b = num(x.end);
        if (finite(a) && finite(b)) out.push([a, b]);
      }
    };
    walk(v);
    return out;
  }
  function periodsOf(meta) {
    const tp = meta && meta.tradingPeriods, cur = meta && meta.currentTradingPeriod;
    let pre = tp ? intervals(tp.pre) : [], regular = tp ? intervals(tp.regular) : [], post = tp ? intervals(tp.post) : [];
    if (!pre.length && !regular.length && !post.length && cur) {
      pre = intervals(cur.pre); regular = intervals(cur.regular); post = intervals(cur.post);
    }
    return {pre, regular, post};
  }
  // 0 regular, 1 pre-market, 2 after hours. Unknown bars count as regular.
  function sessionFor(t, periods) {
    const inside = list => list.some(([a, b]) => t >= a && t < b);
    if (inside(periods.regular)) return 0;
    if (inside(periods.pre)) return 1;
    if (inside(periods.post)) return 2;
    return 0;
  }
  function deriveMarketState(meta, nowSec) {
    const cur = meta && meta.currentTradingPeriod;
    if (!cur || !finite(nowSec)) return "CLOSED";
    const inRange = p => p && finite(+p.start) && finite(+p.end) && nowSec >= +p.start && nowSec < +p.end;
    if (inRange(cur.regular)) return "REGULAR";
    if (inRange(cur.pre)) return "PRE";
    if (inRange(cur.post)) return "POST";
    return "CLOSED";
  }
  function extended(meta, prefix, base) {
    const price = num(meta[prefix + "Price"]);
    if (price == null) return null;
    let change = num(meta[prefix + "Change"]);
    if (change == null && finite(base)) change = price - base;
    let pct = null;
    if (finite(change) && finite(base) && base > 0) pct = change / base;
    else {
      const metaPct = num(meta[prefix + "ChangePercent"]);
      if (metaPct != null) pct = metaPct / 100;
    }
    if (change == null && finite(pct) && finite(base)) change = base * pct;
    return {price: round(price), change: round(change), changePct: round(pct, 6)};
  }

  // Yahoo's chart result -> the compact answer the page and API use. Null when there are no usable bars.
  function parseChart(payload, opts = {}) {
    const ticker = opts.ticker || null, providedName = opts.name || null;
    const chart = payload && payload.chart;
    if (!chart || chart.error || !Array.isArray(chart.result) || !chart.result[0]) return null;
    const result = chart.result[0], meta = result.meta;
    if (!meta) return null;
    const ts = Array.isArray(result.timestamp) ? result.timestamp : [];
    const quote = result.indicators && Array.isArray(result.indicators.quote) ? result.indicators.quote[0] : null;
    const periods = periodsOf(meta), bars = {t: [], o: [], h: [], l: [], c: [], v: [], s: []};
    for (let i = 0; i < ts.length; i++) {
      const t = num(ts[i]);
      const o = num(quote?.open?.[i]), h = num(quote?.high?.[i]), l = num(quote?.low?.[i]), c = num(quote?.close?.[i]);
      if (!finite(t) || ![o, h, l, c].every(finite)) continue;
      const at = Math.round(t), v = num(quote?.volume?.[i]);
      bars.t.push(at); bars.o.push(round(o)); bars.h.push(round(h)); bars.l.push(round(l)); bars.c.push(round(c));
      bars.v.push(v == null ? null : Math.round(v));
      bars.s.push(sessionFor(at, periods));
    }
    if (!bars.t.length) return null;
    const regular = bars.s.map((kind, i) => kind === 0 ? i : -1).filter(i => i >= 0);
    const idx = regular.length ? regular : bars.t.map((_, i) => i), last = idx[idx.length - 1];
    const price = num(meta.regularMarketPrice) ?? bars.c[last];
    const previousClose = num(meta.previousClose) ?? num(meta.chartPreviousClose);
    const rawChange = finite(price) && finite(previousClose) ? price - previousClose : null;
    const change = round(rawChange);
    const changePct = finite(rawChange) && finite(previousClose) && previousClose > 0 ? round(rawChange / previousClose, 6) : null;
    const open = num(meta.regularMarketOpen) ?? bars.o[idx[0]];
    const high = num(meta.regularMarketDayHigh) ?? Math.max(...idx.map(i => bars.h[i]));
    const low = num(meta.regularMarketDayLow) ?? Math.min(...idx.map(i => bars.l[i]));
    let volume = num(meta.regularMarketVolume);
    if (volume != null && finite(volume)) volume = Math.round(volume);
    else {
      const vols = idx.map(i => bars.v[i]).filter(finite);
      volume = vols.length ? vols.reduce((a, b) => a + b, 0) : null;
    }
    const quoteTime = num(meta.regularMarketTime) != null ? Math.round(num(meta.regularMarketTime)) : bars.t[last];
    const timezone = (typeof meta.exchangeTimezoneName === "string" && meta.exchangeTimezoneName) ||
      (typeof meta.timezone === "string" && meta.timezone) || null;
    const exchange = meta.fullExchangeName || meta.exchangeName || null;
    const name = meta.longName || meta.shortName || providedName || null;
    const preMarket = extended(meta, "preMarket", previousClose);
    const postMarket = extended(meta, "postMarket", finite(price) ? price : previousClose);
    const marketState = typeof meta.marketState === "string" && meta.marketState ? meta.marketState
      : deriveMarketState(meta, opts.nowSec != null ? opts.nowSec : Math.floor(Date.now() / 1000));
    return {
      ticker: ticker || meta.symbol || null,
      name, currency: meta.currency || null, exchange, marketState, timezone,
      price: round(price), previousClose: round(previousClose), change, changePct,
      open: round(open), high: round(high), low: round(low), volume,
      preMarket, postMarket, quoteTime, bars
    };
  }

  async function fetchOnce(url, timeoutMs, fetchFn) {
    const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
    let timer;
    const timeout = new Promise((_, reject) => {
      timer = setTimeout(() => {
        if (controller) { try { controller.abort(); } catch { /* already aborted */ } }
        const e = new Error("timed out"); e.name = "AbortError"; reject(e);
      }, timeoutMs);
    });
    try {
      const res = await Promise.race([
        fetchFn(url, {method: "GET", headers: HEADERS, ...(controller ? {signal: controller.signal} : {})}),
        timeout
      ]);
      return {res};
    } catch (error) {
      return {error};
    } finally {
      clearTimeout(timer);
    }
  }

  // Try the hosts in turn. Rate limits move straight to the next host; network errors and timeouts do too; server errors
  // and unreadable answers get one retry on the same host first.
  async function fetchYahoo(symbol, interval, opts = {}) {
    const fetchFn = opts.fetch || fetch, timeoutMs = opts.timeoutMs ?? DEFAULT_TIMEOUT_MS;
    const hosts = opts.hosts || HOSTS, attempts = Math.max(1, opts.attempts ?? ATTEMPTS_PER_HOST);
    let last = {kind: "network", status: null};
    for (const host of hosts) {
      const url = `https://${host}/v8/finance/chart/${encodeURIComponent(symbol)}?range=1d&interval=${encodeURIComponent(interval)}&includePrePost=true`;
      for (let a = 0; a < attempts; a++) {
        const {res, error} = await fetchOnce(url, timeoutMs, fetchFn);
        if (error) { last = {kind: error && error.name === "AbortError" ? "timeout" : "network", status: null}; break; }
        const status = res && typeof res.status === "number" ? res.status : 0;
        if (res && res.ok) {
          try { return {ok: true, data: JSON.parse(await res.text()), host}; }
          catch { last = {kind: "bad", status}; if (a + 1 < attempts) continue; break; }
        }
        if (status === 404) return {ok: false, kind: "not_found", status};
        if (status === 429 || status === 403) { last = {kind: "rate", status}; break; }
        last = {kind: "http", status};
        if (status >= 500 || status === 408) { if (a + 1 < attempts) continue; break; }
        break;
      }
    }
    return {ok: false, kind: last.kind, status: last.status};
  }

  // company: {t, name}; query: URLSearchParams (optional interval); opts: origin, fetch, cache, timeoutMs, hosts, attempts,
  // nowSec (all optional; tests pass them). Successful answers are cached for a minute per ticker and interval.
  async function quote(company, query, opts = {}) {
    if (!company || !(company.t || company.ticker)) return fail(400, "bad_ticker", "Give a ticker.");
    const ticker = String(company.t || company.ticker).toUpperCase();
    const rawInterval = query && typeof query.get === "function" ? query.get("interval") : (query && query.interval);
    const interval = normalizeInterval(rawInterval);
    if (!interval) return fail(400, "bad_interval", `interval must be one of ${INTERVALS.join(", ")}.`);
    const origin = String(opts.origin || "https://stock-app.local").replace(/\/+$/, "");
    const cache = opts.cache !== undefined ? opts.cache
      : (typeof caches !== "undefined" && caches && caches.default ? caches.default : null);
    const key = new Request(`${origin}/api/v1/intraday/${encodeURIComponent(ticker)}?interval=${encodeURIComponent(interval)}`, {method: "GET"});
    if (cache) {
      try {
        const hit = await cache.match(key);
        if (hit) return {ok: true, body: await hit.json(), cacheControl: CACHE_CONTROL, cached: true};
      } catch { /* cache is best effort */ }
    }
    const got = await fetchYahoo(yahooSymbol(ticker), interval, opts);
    if (!got.ok) {
      if (got.kind === "not_found") return fail(404, "no_intraday_data", "No intraday data for this company.");
      if (got.kind === "rate") return fail(502, "upstream_rate_limited", "Intraday quotes aren't available right now.");
      return fail(502, "upstream_unavailable", "Intraday quotes aren't available right now.");
    }
    if (!got.data || typeof got.data !== "object" || !got.data.chart) return fail(502, "upstream_unavailable", "Intraday quotes aren't available right now.");
    if (got.data.chart.error) return fail(404, "no_intraday_data", "No intraday data for this company.");
    const body = parseChart(got.data, {ticker, name: company.name || null, nowSec: opts.nowSec != null ? opts.nowSec : Math.floor(Date.now() / 1000)});
    if (!body) return fail(404, "no_intraday_data", "No intraday data for this company.");
    if (cache) {
      try {
        await cache.put(key, new Response(JSON.stringify(body), {status: 200, headers: {"Content-Type": "application/json; charset=utf-8", "Cache-Control": CACHE_CONTROL}}));
      } catch { /* cache is best effort */ }
    }
    return {ok: true, body, cacheControl: CACHE_CONTROL, cached: false};
  }

  return {HOSTS, INTERVALS, DEFAULT_INTERVAL, DEFAULT_TIMEOUT_MS, CACHE_CONTROL, yahooSymbol, normalizeInterval,
    periodsOf, sessionFor, deriveMarketState, parseChart, fetchYahoo, quote};
})();
if (typeof module !== "undefined") module.exports = INTRADAY;
