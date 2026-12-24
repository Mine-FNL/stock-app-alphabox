"""Which raw folders on S3 the build reads, so a pull downloads only those (scripts/sync_s3.sh pull calls this).

    python scripts/pick_raw.py <listing.txt>            print "<dataset>/<folder><TAB><file patterns>" for each folder to pull,
                                                        and write data/status/s3-raw.json (every folder on S3, for the Data page)
    python scripts/pick_raw.py <listing.txt> --prune    also delete local folders of those datasets that the build no longer reads

Crypto listings (raw/crypto-stocks/) are pulled like Yahoo's folders: the newest one only.

<listing.txt> is `aws s3 ls --recursive` of the DATASETS below under raw/. The rule is the builders'
(stockapp.sharadar_parts and stockapp.newest): for each Sharadar table, the newest snapshot holding the whole market (<table>.zip,
or the pages of a fetch whose requests.json gives "names" as a count), then every daily fetch after it that holds the table
(requests.json "since" names it, files <table>-delta*); for Yahoo (funds, fund facts, cross-listed companies, estimates, news, profiles),
crypto listings, options, perpetuals, prediction markets, French, the St. Louis Fed economy series (fred), Motley Fool transcript links
(transcripts), the world markets (yahoo-world) and congressional trading, the newest folder; for the SEC's bond data, the newest quarter of fund holdings and every
batch of term sheets (stockapp/nport.py); for its 8-Ks, every fetch's filings.jsonl.gz (stockapp/sec8k.py); for insider trading,
each quarter's data set and every recent.zip (stockapp/form4.py); for institutional holdings, the newest two Form 13F data sets
(stockapp/thirteenf.py); for FINRA's short selling, every fetch (stockapp/finra.py). Each Sharadar folder's requests.json must
already be here (the pull fetches them all first; they are small). --prune is for a throwaway copy such as the GitHub Actions
runner's: every file stays on S3, and nothing outside these datasets is touched.
"""
import json
import pathlib
import re
import shutil
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import stockapp  # noqa: E402
from stockapp import thirteenf  # noqa: E402

TABLES = ("tickers", "sf1", "sep", "daily", "events")
DATASETS = ("sharadar", "yahoo-risk-funds", "yahoo-funds", "yahoo-crosslist", "yahoo-estimates", "yahoo-news", "yahoo-profile", "crypto-stocks", "yahoo-options", "crypto-perps", "liquidation-heatmap", "prediction-markets", "french-factors", "fred", "transcripts", "chokepoints", "sec-nport", "sec-8k", "sec-form4", "sec-13f", "finra-short", "congress-trades", "yahoo-world")
SNAP = re.compile(r"\d{8}T\d{4}Z")


def listing(path: pathlib.Path) -> dict[str, dict[str, dict[str, int]]]:
    """{dataset: {folder: {file: size}}} from `aws s3 ls --recursive` lines: date time size raw/<dataset>/<folder>/<file>."""
    out: dict = {d: {} for d in DATASETS}
    for line in path.read_text().splitlines():
        parts = line.split(None, 3)
        if len(parts) != 4:
            continue
        key = parts[3].split("/")
        if len(key) == 4 and key[0] == "raw" and key[1] in out and SNAP.fullmatch(key[2]) and key[3]:
            out[key[1]].setdefault(key[2], {})[key[3]] = int(parts[2])
    return out


def requests(folder: str) -> dict:
    p = stockapp.RAW / "sharadar" / folder / "requests.json"
    try:
        return json.loads(p.read_text()) if p.is_file() else {}
    except ValueError:
        return {}


def whole(folder: str, files: dict[str, int], table: str) -> list[str]:
    """The patterns of `table`'s whole-market files in a snapshot, or [] when it has none."""
    if f"{table}.zip" in files:
        return [f"{table}.zip"]
    if isinstance(requests(folder).get("names"), int) and any(re.fullmatch(rf"{table}-\d+-p\d+\.csv", f) for f in files):
        return [f"{table}-[0-9][0-9][0-9]-p*.csv"]
    return []


