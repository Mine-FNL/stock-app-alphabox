"""Earnings-call transcript links: quote page parsing, links, sorting, fetch partial results, build output, pull rule and screen."""
import datetime as dt
import gzip
import importlib.util
import json
import pathlib
import subprocess
import threading
import urllib.error
import zipfile

import pytest

from stockapp import transcripts

ROOT = pathlib.Path(__file__).resolve().parents[1]


def path(date, slug):
    return f"/earnings/call-transcripts/{date.replace('-', '/')}/{slug}/"


def anchor(label, href):
    return f'<a href="{href}">{label}</a>'


def flight(items):
    """A quote page fragment shaped like the site's embedded (escaped JSON) transcript list."""
    parts = []
    for date, slug, headline in items:
        h = f',\\"headline\\":\\"{headline}\\"' if headline is not None else ""
        parts.append(f'{{\\"uuid\\":\\"id\\",\\"path\\":\\"{path(date, slug)}\\"{h},'
                     f'\\"links\\":{{\\"presentation\\":\\"https://www.fool.com{path(date, slug)}\\"}}}}')
    return '<script>self.__next_f.push([1,"{\\"transcripts\\":[' + ",".join(parts) + ']}"])</script>'


FIXTURE = "".join([
    anchor("Apple (AAPL) Q4 2026 Earnings Call Transcript", "https://www.fool.com" + path("2026-11-02", "apple-aapl-q4-2026-earnings-call-transcript")),
    anchor("Apple (AAPL) Q3 2026 &amp; Q4 call", path("2026-08-07", "apple-aapl-q3-2026-earnings-call-transcript")),
    anchor("Duplicate Apple Q4", "https://www.fool.com" + path("2026-11-02", "apple-aapl-q4-2026-earnings-call-transcript")),
    anchor("Apple Q4 duplicate", "/earnings/call-transcripts/2026/11/02/apple-aapl-q4-2026-earnings-call-transcript"),
    anchor("Quote page", "/quote/nasdaq/aapl/"),
    anchor("Other site", "https://example.com" + path("2026-11-02", "apple-aapl-q4-2026-earnings-call-transcript")),
    anchor("Bad date", path("2026/13/40", "bad-date")),
    anchor("Bad scheme", "javascript:alert(1)"),
    anchor("Relative transcript", path("2025-10-31", "apple-q4-2025-earnings-call-transcript")),
    flight([("2026-10-27", "coca-cola-ko-q3-2026-earnings-call-transcript", "Coca-Cola (KO) Q3 2026 Earnings Call Transcript"),
            ("2026-08-07", "apple-aapl-q3-2026-earnings-call-transcript", "Apple (AAPL) Q3 2026 Earnings Call Transcript"),
            ("2026-04-28", "coca-cola-ko-q1-2026-earnings-transcript", "Coca-Cola (KO) Q1 2026 Earnings Transcript"),
            ("2026-02-10", "coca-cola-ko-q4-2025-earnings-call-transcript", "Coca-Cola (KO) Q4 2025 Earnings Call Transcript"),
            ("2025-10-27", "some-company-q3-2025-earnings-call-transcript", None)]),
])


def load_script(name):
    spec = importlib.util.spec_from_file_location(name.replace(".py", ""), ROOT / "scripts" / name)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_parse_anchors_and_embedded_json_links_dates_dedupe(tmp_path):
    rows = transcripts.parse(FIXTURE)
    urls = [r[2] for r in rows]
    assert urls == [
        "https://www.fool.com" + path("2026-11-02", "apple-aapl-q4-2026-earnings-call-transcript"),
        "https://www.fool.com" + path("2026-10-27", "coca-cola-ko-q3-2026-earnings-call-transcript"),
        "https://www.fool.com" + path("2026-08-07", "apple-aapl-q3-2026-earnings-call-transcript"),
        "https://www.fool.com" + path("2026-04-28", "coca-cola-ko-q1-2026-earnings-transcript"),
        "https://www.fool.com" + path("2026-02-10", "coca-cola-ko-q4-2025-earnings-call-transcript"),
        "https://www.fool.com" + path("2025-10-31", "apple-q4-2025-earnings-call-transcript"),
        "https://www.fool.com" + path("2025-10-27", "some-company-q3-2025-earnings-call-transcript"),
    ]
    assert [r[0] for r in rows] == sorted([r[0] for r in rows], reverse=True)
    assert rows[0][1] == "Apple (AAPL) Q4 2026 Earnings Call Transcript"         # anchor title wins
    assert rows[2][1] == "Apple (AAPL) Q3 2026 & Q4 call"                         # entity decoded
    assert rows[1][1] == "Coca-Cola (KO) Q3 2026 Earnings Call Transcript"       # embedded headline
    assert rows[-1][1] == "Some Company Q3 2025 Earnings Call Transcript"       # slug fallback
    assert all(r[2].startswith("https://www.fool.com/earnings/call-transcripts/") for r in rows)
    assert not any("example.com" in u or "quote/nasdaq" in u or "javascript" in u for u in urls)


