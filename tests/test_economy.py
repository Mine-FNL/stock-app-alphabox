"""The Economy screen's data: FRED CSV parsing and fetch, YoY and change sums, the yield curve, the release
calendar's date rules, the builder and the page's JS formats."""
import datetime as dt
import gzip
import importlib.util
import json
import pathlib
import subprocess
import sys
import urllib.error

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
from stockapp import economy  # noqa: E402


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BE = load("build_economy", "scripts/build_economy.py")
PR = load("pick_raw", "scripts/pick_raw.py")


# --- CSV parsing and fetch ---

def test_parse_csv_skips_blank_dot_bad_and_keeps_dates():
    text = ("observation_date,DGS10\n2026-12-17,4.99\n2026-12-18,.\n2026-12-19,\n"
            "2026-12-21,5.02\n2026-12-22, 5.02 \nnot-a-date,4.0\n2026-12-23,abc\n2026-12-24,nan\n")
    assert economy.parse_csv(text) == (["2026-12-17", "2026-12-21", "2026-12-22"], [4.99, 5.02, 5.02])
    assert economy.parse_csv("") == ([], [])
    with pytest.raises(ValueError):
        economy.parse_csv("only_one_column\n2026-12-01")


def test_get_series_retries_transient_errors_and_trims_to_five_years(monkeypatch):
    calls = []
    csv_text = ("observation_date,DGS10\n2019-01-02,2.50\n2026-12-21,5.02\n2026-12-22,.\n2026-12-23,5.10\n")

    def fake_read(sid, timeout):
        calls.append(sid)
        if len(calls) == 1:
            raise urllib.error.URLError("temporary")
        return csv_text
    monkeypatch.setattr(economy, "_read", fake_read)
    monkeypatch.setattr(economy.time, "sleep", lambda s: None)
    rec = economy.get_series("DGS10", today=dt.date(2026, 12, 24), retries=1)
    assert len(calls) == 2
    assert rec["dates"] == ["2026-12-21", "2026-12-23"] and rec["values"] == [5.02, 5.1]
    assert rec["name"] == "10-year Treasury yield" and rec["unit"] == "percent" and rec["freq"] == "daily"


def test_get_series_404_fails_without_retry_and_monthly_keeps_six_years(monkeypatch):
    calls = []

    def missing(sid, timeout):
        calls.append(sid)
        raise urllib.error.HTTPError("https://fred.stlouisfed.org/", 404, "Not Found", {}, None)
    monkeypatch.setattr(economy, "_read", missing)
    monkeypatch.setattr(economy.time, "sleep", lambda s: None)
    with pytest.raises(RuntimeError, match="HTTP 404"):
        economy.get_series("GOLDAMGBD228NLBM", today=dt.date(2026, 12, 24), retries=2)
    assert len(calls) == 1

    text = "observation_date,CPIAUCSL\n2020-10-01,0.5\n2020-12-01,1.0\n2021-01-01,2.0\n2026-11-01,3.0\n"
    monkeypatch.setattr(economy, "_read", lambda sid, timeout: text)
    rec = economy.get_series("CPIAUCSL", today=dt.date(2026, 12, 24))
    assert rec["dates"] == ["2020-12-01", "2021-01-01", "2026-11-01"]     # six years for monthly YoY bases, not five


def test_series_catalog_has_new_free_series_and_weekly_keeps_six_years(monkeypatch):
    new = {"DFII10", "T10YIE", "T5YIE", "BAMLH0A0HYM2", "ICSA", "TCU", "HOUST", "RSAFS",
           "UMCSENT", "PCEC96", "BOPGSTB", "M2SL"}
    assert new <= set(economy.SERIES)
    assert economy.SERIES["ICSA"]["freq"] == "weekly" and economy.SERIES["ICSA"]["unit"] == "claims"
    assert economy.SERIES["BAMLH0A0HYM2"]["unit"] == "percentage points"
    text = "observation_date,ICSA\n2020-10-01,800000\n2020-12-05,900000\n2026-12-19,181000\n"
    monkeypatch.setattr(economy, "_read", lambda sid, timeout: text)
    rec = economy.get_series("ICSA", today=dt.date(2026, 12, 24))
    assert rec["dates"] == ["2020-12-05", "2026-12-19"] and rec["freq"] == "weekly"
    assert rec["name"] == "Initial jobless claims" and rec["group"] == "labor"


