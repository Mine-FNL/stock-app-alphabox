"""Listed option chain helpers and Black-Scholes gamma (stockapp/gamma.py)."""
import datetime as dt
import math

import pytest

from stockapp import gamma as G


def chain(rows_calls, rows_puts, expiry="2027-01-23", spot=100.0):
    return {"s": spot, "e": [{"d": expiry, "c": rows_calls, "p": rows_puts}]}


def test_strike_book_filters_expiries_and_strikes():
    rec = {"s": 100, "e": [
        {"d": "2026-12-20", "c": [[100, 0, 0, 0, 0, 99, .5]], "p": []},                 # before snapshot
        {"d": "2027-01-15", "c": [[90, 0, 0, 0, 0, 10, .5], [100, 0, 0, 0, 0, 20, .5], [140, 0, 0, 0, 0, 5, .5]],
         "p": [[90, 0, 0, 0, 0, 4, .5], [100, 0, 0, 0, 0, 6, .5]]},
        {"d": "2027-02-15", "c": [[100, 0, 0, 0, 0, 30, .5]], "p": []},
        {"d": "2028-01-15", "c": [[100, 0, 0, 0, 0, 50, .5]], "p": []},                 # beyond max_days
    ]}
    book = G.strike_book(rec, dt.date(2026, 12, 24), max_days=60, lo=.75, hi=1.25)
    assert book == [[90.0, 10, 4], [100.0, 50, 6]]       # 140 outside ±25%, 2028 expiry outside 60 days


def test_bs_gamma_positive_and_symmetric_for_call_and_put():
    g1 = G.bs_gamma(100, 100, 30 / 365, .5)
    assert g1 > 0 and math.isfinite(g1)
    assert G.bs_gamma(100, 100, 30 / 365, .5) == pytest.approx(g1)
    assert G.bs_gamma(100, 100, 5 / 365, .5) > g1         # closer expiry, larger gamma at the money
    assert G.bs_gamma(100, 150, 30 / 365, .5) < G.bs_gamma(100, 100, 30 / 365, .5)
    assert G.bs_gamma(100, 100, 0, .5) == 0 and G.bs_gamma(100, 100, 1, 0) == 0


def test_chain_gamma_sums_calls_puts_and_walls():
    at = dt.date(2026, 12, 24)
    rec = chain(
        rows_calls=[[95, 0, 0, 0, 0, 10, .5], [100, 0, 0, 0, 0, 20, .5], [105, 0, 0, 0, 0, 5, .5], [100, 0, 0, 0, 0, 99, 0]],
        rows_puts=[[95, 0, 0, 0, 0, 15, .5], [100, 0, 0, 0, 0, 3, .5]],
        expiry="2027-01-23",
    )
    got = G.chain_gamma(rec, at, max_days=60, near=.01)
    T = 30 / 365
    call_g = (10 * G.bs_gamma(100, 95, T, .5) + 20 * G.bs_gamma(100, 100, T, .5) + 5 * G.bs_gamma(100, 105, T, .5)) * 100 * 10000 * .01
    put_g = (15 * G.bs_gamma(100, 95, T, .5) + 3 * G.bs_gamma(100, 100, T, .5)) * 100 * 10000 * .01
    assert got["callOi"] == 35 and got["putOi"] == 18 and got["callOiNear"] == 20
    assert got["callGamma"] == pytest.approx(call_g, rel=1e-5)
    assert got["putGamma"] == pytest.approx(put_g, rel=1e-5)
    assert got["netGamma"] == pytest.approx(call_g - put_g, rel=1e-5)
    assert got["callWall"] == 100 and got["putWall"] == 95
    strikes = [row[0] for row in got["strikes"]]
    assert strikes == [95, 100, 105]
    assert G.chain_gamma({"s": 100, "e": []}, at) == {}


def test_parse_at():
    assert G.parse_at("20261224T2200Z") == dt.date(2026, 12, 24)
    assert G.parse_at("2026-12-24") == dt.date(2026, 12, 24)
    assert G.parse_at("nonsense") is None
