"""Bond maturities across every listed company, one compact file for the Bonds page.

    python scripts/build_bond_expiries.py        # after build_stock_pages.py and extract.py bonds; writes
                                                 # data/derived/stock-lookup/site/bond-expiries.json

Reads data/derived/stock-lookup/bonds.parquet (scripts/extract.py bonds; stockapp/bonds.py says how the SEC files become
one row per bond) and the ticker table, and keeps every bond of a listed company that is due today or later. A bond is a
row: company ticker and name, due date (or only the year when the term sheet gave no day), coupon, whether it floats or
converts, currency, amount sold as reported on the term sheet, that amount in US dollars, what US funds report holding,
price, an issuer name when it differs from the company, and whether it is in default.

Output:
  as_of       the site's price date (or the build day when that isn't known)
  summary     bond and company counts, and how many have an amount sold
  years       one row per maturity year: bond and company counts, convertible count, amount sold in US dollars where
              reported (null when none is), and what US funds hold
  issuers     one row per company: bond count, amount sold in US dollars, US fund holdings and next maturity
  currencies  currencies the bonds are issued in, sorted
  bonds       the rows, soonest due first; a figure that can't be worked out is null, never zero

Without bonds.parquet the file is left out and the page says no bond maturities are on file yet.
"""
import datetime as dt
import json
import math
import pathlib
import re
import sys

import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import stockapp  # noqa: E402
from stockapp import bonds as bond_math  # noqa: E402

VERSION = 1
DATA = stockapp.DERIVED / "stock-lookup"
OUT = DATA / "site/bond-expiries.json"


def finite(v):
    if v is None or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def rnd(v, decimals: int = 2):
    x = finite(v)
    return None if x is None else round(x, decimals)


def flag(v) -> bool:
    try:
        return bool(v) if pd.notna(v) else False
    except (TypeError, ValueError):
        return False


def cik_of(secfilings) -> str | None:
    m = re.search(r"CIK=0*(\d+)", str(secfilings or ""))
    return m.group(1) if m else None


def norm_cik(v) -> str | None:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, float) and not math.isfinite(v):
        return None
    s = str(v).strip()
    if s.endswith(".0"):
        s = s[:-2]
    s = s.lstrip("0")
    return s or ("0" if str(v).strip() else None)


def companies(tickers_path: pathlib.Path, index_path: pathlib.Path):
    """cik -> (ticker, name): the site's ticker for each company, preferring the order of the site index."""
    if not tickers_path.is_file():
        return {}
    t = pd.read_parquet(tickers_path, columns=["table", "isdelisted", "ticker", "name", "secfilings"])
    t = t[(t.table == "stocks") & (t.isdelisted == "N") & t.ticker.notna()].copy()
    t["cik"] = t.secfilings.map(cik_of)
    t = t[t.cik.notna()]
    rank = {}
    if index_path.is_file():
        try:
            ix = json.loads(index_path.read_text())
            rank = {r[0]: i for i, r in enumerate(ix.get("list") or []) if isinstance(r, list) and r}
        except (OSError, ValueError):
            rank = {}
    out = {}
    for r in t.sort_values(["ticker"]).itertuples():
        key = norm_cik(r.cik)
        if key is None:
            continue
        pick = (rank.get(r.ticker, len(rank) + 1), r.ticker)
        old = out.get(key)
        if old is None or pick < old[0]:
            out[key] = (pick, r.ticker, str(r.name) if pd.notna(r.name) and str(r.name).strip() else r.ticker)
    return {k: (v[1], v[2]) for k, v in out.items()}


def price_date(index_path: pathlib.Path, today: dt.date | None) -> dt.date:
    if today is None and index_path.is_file():
        try:
            raw = str(json.loads(index_path.read_text()).get("prices") or "")
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
                today = dt.date.fromisoformat(raw)
        except (OSError, ValueError):
            today = None
    return today or dt.datetime.now(dt.timezone.utc).date()


