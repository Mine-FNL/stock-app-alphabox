"""The Bonds page: bond maturities from bonds.parquet (scripts/build_bond_expiries.py) and the page's pure functions."""
import datetime as dt
import importlib.util
import json
import pathlib
import subprocess
import sys

import pandas as pd
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BE = load("build_bond_expiries", "scripts/build_bond_expiries.py")


def write_inputs(tmp_path, bonds, prices="2026-12-24", tickers=None, index_list=None):
    tickers = tickers if tickers is not None else pd.DataFrame([
        {"table": "stocks", "isdelisted": "N", "ticker": "AAPL", "name": "APPLE INC",
         "secfilings": "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0000320193&type=10-K"},
        {"table": "stocks", "isdelisted": "N", "ticker": "MSFT", "name": "MICROSOFT CORP",
         "secfilings": "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0000789019&type=10-K"},
        {"table": "stocks", "isdelisted": "N", "ticker": "GOOGL", "name": "ALPHABET INC",
         "secfilings": "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0001652044&type=10-K"},
        {"table": "stocks", "isdelisted": "N", "ticker": "GOOG", "name": "ALPHABET INC",
         "secfilings": "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0001652044&type=10-K"},
        {"table": "stocks", "isdelisted": "Y", "ticker": "OLD", "name": "OLD CO",
         "secfilings": "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0000000001&type=10-K"},
        {"table": "etf", "isdelisted": "N", "ticker": "SPY", "name": "SPDR",
         "secfilings": "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0000884394&type=10-K"},
    ])
    index_list = index_list if index_list is not None else [
        ["AAPL", "APPLE INC", "Hardware", 3e12], ["GOOG", "ALPHABET INC", "Software", 2e12],
        ["GOOGL", "ALPHABET INC", "Software", 2e12], ["MSFT", "MICROSOFT CORP", "Software", 3e12],
    ]
    site = tmp_path / "site"
    site.mkdir(parents=True, exist_ok=True)
    (site / "index.json").write_text(json.dumps({"prices": prices, "list": index_list}))
    pd.DataFrame(tickers).to_parquet(tmp_path / "tickers.parquet")
    pd.DataFrame(bonds).to_parquet(tmp_path / "bonds.parquet")
    return tmp_path / "bonds.parquet", tmp_path / "tickers.parquet", site / "index.json"


def bond(cik, issuer, due, year, **kw):
    row = {"cik": cik, "issuer": issuer, "cur": "USD", "due": pd.Timestamp(due) if due else pd.NaT, "year": year,
           "coupon": 5.0, "type": "Fixed", "conv": False, "sold": 1e9, "fx": 1.0, "held_usd": 2e8,
           "px": 99.0, "default": False, "month": pd.Timestamp("2026-09-30"), "filed": pd.Timestamp("2026-10-01")}
    row.update(kw)
    return row


def sample_bonds():
    return [
        bond(320193, "APPLE INC", "2027-05-15", 2027, coupon=4.25, sold=5e9, held_usd=1e9, px=98.5),
        bond(320193, "APPLE INC", "2026-01-15", 2026, coupon=3.0),                         # already due: dropped
        bond(789019, "MICROSOFT CORP", None, 2028, coupon=5.0, sold=2e9, held_usd=None, px=None),  # year only
        bond(1652044, "ALPHABET INC", "2028-08-15", 2028, coupon=0.5, conv=True, cur="EUR", sold=3e9, fx=1.1, held_usd=5e8, px=120.0),
        bond(1652044, "Alphabet Finance", "2029-02-01", 2029, type="Floating", coupon=None, sold=4e8, cur="JPY", fx=None, held_usd=None),
        bond(999999, "UNKNOWN CORP", "2027-01-01", 2027),                                  # not a listed company
    ]


