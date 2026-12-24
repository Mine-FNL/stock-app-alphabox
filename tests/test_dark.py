"""Dark pool (off-exchange) figures: aligning FINRA TRF volume with daily share volume and summarizing the share."""
import importlib.util
import pathlib

import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("bd", ROOT / "scripts" / "build_dark.py")
bd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bd)


def test_measure_share_changes_and_history():
    days = pd.bdate_range("2026-10-01", periods=60)
    g = pd.DataFrame({"date": days, "off": 400.0, "short": 100.0, "vol": 1000.0})
    g.loc[g.index[-20:], "off"] = 500.0            # more off-exchange in the last month
    m = bd.measure(g, pd.Timestamp("2026-12-23"))
    assert m["at"] == "2026-12-23"
    assert abs(m["r63"] - (40 * .4 + 20 * .5) / 60) < 1e-4 and m["r20"] == .5
    assert abs(m["chg"] - (0.5 - 0.4)) < 1e-4 and m["sr20"] == .2 and m["med"] == .4
    assert len(m["hist"]["d"]) == 60 and m["hist"]["v"][-1] == .5
    assert bd.measure(g.assign(off=1200.0), pd.Timestamp("2026-12-23"))["r20"] == 1.0        # clipped above one
    assert bd.measure(g, pd.Timestamp("2027-02-20")) is None                              # stale FINRA data
    assert bd.measure(g.iloc[:3], pd.Timestamp("2026-12-23")) is None                      # too short


def test_align_keeps_listed_tickers_and_joins_volume():
    sv = pd.DataFrame({"date": pd.to_datetime(["2026-12-21", "2026-12-21", "2026-12-21"]), "key": ["AAPL", "BRKB", "NOPE"],
                       "short": [10.0, 20.0, 30.0], "total": [100.0, 200.0, 300.0]})
    bars = pd.DataFrame({"ticker": ["AAPL", "BRK.B", "NOPE"], "date": pd.to_datetime(["2026-12-21"] * 3), "volume": [500.0, 800.0, 900.0]})
    df, _ = bd.align(sv, bars, ["AAPL", "BRK.B"])
    assert set(df.ticker) == {"AAPL", "BRK.B"} and dict(zip(df.ticker, df.vol)) == {"AAPL": 500.0, "BRK.B": 800.0}
    market = pd.DataFrame({"date": pd.bdate_range("2026-12-01", periods=6), "off": 100.0, "short": 20.0, "vol": 400.0})
    m = bd.measure(bd.market_of(market), pd.Timestamp("2026-12-08"))
    assert m is not None and m["r20"] == .25 and m["sr20"] == .2
