"""The real inputs for the Liquidation heatmap page: stock perpetuals on crypto venues, and listed options open interest
on US stocks.

    fetch()   into raw/liquidation-heatmap/<UTC time>/:
                hyperliquid.json   Hyperliquid: every perpetual dex (xyz and the HIP-3 dexes), from metaAndAssetCtxs. Mark, oracle,
                                   open interest (shares), funding, 24h volume and maximum leverage per market.
                okx.json           OKX stock perpetual swaps (instruments in category 3): last price, open interest in shares and
                                   dollars, funding, maximum leverage, and recent filled liquidation orders for the largest markets.
                binance.json       Binance USDⓈ-M futures whose contract is a TRADIFI_PERPETUAL on EQUITY: mark, index, open
                                   interest, funding and max leverage per bracket.
                bybit.json         Bybit linear perpetuals with symbolType stock: mark, index, open interest, funding, max leverage.
                gate.json          Gate USDT futures with contract_type stocks: mark, index, open interest, funding, max leverage.
                bitget.json        Bitget USDT futures with isRwa YES: mark, index, open interest, funding, max leverage.
                kucoin.json        KuCoin futures with assetClass STOCK: mark, index, open interest, funding, max leverage.
                mexc.json          MEXC contracts whose base coin ends in STOCK: mark, index, open interest, funding, max leverage.
                options.json.gz    US listed option chains from Yahoo (yfinance): spot, float shares and total open interest by
                                   strike for calls and puts, across the nearest expiries, for the liquid names below. Real quotes
                                   as of the fetch.
                meta.json          fetch time and notes.

Crypto venues publish open interest, funding and (some) forced closes; US stock brokers do not publish per-stock margin balances.
The real US positioning data on this page is listed option open interest by strike (plus FINRA short interest, built from the raw
files scripts/fetch.py short stores).
"""
import concurrent.futures
import datetime as dt
import gzip
import json
import math
import re
import threading
import time

import stockapp

DATASET = "liquidation-heatmap"
HYPERLIQUID = "https://api.hyperliquid.xyz/info"
OKX = "https://www.okx.com/api/v5"
BINANCE_FAPI = "https://fapi.binance.com/fapi"
BYBIT = "https://api.bybit.com/v5/market"
GATE = "https://api.gateio.ws/api/v4/futures/usdt"
BITGET = "https://api.bitget.com/api/v2/mix/market"
KUCOIN = "https://api-futures.kucoin.com/api/v1"
MEXC = "https://contract.mexc.com/api/v1"
OKX_DETAIL_LIMIT = 120          # funding and liquidation orders for the largest OKX markets by open interest
VENUE_NAMES = {
    "hyperliquid": "Hyperliquid", "okx": "OKX", "binance": "Binance", "bybit": "Bybit",
    "gate": "Gate", "bitget": "Bitget", "kucoin": "KuCoin", "mexc": "MEXC",
}
OPTION_UNIVERSE = (
    "AAPL MSFT NVDA AMZN GOOGL GOOG META TSLA AVGO AMD NFLX ADBE CRM ORCL CSCO INTC QCOM TXN MU AMAT LRCX KLAC ASML ARM "
    "SMCI PLTR SNOW CRWD PANW NOW INTU IBM ACN UBER ABNB SHOP PYPL COIN HOOD SOFI MSTR MARA RIOT CLSK "
    "JPM BAC WFC C GS MS SCHW BLK V MA AXP BRK-B "
    "UNH JNJ LLY PFE MRK ABBV TMO ABT AMGN GILD BMY CVS MRNA "
    "WMT COST HD LOW TGT NKE SBUX MCD DIS CMCSA T KO PEP PG PM MO "
    "XOM CVX COP SLB OXY CAT DE BA GE HON UPS FDX LMT RTX "
    "RIVN LCID F GM T BABA TSM NIO XPEV LI JD PDD SNAP RBLX U ROKU DKNG ZM DOCU TWLO DDOG NET OKTA CRWV "
    "APP BE RDDT LUNR OKLO SMR ASTS IONQ WULF CIFR HUT BITF CRCL SNDK NBIS SKHY BMNR BOT IREN FLNC WDC GME AMC"
).split()
# Symbols for commodities, indices or currencies that collide with US stock tickers on some venues (GOLD, CL, ...).
NON_STOCK = {
    "XYZ100", "SP500", "USA500", "US500", "US100", "USA100", "USTECH", "USENERGY", "SMALL2000", "USBOND", "GOLD", "SILVER",
    "COPPER", "NATGAS", "URANIUM", "ALUMINIUM", "PLATINUM", "PALLADIUM", "XAU", "XAG", "XPT", "XPD", "DXY", "BRENTOIL",
    "USOIL", "UKOIL", "WTI", "OIL", "GAS", "CORN", "WHEAT", "SOY", "TTF", "DRAM", "VIX", "KR200", "JP225", "IBOV",
    "NIFTY", "HK50", "UK100", "GER40", "JPY", "EUR", "GBP", "KRW", "CL", "MAG7", "SEMIS", "NUCLEAR", "DEFENSE", "ENERGY",
    "BIOTECH", "SPACEX", "OPENAI", "ANTHROPIC", "OAI", "ANTH", "H100", "TOTAL2", "OTHERS", "BTCD", "USDE",
}
_local = threading.local()

