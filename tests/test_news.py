"""Company news: yfinance/Yahoo item parsing, filtering, deduplication, universe, build output, pull rule and the News screen."""
import datetime as dt
import gzip
import importlib.util
import json
import pathlib
import subprocess
import sys
import zipfile

import pytest

from stockapp import news

ROOT = pathlib.Path(__file__).resolve().parents[1]
FIXTURE = json.loads((ROOT / "tests/news_items.json").read_text())
NOW = dt.datetime(2026, 12, 24, 12, 0, tzinfo=dt.timezone.utc)


def iso(day, hour=12, minute=0):
    return f"2026-12-{day:02d}T{hour:02d}:{minute:02d}:00Z"


def test_parse_nested_and_flat_fields():
    nested, flat, no_pub = (news.parse(x) for x in FIXTURE)
    assert nested["title"] == "Apple lifts quarterly dividend and adds $100 billion to buyback"
    assert nested["publisher"] == "Reuters"
    assert nested["published"] == "2026-12-23T18:45:00Z"
    assert nested["link"] == "https://finance.yahoo.com/news/apple-dividend-buyback-184500001.html"
    assert nested["related"] == ["AAPL", "GOOGL"]
    assert "summary" not in nested and "thumbnail" not in nested and "content" not in nested
    assert flat["published"] == "2026-11-17T15:02:00Z" and flat["publisher"] == "Zacks" and flat["related"] == ["CRWS", "^GSPC"]
    assert no_pub["publisher"] == "" and no_pub["published"] == "2026-12-24T08:13:20Z" and no_pub["link"].startswith("https://finance.yahoo.com/")


def test_parse_rejects_missing_or_unsafe_fields():
    base = {"title": "Headline", "publisher": "Wire", "providerPublishTime": 1798096620}
    assert news.parse({**base, "link": "javascript:alert(1)"}) is None
    assert news.parse({**base, "link": "data:text/html,hi"}) is None
    assert news.parse({**base, "link": "ftp://example.com/a"}) is None
    assert news.parse({**base, "link": "/relative/path"}) is None
    assert news.parse({**base, "link": "https://example.com/a b"}) is None
    assert news.parse({"title": "No link", "providerPublishTime": 1798096620}) is None
    assert news.parse({"link": "https://example.com/a", "providerPublishTime": 1798096620}) is None
    assert news.parse({"title": "No date", "link": "https://example.com/a"}) is None
    assert news.parse({"title": "Bad date", "link": "https://example.com/a", "pubDate": "not a date"}) is None
    assert news.parse(None) is None and news.parse("text") is None
    long_item = news.parse({"title": "A" * 400, "publisher": "B" * 200, "link": "https://example.com/a", "providerPublishTime": 1798096620})
    assert len(long_item["title"]) == news.TITLE_MAX and long_item["title"].endswith("…")
    assert len(long_item["publisher"]) == news.PUBLISHER_MAX and long_item["publisher"].endswith("…")


def test_parse_other_url_and_provider_shapes():
    item = {"content": {"title": "  Spaced\n title  ", "pubDate": "2026-12-24T01:02:03.456+02:00",
                        "provider": {"name": "Wire"}, "clickThroughUrl": {"url": "https://example.com/x"},
                        "relatedTickers": ["aapl", 3, ""], "id": "id-1"}}
    p = news.parse(item)
    assert p == {"id": "id-1", "published": "2026-12-23T23:02:03Z", "title": "Spaced title", "publisher": "Wire",
                 "link": "https://example.com/x", "related": ["AAPL"]}


def test_clean_sorts_filters_dedupes_and_limits():
    def item(i, day, title=None, ident=None, link=None):
        return {"id": ident or f"id-{i}", "published": iso(day, i % 24), "title": title or f"Headline {i}", "publisher": "Wire", "link": link or f"https://example.com/{i}"}
    items = [item(1, 20), item(2, 22), item(3, 21)]
    rows = news.clean(items, NOW)
    assert [r[0] for r in rows] == sorted([r[0] for r in rows], reverse=True)
    assert [r[1] for r in rows] == ["Headline 2", "Headline 3", "Headline 1"]
    # older than 90 days and more than a day in the future are left out
    old = {"id": "old", "published": "2026-09-01T00:00:00Z", "title": "Old", "publisher": "", "link": "https://example.com/old"}
    future = {"id": "future", "published": "2026-12-26T00:00:00Z", "title": "Future", "publisher": "", "link": "https://example.com/f"}
    assert [r[1] for r in news.clean([old, future, items[0]], NOW)] == ["Headline 1"]
    # duplicate id, link or title: the newer one is kept
    assert [r[1] for r in news.clean([item(1, 20, title="A", ident="same", link="https://example.com/1"),
                                       item(2, 21, title="B", ident="same", link="https://example.com/2")], NOW)] == ["B"]
    assert [r[1] for r in news.clean([item(1, 20, title="A", ident="1", link="https://example.com/same"),
                                       item(2, 21, title="B", ident="2", link="https://example.com/same")], NOW)] == ["B"]
    assert [r[1] for r in news.clean([item(1, 20, title="Story", ident="1", link="https://example.com/1"),
                                       item(2, 21, title="story", ident="2", link="https://example.com/2")], NOW)] == ["story"]
    many = [item(i, 24, title=f"Story {i:02d}", ident=f"n-{i}") for i in range(40)]
    assert len(news.clean(many, NOW)) == news.MAX_ITEMS
    assert news.clean([], NOW) == []


