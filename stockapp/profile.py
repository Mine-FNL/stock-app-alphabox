"""Company profiles from Yahoo Finance (free, unofficial, through yfinance), for every US-listed stock.

    fetch(tickers, workers, retries, get)   one new folder raw/yahoo-profile/<UTC time>/profiles.json.gz:
        {source, fetched, coverage, missing, profiles: {ticker: {description, employees, address1/2, city, state, zip, country,
        website, ir_website, phone, fax, currency, officers: [{name, title, age, yearBorn, fiscalYear, totalPay}], risks:
        {audit, board, compensation, shareholder_rights, overall}, governance_as_of, pay_as_of}}}
    listed()      the site's US-listed stocks, from the newest Sharadar TICKERS raw file (table stocks, not delisted)

Yahoo's companyOfficers list is the top officers and directors it returns (usually ten), and governance risk scores are 1 to 10
(lower is better) where Yahoo has them (mainly US companies). A field Yahoo doesn't return is left out; no figure is invented.
Tickers are mapped to Yahoo's symbol (BRK.B -> BRK-B). A ticker that fails or comes back with no profile fields is listed under
missing and the rest are still stored. On an interruption, whatever was fetched is stored before the error is raised.
"""
import datetime as dt
import gzip
import json
import math
import pathlib
import random
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import pandas as pd

import stockapp
from stockapp import sharadar

DATASET = "yahoo-profile"
FILE = "profiles.json.gz"
WORKERS = 8
RETRIES = 3
RISKS = {"audit": "auditRisk", "board": "boardRisk", "compensation": "compensationRisk",
         "shareholder_rights": "shareHolderRightsRisk", "overall": "overallRisk"}
TEXT_FIELDS = ("description", "address1", "address2", "city", "state", "zip", "country", "website", "ir_website", "phone", "fax")


def symbol(ticker: str) -> str:
    """The ticker as Yahoo spells it: class shares use a dash (BRK.B -> BRK-B)."""
    return str(ticker).strip().upper().replace(".", "-")


def text(v):
    if not isinstance(v, str):
        return None
    s = " ".join(v.split())
    return s or None


def whole(v, low: int = 0):
    """A whole number as reported, or None."""
    if isinstance(v, bool) or v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f) or f < low or f != int(f):
        return None
    return int(f)


def number(v):
    """A finite number as reported, or None."""
    if isinstance(v, bool) or v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f):
        return None
    return int(f) if f == int(f) else f


def epoch_date(v):
    """A Unix timestamp from Yahoo as YYYY-MM-DD in UTC, or None."""
    try:
        n = float(v)
        if not math.isfinite(n) or n <= 0 or n > 4102444800:
            return None
        return dt.datetime.fromtimestamp(n, dt.timezone.utc).date().isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def officers(info: dict) -> list[dict]:
    raw = info.get("companyOfficers")
    if not isinstance(raw, list):
        return []
    out = []
    for o in raw[:20]:
        if not isinstance(o, dict) or not (name := text(o.get("name"))):
            continue
        out.append({"name": name, "title": text(o.get("title")), "age": whole(o.get("age"), 1),
                    "yearBorn": whole(o.get("yearBorn"), 1850), "fiscalYear": whole(o.get("fiscalYear"), 1900),
                    "totalPay": number(o.get("totalPay"))})
    return out


def risks(info: dict):
    out = {}
    for k, src in RISKS.items():
        v = whole(info.get(src), 1)
        if v is not None and v <= 10:
            out[k] = v
    return out or None


def extract(info: dict) -> dict:
    """Keep the profile-like fields Yahoo returned, with readable types. Missing or null fields are left out."""
    if not isinstance(info, dict):
        return {}
    p = {}
    for k, src in (("description", "longBusinessSummary"), ("address1", "address1"), ("address2", "address2"), ("city", "city"),
                   ("state", "state"), ("zip", "zip"), ("country", "country"), ("website", "website"),
                   ("ir_website", "irWebsite"), ("phone", "phone"), ("fax", "fax")):
        if v := text(info.get(src)):
            p[k] = v
    if v := whole(info.get("fullTimeEmployees"), 1):
        p["employees"] = v
    if v := text(info.get("financialCurrency")) or text(info.get("currency")):
        p["currency"] = v
    if o := officers(info):
        p["officers"] = o
    if r := risks(info):
        p["risks"] = r
    if d := epoch_date(info.get("governanceEpochDate")):
        p["governance_as_of"] = d
    if d := epoch_date(info.get("compensationAsOfEpochDate")):
        p["pay_as_of"] = d
    return p


