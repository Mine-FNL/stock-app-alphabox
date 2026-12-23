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


def test_fetch_stores_everything_and_only_asks_the_sec(monkeypatch, tmp_path):
    buf = io.BytesIO()
    zipfile.ZipFile(buf, "w").close()
    buf = b"PK" + buf.getvalue()[2:]
    asked = []

    def serve(req, timeout):
        u = req.full_url
        asked.append(u)
        return io.BytesIO(b'<a href="/files/x/2026q3_nport.zip">' if u == nport.PAGE else gzip.compress(INDEX.encode()) if u.endswith(".gz") else buf if u.endswith(".zip") else b"sheet")
    monkeypatch.setenv("SEC_CONTACT", "someone@example.com")
    monkeypatch.setattr(nport.urllib.request, "urlopen", serve)
    monkeypatch.setattr(nport.time, "sleep", lambda s: None)
    monkeypatch.setattr(nport.stockapp, "RAW", tmp_path)
    monkeypatch.setattr(nport, "issuers", lambda: {"1326801"})
    folder = nport.fetch()
    assert {p.name for p in folder.iterdir()} >= {"2026q3_nport.zip", "nport_readme.pdf", "term-sheets.zip", "manifest.json"} and len(list(folder.glob("form-*.gz"))) == 8
    assert zipfile.ZipFile(folder / "term-sheets.zip").namelist() == ["edgar/data/1326801/0001193125-26-447522.txt"]
    assert all(u.startswith("https://www.sec.gov/") for u in asked) and "example.com" not in "".join(p.read_text(errors="ignore") for p in folder.iterdir())
