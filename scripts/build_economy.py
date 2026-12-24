"""The Economy screen's data: one compact file, data/derived/stock-lookup/site/economy.json.

    python scripts/build_economy.py        # after build_stock_pages.py (and before build_status.py)

Reads the newest economy snapshot from raw/fred/ (stockapp/economy.py): Treasury yields across the curve, real yields and
breakeven inflation, curve and credit spreads, the effective fed funds rate, consumer prices (headline and core), personal
consumption prices, unemployment, nonfarm payrolls, initial jobless claims, real GDP, industrial production and capacity
utilization, real consumer spending, retail sales, consumer sentiment, housing starts, the trade balance, M2 money and the
VIX and WTI crude oil. It writes:

  as_of, fetched      latest observation date across the series, and the date the snapshot was fetched
  stale               series whose newest reading is older than expected for how often they change
  curve               the latest Treasury curve, one month ago and one year ago (or the nearest earlier day), by maturity;
                      a tenor with no reading within a week of the curve date is null
  indicators          each key indicator's latest value, reading and date before it, change, unit and frequency; missing
                      figures are null, never zero
  series              trimmed history for charts: weekly points for daily series, all monthly and quarterly points, five years
  calendar            the next four weeks of scheduled US releases (nonfarm payrolls, consumer and producer prices, retail
                      sales, the advance GDP estimate, the PCE price index, FOMC decisions and weekly jobless claims),
                      worked out from the Fed's published meeting dates and each agency's habits; estimated dates are
                      marked, times are Eastern, and no fetch is involved. The window starts on the day the build runs.

All percent figures are percentages (4.14 means 4.14%), spreads are percentage points, payroll changes are jobs. A figure
that can't be worked out is null and shows as a dash. Without a raw/fred snapshot the file is left out.
"""
import calendar
import datetime as dt
import gzip
import json
import math
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import stockapp  # noqa: E402

CURVE = [("1M", "DGS1MO", "1 month"), ("3M", "DGS3MO", "3 months"), ("6M", "DGS6MO", "6 months"),
         ("1Y", "DGS1", "1 year"), ("2Y", "DGS2", "2 years"), ("3Y", "DGS3", "3 years"),
         ("5Y", "DGS5", "5 years"), ("7Y", "DGS7", "7 years"), ("10Y", "DGS10", "10 years"),
         ("20Y", "DGS20", "20 years"), ("30Y", "DGS30", "30 years")]
CURVE_GAP_DAYS = 7              # a curve tenor can be a few days old (weekend/holiday), not weeks
STALE_DAYS = {"daily": 12, "weekly": 21, "monthly": 100, "quarterly": 240}
HISTORY_MONTHS = 60
CAL_DAYS = 28                   # the release calendar covers the next four weeks (today through 27 days out)
VERSION = 1

# FOMC decision days, from the Fed's published meeting calendars (federalreserve.gov, FOMC meeting calendars;
# the 2027 list is the revision of 2026-11-12, updated 2026-12-09). The decision comes at 14:00 Eastern on the
# second day of each two-day meeting. The 26-27 October 2027 meeting is set aside for monetary policy strategy
# and ends without a decision, so it is not a release and is left out. THIS LIST NEEDS A YEARLY UPDATE: when the
# Fed publishes the next year's calendar, add its decision days (the last entry here is the first meeting of 2028,
# so a build in December 2027 still shows the next decision).
FOMC_DECISIONS = ["2027-01-27", "2027-03-17", "2027-04-28", "2027-06-09", "2027-07-28", "2027-09-15",
                  "2027-11-17", "2028-01-26"]


def to_date(d) -> dt.date:
    return d if isinstance(d, dt.date) else dt.date.fromisoformat(str(d))


def add_months(d, months: int) -> dt.date:
    """The same day `months` later, clamped to the month's last day (2024-02-29 - 12 months is 2023-02-28)."""
    d = to_date(d)
    m = d.month - 1 + months
    y = d.year + m // 12
    m = m % 12 + 1
    return dt.date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def rnd(v, decimals: int):
    if v is None:
        return None
    x = float(v)
    if not math.isfinite(x):
        return None
    x = round(x, decimals)
    return int(x) if decimals == 0 else x


