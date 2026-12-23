"""The SEC's Form N-PORT data sets: every bond US funds report holding, with its issuer, coupon, maturity and value. Free, quarterly.

    fetch()     the newest quarter's zip and the SEC's description of its tables, into raw/sec-nport/<UTC time>/, as served

The SEC refuses automated requests that don't give a contact, so this needs SEC_CONTACT (an email address) in the environment. It goes
to sec.gov in the User-Agent and nowhere else: it is never stored, logged or printed.
"""
import os
import pathlib
import re
import shutil
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

import stockapp

PAGE = "https://www.sec.gov/data-research/sec-markets-data/form-n-port-data-sets"
README = "https://www.sec.gov/files/nport_readme.pdf"
DATASET = "sec-nport"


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
        time.sleep(.5)                         # the SEC allows ten requests a second
        return to

    captured = stockapp.captured_now()
    with tempfile.TemporaryDirectory() as tmp:
        tmp = pathlib.Path(tmp)
        url = newest(get(PAGE, tmp / "page.html").read_text(errors="replace"))
        z = get(url, tmp / url.rsplit("/", 1)[1])
        with z.open("rb") as f:
            if f.read(2) != b"PK":
                raise stockapp.Empty(f"{z.name}: not a zip")
        stockapp.ingest(get(README, tmp / "nport_readme.pdf"), DATASET, captured)
        return stockapp.ingest(z, DATASET, captured).parent
