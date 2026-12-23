"""Sharadar (paid, monthly): the five tables the app reads, fetched the way the trading project fetches them
(its feeds/sharadar.py and scripts/fetch_sharadar_all.py), so a snapshot either project stores in the shared bucket looks the same.

    TICKERS   every US ticker, listed and delisted: name, sector, industry, category, currency
    SF1       fundamentals as reported (the builders keep the ARQ, ART and ARY rows only, never restated ones)
    SEP       daily prices: close (split-adjusted) and closeadj (splits, dividends, spinoffs)
    DAILY     daily valuations: market cap, enterprise value, P/E and so on
    EVENTS    8-K event codes per filing

Each table is asked for whole first (one bulk zip). If Sharadar refuses that, SEP, DAILY, EVENTS and SF1 fall back to pages of at
most 30 tickers from FROM on (SF1 in tens, halved again on a query timeout), which takes hours. TICKERS is always fetched whole.
Files land in data/raw/sharadar/<UTC time>/ as tickers.zip, sep.zip, ... or sep-NNN-pNN.csv pages, beside requests.json (what was
asked, and how) and fetch-log.jsonl (one line per request). requests.json carries "names" as a count: the mark of a whole-market
fetch, so the builders never mistake one of the trading project's S&P 500-only page snapshots for the market.

The key is read from NASDAQ_DATA_LINK_API_KEY (SHARADAR_API_KEY also works) at run time only, never stored or logged. Two routes:
    via="sharadar"  api.sharadar.com, for a key bought at sharadar.com; the key goes in a header (the default)
    via="nasdaq"    data.nasdaq.com datatables, for a Nasdaq Data Link key; bulk export from FROM on, polled until ready
A key from one does not work on the other.
"""
import io
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

import pandas as pd

import stockapp

DATASET = "sharadar"
TABLES = ("TICKERS", "SF1", "SEP", "DAILY", "EVENTS")
DATECOL = {"SF1": "calendardate", "SEP": "date", "DAILY": "date", "EVENTS": "date"}     # TICKERS has none: always whole
ENVS = ("NASDAQ_DATA_LINK_API_KEY", "SHARADAR_API_KEY")
FROM = "2003-01-01"
CHUNK = 30                        # tickers per paged request at most (api.sharadar.com caps it at 30)
SF1_CHUNK = 10                    # SF1 is wide: 30 names timed out at Sharadar's 15-second limit (trading project, 2026-12-12)
MAX_TICKER_CHARS = 200            # api.sharadar.com refuses a ticker list longer than this (400, 2026-12-12)
ROUTES = {"sharadar": "https://api.sharadar.com/v1.0/data/", "nasdaq": "https://data.nasdaq.com/api/v3/datatables/SHARADAR/"}
WHY = "stock app: every US stock's tickers, fundamentals, prices, valuations and 8-K events"


class KeyMissing(SystemExit):
    pass


def key() -> str:
    for e in ENVS:
        k = os.environ.get(e, "").strip()
        if k:
            return k
    raise KeyMissing(f"Set {ENVS[0]} to your Sharadar API key (export it in this shell; it is never saved). Nothing was fetched.")


def _redact(url: str) -> str:
    return re.sub(r"(api_key|apiKey)=[^&]+", r"\1=***", url)


def _open(url: str, headers: dict, tries: int = 4) -> bytes:
    for i in range(tries):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=900).read()
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise SystemExit(f"Sharadar refused the key ({e.code}) at {_redact(url)}. A sharadar.com key works only with "
                                 "--via sharadar, a Nasdaq Data Link key only with --via nasdaq.") from None
            if e.code not in (429, 500, 502, 503, 504) or i == tries - 1:
                raise SystemExit(f"Sharadar answered {e.code} at {_redact(url)}: {e.read()[:300]!r}") from None
        except urllib.error.URLError as e:
            if i == tries - 1:
                raise SystemExit(f"could not reach {_redact(url)}: {e.reason}") from None
        time.sleep(5 * (i + 1))
    raise AssertionError


