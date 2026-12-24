"""Listed option chains from Yahoo Finance (free, unofficial, through yfinance), for the Options screen on a company's Research page.

    fetch(tickers)   into raw/yahoo-options/<UTC time>/chains.json.gz: one record per ticker with its spot price and, for a
                     selection of expiry dates, the call and put rows Yahoo holds (strike, bid, ask, last, volume, open
                     interest, implied volatility). Keep the expiries worth drawing: the next few weeklies, one monthly expiry
                     in each of the next six months, the quarterly triple/quadruple witching dates within a year, and the
                     farthest expiry within two years (long-dated options).

Yahoo's chain is a snapshot: bid, ask and open interest as of the fetch. A ticker without an expiry list is left out and
reported. The page only shows market quotes when a chain is stored; otherwise it prices options from the stock's own history.
"""
import concurrent.futures
import datetime as dt
import gzip
import json
import math
import pathlib
import time

import stockapp

DATASET = "yahoo-options"
MAX_EXPIRY = 12
YEARS_AHEAD = 2

# Widely traded option names: the largest US companies, big ETFs and the most active retail names. Any other company still has
# the model-priced screen; add symbols here (or pass tickers to fetch) to store real quotes for them too.
UNIVERSE = (
    "AAPL MSFT NVDA AMZN GOOGL GOOG META TSLA AVGO AMD NFLX ADBE CRM ORCL CSCO INTC QCOM TXN MU AMAT LRCX KLAC ASML ARM "
    "SMCI PLTR SNOW CRWD PANW NOW INTU IBM ACN UBER ABNB SHOP SQ PYPL COIN HOOD SOFI MSTR MARA RIOT CLSK "
    "JPM BAC WFC C GS MS SCHW BLK V MA AXP BRK-B "
    "UNH JNJ LLY PFE MRK ABBV TMO ABT AMGN GILD BMY CVS MRNA "
    "WMT COST HD LOW TGT NKE SBUX MCD DIS CMCSA T KO PEP PG PM MO "
    "XOM CVX COP SLB OXY CAT DE BA GE HON UPS FDX LMT RTX "
    "SPY QQQ IWM DIA VOO VTI TLT HYG GLD SLV USO XLE XLF XLK XLV XLU XLI XLY XLP XLB XLRE XLC SMH SOXX TQQQ SQQQ UVXY ARKK KRE XBI ITA "
    "RIVN LCID F GM T BABA TSM NIO XPEV LI JD PDD SNAP RBLX U ROKU DKNG ZM DOCU TWLO DDOG NET OKTA CRWV"
).split()


def _date(s: str) -> dt.date:
    return dt.date.fromisoformat(str(s)[:10])


def _monthly(d: dt.date) -> bool:
    """An expiry near the third Friday (which moves to the Thursday when the Friday is a market holiday)."""
    return 14 <= d.day <= 22 and d.weekday() in (3, 4)


def _witching_month(d: dt.date) -> bool:
    return d.month in (3, 6, 9, 12)


def pick_expiries(all_: list[str], today: dt.date, max_n: int = MAX_EXPIRY) -> list[str]:
    """The expiries to keep, soonest first: the next three, a monthly expiry in each of the next six months, the quarterly
    witching expiries within a year, and the farthest within two years. Deduplicated and capped."""
    dates = sorted(d for d in (_date(x) for x in all_) if d >= today)
    if not dates:
        return []
    keep: list[dt.date] = []

    def add(d: dt.date | None) -> None:
        if d is not None and d not in keep:
            keep.append(d)

    for d in dates[:3]:
        add(d)
    monthlies = [d for d in dates if _monthly(d)]
    for m in range(6):
        start = (today.replace(day=1) + dt.timedelta(days=32 * m)).replace(day=1)
        hit = next((d for d in monthlies if d.year == start.year and d.month == start.month), None)
        add(hit)
    for d in monthlies:
        if (d - today).days <= 370 and _witching_month(d):
            add(d)
    last = [d for d in dates if (d - today).days <= 730]
    add(last[-1] if last else dates[-1])
    keep.sort()
    if len(keep) > max_n:
        keep = keep[:max_n]
    return [d.isoformat() for d in keep]