def build(bonds_path=None, tickers_path=None, index_path=None, today: dt.date | None = None) -> dict | None:
    """The Bonds page's object from bonds.parquet and the ticker table, or None when bonds.parquet is missing/empty."""
    bonds_path = pathlib.Path(bonds_path) if bonds_path is not None else DATA / "bonds.parquet"
    tickers_path = pathlib.Path(tickers_path) if tickers_path is not None else DATA / "tickers.parquet"
    index_path = pathlib.Path(index_path) if index_path is not None else DATA / "site/index.json"
    if not bonds_path.is_file():
        return None
    try:
        b = pd.read_parquet(bonds_path)
    except Exception:                         # noqa: BLE001 — a broken parquet leaves the page out
        return None
    if b.empty or "cik" not in b.columns:
        return None
    as_of_date = price_date(index_path, today)
    names = companies(tickers_path, index_path)
    rows = []
    for r in b.to_dict("records"):
        key = norm_cik(r.get("cik"))
        company = names.get(key)
        if company is None:
            continue
        t, name = company
        due_ts = pd.to_datetime(r.get("due"), errors="coerce")
        due = None if pd.isna(due_ts) else due_ts.date()
        y = due.year if due is not None else None
        if y is None:
            raw_y = finite(r.get("year"))
            y = int(raw_y) if raw_y is not None and 1900 <= raw_y <= 2200 else None
        if y is None or y < 1900 or y > 2200:
            continue
        if due is not None:
            if due < as_of_date:
                continue
            y = due.year
        elif y < as_of_date.year:
            continue
        coupon = finite(r.get("coupon"))
        typ = str(r.get("type") or "")
        floating = typ in ("Floating", "Variable")
        conv = flag(r.get("conv"))
        bad = flag(r.get("default"))
        cur = r.get("cur") if isinstance(r.get("cur"), str) and r.get("cur") else None
        sold = finite(r.get("sold"))
        if sold is not None and sold <= 0:
            sold = None
        fx = finite(r.get("fx"))
        if sold is None:
            usd_sold = None
        elif cur == "USD":
            usd_sold = sold
        elif fx is not None:
            usd_sold = sold * fx
        else:
            usd_sold = None
        held = finite(r.get("held_usd"))
        px = finite(r.get("px"))
        issuer = r.get("issuer") if isinstance(r.get("issuer"), str) and r.get("issuer").strip() else None
        by = issuer if issuer and bond_math.core(issuer) != bond_math.core(name) else None
        rows.append([t, name, due.isoformat() if due else None, int(y), rnd(coupon, 4), bool(floating), bool(conv),
                     cur, rnd(sold, 2), rnd(usd_sold, 2), rnd(held, 2), rnd(px, 4), by, bool(bad)])
    rows.sort(key=lambda x: (x[2] or f"{x[3]:04d}-12-31", x[3], x[0], x[1], x[4] if x[4] is not None else -1))
    by_year: dict[int, dict] = {}
    for r in rows:
        y = r[3]
        d = by_year.setdefault(y, {"y": y, "n": 0, "tickers": set(), "conv": 0, "usd": 0.0, "known": 0, "conv_usd": 0.0,
                                   "conv_known": 0, "held": 0.0, "held_known": 0})
        d["n"] += 1
        d["tickers"].add(r[0])
        if r[6]:
            d["conv"] += 1
        if r[9] is not None:
            d["known"] += 1
            d["usd"] += r[9]
            if r[6]:
                d["conv_known"] += 1
                d["conv_usd"] += r[9]
        if r[10] is not None:
            d["held_known"] += 1
            d["held"] += r[10]
    years = []
    for y in sorted(by_year):
        d = by_year[y]
        years.append({"y": y, "n": d["n"], "companies": len(d["tickers"]), "convertible": d["conv"],
                      "known": d["known"], "usd": rnd(d["usd"], 2) if d["known"] else None,
                      "conv_usd": rnd(d["conv_usd"], 2) if d["conv_known"] else None,
                      "held_usd": rnd(d["held"], 2) if d["held_known"] else None})
    issuer_map: dict[str, dict] = {}
    for r in rows:
        d = issuer_map.setdefault(r[0], {"ticker": r[0], "name": r[1], "bonds": 0, "usd": 0.0, "usd_known": 0,
                                         "held": 0.0, "held_known": 0, "next_key": None, "next_due": None,
                                         "next_year": r[3]})
        d["bonds"] += 1
        if r[9] is not None:
            d["usd_known"] += 1
            d["usd"] += r[9]
        if r[10] is not None:
            d["held_known"] += 1
            d["held"] += r[10]
        due_key = r[2] or f"{r[3]:04d}-12-31"
        if d["next_key"] is None or due_key < d["next_key"]:
            d["next_key"] = due_key
            d["next_due"] = r[2]
            d["next_year"] = r[3]
    issuers = []
    for d in sorted(issuer_map.values(), key=lambda x: (x["next_key"], x["ticker"])):
        issuers.append({"ticker": d["ticker"], "name": d["name"], "bonds": d["bonds"],
                        "amount_sold_usd": rnd(d["usd"], 2) if d["usd_known"] else None,
                        "held_by_us_funds_usd": rnd(d["held"], 2) if d["held_known"] else None,
                        "next_due": d["next_due"], "next_maturity_year": d["next_year"]})
    currencies = sorted({r[7] for r in rows if isinstance(r[7], str) and r[7]})
    with_usd = [r[9] for r in rows if r[9] is not None]
    out = {"v": VERSION, "as_of": as_of_date.isoformat(),
           "summary": {"bonds": len(rows), "companies": len({r[0] for r in rows}), "with_amount": len(with_usd),
                       "usd_sold": rnd(sum(with_usd), 2) if with_usd else None,
                       "convertible": sum(1 for r in rows if r[6])},
           "years": years, "issuers": issuers, "currencies": currencies, "bonds": rows}
    return out


def main() -> None:
    out = build()
    if out is None:
        print("no bonds data stored: bond expiries left out", file=sys.stderr)
        OUT.unlink(missing_ok=True)
        return
    text = json.dumps(out, separators=(",", ":"), allow_nan=False)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_name(OUT.name + ".tmp")
    tmp.write_text(text)
    tmp.replace(OUT)
    s = out["summary"]
    print(f"bond expiries to {out['as_of']}: {s['bonds']:,} bonds of {s['companies']:,} companies, {len(out['years'])} maturity years, {len(text):,} bytes")


if __name__ == "__main__":
    main()
