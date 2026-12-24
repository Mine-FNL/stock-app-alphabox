"""The Funds & ETFs screen's data: one compact file, data/derived/stock-lookup/site/funds.json.

    python scripts/build_funds.py          # after build_risk_data.py (and before build_status.py)

Joins the 122 funds and ETFs already in the risk page's daily total returns (risk-data/index.json and its bundles) with the
newest fund facts snapshot from raw/yahoo-funds/ (stockapp/fundsmeta.py): fees, size, yield, category, family, top holdings,
asset classes, sector weights and bond ratings. Returns are total returns (dividends and splits included), measured on the risk
calendar from the close before each period: 1, 3 and 6 months, this year, 1 year, and 3 and 5 years a year. Volatility is the
yearly standard deviation of daily returns over the last 756 trading days (three years), or since the fund started when shorter;
Sharpe uses the T-bill rate from the risk index. Worst drawdown is the deepest fall from a high in all the fund's history in the
risk data. Monthly total-return indexes (100 at the start) feed the detail and compare charts.

Without a raw/yahoo-funds snapshot the file is still built from the risk data: returns, volatility and drawdowns stay, and fund
facts, holdings and allocation are null or empty. A figure that can't be worked out is null and shows as a dash.
"""
import base64
import gzip
import json
import math
import pathlib
import sys

import numpy as np
import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = pathlib.Path(__file__).resolve().parent
for p in (ROOT, SCRIPTS):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
import stockapp  # noqa: E402
from build_risk_data import shard  # noqa: E402

RISK = stockapp.DERIVED / "risk-page/site"
RAW = stockapp.RAW / "yahoo-funds"
OUT = stockapp.DERIVED / "stock-lookup/site/funds.json"

DAYS, WINDOW, MIN_DAYS = 252, 756, 126
PERIODS = ("1M", "3M", "6M", "YTD", "1Y", "3Y", "5Y")
OFFSETS = {"1M": pd.DateOffset(months=1), "3M": pd.DateOffset(months=3), "6M": pd.DateOffset(months=6),
           "1Y": pd.DateOffset(years=1), "3Y": pd.DateOffset(years=3), "5Y": pd.DateOffset(years=5)}
ANNUALIZED = {"3Y", "5Y"}
ASSET_NAMES = {"stocks": "Stocks", "bonds": "Bonds", "cash": "Cash", "preferred": "Preferred",
               "convertible": "Convertible", "other": "Other"}
SECTOR_NAMES = {"realestate": "Real estate", "consumer_cyclical": "Consumer cyclical", "basic_materials": "Basic materials",
                "consumer_defensive": "Consumer defensive", "technology": "Technology",
                "communication_services": "Communication services", "financial_services": "Financial services",
                "utilities": "Utilities", "industrials": "Industrials", "energy": "Energy", "healthcare": "Healthcare"}
RATING_NAMES = {"us_government": "US government", "aaa": "AAA", "aa": "AA", "a": "A", "bbb": "BBB",
                "bb": "BB", "b": "B", "below_b": "Below B", "other": "Other"}


