"""Daily ship traffic through the world's maritime chokepoints, from IMF PortWatch's public ArcGIS feed (free, no key).

    fetch()          one compact snapshot into raw/chokepoints/<UTC time>/chokepoints.json.gz: for every chokepoint the
                     daily number of ships by type and the estimated cargo volume, for the last two years. The feed is
                     pulled newest first; a page that fails after the first keeps what already arrived and notes the error.
    parse_rows()     compact rows from the feed's features.
    CHOKEPOINTS      the chokepoint ids and names the feed carries, in the order the pages show them.

A snapshot is written once with a manifest (stockapp.store_bytes); old folders are never touched. Nothing is stored when
the feed answers with no rows.
"""
import datetime as dt
import gzip
import json
import math
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

import stockapp

DATASET = "chokepoints"
FILE = "chokepoints.json.gz"
SOURCE = "IMF PortWatch"
URL = "https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/Daily_Chokepoints_Data/FeatureServer/0/query"
VERSION = 1
KEEP_DAYS = 2 * 366 + 45
PAGE = 10000                    # the feed's own limit a request; two years of all chokepoints is about 20,000 rows
FIELDS = ("date", "portid", "portname", "n_container", "n_dry_bulk", "n_general_cargo", "n_roro",
          "n_tanker", "n_cargo", "n_total", "capacity_tanker", "capacity_cargo", "capacity")
COUNTS = ("n_total", "n_tanker", "n_cargo", "n_container", "n_dry_bulk", "n_general_cargo", "n_roro")
CAPACITIES = ("capacity", "capacity_tanker", "capacity_cargo")

# the feed's chokepoints, in the order the page lists them: the oil routes first, then the rest alphabetically
CHOKEPOINTS = {
    "chokepoint6": "Strait of Hormuz",
    "chokepoint1": "Suez Canal",
    "chokepoint4": "Bab el-Mandeb Strait",
    "chokepoint2": "Panama Canal",
    "chokepoint5": "Malacca Strait",
    "chokepoint11": "Taiwan Strait",
    "chokepoint8": "Gibraltar Strait",
    "chokepoint3": "Bosporus Strait",
    "chokepoint7": "Cape of Good Hope",
    "chokepoint9": "Dover Strait",
    "chokepoint25": "Balabac Strait",
    "chokepoint26": "Bering Strait",
    "chokepoint17": "Bohai Strait",
    "chokepoint12": "Korea Strait",
    "chokepoint15": "Lombok Strait",
    "chokepoint14": "Luzon Strait",
    "chokepoint21": "Magellan Strait",
    "chokepoint20": "Makassar Strait",
    "chokepoint27": "Mindoro Strait",
    "chokepoint24": "Mona Passage",
    "chokepoint16": "Ombai Strait",
    "chokepoint10": "Oresund Strait",
    "chokepoint19": "Sunda Strait",
    "chokepoint18": "Torres Strait",
    "chokepoint13": "Tsugaru Strait",
    "chokepoint23": "Windward Passage",
    "chokepoint22": "Yucatan Channel",
    "chokepoint28": "Kerch Strait",
}


def _number(v, integer: bool = False):
    if v is None or v == "" or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(x):
        return None
    return int(round(x)) if integer else x


def parse_rows(features: list) -> list[dict]:
    """Compact rows from the feed's feature list: dates, ids, ship counts and cargo volume; bad rows are left out."""
    out = []
    for f in features or []:
        a = f.get("attributes") if isinstance(f, dict) else None
        if not isinstance(a, dict):
            continue
        d, pid = a.get("date"), a.get("portid")
        if not isinstance(d, str) or len(d) < 10 or not isinstance(pid, str) or not pid:
            continue
        row = {"date": d[:10], "portid": pid, "portname": a.get("portname") if isinstance(a.get("portname"), str) else None}
        for k in COUNTS:
            row[k] = _number(a.get(k), integer=True)
        for k in CAPACITIES:
            row[k] = _number(a.get(k))
        if row["n_total"] is None:                  # a row with no ship count says nothing
            continue
        out.append(row)
    return out


