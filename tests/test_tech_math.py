"""The Technicals screen's sums (web/tech.js, run in node) against separate numpy and pandas versions."""
import calendar
import datetime as dt
import json
import pathlib
import subprocess

import numpy as np
import pandas as pd
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
JS = ROOT / "web/tech.js"


def js(body: str, **data):
    """Run `body` with V (TECH.math) and D (data) in node; it returns what to send back."""
    code = f"const V=require({json.dumps(str(JS))});const D=JSON.parse(require('fs').readFileSync(0));const out=(()=>{{{body}}})();console.log(JSON.stringify(out,(k,v)=>ArrayBuffer.isView(v)?Array.from(v):v))"
    r = subprocess.run(["node", "-e", code], input=json.dumps(data, default=lambda x: x.tolist()), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def nan_to_none(a):
    return [None if not np.isfinite(x) else float(x) for x in a]


def arr(x):
    return np.array([np.nan if v is None else v for v in x], dtype=float)


@pytest.fixture(scope="module")
def bars():
    """900 daily bars: drifting trends, gaps, changing volume, highs and lows around the close."""
    g = np.random.default_rng(21)
    n = 900
    r = g.normal(0, .012, n)
    r[250:420] += .004                        # a run up
    r[620:800] -= .003                        # a run down
    c = 50 * np.exp(np.cumsum(r))
    o = np.r_[c[0] * np.exp(g.normal(0, .003)), c[:-1] * np.exp(g.normal(0, .003, n - 1))]
    h = np.maximum(o, c) * np.exp(np.abs(g.normal(0, .004, n)))
    l = np.minimum(o, c) * np.exp(-np.abs(g.normal(0, .004, n)))
    v = np.round(g.lognormal(15, .4, n))
    return {"o": o, "h": h, "l": l, "c": c, "v": v}


def ema_ref(x, n):
    out = np.full(len(x), np.nan)
    out[n - 1] = x[:n].mean()
    a = 2 / (n + 1)
    for i in range(n, len(x)):
        out[i] = a * x[i] + (1 - a) * out[i - 1]
    return out


def rsi_ref(c, n=14):
    out = np.full(len(c), np.nan)
    d = np.diff(c)
    gain = np.where(d > 0, d, 0.0)
    loss = np.where(d < 0, -d, 0.0)
    ag, al = gain[:n].mean(), loss[:n].mean()
    out[n] = 50.0 if al == 0 and ag == 0 else 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    for i in range(n, len(d)):
        ag = (ag * (n - 1) + gain[i]) / n
        al = (al * (n - 1) + loss[i]) / n
        out[i + 1] = 50.0 if al == 0 and ag == 0 else 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    return out


def macd_ref(c):
    line = ema_ref(c, 12) - ema_ref(c, 26)
    signal = np.full(len(c), np.nan)
    signal[25:] = ema_ref(line[25:], 9)
    return line, signal, line - signal


def tr_ref(h, l, c):
    tr = np.empty(len(c))
    tr[0] = h[0] - l[0]
    for i in range(1, len(c)):
        tr[i] = max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1]))
    return tr


def stoch_ref(h, l, c, n=14, d=3):
    N = len(c)
    k = np.full(N, np.nan)
    for i in range(n - 1, N):
        hh, ll = h[i - n + 1:i + 1].max(), l[i - n + 1:i + 1].min()
        if hh > ll:
            k[i] = 100 * (c[i] - ll) / (hh - ll)
    dd = pd.Series(k).rolling(d).mean().to_numpy()
    return k, dd


def atr_ref(h, l, c, n=14):
    tr = tr_ref(h, l, c)
    out = np.full(len(c), np.nan)
    out[n] = tr[1:n + 1].mean()
    for i in range(n + 1, len(c)):
        out[i] = (out[i - 1] * (n - 1) + tr[i]) / n
    return out


def adx_ref(h, l, c, n=14):
    N = len(c)
    tr = tr_ref(h, l, c)
    pdm, mdm = np.zeros(N), np.zeros(N)
    for i in range(1, N):
        up, down = h[i] - h[i - 1], l[i - 1] - l[i]
        if up > down and up > 0:
            pdm[i] = up
        if down > up and down > 0:
            mdm[i] = down
    pdi, mdi, dx = np.full(N, np.nan), np.full(N, np.nan), np.full(N, np.nan)
    st, sp, sm = tr[1:n + 1].sum(), pdm[1:n + 1].sum(), mdm[1:n + 1].sum()

    def put(i):
        p, m = 100 * sp / st, 100 * sm / st
        pdi[i], mdi[i] = p, m
        dx[i] = 0.0 if p + m == 0 else 100 * abs(p - m) / (p + m)
    put(n)
    for i in range(n + 1, N):
        st = st - st / n + tr[i]
        sp = sp - sp / n + pdm[i]
        sm = sm - sm / n + mdm[i]
        put(i)
    ad = np.full(N, np.nan)
    start = 2 * n - 1
    ad[start] = dx[n:2 * n].mean()
    for i in range(start + 1, N):
        ad[i] = (ad[i - 1] * (n - 1) + dx[i]) / n
    return pdi, mdi, ad


def test_moving_averages_and_ema(bars):
    c = bars["c"]
    got = js("return {s20:V.sma(D.c,20),s50:V.sma(D.c,50),e12:V.ema(D.c,12),e26:V.ema(D.c,26)}", c=c)
    assert np.allclose(arr(got["s20"]), pd.Series(c).rolling(20).mean().to_numpy(), equal_nan=True)
    assert np.allclose(arr(got["s50"]), pd.Series(c).rolling(50).mean().to_numpy(), equal_nan=True)
    assert np.allclose(arr(got["e12"]), ema_ref(c, 12), equal_nan=True)
    assert np.allclose(arr(got["e26"]), ema_ref(c, 26), equal_nan=True)
    simple = js("return V.sma([1,2,3,4,5],3)")
    assert simple == [None, None, 2, 3, 4]


