"""Work out every figure on the company page (web/company.html), one JSON file per US-listed company.

    python scripts/extract.py                             # first, after a new Sharadar fetch
    python scripts/build_stock_pages.py [--only AAPL,JPM]  # writes data/derived/stock-lookup/site/
    scripts/deploy.sh stock-data                           # puts them on the server

A research sheet on any US-listed company: fundamentals and financial lenses, now and a quarter ago, like an equity research
report. It describes a company; it is not a signal or advice. Figures are as first reported by the company. Amounts stay in the currency the
company reports in; anything set against its market value is converted to dollars first. A figure that can't be worked out is null
and shows as a dash, never as zero.
"""
import argparse
import bisect
import json
import math
import operator
import pathlib
import re
import shutil
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

import sys  # noqa: E402

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import stockapp  # noqa: E402
from stockapp import sec8k  # noqa: E402

DATA = stockapp.DERIVED / "stock-lookup"
TICKERS, EVENTS = DATA / "tickers.parquet", DATA / "events.parquet"
BACK = 3                                   # months: the "a quarter ago" the lenses are compared with
PEER_CAP, PEERS_MIN = 100e6, 12            # an industry's comparison group: at least this market value, and this many of them
# Sharadar's EVENTS codes (its descriptions table, table = eventcodes): most are 8-K items (81 is Item 8.01), and 34 to 37 are other forms
CODES = {"11": "Signed a major agreement", "12": "Ended a major agreement", "13": "Bankruptcy or receivership", "14": "Mine safety violations", "15": "Cybersecurity incident",
         "21": "Completed an acquisition or sale", "22": "Results released", "23": "Took on a financial obligation", "24": "Debt repayment triggered early",
         "25": "Restructuring or closure costs", "26": "Wrote down assets", "31": "A notice about its stock exchange listing", "32": "Sold unregistered shares",
         "33": "Changed shareholders' rights", "34": "A holder of over 5% reported a passive stake", "35": "A holder of over 5% reported a stake it may act on",
         "36": "Said a quarterly or annual report will be late", "37": "Tender offer for its shares", "40": "Changed auditor", "41": "Changed auditor",
         "42": "Past accounts can no longer be relied on", "51": "Change of control", "52": "Change of directors or executives", "53": "Changed its charter, bylaws or fiscal year",
         "54": "Paused trading in employee benefit plans", "55": "Changed or waived its code of ethics", "56": "Change in shell company status", "57": "Shareholder vote results",
         "58": "Shareholders nominated directors", **dict.fromkeys(("61", "62", "63", "64", "65"), "Asset-backed securities report"),
         "71": "Regulation FD disclosure", "81": "Other event (Item 8.01)"}
FORMS = {"34": "13G", "35": "13D", "36": "NT", "37": "TO"}
FOREIGN = "Other report"                                       # a foreign company's 6-K that the rules can't type     # the rest are 8-K items; 91 (exhibits attached) says nothing on its own
ALARM = {"13", "24", "26", "31", "36", "40", "41", "42"}

def notable(all_: dict[str, dict], last: str, days: int = 45, floor: float = 3e8) -> list[list]:
    """The market's filings worth a look, newest first, for the Research home: types that often carry bad news, activist stakes (13D),
    late-filing notices, tender offers and changes of control, at companies worth over `floor`. Each is [date, ticker, form, what],
    and the filing's link when the SEC's records have it."""
    since, out = f"{pd.Timestamp(last) - pd.Timedelta(days=days):%Y-%m-%d}", []
    for k, c in all_.items():
        if (c["cap"] or 0) < floor:
            continue
        out += [[d, k, form, what, *link] for d, what, bad, form, *link in c["events"] if d >= since and (bad or form in ("13D", "NT", "TO") or CODES["51"] in what)]
    return sorted(out, key=lambda r: (r[0], all_[r[1]]["cap"] or 0), reverse=True)[:80]


def filings(ev: pd.DataFrame) -> list[tuple]:
    """Each day's filings, one row per form: (date, form, codes). 8.01, the 8-K's catch-all item, is left out when the same 8-K names a specific one."""
    out = []
    for d, c in zip(ev.date, ev.eventcodes):
        cs = [c for c in dict.fromkeys(str(c).split("|")) if c in CODES]
        for form in dict.fromkeys(FORMS.get(c, "8-K") for c in cs):
            mine = [c for c in cs if FORMS.get(c, "8-K") == form]
            out.append((d, form, [c for c in mine if c != "81"] or mine))
    return out


def filing_url(cik: str, acc: str) -> str:
    """The EDGAR page of one filing, from the company's number and the filing's accession number: the folder's index page,
    which lists the filing's documents, its EX-99 press release among them."""
    return f"{sec8k.ARCHIVE}edgar/data/{cik}/{acc.replace('-', '')}/{acc}-index.htm"


def edgar(all_: dict[str, dict], recs: list[dict]) -> int:
    """Join the SEC's 8-Ks and 6-Ks (stockapp/sec8k.py) to each company's filings: a row gets the link to its own filing, and an
    "other event" says what it was when the rules can tell. Sharadar files a foreign company's 6-K under 8.01 too: those rows become
    6-Ks (by the SEC's record, or for ADRs and Canadian companies without one, by the kind of company). Sharadar dates a filing by
    the day it was filed, sometimes by the day of the event: both are tried. Rows become [date, labels, flag, form, link].
    Returns how many "other event" rows got a type."""
    by: dict[tuple, list[dict]] = {}
    for r in {r["acc"]: r for r in recs}.values():
        for d in dict.fromkeys((r.get("filed"), r.get("report"))):
            if d:
                by.setdefault((r["cik"], d), []).append(r)
    other, typed = [CODES["81"]], 0
    for c in all_.values():
        cik = (re.search(r"CIK=0*(\d+)", c.get("sec") or "") or [None, None])[1]
        foreign = str(c.get("kind") or "").startswith(("ADR", "Canadian"))
        for e in c["events"]:
            same = by.get((cik, e[0]), []) if e[3] == "8-K" else []
            if e[1] == other:          # the one Sharadar meant, when the company filed several that day
                same = [r for r in same if r.get("form") == "6-K" or r.get("items") and set(r["items"]) - {"9.01"} <= sec8k.OTHER] or same
            if len(same) == 1 or (same and e[1] == other):
                r = same[0]
                e[3] = r.get("form", "8-K")
                e.append(filing_url(r["cik"], r["acc"]))
                if e[1] == other:
                    k = sec8k.kind(r.get("text"), r.get("exhibit"))
                    e[1] = [k] if k else [FOREIGN] if e[3] == "6-K" else other
                    typed += bool(k)
            elif e[1] == other and foreign:
                e[1], e[3] = [FOREIGN], "6-K"
    return typed


