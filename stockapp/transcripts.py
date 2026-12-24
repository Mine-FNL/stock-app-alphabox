"""Recent earnings-call transcript links from public Motley Fool quote pages (free, no key, no transcript text).

    fetch(tickers, workers, limit, retries)   one compact snapshot into raw/transcripts/<UTC time>/transcripts.json.gz:  # 5 workers by default
        {"v": 1, "fetched": UTC ISO, "source": "The Motley Fool", "universe": tickers asked for, "ok": pages fetched,
         "missing": tickers with no quote page, "errors": failed, "tickers": {TICKER: [[date, title, url], ...]}}
        Newest first, duplicates by link removed, at most 8 per company. Only the date (from the link), title and link to
        the publisher's page are kept: the transcript article page is never fetched and no transcript text is stored.
    parse(html, base)                 transcript links and headlines in a quote page -> compact rows
    clean(items, limit)               validate, deduplicate, sort newest first, cap at limit
    canonical_url(value, base)        one transcript link on www.fool.com as https, or None
    quote_urls(ticker, exchange)      the Motley Fool quote page paths to try, the known exchange first
    universe()                        listed US stocks and their exchange, from the newest Sharadar TICKERS file

Motley Fool quote pages carry a transcript list in their embedded page data (and sometimes anchor links). Links look like
/earnings/call-transcripts/YYYY/MM/DD/slug/ with the date in the URL; titles come from an anchor, the embedded headline, or
the slug. A quote page that doesn't exist is tried on the other exchange paths before being counted as missing; pages that
exist without transcripts are kept as companies with nothing to show. Partial results are stored when some tickers fail.
"""
import csv
import datetime as dt
import gzip
import html as html_lib
import json
import pathlib
import random
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

import stockapp

DATASET = "transcripts"
FILE = "transcripts.json.gz"
VERSION = 1
MAX_ITEMS = 8
TITLE_MAX = 180
LINK_MAX = 400
WORKERS = 5
RETRIES = 3
TIMEOUT = 20.0
BASE = "https://www.fool.com"
HOSTS = ("www.fool.com", "fool.com")
QUOTE = "https://www.fool.com/quote/{market}/{symbol}/"
MARKETS = ("nasdaq", "nyse", "nysemkt", "otc")
MARKET_FOR = {
    "NASDAQ": "nasdaq", "NASDAQGS": "nasdaq", "NASDAQGM": "nasdaq", "NASDAQCM": "nasdaq",
    "NYSE": "nyse", "NYSE ARCA": "nyse", "BATS": "nyse",
    "AMEX": "nysemkt", "NYSE AMERICAN": "nysemkt", "NYSE MKT": "nysemkt",
    "OTC": "otc", "OTCQB": "otc", "OTCQX": "otc", "PINK": "otc", "PINKSHEETS": "otc",
}
USER_AGENT = "AlphaBox/1.0 (earnings-call transcript links; +https://stock-app.tmp-r-9-u-y0.workers.dev/)"
TICKER_RE = re.compile(r"[A-Z][A-Z0-9.\-]{0,11}")
PATH_RE = re.compile(r"^/earnings/call-transcripts/(\d{4})/(\d{2})/(\d{2})/([a-z0-9][a-z0-9-]*)/?$")
PATH_FIND_RE = re.compile(r"/earnings/call-transcripts/(\d{4})/(\d{2})/(\d{2})/([a-z0-9][a-z0-9-]*)/?")
ISO_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def clean_text(v, limit: int = TITLE_MAX) -> str:
    """One line of text, whitespace collapsed, cut to `limit` characters."""
    if not isinstance(v, str):
        return ""
    s = re.sub(r"[\x00-\x1f\x7f]+", " ", v)
    s = re.sub(r"\s+", " ", s).strip()
    return s if len(s) <= limit else s[:limit - 1].rstrip() + "…"


def title_from_slug(slug: str) -> str:
    """A readable title from a transcript link's slug, used when the page gives no headline."""
    words = [w for w in str(slug or "").replace("_", "-").split("-") if w]
    return " ".join(w[:1].upper() + w[1:] for w in words)


def valid_date(date: str) -> str | None:
    """A real calendar date as YYYY-MM-DD, or None."""
    if not isinstance(date, str) or not ISO_RE.fullmatch(date.strip()):
        return None
    try:
        d = dt.date.fromisoformat(date.strip())
    except ValueError:
        return None
    return d.isoformat() if 1990 <= d.year <= 2100 else None