def test_parse_sorts_truncates_caps_and_handles_missing():
    items = [(f"2025-{m:02d}-15", f"company-q{m}-2025-earnings-call-transcript", f"Headline {m}") for m in range(1, 11)]
    # out of order, plus duplicates of both path and presentation URL
    items = list(reversed(items)) + [items[0], items[-1]]
    rows = transcripts.parse(flight(items))
    assert len(rows) == transcripts.MAX_ITEMS
    assert rows[0][0] == "2025-10-15" and rows[-1][0] == "2025-03-15"
    assert len({r[2] for r in rows}) == len(rows)
    assert all(len(r[1]) <= transcripts.TITLE_MAX for r in rows)
    long = transcripts.parse(anchor("A" * 400, path("2026-01-02", "long-title-earnings-call-transcript")))
    assert len(long[0][1]) == transcripts.TITLE_MAX and long[0][1].endswith("…")
    assert transcripts.parse(None) == [] and transcripts.parse("") == [] and transcripts.parse("<p>No transcripts</p>") == []
    # invalid dates, foreign hosts and bad links are refused
    bad = "".join([
        anchor("Bad date", "/earnings/call-transcripts/2026/02/30/x/"),
        anchor("Old", "/earnings/call-transcripts/1980/01/01/x/"),
        anchor("FTP", "ftp://www.fool.com" + path("2026-01-01", "x")),
        anchor("Host", "https://www.fool.com.evil.test" + path("2026-01-01", "x")),
        anchor("Bare host", "https://example.com" + path("2026-01-01", "x")),
    ])
    assert transcripts.parse(bad) == []


def test_canonical_url_and_helpers():
    good = transcripts.canonical_url("/earnings/call-transcripts/2026/11/02/apple-aapl-q4-2026-earnings-call-transcript/")
    assert good == "https://www.fool.com/earnings/call-transcripts/2026/11/02/apple-aapl-q4-2026-earnings-call-transcript/"
    assert transcripts.canonical_url("http://www.fool.com" + path("2026-11-02", "apple-aapl-q4-2026-earnings-call-transcript")) == good
    assert transcripts.canonical_url(good + "?utm_source=x#frag") == good
    assert transcripts.canonical_url("https://fool.com" + path("2026-11-02", "apple-aapl-q4-2026-earnings-call-transcript")) == good
    assert transcripts.link_date(good) == "2026-11-02"
    assert transcripts.link_slug(good) == "apple-aapl-q4-2026-earnings-call-transcript"
    assert transcripts.title_from_slug("apple-aapl-q4-2026-earnings-call-transcript") == "Apple Aapl Q4 2026 Earnings Call Transcript"
    for bad in (None, 3, "", "   ", "javascript:alert(1)", "data:text/html,hi", "ftp://www.fool.com/x",
                "https://example.com" + path("2026-11-02", "apple-aapl-q4-2026-earnings-call-transcript"),
                "https://www.fool.com/earnings/call-transcripts/2026/13/01/x/",
                "https://www.fool.com/earnings/call-transcripts/2026/11/02/", "https://www.fool.com/quote/nasdaq/aapl/",
                "https://www.fool.com" + path("2026-11-02", "has space"), "/" + "a" * transcripts.LINK_MAX):
        assert transcripts.canonical_url(bad) is None, bad


