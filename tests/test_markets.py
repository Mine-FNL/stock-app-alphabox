"""The Markets page's builder (scripts/build_markets.py) and its browser helpers (web/markets.js)."""
import datetime as dt
import importlib.util
import json
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BM = load("build_markets", "scripts/build_markets.py")
JS = ROOT / "web/markets.js"


DATES = ["2024-12-24", "2024-12-31", "2025-09-24", "2025-11-24", "2025-12-24"]


def bar(dates, closes):
    ds = [dt.date.fromisoformat(d) for d in dates]
    gaps = [0] + [(b - a).days for a, b in zip(ds, ds[1:])]
    return {"d0": dates[0], "d": gaps, "c": list(closes)}


def ohlc(closes, dates=DATES):
    b = bar(dates, closes)
    return {"d0": b["d0"], "d": b["d"], "o": list(closes), "h": list(closes), "l": list(closes), "c": list(closes),
            "u": list(closes), "v": [1000] * len(closes)}


def performance():
    return {
        "dates": ["2025-01-01", "2025-06-30", "2025-12-20", "2025-12-24"],
        "from": {"1M": 2, "3M": 1, "6M": 0, "YTD": 1, "1Y": 0},
        "spy": [100, 110, 120, 132],
        "factors": {
            "value": {
                "all": {"top": [100, 120, 130, 150], "bottom": [100, 100, 95, 90], "n": 50},
                "peer": {"top": [100, 110, 120, 130], "bottom": [100, 105, 100, 100], "n": 40},
            },
            "momentum": {
                "all": {"top": [100, 90, 85, 80], "bottom": [100, 110, 115, 120], "n": 45},
                "peer": {"top": [100, 95, 90, 90], "bottom": [100, 105, 110, 110], "n": 35},
            },
        },
        "sectors": [
            {"name": "Technology", "n": 3, "big": ["MEGA", 0.9], "v": [100, 120, 130, 140],
             "mid": {"1M": 0.05, "3M": 0.1, "6M": 0.2, "YTD": 0.1, "1Y": 0.3},
             "ahead": {"1M": 0.6, "3M": 0.7, "6M": 0.5, "YTD": 0.7, "1Y": 0.8}},
            {"name": "Energy", "n": 2, "big": ["LARGE", 0.8], "v": [100, 90, 95, 90],
             "mid": {"1M": -0.05, "3M": 0.0, "6M": -0.1, "YTD": 0.0, "1Y": -0.1},
             "ahead": {"1M": 0.4, "3M": 0.5, "6M": 0.2, "YTD": 0.5, "1Y": 0.3}},
        ],
        "industries": [
            {"name": "Software", "sector": "Technology", "n": 2, "big": ["MEGA", 0.9], "v": [100, 120, 130, 135],
             "mid": {}, "ahead": {}},
            {"name": "Oil & Gas", "sector": "Energy", "n": 1, "big": ["LARGE", 1.0], "v": [100, 90, 95, 90],
             "mid": {}, "ahead": {}},
        ],
    }


def ranks():
    return {
        "cols": ["t", "name", "sector", "industry", "cap", "y1"],
        "rows": [
            ["MEGA", "Mega Tech", "Technology", "Software", 300e9, 1.64],
            ["LARGE", "Large Energy", "Energy", "Oil & Gas", 20e9, -0.1],
            ["MID", "Mid Tech", "Technology", "Software", 5e9, 0.1],
            ["SMALL", "Small Health", "Healthcare", "Drugs", 0.5e9, 0.05],
            ["IPO", "Fresh Listco", "Healthcare", "Drugs", 1e9, None],
            ["NOCAP", "No Cap Co", "Technology", "Software", None, 0.1],
            ["NOBAR", "No Price Co", "Energy", "Oil & Gas", 3e9, None],
        ],
    }


