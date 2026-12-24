"""The Markets page's data: one compact market-wide file, data/derived/stock-lookup/site/markets.json.

    python scripts/build_markets.py        # after build_stock_pages.py, build_performance.py and build_economy.py

Reads the site files already built (stock-data/ranks.json, index.json, performance.json, economy.json and ohlc/).
It writes:

  as_of       the site's price date
  periods     the periods shown in the heat maps and factor tables
  summary     the S&P 500's total return by period, and the best and worst sector for each period
  sectors     market-value-weighted total return of each sector by period, with typical company and share ahead of S&P 500
  industries  the same, one level down, with the sector each industry belongs to
  factors     for each factor, the best fifth's return, the worst fifth's return and their spread by period,
              against the whole market and against the company's own industry (from performance.json)
  breadth     share of companies up over 1M, 3M, YTD and 1Y, overall and split into market-value buckets.
              Returns are price changes from split-adjusted daily closes in ohlc/ (dividends not counted).
  movers      the best and worst 10 companies by price change over each of those periods, from the same closes
  economy     selected readings from economy.json when it exists (rates, credit spread, VIX, oil, inflation, jobs, growth)

Every figure starts from an existing field; a figure that can't be worked out is null and shows as a dash, never zero.
Each input is optional: missing or broken files leave only their own sections empty, and with none of them the output is
left out so the page says no market data is on file yet.
"""
import calendar
import datetime as dt
import json
import math
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import stockapp  # noqa: E402

VERSION = 1
SITE = stockapp.DERIVED / "stock-lookup/site"
OUT = SITE / "markets.json"
PERF_PERIODS = ("1M", "3M", "6M", "YTD", "1Y")
BREADTH_PERIODS = ("1M", "3M", "YTD", "1Y")
BUCKETS = (
    ("mega", "Mega, $200B and over", 200e9),
    ("large", "Large, $10B to $200B", 10e9),
    ("mid", "Mid, $2B to $10B", 2e9),
    ("small", "Small, under $2B", 0.0),
)
MOVERS = 10
ECON_KEYS = ("fed_funds", "treasury_10y", "spread_10y_2y", "credit_spread", "cpi_yoy", "unemployment", "gdp_growth", "vix", "oil")


def finite(v):
    if v is None or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def sig(v):
    """A finite float at five significant figures, else None."""
    x = finite(v)
    if x is None:
        return None
    return 0.0 if x == 0 else float(f"{x:.5g}")


