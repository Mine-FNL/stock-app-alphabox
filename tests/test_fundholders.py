"""Fund holders from the SEC's Form N-PORT files (stockapp/fundholders.py, scripts/build_holders.py) and the Fund holders tab."""
import json
import pathlib
import subprocess
import sys
import zipfile

import pandas as pd
import pytest

import stockapp
from stockapp import fundholders

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_holders as bh  # noqa: E402

TICKERS = pd.DataFrame({"cik": ["1", "2", "3"], "ticker": ["FORD", "SQ", "GOOGL"], "name": ["FORD MOTOR CO", "BLOCK INC", "ALPHABET INC"], "cusips": ["345370860", "852234103", "02079K305"]})
H = "ACCESSION_NUMBER HOLDING_ID ISSUER_NAME ISSUER_LEI ISSUER_CUSIP BALANCE UNIT CURRENCY_VALUE PAYOFF_PROFILE ASSET_CAT".split()


def write_zip(tmp_path, tables, name="2026q3_nport.zip", extra=None):
    z = tmp_path / name
    with zipfile.ZipFile(z, "w") as f:
        for k, v in tables.items():
            f.writestr(k + ".tsv", "\n".join("\t".join(r) for r in v) + "\n")
        for k, text in (extra or {}).items():
            f.writestr(k, text)
    return z


def filing(tmp_path):
    """A quarter's zip: two funds hold Alphabet (one by name, one by legal ID and prefix vote), Ford by principal and name,
    preferred only by exact CUSIP, an amendment supersedes its original, and an amendment-only fund is kept."""
    rows = [
        H,
        ["a", "1", "ALPHABET INC", "5493001KJTIIGC8Y1R12", "02079K305", "99", "NS", "9999", "Long", "EC"],       # superseded by c
        ["b", "2", "ALPHABET INC", "5493001KJTIIGC8Y1R12", "02079K305", "20", "NS", "6000", "Long", "EC"],
        ["b", "3", "FORD MOTOR CO", "", "345370860", "1000", "PA", "5000", "Long", "EC"],
        ["b", "4", "ALPHABET INC", "5493001KJTIIGC8Y1R12", "02079K305", "100", "NS", "99999", "Short", "EC"],
        ["b", "5", "ALPHABET INC", "", "02079K305", "50", "NS", "7777", "Long", "DBT"],
        ["c", "6", "ALPHABET INC", "5493001KJTIIGC8Y1R12", "02079K305", "10", "NS", "3000", "Long", "EC"],
        ["d", "7", "SOMETHING ELSE INC", "5493001KJTIIGC8Y1R12", "123456789", "5", "NS", "1000", "Long", "EC"],   # matched by LEI
        ["e", "8", "Ford Motor Company", "", "", "4", "NS", "2000", "Long", "EC"],
        ["f", "9", "Block Inc", "", "222222221", "2", "NS", "200", "Long", "EC"],                               # name hit, votes prefix
        ["f", "10", "UNKNOWN BUYER", "", "222222221", "3", "NS", "300", "Long", "EC"],                            # matched by voted prefix
        ["g", "11", "ALPHABET INC", "5493001KJTIIGC8Y1R12", "02079K305", "1", "NS", "100", "Long", "EP"],        # exact CUSIP preferred counts
        ["g", "12", "ALPHABET INC", "5493001KJTIIGC8Y1R12", "02079K999", "7", "NS", "700", "Long", "EP"],        # preferred: no prefix/LEI match
    ]
    T = {
        "FUND_REPORTED_HOLDING": rows,
        "SUBMISSION": [["ACCESSION_NUMBER", "REPORT_DATE", "FILING_DATE", "SUB_TYPE"],
                       ["a", "30-JUN-2026", "10-AUG-2026", "NPORT-P"], ["c", "30-JUN-2026", "12-AUG-2026", "NPORT-P/A"],
                       ["b", "30-JUN-2026", "10-AUG-2026", "NPORT-P"], ["d", "30-JUN-2026", "10-AUG-2026", "NPORT-P"],
                       ["e", "30-JUN-2026", "10-AUG-2026", "NPORT-P"], ["f", "30-JUN-2026", "10-AUG-2026", "NPORT-P"],
                       ["g", "30-JUN-2026", "10-AUG-2026", "NPORT-P"]],
        "FUND_REPORTED_INFO": [["ACCESSION_NUMBER", "SERIES_NAME", "SERIES_ID"],
                               ["a", "Vanguard Total Stock Market Index Fund", "S1"], ["c", "Vanguard Total Stock Market Index Fund", "S1"],
                               ["b", "Fidelity 500 Index Fund", "S2"], ["d", "D Fund", "S4"], ["e", "", "S5"],
                               ["f", "Block Voter Fund", "S6"], ["g", "Preferred Fund", "S7"]],
        "REGISTRANT": [["ACCESSION_NUMBER", "REGISTRANT_NAME", "CIK"],
                       ["a", "VANGUARD INDEX FUNDS", "100"], ["c", "VANGUARD INDEX FUNDS", "100"], ["b", "FIDELITY", "200"],
                       ["d", "D TRUST", "300"], ["e", "E TRUST", "400"], ["f", "F TRUST", "500"], ["g", "G TRUST", "600"]],
    }
    return write_zip(tmp_path, T)


