"""Fund holders from the SEC's Form N-PORT files (stockapp/fundholders.py, scripts/build_holders.py) and the Fund holders tab."""
import json
import pathlib
import subprocess
import sys
import zipfile

import pandas as pd

from stockapp import fundholders

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_holders as bh  # noqa: E402

TICKERS = pd.DataFrame({"cik": ["1", "2", "3"], "ticker": ["FORD", "SQ", "GOOGL"], "name": ["FORD MOTOR CO", "BLOCK INC", "ALPHABET INC"], "cusips": ["345370860", "852234103", "02079K305"]})
H = "ACCESSION_NUMBER HOLDING_ID ISSUER_NAME ISSUER_LEI ISSUER_CUSIP BALANCE UNIT CURRENCY_VALUE PAYOFF_PROFILE ASSET_CAT".split()


def filing(tmp_path):
    """A quarter's zip: two funds hold Alphabet (one name, one via its legal ID), Ford is held in principal and by name,
    and an amendment (NPORT-P/A) repeats Alphabet with a wrong figure that must not be counted."""
    rows = [
        ["a", "1", "ALPHABET INC", "5493001KJTIIGC8Y1R12", "02079K305", "10", "NS", "3000", "Long", "EC"],
        ["a", "2", "UNMATCHED CORP", "", "999999999", "5", "NS", "100", "Long", "EC"],
        ["b", "3", "ALPHABET INC", "5493001KJTIIGC8Y1R12", "02079K305", "20", "NS", "6000", "Long", "EC"],
        ["b", "4", "FORD MOTOR CO", "", "345370860", "1000", "PA", "5000", "Long", "EC"],
        ["b", "5", "ALPHABET INC", "5493001KJTIIGC8Y1R12", "02079K305", "100", "NS", "99999", "Short", "EC"],
        ["b", "6", "ALPHABET INC", "", "02079K305", "50", "NS", "7777", "Long", "DBT"],
        ["c", "7", "ALPHABET INC", "5493001KJTIIGC8Y1R12", "02079K305", "10", "NS", "9999", "Long", "EC"],
        ["d", "8", "SOMETHING ELSE INC", "5493001KJTIIGC8Y1R12", "123456789", "5", "NS", "1000", "Long", "EC"],
        ["e", "9", "Ford Motor Company", "", "", "4", "NS", "2000", "Long", "EC"],
    ]
    T = {
        "FUND_REPORTED_HOLDING": [H, *rows],
        "SUBMISSION": [["ACCESSION_NUMBER", "REPORT_DATE", "FILING_DATE", "SUB_TYPE"],
                       ["a", "30-JUN-2026", "10-AUG-2026", "NPORT-P"], ["b", "30-JUN-2026", "10-AUG-2026", "NPORT-P"],
                       ["c", "30-JUN-2026", "12-AUG-2026", "NPORT-P/A"], ["d", "30-JUN-2026", "10-AUG-2026", "NPORT-P"], ["e", "30-JUN-2026", "10-AUG-2026", "NPORT-P"]],
        "FUND_REPORTED_INFO": [["ACCESSION_NUMBER", "SERIES_NAME", "SERIES_ID"],
                               ["a", "Vanguard Total Stock Market Index Fund", "S1"], ["b", "Fidelity 500 Index Fund", "S2"],
                               ["c", "Vanguard Total Stock Market Index Fund", "S1"], ["d", "D Fund", "S4"], ["e", "", "S5"]],
        "REGISTRANT": [["ACCESSION_NUMBER", "REGISTRANT_NAME"], ["a", "VANGUARD INDEX FUNDS"], ["b", "FIDELITY"], ["e", "E TRUST"]],
    }
    z = tmp_path / "2026q3_nport.zip"
    with zipfile.ZipFile(z, "w") as f:
        for k, v in T.items():
            f.writestr(k + ".tsv", "\n".join("\t".join(r) for r in v) + "\n")
    return z


def test_funds_drop_amendments_and_name_the_fund(tmp_path):
    info = fundholders.funds(filing(tmp_path))
    assert info.set_index("acc")["fund"].to_dict() == {"a": "Vanguard Total Stock Market Index Fund", "b": "Fidelity 500 Index Fund", "d": "D Fund", "e": "E TRUST"}
    assert "c" not in set(info.acc) and str(info[info.acc == "b"].month.iloc[0])[:10] == "2026-06-30"


def test_holdings_match_by_cusip_legal_id_and_name(tmp_path):
    own = fundholders.by_company(filing(tmp_path), TICKERS)
    assert set(own) == {"GOOGL", "FORD"}
    g, f = own["GOOGL"], own["FORD"]
    assert (g["q"], g["date"], g["funds"], g["value"]) == ("2026 Q3", "2026-06-30", 3, 10000)
    assert g["top"] == [["Fidelity 500 Index Fund", 6000, 20], ["Vanguard Total Stock Market Index Fund", 3000, 10], ["D Fund", 1000, 5]]
    assert (f["funds"], f["value"]) == (2, 7000)
    assert f["top"] == [["Fidelity 500 Index Fund", 5000, None], ["E TRUST", 2000, 4]]       # principal is not a share count