# key: (lens, label, format, higher is better, for banks and insurers too)
METRICS = {
    "ey": ("value", "Earnings yield", "pct", True, True), "fcfy": ("value", "Free cash flow yield", "pct", True, False),
    "ebitday": ("value", "EBITDA / enterprise value", "pct", True, False), "salesy": ("value", "Sales / enterprise value", "x", True, False),
    "bp": ("value", "Book value / price", "x", True, True),
    "roic": ("quality", "Return on invested capital, before tax", "pct", True, False), "roe": ("quality", "Return on equity", "pct", True, True),
    "gpa": ("quality", "Gross profit / assets", "pct", True, False), "opm": ("quality", "Operating margin", "pct", True, False),
    "roa": ("quality", "Return on assets", "pct", True, True), "accr": ("quality", "Profit not yet in cash / assets", "pct", False, False),
    "rev_g": ("growth", "Revenue growth, last 12 months", "pct", True, True), "rev_c3": ("growth", "Revenue growth a year, 3 years", "pct", True, True),
    "revq_g": ("growth", "Revenue growth, last quarter", "pct", True, True), "opm_d": ("growth", "Change in operating margin, 1 year", "pts", True, False),
    "mom12": ("momentum", "Return over 12 months, skipping the last", "pct", True, True), "mom6": ("momentum", "Return over 6 months", "pct", True, True),
    "vol": ("stability", "Volatility, 1 year", "pct", False, True), "beta": ("stability", "Beta to the S&P 500, 2 years", "x", False, True),
    "dd": ("stability", "Deepest fall, 1 year", "pct", True, True), "lev": ("stability", "Debt / assets", "pct", False, False),
    "divy": ("payout", "Dividend yield", "pct", True, True), "bby": ("payout", "Net buyback yield", "pct", True, True)}
BANKS_ONLY = ("bp", "roe", "roa")          # shown for every company, but counted in a lens only for banks and insurers
LENSES = ("value", "quality", "growth", "momentum", "stability", "payout")


def ok(*v) -> bool:
    return all(x is not None and isinstance(x, (int, float, np.floating, np.integer)) and math.isfinite(x) for x in v)


def div(a, b, positive=True):
    """a / b, or None when either is missing, or b isn't above zero (a ratio to a negative base means nothing)."""
    return float(a / b) if ok(a, b) and (b > 0 if positive else b != 0) else None


def growth(now, then, years=1.0):
    return (now / then) ** (1 / years) - 1 if ok(now, then) and then > 0 and now > 0 else None


def at(rows: list[dict], end: pd.Timestamp, back_days: int, slack: int = 45) -> dict | None:
    """The report whose period ended `back_days` before `end`, give or take `slack`."""
    want, day = end - pd.Timedelta(days=back_days), operator.itemgetter("reportperiod")
    i = bisect.bisect_left(rows, want, key=day)                 # rows run in order of period, one each (reports())
    best = min(rows[max(i - 1, 0):i + 1], key=lambda r: abs((day(r) - want).days), default=None)
    return best if best and abs((day(best) - want).days) <= slack else None


def reports(f: pd.DataFrame) -> dict[str, list[dict]]:
    """A company's accounts as plain records by kind (ARQ, ART, ARY), in order of period, the last filed for each. The numbers leave
    pandas in one block: DataFrame.to_dict fetches them cell by cell, which was half of this script's time."""
    kinds = [d.kind == "f" for d in f.dtypes]
    num, text = f.columns[kinds].tolist(), f.columns[[not k for k in kinds]].tolist()
    names = num + text
    rows = [dict(zip(names, (*n, *t))) for n, t in zip(f[num].to_numpy().tolist(), zip(*(f[c].tolist() for c in text)))]
    by: dict[str, dict] = {}
    for r in sorted(rows, key=operator.itemgetter("reportperiod", "date")):
        by.setdefault(r["dimension"], {})[r["reportperiod"]] = r
    return {d: list(x.values()) for d, x in by.items()}


def piotroski(a: dict, b: dict) -> list[list]:
    """The nine checks: [what, passed or None, then, now]."""
    def test(name, x, y, f):
        return [name, bool(f(x, y)) if ok(x, y) else None]
    r = lambda d, n, m: div(d[n], d[m])
    up, down = (lambda x, y: x > y), (lambda x, y: x < y)
    return [test("Made a profit", a["netinc"], 0.0, up), test("Operations brought in cash", a["ncfo"], 0.0, up),
            test("More cash came in than profit was reported", a["ncfo"], a["netinc"], up),
            test("Return on assets rose", r(a, "netinc", "assets"), r(b, "netinc", "assets"), up),
            test("Long-term debt fell against assets", r(a, "debtnc", "assets"), r(b, "debtnc", "assets"), lambda x, y: x <= y),
            test("Short-term cover rose", a["currentratio"], b["currentratio"], up),
            test("No new shares on balance", a["sharesbas"], b["sharesbas"], lambda x, y: x <= y * 1.001),
            test("Gross margin rose", r(a, "gp", "revenue"), r(b, "gp", "revenue"), up),
            test("Sales per dollar of assets rose", r(a, "revenue", "assets"), r(b, "revenue", "assets"), up)]


def altman(a: dict, cap_local) -> float | None:
    if not ok(a["assets"], a["liabilities"], a["workingcapital"], a["retearn"], a["ebit"], a["revenue"], cap_local) or min(a["assets"], a["liabilities"]) <= 0:
        return None
    t = a["assets"]
    return 1.2 * a["workingcapital"] / t + 1.4 * a["retearn"] / t + 3.3 * a["ebit"] / t + 0.6 * cap_local / a["liabilities"] + a["revenue"] / t


