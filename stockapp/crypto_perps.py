"""Crypto perpetual markets on US stocks, for the Options screen of a company's Research page.

    fetch()   into raw/crypto-perps/<UTC time>/:
                okx.json          OKX's stock perpetual swaps: last price, 24-hour volume and range, open interest (contracts
                                  and dollars), current funding rate, and the last day's filled liquidation orders (time,
                                  price, contracts, whether a long or a short was closed).
                hyperliquid.json  Hyperliquid's xyz dex stock perpetuals: mark and oracle price, open interest in shares,
                                  funding rate, 24-hour dollar and share volume, maximum leverage.

The stock perpetuals are the exchanges' own stock tickers (AAPL-USDT-SWAP on OKX, xyz:AAPL on Hyperliquid); a base that
doesn't match a company on the site is stored but the build ignores it. Liquidation orders are the exchange's public record of
forced closes, not an estimate. Everything is a snapshot of the fetch time.
"""
import concurrent.futures
import json
import pathlib
import threading
import time

import stockapp

DATASET = "crypto-perps"
OKX = "https://www.okx.com/api/v5"
HYPERLIQUID = "https://api.hyperliquid.xyz/info"
# Stock and stock-ETF bases listed as perpetual swaps on OKX. Crypto perps (FARTCOIN, HMSTR, ...) are not stocks.
STOCK_BASES = {
    "AAPL", "AMD", "AMDL", "AMZN", "AVGO", "COIN", "DAMD", "GOOGL", "HOOD", "META", "MSFT", "MSTR", "NFLX", "NVDA", "PLTR",
    "QQQ", "SPY", "SQQQ", "TQQQ", "TSLA", "TSM",
}
_local = threading.local()


def _num(v, default=0.0) -> float:
    try:
        x = float(v)
        return x if x == x and abs(x) != float("inf") else default
    except (TypeError, ValueError):
        return default


def _session():
    import requests
    s = getattr(_local, "session", None)
    if s is None:
        s = requests.Session()
        s.headers.update({"User-Agent": "Mozilla/5.0 (stock-app crypto perps)", "Accept": "application/json"})
        _local.session = s
    return s


def _json(method: str, url: str, *, params=None, body=None, tries: int = 4):
    last = None
    for attempt in range(tries):
        try:
            r = _session().request(method, url, params=params, json=body, timeout=30)
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(min(1.5 * (attempt + 1), 8))
                last = RuntimeError(f"{r.status_code} from {url}")
                continue
            r.raise_for_status()
            return r.json()
        except Exception as e:  # noqa: BLE001
            last = e
            if attempt == tries - 1:
                break
            time.sleep(1.0 * (attempt + 1))
    raise last if last else RuntimeError(url)


def parse_okx_instruments(items: list[dict]) -> list[dict]:
    """The stock perpetual swaps in OKX's instrument list, one dict per market."""
    out = []
    for x in items or []:
        inst = str(x.get("instId", ""))
        if x.get("instType") != "SWAP" or not inst.endswith("-USDT-SWAP"):
            continue
        base = inst.split("-", 1)[0]
        if base not in STOCK_BASES:
            continue
        out.append({"inst": inst, "base": base, "ct_val": _num(x.get("ctVal"), 1.0), "max_lev": _num(x.get("lever"), 0)})
    return sorted(out, key=lambda r: r["base"])


def parse_okx_liquidations(data: list[dict]) -> list[list]:
    """Flatten an OKX liquidation-orders response into [time_ms, price, contracts, position side, order side, loss] rows."""
    out = []
    for block in data or []:
        for d in block.get("details") or []:
            out.append([int(_num(d.get("ts"), 0)), _num(d.get("bkPx")), _num(d.get("sz")), str(d.get("posSide") or ""),
                        str(d.get("side") or ""), _num(d.get("bkLoss"))])
    return sorted(out, key=lambda r: -r[0])