def test_funds_keep_latest_filing_including_amendments(tmp_path):
    T = {
        "SUBMISSION": [["ACCESSION_NUMBER", "REPORT_DATE", "FILING_DATE", "SUB_TYPE"],
                       ["a", "30-JUN-2026", "10-AUG-2026", "NPORT-P"], ["c", "30-JUN-2026", "12-AUG-2026", "NPORT-P/A"],
                       ["e", "30-JUN-2026", "12-AUG-2026", "NPORT-P/A"], ["f", "30-JUN-2026", "10-AUG-2026", "NPORT-P"],
                       ["g", "31-JUL-2026", "10-SEP-2026", "NPORT-P"], ["h", "30-JUN-2026", "10-AUG-2026", "NPORT-P"],
                       ["i", "30-JUN-2026", "10-AUG-2026", "NPORT-P/A"], ["j1", "30-JUN-2026", "10-AUG-2026", "NPORT-P"],
                       ["j2", "30-JUN-2026", "10-AUG-2026", "NPORT-P"], ["k1", "30-JUN-2026", "01-DEC-2026", "NPORT-P/A"],
                       ["k2", "30-SEP-2026", "01-NOV-2026", "NPORT-P"]],
        "FUND_REPORTED_INFO": [["ACCESSION_NUMBER", "SERIES_NAME", "SERIES_ID"],
                              ["a", "One Fund", "S1"], ["c", "One Fund", "S1"], ["e", "Amendment Only Fund", "S5"],
                              ["f", "Two Fund", "S2"], ["g", "Two Fund", "S2"], ["h", "Same Day Fund", "S6"],
                              ["i", "Same Day Fund", "S6"], ["j1", "Duplicate Fund", "S7"], ["j2", "Duplicate Fund", "S7"],
                              ["k1", "Older Amendment Fund", "S8"], ["k2", "Older Amendment Fund", "S8"]],
    }
    info = fundholders.funds(write_zip(tmp_path, T)).set_index("acc")
    assert set(info.index) == {"c", "e", "g", "i", "j2", "k2"}                         # amendments win, duplicates collapse
    assert info.loc["c", "fund"] == "One Fund" and info.loc["e", "fund"] == "Amendment Only Fund"
    assert str(info.loc["g", "month"])[:10] == "2026-07-31" and str(info.loc["k2", "month"])[:10] == "2026-09-30"
    assert str(info.loc["c", "month"])[:10] == "2026-06-30" and str(info.loc["e", "month"])[:10] == "2026-06-30"