def _f(v, d: int = 4) -> float:
    try:
        x = float(v)
        return round(x, d) if math.isfinite(x) else 0.0
    except (TypeError, ValueError):
        return 0.0


def clean_rows(rows: list[dict], spot: float) -> list[list]:
    """[strike, bid, ask, last, volume, open interest, implied volatility] per contract, near the money, live or held."""
    out = []
    for r in rows:
        k = _f(r.get("strike"))
        if k <= 0 or not (spot * .35 <= k <= spot * 2.5):
            continue
        bid, ask, last = _f(r.get("bid")), _f(r.get("ask")), _f(r.get("lastPrice"))
        vol, oi = int(_f(r.get("volume"), 0)), int(_f(r.get("openInterest"), 0))
        if bid <= 0 and ask <= 0 and last <= 0 and vol <= 0 and oi <= 0:
            continue
        iv = _f(r.get("impliedVolatility"))
        if iv < .01 or iv > 5:
            iv = 0.0
        out.append([round(k, 4), bid, ask, last, vol, oi, iv])
    return sorted(out, key=lambda x: x[0])


def chain_rows(df, spot: float) -> list[list]:
    """Rows of a yfinance option DataFrame (calls or puts) as compact arrays."""
    if df is None or len(df) == 0:
        return []
    return clean_rows(df.to_dict("records"), spot)


def _spot(tk) -> float | None:
    try:
        fi = tk.fast_info
        x = _f(fi.get("lastPrice"), 4) or _f(getattr(fi, "last_price", None), 4) or _f(fi.get("last_price"), 4)
        if x > 0:
            return x
    except Exception:  # noqa: BLE001: fast_info can fail while the chain still loads
        pass
    return None


def fetch_ticker(ticker: str, today: dt.date | None = None, tries: int = 2) -> dict | None:
    """One ticker's chain, retried on a transient failure; None when Yahoo has nothing for it."""
    import yfinance as yf
    today = today or dt.date.today()
    for attempt in range(tries):
        try:
            tk = yf.Ticker(ticker.replace("-", ".") if "-" in ticker else ticker)
            options = list(tk.options or [])
            if not options:
                return None
            spot = _spot(tk)
            if not spot:
                return None
            chosen = pick_expiries(options, today)
            exps = []
            for e in chosen:
                c = tk.option_chain(e)
                exps.append({"d": e, "c": chain_rows(c.calls, spot), "p": chain_rows(c.puts, spot)})
            if any(x["c"] or x["p"] for x in exps):
                return {"s": spot, "e": exps}
            return None
        except Exception as e:  # noqa: BLE001: Yahoo errors come in many shapes
            if attempt == tries - 1:
                print(f"no option chain for {ticker}: {e}", flush=True)
            else:
                time.sleep(1.5 * (attempt + 1))
    return None


def fetch(tickers=None, parallel: int = 6) -> pathlib.Path:
    """Fetch the chains into a new raw/yahoo-options/<UTC time>/ folder; tickers with no chain are reported."""
    captured, today = stockapp.captured_now(), dt.date.today()
    want = list(dict.fromkeys(tickers or UNIVERSE))
    out, missing = {}, []
    with concurrent.futures.ThreadPoolExecutor(max_workers=parallel) as pool:
        jobs = {pool.submit(fetch_ticker, t, today): t for t in want}
        for i, f in enumerate(concurrent.futures.as_completed(jobs), 1):
            t = jobs[f]
            try:
                rec = f.result()
            except Exception as e:  # noqa: BLE001
                print(f"{t}: {e}", flush=True)
                rec = None
            if rec:
                out[t] = rec
            else:
                missing.append(t)
            if i % 15 == 0 or i == len(want):
                print(f"{i}/{len(want)} tickers, {len(out)} chains", flush=True)
    if not out:
        raise stockapp.Empty("Yahoo returned no option chains")
    payload = {"at": captured, "tickers": out, "missing": sorted(missing)}
    blob = gzip.compress(json.dumps(payload, separators=(",", ":"), allow_nan=False).encode(), compresslevel=6)
    path = stockapp.store_bytes(blob, "chains.json.gz", DATASET, captured)
    print(f"{len(out)} chains, {sum(len(x['e']) for x in out.values())} expiries"
          + (f"; no chain for {' '.join(sorted(missing))}" if missing else ""))
    return path


