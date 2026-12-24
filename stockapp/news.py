"""Recent company news headlines from Yahoo Finance (free, unofficial, through yfinance).

    fetch(tickers, limit, workers)   one compact snapshot into raw/yahoo-news/<UTC time>/news.json.gz:
        {"v": 1, "fetched": UTC ISO, "universe": tickers asked for, "ok": answered, "errors": failed,
         "tickers": {TICKER: [[published UTC ISO, title, publisher, link], ...]}}
        One item per headline: newest first, duplicates removed, the last 90 days, at most 25 per company.
        Only the headline, publisher, time and link are kept: no thumbnails, summaries or article text.
    parse(item)                      one yfinance/Yahoo news item -> {id, published, title, publisher, link, related} or None
    clean(items, now, days, limit)   parsed items for one company, filtered, deduplicated, newest first, compact rows
    universe()                       the site's listed US stocks, from the newest Sharadar TICKERS file (table stocks, isdelisted N)

Ticker.news is asked first (current yfinance 1.7.0 returns items with a nested "content" object: title, pubDate, provider,
canonicalUrl/clickThroughUrl, relatedTickers); when it fails or has nothing, the older Yahoo search news feed (flat title,
publisher, link, providerPublishTime, relatedTickers) is used. Both shapes are parsed defensively.
"""
import csv
import datetime as dt
import gzip
import json
import pathlib
import random
import re
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed

import stockapp

DATASET = "yahoo-news"
FILE = "news.json.gz"
VERSION = 1
MAX_ITEMS = 25
DAYS = 90
WORKERS = 6
TITLE_MAX = 240
PUBLISHER_MAX = 80
LINK_MAX = 1000
TICKER_RE = re.compile(r"[A-Z][A-Z0-9.\-]{0,11}")


def clean_text(v, limit: int) -> str:
    """One line of text, whitespace collapsed, cut to `limit` characters."""
    if not isinstance(v, str):
        return ""
    s = re.sub(r"[\x00-\x1f\x7f]+", " ", v)
    s = re.sub(r"\s+", " ", s).strip()
    return s if len(s) <= limit else s[:limit - 1].rstrip() + "…"


def safe_link(v) -> str | None:
    """An http(s) URL from a string or a {url: ...} object; anything else is refused."""
    if isinstance(v, dict):
        v = v.get("url")
    if not isinstance(v, str):
        return None
    s = v.strip()
    if not s or len(s) > LINK_MAX or any(ch.isspace() for ch in s):
        return None
    try:
        u = urllib.parse.urlsplit(s)
    except ValueError:
        return None
    if u.scheme.lower() not in ("http", "https") or not u.netloc:
        return None
    return s


