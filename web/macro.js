// Macro: the economy's prices as large funds trade them (rates, credit, the dollar, oil, gold, inflation expectations), and how US
// stocks move with them. The page (macro.html) and each company's Macro tab (company.html) both read the Portfolio Risk data already
// served (risk-data/: daily total returns of every listed stock and ~120 funds since 2007, in bundles; risk-run.js finds and decodes
// them, risk-math.js does the regressions), so this adds no file and no build step. The macro ideas are measured by funds, not by
// official figures (yields, CPI): those would need a new source. It describes how prices have moved together; it is not a signal.
// The sums are MACRO.math, tested against numpy (tests/test_macro_math.py).
"use strict";
const MACRO = (() => {
  // each macro idea, as funds: [name, what a rise means, funds and signs]; a rise in "Rates rising" is a fall in Treasury bond prices
  const IDEAS = [
    ["Market", "US stocks rose (the S&P 500 fund)", {SPY: 1}],
    ["Rates rising", "7-10 year Treasury bonds fell, so their yields rose (IEF, flipped)", {IEF: -1}],
    ["Credit worries", "high-yield bonds lost ground to Treasuries (HYG against IEF, flipped)", {HYG: -1, IEF: 1}],
    ["Dollar", "the dollar rose against other currencies (UUP)", {UUP: 1}],
    ["Oil", "oil rose (USO)", {USO: 1}],
    ["Gold", "gold rose (GLD)", {GLD: 1}],
    ["Inflation expected", "inflation-protected bonds beat ordinary ones (TIP against IEF)", {TIP: 1, IEF: -1}]];
  const SECTORS = {"Technology": "XLK", "Healthcare": "XLV", "Financial Services": "XLF", "Consumer Cyclical": "XLY", "Industrials": "XLI", "Communication Services": "XLC",
                   "Consumer Defensive": "XLP", "Energy": "XLE", "Basic Materials": "XLB", "Real Estate": "XLRE", "Utilities": "XLU"};
  const STYLES = {IWM: "Small companies", IWD: "Value", IWF: "Growth", MTUM: "Momentum", QUAL: "Quality", USMV: "Low volatility"};
  const WEEKS = 52;

  // ---- the sums
  // a date YYYYMMDD -> its week (the Monday, as YYYYMMDD) or month (YYYYMM)
  function weekOf(d) { const t = Date.UTC(+d.slice(0, 4), +d.slice(4, 6) - 1, +d.slice(6, 8)), w = new Date(t - ((new Date(t).getUTCDay() + 6) % 7) * 864e5); return w.toISOString().slice(0, 10).replace(/-/g, ""); }
  const monthOf = d => d.slice(0, 6);
  // daily returns on a calendar -> compounded per week or month; a period with a missing day is NaN, and so is one with no days
  function periods(dates, r, by = weekOf) {
    const keys = [], v = []; let k = null, g = 1, bad = false;
    for (let i = 0; i < dates.length; i++) {
      const p = by(dates[i]);
      if (p !== k) { if (k !== null) v.push(bad ? NaN : g - 1); keys.push(p); k = p; g = 1; bad = false; }
      if (Number.isFinite(r[i])) g *= 1 + r[i]; else bad = true;
    }
    if (k !== null) v.push(bad ? NaN : g - 1);
    return {keys, v: Float64Array.from(v)};
  }
  // the macro ideas from period returns of the funds ({ticker: Float64Array}, one calendar): sums of signed fund returns
  function ideas(P) { return IDEAS.map(([name, , mix]) => [name, Float64Array.from(P.SPY, (_, i) => Object.entries(mix).reduce((s, [t, w]) => s + w * P[t][i], 0))]); }
  // y on the ideas over the last n periods where everything has a value; `typical` is the effect of a typical month's move in each
  // idea (its weekly or monthly standard deviation, scaled to a month), the beta times that
  function exposures(R, y, F, n, perYear = 52) {
    const ok = []; for (let i = 0; i < y.length; i++) if (Number.isFinite(y[i]) && F.every(([, f]) => Number.isFinite(f[i]))) ok.push(i);
    const at = ok.slice(-n); if (at.length < 30) return null;
    const Y = Float64Array.from(at, i => y[i]), X = F.map(([, f]) => Float64Array.from(at, i => f[i])), fit = R.ols(Y, X); if (!fit) return null;
    const month = Math.sqrt(perYear / 12);
    return {names: F.map(([nm]) => nm), b: Array.from(fit.b), t: Array.from(fit.t), r2: fit.r2, n: at.length, from: at[0], to: at[at.length - 1],
            typical: X.map((x, j) => fit.b[j] * R.sd(x) * month), move: X.map(x => R.sd(x) * month)};
  }
  // one idea's effect through time: exposures over each window of `win` periods, every `step`
  function through(R, y, F, j, win = WEEKS, step = 1) {
    const out = [];
    for (let e = win; e <= y.length; e += step) { const x = exposures(R, y.slice(0, e), F.map(([nm, f]) => [nm, f.slice(0, e)]), win); out.push([e - 1, x ? x.typical[j] : null]); }
    return out;
  }
  // average monthly return of each outcome in months when a condition's past 6 months (to that month) were up or down
  function regimes(cond, outcomes, look = 6) {
    const n = cond.length, state = new Array(n).fill(null);
    for (let i = look - 1; i < n; i++) { let g = 1, ok = true; for (let k = i - look + 1; k <= i; k++) { if (!Number.isFinite(cond[k])) ok = false; g *= 1 + cond[k]; } if (ok) state[i] = g > 1; }
    return {up: state.filter(s => s === true).length, down: state.filter(s => s === false).length,
            avg: outcomes.map(o => [true, false].map(s => { let t = 0, c = 0; for (let i = 0; i < n; i++) if (state[i] === s && Number.isFinite(o[i])) { t += o[i]; c++; } return c ? t / c : null; }))};
  }
  // a fund's move over the last k days (compounded), and how big that is against its usual k-day move
  function move(r, k) {
    const live = Array.from(r).filter(Number.isFinite); if (live.length < k + 60) return null;
    let g = 1; for (const x of live.slice(-k)) g *= 1 + x;
    const m = live.reduce((s, x) => s + x, 0) / live.length, sd = Math.sqrt(live.reduce((s, x) => s + (x - m) ** 2, 0) / (live.length - 1));
    return {v: g - 1, z: (g - 1) / (sd * Math.sqrt(k))};
  }
  const math = {weekOf, monthOf, periods, ideas, exposures, through, regimes, move, IDEAS, SECTORS, STYLES};

  // ---- loading (browser only)
  const RD = "risk-data/";
  const need = src => document.querySelector(`script[src="${src}"]`)?.done || (() => { const sc = document.createElement("script"); sc.src = src; const p = new Promise((ok, no) => { sc.onload = ok; sc.onerror = () => no(new Error(src)); }); sc.done = p; document.head.append(sc); return p; })();
  let IXP = null; const packs = new Map();
  const index = () => IXP ||= Promise.all([typeof RISK_RUN === "undefined" ? need("risk-run.js") : null, typeof RISK === "undefined" ? need("risk-math.js") : null])
    .then(() => fetch(RD + "index.json")).then(r => { if (!r.ok) throw new Error(r.status); return r.json(); }).catch(e => { IXP = null; throw e; });
  async function series(IX, tickers) {          // {ticker: daily returns on IX.dates}; a ticker not on file is left out
    const out = {};
    await Promise.all(tickers.map(async t => {
      if (!IX.assets.some(a => a[0] === t)) return;
      const f = RISK_RUN.file(IX, t), p = packs.get(f.path) || packs.set(f.path, fetch(RD + f.path).then(r => { if (!r.ok) throw new Error(r.status); return r.json(); })).get(f.path);
      const j = await p, raw = f.key ? j[f.key] : j; if (raw) out[t] = RISK_RUN.decode({IX}, raw);
    }));
    return out;
  }
  const dates = IX => IX.dates;
  const IDEA_FUNDS = [...new Set(IDEAS.flatMap(([, , m]) => Object.keys(m)))];

  // ---- drawing helpers
  const fill = (v, most) => has(v) ? `color-mix(in srgb, var(--${v < 0 ? "s2" : "s1"}) ${Math.round(Math.min(1, Math.abs(v) / most) * 55)}%, var(--card))` : null;
  const cell = (v, most, text, title, t) => { const e = h("td", {title}, text); const c = fill(has(t) ? v * Math.min(1, Math.abs(t) / 2) ** 2 : v, most); if (c) e.style.background = c; return e; };
  const sure = t => !has(t) ? "–" : Math.abs(t) >= 3 ? "clear" : Math.abs(t) >= 2 ? "likely" : "unclear";
  const ymd = d => `${d.slice(0, 4)}-${d.slice(4, 6)}-${d.slice(6, 8)}`;
  function weekly(IX, S, list) { const P = {}; let keys = null; for (const t of list) { if (!S[t]) return null; const p = periods(dates(IX), S[t]); P[t] = p.v; keys = p.keys; } return {P, keys}; }

  // ---- the page
  const DASH = [["Interest rates", "Bond funds fall when rates rise.", [["SHY", "1-3 year Treasuries"], ["IEF", "7-10 year Treasuries"], ["TLT", "20+ year Treasuries"]]],
    ["Credit", "Riskier bonds against safe ones: a fall means lenders are more worried.", [["HYG/IEF", "High-yield bonds against Treasuries"], ["LQD/IEF", "Company bonds against Treasuries"]]],
    ["Dollar and currencies", "The dollar against a basket, and two currencies against the dollar.", [["UUP", "US dollar"], ["FXE", "Euro"], ["FXY", "Japanese yen"]]],
    ["Commodities", "Prices of oil, gold and copper, as funds hold them.", [["USO", "Oil"], ["GLD", "Gold"], ["CPER", "Copper"]]],
    ["Stocks around the world", "US stocks against the rest of the rich world and emerging markets.", [["SPY", "S&P 500"], ["EFA", "Developed markets"], ["EEM", "Emerging markets"]]],
    ["Fear", "A fund that rises when traders pay up for protection against falls.", [["VXX", "Stock market fear (VIX futures)"]]]];
  const ratio = (S, a, b) => S[a] && S[b] ? Float64Array.from(S[a], (x, i) => (1 + x) / (1 + S[b][i]) - 1) : null;
  const pick = (S, t) => t.includes("/") ? ratio(S, ...t.split("/")) : S[t];

  async function page() {
    const P = $("page");
    P.replaceChildren(h("h1", {}, "Macro"), h("p", {class: "muted"}, "Loading the funds…"));
    let IX, S;
    try {
      IX = await index();
      S = await series(IX, [...new Set([...DASH.flatMap(([, , l]) => l.flatMap(([t]) => t.split("/"))), ...IDEA_FUNDS, ...Object.values(SECTORS), ...Object.keys(STYLES)])]);
    } catch (e) { console.error(e); P.replaceChildren(h("h1", {}, "Macro"), h("p", {}, "Couldn't load the fund prices. Reload the page to try again.")); return; }
    const D = dates(IX), last = D[D.length - 1];
    P.replaceChildren(h("h1", {}, "Macro"),
      h("p", {class: "lead"}, `Interest rates, credit, the dollar and commodities as large funds trade them, and how US stocks have moved with each. Prices to ${day(ymd(last))}.`),
      ...dashboard(IX, S), ...drivers(IX, S), ...regimesPart(IX, S),
      how("Each macro idea is measured by funds: rates by Treasury bond funds (a fall in their price is a rise in yields), credit by high-yield bonds against Treasuries, the dollar by UUP, oil by USO, gold by GLD, inflation expectations by inflation-protected bonds against ordinary ones. Returns include dividends.",
        "Sensitivities come from weekly returns: each fund's return against all the macro ideas at once, so each figure is what that idea added with the others held still. Standard errors allow for weeks that follow one another (Newey-West). This describes how prices have moved together; it is not a forecast or a signal."));
  }

  function dashboard(IX, S) {
    const K = [["1 day", 1], ["1 week", 5], ["1 month", 21], ["3 months", 63], ["1 year", 252]];
    const m = (t, k) => { const r = pick(S, t); return r ? move(r, k) : null; };
    const said = (k, z) => [["rates", "IEF", "fell", "rose"], ["credit worries", "HYG/IEF", "eased", "grew"], ["the dollar", "UUP", "rose", "fell"], ["oil", "USO", "rose", "fell"], ["gold", "GLD", "rose", "fell"], ["stocks", "SPY", "rose", "fell"]]
      .map(([nm, t, up, down]) => { const x = m(t, k); return x && Math.abs(x.z) >= z ? `${nm} ${x.v > 0 ? up : down}${Math.abs(x.z) >= 2 * z ? " sharply" : ""}` : null; }).filter(Boolean);
    const and = w => w.join(", ").replace(/, ([^,]+)$/, " and $1"), month = said(21, .75), week = said(5, 1);
    const head = (month.length ? "In the past month " + and(month) : "A quiet month for the economy's prices") + (week.length ? `; this past week ${and(week)}` : "");
    const rows = DASH.flatMap(([g, , list]) => list.map(([t, nm]) => [g, t, nm]));
    const tbl = table(["", h("span", {class: "l"}, "Fund"), ...K.map(k => k[0])], rows.map(([g, t, nm]) => [h("td", {class: "l"}, nm), h("td", {class: "l muted"}, t), ...K.map(([, k]) => { const x = m(t, k); return x ? cell(x.z, 2.5, sgn(x.v, k > 21 ? 0 : 1), `${nm}, ${k} days: ${sgn(x.v, 1)}, ${num(Math.abs(x.z), 1)} times its usual move`) : h("td", {}, "–"); })]));
    const charts = DASH.map(([g, line, list]) => {
      const live = list.filter(([t]) => pick(S, t)); if (!live.length) return null;
      const D = IX.dates, n = Math.min(252, D.length), at = D.length - n;
      const lines = live.map(([t, nm], i) => { const r = pick(S, t); let g0 = 100; return {name: nm, col: [S1, S2, S3][i], v: Array.from({length: n}, (_, k) => { const x = r[at + k]; if (k && Number.isFinite(x)) g0 *= 1 + x; return Number.isFinite(x) || k === 0 ? g0 : null; })}; });
      return box(g, line + " Each starts at 100 a year ago.", chart({x: D.slice(at).map(ymd), series: lines, fmt: v => num(v, 0), lab: d => MON[+d.slice(5, 7) - 1], full: day, w: 380, h: 210, name: g + ", a year, from 100"}));
    }).filter(Boolean);
    return [h("h2", {}, head + "."), h("p", {class: "muted"}, "Each fund's move, shaded by how big it is against its usual move over the same time: blue up, orange down."), tbl, h("div", {class: "grid3"}, charts)];
  }

  function drivers(IX, S) {
    const list = [["S&P 500", "SPY"], ...Object.entries(SECTORS).map(([s, t]) => [s, t]), ...Object.entries(STYLES).map(([t, s]) => [s, t])];
    const W = weekly(IX, S, [...IDEA_FUNDS, ...list.map(x => x[1]).filter(t => S[t])]); if (!W) return [];
    const F = ideas(W.P), names = F.map(f => f[0]);
    const draw = span => {
      const n = span === "1y" ? 52 : span === "3y" ? 156 : 1e9;
      const fits = list.map(([nm, t]) => { if (!S[t]) return [nm, t, null]; const own = t === "SPY" ? F.slice(1) : F; return [nm, t, exposures(RISK, W.P[t], own, n), own.map(f => f[0])]; });
      const most = Math.max(.005, ...fits.flatMap(([, , x, nn]) => x ? x.typical.filter((_, j) => nn[j] !== "Market").map(Math.abs) : []));
      const rate = fits.filter(([, t, x]) => x && t !== "SPY" && Object.values(SECTORS).includes(t)).map(([nm, , x, nn]) => [nm, x.typical[nn.indexOf("Rates rising")]]).sort((a, b) => a[1] - b[1]);
      const lead = rate.length ? `Rising rates have hurt ${rate[0][0]} and ${rate[1][0]} most, and helped ${rate[rate.length - 1][0]} most.` : "";
      return h("div", {}, h("p", {}, lead),
        table(["", ...names.map(nm => h("span", {title: IDEAS.find(i => i[0] === nm)[1]}, nm)), "Explained"], fits.map(([nm, t, x, nn]) => [h("td", {class: "l"}, nm, h("span", {class: "muted small"}, " " + t)),
          ...names.map(name => { const j = nn ? nn.indexOf(name) : -1; if (!x || j < 0) return h("td", {class: "muted"}, name === "Market" && t === "SPY" ? "" : "–");
            return name === "Market" ? h("td", {title: `Moves ${num(x.b[j])} times the market`}, num(x.b[j])) : cell(x.typical[j], most, sgn(x.typical[j], 1), `${nm}: ${sgn(x.typical[j], 1)} in a typical month of "${name}" (beta ${num(x.b[j], 2)}, t ${num(x.t[j], 1)}: ${sure(x.t[j])})`, x.t[j]); }),
          h("td", {}, x ? pct(x.r2, 0) : "–")])));
    };
    return [h("h2", {}, "What moves stocks"), h("p", {class: "muted"}, "How each sector and style moved in a typical month's move of each macro idea, with the others held still. Market is the beta to the S&P 500; Explained is how much of the weekly moves they account for together. Paler: less sure."),
      switcher([["3y", "3 years"], ["1y", "1 year"], ["all", "Since 2007"]], draw)];
  }

  function regimesPart(IX, S) {
    const D = dates(IX), mon = t => S[t] ? periods(D, S[t], monthOf).v : null;
    const out = [["S&P 500", "SPY"], ...Object.entries(SECTORS), ...Object.entries(STYLES).map(([t, s]) => [s, t])].filter(([, t]) => S[t]);
    const O = out.map(([, t]) => mon(t));
    const C = [["Rates", "rising", "falling", mon("IEF") && Float64Array.from(mon("IEF"), x => -x)], ["Dollar", "rising", "falling", mon("UUP")],
      ["Credit worries", "growing", "easing", mon("HYG") && mon("IEF") && Float64Array.from(mon("HYG"), (x, i) => mon("IEF")[i] - x)], ["Oil", "rising", "falling", mon("USO")]].filter(c => c[3]);
    const G = C.map(c => regimes(c[3], O)), most = Math.max(.005, ...G.flatMap(g => g.avg.flat().filter(has).map(Math.abs)));
    const head = h("thead", {}, h("tr", {}, h("th", {}, ""), C.map(c => h("th", {colspan: 2}, c[0]))), h("tr", {}, h("th", {}, ""), C.flatMap((c, i) => [h("th", {}, `${c[1]} (${G[i].up} mo)`), h("th", {}, `${c[2]} (${G[i].down} mo)`)])));
    const body = h("tbody", {}, out.map(([nm, t], r) => h("tr", {}, h("td", {class: "l"}, nm), G.flatMap((g, i) => g.avg[r].map((v, s) => cell(v, most, sgn(v, 1), `${nm} in months when ${C[i][0].toLowerCase()} had been ${s ? C[i][2] : C[i][1]} for 6 months: ${sgn(v, 2)} a month on average`))))));
    return [h("h2", {}, "In different conditions"), h("p", {class: "muted"}, "Average monthly return since 2007 in months when each macro idea had risen or fallen over the past 6 months. Past averages, not a forecast."),
      h("div", {class: "scroll heat"}, h("table", {}, head, body))];
  }

  // ---- a company's Macro tab
  function company(c) {
    const hold = h("div", {}, h("h2", {}, "Macro"), h("p", {class: "muted"}, "Working out how the share price has moved with the economy…"));
    (async () => {
      const IX = await index(), sector = SECTORS[c.sector];
      const S = await series(IX, [c.t, ...IDEA_FUNDS, ...(sector ? [sector] : [])]);
      if (!S[c.t]) { hold.replaceChildren(h("h2", {}, "Macro"), h("p", {class: "muted"}, "Too little price history on file for this company.")); return; }
      const W = weekly(IX, S, [c.t, ...IDEA_FUNDS, ...(sector && S[sector] ? [sector] : [])]);
      const F = ideas(W.P), names = F.map(f => f[0]);
      const draw = span => {
        const n = span === "1y" ? 52 : span === "3y" ? 156 : 1e9, x = exposures(RISK, W.P[c.t], F, n), sx = sector && W.P[sector] ? exposures(RISK, W.P[sector], F, n) : null;
        if (!x) return h("p", {class: "muted"}, "Too few weeks of prices for this span.");
        const j = x.typical.map((v, k) => [k, v]).filter(([k]) => names[k] !== "Market").sort((a, b) => Math.abs(b[1]) * Math.min(3, Math.abs(x.t[b[0]])) - Math.abs(a[1]) * Math.min(3, Math.abs(x.t[a[0]])))[0][0];
        const most = Math.max(.005, ...x.typical.filter((_, k) => names[k] !== "Market").map(Math.abs), ...(sx ? sx.typical.filter((_, k) => names[k] !== "Market").map(Math.abs) : []));
        return h("div", {}, h("p", {}, `Beyond the market, ${c.t} has moved most with ${names[j].toLowerCase()}: ${sgn(x.typical[j], 1)} in a typical month when ${IDEAS[j][1]}${Math.abs(x.t[j]) < 2 ? ", though that is unclear" : ""}. The market and these ideas together account for ${pct(x.r2, 0)} of its weekly moves.`),
          table(["", h("span", {class: "l"}, "When…"), c.t, "How sure", "Beta", sx ? `${c.sector} (${sector})` : null].filter(x => x !== null),
            names.map((nm, k) => [h("td", {class: "l"}, nm), h("td", {class: "l muted small"}, IDEAS[k][1]),
              nm === "Market" ? h("td", {}, num(x.b[k]) + "×") : cell(x.typical[k], most, sgn(x.typical[k], 1), `${sgn(x.typical[k], 2)} in a typical month's move of ${pct(x.move[k], 1)}`, x.t[k]),
              h("td", {class: "muted"}, sure(x.t[k])), h("td", {}, num(x.b[k])),
              sx ? (nm === "Market" ? h("td", {}, num(sx.b[k]) + "×") : cell(sx.typical[k], most, sgn(sx.typical[k], 1), `${c.sector}: ${sgn(sx.typical[k], 2)}`, sx.t[k])) : null].filter(Boolean))));
      };
      const D = dates(IX), wk = W.keys;
      const through_ = k => { const pts = through(RISK, W.P[c.t], F, k, WEEKS, 2); if (pts.length < 10) return h("p", {class: "muted small"}, "Too few weeks to draw this.");
        return chart({x: pts.map(([i]) => ymd(wk[i])), series: [{name: names[k], v: pts.map(p => p[1]), col: S1}], ref: ["No link", 0], fmt: v => sgn(v, 1), lab: d => d.slice(0, 4), full: d => "Year to " + day(d), w: 1100, h: 220, name: `Effect of ${names[k]} over time`}); };
      hold.replaceChildren(h("h2", {}, `Macro: how ${c.t} has moved with the economy`),
        h("p", {class: "muted"}, `Each figure is ${c.t}'s move in a typical month's move of that macro idea, with the others held still, from weekly returns${sector && S[sector] ? `, beside its sector fund's` : ""}. Market is the beta: how much it moves when US stocks move 1%.`),
        switcher([["3y", "3 years"], ["1y", "1 year"], ["all", "Since " + D[0].slice(0, 4)]], draw),
        h("div", {class: "box"}, h("h3", {}, "Is it stable?"), h("div", {class: "muted small"}, "The same figure over each past year: a line that crosses zero means the link comes and goes."),
          switcher(names.map((nm, k) => [String(k), nm]).filter(([, nm]) => nm !== "Market"), k => through_(+k))),
        how("A typical month's move is that macro idea's usual size over a month (its standard deviation). Rates rising is a fall in 7-10 year Treasury bond prices: a typical month is about a quarter of a point on their yield.",
          "How sure: clear when the estimate is at least three times its standard error, likely at two, unclear below that. Weekly returns with dividends, from the Portfolio risk data. Past links, not a forecast."));
    })().catch(e => { console.error(e); hold.replaceChildren(h("h2", {}, "Macro"), h("p", {class: "muted"}, "Couldn't load the prices. Reload the page to try again.")); });
    return hold;
  }
  return {page, company, math};
})();
if (typeof module !== "undefined") module.exports = MACRO.math;
