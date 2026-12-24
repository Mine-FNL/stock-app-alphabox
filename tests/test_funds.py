"""The Funds & ETFs screen's data: fund facts from yfinance, returns and risk from the risk page's bundles, the raw snapshot."""
import base64
import gzip
import importlib.util
import json
import pathlib
import shutil
import subprocess
import sys
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
from stockapp import fundsmeta  # noqa: E402
import build_risk_data as BR  # noqa: E402


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BF = load("build_funds", "scripts/build_funds.py")
PR = load("pick_raw", "scripts/pick_raw.py")


# --- fund facts snapshot ---

def test_compact_reads_yfinance_fields_in_fractions():
    t = "SPY"
    info = {"longName": "SPDR S&P 500 ETF Trust", "shortName": "SPDR S&P 500", "category": "Large Blend",
            "fundFamily": "SPDR", "legalType": "Exchange Traded Fund", "quoteType": "ETF", "currency": "USD",
            "exchange": "PCX", "totalAssets": 500_000_000_000, "netExpenseRatio": 0.0945, "yield": 0.0123,
            "dividendYield": 1.23, "navPrice": 610.5, "fundInceptionDate": 915148800, "beta3Year": 1.02}
    ops = pd.DataFrame({t: [0.000945, 0.03, 123456.0], "Category Average": [0.002, 0.5, 999.0]},
                       index=["Annual Report Expense Ratio", "Annual Holdings Turnover", "Total Net Assets"])
    top = pd.DataFrame({"Name": ["Apple Inc", "NVIDIA Corp"], "Holding Percent": [0.0815, 0.0582]},
                       index=pd.Index(["AAPL", "NVDA"], name="Symbol"))
    bonds = pd.DataFrame({t: [3.93, 9.187, None], "Category Average": [4.0, 8.0, None]},
                         index=["Duration", "Maturity", "Credit Quality"])
    equity = pd.DataFrame({t: [0.045, None, 0.22], "Category Average": [None, None, None]},
                          index=["Price/Earnings", "Price/Book", "Price/Sales"])
    fund = SimpleNamespace(fund_overview={"categoryName": "Large Blend", "family": "SPDR", "legalType": "Exchange Traded Fund"},
                           fund_operations=ops, asset_classes={"cashPosition": 0.0013, "stockPosition": 0.9987,
                                                               "bondPosition": 0.0, "preferredPosition": 0.0,
                                                               "convertiblePosition": 0.0, "otherPosition": 0.0},
                           top_holdings=top, sector_weightings={"technology": 0.36, "healthcare": 0.1},
                           bond_ratings={"us_government": 0.0, "aa": 0.7, "aaa": 0.3},
                           bond_holdings=bonds, equity_holdings=equity)
    r = fundsmeta.compact(t, info, fund)
    assert r["name"] == "SPDR S&P 500 ETF Trust" and r["category"] == "Large Blend" and r["family"] == "SPDR"
    assert r["assets"] == 500_000_000_000
    assert r["expense_ratio"] == pytest.approx(0.000945)          # from the fund table, a fraction
    assert r["turnover"] == pytest.approx(0.03)
    assert r["yield"] == pytest.approx(0.0123)                    # fraction, not 1.23
    assert r["inception"] == "1999-01-01"
    assert r["beta_3y"] == 1.02 and r["nav"] == 610.5
    assert r["asset_classes"] == {"cash": 0.0013, "stocks": 0.9987, "bonds": 0.0, "preferred": 0.0,
                                  "convertible": 0.0, "other": 0.0}
    assert r["top_holdings"] == [["AAPL", "Apple Inc", 0.0815], ["NVDA", "NVIDIA Corp", 0.0582]]
    assert r["sector_weights"] == {"technology": 0.36, "healthcare": 0.1}
    assert r["bond_ratings"] == {"us_government": 0.0, "aa": 0.7, "aaa": 0.3}
    assert r["bond_holdings"] == {"duration": 3.93, "maturity": 9.187}
    assert r["equity_holdings"] == {"price_to_earnings": 0.045, "price_to_sales": 0.22}
    assert r["has_info"] and r["has_fund_data"]


