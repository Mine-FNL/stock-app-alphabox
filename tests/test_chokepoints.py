"""The Shipping page: IMF PortWatch fetch and snapshot, the builder, pick_raw/status wiring, and the page's formats in node."""
import datetime as dt
import gzip
import importlib.util
import json
import pathlib
import subprocess
import sys
import urllib.error

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
from stockapp import chokepoints  # noqa: E402


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BE = load("build_chokepoints", "scripts/build_chokepoints.py")
PR = load("pick_raw", "scripts/pick_raw.py")


def feature(date, pid, name, total, tanker=0, cargo=None, capacity=1000.0, capacity_tanker=100.0, **kw):
    safe = isinstance(total, (int, float)) and isinstance(tanker, (int, float))
    return {"attributes": {"date": date, "portid": pid, "portname": name, "n_total": total, "n_tanker": tanker,
                           "n_cargo": total - tanker if cargo is None and safe else cargo, "capacity": capacity,
                           "capacity_tanker": capacity_tanker, **kw}}


def test_parse_rows_keeps_good_rows_and_skips_bad():
    rows = chokepoints.parse_rows([
        feature("2026-12-20", "chokepoint6", "Strait of Hormuz", 5, 2, capacity=123456.7),
        {"attributes": {"date": "2026-12-19", "portid": "chokepoint6", "portname": "Strait of Hormuz", "n_total": None}},
        {"attributes": {"date": "bad", "portid": "chokepoint1", "n_total": 1}},
        {"attributes": {"date": "2026-12-19", "portid": "", "n_total": 1}},
        "not a feature",
        feature("2026-12-18", "unknown", None, "7", None, capacity="n/a"),
    ])
    assert len(rows) == 2
    assert rows[0] == {"date": "2026-12-20", "portid": "chokepoint6", "portname": "Strait of Hormuz",
                       "n_total": 5, "n_tanker": 2, "n_cargo": 3, "n_container": None, "n_dry_bulk": None,
                       "n_general_cargo": None, "n_roro": None, "capacity": 123456.7, "capacity_tanker": 100.0, "capacity_cargo": None}
    assert rows[1]["n_total"] == 7 and rows[1]["capacity"] is None


def test_get_rows_pages_newest_first_and_keeps_partial_on_later_failure(monkeypatch):
    calls = []

    def fake_read(params, timeout):
        calls.append(params)
        if params["resultOffset"] == "0":
            return {"features": [feature("2026-12-20", "chokepoint6", "Strait of Hormuz", 5),
                                 feature("2026-12-19", "chokepoint6", "Strait of Hormuz", 4)]}
        raise urllib.error.URLError("down")

    monkeypatch.setattr(chokepoints, "_read", fake_read)
    monkeypatch.setattr(chokepoints.time, "sleep", lambda s: None)
    errors = []
    rows = chokepoints.get_rows(today=dt.date(2026, 12, 24), page=2, retries=1, errors=errors)
    assert [r["date"] for r in rows] == ["2026-12-20", "2026-12-19"]
    assert errors and "offset 2" in errors[0]
    assert calls[0]["where"] == "date >= '2024-11-07'"  # KEEP_DAYS back from 2026-12-24
    assert calls[0]["orderByFields"] == "date DESC, portid ASC" and calls[0]["resultRecordCount"] == "2"
    # a second page that succeeds ends paging when it is shorter than the page
    calls.clear()
    seen = []

    def ok(params, timeout):
        seen.append(params["resultOffset"])
        if params["resultOffset"] == "0":
            return {"features": [feature("2026-12-20", "chokepoint6", "Strait of Hormuz", 5),
                                 feature("2026-12-19", "chokepoint6", "Strait of Hormuz", 4)]}
        return {"features": [feature("2026-12-18", "chokepoint6", "Strait of Hormuz", 3)]}
    monkeypatch.setattr(chokepoints, "_read", ok)
    rows = chokepoints.get_rows(today=dt.date(2026, 12, 24), page=2, retries=0)
    assert seen == ["0", "2"] and len(rows) == 3


