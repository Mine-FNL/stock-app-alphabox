// The Volatility screen on a company's Research page: how much the share price moves, worked out in the browser from the daily bars the
// price chart already loads (stock-data/ohlc/<ticker>.json), so it adds no file. Not from option prices: the site has none.
//   cone       realized volatility over 1 week to 1 year, against its own range over the past 10 years
//   history    the same at every week of the past 5 years (or every month since 1998), as a heatmap
//   estimators close-to-close against Parkinson, Garman-Klass, Rogers-Satchell and Yang-Zhang, which use the day's open, high and low
//   surface    a GARCH(1,1) fitted to the stock's returns sets the level for each expiry; options priced on paths that redraw the stock's
//              own past standardized moves (filtered historical simulation) give the smile; Black-Scholes turns prices back into vols
// The sums are VOL.math, tested against numpy and scipy (tests/test_vol_math.py).
"use strict";
const VOL = (() => {
  const YEAR = 252, LN2 = Math.log(2);
  const HORIZONS = [5, 10, 21, 63, 126, 252];
  const NAMES = {5: "1 week", 10: "2 weeks", 21: "1 month", 63: "3 months", 126: "6 months", 252: "1 year"};
  const PAST = {5: "week", 10: "2 weeks", 21: "month", 63: "3 months", 126: "6 months", 252: "year"};
  const STRIKES = [.7, .75, .8, .85, .9, .95, 1, 1.05, 1.1, 1.15, 1.2, 1.25, 1.3];

  // ---- the sums
  const mean = a => { let s = 0; for (const x of a) s += x; return s / a.length; };
  const sd = a => { const m = mean(a); let s = 0; for (const x of a) s += (x - m) ** 2; return Math.sqrt(s / (a.length - 1)); };
  function quantile(sorted, p) {          // numpy's default (linear between the two nearest)
    const i = (sorted.length - 1) * p, lo = Math.floor(i), hi = Math.ceil(i);
    return sorted[lo] + (sorted[hi] - sorted[lo]) * (i - lo);
  }

  // daily log returns of the close. The split-adjusted close is rounded (AAPL in 1998 is $0.117), which alone would add volatility,
  // so a day's return comes from the unadjusted close unless the adjustment changed that day (a split), when the adjusted one is used.
  function returns(c, u) {
    const r = new Float64Array(c.length - 1);
    for (let i = 1; i < c.length; i++) {
      const adj = Math.log(c[i] / c[i - 1]);
      const ok = u && u[i] > 0 && u[i - 1] > 0;
      const split = ok && Math.abs(Math.log((c[i] / u[i]) / (c[i - 1] / u[i - 1]))) > .1;
      r[i - 1] = ok && !split ? Math.log(u[i] / u[i - 1]) : adj;
    }
    return r;
  }

  // annualized volatility of the n returns ending at each day (null before there are n); running sums, so any length is quick
  function rolling(r, n) {
    const out = new Array(r.length).fill(null);
    let s = 0, q = 0;
    for (let i = 0; i < r.length; i++) {
      s += r[i]; q += r[i] * r[i];
      if (i >= n) { s -= r[i - n]; q -= r[i - n] * r[i - n]; }
      if (i >= n - 1) out[i] = Math.sqrt(Math.max(0, (q - s * s / n) / (n - 1)) * YEAR);
    }
    return out;
  }

  // the cone: for each horizon, every window of the past `years` (overlapping), its spread, and the newest window
  function cone(r, years = 10, horizons = HORIZONS) {
    const from = Math.max(0, r.length - years * YEAR);
    return horizons.filter(n => r.length - from >= 2 * n).map(n => {
      const v = rolling(r, n).slice(from + n - 1).filter(x => x != null).sort((a, b) => a - b);
      const now = rolling(r, n)[r.length - 1];
      let below = 0; for (const x of v) if (x < now) below++;
      return {n, now, rank: below / v.length, p: [0, .1, .25, .5, .75, .9, 1].map(p => quantile(v, p))};
    });
  }

  // five estimators over the last n days of bars {o, h, l, c, u}; the range ones are null where the bars can't carry them
  function estimators(b, n) {
    const N = b.c.length; if (N < n + 1) return null;
    const cc = sd(returns(b.c.slice(N - n - 1), b.u && b.u.slice(N - n - 1))) * Math.sqrt(YEAR);
    let park = 0, gk = 0, rs = 0, good = 0, cheap = false;
    const over = [], intra = [];
    for (let i = N - n; i < N; i++) {
      const o = b.o[i], h = b.h[i], l = b.l[i], c = b.c[i], p = b.c[i - 1];
      if (!(o > 0 && h > 0 && l > 0 && c > 0 && p > 0) || h < Math.max(o, c) || l > Math.min(o, c)) continue;
      if (c < .5) cheap = true;                                  // rounding swamps the day's range
      const hl = Math.log(h / l), co = Math.log(c / o);
      park += hl * hl; gk += .5 * hl * hl - (2 * LN2 - 1) * co * co;
      rs += Math.log(h / c) * Math.log(h / o) + Math.log(l / c) * Math.log(l / o);
      over.push(Math.log(o / p)); intra.push(co); good++;
    }
    const out = {cc, park: null, gk: null, rs: null, yz: null};
    if (good < .9 * n || cheap || park === 0) return out;        // days with no range at all: the data has closes only
    out.park = Math.sqrt(park / good / (4 * LN2) * YEAR);
    out.gk = Math.sqrt(Math.max(0, gk / good) * YEAR);
    out.rs = Math.sqrt(Math.max(0, rs / good) * YEAR);
    const k = .34 / (1.34 + (good + 1) / (good - 1));
    out.yz = Math.sqrt((sd(over) ** 2 + k * sd(intra) ** 2 + (1 - k) * Math.max(0, rs / good)) * YEAR);
    return out;
  }

  // GARCH(1,1), Gaussian likelihood, with the long-run variance fixed at the sample's (variance targeting): w = v(1 - a - b)
  function loglik(e, v, a, b) {
    if (!(a > 0 && b > 0 && a + b < .9995)) return -Infinity;
    const w = v * (1 - a - b); let s2 = v, L = 0;
    for (let i = 0; i < e.length; i++) { L -= .5 * (Math.log(2 * Math.PI * s2) + e[i] * e[i] / s2); s2 = w + a * e[i] * e[i] + b * s2; }
    return L;
  }
  function nelderMead(f, x0, steps, iters = 400) {      // minimizes f over a few dimensions
    let P = [x0, ...steps.map((d, j) => x0.map((x, k) => x + (k === j ? d : 0)))].map(x => [x, f(x)]);
    for (let it = 0; it < iters; it++) {
      P.sort((p, q) => p[1] - q[1]);
      if (Math.abs(P[P.length - 1][1] - P[0][1]) < 1e-10 * (1 + Math.abs(P[0][1]))) break;
      const n = P.length - 1, c = x0.map((_, k) => P.slice(0, n).reduce((s, p) => s + p[0][k], 0) / n), worst = P[n];
      const at = t => c.map((x, k) => x + t * (worst[0][k] - x)), r = at(-1), fr = f(r);
      if (fr < P[0][1]) { const e = at(-2), fe = f(e); P[n] = fe < fr ? [e, fe] : [r, fr]; }
      else if (fr < P[n - 1][1]) P[n] = [r, fr];
      else { const k = at(fr < worst[1] ? -.5 : .5), fk = f(k);
        if (fk < Math.min(fr, worst[1])) P[n] = [k, fk];
        else P = P.map((p, i) => i === 0 ? p : (x => [x, f(x)])(p[0].map((x, j) => P[0][0][j] + .5 * (x - P[0][0][j])))); }
    }
    P.sort((p, q) => p[1] - q[1]); return P[0];
  }
  function garch(r) {
    if (r.length < 500) return null;
    const mu = mean(r), e = Array.from(r, x => x - mu), v = e.reduce((s, x) => s + x * x, 0) / e.length;
    let best = null;
    for (const [a, b] of [[.05, .9], [.1, .85], [.03, .95], [.15, .7]]) {          // a few starts: the surface has flat ridges
      const [x, f] = nelderMead(p => -loglik(e, v, p[0], p[1]), [a, b], [.02, .03]);
      if (!best || f < best[1]) best = [x, f];
    }
    const [a, b] = best[0], w = v * (1 - a - b);
    const sig = new Float64Array(e.length), z = new Float64Array(e.length); let s2 = v;
    for (let i = 0; i < e.length; i++) { sig[i] = Math.sqrt(s2); z[i] = e[i] / sig[i]; s2 = w + a * e[i] * e[i] + b * s2; }
    return {mu, v, a, b, w, next: s2, ll: -best[1], sig, z};
  }
  // average variance over the next T days, annualized: v + (next - v)(1 - p^T) / ((1 - p) T), p = a + b
  const term = (g, T) => { const p = g.a + g.b; return Math.sqrt((g.v + (g.next - g.v) * (1 - p ** T) / ((1 - p) * T)) * YEAR); };

  // paths of the next max(tenors) days: GARCH variance, each day's move a past standardized move drawn at random (so the stock's own
  // fat tails and skew carry over). Returns, per tenor, the paths' log returns to that day. Seeded, so a page draws the same each time.
  function rng(seed) { let x = seed >>> 0; return () => { x = (x + 0x6D2B79F5) >>> 0; let t = Math.imul(x ^ (x >>> 15), 1 | x); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }
  function simulate(g, tenors, paths = 10000, seed = 1) {
    const zm = mean(g.z), zs = sd(g.z), Z = Float64Array.from(g.z, x => (x - zm) / zs), rand = rng(seed), T = Math.max(...tenors);
    const out = Object.fromEntries(tenors.map(t => [t, new Float64Array(paths)]));
    for (let p = 0; p < paths; p++) {
      let s2 = g.next, R = 0;
      for (let t = 1; t <= T; t++) {
        const e = Math.sqrt(s2) * Z[(rand() * Z.length) | 0];
        R += e; s2 = g.w + g.a * e * e + g.b * s2;
        if (out[t]) out[t][p] = R;
      }
    }
    return out;
  }

  // the normal distribution (erfc to about 1e-7, Numerical Recipes' Chebyshev fit) and Black-Scholes with the forward at 1, no rate
  function ncdf(x) {
    const z = Math.abs(x) / Math.SQRT2, t = 1 / (1 + .5 * z);
    const erfc = t * Math.exp(-z * z - 1.26551223 + t * (1.00002368 + t * (.37409196 + t * (.09678418 + t * (-.18628806 + t * (.27886807 + t * (-1.13520398 + t * (1.48851587 + t * (-.82215223 + t * .17087277)))))))));
    return x >= 0 ? 1 - .5 * erfc : .5 * erfc;
  }
  function bs(K, t, vol, put) {
    const s = vol * Math.sqrt(t), d1 = -Math.log(K) / s + s / 2, d2 = d1 - s;
    const call = ncdf(d1) - K * ncdf(d2);
    return put ? call - 1 + K : call;
  }
  function implied(price, K, t, put) {
    const floor = Math.max(0, put ? K - 1 : 1 - K);
    if (!(price > floor + 1e-7)) return null;
    let lo = 1e-4, hi = 5;
    if (bs(K, t, hi, put) < price) return null;
    for (let i = 0; i < 80; i++) { const m = (lo + hi) / 2; if (bs(K, t, m, put) < price) lo = m; else hi = m; }
    return (lo + hi) / 2;
  }
  // implied volatility at each tenor and strike (a share of today's price) from the paths, priced as out-of-the-money options with
  // the paths rescaled so their average ends at today's price; null where too few paths reach the strike to price it
  function surface(sim, tenors = Object.keys(sim).map(Number), strikes = STRIKES, least = 30) {
    return tenors.map(T => {
      const R = sim[T], S = Float64Array.from(R, Math.exp), f = mean(S);
      for (let i = 0; i < S.length; i++) S[i] /= f;
      return {T, v: strikes.map(K => {
        const put = K < 1; let pay = 0, reach = 0;
        for (const x of S) { const q = put ? K - x : x - K; if (q > 0) { pay += q; reach++; } }
        return reach < least ? null : implied(pay / S.length, K, T / YEAR, put);
      })};
    });
  }

  const math = {returns, rolling, cone, estimators, loglik, garch, term, simulate, ncdf, bs, implied, surface, quantile, HORIZONS, STRIKES};

  // ---- the screen (browser only)
  const bars = new Map();
  function decode(j) {
    let ms = Date.parse(j.d0 + "T00:00:00Z"); const date = [];
    for (const g of j.d) { ms += g * 864e5; date.push(new Date(ms).toISOString().slice(0, 10)); }
    return {date, o: j.o, h: j.h, l: j.l, c: j.c, u: j.u};
  }
  const load = t => bars.get(t) || bars.set(t, fetch(`stock-data/ohlc/${encodeURIComponent(t)}.json`).then(r => { if (!r.ok) throw new Error(r.status); return r.json(); }).then(decode).catch(e => { bars.delete(t); throw e; })).get(t);
  const shade = (v, lo, hi) => `color-mix(in srgb, var(--s1) ${Math.round(8 + 72 * Math.max(0, Math.min(1, (v - lo) / (hi - lo || 1))))}%, var(--card))`;
  const vp = v => pct(v, 0);
  const rankWord = q => q >= .9 ? "near the top of" : q >= .7 ? "high in" : q > .3 ? "middling in" : q > .1 ? "low in" : "near the bottom of";

  // the cone: shaded bands for the past range at each horizon, a line for the median and one for now
  function coneChart(K) {
    const W = innerWidth < 560 ? 340 : 560, H = 250, L = 46, R = 14, T = 14, B = 28, n = K.length;
    const hi = Math.max(...K.map(k => Math.max(k.p[5], k.now))) * 1.08, lo = 0;
    const X = i => L + (W - L - R) * (i + .5) / n, Y = v => T + (H - T - B) * (hi - Math.min(v, hi)) / (hi - lo);
    const svg = s("svg", {viewBox: `0 0 ${W} ${H}`, role: "img", tabindex: 0, "aria-label": "Volatility cone: past range of volatility at each horizon, and now"});
    for (const v of ticks(lo, hi)) svg.append(s("line", {x1: L, x2: W - R, y1: Y(v), y2: Y(v), stroke: "var(--line)"}), s("text", {x: L - 7, y: Y(v) + 4, "text-anchor": "end"}, vp(v)));
    const band = (a, b, op) => { let d = K.map((k, i) => `${i ? "L" : "M"}${X(i).toFixed(1)} ${Y(k.p[a]).toFixed(1)}`).join(""); for (let i = n - 1; i >= 0; i--) d += `L${X(i).toFixed(1)} ${Y(K[i].p[b]).toFixed(1)}`; svg.append(s("path", {d: d + "Z", fill: `color-mix(in srgb, var(--s1) ${op}%, var(--card))`})); };
    band(1, 5, 16); band(2, 4, 34);
    const line = (vals, col, dash) => { svg.append(s("path", {d: vals.map((v, i) => `${i ? "L" : "M"}${X(i).toFixed(1)} ${Y(v).toFixed(1)}`).join(""), fill: "none", stroke: col, "stroke-width": 2, "stroke-dasharray": dash || null, "stroke-linejoin": "round"})); };
    line(K.map(k => k.p[3]), "var(--s1)", "5 4"); line(K.map(k => k.now), "var(--s2)");
    K.forEach((k, i) => { svg.append(s("circle", {cx: X(i), cy: Y(k.now), r: 4, fill: "var(--s2)", stroke: "var(--card)", "stroke-width": 2}), s("text", {x: X(i), y: H - 8, "text-anchor": "middle"}, NAMES[k.n])); });
    const hair = s("line", {y1: T, y2: H - B, stroke: "var(--muted)", visibility: "hidden"}); svg.append(hair);
    const show = (i, ev) => { const k = K[i]; hair.setAttribute("x1", X(i)); hair.setAttribute("x2", X(i)); hair.setAttribute("visibility", "visible");
      tipAt(ev, NAMES[k.n], [["Now", vp(k.now), "var(--s2)"], ["Highest", vp(k.p[6])], ["Top tenth", vp(k.p[5])], ["Middle half", `${vp(k.p[2])} to ${vp(k.p[4])}`], ["Median", vp(k.p[3]), "var(--s1)"], ["Bottom tenth", vp(k.p[1])], ["Lowest", vp(k.p[0])]]); };
    svg.addEventListener("pointermove", ev => { const b = svg.getBoundingClientRect(), x = (ev.clientX - b.left) * W / b.width; show(Math.max(0, Math.min(n - 1, Math.floor((x - L) / ((W - L - R) / n)))), ev); });
    svg.addEventListener("pointerleave", () => { hair.setAttribute("visibility", "hidden"); tipOff(); });
    const key = h("div", {class: "key"}, [["Now", "var(--s2)"], ["Median", "var(--s1)"], ["Middle half", "color-mix(in srgb, var(--s1) 34%, var(--card))"], ["Middle 80%", "color-mix(in srgb, var(--s1) 16%, var(--card))"]].map(([nm, c]) => { const i = h("i"); i.style.background = c; return h("span", {}, i, nm); }));
    return h("div", {}, key, svg);
  }

  // volatility at each horizon (rows) and each week or month (columns), as shades of one colour
  function heatmap(dates, r, every, from) {
    const rows = HORIZONS.map(n => [n, rolling(r, n)]), cols = [];
    for (let i = r.length - 1; i >= from; i -= every) cols.unshift(i);
    if (cols.length < 8) return h("p", {class: "muted small"}, "Not enough history to draw this.");
    const all = rows.flatMap(([, v]) => cols.map(i => v[i])).filter(has).sort((a, b) => a - b);
    const lo = quantile(all, .02), hi = quantile(all, .98);
    const W = innerWidth < 560 ? 340 : 1100, L = 66, R = 8, T = 6, rowH = 22, B = 24, H = T + rowH * rows.length + B, cw = (W - L - R) / cols.length;
    const svg = s("svg", {viewBox: `0 0 ${W} ${H}`, role: "img", tabindex: 0, "aria-label": "Volatility at each horizon over time"});
    rows.forEach(([n, v], j) => {
      svg.append(s("text", {x: L - 8, y: T + rowH * j + rowH / 2 + 4, "text-anchor": "end"}, NAMES[n]));
      cols.forEach((i, k) => { if (has(v[i])) svg.append(s("rect", {x: (L + k * cw).toFixed(2), y: T + rowH * j + 1, width: (cw + 1).toFixed(2), height: rowH - 2, fill: shade(v[i], lo, hi), "shape-rendering": "crispEdges"})); });
    });
    let year = null;
    cols.forEach((i, k) => { const y = dates[i + 1].slice(0, 4); if (y !== year && k > 0) { const step = cols.length > 120 && (W < 600 || every > 5) ? 4 : 1; if (+y % step === 0) svg.append(s("text", {x: L + k * cw, y: H - 7, "text-anchor": "middle"}, y)); } year = y; });
    const hair = s("rect", {y: T, height: rowH * rows.length, width: Math.max(cw, 2), fill: "none", stroke: "var(--text, var(--muted))", "stroke-width": 1, visibility: "hidden"}); svg.append(hair);
    svg.addEventListener("pointermove", ev => { const b = svg.getBoundingClientRect(), x = (ev.clientX - b.left) * W / b.width, k = Math.floor((x - L) / cw); if (k < 0 || k >= cols.length) return; const i = cols[k];
      hair.setAttribute("x", L + k * cw); hair.setAttribute("visibility", "visible");
      tipAt(ev, day(dates[i + 1]), rows.map(([n, v]) => [NAMES[n], vp(v[i])])); });
    svg.addEventListener("pointerleave", () => { hair.setAttribute("visibility", "hidden"); tipOff(); });
    const scale = h("div", {class: "key"}, h("span", {}, "Lower " + vp(lo)), h("span", {style: `display:inline-block;width:120px;height:10px;border-radius:3px;background:linear-gradient(90deg,${shade(lo, lo, hi)},${shade(hi, lo, hi)})`}), h("span", {}, vp(hi) + " higher"));
    return h("div", {}, scale, h("div", {class: "scroll"}, svg));
  }

  function draw(t, B) {
    const r = returns(B.c, B.u), K = cone(r);
    if (r.length < 60 || !K.length) return [h("p", {class: "muted"}, "Too little price history to measure volatility.")];
    const m1 = K.find(k => k.n === 21) || K[0], out = [];
    out.push(h("h2", {}, `Volatility: ${vp(m1.now)} over the past ${PAST[m1.n]}, ${rankWord(m1.rank)} its range of the past ${Math.min(10, Math.floor(r.length / YEAR)) || 1} years`));
    out.push(h("div", {class: "tiles"}, K.filter(k => [21, 63, 252].includes(k.n)).map(k => tile(vp(k.now), `over the past ${PAST[k.n]}, above ${Math.round(k.rank * 100)}% of the past`))));
    out.push(h("div", {class: "two"},
      box("Volatility cone", "Is the stock moving more or less than usual? Bands show the past 10 years' range at each horizon; orange is now.", coneChart(K)),
      box("Five ways to measure it", "Close-to-close uses only closing prices; the others also use the day's open, high and low, so they need fewer days.",
        table(["Measure", "1 month", "3 months", "1 year"], (() => {
          const E = [21, 63, 252].map(n => estimators(B, n));
          return [["Close to close", "cc"], ["Parkinson (high, low)", "park"], ["Garman-Klass (open, high, low, close)", "gk"], ["Rogers-Satchell (allows a trend)", "rs"], ["Yang-Zhang (adds overnight gaps)", "yz"]]
            .map(([nm, k]) => [h("td", {class: "l"}, nm), ...E.map(e => vp(e && e[k]))]);
        })()))));
    const hold = h("div", {});
    const years = r.length >= 5 * YEAR;
    out.push(h("div", {class: "box"}, h("h3", {}, "Volatility over time"), h("div", {class: "muted small"}, "When was the stock calm or stressed? Each column is a week (or month); darker means it moved more over that horizon."),
      years ? switcher([["5y", "5 years, weekly"], ["all", "All, monthly"]], k => heatmap(B.date, r, k === "5y" ? 5 : 21, k === "5y" ? r.length - 5 * YEAR : 252)) : heatmap(B.date, r, 5, 0)));
    out.push(hold);
    // the model surface is the slow part (a GARCH fit and 10,000 paths): drawn after the rest is on screen
    setTimeout(() => hold.replaceChildren(...surfaceBox(t, r)), 30);
    out.push(how("Volatility is the annualized standard deviation of daily price changes: 30% means a typical year's move is about 30% up or down. Prices are adjusted for splits.",
      "The surface is not from option prices. It is what options would cost if the stock kept moving the way it has: real options usually price higher volatility, because their sellers charge for the risk."));
    return out;
  }

  function surfaceBox(t, r) {
    const g = garch(r.slice(-10 * YEAR));
    if (!g) return [h("p", {class: "muted"}, "Too little history (under two years) for the volatility surface.")];
    let seed = 7; for (const ch of t) seed = (seed * 31 + ch.charCodeAt(0)) >>> 0;
    const sim = simulate(g, HORIZONS, 10000, seed), S = surface(sim, HORIZONS), at = T => S.find(x => x.T === T);
    const p = g.a + g.b, half = Math.log(.5) / Math.log(p);
    const show = [21, 63, 252], cols = [S1, S2, S3], lab = k => Math.round(k * 100) + "%";
    const all = S.flatMap(x => x.v).filter(has), lo = Math.min(...all), hi = Math.max(...all);
    return [h("h2", {}, "A volatility surface from the stock's own history"),
      h("p", {class: "muted"}, `A GARCH model of the daily moves sets the level for each expiry: shocks fade with a half-life of ${has(half) && half < 5000 ? Math.round(half) + " trading days" : "–"}, toward a long-run ${vp(Math.sqrt(g.v * YEAR))}. Options priced on 10,000 paths that replay the stock's own past moves give the shape across strikes.`),
      h("div", {class: "two"},
        box("Smile: volatility by strike", "Higher on the left means big falls have been more common than big rises. Strike as a share of today's price.",
          chart({x: STRIKES.map(lab), series: show.map((T, i) => ({name: NAMES[T], v: at(T).v, col: cols[i]})), fmt: v => pct(v, 1), w: 560, h: 240, name: "Implied volatility by strike, for three expiries"})),
        box("Forecast volatility by expiry", "Where the model expects volatility to go: above today's means it expects calmer days ahead, and the reverse.",
          chart({x: HORIZONS.map(T => NAMES[T]), series: [{name: "Model forecast", v: HORIZONS.map(T => term(g, T)), col: S1}], ref: ["Long run", Math.sqrt(g.v * YEAR)], fmt: v => pct(v, 1), w: 560, h: 240, name: "GARCH forecast of volatility by expiry"}))),
      h("div", {class: "box"}, h("h3", {}, "The whole surface"), h("div", {class: "muted small"}, "Volatility at every expiry and strike; higher and darker is more volatile. Drag (or use the arrow keys) to turn it. Gaps: too few paths reach that strike to price it."),
        switcher([["3d", "3D"], ["table", "Table"]], k => k === "3d" ? surface3d(S, lo, hi) :
          h("div", {class: "scroll heat"}, h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Expiry"), STRIKES.map(k => h("th", {}, lab(k))))),
            h("tbody", {}, S.map(x => h("tr", {}, h("td", {}, NAMES[x.T]), x.v.map((v, i) => { const e = h("td", {title: `${NAMES[x.T]}, strike ${lab(STRIKES[i])}: ${vp(v)}`}, vp(v)); if (has(v)) e.style.background = shade(v, lo, hi); return e; }))))))))];
  }

  // the surface in 3D: strike across, expiry going back, volatility up; drawn as shaded patches, farthest first, and turned by dragging
  function surface3d(S, lo, hi) {
    const W = innerWidth < 560 ? 340 : 760, H = innerWidth < 560 ? 270 : 400, nx = STRIKES.length, ny = S.length, lab = k => Math.round(k * 100) + "%";
    const base = Math.max(0, lo - (hi - lo) * .25), top = hi + (hi - lo) * .05 || hi * 1.1 || 1;
    const P = (i, j, v) => [-1 + 2 * i / (nx - 1), -1 + 2 * j / (ny - 1), -.55 + 1.1 * (v - base) / (top - base)];  // strike, expiry, volatility, each about -1 to 1
    const K = Math.min(W / 3.4, H / 2.35), cx = W / 2, cy = H * .5;
    let yaw = -.6, pitch = .5, near = null;
    const svg = s("svg", {viewBox: `0 0 ${W} ${H}`, role: "img", tabindex: 0, style: `touch-action:none;cursor:grab;display:block;margin:0 auto;width:100%;max-width:${W}px`, "aria-label": "Volatility surface in 3D: strike across, expiry going back, volatility up"});
    const view = ([x, y, z]) => { const c = Math.cos(yaw), sn = Math.sin(yaw), xr = x * c - y * sn, yr = x * sn + y * c;
      return [cx + K * xr, cy - K * (z * Math.cos(pitch) + yr * Math.sin(pitch)), yr * Math.cos(pitch) - z * Math.sin(pitch)]; };  // screen x, y and depth (larger is farther)
    const pts = S.map((x, j) => x.v.map((v, i) => has(v) ? view(P(i, j, v)) : null));
    const xy = q => q[0].toFixed(1) + " " + q[1].toFixed(1);
    function render() {
      S.forEach((x, j) => x.v.forEach((v, i) => { pts[j][i] = has(v) ? view(P(i, j, v)) : null; }));
      const out = [], floor = [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([x, y]) => view([x, y, -.55]));
      out.push(s("path", {d: "M" + floor.map(xy).join("L") + "Z", fill: "color-mix(in srgb, var(--line) 35%, var(--card))", stroke: "var(--line)"}));
      // strike labels along the front edge, expiry labels down the right side
      [0, 3, 6, 9, 12].forEach(i => { const q = view([P(i, 0, base)[0], -1.18, -.55]); out.push(s("text", {x: q[0], y: q[1] + 4, "text-anchor": "middle"}, lab(STRIKES[i]))); });
      S.forEach((x, j) => { if (j % (W < 600 ? 2 : 1)) return; const q = view([1.12, P(0, j, base)[1], -.55]); out.push(s("text", {x: q[0], y: q[1] + 4, "text-anchor": q[0] > cx ? "start" : "end"}, NAMES[x.T])); });
      // patches, farthest first
      const faces = [];
      for (let j = 0; j < ny - 1; j++) for (let i = 0; i < nx - 1; i++) {
        const q = [pts[j][i], pts[j][i + 1], pts[j + 1][i + 1], pts[j + 1][i]]; if (q.some(z => !z)) continue;
        const v = (S[j].v[i] + S[j].v[i + 1] + S[j + 1].v[i + 1] + S[j + 1].v[i]) / 4;
        faces.push([q.reduce((a, z) => a + z[2], 0) / 4, q, v]);
      }
      faces.sort((a, b) => b[0] - a[0]);
      for (const [, q, v] of faces) out.push(s("path", {d: "M" + q.map(xy).join("L") + "Z", fill: shade(v, lo, hi), stroke: "var(--card)", "stroke-width": .8, "stroke-linejoin": "round"}));
      // the volatility scale on the floor's leftmost corner, drawn last so the surface never hides it
      const left = floor.reduce((a, q, k) => q[0] < floor[a][0] ? k : a, 0), [fx, fy] = [[-1, -1], [1, -1], [1, 1], [-1, 1]][left];
      const a0 = view([fx, fy, -.55]), a1 = view([fx, fy, .55]); out.push(s("line", {x1: a0[0], y1: a0[1], x2: a1[0], y2: a1[1], stroke: "var(--muted)"}));
      for (const v of ticks(base, top, 4)) { if (v < base || v > top) continue; const a = view([fx, fy, P(0, 0, v)[2]]);
        out.push(s("line", {x1: a[0] - 4, x2: a[0] + 4, y1: a[1], y2: a[1], stroke: "var(--muted)"}), s("text", {x: a[0] - 8, y: a[1] + 4, "text-anchor": "end"}, vp(v))); }
      if (near) { const [j, i] = near, q = pts[j][i]; if (q) out.push(s("circle", {cx: q[0], cy: q[1], r: 5, fill: "var(--s2)", stroke: "var(--card)", "stroke-width": 2})); }
      svg.replaceChildren(...out);
    }
    // hover: the nearest point on the surface; drag: turn it
    let drag = null;
    svg.addEventListener("pointerdown", ev => { drag = [ev.clientX, ev.clientY, yaw, pitch]; svg.setPointerCapture(ev.pointerId); svg.style.cursor = "grabbing"; tipOff(); });
    svg.addEventListener("pointerup", ev => { drag = null; svg.style.cursor = "grab"; });
    svg.addEventListener("pointermove", ev => {
      if (drag) { yaw = drag[2] + (ev.clientX - drag[0]) / 150; pitch = Math.max(.05, Math.min(1.45, drag[3] + (ev.clientY - drag[1]) / 150)); near = null; render(); return; }
      const b = svg.getBoundingClientRect(), mx = (ev.clientX - b.left) * W / b.width, my = (ev.clientY - b.top) * H / b.height;
      let best = null, bd = 18 * 18;
      pts.forEach((row, j) => row.forEach((q, i) => { if (!q) return; const d = (q[0] - mx) ** 2 + (q[1] - my) ** 2 - q[2] * 20; if (d < bd) { bd = d; best = [j, i]; } }));  // a nearer point wins a close call
      if (String(best) !== String(near)) { near = best; render(); }
      if (best) { const [j, i] = best; tipAt(ev, `${NAMES[S[j].T]} expiry, strike ${lab(STRIKES[i])}`, [["volatility", vp(S[j].v[i]), "var(--s2)"]]); } else tipOff();
    });
    svg.addEventListener("pointerleave", () => { if (drag) return; near = null; render(); tipOff(); });
    svg.addEventListener("keydown", ev => { const d = {ArrowLeft: [-.15, 0], ArrowRight: [.15, 0], ArrowUp: [0, -.1], ArrowDown: [0, .1]}[ev.key]; if (!d) return;
      ev.preventDefault(); yaw += d[0]; pitch = Math.max(.05, Math.min(1.45, pitch + d[1])); render(); });
    render();
    const scale = h("div", {class: "key"}, h("span", {}, "Lower " + vp(lo)), h("span", {style: `display:inline-block;width:120px;height:10px;border-radius:3px;background:linear-gradient(90deg,${shade(lo, lo, hi)},${shade(hi, lo, hi)})`}), h("span", {}, vp(hi) + " higher"), h("span", {class: "muted"}, "Across: strike, as a share of today's price. Going back: expiry. Up: volatility."));
    return h("div", {}, scale, svg);
  }

  // the screen: a holder now, filled once the bars are in
  function section(c) {
    const hold = h("div", {}, h("h2", {}, "Volatility"), h("p", {class: "muted"}, "Working it out from the daily prices…"));
    load(c.t).then(B => hold.replaceChildren(...draw(c.t, B)), () => hold.replaceChildren(h("h2", {}, "Volatility"), h("p", {class: "muted"}, "No daily prices for this company.")));
    return hold;
  }
  return {section, math};
})();
if (typeof module !== "undefined") module.exports = VOL.math;
