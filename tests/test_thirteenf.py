"""Institutional holdings: reading SEC Form 13F data sets (stockapp/thirteenf.py), building the page data (scripts/build_13f.py),
and the Institutions screen's formatter (web/inst.js)."""
import datetime as dt
import importlib.util
import io
import json
import pathlib
import subprocess
import sys
import zipfile

import pandas as pd
import pytest

from stockapp import thirteenf

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("b13", ROOT / "scripts" / "build_13f.py")
b13 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b13)

SUB = ["ACCESSION_NUMBER", "FILING_DATE", "SUBMISSIONTYPE", "CIK", "PERIODOFREPORT"]
COVER = ["ACCESSION_NUMBER", "ISAMENDMENT", "AMENDMENTNO", "AMENDMENTTYPE", "FILINGMANAGER_NAME", "REPORTTYPE"]
INFO = ["ACCESSION_NUMBER", "INFOTABLE_SK", "NAMEOFISSUER", "TITLEOFCLASS", "CUSIP", "FIGI", "VALUE", "SSHPRNAMT", "SSHPRNAMTTYPE", "PUTCALL",
        "INVESTMENTDISCRETION", "OTHERMANAGER", "VOTING_AUTH_SOLE", "VOTING_AUTH_SHARED", "VOTING_AUTH_NONE"]
CUSIPS = {"037833100": "AAPL", "02079K305": "GOOGL", "594918104": "MSFT"}


def tsv(cols, rows):
    return "\t".join(cols) + "\n" + "".join("\t".join(str(x) for x in r) + "\n" for r in rows)


def zipped(path, tables):
    with zipfile.ZipFile(path, "w") as z:
        for name, text in tables.items():
            z.writestr(name, text)
    return path


def quarter(path, old=False):
    """Two quarters of synthetic filings: an old data set (June 2026) and a new one (September 2026)."""
    if old:
        sub = [["old1", "14-AUG-2026", "13F-HR", "0000000001", "30-JUN-2026"], ["old2", "12-AUG-2026", "13F-HR", "0000000002", "30-JUN-2026"]]
        cover = [["old1", "N", "", "", "VANGUARD GROUP INC", "13F HOLDINGS REPORT"], ["old2", "N", "", "", "BLACKROCK INC", "13F HOLDINGS REPORT"]]
        info = [["old1", "1", "APPLE INC", "COM", "037833100", "", "150000", "1000", "SH", "", "DFND", "", "1000", "0", "0"],
                ["old1", "2", "ALPHABET INC", "COM", "02079K305", "", "50000", "500", "SH", "", "DFND", "", "500", "0", "0"],
                ["old2", "3", "APPLE INC", "COM", "037833100", "", "60000", "400", "SH", "", "DFND", "", "400", "0", "0"]]
        return zipped(path, {"SUBMISSION.tsv": tsv(SUB, sub), "COVERPAGE.tsv": tsv(COVER, cover), "INFOTABLE.tsv": tsv(INFO, info)})
    sub = [["acc1", "10-NOV-2026", "13F-HR", "0000000001", "30-SEP-2026"], ["acc1a", "20-NOV-2026", "13F-HR/A", "1", "30-SEP-2026"],
           ["acc2", "12-NOV-2026", "13F-HR", "0000000002", "30-SEP-2026"], ["acc2a", "25-NOV-2026", "13F-HR/A", "2", "30-SEP-2026"],
           ["acc3", "14-NOV-2026", "13F-HR", "0000000003", "30-SEP-2026"], ["acc4", "14-NOV-2026", "13F-NT", "0000000004", "30-SEP-2026"]]
    cover = [["acc1", "N", "", "", "VANGUARD GROUP INC", "13F HOLDINGS REPORT"], ["acc1a", "Y", "1", "RESTATEMENT", "VANGUARD GROUP INC", "13F HOLDINGS REPORT"],
             ["acc2", "N", "", "", "BLACKROCK INC", "13F HOLDINGS REPORT"], ["acc2a", "Y", "1", "NEW HOLDINGS", "BLACKROCK INC", "13F HOLDINGS REPORT"],
             ["acc3", "N", "", "", "STATE STREET CORP", "13F HOLDINGS REPORT"], ["acc4", "N", "", "", "NOTICE MANAGER", "13F NOTICE REPORT"]]
    info = [["acc1", "1", "APPLE INC", "COM", "037833100", "", "200000", "1000", "SH", "", "DFND", "", "1000", "0", "0"],
            ["acc1", "2", "ALPHABET INC", "COM", "02079K305", "", "100000", "500", "SH", "", "DFND", "", "500", "0", "0"],
            ["acc1", "3", "APPLE INC", "COM", "037833100", "", "999999", "999", "SH", "PUT", "DFND", "", "999", "0", "0"],
            ["acc1", "4", "APPLE INC", "NOTE", "037833100", "", "500000", "5000", "PRN", "", "DFND", "", "0", "0", "0"],
            ["acc1", "5", "OTHER CO", "COM", "999999999", "", "10000", "100", "SH", "", "DFND", "", "100", "0", "0"],
            ["acc1a", "6", "APPLE INC", "COM", "037833100", "", "240000", "1200", "SH", "", "DFND", "", "1200", "0", "0"],
            ["acc2", "7", "APPLE INC", "COM", "037833100", "", "160000", "800", "SH", "", "DFND", "", "800", "0", "0"],
            ["acc2a", "8", "APPLE INC", "COM", "037833100", "", "40000", "200", "SH", "", "DFND", "", "200", "0", "0"],
            ["acc2a", "9", "ALPHABET INC", "COM", "02079K305", "", "60000", "300", "SH", "", "DFND", "", "300", "0", "0"],
            ["acc3", "10", "APPLE INC", "COM", " 037833100 ", "", "100000", "500", "SH", "", "DFND", "", "500", "0", "0"],
            ["acc3", "11", "APPLE INC", "COM", "037833100", "", "777777", "777", "SH", "PUT", "DFND", "", "777", "0", "0"],
            ["acc3", "12", "APPLE INC", "NOTE", "037833100", "", "888888", "8888", "PRN", "", "DFND", "", "0", "0", "0"],
            ["acc3", "13", "MICROSOFT CORP", "COM", "594918104", "", "50000", "100", "SH", "CALL", "DFND", "", "100", "0", "0"],
            ["acc3", "14", "OTHER CO", "COM", "999999999", "", "10000", "100", "SH", "", "DFND", "", "100", "0", "0"],
            ["acc4", "15", "APPLE INC", "COM", "037833100", "", "999999", "9999", "SH", "", "DFND", "", "9999", "0", "0"]]
    return zipped(path, {"SUBMISSION.tsv": tsv(SUB, sub), "COVERPAGE.tsv": tsv(COVER, cover), "INFOTABLE.tsv": tsv(INFO, info)})


