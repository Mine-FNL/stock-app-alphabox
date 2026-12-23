"""The price histories behind the Portfolio Risk page (web/risk.html): one small file of daily returns per asset, and an index.

    python scripts/fetch.py factors            # the standard factors, free, monthly
    python scripts/fetch.py funds              # funds, BTC and ETH, free
    python scripts/build_risk_data.py          # writes data/derived/risk-page/site/ (after scripts/extract.py)
    scripts/deploy.sh risk-data                # puts them on the server

A full risk breakdown of a pasted or imported portfolio, to the usual quant standards. The page does the sums in the browser, so a
portfolio never reaches the server. This describes risk; it is not a signal or advice.

Stocks come from the RAW Sharadar SEP file (every listed company and ADR); funds and coins from Yahoo.
Returns include dividends and splits. Every series sits on one calendar, the days US stocks traded, so a coin's weekend move lands on
Monday. The return after a gap covers the whole gap. A day without a price is marked missing, never zero.
"""
import base64
import json
import pathlib
import shutil
import sys

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import stockapp  # noqa: E402
from stockapp import french, sharadar  # noqa: E402

OUT = stockapp.DERIVED / "risk-page"
TICKERS = stockapp.DERIVED / "stock-lookup/tickers.parquet"
CAPS = stockapp.DERIVED / "stock-lookup/daily.parquet"
START = "2007-05-01"                      # HYG, the credit factor's fund, starts in April 2007
MISSING, MIN_DAYS = -32768, 60
GROUP = {"Bonds": "AGG BND TLT IEF IEI SHY BIL SGOV LQD HYG JNK TIP MUB EMB BNDX VCIT VCSH GOVT TLH TMF TBT",
         "Commodities": "GLD IAU SLV USO DBC PDBC UNG CPER", "Crypto": "BTC-USD ETH-USD IBIT", "Currencies": "UUP FXE FXY FXB",
         "Volatility": "VXX SVXY UVXY", "Managed futures": "DBMF KMLM", "Technology": "XLK SMH SOXX", "Energy": "XLE XOP", "Utilities": "XLU",
         "Financial Services": "XLF KRE KBE", "Industrials": "XLI ITA", "Consumer Defensive": "XLP", "Consumer Cyclical": "XLY XHB ITB XRT",
         "Healthcare": "XLV XBI IBB", "Basic Materials": "XLB GDX GDXJ", "Real Estate": "XLRE VNQ IYR", "Communication Services": "XLC"}
GROUP = {t: g for g, ts in GROUP.items() for t in ts.split()}
NAME = {"BTC-USD": "Bitcoin", "ETH-USD": "Ether", "SPY": "S&P 500 fund (SPDR)", "IVV": "S&P 500 fund (iShares)", "VOO": "S&P 500 fund (Vanguard)",
        "VTI": "US total market fund", "QQQ": "Nasdaq-100 fund", "IWM": "Russell 2000 fund", "ACWI": "World stocks fund", "EFA": "Developed markets ex-US fund",
        "EEM": "Emerging markets fund", "AGG": "US bond market fund", "TLT": "20+ year Treasury fund", "IEF": "7-10 year Treasury fund", "SHY": "1-3 year Treasury fund",
        "LQD": "Investment grade corporate bond fund", "HYG": "High yield bond fund", "GLD": "Gold fund", "SLV": "Silver fund", "VNQ": "US real estate fund", "DBC": "Commodities fund"}
ALIAS = {"BTC": "BTC-USD", "BTCUSD": "BTC-USD", "ETH": "ETH-USD", "ETHUSD": "ETH-USD", "XBT": "BTC-USD"}


newest = stockapp.newest