def _nasdaq_export(table: str, filters: dict, k: str) -> bytes:
    """Nasdaq Data Link bulk export: ask for the file, wait while it is built, download the zip (the link holds no key)."""
    url = ROUTES["nasdaq"] + f"{table}.json?" + urllib.parse.urlencode({**filters, "qopts.export": "true", "api_key": k})
    for _ in range(240):
        f = json.loads(_open(url, {}))["datatable_bulk_download"]["file"]
        if f.get("status") == "fresh" and f.get("link"):
            return _open(f["link"], {})
        time.sleep(15)
    raise SystemExit(f"export of {table} not ready after an hour: {_redact(url)}")


def _sharadar_pages(table: str, filters: dict, k: str, limit: int = 10000) -> list[bytes]:
    """api.sharadar.com, CSV pages of `limit` rows until a short page; key in a header, never in the URL."""
    out, offset = [], 0
    while True:
        q = {**filters, "format": "csv", "limit": limit, "offset": offset}
        page = _open(ROUTES["sharadar"] + f"{table}?" + urllib.parse.urlencode(q), {"x-api-key": k})
        out.append(page)
        if len(read_table_bytes(page, "x.csv")) < limit:
            return out
        offset += limit


def get(table: str, filters: dict, via: str, k: str) -> list[tuple[str, bytes]]:
    """(file extension, bytes) per file served for one request. A whole table comes as one zip either way."""
    if via == "nasdaq":
        return [("zip", _nasdaq_export(table, filters, k))]
    if not filters:
        raw = _open(ROUTES["sharadar"] + f"{table}?years=full", {"x-api-key": k})
        if raw[:2] != b"PK":
            raise ValueError(f"Sharadar {table}: the answer is not a zip ({raw[:200]!r})")
        return [("zip", raw)]
    return [("csv", b) for b in _sharadar_pages(table, filters, k)]


# ---- no network (tests/test_sharadar.py) ----

def read_table_bytes(raw: bytes, name: str) -> pd.DataFrame:
    if name.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            csvs = [n for n in z.namelist() if n.lower().endswith(".csv")]
            if len(csvs) != 1:
                raise ValueError(f"{name}: expected one CSV inside, found {csvs}")
            return pd.read_csv(z.open(csvs[0]), low_memory=False)
    if not raw.strip():
        return pd.DataFrame()
    return pd.read_csv(io.BytesIO(raw), low_memory=False)


def ticker_chunks(names: list[str], most: int = CHUNK, chars: int = MAX_TICKER_CHARS) -> list[list[str]]:
    """Split tickers into requests of at most `most` names whose comma-joined list is at most `chars` long."""
    out, cur = [], []
    for t in names:
        if cur and (len(cur) >= most or len(",".join(cur + [t])) > chars):
            out.append(cur)
            cur = []
        cur.append(t)
    return out + ([cur] if cur else [])


def names(tickers: pd.DataFrame) -> list[str]:
    """Every stock priced on or after FROM, delisted included: what a paged fetch asks for. The trading project keeps four common
    stock categories; the app shows every category in the stocks table (preferred, Canadian and the ADR classes too)."""
    t = tickers[tickers["table"].isin(["SEP", "stocks"])]
    t = t[pd.to_datetime(t["lastpricedate"], errors="coerce") >= pd.Timestamp(FROM)]
    return sorted(t["ticker"].dropna().astype(str).unique())


# ---- fetch ----