def test_compact_handles_missing_parts_and_info_fallbacks():
    r = fundsmeta.compact("X", {"longName": "X Fund", "netExpenseRatio": 0.25, "dividendYield": 1.5}, None)
    assert r["expense_ratio"] == pytest.approx(0.0025)            # info's netExpenseRatio is in percent
    assert r["yield"] == pytest.approx(0.015)                      # dividendYield is in percent
    assert r["family"] is None and r["top_holdings"] == [] and r["asset_classes"] == {}
    assert r["has_info"] and not r["has_fund_data"]
    empty = fundsmeta.compact("Y", None, None)
    assert empty["name"] is None and empty["assets"] is None and empty["expense_ratio"] is None
    assert empty["inception"] is None and empty["has_info"] is False and empty["has_fund_data"] is False


def test_fetch_saves_compressed_snapshot_with_manifest_and_partial_failures(tmp_path, monkeypatch):
    monkeypatch.setattr(fundsmeta.stockapp, "RAW", tmp_path)

    def fake_one(ticker, retries=2):
        if ticker == "BAD":
            raise RuntimeError("Yahoo refused")
        return fundsmeta.compact(ticker, {"longName": f"{ticker} Fund", "category": "Large Blend"}, None), []
    monkeypatch.setattr(fundsmeta, "fetch_one", fake_one)
    folder = fundsmeta.fetch(["SPY", "BAD", "QQQ"], workers=2, retries=0, captured="20261224T0102Z")
    assert folder == tmp_path / "yahoo-funds/20261224T0102Z"
    payload = json.loads(gzip.decompress((folder / "funds.json.gz").read_bytes()))
    assert payload["count"] == 2 and payload["missing"] == ["BAD"]
    assert list(payload["funds"]) == ["QQQ", "SPY"]
    assert payload["funds"]["SPY"]["name"] == "SPY Fund"
    manifest = json.loads((folder / "manifest.json").read_text())
    assert set(manifest["files"]) == {"funds.json.gz"}
    assert len(manifest["files"]["funds.json.gz"]["sha256"]) == 64


def test_fetch_raises_when_nothing_came_back(tmp_path, monkeypatch):
    monkeypatch.setattr(fundsmeta.stockapp, "RAW", tmp_path)
    monkeypatch.setattr(fundsmeta, "fetch_one", lambda t, retries=2: (_ for _ in ()).throw(RuntimeError("down")))
    with pytest.raises(fundsmeta.stockapp.Empty):
        fundsmeta.fetch(["SPY"], workers=1, retries=0, captured="20261224T0102Z")


def test_pick_raw_takes_the_newest_fund_facts_folder():
    s3 = {d: {} for d in PR.DATASETS}
    s3["yahoo-funds"] = {"20261201T0000Z": {"funds.json.gz": 10, "manifest.json": 1},
                         "20261215T0000Z": {"funds.json.gz": 12, "manifest.json": 1}}
    want = PR.pick(s3)
    assert want["yahoo-funds/20261215T0000Z"] == {"*"}
    assert "yahoo-funds/20261201T0000Z" not in want


# --- returns and risk maths ---

def test_period_returns_and_annualizing():
    days = pd.bdate_range("2020-01-01", "2026-12-31")
    r = np.full(len(days), 0.001)
    starts = BF.period_starts(days)
    out = BF.period_returns(r, starts)
    for k in ("1M", "3M", "6M", "YTD", "1Y", "3Y", "5Y"):
        n = len(r) - 1 - starts[k]
        total = 1.001 ** n - 1
        want = total
        if k in ("3Y", "5Y"):
            want = (1 + total) ** (252 / n) - 1
        assert out[k] == pytest.approx(want, rel=1e-12), k
    # a fund that started after the period began can't give that period's return
    late = np.full(len(days), np.nan)
    live = len(days) - 400
    late[live:] = 0.001
    got = BF.period_returns(late, starts)
    assert got["1Y"] is not None and got["3M"] is not None
    assert got["3Y"] is None and got["5Y"] is None


def test_period_returns_null_when_a_day_is_missing():
    days = pd.bdate_range("2025-01-01", "2025-12-31")
    r = np.full(len(days), 0.001)
    r[-5] = np.nan
    out = BF.period_returns(r, BF.period_starts(days))
    assert out["1M"] is None and out["1Y"] is None