def _five(v):
    return None if v is None or not math.isfinite(v) else float(f"{v:.5g}")


def _date_of(ts: str) -> dt.date | None:
    """The snapshot's date from its folder name: 20261224T2200Z -> 2026-12-24."""
    try:
        return dt.date(int(ts[:4]), int(ts[4:6]), int(ts[6:8]))
    except (TypeError, ValueError):
        return None


def flow_feed(chains: dict, listed=None) -> dict:
    """Market-wide options activity from one or more stored chains.

    Returns {"at": YYYY-MM-DD, "n": tickers with quotes, "stocks": [...], "contracts": [...], "unusual": [...]}:
      stocks     one row per ticker, highest estimated premium first:
                 [ticker, call premium, put premium, call volume, put volume, put/call volume, call open interest, put open interest]
      contracts  the largest contracts by estimated premium: [ticker, expiry, C/P, strike, mid, IV, volume, open interest,
                 estimated premium, spot, days to expiry, volume / open interest]
      unusual    contracts whose volume is high against open interest (volume >= 100, volume / open interest >= 0.5,
                 premium >= $25,000), largest ratio first, same row shape.
    Premium is the bid/ask midpoint (or last trade when no two-sided quote) times volume times 100, an estimate.
    """
    tickers = chains.get("tickers") or {}
    at = _date_of(str(chains.get("at") or ""))
    allow = set(listed) if listed is not None else None
    stocks, contracts, unusual = [], [], []
    for t, rec in tickers.items():
        if allow is not None and t not in allow:
            continue
        spot = _f((rec or {}).get("s"), 4)
        if spot <= 0:
            continue
        cvol = pvol = coi = poi = 0
        cprem = pprem = 0.0
        seen = False
        for ex in (rec or {}).get("e") or []:
            expiry = str(ex.get("d") or "")[:10]
            try:
                exp = dt.date.fromisoformat(expiry)
            except ValueError:
                continue
            dte = (exp - at).days if at else None
            for kind, rows in (("C", ex.get("c") or []), ("P", ex.get("p") or [])):
                for row in rows:
                    if len(row) < 7:
                        continue
                    strike, bid, ask, last, vol, oi, iv = row[:7]
                    strike, bid, ask, last = _f(strike, 4), _f(bid, 4), _f(ask, 4), _f(last, 4)
                    vol, oi = int(_f(vol, 0)), int(_f(oi, 0))
                    iv = _f(iv, 4)
                    if strike <= 0 or (vol <= 0 and oi <= 0):
                        continue
                    seen = True
                    if kind == "C":
                        cvol += max(0, vol)
                        coi += max(0, oi)
                    else:
                        pvol += max(0, vol)
                        poi += max(0, oi)
                    price = (bid + ask) / 2 if bid > 0 and ask > 0 else (last if last > 0 else 0.0)
                    prem = price * max(0, vol) * 100 if price > 0 and vol > 0 else 0.0
                    if prem <= 0:
                        continue
                    if kind == "C":
                        cprem += prem
                    else:
                        pprem += prem
                    ratio = vol / oi if oi > 0 else None
                    row_ = [t, expiry, kind, strike, price, iv if iv > 0 else None, vol, oi, prem, spot, dte, ratio]
                    contracts.append(row_)
                    if vol >= 100 and oi > 0 and ratio is not None and ratio >= .5 and prem >= 25000:
                        unusual.append(row_)
        if seen and (cvol + pvol > 0 or coi + poi > 0):
            stocks.append([t, _five(cprem), _five(pprem), cvol, pvol, _five(pvol / cvol) if cvol > 0 else None, coi, poi])
    stocks.sort(key=lambda r: -((r[1] or 0) + (r[2] or 0)))
    contracts.sort(key=lambda r: -r[8])
    unusual.sort(key=lambda r: (-(r[11] or 0), -r[8]))
    return {"at": f"{at:%Y-%m-%d}" if at else None, "n": len(stocks), "stocks": stocks,
            "contracts": contracts[:80], "unusual": unusual[:60]}
