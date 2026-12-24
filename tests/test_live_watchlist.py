"""The watchlist's live check (web/watchlist.js in node): the batch rotation, the error tally, the session date,
the toggle setting, and the quote-to-company merge feeding the alert rules in web/alerts.js. No network is used."""
import datetime as dt
import json
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[1]


def node(js: str):
    out = subprocess.run(["node", "-e", js], cwd=ROOT, capture_output=True, text=True)
    if out.returncode != 0:
        raise AssertionError(f"node failed:\n{out.stdout}\n{out.stderr}")
    return json.loads(out.stdout)


def epoch(y, m, d, h=0, mi=0):
    return int(dt.datetime(y, m, d, h, mi, tzinfo=dt.timezone.utc).timestamp())


def load():
    files = ", ".join(json.dumps(str(ROOT / f)) for f in ["web/ui.js", "web/alerts.js", "web/watchlist.js"])
    return f"""
const vm = require("vm"), fs = require("fs");
const store = {{}};
const ctx = {{
  document: {{querySelector: () => null}}, console, URLSearchParams, setTimeout, clearTimeout,
  localStorage: {{getItem: k => Object.hasOwn(store, k) ? store[k] : null, setItem: (k, v) => {{ store[k] = String(v); }}, removeItem: k => {{ delete store[k]; }}}}
}};
vm.createContext(ctx);
for (const f of [{files}]) vm.runInContext(fs.readFileSync(f, "utf8"), ctx);
const W = vm.runInContext("WATCH", ctx), A = vm.runInContext("ALERTS", ctx);
const set = (k, v) => {{ store[k] = v; }};
"""


def test_live_batch_rotates_through_the_list():
    js = load() + r"""
const out = {};
const t = Array.from({length: 25}, (_, i) => "T" + i);
out.first = W.liveBatch(t, 0, W.LIVE_BATCH);
out.second = W.liveBatch(t, 10, W.LIVE_BATCH);
out.third = W.liveBatch(t, 20, W.LIVE_BATCH);
out.past_end = W.liveBatch(t, 25, W.LIVE_BATCH);
out.small = W.liveBatch(["A", "B"], 0, W.LIVE_BATCH);
out.empty = W.liveBatch([], 0, W.LIVE_BATCH);
out.no_repeat = new Set(W.liveBatch(t, 23, W.LIVE_BATCH)).size;
out.ten = W.LIVE_BATCH;
console.log(JSON.stringify(out));
"""
    out = node(js)
    assert out["first"] == [f"T{i}" for i in range(10)]
    assert out["second"] == [f"T{i}" for i in range(10, 20)]
    assert out["third"] == [f"T{i}" for i in range(20, 25)] + [f"T{i}" for i in range(5)]
    assert out["past_end"] == [f"T{i}" for i in range(10)]
    assert out["small"] == ["A", "B"]
    assert out["empty"] == []
    assert out["no_repeat"] == 10
    assert out["ten"] == 10


def test_live_step_error_tally():
    js = load() + r"""
const out = {};
let st = {misses: {}, noRoute: 0};
st = W.liveStep(st, "AAPL", "bad");
out.bad1 = {miss: st.misses.AAPL, drop: st.drop, stop: st.stop, noRoute: st.noRoute};
st = W.liveStep(st, "AAPL", "bad");
out.bad2 = {miss: st.misses.AAPL, drop: st.drop, stop: st.stop};
st = W.liveStep(st, "AAPL", "ok");
out.ok_after_two = {miss: st.misses.AAPL, drop: st.drop, noRoute: st.noRoute};
st = W.liveStep(st, "MSFT", "route");
out.route1 = {noRoute: st.noRoute, stop: st.stop};
st = W.liveStep(st, "MSFT", "route");
out.route2 = {noRoute: st.noRoute, stop: st.stop};
st = W.liveStep({misses: {}, noRoute: 1}, "MSFT", "bad");
out.route_then_bad = {noRoute: st.noRoute, stop: st.stop, miss: st.misses.MSFT, drop: st.drop};
st = W.liveStep({misses: {AAPL: 1}, noRoute: 0}, "AAPL", "ok");
out.ok_after_one = {miss: st.misses.AAPL, drop: st.drop};
st = W.liveStep({misses: {AAPL: 1}, noRoute: 3}, "AAPL", "ok");
out.ok_clears_route = {noRoute: st.noRoute};
console.log(JSON.stringify(out));
"""
    out = node(js)
    assert out["bad1"] == {"miss": 1, "drop": False, "stop": False, "noRoute": 0}
    assert out["bad2"] == {"miss": 2, "drop": True, "stop": False}
    assert out["ok_after_two"] == {"miss": 0, "drop": False, "noRoute": 0}
    assert out["route1"] == {"noRoute": 1, "stop": False}
    assert out["route2"] == {"noRoute": 2, "stop": True}
    assert out["route_then_bad"] == {"noRoute": 0, "stop": False, "miss": 1, "drop": False}
    assert out["ok_after_one"] == {"miss": 0, "drop": False}
    assert out["ok_clears_route"] == {"noRoute": 0}