def test_fetch_saves_partial_snapshot_and_manifest(tmp_path, monkeypatch):
    monkeypatch.setattr(economy.stockapp, "RAW", tmp_path)

    def fake_series(sid, today=None, retries=2, timeout=30.0):
        if sid == "DGS2":
            raise RuntimeError("HTTP 404")
        meta = economy.SERIES[sid]
        return {"id": sid, "name": meta["name"], "unit": meta["unit"], "freq": meta["freq"], "group": meta["group"],
                "dates": ["2026-12-21", "2026-12-22"], "values": [4.0, 4.1]}
    monkeypatch.setattr(economy, "get_series", fake_series)
    folder = economy.fetch(series=["DGS1MO", "DGS2", "DGS10"], captured="20261224T0500Z", today=dt.date(2026, 12, 24))
    assert folder == tmp_path / "fred/20261224T0500Z"
    payload = json.loads(gzip.decompress((folder / "economy.json.gz").read_bytes()))
    assert payload["fetched"] == "20261224T0500Z" and payload["v"] == 1
    assert set(payload["series"]) == {"DGS1MO", "DGS10"} and set(payload["errors"]) == {"DGS2"}
    assert payload["series"]["DGS10"]["values"] == [4.0, 4.1]
    manifest = json.loads((folder / "manifest.json").read_text())
    assert set(manifest["files"]) == {"economy.json.gz"}
    assert len(manifest["files"]["economy.json.gz"]["sha256"]) == 64


def test_fetch_raises_and_stores_nothing_when_every_series_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(economy.stockapp, "RAW", tmp_path)
    monkeypatch.setattr(economy, "get_series", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("down")))
    with pytest.raises(economy.stockapp.Empty):
        economy.fetch(series=["DGS10"], captured="20261224T0500Z")
    assert not (tmp_path / "fred").exists()


# --- YoY, change, GDP and the curve ---

def test_yoy_dates_changes_and_annualized_gdp():
    monthly = [("2025-01-01", 100.0), ("2025-02-01", 101.0), ("2026-01-01", 102.0), ("2026-02-01", 103.02)]
    yoy = BE.yoy_pairs(monthly)
    assert yoy[0][0] == "2026-01-01" and yoy[0][1] == pytest.approx(2.0)
    assert yoy[1][0] == "2026-02-01" and yoy[1][1] == pytest.approx(2.0)
    assert BE.yoy_pairs([("2025-01-01", 100.0), ("2025-03-01", 110.0), ("2026-03-01", 121.0)]) == [
        ("2026-03-01", pytest.approx(10.0))]
    pay = [("2026-09-01", 159000.0), ("2026-10-01", 159100.0), ("2026-11-01", 159250.0)]
    assert BE.change_pairs(pay, 1, 1000.0) == [("2026-10-01", pytest.approx(100000.0)), ("2026-11-01", pytest.approx(150000.0))]
    gdp = [("2026-01-01", 100.0), ("2026-04-01", 101.0), ("2026-07-01", 102.01)]
    q = BE.annualized_qoq_pairs(gdp)
    assert q[0][0] == "2026-04-01" and q[0][1] == pytest.approx((1.01 ** 4 - 1) * 100)
    assert q[1][1] == pytest.approx((1.01 ** 4 - 1) * 100)
    assert BE.add_months("2024-02-29", -12) == dt.date(2023, 2, 28)
    assert BE.add_months("2026-12-22", -1).isoformat() == "2026-11-22"


