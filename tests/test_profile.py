"""Company profiles: parsing Yahoo's info, fetching into one gzipped raw file, building "prof" into each company JSON, and the
Profile screen's formatting (stockapp/profile.py, scripts/build_profile.py, web/profile.js)."""
import gzip
import importlib.util
import json
import pathlib
import shutil
import subprocess
import zipfile

import pytest

from stockapp import profile as P

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("bp", ROOT / "scripts" / "build_profile.py")
bp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bp)

INFO = {
    "longBusinessSummary": "  Apple Inc. designs and sells things.\nIt also sells services. ",
    "fullTimeEmployees": 167000,
    "address1": "One Apple Park Way", "address2": None, "city": "Cupertino", "state": "CA", "zip": "95014", "country": "United States",
    "website": "https://www.apple.com", "irWebsite": "http://investor.apple.com/", "phone": "(408) 996-1010", "fax": "   ",
    "financialCurrency": "USD", "currency": "USD",
    "companyOfficers": [
        {"name": "Mr. Timothy  Cook", "title": "CEO & Director", "age": 65, "yearBorn": 1960, "fiscalYear": 2025, "totalPay": 16759518,
         "exercisedValue": 0, "unexercisedValue": 0},
        {"name": None, "title": "Ignored"},
        {"name": "Ms. Jane Doe", "title": None, "age": None, "totalPay": None},
        "bad",
    ],
    "auditRisk": 2, "boardRisk": 3, "compensationRisk": 6, "shareHolderRightsRisk": 1, "overallRisk": 1,
    "governanceEpochDate": 1796083200, "compensationAsOfEpochDate": 1767139200,
    "sector": "Technology", "industry": "Consumer Electronics", "founded": None,
}


def test_extract_keeps_profile_fields_and_handles_nulls():
    p = P.extract(INFO)
    assert p["description"] == "Apple Inc. designs and sells things. It also sells services."
    assert p["employees"] == 167000 and p["currency"] == "USD"
    assert p["address1"] == "One Apple Park Way" and p["city"] == "Cupertino" and p["state"] == "CA"
    assert p["zip"] == "95014" and p["country"] == "United States"
    assert "address2" not in p and "fax" not in p                     # empty or null fields are left out
    assert p["website"] == "https://www.apple.com" and p["phone"] == "(408) 996-1010"
    assert p["officers"] == [
        {"name": "Mr. Timothy Cook", "title": "CEO & Director", "age": 65, "yearBorn": 1960, "fiscalYear": 2025, "totalPay": 16759518},
        {"name": "Ms. Jane Doe", "title": None, "age": None, "yearBorn": None, "fiscalYear": None, "totalPay": None}]
    assert p["risks"] == {"audit": 2, "board": 3, "compensation": 6, "shareholder_rights": 1, "overall": 1}
    assert p["governance_as_of"] == "2026-12-01" and p["pay_as_of"] == "2025-12-31"
    assert "founded" not in p and "sector" not in p                   # not returned / already on the page from Sharadar


def test_extract_rejects_bad_values_and_empty_info():
    bad = {"longBusinessSummary": 5, "fullTimeEmployees": "many", "companyOfficers": [{"name": ""}, None],
           "auditRisk": 11, "boardRisk": "x", "compensationRisk": True, "shareHolderRightsRisk": 0, "overallRisk": -1,
           "governanceEpochDate": "bad", "compensationAsOfEpochDate": None, "website": "   "}
    assert P.extract(bad) == {} and not P.has_profile(P.extract(bad))
    assert P.extract(None) == {} and P.extract([]) == {}
    assert P.extract({"companyOfficers": [{"name": "A", "totalPay": 12.5, "age": 0, "yearBorn": 1800}]})["officers"][0] == \
        {"name": "A", "title": None, "age": None, "yearBorn": None, "fiscalYear": None, "totalPay": 12.5}
    assert P.epoch_date(0) is None and P.epoch_date(99999999999) is None
    assert P.symbol("BRK.B") == "BRK-B" and P.symbol(" aapl ") == "AAPL"


