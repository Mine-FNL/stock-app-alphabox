"""Fund facts from Yahoo Finance (free, unofficial, through yfinance), for the Funds & ETFs screen (web/funds.js).

    fetch()   one compact snapshot into raw/yahoo-funds/<UTC time>/funds.json.gz: for each of the ~122 funds and ETFs on the
              Portfolio Risk page: name, category, family, legal type, total assets, expense ratio, turnover, yield, NAV,
              inception date, 3-year beta, asset classes, sector weights, top 10 holdings, bond ratings and bond duration and
              maturity. Percentages and weights are fractions (0.000945 is 0.0945%); assets are dollars; inception is a date.

Yahoo can leave fields out or refuse a request; a fund with one part missing still keeps the other, and a ticker with nothing at
all is listed under "missing" rather than stopping the snapshot. A partial result is saved too. The build (scripts/build_funds.py)
joins this with the daily total returns already built for the risk page; it works without this file, showing returns only.
"""
import datetime as dt
import gzip
import json
import math
import pathlib
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import stockapp
from stockapp import yahoo

DATASET = "yahoo-funds"
# The 122 funds and ETFs whose daily prices the risk page keeps (the coins have no fund facts).
TICKERS = tuple(t for t in yahoo.FUNDS if t not in ("BTC-USD", "ETH-USD"))
ASSET_CLASSES = {"cashPosition": "cash", "stockPosition": "stocks", "bondPosition": "bonds",
                 "preferredPosition": "preferred", "convertiblePosition": "convertible", "otherPosition": "other"}
EQUITY_FIELDS = {"Price/Earnings": "price_to_earnings", "Price/Book": "price_to_book", "Price/Sales": "price_to_sales",
                 "Price/Cashflow": "price_to_cashflow", "Median Market Cap": "median_market_cap",
                 "3 Year Earnings Growth": "earnings_growth_3y"}


def num(v) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def text(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, float) and not math.isfinite(v):
        return None
    s = str(v).strip()
    return None if s in ("", "nan", "NaN", "None", "<NA>") else s


def unix_date(v) -> str | None:
    x = num(v)
    if x is None or x <= 0:
        return None
    if x > 1e11:                       # milliseconds, should Yahoo ever send them
        x /= 1000
    try:
        return dt.datetime.fromtimestamp(x, dt.timezone.utc).date().isoformat()
    except (OverflowError, OSError, ValueError):
        return None


def cell(df, row: str, col: str) -> float | None:
    """One number from a yfinance table (rows are measures, columns are the fund and its category average)."""
    if df is None:
        return None
    try:
        if row not in df.index or col not in df.columns:
            return None
        return num(df.loc[row, col])
    except (KeyError, TypeError, ValueError):
        return None


def numbers(d) -> dict[str, float]:
    if not isinstance(d, dict):
        return {}
    out = {}
    for k, v in d.items():
        x = num(v)
        if x is not None:
            out[str(k)] = x
    return out


def fund_attr(fund, name: str):
    if fund is None:
        return None
    try:
        return getattr(fund, name)
    except Exception:                  # noqa: BLE001: one missing part of the fund's page is left as missing
        return None


def compact(ticker: str, info: dict | None, fund=None) -> dict:
    """One fund's kept facts, from yfinance's info dict and FundsData object (either may be missing)."""
    info = info if isinstance(info, dict) else {}
    overview = fund_attr(fund, "fund_overview") or {}
    overview = overview if isinstance(overview, dict) else {}
    ops = fund_attr(fund, "fund_operations")
    holdings = fund_attr(fund, "top_holdings")
    bonds = fund_attr(fund, "bond_holdings")
    equity = fund_attr(fund, "equity_holdings")

    expense = cell(ops, "Annual Report Expense Ratio", ticker)
    if expense is None:
        e = num(info.get("netExpenseRatio"))
        expense = None if e is None else e / 100
    if expense is None:
        e = num(info.get("annualReportExpenseRatio"))
        expense = None if e is None else (e / 100 if e > 1 else e)
    turnover = cell(ops, "Annual Holdings Turnover", ticker)

    yld = num(info.get("yield"))
    if yld is None:
        dy = num(info.get("dividendYield"))
        yld = None if dy is None else dy / 100

    assets = num(info.get("totalAssets"))
    if assets is None:
        assets = num(info.get("netAssets"))

    top = []
    if holdings is not None and getattr(holdings, "shape", (0,))[0]:
        try:
            for sym, row in holdings.iterrows():
                wt = num(row.get("Holding Percent"))
                if wt is None:
                    continue
                sym_s = text(sym) or str(sym)
                top.append([sym_s, text(row.get("Name")) or sym_s, wt])
        except Exception:              # noqa: BLE001
            top = []

    asset_classes = {}
    raw_classes = fund_attr(fund, "asset_classes")
    if isinstance(raw_classes, dict):
        for k, label in ASSET_CLASSES.items():
            x = num(raw_classes.get(k))
            if x is not None:
                asset_classes[label] = x

    bond_holdings = {}
    for label, key in (("Duration", "duration"), ("Maturity", "maturity")):
        x = cell(bonds, label, ticker)
        if x is not None:
            bond_holdings[key] = x
    try:
        if bonds is not None and "Credit Quality" in bonds.index and ticker in bonds.columns:
            cq = text(bonds.loc["Credit Quality", ticker])
            if cq is not None:
                bond_holdings["credit_quality"] = cq
    except (KeyError, TypeError, ValueError):
        pass

    equity_holdings = {}
    for label, key in EQUITY_FIELDS.items():
        x = cell(equity, label, ticker)
        if x is not None:
            equity_holdings[key] = x

    price = num(info.get("regularMarketPrice"))
    if price is None:
        price = num(info.get("previousClose"))

    return {
        "ticker": ticker,
        "name": text(info.get("longName")) or text(info.get("shortName")),
        "short_name": text(info.get("shortName")),
        "category": text(info.get("category")) or text(overview.get("categoryName")),
        "family": text(info.get("fundFamily")) or text(overview.get("family")),
        "legal_type": text(info.get("legalType")) or text(overview.get("legalType")),
        "quote_type": text(info.get("quoteType")),
        "currency": text(info.get("currency")),
        "exchange": text(info.get("exchange")),
        "assets": assets,
        "expense_ratio": expense,
        "turnover": turnover,
        "yield": yld,
        "nav": num(info.get("navPrice")),
        "price": price,
        "inception": unix_date(info.get("fundInceptionDate")),
        "beta_3y": num(info.get("beta3Year")),
        "has_info": bool(info),
        "has_fund_data": fund is not None,
        "asset_classes": asset_classes,
        "sector_weights": numbers(fund_attr(fund, "sector_weightings")),
        "top_holdings": top,
        "bond_ratings": numbers(fund_attr(fund, "bond_ratings")),
        "bond_holdings": bond_holdings,
        "equity_holdings": equity_holdings,
    }