# The heatmap columns: price moves from the current mark. Down moves force long positions out (pink); up moves force shorts out (teal).
MOVES = [(-.2, "-20%"), (-.1, "-10%"), (-.05, "-5%"), (-.02, "-2%"),
         (.02, "+2%"), (.05, "+5%"), (.1, "+10%"), (.2, "+20%")]
# mmflow's leverage mix for the crypto cascade map (crypto perpetuals): 35% at 5×, 30% at 10×, 20% at 20×, 15% at 50×.
LEVERAGE_TIERS = [(5, .35), (10, .30), (20, .20), (50, .15)]


def key(t: str) -> str:
    """A ticker as both sides can match it: BRK.B, BRK-B and BRKB are one."""
    return re.sub(r"[^A-Z0-9]", "", str(t).upper())


def _num(v, default=0.0) -> float:
    try:
        x = float(v)
        return x if math.isfinite(x) else default
    except (TypeError, ValueError):
        return default


def _session():
    import requests
    s = getattr(_local, "session", None)
    if s is None:
        s = requests.Session()
        s.headers.update({"User-Agent": "Mozilla/5.0 (stock-app liquidation heatmap)", "Accept": "application/json"})
        _local.session = s
    return s


def _json(method: str, url: str, *, params=None, body=None, tries: int = 4):
    last = None
    for attempt in range(tries):
        try:
            r = _session().request(method, url, params=params, json=body, timeout=45)
            if r.status_code == 429 or r.status_code >= 500:
                wait = r.headers.get("Retry-After")
                time.sleep(min(float(wait) if wait and wait.replace(".", "", 1).isdigit() else 1.5 * (attempt + 1), 10))
                last = RuntimeError(f"{r.status_code} from {url}")
                continue
            r.raise_for_status()
            return r.json()
        except Exception as e:  # noqa: BLE001 - the session retries transient network and JSON errors
            last = e
            if attempt == tries - 1:
                break
            time.sleep(1.0 * (attempt + 1))
    raise last if last else RuntimeError(url)


# ---- the sums

def leverage_mix(max_lev: float) -> list[tuple[float, float]]:
    """The tier weights a market can actually offer: tiers above its maximum leverage drop out and the rest add to one."""
    keep = [(lev, w) for lev, w in LEVERAGE_TIERS if lev <= max_lev + 1e-9]
    if not keep:
        keep = [(max_lev if max_lev > 1 else 10, 1.0)]
    total = sum(w for _, w in keep)
    return [(lev, w / total) for lev, w in keep]


def crypto_buckets(oi_usd: float, long_share: float, max_lev: float) -> list[float]:
    """Estimated notional liquidated at each move: positions at leverage >= 1/|move| are wiped out."""
    oi_usd = _num(oi_usd, 0.0)
    if not (oi_usd > 0):
        return [0.0] * len(MOVES)
    long_usd, short_usd = oi_usd * _num(long_share, .5), oi_usd * (1 - _num(long_share, .5))
    mix = leverage_mix(_num(max_lev, 20))
    out = []
    for m, _label in MOVES:
        need = 1 / abs(m)
        frac = sum(w for lev, w in mix if lev >= need - 1e-9)
        out.append((long_usd if m < 0 else short_usd) * frac)
    return out


