"""What prediction markets expect for each company's next quarterly results (stockapp/predictions.py), added to each
company's page data, after build_stock_pages.py.

    python scripts/build_predictions.py      # adds "pred" to each data/derived/stock-lookup/site/<ticker>.json

"pred" is {at, g: [...]}. Each group is one question a venue prices for the company's next results:
    v      Kalshi or Polymarket
    k      eps, revenue, metric (a segment or other results figure), guidance or date
    n      what it asks, e.g. "Earnings a share, GAAP diluted", "Data Center revenue", "Revenue guidance", "Results date"
    q      the period: Q4 2027, 2027, ...
    t      above (threshold ladder), beat (beat consensus), range (buckets) or date (results week)
    u      usd, pct, num or "" (dates)
    url    the venue's page for the series or event
    d      the market's end date, when Polymarket gives one
    rows   [low, high, chance, label]: low/high are the level or bucket bounds; chance is 0 to 1
    med    for a threshold ladder, the level where the chance crosses 50% (null when the quotes give no clear crossing)
    vol    contracts traded, as the venue reports it
Only markets open for the next, not yet released, results are kept. A company with none gets "pred": null.
"""
import datetime as dt
import json
import math
import pathlib
import re
import sys
from collections import defaultdict

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import stockapp  # noqa: E402
from stockapp import predictions  # noqa: E402

DATA = stockapp.DERIVED / "stock-lookup"
SITE = DATA / "site"
HORIZON = 240                 # days ahead an event may end and still count as the next results
KALSHI_URL = "https://kalshi.com/markets/"
POLY_URL = "https://polymarket.com/event/"
LEGAL = {"inc", "incorporated", "corp", "corporation", "co", "company", "ltd", "limited", "plc", "llc", "lp",
         "holdings", "holding", "group", "the", "class", "a", "b", "c", "common", "stock", "sa", "nv", "ag", "se", "etf"}
LEAD = {"will", "how", "many", "much", "what", "when", "does", "do", "is", "are", "the", "can", "could", "would",
        "should", "did", "has", "have", "if"}
ORDER = {"eps": 0, "revenue": 1, "metric": 2, "guidance": 3, "date": 4}
# A few companies whose market title uses a short name or ticker that differs from the company name on the site.
ALIASES = {
    "TSM": ("tsmc", "taiwan semiconductor"),
    "GOOGL": ("alphabet", "google"), "GOOG": ("alphabet", "google"),
    "BRKB": ("berkshire hathaway", "berkshire"),
    "JPM": ("jpmorgan", "jp morgan"), "GS": ("goldman sachs", "goldman"),
    "MS": ("morgan stanley",), "WFC": ("wells fargo",), "BAC": ("bank of america",),
    "C": ("citigroup", "citi"), "AXP": ("american express", "amex"),
    "JNJ": ("johnson & johnson", "j&j"), "PG": ("procter & gamble", "p&g"),
    "MCD": ("mcdonald",), "HD": ("home depot",), "DIS": ("walt disney", "disney"),
    "CRM": ("salesforce",), "ADBE": ("adobe",), "CSCO": ("cisco",),
    "NKE": ("nike",), "LLY": ("eli lilly", "lilly"), "PEP": ("pepsico",),
    "KO": ("coca cola", "coca-cola"), "META": ("meta",), "NVDA": ("nvidia",),
    "AAPL": ("apple",), "TSLA": ("tesla",), "AMZN": ("amazon",), "MSFT": ("microsoft",),
    "AVGO": ("broadcom",), "AMD": ("advanced micro devices", "amd"), "MU": ("micron",),
    "ORCL": ("oracle",), "INTC": ("intel",), "QCOM": ("qualcomm",), "NFLX": ("netflix",),
    "UBER": ("uber",), "CRWV": ("coreweave",), "COST": ("costco",), "WMT": ("walmart",),
    "BKNG": ("booking holdings", "booking"), "GEV": ("ge vernova",), "GE": ("ge aerospace",),
    "LMT": ("lockheed martin",), "RTX": ("rtx",), "UNP": ("union pacific",),
    "T": ("at&t", "att"), "VZ": ("verizon",), "TMUS": ("t-mobile", "t mobile"),
    "SCHW": ("schwab", "charles schwab"), "BLK": ("blackrock",), "MA": ("mastercard",),
    "V": ("visa",), "COIN": ("coinbase",), "SOFI": ("sofi",), "PLTR": ("palantir",),
    "APP": ("applovin",), "MSTR": ("strategy", "microstrategy"), "ABNB": ("airbnb",),
    "SBUX": ("starbucks",), "SPCX": ("spacex", "space exploration"),
    "ANT": ("anthropic",),
}
NUM_RE = re.compile(r"(-?\s*\$?\s*\d[\d,]*(?:\.\d+)?)\s*(%|trillion|billion|million|thousand|[TBMKk])?", re.I)


