"""Dark pools and off-exchange trading, from FINRA and the daily bars, added to each company's page data after
build_stock_pages.py.

    python scripts/build_dark.py      # adds "dark" to each data/derived/stock-lookup/site/<ticker>.json, and "dark" and
                                      # "dark_market" to its index.json

FINRA's daily short sale volume file reports every trade reported to its Trade Reporting Facilities (TRFs), ADF and ORF: the
off-exchange market, where dark pools, wholesalers and other venues report. Its TotalVolume is all shares traded off-exchange;
its ShortVolume is the short sales among them. Against the day's total share volume from the daily bars, their ratio is the share
of trading that happened off-exchange. FINRA does not separate dark pools from wholesalers' internalised orders in these files,
so this is the whole off-exchange market, not only dark pools; it is the usual public measure of dark-pool activity.

"dark" is {at, r20, r63, chg, sr20, med, pr, hist: {d, v}}:
    at, r20, r63   the newest day with FINRA data, and the off-exchange share of trading over the last 20 and 63 trading days
    chg            the last 20-day share less the 20 days before it, as a fraction of trading (positive means more off-exchange)
    sr20           short sales as a share of off-exchange trading over the last 20 trading days
    med            the middle day's off-exchange share over the last year
    pr             where r20 stands among the site's companies, 1 to 99, higher meaning a larger off-exchange share
    hist           each of the last 60 trading days: date and off-exchange share of that day's trading
index.json "dark": the companies worth over $300M with the largest off-exchange share over the last 20 days:
    [ticker, r20, r63, chg, sr20]
index.json "dark_market": the whole site's last 20 days: {at, r20, r63, chg, sr20}.
"""
import json
import pathlib
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import stockapp  # noqa: E402
from stockapp import finra  # noqa: E402

DATA = stockapp.DERIVED / "stock-lookup"
BIG = 300e6


def five(v):
    return None if v is None or not np.isfinite(v) else float(f"{v:.5g}")


def rank(v, pool: np.ndarray) -> int | None:
    if v is None or not len(pool):
        return None
    share = (np.searchsorted(pool, v, "left") + np.searchsorted(pool, v, "right")) / 2 / len(pool)
    return min(99, max(1, round(100 * share)))


def measure(g: pd.DataFrame, last: pd.Timestamp) -> dict | None:
    """One stock's off-exchange share, from rows of date, off (FINRA total), short (FINRA short) and vol (all trading)."""
    g = g.dropna(subset=["date", "off", "vol"]).copy()
    g = g[(g.date <= last + pd.Timedelta(days=1)) & (g.vol > 0) & (g.off >= 0)].sort_values("date")
    if len(g) < 5:
        return None
    newest = g.date.iloc[-1]
    if newest < last - pd.Timedelta(days=45):
        return None
    g["share"] = (g.off / g.vol).clip(upper=1)
    g["ss"] = (g.short / g.off.where(g.off > 0)).fillna(0).clip(0, 1)

    def avg(w):
        return float(w.off.clip(upper=w.vol).sum() / w.vol.sum()) if w.vol.sum() > 0 else None

    tail20, tail63 = g.tail(20), g.tail(63)
    r20, r63 = avg(tail20), avg(tail63)
    before = g.iloc[max(0, len(g) - 40):max(0, len(g) - 20)]
    rprev = avg(before) if len(before) else None
    chg = r20 - rprev if r20 is not None and rprev is not None else None
    sr20 = float(tail20.short.sum() / tail20.off.sum()) if tail20.off.sum() > 0 else None
    year = g[g.date >= g.date.max() - pd.DateOffset(years=1)]
    med = float(year.share.median()) if len(year) else None
    h = g.tail(60)
    return {"at": f"{newest:%Y-%m-%d}", "r20": five(r20), "r63": five(r63), "chg": five(chg) if chg is not None else None,
            "sr20": five(sr20), "med": five(med), "hist": {"d": [f"{d:%Y-%m-%d}" for d in h.date], "v": [five(v) for v in h.share]}}


def align(sv: pd.DataFrame, bars: pd.DataFrame, listed: list[str]) -> tuple[pd.DataFrame, dict[str, str]]:
    """FINRA's off-exchange rows joined to daily volume, only for the site's tickers."""
    keys = {finra.key(t): t for t in listed}
    out = sv.copy()
    out["ticker"] = out.key.map(keys)
    out = out.dropna(subset=["ticker", "date", "total", "short"])
    b = bars.rename(columns={"volume": "vol"}).copy()
    b["date"] = pd.to_datetime(b.date)
    b = b.dropna(subset=["ticker", "date", "vol"])
    return out.merge(b[["ticker", "date", "vol"]], on=["ticker", "date"], how="inner").rename(columns={"total": "off"}), keys


def market_of(df: pd.DataFrame) -> pd.DataFrame:
    """All companies together, by day: off-exchange and all volume summed, then the share is their ratio."""
    return df.groupby("date", as_index=False)[["off", "short", "vol"]].sum()


def main() -> None:
    site = DATA / "site"
    ix = json.loads((site / "index.json").read_text())
    last = pd.Timestamp(ix["prices"])
    sv = finra.volume()
    if sv.empty:
        print("no FINRA daily volume stored: dark pool figures left out")
        return
    listed = [r[0] for r in ix["list"]]
    since = last - pd.Timedelta(days=300)
    bars = pd.read_parquet(DATA / "bars.parquet", columns=["ticker", "date", "volume"], filters=[("date", ">=", (since - pd.Timedelta(days=5)).strftime("%Y-%m-%d"))])
    df, _ = align(sv, bars, listed)
    out = {}
    for t, g in df.groupby("ticker", sort=False):
        m = measure(g, last)
        if m:
            out[t] = m
    if not out:
        print("no recent off-exchange data matched the daily bars: dark pool figures left out")
        return
    pool = np.sort([m["r20"] for m in out.values() if m["r20"] is not None])
    for m in out.values():
        m["pr"] = rank(m["r20"], pool)
    caps = {t: c for t, _, _, c in ix["list"]}
    for t in listed:
        p = site / f"{t}.json"
        c = json.loads(p.read_text())
        c["dark"] = out.get(t)
        p.write_text(json.dumps(c, separators=(",", ":"), allow_nan=False))
    market = measure(market_of(df), last)
    ix["dark_market"] = {k: market[k] for k in ("at", "r20", "r63", "chg", "sr20")} if market else None
    big = [(t, m) for t, m in out.items() if (caps.get(t) or 0) >= BIG and m["r20"] is not None]
    ix["dark"] = [[t, m["r20"], m["r63"], m["chg"], m["sr20"]] for t, m in sorted(big, key=lambda r: -r[1]["r20"])[:60]]
    (site / "index.json").write_text(json.dumps(ix, separators=(",", ":"), allow_nan=False))
    print(f"dark pool (off-exchange) figures for {len(out)} of {len(listed)} companies, to {max(m['at'] for m in out.values())}; "
          f"market off-exchange share {ix['dark_market']['r20'] if ix['dark_market'] else None}")


if __name__ == "__main__":
    main()