def canonical_url(value, base: str = BASE) -> str | None:
    """A link to a Motley Fool earnings-call transcript as an https www.fool.com URL, or None for anything else."""
    if not isinstance(value, str):
        return None
    s = html_lib.unescape(value).strip()
    if not s or len(s) > LINK_MAX or any(ch.isspace() for ch in s):
        return None
    try:
        u = urllib.parse.urlsplit(s)
    except ValueError:
        return None
    if u.scheme and u.scheme.lower() not in ("http", "https"):
        return None
    if not u.scheme:
        try:
            u = urllib.parse.urlsplit(urllib.parse.urljoin(base, s))
        except ValueError:
            return None
    if u.scheme.lower() not in ("http", "https"):
        return None
    host = (u.hostname or "").lower()
    if host not in HOSTS:
        return None
    m = PATH_RE.fullmatch(u.path)
    if not m or not valid_date(f"{m[1]}-{m[2]}-{m[3]}"):
        return None
    path = u.path if u.path.endswith("/") else u.path + "/"
    return "https://www.fool.com" + path


def link_date(url: str) -> str | None:
    """The YYYY-MM-DD date carried by a transcript link, or None."""
    u = canonical_url(url)
    if not u:
        return None
    m = PATH_RE.fullmatch(urllib.parse.urlsplit(u).path)
    return f"{m[1]}-{m[2]}-{m[3]}" if m else None


def link_slug(url: str) -> str | None:
    u = canonical_url(url)
    if not u:
        return None
    m = PATH_RE.fullmatch(urllib.parse.urlsplit(u).path)
    return m[4] if m else None


def _unescape_flight(html: str) -> str:
    """Decode the escaped JSON quotes and slashes used in the quote page's embedded data."""
    s = html.replace("\\/", "/").replace('\\"', '"')
    s = s.replace("\\u0026", "&")
    return html_lib.unescape(s)


def _headline_after(s: str, start: int, end: int) -> str:
    """The first JSON headline in s[start:end], decoded; empty when there isn't one."""
    chunk = s[start:end]
    m = re.search(r'"headline"\s*:\s*"((?:[^"\\]|\\.)*)"', chunk)
    if not m:
        return ""
    raw = '"' + m[1] + '"'
    try:
        return clean_text(json.loads(raw), TITLE_MAX)
    except ValueError:
        return clean_text(m[1].replace('\\"', '"'), TITLE_MAX)


def parse(html: str, base: str = BASE) -> list[list[str]]:
    """Transcript rows from one quote page: [date, title, url], newest first, deduplicated, at most MAX_ITEMS.

    Reads transcript anchors and the page's embedded transcript entries. Other links, malformed dates and links to other
    sites are ignored. Titles come from an anchor, the embedded headline, or the link's slug; transcript text is never read.
    """
    if not isinstance(html, str) or not html.strip():
        return []
    anchors: dict[str, str] = {}
    for m in re.finditer(r"<a\b[^>]*\bhref\s*=\s*([\"'])(.*?)\1[^>]*>(.*?)</a>", html, re.I | re.S):
        url = canonical_url(m[2], base)
        if not url or url in anchors:
            continue
        title = clean_text(re.sub(r"<[^>]+>", " ", html_lib.unescape(m[3])), TITLE_MAX)
        if title:
            anchors[url] = title

    # Anchors were handled above with their own host check; scan the rest of the page for embedded transcript paths.
    s = _unescape_flight(re.sub(r"<a\b[^>]*>.*?</a>", " ", html, flags=re.I | re.S))
    matches = list(PATH_FIND_RE.finditer(s))
    found: dict[str, list] = {}
    # the headline belongs to the path just before it: search up to the next transcript path occurrence, or a short
    # window after the last one
    for i, m in enumerate(matches):
        before = s[max(0, m.start() - 120):m.start()]
        host = re.search(r"https?://([^/\s\"'<>]+)$", before, re.I)
        if host and host.group(1).lower().split(":")[0] not in HOSTS:
            continue
        url = canonical_url(BASE + m[0], base)
        if not url:
            continue
        end = matches[i + 1].start() if i + 1 < len(matches) else min(len(s), m.end() + 1500)
        headline = _headline_after(s, m.end(), max(end, m.end()))
        title = anchors.get(url) or headline or title_from_slug(m[4])
        date = f"{m[1]}-{m[2]}-{m[3]}"
        if url not in found:
            found[url] = [date, title, url]
    # links that appear only as anchors (no path in the page text) still count
    for url, title in anchors.items():
        if url not in found:
            date = link_date(url)
            if date:
                found[url] = [date, title, url]
    return clean(list(found.values()))