def test_live_day_session_date_in_market_timezone():
    js = load() + r"""
const out = {};
// 10:30 am New York on 23 Dec 2026: the same date in New York and in UTC
const day_q = {quoteTime: %d, timezone: "America/New_York"};
out.day = W.liveDay(day_q);
// 8:59 pm New York on 23 Dec 2026 is 1:59 am UTC on the 24th: the session date is still the 23rd
const eve_q = {quoteTime: %d, timezone: "America/New_York"};
out.evening = W.liveDay(eve_q);
out.evening_utc = new Date(eve_q.quoteTime * 1000).toISOString().slice(0, 10);
// no time zone on the answer: New York is the site's market; a time zone that can't be read falls back to UTC
out.no_zone = W.liveDay({quoteTime: %d});
out.bad_zone = W.liveDay({quoteTime: %d, timezone: "Mars/Olympus"});
// no quote time: the given moment stands in for it
out.fallback = W.liveDay({}, %d);
console.log(JSON.stringify(out));
""" % (epoch(2026, 12, 23, 15, 30), epoch(2026, 12, 24, 1, 59), epoch(2026, 12, 23, 15, 30),
       epoch(2026, 12, 23, 15, 30), epoch(2026, 12, 23, 15, 30))
    out = node(js)
    assert out["day"] == "2026-12-23"
    assert out["evening"] == "2026-12-23" and out["evening_utc"] == "2026-12-24"
    assert out["no_zone"] == "2026-12-23"
    assert out["bad_zone"] == "2026-12-23"
    assert out["fallback"] == "2026-12-23"


def test_live_setting_persists_off_by_default():
    js = load() + r"""
const out = {};
out.default_off = W.liveSetting();
set(W.LIVE_KEY, "true");
out.on = W.liveSetting();
set(W.LIVE_KEY, "false");
out.off = W.liveSetting();
set(W.LIVE_KEY, "not json");
out.broken = W.liveSetting();
console.log(JSON.stringify(out));
"""
    out = node(js)
    assert out == {"default_off": False, "on": True, "off": False, "broken": False}


def test_live_merge_feeds_the_alert_rules():
    js = load() + r"""
const out = {};
const AAPL = {
  t: "AAPL", name: "APPLE INC", close: 341.54, price_date: "2026-12-22",
  px: {end: ["2026-12-19", "2026-12-22"], v: [300, 341.54]},
  lens: {value: [40, 0]}, events: []
};
const quote = {ticker: "AAPL", price: 350.25, previousClose: 341.54, quoteTime: %d, timezone: "America/New_York",
  bars: {t: [%d], o: [350], h: [350.5], l: [349.5], c: [350.25]}};
const merged = W.liveMerge(AAPL, quote);
out.merged = {close: merged.close, date: merged.price_date, end: merged.px.end, v: merged.px.v,
  stored_untouched: [AAPL.close, AAPL.price_date, AAPL.px.v.length]};
// the same evaluate the page-open check runs: the live price and day move fire, dated the quote's session date
const rules = [{id: "ab", t: "AAPL", type: "above", value: 345}, {id: "dy", t: "AAPL", type: "day", value: 2}];
const ectx = {ix: {prices: "2026-12-22", notable: []}, companies: {AAPL: merged}, calendar: null, asOf: "2026-12-23"};
let r = A.evaluate(rules, ectx, {});
out.fresh = r.fresh.map(x => [x.ruleId, x.text, x.figure, x.date]);
out.state = {on: r.state.ab.on, day: r.state.dy.date};
// a second look at the same figures doesn't fire again
r = A.evaluate(rules, ectx, r.state);
out.again = r.fresh.length;
// the price falls back under the line: the above rule re-arms, the day rule keeps its date
const down = W.liveMerge(AAPL, {...quote, price: 300});
r = A.evaluate(rules, {...ectx, companies: {AAPL: down}}, r.state);
out.rearm = {fresh: r.fresh.length, on: r.state.ab.on};
// an answer with no previous close: the day move can't be worked out, the price rule still can
const bare = W.liveMerge(AAPL, {...quote, price: 360, previousClose: null});
const rb = A.evaluate(rules, {...ectx, companies: {AAPL: bare}}, {});
out.bare = {price_fired: rb.fresh.some(x => x.ruleId === "ab"), day_fired: rb.fresh.some(x => x.ruleId === "dy")};
// answers without a usable price leave the stored company alone
out.no_price = W.liveMerge(AAPL, {ticker: "AAPL"}) === AAPL;
out.null_price = W.liveMerge(AAPL, {price: null, previousClose: 341.54}) === AAPL;
out.no_company = W.liveMerge(null, quote) === null;
console.log(JSON.stringify(out));
""" % (epoch(2026, 12, 23, 15, 30), epoch(2026, 12, 23, 15, 30))
    out = node(js)
    assert out["merged"] == {"close": 350.25, "date": "2026-12-23", "end": ["2026-12-23"], "v": [341.54, 350.25],
                             "stored_untouched": [341.54, "2026-12-22", 2]}
    assert out["fresh"] == [
        ["ab", "Price is above $345.00", "$350.25", "2026-12-23"],
        ["dy", "Rose 2.6% in a day", "$350.25", "2026-12-23"]]
    assert out["state"] == {"on": True, "day": "2026-12-23"}
    assert out["again"] == 0
    assert out["rearm"] == {"fresh": 0, "on": False}
    assert out["bare"] == {"price_fired": True, "day_fired": False}
    assert out["no_price"] is True and out["null_price"] is True and out["no_company"] is True
