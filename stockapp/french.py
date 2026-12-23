"""Kenneth French's published daily factors (five factors, momentum and the T-bill rate), US, from July 1963. Free.

    fetch()         both zips into raw/french-factors/<UTC time>/, as served
    daily(folder)   one row per trading day, as fractions: MKT SMB HML RMW CMA MOM and RF (a day's T-bill return)

Rebuilt whole on each monthly update, so the last weeks are always missing. MKT is already over the T-bill rate.
-99.99 and -999 mean missing, never a return.
"""
import io
import pathlib
import urllib.request
import zipfile

import pandas as pd

import stockapp

URL = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/{name}.zip"
FILES = ("F-F_Research_Data_5_Factors_2x3_daily_CSV", "F-F_Momentum_Factor_daily_CSV")
DATASET = "french-factors"
NAMES = {"Mkt-RF": "MKT", "Mom": "MOM"}


def fetch() -> pathlib.Path:
    captured = stockapp.captured_now()
    for name in FILES:
        raw = urllib.request.urlopen(urllib.request.Request(URL.format(name=name), headers={"User-Agent": "Mozilla/5.0"}), timeout=120).read()
        if raw[:2] != b"PK":
            raise stockapp.Empty(f"{name}: not a zip")
        path = stockapp.store_bytes(raw, f"{name}.zip", DATASET, captured)
    return path.parent


def table(text: str) -> pd.DataFrame:
    """The daily table inside one file: a header starting with a comma, then rows starting with an eight-digit day."""
    lines = text.splitlines()
    top = next(i for i, x in enumerate(lines) if x.startswith(","))
    rows = [x for x in lines[top + 1:] if x[:8].isdigit()]
    d = pd.read_csv(io.StringIO("\n".join([lines[top]] + rows)), index_col=0, skipinitialspace=True)
    d.index = pd.to_datetime(d.index.astype(str))
    d.columns = [NAMES.get(c.strip(), c.strip()) for c in d.columns]
    return d.where(d > -99) / 100


def daily(folder) -> pd.DataFrame:
    parts = []
    for name in FILES:
        with zipfile.ZipFile(pathlib.Path(folder) / f"{name}.zip") as z:
            parts.append(table(z.read(z.namelist()[0]).decode("latin-1")))
    return parts[0].join(parts[1], how="inner").dropna()
