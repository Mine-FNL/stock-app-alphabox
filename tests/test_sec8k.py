"""The SEC 8-K fetch (stockapp/sec8k.py) against a stand-in for the SEC, its rules for what an 8.01 filing was, and the build's join
of 8-Ks to each company's filings (scripts/build_stock_pages.py edgar)."""
import gzip
import importlib.util
import json
import pathlib

import pytest

from stockapp import sec8k

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("bsp", ROOT / "scripts" / "build_stock_pages.py")
bsp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bsp)

DOC = b"""<html><head><title>8-K</title></head><body><div style="display:none"><ix:header>hidden facts</ix:header></div>
<p>UNITED STATES SECURITIES AND EXCHANGE COMMISSION</p><p>FORM 8-K</p>
<p><b>Item&nbsp;8.01. Other Events.</b></p><p>On December 1, 2026, the Board of Directors of Acme Corp. declared a quarterly cash dividend
of $0.25 per share, payable January 15, 2027 to holders of record on December 31, 2026.</p>
<p><b>Item 9.01 Financial Statements and Exhibits.</b></p><p>(d) Exhibits</p><p>SIGNATURES</p></body></html>"""
POINTER = b"""<p>Item 8.01 Other Events.</p><p>On December 2, 2026, the Company issued a press release, a copy of which is attached as Exhibit 99.1.</p>
<p>Item 9.01 Financial Statements and Exhibits.</p>"""
PRESS = b"<p>Acme Announces Pricing of $500 Million of 5.25% Senior Notes due 2036</p>"


def test_plain_and_item801():
    t = sec8k.plain(DOC)
    assert "hidden facts" not in t and "8-K" not in t.split("\n")[0]
    body = sec8k.item801(t)
    assert body.startswith("On December 1, 2026") and "Item 9.01" not in body and "Exhibits" not in body
    assert sec8k.item801("no heading here at all") == "no heading here at all"


def test_pointer_and_exhibit():
    assert sec8k.pointer(sec8k.item801(sec8k.plain(POINTER)))
    assert not sec8k.pointer("x" * 2000)
    idx = {"directory": {"item": [{"name": "acme-20261202.htm"}, {"name": "ex99-1.htm"}, {"name": "ex99-1.jpg"}, {"name": "0001-index.json"}]}}
    assert sec8k.exhibit_name(idx) == "ex99-1.htm"
    assert sec8k.exhibit_name({"directory": {"item": [{"name": "a.htm"}]}}) is None


@pytest.mark.parametrize("text, want", [
    ("the Board declared a quarterly cash dividend of $0.25 per share", "Dividend declared"),
    ("announced that its board authorized a share repurchase program of up to $1 billion", "Share buyback"),
    ("the Company completed its offering of $750 million aggregate principal amount of 4.5% Senior Notes due 2031", "Notes offering"),
    ("delivered a notice of redemption for all of its outstanding 6.0% notes", "Notes redemption"),
    ("entered into an equity distribution agreement for an at-the-market offering", "Share offering"),
    ("is filing the opinion of Latham & Watkins LLP as Exhibit 5.1 to the Registration Statement", "Offering paperwork"),
    ("the waiting period under the Hart-Scott-Rodino Act expired for the proposed merger", "Merger update"),
    ("a putative class action complaint was filed against the Company", "Lawsuit or settlement"),
    ("announced positive topline results from its Phase 3 clinical trial", "FDA or trial news"),
    ("the Company held approximately 640,000 bitcoin", "Crypto holdings"),
    ("will present at the J.P. Morgan Healthcare Conference; the presentation slides are attached", "Investor presentation"),
    ("the Board set the date of the 2027 annual meeting of stockholders", "Annual meeting"),
    ("nothing that any rule knows about", None),
])
def test_kind(text, want):
    assert sec8k.kind(text) == want


def test_kind_falls_back_to_the_press_release():
    assert sec8k.kind("issued a press release attached as Exhibit 99.1", "Pricing of $500 Million of 5.25% Senior Notes due 2036") == "Notes offering"
    assert sec8k.kind(None, None) is None


def fake_sec(pages: dict[str, bytes]):
    asked = []

    def get(url):
        asked.append(url)
        if url not in pages:
            raise sec8k.Gone(url)
        return pages[url]
    return get, asked


def test_one_company():
    a = "https://www.sec.gov/Archives/edgar/data/123/"
    hist = {"filings": {"recent": {"accessionNumber": ["0000123-26-000002", "0000123-26-000001", "0000123-26-000003"],
                                   "filingDate": ["2026-12-02", "2026-12-01", "2026-11-01"], "reportDate": ["2026-12-02", "2026-11-30", ""],
                                   "primaryDocument": ["p.htm", "d.htm", "r.htm"], "items": ["8.01,9.01", "8.01", "2.02,9.01"]}, "files": []}}
    get, asked = fake_sec({
        "https://data.sec.gov/submissions/CIK0000000123.json": json.dumps(hist).encode(),
        a + "000012326000001/d.htm": DOC, a + "000012326000002/p.htm": POINTER,
        a + "000012326000002/index.json": json.dumps({"directory": {"item": [{"name": "ex99-1.htm"}]}}).encode(),
        a + "000012326000002/ex99-1.htm": PRESS})
    recs, docs = sec8k.one_company(get, "123", [("0000123-26-000001", "2026-12-01"), ("0000123-26-000002", "2026-12-02"), ("0000123-26-000003", "2026-11-01")])
    r = {x["acc"]: x for x in recs}
    assert r["0000123-26-000001"]["items"] == ["8.01"] and r["0000123-26-000001"]["report"] == "2026-11-30"
    assert sec8k.kind(r["0000123-26-000001"]["text"]) == "Dividend declared" and "exhibit" not in r["0000123-26-000001"]
    assert "Senior Notes" in r["0000123-26-000002"]["exhibit"]
    assert "text" not in r["0000123-26-000003"] and r["0000123-26-000003"]["report"] is None       # an earnings 8-K: items only
    assert sorted(n for n, _ in docs) == ["123/0000123-26-000001/d.htm", "123/0000123-26-000002/ex99-1.htm", "123/0000123-26-000002/p.htm"]
    assert all("sec.gov" in u for u in asked) and not any("000012326000003" in u for u in asked)


