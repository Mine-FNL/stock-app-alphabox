"""Cut the newest whole-market Sharadar snapshot of each table (zips or pages) down to what the app needs; the two builders read the result.

    python scripts/extract.py                         # all five tables (sf1, sep and daily run side by side)
    python scripts/extract.py sf1 sep                 # just these

Every company still listed, from FROM on, as first reported (never restated). Writes data/derived/stock-lookup/<table>.parquet and
<table>.source.json (the raw file it came from). Regenerable.
"""
import json
import pathlib
import sys
from concurrent.futures import ProcessPoolExecutor

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import stockapp  # noqa: E402
from stockapp import sharadar  # noqa: E402

OUT = stockapp.DERIVED / "stock-lookup"
ORDER = ("tickers", "events", "sf1", "sep", "daily", "bars")  # tickers first: the others keep only listed names
SOURCE = {"bars": "sep"}                    # bars: SEP again, every day Sharadar has, for the price charts only
FROM = {"sf1": "2013-06-30", "sep": "2021-06-01", "daily": "2016-12-01", "events": "2016-12-01", "bars": "1990-01-01"}
KEEP = {"sep": ["ticker", "date", "close", "closeadj", "volume"], "bars": ["ticker", "date", "open", "high", "low", "close", "volume", "closeunadj"], "daily": ["ticker", "date", "ev", "evebitda", "marketcap", "pb", "pe", "ps"],
        "events": ["ticker", "date", "eventcodes"]}
TEXT = ("ticker", "dimension", "calendardate", "date", "reportperiod", "fiscalperiod", "lastupdated", "eventcodes")


def listed() -> pa.Array:
    t = pq.read_table(OUT / "tickers.parquet", columns=["table", "ticker", "isdelisted"]).to_pylist()
    return pa.array(sorted({r["ticker"] for r in t if r["table"] == "stocks" and r["isdelisted"] == "N" and r["ticker"]}))


def main(table: str) -> str:
    raw = SOURCE.get(table, table)
    parts = stockapp.sharadar_parts(raw)
    OUT.mkdir(parents=True, exist_ok=True)
    names = None if table == "tickers" else listed()

    def types(cols):
        if table == "tickers":       # small, and every column is text but the SIC code
            return {c: pa.float64() if c == "siccode" else pa.string() for c in cols}
        return {c: pa.string() if c in TEXT else pa.float32() if table == "bars" else pa.float64() for c in cols}     # bars: only drawn

    def keep(t):
        if names is None:
            return t
        day = t["calendardate" if table == "sf1" else "date"]
        k = pc.and_(pc.is_in(t["ticker"], value_set=names), pc.greater_equal(day, FROM[table]))
        if table == "sf1":
            k = pc.and_(k, pc.is_in(t["dimension"], value_set=pa.array(["ARQ", "ART", "ARY"])))
        return t.filter(k)

    out, rows, schema = None, 0, None
    tmp = OUT / f"{table}.parquet.tmp"
    # only an empty cell is missing (a ticker can be spelled "NA"); the newest copy of a day wins (stockapp.sharadar.stream)
    for t in sharadar.stream(raw, KEEP.get(table), types, keep):
        if out is None:
            schema = t.schema
            out = pq.ParquetWriter(tmp, schema)
        out.write_table(t.select(schema.names).cast(schema))     # pages may order their columns differently
        rows += len(t)
    if out is None:
        raise SystemExit(f"{table}: no rows in {parts[0]['folder']}")
    out.close()
    tmp.rename(OUT / f"{table}.parquet")
    files = [f for p in parts for f in p["files"]]
    src = str(files[0]) if len(files) == 1 else f"{parts[0]['folder']} ({len(files)} files)" + (f" + {len(parts) - 1} daily fetches to {parts[-1]['folder'].name}" if len(parts) > 1 else "")
    (OUT / f"{table}.source.json").write_text(json.dumps({"source": src, "files": [str(f) for f in files], "from": FROM.get(table), "rows": rows}))
    return f"{table}: {rows:,} rows from {src}"


if __name__ == "__main__":
    want = [t for t in ORDER if t in (sys.argv[1:] or ORDER)]
    if unknown := set(sys.argv[1:]) - set(ORDER):
        sys.exit(f"unknown tables {sorted(unknown)}; choose from {ORDER}")
    for t in [t for t in want if t in ("tickers", "events")]:
        print(main(t), flush=True)
    with ProcessPoolExecutor(3) as pool:
        for line in pool.map(main, [t for t in want if t not in ("tickers", "events")]):
            print(line, flush=True)