def test_curve_at_uses_nearest_earlier_date_and_nulls_stale_tenors():
    maps = {
        "DGS2": {"2026-11-13": 4.2, "2026-12-22": 4.9},
        "DGS10": {"2026-11-13": 4.5, "2026-12-22": 5.02},
        "DGS5": {"2026-11-13": 4.4, "2026-12-22": 4.86},
        "DGS1": {"2026-11-13": 4.3, "2026-12-18": 4.74},        # four days old: used within the week
        "DGS30": {"2026-11-13": 5.3, "2026-10-01": 5.25},       # over a week old on 22 Dec: null
    }
    latest = BE.curve_at(maps, "2026-12-22")
    assert latest["date"] == "2026-12-22"
    assert latest["values"]["10Y"] == 5.02 and latest["values"]["2Y"] == 4.9 and latest["values"]["5Y"] == 4.86
    assert latest["values"]["1Y"] == 4.74 and latest["values"]["30Y"] is None and latest["values"]["1M"] is None
    earlier = BE.curve_at(maps, "2026-11-22")
    assert earlier["date"] == "2026-11-13" and earlier["values"]["30Y"] == 5.3 and earlier["values"]["10Y"] == 4.5
    assert BE.curve_at(maps, "2020-01-01") is None


# --- Release calendar ---

def events_by_key(events):
    return {(e["name"], e["date"]): e for e in events}


def test_calendar_rules_for_a_fixed_today():
    ev = BE.calendar_events(dt.date(2027, 1, 4))
    by = events_by_key(ev)
    assert [e["date"] for e in ev] == sorted(e["date"] for e in ev)
    # payrolls: January 2027's first Friday is New Year's Day, so the release moves a week later (as in 2021)
    assert by[("Nonfarm payrolls", "2027-01-08")]["est"] is True and by[("Nonfarm payrolls", "2027-01-08")]["time"] == "8:30"
    assert by[("Consumer price index", "2027-01-12")]["est"] is True
    assert by[("Producer price index", "2027-01-14")]["est"] is True
    assert by[("Retail sales", "2027-01-18")]["date"] == "2027-01-18"      # the 16th is a Saturday: next weekday
    assert by[("GDP, advance estimate", "2027-01-28")]["est"] is True and by[("GDP, advance estimate", "2027-01-28")]["time"] == "8:30"
    assert by[("PCE price index", "2027-01-29")]["date"] == "2027-01-29"   # the 31st is a Sunday: last weekday
    assert by[("FOMC decision", "2027-01-27")]["est"] is False and by[("FOMC decision", "2027-01-27")]["time"] == "14:00"
    claims = [e["date"] for e in ev if e["name"] == "Jobless claims"]
    assert claims == ["2027-01-07", "2027-01-14", "2027-01-21", "2027-01-28"]
    assert all(e["est"] is False and e["time"] == "8:30" for e in ev if e["name"] == "Jobless claims")


def test_calendar_window_edges_and_fourth_of_july_payrolls():
    ev = BE.calendar_events(dt.date(2026, 12, 24))
    assert all("2026-12-24" <= e["date"] <= "2027-01-20" for e in ev)      # today through four weeks out, inclusive
    assert events_by_key(ev)[("PCE price index", "2026-12-31")]["est"] is True
    assert events_by_key(ev)[("Nonfarm payrolls", "2027-01-08")]["date"] == "2027-01-08"
    assert not any(e["name"] == "FOMC decision" for e in ev)               # the next decision, Jan 27, is past the window
    assert [e["date"] for e in ev if e["name"] == "Jobless claims"] == ["2026-12-24", "2026-12-31", "2027-01-07", "2027-01-14"]
    # July 2025: the month's first Friday is the Fourth, so payrolls came out on the Thursday (as in 2025)
    p = [e for e in BE.calendar_events(dt.date(2025, 6, 20)) if e["name"] == "Nonfarm payrolls"]
    assert [e["date"] for e in p] == ["2025-07-03"]


