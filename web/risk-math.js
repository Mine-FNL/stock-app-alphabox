// The sums behind the Portfolio Risk page, with no page in them so scripts/tests/test_risk_math.py can check each against numpy and scipy.
// Returns are daily fractions. A weight is a share of the account; what the weights leave over is cash (below zero: borrowed).
"use strict";
const RISK = (() => {
  const DAYS = 252, FACTORS = ["MKT", "SMB", "HML", "RMW", "CMA", "MOM", "RATES", "CREDIT"], LAMBDA = .94, MIN_FIT = 126, FIT = 756;
  const ok = v => v != null && Number.isFinite(v), sum = a => { let t = 0; for (const v of a) t += v; return t; }, mean = a => sum(a) / a.length;
  const sd = a => { const m = mean(a); let t = 0; for (const v of a) t += (v - m) ** 2; return Math.sqrt(t / (a.length - 1)); };
  const moments = a => { const n = a.length, m = mean(a); let b = 0, c = 0, d = 0; for (const v of a) { const x = v - m, y = x * x; b += y; c += y * x; d += y * y; } b /= n; return {mean: m, skew: c / n / b ** 1.5, kurt: d / n / (b * b) - 3}; };
  const quantile = (a, p) => { const v = Float64Array.from(a).sort(), k = (v.length - 1) * p, i = Math.floor(k); return i + 1 < v.length ? v[i] + (k - i) * (v[i + 1] - v[i]) : v[i]; };

  // normal and chi-squared
  function erfc(x) { const z = Math.abs(x), t = 1 / (1 + z / 2), r = t * Math.exp(-z * z - 1.26551223 + t * (1.00002368 + t * (.37409196 + t * (.09678418 + t * (-.18628806 + t * (.27886807 + t * (-1.13520398 + t * (1.48851587 + t * (-.82215223 + t * .17087277))))))))); return x >= 0 ? r : 2 - r; }
  const cdf = z => erfc(-z / Math.SQRT2) / 2, pdf = z => Math.exp(-z * z / 2) / Math.sqrt(2 * Math.PI);
  function inv(p) {        // Acklam's approximation
    const a = [-39.69683028665376, 220.9460984245205, -275.9285104469687, 138.357751867269, -30.66479806614716, 2.506628277459239], b = [-54.47609879822406, 161.5858368580409, -155.6989798598866, 66.80131188771972, -13.28068155288572],
      c = [-.007784894002430293, -.3223964580411365, -2.400758277161838, -2.549732539343734, 4.374664141464968, 2.938163982698783], d = [.007784695709041462, .3224671290700398, 2.445134137142996, 3.754408661907416];
    if (p > .97575) return -inv(1 - p);
    if (p < .02425) { const q = Math.sqrt(-2 * Math.log(p)); return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1); }
    const q = p - .5, r = q * q; return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1);
  }
  const chi1 = x => x <= 0 ? 1 : erfc(Math.sqrt(x / 2));      // chance of a chi-squared(1) above x

  // matrices as arrays of rows
  function invert(A) {
    const n = A.length, M = A.map((r, i) => [...r, ...Array.from({length: n}, (_, j) => +(i === j))]);
    for (let i = 0; i < n; i++) { let p = i; for (let k = i + 1; k < n; k++) if (Math.abs(M[k][i]) > Math.abs(M[p][i])) p = k; if (Math.abs(M[p][i]) < 1e-18) return null; [M[i], M[p]] = [M[p], M[i]]; const d = M[i][i]; for (let j = 0; j < 2 * n; j++) M[i][j] /= d; for (let k = 0; k < n; k++) if (k !== i) { const f = M[k][i]; if (f) for (let j = 0; j < 2 * n; j++) M[k][j] -= f * M[i][j]; } }
    return M.map(r => r.slice(n));
  }
  const times = (A, v) => A.map(r => { let t = 0; for (let j = 0; j < v.length; j++) t += r[j] * v[j]; return t; }), dot = (a, b) => { let t = 0; for (let i = 0; i < a.length; i++) t += a[i] * b[i]; return t; };
  function covOf(cols, div = 0) { const n = cols[0].length, z = cols.map(c => { const m = mean(c); return Float64Array.from(c, v => v - m); }), N = cols.length, S = Array.from({length: N}, () => new Float64Array(N)); for (let i = 0; i < N; i++) for (let j = i; j < N; j++) S[i][j] = S[j][i] = dot(z[i], z[j]) / (n - div); return S; }

  // least squares with a constant; standard errors allow for uneven and linked days (Newey and West, 1987)
  function ols(y, X) {
    const n = y.length, cols = [new Float64Array(n).fill(1), ...X], k = cols.length; if (n < k + 20) return null;
    const XX = cols.map(a => cols.map(b => dot(a, b))), I = invert(XX); if (!I) return null;
    const b = times(I, cols.map(a => dot(a, y))), e = new Float64Array(n); let ss = 0, st = 0; const m = mean(y);
    for (let t = 0; t < n; t++) { let f = 0; for (let j = 0; j < k; j++) f += b[j] * cols[j][t]; e[t] = y[t] - f; ss += e[t] ** 2; st += (y[t] - m) ** 2; }
    const L = Math.floor(4 * (n / 100) ** (2 / 9)), u = cols.map(c => c.map((v, t) => v * e[t])), M = cols.map(() => new Float64Array(k));
    for (let l = 0; l <= L; l++) { const w = 1 - l / (L + 1); for (let i = 0; i < k; i++) for (let j = 0; j < k; j++) { let g = 0; for (let t = l; t < n; t++) g += u[i][t] * u[j][t - l]; if (l) { M[i][j] += w * g; M[j][i] += w * g; } else M[i][j] += g; } }
    const A = I.map(r => times(M.map((_, j) => M.map(q => q[j])), r)), se = I.map((r, i) => Math.sqrt(Math.max(0, dot(A[i], r))));
    return {alpha: b[0], b: b.slice(1), t: b.map((v, i) => v / se[i]).slice(1), alpha_t: b[0] / se[0], r2: st > 0 ? 1 - ss / st : 0, resid: e, n};
  }

  // covariance pulled toward one shared correlation, by the amount that fits best (Ledoit and Wolf, 2004)
  function ledoitWolf(cols) {
    const N = cols.length, T = cols[0].length, S = covOf(cols); if (N === 1) return {S, shrink: 0, corr: 1};
    const z = cols.map(c => { const m = mean(c); return Float64Array.from(c, v => v - m); }), z2 = z.map(c => c.map(v => v * v)), z3 = z.map((c, i) => c.map((v, t) => v * z2[i][t])), s = S.map((r, i) => Math.sqrt(r[i]));
    let rb = 0; for (let i = 0; i < N; i++) for (let j = 0; j < N; j++) if (i !== j) rb += S[i][j] / (s[i] * s[j]); rb /= N * (N - 1);
    let phi = 0, rho = 0, gam = 0;
    for (let i = 0; i < N; i++) for (let j = 0; j < N; j++) { const ph = dot(z2[i], z2[j]) / T - S[i][j] ** 2; phi += ph; if (i === j) rho += ph; else { rho += rb * s[j] / s[i] * (dot(z3[i], z[j]) / T - S[i][i] * S[i][j]); gam += (S[i][j] - rb * s[i] * s[j]) ** 2; } }
    const shrink = gam > 0 ? Math.max(0, Math.min(1, (phi - rho) / gam / T)) : 0;
    return {S: S.map((r, i) => r.map((v, j) => i === j ? v : shrink * rb * s[i] * s[j] + (1 - shrink) * v)), shrink, corr: rb};
  }
  // each day's volatility as it stood the evening before, recent days counting most (RiskMetrics, 1996). One more entry than days: tomorrow's
  function ewma(r, lam = LAMBDA) { const n = Math.min(60, r.length), out = new Float64Array(r.length + 1); let v = 0; for (let i = 0; i < n; i++) v += r[i] ** 2 / n; out[0] = Math.sqrt(v); for (let t = 0; t < r.length; t++) { v = lam * v + (1 - lam) * r[t] ** 2; out[t + 1] = Math.sqrt(v); } return out; }

  // value at risk and expected shortfall, as losses above zero
  const tail = (a, c) => { const q = quantile(a, 1 - c), t = a.filter(v => v <= q); return {var: -q, es: -mean(t.length ? t : [q])}; };
  function bent(z, s, k) { return z + (z * z - 1) * s / 6 + (z ** 3 - 3 * z) * k / 24 - (2 * z ** 3 - 5 * z) * s * s / 36; }
  function atRisk(r, c) {
    const m = moments(r), s = sd(r), z = inv(1 - c), v = ewma(r), now = v[r.length], std = Array.from(r, (x, t) => x / v[t]), f = tail(std, c), n = r.length;
    let cf = 0; const N = 2000; for (let i = 0; i < N; i++) cf += bent(inv((i + .5) / N * (1 - c)), m.skew, m.kurt) / N;
    let bends = false; for (let x = -3.5; x <= 3.5; x += .1) if (1 + x * m.skew / 3 + (3 * x * x - 3) * m.kurt / 24 - (6 * x * x - 5) * m.skew ** 2 / 36 <= 0) bends = true;
    const sorted = Float64Array.from(r).sort(), p = 1 - c, half = 1.96 * Math.sqrt(n * p * (1 - p)), at = k => -sorted[Math.max(0, Math.min(n - 1, Math.round(k)))];
    return {hist: tail(Array.from(r), c), normal: {var: -(m.mean + z * s), es: -(m.mean - s * pdf(z) / (1 - c))}, bent: {var: -(m.mean + s * bent(z, m.skew, m.kurt)), es: -(m.mean + s * cf), bad: bends}, now: {var: f.var * now, es: f.es * now}, range: [at(n * p + half), at(n * p - half)], vol_now: now, n};
  }
  function over(r, h) { const out = []; let g = 1; for (let t = 0; t < r.length; t++) { g *= 1 + r[t]; if (t >= h) g /= 1 + r[t - h]; if (t >= h - 1) out.push(g - 1); } return out; }

  // would the number have held? Each day's limit uses only the days before it
  function kupiec(x, n, p) { const l = (a, q) => a ? a * Math.log(q) : 0, lr = -2 * (l(n - x, 1 - p) + l(x, p) - l(n - x, 1 - x / n) - l(x, x / n)); return {lr, p: chi1(lr)}; }
  function christoffersen(hit) {
    const n = [[0, 0], [0, 0]]; for (let t = 1; t < hit.length; t++) n[+hit[t - 1]][+hit[t]]++;
    const l = (a, q) => a ? a * Math.log(q) : 0, a = n[0][1] / Math.max(1, n[0][0] + n[0][1]), b = n[1][1] / Math.max(1, n[1][0] + n[1][1]), q = (n[0][1] + n[1][1]) / (hit.length - 1);
    const lr = Math.max(0, -2 * (l(n[0][0] + n[1][0], 1 - q) + l(n[0][1] + n[1][1], q) - l(n[0][0], 1 - a) - l(n[0][1], a) - l(n[1][0], 1 - b) - l(n[1][1], b))); return {lr, p: chi1(lr), pairs: n[1][1]};
  }
  function backtest(r, c = .99, back = 500, most = 1000) {
    const days = Math.min(most, r.length - back); if (days < 250) return null;
    const v = ewma(r), from = r.length - days, z = inv(1 - c), lines = {hist: [], normal: [], now: []};
    for (let t = from; t < r.length; t++) { const w = r.slice(t - back, t), s = w.map((x, i) => x / v[t - back + i]); lines.hist.push(-quantile(w, 1 - c)); lines.normal.push(-(mean(w) + z * sd(w))); lines.now.push(-quantile(s, 1 - c) * v[t]); }
    const out = {from, days, expect: days * (1 - c), r: Array.from(r.slice(from)), m: {}};
    for (const k in lines) { const hit = lines[k].map((x, i) => r[from + i] < -x), n = hit.filter(Boolean).length, year = hit.slice(-250).filter(Boolean).length; out.m[k] = {line: lines[k], hit, n, year, zone: year <= 4 ? "green" : year <= 9 ? "yellow" : "red", kupiec: kupiec(n, days, 1 - c), apart: christoffersen(hit)}; }
    return out;
  }

  // the path of one unit
  function path(r) {
    let g = 1, top = 1, topAt = -1, worst = 0, a = -1, z = -1, long = 0, longFrom = -1; const value = [], down = [];
    for (let t = 0; t < r.length; t++) { g *= 1 + r[t]; if (g >= top) { top = g; topAt = t; } else if (t - topAt > long) { long = t - topAt; longFrom = topAt; } const d = g / top - 1; if (d < worst) { worst = d; a = topAt; z = t; } value.push(g); down.push(d); }
    return {value, down, worst, from: a, to: z, long, longFrom};
  }
  function record(r, rf) {
    const n = r.length, x = r.map((v, t) => v - rf[t]), p = path(r), m = moments(x), s = sd(x), sr = m.mean / s, cagr = p.value[n - 1] > 0 ? p.value[n - 1] ** (DAYS / n) - 1 : -1; let d = 0; for (const v of x) d += Math.min(0, v) ** 2;
    return {n, cagr, vol: sd(r) * Math.sqrt(DAYS), sharpe: sr * Math.sqrt(DAYS), sharpe_se: Math.sqrt((1 + sr * sr / 2 - m.skew * sr + m.kurt / 4 * sr * sr) / n * DAYS), sortino: m.mean * DAYS / Math.sqrt(d / n * DAYS), skew: m.skew, kurt: m.kurt, best: Math.max(...r), worst_day: Math.min(...r), up: r.filter(v => v > 0).length / n, calmar: p.worst < 0 ? cagr / -p.worst : null, path: p};
  }

  // one asset's link to the factors over its latest days, for stress tests and for days before it traded
  const draw = seed => () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; };
  function fit(r, F, rf, stop) { const at = []; for (let t = stop - 1; t >= 0 && t >= stop - FIT; t--) if (ok(r[t])) at.push(t); if (at.length < MIN_FIT) return null; return ols(Float64Array.from(at, t => r[t] - rf[t]), F.map(f => Float64Array.from(at, t => f[t]))); }
  // missing days get what the factors imply plus one of the asset's own unexplained days, picked by a fixed seed: SIMULATED, and counted
  function fill(r, f, F, rf, stop, seed) { const next = draw(seed), out = Float64Array.from(r), made = new Uint8Array(r.length); for (let t = 0; t < r.length; t++) if (!ok(r[t])) { made[t] = 1; let v = rf[t]; if (t < stop) { for (let k = 0; k < F.length; k++) v += f.b[k] * F[k][t]; v += f.resid[Math.floor(next() * f.resid.length)]; } out[t] = Math.max(-.99, v); } return {r: out, made}; }

  // d: {rf, F, stop}; held: [{t, w, r}], r with NaN where there is no price; o: {look}
  function analyse(d, held, o) {
    const T = d.rf.length, W = Math.min(o.look, T), a = T - W, out = {left: []}, H = [];
    held.forEach((x, i) => { const f = fit(x.r, d.F, d.rf, d.stop); f ? H.push({...x, fit: f, ...((z) => ({full: z.r, made: z.made}))(fill(x.r, f, d.F, d.rf, d.stop, 7919 * (i + 1)))}) : out.left.push(x.t); });
    if (!H.length) return {...out, H};
    const w = H.map(x => x.w), gross = sum(w.map(Math.abs)), cash = 1 - sum(w), p = new Float64Array(T), real = new Float64Array(T);
    for (let t = 0; t < T; t++) { let v = cash * d.rf[t], g = 0; for (const x of H) { v += x.w * x.full[t]; if (!x.made[t]) g += Math.abs(x.w); } p[t] = v; real[t] = g / gross; }
    let from = T - 1; while (from > 0 && real[from - 1] >= .8) from--; from = Math.min(from, a);
    const cols = H.map(x => x.full.slice(a)), lw = ledoitWolf(cols), Sw = times(lw.S, w), v2 = dot(w, Sw), vols = lw.S.map((r, i) => Math.sqrt(r[i])), win = p.slice(a), Y = Math.sqrt(DAYS);
    const share = Sw.map((v, i) => w[i] * v / v2), S = covOf(cols, 1), corr = lw.S.map((r, i) => Array.from(r, (v, j) => v / vols[i] / vols[j]));
    // factors, on the days of the window the factor file covers
    const fa = Math.max(0, d.stop - W), Fw = d.F.map(f => f.slice(fa, d.stop)), y = Float64Array.from({length: d.stop - fa}, (_, i) => p[fa + i] - d.rf[fa + i]), reg = ols(y, Fw), Fc = covOf(Fw, 1), Fb = times(Fc, reg.b), vy = sd(y) ** 2;
    const parts = reg.b.map((b, k) => b * Fb[k] / vy), beta = d.F.map((_, k) => sum(H.map(x => x.w * x.fit.b[k])));
    const nt = sum(w.map(v => (Math.abs(v) / gross) ** 2));
    return {...out, H, w, gross, net: sum(w), cash, p, real, from, a, filled: 1 - mean(real.slice(a)), lw: {shrink: lw.shrink, corr: lw.corr},
      vol: {lw: Math.sqrt(v2) * Y, plain: Math.sqrt(dot(w, times(S, w))) * Y, now: ewma(win)[W] * Y, factor: Math.sqrt(Math.max(0, dot(beta, times(Fc, beta)) + sum(H.map(x => (x.w * sd(x.fit.resid)) ** 2)))) * Y},
      vols: vols.map(v => v * Y), share, marginal: Sw.map(v => v / Math.sqrt(v2) * Y), corr, alone: sum(w.map((v, i) => Math.abs(v) * vols[i])) * Y, ratio: sum(w.map((v, i) => Math.abs(v) * vols[i])) / Math.sqrt(v2), names: 1 / nt,
      reg: {...reg, resid: null}, parts, own: 1 - sum(parts), beta, Fc, win, long: p.slice(from), longRf: d.rf.slice(from)};
  }
  // a shock to some factors: the rest held still, or moved as they usually do with those shocked
  function shock(Fc, beta, set, follow) {
    const K = beta.length, at = Object.keys(set).map(Number), f = new Array(K).fill(0); for (const k of at) f[k] = set[k];
    if (follow && at.length) { const I = invert(at.map(i => at.map(j => Fc[i][j]))), g = times(I, at.map(i => set[i])); for (let k = 0; k < K; k++) if (!at.includes(k)) f[k] = sum(at.map((i, j) => Fc[k][i] * g[j])); }
    return {f, part: f.map((v, k) => v * beta[k]), total: dot(f, beta)};
  }
  // a past episode, holding today's weights from its first evening; days an asset didn't trade use its factor links alone
  function replay(d, A, i, j) {
    let total = 0, proxied = 0; const by = [];
    for (const x of A.H) { let g = 1, miss = 0; for (let t = i + 1; t <= j; t++) { let v = x.r[t]; if (!ok(v)) { miss++; v = d.rf[t]; if (t < d.stop) for (let k = 0; k < d.F.length; k++) v += x.fit.b[k] * d.F[k][t]; } g *= Math.max(0, 1 + v); } const c = x.w * (g - 1); total += c; if (miss) proxied += Math.abs(x.w) / A.gross * miss / (j - i); by.push({t: x.t, r: g - 1, c, proxy: miss / (j - i)}); }
    let g = 1; for (let t = i + 1; t <= j; t++) g *= 1 + d.rf[t]; total += A.cash * (g - 1); return {total, proxied, by};
  }
  function tailShare(A, c) { const q = quantile(A.win, 1 - c), at = []; A.win.forEach((v, i) => { if (v <= q) at.push(i + A.a); }); const all = mean(at.map(t => A.p[t])); return A.H.map(x => x.w * mean(at.map(t => x.full[t])) / all); }
  // the market's worst stretches: whole months that don't overlap, worst first picked, until they cover `part` of the days. Whole stretches,
  // not single worst days, because choosing days by how far the market fell squeezes the correlations measured on them
  function stretches(mkt, to, len = 21, part = .1) {
    const n = Math.round(part * to / len), cum = [0]; if (n < 3) return []; for (let t = 0; t < to; t++) cum.push(cum[t] + Math.log1p(mkt[t]));
    const all = Array.from({length: to - len + 1}, (_, i) => ({i, j: i + len, r: Math.expm1(cum[i + len] - cum[i])})).filter(x => x.r < 0).sort((a, b) => a.r - b.r), out = [];
    for (const x of all) { if (out.length === n) break; if (out.every(y => x.j <= y.i || x.i >= y.j)) out.push(x); } return out.sort((a, b) => a.i - b.i);
  }
  // correlation of two assets on the listed days both really traded; null with fewer than `least`
  function pair(a, b, at, least) { let n = 0, x = 0, y = 0, xx = 0, yy = 0, xy = 0; for (const t of at) { const u = a[t], v = b[t]; if (u !== u || v !== v) continue; n++; x += u; y += v; xx += u * u; yy += v * v; xy += u * v; } if (n < least) return null; const q = (xx - x * x / n) * (yy - y * y / n); return q > 0 ? (xy - x * y / n) / Math.sqrt(q) : null; }
  // how the holdings' links change in those stretches. Only real prices count, over all the history each pair has
  function crash(d, A, least = 60) {
    const st = stretches(Float64Array.from({length: d.stop}, (_, t) => d.F[0][t] + d.rf[t]), d.stop), N = A.H.length; if (!st.length || N < 2) return null;
    const on = new Uint8Array(d.stop); for (const x of st) on.fill(1, x.i, x.j); const bad = [], rest = []; on.forEach((v, t) => (v ? bad : rest).push(t));
    const grid = () => A.H.map((_, i) => A.H.map((_, j) => i === j ? 1 : null)), calm = grid(), rough = grid(), got = [], days = st.map(x => Array.from({length: x.j - x.i}, (_, k) => x.i + k)), by = st.map(() => [0, 0, 0]); let short = 0;
    for (let i = 0; i < N; i++) for (let j = i + 1; j < N; j++) { const a = A.H[i].r, b = A.H[j].r, r = pair(a, b, bad, least), c = r == null ? null : pair(a, b, rest, least); if (r == null || c == null) { short++; continue; }
      rough[i][j] = rough[j][i] = r; calm[i][j] = calm[j][i] = c; got.push([i, j]); days.forEach((at, k) => { const v = pair(a, b, at, 15); if (v != null) { by[k][0] += v; by[k][1] += c; by[k][2]++; } }); }
    if (!got.length) return null;
    // today's weights and volatilities throughout, so only the correlations differ; a pair without enough history keeps the window's
    const s = A.vols.map((v, i) => v * A.w[i]), vol = M => { let t = 0; for (let i = 0; i < N; i++) for (let j = 0; j < N; j++) t += s[i] * s[j] * (M[i][j] ?? A.corr[i][j]); return Math.sqrt(Math.max(0, t)); }, avg = M => mean(got.map(([i, j]) => M[i][j]));
    const own = M => M.map((r, i) => { const v = r.filter((x, j) => j !== i && x != null); return v.length ? mean(v) : null; });
    return {st: st.map((x, k) => ({...x, c: by[k][2] ? by[k][0] / by[k][2] : null, u: by[k][2] ? by[k][1] / by[k][2] : null})), calm, rough, pairs: got.length, short, usual: avg(calm), worst: avg(rough), own: [own(calm), own(rough)], vol: [vol(calm), vol(rough)], days: bad.length};
  }
  // holdings that move as one: join the two closest groups while their average correlation is at least `cut` (average linkage)
  function groups(C, cut) {
    const g = C.map((_, i) => [i]), S = C.map(r => Array.from(r));          // S: sums of correlations between groups
    for (;;) { let best = -2, a = -1, b = -1; for (let i = 0; i < g.length; i++) for (let j = i + 1; j < g.length; j++) { const v = S[i][j] / (g[i].length * g[j].length); if (v > best) { best = v; a = i; b = j; } }
      if (a < 0 || best < cut) return g; g[a] = g[a].concat(g[b]); for (let k = 0; k < g.length; k++) if (k !== a && k !== b) S[a][k] = S[k][a] = S[a][k] + S[b][k]; g.splice(b, 1); S.splice(b, 1); S.forEach(r => r.splice(b, 1)); }
  }
  // the average correlation between holdings over the last `len` days, every `step` days. With each holding scaled to its own average and
  // swing over those days, the sum's variance gives the average of all pairs at once. Starts once four-fifths of the holdings have prices
  function rolling(A, len = 63, step = 5) {
    const T = A.H[0].r.length, N = A.H.length, at = [], v = [], n = []; if (N < 2) return {at, v, n};
    for (let t = T; t >= len; t -= step) { const z = new Float64Array(len); let k = 0;
      for (const x of A.H) { const r = x.r.subarray(t - len, t); let m = 0, q = 0; for (const u of r) m += u; m /= len; if (m !== m) continue; for (const u of r) q += (u - m) ** 2; if (!(q > 0)) continue; q = Math.sqrt(q); k++; for (let i = 0; i < len; i++) z[i] += (r[i] - m) / q; }
      if (k < Math.max(2, .8 * N)) break; at.push(t - 1); v.push((dot(z, z) - k) / (k * (k - 1))); n.push(k); }
    return {at: at.reverse(), v: v.reverse(), n: n.reverse()};
  }
  // each holding's average link to the others over the last `len` days, and over the rest of the window before them
  function lately(A, len = 63) {
    const T = A.H[0].r.length, run = (i, j) => Array.from({length: j - i}, (_, k) => i + k), cut = [run(A.a, T - len), run(T - len, T)];
    return cut.map(at => { const N = A.H.length, t = new Array(N).fill(0), n = new Array(N).fill(0); for (let i = 0; i < N; i++) for (let j = i + 1; j < N; j++) { const c = pair(A.H[i].r, A.H[j].r, at, 60); if (c != null) { t[i] += c; t[j] += c; n[i]++; n[j]++; } } return t.map((v, i) => n[i] ? v / n[i] : null); });
  }
  // the portfolio with `size` of the account in asset t. trim: everything else, cash included, shrinks evenly to pay for it; otherwise cash pays.
  // Both volatilities come from one covariance, so the difference is the holding's and not the estimate's
  function adding(d, A, t, r, size, trim, look) {
    const keep = A.H.findIndex(x => x.t === t), at = s => { const w = A.w.map(v => trim ? v * (1 - s) : v); keep < 0 ? w.push(s) : w[keep] += s; return w; }, held = A.H.map(x => ({t: x.t, r: x.r})); if (keep < 0) held.push({t, r});
    const w = at(size), B = analyse(d, held.map((x, i) => ({...x, w: w[i]})), {look}); if (B.left.length) return null;
    const vol = s => { const x = at(s).map((v, i) => v * B.vols[i]); return Math.sqrt(Math.max(0, dot(x, times(B.corr, x)))); }, k = keep < 0 ? held.length - 1 : keep;
    const all = Array.from({length: A.p.length}, (_, i) => i), real = all.filter(i => A.real[i] >= .8), st = stretches(Float64Array.from({length: d.stop}, (_, i) => d.F[0][i] + d.rf[i]), d.stop), on = new Set(st.flatMap(x => all.slice(x.i, x.j)));
    return {B, k, held: keep >= 0, vol, before: vol(0), after: vol(size), corr: pair(A.p, r, real.filter(i => i >= A.a), 60), usual: pair(A.p, r, real.filter(i => i < d.stop && !on.has(i)), 60), crash: pair(A.p, r, real.filter(i => on.has(i)), 60), made: mean(B.H[k].made.slice(A.a))};
  }
  function sell(A, value, adv, rate = .2) { return A.H.map((x, i) => ok(adv[i]) && adv[i] > 0 ? Math.abs(x.w) * value / (rate * adv[i]) : null); }

  // reading a pasted or dropped list. Returns {rows: [{t, q, kind}], kind, notes}; kind: equal, weight, shares, value
  const HEAD = {t: /^(ticker|symbol|asset|security|instrument|holding|name|coin|isin)s?$/, weight: /^(weight|weights|wt|allocation|alloc|percent|pct|%|(%|percent) of (account|acct|portfolio|net assets|nav|total)|weight ?\(?%\)?|portfolio %)$/, shares: /^(shares?|quantity|qty|units?|position|contracts|amount)$/, value: /^(value|market ?value|mkt ?val(ue)?|notional|usd|current value|position value|total value|ending value|dollars)( ?\(?(\$|usd)\)?)?$/};
  const is = (z, x) => HEAD[z].test(x) || HEAD[z].test(x.replace(/^.*?\((.+)\)$/, "$1")) || HEAD[z].test(x.replace(/ ?\(.*\)$/, ""));
  function cells(line, sep) { const out = []; let q = false, v = ""; for (const c of line) { if (c === '"') q = !q; else if (!q && (sep === " " ? /\s/.test(c) : c === sep)) { if (sep !== " " || v) out.push(v); v = ""; } else v += c; } out.push(v); return out.map(x => x.trim()); }
  function number(s) { let t = String(s).trim().replace(/[−–]/g, "-"); if (!t) return null; const neg = /^\(.*\)$/.test(t), pct = /%/.test(t); t = t.replace(/[()$€£,%\s]/g, "").replace(/^\+/, ""); if (!/^-?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?$/i.test(t)) return null; const v = +t * (neg ? -1 : 1); return Number.isFinite(v) ? {v, pct} : null; }
  function parse(text, want = "") {        // want: the kind the reader chose, over what the list looks like
    const lines = text.replace(/^\uFEFF/, "").split(/\r?\n/).map(x => x.trim()).filter(x => x && !x.startsWith("#")), notes = [], bad = []; if (!lines.length) return {rows: [], kind: "equal", notes};
    if (lines.length === 1 && !/\d/.test(lines[0].replace(/[A-Za-z.\-]+\d+/g, ""))) lines.splice(0, 1, ...lines[0].split(/[,;\s]+/).filter(Boolean));
    const sep = ["\t", ";", ","].find(c => lines.filter(x => x.includes(c)).length >= lines.length * .5) || " ";
    let grid = lines.map(x => cells(x, sep)), ci = 0, qi = -1, kind = null; const low = r => r.map(x => x.toLowerCase().replace(/\s+/g, " ")), head = r => { const x = low(r), i = x.findIndex(v => HEAD.t.test(v)); return i >= 0 && x.some((v, j) => j !== i && (is("weight", v) || is("value", v) || is("shares", v))); };
    const top = grid.slice(0, 30).findIndex(head), table = top >= 0; if (table) grid = grid.slice(top);          // a broker's file can have its own lines above the header
    const k = low(grid[0]), tick = k.findIndex(x => /^(ticker|symbol)s?$/.test(x)), hi = tick >= 0 ? tick : k.findIndex(x => HEAD.t.test(x)), kinds = ["value", "weight", "shares"].map(z => [z, k.findIndex((x, i) => i !== hi && is(z, x))]).filter(z => z[1] >= 0).sort((a, b) => (b[0] === want) - (a[0] === want));
    if (hi >= 0 && (kinds.length || grid[0].length === 1 || tick >= 0)) { ci = tick >= 0 ? tick : hi; if (kinds.length) { [kind, qi] = kinds[0]; if (kinds.length > 1) notes.push(`Used the ${k[qi]} column and left out ${kinds.slice(1).map(z => k[z[1]]).join(" and ")}.`); } grid = grid.slice(1); }
    else { const wide = Math.max(...grid.map(r => r.length)); for (let j = 1; j < wide && qi < 0; j++) if (grid.filter(r => number(r[j] ?? "")).length >= grid.length * .5) qi = j; }
    const rows = []; let pct = false;
    for (const r of grid) { if (table && r.filter(Boolean).length < 2) continue; const t = (r[ci] || "").toUpperCase().replace(/^\$(?=.)/, "").replace(/\*+$/, ""); if (!t || /^((ACCOUNT |GRAND |PORTFOLIO |SUB ?)?TOTALS?|SUM|PENDING ACTIVITY)\b/.test(t)) continue; if (qi < 0) { rows.push({t, q: 1}); continue; } const n = number(r[qi] ?? ""); if (!n) { bad.push(t); continue; } pct = pct || n.pct; rows.push({t, q: n.v}); }
    if (bad.length) notes.push(`No usable number for ${bad.slice(0, 8).join(", ")}${bad.length > 8 ? ` and ${bad.length - 8} more` : ""}: left out.`);
    if (qi < 0) return {rows, kind: "equal", notes, table};
    if (!kind) { const g = sum(rows.map(r => Math.abs(r.q))), near = v => Math.abs(g - v) <= v * .05; kind = pct || near(1) || near(100) ? "weight" : "shares"; notes.push(kind === "weight" ? "Read the numbers as weights." : "Read the numbers as share counts. If they are dollars or weights, change Amounts under Portfolio."); }
    if (want && kind !== want) { if (want === "equal") return {rows: rows.map(r => ({t: r.t, q: 1})), kind: want, notes: []}; if (kind === "weight" && pct) rows.forEach(r => { r.q /= 100; }); kind = want; pct = false; notes.length = bad.length ? 1 : 0; }
    if (kind === "weight" && (pct || sum(rows.map(r => Math.abs(r.q))) > 5)) rows.forEach(r => { r.q /= 100; });
    return {rows, kind, notes, table};
  }
  // holdings to weights. price(t): the last close. Cash rows count as cash. Base: the account's net value, or its gross where longs and shorts nearly cancel
  // money-market funds have five letters ending in XX
  const CASH = /^(CASH|USD|US DOLLARS?|CASH ?(&|AND) ?(CASH )?(EQUIVALENTS|INVESTMENTS)|CASH ?(&|AND) ?SWEEP( VEHICLE)?|SWEEP|MONEY MARKET|[A-Z]{3}XX|\$+)$/;
  function weigh(rows, kind, price) {
    const by = new Map(); let cash = 0; for (const r of rows) { if (CASH.test(r.t)) { if (kind !== "equal") cash += r.q; continue; } by.set(r.t, (by.get(r.t) || 0) + (kind === "equal" ? (by.has(r.t) ? 0 : 1) : kind === "shares" ? r.q * price(r.t) : r.q)); }
    const t = [...by.keys()].filter(k => by.get(k)), v = t.map(k => by.get(k)), gross = sum(v.map(Math.abs)), net = sum(v) + cash;
    if (!t.length) return {t, w: [], value: null, base: "none"};
    if (kind === "equal") return {t, w: v.map(() => 1 / t.length), value: null, base: "equal"};
    if (kind === "weight") return {t, w: v, value: null, base: "given"};
    const base = net > .1 * gross ? net : gross; return {t, w: v.map(x => x / base), cash: cash / base, value: base, base: base === net ? "net" : "gross"};
  }
  // the portfolio as a file that reads back in as the same one: dollars when the account's size is known, weights always
  function listing(L, name, value) {
    const left = L.cash ?? (L.base === "given" ? 1 - sum(L.w) : 0), rows = [...L.t.map((t, i) => [t, name(t), L.w[i]]), ...(Math.abs(left) > 5e-5 ? [["CASH", left < 0 ? "Borrowed" : "Cash", left]] : [])];
    return [["Ticker", "Name", "Weight", ...(value ? ["Value"] : [])], ...rows.map(([t, n, w]) => [t, n, +(100 * w).toFixed(6) + "%", ...(value ? [+(w * value).toFixed(2)] : [])])];
  }
  return {DAYS, FACTORS, mean, sd, moments, quantile, cdf, inv, chi1, ols, covOf, ledoitWolf, ewma, atRisk, over, kupiec, christoffersen, backtest, path, record, fit, fill, analyse, shock, replay, tailShare, rolling, lately, adding, stretches, pair, crash, groups, sell, parse, weigh, listing, CASH, invert, sum};
})();
if (typeof module !== "undefined") module.exports = RISK;