def beneish(a: dict, b: dict) -> float | None:
    q = lambda d, n, m: div(d[n], d[m])
    soft = lambda d: 1 - (d["assetsc"] + d["ppnenet"]) / d["assets"] if ok(d["assetsc"], d["ppnenet"], d["assets"]) and d["assets"] > 0 else None
    wear = lambda d: div(d["depamor"], d["depamor"] + d["ppnenet"]) if ok(d["depamor"], d["ppnenet"]) else None
    parts = [div(q(a, "receivables", "revenue"), q(b, "receivables", "revenue")), div(q(b, "gp", "revenue"), q(a, "gp", "revenue")), div(soft(a), soft(b)),
             div(a["revenue"], b["revenue"]), div(wear(b), wear(a)), div(q(a, "sgna", "revenue"), q(b, "sgna", "revenue")),
             div(a["netinc"] - a["ncfo"], a["assets"]) if ok(a["netinc"], a["ncfo"]) else None, div(q(a, "debt", "assets"), q(b, "debt", "assets"))]
    if any(p is None for p in parts):
        return None
    return -4.84 + sum(w * p for w, p in zip((.92, .528, .404, .892, .115, -.172, 4.679, -.327), parts))


def price_stats(p: pd.Series, spy: pd.Series) -> dict:
    """p, spy: total-return prices by date. Returns over set spans (and this year), and risk against the S&P 500 fund."""
    out, last = {}, p.index[-1]
    for k, off in {"1m": {"months": 1}, "3m": {"months": 3}, "6m": {"months": 6}, "1y": {"years": 1}, "3y": {"years": 3}, "5y": {"years": 5}}.items():
        start = last - pd.DateOffset(**off)
        a, s = p[:start], spy[:start]
        out[k] = [p.iloc[-1] / a.iloc[-1] - 1, spy[:last].iloc[-1] / s.iloc[-1] - 1] if len(a) and (start - a.index[-1]).days < 8 else None
    start = pd.Timestamp(year=last.year, month=1, day=1)          # YTD: against the last close of the year before
    a, s = p[p.index < start], spy[spy.index < start]
    out["ytd"] = [p.iloc[-1] / a.iloc[-1] - 1, spy[:last].iloc[-1] / s.iloc[-1] - 1] if len(a) and (start - a.index[-1]).days < 8 else None
    skip, year = p[:last - pd.DateOffset(months=1)], p[:last - pd.DateOffset(years=1)]
    mom = skip.iloc[-1] / year.iloc[-1] - 1 if len(year) and len(skip) else None
    r = p.pct_change().dropna()
    y1 = r.iloc[-252:]
    vol = float(y1.std() * math.sqrt(252)) if len(y1) >= 200 else None
    both = pd.concat([r, spy.pct_change()], axis=1, join="inner").dropna().iloc[-504:]
    beta = float(both.iloc[:, 0].cov(both.iloc[:, 1]) / both.iloc[:, 1].var()) if len(both) >= 400 else None
    w = p.iloc[-252:]
    return {"returns": out, "mom12": mom, "mom6": out["6m"][0] if out["6m"] else None, "vol": vol, "beta": beta, "dd": float((w / w.cummax() - 1).min()) if len(w) >= 200 else None}


def reactions(dates: list, p: pd.Series, spy: pd.Series) -> list:
    """The two-day move around each results release: from the close before the filing day to the close after it, since the hour isn't held."""
    out = []
    for d in dates:
        i = p.index.searchsorted(d)
        if i < 1 or i + 1 >= len(p):
            continue
        a, b = p.index[i - 1], p.index[i + 1]
        if (b - a).days > 8 or a not in spy.index or b not in spy.index:
            continue
        move = p[b] / p[a] - 1
        out.append([f"{d:%Y-%m-%d}", move, move - (spy[b] / spy[a] - 1)])
    return out


def measures(a: dict, b: dict | None, t3: dict | None, q: dict | None, qy: dict | None, local, ent) -> dict:
    """The measures that come from the accounts: a, the last 12 months; b and t3, the same one and three years earlier; q and qy, the quarter and its year-ago one."""
    rev, opm = a["revenue"], div(a["opinc"], a["revenue"])
    was = div(b["opinc"], b["revenue"]) if b else None
    return {"ey": div(a["netinccmn"], local), "fcfy": div(a["fcf"], local), "ebitday": div(a["ebitda"], ent), "salesy": div(rev, ent), "bp": div(a["equity"], local),
            "roic": a["roic"], "roe": a["roe"] if ok(a["equity"]) and a["equity"] > 0 else None, "roa": a["roa"], "gpa": div(a["gp"], a["assets"]), "opm": opm,
            "accr": div(a["netinc"] - a["ncfo"], a["assets"]) if ok(a["netinc"], a["ncfo"]) else None, "rev_g": growth(rev, b and b["revenue"]),
            "rev_c3": growth(rev, t3 and t3["revenue"], 3), "revq_g": growth(q and q["revenue"], qy and qy["revenue"]),
            "opm_d": opm - was if opm is not None and was is not None else None, "lev": div(a["debt"], a["assets"]),
            "divy": div(-a["ncfdiv"], local) if ok(a["ncfdiv"]) and a["ncfdiv"] <= 0 else None, "bby": div(-a["ncfcommon"], local) if ok(a["ncfcommon"]) else None}


def applies(k: str, financial: bool, sector: str) -> bool:
    """Lending runs through a bank's cash flows, and buying property counts as investment, so some measures say nothing there."""
    return (METRICS[k][4] or not financial) and not (k == "fcfy" and sector == "Real Estate")


def measure_history(T: list[dict], Q: list[dict], financial: bool, sector: str) -> dict:
    """Each account measure at every report of the last ten years, against the market value on the day it was filed."""
    quarter, rows = {x["reportperiod"]: x for x in Q}, T[-40:]
    out = {"end": [f"{x['reportperiod']:%Y-%m-%d}" for x in rows]}
    each = []
    for a in rows:
        end, fx = a["reportperiod"], a["fxusd"] if ok(a["fxusd"]) and a["fxusd"] > 0 else 1.0
        local = a["marketcap"] * fx if ok(a["marketcap"]) and a["marketcap"] > 0 else None
        ent = local + a["debt"] - a["cashneq"] if ok(local, a["debt"], a["cashneq"]) else None
        q = quarter.get(end)
        each.append(measures(a, at(T, end, 365), at(T, end, 1096), q, at(Q, end, 365) if q else None, local, ent))
    return out | {k: [x[k] for x in each] for k in each[0] if applies(k, financial, sector) and any(ok(x[k]) for x in each)}