def test_build_includes_the_calendar_section(tmp_path):
    raw = snapshot_folder(tmp_path, sample_series())
    out, used = BE.build(raw_folder=raw, today=dt.date(2026, 12, 24))
    cal = out["calendar"]
    assert cal["as_of"] == "2026-12-24" and cal["through"] == "2027-01-20"
    assert {"Jobless claims", "Nonfarm payrolls", "Consumer price index", "Producer price index",
            "Retail sales", "PCE price index"} <= {e["name"] for e in cal["events"]}
    assert not any(e["name"] == "GDP, advance estimate" for e in cal["events"])   # January's is past the window
    assert all(set(e) == {"name", "date", "time", "est"} for e in cal["events"])
    assert [e["date"] for e in cal["events"]] == sorted(e["date"] for e in cal["events"])
    json.dumps(out, allow_nan=False)


def snapshot_folder(tmp_path, series):
    folder = tmp_path / "raw/fred/20261224T0500Z"
    folder.mkdir(parents=True)
    payload = {"v": 1, "fetched": "20261224T0500Z", "source": "test", "series": series, "errors": {}}
    (folder / "economy.json.gz").write_bytes(gzip.compress(json.dumps(payload).encode(), mtime=0))
    return tmp_path / "raw/fred"


def sample_series():
    def s(sid, dates, values):
        meta = economy.SERIES[sid]
        return {"id": sid, "name": meta["name"], "unit": meta["unit"], "freq": meta["freq"], "group": meta["group"],
                "dates": dates, "values": values}
    return {
        "DGS10": s("DGS10", ["2025-12-22", "2026-11-20", "2026-12-21", "2026-12-22"], [4.17, 4.92, 4.99, 5.02]),
        "DGS2": s("DGS2", ["2025-12-22", "2026-11-20", "2026-12-21", "2026-12-22"], [3.44, 4.63, 4.85, 4.85]),
        "T10Y2Y": s("T10Y2Y", ["2026-12-22", "2026-12-23"], [0.1, 0.17]),
        "DFF": s("DFF", ["2026-12-21", "2026-12-22"], [4.14, 4.14]),
        "CPIAUCSL": s("CPIAUCSL", ["2024-11-01", "2025-11-01", "2026-11-01"], [100.0, 102.0, 105.0]),
        "UNRATE": s("UNRATE", ["2026-10-01", "2026-11-01"], [4.1, 4.0]),
        "PAYEMS": s("PAYEMS", ["2026-09-01", "2026-10-01", "2026-11-01"], [159000.0, 159100.0, 159209.0]),
        "GDPC1": s("GDPC1", ["2025-10-01", "2026-01-01", "2026-04-01", "2026-07-01"], [100.0, 101.0, 102.0, 103.02]),
        "BAA10Y": s("BAA10Y", ["2019-01-02", "2025-12-01", "2026-12-22"], [2.0, 1.5, 1.58]),
        "DFII10": s("DFII10", ["2026-12-21", "2026-12-22"], [2.30, 2.35]),
        "T10YIE": s("T10YIE", ["2026-12-21", "2026-12-22"], [2.20, 2.25]),
        "T5YIE": s("T5YIE", ["2026-12-21", "2026-12-22"], [2.10, 2.15]),
        "BAMLH0A0HYM2": s("BAMLH0A0HYM2", ["2026-12-21", "2026-12-22"], [3.50, 3.60]),
        "ICSA": s("ICSA", ["2026-12-05", "2026-12-12", "2026-12-19"], [200000.0, 190000.0, 181000.0]),
        "TCU": s("TCU", ["2026-10-01", "2026-11-01"], [78.0, 78.5]),
        "RSAFS": s("RSAFS", ["2025-11-01", "2026-11-01"], [700000.0, 735000.0]),
        "UMCSENT": s("UMCSENT", ["2026-10-01", "2026-11-01"], [60.0, 61.5]),
        "PCEC96": s("PCEC96", ["2025-11-01", "2026-11-01"], [11000.0, 11220.0]),
        "HOUST": s("HOUST", ["2026-10-01", "2026-11-01"], [1350.0, 1400.0]),
        "BOPGSTB": s("BOPGSTB", ["2026-10-01", "2026-11-01"], [-65000.0, -60000.0]),
        "M2SL": s("M2SL", ["2025-11-01", "2026-11-01"], [20000.0, 21000.0]),
        "VIXCLS": s("VIXCLS", ["2026-10-01", "2026-10-02"], [20.0, 21.0]),       # stale for a daily series
    }