def when(v) -> str | None:
    """A published time as UTC ISO seconds: unix seconds/milliseconds, or an ISO date string. None when unreadable."""
    d = None
    if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v:
        x = float(v) / (1000 if abs(v) >= 1e11 else 1)
        try:
            d = dt.datetime.fromtimestamp(x, dt.timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    elif isinstance(v, str):
        s = v.strip()
        if not s:
            return None
        if re.fullmatch(r"\d{9,13}(\.\d+)?", s):
            return when(float(s))
        try:
            d = dt.datetime.fromisoformat(s.replace("Z", "+00:00").replace("z", "+00:00"))
        except ValueError:
            return None
        if d.tzinfo is None:
            d = d.replace(tzinfo=dt.timezone.utc)
        d = d.astimezone(dt.timezone.utc)
    if d is None or not (1990 <= d.year <= 2100):
        return None
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse(item) -> dict | None:
    """One news item from Ticker.news (nested content) or Yahoo search (flat) as a plain record, or None if unusable."""
    if not isinstance(item, dict):
        return None
    c = item.get("content") if isinstance(item.get("content"), dict) else item
    if not isinstance(c, dict):
        return None
    title = clean_text(c.get("title") or item.get("title"), TITLE_MAX)
    if not title:
        return None
    published = when(c.get("pubDate") or c.get("displayTime") or c.get("providerPublishTime")
                     or item.get("pubDate") or item.get("providerPublishTime"))
    if not published:
        return None
    link = (safe_link(c.get("canonicalUrl")) or safe_link(c.get("clickThroughUrl")) or safe_link(c.get("link"))
            or safe_link(item.get("canonicalUrl")) or safe_link(item.get("clickThroughUrl")) or safe_link(item.get("link")))
    if not link:
        return None
    provider = c.get("provider") or item.get("provider") or c.get("publisher") or item.get("publisher")
    if isinstance(provider, dict):
        provider = provider.get("displayName") or provider.get("name") or provider.get("title")
    publisher = clean_text(provider, PUBLISHER_MAX)
    ident = c.get("id") or c.get("uuid") or item.get("id") or item.get("uuid")
    ident = clean_text(ident if isinstance(ident, str) else "", 200)
    related = c.get("relatedTickers") if isinstance(c.get("relatedTickers"), list) else item.get("relatedTickers")
    related = [x.upper() for x in related if isinstance(x, str) and x.strip()] if isinstance(related, list) else []
    return {"id": ident, "published": published, "title": title, "publisher": publisher, "link": link, "related": related}


def _keys(p: dict) -> list[str]:
    out = []
    if p.get("id"):
        out.append("id:" + p["id"].lower())
    if p.get("link"):
        out.append("link:" + p["link"])
    title = re.sub(r"[^a-z0-9]+", " ", p.get("title", "").lower()).strip()
    if title:
        out.append("title:" + title)
    return out


def clean(parsed, now: dt.datetime | None = None, days: int = DAYS, limit: int = MAX_ITEMS) -> list[list[str]]:
    """Parsed items for one company: the last `days` days, duplicates by id/link/title dropped, newest first, at most `limit`."""
    now = now or dt.datetime.now(dt.timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=dt.timezone.utc)
    cutoff = (now - dt.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    ceil = (now + dt.timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    keep = [p for p in parsed if p and cutoff <= p["published"] <= ceil]
    keep.sort(key=lambda p: (p["published"], p.get("title", "")), reverse=True)
    out, seen = [], set()
    for p in keep:
        keys = _keys(p)
        if not keys or any(k in seen for k in keys):
            continue
        seen.update(keys)
        out.append([p["published"], p["title"], p.get("publisher", ""), p["link"]])
        if len(out) >= limit:
            break
    return out


def process(items, now: dt.datetime | None = None, days: int = DAYS, limit: int = MAX_ITEMS) -> list[list[str]]:
    """Raw news items from one company's feed -> compact rows."""
    return clean([p for p in (parse(x) for x in (items or [])) if p], now, days, limit)


def universe() -> list[str]:
    """The listed US stocks (table stocks, isdelisted N) from the newest whole-market Sharadar TICKERS file."""
    files = stockapp.sharadar_files("tickers")
    out: set[str] = set()
    for cols, f in stockapp.csv_streams(files):
        at = {c: i for i, c in enumerate(cols)}
        ti, tab, de = at.get("ticker"), at.get("table"), at.get("isdelisted")
        if ti is None or tab is None or de is None:
            continue
        for row in csv.reader(line.decode("utf-8", "replace") for line in f):
            if len(row) <= max(ti, tab, de):
                continue
            if row[tab].strip().lower() != "stocks" or row[de].strip().upper() != "N":
                continue
            t = row[ti].strip().upper()
            if TICKER_RE.fullmatch(t):
                out.add(t)
    if not out:
        raise stockapp.Empty(f"no listed stocks in {files[0]}")
    return sorted(out)


def _search(t: str) -> list:
    import yfinance as yf
    s = yf.Search(t, news_count=MAX_ITEMS, max_results=0, include_cb=False, lists_count=0, recommended=0,
                  include_research=False, include_nav_links=False)
    return list(s.news or [])


def _retry(fn, tries: int = 3, base: float = 1.5):
    last = None
    for attempt in range(tries):
        try:
            return fn()
        except Exception as e:          # yfinance raises its own and the network's errors; all are worth another try
            last = e
            if attempt < tries - 1:
                time.sleep(base * (2 ** attempt) + random.random() * .5)
    raise last


def fetch(tickers: list[str] | None = None, limit: int = 0, workers: int = WORKERS) -> pathlib.Path:
    """Fetch recent headlines for `tickers` (default: universe()) and store one compressed snapshot. Partial results are
    kept when some tickers fail; a run where every ticker fails stores nothing."""
    captured = stockapp.captured_now()
    now = dt.datetime.now(dt.timezone.utc)
    if tickers is None:
        tickers = universe()
    tickers = [t.strip().upper() for t in tickers if t and t.strip()]
    if limit:
        tickers = tickers[:limit]
    if not tickers:
        raise SystemExit("no tickers to fetch news for")
    state = {"fail": 0, "off": False}
    lock = threading.Lock()

    def one(t: str):
        import yfinance as yf
        raw, parsed = None, []
        with lock:
            stream = not state["off"]
        if stream:
            try:
                raw = list(yf.Ticker(t).news or [])
                with lock:
                    state["fail"] = 0
                parsed = [p for p in (parse(x) for x in raw) if p]
            except Exception:
                with lock:
                    state["fail"] += 1
                    if state["fail"] >= 3 and not state["off"]:
                        state["off"] = True
                        print("news: Ticker.news is unavailable, using Yahoo search news for the rest", flush=True)
        if raw is None or not parsed:
            raw = _retry(lambda: _search(t))
            parsed = [p for p in (parse(x) for x in raw) if p]
        return clean(parsed, now)

    by: dict[str, list] = {}
    errors: list[tuple[str, str]] = []
    ok = done = 0
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        jobs = {pool.submit(one, t): t for t in tickers}
        for fut in as_completed(jobs):
            t = jobs[fut]
            done += 1
            try:
                rows = fut.result()
                ok += 1
                if rows:
                    by[t] = rows
            except Exception as e:
                msg = f"{type(e).__name__}: {str(e)[:160]}"
                errors.append((t, msg))
                if len(errors) <= 5:
                    print(f"news: {t} failed: {msg}", flush=True)
            if done % 200 == 0 or done == len(tickers):
                print(f"news: {done:,}/{len(tickers):,} asked, {len(by):,} with recent headlines, {len(errors):,} failed", flush=True)
    if ok == 0:
        raise SystemExit(f"Yahoo returned no news for any of {len(tickers)} tickers; nothing stored")
    data = {"v": VERSION, "fetched": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "universe": len(tickers), "ok": ok,
            "errors": len(errors), "tickers": {t: by[t] for t in sorted(by)}}
    blob = json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode()
    gz = gzip.compress(blob, compresslevel=9, mtime=0)
    dest = stockapp.store_bytes(gz, FILE, DATASET, captured)
    print(f"news: {len(by):,} of {len(tickers):,} companies have recent headlines, {len(errors):,} failed; stored {dest}", flush=True)
    return dest.parent
