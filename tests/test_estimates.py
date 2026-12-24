"""Analyst estimates: the Yahoo quoteSummary parser and fetch (stockapp/estimates.py), the page summary
(scripts/build_estimates.py), the raw pull rule, and the Analysts screen's maths and formats (web/estimates.js in node)."""
import datetime as dt
import gzip
import importlib.util
import json
import pathlib
import subprocess

import pandas as pd

from stockapp import estimates

ROOT = pathlib.Path(__file__).resolve().parents[1]


def script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


be = script("build_estimates")
pr = script("pick_raw")
NOW = dt.datetime(2026, 12, 24, 12, 0, tzinfo=dt.timezone.utc)
EPOCH = lambda y, m, d, h=15: int(dt.datetime(y, m, d, h, 0, tzinfo=dt.timezone.utc).timestamp())


def wrap(v):
    return {"raw": v, "fmt": str(v)}


def trend_row(period, end="2027-03-31", eps_avg=2.5, eps_low=2.2, eps_high=2.8, eps_ya=2.0, eps_n=8, eps_g=.25,
              rev_avg=1e9, rev_low=9e8, rev_high=1.1e9, rev_ya=9e8, rev_n=6, rev_g=.11111,
              cur=2.5, d7=2.45, d30=2.4, d60=2.3, d90=2.2, up7=2, up30=4, down7=0, down30=1):
    return {"period": period, "endDate": end, "growth": wrap(eps_g),
            "earningsEstimate": {"avg": wrap(eps_avg), "low": wrap(eps_low), "high": wrap(eps_high), "yearAgoEps": wrap(eps_ya),
                                 "numberOfAnalysts": wrap(eps_n), "growth": wrap(eps_g), "earningsCurrency": "USD"},
            "revenueEstimate": {"avg": wrap(rev_avg), "low": wrap(rev_low), "high": wrap(rev_high), "yearAgoRevenue": wrap(rev_ya),
                                "numberOfAnalysts": wrap(rev_n), "growth": wrap(rev_g), "revenueCurrency": "USD"},
            "epsTrend": {"current": wrap(cur), "7daysAgo": wrap(d7), "30daysAgo": wrap(d30), "60daysAgo": wrap(d60), "90daysAgo": wrap(d90)},
            "epsRevisions": {"upLast7days": wrap(up7), "upLast30days": wrap(up30), "downLast30days": wrap(down30), "downLast7Days": wrap(down7)}}


def fixture():
    return {
        "financialData": {"currentPrice": 100.0, "targetMeanPrice": 120.0, "targetMedianPrice": 118.0, "targetHighPrice": 150.0,
                          "targetLowPrice": 80.0, "numberOfAnalystOpinions": 10, "recommendationMean": 2.1, "recommendationKey": "buy"},
        "recommendationTrend": {"trend": [
            {"period": "0m", "strongBuy": 3, "buy": 4, "hold": 2, "sell": 1, "strongSell": 0},
            {"period": "-1m", "strongBuy": 2, "buy": 5, "hold": 2, "sell": 1, "strongSell": 0},
            {"period": "-2m", "strongBuy": 2, "buy": 4, "hold": 3, "sell": 1, "strongSell": 0},
            {"period": "-3m", "strongBuy": 1, "buy": 5, "hold": 3, "sell": 1, "strongSell": 0}]},
        "earningsTrend": {"trend": [
            trend_row("0q"),
            trend_row("+1q", end="2027-06-30", eps_avg=-0.5, eps_low=-0.7, eps_high=-0.3, eps_ya=-0.4, rev_avg=2e9, rev_ya=1.8e9, cur=-0.5, d90=-0.4),
            trend_row("0y", end="2027-12-31", eps_avg=10.0, eps_ya=8.0, rev_avg=4e9, rev_ya=3.6e9),
            trend_row("+1y", end="2028-12-31", eps_avg=12.0, eps_ya=10.0, rev_avg=4.5e9, rev_ya=4e9),
            {"period": "LTG", "growth": wrap(.1)}]},
        "earningsHistory": {"history": [
            {"quarter": {"fmt": "2026-09-30", "raw": 1790726400}, "epsActual": wrap(2.4), "epsEstimate": wrap(2.2), "epsDifference": wrap(.2), "surprisePercent": wrap(.0909)},
            {"quarter": {"fmt": "2026-06-30"}, "epsActual": wrap(-.4), "epsEstimate": wrap(-.5), "epsDifference": wrap(.1), "surprisePercent": wrap(.2)},
            {"quarter": {"fmt": "2015-09-30"}, "epsActual": wrap(1.0), "epsEstimate": wrap(1.0), "epsDifference": wrap(0), "surprisePercent": wrap(0)}]},
        "calendarEvents": {"earnings": {"earningsDate": [1801170000], "isEarningsDateEstimate": True},
                           "exDividendDate": {"raw": EPOCH(2027, 1, 15, 0), "fmt": "2027-01-15"},
                           "dividendDate": EPOCH(2027, 2, 3, 0)},
        "upgradeDowngradeHistory": {"history": [
            {"epochGradeDate": EPOCH(2026, 12, 1), "firm": "Firm A", "toGrade": "Buy", "fromGrade": "Hold", "action": "up",
             "priceTargetAction": "Announces", "currentPriceTarget": 120.0, "priorPriceTarget": 0.0},
            {"epochGradeDate": EPOCH(2026, 11, 20), "firm": "Firm B", "toGrade": "Buy", "fromGrade": "Buy", "action": "main",
             "priceTargetAction": "Raises", "currentPriceTarget": 125.0, "priorPriceTarget": 120.0}]}}