def fetch(tables: list[str], via: str = "sharadar") -> str:
    """The tables, whole if Sharadar allows, else in pages; one new snapshot folder. Returns its name."""
    if via not in ROUTES:
        raise SystemExit(f"via must be one of {sorted(ROUTES)}")
    k = key()
    captured = stockapp.captured_now()
    folder = stockapp.RAW / DATASET / captured
    log = folder / "fetch-log.jsonl"
    requests: list[dict] = []
    todo: list[str] = []

    def keep(fn: str, raw: bytes, table: str, t0: float, how: str) -> None:
        dest = stockapp.store_bytes(raw, fn, DATASET, captured)
        requests.append({"file": fn, "table": table, "via": via, "how": how, "bytes": len(raw)})
        stockapp.log(log, {"at": pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds"), "why": WHY, "input": f"sharadar {table}",
                           "source": ROUTES[via], "ok": True, "bytes": len(raw), "stored": str(dest.relative_to(stockapp.DATA)),
                           "seconds": round(time.time() - t0, 1)})

    def universe() -> list[str]:
        if not todo:
            mine = folder / "tickers.zip"
            todo.extend(names(read_table_bytes((mine if mine.is_file() else stockapp.newest("sharadar/*/tickers.zip")).read_bytes(), "t.zip")))
        return todo

    def get_split(table: str, c: list[str]) -> list[tuple[str, bytes]]:
        """One paged request; on Sharadar's query timeout, the two halves of the batch instead, down to one name."""
        try:
            return get(table, {"ticker": ",".join(c), f"{DATECOL[table]}.gte": FROM}, via, k)
        except SystemExit as e:
            if "timed out" not in str(e) or len(c) == 1:
                raise
            h = len(c) // 2
            return get_split(table, c[:h]) + get_split(table, c[h:])

    for table in sorted(tables, key=TABLES.index):           # TICKERS first: a paged fetch takes its names from it
        name, t0 = table.lower(), time.time()
        print(f"{table}: downloading...", flush=True)
        try:
            filt = {} if via == "sharadar" or table == "TICKERS" else {f"{DATECOL[table]}.gte": FROM}
            (ext, raw), = get(table, filt, via, k)
            if len(raw) < 1000 and not len(read_table_bytes(raw, f"x.{ext}")):
                raise stockapp.Empty(f"Sharadar {table} came back empty")
            keep(f"{name}.{ext}", raw, table, t0, "whole table")
            print(f"{table}: whole table, {len(raw) / 1e6:.0f} MB", flush=True)
            continue
        except (SystemExit, ValueError) as e:
            if isinstance(e, (KeyMissing, stockapp.Empty)) or "refused the key" in str(e) or table == "TICKERS":
                raise
            print(f"{table}: whole table refused ({str(e)[:160]}); falling back to pages of {CHUNK} names (hours)", flush=True)
        chunks = ticker_chunks(universe(), most=SF1_CHUNK if table == "SF1" else CHUNK)
        for j, c in enumerate(chunks, 1):
            t0 = time.time()
            for i, (ext, raw) in enumerate(get_split(table, c)):
                keep(f"{name}-{j:03d}-p{i + 1:02d}.{ext}", raw, table, t0, f"{len(c)} tickers")
            if j % 25 == 0 or j == len(chunks):
                print(f"{table} {j}/{len(chunks)}", flush=True)
        if not any(r["table"] == table for r in requests):
            raise stockapp.Empty(f"Sharadar {table} came back empty for all {len(todo)} names")
    req = {"captured": captured, "via": via, "from": FROM, "names": len(universe()), "files": requests}
    stockapp.store_bytes(json.dumps(req, indent=1).encode(), "requests.json", DATASET, captured)
    return captured


# ---- daily: recent rows on top of the newest full snapshot ----

RECENT = ("SEP", "DAILY")         # the tables a daily fetch adds rows to; TICKERS comes whole with them, SF1 and EVENTS stay monthly
OVERLAP = 7                       # days each daily fetch reaches back before the newest data already stored, so splices overlap
CLOSE_LIKE = ("open", "high", "low", "close")      # split-adjusted in SEP: rescaled across a splice with close's ratio
WHY_DAILY = "stock app: the newest prices and valuations of every US stock, on top of the monthly snapshot"


