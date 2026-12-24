// The Shipping page: daily ship traffic and cargo volume through the world's maritime chokepoints, from
// stock-data/chokepoints.json (scripts/build_chokepoints.py). Needs ui.js. SHIPPING.draw() fills the page;
// the address holds the view: #?chokepoint=chokepoint6&range=1y&sort=total7&dir=desc
"use strict";
const SHIPPING = (() => {
  const RANGES = [["3m", "3 months", 92], ["1y", "1 year", 366], ["2y", "2 years", 735]];
  const TYPES = [
    ["tanker", "Tanker", S2],
    ["container", "Container", S1],
    ["dry_bulk", "Dry bulk", S3],
    ["general_cargo", "General cargo", "var(--good)"],
    ["roro", "Ro-ro", "var(--amber)"],
  ];
  let D = null, wait = null, S = {id: "chokepoint6", range: "1y", sort: "", dir: "desc"}, bound = false;

  const byId = id => (D && D.chokepoints || []).find(c => c.id === id) || null;
  const count = v => has(v) ? Math.round(v).toLocaleString("en-US") : "–";
  const avg = v => has(v) ? num(v, 1) : "–";
  const volume = v => has(v) ? big(v) + " t" : "–";
  const change = v => sgn(v, 0);
  const shareTxt = v => has(v) ? pct(v, 1) : "–";
  const missing = v => v == null || (typeof v === "number" && !isFinite(v));

  function readHash(hash = typeof location !== "undefined" ? location.hash : "") {
    const i = hash.indexOf("?"), p = new URLSearchParams(i >= 0 ? hash.slice(i + 1) : "");
    const range = RANGES.some(r => r[0] === p.get("range")) ? p.get("range") : "1y";
    const sort = Object.hasOwn(SORTS, p.get("sort") || "") ? p.get("sort") : "";
    const dir = sort && p.get("dir") === "asc" ? "asc" : "desc";
    return {id: p.get("chokepoint") || "chokepoint6", range, sort, dir};
  }
  function hashFor(s) {
    const p = new URLSearchParams();
    if (s.id && s.id !== "chokepoint6") p.set("chokepoint", s.id);
    if (s.range && s.range !== "1y") p.set("range", s.range);
    if (s.sort && Object.hasOwn(SORTS, s.sort)) {
      p.set("sort", s.sort);
      p.set("dir", s.dir === "asc" ? "asc" : "desc");
    }
    const q = p.toString();
    return "#" + (q ? "?" + q : "");
  }
  function sync() {
    if (typeof history !== "undefined" && history.replaceState) history.replaceState(null, "", hashFor(S) || "#");
  }
  function slice(cp, range = "1y", dates = null) {
    const spec = RANGES.find(r => r[0] === range) || RANGES[1];
    const all = (cp && cp.dates) || [];
    if (!all.length) return {x: [], i: []};
    const last = all[all.length - 1], dt = new Date(last + "T00:00:00Z");
    dt.setUTCDate(dt.getUTCDate() - spec[2]);
    const cutoff = dt.toISOString().slice(0, 10);
    const idx = all.map((d, i) => i).filter(i => all[i] >= cutoff);
    return {x: idx.map(i => all[i]), i: idx};
  }
  function view(cp, range = "1y") {
    const {x, i} = slice(cp, range);
    const pick = k => i.map(j => Array.isArray(cp[k]) ? cp[k][j] : null);
    return {x, total: pick("n_total"), tanker: pick("n_tanker"), cargo: pick("n_cargo"),
      container: pick("n_container"), dry_bulk: pick("n_dry_bulk"), general_cargo: pick("n_general_cargo"),
      roro: pick("n_roro"), capacity: pick("capacity"), capacity_tanker: pick("capacity_tanker"),
      capacity_cargo: pick("capacity_cargo")};
  }
  function shareView(cp, range = "1y") {
    const {x, i} = slice(cp, range);
    const pick = k => i.map(j => Array.isArray(cp[k]) ? cp[k][j] : null);
    const ratio = (a, b) => a.map((v, j) => has(v) && has(b[j]) && b[j] > 0 ? v / b[j] : null);
    const total = pick("n_total"), tanker = pick("n_tanker"), cap = pick("capacity"), capTanker = pick("capacity_tanker");
    return {x, ships: ratio(tanker, total), cargo: ratio(capTanker, cap)};
  }
  function mix(cp) {
    cp = cp || {};
    const l = cp.latest || {}, a7 = cp.avg7 || {}, a30 = cp.avg30 || {}, ch = cp.chg7 || {};
    return TYPES.map(([key, name]) => ({
      key, name, last: l[key] ?? null,
      share: has(l[key]) && has(l.total) && l.total > 0 ? l[key] / l.total : null,
      avg7: a7[key] ?? null, share7: has(a7[key]) && has(a7.total) && a7.total > 0 ? a7[key] / a7.total : null,
      avg30: a30[key] ?? null, chg7: ch[key] ?? null,
    }));
  }
  function summaryText(cp) {
    if (!cp || !cp.latest) return "";
    const a = cp.avg7 || {}, l = cp.latest;
    if (!has(a.total) || !has(a.tanker)) return l.date ? `Latest day ${day(l.date)}` : "";
    return `${cp.name}: ${avg(a.total)} ships a day, ${avg(a.tanker)} tankers`;
  }
  function rows(list) {
    return (list || []).map(c => ({
      id: c.id, name: c.name, latest: c.latest || {}, avg7: c.avg7 || {}, avg30: c.avg30 || {}, chg7: c.chg7 || {},
      share: c.share || {}, date: c.latest && c.latest.date,
    }));
  }
  const SORTS = {
    name: r => String(r.name || ""),
    total: r => r.latest && r.latest.total,
    total7: r => r.avg7 && r.avg7.total,
    chg7: r => r.chg7 && r.chg7.total,
    tanker: r => r.latest && r.latest.tanker,
    tanker7: r => r.avg7 && r.avg7.tanker,
    ship_share: r => r.share && r.share.avg7 && r.share.avg7.tanker,
    cargo_share: r => r.share && r.share.avg7 && r.share.avg7.tanker_cargo,
    cargo7: r => r.avg7 && r.avg7.capacity,
    cargo_chg7: r => r.chg7 && r.chg7.capacity,
    date: r => r.date || "",
  };
  function sortRows(list, sort, dir = "desc") {
    const out = (list || []).map(r => ({...r}));
    if (!sort || !Object.hasOwn(SORTS, sort)) return out;
    const get = SORTS[sort], sign = dir === "asc" ? 1 : -1;
    out.sort((a, b) => {
      const x = get(a), y = get(b), xm = missing(x), ym = missing(y);
      if (xm && ym) return String(a.name || "").localeCompare(String(b.name || ""));
      if (xm) return 1;
      if (ym) return -1;
      const d = typeof x === "string" || typeof y === "string"
        ? sign * String(x).localeCompare(String(y)) : sign * (x - y);
      return d || String(a.name || "").localeCompare(String(b.name || ""));
    });
    return out;
  }
  function extremes(list, get, n = 3) {
    const items = (list || []).map(c => ({id: c.id, name: c.name, value: get(c)})).filter(x => has(x.value) && isFinite(x.value));
    items.sort((a, b) => b.value - a.value || String(a.name || "").localeCompare(String(b.name || "")));
    return {top: items.slice(0, n), bottom: items.slice().reverse().slice(0, n)};
  }
  function leaders(list, n = 3) {
    const fields = {
      ships: c => c.avg7 && c.avg7.total,
      share: c => c.share && c.share.avg7 && c.share.avg7.tanker,
      cargo: c => c.avg7 && c.avg7.capacity,
    };
    const out = {};
    for (const [k, get] of Object.entries(fields)) out[k] = extremes(list, get, n);
    return out;
  }
  function heat(list, days = 14) {
    list = list || [];
    const all = new Set();
    for (const c of list) for (const d of (c && c.dates) || []) if (typeof d === "string") all.add(d);
    const x = [...all].sort().slice(-days);
    const out = list.map(c => {
      const at = new Map(), ds = (c && c.dates) || [], vs = (c && c.n_total) || [];
      for (let i = 0; i < ds.length; i++) if (typeof ds[i] === "string") at.set(ds[i], vs[i]);
      return {id: c.id, name: c.name, values: x.map(d => has(at.get(d)) ? at.get(d) : null)};
    });
    return {x, rows: out};
  }

  function pick(id) { S.id = id; sync(); page(); }
  function toggleSort(k) {
    if (S.sort === k) S.dir = S.dir === "asc" ? "desc" : "asc";
    else { S.sort = k; S.dir = k === "name" ? "asc" : "desc"; }
    sync(); page();
  }
  function sortableHead(cols) {
    return h("tr", {}, cols.map(c => {
      const active = S.sort === c.k;
      return h("th", {"aria-sort": active ? (S.dir === "asc" ? "ascending" : "descending") : null, class: c.k === "name" ? "l" : null},
        h("button", {type: "button", title: "Sort by " + c.n, onclick: () => toggleSort(c.k)},
          c.n + (active ? (S.dir === "asc" ? " ↑" : " ↓") : "")));
    }));
  }
  function leaderCard(title, block, fmt) {
    const line = r => h("div", {style: "display:flex;justify-content:space-between;gap:12px;padding:3px 0;align-items:baseline"},
      h("button", {type: "button", class: "link-btn", onclick: () => pick(r.id)}, r.name),
      h("b", {}, fmt(r.value)));
    const empty = h("div", {class: "muted small"}, "–");
    return h("div", {class: "card"}, h("h3", {}, title),
      h("div", {class: "muted small"}, "Most"),
      ...(block.top.length ? block.top.map(line) : [empty]),
      h("div", {class: "muted small", style: "margin-top:10px"}, "Fewest"),
      ...(block.bottom.length ? block.bottom.map(line) : [empty]));
  }
  const COLS = [
    {k: "name", n: "Chokepoint"},
    {k: "total", n: "Ships last day"},
    {k: "total7", n: "Ships a day (7d)"},
    {k: "chg7", n: "Change vs prior week"},
    {k: "tanker", n: "Tankers last day"},
    {k: "tanker7", n: "Tankers a day (7d)"},
    {k: "ship_share", n: "Tanker share of ships (7d)"},
    {k: "cargo_share", n: "Tanker share of cargo volume (7d)"},
    {k: "cargo7", n: "Cargo volume a day (7d)"},
    {k: "cargo_chg7", n: "Cargo change vs prior week"},
    {k: "date", n: "Through"},
  ];

  function page() {
    const root = $("page");
    document.title = "Shipping · " + APP;
    if (!D || !Array.isArray(D.chokepoints) || !D.chokepoints.length) {
      root.replaceChildren(h("h1", {}, "Shipping"), h("p", {class: "muted"}, "No shipping data is on file yet."));
      return;
    }
    let cp = byId(S.id);
    if (!cp) { cp = D.chokepoints[0]; S.id = cp.id; }
    if (!RANGES.some(r => r[0] === S.range)) S.range = "1y";
    const rangeLabel = (RANGES.find(r => r[0] === S.range) || RANGES[1])[1];
    const l = cp.latest || {}, a = cp.avg7 || {}, a30 = cp.avg30 || {}, sh = cp.share || {}, w = rangeLabel;
    const select = h("select", {onchange: ev => { S.id = ev.target.value; sync(); page(); }},
      D.chokepoints.map(c => h("option", {value: c.id}, c.name)));
    select.value = S.id;
    const rangeSeg = h("div", {class: "seg", role: "group"}, RANGES.map(([k, label]) =>
      h("button", {type: "button", "aria-pressed": String(k === S.range), onclick: ev => {
        S.range = k;
        for (const b of rangeSeg.querySelectorAll("button")) b.setAttribute("aria-pressed", String(b === ev.currentTarget));
        sync(); page();
      }}, label)));
    const v = view(cp, S.range), lab = d => MON[+d.slice(5, 7) - 1] + " " + d.slice(8, 10);
    const shipChart = chart({x: v.x, lab, full: day, w: 900, h: 270, name: `Daily ships through the ${cp.name}`,
      series: [{name: "All ships", v: v.total, col: S1}, {name: "Tankers", v: v.tanker, col: S2}],
      fmt: count, tick: v => num(v, 0), tip: count});
    const cargoChart = chart({x: v.x, lab, full: day, w: 900, h: 240, name: `Daily cargo volume through the ${cp.name}`,
      series: [{name: "All ships", v: v.capacity, col: S1}, {name: "Tankers", v: v.capacity_tanker, col: S2}],
      fmt: volume, tick: big, tip: volume});

    const mixRows = [{key: "total", name: "All ships", last: l.total, share: has(l.total) ? 1 : null,
      avg7: a.total, share7: has(a.total) ? 1 : null, avg30: a30.total, chg7: (cp.chg7 || {}).total}, ...mix(cp)];
    const mixTable = table(
      ["Vessel type", "Latest day", "Share last day", "7-day average", "30-day average", "Share (7d)", "Change vs prior week"].map(x => x),
      mixRows.map(x => [x.name, h("td", {}, count(x.last)), h("td", {}, shareTxt(x.share)), h("td", {}, avg(x.avg7)),
        h("td", {}, avg(x.avg30)), h("td", {}, shareTxt(x.share7)), h("td", {class: tone(x.chg7)}, change(x.chg7))]));
    const typeChart = chart({x: v.x, lab, full: day, w: 900, h: 270, name: `Daily ships by vessel type through the ${cp.name}`,
      series: TYPES.map(([k, name, col]) => ({name, v: v[k], col})),
      fmt: count, tick: v => num(v, 0), tip: count});
    const sv = shareView(cp, S.range);
    const shareChart = chart({x: sv.x, lab, full: day, w: 900, h: 240, name: `Tanker share through the ${cp.name}`,
      series: [{name: "Share of ships", v: sv.ships, col: S2}, {name: "Share of cargo volume", v: sv.cargo, col: S1}],
      fmt: v => pct(v, 1), tick: v => pct(v, 0), tip: v => pct(v, 1)});

    const lead = leaders(D.chokepoints, 3);
    const leaderCards = h("div", {class: "cards"}, [
      leaderCard("Ships a day", lead.ships, avg),
      leaderCard("Tanker share of ships", lead.share, v => pct(v, 1)),
      leaderCard("Cargo volume a day", lead.cargo, volume),
    ]);
    const hm = heat(D.chokepoints, 14);
    const heatTable = hm.x.length && hm.rows.length ? h("div", {class: "scroll"},
      h("table", {class: "heat"},
        h("thead", {}, h("tr", {}, h("th", {}, "Chokepoint"),
          hm.x.map(d => h("th", {title: day(d)}, +d.slice(8, 10) + " " + MON[+d.slice(5, 7) - 1])))),
        h("tbody", {}, hm.rows.map(r => {
          const vals = r.values.filter(has), max = vals.length ? Math.max(...vals) : 0;
          return h("tr", {}, h("th", {scope: "row"}, h("button", {type: "button", class: "link-btn", onclick: () => pick(r.id)}, r.name)),
            r.values.map((val, i) => {
              if (!has(val)) return h("td", {class: "na", title: `${day(hm.x[i])}: no data`, style: "color:var(--muted)"}, "–");
              const p = max > 0 ? Math.round(8 + 46 * Math.min(1, val / max)) : 0;
              return h("td", {title: `${day(hm.x[i])}: ${count(val)} ships`,
                style: `background:color-mix(in srgb, var(--s1) ${p}%, var(--card))`}, count(val));
            }));
        })))) : h("p", {class: "muted"}, "No daily history to draw this.");

    const list = sortRows(rows(D.chokepoints), S.sort, S.dir);
    const bodyRows = list.map(r => {
      const sh7 = (r.share && r.share.avg7) || {};
      return h("tr", {class: r.id === cp.id ? "on" : null},
        h("td", {}, h("button", {type: "button", class: "link-btn", onclick: () => pick(r.id)}, r.name)),
        h("td", {}, count(r.latest.total)),
        h("td", {}, avg(r.avg7.total)),
        h("td", {class: tone(r.chg7.total)}, change(r.chg7.total)),
        h("td", {}, count(r.latest.tanker)),
        h("td", {}, avg(r.avg7.tanker)),
        h("td", {}, shareTxt(sh7.tanker)),
        h("td", {}, shareTxt(sh7.tanker_cargo)),
        h("td", {}, volume(r.avg7.capacity)),
        h("td", {class: tone(r.chg7.capacity)}, change(r.chg7.capacity)),
        h("td", {}, r.date ? day(r.date) : "–"));
    });
    const everyTable = h("div", {class: "scroll"}, h("table", {},
      h("thead", {}, sortableHead(COLS)), h("tbody", {}, bodyRows)));

    const tiles = h("div", {class: "tiles"}, [
      tile(count(l.total), `ships on ${l.date ? day(l.date) : "the latest day"}`),
      tile(count(l.tanker), "tankers that day"),
      tile(avg(a.total), "ships a day, 7-day average"),
      tile(avg(a.tanker), "tankers a day, 7-day average"),
      tile(shareTxt(sh.avg7 && sh.avg7.tanker), "tanker share of ships, 7-day average"),
      tile(shareTxt(sh.avg7 && sh.avg7.tanker_cargo), "tanker share of cargo volume, 7-day average"),
      tile(change(cp.chg7 && cp.chg7.total), "change in ships from the week before"),
      tile(volume(a.capacity), "cargo volume a day, 7-day average"),
    ]);
    const meta = [D.as_of ? `As of ${day(D.as_of)}` : null, D.fetched ? `data fetched ${day(D.fetched)}` : null].filter(Boolean).join(" · ");
    root.replaceChildren(...[
      h("h1", {class: "rank-name"}, "Shipping ", h("span", {}, summaryText(cp))),
      meta ? h("p", {class: "muted"}, meta) : null,
      h("div", {class: "set rank-filters ship-controls"},
        h("label", {}, "Chokepoint", select),
        h("div", {class: "ship-range"}, h("span", {class: "muted small"}, "Period"), rangeSeg)),
      tiles,
      box("Daily ships", `${cp.name}, last ${w}; hover or use the arrow keys to read a day.`, shipChart,
        h("p", {class: "muted small"}, `Ships crossing the ${cp.name} each day; tankers carry oil and fuel.`)),
      box("Daily cargo volume", `${cp.name}, last ${w}; estimated metric tons carried through.`, cargoChart,
        h("p", {class: "muted small"}, "Estimated cargo volume on ships crossing each day, in metric tons; tankers carry oil and fuel.")),
      h("h2", {}, "Vessel types"),
      box("Vessel mix by type", "Latest-day mix and averages by vessel type; share is of all ships.", mixTable),
      box("Daily ships by vessel type", `${cp.name}, last ${w}; hover or use the arrow keys to read a day.`, typeChart,
        h("p", {class: "muted small"}, "Ships a day by vessel type; tankers carry oil and fuel.")),
      box("Tanker share", `${cp.name}, last ${w}; hover or use the arrow keys to read a day.`, shareChart,
        h("p", {class: "muted small"}, "Tanker share of ships and of estimated cargo volume each day.")),
      h("h2", {}, "Compare chokepoints"),
      h("div", {class: "muted small"}, "Top and bottom three chokepoints by each measure, 7-day average; pick a name to show it above."),
      leaderCards,
      box("Ships a day, last 14 days", "Every chokepoint over the last 14 days; darker is busier within each row.", heatTable),
      h("h2", {}, "Every chokepoint"),
      h("p", {class: "muted small"}, "Click a column to sort, or a name to show it above."),
      everyTable,
    ].filter(Boolean));
  }
  function draw() {
    S = readHash();
    if (!bound && typeof addEventListener !== "undefined") { bound = true; addEventListener("hashchange", () => { S = readHash(); page(); }); }
    if (D) { page(); return; }
    const root = $("page");
    document.title = "Shipping · " + APP;
    root.replaceChildren(h("h1", {}, "Shipping"), h("p", {class: "muted"}, "Loading shipping traffic…"));
    (wait ||= fetch("stock-data/chokepoints.json").then(r => {
      if (r.status === 404) return {};
      if (!r.ok) throw new Error(r.status);
      return r.json();
    }).then(x => x || {}).catch(e => { wait = null; throw e; })).then(x => { D = x; page(); })
      .catch(e => { console.error(e); root.replaceChildren(h("h1", {}, "Shipping"), h("p", {}, "Couldn't load the shipping data. Reload the page to try again.")); });
  }
  return {draw, readHash, hashFor, slice, view, shareView, mix, rows, summaryText, sortRows, leaders, heat, RANGES, SORTS, count, avg, volume, change, shareTxt};
})();
if (typeof module !== "undefined") module.exports = SHIPPING;