def test_get_rows_retries_transient_failure_and_fails_without_retry(monkeypatch):
    calls = []

    def flaky(params, timeout):
        calls.append(params)
        if len(calls) < 3:
            raise urllib.error.URLError("temporary")
        return {"features": [feature("2026-12-20", "chokepoint6", "Strait of Hormuz", 5)]}
    monkeypatch.setattr(chokepoints, "_read", flaky)
    monkeypatch.setattr(chokepoints.time, "sleep", lambda s: None)
    rows = chokepoints.get_rows(today=dt.date(2026, 12, 24), page=10, retries=2)
    assert len(rows) == 1 and len(calls) == 3
    monkeypatch.setattr(chokepoints, "_read", lambda p, t: (_ for _ in ()).throw(urllib.error.URLError("down")))
    with pytest.raises(RuntimeError, match="PortWatch"):
        chokepoints.get_rows(today=dt.date(2026, 12, 24), page=10, retries=1)


def test_fetch_writes_compacted_snapshot_and_manifest(tmp_path, monkeypatch):
    monkeypatch.setattr(chokepoints.stockapp, "RAW", tmp_path)
    rows = [
        {"date": "2026-12-19", "portid": "chokepoint6", "portname": "Strait of Hormuz", "n_total": 4, "n_tanker": 1, "n_cargo": 3,
         "n_container": 0, "n_dry_bulk": 3, "n_general_cargo": 0, "n_roro": 0, "capacity": 100.0, "capacity_tanker": 20.0, "capacity_cargo": 80.0},
        {"date": "2026-12-20", "portid": "chokepoint6", "portname": "Strait of Hormuz", "n_total": 6, "n_tanker": 2, "n_cargo": 4,
         "n_container": 0, "n_dry_bulk": 3, "n_general_cargo": 1, "n_roro": 0, "capacity": 200.0, "capacity_tanker": 70.0, "capacity_cargo": 130.0},
        {"date": "2026-12-20", "portid": "chokepoint1", "portname": "Suez Canal", "n_total": 30, "n_tanker": 10, "n_cargo": 20,
         "n_container": 10, "n_dry_bulk": 5, "n_general_cargo": 3, "n_roro": 2, "capacity": 500.0, "capacity_tanker": 200.0, "capacity_cargo": 300.0},
    ]
    monkeypatch.setattr(chokepoints, "get_rows", lambda **kw: rows)
    folder = chokepoints.fetch(captured="20261224T0500Z", today=dt.date(2026, 12, 24))
    assert folder == tmp_path / "chokepoints/20261224T0500Z"
    payload = json.loads(gzip.decompress((folder / chokepoints.FILE).read_bytes()))
    assert payload["fetched"] == "20261224T0500Z" and payload["through"] == "2026-12-20" and payload["v"] == 1
    assert list(payload["chokepoints"]) == ["chokepoint6", "chokepoint1"]
    h = payload["chokepoints"]["chokepoint6"]
    assert h["name"] == "Strait of Hormuz" and h["dates"] == ["2026-12-19", "2026-12-20"]
    assert h["n_total"] == [4, 6] and h["n_tanker"] == [1, 2] and h["capacity"] == [100.0, 200.0]
    manifest = json.loads((folder / "manifest.json").read_text())
    assert set(manifest["files"]) == {chokepoints.FILE} and len(manifest["files"][chokepoints.FILE]["sha256"]) == 64
    # no rows: nothing is stored
    monkeypatch.setattr(chokepoints, "get_rows", lambda **kw: [])
    with pytest.raises(chokepoints.stockapp.Empty):
        chokepoints.fetch(captured="20261225T0500Z")
    assert not (tmp_path / "chokepoints/20261225T0500Z").exists()


def snapshot(tmp_path, payload, name="20261224T0500Z"):
    folder = tmp_path / f"chokepoints/{name}"
    folder.mkdir(parents=True)
    (folder / chokepoints.FILE).write_bytes(gzip.compress(json.dumps(payload).encode(), mtime=0))
    return folder.parent