def hl_long_share(mark: float, oracle: float) -> float:
    """Long share of open interest from the mark-oracle premium, as in mmflow's heatmap: 40% to 60%."""
    skew = (mark - oracle) / oracle if oracle > 0 else 0.0
    return max(.4, min(.6, .5 + skew * 5))


def okx_long_share(funding: float | None) -> float:
    """Long share from the funding rate: positive funding means longs pay shorts, a crowded long book; 40% to 60%."""
    return max(.4, min(.6, .5 + _num(funding, 0.0) * 50))


def long_share(mark: float, oracle: float, funding: float | None) -> float:
    """Use the mark-index premium when the venue publishes an index; otherwise the funding rate."""
    return hl_long_share(mark, oracle) if oracle > 0 and mark > 0 else okx_long_share(funding)


def option_buckets(spot: float, strikes: list[list]) -> list[float]:
    """Dollar value of stock behind listed options whose strike each move reaches: puts below spot for falls (long side),
    calls above spot for rises (short side). strikes: [[strike, call_oi, put_oi], ...]."""
    if not (spot > 0):
        return [0.0] * len(MOVES)
    out = []
    for m, _label in MOVES:
        target = spot * (1 + m)
        total = 0.0
        for row in strikes or []:
            k, c_oi, p_oi = _num(row[0]), _num(row[1] if len(row) > 1 else 0), _num(row[2] if len(row) > 2 else 0)
            if m < 0 and target <= k <= spot:
                total += p_oi
            elif m > 0 and spot <= k <= target:
                total += c_oi
        out.append(total * 100 * spot)
    return out


def recent_liquidations(market: dict, at_ms: int, window_ms: int = 86400_000) -> dict:
    """Real forced closes reported by OKX in the last day: long and short dollars, and the count."""
    cutoff, ct_val = at_ms - window_ms, _num(market.get("ct_val"), 1.0)
    long_usd = short_usd = 0.0
    n = 0
    for row in market.get("liq") or []:
        if len(row) < 4 or _num(row[0]) < cutoff:
            continue
        usd = _num(row[1]) * _num(row[2]) * ct_val
        if row[3] == "long":
            long_usd += usd
            n += 1
        elif row[3] == "short":
            short_usd += usd
            n += 1
    return {"long": long_usd, "short": short_usd, "n": n}


# ---- crypto stock perpetuals

def _market(base, mark, oracle=0.0, oi=0.0, oi_usd=0.0, funding=None, max_lev=0.0, vol_usd=0.0, ct_val=1.0, liq=None, **extra):
    """One normalised market record for the raw venue files."""
    base = str(base or "").upper().strip()
    if not base or base in NON_STOCK:
        return None
    rec = {"base": base, "mark": round(_num(mark), 8), "oracle": round(_num(oracle), 8),
           "oi": round(_num(oi), 6), "oi_usd": round(_num(oi_usd), 2),
           "funding": None if funding is None else round(_num(funding), 8),
           "max_lev": round(_num(max_lev), 3), "vol_usd": round(_num(vol_usd), 2), "ct_val": _num(ct_val, 1.0)}
    if liq is not None:
        rec["liq"] = liq
    rec.update(extra)
    return rec


def parse_okx_instruments(items: list[dict]) -> list[dict]:
    """OKX's stock / equity perpetual swaps: instruments in category 3, USDT-margined, live."""
    out = []
    for x in items or []:
        inst = str(x.get("instId") or "")
        if x.get("instType") != "SWAP" or x.get("instCategory") != "3" or x.get("state") != "live":
            continue
        if not inst.endswith("-USDT-SWAP"):
            continue
        out.append({"inst": inst, "base": inst.split("-", 1)[0], "ct_val": _num(x.get("ctVal"), 1.0),
                    "max_lev": _num(x.get("lever")), "ts": int(_num(x.get("listTime"), 0))})
    return sorted(out, key=lambda r: r["base"])


def parse_okx_liquidations(data: list[dict]) -> list[list]:
    """Flatten OKX liquidation-orders blocks into [time_ms, price, contracts, position side] rows."""
    out = []
    for block in data or []:
        for d in block.get("details") or []:
            side = str(d.get("posSide") or "")
            if side not in ("long", "short"):
                oside = str(d.get("side") or "")
                side = "long" if oside == "sell" else "short" if oside == "buy" else ""
            if side:
                out.append([int(_num(d.get("ts"), 0)), _num(d.get("bkPx")), _num(d.get("sz")), side])
    return sorted(out, key=lambda r: -r[0])