def five(v):
    return None if v is None or not math.isfinite(v) else float(f"{v:.7g}")


def key(t) -> str:
    return re.sub(r"[.\-/ ]", "", str(t or "").upper())


def words(s) -> list[str]:
    return re.findall(r"[a-z0-9]+", str(s or "").lower().replace("&", " and "))


def name_matches(ticker: str, name: str, text: str) -> bool:
    """Whether the title/description names this company, not just another company sharing a ticker tag."""
    ws = words(text)
    if not ws:
        return False
    toks = [w for w in words(name) if w not in LEGAL] or words(name)
    joined = " " + " ".join(ws) + " "
    if toks and " " + " ".join(toks) + " " in joined:
        return True
    if toks and all(t in ws for t in toks):
        return True
    i = 0
    while i < len(ws) and ws[i] in LEAD:
        i += 1
    if toks and i < len(ws) and ws[i] == toks[0]:
        return True
    for alias in ALIASES.get(key(ticker), ()):
        aw = words(alias)
        if aw and all(w in ws for w in aw):
            return True
    return False


def amount(text: str):
    """A number with an optional dollar, percent or magnitude suffix (B, billion, k, ...)."""
    m = NUM_RE.search(str(text or ""))
    if not m:
        return None
    raw = m.group(1).replace("$", "").replace(",", "").replace(" ", "")
    try:
        x = float(raw)
    except ValueError:
        return None
    suf = (m.group(2) or "").lower()
    mult = {"b": 1e9, "billion": 1e9, "m": 1e6, "million": 1e6, "t": 1e12, "trillion": 1e12,
            "k": 1e3, "thousand": 1e3, "%": 1}.get(suf, 1)
    return x * mult


def short_label(s) -> str:
    s = str(s or "").strip()
    s = re.sub(r"^Above\s+", "", s, flags=re.I)
    s = re.sub(r"\s+billion\b", "B", s, flags=re.I)
    s = re.sub(r"\s+million\b", "M", s, flags=re.I)
    s = re.sub(r"\s+trillion\b", "T", s, flags=re.I)
    s = re.sub(r"\s+%", "%", s)
    s = s.replace("−", "-").strip()
    return s


def unit_of(text: str) -> str:
    if "$" in text:
        return "usd"
    if "%" in text:
        return "pct"
    return "num"


def cap(s: str) -> str:
    """Capitalise a lower-case label, keeping a name such as iPhone or eBay as written."""
    s = str(s or "").strip()
    if not s or s[0].isupper():
        return s
    first = s.split(" ", 1)[0]
    return s if any(c.isupper() for c in first[1:]) else s[0].upper() + s[1:]


def median_above(rows) -> float | None:
    """Where the chance of being above a threshold crosses 50%, interpolated between the nearest two thresholds."""
    pts = sorted((r[0], r[2]) for r in rows if isinstance(r[0], (int, float)) and r[2] is not None)
    if len(pts) < 2:
        return None
    probs = [p for _, p in pts]
    if max(probs) - min(probs) < 1e-9:
        return None
    for (x0, p0), (x1, p1) in zip(pts, pts[1:]):
        if p0 == .5:
            return x0
        if p0 > .5 >= p1 and p0 != p1:
            return x0 + (x1 - x0) * (p0 - .5) / (p0 - p1)
    if pts[-1][1] == .5:
        return pts[-1][0]
    return None


def kalshi_prob(m: dict) -> float | None:
    bid, ask, last = m.get("bid"), m.get("ask"), m.get("last")
    if bid is not None and ask is not None and 0 <= bid <= 1 and 0 <= ask <= 1 and ask >= bid and (bid > 0 or ask > 0):
        return max(0.0, min(1.0, (bid + ask) / 2))
    if last is not None and 0 < last <= 1:
        return max(0.0, min(1.0, last))
    return None


