"""The market's breadth (scripts/build_market.py)."""
import json
import pathlib
import sys

import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import build_market as market  # noqa: E402

LAST = "2026-12-29"


def prices():
    """Three companies on one tape: ACE rose to a 52-week high on the latest day, DIP fell to a 52-week low, FLAT last traded the day before."""
    rows = []
    day = pd.Timestamp(LAST)
    for n in range(260):                                                       # a year of quiet closes before the latest week
        d = day - pd.Timedelta(days=2 * (n + 1))
        rows.append({"ticker": "ACE", "date": f"{d:%Y-%m-%d}", "closeadj": 100.0})
        rows.append({"ticker": "DIP", "date": f"{d:%Y-%m-%d}", "closeadj": 200.0})
    for k in range(6):                                                         # the latest week: quiet, then the latest day's moves
        d = day - pd.Timedelta(days=7 - k)
        rows.append({"ticker": "ACE", "date": f"{d:%Y-%m-%d}", "closeadj": 100.0})
        rows.append({"ticker": "DIP", "date": f"{d:%Y-%m-%d}", "closeadj": 200.0})
    rows.append({"ticker": "ACE", "date": LAST, "closeadj": 121.0})
    rows.append({"ticker": "DIP", "date": LAST, "closeadj": 180.0})
    for k in range(5):                                                         # FLAT: a short tape that missed the latest day
        rows.append({"ticker": "FLAT", "date": f"{day - pd.Timedelta(days=(2 if k < 3 else 1)):%Y-%m-%d}", "closeadj": 50.0})
    return pd.DataFrame(rows)


def test_breadth_on_the_latest_day():
    out = market.build(prices())
    assert out["day"] == LAST and out["companies"] == 2                        # FLAT's newest price is not the latest day
    assert (out["advancers"], out["decliners"], out["unchanged"]) == (1, 1, 0)
    assert (out["highs"], out["lows"]) == (1, 1)                               # ACE closed at its 52-week high, DIP at its low
    assert out["above50"] == 0.5 and out["above200"] == 0.5                    # ACE is above both averages, DIP below both


def test_a_stale_price_does_not_count():
    p = prices()
    p.loc[p.ticker == "ACE", "date"] = "2026-12-10"                            # ACE's newest price is over a week old
    out = market.build(p)
    assert out["companies"] == 1 and out["advancers"] == 0 and out["decliners"] == 1
    assert out["highs"] == 0 and out["lows"] == 1                              # DIP alone is fresh enough
    assert out["above50"] == 0.0 and out["above200"] == 0.0                    # DIP sits below both of its averages


def test_missing_prices_are_left_out_and_empty_input_writes_nothing():
    p = prices()
    p.loc[p.ticker == "ACE", "closeadj"] = None                                # no usable prices at all for ACE
    out = market.build(p)
    assert out["companies"] == 1 and out["highs"] == 0 and out["lows"] == 1
    assert market.build(p.iloc[:0]) == {}


def test_main_skips_the_file_when_there_is_no_data(tmp_path, monkeypatch):
    (tmp_path / "site").mkdir()
    empty = pd.DataFrame({"ticker": [], "date": [], "closeadj": []})
    empty.to_parquet(tmp_path / "sep.parquet")
    monkeypatch.setattr(market, "SEP", tmp_path / "sep.parquet")
    monkeypatch.setattr(market, "OUT", tmp_path / "site/market.json")
    market.main()
    assert not (tmp_path / "site/market.json").exists()
    prices().to_parquet(tmp_path / "sep.parquet")
    market.main()
    out = json.loads((tmp_path / "site/market.json").read_text())
    assert out["companies"] == 2 and out["advancers"] == 1 and out["above50"] == 0.5
