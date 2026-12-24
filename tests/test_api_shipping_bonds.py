"""The API routes for shipping and bond expiries (cloudflare/api.js) with the site's files mocked."""
import json
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[1]

JS = r"""
(async () => {
const vm = require("vm"), fs = require("fs");
let files = JSON.parse(fs.readFileSync(0, "utf8"));
const env = {ASSETS: {fetch: async (input) => {
  const u = new URL(typeof input === "string" ? input : (input.href || input.url));
  const key = u.pathname.replace(/^\//, "");
  if (Object.hasOwn(files, key)) return new Response(JSON.stringify(files[key]), {status: 200, headers: {"content-type": "application/json"}});
  return new Response("not found", {status: 404});
}}};
const context = vm.createContext({console, Response, URL, Request, Headers, AbortController, setTimeout, clearTimeout});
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
  "./intraday.js": synth("intraday", {default: {}}),
};
await apiMod.link(async (spec) => mods[spec]);
await apiMod.evaluate();
const api = apiMod.namespace.api;
const call = async (path) => {
  const r = await api({url: "https://stock-app.test" + path, method: "GET", headers: new Headers()}, env);
  let body = null; const text = await r.text(); try { body = JSON.parse(text); } catch {}
  return {status: r.status, cc: r.headers.get("cache-control"), cors: r.headers.get("access-control-allow-origin"), body};
};
const out = {};
out.endpoints = (await call("/api")).body.endpoints.map(e => e.path).filter(p => p.includes("shipping") || p.includes("bond-expiries") || p.includes("markets"));
const markets = await call("/api/v1/markets");
out.markets = {status: markets.status, as_of: markets.body.as_of, sectors: markets.body.sectors.length};
const ship = await call("/api/v1/shipping");
out.ship = {status: ship.status, cc: ship.cc, cors: ship.cors, as_of: ship.body.as_of, n: ship.body.chokepoints.length,
  name: ship.body.chokepoints[0].name};
const all = await call("/api/v1/bond-expiries");
out.all = {status: all.status, total: all.body.total, limit: all.body.limit, first: all.body.results[0], sort: all.body.filters.sort};
const y28 = await call("/api/v1/bond-expiries?year=2028&convertible=true");
out.y28 = {total: y28.body.total, tickers: y28.body.results.map(r => r.ticker), year: y28.body.filters.year,
  conv: y28.body.filters.convertible, usd: y28.body.results[0].amount_sold_usd, cur: y28.body.results[0].currency};
const n12 = await call("/api/v1/bond-expiries?year=next12");
out.n12 = n12.body.results.map(r => r.ticker);
const msft = await call("/api/v1/bond-expiries?ticker=msft&q=micro");
out.msft = {total: msft.body.total, due: msft.body.results[0].due, year: msft.body.results[0].maturity_year};
const amount = await call("/api/v1/bond-expiries?sort=amount&limit=2&offset=1");
out.amount = {total: amount.body.total, tickers: amount.body.results.map(r => r.ticker), offset: amount.body.offset, limit: amount.body.limit};
const held = await call("/api/v1/bond-expiries?sort=held");
out.held = held.body.results.map(r => r.ticker);
const badYear = await call("/api/v1/bond-expiries?year=soon");
out.badYear = {status: badYear.status, code: badYear.body.error.code};
const badSort = await call("/api/v1/bond-expiries?sort=nope");
out.badSort = badSort.body.filters.sort;
const filt = await call("/api/v1/bond-expiries?year_from=2027&year_to=2028&currency=USD");
out.filt = {total: filt.body.total, tickers: filt.body.results.map(r => r.ticker), yf: filt.body.filters.year_from, yt: filt.body.filters.year_to, cur: filt.body.filters.currency};
const coup = await call("/api/v1/bond-expiries?coupon_min=4.5&coupon_max=6");
out.coup = coup.body.results.map(r => r.ticker);
const flt = await call("/api/v1/bond-expiries?floating=true");
out.flt = flt.body.results.map(r => r.ticker);
const def = await call("/api/v1/bond-expiries?in_default=true");
out.def = def.body.results.map(r => r.ticker);
const iss = await call("/api/v1/bond-expiries?view=issuers");
out.issuers = iss.body.issuers.map(i => ({t: i.ticker, b: i.bonds, usd: i.amount_sold_usd, held: i.held_by_us_funds_usd, next: i.next_due}));
const badCoupon = await call("/api/v1/bond-expiries?coupon_min=abc");
out.badCoupon = {status: badCoupon.status, code: badCoupon.body.error.code};
const badYf = await call("/api/v1/bond-expiries?year_from=27");
out.badYf = {status: badYf.status, code: badYf.body.error.code};
console.log(JSON.stringify(out));
})().catch(e => { console.error(e); process.exit(1); });
"""