def poly_prob(m: dict) -> float | None:
    def parse(v):
        if isinstance(v, str):
            try:
                return json.loads(v)
            except ValueError:
                return []
        return v if isinstance(v, list) else []
    outcomes, prices = parse(m.get("outcomes")), parse(m.get("outcomePrices"))
    idx = 0
    for i, o in enumerate(outcomes):
        if str(o).strip().lower() == "yes":
            idx = i
            break
    try:
        p = float(prices[idx])
        if 0 <= p <= 1:
            return p
    except (IndexError, TypeError, ValueError):
        pass
    bid, ask = m.get("bestBid"), m.get("bestAsk")
    try:
        bid, ask = float(bid), float(ask)
        if 0 <= bid <= 1 and 0 <= ask <= 1 and ask >= bid:
            return max(0.0, min(1.0, (bid + ask) / 2))
    except (TypeError, ValueError):
        pass
    try:
        p = float(m.get("lastTradePrice"))
        return p if 0 <= p <= 1 else None
    except (TypeError, ValueError):
        return None


def volume(*vals) -> float:
    out = 0.0
    for v in vals:
        try:
            x = float(v)
            if math.isfinite(x) and x > 0:
                out += x
        except (TypeError, ValueError):
            pass
    return out


def kalshi_ticker(series_ticker: str, tags: set[str], by_key: dict) -> str | None:
    """The site ticker a Kalshi earnings series is about, from its ticker (KXNVDADCREV -> NVDA + DC + REV)."""
    t = str(series_ticker or "").upper()
    rest = t[2:] if t.startswith("KX") else t
    base = None
    if "EPS" in tags and rest.endswith("EPS"):
        base = rest[:-3]
    elif "Earnings date" in tags and rest.endswith("EARN"):
        base = rest[:-4]
    elif "Guidance" in tags and "GUID" in rest:
        base = rest.split("GUID", 1)[0]
    elif "Revenue" in tags and rest.endswith("REV"):
        base = rest[:-3]
    if not base:
        base = rest
    if base in by_key:
        return by_key[base][0]
    for k in sorted(by_key, key=len, reverse=True):
        if base.startswith(k) and len(k) >= 1:
            return by_key[k][0]
    return None