def make_site(tmp_path, *, perf=True, ranks_=True, index=True, econ=True, ohlc_files=True, broken=None):
    site = tmp_path / "site"
    site.mkdir(parents=True)
    if perf:
        (site / "performance.json").write_text(json.dumps(performance()))
    if ranks_:
        (site / "ranks.json").write_text(json.dumps(ranks()))
    if index:
        (site / "index.json").write_text(json.dumps({"prices": "2025-12-24", "list": []}))
    if econ:
        (site / "economy.json").write_text(json.dumps({
            "as_of": "2025-12-20",
            "indicators": {
                "fed_funds": {"name": "Federal funds rate", "unit": "percent", "freq": "daily", "decimals": 2,
                              "value": 4.33, "date": "2025-12-20", "prior": 4.33, "prior_date": "2025-12-19", "change": 0.0},
                "vix": {"name": "Volatility index (VIX)", "unit": "index", "freq": "daily", "decimals": 2,
                        "value": 16.5, "date": "2025-12-20", "prior": 15.0, "change": 1.5},
                "unrelated": {"name": "Not shown", "unit": "percent", "value": 1.0},
            },
        }))
    if ohlc_files:
        d = site / "ohlc"
        d.mkdir()
        files = {
            "MEGA": ohlc([50, 100, 110, 120, 132]),
            "LARGE": ohlc([100, 100, 100, 100, 90]),
            "MID": ohlc([100, 100, 100, 100, 110]),
            "SMALL": ohlc([100, 100, 100, 100, 105]),
            "IPO": ohlc([100, 120], ["2025-11-24", "2025-12-24"]),
            "NOCAP": ohlc([100, 100, 100, 100, 110]),
        }
        for t, obj in files.items():
            (d / f"{t}.json").write_text(json.dumps(obj))
    if broken:
        (site / broken).write_text("{not json")
    return site


def test_bar_returns_periods_and_bad_bars():
    got = BM.bar_returns(bar(DATES, [50, 100, 110, 120, 132]))
    # 1M from 24 Nov (120), 3M from 24 Sep (110), YTD from 31 Dec 2024 (100), 1Y from 24 Dec 2024 (50)
    assert got["1M"] == pytest.approx(132 / 120 - 1)
    assert got["3M"] == pytest.approx(132 / 110 - 1)
    assert got["YTD"] == pytest.approx(132 / 100 - 1)
    assert got["1Y"] == pytest.approx(132 / 50 - 1)
    # a listing too young for a period has null there only
    young = BM.bar_returns(bar(["2025-11-24", "2025-12-24"], [100, 120]))
    assert young["1M"] == pytest.approx(0.2) and young["3M"] is None and young["YTD"] is None and young["1Y"] is None
    # bad or missing bars give four nulls, never zero
    assert BM.bar_returns(None) == {"1M": None, "3M": None, "YTD": None, "1Y": None}
    assert BM.bar_returns({"d0": "bad", "d": [0], "c": [1]})["1M"] is None
    assert BM.bar_returns({"d0": "2025-01-01", "d": [0, 1], "c": [1]})["1M"] is None
    assert BM.bar_returns({"d0": "2025-01-01", "d": [0], "c": [None]})["1M"] is None