def clean(items, limit: int = MAX_ITEMS) -> list[list[str]]:
    """Valid rows from parsed or stored transcript entries, newest first, deduplicated by link, at most `limit`."""
    out, seen = [], set()
    for r in items if isinstance(items, (list, tuple)) else []:
        if isinstance(r, dict):
            date, title, link = r.get("date"), r.get("title"), r.get("url") or r.get("link")
        elif isinstance(r, (list, tuple)) and len(r) >= 3:
            date, title, link = r[:3]
        else:
            continue
        date = valid_date(date)
        url = canonical_url(link)
        if not date or not url:
            continue
        title = clean_text(title, TITLE_MAX) or title_from_slug(link_slug(url) or "")
        if not title:
            continue
        if url in seen:
            continue
        seen.add(url)
        out.append([date, title, url])
    out.sort(key=lambda r: (r[0], r[1].casefold()), reverse=True)
    return out[:max(0, int(limit))]


def symbol(ticker: str) -> str:
    """How a ticker appears in a Motley Fool quote URL (BRK.B and BRK-B -> brkb)."""
    return re.sub(r"[^a-z0-9]", "", str(ticker or "").lower())


def market_for(exchange: str | None) -> str | None:
    """Motley Fool's quote market path for a Sharadar exchange name, or None when unknown."""
    e = " ".join(str(exchange or "").upper().split())
    if not e:
        return None
    if e in MARKET_FOR:
        return MARKET_FOR[e]
    if "OTC" in e or "PINK" in e:
        return "otc"
    if "AMEX" in e or "MKT" in e or "AMERICAN" in e:
        return "nysemkt"
    if e.startswith("NASDAQ"):
        return "nasdaq"
    if e.startswith("NYSE") or "ARCA" in e or "BATS" in e:
        return "nyse"
    return None


def quote_urls(ticker: str, exchange: str | None = "") -> list[str]:
    """The Motley Fool quote pages to try for a ticker: its exchange first, then the other exchange paths."""
    sym = symbol(ticker)
    if not sym:
        return []
    first = market_for(exchange)
    order = ([first] if first else []) + [m for m in MARKETS if m != first]
    return [QUOTE.format(market=m, symbol=sym) for m in order]


def universe() -> list[tuple[str, str]]:
    """The listed US stocks (table stocks, isdelisted N) and their exchange, from the newest Sharadar TICKERS file."""
    files = stockapp.sharadar_files("tickers")
    out: dict[str, str] = {}
    for cols, f in stockapp.csv_streams(files):
        at = {c: i for i, c in enumerate(cols)}
        ti, tab, de, ex = at.get("ticker"), at.get("table"), at.get("isdelisted"), at.get("exchange")
        if ti is None or tab is None or de is None:
            continue
        for row in csv.reader(line.decode("utf-8", "replace") for line in f):
            if len(row) <= max(ti, tab, de):
                continue
            if row[tab].strip().lower() != "stocks" or row[de].strip().upper() != "N":
                continue
            t = row[ti].strip().upper()
            if TICKER_RE.fullmatch(t):
                e = row[ex].strip().upper() if ex is not None and len(row) > ex else ""
                out.setdefault(t, e)
    if not out:
        raise stockapp.Empty(f"no listed stocks in {files[0]}")
    return sorted(out.items())


def _read(url: str, timeout: float = TIMEOUT) -> str:
    """One public quote page as text. A polite User-Agent; gzip and deflate responses are decoded."""
    headers = {"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5",
               "Accept-Language": "en-US,en;q=0.9", "Accept-Encoding": "gzip, deflate"}
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw, enc = r.read(), (r.headers.get("Content-Encoding") or "").lower()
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
            raw, enc = r.read(), (r.headers.get("Content-Encoding") or "").lower()
    if enc == "gzip":
        try:
            raw = gzip.decompress(raw)
        except OSError:
            pass
    elif enc == "deflate":
        import zlib
        try:
            raw = zlib.decompress(raw)
        except zlib.error:
            try:
                raw = zlib.decompress(raw, -zlib.MAX_WBITS)
            except zlib.error:
                pass
    return raw.decode("utf-8", "replace")


def _retry_delay(attempt: int, base: float = 1.2) -> float:
    return base * (2 ** attempt) + random.random() * 0.4


