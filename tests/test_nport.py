"""Fetching the SEC's fund holdings (stockapp/nport.py), without the network."""
import datetime as dt
import gzip
import io
import pathlib
import sys
import zipfile

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from stockapp import nport  # noqa: E402


def test_newest_quarter():
    page = '<a href="/files/dera/data/form-n-port-data-sets/2025q4_nport.zip">x</a> <a href="/files/dera/data/form-n-port-data-sets/2026q3_nport.zip">y</a> <a href="/files/other.zip">z</a>'
    assert nport.newest(page) == "https://www.sec.gov/files/dera/data/form-n-port-data-sets/2026q3_nport.zip"


def test_no_contact_no_request(monkeypatch):
    monkeypatch.delenv("SEC_CONTACT", raising=False)
    monkeypatch.setattr(nport.urllib.request, "urlopen", lambda *a, **k: pytest.fail("asked the network"))
    with pytest.raises(SystemExit, match="SEC_CONTACT"):
        nport.fetch()


INDEX = """Form Type   Company Name                                                  CIK         Date Filed  File Name
---------------------------------------------------------------------------------------------------------------------------------------------
424B2            Some  Bank Corp                                               19617       2026-11-03  edgar/data/19617/0001-26-1.txt
FWP              Meta Platforms, Inc.                                          1326801     2026-11-03  edgar/data/1326801/0001193125-26-447522.txt
FWP              Some  Bank Corp                                               19617       2026-11-03  edgar/data/19617/0001-26-2.txt
"""


def test_filing_index():
    rows = nport.listing(INDEX)
    assert [r[:3] for r in rows] == [("424B2", "19617", "2026-11-03"), ("FWP", "1326801", "2026-11-03"), ("FWP", "19617", "2026-11-03")]
    assert nport.quarters(dt.date(2026, 2, 1), 3) == [(2026, 1), (2025, 4), (2025, 3)]


def test_fetch_stores_only_what_is_new_and_only_asks_the_sec(monkeypatch, tmp_path):
    buf = io.BytesIO()
    zipfile.ZipFile(buf, "w").close()
    buf = b"PK" + buf.getvalue()[2:]
    asked, index = [], [INDEX]

    def serve(req, timeout):
        u = req.full_url
        asked.append(u)
        return io.BytesIO(b'<a href="/files/x/2026q3_nport.zip">' if u == nport.PAGE else gzip.compress(index[0].encode()) if u.endswith(".gz") else buf if u.endswith(".zip") else b"sheet")
    monkeypatch.setenv("SEC_CONTACT", "someone@example.com")
    monkeypatch.setattr(nport.urllib.request, "urlopen", serve)
    monkeypatch.setattr(nport.time, "sleep", lambda s: None)
    monkeypatch.setattr(nport.stockapp, "RAW", tmp_path)
    monkeypatch.setattr(nport, "issuers", lambda: {"1326801"})
    times = iter(["20261201T0000Z", "20261208T0000Z"])
    monkeypatch.setattr(nport.stockapp, "captured_now", lambda: next(times))
    first = nport.fetch()
    assert {p.name for p in first.iterdir()} == {"2026q3_nport.zip", "nport_readme.pdf", "term-sheets.zip", "manifest.json"}
    assert nport.stored() == {"edgar/data/1326801/0001193125-26-447522.txt"}
    asked.clear()
    index[0] = INDEX.replace("447522", "500000") + INDEX.splitlines()[3] + "\n"        # one new sheet beside the stored one
    second = nport.fetch()
    assert {p.name for p in second.iterdir()} == {"term-sheets.zip", "manifest.json"} and nport.holdings().parent == first
    assert zipfile.ZipFile(second / "term-sheets.zip").namelist() == ["edgar/data/1326801/0001193125-26-500000.txt"] and not any(u.endswith((".zip", "447522.txt")) for u in asked)
    assert all(u.startswith("https://www.sec.gov/") for u in asked) and "example.com" not in "".join(p.read_text(errors="ignore") for p in tmp_path.rglob("*") if p.is_file())


def test_the_pull_takes_the_newest_quarter_and_every_batch_of_sheets():
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
    import pick_raw
    none = {d: {} for d in pick_raw.DATASETS}
    s3 = {**none, "sec-nport": {"20260901T0000Z": {"2026q2_nport.zip": 1, "term-sheets.zip": 1, "form-2026q2.gz": 1}, "20261001T0000Z": {"2026q3_nport.zip": 1, "term-sheets.zip": 1}, "20261008T0000Z": {"term-sheets.zip": 1}}}
    assert pick_raw.pick(s3) == {"sec-nport/20260901T0000Z": {"term-sheets.zip"}, "sec-nport/20261001T0000Z": {"2026q3_nport.zip".replace("2026q3", "*"), "term-sheets.zip"}, "sec-nport/20261008T0000Z": {"term-sheets.zip"}}
    assert pick_raw.pick(none) == {}


def test_companies_come_from_the_raw_table_before_anything_is_built(monkeypatch, tmp_path):
    raw = tmp_path / "raw/sharadar/20260101T0000Z"
    raw.mkdir(parents=True)
    link = "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=000"
    with zipfile.ZipFile(raw / "tickers.zip", "w") as z:
        z.writestr("t.csv", "table,ticker,isdelisted,sector,secfilings\n" + "".join(f"{a},{t},{d},{s},{link + n if n else ''}\n" for a, t, d, s, n in [
            ("stocks", "META", "N", "Communication Services", "1326801"), ("stocks", "JPM", "N", "Financial Services", "19617"), ("stocks", "OLD", "Y", "Energy", "5"), ("fundamentals", "X", "N", "Energy", "6"), ("stocks", "NA", "N", "Energy", "")]))
    monkeypatch.setattr(nport.stockapp, "RAW", tmp_path / "raw")
    monkeypatch.setattr(nport.stockapp, "DERIVED", tmp_path / "nothing")
    assert nport.issuers() == {"1326801"}