def clean_pairs(series) -> list[tuple[str, float]]:
    """(date, value) pairs from one snapshot series, skipping null and non-finite values, sorted by date."""
    if not isinstance(series, dict):
        return []
    dates, values = series.get("dates") or [], series.get("values") or []
    out = []
    for d, v in zip(dates, values):
        if not isinstance(d, str) or v is None:
            continue
        try:
            x = float(v)
        except (TypeError, ValueError):
            continue
        if math.isfinite(x):
            out.append((d, x))
    return sorted(out, key=lambda p: p[0])


def yoy_pairs(pairs, months: int = 12) -> list[tuple[str, float]]:
    """Percent change from the same date a year earlier (monthly or quarterly series); missing base months are skipped."""
    by_date = dict(pairs)
    out = []
    for d, v in pairs:
        base = by_date.get(add_months(d, -months).isoformat())
        if base is not None and base > 0:
            out.append((d, (v / base - 1.0) * 100.0))
    return out


def change_pairs(pairs, lag: int = 1, scale: float = 1.0) -> list[tuple[str, float]]:
    """Change from `lag` observations earlier, times `scale` (e.g. payrolls in thousands to jobs)."""
    if lag < 1:
        return []
    return [(pairs[i][0], (pairs[i][1] - pairs[i - lag][1]) * scale) for i in range(lag, len(pairs))]


def annualized_qoq_pairs(pairs) -> list[tuple[str, float]]:
    """Quarter-on-quarter percent change, annualized (the fourth power), from a quarterly level series."""
    out = []
    for i in range(1, len(pairs)):
        d, v = pairs[i]
        base = pairs[i - 1][1]
        if base > 0 and v >= 0:
            out.append((d, ((v / base) ** 4 - 1.0) * 100.0))
    return out


def fetch_date(payload: dict, path: pathlib.Path | None) -> str | None:
    raw = str(payload.get("fetched") or "")
    if m := re.match(r"(\d{4})-?(\d{2})-?(\d{2})", raw):
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    if path is not None and (m := re.match(r"(\d{4})(\d{2})(\d{2})T", path.parent.name)):
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    return None


def infer_freq(pairs, meta) -> str:
    freq = (meta or {}).get("freq") if isinstance(meta, dict) else None
    if freq in STALE_DAYS:
        return freq
    if len(pairs) >= 2:
        gap = (to_date(pairs[-1][0]) - to_date(pairs[-2][0])).days
        if gap > 180:
            return "quarterly"
        if gap > 20:
            return "monthly"
    return "daily"


def is_stale(date: str | None, freq: str, fetched: str | None) -> bool:
    if not date or not fetched or freq not in STALE_DAYS:
        return False
    try:
        age = (to_date(fetched) - to_date(date)).days
    except ValueError:
        return False
    return age > STALE_DAYS[freq]


def curve_at(maps: dict, target: str) -> dict | None:
    """The Treasury curve on or before `target`: the newest day with most tenors present, each tenor on that day or up to a
    week earlier (otherwise null). Returns {date, values: {tenor: value}} or None when there is no earlier reading."""
    available = [(tenor, sid, maps[sid]) for tenor, sid, _ in CURVE if maps.get(sid)]
    if not available:
        return None
    all_dates = sorted({d for _, _, m in available for d in m if d <= target}, reverse=True)
    if not all_dates:
        return None
    need = max(1, math.ceil(len(available) * 0.6))
    chosen = next((d for d in all_dates if sum(1 for _, _, m in available if d in m) >= need), None)
    if chosen is None:
        return None
    chosen_day = to_date(chosen)
    values = {}
    for tenor, sid, _ in CURVE:
        m = maps.get(sid) or {}
        dates = sorted(d for d in m if d <= chosen)
        val = None
        if dates:
            last = dates[-1]
            try:
                gap = (chosen_day - to_date(last)).days
            except ValueError:
                gap = CURVE_GAP_DAYS + 1
            if gap <= CURVE_GAP_DAYS:
                val = rnd(m[last], 3)
        values[tenor] = val
    return {"date": chosen, "values": values}


