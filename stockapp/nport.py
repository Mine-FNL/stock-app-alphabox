"""The SEC's Form N-PORT data sets: every bond US funds report holding, with its issuer, coupon, maturity and value. Free, quarterly.

    fetch()     into raw/sec-nport/<UTC time>/, as served: the newest quarter's zip and the SEC's description of its tables; the SEC's
                index of all filings by form for two years (form-<year>q<n>.gz); and term-sheets.zip, the last year's bond pricing term
                sheets (Form FWP) of the companies in the app, since fund holdings run months late. Banks' term sheets are left out:
                they file thousands, nearly all for structured notes.

The SEC refuses automated requests that don't give a contact, so this needs SEC_CONTACT (an email address) in the environment. It goes
to sec.gov in the User-Agent and nowhere else: it is never stored, logged or printed.
"""
import datetime as dt
import gzip
import os
import pathlib
import re
import shutil
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

import pandas as pd

import stockapp

PAGE = "https://www.sec.gov/data-research/sec-markets-data/form-n-port-data-sets"
README = "https://www.sec.gov/files/nport_readme.pdf"
DATASET = "sec-nport"
ARCHIVE = "https://www.sec.gov/Archives/"
INDEXES, SHEETS = 8, 4          # quarters of the filing index, and of term sheets


def contact() -> str:
    c = os.environ.get("SEC_CONTACT", "").strip()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", c):
        raise SystemExit("The SEC needs a contact address with every request. Set SEC_CONTACT to an email address for this command.")
    return c


def newest(page: str) -> str:
    """The newest quarter's zip linked on the SEC's page: names carry the quarter, such as 2026q3_nport.zip."""
    links = {m[2]: m[1] for m in re.finditer(r'href="([^"]*?(\d{4}q[1-4])_nport[^"/]*\.zip)"', page, re.I)}
    if not links:
        raise stockapp.Empty(f"no N-PORT zips linked on {PAGE}")
    return urllib.parse.urljoin(PAGE, links[max(links)])


def quarters(today: dt.date, n: int) -> list[tuple[int, int]]:
    """The last n calendar quarters as (year, quarter), newest first."""
    k = today.year * 4 + (today.month - 1) // 3
    return [((k - i) // 4, (k - i) % 4 + 1) for i in range(n)]


def listing(index: str) -> list[tuple[str, str, str, str]]:
    """The rows of an EDGAR form index: (form, company number, date filed, path). Columns are padded; names may hold spaces."""
    return [(m[1], m[2], m[3], m[4]) for m in re.finditer(r"^(\S.*?)\s{2,}.*?\s(\d{1,10})\s+(\d{4}-\d\d-\d\d)\s+(edgar/\S+)\s*$", index, re.M)]


def issuers() -> set[str]:
    """SEC numbers of the listed companies whose term sheets are worth having: everything but banks, insurers and funds."""
    t = pd.read_parquet(stockapp.DERIVED / "stock-lookup/tickers.parquet", columns=["table", "isdelisted", "sector", "secfilings"])
    t = t[(t.table == "stocks") & (t.isdelisted == "N") & (t.sector != "Financial Services")]
    return set(t.secfilings.dropna().str.extract(r"CIK=0*(\d+)")[0].dropna())


def fetch() -> pathlib.Path:
    head = {"User-Agent": f"stock-app {contact()}"}

    def get(url: str, to: pathlib.Path) -> pathlib.Path:
        if urllib.parse.urlsplit(url).hostname != "www.sec.gov":
            raise ValueError(f"{url} is not on www.sec.gov")          # the contact goes to the SEC only
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=head), timeout=120) as r, to.open("wb") as f:
                shutil.copyfileobj(r, f, 1 << 20)
        except urllib.error.HTTPError as e:
            raise SystemExit(f"{url}: the SEC answered {e.code}") from None
        time.sleep(.2)                         # well under the ten requests a second the SEC allows
        return to

    captured = stockapp.captured_now()
    with tempfile.TemporaryDirectory() as tmp:
        tmp = pathlib.Path(tmp)
        url = newest(get(PAGE, tmp / "page.html").read_text(errors="replace"))
        z = get(url, tmp / url.rsplit("/", 1)[1])
        with z.open("rb") as f:
            if f.read(2) != b"PK":
                raise stockapp.Empty(f"{z.name}: not a zip")
        folder = stockapp.ingest(z, DATASET, captured).parent
        stockapp.ingest(get(README, tmp / "nport_readme.pdf"), DATASET, captured)
        print(f"{z.name} stored; now the filing index and term sheets", flush=True)
        want, wanted, missed = issuers(), [], []
        for i, (y, q) in enumerate(quarters(dt.date.today(), INDEXES)):
            g = get(f"{ARCHIVE}edgar/full-index/{y}/QTR{q}/form.gz", tmp / f"form-{y}q{q}.gz")
            stockapp.ingest(g, DATASET, captured)
            if i < SHEETS:
                wanted += [x for x in listing(gzip.decompress(g.read_bytes()).decode("latin-1")) if x[0] == "FWP" and x[1] in want]
        paths = sorted({x[3] for x in wanted})
        print(f"{len(paths)} term sheets", flush=True)
        with zipfile.ZipFile(tmp / "term-sheets.zip", "w", zipfile.ZIP_DEFLATED) as out:
            for n, path in enumerate(paths, 1):
                try:
                    out.write(get(ARCHIVE + path, tmp / "sheet.txt"), path)
                except (SystemExit, OSError) as e:             # keep the ones already here; give up if the SEC keeps refusing
                    missed.append(path)
                    print(f"  missed one: {e}", flush=True)
                    if len(missed) >= 5:
                        break
                if n % 200 == 0:
                    print(f"  {n}", flush=True)
        stockapp.ingest(tmp / "term-sheets.zip", DATASET, captured)
        return folder
