"""Each company's bonds, worked out from what stockapp/nport.py fetched from the SEC. scripts/extract.py bonds runs this.

    holdings()   one row per bond from the newest quarter of fund holdings (Form N-PORT): coupon, maturity, price, how much US funds
                 hold, and conversion terms. Funds type these in themselves, so each figure is what most funds (or the middle one) say.
    sheets()     bonds sold in the last year from the companies' own pricing term sheets (Form FWP): amount, coupon, maturity
    company()    joins a bond's issuer to a listed company, by CUSIP, then the issuer's legal ID, then name (finance arms and the like)

A bond no US fund holds and that has no term sheet is missing. Loans and asset-backed securities are left out.
"""
import html
import pathlib
import re
import zipfile
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pcsv

import stockapp

# what may follow a listed company's name in the name of a company it owns that issues its bonds
ARM = set("FINANCE FINANCIAL FINCO FINL FIN FUNDING CAPITAL CAP CREDIT MARKETS LNG OPERATING OPERATIONS OPER OPCO HOLDINGS HOLDING HLDGS HLDG INTERNATIONAL INTL GLOBAL TREASURY ISSUER ESCROW BORROWER US USA AMERICA AMERICAS AMERICAN "
          "NORTH IRELAND LUXEMBOURG NETHERLANDS UK EUROPE EUROPEAN CANADA BERMUDA CAYMAN GROUP PARTNERS SERVICES CO COMPANY RESOURCES TRUST DAC PROPERTIES REALTY OP II III IV I".split())
LEGAL = set("INC INCORPORATED CORP CORPORATION CO COMPANY LTD LIMITED LLC LP LLP PLC SA NV AG SE AB ASA SPA BV SARL THE HOLDINGS HOLDING HLDGS HLDG GROUP DE NEW US USA COS COMPANIES TRUST CLASS A".split())
KNOWN = {"HCA": "HCA HEALTHCARE", "CCO": "CHARTER COMMUNICATIONS", "CHARTER COMM OPT": "CHARTER COMMUNICATIONS", "TEVA PHARMACEUTICAL": "TEVA PHARMACEUTICAL INDUSTRIES"}    # issuers whose names don't start with the company's
SYMBOL = {"$": "USD", "€": "EUR", "£": "GBP", "¥": "JPY"}


def words(name) -> list[str]:
    n = re.sub(r"/[A-Z ]{2,}/?$|\(.*?\)", " ", str(name).upper()).split("/")[0]
    n = re.sub(r"\b([A-Z])\.\s?(?=[A-Z]\.)", r"\1", n)                                    # L.P. is LP
    return re.sub(r"[^A-Z0-9& ]", "", re.sub(r"[-,]", " ", n)).split()


def core(name) -> tuple[str, ...]:
    """A company's name without the legal endings: MICROSOFT CORP is MICROSOFT."""
    w = words(name)
    while len(w) > 1 and w[0] == "THE":
        w = w[1:]
    while len(w) > 1 and w[-1] in LEGAL:
        w = w[:-1]
    return tuple(w)


def by_name(cores: dict[tuple, str], issuer) -> str | None:
    """The company an issuer's name belongs to: its own name, or its name followed only by words such as Finance or Operating."""
    w = words(issuer)
    for short, full in KNOWN.items():
        if " ".join(w).startswith(short + " "):
            return cores.get(tuple(full.split())) or cores.get(core(full))
    for n in range(len(w), 0, -1):
        k = cores.get(tuple(w[:n]))
        if k and all(x in ARM or x in LEGAL for x in w[n:]):
            return k
    return None


