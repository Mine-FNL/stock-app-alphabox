"""Intraday quotes: the Yahoo chart parser and proxy (cloudflare/intraday.js), the API route (cloudflare/api.js) and the
Research Price screen's formats (web/intraday.js). All network calls are mocked."""
import datetime as dt
import json
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[1]
JS_API = ROOT / "cloudflare/api.js"


def node(js, data=None, flags=()):
    r = subprocess.run(["node", *flags, "-e", js], cwd=ROOT, input=json.dumps(data) if data is not None else None,
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def js_json(js, data=None, flags=()):
    out = node(js, data, flags)
    return json.loads(out)


def epoch(y, m, d, h=0, mi=0):
    return int(dt.datetime(y, m, d, h, mi, tzinfo=dt.timezone.utc).timestamp())


def yahoo_fixture():
    pre0, pre1 = epoch(2026, 12, 23, 9, 0), epoch(2026, 12, 23, 9, 5)
    reg0, reg1, reg2 = epoch(2026, 12, 23, 14, 30), epoch(2026, 12, 23, 14, 35), epoch(2026, 12, 23, 20, 55)
    post0, post1 = epoch(2026, 12, 23, 21, 5), epoch(2026, 12, 24, 0, 55)
    meta = {
        "currency": "USD", "symbol": "AAPL", "exchangeName": "NMS", "fullExchangeName": "NasdaqGS",
        "exchangeTimezoneName": "America/New_York", "timezone": "EST", "longName": "Apple Inc.", "shortName": "Apple Inc.",
        "previousClose": 341.54, "chartPreviousClose": 341.54,
        "regularMarketPrice": 342.43, "regularMarketTime": epoch(2026, 12, 23, 20, 59),
        "regularMarketDayHigh": 343.108, "regularMarketDayLow": 340.38, "regularMarketVolume": 24339573,
        "tradingPeriods": {
            "pre": [[{"start": epoch(2026, 12, 23, 9, 0), "end": epoch(2026, 12, 23, 14, 30)}]],
            "regular": [[{"start": epoch(2026, 12, 23, 14, 30), "end": epoch(2026, 12, 23, 21, 0)}]],
            "post": [[{"start": epoch(2026, 12, 23, 21, 0), "end": epoch(2026, 12, 24, 1, 0)}]],
        },
        "currentTradingPeriod": {
            "pre": {"start": epoch(2026, 12, 24, 9, 0), "end": epoch(2026, 12, 24, 14, 30)},
            "regular": {"start": epoch(2026, 12, 24, 14, 30), "end": epoch(2026, 12, 24, 18, 0)},
            "post": {"start": epoch(2026, 12, 24, 18, 0), "end": epoch(2026, 12, 25, 1, 0)},
        },
    }
    timestamps = [pre0, pre1, reg0, reg1, reg0 + 300, reg2, post0, post1]
    quote = {
        "open": [341.3, 341.5, 341.9, 342.0, 342.1, 342.2, 342.4, 342.45],
        "high": [341.4, 341.6, 342.2, 342.3, 342.4, 342.6, 342.6, 342.5],
        "low": [341.2, 341.4, 341.8, 341.9, 342.0, 342.0, 342.3, 342.4],
        "close": [341.3, 341.5, 342.0, 342.1, None, 342.43, 342.5, 342.47],
        "volume": [0, 100, 1000, 1200, None, 500, None, 250],
    }
    return {"chart": {"result": [{"meta": meta, "timestamp": timestamps, "indicators": {"quote": [quote]}}], "error": None}}


def test_yahoo_symbol_intervals_and_periods():
    got = js_json(r"""
const I = require("./cloudflare/intraday.js");
console.log(JSON.stringify({
  symbols: [I.yahooSymbol("BRK.B"), I.yahooSymbol("bf.b"), I.yahooSymbol("AAPL")],
  intervals: [I.normalizeInterval(null), I.normalizeInterval(""), I.normalizeInterval("5m"),
              I.normalizeInterval("15m"), I.normalizeInterval("2m")],
  statePre: I.deriveMarketState({currentTradingPeriod: {pre: {start: 1, end: 2}, regular: {start: 2, end: 3}, post: {start: 3, end: 4}}}, 1.5),
  stateRegular: I.deriveMarketState({currentTradingPeriod: {regular: {start: 2, end: 3}}}, 2.5),
  statePost: I.deriveMarketState({currentTradingPeriod: {regular: {start: 2, end: 3}, post: {start: 3, end: 4}}}, 3.5),
  stateClosed: I.deriveMarketState({currentTradingPeriod: {regular: {start: 2, end: 3}, post: {start: 3, end: 4}}}, 4.5),
  stateNone: I.deriveMarketState({}, 4.5),
}));
""")
    assert got["symbols"] == ["BRK-B", "BF-B", "AAPL"]
    assert got["intervals"] == ["5m", "5m", "5m", "15m", None]
    assert got["statePre"] == "PRE" and got["stateRegular"] == "REGULAR"
    assert got["statePost"] == "POST" and got["stateClosed"] == "CLOSED" and got["stateNone"] == "CLOSED"


def test_parse_chart_compacts_and_marks_sessions():
    fixture = yahoo_fixture()
    data = {"payload": fixture, "now": epoch(2026, 12, 24, 10, 0)}
    got = js_json(r"""
const fs = require("fs"), I = require("./cloudflare/intraday.js");
const D = JSON.parse(fs.readFileSync(0, "utf8"));
const body = I.parseChart(D.payload, {ticker: "AAPL", name: "Fallback", nowSec: D.now});
console.log(JSON.stringify({body, keys: Object.keys(body).sort()}));
""", data)
    body = got["body"]
    assert set(got["keys"]) == {"bars", "change", "changePct", "currency", "exchange", "high", "low", "marketState", "name",
                                "open", "postMarket", "preMarket", "previousClose", "price", "quoteTime", "ticker", "timezone", "volume"}
    assert body["ticker"] == "AAPL" and body["name"] == "Apple Inc." and body["currency"] == "USD"
    assert body["exchange"] == "NasdaqGS" and body["timezone"] == "America/New_York"
    assert body["marketState"] == "PRE"           # currentTradingPeriod is 24 Dec; now is 05:00 New York, in pre-market
    assert body["price"] == 342.43 and body["previousClose"] == 341.54
    assert body["change"] == 0.89 and body["changePct"] == 0.002606
    assert body["open"] == 341.9                 # no regularMarketOpen in meta: first regular-session bar
    assert body["high"] == 343.108 and body["low"] == 340.38 and body["volume"] == 24339573
    assert body["quoteTime"] == epoch(2026, 12, 23, 20, 59)
    assert body["preMarket"] is None and body["postMarket"] is None
    bars = body["bars"]
    assert len(bars["t"]) == 7 and None not in bars["c"]        # the bar with no close is dropped
    assert bars["s"] == [1, 1, 0, 0, 0, 2, 2]
    assert bars["v"] == [0, 100, 1000, 1200, 500, None, 250]    # missing volume stays null, not zero
    assert bars["o"][0] == 341.3 and bars["h"][-1] == 342.5 and bars["l"][-1] == 342.4 and bars["c"][-1] == 342.47


def test_parse_chart_extended_hours_name_fallbacks_and_states():
    fixture = yahoo_fixture()
    meta = fixture["chart"]["result"][0]["meta"]
    meta.update({"preMarketPrice": 341.8, "preMarketChange": 0.26, "postMarketPrice": 342.75, "postMarketChange": 0.32})
    del meta["longName"], meta["shortName"], meta["fullExchangeName"], meta["exchangeTimezoneName"]
    meta["marketState"] = "POST"
    data = {"payload": fixture, "now": epoch(2026, 12, 24, 10, 0)}
    got = js_json(r"""
const fs = require("fs"), I = require("./cloudflare/intraday.js");
const D = JSON.parse(fs.readFileSync(0, "utf8"));
const body = I.parseChart(D.payload, {ticker: "AAPL", name: "Apple Inc. (site)", nowSec: D.now});
// only prices in meta, and no day figures: change and percent worked out from the previous close and the last close
const m2 = JSON.parse(JSON.stringify(D.payload.chart.result[0].meta));
m2.preMarketPrice = 341.8; m2.preMarketChange = null; m2.preMarketChangePercent = null;
m2.postMarketPrice = 342.75; m2.postMarketChange = null; m2.postMarketChangePercent = null;
delete m2.regularMarketPrice; delete m2.regularMarketTime; delete m2.regularMarketDayHigh;
delete m2.regularMarketDayLow; delete m2.regularMarketVolume;
const only = I.parseChart({chart: {result: [{meta: m2, timestamp: [D.payload.chart.result[0].timestamp[2]],
  indicators: {quote: [{open: [341.9], high: [342.2], low: [341.8], close: [342.0], volume: [1000]}]}}]}},
  {ticker: "AAPL", name: null, nowSec: D.now});
// percent-only fallback when there is no base
const m3 = {currency: "USD", symbol: "X", regularMarketPrice: 10, previousClose: null,
  preMarketPrice: 9.5, preMarketChangePercent: 5, tradingPeriods: {regular: [[{start: 0, end: 100}]]}};
const pctOnly = I.parseChart({chart: {result: [{meta: m3, timestamp: [50],
  indicators: {quote: [{open: [10], high: [10], low: [10], close: [10], volume: [1]}]}}]}}, {ticker: "X"});
const noBars = I.parseChart({chart: {result: [{meta: m3, timestamp: [], indicators: {quote: [{open: [], high: [], low: [], close: [], volume: []}]}}]}}, {ticker: "X"});
const chartError = I.parseChart({chart: {result: null, error: {code: "Not Found", description: "No data found"}}}, {ticker: "X"});
console.log(JSON.stringify({body, only, pctOnly, noBars, chartError}));
""", data)
    body = got["body"]
    assert body["name"] == "Apple Inc. (site)"
    assert body["exchange"] == "NMS" and body["timezone"] == "EST" and body["marketState"] == "POST"
    assert body["preMarket"] == {"price": 341.8, "change": 0.26, "changePct": 0.000761}
    assert body["postMarket"] == {"price": 342.75, "change": 0.32, "changePct": 0.000934}
    only = got["only"]
    assert only["preMarket"]["price"] == 341.8 and only["preMarket"]["change"] == 0.26
    assert only["preMarket"]["changePct"] == 0.000761
    assert only["postMarket"]["price"] == 342.75 and only["postMarket"]["change"] == 0.75
    assert only["postMarket"]["changePct"] == 0.002193
    assert only["high"] == 342.2 and only["low"] == 341.8 and only["open"] == 341.9 and only["volume"] == 1000
    assert only["price"] == 342.0 and only["quoteTime"] == epoch(2026, 12, 23, 14, 30)
    assert got["pctOnly"]["preMarket"]["changePct"] == 0.05 and got["pctOnly"]["preMarket"]["change"] is None
    assert got["noBars"] is None and got["chartError"] is None


def test_fetch_fallback_retry_timeout_and_errors():
    fixture = yahoo_fixture()
    data = {"payload": fixture, "now": epoch(2026, 12, 24, 10, 0)}
    got = js_json(r"""
(async () => {
const fs = require("fs"), I = require("./cloudflare/intraday.js");
const D = JSON.parse(fs.readFileSync(0, "utf8"));
const jsonRes = (status, body) => new Response(typeof body === "string" ? body : JSON.stringify(body),
  {status, headers: {"content-type": "application/json"}});
const q = (opts) => I.quote({t: "AAPL", name: "APPLE INC"}, new URLSearchParams(""), {origin: "https://stock-app.test",
  nowSec: D.now, cache: null, ...opts});
const out = {};
const norm = r => r.ok ? {ok: true, ticker: r.body.ticker, cached: r.cached, cc: r.cacheControl}
                       : {ok: false, status: r.status, code: r.code, message: r.message};

// 1. query2 rate limited -> query1 works; URL and headers checked
{
  const calls = [];
  const fetch = async (url, opts) => { calls.push({url, ua: opts.headers["User-Agent"], signal: !!opts.signal});
    return url.includes("query2.") ? jsonRes(429, "rate") : jsonRes(200, D.payload); };
  const r = await q({fetch});
  out.fallback = {...norm(r), calls};
}
// 2. server error on query2 retried on the same host before falling back
{
  const calls = [];
  const fetch = async (url) => { calls.push(url); return calls.length === 1 ? jsonRes(500, "err") : jsonRes(200, D.payload); };
  out.retry = {...norm(await q({fetch})), calls: calls.length, host2: calls[1].includes("query2.")};
}
// 3. network error on query2 -> query1
{
  const calls = [];
  const fetch = async (url) => { calls.push(url); if (url.includes("query2.")) throw new TypeError("network down"); return jsonRes(200, D.payload); };
  out.network = {...norm(await q({fetch})), calls: calls.length};
}
// 4. timeout on query2 -> query1
{
  const calls = [];
  const fetch = (url, opts) => { calls.push(url); if (url.includes("query2.")) return new Promise((_, reject) => {
      opts.signal.addEventListener("abort", () => reject(Object.assign(new Error("aborted"), {name: "AbortError"}))); });
    return Promise.resolve(jsonRes(200, D.payload)); };
  const t0 = Date.now();
  const r = await q({fetch, timeoutMs: 25});
  out.timeoutFallback = {...norm(r), calls: calls.length, fast: Date.now() - t0 < 1000};
}
// 5. both hosts rate limited
{
  const calls = [];
  const fetch = async (url) => { calls.push(url); return jsonRes(429, "rate"); };
  out.rate = {...norm(await q({fetch})), calls: calls.length};
}
// 6. both hosts time out
{
  const calls = [], signals = [];
  const fetch = (url, opts) => { calls.push(url); signals.push(opts.signal); return new Promise(() => {}); };
  const t0 = Date.now();
  const r = await q({fetch, timeoutMs: 15});
  out.timeout = {...norm(r), calls: calls.length, fast: Date.now() - t0 < 1000, aborted: signals.every(s => s.aborted)};
}
// 7. both hosts 500: two attempts each
{
  const calls = [];
  const fetch = async (url) => { calls.push(url); return jsonRes(502, "bad gateway"); };
  out.badGateway = {...norm(await q({fetch})), calls: calls.length};
}
// 8. unreadable answer on query2 twice -> query1 works
{
  const calls = [];
  const fetch = async (url) => { calls.push(url); return calls.length <= 2 ? jsonRes(200, "not json") : jsonRes(200, D.payload); };
  out.badJson = {...norm(await q({fetch})), calls: calls.length};
}
// 9. Yahoo 404, chart error, no bars, missing chart
{
  const f404 = async () => jsonRes(404, {chart: {result: null, error: {code: "Not Found"}}});
  out.notFound = norm(await q({fetch: f404}));
  const fChartError = async () => jsonRes(200, {chart: {result: null, error: {code: "Not Found", description: "No data"}}});
  out.chartError = norm(await q({fetch: fChartError}));
  const empty = {chart: {result: [{meta: D.payload.chart.result[0].meta, timestamp: [], indicators: {quote: [{}]}}]}};
  out.noBars = norm(await q({fetch: async () => jsonRes(200, empty)}));
  out.malformed = norm(await q({fetch: async () => jsonRes(200, {})}));
}
// 10. bad interval and symbol conversion
{
  let called = 0;
  const fetch = async () => { called++; return jsonRes(200, D.payload); };
  out.badInterval = norm(await I.quote({t: "BRK.B"}, new URLSearchParams("interval=2m"), {fetch, cache: null, origin: "https://stock-app.test"}));
  out.badIntervalCalls = called;
  const urls = [];
  const r = await I.quote({t: "BRK.B"}, new URLSearchParams("interval=15m"), {fetch: async (url) => { urls.push(url); return jsonRes(200, D.payload); }, cache: null, origin: "https://stock-app.test", nowSec: D.now});
  out.symbol = {ok: r.ok, url: urls[0], ticker: r.body.ticker};
}
// 11. browser-like user agent and range/interval/prepost query
console.log(JSON.stringify(out));
})().catch(e => { console.error(e); process.exit(1); });
""", data)
    fb = got["fallback"]
    assert fb["ok"] and fb["ticker"] == "AAPL" and fb["cc"] == "public, max-age=60"
    assert len(fb["calls"]) == 2 and "query2.finance.yahoo.com/v8/finance/chart/AAPL" in fb["calls"][0]["url"]
    assert "query1.finance.yahoo.com" in fb["calls"][1]["url"]
    assert "range=1d" in fb["calls"][0]["url"] and "interval=5m" in fb["calls"][0]["url"] and "includePrePost=true" in fb["calls"][0]["url"]
    assert fb["calls"][0]["ua"].startswith("Mozilla/5.0") and fb["calls"][0]["signal"]
    assert got["retry"]["ok"] and got["retry"]["calls"] == 2 and got["retry"]["host2"]
    assert got["network"]["ok"] and got["network"]["calls"] == 2
    assert got["timeoutFallback"]["ok"] and got["timeoutFallback"]["calls"] == 2 and got["timeoutFallback"]["fast"]
    assert {k: got["rate"][k] for k in ("ok", "status", "code", "message")} == {"ok": False, "status": 502, "code": "upstream_rate_limited", "message": "Intraday quotes aren't available right now."}
    assert got["rate"]["calls"] == 2
    assert got["timeout"]["ok"] is False and got["timeout"]["status"] == 502 and got["timeout"]["code"] == "upstream_unavailable"
    assert got["timeout"]["calls"] == 2 and got["timeout"]["fast"] and got["timeout"]["aborted"]
    assert got["badGateway"]["status"] == 502 and got["badGateway"]["calls"] == 4
    assert got["badJson"]["ok"] and got["badJson"]["calls"] == 3
    assert got["notFound"]["status"] == 404 and got["notFound"]["code"] == "no_intraday_data"
    assert got["chartError"]["status"] == 404 and got["chartError"]["code"] == "no_intraday_data"
    assert got["noBars"]["status"] == 404 and got["noBars"]["code"] == "no_intraday_data"
    assert got["malformed"]["status"] == 502 and got["malformed"]["code"] == "upstream_unavailable"
    assert got["badInterval"]["status"] == 400 and got["badInterval"]["code"] == "bad_interval" and got["badIntervalCalls"] == 0
    assert got["symbol"]["ok"] and "chart/BRK-B?" in got["symbol"]["url"] and "interval=15m" in got["symbol"]["url"]
    assert got["symbol"]["ticker"] == "BRK.B"


def test_quote_cache_key_and_errors_not_cached():
    fixture = yahoo_fixture()
    data = {"payload": fixture, "now": epoch(2026, 12, 24, 10, 0)}
    got = js_json(r"""
(async () => {
const fs = require("fs"), I = require("./cloudflare/intraday.js");
const D = JSON.parse(fs.readFileSync(0, "utf8"));
const jsonRes = (status, body) => new Response(JSON.stringify(body), {status, headers: {"content-type": "application/json"}});
const store = new Map(), events = [];
const cache = {
  async match(req) { events.push(["match", req.url]); const r = store.get(req.url); return r ? r.clone() : undefined; },
  async put(req, res) { events.push(["put", req.url, res.headers.get("cache-control"), res.headers.get("content-type")]); store.set(req.url, res.clone()); },
};
let fetches = [];
const fetch = async (url) => { fetches.push(url); return jsonRes(200, D.payload); };
const opts = {fetch, cache, origin: "https://stock-app.test", nowSec: D.now};
const r1 = await I.quote({t: "AAPL", name: "APPLE INC"}, new URLSearchParams(""), opts);
const n1 = fetches.length;
const r2 = await I.quote({t: "AAPL", name: "APPLE INC"}, new URLSearchParams(""), opts);
const n2 = fetches.length;
const r3 = await I.quote({t: "AAPL", name: "APPLE INC"}, new URLSearchParams("interval=15m"), opts);
const n3 = fetches.length;
// failure is not cached
const eventsBefore = events.length;
const failing = await I.quote({t: "MSFT", name: "MICROSOFT"}, new URLSearchParams(""), {...opts, fetch: async () => jsonRes(429, {})});
const putAfterFail = events.slice(eventsBefore).filter(e => e[0] === "put").length;
console.log(JSON.stringify({r1: {ok: r1.ok, cached: r1.cached, cc: r1.cacheControl}, r2: {ok: r2.ok, cached: r2.cached, cc: r2.cacheControl},
  r3: {ok: r3.ok, cached: r3.cached}, n1, n2, n3, events, failing: {ok: failing.ok, status: failing.status}, putAfterFail}));
})().catch(e => { console.error(e); process.exit(1); });
""", data)
    assert got["r1"] == {"ok": True, "cached": False, "cc": "public, max-age=60"}
    assert got["r2"] == {"ok": True, "cached": True, "cc": "public, max-age=60"}
    assert got["n1"] == 1 and got["n2"] == 1 and got["n3"] == 2       # second call from cache; another interval fetches again
    assert got["r3"]["ok"] and got["r3"]["cached"] is False
    puts = [e for e in got["events"] if e[0] == "put"]
    assert len(puts) == 2 and puts[0][2] == "public, max-age=60" and puts[0][3].startswith("application/json")
    assert "intraday/AAPL?interval=5m" in puts[0][1] and "intraday/AAPL?interval=15m" in puts[1][1]
    matches = [e for e in got["events"] if e[0] == "match" and "AAPL" in e[1]]
    assert len(matches) >= 3 and all("intraday/AAPL?interval=" in e[1] for e in matches)
    assert all("intraday/MSFT?interval=5m" in e[1] for e in got["events"] if e[0] == "match" and "MSFT" in e[1])
    assert got["failing"] == {"ok": False, "status": 502} and got["putAfterFail"] == 0


def test_api_route_validation_aliases_cache_and_headers():
    fixture = yahoo_fixture()
    data = {"payload": fixture, "now": epoch(2026, 12, 24, 10, 0)}
    js = r"""
(async () => {
const vm = require("vm"), fs = require("fs");
const I = require("./cloudflare/intraday.js");
const D = JSON.parse(fs.readFileSync(0, "utf8"));
const files = {
  "stock-data/index.json": {list: [["AAPL", "APPLE INC"], ["MSFT", "MICROSOFT CORP"], ["BRK.B", "BERKSHIRE HATHAWAY INC"],
    ["GOOGL", "ALPHABET INC"], ["BF.B", "BROWN FORMAN INC"], ["AAC", "AAC INC"]],
    alias: {"GOOG": "GOOGL", "BRK.A": "BRK.B", "BF.A": "BF.B", "AAC.U": "AAC"}, metrics: {}},
  "stock-data/AAPL.json": {t: "AAPL", name: "APPLE INC"},
  "stock-data/MSFT.json": {t: "MSFT", name: "MICROSOFT CORP"},
  "stock-data/BRK.B.json": {t: "BRK.B", name: "BERKSHIRE HATHAWAY INC"},
  "stock-data/GOOGL.json": {t: "GOOGL", name: "ALPHABET INC"},
  "stock-data/BF.B.json": {t: "BF.B", name: "BROWN FORMAN INC"},
  "stock-data/AAC.json": {t: "AAC", name: "AAC INC"},
};
const env = {ASSETS: {fetch: async (input) => {
  const u = new URL(typeof input === "string" ? input : (input.href || input.url));
  const key = u.pathname.replace(/^\//, "");
  if (Object.hasOwn(files, key)) return new Response(JSON.stringify(files[key]), {status: 200, headers: {"content-type": "application/json"}});
  return new Response("not found", {status: 404});
}}};
const jsonRes = (status, body) => new Response(typeof body === "string" ? body : JSON.stringify(body),
  {status, headers: {"content-type": "application/json"}});
const store = new Map(), cacheEvents = [];
const cache = {
  async match(req) { cacheEvents.push(["match", req.url]); const r = store.get(req.url); return r ? r.clone() : undefined; },
  async put(req, res) { cacheEvents.push(["put", req.url]); store.set(req.url, res.clone()); },
};
globalThis.caches = {default: cache};
let fetchCalls = [], mode = "ok", lastUrl = null;
globalThis.fetch = async (url, opts) => {
  fetchCalls.push(url); lastUrl = url;
  if (mode === "429") return jsonRes(429, "rate");
  if (mode === "500") return jsonRes(500, "err");
  if (mode === "404") return jsonRes(404, {chart: {result: null, error: {code: "Not Found"}}});
  if (mode === "html") return new Response("<html>bad</html>", {status: 200, headers: {"content-type": "text/html"}});
  return jsonRes(200, D.payload);
};
const context = vm.createContext({console, Response, URL, Request, Headers, AbortController, setTimeout, clearTimeout,
  fetch: globalThis.fetch});
function synth(name, exportsObj) {
  return new vm.SyntheticModule(Object.keys(exportsObj), function() {
    for (const [k, v] of Object.entries(exportsObj)) this.setExport(k, v);
  }, {context, identifier: name});
}
const apiMod = new vm.SourceTextModule(fs.readFileSync("./cloudflare/api.js", "utf8"), {context, identifier: "api.js"});
const mods = {
  "../web/risk-math.js": synth("risk-math", {default: {}}),
  "../web/risk-run.js": synth("risk-run", {default: {squash: s => String(s).toUpperCase().replace(/[.\-/ ]/g, "")}}),
  "../web/brokers.js": synth("brokers", {default: {}}),
  "./intraday.js": synth("intraday", {default: I}),
};
await apiMod.link(async (spec) => { if (!mods[spec]) throw new Error("no module " + spec); return mods[spec]; });
await apiMod.evaluate();
const api = apiMod.namespace.api;
const call = async (path, method = "GET") => {
  const r = await api({url: "https://stock-app.test" + path, method, headers: new Headers()}, env);
  let body = null; const text = await r.text();
  try { body = JSON.parse(text); } catch {}
  return {status: r.status, cacheControl: r.headers.get("cache-control"),
    cors: r.headers.get("access-control-allow-origin"), ct: r.headers.get("content-type"), body};
};
const out = {};
// endpoint list mentions the route
out.endpoints = await call("/api");
out.endpoints = out.endpoints.body.endpoints.filter(e => e.path.includes("intraday") || e.path.includes("quote"));
// happy path + cache
const a = await call("/api/v1/intraday/AAPL");
const fetchesAfterA = fetchCalls.length;
const b = await call("/api/v1/intraday/AAPL");
out.aapl = {status: a.status, cc: a.cacheControl, cors: a.cors, ct: a.ct, ticker: a.body.ticker, name: a.body.name,
  price: a.body.price, bars: a.body.bars.t.length, s: a.body.bars.s.slice(0, 3),
  quoteTime: a.body.quoteTime, secondStatus: b.status, secondCc: b.cacheControl,
  fetchesAfterA, fetchesAfterB: fetchCalls.length, url: lastUrl};
// alias to another ticker, dotted share class, squashed ticker without the dot, unit alias
const goog = await call("/api/v1/quote/GOOG");
const brkA = await call("/api/v1/intraday/BRK.A");
const brkB = await call("/api/v1/intraday/BRK-B");
const brkDot = await call("/api/v1/intraday/brk.b");
const bf = await call("/api/v1/intraday/BF.B");
const aac = await call("/api/v1/intraday/AAC.U");
out.aliases = {goog: [goog.status, goog.body.ticker], brkA: [brkA.status, brkA.body.ticker],
  brkB: [brkB.status, brkB.body.ticker], brkDot: [brkDot.status, brkDot.body.ticker],
  bf: [bf.status, bf.body.ticker], aac: [aac.status, aac.body.ticker]};
// fetch URLs used for aliases (stored from fetchCalls in order)
out.fetchUrls = fetchCalls.slice();
// unknown ticker rejected before fetching
const before = fetchCalls.length;
const unknown = await call("/api/v1/intraday/ZZZZ");
const unknown2 = await call("/api/v1/quote/ZZZZ");
out.unknown = {status: unknown.status, code: unknown.body.error.code, cc: unknown.cacheControl,
  status2: unknown2.status, code2: unknown2.body.error.code, fetched: fetchCalls.length - before};
// bad paths and methods
out.badPath = (await call("/api/v1/intraday")).status;
out.tooLong = (await call("/api/v1/intraday/AAPL/extra")).status;
out.badMethod = (await call("/api/v1/intraday/AAPL", "POST")).status;
const badInterval = await call("/api/v1/intraday/AAPL?interval=2m");
out.badInterval = {status: badInterval.status, code: badInterval.body.error.code};
// upstream errors -> clean JSON 502, no-store, not cached
mode = "429"; const r429 = await call("/api/v1/intraday/MSFT");
mode = "500"; const r500 = await call("/api/v1/intraday/MSFT");
mode = "html"; const rhtml = await call("/api/v1/intraday/MSFT");
mode = "ok";
out.errors = {r429: [r429.status, r429.body.error.code, r429.cacheControl], r500: [r500.status, r500.body.error.code, r500.cacheControl],
  rhtml: [rhtml.status, rhtml.body.error.code, rhtml.cacheControl],
  cachedMsft: [...store.keys()].some(k => k.includes("MSFT"))};
// upstream 404 / no data -> 404 JSON
mode = "404"; const r404 = await call("/api/v1/intraday/MSFT"); mode = "ok";
out.notFound = [r404.status, r404.body.error.code];
console.log(JSON.stringify(out));
})().catch(e => { console.error(e); process.exit(1); });
"""
    got = js_json(js, data, flags=("--experimental-vm-modules",))
    assert any("/api/v1/intraday/{ticker}" in e["path"] for e in got["endpoints"])
    a = got["aapl"]
    assert a["status"] == 200 and a["cc"] == "public, max-age=60" and a["cors"] == "*" and "application/json" in a["ct"]
    assert a["ticker"] == "AAPL" and a["name"] == "Apple Inc." and a["price"] == 342.43 and a["bars"] == 7
    assert a["s"] == [1, 1, 0] and a["quoteTime"] == epoch(2026, 12, 23, 20, 59)
    assert a["fetchesAfterA"] == 1 and a["fetchesAfterB"] == 1        # second call served from the Worker cache
    assert a["secondStatus"] == 200 and a["secondCc"] == "public, max-age=60"
    assert "query2.finance.yahoo.com/v8/finance/chart/AAPL" in a["url"]
    assert got["aliases"] == {"goog": [200, "GOOGL"], "brkA": [200, "BRK.B"], "brkB": [200, "BRK.B"],
                              "brkDot": [200, "BRK.B"], "bf": [200, "BF.B"], "aac": [200, "AAC"]}
    urls = got["fetchUrls"]
    assert any("chart/GOOGL?" in u for u in urls)
    assert any("chart/BRK-B?" in u for u in urls) and not any("chart/BRK.B?" in u for u in urls)
    assert any("chart/BF-B?" in u for u in urls) and any("chart/AAC?" in u for u in urls)
    assert got["unknown"] == {"status": 404, "code": "unknown_ticker", "cc": "no-store", "status2": 404, "code2": "unknown_ticker", "fetched": 0}
    assert got["badPath"] == 404 and got["tooLong"] == 404 and got["badMethod"] == 405
    assert got["badInterval"] == {"status": 400, "code": "bad_interval"}
    assert got["errors"]["r429"] == [502, "upstream_rate_limited", "no-store"]
    assert got["errors"]["r500"] == [502, "upstream_unavailable", "no-store"]
    assert got["errors"]["rhtml"] == [502, "upstream_unavailable", "no-store"]
    assert got["errors"]["cachedMsft"] is False
    assert got["notFound"] == [404, "no_intraday_data"]


def test_intraday_screen_formats_and_error_text():
    t_pre = epoch(2026, 12, 23, 14, 30)
    t_close = epoch(2026, 12, 23, 21, 0)
    t_dst = epoch(2026, 7, 1, 14, 30)
    data = {"pre": t_pre, "close": t_close, "dst": t_dst}
    got = js_json(r"""
const vm = require("vm"), fs = require("fs");
const D = JSON.parse(fs.readFileSync(0, "utf8"));
const ctx = {document: {querySelector: () => null}, console, URLSearchParams};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync("web/ui.js", "utf8"), ctx);
vm.runInContext(fs.readFileSync("web/intraday.js", "utf8"), ctx);
const I = vm.runInContext("INTRADAY", ctx), F = I.format;
const body = {t: [1, 2], o: [1, 2], h: [2, 3], l: [0, 1], c: [2, 3], v: [100, 200]};
const bad = {t: [1, 2], o: [1, 2], h: [2, 3], l: [0, 1], c: [2, null], v: [100, 200]};
console.log(JSON.stringify({
  line: I.LINE,
  price: [F.price(342.43), F.price(0.1234), F.price(1200), F.price(-1.5), F.price(null)],
  change: [F.change({price: 342.43, previousClose: 341.54}), F.change({price: 340.5, previousClose: 341.54}),
           F.change({change: 0, changePct: 0}), F.change({change: -1.2, changePct: -0.003}), F.change({})],
  range: [F.range(340.38, 343.108), F.range(null, 343.1), F.range(1, null)],
  volume: [F.volume(24339573), F.volume(1000), F.volume(0), F.volume(null)],
  time: [F.time(D.pre), F.time(D.close), F.time(D.dst), F.time(null)],
  dateTime: [F.dateTime(D.pre), F.dateTime(D.dst), F.dateTime(null)],
  states: [F.stateLabel("REGULAR"), F.stateLabel("PRE"), F.stateLabel("POST"), F.stateLabel("CLOSED"), F.stateLabel(null)],
  sessions: [F.sessionLabel(0), F.sessionLabel(1), F.sessionLabel(2)],
  errors: [F.errorText({status: 404, payload: null}), F.errorText({status: 404, payload: {error: {code: "unknown_ticker"}}}),
           F.errorText({status: 429, payload: {error: {code: "upstream_rate_limited"}}}),
           F.errorText({status: 502, payload: null}), F.errorText({offline: true}), F.errorText(null)],
  bars: [I.validBars(body), I.validBars({...body, s: [0, 1]}), I.validBars(bad), I.validBars({}), I.validBars(null)],
  noCopy: I.NO_COPY, unavailable: I.UNAVAILABLE
}));
""", data)
    assert "5-minute" in got["line"] and "may be delayed" in got["line"] and "Pre- and post-market" in got["line"]
    assert got["price"] == ["$342.43", "$0.1234", "$1,200.00", "\u2212$1.50", "–"]
    assert got["change"][0] == "+$0.89 (+0.26%)"
    assert got["change"][1] == "\u2212$1.04 (\u22120.30%)"
    assert got["change"][2] == "$0.00 (0.00%)"
    assert got["change"][3] == "\u2212$1.20 (\u22120.30%)"
    assert got["change"][4] == "–"
    assert got["range"] == ["$340.38 – $343.11", "–", "–"]
    assert got["volume"] == ["24.3M", "1.00K", "0", "–"]
    assert got["time"] == ["9:30 am", "4:00 pm", "10:30 am", "–"]
    assert got["dateTime"] == ["Dec 23, 9:30 am EST", "Jul 1, 10:30 am EDT", "–"]
    assert got["states"] == ["Market open", "Pre-market", "After hours", "Market closed", "–"]
    assert got["sessions"] == ["Regular session", "Pre-market", "After hours"]
    assert got["errors"] == ["Intraday quotes aren't available on this copy.", "Intraday quotes aren't available right now.",
                             "Intraday quotes aren't available right now.", "Intraday quotes aren't available right now.",
                             "Intraday quotes aren't available right now.", "Intraday quotes aren't available right now."]
    assert got["bars"] == [True, True, False, False, False]
    assert got["noCopy"] == "Intraday quotes aren't available on this copy."
    assert got["unavailable"] == "Intraday quotes aren't available right now."