def _okx_fetch(now_ms: int) -> dict:
    items = parse_okx_instruments((_json("GET", f"{OKX}/public/instruments", params={"instType": "SWAP"}) or {}).get("data") or [])
    if not items:
        raise stockapp.Empty("OKX lists no stock perpetual swaps")
    tickers = {x["instId"]: x for x in ((_json("GET", f"{OKX}/market/tickers", params={"instType": "SWAP"}) or {}).get("data") or [])}
    oi_rows = {x["instId"]: x for x in ((_json("GET", f"{OKX}/public/open-interest", params={"instType": "SWAP"}) or {}).get("data") or [])}
    markets = []
    for x in items:
        t, oi = tickers.get(x["inst"], {}), oi_rows.get(x["inst"], {})
        mark = _num(t.get("last")) or _num(t.get("open24"))
        rec = _market(x["base"], mark, oi=_num(oi.get("oiCcy")), oi_usd=_num(oi.get("oiUsd")),
                      max_lev=x["max_lev"], vol_usd=_num(t.get("volCcy24h")) * mark, ct_val=x["ct_val"], liq=[], inst=x["inst"])
        if rec:
            markets.append(rec)
    markets.sort(key=lambda r: -r["oi_usd"])
    detail = [m for m in markets[:OKX_DETAIL_LIMIT] if m["oi_usd"] > 0]
    cutoff = now_ms - 86400_000

    def one(m: dict) -> None:
        inst = m["inst"]
        try:
            fr = ((_json("GET", f"{OKX}/public/funding-rate", params={"instId": inst}) or {}).get("data") or [{}])[0]
            m["funding"] = round(_num(fr.get("fundingRate")), 8)
        except Exception as e:  # noqa: BLE001 - one field missing should not drop the market
            print(f"OKX funding {inst}: {e}", flush=True)
        try:
            liq = _json("GET", f"{OKX}/public/liquidation-orders", params={"instType": "SWAP", "uly": m["base"] + "-USDT", "state": "filled"})
            m["liq"] = [r for r in parse_okx_liquidations((liq or {}).get("data") or []) if r[0] >= cutoff]
        except Exception as e:  # noqa: BLE001
            print(f"OKX liquidations {inst}: {e}", flush=True)

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(one, detail))
    return {"at_ms": now_ms, "markets": markets}


def _hyperliquid_fetch() -> dict:
    """Every Hyperliquid perpetual dex (the canonical xyz stock dex and the HIP-3 dexes) with stock-like symbols."""
    dexs = _json("POST", HYPERLIQUID, body={"type": "perpDexs"}) or []
    names = [d.get("name") for d in dexs if isinstance(d, dict) and d.get("name")]
    if "xyz" not in names:
        names.insert(0, "xyz")
    out, seen = [], []
    for dex in names:
        try:
            payload = _json("POST", HYPERLIQUID, body={"type": "metaAndAssetCtxs", "dex": dex})
        except Exception as e:  # noqa: BLE001 - one dex failing leaves the others
            print(f"Hyperliquid dex {dex}: {e}", flush=True)
            continue
        if not isinstance(payload, list) or len(payload) != 2:
            continue
        meta, ctxs = payload
        for u, c in zip(meta.get("universe") or [], ctxs or []):
            name = str(u.get("name") or "")
            base = name.split(":", 1)[-1]
            mark, oi = _num(c.get("markPx")), _num(c.get("openInterest"))
            rec = _market(base, mark, oracle=_num(c.get("oraclePx")), oi=oi, oi_usd=oi * mark,
                          funding=_num(c.get("funding")), max_lev=_num(u.get("maxLeverage")),
                          vol_usd=_num(c.get("dayNtlVlm")), dex=dex)
            if rec:
                out.append(rec)
                seen.append(dex)
    if not out:
        raise stockapp.Empty("Hyperliquid returned no stock perpetual markets")
    return {"markets": out, "dexes": sorted(set(seen))}


