"""US economy series from the St. Louis Fed's public CSV downloads (FRED; free, no key).

    fetch()          one compact snapshot into raw/fred/<UTC time>/economy.json.gz: Treasury constant-maturity yields across
                     the curve, the curve, credit and inflation spreads (including real yields and breakevens), the effective
                     fed funds rate, consumer prices (headline and core), personal consumption prices, unemployment and
                     nonfarm payrolls, initial jobless claims, real GDP, industrial production and capacity utilization,
                     real consumer spending, retail sales, consumer sentiment, housing starts, the trade balance, M2 money,
                     the VIX and WTI crude oil. Each series keeps its observation dates and values as served (percent, index
                     or level): the last five years, or six for monthly, weekly and quarterly series so year-over-year
                     changes reach back five years. Blank and "." values are skipped.
    parse_csv(text)  dates and values from one fredgraph CSV; missing values are skipped.
    SERIES           the series fetched, with their names, units, how often they change and their group.

Every fetch writes a new dated folder through stockapp.store_bytes (with manifest.json); old folders are never touched. A
series that fails is listed under "errors" and the rest are kept; if no series answers, nothing is stored.
"""
import csv
import datetime as dt
import gzip
import io
import json
import math
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

import stockapp

DATASET = "fred"
FILE = "economy.json.gz"
URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}"
VERSION = 1
KEEP_DAYS = 5 * 366 + 45        # five years, with room for the year-ago curve and month ends

# id: plain name, unit, how often it changes and group (the trading project does not read this folder)
SERIES = {
    # Treasury constant-maturity yields (the yield curve)
    "DGS1MO": {"name": "1-month Treasury yield", "unit": "percent", "freq": "daily", "group": "yields"},
    "DGS3MO": {"name": "3-month Treasury yield", "unit": "percent", "freq": "daily", "group": "yields"},
    "DGS6MO": {"name": "6-month Treasury yield", "unit": "percent", "freq": "daily", "group": "yields"},
    "DGS1": {"name": "1-year Treasury yield", "unit": "percent", "freq": "daily", "group": "yields"},
    "DGS2": {"name": "2-year Treasury yield", "unit": "percent", "freq": "daily", "group": "yields"},
    "DGS3": {"name": "3-year Treasury yield", "unit": "percent", "freq": "daily", "group": "yields"},
    "DGS5": {"name": "5-year Treasury yield", "unit": "percent", "freq": "daily", "group": "yields"},
    "DGS7": {"name": "7-year Treasury yield", "unit": "percent", "freq": "daily", "group": "yields"},
    "DGS10": {"name": "10-year Treasury yield", "unit": "percent", "freq": "daily", "group": "yields"},
    "DGS20": {"name": "20-year Treasury yield", "unit": "percent", "freq": "daily", "group": "yields"},
    "DGS30": {"name": "30-year Treasury yield", "unit": "percent", "freq": "daily", "group": "yields"},
    "DFII10": {"name": "10-year inflation-indexed Treasury yield", "unit": "percent", "freq": "daily", "group": "yields"},
    # spreads
    "T10Y2Y": {"name": "10-year minus 2-year Treasury yield", "unit": "percentage points", "freq": "daily", "group": "spreads"},
    "T10Y3M": {"name": "10-year minus 3-month Treasury yield", "unit": "percentage points", "freq": "daily", "group": "spreads"},
    "BAA10Y": {"name": "Baa corporate yield minus 10-year Treasury", "unit": "percentage points", "freq": "daily", "group": "spreads"},
    "BAMLH0A0HYM2": {"name": "High-yield corporate bond spread", "unit": "percentage points", "freq": "daily", "group": "spreads"},
    "T10YIE": {"name": "10-year breakeven inflation rate", "unit": "percent", "freq": "daily", "group": "inflation"},
    "T5YIE": {"name": "5-year breakeven inflation rate", "unit": "percent", "freq": "daily", "group": "inflation"},
    # policy rate
    "DFF": {"name": "Effective federal funds rate", "unit": "percent", "freq": "daily", "group": "policy"},
    # inflation
    "CPIAUCSL": {"name": "Consumer price index", "unit": "index", "freq": "monthly", "group": "inflation"},
    "CPILFESL": {"name": "Consumer price index excluding food and energy", "unit": "index", "freq": "monthly", "group": "inflation"},
    "PCEPI": {"name": "Personal consumption expenditure price index", "unit": "index", "freq": "monthly", "group": "inflation"},
    # labor
    "UNRATE": {"name": "Unemployment rate", "unit": "percent", "freq": "monthly", "group": "labor"},
    "PAYEMS": {"name": "Nonfarm payrolls", "unit": "thousands of jobs", "freq": "monthly", "group": "labor"},
    "ICSA": {"name": "Initial jobless claims", "unit": "claims", "freq": "weekly", "group": "labor"},
    # growth and activity
    "GDPC1": {"name": "Real gross domestic product", "unit": "billions of chained dollars", "freq": "quarterly", "group": "growth"},
    "INDPRO": {"name": "Industrial production index", "unit": "index", "freq": "monthly", "group": "growth"},
    "TCU": {"name": "Capacity utilization, total industry", "unit": "percent", "freq": "monthly", "group": "growth"},
    # consumer
    "PCEC96": {"name": "Real personal consumption expenditures", "unit": "billions of chained dollars", "freq": "monthly", "group": "consumer"},
    "RSAFS": {"name": "Retail sales", "unit": "millions of dollars", "freq": "monthly", "group": "consumer"},
    "UMCSENT": {"name": "Consumer sentiment", "unit": "index", "freq": "monthly", "group": "consumer"},
    # housing, trade and money
    "HOUST": {"name": "Housing starts", "unit": "thousands of units", "freq": "monthly", "group": "housing"},
    "BOPGSTB": {"name": "Goods and services trade balance", "unit": "millions of dollars", "freq": "monthly", "group": "trade"},
    "M2SL": {"name": "M2 money stock", "unit": "billions of dollars", "freq": "monthly", "group": "money"},
    # markets
    "VIXCLS": {"name": "CBOE volatility index", "unit": "index", "freq": "daily", "group": "markets"},
    "DCOILWTICO": {"name": "WTI crude oil price", "unit": "dollars a barrel", "freq": "daily", "group": "markets"},
}