def test_build_writes_curve_indicators_histories_and_staleness(tmp_path):
    raw = snapshot_folder(tmp_path, sample_series())
    out, used = BE.build(raw_folder=raw)
    assert used is not None and used.parent.name == "20261224T0500Z"
    assert out["fetched"] == "2026-12-24" and out["as_of"] == "2026-12-23"
    assert "VIXCLS" in out["stale"]
    curve = out["curve"]
    assert curve["latest"]["date"] == "2026-12-22"
    assert curve["latest"]["values"]["10Y"] == 5.02 and curve["latest"]["values"]["2Y"] == 4.85
    assert curve["latest"]["values"]["1M"] is None and len(curve["tenors"]) == 11
    assert curve["month_ago"]["date"] == "2026-11-20" and curve["month_ago"]["values"]["10Y"] == 4.92
    assert curve["year_ago"]["date"] == "2025-12-22" and curve["year_ago"]["values"]["2Y"] == 3.44
    ind = out["indicators"]
    assert ind["fed_funds"]["value"] == 4.14 and ind["fed_funds"]["change"] == 0.0
    assert ind["spread_10y_2y"]["value"] == 0.17 and ind["spread_10y_2y"]["prior"] == 0.1
    assert ind["spread_10y_2y"]["unit"] == "percentage points" and ind["spread_10y_2y"]["freq"] == "daily"
    assert ind["cpi_yoy"]["value"] == pytest.approx(2.94) and ind["cpi_yoy"]["prior"] == pytest.approx(2.0)
    assert ind["cpi_yoy"]["date"] == "2026-11-01" and ind["cpi_yoy"]["unit"] == "percent"
    assert ind["unemployment"]["value"] == 4.0 and ind["unemployment"]["prior"] == 4.1 and ind["unemployment"]["change"] == -0.1
    assert ind["payrolls"]["value"] == 109000 and ind["payrolls"]["prior"] == 100000 and ind["payrolls"]["unit"] == "jobs"
    assert ind["gdp_growth"]["value"] == pytest.approx(4.1, abs=0.1) and ind["gdp_growth"]["freq"] == "quarterly"
    assert ind["credit_spread"]["value"] == 1.58 and ind["vix"]["stale"] is True
    assert ind["real_yield_10y"]["value"] == 2.35 and ind["real_yield_10y"]["unit"] == "percent"
    assert ind["breakeven_10y"]["value"] == 2.25 and ind["breakeven_5y"]["value"] == 2.15
    assert ind["high_yield_spread"]["value"] == 3.6 and ind["high_yield_spread"]["unit"] == "percentage points"
    assert ind["initial_claims"]["value"] == 181000 and ind["initial_claims"]["prior"] == 190000
    assert ind["initial_claims"]["change"] == -9000 and ind["initial_claims"]["freq"] == "weekly"
    assert ind["initial_claims"]["unit"] == "claims"
    assert ind["capacity_utilization"]["value"] == 78.5
    assert ind["retail_sales_yoy"]["value"] == pytest.approx(5.0)
    assert ind["consumer_sentiment"]["value"] == 61.5 and ind["consumer_sentiment"]["unit"] == "index"
    assert ind["real_pce_yoy"]["value"] == pytest.approx(2.0)
    assert ind["housing_starts"]["value"] == 1400 and ind["housing_starts"]["unit"] == "thousands of units"
    assert ind["trade_balance"]["value"] == -60.0 and ind["trade_balance"]["prior"] == -65.0
    assert ind["trade_balance"]["change"] == 5.0 and ind["trade_balance"]["unit"] == "billions of dollars"
    assert ind["m2_yoy"]["value"] == pytest.approx(5.0)
    assert ind["core_cpi_yoy"]["value"] is None and ind["pce_yoy"]["value"] is None     # dash, never zero
    assert ind["core_cpi_yoy"]["prior"] is None and ind["core_cpi_yoy"]["change"] is None
    assert "credit_spread" in out["series"] and "cpi_yoy" in out["series"] and "unemployment" in out["series"]
    for key in ("real_yield_10y", "breakeven_10y", "high_yield_spread", "initial_claims",
                "retail_sales_yoy", "consumer_sentiment", "real_pce_yoy", "housing_starts", "m2_yoy"):
        assert key in out["series"]
    assert out["series"]["initial_claims"]["freq"] == "weekly"
    assert out["series"]["initial_claims"]["dates"] == ["2026-12-05", "2026-12-12", "2026-12-19"]
    cred = out["series"]["credit_spread"]
    assert cred["dates"][-1] == "2026-12-22" and cred["values"][-1] == 1.58 and "2019-01-02" not in cred["dates"]
    assert out["series"]["cpi_yoy"]["dates"] == ["2025-11-01", "2026-11-01"]
    json.dumps(out, allow_nan=False)