def _binance_fetch() -> dict:
    info = _json("GET", f"{BINANCE_FAPI}/v1/exchangeInfo") or {}
    syms = [x for x in info.get("symbols") or []
            if x.get("contractType") == "TRADIFI_PERPETUAL" and x.get("underlyingType") == "EQUITY"
            and x.get("status") == "TRADING" and x.get("quoteAsset") == "USDT"]
    if not syms:
        raise stockapp.Empty("Binance lists no stock perpetuals")
    prem = {x["symbol"]: x for x in (_json("GET", f"{BINANCE_FAPI}/v1/premiumIndex") or []) if isinstance(x, dict)}
    ticks = {x["symbol"]: x for x in (_json("GET", f"{BINANCE_FAPI}/v1/ticker/24hr") or []) if isinstance(x, dict)}
    lev = {}
    try:
        br = _json("GET", "https://www.binance.com/bapi/futures/v1/friendly/future/common/brackets") or {}
        for row in (br.get("data") or {}).get("brackets") or []:
            vals = [_num(b.get("maxOpenPosLeverage")) for b in row.get("riskBrackets") or []]
            vals = [v for v in vals if v > 0]
            if vals:
                lev[row.get("symbol")] = max(vals)
    except Exception as e:  # noqa: BLE001 - max leverage falls back below if brackets can't load
        print(f"Binance brackets unavailable: {e}", flush=True)

    def oi_one(sym: str):
        try:
            return sym, _num((_json("GET", f"{BINANCE_FAPI}/v1/openInterest", params={"symbol": sym}, tries=2) or {}).get("openInterest"))
        except Exception:  # noqa: BLE001 - one missing OI drops just that market
            return sym, 0.0

    oi_map = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
        oi_map = dict(pool.map(oi_one, [x["symbol"] for x in syms]))
    out = []
    for x in syms:
        sym, base = x["symbol"], x.get("baseAsset")
        p, t = prem.get(sym, {}), ticks.get(sym, {})
        mark, oracle = _num(p.get("markPrice")) or _num(t.get("lastPrice")), _num(p.get("indexPrice"))
        oi = oi_map.get(sym, 0.0)
        rec = _market(base, mark, oracle=oracle, oi=oi, oi_usd=oi * mark, funding=_num(p.get("lastFundingRate")),
                      max_lev=lev.get(sym) or 20, vol_usd=_num(t.get("quoteVolume")))
        if rec:
            out.append(rec)
    return {"markets": out}


def _bybit_fetch() -> dict:
    insts, cursor = [], ""
    for _ in range(10):
        j = _json("GET", f"{BYBIT}/instruments-info", params={"category": "linear", "limit": 1000, **({"cursor": cursor} if cursor else {})}) or {}
        res = j.get("result") or {}
        insts += res.get("list") or []
        nxt = res.get("nextPageCursor") or ""
        if not nxt or nxt == cursor:
            break
        cursor = nxt
    stock = [x for x in insts if x.get("symbolType") == "stock" and x.get("status") == "Trading"
             and x.get("quoteCoin") == "USDT"]
    if not stock:
        raise stockapp.Empty("Bybit lists no stock perpetuals")
    ticks = {x["symbol"]: x for x in (((_json("GET", f"{BYBIT}/tickers", params={"category": "linear"}) or {}).get("result") or {}).get("list") or [])}
    out = []
    for x in stock:
        t = ticks.get(x["symbol"], {})
        mark, oracle = _num(t.get("markPrice")), _num(t.get("indexPrice"))
        oi = _num(t.get("openInterest"))
        oi_usd = _num(t.get("openInterestValue")) or oi * mark
        rec = _market(x.get("baseCoin"), mark, oracle=oracle, oi=oi, oi_usd=oi_usd, funding=_num(t.get("fundingRate")),
                      max_lev=_num((x.get("leverageFilter") or {}).get("maxLeverage")), vol_usd=_num(t.get("turnover24h")))
        if rec:
            out.append(rec)
    return {"markets": out}


def _gate_fetch() -> dict:
    contracts = _json("GET", f"{GATE}/contracts") or []
    stock = [x for x in contracts if isinstance(x, dict) and x.get("contract_type") == "stocks"
             and str(x.get("name") or "").endswith("_USDT") and not x.get("in_delisting")]
    if not stock:
        raise stockapp.Empty("Gate lists no stock perpetuals")
    ticks = {x.get("contract"): x for x in (_json("GET", f"{GATE}/tickers") or []) if isinstance(x, dict)}
    out = []
    for c in stock:
        name = c["name"]
        t = ticks.get(name, {})
        mark = _num(t.get("mark_price")) or _num(c.get("mark_price"))
        oracle = _num(t.get("index_price")) or _num(c.get("index_price"))
        contracts_oi = _num(c.get("position_size"))
        mult = _num(c.get("quanto_multiplier"), 1.0)
        rec = _market(name[:-5], mark, oracle=oracle, oi=contracts_oi, oi_usd=contracts_oi * mult * mark,
                      funding=_num(c.get("funding_rate")) if c.get("funding_rate") is not None else _num(t.get("funding_rate")),
                      max_lev=_num(c.get("leverage_max")), vol_usd=_num(t.get("volume_24h_quote")), ct_val=mult)
        if rec:
            out.append(rec)
    return {"markets": out}


