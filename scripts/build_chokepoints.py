"""The Shipping page's data: daily ship traffic through the world's maritime chokepoints, one compact file.

    python scripts/build_chokepoints.py        # after build_stock_pages.py; writes data/derived/stock-lookup/site/chokepoints.json

Reads the newest chokepoints snapshot from raw/chokepoints/ (stockapp/chokepoints.py): for every chokepoint, daily ship
counts by type and estimated cargo volume from IMF PortWatch's public feed. It writes:

  as_of, fetched     the latest day with data, and the day the snapshot was fetched
  chokepoints        one entry per chokepoint, the oil routes first: id, name, daily dates and series, the latest day,
                     the 7-day and 30-day averages, and the change from the previous 7 days for every vessel type and
                     cargo volume; tanker shares of ships and of cargo volume (latest, 7-day, 30-day and change from the
                     previous week, in share points as a fraction); missing figures are null, never zero

The original fields (latest.total, avg7.total, avg7.tanker, chg7.total, ...) keep their names and meaning; the
vessel-type fields (container, dry_bulk, general_cargo, roro, cargo, capacity_cargo) and the share block are added.

Without a raw/chokepoints snapshot the file is left out and the page shows an empty state.
"""
import gzip
import json
import math
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import stockapp  # noqa: E402
from stockapp import chokepoints as cp  # noqa: E402

VERSION = 1
SERIES = ("n_total", "n_tanker", "n_cargo", "n_container", "n_dry_bulk", "n_general_cargo", "n_roro",
          "capacity", "capacity_tanker", "capacity_cargo")
# raw series key -> name used in latest/avg7/avg30/chg7
FIELDS = (
    ("n_total", "total"),
    ("n_tanker", "tanker"),
    ("n_cargo", "cargo"),
    ("n_container", "container"),
    ("n_dry_bulk", "dry_bulk"),
    ("n_general_cargo", "general_cargo"),
    ("n_roro", "roro"),
    ("capacity", "capacity"),
    ("capacity_tanker", "capacity_tanker"),
    ("capacity_cargo", "capacity_cargo"),
)
OUT = stockapp.DERIVED / "stock-lookup/site/chokepoints.json"


def clean(v, decimals: int | None = None):
    if v is None:
        return None
    x = float(v)
    if not math.isfinite(x):
        return None
    if decimals is not None:
        x = round(x, decimals)
    return int(x) if decimals == 0 else x


def avg(values: list, start: int = 0, end: int | None = None):
    """Mean of the finite numbers in values[start:end], or None when there are none."""
    part = values[start:end]
    part = [v for v in part if isinstance(v, (int, float)) and math.isfinite(v)]
    return sum(part) / len(part) if part else None


def share(num: list, den: list, start: int = 0, end: int | None = None):
    """Sum of num / sum of den over the paired finite days in [start, end), or None when the denominator is not positive."""
    if not num or not den:
        return None
    lo, hi = max(0, start), min(len(num), len(den), len(num) if end is None else end)
    top = bottom = 0.0
    seen = False
    for i in range(lo, hi):
        a, b = num[i], den[i]
        if isinstance(a, (int, float)) and isinstance(b, (int, float)) and math.isfinite(a) and math.isfinite(b):
            top += a
            bottom += b
            seen = True
    if not seen or bottom <= 0:
        return None
    return top / bottom


