"""Bonds from the SEC's files (stockapp/bonds.py) and the bond list on a company's page (web/debt.js)."""
import json
import pathlib
import subprocess
import sys
import zipfile

import pandas as pd
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from stockapp import bonds  # noqa: E402

TICKERS = pd.DataFrame({"cik": ["1", "2", "3"], "name": ["FORD MOTOR CO", "BLOCK INC", "ALPHABET INC"], "cusips": ["345370860", "852234103", "02079K305"]})


def test_a_finance_arm_belongs_to_its_parent_but_a_namesake_does_not():
    b = pd.DataFrame({"cusip": ["345397AA1", "093662AE4", "02079KBM8", "999999AA1"], "lei": [None, None, None, "L" * 20], "issuer": ["Ford Motor Credit Co. LLC", "Block Communications Inc", "anything", "Oddly Named Sub"]})
    equity = pd.DataFrame({"cusip": ["02079K305", "345370860"], "lei": ["L" * 20, "L" * 20], "n": [90, 2]})      # two funds typed the wrong ID
    got = bonds.company(b, TICKERS, equity)
    assert [x if isinstance(x, str) else None for x in got] == ["1", None, "3", "3"]


@pytest.mark.parametrize("ratios,px,stock,want", [
    ([4.894] * 6, 98.6, 90.0, 204.33),                       # shares per $1,000
    ([5.4589] * 6 + [183.187] * 2, 104.4, 90.0, 183.19),     # two funds gave the price instead
    ([.4297, 4.297, 4.297], 93.5, 90.0, 232.72),
    ([4.894], 98.6, None, None), ([], 98.6, 90.0, None)])
def test_conversion_price(ratios, px, stock, want):
    assert bonds.conversion(ratios, px, stock) == (None if want is None else pytest.approx(want, abs=.01))


def sheet(body):
    return bonds.sheet(f"FILED AS OF DATE:\t\t20261103\n<TYPE>FWP\n<TEXT>{body}</TEXT></DOCUMENT>")


def test_term_sheet_with_amounts_in_the_titles():
    got = sheet("<p>$3,250,000,000 5.850% Senior Notes due 2031</p><p>&euro;1,500,000,000 6.400% Notes due 2065</p><p>Maturity Date: November 15, 2031 February 15, 2065</p> Benchmark: 4.125% due October 31, 2031")
    assert [(b["cur"], b["sold"], b["coupon"], str(b["due"])[:10]) for b in got] == [("USD", 3.25e9, 5.85, "2031-11-15"), ("EUR", 1.5e9, 6.4, "2065-02-15")]


def test_term_sheet_with_amounts_listed_apart():
    got = sheet("<p>Registration. Floating Rate Notes due 2028 4.500% Notes due 2028 4.000% Notes due 2033</p><p>Aggregate Principal Amount: 2028 Floating Rate Notes: C$750,000,000 2028 Fixed Notes: C$1,250,000,000 2033 Notes: C$2,000,000,000</p>"
                "<p>Maturity Date: 2028 Notes: August 10, 2028 2033 Notes: May 15, 2033</p>")
    assert [(b["cur"], b["sold"], b["coupon"], b["year"]) for b in got] == [("CAD", 7.5e8, None, 2028), ("CAD", 1.25e9, 4.5, 2028), ("CAD", 2e9, 4.0, 2033)]


def test_an_unclear_sheet_gives_nothing():
    assert sheet("We may offer notes due 2031. Minimum denominations: $2,000.") == [] and bonds.sheet("no document") == []


def filing(tmp_path):
    """A quarter's zip: three funds hold a dollar bond (one gives its coupon as a fraction), one a euro bond with the rate upside down."""
    H = "ACCESSION_NUMBER HOLDING_ID ISSUER_NAME ISSUER_LEI ISSUER_CUSIP BALANCE UNIT CURRENCY_CODE CURRENCY_VALUE EXCHANGE_RATE PAYOFF_PROFILE ASSET_CAT ISSUER_TYPE".split()
    rows = [["a", "1", "ALPHABET INC", "X", "02079KBM8", "1000000", "PA", "USD", "960000", "", "Long", "DBT", "CORP"], ["b", "2", "Alphabet Inc", "X", "02079KBM8", "2000000", "PA", "USD", "1920000", "", "Long", "DBT", "CORP"],
            ["b", "3", "ALPHABET INC", "X", "02079KBM8", "1000000", "PA", "USD", "970000", "", "Long", "DBT", "CORP"], ["a", "4", "ALPHABET INC", "X", "02079KCB1", "1000000", "PA", "EUR", "1140000", ".8696", "Long", "DBT", "CORP"],
            ["a", "5", "ALPHABET INC", "X", "02079K305", "10", "NS", "USD", "3000", "", "Long", "EC", "CORP"], ["c", "6", "ALPHABET INC", "X", "02079KBM8", "9000000", "PA", "USD", "9000000", "", "Long", "DBT", "CORP"]]
    D = [["1", "15-FEB-2036", "Fixed", "4.875", "N", ""], ["2", "15-FEB-2036", "Fixed", "4.88", "N", ""], ["3", "15-FEB-2036", "Fixed", ".04875", "N", ""], ["4", "11-MAY-2032", "Fixed", "3.45", "N", ""], ["6", "15-FEB-2036", "Fixed", "4.875", "N", ""]]
    T = {"FUND_REPORTED_HOLDING": [H, *rows], "DEBT_SECURITY": ["HOLDING_ID MATURITY_DATE COUPON_TYPE ANNUALIZED_RATE IS_DEFAULT IS_CONVTIBLE_MANDATORY".split(), *D], "IDENTIFIERS": [["HOLDING_ID", "IDENTIFIER_ISIN"], ["1", "US02079KBM80"]],
         "CONVERTIBLE_SECURITY_CURRENCY": [["HOLDING_ID", "CONVERSION_RATIO"], ["99", "1"]], "SUBMISSION": [["ACCESSION_NUMBER", "REPORT_DATE", "SUB_TYPE"], ["a", "31-JUL-2026", "NPORT-P"], ["b", "31-JUL-2026", "NPORT-P"], ["c", "31-JUL-2026", "NPORT-P/A"]]}
    z = tmp_path / "2026q3_nport.zip"
    with zipfile.ZipFile(z, "w") as f:
        for k, v in T.items():
            f.writestr(k + ".tsv", "\n".join("\t".join(r) for r in v) + "\n")
    return z


