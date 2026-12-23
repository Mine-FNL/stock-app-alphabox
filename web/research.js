// The Research home and its tools, for web/index.html: the market at a glance, a screener over every company, a watchlist with notes,
// and the market's filings worth a look. Needs ui.js, and index.html's DATA, IX, LENS, to() and codes().
// Reads stock-data/ranks.json (every company's measures) and stock-data/performance.json (scripts/build_performance.py), which may be missing.
"use strict";
const RESEARCH = (() => {
  const SPAN = {"1M": "1 month", "3M": "3 months", "YTD": "This year", "1Y": "1 year"};
  let RK = null, PF = null, wRK = null, wPF = null, span = "3M";
  const loadRK = () => wRK ||= fetch(DATA + "ranks.json").then(r => { if (!r.ok) throw new Error(r.status); return r.json(); })
    .then(x => (RK = {...x, at: Object.fromEntries(x.cols.map((c, i) => [c, i])), by: new Map(x.rows.map(r => [r[0], r]))})).catch(e => { wRK = null; throw e; });
  const loadPF = () => wPF ||= fetch(DATA + "performance.json").then(r => r.ok ? r.json() : null).then(x => (PF = x)).catch(() => { wPF = null; return null; });
  const get = (r, k) => r[RK.at[k]];
  const today = () => { const t = new Date(); return `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, "0")}-${String(t.getDate()).padStart(2, "0")}`; };
  const lab = z => MON[z.slice(5, 7) - 1] + " " + z.slice(2, 4), colored = v => h("span", {class: tone(v)}, sgn(v));

  // the watchlist and notes, kept in this browser
  const WK = "research-watch", NK = "research-notes", SK = "research-screens";
  const read = k => { try { return JSON.parse(localStorage.getItem(k)); } catch { return null; } }, write = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} };
  const watch = () => read(WK) || [], notes = () => read(NK) || {}, saved = () => read(SK) || [];
  function star(t) {
    const b = h("button", {class: "icon", type: "button", style: "padding:0 12px", onclick: () => { const w = watch(), on = !w.includes(t); write(WK, on ? [t, ...w] : w.filter(x => x !== t)); paint(); }});
    const paint = () => { const on = watch().includes(t); b.textContent = on ? "★ On your watchlist" : "☆ Add to watchlist"; b.setAttribute("aria-pressed", String(on)); };
    paint(); return b;
  }
  function note(t) {
    const n = notes()[t], said = h("span", {class: "muted small", style: "align-self:center"}, n ? `Saved ${day(n.at)}` : ""); let wait = 0;
    const box_ = h("textarea", {placeholder: "Your thesis, open questions, what to check next.", "aria-label": `Your notes on ${t}`, style: "min-height:110px", oninput: () => { clearTimeout(wait); wait = setTimeout(() => {
      const all = notes(), v = box_.value.trim(); if (v) all[t] = {text: box_.value, at: today()}; else delete all[t]; write(NK, all); said.textContent = v ? "Saved" : ""; }, 400); }});
    box_.value = n ? n.text : "";
    return h("section", {class: "noprint"}, h("h2", {}, "Your notes"), box_, h("div", {class: "set"}, star(t), said), h("p", {class: "muted small"}, "Notes and the watchlist stay in this browser."));
  }

  // the market: the S&P 500, sectors and factors over a period, and how widely the year's gains are spread
  const ret = (v, k) => v[v.length - 1] / v[PF.from[k]] - 1;
  function market() {
    const out = h("section", {}), draw = () => {
      const k = span, a = PF.from[k], spy = ret(PF.spy, k), big = RK ? RK.rows.filter(r => get(r, "cap") >= 2e9) : [];
      const fac = Object.keys(LENS).map(z => PF.factors[z] && PF.factors[z].all && [z, ret(PF.factors[z].all.top, k) - ret(PF.factors[z].all.bottom, k)]).filter(Boolean).sort((x, y) => y[1] - x[1]);
      const sec = PF.sectors.map(x => [x, ret(x.v, k)]).sort((x, y) => y[1] - x[1]);
      const earn = big.filter(r => has(get(r, "ey"))), pe = earn.reduce((s, r) => s + get(r, "cap"), 0) / earn.reduce((s, r) => s + get(r, "cap") * get(r, "ey"), 0);
      const up = big.filter(r => has(get(r, "y1"))), ahead = up.filter(r => get(r, "y1") > 0).length / (up.length || 1);
      const seg = h("div", {class: "seg"}, Object.entries(SPAN).map(([z, n]) => h("button", {type: "button", "aria-pressed": String(z === k), onclick: () => { span = z; draw(); }}, n)));
      out.replaceChildren(h("h2", {}, `The market: the S&P 500 is ${spy >= 0 ? "up" : "down"} ${pct(Math.abs(spy), 1)} over ${k === "YTD" ? "this year" : SPAN[k].replace(/^1 /, "the last ")}`), seg,
        h("div", {class: "tiles"}, tile(sgn(spy), `S&P 500, ${SPAN[k].toLowerCase()}, with dividends`), sec.length && tile(sec[0][0].name, `best sector, ${sgn(sec[0][1])}`), sec.length && tile(sec[sec.length - 1][0].name, `worst sector, ${sgn(sec[sec.length - 1][1])}`),
          fac.length && tile(LENS[fac[0][0]][0], `factor doing best, ${pts(fac[0][1])}`), big.length && tile(pct(ahead, 0), `of companies over $2B are up over a year`), has(pe) && pe > 0 && tile(mult(pe, 1), "price to earnings, companies over $2B together")),
        h("div", {class: "two"},
          box(`S&P 500 since ${day(PF.dates[a])}`, null, chart({x: PF.dates.slice(a), lab: k === "1M" || k === "3M" ? z => +z.slice(8) + " " + MON[z.slice(5, 7) - 1] : lab, full: day, series: [{name: "S&P 500", v: PF.spy.slice(a).map(v => v / PF.spy[a] - 1), col: S1}], fmt: z => pct(z, 0), tip: z => sgn(z), zero: true, w: 560, name: "S&P 500 return over the period"})),
          box("Sectors", "weighted by market value", table(["", "Return", "Against the S&P 500"], sec.map(([x, v]) => [h("td", {class: "l"}, x.name), colored(v), h("td", {}, pts(v - spy))])))),
        fac.length > 0 && box("Factors", "the best-scoring fifth of companies over $2B less the worst fifth, picked each quarter from what was known then",
          table(["", "Best fifth less worst", ""], fac.map(([z, v]) => [h("td", {class: "l"}, LENS[z][0]), h("td", {class: tone(v)}, pts(v)), h("td", {class: "l muted small"}, v > 0 ? "working" : "not working")]))),
        h("p", {class: "more"}, h("a", {href: "rankings.html#perf"}, "Sectors, industries and factors in detail →")));
    };
    draw(); return out;
  }

  // the watchlist, with each company's scores and the start of its note
  function watchlist() {
    const w = watch().filter(t => RK ? RK.by.has(t) : row(t)), n = notes(), noted = Object.keys(n).filter(t => !w.includes(t) && (RK ? RK.by.has(t) : row(t)));
    const list = [...w, ...noted];
    if (!list.length) return [h("h2", {}, "Your watchlist"), h("p", {class: "muted"}, "Add a company with ☆ on its page, or write it a note, and it shows here.")];
    const L = Object.keys(LENS).slice(0, 4);
    return [h("h2", {}, `Your watchlist: ${list.length} compan${list.length === 1 ? "y" : "ies"}`), table(["Company", h("span", {class: "l"}, "Industry"), "Market value", "1 year", ...L.map(z => LENS[z][0]), h("span", {class: "l"}, "Your note")],
      list.map(t => { const r = RK && RK.by.get(t), x = row(t) || []; return [h("td", {class: "l"}, h("a", {href: to("des", "", t)}, t), w.includes(t) ? " ★" : ""), h("td", {class: "l small"}, r ? get(r, "industry") : x[2] || ""), usd(r ? get(r, "cap") : x[3]),
        r ? colored(get(r, "y1")) : "–", ...L.map(z => r && has(get(r, z + "_peer")) ? get(r, z + "_peer") : "–"), h("td", {class: "l small muted"}, n[t] ? n[t].text.slice(0, 90) + (n[t].text.length > 90 ? "…" : "") : "")]; })),
      h("p", {class: "muted small"}, "Scores are percentiles against the company's industry; 100 is best.")];
  }

  // the screener: any measure between two values, by sector, industry and size; the address holds the screen
  const UNIT = {pct: [100, "%"], pts: [100, "pts"], x: [1, "×"], score: [1, "0 to 100"], usd: [1e9, "$B"]};
  const measures = () => [["cap", "Market value", "usd"], ["y1", "Return over 1 year", "pct"], ...Object.keys(LENS).flatMap(z => [[z + "_peer", `${LENS[z][0]} score against its industry`, "score"], [z + "_all", `${LENS[z][0]} score against every company`, "score"]]),
    ...Object.entries(IX.metrics).filter(([k]) => RK.at[k] != null).map(([k, m]) => [k, m[1], m[2] in UNIT ? m[2] : "x"])];
  const PRESETS = [["Cheap and profitable", "f=ey:6:;roic:15:&c=2e9&o=ey"], ["Fast growing", "f=rev_g:25:;opm:10:&c=1e9&o=rev_g"], ["High dividend", "f=divy:4:&c=2e9&o=divy"],
    ["Buying back shares", "f=bby:4:&c=2e9&o=bby"], ["Strong momentum", "f=mom12:40:&c=2e9&o=mom12"], ["Quality at a fair price", "f=quality_peer:80:;value_peer:50:&c=5e9&o=quality_peer"]];
  const parse = q => { const p = new URLSearchParams(q); return {f: (p.get("f") || "").split(";").filter(Boolean).map(x => { const [k, lo, hi] = x.split(":"); return [k, lo ?? "", hi ?? ""]; }), s: p.get("s") || "", i: p.get("i") || "", c: +(p.get("c") || 1e9), o: p.get("o") || "cap", d: p.get("d") !== "0"}; };
  const unparse = S => { const p = new URLSearchParams(); if (S.f.length) p.set("f", S.f.map(x => x.join(":")).join(";")); if (S.s) p.set("s", S.s); if (S.i) p.set("i", S.i); p.set("c", S.c); p.set("o", S.o); if (!S.d) p.set("d", "0"); return p.toString(); };
  function screener(q) {
    const S = parse(q), out = h("div", {}), res = h("div", {}); let M = [], byK = {};
    const fmt = (k, v) => { const u = byK[k][2]; return u === "usd" ? usd(v) : u === "score" ? (has(v) ? String(v) : "–") : FMT[u] ? FMT[u](v) : num(v); };
    const keep = () => history.replaceState(null, "", "#:screen?" + unparse(S));
    const results = () => {
      const raw = (k, v) => v === "" || !isFinite(+v) ? null : +v * {pct: .01, pts: .01, usd: 1e9}[byK[k][2]] || +v, lim = S.f.map(([k, lo, hi]) => [k, raw(k, lo), raw(k, hi)]);
      const hit = RK.rows.filter(r => get(r, "cap") >= S.c && (!S.s || get(r, "sector") === S.s) && (!S.i || get(r, "industry") === S.i) && lim.every(([k, lo, hi]) => { const v = get(r, k); return has(v) && (lo == null || v >= lo) && (hi == null || v <= hi); }));
      hit.sort((a, b) => { const x = get(a, S.o), y = get(b, S.o); return !has(x) ? 1 : !has(y) ? -1 : S.d ? y - x : x - y; });
      const cols = [...new Set([...S.f.map(x => x[0]), S.o].filter(k => k !== "cap"))];
      const head = (k, n) => { const e = h("th", {}, h("button", {type: "button", class: "sort", onclick: () => { S.d = S.o === k ? !S.d : true; S.o = k; keep(); results(); }}, n + (S.o === k ? (S.d ? " ↓" : " ↑") : ""))); return e; };
      res.replaceChildren(h("p", {class: "muted"}, `${hit.length.toLocaleString("en-US")} compan${hit.length === 1 ? "y matches" : "ies match"}${hit.length > 200 ? "; the first 200 are shown" : ""}.`),
        h("div", {class: "scroll"}, h("table", {}, h("thead", {}, h("tr", {}, h("th", {class: "l"}, "Company"), h("th", {class: "l"}, "Industry"), head("cap", "Market value"), ...cols.map(k => head(k, byK[k][1])))),
          h("tbody", {}, hit.slice(0, 200).map(r => h("tr", {}, h("td", {class: "l"}, h("a", {href: to("des", "", get(r, "t"))}, get(r, "t")), h("span", {class: "muted small"}, " " + get(r, "name"))), h("td", {class: "l small"}, get(r, "industry")), h("td", {}, usd(get(r, "cap"))), ...cols.map(k => h("td", {}, fmt(k, get(r, k)))))))))) ;
    };
    const draw = () => {
      const secs = [...new Set(RK.rows.map(r => get(r, "sector")).filter(Boolean))].sort(), inds = [...new Set(RK.rows.filter(r => !S.s || get(r, "sector") === S.s).map(r => get(r, "industry")).filter(Boolean))].sort();
      const sel = (label, v, opts, set) => { const e = h("select", {onchange: ev => { set(ev.target.value); keep(); draw(); }}, opts.map(([x, n]) => h("option", {value: x}, n))); e.value = v; return h("label", {}, label, e); };
      const rows = S.f.map((x, j) => { const [k] = x, u = UNIT[byK[k][2]][1]; const inp = (i, ph) => h("input", {class: "field", inputmode: "decimal", style: "width:110px", placeholder: ph, value: x[i], "aria-label": `${byK[k][1]}, ${ph}`, oninput: e => { x[i] = e.target.value.trim(); keep(); results(); }});
        return h("div", {class: "set"}, sel("Measure", k, M.map(m => [m[0], m[1]]), v => { x[0] = v; x[1] = x[2] = ""; }), h("label", {}, `At least${u ? ", " + u.trim() : ""}`, inp(1, "any")), h("label", {}, `At most${u ? ", " + u.trim() : ""}`, inp(2, "any")),
          h("button", {class: "btn", type: "button", style: "align-self:end", "aria-label": "Remove this measure", onclick: () => { S.f.splice(j, 1); keep(); draw(); }}, "×")); });
      const name = h("input", {class: "field", placeholder: "Name this screen", "aria-label": "Screen name", style: "width:200px"});
      const mine = saved();
      out.replaceChildren(h("h1", {}, "Screener"), h("p", {class: "muted"}, "Find companies by any measure. The address holds the screen, so it can be bookmarked or shared."),
        h("div", {class: "chips"}, h("span", {class: "muted small", style: "align-self:center"}, "Start from"), PRESETS.map(([n, p]) => h("a", {href: "#:screen?" + p}, n)), mine.map(([n, p], j) => h("span", {class: "saved"}, h("a", {href: "#:screen?" + p}, "★ " + n), h("button", {type: "button", class: "x", "aria-label": `Delete the screen ${n}`, onclick: () => { write(SK, mine.filter((_, z) => z !== j)); draw(); }}, "×")))),
        h("div", {class: "set"}, sel("Sector", S.s, [["", "All sectors"], ...secs.map(x => [x, x])], v => { S.s = v; S.i = ""; }), sel("Industry", S.i, [["", "All industries"], ...inds.map(x => [x, x])], v => { S.i = v; }),
          sel("Market value", String(S.c), [[1e8, "Over $100M"], [3e8, "Over $300M"], [1e9, "Over $1B"], [2e9, "Over $2B"], [1e10, "Over $10B"], [5e10, "Over $50B"]].map(([v, n]) => [String(v), n]), v => { S.c = +v; })),
        ...rows, h("div", {class: "set"}, h("button", {class: "btn", type: "button", onclick: () => { S.f.push([M.find(m => !S.f.some(x => x[0] === m[0]) && m[0] !== "cap")[0], "", ""]); keep(); draw(); }}, "+ Add a measure"),
          name, h("button", {class: "btn", type: "button", onclick: () => { const n = name.value.trim() || `Screen ${mine.length + 1}`; write(SK, [...mine.filter(x => x[0] !== n), [n, unparse(S)]]); draw(); }}, "Save screen")),
        res);
      results();
    };
    document.title = "Screener · " + APP;
    loadRK().then(() => { M = measures(); byK = Object.fromEntries(M.map(m => [m[0], m])); S.f = S.f.filter(([k]) => byK[k]); if (!byK[S.o]) S.o = "cap"; draw(); }).catch(() => out.replaceChildren(h("h1", {}, "Screener"), h("p", {}, "Couldn't load the companies. Reload the page to try again.")));
    out.append(h("p", {class: "muted"}, "Loading every company…")); return out;
  }

  // the market's filings worth a look, from index.json
  function filed() {
    const N = IX.notable || []; if (!N.length) return [];
    const FORM = {"8-K": "8-K", "13G": "Schedule 13G", "13D": "Schedule 13D", NT: "Late filing notice", TO: "Tender offer"}, list = h("div", {});
    const KINDS = [["All", () => true], ["Bad news", r => r[2] === "8-K" && r[3].some(w => !/^(Change of control|Signed|Completed|Change of directors|Regulation FD|Results|Shareholder vote|Other event)/.test(w)) || r[2] === "NT"], ["Activist stakes", r => r[2] === "13D"], ["Deals", r => r[2] === "TO" || r[3].includes("Change of control")]];
    let kind = 0; const seg = h("div", {class: "seg"});
    const draw = all => { const M = N.filter(KINDS[kind][1]); seg.replaceChildren(...KINDS.map(([n, fn], i) => h("button", {type: "button", "aria-pressed": String(i === kind), onclick: () => { kind = i; draw(false); }}, `${n} (${N.filter(fn).length})`))); list.replaceChildren(table(["Filed", h("span", {class: "l"}, "Company"), h("span", {class: "l"}, "Form"), h("span", {class: "l"}, "What it reported")], (all ? M : M.slice(0, 15)).map(([d, t, f, w]) =>
      [day(d), h("td", {class: "l"}, h("a", {href: to("cf", "", t)}, t), h("span", {class: "muted small"}, " " + ((row(t) || [])[1] || ""))), h("td", {class: "l"}, FORM[f] || f), h("td", {class: "w l"}, w.join(", "))])),
      !all && M.length > 15 ? h("p", {}, h("button", {class: "btn", type: "button", onclick: () => draw(true)}, `Show all ${M.length}`)) : ""); };
    draw(false);
    return [h("h2", {}, "Filings worth a look"), h("p", {class: "muted small"}, "The last 45 days, at companies worth over $300M: bad-news types, activist stakes (13D), late reports, tender offers and changes of control."), seg, list];
  }

  function home() {
    const r = recent().filter(row), list_ = r.length ? r : ["AAPL", "NVDA", "JPM", "COST", "XOM"], top = h("div", {}), rest = h("div", {});
    const fill = () => { top.replaceChildren(...(PF ? [market()] : [])); rest.replaceChildren(...watchlist(),
      h("h2", {}, "Screens"), h("div", {class: "chips"}, PRESETS.map(([n, p]) => h("a", {href: "#:screen?" + p}, n)), saved().map(([n, p]) => h("a", {href: "#:screen?" + p}, "★ " + n)), h("a", {href: "#:screen?c=2e9&o=cap"}, "Build your own →")),
      ...filed(), h("h2", {}, "Company screens"), h("p", {class: "muted small"}, "Type a ticker in the box above, then one of these codes to open a screen."), codes()); };
    fill(); Promise.allSettled([loadRK(), loadPF()]).then(() => { if (!C && !location.hash.startsWith("#:")) fill(); });
    return [h("h1", {}, "Research"), h("div", {class: "chips"}, h("span", {class: "muted small", style: "align-self:center"}, r.length ? "Recent" : "Try"), ...list_.map(t => h("a", {href: to("des", "", t)}, t))), top, rest];
  }

  function route(hash) { if (hash.startsWith("#:screen")) return [screener(hash.slice(hash.indexOf("?") + 1 || hash.length))]; return null; }
  return {home, route, star, note, loadRK};
})();
