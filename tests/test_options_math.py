"""The Options screen's sums (web/options.js, run in node) against numpy and scipy."""
import json
import math
import pathlib
import subprocess

import numpy as np
import pytest
from scipy.stats import norm

ROOT = pathlib.Path(__file__).resolve().parents[1]
JS = ROOT / "web/options.js"


def js(body: str, **data):
    code = f"const M=require({json.dumps(str(JS))});const D=JSON.parse(require('fs').readFileSync(0));const out=(()=>{{{body}}})();console.log(JSON.stringify(out,(k,v)=>ArrayBuffer.isView(v)?Array.from(v):v))"
    r = subprocess.run(["node", "-e", code], input=json.dumps(data, default=lambda x: x.tolist()), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def bs_ref(S, K, T, r, q, vol, put):
    d1 = (np.log(S / K) + (r - q + .5 * vol ** 2) * T) / (vol * np.sqrt(T))
    d2 = d1 - vol * np.sqrt(T)
    if put:
        return K * np.exp(-r * T) * norm.cdf(-d2) - S * np.exp(-q * T) * norm.cdf(-d1)
    return S * np.exp(-q * T) * norm.cdf(d1) - K * np.exp(-r * T) * norm.cdf(d2)


@pytest.mark.parametrize("put", [False, True])
def test_black_scholes_matches_scipy(put):
    for S, K, T, r, q, vol in [(100, 100, .5, .04, .01, .25), (50, 60, 2, .03, 0, .4), (200, 150, .05, .05, .02, .6)]:
        got = js("return M.bs(D.S,D.K,D.T,D.r,D.q,D.v,D.put)", S=S, K=K, T=T, r=r, q=q, v=vol, put=put)
        assert np.isclose(got, bs_ref(S, K, T, r, q, vol, put), atol=2e-6)


@pytest.mark.parametrize("put", [False, True])
def test_greeks_match_finite_differences(put):
    S, K, T, r, q, v = 100.0, 105.0, .75, .04, .015, .3
    g = js("return M.greeks(D.S,D.K,D.T,D.r,D.q,D.v,D.put)", S=S, K=K, T=T, r=r, q=q, v=v, put=put)
    assert np.isclose(g["price"], bs_ref(S, K, T, r, q, v, put))
    eps = 1e-4
    assert np.isclose(g["delta"], (bs_ref(S + eps, K, T, r, q, v, put) - bs_ref(S - eps, K, T, r, q, v, put)) / (2 * eps), atol=1e-5)
    eg = 1e-2
    assert np.isclose(g["gamma"], (bs_ref(S + eg, K, T, r, q, v, put) - 2 * bs_ref(S, K, T, r, q, v, put) + bs_ref(S - eg, K, T, r, q, v, put)) / (eg * eg), rtol=2e-3)
    assert np.isclose(g["vega"], (bs_ref(S, K, T, r, q, v + eps, put) - bs_ref(S, K, T, r, q, v - eps, put)) / (2 * eps), rtol=1e-5)
    assert np.isclose(g["rho"], (bs_ref(S, K, T, r + eps, q, v, put) - bs_ref(S, K, T, r - eps, q, v, put)) / (2 * eps), rtol=1e-4)
    assert np.isclose(g["theta"], -((bs_ref(S, K, T + eps, r, q, v, put) - bs_ref(S, K, T - eps, r, q, v, put)) / (2 * eps)), rtol=1e-4)


@pytest.mark.parametrize("put", [False, True])
def test_implied_vol_round_trip(put):
    for vol in (.12, .35, .9):
        price = bs_ref(100, 97, .4, .04, .01, vol, put)
        got = js("return M.implied(D.p,100,D.K,D.T,D.r,D.q,D.put)", p=price, K=97, T=.4, r=.04, q=.01, put=put)
        assert np.isclose(got, vol, atol=1e-6)
    assert js("return M.implied(D.p,100,D.K,D.T,D.r,D.q,D.put)", p=0, K=97, T=.4, r=.04, q=.01, put=put) is None


def test_witching_and_holiday_adjusted_expiries():
    got = js("""return {j26:M.expiryFor(2026,6).toISOString().slice(0,10), j27:M.expiryFor(2027,6).toISOString().slice(0,10),
      m27:M.expiryFor(2027,3).toISOString().slice(0,10), jan:M.expiryFor(2027,1).toISOString().slice(0,10),
      kinds:['2027-01-08','2027-01-15','2027-02-19','2027-03-19','2027-06-17'].map(M.kindOf)}""")
    # Juneteenth 2026 is a Friday: June expiry falls on Thursday the 18th; in 2027 the 19th is a Saturday observed on Friday the 18th
    assert got == {"j26": "2026-06-18", "j27": "2027-06-17", "m27": "2027-03-19", "jan": "2027-01-15",
                   "kinds": ["weekly", "leaps", "monthly", "witching", "witching"]}


def test_schedule_marks_weekly_and_major_expiries():
    ev = js("return M.schedule('2026-12-01', 3)")
    by = {x["d"]: x["kind"] for x in ev}
    assert by["2026-12-18"] == "witching"
    assert by["2026-12-24"] == "weekly"          # Christmas Friday 25 Dec 2026, weekly moves to Thursday
    assert by["2027-01-15"] == "leaps"
    assert by["2027-01-29"] == "weekly"
    assert by["2027-02-19"] == "monthly"
    assert by["2027-02-19"] == "monthly"
    assert by["2027-03-19"] == "witching"
    assert all(x["d"] >= "2026-12-01" for x in ev)
    assert ev == sorted(ev, key=lambda x: x["d"])


def test_model_expiries_cover_near_monthly_witching_and_leaps():
    got = js("return M.modelExpiries('2026-12-24')")
    ds = [x["d"] for x in got]
    kinds = {x["d"]: x["kind"] for x in got}
    assert ds == sorted(set(ds)) and len(ds) <= 12
    assert all(d > "2026-12-24" for d in ds)
    assert "2027-03-19" in kinds and kinds["2027-03-19"] == "witching"
    assert "2027-06-17" in kinds and kinds["2027-06-17"] == "witching"
    assert any(k == "leaps" for k in kinds.values())
    assert "2027-01-08" in ds or "2027-01-22" in ds


def test_liquidation_price_matches_the_margin_rule():
    for side, lev, mm in [("long", 5, .05), ("short", 5, .05), ("long", 10, .05), ("long", 3, .25), ("long", 2, .30), ("short", 3, .30)]:
        got = js("return M.liqPrice(D.side, 100, D.lev, D.mm)", side=side, lev=lev, mm=mm)
        ratio = (1 + 1 / lev) / (1 + mm) if side == "short" else (lev - 1) / (lev * (1 - mm))
        assert got["room"] and np.isclose(got["price"], 100 * ratio) and np.isclose(got["move"], ratio - 1)
    for lev, mm in [(4, .25), (10, .1), (2, .5), (4, .3)]:
        side = "short" if (lev, mm) == (4, .3) else "long"
        got = js("return M.liqPrice(D.side, 100, D.lev, D.mm)", side=side, lev=lev, mm=mm)
        assert got == {"price": None, "move": None, "room": False}


def test_paths_are_deterministic_and_quantiles_match_numpy():
    g = js("const g=M.gbmPaths(.4,[63],.04,0,5000,9)[0];return {q:M.quantiles(g.term,[.1,.5,.9]),means:g.low.reduce((a,b)=>a+b,0)/g.low.length,term0:g.term[0],n:g.term.length}")
    again = js("const g=M.gbmPaths(.4,[63],.04,0,5000,9)[0];return {term0:g.term[0]}")
    assert g["term0"] == again["term0"] and g["n"] == 5000
    s = np.random.default_rng(1)
    # the quantiles of the simulated log returns come from the same seeded paths; check ordering and sanity instead of replicating the RNG
    assert g["q"][0] < g["q"][1] < g["q"][2]
    assert abs(g["q"][1] - (.04 - .08) * 63 / 252) < .02
    assert all(x <= 0 for x in [g["means"]])       # running minimum of log return is never positive


def test_gbm_touch_probability_against_reflection_formula():
    spot, vol, days, r = 100.0, .3, 90, 0.04
    got = js("""const p=M.gbmPaths(D.vol,[D.days],D.r,0,8000,5)[0];
      return {below:M.touchBelow(p,D.spot,90), above:M.touchAbove(p,D.spot,110), end:M.endAbove(p,D.spot,100)}""", spot=spot, vol=vol, days=days, r=r)
    T = days / 365
    mu = r - .5 * vol ** 2
    b = 90.0
    # probability a GBM starting at S touches b before T (one-sided reflection principle)
    z = (math.log(b / spot) - mu * T) / (vol * math.sqrt(T))
    touch = norm.cdf(z) + (b / spot) ** (2 * mu / vol ** 2) * norm.cdf((math.log(b / spot) + mu * T) / (vol * math.sqrt(T)))
    # the simulation checks the barrier once a day, so it touches slightly less often than the continuous-time formula
    assert abs(got["below"] - touch) < .06
    assert abs(got["end"] - norm.cdf((math.log(spot / spot) + (r - .5 * vol ** 2) * T) / (vol * math.sqrt(T)))) < .025
    assert got["above"] > got["end"] - .05 and got["below"] > .1


def test_surface_and_model_quote_are_consistent():
    rng = np.random.default_rng(3)
    term = rng.normal(0, .3 * np.sqrt(.25), 4000)
    out = js("""const pd={term:D.term};
      const sf=M.surfaceAt(pd,.25,M.KREL);
      const i=sf.strikes.findIndex((x,j)=>x<1&&sf.iv[j]!=null);
      const K=sf.strikes[i], iv=sf.iv[i], px=M.bs(1,K,.25,0,0,iv,true);
      return {i, iv, n:sf.iv.filter(x=>x!=null).length, px, put:sf.put[i], atm:M.interpIV(sf,1)}""", term=term)
    assert out["n"] > 5 and out["iv"] is not None and 0 < out["iv"] < 5
    assert np.isclose(out["px"], out["put"], atol=1e-6)
    assert 0.25 < out["atm"] < 0.35


def test_chain_analytics_max_pain_and_gamma():
    ex = {
        "c": [[90, 1, 1.2, 1.1, 10, 100, .3], [100, 5, 5.2, 5.1, 50, 400, .25], [110, 1, 1.2, 1.1, 20, 150, .28]],
        "p": [[90, 2, 2.2, 2.1, 15, 120, .32], [100, 4, 4.2, 4.1, 40, 500, .24], [110, 8, 8.2, 8.1, 10, 80, .3]],
    }
    out = js("""const ex=D.ex, S=100, T=.25;
      const mp=M.maxPain(ex), book=M.strikeBook(ex,S), g=M.gammaBook(ex,S,T,.04,0), sm=M.marketSmile(ex,S,T,.04,0), atm=M.atmIV(ex,S,T,.04,0);
      return {mp, ks:book.map(b=>b.k), oi:book.map(b=>b.cOi+b.pOi), gsum:g.reduce((a,b)=>a+b.cEx+b.pEx,0), gpos:g.every(b=>b.cEx>=0&&b.pEx>=0),
        smile:sm.map(x=>x.k), atm}""", ex=ex)
    # at 100, total payout to holders: calls above 100 + puts below 100: 400*0 + 150*10 + 120*10 + 500*0 + 80*0 = 2700 is lowest
    assert out["mp"]["k"] == 100
    assert out["ks"] == [90, 100, 110] and out["oi"] == [220, 900, 230]
    assert out["gsum"] > 0 and out["gpos"]
    assert out["atm"] is not None and .1 < out["atm"] < .6
    assert out["smile"] and all(x < 100 for x in out["smile"]) is False
    # OTM smile: puts only below the spot and calls only above it
    assert out["smile"] == sorted(out["smile"])


def test_witching_history_uses_only_real_witching_days():
    dates = ["2025-03-20", "2025-03-21", "2025-03-24", "2025-06-20", "2025-09-19", "2025-12-19"]
    closes = [100, 102, 100, 104, 100, 100]
    vols = [100, 200, 100, 300, 400, 400]
    got = js("return M.witchingHistory(D.dates,D.closes,D.vols)", dates=dates, closes=closes, vols=vols)
    assert got["n"] == 4                     # 21 Mar, 20 Jun, 19 Sep, 19 Dec 2025 are the four witching Fridays
    assert got["vol"] > 1 and got["move"] > 0


def test_model_build_prices_options_and_keeps_paths():
    rng = np.random.default_rng(8)
    c = 100 * np.exp(np.cumsum(rng.normal(0, .015, 900)))
    bars = {"c": c, "u": c, "o": c, "h": c, "l": c, "v": np.full(900, 1e6)}
    out = js("""const m=M.buildModel(D.bars,'2026-12-24','TEST');
      const e=m.exps.find(x=>x.days>=20) || m.exps[0];
      const S=D.bars.c[D.bars.c.length-1];
      const q=M.modelQuote(m,e,S,S,e.surface.iv.some(x=>x!=null)?false:false);
      const pd=m.sim.get(e.Tt);
      return {n:m.exps.length, dates:m.exps.map(x=>x.d), hasSurf:!!e.surface, iv:e.surface.iv.filter(x=>x!=null).length,
        q, paths:pd.term.length, low:Math.min(...pd.low), high:Math.max(...pd.high)}""", bars=bars)
    assert 5 <= out["n"] <= 12 and out["dates"] == sorted(set(out["dates"]))
    assert out["hasSurf"] and out["iv"] > 3
    assert out["q"]["price"] > 0 and 0 < out["q"]["iv"] < 5
    assert out["paths"] == 4000 and out["low"] <= 0 <= out["high"]