def test_funds_disambiguate_and_clean_names(tmp_path):
    S = "ACCESSION_NUMBER REPORT_DATE FILING_DATE SUB_TYPE".split()
    I = "ACCESSION_NUMBER SERIES_NAME SERIES_ID".split()
    R = "ACCESSION_NUMBER REGISTRANT_NAME CIK".split()
    accs = ["n1", "n2", "n3", "n4", "n5", "n6", "n7", "n8", "n9", "b1", "b2", "b3", "b4", "b5"]
    sub = [S] + [[a, "30-JUN-2026", "10-AUG-2026", "NPORT-P"] for a in accs]
    for a in ("b1", "b2", "b3"):
        sub[accs.index(a) + 1] = [a, "30-SEP-2026" if a != "b3" else "30-JUN-2026", "01-NOV-2026" if a != "b3" else "01-DEC-2026", "NPORT-P/A" if a in ("b2", "b3") else "NPORT-P"]
    info = [I,
            ["n1", "Index Fund", "S1"], ["n2", "Index Fund", "S2"], ["n3", "N/A", "S3"], ["n4", " None ", "S4"],
            ["n5", "Solo Fund", "S5"], ["n6", "", "S6"], ["n7", "Same Fund", "S7"], ["n8", "Same Fund", "S8"],
            ["n9", "", "S9"], ["b1", "Blank Fund", ""], ["b2", "Blank Fund", ""], ["b3", "Blank Fund", ""],
            ["b4", "Alpha Fund", ""], ["b5", "Beta Fund", ""]]
    reg = [R, ["n1", "Trust A", "1"], ["n2", "Trust B", "1"], ["n3", "DAXOR CORP", "2"], ["n4", "PIMCO Fund", "3"],
           ["n5", "Solo Trust", "4"], ["n6", "Blank Series Trust", "5"], ["n7", "Same Trust", "6"], ["n8", "Same Trust", "6"],
           ["b1", "Blank Trust", "9"], ["b2", "Blank Trust", "9"], ["b3", "Blank Trust", "9"],
           ["b4", "Second Trust", "10"], ["b5", "Second Trust", "10"]]
    got = fundholders.funds(write_zip(tmp_path, {"SUBMISSION": sub, "FUND_REPORTED_INFO": info, "REGISTRANT": reg})).set_index("acc")
    assert got.loc["n1", "fund"] == "Trust A — Index Fund" and got.loc["n2", "fund"] == "Trust B — Index Fund"
    assert got.loc["n3", "fund"] == "DAXOR CORP" and got.loc["n4", "fund"] == "PIMCO Fund"
    assert got.loc["n5", "fund"] == "Solo Fund" and got.loc["n6", "fund"] == "Blank Series Trust"
    assert got.loc["n7", "fund"] == "Same Trust — Same Fund (S7)" and got.loc["n8", "fund"] == "Same Trust — Same Fund (S8)"
    assert got.loc["n9", "fund"] == "n9"                                               # only identity left
    assert "b2" in got.index and "b1" not in got.index and "b3" not in got.index       # blank SERIES_ID amendment is latest
    assert set(got.loc[["b4", "b5"], "fund"]) == {"Alpha Fund", "Beta Fund"}
    assert not got.fund.str.contains("nan|None|N/A", case=False, regex=True).any()


def test_holdings_match_and_amendment_replaces_original(tmp_path):
    own = fundholders.by_company(filing(tmp_path), TICKERS)
    assert set(own) == {"GOOGL", "FORD", "SQ"}
    g, f, q = own["GOOGL"], own["FORD"], own["SQ"]
    assert (g["q"], g["date"], g["funds"], g["value"], g["shares"]) == ("2026 Q3", "2026-06-30", 4, 10100, 36)
    assert g["top"] == [["Fidelity 500 Index Fund", 6000, 20], ["Vanguard Total Stock Market Index Fund", 3000, 10], ["D Fund", 1000, 5], ["Preferred Fund", 100, 1]]
    assert (f["funds"], f["value"], f["shares"]) == (2, 7000, None)
    assert f["top"] == [["Fidelity 500 Index Fund", 5000, None], ["E TRUST", 2000, 4]]
    assert (q["funds"], q["value"], q["shares"]) == (1, 500, 5)
    assert q["top"] == [["Block Voter Fund", 500, 5]]


