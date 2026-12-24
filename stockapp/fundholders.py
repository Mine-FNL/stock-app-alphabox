"""Which US mutual funds and ETFs hold each company, from the SEC's Form N-PORT files (stockapp/nport.py fetches them).

    funds(z)            each filing's fund name, series ID and report date, with amendments left out
    holdings(z, t)      one row per fund and site company it holds: value in dollars, shares when reported as shares
    summary(h, info, q) one company's fund holders: how many funds, total value, and the largest holders
    by_company(z, t)    all three together: ticker -> its "own" figures

A fund is named by its series name, or the registrant's name when the filing has no series name; the data set has no fund ticker.
Holdings are matched to companies on the site as stockapp/bonds.py does for bonds: the full CUSIP, then the issuer's six-character
CUSIP prefix, legal ID (LEI) and name. Only long stock positions (ASSET_CAT EC/EP, PAYOFF_PROFILE Long) are read; preferred stock
(EP) only matches a full CUSIP on a listed company, never the prefix, legal ID or name, so it can't be counted as common stock.
An amendment (NPORT-P/A) repeats the filing it corrects, so it is left out rather than counted twice. A series that filed more than
once in the quarter keeps its newest report.
"""
import pathlib
import re
import zipfile

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pcsv

from stockapp import bonds

TOP = 20
PLACE = {x * 9 for x in "0123456789NXZ"}
VALID_CUSIP = re.compile(r"[0-9A-Z]{9}")
HOLDING_COLS = ["ACCESSION_NUMBER", "ISSUER_NAME", "ISSUER_LEI", "ISSUER_CUSIP", "BALANCE", "UNIT",
                "CURRENCY_VALUE", "PAYOFF_PROFILE", "ASSET_CAT"]


def _members(z: pathlib.Path) -> dict[str, str]:
    """{table name in lower case: its path in the zip}; optional tables may be absent."""
    with zipfile.ZipFile(z) as f:
        out = {}
        for n in f.namelist():
            base = n.rsplit("/", 1)[-1]
            if base.lower().endswith(".tsv"):
                out[base[:-4].lower()] = n
        return out


def _header(z: pathlib.Path, member: str) -> list[str]:
    with zipfile.ZipFile(z) as f, f.open(member) as raw:
        line = raw.readline().decode("utf-8", "replace").lstrip("\ufeff").rstrip("\r\n")
    return line.split("\t") if line else []


def _project(b: pa.Table, cols: list[str]) -> pa.Table:
    """The requested columns, as text; a column the table doesn't have is null."""
    arrays = [b.column(c) if c in b.column_names else pa.nulls(b.num_rows, type=pa.string()) for c in cols]
    return pa.Table.from_arrays(arrays, names=cols)


def _batches(z: pathlib.Path, member: str, cols: list[str], keep=None):
    """Batches of one table's columns as text, a block at a time so memory stays small."""
    have = _header(z, member)
    use = [c for c in cols if c in have]
    if not use:
        return
    with zipfile.ZipFile(z) as f, f.open(member) as raw:
        r = pcsv.open_csv(raw, read_options=pcsv.ReadOptions(block_size=1 << 24), parse_options=pcsv.ParseOptions(delimiter="\t", quote_char=False),
                          convert_options=pcsv.ConvertOptions(include_columns=use, column_types={c: pa.string() for c in use}, strings_can_be_null=True, null_values=[""]))
        for b in r:
            t = _project(pa.Table.from_batches([b]), cols)
            if keep is not None:
                t = keep(t)
            if t.num_rows:
                yield t


def read(z: pathlib.Path, table: str, cols: list[str], keep=None) -> pa.Table | None:
    """One table as text; None when the zip doesn't have it, and an empty table when it has no rows."""
    members = _members(z)
    m = members.get(table.lower())
    if m is None:
        return None
    batches = list(_batches(z, m, cols, keep))
    if not batches:
        return pa.Table.from_arrays([pa.array([], type=pa.string()) for _ in cols], names=cols)
    return pa.concat_tables(batches)


