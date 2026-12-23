"""Companies listed on more than one exchange, for the Arbitrage page: daily closes of each US listing and its other listings, and
the exchange rates to bring them to dollars, from Yahoo Finance (free, unofficial, through yfinance).

    fetch()   into raw/yahoo-crosslist/<UTC time>/: one CSV per symbol (date,close,volume), <CCY>USD=X.csv per currency, and
              meta.json: each symbol's currency as Yahoo states it (GBp is pence, ILA agorot), plus the pair list the fetch used

Each pair is (group, US symbol, other symbol, shares of the other listing in one US share or None, a note). The ratio is the
depositary bank's; the build checks it against the prices and marks a pair whose prices no longer fit it (scripts/build_arbitrage.py).
"""
import json

import pandas as pd

import stockapp

DATASET = "yahoo-crosslist"
YEARS = 5
GROUPS = {"adr": "ADRs and their home listing", "canada": "Listed in New York and Toronto", "dual": "Dual-listed companies"}
# Ratios as the depositary banks publish them: one US share is this many shares of the other listing. None: let the prices say.
PAIRS = [("adr", u, o, r, n) for u, o, r, n in [
    ("TSM", "2330.TW", 5, ""), ("BABA", "9988.HK", 8, ""), ("JD", "9618.HK", 2, ""), ("BIDU", "9888.HK", 8, ""), ("NTES", "9999.HK", 5, ""),
    ("TCOM", "9961.HK", 1, ""), ("BILI", "9626.HK", 1, ""), ("NIO", "9866.HK", 1, ""), ("LI", "2015.HK", 2, ""), ("XPEV", "9868.HK", 2, ""),
    ("ZTO", "2057.HK", 1, ""), ("YUMC", "9987.HK", 1, ""), ("BEKE", "2423.HK", 3, ""), ("TME", "1698.HK", 2, ""), ("HTHT", "1179.HK", 10, ""),
    ("ASML", "ASML.AS", 1, ""), ("SAP", "SAP.DE", 1, ""), ("NVO", "NOVO-B.CO", 1, ""), ("AZN", "AZN.L", None, ""), ("GSK", "GSK.L", 2, ""),
    ("HSBC", "HSBA.L", 5, ""), ("BP", "BP.L", 6, ""), ("BTI", "BATS.L", 1, ""), ("DEO", "DGE.L", 4, ""), ("RELX", "REL.L", 1, ""),
    ("NGG", "NG.L", 5, ""), ("VOD", "VOD.L", 10, ""), ("BCS", "BARC.L", 4, ""), ("LYG", "LLOY.L", 4, ""), ("NWG", "NWG.L", 2, ""),
    ("TM", "7203.T", 10, ""), ("SONY", "6758.T", 1, ""), ("MUFG", "8306.T", 1, ""), ("SMFG", "8316.T", None, ""), ("MFG", "8411.T", None, ""),
    ("HMC", "7267.T", 3, ""), ("INFY", "INFY.NS", 1, ""), ("WIT", "WIPRO.NS", 1, ""), ("HDB", "HDFCBANK.NS", 3, ""), ("IBN", "ICICIBANK.NS", 2, ""),
    ("RDY", "DRREDDY.NS", 1, ""), ("SNY", "SAN.PA", 0.5, ""), ("TTE", "TTE.PA", 1, ""), ("BUD", "ABI.BR", 1, ""), ("NVS", "NOVN.SW", 1, ""),
    ("UBS", "UBSG.SW", 1, ""), ("ING", "INGA.AS", 1, ""), ("PHG", "PHIA.AS", 1, ""), ("E", "ENI.MI", 2, ""), ("STLA", "STLAM.MI", 1, ""),
    ("VALE", "VALE3.SA", 1, ""), ("PBR", "PETR3.SA", 2, "voting shares"), ("PBR-A", "PETR4.SA", 2, "preferred shares"), ("ITUB", "ITUB4.SA", 1, ""),
    ("BBD", "BBDC4.SA", 1, ""), ("KB", "105560.KS", 1, ""), ("SHG", "055550.KS", 1, ""), ("PKX", "005490.KS", 0.25, ""), ("TEVA", "TEVA.TA", 1, ""),
    ("BHP", "BHP.AX", 2, ""), ("WDS", "WDS.AX", 1, ""), ("JHX", "JHX.AX", 1, "")]] + \
    [("canada", u, o, 1, "") for u, o in [
    ("SHOP", "SHOP.TO"), ("RY", "RY.TO"), ("TD", "TD.TO"), ("ENB", "ENB.TO"), ("CNQ", "CNQ.TO"), ("CP", "CP.TO"), ("CNI", "CNR.TO"),
    ("BMO", "BMO.TO"), ("BNS", "BNS.TO"), ("CM", "CM.TO"), ("SU", "SU.TO"), ("TRP", "TRP.TO"), ("BN", "BN.TO"), ("MFC", "MFC.TO"),
    ("SLF", "SLF.TO"), ("NTR", "NTR.TO"), ("WCN", "WCN.TO"), ("TRI", "TRI.TO"), ("CVE", "CVE.TO"), ("FTS", "FTS.TO"), ("AEM", "AEM.TO"),
    ("WPM", "WPM.TO"), ("FNV", "FNV.TO"), ("TECK", "TECK-B.TO"), ("QSR", "QSR.TO"), ("GIB", "GIB-A.TO"), ("CCJ", "CCO.TO"), ("IMO", "IMO.TO"),
    ("OTEX", "OTEX.TO"), ("B", "ABX.TO")]] + \
    [("dual", u, o, r, n) for u, o, r, n in [
    ("SHEL", "SHEL.L", 2, ""), ("UL", "ULVR.L", 1, ""), ("RIO", "RIO.L", 1, "Rio Tinto plc, the London company"),
    ("RIO", "RIO.AX", 1, "Rio Tinto Limited, the Australian company: a separate share with the same claim on the group"),
    ("CCEP", "CCEP.AS", 1, ""), ("CCEP", "CCEP.L", 1, "")]]