def _bitget_fetch() -> dict:
    contracts = ((_json("GET", f"{BITGET}/contracts", params={"productType": "usdt-futures"}) or {}).get("data") or [])
    stock = [x for x in contracts if x.get("isRwa") == "YES" and x.get("symbolStatus") == "normal"
             and x.get("quoteCoin") == "USDT" and x.get("baseCoin")]
    if not stock:
        raise stockapp.Empty("Bitget lists no stock perpetuals")
    ticks = {x.get("symbol"): x for x in ((_json("GET", f"{BITGET}/tickers", params={"productType": "usdt-futures"}) or {}).get("data") or [])}
    out = []
    for c in stock:
        t = ticks.get(c.get("symbol"), {})
        mark, oracle = _num(t.get("markPrice")) or _num(t.get("lastPr")), _num(t.get("indexPrice"))
        mult = _num(c.get("sizeMultiplier"), 1.0)
        oi = _num(t.get("holdingAmount"))          # Bitget reports open interest in the base coin
        rec = _market(c.get("baseCoin"), mark, oracle=oracle, oi=oi, oi_usd=oi * mark,
                      funding=_num(t.get("fundingRate")) if t.get("fundingRate") is not None else None,
                      max_lev=_num(c.get("maxLever")), vol_usd=_num(t.get("usdtVolume")), ct_val=mult)
        if rec:
            out.append(rec)
    return {"markets": out}


def _kucoin_fetch() -> dict:
    data = ((_json("GET", f"{KUCOIN}/contracts/active") or {}).get("data") or [])
    stock = [x for x in data if x.get("assetClass") == "STOCK" and x.get("baseCurrency")]
    if not stock:
        raise stockapp.Empty("KuCoin lists no stock perpetuals")
    out = []
    for c in stock:
        mark, oracle = _num(c.get("markPrice")), _num(c.get("indexPrice"))
        oi = _num(c.get("openInterest"))
        mult = _num(c.get("multiplier"), 1.0)
        rec = _market(c.get("baseCurrency"), mark, oracle=oracle, oi=oi, oi_usd=oi * mult * mark,
                      funding=_num(c.get("fundingFeeRate")) if c.get("fundingFeeRate") is not None else None,
                      max_lev=_num(c.get("maxLeverage")), vol_usd=_num(c.get("turnoverOf24h")), ct_val=mult)
        if rec:
            out.append(rec)
    return {"markets": out}


def _mexc_fetch() -> dict:
    details = ((_json("GET", f"{MEXC}/contract/detail") or {}).get("data") or [])
    stock = [x for x in details if str(x.get("baseCoin") or "").endswith("STOCK") and x.get("state") == 0]
    if not stock:
        raise stockapp.Empty("MEXC lists no stock perpetuals")
    ticks = {x.get("symbol"): x for x in ((_json("GET", f"{MEXC}/contract/ticker") or {}).get("data") or [])}
    out = []
    for c in stock:
        t = ticks.get(c.get("symbol"), {})
        mark = _num(t.get("fairPrice")) or _num(t.get("lastPrice"))
        oracle = _num(t.get("indexPrice"))
        oi = _num(t.get("holdVol"))
        mult = _num(c.get("contractSize"), 1.0)
        rec = _market(str(c.get("baseCoin"))[:-5], mark, oracle=oracle, oi=oi, oi_usd=oi * mult * mark,
                      funding=_num(t.get("fundingRate")) if t.get("fundingRate") is not None else None,
                      max_lev=_num(c.get("maxLeverage")) or _num(c.get("regularMaxLeverage")),
                      vol_usd=_num(t.get("amount24")), ct_val=mult)
        if rec:
            out.append(rec)
    return {"markets": out}


