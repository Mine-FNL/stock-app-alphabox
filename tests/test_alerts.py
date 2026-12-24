"""Watchlist alerts, local sync codes/backups and the watchlist .ics export (web/alerts.js and web/sync.js in node)."""
import json
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[1]


def node(js: str):
    out = subprocess.run(["node", "-e", js], cwd=ROOT, capture_output=True, text=True)
    if out.returncode != 0:
        raise AssertionError(f"node failed:\n{out.stdout}\n{out.stderr}")
    return json.loads(out.stdout)


def load(js_files):
    files = ", ".join(json.dumps(str(ROOT / f)) for f in js_files)
    get_a = "const A = vm.runInContext(\"ALERTS\", ctx);" if "web/alerts.js" in js_files else ""
    get_s = "const S = vm.runInContext(\"SYNC\", ctx);" if "web/sync.js" in js_files else ""
    return f"""
const vm = require("vm"), fs = require("fs");
const ctx = {{
  document: {{querySelector: () => null}}, console, URLSearchParams, setTimeout, clearTimeout,
  TextEncoder, TextDecoder, CompressionStream, DecompressionStream, Blob, Response, Uint8Array, btoa, atob
}};
vm.createContext(ctx);
for (const f of [{files}]) vm.runInContext(fs.readFileSync(f, "utf8"), ctx);
{get_a}
{get_s}
"""


ALERT_PREAMBLE = load(["web/ui.js", "web/alerts.js"]) + r"""
const AAPL = {
  t: "AAPL", name: "APPLE INC", close: 341.54, price_date: "2026-12-22",
  px: {end: ["2026-12-19", "2026-12-22"], v: [300, 341.54]},
  lens: {value: [40, 0], quality: [76, 0], growth: [46, 0], momentum: [72, 0], stability: [78, 0], payout: [68, 0]},
  events: [["2026-11-09", ["Notes offering"], false, "8-K", "u"], ["2026-11-02", ["Results released"], false, "8-K", "u"]]
};
const NVDA = {
  t: "NVDA", name: "NVIDIA CORP", close: 134.93, price_date: "2026-12-22",
  px: {end: ["2026-12-19", "2026-12-22"], v: [141.44, 134.93]},
  lens: {value: [75, 0], quality: [74, 0], growth: [82, 0], momentum: [33, 0], stability: [68, 0], payout: [78, 0]},
  events: []
};
const cal = {as_of: "2026-12-22", events: [
  {t: "AAPL", d: "2026-12-29", type: "earnings", time: "16:00", est: true, name: "APPLE INC"},
  {t: "AAPL", d: "2027-01-15", type: "exdiv", name: "APPLE INC"},
  {t: "AAPL", d: "2027-02-03", type: "dividend", name: "APPLE INC"}
]};
const mk = (extra = {}) => ({ix: {prices: "2026-12-22", notable: [], ...(extra.ix || {})}, companies: {AAPL, NVDA, ...(extra.companies || {})},
  calendar: extra.calendar === undefined ? cal : extra.calendar, asOf: extra.asOf || "2026-12-22"});
const clone = x => JSON.parse(JSON.stringify(x));
const rule = (id, type, value, extra = {}) => ({id, t: "AAPL", type, ...(value == null ? {} : {value}), ...extra});
"""