def sample_payload():
    def cp(name, dates, totals, tankers, caps):
        n = len(dates)
        return {"name": name, "dates": dates, "n_total": totals, "n_tanker": tankers, "n_cargo": [a - b for a, b in zip(totals, tankers)],
                "n_container": [0] * n, "n_dry_bulk": [0] * n, "n_general_cargo": [0] * n, "n_roro": [0] * n,
                "capacity": caps, "capacity_tanker": [c / 2 for c in caps], "capacity_cargo": [c / 2 for c in caps]}
    dates = [f"2026-12-{d:02d}" for d in range(1, 15)]
    return {"v": 1, "fetched": "20261224T0500Z", "source": "IMF PortWatch", "through": "2026-12-14",
            "errors": [], "chokepoints": {
                "chokepoint1": cp("Suez Canal", dates, [10] * 14, [2] * 14, [100.0] * 14),
                "chokepoint6": cp("Strait of Hormuz", dates, [1, 1, 1, 1, 1, 1, 1, 2, 2, 2, 2, 2, 2, 2], [0] * 7 + [1] * 7,
                                  [0] * 7 + [1000.0] * 7),
            }}


def test_build_orders_chokepoints_and_works_out_averages_and_changes(tmp_path):
    raw = snapshot(tmp_path, sample_payload())
    out, used = BE.build(raw_folder=raw)
    assert used is not None and out["as_of"] == "2026-12-14" and out["fetched"] == "2026-12-24"
    assert [c["id"] for c in out["chokepoints"]] == ["chokepoint6", "chokepoint1"]
    hormuz = out["chokepoints"][0]
    assert hormuz["name"] == "Strait of Hormuz" and hormuz["dates"][0] == "2026-12-01" and len(hormuz["dates"]) == 14
    assert hormuz["latest"]["date"] == "2026-12-14" and hormuz["latest"]["total"] == 2 and hormuz["latest"]["tanker"] == 1
    assert hormuz["avg7"]["total"] == 2 and hormuz["avg7"]["tanker"] == 1 and hormuz["avg7"]["capacity"] == 1000
    assert hormuz["chg7"]["total"] == 1.0 and hormuz["avg30"]["total"] == 1.5
    suez = out["chokepoints"][1]
    assert suez["chg7"]["total"] == 0 and suez["latest"]["total"] == 10
    json.dumps(out, allow_nan=False)


def test_build_vessel_type_averages_and_tanker_shares(tmp_path):
    dates = [f"2026-12-{d:02d}" for d in range(1, 15)]
    payload = {"v": 1, "fetched": "20261224T0500Z", "chokepoints": {
        "chokepoint6": {
            "name": "Strait of Hormuz", "dates": dates,
            "n_total": [10] * 7 + [20] * 7, "n_tanker": [2] * 7 + [5] * 7, "n_cargo": [8] * 7 + [15] * 7,
            "n_container": [4] * 14, "n_dry_bulk": [2] * 14, "n_general_cargo": [1] * 14, "n_roro": [1] * 14,
            "capacity": [1000.0] * 14, "capacity_tanker": [200.0] * 7 + [500.0] * 7,
            "capacity_cargo": [800.0] * 7 + [500.0] * 7,
        },
        "chokepoint1": {
            "name": "Suez Canal", "dates": dates[:3],
            "n_total": [0, None, 4], "n_tanker": [0, None, None], "n_container": [0, None, 1],
            "capacity": [0, 100, None], "capacity_tanker": [0, None, None],
        },
    }}
    raw = snapshot(tmp_path, payload)
    out, _ = BE.build(raw_folder=raw)
    hormuz, suez = out["chokepoints"]
    assert hormuz["latest"]["total"] == 20 and hormuz["latest"]["tanker"] == 5
    assert hormuz["latest"]["container"] == 4 and hormuz["latest"]["dry_bulk"] == 2
    assert hormuz["latest"]["general_cargo"] == 1 and hormuz["latest"]["roro"] == 1
    assert hormuz["latest"]["capacity_cargo"] == 500 and hormuz["latest"]["n_container"] == 4
    assert hormuz["avg7"]["container"] == 4 and hormuz["avg7"]["roro"] == 1 and hormuz["avg7"]["cargo"] == 15
    assert hormuz["avg7"]["capacity_cargo"] == 500 and hormuz["avg30"]["total"] == 15
    assert hormuz["avg30"]["tanker"] == 3.5 and hormuz["avg30"]["container"] == 4
    assert hormuz["chg7"]["total"] == 1.0 and hormuz["chg7"]["tanker"] == 1.5 and hormuz["chg7"]["container"] == 0
    assert hormuz["share"]["latest"] == {"tanker": 0.25, "tanker_cargo": 0.5}
    assert hormuz["share"]["avg7"] == {"tanker": 0.25, "tanker_cargo": 0.5}
    assert hormuz["share"]["avg30"]["tanker"] == 0.2333 and hormuz["share"]["avg30"]["tanker_cargo"] == 0.35
    assert hormuz["share"]["chg7"]["tanker"] == 0.05 and hormuz["share"]["chg7"]["tanker_cargo"] == 0.3
    # zero or missing denominators are null, never zero or a division error
    assert suez["latest"]["total"] == 4 and suez["latest"]["tanker"] is None and suez["latest"]["capacity"] is None
    assert suez["avg7"]["total"] == 2 and suez["avg7"]["capacity"] == 50
    assert suez["avg7"]["tanker"] == 0 and suez["chg7"]["total"] is None
    assert suez["share"]["latest"]["tanker"] is None and suez["share"]["latest"]["tanker_cargo"] is None
    assert suez["share"]["avg7"]["tanker"] is None and suez["share"]["avg7"]["tanker_cargo"] is None
    assert suez["share"]["chg7"]["tanker"] is None and suez["share"]["chg7"]["tanker_cargo"] is None
    json.dumps(out, allow_nan=False)