def company(t: dict, f: pd.DataFrame, px: pd.DataFrame, dy: pd.DataFrame, ev: pd.DataFrame, spy: pd.Series, history: bool = True) -> dict | None:
    """Everything about one company that needs no other company."""
    by = reports(f)
    Q, T, Y = by.get("ARQ", []), by.get("ART", []), by.get("ARY", [])
    if not T or len(px) < 2:
        return None
    a = T[-1]
    end = a["reportperiod"]
    b, t3 = at(T, end, 365), at(T, end, 1096)
    q = Q[-1] if Q else None
    qy, qp = (at(Q, q["reportperiod"], 365), Q[-2] if len(Q) > 1 else None) if q else (None, None)
    p = px.set_index("date").closeadj.dropna()
    close = float(px.close.iloc[-1])
    caps = dy.dropna(subset=["marketcap"])
    cap = float(caps.marketcap.iloc[-1]) * 1e6 if len(caps) else a["marketcap"]
    cap = cap if ok(cap) and cap > 0 else None
    fx = a["fxusd"] if ok(a["fxusd"]) and a["fxusd"] > 0 else 1.0
    local = cap * fx if cap else None                       # market value in the currency the accounts are in
    cash = a["cashneq"] + (a["investmentsc"] if ok(a["investmentsc"]) else 0) if ok(a["cashneq"]) else None
    ent = local + a["debt"] - a["cashneq"] if ok(local, a["debt"], a["cashneq"]) else None
    financial = not ok(a["currentratio"]) and (t["sector"] == "Financial Services" or str(t["industry"]).startswith("REIT - Mortgage"))
    s = price_stats(p, spy)
    rev = a["revenue"]
    m = measures(a, b, t3, q, qy, local, ent) | {
         "mom12": s["mom12"], "mom6": s["mom6"], "vol": s["vol"], "beta": s["beta"], "dd": s["dd"]}
    for k in METRICS:
        m[k] = float(m[k]) if ok(m[k]) and applies(k, financial, t["sector"]) else None
    tax = min(max(a["taxexp"] / a["ebt"], 0), .5) if ok(a["taxexp"], a["ebt"]) and a["ebt"] > 0 else None
    x = {"pe": div(cap and local, a["netinccmn"]), "evebitda": None if financial else div(ent, a["ebitda"]), "evsales": None if financial else div(ent, rev), "ps": div(local, rev),
         "pb": div(local, a["equity"]), "pfcf": None if financial else div(local, a["fcf"]),
         "pffo": div(local, a["netinccmn"] + a["depamor"]) if t["sector"] == "Real Estate" and ok(a["netinccmn"], a["depamor"]) and not financial else None,
         "netdebt": a["debt"] - cash if ok(a["debt"], cash) else None, "cash": cash, "debt": a["debt"], "debt_soon": a["debtc"], "equity": a["equity"],
         "nd_ebitda": (a["debt"] - cash) / a["ebitda"] if ok(a["debt"], cash, a["ebitda"]) and a["ebitda"] > 0 else None,
         "cover": div(a["ebit"], a["intexp"]), "current": a["currentratio"], "tax": tax, "gm": div(a["gp"], rev), "nm": div(a["netinc"], rev), "fcfm": div(a["fcf"], rev),
         "conv": div(a["ncfo"], a["netinc"]), "sbc": div(a["sbcomp"], rev), "rnd": div(a["rnd"], rev), "capexs": div(-a["capex"], rev) if ok(a["capex"]) else None,
         "recv_g": growth(a["receivables"], b and b["receivables"]), "inv_g": growth(a["inventory"], b and b["inventory"]), "inv_s": div(a["inventory"], rev), "goodwill": div(a["intangibles"], a["assets"]),
         "shares_g": growth(a["sharesbas"], b and b["sharesbas"]), "shares_g3": growth(a["sharesbas"], t3 and t3["sharesbas"], 3),
         "payout": div(-a["ncfdiv"], a["fcf"]) if ok(a["ncfdiv"]) else None, "fcf": a["fcf"], "revenue": rev, "ebitda": a["ebitda"], "netinc": a["netinccmn"], "opinc": a["opinc"],
         "eps_g": growth(a["epsdil"], b and b["epsdil"]), "fcf_c3": growth(a["fcf"], t3 and t3["fcf"], 3), "shares": a["sharesbas"], "ent": ent, "local": local,
         "eq_assets": div(a["equity"], a["assets"])}
    if financial:             # a bank's lending runs through its cash flows, and its debt is its raw material
        x |= dict.fromkeys(("netdebt", "cash", "nd_ebitda", "cover", "gm", "fcfm", "conv", "capexs", "recv_g", "inv_g", "payout", "fcf", "fcf_c3", "ent"))
    if t["sector"] == "Real Estate":
        x |= dict.fromkeys(("pfcf", "fcfm", "payout"))
    dupont = [[div(r["netinc"], r["revenue"]), div(r["revenue"], r["assets"]), div(r["assets"], r["equity"])] if r and ok(r["equity"]) and r["equity"] > 0 else None for r in (a, b)]
    scores = {} if financial else {"piotroski": piotroski(a, b) if b else None, "altman": altman(a, local), "beneish": beneish(a, b) if b else None}
    line = lambda r, keys: [r.get(k) for k in keys]
    KQ = ["revenue", "gp", "opinc", "netinccmn", "epsdil", "ncfo", "capex", "fcf", "sbcomp", "rnd", "sgna", "cashneq", "debt", "equity", "shareswadil", "dps"]
    table = lambda rows: {"end": [f"{r['reportperiod']:%Y-%m-%d}" for r in rows], "label": [r["fiscalperiod"] for r in rows], **{k: [r.get(k) for r in rows] for k in KQ}}
    month = caps[caps.date >= caps.date.max() - pd.DateOffset(years=10)] if len(caps) else caps
    of = month.date.to_numpy().astype("datetime64[M]")
    month = month[np.r_[of[1:] != of[:-1], True]] if len(month) else month            # each month's last day
    hist = {"end": [f"{d:%Y-%m}" for d in month.date], **{k: [v if ok(v) and v > 0 else None for v in month[k]] for k in (["pe", "ps", "pb"] + ([] if financial else ["evebitda"]))}}
    filed = filings(ev)
    results = [d for d, _, c in filed if "22" in c]
    uses = [["Cash from operations", a["ncfo"]], ["Investment in the business", a["capex"]], ["Acquisitions and sales", a["ncfbus"]], ["Dividends", a["ncfdiv"]],
            ["Buybacks, less shares issued", a["ncfcommon"]], ["Debt raised, less repaid", a["ncfdebt"]]]
    flow = lambda r: {"end": f"{r['reportperiod']:%Y-%m-%d}", "label": r["fiscalperiod"], **{k: r.get(k) for k in KQ}} if r else None
    return {"t": t["ticker"], "name": t["name"], "sector": t["sector"], "industry": t["industry"], "exchange": t["exchange"], "location": t["location"], "site": t["companysite"],
            "sec": t["secfilings"], "currency": str(t["currency"] or "USD"), "fx": fx, "kind": t["category"], "financial": financial, "close": close, "price_date": f"{px.date.iloc[-1]:%Y-%m-%d}",
            "d1": float(p.iloc[-1] / p.iloc[-2] - 1) if len(p) > 1 and p.iloc[-2] > 0 else None,
            "filed": f"{a['date']:%Y-%m-%d}", "period": f"{end:%Y-%m-%d}", "stale": (px.date.iloc[-1] - end).days > 200, "cap": cap,
            "high": float(px.close.iloc[-252:].max()), "low": float(px.close.iloc[-252:].min()), "dollar_volume": float((px.close * px.volume).iloc[-63:].median()),
            "m": m, "x": x, "mh": measure_history(T, Q, financial, t["sector"]) if history else None,
            "inp": {"netinc": a["netinccmn"], "profit": a["netinc"], "fcf": a["fcf"], "ebitda": a["ebitda"], "rev": rev, "equity": a["equity"], "ebit": a["ebit"], "assets": a["assets"], "gp": a["gp"],
                    "opinc": a["opinc"], "ncfo": a["ncfo"], "debt": a["debt"], "div": a["ncfdiv"], "buy": a["ncfcommon"], "local": local, "ent": ent, "rev1": b and b["revenue"],
                    "rev3": t3 and t3["revenue"], "revq": q and q["revenue"], "revq1": qy and qy["revenue"], "opinc1": b and b["opinc"]}, "returns": s["returns"], "q": flow(q), "qy": flow(qy), "qp": flow(qp), "quarters": table(Q[-12:]), "years": table(Y[-10:]), "hist": hist, "dupont": dupont,
            "scores": scores, "uses": uses, "reactions": reactions(results[-12:], p, spy)[-8:],
            "events": [[f"{d:%Y-%m-%d}", [CODES[c] for c in cs], bool(ALARM & set(cs)), form] for d, form, cs in filed][-20:][::-1],
            "alarms": sorted({CODES[c] for d, _, cs in filed for c in cs if c in ALARM and (px.date.iloc[-1] - d).days <= 365}),
            "px": {"end": p.index[-1262:].to_numpy().astype("datetime64[D]").astype(str).tolist(), "v": p.iloc[-1262:].tolist()}}


