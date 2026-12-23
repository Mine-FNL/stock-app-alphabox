"""The Debt screen's financing data (scripts/build_debt.py)."""
import json
import pathlib
import subprocess
import sys

import pandas as pd
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_debt as debt  # noqa: E402


def test_financing_keeps_only_what_bears_on_it():
    ev = pd.DataFrame({"ticker": ["A", "A", "A", "B"], "date": ["2024-01-02", "2024-03-01", "2024-02-01", "2024-01-01"], "eventcodes": ["22|91", "11|23|32|91", "33|53|81", "53|91"]})
    assert debt.financing(ev) == {"A": [["2024-03-01", ["23", "32"]], ["2024-02-01", ["33", "53"]]]}      # a bylaw change alone isn't financing


def test_number():
    assert debt.number("https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0001050446") == "1050446"
    assert debt.number(None) is None


def test_paid_recovers_the_dividends():
    close, div = [100.0, 98, 99, 97, 100], {1: 2.0, 3: 2.5}
    adj, f = [], 1.0
    for i in range(4, -1, -1):                 # each payment lowers every earlier adjusted price
        adj.append(close[i] * f)
        if i in div:
            f *= 1 - div[i] / close[i - 1]
    assert debt.paid(pd.DataFrame({"close": close, "closeadj": adj[::-1]})) == pytest.approx(4.5)


def test_other_shares_are_matched_by_company_common_first():
    link = "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=000"
    t = pd.DataFrame({"ticker": ["XP", "XA", "XB", "Z"], "category": ["Domestic Preferred Stock", "Domestic Common Stock Primary Class", "Domestic Common Stock Secondary Class", "Domestic Common Stock"],
                      "secfilings": [link + "7", link + "7", link + "7", link + "8"], "firstpricedate": "2020-01-01"})
    px = pd.concat([pd.DataFrame({"ticker": k, "date": pd.to_datetime(["2025-01-02", "2026-06-01"]), "close": 10.0, "closeadj": 10.0}) for k in t.ticker])
    got = debt.shares(t, px)
    assert list(got) == ["7"] and [(s["t"], s["kind"]) for s in got["7"]] == [("XA", "Common, main class"), ("XB", "Common, another class"), ("XP", debt.SENIOR)]


def test_a_convertible_reads_as_one():
    code = f"globalThis.document={{}};eval(require('fs').readFileSync({json.dumps(str(ROOT / 'web/debt.js'))},'utf8').replace('\"use strict\";','').replace('const DEBT','globalThis.DEBT'));console.log(JSON.stringify([['23','32'],['23'],['32'],['33','53']].map(DEBT.says)))"
    got = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    assert ["convertible" in x for x in got] == [True, False, True, False] and "preferred" in got[3]


def test_the_index_has_bars_like_a_companys(tmp_path):
    """The price chart reads SPY.json exactly as it reads a company's file: same keys, one entry a day, dates that add up."""
    import datetime as dt

    import build_stock_pages as pages
    raw = tmp_path / "yahoo-risk-funds/20260101T0000Z"
    raw.mkdir(parents=True)
    (raw / "SPY.csv").write_text("date,open,high,low,close,adj_close,volume,dividends\n2026-01-02,1.111,2,1,1.5,1.4,10,0\n2026-01-05,1.5,,1,1.6,1.5,10,0\n2026-01-06,1.5,3,1,2,1.9,20,0\n2026-01-07,2,2,2,2,2,5,0\n")
    got = {}
    old, pages.stockapp.RAW = pages.stockapp.RAW, tmp_path
    try:
        pages.index_bars(tmp_path, lambda p, x: got.update({p.name: x}), "2026-01-06")
    finally:
        pages.stockapp.RAW = old
    x = got["SPY.json"]
    assert (x["o"], x["c"], x["u"], x["v"]) == ([1.11, 1.5], [1.5, 2.0], [1.5, 2.0], [10, 20])           # the day without a high is left out, and so is the day still trading
    assert dt.date.fromisoformat(x["d0"]) + dt.timedelta(sum(x["d"])) == dt.date(2026, 1, 6)
