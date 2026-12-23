// One portfolio run, with no page in it: from pasted holdings to every figure the Portfolio Risk screens show.
// The page (risk.html) and the API (cloudflare/api.js) both use it, so the two always give the same numbers.
// Needs RISK (risk-math.js). Price files are fetched by the caller and handed in as decoded series.
"use strict";
const RISK_RUN = (() => {
  // from the evening of the first day to the close of the last
  const PAST = [["the 2007 quant fund unwind", "20070803", "20070809"], ["the 2007-09 financial crisis", "20071009", "20090309"], ["the weeks after Lehman", "20080912", "20081120"], ["the 2011 debt scare", "20110722", "20111003"], ["the 2013 jump in rates", "20130521", "20130624"], ["the late 2018 fall", "20180920", "20181224"], ["the Covid crash", "20200219", "20200323"], ["vaccine day, when winners dropped", "20201106", "20201109"], ["2022, when stocks and bonds both fell", "20220103", "20221012"], ["the Silicon Valley Bank failure", "20230307", "20230313"], ["the 2024 yen carry unwind", "20240716", "20240805"], ["the 2025 tariff fall", "20250219", "20250408"]];
  const SHOCKS = [["Stocks fall 10%", {MKT: -.1}], ["Stocks fall 20%", {MKT: -.2}], ["Stocks fall 35%", {MKT: -.35}], ["Yields rise about 1 point", {RATES: -.07}], ["High-yield bonds lose 10% to Treasuries", {CREDIT: -.1}], ["Winners lose 15% to losers", {MOM: -.15}], ["Stocks fall 20% and Treasuries 10%", {MKT: -.2, RATES: -.1}]];
  const squash = t => t.toUpperCase().replace(/[.\-/ ]/g, "");
  const bytes = b => Uint8Array.from(atob(b), c => c.charCodeAt(0)).buffer, ints = b => Float64Array.from(new Int32Array(bytes(b)), v => v * 1e-6);
  const list = a => a.length > 8 ? a.slice(0, 8).join(", ") + ` and ${a.length - 8} more` : a.join(", ");
  const MAX = 250;

  // risk-data/index.json, read once: assets by ticker, a lookup that ignores dots and dashes, and the factor and cash series
  function prepare(IX, R) {
    return {IX, R, X: Object.fromEntries(IX.assets.map(a => [a[0], a])), byKey: new Map([...IX.assets].reverse().map(a => [squash(a[0]), a])),
            d: {rf: ints(IX.rf), F: R.FACTORS.map(k => ints(IX.factors[k])), stop: IX.stop}};
  }
  // where one asset's prices are: bundle risk-data/p/<shard>.json, under its ticker (scripts/build_risk_data.py, shard: the same
  // FNV-1a hash of the ticker's UTF-8 bytes); an index without "shards" means one file per asset, risk-data/<ticker>.json
  function file(IX, t) {
    if (!IX.shards) return {path: encodeURIComponent(t) + ".json", key: null};
    let h = 0x811c9dc5;
    for (const b of new TextEncoder().encode(t)) h = Math.imul(h ^ b, 0x01000193) >>> 0;
    return {path: "p/" + (h % IX.shards) + ".json", key: t};
  }
  // one asset's prices (from its bundle), as daily returns on the index's calendar (NaN where it has no price)
  function decode(ctx, f) {
    const q = new Int16Array(bytes(f.r)), out = new Float64Array(ctx.IX.dates.length).fill(NaN);
    for (let i = 0; i < q.length; i++) if (q[i] !== -32768) out[f.s + i] = q[i] * f.k;
    return out;
  }
  // the pasted text to tickers on file and weights; {error} when nothing usable is left
  function holdings(ctx, text, kind) {
    const {R, IX, X, byKey} = ctx, got = R.parse(text, kind);
    if (!got.rows.length) return {error: "Paste at least one ticker first."};
    const unknown = [], rows = [];
    for (const r of got.rows) { if (R.CASH.test(r.t)) { rows.push(r); continue; } const a = byKey.get(squash(IX.alias[r.t] || r.t)); a ? rows.push({...r, t: a[0]}) : unknown.push(r.t); }
    const w = R.weigh(rows, got.kind, t => X[t][6]);
    if (!w.t.length) return {error: `None of these are in the data: ${list(unknown)}. It covers US-listed stocks, about 120 large US funds, and BTC and ETH.`, unknown};
    if (w.t.length > MAX) return {error: `That's ${w.t.length} holdings. This page takes up to ${MAX} at once.`};
    if (w.t.some((t, i) => !Number.isFinite(w.w[i]))) return {error: "Some amounts couldn't be turned into weights. Check the numbers."};
    return {got, unknown, w};
  }
  // the analysis over the window, refitted without holdings too new to measure; {error} when none can be measured
  function measure(ctx, h, r, look) {
    const {R, d} = ctx, {got, w} = h, res = R.analyse(d, w.t.map((t, i) => ({t, w: w.w[i], r: r[i]})), {look});
    let held = res;
    if (res.left.length && res.H.length && w.base !== "given") { const k = w.t.map((t, i) => i).filter(i => !res.left.includes(w.t[i])), g = got.kind === "equal" ? R.sum(k.map(i => Math.abs(w.w[i]))) : 1; held = {...R.analyse(d, k.map(i => ({t: w.t[i], w: w.w[i] / g, r: r[i]})), {look}), left: res.left}; }
    if (!held.H.length) return {error: `These have traded too briefly to measure: ${list(held.left)}. At least 126 days are needed.`};
    return {A: held};
  }
  // everything the screens share, worked out once; o = {conf, cut}
  function work(ctx, A, P, o) {
    const {R, IX, X, d} = ctx;
    const b = Float64Array.from(P.bench, (v, t) => Number.isFinite(v) ? v : d.rf[t]), bw = b.slice(A.a), gap = A.win.map((v, i) => v - bw[i]), cv = R.covOf([A.win, bw], 1);
    let bs = P.bench.findIndex(Number.isFinite); A.b = {full: b, from: bs, te: R.sd(gap) * Math.sqrt(252), beta: cv[0][1] / cv[1][1], corr: cv[0][1] / Math.sqrt(cv[0][0] * cv[1][1]), vol: Math.sqrt(cv[1][1] * 252), active: R.mean(gap) * 252};
    A.risk = {.95: R.atRisk(A.win, .95), .975: R.atRisk(A.win, .975), .99: R.atRisk(A.win, .99)}; A.rec = R.record(A.long, A.longRf); const f = Math.max(A.from, bs); A.recB = R.record(b.slice(f), d.rf.slice(f)); A.recSame = f === A.from ? A.rec : R.record(A.p.slice(f), d.rf.slice(f)); A.same = f;
    A.test = R.backtest(A.long); A.tail = R.tailShare(A, o.conf); A.meta = A.H.map(x => X[x.t]); A.days = R.sell(A, P.value, A.meta.map(m => m[7]));
    A.past = PAST.map(([n, a, z]) => { const i = IX.dates.findLastIndex(x => x <= a), j = IX.dates.findLastIndex(x => x <= z); return {n, i, j, ...R.replay(d, A, i, j), b: A.b.from <= i + 1 ? b.slice(i + 1, j + 1).reduce((g, v) => g * (1 + v), 1) - 1 : null}; });
    A.crash ||= R.crash(d, A); A.roll ||= R.rolling(A); if (A.H.length > 1) A.late ||= R.lately(A); const C = A.corr; A.groups = R.groups(C, o.cut).map(g => { const at = g.sort((a, b) => Math.abs(A.w[b]) - Math.abs(A.w[a])), ps = at.flatMap((i, x) => at.slice(x + 1).map(j => [i, j])), kinds = {}; at.forEach(i => { const k = A.meta[i][2]; kinds[k] = (kinds[k] || 0) + 1; }); const [k, n] = Object.entries(kinds).sort((a, b) => b[1] - a[1])[0], m = A.crash ? ps.filter(([i, j]) => A.crash.rough[i][j] != null) : [];
      return {at, name: at.length > 3 ? at.slice(0, 3).map(i => A.H[i].t).join(", ") + ` and ${at.length - 3} more` : at.map(i => A.H[i].t).join(", ").replace(/, ([^,]+)$/, " and $1"), kind: n === at.length ? k : n / at.length > .5 ? "Mostly " + k : "Mixed", w: R.sum(at.map(i => A.w[i])), gross: R.sum(at.map(i => Math.abs(A.w[i]))), risk: R.sum(at.map(i => A.share[i])), both: at.some(i => A.w[i] > 0) && at.some(i => A.w[i] < 0), usual: ps.length ? R.mean(ps.map(([i, j]) => C[i][j])) : null, rough: m.length ? R.mean(m.map(([i, j]) => A.crash.rough[i][j])) : null}; }).sort((a, b) => b.risk - a.risk);
    A.sect = {}; A.H.forEach((x, i) => { const m = A.meta[i], k = m[2]; (A.sect[k] ||= {w: 0, risk: 0, stock: 0}); A.sect[k].w += x.w; A.sect[k].risk += A.share[i]; if (m[4] === "stock") A.sect[k].stock += x.w; });
  }
  return {PAST, SHOCKS, MAX, squash, prepare, file, decode, holdings, measure, work};
})();
if (typeof module !== "undefined") module.exports = RISK_RUN;