def test_quote_urls_maps_exchange_first_and_falls_back():
    assert transcripts.quote_urls("AAPL", "NASDAQ")[0] == "https://www.fool.com/quote/nasdaq/aapl/"
    assert transcripts.quote_urls("KO", "NYSE")[0] == "https://www.fool.com/quote/nyse/ko/"
    assert transcripts.quote_urls("JPM", "NYSE")[0] == "https://www.fool.com/quote/nyse/jpm/"
    assert transcripts.quote_urls("BRK.B", "NYSE")[0] == "https://www.fool.com/quote/nyse/brkb/"
    assert transcripts.quote_urls("BRK-B", "NYSE")[0] == "https://www.fool.com/quote/nyse/brkb/"
    assert transcripts.quote_urls("UUUU", "AMEX")[0] == "https://www.fool.com/quote/nysemkt/uuuu/"
    assert transcripts.quote_urls("OTCM", "OTC")[0] == "https://www.fool.com/quote/otc/otcm/"
    unknown = transcripts.quote_urls("CRWS", "")
    assert len(unknown) == 4 and unknown[0].endswith("/quote/nasdaq/crws/")
    assert [u.split("/")[4] for u in unknown] == list(transcripts.MARKETS)
    assert transcripts.quote_urls("", "NASDAQ") == []


def test_universe_reads_newest_tickers_table_with_exchange(tmp_path, monkeypatch):
    monkeypatch.setattr(transcripts.stockapp, "RAW", tmp_path)
    folder = tmp_path / "sharadar" / "20261220T1000Z"
    folder.mkdir(parents=True)
    with zipfile.ZipFile(folder / "tickers.zip", "w") as z:
        z.writestr("tickers.csv", "ticker,table,isdelisted,name,exchange\n"
                                 "AAPL,stocks,N,Apple,NASDAQ\nBRK.B,stocks,N,Berkshire,NYSE\n"
                                 "DEL,stocks,Y,Delisted,NASDAQ\nSPY,funds,N,Fund,NYSE\n"
                                 "msft,stocks,N,Microsoft,NASDAQ\nbad ticker,stocks,N,Bad,NASDAQ\n"
                                 "CRWS,stocks,N,Crown,AMEX\n")
    assert transcripts.universe() == [("AAPL", "NASDAQ"), ("BRK.B", "NYSE"), ("CRWS", "AMEX"), ("MSFT", "NASDAQ")]


