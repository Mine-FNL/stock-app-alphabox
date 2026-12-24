"""Institutional holdings: Form 13F, the quarterly reports of managers who run over $100 million in US-listed shares. Free, from the SEC.

    fetch()             into raw/sec-13f/<UTC time>/, as served: the newest two 13F data set zips linked on the SEC page that are not
                        stored yet (about 100 MB each), so the build has the latest quarter and the one before.
    zips()              the newest two stored data sets, oldest first
    summaries(cusips)   per ticker, from those two data sets and a CUSIP -> ticker map: {date, value, filers, prev, prev_value,
                        prev_filers, top}. top: the 20 largest filers as [name, value, shares, shares in the previous quarter or None].
                        value is in dollars; filers counts distinct managers.

Each data set zip holds SUBMISSION, COVERPAGE and INFOTABLE (and optional OTHERMANAGER, SIGNATURE, SUMMARYPAGE and OTHERMANAGER2)
tab-separated files. Only long share positions count: SSHPRNAMTTYPE SH and no PUTCALL. Principal amounts (bonds) and options are left
out. For each manager and report period, the latest original or restatement counts, plus any later amendment that adds new holdings.
INFOTABLE is streamed in PyArrow blocks and filtered to the site's CUSIPs and the two periods before it becomes a DataFrame, so a
multi-million-row table stays out of memory. Values are dollars since January 2023 (thousands before).

The SEC refuses automated requests without a contact, so this needs SEC_CONTACT (an email address); it goes to the SEC only
(stockapp.nport.contact). Requests stay polite (a fifth of a second between them).
"""
import datetime as dt
import pathlib
import re
import shutil
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pcsv

import stockapp
from stockapp.nport import contact

DATASET = "sec-13f"
PAGE = "https://www.sec.gov/data-research/sec-markets-data/form-13f-data-sets"
KEEP = 2
MONTH = {"JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6, "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12}
SUB = ["ACCESSION_NUMBER", "FILING_DATE", "SUBMISSIONTYPE", "CIK", "PERIODOFREPORT"]
COVER = ["ACCESSION_NUMBER", "ISAMENDMENT", "AMENDMENTNO", "AMENDMENTTYPE", "FILINGMANAGER_NAME", "REPORTTYPE"]
INFO = ["ACCESSION_NUMBER", "CUSIP", "VALUE", "SSHPRNAMT", "SSHPRNAMTTYPE", "PUTCALL"]


def start(name: str) -> dt.date:
    """The first day of a data set's period from its file name: 2026q3_form13f.zip or 01sep2026-30nov2026_form13f.zip."""
    s = pathlib.PurePath(name).name
    if m := re.match(r"(\d{4})q([1-4])_", s, re.I):
        return dt.date(int(m[1]), (int(m[2]) - 1) * 3 + 1, 1)
    if (m := re.match(r"(\d{2})([a-z]{3})(\d{4})-", s, re.I)) and m[2].upper() in MONTH:
        return dt.date(int(m[3]), MONTH[m[2].upper()], int(m[1]))
    return dt.date.min


def linked(page: str) -> dict[str, str]:
    """{filename: url} for each Form 13F data set linked on the SEC's page."""
    return {m[2]: urllib.parse.urljoin(PAGE, m[1]) for m in re.finditer(r'href="([^"]*?([^"/]+_form13f\.zip))"', page, re.I)}


def newest(links: dict[str, str], n: int = KEEP) -> list[str]:
    """The newest n data set file names, newest first."""
    return sorted(links, key=lambda x: (start(x), x), reverse=True)[:n]


def datasets() -> list[pathlib.Path]:
    """Each stored data set, oldest first; the newest copy of a name wins."""
    best: dict[str, pathlib.Path] = {}
    for p in sorted((stockapp.RAW / DATASET).glob("*/*_form13f.zip")):
        best[p.name] = p
    return [best[k] for k in sorted(best, key=lambda x: (start(x), x))]


def zips() -> list[pathlib.Path]:
    """The newest two stored data sets, oldest first."""
    return datasets()[-KEEP:]