def test_rsi_and_macd(bars):
    c = bars["c"]
    got = js("return {rsi:V.rsi(D.c,14),m:V.macd(D.c,12,26,9)}", c=c)
    assert np.allclose(arr(got["rsi"]), rsi_ref(c), equal_nan=True)
    line, signal, histogram = macd_ref(c)
    assert np.allclose(arr(got["m"]["line"]), line, equal_nan=True)
    assert np.allclose(arr(got["m"]["signal"]), signal, equal_nan=True)
    assert np.allclose(arr(got["m"]["histogram"]), histogram, equal_nan=True)
    # first values: RSI at bar 14, MACD line at bar 25, its signal at bar 33
    assert got["rsi"][13] is None and got["rsi"][14] is not None
    assert got["m"]["line"][24] is None and got["m"]["signal"][32] is None and got["m"]["signal"][33] is not None
    # extremes and the middle
    edge = js("return {up:V.rsi(Array.from({length:20},(_,i)=>i+1)),down:V.rsi(Array.from({length:20},(_,i)=>20-i)),alt:V.rsi(Array.from({length:30},(_,i)=>i%2?101:100)),flat:V.rsi(Array(20).fill(7)),macd0:V.macd(Array(50).fill(7))}")
    assert edge["up"][13] is None and edge["up"][14] == pytest.approx(100)
    assert edge["down"][14] == pytest.approx(0)
    assert edge["alt"][14] == pytest.approx(50)
    assert edge["flat"][14] == pytest.approx(50)
    assert all(x in (None, 0) for x in edge["macd0"]["line"])
    assert edge["macd0"]["line"][25] == pytest.approx(0) and edge["macd0"]["signal"][33] == pytest.approx(0)


def test_bollinger_and_stochastic(bars):
    c, h, l = bars["c"], bars["h"], bars["l"]
    got = js("return {b:V.bollinger(D.c,20,2),s:V.stochastic(D.h,D.l,D.c,14,3)}", c=c, h=h, l=l)
    s = pd.Series(c)
    mid = s.rolling(20).mean().to_numpy()
    sd = s.rolling(20).std(ddof=0).to_numpy()
    assert np.allclose(arr(got["b"]["middle"]), mid, equal_nan=True)
    assert np.allclose(arr(got["b"]["upper"]), mid + 2 * sd, equal_nan=True)
    assert np.allclose(arr(got["b"]["lower"]), mid - 2 * sd, equal_nan=True)
    with np.errstate(invalid="ignore", divide="ignore"):
        want_b = (c - (mid - 2 * sd)) / (4 * sd)
    assert np.allclose(arr(got["b"]["pctB"]), want_b, equal_nan=True)
    k, dd = stoch_ref(h, l, c)
    assert np.allclose(arr(got["s"]["k"]), k, equal_nan=True)
    assert np.allclose(arr(got["s"]["d"]), dd, equal_nan=True)
    assert got["s"]["k"][12] is None and got["s"]["k"][13] is not None
    assert got["s"]["d"][14] is None and got["s"]["d"][15] is not None            # 14 bars + 3-day smoothing = bar 15
    flat = js("return {b:V.bollinger(Array(30).fill(5),20,2),s:V.stochastic(Array(30).fill(5),Array(30).fill(5),Array(30).fill(5),14,3)}")
    assert flat["b"]["middle"][19] == pytest.approx(5) and flat["b"]["upper"][19] == pytest.approx(5) and flat["b"]["lower"][19] == pytest.approx(5)
    assert all(x is None for x in flat["b"]["pctB"]) and all(x is None for x in flat["s"]["k"])


def test_atr_and_adx(bars):
    h, l, c = bars["h"], bars["l"], bars["c"]
    got = js("return {tr:V.trueRange(D.h,D.l,D.c),atr:V.atr(D.h,D.l,D.c,14),adx:V.adx(D.h,D.l,D.c,14)}", h=h, l=l, c=c)
    tr = tr_ref(h, l, c)
    assert np.allclose(arr(got["tr"]), tr)
    assert np.allclose(arr(got["atr"]), atr_ref(h, l, c), equal_nan=True)
    assert got["atr"][13] is None and got["atr"][14] is not None
    pdi, mdi, ad = adx_ref(h, l, c)
    assert np.allclose(arr(got["adx"]["plusDI"]), pdi, equal_nan=True)
    assert np.allclose(arr(got["adx"]["minusDI"]), mdi, equal_nan=True)
    assert np.allclose(arr(got["adx"]["adx"]), ad, equal_nan=True)
    assert got["adx"]["plusDI"][13] is None and got["adx"]["plusDI"][14] is not None
    assert got["adx"]["adx"][26] is None and got["adx"]["adx"][27] is not None
    # a steady rise has a strong uptrend: ADX high and +DI above -DI
    up = np.linspace(100, 200, 80)
    trend = js("const h=Array.from({length:80},(_,i)=>100+i*1.25+2),l=Array.from({length:80},(_,i)=>100+i*1.25-2),c=Array.from({length:80},(_,i)=>100+i*1.25);const a=V.adx(h,l,c,14);return {adx:a.adx[79],p:a.plusDI[79],m:a.minusDI[79]}")
    assert trend["adx"] > 25 and trend["p"] > trend["m"]
    flat = js("const a=V.atr(Array(30).fill(5),Array(30).fill(5),Array(30).fill(5),14),d=V.adx(Array(30).fill(5),Array(30).fill(5),Array(30).fill(5),14);return {atr:a[29],adx:d.adx[29]}")
    assert flat["atr"] == pytest.approx(0) and flat["adx"] is None


