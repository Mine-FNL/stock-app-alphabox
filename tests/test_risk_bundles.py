"""The risk page's price bundles: the builder (scripts/build_risk_data.py) and the readers (web/risk-run.js, used by the page and
the API) must put every ticker in the same bundle, or the page can't find a holding's prices."""
import importlib.util
import json
import pathlib
import shutil
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("build_risk_data", ROOT / "scripts" / "build_risk_data.py")
B = importlib.util.module_from_spec(spec)
spec.loader.exec_module(B)

TICKERS = ["AAPL", "BRK.B", "BRK-B", "BTC-USD", "SPY", "A", "ZZZZ", "GOOGL", "^VIX", "Ünï"]


def test_shards_spread_and_stay_in_range():
    got = [B.shard(f"T{i}") for i in range(6000)]
    assert min(got) >= 0 and max(got) < B.SHARDS
    assert len(set(got)) > B.SHARDS * 0.99        # nearly every bundle used, so none is large


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_page_finds_the_bundle_the_builder_wrote():
    js = (f"const R = require({json.dumps(str(ROOT / 'web' / 'risk-run.js'))});"
          f"console.log(JSON.stringify({json.dumps(TICKERS)}.map(t => R.file({{shards: {B.SHARDS}}}, t))));")
    out = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)
    assert out == [{"path": f"p/{B.shard(t)}.json", "key": t} for t in TICKERS]


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_old_layout_still_read():
    js = f"const R = require({json.dumps(str(ROOT / 'web' / 'risk-run.js'))}); console.log(JSON.stringify(R.file({{}}, 'BRK.B')));"
    out = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)
    assert out == {"path": "BRK.B.json", "key": None}
