"""FINRA short selling: settlement dates, both files read, and the figures built from them."""
import datetime as dt
import importlib.util
import pathlib
import zipfile

import pandas as pd

from stockapp import finra

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("bs", ROOT / "scripts" / "build_short.py")
bs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bs)

HEAD = "accountingYearMonthNumber|symbolCode|issueName|issuerServicesGroupExchangeCode|marketClassCode|currentShortPositionQuantity|previousShortPositionQuantity|stockSplitFlag|averageDailyVolumeQuantity|daysToCoverQuantity|revisionFlag|changePercent|changePreviousNumber|settlementDate"


def test_settlement_dates():
    d = finra.dates(dt.date(2026, 12, 23), 2)
    assert d[0][0] == dt.date(2026, 12, 15)                 # the 31st hasn't come yet
    assert d[1][0] == dt.date(2026, 11, 30) and d[2][:2] == [dt.date(2026, 11, 13), dt.date(2026, 11, 12)]   # the 15th was a Sunday, the 14th a Saturday
    assert all(x.weekday() < 5 for o in d for x in o)


def test_reads_both_files(tmp_path, monkeypatch):
    monkeypatch.setattr(finra.stockapp, "RAW", tmp_path)
    a, b = tmp_path / finra.DATASET / "20261201T0000Z", tmp_path / finra.DATASET / "20261222T0000Z"
    a.mkdir(parents=True), b.mkdir(parents=True)
    # older files leave the quotes out; newer ones quote every field
    (a / "shrt20261113.csv").write_text(HEAD + "\n20261113|BRK.B|Berkshire|NYSE|NYSE|100|90|||50|2.0|||20261113\n")
    q = lambda r: "|".join(f'"{x}"' for x in r.split("|"))
    (b / "shrt20261130.csv").write_text(q(HEAD) + "\n" + q("20261130|BRK.B|Berkshire|NYSE|NYSE|120|100|||40|3.0|||20261130") + "\n")
    with zipfile.ZipFile(b / "shvol.zip", "w") as z:
        z.writestr("CNMSshvol20261222.txt", "Date|Symbol|ShortVolume|ShortExemptVolume|TotalVolume|Market\n20261222|BRK/B|40|0|100|B,Q,N\n20261222|AAPL|5|0|10|B\n")
    i, v = finra.interest(), finra.volume()
    assert list(i.short) == [100, 120] and set(i.key) == {"BRKB"} and i.date.iloc[-1] == pd.Timestamp("2026-11-30")
    assert set(v.key) == {"BRKB", "AAPL"} and v[v.key == "BRKB"].short.iloc[0] == 40
    assert finra.held() == ({"20261113", "20261130"}, {"20261222"})


def test_figures():
    si = pd.DataFrame({"date": pd.to_datetime(["2026-11-13", "2026-11-30"]), "short": [100.0, 120.0], "cover": [2.0, 3.0]})
    s = bs.interest(si, 1000.0, pd.Timestamp("2026-11-30"))
    assert s["pct"] == .12 and s["chg"] == .2 and s["cover"] == 3 and s["hist"]["v"] == [100, 120]
    assert bs.interest(si, None, pd.Timestamp("2026-11-30"))["pct"] is None          # ADRs: no share count
    assert bs.interest(si, 1000.0, pd.Timestamp("2027-02-27")) is None                # nothing in the last 45 days
    days = pd.bdate_range("2026-01-01", periods=70)
    sv = pd.DataFrame({"date": days, "short": [40.0] * 50 + [60.0] * 20, "total": 100.0})
    r = bs.volume(sv)
    assert r["r20"] == .6 and abs(r["r63"] - (43 * 40 + 20 * 60) / 6300) < 1e-4 and r["months"]["end"][0] == "2026-01"
    assert bs.volume(sv.iloc[:10]) is None


def test_pull_takes_every_fetch():
    spec = importlib.util.spec_from_file_location("pick_raw", ROOT / "scripts" / "pick_raw.py")
    pr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pr)
    s3 = {d: {} for d in pr.DATASETS}
    s3["finra-short"] = {"20261223T2142Z": {"shrt20261130.csv": 1, "shvol.zip": 1}, "20261224T1000Z": {"shvol.zip": 1}}
    want = {k: v for k, v in pr.pick(s3).items() if k.startswith("finra-short/")}
    assert want == {"finra-short/20261223T2142Z": {"*"}, "finra-short/20261224T1000Z": {"*"}}