def parse_hyperliquid(payload: list) -> dict[str, dict]:
    """{base: market} from Hyperliquid's metaAndAssetCtxs for the xyz dex."""
    if not isinstance(payload, list) or len(payload) != 2:
        return {}
    meta, ctxs = payload
    universe = (meta or {}).get("universe") or []
    out = {}
    for u, c in zip(universe, ctxs or []):
        name = str(u.get("name") or "")
        if ":" not in name:
            continue
        base = name.split(":", 1)[1].upper()
        out[base] = {"name": name, "mark": _num(c.get("markPx")), "oracle": _num(c.get("oraclePx")),
                     "oi": _num(c.get("openInterest")), "funding": _num(c.get("funding")),
                     "vol_usd": _num(c.get("dayNtlVlm")), "vol_base": _num(c.get("dayBaseVlm")),
                     "max_lev": _num(u.get("maxLeverage"))}
    return out


def okx_fetch() -> dict:
    """OKX stock perpetuals: markets, open interest, funding and the recent filled liquidation orders."""
    items = parse_okx_instruments((_json("GET", f"{OKX}/public/instruments", params={"instType": "SWAP"}) or {}).get("data") or [])
    if not items:
        raise stockapp.Empty("OKX lists no stock perpetual swaps")
    tickers = {x["instId"]: x for x in ((_json("GET", f"{OKX}/market/tickers", params={"instType": "SWAP"}) or {}).get("data") or [])}
    insts = [x["inst"] for x in items]

    def one(x: dict) -> tuple[str, dict]:
        inst, base = x["inst"], x["base"]
        t = tickers.get(inst, {})
        rec = {"inst": inst, "last": _num(t.get("last")), "open24": _num(t.get("open24h")), "high24": _num(t.get("high24h")),
               "low24": _num(t.get("low24h")), "vol24": _num(t.get("vol24h")), "vol24_base": _num(t.get("volCcy24h")),
               "ts": int(_num(t.get("ts"), 0)), "max_lev": x["max_lev"], "ct_val": x["ct_val"], "oi": None, "oi_usd": None,
               "funding": None, "liquidations": []}
        try:
            oi = ((_json("GET", f"{OKX}/public/open-interest", params={"instType": "SWAP", "instId": inst}) or {}).get("data") or [{}])[0]
            rec["oi"], rec["oi_usd"] = _num(oi.get("oiCcy")), _num(oi.get("oiUsd"))
        except Exception as e:  # noqa: BLE001: one field missing shouldn't drop the market
            print(f"OKX open interest {inst}: {e}", flush=True)
        try:
            fr = ((_json("GET", f"{OKX}/public/funding-rate", params={"instId": inst}) or {}).get("data") or [{}])[0]
            rec["funding"] = _num(fr.get("fundingRate"))
        except Exception as e:  # noqa: BLE001
            print(f"OKX funding {inst}: {e}", flush=True)
        try:
            liq = _json("GET", f"{OKX}/public/liquidation-orders", params={"instType": "SWAP", "uly": f"{base}-USDT", "state": "filled"})
            rec["liquidations"] = parse_okx_liquidations((liq or {}).get("data") or [])
        except Exception as e:  # noqa: BLE001
            print(f"OKX liquidations {inst}: {e}", flush=True)
        return base, rec

    markets = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        for base, rec in pool.map(one, items):
            markets[base] = rec
    return {"markets": markets}


def hyperliquid_fetch() -> dict:
    """Hyperliquid xyz dex stock perpetuals snapshot."""
    payload = _json("POST", HYPERLIQUID, body={"type": "metaAndAssetCtxs", "dex": "xyz"})
    mk = parse_hyperliquid(payload)
    if not mk:
        raise stockapp.Empty("Hyperliquid returned no xyz perpetuals")
    return {"markets": mk}


def fetch() -> pathlib.Path:
    captured = stockapp.captured_now()
    folder = None
    notes = []
    for name, fn in (("okx.json", okx_fetch), ("hyperliquid.json", hyperliquid_fetch)):
        try:
            got = {"at": captured, **fn()}
            blob = json.dumps(got, separators=(",", ":"), allow_nan=False).encode()
            folder = stockapp.store_bytes(blob, name, DATASET, captured).parent
            print(f"{name}: {len(got['markets'])} markets", flush=True)
        except Exception as e:  # noqa: BLE001: either venue failing leaves the other in place
            print(f"{name} unavailable: {e}", flush=True)
            notes.append(f"{name}: {e}")
    if folder is None:
        raise stockapp.Empty("No crypto perpetual data from OKX or Hyperliquid")
    stockapp.store_bytes(json.dumps({"at": captured, "notes": notes}).encode(), "meta.json", DATASET, captured)
    return folder
