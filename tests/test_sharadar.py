"""The Sharadar fetch's no-network parts, and the choice of which raw snapshot the builders read."""
import io
import json
import zipfile

import pytest

import stockapp
from stockapp import sharadar


def test_ticker_chunks_cap_count_and_length():
    names = [f"T{i}" for i in range(75)] + ["X" * 150, "Y" * 60]
    chunks = sharadar.ticker_chunks(names)
    assert sum(chunks, []) == names
    assert all(len(c) <= 30 and (len(c) == 1 or len(",".join(c)) <= 200) for c in chunks)
    assert max(len(c) for c in sharadar.ticker_chunks(names, most=10)) == 10


def test_names_every_stock_priced_since_2003():
    import pandas as pd
    t = pd.DataFrame({"table": ["SF1", "SEP", "SEP", "SEP"], "ticker": ["A", "B", "C", "D"],
                      "lastpricedate": ["2026-01-01", "2026-01-01", "2002-12-31", "2010-05-05"]})
    assert sharadar.names(t) == ["B", "D"]


def _zip(csv: str) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("SHARADAR_SEP.csv", csv)
    return b.getvalue()


@pytest.fixture
def raw(tmp_path, monkeypatch):
    monkeypatch.setattr(stockapp, "RAW", tmp_path)
    return tmp_path / "sharadar"


def put(folder, files: dict, names=None):
    folder.mkdir(parents=True)
    for n, b in files.items():
        (folder / n).write_bytes(b if isinstance(b, bytes) else b.encode())
    if names is not None:
        (folder / "requests.json").write_text(json.dumps({"names": names, "files": [{"file": n} for n in files]}))


def test_pages_of_a_whole_market_fetch_are_read(raw):
    put(raw / "20261201T0000Z", {"sep.zip": _zip("ticker,date,close\nA,2026-01-01,1\n")})
    put(raw / "20261202T0000Z", {"sep-001-p01.csv": "ticker,date,close\nB,2026-01-02,2\n",
                                 "sep-002-p01.csv": "ticker,date,close\n", "sep-002-p02.csv": "date,ticker,close\n2026-01-02,C,3\n"}, names=3)
    files = stockapp.sharadar_files("sep")
    assert [p.name for p in files] == ["sep-001-p01.csv", "sep-002-p01.csv", "sep-002-p02.csv"]
    got = [(cols, f.read().decode()) for cols, f in stockapp.csv_streams(files)]
    assert got == [(["ticker", "date", "close"], "B,2026-01-02,2\n"), (["date", "ticker", "close"], "2026-01-02,C,3\n")]   # empty page skipped


def test_sp500_only_page_snapshots_are_skipped(raw):
    put(raw / "20261201T0000Z", {"sep.zip": _zip("ticker,date,close\nA,2026-01-01,1\n")})
    put(raw / "20261212T1453Z", {"sep-001.csv": "ticker,date,close\nB,2026-01-02,2\n"}, names=["B"])     # trading's S&P 500 fetch
    put(raw / "20261213T0000Z", {"sep-001-p01.csv": "ticker,date,close\nB,2026-01-02,2\n"}, names=["B"])
    [f] = stockapp.sharadar_files("sep")
    assert f.name == "sep.zip"
    assert [(cols, s.read()) for cols, s in stockapp.csv_streams([f])] == [(["ticker", "date", "close"], b"A,2026-01-01,1\n")]


def test_missing_pages_stop_the_build(raw):
    put(raw / "20261202T0000Z", {"sep-001-p01.csv": "ticker,date\n"}, names=1)
    (raw / "20261202T0000Z" / "sep-001-p01.csv").unlink()
    with pytest.raises(SystemExit, match="sync_s3.sh pull"):
        stockapp.sharadar_files("sep")


# ---- daily fetches on top of a full snapshot ----

import pandas as pd  # noqa: E402
import pyarrow as pa  # noqa: E402

SEP_TYPES = lambda cols: {c: pa.string() if c in ("ticker", "date") else pa.float64() for c in cols}


def sep_csv(rows):
    return "ticker,date,close,closeadj,volume\n" + "".join(f"{t},{d},{c},{a},{v}\n" for t, d, c, a, v in rows)


def daily(folder, since, files):
    put(folder, files)
    (folder / "requests.json").write_text(json.dumps({"names": 2, "since": {"SEP": since, "DAILY": since},
                                                       "files": [{"file": n} for n in files] + [{"file": "tickers.zip"}]}))


def read_sep():
    return pa.concat_tables(list(sharadar.stream("sep", None, SEP_TYPES))).to_pandas().sort_values(["ticker", "date"]).reset_index(drop=True)


def test_daily_fetches_extend_the_full_snapshot_newest_wins(raw):
    put(raw / "20261201T0000Z", {"sep.zip": _zip(sep_csv([("A", "2026-11-27", 10, 10, 100), ("A", "2026-11-30", 11, 11, 100)]))})
    daily(raw / "20261203T0000Z", "2026-11-30", {"sep-delta-p01.csv": sep_csv([("A", "2026-11-30", 11, 11, 100), ("A", "2026-12-02", 12, 12, 100)])})
    daily(raw / "20261204T0000Z", "2026-12-02", {"sep-delta-p01.csv": sep_csv([("A", "2026-12-02", 12, 12, 100), ("A", "2026-12-03", 13, 13, 100)])})
    d = read_sep()
    assert d.date.tolist() == ["2026-11-27", "2026-11-30", "2026-12-02", "2026-12-03"]
    assert d.close.tolist() == [10, 11, 12, 13]
    assert stockapp.sharadar_files("sep")[0].name == "sep.zip"          # a daily fetch is never taken for the full snapshot