def test_analyse_summary_and_short_history(bars):
    N = len(bars["c"])
    dates = [str(d.date()) for d in pd.bdate_range("2021-01-04", periods=N)]
    got = js(
        "const A=V.analyse({date:D.dates,c:D.c,h:D.h,l:D.l,v:D.v});"
        "const bad=Object.values(A.series).flatMap(x=>x&&typeof x==='object'?Object.values(x).flatMap(y=>y&&typeof y==='object'?Object.values(y):[y]):[x]).concat(Object.values(A).filter(x=>typeof x==='number')).some(x=>typeof x==='number'&&!isFinite(x));"
        "return {A:{n:A.n,date:A.date,close:A.close,sma:A.sma,structure:A.structure,rsi:A.rsi,macd:A.macd,boll:A.boll,stoch:A.stoch,atr:A.atr,atrPct:A.atrPct,adx:A.adx,plusDI:A.plusDI,minusDI:A.minusDI,volumeRatio:A.volumeRatio,vwap:A.vwap,vwapPct:A.vwapPct,obv:A.obv,range:A.range,pivots:A.pivots,cond:V.conditions(A)},bad}",
        dates=dates, **bars)
    A, bad = got["A"], got["bad"]
    assert bad is False
    assert A["date"] == dates[-1]
    c, h, l, v = bars["c"], bars["h"], bars["l"], bars["v"]
    assert A["n"] == N and A["close"] == pytest.approx(c[-1])
    for n in (20, 50, 100, 200):
        assert A["sma"][str(n)] == pytest.approx(c[-n:].mean())
    assert A["rsi"] == pytest.approx(rsi_ref(c)[-1])
    line, signal, histogram = macd_ref(c)
    assert A["macd"]["line"] == pytest.approx(line[-1])
    assert A["macd"]["signal"] == pytest.approx(signal[-1])
    assert A["macd"]["histogram"] == pytest.approx(histogram[-1])
    b_mid = pd.Series(c).rolling(20).mean().iloc[-1]
    b_sd = pd.Series(c).rolling(20).std(ddof=0).iloc[-1]
    assert A["boll"]["middle"] == pytest.approx(b_mid)
    assert A["boll"]["upper"] == pytest.approx(b_mid + 2 * b_sd)
    assert A["boll"]["lower"] == pytest.approx(b_mid - 2 * b_sd)
    assert A["boll"]["pctB"] == pytest.approx((c[-1] - (b_mid - 2 * b_sd)) / (4 * b_sd))
    k, dd = stoch_ref(h, l, c)
    assert A["stoch"]["k"] == pytest.approx(k[-1]) and A["stoch"]["d"] == pytest.approx(dd[-1])
    atrv = atr_ref(h, l, c)[-1]
    assert A["atr"] == pytest.approx(atrv) and A["atrPct"] == pytest.approx(atrv / c[-1])
    pdi, mdi, ad = adx_ref(h, l, c)
    assert A["adx"] == pytest.approx(ad[-1]) and A["plusDI"] == pytest.approx(pdi[-1]) and A["minusDI"] == pytest.approx(mdi[-1])
    assert A["volumeRatio"] == pytest.approx(v[-1] / v[-50:].mean())
    rp = A["range"]
    assert rp["days"] == 252 and rp["high"] == pytest.approx(h[-252:].max()) and rp["low"] == pytest.approx(l[-252:].min())
    assert rp["position"] == pytest.approx((c[-1] - l[-252:].min()) / (h[-252:].max() - l[-252:].min()))
    hi_i = N - 252 + int(np.argmax(h[-252:]))
    lo_i = N - 252 + int(np.argmin(l[-252:]))
    assert rp["highIndex"] == hi_i and rp["highDate"] == dates[hi_i]
    assert rp["lowIndex"] == lo_i and rp["lowDate"] == dates[lo_i]
    assert rp["toHigh"] == pytest.approx(c[-1] / h[-252:].max() - 1)
    assert rp["fromLow"] == pytest.approx(c[-1] / l[-252:].min() - 1)
    assert rp["span"] == pytest.approx(h[-252:].max() / l[-252:].min() - 1)
    # 50 against 200: position, last cross, days since, and the 200-day average's 20-day slope
    s50 = pd.Series(c).rolling(50).mean().to_numpy()
    s200 = pd.Series(c).rolling(200).mean().to_numpy()
    st = A["structure"]
    assert st["sma50"] == pytest.approx(s50[-1]) and st["sma200"] == pytest.approx(s200[-1])
    assert st["position"] == ("above" if s50[-1] > s200[-1] else "below")
    prev, cross_i = 0, None
    for i in range(N):
        if np.isnan(s50[i]) or np.isnan(s200[i]):
            continue
        sg = np.sign(s50[i] - s200[i])
        if sg == 0:
            continue
        if prev != 0 and sg != prev:
            cross_i = i
        prev = sg
    assert st["lastCross"] == ("golden" if s50[-1] > s200[-1] else "death")
    assert st["crossIndex"] == cross_i and st["daysSinceCross"] == N - 1 - cross_i
    assert st["crossDate"] == dates[cross_i]
    assert st["slopePct"] == pytest.approx(s200[-1] / s200[-21] - 1)
    # 20-day volume-weighted average and on-balance volume
    tp = (h[-20:] + l[-20:] + c[-20:]) / 3
    want_vwap = (tp * v[-20:]).sum() / v[-20:].sum()
    assert A["vwap"] == pytest.approx(want_vwap) and A["vwapPct"] == pytest.approx(c[-1] / want_vwap - 1)
    want_obv = np.zeros(N)
    for i in range(1, N):
        want_obv[i] = want_obv[i - 1] + (v[i] if c[i] > c[i - 1] else -v[i] if c[i] < c[i - 1] else 0)
    assert A["obv"]["value"] == pytest.approx(want_obv[-1])
    assert A["obv"]["trend"]["change"] == pytest.approx(want_obv[-1] - want_obv[-21])
    assert A["obv"]["trend"]["days"] == pytest.approx((want_obv[-1] - want_obv[-21]) / v[-20:].mean())
    # pivot levels from the latest bar
    pv = A["pivots"]["day"]
    assert pv["date"] == dates[-1]
    assert pv["classic"]["p"] == pytest.approx((h[-1] + l[-1] + c[-1]) / 3)
    assert pv["classic"]["r1"] == pytest.approx(2 * pv["classic"]["p"] - l[-1])
    assert pv["fib"]["s3"] == pytest.approx(pv["classic"]["p"] - (h[-1] - l[-1]))
    signs = [np.sign(c[-1] - c[-n:].mean()) for n in (20, 50, 100, 200)] + [
        np.sign(s50[-1] - s200[-1]), np.sign(A["rsi"] - 50), np.sign(line[-1] - signal[-1]), np.sign(k[-1] - dd[-1]),
        np.sign(pdi[-1] - mdi[-1]), np.sign(c[-1] - want_vwap), np.sign(want_obv[-1] - want_obv[-21])]
    assert A["cond"]["up"] == sum(x > 0 for x in signs) and A["cond"]["down"] == sum(x < 0 for x in signs)
    assert A["cond"]["flat"] == sum(x == 0 for x in signs)
    assert A["cond"]["total"] == 11 and len(A["cond"]["list"]) == 11
    assert all(set(x) == {"key", "lean", "name"} and x["name"] for x in A["cond"]["list"])

    # ten days: no averages or oscillators yet, only the range since listing
    short = {k: bars[k][:10] for k in ("o", "h", "l", "c", "v")}
    got = js(
        "const A=V.analyse({c:D.c,h:D.h,l:D.l,v:D.v});"
        "return {sma20:A.sma[20],sma50:A.sma[50],structure:A.structure,rsi:A.rsi,macd:A.macd.line,boll:A.boll.middle,stoch:A.stoch.k,atr:A.atr,adx:A.adx,vr:A.volumeRatio,vwap:A.vwap,obvTrend:A.obv.trend,range:A.range,cond:V.conditions(A),s20arr:A.series.sma[20].slice(0,3)}",
        **short)
    assert got["sma20"] is None and got["sma50"] is None and got["structure"]["position"] is None
    assert got["rsi"] is None and got["macd"] is None and got["boll"] is None and got["stoch"] is None
    assert got["atr"] is None and got["adx"] is None and got["vr"] is None and got["vwap"] is None and got["obvTrend"] is None
    assert got["s20arr"] == [None, None, None] and got["cond"]["total"] == 0 and got["cond"]["list"] == []
    assert got["range"]["days"] == 10 and got["range"]["high"] == pytest.approx(short["h"][:10].max())
    assert got["range"]["position"] == pytest.approx((short["c"][-1] - short["l"][:10].min()) / (short["h"][:10].max() - short["l"][:10].min()))

    # twenty-five days: 20-day average, RSI, bands, stochastic, ATR, +DI, VWAP and OBV exist; 50-day average, MACD, ADX and volume ratio don't
    mid = {k: bars[k][:25] for k in ("o", "h", "l", "c", "v")}
    got = js(
        "const A=V.analyse({c:D.c,h:D.h,l:D.l,v:D.v});"
        "return {sma20:A.sma[20],sma50:A.sma[50],structure:A.structure,rsi:A.rsi,macd:A.macd.signal,boll:A.boll.pctB,stoch:A.stoch.d,atr:A.atr,adx:A.adx,pdi:A.plusDI,vr:A.volumeRatio,vwap:A.vwap,obvTrend:A.obv.trend,range:A.range}",
        **mid)
    assert got["sma20"] is not None and got["sma50"] is None and got["structure"]["sma50"] is None and got["structure"]["sma200"] is None
    assert got["rsi"] is not None and got["macd"] is None and got["boll"] is not None and got["stoch"] is not None and got["atr"] is not None
    assert got["adx"] is None and got["pdi"] is not None and got["vr"] is None and got["range"]["days"] == 25
    assert got["vwap"] is not None and got["obvTrend"] is not None