VENUE_FETCH = [
    ("hyperliquid", _hyperliquid_fetch), ("okx", _okx_fetch), ("binance", _binance_fetch), ("bybit", _bybit_fetch),
    ("gate", _gate_fetch), ("bitget", _bitget_fetch), ("kucoin", _kucoin_fetch), ("mexc", _mexc_fetch),
]


# ---- US stock float (Yahoo), for the short squeeze and gamma screens

def _float_from_info(info: dict) -> dict | None:
    fl = int(_num((info or {}).get("floatShares"), 0))
    sh = int(_num((info or {}).get("sharesOutstanding"), 0))
    out = {}
    if fl > 0:
        out["float"] = fl
    if sh > 0:
        out["shares"] = sh
    return out or None


def fetch_one_float(ticker: str) -> dict | None:
    import yfinance as yf
    try:
        info = yf.Ticker(ticker.replace("-", ".") if "-" in ticker else ticker).info or {}
        got = _float_from_info(info)
        if got is None:
            print(f"no float for {ticker}", flush=True)
        return got
    except Exception as e:  # noqa: BLE001 - Yahoo errors come in many shapes
        print(f"no float for {ticker}: {e}", flush=True)
        return None


def float_universe() -> list[str]:
    """Tickers that have option chains on the Options screen plus the popular names for the heatmap."""
    out = list(OPTION_UNIVERSE)
    try:
        from stockapp import options
        out = list(options.UNIVERSE) + out
    except Exception:  # noqa: BLE001
        pass
    return list(dict.fromkeys(out))


def floats_fetch(tickers: list[str] | None = None, parallel: int = 6) -> dict:
    """Real float shares from Yahoo for the liquid names used by the short squeeze and gamma screens."""
    captured = stockapp.captured_now()
    want = list(dict.fromkeys(tickers or float_universe()))
    out, missing = {}, []
    with concurrent.futures.ThreadPoolExecutor(max_workers=parallel) as pool:
        jobs = {pool.submit(fetch_one_float, t): t for t in want}
        for i, fut in enumerate(concurrent.futures.as_completed(jobs), 1):
            t = jobs[fut]
            rec = fut.result()
            if rec:
                out[t] = rec
            else:
                missing.append(t)
            if i % 20 == 0 or i == len(want):
                print(f"{i}/{len(want)} floats, {len(out)} with a float", flush=True)
    return {"at": captured, "tickers": out, "missing": sorted(missing)}


def fetch(tickers: list[str] | None = None, floats: bool = True, parallel: int = 6,
          venues: list[str] | None = None) -> "object":
    """Fetch crypto stock perps (all venues or only `venues`) and Yahoo float shares into raw/liquidation-heatmap."""
    captured, now_ms = stockapp.captured_now(), int(time.time() * 1000)
    folder, notes = None, []

    def store(name: str, obj) -> None:
        nonlocal folder
        blob = json.dumps(obj, separators=(",", ":"), allow_nan=False).encode()
        if name.endswith(".gz"):
            blob = gzip.compress(blob, compresslevel=6)
        folder = stockapp.store_bytes(blob, name, DATASET, captured).parent

    wanted = set(venues) if venues is not None else None
    for vid, fn in VENUE_FETCH:
        if wanted is not None and vid not in wanted:
            continue
        try:
            got = fn(now_ms) if vid == "okx" else fn()
            payload = {"at": captured, **got} if vid == "hyperliquid" else {"at": captured, "at_ms": now_ms, **got}
            store(f"{vid}.json", payload)
            print(f"{vid}: {len(got['markets'])} stock perpetual markets", flush=True)
        except Exception as e:  # noqa: BLE001 - one venue failing leaves the others in place
            print(f"{vid} unavailable: {e}", flush=True)
            notes.append(f"{vid}: {e}")

    if floats:
        try:
            fl = floats_fetch(tickers, parallel)
            if fl["tickers"]:
                store("floats.json.gz", fl)
                print(f"floats: {len(fl['tickers'])} tickers, {len(fl['missing'])} without a float", flush=True)
            else:
                notes.append("floats: no float fetched")
        except Exception as e:  # noqa: BLE001
            print(f"floats unavailable: {e}", flush=True)
            notes.append(f"floats: {e}")

    if folder is None:
        raise stockapp.Empty("no liquidation heatmap data fetched")
    stockapp.store_bytes(json.dumps({"at": captured, "notes": notes}).encode(), "meta.json", DATASET, captured)
    return folder