def test_process_fixture_items():
    rows = news.process(FIXTURE, NOW)
    assert [r[1] for r in rows] == ["Microsoft signs a cloud capacity agreement", "Apple lifts quarterly dividend and adds $100 billion to buyback",
                                    "Crown Crafts slips after quarterly sales fall"]
    assert rows[0][0] == "2026-12-24T08:13:20Z" and rows[0][2] == ""
    assert rows[1][0] == "2026-12-23T18:45:00Z" and rows[1][2] == "Reuters"
    assert rows[2][0] == "2026-11-17T15:02:00Z" and rows[2][2] == "Zacks"


def test_universe_reads_newest_tickers_table(tmp_path, monkeypatch):
    monkeypatch.setattr(news.stockapp, "RAW", tmp_path)
    folder = tmp_path / "sharadar" / "20261220T1000Z"
    folder.mkdir(parents=True)
    with zipfile.ZipFile(folder / "tickers.zip", "w") as z:
        z.writestr("tickers.csv", "ticker,table,isdelisted,name\nAAPL,stocks,N,Apple\nBRK.B,stocks,N,Berkshire\nDEL,stocks,Y,Delisted\nSPY,funds,N,Fund\nmsft,stocks,N,Microsoft\nbad ticker,stocks,N,Bad\n")
    assert news.universe() == ["AAPL", "BRK.B", "MSFT"]


def load_script(name):
    spec = importlib.util.spec_from_file_location(name.replace(".py", ""), ROOT / "scripts" / name)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_build_rows_cleans_and_caps():
    bn = load_script("build_news.py")
    rows = [[iso(22), "B" * 400, "Wire", "https://example.com/b"], [iso(22), "B" * 400, "Wire", "https://example.com/b"],
            [iso(23), "Good", "Pub", "javascript:alert(1)"], [iso(23), "No link", "Pub", "ftp://example.com/a"],
            [None, "No date", "Pub", "https://example.com/c"], ["bad-date", "Bad", "Pub", "https://example.com/d"],
            [iso(21), "A", "Publisher", "https://example.com/a"]]
    got = bn.rows(rows)
    assert [(r[0], r[1]) for r in got] == [(iso(22), "B" * (news.TITLE_MAX - 1) + "…"), (iso(21), "A")]
    assert len(bn.rows([[iso(24, i % 24), f"T{i}", "", f"https://example.com/{i}"] for i in range(30)])) == bn.SITE
    assert bn.rows(None) == [] and bn.rows("nope") == []


def test_build_main_without_snapshot_leaves_news_out(tmp_path, monkeypatch, capsys):
    bn = load_script("build_news.py")
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.json").write_text(json.dumps({"list": [["AAPL", "APPLE INC", "Tech", 1e9]], "prices": "2026-12-22"}))
    (site / "AAPL.json").write_text(json.dumps({"t": "AAPL", "name": "APPLE INC"}))
    monkeypatch.setattr(bn, "DATA", tmp_path)
    monkeypatch.setattr(bn, "RAW", tmp_path / "raw")
    bn.main()
    assert "no news stored: news left out" in capsys.readouterr().out
    assert "news" not in json.loads((site / "AAPL.json").read_text()) and "news" not in json.loads((site / "index.json").read_text())


def test_build_main_adds_news_and_index_time(tmp_path, monkeypatch):
    bn = load_script("build_news.py")
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.json").write_text(json.dumps({"list": [["AAPL", "APPLE INC", "Tech", 1e9], ["KO", "COCA-COLA", "Drinks", 2e9]], "prices": "2026-12-22"}))
    for t in ("AAPL", "KO"):
        (site / f"{t}.json").write_text(json.dumps({"t": t, "name": t, "m": {"pe": 10}}))
    folder = tmp_path / "raw" / "yahoo-news" / "20261224T0600Z"
    folder.mkdir(parents=True)
    snap = {"v": 1, "fetched": "2026-12-24T06:00:00Z", "tickers": {"AAPL": [[iso(24), "Fresh", "Reuters", "https://example.com/1"],
                                                                         [iso(23), "Older", "Zacks", "https://example.com/2"],
                                                                         [iso(24), "Bad", "X", "javascript:alert(1)"]]}}
    with gzip.open(folder / "news.json.gz", "wt", encoding="utf-8") as f:
        json.dump(snap, f)
    monkeypatch.setattr(bn, "DATA", tmp_path)
    monkeypatch.setattr(bn, "RAW", tmp_path / "raw")
    bn.main()
    a, k, ix = (json.loads((site / f"{name}.json").read_text()) for name in ("AAPL", "KO", "index"))
    assert a["news"] == [[iso(24), "Fresh", "Reuters", "https://example.com/1"], [iso(23), "Older", "Zacks", "https://example.com/2"]]
    assert a["m"] == {"pe": 10}
    assert k["news"] == [] and ix["news"] == "2026-12-24T06:00:00Z"