def fetch() -> pathlib.Path | None:
    head = {"User-Agent": f"stock-app {contact()}"}

    def get(url: str, to: pathlib.Path) -> pathlib.Path:
        if urllib.parse.urlsplit(url).hostname != "www.sec.gov":
            raise ValueError(f"{url} is not on www.sec.gov")          # the contact goes to the SEC only
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=head), timeout=120) as r, to.open("wb") as f:
                shutil.copyfileobj(r, f, 1 << 20)
        except urllib.error.HTTPError as e:
            raise SystemExit(f"{url}: the SEC answered {e.code}") from None
        time.sleep(.2)
        return to

    captured, folder = stockapp.captured_now(), None
    with tempfile.TemporaryDirectory() as tmp:
        tmp = pathlib.Path(tmp)
        links = linked(get(PAGE, tmp / "page.html").read_text(errors="replace"))
        if not links:
            print(f"no 13F data sets linked on {PAGE}", flush=True)
            return None
        stored = {p.name for p in (stockapp.RAW / DATASET).glob("*/*_form13f.zip")}
        for name in (x for x in newest(links) if x not in stored):
            z = get(links[name], tmp / name)
            with z.open("rb") as f:
                if f.read(2) != b"PK":
                    raise stockapp.Empty(f"{name}: not a zip")
            folder = stockapp.ingest(z, DATASET, captured).parent
            print(f"{name} stored ({z.stat().st_size / 1e6:.0f} MB)", flush=True)
        if folder is None:
            print("13F data sets are stored already", flush=True)
    return folder


# ---- reading the stored zips

def _names(zf: zipfile.ZipFile) -> dict[str, str]:
    return {pathlib.PurePath(n).name.upper(): n for n in zf.namelist()}


def _header(zf: zipfile.ZipFile, name: str) -> list[str]:
    with zf.open(name) as f:
        line = f.readline()
    return [x.strip() for x in line.decode("utf-8", "replace").rstrip("\r\n").split("\t")]


def _small(zf: zipfile.ZipFile, names: dict[str, str], table: str, cols: list[str]) -> pd.DataFrame:
    """One small table as text, with only the columns asked for; missing tables and columns become None."""
    if table not in names:
        return pd.DataFrame({c: pd.Series(dtype=object) for c in cols})
    raw = _header(zf, names[table])
    maps = {c.upper(): c for c in raw}
    want = [maps[c] for c in cols if c in maps]
    if not want:
        return pd.DataFrame({c: pd.Series(dtype=object) for c in cols})
    with zf.open(names[table]) as f:
        r = pcsv.open_csv(f, read_options=pcsv.ReadOptions(block_size=1 << 24), parse_options=pcsv.ParseOptions(delimiter="\t", quote_char=False),
                          convert_options=pcsv.ConvertOptions(include_columns=want, column_types={c: pa.string() for c in want}, strings_can_be_null=True, null_values=[""]))
        batches = [b for b in r]
    d = pa.Table.from_batches(batches).to_pandas() if batches else pd.DataFrame(columns=want)
    d.columns = [c.upper() for c in d.columns]
    for c in cols:
        if c not in d:
            d[c] = None
    return d[cols]


def _blocks(zf: zipfile.ZipFile, name: str, cols: list[str], block_size: int = 1 << 24):
    """The rows of a big table in PyArrow blocks, as text, with only the columns that exist and names in upper case."""
    raw = _header(zf, name)
    maps = {c.upper(): c for c in raw}
    want = [maps[c] for c in cols if c in maps]
    if not want:
        return
    with zf.open(name) as f:
        r = pcsv.open_csv(f, read_options=pcsv.ReadOptions(block_size=block_size), parse_options=pcsv.ParseOptions(delimiter="\t", quote_char=False),
                          convert_options=pcsv.ConvertOptions(include_columns=want, column_types={c: pa.string() for c in want}, strings_can_be_null=True, null_values=[""]))
        for b in r:
            yield b.rename_columns([c.upper() for c in b.schema.names])


def _day(x) -> str | None:
    if x is None or (not isinstance(x, str) and pd.isna(x)):
        return None
    s = str(x).strip()
    if m := re.fullmatch(r"(\d{1,2})-([A-Za-z]{3})-(\d{4})", s[:11]):
        if m[2].upper() in MONTH:
            return f"{m[3]}-{MONTH[m[2].upper()]:02d}-{int(m[1]):02d}"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s[:10]):
        return s[:10]
    return None


