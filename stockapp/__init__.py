"""Paths and the raw-data store shared by every script.

Data lives under DATA_DIR (default ./data, or the STOCK_APP_DATA environment variable):
    data/raw/<dataset>/<UTC time>/      what a source served, exactly as served; written once, read-only, with manifest.json
    data/derived/...                    everything worked out from raw; regenerable, safe to delete

Raw files are never edited. A new fetch is a new folder; the builders read the newest folder of each dataset (for Sharadar, the
newest that holds the whole market for a table: sharadar_files()).
"""
import datetime as dt
import hashlib
import json
import os
import pathlib
import re
import shutil
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = pathlib.Path(os.environ.get("STOCK_APP_DATA", ROOT / "data")).expanduser().resolve()
RAW, DERIVED = DATA / "raw", DATA / "derived"


class Empty(ValueError):
    """A source answered with nothing. Better no data than a wrong page built on missing data."""


def captured_now() -> str:
    """The snapshot folder name for a fetch now: one folder per run."""
    return dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%MZ")


def sha256(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def ingest(src: pathlib.Path, dataset: str, captured: str, link: bool = False) -> pathlib.Path:
    """Put a file into raw/<dataset>/<captured>/ and record where it came from. Same bytes again: nothing happens.
    Different bytes under the same name: refused, so a stored input never changes underneath a build.
    link=True hard-links instead of copying (same disk only), for importing large files you already hold."""
    src = pathlib.Path(src).expanduser().resolve()
    folder = RAW / dataset / captured
    dest = folder / src.name
    digest = sha256(src)
    if dest.exists():
        if sha256(dest) != digest:
            raise FileExistsError(f"{dest} exists with different bytes; fetch again under a new folder")
        return dest
    folder.mkdir(parents=True, exist_ok=True)
    if link:
        try:
            os.link(src, dest)
        except OSError:
            shutil.copy2(src, dest)
    else:
        shutil.copy2(src, dest)
        dest.chmod(0o444)
    mpath = folder / "manifest.json"
    m = json.loads(mpath.read_text()) if mpath.is_file() else {"files": {}}
    m["files"][src.name] = {"source": str(src), "sha256": digest,
                            "fetched_at": dt.datetime.fromtimestamp(dest.stat().st_mtime, dt.timezone.utc).isoformat(), "copied_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
    mpath.write_text(json.dumps(m, indent=2))
    return dest


def store_bytes(raw: bytes, filename: str, dataset: str, captured: str) -> pathlib.Path:
    """Write bytes a source served straight into the raw store."""
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        p = pathlib.Path(tmp) / filename
        p.write_bytes(raw)
        return ingest(p, dataset, captured)


def newest(pattern: str) -> pathlib.Path:
    """The newest raw file matching pattern (e.g. "sharadar/*/sep.zip"); folder names sort by time."""
    found = sorted(RAW.glob(pattern))
    if not found:
        raise SystemExit(f"no {RAW / pattern}: fetch it first (see README.md, 'Get the data')")
    return found[-1]


def log(path: pathlib.Path, line: dict) -> None:
    """One line of a fetch log. A log that can't be written never stops a fetch: it is evidence, not a gate."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a") as f:
            f.write(json.dumps(line, default=str) + "\n")
    except OSError:
        pass


def sharadar_files(table: str) -> list[pathlib.Path]:
    """The raw files of one Sharadar table (tickers, sf1, sep, daily, events) in the newest snapshot holding the whole market:
    <table>.zip, or <table>-NNN-pNN.csv pages that the snapshot's requests.json lists from a whole-market fetch ("names" a count).
    The trading project's S&P 500-only snapshots page their files the same way but list names, so they are never picked."""
    for folder in sorted((RAW / "sharadar").glob("*/"), reverse=True):
        whole = folder / f"{table}.zip"
        if whole.is_file():
            return [whole]
        req = folder / "requests.json"
        if req.is_file():
            r = json.loads(req.read_text())
            if isinstance(r.get("names"), int):
                pages = sorted(folder / f["file"] for f in r["files"] if re.fullmatch(rf"{table}-\d+-p\d+\.csv", f["file"]))
                if pages:
                    if missing := [p.name for p in pages if not p.is_file()]:
                        raise SystemExit(f"{folder} lacks {len(missing)} {table} pages, first {missing[0]}: scripts/sync_s3.sh pull")
                    return pages
    raise SystemExit(f"no Sharadar {table} in {RAW / 'sharadar'}: fetch it first (see README.md, 'Get the data')")


def csv_streams(files: list[pathlib.Path]):
    """(column names, stream past the header) for each raw file, zip or CSV page; a page without rows is skipped."""
    for p in files:
        if p.suffix == ".zip":
            z = zipfile.ZipFile(p)
            (inner,) = [n for n in z.namelist() if n.lower().endswith(".csv")]
            f = z.open(inner)
        else:
            z, f = None, open(p, "rb")
        try:
            cols = f.readline().decode().strip().split(",")
            if f.peek(1):
                yield cols, f
        finally:
            f.close()
            if z:
                z.close()


def sharadar_parts(table: str) -> list[dict]:
    """The newest full snapshot of a table, then every daily fetch after it that holds the table (scripts/fetch.py sharadar
    --daily), oldest first: [{"folder", "files", "since"}], since None for the full one. A daily fetch counts only while the days
    chain: it must start on or before the day the source before it was fetched, so no gap is ever papered over."""
    files = sharadar_files(table)
    parts = [{"folder": files[0].parent, "files": files, "since": None}]
    for folder in sorted(p for p in (RAW / "sharadar").glob("*/") if p.name > files[0].parent.name):
        req = folder / "requests.json"
        if not req.is_file():
            continue
        r = json.loads(req.read_text())
        since = (r.get("since") or {}).get(table.upper())
        delta = sorted(folder / f["file"] for f in r.get("files", []) if re.fullmatch(rf"{table}-delta(-\d+)?(-p\d+)?\.(csv|zip)", f["file"]))
        if not since or not delta:
            continue
        before = parts[-1]["folder"].name
        if since > f"{before[:4]}-{before[4:6]}-{before[6:8]}":
            print(f"warning: {folder.name} starts {table} on {since}, after {before} was fetched; newer daily fetches are left out")
            break
        if missing := [p.name for p in delta if not p.is_file()]:
            raise SystemExit(f"{folder} lacks {len(missing)} {table} files, first {missing[0]}: scripts/sync_s3.sh pull")
        parts.append({"folder": folder, "files": delta, "since": since})
    return parts
