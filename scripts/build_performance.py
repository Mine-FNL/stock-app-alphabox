"""What has been doing well: factor baskets, sectors and industries over the past year, for the Rankings page (web/rankings.html).

    python scripts/build_performance.py        # after build_stock_pages.py; writes data/derived/stock-lookup/site/performance.json

Factor baskets are picked the way they could have been at the time. Every quarter each company is scored from only the prices and filings
public by that evening (build_stock_pages.company and rank, the page's own scores), and the best and worst fifths are held, in equal
amounts, from the NEXT close until the following quarter. Today's top scorers are never looked back on: a high momentum score means the
price has already risen, so their past returns would say nothing. Sectors and industries are weighted by market value, reset each quarter.

One bias stays: the raw extract holds only companies still listed today, so ones since bought out or delisted are missing.
This describes the past; it is not a signal or advice.
"""
import json
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

import build_stock_pages as pages
from build_stock_pages import DATA, LENSES, PEER_CAP

FLOOR = 2e9                    # factor baskets: the Rankings page's own default size
FIFTH, MIN_LENSES = .2, 5      # the average of all lenses needs five of the six, as on the page
GROUP_MIN = 5                  # companies a sector or industry needs
QUARTERS = 4


def calendar() -> tuple[pd.DatetimeIndex, pd.Series]:
    """The days both the stocks and the S&P 500 fund have a price, and the fund's total-return price on them."""
    d = pd.read_parquet(DATA / "sep.parquet", columns=["ticker", "date"], filters=[("ticker", "in", ["AAPL", "MSFT", "JPM"])])
    hedge = pd.read_csv(pages.stockapp.newest("yahoo-risk-funds/*/SPY.csv"), parse_dates=["date"]).set_index("date").adj_close.dropna()
    days = pd.DatetimeIndex(sorted(set(pd.to_datetime(d.date)) & set(hedge.index)))
    return days, hedge


def base(days: pd.DatetimeIndex, when: pd.Timestamp) -> int:
    """The last trading day on or before `when`."""
    return int(days.searchsorted(when, "right")) - 1


def spans(days: pd.DatetimeIndex) -> dict[str, int]:
    """Where each period starts: the close its return is measured from."""
    last = days[-1]
    off = {"1M": pd.DateOffset(months=1), "3M": pd.DateOffset(months=3), "6M": pd.DateOffset(months=6), "1Y": pd.DateOffset(years=1)}
    return {k: base(days, last - o) for k, o in off.items()} | {"YTD": base(days, pd.Timestamp(last.year - 1, 12, 31))}


def scored(day: pd.Timestamp) -> list[dict]:
    """Every company over PEER_CAP on `day`, from what was public that evening: its market value, sector and lens scores.
    Reads only the rows and companies the scores use; the result is the same as scoring everything."""
    iso = lambda years: f"{day - pd.DateOffset(months=round(12 * years)):%Y-%m-%d}"
    upto = lambda name, years, cols=None, more=(): pd.read_parquet(DATA / name, columns=cols, filters=[("date", ">=", iso(years)), ("date", "<=", f"{day:%Y-%m-%d}"), *more])
    t = pd.read_parquet(pages.TICKERS)
    t = t[(t.table == "stocks") & (t.isdelisted == "N") & t.ticker.notna()].drop_duplicates("ticker")
    t["currency"] = "USD"                     # only shown on a company's own page
    t = t.astype(object).where(t.notna(), None)
    f = upto("sf1.parquet", 5, more=[("dimension", "in", ["ARQ", "ART"])])             # the scores use quarters and twelve-month totals
    # company() takes the latest market value in DAILY, or else the one in the latest filing
    value = upto("daily.parquet", 5, ["ticker", "date", "marketcap"]).dropna().sort_values("date").groupby("ticker").marketcap.last() * 1e6
    art = f[f.dimension == "ART"].sort_values(["reportperiod", "date"]).drop_duplicates("ticker", keep="last").set_index("ticker").marketcap
    value = value.combine_first(art)
    large = sorted(value.index[value >= PEER_CAP])
    f = f[f.ticker.isin(large)]
    f = f.astype({c: object for c in f.columns if not pd.api.types.is_float_dtype(f[c])})        # plain strings: far quicker to turn into records
    only = [("ticker", "in", large)]
    px, dy = upto("sep.parquet", 2.2, ["ticker", "date", "close", "closeadj", "volume"], only), upto("daily.parquet", 2 / 12, None, only)
    for x in (f, px, dy):
        x["date"] = pd.to_datetime(x["date"])
        x.sort_values(["ticker", "date"], inplace=True)
    f["reportperiod"] = pd.to_datetime(f["reportperiod"])
    F, P, D = ({k: g for k, g in x.groupby("ticker")} for x in (f, px, dy))
    ev = pd.DataFrame({"date": pd.to_datetime([]), "eventcodes": []})
    spy = calendar()[1][:day]
    all_ = {}
    for r in t.to_dict("records"):
        k = r["ticker"]
        if k in F and k in P and (day - P[k].date.iloc[-1]).days < 10:
            c = pages.company(r, F[k], P[k], D.get(k, dy.iloc[:0]), ev, spy, history=False)
            if c:
                all_[k] = c
    pages.rank(all_, peers=False)
    return [{"t": k, "cap": c["cap"], "sector": c["sector"], "industry": c["industry"], "lens": c["lens"]} for k, c in all_.items() if (c["cap"] or 0) >= PEER_CAP]