def rank(all_: dict[str, dict], peers: bool = True) -> None:
    """Where each company stands on each measure, 0 (worst) to 100 (best): against its industry and against every company over PEER_CAP.
    peers=False leaves out each company's list of similar ones, the slow part."""
    d = pd.DataFrame({k: c["m"] | {"industry": c["industry"], "sector": c["sector"], "cap": c["cap"] or 0} for k, c in all_.items()}).T
    d[list(METRICS)] = d[list(METRICS)].astype(float)
    big = d[(d.cap >= PEER_CAP)]
    count = big.groupby("industry").size()
    level = {i: "industry" if count.get(i, 0) >= PEERS_MIN else "sector" for i in d.industry.unique()}
    groups = {("industry", k): g for k, g in big.groupby("industry")} | {("sector", k): g for k, g in big.groupby("sector")}
    sorts = {}

    def pct(name, pool, k, v, up):
        if (name, k) not in sorts:
            sorts[name, k] = np.sort(pool[k].dropna().to_numpy())
        s = sorts[name, k]
        if v is None or len(s) < PEERS_MIN - 2:
            return None
        share = (np.searchsorted(s, v, "left") + np.searchsorted(s, v, "right")) / 2 / len(s)
        return min(99, max(1, round(100 * (share if up else 1 - share))))      # nobody beats everybody, itself included
    middles = {}

    def middle(name, pool, k):
        if (name, k) not in middles:
            middles[name, k] = float(pool[k].median()) if pool[k].notna().sum() >= PEERS_MIN - 2 else None
        return middles[name, k]
    size, order = np.log10(big.cap.astype(float)).to_numpy(), list(big.index)
    place = {i: n for n, i in enumerate(order)}
    for k, c in all_.items():
        where = level.get(c["industry"], "sector")
        key = (where, c[where])
        pool = groups.get(key, big)
        c["group"] = {"name": c[where], "level": where, "n": int(len(pool))}
        c["group"]["file"] = re.sub(r"[^a-z0-9]+", "-", f"{where} {c[where]}".lower()).strip("-")
        c["rank"] = {m: [pct(key, pool, m, c["m"][m], up), pct("all", big, m, c["m"][m], up), middle(key, pool, m)] for m, (_, _, _, up, _) in METRICS.items()}
        c["lens"] = {}
        for z in LENSES:
            mine = [c["rank"][m] for m, (lens, _, _, _, banks) in METRICS.items() if lens == z and (banks if c["financial"] else m not in BANKS_ONLY)]
            got = [[r[i] for r in mine if r[i] is not None] for i in (0, 1)]
            c["lens"][z] = [round(sum(g) / len(g)) if len(g) * 2 >= len(mine) and g else None for g in got]
        if not peers:
            continue
        near = []
        if c["cap"]:              # closest in size: from the industry first, within ten times either way, then from the sector
            gap, at_ = np.abs(size - math.log10(c["cap"])), np.arange(len(order))
            if k in place:
                gap, at_ = np.delete(gap, place[k]), np.delete(at_, place[k])
            by = np.argsort(gap)
            gap, names = gap[by].tolist(), [order[n] for n in at_[by]]
            same = [i for i, g in zip(names, gap) if g <= 1 and all_[i]["industry"] == c["industry"]][:8]
            near = same if len(same) >= 4 else same + [i for i in names if all_[i]["sector"] == c["sector"] and i not in same][:8 - len(same)]
        c["peers"] = [{"t": i, "name": all_[i]["name"], "cap": all_[i]["cap"], **{z: all_[i]["x"][z] for z in ("pe", "evebitda", "pb", "evsales")},
                       **{z: all_[i]["m"][z] for z in ("ey", "rev_g", "opm", "roic", "roe")}, "y1": (all_[i]["returns"]["1y"] or [None])[0]} for i in near]


