"""The upcoming events calendar: calendar.json from scripts/build_estimates.py, and the Calendar tab's pure functions
(web/calendar.js in node)."""
import datetime as dt
import gzip
import importlib.util
import json
import pathlib
import subprocess

from stockapp import estimates

ROOT = pathlib.Path(__file__).resolve().parents[1]


def script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


be = script("build_estimates")


def site_index(prices="2026-12-22"):
    return {"prices": prices, "list": [
        ["AAPL", "APPLE INC", "Hardware", 3.5e12],
        ["MSFT", "MICROSOFT CORP", "Software", 2.8e12],
        ["KO", "COCA COLA CO", "Drinks", 2e11],
        ["O", "REALTY INCOME CORP", "Real estate", 4e10],
        ["SMALL", "SMALL CO", "Other", None],
    ]}


def snapshot():
    at = "2026-12-24T12:00:00+00:00"
    return {"fetched_at": at, "tickers": {
        "AAPL": {"fetched_at": at, "next": {"d": "2027-01-28", "t": "16:00", "est": True},
                 "exdiv": "2027-01-15", "div": "2027-02-03"},
        "MSFT": {"fetched_at": at, "next": {"d": "2026-12-22"}, "exdiv": "2027-01-28"},
        "KO": {"fetched_at": at, "exdiv": "2026-12-01", "div": "2027-02-20"},
        "O": {"fetched_at": at, "exdiv": "2027-02-21", "div": "not a date"},
        "SMALL": {"fetched_at": at, "next": {"d": "2027-01-28", "t": "7:30", "est": False}},
        "EXTRA": {"fetched_at": at, "next": {"d": "2027-01-02"}},
    }}


def test_calendar_events_window_types_order_and_fields():
    cal = be.build_calendar(snapshot(), site_index())
    assert cal["as_of"] == "2026-12-22" and cal["through"] == "2027-02-20" and cal["days"] == 60
    assert cal["estimates_at"] == "2026-12-24" and "stale" not in cal
    events = cal["events"]
    assert [(e["d"], e["type"], e["t"]) for e in events] == [
        ("2026-12-22", "earnings", "MSFT"),          # the prices date itself is included
        ("2027-01-15", "exdiv", "AAPL"),
        ("2027-01-28", "earnings", "AAPL"),          # earnings before ex-dividend on the same day
        ("2027-01-28", "earnings", "SMALL"),         # ticker order; time padded; false estimate flag left out
        ("2027-01-28", "exdiv", "MSFT"),
        ("2027-02-03", "dividend", "AAPL"),
        ("2027-02-20", "dividend", "KO"),            # exactly 60 days later is included
    ]
    msft = events[0]
    assert msft == {"d": "2026-12-22", "type": "earnings", "t": "MSFT", "name": "MICROSOFT CORP", "cap": 2.8e12}
    aapl = events[2]
    assert aapl["time"] == "16:00" and aapl["est"] is True and aapl["name"] == "APPLE INC" and aapl["cap"] == 3.5e12
    small = events[3]
    assert small["time"] == "07:30" and "est" not in small and "cap" not in small
    # past, beyond 60 days, invalid dates and tickers not in the site index are left out
    assert all(e["t"] != "EXTRA" for e in events)
    assert all(e["d"] >= "2026-12-22" and e["d"] <= "2027-02-20" for e in events)
    json.dumps(cal, allow_nan=False)