def standing(day: pd.Timestamp) -> list[dict]:
    """Every company over PEER_CAP with a price and accounts on `day`: its market value, sector and industry, with no scores."""
    t = pd.read_parquet(pages.TICKERS, columns=["table", "ticker", "isdelisted", "sector", "industry"])
    t = t[(t.table == "stocks") & (t.isdelisted == "N") & t.ticker.notna()].drop_duplicates("ticker").set_index("ticker")
    since = lambda n: [("date", ">=", f"{day - pd.Timedelta(days=n):%Y-%m-%d}"), ("date", "<=", f"{day:%Y-%m-%d}")]
    cap = pd.read_parquet(DATA / "daily.parquet", columns=["ticker", "date", "marketcap"], filters=since(60)).dropna().sort_values("date").groupby("ticker").marketcap.last() * 1e6
    priced = set(pd.read_parquet(DATA / "sep.parquet", columns=["ticker"], filters=since(9)).ticker)
    filed = set(pd.read_parquet(DATA / "sf1.parquet", columns=["ticker"], filters=[("dimension", "=", "ART"), ("date", "<=", f"{day:%Y-%m-%d}")]).ticker)
    return [{"t": k, "cap": float(v), "sector": t.sector[k], "industry": t.industry[k]} for k, v in cap.items() if v >= PEER_CAP and k in t.index and k in priced and k in filed]


def fifths(rows: list[dict], lens: str, i: int) -> tuple[list[str], list[str]]:
    """The best and worst fifths of the companies over FLOOR on a lens (or "all", the average of the six); i: 0 against peers, 1 against the market."""
    def score(r):
        v = [r["lens"][z][i] for z in LENSES if r["lens"][z][i] is not None]
        return (sum(v) / len(v) if len(v) >= MIN_LENSES else None) if lens == "all" else r["lens"][lens][i]
    have = sorted(((score(r), r["cap"], r["t"]) for r in rows if r["cap"] >= FLOOR and score(r) is not None), reverse=True)
    n = int(len(have) * FIFTH)
    return [x[2] for x in have[:n]], [x[2] for x in have[-n:]] if n else []


def line(px: np.ndarray, starts: list[int], held: list[dict[int, float]]) -> np.ndarray | None:
    """One unit through time. px: prices, a row per day, gaps already carried forward; held[k]: column -> amount, bought at the close of
    starts[k] and left alone until the next start. None when a quarter holds nothing."""
    out, level = np.full(len(px), np.nan), 1.0
    for k, (a, w) in enumerate(zip(starts, held)):
        z = starts[k + 1] if k + 1 < len(starts) else len(px) - 1
        cols = [c for c in w if px[a, c] > 0]
        if not cols:
            return None
        amount = np.array([w[c] for c in cols], float)
        out[a:z + 1] = level * (px[a:z + 1, cols] / px[a, cols] @ (amount / amount.sum()))
        level = out[z]
    return out


