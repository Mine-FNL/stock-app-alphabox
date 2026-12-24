"""The Liquidation heatmap page's data: stock perpetuals on crypto venues and listed options open interest on US stocks.

    python scripts/build_heatmap.py     # after build_stock_pages.py and build_short.py; writes data/derived/stock-lookup/site/heatmap.json

From the newest raw/liquidation-heatmap/<UTC time>/ folder (stockapp/liquidation_heatmap.py):
  hyperliquid.json, okx.json, binance.json, bybit.json, gate.json, bitget.json, kucoin.json, mexc.json
                    stock perpetuals: real open interest, mark/index prices, funding, max leverage, recent OKX liquidations
  floats.json.gz    Yahoo float shares for the liquid names (used by the short squeeze and gamma screens)
Tradfi option open interest comes from the newest raw/yahoo-options/*/chains.json.gz (stockapp/options.py), the same real
Yahoo chains as the Options screen: expiries up to 120 days, strikes within +/-25% of spot.
Also reads each company's `short` figures (scripts/build_short.py, FINRA) for tradfi rows and the short squeeze watch, whose
score blends short interest as a share of float, days to cover, the change in short interest and smaller float.

Crypto cells: estimated liquidation notional at each price move, as on mmflow.ai's cross-coin cascade map: open interest split
long/short by the venue's skew/funding proxy, then bucketed across mmflow's leverage mix capped at the venue's maximum leverage.
Tradfi cells: real listed-options open interest (dollar value of stock behind contracts whose strike the move reaches), since US
brokers do not publish per-stock margin balances. Every figure is labelled with its source on the page.
"""
import datetime as dt
import gzip
import json
import math
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import stockapp  # noqa: E402
from stockapp import gamma as G  # noqa: E402
from stockapp import liquidation_heatmap as LH  # noqa: E402

SITE = stockapp.DERIVED / "stock-lookup" / "site"


