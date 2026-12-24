"""Crypto listings of US stocks, for the Arbitrage page (web/arbitrage.html).

    fetch()   into raw/crypto-stocks/<UTC time>/: one CSV per venue listing (date,close,volume), meta.json (including
              each listing's order-book depth and $10k slippage snapshot), and the product lists used to recognise the listings.

Covered venues:
  * Hyperliquid's xyz dex: stock perpetuals (one contract per share).
  * xStocks (Backed Finance) tokens listed on Bybit, Gate, KuCoin and MEXC.  Symbols are not proof enough: an exchange
    can list an unrelated crypto under a name that looks like an xStocks symbol (GMX, ARX, SNX, ...), so the last
    price must also be near xStocks' own latest price.
  * OKX's tokenized stocks: its SPOT instruments in category 3.
  * Binance bStocks: Binance's TICKERB tokens, whose symbols come from CoinGecko's bStocks category.
Coinbase's public products are checked too; it lists no tokenized stocks at the time of writing, and the update notes
say so rather than silently leaving it out.
"""
import datetime as dt
import json
import math
import re
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed

import pandas as pd
import requests

import stockapp

DATASET = "crypto-stocks"
GROUPS = {
    "crypto_hyperliquid": "Hyperliquid perps",
    "crypto_xstocks": "xStocks tokens",
    "crypto_okx": "OKX tokenized stocks",
    "crypto_bstocks": "Binance bStocks",
}
HYPERLIQUID = "https://api.hyperliquid.xyz/info"
XSTOCKS = "https://api.xstocks.fi/api/v1/quotes/products"
COINGECKO_BSTOCKS = "https://api.coingecko.com/api/v3/coins/markets"
TRADE_SIZE = 10_000        # dollars: the order size used for the slippage figure
DEPTH_PCT = 1.0            # percent away from the best bid/ask counted as liquidity depth
# Symbols on Hyperliquid's xyz dex that are commodities, indices or currencies, not stocks, and collide with a US
# ticker (CL = Colgate-Palmolive, GOLD = Barrick Gold, ...).
HL_NON_STOCK = {
    "XYZ100", "SP500", "GOLD", "SILVER", "COPPER", "NATGAS", "URANIUM", "ALUMINIUM", "PLATINUM", "PALLADIUM", "DXY",
    "BRENTOIL", "CORN", "WHEAT", "TTF", "DRAM", "VIX", "KR200", "JP225", "IBOV", "NIFTY", "JPY", "EUR", "GBP", "KRW", "CL",
}
# Used only when CoinGecko's bStocks category is unavailable: the bStocks symbols known at the time of writing.
BSTOCKS_FALLBACK = set(
    "AAOIB AAPLB ADBEB AGPUB ALABB AMATB AMCB AMDB AMZNB ANTB APPB ARMB ARTYB ASMLB ASTSB AVGOB AXTIB BBB BEB BMNRB BNCB "
    "BOTB BRKBB BSPB BYDB CBRSB COHRB COINB COSTB CRCLB CRDOB CRMB CRWDB CRWVB CYPHB DELLB DJTB DRAMB EWJB EWTB EWYB EWZB "
    "EWZSB FLNCB FRHCB FWDIB GEVB GIGADEVB GLWB GMEB GOOGLB GPROB GSB HIMSB HOODB HPEB IBITB IBMB IGVB INTCB INTWB IRENB "
    "IWMB JPMB KORUB KSTRB KUAISHOUB LITEB LLYB MDBB MEITUANB MELIB METAB MINIMAXB MRNAB MRVLB MSFTB MSTRB MUB MUUB MVLLB "
    "NBISB NFLXB NOKB NUB NVDAB NVDLB ORCLB PDDB PENGB PLTRB POPMARTB PYPLB QCOMB QNTB QQQB RDDTB RKLBB SECZB SHAZB SKDDB "
    "SKHYB SKUUB SMCIB SMHB SNDKB SNXXB SOXLB SOXSB SOXXB SPCXB SPYB SQQQB STXB TENCENTB TMFB TQQQB TSLAB TSMB TTWOB "
    "USARB USDEB UVXYB VSTB WDCB WENB XIAOMIB ZHIPUB ZHONGJIB ZMB".split()
)
_local = threading.local()
_hl_lock = threading.Lock()
_hl_last = 0.0


