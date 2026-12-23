"""A push deploys the pages with the data the site already serves (scripts/live_data.py), here without the network."""
import pathlib
import shutil
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import live_data as live  # noqa: E402


@pytest.fixture
def site(tmp_path, monkeypatch):
    """A deployed site, its list and status on a pretend S3, and an empty data folder to pull into."""
    s3, site, data = tmp_path / "s3", tmp_path / "site", tmp_path / "data"
    for d in (s3, data, site / "stock-data/debt", site / "risk-data"):
        d.mkdir(parents=True)
    for f in ("stock-data/index.json", "stock-data/debt/M.json", "risk-data/index.json", "index.html", "status.json"):
        (site / f).write_text(f)

    def aws(a, b):
        f = lambda x: s3 / str(x)[len(live.SHELF):] if str(x).startswith("s3://") else pathlib.Path(x)             # noqa: E731
        shutil.copy(f(a), f(b))
    monkeypatch.setattr(live, "aws", aws)
    monkeypatch.setattr(live, "LIST", data / "status/site-files.txt.gz")
    monkeypatch.setattr(live.stockapp, "DATA", data)
    monkeypatch.setattr(live.stockapp, "DERIVED", data / "derived")
    monkeypatch.setattr(live.time, "sleep", lambda s: None)

    def download(files, folder):
        for f in files:
            (folder / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(site / f, folder / f)
    monkeypatch.setattr(live, "download", download)
    live.record(site)
    return site, data


def test_pull_brings_down_what_the_site_serves(site):
    folder, data = site
    live.pull()
    got = {str(p.relative_to(data / "derived")): p.read_text() for p in (data / "derived").rglob("*") if p.is_file()}
    assert got == {"stock-lookup/site/index.json": "stock-data/index.json", "stock-lookup/site/debt/M.json": "stock-data/debt/M.json", "risk-page/site/index.json": "risk-data/index.json", "status/status.json": "status.json"}
    live.same()
    (folder / "stock-data/index.json").write_text("newer")
    before = live.LIST.read_bytes()                           # another machine deploys: the list on S3 changes, the one here doesn't
    live.record(folder)
    live.LIST.write_bytes(before)
    with pytest.raises(SystemExit, match="changed"):
        live.same()


def test_data_that_does_not_match_is_never_deployed(site):
    folder, data = site
    (folder / "risk-data/index.json").write_text("half a deploy")
    with pytest.raises(SystemExit, match="doesn't match"):
        live.pull(tries=2)
    assert not (data / "derived").exists()


def test_built_data_is_never_replaced(site):
    _, data = site
    (data / "derived/stock-lookup/site").mkdir(parents=True)
    with pytest.raises(SystemExit, match="already here"):
        live.pull()