def test_parse_full_record():
    r = estimates.parse(fixture(), NOW)
    assert r["px"] == {"mean": 120.0, "median": 118.0, "high": 150.0, "low": 80.0, "n": 10}
    assert r["rat"]["mean"] == 2.1 and r["rat"]["key"] == "buy"
    assert r["rat"]["counts"]["0m"] == [3, 4, 2, 1, 0] and r["rat"]["counts"]["-3m"] == [1, 5, 3, 1, 0]
    assert r["eps"]["0q"] == {"end": "2027-03-31", "avg": 2.5, "low": 2.2, "high": 2.8, "ya": 2.0, "n": 8, "g": .25}
    assert r["eps"]["+1q"]["avg"] == -0.5 and r["eps"]["+1q"]["end"] == "2027-06-30"          # a loss stays negative
    assert r["rev"]["0y"]["avg"] == 4e9 and r["rev"]["0y"]["g"] == .11111
    assert "LTG" not in r["eps"]
    assert r["tr"]["0q"] == {"cur": 2.5, "d7": 2.45, "d30": 2.4, "d60": 2.3, "d90": 2.2}
    assert r["rv"]["0q"] == {"u7": 2, "u30": 4, "d7": 0, "d30": 1}                              # a real zero is kept
    assert r["cur"] == {"eps": "USD", "rev": "USD"}
    assert r["surp"] == [["2026-09-30", 2.4, 2.2, 0.0909], ["2026-06-30", -0.4, -0.5, 0.2]]      # old quarter dropped, newest first
    assert r["next"] == {"d": "2027-01-28", "t": "16:00", "est": True}                         # US Eastern date and time
    assert r["exdiv"] == "2027-01-15" and r["div"] == "2027-02-03"                            # dates read in UTC
    assert r["ud"][0] == ["2026-12-01", "Firm A", "up", "Hold", "Buy", "Announces", 120.0, None]
    assert r["ud"][1][0] == "2026-11-20" and r["ud"][1][6:] == [125.0, 120.0]                 # a zero prior target is no target