SCREEN = ("pe", "evebitda", "evsales", "pb")


def group_files(all_: dict[str, dict]) -> dict[str, dict]:
    """One table per comparison group: every company in it worth at least PEER_CAP, with each measure, so the page can rank and plot them."""
    need = {c["group"]["file"]: (c["group"]["level"], c["group"]["name"]) for c in all_.values()}
    big = [c for c in all_.values() if (c["cap"] or 0) >= PEER_CAP]
    return {f: {"name": name, "level": level, "cols": ["t", "name", "cap", "y1", *SCREEN, *METRICS],
                "rows": [[c["t"], c["name"], c["cap"], (c["returns"]["1y"] or [None])[0], *(c["x"][z] for z in SCREEN), *(c["m"][z] for z in METRICS)] for c in big if c[level] == name]}
            for f, (level, name) in need.items()}


def rank_table(all_: dict[str, dict]) -> dict:
    """Every company over PEER_CAP with its six lens scores against its own group and against the market, and every measure: the Rankings page and the Map page."""
    cols = ["t", "name", "sector", "industry", "cap", "y1", *(f"{z}_{w}" for z in LENSES for w in ("peer", "all")), *METRICS,
            "d1", "r1m", "r3m", "rytd"]        # the Map page's tile colour and tooltip: day change and the home's shorter spans
    rows = [[c["t"], c["name"], c["sector"], c["industry"], c["cap"], (c["returns"]["1y"] or [None])[0], *(c["lens"][z][i] for z in LENSES for i in (0, 1)),
             *(c["m"][z] for z in METRICS), c["d1"], *((c["returns"][k] or [None])[0] for k in ("1m", "3m", "ytd"))] for c in all_.values() if (c["cap"] or 0) >= PEER_CAP]
    return {"cols": cols, "rows": sorted(rows, key=lambda r: -r[4]), "floor": PEER_CAP}


def then(now: dict[str, dict], before: dict[str, dict]) -> None:
    """Beside each lens, measure and multiple, what it was BACK months ago, worked out only from what was public then."""
    for k, c in now.items():
        b = before.get(k)
        c["then"] = {"lens": {z: v[0] for z, v in b["lens"].items()}, "m": b["m"], "x": {z: b["x"][z] for z in ("pe", "evebitda", "evsales", "pfcf", "pffo", "ps", "pb")}} if b else None


def pc(v, n=0) -> str:
    return f"{100 * v:,.{n}f}%".replace("-", "−")