def test_fetch_keeps_partial_results_retries_and_fallbacks(tmp_path, monkeypatch):
    monkeypatch.setattr(transcripts.stockapp, "RAW", tmp_path / "raw")
    monkeypatch.setattr(transcripts.time, "sleep", lambda s: None)
    lock, calls = threading.Lock(), {}

    def count(url):
        with lock:
            calls[url] = calls.get(url, 0) + 1
            return calls[url]

    def page(rows):
        return flight(rows) + "<p>SECRET TRANSCRIPT BODY is never kept</p>"

    def get(url):
        n = count(url)
        if url.endswith("/quote/nasdaq/aapl/"):
            return page([("2026-11-02", "apple-aapl-q4-2026-earnings-call-transcript", "Apple (AAPL) Q4 2026 Earnings Call Transcript"),
                         ("2026-08-07", "apple-aapl-q3-2026-earnings-call-transcript", "Apple (AAPL) Q3 2026 Earnings Call Transcript")])
        if url.endswith("/quote/nyse/ko/"):
            return page([("2026-10-27", "coca-cola-ko-q3-2026-earnings-call-transcript", "Coca-Cola (KO) Q3 2026 Earnings Call Transcript")])
        if url.endswith("/quote/nyse/wrong/"):
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        if url.endswith("/quote/nasdaq/wrong/"):
            return page([("2026-01-15", "wrong-co-q4-2025-earnings-call-transcript", "Wrong Co Q4 2025 Earnings Call Transcript")])
        if "missing" in url:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        if url.endswith("/quote/nasdaq/flaky/"):
            if n == 1:
                raise urllib.error.URLError("temporary")
            return page([("2026-05-01", "flaky-co-q1-2026-earnings-call-transcript", "Flaky Co Q1 2026 Earnings Call Transcript")])
        if url.endswith("/quote/nasdaq/bad/"):
            raise ConnectionError("down")
        if url.endswith("/quote/nasdaq/empty/"):
            return "<html>No transcripts here</html>"
        raise AssertionError(url)

    pairs = [("AAPL", "NASDAQ"), ("KO", "NYSE"), ("WRONG", "NYSE"), ("MISSING", "NASDAQ"),
             ("FLAKY", "NASDAQ"), ("BAD", "NASDAQ"), ("EMPTY", "NASDAQ")]
    folder = transcripts.fetch(tickers=pairs, workers=3, retries=2, get=get, progress=0)
    assert folder == tmp_path / "raw" / "transcripts" / folder.name
    raw = (folder / "transcripts.json.gz").read_bytes()
    data = json.loads(gzip.decompress(raw))
    assert data["v"] == 1 and data["source"] == "The Motley Fool"
    assert data["universe"] == 7 and data["ok"] == 5 and data["missing"] == 1 and data["errors"] == 1
    assert set(data["tickers"]) == {"AAPL", "KO", "WRONG", "FLAKY"}
    assert [r[0] for r in data["tickers"]["AAPL"]] == ["2026-11-02", "2026-08-07"]
    assert data["tickers"]["WRONG"][0][1] == "Wrong Co Q4 2025 Earnings Call Transcript"
    assert [r[1] for r in data["tickers"]["FLAKY"]] == ["Flaky Co Q1 2026 Earnings Call Transcript"]
    assert "SECRET TRANSCRIPT BODY" not in gzip.decompress(raw).decode()
    assert calls["https://www.fool.com/quote/nyse/wrong/"] == 1 and calls["https://www.fool.com/quote/nasdaq/wrong/"] == 1
    assert calls["https://www.fool.com/quote/nasdaq/flaky/"] == 2 and calls["https://www.fool.com/quote/nasdaq/bad/"] == 2
    assert sum(v for k, v in calls.items() if "/missing/" in k) == 4
    assert len(raw) < 4000 and not (folder / "transcripts.json").exists()
    man = json.loads((folder / "manifest.json").read_text())
    assert len(man["files"]["transcripts.json.gz"]["sha256"]) == 64


def test_fetch_nothing_stored_when_every_page_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(transcripts.stockapp, "RAW", tmp_path / "raw")
    with pytest.raises(SystemExit):
        transcripts.fetch(tickers=["BAD"], workers=1, retries=1, get=lambda url: (_ for _ in ()).throw(ConnectionError("down")), progress=0)
    assert not list((tmp_path / "raw").glob("transcripts/*/transcripts.json.gz"))


def test_build_rows_cleans_and_caps():
    bt = load_script("build_transcripts.py")
    good = transcripts.canonical_url("/earnings/call-transcripts/2026/11/02/apple-aapl-q4-2026-earnings-call-transcript/")
    rows = [
        ["2026-11-02", "B" * 400, good],
        ["2026-11-02", "B" * 400, good],
        ["2026-11-03", "HTTP link", "http://www.fool.com/earnings/call-transcripts/2026/11/03/x/"],
        ["2026-11-04", "Bad link", "javascript:alert(1)"],
        ["2026-11-05", "Other host", "https://example.com/earnings/call-transcripts/2026/11/05/x/"],
        ["not-a-date", "Bad date", good],
        ["2026-02-30", "Bad date", good],
        ["2026-10-27", "Coca-Cola (KO) Q3 2026 Earnings Call Transcript", "https://www.fool.com/earnings/call-transcripts/2026/10/27/coca-cola-ko-q3-2026-earnings-call-transcript/"],
        [None, "No date", good],
    ]
    got = bt.rows(rows)
    assert [(r[0], r[1]) for r in got] == [
        ("2026-11-02", "B" * (transcripts.TITLE_MAX - 1) + "…"),
        ("2026-10-27", "Coca-Cola (KO) Q3 2026 Earnings Call Transcript")]
    many = [[f"2026-{i:02d}-01", f"T{i}", f"https://www.fool.com/earnings/call-transcripts/2026/{i:02d}/01/x/"] for i in range(1, 13)]
    assert len(bt.rows(many)) == bt.SITE == 8
    assert bt.rows(None) == [] and bt.rows("nope") == []


