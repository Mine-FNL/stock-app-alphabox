"""Fetch the app's data into data/raw/. Each run writes a new dated folder; nothing already stored is changed.

    python scripts/fetch.py sharadar [--via sharadar|nasdaq] [--tables SEP,DAILY]   # paid: needs SHARADAR_API_KEY in the shell
    python scripts/fetch.py sharadar --import /path/to/zips                          # zips you already hold (tickers.zip, sf1.zip, ...)
    python scripts/fetch.py funds                                                    # Yahoo: the ~125 funds and coins, free
    python scripts/fetch.py factors                                                  # Kenneth French's daily factors, free

The whole Sharadar set is a few GB and takes a while (SEP alone is about 2 GB zipped).
"""
import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import stockapp  # noqa: E402
from stockapp import french, sharadar, yahoo  # noqa: E402


def main() -> None:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("what", choices=("sharadar", "funds", "factors"))
    a.add_argument("--via", default="sharadar", choices=sorted(sharadar.ROUTES))
    a.add_argument("--tables", default=",".join(sharadar.TABLES))
    a.add_argument("--import", dest="imp", type=pathlib.Path, help="a folder holding Sharadar zips to store instead of downloading")
    x = a.parse_args()
    if x.what == "funds":
        print(yahoo.fetch())
    elif x.what == "factors":
        print(french.fetch())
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
        k = sharadar.key()
        for t in tables:
            print(f"{t}: downloading...", flush=True)
            print(stockapp.store_bytes(sharadar.bulk(t, x.via, k), f"{t.lower()}.zip", "sharadar", captured), flush=True)


if __name__ == "__main__":
    main()