def test_preferred_and_malformed_rows_are_safe(tmp_path):
    z = tmp_path / "2026q3_nport.zip"
    lines = [
        "\t".join(H),
        "\t".join(["a", "1", "ALPHABET INC", "", "02079K305", "10", "NS", "3000", "Long", "EC"]),
        "\t".join(["bad", "2", "ONLY THREE FIELDS"]),
        "\t".join(["b", "3", "ALPHABET INC", "", "02079K305", "10", "NS", "abc", "Long", "EC"]),
        "\t".join(["c", "4", "ALPHABET INC", "", "02079K305", "10", "NS", "-5", "Long", "EC"]),
        "\t".join(["c", "5", "ALPHABET INC", "", "02079K305", "10", "NS", "500", "Short", "EC"]),
        "\t".join(["d", "6", "FORD MOTOR CO", "", "345370860", "", "NS", "100", "Long", "EC"]),
        "\t".join(["e", "7", "Alphabet Inc", "", "N/A", "2", "NS", "200", "Long", "EC"]),
        "\t".join(["f", "8", "ALPHABET INC", "", "02079K999", "7", "NS", "700", "Long", "EP"]),
    ]
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("FUND_REPORTED_HOLDING.tsv", "\n".join(lines) + "\n")
    msgs = []
    own = fundholders.by_company(z, TICKERS, warn=msgs.append)
    assert any("skipped 1 row" in m for m in msgs)
    g, f = own["GOOGL"], own["FORD"]
    assert (g["funds"], g["value"], g["shares"]) == (2, 3200, 12)                     # a and e; bad number, negative, short, EP ignored
    assert g["top"] == [["a", 3000, 10], ["e", 200, 2]]
    assert (f["funds"], f["value"], f["shares"]) == (1, 100, None)                    # missing balance gives no share count


def test_without_the_optional_tables_it_still_counts_holdings(tmp_path):
    z = tmp_path / "2026q3_nport.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("FUND_REPORTED_HOLDING.tsv", "\n".join(["\t".join(H), "\t".join(["a", "1", "ALPHABET INC", "", "02079K305", "10", "NS", "3000", "Long", "EC"])]) + "\n")
    got = fundholders.by_company(z, TICKERS)["GOOGL"]
    assert (got["funds"], got["value"], got["date"], got["shares"]) == (1, 3000, None, 10)
    assert got["top"] == [["a", 3000, 10]]                                            # accession is the only identity


def test_missing_submission_and_registrant_are_optional(tmp_path):
    T = {
        "FUND_REPORTED_HOLDING": [H, ["a", "1", "ALPHABET INC", "", "02079K305", "10", "NS", "3000", "Long", "EC"]],
        "FUND_REPORTED_INFO": [["ACCESSION_NUMBER", "SERIES_NAME", "SERIES_ID"], ["a", "Lonely Fund", "S1"]],
    }
    got = fundholders.by_company(write_zip(tmp_path, T), TICKERS)["GOOGL"]
    assert (got["funds"], got["value"], got["date"]) == (1, 3000, None)
    assert got["top"] == [["Lonely Fund", 3000, 10]]
    T2 = {
        "FUND_REPORTED_HOLDING": [H, ["a", "1", "ALPHABET INC", "", "02079K305", "10", "NS", "3000", "Long", "EC"]],
        "SUBMISSION": [["ACCESSION_NUMBER", "REPORT_DATE", "FILING_DATE", "SUB_TYPE"], ["a", "30-JUN-2026", "10-AUG-2026", "NPORT-P"]],
    }
    got2 = fundholders.by_company(write_zip(tmp_path, T2, name="2026q4_nport.zip"), TICKERS)["GOOGL"]
    assert (got2["q"], got2["date"], got2["value"]) == ("2026 Q4", "2026-06-30", 3000)
    assert got2["top"] == [["a", 3000, 10]]


