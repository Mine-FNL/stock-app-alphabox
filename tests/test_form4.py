"""Insider trading: reading Form 4 (stockapp/form4.py) and the summary each company page gets (scripts/build_insiders.py)."""
import importlib.util
import pathlib

import pandas as pd

from stockapp import form4

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("bi", ROOT / "scripts" / "build_insiders.py")
bi = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bi)


def form(code="P", shares="1000", price="50.25", plan="0", owner="DOE JANE A", title="Chief Executive Officer", officer="1", kind="4", acc="0001234567-26-000001"):
    return f"""<SEC-DOCUMENT>
ACCESSION NUMBER:		{acc}
CONFORMED SUBMISSION TYPE:	4
FILED AS OF DATE:		20261215
<DOCUMENT>
<TYPE>4
<TEXT>
<XML>
<?xml version="1.0"?>
<ownershipDocument>
    <documentType>{kind}</documentType>
    <aff10b5One>{plan}</aff10b5One>
    <issuer><issuerCik>0000320193</issuerCik><issuerName>Acme</issuerName></issuer>
    <reportingOwner>
        <reportingOwnerId><rptOwnerCik>0001111111</rptOwnerCik><rptOwnerName>{owner}</rptOwnerName></reportingOwnerId>
        <reportingOwnerRelationship><isDirector>0</isDirector><isOfficer>{officer}</isOfficer><officerTitle>{title}</officerTitle></reportingOwnerRelationship>
    </reportingOwner>
    <nonDerivativeTable>
        <nonDerivativeTransaction>
            <securityTitle><value>Common Stock</value></securityTitle>
            <transactionDate><value>2026-12-12</value></transactionDate>
            <transactionCoding><transactionFormType>4</transactionFormType><transactionCode>{code}</transactionCode></transactionCoding>
            <transactionAmounts><transactionShares><value>{shares}</value></transactionShares><transactionPricePerShare><value>{price}</value></transactionPricePerShare>
                <transactionAcquiredDisposedCode><value>A</value></transactionAcquiredDisposedCode></transactionAmounts>
            <postTransactionAmounts><sharesOwnedFollowingTransaction><value>25000</value></sharesOwnedFollowingTransaction></postTransactionAmounts>
            <ownershipNature><directOrIndirectOwnership><value>D</value></directOrIndirectOwnership></ownershipNature>
        </nonDerivativeTransaction>
    </nonDerivativeTable>
</ownershipDocument>
</XML>
</TEXT>
</DOCUMENT>
</SEC-DOCUMENT>"""


def test_from_form():
    (r,) = form4.from_form("edgar/data/320193/0001234567-26-000001.txt", form())
    d = dict(zip(form4.COLS, r))
    assert d["acc"] == "0001234567-26-000001" and d["filed"] == "2026-12-15" and d["issuer"] == "320193" and d["owner_cik"] == "1111111"
    assert d["role"] == "Chief Executive Officer" and d["date"] == "2026-12-12" and d["code"] == "P"
    assert d["shares"] == 1000 and d["price"] == 50.25 and d["after"] == 25000 and d["direct"] is True and d["plan"] is False
    assert form4.from_form("x", form(kind="3")) == [] and form4.from_form("x", "no xml here") == []
    assert dict(zip(form4.COLS, form4.from_form("x", form(plan=""))[0]))["plan"] is None        # older forms don't say


def test_names_roles_dates():
    assert bi.person("COOK TIMOTHY D") == "Timothy D Cook" and bi.person("BERKSHIRE HATHAWAY INC") == "Berkshire Hathaway Inc"
    assert form4.role(True, False, False, None) == "Director" and form4.role(False, True, False, "CFO") == "CFO" and form4.role(False, False, True, "") == "Over 10% owner"
    assert form4.day("31-MAR-2026") == "2026-03-31" and form4.day("2026-03-31") == "2026-03-31" and form4.day("") is None


def trades(rows):
    t = pd.DataFrame(rows, columns=["acc", "date", "owner_cik", "code", "shares", "price", "plan"])
    t["date"] = pd.to_datetime(t.date)
    t["issuer"], t["owner"], t["role"], t["after"], t["filed"], t["ad"], t["direct"] = "320193", "DOE JANE", "Director", 100.0, None, "A", True
    return t


def test_summary_and_cluster():
    t = trades([["a1", "2026-12-01", "1", "P", 100, 10.0, None], ["a1", "2026-12-01", "1", "P", 100, 12.0, None],      # one form, two prices
                ["a2", "2026-12-05", "2", "P", 50, 10.0, None], ["a3", "2026-12-10", "3", "P", 10, 10.0, None],
                ["a4", "2026-11-01", "4", "S", 1000, 20.0, True], ["a5", "2026-10-01", "5", "S", 1000, 20.0, False],
                ["a6", "2026-12-01", "1", "A", 999, 0.0, None], ["a7", "2023-01-01", "1", "P", 5, 10.0, None]])         # an award, and too old
    s = bi.summary(t, pd.Timestamp("2026-12-20"))
    assert s["y"] == {"bought": 2800.0, "sold": 40000.0, "buyers": 3, "sellers": 2, "planned": 0.5}
    assert s["cluster"] == "2026-12-10"
    assert len(s["rows"]) == 5 and s["rows"][0][0] == "2026-12-10"
    one = next(r for r in s["rows"] if r[4] == 200)
    assert one[6] == 2200 and one[5] == 11 and one[9].endswith("/320193/a1/a1-index.htm")
    assert s["months"]["bought"][-1] == 2800 and s["months"]["sold"][-2] == 20000 and len(s["months"]["end"]) == 24
    assert bi.summary(trades([["a6", "2026-12-01", "1", "A", 999, 0.0, None]]), pd.Timestamp("2026-12-20")) is None
    assert bi.cluster(trades([["a", "2026-01-01", "1", "P", 1, 1, None], ["b", "2026-03-01", "2", "P", 1, 1, None], ["c", "2026-05-01", "3", "P", 1, 1, None]])) is None


def test_pull_picks_each_quarter_once():
    spec = importlib.util.spec_from_file_location("pick_raw", ROOT / "scripts" / "pick_raw.py")
    pr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pr)
    s3 = {d: {} for d in pr.DATASETS}
    s3["sec-form4"] = {"20261223T2122Z": {"2026q2_form345.zip": 1, "2026q3_form345.zip": 1, "recent.zip": 1, "manifest.json": 1},
                       "20270120T1000Z": {"2026q3_form345.zip": 1, "recent.zip": 1}}
    want = {k: v for k, v in pr.pick(s3).items() if k.startswith("sec-form4/")}
    assert want == {"sec-form4/20261223T2122Z": {"2026q2_form345.zip", "recent.zip"}, "sec-form4/20270120T1000Z": {"2026q3_form345.zip", "recent.zip"}}