def test_vwap_obv_and_volume_edges(bars):
    h, l, c, v = bars["h"], bars["l"], bars["c"], bars["v"]
    got = js("return {vwap:V.vwap(D.h,D.l,D.c,D.v,20),obv:V.obv(D.c,D.v),trend:V.obvTrend(D.c,D.v,20)}", h=h, l=l, c=c, v=v)
    tp = (h + l + c) / 3
    pv = pd.Series(tp * v).rolling(20).sum().to_numpy()
    vv = pd.Series(v).rolling(20).sum().to_numpy()
    with np.errstate(invalid="ignore", divide="ignore"):
        want_vwap = pv / vv
    assert np.allclose(arr(got["vwap"]), want_vwap, equal_nan=True)
    want_obv = np.zeros(len(c))
    for i in range(1, len(c)):
        want_obv[i] = want_obv[i - 1] + (v[i] if c[i] > c[i - 1] else -v[i] if c[i] < c[i - 1] else 0)
    assert np.allclose(arr(got["obv"]), want_obv)
    assert got["trend"]["change"] == pytest.approx(want_obv[-1] - want_obv[-21])
    assert got["trend"]["days"] == pytest.approx((want_obv[-1] - want_obv[-21]) / v[-20:].mean())

    # missing or zero volume, and a missing close, are skipped rather than turned into NaN
    edge = js(
        "return {"
        "vw:V.vwap([3,6,9],[1,4,7],[2,5,8],[10,null,30],2),"
        "zeroV:V.vwap(Array(25).fill(5),Array(25).fill(5),Array(25).fill(5),Array(25).fill(0),20),"
        "ob:V.obv([10,11,null,12,12],[100,200,300,400,500]),"
        "obZero:V.obv(Array(5).fill(10),Array(5).fill(0)),"
        "trendZero:V.obvTrend(Array(25).fill(10),Array(25).fill(0),20),"
        "vr:V.volumeRatio([10,20,null,30,40],4),"
        "vrNull:V.volumeRatio([10,20,30,40,null],4),"
        "vrZero:V.volumeRatio([10,20,30,0],4),"
        "vrAllZero:V.volumeRatio([0,0,0,0],4),"
        "vrShort:V.volumeRatio([10,20],4)}")
    assert edge["vw"][0] is None and edge["vw"][1] == pytest.approx(2) and edge["vw"][2] == pytest.approx(8)
    assert all(x is None for x in edge["zeroV"])
    assert edge["ob"] == [0, 200, None, 200, 200]
    assert edge["obZero"] == [0, 0, 0, 0, 0]
    assert edge["trendZero"] is None
    assert edge["vr"] == pytest.approx(40 / 30)                      # null volume left out of the average
    assert edge["vrNull"] is None and edge["vrZero"] == 0 and edge["vrAllZero"] is None and edge["vrShort"] is None