def test_window_stats_volatility_and_sharpe():
    rng = np.random.default_rng(7)
    r = rng.normal(0.0004, 0.01, 900)
    rf = np.full(900, 0.0001)
    vol, sharpe = BF.window_stats(r, rf)
    win = r[-BF.WINDOW:]
    x = win - rf[-BF.WINDOW:]
    assert vol == pytest.approx(np.std(win, ddof=1) * np.sqrt(252), rel=1e-12)
    assert sharpe == pytest.approx(np.mean(x) / np.std(x, ddof=1) * np.sqrt(252), rel=1e-12)
    # an old shock outside the three-year window doesn't change today's volatility
    r2 = r.copy()
    r2[:50] = 0.2
    assert BF.window_stats(r2, rf)[0] == pytest.approx(vol, rel=1e-12)
    assert BF.window_stats(np.full(50, 0.001), rf[:50]) == (None, None)


def test_max_drawdown_and_dates():
    dates = ["20240102", "20240103", "20240104", "20240105"]
    r = np.array([0.1, -0.5, 0.05, 0.0])
    dd = BF.max_drawdown(r, dates)
    assert dd == {"worst": pytest.approx(-0.5), "from": "2024-01-02", "to": "2024-01-03"}
    up = BF.max_drawdown(np.array([0.01, 0.02, 0.0]), dates[:3])
    assert up["worst"] == 0.0 and up["from"] is None
    assert BF.max_drawdown(np.full(3, np.nan), dates[:3])["worst"] is None


def test_decode_asset_reads_shards_and_missing_days():
    r = np.array([0.01, np.nan, -0.02, 0.03])
    ix = {"dates": ["20240102", "20240103", "20240104", "20240105"], "shards": BR.SHARDS}
    out = BF.decode_asset(ix, {"SPY": pack(r)}, "SPY")
    assert np.isnan(out[1]) and out[0] == pytest.approx(0.01, abs=1e-6) and out[2] == pytest.approx(-0.02, abs=1e-6)
    old = BF.decode_asset({"dates": ix["dates"]}, pack(r), "SPY")      # one file per asset layout
    assert np.allclose(old, out, equal_nan=True)
    with pytest.raises(KeyError):
        BF.decode_asset(ix, {}, "QQQ")


def test_monthly_index_starts_at_100_and_skips_before_inception():
    dates = ["20240102", "20240103", "20240104", "20240105", "20240201", "20240202"]
    ends, months = BF.month_ends(dates)
    assert ends == [3, 5] and months == ["2024-01-05", "2024-02-02"]
    r = np.array([0.1, 0.0, 0.0, 0.0, 0.0, 0.1])       # first live return day 0; base 100 the close before
    assert BF.monthly_index(r, ends) == [pytest.approx(110.0), pytest.approx(121.0)]
    r2 = np.array([np.nan, np.nan, np.nan, 0.0, 0.0, 0.1])   # starts on the 4th: base 100 on the 3rd
    assert BF.monthly_index(r2, ends) == [pytest.approx(100.0), pytest.approx(110.0)]
    r3 = np.array([np.nan, np.nan, np.nan, np.nan, np.nan, 0.1])  # starts after the first month end
    assert BF.monthly_index(r3, ends)[0] is None and BF.monthly_index(r3, ends)[1] == pytest.approx(110.0)


# --- builder end to end ---

def pack(r):
    live = np.flatnonzero(np.isfinite(r))
    a, z = int(live[0]), int(live[-1]) + 1
    x = r[a:z]
    k = max(float(np.nanmax(np.abs(x))), 1e-6) / 32000
    q = np.where(np.isfinite(x), np.round(np.nan_to_num(x) / k), -32768).astype("<i2")
    return {"s": a, "k": k, "n": len(live), "r": base64.b64encode(q.tobytes()).decode()}


def synthetic_risk(tmp_path):
    days = pd.bdate_range("2023-01-02", "2026-12-21")
    dates = [f"{d:%Y%m%d}" for d in days]
    spy = np.full(len(days), 0.0004)
    new = np.full(len(days), np.nan)
    new[300:] = 0.0005
    assets = [["SPY", "S&P 500 fund", "Stock funds", "Fund", "fund", None, 100.0, 1e9, 1000],
              ["NEW", "NEW fund", "Bonds", "Fund", "fund", None, 50.0, 1e8, 800],
              ["AAPL", "Apple", "Technology", "Hardware", "stock", 1e12, 200.0, 1e9, 1000],
              ["BTC-USD", "Bitcoin", "Crypto", "Coin", "crypto", None, 50000.0, 1e9, 1000]]
    ix = {"prices": f"{days[-1]:%Y-%m-%d}", "factors_to": f"{days[-1]:%Y-%m-%d}", "dates": dates, "stop": len(dates),
          "rf": base64.b64encode(np.round(np.full(len(dates), 0.0001) / 1e-6).astype("<i4").tobytes()).decode(),
          "factors": {}, "market": {}, "alias": {}, "assets": assets, "dropped": 0, "shards": BR.SHARDS}
    folder = tmp_path / "risk"
    (folder / "p").mkdir(parents=True)
    by_shard = {}
    for t, r in (("SPY", spy), ("NEW", new), ("AAPL", spy), ("BTC-USD", spy)):
        by_shard.setdefault(BR.shard(t, BR.SHARDS), {})[t] = pack(r)
    for n, b in by_shard.items():
        (folder / "p" / f"{n}.json").write_text(json.dumps(b))
    (folder / "index.json").write_text(json.dumps(ix))
    return folder, days, spy, new


