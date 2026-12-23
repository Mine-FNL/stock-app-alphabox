"""Insider trading: Form 4, which a company's directors, officers and holders of over 10% file within two business days of buying or
selling its shares. Free, from the SEC.

    fetch(minutes)   into raw/sec-form4/<UTC time>/, as served:
        <year>q<n>_form345.zip   the SEC's quarterly data set of every Form 3, 4 and 5 (its tables, tab-separated), for each of the
                                 last QUARTERS quarters not stored yet. It comes out some weeks after each quarter ends.
        recent.zip               each Form 4 about a listed company filed since the newest stored data set ends and not stored yet:
                                 its full submission (.txt, holding the form as XML), named by its path on EDGAR. Stops after
                                 `minutes` and stores what it has; the next fetch carries on.
    datasets(), recents()        the stored files the build reads

The SEC refuses automated requests without a contact, so this needs SEC_CONTACT (an email address); it goes to the SEC only
(stockapp/sec8k.getter). Requests stay under the SEC's ten a second.
"""
import datetime as dt
import gzip
import pathlib
import re
import tempfile
import time
import urllib.parse
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed

import stockapp
from stockapp.nport import ARCHIVE, listing, quarters
from stockapp.sec8k import Gone, companies, getter

DATASET = "sec-form4"
PAGE = "https://www.sec.gov/data-research/sec-markets-data/insider-transactions-data-sets"
QUARTERS = 5


def linked(page: str) -> dict[str, str]:
    """{"2026q3": url} for each quarter's data set linked on the SEC's page."""
    return {m[2].lower(): urllib.parse.urljoin(PAGE, m[1]) for m in re.finditer(r'href="([^"]*?(\d{4}q[1-4])_form345\.zip)"', page, re.I)}


def datasets() -> list[pathlib.Path]:
    """Each quarter's stored data set, the newest copy of each."""
    best: dict[str, pathlib.Path] = {}
    for p in sorted((stockapp.RAW / DATASET).glob("*/*_form345.zip")):
        best[p.name] = p
    return [best[k] for k in sorted(best)]


def recents() -> list[pathlib.Path]:
    return sorted((stockapp.RAW / DATASET).glob("*/recent.zip"))