def test_build_reads_site_files_and_derives_market_sections(tmp_path):
    out = BM.build(make_site(tmp_path))
    assert out["as_of"] == "2025-12-24" and out["periods"] == ["1M", "3M", "6M", "YTD", "1Y"]
    # summary: S&P 500 total return and best/worst sectors from performance.json
    spy = out["summary"]["spy"]
    assert spy["as_of"] == "2025-12-24"
    assert spy["returns"]["1M"] == pytest.approx(0.1)
    assert spy["returns"]["3M"] == pytest.approx(0.2)
    assert spy["returns"]["6M"] == pytest.approx(0.32)
    assert spy["returns"]["YTD"] == pytest.approx(0.2)
    assert spy["returns"]["1Y"] == pytest.approx(0.32)
    assert out["summary"]["best_sector"]["1M"]["name"] == "Technology"
    assert out["summary"]["worst_sector"]["1M"]["name"] == "Energy"
    assert out["summary"]["best_sector"]["3M"]["ret"] == pytest.approx(140 / 120 - 1, rel=1e-4)
    # sectors and industries carry returns by period, and industries keep their sector
    sectors = {s["name"]: s for s in out["sectors"]}
    assert sectors["Technology"]["ret"]["1Y"] == pytest.approx(0.4)
    assert sectors["Energy"]["ret"]["1M"] == pytest.approx(90 / 95 - 1, rel=1e-4)
    assert sectors["Technology"]["mid"]["6M"] == 0.2 and sectors["Technology"]["big"] == ["MEGA", 0.9]
    inds = {i["name"]: i for i in out["industries"]}
    assert inds["Software"]["sector"] == "Technology" and inds["Oil & Gas"]["ret"]["1Y"] == pytest.approx(-0.1)
    # factors: top, bottom and spread for both bases
    fac = {f["key"]: f for f in out["factors"]}
    assert fac["value"]["n"] == {"all": 50, "peer": 40}
    assert fac["value"]["all"]["1M"]["top"] == pytest.approx(150 / 130 - 1, rel=1e-4)
    assert fac["value"]["all"]["1M"]["bottom"] == pytest.approx(90 / 95 - 1, rel=1e-4)
    assert fac["value"]["all"]["1M"]["spread"] == pytest.approx((150 / 130 - 1) - (90 / 95 - 1), rel=1e-4)
    assert fac["momentum"]["all"]["1M"]["spread"] == pytest.approx((80 / 85 - 1) - (120 / 115 - 1), rel=1e-4)
    # breadth: share up overall counts every company with a return in that period, and skips missing returns
    allr = out["breadth"]["all"]
    assert allr["1M"]["n"] == 6 and allr["1M"]["up"] == pytest.approx(5 / 6, rel=1e-4)
    assert allr["3M"] == {"n": 5, "up": pytest.approx(4 / 5)}
    assert allr["YTD"] == {"n": 5, "up": pytest.approx(4 / 5)}
    assert allr["1Y"] == {"n": 5, "up": pytest.approx(4 / 5)}
    sizes = out["breadth"]["by_size"]
    assert sizes["mega"]["1M"] == {"n": 1, "up": pytest.approx(1.0)}
    assert sizes["large"]["3M"] == {"n": 1, "up": 0.0}
    assert sizes["mid"]["1M"] == {"n": 1, "up": pytest.approx(1.0)}
    assert sizes["small"]["1M"]["n"] == 2 and sizes["small"]["3M"]["n"] == 1
    # the company with no cap is in All but in no size bucket
    assert sum(v["1M"]["n"] for v in sizes.values()) == 5
    # movers: sorted by return, ties by ticker, missing returns excluded
    m1 = out["movers"]["1M"]
    assert m1["n"] == 6 and [r["t"] for r in m1["best"]] == ["IPO", "MEGA", "MID", "NOCAP", "SMALL", "LARGE"]
    assert [r["t"] for r in m1["worst"]] == ["LARGE", "SMALL", "MEGA", "MID", "NOCAP", "IPO"]
    assert out["movers"]["3M"]["n"] == 5 and out["movers"]["3M"]["best"][0]["t"] == "MEGA"
    assert out["movers"]["1Y"]["worst"][0]["t"] == "LARGE" and out["movers"]["1Y"]["best"][0]["ret"] == pytest.approx(1.64)
    # economy copies only the selected existing indicators
    econ = out["economy"]
    assert econ["as_of"] == "2025-12-20" and set(econ["indicators"]) == {"fed_funds", "vix"}
    assert econ["indicators"]["fed_funds"]["value"] == 4.33 and econ["indicators"]["vix"]["change"] == 1.5
    # output is strict JSON with no NaN or infinity
    json.dumps(out, allow_nan=False)


def test_movers_are_capped_at_ten(tmp_path):
    companies = [{"t": f"T{i:02}", "name": f"Co {i}", "sector": "X", "industry": "Y", "cap": 1e9,
                  "ret": {"1M": i / 100, "3M": None, "YTD": None, "1Y": None}} for i in range(15)]
    out = BM.movers_part(companies)
    assert len(out["1M"]["best"]) == 10 and len(out["1M"]["worst"]) == 10
    assert out["1M"]["best"][0]["t"] == "T14" and out["1M"]["worst"][0]["t"] == "T00"
    assert out["3M"] == {"n": 0, "best": [], "worst": []}


