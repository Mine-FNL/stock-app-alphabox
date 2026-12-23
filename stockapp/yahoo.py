"""Daily bars from Yahoo Finance (free, unofficial, through yfinance), for the funds and coins on the Portfolio Risk page and the
S&P 500 fund every company is compared with.

    fetch(tickers)   one CSV per ticker into raw/yahoo-risk-funds/<UTC time>/: date,open,high,low,close,adj_close,volume,dividends
"""
import pathlib

import pandas as pd

import stockapp

DATASET = "yahoo-risk-funds"
COLS = {"Open": "open", "High": "high", "Low": "low", "Close": "close", "Adj Close": "adj_close", "Volume": "volume", "Dividends": "dividends"}
FUNDS = ("ACWI AGG ARKK BIL BND BNDX BTC-USD CPER DBC DBMF DIA DVY EEM EFA EMB ETH-USD EWA EWC EWG EWJ EWT EWU EWY EWZ FXB FXE FXI FXY GDX "
         "GDXJ GLD GOVT HYG IAU IBB IBIT IEF IEFA IEI IEMG IJR INDA ITA ITB IVV IWB IWD IWF IWM IYR JEPI JEPQ JNK KBE KMLM KRE KWEB LQD MCHI "
         "MDY MTUM MUB PDBC QLD QQQ QQQM QUAL RSP SCHD SDS SGOV SH SHY SLV SMH SOXX SPLV SPXU SPY SQQQ SSO SVXY TBT TIP TLH TLT TMF TQQQ UNG "
         "UPRO USMV USO UUP UVXY VCIT VCSH VEA VIG VLUE VNQ VOO VT VTI VTV VUG VWO VXUS VXX VYM XBI XHB XLB XLC XLE XLF XLI XLK XLP XLRE "
         "XLU XLV XLY XOP XRT").split()


def history(ticker: str) -> pd.DataFrame:
    import yfinance as yf
    x = yf.Ticker(ticker).history(start="1920-01-01", interval="1d", auto_adjust=False)
    if x.empty:
        raise stockapp.Empty(f"Yahoo returned nothing for {ticker}")
    x.index = x.index.tz_localize(None).normalize()
    return x


def fetch(tickers=FUNDS) -> pathlib.Path:
    """Every ticker into one new folder. A ticker Yahoo has nothing for is reported and skipped; SPY, IEF and HYG are required."""
    captured, missing, folder = stockapp.captured_now(), [], None
    for t in tickers:
        try:
            x = history(t)
        except stockapp.Empty:
            missing.append(t)
            continue
        y = x.rename(columns=COLS)
        csv = y[[c for c in COLS.values() if c in y]].rename_axis("date").to_csv().encode()
        folder = stockapp.store_bytes(csv, f"{t}.csv", DATASET, captured).parent
        print(t, len(x), x.index.min().date(), x.index.max().date(), flush=True)
    if missing:
        print("no data from Yahoo:", " ".join(missing))
    if folder is None or {"SPY", "IEF", "HYG"} & set(missing):
        raise SystemExit("SPY, IEF and HYG are needed for the risk factors: try again later")
    return folder
