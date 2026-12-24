"""Fetch the app's data into data/raw/. Each run writes a new dated folder; nothing already stored is changed.

    python scripts/fetch.py sharadar [--via sharadar|nasdaq] [--tables SEP,DAILY]   # paid: needs NASDAQ_DATA_LINK_API_KEY in the shell
    python scripts/fetch.py sharadar --daily                                         # paid: TICKERS, plus the last week or so of SEP and DAILY
    python scripts/fetch.py sharadar --import /path/to/zips                          # zips you already hold (tickers.zip, sf1.zip, ...)
    python scripts/fetch.py funds                                                    # Yahoo: the ~125 funds and coins, free
    python scripts/fetch.py crosslist                                                # Yahoo: companies listed on more than one exchange, free
    python scripts/fetch.py crypto                                                   # Hyperliquid, xStocks, OKX, Binance: crypto listings of US stocks, free
    python scripts/fetch.py options [--tickers AAPL,MSFT]                              # Yahoo option chains for the Options screen, free
    python scripts/fetch.py perps                                                    # OKX and Hyperliquid stock perpetuals and recent liquidations, free
    python scripts/fetch.py factors                                                  # Kenneth French's daily factors, free
    python scripts/fetch.py bonds                                                    # the SEC's fund holdings, free: needs SEC_CONTACT, an email address
    python scripts/fetch.py 8k [--days 365] [--minutes 100]                          # the SEC's 8-Ks not stored yet, free: needs SEC_CONTACT
    python scripts/fetch.py form4 [--minutes 100]                                    # insider trading (Form 4) not stored yet, free: needs SEC_CONTACT
    python scripts/fetch.py short                                                    # FINRA short interest and short volume not stored yet, free
    python scripts/fetch.py congress                                                 # House and Senate share disclosures, free
    python scripts/fetch.py predictions                                              # Kalshi and Polymarket next-results markets, free

The whole Sharadar set is a few GB and takes a while (SEP alone is about 1 GB zipped). It is fetched the trading project's way
(stockapp/sharadar.py): each table whole, or in pages of 30 tickers if Sharadar refuses that.
"""
import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import stockapp  # noqa: E402
from stockapp import congress, crosslist, crypto_perps, crypto_stocks, finra, form4, french, nport, options, predictions, sec8k, sharadar, yahoo  # noqa: E402


def main() -> None:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("what", choices=("sharadar", "funds", "crosslist", "crypto", "options", "perps", "factors", "bonds", "8k", "form4", "short", "congress", "predictions"))
    a.add_argument("--tickers", default="", help="options: comma-separated symbols instead of the default list")
    a.add_argument("--via", default="sharadar", choices=sorted(sharadar.ROUTES))
    a.add_argument("--tables", default=",".join(sharadar.TABLES))
    a.add_argument("--daily", action="store_true", help="TICKERS whole, plus SEP and DAILY rows from a week before the newest stored")
    a.add_argument("--days", type=int, default=365, help="8k: how far back to look for 8-Ks not stored yet")
    a.add_argument("--minutes", type=float, default=100, help="8k: stop after this long and store what was fetched")
    a.add_argument("--import", dest="imp", type=pathlib.Path, help="a folder holding Sharadar zips to store instead of downloading")
    x = a.parse_args()
    if x.what == "funds":
        print(yahoo.fetch())
    elif x.what == "crosslist":
        print(crosslist.fetch())
    elif x.what == "crypto":
        print(crypto_stocks.fetch())
    elif x.what == "options":
        print(options.fetch([t.strip().upper() for t in x.tickers.split(",") if t.strip()] or None))
    elif x.what == "perps":
        print(crypto_perps.fetch())
    elif x.what == "factors":
        print(french.fetch())
    elif x.what == "bonds":
        print(nport.fetch())
    elif x.what == "8k":
        print(sec8k.fetch(x.days, x.minutes) or "nothing new")
    elif x.what == "form4":
        print(form4.fetch(x.minutes) or "nothing new")
    elif x.what == "short":
        print(finra.fetch() or "nothing new")
    elif x.what == "congress":
        print(congress.fetch() or "nothing new")
    elif x.what == "predictions":
        print(predictions.fetch())
    else:
        tables = [t.strip().upper() for t in x.tables.split(",") if t.strip()]
        if bad := set(tables) - set(sharadar.TABLES):
            sys.exit(f"unknown tables {sorted(bad)}; the app reads {sharadar.TABLES}")
        captured = stockapp.captured_now()
        if x.imp:
            for t in tables:
                src = x.imp / f"{t.lower()}.zip"
                if not src.is_file():
                    sys.exit(f"no {src}")
                print(stockapp.ingest(src, "sharadar", captured, link=True))
            return
        if x.daily:
            print(stockapp.RAW / sharadar.DATASET / sharadar.fetch_recent(x.via))
            return
        print(stockapp.RAW / sharadar.DATASET / sharadar.fetch(tables, x.via))


if __name__ == "__main__":
    main()