def has_profile(p: dict) -> bool:
    return any(p.get(k) for k in (*TEXT_FIELDS, "employees", "officers", "risks"))


def listed() -> list[str]:
    """The site's US-listed stocks from the newest Sharadar TICKERS raw file: table stocks, not delisted."""
    files = stockapp.sharadar_files("tickers")
    frames = [sharadar.read_table_bytes(p.read_bytes(), p.name) for p in files]
    t = pd.concat(frames, ignore_index=True)
    t = t[(t["table"] == "stocks") & (t["isdelisted"] == "N")]
    return sorted({str(x).strip() for x in t["ticker"].dropna() if str(x).strip()})


def _payload(captured, tickers, profiles, missing, partial=False):
    cov = {"tickers": len(tickers), "profiles": len(profiles),
           "description": sum(bool(p.get("description")) for p in profiles.values()),
           "employees": sum(bool(p.get("employees")) for p in profiles.values()),
           "officers": sum(bool(p.get("officers")) for p in profiles.values()),
           "governance": sum(bool(p.get("risks")) for p in profiles.values())}
    return {"source": "Yahoo Finance", "fetched": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "captured": captured, "partial": partial, "coverage": cov, "missing": sorted(missing),
            "profiles": dict(sorted(profiles.items()))}


def _save(captured, tickers, profiles, missing, partial=False):
    payload = _payload(captured, tickers, profiles, missing, partial)
    raw = gzip.compress(json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8"), compresslevel=9)
    return stockapp.store_bytes(raw, FILE, DATASET, captured).parent


def fetch(tickers=None, workers: int = WORKERS, retries: int = RETRIES, get=None, progress: int = 100) -> pathlib.Path:
    """Fetch profiles for `tickers` (default: listed()), storing what came back even if some tickers fail.
    `get(symbol)` returns yfinance's info dict; tests pass their own. Progress is printed every `progress` tickers."""
    import yfinance as yf
    get = get or (lambda sym: yf.Ticker(sym).info)
    tickers = sorted(dict.fromkeys(str(t) for t in (tickers if tickers is not None else listed())))
    if not tickers:
        raise stockapp.Empty("no tickers to fetch profiles for")
    workers, retries = max(1, min(16, int(workers))), max(1, int(retries))
    captured, started = stockapp.captured_now(), time.monotonic()
    profiles, missing, errors = {}, [], {}

    def one(t):
        last = None
        for attempt in range(retries):
            try:
                info = get(symbol(t))
                if not isinstance(info, dict) or not info:
                    raise stockapp.Empty(f"no data for {symbol(t)}")
                p = extract(info)
                if not has_profile(p):
                    raise stockapp.Empty(f"no profile fields for {symbol(t)}")
                return t, p, None
            except Exception as e:                      # noqa: BLE001: one bad ticker must not stop the rest
                last = f"{type(e).__name__}: {e}"
                if attempt < retries - 1:
                    time.sleep(min(30, 1.5 * 2 ** attempt) + random.random())
        return t, None, last

    pool = ThreadPoolExecutor(max_workers=workers)
    try:
        jobs = {pool.submit(one, t): t for t in tickers}
        for n, job in enumerate(as_completed(jobs), 1):
            t, p, err = job.result()
            if p is not None:
                profiles[t] = p
            else:
                missing.append(t)
                errors[t] = err
                print(f"  no profile for {t}: {err}", flush=True)
            if progress and (n % progress == 0 or n == len(tickers)):
                print(f"{n:,}/{len(tickers):,} tickers: {len(profiles):,} profiles, {len(missing):,} missing, "
                      f"{time.monotonic() - started:.0f}s", flush=True)
    except BaseException:
        pool.shutdown(wait=False, cancel_futures=True)
        if profiles:
            folder = _save(captured, tickers, profiles, missing, partial=True)
            print(f"stopped early: {len(profiles):,} profiles stored in {folder}", flush=True)
        raise
    pool.shutdown()
    folder = _save(captured, tickers, profiles, missing)
    cov = _payload(captured, tickers, profiles, missing)["coverage"]
    print(f"profiles for {len(profiles):,} of {len(tickers):,} tickers ({len(missing):,} missing); "
          f"description {cov['description']:,}, employees {cov['employees']:,}, officers {cov['officers']:,}, "
          f"governance {cov['governance']:,}; {time.monotonic() - started:.0f}s -> {folder}", flush=True)
    return folder
