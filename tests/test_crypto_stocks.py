"""The crypto listings fetch helpers: symbol keys, xStocks collision filter and candle frames."""
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from stockapp import crypto_stocks as C  # noqa: E402


def test_xstocks_price_must_be_in_the_same_range():
    products = {"TSLAX": {"lastPrice": "100"}}
    assert C._xstocks_price_ok(101, products, "TSLAX")
    assert C._xstocks_price_ok(55, products, "TSLAX")
    assert not C._xstocks_price_ok(.2, products, "TSLAX")          # an unrelated ARX/GMX/SNX-style crypto
    assert not C._xstocks_price_ok(0, products, "TSLAX")
    assert not C._xstocks_price_ok(100, products, "NOPE")


def test_frame_sorts_deduplicates_and_skips_missing_closes():
    df = C._frame([("2026-01-02", "2.0", "5"), ("2026-01-01", 1, 4), ("2026-01-02", 2.5, 6), ("2026-01-03", None, 1)])
    assert list(df.date) == ["2026-01-01", "2026-01-02"]
    assert list(df.close) == [1.0, 2.5]


def test_date_uses_utc():
    assert C._date(0, "s") == "1970-01-01"
    assert C._date(0, "ms") == "1970-01-01"


def test_hyperliquid_non_stock_collisions_are_excluded():
    assert "GOLD" in C.HL_NON_STOCK and "CL" in C.HL_NON_STOCK
    assert "TSLA" not in C.HL_NON_STOCK


def test_book_summary_measures_depth_and_slippage():
    b = C._book_summary(
        [["100", "100"], ["99", "100"], ["90", "100"]],
        [["101", "100"], ["102", "100"], ["110", "100"]],
    )
    assert b["best_bid"] == 100 and b["best_ask"] == 101
    assert b["spread_bps"] == pytest.approx(1 / 100.5 * 1e4, rel=1e-5)
    assert b["depth_bid"] == pytest.approx(19900) and b["depth_ask"] == pytest.approx(20300)
    assert b["depth_bid_top"] == pytest.approx(10000) and b["depth_ask_top"] == pytest.approx(10100)
    assert b["slippage_buy_bps"] == pytest.approx(0, abs=1e-6)
    assert b["slippage_sell_bps"] == pytest.approx(0, abs=1e-6)


def test_book_summary_reports_no_fill_for_a_thin_book():
    b = C._book_summary([["100", "1"]], [["101", "1"]])
    assert b["depth_bid"] == pytest.approx(100) and b["depth_ask"] == pytest.approx(101)
    assert b["slippage_buy_bps"] is None and b["slippage_sell_bps"] is None
    assert C._book_summary([], [["101", "1"]]) is None
