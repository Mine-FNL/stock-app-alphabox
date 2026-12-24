"""Analyst estimates, ratings and price targets (stockapp/estimates.py) added to each company's page data, after
build_stock_pages.py.

    python scripts/build_estimates.py      # adds "est" to each data/derived/stock-lookup/site/<ticker>.json, "estimates" to index.json,
                                           # and writes calendar.json

"est" is {at, px, rat, eps, rev, tr, rv, cur, surp, next, exdiv, div, ud}, with only the parts Yahoo had data for:
    at    the day the snapshot was fetched (YYYY-MM-DD)
    px    price targets: mean, median, high, low, n (analysts)
    rat   consensus: mean (1 strong buy to 5 strong sell, as Yahoo gives it), key, and counts (now, m1, m3), each
          [strong buy, buy, hold, sell, strong sell]
    eps   earnings a share estimates by period (0q, +1q, 0y, +1y): end, avg, low, high, ya (year before), n, g (growth)
    rev   revenue estimates, same periods and fields
    tr    EPS estimate trend by period: cur, d7, d30, d60, d90
    rv    EPS revision counts by period: u7, u30, d7, d30 (analysts who raised or cut)
    cur   currency of the earnings and revenue estimates: {"eps": "USD", "rev": "USD"}
    surp  past quarters against estimates, newest first: [quarter end, reported, estimated, surprise fraction]
    next  next earnings date: {d, t (US Eastern time, if known), est (true when it is an expected date)}
    exdiv next ex-dividend date (YYYY-MM-DD)
    div   next dividend payment date (YYYY-MM-DD)
    ud    the last 25 rating and price-target changes, newest first:
          [date, firm, action, from grade, to grade, price-target action, price target, prior price target]
Null when no estimates are on file for the company. A dash on the page: no figure, never zero.
index.json "estimates" records the snapshot day and how many companies have estimates.

calendar.json holds the upcoming company events across the site's companies, from the newest prices date through 60 days later:
    as_of         the newest prices date (YYYY-MM-DD)
    through       the last day covered (as_of + 60 days)
    days          60
    estimates_at  the day the estimates snapshot was fetched, or null
    stale         true when the snapshot is more than 30 days older than as_of (left out otherwise)
    events        sorted by date, then type (earnings, exdiv, dividend), then ticker:
                  {d: date (YYYY-MM-DD), type: "earnings"|"exdiv"|"dividend", t: ticker, name: company name,
                   cap: market value if known, time: "HH:MM" US Eastern for earnings when known,
                   est: true on an estimated earnings date}
Only valid dates inside the window are kept. Without a stored estimates snapshot calendar.json is left out, and the
Calendar screen shows its empty state.
"""
import datetime as dt
import gzip
import json
import math
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import stockapp  # noqa: E402
from stockapp import estimates  # noqa: E402

DATA = stockapp.DERIVED / "stock-lookup"
UNCHANGED = ("px", "rat", "eps", "rev", "tr", "rv", "cur", "surp", "next", "exdiv", "div", "ud")
CAL_DAYS = 60
TYPE_ORDER = {"earnings": 0, "exdiv": 1, "dividend": 2}
STALE_DAYS = 30


def five(v):
    return None if v is None or not isinstance(v, (int, float)) or isinstance(v, bool) or not (v == v and abs(v) != float("inf")) else float(f"{v:.5g}")


def rounded(v):
    """Round floats to five significant figures, keep counts and text as they are."""
    if isinstance(v, bool):
        return v
    if isinstance(v, int):
        return v
    if isinstance(v, float):
        return five(v)
    if isinstance(v, list):
        return [rounded(x) for x in v]
    if isinstance(v, dict):
        return {k: rounded(x) for k, x in v.items()}
    return v


def summary(rec: dict | None, default_at: str = "") -> dict | None:
    """One raw ticker record to the compact "est" object stored on the company page, or None."""
    if not isinstance(rec, dict):
        return None
    at = str(rec.get("fetched_at") or default_at or "")[:10]
    out = {}
    if at:
        out["at"] = at
    for k in UNCHANGED:
        v = rec.get(k)
        if not v:
            continue
        if k == "rat":
            r = {}
            for x in ("mean", "key"):
                if v.get(x) is not None:
                    r[x] = v[x]
            counts = v.get("counts") or {}
            for src, dst in (("0m", "now"), ("-1m", "m1"), ("-3m", "m3")):
                if src in counts:
                    r[dst] = [int(c) for c in counts[src]]
            if any(x in r for x in ("mean", "key", "now", "m1", "m3")):
                out["rat"] = rounded(r)
        elif k == "ud":
            out["ud"] = rounded(v[:25])
        elif k == "surp":
            out["surp"] = rounded(v[:8])
        elif k in ("exdiv", "div"):
            d = estimates.iso_date(v)
            if d:
                out[k] = d
        else:
            out[k] = rounded(v)
    return out if len(out) > (1 if at else 0) else None