def test_build_without_raw_and_main_output(tmp_path, monkeypatch, capsys):
    out, used = BE.build(raw_folder=tmp_path / "missing")
    assert out is None and used is None
    monkeypatch.setattr(BE.stockapp, "DERIVED", tmp_path / "derived")
    dest = tmp_path / "derived/stock-lookup/site/chokepoints.json"
    monkeypatch.setattr(BE, "OUT", dest)
    dest.parent.mkdir(parents=True)
    dest.write_text("{}")
    BE.main()
    assert "no shipping data stored: shipping left out" in capsys.readouterr().err
    assert not dest.exists()
    raw = snapshot(tmp_path, sample_payload())
    monkeypatch.setattr(BE.stockapp, "RAW", raw.parent)
    BE.main()
    assert "shipping to 2026-12-14" in capsys.readouterr().out
    assert len(json.loads(dest.read_text())["chokepoints"]) == 2


def test_pick_raw_takes_newest_chokepoints_folder_and_status_lists_source():
    s3 = {d: {} for d in PR.DATASETS}
    assert "chokepoints" in PR.DATASETS
    s3["chokepoints"] = {"20261201T0000Z": {"chokepoints.json.gz": 10, "manifest.json": 1},
                         "20261224T0500Z": {"chokepoints.json.gz": 12, "manifest.json": 1}}
    want = PR.pick(s3)
    assert want["chokepoints/20261224T0500Z"] == {"*"} and "chokepoints/20261201T0000Z" not in want
    BS = load("build_status", "scripts/build_status.py")
    assert any(s[0] == "chokepoints" for s in BS.SOURCES)


