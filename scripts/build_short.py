"""Short selling from FINRA (stockapp/finra.py), added to each company's page data, after build_stock_pages.py.

    python scripts/build_short.py      # adds "short" to each data/derived/stock-lookup/site/<ticker>.json, and "shorted" to its index.json

"short" is {date, shares, pct, cover, chg, pr, hist, vol}:
    date, shares   the newest short interest: shares sold short and not yet bought back, as brokers reported them for that settlement date
    pct            those shares as a share of all shares outstanding (market value / price), null for ADRs, whose ADR count we don't have
    cover          FINRA's days to cover: the shares short over the average shares traded a day
    chg            the change in shares short since the settlement before, as a fraction
    pr             where pct stands among the site's companies, 1 to 99, higher meaning more shorted
    hist           {d, v}: each settlement's shares short, the last two years
    vol            {r20, r63, med, months}: the share of the shares traded on the venues that report to FINRA that were short sales, over the last
                   20 and 63 trading days and the median day of the last year, and each month's for two years. Market makers' short sales are
                   most of it, so it runs near half for most stocks; it is not short interest.
index.json "shorted": the most shorted companies worth over $300M: [ticker, pct, cover, chg], by pct.
A company FINRA has no figure for in the last 45 days gets no "short".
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


def interest(si: pd.DataFrame, shares: float | None, newest: pd.Timestamp) -> dict | None:
    """One company's settlements, oldest first, as its "short" figures."""
    if si.empty or si.date.iloc[-1] < newest - pd.Timedelta(days=45):
        return None
    last, prev = si.iloc[-1], si.iloc[-2] if len(si) > 1 else None
    h = si[si.date > last.date - pd.DateOffset(years=2)]
    return {"date": f"{last.date:%Y-%m-%d}", "shares": five(float(last.short)),
            "pct": five(last.short / shares) if shares else None, "cover": five(float(last.cover)),
            "chg": five(last.short / prev.short - 1) if prev is not None and prev.short > 0 else None,
            "hist": {"d": [f"{d:%Y-%m-%d}" for d in h.date], "v": [five(float(v)) for v in h.short]}}


def volume(sv: pd.DataFrame) -> dict | None:
    """One company's days, oldest first: the short share of its volume on the venues reporting to FINRA."""
    sv = sv[sv.total > 0]
    if len(sv) < 20:
        return None
    r = sv.short / sv.total
    mo = sv.groupby(sv.date.dt.to_period("M"))[["short", "total"]].sum().iloc[-24:]
    year = r[sv.date > sv.date.iloc[-1] - pd.DateOffset(years=1)]
    return {"r20": five(sv.short.iloc[-20:].sum() / sv.total.iloc[-20:].sum()), "r63": five(sv.short.iloc[-63:].sum() / sv.total.iloc[-63:].sum()),
            "med": five(float(year.median())), "months": {"end": [str(p) for p in mo.index], "r": [five(v) for v in mo.short / mo.total]}}


def main() -> None:
    si, sv = finra.interest(), finra.volume()
    if si.empty and sv.empty:
        print("no FINRA files stored: short selling left out")
        return
    newest = si.date.max() if len(si) else None
    si_by, sv_by = dict(tuple(si.groupby("key", sort=False))), dict(tuple(sv.groupby("key", sort=False)))
    site = DATA / "site"
    ix = json.loads((site / "index.json").read_text())
    out, caps = {}, {}
    for t, *_ in ix["list"]:
        c = json.loads((site / f"{t}.json").read_text())
        k = finra.key(t)
        shares = c["cap"] / c["close"] if c.get("cap") and c.get("close") and "ADR" not in (c.get("kind") or "") else None
        s = interest(si_by[k], shares, newest) if k in si_by and newest is not None else None
        v = volume(sv_by[k]) if k in sv_by else None
        if s or v:
            out[t] = {**(s or {}), "vol": v}
        caps[t] = c.get("cap")
    pool = np.sort([s["pct"] for s in out.values() if s.get("pct") is not None])
    for t, s in out.items():
        if "date" in s:
            s["pr"] = rank(s["pct"], pool)
    for t, *_ in ix["list"]:
        p = site / f"{t}.json"
        c = json.loads(p.read_text())
        c["short"] = out.get(t)
        p.write_text(json.dumps(c, separators=(",", ":"), allow_nan=False))
    big = [(t, s) for t, s in out.items() if s.get("pct") is not None and (caps.get(t) or 0) >= BIG]
    ix["shorted"] = [[t, s["pct"], s["cover"], s["chg"]] for t, s in sorted(big, key=lambda r: -r[1]["pct"])[:60]]
    (site / "index.json").write_text(json.dumps(ix, separators=(",", ":"), allow_nan=False))
    print(f"short interest for {sum('date' in s for s in out.values())} and short volume for {sum(bool(s['vol']) for s in out.values())} "
          f"of {len(ix['list'])} companies, settled {newest:%Y-%m-%d}")


if __name__ == "__main__":
    main()
