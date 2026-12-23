"""How easily a stock trades, from daily prices and volume only: what a large order would cost and how long it would take.

    impact(close, dollars)         Amihud's illiquidity: the average daily price move for each $1 traded, so x 1e6 is the move per $1M
    measures(day)                  every figure for one stock from its daily rows (date, close, volume, marketcap)
    cost(vol, size, adv)           how far the price would move against an order of `size` dollars, as a fraction: the usual
                                   square-root rule (a day's volatility times the square root of the order's share of a day's trading).
                                   A rule of thumb, as desks use it before they trade. The bid-ask spread comes on top: daily prices
                                   can't show it (the estimates from daily highs and lows read many times too wide on large companies).
A figure that can't be worked out is None, never zero.
"""
import math

import numpy as np
import pandas as pd

WINDOW = 63                 # trading days: three months, like the "typical day traded" elsewhere on the site
RATE = .2                   # a fifth of a day's trading: the usual cap on how much of the volume one seller takes


def impact(close, dollars) -> float | None:
    p, d = np.asarray(close, float), np.asarray(dollars, float)
    r = np.abs(p[1:] / p[:-1] - 1)
    ok = np.isfinite(r) & (d[1:] > 0)
    return float((r[ok] / d[1:][ok]).mean()) if ok.sum() >= 20 else None


def measures(day: pd.DataFrame) -> dict | None:
    """day: one stock's rows in order of date, the last year or more. None when it traded on fewer than 20 of the last WINDOW days."""
    d = day.iloc[-WINDOW:]
    dv = (d.close * d.volume).to_numpy(float)
    traded = dv[np.isfinite(dv) & (dv > 0)]
    if len(traded) < 20:
        return None
    adv = float(np.median(traded))
    year = (day.close * day.volume).iloc[-252:]
    month = (day.close * day.volume).iloc[-21:]
    cap = day.marketcap.dropna()
    cap = float(cap.iloc[-1]) * 1e6 if len(cap) else None
    i = impact(d.close, dv)
    return {"adv": adv, "turn": adv / cap if cap else None, "impact": i * 1e6 if i is not None else None,
            "rel": float(month[month > 0].median() / year[year > 0].median()) if (month > 0).sum() >= 10 and (year > 0).sum() >= 60 else None,
            "quiet": float(1 - len(traded) / len(d))}


def cost(vol: float | None, size: float, adv: float | None) -> float | None:
    """vol: yearly volatility, as the site gives it."""
    if not (vol and adv and adv > 0):
        return None
    return vol / math.sqrt(252) * math.sqrt(size / adv)


def days(size: float, adv: float | None) -> float | None:
    return size / (RATE * adv) if adv and adv > 0 else None
