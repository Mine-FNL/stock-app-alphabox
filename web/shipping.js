// The Shipping page: daily ship traffic and cargo volume through the world's maritime chokepoints, from
// stock-data/chokepoints.json (scripts/build_chokepoints.py). Needs ui.js. SHIPPING.draw() fills the page;
// the address holds the view: #chokepoint=chokepoint6&range=1y
"use strict";
const SHIPPING = (() => {
  const RANGES = [["3m", "3 months", 92], ["1y", "1 year", 366], ["2y", "2 years", 735]];
  let D = null, wait = null, S = {id: "chokepoint6", range: "1y"}, bound = false;

  const byId = id => (D && D.chokepoints || []).find(c => c.id === id) || null;
  const count = v => has(v) ? Math.round(v).toLocaleString("en-US") : "–";
  const avg = v => has(v) ? num(v, 1) : "–";
  const volume = v => has(v) ? big(v) + " t" : "–";
  const change = v => sgn(v, 0);

  function readHash(hash = typeof location !== "undefined" ? location.hash : "") {
    const i = hash.indexOf("?"), p = new URLSearchParams(i >= 0 ? hash.slice(i + 1) : "");
    const range = RANGES.some(r => r[0] === p.get("range")) ? p.get("range") : "1y";
    return {id: p.get("chokepoint") || "chokepoint6", range};
  }
  function hashFor(s) {
    const p = new URLSearchParams();
    if (s.id && s.id !== "chokepoint6") p.set("chokepoint", s.id);
    if (s.range && s.range !== "1y") p.set("range", s.range);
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
    return {x, total: pick("n_total"), tanker: pick("n_tanker"), capacity: pick("capacity"), capacity_tanker: pick("capacity_tanker")};
  }
  function summaryText(cp) {
    if (!cp || !cp.latest) return "";
    const a = cp.avg7 || {}, l = cp.latest;
    if (!has(a.total) || !has(a.tanker)) return l.date ? `Latest day ${day(l.date)}` : "";
    return `${cp.name}: ${avg(a.total)} ships a day, ${avg(a.tanker)} tankers`;
  }
  function rows(list) {
    return (list || []).map(c => ({
      id: c.id, name: c.name, latest: c.latest || {}, avg7: c.avg7 || {}, chg7: c.chg7 || {},
      date: c.latest && c.latest.date,
    }));
  }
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
    const l = cp.latest || {}, a = cp.avg7 || {}, w = rangeLabel;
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
    const list = rows(D.chokepoints);
    const tableRows = list.map(r => {
      const n = x => h("button", {type: "button", class: "link-btn", onclick: () => { S.id = x.id; sync(); page(); }}, x.name);
      return [n(r), h("td", {}, count(r.latest.total)), h("td", {}, avg(r.avg7.total)),
        h("td", {class: tone(r.chg7 && r.chg7.total)}, change(r.chg7 && r.chg7.total)),
        h("td", {}, count(r.latest.tanker)), h("td", {}, avg(r.avg7.tanker)),
        h("td", {}, volume(r.avg7.capacity)), h("td", {}, r.date ? day(r.date) : "–")];
    });
    const tiles = h("div", {class: "tiles"}, [
      tile(count(l.total), `ships on ${l.date ? day(l.date) : "the latest day"}`),
      tile(count(l.tanker), "tankers that day"),
      tile(avg(a.total), "ships a day, 7-day average"),
      tile(avg(a.tanker), "tankers a day, 7-day average"),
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
      h("h2", {}, "Every chokepoint"),
      h("p", {class: "muted small"}, "Latest day and 7-day averages; pick a chokepoint to show it above."),
      table(["Chokepoint", "Ships last day", "Ships a day (7d)", "Change vs prior week", "Tankers last day", "Tankers a day (7d)", "Cargo volume a day (7d)", "Through"], tableRows),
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
  return {draw, readHash, hashFor, slice, view, rows, summaryText, RANGES, count, avg, volume, change};
})();
if (typeof module !== "undefined") module.exports = SHIPPING;