def test_alert_rules_evaluation():
    js = ALERT_PREAMBLE + r"""
const out = {};
// describe and validation
out.types = A.TYPES.map(t => t[0]);
out.describe = [
  A.describe(rule("a", "above", 300)), A.describe(rule("b", "below", 250.5)), A.describe(rule("c", "day", 5)),
  A.describe(rule("d", "filing")), A.describe(rule("e", "lens", 10, {lens: "quality"})),
  A.describe(rule("f", "lens", 10)), A.describe(rule("g", "event", 7, {kind: "earnings"})),
  A.describe(rule("h", "event", 1))
];
out.clean = [
  A.cleanRule({id: "x", t: " aapl ", type: "lens", value: 10, lens: "bogus", kind: "earnings"}),
  A.cleanRule({id: "y", t: "AAPL", type: "event", value: 7, kind: "exdiv", lens: "quality"}),
  A.cleanRule({id: "z", t: "AAPL", type: "above", value: 0}),
  A.cleanRule({id: "z", t: "AAPL", type: "event", value: 7.5}),
  A.cleanRule({id: "z", t: "AAPL", type: "event", value: 61}),
  A.cleanRule({id: "z", t: "BAD TICKER!", type: "above", value: 3}),
  A.cleanRule(null)
];

// above: fires, stays pending across reloads, acknowledge silences, re-arms when price falls, crosses again
const above = [rule("ab", "above", 300)];
let r = A.evaluate(above, mk(), {});
out.above1 = {fresh: r.fresh, shown: r.shown, on: r.state.ab.on};
r = A.evaluate(above, mk(), r.state);
out.above2 = {fresh: r.fresh.length, shown: r.shown.length};
r = A.evaluate(above, mk(), A.acknowledge(r.state, "ab"));
out.above3 = {fresh: r.fresh.length, shown: r.shown.length, on: r.state.ab.on, pending: r.state.ab.pending};
const low = clone(AAPL); low.close = 250; low.px.v = [300, 250];
r = A.evaluate(above, mk({companies: {AAPL: low}}), r.state);
out.above4 = {fresh: r.fresh.length, on: r.state.ab.on};
const back = clone(AAPL); back.close = 310; back.px.v = [250, 310]; back.price_date = "2026-12-23"; back.px.end = ["2026-12-22", "2026-12-23"];
r = A.evaluate(above, mk({companies: {AAPL: back}, ix: {prices: "2026-12-23"}}), r.state);
out.above5 = {fresh: r.fresh.map(x => [x.text, x.figure, x.date]), on: r.state.ab.on};

// below: no fire above, fires below, re-arms above
const below = [rule("be", "below", 300)];
let rb = A.evaluate(below, mk(), {});
out.below1 = {fresh: rb.fresh.length, on: rb.state.be.on};
rb = A.evaluate(below, mk({companies: {AAPL: low}}), rb.state);
out.below2 = rb.fresh.map(x => [x.text, x.figure, x.date]);
rb = A.evaluate(below, mk({companies: {AAPL: low}}), A.acknowledge(rb.state, "be"));
rb = A.evaluate(below, mk(), rb.state);
rb = A.evaluate(below, mk({companies: {AAPL: low}}), rb.state);
out.below3 = rb.fresh.map(x => x.text);

// day move: once per date, fires again on a new date, small moves silent
const day = [rule("dy", "day", 4, {t: "NVDA"})];
let rd = A.evaluate(day, mk(), {});
out.day1 = {fresh: rd.fresh.map(x => [x.text, x.figure, x.date]), date: rd.state.dy.date};
rd = A.evaluate(day, mk(), rd.state);
out.day2 = {fresh: rd.fresh.length, shown: rd.shown.length};
rd = A.evaluate(day, mk(), A.acknowledge(rd.state, "dy"));
const nv2 = clone(NVDA); nv2.price_date = "2026-12-23"; nv2.px.end = ["2026-12-22", "2026-12-23"]; nv2.px.v = [134.93, 141.95]; nv2.close = 141.95;
rd = A.evaluate(day, mk({companies: {NVDA: nv2}, ix: {prices: "2026-12-23"}}), rd.state);
out.day3 = {fresh: rd.fresh.map(x => [x.text, x.figure, x.date]), date: rd.state.dy.date};
rd = A.evaluate(day, mk({companies: {NVDA: nv2}, ix: {prices: "2026-12-23"}}), rd.state);
out.day4 = {fresh: rd.fresh.length};
const nv3 = clone(nv2); nv3.price_date = "2026-12-24"; nv3.px.end = ["2026-12-23", "2026-12-24"]; nv3.px.v = [141.95, 142.5]; nv3.close = 142.5;
rd = A.evaluate(day, mk({companies: {NVDA: nv3}, ix: {prices: "2026-12-24"}}), A.acknowledge(rd.state, "dy"));
out.day5 = {fresh: rd.fresh.length, date: rd.state.dy.date};

// filing: old filings don't fire; a new 8-K or notable 13D does; seen stays
const filing = [rule("fi", "filing")];
let init = A.initial(filing[0], AAPL, mk().ix);
let rf = A.evaluate(filing, mk(), {fi: init});
out.filing1 = {fresh: rf.fresh.length, seen: rf.state.fi.seen.length};
const withNew = clone(AAPL);
withNew.events = [["2026-12-24", ["Signed a major agreement"], false, "8-K", "u"], ...withNew.events];
rf = A.evaluate(filing, mk({companies: {AAPL: withNew}}), rf.state);
out.filing2 = {fresh: rf.fresh.map(x => [x.text, x.figure, x.date]), seen: rf.state.fi.seen.length};
rf = A.evaluate(filing, mk({companies: {AAPL: withNew}}), A.acknowledge(rf.state, "fi"));
out.filing3 = {fresh: rf.fresh.length, shown: rf.shown.length};
const notable = [["2026-12-25", "AAPL", "13D", ["A holder of over 5% reported a stake"]]];
rf = A.evaluate(filing, mk({companies: {AAPL: withNew}, ix: {notable}}), rf.state);
out.filing4 = {fresh: rf.fresh.map(x => [x.text, x.figure, x.date])};
// an old rule with no seen list starts from now instead of firing on every old filing
rf = A.evaluate(filing, mk(), {});
let oldState = A.evaluate(filing, mk(), {fi: rf.state.fi}).state;
out.filing5 = {fresh: rf.fresh.length, old: rf.state.fi.seen.length};
// missing company keeps state and pending
rf = A.evaluate(filing, mk({companies: {AAPL: withNew}}), {fi: {seen: []}});
const missing = A.evaluate(filing, mk({companies: {}}), rf.state);
out.filing6 = {fresh: missing.fresh.length, shown: missing.shown.length};

// lens: baseline on creation, fires when moved >= points, updates baseline; any lens picks the largest move
const lens = [rule("ln", "lens", 5, {lens: "quality"})];
let rl = A.evaluate(lens, mk(), {ln: A.initial(lens[0], AAPL, mk().ix)});
out.lens1 = {fresh: rl.fresh.length, base: rl.state.ln.base.quality};
const up = clone(AAPL); up.lens.quality = [82, 0];
rl = A.evaluate(lens, mk({companies: {AAPL: up}}), rl.state);
out.lens2 = {fresh: rl.fresh.map(x => [x.text, x.figure, x.date]), base: rl.state.ln.base.quality};
rl = A.evaluate(lens, mk({companies: {AAPL: up}}), A.acknowledge(rl.state, "ln"));
out.lens3 = {fresh: rl.fresh.length, shown: rl.shown.length};
rl = A.evaluate(lens, mk(), rl.state);
out.lens4 = rl.fresh.map(x => [x.text, x.figure]);
const anyRule = [rule("an", "lens", 10)];
const moved = clone(AAPL); moved.lens.value = [25, 0]; moved.lens.quality = [86, 0];
let ra = A.evaluate(anyRule, mk(), {an: A.initial(anyRule[0], AAPL, mk().ix)});
ra = A.evaluate(anyRule, mk({companies: {AAPL: moved}}), ra.state);
out.lens5 = {fresh: ra.fresh.map(x => [x.text, x.figure]), base: {value: ra.state.an.base.value, quality: ra.state.an.base.quality}};
ra = A.evaluate(anyRule, mk({companies: {AAPL: moved}}), A.acknowledge(ra.state, "an"));
out.lens6 = {fresh: ra.fresh.length, shown: ra.shown.length};
// a specific lens ignores another lens moving
const onlyValue = clone(AAPL); onlyValue.lens.value = [25, 0];
let rq = A.evaluate(lens, mk(), {ln: A.initial(lens[0], AAPL, mk().ix)});
rq = A.evaluate(lens, mk({companies: {AAPL: onlyValue}}), rq.state);
out.lens7 = rq.fresh.length;

// upcoming event within N days: earnings, ex-dividend, dividend, kinds, boundaries, missing calendar
const evAny = [rule("ev", "event", 7)];
let re = A.evaluate(evAny, mk(), {});
out.event1 = {fresh: re.fresh.map(x => [x.text, x.figure, x.date]), seen: re.state.ev.seen};
re = A.evaluate(evAny, mk(), A.acknowledge(re.state, "ev"));
out.event2 = {fresh: re.fresh.length, shown: re.shown.length};
const evEx = [rule("ex", "event", 30, {kind: "exdiv"})];
let rx = A.evaluate(evEx, mk(), {});
out.event3 = rx.fresh.map(x => x.text);
const evDiv = [rule("dv", "event", 20, {kind: "dividend"})];
let rv = A.evaluate(evDiv, mk(), {});
out.event4 = {fresh: rv.fresh.length};
const evDiv2 = [rule("dv2", "event", 60, {kind: "dividend"})];
rv = A.evaluate(evDiv2, mk(), {});
out.event5 = rv.fresh.map(x => x.text);
// today and tomorrow wording; windows from the calendar as_of
const cal2 = {as_of: "2026-12-22", events: [
  {t: "AAPL", d: "2026-12-22", type: "earnings"}, {t: "AAPL", d: "2026-12-23", type: "exdiv"}
]};
let rt = A.evaluate([rule("t1", "event", 0 + 1, {kind: "earnings"})], mk({calendar: cal2}), {});
out.event6 = rt.fresh.map(x => x.text);
rt = A.evaluate([rule("t2", "event", 1, {kind: "exdiv"})], mk({calendar: cal2}), {});
out.event7 = rt.fresh.map(x => x.text);
// no calendar: no fire, pending kept
const evMissing = A.evaluate(evAny, mk({calendar: null}), {ev: {seen: [], pending: {ruleId: "ev", t: "AAPL", type: "event", date: "2026-12-29", text: "Earnings in 7 days", figure: "29 Dec 2026"}}});
out.event8 = {fresh: evMissing.fresh.length, shown: evMissing.shown.length, seen: evMissing.state.ev.seen};
// a new event date fires even after the old one was seen
rx = A.evaluate([rule("ne", "event", 30, {kind: "exdiv"})], mk({calendar: {as_of: "2026-12-22", events: [{t: "AAPL", d: "2027-01-20", type: "exdiv"}]}}), {ne: {seen: ["AAPL|exdiv|2027-01-15"]}});
out.event9 = rx.fresh.map(x => [x.text, x.figure]);

// pending kept when the company disappears; acknowledge all and forget
const pend = A.evaluate(above, mk(), {});
const gone = A.evaluate(above, mk({companies: {}}), pend.state);
out.pending = {shown: gone.shown.length, fresh: gone.fresh.length};
out.ackAll = A.acknowledgeAll(pend.state).ab.pending === undefined;
const f = A.forget([...above, rule("nv", "day", 4, {t: "NVDA"})], {ab: {}, nv: {date: "2026-12-22"}}, "AAPL");
out.forget = {rules: f.rules.map(x => x.t), state: Object.keys(f.state)};
// removed rules drop their state
out.prune = Object.keys(A.evaluate([], mk(), {ab: {on: true}}).state);
console.log(JSON.stringify(out));
"""
    out = node(js)
    assert out["types"] == ["above", "below", "day", "filing", "lens", "event"]
    assert out["describe"] == [
        "AAPL price above $300.00", "AAPL price below $250.50", "AAPL day move at least 5%",
        "AAPL new filing or 8-K", "AAPL Quality lens score moved at least 10 points",
        "AAPL any lens score moved at least 10 points", "AAPL earnings within 7 days",
        "AAPL any calendar event within 1 day",
    ]
    clean = out["clean"]
    assert clean[0] == {"id": "x", "t": "AAPL", "type": "lens", "value": 10, "lens": "any"}
    assert clean[1] == {"id": "y", "t": "AAPL", "type": "event", "value": 7, "kind": "exdiv"}
    assert clean[2:] == [None, None, None, None, None]

    assert out["above1"]["fresh"][0]["text"] == "Price is above $300.00"
    assert out["above1"]["fresh"][0]["figure"] == "$341.54"
    assert out["above1"]["fresh"][0]["date"] == "2026-12-22" and out["above1"]["on"] is True
    assert out["above2"] == {"fresh": 0, "shown": 1}
    assert out["above3"] == {"fresh": 0, "shown": 0, "on": True}
    assert out["above4"] == {"fresh": 0, "on": False}
    assert out["above5"]["fresh"] == [["Price is above $300.00", "$310.00", "2026-12-23"]]

    assert out["below1"] == {"fresh": 0, "on": False}
    assert out["below2"] == [["Price is below $300.00", "$250.00", "2026-12-22"]]
    assert out["below3"] == ["Price is below $300.00"]

    assert out["day1"] == {"fresh": [["Fell 4.6% in a day", "$134.93", "2026-12-22"]], "date": "2026-12-22"}
    assert out["day2"] == {"fresh": 0, "shown": 1}
    assert out["day3"] == {"fresh": [["Rose 5.2% in a day", "$141.95", "2026-12-23"]], "date": "2026-12-23"}
    assert out["day4"] == {"fresh": 0}
    assert out["day5"] == {"fresh": 0, "date": "2026-12-23"}

    assert out["filing1"] == {"fresh": 0, "seen": 2}
    assert out["filing2"] == {"fresh": [["New 8-K: Signed a major agreement", "24 Dec 2026", "2026-12-24"]], "seen": 3}
    assert out["filing3"] == {"fresh": 0, "shown": 0}
    assert out["filing4"] == {"fresh": [["New Schedule 13D: A holder of over 5% reported a stake", "25 Dec 2026", "2026-12-25"]]}
    assert out["filing5"] == {"fresh": 0, "old": 2}
    assert out["filing6"] == {"fresh": 0, "shown": 1}

    assert out["lens1"] == {"fresh": 0, "base": 76}
    assert out["lens2"] == {"fresh": [["Quality score moved up 6 points", "82 (was 76)", "2026-12-22"]], "base": 82}
    assert out["lens3"] == {"fresh": 0, "shown": 0}
    assert out["lens4"] == [["Quality score moved down 6 points", "76 (was 82)"]]
    assert out["lens5"] == {"fresh": [["Value score moved down 15 points, and 1 other lens score", "25 (was 40)"]], "base": {"value": 25, "quality": 86}}
    assert out["lens6"] == {"fresh": 0, "shown": 0}
    assert out["lens7"] == 0

    assert out["event1"]["fresh"] == [["Earnings in 7 days (estimated)", "29 Dec 2026", "2026-12-29"]]
    assert out["event1"]["seen"] == ["AAPL|earnings|2026-12-29|16:00"]
    assert out["event2"] == {"fresh": 0, "shown": 0}
    assert out["event3"] == ["Ex-dividend in 24 days"]
    assert out["event4"] == {"fresh": 0}
    assert out["event5"] == ["Dividend payment in 43 days"]
    assert out["event6"] == ["Earnings today"]
    assert out["event7"] == ["Ex-dividend tomorrow"]
    assert out["event8"] == {"fresh": 0, "shown": 1, "seen": []}
    assert out["event9"] == [["Ex-dividend in 29 days", "20 Jan 2027"]]

    assert out["pending"] == {"shown": 1, "fresh": 0}
    assert out["ackAll"] is True
    assert out["forget"] == {"rules": ["NVDA"], "state": ["nv"]}
    assert out["prune"] == []