def clean(v):
    if type(v) is float:
        return float(f"{v:.5g}") if math.isfinite(v) else None
    if isinstance(v, dict):
        return {k: clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [clean(x) for x in v]
    return v


def newest_files() -> dict[str, pathlib.Path]:
    """Newest copy of each raw venue file (a venue can be fetched in a different run)."""
    out = {}
    for name in [f"{vid}.json" for vid in VENUE_ORDER]:
        found = sorted((stockapp.RAW / LH.DATASET).glob(f"*/{name}"))
        if found:
            out[name] = found[-1]
    return out


def newest_optional(pattern: str) -> pathlib.Path | None:
    found = sorted(stockapp.RAW.glob(pattern))
    return found[-1] if found else None


def read_json(path: pathlib.Path):
    try:
        if path.suffix == ".gz":
            return json.loads(gzip.decompress(path.read_bytes()))
        return json.loads(path.read_text())
    except (OSError, ValueError) as e:
        print(f"skipping {path}: {e}")
        return {}


def companies(site: pathlib.Path) -> dict[str, tuple[str, str]]:
    """normalised ticker key -> (site ticker, company name)."""
    ix = json.loads((site / "index.json").read_text())
    out = {}
    for row in ix.get("list") or []:
        t = str(row[0])
        out.setdefault(LH.key(t), (t, str(row[1]) if len(row) > 1 else t))
    return out


VENUE_ORDER = ["hyperliquid", "okx", "binance", "bybit", "gate", "bitget", "kucoin", "mexc"]


def crypto_rows(folder: pathlib.Path, names: dict[str, tuple[str, str]], paths: dict[str, pathlib.Path] | None = None) -> dict:
    """Rows keyed by company, with one record per crypto venue under v."""
    rows: dict[str, dict] = {}
    venues: list[dict] = []
    for vid in VENUE_ORDER:
        p = (paths or {}).get(f"{vid}.json") or (folder / f"{vid}.json")
        data = read_json(p)
        markets = data.get("markets") or []
        if not markets:
            continue
        venues.append({"id": vid, "name": LH.VENUE_NAMES.get(vid, vid.title()), "at": data.get("at") or ""})
        at_ms = int(LH._num(data.get("at_ms"), 0))
        for m in markets:
            base = str(m.get("base") or "")
            hit = names.get(LH.key(base))
            if not hit or base.upper() in LH.NON_STOCK:
                continue
            mark, oi_usd, max_lev = LH._num(m.get("mark")), LH._num(m.get("oi_usd")), LH._num(m.get("max_lev"))
            if not (mark > 0 and oi_usd > 0):
                continue
            funding = m.get("funding")
            ls = LH.long_share(mark, LH._num(m.get("oracle")), funding)
            t, name = hit
            rec = rows.setdefault(t, {"t": t, "name": name, "v": {}})
            buckets = LH.crypto_buckets(oi_usd, ls, max_lev)
            old = rec["v"].get(vid)
            if old:      # the same stock can have markets on several dexes of one venue (Hyperliquid): add them together
                total = old["oiUsd"] + oi_usd
                old["mark"] = round((old["mark"] * old["oiUsd"] + mark * oi_usd) / total, 5)
                old["longShare"] = round((old["longShare"] * old["oiUsd"] + ls * oi_usd) / total, 5)
                old["oiUsd"] = round(total, 2)
                old["oiShares"] = round(old["oiShares"] + LH._num(m.get("oi")), 5)
                old["maxLev"] = max(old["maxLev"] or 0, max_lev or 0) or None
                old["volUsd"] = round(LH._num(old.get("volUsd")) + LH._num(m.get("vol_usd")), 2)
                old["buckets"] = [round(a + b, 2) for a, b in zip(old["buckets"], buckets)]
                if "liq24h" in old:
                    liq = LH.recent_liquidations(m, at_ms) if at_ms else {"long": 0, "short": 0, "n": 0}
                    old["liq24h"] = {"long": round(old["liq24h"]["long"] + liq["long"], 2),
                                     "short": round(old["liq24h"]["short"] + liq["short"], 2), "n": old["liq24h"]["n"] + liq["n"]}
            else:
                row = {
                    "mark": round(mark, 5), "oiUsd": round(oi_usd, 2), "oiShares": round(LH._num(m.get("oi")), 5),
                    "maxLev": max_lev or None, "longShare": round(ls, 5), "funding": funding,
                    "volUsd": round(LH._num(m.get("vol_usd")), 2), "buckets": [round(x, 2) for x in buckets],
                }
                if m.get("liq") is not None:
                    liq = LH.recent_liquidations(m, at_ms) if at_ms else {"long": 0, "short": 0, "n": 0}
                    row["liq24h"] = {"long": round(liq["long"], 2), "short": round(liq["short"], 2), "n": liq["n"]}
                rec["v"][vid] = row
    venues.sort(key=lambda v: v["name"])
    return {"venues": venues, "rows": [rows[t] for t in sorted(rows)]}


def tradfi_rows(chains: dict, floats: dict, site: pathlib.Path, names: dict[str, tuple[str, str]]) -> dict:
    at = chains.get("at") or ""
    at_date = G.parse_at(at)
    tickers = chains.get("tickers") or {}
    fl = floats.get("tickers") or {}
    out = []
    max_expiry, short_dates = "", []
    for ticker, rec in tickers.items():
        spot = LH._num(rec.get("s"))
        if not (spot > 0 and at_date):
            continue
        strikes = G.strike_book(rec, at_date, max_days=120)
        if not strikes:
            continue
        hit = names.get(LH.key(ticker))
        if not hit:
            continue
        t, name = hit
        buckets = LH.option_buckets(spot, strikes)
        if not any(x > 0 for x in buckets):
            continue
        used = []
        for ex in rec.get("e") or []:
            try:
                exp = dt.date.fromisoformat(str(ex.get("d"))[:10])
            except ValueError:
                continue
            if 0 <= (exp - at_date).days <= 120:
                used.append(exp.isoformat())
        if used:
            max_expiry = max(max_expiry, max(used))
        opt_oi = sum(LH._num(r[1] if len(r) > 1 else 0) + LH._num(r[2] if len(r) > 2 else 0) for r in strikes) * 100 * spot
        float_shares = int(LH._num((fl.get(t) or fl.get(ticker) or {}).get("float"), 0)) or None
        short_shares = short_usd = short_pct = short_cover = short_chg = short_date = None
        cp = site / f"{t}.json"
        if cp.is_file():
            try:
                c = json.loads(cp.read_text())
                sh = c.get("short") or {}
                shares = LH._num(sh.get("shares"))
                if shares > 0:
                    short_shares = shares
                    short_usd = shares * spot
                    short_pct = sh.get("pct")
                    short_cover = sh.get("cover")
                    short_chg = sh.get("chg")
                    short_date = sh.get("date")
                    if short_date:
                        short_dates.append(short_date)
            except (OSError, ValueError):
                pass
        short_pct_float = short_shares / float_shares if short_shares and float_shares else None
        out.append({"t": t, "name": name, "spot": round(spot, 5), "optOi": round(opt_oi, 2),
                    "buckets": [round(x, 2) for x in buckets],
                    "floatShares": float_shares, "floatUsd": None if not (float_shares and spot > 0) else round(float_shares * spot, 2),
                    "shortShares": None if short_shares is None else round(short_shares, 3),
                    "shortUsd": None if short_usd is None else round(short_usd, 2),
                    "shortPct": short_pct, "shortPctFloat": None if short_pct_float is None else round(short_pct_float, 6),
                    "shortCover": short_cover, "shortChg": short_chg, "shortDate": short_date})
    out.sort(key=lambda r: -(r.get("optOi") or 0))
    add_squeeze_scores(out)
    return {"at": at, "maxExpiry": max_expiry or None,
            "shortAt": max(short_dates) if short_dates else None, "rows": out}


def rank_pct(vals: list[float], v: float) -> float:
    below = sum(1 for x in vals if x < v)
    equal = sum(1 for x in vals if x == v)
    return 100 * (below + .5 * equal) / len(vals)


def add_squeeze_scores(rows: list[dict]) -> None:
    """Short-squeeze chance score 0-100: 40% short interest as a share of float, 25% days to cover, 20% change in reported
    short interest since the previous FINRA report, 15% smaller float. Each factor is a percentile among the rows with
    reported short interest and a known float; rows missing those get no score."""
    pool = [r for r in rows if (r.get("shortShares") or 0) > 0 and (r.get("floatShares") or 0) > 0
            and r.get("shortPctFloat") is not None]
    ids = {id(r) for r in pool}
    if len(pool) < 2:
        for r in rows:
            r["squeezeScore"] = None
        return
    pct = [r["shortPctFloat"] for r in pool]
    cov = [LH._num(r.get("shortCover")) for r in pool]
    chg = [LH._num(r.get("shortChg")) for r in pool]
    inv_float = [-(r.get("floatUsd") or 0) for r in pool]
    for r in rows:
        if id(r) not in ids:
            r["squeezeScore"] = None
            continue
        score = (.4 * rank_pct(pct, r["shortPctFloat"]) + .25 * rank_pct(cov, LH._num(r.get("shortCover")))
                 + .2 * rank_pct(chg, LH._num(r.get("shortChg"))) + .15 * rank_pct(inv_float, -(r.get("floatUsd") or 0)))
        r["squeezeScore"] = round(score, 1)


def main() -> None:
    paths = newest_files()
    if not paths:
        print("no raw/liquidation-heatmap files: heatmap data left out")
        return
    ix = SITE / "index.json"
    if not ix.is_file():
        raise SystemExit(f"no {ix}: run scripts/build_stock_pages.py first")
    names = companies(SITE)
    crypto = crypto_rows(paths["hyperliquid.json"].parent if "hyperliquid.json" in paths else next(iter(paths.values())).parent,
                         names, paths)
    chain_path = newest_optional("yahoo-options/*/chains.json.gz")
    chains = read_json(chain_path) if chain_path else {}
    float_path = newest_optional(f"{LH.DATASET}/*/floats.json.gz")
    floats = read_json(float_path) if float_path else {}
    tradfi = tradfi_rows(chains, floats, SITE, names)
    if not crypto["rows"] and not tradfi["rows"]:
        print("no heatmap rows matched the companies on the site: heatmap left out")
        return
    at = max(p.parent.name for p in paths.values())
    payload = {"at": at, "moves": [{"m": m, "label": label} for m, label in LH.MOVES],
               "crypto": crypto, "tradfi": tradfi}
    (SITE / "heatmap.json").write_text(json.dumps(clean(payload), separators=(",", ":"), allow_nan=False))
    print(f"heatmap: {len(crypto['rows'])} companies with crypto perps ({', '.join(v['name'] for v in crypto['venues']) or 'none'}); "
          f"{len(tradfi['rows'])} with listed-option open interest")


if __name__ == "__main__":
    main()