def stocks() -> tuple[pd.DataFrame, pathlib.Path]:
    """Daily prices of every company still listed: the raw SEP snapshot plus any newer daily fetches (stockapp.sharadar.stream)."""
    parts_ = stockapp.sharadar_parts("sep")
    t = pd.read_parquet(TICKERS, columns=["table", "ticker", "isdelisted"])
    names = pa.array(sorted(set(t[(t.table == "stocks") & (t.isdelisted == "N")].ticker.dropna())))
    keep = ["ticker", "date", "close", "closeadj", "volume"]
    types = lambda cols: {c: pa.string() if c in ("ticker", "date") else pa.float64() for c in cols if c in keep}
    parts = list(sharadar.stream("sep", keep, types, lambda b: b.filter(pc.and_(pc.is_in(b["ticker"], value_set=names), pc.greater_equal(b["date"], "2007-04-20")))))
    src = parts_[-1]["files"][0] if len(parts_) == 1 and len(parts_[0]["files"]) == 1 else parts_[-1]["folder"]
    d = pa.concat_tables(parts).to_pandas()
    d["date"] = pd.to_datetime(d["date"])
    return d.sort_values(["ticker", "date"]), src


def pack(r: np.ndarray) -> dict:
    """Returns as base64 16-bit steps of `k`, from day `s` of the calendar; None where there are too few days."""
    live = np.flatnonzero(np.isfinite(r))
    if len(live) < MIN_DAYS:
        return None
    a, z = live[0], live[-1] + 1
    x = r[a:z]
    k = max(float(np.nanmax(np.abs(x))), 1e-6) / 32000
    q = np.where(np.isfinite(x), np.round(np.nan_to_num(x) / k), MISSING).astype("<i2")
    return {"s": int(a), "k": k, "n": len(live), "r": base64.b64encode(q.tobytes()).decode()}


def on(calendar: pd.DatetimeIndex, px: pd.Series) -> np.ndarray:
    """Total returns on the calendar's days, from the last price before each. The calendar's first day only starts the series."""
    p = px[px > 0]
    p = p[~p.index.duplicated(keep="last")].reindex(calendar)
    held = p.ffill()
    return (p / held.shift(1) - 1).to_numpy()


def build(d: pd.DataFrame, funds: dict[str, pd.DataFrame], ff: pd.DataFrame, info: pd.DataFrame, caps: dict[str, float]) -> tuple[dict, dict[str, dict]]:
    """The index and each asset's file. Everything ends on the last day both the stocks and the funds have."""
    end = min(d.date.max(), funds["SPY"].index.max())
    cal = funds["SPY"].index[(funds["SPY"].index >= "2007-04-30") & (funds["SPY"].index <= end)]
    assets, files, dropped = [], {}, []

    def add(t, name, sector, industry, kind, close, adj, volume, cap):
        f = pack(on(cal, adj)[1:])
        if f is None or (cal[-1] - close.dropna().index[-1]).days > 10:
            dropped.append(t)
            return
        v = (close * volume).reindex(cal).iloc[-63:].median()
        files[t] = f
        assets.append([t, name, sector, industry, kind, cap, round(float(close.dropna().iloc[-1]), 4), float(v) if v > 0 else None, f["n"]])
    for t, g in d[d.date <= end].groupby("ticker", sort=False):
        g = g.set_index("date")
        i = info.loc[t]
        add(t, i["name"], i.sector or "Unknown", i.industry or "Unknown", "stock", g.close, g.closeadj, g.volume, caps.get(t))
    for t, g in funds.items():
        g = g[g.index <= end]
        crypto = t in ("BTC-USD", "ETH-USD")
        # a coin's volume is already in dollars on Yahoo
        add(t, NAME.get(t, f"{t} fund"), GROUP.get(t, "Stock funds"), "Coin" if crypto else "Fund", "crypto" if crypto else "fund", g.close, g.adj_close, g.volume / g.close if crypto else g.volume, None)
    days = cal[1:]
    ief, hyg = (on(cal, funds[t].adj_close)[1:] for t in ("IEF", "HYG"))
    f = ff.reindex(days)
    rf = f.RF.ffill().to_numpy()                       # French's file ends weeks before the prices: the last T-bill rate carries on
    cols = {c: f[c].to_numpy() for c in ("MKT", "SMB", "HML", "RMW", "CMA", "MOM")} | {"RATES": ief - rf, "CREDIT": hyg - ief}
    whole = np.isfinite(np.column_stack(list(cols.values()))).all(1)
    stop = int(np.flatnonzero(whole)[-1]) + 1
    if not whole[:stop].all():
        raise SystemExit(f"the factors miss {int((~whole[:stop]).sum())} days before they end, first {days[np.flatnonzero(~whole)[0]].date()}")
    sector = {}
    for a in assets:
        if a[4] == "stock" and a[5] and info.loc[a[0]].category.startswith("Domestic Common Stock"):
            sector[a[2]] = sector.get(a[2], 0) + a[5]
    total = sum(sector.values())
    b64 = lambda x, k=1e-6: base64.b64encode(np.round(x / k).astype("<i4").tobytes()).decode()
    index = {"prices": f"{days[-1]:%Y-%m-%d}", "factors_to": f"{days[stop - 1]:%Y-%m-%d}", "dates": [f"{x:%Y%m%d}" for x in days], "stop": stop,
             "rf": b64(rf), "factors": {k: b64(v[:stop]) for k, v in cols.items()}, "market": {k: v / total for k, v in sorted(sector.items(), key=lambda z: -z[1])},
             "alias": ALIAS, "assets": sorted(assets, key=lambda a: -(a[5] or (1e13 if a[4] != "stock" else 0))), "dropped": len(dropped)}
    return index, files