def test_file_names_and_links():
    page = ('<a href="/files/a/2023q4_form13f.zip">x</a> <a href="/files/b/01sep2026-30nov2026_form13f.zip">y</a> '
            '<a href="/files/b/01jun2026-31aug2026_form13f.zip">z</a> <a href="/files/other.zip">no</a>')
    links = thirteenf.linked(page)
    assert links["2023q4_form13f.zip"] == "https://www.sec.gov/files/a/2023q4_form13f.zip"
    assert thirteenf.newest(links) == ["01sep2026-30nov2026_form13f.zip", "01jun2026-31aug2026_form13f.zip"]
    assert thirteenf.start("2026q3_form13f.zip") == dt.date(2026, 7, 1)
    assert thirteenf.start("01sep2026-30nov2026_form13f.zip") == dt.date(2026, 9, 1)
    assert thirteenf.start("01dec2025-28feb2026_form13f.zip") == dt.date(2025, 12, 1)


def test_no_contact_no_request(monkeypatch):
    monkeypatch.delenv("SEC_CONTACT", raising=False)
    monkeypatch.setattr(thirteenf.urllib.request, "urlopen", lambda *a, **k: pytest.fail("asked the network"))
    with pytest.raises(SystemExit, match="SEC_CONTACT"):
        thirteenf.fetch()