def clean(v):
    """JSON-safe values: numpy scalars as numbers, non-finite as null, floats to six significant figures."""
    if v is None or isinstance(v, (bool, str)):
        return v
    if isinstance(v, dict):
        return {str(k): clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [clean(x) for x in v]
    if isinstance(v, (int, np.integer)):
        return int(v)
    if isinstance(v, (float, np.floating)):
        x = float(v)
        return float(f"{x:.6g}") if math.isfinite(x) else None
    return None


def decode_bytes(s: str, dtype: str, k: float) -> np.ndarray:
    return np.frombuffer(base64.b64decode(s), dtype=dtype).astype(np.float64) * k


def decode_asset(ix: dict, bundle, ticker: str) -> np.ndarray:
    """One asset's daily returns on the risk calendar, NaN where it has no price (the same format as web/risk-run.js decode)."""
    f = bundle.get(ticker) if ix.get("shards") is not None else bundle
    if not isinstance(f, dict):
        raise KeyError(ticker)
    q = np.frombuffer(base64.b64decode(f["r"]), dtype="<i2").astype(np.float64)
    vals = np.where(q == -32768, np.nan, q * float(f["k"]))
    out = np.full(len(ix["dates"]), np.nan)
    s = int(f["s"])
    out[s:s + len(vals)] = vals
    return out


def base(days: pd.DatetimeIndex, when: pd.Timestamp) -> int:
    """The last trading day on or before `when` (same rule as scripts/build_performance.py)."""
    return int(days.searchsorted(when, "right")) - 1


def period_starts(days: pd.DatetimeIndex) -> dict[str, int]:
    last = days[-1]
    out = {k: base(days, last - off) for k, off in OFFSETS.items()}
    out["YTD"] = base(days, pd.Timestamp(last.year - 1, 12, 31))
    return out


def period_returns(r: np.ndarray, starts: dict[str, int]) -> dict[str, float | None]:
    """Total return from the close at each period's start to the last close; 3 and 5 years a year."""
    out = {}
    for k in PERIODS:
        s = starts[k]
        if s < 0 or s >= len(r) - 1:
            out[k] = None
            continue
        seg = r[s + 1:]
        if not len(seg) or not np.all(np.isfinite(seg)):
            out[k] = None
            continue
        total = float(np.prod(1.0 + seg) - 1.0)
        if k in ANNUALIZED:
            growth = 1.0 + total
            total = float(growth ** (DAYS / len(seg)) - 1.0) if growth > 0 else -1.0
        out[k] = total
    return out


def window_stats(r: np.ndarray, rf: np.ndarray | None, window: int = WINDOW) -> tuple[float | None, float | None]:
    """Yearly volatility of daily returns over the last `window` days, and Sharpe over cash, using the days it has."""
    w = r[-window:]
    f = rf[-window:] if rf is not None and len(rf) >= len(r) else None
    ok = np.isfinite(w)
    if f is not None and len(f) == len(w):
        ok &= np.isfinite(f)
    x = w[ok]
    if len(x) < MIN_DAYS:
        return None, None
    sd = float(np.std(x, ddof=1))
    vol = sd * math.sqrt(DAYS) if math.isfinite(sd) else None
    sharpe = None
    if f is not None and len(f) == len(w):
        ex = x - f[ok]
        exsd = float(np.std(ex, ddof=1))
        if exsd > 0:
            sharpe = float(np.mean(ex) / exsd * math.sqrt(DAYS))
    return vol, sharpe


def max_drawdown(r: np.ndarray, dates: list[str]) -> dict:
    """Deepest fall from a high to a later low in the whole available history (total returns); dates are YYYY-MM-DD."""
    live = np.flatnonzero(np.isfinite(r))
    if not len(live):
        return {"worst": None, "from": None, "to": None}
    a = int(live[0])
    g = peak = 1.0
    peak_at = a - 1
    worst, dd_from, dd_to = 0.0, None, None
    for i in range(a, len(r)):
        if not np.isfinite(r[i]):
            continue
        g *= 1.0 + r[i]
        if g >= peak:
            peak, peak_at = g, i
        else:
            d = g / peak - 1.0
            if d < worst:
                worst, dd_from, dd_to = d, peak_at, i

    def iso(i: int | None) -> str | None:
        if i is None or i >= len(dates):
            return None
        s = dates[max(0, i)]
        return f"{s[:4]}-{s[4:6]}-{s[6:]}"
    return {"worst": worst if dd_from is not None else 0.0, "from": iso(dd_from), "to": iso(dd_to)}


def month_ends(dates: list[str]) -> tuple[list[int], list[str]]:
    """The last trading day of each month in the calendar: its index and ISO date."""
    idx, out = [], []
    for i, s in enumerate(dates):
        if idx and dates[idx[-1]][:6] == s[:6]:
            idx[-1] = i
        else:
            idx.append(i)
    for i in idx:
        s = dates[i]
        out.append(f"{s[:4]}-{s[4:6]}-{s[6:]}")
    return idx, out


def monthly_index(r: np.ndarray, ends: list[int], base_day: int | None = None) -> list[float | None]:
    """Total-return index at each month end, 100 at the close before the fund's first return (null before it exists)."""
    live = np.flatnonzero(np.isfinite(r))
    if not len(live):
        return [None] * len(ends)
    a = int(live[0]) if base_day is None else base_day
    growth = 100.0 * np.cumprod(1.0 + r[a:]) if a < len(r) else np.array([])
    out = []
    for e in ends:
        if e < a - 1:
            out.append(None)
        elif e == a - 1:
            out.append(100.0)
        else:
            v = growth[e - a] if 0 <= e - a < len(growth) else np.nan
            out.append(float(v) if np.isfinite(v) else None)
    return out


def load_meta(folder) -> tuple[dict | None, pathlib.Path | None]:
    folder = pathlib.Path(folder)
    files = sorted(folder.glob("*/funds.json.gz")) if folder.is_dir() else []
    if not files:
        return None, None
    with gzip.open(files[-1], "rt", encoding="utf-8") as f:
        data = json.load(f)
    return data.get("funds", {}) if isinstance(data, dict) else {}, files[-1]


def mapped(d: dict | None, names: dict[str, str]) -> dict[str, float]:
    if not isinstance(d, dict):
        return {}
    out = {}
    for k, v in d.items():
        try:
            x = float(v)
        except (TypeError, ValueError):
            continue
        if math.isfinite(x) and x > 1e-9:
            out[names.get(str(k), str(k).replace("_", " ").capitalize())] = x
    return out


def build(risk_folder=RISK, raw_folder=RAW) -> tuple[dict, pathlib.Path | None]:
    """Reads the risk page's built folder and the newest fund facts; returns the site object and the facts snapshot used."""
    risk_folder = pathlib.Path(risk_folder)
    ix = json.loads((risk_folder / "index.json").read_text())
    dates = ix["dates"]
    days = pd.DatetimeIndex(pd.to_datetime(dates, format="%Y%m%d"))
    starts = period_starts(days)
    rf = decode_bytes(ix["rf"], "<i4", 1e-6) if ix.get("rf") else None
    ends, months = month_ends(dates)
    meta_funds, meta_path = load_meta(raw_folder)
    if meta_funds is None:
        print("warning: no raw/yahoo-funds/*/funds.json.gz; fund facts left out (run scripts/fetch.py fundsmeta)", file=sys.stderr)
    meta_funds = meta_funds or {}
    bundles: dict[pathlib.Path, dict] = {}
    shards = ix.get("shards")
    funds = []
    for a in ix.get("assets", []):
        if len(a) < 7 or a[4] != "fund":
            continue
        t, name, group = a[0], a[1], a[2]
        path = risk_folder / "p" / f"{shard(t, shards)}.json" if shards else risk_folder / f"{t}.json"
        if path not in bundles:
            bundles[path] = json.loads(path.read_text())
        r = decode_asset(ix, bundles[path], t)
        m = meta_funds.get(t) or {}
        rets = period_returns(r, starts)
        vol, sharpe = window_stats(r, rf)
        dd = max_drawdown(r, dates)
        alloc_raw = m.get("asset_classes") or {}
        alloc = {}
        for k, label in ASSET_NAMES.items():
            try:
                x = float(alloc_raw.get(k))
            except (TypeError, ValueError):
                continue
            if math.isfinite(x) and x > 1e-9:
                alloc[label] = x
        bonds = m.get("bond_holdings") if isinstance(m.get("bond_holdings"), dict) else {}
        holdings = []
        for h in m.get("top_holdings") or []:
            if not (isinstance(h, (list, tuple)) and len(h) == 3):
                continue
            try:
                w = float(h[2])
            except (TypeError, ValueError):
                continue
            if math.isfinite(w):
                holdings.append([str(h[0]), str(h[1]), w])
        funds.append({
            "t": t, "name": m.get("name") or name, "group": group,
            "category": m.get("category"), "family": m.get("family"), "legal_type": m.get("legal_type"),
            "expense": m.get("expense_ratio"), "assets": m.get("assets"), "yield": m.get("yield"),
            "turnover": m.get("turnover"), "inception": m.get("inception"),
            "price": float(a[6]) if len(a) > 6 and a[6] is not None and math.isfinite(float(a[6])) else None,
            "returns": rets, "vol": vol, "sharpe": sharpe,
            "max_drawdown": dd["worst"], "dd_from": dd["from"], "dd_to": dd["to"],
            "holdings": holdings, "allocation": alloc,
            "sectors": mapped(m.get("sector_weights"), SECTOR_NAMES),
            "bond_ratings": mapped(m.get("bond_ratings"), RATING_NAMES),
            "bond_duration": bonds.get("duration"), "bond_maturity": bonds.get("maturity"),
            "monthly": monthly_index(r, ends),
        })
    funds.sort(key=lambda f: f["t"])
    facts = None
    if meta_path is not None:
        try:
            with gzip.open(meta_path, "rt", encoding="utf-8") as f:
                facts = json.load(f).get("fetched_at")
        except (OSError, ValueError):
            facts = None
    out = {"as_of": ix.get("prices"), "facts": facts, "months": months, "spy": "SPY", "funds": funds}
    return out, meta_path


def main() -> None:
    out, meta_path = build()
    dest = stockapp.DERIVED / "stock-lookup/site/funds.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".tmp")
    tmp.write_text(json.dumps(clean(out), separators=(",", ":"), allow_nan=False))
    tmp.replace(dest)
    n_facts = sum(1 for f in out["funds"] if f["category"] or f["expense"] is not None or f["holdings"])
    print(f"{len(out['funds'])} funds and ETFs to {out['as_of']}; facts for {n_facts}" +
          (f" from {meta_path.parent.name}" if meta_path else " (no fund facts snapshot)"))


if __name__ == "__main__":
    main()