def kalshi_groups(payload: dict, by_key: dict, today: dt.date) -> dict[str, list[dict]]:
    out = defaultdict(list)
    for e in payload.get("events") or []:
        tags = set(e.get("series_tags") or [])
        kind = "date" if "Earnings date" in tags else "eps" if "EPS" in tags else \
            "guidance" if "Guidance" in tags else "revenue" if "Revenue" in tags else None
        if not kind:
            continue
        ticker = kalshi_ticker(e.get("series_ticker") or "", tags, by_key)
        if not ticker:
            continue
        sub = (e.get("sub_title") or "").strip()
        et = (e.get("event_ticker") or "").upper()
        if kind in ("eps", "revenue"):
            suffix = et.rsplit("-", 1)[-1] if "-" in et else et
            if not (re.search(r"\d{2}Q[1-4]$", suffix) or re.search(r"\bQ[1-4]\b", sub)):
                continue                     # annual revenue / annual KPI, not the quarterly results
        markets = list(e.get("markets") or [])
        if kind == "date":
            def date_key(m):
                tail = str(m.get("ticker") or "").rsplit("-", 1)[-1]
                try:
                    return dt.datetime.strptime(tail, "%d%b%y")
                except ValueError:
                    r = re.search(r"and\s+([A-Z][a-z]+\s+\d{1,2},\s+\d{4})", str(m.get("rules") or ""))
                    try:
                        return dt.datetime.strptime(r.group(1), "%B %d, %Y") if r else dt.datetime.max
                    except ValueError:
                        return dt.datetime.max
            markets.sort(key=date_key)
        closes = []
        for m in markets:
            try:
                closes.append(dt.date.fromisoformat(str(m.get("close") or "")[:10]))
            except ValueError:
                pass
        if closes and (max(closes) < today or min(closes) > today + dt.timedelta(days=HORIZON)):
            continue
        rows = []
        labels = []
        for m in markets:
            p = kalshi_prob(m)
            if p is None:
                continue
            if kind == "date":
                label = str(m.get("yes_sub_title") or "").strip()
                label = label[:1].upper() + label[1:] if label else label
                rows.append([None, None, round(p, 4), label])
            else:
                x = m.get("floor_strike") if isinstance(m.get("floor_strike"), (int, float)) else None
                label = short_label(m.get("yes_sub_title") or m.get("title") or "")
                if x is None:
                    x = amount(label)
                labels.append(m.get("yes_sub_title") or "")
                rows.append([five(x), None, round(p, 4), label])
        if not rows:
            continue
        if kind == "date":
            unit = ""
            ttype = "date"
            med = None
        else:
            rows.sort(key=lambda r: (r[0] is None, r[0] if r[0] is not None else 0))
            unit = unit_of(" ".join(labels))
            ttype = "above"
            med = five(median_above(rows))
        series_title = e.get("series_title") or ""
        if kind == "date":
            name, period, cat = "Results date", (sub or "Next quarter"), "date"
        elif kind == "guidance":
            low = f"{series_title} {e.get('title') or ''}".lower()
            if "capex" in low:
                name = "Capital spending guidance"
            elif "ebitda" in low:
                name = "EBITDA guidance"
            elif "revenue" in low:
                name = "Revenue guidance"
            else:
                name = "Guidance"
            period, cat = (sub or "Next results"), "guidance"
        elif kind == "eps":
            low = series_title.lower()
            if "class b" in low:
                name = "Earnings a share, Class B"
            elif "gaap" in low:
                name = "Earnings a share, GAAP diluted"
            else:
                name = "Earnings a share, diluted"
            m_ = re.search(r"\bin\s+(.+)$", sub, re.I)
            period, cat = (m_.group(1).strip() if m_ else sub or "Next quarter"), "eps"
        else:
            metric = re.sub(r"\s+in\s+.+$", "", sub, flags=re.I).strip()
            if not metric:
                metric = "revenue" if "revenue" in (e.get("title") or "").lower() else "Revenue"
            if metric.lower() in ("total revenue", "total revenues"):
                name, cat = "Revenue", "revenue"
            else:
                name = cap(metric)
                cat = "metric"
            m_ = re.search(r"\bin\s+(.+)$", sub, re.I)
            period = m_.group(1).strip() if m_ else (sub or "Next quarter")
        vol = volume(*(m.get("volume") for m in markets))
        out[ticker].append({
            "v": "Kalshi", "k": cat, "n": name, "q": period, "t": ttype, "u": unit,
            "url": KALSHI_URL + str(e.get("series_ticker") or "").lower(),
            "d": None, "rows": rows, "med": med, "vol": round(vol, 1),
        })
    return out


def poly_ticker(event: dict, by_key: dict, by_first: dict | None = None) -> tuple[str, str] | None:
    title = event.get("title") or ""
    qs = " ".join(str(m.get("question") or "") for m in event.get("markets") or [])
    text = f"{title} {qs} {event.get('description') or ''}"
    cand = []
    for m in re.finditer(r"\(([A-Z][A-Z0-9.\-]{0,6})\)", f"{title} {qs}"):
        cand.append(key(m.group(1)))
    for tag in event.get("tags") or []:
        cand.append(key(tag))
    for s in event.get("series") or []:
        cand.append(key(str(s).split("-", 1)[0]))
    for w in words(title):
        if w not in LEAD and by_first:
            cand += [key(t) for t, _ in by_first.get(w, ())]
    seen = set()
    for k in cand:
        if k in seen:
            continue
        seen.add(k)
        if k in by_key:
            ticker, name = by_key[k]
            if name_matches(ticker, name, text):
                return ticker, name
    return None