def read(c: dict) -> dict:
    """The page's opening: what stands out, for and against, by fixed rules, each with its number. No rule gives a buy or a sell."""
    m, x, good, bad = c["m"], c["x"], [], []
    g = f"its {c['group']['level']}"
    top = lambda k: c["rank"][k][0]
    say = lambda cond, side, text, screen: side.append([text, screen]) if cond else None      # screen: where the page shows the evidence
    if top("roic") is not None:
        say(top("roic") >= 75 and m["roic"] > 0, good, f"Earns {pc(m['roic'])} a year on the capital it uses, before tax: better than {top('roic')}% of {g}.", "lens/roic")
        say(m["roic"] < 0, bad, f"Loses money on the capital it uses: {pc(m['roic'])} a year, before tax.", "lens/roic")
    if c["financial"] and top("roe") is not None:
        say(top("roe") >= 75, good, f"Return on equity is {pc(m['roe'])}, better than {top('roe')}% of {g}.", "lens/roe")
        say(top("roe") <= 25, bad, f"Return on equity is {pc(m['roe'])}, worse than {100 - top('roe')}% of {g}.", "lens/roe")
    if ok(m["rev_g"]):
        say(m["rev_g"] >= .15, good, f"Sales grew {pc(m['rev_g'])} over the last 12 months" + (", from a small base." if m["rev_g"] > 3 else "."), "lens/rev_g")
        say(m["rev_g"] <= -.03, bad, f"Sales fell {pc(-m['rev_g'])} over the last 12 months.", "lens/rev_g")
    if ok(m["revq_g"], m["rev_g"]) and not m["revq_g"] < -.9:
        say(m["revq_g"] - m["rev_g"] >= .05, good, f"Growth is speeding up: {pc(m['revq_g'])} in the latest quarter against {pc(m['rev_g'])} over 12 months.", "lens/revq_g")
        say(m["rev_g"] - m["revq_g"] >= .05, bad, f"Growth is slowing: {pc(m['revq_g'])} in the latest quarter against {pc(m['rev_g'])} over 12 months.", "lens/revq_g")
    if ok(m["opm_d"]):
        say(.02 <= m["opm_d"] < 1, good, f"Operating margin widened {100 * m['opm_d']:.1f} points in a year, to {pc(m['opm'], 1)}.", "lens/opm_d")
        say(-1 < m["opm_d"] <= -.02, bad, f"Operating margin narrowed {-100 * m['opm_d']:.1f} points in a year, to {pc(m['opm'], 1)}.", "lens/opm_d")
    pe = [v for v in c["hist"]["pe"] if v] if c["sector"] != "Real Estate" else []     # writing down buildings makes a property company's profit too small
    # net profit above operating profit: part of it came from elsewhere (gains on investments, a sale, a tax credit), so the P/E looks too low
    outside = not c["financial"] and ok(x["netinc"], x["opinc"]) and x["netinc"] > max(x["opinc"], 0) and c["sector"] != "Real Estate"
    say(outside, bad, "Net profit is higher than operating profit, so part of it came from outside the business, such as investment gains or tax. Price to earnings looks cheaper than it is.", "val")
    if ok(x["pe"]) and len(pe) >= 48:
        share = round(100 * sum(v < x["pe"] for v in pe) / len(pe))
        say(share >= 80, bad, f"Costs {x['pe']:.0f} times profit, dearer than in {share}% of months since {c['hist']['end'][0][:4]}.", "val")
        say(share <= 20 and not outside, good, f"Costs {x['pe']:.0f} times profit, cheaper than in {100 - share}% of months since {c['hist']['end'][0][:4]}.", "val")
    elif ok(x["netinc"]) and x["netinc"] < 0:
        bad.append(["Made a loss over the last 12 months, so it has no price to earnings.", "val"])
    if not c["financial"]:
        if ok(x["netdebt"], x["fcf"]):
            say(x["netdebt"] < 0, good, "Holds more cash and short-term investments than debt.", "debt")
            if c["uses"][0][1] < 0 and x["fcf"] < 0 and ok(x["cash"]):
                months = 12 * x["cash"] / -x["fcf"]
                bad.append(["The business uses up cash" + (f"; what it holds would last about {months:.0f} months at this rate." if months < 36 else "."), "debt"])
            elif x["fcf"] < 0 and c["sector"] != "Real Estate":
                bad.append(["Invests more than its operations bring in, so it needs outside money or savings.", "debt"])
        say(ok(x["nd_ebitda"]) and x["nd_ebitda"] > 4, bad, f"Debt, less cash, is {x['nd_ebitda'] or 0:.1f} times yearly EBITDA.", "debt")
        say(ok(x["cover"]) and x["cover"] < 2, bad, f"Operating profit covers interest only {x['cover'] or 0:.1f} times.", "debt")
        say(ok(x["conv"]) and x["conv"] < .7, bad, f"Only {pc(x['conv'] or 0)} of reported profit arrived as cash.", "debt")
        say(ok(x["sbc"]) and x["sbc"] > .1, bad, f"Pays staff {pc(x['sbc'] or 0)} of sales in shares, which profit before that cost hides.", "debt")
        say(ok(x["recv_g"], m["rev_g"]) and x["recv_g"] - m["rev_g"] > .15, bad, f"Money owed by customers grew {pc(x['recv_g'] or 0)}, faster than sales at {pc(m['rev_g'] or 0)}.", "debt")
        say(ok(c["scores"].get("beneish")) and c["scores"]["beneish"] > -1.78, bad, "The Beneish score is in the range that calls for a closer look at the accounts.", "debt")
        say(ok(x["inv_g"], m["rev_g"], x["inv_s"]) and x["inv_s"] > .05 and x["inv_g"] - m["rev_g"] > .25, bad, f"Inventory grew {pc(x['inv_g'] or 0)}, faster than sales at {pc(m['rev_g'] or 0)}.", "debt")
    if ok(x["shares_g"]):
        say(x["shares_g"] <= -.015, good, f"Cut its share count {pc(-x['shares_g'], 1)} in a year.", "fa")
        say(x["shares_g"] >= .03, bad, f"Issued {pc(x['shares_g'], 1)} more shares in a year, which dilutes owners.", "debt")
    y = c["returns"]["1y"]
    if y:
        say(y[0] - y[1] >= .2, good, f"Returned {pc(y[0])} in a year against {pc(y[1])} for the S&P 500.", "gp")
        say(y[0] - y[1] <= -.2, bad, f"Returned {pc(y[0])} in a year against {pc(y[1])} for the S&P 500.", "gp")
    for z in c["alarms"]:
        bad.append([f"Filed in the last year: {z[0].lower() + z[1:]}.", "cf"])
    return {"good": good, "bad": bad}


def index_bars(dest: pathlib.Path, write, last: str = "9999") -> None:
    """The S&P 500's bars, as the fund SPY from Yahoo (Sharadar's price table has no funds), in the same form as a company's, up to
    the last day the companies have (Yahoo also gives the day still trading)."""
    p = pd.read_csv(stockapp.newest("yahoo-risk-funds/*/SPY.csv")).dropna(subset=["open", "high", "low", "close"])
    p = p[p.date <= last]
    d, r = pd.to_datetime(p.date), lambda k: p[k].round(2).tolist()
    write(dest / "SPY.json", {"d0": str(d.iloc[0])[:10], "d": [0] + d.diff().dt.days.iloc[1:].astype(int).tolist(), "o": r("open"), "h": r("high"), "l": r("low"), "c": r("close"), "u": r("close"), "v": p.volume.fillna(0).astype(int).tolist()})


def write_bars(dest: pathlib.Path, want: list[str]) -> int:
    """Each company's daily bars for the price charts (stock-data/ohlc/<ticker>.json), every day Sharadar has: open, high, low and
    close as Sharadar gives them (adjusted for splits, not dividends, like most charting sites), volume, and closeunadj, the price
    that traded. Dates go as the first day and then the days from one bar to the next; each price to the cent (a hundredth of a
    cent under $1, so a split-adjusted 1998 price of $0.12 keeps its moves), then to five figures like everything else (clean()).
    Read with pyarrow, cut by ticker with numpy, and each different price turned into text once: there are 20 million rows."""
    import pyarrow.compute as pc
    import pyarrow.parquet as pq
    t = pq.read_table(DATA / "bars.parquet", filters=[("ticker", "in", want)])
    if not len(t):
        return 0
    t = t.take(pc.sort_indices(t, [("ticker", "ascending"), ("date", "ascending")]))
    codes = pc.dictionary_encode(t["ticker"]).combine_chunks()
    idx, names = codes.indices.to_numpy(), codes.dictionary.to_pylist()
    day = pc.cast(pc.strptime(t["date"], format="%Y-%m-%d", unit="s"), "int64").to_numpy() // 86400
    col = {k: t[k].to_numpy().astype(np.float64) for k in ("open", "high", "low", "close", "volume", "closeunadj")}
    del t, codes
    whole = ~(np.isnan(col["open"]) | np.isnan(col["high"]) | np.isnan(col["low"]) | np.isnan(col["close"]))
    idx, day, col = idx[whole], day[whole], {k: v[whole] for k, v in col.items()}

    def text(v):
        code, each = pd.factorize(np.where(np.abs(v) >= 1, np.round(v, 2), np.round(v, 4)))          # -1: missing
        return np.array([repr(float(f"{x:.5g}")) for x in each.tolist()] + ["null"], object)[code]
    words = {short: text(col[k]) for short, k in (("o", "open"), ("h", "high"), ("l", "low"), ("c", "close"), ("u", "closeunadj"))}
    words["v"] = np.array(["null" if x != x else str(int(round(x))) for x in col["volume"].tolist()], object)
    cuts = np.r_[0, np.flatnonzero(np.diff(idx)) + 1, len(idx)] if len(idx) else [0]
    for a, b in zip(cuts[:-1], cuts[1:]):
        days = ",".join(map(str, [0] + np.diff(day[a:b]).tolist()))
        (dest / f"{names[idx[a]]}.json").write_text(f'{{"d0":"{np.datetime64(int(day[a]), "D")}","d":[{days}],' + ",".join(f'"{k}":[{",".join(w[a:b])}]' for k, w in words.items()) + "}")
    return len(cuts) - 1