def _iter(z: pathlib.Path, table: str, cols: list[str], keep=None):
    members = _members(z)
    m = members.get(table.lower())
    if m is None:
        return
    yield from _batches(z, m, cols, keep)


def _dates(s: pd.Series) -> pd.Series:
    s = s.fillna("").astype(str).str.strip()
    d = pd.to_datetime(s, format="%d-%b-%Y", errors="coerce")
    return d.fillna(pd.to_datetime(s, format="mixed", errors="coerce"))


def _text(s: pd.Series) -> pd.Series:
    return s.fillna("").astype(str).str.strip()


def funds(z: pathlib.Path) -> pd.DataFrame:
    """One row per fund filing to count: acc, fund (series name, else registrant name), series_id, month (report date).
    Amendments (NPORT-P/A) are left out, and a series with more than one filing keeps the newest report date."""
    sub = read(z, "SUBMISSION", ["ACCESSION_NUMBER", "REPORT_DATE", "FILING_DATE", "SUB_TYPE"])
    info = read(z, "FUND_REPORTED_INFO", ["ACCESSION_NUMBER", "SERIES_NAME", "SERIES_ID"])
    reg = read(z, "REGISTRANT", ["ACCESSION_NUMBER", "REGISTRANT_NAME"])
    if sub is None and info is None and reg is None:
        return pd.DataFrame(columns=["acc", "fund", "series_id", "month"])

    def prep(t):
        if t is None:
            return None
        d = t.to_pandas()
        d["acc"] = _text(d["ACCESSION_NUMBER"])
        return d[d.acc != ""].drop_duplicates("acc", keep="first")

    if sub is not None:
        s = prep(sub)
        s["sub_type"] = _text(s["SUB_TYPE"]).str.upper()
        s = s[~s.sub_type.str.endswith("/A")].copy()
        s["month"] = _dates(s["REPORT_DATE"])
        s["filing"] = _dates(s["FILING_DATE"])
        base = s[["acc", "month", "filing"]].drop_duplicates("acc", keep="last")
    elif info is not None:
        base = prep(info)[["acc"]].copy()
        base["month"], base["filing"] = pd.NaT, pd.NaT
    else:
        base = prep(reg)[["acc"]].copy()
        base["month"], base["filing"] = pd.NaT, pd.NaT
    if base is None or base.empty:
        return pd.DataFrame(columns=["acc", "fund", "series_id", "month"])

    inf = prep(info)
    out = base.merge(inf[["acc", "SERIES_NAME", "SERIES_ID"]], on="acc", how="left") if inf is not None else base.assign(SERIES_NAME=None, SERIES_ID=None)
    out["fund"] = _text(out["SERIES_NAME"])
    out["series_id"] = _text(out["SERIES_ID"]).replace("", np.nan)
    if reg is not None:
        rg = prep(reg)[["acc", "REGISTRANT_NAME"]]
        out = out.merge(rg, on="acc", how="left")
        missing = out["fund"] == ""
        out.loc[missing, "fund"] = _text(out.loc[missing, "REGISTRANT_NAME"])
    out["fund"] = out["fund"].replace("", np.nan)
    if out["series_id"].notna().any():
        with_id = out[out.series_id.notna()].sort_values(["month", "filing"], na_position="first", kind="stable").drop_duplicates("series_id", keep="last")
        out = pd.concat([with_id, out[out.series_id.isna()]], ignore_index=True)
    out = out.drop_duplicates("acc", keep="last")
    return out[["acc", "fund", "series_id", "month"]].reset_index(drop=True)


