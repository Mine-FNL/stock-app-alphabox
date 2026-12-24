"""Price gaps between a company's listings on different exchanges, for the Arbitrage page (web/arbitrage.html).

    python scripts/build_arbitrage.py      # writes data/derived/stock-lookup/site/arb.json from the newest raw/yahoo-crosslist/ and raw/crypto-stocks/ folders

For each pair (stockapp/crosslist.py), and for each crypto listing of a US stock (stockapp/crypto_stocks.py): the other listing's
close in dollars (at that day's exchange rate, times the shares in one US share; one token or perpetual per share for crypto) against
the US close. Crypto rows also carry the venue's order-book depth within 1% of the best price and the estimated slippage on a $10,000
order (computed at fetch time). The gap is how far the US share sits above (+) or below (-) that. Every pair is checked before it is
shown, and a pair that fails is listed with the reason instead of being shown with figures that can't be trusted:
  - both listings have prices, enough days in common (about six months for cross-listed pairs, three for crypto), and a price in
    the last few days;
  - the two move together week to week (else one of them is probably a different share);
  - the stated ratio fits the prices: if the gap would be over 25%, the ratio has probably changed, so the pair is shown against
    its own usual level only; a pair with no stated ratio takes a round ratio within 1.5% of the prices, or the same;
  - the US price is Yahoo's, checked day by day against Sharadar's (the paid source the rest of the site uses), which also fills
    days Yahoo lacks. Where the two disagree, one adjusted its history for a corporate action (a spin-off, a special dividend)
    differently from the other, so the history before the last such day can't be trusted: the pair's figures start after it;
  - a lasting jump in the ratio (a split or a new ADR ratio) starts the pair's figures after it too;
  - a one-day move of the gap of 25% or more that reverses the next day is dropped as a bad price. Smaller one-day gaps stay:
    they are mostly real, news that broke after the other market had closed.
Markets close hours apart and the exchange rate is a daily one, so a gap at the close is a reason to look, not money on the table.
This describes prices; it is not a signal or advice.
"""
import json
import math
import pathlib
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import stockapp  # noqa: E402
from stockapp import crosslist, crypto_stocks  # noqa: E402

us_key = crypto_stocks.key

OUT = stockapp.DERIVED / "stock-lookup" / "site" / "arb.json"
SHOW_DAYS = 520            # about two years of the gap on the page
USUAL_DAYS = 250           # the usual gap: its median over about a year
MIN_DAYS = 120             # fewest days in common
MIN_DAYS_CRYPTO = 60       # crypto venues are newer: about three months of common days is enough
STALE_DAYS = 6             # calendar days a listing may go without a price before the pair is left out
MIN_CORR = .5              # weekly moves of the two over the last year
RATIO_SLACK = .25          # a stated ratio further than this from the prices has probably changed
ROUND_SLACK = .015         # an unstated ratio: a round one this close to the prices
STEP = .15                 # a lasting jump in the log ratio this big is a new ratio
BAD = .25                  # a one-day jump of the gap this big that reverses is a bad price
AGREE = .005               # Yahoo and Sharadar on the US close
SEP = stockapp.DERIVED / "stock-lookup" / "sep.parquet"
NICE = sorted(set(range(1, 21)) | {25, 30, 40, 50, 60, 75, 100, 125, 150, 200, 250, 300, 400, 500, 1000}
              | {1 / n for n in range(2, 21)} | {2 / 3, 3 / 2, 2 / 5, 5 / 2})
EXCHANGE = {"TW": "Taiwan", "HK": "Hong Kong", "AS": "Amsterdam", "DE": "Frankfurt", "CO": "Copenhagen", "L": "London", "T": "Tokyo",
            "NS": "India (NSE)", "PA": "Paris", "BR": "Brussels", "SW": "Switzerland", "MI": "Milan", "SA": "São Paulo", "KS": "Korea",
            "TA": "Tel Aviv", "AX": "Australia", "TO": "Toronto"}


def load(folder: pathlib.Path) -> tuple[dict[str, pd.Series], dict]:
    meta = json.loads((folder / "meta.json").read_text())
    close = {}
    for p in folder.glob("*.csv"):
        x = pd.read_csv(p, parse_dates=["date"], index_col="date")
        s = x["close"].where(x["close"] > 0)
        if "volume" in x and not p.stem.endswith("=X"):
            s = s.where(~((x["volume"] == 0) & (s == s.shift())))      # a repeated price on no volume: no trade that day
        close[p.stem] = s.dropna()
    return close, meta


