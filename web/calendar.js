// The Rankings page's Calendar tab: upcoming earnings, ex-dividend and dividend payment dates across the site's companies,
// from stock-data/calendar.json (scripts/build_estimates.py). Needs ui.js. The address holds the view:
// #calendar?type=earnings&days=30&size=2e9&q=apple
"use strict";
const CALENDAR = (() => {
  const TYPES = [["all", "All"], ["earnings", "Earnings"], ["exdiv", "Ex-dividend"], ["dividend", "Dividend payments"]];
  const TYPE_NAME = {earnings: "Earnings", exdiv: "Ex-dividend", dividend: "Dividend payment"};
  const TYPE_ORDER = {earnings: 0, exdiv: 1, dividend: 2};
  const DAYS = [["7", "7 days"], ["30", "30 days"], ["60", "60 days"]];
  const SIZES = [["0", "Any size"], ["2e9", "Over $2 billion"], ["1e10", "Over $10 billion"], ["5e10", "Over $50 billion"], ["2e11", "Over $200 billion"]];
  const ISO = /^\d{4}-\d{2}-\d{2}$/, MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  const ok = v => typeof v === "number" && Number.isFinite(v);
  const pad2 = n => String(n).padStart(2, "0");
  const stamp = d => {
    if (typeof d !== "string" || !ISO.test(d)) return null;
    const t = Date.parse(d + "T00:00:00Z");
    return Number.isNaN(t) || new Date(t).toISOString().slice(0, 10) !== d ? null : t;
  };
  const utc = d => { const t = stamp(d); return t == null ? null : new Date(t); };
  const nthSunday = (year, month, n) => {
    const first = new Date(Date.UTC(year, month - 1, 1)).getUTCDay();
    return 1 + ((7 - first) % 7) + 7 * (n - 1);
  };
  const math = {
    isDate(d) { return stamp(d) != null; },
    diffDays(a, b) { const x = stamp(a), y = stamp(b); return x == null || y == null ? null : Math.round((y - x) / 864e5); },
    upcoming(d, asOf, days = 60) { const n = math.diffDays(asOf, d); return n != null && n >= 0 && n <= days; },
    zone(d) {                                  // US Eastern daylight saving time, by calendar date
      const x = utc(d); if (!x) return "";
      const y = x.getUTCFullYear();
      const start = `${y}-03-${pad2(nthSunday(y, 3, 2))}`, end = `${y}-11-${pad2(nthSunday(y, 11, 1))}`;
      return d >= start && d < end ? "EDT" : "EST";
    },
    clock(t, d) {
      const m = /^(\d{1,2}):(\d{2})$/.exec(String(t || ""));
      if (!m) return null;
      let h = +m[1], mi = +m[2];
      if (h > 23 || mi > 59) return null;
      const ap = h < 12 ? "am" : "pm";
      h = h % 12 || 12;
      const z = math.zone(d);
      return `${h}:${pad2(mi)} ${ap}${z ? " " + z : ""}`;
    },
    monthDay(d) { const x = utc(d); return x ? `${MONTHS[x.getUTCMonth()]} ${x.getUTCDate()}` : ""; },
    shortDate(d, asOf) {
      const x = utc(d); if (!x) return "";
      const y = x.getUTCFullYear();
      const s = `${WEEKDAYS[x.getUTCDay()]}, ${MONTHS[x.getUTCMonth()]} ${x.getUTCDate()}`;
      return asOf && String(asOf).slice(0, 4) !== String(y) ? `${s}, ${y}` : s;
    },
    heading(d, asOf) {
      if (!math.isDate(d)) return "";
      const s = math.shortDate(d, asOf);
      return d === asOf ? `Today · ${s}` : s;
    },
    typeLabel(type) { return TYPE_NAME[type] || ""; }
  };
  function sortEvents(events) {
    return [...(events || [])].sort((a, b) => String(a.d || "").localeCompare(String(b.d || "")) ||
      (TYPE_ORDER[a.type] ?? 9) - (TYPE_ORDER[b.type] ?? 9) ||
      String(a.t || "").localeCompare(String(b.t || "")) || String(a.name || "").localeCompare(String(b.name || "")));
  }
  function filterEvents(events, q = {}) {
    const type = TYPES.some(x => x[0] === q.type) ? q.type : "all";
    const days = DAYS.some(x => +x[0] === +q.days) ? +q.days : 60;
    const size = Number.isFinite(+q.size) && +q.size > 0 ? +q.size : 0;
    const query = String(q.q || "").trim().toLowerCase();
    const asOf = math.isDate(q.asOf) ? q.asOf : null;
    return sortEvents((Array.isArray(events) ? events : []).filter(e => {
      if (!e || !math.isDate(e.d) || !Object.hasOwn(TYPE_NAME, e.type)) return false;
      if (type !== "all" && e.type !== type) return false;
      if (asOf && !math.upcoming(e.d, asOf, days)) return false;
      if (size > 0 && (!ok(e.cap) || e.cap < size)) return false;
      if (query && ![e.t, e.name].some(s => String(s || "").toLowerCase().includes(query))) return false;
      return true;
    }));
  }
  function groupEvents(events, asOf) {
    const groups = [];
    for (const e of sortEvents(events)) {
      if (!groups.length || groups[groups.length - 1].d !== e.d)
        groups.push({d: e.d, heading: math.heading(e.d, asOf), rows: []});
      groups[groups.length - 1].rows.push(e);
    }
    return groups;
  }
  function counts(events, asOf, days = 7) {
    const out = {earnings: 0, exdiv: 0, dividend: 0};
    for (const e of Array.isArray(events) ? events : [])
      if (e && Object.hasOwn(TYPE_NAME, e.type) && math.upcoming(e.d, asOf, days)) out[e.type]++;
    return out;
  }
  function nextEvent(events, asOf) {
    const rows = sortEvents((Array.isArray(events) ? events : []).filter(e =>
      e && math.isDate(e.d) && Object.hasOwn(TYPE_NAME, e.type) && math.diffDays(asOf, e.d) >= 0));
    return rows[0] || null;
  }
  const eventHref = e => "company.html#" + encodeURIComponent(e.t || "") + (e.type === "earnings" ? "/anr" : "");

  let D, wait = null, S = null, refs = null;
  function readHash(hash = location.hash) {
    const i = hash.indexOf("?"), p = new URLSearchParams(i >= 0 ? hash.slice(i + 1) : "");
    const type = TYPES.some(x => x[0] === p.get("type")) ? p.get("type") : "all";
    const days = DAYS.some(x => x[0] === p.get("days")) ? p.get("days") : "60";
    const size = SIZES.some(x => x[0] === p.get("size")) ? p.get("size") : "0";
    return {type, days, size, q: p.get("q") || ""};
  }
  function sync() {
    if (!location.hash.startsWith("#calendar")) return;
    const p = new URLSearchParams();
    if (S.type !== "all") p.set("type", S.type);
    if (S.days !== "60") p.set("days", S.days);
    if (S.size !== "0") p.set("size", S.size);
    if (S.q) p.set("q", S.q);
    const s = p.toString();
    history.replaceState(null, "", "#calendar" + (s ? "?" + s : ""));
  }
  function eventRow(e) {
    const t = math.clock(e.time, e.d);
    return h("tr", {},
      h("td", {}, math.monthDay(e.d)),
      h("td", {}, h("span", {class: "cal-tag cal-" + e.type}, TYPE_NAME[e.type])),
      h("td", {class: "l cal-company"}, h("a", {href: eventHref(e)}, e.t), e.name ? h("span", {class: "cal-name"}, e.name) : null),
      h("td", {class: "cal-time"}, t || "–", e.est ? h("span", {class: "cal-est"}, "(estimated)") : null));
  }
  function tiles() {
    const events = Array.isArray(D.events) ? D.events : [], c = counts(events, D.as_of, 7), next = nextEvent(events, D.as_of);
    const out = [tile(String(c.earnings), "earnings in the next 7 days"), tile(String(c.exdiv), "ex-dividend dates in the next 7 days")];
    out.push(next ? tile(math.monthDay(next.d), `next event: ${next.t} ${TYPE_NAME[next.type].toLowerCase()}${next.est ? " (estimated)" : ""}`)
      : tile("–", "next event"));
    return h("div", {class: "tiles"}, out);
  }
  function refresh() {
    if (!refs) return;
    refs.clear.hidden = !(S.q || S.type !== "all" || S.days !== "60" || S.size !== "0");
    if (refs.input.value !== S.q) refs.input.value = S.q;
    if (refs.sizeSel.value !== S.size) refs.sizeSel.value = S.size;
    for (const [k, b] of refs.typeBtns) b.setAttribute("aria-pressed", String(k === S.type));
    for (const [k, b] of refs.dayBtns) b.setAttribute("aria-pressed", String(k === S.days));
    const all = Array.isArray(D.events) ? D.events : [], rows = filterEvents(all, {...S, asOf: D.as_of});
    const filtered = S.type !== "all" || S.days !== "60" || S.size !== "0" || S.q.trim() !== "";
    refs.count.replaceChildren(filtered ? h("p", {class: "muted small"}, `Showing ${rows.length} of ${all.length} upcoming events.`) : "");
    if (!rows.length) {
      refs.body.replaceChildren(h("p", {class: filtered ? "note" : "muted"}, filtered ? "No events match these filters." : "No upcoming events on file yet."));
      return;
    }
    refs.body.replaceChildren(...groupEvents(rows, D.as_of).map(g => h("section", {class: "cal-group"},
      h("h2", {class: "cal-date"}, g.heading),
      h("div", {class: "scroll cal-scroll"}, h("table", {class: "cal-table"},
        h("thead", {}, h("tr", {}, h("th", {}, "Date"), h("th", {}, "Event"), h("th", {}, "Company"), h("th", {}, "Time (New York)"))),
        h("tbody", {}, g.rows.map(eventRow)))))));
  }
  function page() {
    const root = $("page");
    document.title = "Calendar · " + APP;
    const events = D && Array.isArray(D.events) ? D.events : [];
    if (!D || !events.length) {
      refs = null;
      root.replaceChildren(h("h1", {class: "rank-name"}, "Calendar"),
        h("p", {class: "muted"}, "No upcoming events on file yet."),
        h("p", {class: "muted small"}, "Dates come from company and analyst indications and can change."));
      return;
    }
    const asOf = math.isDate(D.as_of) ? D.as_of : null, through = math.isDate(D.through) ? D.through : null;
    const input = h("input", {class: "field", type: "search", placeholder: "Ticker or company", value: S.q,
      oninput: ev => { S.q = ev.target.value; sync(); refresh(); }});
    const sizeSel = h("select", {onchange: ev => { S.size = ev.target.value; sync(); refresh(); }},
      SIZES.map(([v, n]) => h("option", {value: v}, n)));
    sizeSel.value = S.size;
    const clear = h("button", {class: "btn cal-clear", type: "button", onclick: () => {
      S = {type: "all", days: "60", size: "0", q: ""};
      input.value = ""; sizeSel.value = "0"; sync(); refresh();
    }}, "Clear filters");
    const typeBtns = new Map(), dayBtns = new Map();
    const seg = (items, current, map, pick) => {
      const box = h("div", {class: "seg", role: "group"});
      for (const [k, label] of items) {
        const button = h("button", {type: "button", "aria-pressed": String(k === current), onclick: () => { pick(k); sync(); refresh(); }}, label);
        map.set(k, button); box.append(button);
      }
      return box;
    };
    const typeSeg = seg(TYPES, S.type, typeBtns, k => { S.type = k; });
    const daySeg = seg(DAYS, S.days, dayBtns, k => { S.days = k; });
    const count = h("div", {}), body = h("div", {});
    refs = {input, sizeSel, clear, typeBtns, dayBtns, count, body};
    const children = [
      h("h1", {class: "rank-name"}, "Calendar ", h("span", {}, `${events.length} upcoming events · to ${through ? day(through) : "–"}`)),
      h("p", {class: "muted"}, "Dates come from company and analyst indications and can change; dates marked estimated are not confirmed."),
    ];
    if (D.stale) children.push(h("p", {class: "note"}, `The event dates are from ${D.estimates_at ? day(D.estimates_at) : "an older snapshot"}; the next refresh updates them.`));
    children.push(tiles(),
      h("div", {class: "set rank-filters cal-filters"},
        h("label", {}, "Search", input),
        h("label", {}, "Market value", sizeSel),
        clear),
      h("div", {class: "cal-controls"},
        h("div", {class: "cal-control"}, h("span", {class: "cal-label"}, "Event"), typeSeg),
        h("div", {class: "cal-control"}, h("span", {class: "cal-label"}, "Days ahead"), daySeg)),
      count, body);
    root.replaceChildren(...children);
    refresh();
  }
  const load = () => wait ||= fetch("stock-data/calendar.json")
    .then(r => { if (r.status === 404) return null; if (!r.ok) throw new Error(r.status); return r.json(); })
    .then(x => { D = x && Array.isArray(x.events) ? x : null; return D; })
    .catch(e => { wait = null; throw e; });
  function draw() {
    S = readHash();
    if (D !== undefined) { page(); return; }
    const root = $("page");
    document.title = "Calendar · " + APP;
    root.replaceChildren(h("h1", {}, "Calendar"), h("p", {class: "muted"}, "Loading upcoming events…"));
    load().then(() => { if (/^#calendar(\?|$|\/)/.test(location.hash)) page(); })
      .catch(() => { root.replaceChildren(h("h1", {}, "Calendar"), h("p", {}, "Couldn't load the calendar. Reload the page to try again.")); });
  }
  return {draw, math, filterEvents, groupEvents, counts, nextEvent, eventHref, sortEvents, readHash, TYPES, DAYS, SIZES};
})();
if (typeof module !== "undefined") module.exports = CALENDAR;