def _maps(t: pd.DataFrame):
    """The lookups from a listed company table (cik, ticker, name, cusips) to the site's tickers."""
    rows = t.copy()
    rows["cik"] = _text(rows["cik"])
    rows["ticker"] = _text(rows["ticker"])
    rows["name"] = rows["name"].fillna("").astype(str)
    rows["cusips"] = rows["cusips"].fillna("").astype(str)
    tick_names = list(dict.fromkeys(k for k in rows.ticker.tolist() if k))
    tick_id = {k: i for i, k in enumerate(tick_names)}
    exact, six_cik, six_ticker, cik_to_ticker = {}, {}, {}, {}
    names, clash = {}, set()
    for r in rows.itertuples():
        tick, cik = r.ticker, r.cik
        if not tick:
            continue
        if cik:
            cik_to_ticker.setdefault(cik, tick)
        c = bonds.core(r.name) if r.name else ()
        if c:
            if names.setdefault(c, tick) != tick:
                clash.add(c)
        for x in r.cusips.split():
            x = x.strip().upper()
            if len(x) == 9 and VALID_CUSIP.fullmatch(x) and x not in PLACE:
                exact.setdefault(x, tick)
                six = x[:6]
                if cik:
                    six_cik.setdefault(six, cik)
                six_ticker.setdefault(six, tick)
    names = {c: k for c, k in names.items() if c not in clash}
    return exact, six_cik, six_ticker, names, cik_to_ticker, tick_names, tick_id