def summarise(series: dict) -> dict:
    """Latest day, 7-day and 30-day averages and the change from the 7 days before, for every vessel type and cargo;
    plus tanker shares of ships and of cargo volume. Missing figures stay None."""
    dates = series.get("dates") or []
    n = len(dates)
    out = {"latest": None, "avg7": {}, "avg30": {}, "chg7": {}, "share": {"latest": {}, "avg7": {}, "avg30": {}, "chg7": {}}}
    if not n:
        return out
    latest = {"date": dates[-1]}
    for src, dst in FIELDS:
        vals = series.get(src) or []
        if vals:
            latest[dst] = vals[-1]
    # keep the old raw-name keys in latest for existing API readers
    for src in ("n_cargo", "n_container", "n_dry_bulk", "n_general_cargo", "n_roro"):
        vals = series.get(src) or []
        if vals:
            latest[src] = vals[-1]
    for src, dst in FIELDS:
        vals = [float(x) if isinstance(x, (int, float)) and math.isfinite(x) else None for x in series.get(src) or []]
        a7 = avg(vals, max(0, n - 7))
        a30 = avg(vals, max(0, n - 30))
        p7 = avg(vals, max(0, n - 14), max(0, n - 7)) if n > 7 else None
        out["avg7"][dst] = clean(a7, 2)
        out["avg30"][dst] = clean(a30, 2)
        out["chg7"][dst] = clean(a7 / p7 - 1, 4) if a7 is not None and p7 not in (None, 0) else None
    pairs = (("tanker", "n_tanker", "n_total"), ("tanker_cargo", "capacity_tanker", "capacity"))
    for key, top, den in pairs:
        num, denv = series.get(top) or [], series.get(den) or []
        s_latest = share(num, denv, n - 1, n)
        s_7 = share(num, denv, max(0, n - 7), n)
        s_30 = share(num, denv, max(0, n - 30), n)
        prior = share(num, denv, max(0, n - 14), max(0, n - 7)) if n > 7 else None
        out["share"]["latest"][key] = clean(s_latest, 4)
        out["share"]["avg7"][key] = clean(s_7, 4)
        out["share"]["avg30"][key] = clean(s_30, 4)
        out["share"]["chg7"][key] = clean(s_7 - prior, 4) if s_7 is not None and prior is not None else None
    out["latest"] = latest
    return out


def fetch_date(payload: dict, path: pathlib.Path | None) -> str | None:
    raw = str(payload.get("fetched") or "")
    if m := re.match(r"(\d{4})-?(\d{2})-?(\d{2})", raw):
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    if path is not None and (m := re.match(r"(\d{4})(\d{2})(\d{2})T", path.parent.name)):
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    return None


def load_raw(folder=None):
    """(payload, path) for the newest raw/chokepoints/*/chokepoints.json.gz, or (None, None) when there is none."""
    folder = pathlib.Path(folder) if folder is not None else stockapp.RAW / cp.DATASET
    files = sorted(folder.glob(f"*/{cp.FILE}")) if folder.is_dir() else []
    if not files:
        return None, None
    path = files[-1]
    try:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            payload = json.load(f)
    except (OSError, ValueError):
        return None, None
    if not isinstance(payload, dict) or not isinstance(payload.get("chokepoints"), dict):
        return None, None
    return payload, path


def build(raw_folder=None) -> tuple[dict | None, pathlib.Path | None]:
    """The site and API object from the newest raw/chokepoints snapshot, and the file used; (None, None) without one."""
    payload, path = load_raw(raw_folder)
    if payload is None:
        return None, None
    raw = payload.get("chokepoints") or {}
    dates_all = [d for v in raw.values() if isinstance(v, dict) for d in (v.get("dates") or []) if isinstance(d, str)]
    if not dates_all:
        return None, None
    as_of = max(dates_all)
    order = list(cp.CHOKEPOINTS)
    ids = [pid for pid in order if pid in raw] + sorted(pid for pid in raw if pid not in order)
    out = []
    for pid in ids:
        v = raw.get(pid)
        if not isinstance(v, dict):
            continue
        dates = [d for d in (v.get("dates") or []) if isinstance(d, str)]
        if not dates:
            continue
        series = {"dates": dates}
        for k in SERIES:
            vals = v.get(k)
            if isinstance(vals, list):
                series[k] = [clean(x, 0) if isinstance(x, (int, float)) and math.isfinite(x) else None for x in vals][:len(dates)]
                if len(series[k]) < len(dates):
                    series[k] += [None] * (len(dates) - len(series[k]))
            else:
                series[k] = [None] * len(dates)
        name = v.get("name") if isinstance(v.get("name"), str) and v.get("name") else cp.CHOKEPOINTS.get(pid, pid)
        out.append({"id": pid, "name": name, **series, **summarise(series)})
    if not out:
        return None, None
    result = {"v": VERSION, "as_of": as_of, "fetched": fetch_date(payload, path), "chokepoints": out}
    return result, path


def main() -> None:
    out, path = build()
    if out is None:
        print("no shipping data stored: shipping left out", file=sys.stderr)
        OUT.unlink(missing_ok=True)
        return
    text = json.dumps(out, separators=(",", ":"), allow_nan=False)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_name(OUT.name + ".tmp")
    tmp.write_text(text)
    tmp.replace(OUT)
    print(f"shipping to {out['as_of']}: {len(out['chokepoints'])} chokepoints, {len(text):,} bytes" +
          (f" from {path.parent.name}" if path else ""))


if __name__ == "__main__":
    main()
