"""Option-flow study from a recorded session of real OPRA prints.

    python scripts/build_tape.py                      # newest raw/option-tape/ session
    python scripts/build_tape.py --date 2025-12-05    # one session
    python scripts/build_tape.py --parquet /path.parquet

Reads a session's print-level tape, classifies every print into sweep / block / split / plain,
nets bought against sold premium per underlying, flags the names whose net is far from the
session's own distribution, and writes the flow board to
data/derived/stock-lookup/site/flow.json.

It also prints the hit-rate study from stockapp.tape.evaluate: per kind and horizon, how often
the underlying actually moved the way the print's side implied, next to the base rate for the
same window. That number is the reason this script exists - a flow board that has not been
measured is a guess, and the measurement is printed every time rather than hidden in a file.
"""
from __future__ import annotations

import argparse
import sys
import pathlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import stockapp  # noqa: E402
from stockapp import tape  # noqa: E402

SITE = stockapp.DERIVED / "stock-lookup" / "site"
HORIZONS = (900, 3600)


def newest_parquet() -> pathlib.Path | None:
    found = sorted(stockapp.RAW.glob("option-tape/*/*.parquet"), key=lambda p: p.name)
    return found[-1] if found else None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--parquet", type=pathlib.Path)
    ap.add_argument("--date", help="session date, for raw/option-tape/<date>.parquet")
    ap.add_argument("--min-premium", type=float, default=100_000)
    ap.add_argument("--write", action="store_true", help="write data/derived/stock-lookup/site/flow.json")
    args = ap.parse_args()

    path = args.parquet
    if path is None and args.date:
        hits = sorted(stockapp.RAW.glob(f"option-tape/*/{args.date}.parquet"))
        path = hits[-1] if hits else None
    if path is None:
        path = newest_parquet()
    if path is None or not path.exists():
        print("no option-tape parquet found: fetch one first (scripts/fetch.py tape)")
        return 0          # nothing to build; make data carries on with the other pages

    df = tape.load_day(path)
    print(f"{path.name}: {len(df):,} real prints, {df['ts'].min():%Y-%m-%d %H:%M}Z to {df['ts'].max():%H:%M}Z, "
          f"{df['underlying'].nunique():,} underlyings")
    df = tape.classify(df)
    print("kinds: " + ", ".join(f"{k} {v:,}" for k, v in df["kind"].value_counts().items()))
    print("sides: " + ", ".join(f"{k} {v:,}" for k, v in df["side"].value_counts().items()))

    prem = tape.flow_summary(df)
    print(f"\nnet premium by name (top 10 of {len(prem):,}):")
    for name, r in prem.head(10).iterrows():
        print(f"  {name:6s} net ${r['net']/1e6:>9,.1f}M  calls ${r['call_net']/1e6:>7,.1f}M  "
              f"puts ${r['put_net']/1e6:>7,.1f}M  gross ${r['gross']/1e6:>9,.1f}M  {int(r['events']):,} prints")

    anom = tape.anomalies(prem, df)
    print(f"\nnames far from the session's own net distribution ({len(anom)}):")
    for name, r in anom.iterrows():
        print(f"  {name:6s} net ${r['net']/1e6:>9,.1f}M  {r['z']:>5.1f} sigma  {int(r['events']):,} prints")

    print("\nhit-rate study: does the side a print implies lead the underlying?")
    reps = tape.evaluate_all(df, min_premium=args.min_premium, horizons=HORIZONS)
    for rep in reps:
        if rep.get("with_outcome", 0) == 0:
            print(f"  {rep['kind']:5s} {rep['horizon_sec']//60:>3d}m  no outcome data")
            continue
        print(f"  {rep['kind']:5s} {rep['horizon_sec']//60:>3d}m  n={rep['with_outcome']:>5,}  "
              f"base {rep['base_rate']:.1%}  median {rep['base_median']:+.3%}")
        for b in rep["buckets"]:
            print(f"      ${b['bucket']:>9s}  n={b['n']:>5,}  hits {b['hits']:.1%}  "
                  f"{b['vs_base_pt']:+.1f}pt vs base")
    print("\na bucket near the base rate is not an edge; this is measured, not claimed.")

    if args.write and not prem.empty:
        SITE.mkdir(parents=True, exist_ok=True)
        board = {
            "at": f"{df['ts'].min():%Y-%m-%d}",
            "prints": int(len(df)),
            "underlyings": int(df["underlying"].nunique()),
            "study": [
                {"kind": r["kind"], "horizon": r["horizon_sec"] // 60, "n": int(r.get("with_outcome", 0)),
                 "base": round(float(r.get("base_rate", 0)), 4),
                 "median": round(float(r.get("base_median", 0)), 6),
                 "buckets": [{"b": b["bucket"], "n": b["n"], "hits": round(b["hits"], 4),
                              "pt": round(b["vs_base_pt"], 1)} for b in r.get("buckets", [])]}
                for r in reps if r.get("with_outcome", 0)
            ],
            "tickers": [
                {"t": name, "net": round(float(r["net"])), "callNet": round(float(r["call_net"])),
                 "putNet": round(float(r["put_net"])), "gross": round(float(r["gross"])),
                 "prints": int(r["events"]), "flag": bool(name in anom.index)}
                for name, r in prem.iterrows()
            ],
        }
        import json
        (SITE / "flow.json").write_text(json.dumps(board, separators=(",", ":")))
        print(f"\nwrote {SITE / 'flow.json'} ({len(board['tickers'])} names)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
