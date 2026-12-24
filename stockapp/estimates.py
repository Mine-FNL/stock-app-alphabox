"""Analyst estimates, ratings and price targets from Yahoo Finance (free, unofficial, through yfinance).

    fetch(tickers=None, workers=6, limit=None, minutes=90)
        one compact gzipped JSON snapshot into raw/yahoo-estimates/<UTC time>/estimates.json.gz:
        every ticker's price targets, rating counts by month, earnings and revenue estimates for the current and next quarter
        and year, earnings estimate trend and revision counts, past earnings against estimates, the next earnings date, the
        next ex-dividend and dividend payment dates, and recent rating and price-target changes. Per ticker it keeps fetched_at
        and source; tickers with nothing on file are listed under "no_data", and failures under "failed". A ticker Yahoo
        can't serve is retried with backoff and skipped.
    universe()
        the site's active US stocks: TICKERS with table stocks, isdelisted N, not preferred or a fund, priced in the last
        RECENT_DAYS days; falls back to the built site's company list when no raw TICKERS file is here.
    parse(result, now=None)
        one quoteSummary result (the modules below) to the compact fields; None when there is nothing useful on file.

Yahoo's quoteSummary is asked for all the modules in one request per ticker, through yfinance's shared session and crumb.
It is unofficial: fields can disappear, so every one is optional and missing values stay out (null on the page).
"""
import datetime as dt
import gzip
import json
import math
import pathlib
import random
import re
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from zoneinfo import ZoneInfo

import pandas as pd

import stockapp

DATASET = "yahoo-estimates"
SOURCE = "Yahoo Finance via yfinance"
MODULES = ("financialData", "recommendationTrend", "earningsTrend", "earningsHistory", "upgradeDowngradeHistory", "calendarEvents")
QUERY = "https://query2.finance.yahoo.com/v10/finance/quoteSummary/"
PERIODS = ("0q", "+1q", "0y", "+1y")
RECENT_DAYS = 45
EASTERN = ZoneInfo("America/New_York")
# Categories in TICKERS that are not the operating companies this screen is for. Funds live in another table, but wording varies.
SKIP_KIND = re.compile(r"\b(preferred|fund|funds|etf|warrants?|rights?|units?|closed[- ]end)\b", re.I)


def five(v):
    """Five significant figures for storage, or None when missing or not finite."""
    if v is None or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return float(f"{x:.5g}") if math.isfinite(x) else None


def raw(v):
    """A quoteSummary number or field: {raw, fmt} or a plain value."""
    return v.get("raw") if isinstance(v, dict) and "raw" in v else (None if isinstance(v, dict) else v)


def num(v):
    v = raw(v)
    if v is None or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def integer(v):
    x = num(v)
    return int(round(x)) if x is not None else None


def iso_date(v) -> str | None:
    """A Yahoo date field (epoch seconds, milliseconds, ISO text or {raw, fmt}) to YYYY-MM-DD, or None.

    Dates without a time of day (ex-dividend and payment dates) are read in UTC, so a midnight UTC timestamp stays on its day.
    """
    if isinstance(v, dict):
        return iso_date(v.get("raw")) if v.get("raw") is not None else iso_date(v.get("fmt"))
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, dt.datetime):
        return (v.astimezone(dt.timezone.utc).date() if v.tzinfo else v.date()).isoformat()
    if isinstance(v, dt.date):
        return v.isoformat()
    if isinstance(v, str):
        s = v.strip()
        if not s:
            return None
        if re.match(r"^\d{4}-\d{2}-\d{2}(?:$|[T ])", s):
            try:
                return dt.date.fromisoformat(s[:10]).isoformat()
            except ValueError:
                return None
        for fmt in ("%b %d, %Y", "%B %d, %Y", "%Y/%m/%d"):
            try:
                return dt.datetime.strptime(s, fmt).date().isoformat()
            except ValueError:
                pass
        try:
            x = float(s)
        except ValueError:
            return None
    elif isinstance(v, (int, float)):
        x = float(v)
    else:
        return None
    if not math.isfinite(x) or x <= 0:
        return None
    if x >= 1e11:                                      # Yahoo sometimes sends milliseconds
        x /= 1000
    if x > 253402300799:                               # after 9999-12-31
        return None
    try:
        return dt.datetime.fromtimestamp(x, dt.timezone.utc).date().isoformat()
    except (OverflowError, OSError, ValueError):
        return None


