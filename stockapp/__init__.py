"""Paths and the raw-data store shared by every script.

Data lives under DATA_DIR (default ./data, or the STOCK_APP_DATA environment variable):
    data/raw/<dataset>/<UTC time>/      what a source served, exactly as served; written once, read-only, with manifest.json
    data/derived/...                    everything worked out from raw; regenerable, safe to delete

Raw files are never edited. A new fetch is a new folder; the builders read the newest folder of each dataset.
"""
import datetime as dt
import hashlib
import json
import os
import pathlib
import shutil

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
    m["files"][src.name] = {"source": str(src), "sha256": digest, "copied_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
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