def test_pivot_levels_and_periods():
    H, L, C = 110.0, 100.0, 107.0
    P, R = (H + L + C) / 3, H - L
    want_classic = {"p": P, "r1": 2 * P - L, "r2": P + R, "r3": H + 2 * (P - L),
                    "s1": 2 * P - H, "s2": P - R, "s3": L - 2 * (H - P)}
    want_fib = {"p": P, "r1": P + .382 * R, "r2": P + .618 * R, "r3": P + R,
                "s1": P - .382 * R, "s2": P - .618 * R, "s3": P - R}
    got = js("return {p:V.pivotLevels(110,100,107),flat:V.pivotLevels(50,50,50),bad:V.pivotLevels(null,1,2)}")
    for k, v in want_classic.items():
        assert got["p"]["classic"][k] == pytest.approx(v)
    for k, v in want_fib.items():
        assert got["p"]["fib"][k] == pytest.approx(v)
    for method in ("classic", "fib"):
        assert all(v == pytest.approx(50) for v in got["flat"][method].values())
    assert got["bad"] is None

    dates = [str(d.date()) for d in pd.bdate_range("2024-01-22", "2024-03-01")]
    n = len(dates)
    close = np.arange(n, dtype=float) + 100.0
    high = close + 1 + (np.arange(n) % 3)
    low = close - 2 - (np.arange(n) % 2)

    def agg(ds, hs, ls, cs, first, last):
        i0, i1 = ds.index(first), ds.index(last)
        return {"date": last, "high": float(hs[i0:i1 + 1].max()), "low": float(ls[i0:i1 + 1].min()),
                "close": float(cs[i1]), "bars": i1 - i0 + 1}

    def check_periods(upto, want_week, want_month):
        k = dates.index(upto) + 1
        got = js("return V.periodPivots(D.dates,D.h,D.l,D.c)", dates=dates[:k], h=high[:k], l=low[:k], c=close[:k])
        assert got["day"]["date"] == upto and got["day"]["high"] == pytest.approx(high[k - 1])
        assert got["day"]["close"] == pytest.approx(close[k - 1])
        if want_week is None:
            assert got["week"] is None
        else:
            w = agg(dates[:k], high[:k], low[:k], close[:k], *want_week)
            for f in ("date", "high", "low", "close", "bars"):
                assert got["week"][f] == pytest.approx(w[f])
            wp = (w["high"] + w["low"] + w["close"]) / 3
            assert got["week"]["classic"]["p"] == pytest.approx(wp)
            assert got["week"]["fib"]["r1"] == pytest.approx(wp + .382 * (w["high"] - w["low"]))
        if want_month is None:
            assert got["month"] is None
        else:
            m = agg(dates[:k], high[:k], low[:k], close[:k], *want_month)
            for f in ("date", "high", "low", "close", "bars"):
                assert got["month"][f] == pytest.approx(m[f])
            mp = (m["high"] + m["low"] + m["close"]) / 3
            assert got["month"]["classic"]["s3"] == pytest.approx(m["low"] - 2 * (m["high"] - mp))

    # Tuesday 27 Feb: last completed week is 19-23 Feb, last completed month is January
    check_periods("2024-02-27", ("2024-02-19", "2024-02-23"), ("2024-01-22", "2024-01-31"))
    # Friday 1 Mar: February is complete, current week is complete (ends Friday), March is not
    check_periods("2024-03-01", ("2024-02-26", "2024-03-01"), ("2024-02-01", "2024-02-29"))
    # Thursday 29 Feb is the last weekday of February: month complete, week 26-29 Feb not yet complete
    check_periods("2024-02-29", ("2024-02-19", "2024-02-23"), ("2024-02-01", "2024-02-29"))
    # Friday 26 Jan in the first week: week is current, no earlier month in the history
    check_periods("2024-01-26", ("2024-01-22", "2024-01-26"), None)
    # Monday-Tuesday only: no completed week or month yet
    k = dates.index("2024-01-23") + 1
    got = js("return V.periodPivots(D.dates,D.h,D.l,D.c)", dates=dates[:k], h=high[:k], l=low[:k], c=close[:k])
    assert got["day"]["date"] == "2024-01-23" and got["week"] is None and got["month"] is None
    empty = js("return V.periodPivots([], [], [], [])")
    assert empty == {"day": None, "week": None, "month": None}