def covered() -> dt.date | None:
    """The last day the stored data sets cover: the end of the newest quarter."""
    qs = [re.match(r"(\d{4})q([1-4])", p.name) for p in datasets()]
    if not qs:
        return None
    y, q = max((int(m[1]), int(m[2])) for m in qs)
    return dt.date(y + q // 4, q % 4 * 3 + 1, 1) - dt.timedelta(days=1)


def stored() -> set[str]:
    out = set()
    for z in recents():
        with zipfile.ZipFile(z) as f:
            out |= set(f.namelist())
    return out


def fetch(minutes: float = 8, workers: int = 6, get=None) -> pathlib.Path | None:
    get, start, captured = get or getter(), time.monotonic(), stockapp.captured_now()
    folder = None
    with tempfile.TemporaryDirectory() as tmp:
        tmp = pathlib.Path(tmp)
        have = {p.name for p in datasets()}
        links = linked(get(PAGE).decode("utf-8", "replace"))
        if not links:
            print(f"no data sets linked on {PAGE}", flush=True)
        for q in sorted(links)[-QUARTERS:]:
            name = f"{q}_form345.zip"
            if name in have:
                continue
            (tmp / name).write_bytes(b := get(links[q]))
            if b[:2] != b"PK":
                raise stockapp.Empty(f"{name}: not a zip")
            folder = stockapp.ingest(tmp / name, DATASET, captured).parent
            print(f"{name} stored ({len(b) / 1e6:.0f} MB)", flush=True)
        since = covered() or dt.date.today() - dt.timedelta(days=365)
        ciks, done, want = companies(), stored(), {}
        for y, q in quarters(dt.date.today(), 4):
            if dt.date(y + q // 4, q % 4 * 3 + 1, 1) <= since:
                continue
            try:
                rows = listing(gzip.decompress(get(f"{ARCHIVE}edgar/full-index/{y}/QTR{q}/form.gz")).decode("latin-1"))
            except Gone:
                continue
            for form, cik, filed, path in rows:          # a Form 4 is listed under the company and under each person who filed it
                if form == "4" and cik in ciks and filed > f"{since}" and path not in done:
                    want[path] = filed
        print(f"{len(want):,} Form 4s since {since} not stored yet", flush=True)
        got = {}
        with ThreadPoolExecutor(workers) as pool:
            jobs = {pool.submit(lambda p=p: get(ARCHIVE + p) if time.monotonic() - start < minutes * 60 else None): p for p in sorted(want, key=want.get, reverse=True)}
            for n, job in enumerate(as_completed(jobs), 1):
                try:
                    if (b := job.result()) is not None:
                        got[jobs[job]] = b
                except Exception as e:                    # one the SEC won't serve doesn't stop the rest
                    print(f"  {jobs[job]}: {type(e).__name__} {e}", flush=True)
                if n % 2000 == 0:
                    print(f"  {n:,} of {len(jobs):,}, {time.monotonic() - start:.0f}s", flush=True)
        print(f"{len(got):,} Form 4s fetched; {len(want) - len(got):,} left for the next fetch", flush=True)
        if got:
            with zipfile.ZipFile(tmp / "recent.zip", "w", zipfile.ZIP_DEFLATED) as z:
                for p, b in sorted(got.items()):
                    z.writestr(p, b)
            folder = stockapp.ingest(tmp / "recent.zip", DATASET, captured).parent
    return folder


# reading: one row per trade in shares (Form 4's table 1; options and other derivatives are left out)
COLS = ["acc", "filed", "issuer", "owner", "owner_cik", "role", "date", "code", "shares", "price", "ad", "after", "direct", "plan"]


def role(director: bool, officer: bool, ten: bool, title: str | None) -> str:
    t = (title or "").strip()
    if officer and t:
        return t
    return "Officer" if officer else "Director" if director else "Over 10% owner" if ten else "Other"


def num(x):
    try:
        v = float(str(x).replace(",", ""))
        return v if v == v else None
    except (TypeError, ValueError):
        return None


def day(x) -> str | None:
    """SEC dates as YYYY-MM-DD: the data sets write 31-MAR-2026, the forms 2026-03-31."""
    s = str(x or "").strip()[:11]
    for f in ("%d-%b-%Y", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(s[:11] if f == "%d-%b-%Y" else s[:10], f).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return None


def from_dataset(path: pathlib.Path) -> list[list]:
    import pandas as pd
    with zipfile.ZipFile(path) as z:
        names = {pathlib.PurePath(n).name.upper(): n for n in z.namelist()}
        read = lambda t: pd.read_csv(z.open(names[f"{t}.TSV"]), sep="\t", dtype=str, keep_default_na=False, quoting=3, on_bad_lines="skip").rename(columns=str.upper)
        sub, own, tr = read("SUBMISSION"), read("REPORTINGOWNER"), read("NONDERIV_TRANS")
    sub = sub[sub.DOCUMENT_TYPE == "4"]
    plan = sub.AFF10B5ONE if "AFF10B5ONE" in sub else pd.Series("", index=sub.index)
    sub = pd.DataFrame({"acc": sub.ACCESSION_NUMBER, "filed": sub.FILING_DATE.map(day), "issuer": sub.ISSUERCIK.str.lstrip("0"),
                        "plan": plan.map(lambda v: {"1": True, "true": True, "0": False, "false": False}.get(str(v).strip().lower()))})
    rel = own.RPTOWNER_RELATIONSHIP.str.lower()
    own = pd.DataFrame({"acc": own.ACCESSION_NUMBER, "owner": own.RPTOWNERNAME, "owner_cik": own.RPTOWNERCIK.str.lstrip("0"),
                        "role": [role("director" in r, "officer" in r, "tenpercent" in r.replace(" ", "").replace("%", "percent"), t) for r, t in zip(rel, own.RPTOWNER_TITLE)]})
    own = own.groupby("acc", as_index=False).first()                    # a joint filing: the first person named
    tr = pd.DataFrame({"acc": tr.ACCESSION_NUMBER, "date": tr.TRANS_DATE.map(day), "code": tr.TRANS_CODE.str.strip(), "shares": tr.TRANS_SHARES.map(num),
                       "price": tr.TRANS_PRICEPERSHARE.map(num), "ad": tr.TRANS_ACQUIRED_DISP_CD.str.strip(), "after": tr.SHRS_OWND_FOLWNG_TRANS.map(num),
                       "direct": tr.DIRECT_INDIRECT_OWNERSHIP.str.strip() != "I"})
    out = tr.merge(sub, on="acc").merge(own, on="acc", how="left")
    return out[COLS].astype(object).where(out[COLS].notna(), None).values.tolist()


def from_form(path: str, text: str) -> list[list]:
    """One Form 4's full submission (.txt): the header's filing date, and the XML form."""
    import xml.etree.ElementTree as ET
    m = re.search(r"<XML>\s*(.*?)\s*</XML>", text, re.S | re.I)
    filed = re.search(r"FILED AS OF DATE:\s*(\d{8})", text)
    acc = re.search(r"ACCESSION NUMBER:\s*(\S+)", text)
    if not (m and filed and acc):
        return []
    try:
        x = ET.fromstring(m[1])
    except ET.ParseError:
        return []
    if (x.findtext("documentType") or "").strip() != "4":
        return []
    v = lambda e, p: (e.findtext(p + "/value") if e.find(p + "/value") is not None else e.findtext(p)) if e is not None else None
    yes = lambda s: str(s or "").strip().lower() in ("1", "true")
    o = x.find("reportingOwner")
    r = o.find("reportingOwnerRelationship") if o is not None else None
    who = role(yes(r.findtext("isDirector")), yes(r.findtext("isOfficer")), yes(r.findtext("isTenPercentOwner")), r.findtext("officerTitle")) if r is not None else "Other"
    plan = x.findtext("aff10b5One")
    base = [acc[1], f"{filed[1][:4]}-{filed[1][4:6]}-{filed[1][6:]}", (x.findtext("issuer/issuerCik") or "").strip().lstrip("0"),
            o.findtext("reportingOwnerId/rptOwnerName") if o is not None else None, (o.findtext("reportingOwnerId/rptOwnerCik") or "").strip().lstrip("0") if o is not None else None, who]
    out = []
    for t in x.findall("nonDerivativeTable/nonDerivativeTransaction"):
        out.append(base + [day(v(t, "transactionDate")), (t.findtext("transactionCoding/transactionCode") or "").strip(), num(v(t, "transactionAmounts/transactionShares")),
                           num(v(t, "transactionAmounts/transactionPricePerShare")), (v(t, "transactionAmounts/transactionAcquiredDisposedCode") or "").strip(),
                           num(v(t, "postTransactionAmounts/sharesOwnedFollowingTransaction")), (v(t, "ownershipNature/directOrIndirectOwnership") or "D").strip() != "I",
                           yes(plan) if plan is not None and plan.strip() else None])
    return out


def trades():
    """Every stored trade, one per row (COLS), each filing once: the data sets first, then the forms fetched since."""
    import pandas as pd
    rows, seen = [], set()
    for p in datasets():
        got = from_dataset(p)
        rows += [r for r in got if r[0] not in seen]
        seen |= {r[0] for r in got}
    for z in recents():
        with zipfile.ZipFile(z) as f:
            for n in f.namelist():
                got = from_form(n, f.read(n).decode("utf-8", "replace"))
                if got and got[0][0] not in seen:
                    rows += got
                    seen.add(got[0][0])
    return pd.DataFrame(rows, columns=COLS)
