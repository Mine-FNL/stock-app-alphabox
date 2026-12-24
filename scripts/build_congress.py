"""Congressional share trading (stockapp/congress.py) added to each company's page data and to the home's feeds, after
build_stock_pages.py.

    python scripts/build_congress.py      # adds "cong" to each data/derived/stock-lookup/site/<ticker>.json, and "congress"
                                          # and "congress_buys" to its index.json

"cong" is {at, y: last 12 months {bought, sold, buys, sells, buyers, sellers}, m: the last 24 months {end, bought, sold},
rows: the last 25 purchases and sales, one per reported line: [trade date, member, chamber, owner, action, low, high, filed,
filing link]}. Dollars are the middle of the disclosed range, a rough guide only: the law asks members to report a band such as
$1,001 to $15,000, not the exact amount. "at" is the newest public disclosure date.
index.json "congress": the last 30 days' disclosed trades at companies worth over $300M, newest first:
    [filed, traded, ticker, member, chamber, owner, action, low, high, filing link]
index.json "congress_buys": purchases over the same 30 days, by company: [ticker, buyers, dollars, last trade day].
"""
import json
import pathlib
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import stockapp  # noqa: E402
from stockapp import congress, finra  # noqa: E402

DATA = stockapp.DERIVED / "stock-lookup"
BIG = 300e6
ACTION = {"purchase": "B", "sale": "S"}
OWNER = {"self": "Self", "spouse": "Spouse", "joint": "Joint", "dependent_child": "Child", "not_indicated": ""}
CHAMBER = {"house": "House", "senate": "Senate"}


def five(v):
    return None if v is None or not np.isfinite(v) else float(f"{v:.5g}")


def mid(low, high) -> float | None:
    """The middle of a disclosed amount band, or whichever end is reported; None when neither is."""
    if low is not None and np.isfinite(low) and high is not None and np.isfinite(high):
        return float((low + high) / 2)
    if low is not None and np.isfinite(low):
        return float(low)
    if high is not None and np.isfinite(high):
        return float(high)
    return None


def action(code) -> str | None:
    return ACTION.get(str(code or "").lower())


def row_of(r) -> list:
    low = None if pd.isna(r.amountLow) else float(r.amountLow)
    high = None if pd.isna(r.amountHigh) else float(r.amountHigh)
    return [f"{r.transactionDate:%Y-%m-%d}", r.displayName, CHAMBER.get(r.chamber, r.chamber.title()), OWNER.get(r.owner, r.owner),
            action(r.action), five(low), five(high), f"{r.filed:%Y-%m-%d}", r.sourceUrl or None]


def summary(t: pd.DataFrame, last: pd.Timestamp) -> dict | None:
    """One company's congressional purchases and sales over the last two years."""
    m = t[t.action.isin(["purchase", "sale"]) & (t.transactionDate > last - pd.DateOffset(years=2))].copy()
    if m.empty:
        return None
    m["dollars"] = [mid(a, b) for a, b in zip(m.amountLow, m.amountHigh)]
    y = m[m.transactionDate >= last - pd.DateOffset(years=1)]
    buy, sell = y[y.action == "purchase"], y[y.action == "sale"]
    bought, sold = buy.dollars.dropna().sum(), sell.dollars.dropna().sum()
    month = m.assign(p=m.transactionDate.dt.to_period("M")).groupby(["p", "action"]).dollars.sum().unstack(fill_value=0)
    month = month.reindex(pd.period_range((last - pd.DateOffset(months=23)).to_period("M"), last.to_period("M")), fill_value=0)
    rows = m.sort_values(["transactionDate", "filed"], ascending=False).head(25)
    return {"at": f"{last:%Y-%m-%d}",
            "y": {"bought": five(bought), "sold": five(sold), "buys": int((y.action == "purchase").sum()), "sells": int((y.action == "sale").sum()),
                  "buyers": int(buy.memberId.nunique()), "sellers": int(sell.memberId.nunique())},
            "m": {"end": [str(p) for p in month.index], "bought": [five(v) for v in month.get("purchase", 0 * month.iloc[:, 0])],
                  "sold": [five(v) for v in month.get("sale", 0 * month.iloc[:, 0])]},
            "rows": [row_of(r) for r in rows.itertuples()]}


