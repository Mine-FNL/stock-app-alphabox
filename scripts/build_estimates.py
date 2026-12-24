"""Analyst estimates, ratings and price targets (stockapp/estimates.py) added to each company's page data, after
build_stock_pages.py.

    python scripts/build_estimates.py      # adds "est" to each data/derived/stock-lookup/site/<ticker>.json, and "estimates" to index.json

"est" is {at, px, rat, eps, rev, tr, rv, cur, surp, next, ud}, with only the parts Yahoo had data for:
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
    ud    the last 25 rating and price-target changes, newest first:
          [date, firm, action, from grade, to grade, price-target action, price target, prior price target]
Null when no estimates are on file for the company. A dash on the page: no figure, never zero.
index.json "estimates" records the snapshot day and how many companies have estimates.
"""
import gzip
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import stockapp  # noqa: E402
from stockapp import estimates  # noqa: E402

DATA = stockapp.DERIVED / "stock-lookup"
UNCHANGED = ("px", "rat", "eps", "rev", "tr", "rv", "cur", "surp", "next", "ud")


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
    print(f"analyst estimates for {n} of {len(ix['list'])} companies ({n_px} with price targets, {n_rat} with rating counts), fetched {at}")


if __name__ == "__main__":
    main()