# Yahoo quotes some markets in a hundredth of the currency
UNIT = {"GBp": ("GBP", .01), "ZAc": ("ZAR", .01), "ILA": ("ILS", .01)}


def symbols() -> list[str]:
    return sorted({s for _, u, o, _, _ in PAIRS for s in (u, o)})


def fetch() -> "pathlib.Path":
    """Every symbol and exchange rate into one new folder. A symbol Yahoo has nothing for is left out and reported."""
    import yfinance as yf
    captured, syms = stockapp.captured_now(), symbols()
    cur = {}
    for s in syms:
        try:
            cur[s] = yf.Ticker(s).fast_info["currency"]
        except Exception as e:                      # noqa: BLE001: a symbol Yahoo can't place is just left out
            print(f"no currency for {s}: {e}")
    fx = sorted({UNIT.get(c, (c, 1))[0] for c in cur.values() if c and c != "USD"})
    want = [s for s in syms if s in cur] + [f"{c}USD=X" for c in fx]
    px = yf.download(want, period=f"{YEARS}y", auto_adjust=False, group_by="ticker", progress=False, threads=True)
    folder, missing = None, []
    for s in want:
        x = px[s] if s in px.columns.get_level_values(0) else None
        x = x.dropna(subset=["Close"]) if x is not None else None
        if x is None or x.empty:
            missing.append(s)
            continue
        x.index = pd.to_datetime(x.index).tz_localize(None).normalize()
        csv = x.rename(columns={"Close": "close", "Volume": "volume"})[["close", "volume"]].rename_axis("date").to_csv().encode()
        folder = stockapp.store_bytes(csv, f"{s}.csv", DATASET, captured).parent
    if folder is None:
        raise stockapp.Empty("Yahoo returned nothing for the cross-listed companies")
    meta = {"currency": cur, "pairs": PAIRS, "missing": missing, "years": YEARS}
    stockapp.store_bytes(json.dumps(meta, indent=1).encode(), "meta.json", DATASET, captured)
    print(f"{len(want) - len(missing)} of {len(want)} symbols from Yahoo" + (f"; none for {' '.join(missing)}" if missing else ""))
    return folder
