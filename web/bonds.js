// The Bonds page: when the bonds of listed US companies fall due, from stock-data/bond-expiries.json
// (scripts/build_bond_expiries.py). Needs ui.js. BONDS.draw() fills the page; the address holds the view:
// #?year=2027&type=conv&q=apple&sort=amount
"use strict";
const BONDS = (() => {
  const TYPES = [["all", "All bonds"], ["conv", "Convertible"], ["fixed", "Other bonds"]];
  const SORTS = [["soonest", "Soonest due"], ["amount", "Largest amount sold"], ["held", "Most held by US funds"]];
  let D = null, wait = null, S = {year: "all", type: "all", q: "", sort: "soonest"}, shown = 80, refs = null;

  const count = v => has(v) ? Math.round(v).toLocaleString("en-US") : "–";
  const addYears = (iso, n) => { const d = new Date(iso + "T00:00:00Z"); d.setUTCFullYear(d.getUTCFullYear() + n); return d.toISOString().slice(0, 10); };
  const toBond = r => Array.isArray(r) ? {
    t: r[0], name: r[1], due: r[2] || null, y: r[3], coupon: r[4], floating: !!r[5], conv: !!r[6], cur: r[7],
    sold: r[8], usd: r[9], held: r[10], px: r[11], issuer: r[12] || null, bad: !!r[13],
  } : r;
  function prepare(data) {
    if (!data || !Array.isArray(data.bonds)) return null;
    return {...data, as_of: data.as_of || null, summary: data.summary || {}, years: Array.isArray(data.years) ? data.years : [],
      bonds: data.bonds.map(toBond)};
  }
  function couponText(b) {
    if (b.floating) return "Floating";
    if (!has(b.coupon)) return "–";
    const s = num(b.coupon, 3).replace(/\.?0+$/, "");
    return (s || "0") + "%";
  }
  function amountText(b) {
    if (!has(b.sold)) return "–";
    return b.cur === "USD" || !b.cur ? usd(b.sold) : big(b.sold) + " " + b.cur;
  }
  function dueText(b) { return b.due ? day(b.due) : `${b.y} (year only)`; }
  function readHash(hash = typeof location !== "undefined" ? location.hash : "") {
    const i = hash.indexOf("?"), p = new URLSearchParams(i >= 0 ? hash.slice(i + 1) : "");
    const type = TYPES.some(x => x[0] === p.get("type")) ? p.get("type") : "all";
    const sort = SORTS.some(x => x[0] === p.get("sort")) ? p.get("sort") : "soonest";
    const year = /^(all|next12|\d{4})$/.test(p.get("year") || "") ? p.get("year") : "all";
    return {year, type, q: p.get("q") || "", sort};
  }
  function hashFor(s) {
    const p = new URLSearchParams();
    if (s.year && s.year !== "all") p.set("year", s.year);
    if (s.type && s.type !== "all") p.set("type", s.type);
    if (s.q) p.set("q", s.q);
    if (s.sort && s.sort !== "soonest") p.set("sort", s.sort);
    const q = p.toString();
    return "#" + (q ? "?" + q : "");
  }
  function sync() {
    if (typeof history !== "undefined" && history.replaceState) history.replaceState(null, "", hashFor(S) || "#");
  }
  function windowRows(D, kind, asOf) {
    const rows = D.bonds;
    if (kind === "next12") {
      if (!asOf) return [];
      const end = addYears(asOf, 1);
      return rows.filter(b => b.due && b.due >= asOf && b.due <= end);
    }
    return rows.filter(b => b.y === +kind);
  }
  function filter(D, s, asOf = D.as_of) {
    let rows = s.year && s.year !== "all" ? windowRows(D, s.year, asOf) : [...D.bonds];
    if (s.type === "conv") rows = rows.filter(b => b.conv);
    else if (s.type === "fixed") rows = rows.filter(b => !b.conv);
    const q = String(s.q || "").trim().toLowerCase();
    if (q) rows = rows.filter(b => [b.t, b.name, b.issuer].some(x => String(x || "").toLowerCase().includes(q)));
    const byDue = (a, b) => (a.due || `${a.y}-12-31`).localeCompare(b.due || `${b.y}-12-31`) || a.t.localeCompare(b.t);
    if (s.sort === "amount") rows.sort((a, b) => {
      const x = has(a.usd) ? a.usd : -Infinity, y = has(b.usd) ? b.usd : -Infinity;
      return y - x || byDue(a, b);
    });
    else if (s.sort === "held") rows.sort((a, b) => {
      const x = has(a.held) ? a.held : -Infinity, y = has(b.held) ? b.held : -Infinity;
      return y - x || byDue(a, b);
    });
    else rows.sort(byDue);
    return rows;
  }
  function tiles(D) {
    const asOf = D.as_of || new Date().toISOString().slice(0, 10), y = +asOf.slice(0, 4);
    const next12 = windowRows(D, "next12", asOf);
    const amounts = next12.map(b => b.usd).filter(has);
    const end3 = addYears(asOf, 3);
    const conv3 = D.bonds.filter(b => b.conv && ((b.due && b.due >= asOf && b.due <= end3) || (!b.due && b.y >= y && b.y <= y + 2))).length;
    return [
      [count(next12.length), "bonds due in the next 12 months"],
      [amounts.length ? usd(amounts.reduce((a, b) => a + b, 0)) : "–", "amount sold, due in the next 12 months"],
      [count(conv3), "convertible bonds due within 3 years"],
      [count(new Set(next12.map(b => b.t)).size), "companies with bonds due in the next 12 months"],
    ];
  }
  function ladder(D) {
    const asOf = D.as_of || new Date().toISOString().slice(0, 10), y0 = +asOf.slice(0, 4);
    const x = [...Array(10).keys()].map(i => String(y0 + i)).concat("Later");
    const out = {x, amount: {other: x.map(() => 0), conv: x.map(() => 0)}, count: {other: x.map(() => 0), conv: x.map(() => 0)},
      known: {other: x.map(() => 0), conv: x.map(() => 0)}};
    for (const b of D.bonds) {
      let i = b.y - y0;
      if (i < 0) i = 0;
      if (i > 9) i = 10;
      const k = b.conv ? "conv" : "other";
      out.count[k][i] += 1;
      if (has(b.usd)) {
        out.amount[k][i] += b.usd;
        out.known[k][i] += 1;
      }
    }
    return out;
  }
  function chartFor(D, mode) {
    const L = ladder(D);
    const series = mode === "count"
      ? [{name: "Other bonds", v: L.count.other, col: S1}, {name: "Convertible", v: L.count.conv, col: S2}]
      : [{name: "Other bonds", v: L.amount.other, col: S1}, {name: "Convertible", v: L.amount.conv, col: S2}];
    const fmt = mode === "count" ? (v => count(v)) : (v => usd(v));
    return chart({x: L.x, series, kind: "col", w: 900, h: 260, name: "Bonds falling due by year",
      fmt, tick: v => mode === "count" ? num(v, 0) : usd(v), tip: fmt});
  }
  function rowFor(b) {
    const kind = [b.conv ? "Convertible" : "Bond", b.floating ? "floating rate" : null, b.bad ? "in default" : null].filter(Boolean).join(" · ");
    return h("tr", {},
      h("td", {}, b.due ? day(b.due) : `${b.y} (year only)`),
      h("td", {class: "l"}, h("a", {href: "company.html#" + encodeURIComponent(b.t) + "/debt"}, b.t),
        h("div", {class: "muted small"}, b.name + (b.issuer ? ` · issued by ${b.issuer}` : ""))),
      h("td", {}, couponText(b)),
      h("td", {class: b.bad ? "down" : null}, kind),
      h("td", {}, amountText(b)),
      h("td", {}, usd(b.held)),
      h("td", {}, has(b.px) ? num(b.px, 1) : "–"));
  }
  function refresh() {
    if (!refs) return;
    const yearChoices = ["all", "next12", ...D.years.map(y => String(y.y))];
    if (!yearChoices.includes(S.year)) S.year = "all";
    if (refs.yearSel.value !== S.year) refs.yearSel.value = S.year;
    if (refs.sortSel.value !== S.sort) refs.sortSel.value = S.sort;
    if (refs.input.value !== S.q) refs.input.value = S.q;
    for (const [k, b] of refs.typeBtns) b.setAttribute("aria-pressed", String(k === S.type));
    const rows = filter(D, S, D.as_of), filtered = S.year !== "all" || S.type !== "all" || S.q.trim() !== "" || S.sort !== "soonest";
    refs.count.replaceChildren(filtered ? h("p", {class: "muted small"}, `Showing ${rows.length.toLocaleString("en-US")} of ${D.bonds.length.toLocaleString("en-US")} upcoming maturities.`) : "");
    if (!rows.length) {
      refs.body.replaceChildren(h("p", {class: "muted"}, filtered ? "No bonds match these filters." : "No upcoming bond maturities are on file yet."));
      return;
    }
    const tableEl = table(["Due", h("span", {class: "l"}, "Company"), "Coupon", "Type", "Amount sold", "US funds hold", "Price"],
      rows.slice(0, shown).map(rowFor));
    refs.body.replaceChildren(tableEl, ...(rows.length > shown ? [h("button", {class: "btn", type: "button", onclick: () => { shown += 200; refresh(); }},
      `Show ${Math.min(200, rows.length - shown)} more of ${(rows.length - shown).toLocaleString("en-US")}`)] : []));
  }
  function page() {
    const root = $("page");
    document.title = "Bond expiry · " + APP;
    if (!D || !D.bonds.length) {
      refs = null;
      root.replaceChildren(h("h1", {class: "rank-name"}, "Bond expiry"),
        h("p", {class: "muted"}, "No bond maturities are on file yet."));
      return;
    }
    const s = D.summary || {}, asOf = D.as_of;
    const yearSel = h("select", {onchange: ev => { S.year = ev.target.value; shown = 80; sync(); refresh(); }},
      [["all", "All upcoming"], ["next12", "Next 12 months"], ...D.years.map(y => [String(y.y), `${y.y} (${y.n.toLocaleString("en-US")})`])]
        .map(([v, n]) => h("option", {value: v}, n)));
    yearSel.value = S.year;
    const sortSel = h("select", {onchange: ev => { S.sort = ev.target.value; shown = 80; sync(); refresh(); }},
      SORTS.map(([v, n]) => h("option", {value: v}, n)));
    sortSel.value = S.sort;
    const input = h("input", {class: "field", type: "search", placeholder: "Ticker or company", value: S.q,
      oninput: ev => { S.q = ev.target.value; shown = 80; sync(); refresh(); }});
    const typeBtns = new Map(), typeSeg = h("div", {class: "seg", role: "group"}, TYPES.map(([k, label]) => {
      const b = h("button", {type: "button", "aria-pressed": String(k === S.type), onclick: () => { S.type = k; shown = 80; sync(); refresh(); }}, label);
      typeBtns.set(k, b); return b;
    }));
    const countEl = h("div", {}), body = h("div", {});
    refs = {yearSel, sortSel, input, typeBtns, count: countEl, body};
    const chartBox = box("When do the bonds fall due?", "Bonds of listed US companies due from today onward, by year they mature.",
      switcher([["amount", "Amount sold"], ["count", "Number of bonds"]], mode =>
        h("div", {}, chartFor(D, mode),
          h("p", {class: "muted small"}, mode === "count"
            ? "How many bonds fall due each year; the last bar is everything due later."
            : "Amount sold in US dollars by the year the bond falls due, where the company reported it; bonds with no amount sold are left out of the bars."))));
    root.replaceChildren(...[
      h("h1", {class: "rank-name"}, "Bond expiry ", h("span", {}, `${(s.bonds || D.bonds.length).toLocaleString("en-US")} bonds of ${(s.companies || 0).toLocaleString("en-US")} companies due from today`)),
      h("p", {class: "muted"}, [asOf ? `As of ${day(asOf)}` : null, "Amounts sold are in US dollars where reported; US funds report holdings quarterly and lag."].filter(Boolean).join(" · ")),
      h("div", {class: "tiles"}, tiles(D).map(([v, label]) => tile(v, label))),
      chartBox,
      h("div", {class: "set rank-filters bond-filters"},
        h("label", {}, "Due", yearSel),
        h("label", {}, "Sort", sortSel),
        h("label", {}, "Search", input)),
      h("div", {class: "bond-type"}, h("span", {class: "muted small"}, "Type"), typeSeg),
      countEl, body,
    ]);
    refresh();
  }
  function draw() {
    S = readHash();
    if (D) { page(); return; }
    const root = $("page");
    document.title = "Bond expiry · " + APP;
    root.replaceChildren(h("h1", {}, "Bond expiry"), h("p", {class: "muted"}, "Loading bond maturities…"));
    (wait ||= fetch("stock-data/bond-expiries.json").then(r => {
      if (r.status === 404) return null;
      if (!r.ok) throw new Error(r.status);
      return r.json();
    }).then(x => prepare(x)).catch(e => { wait = null; throw e; })).then(x => { D = x; page(); })
      .catch(e => { console.error(e); root.replaceChildren(h("h1", {}, "Bond expiry"), h("p", {}, "Couldn't load the bond maturities. Reload the page to try again.")); });
  }
  return {draw, prepare, filter, ladder, tiles, couponText, amountText, dueText, readHash, hashFor, summaryTiles: tiles, TYPES, SORTS, windowRows};
})();
if (typeof module !== "undefined") module.exports = BONDS;
