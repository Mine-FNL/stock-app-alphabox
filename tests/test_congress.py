"""Congressional trading: reading the stored disclosures and the figures built for companies and the home page."""
import importlib.util
import pathlib

import pandas as pd

from stockapp import congress

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("bc", ROOT / "scripts" / "build_congress.py")
bc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bc)


def test_events_keeps_current_member_versions(tmp_path, monkeypatch):
    monkeypatch.setattr(congress.stockapp, "RAW", tmp_path)
    folder = tmp_path / "congress-trades" / "20261224T0000Z"
    folder.mkdir(parents=True)
    d = pd.DataFrame([
        {"eventId": "e1", "chamber": "house", "displayName": "Jane Doe", "memberId": "D000001", "owner": "spouse", "action": "purchase",
         "partialSale": False, "transactionDate": "2026-12-01", "availableAt": "2026-12-10T12:00:00", "supersededAt": pd.NaT,
         "ticker": "aapl", "assetDescription": "Apple", "amountLow": 1001, "amountHigh": 15000, "sourceUrl": "u1", "identitySource": "legislators"},
        {"eventId": "e1", "chamber": "house", "displayName": "Jane Doe", "memberId": "D000001", "owner": "spouse", "action": "purchase",
         "partialSale": False, "transactionDate": "2026-12-01", "availableAt": "2026-12-10T12:00:00", "supersededAt": "2026-12-15T00:00:00",
         "ticker": "aapl", "assetDescription": "Apple", "amountLow": 1001, "amountHigh": 15000, "sourceUrl": "u1", "identitySource": "legislators"},
        {"eventId": "e2", "chamber": "senate", "displayName": "Not A Member", "memberId": "", "owner": "self", "action": "sale",
         "partialSale": True, "transactionDate": "2026-12-03", "availableAt": "2026-12-20T00:00:00", "supersededAt": pd.NaT,
         "ticker": "MSFT", "assetDescription": "Microsoft", "amountLow": 15001, "amountHigh": 50000, "sourceUrl": "u2", "identitySource": "non_member"},
    ])
    d.to_parquet(folder / "events-2026.parquet")
    got = congress.events()
    assert len(got) == 1 and got.eventId.iloc[0] == "e1" and got.ticker.iloc[0] == "AAPL"
    assert f"{got.transactionDate.iloc[0]:%Y-%m-%d}" == "2026-12-01" and f"{got.filed.iloc[0]:%Y-%m-%d}" == "2026-12-10"


def sample():
    t = pd.DataFrame([
        ["a", "D000001", "Jane Doe", "house", "self", "purchase", "2026-12-10", "2026-12-15", "AAPL", 1001, 15000, "u1"],
        ["b", "D000002", "John Roe", "senate", "spouse", "sale", "2026-12-12", "2026-12-18", "AAPL", 15001, 50000, "u2"],
        ["c", "D000001", "Jane Doe", "house", "joint", "purchase", "2025-12-01", "2025-12-20", "AAPL", 1001, 15000, "u3"],
        ["d", "D000001", "Jane Doe", "house", "self", "purchase", "2024-01-01", "2024-01-20", "AAPL", 1001, 15000, "u4"],
        ["e", "D000003", "Amy Poe", "house", "self", "exchange", "2026-12-11", "2026-12-15", "MSFT", 1001, 15000, "u5"],
    ], columns=["eventId", "memberId", "displayName", "chamber", "owner", "action", "transactionDate", "filed", "ticker", "amountLow", "amountHigh", "sourceUrl"])
    t["transactionDate"], t["filed"] = pd.to_datetime(t.transactionDate), pd.to_datetime(t.filed)
    return t


def test_summary_uses_midpoints_and_last_twelve_months():
    t = sample()
    s = bc.summary(t, pd.Timestamp("2026-12-22"))
    assert s["at"] == "2026-12-22"
    assert s["y"] == {"bought": 8000.5, "sold": 32500.0, "buys": 1, "sells": 1, "buyers": 1, "sellers": 1}
    assert len(s["rows"]) == 3 and s["rows"][0][0] == "2026-12-12" and s["rows"][0][4] == "S" and s["rows"][0][5] == 15001
    assert s["rows"][0][2] == "Senate" and s["rows"][0][3] == "Spouse" and s["rows"][0][7] == "2026-12-18"
    assert len(s["m"]["end"]) == 24 and s["m"]["end"][-1] == "2026-12" and s["m"]["bought"][-1] == 8000.5
    assert s["m"]["bought"][-13] == 8000.5 and s["m"]["sold"][-1] == 32500.0
    assert bc.summary(t.iloc[4:], pd.Timestamp("2026-12-22")) is None


def test_feed_filters_size_and_ranks_buys():
    t = sample()
    caps = {"AAPL": 3e12, "MSFT": 3e12}
    latest, buys = bc.feed(t, lambda x: x if x in caps else None, lambda x: caps.get(x), pd.Timestamp("2026-12-22"))
    assert [r[2] for r in latest] == ["AAPL", "AAPL"]            # newest first; the exchange row is left out
    assert latest[0][0] == "2026-12-18" and latest[0][1] == "2026-12-12" and latest[0][6] == "S"
    assert buys == [["AAPL", 1, 8000.5, "2026-12-10"]]
    assert bc.feed(t, lambda x: x, lambda x: 1e8, pd.Timestamp("2026-12-22")) == ([], [])


def test_pull_takes_newest_congress_folder():
    spec2 = importlib.util.spec_from_file_location("pick_raw", ROOT / "scripts" / "pick_raw.py")
    pr = importlib.util.module_from_spec(spec2)
    spec2.loader.exec_module(pr)
    s3 = {d: {} for d in pr.DATASETS}
    s3["congress-trades"] = {"20261223T1000Z": {"events-2025.parquet": 1, "meta.json": 1}, "20261224T1000Z": {"events-2025.parquet": 1, "events-2026.parquet": 1}}
    want = {k: v for k, v in pr.pick(s3).items() if k.startswith("congress-trades/")}
    assert want == {"congress-trades/20261224T1000Z": {"*"}}