def test_build_maps_companies_filters_matured_and_sums_years(tmp_path):
    paths = write_inputs(tmp_path, sample_bonds())
    out = BE.build(*paths)
    assert out["as_of"] == "2026-12-24" and out["v"] == 1
    rows = out["bonds"]
    assert len(rows) == 4 and all(r[0] != "OLD" and r[0] != "SPY" for r in rows)
    # soonest due first; the year-only bond sits at the end of its year
    assert [(r[0], r[2], r[3]) for r in rows] == [
        ("AAPL", "2027-05-15", 2027), ("GOOG", "2028-08-15", 2028), ("MSFT", None, 2028), ("GOOG", "2029-02-01", 2029)]
    aapl = rows[0]
    assert aapl == ["AAPL", "APPLE INC", "2027-05-15", 2027, 4.25, False, False, "USD", 5e9, 5e9, 1e9, 98.5, None, False]
    msft = rows[2]
    assert msft[2] is None and msft[4] == 5.0 and msft[9] == 2e9 and msft[10] is None and msft[11] is None
    conv = rows[1]
    assert conv[0] == "GOOG" and conv[6] is True and conv[7] == "EUR" and conv[9] == pytest.approx(3.3e9) and conv[12] is None
    floating = rows[3]
    assert floating[5] is True and floating[4] is None and floating[9] is None and floating[12] == "Alphabet Finance"
    assert out["summary"] == {"bonds": 4, "companies": 3, "with_amount": 3, "usd_sold": pytest.approx(5e9 + 3.3e9 + 2e9), "convertible": 1}
    years = {y["y"]: y for y in out["years"]}
    assert years[2027] == {"y": 2027, "n": 1, "companies": 1, "convertible": 0, "known": 1, "usd": 5e9, "conv_usd": None, "held_usd": 1e9}
    assert years[2028] == {"y": 2028, "n": 2, "companies": 2, "convertible": 1, "known": 2, "usd": pytest.approx(5.3e9),
                           "conv_usd": pytest.approx(3.3e9), "held_usd": pytest.approx(5e8)}
    assert years[2029]["usd"] is None and years[2029]["known"] == 0 and years[2029]["held_usd"] is None
    json.dumps(out, allow_nan=False)


def test_build_uses_explicit_today_and_returns_none_without_bonds(tmp_path):
    paths = write_inputs(tmp_path, sample_bonds(), prices="bad")
    out = BE.build(*paths, today=dt.date(2027, 6, 1))
    assert out["as_of"] == "2027-06-01"
    assert [r[2] for r in out["bonds"]] == ["2028-08-15", None, "2029-02-01"]
    assert BE.build(tmp_path / "missing.parquet", paths[1], paths[2]) is None
    empty = pd.DataFrame({"cik": []})
    write_inputs(tmp_path, empty.to_dict("records"))
    assert BE.build(tmp_path / "bonds.parquet", tmp_path / "tickers.parquet", tmp_path / "site/index.json") is None


def test_build_issuer_summary_and_currencies(tmp_path):
    paths = write_inputs(tmp_path, sample_bonds())
    out = BE.build(*paths)
    assert out["currencies"] == ["EUR", "JPY", "USD"]
    assert out["issuers"] == [
        {"ticker": "AAPL", "name": "APPLE INC", "bonds": 1, "amount_sold_usd": 5e9,
         "held_by_us_funds_usd": 1e9, "next_due": "2027-05-15", "next_maturity_year": 2027},
        {"ticker": "GOOG", "name": "ALPHABET INC", "bonds": 2, "amount_sold_usd": pytest.approx(3.3e9),
         "held_by_us_funds_usd": 5e8, "next_due": "2028-08-15", "next_maturity_year": 2028},
        {"ticker": "MSFT", "name": "MICROSOFT CORP", "bonds": 1, "amount_sold_usd": 2e9,
         "held_by_us_funds_usd": None, "next_due": None, "next_maturity_year": 2028},
    ]


