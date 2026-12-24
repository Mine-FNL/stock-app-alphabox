"""The Macro screens' sums (web/macro.js, run in node with web/risk-math.js) against separate numpy and pandas versions."""
import json
import pathlib
import subprocess

import numpy as np
import pandas as pd
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def js(body: str, **data):
    """Run `body` with M (MACRO.math), R (RISK) and D (data) in node; it returns what to send back."""
    code = (f"const M=require({json.dumps(str(ROOT / 'web/macro.js'))}),R=require({json.dumps(str(ROOT / 'web/risk-math.js'))});"
            f"const D=JSON.parse(require('fs').readFileSync(0));const out=(()=>{{{body}}})();console.log(JSON.stringify(out,(k,v)=>ArrayBuffer.isView(v)?Array.from(v):(typeof v==='number'&&!isFinite(v)?null:v)))")
    r = subprocess.run(["node", "-e", code], input=json.dumps(data, default=lambda x: x.tolist()), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@pytest.fixture(scope="module")
def days():
    """Two years of weekday returns for the idea funds and a 'stock' built from them with known betas."""
    g = np.random.default_rng(8)
    d = pd.bdate_range("2023-01-02", "2024-12-31")
    funds = {t: g.normal(0, s, len(d)) for t, s in (("SPY", .01), ("IEF", .004), ("HYG", .005), ("UUP", .003), ("USO", .02), ("GLD", .009), ("TIP", .004))}
    funds["HYG"] = funds["HYG"] + .3 * funds["SPY"]
    stock = 1.2 * funds["SPY"] - 1.5 * funds["IEF"] + .4 * funds["USO"] + g.normal(0, .006, len(d))
    return d, funds, stock


def test_weeks_and_months(days):
    d, f, _ = days
    r = f["SPY"].copy()
    r[10] = np.nan                                                    # a missing day spoils its week, never counts as zero
    keys = [x.strftime("%Y%m%d") for x in d]
    got = js("return {w:M.periods(D.d,D.r),m:M.periods(D.d,D.r,M.monthOf),k:M.weekOf('20241225')}", d=keys, r=[None if np.isnan(x) else x for x in r])
    s = pd.Series(r, d)
    week = s.groupby(d.to_period("W-SUN").start_time).apply(lambda x: np.nan if x.isna().any() else np.prod(1 + x) - 1)
    month = s.groupby(d.to_period("M")).apply(lambda x: np.nan if x.isna().any() else np.prod(1 + x) - 1)
    assert got["w"]["keys"] == [x.strftime("%Y%m%d") for x in week.index] and got["k"] == "20241223"
    assert np.allclose([np.nan if v is None else v for v in got["w"]["v"]], week.to_numpy(), equal_nan=True)
    assert np.allclose([np.nan if v is None else v for v in got["m"]["v"]], month.to_numpy(), equal_nan=True)


def test_exposures_recover_the_betas(days):
    d, f, stock = days
    keys = [x.strftime("%Y%m%d") for x in d]
    got = js("""const P={};for(const t in D.f)P[t]=M.periods(D.d,D.f[t]).v;const y=M.periods(D.d,D.y).v,F=M.ideas(P);
              return {x:M.exposures(R,y,F,1e9),F:F.map(([n,v])=>[n,v]),y}""", d=keys, f=f, y=stock)
    F = np.column_stack([v for _, v in got["F"]])
    y = np.array(got["y"])
    names = [n for n, _ in got["F"]]
    A = np.column_stack([np.ones(len(y)), F])
    b = np.linalg.lstsq(A, y, rcond=None)[0][1:]
    x = got["x"]
    assert x["names"] == names and np.allclose(x["b"], b)
    assert np.allclose(x["typical"], b * F.std(axis=0, ddof=1) * np.sqrt(52 / 12))
    # the weekly betas come back near the daily ones the stock was built from (rates rising is IEF flipped)
    assert abs(x["b"][names.index("Market")] - 1.2) < .15 and abs(x["b"][names.index("Rates rising")] - 1.5) < .35 and abs(x["b"][names.index("Oil")] - .4) < .1
    assert abs(x["t"][names.index("Gold")]) < 3


def test_regimes():
    cond = np.array([.01, .02, -.03, .01, .02, .01, -.05, -.02, .01, .03, .02, .04])
    out = np.array([.1, .2, .3, .4, .5, .6, .7, .8, .9, 1.0, 1.1, 1.2])
    got = js("return M.regimes(Float64Array.from(D.c),[Float64Array.from(D.o)])", c=cond, o=out)
    g = pd.Series(1 + cond).rolling(6).apply(np.prod, raw=True) - 1
    up, down = g > 0, (g <= 0) & g.notna()
    assert got["up"] == up.sum() and got["down"] == down.sum()
    assert np.allclose(got["avg"][0], [out[up].mean(), out[down].mean()])


def test_move(days):
    _, f, _ = days
    r = f["USO"]
    got = js("return M.move(Float64Array.from(D.r),21)", r=r)
    v = np.prod(1 + r[-21:]) - 1
    assert np.isclose(got["v"], v) and np.isclose(got["z"], v / (r.std(ddof=1) * np.sqrt(21)))