def facts_folder(tmp_path):
    raw = tmp_path / "yahoo-funds"
    folder = raw / "20261224T0000Z"
    folder.mkdir(parents=True)
    payload = {"fetched_at": "20261224T0000Z", "funds": {"SPY": {
        "ticker": "SPY", "name": "SPDR S&P 500 ETF Trust", "category": "Large Blend", "family": "SPDR",
        "legal_type": "Exchange Traded Fund", "assets": 500e9, "expense_ratio": 0.000945, "turnover": 0.03,
        "yield": 0.0123, "inception": "1993-01-22", "asset_classes": {"stocks": 0.99, "cash": 0.01},
        "sector_weights": {"technology": 0.5, "healthcare": 0.2},
        "top_holdings": [["AAPL", "Apple Inc", 0.08], ["NVDA", "NVIDIA Corp", 0.06]],
        "bond_ratings": {"us_government": 0.99, "aaa": 0.01},
        "bond_holdings": {"duration": 3.9, "maturity": 9.2}}}}
    (folder / "funds.json.gz").write_bytes(gzip.compress(json.dumps(payload).encode(), mtime=0))
    return raw


def test_builder_joins_risk_returns_with_fund_facts(tmp_path, capsys):
    risk, days, spy, new = synthetic_risk(tmp_path)
    raw = facts_folder(tmp_path)
    out, used = BF.build(risk_folder=risk, raw_folder=raw)
    assert used is not None and out["spy"] == "SPY" and out["as_of"] == f"{days[-1]:%Y-%m-%d}"
    assert [f["t"] for f in out["funds"]] == ["NEW", "SPY"]       # only funds, ticker order; stock and coin left out
    s = next(f for f in out["funds"] if f["t"] == "SPY")
    n = next(f for f in out["funds"] if f["t"] == "NEW")
    assert s["name"] == "SPDR S&P 500 ETF Trust" and s["category"] == "Large Blend" and s["family"] == "SPDR"
    assert s["expense"] == pytest.approx(0.000945) and s["assets"] == 500e9 and s["yield"] == pytest.approx(0.0123)
    assert s["holdings"] == [["AAPL", "Apple Inc", 0.08], ["NVDA", "NVIDIA Corp", 0.06]]
    assert s["allocation"] == {"Stocks": pytest.approx(0.99), "Cash": pytest.approx(0.01)}
    assert s["sectors"] == {"Technology": 0.5, "Healthcare": 0.2}
    assert s["bond_ratings"] == {"US government": 0.99, "AAA": 0.01}
    assert s["bond_duration"] == 3.9 and s["bond_maturity"] == 9.2
    assert set(s["returns"]) == {"1M", "3M", "6M", "YTD", "1Y", "3Y", "5Y"}
    n1 = len(days) - 1 - BF.period_starts(days)["1Y"]
    assert s["returns"]["1Y"] == pytest.approx(1.0004 ** n1 - 1, rel=1e-4)
    assert s["vol"] == pytest.approx(0.0, abs=1e-9)
    assert s["max_drawdown"] == 0.0
    assert len(s["monthly"]) == len(out["months"]) and s["monthly"][0] is not None
    # the fund with no facts still gets its returns and risk, and all facts are null/empty
    assert n["name"] == "NEW fund" and n["group"] == "Bonds" and n["category"] is None and n["expense"] is None
    assert n["holdings"] == [] and n["allocation"] == {} and n["sectors"] == {}
    assert n["returns"]["1Y"] == pytest.approx(1.0005 ** n1 - 1, rel=1e-4)
    assert n["monthly"][0] is None and n["monthly"][-1] is not None
    assert n["vol"] == pytest.approx(0.0, abs=1e-9)
    json.dumps(BF.clean(out), allow_nan=False)