def test_fetch_stores_the_newest_two_and_only_asks_the_sec(monkeypatch, tmp_path):
    buf = io.BytesIO()
    zipfile.ZipFile(buf, "w").close()
    pack = b"PK" + buf.getvalue()[2:]
    page = ('<a href="/files/a/01sep2026-30nov2026_form13f.zip">a</a><a href="/files/a/01jun2026-31aug2026_form13f.zip">b</a>'
            '<a href="/files/a/01mar2026-31may2026_form13f.zip">c</a>')
    asked = []

    def serve(req, timeout):
        u = req.full_url
        asked.append(u)
        return io.BytesIO(page.encode() if u == thirteenf.PAGE else pack)
    monkeypatch.setenv("SEC_CONTACT", "someone@example.com")
    monkeypatch.setattr(thirteenf.urllib.request, "urlopen", serve)
    monkeypatch.setattr(thirteenf.time, "sleep", lambda s: None)
    monkeypatch.setattr(thirteenf.stockapp, "RAW", tmp_path)
    times = iter(["20261210T0000Z", "20261211T0000Z", "20270110T0000Z"])
    monkeypatch.setattr(thirteenf.stockapp, "captured_now", lambda: next(times))
    first = thirteenf.fetch()
    assert {p.name for p in first.iterdir()} == {"01sep2026-30nov2026_form13f.zip", "01jun2026-31aug2026_form13f.zip", "manifest.json"}
    assert all(u.startswith("https://www.sec.gov/") for u in asked)
    assert "example.com" not in "".join(p.read_text(errors="ignore") for p in tmp_path.rglob("*") if p.is_file())
    asked.clear()
    assert thirteenf.fetch() is None and asked == [thirteenf.PAGE]
    page = '<a href="/files/a/01dec2026-28feb2027_form13f.zip">d</a>' + page
    asked.clear()
    third = thirteenf.fetch()
    assert {p.name for p in third.iterdir()} == {"01dec2026-28feb2027_form13f.zip", "manifest.json"}
    assert thirteenf.zips()[0].name == "01sep2026-30nov2026_form13f.zip" and thirteenf.zips()[1].name == "01dec2026-28feb2027_form13f.zip"


def test_summaries_match_by_cusip_skip_options_and_principal_and_use_amendments(tmp_path):
    old, new = quarter(tmp_path / "01jun2026-31aug2026_form13f.zip", old=True), quarter(tmp_path / "01sep2026-30nov2026_form13f.zip")
    got = thirteenf.summarize([old, new], CUSIPS)
    a = got["AAPL"]
    assert (a["date"], a["prev"], a["value"], a["filers"]) == ("2026-09-30", "2026-06-30", 540000.0, 3)
    assert (a["prev_value"], a["prev_filers"]) == (210000.0, 2)
    assert a["top"] == [["VANGUARD GROUP INC", 240000.0, 1200.0, 1000.0], ["BLACKROCK INC", 200000.0, 1000.0, 400.0], ["STATE STREET CORP", 100000.0, 500.0, None]]
    g = got["GOOGL"]
    assert (g["value"], g["filers"], g["prev_value"], g["prev_filers"]) == (60000.0, 1, 50000.0, 1)
    assert g["top"] == [["BLACKROCK INC", 60000.0, 300.0, None]]
    assert "MSFT" not in got and len(got) == 2          # only the call option was reported in MSFT
    only = thirteenf.summarize([new], CUSIPS)["AAPL"]  # one data set: no earlier period to compare with
    assert only["prev"] is None and [r[3] for r in only["top"]] == [None, None, None]


def test_missing_tables_and_empty_data_sets(tmp_path):
    only_sub = zipped(tmp_path / "2026q3_form13f.zip", {"SUBMISSION.tsv": tsv(SUB, [["a", "10-NOV-2026", "13F-HR", "1", "30-SEP-2026"]]),
                                                       "INFOTABLE.tsv": tsv(INFO, [["a", "1", "APPLE INC", "COM", "037833100", "", "1000", "10", "SH", "", "DFND", "", "10", "0", "0"]])})
    got = thirteenf.summarize([only_sub], CUSIPS)
    assert got["AAPL"]["value"] == 1000 and got["AAPL"]["top"][0][0] == "CIK 1" and got["AAPL"]["filers"] == 1
    empty = zipped(tmp_path / "2026q4_form13f.zip", {"SUBMISSION.tsv": tsv(SUB, [])})
    assert thirteenf.summarize([empty], CUSIPS) == {}


