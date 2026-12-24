"""Prediction markets' expectations for companies' next quarterly results, from Kalshi and Polymarket. Free, no key.

    fetch()   into raw/prediction-markets/<UTC time>/:
        kalshi.json.gz      open markets in Kalshi's earnings series (EPS, revenue, guidance and results date): for each
                            event, its company period and every active threshold market with its yes bid, ask, last trade,
                            volume and open interest
        polymarket.json.gz  active Polymarket events tagged Earnings (will the company beat quarterly earnings?) or KPIs
                            (quarterly revenue, margins, guidance and other results figures), with each market's quoted
                            chance, volume and liquidity
        meta.json           the fetch time and anything either venue failed to answer

The two venues open these markets near a company's results date and close or finalise them around the release. The build
(scripts/build_predictions.py) matches them to the companies on the site and decides which belong to the next results.
"""
import concurrent.futures
import gzip
import json
import pathlib
import threading
import time

import stockapp

DATASET = "prediction-markets"
KALSHI_API = "https://api.elections.kalshi.com/trade-api/v2"
GAMMA_API = "https://gamma-api.polymarket.com"
KALSHI_TAGS = ("EPS", "Revenue", "Guidance", "Earnings date")
POLY_TAG_SLUGS = ("earnings", "kpis")
_local = threading.local()


class _Pace:
    """At most one request every `gap` seconds across every Kalshi thread."""
    def __init__(self, gap: float):
        self.gap, self.next, self.lock = gap, 0.0, threading.Lock()

    def wait(self) -> None:
        with self.lock:
            now = time.monotonic()
            at = max(now, self.next)
            self.next = at + self.gap
        time.sleep(at - now)


def _session():
    import requests
    s = getattr(_local, "session", None)
    if s is None:
        s = requests.Session()
        s.headers.update({"User-Agent": "stock-app prediction markets fetch", "Accept": "application/json"})
        _local.session = s
    return s


def _json(url: str, params: dict | None = None, tries: int = 5, pace: _Pace | None = None):
    last = None
    for attempt in range(tries):
        try:
            if pace:
                pace.wait()
            r = _session().get(url, params=params, timeout=60)
            if r.status_code == 429 or r.status_code >= 500:
                last = RuntimeError(f"{r.status_code} from {url}")
                wait = min(2.0 * (attempt + 1), 12)
                try:
                    wait = max(wait, min(float(r.headers.get("Retry-After", 0)), 30))
                except (TypeError, ValueError):
                    pass
                time.sleep(wait)
                continue
            r.raise_for_status()
            return r.json()
        except Exception as e:  # noqa: BLE001: network libraries raise many kinds
            last = e
            if attempt == tries - 1:
                break
            time.sleep(min(2.0 * (attempt + 1), 12))
    raise last if last else RuntimeError(url)


def _num(v) -> float | None:
    try:
        x = float(v)
        return x if x == x and abs(x) != float("inf") else None
    except (TypeError, ValueError):
        return None


def kalshi_series() -> list[dict]:
    """Kalshi's series whose markets settle on quarterly results figures: EPS, revenue, guidance and results date."""
    r = _json(f"{KALSHI_API}/series", {"category": "Financials", "limit": 200})
    out = []
    for s in (r or {}).get("series") or []:
        if set(s.get("tags") or []) & set(KALSHI_TAGS):
            out.append(s)
    return out


def _kalshi_event(e: dict, s: dict) -> dict | None:
    """One Kalshi event with its active markets, or None when it has none."""
    ms = []
    for m in e.get("markets") or []:
        if (m.get("status") or "") not in ("active", "open"):
            continue
        ms.append({
            "ticker": m.get("ticker"), "title": m.get("title"), "yes_sub_title": m.get("yes_sub_title"),
            "strike_type": m.get("strike_type"), "floor_strike": m.get("floor_strike"), "cap_strike": m.get("cap_strike"),
            "last": _num(m.get("last_price_dollars")), "bid": _num(m.get("yes_bid_dollars")), "ask": _num(m.get("yes_ask_dollars")),
            "volume": _num(m.get("volume_fp") if m.get("volume_fp") is not None else m.get("volume")),
            "oi": _num(m.get("open_interest_fp") if m.get("open_interest_fp") is not None else m.get("open_interest")),
            "close": m.get("close_time"), "expires": m.get("expected_expiration_time"),
            "rules": m.get("rules_primary"),
        })
    if not ms:
        return None
    return {
        "event_ticker": e.get("event_ticker"), "series_ticker": e.get("series_ticker"),
        "title": e.get("title"), "sub_title": e.get("sub_title"), "product_metadata": e.get("product_metadata"),
        "series_title": s.get("title"), "series_tags": s.get("tags") or [], "frequency": s.get("frequency"),
        "rules_primary": e.get("rules_primary") or ms[0].get("rules"),
        "markets": ms,
    }