def _day(folder_name: str) -> str:
    return f"{folder_name[:4]}-{folder_name[4:6]}-{folder_name[6:8]}"


def fetch_recent(via: str = "sharadar") -> str:
    """TICKERS whole, and every SEP and DAILY row from OVERLAP days before the newest stored data of that table, into a new
    snapshot: <table>-delta-p01.csv pages (or <table>-delta.zip by Nasdaq export). If Sharadar refuses a date-only request, the
    rows come in pages of 30 of the stocks priced in that window instead (<table>-delta-NNN-pNN.csv). Returns the folder name."""
    if via not in ROUTES:
        raise SystemExit(f"via must be one of {sorted(ROUTES)}")
    since = {}
    for t in RECENT:
        parts = stockapp.sharadar_parts(t.lower())
        since[t] = str((pd.Timestamp(_day(parts[-1]["folder"].name)) - pd.Timedelta(days=OVERLAP)).date())
    k = key()
    captured = stockapp.captured_now()
    folder = stockapp.RAW / DATASET / captured
    log = folder / "fetch-log.jsonl"
    requests: list[dict] = []

    def keep(fn: str, raw: bytes, table: str, t0: float, how: str) -> None:
        dest = stockapp.store_bytes(raw, fn, DATASET, captured)
        requests.append({"file": fn, "table": table, "via": via, "how": how, "bytes": len(raw)})
        stockapp.log(log, {"at": pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds"), "why": WHY_DAILY, "input": f"sharadar {table}",
                           "source": ROUTES[via], "ok": True, "bytes": len(raw), "stored": str(dest.relative_to(stockapp.DATA)),
                           "seconds": round(time.time() - t0, 1)})

    t0 = time.time()
    (ext, raw), = get("TICKERS", {}, via, k)
    keep(f"tickers.{ext}", raw, "TICKERS", t0, "whole table")
    tickers = read_table_bytes(raw, f"tickers.{ext}")
    for table in RECENT:
        name, t0 = table.lower(), time.time()
        try:
            got = get(table, {"date.gte": since[table]}, via, k)
            for i, (ext, raw) in enumerate(got):
                keep(f"{name}-delta.{ext}" if ext == "zip" else f"{name}-delta-p{i + 1:02d}.{ext}", raw, table, t0, f"every row from {since[table]}")
            print(f"{table}: every row from {since[table]}, {sum(len(r) for _, r in got) / 1e6:.1f} MB", flush=True)
            continue
        except (SystemExit, ValueError) as e:
            if isinstance(e, KeyMissing) or "refused the key" in str(e):
                raise
            print(f"{table}: a date-only request was refused ({str(e)[:160]}); asking in pages of {CHUNK} names", flush=True)
        t = tickers[tickers["table"].isin(["SEP", "stocks"])]
        recent = sorted(t.loc[pd.to_datetime(t["lastpricedate"], errors="coerce") >= pd.Timestamp(since[table]), "ticker"].dropna().astype(str).unique())
        for j, c in enumerate(ticker_chunks(recent), 1):
            t0 = time.time()
            for i, (ext, raw) in enumerate(get(table, {"ticker": ",".join(c), "date.gte": since[table]}, via, k)):
                keep(f"{name}-delta-{j:03d}-p{i + 1:02d}.{ext}", raw, table, t0, f"{len(c)} tickers from {since[table]}")
        print(f"{table}: {len(recent)} names from {since[table]}", flush=True)
    req = {"captured": captured, "via": via, "from": min(since.values()), "since": since, "names": len(names(tickers)), "files": requests}
    stockapp.store_bytes(json.dumps(req, indent=1).encode(), "requests.json", DATASET, captured)
    return captured