def test_a_few_leftover_older_filings_are_not_a_previous_quarter(tmp_path):
    sub = [["c1", "10-NOV-2026", "13F-HR", "1", "30-SEP-2026"], ["c2", "11-NOV-2026", "13F-HR", "2", "30-SEP-2026"],
           ["c3", "12-NOV-2026", "13F-HR", "3", "30-SEP-2026"], ["late", "13-OCT-2026", "13F-HR", "9", "30-JUN-2026"]]
    cover = [[x[0], "N", "", "", f"MANAGER {x[3]}", "13F HOLDINGS REPORT"] for x in sub]
    info = [[x[0], str(i), "APPLE INC", "COM", "037833100", "", "100000", "100", "SH", "", "DFND", "", "100", "0", "0"] for i, x in enumerate(sub, 1)]
    z = zipped(tmp_path / "01sep2026-30nov2026_form13f.zip", {"SUBMISSION.tsv": tsv(SUB, sub), "COVERPAGE.tsv": tsv(COVER, cover), "INFOTABLE.tsv": tsv(INFO, info)})
    got = thirteenf.summarize([z], CUSIPS)["AAPL"]
    assert got["date"] == "2026-09-30" and got["prev"] is None and got["filers"] == 3


def test_pull_takes_the_newest_two_data_sets():
    spec = importlib.util.spec_from_file_location("pick_raw", ROOT / "scripts" / "pick_raw.py")
    pr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pr)
    s3 = {d: {} for d in pr.DATASETS}
    s3["sec-13f"] = {"20260901T0000Z": {"01jun2026-31aug2026_form13f.zip": 1},
                     "20261210T0000Z": {"01sep2026-30nov2026_form13f.zip": 1, "01dec2025-28feb2026_form13f.zip": 1}}
    want = {k: v for k, v in pr.pick(s3).items() if k.startswith("sec-13f/")}
    assert want == {"sec-13f/20260901T0000Z": {"01jun2026-31aug2026_form13f.zip"}, "sec-13f/20261210T0000Z": {"01sep2026-30nov2026_form13f.zip"}}


def test_build_script_writes_inst_and_handles_missing_raw(tmp_path, monkeypatch, capsys):
    raw, data = tmp_path / "raw", tmp_path / "derived/stock-lookup"
    folder = raw / "sec-13f" / "20261210T0000Z"
    folder.mkdir(parents=True)
    quarter(folder / "01jun2026-31aug2026_form13f.zip", old=True)
    quarter(folder / "01sep2026-30nov2026_form13f.zip")
    site = data / "site"
    site.mkdir(parents=True)
    (site / "index.json").write_text(json.dumps({"list": [["AAPL", "APPLE INC"], ["MSFT", "MICROSOFT CORP"]]}))
    for t in ("AAPL", "MSFT"):
        (site / f"{t}.json").write_text(json.dumps({"t": t}))
    pd.DataFrame({"table": ["stocks", "stocks", "stocks"], "isdelisted": ["N", "N", "N"], "ticker": ["AAPL", "GOOGL", "MSFT"],
                  "cusips": ["037833100", "02079K305", "594918104 594918104"]}).to_parquet(data / "tickers.parquet")
    monkeypatch.setattr(b13, "DATA", data)
    monkeypatch.setattr(thirteenf.stockapp, "RAW", raw)
    b13.main()
    a, m = json.loads((site / "AAPL.json").read_text()), json.loads((site / "MSFT.json").read_text())
    assert a["inst"]["value"] == 540000 and a["inst"]["filers"] == 3 and a["inst"]["prev"] == "2026-06-30"
    assert "inst" in m and m["inst"] is None
    monkeypatch.setattr(thirteenf.stockapp, "RAW", tmp_path / "missing-raw")
    (site / "AAPL.json").write_text(json.dumps({"t": "AAPL"}))
    b13.main()
    assert "no 13F data stored: institutions left out" in capsys.readouterr().out
    assert "inst" not in json.loads((site / "AAPL.json").read_text())


def test_ui_formatter():
    code = f"""globalThis.document={{}};const ui=require('fs').readFileSync({json.dumps(str(ROOT / 'web/ui.js'))},'utf8').split('// charts')[0].replace('"use strict";','');
      const src=require('fs').readFileSync({json.dumps(str(ROOT / 'web/inst.js'))},'utf8').replace('"use strict";','').replace('const INST','globalThis.INST');(0,eval)(ui+';'+src);
      const top=[['A',240000],['B',200000],['C',100000]];
      console.log(JSON.stringify([INST.concentration(top,540000),INST.share(240000,540000),INST.change(1200,1000,true),INST.change(300,null,true),INST.change(300,null,false),
        INST.changeText(1200,1000,true),INST.changeText(300,null,true),INST.changeText(300,null,false)]))"""
    got = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    assert got[0] == 1 and got[1] == pytest.approx(240000 / 540000) and got[2] == pytest.approx(.2)
    assert got[3] == "new" and got[4] is None and got[5] == "+20%" and got[6] == "New" and got[7] == "–"
