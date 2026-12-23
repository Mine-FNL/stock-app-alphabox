"""The Portfolio Risk page's sums (web/risk-math.js, run in node) against separate numpy and scipy versions."""
import json
import pathlib
import subprocess

import numpy as np
import pytest
from scipy import stats

ROOT = pathlib.Path(__file__).resolve().parents[1]
JS = ROOT / "web/risk-math.js"


def js(body: str, **data):
    """Run `body` with R (the module) and D (data) in node; it returns what to send back."""
    code = f"const R=require({json.dumps(str(JS))});const D=JSON.parse(require('fs').readFileSync(0));const out=(()=>{{{body}}})();console.log(JSON.stringify(out,(k,v)=>ArrayBuffer.isView(v)?Array.from(v):v))"
    r = subprocess.run(["node", "-e", code], input=json.dumps(data, default=lambda x: x.tolist()), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@pytest.fixture(scope="module")
def x():
    g = np.random.default_rng(4)
    common = g.standard_t(4, 900) * .008
    return np.column_stack([common * b + g.standard_t(5, 900) * s for b, s in ((1, .004), (1.4, .012), (.2, .003), (-.3, .006), (.9, .02))])


def test_distributions():
    p = [.001, .01, .02, .05, .3, .5, .8, .99, .999]
    got = js("return {i:D.p.map(R.inv),c:D.z.map(R.cdf),k:D.q.map(R.chi1)}", p=p, z=[-3, -1, 0, .5, 2.5], q=[.1, 1, 3.84, 10])
    assert np.allclose(got["i"], stats.norm.ppf(p), atol=1e-7) and np.allclose(got["c"], stats.norm.cdf([-3, -1, 0, .5, 2.5]), atol=2e-7)
    assert np.allclose(got["k"], stats.chi2.sf([.1, 1, 3.84, 10], 1), atol=3e-7)


def test_moments_and_quantile(x):
    r = x[:, 1]
    got = js("return {m:R.moments(D.r),s:R.sd(D.r),q:R.quantile(D.r,.01)}", r=r)
    assert np.allclose([got["m"]["skew"], got["m"]["kurt"], got["s"], got["q"]], [stats.skew(r), stats.kurtosis(r), r.std(ddof=1), np.quantile(r, .01)])


def test_regression_with_newey_west_errors(x):
    y, F = x[:, 1], x[:, [0, 2, 3]]
    got = js("return R.ols(D.y,D.F)", y=y, F=F.T)
    A = np.column_stack([np.ones(len(y)), F])
    b, *_ = np.linalg.lstsq(A, y, rcond=None)
    e = y - A @ b
    n, L = len(y), int(4 * (len(y) / 100) ** (2 / 9))
    u = A * e[:, None]
    M = u.T @ u
    for k in range(1, L + 1):
        g = u[k:].T @ u[:-k]
        M += (1 - k / (L + 1)) * (g + g.T)
    inv = np.linalg.inv(A.T @ A)
    se = np.sqrt(np.diag(inv @ M @ inv))
    assert np.allclose([got["alpha"], *got["b"]], b) and np.allclose([got["alpha_t"], *got["t"]], b / se) and np.isclose(got["r2"], 1 - e.var() / y.var())


def test_ledoit_wolf_constant_correlation(x):
    got = js("return R.ledoitWolf(D.X)", X=x.T)
    X = x - x.mean(0)
    T, N = X.shape
    S = X.T @ X / T
    s = np.sqrt(np.diag(S))
    rb = (np.sum(S / np.outer(s, s)) - N) / (N * (N - 1))
    prior = rb * np.outer(s, s)
    np.fill_diagonal(prior, np.diag(S))
    pi = np.array([[np.mean((X[:, i] * X[:, j] - S[i, j]) ** 2) for j in range(N)] for i in range(N)])
    th = np.array([[np.mean((X[:, i] ** 2 - S[i, i]) * (X[:, i] * X[:, j] - S[i, j])) for j in range(N)] for i in range(N)])
    off = ~np.eye(N, dtype=bool)
    rho = np.trace(pi) + (rb * np.outer(1 / s, s) * th)[off].sum()
    d = np.clip((pi.sum() - rho) / ((S - prior) ** 2).sum() / T, 0, 1)
    assert 0 < d < 1 and np.isclose(got["shrink"], d) and np.allclose(got["S"], d * prior + (1 - d) * S)


def test_value_at_risk_and_shortfall(x):
    r = x[:, 1]
    got = js("return R.atRisk(D.r,.99)", r=r)
    q = np.quantile(r, .01)
    assert np.isclose(got["hist"]["var"], -q) and np.isclose(got["hist"]["es"], -r[r <= q].mean())
    m, s, z, a, k = r.mean(), r.std(ddof=1), stats.norm.ppf(.01), stats.skew(r), stats.kurtosis(r)
    assert np.isclose(got["normal"]["var"], -(m + z * s)) and np.isclose(got["normal"]["es"], -(m - s * stats.norm.pdf(z) / .01))
    w = z + (z**2 - 1) * a / 6 + (z**3 - 3 * z) * k / 24 - (2 * z**3 - 5 * z) * a**2 / 36
    assert np.isclose(got["bent"]["var"], -(m + s * w))
    v = np.mean(r[:60] ** 2)
    sig = [np.sqrt(v)]
    for y in r:
        v = .94 * v + .06 * y * y
        sig.append(np.sqrt(v))
    assert np.isclose(got["now"]["var"], -np.quantile(r / sig[:-1], .01) * sig[-1]) and got["range"][0] <= got["hist"]["var"] <= got["range"][1]


def test_kupiec_and_christoffersen_against_the_likelihoods():
    hit = np.zeros(500, int)
    hit[[40, 41, 120, 300, 301, 302, 420, 480]] = 1
    got = js("return {k:R.kupiec(8,500,.01),c:R.christoffersen(D.h.map(Boolean))}", h=hit)
    ll = lambda p: stats.binom.logpmf(8, 500, p)
    assert np.isclose(got["k"]["lr"], -2 * (ll(.01) - ll(8 / 500))) and np.isclose(got["k"]["p"], stats.chi2.sf(got["k"]["lr"], 1), atol=1e-6)
    n = np.zeros((2, 2))
    for a, b in zip(hit[:-1], hit[1:]):
        n[a, b] += 1
    bern = lambda k, m, p: k * np.log(p) + (m - k) * np.log(1 - p)
    lr = -2 * (bern(n[:, 1].sum(), 499, n[:, 1].sum() / 499) - bern(n[0, 1], n[0].sum(), n[0, 1] / n[0].sum()) - bern(n[1, 1], n[1].sum(), n[1, 1] / n[1].sum()))
    assert np.isclose(got["c"]["lr"], lr)


def test_backtest_never_sees_the_day_it_judges(x):
    r = x[:, 0].copy()
    a = js("return R.backtest(Float64Array.from(D.r)).m.hist.line", r=r)
    b = r.copy()
    b[-1] = -.5
    c = js("return R.backtest(Float64Array.from(D.r)).m.now.line", r=r)
    d = js("return R.backtest(Float64Array.from(D.r)).m.now.line", r=b)
    assert np.allclose(c, d) and np.isclose(a[-1], -np.quantile(r[-501:-1], .01)) and len(a) == 400


def test_drawdown_record_and_sharpe_error(x):
    r = x[:, 0] + .0004
    got = js("return R.record(Float64Array.from(D.r),new Float64Array(D.r.length).fill(.0001))", r=r)
    v = np.cumprod(1 + r)
    dd = v / np.maximum.accumulate(np.r_[1, v])[1:] - 1
    e = r - .0001
    sr = e.mean() / e.std(ddof=1)
    assert np.isclose(got["path"]["worst"], dd.min()) and np.isclose(got["sharpe"], sr * 252**.5) and np.isclose(got["cagr"], v[-1] ** (252 / len(r)) - 1)
    assert np.isclose(got["sharpe_se"], np.sqrt((1 + sr**2 / 2 - stats.skew(e) * sr + stats.kurtosis(e) / 4 * sr**2) / len(r) * 252))


SET = "const n=D.X[0].length;const F=D.F.map(f=>Float64Array.from(f));const d={rf:new Float64Array(n).fill(.0001),F,stop:n-20};const held=D.X.map((r,i)=>({t:'A'+i,w:D.w[i],r:Float64Array.from(r,v=>v??NaN)}));"


def world():
    g = np.random.default_rng(9)
    F = g.standard_t(5, (8, 1500)) * .005
    B = g.normal(0, .5, (4, 8)) + np.eye(4, 8)
    return F, B, .0001 + B @ F + g.normal(0, .006, (4, 1500))


def test_portfolio_shares_add_up_and_match_numpy():
    F, B, X = world()
    w = np.array([.5, .4, .3, -.4])
    got = js(SET + "const A=R.analyse(d,held,{look:756});return {share:A.share,parts:A.parts,own:A.own,vol:A.vol,win:A.win,beta:A.beta,cash:A.cash,es:R.tailShare(A,.95),filled:A.filled,names:A.names}", X=X, F=F, w=w)
    p = w @ X + .2 * .0001
    assert np.allclose(got["win"], p[-756:]) and np.isclose(got["cash"], .2) and got["filled"] == 0
    assert np.isclose(sum(got["share"]), 1) and np.isclose(sum(got["parts"]) + got["own"], 1) and np.isclose(got["vol"]["plain"], p[-756:].std(ddof=1) * 252**.5)
    assert np.allclose(got["beta"], w @ B, atol=.15) and np.isclose(got["names"], 1 / np.sum((np.abs(w) / 1.6) ** 2))
    tail = p[-756:] <= np.quantile(p[-756:], .05)
    cash = .2 * .0001 / p[-756:][tail].mean()
    assert np.isclose(sum(got["es"]) + cash, 1)
    e = p[-776:-20] - .0001                    # the factor file ends 20 days early: the split uses the 756 days up to there
    f = F[:, -776:-20]
    b = np.linalg.lstsq(np.column_stack([np.ones(e.size), f.T]), e, rcond=None)[0][1:]
    assert np.allclose(got["parts"], b * (np.cov(f) @ b) / e.var(ddof=1))


def test_missing_history_is_filled_and_counted_and_too_little_is_left_out():
    F, _, X = world()
    X = [[None if t < 1200 else v for t, v in enumerate(X[0])], X[1].tolist(), [None if t < 1400 else v for t, v in enumerate(X[2])]]
    got = js(SET + "const A=R.analyse(d,held,{look:756});return {left:A.left,filled:A.filled,n:A.H.length,from:A.from,bad:A.p.some(v=>!Number.isFinite(v)),now:R.replay(d,A,100,120),late:R.replay(d,A,1300,1320)}", X=X, F=F, w=[.5, .5, .1])
    assert got["left"] == ["A2"] and got["n"] == 2 and not got["bad"] and np.isclose(got["filled"], .5 * 456 / 756)
    assert np.isclose(got["now"]["proxied"], .5) and got["late"]["proxied"] == 0
    assert np.isclose(got["late"]["by"][1]["r"], np.prod(1 + np.array(X[1][1301:1321])) - 1)


def test_shock_moves_the_others_as_they_usually_move():
    g = np.random.default_rng(1)
    C = np.cov(g.normal(size=(3, 200)) + g.normal(size=200))
    got = js("return {a:R.shock(D.C,[1,2,3],{0:-.2},true),b:R.shock(D.C,[1,2,3],{0:-.2},false),c:R.shock(D.C,[1,2,3],{0:-.2,2:.1},true)}", C=C)
    f = -.2 * C[:, 0] / C[0, 0]
    assert np.allclose(got["a"]["f"], f) and np.isclose(got["a"]["total"], f @ [1, 2, 3]) and np.isclose(got["b"]["total"], -.2)
    assert np.isclose(got["c"]["f"][1], C[1, [0, 2]] @ np.linalg.solve(C[np.ix_([0, 2], [0, 2])], [-.2, .1]))


@pytest.mark.parametrize("text,kind,want", [
    ("AAPL, MSFT NVDA", "equal", {"AAPL": 1, "MSFT": 1, "NVDA": 1}), ("SPY 60%\nTLT 40%", "weight", {"SPY": .6, "TLT": .4}), ("SPY,60\nTLT,40", "weight", {"SPY": .6, "TLT": .4}),
    ("Symbol,Weight\nSPY,0.6\nTLT,-0.2", "weight", {"SPY": .6, "TLT": -.2}), ("AAPL 100\nMSFT -50", "shares", {"AAPL": 100, "MSFT": -50}), ("ticker;value\nAAPL;1000\nTotal;1000", "value", {"AAPL": 1000}),
    ('Symbol,Description,Quantity,Market Value\nAAPL,"Apple, Inc",10,"$3,386.50"\nXOM,Exxon,-5,"($500.00)"', "value", {"AAPL": 3386.5, "XOM": -500}), ("Ticker\tShares\nBRK.B\t12", "shares", {"BRK.B": 12}), ("Name,Ticker,Qty\nApple,AAPL,3", "shares", {"AAPL": 3})])
def test_reading_a_list(text, kind, want):
    got = js("return R.parse(D.x)", x=text)
    assert got["kind"] == kind and {r["t"]: pytest.approx(r["q"]) for r in got["rows"]} == want


def test_the_reader_can_overrule_how_amounts_are_read():
    got = js("return [R.parse(D.x,'shares'),R.parse(D.x,'equal'),R.parse('A 60\\nB 40','value'),R.parse('A 0.6\\nB 0.4\\nC x','shares')]", x="Symbol,Quantity,Market Value\nAAPL,10,$3000\nMSFT,5,$2000")
    assert [[r["q"] for r in g["rows"]] for g in got] == [[10, 5], [1, 1], [60, 40], [.6, .4]] and [g["kind"] for g in got] == ["shares", "equal", "value", "shares"]
    assert "No usable number for C" in got[3]["notes"][0]


def test_weights_from_shares_cash_and_longs_against_shorts():
    got = js("const p=t=>({A:10,B:20})[t];return [R.weigh([{t:'A',q:5},{t:'B',q:2},{t:'CASH',q:10},{t:'A',q:1}],'shares',p),R.weigh([{t:'A',q:100},{t:'B',q:-100}],'value',p),R.weigh([{t:'A',q:1},{t:'A',q:1},{t:'B',q:1}],'equal',p)]")
    assert np.allclose(got[0]["w"], [60 / 110, 40 / 110]) and got[0]["value"] == 110 and got[1]["base"] == "gross" and np.allclose(got[1]["w"], [.5, -.5]) and np.allclose(got[2]["w"], [.5, .5])


def test_return_files_hold_the_price_moves():
    import importlib.util
    import sys
    import pandas as pd
    sys.path.insert(0, str(ROOT))
    spec = importlib.util.spec_from_file_location("risk_data", ROOT / "scripts/build_risk_data.py")
    b = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(b)
    days = pd.bdate_range("2020-01-01", periods=100)
    px = pd.Series(np.cumprod(1 + np.random.default_rng(2).normal(0, .02, 100)), days).drop(days[[0, 1, 50]])
    r = b.on(days, px)
    assert np.isnan(r[[0, 1, 2, 50]]).all() and np.isclose(r[51], px[days[51]] / px[days[49]] - 1)          # the gap's move lands on the day after it
    f = b.pack(r)
    import base64
    back = np.frombuffer(base64.b64decode(f["r"]), "<i2")
    assert f["s"] == 3 and back[50 - 3] == b.MISSING and np.allclose(np.delete(back, 47) * f["k"], np.delete(r[3:], 47), atol=f["k"])
    assert b.pack(r[:40]) is None


def test_groups_match_scipy_average_linkage():
    from scipy.cluster.hierarchy import fcluster, linkage
    from scipy.spatial.distance import squareform
    g = np.random.default_rng(8)
    for n, cut in ((6, .5), (25, .4), (40, .3)):
        C = np.corrcoef(g.standard_normal((300, n)) + g.standard_normal((300, 4)) @ np.eye(4)[g.integers(0, 4, n)].T * 1.1, rowvar=False)
        want = fcluster(linkage(squareform(1 - C, checks=False), "average"), 1 - cut, "distance")
        got = js("return R.groups(D.C,D.cut)", C=C, cut=cut)
        assert sorted(map(sorted, got)) == sorted(np.flatnonzero(want == k).tolist() for k in set(want)) and 1 < len(got) < n


def test_crash_stretches_and_correlations_match_pandas():
    import pandas as pd
    g = np.random.default_rng(5)
    T, stop = 1300, 1280
    m = g.standard_normal(T) * .01
    m[300:321] -= .02
    m[700:721] -= .015
    e = g.standard_normal((T, 4)) * .01
    R = m[:, None] * [1, 1.2, .1, .8] + e
    R[300:321, 2] += m[300:321] * 2          # a holding that links up only in the crash
    R[:900, 3] = np.nan                      # one with history too short for 60 crash days
    w, rf = np.array([.4, .3, .3, 0]), np.full(T, .0001)
    got = js("const r=D.R.map(a=>Float64Array.from(a,v=>v==null?NaN:v)),vols=[.2,.3,.1,.2],corr=D.I;return R.crash({F:[D.m],rf:D.rf,stop:D.stop},{H:r.map(r=>({r})),w:D.w,vols,corr})",
             R=[[None if np.isnan(v) else v for v in c] for c in R.T], m=m, rf=rf, stop=stop, w=w, I=np.eye(4))
    spans = [(x["i"], x["j"]) for x in got["st"]]
    assert len(spans) == round(.1 * stop / 21) and all(b - a == 21 and b <= stop for a, b in spans) and all(q[0] >= p[1] for p, q in zip(spans, spans[1:]))
    worst = min(got["st"], key=lambda x: x["r"])
    roll = [np.prod(1 + m[i:i + 21] + rf[0]) - 1 for i in range(stop - 20)]
    assert worst["i"] == int(np.argmin(roll)) and np.isclose(worst["r"], min(roll))
    on = np.zeros(T, bool)
    for a, b in spans:
        on[a:b] = True
    f, rest = pd.DataFrame(R), ~on & (np.arange(T) < stop)
    rough, calm = f[on].corr().to_numpy()[:3, :3], f[rest].corr().to_numpy()[:3, :3]
    take = lambda k: np.array(got[k], float)[:3, :3]
    assert np.allclose(take("rough"), rough) and np.allclose(take("calm"), calm) and got["short"] == 3 and got["pairs"] == 3
    up = np.triu_indices(3, 1)
    assert np.isclose(got["worst"], rough[up].mean()) and np.isclose(got["usual"], calm[up].mean())
    s = w[:3] * [.2, .3, .1]
    assert np.allclose(got["vol"], [np.sqrt(s @ calm @ s), np.sqrt(s @ rough @ s)])


def test_crash_needs_enough_market_history():
    assert js("return R.stretches(D.m,400)", m=[.001, -.002] * 200) == []


def prices(T=700, N=6, seed=3):
    g = np.random.default_rng(seed)
    return g.standard_normal((T, 1)) * .01 * np.linspace(.2, 1.4, N) + g.standard_normal((T, N)) * .01


def test_rolling_average_correlation_is_the_average_of_every_pair():
    R = prices()
    R[:200, 5] = np.nan                      # 5 of 6 have prices: still enough to measure
    R[:100, 4] = np.nan                      # 4 of 6 don't
    got = js("return R.rolling({H:D.R.map(a=>({r:Float64Array.from(a,v=>v==null?NaN:v)}))})", R=[[None if np.isnan(v) else v for v in c] for c in R.T])
    assert got["at"][-1] == 699 and got["at"][0] - 62 in range(100, 105) and np.all(np.diff(got["at"]) == 5)
    for at, v, n in zip(got["at"], got["v"], got["n"]):
        x = R[at - 62:at + 1]
        x = x[:, ~np.isnan(x).any(0)]
        C = np.corrcoef(x, rowvar=False)
        assert n == x.shape[1] and np.isclose(v, C[np.triu_indices(n, 1)].mean())


def test_recent_links_against_the_rest_of_the_window():
    R = prices()
    got = js("return R.lately({a:200,H:D.R.map(a=>({r:Float64Array.from(a)}))})", R=R.T)
    for v, x in zip(got, (R[200:637], R[637:])):
        C = np.corrcoef(x, rowvar=False)
        assert np.allclose(v, (C.sum(0) - 1) / 5)


def test_adding_a_holding():
    R, g = prices(), np.random.default_rng(6)
    F, rf = g.standard_normal((8, 700)) * .005, np.full(700, .0001)
    body = """const d={F:D.F.map(a=>Float64Array.from(a)),rf:Float64Array.from(D.rf),stop:690},r=D.R.map(a=>Float64Array.from(a)),A=R.analyse(d,[0,1,2].map(i=>({t:'T'+i,w:D.w[i],r:r[i]})),{look:504});
      const f=(t,i,s,trim)=>{const z=R.adding(d,A,t,r[i],s,trim,504);return {w:z.B.w,cash:z.B.cash,before:z.before,after:z.after,main:z.B.vol.lw,held:z.held,corr:z.corr,at0:z.vol(0)}};return {a:f('N',4,.1,true),b:f('N',4,.1,false),c:f('T1',1,.1,true),p:A.p,short:R.adding(d,A,'X',r[0].map((v,i)=>i<650?NaN:v),.1,true,504)}"""
    got = js(body, F=F, rf=rf, R=R.T, w=[.5, .3, .1])
    assert np.allclose(got["a"]["w"], [.45, .27, .09, .1]) and np.isclose(got["a"]["cash"], .09) and np.allclose(got["b"]["w"], [.5, .3, .1, .1]) and np.isclose(got["b"]["cash"], 0)
    assert np.allclose(got["c"]["w"], [.45, .37, .09]) and got["c"]["held"] and not got["a"]["held"] and got["short"] is None
    for k in "abc":
        assert np.isclose(got[k]["after"], got[k]["main"]) and np.isclose(got[k]["before"], got[k]["at0"])
    assert np.isclose(got["a"]["corr"], np.corrcoef(np.array(got["p"])[196:], R[196:, 4])[0, 1])


BROKERS = {
    "lines above the header and a footer": ('"Positions for account Individual ...123 as of 04:05 PM ET, 12/11/2026"\n\n"Symbol","Description","Qty (Quantity)","Price","Mkt Val (Market Value)","% of Acct (% of Account)"\n"AAPL","APPLE INC","10","$200.00","$2,000.00","66.7%"\n"Cash & Cash Investments","--","--","--","$1,000.00","33.3%"\n"Account Total","--","--","--","$3,000.00","--"\n', {"AAPL": 2000, "CASH & CASH INVESTMENTS": 1000}),
    "a money-market fund and notes below": ('Account Number,Account Name,Symbol,Description,Quantity,Last Price,Current Value,Percent Of Account,Type\nX1,Main,SPAXX**,HELD IN MONEY MARKET,,,$500.00,25.00%,Cash\nX1,Main,MSFT,MICROSOFT,3,$500.00,"$1,500.00",75.00%,Cash\nX1,Main,Pending Activity,,,,$12.00,,\n\n"The data and information in this spreadsheet is provided to you solely for your use, and is not for distribution."\n"Date downloaded 12/12/2026"\n', {"SPAXX": 500, "MSFT": 1500}),
}


@pytest.mark.parametrize("name", BROKERS)
def test_brokers_files(name):
    text, want = BROKERS[name]
    got = js("const p=R.parse(D.x);return {...p,w:R.weigh(p.rows,p.kind,()=>1)}", x=text)
    assert got["kind"] == "value" and {r["t"]: r["q"] for r in got["rows"]} == want and not any("No usable" in n for n in got["notes"])
    assert len(got["w"]["t"]) == 1 and np.isclose(got["w"]["w"][0] + got["w"]["cash"], 1) and got["w"]["value"] == sum(want.values())


@pytest.mark.parametrize("text,value", [("AAPL 10\nMSFT -3\nCASH 500", None), ("Ticker,Value\nA,100\nB,-60\nCASH,-35", None), ("A, B, C", 0), ("A 60%\nB 25%", 0), ("A 60%\nB 25%", 2e6), ("A 90%\nB 45%", 1e5)])
def test_what_is_exported_imports_as_the_same_portfolio(text, value):
    body = """const p=R.parse(D.x),a=R.weigh(p.rows,p.kind,()=>50),v=D.v??a.value,csv='\\uFEFF'+R.listing(a,t=>t+' Inc',v).map(r=>r.join(',')).join('\\r\\n'),q=R.parse(csv),b=R.weigh(q.rows,q.kind,()=>50);return {a,b,v}"""
    got = js(body, x=text, v=value)
    assert got["a"]["t"] == got["b"]["t"] and np.allclose(got["a"]["w"], got["b"]["w"], atol=1e-6) and (not got["v"] or np.isclose(got["b"]["value"], got["v"], rtol=1e-6))


@pytest.mark.parametrize("packed", [True, False])
def test_reading_a_workbook(tmp_path, packed):
    import zipfile
    f, ns = tmp_path / "p.xlsx", 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED if packed else zipfile.ZIP_STORED) as z:
        z.writestr("xl/workbook.xml", f'<workbook {ns} xmlns:r="r"><sheets><sheet name="Old" sheetId="1" state="hidden" r:id="rId1"/><sheet name="A &amp; B" sheetId="2" r:id="rId2"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/><Relationship Target="/xl/worksheets/sheet2.xml" Id="rId2"/></Relationships>')
        z.writestr("xl/sharedStrings.xml", f'<sst {ns}><si><t>Ticker</t></si><si><r><t>Wei</t></r><r><t xml:space="preserve">ght</t></r></si><si/><si><t>AAPL</t></si></sst>')
        z.writestr("xl/worksheets/sheet1.xml", f"<worksheet {ns}/>")
        z.writestr("xl/worksheets/sheet2.xml", f'<worksheet {ns}><cols><col min="1"/></cols><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="C1" t="s"><v>1</v></c></row><row r="2"/><row r="3"><c r="A3" t="s"><v>3</v></c><c r="B3" s="1"/><c r="C3"><f>1/2</f><v>0.5</v></c></row><row r="4"><c r="A4" t="inlineStr"><is><t>BRK.B, x</t></is></c><c r="C4" t="e"><v>#N/A</v></c></row></sheetData></worksheet>')
    code = f"const X=require({json.dumps(str(JS.with_name('xlsx.js')))}),b=require('fs').readFileSync({json.dumps(str(f))});X.read(b.buffer.slice(b.byteOffset,b.byteOffset+b.length)).then(s=>console.log(JSON.stringify([s,X.csv(s[0].rows)])))"
    r = subprocess.run(["node", "-e", code], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    sheets, csv = json.loads(r.stdout)
    assert sheets == [{"name": "A & B", "rows": [["Ticker", "", "Weight"], [], ["AAPL", "", "0.5"], ["BRK.B, x", "", ""]]}] and csv.splitlines()[-1] == '"BRK.B, x",,'