def test_build_without_raw_and_main_output(tmp_path, monkeypatch, capsys):
    out, used = BE.build(raw_folder=tmp_path / "missing")
    assert out is None and used is None
    monkeypatch.setattr(BE.stockapp, "RAW", tmp_path / "raw")
    monkeypatch.setattr(BE.stockapp, "DERIVED", tmp_path / "derived")
    dest = tmp_path / "derived/stock-lookup/site/economy.json"
    dest.parent.mkdir(parents=True)
    dest.write_text("{}")
    BE.main()
    assert "no economy data stored: economy left out" in capsys.readouterr().err
    assert not dest.exists()
    snapshot_folder(tmp_path, sample_series())
    BE.main()
    assert "economy to 2026-12-23" in capsys.readouterr().out
    data = json.loads(dest.read_text())
    assert data["curve"]["latest"]["values"]["10Y"] == 5.02
    assert dest.stat().st_size < 1_000_000


def test_pick_raw_takes_newest_fred_folder_and_status_lists_source():
    s3 = {d: {} for d in PR.DATASETS}
    assert "fred" in PR.DATASETS
    s3["fred"] = {"20261201T0000Z": {"economy.json.gz": 10, "manifest.json": 1},
                  "20261224T0500Z": {"economy.json.gz": 12, "manifest.json": 1}}
    want = PR.pick(s3)
    assert want["fred/20261224T0500Z"] == {"*"} and "fred/20261201T0000Z" not in want
    BS = load("build_status", "scripts/build_status.py")
    assert any(s[0] == "fred" for s in BS.SOURCES)