def kalshi_fetch(parallel: int = 6) -> dict:
    """Open Kalshi events in the earnings series (one paced request per series)."""
    series = kalshi_series()
    if not series:
        raise stockapp.Empty("Kalshi lists no earnings series")
    pace = _Pace(0.15)

    def one(s: dict):
        cursor, events = "", []
        try:
            while True:
                p = {"series_ticker": s["ticker"], "limit": 200, "with_nested_markets": "true"}
                if cursor:
                    p["cursor"] = cursor
                r = _json(f"{KALSHI_API}/events", p, pace=pace)
                events += r.get("events") or []
                cursor = r.get("cursor") or ""
                if not cursor:
                    break
        except Exception as e:  # noqa: BLE001: one series failing shouldn't drop the rest
            return s["ticker"], [], str(e)
        out = []
        for e in events:
            ev = _kalshi_event(e, s)
            if ev:
                out.append(ev)
        return s["ticker"], out, None

    found, failed = [], []
    with concurrent.futures.ThreadPoolExecutor(max_workers=parallel) as pool:
        for ticker, got, err in pool.map(one, series):
            found += got
            if err:
                failed.append(ticker)
    if failed:
        print(f"warning: Kalshi gave no answer for {len(failed)} of {len(series)} series: {' '.join(failed[:8])}", flush=True)
    if not found:
        raise stockapp.Empty("Kalshi returned no open earnings markets")
    found.sort(key=lambda e: e.get("event_ticker") or "")
    return {"events": found, "series": len(series), "failed": sorted(failed)}


def _poly_event(e: dict) -> dict | None:
    """One active Polymarket event, trimmed to the fields the build and page use."""
    markets = []
    for m in e.get("markets") or []:
        if m.get("closed") or m.get("active") is False:
            continue
        markets.append({k: m.get(k) for k in (
            "id", "question", "slug", "groupItemTitle", "outcomes", "outcomePrices", "bestBid", "bestAsk",
            "lastTradePrice", "volume", "liquidity", "endDate", "active", "closed")})
    if not markets:
        return None
    return {
        "id": str(e.get("id") or ""), "title": e.get("title"), "slug": e.get("slug"), "ticker": e.get("ticker"),
        "endDate": e.get("endDate"), "startDate": e.get("startDate"), "updatedAt": e.get("updatedAt"),
        "active": e.get("active"), "closed": e.get("closed"),
        "tags": [t.get("slug") for t in e.get("tags") or []],
        "series": [s.get("slug") for s in e.get("series") or []],
        "description": e.get("description") or "",
        "markets": markets,
    }


def _poly_events(slug: str) -> list[dict]:
    out, offset = [], 0
    while True:
        r = _json(f"{GAMMA_API}/events", {"tag_slug": slug, "closed": "false", "limit": 500, "offset": offset})
        if not isinstance(r, list):
            raise stockapp.Empty(f"Polymarket gave no event list for {slug}")
        out += r
        if len(r) < 500:
            break
        offset += len(r)
    return out


def polymarket_fetch() -> dict:
    """Active Polymarket events tagged Earnings or KPIs."""
    events, seen = [], set()
    for slug in POLY_TAG_SLUGS:
        for e in _poly_events(slug):
            eid = str(e.get("id") or "")
            if not eid or eid in seen or not e.get("active") or e.get("closed"):
                continue
            seen.add(eid)
            ev = _poly_event(e)
            if ev:
                events.append(ev)
    if not events:
        raise stockapp.Empty("Polymarket returned no active earnings events")
    events.sort(key=lambda e: (e.get("endDate") or "", e.get("id") or ""))
    return {"events": events}


def fetch() -> pathlib.Path:
    """Fetch both venues into one new raw folder; either venue failing leaves the other in place."""
    captured, folder, notes = stockapp.captured_now(), None, []
    for name, fn in (("kalshi.json.gz", kalshi_fetch), ("polymarket.json.gz", polymarket_fetch)):
        try:
            got = fn()
            blob = gzip.compress(json.dumps({"at": captured, **got}, separators=(",", ":"), allow_nan=False).encode(), compresslevel=6)
            folder = stockapp.store_bytes(blob, name, DATASET, captured).parent
            print(f"{name}: {len(got['events'])} events", flush=True)
        except Exception as e:  # noqa: BLE001: either venue failing leaves the other in place
            print(f"{name} unavailable: {e}", flush=True)
            notes.append(f"{name}: {e}")
    if folder is None:
        raise stockapp.Empty("No prediction market data from Kalshi or Polymarket")
    stockapp.store_bytes(json.dumps({"at": captured, "notes": notes}).encode(), "meta.json", DATASET, captured)
    return folder


def load(name: str) -> dict:
    """The newest stored file of this dataset, parsed; {} when there is none."""
    found = sorted((stockapp.RAW / DATASET).glob(f"*/{name}"))
    if not found:
        return {}
    p = found[-1]
    try:
        return json.loads(gzip.decompress(p.read_bytes()) if p.suffix == ".gz" else p.read_text())
    except (OSError, ValueError) as e:
        print(f"skipping {p}: {e}")
        return {}
