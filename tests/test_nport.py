"""Fetching the SEC's fund holdings (stockapp/nport.py), without the network."""
import pathlib
import sys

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