def pick(s3: dict) -> dict[str, set[str]]:
    """{"<dataset>/<folder>": {patterns}} for every folder the build reads."""
    want: dict[str, set[str]] = {}
    sh = s3["sharadar"]
    for t in TABLES:
        full = next((f for f in sorted(sh, reverse=True) if whole(f, sh[f], t)), None)
        if full is None:
            continue
        want.setdefault(f"sharadar/{full}", set()).update(whole(full, sh[full], t))
        for f in sorted(x for x in sh if x > full):
            r = requests(f)
            if (r.get("since") or {}).get(t.upper()) and any(re.fullmatch(rf"{t}-delta(-\d+)?(-p\d+)?\.(csv|zip)", x) for x in sh[f]):
                want.setdefault(f"sharadar/{f}", set()).add(f"{t}-delta*")
    for d in ("yahoo-risk-funds", "yahoo-funds", "yahoo-crosslist", "yahoo-estimates", "yahoo-news", "yahoo-profile", "crypto-stocks", "yahoo-options", "crypto-perps", "liquidation-heatmap", "prediction-markets", "french-factors", "fred", "transcripts", "chokepoints", "congress-trades", "yahoo-world"):
        if s3[d]:
            want[f"{d}/{max(s3[d])}"] = {"*"}
    sec = s3["sec-nport"]
    if quarters := [(x, f) for f in sec for x in sec[f] if x.endswith("_nport.zip")]:
        want[f"sec-nport/{max(quarters)[1]}"] = {"*_nport.zip"}
    for f in sec:
        if "term-sheets.zip" in sec[f]:
            want.setdefault(f"sec-nport/{f}", set()).add("term-sheets.zip")
    for f in s3["sec-8k"]:                               # every 8-K fetch's records; the documents stay on S3
        if "filings.jsonl.gz" in s3["sec-8k"][f]:
            want[f"sec-8k/{f}"] = {"filings.jsonl.gz"}
    newest: dict[str, str] = {}                          # insider trading: each quarter's data set (its newest copy), and every batch of forms
    for f in sorted(s3["sec-form4"]):
        for x in s3["sec-form4"][f]:
            if x.endswith("_form345.zip"):
                newest[x] = f
            elif x == "recent.zip":
                want.setdefault(f"sec-form4/{f}", set()).add(x)
    for x, f in newest.items():
        want.setdefault(f"sec-form4/{f}", set()).add(x)
    best13: dict[str, str] = {}                          # institutional holdings: the newest two Form 13F data sets, for the latest quarter and the one before
    for f in sorted(s3["sec-13f"]):
        for x in s3["sec-13f"][f]:
            if x.endswith("_form13f.zip"):
                best13[x] = f
    for x, f in sorted(best13.items(), key=lambda kv: (thirteenf.start(kv[0]), kv[0]), reverse=True)[:2]:
        want.setdefault(f"sec-13f/{f}", set()).add(x)
    for f in s3["finra-short"]:                          # short selling: each fetch holds only dates not stored before
        want[f"finra-short/{f}"] = {"*"}
    for k in want:                                       # the small files that say what a folder is
        if k.startswith("sharadar/"):
            want[k] |= {"manifest.json", "requests.json"}
    return want


def main() -> None:
    s3 = listing(pathlib.Path(sys.argv[1]))
    want = pick(s3)
    out = stockapp.DATA / "status"
    out.mkdir(parents=True, exist_ok=True)
    (out / "s3-raw.json").write_text(json.dumps(s3, separators=(",", ":")))
    for k in sorted(want):
        print(f"{k}\t{' '.join(sorted(want[k]))}")
    if "--prune" in sys.argv[2:]:
        for d in DATASETS:
            for f in sorted((stockapp.RAW / d).glob("*/")):
                if SNAP.fullmatch(f.name) and f"{d}/{f.name}" not in want:
                    shutil.rmtree(f)
                    print(f"pruned {d}/{f.name} (still on S3)", file=sys.stderr)


if __name__ == "__main__":
    main()
