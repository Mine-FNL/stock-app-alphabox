"""The data the live site is serving, so a push can put new pages up without building the data again (.github/workflows/deploy.yml).

    python scripts/live_data.py record <folder>   after a deploy: list every data file in it with its hash, on S3 beside the run log
    python scripts/live_data.py pull              bring that data down from the site into data/derived/, checking every hash
    python scripts/live_data.py same              does the site still serve what `pull` brought down? exit 1 if not

Every deploy replaces the whole site, and the data (about 1 GB) isn't in git. Taking it from the site itself means a deploy of new
pages can't put older data back. status.json is behind the Data page's password, so its copy comes from S3 too.
"""
import gzip
import hashlib
import pathlib
import subprocess
import sys
import tempfile
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import stockapp  # noqa: E402

FOLDERS = {"stock-data": "stock-lookup/site", "risk-data": "risk-page/site"}        # on the site -> under data/derived/
LIST = stockapp.DATA / "status" / "site-files.txt.gz"
SET = tomllib.loads((stockapp.ROOT / "settings.toml").read_text())
SHELF = f"{SET['bucket']}/stock-app/status/"


def aws(*a) -> None:
    subprocess.run(["aws", "s3", "cp", "--only-show-errors", "--region", SET["region"], *map(str, a)], check=True)


def digest(p: pathlib.Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def listing(folder: pathlib.Path) -> str:
    """One line a data file, "<sha256>  <path on the site>", in order of path."""
    files = sorted(str(p.relative_to(folder)) for d in FOLDERS for p in (folder / d).rglob("*") if p.is_file())
    with ThreadPoolExecutor(8) as pool:
        return "".join(f"{h}  {f}\n" for h, f in zip(pool.map(lambda f: digest(folder / f), files), files))


def wrong(text: str, folder: pathlib.Path) -> list[str]:
    """The listed files that are missing from the folder or differ from their hash."""
    rows = [x.split("  ", 1) for x in text.splitlines()]
    with ThreadPoolExecutor(8) as pool:
        ok = pool.map(lambda r: (folder / r[1]).is_file() and digest(folder / r[1]) == r[0], rows)
        return [r[1] for r, good in zip(rows, ok) if not good]


def download(files: list[str], folder: pathlib.Path) -> None:
    conf = "".join(f'url = "{SET["cloudflare_url"]}/{f}"\noutput = "{folder / f}"\n' for f in files)
    subprocess.run(["curl", "--silent", "--fail", "--compressed", "--create-dirs", "--parallel", "--parallel-max", "50", "--retry", "3", "--max-time", "120", "--config", "-"], input=conf.encode(), check=False)      # the hashes say what is still missing


def record(folder: pathlib.Path) -> None:
    LIST.parent.mkdir(parents=True, exist_ok=True)
    text = listing(folder)
    LIST.write_bytes(gzip.compress(text.encode(), mtime=0))
    if (folder / "status.json").is_file():
        aws(folder / "status.json", SHELF + "status.json")
    aws(LIST, SHELF + LIST.name)                                  # last: the list says the deploy is done
    print(f"recorded {text.count(chr(10))} data files")


def pull(tries: int = 6) -> None:
    LIST.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=stockapp.DATA) as tmp:
        tmp = pathlib.Path(tmp)
        for n in range(tries):                                   # another deploy landing meanwhile changes files and, soon after, the list
            aws(SHELF + LIST.name, LIST)
            text = gzip.decompress(LIST.read_bytes()).decode()
            todo = wrong(text, tmp)
            download(todo, tmp)
            left = wrong(text, tmp)
            print(f"{len(todo)} files asked for, {len(left)} not right yet", flush=True)
            if not left:
                break
            time.sleep(20)
        else:
            raise SystemExit(f"the site's data doesn't match its list, first {left[0]}: deploy the data by hand (make cloudflare) or run a refresh")
        keep = set(x.split("  ", 1)[1] for x in text.splitlines())
        for p in [p for p in tmp.rglob("*") if p.is_file() and str(p.relative_to(tmp)) not in keep]:
            p.unlink()
        for site, here in FOLDERS.items():
            to = stockapp.DERIVED / here
            if to.exists():
                raise SystemExit(f"{to} is already here: pull is for a fresh copy, and never replaces built data")
            to.parent.mkdir(parents=True, exist_ok=True)
            (tmp / site).rename(to)
    (stockapp.DERIVED / "status").mkdir(parents=True, exist_ok=True)
    aws(SHELF + "status.json", stockapp.DERIVED / "status/status.json")


def same() -> None:
    now = LIST.with_suffix(".now")
    aws(SHELF + LIST.name, now)
    if now.read_bytes() != LIST.read_bytes():
        raise SystemExit("the site's data changed while this was running")


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else ""
    if what == "record" and len(sys.argv) == 3:
        record(pathlib.Path(sys.argv[2]))
    elif what in ("pull", "same"):
        {"pull": pull, "same": same}[what]()
    else:
        sys.exit(__doc__)
