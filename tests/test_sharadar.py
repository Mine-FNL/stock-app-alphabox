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