def in_usd(close: dict[str, pd.Series], sym: str, ccy: str | None) -> pd.Series | None:
    """A listing's closes in dollars: pence and agorot to pounds and shekels, then at each day's rate (the last known one)."""
    if sym not in close or not ccy:
        return None
    base, unit = crosslist.UNIT.get(ccy, (ccy, 1))
    if base == "USD":
        return close[sym] * unit
    fx = close.get(f"{base}USD=X")
    if fx is None:
        return None
    return (close[sym] * unit * fx.reindex(close[sym].index.union(fx.index)).ffill().reindex(close[sym].index)).dropna()


def drop_bad_prints(ratio: pd.Series) -> tuple[pd.Series, int]:
    """A day the gap jumps by BAD or more and comes straight back the next day: a bad price on one side, not a real gap."""
    lr = np.log(ratio)
    jump, back = lr - lr.shift(1), lr.shift(-1) - lr
    bad = (jump.abs() > math.log(1 + BAD)) & (back.abs() > jump.abs() / 2) & (np.sign(back) != np.sign(jump))
    return ratio[~bad], int(bad.sum())


def sharadar_closes(tickers: list[str]) -> dict[str, pd.Series]:
    """Sharadar's split-adjusted closes for the US listings (BRK-B is BRK.B there), from the extract the other pages use."""
    if not SEP.is_file():
        return {}
    import pyarrow.parquet as pq
    alias = {v: t for t in tickers for v in (t, t.replace("-", "."))}
    x = pq.read_table(SEP, columns=["ticker", "date", "close"], filters=[("ticker", "in", sorted(alias))]).to_pandas()
    x["date"] = pd.to_datetime(x["date"])
    return {alias[k]: g.set_index("date")["close"].sort_index() for k, g in x.groupby("ticker")}


def us_closes(yahoo: pd.Series | None, sharadar: pd.Series | None) -> tuple[pd.Series | None, pd.Timestamp | None]:
    """Yahoo's US closes with Sharadar's filling the days Yahoo lacks, and the last day the two disagree (None if they never do)."""
    if sharadar is None or yahoo is None:
        return yahoo if yahoo is not None else sharadar, None
    both = pd.concat([yahoo.rename("y"), sharadar.rename("s")], axis=1, sort=True)
    off = both.dropna()
    off = off[(off["y"] / off["s"] - 1).abs() > AGREE]
    return both["y"].fillna(both["s"]), (off.index[-1] if len(off) else None)


def last_step(ratio: pd.Series) -> pd.Timestamp | None:
    """The first day of the newest ratio, after the latest lasting jump (the median of 10 days before against the 10 after);
    within the days that show the jump, the one the ratio actually moved. None if it never jumped."""
    lr = np.log(ratio)
    before, after = lr.rolling(10).median(), lr[::-1].rolling(10).median()[::-1]
    hit = ((after.shift(-1) - before).abs() > STEP).to_numpy()
    if not hit.any():
        return None
    end = int(np.flatnonzero(hit)[-1])
    start = end
    while start > 0 and hit[start - 1]:
        start -= 1
    move = lr.diff().abs().to_numpy()[start + 1:end + 2]            # the change into day i+1 for each day i in the run
    return ratio.index[start + 1 + int(np.nanargmax(move))]