def feed(df: pd.DataFrame, ticker_of, cap_of, last: pd.Timestamp) -> tuple[list, list]:
    """The home's latest trades and biggest buys over the last 30 days, at companies worth over $300M."""
    since = last - pd.Timedelta(days=30)
    recent = df[df.filed >= since].copy()
    recent["site"] = [ticker_of(x) for x in recent.ticker]
    recent["cap"] = [cap_of(t) for t in recent.site]
    recent = recent.dropna(subset=["site"])
    recent = recent[recent.cap.fillna(0) >= BIG]
    latest = []
    for r in recent.sort_values(["filed", "transactionDate"], ascending=False).itertuples():
        a = action(r.action)
        if not a:
            continue
        low = None if pd.isna(r.amountLow) else float(r.amountLow)
        high = None if pd.isna(r.amountHigh) else float(r.amountHigh)
        latest.append([f"{r.filed:%Y-%m-%d}", f"{r.transactionDate:%Y-%m-%d}", r.site, r.displayName, CHAMBER.get(r.chamber, r.chamber.title()),
                       OWNER.get(r.owner, r.owner), a, five(low), five(high), r.sourceUrl or None])
        if len(latest) >= 60:
            break
    buys = recent[recent.action == "purchase"].copy()
    buys["dollars"] = [mid(a, b) for a, b in zip(buys.amountLow, buys.amountHigh)]
    out = []
    for t, g in buys.groupby("site"):
        out.append([t, int(g.memberId.nunique()), five(g.dollars.dropna().sum()), f"{g.transactionDate.max():%Y-%m-%d}"])
    out.sort(key=lambda r: -(r[2] or 0))
    return latest, out[:40]


def main() -> None:
    df = congress.events()
    site = DATA / "site"
    ix = json.loads((site / "index.json").read_text())
    if df.empty:
        print("no congressional trades stored: nothing added")
        for t, *_ in ix["list"]:
            p = site / f"{t}.json"
            c = json.loads(p.read_text())
            c["cong"] = None
            p.write_text(json.dumps(c, separators=(",", ":"), allow_nan=False))
        ix["congress"], ix["congress_buys"] = [], []
        (site / "index.json").write_text(json.dumps(ix, separators=(",", ":"), allow_nan=False))
        return
    last = df.filed.max()
    cap = {t: c for t, _, _, c in ix["list"]}
    alias = ix.get("alias") or {}
    keys = {finra.key(t): t for t, *_ in ix["list"]}

    def ticker_of(raw) -> str | None:
        u = str(raw or "").strip().upper()
        if not u:
            return None
        u = alias.get(u, u)
        return keys.get(finra.key(u))

    df["site"] = [ticker_of(x) for x in df.ticker]
    site_df = df.dropna(subset=["site"])
    by = dict(tuple(site_df.groupby("site", sort=False)))
    n, flow = 0, []
    for t, _, _, c0 in ix["list"]:
        p = site / f"{t}.json"
        c = json.loads(p.read_text())
        c["cong"] = s = summary(by[t], last) if t in by else None
        p.write_text(json.dumps(c, separators=(",", ":"), allow_nan=False))
        n += s is not None
    latest, buys = feed(df, ticker_of, lambda t: cap.get(t) if t else None, last)
    ix["congress"], ix["congress_buys"] = latest, buys
    (site / "index.json").write_text(json.dumps(ix, separators=(",", ":"), allow_nan=False))
    print(f"congressional trading for {n} of {len(ix['list'])} companies, from {len(df):,} disclosed trades; "
          f"{len(latest)} latest and {len(buys)} companies bought in the last 30 days to {last:%Y-%m-%d}")


if __name__ == "__main__":
    main()
