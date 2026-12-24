"""Option chains and crypto perpetual data for the Options screen of a company's page (web/options.js), and the market-wide
options activity feed on the home page.

    python scripts/build_options.py     # after build_stock_pages.py; writes data/derived/stock-lookup/site/options/<first character>.json
                                        # and adds "flow" to data/derived/stock-lookup/site/index.json

Real option quotes come from the newest raw/yahoo-options/ folder (stockapp/options.py): per ticker its spot and, per expiry,
compact rows of [strike, bid, ask, last, volume, open interest, implied volatility] for calls and puts. Crypto perpetuals come
from the newest raw/crypto-perps/ folder (stockapp/crypto_perps.py): OKX's stock perpetual markets and recent liquidation
orders, and Hyperliquid's xyz stock perpetual snapshot. Only companies on the site are written, bundled by first letter so the
website stays inside Cloudflare's file limit. When either source is missing its part is simply left out: the page prices
options from the stock's own history and says so. The same chains also give the home page its "flow" feed: estimated premium by
company, the largest contracts, and contracts whose volume is high against open interest (stockapp.options.flow_feed).
"""
import gzip
import json
import math
import pathlib
import shutil
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import stockapp  # noqa: E402
from stockapp import options as opt  # noqa: E402

SITE = stockapp.DERIVED / "stock-lookup" / "site"


def clean(v):
    if type(v) is float:
        return float(f"{v:.5g}") if math.isfinite(v) else None
    if isinstance(v, dict):
        return {k: clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [clean(x) for x in v]
    return v


def newest_json(pattern: str) -> dict:
    found = sorted(stockapp.RAW.glob(pattern))
    if not found:
        return {}
    p = found[-1]
    try:
        if p.suffix == ".gz":
            return json.loads(gzip.decompress(p.read_bytes()))
        return json.loads(p.read_text())
    except (OSError, ValueError) as e:
        print(f"skipping {p}: {e}")
        return {}


def option_part(chain: dict | None, at: str) -> dict | None:
    if not chain or not chain.get("s"):
        return None
    exps = [{"d": x["d"], "c": x.get("c") or [], "p": x.get("p") or []} for x in chain.get("e") or [] if x.get("c") or x.get("p")]
    if not exps:
        return None
    return {"at": at, "s": chain["s"], "e": exps}


def perp_part(t: str, okx_at: str, okx: dict | None, hl_at: str, hl: dict | None) -> dict | None:
    out = {}
    ok = (okx or {}).get(t)
    if ok:
        liq = [[int(x[0]), x[1], x[2], str(x[3]), str(x[4])] for x in (ok.get("liquidations") or [])]
        out["okx"] = {"at": okx_at, "inst": ok.get("inst"), "last": ok.get("last"), "open24": ok.get("open24"),
                      "high24": ok.get("high24"), "low24": ok.get("low24"), "vol24": ok.get("vol24"), "vol24Base": ok.get("vol24_base"),
                      "oi": ok.get("oi"), "oiUsd": ok.get("oi_usd"), "funding": ok.get("funding"), "maxLev": ok.get("max_lev"),
                      "ts": ok.get("ts"), "liq": liq}
    h = (hl or {}).get(t)
    if h:
        out["hl"] = {"at": hl_at, **h}
    return out or None


def bundle(chains: dict, okx: dict, hl: dict, listed: list[str]) -> dict[str, dict]:
    """{letter: {ticker: record}} for the listed companies that have quotes or perpetuals."""
    ct = chains.get("tickers") or {}
    cat = chains.get("at") or ""
    om = okx.get("markets") or {}
    oat = okx.get("at") or ""
    hm = hl.get("markets") or {}
    hat = hl.get("at") or ""
    files: dict[str, dict] = {}
    for t in listed:
        rec = {}
        op = option_part(ct.get(t), cat)
        if op:
            rec.update(op)
        pp = perp_part(t, oat, om, hat, hm)
        if pp:
            rec["perp"] = pp
        if rec:
            key = t[0].upper() if t and t[0].isalnum() else "0"
            files.setdefault(key, {})[t] = rec
    return files


def write_flow(flow: dict) -> None:
    """Store the market-wide options activity feed in index.json for the home page (scripts/build_options.py)."""
    p = SITE / "index.json"
    ix = json.loads(p.read_text())
    ix["flow"] = clean(flow) if flow.get("n") else None
    p.write_text(json.dumps(ix, separators=(",", ":"), allow_nan=False))


def main() -> None:
    ix_path = SITE / "index.json"
    if not ix_path.is_file():
        raise SystemExit(f"no {ix_path}: run scripts/build_stock_pages.py first")
    listed = [r[0] for r in json.loads(ix_path.read_text())["list"]]
    chains = newest_json("yahoo-options/*/chains.json.gz")
    flow = opt.flow_feed(chains, listed) if chains else {}
    okx = newest_json("crypto-perps/*/okx.json")
    hl = newest_json("crypto-perps/*/hyperliquid.json")
    files = bundle(chains, okx, hl, listed)
    out = SITE / "options.new"
    shutil.rmtree(out, ignore_errors=True)
    if not files:
        shutil.rmtree(SITE / "options", ignore_errors=True)
        write_flow(flow)
        print("no option chains or perpetual data stored: options bundles left out")
        return
    out.mkdir(parents=True)
    for key, obj in files.items():
        (out / f"{key}.json").write_text(json.dumps(clean(obj), separators=(",", ":"), allow_nan=False))
    shutil.rmtree(SITE / "options", ignore_errors=True)
    out.rename(SITE / "options")
    write_flow(flow)
    with_quotes = sum("e" in x for f in files.values() for x in f.values())
    with_perps = sum("perp" in x for f in files.values() for x in f.values())
    print(f"{len(files)} option bundle{'s' if len(files) != 1 else ''}: {with_quotes} companies with market quotes, {with_perps} with perpetual data"
          + (f"; activity for {flow.get('n', 0)} companies" if flow else ""))


if __name__ == "__main__":
    main()