def test_calendar_missing_stale_empty_and_fallbacks():
    ix = site_index()
    empty = be.build_calendar(None, ix)
    assert empty == {"as_of": "2026-12-22", "through": "2027-02-20", "days": 60, "estimates_at": None, "events": []}
    assert be.build_calendar({"fetched_at": "2026-12-24", "tickers": {}}, ix)["events"] == []
    # no newest prices date: fall back to the build day
    fallback = be.build_calendar(snapshot(), {"prices": "bad", "list": ix["list"]}, today=dt.date(2026, 12, 22))
    assert fallback["as_of"] == "2026-12-22" and len(fallback["events"]) == 7
    # an old snapshot is flagged and its past dates are dropped; valid future dates stay
    old = {"fetched_at": "2026-11-01T00:00:00+00:00", "tickers": {
        "AAPL": {"next": {"d": "2026-11-15"}, "exdiv": "2026-12-30"},
        "KO": {"div": "2026-12-01"},
    }}
    stale = be.build_calendar(old, ix)
    assert stale["stale"] is True and stale["estimates_at"] == "2026-11-01"
    assert [(e["d"], e["type"], e["t"]) for e in stale["events"]] == [("2026-12-30", "exdiv", "AAPL")]
    # malformed index rows and records don't stop the rest
    messy = {"prices": "2026-12-22", "list": [None, [], ["", "Blank"], ["KO", "COCA COLA CO", "Drinks", 2e11]]}
    got = be.build_calendar({"fetched_at": "2026-12-24", "tickers": {"KO": {"next": "oops", "exdiv": 1798761600}}}, messy)
    assert [(e["d"], e["type"], e["t"]) for e in got["events"]] == [("2027-01-01", "exdiv", "KO")]


def test_main_writes_calendar_json_and_est(tmp_path, monkeypatch):
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.json").write_text(json.dumps({"prices": "2026-12-22",
        "list": [["AAA", "AAA CO", "x", 100], ["BBB", "BBB CO", "x", 200], ["CCC", "CCC CO", "x", 300]]}))
    for t in ("AAA", "BBB", "CCC"):
        (site / f"{t}.json").write_text(json.dumps({"t": t, "close": 100.0}))
    raw = tmp_path / "raw" / estimates.DATASET / "20261224T120000Z"
    raw.mkdir(parents=True)
    at = "2026-12-24T12:00:00+00:00"
    snap = {"source": estimates.SOURCE, "fetched_at": at, "tickers": {
        "AAA": {"fetched_at": at, "next": {"d": "2027-01-28", "t": "16:00", "est": True},
                "exdiv": "2027-01-15", "div": "2027-02-03", "px": {"mean": 120.0}},
        "BBB": {"fetched_at": at, "next": {"d": "2026-12-23"}},
    }}
    (raw / "estimates.json.gz").write_bytes(gzip.compress(json.dumps(snap).encode()))
    monkeypatch.setattr(be, "DATA", tmp_path)
    monkeypatch.setattr(be.stockapp, "RAW", tmp_path / "raw")
    be.main()
    a = json.loads((site / "AAA.json").read_text())["est"]
    assert a["next"] == {"d": "2027-01-28", "t": "16:00", "est": True}
    assert a["exdiv"] == "2027-01-15" and a["div"] == "2027-02-03" and a["px"]["mean"] == 120.0
    b = json.loads((site / "BBB.json").read_text())["est"]
    assert b == {"at": "2026-12-24", "next": {"d": "2026-12-23"}}       # no other analyst data needed
    assert json.loads((site / "CCC.json").read_text())["est"] is None
    cal = json.loads((site / "calendar.json").read_text())
    assert cal["as_of"] == "2026-12-22" and cal["through"] == "2027-02-20" and cal["estimates_at"] == "2026-12-24"
    assert [(e["d"], e["type"], e["t"]) for e in cal["events"]] == [
        ("2026-12-23", "earnings", "BBB"),
        ("2027-01-15", "exdiv", "AAA"),
        ("2027-01-28", "earnings", "AAA"),
        ("2027-02-03", "dividend", "AAA"),
    ]


