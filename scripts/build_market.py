"""The market's breadth for the Map page (web/map.html): advancers against decliners on the latest day, new 52-week highs and lows,
and the share of companies above their 50- and 200-day averages.

    python scripts/build_market.py        # after build_stock_pages.py; writes data/derived/stock-lookup/site/market.json

Worked out from the extracted daily prices (data/derived/stock-lookup/sep.parquet), the same extract the company pages use. A company
counts on the latest day only when its newest price is that day; the highs, lows and averages ask for a price within the past week, so a
company that has stopped trading is not counted on a stale figure. Without the extract, market.json is left out and the page shows dashes.
This describes the market; it is not a signal or advice.
"""
import json
import math
import pathlib
import sys

import pandas as pd
import pyarrow.parquet as pq

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import stockapp  # noqa: E402

DATA = stockapp.DERIVED / "stock-lookup"
SEP = DATA / "sep.parquet"
OUT = DATA / "site" / "market.json"
WEEK = 7                          # days a price may lag the market's latest and still stand for "now"
YEAR = 252                        # trading days in a 52-week window, as the pages count them


def five(v):
    """A finite float at five significant figures, else None (never NaN or zero-filled)."""
    if v is None or isinstance(v, bool):
        return None
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return float(f"{v:.5g}") if math.isfinite(v) else None


def build(s: pd.DataFrame) -> dict:
    """The internals from the extracted daily prices (already narrowed or not): one row per ticker and day."""
    s = s.copy()
    s["date"] = pd.to_datetime(s["date"], errors="coerce")
    s = s.dropna(subset=["date", "closeadj"])
    s = s[s["closeadj"] > 0]
    if s.empty:
        return {}
    s = s.sort_values(["ticker", "date"], kind="stable").drop_duplicates(["ticker", "date"], keep="last")   # the newest copy of a day wins
    s["_prev"] = s.groupby("ticker", sort=False).closeadj.shift()          # each day's previous close, for the day's move
    last = pd.Timestamp(s["date"].max())
    g = s.groupby("ticker", sort=False)
    px, prev, n, when = g.closeadj.last(), g["_prev"].last(), g.size(), g.date.max()
    today = when == last                                      # traded on the latest day, so its move is the day's move
    year = s.groupby("ticker", sort=False).tail(YEAR).groupby("ticker", sort=False).closeadj
    hi, lo = year.max(), year.min()
    fresh = (when >= last - pd.Timedelta(days=WEEK)) & (n >= YEAR)
    out = {"day": f"{last:%Y-%m-%d}", "companies": int(today.sum()),
           "advancers": int((today & (px > prev)).sum()), "decliners": int((today & (px < prev)).sum()),
           "unchanged": int((today & (px == prev)).sum()),
           "highs": int((fresh & (px == hi)).sum()), "lows": int((fresh & (px == lo)).sum())}
    for days in (50, 200):
        ma = s.groupby("ticker", sort=False).tail(days).groupby("ticker", sort=False).closeadj.mean()
        pool = (when >= last - pd.Timedelta(days=WEEK)) & (n >= days)
        base = int(pool.sum())
        over = int((pool & (px > ma)).sum())
        out[f"above{days}"] = five(over / base) if base else None
    return out


def main() -> None:
    if not SEP.exists():
        print(f"market: no extracted daily prices ({SEP.relative_to(stockapp.DATA)}), so market.json is left out and the Map page shows dashes")
        return
    t = pq.read_table(SEP, columns=["ticker", "date", "closeadj"])
    t = t.set_column(t.schema.get_field_index("ticker"), "ticker", t["ticker"].dictionary_encode())     # tickers repeat a thousand times over; keep one copy
    out = build(t.to_pandas())
    if not out:
        print("market: no usable daily prices, so market.json is left out and the Map page shows dashes")
        return
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, separators=(",", ":"), allow_nan=False))
    pc = lambda v: f"{round(100 * v)}%" if v is not None else "–"
    print(f"market: {out['companies']:,} companies on {out['day']}: {out['advancers']:,} up, {out['decliners']:,} down, "
          f"{out['highs']} new 52-week highs, {out['lows']} lows; above their 50-day average {pc(out['above50'])}, 200-day {pc(out['above200'])}")


if __name__ == "__main__":
    main()
