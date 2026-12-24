// The Bonds page: when the bonds of listed US companies fall due, from stock-data/bond-expiries.json
// (scripts/build_bond_expiries.py). Needs ui.js. BONDS.draw() fills the page; the address holds the screener:
// #?year=2027&type=conv&q=apple&sort=amount&yfrom=2027&yto=2030&cmin=2&cmax=6&cur=USD&floating=1&default=1&view=companies
"use strict";
const BONDS = (() => {
  const TYPES = [["all", "All bonds"], ["conv", "Convertible"], ["fixed", "Other bonds"]];
  const SORTS = [["soonest", "Soonest due"], ["amount", "Largest amount sold"], ["held", "Most held by US funds"]];
  const VIEWS = [["bonds", "Bonds"], ["companies", "Companies"]];
  const BASE = () => ({year: "all", type: "all", q: "", sort: "soonest", yfrom: "", yto: "", cmin: "", cmax: "",
    cur: "", floating: false, def: false, view: "bonds"});
  let D = null, EC = null, wait = null, waitEc = null, refs = null, shown = 80, selected = null;
  let S = BASE();

  const count = v => has(v) ? Math.round(v).toLocaleString("en-US") : "–";
  const addYears = (iso, n) => { const d = new Date(iso + "T00:00:00Z"); d.setUTCFullYear(d.getUTCFullYear() + n); return d.toISOString().slice(0, 10); };
  const toBond = r => Array.isArray(r) ? {
    t: r[0], name: r[1], due: r[2] || null, y: r[3], coupon: r[4], floating: !!r[5], conv: !!r[6], cur: r[7],
    sold: r[8], usd: r[9], held: r[10], px: r[11], issuer: r[12] || null, bad: !!r[13],
  } : r;
  function prepare(data) {
    if (!data || !Array.isArray(data.bonds)) return null;
    return {...data, as_of: data.as_of || null, summary: data.summary || {}, years: Array.isArray(data.years) ? data.years : [],
      currencies: Array.isArray(data.currencies) ? data.currencies : [],
      issuers: Array.isArray(data.issuers) ? data.issuers : [],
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
  const numberOrEmpty = v => v === "" || v === null || v === undefined ? "" : String(v);
  function validNumber(v) {
    if (v === "" || v === null || v === undefined) return null;
    const n = Number(v);
    return isFinite(n) ? n : null;
  }
  function readHash(hash = typeof location !== "undefined" ? location.hash : "") {
    const i = hash.indexOf("?"), p = new URLSearchParams(i >= 0 ? hash.slice(i + 1) : "");
    const type = TYPES.some(x => x[0] === p.get("type")) ? p.get("type") : "all";
    const sort = SORTS.some(x => x[0] === p.get("sort")) ? p.get("sort") : "soonest";
    const year = /^(all|next12|\d{4})$/.test(p.get("year") || "") ? p.get("year") : "all";
    const out = {year, type, q: p.get("q") || "", sort};
    const yfrom = p.get("yfrom") || "", yto = p.get("yto") || "";
    if (/^\d{4}$/.test(yfrom)) out.yfrom = yfrom;
    if (/^\d{4}$/.test(yto)) out.yto = yto;
    const cmin = p.get("cmin"), cmax = p.get("cmax");
    if (cmin !== null && validNumber(cmin) !== null) out.cmin = cmin.trim();
    if (cmax !== null && validNumber(cmax) !== null) out.cmax = cmax.trim();
    if (p.get("cur")) out.cur = p.get("cur").toUpperCase();
    if (p.get("floating") === "1") out.floating = true;
    if (p.get("default") === "1") out.def = true;
    if (VIEWS.some(x => x[0] === p.get("view")) && p.get("view") !== "bonds") out.view = p.get("view");
    return out;
  }
  function hashFor(s) {
    const p = new URLSearchParams();
    if (s.year && s.year !== "all") p.set("year", s.year);
    if (s.type && s.type !== "all") p.set("type", s.type);
    if (s.q) p.set("q", s.q);
    if (s.sort && s.sort !== "soonest") p.set("sort", s.sort);
    if (s.yfrom) p.set("yfrom", s.yfrom);
    if (s.yto) p.set("yto", s.yto);
    if (s.cmin !== "" && s.cmin !== null && s.cmin !== undefined) p.set("cmin", String(s.cmin));
    if (s.cmax !== "" && s.cmax !== null && s.cmax !== undefined) p.set("cmax", String(s.cmax));
    if (s.cur && s.cur !== "all") p.set("cur", s.cur);
    if (s.floating) p.set("floating", "1");
    if (s.def) p.set("default", "1");
    if (s.view && s.view !== "bonds") p.set("view", s.view);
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
    const yfrom = validNumber(s.yfrom), yto = validNumber(s.yto);
    if (yfrom !== null) rows = rows.filter(b => has(b.y) && b.y >= yfrom);
    if (yto !== null) rows = rows.filter(b => has(b.y) && b.y <= yto);
    const cmin = validNumber(s.cmin), cmax = validNumber(s.cmax);
    if (s.floating) rows = rows.filter(b => b.floating);
    if (cmin !== null || cmax !== null) rows = rows.filter(b => {
      if (b.floating) return !!s.floating;
      if (!has(b.coupon)) return false;
      if (cmin !== null && b.coupon < cmin) return false;
      if (cmax !== null && b.coupon > cmax) return false;
      return true;
    });
    if (s.cur && s.cur !== "all") rows = rows.filter(b => b.cur === s.cur);
    if (s.def) rows = rows.filter(b => b.bad);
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
    const btn = h("button", {class: "flat", type: "button", onclick: () => selectBond(b)}, "Yield");
    return h("tr", {},
      h("td", {}, b.due ? day(b.due) : `${b.y} (year only)`),
      h("td", {class: "l"}, h("a", {href: "company.html#" + encodeURIComponent(b.t) + "/debt"}, b.t),
        h("div", {class: "muted small"}, b.name + (b.issuer ? ` · issued by ${b.issuer}` : ""))),
      h("td", {}, couponText(b)),
      h("td", {class: b.bad ? "down" : null}, kind),
      h("td", {}, amountText(b)),
      h("td", {}, usd(b.held)),
      h("td", {}, has(b.px) ? num(b.px, 1) : "–"),
      h("td", {}, btn));
  }
  function issuerSummary(rows) {
    const m = new Map();
    for (const b of rows) {
      let d = m.get(b.t);
      if (!d) {
        d = {ticker: b.t, name: b.name, bonds: 0, usd: 0, usdKnown: 0, held: 0, heldKnown: 0,
          nextDue: null, nextYear: b.y, nextKey: null};
        m.set(b.t, d);
      }
      d.bonds += 1;
      if (has(b.usd)) { d.usdKnown += 1; d.usd += b.usd; }
      if (has(b.held)) { d.heldKnown += 1; d.held += b.held; }
      const key = b.due || `${b.y}-12-31`;
      if (d.nextKey === null || key < d.nextKey) {
        d.nextKey = key;
        d.nextDue = b.due || null;
        d.nextYear = b.y;
      }
    }
    return [...m.values()].map(d => ({
      ticker: d.ticker, name: d.name, bonds: d.bonds,
      amountSoldUsd: d.usdKnown ? d.usd : null,
      heldByUsFundsUsd: d.heldKnown ? d.held : null,
      nextDue: d.nextDue, nextMaturityYear: d.nextYear,
    })).sort((a, b) => String(a.nextDue || `${a.nextMaturityYear}-12-31`).localeCompare(String(b.nextDue || `${b.nextMaturityYear}-12-31`)) || a.ticker.localeCompare(b.ticker));
  }
  // --- yield and spread ---
  const DAY_MS = 86400000;
  const isoDate = s => s ? new Date(String(s).slice(0, 10) + "T00:00:00Z") : null;
  function addMonthsUtc(d, months) {
    const dayOfMonth = d.getUTCDate();
    const out = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + months, 1));
    const last = new Date(Date.UTC(out.getUTCFullYear(), out.getUTCMonth() + 1, 0)).getUTCDate();
    out.setUTCDate(Math.min(dayOfMonth, last));
    return out;
  }
  function tenorYears(k) {
    const m = /^(\d+)\s*([MY])$/i.exec(String(k || "").trim());
    if (!m) return null;
    const n = +m[1];
    return m[2].toUpperCase() === "M" ? n / 12 : n;
  }
  function curveValues(curve) {
    if (!curve || typeof curve !== "object") return null;
    if (curve.values && typeof curve.values === "object") return curve.values;
    if (curve.latest && curve.latest.values) return curve.latest.values;
    if (curve.curve) return curveValues(curve.curve);
    if (Object.keys(curve).some(k => tenorYears(k) !== null)) return curve;
    return null;
  }
  function treasuryYield(curve, years) {
    const vals = curveValues(curve);
    if (!vals || !has(years) || !(years > 0)) return null;
    const pts = [];
    for (const [k, v] of Object.entries(vals)) {
      const t = tenorYears(k);
      if (t !== null && has(v)) pts.push([t, +v]);
    }
    if (!pts.length) return null;
    pts.sort((a, b) => a[0] - b[0]);
    if (years <= pts[0][0]) return pts[0][1];
    if (years >= pts[pts.length - 1][0]) return pts[pts.length - 1][1];
    for (let i = 1; i < pts.length; i++) {
      if (years <= pts[i][0]) {
        const [t0, v0] = pts[i - 1], [t1, v1] = pts[i];
        return v0 + (v1 - v0) * (years - t0) / (t1 - t0);
      }
    }
    return null;
  }
  function bondCashflows(asOf, due, coupon) {
    const start = isoDate(asOf), end = isoDate(due);
    if (!start || !end || !(end > start)) return null;
    let d = end, dates = [], guard = 0;
    while (d > start && guard++ < 500) {
      dates.push(new Date(d));
      d = addMonthsUtc(d, -6);
    }
    if (!dates.length) return null;
    dates.reverse();
    return dates.map((dt, i) => ({
      t: (dt - start) / DAY_MS / 365.25,
      cf: coupon / 2 + (i === dates.length - 1 ? 100 : 0),
    }));
  }
  function priceAtYield(y, flows) {
    const base = 1 + y / 2;
    if (base <= 0) return Infinity;
    let p = 0;
    for (const f of flows) p += f.cf / Math.pow(base, 2 * f.t);
    return p;
  }
  function solveYtm(flows, price) {
    if (!(price > 0) || !flows || !flows.length) return null;
    let lo = -0.9, hi = 10;
    const plo = priceAtYield(lo, flows), phi = priceAtYield(hi, flows);
    if (!(isFinite(plo) && isFinite(phi)) || price > plo || price < phi) return null;
    for (let i = 0; i < 120; i++) {
      const mid = (lo + hi) / 2, pm = priceAtYield(mid, flows);
      if (pm > price) lo = mid; else hi = mid;
    }
    return (lo + hi) / 2;
  }
  function yieldCalc(bond, opts = {}) {
    const out = {price: null, coupon: null, ytm: null, currentYield: null, treasury: null, spread: null, years: null};
    if (!bond) return out;
    const coupon = !bond.floating && has(bond.coupon) ? +bond.coupon : null;
    const rawPrice = opts.price !== undefined ? opts.price : bond.px;
    const price = has(rawPrice) && +rawPrice > 0 ? +rawPrice : null;
    out.price = price;
    out.coupon = coupon;
    if (bond.floating || coupon === null) return out;
    if (price !== null) out.currentYield = coupon / price * 100;
    const asOf = opts.asOf || bond.asOf || null;
    if (!bond.due || price === null || !asOf) return out;
    const flows = bondCashflows(asOf, bond.due, coupon);
    if (!flows) return out;
    const years = flows[flows.length - 1].t;
    if (!(years > 0)) return out;
    out.years = years;
    const y = solveYtm(flows, price);
    if (y === null) return out;
    out.ytm = y * 100;
    const tr = treasuryYield(opts.curve, years);
    if (has(tr)) out.treasury = +tr;
    if (out.treasury !== null) out.spread = out.ytm - out.treasury;
    return out;
  }
  function yieldText(v, digits = 2) { return has(v) ? num(v, digits) + "%" : "–"; }
  function spreadText(v) { return has(v) ? (v > 0 ? "+" : "") + num(v, 2) + " pts" : "–"; }
  function selectBond(b) {
    selected = b;
    if (refs) {
      if (refs.yieldSel) {
        const i = D.bonds.indexOf(b);
        if (i >= 0) refs.yieldSel.value = String(i);
      }
      if (refs.yieldPrice) refs.yieldPrice.value = has(b.px) ? String(b.px) : "";
      renderYield();
    }
  }
  function renderYield() {
    if (!refs || !refs.yieldTiles) return;
    const priceRaw = refs.yieldPrice ? refs.yieldPrice.value.trim() : "";
    const price = priceRaw === "" ? null : Number(priceRaw);
    const bond = selected;
    const asOf = D ? D.as_of : null;
    const curve = EC ? EC.curve || EC : null;
    const out = bond ? yieldCalc(bond, {price: priceRaw === "" ? null : (isFinite(price) ? price : null), asOf, curve}) : null;
    refs.yieldTiles.replaceChildren(...[
      [out ? yieldText(out.ytm) : "–", "yield to maturity"],
      [out ? yieldText(out.currentYield) : "–", "current yield"],
      [out ? yieldText(out.treasury) : "–", "Treasury yield"],
      [out ? spreadText(out.spread) : "–", "spread to Treasuries"],
    ].map(([v, label]) => tile(v, label)));
  }
  function fillYieldSelect(rows) {
    if (!refs || !refs.yieldSel) return;
    const sel = refs.yieldSel;
    if (selected && !rows.includes(selected)) selected = null;
    if (!selected && rows.length) {
      selected = rows[0];
      if (refs.yieldPrice) refs.yieldPrice.value = has(selected.px) ? String(selected.px) : "";
    }
    const opts = rows.slice(0, 500);
    if (selected && !opts.includes(selected)) opts.unshift(selected);
    sel.replaceChildren(...opts.map(b => h("option", {value: String(D.bonds.indexOf(b))},
      `${b.t} · ${couponText(b)} · ${dueText(b)}`)));
    if (selected) sel.value = String(D.bonds.indexOf(selected));
  }
  function refresh() {
    if (!refs) return;
    const yearChoices = ["all", "next12", ...D.years.map(y => String(y.y))];
    if (!yearChoices.includes(S.year)) S.year = "all";
    if (refs.yearSel.value !== S.year) refs.yearSel.value = S.year;
    if (refs.sortSel.value !== S.sort) refs.sortSel.value = S.sort;
    if (refs.input.value !== S.q) refs.input.value = S.q;
    if (refs.yfromSel && refs.yfromSel.value !== (S.yfrom || "")) refs.yfromSel.value = S.yfrom || "";
    if (refs.ytoSel && refs.ytoSel.value !== (S.yto || "")) refs.ytoSel.value = S.yto || "";
    if (refs.cminInput && refs.cminInput.value !== S.cmin) refs.cminInput.value = S.cmin || "";
    if (refs.cmaxInput && refs.cmaxInput.value !== S.cmax) refs.cmaxInput.value = S.cmax || "";
    if (refs.curSel && refs.curSel.value !== (S.cur || "")) refs.curSel.value = S.cur || "";
    if (refs.floatingBox) refs.floatingBox.checked = !!S.floating;
    if (refs.defBox) refs.defBox.checked = !!S.def;
    for (const [k, b] of refs.typeBtns) b.setAttribute("aria-pressed", String(k === S.type));
    for (const [k, b] of refs.viewBtns) b.setAttribute("aria-pressed", String(k === S.view));
    const rows = filter(D, S, D.as_of);
    const filtered = S.year !== "all" || S.type !== "all" || S.q.trim() !== "" || S.sort !== "soonest" ||
      S.yfrom !== "" || S.yto !== "" || S.cmin !== "" || S.cmax !== "" || S.cur !== "" || S.floating || S.def;
    refs.count.replaceChildren(filtered ? h("p", {class: "muted small"}, `Showing ${rows.length.toLocaleString("en-US")} of ${D.bonds.length.toLocaleString("en-US")} upcoming maturities.`) : "");
    fillYieldSelect(rows);
    renderYield();
    if (S.view === "companies") {
      if (!rows.length) {
        refs.body.replaceChildren(h("p", {class: "muted"}, filtered ? "No bonds match these filters." : "No upcoming bond maturities are on file yet."));
        return;
      }
      const groups = issuerSummary(rows);
      const tableEl = table(["Company", "Bonds", "Amount sold", "US funds hold", "Next maturity"],
        groups.map(g => h("tr", {},
          h("td", {class: "l"}, h("a", {href: "company.html#" + encodeURIComponent(g.ticker) + "/debt"}, g.ticker),
            h("div", {class: "muted small"}, g.name)),
          h("td", {}, count(g.bonds)),
          h("td", {}, usd(g.amountSoldUsd)),
          h("td", {}, usd(g.heldByUsFundsUsd)),
          h("td", {}, g.nextDue ? day(g.nextDue) : `${g.nextMaturityYear} (year only)`))));
      refs.body.replaceChildren(tableEl);
      return;
    }
    if (!rows.length) {
      refs.body.replaceChildren(h("p", {class: "muted"}, filtered ? "No bonds match these filters." : "No upcoming bond maturities are on file yet."));
      return;
    }
    const tableEl = table(["Due", h("span", {class: "l"}, "Company"), "Coupon", "Type", "Amount sold", "US funds hold", "Price", ""],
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
    const yearOptions = [...new Set(D.bonds.map(b => String(b.y)))].sort();
    const yfromSel = h("select", {onchange: ev => { S.yfrom = ev.target.value; shown = 80; sync(); refresh(); }},
      [["", "Any year"], ...yearOptions.map(y => [y, y])].map(([v, n]) => h("option", {value: v}, n)));
    const ytoSel = h("select", {onchange: ev => { S.yto = ev.target.value; shown = 80; sync(); refresh(); }},
      [["", "Any year"], ...yearOptions.map(y => [y, y])].map(([v, n]) => h("option", {value: v}, n)));
    yfromSel.value = S.yfrom || "";
    ytoSel.value = S.yto || "";
    const cminInput = h("input", {class: "field", type: "number", step: "0.01", min: "0", placeholder: "Min %", value: numberOrEmpty(S.cmin),
      oninput: ev => { S.cmin = ev.target.value; shown = 80; sync(); refresh(); }});
    const cmaxInput = h("input", {class: "field", type: "number", step: "0.01", min: "0", placeholder: "Max %", value: numberOrEmpty(S.cmax),
      oninput: ev => { S.cmax = ev.target.value; shown = 80; sync(); refresh(); }});
    const currencies = [...new Set([...(D.currencies || []), ...D.bonds.map(b => b.cur)].filter(x => typeof x === "string" && x))].sort();
    const curSel = h("select", {onchange: ev => { S.cur = ev.target.value; shown = 80; sync(); refresh(); }},
      [["", "Any currency"], ...currencies.map(c => [c, c])].map(([v, n]) => h("option", {value: v}, n)));
    curSel.value = S.cur || "";
    const sortSel = h("select", {onchange: ev => { S.sort = ev.target.value; shown = 80; sync(); refresh(); }},
      SORTS.map(([v, n]) => h("option", {value: v}, n)));
    sortSel.value = S.sort;
    const input = h("input", {class: "field", type: "search", placeholder: "Ticker, company or issuer", value: S.q,
      oninput: ev => { S.q = ev.target.value; shown = 80; sync(); refresh(); }});
    const typeBtns = new Map(), typeSeg = h("div", {class: "seg", role: "group"}, TYPES.map(([k, label]) => {
      const b = h("button", {type: "button", "aria-pressed": String(k === S.type), onclick: () => { S.type = k; shown = 80; sync(); refresh(); }}, label);
      typeBtns.set(k, b); return b;
    }));
    const floatingBox = h("input", {type: "checkbox", checked: !!S.floating,
      onchange: ev => { S.floating = ev.target.checked; shown = 80; sync(); refresh(); }});
    const defBox = h("input", {type: "checkbox", checked: !!S.def,
      onchange: ev => { S.def = ev.target.checked; shown = 80; sync(); refresh(); }});
    const viewBtns = new Map(), viewSeg = h("div", {class: "seg", role: "group"}, VIEWS.map(([k, label]) => {
      const b = h("button", {type: "button", "aria-pressed": String(k === S.view), onclick: () => { S.view = k; sync(); refresh(); }}, label);
      viewBtns.set(k, b); return b;
    }));
    const yieldSel = h("select", {onchange: ev => {
      const b = D.bonds[+ev.target.value];
      if (b) selectBond(b);
    }});
    const yieldPrice = h("input", {class: "field", type: "number", step: "0.01", min: "0", placeholder: "Price per 100",
      oninput: () => renderYield()});
    const yieldTiles = h("div", {class: "tiles"});
    const countEl = h("div", {}), body = h("div", {});
    refs = {yearSel, sortSel, input, typeBtns, count: countEl, body, yfromSel, ytoSel, cminInput, cmaxInput,
      curSel, floatingBox, defBox, viewBtns, yieldSel, yieldPrice, yieldTiles};
    const chartBox = box("When do the bonds fall due?", "Bonds of listed US companies due from today onward, by year they mature.",
      switcher([["amount", "Amount sold"], ["count", "Number of bonds"]], mode =>
        h("div", {}, chartFor(D, mode),
          h("p", {class: "muted small"}, mode === "count"
            ? "How many bonds fall due each year; the last bar is everything due later."
            : "Amount sold in US dollars by the year the bond falls due, where the company reported it; bonds with no amount sold are left out of the bars."))));
    const yieldBox = box("Yield and spread", "Pick a bond and enter its price per 100 to see yield to maturity, current yield and the spread over the Treasury yield at the same maturity.",
      h("div", {class: "set bond-filters"},
        h("label", {}, "Bond", yieldSel),
        h("label", {}, "Price per 100", yieldPrice)),
      yieldTiles);
    root.replaceChildren(...[
      h("h1", {class: "rank-name"}, "Bond expiry ", h("span", {}, `${(s.bonds || D.bonds.length).toLocaleString("en-US")} bonds of ${(s.companies || 0).toLocaleString("en-US")} companies due from today`)),
      h("p", {class: "muted"}, [asOf ? `As of ${day(asOf)}` : null, "Amounts sold are in US dollars where reported; US funds report holdings quarterly and lag."].filter(Boolean).join(" · ")),
      h("div", {class: "tiles"}, tiles(D).map(([v, label]) => tile(v, label))),
      chartBox,
      yieldBox,
      h("div", {class: "set rank-filters bond-filters"},
        h("label", {}, "Due", yearSel),
        h("label", {}, "From year", yfromSel),
        h("label", {}, "To year", ytoSel),
        h("label", {}, "Coupon min %", cminInput),
        h("label", {}, "Coupon max %", cmaxInput),
        h("label", {}, "Currency", curSel),
        h("label", {}, "Sort", sortSel),
        h("label", {}, "Search", input)),
      h("div", {class: "bond-type"}, h("span", {class: "muted small"}, "Type"), typeSeg,
        h("label", {class: "muted small"}, floatingBox, " Floating only"),
        h("label", {class: "muted small"}, defBox, " In default")),
      h("div", {class: "bond-type"}, h("span", {class: "muted small"}, "View"), viewSeg),
      countEl, body,
    ]);
    refresh();
  }
  function draw() {
    S = {...BASE(), ...readHash()};
    if (D) { page(); return; }
    const root = $("page");
    document.title = "Bond expiry · " + APP;
    root.replaceChildren(h("h1", {}, "Bond expiry"), h("p", {class: "muted"}, "Loading bond maturities…"));
    const bondsWait = wait ||= fetch("stock-data/bond-expiries.json").then(r => {
      if (r.status === 404) return null;
      if (!r.ok) throw new Error(r.status);
      return r.json();
    }).then(x => prepare(x)).catch(e => { wait = null; throw e; });
    const ecWait = EC !== null ? Promise.resolve(EC) : (waitEc ||= fetch("stock-data/economy.json").then(r => r.ok ? r.json() : null).catch(() => null));
    Promise.all([bondsWait, ecWait]).then(([x, ec]) => { EC = ec || null; D = x; page(); })
      .catch(e => { console.error(e); root.replaceChildren(h("h1", {}, "Bond expiry"), h("p", {}, "Couldn't load the bond maturities. Reload the page to try again.")); });
  }
  return {draw, prepare, filter, ladder, tiles, couponText, amountText, dueText, readHash, hashFor,
    summaryTiles: tiles, TYPES, SORTS, VIEWS, windowRows, issuerSummary, yieldCalc, treasuryYield, yieldText, spreadText, BASE};
})();
if (typeof module !== "undefined") module.exports = BONDS;
