// The Market Overview (the home) and its tools: the market at a glance, a screener over every company, a watchlist with notes, companies side by side,
// and the market's filings worth a look. The home (index.html) shows them; company.html uses star(), note() and compareLink(). Needs ui.js and find.js.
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
    const b = h("button", {class: "act", type: "button", onclick: () => { const w = watch(), on = !w.includes(t); write(WK, on ? [t, ...w] : w.filter(x => x !== t)); paint(); }});
    const paint = () => { const on = watch().includes(t); b.replaceChildren(glyph("star"), on ? "On your watchlist" : "Add to watchlist"); b.setAttribute("aria-pressed", String(on)); };
    paint(); return b;
  }
  function note(t) {
    const n = notes()[t], said = h("span", {class: "muted small", style: "align-self:center"}, n ? `Saved ${day(n.at)}` : ""); let wait = 0;
    const box_ = h("textarea", {placeholder: "Your thesis, open questions, what to check next.", "aria-label": `Your notes on ${t}`, style: "min-height:110px", oninput: () => { clearTimeout(wait); wait = setTimeout(() => {
      const all = notes(), v = box_.value.trim(); if (v) all[t] = {text: box_.value, at: today()}; else delete all[t]; write(NK, all); said.textContent = v ? "Saved" : ""; }, 400); }});
    box_.value = n ? n.text : "";
    return h("section", {class: "noprint"}, h("h2", {}, "Your notes"), box_, h("div", {class: "set"}, star(t), C && C.t === t && compareLink(C), said), h("p", {class: "muted small"}, "Notes and the watchlist stay in this browser."));
  }

  // the market: the S&P 500, sectors and factors over a period, and how widely the year's gains are spread
  const ret = (v, k) => v[v.length - 1] / v[PF.from[k]] - 1;
  const metric = (label, value, detail) => h("div", {class: "metric"},
    h("div", {class: "metric-label"}, label), h("b", {}, value), h("div", {class: "metric-detail"}, detail));

  // The bars share a centre line and scale within their column. Keep the exact figure alongside.
  function barsFor(rows) {
    const max = Math.max(...rows.map(([, v]) => has(v) ? Math.abs(v) : 0)) || 1;
    return (v, text) => h("td", {class: tone(v)}, h("div", {class: "delta"},
      h("i", {"aria-hidden": "true", style: `--size:${tone(v) ? 50 * Math.abs(v) / max : 0}%`}), text));
  }

  function market() {
    const out = h("section", {class: "market"}), draw = () => {
      const k = span, a = PF.from[k], spy = ret(PF.spy, k), big = RK ? RK.rows.filter(r => get(r, "cap") >= 2e9) : [];
      const fac = Object.keys(LENS).map(z => PF.factors[z] && PF.factors[z].all && [z, ret(PF.factors[z].all.top, k) - ret(PF.factors[z].all.bottom, k)]).filter(Boolean).sort((x, y) => y[1] - x[1]);
      const sec = PF.sectors.map(x => [x, ret(x.v, k)]).sort((x, y) => y[1] - x[1]);
      const earn = big.filter(r => has(get(r, "ey"))), pe = earn.reduce((s, r) => s + get(r, "cap"), 0) / earn.reduce((s, r) => s + get(r, "cap") * get(r, "ey"), 0);
      const up = big.filter(r => has(get(r, "y1"))), ahead = up.filter(r => get(r, "y1") > 0).length / (up.length || 1);
      const seg = h("div", {class: "seg"}, Object.entries(SPAN).map(([z, n]) => h("button", {type: "button", "aria-pressed": String(z === k), onclick: () => { span = z; draw(); }}, n)));
      const sectorBar = barsFor(sec), factorBar = barsFor(fac);
      const more = h("p", {class: "more"}, h("a", {href: "rankings.html#perf"}, "Sectors, industries and factors in detail →"));
      out.replaceChildren(
        h("div", {class: "market-heading"}, h("h2", {}, "The market: the S&P 500 is ",
          h("strong", {class: tone(spy)}, `${spy >= 0 ? "up" : "down"} ${pct(Math.abs(spy), 1)}`),
          ` over ${k === "YTD" ? "this year" : SPAN[k].replace(/^1 /, "the last ")}`), seg),
        h("div", {class: "market-panels"},
          h("div", {class: "box market-chart feature"},
            h("div", {class: "index-summary"}, h("h3", {}, "S&P 500", h("span", {class: "muted"}, `Since ${day(PF.dates[a])}`)),
              h("div", {class: "index-return"}, h("b", {}, sgn(spy)), tone(spy) && h("span", {class: tone(spy)}, glyph(spy > 0 ? "rising" : "falling")),
                h("span", {class: "muted"}, `${SPAN[k]}, with dividends`))),
            PriceChart("SPY", {from: PF.dates[a], name: "S&P 500 fund (SPY)", small: true})),
          h("div", {class: "box sectors"}, h("h3", {}, "Sectors", h("span", {class: "muted"}, "Weighted by market value")),
            table(["Sector", "Return", "Against the S&P 500"], sec.map(([x, v]) => [h("span", {class: "sector-name"}, glyph(x.name), x.name), sectorBar(v, sgn(v)), pts(v - spy)])))),
        h("div", {class: "box metrics"},
          sec.length > 0 && metric("Best sector", colored(sec[0][1]), sec[0][0].name),
          sec.length > 0 && metric("Worst sector", colored(sec[sec.length - 1][1]), sec[sec.length - 1][0].name),
          fac.length > 0 && metric("Factor doing best", h("span", {class: tone(fac[0][1])}, pts(fac[0][1])), LENS[fac[0][0]][0]),
          big.length > 0 && metric("Up over a year", pct(ahead, 0), "of companies over $2B"),
          has(pe) && pe > 0 && metric("Price to earnings", mult(pe, 1), "companies over $2B together")),
        fac.length ? h("div", {class: "box factors"},
          h("div", {}, h("h3", {}, glyph("layers"), "Factors"), h("p", {class: "muted"}, "The best-scoring fifth of companies over $2B less the worst fifth, picked each quarter from what was known then.")),
          table(["Factor", "Best fifth less worst", ""], fac.map(([z, v]) => [LENS[z][0], factorBar(v, pts(v)), h("td", {}, h("span", {class: "badge " + (v > 0 ? "up" : "down")}, v > 0 ? "working" : "not working"))])),
          more) : more);
    };
    draw(); return out;
  }

  // the watchlist, with each company's scores and the start of its note
  function watchlist() {
    const w = watch().filter(t => RK ? RK.by.has(t) : row(t)), n = notes(), noted = Object.keys(n).filter(t => !w.includes(t) && (RK ? RK.by.has(t) : row(t)));
    const list = [...w, ...noted];
    if (!list.length) return [h("h2", {}, glyph("star"), "Your watchlist"), h("p", {class: "muted empty-watch"}, "Add a company with ☆ on its page, or write it a note, and it shows here.")];
    const L = Object.keys(LENS).slice(0, 4);
    return [h("h2", {}, glyph("star"), `Your watchlist: ${list.length} compan${list.length === 1 ? "y" : "ies"}`), table(["Company", h("span", {class: "l"}, "Industry"), "Market value", "1 year", ...L.map(z => LENS[z][0]), h("span", {class: "l"}, "Your note")],
      list.map(t => { const r = RK && RK.by.get(t), x = row(t) || []; return [h("td", {class: "l"}, h("a", {href: to("des", "", t)}, t), w.includes(t) ? " ★" : ""), h("td", {class: "l small"}, r ? get(r, "industry") : x[2] || ""), usd(r ? get(r, "cap") : x[3]),
        r ? colored(get(r, "y1")) : "–", ...L.map(z => r && has(get(r, z + "_peer")) ? get(r, z + "_peer") : "–"), h("td", {class: "l small muted"}, n[t] ? n[t].text.slice(0, 90) + (n[t].text.length > 90 ? "…" : "") : "")]; })),
      h("p", {class: "muted small"}, "Scores are percentiles against the company's industry; 100 is best. ", list.length > 1 ? h("a", {href: compareTo(list.slice(0, TMAX))}, `Compare ${list.length > TMAX ? `the first ${TMAX}` : "them"} side by side →`) : "")];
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
    const S = parse(q), out = h("div", {class: "screener"}), res = h("div", {class: "results"}); let M = [], byK = {};
    const fmt = (k, v) => { const u = byK[k][2]; return u === "usd" ? usd(v) : u === "score" ? (has(v) ? String(v) : "–") : FMT[u] ? FMT[u](v) : num(v); };
    const keep = () => history.replaceState(null, "", "#:screen?" + unparse(S));
    const results = () => {
      const raw = (k, v) => v === "" || !isFinite(+v) ? null : +v * {pct: .01, pts: .01, usd: 1e9}[byK[k][2]] || +v, lim = S.f.map(([k, lo, hi]) => [k, raw(k, lo), raw(k, hi)]);
      const hit = RK.rows.filter(r => get(r, "cap") >= S.c && (!S.s || get(r, "sector") === S.s) && (!S.i || get(r, "industry") === S.i) && lim.every(([k, lo, hi]) => { const v = get(r, k); return has(v) && (lo == null || v >= lo) && (hi == null || v <= hi); }));
      hit.sort((a, b) => { const x = get(a, S.o), y = get(b, S.o); return !has(x) ? 1 : !has(y) ? -1 : S.d ? y - x : x - y; });
      const cols = [...new Set([...S.f.map(x => x[0]), S.o].filter(k => k !== "cap"))];
      const head = (k, n) => { const e = h("th", {}, h("button", {type: "button", class: "sort", onclick: () => { S.d = S.o === k ? !S.d : true; S.o = k; keep(); results(); }}, n + (S.o === k ? (S.d ? " ↓" : " ↑") : ""))); return e; };
      res.replaceChildren(h("p", {class: "muted"}, `${hit.length.toLocaleString("en-US")} compan${hit.length === 1 ? "y matches" : "ies match"}${hit.length > 200 ? "; the first 200 are shown" : ""}. `, hit.length > 1 ? h("a", {href: compareTo(hit.slice(0, TMAX).map(r => get(r, "t")))}, `Compare the top ${Math.min(TMAX, hit.length)} side by side →`) : ""),
        h("div", {class: "scroll"}, h("table", {}, h("thead", {}, h("tr", {}, h("th", {class: "l"}, "Company"), h("th", {class: "l"}, "Industry"), head("cap", "Market value"), ...cols.map(k => head(k, byK[k][1])))),
          h("tbody", {}, hit.slice(0, 200).map(r => h("tr", {}, h("td", {class: "l"}, h("a", {href: to("des", "", get(r, "t"))}, get(r, "t")), h("span", {class: "muted small"}, " " + get(r, "name"))), h("td", {class: "l small"}, get(r, "industry")), h("td", {}, usd(get(r, "cap"))), ...cols.map(k => h("td", {}, fmt(k, get(r, k)))))))))) ;
    };
    const draw = () => {
      const secs = [...new Set(RK.rows.map(r => get(r, "sector")).filter(Boolean))].sort(), inds = [...new Set(RK.rows.filter(r => !S.s || get(r, "sector") === S.s).map(r => get(r, "industry")).filter(Boolean))].sort();
      const sel = (label, v, opts, set) => { const e = h("select", {onchange: ev => { set(ev.target.value); keep(); draw(); }}, opts.map(([x, n]) => h("option", {value: x}, n))); e.value = v; return h("label", {}, label, e); };
      const rows = S.f.map((x, j) => { const [k] = x, u = UNIT[byK[k][2]][1]; const inp = (i, ph) => h("input", {class: "field", inputmode: "decimal", placeholder: ph, value: x[i], "aria-label": `${byK[k][1]}, ${ph}`, oninput: e => { x[i] = e.target.value.trim(); keep(); results(); }});
        return h("div", {class: "set measure"}, sel("Measure", k, M.map(m => [m[0], m[1]]), v => { x[0] = v; x[1] = x[2] = ""; }), h("label", {}, `At least${u ? ", " + u.trim() : ""}`, inp(1, "any")), h("label", {}, `At most${u ? ", " + u.trim() : ""}`, inp(2, "any")),
          h("button", {class: "btn", type: "button", style: "align-self:end", "aria-label": "Remove this measure", onclick: () => { S.f.splice(j, 1); keep(); draw(); }}, "×")); });
      const name = h("input", {class: "field", placeholder: "Name this screen", "aria-label": "Screen name"});
      const mine = saved();
      out.replaceChildren(h("h1", {}, "Screener"), h("p", {class: "muted"}, "Find companies by any measure. The address holds the screen, so it can be bookmarked or shared."),
        h("div", {class: "chips"}, h("span", {class: "muted small", style: "align-self:center"}, "Start from"), PRESETS.map(([n, p]) => h("a", {href: "#:screen?" + p}, n)), mine.map(([n, p], j) => h("span", {class: "saved"}, h("a", {href: "#:screen?" + p}, "★ " + n), h("button", {type: "button", class: "x", "aria-label": `Delete the screen ${n}`, onclick: () => { write(SK, mine.filter((_, z) => z !== j)); draw(); }}, "×")))),
        h("div", {class: "box filters"}, h("div", {class: "set"}, sel("Sector", S.s, [["", "All sectors"], ...secs.map(x => [x, x])], v => { S.s = v; S.i = ""; }), sel("Industry", S.i, [["", "All industries"], ...inds.map(x => [x, x])], v => { S.i = v; }),
          sel("Market value", String(S.c), [[1e8, "Over $100M"], [3e8, "Over $300M"], [1e9, "Over $1B"], [2e9, "Over $2B"], [1e10, "Over $10B"], [5e10, "Over $50B"]].map(([v, n]) => [String(v), n]), v => { S.c = +v; })),
        ...rows, h("div", {class: "set actions"}, h("button", {class: "btn", type: "button", onclick: () => { S.f.push([M.find(m => !S.f.some(x => x[0] === m[0]) && m[0] !== "cap")[0], "", ""]); keep(); draw(); }}, "+ Add a measure"),
          name, h("button", {class: "btn main", type: "button", onclick: () => { const n = name.value.trim() || `Screen ${mine.length + 1}`; write(SK, [...mine.filter(x => x[0] !== n), [n, unparse(S)]]); draw(); }}, "Save screen"))),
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
    const FORM = {"8-K": "8-K", "6-K": "6-K", "13G": "Schedule 13G", "13D": "Schedule 13D", NT: "Late filing notice", TO: "Tender offer"}, list = h("div", {});
    const KINDS = [["All", () => true], ["Bad news", r => r[2] === "8-K" && r[3].some(w => !/^(Change of control|Signed|Completed|Change of directors|Regulation FD|Results|Shareholder vote|Other event)/.test(w)) || r[2] === "NT"], ["Activist stakes", r => r[2] === "13D"], ["Deals", r => r[2] === "TO" || r[3].includes("Change of control")]];
    let kind = 0; const seg = h("div", {class: "seg"});
    const draw = all => { const M = N.filter(KINDS[kind][1]); seg.replaceChildren(...KINDS.map(([n, fn], i) => h("button", {type: "button", "aria-pressed": String(i === kind), onclick: () => { kind = i; draw(false); }}, `${n} (${N.filter(fn).length})`))); list.replaceChildren(table(["Filed", h("span", {class: "l"}, "Company"), h("span", {class: "l"}, "Form"), h("span", {class: "l"}, "What it reported"), ""], (all ? M : M.slice(0, 15)).map(([d, t, f, w, url]) =>
      [day(d), h("td", {class: "l"}, h("a", {href: to("cf", "", t)}, t), h("span", {class: "muted small"}, " " + ((row(t) || [])[1] || ""))), h("td", {class: "l"}, FORM[f] || f), h("td", {class: "w l"}, w.join(", ")), h("td", {}, url ? h("a", {href: url, target: "_blank", rel: "noreferrer"}, "SEC ↗") : "")])),
      !all && M.length > 15 ? h("p", {}, h("button", {class: "btn", type: "button", onclick: () => draw(true)}, `Show all ${M.length}`)) : ""); };
    draw(false);
    return [h("h2", {}, glyph("report"), "Filings worth a look"), h("p", {class: "muted small"}, "The last 45 days, at companies worth over $300M: bad-news types, activist stakes (13D), late reports, tender offers and changes of control."), seg, list];
  }

  // options activity across the market, from index.json (scripts/build_options.py)
  function flowActivity() {
    const F = IX.flow; if (!F || !(F.stocks || []).length) return [];
    const unusual = F.unusual || [], big = F.contracts || [];
    let kind = unusual.length ? "unusual" : "premium"; const hold = h("div", {}), seg = h("div", {class: "seg"});
    const TABS = [["unusual", "Unusual contracts"], ["premium", "Largest premium"], ["stocks", "By company"]].filter(([k]) => k === "stocks" ? F.stocks.length : (k === "unusual" ? unusual.length : big.length));
    const draw = () => {
      seg.replaceChildren(...TABS.map(([k, n]) => h("button", {type: "button", "aria-pressed": String(kind === k), onclick: () => { kind = k; draw(); }}, n)));
      const contracts = kind === "unusual" ? unusual : big;
      if (kind === "stocks") {
        const rows = F.stocks.slice(0, 15).map(([t, cp, pp, cv, pv, pc, coi, poi]) => [h("td", {class: "l"}, h("a", {href: to("opt", "", t)}, t), h("span", {class: "muted small"}, " " + ((row(t) || [])[1] || ""))),
          usd(cp), usd(pp), num(cv, 0), num(pv, 0), has(pc) ? num(pc, 2) : "–", `${num(coi, 0)} / ${num(poi, 0)}`]);
        hold.replaceChildren(table([h("span", {class: "l"}, "Company"), "Call premium", "Put premium", "Call volume", "Put volume", "Put / call", "Open interest (call / put)"], rows),
          F.stocks.length > 15 ? h("p", {}, h("button", {class: "btn", type: "button", onclick: () => hold.replaceChildren(table([h("span", {class: "l"}, "Company"), "Call premium", "Put premium", "Call volume", "Put volume", "Put / call", "Open interest (call / put)"],
            F.stocks.map(([t, cp, pp, cv, pv, pc, coi, poi]) => [h("td", {class: "l"}, h("a", {href: to("opt", "", t)}, t), h("span", {class: "muted small"}, " " + ((row(t) || [])[1] || ""))), usd(cp), usd(pp), num(cv, 0), num(pv, 0), has(pc) ? num(pc, 2) : "–", `${num(coi, 0)} / ${num(poi, 0)}`])))}, `Show all ${F.stocks.length}`)) : "");
      } else {
        const rows = M => table([h("span", {class: "l"}, "Company"), "Expiry", h("span", {class: "l"}, "Type"), "Strike", "Price", "IV", "Volume", "Open interest", "Premium", "Vol / OI"],
          M.map(([t, d, ty, k, px, iv, vol, oi, prem, spot, dte, ratio]) => [h("td", {class: "l"}, h("a", {href: to("opt", "", t)}, t)), day(d), h("td", {class: "l " + (ty === "C" ? "up" : "down")}, ty === "C" ? "Call" : "Put"),
            num(k), "$" + num(px, 2), has(iv) ? pct(iv, 0) : "–", num(vol, 0), num(oi, 0), usd(prem), has(ratio) ? num(ratio, 1) + "×" : "–"]));
        hold.replaceChildren(rows(contracts.slice(0, 15)), contracts.length > 15 ? h("p", {}, h("button", {class: "btn", type: "button", onclick: () => hold.replaceChildren(rows(contracts))}, `Show all ${contracts.length}`)) : "");
      }
    };
    draw();
    return [h("h2", {}, "Options activity"), h("p", {class: "muted small"}, `Estimated premium traded at the latest quotes${F.at ? ` (${day(F.at)})` : ""} across ${F.n} liquid names. Premium is the midpoint price times volume; volume against open interest above one means more contracts changed hands than were open.`), seg, hold];
  }

  // insider buying across the market, from index.json (scripts/build_insiders.py)
  function bought() {
    const N = IX.insiders || []; if (!N.length) return [];
    return [h("h2", {}, "Insider buying, last 30 days"), h("p", {class: "muted small"}, "Directors, officers and holders of over 10% buying in the market, at companies worth over $300M. ★ means three or more of them bought within a month."),
      table(["Last buy", h("span", {class: "l"}, "Company"), "Insiders", "Dollars"], N.slice(0, 15).map(([t, n, v, d, many]) =>
        [day(d), h("td", {class: "l"}, h("a", {href: to("cf", "", t)}, t), h("span", {class: "muted small"}, " " + ((row(t) || [])[1] || "")), many ? " ★" : ""), n, usd(v)]))];
  }

  // dark pools and off-exchange trading across the market, from index.json (scripts/build_dark.py)
  function darkPools() {
    const N = IX.dark || [], M = IX.dark_market; if (!N.length) return [];
    return [h("h2", {}, "Dark pools and off-exchange trading"), h("p", {class: "muted small"}, `Share of all trading reported off-exchange${M && has(M.r20) ? ` (${pct(M.r20, 0)} across the market over the last 20 days)` : ""}, at companies worth over $300M. This includes dark pools and wholesalers' internalised orders.`),
      table([h("span", {class: "l"}, "Company"), "Off-exchange, 20 days", "Last 63 days", "Change", "Short share"], N.slice(0, 15).map(([t, a, b, c, s]) =>
        [h("td", {class: "l"}, h("a", {href: to("gp", "", t)}, t), h("span", {class: "muted small"}, " " + ((row(t) || [])[1] || ""))), pct(a, 0), pct(b, 0), has(c) ? sgn(c, 1) : "–", has(s) ? pct(s, 0) : "–"]))];
  }

  function shorted() {
    const N = IX.shorted || []; if (!N.length) return [];
    return [h("h2", {}, "Most shorted"), h("p", {class: "muted small"}, "Shares sold short as a share of all shares, at the latest FINRA report, companies worth over $300M."),
      table([h("span", {class: "l"}, "Company"), "Shorted", "Days to buy back", "Change"], N.slice(0, 15).map(([t, p, d, c]) =>
        [h("td", {class: "l"}, h("a", {href: to("gp", "", t)}, t), h("span", {class: "muted small"}, " " + ((row(t) || [])[1] || ""))), pct(p, 0), has(d) ? num(d, 1) : "–", sgn(c, 0)]))];
  }

  // congressional trading across the market, from index.json (scripts/build_congress.py)
  function congressTrades() {
    const L = IX.congress || [], B = IX.congress_buys || []; if (!L.length && !B.length) return [];
    let kind = "latest"; const seg = h("div", {class: "seg"}), list = h("div", {});
    const band = (lo, hi) => !has(lo) ? (has(hi) ? "up to " + usd(hi) : "–") : !has(hi) ? "over " + usd(lo) : lo === hi ? usd(lo) : `${usd(lo)}–${usd(hi)}`;
    const draw = all => {
      seg.replaceChildren(...(B.length ? [["latest", "Latest"], ["buys", "Most bought"]] : [["latest", "Latest"]]).map(([k, n]) => h("button", {type: "button", "aria-pressed": String(kind === k), onclick: () => { kind = k; draw(false); }}, n)));
      if (kind === "latest") list.replaceChildren(table(["Disclosed", "Traded", h("span", {class: "l"}, "Company"), h("span", {class: "l"}, "Member"), h("span", {class: "l"}, "Trade"), "Amount"], (all ? L : L.slice(0, 15)).map(([f, d, t, who, ch, owner, a, lo, hi]) =>
        [day(f), day(d), h("td", {class: "l"}, h("a", {href: to("cf", "", t)}, t), h("span", {class: "muted small"}, " " + ((row(t) || [])[1] || ""))),
          h("td", {class: "l"}, who, h("span", {class: "muted small"}, " · " + ch + (owner ? " · " + owner : ""))), h("td", {class: "l " + (a === "B" ? "up" : "down")}, a === "B" ? "Bought" : "Sold"), band(lo, hi)])),
        !all && L.length > 15 ? h("p", {}, h("button", {class: "btn", type: "button", onclick: () => draw(true)}, `Show all ${L.length}`)) : "");
      else list.replaceChildren(table([h("span", {class: "l"}, "Company"), "Members buying", "Est. dollars", "Last trade"], (all ? B : B.slice(0, 15)).map(([t, n, v, d]) =>
        [h("td", {class: "l"}, h("a", {href: to("cf", "", t)}, t), h("span", {class: "muted small"}, " " + ((row(t) || [])[1] || ""))), n, usd(v), day(d)])),
        !all && B.length > 15 ? h("p", {}, h("button", {class: "btn", type: "button", onclick: () => draw(true)}, `Show all ${B.length}`)) : "");
    };
    draw(false);
    return [h("h2", {}, "Congress trading, last 30 days"), h("p", {class: "muted small"}, "Purchases and sales members of Congress disclosed at companies worth over $300M. Amounts are ranges; dollars are the middle of each range."), seg, list];
  }

  // the companies with the most value held by US funds, from index.json (scripts/build_holders.py)
  function held() {
    const N = IX.held || []; if (!N.length) return [];
    return [h("h2", {}, "Most held by funds"), h("p", {class: "muted small"}, "Value of shares held by US mutual funds and ETFs at companies worth over $300M, from quarterly reports that lag a few months."),
      table([h("span", {class: "l"}, "Company"), "Funds", "Value"], N.slice(0, 15).map(([t, n, v]) =>
        [h("td", {class: "l"}, h("a", {href: to("own", "", t)}, t), h("span", {class: "muted small"}, " " + ((row(t) || [])[1] || ""))), has(n) ? n.toLocaleString("en-US") : "–", usd(v)]))];
  }

  function home() {
    const r = recent().filter(row), list_ = r.length ? r : ["AAPL", "NVDA", "JPM", "COST", "XOM"], top = h("div", {}), rest = h("div", {class: "research-tools"});
    const fill = () => { top.replaceChildren(...(PF ? [market()] : [])); rest.replaceChildren(
      h("div", {class: "tools"}, h("section", {class: "box watch"}, ...watchlist()),
        h("section", {class: "box presets"}, h("h2", {}, glyph("filters"), "Screens"), h("div", {class: "chips"}, PRESETS.map(([n, p]) => h("a", {href: "#:screen?" + p}, n)), saved().map(([n, p]) => h("a", {href: "#:screen?" + p}, "★ " + n)), h("a", {href: "#:screen?c=2e9&o=cap"}, "Build your own →"), h("a", {href: "#:compare"}, "Compare companies →")))),
      h("section", {class: "filings"}, ...filed()), h("section", {class: "filings"}, ...bought()), h("section", {class: "filings"}, ...shorted()), h("section", {class: "filings"}, ...darkPools()), h("section", {class: "filings"}, ...flowActivity()), h("section", {class: "filings"}, ...held()), h("section", {class: "filings"}, ...congressTrades()), h("h2", {}, glyph("research"), "Company screens"), h("p", {class: "muted small"}, "Type a ticker in the box above, then one of these codes to open a screen."), codes()); };
    fill(); Promise.allSettled([loadRK(), loadPF()]).then(() => { if (!C && !location.hash.startsWith("#:")) fill(); });
    return [h("div", {class: "research-heading"}, h("h1", {}, "Market Overview"),
      h("div", {class: "chips"}, h("span", {class: "muted small"}, r.length > 0 && glyph("clock"), r.length ? "Recent" : "Try"), ...list_.map(t => h("a", {href: to("des", "", t)}, t)))), top, rest];
  }


  // companies side by side: the same figures in columns, the best in each row marked, and their returns on one chart
  const TMAX = 5, files = new Map();
  const company = t => { if (!files.has(t)) files.set(t, fetch(DATA + encodeURIComponent(t) + ".json").then(r => { if (!r.ok) throw new Error(t); return r.json(); }).catch(e => { files.delete(t); throw e; })); return files.get(t); };
  const real = t => { const u = t.trim().toUpperCase(), a = IX.alias[u] || u; if (row(a)) return a; const hit = tickers(u)[0]; return hit && f(hit[0]) === f(u) ? IX.alias[hit[0]] || hit[0] : null; };      // BRK-B finds BRK.B
  const pick = list => [...new Set(list.filter(Boolean).map(real).filter(Boolean))].slice(0, TMAX);
  const compareTo = (ts, y) => HOME + "#:compare?t=" + ts.map(encodeURIComponent).join(",") + (y && y !== "1y" ? "&y=" + y : "");
  function compareLink(c) { const ts = [c.t, ...(c.peers || []).map(p => p.t)].filter(row).slice(0, 4); return h("a", {class: "act", href: compareTo(ts), title: `${ts.join(", ")} side by side`}, glyph("exchange"), "Compare"); }
  function compare(q) {
    const p = new URLSearchParams(q), out = h("div", {}); let T = pick((p.get("t") || "").split(",")), y = ["1y", "3y", "5y"].includes(p.get("y")) ? p.get("y") : "1y";
    document.title = "Compare companies · " + APP;
    const go = () => { history.replaceState(null, "", compareTo(T, y)); draw(); };
    const money = (c, v) => c.currency === "USD" ? usd(v) : has(v) ? big(v) + " " + c.currency : "–";
    // [label, value of a company, how to show it, which way is better: 1 higher, -1 lower, 0 neither]
    const M = k => c => c.m[k], X = k => c => c.x[k], met = k => [IX.metrics[k][1], M(k), FMT[IX.metrics[k][2]] || (v => num(v)), IX.metrics[k][3] ? 1 : -1];
    const ROWS = [["The company", [["Industry", c => c.industry, v => v || "–", 0], ["Market value", c => c.cap, usd, 0], ["Price", c => c.close, v => num(v), 0],
        ["Return over 1 year", c => (c.returns["1y"] || [])[0], v => sgn(v), 1], ["Return over 3 years", c => (c.returns["3y"] || [])[0], v => sgn(v), 1], ["Return over 5 years", c => (c.returns["5y"] || [])[0], v => sgn(v), 1]]],
      ["Factor scores against its industry (100 is best)", Object.keys(LENS).map(z => [LENS[z][0], c => (c.lens[z] || [])[0], v => has(v) ? String(v) : "–", 1])],
      ["Valuation", [["Price / earnings", X("pe"), v => mult(v), -1], ["EV / EBITDA", X("evebitda"), v => mult(v), -1], ["EV / sales", X("evsales"), v => mult(v), -1], ["Price / book", X("pb"), v => mult(v), -1], ["Price / free cash flow", X("pfcf"), v => mult(v), -1], met("ey"), met("fcfy")]],
      ["The business", [["Revenue, last 12 months", c => c.inp.rev, null, 0], met("rev_g"), met("rev_c3"), met("opm"), met("roic"), met("roe"), met("gpa")]],
      ["Balance sheet and payout", [["Net debt", X("netdebt"), null, 0], met("lev"), met("divy"), met("bby")]],
      ["Risk", [met("vol"), [IX.metrics.beta[1], M("beta"), v => num(v), 0], met("dd")]]];
    const draw = () => {
      const add = h("input", {class: "field", placeholder: "Add a ticker", "aria-label": "Add a company", autocapitalize: "characters", style: "width:160px", onkeydown: e => { if (e.key === "Enter") put(); }});
      const put = () => { const hit = tickers(add.value)[0]; if (hit && T.length < TMAX) { T = pick([...T, hit[0]]); go(); } };
      const head = [h("h1", {}, "Compare companies"), h("div", {class: "chips"}, T.map(t => h("span", {class: "saved"}, h("a", {href: to("des", "", t)}, t), h("button", {type: "button", class: "x", "aria-label": `Remove ${t}`, onclick: () => { T = T.filter(x => x !== t); go(); }}, "×"))),
        T.length < TMAX && [add, h("button", {class: "btn", type: "button", onclick: put}, "Add")])];
      if (T.length < 2) { out.replaceChildren(...head, h("p", {class: "muted"}, `Add two to ${TMAX} companies. On any company's page, Compare starts with its closest peers.`)); return; }
      out.replaceChildren(...head, h("p", {class: "muted"}, "Loading…"));
      Promise.all(T.map(company)).then(cs => {
        if (location.hash.slice(0, 10) !== "#:compare?" || cs.map(c => c.t).join() !== T.join()) return;
        const lines = [], at = c => { const i = c.px.end.findIndex(d => d >= (y === "1y" ? ago(1) : y === "3y" ? ago(3) : ago(5))); return i < 0 ? 0 : i; };
        const from = cs.map(c => c.px.end[at(c)]).sort().pop(), days = cs[0].px.end.filter(d => d >= from), by = cs.map(c => new Map(c.px.end.map((d, i) => [d, c.px.v[i]])));
        cs.forEach((c, j) => { const base = by[j].get(days[0]); lines.push({name: c.t, v: days.map(d => has(by[j].get(d)) && base ? by[j].get(d) / base - 1 : null), col: INK[j]}); });
        const rows = ROWS.flatMap(([title, list]) => [h("tr", {class: "group"}, h("th", {class: "l", colspan: cs.length + 1}, title)), ...list.map(([n, get_, fmt, dir]) => {
          const v = cs.map(c => { try { return get_(c); } catch { return null; } }), nums = v.filter(has), best = dir && nums.length > 1 ? (dir > 0 ? Math.max(...nums) : Math.min(...nums)) : null;
          return h("tr", {}, h("td", {class: "l"}, n), ...cs.map((c, j) => h("td", {class: has(best) && v[j] === best ? "best" : null}, fmt ? fmt(v[j]) : money(c, v[j]))));
        })]);
        const seg = h("div", {class: "seg"}, [["1y", "1 year"], ["3y", "3 years"], ["5y", "5 years"]].map(([k, n]) => h("button", {type: "button", "aria-pressed": String(k === y), onclick: () => { y = k; go(); }}, n)));
        out.replaceChildren(...head, h("p", {class: "muted"}, `Figures as of ${day(IX.prices)}. The best in each row is in bold, where higher or lower is clearly better; peers in the same industry compare most fairly.`),
          h("div", {class: "scroll"}, h("table", {class: "cmp"}, h("thead", {}, h("tr", {}, h("th", {}), ...cs.map(c => h("th", {}, h("a", {href: to("des", "", c.t)}, c.t), h("div", {class: "muted small", style: "font-weight:400"}, c.name))))), h("tbody", {}, rows))),
          h("h2", {}, `Return with dividends since ${day(days[0])}`), seg, h("div", {class: "box"}, chart({x: days, lab, full: day, series: lines, fmt: z => pct(z, 0), tip: z => sgn(z), zero: true, w: 900, name: "Returns of the companies compared"})));
      }).catch(e => { console.error(e); out.replaceChildren(...head, h("p", {}, `Couldn't load ${e.message || "a company"}. Check your connection, then try again.`)); });
    };
    draw(); return out;
  }
  const ago = n => { const t = new Date(IX.prices); t.setFullYear(t.getFullYear() - n); return t.toISOString().slice(0, 10); };
  const INK = [S1, S2, S3, "#8e6cd1", "#c49a00"];
  function route(hash) { if (hash.startsWith("#:compare")) return [compare(hash.slice(hash.indexOf("?") + 1 || hash.length))]; if (hash.startsWith("#:screen")) return [screener(hash.slice(hash.indexOf("?") + 1 || hash.length))]; return null; }
  return {home, route, star, note, loadRK, compareLink};
})();