def test_parse_missing_partial_and_stale():
    assert estimates.parse({}, NOW) is None
    # a shell with old Yahoo leftovers and no coverage: no targets, ratings, estimates, recent results, date or changes
    empty = {"financialData": {"currentPrice": .69, "recommendationKey": "none"},
             "recommendationTrend": {"trend": []},
             "earningsTrend": {"trend": [{"period": p, "endDate": "2016-12-31", "earningsEstimate": {}, "revenueEstimate": {}} for p in estimates.PERIODS]},
             "earningsHistory": {"history": [{"quarter": {"fmt": "2015-09-30"}, "epsActual": wrap(-1), "epsEstimate": wrap(-1)}]},
             "calendarEvents": {"earnings": {"earningsDate": []}}, "upgradeDowngradeHistory": {"history": []}}
    assert estimates.parse(empty, NOW) is None
    # old Yahoo leftovers with zero estimates and no analysts are not data
    zeros = {"earningsTrend": {"trend": [{"period": "0y", "endDate": "2016-12-31",
                                          "earningsEstimate": {"avg": wrap(0), "low": wrap(0), "high": wrap(0), "numberOfAnalysts": wrap(0)},
                                          "revenueEstimate": {"avg": wrap(0), "low": wrap(0), "high": wrap(0), "numberOfAnalysts": wrap(0)},
                                          "epsTrend": {"current": wrap(0)}, "epsRevisions": {"upLast7days": wrap(0)}}]}}
    assert estimates.parse(zeros, NOW) is None
    assert estimates.parse({"financialData": {"numberOfAnalystOpinions": 0, "recommendationMean": 0}}, NOW) is None
    # estimates on file, no price target
    only = {"financialData": {"recommendationKey": "none"}, "earningsTrend": {"trend": [trend_row("0q")]}}
    r = estimates.parse(only, NOW)
    assert "px" not in r and "rat" not in r and r["eps"]["0q"]["avg"] == 2.5
    # only a target and no estimate: still useful, missing figures stay null
    t = estimates.parse({"financialData": {"targetMeanPrice": 50.0, "numberOfAnalystOpinions": 1}}, NOW)
    assert t == {"px": {"mean": 50.0, "median": None, "high": None, "low": None, "n": 1}}
    # a past earnings date is dropped; a missing time is left out; a confirmed date has no est flag
    cal = {"earnings": {"earningsDate": [EPOCH(2026, 1, 1), int(dt.datetime(2027, 2, 10, 5, 0, tzinfo=dt.timezone.utc).timestamp())],
                        "isEarningsDateEstimate": False}}
    assert estimates.next_earnings(cal, NOW) == {"d": "2027-02-10"}                             # midnight Eastern has no time
    assert estimates.next_earnings({"earnings": {"earningsDate": [EPOCH(2026, 1, 1)]}}, NOW) is None


def test_parse_dividend_dates_formats_and_errors():
    day = EPOCH(2027, 1, 15, 0)
    assert estimates.iso_date(day) == "2027-01-15"                                             # midnight UTC stays that day
    assert estimates.iso_date(day * 1000) == "2027-01-15"                                      # milliseconds
    assert estimates.iso_date({"raw": day, "fmt": "x"}) == "2027-01-15"
    assert estimates.iso_date({"fmt": "2027-01-15"}) == "2027-01-15"
    assert estimates.iso_date("2027-01-15") == "2027-01-15"
    assert estimates.iso_date("2027-01-15T13:30:00Z") == "2027-01-15"
    assert estimates.iso_date("Jan 15, 2027") == "2027-01-15"
    assert estimates.iso_date(str(day)) == "2027-01-15"
    for bad in (None, True, False, 0, -1, float("nan"), float("inf"), "", "not a date", "2027-02-30",
                "2027-13-01", {}, {"raw": None, "fmt": None}, 10 ** 20):
        assert estimates.iso_date(bad) is None, bad
    # calendar dates alone are useful data even without analyst estimates
    r = estimates.parse({"calendarEvents": {"exDividendDate": day, "dividendDate": day + 19 * 86400}}, NOW)
    assert r == {"exdiv": "2027-01-15", "div": "2027-02-03"}
    r = estimates.parse({"financialData": {"targetMeanPrice": 50.0},
                         "calendarEvents": {"exDividendDate": "nonsense", "dividendDate": None}}, NOW)
    assert "exdiv" not in r and "div" not in r
    # a non-dict calendarEvents doesn't stop parsing the rest
    assert estimates.parse({"financialData": {"targetMeanPrice": 50.0}, "calendarEvents": "oops"}, NOW) == \
        {"px": {"mean": 50.0, "median": None, "high": None, "low": None, "n": None}}