def test_wanted_skips_stored_and_other_forms(monkeypatch):
    import datetime as dt
    today = dt.date.today()
    y, q = today.year, (today.month - 1) // 3 + 1
    d = f"{today:%Y-%m-%d}"
    idx = (f"8-K   ACME CORP   123   {d}   edgar/data/123/0000123-26-000001.txt\n"
           f"8-K   ACME CORP   123   {d}   edgar/data/123/0000123-26-000002.txt\n"
           f"8-K/A ACME CORP   123   {d}   edgar/data/123/0000123-26-000004.txt\n"
           f"8-K   OTHER CO    999   {d}   edgar/data/999/0000999-26-000001.txt\n").encode()
    get, _ = fake_sec({f"{sec8k.ARCHIVE}edgar/full-index/{y}/QTR{q}/form.gz": gzip.compress(idx)})
    assert sec8k.wanted(get, 5, {"123"}, {"0000123-26-000002"}) == {"123": [("0000123-26-000001", d)]}


def test_edgar_join():
    other = bsp.CODES["81"]
    c = {"sec": "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0000000123", "events": [
        ["2026-12-01", [other], False, "8-K"],                         # two 8-Ks that day: the 8.01-only one is meant
        ["2026-11-30", [bsp.CODES["22"]], False, "8-K"],               # dated by the event: matched by its report date
        ["2026-11-01", [bsp.CODES["35"]], False, "13D"],               # not an 8-K
        ["2026-10-01", [other], False, "8-K"]]}                        # nothing on record
    recs = [{"cik": "123", "acc": "0000123-26-000001", "filed": "2026-12-01", "report": "2026-12-01", "items": ["8.01"], "text": "declared a quarterly dividend"},
            {"cik": "123", "acc": "0000123-26-000002", "filed": "2026-12-01", "report": "2026-12-01", "items": ["5.02"]},
            {"cik": "123", "acc": "0000123-26-000009", "filed": "2026-12-02", "report": "2026-11-30", "items": ["2.02", "9.01"]}]
    assert bsp.edgar({"ACME": c}, recs) == 1
    e = c["events"]
    assert e[0][1] == ["Dividend declared"] and e[0][4].endswith("/123/000012326000001/0000123-26-000001-index.htm")
    assert e[1][4].endswith("0000123-26-000009-index.htm") and e[1][1] == [bsp.CODES["22"]]
    assert len(e[2]) == 4 and len(e[3]) == 4 and e[3][1] == [other]


def test_fetch_end_to_end(tmp_path, monkeypatch):
    import datetime as dt
    monkeypatch.setattr(sec8k.stockapp, "RAW", tmp_path)
    monkeypatch.setattr(sec8k, "companies", lambda: {"123", "456"})
    today = dt.date.today()
    y, q = today.year, (today.month - 1) // 3 + 1
    d1, d2 = f"{today:%Y-%m-%d}", f"{today - dt.timedelta(days=1):%Y-%m-%d}"
    idx = (f"8-K   ACME CORP   123   {d2}   edgar/data/123/0000123-26-000001.txt\n"
           f"8-K   BETA INC    456   {d1}   edgar/data/456/0000456-26-000001.txt\n").encode()
    hist = lambda acc, d, items: json.dumps({"filings": {"recent": {"accessionNumber": [acc], "filingDate": [d], "reportDate": [d],
                                                                    "primaryDocument": ["d.htm"], "items": [items]}, "files": []}}).encode()
    get, _ = fake_sec({f"{sec8k.ARCHIVE}edgar/full-index/{y}/QTR{q}/form.gz": gzip.compress(idx),
                       "https://data.sec.gov/submissions/CIK0000000123.json": hist("0000123-26-000001", d2, "8.01"),
                       "https://data.sec.gov/submissions/CIK0000000456.json": hist("0000456-26-000001", d1, "2.02,9.01"),
                       "https://www.sec.gov/Archives/edgar/data/123/000012326000001/d.htm": DOC})
    folder = sec8k.fetch(30, 5, workers=2, get=get)
    recs = sec8k.records()
    assert folder.parent == tmp_path / "sec-8k" and len(recs) == 2
    assert sec8k.kind(next(r for r in recs if r["cik"] == "123")["text"]) == "Dividend declared"
    assert sec8k.fetch(30, 5, workers=2, get=get) is None          # all stored: nothing asked again
