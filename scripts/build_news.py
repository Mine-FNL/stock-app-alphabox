"""Recent company news headlines (stockapp/news.py) added to each company's page data, after build_stock_pages.py.

    python scripts/build_news.py      # adds "news" to each data/derived/stock-lookup/site/<ticker>.json, and "news" to its index.json

"news": the latest 20 headlines for the company, newest first: [published UTC, title, publisher, link]. Only http(s) links
are kept and text is capped, so the company files stay small. index.json "news" is when the snapshot was fetched. Without a
stored snapshot news is left out; the page says no recent news is on file.
"""
import gzip
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import stockapp  # noqa: E402
from stockapp import news as source  # noqa: E402

DATA = stockapp.DERIVED / "stock-lookup"
RAW = stockapp.RAW
SITE = 20
ISO = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")


def snapshot() -> dict | None:
    """The newest stored news snapshot, or None when none is here yet."""
    files = sorted((RAW / source.DATASET).glob(f"*/{source.FILE}"))
    if not files:
        return None
    try:
        with gzip.open(files[-1], "rt", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        raise SystemExit(f"can't read {files[-1]}: {e}")
    return data if isinstance(data, dict) else None


def rows(items) -> list[list[str]]:
    """Valid, deduplicated rows from a snapshot's company list, newest first, at most SITE, short text."""
    out = []
    for r in items if isinstance(items, list) else []:
        if not isinstance(r, list) or len(r) < 4:
            continue
        when, title, publisher, link = r[:4]
        if not isinstance(when, str) or not ISO.fullmatch(when.strip()):
            continue
        title = source.clean_text(title, source.TITLE_MAX)
        link = source.safe_link(link)
        if not title or not link:
            continue
        publisher = source.clean_text(publisher if isinstance(publisher, str) else "", source.PUBLISHER_MAX)
        out.append([when.strip(), title, publisher, link])
    out.sort(key=lambda r: (r[0], r[1]), reverse=True)
    picked, seen = [], set()
    for row in out:
        keys = ("link:" + row[3].lower(), "title:" + re.sub(r"[^a-z0-9]+", " ", row[1].lower()).strip())
        if any(k in seen for k in keys):
            continue
        seen.update(keys)
        picked.append(row)
        if len(picked) >= SITE:
            break
    return picked


def main() -> None:
    site = DATA / "site"
    index = site / "index.json"
    if not index.is_file():
        print("no company pages built: run scripts/build_stock_pages.py first")
        return
    snap = snapshot()
    if snap is None:
        print("no news stored: news left out")
        return
    got = snap.get("tickers") if isinstance(snap.get("tickers"), dict) else {}
    ix = json.loads(index.read_text())
    with_news = 0
    for row in ix.get("list", []):
        t = row[0]
        p = site / f"{t}.json"
        if not p.is_file():
            continue
        c = json.loads(p.read_text())
        c["news"] = clean = rows(got.get(t))
        p.write_text(json.dumps(c, separators=(",", ":"), allow_nan=False))
        with_news += bool(clean)
    fetched = snap.get("fetched")
    if isinstance(fetched, str) and fetched:
        ix["news"] = fetched
    index.write_text(json.dumps(ix, separators=(",", ":"), allow_nan=False))
    print(f"news for {with_news:,} of {len(ix.get('list', [])):,} companies, fetched {str(fetched or '')[:16].replace('T', ' ')}")


if __name__ == "__main__":
    main()
