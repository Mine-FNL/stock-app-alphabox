"""The Recent IPOs page's figures (scripts/build_ipos.py)."""
import pathlib
import sys

import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import build_ipos as ipos  # noqa: E402


def frames():
    index = {"prices": "2026-06-02", "list": [
        ["NEW", "New Co", "Software", 1.2e9],
        ["OLD", "Old IPO Co", "Banks", 5e8],
        ["PREF", "Preferred Co", "Software", 3e8],
        ["GONE", "Delisted Co", "Software", 1e8],
    ]}
    tickers = pd.DataFrame({
        "table": ["stocks"] * 6, "ticker": ["NEW", "OLD", "ANCIENT", "PREF", "GONE", "NOINDEX"],
        "name": ["New Co", "Old IPO Co", "Ancient Co", "Preferred Co", "Delisted Co", "No Sheet Co"],
        "isdelisted": ["N", "N", "N", "N", "Y", "N"],
        "category": ["Domestic Common Stock", "Domestic Common Stock", "Domestic Common Stock",
                     "Domestic Preferred Stock", "Domestic Common Stock", "Domestic Common Stock"],
        "sector": ["Technology", "Financial Services", "Technology", "Technology", "Technology", "Technology"],
        "industry": ["Software", "Banks", "Software", "Software", "Software", "Software"],
        "firstpricedate": ["2025-06-10", "2024-01-10", "2020-01-02", "2025-07-01", "2025-05-01", "2026-01-02"],
    })
    rows = []
    def bar(t, d, o, c, u=None):
        rows.append({"ticker": t, "date": d, "open": o, "close": c, "closeunadj": c if u is None else u})
    # NEW: first-day move 25%, still under a year old
    bar("NEW", "2025-06-10", 20, 25)
    bar("NEW", "2026-06-02", 29, 30)
    # OLD: listed over a year ago; latest year return measured from the last close on or before 2025-06-02
    bar("OLD", "2024-01-10", 10, 12, 120)          # 10-for-1 split since: raw first-day close was $120
    bar("OLD", "2025-05-30", 14, 15)
    bar("OLD", "2026-06-02", 17, 18)
    # excluded rows still present in the tables
    bar("ANCIENT", "2020-01-02", 5, 6)
    bar("PREF", "2025-07-01", 10, 11)
    bar("NOINDEX", "2026-01-02", 10, 11)
    bars = pd.DataFrame(rows)
    sep = pd.DataFrame([
        # closeadj includes dividends: NEW 25 -> 30 is a 20% price return; OLD 12 -> 15 -> 18.9 is 57.5% total, 26% over the last year
        {"ticker": "NEW", "date": "2025-06-10", "closeadj": 25.0},
        {"ticker": "NEW", "date": "2026-06-02", "closeadj": 30.0},
        {"ticker": "OLD", "date": "2024-01-10", "closeadj": 12.0},
        {"ticker": "OLD", "date": "2025-05-30", "closeadj": 15.0},
        {"ticker": "OLD", "date": "2026-06-02", "closeadj": 18.9},
    ])
    return tickers, bars, sep, index


def test_only_recent_common_shares_with_a_research_sheet():
    tickers, bars, sep, index = frames()
    out = ipos.build(tickers, bars, sep, index)
    assert (out["prices"], out["since"]) == ("2026-06-02", "2023-06-02")
    got = {r["t"]: r for r in out["rows"]}
    assert set(got) == {"NEW", "OLD"}
    assert "PREF" not in got and "GONE" not in got and "NOINDEX" not in got and "ANCIENT" not in got


def test_first_day_and_returns():
    tickers, bars, sep, index = frames()
    got = {r["t"]: r for r in ipos.build(tickers, bars, sep, index)["rows"]}
    new, old = got["NEW"], got["OLD"]
    assert new["date"] == "2025-06-10" and new["first"] == 25.0 and new["px"] == 30.0
    assert new["day"] == 0.25 and new["ret"] == 0.2 and new["y1"] is None        # less than a year listed
    assert old["date"] == "2024-01-10" and old["first"] == 120.0                  # the raw first-day close, not split-adjusted
    assert old["day"] == 0.2
    assert old["ret"] == 0.575 and old["y1"] == 0.26                             # adjusted closes include the dividend
    assert (new["cap"], new["sector"], new["industry"]) == (1.2e9, "Technology", "Software")


def test_missing_figures_are_null_and_price_return_is_the_fallback():
    tickers, bars, sep, index = frames()
    bars = bars[~((bars.ticker == "NEW") & (bars.date == "2025-06-10"))].copy()
    bars = pd.concat([bars, pd.DataFrame([{"ticker": "NEW", "date": "2025-06-10", "open": None, "close": 25.0, "closeunadj": None}])])
    sep = sep[sep.ticker != "NEW"]
    got = {r["t"]: r for r in ipos.build(tickers, bars, sep, index)["rows"]}
    assert got["NEW"]["day"] is None and got["NEW"]["first"] == 25.0
    assert got["NEW"]["ret"] == 0.2                                               # bars' split-adjusted close ratio


def test_no_recent_names_is_an_empty_page():
    tickers, bars, sep, index = frames()
    out = ipos.build(tickers.iloc[:0], bars, sep, index)
    assert out["rows"] == [] and out["prices"] == "2026-06-02"


def test_main_reads_the_extracted_tables_and_writes_the_json(tmp_path, monkeypatch):
    import json
    tickers, bars, sep, index = frames()
    (tmp_path / "site").mkdir()
    (tmp_path / "site/index.json").write_text(json.dumps(index))
    tickers.to_parquet(tmp_path / "tickers.parquet")
    bars.to_parquet(tmp_path / "bars.parquet")
    sep.to_parquet(tmp_path / "sep.parquet")
    monkeypatch.setattr(ipos, "DATA", tmp_path)
    monkeypatch.setattr(ipos, "TICKERS", tmp_path / "tickers.parquet")
    monkeypatch.setattr(ipos, "BARS", tmp_path / "bars.parquet")
    monkeypatch.setattr(ipos, "SEP", tmp_path / "sep.parquet")
    monkeypatch.setattr(ipos, "OUT", tmp_path / "site/ipos.json")
    ipos.main()
    got = json.loads((tmp_path / "site/ipos.json").read_text())
    assert [r["t"] for r in got["rows"]] == ["NEW", "OLD"]
    assert got["prices"] == "2026-06-02"
