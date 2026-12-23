"""The SEC's 8-K filings: which items each one names, and for those that name only Item 8.01 ("Other events"), what they say, so the
site can tell an "other event" apart (a dividend, a notes offering, a lawsuit, ...) and link each 8-K to its own filing. Free.

    fetch(days, minutes)   into raw/sec-8k/<UTC time>/:
        filings.jsonl.gz   one line per 8-K that a listed company filed in the last `days` days and no earlier fetch recorded:
                           {"cik", "acc", "filed", "report", "items", "doc"}, plus "text" (the words under Item 8.01) and "exhibit"
                           (the start of the press release, when the 8.01 words only point to one) when 8.01 is its only item
        docs.zip           those filings' main documents and press releases, as served (kept on S3; the build doesn't read them)
                           A fetch stops after `minutes` and stores what it has; the next one carries on, since it skips what's stored.
    records()              every stored line
    kind(text, exhibit)    what an 8.01 filing was about, by the rules in KINDS; None when no rule fits

How: the quarterly EDGAR form index lists every 8-K with its company and filing number; the company's filing history on
data.sec.gov gives each one's items and main document; then one request for that document, and two more for the press release.
The SEC refuses automated requests without a contact, so this needs SEC_CONTACT (an email address) in the environment. It goes to
the SEC's two hosts in the User-Agent and nowhere else: it is never stored, logged or printed. Requests stay under the SEC's ten a second.
"""
import datetime as dt
import gzip
import html
import io
import json
import pathlib
import re
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed

import pandas as pd

import stockapp
from stockapp.nport import ARCHIVE, contact, listing, quarters

DATASET = "sec-8k"
HOSTS = {"www.sec.gov", "data.sec.gov"}
PER_SECOND = 8
OTHER = {"8.01"}                  # with 9.01 (exhibits attached), which says nothing on its own
FORMS = ("8-K", "6-K")            # a 6-K is a foreign company's report: no items, so each one is read (Sharadar files them under 8.01)


class Pace:
    """At most n requests a second across every thread."""
    def __init__(self, n: float):
        self.gap, self.next, self.lock = 1 / n, 0.0, threading.Lock()

    def wait(self) -> None:
        with self.lock:
            now = time.monotonic()
            at = max(now, self.next)
            self.next = at + self.gap
        time.sleep(at - now)


class Gone(Exception):
    pass


def getter(per_second: float = PER_SECOND):
    head = {"User-Agent": f"stock-app {contact()}", "Accept-Encoding": "gzip"}
    pace = Pace(per_second)

    def get(url: str) -> bytes:
        if urllib.parse.urlsplit(url).hostname not in HOSTS:
            raise ValueError(f"{url} is not the SEC's")          # the contact goes to the SEC only
        for tries in range(4):
            pace.wait()
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=head), timeout=60) as r:
                    b = r.read()
                    return gzip.decompress(b) if r.headers.get("Content-Encoding") == "gzip" else b
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    raise Gone(url) from None
                if e.code not in (403, 429, 500, 502, 503) or tries == 3:
                    raise
            except (urllib.error.URLError, TimeoutError, ConnectionError):
                if tries == 3:
                    raise
            time.sleep(10 * (tries + 1))                    # the SEC asks for a pause when it's busy or we went too fast
        raise AssertionError
    return get


def companies() -> set[str]:
    """SEC numbers of every listed company, from the raw table (on GitHub Actions the fetch comes before anything is built)."""
    t = pd.concat(pd.DataFrame(pd.read_csv(f, names=cols, dtype=str, keep_default_na=False)) for cols, f in stockapp.csv_streams(stockapp.sharadar_parts("tickers")[-1]["files"]))
    t = t[(t.table == "stocks") & (t.isdelisted == "N")]
    return {c.lstrip("0") for c in t.secfilings.str.extract(r"CIK=(\d+)")[0].dropna()}


def records() -> list[dict]:
    out = []
    for f in sorted((stockapp.RAW / DATASET).glob("*/filings.jsonl.gz")):
        with gzip.open(f, "rt") as g:
            out += [json.loads(line) for line in g if line.strip()]
    return out