def poly_period(event: dict) -> str:
    title = event.get("title") or ""
    desc = event.get("description") or ""
    m = re.search(r"\bQ([1-4])\s*(FY\s*)?(\d{4})\b", title, re.I)
    if m:
        return f"Q{m.group(1)} FY{m.group(3)}" if m.group(2) else f"Q{m.group(1)} {m.group(3)}"
    if re.search(r"\bguidance\b", title, re.I):
        m = re.search(r"\bFY\s*(\d{4})\b", title, re.I)
        if m:
            return m.group(1)
        m = re.search(r"\b(20\d{2})\b", title)
        if m:
            return m.group(1)
    m = re.search(r"\b(fourth|third|second|first)\s+quarter\s+of\s+fiscal\s+(?:year\s+)?(\d{4})", desc, re.I)
    if m:
        q = {"first": 1, "second": 2, "third": 3, "fourth": 4}[m.group(1).lower()]
        return f"Q{q} FY{m.group(2)}"
    m = re.search(r"\b(fourth|third|second|first)\s+fiscal\s+quarter\b.*?\bfiscal\s+(?:year\s+)?(\d{4})", desc, re.I | re.S)
    if m:
        q = {"first": 1, "second": 2, "third": 3, "fourth": 4}[m.group(1).lower()]
        return f"Q{q} FY{m.group(2)}"
    m = re.search(r"\bQ([1-4])\s+FY\s*(\d{4})\b", desc, re.I)
    if m:
        return f"Q{m.group(1)} FY{m.group(2)}"
    m = re.search(r"\bQ([1-4])\b", title, re.I)
    if m:
        return f"Q{m.group(1)}"
    m = re.search(r"\b(20\d{2})\b", title)
    if m:
        return m.group(1)
    return "Next results"


def poly_metric(event: dict, company: str, is_beat: bool, ticker: str = "") -> str:
    title = (event.get("title") or "").strip().rstrip("?")
    desc = event.get("description") or ""
    if is_beat:
        low = desc.lower()
        if "non-gaap eps" in low or "non-gaap" in low[:500]:
            return "Earnings a share, non-GAAP"
        if "gaap eps" in low:
            return "Earnings a share, GAAP"
        return "Earnings a share"
    low = title.lower()
    if "guidance" in low:
        if "capex" in low:
            return "Capital spending guidance"
        if "ebitda" in low:
            return "EBITDA guidance"
        if "revenue" in low:
            return "Revenue guidance"
        return "Guidance"
    m = re.search(r"^how many\s+(.+?)\s+in\s+q[1-4]\b", title, re.I)
    if m:
        metric = m.group(1).strip()
        # drop the company name from the front ("Tesla deliveries" -> "Deliveries")
        ctoks = words(company)
        mtoks = words(metric)
        while mtoks and (mtoks[0] in ctoks or mtoks[0] in (key(company).lower(), "inc", "corp")):
            mtoks.pop(0)
        if mtoks:
            return " ".join(mtoks).capitalize()
        return "Figure"
    s = re.sub(r"^Will\s+", "", title, flags=re.I)
    # remove a company mention and its ticker in brackets: "NVIDIA (NVDA) Q4 Data Center revenue be above __"
    if re.match(r"^.*?\([A-Z0-9.\-]+\)\s*", s):
        s = re.sub(r"^.*?\([A-Z0-9.\-]+\)\s*", "", s, count=1)
    else:
        # strip a leading company name/ticker mention
        toks = s.split()
        ctoks = set(words(company)) | set(ALIASES.get(key(ticker), ()))
        k = 0
        while k < len(toks):
            w = words(toks[k])
            if w and (w[0] in ctoks or tokens_match(words(toks[k]), words(company))):
                k += 1
            else:
                break
        if k:
            s = " ".join(toks[k:])
    s = re.sub(r"\bQ[1-4](?:\s+FY\s*\d{4})?\b", " ", s, flags=re.I)
    s = re.sub(r"\bFY\s*\d{4}\b", " ", s, flags=re.I)
    s = re.sub(r"\b20\d{2}\b", " ", s)
    s = re.sub(r"\b(?:be\s+)?above\s+_+", " ", s, flags=re.I)
    s = re.sub(r"\babove\s+_+", " ", s, flags=re.I)
    s = re.sub(r"\b(?:be|is)\s+above\b.*$", " ", s, flags=re.I)
    s = re.sub(r"\s+in\s+q[1-4].*$", " ", s, flags=re.I)
    s = re.sub(r"\s+", " ", s).strip(" ?_")
    s = re.sub(r"^-\s*", "", s)
    s = re.sub(r"\bcapex\b", "capital spending", s, flags=re.I)
    if s.lower() == "revenue" or s.lower() == "total revenue":
        return "Revenue"
    if s.lower() == "deliveries":
        return "Deliveries"
    return cap(s) if s else "Results figure"


def tokens_match(a: list[str], b: list[str]) -> bool:
    return bool(a and b and a == b)


