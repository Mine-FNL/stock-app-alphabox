"""The World page's figures (scripts/build_world.py): levels, changes over the past day to year, and the sparkline's aligned closes."""
import datetime as dt
import gzip
import json
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import build_world as bw  # noqa: E402
import stockapp  # noqa: E402


def days_back(n, last):
    """n calendar days ending on `last`, ascending."""
    d0 = dt.date.fromisoformat(last)
    return [f"{d0 - dt.timedelta(days=n - 1 - i):%Y-%m-%d}" for i in range(n)]


def series(n, last, step=1.0):
    """n daily closes rising step a day, ending on `last`."""
    return {"d": days_back(n, last), "c": [round(100 + step * i, 4) for i in range(n)]}


def test_changes_over_each_horizon():
    dates = days_back(460, "2027-02-03")
    closes = [100.0 + i for i in range(460)]
    got = bw.changes(dates, closes, dates[-1])          # a close every day, rising 1.0 a day
    assert got["d1"] == pytest.approx(559 / 558 - 1)
    assert got["w1"] == pytest.approx(559 / 552 - 1)
    assert got["m1"] == pytest.approx(559 / 528 - 1)
    assert got["y1"] == pytest.approx(559 / 194 - 1)


def test_a_change_needs_a_close_to_compare_with():
    dates = days_back(10, "2027-02-03")
    closes = [100.0 + i for i in range(10)]
    got = bw.changes(dates, closes, dates[-1])          # ten days: no month or year behind the first
    assert got["d1"] == pytest.approx(109 / 108 - 1)
    assert got["w1"] == pytest.approx(109 / 102 - 1)
    assert got["m1"] is None and got["y1"] is None
    assert bw.changes(["2027-02-03"], [100.0], "2027-02-03") == {k: None for k in bw.HORIZONS}
    zero = bw.changes(["2027-02-02", "2027-02-03"], [100.0, 0.0], "2027-02-03")
    assert all(v is None for v in zero.values())


def test_build_keeps_the_fixed_order_and_aligns_the_sparkline():
    snap = {"symbols": {"HG=F": {"d": days_back(5, "2027-02-03"), "c": [1.0, 1.1, 1.2, 1.3, 1.4]},
                        "^GSPC": series(460, "2027-02-03"),
                        "NOT_ON_THE_PAGE": {"d": days_back(3, "2027-02-03"), "c": [9.0, 9.5, 10.0]}}}
    out = bw.build(snap)
    got = {r["t"]: r for r in out["symbols"]}
    assert [r["t"] for r in out["symbols"]] == ["^GSPC", "HG=F"]    # the page's fixed order, here its two fetched symbols
    assert [r["n"] for r in out["symbols"]] == ["S&P 500", "Copper"]
    assert out["as_of"] == "2027-02-03" and len(out["dates"]) == bw.SPARK_DAYS
    # copper traded only the last five days: nulls before, its closes after, nothing worked out that can't be
    assert got["HG=F"]["c"][0] is None and got["HG=F"]["c"][-1] == 1.4
    assert got["HG=F"]["lv"] == 1.4 and got["HG=F"]["d1"] == pytest.approx(1.4 / 1.3 - 1) and got["HG=F"]["y1"] is None
    assert got["HG=F"]["w1"] is None and got["HG=F"]["m1"] is None
    g = got["^GSPC"]
    assert g["lv"] == 559.0 and len(g["c"]) == len(out["dates"]) and g["c"][-1] == 559.0
    assert g["d1"] == pytest.approx(559 / 558 - 1, abs=1e-5) and g["y1"] == pytest.approx(559 / 194 - 1, abs=1e-5)
    assert "NOT_ON_THE_PAGE" not in got                             # only the fixed symbol list is written


def test_build_skips_broken_symbols():
    snap = {"symbols": {"^GSPC": {"d": ["2027-02-03", "2027-02-02"], "c": [2.0, 1.0]},   # dates not ascending
                        "^DJI": {"d": ["2027-02-02", "2027-02-03", "2027-02-03"], "c": [1.0, 2.0, 3.0]},  # a repeated day
                        "^IXIC": {"d": ["2027-02-02", "2027-02-03"], "c": [1.0]},       # a close with no date
                        "NOSUCH": None,                                                  # a symbol the fetch reported as missing
                        "^RUT": {"d": days_back(3, "2027-02-03"), "c": [1.0, 2.0, 3.0]}}}
    assert [r["t"] for r in bw.build(snap)["symbols"]] == ["^RUT"]


def test_build_with_nothing_still_yields_an_empty_shape():
    assert bw.build({"symbols": {}}) == {"as_of": None, "dates": [], "symbols": []}
    assert bw.build({}) == {"as_of": None, "dates": [], "symbols": []}


def test_main_writes_one_file_from_the_newest_snapshot(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    for folder in ("20261220T2230Z", "20261223T2230Z"):
        snap = {"at": folder, "symbols": {"^GSPC": series(4, "2026-01-04"), "MISSING": None}}
        (raw / "yahoo-world" / folder).mkdir(parents=True)
        (raw / "yahoo-world" / folder / "world.json.gz").write_bytes(gzip.compress(json.dumps(snap).encode()))
    site = tmp_path / "site"
    monkeypatch.setattr(stockapp, "RAW", raw)
    monkeypatch.setattr(bw, "SITE", site)
    monkeypatch.setattr(bw, "OUT", site / "world.json")
    bw.main()
    out = json.loads((site / "world.json").read_text())
    assert out["as_of"] == "2026-01-04" and out["symbols"][0]["lv"] == 103.0 and len(out["symbols"]) == 1
    assert not (site / "world.json.tmp").exists()       # written through a temporary file, then renamed


def test_main_with_no_snapshot_leaves_the_file_out(tmp_path, monkeypatch):
    site = tmp_path / "site"
    site.mkdir()
    (site / "world.json").write_text("stale")
    monkeypatch.setattr(stockapp, "RAW", tmp_path / "raw")
    monkeypatch.setattr(bw, "SITE", site)
    monkeypatch.setattr(bw, "OUT", site / "world.json")
    bw.main()
    assert not (site / "world.json").exists()