@pytest.mark.skipif(not __import__("shutil").which("node"), reason="needs node")
def test_js_shipping_formats_hash_and_slices():
    js = r"""
const vm = require("vm"), fs = require("fs");
const ctx = {document: {querySelector: () => null}, console, URLSearchParams};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync("web/ui.js", "utf8"), ctx);
vm.runInContext(fs.readFileSync("web/shipping.js", "utf8"), ctx);
const S = vm.runInContext("SHIPPING", ctx);
const dates = ["2026-09-01", "2026-12-19", "2026-12-20"];
const cp = {id: "chokepoint6", name: "Strait of Hormuz", dates, n_total: [1, 4, 6], n_tanker: [0, 1, 2],
  n_cargo: [1, 3, 4], n_container: [0, 1, 2], n_dry_bulk: [1, 1, 1], n_general_cargo: [0, 1, 0], n_roro: [0, 0, 1],
  capacity: [0, 100, 200], capacity_tanker: [0, 50, 100], capacity_cargo: [0, 50, 100],
  latest: {date: "2026-12-20", total: 6, tanker: 2, cargo: 4, container: 2, dry_bulk: 1, general_cargo: 0, roro: 1,
    capacity: 200, capacity_tanker: 100, capacity_cargo: 100},
  avg7: {total: 5.5, tanker: 1.5, cargo: 4, container: 2, dry_bulk: 1, general_cargo: 0, roro: 1,
    capacity: 150, capacity_tanker: 75, capacity_cargo: 75},
  avg30: {total: 3.6667, tanker: 1, capacity: 100},
  chg7: {total: 0.125, tanker: 0.2, capacity: 0.3},
  share: {latest: {tanker: 0.3333, tanker_cargo: 0.5}, avg7: {tanker: 0.2727, tanker_cargo: 0.5},
    avg30: {tanker: 0.2727, tanker_cargo: 0.5}, chg7: {tanker: 0.02, tanker_cargo: 0.03}}, };
const cp2 = {id: "chokepoint1", name: "Suez Canal", dates, n_total: [10, 10, 10], n_tanker: [5, 5, 5],
  latest: {date: "2026-12-20", total: 10, tanker: 5}, avg7: {total: 10, tanker: 5, capacity: 50},
  chg7: {total: -0.1, capacity: 0.05}, share: {avg7: {tanker: 0.5, tanker_cargo: 0.4}}, };
const empty = {id: "chokepoint9", name: "Dover Strait", dates, latest: {date: "2026-12-20"}};
const view = S.view(cp, "3m"), one = S.view(cp, "1y");
const mix = S.mix(cp), mixEmpty = S.mix(empty);
const ld = S.leaders([
  {id: "a", name: "A", avg7: {total: 10, capacity: 100}, share: {avg7: {tanker: 0.1}}},
  {id: "b", name: "B", avg7: {total: 5, capacity: null}, share: {avg7: {tanker: 0.4}}},
  {id: "c", name: "C", avg7: {total: 20, capacity: 50}, share: {avg7: {tanker: null}}},
], 1);
console.log(JSON.stringify({
  read: S.readHash("#?chokepoint=chokepoint1&range=3m"),
  readSort: S.readHash("#?sort=total7&dir=asc"), readBad: S.readHash("#?sort=nope&dir=sideways"),
  empty: S.readHash(""),
  hash: S.hashFor({id: "chokepoint1", range: "3m"}), hashDefault: S.hashFor({id: "chokepoint6", range: "1y"}),
  hashSort: S.hashFor({id: "chokepoint1", range: "3m", sort: "total7", dir: "asc"}),
  slice: S.slice(cp, "3m"), view, one,
  shareView: S.shareView(cp, "3m"), shareNull: S.shareView({dates: ["2026-12-20"], n_total: [0], n_tanker: [1],
    capacity: [0], capacity_tanker: [0]}, "1y"),
  mix, mixEmpty,
  count: S.count(6), avg: S.avg(5.5), volume: S.volume(1500000), change: S.change(0.125),
  shareTxt: [S.shareTxt(0.25), S.shareTxt(null)],
  dash: [S.count(null), S.avg(null), S.volume(null), S.change(null)],
  summary: S.summaryText(cp), summaryEmpty: S.summaryText({latest: {date: "2026-12-20"}, avg7: {}}),
  rows: S.rows([cp]),
  sortDesc: S.sortRows(S.rows([cp, cp2, empty]), "total7", "desc").map(r => r.id),
  sortAsc: S.sortRows(S.rows([cp, cp2, empty]), "total7", "asc").map(r => r.id),
  sortName: S.sortRows(S.rows([cp, cp2, empty]), "name", "asc").map(r => r.id),
  leaders: ld,
  heat: S.heat([{id: "a", name: "A", dates: ["2026-12-19", "2026-12-20"], n_total: [4, 6]},
    {id: "b", name: "B", dates: ["2026-12-20"], n_total: [9]}], 2),
}));
"""
    r = subprocess.run(["node", "-e", js], cwd=ROOT, capture_output=True, text=True, check=True)
    got = json.loads(r.stdout)
    assert got["read"] == {"id": "chokepoint1", "range": "3m", "sort": "", "dir": "desc"}
    assert got["readSort"] == {"id": "chokepoint6", "range": "1y", "sort": "total7", "dir": "asc"}
    assert got["readBad"] == {"id": "chokepoint6", "range": "1y", "sort": "", "dir": "desc"}
    assert got["empty"] == {"id": "chokepoint6", "range": "1y", "sort": "", "dir": "desc"}
    assert got["hash"] == "#?chokepoint=chokepoint1&range=3m" and got["hashDefault"] == "#"
    assert got["hashSort"] == "#?chokepoint=chokepoint1&range=3m&sort=total7&dir=asc"
    assert got["slice"]["x"] == ["2026-12-19", "2026-12-20"]
    assert got["view"] == {"x": ["2026-12-19", "2026-12-20"], "total": [4, 6], "tanker": [1, 2], "cargo": [3, 4],
      "container": [1, 2], "dry_bulk": [1, 1], "general_cargo": [1, 0], "roro": [0, 1],
      "capacity": [100, 200], "capacity_tanker": [50, 100], "capacity_cargo": [50, 100]}
    assert got["one"]["x"] == ["2026-09-01", "2026-12-19", "2026-12-20"]
    assert got["shareView"]["x"] == ["2026-12-19", "2026-12-20"]
    assert got["shareView"]["ships"] == [0.25, 0.3333333333333333]
    assert got["shareView"]["cargo"] == [0.5, 0.5]
    assert got["shareNull"]["ships"] == [None] and got["shareNull"]["cargo"] == [None]
    assert [x["name"] for x in got["mix"]] == ["Tanker", "Container", "Dry bulk", "General cargo", "Ro-ro"]
    assert got["mix"][0]["last"] == 2 and abs(got["mix"][0]["share"] - 2 / 6) < 1e-9
    assert got["mix"][0]["avg7"] == 1.5 and got["mix"][0]["avg30"] == 1 and got["mix"][0]["chg7"] == 0.2
    assert got["mix"][1]["avg30"] is None and got["mix"][4]["avg7"] == 1
    assert all(x["last"] is None and x["share"] is None and x["avg7"] is None and x["chg7"] is None for x in got["mixEmpty"])
    assert got["count"] == "6" and got["avg"] == "5.5" and got["volume"] == "1.50M t" and got["change"] == "+13%"
    assert got["shareTxt"] == ["25.0%", "–"]
    assert got["dash"] == ["–", "–", "–", "–"]
    assert got["summary"] == "Strait of Hormuz: 5.5 ships a day, 1.5 tankers"
    assert got["summaryEmpty"] == "Latest day 20 Dec 2026"
    assert got["rows"][0]["id"] == "chokepoint6" and got["rows"][0]["date"] == "2026-12-20"
    assert got["rows"][0]["share"]["avg7"]["tanker"] == 0.2727
    assert got["sortDesc"] == ["chokepoint1", "chokepoint6", "chokepoint9"]
    assert got["sortAsc"] == ["chokepoint6", "chokepoint1", "chokepoint9"]
    assert got["sortName"] == ["chokepoint9", "chokepoint6", "chokepoint1"]
    assert got["leaders"]["ships"]["top"][0]["id"] == "c" and got["leaders"]["ships"]["bottom"][0]["id"] == "b"
    assert got["leaders"]["share"]["top"][0]["id"] == "b" and got["leaders"]["share"]["bottom"][0]["id"] == "a"
    assert got["leaders"]["cargo"]["top"][0]["id"] == "a" and got["leaders"]["cargo"]["bottom"][0]["id"] == "c"
    assert got["heat"]["x"] == ["2026-12-19", "2026-12-20"]
    assert got["heat"]["rows"] == [{"id": "a", "name": "A", "values": [4, 6]},
      {"id": "b", "name": "B", "values": [None, 9]}]