def get_ci(d: dict, name: str):
    """A field in a dict by name ignoring case (Yahoo mixes downLast7Days and downLast7days)."""
    if not isinstance(d, dict):
        return None
    if name in d:
        return d[name]
    low = name.lower()
    for k, v in d.items():
        if k.lower() == low:
            return v
    return None


def targets(fin: dict, trend: list) -> tuple[dict | None, dict | None]:
    """Price targets and the rating summary from financialData and recommendationTrend."""
    n = integer(fin.get("numberOfAnalystOpinions"))
    px = {"mean": five(num(fin.get("targetMeanPrice"))), "median": five(num(fin.get("targetMedianPrice"))),
          "high": five(num(fin.get("targetHighPrice"))), "low": five(num(fin.get("targetLowPrice"))),
          "n": n if n is not None and n > 0 else None}
    if all(v is None for v in px.values()):
        px = None
    mean = num(fin.get("recommendationMean"))
    key = str(fin.get("recommendationKey") or "").strip().lower()
    rat = {"mean": five(mean) if mean is not None and mean > 0 else None, "key": key if key and key not in ("none", "n/a") else None}
    counts = {}
    for item in trend:
        period = str(item.get("period") or "")
        if period not in ("0m", "-1m", "-2m", "-3m"):
            continue
        names = ("strongBuy", "buy", "hold", "sell", "strongSell")
        if not any(k in item for k in names):
            continue
        arr = [int(round(num(item.get(k)) or 0)) for k in names]
        if sum(arr) > 0:
            counts[period] = arr
    if counts:
        rat["counts"] = counts
    if rat["mean"] is None and rat["key"] is None and not counts:
        rat = None
    return px, rat


def estimates(trend: list) -> tuple[dict, dict, dict, dict, dict]:
    """Earnings and revenue estimates, EPS trend and EPS revision counts, by period (0q, +1q, 0y, +1y)."""
    eps, rev, epstr, epsrev = {}, {}, {}, {}
    cur_eps = cur_rev = None
    for item in trend:
        p = str(item.get("period") or "")
        if p not in PERIODS:
            continue
        ee = item.get("earningsEstimate") or {}
        re_ = item.get("revenueEstimate") or {}
        end = str(item.get("endDate") or "")[:10] or None

        g = num(ee.get("growth"))
        if g is None:
            g = num(item.get("growth"))
        e = {"end": end, "avg": five(num(ee.get("avg"))), "low": five(num(ee.get("low"))), "high": five(num(ee.get("high"))),
             "ya": five(num(ee.get("yearAgoEps"))), "n": integer(ee.get("numberOfAnalysts")), "g": five(g)}
        useful_e = (e["n"] or 0) > 0 or any(v not in (None, 0) for v in (e["avg"], e["low"], e["high"]))
        if useful_e:
            eps[p] = e
            cur_eps = cur_eps or ee.get("earningsCurrency")

        r = {"end": end, "avg": five(num(re_.get("avg"))), "low": five(num(re_.get("low"))), "high": five(num(re_.get("high"))),
             "ya": five(num(re_.get("yearAgoRevenue"))), "n": integer(re_.get("numberOfAnalysts")), "g": five(num(re_.get("growth")))}
        useful_r = (r["n"] or 0) > 0 or any(v not in (None, 0) for v in (r["avg"], r["low"], r["high"]))
        if useful_r:
            rev[p] = r
            cur_rev = cur_rev or re_.get("revenueCurrency")

        et = item.get("epsTrend") or {}
        t = {dst: five(num(get_ci(et, src))) for src, dst in
             (("current", "cur"), ("7daysAgo", "d7"), ("30daysAgo", "d30"), ("60daysAgo", "d60"), ("90daysAgo", "d90"))}
        if any(v is not None for v in t.values()) and (useful_e or useful_r):
            epstr[p] = t

        er = item.get("epsRevisions") or {}
        v = {dst: integer(get_ci(er, src)) for src, dst in
             (("upLast7days", "u7"), ("upLast30days", "u30"), ("downLast7Days", "d7"), ("downLast30days", "d30"))}
        if any(x is not None for x in v.values()) and (useful_e or useful_r):
            epsrev[p] = v
    cur = {}
    if cur_eps:
        cur["eps"] = str(cur_eps)
    if cur_rev:
        cur["rev"] = str(cur_rev)
    return eps, rev, epstr, epsrev, cur


