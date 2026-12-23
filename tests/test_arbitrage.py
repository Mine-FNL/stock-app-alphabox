"""The Arbitrage page's checks (scripts/build_arbitrage.py): each one on made-up prices with a known flaw, and the pair list itself."""
import pathlib
import sys

import numpy as np
import pandas as pd
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import build_arbitrage as B  # noqa: E402
from stockapp import crosslist  # noqa: E402

DAYS = pd.bdate_range("2024-01-01", "2025-12-31")
END = DAYS[-1]


def walk(seed: int, n: int = len(DAYS), vol: float = .015) -> pd.Series:
    r = np.random.default_rng(seed).normal(0, vol, n)
    return pd.Series(100 * np.exp(np.cumsum(r)), index=DAYS[:n])


def market(home: pd.Series, us: pd.Series, ccy: str = "GBp", fx: float = 1.25) -> tuple[dict, dict]:
    """Closes as the fetch stores them: the US share, the home share in its own (quoted) currency, and the rate to dollars."""
    base, unit = crosslist.UNIT.get(ccy, (ccy, 1))
    return {"US": us, "HOME.L": home / unit / fx if base != "USD" else home, f"{base}USD=X": pd.Series(fx, index=DAYS)}, {"HOME.L": ccy}


def run(close, cur, ratio=2, sharadar=None):
    return B.pair(close, cur, "adr", "US", "HOME.L", ratio, "", END, sharadar)


def test_pence_are_turned_into_pounds_then_dollars():
    home = walk(1)                                     # the home share's value in dollars
    close, cur = market(home, home * 2 * 1.03)         # the ADR is two shares, at a steady 3% premium
    r = run(close, cur)
    assert r["ratio_how"] == "stated" and r["now"] == pytest.approx(.03, abs=1e-9) and r["usual"] == pytest.approx(.03, abs=1e-9)


def test_a_wrong_stated_ratio_is_measured_against_its_usual_level_instead():
    home = walk(2)
    close, cur = market(home, home * 3)                # really three shares, stated as two
    r = run(close, cur, ratio=2)
    assert r["ratio_how"] == "unclear" and r["ratio"] == pytest.approx(3) and r["usual"] == pytest.approx(0, abs=1e-9)


def test_an_unstated_ratio_takes_a_round_one_only_when_the_prices_sit_on_it():
    home = walk(3)
    close, cur = market(home, home * 4 * 1.005)
    assert run(close, cur, ratio=None)["ratio"] == 4 and run(close, cur, ratio=None)["ratio_how"] == "from prices"
    close, cur = market(home, home * 4 * 1.12)         # a 12% premium: no round ratio fits, so no premium is claimed
    assert run(close, cur, ratio=None)["ratio_how"] == "unclear"


def test_a_different_share_is_left_out():
    close, cur = market(walk(4), walk(5))
    assert "don't move together" in run(close, cur, ratio=1)["why"]


def test_a_listing_without_recent_prices_is_left_out():
    home = walk(6)
    close, cur = market(home, home * 2)
    close["HOME.L"] = close["HOME.L"].iloc[:-10]
    assert "no price since" in run(close, cur)["why"]


def test_a_one_day_bad_price_is_dropped_but_a_real_gap_stays():
    home = walk(7)
    us = home * 2
    us.iloc[300] *= 1.5                                # a print 50% off, gone the next day
    us.iloc[400] *= 1.06                               # news after the home market closed: a real 6% gap for a day
    close, cur = market(home, us)
    r = run(close, cur)
    assert r["bad_prints"] == 1
    assert max(v for v in r["series"] if pd.notna(v)) == pytest.approx(.06, abs=1e-9)


def test_a_new_share_ratio_starts_the_figures_after_it():
    home = walk(8)
    us = home * 2
    us.iloc[-100:] = home.iloc[-100:] * 4               # the ADR ratio doubled 100 days ago
    close, cur = market(home, us)
    r = run(close, cur, ratio=4)
    assert r["step"] == str(DAYS[-100].date()) and r["usual"] == pytest.approx(0, abs=1e-9) and r["days"] == 100


def test_history_before_the_sources_disagree_on_the_us_price_is_not_used():
    home = walk(9)
    us = home * 2
    sharadar = us.copy()
    sharadar.iloc[:-200] *= .9                          # adjusted for a spin-off 200 days ago, which Yahoo didn't adjust for
    us.iloc[:-200] *= 1.05                              # and Yahoo's own history around it is off too
    close, cur = market(home, us)
    r = run(close, cur, sharadar={"US": sharadar})
    assert r["checked"] and r["days"] == 200 and r["usual"] == pytest.approx(0, abs=1e-9)


def test_sharadar_fills_a_day_yahoo_lacks():
    s = walk(10)
    y = s.drop(DAYS[-5])
    got, differ = B.us_closes(y, s)
    assert differ is None and got[DAYS[-5]] == s[DAYS[-5]]


def test_the_pair_list_is_well_formed():
    seen = set()
    for g, us, other, ratio, note in crosslist.PAIRS:
        assert g in crosslist.GROUPS and us and other and (ratio is None or ratio > 0) and isinstance(note, str)
        assert other.rsplit(".", 1)[-1] in B.EXCHANGE, f"{other}: no exchange name"
        assert (us, other) not in seen
        seen.add((us, other))