# The price files go out in bundles, not one per asset: Cloudflare's free plan serves at most 20,000 files a site, and one file
# per asset (6,000+) beside the stock pages' two per company crowded it. Each asset sits in bundle p/<shard>.json under its
# ticker; web/risk-run.js (file) works out the same shard from the index's "shards". Change the hash in both places or neither.
SHARDS = 1024


def shard(ticker: str, n: int = SHARDS) -> int:
    """FNV-1a (32-bit) of the ticker's UTF-8 bytes, mod n."""
    h = 0x811C9DC5
    for b in ticker.encode():
        h = ((h ^ b) * 0x01000193) & 0xFFFFFFFF
    return h % n


def main() -> None:
    d, src = stocks()
    folder = newest("yahoo-risk-funds/*/SPY.csv").parent
    funds = {p.stem: pd.read_csv(p, parse_dates=["date"]).set_index("date") for p in sorted(folder.glob("*.csv"))}
    ffolder = newest("french-factors/*/*.zip").parent
    t = pd.read_parquet(TICKERS)
    info = t[(t.table == "stocks") & (t.isdelisted == "N") & t.ticker.notna()].drop_duplicates("ticker").set_index("ticker")
    info = info.astype(object).where(info.notna(), None)
    recent = (d.date.max() - pd.Timedelta(days=45)).strftime("%Y-%m-%d")        # each company's latest market value
    c = pd.read_parquet(CAPS, columns=["ticker", "date", "marketcap"], filters=[("date", ">=", recent)]).dropna().sort_values("date").groupby("ticker").marketcap.last()
    d = d[~d.ticker.isin(funds)]
    index, files = build(d, funds, french.daily(ffolder), info, (c * 1e6).to_dict())
    index["sources"] = [str(p.relative_to(stockapp.DATA)) for p in (src, folder, ffolder)]
    new = OUT / "site.new"
    shutil.rmtree(new, ignore_errors=True)
    new.mkdir(parents=True)
    index["shards"] = SHARDS
    packs: dict[int, dict] = {}
    for k, v in files.items():
        packs.setdefault(shard(k), {})[k] = v
    (new / "p").mkdir()
    for n, v in packs.items():
        (new / "p" / f"{n}.json").write_text(json.dumps(v, separators=(",", ":"), allow_nan=False))
    (new / "index.json").write_text(json.dumps(index, separators=(",", ":"), allow_nan=False))
    shutil.rmtree(OUT / "site", ignore_errors=True)
    new.rename(OUT / "site")
    print(f"{len(files)} assets in {len(packs)} bundles, {index['dropped']} left out for too little or stale history; prices to {index['prices']}, factors to {index['factors_to']}")


if __name__ == "__main__":
    main()
