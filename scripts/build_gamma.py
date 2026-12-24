"""The Gamma squeeze page's data: real listed option open interest and implied volatility turned into dealer gamma.

    python scripts/build_gamma.py     # after build_stock_pages.py and build_short.py; writes site/gamma.json

Reads the newest raw/yahoo-options/*/chains.json.gz (stockapp/options.py: real strikes, open interest and implied volatility
per expiry from Yahoo) and the newest raw/liquidation-heatmap/*/floats.json.gz (Yahoo float shares). For each company with a
chain, sums Black-Scholes gamma (r = 4%) per strike for expiries up to 60 days: dollars of stock a delta hedger would need
to buy or sell per 1% move. Calls and puts are shown separately; net is calls less puts (a model convention, not dealer data).

Gamma squeeze chance score 0-100, each factor a percentile among the scored rows:
    35% call gamma dollars per 1% move as a share of float value
    30% near-spot call open interest ((strikes within +/-10% of spot) x 100 / float shares)
    20% short interest as a share of float (FINRA)
    15% days to cover (FINRA)
Missing short interest scores zero on those two factors rather than dropping a gamma setup.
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
MAX_DAYS = 60
NEAR = .10


def clean(v):
    if type(v) is float:
        return float(f"{v:.5g}") if math.isfinite(v) else None
    if isinstance(v, dict):
        return {k: clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [clean(x) for x in v]
    return v


def read_json(path: pathlib.Path | None):
    if not path:
        return {}
    try:
        if path.suffix == ".gz":
            return json.loads(gzip.decompress(path.read_bytes()))
        return json.loads(path.read_text())
    except (OSError, ValueError) as e:
        print(f"skipping {path}: {e}")
        return {}


def newest(pattern: str) -> pathlib.Path | None:
    found = sorted(stockapp.RAW.glob(pattern))
    return found[-1] if found else None


def companies(site: pathlib.Path) -> dict[str, tuple[str, str]]:
    ix = json.loads((site / "index.json").read_text())
    out = {}
    for row in ix.get("list") or []:
        t = str(row[0])
        out.setdefault(LH.key(t), (t, str(row[1]) if len(row) > 1 else t))
    return out


def rank_pct(vals: list[float], v: float) -> float:
    below = sum(1 for x in vals if x < v)
    equal = sum(1 for x in vals if x == v)
    return 100 * (below + .5 * equal) / len(vals)


def gamma_rows(chains: dict, floats: dict, site: pathlib.Path, names: dict[str, tuple[str, str]]) -> dict:
    at = chains.get("at") or ""
    at_date = G.parse_at(at)
    if not at_date:
        return {"at": at, "rows": []}
    fl = floats.get("tickers") or {}
    out = []
    for ticker, rec in (chains.get("tickers") or {}).items():
        hit = names.get(LH.key(ticker))
        if not hit:
            continue
        spot = LH._num(rec.get("s"))
        if spot <= 0:
            continue
        gg = G.chain_gamma(rec, at_date, max_days=MAX_DAYS, near=NEAR)
        if not gg or not (gg.get("callOi") or 0):
            continue
        t, name = hit
        fl_rec = fl.get(t) or fl.get(ticker) or {}
        float_shares = int(LH._num(fl_rec.get("float"), 0)) or None
        float_usd = float_shares * spot if float_shares else None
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
            except (OSError, ValueError):
                pass
        short_pct_float = short_shares / float_shares if short_shares and float_shares else None
        call_gamma, put_gamma = gg.get("callGamma") or 0.0, gg.get("putGamma") or 0.0
        gamma_intensity = call_gamma / float_usd if float_usd else None
        near_pct_float = gg["callOiNear"] * 100 / float_shares if float_shares else None
        out.append({
            "t": t, "name": name, "spot": round(spot, 5),
            "floatShares": float_shares, "floatUsd": None if float_usd is None else round(float_usd, 2),
            "callOi": gg.get("callOi"), "putOi": gg.get("putOi"), "callOiNear": gg.get("callOiNear"),
            "callOiNearPctFloat": None if near_pct_float is None else round(near_pct_float, 6),
            "callPutRatio": None if not gg.get("putOi") else round(gg["callOi"] / gg["putOi"], 5),
            "callGamma": round(call_gamma, 2), "putGamma": round(put_gamma, 2), "netGamma": round(gg.get("netGamma") or 0, 2),
            "gammaIntensity": None if gamma_intensity is None else round(gamma_intensity, 8),
            "callWall": gg.get("callWall"), "putWall": gg.get("putWall"),
            "shortShares": None if short_shares is None else round(short_shares, 3),
            "shortUsd": None if short_usd is None else round(short_usd, 2),
            "shortPctFloat": None if short_pct_float is None else round(short_pct_float, 6),
            "shortCover": short_cover, "shortChg": short_chg, "shortDate": short_date,
            "strikes": gg.get("strikes") or [],
        })
    add_gamma_scores(out)
    out.sort(key=lambda r: -(r.get("gammaScore") or 0))
    max_expiry = ""
    for rec in (chains.get("tickers") or {}).values():
        for ex in rec.get("e") or []:
            try:
                exp = dt.date.fromisoformat(str(ex.get("d"))[:10])
            except ValueError:
                continue
            if 0 <= (exp - at_date).days <= MAX_DAYS:
                max_expiry = max(max_expiry, exp.isoformat())
    return {"at": at, "maxExpiry": max_expiry or None, "maxDays": MAX_DAYS, "rows": out}


def add_gamma_scores(rows: list[dict]) -> None:
    pool = [r for r in rows if r.get("floatShares") and r.get("gammaIntensity") is not None and (r.get("callGamma") or 0) > 0]
    ids = {id(r) for r in pool}
    if len(pool) < 2:
        for r in rows:
            r["gammaScore"] = None
        return
    gi = [r["gammaIntensity"] for r in pool]
    near = [LH._num(r.get("callOiNearPctFloat")) for r in pool]
    short = [LH._num(r.get("shortPctFloat")) for r in pool]
    cov = [LH._num(r.get("shortCover")) for r in pool]
    for r in rows:
        if id(r) not in ids:
            r["gammaScore"] = None
            continue
        score = (.35 * rank_pct(gi, r["gammaIntensity"]) + .30 * rank_pct(near, LH._num(r.get("callOiNearPctFloat")))
                 + .20 * rank_pct(short, LH._num(r.get("shortPctFloat"))) + .15 * rank_pct(cov, LH._num(r.get("shortCover"))))
        r["gammaScore"] = round(score, 1)


def main() -> None:
    ix = SITE / "index.json"
    if not ix.is_file():
        raise SystemExit(f"no {ix}: run scripts/build_stock_pages.py first")
    chain_path = newest("yahoo-options/*/chains.json.gz")
    if not chain_path:
        print("no raw/yahoo-options chains: gamma data left out")
        return
    chains = read_json(chain_path)
    floats = read_json(newest(f"{LH.DATASET}/*/floats.json.gz"))
    names = companies(SITE)
    data = gamma_rows(chains, floats, SITE, names)
    if not data["rows"]:
        print("no gamma rows matched the companies on the site: gamma data left out")
        return
    (SITE / "gamma.json").write_text(json.dumps(clean(data), separators=(",", ":"), allow_nan=False))
    print(f"gamma: {len(data['rows'])} companies with listed options and gamma; top score {data['rows'][0]['gammaScore']}")


if __name__ == "__main__":
    main()