MISSING_JS = r"""
(async () => {
const vm = require("vm"), fs = require("fs");
const env = {ASSETS: {fetch: async () => new Response("not found", {status: 404})}};
const context = vm.createContext({console, Response, URL, Request, Headers, AbortController, setTimeout, clearTimeout});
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
  "./intraday.js": synth("intraday", {default: {}}),
};
await apiMod.link(async (spec) => mods[spec]);
await apiMod.evaluate();
const api = apiMod.namespace.api;
const call = async (path) => {
  const r = await api({url: "https://stock-app.test" + path, method: "GET", headers: new Headers()}, env);
  const body = await r.json();
  return [r.status, body && body.error && body.error.code];
};
console.log(JSON.stringify([await call("/api/v1/shipping"), await call("/api/v1/bond-expiries"), await call("/api/v1/markets")]));
})().catch(e => { console.error(e); process.exit(1); });
"""

SAMPLE = {
    "stock-data/chokepoints.json": {"v": 1, "as_of": "2026-12-20", "fetched": "2026-12-24", "chokepoints": [
        {"id": "chokepoint6", "name": "Strait of Hormuz", "latest": {"date": "2026-12-20", "total": 3}}]},
    "stock-data/markets.json": {"v": 1, "as_of": "2026-12-24", "sectors": [{"name": "Technology"}], "industries": [{"name": "Software"}]},
    "stock-data/bond-expiries.json": {"v": 1, "as_of": "2026-12-24", "summary": {"bonds": 4, "companies": 3},
        "years": [{"y": 2027, "n": 1}, {"y": 2028, "n": 2}, {"y": 2029, "n": 1}],
        "bonds": [
            ["AAPL", "APPLE INC", "2027-05-15", 2027, 4.25, False, False, "USD", 5e9, 5e9, 1e9, 98.5, None, False],
            ["MSFT", "MICROSOFT CORP", None, 2028, 5, False, False, "USD", 2e9, 2e9, None, None, None, False],
            ["GOOG", "ALPHABET INC", "2028-08-15", 2028, 0.5, False, True, "EUR", 3e9, 3.3e9, 5e8, 120, None, False],
            ["GOOG", "ALPHABET INC", "2029-02-01", 2029, None, True, False, "JPY", 4e8, None, None, None, "Alphabet Finance", True],
        ]},
}


def run(files):
    r = subprocess.run(["node", "--experimental-vm-modules", "-e", JS], cwd=ROOT, input=json.dumps(files),
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_api_shipping_and_bond_expiries_routes():
    got = run(SAMPLE)
    assert any("/api/v1/shipping" in p for p in got["endpoints"])
    assert any("/api/v1/bond-expiries" in p for p in got["endpoints"])
    assert any("/api/v1/markets" in p for p in got["endpoints"])
    assert got["markets"] == {"status": 200, "as_of": "2026-12-24", "sectors": 1}
    assert got["ship"] == {"status": 200, "cc": "public, max-age=300", "cors": "*", "as_of": "2026-12-20", "n": 1, "name": "Strait of Hormuz"}
    a = got["all"]
    assert a["status"] == 200 and a["total"] == 4 and a["limit"] == 100 and a["sort"] == "soonest"
    assert a["first"] == {"ticker": "AAPL", "name": "APPLE INC", "due": "2027-05-15", "maturity_year": 2027, "coupon": 4.25,
                          "floating_rate": False, "convertible": False, "currency": "USD", "amount_sold": 5e9,
                          "amount_sold_usd": 5e9, "held_by_us_funds_usd": 1e9, "price": 98.5, "issuer": None, "in_default": False}
    assert got["y28"] == {"total": 1, "tickers": ["GOOG"], "year": "2028", "conv": True, "usd": 3.3e9, "cur": "EUR"}
    assert got["n12"] == ["AAPL"]
    assert got["msft"] == {"total": 1, "due": None, "year": 2028}
    assert got["amount"] == {"total": 4, "tickers": ["GOOG", "MSFT"], "offset": 1, "limit": 2}
    assert got["held"] == ["AAPL", "GOOG", "MSFT", "GOOG"]
    assert got["badYear"] == {"status": 400, "code": "bad_year"}
    assert got["badSort"] == "soonest"
    assert got["filt"] == {"total": 2, "tickers": ["AAPL", "MSFT"], "yf": "2027", "yt": "2028", "cur": "USD"}
    assert got["coup"] == ["MSFT"] and got["flt"] == ["GOOG"] and got["def"] == ["GOOG"]
    assert got["issuers"] == [
        {"t": "AAPL", "b": 1, "usd": 5e9, "held": 1e9, "next": "2027-05-15"},
        {"t": "GOOG", "b": 2, "usd": 3.3e9, "held": 5e8, "next": "2028-08-15"},
        {"t": "MSFT", "b": 1, "usd": 2e9, "held": None, "next": None},
    ]
    assert got["badCoupon"] == {"status": 400, "code": "bad_coupon"}
    assert got["badYf"] == {"status": 400, "code": "bad_year"}


def test_api_shipping_and_bond_expiries_absent():
    r = subprocess.run(["node", "--experimental-vm-modules", "-e", MISSING_JS], cwd=ROOT, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == [[404, "no_shipping"], [404, "no_bonds"], [404, "no_markets"]]