def test_build_main_without_snapshot_leaves_transcripts_out(tmp_path, monkeypatch, capsys):
    bt = load_script("build_transcripts.py")
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.json").write_text(json.dumps({"list": [["AAPL", "APPLE INC", "Tech", 1e9]], "prices": "2026-12-22"}))
    (site / "AAPL.json").write_text(json.dumps({"t": "AAPL", "name": "APPLE INC"}))
    monkeypatch.setattr(bt, "DATA", tmp_path)
    monkeypatch.setattr(bt, "RAW", tmp_path / "raw")
    bt.main()
    assert "no transcripts stored: transcripts left out" in capsys.readouterr().out
    assert "tr" not in json.loads((site / "AAPL.json").read_text()) and "transcripts" not in json.loads((site / "index.json").read_text())


def test_build_main_adds_tr_and_index_time(tmp_path, monkeypatch):
    bt = load_script("build_transcripts.py")
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.json").write_text(json.dumps({"list": [["AAPL", "APPLE INC", "Tech", 1e9], ["KO", "COCA-COLA", "Drinks", 2e9]], "prices": "2026-12-22"}))
    for t in ("AAPL", "KO"):
        (site / f"{t}.json").write_text(json.dumps({"t": t, "name": t, "m": {"pe": 10}}))
    folder = tmp_path / "raw" / "transcripts" / "20261224T0600Z"
    folder.mkdir(parents=True)
    snap = {"v": 1, "fetched": "2026-12-24T06:00:00Z", "tickers": {"AAPL": [
        ["2026-11-02", "Apple (AAPL) Q4 2026 Earnings Call Transcript", "https://www.fool.com/earnings/call-transcripts/2026/11/02/apple-aapl-q4-2026-earnings-call-transcript/"],
        ["2026-08-07", "Apple (AAPL) Q3 2026 Earnings Call Transcript", "https://www.fool.com/earnings/call-transcripts/2026/08/07/apple-aapl-q3-2026-earnings-call-transcript/"],
        ["2026-08-07", "Bad", "http://www.fool.com/earnings/call-transcripts/2026/08/07/bad/"]]}}
    with gzip.open(folder / "transcripts.json.gz", "wt", encoding="utf-8") as f:
        json.dump(snap, f)
    monkeypatch.setattr(bt, "DATA", tmp_path)
    monkeypatch.setattr(bt, "RAW", tmp_path / "raw")
    bt.main()
    a, k, ix = (json.loads((site / f"{name}.json").read_text()) for name in ("AAPL", "KO", "index"))
    assert len(a["tr"]) == 2 and a["tr"][0][0] == "2026-11-02" and a["m"] == {"pe": 10}
    assert all(r[2].startswith("https://www.fool.com/earnings/call-transcripts/") for r in a["tr"])
    assert k["tr"] == [] and ix["transcripts"] == "2026-12-24T06:00:00Z"


def test_pick_raw_takes_newest_transcripts_folder_and_status_lists_source():
    pr = load_script("pick_raw.py")
    s3 = {d: {} for d in pr.DATASETS}
    s3["transcripts"] = {"20261217T0500Z": {"transcripts.json.gz": 10}, "20261224T0500Z": {"transcripts.json.gz": 12}}
    want = {k: v for k, v in pr.pick(s3).items() if k.startswith("transcripts/")}
    assert want == {"transcripts/20261224T0500Z": {"*"}}
    assert "transcripts" in pr.DATASETS
    bs = load_script("build_status.py")
    assert any(s[0] == "transcripts" for s in bs.SOURCES)