def test_parse_surprise_fallback_and_change_limit():
    hist = [{"quarter": {"fmt": "2026-09-30"}, "epsActual": wrap(2.4), "epsEstimate": wrap(2.0)}]
    assert estimates.surprises(hist, NOW)[0][3] == 0.2                                         # computed when Yahoo omits it
    many = [{"epochGradeDate": EPOCH(2026, 1, 1) + i * 60, "firm": f"F{i}", "action": "main"} for i in range(40)]
    got = estimates.changes(many)
    assert len(got) == 30 and got[0][1] == "F39" and got[0][5] is None                        # newest first, capped


def test_universe_reads_tickers_zip_then_site_list(tmp_path, monkeypatch):
    import zipfile
    raw = tmp_path / "raw" / "sharadar" / "20261224T000000Z"
    raw.mkdir(parents=True)
    csv = "table,ticker,isdelisted,category,lastpricedate\nstocks,AAA,N,Domestic Common Stock,2026-12-22\nstocks,PREF,N,Domestic Preferred Stock,2026-12-22\n"
    with zipfile.ZipFile(raw / "tickers.zip", "w") as z:
        z.writestr("TICKERS.csv", csv)
    monkeypatch.setattr(estimates.stockapp, "RAW", tmp_path / "raw")
    monkeypatch.setattr(estimates.stockapp, "DERIVED", tmp_path / "derived")
    assert estimates.universe() == ["AAA"]
    import shutil
    shutil.rmtree(tmp_path / "raw" / "sharadar")
    site = tmp_path / "derived" / "stock-lookup" / "site"
    site.mkdir(parents=True)
    (site / "index.json").write_text(json.dumps({"list": [["BBB", "B", "x", 1]]}))
    assert estimates.universe() == ["BBB"]


def test_universe_filters_tickers():
    day = dt.date(2026, 12, 22)
    t = pd.DataFrame([
        {"table": "stocks", "ticker": "AAPL", "isdelisted": "N", "category": "Domestic Common Stock Primary Class", "lastpricedate": str(day)},
        {"table": "stocks", "ticker": "AAPL", "isdelisted": "N", "category": "Domestic Common Stock Primary Class", "lastpricedate": str(day)},
        {"table": "stocks", "ticker": "BRK.B", "isdelisted": "N", "category": "Domestic Common Stock Secondary Class", "lastpricedate": str(day - dt.timedelta(days=10))},
        {"table": "stocks", "ticker": "PREF", "isdelisted": "N", "category": "Domestic Preferred Stock", "lastpricedate": str(day)},
        {"table": "stocks", "ticker": "CEF", "isdelisted": "N", "category": "Closed-End Fund", "lastpricedate": str(day)},
        {"table": "stocks", "ticker": "OLD", "isdelisted": "N", "category": "Domestic Common Stock", "lastpricedate": str(day - dt.timedelta(days=60))},
        {"table": "stocks", "ticker": "GONE", "isdelisted": "Y", "category": "Domestic Common Stock", "lastpricedate": str(day)},
        {"table": "funds", "ticker": "SPY", "isdelisted": "N", "category": "ETF", "lastpricedate": str(day)},
        {"table": "stocks", "ticker": "", "isdelisted": "N", "category": "Domestic Common Stock", "lastpricedate": str(day)},
    ])
    assert estimates.universe_from_tickers(t) == ["AAPL", "BRK.B"]
    assert estimates.universe_from_tickers(pd.DataFrame()) == []


