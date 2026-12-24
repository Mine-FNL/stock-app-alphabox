"""The Margin calls screen's sums (web/margin.js, run in node) against separate numpy versions."""
import json
import pathlib
import subprocess

import numpy as np
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
JS = ROOT / "web/margin.js"


def js(body: str, **data):
    """Run `body` with M (MARGIN.math) and D (data) in node; it returns what to send back."""
    code = f"const M=require({json.dumps(str(JS))});const D=JSON.parse(require('fs').readFileSync(0));const out=(()=>{{{body}}})();console.log(JSON.stringify(out))"
    r = subprocess.run(["node", "-e", code], input=json.dumps(data, default=lambda x: x.tolist()), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@pytest.mark.parametrize("side,lev,upkeep", [("long", 1.5, .25), ("long", 2, .25), ("long", 3, .25), ("long", 2, .40),
                                             ("short", 2, .30), ("short", 3, .25), ("short", 1.5, .30)])
def test_call_price_matches_the_rule(side, lev, upkeep):
    got = js("return M.callPrice(D.side, 100, D.lev, D.upkeep)", side=side, lev=lev, upkeep=upkeep)
    ratio = (1 + 1 / lev) / (1 + upkeep) if side == "short" else (lev - 1) / (lev * (1 - upkeep))
    assert got["room"] is True
    assert np.isclose(got["price"], 100 * ratio)
    assert np.isclose(got["move"], ratio - 1)
    expected_move = abs(ratio - 1)
    assert np.isclose(js("return M.toCall(D.side, D.c)", side=side, c=got), expected_move)
    assert (got["move"] > 0) == (side == "short")


@pytest.mark.parametrize("side,lev,upkeep", [("long", 4, .25), ("long", 2, .50), ("long", 3, .40), ("short", 4, .30), ("short", 3, .50)])
def test_no_room_when_equity_is_at_the_floor(side, lev, upkeep):
    got = js("return M.callPrice(D.side, 100, D.lev, D.upkeep)", side=side, lev=lev, upkeep=upkeep)
    assert got == {"price": None, "move": None, "room": False}
    assert js("return M.toCall(D.side, D.c)", side=side, c=got) is None


def test_bad_inputs_give_no_call():
    for args in [(0, 2, .25), (100, 1, .25), (100, 2, 1.0), (100, 2, -0.1)]:
        got = js("return M.callPrice('long', ...D.a)", a=args)
        assert got["room"] is False and got["price"] is None


def test_path_is_distance_from_the_running_high_or_low():
    closes = [10, 12, 9, 11, 15, 8, 7, 14]
    for side in ("long", "short"):
        got = np.array(js("return M.path(D.c, D.side)", c=closes, side=side))
        if side == "long":
            ref = np.array(closes) / np.maximum.accumulate(closes) - 1
        else:
            ref = np.array(closes) / np.minimum.accumulate(closes) - 1
        assert np.allclose(got, ref)
        assert (got <= 0).all() if side == "long" else (got >= 0).all()


def episodes_ref(closes, side, move):
    extreme = closes[0]
    hit = False
    count = 0
    worst = 0.0
    for v in closes:
        if side == "short":
            extreme = min(extreme, v)
            r = v / extreme - 1
        else:
            extreme = max(extreme, v)
            r = 1 - v / extreme
        worst = max(worst, r)
        if r >= move - 1e-12 and not hit:
            count += 1
            hit = True
        if r == 0:
            hit = False
    return {"count": count, "worst": worst}


def test_episodes_count_each_fall_from_a_high_once():
    closes = [100, 120, 110, 90, 95, 119, 130, 100, 140, 105, 104, 160]
    for move in (.05, .20, .25, .30, .90):
        got = js("return M.episodes(D.c, 'long', D.m)", c=closes, m=move)
        ref = episodes_ref(closes, "long", move)
        assert got["count"] == ref["count"]
        assert np.isclose(got["worst"], ref["worst"])


def test_episodes_count_each_rise_from_a_low_once():
    closes = [100, 80, 90, 100, 70, 80, 120, 60, 50]
    for move in (.05, .20, .50, .80):
        got = js("return M.episodes(D.c, 'short', D.m)", c=closes, m=move)
        ref = episodes_ref(closes, "short", move)
        assert got["count"] == ref["count"]
        assert np.isclose(got["worst"], ref["worst"])


def test_episodes_against_random_walks():
    g = np.random.default_rng(4)
    closes = np.exp(np.cumsum(g.normal(0, .02, 3000))).round(4) + .5
    for side in ("long", "short"):
        for move in (.1, .25, .5):
            got = js("return M.episodes(D.c, D.side, D.m)", c=closes, side=side, m=move)
            ref = episodes_ref(closes.tolist(), side, move)
            assert got["count"] == ref["count"]
            assert np.isclose(got["worst"], ref["worst"])