def test_listed_reads_newest_tickers(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    folder = raw / "sharadar" / "20260101T0000Z"
    folder.mkdir(parents=True)
    with zipfile.ZipFile(folder / "tickers.zip", "w") as z:
        z.writestr("tickers.csv", "table,ticker,isdelisted\nstocks,AAPL,N\nstocks,OLD,Y\nSEP,SPY,N\nstocks,BRK.B,N\n")
    monkeypatch.setattr(P.stockapp, "RAW", raw)
    assert P.listed() == ["AAPL", "BRK.B"]


def test_fetch_stores_profiles_with_retries_and_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(P.stockapp, "RAW", tmp_path / "raw")
    monkeypatch.setattr(P.time, "sleep", lambda s: None)
    calls = {}

    def get(sym):
        calls[sym] = calls.get(sym, 0) + 1
        if sym == "BAD":
            raise ConnectionError("down")
        if sym == "EMPTY":
            return {"quoteType": "NONE"}
        if sym == "FLAKY" and calls[sym] == 1:
            raise ValueError("try again")
        if sym == "BRK-B":
            return {"longBusinessSummary": "Berkshire Hathaway Inc.", "companyOfficers": [{"name": "Mr. Gregory Abel", "title": "CEO"}]}
        return {"longBusinessSummary": f"{sym} makes things.", "fullTimeEmployees": 100}

    folder = P.fetch(tickers=["AAPL", "BRK.B", "FLAKY", "BAD", "EMPTY"], workers=2, retries=2, get=get, progress=0)
    assert folder == tmp_path / "raw" / "yahoo-profile" / folder.name
    raw = (folder / "profiles.json.gz").read_bytes()
    assert len(raw) < 2000                                            # gzipped, compact
    data = json.loads(gzip.decompress(raw))
    assert data["source"] == "Yahoo Finance" and data["partial"] is False
    assert set(data["profiles"]) == {"AAPL", "BRK.B", "FLAKY"} and data["missing"] == ["BAD", "EMPTY"]
    assert data["profiles"]["BRK.B"]["description"] == "Berkshire Hathaway Inc."
    assert data["profiles"]["BRK.B"]["officers"][0]["name"] == "Mr. Gregory Abel"
    assert data["coverage"] == {"tickers": 5, "profiles": 3, "description": 3, "employees": 2, "officers": 1, "governance": 0}
    assert calls == {"AAPL": 1, "BRK-B": 1, "FLAKY": 2, "BAD": 2, "EMPTY": 2}
    man = json.loads((folder / "manifest.json").read_text())
    f = man["files"]["profiles.json.gz"]
    assert len(f["sha256"]) == 64 and f["source"].endswith("profiles.json.gz")


def test_fetch_saves_partial_on_interruption(tmp_path, monkeypatch):
    monkeypatch.setattr(P.stockapp, "RAW", tmp_path / "raw")
    monkeypatch.setattr(P.time, "sleep", lambda s: None)

    def get(sym):
        if sym == "BOOM":
            raise KeyboardInterrupt
        return {"longBusinessSummary": "Apple Inc."}

    with pytest.raises(KeyboardInterrupt):
        P.fetch(tickers=["AAPL", "BOOM"], workers=1, retries=1, get=get, progress=0)
    found = list((tmp_path / "raw" / "yahoo-profile").glob("*/profiles.json.gz"))
    assert len(found) == 1
    data = json.loads(gzip.decompress(found[0].read_bytes()))
    assert data["partial"] is True and set(data["profiles"]) == {"AAPL"}


def test_cap_and_address():
    assert bp.cap("  a   word  ") == "a word" and bp.cap(None) is None and bp.cap("") is None
    long = "word " * 400
    got = bp.cap(long, 1200)
    assert len(got) <= 1200 and got.endswith("…") and " …" not in got and not got[:-1].endswith("wor")
    assert bp.cap("short text", 1200) == "short text"
    assert bp.address({"address1": "One Apple Park Way", "address2": "Suite 1", "city": "Cupertino", "state": "CA", "zip": "95014", "country": "United States"}) == \
        "One Apple Park Way, Suite 1, Cupertino, CA 95014, United States"
    assert bp.address({"address1": "Dietmar-Hopp-Allee 16", "city": "Walldorf", "country": "Germany"}) == "Dietmar-Hopp-Allee 16, Walldorf, Germany"
    assert bp.address({}) is None


def test_pack_caps_officers_and_keeps_missing_as_null():
    info = dict(INFO)
    info["companyOfficers"] = [{"name": f"Person {i}", "title": f"Role {i}", "age": 40 + i, "totalPay": 1000 * i} for i in range(15)]
    raw = P.extract(info)
    raw["description"] = "A long description. " * 100
    rec = bp.pack(raw, "2026-12-24")
    assert rec["asof"] == "2026-12-24" and len(rec["desc"]) <= 1200 and rec["desc"].endswith("…")
    assert rec["employees"] == 167000 and rec["website"] == "https://www.apple.com"
    assert rec["address"] == "One Apple Park Way, Cupertino, CA 95014, United States"
    assert rec["currency"] == "USD" and len(rec["officers"]) == 12
    assert rec["officers"][0] == ["Person 0", "Role 0", 40, 0]
    assert rec["risks"] == {"audit": 2, "board": 3, "compensation": 6, "shareholder_rights": 1, "overall": 1}
    sparse = bp.pack({"description": "Hi", "officers": [{"name": "A", "title": None, "age": None, "totalPay": None}]}, "2026-01-01")
    assert sparse["employees"] is None and sparse["address"] is None and sparse["website"] is None and sparse["risks"] is None
    assert sparse["officers"] == [["A", None, None, None]]
    assert bp.pack(None, "2026-01-01") is None and bp.pack({}, "2026-01-01") is None


def test_build_adds_prof_and_nulls_missing(tmp_path, monkeypatch):
    site = tmp_path / "stock-lookup" / "site"
    site.mkdir(parents=True)
    ix = {"list": [["AAPL", "APPLE INC", "Tech", 1e12], ["KO", "COCA COLA", "Drinks", 2e11], ["ZZZ", "NO FILE", "", 0]]}
    (site / "index.json").write_text(json.dumps(ix))
    for t in ("AAPL", "KO"):
        (site / f"{t}.json").write_text(json.dumps({"t": t, "name": t}))
    raw = tmp_path / "raw" / "yahoo-profile" / "20261224T100000Z"
    raw.mkdir(parents=True)
    payload = {"fetched": "2026-12-24T10:00:00+00:00", "profiles": {"AAPL": {
        "description": "Apple makes things. " * 100, "employees": 167000, "address1": "One Apple Park Way", "city": "Cupertino", "state": "CA",
        "zip": "95014", "country": "United States", "website": "https://www.apple.com", "currency": "USD",
        "officers": [{"name": "Mr. Timothy Cook", "title": "CEO", "age": 65, "totalPay": 16759518}], "risks": {"audit": 2, "overall": 1}}}}
    (raw / "profiles.json.gz").write_bytes(gzip.compress(json.dumps(payload).encode()))
    monkeypatch.setattr(bp, "DATA", tmp_path / "stock-lookup")
    monkeypatch.setattr(bp.stockapp, "RAW", tmp_path / "raw")
    bp.main()
    a = json.loads((site / "AAPL.json").read_text())["prof"]
    assert a["asof"] == "2026-12-24" and len(a["desc"]) <= 1200 and a["employees"] == 167000
    assert a["address"] == "One Apple Park Way, Cupertino, CA 95014, United States"
    assert a["officers"] == [["Mr. Timothy Cook", "CEO", 65, 16759518]]
    assert a["risks"] == {"audit": 2, "overall": 1}
    assert json.loads((site / "KO.json").read_text())["prof"] is None
    assert not (site / "ZZZ.json").exists()


def test_build_without_raw_leaves_site_alone(tmp_path, monkeypatch, capsys):
    site = tmp_path / "stock-lookup" / "site"
    site.mkdir(parents=True)
    (site / "index.json").write_text(json.dumps({"list": [["AAPL", "APPLE INC", "Tech", 1e12]]}))
    before = json.dumps({"t": "AAPL", "name": "APPLE INC"})
    (site / "AAPL.json").write_text(before)
    monkeypatch.setattr(bp, "DATA", tmp_path / "stock-lookup")
    monkeypatch.setattr(bp.stockapp, "RAW", tmp_path / "raw")
    bp.main()
    assert "no profiles stored: profile data left out" in capsys.readouterr().out
    assert (site / "AAPL.json").read_text() == before


def test_pick_raw_takes_newest_profile_folder():
    spec = importlib.util.spec_from_file_location("pick_raw", ROOT / "scripts" / "pick_raw.py")
    pr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pr)
    s3 = {d: {} for d in pr.DATASETS}
    assert "yahoo-profile" in s3
    s3["yahoo-profile"] = {"20261201T0000Z": {"profiles.json.gz": 1, "manifest.json": 2},
                           "20261208T0000Z": {"profiles.json.gz": 1, "manifest.json": 2}}
    want = {k: v for k, v in pr.pick(s3).items() if k.startswith("yahoo-profile/")}
    assert want == {"yahoo-profile/20261208T0000Z": {"*"}}


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_js_formatting():
    # ui.js supplies has/big/usd/day in the browser; the same helpers in one line for node
    ui = ("const has=v=>v!=null&&isFinite(v),neg=t=>String(t).replace(/^-/,'−');"
          "const big=v=>{if(!has(v))return '–';const a=Math.abs(v),u=a>=1e12?[1e12,'T']:a>=1e9?[1e9,'B']:a>=1e6?[1e6,'M']:a>=1e3?[1e3,'K']:[1,''];"
          "const x=v/u[0];return neg(x.toFixed(Math.abs(x)>=100||u[0]===1?0:Math.abs(x)>=10?1:2))+u[1];};"
          "const usd=v=>has(v)?neg(v<0?'-$':'$')+big(Math.abs(v)):'–';")
    js = (ui + f"const P=require({json.dumps(str(ROOT / 'web' / 'profile.js'))});"
          "console.log(JSON.stringify([P.money(16759518,'USD'),P.money(5912559,'EUR'),P.money(null,'USD'),P.money(0,'USD'),"
          "P.employees(167000),P.employees(null),P.age(65),P.age(null)]));")
    out = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)
    assert out == ["$16.8M", "5.91M EUR", "–", "$0", "167,000", "–", "65", "–"]