def test_main_writes_file_and_leaves_it_out_without_bonds(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(BE, "DATA", tmp_path)
    dest = tmp_path / "site/bond-expiries.json"
    dest.parent.mkdir(parents=True)
    dest.write_text("{}")
    monkeypatch.setattr(BE, "OUT", dest)
    monkeypatch.setattr(BE, "build", lambda *a, **k: None)
    BE.main()
    assert "no bonds data stored: bond expiries left out" in capsys.readouterr().err
    assert not dest.exists()
    write_inputs(tmp_path, sample_bonds())
    monkeypatch.setattr(BE, "build", lambda *a, **k: {"v": 1, "as_of": "2026-12-24", "summary": {"bonds": 4, "companies": 3},
                                                      "years": [], "bonds": []})
    BE.main()
    assert "bond expiries to 2026-12-24: 4 bonds of 3 companies" in capsys.readouterr().out
    assert dest.read_text().startswith('{"v":1,"as_of":"2026-12-24"')


@pytest.mark.skipif(not __import__("shutil").which("node"), reason="needs node")
def test_js_bonds_filters_ladder_tiles_and_formats():
    js = r"""
const vm = require("vm"), fs = require("fs");
const ctx = {document: {querySelector: () => null}, console, URLSearchParams};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync("web/ui.js", "utf8"), ctx);
vm.runInContext(fs.readFileSync("web/bonds.js", "utf8"), ctx);
const B = vm.runInContext("BONDS", ctx);
const raw = {v: 1, as_of: "2026-12-24", summary: {bonds: 4, companies: 3}, years: [{y: 2027, n: 1}, {y: 2028, n: 2}, {y: 2029, n: 1}], bonds: [
  ["AAPL", "APPLE INC", "2027-05-15", 2027, 4.25, false, false, "USD", 5e9, 5e9, 1e9, 98.5, null, false],
  ["MSFT", "MICROSOFT CORP", null, 2028, 5, false, false, "USD", 2e9, 2e9, null, null, null, false],
  ["GOOG", "ALPHABET INC", "2028-08-15", 2028, 0.5, false, true, "EUR", 3e9, 3.3e9, 5e8, 120, null, false],
  ["GOOG", "ALPHABET INC", "2029-02-01", 2029, null, true, false, "JPY", 4e8, null, null, null, "Alphabet Finance", true]
]};
const D = B.prepare(raw);
const ids = rows => rows.map(b => b.t + ":" + b.y);
console.log(JSON.stringify({
  read: B.readHash("#?year=2027&type=conv&q=apple&sort=amount"), empty: B.readHash(""),
  hash: B.hashFor({year: "2027", type: "conv", q: "apple", sort: "amount"}), hashDefault: B.hashFor({year: "all", type: "all", q: "", sort: "soonest"}),
  all: ids(B.filter(D, {year: "all", type: "all", q: "", sort: "soonest"})),
  next12: ids(B.filter(D, {year: "next12", type: "all", q: "", sort: "soonest"})),
  y2028: ids(B.filter(D, {year: "2028", type: "all", q: "", sort: "soonest"})),
  conv: ids(B.filter(D, {year: "all", type: "conv", q: "", sort: "soonest"})),
  fixed: ids(B.filter(D, {year: "all", type: "fixed", q: "", sort: "soonest"})),
  search: ids(B.filter(D, {year: "all", type: "all", q: "alphabet", sort: "soonest"})),
  amountSort: ids(B.filter(D, {year: "all", type: "all", q: "", sort: "amount"})),
  heldSort: ids(B.filter(D, {year: "all", type: "all", q: "", sort: "held"})),
  coupon: [B.couponText(D.bonds[0]), B.couponText(D.bonds[3]), B.couponText(D.bonds[2])],
  amount: [B.amountText(D.bonds[0]), B.amountText(D.bonds[3]), B.amountText(D.bonds[2])],
  due: [B.dueText(D.bonds[0]), B.dueText(D.bonds[1])],
  tiles: B.tiles(D), ladder: B.ladder(D)
}));
"""
    r = subprocess.run(["node", "-e", js], cwd=ROOT, capture_output=True, text=True, check=True)
    got = json.loads(r.stdout)
    assert got["read"] == {"year": "2027", "type": "conv", "q": "apple", "sort": "amount"}
    assert got["empty"] == {"year": "all", "type": "all", "q": "", "sort": "soonest"}
    assert got["hash"] == "#?year=2027&type=conv&q=apple&sort=amount" and got["hashDefault"] == "#"
    assert got["all"] == ["AAPL:2027", "GOOG:2028", "MSFT:2028", "GOOG:2029"]
    assert got["next12"] == ["AAPL:2027"] and got["y2028"] == ["GOOG:2028", "MSFT:2028"]
    assert got["conv"] == ["GOOG:2028"] and got["fixed"] == ["AAPL:2027", "MSFT:2028", "GOOG:2029"]
    assert got["search"] == ["GOOG:2028", "GOOG:2029"]
    assert got["amountSort"] == ["AAPL:2027", "GOOG:2028", "MSFT:2028", "GOOG:2029"]
    assert got["heldSort"] == ["AAPL:2027", "GOOG:2028", "MSFT:2028", "GOOG:2029"]
    assert got["coupon"] == ["4.25%", "Floating", "0.5%"]
    assert got["amount"] == ["$5.00B", "400M JPY", "3.00B EUR"] and got["due"] == ["15 May 2027", "2028 (year only)"]
    assert got["tiles"] == [["1", "bonds due in the next 12 months"], ["$5.00B", "amount sold, due in the next 12 months"],
                            ["1", "convertible bonds due within 3 years"], ["1", "companies with bonds due in the next 12 months"]]
    lad = got["ladder"]
    assert lad["x"] == ["2026", "2027", "2028", "2029", "2030", "2031", "2032", "2033", "2034", "2035", "Later"]
    assert lad["count"]["other"][1] == 1 and lad["count"]["conv"][2] == 1 and lad["count"]["other"][2] == 1 and lad["count"]["other"][3] == 1
    assert lad["amount"]["other"][1] == 5e9 and lad["amount"]["conv"][2] == 3.3e9 and lad["amount"]["other"][2] == 2e9


@pytest.mark.skipif(not __import__("shutil").which("node"), reason="needs node")
def test_js_bond_screener_issuer_summary_and_yield_calc():
    js = r"""
const vm = require("vm"), fs = require("fs");
const ctx = {document: {querySelector: () => null}, console, URLSearchParams};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync("web/ui.js", "utf8"), ctx);
vm.runInContext(fs.readFileSync("web/bonds.js", "utf8"), ctx);
const B = vm.runInContext("BONDS", ctx);
const raw = {v: 1, as_of: "2026-12-24", summary: {bonds: 4, companies: 3}, years: [{y: 2027, n: 1}, {y: 2028, n: 2}, {y: 2029, n: 1}],
  currencies: ["EUR", "JPY", "USD"], bonds: [
  ["AAPL", "APPLE INC", "2027-05-15", 2027, 4.25, false, false, "USD", 5e9, 5e9, 1e9, 98.5, null, false],
  ["MSFT", "MICROSOFT CORP", null, 2028, 5, false, false, "USD", 2e9, 2e9, null, null, null, false],
  ["GOOG", "ALPHABET INC", "2028-08-15", 2028, 0.5, false, true, "EUR", 3e9, 3.3e9, 5e8, 120, null, false],
  ["GOOG", "ALPHABET INC", "2029-02-01", 2029, null, true, false, "JPY", 4e8, null, null, null, "Alphabet Finance", true]
]};
const D = B.prepare(raw);
const ids = rows => rows.map(b => b.t + ":" + b.y);
const all = {year: "all", type: "all", q: "", sort: "soonest"};
const issueHash = "#?year=all&yfrom=2027&yto=2030&cmin=2&cmax=6&cur=usd&floating=1&default=1&view=companies";
const state = B.readHash(issueHash);
const aapl = D.bonds[0];
const par = {t: "TEST", name: "TEST", due: "2031-12-24", y: 2031, coupon: 5, floating: false, conv: false, cur: "USD", px: 100, bad: false};
const curve = {curve: {latest: {values: {"1Y": 4.0, "2Y": 5.0, "5Y": 4.2}}}};
const calc = (bond, opts) => B.yieldCalc(bond, opts);
const parOut = calc(par, {asOf: "2026-12-24", curve});
const aaplOut = calc(aapl, {asOf: "2026-12-24", curve});
const premium = calc({...par, px: 105}, {asOf: "2026-12-24", curve});
const noPrice = calc({...par, px: null}, {asOf: "2026-12-24", curve});
const override = calc({...par, px: null}, {asOf: "2026-12-24", curve, price: 100});
const noDue = calc({...par, due: null}, {asOf: "2026-12-24", curve});
const floating = calc(D.bonds[3], {asOf: "2026-12-24", curve});
const noCurve = calc(par, {asOf: "2026-12-24"});
const issuers = B.issuerSummary(D.bonds);
console.log(JSON.stringify({
  state, hash: B.hashFor(state),
  round: B.readHash(B.hashFor(state)),
  yfrom: ids(B.filter(D, {...all, yfrom: "2028"})),
  yto: ids(B.filter(D, {...all, yto: "2028"})),
  coupon: ids(B.filter(D, {...all, cmin: "4", cmax: "6"})),
  couponFloating: ids(B.filter(D, {...all, cmin: "4", cmax: "6", floating: true})),
  floatingRows: ids(B.filter(D, {...all, floating: true})),
  cur: ids(B.filter(D, {...all, cur: "EUR"})),
  defRows: ids(B.filter(D, {...all, def: true})),
  issuerSearch: ids(B.filter(D, {...all, q: "Alphabet Finance"})),
  issuers: issuers.map(x => ({t: x.ticker, n: x.bonds, usd: x.amountSoldUsd, held: x.heldByUsFundsUsd, due: x.nextDue, y: x.nextMaturityYear})),
  par: parOut, aapl: aaplOut, premium, noPrice, override, noDue, floating, noCurve,
  interpolate: B.treasuryYield(curve, 1.5),
  clamped: [B.treasuryYield(curve, 0.25), B.treasuryYield(curve, 30)],
  noCurveYield: B.treasuryYield(null, 2),
  flatCurve: B.treasuryYield({"10Y": 4.5}, 4),
}));
"""
    r = subprocess.run(["node", "-e", js], cwd=ROOT, capture_output=True, text=True, check=True)
    got = json.loads(r.stdout)
    assert got["state"] == {"year": "all", "type": "all", "q": "", "sort": "soonest", "yfrom": "2027", "yto": "2030",
                            "cmin": "2", "cmax": "6", "cur": "USD", "floating": True, "def": True, "view": "companies"}
    assert got["hash"] == "#?yfrom=2027&yto=2030&cmin=2&cmax=6&cur=USD&floating=1&default=1&view=companies"
    assert got["round"] == got["state"]
    assert got["yfrom"] == ["GOOG:2028", "MSFT:2028", "GOOG:2029"]
    assert got["yto"] == ["AAPL:2027", "GOOG:2028", "MSFT:2028"]
    assert got["coupon"] == ["AAPL:2027", "MSFT:2028"]
    assert got["couponFloating"] == ["GOOG:2029"]
    assert got["floatingRows"] == ["GOOG:2029"] and got["cur"] == ["GOOG:2028"] and got["defRows"] == ["GOOG:2029"]
    assert got["issuerSearch"] == ["GOOG:2029"]
    assert got["issuers"] == [
        {"t": "AAPL", "n": 1, "usd": 5e9, "held": 1e9, "due": "2027-05-15", "y": 2027},
        {"t": "GOOG", "n": 2, "usd": 3.3e9, "held": 5e8, "due": "2028-08-15", "y": 2028},
        {"t": "MSFT", "n": 1, "usd": 2e9, "held": None, "due": None, "y": 2028},
    ]
    par, aapl, premium = got["par"], got["aapl"], got["premium"]
    assert abs(par["ytm"] - 5.0) < 0.05 and abs(par["currentYield"] - 5.0) < 1e-9
    assert abs(par["treasury"] - 4.2) < 0.01 and abs(par["spread"] - (par["ytm"] - par["treasury"])) < 1e-9
    assert aapl["currentYield"] == pytest.approx(4.25 / 98.5 * 100)
    assert 4.25 < aapl["ytm"] < 12 and aapl["treasury"] == pytest.approx(4.0)
    assert aapl["spread"] == pytest.approx(aapl["ytm"] - aapl["treasury"])
    assert 3.5 < premium["ytm"] < 5 and premium["currentYield"] == pytest.approx(5 / 105 * 100)
    for k in ("ytm", "currentYield", "treasury", "spread"):
        assert got["noPrice"][k] is None and got["floating"][k] is None
    assert got["override"]["ytm"] == pytest.approx(5.0, abs=0.05)
    assert got["noDue"]["currentYield"] == pytest.approx(5.0) and got["noDue"]["ytm"] is None and got["noDue"]["spread"] is None
    assert got["noCurve"]["ytm"] == pytest.approx(5.0, abs=0.05) and got["noCurve"]["treasury"] is None and got["noCurve"]["spread"] is None
    assert got["interpolate"] == pytest.approx(4.5) and got["clamped"] == [4.0, 4.2]
    assert got["noCurveYield"] is None and got["flatCurve"] == 4.5
