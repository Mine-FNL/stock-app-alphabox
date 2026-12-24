// Watchlist alert rules, kept in this browser:
//   research-alerts        [{id, t, type, value?, lens?, kind?, created?}], type: above|below|day|filing|lens|event
//   research-alert-state   {ruleId: {on?, date?, base?, seen?, pending?}}, what each rule has seen and whether it fired
// An alert stays in pending until acknowledged, and fires again only when the condition resets or new data arrives.
// Evaluation is pure and runs in node for tests; the form and sections need ui.js. Needs ALERTS loaded before watchlist.js.
"use strict";
const ALERTS = (() => {
  const RULES_KEY = "research-alerts", STATE_KEY = "research-alert-state";
  const TYPES = [["above", "Price above"], ["below", "Price below"], ["day", "Day move at least"], ["filing", "New filing or 8-K"], ["lens", "Lens score moved"], ["event", "Upcoming event within"]];
  const TYPE_NAME = Object.fromEntries(TYPES);
  const LENSES = {value: "Value", quality: "Quality", growth: "Growth", momentum: "Momentum", stability: "Stability", payout: "Payout"};
  const EVENTS = {any: "Any event", earnings: "Earnings", exdiv: "Ex-dividend", dividend: "Dividend payment"};
  const EVENT_TYPE = {earnings: "Earnings", exdiv: "Ex-dividend", dividend: "Dividend payment"};
  const FORM = {"8-K": "8-K", "13G": "Schedule 13G", "13D": "Schedule 13D", NT: "Late filing notice", TO: "Tender offer"};
  const ISO = /^\d{4}-\d{2}-\d{2}$/;

  const stamp = d => { if (typeof d !== "string" || !ISO.test(d)) return null; const t = Date.parse(d + "T00:00:00Z"); return Number.isNaN(t) || new Date(t).toISOString().slice(0, 10) !== d ? null : t; };
  const diffDays = (a, b) => { const x = stamp(a), y = stamp(b); return x == null || y == null ? null : Math.round((y - x) / 864e5); };
  const read = (k, d) => { try { const v = JSON.parse(localStorage.getItem(k)); return v == null ? d : v; } catch { return d; } };
  const write = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} };
  const todayIso = () => { const t = new Date(); return `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, "0")}-${String(t.getDate()).padStart(2, "0")}`; };
  const newId = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 7);
  const tickLink = t => h("a", {href: "company.html#" + encodeURIComponent(t)}, t);

  // company data helpers
  const closeOf = c => has(c && c.close) ? c.close : c && c.px && c.px.v && c.px.v.length ? c.px.v[c.px.v.length - 1] : null;
  const prevClose = c => c && c.px && c.px.v && c.px.v.length > 1 ? c.px.v[c.px.v.length - 2] : null;
  const dayMove = c => { const a = closeOf(c), b = prevClose(c); return has(a) && has(b) && b > 0 ? a / b - 1 : null; };
  const lensValues = c => Object.fromEntries(Object.entries((c && c.lens) || {}).filter(([, v]) => Array.isArray(v) && has(v[0])).map(([z, v]) => [z, v[0]]));

  function filingItems(c, ix) {
    const out = [], got = new Set();
    const add = (key, date, form, words) => { if (!date || got.has(key)) return; got.add(key); out.push({key, date, form: form || "", words: Array.isArray(words) ? words : []}); };
    for (const e of (c && c.events) || []) if (Array.isArray(e) && e[0]) add(e[0] + "|" + e[3] + "|" + (e[1] || []).join(";"), e[0], e[3], e[1]);
    for (const n of (ix && ix.notable) || []) if (Array.isArray(n) && n[1] === c.t) add(n[0] + "|" + n[2] + "|" + (n[3] || []).join(";"), n[0], n[2], n[3]);
    return out.sort((a, b) => b.date.localeCompare(a.date));
  }
  const eventKey = e => `${e.t}|${e.type}|${e.d}${e.time ? "|" + e.time : ""}`;
  function eventsFor(cal, t, kind, days, asOf) {
    const list = cal && Array.isArray(cal.events) ? cal.events : [];
    return list.filter(e => e && e.t === t && Object.hasOwn(EVENT_TYPE, e.type) && stamp(e.d) != null &&
      (!kind || kind === "any" || e.type === kind) && ((d) => d != null && d >= 0 && d <= days)(diffDays(asOf, e.d)));
  }

  // rules
  function cleanRule(r) {
    if (!r || typeof r !== "object" || Array.isArray(r)) return null;
    const type = typeof r.type === "string" && Object.hasOwn(TYPE_NAME, r.type) ? r.type : null;
    const t = String(r.t || "").trim().toUpperCase();
    if (!type || !/^[A-Z0-9.\-]{1,16}$/.test(t)) return null;
    const rule = {id: typeof r.id === "string" && r.id ? r.id : newId(), t, type};
    if (type !== "filing") {
      const v = +r.value;
      if (!Number.isFinite(v) || v <= 0) return null;
      if (type === "event" && (!Number.isInteger(v) || v > 60)) return null;
      rule.value = v;
      if (type === "lens") rule.lens = r.lens && Object.hasOwn(LENSES, r.lens) ? r.lens : "any";
      if (type === "event") rule.kind = r.kind && Object.hasOwn(EVENTS, r.kind) ? r.kind : "any";
    }
    if (typeof r.created === "string" && stamp(r.created)) rule.created = r.created;
    return rule;
  }
  function describe(r) {
    if (!r) return "";
    if (r.type === "above") return `${r.t} price above $${num(r.value)}`;
    if (r.type === "below") return `${r.t} price below $${num(r.value)}`;
    if (r.type === "day") return `${r.t} day move at least ${num(r.value, r.value % 1 ? 1 : 0)}%`;
    if (r.type === "filing") return `${r.t} new filing or 8-K`;
    if (r.type === "lens") return `${r.t} ${r.lens && r.lens !== "any" ? LENSES[r.lens] + " lens" : "any lens"} score moved at least ${num(r.value, r.value % 1 ? 1 : 0)} points`;
    if (r.type === "event") return `${r.t} ${r.kind && r.kind !== "any" ? EVENTS[r.kind].toLowerCase() : "any calendar event"} within ${num(r.value, 0)} day${r.value === 1 ? "" : "s"}`;
    return "";
  }
  function initial(rule, c, ix) {
    if (!rule) return {};
    if (rule.type === "filing") return {seen: c ? filingItems(c, ix).map(x => x.key) : []};
    if (rule.type === "lens") return {base: c ? lensValues(c) : {}};
    return {};
  }

  // evaluate every rule against the loaded company data and calendar; returns the next saved state, pending alerts to show,
  // and the alerts newly fired on this call (for browser notifications)
  function evaluate(rules, ctx, saved) {
    const companies = (ctx && ctx.companies) || {}, ix = (ctx && ctx.ix) || {}, cal = (ctx && ctx.calendar) || null;
    const asOf = (ctx && ctx.asOf) || (cal && cal.as_of) || ix.prices || null;
    const old = saved && typeof saved === "object" && !Array.isArray(saved) ? saved : {};
    const next = {}, shown = [], fresh = [];
    for (const rule of Array.isArray(rules) ? rules : []) {
      if (!rule || !rule.id || !Object.hasOwn(TYPE_NAME, rule.type)) continue;
      const prev = old[rule.id] && typeof old[rule.id] === "object" && !Array.isArray(old[rule.id]) ? old[rule.id] : {};
      const st = {...prev};
      if (prev.base && typeof prev.base === "object") st.base = {...prev.base};
      if (Array.isArray(prev.seen)) st.seen = [...prev.seen];
      const c = companies[rule.t] || null, date = (c && c.price_date) || ix.prices || null;
      let fire = null;
      if (rule.type === "above" || rule.type === "below") {
        const close = c ? closeOf(c) : null;
        if (has(close)) {
          const cond = rule.type === "above" ? close > rule.value : close < rule.value, was = !!st.on;
          if (!cond) st.on = false;
          else {
            if (!was && !st.pending) fire = {ruleId: rule.id, t: rule.t, name: (c && c.name) || "", type: rule.type, date,
              text: rule.type === "above" ? `Price is above $${num(rule.value)}` : `Price is below $${num(rule.value)}`, figure: `$${num(close)}`};
            st.on = true;
          }
        }
      } else if (rule.type === "day") {
        const m = c ? dayMove(c) : null, close = c ? closeOf(c) : null;
        const d = c && c.px && c.px.end && c.px.end.length ? c.px.end[c.px.end.length - 1] : date;
        if (has(m) && has(close) && d && Math.abs(m) >= rule.value / 100 && st.date !== d) {
          fire = {ruleId: rule.id, t: rule.t, name: (c && c.name) || "", type: rule.type, date: d,
            text: `${m > 0 ? "Rose" : "Fell"} ${pct(Math.abs(m))} in a day`, figure: `$${num(close)}`};
          st.date = d;
        }
      } else if (rule.type === "filing") {
        if (c) {
          const items = filingItems(c, ix), keys = items.map(x => x.key);
          if (!Array.isArray(prev.seen)) st.seen = keys;
          else {
            const seen = new Set(st.seen), made = items.filter(x => !seen.has(x.key));
            if (made.length) {
              const top = made[0], form = FORM[top.form] || top.form || "Filing";
              const what = top.words.length ? ": " + top.words.join(", ") : "", more = made.length > 1 ? ` (and ${made.length - 1} more)` : "";
              fire = {ruleId: rule.id, t: rule.t, name: (c && c.name) || "", type: rule.type, date: top.date,
                text: `New ${form}${what}${more}`, figure: day(top.date)};
            }
            st.seen = Array.from(new Set([...st.seen, ...keys]));
          }
        }
      } else if (rule.type === "lens") {
        const now = c ? lensValues(c) : {};
        if (Object.keys(now).length) {
          if (!st.base || typeof st.base !== "object" || !Object.keys(st.base).length) st.base = {...now};
          else {
            const tracked = rule.lens && rule.lens !== "any" ? [rule.lens] : Object.keys(LENSES), moved = [];
            for (const z of tracked) {
              const was = st.base[z], val = now[z];
              if (has(was) && has(val) && Math.abs(val - was) >= rule.value) moved.push([z, was, val]);
            }
            if (moved.length) {
              moved.sort((a, b) => Math.abs(b[2] - b[1]) - Math.abs(a[2] - a[1]));
              const [z, was, val] = moved[0], delta = val - was;
              const more = moved.length > 1 ? `, and ${moved.length - 1} other lens score${moved.length > 2 ? "s" : ""}` : "";
              fire = {ruleId: rule.id, t: rule.t, name: (c && c.name) || "", type: rule.type, date,
                text: `${LENSES[z]} score moved ${delta > 0 ? "up" : "down"} ${Math.abs(delta)} points${more}`,
                figure: `${val} (was ${was})`};
              for (const [zz, , vv] of moved) st.base[zz] = vv;
            }
          }
        }
      } else if (rule.type === "event") {
        if (cal) {
          const evs = eventsFor(cal, rule.t, rule.kind, rule.value, asOf);
          const seen = new Set(Array.isArray(st.seen) ? st.seen : []), made = evs.filter(e => !seen.has(eventKey(e)));
          if (made.length) {
            made.sort((a, b) => a.d.localeCompare(b.d) || String(a.time || "").localeCompare(String(b.time || "")) || String(a.type).localeCompare(String(b.type)));
            const e = made[0], d = diffDays(asOf, e.d), label = EVENT_TYPE[e.type] || e.type;
            const when = d === 0 ? "today" : d === 1 ? "tomorrow" : `in ${d} days`;
            const more = made.length > 1 ? `, and ${made.length - 1} more event${made.length > 2 ? "s" : ""}` : "";
            fire = {ruleId: rule.id, t: rule.t, name: (c && c.name) || "", type: rule.type, date: e.d,
              text: `${label} ${when}${e.est ? " (estimated)" : ""}${more}`, figure: day(e.d)};
            st.seen = Array.from(new Set([...seen, ...evs.map(eventKey)]));
          }
        }
      }
      if (fire) { st.pending = fire; fresh.push(fire); }
      next[rule.id] = st;
      if (st.pending) shown.push(st.pending);
    }
    return {state: next, shown, fresh};
  }
  function acknowledge(saved, id) {
    const out = {...(saved && typeof saved === "object" ? saved : {})};
    if (id != null) {
      const st = out[id] ? {...out[id]} : null;
      if (st) { delete st.pending; out[id] = st; }
    }
    return out;
  }
  function acknowledgeAll(saved) {
    const out = {};
    for (const [id, st] of Object.entries(saved && typeof saved === "object" ? saved : {})) {
      const c = st && typeof st === "object" ? {...st} : {};
      delete c.pending;
      out[id] = c;
    }
    return out;
  }
  function forget(rules, saved, t) {
    const keep = (Array.isArray(rules) ? rules : []).filter(r => r && r.t !== t), ids = new Set(keep.map(r => r.id)), st = {};
    for (const [id, v] of Object.entries(saved && typeof saved === "object" ? saved : {})) if (ids.has(id)) st[id] = v;
    return {rules: keep, state: st};
  }

  // stored rules and state
  const readRules = () => { const raw = read(RULES_KEY, []); return Array.isArray(raw) ? raw.map(cleanRule).filter(Boolean) : []; };
  const readState = () => { const raw = read(STATE_KEY, {}); return raw && typeof raw === "object" && !Array.isArray(raw) ? raw : {}; };
  const saveAll = (rules, state) => { write(RULES_KEY, rules); write(STATE_KEY, state); };
  function evaluateStored(ctx) {
    const rules = readRules(), res = evaluate(rules, ctx, readState());
    write(STATE_KEY, res.state);
    return {rules, state: res.state, shown: res.shown, fresh: res.fresh};
  }
  function acknowledgeStored(ids) {
    const state = readState();
    const next = ids === "all" ? acknowledgeAll(state) : (Array.isArray(ids) ? ids.reduce((s, id) => acknowledge(s, id), state) : acknowledge(state, ids));
    write(STATE_KEY, next);
  }
  function forgetTicker(t) { const f = forget(readRules(), readState(), t); saveAll(f.rules, f.state); }

  // browser notifications: only for alerts that first fired on this page open, and only if permission was granted
  function notify(fresh) {
    if (typeof Notification === "undefined" || Notification.permission !== "granted" || !Array.isArray(fresh) || !fresh.length) return 0;
    let n = 0;
    for (const a of fresh) {
      try {
        const note = new Notification("AlphaBox alert", {body: `${a.t}: ${a.text}, ${a.figure}`, tag: `${a.ruleId}|${a.date || ""}`});
        note.onclick = () => { try { window.focus(); note.close(); } catch {} };
        n++;
      } catch {}
    }
    return n;
  }

  // page pieces
  function notifControl() {
    if (typeof Notification === "undefined") return h("p", {class: "muted small"}, "This browser doesn't support notifications. Alerts show on this page when you open it.");
    const msg = h("span", {class: "muted small", role: "status"}), btn = h("button", {class: "btn", type: "button"});
    const paint = () => {
      const p = Notification.permission;
      if (p === "granted") { btn.textContent = "Notifications on"; btn.disabled = true; msg.textContent = "Browser notifications are on. Alerts are checked when you open this page; nothing is sent from a server."; }
      else if (p === "denied") { btn.hidden = true; msg.textContent = "Browser notifications are blocked in this browser's site settings. Alerts still show on this page when you open it; nothing is sent from a server."; }
      else { btn.hidden = false; btn.disabled = false; btn.textContent = "Enable browser notifications"; msg.textContent = "Alerts are checked when you open this page; nothing is sent from a server."; }
    };
    btn.addEventListener("click", () => {
      try {
        const done = () => paint(), p = Notification.requestPermission(done);
        if (p && typeof p.then === "function") p.then(done, done);
      } catch { paint(); }
    });
    paint();
    return h("div", {class: "notif-row"}, btn, msg);
  }

  function triggered(shown, opts = {}) {
    if (!Array.isArray(shown) || !shown.length) return [];
    const rules = new Map((opts.rules || []).map(r => [r.id, r])), ack = opts.ack || (() => {}), ackAll = opts.ackAll || (() => {});
    const cards = shown.map(a => {
      const r = rules.get(a.ruleId);
      return h("div", {class: "box alert-fired"},
        h("div", {class: "alert-top"}, h("h3", {}, tickLink(a.t), a.name ? h("span", {class: "muted small"}, a.name) : null), h("span", {class: "muted small"}, a.date ? day(a.date) : "")),
        h("div", {class: "alert-reason"}, h("span", {}, a.text), h("b", {class: "alert-figure"}, a.figure || "–")),
        r ? h("p", {class: "alert-rule muted small"}, "Rule: " + describe(r)) : null,
        h("div", {class: "alert-act"}, h("button", {class: "btn", type: "button", onclick: () => ack(a.ruleId)}, "Acknowledge")));
    });
    return [h("div", {class: "alerts-title"}, h("h2", {}, `Alerts triggered (${shown.length})`), h("button", {class: "btn", type: "button", onclick: ackAll}, "Acknowledge all")),
      h("div", {class: "alerts-fired"}, cards)];
  }

  function panel(ctx, onChange) {
    const rules = readRules(), comps = ctx.companies || {}, ix = ctx.ix || {}, cal = ctx.calendar || null;
    const tickers = (ctx.tickers || Object.keys(comps)).filter(t => comps[t]);
    const box = h("div", {class: "box alerts-box"});
    box.append(notifControl());
    if (!tickers.length) box.append(h("p", {class: "muted"}, "No companies with data to set alerts on."));
    else {
      let editing = null;
      const tSel = h("select", {"aria-label": "Company"}, tickers.map(t => h("option", {value: t}, t)));
      const typeSel = h("select", {"aria-label": "Alert type"}, TYPES.map(([k, n]) => h("option", {value: k}, n)));
      const lensSel = h("select", {"aria-label": "Lens"}, [["any", "Any lens"], ...Object.entries(LENSES)].map(([k, n]) => h("option", {value: k}, n)));
      const kindSel = h("select", {"aria-label": "Event"}, Object.entries(EVENTS).map(([k, n]) => h("option", {value: k}, n)));
      const valSpan = h("span", {}), valInput = h("input", {class: "field", type: "number", inputmode: "decimal", step: "any", min: "0.01"});
      const valLabel = h("label", {}, valSpan, valInput), lensLabel = h("label", {}, h("span", {}, "Lens"), lensSel), kindLabel = h("label", {}, h("span", {}, "Event"), kindSel);
      const addBtn = h("button", {class: "btn main", type: "button"}, "Add alert"), cancelBtn = h("button", {class: "btn", type: "button", hidden: true}, "Cancel");
      const formMsg = h("span", {class: "muted small", role: "status"});
      const msg = text => { formMsg.textContent = text || ""; };
      const syncForm = () => {
        const type = typeSel.value;
        lensLabel.hidden = type !== "lens"; kindLabel.hidden = type !== "event"; valLabel.hidden = type === "filing";
        if (type === "above" || type === "below") { valSpan.textContent = "Price ($)"; valInput.step = "0.01"; valInput.min = "0.01"; valInput.placeholder = "250"; }
        else if (type === "day") { valSpan.textContent = "Move (%)"; valInput.step = "0.1"; valInput.min = "0.1"; valInput.placeholder = "5"; }
        else if (type === "lens") { valSpan.textContent = "Points"; valInput.step = "1"; valInput.min = "1"; valInput.placeholder = "10"; }
        else if (type === "event") { valSpan.textContent = "Days ahead"; valInput.step = "1"; valInput.min = "1"; valInput.max = "60"; valInput.placeholder = "7"; }
        addBtn.textContent = editing ? "Save changes" : "Add alert";
        cancelBtn.hidden = !editing;
      };
      const startEdit = r => {
        editing = r.id;
        if (tickers.includes(r.t)) tSel.value = r.t;
        typeSel.value = r.type;
        syncForm();
        valInput.value = r.type === "filing" ? "" : String(r.value);
        if (r.type === "lens") lensSel.value = r.lens || "any";
        if (r.type === "event") kindSel.value = r.kind || "any";
        msg("");
        valInput.focus();
      };
      const stopEdit = () => { editing = null; valInput.value = ""; msg(""); syncForm(); };
      const saveRule = () => {
        const t = tSel.value, type = typeSel.value, raw = {id: editing || newId(), t, type};
        if (type !== "filing") {
          const v = parseFloat(valInput.value);
          if (!Number.isFinite(v) || v <= 0) return msg("Enter a number above zero.");
          if (type === "event" && (!Number.isInteger(v) || v > 60)) return msg("Enter a whole number of days from 1 to 60.");
          if (type === "lens" && v > 100) return msg("Enter points from 1 to 100.");
          raw.value = v;
          if (type === "lens") raw.lens = lensSel.value;
          if (type === "event") raw.kind = kindSel.value;
        }
        if (!editing) raw.created = todayIso();
        const rule = cleanRule(raw);
        if (!rule) return msg("Enter a company and a value for the alert.");
        const cur = readRules(), curState = readState(), at = cur.findIndex(r => r.id === rule.id), prev = at >= 0 ? cur[at] : null;
        if (at >= 0) cur[at] = rule; else cur.push(rule);
        const reset = !prev || prev.type !== rule.type || prev.t !== rule.t || (["above", "below", "day"].includes(rule.type) && prev.value !== rule.value);
        if (reset) curState[rule.id] = initial(rule, comps[rule.t], ix);
        saveAll(cur, curState);
        editing = null;
        onChange();
      };
      const removeRule = id => {
        const cur = readRules().filter(r => r.id !== id), st = readState();
        delete st[id]; saveAll(cur, st);
        if (editing === id) editing = null;
        onChange();
      };
      typeSel.addEventListener("change", syncForm);
      addBtn.addEventListener("click", saveRule);
      cancelBtn.addEventListener("click", stopEdit);
      const form = h("div", {class: "set alert-form"},
        h("label", {}, h("span", {}, "Company"), tSel), h("label", {}, h("span", {}, "Alert"), typeSel), lensLabel, kindLabel, valLabel, addBtn, cancelBtn, formMsg);
      syncForm();
      box.append(h("h3", {}, "Add an alert"), form);
      box.append(h("h3", {}, "Your alerts"));
      if (!rules.length) box.append(h("p", {class: "muted"}, "No alert rules yet."));
      else {
        const list = h("div", {class: "alert-rules"});
        for (const r of rules) list.append(h("div", {class: "alert-rule-row"},
          h("span", {class: "alert-rule-text"}, describe(r)),
          h("span", {class: "alert-rule-actions"},
            h("button", {class: "btn", type: "button", onclick: () => startEdit(r)}, "Edit"),
            h("button", {class: "btn", type: "button", onclick: () => removeRule(r.id)}, "Remove"))));
        box.append(list);
      }
    }
    if (!cal) box.append(h("p", {class: "muted small"}, "No calendar dates are on file yet, so upcoming-event alerts can't be checked."));
    return [h("h2", {}, "Alerts"), box];
  }

  return {RULES_KEY, STATE_KEY, TYPES, LENSES, EVENTS, cleanRule, describe, initial, evaluate, acknowledge, acknowledgeAll, forget,
    evaluateStored, acknowledgeStored, forgetTicker, notify, triggered, panel, closeOf, dayMove, filingItems, lensValues, diffDays, todayIso};
})();
if (typeof module !== "undefined") module.exports = ALERTS;
