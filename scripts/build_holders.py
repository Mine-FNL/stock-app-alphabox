"""Which US mutual funds and ETFs hold each company, from the SEC's Form N-PORT files (stockapp/nport.py), added to each
company's page data after build_stock_pages.py.

    python scripts/build_holders.py      # adds "own" to each data/derived/stock-lookup/site/<ticker>.json, and "held" to its index.json

"own" is {q, date, funds, value, top}:
    q, date        the quarter the filings came out in ("2026 Q3") and the latest report date among the funds shown
    funds          how many US mutual funds and ETFs reported holding the company's shares
    value          what they reported the holding was worth, in US dollars (the N-PORT CURRENCY_VALUE column)
    top            up to 20 largest holders by value, each [name, value, shares or null]: shares only when every row the fund
                   reported was in shares (UNIT NS), never for principal or other units
A company no fund reports holding gets "own": null. Without a stored N-PORT zip the build says so and adds nothing.
index.json "held": the companies worth over $300M with the most value held by funds: [ticker, funds, value], by value.
"""
import json
import pathlib
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import stockapp  # noqa: E402
from stockapp import fundholders, nport  # noqa: E402

DATA = stockapp.DERIVED / "stock-lookup"
BIG = 300e6


def five(v):
    return None if v is None or not np.isfinite(v) else float(f"{v:.5g}")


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


def main() -> None:
    z = nport.holdings()
    if z is None:
        print("no N-PORT data stored: fund holders left out")
        return
    site = DATA / "site"
    ix = json.loads((site / "index.json").read_text())
    listed = [r[0] for r in ix["list"]]
    t = listed_tickers(listed, ix.get("alias") or {})
    own = fundholders.by_company(z, t) if len(t) else {}
    held = []
    for k, _, _, cap in ix["list"]:
        p = site / f"{k}.json"
        c = json.loads(p.read_text())
        o = own.get(k)
        if o:
            o = {"q": o.get("q"), "date": o.get("date"), "funds": int(o["funds"]), "value": five(o["value"]),
                 "top": [[n, five(v), five(sh)] for n, v, sh in o["top"]]}
        c["own"] = o
        p.write_text(json.dumps(c, separators=(",", ":"), allow_nan=False))
        if o and (cap or 0) >= BIG:
            held.append([k, int(o["funds"]), five(o["value"])])
    ix["held"] = sorted(held, key=lambda r: -(r[2] or 0))[:60]
    (site / "index.json").write_text(json.dumps(ix, separators=(",", ":"), allow_nan=False))
    print(f"fund holders for {len(own)} of {len(listed)} companies from {z.name}")


if __name__ == "__main__":
    main()