def stream(table: str, columns: list[str] | None, types, keep=None):
    """Arrow tables of one Sharadar table: the newest full snapshot, then each newer daily fetch, each source cut off where the next
    one starts, so the newest copy of a day wins. Across a splice, older SEP prices are rescaled to the newer copy's adjustment
    (a split or dividend since then changes every earlier close and closeadj) when the ratio is the same on every day both hold;
    a ratio that differs from day to day is Sharadar correcting single prices, and nothing older is rescaled for it.
    columns: what to read (None: all); types(cols) -> {column: arrow type}; keep(table) -> table, a filter run on each batch."""
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.csv as pacsv
    parts = stockapp.sharadar_parts(table)
    cuts = [p["since"] for p in parts[1:]] + [None]                   # each source keeps the days before the next one starts

    def batches(files, cols=None, conv_cols=None):
        for header, f in stockapp.csv_streams(files):
            use = [c for c in (cols or header) if c in header]
            conv = pacsv.ConvertOptions(column_types=types(header), include_columns=use, null_values=[""], strings_can_be_null=True)
            for b in pacsv.open_csv(f, read_options=pacsv.ReadOptions(block_size=1 << 25, column_names=header), convert_options=conv):
                yield pa.Table.from_batches([b])

    factor: list[dict] = [{} for _ in parts]                          # per source: column -> (tickers, factors) to rescale by
    if table == "sep" and len(parts) > 1:
        need = ["ticker", "date", "close", "closeadj"]
        tails = []                                                    # each source's rows on or after the next source's start
        for p, cut in zip(parts, cuts):
            rows = [b.filter(pc.greater_equal(b["date"], cut)) if cut else b for b in batches(p["files"], need)]
            tails.append(pa.concat_tables(rows).to_pandas() if rows else pd.DataFrame(columns=need))
        step = []
        for i in range(len(parts) - 1):
            m = tails[i].merge(tails[i + 1], on=["ticker", "date"], suffixes=("", "_new"))
            r = pd.DataFrame({"ticker": m["ticker"], "close": m["close_new"] / m["close"], "closeadj": m["closeadj_new"] / m["closeadj"]})
            g = r.replace([float("inf"), -float("inf")], float("nan")).groupby("ticker")
            med, spread, days = g.median(), g.max() - g.min(), g.size()
            # a split or dividend moves every earlier day by the same ratio; Sharadar's corrections of single days don't, and
            # those are left alone (the newer copy replaces the days it holds). One shared day can't tell the two apart.
            steady = spread.le(1e-4 * med.abs()) & (days >= 2).to_numpy()[:, None]
            step.append(med.where(steady & (med - 1).abs().gt(1e-6), 1.0).fillna(1.0))
        total = pd.DataFrame(columns=["close", "closeadj"], dtype=float)
        for i in range(len(parts) - 2, -1, -1):                       # source i is rescaled by every later splice's ratio
            total = step[i].mul(total, fill_value=1.0) if len(total) else step[i]
            moved = total[(total["close"] != 1) | (total["closeadj"] != 1)]
            if len(moved):
                tk = pa.array(moved.index.astype(str))
                factor[i] = {"close": (tk, pa.array(moved["close"].to_numpy())), "closeadj": (tk, pa.array(moved["closeadj"].to_numpy()))}

    for p, cut, fac in zip(parts, cuts, factor):
        for b in batches(p["files"], columns):
            if cut:
                b = b.filter(pc.less(b["date"], cut))
            if fac and len(b):
                for col in b.column_names:
                    src = "closeadj" if col == "closeadj" else "close" if col in CLOSE_LIKE or col == "volume" else None
                    if src:
                        tk, f = fac[src]
                        mult = pc.fill_null(pc.take(f, pc.index_in(b["ticker"], value_set=tk)), 1.0)
                        new = pc.divide(b[col], mult) if col == "volume" else pc.multiply(b[col], mult)
                        b = b.set_column(b.column_names.index(col), col, new)
            yield keep(b) if keep else b
