"""The Volatility screen's sums (web/vol.js, run in node) against separate numpy and scipy versions."""
import json
import pathlib
import subprocess

import numpy as np
import pytest
from scipy import optimize, stats

ROOT = pathlib.Path(__file__).resolve().parents[1]
JS = ROOT / "web/vol.js"
LN2 = np.log(2)


def js(body: str, **data):
    """Run `body` with V (VOL.math) and D (data) in node; it returns what to send back."""
    code = f"const V=require({json.dumps(str(JS))});const D=JSON.parse(require('fs').readFileSync(0));const out=(()=>{{{body}}})();console.log(JSON.stringify(out,(k,v)=>ArrayBuffer.isView(v)?Array.from(v):v))"
    r = subprocess.run(["node", "-e", code], input=json.dumps(data, default=lambda x: x.tolist()), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@pytest.fixture(scope="module")
def bars():
    """Daily bars from a GARCH-like process with fat tails, opens that gap from the last close, and a 2-for-1 split on day 900."""
    g = np.random.default_rng(11)
    n, s2, close, out = 1500, 1e-4, [50.0], []
    for _ in range(n):
        e = np.sqrt(s2) * g.standard_t(5) / np.sqrt(5 / 3)
        s2 = 2e-6 + .08 * e * e + .9 * s2
        close.append(close[-1] * np.exp(e))
    c = np.array(close)
    o = c[:-1] * np.exp(g.normal(0, .004, n))
    hi = np.maximum(o, c[1:]) * np.exp(np.abs(g.normal(0, .006, n)))
    lo = np.minimum(o, c[1:]) * np.exp(-np.abs(g.normal(0, .006, n)))
    u = c.copy()
    u[:901] *= 2                              # before the split the shares traded at twice the price
    return {"o": np.r_[c[0], o], "h": np.r_[c[0], hi], "l": np.r_[c[0], lo], "c": c, "u": u}


def test_returns_use_the_unadjusted_close_except_on_splits(bars):
    got = np.array(js("return V.returns(D.c, D.u)", c=bars["c"], u=bars["u"]))
    assert np.allclose(got, np.diff(np.log(bars["c"])))
    # rounding the adjusted close (as old prices of split stocks are) doesn't leak into the returns
    rough = np.round(bars["c"] / 400, 3)
    got = np.array(js("return V.returns(D.c, D.u)", c=rough, u=bars["u"]))
    keep = np.arange(len(got)) != 900                                # the split day itself can only use the adjusted close
    assert np.allclose(got[keep], np.diff(np.log(bars["c"]))[keep], atol=1e-9)


def test_rolling_and_cone(bars):
    r = np.diff(np.log(bars["c"]))
    got = js("const r=V.returns(D.c);return {roll:V.rolling(r,21),cone:V.cone(r,5)}", c=bars["c"])
    roll = np.array([np.nan if x is None else x for x in got["roll"]])
    want = np.array([np.nan] * 20 + [r[i - 20:i + 1].std(ddof=1) * np.sqrt(252) for i in range(20, len(r))])
    assert np.allclose(roll, want, equal_nan=True)
    k = next(x for x in got["cone"] if x["n"] == 21)
    v = want[len(r) - 5 * 252 + 20:]
    assert np.allclose(k["p"], np.quantile(v, [0, .1, .25, .5, .75, .9, 1])) and np.isclose(k["now"], want[-1])
    assert np.isclose(k["rank"], (v < want[-1]).mean())


def test_estimators(bars):
    n = 63
    got = js("return V.estimators(D, 63)", **bars)
    o, h, l, c = (bars[k][-n:] for k in "ohlc")
    p = bars["c"][-n - 1:-1]
    hl, co = np.log(h / l), np.log(c / o)
    rs = np.log(h / c) * np.log(h / o) + np.log(l / c) * np.log(l / o)
    k = .34 / (1.34 + (n + 1) / (n - 1))
    want = {"cc": np.diff(np.log(bars["c"][-n - 1:])).std(ddof=1) * np.sqrt(252),
            "park": np.sqrt((hl ** 2).mean() / (4 * LN2) * 252),
            "gk": np.sqrt((.5 * hl ** 2 - (2 * LN2 - 1) * co ** 2).mean() * 252),
            "rs": np.sqrt(rs.mean() * 252),
            "yz": np.sqrt((np.log(o / p).var(ddof=1) + k * co.var(ddof=1) + (1 - k) * rs.mean()) * 252)}
    for key, w in want.items():
        assert np.isclose(got[key], w), key
    # bars with closes only (high = low) give no range estimates, never zero
    flat = {k: bars["c"] for k in "ohlc"}
    got = js("return V.estimators(D, 63)", **flat)
    assert got["park"] is None and got["yz"] is None and got["cc"] > 0


def test_garch_finds_the_maximum_likelihood(bars):
    r = np.diff(np.log(bars["c"]))
    got = js("const g=V.garch(V.returns(D.c));return {a:g.a,b:g.b,ll:g.ll,next:g.next,v:g.v,t:[5,21,252].map(T=>V.term(g,T))}", c=bars["c"])
    e = r - r.mean()
    v = (e ** 2).mean()

    def nll(p):
        a, b = p
        if a <= 0 or b <= 0 or a + b >= .9995:
            return 1e10
        s2, L = v, 0.0
        for x in e:
            L += .5 * (np.log(2 * np.pi * s2) + x * x / s2)
            s2 = v * (1 - a - b) + a * x * x + b * s2
        return L
    best = min((optimize.minimize(nll, x0, method="Nelder-Mead", options={"xatol": 1e-8, "fatol": 1e-8}) for x0 in ([.05, .9], [.1, .85])), key=lambda z: z.fun)
    assert got["ll"] >= -best.fun - 1e-3                              # at least as likely as scipy's answer
    assert abs(got["a"] - best.x[0]) < .01 and abs(got["b"] - best.x[1]) < .02
    assert 0 < got["a"] < .25 and .6 < got["b"] < 1                  # near the process the bars came from
    p = got["a"] + got["b"]
    for T, t in zip([5, 21, 252], got["t"]):
        avg = np.mean([v + (got["next"] - v) * p ** (h - 1) for h in range(1, T + 1)])
        assert np.isclose(t, np.sqrt(avg * 252))


def test_black_scholes_and_implied_volatility():
    K, t, vol = np.array([.8, .95, 1, 1.1, 1.3]), .25, .32
    d1 = -np.log(K) / (vol * np.sqrt(t)) + vol * np.sqrt(t) / 2
    call = stats.norm.cdf(d1) - K * stats.norm.cdf(d1 - vol * np.sqrt(t))
    got = js("return {c:D.K.map(K=>V.bs(K,.25,.32,false)),p:D.K.map(K=>V.bs(K,.25,.32,true)),iv:D.K.map((K,i)=>V.implied(D.c[i],K,.25,false)),n:D.z.map(V.ncdf)}", K=K, c=call, z=[-3, -1, 0, .7, 2])
    assert np.allclose(got["c"], call, atol=2e-7) and np.allclose(got["p"], call - 1 + K, atol=2e-7)
    assert np.allclose(got["iv"], vol, atol=1e-5)
    assert np.allclose(got["n"], stats.norm.cdf([-3, -1, 0, .7, 2]), atol=2e-7)


def test_surface_is_flat_for_normal_moves_and_skewed_for_crashes():
    g = np.random.default_rng(3)
    normal = g.standard_normal(5000)
    crash = np.where(g.random(5000) < .02, -4.0, g.standard_normal(5000) * .9 + .08)        # rare big falls
    body = "const S=V.surface(V.simulate({w:1e-4,a:0,b:0,next:1e-4,z:Float64Array.from(D.z)},[21,63],20000,5));return S.map(x=>x.v)"
    flat = js(body, z=normal)
    want = .01 * np.sqrt(252)
    for row in flat:
        mid = [v for v, k in zip(row, [.7, .75, .8, .85, .9, .95, 1, 1.05, 1.1, 1.15, 1.2, 1.25, 1.3]) if v is not None and .85 <= k <= 1.15]
        assert np.allclose(mid, want, rtol=.04)
    skew = js(body, z=crash)[0]
    assert skew[4] > skew[6] > skew[8]                              # strike 90% above 100% above 110%: puts dearer