def _read(params: dict, timeout: float) -> dict:
    url = URL + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 stock-app shipping fetch"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read().decode("utf-8", "replace")
    except urllib.error.URLError as e:
        if "CERTIFICATE_VERIFY_FAILED" not in str(e):
            raise
        try:
            import certifi
        except ImportError:
            raise
        ctx = ssl.create_default_context(cafile=certifi.where())
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
            body = r.read().decode("utf-8", "replace")
    payload = json.loads(body)
    if not isinstance(payload, dict) or payload.get("error"):
        raise RuntimeError(f"PortWatch answered with an error: {(payload or {}).get('error') if isinstance(payload, dict) else payload}")
    return payload


def get_rows(today: dt.date | None = None, retries: int = 2, timeout: float = 30.0, page: int = PAGE,
             errors: list | None = None) -> list[dict]:
    """Rows from the last two years of daily chokepoint data, newest first. Retries transient errors; if a later page fails
    the rows already fetched are kept and the failure is added to `errors`. A failure on the first page raises."""
    today = today or dt.datetime.now(dt.timezone.utc).date()
    cutoff = (today - dt.timedelta(days=KEEP_DAYS)).isoformat()
    rows, offset, pages = [], 0, 0
    while pages < 100:
        pages += 1
        params = {"where": f"date >= '{cutoff}'", "outFields": ",".join(FIELDS), "returnGeometry": "false",
                  "orderByFields": "date DESC, portid ASC", "resultRecordCount": str(page), "resultOffset": str(offset), "f": "json"}
        payload, last = None, None
        for attempt in range(retries + 1):
            try:
                payload = _read(params, timeout)
                break
            except Exception as e:              # noqa: BLE001 — retry network and feed errors alike
                last = e
                if attempt < retries:
                    time.sleep(0.5 * (attempt + 1))
        if payload is None:
            if offset == 0:
                raise RuntimeError(f"PortWatch: {last}")
            if errors is not None:
                errors.append(f"page at offset {offset}: {last}")
            break
        got = parse_rows(payload.get("features") or [])
        rows.extend(got)
        if len(got) < page:
            break
        offset += len(got)
    return rows


def compact(rows: list[dict]) -> dict:
    """{portid: {name, dates, n_total, n_tanker, n_cargo, capacity, ...}} with dates ascending, one entry per day."""
    by = {}
    for r in rows:
        by.setdefault(r["portid"], {})[r["date"]] = r
    out = {}
    order = {k: i for i, k in enumerate(CHOKEPOINTS)}
    for pid in sorted(by, key=lambda k: (order.get(k, len(order)), k)):
        days = [by[pid][d] for d in sorted(by[pid])]
        if not days:
            continue
        out[pid] = {"name": days[-1].get("portname") or CHOKEPOINTS.get(pid) or pid, "dates": [r["date"] for r in days],
                    **{k: [r.get(k) for r in days] for k in COUNTS + CAPACITIES}}
    return out


def fetch(captured: str | None = None, today: dt.date | None = None, retries: int = 2, timeout: float = 30.0) -> object:
    """Fetch the newest two years of chokepoint data into raw/chokepoints/<captured>/chokepoints.json.gz."""
    today = today or dt.datetime.now(dt.timezone.utc).date()
    captured = captured or stockapp.captured_now()
    errors: list = []
    rows = get_rows(today=today, retries=retries, timeout=timeout, errors=errors)
    if not rows:
        raise stockapp.Empty("PortWatch returned no chokepoint rows")
    chokepoints = compact(rows)
    if not chokepoints:
        raise stockapp.Empty("PortWatch returned no usable chokepoint rows")
    through = max(r["date"] for r in rows)
    payload = {"v": VERSION, "fetched": captured, "source": SOURCE, "through": through, "errors": errors, "chokepoints": chokepoints}
    raw = gzip.compress(json.dumps(payload, separators=(",", ":"), allow_nan=False).encode("utf-8"), mtime=0)
    folder = stockapp.store_bytes(raw, FILE, DATASET, captured).parent
    return folder