def fetch(tickers=None, workers: int = WORKERS, limit: int = 0, retries: int = RETRIES, get=None,
          timeout: float = TIMEOUT, progress: int = 200) -> pathlib.Path:
    """Fetch transcript links for `tickers` (default: universe()) and store one compressed snapshot. Partial results are
    kept when some tickers fail; a run where no quote page was fetched stores nothing."""
    get = get or (lambda url: _read(url, timeout))
    captured = stockapp.captured_now()
    now = dt.datetime.now(dt.timezone.utc)
    if tickers is None:
        pairs = list(universe())
    else:
        pairs = []
        for x in tickers:
            if isinstance(x, (list, tuple)) and len(x) >= 2:
                pairs.append((str(x[0]).strip().upper(), str(x[1] or "").strip().upper()))
            else:
                pairs.append((str(x).strip().upper(), ""))
    pairs = [(t, e) for t, e in pairs if t]
    seen_t, unique = set(), []
    for p in pairs:
        if p[0] not in seen_t:
            seen_t.add(p[0])
            unique.append(p)
    pairs = unique
    if limit:
        pairs = pairs[:int(limit)]
    if not pairs:
        raise SystemExit("no tickers to fetch transcript links for")
    workers, retries = max(1, min(12, int(workers))), max(1, int(retries))

    def one(pair):
        t, ex = pair
        urls = quote_urls(t, ex)
        if not urls:
            return t, [], "missing", None
        last_err = None
        got_page = False
        for url in urls:
            html = None
            failed = False
            for attempt in range(retries):
                try:
                    html = get(url)
                    break
                except urllib.error.HTTPError as e:
                    if e.code in (400, 404, 410):       # no quote page at this path: try the other exchange paths
                        last_err = None
                        break
                    last_err = f"HTTP {e.code}: {str(e)[:120]}"
                    if e.code < 500 and e.code not in (408, 429):
                        failed = True
                        break
                    if attempt < retries - 1:
                        time.sleep(_retry_delay(attempt))
                    else:
                        failed = True
                except Exception as e:          # noqa: BLE001: network errors are worth another try
                    last_err = f"{type(e).__name__}: {str(e)[:120]}"
                    if attempt < retries - 1:
                        time.sleep(_retry_delay(attempt))
                    else:
                        failed = True
            if html is not None:
                got_page = True
                try:
                    return t, parse(html), "ok", None
                except Exception as e:          # noqa: BLE001: one bad page must not stop the rest
                    return t, [], "error", f"{type(e).__name__}: {str(e)[:120]}"
            if failed:
                break
        if got_page:
            return t, [], "ok", None
        if last_err:
            return t, [], "error", last_err
        return t, [], "missing", None

    by: dict[str, list] = {}
    errors: list[tuple[str, str]] = []
    ok = missing = done = 0
    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        jobs = {pool.submit(one, p): p[0] for p in pairs}
        for fut in as_completed(jobs):
            t = jobs[fut]
            done += 1
            try:
                ticker, rows, status, err = fut.result()
                if status == "ok":
                    ok += 1
                    if rows:
                        by[ticker] = rows
                elif status == "missing":
                    missing += 1
                else:
                    errors.append((ticker, err or "failed"))
                    if len(errors) <= 5:
                        print(f"transcripts: {ticker} failed: {errors[-1][1]}", flush=True)
            except Exception as e:              # noqa: BLE001: a worker error is recorded and the rest kept
                errors.append((t, f"{type(e).__name__}: {str(e)[:160]}"))
                if len(errors) <= 5:
                    print(f"transcripts: {t} failed: {errors[-1][1]}", flush=True)
            if progress and (done % progress == 0 or done == len(pairs)):
                print(f"transcripts: {done:,}/{len(pairs):,} asked, {len(by):,} with transcript links, "
                      f"{missing:,} with no quote page, {len(errors):,} failed, {time.monotonic() - started:.0f}s", flush=True)
    if ok == 0:
        raise SystemExit(f"Motley Fool returned no quote pages for any of {len(pairs)} tickers; nothing stored")
    data = {"v": VERSION, "fetched": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "source": "The Motley Fool",
            "universe": len(pairs), "ok": ok, "missing": missing, "errors": len(errors),
            "tickers": {t: by[t] for t in sorted(by)}}
    blob = json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode()
    gz = gzip.compress(blob, compresslevel=9, mtime=0)
    dest = stockapp.store_bytes(gz, FILE, DATASET, captured)
    print(f"transcripts: {len(by):,} of {len(pairs):,} companies have transcript links, {missing:,} with no quote page, "
          f"{len(errors):,} failed; stored {dest}", flush=True)
    return dest.parent
