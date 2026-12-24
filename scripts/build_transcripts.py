"""Recent earnings-call transcript links (stockapp/transcripts.py) added to each company's page data, after build_stock_pages.py.

    python scripts/build_transcripts.py      # adds "tr" to each data/derived/stock-lookup/site/<ticker>.json, and "transcripts" to its index.json

"tr": the latest 8 transcript links for the company, newest first: [date, title, link]. Only https links to the publisher's
transcript pages are kept and titles are capped, so the company files stay small. index.json "transcripts" is when the
snapshot was fetched. Without a stored snapshot transcripts are left out; the page says no earnings-call transcripts are on file.
"""
import gzip
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import stockapp  # noqa: E402
from stockapp import transcripts as source  # noqa: E402

DATA = stockapp.DERIVED / "stock-lookup"
RAW = stockapp.RAW
SITE = source.MAX_ITEMS


def snapshot() -> dict | None:
    """The newest stored transcript snapshot, or None when none is here yet."""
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
        if isinstance(r, dict):
            date, title, link = r.get("date"), r.get("title"), r.get("url")
        elif isinstance(r, list) and len(r) >= 3:
            date, title, link = r[:3]
        else:
            continue
        date = source.valid_date(date)
        link = link.strip() if isinstance(link, str) else ""
        if not date or not link.startswith("https://"):
            continue
        url = source.canonical_url(link)
        if not url:
            continue
        title = source.clean_text(title, source.TITLE_MAX)
        if not title:
            continue
        out.append([date, title, url])
    out.sort(key=lambda r: (r[0], r[1].casefold()), reverse=True)
    picked, seen = [], set()
    for row in out:
        k = row[2].lower()
        if k in seen:
            continue
        seen.add(k)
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
        print("no transcripts stored: transcripts left out")
        return
    got = snap.get("tickers") if isinstance(snap.get("tickers"), dict) else {}
    ix = json.loads(index.read_text())
    with_tr = 0
    for row in ix.get("list", []):
        t = row[0]
        p = site / f"{t}.json"
        if not p.is_file():
            continue
        c = json.loads(p.read_text())
        c["tr"] = clean = rows(got.get(t))
        p.write_text(json.dumps(c, separators=(",", ":"), allow_nan=False))
        with_tr += bool(clean)
    fetched = snap.get("fetched")
    if isinstance(fetched, str) and fetched:
        ix["transcripts"] = fetched
    index.write_text(json.dumps(ix, separators=(",", ":"), allow_nan=False))
    print(f"transcript links for {with_tr:,} of {len(ix.get('list', [])):,} companies, fetched {str(fetched or '')[:16].replace('T', ' ')}")


if __name__ == "__main__":
    main()