def _filings(paths: list[pathlib.Path]) -> pd.DataFrame:
    """Selected filings: each manager's original or latest restatement for a period, plus any later new-holdings amendments.
    Columns: accession, cik, period, filed, name, is_new."""
    parts = []
    for p in paths:
        with zipfile.ZipFile(p) as zf:
            names = _names(zf)
            sub, cover = _small(zf, names, "SUBMISSION.TSV", SUB), _small(zf, names, "COVERPAGE.TSV", COVER)
        if sub.empty:
            continue
        sub = sub.copy()
        sub["ACCESSION_NUMBER"] = sub.ACCESSION_NUMBER.fillna("").astype(str).str.strip()
        sub = sub[sub.ACCESSION_NUMBER != ""]
        sub["cik"] = sub.CIK.fillna("").astype(str).str.strip().str.lstrip("0")
        sub["filed"] = sub.FILING_DATE.map(_day)
        sub["period"] = sub.PERIODOFREPORT.map(_day)
        sub["type"] = sub.SUBMISSIONTYPE.fillna("").astype(str).str.strip().str.upper()
        cover = cover.drop_duplicates("ACCESSION_NUMBER").copy()
        cover["ACCESSION_NUMBER"] = cover.ACCESSION_NUMBER.fillna("").astype(str).str.strip()
        parts.append(sub.merge(cover, on="ACCESSION_NUMBER", how="left"))
    if not parts:
        return pd.DataFrame(columns=["accession", "cik", "period", "filed", "name", "is_new"])
    f = pd.concat(parts, ignore_index=True)
    f = f[f.type.str.startswith("13F-HR") & f.cik.ne("") & f.period.notna() & f.filed.notna()].copy()
    f = f.sort_values(["filed", "ACCESSION_NUMBER"], kind="stable").drop_duplicates("ACCESSION_NUMBER", keep="last")
    nm = f.FILINGMANAGER_NAME if "FILINGMANAGER_NAME" in f else pd.Series([None] * len(f), index=f.index)
    f["name"] = [re.sub(r"\s+", " ", str(x)).strip() if pd.notna(x) and str(x).strip() else None for x in nm]
    f["name"] = f.name.where(f.name.notna(), "CIK " + f.cik)
    atype = f.AMENDMENTTYPE if "AMENDMENTTYPE" in f else pd.Series([None] * len(f), index=f.index)
    atype = atype.fillna("").astype(str).str.upper()
    f["is_new"] = f.type.str.endswith("/A") & atype.str.contains("NEW", regex=False)
    f["amendno"] = pd.to_numeric(f.AMENDMENTNO, errors="coerce").fillna(0) if "AMENDMENTNO" in f else 0
    done = []
    for _, g in f.sort_values(["cik", "period", "filed", "amendno", "ACCESSION_NUMBER"], kind="stable").groupby(["cik", "period"], sort=False):
        keep = None
        for r in g.itertuples(index=False):
            row = {"accession": r.ACCESSION_NUMBER, "cik": r.cik, "period": r.period, "filed": r.filed, "name": r.name, "is_new": bool(r.is_new)}
            keep = (keep or []) + [row] if r.is_new else [row]
        done += keep or []
    return pd.DataFrame(done, columns=["accession", "cik", "period", "filed", "name", "is_new"])


def _periods(sel: pd.DataFrame) -> tuple[str | None, str | None]:
    """The latest report period, and the one before it when it has at least half as many filers (so a few late leftovers don't
    masquerade as the prior quarter)."""
    if sel.empty:
        return None, None
    counts = sel.groupby("period").cik.nunique()
    target = max(counts.index)
    earlier = [p for p in counts.index if p < target and counts[p] >= .5 * counts[target]]
    return target, (max(earlier) if earlier else None)


def _aggregate(paths: list[pathlib.Path], sel: pd.DataFrame, target: str, prev: str | None, cusip_tid: dict[str, int], cid_of: dict[str, int]) -> pd.DataFrame:
    """One row per (period flag, manager id, ticker id): reported value and shares, summed and filtered. Reads INFOTABLE in blocks,
    groups each block before keeping it, and stores ids as small integers so even millions of matched rows stay compact."""
    meta = {r.accession: (r.period, 1 if r.period == target else 0, cid_of[r.cik]) for r in sel.itertuples() if r.period in (target, prev)}
    if not meta or not cusip_tid or not paths:
        return pd.DataFrame(columns=["cur", "cid", "tid", "value", "shares"])
    accessions = pa.array(list(meta))
    cusip_set = pa.array(list(cusip_tid))
    amap_period = {a: v[0] for a, v in meta.items()}
    amap_cur = {a: v[1] for a, v in meta.items()}
    amap_cid = {a: v[2] for a, v in meta.items()}
    parts = []
    for p in paths:
        with zipfile.ZipFile(p) as zf:
            names = _names(zf)
            if "INFOTABLE.TSV" not in names:
                continue
            head = {c.upper() for c in _header(zf, names["INFOTABLE.TSV"])}
            if not {"ACCESSION_NUMBER", "CUSIP", "VALUE", "SSHPRNAMT"} <= head:
                continue
            for b in _blocks(zf, names["INFOTABLE.TSV"], INFO):
                cols = b.schema.names
                acc = pc.fill_null(pc.is_in(b.column("ACCESSION_NUMBER"), value_set=accessions), False)
                cus = pc.fill_null(pc.utf8_upper(pc.utf8_trim_whitespace(b.column("CUSIP"))), "")
                mask = pc.and_(acc, pc.fill_null(pc.is_in(cus, value_set=cusip_set), False))
                if "SSHPRNAMTTYPE" in cols:
                    sh = pc.fill_null(pc.equal(pc.utf8_upper(pc.utf8_trim_whitespace(b.column("SSHPRNAMTTYPE"))), "SH"), False)
                    mask = pc.and_(mask, sh)
                if "PUTCALL" in cols:
                    put = b.column("PUTCALL")
                    no_put = pc.or_(pc.is_null(put), pc.fill_null(pc.equal(pc.utf8_trim_whitespace(put), ""), False))
                    mask = pc.and_(mask, no_put)
                out = b.filter(mask)
                if not len(out):
                    continue
                d = pa.Table.from_batches([out]).to_pandas()
                d["CUSIP"] = d.CUSIP.fillna("").astype(str).str.strip().str.upper()
                d["tid"] = d.CUSIP.map(cusip_tid)
                d["value"] = pd.to_numeric(d.VALUE, errors="coerce")
                d["shares"] = pd.to_numeric(d.SSHPRNAMT, errors="coerce")
                d = d.dropna(subset=["tid", "value", "shares"])
                d = d[(d.value > 0) & (d.shares > 0)].copy()
                if d.empty:
                    continue
                d["period"] = d.ACCESSION_NUMBER.map(amap_period)
                d["cur"] = d.ACCESSION_NUMBER.map(amap_cur)
                d["cid"] = d.ACCESSION_NUMBER.map(amap_cid)
                d = d.dropna(subset=["period", "cur", "cid"])
                if d.empty:
                    continue
                d.loc[d.period < "2023-01-03", "value"] *= 1000          # before January 2023, market value was in thousands
                g = d.groupby(["cur", "cid", "tid"], as_index=False)[["value", "shares"]].sum()
                parts.append(g.astype({"cur": "int8", "cid": "int32", "tid": "int32", "value": "float64", "shares": "float64"}))
    if not parts:
        return pd.DataFrame(columns=["cur", "cid", "tid", "value", "shares"])
    return pd.concat(parts, ignore_index=True).groupby(["cur", "cid", "tid"], as_index=False)[["value", "shares"]].sum()