def plain(raw: bytes) -> str:
    """A filing's HTML as lines of text."""
    s = raw.decode("utf-8", "replace")
    s = re.sub(r"(?is)<(script|style|ix:header|head)\b.*?</\1\s*>", " ", s)
    s = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h\d|table|center)\s*>", "\n", s)
    s = html.unescape(re.sub(r"(?s)<[^>]*>", " ", s)).replace("\xa0", " ").replace("\u200b", "")
    lines = (re.sub(r"[ \t\r\f\v]+", " ", x).strip() for x in s.split("\n"))
    return "\n".join(x for x in lines if x)


def item801(text: str, cap: int = 4000) -> str:
    """The words under Item 8.01, up to the next item or the signatures; the whole text when there is no such heading."""
    for m in re.finditer(r"item\s*8\.\s*01\.?\s*[:\-–—.]?\s*(other\s+events\.?)?", text, re.I):
        rest = text[m.end():]
        end = re.search(r"\n\s*item\s*9\.\s*01|\n\s*signatures?\s*\n|\n\s*\(d\)\s*exhibits", rest, re.I)
        body = rest[:end.start() if end else cap].strip()
        if len(body) > 40:
            return body[:cap]
    return text[:cap]


def pointer(text: str) -> bool:
    """Do the 8.01 words mostly point to an attached press release?"""
    return len(text) < 700 or (len(text) < 1600 and bool(re.search(r"exhibit\s*99", text, re.I)))


def exhibit_name(index: dict, main: str | None = None) -> str | None:
    """The press release among a filing's files (EDGAR's index.json): the first one named like ex99 or ex-99.1; failing that,
    the filing's one other web page."""
    pages = [n for n in sorted(i["name"] for i in index.get("directory", {}).get("item", []))
             if n.lower().endswith((".htm", ".html")) and n != main and "index" not in n.lower()]
    return next((n for n in pages if re.search(r"ex[-_]?99", n, re.I)), pages[0] if len(pages) == 1 else None)


