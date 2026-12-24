"""The Technicals screen's sums (web/tech.js, run in node) against separate numpy and pandas versions."""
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
    dates = [f"2020-{1 + i // 28:02d}-{1 + i % 28:02d}" for i in range(N)]
    got = js(
        "const A=V.analyse({date:D.dates,c:D.c,h:D.h,l:D.l,v:D.v});"
        "const bad=Object.values(A.series).flatMap(x=>x&&typeof x==='object'?Object.values(x).flatMap(y=>y&&typeof y==='object'?Object.values(y):[y]):[x]).concat(Object.values(A).filter(x=>typeof x==='number')).some(x=>typeof x==='number'&&!isFinite(x));"
        "return {A:{n:A.n,date:A.date,close:A.close,sma:A.sma,rsi:A.rsi,macd:A.macd,boll:A.boll,stoch:A.stoch,atr:A.atr,atrPct:A.atrPct,adx:A.adx,plusDI:A.plusDI,minusDI:A.minusDI,volumeRatio:A.volumeRatio,range:A.range,cond:V.conditions(A)},bad}",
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
    signs = [np.sign(c[-1] - c[-n:].mean()) for n in (20, 50, 100, 200)] + [
        np.sign(A["rsi"] - 50), np.sign(line[-1] - signal[-1]), np.sign(k[-1] - dd[-1]), np.sign(pdi[-1] - mdi[-1])]
    assert A["cond"]["up"] == sum(x > 0 for x in signs) and A["cond"]["down"] == sum(x < 0 for x in signs)
    assert A["cond"]["total"] == 8 and A["cond"]["up"] + A["cond"]["down"] == 8

    # ten days: no averages or oscillators yet, only the range since listing
    short = {k: bars[k][:10] for k in ("o", "h", "l", "c", "v")}
    got = js(
        "const A=V.analyse({c:D.c,h:D.h,l:D.l,v:D.v});"
        "return {sma20:A.sma[20],sma50:A.sma[50],rsi:A.rsi,macd:A.macd.line,boll:A.boll.middle,stoch:A.stoch.k,atr:A.atr,adx:A.adx,vr:A.volumeRatio,range:A.range,cond:V.conditions(A),s20arr:A.series.sma[20].slice(0,3)}",
        **short)
    assert got["sma20"] is None and got["sma50"] is None and got["rsi"] is None and got["macd"] is None
    assert got["boll"] is None and got["stoch"] is None and got["atr"] is None and got["adx"] is None and got["vr"] is None
    assert got["s20arr"] == [None, None, None] and got["cond"]["total"] == 0
    assert got["range"]["days"] == 10 and got["range"]["high"] == pytest.approx(short["h"][:10].max())
    assert got["range"]["position"] == pytest.approx((short["c"][-1] - short["l"][:10].min()) / (short["h"][:10].max() - short["l"][:10].min()))

    # twenty-five days: 20-day average, RSI, bands, stochastic, ATR and +DI exist; 50-day average, MACD, ADX and volume ratio don't
    mid = {k: bars[k][:25] for k in ("o", "h", "l", "c", "v")}
    got = js(
        "const A=V.analyse({c:D.c,h:D.h,l:D.l,v:D.v});"
        "return {sma20:A.sma[20],sma50:A.sma[50],rsi:A.rsi,macd:A.macd.signal,boll:A.boll.pctB,stoch:A.stoch.d,atr:A.atr,adx:A.adx,pdi:A.plusDI,vr:A.volumeRatio,range:A.range}",
        **mid)
    assert got["sma20"] is not None and got["sma50"] is None and got["rsi"] is not None and got["macd"] is None
    assert got["boll"] is not None and got["stoch"] is not None and got["atr"] is not None
    assert got["adx"] is None and got["pdi"] is not None and got["vr"] is None and got["range"]["days"] == 25