def test_summary_concentration_total_shares_and_clean_names():
    accs = [f"f{i}" for i in range(25)]
    info = pd.DataFrame({"acc": accs, "fund": [f"Fund {i}" for i in range(25)], "series_id": accs, "month": pd.to_datetime(["2026-06-30"] * 25)})
    vals = list(range(100, 75, -1))
    h = pd.DataFrame({"acc": accs, "ticker": "T", "usd": vals, "shares": list(range(1, 26)), "month": pd.to_datetime(["2026-06-30"] * 25)})
    got = fundholders.summary(h, info, "2026 Q3")["T"]
    assert (got["funds"], got["value"], got["shares"]) == (25, sum(vals), sum(range(1, 26)))
    assert got["top5"] == pytest.approx(sum(vals[:5]) / sum(vals))
    assert got["top10"] == pytest.approx(sum(vals[:10]) / sum(vals))
    assert len(got["top"]) == 20 and got["top"][0] == ["Fund 0", 100, 1]
    assert got["date"] == "2026-06-30"

    h2 = pd.DataFrame({"acc": ["x", "x", "y"], "ticker": "T", "usd": [100.0, 50.0, 25.0], "shares": [2.0, 3.0, None],
                       "month": pd.to_datetime(["2026-06-30", "2026-06-30", "2026-07-31"])})
    info2 = pd.DataFrame({"acc": ["x", "y"], "fund": ["None", "Fund Y"], "series_id": ["x", "y"], "month": pd.to_datetime(["2026-06-30", "2026-07-31"])})
    got2 = fundholders.summary(h2, info2, "2026 Q3")["T"]
    assert (got2["funds"], got2["value"], got2["shares"], got2["top5"], got2["top10"]) == (2, 175.0, None, 1.0, 1.0)
    assert got2["top"] == [["x", 150.0, 5.0], ["Fund Y", 25.0, None]]                 # missing name falls back to accession
    assert got2["date"] == "2026-07-31"


def test_missing_tables_and_broken_zips_warn_and_leave_build_going(tmp_path, monkeypatch, capsys):
    data, site = make_site(tmp_path)
    monkeypatch.setattr(bh, "DATA", data)
    monkeypatch.setattr(bh.nport, "holdings", lambda: None)
    bh.main()
    assert "no N-PORT data stored: fund holders left out" in capsys.readouterr().out
    assert "own" not in json.loads((site / "GOOGL.json").read_text())

    bad = tmp_path / "bad_nport.zip"
    bad.write_text("not a zip")
    monkeypatch.setattr(bh.nport, "holdings", lambda: bad)
    bh.main()
    out = capsys.readouterr().out
    assert "warning:" in out and "couldn't be read" in out and "left out" in out
    assert "own" not in json.loads((site / "GOOGL.json").read_text())

    nohold = write_zip(tmp_path, {"SUBMISSION": [["ACCESSION_NUMBER", "REPORT_DATE", "FILING_DATE", "SUB_TYPE"], ["a", "30-JUN-2026", "10-AUG-2026", "NPORT-P"]]}, name="nohold_nport.zip")
    with pytest.raises(stockapp.Empty, match="FUND_REPORTED_HOLDING"):
        fundholders.by_company(nohold, TICKERS)
    monkeypatch.setattr(bh.nport, "holdings", lambda: nohold)
    bh.main()
    out = capsys.readouterr().out
    assert "warning:" in out and "FUND_REPORTED_HOLDING" in out
    assert "own" not in json.loads((site / "GOOGL.json").read_text())

    badcol = tmp_path / "badcol_nport.zip"
    with zipfile.ZipFile(badcol, "w") as f:
        f.writestr("FUND_REPORTED_HOLDING.tsv", "\n".join(["\t".join([c for c in H if c != "CURRENCY_VALUE"]),
                                                           "\t".join(["a", "1", "ALPHABET INC", "", "02079K305", "10", "NS", "Long", "EC"])]) + "\n")
    monkeypatch.setattr(bh.nport, "holdings", lambda: badcol)
    bh.main()
    out = capsys.readouterr().out
    assert "warning:" in out and "CURRENCY_VALUE" in out
    assert "own" not in json.loads((site / "GOOGL.json").read_text())


def make_site(tmp_path):
    data = tmp_path / "stock-lookup"
    site = data / "site"
    site.mkdir(parents=True)
    link = "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=000000000"
    pd.DataFrame({"table": ["stocks", "stocks"], "isdelisted": ["N", "N"], "ticker": ["GOOGL", "FORD"], "name": ["ALPHABET INC", "FORD MOTOR CO"],
                  "cusips": ["02079K305", "345370860"], "secfilings": [link + "3", link + "1"]}).to_parquet(data / "tickers.parquet")
    ix = {"list": [["GOOGL", "ALPHABET INC", "Internet", 2e12], ["FORD", "FORD MOTOR CO", "Vehicles", 5e10], ["SMALL", "SMALL CO", "Other", 1e8]], "alias": {}}
    (site / "index.json").write_text(json.dumps(ix))
    meta = {"GOOGL": {"kind": "Domestic Common Stock", "x": {"shares": 10000.0}},
            "FORD": {"kind": "ADR", "x": {"shares": 50000.0}},
            "SMALL": {"kind": "Domestic Common Stock", "x": {"shares": 1000.0}}}
    for t, extra in meta.items():
        (site / f"{t}.json").write_text(json.dumps({"t": t, **extra}))
    return data, site