def surprises(hist: list, now: dt.datetime | None = None) -> list[list]:
    """Past quarters against the estimate at the time, newest first: [quarter end, reported, estimated, surprise fraction]."""
    rows = []
    cutoff = (now.date() if now else None)
    cutoff = cutoff - dt.timedelta(days=3 * 365) if cutoff else None
    for item in hist:
        q = item.get("quarter")
        date = q.get("fmt") if isinstance(q, dict) else None
        if not date:
            ts = num(q)
            if ts is not None:
                date = dt.datetime.fromtimestamp(ts, dt.timezone.utc).date().isoformat()
        date = str(date or "")[:10]
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
            continue
        actual, est = num(item.get("epsActual")), num(item.get("epsEstimate"))
        if actual is None or est is None:
            continue
        if cutoff and date < cutoff.isoformat():
            continue
        surprise = num(item.get("surprisePercent"))
        if surprise is None and est != 0:
            surprise = (actual - est) / abs(est)
        rows.append((date, [date, five(actual), five(est), five(surprise)]))
    rows.sort(key=lambda r: r[0], reverse=True)
    return [r[1] for r in rows[:8]]


def next_earnings(cal: dict, now: dt.datetime | None = None) -> dict | None:
    """The next earnings date in US Eastern time, with its time when Yahoo gives one and whether it is an estimate."""
    earn = cal.get("earnings") or {}
    dates = earn.get("earningsDate") or []
    if not isinstance(dates, list):
        dates = [dates]
    choices = sorted(x for x in (num(d) for d in dates) if x is not None)
    for ts in choices:
        if now is not None and ts < now.timestamp() - 86400:
            continue
        when = dt.datetime.fromtimestamp(ts, dt.timezone.utc).astimezone(EASTERN)
        out = {"d": when.date().isoformat()}
        if when.hour or when.minute:
            out["t"] = when.strftime("%H:%M")
        if earn.get("isEarningsDateEstimate") is True:
            out["est"] = True
        return out
    return None


def changes(hist: list, limit: int = 30) -> list[list]:
    """Recent rating and price-target changes, newest first:
    [date, firm, action, from grade, to grade, price-target action, price target, prior price target]."""
    rows = []
    for item in hist:
        ts = num(item.get("epochGradeDate"))
        firm = str(item.get("firm") or "").strip()
        if ts is None or not firm:
            continue
        when = dt.datetime.fromtimestamp(ts, dt.timezone.utc).astimezone(EASTERN).date().isoformat()
        cur, pri = num(item.get("currentPriceTarget")), num(item.get("priorPriceTarget"))
        rows.append((ts, [when, firm, str(item.get("action") or "").strip() or None,
                          str(item.get("fromGrade") or "").strip() or None, str(item.get("toGrade") or "").strip() or None,
                          str(item.get("priceTargetAction") or "").strip() or None,
                          five(cur) if cur and cur > 0 else None, five(pri) if pri and pri > 0 else None]))
    rows.sort(key=lambda r: r[0], reverse=True)
    return [r[1] for r in rows[:limit]]


