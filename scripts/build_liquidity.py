"""How easily each company's shares trade (stockapp/liquidity.py), added to its page's data, after build_stock_pages.py.

    python scripts/build_liquidity.py      # adds "liq" to each data/derived/stock-lookup/site/<ticker>.json

"liq" is {adv, turn, impact, rel, quiet} (stockapp/liquidity.measures), "pr": where each of the first three stands among the
site's companies, 1 to 99, higher meaning easier to trade, and "months": the median dollars traded a day in each of the last 24 months.
From the daily bars (extract.py), the last 25 months.
"""
import json
import pathlib
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import stockapp  # noqa: E402
from stockapp import liquidity  # noqa: E402

DATA = stockapp.DERIVED / "stock-lookup"
UP = {"adv": True, "turn": True, "impact": False}      # which way is easier to trade


def table() -> pd.DataFrame:
    last = pd.read_parquet(DATA / "bars.parquet", columns=["date"]).date.max()
    since = f"{pd.Timestamp(last) - pd.DateOffset(months=25):%Y-%m-%d}"
    b = pd.read_parquet(DATA / "bars.parquet", columns=["ticker", "date", "close", "volume"], filters=[("date", ">=", since)])
    cap = pd.read_parquet(DATA / "daily.parquet", columns=["ticker", "date", "marketcap"], filters=[("date", ">=", since)])
    b = b.merge(cap, on=["ticker", "date"], how="left")
    b["date"] = pd.to_datetime(b.date)
    return b.sort_values(["ticker", "date"])


def rank(v: float | None, pool: np.ndarray, up: bool) -> int | None:
    if v is None or not len(pool):
        return None
    share = (np.searchsorted(pool, v, "left") + np.searchsorted(pool, v, "right")) / 2 / len(pool)
    return min(99, max(1, round(100 * (share if up else 1 - share))))


def five(v):
    return None if v is None or not np.isfinite(v) else float(f"{v:.5g}")


def main() -> None:
    b = table()
    out, months = {}, {}
    year_ago = b.date.max() - pd.DateOffset(months=15)
    for t, g in b.groupby("ticker", sort=False):
        m = liquidity.measures(g[g.date >= year_ago])
        if m:
            out[t] = m
            mo = (g.close * g.volume).groupby(g.date.dt.to_period("M")).median().iloc[-24:]
            months[t] = {"end": [str(p) for p in mo.index], "v": [five(v) if v > 0 else None for v in mo]}
    site = DATA / "site"
    mine = [r[0] for r in json.loads((site / "index.json").read_text())["list"]]
    pools = {k: np.sort([out[t][k] for t in mine if t in out and out[t][k] is not None]) for k in UP}
    n = 0
    for t in mine:
        p = site / f"{t}.json"
        c = json.loads(p.read_text())
        m = out.get(t)
        c["liq"] = m and {**{k: five(v) for k, v in m.items()}, "pr": {k: rank(m[k], pools[k], up) for k, up in UP.items()}, "months": months[t]}
        p.write_text(json.dumps(c, separators=(",", ":"), allow_nan=False))
        n += m is not None
    print(f"liquidity for {n} of {len(mine)} companies")


if __name__ == "__main__":
    main()
