"""Insider trading (Form 4, stockapp/form4.py) added to each company's page data, after build_stock_pages.py.

    python scripts/build_insiders.py      # adds "ins" to each data/derived/stock-lookup/site/<ticker>.json, and "insiders" to its index.json

Only buying and selling in the market counts (codes P and S): awards, option exercises, shares withheld for tax and gifts say little
about what insiders think. "ins": {y: the last 12 months {bought, sold, buyers, sellers, planned: the share of the dollars sold under a
10b5-1 plan set up in advance (null when the forms don't say)}, cluster: the last day three or more insiders had bought within 30 days
(last 12 months), months: dollars bought and sold each of the last 24 months, rows: the last 25 trades, one per form and kind:
[date, who, role, code, shares, price, dollars, shares held after, under a plan, link]}. Null when no trades are on file.
index.json "insiders": the last 30 days' buying at companies worth over $300M, by company: [ticker, buyers, dollars, last day, cluster].
"""
import json
import pathlib
import re
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import stockapp  # noqa: E402
from stockapp import form4  # noqa: E402
from stockapp.nport import ARCHIVE  # noqa: E402

DATA = stockapp.DERIVED / "stock-lookup"
FIRM = re.compile(r"\b(inc|llc|l\.?p|lp|fund|trust|corp|corporation|capital|holdings?|partners|group|ltd|limited|co|management|advisors|plc|sa|ag|nv)\b\.?", re.I)


def person(name) -> str:
    """Form 4 writes people as LAST FIRST MIDDLE: as First Middle Last; a firm's name stays as it is."""
    s = re.sub(r"\s+", " ", str(name or "")).strip()
    if not s:
        return "–"
    parts = s.split(" ")
    if not FIRM.search(s) and len(parts) > 1:
        parts = parts[1:] + parts[:1]
    out = " ".join(parts)
    return out.title() if out.isupper() else out


def cluster(buys: pd.DataFrame, n: int = 3, days: int = 30) -> str | None:
    """The last day on which at least n different people had bought within the `days` before it."""
    b = buys.sort_values("date")
    hit = None
    for d in b.date.unique():
        w = b[(b.date <= d) & (b.date > d - pd.Timedelta(days=days))]
        if w.owner_cik.nunique() >= n:
            hit = d
    return f"{hit:%Y-%m-%d}" if hit is not None else None


def five(v):
    return None if v is None or not np.isfinite(v) else float(f"{v:.5g}")


def summary(t: pd.DataFrame, last: pd.Timestamp) -> dict | None:
    m = t[t.code.isin(["P", "S"]) & (t.date > last - pd.DateOffset(years=2))].copy()
    if m.empty:
        return None
    m["dollars"] = m.shares * m.price.where(m.price > 0)
    y = m[m.date > last - pd.DateOffset(years=1)]
    buy, sell = y[y.code == "P"], y[y.code == "S"]
    plan = sell.dropna(subset=["plan"])
    month = m.groupby([m.date.dt.to_period("M"), "code"]).dollars.sum().unstack(fill_value=0).reindex(pd.period_range(last.to_period("M") - 23, last.to_period("M")), fill_value=0)
    g = m.groupby(["acc", "code"], as_index=False).agg(date=("date", "max"), owner=("owner", "first"), role=("role", "first"), shares=("shares", "sum"),
                                                        dollars=("dollars", "sum"), after=("after", "last"), plan=("plan", "first"), issuer=("issuer", "first"))
    g = g.sort_values(["date", "dollars"], ascending=False).head(25)
    rows = [[f"{r.date:%Y-%m-%d}", person(r.owner), r.role, r.code, five(r.shares), five(r.dollars / r.shares) if r.shares and r.dollars == r.dollars else None, five(r.dollars),
             five(r.after), None if r.plan is None or r.plan != r.plan else bool(r.plan), f"{ARCHIVE}edgar/data/{r.issuer}/{r.acc.replace('-', '')}/{r.acc}-index.htm"] for r in g.itertuples()]
    return {"y": {"bought": five(buy.dollars.sum()), "sold": five(sell.dollars.sum()), "buyers": int(buy.owner_cik.nunique()), "sellers": int(sell.owner_cik.nunique()),
                  "planned": five(plan[plan.plan.astype(bool)].dollars.sum() / plan.dollars.sum()) if plan.dollars.sum() > 0 else None},
            "cluster": cluster(buy), "months": {"end": [str(p) for p in month.index], "bought": [five(v) for v in month.get("P", 0 * month.iloc[:, 0])],
                                               "sold": [five(v) for v in month.get("S", 0 * month.iloc[:, 0])]}, "rows": rows}


def main() -> None:
    site = DATA / "site"
    ix = json.loads((site / "index.json").read_text())
    last = pd.Timestamp(ix["prices"])
    t = form4.trades()
    if t.empty:
        print("no Form 4s stored: nothing added")
        return
    t["date"] = pd.to_datetime(t.date, errors="coerce")
    t = t.dropna(subset=["date"])
    t = t[(t.date <= last + pd.Timedelta(days=7)) & (t.date > last - pd.DateOffset(years=2))]
    by = dict(tuple(t.groupby("issuer")))
    feed, n = [], 0
    for k, _, _, cap in ix["list"]:
        p = site / f"{k}.json"
        c = json.loads(p.read_text())
        cik = (re.search(r"CIK=0*(\d+)", c.get("sec") or "") or [None, None])[1]
        c["ins"] = s = summary(by[cik], last) if cik in by else None
        p.write_text(json.dumps(c, separators=(",", ":"), allow_nan=False))
        n += s is not None
        if s and (cap or 0) >= 3e8:
            b = by[cik][(by[cik].code == "P") & (by[cik].date > last - pd.Timedelta(days=30))]
            dollars = float((b.shares * b.price.where(b.price > 0)).sum())
            if dollars > 0:
                feed.append([k, int(b.owner_cik.nunique()), five(dollars), f"{b.date.max():%Y-%m-%d}", bool(s["cluster"] and s["cluster"] > f"{last - pd.Timedelta(days=30):%Y-%m-%d}")])
    ix["insiders"] = sorted(feed, key=lambda r: -r[2])[:60]
    (site / "index.json").write_text(json.dumps(ix, separators=(",", ":"), allow_nan=False))
    print(f"insider trading for {n} of {len(ix['list'])} companies, from {len(t):,} trades; {len(feed)} companies with buying in the last 30 days")


if __name__ == "__main__":
    main()
