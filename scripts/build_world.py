"""The World page's one file (web/world.js): the level, the 1-day/1-week/1-month/1-year change and about a year of daily
closes per symbol, for the US stock indexes, Treasury yields, the dollar and exchange rates, and commodities.

    python scripts/build_world.py        # writes data/derived/stock-lookup/site/world.json (ONE file, no file per asset)

Reads the newest raw/yahoo-world/ folder (stockapp/world.py): one gzipped snapshot holding every symbol's daily closes.
A symbol with no data stays out; with no snapshot at all the file is left out and the page shows its empty state. A
change is the level against the last close on or before the day, week, month or year before the newest close; anything
that can't be worked out is null, and the page shows a dash.
"""
import bisect
import datetime as dt
import gzip
import json
import math
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import stockapp  # noqa: E402
from stockapp import world  # noqa: E402

SITE = stockapp.DERIVED / "stock-lookup" / "site"
OUT = SITE / "world.json"
HORIZONS = {"d1": dt.timedelta(days=1), "w1": dt.timedelta(days=7), "m1": dt.timedelta(days=31), "y1": dt.timedelta(days=365)}
SPARK_DAYS = 372              # the sparkline's span: about a year of daily closes plus a few days' margin


def clean(v):
    if type(v) is float:
        return round(v, 6) if math.isfinite(v) else None
    return v


def changes(dates: list[str], closes: list[float], last: str) -> dict[str, float | None]:
    """The change from the last close on or before the day, week, month and year before `last`; null when there is none."""
    out = {}
    for k, off in HORIZONS.items():
        target = f"{dt.date.fromisoformat(last) - off:%Y-%m-%d}"
        i = bisect.bisect_right(dates, target) - 1
        out[k] = closes[-1] / closes[i] - 1 if i >= 0 and closes[i] > 0 and closes[-1] > 0 else None
    return out


def build(snap: dict) -> dict:
    """The page's JSON from one raw snapshot: the shared dates, and per symbol its level, changes and aligned closes."""
    got = snap.get("symbols") or {}
    days = sorted({d for t in got if isinstance(got[t], dict) for d in got[t].get("d") or []})
    if not days:
        return {"as_of": None, "dates": [], "symbols": []}
    cutoff = f"{dt.date.fromisoformat(days[-1]) - dt.timedelta(days=SPARK_DAYS):%Y-%m-%d}"
    dates = [d for d in days if d > cutoff]           # the sparkline's span, about a year
    out = []
    for group, t, name in world.SYMBOLS:
        raw = got.get(t)
        if not isinstance(raw, dict) or not raw.get("c"):
            continue
        sdates, closes = raw["d"], [float(x) for x in raw["c"]]
        if len(sdates) != len(closes) or sdates != sorted(sdates) or len(set(sdates)) != len(sdates):
            print(f"skipping {t}: its dates are not one ascending list")
            continue
        at = dict(zip(sdates, closes))
        row = {"t": t, "n": name, "g": group, "lv": clean(closes[-1]),
               "c": [clean(at.get(d)) for d in dates],
               **{k: clean(v) for k, v in changes(sdates, closes, sdates[-1]).items()}}
        out.append(row)
    return {"as_of": days[-1], "dates": dates, "symbols": out}


def main() -> None:
    found = sorted(stockapp.RAW.glob("yahoo-world/*/world.json.gz"))
    if not found:
        if OUT.exists():
            OUT.unlink()
        print("no raw/yahoo-world/ snapshot: world.json left out, the World page shows its empty state")
        return
    snap = json.loads(gzip.decompress(found[-1].read_bytes()))
    SITE.mkdir(parents=True, exist_ok=True)
    out = build(snap)
    tmp = OUT.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(out, separators=(",", ":"), allow_nan=False))
    tmp.rename(OUT)
    got = {r["t"]: r for r in out["symbols"]}
    missing = [t for _, t, _ in world.SYMBOLS if t not in got]
    print(f"{len(out['symbols'])} of {len(world.SYMBOLS)} symbols up to {out['as_of']}"
          + (f"; none for {' '.join(missing)}" if missing else ""))


if __name__ == "__main__":
    sys.exit(main())