def history(get, cik: str, want: set[str]) -> dict[str, dict]:
    """{filing number: {filed, report, items, doc}} for `want`, from the company's filing history (older pages only when needed)."""
    j = json.loads(get(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json"))
    out = {}

    def take(r: dict) -> None:
        for i, acc in enumerate(r.get("accessionNumber", [])):
            if acc in want:
                out[acc] = {"filed": r["filingDate"][i], "report": r["reportDate"][i] or None, "doc": r["primaryDocument"][i],
                            "items": [x.strip() for x in (r["items"][i] or "").split(",") if x.strip()]}
    take(j["filings"]["recent"])
    for page in j["filings"].get("files", []):
        if want <= set(out):
            break
        take(json.loads(get(f"https://data.sec.gov/submissions/{page['name']}")))
    return out


def cover_off(text: str, cap: int = 4000) -> str:
    """A 6-K without its standard cover page (which ends with the Form 20-F / 40-F check boxes) and its signatures."""
    ends = [m.end() for m in re.finditer(r"form 40-f\.?|regulation s-t rule 101\(b\)\(\d\)\.?|yes ?☐ ?no ?☒|no ?☒", text[:5000], re.I)]
    body = text[ends[-1]:] if ends else text
    sig = re.search(r"\n\s*signatures?\s*(\n|$)", body, re.I)
    return body[:sig.start() if sig else cap].strip()[:cap]


def one_company(get, cik: str, filings: list[tuple]) -> tuple[list[dict], list[tuple[str, bytes]]]:
    """Every wanted filing of one company: its record, and the documents of the 8-Ks that name only 8.01 and of every 6-K."""
    h = history(get, cik, {f[0] for f in filings})
    recs, docs = [], []
    for acc, filed, *form in filings:
        form = form[0] if form else "8-K"
        r = {"cik": cik, "acc": acc, "form": form} | h.get(acc, {"filed": filed, "report": None, "doc": None, "items": None})
        folder = f"{ARCHIVE}edgar/data/{cik}/{acc.replace('-', '')}/"
        if r["doc"] and (form == "6-K" and r["items"] is not None or r["items"] and set(r["items"]) - {"9.01"} <= OTHER):
            try:
                raw = get(folder + r["doc"])
                docs.append((f"{cik}/{acc}/{r['doc']}", raw))
                r["text"] = cover_off(plain(raw)) if form == "6-K" else item801(plain(raw))
                if pointer(r["text"]) and (name := exhibit_name(json.loads(get(folder + "index.json")), r["doc"])):
                    ex = get(folder + name)
                    docs.append((f"{cik}/{acc}/{name}", ex))
                    r["exhibit"] = plain(ex)[:3000]
            except Gone:
                r["text"] = r.get("text") or None
        recs.append(r)
    return recs, docs


def wanted(get, days: int, ciks: set[str], stored: set[str]) -> dict[str, list[tuple[str, str, str]]]:
    """{company: [(filing number, date filed, form)]}: the 8-Ks and 6-Ks in the EDGAR form index for the last `days` days not stored yet."""
    since, today = f"{dt.date.today() - dt.timedelta(days=days)}", dt.date.today()
    out: dict[str, list] = {}
    for y, q in quarters(today, days // 90 + 2):
        if dt.date(y, 3 * q, 1) + dt.timedelta(days=31) < dt.date.fromisoformat(since):
            continue
        try:
            rows = listing(gzip.decompress(get(f"{ARCHIVE}edgar/full-index/{y}/QTR{q}/form.gz")).decode("latin-1"))
        except Gone:                                  # the first day of a quarter has no index yet
            print(f"  no index for {y} Q{q} yet", flush=True)
            continue
        mine = [r for r in rows if r[0] in FORMS]
        print(f"  {y} Q{q}: {len(mine):,} 8-Ks and 6-Ks, to {max((r[2] for r in mine), default='-')}", flush=True)
        for form, cik, filed, path in mine:
            acc = path.rsplit("/", 1)[-1].removesuffix(".txt")
            if cik in ciks and filed >= since and acc not in stored:
                out.setdefault(cik, []).append((acc, filed, form))
    return out


def fetch(days: int = 365, minutes: float = 100, workers: int = 6, get=None) -> pathlib.Path | None:
    get, start = get or getter(), time.monotonic()
    stored = {r["acc"] for r in records() if r.get("items") is not None}
    todo = wanted(get, days, companies(), stored)
    print(f"{sum(map(len, todo.values())):,} new 8-Ks and 6-Ks at {len(todo):,} companies", flush=True)
    if not todo:
        return None
    captured, recs, failed = stockapp.captured_now(), [], []
    with tempfile.TemporaryDirectory() as tmp:
        tmp = pathlib.Path(tmp)
        with zipfile.ZipFile(tmp / "docs.zip", "w", zipfile.ZIP_DEFLATED) as z, ThreadPoolExecutor(workers) as pool:
            jobs = {}
            for cik, fs in sorted(todo.items(), key=lambda kv: max(f[1] for f in kv[1]), reverse=True):     # newest first, so a short run gets the news
                jobs[pool.submit(lambda c=cik, f=fs: one_company(get, c, f) if time.monotonic() - start < minutes * 60 else None)] = cik
            for n, job in enumerate(as_completed(jobs), 1):
                try:
                    got = job.result()
                except Exception as e:                # one company the SEC won't serve doesn't stop the rest
                    failed.append(jobs[job])
                    print(f"  {jobs[job]}: {type(e).__name__} {e}", flush=True)
                    continue
                if got:
                    recs += got[0]
                    for name, b in got[1]:
                        z.writestr(name, b)
                if n % 250 == 0:
                    print(f"  {n:,} of {len(jobs):,} companies, {len(recs):,} filings, {time.monotonic() - start:.0f}s", flush=True)
        left = len(todo) - len(failed) - len({r["cik"] for r in recs})
        print(f"{len(recs):,} filings stored ({sum('text' in r for r in recs):,} with their words); {len(failed)} companies failed; {left} left for the next run", flush=True)
        if not recs:
            return None
        with gzip.open(tmp / "filings.jsonl.gz", "wt") as g:
            g.writelines(json.dumps(r, separators=(",", ":")) + "\n" for r in recs)
        stockapp.ingest(tmp / "docs.zip", DATASET, captured)
        return stockapp.ingest(tmp / "filings.jsonl.gz", DATASET, captured).parent


# What an 8.01 filing was about: the rule matched earliest in its words (then in its press release); a tie goes to the one listed first.
# Each label finishes "Other event: ..." on the site. Built and checked against a year of real filings (tests/test_sec8k.py).
KINDS = [
    ("Dividend declared", r"declared? (a |an |its )?(regular |quarterly |special |monthly |semi-annual |annual |cash |interim |final |supplemental )*(cash )?(dividend|distribution)|dividend (was |has been )?declared|declaration of (a |an |the |its )?.{0,60}?(dividend|distribution)|(board|directors) (has )?approved (a |the )?(quarterly |special )?(cash )?dividend|declared a \$[\d.]+ per (common )?share|dividend rate"),
    ("Share buyback", r"transactions? in own shares|purchase of own shares|share buy-?back|(share|stock) (re)?purchase (program|plan|authori[sz]ation)|repurchase (up to|of up to) |accelerated share repurchase|authori[sz]ed (the )?(re)?purchase of up to|buyback|dutch auction|tender offer to (purchase|buy) .{0,80}?(shares|common stock)"),
    ("Notes offering", r"(priced|pricing of|closed|completed|launch(ed)?|commenced|announc\w+) (an?|its|the)?\s*(underwritten |registered |public |private |offering of )*(offering of )?\$?[\d.,]+ (million|billion)?\s*(aggregate principal amount|in aggregate principal)|senior (unsecured |secured )?notes due|notes offering|debentures due|underwriting agreement.{0,200}?notes|indenture.{0,120}?notes"),
    ("Debt or preferred redeemed or bought back", r"(redeem|redemption of|redemption notice|notice of (full |partial )?redemption).{0,160}?(notes|debentures|bonds|preferred)|tender offers?.{0,240}?(notes|debentures)|(repurchase|exchange|retire)s? .{0,80}?(aggregate principal|convertible (senior )?notes|notes due)"),
    ("Share offering", r"at[- ]the[- ]market|equity distribution agreement|(open market )?sales agreement|(priced|pricing of|closed|launch(ed)?|proposed).{0,60}?(public|underwritten|registered direct)? ?offering of [\d,]+ shares|offering of (its )?(common stock|ordinary shares|american depositary)|registered direct offering|underwritten public offering|private placement"),
    ("Offering paperwork", r"opinion of .{0,80}?(counsel|llp|l\.l\.p)|legal opinion|exhibit 5\.1|(filed|filing).{0,80}?(in connection with|incorporat\w+ by reference).{0,80}?registration statement|prospectus supplement"),
    ("SPAC deadline or trust", r"trust account|extend the (date|period|deadline).{0,120}?business combination|business combination (period|deadline)|blank check"),
    ("Merger update", r"merger agreement|asset purchase agreement|unsolicited|non-binding (proposal|offer|indication)|agreement and plan of merger|proposed (merger|acquisition|transaction|business combination)|business combination|hart-scott-rodino|hsr act|waiting period|special meeting|definitive proxy|merger sub|(has|have) (completed the |closed the )?acqui(red|sition of)|completed (the|its) acquisition"),
    ("Exchange listing notice", r"\bnasdaq\b.{0,200}?(letter|notif|hearing|panel|deficien|delist)|(letter|notice) from (the )?(nasdaq|nyse|new york stock exchange)|listing (rule|standard|requirement)|minimum bid price|delist\w*"),
    ("Lawsuit or settlement", r"lawsuit|purported (stock|share)holder|named (as )?defendants?|deferred prosecution|department of justice|\bdoj\b|litigation|complaint|class action|settle(ment|d)\b|\bcourt\b|\bjury\b|verdict|arbitration|subpoena|derivative action|plaintiff"),
    ("FDA or trial news", r"\bfda\b|food and drug administration|clinical (trial|study|hold|data)|pre-?clinical|phase [123i]|topline|top-line|\bpdufa\b|\bnda\b|\bbla\b|marketing authori[sz]ation|\bema\b|breakthrough therapy|fast track"),
    ("Crypto holdings", r"bitcoin|\bbtc\b|\bether(eum)?\b|\bsol\b|solana|digital asset (treasury|holdings|strategy)|crypto"),
    ("Stock split", r"(reverse|forward) (stock |share )?split|\b[\w]+-for-[\w]+ (stock |share )?split|stock split (will|to) (be )?(effect|implement)"),
    ("Leadership change", r"(appoint|nam|elect)(ed|s) .{0,80}?(president|chief|ceo|cfo|chair|director|officer)|passing of|passed away|resign(ed|ation)|\bretire(s|d|ment)? (as|from)\b|will step down|succession"),
    ("Earnings date", r"(conference call|webcast).{0,120}?(results|earnings)|(results|earnings).{0,120}?(conference call|webcast)|will (report|release|announce) .{0,60}?(results|earnings)"),
    ("Investor presentation", r"investor (day|presentation|conference|meeting)|corporate presentation|presentation (materials|slides)|will (present|participate) at|slide (deck|presentation)|fireside"),
    ("Contract or partnership", r"awarded|task order|\bcontract\b|memorandum of understanding|partnership|collaboration|strategic alliance|joint venture|license agreement|supply agreement|distribution agreement"),
    ("Regulator or rate case", r"rate (case|increase|review|request)|(public (utility|utilities|service)|corporation|utilities) commission|\bferc\b|regulatory approval"),
    ("Annual meeting", r"annual (general )?meeting of (stock|share)holders|annual meeting|(annual|extraordinary|special) general meeting|\bagm\b|\begm\b|record date"),
    ("Results released", r"(first|second|third|fourth|q[1-4]|quarter(ly)?|half[- ]year(ly)?|interim|annual|full[- ]year|fiscal( year)?|nine[- ]month|six[- ]month)( quarter)?( \d{4})?( (unaudited|audited|consolidated))? (financial |operating |earnings )?(results|statements|report)|results (for|of) the (quarter|period|year|six|nine|three|first|second|third|fourth)|earnings release"),
    ("Insider or large-holder dealing", r"\bpdmr\b|persons? discharging managerial|director(s'|s)? (dealings?|shareholdings?)|notification of (major )?holdings?|form 144|major shareholding"),
    ("Share count update", r"total voting rights|block listing|change in (share capital|number of shares)|monthly (return|report) (of|on) (equity|share)"),
    ("Charter or domicile", r"reincorporat\w+|certificate of conversion|redomesticat\w+|redomicil\w+|change (its|the company's) (name|state of incorporation)|name change"),
    ("Cybersecurity", r"cyber|ransomware|unauthori[sz]ed access|(information )?security (incident|event)|data breach"),
    ("Credit rating", r"moody'?s|standard & poor'?s|s&p global ratings|fitch|credit rating"),
    ("Business update", r"(operating|operational|business|production|sales|traffic|delivery|deliveries|corporate) (update|results|statistics)|preliminary (unaudited )?(results|revenue)|guidance|monthly (sales|operating)|net asset value|\bnav\b|distribution rate|technical report|feasibility study|resource estimate|drill(ing)? results|capacity auction|auction results"),
]
KIND_RE = [(k, re.compile(p, re.I)) for k, p in KINDS]
# the standard warning about forward-looking statements, which names the Private Securities Litigation Reform Act: left out
WARNING = re.compile(r"cautionary (note|statement)|forward-looking statements?", re.I)
PSLRA = re.compile(r"private securities litigation reform act", re.I)


def kind(text: str | None, exhibit: str | None = None) -> str | None:
    """The rule whose words come first: these filings say what happened in their opening sentence, and mention the rest
    (the listing rule behind a reverse split, the lawsuit behind a settlement payment) later. A tie goes to the earlier rule."""
    for words in (text, exhibit):
        if words:
            w = re.sub(r"\s+", " ", words)
            if cut := WARNING.search(w, 200):         # past the opening, where the news is
                w = w[:cut.start()]
            w = PSLRA.sub("", w)
            hits = [(m.start(), i, k) for i, (k, rx) in enumerate(KIND_RE) if (m := rx.search(w))]
            if hits:
                return min(hits)[2]
    return None