def test_builder_without_fund_facts_still_builds(tmp_path, capsys):
    risk, days, spy, new = synthetic_risk(tmp_path)
    out, used = BF.build(risk_folder=risk, raw_folder=tmp_path / "missing")
    assert used is None and len(out["funds"]) == 2
    assert all(f["category"] is None and f["expense"] is None for f in out["funds"])
    assert all(f["returns"]["1Y"] is not None for f in out["funds"])
    assert "no raw/yahoo-funds" in capsys.readouterr().err


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_js_formatting_filtering_and_sorting():
    js = r"""
const vm = require("vm"), fs = require("fs");
const ctx = {document: {querySelector: () => null}, console};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync("web/ui.js", "utf8"), ctx);
vm.runInContext(fs.readFileSync("web/funds.js", "utf8"), ctx);
const F = vm.runInContext("FUNDS", ctx);
const funds = [
  {t: "SPY", name: "SPDR S&P 500 ETF Trust", category: "Large Blend", group: "Stock funds", family: "SPDR",
   expense: 0.000945, assets: 5e11, returns: {"1Y": 0.1}, vol: 0.15, max_drawdown: -0.2},
  {t: "AGG", name: "iShares Core U.S. Aggregate Bond ETF", category: "Intermediate Core Bond", group: "Bonds",
   family: "iShares", expense: 0.0003, assets: 1e11, returns: {"1Y": 0.02}, vol: 0.05, max_drawdown: -0.1},
  {t: "NEW", name: "New fund", category: null, group: "Bonds", family: null, expense: null, assets: null,
   returns: {}, vol: null, max_drawdown: null}
];
console.log(JSON.stringify({
  expense: F.format("expense", 0.000945), assets: F.format("assets", 138948132864),
  missing: [F.format("yield", null), F.format("expense", null), F.format("price", null)],
  ret: F.format("ret", 0.1234), vol: F.format("vol", 0.2), dd: F.format("dd", -0.55),
  byText: F.filterFunds(funds, {q: "bond", group: "", category: ""}).map(f => f.t),
  byGroup: F.filterFunds(funds, {q: "", group: "Stock funds", category: ""}).map(f => f.t),
  byCategory: F.filterFunds(funds, {q: "", group: "", category: "Large Blend"}).map(f => f.t),
  expenseUp: F.sortFunds(funds, "expense", "up").map(f => f.t),
  expenseDown: F.sortFunds(funds, "expense", "down").map(f => f.t),
  retDown: F.sortFunds(funds, "1Y", "down").map(f => f.t),
  tickUp: F.sortFunds(funds, "t", "up").map(f => f.t)
}));
"""
    out = json.loads(subprocess.run(["node", "-e", js], cwd=ROOT, capture_output=True, text=True, check=True).stdout)
    assert out["expense"] == "0.09%" and out["assets"] == "$139B"
    assert out["missing"] == ["–", "–", "–"]
    assert out["ret"] == "+12.3%" and out["vol"] == "20.0%" and out["dd"] == "−55.0%"
    assert out["byText"] == ["AGG", "NEW"]
    assert out["byGroup"] == ["SPY"] and out["byCategory"] == ["SPY"]
    assert out["expenseUp"] == ["AGG", "SPY", "NEW"]           # missing values last in both directions
    assert out["expenseDown"] == ["SPY", "AGG", "NEW"]
    assert out["retDown"] == ["SPY", "AGG", "NEW"]
    assert out["tickUp"] == ["AGG", "NEW", "SPY"]


def test_main_writes_funds_json(tmp_path, monkeypatch):
    risk, days, spy, new = synthetic_risk(tmp_path)
    raw = facts_folder(tmp_path)
    monkeypatch.setattr(BF.stockapp, "DERIVED", tmp_path / "derived")
    monkeypatch.setattr(BF.stockapp, "RAW", tmp_path / "raw")
    real_build = BF.build
    monkeypatch.setattr(BF, "build", lambda: real_build(risk_folder=risk, raw_folder=raw))
    BF.main()
    out = tmp_path / "derived/stock-lookup/site/funds.json"
    data = json.loads(out.read_text())
    assert len(data["funds"]) == 2 and data["months"][-1] == f"{days[-1]:%Y-%m-%d}"