def five(v):
    return None if v is None or not np.isfinite(v) else float(f"{v:.5g}")


def summarize(paths: list[pathlib.Path], cusips: dict[str, str]) -> dict[str, dict]:
    """Each matched ticker's institutional summary from the stored data sets and a CUSIP -> ticker map."""
    paths = list(paths)
    if not paths or not cusips:
        return {}
    sel = _filings(paths)
    target, prev = _periods(sel)
    if not target:
        return {}
    tickers = sorted(set(cusips.values()))
    tid_of = {t: i for i, t in enumerate(tickers)}
    cusip_tid = {c: tid_of[t] for c, t in cusips.items() if t in tid_of}
    in_periods = sel[sel.period.isin([p for p in (target, prev) if p])]
    ciks = sorted(in_periods.cik.unique())
    cid_of = {c: i for i, c in enumerate(ciks)}
    agg = _aggregate(paths, sel, target, prev, cusip_tid, cid_of)
    cur = agg[agg.cur == 1]
    if cur.empty:
        return {}
    prev_df = agg[agg.cur == 0] if prev else agg.iloc[0:0]
    totals = cur.groupby("tid", as_index=False).agg(value=("value", "sum"), filers=("cid", "nunique"))
    prev_totals = prev_df.groupby("tid", as_index=False).agg(value=("value", "sum"), filers=("cid", "nunique")) if len(prev_df) else pd.DataFrame(columns=["tid", "value", "filers"])
    top = cur.sort_values(["tid", "value", "shares", "cid"], ascending=[True, False, False, True], kind="stable").groupby("tid", sort=False).head(20)
    by_tid = {t: g for t, g in top.groupby("tid", sort=False)}
    names = {(1 if r.period == target else 0, cid_of[r.cik]): r.name for r in in_periods.itertuples()}
    prev_shares = prev_df.set_index(["tid", "cid"]).shares.to_dict() if len(prev_df) else {}
    prev_t = {r.tid: r for r in prev_totals.itertuples(index=False)}
    out = {}
    for r in totals.itertuples(index=False):
        rows = []
        for x in by_tid.get(r.tid, pd.DataFrame()).itertuples(index=False):
            ps = prev_shares.get((r.tid, x.cid)) if prev else None
            rows.append([names.get((1, x.cid), f"CIK {ciks[x.cid]}"), five(x.value), five(x.shares), five(ps) if ps is not None else None])
        d = {"date": target, "value": five(r.value), "filers": int(r.filers), "prev": prev, "prev_value": None, "prev_filers": None, "top": rows}
        if prev and r.tid in prev_t:
            d["prev_value"], d["prev_filers"] = five(prev_t[r.tid].value), int(prev_t[r.tid].filers)
        out[tickers[r.tid]] = d
    return out


def summaries(cusips: dict[str, str]) -> dict[str, dict]:
    """Each matched ticker's institutional summary from the newest two stored data sets."""
    return summarize(zips(), cusips)