def test_main_without_snapshot_leaves_calendar_absent(tmp_path, monkeypatch, capsys):
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.json").write_text(json.dumps({"prices": "2026-12-22", "list": [["AAA", "AAA CO", "x", 100]]}))
    (site / "AAA.json").write_text(json.dumps({"t": "AAA"}))
    monkeypatch.setattr(be, "DATA", tmp_path)
    monkeypatch.setattr(be.stockapp, "RAW", tmp_path / "raw")
    be.main()
    assert "no analyst estimates stored" in capsys.readouterr().out
    assert not (site / "calendar.json").exists()


def test_calendar_screen_js():
    js = r"""
const vm = require("vm"), fs = require("fs");
const ctx = {document: {querySelector: () => null}, console, URLSearchParams};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync("web/ui.js", "utf8"), ctx);
vm.runInContext(fs.readFileSync("web/calendar.js", "utf8"), ctx);
const C = vm.runInContext("CALENDAR", ctx);
const events = [
  {d: "2026-12-22", type: "earnings", t: "MSFT", name: "MICROSOFT CORP", cap: 2.8e12, time: "16:00", est: true},
  {d: "2026-12-23", type: "exdiv", t: "KO", name: "COCA COLA CO", cap: 2e11},
  {d: "2026-12-29", type: "earnings", t: "NVDA", name: "NVIDIA CORP", cap: 3e12, time: "16:00"},
  {d: "2027-01-05", type: "earnings", t: "NOCAP", name: "NO CAP"},
  {d: "2027-01-15", type: "exdiv", t: "AAPL", name: "APPLE INC", cap: 3.5e12},
  {d: "2027-02-03", type: "dividend", t: "KO", name: "COCA COLA CO", cap: 2e11},
  {d: "2027-02-20", type: "dividend", t: "O", name: "REALTY INCOME CORP", cap: 4e10},
  {d: "2026-12-20", type: "earnings", t: "OLD", name: "OLD CO", cap: 1e12},
  {d: "2027-02-21", type: "exdiv", t: "FAR", name: "FAR CO", cap: 1e12},
  {d: "bad", type: "earnings", t: "BAD", name: "BAD CO"},
  {d: "2027-01-06", type: "other", t: "ODD", name: "ODD CO"}
];
const ids = a => a.map(e => e.t + ":" + e.d);
const asOf = "2026-12-22";
const all = C.filterEvents(events, {asOf, type: "all", days: "60", size: "0", q: ""});
console.log(JSON.stringify({
  zone: [C.math.zone("2027-01-15"), C.math.zone("2027-03-13"), C.math.zone("2027-03-14"), C.math.zone("2027-11-06"), C.math.zone("2027-11-07"), C.math.zone("bad")],
  clock: [C.math.clock("16:00", "2027-01-15"), C.math.clock("08:30", "2027-07-01"), C.math.clock("00:15", "2027-01-15"), C.math.clock("12:00", "2027-01-15"), C.math.clock("25:00", "2027-01-15"), C.math.clock(null, "2027-01-15"), C.math.clock("16:00", "")],
  all: ids(all),
  d7: ids(C.filterEvents(events, {asOf, days: "7"})),
  d30: ids(C.filterEvents(events, {asOf, days: "30"})),
  earnings: ids(C.filterEvents(events, {asOf, type: "earnings"})),
  exdiv: ids(C.filterEvents(events, {asOf, type: "exdiv"})),
  dividend: ids(C.filterEvents(events, {asOf, type: "dividend"})),
  qApple: ids(C.filterEvents(events, {asOf, q: "apple"})),
  qCoca: ids(C.filterEvents(events, {asOf, q: "COCA"})),
  qNone: ids(C.filterEvents(events, {asOf, q: "zzz"})),
  big: ids(C.filterEvents(events, {asOf, size: "1e12"})),
  combo: ids(C.filterEvents(events, {asOf, type: "exdiv", q: "ko", size: "1e11"})),
  badType: ids(C.filterEvents(events, {asOf, type: "bogus", days: "bogus"})),
  pastOnly: ids(C.filterEvents([{d: "2026-12-20", type: "earnings", t: "OLD", name: "OLD"}], {asOf})),
  groups: C.groupEvents(all, asOf).map(g => [g.heading, g.rows.map(e => e.t)]).slice(0, 3),
  headings: [C.math.heading("2026-12-22", asOf), C.math.heading("2026-12-23", asOf), C.math.heading("2027-01-15", asOf)],
  counts: C.counts(events, asOf, 7),
  next: C.nextEvent(events, asOf),
  nextLater: C.nextEvent(events, "2026-12-24"),
  hrefs: [C.eventHref({type: "earnings", t: "AAPL"}), C.eventHref({type: "exdiv", t: "KO"}), C.eventHref({type: "dividend", t: "O"})],
  labels: [C.math.typeLabel("earnings"), C.math.typeLabel("exdiv"), C.math.typeLabel("dividend")],
  hash: [C.readHash("#calendar?type=earnings&days=30&size=2e9&q=apple"), C.readHash("#calendar"), C.readHash("#calendar?type=x&days=999")],
  invalidAll: ids(C.filterEvents(events, {asOf, days: "60"})).length
}));
"""
    out = json.loads(subprocess.run(["node", "-e", js], cwd=ROOT, capture_output=True, text=True, check=True).stdout)
    assert out["zone"] == ["EST", "EST", "EDT", "EDT", "EST", ""]
    assert out["clock"] == ["4:00 pm EST", "8:30 am EDT", "12:15 am EST", "12:00 pm EST", None, None, "4:00 pm"]
    assert out["all"] == ["MSFT:2026-12-22", "KO:2026-12-23", "NVDA:2026-12-29", "NOCAP:2027-01-05",
                           "AAPL:2027-01-15", "KO:2027-02-03", "O:2027-02-20"]
    assert out["d7"] == ["MSFT:2026-12-22", "KO:2026-12-23", "NVDA:2026-12-29"]
    assert out["d30"] == ["MSFT:2026-12-22", "KO:2026-12-23", "NVDA:2026-12-29", "NOCAP:2027-01-05", "AAPL:2027-01-15"]
    assert out["earnings"] == ["MSFT:2026-12-22", "NVDA:2026-12-29", "NOCAP:2027-01-05"]
    assert out["exdiv"] == ["KO:2026-12-23", "AAPL:2027-01-15"]
    assert out["dividend"] == ["KO:2027-02-03", "O:2027-02-20"]
    assert out["qApple"] == ["AAPL:2027-01-15"] and out["qCoca"] == ["KO:2026-12-23", "KO:2027-02-03"]
    assert out["qNone"] == [] and out["combo"] == ["KO:2026-12-23"]
    assert out["big"] == ["MSFT:2026-12-22", "NVDA:2026-12-29", "AAPL:2027-01-15"]   # missing market value left out
    assert out["badType"] == out["all"] and out["pastOnly"] == [] and out["invalidAll"] == len(out["all"])
    assert out["groups"] == [["Today · Tue, Dec 22", ["MSFT"]], ["Wed, Dec 23", ["KO"]], ["Tue, Dec 29", ["NVDA"]]]
    assert out["headings"] == ["Today · Tue, Dec 22", "Wed, Dec 23", "Fri, Jan 15, 2027"]
    assert out["counts"] == {"earnings": 2, "exdiv": 1, "dividend": 0}
    assert out["next"]["t"] == "MSFT" and out["nextLater"]["t"] == "NVDA"
    assert out["hrefs"] == ["company.html#AAPL/anr", "company.html#KO", "company.html#O"]
    assert out["labels"] == ["Earnings", "Ex-dividend", "Dividend payment"]
    assert out["hash"][0] == {"type": "earnings", "days": "30", "size": "2e9", "q": "apple"}
    assert out["hash"][1] == {"type": "all", "days": "60", "size": "0", "q": ""}
    assert out["hash"][2] == {"type": "all", "days": "60", "size": "0", "q": ""}