def company(b: pd.DataFrame, t: pd.DataFrame, equity: pd.DataFrame) -> pd.Series:
    """The SEC company number behind each bond row, or None. t: listed companies (cik, name, cusips). equity: funds' share holdings,
    which tie a company's CUSIP to its legal ID (LEI)."""
    six = {c[:6]: k for k, cs in zip(t.cik, t.cusips.fillna("")) for c in cs.split()}
    e = equity.assign(cik=equity.cusip.str[:6].map(six)).dropna(subset=["cik", "lei"])
    n = e[e.lei.str.len() == 20].groupby(["lei", "cik"])["n"].sum().reset_index()
    n = n[n["n"] >= .8 * n.groupby("lei")["n"].transform("sum")]                       # some funds type the wrong ID
    lei = dict(zip(n.lei, n.cik))
    names, clash = {}, set()
    for k, name in zip(t.cik, t.name):
        c = core(name)
        if names.setdefault(c, k) != k:
            clash.add(c)
    names = {c: k for c, k in names.items() if c not in clash}
    # any of a bond's spellings will do: some funds shorten names past reading
    spelled = {i: by_name(names, i) for i in b.issuer.dropna().unique()}
    hit = b.issuer.map(spelled)
    voted = pd.DataFrame({"six": b.cusip.str[:6], "hit": hit}).dropna().groupby("six").hit.agg(lambda s: s.value_counts().index[0])
    out = b.cusip.str[:6].map(six)
    return out.fillna(b.lei.map(lei)).fillna(hit).fillna(b.cusip.str[:6].map(voted))


def read(z: pathlib.Path, table: str, cols: list[str], keep=None) -> pa.Table:
    """Columns of one table in the zip, as text, a block at a time so memory stays small."""
    with zipfile.ZipFile(z) as f, f.open(table + ".tsv") as raw:
        r = pcsv.open_csv(raw, read_options=pcsv.ReadOptions(block_size=1 << 24), parse_options=pcsv.ParseOptions(delimiter="\t", quote_char=False),
                          convert_options=pcsv.ConvertOptions(include_columns=cols, column_types={c: pa.string() for c in cols}, strings_can_be_null=True, null_values=[""]))
        return pa.Table.from_batches([keep(b) if keep else b for b in r])


