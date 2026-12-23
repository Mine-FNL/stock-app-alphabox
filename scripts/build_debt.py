"""Bonds, debt filings and other share classes behind each company, for the Debt screen of a company's page (web/debt.js).

    python scripts/build_debt.py        # after build_stock_pages.py; writes data/derived/stock-lookup/site/debt/<first character>.json

The bonds come from the SEC (bonds.parquet, scripts/extract.py bonds; stockapp/bonds.py says how). The rest is Sharadar's: every 8-K since late 2016 that reports financing (EVENTS), the company's other listed securities
(TICKERS and SEP, matched by the SEC's company number, so STRC is found from MSTR), and debt by quarter as first reported (SF1).
An event says that a filing happened and what type it was, not its terms.
Files are grouped by first letter, since the website may hold only 20,000 files.
"""
import json
import pathlib
import re
import shutil

import numpy as np
import pandas as pd

import build_stock_pages as pages
from build_stock_pages import DATA
from stockapp import bonds  # noqa: E402  (build_stock_pages puts the repo on the path)

FINANCING = {"13", "23", "24", "32", "33"}      # 8-K items 1.03, 2.03, 2.04, 3.02 and 3.03
KEPT = FINANCING | {"53"}                       # 5.03, a charter change, only matters beside one of those
QUARTERS = 20
SENIOR = "Preferred or listed note"
LINES = ("debt", "debtc", "ncfdebt", "ncfcommon", "prefdivis")


def financing(ev: pd.DataFrame) -> dict[str, list]:
    """ticker -> [[date, [codes]], ...], newest first: the 8-Ks that report financing, with only the codes that bear on it."""
    out = {}
    for t, d, c in zip(ev.ticker, ev.date, ev.eventcodes):
        codes = [x for x in dict.fromkeys(str(c).split("|")) if x in KEPT]
        if FINANCING & set(codes):
            out.setdefault(t, []).append([str(d)[:10], sorted(codes)])
    return {t: sorted(rows, reverse=True) for t, rows in out.items()}


def number(url) -> str | None:
    """The SEC's company number in a Sharadar filings link."""
    m = re.search(r"CIK=0*(\d+)", str(url))
    return m[1] if m else None


def paid(p: pd.DataFrame) -> float:
    """Cash paid on one share over these days, worked back from the dividend-adjusted price: on a payment day the two prices' ratio steps up."""
    ratio = (p.closeadj / p.close).to_numpy()
    step = 1 - ratio[:-1] / ratio[1:]
    return float(sum(s * c for s, c in zip(step, p.close.to_numpy()[:-1]) if s > 5e-4))         # smaller steps are rounding


def kind(category: str) -> str:
    """What a listed share is, in a few words, from Sharadar's category."""
    c = category or ""         # its Preferred also holds notes that trade on an exchange, such as Ford's F-PB
    return SENIOR if "Preferred" in c else "Common, main class" if "Primary Class" in c else "Common, another class" if "Secondary Class" in c else "Common"


def shares(t: pd.DataFrame, px: pd.DataFrame) -> dict[str, list]:
    """SEC company number -> every share it has listed, common first: last price, lowest in a year and what it paid in that year."""
    last, out = px.date.max(), {}
    by = {k: g.sort_values("date") for k, g in px.groupby("ticker")}
    for r in t.itertuples():
        g, n = by.get(r.ticker), number(r.secfilings)
        if g is None or n is None or (last - g.date.iloc[-1]).days > 10:
            continue
        ago = last - pd.DateOffset(years=1)
        year = g[g.date >= ago]
        out.setdefault(n, []).append({"t": r.ticker, "kind": kind(r.category), "px": float(g.close.iloc[-1]), "low": float(year.close.min()),
                                      "paid": paid(year) if g.date.iloc[0] <= ago else None, "since": r.firstpricedate})
    return {n: sorted(v, key=lambda x: (x["kind"] == SENIOR, x["t"])) for n, v in out.items() if len(v) > 1}


def quarters(f: pd.DataFrame) -> dict[str, dict]:
    """ticker -> its debt lines by quarter, as first reported, oldest first."""
    f = f.sort_values(["ticker", "reportperiod", "date"]).drop_duplicates(["ticker", "reportperiod"], keep="last")
    return {t: {"end": [str(x)[:10] for x in g.reportperiod], **{k: g[k].tolist() for k in LINES}} for t, g in f.groupby("ticker") for g in [g.tail(QUARTERS)]}


