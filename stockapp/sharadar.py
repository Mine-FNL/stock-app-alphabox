"""Sharadar (paid): the five whole tables the app reads, each as one bulk zip.

    TICKERS   every US ticker, listed and delisted: name, sector, industry, category, currency
    SF1       fundamentals as reported (the builders keep the ARQ, ART and ARY rows only, never restated ones)
    SEP       daily prices: close (split-adjusted) and closeadj (splits, dividends, spinoffs)
    DAILY     daily valuations: market cap, enterprise value, P/E and so on
    EVENTS    8-K event codes per filing

The key is read from SHARADAR_API_KEY (or NASDAQ_DATA_LINK_API_KEY) at run time only, never stored or logged. Two routes:
    via="sharadar"  api.sharadar.com, for a key bought at sharadar.com (the one-month bundle); the key goes in a header
    via="nasdaq"    data.nasdaq.com datatables, for a Nasdaq Data Link subscription key; bulk export, polled until ready
A key from one does not work on the other.
"""
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

TABLES = ("TICKERS", "SF1", "SEP", "DAILY", "EVENTS")
ENVS = ("SHARADAR_API_KEY", "NASDAQ_DATA_LINK_API_KEY")
ROUTES = {"sharadar": "https://api.sharadar.com/v1.0/data/", "nasdaq": "https://data.nasdaq.com/api/v3/datatables/SHARADAR/"}


def key() -> str:
    for e in ENVS:
        k = os.environ.get(e, "").strip()
        if k:
            return k
    raise SystemExit(f"Set {ENVS[0]} to your Sharadar API key (export it in this shell; it is never saved). Nothing was fetched.")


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


def bulk(table: str, via: str, k: str) -> bytes:
    """One table, whole, as the zip Sharadar serves."""
    if via == "sharadar":
        raw = _open(ROUTES["sharadar"] + f"{table}?years=full", {"x-api-key": k})
    elif via == "nasdaq":
        url = ROUTES["nasdaq"] + f"{table}.json?" + urllib.parse.urlencode({"qopts.export": "true", "api_key": k})
        for _ in range(240):
            f = json.loads(_open(url, {}))["datatable_bulk_download"]["file"]
            if f.get("status") == "fresh" and f.get("link"):
                raw = _open(f["link"], {})
                break
            time.sleep(15)
        else:
            raise SystemExit(f"export of {table} not ready after an hour")
    else:
        raise SystemExit(f"via must be one of {sorted(ROUTES)}")
    if raw[:2] != b"PK":
        raise SystemExit(f"Sharadar {table}: the answer is not a zip ({raw[:200]!r})")
    return raw
