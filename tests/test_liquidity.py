"""How easily a stock trades (stockapp/liquidity.py)."""
import math

import numpy as np
import pandas as pd
import pytest

from stockapp import liquidity


def days_of(n, close=10.0, volume=1e5, cap=1000.0, step=.01):
    px = close * np.cumprod(np.r_[1, np.where(np.arange(n - 1) % 2, 1 + step, 1 - step)])
    return pd.DataFrame({"date": pd.bdate_range("2026-01-01", periods=n), "close": px, "volume": volume, "marketcap": cap})


def test_measures():
    m = liquidity.measures(days_of(300))
    assert m["adv"] == pytest.approx(1e6, rel=.05)                   # $10 × 100,000 shares, the price drifting a little
    assert m["turn"] == pytest.approx(m["adv"] / 1e9)            # market value $1,000M
    assert m["impact"] == pytest.approx(.01, rel=.05)                 # 1% a day on $1M a day: 1% per $1M
    assert m["rel"] == pytest.approx(1, rel=.05) and m["quiet"] == 0


def test_thin_and_missing():
    d = days_of(300)
    d.loc[d.index[-63:-19], "volume"] = 0                               # trades on only 19 of the last 63 days
    assert liquidity.measures(d) is None
    d = days_of(300)
    d.loc[d.index[-63:-40], "volume"] = 0
    m = liquidity.measures(d)
    assert m["quiet"] == pytest.approx(23 / 63) and m["adv"] > 0
    d["marketcap"] = np.nan
    assert liquidity.measures(d)["turn"] is None


def test_cost_and_days():
    assert liquidity.cost(.01 * math.sqrt(252), 1e6, 1e6) == pytest.approx(.01)          # 1% a day, a whole day's trading: 1%
    assert liquidity.cost(.2, 4e6, 1e6) == pytest.approx(.2 / math.sqrt(252) * 2)
    assert liquidity.cost(None, 1e6, 1e6) is None and liquidity.cost(.2, 1e6, 0) is None
    assert liquidity.days(1e6, 1e6) == pytest.approx(5) and liquidity.days(1e6, None) is None
