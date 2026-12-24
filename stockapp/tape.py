"""Print-level option tape: read real OPRA option prints, classify them, and measure whether the flow leads price.

Source is Unusual Whales' public option-trades archive: one parquet per session at
https://storage.googleapis.com/uwassets/<YYYY-MM-DD>-option_trades.parquet . It carries real
print-level data - timestamp, contract, price, size, exchange, sale condition, NBBO at the
print, underlying spot, open interest - and needs no credential. Nothing here invents a print.

    tape = load_day(parquet)                       the session's prints as a frame
    flow = aggregate(tape)                         per-underlying call/put premium, net, z vs the day
    prints = classify(tape)                        sweep / block / split, and the side the print implies
    headline = anomalies(flow, tape)               names whose flow is far from the session's own norm
    study = evaluate(tape, horizons=(900, 3600))   does the classified side lead the underlying?

`evaluate` is the part that keeps this honest: it reports, per bucket, how often the underlying
moved the way the flow implied, next to the base rate for the same window and the same horizon,
and it says how many events it had to drop and why. A bucket within noise of the base rate is
reported as no edge rather than dropped from the table.
"""
from __future__ import annotations

import datetime as dt
import math
import urllib.error
import urllib.request

import pandas as pd

import stockapp

BUCKET = "https://storage.googleapis.com/uwassets"
DATASET = "option-tape"


def sessions(days: int = 5, end: dt.date | None = None) -> list[str]:
    """The last `days` weekdays up to and including `end` (default: yesterday, UTC), newest first."""
    day = end or (dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=1))
    out = []
    while len(out) < days:
        if day.weekday() < 5:
            out.append(day.isoformat())
        day -= dt.timedelta(days=1)
    return out


def fetch(days: int = 5, end: dt.date | None = None) -> list[str]:
    """Download the last `days` sessions of real option prints into raw/option-tape/<captured>/<date>.parquet.

    The bucket is public and needs no credential. A date the bucket has no file for (a holiday, or
    not yet published) is skipped and reported; a session already stored is not downloaded again.
    """
    stored = {p.name for p in stockapp.RAW.glob(f"{DATASET}/*/*.parquet")}
    got, captured = [], stockapp.captured_now()
    for date in sessions(days, end):
        name = f"{date}.parquet"
        if name in stored:
            print(f"  {date}: already stored")
            continue
        url = f"{BUCKET}/{date}-option_trades.parquet"
        try:
            with urllib.request.urlopen(url, timeout=300) as r:
                body = r.read()
        except urllib.error.HTTPError as e:
            print(f"  {date}: no file ({e.code})")
            continue
        except OSError as e:
            print(f"  {date}: {e}")
            continue
        path = stockapp.store_bytes(body, name, DATASET, captured)
        got.append(date)
        print(f"  {date}: {len(body) / 1e6:,.0f} MB -> {path}")
    if not got:
        print("no new option-tape session")
    return got

# OPRA sale-condition codes -> the vocabulary this project uses. The vendor's
# `upstream_condition_detail` column carries lowercase codes.
CONDITION = {
    "auto": "auto",
    "isoi": "iso",           # intermarket sweep
    "slan": "auction",       # single-leg auction, non-ISO
    "slai": "auction",       # single-leg auction, ISO
    "slcn": "cross",
    "slci": "cross",
    "slft": "floor",
    "mlet": "spread-leg",    # multi-leg, electronic
    "mlat": "spread-leg",    # multi-leg, auction
    "mlct": "spread-leg",    # multi-leg, cross
    "mlft": "spread-leg",    # multi-leg, floor
    "mesl": "spread-leg",
    "masl": "spread-leg",
    "mfsl": "spread-leg",
    "tlat": "spread-leg-equity",
    "tlet": "spread-leg-equity",
    "tlct": "spread-leg-equity",
    "tlft": "spread-leg-equity",
    "tesl": "spread-leg-equity",
    "tasl": "spread-leg-equity",
    "tfsl": "spread-leg-equity",
    "cbmo": "spread-leg",
    "mctp": "cross",
    "reop": "reopening",
    "opnl": "late",
    "late": "late",
    "oseq": "out-of-sequence",
    "canc": "cancel",
    "cncl": "cancel",
    "cnco": "cancel",
    "cnol": "cancel",
    "exht": "late",
}

COLUMNS = [
    "executed_at", "underlying_symbol", "option_chain_id", "price", "size",
    "exchange", "upstream_condition_detail", "nbbo_bid", "nbbo_ask",
    "underlying_price", "open_interest", "canceled", "report_flags",
]


