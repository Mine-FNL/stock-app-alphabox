"""Option-chain sums for listed US stocks: open interest by strike and Black-Scholes gamma for the Gamma squeeze page.

Reads the compact option chain records stockapp/options.py stores (raw/yahoo-options/<UTC time>/chains.json.gz):
    {ticker: {"s": spot, "e": [{"d": "YYYY-MM-DD", "c": [[strike, bid, ask, last, volume, open_interest, iv], ...],
                                "p": [...]}]}}
Everything is computed from Yahoo's real open interest and implied volatility; missing or zero IV is skipped, never invented.
"""
import datetime as dt
import math

RISK_FREE = .04
SQRT2PI = math.sqrt(2 * math.pi)


def _num(v, default=0.0):
    try:
        x = float(v)
        return x if math.isfinite(x) else default
    except (TypeError, ValueError):
        return default


def parse_at(at) -> dt.date | None:
    """The snapshot date from raw/yahoo-options folder name (20261224T2200Z) or an ISO-like string."""
    s = str(at or "")
    try:
        if len(s) >= 8 and s[:8].isdigit():
            return dt.date(int(s[:4]), int(s[4:6]), int(s[6:8]))
        return dt.date.fromisoformat(s[:10])
    except (TypeError, ValueError):
        return None


def strike_book(rec: dict, at_date: dt.date, max_days: int = 120, lo: float = .75, hi: float = 1.25) -> list[list]:
    """[[strike, call_oi, put_oi], ...] summed over expiries between 0 and max_days from at_date, strikes lo..hi times spot."""
    spot = _num((rec or {}).get("s"))
    if not (spot > 0 and at_date):
        return []
    book: dict[float, list[int]] = {}
    for ex in (rec or {}).get("e") or []:
        try:
            exp = dt.date.fromisoformat(str(ex.get("d"))[:10])
        except ValueError:
            continue
        dte = (exp - at_date).days
        if dte < 0 or dte > max_days:
            continue
        for key, side in (("c", 0), ("p", 1)):
            for row in ex.get(key) or []:
                if len(row) < 6:
                    continue
                k, oi = _num(row[0]), int(_num(row[5]))
                if not (k > 0 and spot * lo <= k <= spot * hi and oi > 0):
                    continue
                k = round(k, 4)
                book.setdefault(k, [0, 0])[side] += oi
    return [[k, *v] for k, v in sorted(book.items())]


def bs_gamma(S: float, K: float, T: float, sigma: float, r: float = RISK_FREE) -> float:
    """Black-Scholes gamma per share: phi(d1) / (S * sigma * sqrt(T))."""
    if not (S > 0 and K > 0 and T > 0 and sigma > 0):
        return 0.0
    st = sigma * math.sqrt(T)
    d1 = (math.log(S / K) + (r + .5 * sigma * sigma) * T) / st
    return math.exp(-.5 * d1 * d1) / (SQRT2PI * S * st)


def chain_gamma(rec: dict, at_date: dt.date, max_days: int = 60, near: float = .10) -> dict:
    """Gamma exposure by strike from real OI and IV for expiries up to max_days.

    Returns callOi, putOi, callOiNear (call OI with strikes within 1 +/- near of spot), callGamma and putGamma (dollars of
    delta hedge per 1% move; positive magnitudes), callWall/putWall (strike with the largest per-strike gamma), and strikes
    within +/-25% of spot as [[strike, call_gamma, put_gamma, call_oi, put_oi], ...].
    """
    spot = _num((rec or {}).get("s"))
    if not (spot > 0 and at_date):
        return {}
    call_oi = put_oi = near_oi = 0
    by_k: dict[float, list[float]] = {}

    def add(k, g, oi, side):
        row = by_k.setdefault(round(k, 4), [0.0, 0.0, 0, 0])
        row[side] += g
        row[2 + side] += oi

    for ex in (rec or {}).get("e") or []:
        try:
            exp = dt.date.fromisoformat(str(ex.get("d"))[:10])
        except ValueError:
            continue
        dte = (exp - at_date).days
        if dte < 0 or dte > max_days:
            continue
        T = max(dte, 1) / 365.0
        for key, side in (("c", 0), ("p", 1)):
            for row in ex.get(key) or []:
                if len(row) < 7:
                    continue
                k, oi, iv = _num(row[0]), int(_num(row[5])), _num(row[6])
                if not (k > 0 and oi > 0 and iv > 0):
                    continue
                g = bs_gamma(spot, k, T, iv) * oi * 100 * spot * spot * .01   # dollars of delta hedge per 1% move
                if side == 0:
                    call_oi += oi
                    if spot * (1 - near) <= k <= spot * (1 + near):
                        near_oi += oi
                else:
                    put_oi += oi
                add(k, g, oi, side)
    if not by_k:
        return {}
    items = sorted(by_k.items())
    call_gamma = sum(v[0] for _, v in items)
    put_gamma = sum(v[1] for _, v in items)
    call_wall = max(items, key=lambda kv: kv[1][0])[0] if call_gamma > 0 else None
    put_wall = max(items, key=lambda kv: kv[1][1])[0] if put_gamma > 0 else None
    near_strikes = [[k, round(v[0], 2), round(v[1], 2), int(v[2]), int(v[3])]
                    for k, v in items if spot * .75 <= k <= spot * 1.25]
    return {"callOi": call_oi, "putOi": put_oi, "callOiNear": near_oi,
            "callGamma": round(call_gamma, 2), "putGamma": round(put_gamma, 2),
            "netGamma": round(call_gamma - put_gamma, 2),
            "callWall": call_wall, "putWall": put_wall, "strikes": near_strikes}
