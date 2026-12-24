"""Short selling, from FINRA. Free, no key.

    fetch(months, days)   into raw/finra-short/<UTC time>/, as served:
        shrt<YYYYMMDD>.csv     short interest: the shares of each stock sold short and not yet bought back, as brokers reported them
                               for a settlement date (the 15th, or the business day before, and the last business day of each month),
                               with FINRA's average daily volume and days to cover. Out about a week after the date. Each date of the
                               last `months` months not stored yet.
        shvol.zip              short volume: each day's CNMSshvol<YYYYMMDD>.txt (shares sold short and all shares traded, each stock,
                               across the venues that report to FINRA), for each weekday of the last `days` days not stored yet
    interest(), volume()   the stored files, read
A day FINRA has no file for (a holiday, or not out yet) is tried again next time.
"""
import calendar
import datetime as dt
import io
import pathlib
import re
import tempfile
import time
import urllib.error
import urllib.request
import zipfile

import pandas as pd

import stockapp

DATASET = "finra-short"
INTEREST = "https://cdn.finra.org/equity/otcmarket/biweekly/shrt{d}.csv"
VOLUME = "https://cdn.finra.org/equity/regsho/daily/CNMSshvol{d}.txt"


def get(url: str) -> bytes | None:
    """The file, or None when FINRA has none (it answers 403 or 404)."""
    for tries in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):
                return None
            if tries == 2:
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if tries == 2:
                raise
        time.sleep(5 * (tries + 1))
    return None


def business(d: dt.date) -> bool:
    return d.weekday() < 5


def dates(today: dt.date, months: int) -> list[list[dt.date]]:
    """For each settlement of the last `months` months, the days it may fall on, likeliest first (a holiday moves it back)."""
    out = []
    y, m = today.year, today.month
    for _ in range(months):
        last = calendar.monthrange(y, m)[1]
        for anchor in (dt.date(y, m, last), dt.date(y, m, 15)):
            days = [anchor - dt.timedelta(days=i) for i in range(6)]
            days = [d for d in days if business(d) and d < today][:4]
            if days:
                out.append(days)
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return out


def files() -> list[pathlib.Path]:
    return sorted((stockapp.RAW / DATASET).glob("*/*"))


def held() -> tuple[set[str], set[str]]:
    """The settlement dates and the volume days stored, as YYYYMMDD."""
    si, sv = set(), set()
    for p in files():
        if m := re.fullmatch(r"shrt(\d{8})\.csv", p.name):
            si.add(m[1])
        elif p.name == "shvol.zip":
            with zipfile.ZipFile(p) as z:
                sv |= {m[1] for n in z.namelist() if (m := re.search(r"(\d{8})", n))}
    return si, sv


def fetch(months: int = 25, days: int = 400) -> pathlib.Path | None:
    captured, today, folder = stockapp.captured_now(), dt.date.today(), None
    si, sv = held()
    got = 0
    for options in dates(today, months):
        if any(f"{d:%Y%m%d}" in si for d in options):
            continue
        for d in options:
            if (b := get(INTEREST.format(d=f"{d:%Y%m%d}"))) and b.lstrip().lstrip(b'"').startswith(b"accountingYearMonthNumber"):
                folder = stockapp.store_bytes(b, f"shrt{d:%Y%m%d}.csv", DATASET, captured).parent
                got += 1
                break
    want = [today - dt.timedelta(days=i) for i in range(1, days + 1)]
    want = [d for d in want if business(d) and f"{d:%Y%m%d}" not in sv]
    with tempfile.TemporaryDirectory() as tmp:
        z_path, n = pathlib.Path(tmp) / "shvol.zip", 0
        with zipfile.ZipFile(z_path, "w", zipfile.ZIP_DEFLATED) as z:
            for d in want:
                name = f"CNMSshvol{d:%Y%m%d}.txt"
                if (b := get(VOLUME.format(d=f"{d:%Y%m%d}"))) and b.startswith(b"Date|Symbol|ShortVolume"):
                    z.writestr(name, b)
                    n += 1
        if n:
            folder = stockapp.ingest(z_path, DATASET, captured).parent
    print(f"{got} short interest dates and {n} days of short volume stored", flush=True)
    return folder


def key(t: str) -> str:
    """A ticker as both sides can match it: BRK.B, BRK-B and BRK/B are one."""
    return re.sub(r"[.\-/ ]", "", str(t).upper())


def interest() -> pd.DataFrame:
    """Every stored settlement: date, key, short (shares), adv (FINRA's average daily volume), cover (days to cover)."""
    parts = []
    for p in files():
        if re.fullmatch(r"shrt\d{8}\.csv", p.name):
            d = pd.read_csv(p, sep="|", dtype=str, keep_default_na=False)
            parts.append(pd.DataFrame({"date": pd.to_datetime(d.settlementDate, errors="coerce"), "key": d.symbolCode.map(key),
                                       "short": pd.to_numeric(d.currentShortPositionQuantity, errors="coerce"),
                                       "adv": pd.to_numeric(d.averageDailyVolumeQuantity, errors="coerce"),
                                       "cover": pd.to_numeric(d.daysToCoverQuantity, errors="coerce")}))
    if not parts:
        return pd.DataFrame(columns=["date", "key", "short", "adv", "cover"])
    out = pd.concat(parts).dropna(subset=["date", "short"])
    return out.drop_duplicates(["key", "date"], keep="last").sort_values(["key", "date"])


def volume() -> pd.DataFrame:
    """Every stored day: date, key, short (shares sold short), total (all shares traded), on FINRA's off-exchange reporting
    venues (its Trade Reporting Facilities, ADF and ORF). The consolidated file CNMS holds their combined volume."""
    parts = []
    for p in files():
        if p.name == "shvol.zip":
            with zipfile.ZipFile(p) as z:
                for n in z.namelist():
                    d = pd.read_csv(io.BytesIO(z.read(n)), sep="|", dtype={"Symbol": str}, keep_default_na=False)
                    d = d[d.Date.astype(str).str.fullmatch(r"\d{8}")]           # the last line is a count of records
                    parts.append(pd.DataFrame({"date": pd.to_datetime(d.Date.astype(str)), "key": d.Symbol.map(key),
                                               "short": pd.to_numeric(d.ShortVolume, errors="coerce"), "total": pd.to_numeric(d.TotalVolume, errors="coerce")}))
    if not parts:
        return pd.DataFrame(columns=["date", "key", "short", "total"])
    return pd.concat(parts).drop_duplicates(["key", "date"], keep="last").sort_values(["key", "date"])