def fetch_one(ticker: str, retries: int = 2) -> tuple[dict, list[str]]:
    """One ticker: info and fund data, each retried with a short pause. Raises when both come back empty."""
    import yfinance as yf
    info, fund, errors = {}, None, []
    for attempt in range(retries + 1):
        try:
            got = yf.Ticker(ticker).info
            if isinstance(got, dict) and got:
                info = got
                break
            errors.append("info: empty")
        except Exception as e:         # noqa: BLE001: Yahoo being down or refusing is retried, then recorded
            errors.append(f"info: {type(e).__name__}: {str(e)[:160]}")
        if attempt < retries:
            time.sleep(1.5 * (attempt + 1))
    for attempt in range(retries + 1):
        try:
            fd = yf.Ticker(ticker).funds_data
            # touch every part here, while retries still apply
            for name in ("fund_overview", "fund_operations", "asset_classes", "top_holdings", "sector_weightings",
                         "bond_ratings", "bond_holdings", "equity_holdings"):
                getattr(fd, name)
            fund = fd
            break
        except Exception as e:         # noqa: BLE001
            msg = f"{type(e).__name__}: {str(e)[:160]}"
            if "No Fund data found" in msg:
                errors.append("fund data: not available")
                break
            errors.append(f"fund data: {msg}")
        if attempt < retries:
            time.sleep(1.5 * (attempt + 1))
    if not info and fund is None:
        raise RuntimeError("; ".join(errors) or "Yahoo returned nothing")
    return compact(ticker, info, fund), errors


def fetch(tickers=TICKERS, workers: int = 4, retries: int = 2, captured: str | None = None) -> pathlib.Path:
    """Every ticker into one new raw/yahoo-funds/<UTC time>/ folder as funds.json.gz. Saves what it got even if a ticker fails."""
    captured = captured or stockapp.captured_now()
    tickers = list(tickers)
    results, failures, notes = {}, {}, {}
    workers = max(1, min(int(workers), 8))
    pool = ThreadPoolExecutor(max_workers=workers)
    futures = {pool.submit(fetch_one, t, retries): t for t in tickers}
    try:
        for i, fut in enumerate(as_completed(futures), 1):
            t = futures[fut]
            try:
                rec, errs = fut.result()
            except Exception as e:     # noqa: BLE001: one missing fund never stops the snapshot
                failures[t] = str(e)[:300]
                print(f"[{i}/{len(tickers)}] {t} missing: {str(e)[:120]}", flush=True)
                continue
            results[t] = rec
            if errs:
                notes[t] = errs
            bits = (["info"] if rec["has_info"] else []) + (["fund data"] if rec["has_fund_data"] else [])
            print(f"[{i}/{len(tickers)}] {t} " + ("+".join(bits) if bits else "empty") +
                  (f" ({len(rec['top_holdings'])} holdings)" if rec["top_holdings"] else "") +
                  (f" - {'; '.join(errs)}" if errs else ""), flush=True)
    except KeyboardInterrupt:
        print("stopped early: saving what was fetched so far", flush=True)
        for f in futures:
            f.cancel()
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    if not results:
        raise stockapp.Empty("Yahoo returned no fund data")
    payload = {"fetched_at": captured, "count": len(results), "tickers": tickers,
               "missing": sorted(failures), "failures": failures, "notes": notes,
               "funds": {t: results[t] for t in sorted(results)}}
    raw = gzip.compress(json.dumps(payload, separators=(",", ":"), allow_nan=False).encode(), mtime=0)
    dest = stockapp.store_bytes(raw, "funds.json.gz", DATASET, captured)
    print(f"{len(results)} of {len(tickers)} funds saved to {dest.parent}" +
          (f"; missing: {' '.join(sorted(failures))}" if failures else ""), flush=True)
    return dest.parent
