"""Which US mutual funds and ETFs hold each company, from the SEC's Form N-PORT files (stockapp/nport.py fetches them).

    funds(z)            each fund's latest filing: accession, name, series ID and report date
    holdings(z, t)      one row per fund and site company it holds: value in dollars, shares when reported as shares
    summary(h, info, q) one company's fund holders: how many funds, total value, concentration and largest holders
    by_company(z, t)    all three together: ticker -> its "own" figures

A fund is named by its series name, or the registrant's name when the filing has no series name (the data set uses "", "N/A" and
"None" for missing names); the data set has no fund ticker. A series name that appears for more than one fund is shown with its
registrant, "Registrant — Series". The raw accession is used only when no name is available at all.
Holdings are matched to companies on the site as stockapp/bonds.py does for bonds: the full CUSIP, then the issuer's six-character
CUSIP prefix, legal ID (LEI) and name. Only long stock positions (ASSET_CAT EC/EP, PAYOFF_PROFILE Long) are read; preferred stock
(EP) only matches a full CUSIP on a listed company, never the prefix, legal ID or name, so it can't be counted as common stock.

The data set includes amendments (SUB_TYPE NPORT-P/A). Each accession is one series' filing; an amendment is the full corrected
filing, so the latest filing for a series wins, preferring an amendment over the original when both carry the same report date.
A series whose only filing is an amendment is kept, and a series with several report dates keeps the newest report date. Filings
without a SERIES_ID (standalone funds) are grouped by registrant and fund name, or by accession when neither is available.
"""
import pathlib
import re
import warnings
import zipfile

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pcsv

import stockapp
from stockapp import bonds

TOP = 20
PLACE = {x * 9 for x in "0123456789NXZ"}
VALID_CUSIP = re.compile(r"[0-9A-Z]{9}")
HOLDING_COLS = ["ACCESSION_NUMBER", "ISSUER_NAME", "ISSUER_LEI", "ISSUER_CUSIP", "BALANCE", "UNIT",
                "CURRENCY_VALUE", "PAYOFF_PROFILE", "ASSET_CAT"]
HOLDING_REQUIRED = ["ACCESSION_NUMBER", "CURRENCY_VALUE", "PAYOFF_PROFILE", "ASSET_CAT"]
BAD_NAMES = {"", "N/A", "NA", "NONE", "NULL", "NAN", "<NA>", "-", "--"}


def _warn(warn, message: str) -> None:
    """Pass a problem to the caller's warning function, or Python's warnings when called on its own."""
    if warn is not None:
        warn(message)
    else:
        warnings.warn(message, RuntimeWarning, stacklevel=3)


def _members(z: pathlib.Path) -> dict[str, str]:
    """{table name in lower case: its path in the zip}; optional tables may be absent."""
    with zipfile.ZipFile(z) as f:
        out = {}
        for n in f.namelist():
            base = n.rsplit("/", 1)[-1]
            if base.lower().endswith(".tsv"):
                out.setdefault(base[:-4].lower(), n)
        return out


def _batches(z: pathlib.Path, member: str, cols: list[str], keep=None, required: list[str] | None = None, warn=None, table: str = ""):
    """Batches of one table's columns as text, a block at a time so memory stays small.

    Matching headers ignores case. Required columns missing raise stockapp.Empty so a damaged table is not silently read as
    empty. Rows with the wrong number of fields are skipped and reported once.
    """
    table = table or member
    skipped: list[object] = []

    def bad(row):
        skipped.append(row)
        return "skip"

    with zipfile.ZipFile(z) as f:
        with f.open(member) as raw:
            line = raw.readline().decode("utf-8-sig", "replace").rstrip("\r\n")
        header = [c.strip() for c in line.split("\t")] if line else []
        lookup = {}
        for h in header:
            lookup.setdefault(h.casefold(), h)
        missing = [c for c in (required or []) if c.casefold() not in lookup]
        if missing:
            raise stockapp.Empty(f"{table} lacks {', '.join(missing)}")
        use = []
        for c in cols:
            a = lookup.get(c.casefold())
            if a is not None and a not in use:
                use.append(a)
        if not use:
            return
        with f.open(member) as raw:
            r = pcsv.open_csv(raw, read_options=pcsv.ReadOptions(block_size=1 << 24),
                              parse_options=pcsv.ParseOptions(delimiter="\t", quote_char=False, invalid_row_handler=bad),
                              convert_options=pcsv.ConvertOptions(include_columns=use, column_types={c: pa.string() for c in use},
                                                                  strings_can_be_null=True, null_values=[""]))
            for b in r:
                t = pa.Table.from_batches([b])
                present = {name.casefold(): i for i, name in enumerate(t.column_names)}
                arrays = []
                for c in cols:
                    i = present.get(c.casefold()) if lookup.get(c.casefold()) is not None else None
                    arrays.append(t.column(i) if i is not None else pa.nulls(t.num_rows, type=pa.string()))
                t = pa.Table.from_arrays(arrays, names=cols)
                if keep is not None:
                    t = keep(t)
                if t.num_rows:
                    yield t
    if skipped:
        _warn(warn, f"{table}: skipped {len(skipped)} row{'s' if len(skipped) != 1 else ''} with the wrong number of fields")