def poly_above(question: str, group_title: str = "") -> tuple[float | None, str]:
    m = re.search(r"\b(?:above|more than|over)\s+(.+?)(?:\?|$)", question or "", re.I)
    seg = (m.group(1) if m else question or "").strip().rstrip("?").strip()
    label = short_label(group_title) if group_title else short_label(seg)
    label = re.sub(r"\s+", " ", label).strip()
    x = amount(seg)
    if x is None:
        x = amount(label)
    return five(x), label


def poly_bucket(question: str, group_title: str) -> tuple[float | None, float | None]:
    q = (question or "").strip()
    m = re.search(r"between\s+([^?]+?)\s+and\s+([^?]+?)(?:\?|$)", q, re.I)
    if m:
        return five(amount(m.group(1))), five(amount(m.group(2)))
    m = re.search(r"from\s+([^?]+?)\s+to\s+(?:under\s+)?([^?]+?)(?:\?|$)", q, re.I)
    if m:
        return five(amount(m.group(1))), five(amount(m.group(2)))
    m = re.search(r"(?:less than|under|below)\s+([^?]+?)(?:\?|$)", q, re.I)
    if m:
        return None, five(amount(m.group(1)))
    m = re.search(r"(?:more than|above|over)\s+([^?]+?)(?:\?|$)", q, re.I)
    if m:
        return five(amount(m.group(1))), None
    t = (group_title or "").strip()
    if t:
        m = re.match(r"^\s*<\s*(.+)$", t)
        if m:
            return None, five(amount(m.group(1)))
        m = re.match(r"^\s*(.+?)\s+to\s+(?:under\s+)?(.+?)\s*$", t)
        if m:
            return five(amount(m.group(1))), five(amount(m.group(2)))
        m = re.match(r"^\s*[>+]\s*(.+)$", t)
        if m:
            return five(amount(m.group(1))), None
        m = re.match(r"^\s*(.+?)\s*\+$", t)
        if m:
            return five(amount(m.group(1))), None
    return None, None


def poly_consensus(desc: str) -> float | None:
    m = re.search(r"consensus estimate.*?\$\s*(-?[\d,]+(?:\.\d+)?)", desc or "", re.I | re.S)
    if not m:
        m = re.search(r"(?:EPS|earnings per share)\b.*?\$\s*(-?[\d,]+(?:\.\d+)?)", desc or "", re.I | re.S)
    if not m:
        return None
    try:
        return five(float(m.group(1).replace(",", "")))
    except ValueError:
        return None


