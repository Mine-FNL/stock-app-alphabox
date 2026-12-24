"""The Shipping page's data: daily ship traffic through the world's maritime chokepoints, one compact file.

    python scripts/build_chokepoints.py        # after build_stock_pages.py; writes data/derived/stock-lookup/site/chokepoints.json

Reads the newest chokepoints snapshot from raw/chokepoints/ (stockapp/chokepoints.py): for every chokepoint, daily ship
counts by type and estimated cargo volume from IMF PortWatch's public feed. It writes:

  as_of, fetched     the latest day with data, and the day the snapshot was fetched
  chokepoints        one entry per chokepoint, the oil routes first: id, name, daily dates and series, the latest day,
                     the 7-day and 30-day averages, and the change from the previous 7 days; missing figures are null,
                     never zero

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
SERIES = ("n_total", "n_tanker", "n_cargo", "n_container", "n_dry_bulk", "n_general_cargo", "n_roro", "capacity", "capacity_tanker")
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


def summarise(series: dict) -> dict:
    """Latest day, 7-day and 30-day averages, and the change from the 7 days before the latest 7."""
    dates = series.get("dates") or []
    n = len(dates)
    out = {"latest": None, "avg7": {}, "avg30": {}, "chg7": {}}
    if not n:
        return out
    latest = {"date": dates[-1]}
    for k in SERIES:
        vals = series.get(k) or []
        if vals:
            v = vals[-1]
            latest[{"n_total": "total", "n_tanker": "tanker", "capacity": "capacity", "capacity_tanker": "capacity_tanker"}.get(k, k)] = v
    for k in ("n_total", "n_tanker", "capacity"):
        vals = [float(x) if isinstance(x, (int, float)) else None for x in series.get(k) or []]
        a7 = avg(vals, max(0, n - 7))
        a30 = avg(vals, max(0, n - 30))
        p7 = avg(vals, max(0, n - 14), max(0, n - 7)) if n > 7 else None
        key = {"n_total": "total", "n_tanker": "tanker", "capacity": "capacity"}[k]
        out["avg7"][key] = clean(a7, 2)
        out["avg30"][key] = clean(a30, 2)
        out["chg7"][key] = clean(a7 / p7 - 1, 4) if a7 is not None and p7 not in (None, 0) else None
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