def test_sync_code_backup_and_ics():
    js = load(["web/sync.js"]) + r"""
const fake = (init = {}) => ({
  m: Object.assign({}, init),
  getItem(k) { return Object.hasOwn(this.m, k) ? this.m[k] : null; },
  setItem(k, v) { this.m[k] = String(v); },
  removeItem(k) { delete this.m[k]; }
});
(async () => {
  const out = {};
  const notes = JSON.stringify({AAPL: {text: "Read, check; notes with \"quotes\" ✓\nsecond line", at: "2026-12-24"}});
  const store = fake({
    "research-watch": JSON.stringify(["AAPL", "NVDA"]),
    "research-notes": notes,
    "research-screens": JSON.stringify([["Cheap", "f=ey:6"]]),
    "stocks-recent": JSON.stringify(["AAPL"]),
    "watch-since": JSON.stringify({AAPL: "2026-12-22"}),
    "watch-seen": JSON.stringify({at: "2026-12-22", data: "a|b", snap: {}, base: {}}),
    "watch-count": JSON.stringify({key: "x", n: 0}),
    "research-alerts": JSON.stringify([{id: "r1", t: "AAPL", type: "above", value: 300}]),
    "research-alert-state": JSON.stringify({r1: {on: true}}),
    "risk-portfolio": JSON.stringify({look: 756, conf: 0.99}),
    "risk-portfolios": JSON.stringify({cur: "p1", list: [{id: "p1", name: "Mine", text: "AAPL, 10%", kind: "", value: ""}]}),
    "price-log": "1", "price-shape": "Candles",
    "risk-cache-big": "x".repeat(10000), "some-other-key": "leave me"
  });
  const data = S.collect(store, new Date("2026-12-24T12:00:00Z"));
  out.collect = {app: data.app, version: data.version, at: data.at, keys: Object.keys(data.keys).sort(), cache: Object.hasOwn(data.keys, "risk-cache-big"), other: Object.hasOwn(data.keys, "some-other-key")};
  out.keeps = S.KEYS.every(k => !k.startsWith("risk-cache")) && S.KEYS.includes("risk-portfolios") && S.KEYS.includes("research-alerts") && S.KEYS.includes("research-alert-state");

  // compressed and plain codes, roundtrip, whitespace, URL-safe
  const z = await S.encode(data);
  const p = await S.encode(data, {CompressionStream: null});
  out.codes = {z: z.slice(0, 5), p: p.slice(0, 5), zsafe: /^AB1\.z\.[A-Za-z0-9_-]+$/.test(z), psafe: /^AB1\.p\.[A-Za-z0-9_-]+$/.test(p), shorter: z.length < p.length};
  const back = await S.decode("  " + z.slice(0, 12) + "\n" + z.slice(12) + "  ");
  out.roundtrip = {same: JSON.stringify(back) === JSON.stringify(data), notes: back.keys["research-notes"] === notes, at: back.at};
  const plainBack = await S.decode(p, {DecompressionStream: null});
  out.plain = JSON.stringify(plainBack) === JSON.stringify(data);
  const anyBack = await S.decodeAny(" \n" + p + "\n ");
  out.anyCode = JSON.stringify(anyBack) === JSON.stringify(data);
  const backup = S.backupText(data);
  const anyFile = await S.decodeAny(backup);
  out.anyFile = JSON.stringify(anyFile) === JSON.stringify(data);
  class Boom { constructor() { throw new Error("no compression"); } }
  const fallback = await S.encode(data, {CompressionStream: Boom});
  out.fallback = {prefix: fallback.slice(0, 5), same: JSON.stringify(await S.decode(fallback)) === JSON.stringify(data)};
  out.noInflate = await S.decode(z, {DecompressionStream: null}).then(() => "ok", e => e.message);
  out.badCode = await S.decode("not a code").then(() => "ok", e => e.message);
  out.newerCode = await S.decode("AB2.z.AAAA").then(() => "ok", e => e.message);
  out.damaged = await S.decode("AB1.z.AAAA").then(() => "ok", e => e.message);
  out.badAny = await S.decodeAny("hello").then(() => "ok", e => e.message);
  out.emptyAny = await S.decodeAny("  ").then(() => "ok", e => e.message);

  // validation: version, shape, invalid JSON, unknown keys, minimal old backup
  out.validate = [
    S.validate(null).ok, S.validate({app: "x", version: 1, keys: {}}).ok,
    S.validate({app: "alphabox", version: 2, keys: {"research-watch": "[]"}}),
    S.validate({app: "alphabox", version: 1, keys: {}}).ok,
    S.validate({app: "alphabox", version: 1, keys: {"research-watch": "[bad"}}).ok,
    S.validate({app: "alphabox", version: 1, keys: {"research-watch": 5}}).ok,
    S.validate({app: "alphabox", version: 1, keys: {"unknown": "[]"}}).ok,
    S.validate({app: "alphabox", version: 1, keys: {"research-watch": "[\"AAPL\"]", "future-key": "{}"}}).ok,
    S.validate({app: "alphabox", version: 1, keys: {"price-shape": "Candles"}}).ok
  ];
  out.filtered = S.validate({app: "alphabox", version: 1, keys: {"research-watch": "[\"AAPL\"]", "future-key": "{}"}}).data;

  // apply replaces personal keys only, keeps unrelated keys, asks via validate
  const target = fake({"research-watch": "[]", "research-notes": "{}", "risk-portfolio": "{}", "risk-cache-big": "keep", "some-other-key": "also keep"});
  const minimal = {app: "alphabox", version: 1, at: "2026-12-01T00:00:00Z", keys: {"research-watch": "[\"MSFT\"]", "research-alerts": "[]"}};
  const n = S.apply(target, minimal);
  out.apply = {n, watch: target.getItem("research-watch"), alerts: target.getItem("research-alerts"), notes: target.getItem("research-notes"), risk: target.getItem("risk-portfolio"), cache: target.getItem("risk-cache-big"), other: target.getItem("some-other-key")};
  let changed = false;
  try { S.apply(target, {app: "alphabox", version: 1, keys: {"research-watch": "[bad"}}); } catch { changed = false; }
  out.applyBad = {changed, watch: target.getItem("research-watch")};
  // full roundtrip into an empty device
  const empty = fake();
  S.apply(empty, await S.decode(z));
  out.fullApply = Object.keys(data.keys).every(k => empty.getItem(k) === data.keys[k]) && empty.getItem("some-other-key") === null && empty.getItem("risk-cache-big") === null;

  // calendar extraction and .ics
  const cal = {as_of: "2026-12-22", events: [
    {t: "KO", d: "2027-02-03", type: "dividend", name: "COCA COLA CO"},
    {t: "AAPL", d: "2027-01-28", type: "earnings", time: "16:00", est: true, name: "APPLE, INC."},
    {t: "AAPL", d: "2027-01-15", type: "exdiv", name: "APPLE INC"},
    {t: "AAPL", d: "2026-12-23", type: "dividend", name: "APPLE INC"},
    {t: "MSFT", d: "2027-01-26", type: "earnings", time: "16:00", name: "MICROSOFT CORP"},
    {t: "MSFT", d: "2027-07-01", type: "earnings", time: "08:30", name: "MICROSOFT CORP"},
    {t: "AAPL", d: "2027-02-03", type: "dividend", name: "APPLE INC"},
    {t: "AAPL", d: "bad", type: "earnings", name: "BAD"},
    {t: "AAPL", d: "2027-02-04", type: "weird", name: "WEIRD"}
  ]};
  const evs = S.watchlistEvents(cal, ["AAPL", "MSFT"], "2026-12-24");
  out.events = evs.map(e => [e.t, e.type, e.d]);
  out.emptyCal = S.watchlistEvents(null, ["AAPL"], "2026-12-24").length;
  out.boundary = S.watchlistEvents(cal, ["AAPL", "MSFT"], "2027-01-15").filter(e => e.d === "2027-01-15").length;
  const ics = S.buildIcs(evs, {now: new Date("2026-12-24T12:00:00Z")});
  out.ics = ics;
  out.icsAgain = S.buildIcs(evs, {now: new Date("2026-12-24T12:00:00Z")}) === ics;
  out.emptyIcs = S.buildIcs([], {now: new Date("2026-12-24T12:00:00Z")});
  out.offsets = ["2027-03-13", "2027-03-14", "2027-07-01", "2027-11-06", "2027-11-07"].map(d => S.etOffset(d));
  out.escape = S.escapeIcs("a,b;c\\d\ne");
  out.fold = S.foldLine("SUMMARY:" + "x".repeat(100));
  console.log(JSON.stringify(out));
})();
"""
    out = node(js)
    assert out["collect"]["app"] == "alphabox" and out["collect"]["version"] == 1
    assert out["collect"]["at"] == "2026-12-24T12:00:00.000Z"
    assert out["collect"]["cache"] is False and out["collect"]["other"] is False
    assert out["collect"]["keys"] == sorted([
        "research-watch", "research-notes", "research-screens", "stocks-recent", "watch-since", "watch-seen",
        "watch-count", "research-alerts", "research-alert-state", "risk-portfolio", "risk-portfolios",
        "price-log", "price-shape"])
    assert out["keeps"] is True
    assert out["codes"] == {"z": "AB1.z", "p": "AB1.p", "zsafe": True, "psafe": True, "shorter": True}
    assert out["roundtrip"] == {"same": True, "notes": True, "at": "2026-12-24T12:00:00.000Z"}
    assert out["plain"] is True and out["anyCode"] is True and out["anyFile"] is True
    assert out["fallback"] == {"prefix": "AB1.p", "same": True}
    assert "can't unpack" in out["noInflate"]
    assert "doesn't look like a sync code" in out["badCode"]
    assert "newer version" in out["newerCode"]
    assert "damaged" in out["damaged"]
    assert "isn't a sync code or backup" in out["badAny"]
    assert "Paste a sync code" in out["emptyAny"]

    v = out["validate"]
    assert v[0] is False and v[1] is False
    assert v[2]["ok"] is False and "newer version" in v[2]["error"]
    assert v[3:] == [False, False, False, False, True, True]
    assert out["filtered"]["keys"] == {"research-watch": '["AAPL"]'}
    assert out["apply"] == {"n": 2, "watch": '["MSFT"]', "alerts": "[]", "notes": None, "risk": None, "cache": "keep", "other": "also keep"}
    assert out["applyBad"] == {"changed": False, "watch": '["MSFT"]'}
    assert out["fullApply"] is True

    assert out["events"] == [
        ["AAPL", "exdiv", "2027-01-15"], ["MSFT", "earnings", "2027-01-26"], ["AAPL", "earnings", "2027-01-28"],
        ["AAPL", "dividend", "2027-02-03"], ["MSFT", "earnings", "2027-07-01"]]
    assert out["emptyCal"] == 0 and out["boundary"] == 1
    assert out["icsAgain"] is True
    for bad in ("KO", "COCA COLA", "20261223", "WEIRD"):
        assert bad not in out["ics"]

    ics = out["ics"]
    assert ics.startswith("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//AlphaBox//Watchlist events//EN\r\nCALSCALE:GREGORIAN\r\nMETHOD:PUBLISH\r\n")
    assert ics.endswith("END:VCALENDAR\r\n")
    lines = ics.split("\r\n")[:-1]
    assert all("\n" not in line and "\r" not in line and len(line.encode("utf-8")) <= 75 for line in lines)
    assert lines[5] == "X-WR-CALNAME:AlphaBox watchlist events"
    # events and unique UIDs
    vevents = ics.split("BEGIN:VEVENT\r\n")[1:]
    assert len(vevents) == 5
    uids = [b.split("\r\n", 1)[0][4:] for b in vevents]
    assert len(set(uids)) == 5
    assert uids == [
        "alphabox-AAPL-exdiv-20270115@alphabox", "alphabox-MSFT-earnings-20270126-1600@alphabox",
        "alphabox-AAPL-earnings-20270128-1600@alphabox", "alphabox-AAPL-dividend-20270203@alphabox",
        "alphabox-MSFT-earnings-20270701-0830@alphabox"]
    assert all("DTSTAMP:20261224T120000Z" in b for b in vevents)
    # ex-dividend all-day, ex-dividend date and next day
    assert "DTSTART;VALUE=DATE:20270115\r\nDTEND;VALUE=DATE:20270116\r\nSUMMARY:AAPL ex-dividend" in ics
    # timed earnings: 4:00 pm EST is 21:00 UTC; one hour long; estimated note; comma escaped
    assert "DTSTART:20270128T210000Z\r\nDTEND:20270128T220000Z\r\nSUMMARY:AAPL earnings\r\nDESCRIPTION:APPLE\\, INC. · Estimated date\\, not confirmed" in ics
    # 8:30 am EDT in July is 12:30 UTC
    assert "DTSTART:20270701T123000Z\r\nDTEND:20270701T133000Z" in ics
    assert "TRIGGER:-PT1H" in ics and "TRIGGER:-PT15H" in ics and "BEGIN:VALARM" in ics
    assert "SUMMARY:MSFT earnings\r\nDESCRIPTION:MICROSOFT CORP\r\nTRANSP:TRANSPARENT" in ics
    assert out["emptyIcs"].count("BEGIN:VEVENT") == 0 and out["emptyIcs"].endswith("END:VCALENDAR\r\n")
    assert out["offsets"] == [-5, -4, -4, -4, -5]
    assert out["escape"] == "a\\,b\\;c\\\\d\\ne"
    folded = out["fold"].split("\r\n")
    assert len(folded) > 1 and all(len(x) <= 75 for x in folded) and all(x.startswith(" ") for x in folded[1:])
    assert "".join([folded[0]] + [x[1:] for x in folded[1:]]) == "SUMMARY:" + "x" * 100
