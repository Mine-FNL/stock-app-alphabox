"""Recent IPOs for the IPOs page (web/ipos.html).

    python scripts/build_ipos.py        # after build_stock_pages.py; writes data/derived/stock-lookup/site/ipos.json

A company is listed here when its first daily price is within the past three years and it still has a research sheet
(site/index.json): US-listed common shares, including ordinary IPOs, SPACs, direct listings and companies that moved up from
another market. Companies that have since been delisted or bought out are not in the extracted data.
For each company: the first trading day, its first-day close and open-to-close move, the latest price, the total return (with
dividends) from the first day's close, the latest one-year return (when it has traded a year), latest market value, sector and
industry. Missing figures are null and show as a dash on the page.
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
TICKERS, BARS, SEP = DATA / "tickers.parquet", DATA / "bars.parquet", DATA / "sep.parquet"
OUT = DATA / "site" / "ipos.json"
YEARS = 3


def five(v):
    """A finite float at five significant figures, else None (never NaN or zero-filled)."""
    if v is None or isinstance(v, bool):
        return None
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return float(f"{v:.5g}") if math.isfinite(v) else None


def positive(v) -> float | None:
    v = five(v)
    return v if v is not None and v > 0 else None


def common(category) -> bool:
    """A company's common shares, not preferred stock, warrants, units or notes."""
    c = str(category or "")
    return "Common" in c and "Preferred" not in c


def select(tickers: pd.DataFrame, index: dict) -> tuple[pd.DataFrame, pd.Timestamp, pd.Timestamp, dict]:
    """The recent-listing candidates: stocks, still listed, with a research sheet, first priced in the past three years."""
    last = pd.Timestamp(index["prices"])
    cutoff = last - pd.DateOffset(years=YEARS)
    listed = {r[0]: {"name": r[1], "industry": r[2], "cap": r[3]} for r in index.get("list", [])}
    t = tickers[(tickers["table"] == "stocks") & (tickers["isdelisted"] == "N") & tickers.ticker.isin(listed)].copy()
    if t.empty:
        return t, cutoff, last, listed
    t = t[t.category.map(common)].drop_duplicates("ticker")
    if t.empty:
        return t, cutoff, last, listed
    t["first"] = pd.to_datetime(t["firstpricedate"], errors="coerce")
    t = t[t["first"].notna() & (t["first"] >= cutoff) & (t["first"] <= last)]
    return t, cutoff, last, listed


def build(tickers: pd.DataFrame, bars: pd.DataFrame, sep: pd.DataFrame, index: dict) -> dict:
    """The page's JSON from the extracted tables (already narrowed or not; only the selected tickers' rows are used)."""
    t, cutoff, last, listed = select(tickers, index)
    names = set(t.ticker)
    out = {"prices": f"{last:%Y-%m-%d}", "since": f"{cutoff:%Y-%m-%d}", "rows": []}
    if not names:
        return out
    b = bars[bars.ticker.isin(names)].copy()
    b["date"] = pd.to_datetime(b["date"], errors="coerce")
    b = b.dropna(subset=["date"])
    b = b[b.date <= last].sort_values(["ticker", "date"]).drop_duplicates(["ticker", "date"], keep="last")
    s = sep[sep.ticker.isin(names)].copy()
    s["date"] = pd.to_datetime(s["date"], errors="coerce")
    s = s.dropna(subset=["date"])
    s = s[s.date <= last].sort_values(["ticker", "date"]).drop_duplicates(["ticker", "date"], keep="last")
    S = {k: g.set_index("date").closeadj.dropna().sort_index() for k, g in s.groupby("ticker")}
    B = {k: g.reset_index(drop=True) for k, g in b.groupby("ticker")}
    rows = []
    target = last - pd.DateOffset(years=1)
    for r in t.itertuples():
        g = B.get(r.ticker)
        if g is None or g.empty:
            continue
        d0 = g.date.iloc[0]
        if d0 < cutoff or d0 > last:
            continue
        f0, fz = g.iloc[0], g.iloc[-1]
        close0 = positive(f0.get("close"))
        open0 = positive(f0.get("open"))
        first_close = positive(f0.get("closeunadj"))
        if first_close is None:
            first_close = close0
        px = positive(fz.get("close"))
        day = five(close0 / open0 - 1) if close0 is not None and open0 is not None else None
        # Total return from the first day's close, with dividends (closeadj); if SEP lacks the first day, use the split-adjusted close.
        adj = S.get(r.ticker)
        series = adj if adj is not None and len(adj) >= 2 and adj.index[0] == d0 else g.set_index("date").close.dropna().astype(float).sort_index()
        series = series[series > 0]
        ret = five(series.iloc[-1] / series.iloc[0] - 1) if len(series) >= 2 else None
        y1 = None
        if d0 <= target:
            before = series[series.index <= target]
            if len(before) and (target - before.index[-1]).days <= 10 and len(series):
                y1 = five(series.iloc[-1] / before.iloc[-1] - 1)
        info = listed.get(r.ticker, {})
        rows.append({"t": r.ticker, "name": info.get("name") or getattr(r, "name", None), "sector": getattr(r, "sector", None),
                     "industry": info.get("industry") or getattr(r, "industry", None), "date": f"{d0:%Y-%m-%d}",
                     "first": five(first_close), "day": day, "px": five(px), "ret": ret, "y1": y1,
                     "cap": positive(info.get("cap"))})
    out["rows"] = sorted(rows, key=lambda x: (x["date"], x["t"]), reverse=True)
    return out


def main() -> None:
    index = json.loads((DATA / "site/index.json").read_text())
    tickers = pd.read_parquet(TICKERS, columns=["table", "ticker", "name", "isdelisted", "category", "sector", "industry", "firstpricedate"])
    t, cutoff, last, _ = select(tickers, index)
    names = sorted(t.ticker)
    if names:
        bars = pd.read_parquet(BARS, columns=["ticker", "date", "open", "close", "closeunadj"], filters=[("ticker", "in", names)])
        sep = pd.read_parquet(SEP, columns=["ticker", "date", "closeadj"],
                              filters=[("ticker", "in", names), ("date", ">=", f"{cutoff:%Y-%m-%d}")])
    else:
        bars = pd.DataFrame(columns=["ticker", "date", "open", "close", "closeunadj"])
        sep = pd.DataFrame(columns=["ticker", "date", "closeadj"])
    out = build(tickers, bars, sep, index)
    OUT.write_text(json.dumps(out, separators=(",", ":"), allow_nan=False))
    print(f"ipos: {len(out['rows'])} listings since {out['since']}, prices to {out['prices']}")


if __name__ == "__main__":
    main()