def ma_ref(closes, short=3, long=5, slope=2):
    s = pd.Series(closes).rolling(short).mean().to_numpy()
    l = pd.Series(closes).rolling(long).mean().to_numpy()
    last = len(closes) - 1
    pos = None if np.isnan(s[last]) or np.isnan(l[last]) else ("above" if s[last] > l[last] else "below" if s[last] < l[last] else "level")
    prev, cross_i, cross_sign = 0, None, 0
    for i in range(len(closes)):
        if np.isnan(s[i]) or np.isnan(l[i]):
            continue
        sg = np.sign(s[i] - l[i])
        if sg == 0:
            continue
        if prev != 0 and sg != prev:
            cross_i, cross_sign = i, int(sg)
        prev = sg
    slope_pct = None
    if last - slope >= 0 and not np.isnan(l[last]) and not np.isnan(l[last - slope]) and l[last - slope] > 0:
        slope_pct = l[last] / l[last - slope] - 1
    return {"position": pos, "lastCross": None if cross_i is None else ("golden" if cross_sign > 0 else "death"),
            "crossIndex": cross_i, "daysSinceCross": None if cross_i is None else last - cross_i, "slopePct": slope_pct}


def test_ma_structure_crosses_and_slope():
    rising = np.arange(1, 31, dtype=float)
    vshape = np.r_[np.linspace(100, 80, 20), np.linspace(82, 140, 25)]
    inv = np.r_[np.linspace(80, 120, 20), np.linspace(118, 60, 25)]
    cross_today = np.r_[np.linspace(20, 10, 15), [1000.0]]
    flat = np.full(40, 7.0)
    got = js("return {r:V.maStructure(D.rising,3,5,2),v:V.maStructure(D.vshape,3,5,2),i:V.maStructure(D.inv,3,5,2),"
             "today:V.maStructure(D.today,3,5,2),flat:V.maStructure(D.flat,3,5,2),short:V.maStructure([1,2,3,4],3,5,2)}",
             rising=rising, vshape=vshape, inv=inv, today=cross_today, flat=flat)
    for name, series in [("r", rising), ("v", vshape), ("i", inv), ("today", cross_today)]:
        w = ma_ref(series)
        for k in ("position", "lastCross", "crossIndex", "daysSinceCross"):
            assert got[name][k] == w[k], (name, k)
        if w["slopePct"] is not None:
            assert got[name]["slopePct"] == pytest.approx(w["slopePct"]), name
    assert got["r"]["lastCross"] is None and got["r"]["position"] == "above"
    assert got["v"]["lastCross"] == "golden" and got["v"]["position"] == "above"
    assert got["i"]["lastCross"] == "death" and got["i"]["position"] == "below"
    assert got["today"]["lastCross"] == "golden" and got["today"]["daysSinceCross"] == 0
    assert got["flat"]["position"] == "level" and got["flat"]["lastCross"] is None and got["flat"]["slopePct"] == 0
    assert got["short"]["position"] is None and got["short"]["lastCross"] is None and got["short"]["slopePct"] is None
    assert got["short"]["sma50"] == pytest.approx(3) and got["short"]["sma200"] is None


def shift_ref(iso, months):
    y, m, d = map(int, iso.split("-"))
    total = y * 12 + (m - 1) - months
    ny, nm0 = divmod(total, 12)
    dim = calendar.monthrange(ny, nm0 + 1)[1]
    return f"{ny:04d}-{nm0 + 1:02d}-{min(d, dim):02d}"