def read(z: pathlib.Path, table: str, cols: list[str], keep=None, required: list[str] | None = None, warn=None) -> pa.Table | None:
    """One table as text; None when the zip doesn't have it, and an empty table when it has no rows."""
    members = _members(z)
    m = members.get(table.lower())
    if m is None:
        return None
    batches = list(_batches(z, m, cols, keep, required, warn, table=table))
    if not batches:
        return pa.Table.from_arrays([pa.array([], type=pa.string()) for _ in cols], names=cols)
    return pa.concat_tables(batches)


def _iter(z: pathlib.Path, members: dict[str, str], table: str, cols: list[str], keep=None, required: list[str] | None = None, warn=None):
    m = members.get(table.lower())
    if m is None:
        return
    yield from _batches(z, m, cols, keep, required, warn, table=table)


def _dates(s: pd.Series) -> pd.Series:
    s = s.fillna("").astype(str).str.strip()
    d = pd.to_datetime(s, format="%d-%b-%Y", errors="coerce")
    left = s[(d.isna()) & (s != "")]
    if len(left):
        d2 = pd.to_datetime(left, format="%Y-%m-%d", errors="coerce")
        d.loc[left.index] = d2
    return d


def _text(s: pd.Series) -> pd.Series:
    return s.fillna("").astype(str).str.strip()


def _names(s: pd.Series) -> pd.Series:
    """Clean names, treating the placeholders funds use for 'no name' as missing."""
    x = _text(s).str.replace(r"\s+", " ", regex=True)
    return x.where(~x.str.upper().isin(BAD_NAMES), "")


def _clean_name(value) -> str:
    if value is None or (isinstance(value, float) and np.isnan(value)) or value is pd.NA:
        return ""
    x = re.sub(r"\s+", " ", str(value).strip())
    return "" if x.upper() in BAD_NAMES else x


def _display_names(out: pd.DataFrame) -> pd.Series:
    """Fund names for display: series name, else registrant, else accession; repeated names get the registrant or ID."""
    series, reg = _names(out["SERIES_NAME"]), _names(out["REGISTRANT_NAME"])
    acc = _text(out["acc"])
    base = series.where(series != "", reg).where(lambda x: x != "", acc)
    names = base.tolist()
    reg_l, sid_l, acc_l = reg.tolist(), _names(out["SERIES_ID"]).replace("", np.nan).tolist(), acc.tolist()

    def duplicate_mask(vals):
        norm = pd.Series(vals).str.casefold().str.strip()
        return norm.duplicated(keep=False).to_numpy()

    dup = duplicate_mask(names)
    for i in np.flatnonzero(dup):
        if reg_l[i] and reg_l[i].casefold() != names[i].casefold():
            names[i] = f"{reg_l[i]} — {names[i]}"
    dup = duplicate_mask(names)
    for i in np.flatnonzero(dup):
        if isinstance(sid_l[i], str) and sid_l[i]:
            names[i] = f"{names[i]} ({sid_l[i]})"
    dup = duplicate_mask(names)
    for i in np.flatnonzero(dup):
        names[i] = f"{names[i]} ({acc_l[i]})"
    return pd.Series(names, index=out.index)


def _read_optional(z: pathlib.Path, members: dict[str, str], table: str, cols: list[str], warn) -> pa.Table | None:
    """An optional metadata table: absent -> None; damaged -> warn and None so the holdings can still be counted."""
    if table.lower() not in members:
        return None
    try:
        return read(z, table, cols, required=["ACCESSION_NUMBER"], warn=warn)
    except (stockapp.Empty, zipfile.BadZipFile, pa.ArrowException) as e:
        _warn(warn, f"{table}: {e}; ignored")
        return None