def polymarket_groups(payload: dict, by_key: dict, by_first: dict, today: dt.date) -> dict[str, list[dict]]:
    out = defaultdict(list)
    horizon = today + dt.timedelta(days=HORIZON)
    for e in payload.get("events") or []:
        if not e.get("active") or e.get("closed"):
            continue
        try:
            end = dt.date.fromisoformat(str(e.get("endDate") or "")[:10])
        except ValueError:
            continue
        if end < today or end > horizon:
            continue
        title = e.get("title") or ""
        tags = set(e.get("tags") or [])
        is_beat = "earnings" in tags or bool(re.search(r"\bbeat\b.*\bearnings\b", title, re.I))
        if not is_beat:
            if "kpis" not in tags:
                continue
            if not (re.search(r"\bguidance\b", title, re.I) or re.search(r"\bQ[1-4]\b", title, re.I)):
                continue                      # annual actuals and product launches, not next quarter's results
        mapped = poly_ticker(e, by_key, by_first)
        if not mapped:
            continue
        ticker, company = mapped
        period = poly_period(e)
        markets = e.get("markets") or []
        rows, labels = [], []
        if is_beat:
            ttype, name, unit, cat = "beat", poly_metric(e, company, True, ticker), "usd", "eps"
            threshold = poly_consensus(e.get("description") or "")
            for m in markets:
                p = poly_prob(m)
                if p is None:
                    continue
                label = f"${threshold:g} consensus" if threshold is not None and threshold >= 0 else \
                    (f"-${abs(threshold):g} consensus" if threshold is not None else "Beat consensus")
                rows.append([threshold, None, round(p, 4), label])
            rows.sort(key=lambda r: (r[0] is None, r[0] or 0))
        else:
            qs = [str(m.get("question") or "") for m in markets]
            is_above = bool(qs) and all(re.search(r"\b(?:above|more than|over)\b", q, re.I) for q in qs)
            low = title.lower()
            guidance = "guidance" in low
            name = poly_metric(e, company, False, ticker)
            if is_above:
                ttype = "above"
                cat = "guidance" if guidance else ("revenue" if name.lower() in ("revenue", "total revenue") else "metric")
                for m in markets:
                    p = poly_prob(m)
                    if p is None:
                        continue
                    x, label = poly_above(m.get("question") or "", m.get("groupItemTitle") or "")
                    labels.append(label)
                    rows.append([x, None, round(p, 4), label])
                rows.sort(key=lambda r: (r[0] is None, r[0] if r[0] is not None else 0))
                unit = unit_of(" ".join(labels))
            else:
                cat = "guidance" if guidance else ("revenue" if name.lower() in ("revenue", "total revenue") else "metric")
                single_yes = len(markets) == 1 and not any(
                    re.search(r"(?:less than|under|between|from\s+.+\s+to|more than|above)", q, re.I) for q in qs)
                if single_yes:
                    ttype, unit = "yes", ""
                    m = markets[0]
                    p = poly_prob(m)
                    if p is not None:
                        rows.append([None, None, round(p, 4), (m.get("question") or "").strip()])
                else:
                    ttype = "range"
                    for m in markets:
                        p = poly_prob(m)
                        if p is None:
                            continue
                        q = m.get("question") or ""
                        lo, hi = poly_bucket(q, m.get("groupItemTitle") or "")
                        label = str(m.get("groupItemTitle") or q).strip(" ?")
                        labels.append(f"{q} {label}")
                        rows.append([lo, hi, round(p, 4), label])
                    rows.sort(key=lambda r: (r[0] if r[0] is not None else -math.inf,
                                             r[1] if r[1] is not None else math.inf))
                    unit = unit_of(" ".join(labels))
        if not rows:
            continue
        med = five(median_above(rows)) if ttype == "above" else None
        vol = volume(*(m.get("volume") for m in markets))
        slug = e.get("slug") or ""
        out[ticker].append({
            "v": "Polymarket", "k": cat, "n": name, "q": period, "t": ttype, "u": unit,
            "url": POLY_URL + slug if slug else None, "d": end.isoformat(),
            "rows": rows, "med": med, "vol": round(vol, 1),
        })
    return out


def main() -> None:
    ix_path = SITE / "index.json"
    if not ix_path.is_file():
        raise SystemExit(f"no {ix_path}: run scripts/build_stock_pages.py first")
    ix = json.loads(ix_path.read_text())
    today = dt.date.fromisoformat(ix["prices"])
    by_key, by_first = {}, defaultdict(list)
    for t, name, *_ in ix["list"]:
        by_key.setdefault(key(t), (t, name))
        toks = [w for w in words(name) if w not in LEGAL] or words(name)
        if toks:
            by_first[toks[0]].append((t, name))
    kalshi = predictions.load("kalshi.json.gz")
    poly = predictions.load("polymarket.json.gz")
    if not kalshi and not poly:
        print("no prediction markets stored: nothing added")
        return
    groups = defaultdict(list)
    for src in (kalshi_groups(kalshi, by_key, today), polymarket_groups(poly, by_key, by_first, today)):
        for t, gs in src.items():
            groups[t].extend(gs)
    for t, gs in groups.items():
        gs.sort(key=lambda g: (ORDER.get(g["k"], 9), g["n"].lower(), g["q"], g["v"]))
    at_raw = kalshi.get("at") or poly.get("at") or ""
    at = f"{at_raw[:4]}-{at_raw[4:6]}-{at_raw[6:8]}" if len(at_raw) >= 8 and at_raw[4:6].isdigit() else at_raw
    with_data = 0
    total = 0
    for t, *_ in ix["list"]:
        p = SITE / f"{t}.json"
        c = json.loads(p.read_text())
        gs = groups.get(t) or []
        c["pred"] = {"at": at, "g": gs} if gs else None
        p.write_text(json.dumps(c, separators=(",", ":"), allow_nan=False))
        total += len(gs)
        with_data += bool(gs)
    print(f"prediction markets for {with_data} of {len(ix['list'])} companies: {total} market groups")


if __name__ == "__main__":
    main()