def read_json(path: pathlib.Path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def iso_date(v):
    if not isinstance(v, str):
        return None
    try:
        return dt.date.fromisoformat(v).isoformat()
    except ValueError:
        return None


def add_months(d: dt.date, months: int) -> dt.date:
    """The same day `months` later, clamped to the month's end."""
    m = d.month - 1 + months
    y = d.year + m // 12
    m = m % 12 + 1
    return dt.date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def targets(last: dt.date) -> dict[str, dt.date]:
    return {"1M": add_months(last, -1), "3M": add_months(last, -3), "YTD": dt.date(last.year - 1, 12, 31),
            "1Y": add_months(last, -12)}


def bar_returns(bar: dict | None) -> dict[str, float | None]:
    """Price change over 1M, 3M, YTD and 1Y from one ohlc file (split-adjusted closes; dividends not counted).
    The base is the last close on or before the period's start date, as in performance.json."""
    out = {k: None for k in BREADTH_PERIODS}
    if not isinstance(bar, dict):
        return out
    d0, gaps, closes = bar.get("d0"), bar.get("d"), bar.get("c")
    if not isinstance(d0, str) or not isinstance(gaps, list) or not isinstance(closes, list) or not closes or len(gaps) != len(closes):
        return out
    try:
        start = dt.date.fromisoformat(d0)
    except ValueError:
        return out
    total = 0
    for g in gaps:
        if not isinstance(g, int) or isinstance(g, bool) or g < 0:
            return out
        total += g
    last = start + dt.timedelta(days=total)
    last_close = finite(closes[-1])
    if last_close is None or last_close <= 0:
        return out
    t = targets(last)
    pos, when = len(closes) - 1, last
    for key, target in sorted(t.items(), key=lambda kv: kv[1], reverse=True):
        while pos > 0 and when > target:
            when -= dt.timedelta(days=gaps[pos])
            pos -= 1
        if when <= target:
            base = finite(closes[pos])
            if base is not None and base > 0:
                out[key] = sig(last_close / base - 1)
    return out


def line_return(line, starts, key: str):
    """Total return of a line from the day at index starts[key] to its last day."""
    if not isinstance(line, list) or not line or not isinstance(starts, dict):
        return None
    i = starts.get(key)
    if not isinstance(i, int) or isinstance(i, bool) or i < 0 or i >= len(line):
        return None
    a, b = finite(line[i]), finite(line[-1])
    return sig(b / a - 1) if a is not None and a > 0 and b is not None else None


def period_map(obj, periods=PERF_PERIODS):
    if not isinstance(obj, dict):
        return {k: None for k in periods}
    return {k: finite(obj.get(k)) if isinstance(obj.get(k), (int, float)) and not isinstance(obj.get(k), bool) else None
            for k in periods}


def performance_part(perf: dict | None):
    empty_summary = {"spy": None, "best_sector": {}, "worst_sector": {}}
    if not isinstance(perf, dict):
        return empty_summary, [], [], []
    dates, starts = perf.get("dates"), perf.get("from")
    if not isinstance(dates, list) or not isinstance(starts, dict):
        dates, starts = [], starts if isinstance(starts, dict) else {}
    last_date = iso_date(dates[-1]) if dates else None

    def performance_ret(line, key):
        return line_return(line, starts, key)

    groups = []
    for level, key in (("sectors", "sectors"), ("industries", "industries")):
        rows = []
        for g in perf.get(key) or []:
            if not isinstance(g, dict) or not isinstance(g.get("name"), str) or not g.get("name"):
                continue
            big = g.get("big")
            big_row = [big[0], sig(big[1])] if isinstance(big, list) and len(big) >= 2 and isinstance(big[0], str) and finite(big[1]) is not None else None
            row = {
                "name": g["name"],
                "n": int(g["n"]) if isinstance(g.get("n"), int) and not isinstance(g.get("n"), bool) else None,
                "big": big_row,
                "ret": {k: performance_ret(g.get("v"), k) for k in PERF_PERIODS},
                "mid": period_map(g.get("mid")),
                "ahead": period_map(g.get("ahead")),
            }
            if level == "industries":
                row["sector"] = g.get("sector") if isinstance(g.get("sector"), str) else None
            rows.append(row)
        rows.sort(key=lambda r: ((r.get("sector") or ""), r["name"]) if level == "industries" else r["name"])
        groups.append(rows)
    sectors, industries = groups

    best, worst = {}, {}
    for k in PERF_PERIODS:
        have = [(r["ret"][k], r["name"]) for r in sectors if r["ret"][k] is not None]
        if have:
            hi, lo = max(have, key=lambda x: (x[0], x[1])), min(have, key=lambda x: (x[0], x[1]))
            best[k] = {"name": hi[1], "ret": hi[0]}
            worst[k] = {"name": lo[1], "ret": lo[0]}

    spy_line = perf.get("spy")
    spy = {"as_of": last_date, "returns": {k: performance_ret(spy_line, k) for k in PERF_PERIODS}} \
        if isinstance(spy_line, list) and len(spy_line) >= 2 else None
    summary = {"spy": spy, "best_sector": best, "worst_sector": worst}

    factors = []
    for key, block in (perf.get("factors") or {}).items():
        if not isinstance(block, dict):
            continue
        row = {"key": key, "n": {}}
        for vs in ("all", "peer"):
            b = block.get(vs) if isinstance(block.get(vs), dict) else {}
            per = {}
            for k in PERF_PERIODS:
                top, bottom = performance_ret(b.get("top"), k), performance_ret(b.get("bottom"), k)
                per[k] = {"top": top, "bottom": bottom,
                          "spread": sig(top - bottom) if top is not None and bottom is not None else None}
            row[vs] = per
            n = b.get("n")
            row["n"][vs] = int(n) if isinstance(n, int) and not isinstance(n, bool) else None
        factors.append(row)
    return summary, sectors, industries, factors


def bucket_of(cap):
    if cap is None:
        return None
    for key, _, floor in BUCKETS:
        if cap >= floor:
            return key
    return None


def ranks_rows(ranks: dict | None):
    if not isinstance(ranks, dict) or not isinstance(ranks.get("cols"), list) or not isinstance(ranks.get("rows"), list):
        return []
    at = {c: i for i, c in enumerate(ranks["cols"]) if isinstance(c, str)}
    if "t" not in at:
        return []
    rows = []
    for r in ranks["rows"]:
        if not isinstance(r, list):
            continue
        def cell(field):
            i = at.get(field)
            return r[i] if i is not None and i < len(r) else None
        t = cell("t")
        if not isinstance(t, str) or not t:
            continue
        rows.append({"t": t, "name": cell("name") if isinstance(cell("name"), str) else "",
                     "sector": cell("sector") if isinstance(cell("sector"), str) else None,
                     "industry": cell("industry") if isinstance(cell("industry"), str) else None,
                     "cap": finite(cell("cap"))})
    return rows


def breadth_part(companies: list[dict]):
    def blank():
        return {k: {"n": 0, "up": 0} for k in BREADTH_PERIODS}

    all_counts = blank()
    size_counts = {key: blank() for key, _, _ in BUCKETS}
    for c in companies:
        b = bucket_of(c["cap"])
        for k in BREADTH_PERIODS:
            r = c["ret"].get(k)
            if r is None:
                continue
            for counts in (all_counts, size_counts.get(b) if b else None):
                if counts is None:
                    continue
                counts[k]["n"] += 1
                if r > 0:
                    counts[k]["up"] += 1

    def finish(counts):
        return {k: {"n": d["n"], "up": sig(d["up"] / d["n"]) if d["n"] else None} for k, d in counts.items()}

    return {
        "periods": list(BREADTH_PERIODS),
        "buckets": [{"key": key, "label": label, "floor": sig(floor)} for key, label, floor in BUCKETS],
        "all": finish(all_counts),
        "by_size": {key: finish(counts) for key, counts in size_counts.items()},
    }


def movers_part(companies: list[dict]):
    out = {}
    for k in BREADTH_PERIODS:
        have = [c for c in companies if c["ret"].get(k) is not None]
        brief = lambda c: {"t": c["t"], "name": c["name"], "sector": c["sector"], "industry": c["industry"],
                           "cap": sig(c["cap"]), "ret": c["ret"][k]}
        best = sorted(have, key=lambda c: (-c["ret"][k], c["t"]))[:MOVERS]
        worst = sorted(have, key=lambda c: (c["ret"][k], c["t"]))[:MOVERS]
        out[k] = {"n": len(have), "best": [brief(c) for c in best], "worst": [brief(c) for c in worst]}
    return out


def economy_part(econ: dict | None):
    if not isinstance(econ, dict) or not isinstance(econ.get("indicators"), dict):
        return None
    picked = {}
    src = econ["indicators"]
    for k in ECON_KEYS:
        ind = src.get(k)
        if not isinstance(ind, dict):
            continue
        item = {}
        for field in ("name", "unit", "freq", "value", "date", "prior", "prior_date", "change"):
            if field in ind:
                v = ind[field]
                item[field] = sig(v) if field in ("value", "prior", "change") else v
        if "decimals" in ind and isinstance(ind["decimals"], int) and not isinstance(ind["decimals"], bool):
            item["decimals"] = ind["decimals"]
        picked[k] = item
    out = {"as_of": iso_date(econ.get("as_of")), "indicators": picked}
    return out if picked else None


def build(site=None) -> dict | None:
    """The Markets page object from the site folder, or None when none of its inputs exist."""
    base = pathlib.Path(site) if site is not None else SITE
    paths = {name: base / name for name in ("ranks.json", "index.json", "performance.json", "economy.json")}
    ohlc_dir = base / "ohlc"
    if not any(p.is_file() for p in paths.values()) and not ohlc_dir.is_dir():
        return None
    index = read_json(paths["index.json"]) if paths["index.json"].is_file() else None
    ranks = read_json(paths["ranks.json"]) if paths["ranks.json"].is_file() else None
    perf = read_json(paths["performance.json"]) if paths["performance.json"].is_file() else None
    econ = read_json(paths["economy.json"]) if paths["economy.json"].is_file() else None

    summary, sectors, industries, factors = performance_part(perf)
    companies = ranks_rows(ranks)
    if companies:
        for c in companies:
            t = c["t"]
            bar = None
            if ohlc_dir.is_dir() and "/" not in t and "\\" not in t and t not in (".", ".."):
                bar = read_json(ohlc_dir / f"{t}.json")
            c["ret"] = bar_returns(bar)
    as_of = (iso_date(index.get("prices")) if isinstance(index, dict) else None) or \
            (summary.get("spy") or {}).get("as_of") or \
            (iso_date(econ.get("as_of")) if isinstance(econ, dict) else None)
    return {
        "v": VERSION,
        "as_of": as_of,
        "periods": list(PERF_PERIODS),
        "summary": summary,
        "sectors": sectors,
        "industries": industries,
        "factors": factors,
        "breadth": breadth_part(companies),
        "movers": movers_part(companies),
        "economy": economy_part(econ),
    }


def main() -> None:
    out = build()
    if out is None:
        print("no market files on file: markets left out", file=sys.stderr)
        OUT.unlink(missing_ok=True)
        return
    text = json.dumps(out, separators=(",", ":"), allow_nan=False)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_name(OUT.name + ".tmp")
    tmp.write_text(text)
    tmp.replace(OUT)
    spy = ((out.get("summary") or {}).get("spy") or {}).get("returns") or {}
    print(f"markets to {out.get('as_of')}: {len(out['sectors'])} sectors, {len(out['industries'])} industries, "
          f"{len(out['factors'])} factors; S&P 500 1Y {spy.get('1Y')}; {len(text):,} bytes")


if __name__ == "__main__":
    main()