def parse(result: dict, now: dt.datetime | None = None) -> dict | None:
    """One quoteSummary result to compact fields, or None when Yahoo has no useful analyst data on file."""
    if not isinstance(result, dict):
        return None
    fin = result.get("financialData") or {}
    trend = (result.get("recommendationTrend") or {}).get("trend") or []
    px, rat = targets(fin, trend)
    eps, rev, epstr, epsrev, cur = estimates((result.get("earningsTrend") or {}).get("trend") or [])
    surp = surprises((result.get("earningsHistory") or {}).get("history") or [], now)
    cal = result.get("calendarEvents")
    if not isinstance(cal, dict):
        cal = {}
    nxt = next_earnings(cal, now)
    exdiv = iso_date(cal.get("exDividendDate"))
    div = iso_date(cal.get("dividendDate"))
    ud = changes((result.get("upgradeDowngradeHistory") or {}).get("history") or [])
    out = {}
    if px:
        out["px"] = px
    if rat:
        out["rat"] = rat
    if eps:
        out["eps"] = eps
    if rev:
        out["rev"] = rev
    if epstr:
        out["tr"] = epstr
    if epsrev:
        out["rv"] = epsrev
    if cur:
        out["cur"] = cur
    if surp:
        out["surp"] = surp
    if nxt:
        out["next"] = nxt
    if exdiv:
        out["exdiv"] = exdiv
    if div:
        out["div"] = div
    if ud:
        out["ud"] = ud
    return out or None


def quote(ticker: str) -> dict:
    """The one quoteSummary request for a ticker, through yfinance's session and crumb."""
    import yfinance as yf
    tk = yf.Ticker(ticker)
    params = {"modules": ",".join(MODULES), "corsDomain": "finance.yahoo.com", "formatted": "false",
              "symbol": ticker, "lang": "en-US", "region": "US"}
    data = tk._data.get_raw_json(QUERY + ticker, params=params)
    results = (data.get("quoteSummary") or {}).get("result") or []
    if not results:
        raise stockapp.Empty(f"Yahoo returned nothing for {ticker}")
    return results[0]


def universe_from_tickers(t: pd.DataFrame) -> list[str]:
    """The active US stocks in TICKERS: table stocks, isdelisted N, not a preferred or fund, priced within RECENT_DAYS of the
    newest price date. Same universe the site builds, minus rows with no recent price."""
    if t is None or t.empty:
        return []
    d = t.copy()
    if "table" in d:
        d = d[d["table"].astype(str) == "stocks"]
    if "isdelisted" in d:
        d = d[d["isdelisted"].astype(str).str.upper() == "N"]
    if "category" in d:
        d = d[~d["category"].fillna("").astype(str).map(lambda s: bool(SKIP_KIND.search(s)))]
    if "lastpricedate" in d:
        days = pd.to_datetime(d["lastpricedate"], errors="coerce")
        last = days.max()
        if pd.notna(last):
            d = d[days >= last - pd.Timedelta(days=RECENT_DAYS)]
    out = {str(x).strip() for x in d.get("ticker", pd.Series(dtype=str)).dropna() if str(x).strip()}
    return sorted(out)


def universe() -> list[str]:
    """The site's active US stocks from the newest raw TICKERS file; the built site list if no raw TICKERS is here."""
    try:
        files = stockapp.sharadar_files("tickers")
    except SystemExit:
        files = []
    if files:
        frames = []
        for p in files:
            try:
                if p.suffix == ".zip":
                    with zipfile.ZipFile(p) as z:
                        inner = next((n for n in z.namelist() if n.lower().endswith(".csv")), None)
                        if inner is None:
                            continue
                        with z.open(inner) as f:
                            frames.append(pd.read_csv(f, dtype=str, keep_default_na=False))
                else:
                    frames.append(pd.read_csv(p, dtype=str, keep_default_na=False))
            except (OSError, zipfile.BadZipFile, ValueError) as e:
                print(f"could not read {p}: {e}", flush=True)
        if frames:
            df = pd.concat(frames, ignore_index=True)
            cols = [c for c in ("table", "ticker", "isdelisted", "category", "lastpricedate") if c in df.columns]
            names = universe_from_tickers(df[cols])
            if names:
                return names
    site = stockapp.DERIVED / "stock-lookup" / "site" / "index.json"
    if site.is_file():
        return [r[0] for r in json.loads(site.read_text()).get("list", []) if r and r[0]]
    raise SystemExit(f"no Sharadar tickers in {stockapp.RAW / 'sharadar'}: fetch them first (see README.md, 'Get the data')")


