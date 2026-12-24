"""Institutional holdings from SEC Form 13F (stockapp/thirteenf.py) added to each company's page data, after build_stock_pages.py.

    python scripts/build_13f.py      # adds "inst" to each data/derived/stock-lookup/site/<ticker>.json

"inst" is {date, value, filers, prev, prev_value, prev_filers, top}:
    date, prev     the latest report period and the earlier one the changes use (null when no earlier data set is stored)
    value          the total reported value of long share positions, in dollars
    filers         how many managers reported holding the shares
    prev_value, prev_filers   the same totals a quarter earlier, when stored
    top            the 20 largest filers as [name, value, shares, shares a quarter earlier or null]
Null when no manager reports holding the shares. Without stored 13F files the pages are left without "inst".
"""
import json
import pathlib
import sys

import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import stockapp  # noqa: E402
from stockapp import thirteenf  # noqa: E402

DATA = stockapp.DERIVED / "stock-lookup"


def cusips(t: pd.DataFrame, wanted: set[str]) -> dict[str, str]:
    """CUSIP -> ticker for the site's listed companies from Sharadar's tickers table. A CUSIP given to two tickers is left out."""
    found, clash = {}, set()
    for ticker, cs in zip(t.ticker, t.cusips.fillna("")):
        if ticker not in wanted:
            continue
        for c in str(cs).upper().split():
            if len(c) == 9 and c.isalnum():
                if found.setdefault(c, ticker) != ticker:
                    clash.add(c)
    return {c: k for c, k in found.items() if c not in clash}


def main() -> None:
    site = DATA / "site"
    ix = json.loads((site / "index.json").read_text())
    if not thirteenf.zips():
        print("no 13F data stored: institutions left out")
        return
    path = DATA / "tickers.parquet"
    if not path.is_file():
        print("no tickers table: institutions left out")
        return
    wanted = [r[0] for r in ix["list"]]
    t = pd.read_parquet(path, columns=["table", "isdelisted", "ticker", "cusips"])
    t = t[(t.table == "stocks") & (t.isdelisted == "N") & t.ticker.isin(set(wanted))]
    m = cusips(t, set(wanted))
    if not m:
        print("no company CUSIPs matched: institutions left out")
        return
    got = thirteenf.summaries(m)
    n, date = 0, None
    for k in wanted:
        p = site / f"{k}.json"
        c = json.loads(p.read_text())
        s = got.get(k)
        c["inst"] = s
        p.write_text(json.dumps(c, separators=(",", ":"), allow_nan=False))
        n += s is not None
        if s:
            date = max(date or "", s["date"])
    print(f"institutional holdings for {n} of {len(wanted)} companies" + (f", reported as of {date}" if date else ""))


if __name__ == "__main__":
    main()
