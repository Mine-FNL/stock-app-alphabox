"""Congressional share trading: the periodic transaction reports members of the House and Senate file under the STOCK Act.

    fetch()     into raw/congress-trades/<UTC time>/:
                    events-<year>.parquet   one row per reported transaction, by the year it was disclosed: member, chamber,
                                            transaction date, ticker, asset, buy or sell, the disclosed dollar range, owner
                                            (self, spouse, joint, dependent child), the public disclosure date and the filing link
                    meta.json               the dataset version and files, so an unchanged dataset is not stored again
    events()    every stored transaction, current versions only, members of Congress only

The raw disclosures come from the official House Clerk and Senate eFD systems; this reads the free, audited mirror published at
huggingface.co/datasets/austin-starks/congressional-stock-trades (stockapp/congress.py). Free, no key. Amounts are ranges, not
exact dollars, and a report may be filed up to 45 days after the trade.
"""
import json
import pathlib
import re
import time
import urllib.parse

import requests

import stockapp

DATASET = "congress-trades"
DATASET_ID = "austin-starks/congressional-stock-trades"
API = f"https://huggingface.co/api/datasets/{DATASET_ID}"
RESOLVE = f"https://huggingface.co/datasets/{DATASET_ID}/resolve/main/"
TREE = f"{API}/tree/main/data/political_trade_events"
COLS = ["eventId", "chamber", "displayName", "memberId", "owner", "action", "partialSale", "transactionDate", "filed",
        "ticker", "assetDescription", "amountLow", "amountHigh", "sourceUrl"]


def get(url: str, tries: int = 3) -> bytes:
    """The URL's bytes, retried on a transient failure."""
    for attempt in range(tries):
        try:
            r = requests.get(url, headers={"User-Agent": "stock-app/1.0 (+https://stock-app.tmp-r-9-u-y0.workers.dev)"}, timeout=90)
            r.raise_for_status()
            return r.content
        except Exception:
            if attempt == tries - 1:
                raise
            time.sleep(3 * (attempt + 1))
    raise stockapp.Empty(f"no answer from {url}")


def folders() -> list[pathlib.Path]:
    return sorted(p for p in (stockapp.RAW / DATASET).glob("*/") if p.is_dir())


def meta(folder: pathlib.Path) -> dict:
    p = folder / "meta.json"
    try:
        return json.loads(p.read_text()) if p.is_file() else {}
    except (OSError, ValueError):
        return {}


def stored_sha() -> str | None:
    """The dataset version of the newest complete stored copy, if any."""
    for f in reversed(folders()):
        m = meta(f)
        if m.get("sha") and m.get("complete"):
            return m["sha"]
    return None


def fetch(force: bool = False) -> pathlib.Path | None:
    """Store the newest dataset if its version changed; None when what is stored is already current."""
    captured = stockapp.captured_now()
    info = json.loads(get(API))
    sha = info.get("sha")
    if not force and sha and sha == stored_sha():
        print(f"congressional trades unchanged at {sha[:12]}")
        return None
    tree = json.loads(get(TREE))
    files = []
    for entry in tree:
        path = entry.get("path") or ""
        m = re.search(r"(\d{4})-\d+-of-\d+\.parquet$", path)
        if m:
            files.append((int(m[1]), path))
    files.sort()
    if not files:
        raise stockapp.Empty("no congressional trade files listed")
    folder = stockapp.RAW / DATASET / captured
    got, failed = [], []
    for year, path in files:
        try:
            b = get(RESOLVE + urllib.parse.quote(path))
            p = stockapp.store_bytes(b, f"events-{year}.parquet", DATASET, captured)
            got.append(p.name)
        except Exception as e:  # noqa: BLE001: one bad year leaves the others usable
            failed.append(path)
            print(f"  {year}: {type(e).__name__} {e}", flush=True)
    if not got:
        raise stockapp.Empty("no congressional trade files could be fetched")
    complete = not failed and len(got) == len(files)
    stockapp.store_bytes(json.dumps({"sha": sha, "at": captured, "last_modified": info.get("lastModified"),
                                     "files": got, "complete": complete}, indent=2).encode(), "meta.json", DATASET, captured)
    print(f"{len(got)} years of congressional trades stored" + (f", {len(failed)} failed" if failed else ""))
    return folder


def events():
    """Every current reported transaction by a member of Congress, oldest first, with dates as YYYY-MM-DD."""
    import pandas as pd
    src = None
    for f in reversed(folders()):
        if list(f.glob("events-*.parquet")):
            src = f
            break
    if src is None:
        return pd.DataFrame(columns=COLS)
    parts = [pd.read_parquet(p) for p in sorted(src.glob("events-*.parquet"))]
    d = pd.concat(parts, ignore_index=True)
    # point-in-time tables keep every amended version; the current version is the one not superseded
    if "supersededAt" in d:
        d = d[d.supersededAt.isna()]
    if "identitySource" in d:
        d = d[d.identitySource.isin(["legislators", "override"])]
    if d.empty:
        return pd.DataFrame(columns=COLS)
    out = pd.DataFrame(index=d.index)
    out["eventId"] = d.eventId.astype(str)
    out["chamber"] = d.chamber.astype(str).str.lower()
    out["displayName"] = d.displayName.fillna("").astype(str)
    out["memberId"] = d.memberId.fillna("").astype(str)
    out["owner"] = d.owner.fillna("not_indicated").astype(str).str.lower()
    out["action"] = d.action.fillna("unmarked").astype(str).str.lower()
    out["partialSale"] = d.partialSale.fillna(False).astype(bool) if "partialSale" in d else False
    out["transactionDate"] = pd.to_datetime(d.transactionDate, errors="coerce")
    out["filed"] = pd.to_datetime(d.availableAt, errors="coerce")
    out["ticker"] = d.ticker.fillna("").astype(str).str.strip().str.upper()
    out["assetDescription"] = d.assetDescription.fillna("").astype(str)
    out["amountLow"] = pd.to_numeric(d.amountLow, errors="coerce")
    out["amountHigh"] = pd.to_numeric(d.amountHigh, errors="coerce")
    out["sourceUrl"] = d.sourceUrl.fillna("").astype(str) if "sourceUrl" in d else ""
    out = out.dropna(subset=["transactionDate", "filed"])
    return out.sort_values(["transactionDate", "filed"]).reset_index(drop=True)