def holdings(z: pathlib.Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(corporate bond holdings, one row per fund and bond; share holdings as cusip, lei, n) from a quarter's zip."""
    H = ["ACCESSION_NUMBER", "HOLDING_ID", "ISSUER_NAME", "ISSUER_LEI", "ISSUER_CUSIP", "BALANCE", "UNIT", "CURRENCY_CODE", "CURRENCY_VALUE", "EXCHANGE_RATE", "PAYOFF_PROFILE", "ASSET_CAT", "ISSUER_TYPE"]
    shares = []

    def keep(b):
        cat = b.column("ASSET_CAT")
        e = pa.Table.from_batches([b.filter(pc.is_in(cat, value_set=pa.array(["EC", "EP"])))]).group_by(["ISSUER_CUSIP", "ISSUER_LEI"]).aggregate([("HOLDING_ID", "count")])
        shares.append(e)
        return b.filter(pc.and_(pc.and_(pc.equal(cat, "DBT"), pc.equal(b.column("ISSUER_TYPE"), "CORP")), pc.and_(pc.equal(b.column("UNIT"), "PA"), pc.equal(b.column("PAYOFF_PROFILE"), "Long"))))
    h = read(z, "FUND_REPORTED_HOLDING", H, keep)
    ids = h["HOLDING_ID"].combine_chunks()
    mine = lambda b: b.filter(pc.is_in(b.column("HOLDING_ID"), value_set=ids))                # noqa: E731
    with ThreadPoolExecutor(3) as pool:
        d = pool.submit(read, z, "DEBT_SECURITY", ["HOLDING_ID", "MATURITY_DATE", "COUPON_TYPE", "ANNUALIZED_RATE", "IS_DEFAULT", "IS_CONVTIBLE_MANDATORY"], mine)
        i = pool.submit(read, z, "IDENTIFIERS", ["HOLDING_ID", "IDENTIFIER_ISIN"], lambda b: mine(b.filter(pc.is_valid(b.column("IDENTIFIER_ISIN")))))
        v = pool.submit(read, z, "CONVERTIBLE_SECURITY_CURRENCY", ["HOLDING_ID", "CONVERSION_RATIO"], mine)
        s = read(z, "SUBMISSION", ["ACCESSION_NUMBER", "REPORT_DATE", "SUB_TYPE"])
        first = lambda t: t.to_pandas().drop_duplicates("HOLDING_ID")                         # noqa: E731
        b = h.to_pandas().merge(first(d.result()), on="HOLDING_ID", how="left").merge(first(i.result()), on="HOLDING_ID", how="left").merge(first(v.result()), on="HOLDING_ID", how="left")
    s = s.to_pandas()
    b = b.merge(s[~s.SUB_TYPE.str.endswith("/A")], on="ACCESSION_NUMBER")                      # an amendment repeats the filing it corrects
    num = lambda c: pd.to_numeric(b[c], errors="coerce")                                       # noqa: E731
    cusip, isin = b.ISSUER_CUSIP.str.upper().str.strip(), b.IDENTIFIER_ISIN.str.upper().str.strip()
    cusip = cusip.where(cusip.str.fullmatch(r"[0-9A-Z]{9}") & ~cusip.isin([x * 9 for x in "0123456789NXZ"]))
    cusip = cusip.fillna(isin.where(isin.str.match(r"(US|CA)[0-9A-Z]{10}$")).str[2:11])
    out = pd.DataFrame({"cusip": cusip, "isin": isin.where(isin.str.fullmatch(r"[A-Z]{2}[0-9A-Z]{9}\d")), "issuer": b.ISSUER_NAME, "lei": b.ISSUER_LEI, "cur": b.CURRENCY_CODE, "face": num("BALANCE"), "usd": num("CURRENCY_VALUE"),
                        "rate": num("EXCHANGE_RATE"), "due": pd.to_datetime(b.MATURITY_DATE, format="%d-%b-%Y", errors="coerce"), "type": b.COUPON_TYPE, "coupon": num("ANNUALIZED_RATE"), "default": b.IS_DEFAULT == "Y",
                        "conv": b.IS_CONVTIBLE_MANDATORY.notna() | b.CONVERSION_RATIO.notna(), "ratio": num("CONVERSION_RATIO"), "month": pd.to_datetime(b.REPORT_DATE, format="%d-%b-%Y")})
    eq = pa.concat_tables(shares).to_pandas().rename(columns={"ISSUER_CUSIP": "cusip", "ISSUER_LEI": "lei", "HOLDING_ID_count": "n"})
    return out[(out.face > 0) & (out.usd >= 0) & (out.cusip.notna() | out["isin"].notna())], eq


def dollars(b: pd.DataFrame) -> pd.Series:
    """US dollars for one unit of each row's currency. Funds give the rate either way up; the right way puts the bond nearer 100."""
    raw = b.usd / b.face
    up = (np.log(raw / b.rate).abs() <= np.log(raw * b.rate).abs())
    r = pd.Series(np.where(up, b.rate, 1 / b.rate), index=b.index)
    mid = r.groupby(b.cur).transform("median")
    return mid.where(b.cur != "USD", 1.0)


def most(b: pd.DataFrame, col: str) -> pd.Series:
    """What most funds say about each bond."""
    n = b.dropna(subset=[col]).groupby(["id", col]).size().reset_index(name="n").sort_values("n", kind="stable")
    return n.drop_duplicates("id", keep="last").set_index("id")[col]


def rates(b: pd.DataFrame) -> pd.Series:
    """Each bond's coupon in percent. Some funds give .0455 for 4.55, and some round 4.875 to 4.88: the fullest figure near the usual one wins."""
    c = b.dropna(subset=["coupon"]).groupby(["id", "coupon"]).size().reset_index(name="n")
    top = c.groupby("id").coupon.transform("max")
    hundredth = (c.coupon > 0) & (c.coupon < .2) & (((c.coupon * 100 - top).abs() < .006) | (c.coupon.round(5) * 1000 % 1 > 1e-6) | (top < .2) & (c.coupon * 100 >= 2))
    c["coupon"] = c.coupon.where(~hundredth, c.coupon * 100).round(4)
    c = c.groupby(["id", "coupon"]).n.sum().reset_index()
    usual = c.sort_values("n", kind="stable").drop_duplicates("id", keep="last").set_index("id").coupon
    near = c[(c.coupon - c.id.map(usual)).abs() < .0051].assign(places=lambda x: x.coupon.map(lambda v: len(f"{v:.4f}".rstrip("0"))))
    return near.sort_values(["places", "n"]).drop_duplicates("id", keep="last").set_index("id").coupon


def bonds(b: pd.DataFrame) -> pd.DataFrame:
    """One row per bond, from one row per fund and bond (which must carry cik). Commercial paper and banks' structured notes, which are
    bets on shares or indexes sold as notes, are left out."""
    b = b.assign(id=b.cusip.fillna(b["isin"]), fx=dollars(b))
    same = most(b.dropna(subset=["cusip", "isin"]).assign(id=lambda x: x["isin"]), "cusip")     # a foreign bond is often listed under its ISIN alone
    b["id"] = b.id.map(same).fillna(b.id)
    b["px"], b["held_usd"] = b.usd / b.face / b.fx * 100, b.face * b.fx
    g = b.groupby("id")
    new = b[b.month == g.month.transform("max")].groupby("id")
    out = pd.DataFrame({**{c: most(b, c) for c in ("cik", "issuer", "cur", "due", "type")}, "coupon": rates(b), "px": new.px.median(), "month": new.month.first(), "held": g.face.sum(), "held_usd": g.held_usd.sum(), "fx": g.fx.first(),
                        "funds": g.size(), "default": g["default"].mean() > .5, "conv": g.conv.mean() > .5, "ratios": b.dropna(subset=["ratio"]).groupby("id").ratio.agg(lambda r: sorted(r.round(6)))})
    out.index.name = "id"
    out = out.reset_index().dropna(subset=["cik", "due"])
    floats = out.type.isin(["Floating", "Variable"])
    odd = ~out.conv & ((out.px > 160) | (out.coupon > 14) | (~floats & ~(out.coupon > 0) & ((out.funds < 3) | ((out.due - out.month).dt.days < 366))))
    out.loc[out.px > np.where(out.conv, 3000, 160), "px"] = np.nan
    return out[~odd].reset_index(drop=True)


def conversion(ratios: list[float], px: float, stock: float | None) -> float | None:
    """The share price at which a convertible is worth its face value, from the conversion ratios funds report. Most give shares per
    $1,000 of bond, some shares per $100, some the price itself. The likeliest reading that isn't absurd wins: a bond never trades
    far below what it converts into. None when no reading fits."""
    if not ratios or not stock or not px or px != px:
        return None
    votes = {}
    for r in ratios:
        for rank, p in enumerate((1000 / r, 100 / r, r) if r > 0 else ()):
            if stock / p * 100 <= px * 1.15 and p < stock * 60:
                votes.setdefault(rank, []).append(p)
    if not votes:
        return None
    every = [(p, rank) for rank, ps in votes.items() for p in ps]
    near = lambda p: sum(abs(q / p - 1) < .02 for q, _ in every)                               # noqa: E731
    best = max(every, key=lambda x: (near(x[0]), -x[1]))[0]
    return float(np.median([q for q, _ in every if abs(q / best - 1) < .02]))


# ---- the companies' own term sheets
MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
HEAD = re.compile(r"(?:(?<![A-Za-z.])(US|U\.S\.|CA|C|CAD|A|AU|AUD)(?=\s?\$))?\s?([$€£¥])\s?([\d,]+(?:\.\d+)?)(\s?(?:million|billion))?\s+(?:aggregate principal amount\s+)?(?:of\s+)?(?:(?:its|our|the)\s+)?(?:(\d{1,2}(?:\.\d+)?)\s?%|(?=(?:senior\s|unsecured\s){0,2}floating))"
                  r"([^$€£%;:]{0,110}?)\b(?:notes?|bonds?|debentures?|securities)\b\s*(?:,?\s*series\s+\w+\s*)?,?\s*(?:due|maturing)\s+(?:(?:" + MONTHS + r")\s+\d{1,2},\s+)?(20\d\d|21\d\d)", re.I)


# the other layout: titles first ("4.100% Notes due 2031"), then "Aggregate Principal Amount: 2031 Notes: $3,000,000,000 ..."
TITLE = re.compile(r"(?:(\d{1,2}(?:\.\d+)?)\s?%\s+|(floating rate)\s+|(?<=[:.)] ))([^$€£¥%;:.]{0,90}?)\b(?:notes?|bonds?|debentures?)\b\s*(?:,?\s*series\s+\w+\s*)?,?\s*(?:due|maturing)\s+(?:(?:" + MONTHS + r")\s+\d{1,2},\s+)?(20\d\d|21\d\d)", re.I)
SIZE = re.compile(r"(?:principal\s+amount(?:\s+offered)?|\bsize|amount\s+offered)[^:$€£¥%.]{0,25}:?\s*(?=[^$€£¥.%]{0,60}[$€£¥])", re.I)
AMOUNT = re.compile(r"\s*(?:[^$€£¥%:;.]{0,12}?(20\d\d|21\d\d)([^$€£¥%:;.]{0,45}):?\s*)?(?:(?<![A-Za-z.])(US|U\.S\.|CA|C|CAD|A|AU|AUD)(?=\s?\$))?\s?([$€£¥])\s?([\d,]+(?:\.\d+)?)(\s?(?:million|billion))?(?:\s*\(?(?:aggregate )?principal amount\)?)?", re.I)


# words just before a bond's name that say it isn't the one being sold: it is being repaid, sold in a separate sheet,
# or one of "the Issuer's $650 million ..." already owed
OTHER = re.compile(r"redeem|redemption of|repay|repurchase|refinanc|retire|tender offer|outstanding|concurrently|separate (?:offering|prospectus)|proceeds|[’'\x92]s\s*$", re.I)


def size(n: str, unit) -> float:
    return float(n.replace(",", "") or 0) * {"m": 1e6, "b": 1e9, "": 1}[(unit or "").strip()[:1].lower()]


def currency(prefix, symbol: str) -> str:
    return {"C": "CAD", "A": "AUD"}.get((prefix or "").upper()[:1], SYMBOL[symbol])


def listed_apart(s: str) -> list[tuple]:
    """(currency, amount, coupon, year, words of the title) where a sheet names its bonds first and gives the amounts after."""
    titles, out = [(m.end(), float(m[1]) if m[1] else None, m[4], m[3] + (m[2] or "")) for m in TITLE.finditer(s)], []
    for b in SIZE.finditer(s):
        got, at = [], b.end()
        while m := AMOUNT.match(s, at):
            if size(m[5], m[6]) >= 1e7:
                got.append(m)
            at = m.end()
        before = [t for t in titles if t[0] <= b.start()]
        mentions = before[-len(got):] if got else []
        for i, m in enumerate(got):
            if m[1]:                                                 # labelled: "2031 Notes: $3,000,000,000"
                floats = "float" in m[2].lower()
                near = [t for t in before if t[2] == m[1]]
                fit = [t for t in near if (t[1] is None) == floats] or near
                if len({(t[1], t[2]) for t in fit}) == 1:
                    out.append((currency(m[3], m[4]), size(m[5], m[6]), fit[-1][1], fit[-1][2], fit[-1][3]))
            elif len(mentions) == len(got) and len({t[1:3] for t in mentions}) == len(got) and b.start() - mentions[-1][0] < 600:
                out.append((currency(m[3], m[4]), size(m[5], m[6]), mentions[i][1], mentions[i][2], mentions[i][3]))
    return out


def plain(doc: str) -> str:
    s = re.sub(r"(?is)<(script|style).*?</\1>", " ", doc)
    s = html.unescape(re.sub(r"<[^>]+>", " ", s))
    return re.sub(r"\s+", " ", s.replace("\u200b", ""))


def sheet(doc: str) -> list[dict]:
    """The bonds a term sheet sells: amount, currency, coupon (None if it floats), the date due (only the year if the sheet doesn't say)."""
    d = re.search(r"<TYPE>FWP(.*?)</DOCUMENT>", doc, re.S)
    filed = re.search(r"FILED AS OF DATE:\s*(\d{8})", doc)
    if not d or not filed or len(d[1]) > 4_000_000:
        return []
    s = plain(d[1])
    out = {}
    found = [(currency(m[1], m[2]), size(m[3], m[4]), float(m[5]) if m[5] else None, m[7], m[6]) for m in HEAD.finditer(s) if not OTHER.search(s[max(0, m.start() - 250):m.start()])]
    for cur, n, rate, year, title in found + listed_apart(s):
        if n < 1e7 or (cur, rate, year) in out:                                                # a price or a minimum, not a bond
            continue
        days = re.findall(rf"\b((?:{MONTHS}) \d{{1,2}}, {year})\b", s)
        # the maturity is the date of that year the sheet gives after the word maturity; else the only one it gives
        mat = re.search(rf"Maturity[^%]{{0,400}}?\b((?:{MONTHS}) \d{{1,2}}, {year})\b", s, re.I)
        day = mat[1] if mat else days[0] if len(set(days)) == 1 else None
        out[cur, rate, year] = {"cur": cur, "sold": n, "coupon": rate, "year": int(year), "due": pd.to_datetime(day) if day else pd.NaT, "conv": bool(re.search("convertible|exchangeable", title, re.I)), "filed": pd.to_datetime(filed[1])}
    return list(out.values())


def join(b: pd.DataFrame, d: pd.DataFrame) -> pd.DataFrame:
    """The bonds funds hold with the amount sold from the term sheets beside them, then the newer ones no fund has reported yet."""
    b = b.assign(year=b.due.dt.year, floats=b.type.isin(["Floating", "Variable"]) | b.coupon.isna())
    b["sold"], b["path"], b["filed"], used = np.nan, None, pd.NaT, set()
    by = {k: g for k, g in b.groupby(["cik", "cur", "year"])}
    for i, r in enumerate(d.itertuples()):
        g = by.get((r.cik, r.cur, r.year))
        if g is None:
            continue
        # a sheet with no fixed coupon matches a floating bond; a coupon matches to the rounding funds use
        fit = g[g.floats] if pd.isna(r.coupon) else g[(g.coupon - r.coupon).abs() < .0061]
        if pd.notna(r.due):                                           # the same coupon twice in a year happens, floating bonds above all
            fit = fit[(fit.due - r.due).abs().dt.days <= 7]
        if len(fit):
            k = fit.index[0]
            b.loc[k, ["sold", "path", "filed"]] = [r.sold, r.path, r.filed]
            if pd.notna(r.coupon):
                b.loc[k, "coupon"] = r.coupon
            used.add(i)
    fx = b.groupby("cur").fx.first()
    new = d[~np.isin(np.arange(len(d)), list(used))]
    # a sheet that gives only the year is shown as due that year: day left out
    new = pd.DataFrame({**{c: new[c] for c in ("cik", "cur", "due", "year", "coupon", "conv", "sold", "path", "filed")}, "type": np.where(new.coupon.isna(), "Floating", "Fixed"), "fx": new.cur.map(fx)})
    out = pd.concat([b.drop(columns="floats"), new], ignore_index=True)
    out["default"] = out["default"].fillna(False).astype(bool)
    return out


def sheets(zips: list[pathlib.Path]) -> pd.DataFrame:
    """Every bond in the stored term sheets, with the filing it came from; a later sheet for the same bond (a reopening aside) wins."""
    rows, seen = [], set()
    for z in zips:
        with zipfile.ZipFile(z) as f:
            for n in f.namelist():
                if n not in seen:
                    seen.add(n)
                    rows += [{**r, "cik": n.split("/")[2], "path": n} for r in sheet(f.read(n).decode("latin-1"))]
    d = pd.DataFrame(rows, columns=["cur", "sold", "coupon", "year", "due", "conv", "filed", "cik", "path"])
    return d.assign(dated=d.due.notna()).sort_values(["dated", "filed"]).drop_duplicates(["cik", "cur", "coupon", "year"], keep="last").drop(columns="dated")