def owed(b: pd.DataFrame, name: str, stock: pd.DataFrame | None, today: pd.Timestamp) -> list[dict]:
    """A company's bonds not yet due, soonest first, for the page. stock: its daily close (adjusted for splits) and closeunadj, by date."""
    out = []
    for r in b[b.due.fillna(pd.Timestamp("2262-01-01")).ge(today) & b.year.ge(today.year)].sort_values(["year", "due"]).itertuples():
        convert = None
        if r.conv and r.cur == "USD" and stock is not None and isinstance(r.ratios, (list, np.ndarray)) and pd.notna(r.month):
            then = stock[stock.index <= r.month]
            if len(then):
                now, was = then.close.iloc[-1], then.closeunadj.iloc[-1]
                p = bonds.conversion(list(r.ratios), r.px, was)
                convert = p * now / was if p else None                     # in today's shares, if the stock has split since
        out.append({"by": r.issuer if isinstance(r.issuer, str) and bonds.core(r.issuer) != bonds.core(name) else None, "cur": r.cur, "c": r.coupon, "f": r.type in ("Floating", "Variable"), "due": str(r.due)[:10] if pd.notna(r.due) else None,
                    "y": int(r.year), "conv": bool(r.conv), "cp": convert, "px": r.px, "asof": str(r.month)[:10] if pd.notna(r.month) else None, "held": r.held_usd, "sold": r.sold, "usd": r.sold * r.fx if pd.notna(r.sold) else None,
                    "filed": str(r.filed)[:10] if pd.notna(r.filed) else None, "path": r.path if isinstance(r.path, str) else None, "bad": bool(r.default)})
    return out


def main() -> None:
    listed = [r[0] for r in json.loads((DATA / "site/index.json").read_text())["list"]]
    t = pd.read_parquet(pages.TICKERS)
    t = t[(t.table == "stocks") & (t.isdelisted == "N") & t.ticker.notna()].drop_duplicates("ticker")
    ev = financing(pd.read_parquet(pages.EVENTS))
    n = t.secfilings.map(number)
    several = t[n.notna() & n.duplicated(keep=False)]             # companies with more than one listed share
    px = pd.read_parquet(DATA / "sep.parquet", columns=["ticker", "date", "close", "closeadj"], filters=[("ticker", "in", several.ticker.tolist())]).dropna()
    px["date"] = pd.to_datetime(px["date"])
    listed_shares, numbers = shares(several, px), dict(zip(t.ticker, n))
    q = quarters(pd.read_parquet(DATA / "sf1.parquet", columns=["ticker", "date", "reportperiod", *LINES], filters=[("dimension", "=", "ARQ")]))
    has = (DATA / "bonds.parquet").is_file()
    every = pd.read_parquet(DATA / "bonds.parquet") if has else pd.DataFrame({"cik": [], "conv": []})
    issued = dict(list(every.groupby("cik")))
    names = dict(zip(t.ticker, t.name))
    today = px.date.max()
    stocks = [k for k in listed if numbers.get(k) in set(every[every.conv].cik)] if has else []
    bars = pd.read_parquet(DATA / "bars.parquet", columns=["ticker", "date", "close", "closeunadj"], filters=[("ticker", "in", stocks), ("date", ">=", str(today - pd.DateOffset(years=1))[:10])]).dropna() if stocks else None
    prices = {k: g.assign(date=pd.to_datetime(g.date)).set_index("date").sort_index()[["close", "closeunadj"]].astype(float) for k, g in bars.groupby("ticker")} if stocks else {}
    files = {}
    for k in listed:
        files.setdefault(k[0], {})[k] = {"cik": numbers.get(k), "events": ev.get(k, []), "shares": [s for s in listed_shares.get(numbers.get(k), []) if s["t"] != k], "q": q.get(k),
                                         "bonds": owed(issued[numbers[k]], names[k], prices.get(k), today) if numbers.get(k) in issued else [] if has else None}
    new = DATA / "site/debt.new"
    shutil.rmtree(new, ignore_errors=True)
    new.mkdir()
    for a, x in files.items():
        (new / f"{a}.json").write_text(json.dumps(pages.clean(x), separators=(",", ":"), allow_nan=False))
    shutil.rmtree(DATA / "site/debt", ignore_errors=True)
    new.rename(DATA / "site/debt")
    print(f"{len(listed)} companies in {len(files)} files; {sum(bool(ev.get(k)) for k in listed)} with financing filings, {sum(numbers.get(k) in listed_shares for k in listed)} with other listed shares, {sum(bool(x["bonds"]) for f in files.values() for x in f.values())} with bonds")


if __name__ == "__main__":
    main()