def holdings(z: pathlib.Path, t: pd.DataFrame, info: pd.DataFrame | None = None) -> pd.DataFrame:
    """One row per fund and site company held, long stock only: acc, ticker, usd, shares (null unless every row is in shares), month."""
    empty = pd.DataFrame(columns=["acc", "ticker", "usd", "shares", "month"])
    if info is None:
        info = funds(z)
    exact, six_cik, six_ticker, names, cik_to_ticker, tick_names, tick_id = _maps(t)
    if not exact and not six_cik and not names:
        return empty
    if len(info):
        allowed = sorted(set(info.acc))
    else:
        members = _members(z)
        allowed = [] if any(t in members for t in ("submission", "fund_reported_info", "registrant")) else None
    acc_allowed = pa.array(allowed, type=pa.string()) if allowed is not None else None
    exact_arr = pa.array(sorted(exact), type=pa.string())
    six_arr = pa.array(sorted(six_ticker), type=pa.string())

    pieces, lei_parts, vote_parts = [], [], []
    acc_codes, acc_names = {}, []
    spelled = {}

    def name_hit(issuer: pd.Series) -> pd.Series:
        for x in pd.unique(issuer):
            if x not in spelled:
                spelled[x] = bonds.by_name(names, x) if x else None
        return issuer.map(spelled)

    def codes_for(acc: pd.Series) -> pd.Series:
        for x in pd.unique(acc):
            if x not in acc_codes:
                acc_codes[x] = len(acc_names)
                acc_names.append(x)
        return acc.map(acc_codes)

    def keep0(b: pa.Table) -> pa.Table:
        cat = pc.utf8_upper(pc.utf8_trim_whitespace(b.column("ASSET_CAT")))
        payoff = pc.utf8_upper(pc.utf8_trim_whitespace(b.column("PAYOFF_PROFILE")))
        k = pc.and_(pc.is_in(cat, value_set=pa.array(["EC", "EP"])), pc.equal(payoff, "LONG"))
        if acc_allowed is not None:
            k = pc.and_(k, pc.is_in(b.column("ACCESSION_NUMBER"), value_set=acc_allowed))
        return b.filter(pc.fill_null(k, False))

    def keep2(exact_a, six_a, lei_a, voted_a):
        def keep(b: pa.Table) -> pa.Table:
            cusip = pc.utf8_upper(pc.utf8_trim_whitespace(b.column("ISSUER_CUSIP")))
            six = pc.utf8_slice_codeunits(cusip, 0, 6)
            lei = pc.utf8_upper(pc.utf8_trim_whitespace(b.column("ISSUER_LEI")))
            k = pc.and_(pc.invert(pc.fill_null(pc.is_in(cusip, value_set=exact_a), False)),
                        pc.invert(pc.fill_null(pc.is_in(six, value_set=six_a), False)))
            maybe = None
            if lei_a is not None:
                maybe = pc.fill_null(pc.is_in(lei, value_set=lei_a), False)
            if voted_a is not None:
                v = pc.fill_null(pc.is_in(six, value_set=voted_a), False)
                maybe = v if maybe is None else pc.or_(maybe, v)
            if maybe is None:
                return b.slice(0, 0)
            return b.filter(pc.and_(k, pc.fill_null(maybe, False)))
        return keep

    def process(b: pa.Table, second: bool = False, lei_map=None, voted_map=None) -> None:
        d = b.to_pandas()
        if d.empty:
            return
        acc = _text(d["ACCESSION_NUMBER"])
        cusip = _text(d["ISSUER_CUSIP"]).str.upper()
        valid = cusip.str.fullmatch(r"[0-9A-Z]{9}") & ~cusip.isin(PLACE)
        cusip = cusip.where(valid, "")
        six = cusip.str[:6].where(valid)
        lei = _text(d["ISSUER_LEI"]).str.upper()
        issuer = _text(d["ISSUER_NAME"])
        cat = _text(d["ASSET_CAT"]).str.upper()
        common = cat == "EC"
        usd = pd.to_numeric(d["CURRENCY_VALUE"], errors="coerce")
        bal = pd.to_numeric(d["BALANCE"], errors="coerce")
        unit = _text(d["UNIT"]).str.upper()
        ns = (unit == "NS") & bal.notna()

        nh = name_hit(issuer)
        exact_hit = cusip.map(exact)
        six_hit = six.map(six_ticker) if six_ticker else pd.Series(np.nan, index=cusip.index)
        direct = exact_hit.fillna(six_hit.where(common)).fillna(nh.where(common))

        if not second:
            m = valid & six.isin(six_cik) & (lei.str.len() == 20)
            if m.any():
                e = pd.DataFrame({"lei": lei[m].to_numpy(), "cik": six[m].map(six_cik).to_numpy()})
                lei_parts.append(e.groupby(["lei", "cik"]).size().rename("n").reset_index())
            v = nh.notna() & six.notna()
            if v.any():
                e = pd.DataFrame({"six": six[v].to_numpy(), "ticker": nh[v].to_numpy()})
                vote_parts.append(e.groupby(["six", "ticker"]).size().rename("n").reset_index())
            match = direct
        else:
            fb = lei.map(lei_map) if lei_map else pd.Series(index=lei.index, dtype="object")
            if voted_map:
                fb = fb.fillna(six.map(voted_map))
            match = fb.where(common).where(direct.isna())

        m = match.notna() & usd.notna() & (usd >= 0) & acc.ne("")
        tick = match.where(m).map(tick_id)
        m &= tick.notna()
        if not m.any():
            return
        sub = pd.DataFrame({
            "acc": codes_for(acc[m]).astype("int32").to_numpy(),
            "ticker": tick[m].astype("int32").to_numpy(),
            "usd": usd[m].astype("float64").to_numpy(),
            "shares": bal[m].where(ns[m], 0.0).fillna(0.0).astype("float64").to_numpy(),
            "ns": ns[m].astype("int8").to_numpy(),
        })
        pieces.append(sub)

    for b in _iter(z, "FUND_REPORTED_HOLDING", HOLDING_COLS, keep0):
        process(b, False)

    lei_map = {}
    if lei_parts:
        n = pd.concat(lei_parts, ignore_index=True).groupby(["lei", "cik"], as_index=False)["n"].sum()
        n = n[n.n >= .8 * n.groupby("lei").n.transform("sum")]
        lei_map = {lei: cik_to_ticker[cik] for lei, cik in zip(n.lei, n.cik) if cik in cik_to_ticker}
    voted = {}
    if vote_parts:
        v = pd.concat(vote_parts, ignore_index=True).groupby(["six", "ticker"], as_index=False)["n"].sum()
        v = v.sort_values("n", kind="stable").drop_duplicates("six", keep="last")
        voted = dict(zip(v.six, v.ticker))
    lei_use = {k: v for k, v in lei_map.items() if k}
    voted_use = {k: v for k, v in voted.items() if k not in six_ticker}
    if lei_use or voted_use:
        lei_a = pa.array(sorted(lei_use), type=pa.string()) if lei_use else None
        voted_a = pa.array(sorted(voted_use), type=pa.string()) if voted_use else None
        only_fallback = keep2(exact_arr, six_arr, lei_a, voted_a)
        for b in _iter(z, "FUND_REPORTED_HOLDING", HOLDING_COLS, lambda b: only_fallback(keep0(b))):
            process(b, True, lei_use, voted_use)

    if not pieces:
        return empty
    d = pd.concat(pieces, ignore_index=True)
    g = d.groupby(["acc", "ticker"], as_index=False).agg(usd=("usd", "sum"), shares=("shares", "sum"), n=("usd", "size"), ns=("ns", "sum"))
    g["shares"] = g["shares"].where(g["ns"] == g["n"])
    inv_acc = dict(enumerate(acc_names))
    inv_tick = dict(enumerate(tick_names))
    g["acc"] = g.acc.map(inv_acc)
    g["ticker"] = g.ticker.map(inv_tick)
    if len(info):
        month = info.drop_duplicates("acc").set_index("acc")["month"]
        g["month"] = g.acc.map(month)
    else:
        g["month"] = pd.NaT
    return g[["acc", "ticker", "usd", "shares", "month"]].reset_index(drop=True)