def main() -> None:
    days, hedge = calendar()
    P = spans(days)
    last = days[-1]
    starts = sorted({base(days, last - pd.DateOffset(months=3 * q)) for q in range(1, QUARTERS + 1)})
    formed = [days[i - 1] for i in starts]                    # scored the evening before the close they're bought at
    with ProcessPoolExecutor(2) as pool:
        # two at a time: the refresh runner has 7.7 GB
        old = list(pool.map(scored, formed))
    now = standing(last)
    s0 = starts[0]
    names = sorted({r["t"] for rows in (*old, now) for r in rows})
    col = {t: i for i, t in enumerate(names)}
    px = pd.read_parquet(DATA / "sep.parquet", columns=["ticker", "date", "closeadj"], filters=[("date", ">=", f"{days[s0] - pd.Timedelta(days=10):%Y-%m-%d}"), ("date", "<=", f"{last:%Y-%m-%d}")])
    px["date"] = pd.to_datetime(px["date"])
    wide = px.dropna().pivot(index="date", columns="ticker", values="closeadj").reindex(columns=names).ffill(limit=10).reindex(days[s0:]).ffill()
    M, at0 = wide.to_numpy(float), [s - s0 for s in starts]
    P = {k: v - s0 for k, v in P.items()}
    if min(P.values()) < 0:
        raise SystemExit(f"a period starts before the first basket: {P}")
    spy = (hedge.reindex(days[s0:]) / hedge[days[s0]]).to_numpy()

    factors = {}
    for z in ("all", *LENSES):
        factors[z] = {}
        for i, name in enumerate(("peer", "all")):
            sets = [fifths(rows, z, i) for rows in old]
            factors[z][name] = {side: line(M, at0, [{col[t]: 1.0 for t in s[j]} for s in sets]) for j, side in enumerate(("top", "bottom"))} | {"n": len(sets[-1][0])}

    def groups(level: str) -> list[dict]:
        out = []
        for g in sorted({r[level] for r in now if r[level]}):
            mine = [r for r in now if r[level] == g]
            sets = [{col[r["t"]]: r["cap"] for r in rows if r[level] == g} for rows in old]
            if min(len(mine), *(len(s) for s in sets)) < GROUP_MIN:
                continue
            v = line(M, at0, sets)
            if v is None:
                continue
            big, cols = max(mine, key=lambda r: r["cap"]), [col[r["t"]] for r in mine]
            each = {k: (M[-1, cols] / M[a, cols] - 1) for k, a in P.items()}
            each = {k: x[np.isfinite(x)] for k, x in each.items()}
            out.append({"name": g, "sector": mine[0]["sector"], "n": len(mine), "big": [big["t"], big["cap"] / sum(r["cap"] for r in mine)], "v": v,
                        "mid": {k: float(np.median(x)) if len(x) else None for k, x in each.items()},
                        "ahead": {k: float((x > spy[-1] / spy[P[k]] - 1).mean()) if len(x) else None for k, x in each.items()}})
        return out

    out = {"dates": [f"{d:%Y-%m-%d}" for d in days[s0:]], "from": P, "formed": [f"{d:%Y-%m-%d}" for d in formed], "floor": FLOOR, "group_floor": PEER_CAP,
           "spy": spy, "factors": factors, "sectors": groups("sector"), "industries": groups("industry")}
    plain = lambda v: {k: plain(x) for k, x in v.items()} if isinstance(v, dict) else [plain(x) for x in v] if isinstance(v, (list, tuple, np.ndarray)) else v
    tmp = DATA / "site/performance.json.tmp"
    tmp.write_text(json.dumps(pages.clean(plain(out)), separators=(",", ":"), allow_nan=False))
    tmp.rename(DATA / "site/performance.json")
    print(f"7 factors, {len(out['sectors'])} sectors, {len(out['industries'])} industries; {out['dates'][0]} to {out['dates'][-1]}, baskets of {', '.join(out['formed'])}")


if __name__ == "__main__":
    sys.exit(main())