def test_holdings_become_one_row_a_bond_and_take_the_amount_sold(tmp_path):
    held, equity = bonds.holdings(filing(tmp_path))
    assert equity.cusip.tolist() == ["02079K305"]
    held["cik"] = bonds.company(held, TICKERS, equity)
    b = bonds.bonds(held).set_index("id")
    us, eu = b.loc["02079KBM8"], b.loc["02079KCB1"]
    assert (us.coupon, us.held, us.funds, us.px) == (4.875, 4e6, 3, pytest.approx(96))              # the amended filing isn't counted twice
    assert eu.px == pytest.approx(99.13, abs=.01) and eu.held_usd == pytest.approx(1.15e6, rel=1e-3)
    d = pd.DataFrame([{"cur": "USD", "sold": 4.25e9, "coupon": 4.875, "year": 2036, "due": pd.Timestamp("2036-02-15"), "conv": False, "filed": pd.Timestamp("2026-02-10"), "cik": "3", "path": "p"},
                      {"cur": "USD", "sold": 1e9, "coupon": 4.875, "year": 2036, "due": pd.Timestamp("2036-08-15"), "conv": False, "filed": pd.Timestamp("2026-08-07"), "cik": "3", "path": "q"}])
    out = bonds.join(b.reset_index(), d)
    assert out[out.cur == "USD"][["sold", "px"]].fillna(-1).round().values.tolist() == [[4.25e9, 96], [1e9, -1]]        # same coupon and year, another bond


def test_the_page_names_bonds_and_adds_up_what_falls_due():
    code = f"""globalThis.document={{}};const ui=require('fs').readFileSync({json.dumps(str(ROOT / 'web/ui.js'))},'utf8').split('// charts')[0].replace('"use strict";','');
      const src=require('fs').readFileSync({json.dumps(str(ROOT / 'web/debt.js'))},'utf8').replace('"use strict";','').replace('const DEBT','globalThis.DEBT');(0,eval)(ui+';'+src);
      const B=[{{c:4.875,due:'2027-02-15',y:2027,usd:5,held:1}},{{c:0,due:'2027-03-01',y:2027,held:2}},{{f:true,c:4.1,due:null,y:2060,usd:7}}];console.log(JSON.stringify([B.map(DEBT.label),DEBT.ladder(B,2026)]))"""
    names, due = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    assert names == ["4.875% due 15 Feb 2027", "0% due 1 Mar 2027", "Floating rate due 2060"]
    assert due["x"][0] == "2026" and due["x"][-1] == "Later" and due["sold"][1] == 5 and due["held"][1] == 2 and due["sold"][-1] == 7


def test_a_name_ending_in_c_is_not_a_canadian_dollar():
    got = sheet("<p>Equinix, Inc. $850,000,000 5.000% Senior Notes due 2029</p><p>Haleon US Capital LLC $600,000,000 4.625% Notes due 2030</p><p>Amcor UK Finance plc €750,000,000 3.200% Notes due 2031</p><p>Shaw C$700,000,000 4.000% Notes due 2032</p>")
    assert [b["cur"] for b in got] == ["USD", "USD", "EUR", "CAD"]


def test_bonds_a_sheet_only_mentions_are_not_sales():
    got = sheet("<p>$500,000,000 4.650% Notes due 2031</p><p>Maturity Date: March 20, 2031</p><p>Use of proceeds: to fund the redemption of its $750 million aggregate principal amount of 3.60% senior notes due 2027</p>"
                "<p>Ranking: equal to the Issuer\u2019s $650 million aggregate principal amount of 2.875% Convertible Senior Notes due 2029</p>".replace("\u2019", "&rsquo;"))
    assert [(b["coupon"], b["year"]) for b in got] == [(4.65, 2031)]