def key(t: str) -> str:
    """A ticker as both sides can match it: BRK.B, BRK-B and BRKB are one."""
    return re.sub(r"[^A-Z0-9]", "", str(t).upper())


def _session() -> requests.Session:
    s = getattr(_local, "session", None)
    if s is None:
        s = requests.Session()
        s.headers.update({"User-Agent": "Mozilla/5.0 (stock-app crypto listings)", "Accept": "application/json"})
        _local.session = s
    return s


def _json(method: str, url: str, *, params=None, body=None, tries: int = 4):
    """JSON from a public API, retrying rate limits and transient errors."""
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
        except (requests.RequestException, ValueError) as e:
            last = e
            if attempt == tries - 1:
                break
            time.sleep(1.0 * (attempt + 1))
    raise last if last else RuntimeError(url)


def _num(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _date(ts, unit: str = "ms") -> str:
    seconds = float(ts) / (1000.0 if unit == "ms" else 1.0)
    return dt.datetime.fromtimestamp(seconds, dt.timezone.utc).strftime("%Y-%m-%d")


def _frame(rows) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=["date", "close", "volume"])
    df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
    for c in ("close", "volume"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.dropna(subset=["close"])
    df = df[df["close"] > 0].drop_duplicates("date", keep="last").sort_values("date")
    return df[["date", "close", "volume"]]


def _safe(symbol: str) -> str:
    return re.sub(r"[^A-Za-z0-9.-]+", "_", symbol).strip("_")


def _xstocks_products() -> list[dict]:
    out, page = [], 1
    while page <= 100:
        j = _json("GET", XSTOCKS, params={"page": page, "pageSize": 100})
        out += j.get("products", [])
        if not (j.get("page") or {}).get("hasNextPage"):
            break
        page += 1
    return out


def _xstocks_price_ok(price: float, products: dict[str, dict], base: str) -> bool:
    xp = _num((products.get(base.upper()) or {}).get("lastPrice"))
    return price > 0 and xp > 0 and .5 <= price / xp <= 2.0


def _hl_post(body: dict):
    # Hyperliquid's public info endpoint rate-limits a burst of per-symbol requests; space them out.
    global _hl_last
    with _hl_lock:
        wait = .8 - (time.monotonic() - _hl_last)
        if wait > 0:
            time.sleep(wait)
        _hl_last = time.monotonic()
    return _json("POST", HYPERLIQUID, body=body)


def _hyperliquid_candles(symbol: str, now_ms: int):
    data = _hl_post({"type": "candleSnapshot", "req": {
        "coin": symbol, "interval": "1d", "startTime": 0, "endTime": now_ms}})
    return [(_date(c["t"]), float(c["c"]), float(c["v"])) for c in (data or [])]


def _hyperliquid_book(symbol: str):
    j = _hl_post({"type": "l2Book", "coin": symbol})
    levels = j.get("levels") or [[], []]
    return ([(x["px"], x["sz"]) for x in levels[0]],
            [(x["px"], x["sz"]) for x in levels[1]])


def _bybit_candles(symbol: str):
    j = _json("GET", "https://api.bybit.com/v5/market/kline", params={
        "category": "spot", "symbol": symbol, "interval": "D", "limit": 1000})
    return [(_date(k[0]), float(k[4]), float(k[5])) for k in j.get("result", {}).get("list", [])]


def _gate_candles(pair: str):
    data = _json("GET", "https://api.gateio.ws/api/v4/spot/candlesticks", params={
        "currency_pair": pair, "interval": "1d", "limit": 1000})
    return [(_date(k[0], "s"), float(k[2]), float(k[6])) for k in data if len(k) >= 7]


def _kucoin_candles(symbol: str):
    now = int(time.time())
    j = _json("GET", "https://api.kucoin.com/api/v1/market/candles", params={
        "type": "1day", "symbol": symbol, "startAt": now - 2 * 365 * 86400, "endAt": now})
    return [(_date(k[0], "s"), float(k[2]), float(k[5])) for k in (j.get("data") or [])]


def _mexc_candles(symbol: str):
    data = _json("GET", "https://api.mexc.com/api/v3/klines", params={
        "symbol": symbol, "interval": "1d", "limit": 1000})
    return [(_date(k[0]), float(k[4]), float(k[5])) for k in data]


def _okx_candles(inst_id: str):
    rows, after = [], None
    cutoff = int((time.time() - 2 * 365 * 86400) * 1000)
    while True:
        params = {"instId": inst_id, "bar": "1D", "limit": "100"}
        if after is not None:
            params["after"] = str(after)
        data = (_json("GET", "https://www.okx.com/api/v5/market/history-candles", params=params).get("data") or [])
        if not data:
            break
        rows += [(_date(k[0]), float(k[4]), float(k[5])) for k in data]
        oldest = int(data[-1][0])
        if len(data) < 100 or oldest <= cutoff or oldest == after:
            break
        after = oldest
    return rows


def _binance_candles(symbol: str):
    data = _json("GET", "https://api.binance.com/api/v3/klines", params={
        "symbol": symbol, "interval": "1d", "limit": 1000})
    return [(_date(k[0]), float(k[4]), float(k[5])) for k in data]


def _bybit_book(symbol: str):
    r = _json("GET", "https://api.bybit.com/v5/market/orderbook", params={
        "category": "spot", "symbol": symbol, "limit": 100}).get("result", {})
    return r.get("b") or r.get("bids") or [], r.get("a") or r.get("asks") or []


def _gate_book(pair: str):
    r = _json("GET", "https://api.gateio.ws/api/v4/spot/order_book", params={
        "currency_pair": pair, "limit": 100})
    return r.get("bids") or [], r.get("asks") or []


def _kucoin_book(symbol: str):
    r = _json("GET", "https://api.kucoin.com/api/v1/market/orderbook/level2_100", params={"symbol": symbol})
    r = r.get("data") or {}
    return r.get("bids") or [], r.get("asks") or []


def _mexc_book(symbol: str):
    r = _json("GET", "https://api.mexc.com/api/v3/depth", params={"symbol": symbol, "limit": 500})
    return r.get("bids") or [], r.get("asks") or []


def _okx_book(inst_id: str):
    data = _json("GET", "https://www.okx.com/api/v5/market/books", params={"instId": inst_id, "sz": 400}).get("data") or [{}]
    r = data[0]
    return r.get("bids") or [], r.get("asks") or []


def _binance_book(symbol: str):
    r = _json("GET", "https://api.binance.com/api/v3/depth", params={"symbol": symbol, "limit": 500})
    return r.get("bids") or [], r.get("asks") or []


def _book_summary(bids, asks) -> dict | None:
    """Snapshot metrics: depth within DEPTH_PCT of the best price, and slippage for a TRADE_SIZE order on each side."""
    def levels(rows, desc):
        out = []
        for x in rows or []:
            try:
                p, s = float(x[0]), float(x[1])
            except (TypeError, ValueError, IndexError):
                continue
            if p > 0 and s > 0:
                out.append((p, s))
        out.sort(key=lambda z: z[0], reverse=desc)
        return out
    bid, ask = levels(bids, True), levels(asks, False)
    if not bid or not ask:
        return None
    bb, ba = bid[0][0], ask[0][0]
    mid = (bb + ba) / 2
    if bb <= 0 or ba <= 0 or mid <= 0 or ba < bb:
        return None
    pct = DEPTH_PCT / 100

    def fill(rows, target):
        spent = qty = 0.0
        for p, s in rows:
            val = p * s
            if spent + val >= target:
                need = (target - spent) / p
                qty += need
                spent += need * p
                break
            spent += val
            qty += s
        return spent / qty if spent >= target - 1e-6 and qty > 0 else None

    buy_vwap, sell_vwap = fill(ask, TRADE_SIZE), fill(bid, TRADE_SIZE)

    def r(v):
        return round(v, 5) if v is not None and math.isfinite(v) else None
    return {
        "best_bid": r(bb), "best_ask": r(ba),
        "spread_bps": r((ba - bb) / mid * 1e4),
        "depth_bid": r(sum(p * s for p, s in bid if p >= bb * (1 - pct))),
        "depth_ask": r(sum(p * s for p, s in ask if p <= ba * (1 + pct))),
        "depth_bid_top": r(sum(p * s for p, s in bid if p == bb)),
        "depth_ask_top": r(sum(p * s for p, s in ask if p == ba)),
        "slippage_buy_bps": r((buy_vwap / ba - 1) * 1e4) if buy_vwap else None,
        "slippage_sell_bps": r((bb / sell_vwap - 1) * 1e4) if sell_vwap else None,
        "trade_size": TRADE_SIZE, "depth_pct": DEPTH_PCT,
    }


def _coingecko_bstocks() -> set[str]:
    out = set()
    for page in range(1, 3):
        data = _json("GET", COINGECKO_BSTOCKS, params={
            "vs_currency": "usd", "category": "bstocks-ecosystem", "per_page": 250, "page": page})
        if not data:
            break
        out |= {str(x.get("symbol", "")).upper() for x in data if x.get("symbol")}
        if len(data) < 250:
            break
    return out


def _coinbase_note(xstocks: dict) -> str | None:
    if not xstocks:
        return "Coinbase's tokenized stocks could not be checked: the xStocks list was unavailable."
    try:
        products = _json("GET", "https://api.exchange.coinbase.com/products")
        currencies = {c.get("id"): c for c in _json("GET", "https://api.exchange.coinbase.com/currencies")}
    except Exception as e:  # noqa: BLE001: a check that can't run is only a note
        return f"Coinbase could not be checked: {e}"
    # Coinbase has unrelated crypto tokens whose symbols match xStocks (STX, SNX, ARX, IOTX, ...).  A real xStocks
    # product would have "xStock" in its name; Coinbase's own products have plain names.
    hits = [p for p in products if str(p.get("base_currency", "")).upper() in xstocks
            and "xstock" in str((currencies.get(p.get("base_currency")) or {}).get("name", "")).lower()]
    return (f"Coinbase has {len(hits)} tokenized stock product{'s' if len(hits) != 1 else ''} listed, but this fetch doesn't "
            "include Coinbase candles yet." if hits else "Coinbase lists no tokenized stocks in its public product list.")


def fetch() -> "pathlib.Path":
    """Fetch every supported venue's stock listings into a new raw/crypto-stocks/<UTC time>/ folder."""
    captured, now_ms = stockapp.captured_now(), int(time.time() * 1000)
    tasks: list[tuple[dict, object, object]] = []  # (metadata, candles fn, order-book fn)
    notes: list[str] = []

    def add(meta: dict, fn, book_fn) -> None:
        tasks.append((meta, fn, book_fn))

    try:
        xstocks_raw = _xstocks_products()
        xstocks = {p["symbol"].upper(): p for p in xstocks_raw if p.get("symbol")}
        stockapp.store_bytes(json.dumps(xstocks_raw, separators=(",", ":")).encode(),
                             "xstocks_products.json", DATASET, captured)
    except Exception as e:  # noqa: BLE001: one source failing should not hide the others
        print(f"xStocks list unavailable: {e}", flush=True)
        xstocks_raw, xstocks = [], {}
        notes.append("xStocks' product list could not be loaded.")

    # Hyperliquid's xyz dex: stock perpetuals
    try:
        meta = _json("POST", HYPERLIQUID, body={"type": "meta", "dex": "xyz"})
        for u in meta.get("universe", []):
            sym = u.get("name", "")
            if ":" not in sym:
                continue
            base = sym.split(":", 1)[1]
            if base in HL_NON_STOCK:
                continue
            add({"venue": "hyperliquid", "exchange": "Hyperliquid", "issuer": "Hyperliquid",
                 "group": "crypto_hyperliquid", "kind": "perp", "other": sym, "raw_symbol": sym,
                 "us_key": key(base), "note": "Hyperliquid stock perpetual (xyz dex)"},
                lambda s=sym: _hyperliquid_candles(s, now_ms), lambda s=sym: _hyperliquid_book(s))
    except Exception as e:  # noqa: BLE001
        print(f"Hyperliquid list unavailable: {e}", flush=True)
        notes.append("Hyperliquid's xyz list could not be loaded.")

    # xStocks tokens listed on the exchanges below.  The xStocks price list is the filter for symbol collisions.
    if xstocks:
        def xstocks_meta(venue, exchange, base, raw_symbol):
            if not base.upper().endswith("X"):
                return None
            up = base.upper()
            p = xstocks.get(up)
            if not p:
                return None
            return {"venue": venue, "exchange": exchange, "issuer": "xStocks", "group": "crypto_xstocks",
                    "kind": "token", "other": up, "raw_symbol": raw_symbol, "us_key": key(up[:-1]),
                    "note": "xStocks token, one share held by a custodian (Backed Finance)"}

        # Bybit
        try:
            j = _json("GET", "https://api.bybit.com/v5/market/tickers", params={"category": "spot"})
            for t in j.get("result", {}).get("list", []):
                sym = t.get("symbol", "")
                if not sym.endswith("USDT"):
                    continue
                base = sym[:-4]
                if base not in xstocks or not _xstocks_price_ok(_num(t.get("lastPrice")), xstocks, base):
                    continue
                m = xstocks_meta("bybit", "Bybit", base, sym)
                if m:
                    add(m, lambda s=sym: _bybit_candles(s), lambda s=sym: _bybit_book(s))
        except Exception as e:  # noqa: BLE001
            print(f"Bybit list unavailable: {e}", flush=True)

        # Gate
        try:
            pairs = _json("GET", "https://api.gateio.ws/api/v4/spot/currency_pairs")
            currencies = {c["currency"]: c for c in _json("GET", "https://api.gateio.ws/api/v4/spot/currencies")}
            tickers = {t["currency_pair"]: t for t in _json("GET", "https://api.gateio.ws/api/v4/spot/tickers")}
            for p in pairs:
                base = str(p.get("base", ""))
                if p.get("quote") != "USDT" or p.get("trade_status") != "tradable" or base not in xstocks:
                    continue
                if "xstock" not in str((currencies.get(base) or {}).get("name", "")).lower():
                    continue
                if not _xstocks_price_ok(_num((tickers.get(p["id"]) or {}).get("last")), xstocks, base):
                    continue
                m = xstocks_meta("gate", "Gate", base, p["id"])
                if m:
                    add(m, lambda s=p["id"]: _gate_candles(s), lambda s=p["id"]: _gate_book(s))
        except Exception as e:  # noqa: BLE001
            print(f"Gate list unavailable: {e}", flush=True)

        # KuCoin
        try:
            j = _json("GET", "https://api.kucoin.com/api/v1/market/allTickers")
            for t in (j.get("data") or {}).get("ticker", []):
                sym = t.get("symbol", "")
                if not sym.endswith("-USDT"):
                    continue
                base = sym[:-5]
                if base not in xstocks or not _xstocks_price_ok(_num(t.get("last")), xstocks, base):
                    continue
                m = xstocks_meta("kucoin", "KuCoin", base, sym)
                if m:
                    add(m, lambda s=sym: _kucoin_candles(s), lambda s=sym: _kucoin_book(s))
        except Exception as e:  # noqa: BLE001
            print(f"KuCoin list unavailable: {e}", flush=True)

        # MEXC
        try:
            info = _json("GET", "https://api.mexc.com/api/v3/exchangeInfo")
            tickers = _json("GET", "https://api.mexc.com/api/v3/ticker/24hr")
            by_symbol = {t["symbol"]: t for t in tickers} if isinstance(tickers, list) else {}
            for i in info.get("symbols", []):
                if i.get("quoteAsset") != "USDT":
                    continue
                base = i.get("baseAsset", "")
                if base not in xstocks:
                    continue
                if not _xstocks_price_ok(_num((by_symbol.get(i.get("symbol")) or {}).get("lastPrice")), xstocks, base):
                    continue
                m = xstocks_meta("mexc", "MEXC", base, i["symbol"])
                if m:
                    add(m, lambda s=i["symbol"]: _mexc_candles(s), lambda s=i["symbol"]: _mexc_book(s))
        except Exception as e:  # noqa: BLE001
            print(f"MEXC list unavailable: {e}", flush=True)

    # OKX tokenized stocks (SPOT instruments in category 3)
    try:
        j = _json("GET", "https://www.okx.com/api/v5/public/instruments", params={"instType": "SPOT"})
        best = {}
        for i in j.get("data", []):
            base = str(i.get("baseCcy", ""))
            if str(i.get("instCategory")) != "3" or i.get("quoteCcy") not in ("USDT", "USDC") or not base.startswith("X"):
                continue
            old = best.get(base)
            if old is None or (old.get("quoteCcy") != "USDT" and i.get("quoteCcy") == "USDT"):
                best[base] = i
        for base, i in best.items():
            add({"venue": "okx", "exchange": "OKX", "issuer": "OKX", "group": "crypto_okx", "kind": "token",
                 "other": base, "raw_symbol": i["instId"], "us_key": key(base[1:]), "note": "OKX tokenized stock"},
                lambda s=i["instId"]: _okx_candles(s), lambda s=i["instId"]: _okx_book(s))
    except Exception as e:  # noqa: BLE001
        print(f"OKX list unavailable: {e}", flush=True)
        notes.append("OKX's tokenized stock list could not be loaded.")

    # Binance bStocks: discover symbols from CoinGecko's bStocks category, then require the Binance pair
    bstocks = set()
    try:
        bstocks = _coingecko_bstocks()
        if bstocks:
            stockapp.store_bytes(json.dumps(sorted(bstocks)).encode(), "bstocks_coingecko.json", DATASET, captured)
    except Exception as e:  # noqa: BLE001
        print(f"CoinGecko bStocks list unavailable: {e}", flush=True)
    if not bstocks:
        bstocks = set(BSTOCKS_FALLBACK)
        notes.append("CoinGecko's bStocks list was unavailable; the last known bStocks symbols were used for Binance.")
    try:
        j = _json("GET", "https://api.binance.com/api/v3/exchangeInfo")
        for i in j.get("symbols", []):
            base = str(i.get("baseAsset", ""))
            if i.get("quoteAsset") != "USDT" or i.get("status") != "TRADING" or base not in bstocks or not base.endswith("B"):
                continue
            sym = i["symbol"]
            add({"venue": "binance", "exchange": "Binance", "issuer": "bStocks", "group": "crypto_bstocks",
                 "kind": "token", "other": base, "raw_symbol": sym, "us_key": key(base[:-1]),
                 "note": "Binance bStocks token, one share held by a custodian"},
                lambda s=sym: _binance_candles(s), lambda s=sym: _binance_book(s))
    except Exception as e:  # noqa: BLE001
        print(f"Binance bStocks list unavailable: {e}", flush=True)
        notes.append("Binance's bStocks list could not be loaded.")

    # Coinbase: record whether it lists tokenized stocks (currently none)
    note = _coinbase_note(xstocks)
    if note:
        notes.append(note)

    def work(fn, book_fn):
        rows = fn()
        book = None
        if rows and book_fn is not None:
            try:
                book = _book_summary(*book_fn())
            except Exception:  # noqa: BLE001: a missing book should not drop the price history
                book = None
        return rows, book

    stored, missing = [], []
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(work, fn, book_fn): (meta, fn, book_fn) for meta, fn, book_fn in tasks}
        for fut in as_completed(futures):
            meta = futures[fut][0]
            try:
                rows, book = fut.result()
                df = _frame(rows) if rows else pd.DataFrame()
            except Exception as e:  # noqa: BLE001: skip one listing, keep the rest
                print(f"no prices for {meta['venue']} {meta['raw_symbol']}: {e}", flush=True)
                missing.append(f"{meta['venue']}:{meta['raw_symbol']}")
                continue
            if df.empty:
                missing.append(f"{meta['venue']}:{meta['raw_symbol']}")
                continue
            filename = f"{meta['venue']}__{_safe(meta['raw_symbol'])}.csv"
            stockapp.store_bytes(df.to_csv(index=False).encode(), filename, DATASET, captured)
            entry = meta | {"file": filename}
            if book is not None:
                entry["book"] = book
            stored.append(entry)

    if not stored:
        raise stockapp.Empty("no crypto stock listings fetched")
    stored.sort(key=lambda r: (r["venue"], r["other"]))
    meta = {"fetched": captured, "pairs": stored, "missing": missing, "notes": notes}
    path = stockapp.store_bytes(json.dumps(meta, indent=1).encode(), "meta.json", DATASET, captured)
    counts = Counter(p["venue"] for p in stored)
    print(f"{len(stored)} crypto stock listings from {len(counts)} venues: "
          + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())) + (f"; {len(missing)} had no prices" if missing else ""))
    for n in notes:
        print("note:", n)
    return path.parent