def test_missing_files_degrade_cleanly(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    assert BM.build(empty) is None
    # performance only: heat maps and summary work, breadth and movers are empty nulls
    site = tmp_path / "perf-only"
    site.mkdir()
    (site / "performance.json").write_text(json.dumps(performance()))
    out = BM.build(site)
    assert out["as_of"] == "2025-12-24" and out["sectors"] and out["summary"]["spy"]
    assert out["breadth"]["all"]["1M"] == {"n": 0, "up": None}
    assert all(v["1M"] == {"n": 0, "up": None} for v in out["breadth"]["by_size"].values())
    assert out["movers"]["1Y"] == {"n": 0, "best": [], "worst": []}
    assert out["economy"] is None
    # ranks and ohlc only: breadth and movers work, performance sections are empty
    fixture = make_site(tmp_path)
    site2 = tmp_path / "ranks-only"
    (site2 / "ohlc").mkdir(parents=True)
    (site2 / "ranks.json").write_text(json.dumps(ranks()))
    for p in (fixture / "ohlc").glob("*.json"):
        (site2 / "ohlc" / p.name).write_text(p.read_text())
    out2 = BM.build(site2)
    assert out2["as_of"] is None and out2["sectors"] == [] and out2["industries"] == [] and out2["factors"] == []
    assert out2["summary"] == {"spy": None, "best_sector": {}, "worst_sector": {}}
    assert out2["breadth"]["all"]["1M"]["n"] == 6 and out2["movers"]["1M"]["n"] == 6
    # a broken JSON file leaves only its own sections out
    site3 = make_site(tmp_path / "broken", broken="performance.json")
    out3 = BM.build(site3)
    assert out3["sectors"] == [] and out3["breadth"]["all"]["1M"]["n"] == 6


def test_main_writes_output_and_removes_it_without_inputs(tmp_path, monkeypatch):
    site = make_site(tmp_path)
    out = site / "markets.json"
    monkeypatch.setattr(BM, "SITE", site)
    monkeypatch.setattr(BM, "OUT", out)
    BM.main()
    got = json.loads(out.read_text())
    assert got["as_of"] == "2025-12-24" and got["sectors"]
    (site / "markets.json").write_text("stale")
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setattr(BM, "SITE", empty)
    BM.main()
    assert not out.exists()


def test_page_wiring():
    html = (ROOT / "web/markets.html").read_text()
    js = JS.read_text()
    assert 'href="markets.html" aria-current="page"' in html
    assert 'src="ui.js"' in html and 'src="markets.js"' in html and "MARKETS.draw()" in html
    assert 'fetch("stock-data/markets.json")' in js
    assert "module.exports = MARKETS" in js


def test_js_pure_helpers():
    code = (
        f"const M=require({json.dumps(str(JS))});const D=JSON.parse(require('fs').readFileSync(0));"
        "const out=(()=>{return {"
        "ret:M.lineReturn(D.line,D.from,'1M'),retBad:M.lineReturn(D.line,D.from,'9M'),retZero:M.lineReturn([0,10],{k:0},'k'),"
        "spread1:M.spreadAt(D.fac,'all','1M'),spread2:M.spreadAt(D.fac2,'all','1M'),spread3:M.spreadAt(D.fac,'peer','1Y'),"
        "alphaNull:M.heatAlpha(null,.1),alphaHalf:M.heatAlpha(.05,.1),alphaFull:M.heatAlpha(.2,.1),alphaDown:M.heatAlpha(-.2,.1),alphaZero:M.heatAlpha(.1,0),"
        "sort:M.sortByPeriod(D.rows,'1M').map(r=>r.t),orig:D.rows.map(r=>r.t),"
        "fspread:M.spreadAt(D.fac2,'all','1M')};})();console.log(JSON.stringify(out))"
    )
    data = {
        "line": [100, 110, 120, 132], "from": {"1M": 2},
        "fac": {"all": {"1M": {"top": 0.2, "bottom": -0.1, "spread": 0.3}}, "peer": {"1Y": {"top": 0.1}}},
        "fac2": {"all": {"1M": {"top": 0.2, "bottom": -0.1}}},
        "rows": [{"t": "A", "ret": {"1M": 0.1}}, {"t": "B", "ret": {"1M": None}}, {"t": "C", "ret": {"1M": 0.3}},
                 {"t": "D", "ret": {"1M": 0.3}}],
    }
    r = subprocess.run(["node", "-e", code], input=json.dumps(data), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    got = json.loads(r.stdout)
    assert got["ret"] == pytest.approx(0.1)
    assert got["retBad"] is None and got["retZero"] is None
    assert got["spread1"] == pytest.approx(0.3) and got["spread2"] == pytest.approx(0.3) and got["spread3"] is None
    assert got["alphaNull"] == 0 and got["alphaHalf"] == 23 and got["alphaFull"] == 45 and got["alphaDown"] == 45 and got["alphaZero"] == 0
    assert got["sort"] == ["C", "D", "A", "B"] and got["orig"] == ["A", "B", "C", "D"]
    assert got["fspread"] == pytest.approx(0.3)