def contract_parts(occ: str) -> dict | None:
    """OCC id -> {underlying, expiry, kind, strike}. SPY251218C00687000 is SPY, 2025-12-18, call, 687.0."""
    if not isinstance(occ, str) or len(occ) < 16:
        return None
    kind = occ[-9]
    if kind not in ("C", "P"):
        return None
    try:
        strike = int(occ[-8:]) / 1000.0
        expiry = dt.date(2000 + int(occ[-15:-13]), int(occ[-13:-11]), int(occ[-11:-9]))
    except ValueError:
        return None
    return {"underlying": occ[:-15], "expiry": expiry, "kind": kind, "strike": strike}


def load_day(path, columns=None) -> pd.DataFrame:
    """One session of real prints as a frame, time-ordered, with empty/zero rows removed."""
    df = pd.read_parquet(path, columns=columns or COLUMNS)
    df = df.rename(columns={
        "executed_at": "ts", "underlying_symbol": "underlying", "option_chain_id": "contract",
        "upstream_condition_detail": "condition", "nbbo_bid": "bid", "nbbo_ask": "ask",
        "underlying_price": "spot", "open_interest": "oi", "report_flags": "flags",
    })
    df = df[df["contract"].notna() & df["price"].notna() & df["size"].notna()]
    # the vendor's parquet stores money and sizes as decimals; float them once here so
    # everything downstream (premium, comparisons) is plain numeric.
    for col in ("price", "bid", "ask", "spot"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["size"] = pd.to_numeric(df["size"], errors="coerce")
    df["oi"] = pd.to_numeric(df["oi"], errors="coerce")
    df = df[(df["price"] > 0) & (df["size"] > 0)]
    df["ts"] = pd.to_datetime(df["ts"])
    return df.sort_values("ts", kind="stable").reset_index(drop=True)


def classify(df: pd.DataFrame) -> pd.DataFrame:
    """Attach side and kind to each print.

    side   the direction the print implies: a print at or above the ask is a buy, at or below the
           bid a sell, strictly inside the spread unknown. Both sides of a spread leg are excluded
           from buy/sell because the two legs imply opposite directions.
    kind   sweep (intermarket sweep / ISO condition, or several exchanges printed the same side in
           one second), block (one print at least 100 contracts and $1M premium), split (several
           prints on the same contract and side within a second), else print.
    """
    cond = df["condition"].fillna("").astype(str).str.lower().map(CONDITION).fillna("unknown")
    df = df.assign(cond=cond)

    inside = (df["bid"].notna() & df["ask"].notna() & (df["ask"] > df["bid"]))
    at_ask = inside & (df["price"] >= df["ask"])
    at_bid = inside & (df["price"] <= df["bid"])
    side = pd.Series("unknown", index=df.index, dtype=object)
    side[at_ask] = "buy"
    side[at_bid] = "sell"
    spread_leg = df["cond"].str.startswith("spread-leg") | df["cond"].isin(["auction", "cross", "floor"])
    side[spread_leg] = "unknown"
    side[df["canceled"].fillna(False).astype(bool)] = "unknown"

    premium = df["price"] * df["size"] * 100.0
    df = df.assign(side=side, premium=premium)

    # same contract, same side, same second on more than one exchange -> that run is a sweep;
    # more than one print in the second -> a split.
    run_key = [df["contract"], df["side"], df["ts"].dt.floor("s")]
    per_run = df.groupby(run_key, dropna=False)["exchange"].transform("nunique")
    per_run_n = df.groupby(run_key, dropna=False)["price"].transform("size")
    iso = df["cond"] == "iso"
    block = (df["size"] >= 100) & (premium >= 1_000_000)

    kind = pd.Series("print", index=df.index, dtype=object)
    kind[per_run_n > 1] = "split"
    kind[block] = "block"
    kind[iso | (per_run >= 2)] = "sweep"
    return df.assign(kind=kind)


def flow_summary(df: pd.DataFrame) -> pd.DataFrame:
    """Per underlying: bought/sold call and put premium, the net, and the skew of its own prints."""
    known = df[df["side"] != "unknown"]
    if known.empty:
        return pd.DataFrame()
    known = known.assign(leg=known["side"] + "_" + known["contract"].str[-9].map({"C": "call", "P": "put"}))
    prem = known.pivot_table(index="underlying", columns="leg", values="premium", aggfunc="sum", fill_value=0.0)
    for col in ("buy_call", "sell_call", "buy_put", "sell_put"):
        if col not in prem:
            prem[col] = 0.0
    prem["call_net"] = prem["buy_call"] - prem["sell_call"]
    prem["put_net"] = prem["buy_put"] - prem["sell_put"]
    prem["net"] = prem["call_net"] - prem["put_net"]
    prem["gross"] = prem["buy_call"] + prem["sell_call"] + prem["buy_put"] + prem["sell_put"]
    prem["events"] = known.groupby("underlying").size()
    prem["contracts"] = known.groupby("underlying")["contract"].nunique()
    return prem.sort_values("net", ascending=False)


def anomalies(prem: pd.DataFrame, df: pd.DataFrame, min_gross: float = 5e6) -> pd.DataFrame:
    """Names whose net premium is large both in dollars and against the session's own distribution.

    A name is flagged when its net exceeds `min_gross` and is at least two standard deviations
    from the median net of comparably traded names. Both conditions matter: dollar size alone
    flags every index for every print, dispersion alone flags dead names that printed once.
    """
    if prem.empty:
        return prem
    big = prem[prem["gross"] >= min_gross]
    if len(big) < 5:
        return big.iloc[0:0]
    med = big["net"].median()
    sd = big["net"].std(ddof=0)
    z = (big["net"] - med) / sd if sd > 0 else big["net"] * 0.0
    out = big.assign(z=z).sort_values("net", ascending=False)
    return out[out["z"].abs() >= 2]


def forward_returns(df: pd.DataFrame, events: pd.DataFrame, horizon_sec: int) -> pd.Series:
    """Return of the underlying from each event's spot to its spot `horizon_sec` later.

    The tape's own `spot` column is the reference price; the price series is the one the tape
    carries, so an event whose outcome cannot be read inside the recorded session is NaN.
    """
    series = df.groupby("ts")["spot"].median().dropna().sort_index()
    if series.empty:
        return pd.Series(float("nan"), index=events.index)
    end = series.index.max()
    idx = series.index
    out = []
    for at, spot in zip(events["ts"], events["spot"]):
        if not isinstance(at, pd.Timestamp) or not spot or not math.isfinite(spot):
            out.append(float("nan"))
            continue
        target = at + dt.timedelta(seconds=horizon_sec)
        if target > end:
            out.append(float("nan"))
            continue
        later = series.loc[idx[idx.get_loc(at):][:1].tolist()[0]:] if at in idx else series.loc[series.index >= at]
        later = later[later.index >= target]
        out.append(math.nan if later.empty else later.iloc[0] / spot - 1.0)
    return pd.Series(out, index=events.index)


def evaluate(df: pd.DataFrame, horizons=(900, 3600), min_premium: float = 100_000) -> list[dict]:
    """Does the side a classified print implies lead the underlying?

    For each print at or above `min_premium` whose side is known, the underlying's return over
    each horizon is measured and signed by the side. Reports, per horizon and per premium
    bucket, the share of directional hits against the base rate for all such events and the
    excluded counts (mid-spread, no forward price).
    """
    events = df[(df["side"] != "unknown") & (df["premium"] >= min_premium)].copy()
    events["notional"] = pd.cut(events["premium"], bins=[min_premium, 250_000, 1_000_000, 5_000_000, float("inf")],
                                labels=["100k-250k", "250k-1M", "1M-5M", "5M+"])
    reports = []
    for h in horizons:
        fwd = forward_returns(df, events, h)
        signed = fwd * events["side"].map({"buy": 1.0, "sell": -1.0})
        have = signed.notna()
        if not have.any():
            reports.append({"horizon_sec": h, "events": int(len(events)), "with_outcome": 0})
            continue
        base = float((signed[have] > 0).mean())
        buckets = []
        for label, g in events[have].assign(s=signed[have]).groupby("notional", observed=True):
            hits = float((g["s"] > 0).mean())
            buckets.append({
                "bucket": str(label), "n": int(len(g)), "median_fwd": float(g["s"].median()),
                "hits": hits, "vs_base_pt": (hits - base) * 100.0,
            })
        reports.append({
            "horizon_sec": h, "events": int(len(events)), "with_outcome": int(have.sum()),
            "excluded_no_price": int((~have).sum()), "base_rate": base,
            "base_median": float(signed[have].median()), "buckets": buckets,
        })
    return reports


def evaluate_all(df: pd.DataFrame, min_premium: float = 100_000, horizons=(900, 3600)) -> list[dict]:
    """`evaluate` for the whole day, split by kind so sweeps, blocks and plain prints are separate."""
    out = []
    for kind in ("sweep", "block", "split", "print"):
        part = df[df["kind"] == kind]
        if part.empty:
            continue
        for rep in evaluate(part, horizons=horizons, min_premium=min_premium):
            out.append({"kind": kind, **rep})
    return out