def _one(ticker: str, get, now: dt.datetime, tries: int = 3) -> tuple[str, object]:
    last = None
    for i in range(tries):
        try:
            rec = parse(get(ticker), now)
            return ("ok", rec) if rec else ("none", None)
        except stockapp.Empty:
            return ("none", None)
        except Exception as e:                                    # noqa: BLE001: one ticker's error doesn't stop the rest
            last = f"{type(e).__name__}: {e}"
            if i < tries - 1:
                wait = 6 if ("429" in str(e) or "rate" in str(e).lower()) else 1.5
                time.sleep(min(wait * (2 ** i) + random.random(), 30))
    return ("fail", last)


def fetch(tickers=None, workers: int = 6, limit: int | None = None, minutes: float = 90, get=None, log=None) -> pathlib.Path:
    """Fetch every ticker's analyst data into one new raw folder; partial progress and failures are saved."""
    say = log or (lambda m: print(m, flush=True))
    captured = stockapp.captured_now()
    now = dt.datetime.now(dt.timezone.utc)
    at = now.isoformat(timespec="seconds")
    if tickers is None:
        tickers = universe()
    tickers = [str(t).strip().upper() for t in tickers if str(t).strip()]
    if limit:
        tickers = tickers[:limit]
    if not tickers:
        raise stockapp.Empty("no tickers to fetch analyst estimates for")
    getter = get or quote
    out = {"source": SOURCE, "fetched_at": at, "requested": len(tickers), "tickers": {}, "no_data": [], "failed": {}}
    say(f"{len(tickers):,} tickers from Yahoo with {workers} workers")
    start, done, deadline = time.monotonic(), 0, time.monotonic() + max(0.0, minutes) * 60
    stopped = False
    pool = ThreadPoolExecutor(max_workers=workers)
    try:
        futures = {pool.submit(_one, t, getter, now): t for t in tickers}
        for f in as_completed(futures):
            t = futures[f]
            try:
                status, val = f.result()
            except Exception as e:                                # noqa: BLE001
                status, val = "fail", f"{type(e).__name__}: {e}"
            if status == "ok":
                val["fetched_at"] = at
                val["source"] = SOURCE
                out["tickers"][t] = val
            elif status == "none":
                out["no_data"].append(t)
            else:
                out["failed"][t] = str(val)[:200]
            done += 1
            if done % 100 == 0 or done == len(tickers):
                rate = done / max(time.monotonic() - start, 1e-6)
                left = (len(tickers) - done) / rate if rate else 0
                say(f"  {done:,}/{len(tickers):,} ({len(out['tickers']):,} with data, {len(out['no_data']):,} none, "
                    f"{len(out['failed']):,} failed), {time.monotonic() - start:.0f}s, about {left / 60:.0f} min left")
            if time.monotonic() > deadline and done < len(tickers):
                stopped = True
                out["stopped_early"] = True
                say(f"  stopped at the {minutes:g} minute limit; saving what was fetched")
                for x in futures:
                    x.cancel()
                break
    finally:
        pool.shutdown(wait=not stopped, cancel_futures=stopped)
    out["no_data"].sort()
    if not out["tickers"] and not out["no_data"]:
        raise stockapp.Empty("Yahoo returned nothing for any ticker: " + (", ".join(list(out["failed"].values())[:3]) or "try again later"))
    payload = gzip.compress(json.dumps(out, separators=(",", ":"), allow_nan=False).encode(), mtime=0)
    path = stockapp.store_bytes(payload, "estimates.json.gz", DATASET, captured)
    say(f"{len(out['tickers']):,} tickers with analyst data, {len(out['no_data']):,} with none, {len(out['failed']):,} failed "
        f"in {time.monotonic() - start:.0f}s; saved {path}")
    return path.parent
