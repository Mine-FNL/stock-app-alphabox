// The Rankings page's Performance tab: which factors, sectors and industries have been doing well, from stock-data/performance.json
// (scripts/build_performance.py). Needs ui.js. PERFORMANCE.draw fills the page; the address holds the view: #perf/against/period/show.
"use strict";
const PERFORMANCE = (() => {
  const SPAN = {"1M": "1 month", "3M": "3 months", "6M": "6 months", "YTD": "This year", "1Y": "1 year"}, OVER = {"1M": "the last month", "3M": "the last 3 months", "6M": "the last 6 months", "YTD": "this year", "1Y": "the last year"};
  const INK = ["var(--s1)", "var(--s2)", "var(--s3)", "#8e6cd1", "#c49a00", "#d6457a"], MOST = INK.length;
  let D = null, wait = null, chosen = {}, all = false, only = "";      // chosen: the rows on each chart, once the reader has picked some
  const load = () => wait ||= fetch("stock-data/performance.json").then(r => { if (!r.ok) throw new Error(r.status); return r.json(); }).then(x => D = x).catch(e => { wait = null; throw e; });
  const ret = (v, k) => v[v.length - 1] / v[D.from[k]] - 1, names = a => a.length > 1 ? a.slice(0, -1).join(", ") + " and " + a[a.length - 1] : a[0];
  // what one row did from the start of the period to day i: a factor is its best fifth less its worst, a group is itself, less the S&P 500 if asked
  const path = (row, k, less) => { const a = D.from[k], one = v => v.slice(a).map(x => x / v[a] - 1), y = one(row.v), z = row.w ? one(row.w) : less ? one(D.spy) : null; return z ? y.map((v, i) => v - z[i]) : y; };
  const value = (row, k, less) => ret(row.v, k) - (row.w ? ret(row.w, k) : less ? ret(D.spy, k) : 0);
  function heat(v, most) { const e = h("td", {}, sgn(v)); if (has(v)) e.style.background = `color-mix(in srgb, var(--${v < 0 ? "s2" : "s1"}) ${Math.round(Math.min(1, Math.abs(v) / most) * 45)}%, var(--card))`; return e; }

  function section(o, S, redraw) {           // one table, with the rows picked in it drawn above
    const rank = [...o.rows].sort((a, b) => value(b, S.k, S.less) - value(a, S.k, S.less)); if (!rank.length) return [h("h2", {}, o.name), h("p", {class: "muted"}, "Nothing to show.")];
    const pick = (chosen[o.key] || []).filter(n => rank.some(r => r.name === n)), on = pick.length ? pick : [...new Set([...rank.slice(0, 2), ...rank.slice(-2)].map(r => r.name))];
    const inks = new Map(on.map((n, i) => [n, INK[i]])), lines = on.map(n => rank.find(r => r.name === n)), a = D.from[S.k];
    const toggle = n => { chosen[o.key] = inks.has(n) ? on.filter(x => x !== n) : [...on, n].slice(-MOST); if (!chosen[o.key].length) delete chosen[o.key]; redraw(); };
    const series = lines.map(r => ({name: r.name, v: path(r, S.k, S.less), col: inks.get(r.name)})); if (!o.gap && !S.less) series.push({name: "S&P 500", v: path({v: D.spy}, S.k), col: "var(--muted)"});
    const shown = o.brief && !all && rank.length > 20 ? [...rank.slice(0, 10), ...rank.slice(-10)] : rank, most = Math.max(.02, ...o.rows.flatMap(r => Object.keys(SPAN).map(k => Math.abs(value(r, k, S.less)))).sort((x, y) => x - y).slice(0, Math.ceil(o.rows.length * 5 * .95)));
    const spy = !o.gap && !S.less && h("tr", {class: "me"}, h("td", {}, "S&P 500 (SPY)"), Object.keys(SPAN).map(k => heat(ret(D.spy, k), most)), o.extra.map(() => h("td", {}, "")));
    const row = r => h("tr", {}, h("td", {}, h("button", {type: "button", class: "pf-pick", "aria-pressed": String(inks.has(r.name)), "aria-label": `${r.name} on the chart`, title: inks.has(r.name) ? "Take off the chart" : "Add to the chart", style: inks.has(r.name) ? `background:${inks.get(r.name)};border-color:${inks.get(r.name)}` : null, onclick: () => toggle(r.name)}), r.href ? h("a", {href: r.href}, r.name) : r.name), Object.keys(SPAN).map(k => heat(value(r, k, S.less), most)), o.extra.map(([, f]) => h("td", {}, f(r))));
    const i = shown.findIndex((r, j) => j && rank.indexOf(r) !== rank.indexOf(shown[j - 1]) + 1);
    const body = shown.flatMap((r, j) => [j === i && h("tr", {}, h("td", {colspan: 6 + o.extra.length, class: "muted small"}, `${rank.length - shown.length} in between`)), row(r)]);
    return [h("h2", {}, o.title(rank)), h("p", {class: "muted small"}, o.about),
      h("div", {class: "box"}, chart({x: D.dates.slice(a), lab: day => day.slice(8) * 1 + " " + MON[day.slice(5, 7) - 1], full: day, w: 900, h: 250, series, fmt: v => sgn(v), tick: v => sgn(v, Math.abs(v * 100) % 1 ? 1 : 0), zero: true, name: `${o.name} over ${OVER[S.k]}`})),
      h("div", {class: "scroll"}, h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, o.name), Object.entries(SPAN).map(([k, n]) => h("th", {"aria-sort": k === S.k ? "descending" : null}, h("button", {type: "button", onclick: () => S.go({k})}, n + (k === S.k ? " ↓" : "")))), o.extra.map(([n]) => h("th", {}, n)))), h("tbody", {}, [spy, ...body].filter(Boolean)))),
      o.brief && rank.length > 20 && h("button", {class: "btn", type: "button", onclick: () => { all = !all; redraw(); }}, all ? "Show the best and worst 10" : `Show all ${rank.length}`), how(...o.how)];
  }

  function page(lenses, link) {
    const [, vs_, k_, show] = location.hash.slice(1).split("/"), S = {vs: vs_ === "peer" ? "peer" : "all", k: SPAN[k_] ? k_ : "3M", less: show === "less"}, redraw = () => { const y = scrollY; page(lenses, link); scrollTo(0, y); };
    S.go = o => { const n = {...S, ...o}; location.hash = `#perf/${n.vs}/${n.k}/${n.less ? "less" : "return"}`; };
    const over = OVER[S.k], factors = Object.entries(D.factors).map(([z, x]) => ({name: z === "all" ? "All six together" : lenses[z][0], v: x[S.vs].top, w: x[S.vs].bottom, n: x[S.vs].n, href: link({lens: z, vs: S.vs, col: "score", dir: "down"})}));
    const sectors = D.sectors.map(g => ({...g, href: link({lens: "all", sector: g.name, col: "score", dir: "down"})})), industries = D.industries.filter(g => !only || g.sector === only);
    const best = (rows, less) => [...rows].sort((a, b) => value(b, S.k, less) - value(a, S.k, less)), F = best(factors.filter(f => f.name !== "All six together")), G = best(sectors);
    const select = (label, now, opts, fn) => { const e = h("select", {onchange: ev => fn(ev.target.value)}, opts.map(([v, n]) => h("option", {value: v}, n))); e.value = now; return h("label", {}, label, e); };
    const groupCols = [["Typical company", r => sgn(r.mid[S.k])], ["Ahead of the S&P 500", r => pct(r.ahead[S.k], 0)], ["Companies", r => r.n], ["Largest", r => `${r.big[0]} ${pct(r.big[1], 0)}`]];
    const groupHow = ["Each group is weighted by market value, reset every quarter, dividends included. One giant can carry a group, so Typical company gives the middle company's return, and Ahead of the S&P 500 the share of companies that beat it, both over the period picked.", "Blue is up and orange is down. Press the square beside a name to put it on the chart or take it off, up to six at once."];
    const biased = "Only companies still listed today are in the data. Ones since bought out or delisted are missing, which can flatter or hurt any row.";
    document.title = "Performance · " + APP;
    $("page").replaceChildren(...[h("h1", {}, `${F[0].name} and ${G[0].name} have led over ${over}`), h("p", {class: "muted"}, `Weakest: ${F[F.length - 1].name} among factors, ${G[G.length - 1].name} among sectors. The S&P 500 returned ${sgn(ret(D.spy, S.k))}. Prices to ${day(D.dates[D.dates.length - 1])}.`),
      h("div", {class: "set"}, select("Period", S.k, Object.entries(SPAN), k => S.go({k})), select("Sectors and industries show", S.less ? "less" : "return", [["return", "Return"], ["less", "Return less the S&P 500's"]], v => S.go({less: v === "less"})), select("Factors scored against", S.vs, [["all", "The whole market"], ["peer", "Its own industry or sector"]], vs => S.go({vs}))),
      ...section({key: "factors", name: "Factors", rows: factors, gap: true, title: r => { const up = r.filter(x => x.name !== "All six together" && value(x, S.k) > 0); return up.length ? `${up.length} of 6 factors paid off over ${over}: ${names(up.map(x => x.name))}` : `No factor paid off over ${over}`; },
        about: "Did companies that score well beat those that score badly? Each figure is the best-scoring fifth's return less the worst-scoring fifth's, in percentage points.",
        extra: [["Best fifth", r => sgn(ret(r.v, S.k))], ["Worst fifth", r => sgn(ret(r.w, S.k))], ["Companies in each", r => r.n]],
        how: [`Above zero, high scores were rewarded; below zero, punished. Companies over ${usd(D.floor)}, in equal amounts. The fifths are picked each quarter from what was public the evening before, then held from the next close, so nothing is chosen with hindsight. Last picked with data to ${day(D.formed[D.formed.length - 1])}.`, "Trading costs aren't counted. " + biased]}, S, redraw),
      ...section({key: "sectors", name: "Sectors", rows: sectors, title: r => `${r[0].name} is the strongest sector, ${r[r.length - 1].name} the weakest`, about: "Which parts of the market have risen most? Total return of every company in the sector together.", extra: groupCols, how: [...groupHow, biased]}, S, redraw),
      ...section({key: "industries", name: "Industries", rows: industries, brief: true, title: r => `${r[0].name} leads ${only ? `within ${only}` : `${r.length} industries`}`, about: "The same, one level down. Small groups swing more.", extra: groupCols, how: [...groupHow, "Industries with fewer than 5 companies are left out. " + biased]}, S, redraw)].flat(3).filter(Boolean));
    const table = [...document.querySelectorAll("#page h2")].at(-1); table.after(h("div", {class: "set"}, select("Sector", only, [["", "Every sector"], ...D.sectors.map(g => [g.name, g.name])], v => { only = v; delete chosen.industries; redraw(); })));
  }
  const draw = (lenses, link) => D ? page(lenses, link) : load().then(() => { if (/^#perf/.test(location.hash)) page(lenses, link); }).catch(e => { console.error(e); $("page").replaceChildren(h("h1", {}, "Performance"), h("p", {}, "Couldn't load the returns. Reload the page to try again.")); });
  return {draw};
})();