def test_fetch_saves_compact_snapshot_and_failures(tmp_path, monkeypatch):
    monkeypatch.setattr(estimates.stockapp, "RAW", tmp_path)
    monkeypatch.setattr(estimates.stockapp, "captured_now", lambda: "20261224T000000Z")
    monkeypatch.setattr(estimates.time, "sleep", lambda s: None)
    calls = {}

    def fake(t):
        calls[t] = calls.get(t, 0) + 1
        if t == "AAA":
            return fixture()
        if t == "BBB":
            if calls[t] == 1:
                raise TimeoutError("slow")
            return fixture()
        if t == "CCC":
            raise ValueError("broken")
        if t == "DDD":
            raise estimates.stockapp.Empty("none")
        return {}

    logs = []
    folder = estimates.fetch(["AAA", "BBB", "CCC", "DDD", "EEE"], workers=2, get=fake, log=logs.append)
    assert folder == tmp_path / estimates.DATASET / "20261224T000000Z"
    raw = json.loads(gzip.decompress((folder / "estimates.json.gz").read_bytes()))
    assert raw["source"] == estimates.SOURCE and raw["fetched_at"].startswith("2026-12-24") and raw["requested"] == 5
    assert set(raw["tickers"]) == {"AAA", "BBB"} and raw["tickers"]["AAA"]["fetched_at"] and raw["tickers"]["AAA"]["source"] == estimates.SOURCE
    assert raw["tickers"]["AAA"]["px"]["mean"] == 120.0
    assert raw["no_data"] == ["DDD", "EEE"] and sorted(raw["failed"]) == ["CCC"] and calls["BBB"] == 2
    manifest = json.loads((folder / "manifest.json").read_text())
    assert list(manifest["files"]) == ["estimates.json.gz"] and len(manifest["files"]["estimates.json.gz"]["sha256"]) == 64
    assert any("with data" in line for line in logs)


def test_build_summary_and_site(tmp_path, monkeypatch):
    rec = estimates.parse(fixture(), NOW)
    rec = {"fetched_at": "2026-12-24T12:00:00+00:00", "source": estimates.SOURCE, **rec}
    rec["ud"] = [[f"2026-12-{(i % 28) + 1:02d}", f"F{i}", "main", None, "Buy", None, None, None] for i in range(30)]
    s = be.summary(rec, "2026-12-01")
    assert s["at"] == "2026-12-24" and s["px"]["mean"] == 120.0
    assert s["rat"]["now"] == [3, 4, 2, 1, 0] and s["rat"]["m1"] == [2, 5, 2, 1, 0] and s["rat"]["m3"] == [1, 5, 3, 1, 0] and "m2" not in s["rat"]
    assert len(s["ud"]) == 25 and s["surp"][0][0] == "2026-09-30"
    assert s["exdiv"] == "2027-01-15" and s["div"] == "2027-02-03"
    assert be.summary(None) is None and be.summary({"fetched_at": "2026-12-24"}) is None
    assert be.summary({"fetched_at": "2026-12-24", "px": {"mean": 1.2345678}}) == {"at": "2026-12-24", "px": {"mean": 1.2346}}
    assert be.summary({"fetched_at": "2026-12-24", "exdiv": "2027-01-15", "div": "nonsense"}) == {"at": "2026-12-24", "exdiv": "2027-01-15"}

    site = tmp_path / "site"
    site.mkdir()
    (site / "index.json").write_text(json.dumps({"list": [["AAA", "A", "x", 1], ["BBB", "B", "x", 1], ["CCC", "C", "x", 1]]}))
    for t in ("AAA", "BBB", "CCC"):
        (site / f"{t}.json").write_text(json.dumps({"t": t, "close": 100.0}))
    raw = tmp_path / "raw" / estimates.DATASET / "20261224T120000Z"
    raw.mkdir(parents=True)
    snap = {"source": estimates.SOURCE, "fetched_at": "2026-12-24T12:00:00+00:00", "tickers": {"AAA": rec, "BBB": {"fetched_at": "2026-12-24T12:00:00+00:00", "px": {"n": 2}}}}
    (raw / "estimates.json.gz").write_bytes(gzip.compress(json.dumps(snap).encode()))
    monkeypatch.setattr(be, "DATA", tmp_path)
    monkeypatch.setattr(be.stockapp, "RAW", tmp_path / "raw")
    be.main()
    assert json.loads((site / "AAA.json").read_text())["est"]["px"]["mean"] == 120.0
    assert json.loads((site / "BBB.json").read_text())["est"] == {"at": "2026-12-24", "px": {"n": 2}}
    assert json.loads((site / "CCC.json").read_text())["est"] is None
    ix = json.loads((site / "index.json").read_text())
    assert ix["estimates"] == {"at": "2026-12-24", "companies": 2}


