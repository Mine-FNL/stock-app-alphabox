"""Broker exports (tests/brokers/, laid out like each broker's own file) read by web/brokers.js, then web/risk-math.js, in node."""
import json
import pathlib
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
CODE = """const R=require(%s),B=require(%s),t=require('fs').readFileSync(0,'utf8'),b=B.read(t);
if(b&&b.error){console.log(JSON.stringify({error:b.error}));}else{const p=R.parse(b?b.text:t);console.log(JSON.stringify({broker:b&&b.broker,kind:p.kind,
rows:p.rows.map(r=>[R.CASH.test(r.t)?'CASH':r.t,r.q])}));}""" % (json.dumps(str(ROOT / "web/risk-math.js")), json.dumps(str(ROOT / "web/brokers.js")))
POSITIONS = [["AAPL", 33865], ["SPY", 20700], ["CASH", 5435]]


def read(name: str) -> dict:
    r = subprocess.run(["node", "-e", CODE], input=(ROOT / "tests/brokers" / name).read_text(), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@pytest.mark.parametrize("name", ["schwab.csv", "tdameritrade.csv", "fidelity.csv", "ibkr.csv", "vanguard.csv", "etrade.csv"])
def test_positions_files(name):
    got = read(name)
    assert got["kind"] == "value" and sorted(got["rows"]) == sorted(POSITIONS), got


def test_ibkr_flex_leaves_out_options():
    assert read("ibkr-flex.csv")["rows"] == [["AAPL", 33865], ["SPY", 20700]]


def test_trade_history_is_refused():
    assert "Robinhood" in read("robinhood.csv")["error"]
