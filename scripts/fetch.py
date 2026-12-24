"""Fetch the app's data into data/raw/. Each run writes a new dated folder; nothing already stored is changed.

    python scripts/fetch.py sharadar [--via sharadar|nasdaq] [--tables SEP,DAILY]   # paid: needs NASDAQ_DATA_LINK_API_KEY in the shell
    python scripts/fetch.py sharadar --daily                                         # paid: TICKERS, plus the last week or so of SEP and DAILY
    python scripts/fetch.py sharadar --import /path/to/zips                          # zips you already hold (tickers.zip, sf1.zip, ...)
    python scripts/fetch.py funds                                                    # Yahoo: the ~125 funds and coins, free
    python scripts/fetch.py fundsmeta                                                # Yahoo: fees, size, holdings and facts for the 122 funds, free
    python scripts/fetch.py crosslist                                                # Yahoo: companies listed on more than one exchange, free
    python scripts/fetch.py crypto                                                   # Hyperliquid, xStocks, OKX, Binance: crypto listings of US stocks, free
    python scripts/fetch.py options [--tickers AAPL,MSFT]                              # Yahoo option chains for the Options screen, free
    python scripts/fetch.py perps                                                    # OKX and Hyperliquid stock perpetuals and recent liquidations, free
    python scripts/fetch.py heatmap [--tickers AAPL,MSFT]                            # stock perpetuals on 8 crypto venues and Yahoo float shares, free
    python scripts/fetch.py factors                                                  # Kenneth French's daily factors, free
    python scripts/fetch.py world                                                    # Yahoo: world markets, the dollar, Treasury yields and commodities, free
    python scripts/fetch.py tape [--days 5]                                          # Unusual Whales public option prints, one parquet a session, free
    python scripts/fetch.py bonds                                                    # the SEC's fund holdings, free: needs SEC_CONTACT, an email address
    python scripts/fetch.py 8k [--days 365] [--minutes 100]                          # the SEC's 8-Ks not stored yet, free: needs SEC_CONTACT
    python scripts/fetch.py form4 [--minutes 100]                                    # insider trading (Form 4) not stored yet, free: needs SEC_CONTACT
    python scripts/fetch.py 13f                                                      # institutional holdings (Form 13F) data sets not stored yet, free: needs SEC_CONTACT
    python scripts/fetch.py short                                                    # FINRA short interest and short volume not stored yet, free
    python scripts/fetch.py congress                                                 # House and Senate share disclosures, free
    python scripts/fetch.py predictions                                              # Kalshi and Polymarket next-results markets, free
    python scripts/fetch.py estimates [--workers 6] [--limit N] [--minutes 100]      # Yahoo: analyst estimates, ratings, price targets and event dates, free
    python scripts/fetch.py estimates --tickers AAPL,MSFT                             # only these (for a quick check)
    python scripts/fetch.py news [--tickers AAPL,MSFT] [--limit N]                   # Yahoo: recent company headlines, free
    python scripts/fetch.py profile                                                  # Yahoo: company profiles for every listed stock, free
    python scripts/fetch.py economy                                                  # St. Louis Fed public CSV downloads: US rates, inflation, jobs and growth, free
    python scripts/fetch.py transcripts [--tickers AAPL,MSFT] [--limit N] [--workers 5]  # Motley Fool: earnings-call transcript links, free
    python scripts/fetch.py chokepoints                                              # IMF PortWatch: daily ship traffic through major chokepoints, free

The whole Sharadar set is a few GB and takes a while (SEP alone is about 1 GB zipped). It is fetched the trading project's way
(stockapp/sharadar.py): each table whole, or in pages of 30 tickers if Sharadar refuses that.
"""
import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import stockapp  # noqa: E402
from stockapp import chokepoints, congress, crosslist, crypto_perps, crypto_stocks, economy, estimates, finra, form4, french, fundsmeta, liquidation_heatmap, news, nport, options, predictions, profile, sec8k, sharadar, tape, thirteenf, transcripts, world, yahoo  # noqa: E402


def main() -> None:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("what", choices=("sharadar", "funds", "fundsmeta", "crosslist", "crypto", "options", "perps", "heatmap", "factors", "bonds", "8k", "form4", "13f", "short", "congress", "predictions", "estimates", "news", "profile", "economy", "transcripts", "chokepoints", "world", "tape"))
    a.add_argument("--via", default="sharadar", choices=sorted(sharadar.ROUTES))
    a.add_argument("--tables", default=",".join(sharadar.TABLES))
    a.add_argument("--daily", action="store_true", help="TICKERS whole, plus SEP and DAILY rows from a week before the newest stored")
    a.add_argument("--days", type=int, default=365, help="8k: how far back to look for 8-Ks not stored yet")
    a.add_argument("--minutes", type=float, default=100, help="8k, form4, estimates: stop after this long and store what was fetched")
    a.add_argument("--workers", type=int, default=6, help="estimates, transcripts: concurrent requests")
    a.add_argument("--limit", type=int, default=0, help="estimates, news, transcripts: only the first N tickers (0 means all)")
    a.add_argument("--tickers", default="", help="estimates, news, transcripts: only these tickers, comma-separated")
    a.add_argument("--import", dest="imp", type=pathlib.Path, help="a folder holding Sharadar zips to store instead of downloading")
    x = a.parse_args()
    if x.what == "funds":
        print(yahoo.fetch())
    elif x.what == "fundsmeta":
        print(fundsmeta.fetch())
    elif x.what == "crosslist":
        print(crosslist.fetch())
    elif x.what == "crypto":
        print(crypto_stocks.fetch())
    elif x.what == "options":
        print(options.fetch([t.strip().upper() for t in x.tickers.split(",") if t.strip()] or None))
    elif x.what == "perps":
        print(crypto_perps.fetch())
    elif x.what == "heatmap":
        tickers = [t.strip().upper() for t in x.tickers.split(",") if t.strip()] or None
        print(liquidation_heatmap.fetch(tickers=tickers))
    elif x.what == "factors":
        print(french.fetch())
    elif x.what == "world":
        print(world.fetch())
    elif x.what == "tape":
        tape.fetch(days=5 if x.days == 365 else x.days)        # --days 365 is the 8-K default; the tape fetches 5 sessions
    elif x.what == "bonds":
        print(nport.fetch())
    elif x.what == "8k":
        print(sec8k.fetch(x.days, x.minutes) or "nothing new")
    elif x.what == "form4":
        print(form4.fetch(x.minutes) or "nothing new")
    elif x.what == "13f":
        print(thirteenf.fetch() or "nothing new")
    elif x.what == "short":
        print(finra.fetch() or "nothing new")
    elif x.what == "congress":
        print(congress.fetch() or "nothing new")
    elif x.what == "predictions":
        print(predictions.fetch())
    elif x.what == "estimates":
        tickers = [t.strip() for t in x.tickers.split(",") if t.strip()] or None
        print(estimates.fetch(tickers=tickers, workers=x.workers, limit=x.limit or None, minutes=x.minutes))
    elif x.what == "news":
        tickers = [t.strip() for t in x.tickers.split(",") if t.strip()] or None
        print(news.fetch(tickers, limit=x.limit))
    elif x.what == "profile":
        print(profile.fetch())
    elif x.what == "economy":
        print(economy.fetch())
    elif x.what == "transcripts":
        tickers = [t.strip() for t in x.tickers.split(",") if t.strip()] or None
        print(transcripts.fetch(tickers=tickers, workers=x.workers, limit=x.limit or None))
    elif x.what == "chokepoints":
        print(chokepoints.fetch())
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