def test_a_split_and_a_dividend_rescale_older_rows(raw):
    # full snapshot before a 2:1 split of A and a dividend of B; the daily fetch carries both adjustments back over its two shared days
    put(raw / "20261201T0000Z", {"sep.zip": _zip(sep_csv([("A", "2026-11-26", 100, 90, 10), ("A", "2026-11-27", 100, 90, 10), ("A", "2026-11-30", 100, 90, 10),
                                                           ("B", "2026-11-26", 50, 50, 5), ("B", "2026-11-27", 50, 50, 5), ("B", "2026-11-30", 50, 50, 5)]))})
    daily(raw / "20261203T0000Z", "2026-11-27", {"sep-delta-p01.csv": sep_csv([("A", "2026-11-27", 50, 45, 20), ("A", "2026-11-30", 50, 45, 20), ("A", "2026-12-02", 51, 45.9, 20),
                                                                                ("B", "2026-11-27", 50, 49, 5), ("B", "2026-11-30", 50, 49, 5), ("B", "2026-12-02", 49, 49, 5)])})
    d = read_sep().set_index(["ticker", "date"])
    assert d.loc[("A", "2026-11-26")].tolist() == [50, 45, 20]          # halved price, doubled volume, closeadj on the new scale
    assert d.loc[("B", "2026-11-26")].tolist() == [50, 49, 5]           # dividend: close untouched, closeadj rescaled
    r = d.closeadj.groupby(level=0).pct_change().dropna()
    assert r.loc[("A", "2026-12-02")] == pytest.approx(0.02) and r.loc[("A", "2026-11-27")] == pytest.approx(0)


def test_one_shared_day_rescales_nothing(raw):
    put(raw / "20261201T0000Z", {"sep.zip": _zip(sep_csv([("A", "2026-11-27", 100, 90, 10), ("A", "2026-11-30", 100, 90, 10)]))})
    daily(raw / "20261203T0000Z", "2026-11-30", {"sep-delta-p01.csv": sep_csv([("A", "2026-11-30", 50, 45, 20)])})
    assert read_sep().close.tolist() == [100, 50]


def test_a_gap_stops_the_chain(raw, capsys):
    put(raw / "20261201T0000Z", {"sep.zip": _zip(sep_csv([("A", "2026-11-30", 1, 1, 1)]))})
    daily(raw / "20261210T0000Z", "2026-12-05", {"sep-delta-p01.csv": sep_csv([("A", "2026-12-09", 2, 2, 1)])})
    assert len(stockapp.sharadar_parts("sep")) == 1 and "left out" in capsys.readouterr().out


def test_fetch_recent_asks_from_a_week_back(raw, monkeypatch):
    put(raw / "20261201T0000Z", {"sep.zip": _zip(sep_csv([])), "daily.zip": _zip("ticker,date,marketcap\n")})
    asked = []
    tick = "table,ticker,lastpricedate,isdelisted\nSEP,A,2026-12-01,N\nSEP,Z,2001-01-01,Y\n"

    def get(table, filters, via, k):
        asked.append((table, filters))
        return [("zip", _zip(tick))] if table == "TICKERS" else [("csv", sep_csv([("A", "2026-12-02", 1, 1, 1)]).encode())]
    monkeypatch.setattr(sharadar, "get", get)
    monkeypatch.setenv("NASDAQ_DATA_LINK_API_KEY", "x")
    monkeypatch.setattr(stockapp, "captured_now", lambda: "20261203T1000Z")
    monkeypatch.setattr(stockapp, "DATA", raw.parent)
    sharadar.fetch_recent()
    assert asked == [("TICKERS", {}), ("SEP", {"date.gte": "2026-11-24"}), ("DAILY", {"date.gte": "2026-11-24"})]
    r = json.loads((raw / "20261203T1000Z" / "requests.json").read_text())
    assert r["since"] == {"SEP": "2026-11-24", "DAILY": "2026-11-24"} and r["names"] == 1
    assert sorted(p.name for p in (raw / "20261203T1000Z").iterdir()) == ["daily-delta-p01.csv", "fetch-log.jsonl", "manifest.json",
                                                                           "requests.json", "sep-delta-p01.csv", "tickers.zip"]
    assert [p["folder"].name for p in stockapp.sharadar_parts("sep")] == ["20261201T0000Z", "20261203T1000Z"]


def test_corrections_of_single_days_rescale_nothing(raw):
    # Sharadar revised C's 11-30 close only (12-01 unchanged): a correction, not an adjustment; older days stay as they were
    put(raw / "20261201T0000Z", {"sep.zip": _zip(sep_csv([("C", "2026-11-27", 20, 20, 1), ("C", "2026-11-30", 21, 21, 1), ("C", "2026-12-01", 22, 22, 1)]))})
    daily(raw / "20261203T0000Z", "2026-11-30", {"sep-delta-p01.csv": sep_csv([("C", "2026-11-30", 21.5, 21.5, 1), ("C", "2026-12-01", 22, 22, 1),
                                                                                ("C", "2026-12-02", 23, 23, 1)])})
    d = read_sep().set_index("date")
    assert d.close.tolist() == [20, 21.5, 22, 23]