def funds(z: pathlib.Path, warn=None) -> pd.DataFrame:
    """One row per fund filing to count: acc, fund (display name), series_id, month (report date).

    Uses the latest filing per series, including amendments (NPORT-P/A) and amendment-only filings. The newest report date
    wins; on the same report date an amendment replaces the original. Ties fall back to filing date and accession number.
    """
    members = _members(z)
    sub = _read_optional(z, members, "SUBMISSION", ["ACCESSION_NUMBER", "REPORT_DATE", "FILING_DATE", "SUB_TYPE"], warn)
    info = _read_optional(z, members, "FUND_REPORTED_INFO", ["ACCESSION_NUMBER", "SERIES_NAME", "SERIES_ID"], warn)
    reg = _read_optional(z, members, "REGISTRANT", ["ACCESSION_NUMBER", "REGISTRANT_NAME", "CIK"], warn)
    if sub is None and info is None and reg is None:
        return pd.DataFrame(columns=["acc", "fund", "series_id", "month"])

    def prep(t):
        if t is None:
            return None
        d = t.to_pandas()
        d["acc"] = _text(d["ACCESSION_NUMBER"])
        return d[d.acc != ""].drop_duplicates("acc", keep="first")

    def base_from(t):
        d = prep(t)[["acc"]].copy()
        d["month"], d["filing"], d["amend"] = pd.NaT, pd.NaT, False
        return d

    if sub is not None:
        s = prep(sub)
        s["month"] = _dates(s["REPORT_DATE"])
        s["filing"] = _dates(s["FILING_DATE"])
        s["amend"] = _text(s["SUB_TYPE"]).str.upper().str.endswith("/A")
        base = s[["acc", "month", "filing", "amend"]].drop_duplicates("acc", keep="last")
        if base.empty:
            if info is not None and len(prep(info)):
                base = base_from(info)
            elif reg is not None and len(prep(reg)):
                base = base_from(reg)
    elif info is not None:
        base = base_from(info)
    else:
        base = base_from(reg)
    if base is None or base.empty:
        return pd.DataFrame(columns=["acc", "fund", "series_id", "month"])

    inf = prep(info)
    out = base.merge(inf[["acc", "SERIES_NAME", "SERIES_ID"]], on="acc", how="left") if inf is not None else base.assign(SERIES_NAME=None, SERIES_ID=None)
    if reg is not None:
        rg = prep(reg)[["acc", "REGISTRANT_NAME", "CIK"]]
        out = out.merge(rg, on="acc", how="left")
    else:
        out["REGISTRANT_NAME"] = None
        out["CIK"] = None
    out["SERIES_NAME"] = _names(out["SERIES_NAME"])
    out["REGISTRANT_NAME"] = _names(out["REGISTRANT_NAME"])
    out["series_id"] = _names(out["SERIES_ID"]).replace("", np.nan)
    out["cik"] = _text(out["CIK"])
    # The fund's name before disambiguation, and its identity for removing duplicate filings.
    base_name = out["SERIES_NAME"].where(out["SERIES_NAME"] != "", out["REGISTRANT_NAME"]).where(lambda x: x != "", out["acc"])
    norm = base_name.str.casefold().str.replace(r"\s+", " ", regex=True)
    reg_key = out["cik"].where(out["cik"] != "", out["REGISTRANT_NAME"].str.casefold())
    key_blank = "R:" + reg_key + "|" + norm
    out["_key"] = np.where(out["series_id"].notna(), "S:" + out["series_id"].fillna(""), key_blank)
    out["_month"] = pd.to_datetime(out["month"], errors="coerce")
    out["_filing"] = pd.to_datetime(out["filing"], errors="coerce")
    out["_amend"] = out["amend"].fillna(False).astype(bool)
    # Latest report date wins; an amendment beats the original on the same report date; then later filing and accession.
    out = (out.sort_values(["_month", "_amend", "_filing", "acc"], kind="stable", na_position="first")
              .drop_duplicates("_key", keep="last").copy())
    out["fund"] = _display_names(out)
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