def test_build_without_raw_leaves_pages_alone(tmp_path, monkeypatch, capsys):
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.json").write_text(json.dumps({"list": [["AAA", "A", "x", 1]]}))
    (site / "AAA.json").write_text(json.dumps({"t": "AAA"}))
    monkeypatch.setattr(be, "DATA", tmp_path)
    monkeypatch.setattr(be.stockapp, "RAW", tmp_path / "raw")
    be.main()
    assert "no analyst estimates stored" in capsys.readouterr().out
    assert "est" not in json.loads((site / "AAA.json").read_text())


def test_pull_takes_newest_estimates_folder():
    s3 = {d: {} for d in pr.DATASETS}
    s3["yahoo-estimates"] = {"20261221T0530Z": {"estimates.json.gz": 10, "manifest.json": 1}, "20261224T0530Z": {"estimates.json.gz": 11, "manifest.json": 1}}
    want = {k: v for k, v in pr.pick(s3).items() if k.startswith("yahoo-estimates/")}
    assert want == {"yahoo-estimates/20261224T0530Z": {"*"}}


def js(body: str, **data):
    code = f"const E=require({json.dumps(str(ROOT / 'web/estimates.js'))});const D=JSON.parse(require('fs').readFileSync(0));const out=(()=>{{{body}}})();console.log(JSON.stringify(out))"
    r = subprocess.run(["node", "-e", code], input=json.dumps(data), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_screen_maths_and_formats():
    got = js("""const r=v=>v==null?null:+v.toFixed(9);return {
      up: r(E.upside(120, 100)), down: r(E.upside(80, 100)), upNone: E.upside(null, 100), upZero: E.upside(120, 0),
      pe: E.forwardPE(100, 5), peLoss: E.forwardPE(100, -2), peZero: E.forwardPE(100, 0), peNone: E.forwardPE(100, null),
      g: r(E.growth(110, 100)), gLoss: E.growth(-10, 100), gNegBase: E.growth(110, -100), gNone: E.growth(null, 100),
      total: E.ratingTotal([3, 4, 2, 1, 0]), totalEmpty: E.ratingTotal([]), totalNone: E.ratingTotal(null),
      share: r(E.ratingShare([3, 4, 2, 1, 0], 0)), shareNone: E.ratingShare(null, 0),
      t1: E.clock("16:00"), t2: E.clock("08:30"), t3: E.clock("00:15"), t4: E.clock("12:00"), t5: E.clock(null), t6: E.clock("25:00"),
      st1: E.stale("2026-11-01", "2026-12-24", 30), st2: E.stale("2026-12-01", "2026-12-24", 30), st3: E.stale(null, "2026-12-24"),
      un1: E.upcoming({d: "2027-01-28"}, "2026-12-22"), un2: E.upcoming({d: "2026-01-28"}, "2026-12-22"), un3: E.upcoming(null, "2026-12-22"),
      a1: E.action("up", "Raises"), a2: E.action("main", "Maintains"), a3: E.action("bogus", null), a4: E.action("init", "Announces"),
      r1: E.rating("Hold", "Buy"), r2: E.rating("Buy", "Buy"), r3: E.rating(null, "Buy"), r4: E.rating(null, null)
    }""")
    assert got == {"up": .2, "down": -.2, "upNone": None, "upZero": None,
                   "pe": 20, "peLoss": None, "peZero": None, "peNone": None,
                   "g": .1, "gLoss": None, "gNegBase": None, "gNone": None,
                   "total": 10, "totalEmpty": None, "totalNone": None, "share": .3, "shareNone": None,
                   "t1": "4:00 pm", "t2": "8:30 am", "t3": "12:15 am", "t4": "12:00 pm", "t5": None, "t6": None,
                   "st1": True, "st2": False, "st3": False,
                   "un1": True, "un2": False, "un3": False,
                   "a1": "Upgrade, raises target", "a2": "Keeps rating, keeps target", "a3": "Changes rating", "a4": "Starts coverage, sets target",
                   "r1": "Hold → Buy", "r2": "Buy", "r3": "Buy", "r4": None}