def clean(v):
    """JSON without NaN, and five significant figures: these are for reading."""
    if type(v) is float:                    # most values are one of these, and there are tens of millions
        return float(f"{v:.5g}") if math.isfinite(v) else None
    if v is None or type(v) is str:
        return v
    if isinstance(v, dict):
        return {k: clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [clean(x) for x in v]
    if isinstance(v, (bool, str)):
        return v
    if isinstance(v, (int, np.integer)):
        return int(v)
    if isinstance(v, (float, np.floating)):
        return float(f"{v:.5g}") if math.isfinite(v) else None
    return None if pd.isna(v) else str(v)


def load() -> tuple:
    t = pd.read_parquet(TICKERS)
    money = t[t.table == "fundamentals"].drop_duplicates("ticker").set_index("ticker").currency      # the accounts' currency; the stocks rows give the price's
    t = t[(t.table == "stocks") & (t.isdelisted == "N") & t.ticker.notna()].drop_duplicates("ticker")
    t["currency"] = t.ticker.map(money).fillna("USD")
    t = t.astype(object).where(t.notna(), None)
    f = pd.read_parquet(DATA / "sf1.parquet")
    for c in ("date", "reportperiod"):
        f[c] = pd.to_datetime(f[c])
    px, dy, ev = (pd.read_parquet(p) for p in (DATA / "sep.parquet", DATA / "daily.parquet", EVENTS))
    for x in (px, dy, ev):
        x["date"] = pd.to_datetime(x["date"])
        x.sort_values(["ticker", "date"], inplace=True)
    hedge = stockapp.newest("yahoo-risk-funds/*/SPY.csv")
    return t, f, px, dy, ev, pd.read_csv(hedge, parse_dates=["date"]).set_index("date").adj_close


def everyone(back: int) -> tuple[dict[str, dict], dict]:
    """Every company as it stood `back` months before the last price: prices up to that day, and only the accounts and events filed by then."""
    t, f, px, dy, ev, spy = load()
    last = px.date.max()
    day = last - pd.DateOffset(months=back)
    F, P, D, E = ({k: g for k, g in x.groupby("ticker")} for x in (f, px, dy, ev[ev.date >= last - pd.DateOffset(years=4)]))
    none = lambda x: x.iloc[:0]
    upto = (lambda x: x[x.date <= day]) if back else (lambda x: x)
    out = {}
    for r in t.to_dict("records"):
        k = r["ticker"]
        if k in F and k in P:
            p = upto(P[k])
            if len(p) and (day - p.date.iloc[-1]).days < 10:
                c = company(r, upto(F[k]), p, upto(D.get(k, none(dy))), upto(E.get(k, none(ev))), spy[:day], history=not back)
                if c:
                    out[k] = c
    rank(out)
    return out, {"day": f"{day:%Y-%m-%d}", "filings": f"{f.date.max():%Y-%m-%d}", "tickers": t[["ticker", "relatedtickers", "category"]].to_dict("records"),
                 "spy": {"end": [f"{d:%Y-%m-%d}" for d in spy.index[-1300:]], "v": [float(v) for v in spy.iloc[-1300:]]}}


def main() -> None:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--only", default="", help="write only these tickers (every company is still ranked)")
    only = {x for x in a.parse_args().only.upper().split(",") if x}
    with ProcessPoolExecutor(2) as pool:        # today and a quarter ago, side by side
        (all_, now), (before, was) = pool.map(everyone, (0, BACK))
    then(all_, before)
    typed = edgar(all_, sec8k.records())
    out = DATA / "site.new"
    shutil.rmtree(out, ignore_errors=True)
    (out / "g").mkdir(parents=True)
    write = lambda path, v: path.write_text(json.dumps(clean(v), separators=(",", ":"), allow_nan=False))
    (out / "ohlc").mkdir()
    want = sorted(k for k in all_ if not only or k in only)
    with ProcessPoolExecutor(2) as pool:        # every day Sharadar has (extract.py bars), 500 companies at a time: all at once peaks near 4 GB
        bars = [pool.submit(write_bars, out / "ohlc", want[i:i + 500]) for i in range(0, len(want), 500)]
        for k in want:
            all_[k]["read"] = read(all_[k])
            write(out / f"{k}.json", all_[k])
        for k, g in group_files(all_).items():
            write(out / "g" / f"{k}.json", g)
        for b in bars:
            b.result()
    index_bars(out / "ohlc", write, now["day"])
    write(out / "ranks.json", rank_table(all_))
    # another class of the same share (GOOG, BRK.A) opens the class that carries the accounts
    alias = {}
    for r in now["tickers"]:
        if r["ticker"] not in all_:
            to = next((x for x in re.split(r"[ ,]+", str(r["relatedtickers"] or "")) if x in all_), None)
            if to and "Common" in str(r["category"]):
                alias[r["ticker"]] = to
    write(out / "index.json", {"prices": now["day"], "before": was["day"], "filings": now["filings"], "spy": now["spy"], "metrics": {k: list(v[:4]) for k, v in METRICS.items()}, "banks_only": list(BANKS_ONLY), "alias": alias, "notable": notable(all_, now["day"]),
                               "list": sorted([[k, c["name"], c["industry"], c["cap"]] for k, c in all_.items()], key=lambda r: -(r[3] or 0))})
    shutil.rmtree(DATA / "site", ignore_errors=True)
    out.rename(DATA / "site")
    print(f"{len(all_)} companies, {len(alias)} other share classes; prices to {now['day']}, filings to {now['filings']}; {typed:,} 8.01 filings typed")


if __name__ == "__main__":
    main()