def make_indicator(name: str, unit: str, freq: str, decimals: int, pairs, fetched: str | None) -> dict:
    if not pairs:
        return {"name": name, "unit": unit, "freq": freq, "decimals": decimals, "value": None, "date": None,
                "prior": None, "prior_date": None, "change": None, "stale": False}
    date, value = pairs[-1]
    prior_date, prior = pairs[-2] if len(pairs) >= 2 else (None, None)
    change = value - prior if prior is not None else None
    return {"name": name, "unit": unit, "freq": freq, "decimals": decimals,
            "value": rnd(value, decimals), "date": date,
            "prior": rnd(prior, decimals), "prior_date": prior_date,
            "change": rnd(change, decimals) if change is not None else None,
            "stale": is_stale(date, freq, fetched)}


def history(name: str, unit: str, freq: str, decimals: int, pairs, as_of: str, weekly: bool = False) -> dict | None:
    """Five years of a series for charts: last observation of each week for daily series, every point otherwise."""
    if not pairs:
        return None
    cutoff = add_months(as_of, -HISTORY_MONTHS).isoformat()
    keep = [(d, v) for d, v in pairs if d >= cutoff]
    if weekly:
        by_week = {}
        for d, v in keep:
            y, w, _ = to_date(d).isocalendar()
            by_week[(y, w)] = (d, v)          # pairs are sorted, so the last reading of the week wins
        keep = [by_week[k] for k in sorted(by_week)]
    if not keep:
        return None
    return {"name": name, "unit": unit, "freq": freq, "decimals": decimals,
            "dates": [d for d, _ in keep], "values": [rnd(v, decimals) for _, v in keep]}


def roll_forward(d: dt.date) -> dt.date:
    """The next Monday-to-Friday day on or after `d`."""
    while d.weekday() > 4:
        d += dt.timedelta(days=1)
    return d


def roll_back(d: dt.date) -> dt.date:
    """The last Monday-to-Friday day on or before `d`."""
    while d.weekday() > 4:
        d -= dt.timedelta(days=1)
    return d


def payrolls_date(month_start: dt.date) -> dt.date:
    """The Employment Situation release: the first Friday of the month. When that Friday is New Year's Day the
    release moves a week later (as in January 2021), and when the Fourth of July falls on the first Friday it
    moves back to the Thursday (as in July 2025); no other federal holiday can be a month's first Friday."""
    d = month_start + dt.timedelta(days=(4 - month_start.weekday()) % 7)      # first Friday (weekday 4)
    if d.month == 1 and d.day == 1:
        d += dt.timedelta(days=7)
    elif d.month == 7 and d.day == 4:
        d -= dt.timedelta(days=1)
    return d


def calendar_events(today: dt.date) -> list[dict]:
    """The next four weeks of scheduled US releases from `today`: nonfarm payrolls, consumer and producer prices,
    retail sales, the advance GDP estimate, the PCE price index, FOMC decisions and weekly jobless claims. The Fed
    meetings and the weekly claims follow their published schedules; the rest are worked out from each agency's
    habits (mid-month price and sales reports, the advance GDP estimate in the fourth week of January, April, July
    and October, the PCE price index at the month's end) and marked as estimates, since only the agencies' own
    calendars give exact days. Times are Eastern. Sorted by date, then name."""
    end = today + dt.timedelta(days=CAL_DAYS - 1)
    events: list[dict] = []

    def add(name: str, d: dt.date, time: str, est: bool):
        if today <= d <= end:
            events.append({"name": name, "date": d.isoformat(), "time": time, "est": est})

    for ms in [add_months(dt.date(today.year, today.month, 1), k) for k in range(3)]:
        add("Nonfarm payrolls", payrolls_date(ms), "8:30", True)
        add("Consumer price index", roll_forward(ms.replace(day=12)), "8:30", True)
        add("Producer price index", roll_forward(ms.replace(day=14)), "8:30", True)
        add("Retail sales", roll_forward(ms.replace(day=16)), "8:30", True)
        if ms.month in (1, 4, 7, 10):
            add("GDP, advance estimate", roll_forward(ms.replace(day=28)), "8:30", True)
        add("PCE price index", roll_back(add_months(ms, 1) - dt.timedelta(days=1)), "8:30", True)
    d = today + dt.timedelta(days=(3 - today.weekday()) % 7)                  # first Thursday on or after today
    while d <= end:
        add("Jobless claims", d, "8:30", False)
        d += dt.timedelta(days=7)
    for day_str in FOMC_DECISIONS:
        add("FOMC decision", dt.date.fromisoformat(day_str), "14:00", False)
    events.sort(key=lambda e: (e["date"], e["name"]))
    return events


