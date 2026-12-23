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


def test_a_convertible_reads_as_one():
    code = f"globalThis.document={{}};eval(require('fs').readFileSync({json.dumps(str(ROOT / 'web/debt.js'))},'utf8').replace('\"use strict\";','').replace('const DEBT','globalThis.DEBT'));console.log(JSON.stringify([['23','32'],['23'],['32'],['33','53']].map(DEBT.says)))"
    got = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    assert ["convertible" in x for x in got] == [True, False, True, False] and "preferred" in got[3]