@pytest.mark.skipif(not __import__("shutil").which("node"), reason="needs node")
def test_transcripts_screen_renders_empty_and_links():
    code = r"""
const fs = require("fs"), vm = require("vm");
const h = (tag, props, ...kids) => ({tag, props: props || {}, kids: kids.flat().filter(x => x != null && x !== false)});
const table = (head, rows) => ({tag: "table", props: {}, kids: [], head, rows});
const day = d => { const [y, m, x] = d.split("-"); return (+x) + " " + ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"][m - 1] + " " + y; };
const ctx = {h, table, day, Date, console};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], "utf8") + "; globalThis.TRANSCRIPTS = TRANSCRIPTS;", ctx);
const strip = x => Array.isArray(x) ? x.map(strip) : x && typeof x === "object" ? (x.tag ? {tag: x.tag, props: x.props || {}, kids: (x.kids || []).map(strip), head: x.head, rows: x.rows && x.rows.map(r => r.map(strip))} : x) : x;
const text = x => typeof x === "string" ? x : Array.isArray(x) ? x.map(text).join(" ") : x && typeof x === "object" ? [x.head, x.rows, x.kids].map(text).join(" ") : "";
const list = ctx.TRANSCRIPTS.section({tr: [
  ["2026-08-07", "Older transcript", "https://www.fool.com/earnings/call-transcripts/2026/08/07/older/"],
  ["2026-11-02", "Newer transcript", "https://www.fool.com/earnings/call-transcripts/2026/11/02/newer/"],
  ["2026-11-03", "Bad link", "javascript:alert(1)"],
  ["2026-11-04", "Relative link", "/earnings/call-transcripts/2026/11/04/x/"],
  ["2026-11-02", "Duplicate", "https://www.fool.com/earnings/call-transcripts/2026/11/02/newer/"],
  ["not a date", "Bad date", "https://www.fool.com/earnings/call-transcripts/2026/11/05/x/"]
]});
const empty = ctx.TRANSCRIPTS.section({tr: []});
const missing = ctx.TRANSCRIPTS.section({});
const links = [];
const walk = x => { if (Array.isArray(x)) return x.forEach(walk); if (!x || typeof x !== "object") return; if (x.tag === "a") links.push(x.props); (x.kids || []).forEach(walk); (x.rows || []).forEach(r => r.forEach(walk)); (x.head || []).forEach(walk); };
walk(list);
console.log(JSON.stringify({list: strip(list), listText: text(list), emptyText: text(empty), missingText: text(missing),
  links, clean: ctx.TRANSCRIPTS.clean([[null, "x", "https://example.com"]]),
  link_ok: [ctx.TRANSCRIPTS.link_ok("https://example.com"), ctx.TRANSCRIPTS.link_ok("http://example.com"), ctx.TRANSCRIPTS.link_ok("javascript:alert(1)")],
  date_ok: [ctx.TRANSCRIPTS.date_ok("2026-11-02"), ctx.TRANSCRIPTS.date_ok("2026-13-02"), ctx.TRANSCRIPTS.date_ok("x")]}));
"""
    r = subprocess.run(["node", "-e", code, str(ROOT / "web/transcripts.js")], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    got = json.loads(r.stdout)
    assert "No earnings-call transcripts on file." in got["emptyText"] and "No earnings-call transcripts on file." in got["missingText"]
    assert "No earnings-call transcripts on file." not in got["listText"]
    assert "Opens the transcript on the publisher's page." in got["listText"] and "Motley Fool" in got["listText"]
    assert len(got["links"]) == 2
    assert got["links"][0]["href"].endswith("/2026/11/02/newer/") and got["links"][0]["target"] == "_blank" and got["links"][0]["rel"] == "noreferrer"
    assert got["links"][1]["href"].endswith("/2026/08/07/older/")
    assert "Newer transcript" in got["listText"] and "Older transcript" in got["listText"]
    assert got["listText"].index("Newer transcript") < got["listText"].index("Older transcript")
    assert "javascript" not in json.dumps(got["list"]) and "Bad link" not in got["listText"] and "Relative link" not in got["listText"]
    assert got["clean"] == [] and got["link_ok"] == [True, True, False] and got["date_ok"] == [True, False, False]
    rows = got["list"][-1]["kids"][-1]["rows"]
    assert len(rows) == 2 and rows[0][0]["kids"][0]["tag"] == "time" and "2 Nov 2026" in json.dumps(got["list"])
    assert got["links"][0]["href"].startswith("https://")