def pair(close: dict, cur: dict, group: str, us: str, other: str, stated: float | None, note: str, newest: pd.Timestamp,
         sharadar: dict | None = None, exchange: str | None = None, us_exchange: str | None = None,
         extra: dict | None = None, min_days: int = MIN_DAYS) -> dict:
    """The page's figures for one pair, or {"why": ...} when a check fails."""
    base = {"group": group, "us": us, "other": other,
            "exchange": exchange or EXCHANGE.get(other.rsplit(".", 1)[-1], other), "note": note or None}
    if us_exchange:
        base["us_exchange"] = us_exchange
    if extra:
        base.update(extra)
    a, b = close.get(us), in_usd(close, other, cur.get(other))
    a, differ = us_closes(a, (sharadar or {}).get(us))
    if a is None or b is None:
        gone = us if a is None else other
        return base | {"why": f"Yahoo has no prices for {gone}" + ("" if gone == us or cur.get(other) else " (it doesn't say what currency it trades in)")}
    for s, sym in ((a, us), (b, other)):
        if (newest - s.index[-1]).days > STALE_DAYS:
            return base | {"why": f"{sym} has had no price since {s.index[-1].date()}"}
    d = pd.concat([a.rename("us"), b.rename("home")], axis=1, sort=True).dropna()
    if len(d) < min_days:
        return base | {"why": f"only {len(d)} days with prices on both, too few to know the usual gap"}
    ratio, bad = drop_bad_prints(d["us"] / d["home"])
    if differ is not None:
        ratio = ratio[ratio.index > differ]
    step = last_step(ratio.iloc[-SHOW_DAYS:]) if len(ratio) > 20 else None
    if step is not None:
        ratio = ratio[ratio.index >= step]
    if len(ratio) < 40:
        why = f"its share ratio changed on {step.date()}" if step is not None else f"Yahoo and Sharadar disagree on its US price up to {differ.date()}"
        return base | {"why": why + ", too recently to know the usual gap"}
    year = ratio.iloc[-USUAL_DAYS:]
    w = d.loc[year.index].resample("W-FRI").last().pct_change().dropna()
    corr = float(w["us"].corr(w["home"])) if len(w) > 10 else float("nan")
    if not corr >= MIN_CORR:
        return base | {"why": f"the two prices don't move together week to week (correlation {corr:.2f}), so one is probably a different share"}
    implied = float(year.median())
    if stated and abs(math.log(implied / stated)) <= math.log(1 + RATIO_SLACK):
        shares, how = stated, "stated"
    elif not stated and abs(math.log(implied / (n := min(NICE, key=lambda k: abs(math.log(implied / k)))))) <= math.log(1 + ROUND_SLACK):
        shares, how = n, "from prices"
    else:
        shares, how = implied, "unclear"                      # measured against its own usual level, which is then zero
    gap = ratio / shares - 1
    g = gap.iloc[-USUAL_DAYS:]
    usual, sd = float(g.median()), float(g.std())
    now = float(gap.iloc[-1])
    show = gap.iloc[-SHOW_DAYS:]
    return base | {"ratio": shares, "ratio_how": how, "stated": stated, "implied": implied, "corr": corr, "bad_prints": bad,
                   "step": str(step.date()) if step is not None and len(gap) < SHOW_DAYS else None,      # only where it cut the page's two years short
                   "differ": str(differ.date()) if differ is not None and len(gap) < SHOW_DAYS else None,
                   "checked": sharadar is not None and us in sharadar, "now": now, "on": str(gap.index[-1].date()),
                   "usual": usual, "sd": sd, "z": (now - usual) / sd if sd > 0 else None, "lo": float(g.quantile(.05)), "hi": float(g.quantile(.95)),
                   "last_us": str(a.index[-1].date()), "last_other": str(b.index[-1].date()), "days": len(gap), "series": show}


def companies() -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    """(name by US ticker, US ticker by normalized key, US exchange by normalized key) from the built lookup."""
    p = stockapp.DERIVED / "stock-lookup" / "site" / "index.json"
    try:
        d = json.loads(p.read_text())
    except (OSError, ValueError, KeyError):
        return {}, {}, {}
    nm = {r[0]: r[1] for r in d.get("list", [])}
    by_key = {us_key(t): t for t in nm}
    for k, t in (d.get("alias") or {}).items():
        if t in nm:
            by_key.setdefault(us_key(k), t)
    ex = {}
    q = stockapp.DERIVED / "stock-lookup" / "tickers.parquet"
    if q.is_file():
        import pyarrow.parquet as pq
        t = pq.read_table(q, columns=["ticker", "table", "isdelisted", "exchange"]).to_pandas()
        t = t[(t["table"] == "stocks") & (t["isdelisted"] == "N") & t["ticker"].notna()]
        for r in t.itertuples(index=False):
            ex.setdefault(us_key(r.ticker), r.exchange)
    return nm, by_key, ex


def names() -> dict[str, str]:
    return companies()[0]


def crypto_folder() -> pathlib.Path | None:
    try:
        return stockapp.newest("crypto-stocks/*/meta.json").parent
    except SystemExit:
        return None