def load_raw(folder=None):
    """(payload, path) for the newest raw/fred/*/economy.json.gz, or (None, None) when there is none (or it can't be read)."""
    folder = pathlib.Path(folder) if folder is not None else stockapp.RAW / "fred"
    files = sorted(folder.glob("*/economy.json.gz")) if folder.is_dir() else []
    if not files:
        return None, None
    path = files[-1]
    try:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            payload = json.load(f)
    except (OSError, ValueError):
        return None, None
    if not isinstance(payload, dict) or not isinstance(payload.get("series"), dict):
        return None, None
    return payload, path


def build(raw_folder=None, today: dt.date | None = None) -> tuple[dict | None, pathlib.Path | None]:
    """The site and API object from the newest raw/fred snapshot, and the snapshot file used; (None, None) without one.
    `today` is the day the build runs and the release calendar's first day (defaults to the real today)."""
    payload, path = load_raw(raw_folder)
    if payload is None:
        return None, None
    today = today or dt.date.today()
    fetched = fetch_date(payload, path)
    raw_series = payload.get("series") or {}
    pairs = {sid: clean_pairs(raw_series.get(sid)) for sid in raw_series}
    pairs = {sid: ps for sid, ps in pairs.items() if ps}
    if not pairs:
        return None, None
    maps = {sid: dict(ps) for sid, ps in pairs.items()}
    as_of = max(ps[-1][0] for ps in pairs.values())

    cpi_yoy = yoy_pairs(pairs.get("CPIAUCSL", []))
    core_cpi_yoy = yoy_pairs(pairs.get("CPILFESL", []))
    pce_yoy = yoy_pairs(pairs.get("PCEPI", []))
    payrolls = change_pairs(pairs.get("PAYEMS", []), 1, 1000.0)
    gdp_growth = annualized_qoq_pairs(pairs.get("GDPC1", []))
    gdp_yoy = yoy_pairs(pairs.get("GDPC1", []))
    indpro_yoy = yoy_pairs(pairs.get("INDPRO", []))
    retail_sales_yoy = yoy_pairs(pairs.get("RSAFS", []))
    real_pce_yoy = yoy_pairs(pairs.get("PCEC96", []))
    m2_yoy = yoy_pairs(pairs.get("M2SL", []))
    trade_balance = [(d, v / 1000.0) for d, v in pairs.get("BOPGSTB", [])]      # millions to billions of dollars

    indicators = {
        "fed_funds": make_indicator("Federal funds rate", "percent", "daily", 2, pairs.get("DFF", []), fetched),
        "treasury_10y": make_indicator("10-year Treasury yield", "percent", "daily", 2, pairs.get("DGS10", []), fetched),
        "real_yield_10y": make_indicator("10-year real Treasury yield", "percent", "daily", 2, pairs.get("DFII10", []), fetched),
        "breakeven_10y": make_indicator("10-year breakeven inflation rate", "percent", "daily", 2, pairs.get("T10YIE", []), fetched),
        "breakeven_5y": make_indicator("5-year breakeven inflation rate", "percent", "daily", 2, pairs.get("T5YIE", []), fetched),
        "spread_10y_2y": make_indicator("10-year minus 2-year", "percentage points", "daily", 2, pairs.get("T10Y2Y", []), fetched),
        "cpi_yoy": make_indicator("Consumer prices, year over year", "percent", "monthly", 2, cpi_yoy, fetched),
        "unemployment": make_indicator("Unemployment rate", "percent", "monthly", 1, pairs.get("UNRATE", []), fetched),
        "gdp_growth": make_indicator("Real gross domestic product, annualized quarter", "percent", "quarterly", 1, gdp_growth, fetched),
        "spread_10y_3m": make_indicator("10-year minus 3-month", "percentage points", "daily", 2, pairs.get("T10Y3M", []), fetched),
        "credit_spread": make_indicator("Baa-rated corporate minus 10-year", "percentage points", "daily", 2, pairs.get("BAA10Y", []), fetched),
        "high_yield_spread": make_indicator("High-yield corporate bond spread", "percentage points", "daily", 2, pairs.get("BAMLH0A0HYM2", []), fetched),
        "core_cpi_yoy": make_indicator("Core consumer prices, year over year", "percent", "monthly", 2, core_cpi_yoy, fetched),
        "pce_yoy": make_indicator("Consumer spending prices, year over year", "percent", "monthly", 2, pce_yoy, fetched),
        "payrolls": make_indicator("Nonfarm payrolls, monthly change", "jobs", "monthly", 0, payrolls, fetched),
        "initial_claims": make_indicator("Initial jobless claims", "claims", "weekly", 0, pairs.get("ICSA", []), fetched),
        "gdp_yoy": make_indicator("Real gross domestic product, year over year", "percent", "quarterly", 1, gdp_yoy, fetched),
        "industrial_production_yoy": make_indicator("Industrial production, year over year", "percent", "monthly", 2, indpro_yoy, fetched),
        "capacity_utilization": make_indicator("Capacity utilization", "percent", "monthly", 1, pairs.get("TCU", []), fetched),
        "retail_sales_yoy": make_indicator("Retail sales, year over year", "percent", "monthly", 2, retail_sales_yoy, fetched),
        "real_pce_yoy": make_indicator("Real consumer spending, year over year", "percent", "monthly", 2, real_pce_yoy, fetched),
        "consumer_sentiment": make_indicator("Consumer sentiment", "index", "monthly", 1, pairs.get("UMCSENT", []), fetched),
        "housing_starts": make_indicator("Housing starts", "thousands of units", "monthly", 0, pairs.get("HOUST", []), fetched),
        "trade_balance": make_indicator("Goods and services trade balance", "billions of dollars", "monthly", 1, trade_balance, fetched),
        "m2_yoy": make_indicator("M2 money stock, year over year", "percent", "monthly", 2, m2_yoy, fetched),
        "vix": make_indicator("Volatility index (VIX)", "index", "daily", 2, pairs.get("VIXCLS", []), fetched),
        "oil": make_indicator("Crude oil, dollars a barrel", "dollars a barrel", "daily", 2, pairs.get("DCOILWTICO", []), fetched),
    }

    latest = curve_at(maps, as_of)
    month_ago = curve_at(maps, add_months(latest["date"], -1).isoformat()) if latest else None
    year_ago = curve_at(maps, add_months(latest["date"], -12).isoformat()) if latest else None
    curve = {"tenors": [[k, n] for k, _, n in CURVE], "latest": latest, "month_ago": month_ago, "year_ago": year_ago}

    specs = [
        ("credit_spread", "Baa-rated corporate minus 10-year", "percentage points", "weekly", 2, pairs.get("BAA10Y", []), True),
        ("high_yield_spread", "High-yield corporate bond spread", "percentage points", "weekly", 2, pairs.get("BAMLH0A0HYM2", []), True),
        ("cpi_yoy", "Consumer prices, year over year", "percent", "monthly", 2, cpi_yoy, False),
        ("unemployment", "Unemployment rate", "percent", "monthly", 1, pairs.get("UNRATE", []), False),
        ("gdp_growth", "Real gross domestic product, annualized quarter", "percent", "quarterly", 1, gdp_growth, False),
        ("payrolls", "Nonfarm payrolls, monthly change", "jobs", "monthly", 0, payrolls, False),
        ("fed_funds", "Federal funds rate", "percent", "weekly", 2, pairs.get("DFF", []), True),
        ("treasury_10y", "10-year Treasury yield", "percent", "weekly", 2, pairs.get("DGS10", []), True),
        ("real_yield_10y", "10-year real Treasury yield", "percent", "weekly", 2, pairs.get("DFII10", []), True),
        ("breakeven_10y", "10-year breakeven inflation rate", "percent", "weekly", 2, pairs.get("T10YIE", []), True),
        ("breakeven_5y", "5-year breakeven inflation rate", "percent", "weekly", 2, pairs.get("T5YIE", []), True),
        ("spread_10y_2y", "10-year minus 2-year", "percentage points", "weekly", 2, pairs.get("T10Y2Y", []), True),
        ("spread_10y_3m", "10-year minus 3-month", "percentage points", "weekly", 2, pairs.get("T10Y3M", []), True),
        ("core_cpi_yoy", "Core consumer prices, year over year", "percent", "monthly", 2, core_cpi_yoy, False),
        ("pce_yoy", "Consumer spending prices, year over year", "percent", "monthly", 2, pce_yoy, False),
        ("industrial_production_yoy", "Industrial production, year over year", "percent", "monthly", 2, indpro_yoy, False),
        ("capacity_utilization", "Capacity utilization", "percent", "monthly", 1, pairs.get("TCU", []), False),
        ("retail_sales_yoy", "Retail sales, year over year", "percent", "monthly", 2, retail_sales_yoy, False),
        ("real_pce_yoy", "Real consumer spending, year over year", "percent", "monthly", 2, real_pce_yoy, False),
        ("consumer_sentiment", "Consumer sentiment", "index", "monthly", 1, pairs.get("UMCSENT", []), False),
        ("housing_starts", "Housing starts", "thousands of units", "monthly", 0, pairs.get("HOUST", []), False),
        ("trade_balance", "Goods and services trade balance", "billions of dollars", "monthly", 1, trade_balance, False),
        ("m2_yoy", "M2 money stock, year over year", "percent", "monthly", 2, m2_yoy, False),
        ("initial_claims", "Initial jobless claims", "claims", "weekly", 0, pairs.get("ICSA", []), False),
        ("gdp_yoy", "Real gross domestic product, year over year", "percent", "quarterly", 1, gdp_yoy, False),
        ("vix", "Volatility index (VIX)", "index", "weekly", 2, pairs.get("VIXCLS", []), True),
        ("oil", "Crude oil, dollars a barrel", "dollars a barrel", "weekly", 2, pairs.get("DCOILWTICO", []), True),
    ]
    series = {}
    for key, name, unit, freq, decimals, ps, weekly in specs:
        h = history(name, unit, freq, decimals, ps, as_of, weekly=weekly)
        if h is not None and len(h["dates"]) >= 1:
            series[key] = h

    stale = []
    for sid, ps in pairs.items():
        meta = raw_series.get(sid) if isinstance(raw_series.get(sid), dict) else {}
        if is_stale(ps[-1][0], infer_freq(ps, meta), fetched):
            stale.append(sid)

    out = {
        "v": VERSION,
        "fetched": fetched,
        "as_of": as_of,
        "stale": sorted(stale),
        "curve": curve,
        "indicators": indicators,
        "series": series,
        "calendar": {"as_of": today.isoformat(), "through": (today + dt.timedelta(days=CAL_DAYS - 1)).isoformat(),
                     "events": calendar_events(today)},
    }
    return out, path


def main() -> None:
    out, path = build()
    dest = stockapp.DERIVED / "stock-lookup/site/economy.json"
    if out is None:
        print("no economy data stored: economy left out", file=sys.stderr)
        dest.unlink(missing_ok=True)
        return
    text = json.dumps(out, separators=(",", ":"), allow_nan=False)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".tmp")
    tmp.write_text(text)
    tmp.replace(dest)
    have = sum(1 for x in out["indicators"].values() if x["value"] is not None)
    print(f"economy to {out['as_of']}: {have} indicators, {len(out['series'])} history series, "
          f"{len(out['calendar']['events'])} releases in the four-week calendar, {len(text):,} bytes" +
          (f" from {path.parent.name}" if path else ""))


if __name__ == "__main__":
    main()