def load() -> tuple[dict, pathlib.Path] | None:
    files = sorted((stockapp.RAW / estimates.DATASET).glob("*/estimates.json.gz"))
    if not files:
        return None
    p = files[-1]
    with gzip.open(p, "rt", encoding="utf-8") as f:
        return json.load(f), p


def _date(v, fallback=None) -> str:
    d = estimates.iso_date(v)
    if d:
        return d
    if isinstance(fallback, dt.datetime):
        return fallback.date().isoformat()
    if isinstance(fallback, dt.date):
        return fallback.isoformat()
    d = estimates.iso_date(fallback) if fallback is not None else None
    return d or dt.datetime.now(dt.timezone.utc).date().isoformat()


def calendar_events(recs: dict, ix: dict, today=None) -> tuple[list[dict], str, str]:
    """Upcoming event rows across the site's companies, from the newest prices date through CAL_DAYS later."""
    as_of = _date((ix or {}).get("prices"), today)
    start = dt.date.fromisoformat(as_of)
    through = (start + dt.timedelta(days=CAL_DAYS)).isoformat()
    name_by = {}
    for row in (ix or {}).get("list") or []:
        if isinstance(row, (list, tuple)) and row and row[0]:
            name_by[str(row[0]).strip()] = row
    events, seen = [], set()
    for t in sorted(name_by):
        row = name_by[t]
        s = summary(recs.get(t) if isinstance(recs, dict) else None)
        if not s:
            continue
        name = str(row[1]).strip() if len(row) > 1 and row[1] is not None else t
        cap = row[3] if len(row) > 3 else None
        if not isinstance(cap, (int, float)) or isinstance(cap, bool) or not math.isfinite(cap):
            cap = None

        def add(v, typ, **extra):
            d = estimates.iso_date(v)
            if not d or not (as_of <= d <= through):
                return
            key = (d, typ, t)
            if key in seen:
                return
            seen.add(key)
            e = {"d": d, "type": typ, "t": t, "name": name}
            if cap is not None:
                e["cap"] = cap
            e.update(extra)
            events.append(e)

        nxt = s.get("next")
        if isinstance(nxt, dict):
            extra = {}
            tm = nxt.get("t")
            if isinstance(tm, str) and re.fullmatch(r"(?:[01]?\d|2[0-3]):[0-5]\d", tm):
                hh, mm = tm.split(":")
                extra["time"] = f"{int(hh):02d}:{mm}"
            if nxt.get("est") is True:
                extra["est"] = True
            add(nxt.get("d"), "earnings", **extra)
        add(s.get("exdiv"), "exdiv")
        add(s.get("div"), "dividend")
    events.sort(key=lambda e: (e["d"], TYPE_ORDER.get(e["type"], 9), e["t"], e.get("name", "")))
    return events, as_of, through


def build_calendar(snap: dict | None, ix: dict, today=None) -> dict:
    """The compact calendar.json object from one estimates snapshot and the site index."""
    snap = snap if isinstance(snap, dict) else {}
    recs = snap.get("tickers") if isinstance(snap.get("tickers"), dict) else {}
    at = estimates.iso_date(snap.get("fetched_at")) or ""
    events, as_of, through = calendar_events(recs, ix, today)
    out = {"as_of": as_of, "through": through, "days": CAL_DAYS, "estimates_at": at or None, "events": events}
    if at:
        try:
            if (dt.date.fromisoformat(as_of) - dt.date.fromisoformat(at)).days > STALE_DAYS:
                out["stale"] = True
        except ValueError:
            pass
    return out


def main() -> None:
    site = DATA / "site"
    ix_path = site / "index.json"
    if not ix_path.is_file():
        print("no company pages built: analyst estimates left out")
        return
    got = load()
    if got is None:
        print("no analyst estimates stored: analyst estimates left out (scripts/fetch.py estimates)")
        return
    snap, path = got
    recs = snap.get("tickers") or {}
    at = str(snap.get("fetched_at") or "")[:10]
    if not recs:
        print(f"analyst estimates snapshot {path.parent.name} is empty: analyst estimates left out")
        return
    ix = json.loads(ix_path.read_text())
    n = n_px = n_rat = 0
    for row in ix["list"]:
        t = row[0]
        p = site / f"{t}.json"
        if not p.is_file():
            continue
        c = json.loads(p.read_text())
        s = summary(recs.get(t), at)
        c["est"] = s
        p.write_text(json.dumps(c, separators=(",", ":"), allow_nan=False))
        n += s is not None
        n_px += bool(s and s.get("px"))
        n_rat += bool(s and (s.get("rat") or {}).get("now"))
    ix["estimates"] = {"at": at, "companies": n}
    ix_path.write_text(json.dumps(ix, separators=(",", ":"), allow_nan=False))
    cal = build_calendar(snap, ix)
    (site / "calendar.json").write_text(json.dumps(cal, separators=(",", ":"), allow_nan=False))
    print(f"analyst estimates for {n} of {len(ix['list'])} companies ({n_px} with price targets, {n_rat} with rating counts), fetched {at}; "
          f"calendar: {len(cal['events'])} events to {cal['through']}")


if __name__ == "__main__":
    main()