def parse_csv(text: str) -> tuple[list[str], list[float]]:
    """(dates, values) from one fredgraph CSV (observation_date,<id>). Blank and "." values are skipped."""
    rows = csv.reader(io.StringIO(text))
    try:
        header = next(rows)
    except StopIteration:
        return [], []
    if len(header) < 2:
        raise ValueError("not a FRED CSV: missing the value column")
    dates, values = [], []
    for row in rows:
        if len(row) < 2:
            continue
        d, raw = row[0].strip(), row[1].strip()
        if not d or raw in ("", "."):
            continue
        try:
            dt.date.fromisoformat(d)
            x = float(raw)
        except ValueError:
            continue
        if math.isfinite(x):
            dates.append(d)
            values.append(x)
    return dates, values


def _read(sid: str, timeout: float) -> str:
    url = URL.format(sid=urllib.parse.quote(sid))
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 stock-app economy fetch"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read().decode("utf-8", "replace")
    except urllib.error.URLError as e:
        # Python installed from python.org on macOS can lack a CA bundle; certifi (already used by yfinance) fills in.
        if "CERTIFICATE_VERIFY_FAILED" not in str(e):
            raise
        try:
            import certifi
        except ImportError:
            raise
        ctx = ssl.create_default_context(cafile=certifi.where())
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
            return r.read().decode("utf-8", "replace")


def get_series(sid: str, today: dt.date | None = None, retries: int = 2, timeout: float = 30.0) -> dict:
    """One series from FRED, trimmed to the last five years. Retries transient failures; a 404/403/400 fails at once."""
    today = today or dt.datetime.now(dt.timezone.utc).date()
    last = None
    for attempt in range(max(0, retries) + 1):
        try:
            dates, values = parse_csv(_read(sid, timeout))
            if not dates:
                raise ValueError("no values in CSV")
            meta = SERIES.get(sid, {})
            keep_days = KEEP_DAYS if meta.get("freq", "daily") == "daily" else KEEP_DAYS + 366
            cutoff = (today - dt.timedelta(days=keep_days)).isoformat()
            keep = [(d, v) for d, v in zip(dates, values) if d >= cutoff]
            if not keep:
                raise ValueError("no values in the last five years")
            return {"id": sid, "name": meta.get("name", sid), "unit": meta.get("unit", ""),
                    "freq": meta.get("freq", "daily"), "group": meta.get("group", ""),
                    "dates": [d for d, _ in keep], "values": [v for _, v in keep]}
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}"
            if 400 <= e.code < 500 and e.code not in (408, 429):
                break
        except Exception as e:      # noqa: BLE001: one failed series is recorded and the rest kept
            last = f"{type(e).__name__}: {str(e)[:160]}"
        if attempt < retries:
            time.sleep(0.75 * (attempt + 1))
    raise RuntimeError(last or "failed")


def fetch(series=None, captured: str | None = None, today: dt.date | None = None, retries: int = 2,
          timeout: float = 30.0):
    """Every series into one new raw/fred/<UTC time>/ folder as economy.json.gz. Saves partial results; all missing raises."""
    captured = captured or stockapp.captured_now()
    today = today or dt.datetime.now(dt.timezone.utc).date()
    ids = list(SERIES) if series is None else [str(s).strip().upper() for s in series if str(s).strip()]
    if not ids:
        raise SystemExit("no economy series to fetch")
    data, errors = {}, {}
    for i, sid in enumerate(ids, 1):
        try:
            rec = get_series(sid, today=today, retries=retries, timeout=timeout)
            data[sid] = rec
            print(f"[{i}/{len(ids)}] {sid} {len(rec['values'])} values to {rec['dates'][-1]}", flush=True)
        except Exception as e:      # noqa: BLE001: partial snapshot is kept
            errors[sid] = str(e)[:300]
            print(f"[{i}/{len(ids)}] {sid} missing: {errors[sid][:120]}", flush=True)
    if not data:
        raise stockapp.Empty("FRED returned no economy series")
    payload = {"v": VERSION, "fetched": captured, "source": "Federal Reserve Bank of St. Louis (FRED)",
               "series": data, "errors": errors}
    blob = gzip.compress(json.dumps(payload, separators=(",", ":"), allow_nan=False).encode(), mtime=0)
    dest = stockapp.store_bytes(blob, FILE, DATASET, captured)
    print(f"{len(data)} of {len(ids)} series saved to {dest.parent}" +
          (f"; missing: {' '.join(sorted(errors))}" if errors else ""), flush=True)
    return dest.parent