@pytest.mark.skipif(not __import__("shutil").which("node"), reason="needs node")
def test_js_formatting_summary_and_curve_rows():
    js = r"""
const vm = require("vm"), fs = require("fs");
const ctx = {document: {querySelector: () => null}, console};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync("web/ui.js", "utf8"), ctx);
vm.runInContext(fs.readFileSync("web/economy.js", "utf8"), ctx);
const E = vm.runInContext("ECONOMY", ctx);
const calRows = E.calendarRows([
  {name: "Jobless claims", date: "2027-01-07", time: "8:30", est: false},
  {name: "Nonfarm payrolls", date: "2027-01-08", time: "8:30", est: true},
  {name: "FOMC decision", date: "2027-01-27", time: "14:00", est: false},
  {name: "No time", date: "2027-01-12", time: null, est: true},
  {name: "Already out", date: "2027-01-02", time: "8:30", est: false},
  {name: "Bad date", date: "not-a-date"},
  null], "2027-01-04");
const data = {as_of: "2026-12-23", curve: {
  tenors: [["10Y", "10 years"], ["2Y", "2 years"], ["30Y", "30 years"]],
  latest: {date: "2026-12-22", values: {"10Y": 5.02, "2Y": 4.85, "30Y": 5.41}},
  month_ago: {date: "2026-11-20", values: {"10Y": 4.92, "2Y": 4.63, "30Y": null}},
  year_ago: null}, stale: []};
console.log(JSON.stringify({
  pct: E.format("percent", 4.14, 2), missing: E.format("percent", null, 2),
  points: E.format("percentage points", -0.17, 2), jobs: E.format("jobs", -6000, 0),
  oil: E.format("dollars a barrel", 86.64, 2),
  claims: E.format("claims", 181000, 0),
  starts: E.format("thousands of units", 1400, 0),
  trade: E.format("billions of dollars", -60.2, 1),
  changePct: E.formatChange({unit: "percent", change: 0.1, decimals: 2}),
  changeJobs: E.formatChange({unit: "jobs", change: -150000, decimals: 0}),
  changePts: E.formatChange({unit: "percentage points", change: -0.05, decimals: 2}),
  changeClaims: E.formatChange({unit: "claims", change: -9000, decimals: 0}),
  changeTrade: E.formatChange({unit: "billions of dollars", change: 5.2, decimals: 1}),
  changeIndex: E.formatChange({unit: "index", change: 1.5, decimals: 1}),
  tiles: E.TILES.map(t => t[0]),
  dateM: E.dateLabel("2026-11-01", "monthly"), dateQ: E.dateLabel("2026-07-01", "quarterly"),
  dateD: E.dateLabel("2026-12-22", "daily"),
  summary: E.summary(data), emptySummary: E.summary({as_of: "2026-12-23"}),
  rows: E.curveRows(data),
  cal: calRows.map(r => [r.name, r.date, r.time, r.est, r.days, r.week]),
  calEmpty: E.calendarRows(null, "2027-01-04"),
  calPast: E.calendarRows([{name: "Jobless claims", date: "2026-12-17", time: "8:30", est: false}], "2027-01-04"),
  clock: [E.clock("8:30"), E.clock("14:00"), E.clock(null), E.clock("25:00")],
  week: E.weekOf("2027-01-07")
}));
"""
    out = json.loads(subprocess.run(["node", "-e", js], cwd=ROOT, capture_output=True, text=True, check=True).stdout)
    assert out["pct"] == "4.14%" and out["missing"] == "–"
    assert out["points"] == "−0.17 points" and out["jobs"] == "−6,000 jobs" and out["oil"] == "$86.64"
    assert out["claims"] == "181,000 claims" and out["starts"] == "1,400 thousand" and out["trade"] == "-$60.2B"
    assert out["changePct"] == "+0.10 points" and out["changeJobs"] == "−150,000 jobs"
    assert out["changePts"] == "−0.05 points" and out["changeClaims"] == "−9,000 claims"
    assert out["changeTrade"] == "+$5.2B" and out["changeIndex"] == "+1.5"
    assert out["tiles"] == ["fed_funds", "treasury_10y", "real_yield_10y", "breakeven_10y",
                            "spread_10y_2y", "cpi_yoy", "unemployment", "gdp_growth"]
    assert out["dateM"] == "Nov 2026" and out["dateQ"] == "Q3 2026" and out["dateD"] == "22 Dec 2026"
    assert out["summary"] == "10-year Treasury 5.02%, 2-year 4.85%, spread +0.17 points"
    assert out["emptySummary"] == "Latest readings to 23 Dec 2026"
    assert out["rows"] == [["10 years", "5.02%", "4.92%", "–"],
                           ["2 years", "4.85%", "4.63%", "–"],
                           ["30 years", "5.41%", "–", "–"]]
    assert out["cal"] == [["Jobless claims", "2027-01-07", "8:30", False, 3, "2027-01-04"],
                          ["Nonfarm payrolls", "2027-01-08", "8:30", True, 4, "2027-01-04"],
                          ["No time", "2027-01-12", None, True, 8, "2027-01-11"],
                          ["FOMC decision", "2027-01-27", "14:00", False, 23, "2027-01-25"]]
    assert out["calEmpty"] == [] and out["calPast"] == []       # nothing on file, and past dates dropped
    assert out["clock"] == ["8:30 am", "2:00 pm", "–", "–"]
    assert out["week"] == "2027-01-04"
