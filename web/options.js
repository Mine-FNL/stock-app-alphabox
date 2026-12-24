// The Options screen on a company's Research page: triple/quadruple witching dates, option pricing with a smile, leveraged
// liquidation levels, expiring positions and crypto perpetual liquidations. Worked out in the browser from the daily bars and
// the price files already served, plus optional real option quotes and perpetual data bundled by scripts/build_options.py.
//   model     the option smile and liquidation chances come from the stock's own history (GARCH(1,1) + filtered historical
//             simulation, the same sums as web/vol.js); clearly labelled as a model, not market prices
//   market    real option quotes: bid, ask, last, volume, open interest, implied volatility; open interest and gamma by strike
//   witching  the third Friday of March, June, September and December (moved to Thursday when the Friday is a market holiday):
//             stock options, index options and index futures expire together (triple), and single-stock futures too (quadruple)
// The sums are OPTIONS.math, checked against numpy and scipy in tests/test_options_math.py.
"use strict";
const OPTIONS = (() => {
  const VM = typeof VOL !== "undefined" ? VOL.math : (typeof require !== "undefined" ? require("./vol.js") : null);
  const DAY = 864e5, YEAR = 252, LN2 = Math.log(2), RATE0 = .04;

  // ---- dates: US market holidays, expiry days, triple/quadruple witching
  function isoOf(d) { return d.toISOString().slice(0, 10); }
  function parseISO(s) { const [y, m, d] = String(s).slice(0, 10).split("-").map(Number); return new Date(Date.UTC(y, m - 1, d)); }
  function addDays(s, n) { return new Date(parseISO(s).getTime() + n * DAY); }
  function daysBetween(a, b) { return Math.round((parseISO(b) - parseISO(a)) / DAY); }
  function nthWeekday(y, m, n, wd) {      // wd: 0 Sunday, 5 Friday; m 1-12
    const first = new Date(Date.UTC(y, m - 1, 1)), w = first.getUTCDay();
    return new Date(Date.UTC(y, m - 1, 1 + ((wd - w + 7) % 7) + 7 * (n - 1)));
  }
  function lastWeekday(y, m, wd) {
    const last = new Date(Date.UTC(y, m, 0)), w = last.getUTCDay();
    return new Date(Date.UTC(y, m - 1, last.getUTCDate() - ((w - wd + 7) % 7)));
  }
  function easter(y) {                    // anonymous Gregorian computus, UTC date
    const a = y % 19, b = Math.floor(y / 100), c = y % 100, d = Math.floor(b / 4), e = b % 4, f = Math.floor((b + 8) / 25);
    const g = Math.floor((b - f + 1) / 3), h = (19 * a + b - d - g + 15) % 30, i = Math.floor(c / 4), k = c % 4;
    const l = (32 + 2 * e + 2 * i - h - k) % 7, m = Math.floor((a + 11 * h + 22 * l) / 451), mo = Math.floor((h + l - 7 * m + 114) / 31);
    return new Date(Date.UTC(y, mo - 1, ((h + l - 7 * m + 114) % 31) + 1));
  }
  function observe(d, sat = true) {       // NYSE: Saturday -> Friday before, Sunday -> Monday after
    const w = d.getUTCDay();
    if (w === 6) return sat ? new Date(d.getTime() - DAY) : null;
    if (w === 0) return new Date(d.getTime() + DAY);
    return d;
  }
  const HOL = new Map();
  function holidays(y) {
    if (HOL.has(y)) return HOL.get(y);
    const s = new Set();
    const add = d => d && s.add(d.toISOString().slice(0, 10));
    const jan = new Date(Date.UTC(y, 0, 1));
    if (jan.getUTCDay() === 0) add(new Date(Date.UTC(y, 0, 2)));
    else if (jan.getUTCDay() !== 6) add(jan);          // a Saturday New Year's Day is not taken on the Friday before
    add(nthWeekday(y, 1, 3, 1));                        // Martin Luther King Jr. Day
    add(nthWeekday(y, 2, 3, 1));                        // Washington's Birthday
    add(new Date(easter(y).getTime() - 2 * DAY));       // Good Friday
    add(lastWeekday(y, 5, 1));                          // Memorial Day
    add(observe(new Date(Date.UTC(y, 5, 19))));         // Juneteenth
    add(observe(new Date(Date.UTC(y, 6, 4))));          // Independence Day
    add(nthWeekday(y, 9, 1, 1));                        // Labor Day
    add(nthWeekday(y, 11, 4, 4));                       // Thanksgiving
    add(observe(new Date(Date.UTC(y, 11, 25))));        // Christmas
    // a Saturday New Year's Day is still a Friday holiday for weekly options expiring the day before? the exchange is open, so no
    HOL.set(y, s);
    return s;
  }
  function isHoliday(d) { return holidays(d.getUTCFullYear()).has(isoOf(d)); }
  function settle(d) {                    // Friday holiday: expiry moves to the business day before
    while (d.getUTCDay() === 0 || d.getUTCDay() === 6 || isHoliday(d)) d = new Date(d.getTime() - DAY);
    return d;
  }
  function thirdFriday(y, m) { return nthWeekday(y, m, 3, 5); }
  function expiryFor(y, m) { return settle(thirdFriday(y, m)); }       // the monthly expiry, Thursday if the Friday is closed
  const WITCH_MONTHS = new Set([3, 6, 9, 12]);
  function kindOf(iso) {
    const d = parseISO(iso), ef = expiryFor(d.getUTCFullYear(), d.getUTCMonth() + 1);
    if (isoOf(ef) === iso) {
      if (WITCH_MONTHS.has(d.getUTCMonth() + 1)) return "witching";
      return d.getUTCMonth() + 1 === 1 ? "leaps" : "monthly";
    }
    return "weekly";
  }
  function kindName(k) { return k === "witching" ? "Quadruple witching" : k === "leaps" ? "January LEAPS" : k === "monthly" ? "Monthly" : "Weekly"; }
  // every expiry event over the next `months` months: weekly Fridays (holiday-adjusted), monthly third Fridays and witching dates
  function schedule(fromISO, months = 12) {
    const from = parseISO(fromISO), out = new Map();
    const startMonth = from.getUTCMonth() + 1, startYear = from.getUTCFullYear();
    for (let i = 0; i < months + 1; i++) {
      const y = startYear + Math.floor((startMonth - 1 + i) / 12), m = ((startMonth - 1 + i) % 12) + 1;
      const e = isoOf(expiryFor(y, m)); if (e >= fromISO) out.set(e, WITCH_MONTHS.has(m) ? "witching" : m === 1 ? "leaps" : "monthly");
    }
    // weekly options: every Friday, moved to the day before when the Friday is a holiday
    let d = new Date(from.getTime());
    d = new Date(d.getTime() + ((5 - d.getUTCDay() + 7) % 7) * DAY);
    const end = new Date(Date.UTC(startYear, startMonth - 1 + months, from.getUTCDate()));
    for (; d <= end; d = new Date(d.getTime() + 7 * DAY)) {
      const e = isoOf(settle(d));
      if (e >= fromISO && !out.has(e)) out.set(e, "weekly");
    }
    return [...out.entries()].map(([d, kind]) => ({d, kind})).sort((a, b) => a.d < b.d ? -1 : 1);
  }
  // the expiry dates a model screen prices: the next few weeklies, monthlies six months out, witching within 13 months, and the farthest dated expiry within 13 months
  function modelExpiries(fromISO, months = 13) {
    const all = schedule(fromISO, months).filter(e => e.d > fromISO && daysBetween(fromISO, e.d) >= 1);
    const keep = new Set();
    all.slice(0, 3).forEach(e => keep.add(e.d));
    for (let i = 0; i < 6; i++) {
      const t = parseISO(fromISO); t.setUTCMonth(t.getUTCMonth() + i);
      const key = `${t.getUTCFullYear()}-${String(t.getUTCMonth() + 1).padStart(2, "0")}`;
      const hit = all.find(e => e.kind !== "weekly" && e.d.startsWith(key)); if (hit) keep.add(hit.d);
    }
    all.filter(e => e.kind === "witching").forEach(e => keep.add(e.d));
    const dated = all.filter(e => e.kind !== "weekly");
    if (dated.length) keep.add(dated[dated.length - 1].d);
    return [...keep].sort().slice(0, 12).map(d => ({d, kind: kindOf(d)}));
  }

  // ---- Black-Scholes with continuous dividend yield q and rate r; European, one share
  function ncdf(x) {
    const z = Math.abs(x) / Math.SQRT2, t = 1 / (1 + .5 * z);
    const erfc = t * Math.exp(-z * z - 1.26551223 + t * (1.00002368 + t * (.37409196 + t * (.09678418 + t * (-.18628806 + t * (.27886807 + t * (-1.13520398 + t * (1.48851587 + t * (-.82215223 + t * .17087277)))))))));
    return x >= 0 ? 1 - .5 * erfc : .5 * erfc;
  }
  const npdf = x => Math.exp(-.5 * x * x) / Math.sqrt(2 * Math.PI);
  function bs(S, K, T, r, q, vol, put) {
    if (!(S > 0) || !(K > 0)) return null;
    if (!(T > 0) || !(vol > 0)) {
      const d = Math.max(0, put ? K - S : S - K);
      return d;
    }
    const s = vol * Math.sqrt(T), d1 = (Math.log(S / K) + (r - q + .5 * vol * vol) * T) / s, d2 = d1 - s;
    const df = Math.exp(-r * T), qf = Math.exp(-q * T);
    return put ? K * df * ncdf(-d2) - S * qf * ncdf(-d1) : S * qf * ncdf(d1) - K * df * ncdf(d2);
  }
  function greeks(S, K, T, r, q, vol, put) {
    if (!(S > 0) || !(K > 0) || !(T > 0) || !(vol > 0)) return null;
    const s = vol * Math.sqrt(T), d1 = (Math.log(S / K) + (r - q + .5 * vol * vol) * T) / s, d2 = d1 - s;
    const qf = Math.exp(-q * T), df = Math.exp(-r * T), nd1 = ncdf(d1), nd2 = ncdf(d2), pdf = npdf(d1);
    const delta = put ? qf * (nd1 - 1) : qf * nd1;
    const gamma = qf * pdf / (S * s);
    const vega = S * qf * pdf * Math.sqrt(T);
    const theta = -(S * qf * pdf * s) / (2 * T) + (put ? r * K * df * ncdf(-d2) - q * S * qf * ncdf(-d1) : -r * K * df * nd2 + q * S * qf * nd1);
    const rho = put ? -K * T * df * ncdf(-d2) : K * T * df * nd2;
    const price = put ? K * df * ncdf(-d2) - S * qf * ncdf(-d1) : S * qf * nd1 - K * df * nd2;
    const intrinsic = Math.max(0, put ? K - S : S - K);
    return {price, delta, gamma, vega, theta, rho, intrinsic, time: Math.max(0, price - intrinsic), d1, d2};
  }
  function implied(price, S, K, T, r, q, put) {
    if (!(price > 0) || !(S > 0) || !(K > 0) || !(T > 0)) return null;
    const df = Math.exp(-r * T), qf = Math.exp(-q * T), floor = Math.max(0, put ? K * df - S * qf : S * qf - K * df);
    if (!(price > floor + 1e-8)) return null;
    let lo = 1e-4, hi = 5;
    if (bs(S, K, T, r, q, hi, put) < price) return null;
    for (let i = 0; i < 80; i++) { const m = (lo + hi) / 2; if (bs(S, K, T, r, q, m, put) < price) lo = m; else hi = m; }
    return (lo + hi) / 2;
  }

  // ---- simulated paths: FHS from GARCH (from vol.js) and flat-vol GBM from market implied volatility
  function rng(seed) { let x = seed >>> 0; return () => { x = (x + 0x6D2B79F5) >>> 0; let t = Math.imul(x ^ (x >>> 15), 1 | x); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }
  const mean = a => { let s = 0; for (const x of a) s += x; return s / a.length; };
  function sd(a) { const m = mean(a); let s = 0; for (const x of a) s += (x - m) ** 2; return Math.sqrt(s / Math.max(1, a.length - 1)); }
  const seedOf = s => { let x = 7; for (const ch of String(s)) x = (Math.imul(x, 31) + ch.charCodeAt(0)) >>> 0; return x || 1; };
  // maxT trading steps; records log return, running low and running high at each horizon in `horizons` (trading days)
  function fhsPaths(g, horizons, paths = 4000, seed = 1) {
    const hs = [...new Set(horizons.map(t => Math.max(1, Math.round(t))))].sort((a, b) => a - b), maxT = hs[hs.length - 1];
    const at = new Map(hs.map((t, i) => [t, i]));
    const out = hs.map(() => ({term: new Float64Array(paths), low: new Float64Array(paths), high: new Float64Array(paths)}));
    const zm = mean(g.z), zs = sd(g.z), Z = Float64Array.from(g.z, x => (x - zm) / zs), rand = rng(seed);
    for (let p = 0; p < paths; p++) {
      let s2 = g.next, R = 0, lo = 0, hi = 0;
      for (let t = 1; t <= maxT; t++) {
        const e = Math.sqrt(s2) * Z[(rand() * Z.length) | 0];
        R += e; if (R < lo) lo = R; if (R > hi) hi = R;
        s2 = g.w + g.a * e * e + g.b * s2;
        const j = at.get(t); if (j !== undefined) { out[j].term[p] = R; out[j].low[p] = lo; out[j].high[p] = hi; }
      }
    }
    return hs.map((t, i) => ({T: t, ...out[i]}));
  }
  // paths from today's spot and a flat annual volatility: horizons in calendar days (converted to trading days)
  function gbmPaths(vol, horizonsDays, r = 0, q = 0, paths = 4000, seed = 1) {
    const hs = [...new Set(horizonsDays.map(d => Math.max(1, Math.round(d * YEAR / 365))))].sort((a, b) => a - b), maxT = hs[hs.length - 1];
    const at = new Map(hs.map((t, i) => [t, i]));
    const out = hs.map(() => ({term: new Float64Array(paths), low: new Float64Array(paths), high: new Float64Array(paths)}));
    const rand = rng(seed), dt = 1 / YEAR, drift = (r - q - .5 * vol * vol) * dt, s = vol * Math.sqrt(dt);
    for (let p = 0; p < paths; p++) {
      let R = 0, lo = 0, hi = 0;
      for (let t = 1; t <= maxT; t++) {
        const u1 = Math.max(rand(), 1e-12), u2 = rand(), z = Math.sqrt(-2 * Math.log(u1)) * Math.cos(2 * Math.PI * u2);
        R += drift + s * z; if (R < lo) lo = R; if (R > hi) hi = R;
        const j = at.get(t); if (j !== undefined) { out[j].term[p] = R; out[j].low[p] = lo; out[j].high[p] = hi; }
      }
    }
    return hs.map((t, i) => ({T: t, ...out[i]}));
  }
  function quantileSorted(s, p) { const i = (s.length - 1) * p, lo = Math.floor(i), hi = Math.ceil(i); return s[lo] + (s[hi] - s[lo]) * (i - lo); }
  function quantiles(a, ps) { const s = Float64Array.from(a).sort(); return ps.map(p => quantileSorted(s, p)); }
  function frac(a, f) { let n = 0; for (let i = 0; i < a.length; i++) if (f(a[i])) n++; return n / a.length; }
  // model volatility surface: per expiry, call/put prices (of spot) and implied vols on a relative-strike grid
  const KREL = [.7, .725, .75, .775, .8, .825, .85, .875, .9, .925, .95, .975, 1, 1.025, 1.05, 1.075, 1.1, 1.125, 1.15, 1.175, 1.2, 1.225, 1.25, 1.275, 1.3];
  function surfaceAt(pd, T, strikes = KREL, least = 30) {
    const n = pd.term.length, S = Float64Array.from(pd.term, Math.exp), m = mean(S);
    for (let i = 0; i < n; i++) S[i] /= m;
    const call = [], put = [], iv = [];
    for (const K of strikes) {
      const isPut = K < 1; let pay = 0, reach = 0;
      for (let i = 0; i < n; i++) { const q = isPut ? K - S[i] : S[i] - K; if (q > 0) { pay += q; reach++; } }
      if (reach < least) { call.push(null); put.push(null); iv.push(null); continue; }
      const p = pay / n, other = isPut ? p + 1 - K : p + K - 1;
      const c = isPut ? other : p, pu = isPut ? p : other;
      call.push(c); put.push(pu);
      iv.push(implied(p, 1, K, T, 0, 0, isPut));
    }
    return {strikes, call, put, iv};
  }
  function buildModel(B, fromISO, ticker) {
    const r = VM.returns(B.c, B.u), g = VM.garch(r.slice(-10 * YEAR));
    if (!g) return null;
    const exps = modelExpiries(fromISO).map(e => ({...e, days: daysBetween(fromISO, e.d)})).filter(e => e.days >= 1);
    const tenors = [...new Set(exps.map(e => Math.max(1, Math.round(e.days * YEAR / 365))))];
    const sim = new Map();
    if (tenors.length) {
      const got = fhsPaths(g, tenors, 4000, seedOf(ticker + "|model"));
      tenors.forEach((t, i) => sim.set(t, got[i]));
    }
    for (const e of exps) {
      const Tt = Math.max(1, Math.round(e.days * YEAR / 365)), pd = sim.get(Tt);
      e.Tt = Tt; e.T = Tt / YEAR;
      e.surface = surfaceAt(pd, e.T);
    }
    return {g, r, exps, sim, spot: null};
  }
  function interpIV(surface, krel) {
    const xs = surface.strikes, ys = surface.iv;
    let prev = null, next = null;
    for (let i = 0; i < xs.length; i++) {
      if (ys[i] == null || !(ys[i] > 0)) continue;
      if (xs[i] <= krel) prev = i;
      if (xs[i] >= krel && next === null) next = i;
    }
    const pick = prev === null ? next : next === null ? prev : prev;
    if (pick === null) return null;
    if (prev !== null && next !== null && prev !== next) { const w = (krel - xs[prev]) / (xs[next] - xs[prev]); return ys[prev] + w * (ys[next] - ys[prev]); }
    return ys[pick];
  }
  function modelQuote(model, exp, spot, k, put, r = RATE0, q = 0) {
    if (!model || !exp || !exp.surface) return null;
    const iv = interpIV(exp.surface, k / spot);
    if (!(iv > 0)) return null;
    return {price: bs(spot, k, exp.T, r, q, iv, put), iv, T: exp.T};
  }
  function marketMid(r) { const bid = r[1], ask = r[2]; return bid > 0 && ask > 0 ? (bid + ask) / 2 : null; }
  function marketPrice(r) { const m = marketMid(r); return m != null ? m : (r[3] > 0 ? r[3] : null); }
  // implied vol from the bid/ask midpoint, or from the last trade when no live two-sided quote is stored (outside market hours)
  function rowIV(r, spot, T, r_, q_, put) {
    if (!(T > 0)) return null;
    const px = marketPrice(r);
    if (px > 0) { const iv = implied(px, spot, r[0], T, r_, q_, put); if (iv > .01 && iv < 5) return iv; }
    if (r[6] > .01 && r[6] < 5 && (r[1] > 0 || r[3] > 0 || r[5] > 0)) return r[6];
    return null;
  }
  // OTM implied vols for one expiry: puts below the spot, calls above it (the usual way a smile is drawn)
  function marketSmile(ex, spot, T, r = RATE0, q = 0, maxPts = 45) {
    const out = [];
    for (const put of [true, false]) {
      for (const row of (put ? ex.p : ex.c)) {
        const k = row[0], rel = k / spot;
        if (rel < .65 || rel > 1.4) continue;
        if (put ? k >= spot : k < spot) continue;
        if (!(row[3] > 0 || (row[1] > 0 && row[2] > 0))) continue;
        const iv = rowIV(row, spot, T, r, q, put);
        if (iv != null && iv > .05 && iv < 2.5) out.push({k, iv, oi: row[5], put, row});
      }
    }
    out.sort((a, b) => a.k - b.k);
    return out.length > maxPts ? out.filter((_, i) => i % Math.ceil(out.length / maxPts) === 0) : out;
  }
  function atmIV(marketEx, spot, T, r = RATE0, q = 0) {
    if (!marketEx || !(T > 0)) return null;
    let best = null, bestD = Infinity;
    const strikes = new Map();
    for (const put of [true, false]) for (const row of (put ? marketEx.p : marketEx.c)) {
      const k = row[0], d = Math.abs(k - spot);
      if (d > spot * .08) continue;
      const e = strikes.get(k) || {k, d};
      const iv = rowIV(row, spot, T, r, q, put);
      if (iv != null) { e.s = (e.s || 0) + iv; e.n = (e.n || 0) + 1; }
      strikes.set(k, e);
    }
    for (const e of strikes.values()) if (e.n && e.d < bestD) { bestD = e.d; best = e.s / e.n; }
    return best;
  }
  function weightedATM(smile, spot) {
    if (!smile || !smile.length) return null;
    const near = smile.slice().sort((a, b) => Math.abs(a.k - spot) - Math.abs(b.k - spot))[0];
    return near ? near.iv : null;
  }

  // ---- liquidation maths
  function liqPrice(side, entry, lev, mm) {
    if (!(entry > 0) || !(lev > 1) || !(mm >= 0 && mm < 1)) return {price: null, move: null, room: false};
    if (lev * mm >= 1 - 1e-12) return {price: null, move: null, room: false};
    const ratio = side === "short" ? (1 + 1 / lev) / (1 + mm) : (lev - 1) / (lev * (1 - mm));
    return {price: entry * ratio, move: ratio - 1, room: true};
  }
  const touchBelow = (pd, spot, level) => pd.low ? frac(pd.low, x => spot * Math.exp(x) <= level) : null;
  const touchAbove = (pd, spot, level) => pd.high ? frac(pd.high, x => spot * Math.exp(x) >= level) : null;
  const endBelow = (pd, spot, level) => frac(pd.term, x => spot * Math.exp(x) < level);
  const endAbove = (pd, spot, level) => frac(pd.term, x => spot * Math.exp(x) > level);

  // ---- option chains: open interest, max pain and gamma by strike (real quotes only)
  function strikeBook(ex, spot) {
    const m = new Map();
    const cell = k => { if (!m.has(k)) m.set(k, {k, cOi: 0, pOi: 0, cVol: 0, pVol: 0, c: null, p: null}); return m.get(k); };
    for (const r of ex.c) { const e = cell(r[0]); e.cOi += r[5]; e.cVol += r[4]; e.c = r; }
    for (const r of ex.p) { const e = cell(r[0]); e.pOi += r[5]; e.pVol += r[4]; e.p = r; }
    return [...m.values()].filter(x => !spot || (x.k >= spot * .55 && x.k <= spot * 1.55)).sort((a, b) => a.k - b.k);
  }
  function maxPain(ex) {
    const book = strikeBook(ex, null).filter(x => x.cOi + x.pOi > 0);
    if (!book.length) return null;
    const ks = book.map(x => x.k);
    let best = null;
    for (const cand of ks) {
      let pain = 0;
      for (const b of book) {
        const c = b.c || [b.k, 0, 0, 0, 0, 0, 0], p = b.p || [b.k, 0, 0, 0, 0, 0, 0];
        pain += b.cOi * Math.max(cand - b.k, 0) + b.pOi * Math.max(b.k - cand, 0);
      }
      if (!best || pain < best.pain) best = {k: cand, pain};
    }
    return best;
  }
  function gammaBook(ex, spot, T, r, q) {
    if (!(T > 0)) return [];
    const book = strikeBook(ex, spot);
    const out = [];
    for (const b of book) {
      const cIV = b.c ? rowIV(b.c, spot, T, r, q, false) : null;
      const pIV = b.p ? rowIV(b.p, spot, T, r, q, true) : null;
      const cg = cIV ? (greeks(spot, b.k, T, r, q, cIV, false) || {gamma: 0}).gamma : 0;
      const pg = pIV ? (greeks(spot, b.k, T, r, q, pIV, true) || {gamma: 0}).gamma : 0;
      const cEx = cg * b.cOi * 100 * spot * spot * .01, pEx = pg * b.pOi * 100 * spot * spot * .01;
      if (b.cOi + b.pOi > 0) out.push({k: b.k, cOi: b.cOi, pOi: b.pOi, cEx, pEx, cVol: b.cVol, pVol: b.pVol});
    }
    return out;
  }

  // ---- witching days in this stock's own history
  function witchingHistory(dates, closes, volumes) {
    const wv = [], av = [], wm = [], am = [];
    const end = dates[dates.length - 1], keepFrom = end.slice(0, 4) - 10;
    for (let i = 1; i < closes.length; i++) {
      if (!(closes[i] > 0 && closes[i - 1] > 0)) continue;
      const r = Math.abs(closes[i] / closes[i - 1] - 1), vol = volumes && volumes[i];
      const witch = dates[i].slice(0, 4) >= keepFrom && kindOf(dates[i]) === "witching";
      if (witch) { wm.push(r); if (vol > 0) wv.push(vol); }
      if (dates[i].slice(0, 4) >= keepFrom) { am.push(r); if (vol > 0) av.push(vol); }
    }
    const med = a => { if (!a.length) return null; const s = a.slice().sort((x, y) => x - y); return s[s.length >> 1]; };
    const mw = med(wm), ma = med(am), mvw = med(wv), mva = med(av);
    return {n: wm.length, move: mw, otherMove: ma, vol: mvw && mva ? mvw / mva : null, moveRatio: mw && ma ? mw / ma : null};
  }

  const math = {bs, greeks, implied, ncdf, nthWeekday, expiryFor, kindOf, kindName, schedule, modelExpiries, daysBetween, parseISO, isoOf,
    fhsPaths, gbmPaths, quantiles, surfaceAt, buildModel, interpIV, modelQuote, marketSmile, marketMid, marketPrice, rowIV, atmIV,
    weightedATM, liqPrice, touchBelow, touchAbove, endBelow, endAbove, strikeBook, maxPain, gammaBook, witchingHistory, KREL, RATE0};

  // ---- the screen (browser only)
  const barCache = new Map(), quoteCache = new Map(), todayISO = () => new Date().toISOString().slice(0, 10);
  function decodeBars(j) {
    let ms = Date.parse(j.d0 + "T00:00:00Z"); const date = [];
    for (const g of j.d) { ms += g * DAY; date.push(new Date(ms).toISOString().slice(0, 10)); }
    return {date, o: j.o, h: j.h, l: j.l, c: j.c, u: j.u, v: j.v};
  }
  const loadBars = t => barCache.get(t) || barCache.set(t, fetch(`stock-data/ohlc/${encodeURIComponent(t)}.json`).then(r => { if (!r.ok) throw new Error(r.status); return r.json(); }).then(decodeBars).catch(e => { barCache.delete(t); throw e; })).get(t);
  const loadQuotes = t => {
    const k = (String(t)[0] || "0").toUpperCase();
    if (!quoteCache.has(k)) quoteCache.set(k, fetch(`stock-data/options/${encodeURIComponent(k)}.json`).then(r => r.ok ? r.json() : {}).catch(() => ({})));
    return quoteCache.get(k).then(o => o && o[t] ? o[t] : null);
  };
  const pxF = (v, d) => has(v) ? "$" + num(v, d ?? (Math.abs(v) < 1 ? 3 : 2)) : "–";
  const dateL = iso => day(iso);
  const dateS = iso => MON[+iso.slice(5, 7) - 1] + " " + (+iso.slice(8, 10));
  const witchingOf = iso => WITCH_MONTHS.has(+iso.slice(5, 7));
  function badge(kind, text) { return h("span", {class: "obadge " + kind}, text || kindName(kind)); }
  const chanceF = v => !has(v) ? "–" : v > 0 && v < .005 ? "<1%" : pct(v, 0);
  const rangeOf = (arr, key) => { let lo = Infinity, hi = -Infinity; for (const x of arr) { const v = key(x); if (v < lo) lo = v; if (v > hi) hi = v; } return [lo, hi]; };
  const closestIndex = (arr, x) => { let at = 0; for (let i = 1; i < arr.length; i++) if (Math.abs(arr[i] - x) < Math.abs(arr[at] - x)) at = i; return at; };

  function expiryTimeline(events, fromISO) {
    const W = innerWidth < 560 ? 340 : 1060, H = 138, L = 14, R = 14, T = 32, B = 22, endISO = addDays(fromISO, 365).toISOString().slice(0, 10);
    const X = iso => L + (W - L - R) * Math.max(0, Math.min(1, daysBetween(fromISO, iso) / 365)), y0 = H - B;
    const svg = s("svg", {viewBox: `0 0 ${W} ${H}`, role: "img", tabindex: 0, "aria-label": "Option expiries over the next 12 months; triple and quadruple witching dates in orange"});
    let y = +fromISO.slice(0, 4), m = +fromISO.slice(5, 7); const monthTicks = [];
    for (let i = 0; i <= 12; i++) { const d = `${y}-${String(m).padStart(2, "0")}-01`; if (d >= fromISO && d <= endISO) monthTicks.push(d); m++; if (m > 12) { m = 1; y++; } }
    const skip = W < 500 ? 2 : 1;
    monthTicks.forEach((d, i) => {
      const x = X(d);
      svg.append(s("line", {x1: x, x2: x, y1: T, y2: y0, stroke: "var(--line)"}));
      if (i % skip === 0) svg.append(s("text", {x: x + 3, y: H - 7}, MON[+d.slice(5, 7) - 1] + (d.slice(5, 7) === "01" ? " " + d.slice(2, 4) : "")));
    });
    svg.append(s("line", {x1: L, x2: W - R, y1: y0, y2: y0, stroke: "var(--muted)"}));
    const inYear = events.filter(e => e.d >= fromISO && e.d <= endISO);
    const col = {witching: "var(--s2)", monthly: "var(--s1)", leaps: "var(--s3)", weekly: "var(--dim)"};
    for (const e of inYear) {
      const x = X(e.d), c = col[e.kind];
      if (e.kind === "weekly") svg.append(s("circle", {cx: x, cy: y0 - 4, r: 1.6, fill: c}));
      else {
        const top = e.kind === "witching" ? T - 2 : y0 - 20;
        svg.append(s("line", {x1: x, x2: x, y1: top, y2: y0 - 3, stroke: c, "stroke-width": e.kind === "witching" ? 2 : 1.4}));
        svg.append(s("circle", {cx: x, cy: y0 - 3, r: e.kind === "witching" ? 4.2 : e.kind === "monthly" ? 3.1 : 2.8, fill: c, stroke: "var(--card)", "stroke-width": 1.2}));
        if (e.kind === "witching") svg.append(s("text", {x, y: 14, "text-anchor": "middle", style: `fill:${c};font-weight:600`}, dateS(e.d)));
      }
    }
    const hair = s("line", {y1: T, y2: y0, stroke: "var(--fg)", visibility: "hidden"}); svg.append(hair);
    const pick = ev => { const b = svg.getBoundingClientRect(), x = (ev.clientX - b.left) * W / b.width; let best = null, bd = 16;
      for (const e of inYear) { const d = Math.abs(X(e.d) - x); if (d < bd) { bd = d; best = e; } } return best; };
    svg.addEventListener("pointermove", ev => { const e = pick(ev); if (!e) { hair.setAttribute("visibility", "hidden"); tipOff(); return; }
      hair.setAttribute("x1", X(e.d)); hair.setAttribute("x2", X(e.d)); hair.setAttribute("visibility", "visible");
      tipAt(ev, dateL(e.d), [["Type", kindName(e.kind), col[e.kind]], ["Days away", String(daysBetween(fromISO, e.d))]]); });
    svg.addEventListener("pointerleave", () => { hair.setAttribute("visibility", "hidden"); tipOff(); });
    const key = h("div", {class: "key"}, [["Quadruple witching (Mar, Jun, Sep, Dec)", col.witching], ["Monthly expiry", col.monthly], ["January LEAPS", col.leaps], ["Weekly", col.weekly]].map(([n, c]) => { const i = h("i"); i.style.background = c; return h("span", {}, i, n); }));
    return h("div", {}, key, svg);
  }

  function payoffChart(o) {
    const W = innerWidth < 560 ? 340 : 540, H = 240, L = 56, R = 14, T = 16, B = 32, mult = 100 * o.n;
    const f = x => (o.put ? Math.max(0, o.k - x) : Math.max(0, x - o.k) - o.prem) * mult;
    const be = o.put ? o.k - o.prem : o.k + o.prem;
    const lo = Math.max(0, Math.min(o.k, o.spot, be) * .68), hi = Math.max(o.k, o.spot, be) * 1.32;
    const pts = [lo, o.k, hi], ys = pts.map(f); let ymin = Math.min(0, ...ys), ymax = Math.max(0, ...ys);
    if (ymax === ymin) ymax = ymin + 1; const pad = (ymax - ymin) * .12; ymin -= pad; ymax += pad;
    const X = x => L + (W - L - R) * (x - lo) / (hi - lo), Y = y => T + (H - T - B) * (ymax - y) / (ymax - ymin), y0 = Y(0);
    const svg = s("svg", {viewBox: `0 0 ${W} ${H}`, role: "img", tabindex: 0, "aria-label": `${o.put ? "Put" : "Call"} profit at expiry, by stock price`});
    svg.append(s("rect", {x: o.put ? L : X(be), y: T, width: o.put ? Math.max(0, X(be) - L) : Math.max(0, W - R - X(be)), height: H - T - B, fill: "color-mix(in srgb, var(--good) 8%, transparent)"}));
    svg.append(s("rect", {x: o.put ? X(be) : L, y: T, width: o.put ? Math.max(0, W - R - X(be)) : Math.max(0, X(be) - L), height: H - T - B, fill: "color-mix(in srgb, var(--bad) 6%, transparent)"}));
    for (const v of ticks(ymin, ymax, 4)) svg.append(s("line", {x1: L, x2: W - R, y1: Y(v), y2: Y(v), stroke: "var(--line)"}), s("text", {x: L - 7, y: Y(v) + 4, "text-anchor": "end"}, (v < 0 ? "−$" : "$") + big(Math.abs(v) >= 1000 ? Math.abs(v) : Math.round(Math.abs(v)))));
    for (const v of ticks(lo, hi, 4)) if (v >= lo && v <= hi) svg.append(s("text", {x: X(v), y: H - 8, "text-anchor": "middle"}, "$" + num(v, v < 10 ? 2 : 0)));
    svg.append(s("line", {x1: L, x2: W - R, y1: y0, y2: y0, stroke: "var(--muted)"}));
    const vline = (x, col, dash, label, top, anchor, dx) => { svg.append(s("line", {x1: x, x2: x, y1: T, y2: H - B, stroke: col, "stroke-width": 1.5, "stroke-dasharray": dash || null}), s("text", {x: x + (dx ?? 4), y: top ?? T + 12, "text-anchor": anchor || "start", style: `fill:${col}`}, label)); };
    const beRight = be > o.spot;
    vline(X(be), "var(--s1)", "4 3", `Break-even $${num(be, 2)}`, T + 12, beRight ? "start" : "end", beRight ? 4 : -4);
    vline(X(o.spot), "var(--s3)", null, `Now $${num(o.spot, 2)}`, T + 12, beRight ? "end" : "start", beRight ? -4 : 4);
    vline(X(o.k), "var(--muted)", "2 3", `Strike $${num(o.k, 2)}`, H - B - 6, "middle", 0);
    svg.append(s("path", {d: `M${X(lo)} ${Y(ys[0])} L${X(o.k)} ${Y(ys[1])} L${X(hi)} ${Y(ys[2])}`, fill: "none", stroke: "var(--fg)", "stroke-width": 2.6, "stroke-linejoin": "round"}));
    svg.append(s("circle", {cx: X(o.k), cy: Y(ys[1]), r: 3.5, fill: "var(--card)", stroke: "var(--fg)", "stroke-width": 2}));
    const hair = s("line", {y1: T, y2: H - B, stroke: "var(--muted)", visibility: "hidden"}); svg.append(hair);
    svg.addEventListener("pointermove", ev => { const b = svg.getBoundingClientRect(), x = Math.max(lo, Math.min(hi, lo + ((ev.clientX - b.left) * W / b.width - L) / (W - L - R) * (hi - lo)));
      hair.setAttribute("x1", X(x)); hair.setAttribute("x2", X(x)); hair.setAttribute("visibility", "visible");
      tipAt(ev, `Stock at $${num(x, 2)} on ${dateL(o.expiry)}`, [["Profit", (f(x) >= 0 ? "+" : "−") + "$" + num(Math.abs(f(x)), 0), f(x) >= 0 ? "var(--good)" : "var(--bad)"], ["Break-even", "$" + num(be, 2)]]); });
    svg.addEventListener("pointerleave", () => { hair.setAttribute("visibility", "hidden"); tipOff(); });
    return svg;
  }

  function smileChart(series, spot, selected) {
    if (!series.some(sm => sm.pts.length > 1)) return h("p", {class: "muted small"}, "Not enough quoted strikes to draw a smile for this expiry.");
    const all = series.flatMap(q => q.pts), ks = all.map(p => p.k), ivs = all.map(p => p.iv);
    let k0 = Math.min(...ks), k1 = Math.max(...ks); const padK = (k1 - k0 || spot * .2) * .04; k0 -= padK; k1 += padK;
    const lo = Math.max(.01, Math.min(...ivs) * .9), hi = Math.max(...ivs) * 1.08;
    const W = innerWidth < 560 ? 340 : 540, H = 240, L = 46, R = 14, T = 16, B = 30;
    const X = k => L + (W - L - R) * (k - k0) / (k1 - k0), Y = v => T + (H - T - B) * (hi - v) / (hi - lo);
    const svg = s("svg", {viewBox: `0 0 ${W} ${H}`, role: "img", tabindex: 0, "aria-label": "Implied volatility by strike for the selected expiry and two nearby expiries"});
    for (const v of ticks(lo, hi, 4)) svg.append(s("line", {x1: L, x2: W - R, y1: Y(v), y2: Y(v), stroke: "var(--line)"}), s("text", {x: L - 7, y: Y(v) + 4, "text-anchor": "end"}, pct(v, 0)));
    for (const k of ticks(k0, k1, 4)) if (k >= k0 && k <= k1) svg.append(s("text", {x: X(k), y: H - 8, "text-anchor": "middle"}, "$" + num(k, k < 10 ? 2 : 0)));
    svg.append(s("line", {x1: X(spot), x2: X(spot), y1: T, y2: H - B, stroke: "var(--muted)", "stroke-dasharray": "3 3"}));
    for (const sm of series.slice().reverse()) {
      if (!sm.pts.length) continue;
      const d = sm.pts.map((p, i) => `${i ? "L" : "M"}${X(p.k).toFixed(1)} ${Y(p.iv).toFixed(1)}`).join("");
      svg.append(s("path", {d, fill: "none", stroke: sm.col, "stroke-width": sm.main ? 2.6 : 1.5, "stroke-linejoin": "round", opacity: sm.main ? 1 : .75}));
      if (sm.main) for (const p of sm.pts) svg.append(s("circle", {cx: X(p.k), cy: Y(p.iv), r: 2.3, fill: sm.col, stroke: "var(--card)", "stroke-width": .8}));
    }
    if (selected && selected.iv > 0 && selected.k >= k0 && selected.k <= k1) svg.append(s("circle", {cx: X(selected.k), cy: Y(selected.iv), r: 5.5, fill: "none", stroke: "var(--fg)", "stroke-width": 2}));
    const hair = s("line", {y1: T, y2: H - B, stroke: "var(--muted)", visibility: "hidden"}); svg.append(hair);
    svg.addEventListener("pointermove", ev => {
      const b = svg.getBoundingClientRect(), k = k0 + ((ev.clientX - b.left) * W / b.width - L) / (W - L - R) * (k1 - k0);
      const pick = []; let best = null, bd = Infinity;
      for (const sm of series) for (const p of sm.pts) { const d = Math.abs(p.k - k); if (d < bd) { bd = d; best = {sm, p}; } }
      if (!best || bd > (k1 - k0) * .12) { hair.setAttribute("visibility", "hidden"); tipOff(); return; }
      hair.setAttribute("x1", X(best.p.k)); hair.setAttribute("x2", X(best.p.k)); hair.setAttribute("visibility", "visible");
      for (const sm of series) { const p = sm.pts.slice().sort((a, b) => Math.abs(a.k - best.p.k) - Math.abs(b.k - best.p.k))[0]; if (p && Math.abs(p.k - best.p.k) <= (k1 - k0) * .02) pick.push([sm.name, `${pct(p.iv, 1)} · $${num(p.k, 2)}`, sm.col]); }
      tipAt(ev, `Strike $${num(best.p.k, 2)}`, pick.length ? pick : [[best.sm.name, pct(best.p.iv, 1), best.sm.col]]);
    });
    svg.addEventListener("pointerleave", () => { hair.setAttribute("visibility", "hidden"); tipOff(); });
    const key = h("div", {class: "key"}, series.map(sm => { const i = h("i"); i.style.background = sm.col; return h("span", {}, i, sm.name); }));
    return h("div", {}, key, svg);
  }

  function fanChart(fan, spot, liq, events, fromISO, maxDay) {
    const W = innerWidth < 560 ? 340 : 1000, H = 300, L = 58, R = 18, T = 18, B = 34;
    const all = fan.flatMap(p => p.prices), vs = [...all, spot]; if (liq && has(liq.price) && liq.price > 0) vs.push(liq.price);
    let lo = Math.min(...vs), hi = Math.max(...vs); const pad = (hi - lo || spot * .1) * .06; lo -= pad; hi += pad;
    const X = d => L + (W - L - R) * d / Math.max(1, maxDay), Y = v => T + (H - T - B) * (hi - v) / (hi - lo);
    const svg = s("svg", {viewBox: `0 0 ${W} ${H}`, role: "img", tabindex: 0, "aria-label": "Where the stock could go before expiry, with option expiry dates and the liquidation level marked"});
    for (const v of ticks(lo, hi, 4)) svg.append(s("line", {x1: L, x2: W - R, y1: Y(v), y2: Y(v), stroke: "var(--line)"}), s("text", {x: L - 7, y: Y(v) + 4, "text-anchor": "end"}, "$" + num(v, v >= 100 ? 0 : 1)));
    const nT = innerWidth < 560 ? 3 : 6;
    for (let i = 0; i <= nT; i++) { const d = Math.round(maxDay * i / nT), iso = new Date(parseISO(fromISO).getTime() + d * DAY).toISOString().slice(0, 10);
      svg.append(s("text", {x: X(d), y: H - 9, "text-anchor": i === 0 ? "start" : i === nT ? "end" : "middle"}, dateS(iso))); }
    for (const e of events) {
      const d = daysBetween(fromISO, e.d); if (d < 0 || d > maxDay) continue;
      const x = X(d), witch = e.kind === "witching";
      svg.append(s("line", {x1: x, x2: x, y1: T, y2: H - B, stroke: witch ? "var(--s2)" : "var(--muted)", "stroke-width": witch ? 1.4 : 1, "stroke-dasharray": witch ? null : "3 4", opacity: witch ? .8 : .55}));
      if (witch) svg.append(s("text", {x, y: T - 4, "text-anchor": "middle", style: "fill:var(--s2);font-weight:600"}, dateS(e.d) + " ◆"));
    }
    const band = (a, b, col, op) => { let d = ""; fan.forEach((p, i) => { d += `${i ? "L" : "M"}${X(p.day).toFixed(1)} ${Y(p.prices[a]).toFixed(1)}`; });
      for (let i = fan.length - 1; i >= 0; i--) d += `L${X(fan[i].day).toFixed(1)} ${Y(fan[i].prices[b]).toFixed(1)}`;
      svg.append(s("path", {d: d + "Z", fill: col, opacity: op})); };
    band(0, 4, "var(--s1)", .12); band(1, 3, "var(--s1)", .22);
    const med = fan.map((p, i) => `${i ? "L" : "M"}${X(p.day).toFixed(1)} ${Y(p.prices[2]).toFixed(1)}`).join("");
    svg.append(s("path", {d: med, fill: "none", stroke: "var(--s1)", "stroke-width": 2, "stroke-dasharray": "5 4", "stroke-linejoin": "round"}));
    svg.append(s("line", {x1: L, x2: W - R, y1: Y(spot), y2: Y(spot), stroke: "var(--s3)", "stroke-width": 1.3, "stroke-dasharray": "2 3"}));
    svg.append(s("text", {x: L + 3, y: Y(spot) - 5, style: "fill:var(--s3);font-weight:600"}, "Now $" + num(spot, 2)));
    if (liq && has(liq.price) && liq.price > 0) {
      svg.append(s("line", {x1: L, x2: W - R, y1: Y(liq.price), y2: Y(liq.price), stroke: "var(--bad)", "stroke-width": 1.8, "stroke-dasharray": "6 3"}));
      svg.append(s("text", {x: W - R - 2, y: Y(liq.price) + (liq.price < spot ? 14 : -6), "text-anchor": "end", style: "fill:var(--bad);font-weight:600"}, `${liq.lev}× ${liq.side} liquidates $${num(liq.price, 2)}`));
    }
    const hair = s("line", {y1: T, y2: H - B, stroke: "var(--fg)", visibility: "hidden"}); svg.append(hair);
    svg.addEventListener("pointermove", ev => {
      const b = svg.getBoundingClientRect(), d = Math.max(0, Math.min(maxDay, (ev.clientX - b.left) * W / b.width - L) / (W - L - R) * maxDay);
      let at = 0; for (let i = 1; i < fan.length; i++) if (Math.abs(fan[i].day - d) < Math.abs(fan[at].day - d)) at = i;
      const p = fan[at]; hair.setAttribute("x1", X(p.day)); hair.setAttribute("x2", X(p.day)); hair.setAttribute("visibility", "visible");
      const iso = new Date(parseISO(fromISO).getTime() + p.day * DAY).toISOString().slice(0, 10);
      tipAt(ev, `${dateL(iso)} (${p.day} days)`, [["Median", pxF(p.prices[2])], ["Middle half", `${pxF(p.prices[1])} to ${pxF(p.prices[3])}`], ["80% range", `${pxF(p.prices[0])} to ${pxF(p.prices[4])}`]]);
    });
    svg.addEventListener("pointerleave", () => { hair.setAttribute("visibility", "hidden"); tipOff(); });
    const key = h("div", {class: "key"}, [["Median", "var(--s1)"], ["Middle 50% of paths", "color-mix(in srgb, var(--s1) 32%, transparent)"], ["Middle 80% of paths", "color-mix(in srgb, var(--s1) 16%, transparent)"], ["Liquidation level", "var(--bad)"]].map(([n, c]) => { const i = h("i"); i.style.background = c; return h("span", {}, i, n); }));
    return h("div", {}, key, svg);
  }

  function divergingChart(book, spot, opt) {
    if (!book.length) return h("p", {class: "muted small"}, "No open interest by strike for this expiry.");
    const W = innerWidth < 560 ? 340 : 520, H = 250, L = 50, R = 12, T = 14, B = 30, n = book.length, slot = (W - L - R) / n;
    const vals = book.flatMap(b => [opt.above(b), opt.below(b)]), m = Math.max(1, ...vals) * 1.08;
    const Y = v => T + (H - T - B) * (m - v) / (2 * m), y0 = Y(0), X = i => L + slot * (i + .5);
    const svg = s("svg", {viewBox: `0 0 ${W} ${H}`, role: "img", tabindex: 0, "aria-label": opt.name});
    for (const v of [m, m / 2]) { svg.append(s("line", {x1: L, x2: W - R, y1: Y(v), y2: Y(v), stroke: "var(--line)"}), s("text", {x: L - 6, y: Y(v) + 4, "text-anchor": "end"}, opt.fmt(v))); svg.append(s("text", {x: L - 6, y: Y(-v) + 4, "text-anchor": "end"}, opt.fmt(v))); }
    for (let i = 0; i < n; i++) {
      const b = book[i], w = Math.max(2, slot * .68), up = Y(opt.above(b)), dn = Y(opt.below(b)), x = X(i) - w / 2;
      svg.append(s("rect", {x, y: up, width: w, height: Math.max(0, y0 - up), fill: "var(--s1)", rx: 1.5}));
      svg.append(s("rect", {x, y: y0, width: w, height: Math.max(0, dn - y0), fill: "var(--s2)", rx: 1.5}));
    }
    svg.append(s("line", {x1: L, x2: W - R, y1: y0, y2: y0, stroke: "var(--muted)"}));
    if (opt.mark != null) { const i = closestIndex(book.map(b => b.k), opt.mark), x = X(i);
      svg.append(s("line", {x1: x, x2: x, y1: T, y2: H - B, stroke: "var(--amber)", "stroke-width": 1.5, "stroke-dasharray": "5 3"}));
      svg.append(s("text", {x: Math.min(W - R - 2, Math.max(L + 2, x)), y: T + 10, "text-anchor": "middle", style: "fill:var(--amber);font-weight:600;font-size:11px"}, opt.markLabel)); }
    const i0 = closestIndex(book.map(b => b.k), spot), x0 = X(i0);
    svg.append(s("line", {x1: x0, x2: x0, y1: T, y2: H - B, stroke: "var(--muted)", "stroke-dasharray": "2 3"}));
    for (let i = 0; i < n; i += Math.max(1, Math.ceil(n / (W < 400 ? 4 : 6)))) svg.append(s("text", {x: X(i), y: H - 8, "text-anchor": "middle"}, "$" + num(book[i].k, book[i].k < 10 ? 2 : 0)));
    const hair = s("line", {y1: T, y2: H - B, stroke: "var(--fg)", visibility: "hidden"}); svg.append(hair);
    svg.addEventListener("pointermove", ev => { const b = svg.getBoundingClientRect(), x = (ev.clientX - b.left) * W / b.width, i = Math.max(0, Math.min(n - 1, Math.floor((x - L) / slot)));
      if (x < L || x > W - R) return; const bk = book[i]; hair.setAttribute("x1", X(i)); hair.setAttribute("x2", X(i)); hair.setAttribute("visibility", "visible");
      tipAt(ev, "Strike $" + num(bk.k, 2), opt.tip(bk)); });
    svg.addEventListener("pointerleave", () => { hair.setAttribute("visibility", "hidden"); tipOff(); });
    const key = h("div", {class: "key"}, [[opt.aboveName, "var(--s1)"], [opt.belowName, "var(--s2)"]].map(([n, c]) => { const i = h("i"); i.style.background = c; return h("span", {}, i, n); }));
    return h("div", {}, key, svg);
  }

  function liqProfile(events, spot) {
    if (!events.length) return h("p", {class: "muted small"}, "No forced liquidations in the last day.");
    const W = innerWidth < 560 ? 340 : 520, H = 240, L = 68, R = 14, T = 14, B = 26, bins = 12;
    const ps = events.map(e => e.px), lo = Math.min(...ps, spot), hi = Math.max(...ps, spot), pad = (hi - lo || spot * .02) * .08;
    const y0 = lo - pad, y1 = hi + pad, Y = p => T + (H - T - B) * (y1 - p) / (y1 - y0);
    const B_ = Array.from({length: bins}, () => ({long: 0, short: 0, nl: 0, ns: 0, from: 0, to: 0}));
    for (const e of events) { const i = Math.max(0, Math.min(bins - 1, Math.floor((e.px - y0) / (y1 - y0) * bins))); const b = B_[i];
      if (e.side === "long") { b.long += e.usd; b.nl++; } else { b.short += e.usd; b.ns++; } }
    for (let i = 0; i < bins; i++) { B_[i].from = y0 + (y1 - y0) * i / bins; B_[i].to = y0 + (y1 - y0) * (i + 1) / bins; }
    const max = Math.max(1, ...B_.map(b => Math.max(b.long, b.short))), X = v => L + (W - L - R) * v / max;
    const svg = s("svg", {viewBox: `0 0 ${W} ${H}`, role: "img", tabindex: 0, "aria-label": "Recent liquidations by price on stock perpetuals, longs below the price and shorts above"});
    for (const p of ticks(y0, y1, 4)) svg.append(s("line", {x1: L, x2: W - R, y1: Y(p), y2: Y(p), stroke: "var(--line)"}), s("text", {x: L - 6, y: Y(p) + 4, "text-anchor": "end"}, "$" + num(p, p < 10 ? 2 : 0)));
    svg.append(s("line", {x1: L, x2: L, y1: T, y2: H - B, stroke: "var(--muted)"}));
    const bh = (H - T - B) / bins;
    B_.forEach((b, i) => { const yb = Y(b.to), yt = Y(b.from), hgt = Math.max(1, (yt - yb) * .32);
      if (b.long > 0) svg.append(s("rect", {x: L, y: yb + 1, width: Math.max(1, X(b.long) - L), height: hgt, fill: "var(--bad)", rx: 1.5}));
      if (b.short > 0) svg.append(s("rect", {x: L, y: yb + 2 + hgt, width: Math.max(1, X(b.short) - L), height: hgt, fill: "var(--good)", rx: 1.5}));
    });
    svg.append(s("line", {x1: L, x2: W - R, y1: Y(spot), y2: Y(spot), stroke: "var(--s1)", "stroke-width": 1.5}));
    svg.append(s("text", {x: W - R - 2, y: Y(spot) - 5, "text-anchor": "end", style: "fill:var(--s1);font-weight:600"}, "Now $" + num(spot, 2)));
    const hair = s("rect", {x: L, width: W - L - R, height: bh, fill: "transparent", stroke: "var(--fg)", visibility: "hidden"}); svg.append(hair);
    svg.addEventListener("pointermove", ev => { const b = svg.getBoundingClientRect(), y = T + (ev.clientY - b.top) * H / b.height - T, i = Math.max(0, Math.min(bins - 1, Math.floor((y - T) / ((H - T - B) / bins))));
      const bin = B_[i];
      hair.setAttribute("y", Y(bin.to)); hair.setAttribute("visibility", "visible");
      tipAt(ev, `$${num(bin.from, 2)} to $${num(bin.to, 2)}`, [["Longs liquidated", usd(bin.long), "var(--bad)"], ["Shorts liquidated", usd(bin.short), "var(--good)"], ["Count", `${bin.nl} long, ${bin.ns} short`]]); });
    svg.addEventListener("pointerleave", () => { hair.setAttribute("visibility", "hidden"); tipOff(); });
    const key = h("div", {class: "key"}, [["Longs wiped out (forced selling)", "var(--bad)"], ["Shorts wiped out (forced buying)", "var(--good)"]].map(([n, c]) => { const i = h("i"); i.style.background = c; return h("span", {}, i, n); }));
    return h("div", {}, key, svg);
  }

  function buildScreen(c, B, Q) {
    const today = todayISO();
    const hasMarket = !!(Q && Q.e && Q.e.length);
    let model = null;
    try { model = buildModel(B, today, c.t); } catch (e) { console.error(e); }
    if (!model && !hasMarket) return [h("h2", {}, "Options"), h("p", {class: "muted"}, "Too little price history to model options, and no market option quotes are stored for this company.")];
    const hist = VM.returns(B.c, B.u);
    const histVol = hist.length > 20 ? sd(hist.slice(-YEAR)) * Math.sqrt(YEAR) : null;
    const spotModel = c.close, spotMkt = Q && has(Q.s) && Q.s > 0 ? Q.s : c.close;
    const DIV0 = has(c.m && c.m.divy) && c.m.divy > 0 ? c.m.divy : 0;
    let saved = {}; try { saved = JSON.parse(localStorage.getItem("options-view")) || {}; } catch {}
    const st = {pro: !!saved.pro, source: saved.source === "model" || !hasMarket ? "model" : "market", side: "call", exp: null, k: null,
      n: 1, prem: null, lev: 2, liqSide: "long", mm: null, rate: RATE0, div: DIV0};
    const LEVS = [1.5, 2, 3, 4], defaultMM = side => side === "short" ? .30 : .25, mmFor = side => st.mm ?? defaultMM(side);
    const spotFor = src => src === "market" ? spotMkt : spotModel;
    const expList = src => {
      if (src === "market") return (hasMarket ? Q.e : []).filter(e => e.d >= today && ((e.c && e.c.length) || (e.p && e.p.length))).map(e => ({d: e.d, days: Math.max(0, daysBetween(today, e.d)), kind: kindOf(e.d), raw: e}));
      return model ? model.exps.map(e => ({...e, days: daysBetween(today, e.d)})) : [];
    };
    const list0 = expList(st.source);
    if (!list0.length) { st.source = hasMarket ? "market" : "model"; }
    const defaultExp = list => list.find(e => e.days >= 14) || list.find(e => e.days >= 7) || list.find(e => e.days >= 2) || list.find(e => e.days >= 1) || list[0];
    const strikeListFor = (ex, src) => {
      if (!ex) return [];
      const S = spotFor(src);
      if (src === "market") {
        const s = new Set(); for (const rows of [ex.raw.c, ex.raw.p]) for (const r of rows) if (r[0] >= S * .55 && r[0] <= S * 1.55) s.add(r[0]);
        return [...s].sort((a, b) => a - b);
      }
      return [...new Set(KREL.map(r => +(S * r).toFixed(S >= 10 ? 2 : 4)))].sort((a, b) => a - b);
    };
    const nearestK = (ks, S) => ks.length ? ks.reduce((a, b) => Math.abs(b - S) < Math.abs(a - S) ? b : a) : S;
    let init = expList(st.source); st.exp = defaultExp(init).d; st.k = nearestK(strikeListFor(defaultExp(init), st.source), spotFor(st.source));

    const selected = (ex, k, put, src) => {
      const S = spotFor(src);
      if (!ex || !(k > 0)) return {price: null, iv: null, T: 1 / 365, row: null, bid: null, ask: null, last: null, oi: null, vol: null};
      if (src === "model") {
        const e = model && model.exps.find(x => x.d === ex.d);
        if (!e) return {price: null, iv: null, T: 1 / 365, row: null};
        const q = modelQuote(model, e, S, k, put, RATE0, DIV0);
        return {price: q ? q.price : null, iv: q ? q.iv : null, T: e.T, row: null, bid: null, ask: null, last: null, oi: null, vol: null};
      }
      const rows = (put ? ex.raw.p : ex.raw.c) || [];
      let best = null, bd = Infinity; for (const r of rows) { const d = Math.abs(r[0] - k); if (d < bd) { bd = d; best = r; } }
      if (!best) return {price: null, iv: null, T: Math.max(1, ex.days) / 365, row: null};
      const T = Math.max(1, ex.days) / 365, iv = rowIV(best, S, ex.days > 0 ? ex.days / 365 : 1 / 365, RATE0, DIV0, put), price = marketPrice(best);
      return {price: price > 0 ? price : null, iv, T, row: best, bid: best[1], ask: best[2], last: best[3], oi: best[5], vol: best[4], kUsed: best[0]};
    };
    const atmVolFor = (ex, src) => {
      if (!ex) return {iv: null, vol: histVol, volSrc: "history"};
      if (src === "market") {
        const T = Math.max(1, ex.days) / 365;
        let iv = atmIV(ex.raw, spotMkt, T, RATE0, DIV0);
        if (iv == null) iv = weightedATM(marketSmile(ex.raw, spotMkt, T, RATE0, DIV0), spotMkt);
        return {iv, vol: iv ?? histVol, volSrc: iv != null ? "market" : "history"};
      }
      const e = model && model.exps.find(x => x.d === ex.d);
      const iv = e ? interpIV(e.surface, 1) : null;
      return {iv, vol: iv ?? histVol, volSrc: "model"};
    };
    const pathCache = new Map();
    const expiryPaths = (ex, src) => {
      if (!ex) return null;
      const atm = atmVolFor(ex, src), key = src + "|" + ex.d + "|" + (src === "market" ? String((atm.vol || 0).toFixed(4)) : "");
      if (pathCache.has(key)) return pathCache.get(key);
      let pd = null;
      if (src === "model") {
        const e = model && model.exps.find(x => x.d === ex.d);
        pd = e ? model.sim.get(e.Tt) : null;
      } else if (atm.vol > 0) {
        pd = gbmPaths(atm.vol, [Math.max(1, ex.days)], RATE0, DIV0, 4000, seedOf(c.t + "|" + ex.d + "|gbm"))[0];
      }
      pathCache.set(key, pd); return pd;
    };
    const fanCache = new Map();
    const fanFor = (ex, src) => {
      const total = Math.max(1, ex.days), atm = atmVolFor(ex, src), key = src + "|" + ex.d + "|" + total + "|" + (src === "market" ? String((atm.vol || 0).toFixed(4)) : "");
      if (fanCache.has(key)) return fanCache.get(key);
      if (!(atm.vol > 0)) return null;
      const n = total <= 14 ? Math.min(4, total) : 7, days = [];
      for (let i = 1; i <= n; i++) { const d = Math.min(total, Math.max(1, Math.round(total * i / n))); if (!days.includes(d)) days.push(d); }
      if (days[days.length - 1] !== total) days.push(total);
      const Ts = [...new Set(days.map(d => Math.max(1, Math.round(d * YEAR / 365))))].sort((a, b) => a - b);
      let got;
      if (src === "model" && model) got = fhsPaths(model.g, Ts, 3000, seedOf(c.t + "fan|" + ex.d));
      else got = gbmPaths(atm.vol, Ts.map(T => T * 365 / YEAR), RATE0, DIV0, 3000, seedOf(c.t + "fan|" + ex.d + "|m"));
      const fan = got.map(g => { const q = quantiles(g.term, [.1, .25, .5, .75, .9]); return {T: g.T, day: Math.min(total, Math.round(g.T * 365 / YEAR)), prices: q.map(x => spotFor(src) * Math.exp(x))}; });
      fan[fan.length - 1].day = total;
      fanCache.set(key, fan); return fan;
    };
    const smileFor = (ex, src, sel) => {
      if (!ex) return [];
      const S = spotFor(src);
      if (src === "market") {
        const T = Math.max(1, ex.days) / 365, series = [];
        const near = expList("market").map(e => ({e, diff: Math.abs(daysBetween(ex.d, e.d))})).sort((a, b) => a.diff - b.diff).slice(0, 3).map(x => x.e);
        const order = [ex, ...near.filter(e => e.d !== ex.d).slice(0, 2)];
        order.forEach((e, i) => { const main = e.d === ex.d, pts = marketSmile(e.raw, S, Math.max(1, e.days) / 365, RATE0, DIV0); series.push({name: main ? `Selected · ${dateL(e.d)}` : dateL(e.d), col: main ? S1 : i === 1 ? S2 : S3, main, pts}); });
        return {series, selected: sel && sel.iv > 0 ? {k: sel.kUsed ?? st.k, iv: sel.iv} : null};
      }
      if (!model) return {series: [], selected: null};
      const exps = model.exps.filter(e => e.d >= today);
      const at = exps.findIndex(e => e.d === ex.d); if (at < 0) return {series: [], selected: null};
      const picks = [exps[at], exps[Math.max(0, at - 1)], exps[Math.min(exps.length - 1, at + 1)]].filter((e, i, a) => e && a.findIndex(x => x.d === e.d) === i);
      const series = picks.map(e => ({name: e.d === ex.d ? `Selected · ${dateL(e.d)}` : dateL(e.d), col: e.d === ex.d ? S1 : picks.indexOf(e) === 1 ? S2 : S3, main: e.d === ex.d,
        pts: e.surface.strikes.map((rel, i) => e.surface.iv[i] == null ? null : {k: rel * S, iv: e.surface.iv[i], oi: null}).filter(Boolean)}));
      return {series, selected: sel && sel.iv > 0 ? {k: st.k, iv: sel.iv} : null};
    };

    // ---- persistent controls
    const bodyHold = h("div", {});
    const expSel = h("select", {"aria-label": "Expiry date", onchange: ev => { st.exp = ev.target.value; const ex = expList(st.source).find(e => e.d === st.exp); st.k = nearestK(strikeListFor(ex, st.source), spotFor(st.source)); st.prem = null; st.calc = null; refreshControls(); draw(); }});
    const strikeSel = h("select", {"aria-label": "Strike price", onchange: ev => { st.k = +ev.target.value; st.prem = null; if (st.calc) st.calc.k = null; refreshControls(); draw(); }});
    const dirSeg = h("div", {class: "seg", role: "group", "aria-label": "Call or put"});
    const modeSeg = h("div", {class: "seg", role: "group", "aria-label": "Layman or professional view"});
    const srcSeg = h("div", {class: "seg", role: "group", "aria-label": "Model or market quotes"});
    const levSeg = h("div", {class: "seg", role: "group", "aria-label": "Leverage"});
    const liqSideSeg = h("div", {class: "seg", role: "group", "aria-label": "Long or short"});
    const nIn = h("input", {type: "number", min: 1, max: 9999, step: 1, value: "1", style: "width:86px", "aria-label": "Number of contracts", oninput: ev => { const v = Math.max(1, Math.floor(+ev.target.value || 1)); st.n = v; draw(); }});
    const premIn = h("input", {type: "number", min: 0, step: 0.01, style: "width:104px", "aria-label": "Premium paid per share", oninput: ev => { const v = +ev.target.value; st.prem = v > 0 ? v : null; draw(); }});
    const calcIns = {spot: null, k: null, days: null, vol: null, rate: null, div: null};
    const calcInput = (key, label, step) => { const e = h("input", {type: "number", step, style: "width:104px", "aria-label": label, oninput: ev => { const v = +ev.target.value; if (st.calc) st.calc[key] = Number.isFinite(v) ? v : null; if (key === "rate" && Number.isFinite(v)) st.rate = v / 100; if (key === "div" && Number.isFinite(v)) st.div = v / 100; draw(); }}); calcIns[key] = e; return h("label", {}, label, e); };
    const liqEntryIn = h("input", {type: "number", min: 0, step: 0.01, style: "width:112px", "aria-label": "Liquidation entry price", oninput: ev => { const v = +ev.target.value; st.liqEntry = v > 0 ? v : null; draw(); }});
    const mmIn = h("input", {type: "number", min: 0.1, max: 99, step: 0.5, style: "width:92px", "aria-label": "Maintenance margin, percent", oninput: ev => { const v = +ev.target.value; if (v > 0 && v < 100) st.mm = v / 100; draw(); }});
    const levIn = h("input", {type: "number", min: 1.01, max: 100, step: 0.5, style: "width:84px", "aria-label": "Liquidation leverage", onchange: ev => { const v = +ev.target.value; if (v > 1 && v <= 100) { st.lev = v; refreshControls(); draw(); } }});
    const paintSeg = (seg, items, active, pick) => { seg.replaceChildren(...items.map(([k, label, disabled, title]) => h("button", {type: "button", disabled: !!disabled, title: title || null, "aria-pressed": String(k === active), onclick: () => { if (disabled) return; pick(k); }}, label))); };
    const refreshControls = () => {
      const list = expList(st.source);
      if (!list.some(e => e.d === st.exp)) { const d = defaultExp(list); if (d) { st.exp = d.d; st.k = nearestK(strikeListFor(d, st.source), spotFor(st.source)); } }
      const ex = list.find(e => e.d === st.exp), ks = strikeListFor(ex, st.source), S = spotFor(st.source);
      if (!ks.some(k => Math.abs(k - st.k) < 1e-9)) st.k = nearestK(ks, S);
      expSel.replaceChildren(...list.map(e => h("option", {value: e.d}, `${dateL(e.d)} · ${e.kind === "witching" ? "★ Witching" : kindName(e.kind)} · ${e.days}d`)));
      expSel.value = st.exp;
      strikeSel.replaceChildren(...ks.map(k => h("option", {value: String(k)}, `$${num(k, k < 10 ? 2 : 2)} · ${sgn(k / S - 1, 1)}`)));
      strikeSel.value = String(st.k);
      paintSeg(dirSeg, [["call", "Call (bet it rises)"], ["put", "Put (bet it falls)"]], st.side, k => { if (k === st.side) return; st.side = k; st.prem = null; st.calc = null; refreshControls(); draw(); });
      paintSeg(modeSeg, [["simple", "Layman"], ["pro", "Professional"]], st.pro ? "pro" : "simple", k => { st.pro = k === "pro"; saveSettings(); proBox.hidden = !st.pro; refreshControls(); draw(); });
      // the market button is disabled without stored quotes
      paintSeg(srcSeg, [["model", "Model", !model, model ? null : "Needs two years of price history"], ["market", "Market quotes", !hasMarket, hasMarket ? "Real option quotes stored for this company" : "No real option quotes stored for this company"]], st.source, k => { if (k === st.source || (k === "market" && !hasMarket) || (k === "model" && !model)) return; st.source = k; const l = expList(k); const d = l.find(e => e.d === st.exp) || defaultExp(l); st.exp = d ? d.d : null; st.k = nearestK(strikeListFor(d, k), spotFor(k)); st.prem = null; st.calc = null; saveSettings(); refreshControls(); draw(); });
      paintSeg(levSeg, LEVS.map(L => [L, `${L}×`]), st.lev, k => { st.lev = k; levIn.value = String(k); draw(); });
      paintSeg(liqSideSeg, [["long", "Long"], ["short", "Short"]], st.liqSide, k => { if (k === st.liqSide) return; st.liqSide = k; if (st.mm == null) mmIn.value = String(defaultMM(k) * 100); draw(); });
      // selected option defaults into the inputs
      const sel = selected(ex, st.k, st.side === "put", st.source);
      if (st.prem == null) premIn.value = sel.price != null ? String(+sel.price.toFixed(sel.price < 1 ? 3 : 2)) : "";
      if (!st.calc) st.calc = {};
      const c = st.calc, fallbackVol = (atmVolFor(ex, st.source).vol || histVol || .3) * 100;
      const kv = {spot: c.spot ?? S, k: c.k ?? st.k, days: c.days ?? Math.max(1, ex ? ex.days : 1), vol: c.vol ?? ((sel.iv ?? fallbackVol / 100) * 100), rate: c.rate ?? st.rate * 100, div: c.div ?? st.div * 100};
      for (const key of Object.keys(kv)) { calcIns[key].value = String(+kv[key].toFixed(key === "vol" || key === "rate" || key === "div" ? 2 : 2)); }
      if (!liqEntryIn.dataset.touched) liqEntryIn.value = String(+(st.liqEntry ?? S).toFixed(S < 10 ? 3 : 2));
      mmIn.value = String(+((st.mm ?? defaultMM(st.liqSide)) * 100).toFixed(1));
      levIn.value = String(st.lev);
      premIn.placeholder = sel.price != null ? String(+sel.price.toFixed(2)) : "price";
    };
    const saveSettings = () => { try { localStorage.setItem("options-view", JSON.stringify({pro: st.pro, source: st.source})); } catch {} };

    const proBox = h("div", {class: "opt-pro"},
      h("h3", {}, "Professional inputs"),
      h("div", {class: "ctl"},
        h("label", {}, "Option price: spot", calcInput("spot", "Spot price", 0.01)),
        calcInput("k", "Strike", 0.01),
        calcInput("days", "Days to expiry", 1),
        calcInput("vol", "Volatility, %", 0.1),
        calcInput("rate", "Rate, %", 0.1),
        calcInput("div", "Dividend yield, %", 0.1)),
      h("div", {class: "ctl"},
        h("label", {}, "Liquidation: leverage", levIn),
        h("label", {}, "Entry price", liqEntryIn),
        h("label", {}, "Maintenance margin, %", mmIn),
        h("span", {class: "muted small", style: "align-self:center;max-width:46ch"}, "Defaults: today's price, 25% upkeep on longs and 30% on shorts (usual stock-broker margin). Lower the upkeep to model higher leverage.")));

    const header = h("div", {},
      h("h2", {}, "Options: listed prices, the smile, witching dates and liquidations"),
      h("div", {class: "opt-settings"}, modeSeg, srcSeg,
        h("span", {class: "muted small opt-src"}, hasMarket ? `Real listed option quotes fetched ${day(Q.at ? Q.at.slice(0, 4) + "-" + Q.at.slice(4, 6) + "-" + Q.at.slice(6, 8) : today)} · model from price history` : "Model prices from the stock's own history; no listed option quotes stored for this company")));
    const topBox = h("div", {class: "box"},
      h("div", {class: "ctl opt-ctl"}, dirSeg, h("label", {}, "Expiry", expSel), h("label", {}, "Strike", strikeSel), h("label", {}, "Contracts", nIn), h("label", {}, "Premium paid, per share", premIn)),
      proBox, bodyHold);
    proBox.hidden = !st.pro;
    liqEntryIn.addEventListener("change", () => { liqEntryIn.dataset.touched = "1"; });

    // ---- draw
    function draw() {
      const list = expList(st.source);
      if (!list.length) { bodyHold.replaceChildren(h("p", {class: "muted"}, "No expiries available for the selected source.")); return; }
      if (!list.some(e => e.d === st.exp)) st.exp = defaultExp(list).d;
      const ex = list.find(e => e.d === st.exp), src = st.source, S = spotFor(src), put = st.side === "put", ks = strikeListFor(ex, src);
      if (!ks.some(k => Math.abs(k - st.k) < 1e-9)) st.k = nearestK(ks, S);
      const sel = selected(ex, st.k, put, src), atm = atmVolFor(ex, src), T = sel.T, putK = st.k;
      const paths = expiryPaths(ex, src), prem = st.prem ?? sel.price, n = st.n || 1;
      const nextWitch = schedule(today, 12).find(e => e.kind === "witching" && e.d > today);
      const exKind = kindOf(ex.d), witchingSoon = nextWitch ? daysBetween(today, nextWitch.d) : null;
      const smile = smileFor(ex, src, sel);
      const profitChance = (() => { if (!paths || !(prem > 0)) return null; const be = put ? st.k - prem : st.k + prem; if (be <= 0) return put ? 1 : null; return put ? endBelow(paths, S, be) : endAbove(paths, S, be); })();
      const move = atm.iv != null ? atm.iv * Math.sqrt(T) : null;
      const srcWord = src === "market" ? "market" : "model";
      const tiles = h("div", {class: "tiles"},
        tile(nextWitch ? dateS(nextWitch.d) : "–", nextWitch ? `next quadruple witching · in ${witchingSoon} days` : "next quadruple witching"),
        tile(prem != null ? pxF(prem) : "–", `${srcWord} price per share` + (sel.bid > 0 && sel.ask > 0 ? ` · bid $${num(sel.bid, 2)} ask $${num(sel.ask, 2)}` : src === "model" ? " · Black-Scholes on model volatility" : sel.last > 0 ? " · last trade (no live bid/ask stored)" : "")),
        tile(prem != null ? pxF(put ? st.k - prem : st.k + prem) : "–", `break-even at expiry · needs ${sgn((put ? st.k - prem : st.k + prem) / S - 1, 1)} from $${num(S, 2)}`),
        tile(profitChance != null ? chanceF(profitChance) : "–", `chance this trade ends in profit${src === "market" ? " · market volatility" : " · model paths"}`),
        tile(move != null ? "±" + pct(move, 1) : "–", `typical move by ${dateL(ex.d)} (1σ, ${atm.iv != null ? pct(atm.iv, 0) + " vol" : "no vol"})`));

      // ---- expiry calendar and witching
      const events12 = schedule(today, 12).filter(e => e.d >= today);
      const nextEvents = events12.filter(e => e.kind !== "weekly");
      const histStats = witchingHistory(B.date, B.c, B.v);
      const calTable = table(["Expiry", "Days", "Type", "What expires"], nextEvents.map(e => h("tr", {class: e.kind === "witching" ? "opt-high" : null},
        h("td", {}, dateL(e.d), e.d === st.exp ? h("span", {class: "muted small"}, " · selected") : ""), h("td", {}, String(daysBetween(today, e.d))),
        h("td", {}, badge(e.kind)), h("td", {class: "w l"}, e.kind === "witching" ? "Stock, index and single-stock futures expire together" : e.kind === "monthly" ? "Monthly options (third Friday)" : e.kind === "leaps" ? "Long-dated January options (LEAPS)" : "Weekly options"))));
      const calBox = box("Triple and quadruple witching: the next 12 months", "Each mark is an expiry; orange are the quarterly triple/quadruple witching dates, blue monthly, teal January LEAPS, small dots weekly.",
        expiryTimeline(events12, today),
        h("p", {class: "sum"}, "Triple witching: the third Friday of March, June, September and December, when stock options, index options and index futures expire together. Single-stock futures expire too, so it is also called quadruple witching."),
        nextEvents.some(e => e.kind === "witching") && nextEvents.find(e => e.kind === "witching").d === st.exp ? h("p", {}, badge("witching"), " Your selected expiry is a quadruple witching date.") : null,
        calTable,
        histStats.n ? h("p", {class: "muted small"}, `On this stock's ${histStats.n} witching Fridays of the past ten years: volume was ${has(histStats.vol) ? num(histStats.vol, 2) + "×" : "–"} a usual day, and the day's move ${has(histStats.moveRatio) ? num(histStats.moveRatio, 2) + "×" : "–"} its usual size (median ${pct(histStats.move, 2)} against ${pct(histStats.otherMove, 2)}).`) : null);

      const smileBox = box("The volatility smile", src === "market" ? "Implied volatility by strike from real quotes; higher on the left means big falls are priced more than big rises." : "Model volatility by strike from the stock's own paths; higher on the left means big falls have been more common than big rises.",
        smileChart(smile.series, S, smile.selected));
      const payoffBox = box("What this option pays at expiry", `${put ? "Put" : "Call"} bought at $${num(prem ?? 0, 2)} per share, ${n} contract${n === 1 ? "" : "s"}. Above the line is profit; below it, loss.`,
        prem != null ? payoffChart({spot: S, k: st.k, prem, put, n, expiry: ex.d}) : h("p", {class: "muted small"}, "No price for this strike and expiry."));

      const out = [tiles, calBox, h("div", {class: "two"}, payoffBox, smileBox)];

      if (st.pro) {
        const c = st.calc || {};
        const cS = c.spot > 0 ? c.spot : S, cK = c.k > 0 ? c.k : st.k, cD = c.days > 0 ? c.days : Math.max(1, ex.days);
        const cV = c.vol >= 0 ? c.vol / 100 : ((sel.iv ?? atm.vol ?? histVol ?? .3)), cRate = c.rate != null ? c.rate / 100 : RATE0, cDiv = c.div != null ? c.div / 100 : DIV0;
        const g = greeks(cS, cK, cD / 365, cRate, cDiv, cV, put);
        const bsRows = g ? [
          ["Price", pxF(g.price)], ["Delta", num(g.delta, 3)], ["Gamma", num(g.gamma, 4)], ["Vega, per 1% vol", pxF(g.vega / 100)],
          ["Theta, a day", pxF(g.theta / 365)], ["Rho, per 1% rate", pxF(g.rho / 100)], ["Intrinsic value", pxF(g.intrinsic)], ["Time value", pxF(g.time)],
          ["Model vol used", pct(cV, 1)]] : [["Price", "–"]];
        const bsBox = box("Price it yourself: Black-Scholes", `Inputs above: spot, strike, ${cD} days, ${pct(cV, 1)} volatility, rate ${pct(cRate, 1)}, dividend yield ${pct(cDiv, 1)}.`,
          table(["Figure", put ? "Put" : "Call"], bsRows));
        const chainRows = [];
        let chainHead = ["Strike", "Call price", "Call IV", "Put price", "Put IV"];
        if (src === "market") {
          const book = strikeBook(ex.raw, S), liveN = book.filter(b => (b.c && b.c[1] > 0 && b.c[2] > 0) || (b.p && b.p[1] > 0 && b.p[2] > 0)).length, live = liveN >= book.length * .2;
          chainHead = live ? ["Strike", "Call bid", "Call ask", "Call last", "Call IV", "Call OI", "Put bid", "Put ask", "Put last", "Put IV", "Put OI"]
                           : ["Strike", "Call last", "Call IV", "Call OI", "Put last", "Put IV", "Put OI"];
          const pxq = v => v > 0 ? pxF(v) : "–";
          for (const b of book) {
            const cR = b.c, pR = b.p, ivc = cR ? rowIV(cR, S, T, RATE0, DIV0, false) : null, ivp = pR ? rowIV(pR, S, T, RATE0, DIV0, true) : null;
            const cls = Math.abs(b.k - st.k) < 1e-6 ? "me" : null;
            if (live) chainRows.push(h("tr", {class: cls}, h("td", {}, pxF(b.k)), h("td", {}, pxq(cR ? cR[1] : 0)), h("td", {}, pxq(cR ? cR[2] : 0)), h("td", {}, pxq(cR ? cR[3] : 0)), h("td", {}, pct(ivc, 1)), h("td", {}, String(b.cOi)), h("td", {}, pxq(pR ? pR[1] : 0)), h("td", {}, pxq(pR ? pR[2] : 0)), h("td", {}, pxq(pR ? pR[3] : 0)), h("td", {}, pct(ivp, 1)), h("td", {}, String(b.pOi))));
            else chainRows.push(h("tr", {class: cls}, h("td", {}, pxF(b.k)), h("td", {}, pxq(cR ? cR[3] : 0)), h("td", {}, pct(ivc, 1)), h("td", {}, String(b.cOi)), h("td", {}, pxq(pR ? pR[3] : 0)), h("td", {}, pct(ivp, 1)), h("td", {}, String(b.pOi))));
          }
        } else if (model) {
          const e = model.exps.find(x => x.d === ex.d);
          if (e) for (let i = 0; i < e.surface.strikes.length; i++) { const rel = e.surface.strikes[i]; if (rel < .75 || rel > 1.25) continue; const k = +(S * rel).toFixed(2), iv = e.surface.iv[i];
            const cp = iv > 0 ? bs(S, k, e.T, RATE0, DIV0, iv, false) : null, pp = iv > 0 ? bs(S, k, e.T, RATE0, DIV0, iv, true) : null;
            chainRows.push(h("tr", {class: Math.abs(k - st.k) < .011 ? "me" : null}, h("td", {}, pxF(k)), h("td", {}, pxF(cp)), h("td", {}, iv ? pct(iv, 1) : "–"), h("td", {}, pxF(pp)), h("td", {}, iv ? pct(iv, 1) : "–"))); }
        }
        const chainBox = box(`Full chain at ${dateL(ex.d)}`, src === "market" ? (chainHead.length > 7 ? "Real quotes: bid, ask and last per share, implied volatility, open interest." : "Real quotes: last trade per share, implied volatility, open interest (no live bid/ask stored for this expiry).") : "Model values and implied volatility; the selected strike is highlighted.",
          chainRows.length ? h("div", {class: "scroll", style: "max-height:340px;overflow-y:auto"}, h("table", {},
            h("thead", {}, h("tr", {}, chainHead.map(x => h("th", {}, x)))), h("tbody", {}, chainRows))) : h("p", {class: "muted small"}, "No chain for this expiry."));
        out.push(h("div", {class: "two"}, bsBox, chainBox));
      }


      // ---- liquidations: leveraged positions
      const entry = st.liqEntry ?? S, mm = mmFor(st.liqSide), selLiq = liqPrice(st.liqSide, entry, st.lev, mm);
      const probFor = (side, price) => { if (!paths || !has(price) || !(price > 0)) return null; return side === "short" ? touchAbove(paths, S, price) : touchBelow(paths, S, price); };
      const pSel = selLiq.room ? probFor(st.liqSide, selLiq.price) : null;
      const liqTiles = h("div", {class: "tiles"},
        tile(selLiq.room ? pxF(selLiq.price) : "No room", `${st.lev}× ${st.liqSide} from ${pxF(entry)} is wiped out here`),
        tile(selLiq.room ? sgn(selLiq.move, 1) : "–", `move from ${pxF(entry)} to the liquidation price`),
        tile(pSel != null ? chanceF(pSel) : "–", `chance of touching it by ${dateL(ex.d)} · ${src === "market" ? "market volatility" : "model paths"}`));
      const fan = fanFor(ex, src), fanEvs = fan ? schedule(today, Math.max(2, Math.ceil(ex.days / 30) + 2)).filter(e => e.d > today && daysBetween(today, e.d) <= ex.days && e.kind !== "weekly") : [];
      const fanBox = fan ? box("Where the price could go, and where leverage breaks", "Shaded bands: middle 50% and 80% of paths. Red line: the selected leveraged position is liquidated. Vertical orange lines: quadruple witching dates; grey: other monthly expiries.",
        fanChart(fan, S, selLiq.room ? {...selLiq, side: st.liqSide, lev: st.lev} : null, fanEvs, today, Math.max(1, ex.days))) : h("p", {class: "muted small"}, "No volatility to draw paths for this expiry.");
      const levs = [...new Set([...LEVS, ...(st.pro ? [st.lev] : [])])].sort((a, b) => a - b);
      const ladder = table(["Leverage", "Long liquidates at", "Move", `Chance by ${dateS(ex.d)}`, "Short liquidates at", "Move", `Chance by ${dateS(ex.d)}`],
        levs.map(L => { const l = liqPrice("long", entry, L, mmFor("long")), s = liqPrice("short", entry, L, mmFor("short")), pl = l.room ? probFor("long", l.price) : null, ps = s.room ? probFor("short", s.price) : null;
          return h("tr", {class: L === st.lev ? "me" : null}, h("td", {}, `${L}×`), h("td", {}, l.room ? pxF(l.price) : "No room"), h("td", {}, l.room ? sgn(l.move, 1) : "–"), h("td", {}, pl != null ? chanceF(pl) : "–"), h("td", {}, s.room ? pxF(s.price) : "No room"), h("td", {}, s.room ? sgn(s.move, 1) : "–"), h("td", {}, ps != null ? chanceF(ps) : "–")); }));
      const liqBox = box("Liquidations: where leveraged stock positions get forced out", "A long or short bought on margin is closed when its equity falls to the maintenance margin (25% on longs and 30% on shorts here; change under Professional). The chance is the share of simulated paths that touch the level before your chosen expiry.",
        h("div", {class: "ctl"}, liqSideSeg, levSeg), liqTiles, fanBox, h("h3", {}, "Liquidation ladder"), ladder,
        how("Liquidation price: for a long, entry × (leverage − 1) ÷ (leverage × (1 − maintenance margin)); for a short, entry × (1 + 1 ÷ leverage) ÷ (1 + maintenance margin). A level with no room means the equity at entry is already at or below the maintenance floor.",
          "Chances come from the paths above (the stock's own history in model mode, or the listed options' at-the-money volatility in market mode), from today's price; they are estimates, not promises. Stock brokers usually keep 25% maintenance on longs and 30% on shorts; leverage above 2× is at the broker's discretion, and a 4× long at 25% has no room."));
      out.push(liqBox);

      // ---- expiring positions and gamma (real quotes only)
      if (src === "market") {
        const book = strikeBook(ex.raw, S), mp = maxPain(ex.raw), gb = gammaBook(ex.raw, S, T, RATE0, DIV0);
        const totalC = book.reduce((s, b) => s + b.cOi, 0), totalP = book.reduce((s, b) => s + b.pOi, 0), notional = (totalC + totalP) * 100 * S;
        const gsum = gb.reduce((s, b) => s + b.cEx + b.pEx, 0), topG = gb.slice().sort((a, b) => (b.cEx + b.pEx) - (a.cEx + a.pEx))[0];
        const top3 = gb.slice().sort((a, b) => (b.cEx + b.pEx) - (a.cEx + a.pEx)).slice(0, 3).reduce((s, b) => s + b.cEx + b.pEx, 0);
        const pcr = totalC > 0 ? totalP / totalC : null;
        const oiBox = box(`Expiring positions by strike · ${dateL(ex.d)}`,
          h("span", {}, badge(exKind), ` Open interest in contracts; one contract is 100 shares. ${totalC + totalP ? `About ${usd(notional)} of stock sits behind these options.` : "No open interest reported."}`),
          divergingChart(book, S, {name: `Open interest by strike for ${ex.d}`, above: b => b.cOi, below: b => b.pOi, aboveName: "Call open interest", belowName: "Put open interest",
            fmt: v => big(v), mark: mp ? mp.k : null, markLabel: mp ? `Max pain $${num(mp.k, 2)}` : "", tip: b => [["Call open interest", String(b.cOi)], ["Put open interest", String(b.pOi)], ["Max pain", mp ? pxF(mp.k) : "–"]]}),
          h("div", {class: "tiles"}, tile(String(totalC + totalP), `open contracts, ${pct(totalP / Math.max(1, totalC + totalP), 0)} puts`), tile(pcr != null ? num(pcr, 2) : "–", "put / call open interest"), tile(mp ? pxF(mp.k) : "–", "max pain: strike where the most expiring options finish worthless"), tile(usd(notional), "notional stock behind the open contracts")));
        const gammaBox = box("Gamma by strike: what expiring options do to the stock", h("span", {}, badge(exKind), " Estimated dollar delta hedged per 1% move if every open contract is hedged, using each strike's implied volatility. Calls above, puts below."),
          divergingChart(gb, S, {name: `Gamma by strike for ${ex.d}`, above: b => b.cEx, below: b => b.pEx, aboveName: "Call gamma", belowName: "Put gamma",
            fmt: v => "$" + big(v), mark: topG ? topG.k : null, markLabel: topG ? `Largest $${num(topG.k, 2)}` : "", tip: b => [["Call gamma, per 1%", usd(b.cEx)], ["Put gamma, per 1%", usd(b.pEx)], ["Call open interest", String(b.cOi)], ["Put open interest", String(b.pOi)]]}),
          h("div", {class: "tiles"}, tile(topG ? pxF(topG.k) : "–", "strike with the most gamma; hedging is largest there"), tile(gsum ? pct(top3 / gsum, 0) : "–", "of gamma sits at the top three strikes"), tile(usd(gsum), "total gamma per 1% move")));
        out.push(h("div", {class: "two"}, oiBox, gammaBox));
      } else {
        out.push(box("Expiring positions and gamma", "Open interest, max pain and gamma need real option quotes. No quotes are stored for this company, so the model can price options but cannot see where positions sit.",
          h("p", {class: "muted small"}, "Market quotes are stored for the liquid names such as AAPL, NVDA, TSLA and JPM; the model works for every company.")));
      }

      // ---- crypto perpetuals: supporting check only, kept compact at the bottom
      const P = Q && Q.perp;
      if (P) {
        const ok = P.okx, hl = P.hl;
        const liq = (ok && ok.liq ? ok.liq : []).map(x => ({ts: x[0], px: x[1], sz: x[2], side: x[3] === "long" || (x[3] !== "short" && x[4] === "sell") ? "long" : "short", usd: x[1] * x[2]}));
        const longU = liq.filter(x => x.side === "long").reduce((s, x) => s + x.usd, 0), shortU = liq.filter(x => x.side === "short").reduce((s, x) => s + x.usd, 0), totalU = longU + shortU;
        const bigLiq = liq.slice().sort((a, b) => b.usd - a.usd)[0];
        const fmtTs = ts => { const d = new Date(ts); return `${d.toISOString().slice(5, 10)} ${d.toISOString().slice(11, 16)} UTC`; };
        const stats = h("div", {class: "opt-stats"}, [
          ["Last day liquidated", totalU > 0 ? usd(totalU) : "$0"],
          ["Forced closes", `${liq.length}`],
          ["Biggest", bigLiq ? `${bigLiq.side === "long" ? "long" : "short"} ${num(bigLiq.sz, 2)} shares at ${pxF(bigLiq.px)}` : "–"],
          ok && ok.oiUsd ? ["OKX open interest", `${usd(ok.oiUsd)} · funding ${pct((ok.funding || 0) * 3 * 365, 1)} a year`] : null,
          hl && hl.oi && hl.mark ? ["Hyperliquid open interest", `${usd(hl.oi * hl.mark)} · funding ${pct((hl.funding || 0) * 24 * 365, 1)} a year`] : null].filter(Boolean)
          .map(([n, v]) => h("div", {}, h("span", {class: "muted"}, n), h("b", {}, v))));
        const pRows = st.pro && liq.length ? h("div", {class: "scroll", style: "max-height:240px;overflow-y:auto"}, (() => {
          const head = h("thead", {}, h("tr", {}, ["Time", "Price", "Shares", "Closed side", "Dollars"].map(x => h("th", {}, x))));
          const body = h("tbody", {}, liq.slice().sort((a, b) => b.ts - a.ts).slice(0, 20).map(x => h("tr", {},
            h("td", {}, fmtTs(x.ts)), h("td", {}, pxF(x.px)), h("td", {}, num(x.sz, 2)),
            h("td", {class: x.side === "long" ? "down" : "up"}, x.side === "long" ? "Long wiped out" : "Short wiped out"), h("td", {}, usd(x.usd)))));
          return h("table", {}, head, body);
        })()) : null;
        const perpBox = box("Crypto perpetuals (secondary check)", "Supporting only: stock perpetuals on US shares trade 24/7 and never expire. These are the exchanges' recent forced closes, a cross-check on leverage rather than listed options data.",
          stats,
          liq.length && ok ? liqProfile(liq, ok.last || S) : h("p", {class: "muted small"}, "No forced liquidations in the last day."),
          ok && ok.inst ? h("p", {class: "opt-perp-note"}, `OKX ${ok.inst}: last $${num(ok.last, 2)} · open interest ${num(ok.oi, 0)} shares · 24h volume ${num(ok.vol24Base, 0)} shares · max leverage ${ok.maxLev}×`) : null,
          hl && hl.name ? h("p", {class: "opt-perp-note"}, `Hyperliquid ${hl.name}: mark $${num(hl.mark, 2)} · open interest ${num(hl.oi, 0)} shares · 24h volume ${usd(hl.volUsd || hl.vol_usd || hl.dayNtlVlm || 0)}`) : null,
          pRows);
        perpBox.className += " opt-secondary";
        out.push(perpBox);
      }

      out.push(how("Triple witching: the third Friday of March, June, September and December, when stock options, index options and index futures expire together; single-stock futures make it quadruple witching. When that Friday is a market holiday (for example Juneteenth) the expiry moves to the Thursday before. Weekly options expire most Fridays; monthly options on the third Friday; January LEAPS on the third Friday of January.",
        "Model mode: the smile is what options would cost if the stock kept moving as it has. A GARCH(1,1) model sets the level for each expiry and 4,000 paths replaying the stock's own past moves price the strikes; Black-Scholes turns those prices into volatility. It is not real option prices.",
        "Market mode: bid, ask and open interest are real listed quotes fetched once, labelled with the fetch date above. Implied volatility is worked out from the midpoint of bid and ask (or the last trade when no live quote is stored).",
        "Liquidations: leverage multiplies both gains and losses; the liquidation price is where the position's equity falls to the maintenance margin. Defaults follow stock-broker upkeep: 25% on longs and 30% on shorts. Chances come from simulated paths and are estimates.",
        "Crypto perpetuals at the bottom are a supporting check: actual forced closes on stock perpetuals in the last day. One exchange caps its list at 100 orders, so that total can be a floor."));
      bodyHold.replaceChildren(...out);
    }
    refreshControls();
    draw();
    return [header, topBox];
  }

  function section(c) {
    const hold = h("div", {}, h("h2", {}, "Options"), h("p", {class: "muted"}, "Loading the option chain and price history…"));
    Promise.all([loadBars(c.t), loadQuotes(c.t)]).then(([B, Q]) => {
      if (!B || !B.c || B.c.length < 2) { hold.replaceChildren(h("h2", {}, "Options"), h("p", {class: "muted"}, "No daily prices for this company.")); return; }
      hold.replaceChildren(...buildScreen(c, B, Q));
    }).catch(e => { console.error(e); hold.replaceChildren(h("h2", {}, "Options"), h("p", {class: "muted"}, "Couldn't load the option data. Reload the page to try again.")); });
    return hold;
  }
  return {section, math};
})();
if (typeof module !== "undefined") module.exports = OPTIONS.math;
