"""Which US mutual funds and ETFs hold each company, from the SEC's Form N-PORT files (stockapp/nport.py), added to each
company's page data after build_stock_pages.py.

    python scripts/build_holders.py      # adds "own" to each data/derived/stock-lookup/site/<ticker>.json, and "held" to its index.json

"own" is {q, date, funds, value, shares, top5, top10, pct, top}:
    q, date        the quarter the filings came out in ("2026 Q3") and the latest report date among the funds shown
    funds          how many US mutual funds and ETFs reported holding the company's shares
    value          what they reported the holding was worth, in US dollars (the N-PORT CURRENCY_VALUE column)
    shares         total shares they reported, only when every fund reported shares (UNIT NS); null otherwise
    top5, top10    share (0 to 1) of that value held by the 5 and 10 largest holders
    pct            estimated share (0 to 1) of the company's shares outstanding those funds reported, using basic shares from
                   its latest accounts; null when any fund didn't report shares, or for ADRs, Canadian shares, preferreds and
                   companies with more than one common share class (where a fund share count and a basic share count may not
                   describe the same shares), and when the total is above the reported shares outstanding
    top            up to 20 largest holders by value, each [name, value, shares or null]: shares only when every row the fund
                   reported was in shares (UNIT NS), never for principal or other units
A company no fund reports holding gets "own": null. Without a stored N-PORT zip the build says so and adds nothing; a zip that
can't be read (not a zip, missing holding table, broken columns) prints a warning and leaves the company files as they are.
index.json "held": the companies worth over $300M with the most value held by funds: [ticker, funds, value], by value.
"""
import json
import pathlib
import sys
import zipfile

import numpy as np
import pandas as pd
import pyarrow as pa

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import stockapp  # noqa: E402
from stockapp import fundholders, nport  # noqa: E402

DATA = stockapp.DERIVED / "stock-lookup"
BIG = 300e6


def five(v):
    return None if v is None or not np.isfinite(v) else float(f"{v:.5g}")


def count(v):
    """Share counts kept near enough to exact for the table, without float noise."""
    return None if v is None or not np.isfinite(v) else float(round(v, 2))


def listed_tickers(listed: list[str], alias: dict[str, str]) -> pd.DataFrame:
    """TICKERS rows for the site's companies and their other share-class tickers (alias), tagged with the site ticker they belong to."""
    t = pd.read_parquet(DATA / "tickers.parquet", columns=["table", "isdelisted", "ticker", "name", "cusips", "secfilings"])
    t = t[(t.table == "stocks") & (t.isdelisted == "N") & t.ticker.notna()].drop_duplicates("ticker").copy()
    t["cik"] = t.secfilings.fillna("").str.extract(r"CIK=0*(\d+)")[0]
    by = t.dropna(subset=["cik"]).set_index("ticker")
    site, out = set(listed), []
    pairs = [(k, k) for k in listed if k in by.index]
    pairs += [(a, b) for a, b in alias.items() if b in site and a not in site and a in by.index]
    for src, dst in pairs:
        r = by.loc[src]
        out.append({"cik": str(r["cik"]), "ticker": dst, "name": r["name"], "cusips": r["cusips"]})
    return pd.DataFrame(out, columns=["cik", "ticker", "name", "cusips"])


def share_pct(o: dict | None, c: dict, multiclass: set[str]) -> float | None:
    """Estimated share of shares outstanding reported by funds, only where the two counts describe the same single class."""
    if not o or o.get("shares") is None:
        return None
    try:
        held = float(o["shares"])
        out = float((c.get("x") or {}).get("shares"))
    except (TypeError, ValueError):
        return None
    kind = str(c.get("kind") or "").strip()
    if not np.isfinite(held) or not np.isfinite(out) or out <= 0:
        return None
    if kind != "Domestic Common Stock" or c.get("t") in multiclass:
        return None
    ratio = held / out
    return ratio if 0 <= ratio <= 1 else None


def main() -> None:
    z = nport.holdings()
    if z is None:
        print("no N-PORT data stored: fund holders left out")
        return
    site = DATA / "site"
    ix = json.loads((site / "index.json").read_text())
    listed = [r[0] for r in ix["list"]]
    t = listed_tickers(listed, ix.get("alias") or {})
    warn = lambda message: print(f"warning: {message}", flush=True)
    try:
        own = fundholders.by_company(z, t, warn=warn) if len(t) else {}
    except (stockapp.Empty, zipfile.BadZipFile, OSError, EOFError, pa.ArrowException) as e:
        print(f"warning: N-PORT data {z.name} couldn't be read ({e}): fund holders left out", flush=True)
        return
    alias = ix.get("alias") or {}
    listed_set = set(listed)
    multiclass = {v for v in alias.values() if v in listed_set}
    held = []
    for k, _, _, cap in ix["list"]:
        p = site / f"{k}.json"
        c = json.loads(p.read_text())
        o = own.get(k)
        if o:
            pct = share_pct(o, c, multiclass)
            o = {"q": o.get("q"), "date": o.get("date"), "funds": int(o["funds"]), "value": five(o["value"]),
                 "shares": count(o.get("shares")), "top5": five(o.get("top5")), "top10": five(o.get("top10")),
                 "pct": five(pct), "top": [[n, five(v), count(sh)] for n, v, sh in o["top"]]}
        c["own"] = o
        p.write_text(json.dumps(c, separators=(",", ":"), allow_nan=False))
        if o and (cap or 0) >= BIG:
            held.append([k, int(o["funds"]), five(o["value"])])
    ix["held"] = sorted(held, key=lambda r: -(r[2] or 0))[:60]
    (site / "index.json").write_text(json.dumps(ix, separators=(",", ":"), allow_nan=False))
    print(f"fund holders for {len(own)} of {len(listed)} companies from {z.name}")


if __name__ == "__main__":
    main()