def test_relative_strength_alignment_and_returns():
    got = js("return ['2024-03-31','2023-03-31','2024-02-29','2024-01-31','2024-03-15'].map((d,i)=>V.shiftMonths(d,[1,1,12,1,3][i]))")
    assert got == ["2024-02-29", "2023-02-28", "2023-02-28", "2023-12-31", "2023-12-15"]

    stock_dates = [str(d.date()) for d in pd.bdate_range("2023-12-01", "2024-06-28")]
    spy_dates = [str(d.date()) for d in pd.bdate_range("2023-12-01", "2024-06-27")]
    spy_dates = [d for d in spy_dates if d not in ("2024-05-23", "2024-05-27")]
    stock_c = 50 + 0.1 * np.arange(len(stock_dates)) + 5 * np.sin(np.arange(len(stock_dates)) / 9)
    spy_c = 400 + 0.15 * np.arange(len(spy_dates)) + 3 * np.cos(np.arange(len(spy_dates)) / 11)
    got = js("return V.relativeStrength(D.sd,D.sc,D.bd,D.bc)", sd=stock_dates, sc=stock_c, bd=spy_dates, bc=spy_c)
    ref_map = dict(zip(spy_dates, spy_c))
    aligned = [(d, s, ref_map[d]) for d, s in zip(stock_dates, stock_c) if d in ref_map]
    assert got["dates"] == [x[0] for x in aligned]
    assert got["lastDate"] == "2024-06-27"                         # stock's 28 June has no S&P 500 bar yet
    assert np.allclose(got["ratio"], [x[1] / x[2] for x in aligned])
    assert "2024-05-23" not in got["dates"]
    end, end_s, end_b = aligned[-1]
    for months in (1, 3, 6, 12):
        r = got["returns"][str(months)]
        target = shift_ref(end, months)
        assert r["target"] == target
        eligible = [i for i, x in enumerate(aligned) if x[0] <= target]
        if not eligible:
            assert r["startDate"] is None and r["stock"] is None and r["bench"] is None and r["relative"] is None
        else:
            i = eligible[-1]
            sr = end_s / aligned[i][1] - 1
            br = end_b / aligned[i][2] - 1
            assert r["startDate"] == aligned[i][0]
            assert r["stock"] == pytest.approx(sr) and r["bench"] == pytest.approx(br)
            assert r["relative"] == pytest.approx(sr - br)
    assert got["returns"]["12"]["relative"] is None               # only six months of history
    assert got["returns"]["1"]["startDate"] == "2024-05-24"       # 27 May missing in S&P 500, nearest prior shared date
    assert np.allclose(got["returns"]["6"]["relative"],
                       got["returns"]["6"]["stock"] - got["returns"]["6"]["bench"])

    # an IPO with three months of history gets 1- and 3-month returns only
    k0 = stock_dates.index("2024-03-01")
    got = js("return V.relativeStrength(D.sd,D.sc,D.bd,D.bc)", sd=stock_dates[k0:], sc=stock_c[k0:], bd=spy_dates, bc=spy_c)
    assert got["returns"]["1"]["stock"] is not None and got["returns"]["3"]["stock"] is not None
    assert got["returns"]["6"]["stock"] is None and got["returns"]["12"]["stock"] is None

    # no matching dates, one matching date, and bad values stay null/empty rather than throwing or dividing by zero
    got = js(
        "return {none:V.relativeStrength(['2024-01-02'],[10],[],[]),"
        "one:V.relativeStrength(['2024-01-02'],[10],['2024-01-02'],[100]),"
        "bad:V.relativeStrength(['2024-01-02','2024-01-03','2024-01-04'],[10,0,null],['2024-01-02','2024-01-03','2024-01-04'],[100,0,100])}")
    assert got["none"]["dates"] == [] and got["none"]["lastDate"] is None and got["none"]["periods"] == []
    assert got["one"]["dates"] == ["2024-01-02"] and got["one"]["periods"] == [] and got["one"]["returns"] == {}
    assert got["bad"]["dates"] == ["2024-01-02"] and np.allclose(got["bad"]["ratio"], [0.1])


def test_indicator_edge_cases_and_missing_values(bars):
    got = js(
        "return {"
        "sma:V.sma([1,2,null,4,5,6,7],3),"
        "emaLead:V.ema([null,1,2,3,4,5],3),"
        "emaGap:V.ema([1,2,3,4,null,6],3),"
        "rsiGap:V.rsi([1,2,3,4,null,6,7,8,9],3),"
        "tr:V.trueRange([10,11,null,13],[8,9,10,11],[9,10,11,12]),"
        "atrGap:V.atr([12,12,12,12,12,null,12,12,12,12],[10,10,10,10,10,10,10,10,10,10],[11,11,11,11,11,11,11,11,11,11],3),"
        "adxUp:V.adx(Array.from({length:60},(_,i)=>i+2),Array.from({length:60},(_,i)=>i),Array.from({length:60},(_,i)=>i+1),3),"
        "adxDown:V.adx(Array.from({length:60},(_,i)=>61-i),Array.from({length:60},(_,i)=>59-i),Array.from({length:60},(_,i)=>60-i),3),"
        "adxFlat:V.adx(Array(40).fill(5),Array(40).fill(5),Array(40).fill(5),14),"
        "boll:V.bollinger(Array(19).fill(10).concat([20]),20,2),"
        "stochMissing:V.stochastic([10,11,12,13,14],[8,null,10,11,12],[9,10,11,12,13],3,1),"
        "range:V.rangePosition([10,null,14,13],[5,6,null,7],[8,9,10,12],4),"
        "rangeOne:V.rangePosition([10],[5],[8],252)}")
    assert got["sma"] == [None, None, None, None, None, 5, 6]
    assert got["emaLead"] == [None, None, None, 2, 3, 4]
    assert got["emaGap"][4] is None and got["emaGap"][5] == pytest.approx(4.5)
    assert got["rsiGap"][3] == pytest.approx(100) and got["rsiGap"][4] is None and got["rsiGap"][7] is None and got["rsiGap"][8] == pytest.approx(100)
    assert got["tr"] == [2, 2, None, 2]
    assert got["atrGap"][3] == pytest.approx(2) and got["atrGap"][4] == pytest.approx(2)
    assert got["atrGap"][5] is None and got["atrGap"][6] == pytest.approx(2) and got["atrGap"][9] == pytest.approx(2)
    for key in ("adxUp", "adxDown"):
        d = got[key]
        assert d["adx"][-1] == pytest.approx(100)
        if key == "adxUp":
            assert d["plusDI"][-1] == pytest.approx(50) and d["minusDI"][-1] == pytest.approx(0)
        else:
            assert d["minusDI"][-1] == pytest.approx(50) and d["plusDI"][-1] == pytest.approx(0)
    assert all(x is None for x in got["adxFlat"]["adx"]) and all(x is None for x in got["adxFlat"]["plusDI"])
    # percentage of band uses population standard deviation (ddof=0), and a spike sits above the upper band (>1)
    closes = np.r_[np.full(19, 10.0), 20.0]
    mid, sd_pop, sd_sample = closes.mean(), closes.std(ddof=0), closes.std(ddof=1)
    assert got["boll"]["middle"][-1] == pytest.approx(mid)
    assert got["boll"]["upper"][-1] == pytest.approx(mid + 2 * sd_pop)
    assert got["boll"]["lower"][-1] == pytest.approx(mid - 2 * sd_pop)
    assert not np.isclose(got["boll"]["upper"][-1], mid + 2 * sd_sample)
    assert got["boll"]["pctB"][-1] == pytest.approx((20 - (mid - 2 * sd_pop)) / (4 * sd_pop))
    assert got["boll"]["pctB"][-1] > 1
    # missing high kills only the three-day windows that include it; the window after is valid
    assert got["stochMissing"]["k"][2] is None and got["stochMissing"]["k"][3] is None and got["stochMissing"]["k"][4] is not None
    # range position skips missing bars and reports the highest/lowest valid ones
    assert got["range"]["high"] == 14 and got["range"]["low"] == 5
    assert got["range"]["highIndex"] == 2 and got["range"]["lowIndex"] == 0
    assert got["range"]["position"] == pytest.approx((12 - 5) / (14 - 5))
    assert got["rangeOne"]["high"] is None and got["rangeOne"]["position"] is None and got["rangeOne"]["days"] == 1

    # no indicator returns NaN or Infinity when a bar is missing, and a split-adjusted series has no false jump
    gap_bars = {k: [None if not np.isfinite(x) else float(x) for x in bars[k]] for k in ("h", "l", "c", "v")}
    gap_bars["h"][300] = None
    gap_bars["c"][301] = None
    gap_bars["v"][302] = None
    got = js(
        "const A=V.analyse({c:D.c,h:D.h,l:D.l,v:D.v});"
        "const all=[];const walk=x=>x&&typeof x==='object'?Object.values(x).forEach(walk):all.push(x);walk(A);"
        "return {bad:all.filter(x=>typeof x==='number'&&!isFinite(x)).length,close:A.close,atr:A.atr,vwap:A.vwap,ratio:V.rsi(D.c,14).filter(x=>x!==null).length}",
        **gap_bars)
    assert got["bad"] == 0 and got["close"] is not None and got["vwap"] is not None and got["ratio"] > 0

    # a 4-for-1 split applied to prices (raw 4x before the split) leaves a smooth adjusted series with ordinary ATR
    smooth_c = 100 * np.exp(np.linspace(0, .25, 300) + .01 * np.sin(np.arange(300) / 7))
    smooth_h = smooth_c * 1.01
    smooth_l = smooth_c * .99
    got = js("const A=V.analyse({c:D.c,h:D.h,l:D.l,v:D.v});return {atr:A.atr,rsi:A.rsi,adx:A.adx,macd:A.macd.line}",
             c=smooth_c, h=smooth_h, l=smooth_l, v=np.full(300, 1e6))
    assert 0 < got["atr"] < 5 and 0 <= got["rsi"] <= 100 and got["adx"] is not None and np.isfinite(got["macd"])
    # an unadjusted 4x jump still yields finite values (null never NaN) rather than breaking the screen
    jump_c = smooth_c.copy(); jump_c[150:] /= 4
    got = js("const A=V.analyse({c:D.c,h:D.h,l:D.l,v:D.v});return {bad:[A.atr,A.rsi,A.adx,A.vwap].filter(x=>typeof x==='number'&&!isFinite(x)).length}",
             c=jump_c, h=jump_c * 1.01, l=jump_c * .99, v=np.full(300, 1e6))
    assert got["bad"] == 0


