"""World markets, the US dollar, Treasury yields and commodities from Yahoo Finance (free, unofficial, through yfinance),
for the World page (web/world.html).

    fetch()   into raw/yahoo-world/<UTC time>/world.json.gz: one compact record per symbol, the daily closes of about
              the past 15 months. A symbol Yahoo has nothing for is left out and reported; a fetch that got at least one
              symbol is kept.

The symbol list is fixed: five US stock indexes (the S&P 500, the Dow Jones Industrial Average, the Nasdaq Composite, the
Russell 2000 and the VIX), three Treasury yields (the 13-week bill, the 10-year and the 30-year, as percent), the dollar
index against rich-world currencies and three exchange rates (dollars per euro, dollars per yen, dollars per pound), and
six commodities (WTI and Brent crude oil, natural gas, gold, silver and copper).
"""
import datetime as dt
import gzip
import json
import pathlib
import time

import pandas as pd

import stockapp

DATASET = "yahoo-world"
DAYS = 460                    # calendar days fetched: about 15 months, so a 1-year change always has a close to compare with
# group, symbol, name shown on the page. The order here is the order the page shows.
SYMBOLS = [
    ("indices", "^GSPC", "S&P 500"),
    ("indices", "^DJI", "Dow Jones Industrial Average"),
    ("indices", "^IXIC", "Nasdaq Composite"),
    ("indices", "^RUT", "Russell 2000"),
    ("indices", "^VIX", "VIX volatility index"),
    ("yields", "^IRX", "13-week Treasury bill"),
    ("yields", "^TNX", "10-year Treasury yield"),
    ("yields", "^TYX", "30-year Treasury yield"),
    ("fx", "DX-Y.NYB", "Dollar index"),
    ("fx", "EURUSD=X", "Dollar per euro"),
    ("fx", "USDJPY=X", "Dollar per yen"),
    ("fx", "GBPUSD=X", "Dollar per pound"),
    ("commod", "CL=F", "WTI crude oil"),
    ("commod", "BZ=F", "Brent crude oil"),
    ("commod", "NG=F", "Natural gas"),
    ("commod", "GC=F", "Gold"),
    ("commod", "SI=F", "Silver"),
    ("commod", "HG=F", "Copper"),
]
GROUPS = {"indices": "US stock indexes", "yields": "Treasury yields", "fx": "The dollar and exchange rates", "commod": "Commodities"}


def history(ticker: str, days: int = DAYS) -> pd.DataFrame:
    import yfinance as yf
    start = (dt.date.today() - dt.timedelta(days=days)).isoformat()
    x = yf.Ticker(ticker).history(start=start, interval="1d", auto_adjust=False)
    if x.empty:
        raise stockapp.Empty(f"Yahoo returned nothing for {ticker}")
    x.index = x.index.tz_localize(None).normalize()
    return x


def fetch_one(ticker: str, tries: int = 3) -> pd.DataFrame | None:
    """One symbol's daily bars, retried on a transient failure; None when Yahoo has nothing for it."""
    last = None
    for attempt in range(tries):
        try:
            return history(ticker)
        except stockapp.Empty:
            return None
        except Exception as e:  # noqa: BLE001: Yahoo errors come in many shapes
            last = e
            if attempt < tries - 1:
                time.sleep(1.5 * (attempt + 1))
    print(f"no data from Yahoo for {ticker}: {last}", flush=True)
    return None


def fetch(symbols=None, days: int = DAYS) -> pathlib.Path:
    """Every symbol into one new folder as a single world.json.gz. A symbol with no data is reported and skipped;
    the snapshot keeps whatever was fetched."""
    captured = stockapp.captured_now()
    want = symbols or [s for _, s, _ in SYMBOLS]
    rows, missing = {}, []
    for t in want:
        x = fetch_one(t)
        if x is None:
            missing.append(t)
            continue
        close = pd.to_numeric(x["Close"], errors="coerce").dropna()
        close = close[close > 0]
        if close.empty:
            missing.append(t)
            continue
        # parallel arrays, dates ascending; the builder lines the symbols up on their union
        rows[t] = {"d": [str(v.date()) for v in close.index], "c": [round(float(v), 6) for v in close.to_numpy()]}
        print(t, len(x), x.index.min().date(), x.index.max().date(), flush=True)
    if not rows:
        raise stockapp.Empty("Yahoo returned nothing for the world markets symbols")
    payload = {"at": captured, "missing": sorted(missing), "symbols": rows}
    path = stockapp.store_bytes(gzip.compress(json.dumps(payload, separators=(",", ":"), allow_nan=False).encode(), compresslevel=6),
                                "world.json.gz", DATASET, captured)
    print(f"{len(rows)} of {len(want)} symbols from Yahoo" + (f"; none for {' '.join(sorted(missing))}" if missing else ""))
    return path