def test_share_pct_is_conservative():
    safe = {"t": "A", "kind": "Domestic Common Stock", "x": {"shares": 1000.0}}
    assert bh.share_pct({"shares": 100.0}, safe, set()) == pytest.approx(.1)
    assert bh.share_pct({"shares": 100.0}, {**safe, "kind": "ADR"}, set()) is None
    assert bh.share_pct({"shares": 100.0}, {**safe, "kind": "Domestic Common Stock Primary Class"}, set()) is None
    assert bh.share_pct({"shares": 100.0}, safe, {"A"}) is None
    assert bh.share_pct({"shares": 1100.0}, safe, set()) is None
    assert bh.share_pct({"shares": None}, safe, set()) is None
    assert bh.share_pct({"shares": 100.0}, {"t": "A", "kind": "Domestic Common Stock", "x": {}}, set()) is None
    assert bh.share_pct({"shares": 100.0}, {"t": "A", "kind": "Domestic Common Stock", "x": {"shares": 0}}, set()) is None
    assert bh.count(123456789.123) == 123456789.12 and bh.count(None) is None and bh.count(float("nan")) is None


def test_build_script_writes_own_and_the_index_list(tmp_path, monkeypatch, capsys):
    data, site = make_site(tmp_path)
    monkeypatch.setattr(bh, "DATA", data)
    monkeypatch.setattr(bh.nport, "holdings", lambda: filing(tmp_path))
    bh.main()
    got = json.loads((site / "GOOGL.json").read_text())["own"]
    assert set(got) == {"q", "date", "funds", "value", "shares", "top5", "top10", "pct", "top"}
    assert (got["q"], got["date"], got["funds"], got["value"], got["shares"]) == ("2026 Q3", "2026-06-30", 4, 10100.0, 36.0)
    assert got["top5"] == 1.0 and got["top10"] == 1.0 and got["pct"] == pytest.approx(36 / 10000)
    assert got["top"][0] == ["Fidelity 500 Index Fund", 6000.0, 20.0]
    ford = json.loads((site / "FORD.json").read_text())["own"]
    assert ford["shares"] is None and ford["pct"] is None
    assert json.loads((site / "SMALL.json").read_text())["own"] is None
    ix = json.loads((site / "index.json").read_text())
    assert ix["held"] == [["GOOGL", 4, 10100.0], ["FORD", 2, 7000.0]]

    # A company with more than one common class is skipped for the share-of-outstanding figure.
    ix["alias"] = {"GOOG": "GOOGL"}
    (site / "index.json").write_text(json.dumps(ix))
    bh.main()
    assert json.loads((site / "GOOGL.json").read_text())["own"]["pct"] is None


def test_the_tab_writes_the_heading_rows_and_share():
    code = f"""globalThis.document={{}};const ui=require('fs').readFileSync({json.dumps(str(ROOT / 'web/ui.js'))},'utf8').split('// charts')[0].replace('"use strict";','');
      const src=require('fs').readFileSync({json.dumps(str(ROOT / 'web/holders.js'))},'utf8').replace('"use strict";','').replace('const HOLDERS','globalThis.HOLDERS');(0,eval)(ui+';'+src);
      console.log(JSON.stringify([HOLDERS.headline({{funds:3,value:10000}}),HOLDERS.headline({{funds:1,value:1e12}}),
        HOLDERS.rows({{value:10000,top:[['A Fund',6000,20],['B Fund',4000,null]]}}),HOLDERS.rows({{value:null,top:[['A Fund',6000,20]]}})]))"""
    got = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    assert got == ["Fund holders: 3 funds hold $10.0K", "Fund holders: 1 fund holds $1.00T",
                   [["A Fund", "$6.00K", "60.0%", "20"], ["B Fund", "$4.00K", "40.0%", "–"]],
                   [["A Fund", "$6.00K", "–", "20"]]]