def test_conditions_names_and_short_series():
    # flat prices: every available condition is level (stochastic and directional movement need a range, so are left out)
    got = js(
        "const A=V.analyse({c:Array(260).fill(50),h:Array(260).fill(50),l:Array(260).fill(50),v:Array(260).fill(1000)});"
        "return {cond:V.conditions(A),names:V.conditions(A).list.map(x=>x.name)}")
    c = got["cond"]
    assert c["up"] == 0 and c["down"] == 0 and c["flat"] == c["total"] == 9
    assert any("level with the 200-day" in x for x in got["names"])
    assert all("above" not in x and "below" not in x for x in got["names"])

    got = js(
        "const A=V.analyse({c:Array.from({length:20},(_,i)=>100+i),h:Array.from({length:20},(_,i)=>101+i),l:Array.from({length:20},(_,i)=>99+i),v:Array(20).fill(1000)});"
        "return {noRel:V.conditions(A),withRel:V.conditions(A,.05),downRel:V.conditions(A,-.05)}")
    assert got["withRel"]["total"] == got["noRel"]["total"] + 1
    assert got["withRel"]["up"] == got["noRel"]["up"] + 1
    assert "Ahead of the S&P 500 over 6 months" in [x["name"] for x in got["withRel"]["list"]]
    assert got["downRel"]["down"] == got["noRel"]["down"] + 1
    assert "Behind the S&P 500 over 6 months" in [x["name"] for x in got["downRel"]["list"]]
    assert all(isinstance(x["name"], str) and x["name"] for x in got["withRel"]["list"])


def test_analyse_seven_thousand_bars_is_quick():
    g = np.random.default_rng(5)
    n = 7000
    c = 100 * np.exp(np.cumsum(g.normal(0, .01, n)))
    h = c * np.exp(np.abs(g.normal(0, .004, n)))
    l = c * np.exp(-np.abs(g.normal(0, .004, n)))
    v = np.round(g.lognormal(15, .3, n))
    dates = [str(d.date()) for d in pd.bdate_range("1998-01-02", periods=n)]
    got = js(
        "const t=process.hrtime.bigint();const A=V.analyse({date:D.dates,c:D.c,h:D.h,l:D.l,v:D.v});const ms=Number(process.hrtime.bigint()-t)/1e6;"
        "const all=[];const walk=x=>x&&typeof x==='object'?Object.values(x).forEach(walk):all.push(x);walk(A);"
        "return {ms,bad:all.filter(x=>typeof x==='number'&&!isFinite(x)).length,n:A.n,cond:V.conditions(A).total}",
        dates=dates, c=c, h=h, l=l, v=v)
    assert got["n"] == n and got["bad"] == 0 and got["cond"] == 11
    assert got["ms"] < 3000