def quarter(z: pathlib.Path) -> str | None:
    """The data set's quarter, from its file name (2026q3_nport.zip -> 2026 Q3)."""
    m = re.search(r"(\d{4})q([1-4])", pathlib.Path(z).name, re.I)
    return f"{m[1]} Q{m[2]}" if m else None


def summary(h: pd.DataFrame, info: pd.DataFrame, q: str | None = None) -> dict[str, dict]:
    """ticker -> {"q", "date", "funds", "value", "top"}: the funds holding it, total reported value, and the TOP largest
    holders as [name, value, shares or None]. A company no fund reports holding is left out."""
    out = {}
    if h is None or h.empty:
        return out
    names = info.drop_duplicates("acc").set_index("acc")["fund"] if info is not None and len(info) else pd.Series(dtype="object")
    h = h.copy()
    h["name"] = h.acc.map(names)
    h["name"] = h["name"].where(h["name"].notna() & (h["name"].astype(str).str.strip() != ""), h.acc)
    h["name"] = h["name"].fillna(h.acc).astype(str)
    h["shares"] = pd.to_numeric(h["shares"], errors="coerce")
    h["usd"] = pd.to_numeric(h["usd"], errors="coerce")
    h = h.dropna(subset=["usd"])
    for ticker, g in h.groupby("ticker", sort=False):
        if g.acc.duplicated().any():
            g = g.groupby("acc", as_index=False).agg(usd=("usd", "sum"), shares=("shares", lambda s: s.sum() if s.notna().all() else np.nan),
                                                     month=("month", "max"), name=("name", "first"))
        value = float(g.usd.sum())
        dates = pd.to_datetime(g["month"], errors="coerce").dropna() if "month" in g else pd.Series(dtype="datetime64[ns]")
        top = g.sort_values(["usd", "name"], ascending=[False, True], kind="stable").head(TOP)
        rows = []
        for r in top.itertuples():
            sh = getattr(r, "shares", None)
            rows.append([str(r.name), float(r.usd), None if sh is None or pd.isna(sh) else float(sh)])
        out[str(ticker)] = {"q": q, "date": f"{dates.max():%Y-%m-%d}" if len(dates) else None, "funds": int(g.acc.nunique()), "value": value, "top": rows}
    return out


def by_company(z: pathlib.Path, t: pd.DataFrame) -> dict[str, dict]:
    """ticker -> its "own" figures, from one quarter's zip."""
    info = funds(z)
    return summary(holdings(z, t, info), info, quarter(z))