def test_pick_raw_takes_newest_news_folder():
    pr = load_script("pick_raw.py")
    s3 = {d: {} for d in pr.DATASETS}
    s3["yahoo-news"] = {"20261223T0600Z": {"news.json.gz": 10}, "20261224T0600Z": {"news.json.gz": 12}}
    want = {k: v for k, v in pr.pick(s3).items() if k.startswith("yahoo-news/")}
    assert want == {"yahoo-news/20261224T0600Z": {"*"}}
    assert "yahoo-news" in pr.DATASETS


def test_news_screen_renders_empty_and_links():
    code = r"""
const fs = require("fs"), vm = require("vm");
const h = (tag, props, ...kids) => ({tag, props: props || {}, kids: kids.flat().filter(x => x != null && x !== false)});
const table = (head, rows) => ({tag: "table", props: {}, kids: [], head, rows});
const day = d => { const [y, m, x] = d.split("-"); return (+x) + " " + ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"][m - 1] + " " + y; };
const ctx = {h, table, day, Date, console};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], "utf8") + "; globalThis.NEWS = NEWS;", ctx);
const strip = x => Array.isArray(x) ? x.map(strip) : x && typeof x === "object" ? (x.tag ? {tag: x.tag, props: x.props || {}, kids: (x.kids || []).map(strip), head: x.head, rows: x.rows && x.rows.map(r => r.map(strip))} : x) : x;
const text = x => typeof x === "string" ? x : Array.isArray(x) ? x.map(text).join(" ") : x && typeof x === "object" ? [x.head, x.rows, x.kids].map(text).join(" ") : "";
const fresh = new Date().toISOString();
const list = ctx.NEWS.section({news: [
  ["2026-12-23T18:45:00Z", "Older headline", "Reuters", "https://example.com/older"],
  ["2026-12-24T05:15:00Z", "Newer headline", "", "https://example.com/newer"],
  ["2026-12-24T06:00:00Z", "Bad link", "Wire", "javascript:alert(1)"],
  ["2026-12-24T06:00:00Z", "Relative link", "Wire", "/news/3"],
  ["2026-12-23T18:45:00Z", "Older headline", "Reuters", "https://example.com/older"],
  ["not a date", "Bad date", "Wire", "https://example.com/x"]
]}, {news: fresh});
const empty = ctx.NEWS.section({news: []}, {news: fresh});
const missing = ctx.NEWS.section({}, {});
const stale = ctx.NEWS.section({news: [["2026-12-24T05:15:00Z", "Old news", "Wire", "https://example.com/a"]]}, {news: "2000-01-01T00:00:00Z"});
const all = list;
const links = [];
const walk = x => { if (Array.isArray(x)) return x.forEach(walk); if (!x || typeof x !== "object") return; if (x.tag === "a") links.push(x.props); (x.kids || []).forEach(walk); (x.rows || []).forEach(r => r.forEach(walk)); (x.head || []).forEach(walk); };
walk(all);
console.log(JSON.stringify({list: strip(all), listText: text(all), emptyText: text(empty), missingText: text(missing), staleText: text(stale),
  links, clean: ctx.NEWS.clean([[null, "x", "", "https://example.com"]]), link_ok: [ctx.NEWS.link_ok("https://example.com"), ctx.NEWS.link_ok("javascript:alert(1)"), ctx.NEWS.link_ok("data:text/html,x")]}));
"""
    r = subprocess.run(["node", "-e", code, str(ROOT / "web/news.js")], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    got = json.loads(r.stdout)
    assert "No recent news on file." in got["emptyText"] and "No recent news on file." in got["missingText"]
    assert "No recent news on file." not in got["listText"]
    assert "Updated " in got["listText"] and "Times are UTC." in got["listText"]
    assert "last updated 1 Jan 2000" in got["staleText"]
    assert len(got["links"]) == 2
    assert got["links"][0]["href"] == "https://example.com/newer" and got["links"][0]["target"] == "_blank" and got["links"][0]["rel"] == "noreferrer"
    assert got["links"][1]["href"] == "https://example.com/older"
    assert "Newer headline" in got["listText"] and "Older headline" in got["listText"]
    assert got["listText"].index("Newer headline") < got["listText"].index("Older headline")
    assert "javascript" not in json.dumps(got["list"]) and "Bad link" not in got["listText"] and "Relative link" not in got["listText"]
    assert got["clean"] == [] and got["link_ok"] == [True, False, False]
    rows = got["list"][-1]["kids"][-1]["rows"]
    assert len(rows) == 2 and rows[0][0]["kids"][0]["tag"] == "time"
    assert "24 Dec 2026, 05:15 UTC" in json.dumps(got["list"])
    assert "–" in json.dumps(got["list"], ensure_ascii=False)