def test_the_newest_report_for_a_series_wins(tmp_path):
    T = {
        "FUND_REPORTED_HOLDING": [H, ["a", "1", "ALPHABET INC", "", "02079K305", "10", "NS", "3000", "Long", "EC"],
                                  ["b", "2", "ALPHABET INC", "", "02079K305", "20", "NS", "6000", "Long", "EC"]],
        "SUBMISSION": [["ACCESSION_NUMBER", "REPORT_DATE", "FILING_DATE", "SUB_TYPE"], ["a", "30-JUN-2026", "10-AUG-2026", "NPORT-P"], ["b", "31-JUL-2026", "10-SEP-2026", "NPORT-P"]],
        "FUND_REPORTED_INFO": [["ACCESSION_NUMBER", "SERIES_NAME", "SERIES_ID"], ["a", "One Fund", "S1"], ["b", "One Fund", "S1"]],
    }
    z = tmp_path / "2026q4_nport.zip"
    with zipfile.ZipFile(z, "w") as f:
        for k, v in T.items():
            f.writestr(k + ".tsv", "\n".join("\t".join(r) for r in v) + "\n")
    got = fundholders.by_company(z, TICKERS)["GOOGL"]
    assert (got["funds"], got["value"], got["date"]) == (1, 6000, "2026-07-31")


def test_without_the_optional_tables_it_still_counts_holdings(tmp_path):
    z = tmp_path / "2026q3_nport.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("FUND_REPORTED_HOLDING.tsv", "\n".join(["\t".join(H), "\t".join(["a", "1", "ALPHABET INC", "", "02079K305", "10", "NS", "3000", "Long", "EC"])]) + "\n")
    got = fundholders.by_company(z, TICKERS)["GOOGL"]
    assert (got["funds"], got["value"], got["date"]) == (1, 3000, None)


def make_site(tmp_path):
    data = tmp_path / "stock-lookup"
    site = data / "site"
    site.mkdir(parents=True)
    link = "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=000000000"
    pd.DataFrame({"table": ["stocks", "stocks"], "isdelisted": ["N", "N"], "ticker": ["GOOGL", "FORD"], "name": ["ALPHABET INC", "FORD MOTOR CO"],
                  "cusips": ["02079K305", "345370860"], "secfilings": [link + "3", link + "1"]}).to_parquet(data / "tickers.parquet")
    ix = {"list": [["GOOGL", "ALPHABET INC", "Internet", 2e12], ["FORD", "FORD MOTOR CO", "Vehicles", 5e10], ["SMALL", "SMALL CO", "Other", 1e8]]}
    (site / "index.json").write_text(json.dumps(ix))
    for t in ("GOOGL", "FORD", "SMALL"):
        (site / f"{t}.json").write_text(json.dumps({"t": t}))
    return data, site


def test_build_script_writes_own_and_the_index_list(tmp_path, monkeypatch, capsys):
    data, site = make_site(tmp_path)
    monkeypatch.setattr(bh, "DATA", data)
    monkeypatch.setattr(bh.nport, "holdings", lambda: None)
    bh.main()
    assert "no N-PORT data stored: fund holders left out" in capsys.readouterr().out
    assert "own" not in json.loads((site / "GOOGL.json").read_text())

    monkeypatch.setattr(bh.nport, "holdings", lambda: filing(tmp_path))
    bh.main()
    got = json.loads((site / "GOOGL.json").read_text())["own"]
    assert got["funds"] == 3 and got["q"] == "2026 Q3" and got["top"][0][0] == "Fidelity 500 Index Fund"
    assert json.loads((site / "SMALL.json").read_text())["own"] is None
    ix = json.loads((site / "index.json").read_text())
    assert ix["held"] == [["GOOGL", 3, 10000.0], ["FORD", 2, 7000.0]]


def test_the_tab_writes_the_heading_and_rows():
    code = f"""globalThis.document={{}};const ui=require('fs').readFileSync({json.dumps(str(ROOT / 'web/ui.js'))},'utf8').split('// charts')[0].replace('"use strict";','');
      const src=require('fs').readFileSync({json.dumps(str(ROOT / 'web/holders.js'))},'utf8').replace('"use strict";','').replace('const HOLDERS','globalThis.HOLDERS');(0,eval)(ui+';'+src);
      console.log(JSON.stringify([HOLDERS.headline({{funds:3,value:10000}}),HOLDERS.rows({{top:[['A Fund',6000,20],['B Fund',5000,null]]}})]))"""
    got = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    assert got == ["Fund holders: 3 funds hold $10.0K", [["A Fund", "$6.00K", "20"], ["B Fund", "$5.00K", "–"]]]