def holdings(z: pathlib.Path, t: pd.DataFrame, info: pd.DataFrame | None = None, warn=None) -> pd.DataFrame:
    """One row per fund and site company held, long stock only: acc, ticker, usd, shares (null unless every row is in shares), month."""
    empty = pd.DataFrame(columns=["acc", "ticker", "usd", "shares", "month"])
    if info is None:
        info = funds(z, warn=warn)
    exact, six_cik, six_ticker, names, cik_to_ticker, tick_names, tick_id = _maps(t)
    if not exact and not six_cik and not names:
        return empty
    members = _members(z)
    if "fund_reported_holding" not in members:
        raise stockapp.Empty(f"{z.name}: no FUND_REPORTED_HOLDING table")
    allowed = sorted(set(info.acc)) if len(info) else None
    acc_allowed = pa.array(allowed, type=pa.string()) if allowed is not None else None
    exact_arr = pa.array(sorted(exact), type=pa.string())
    six_arr = pa.array(sorted(six_ticker), type=pa.string())

    lei_parts, vote_parts = [], []
    acc_codes, acc_names = {}, []
    spelled = {}
    # fallback rows (common stock not matched directly) kept compactly until the LEI/prefix votes are counted
    cand_parts = {k: [] for k in ("acc", "usd", "shares", "ns", "lei", "six")}
    lei_codes, lei_names, six_codes, six_names = {}, [], {}, []
    # accumulated per-fund totals, merged a few times rather than holding every matched row in memory
    acc_parts, acc_frame, pending = [], None, 0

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

    def code_strings(values: pd.Series, codes: dict, names_list: list) -> np.ndarray:
        vals = values.fillna("")
        for x in pd.unique(vals):
            if x and x not in codes:
                codes[x] = len(names_list)
                names_list.append(x)
        return vals.map(codes).fillna(-1).astype("int32").to_numpy()

    def flush() -> None:
        nonlocal acc_parts, acc_frame, pending
        if not acc_parts:
            return
        d = pd.concat(acc_parts, ignore_index=True)
        acc_parts, pending = [], 0
        if acc_frame is not None:
            d = pd.concat([acc_frame, d], ignore_index=True)
        acc_frame = d.groupby(["acc", "ticker"], as_index=False).agg(usd=("usd", "sum"), shares=("shares", "sum"), n=("n", "sum"), ns=("ns", "sum"))

    def add_totals(d: pd.DataFrame) -> None:
        nonlocal pending
        if d is None or d.empty:
            return
        acc_parts.append(d)
        pending += len(d)
        if pending >= 250_000:
            flush()

    def keep0(b: pa.Table) -> pa.Table:
        cat = pc.utf8_upper(pc.utf8_trim_whitespace(b.column("ASSET_CAT")))
        payoff = pc.utf8_upper(pc.utf8_trim_whitespace(b.column("PAYOFF_PROFILE")))
        k = pc.and_(pc.is_in(cat, value_set=pa.array(["EC", "EP"])), pc.equal(payoff, "LONG"))
        if acc_allowed is not None:
            k = pc.and_(k, pc.is_in(b.column("ACCESSION_NUMBER"), value_set=acc_allowed))
        return b.filter(pc.fill_null(k, False))

    def process(b: pa.Table) -> None:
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

        m = valid & six.isin(six_cik) & (lei.str.len() == 20)
        if m.any():
            e = pd.DataFrame({"lei": lei[m].to_numpy(), "cik": six[m].map(six_cik).to_numpy()})
            lei_parts.append(e.groupby(["lei", "cik"]).size().rename("n").reset_index())
        v = nh.notna() & six.notna()
        if v.any():
            e = pd.DataFrame({"six": six[v].to_numpy(), "ticker": nh[v].to_numpy()})
            vote_parts.append(e.groupby(["six", "ticker"]).size().rename("n").reset_index())

        ok_base = usd.notna() & (usd >= 0) & acc.ne("")
        matched = direct.notna() & ok_base
        if matched.any():
            tick = direct[matched].map(tick_id)
            keep = tick.notna()
            if keep.any():
                idx = tick.index[keep]
                sh = bal[idx].where(ns[idx], 0.0).fillna(0.0).astype("float64")
                sub = pd.DataFrame({"acc": codes_for(acc[idx]).astype("int32").to_numpy(), "ticker": tick[keep].astype("int32").to_numpy(),
                                    "usd": usd[idx].astype("float64").to_numpy(), "shares": sh.to_numpy(), "ns": ns[idx].astype("int8").to_numpy()})
                g = sub.groupby(["acc", "ticker"], as_index=False).agg(usd=("usd", "sum"), shares=("shares", "sum"), n=("usd", "size"), ns=("ns", "sum"))
                add_totals(g)

        # Rows that could match later by LEI or by a CUSIP prefix voted from another fund's name.
        cand = common & direct.isna() & ok_base & ((lei.str.len() == 20) | six.notna())
        if cand.any():
            idx = cand[cand].index
            sh = bal[idx].where(ns[idx], 0.0).fillna(0.0).astype("float64")
            cand_parts["acc"].append(codes_for(acc[idx]).astype("int32").to_numpy())
            cand_parts["usd"].append(usd[idx].astype("float64").to_numpy())
            cand_parts["shares"].append(sh.to_numpy())
            cand_parts["ns"].append(ns[idx].astype("int8").to_numpy())
            cand_parts["lei"].append(code_strings(lei[idx].where(lei[idx].str.len() == 20, ""), lei_codes, lei_names))
            cand_parts["six"].append(code_strings(six[idx], six_codes, six_names))

    for b in _iter(z, members, "FUND_REPORTED_HOLDING", HOLDING_COLS, keep0, HOLDING_REQUIRED, warn):
        process(b)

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

    if cand_parts["acc"]:
        lei_lookup = np.empty(len(lei_names), dtype=object)
        for i, name in enumerate(lei_names):
            lei_lookup[i] = lei_use.get(name)
        six_lookup = np.empty(len(six_names), dtype=object)
        for i, name in enumerate(six_names):
            six_lookup[i] = voted_use.get(name)
        lei_ids = np.concatenate(cand_parts["lei"])
        six_ids = np.concatenate(cand_parts["six"])
        safe_lei = np.where(lei_ids >= 0, lei_ids, 0)
        safe_six = np.where(six_ids >= 0, six_ids, 0)
        lei_hit = np.where(lei_ids >= 0, lei_lookup[safe_lei], None) if len(lei_lookup) else None
        six_hit2 = np.where(six_ids >= 0, six_lookup[safe_six], None) if len(six_lookup) else None
        if lei_hit is None:
            tick = six_hit2
        elif six_hit2 is None:
            tick = lei_hit
        else:
            tick = np.where(pd.notna(lei_hit), lei_hit, six_hit2)
        if tick is not None:
            tick = pd.Series(tick, dtype="object").map(tick_id)
            keep = tick.notna().to_numpy()
            if keep.any():
                sub = pd.DataFrame({"acc": np.concatenate(cand_parts["acc"])[keep], "ticker": tick[keep].astype("int32").to_numpy(),
                                    "usd": np.concatenate(cand_parts["usd"])[keep], "shares": np.concatenate(cand_parts["shares"])[keep],
                                    "ns": np.concatenate(cand_parts["ns"])[keep]})
                g = sub.groupby(["acc", "ticker"], as_index=False).agg(usd=("usd", "sum"), shares=("shares", "sum"), n=("usd", "size"), ns=("ns", "sum"))
                add_totals(g)

    flush()
    if acc_frame is None:
        return empty
    g = acc_frame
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
    """ticker -> {"q", "date", "funds", "value", "shares", "top5", "top10", "top"}.

    The funds holding it, total reported value, total shares (only when every fund reported shares), the share of the total
    value held by the 5 and 10 largest holders, and the TOP largest holders as [name, value, shares or None]. A company no fund
    reports holding is left out.
    """
    out = {}
    if h is None or h.empty:
        return out
    names = info.drop_duplicates("acc").set_index("acc")["fund"] if info is not None and len(info) else pd.Series(dtype="object")
    h = h.copy()
    h["name"] = h.acc.map(names)
    clean = h["name"].map(_clean_name)
    h["name"] = clean.where(clean != "", h.acc.map(_clean_name))
    h["shares"] = pd.to_numeric(h["shares"], errors="coerce")
    h["usd"] = pd.to_numeric(h["usd"], errors="coerce")
    h = h.dropna(subset=["usd"])
    for ticker, g in h.groupby("ticker", sort=False):
        if g.acc.duplicated().any():
            g = g.groupby("acc", as_index=False).agg(usd=("usd", "sum"), shares=("shares", lambda s: s.sum() if s.notna().all() else np.nan),
                                                     month=("month", "max"), name=("name", "first"))
        value = float(g.usd.sum())
        dates = pd.to_datetime(g["month"], errors="coerce").dropna() if "month" in g else pd.Series(dtype="datetime64[ns]")
        ordered = g.sort_values(["usd", "name"], ascending=[False, True], kind="stable")
        top = ordered.head(TOP)
        rows = []
        for r in top.itertuples():
            sh = getattr(r, "shares", None)
            rows.append([str(r.name), float(r.usd), None if sh is None or pd.isna(sh) else float(sh)])
        total_shares = float(g.shares.sum()) if g.shares.notna().all() else None
        top5 = float(ordered.usd.head(5).sum() / value) if value > 0 else None
        top10 = float(ordered.usd.head(10).sum() / value) if value > 0 else None
        out[str(ticker)] = {"q": q, "date": f"{dates.max():%Y-%m-%d}" if len(dates) else None, "funds": int(g.acc.nunique()),
                            "value": value, "shares": total_shares, "top5": top5, "top10": top10, "top": rows}
    return out


def by_company(z: pathlib.Path, t: pd.DataFrame, warn=None) -> dict[str, dict]:
    """ticker -> its "own" figures, from one quarter's zip."""
    info = funds(z, warn=warn)
    return summary(holdings(z, t, info, warn=warn), info, quarter(z))