def load_crypto(folder: pathlib.Path) -> tuple[list[tuple[dict, pd.Series]], dict]:
    """The crypto raw folder's listings: [(metadata, close series)] and its meta."""
    meta = json.loads((folder / "meta.json").read_text())
    out = []
    for p in meta.get("pairs", []):
        f = folder / p.get("file", "")
        if not f.is_file():
            continue
        x = pd.read_csv(f, parse_dates=["date"], index_col="date")
        s = x["close"].where(x["close"] > 0)
        if "volume" in x:
            s = s.where(~((x["volume"] == 0) & (s == s.shift())))
        out.append((p, s.dropna()))
    return out, meta


def crypto_pairs(items: list[tuple[dict, pd.Series]], by_key: dict[str, str], ex: dict[str, str],
                 sh: dict[str, pd.Series], newest: pd.Timestamp) -> list[dict]:
    """Crypto listings whose token maps to a US stock, one row per venue."""
    rows = []
    for p, s in items:
        us = by_key.get(p.get("us_key"))
        if not us or us not in sh or not p.get("other"):
            continue
        other = p["other"]
        rows.append(pair({other: s}, {other: "USD"}, p.get("group", "crypto"), us, other, 1.0, p.get("note") or "", newest,
                         sharadar={us: sh[us]}, exchange=p.get("exchange"), us_exchange=ex.get(us_key(us)),
                         extra={"issuer": p.get("issuer"), "venue": p.get("venue"), "kind": p.get("kind"), "crypto": True,
                                "book": p.get("book")},
                         min_days=MIN_DAYS_CRYPTO))
    return rows


def build(folder: pathlib.Path) -> dict:
    close, meta = load(folder)
    cfolder = crypto_folder()
    citems, cmeta = load_crypto(cfolder) if cfolder else ([], {})
    crypto_newest = max((s.index[-1] for _, s in citems if len(s)), default=None)
    newest = max([s.index[-1] for k, s in close.items() if not k.endswith("=X")]
                 + ([crypto_newest] if crypto_newest is not None else []))
    nm, by_key, ex = companies()
    crypto_us = sorted({by_key.get(p.get("us_key")) for p, _ in citems if by_key.get(p.get("us_key"))})
    sh = sharadar_closes(sorted({p[1] for p in meta["pairs"]} | set(crypto_us)))
    if not sh:
        print("warning: no Sharadar prices to check the US closes against (scripts/extract.py first)")
    rows = [pair(close, meta["currency"], *p, newest=newest, sharadar=sh,
                 us_exchange=ex.get(us_key(p[1]))) for p in meta["pairs"]]
    rows += crypto_pairs(citems, by_key, ex, sh, newest)
    shown = [r for r in rows if "why" not in r]
    days = sorted({d for r in shown for d in r["series"].index})[-SHOW_DAYS:]
    for r in shown:
        s = r.pop("series").reindex(days)
        r["gap"] = [None if pd.isna(v) else round(float(v) * 1e4) for v in s]           # basis points, on the shared days
    for r in rows:
        r["name"] = nm.get(r["us"])
    groups = dict(crosslist.GROUPS)
    for g, label in crypto_stocks.GROUPS.items():
        if any(r.get("group") == g for r in shown):
            groups[g] = label
    return {"built": stockapp.captured_now(), "folder": folder.name, "prices_to": str(days[-1].date()) if days else str(newest.date()),
            "days": [str(d.date()) for d in days], "groups": groups, "pairs": [clean(r) for r in shown],
            "left_out": [clean(r) for r in rows if "why" in r], "notes": cmeta.get("notes", [])}


def clean(r: dict) -> dict:
    def f(v):
        if isinstance(v, float):
            return None if not math.isfinite(v) else round(v, 5)
        if isinstance(v, dict):
            return {k: f(x) for k, x in v.items()}
        if isinstance(v, list):
            return [f(x) for x in v]
        return v
    return {k: f(v) for k, v in r.items()}


def main() -> None:
    try:
        folder = stockapp.newest("yahoo-crosslist/*/meta.json").parent
    except SystemExit:
        print("no cross-listed prices fetched yet (python scripts/fetch.py crosslist): the Arbitrage page will say so")
        return
    out = build(folder)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, separators=(",", ":"), allow_nan=False))
    tmp.rename(OUT)
    print(f"{len(out['pairs'])} pairs shown, {len(out['left_out'])} left out, prices to {out['prices_to']}: {OUT}")
    for r in out["left_out"]:
        print(f"  left out {r['us']} / {r['other']}: {r['why']}")


if __name__ == "__main__":
    main()
