// The watchlist: its page (watchlist.html), and on every other page the count of what's new beside its tab (ui.js loads this
// file for that). Everything stays in this browser, like the list and the notes themselves (research.js writes those):
//   research-watch  the tickers, newest first            research-notes  {ticker: {text, at}}
//   watch-since     {ticker: the prices date it was first seen on the list}, for "since you added it"
//   watch-seen      the last visit to the page: {at: its prices date, data: prices|filings, snap: {ticker: what it showed},
//                   base: what that visit compared with, so a reload the same day shows the same news}
//   watch-count     the tab's count, kept until the data, the list or the last visit changes
//   research-alerts, research-alert-state   alert rules and what each has seen (alerts.js)
//   watch-live      whether live checking is on while the page is open (off by default)
// Reads index.json, each listed company's own file (stock-data/<ticker>.json) and calendar.json when it exists.
// Needs ui.js; the page also needs find.js, alerts.js, sync.js and intraday.js (the live checks ask its quote route).
"use strict";
const WATCH = (() => {
  const D = "stock-data/", FIRST = 14, DAY = .05, SINCE = .10, MOVE = 10;   // first visit looks back 14 days; 5% in a day, 10% since the last visit, 10 score points
  const LENSES = {value: "Value", quality: "Quality", growth: "Growth", momentum: "Momentum", stability: "Stability", payout: "Payout"};
  const FORM = {"8-K": "8-K", "13G": "Schedule 13G", "13D": "Schedule 13D", NT: "Late filing notice", TO: "Tender offer"};
  const read = (k, d) => { try { const v = JSON.parse(localStorage.getItem(k)); return v == null ? d : v; } catch { return d; } };
  const write = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} };
  const list = () => read("research-watch", []);
  const back = (d, n) => { const t = new Date(d + "T12:00:00Z"); t.setUTCDate(t.getUTCDate() - n); return t.toISOString().slice(0, 10); };
  const index = () => typeof IX !== "undefined" && IX ? Promise.resolve(IX) : fetch(D + "index.json").then(r => r.ok ? r.json() : Promise.reject(new Error(r.status)));
  const company = t => fetch(D + encodeURIComponent(t) + ".json").then(r => r.ok ? r.json() : null).catch(() => null);
  const load = w => Promise.all(w.map(company)).then(cs => cs.filter(Boolean));
  let calWait = null;
  const calendar = () => calWait ||= fetch(D + "calendar.json")
    .then(r => { if (r.status === 404) return null; if (!r.ok) throw new Error(r.status); return r.json(); })
    .then(x => x && Array.isArray(x.events) ? x : null).catch(() => null);
  const dataKey = ix => ix.prices + "|" + ix.filings;
  const evKey = e => e[0] + "|" + e[3] + "|" + e[1].join(";");
  const flowKey = r => [r[0], r[1], r[2], r[3], r[6]].join("|");
  const snap = (c, ix) => ({lens: Object.fromEntries(Object.entries(c.lens || {}).map(([z, v]) => [z, v[0]])), alarms: c.alarms || [], ev: (c.events || []).map(evKey), filed: c.filed,
    ins: (((c.ins || {}).rows) || []).map(r => [r[0], r[1], r[3], r[6]].join("|")),
    cong: (((c.cong || {}).rows) || []).map(r => [r[0], r[1], r[4], r[5], r[6], r[7]].join("|")),
    flow: ((((ix || {}).flow || {}).unusual) || []).filter(r => r[0] === c.t).map(flowKey)});
  const upto = (px, d) => { let i = -1; for (let k = 0; k < px.end.length && px.end[k] <= d; k++) i = k; return i; };   // the last close on or before d
  const move = (px, i) => i >= 0 && i < px.v.length - 1 && px.v[i] > 0 ? px.v[px.v.length - 1] / px.v[i] - 1 : null;

  // live checking (the Watchlist page): with the toggle on, the page asks the site's intraday quote route for starred
  // companies every minute while the page is open, and the answers feed the same alert checks the page-open run uses.
  // Only this browser asks; nothing from the checks is stored. The route runs on the deployed site only.
  const LIVE_KEY = "watch-live", LIVE_EVERY = 60000, LIVE_BATCH = 10, LIVE_GAP = 1000, LIVE_DROPS = 2;
  const liveSetting = () => read(LIVE_KEY, false) === true;
  const livePause = ms => new Promise(r => setTimeout(r, ms));
  // the next cycle's tickers: at most n of them, carrying on around the list from where the last cycle stopped
  const liveBatch = (tickers, from, n) => {
    const out = [];
    for (let i = 0; i < tickers.length && out.length < n; i++) out.push(tickers[(from + i) % tickers.length]);
    return out;
  };
  // one answer's effect on the session's tally (st: {misses: {ticker: strikes in a row}, noRoute: plain 404s in a row}).
  // kind is "ok", "bad" (the route answered 404 or 502 for this ticker) or "route" (a plain 404 with no JSON answer,
  // which means the route isn't on this copy). Two bad answers in a row drop a ticker for the session; two plain 404s
  // in a row stop live checking for the session.
  const liveStep = (st, t, kind) => {
    const next = {misses: {...((st && st.misses) || {})}, noRoute: 0, drop: false, stop: false};
    if (kind === "route") {
      next.noRoute = ((st && st.noRoute) || 0) + 1;
      next.misses[t] = next.misses[t] || 0;
      next.stop = next.noRoute >= LIVE_DROPS;
      return next;
    }
    if (kind === "bad") next.misses[t] = ((st && st.misses && st.misses[t]) || 0) + 1;
    else next.misses[t] = 0;
    next.drop = next.misses[t] >= LIVE_DROPS;
    return next;
  };
  // a quote's session date, in the market's own time zone (or the same moment in UTC when that can't be worked out)
  const liveDay = (q, at) => {
    const sec = q && has(q.quoteTime) ? q.quoteTime : (at != null ? at : Math.floor(Date.now() / 1000));
    try {
      return new Intl.DateTimeFormat("en-CA", {timeZone: (q && q.timezone) || "America/New_York", year: "numeric", month: "2-digit", day: "2-digit"}).format(new Date(sec * 1000));
    } catch { return new Date(sec * 1000).toISOString().slice(0, 10); }
  };
  // the stored company with the live quote standing in for its close, so the alert rules read the latest price and day
  // move; the page's own table keeps the stored figures
  const liveMerge = (c, q) => {
    if (!c || !q || !has(q.price)) return c;
    const d = liveDay(q), v = has(q.previousClose) ? [q.previousClose, q.price] : [q.price];
    return {...c, close: q.price, price_date: d, px: {end: [d], v}};
  };

  // the day each company joined the list, as the prices date then; forgets companies taken off
  function stamp(ix, w) {
    const s = read("watch-since", {}); let changed = false;
    for (const t of w) if (!s[t]) { s[t] = ix.prices; changed = true; }
    for (const t of Object.keys(s)) if (!w.includes(t)) { delete s[t]; changed = true; }
    if (changed) write("watch-since", s); return s;
  }
  // what to compare with: the last visit, or on the first one the last two weeks
  function baseFor(ix, seen) {
    if (!seen) return {date: back(ix.prices, FIRST), snap: {}, first: true};
    return seen.data === dataKey(ix) && seen.base ? seen.base : {date: seen.at, snap: seen.snap || {}};
  }

  // what changed for one company since base: {t, date, text, bad, kind}
  function news(c, base, ix) {
    const old = base.snap[c.t], out = [], add = (date, text, bad, kind) => out.push({t: c.t, date, text, bad, kind});
    const known = old && old.ev && new Set(old.ev), events = c.events || [];
    const late = back(base.date, FIRST);      // a filing can reach the data a few days late, but not one from long before the visit
    for (const e of events) if (known ? !known.has(evKey(e)) && e[0] > late : e[0] > base.date) add(e[0], `${FORM[e[3]] || e[3]}: ${e[1].join(", ")}`, !!e[2] || e[3] === "NT", "filing");
    const had = new Set(events.map(e => e[0] + "|" + e[3]));
    for (const n of ix.notable || []) if (n[1] === c.t && n[0] > base.date && !had.has(n[0] + "|" + n[2])) add(n[0], `${FORM[n[2]] || n[2]}: ${n[3].join(", ")}`, n[2] === "NT", "filing");
    if (c.filed && (old && old.filed ? c.filed !== old.filed : c.filed > base.date)) add(c.filed, `New accounts filed, for the quarter to ${day(c.period)}`, false, "accounts");
    const px = c.px;
    if (px && px.v && px.v.length > 1) {
      const i0 = upto(px, base.date), n = px.v.length - 1, big = [];
      if (i0 >= 0) for (let i = i0 + 1; i <= n; i++) { const r = px.v[i - 1] > 0 ? px.v[i] / px.v[i - 1] - 1 : null; if (has(r) && Math.abs(r) >= DAY) big.push([i, r]); }
      big.sort((a, b) => Math.abs(b[1]) - Math.abs(a[1])).slice(0, 3).forEach(([i, r]) => add(px.end[i], `${r > 0 ? "Rose" : "Fell"} ${pct(Math.abs(r))} in a day`, r < 0, "price"));
      const m = move(px, i0); if (has(m) && Math.abs(m) >= SINCE) add(px.end[n], `${m > 0 ? "Up" : "Down"} ${pct(Math.abs(m))} since ${day(px.end[i0])}`, m < 0, "price");
    }
    if (old && old.lens) for (const [z, v] of Object.entries(c.lens || {})) { const was = old.lens[z], now = v[0];
      if (has(was) && has(now) && Math.abs(now - was) >= MOVE) add(c.price_date, `${LENSES[z] || z} score ${now > was ? "rose" : "fell"} from ${was} to ${now}, against its industry`, now < was, "score"); }
    if (old && old.alarms) for (const a of c.alarms || []) if (!old.alarms.includes(a)) add(c.price_date, "New warning: " + a, true, "warning");
    // congress and insider trades, and unusual option contracts from the latest market feed
    const oldCong = old && old.cong ? new Set(old.cong) : null;
    for (const r of (((c.cong || {}).rows) || [])) {
      const key = [r[0], r[1], r[4], r[5], r[6], r[7]].join("|"), disc = r[7];
      if (oldCong ? !oldCong.has(key) && disc > late : disc > base.date) {
        const lo = has(r[5]) ? usd(r[5]) : null, hi = has(r[6]) ? usd(r[6]) : null, amount = lo && hi ? ` (${lo}–${hi})` : lo ? ` (over ${lo})` : hi ? ` (up to ${hi})` : "";
        add(disc, `Congress: ${r[1]} (${r[2]}${r[3] && r[3] !== "–" ? ", " + r[3].toLowerCase() : ""}) ${r[4] === "B" ? "bought" : "sold"}${amount}`, false, "congress");
      }
    }
    const oldIns = old && old.ins ? new Set(old.ins) : null;
    for (const r of (((c.ins || {}).rows) || [])) if (r[3] === "P") {
      const key = [r[0], r[1], r[3], r[6]].join("|"), d = r[0];
      if (oldIns ? !oldIns.has(key) && d > late : d > base.date) add(d, `Insider buy: ${r[1]} (${r[2]}) bought ${usd(r[6])}`, false, "insider");
    }
    const oldFlow = old && old.flow ? new Set(old.flow) : null, flow = (((ix || {}).flow || {}).unusual) || [], mine = flow.filter(r => r[0] === c.t);
    const showFlow = oldFlow ? mine.filter(r => !oldFlow.has(flowKey(r))) : mine.slice(0, 3);
    for (const r of showFlow) add(((ix || {}).flow || {}).at || ix.prices, `Options activity: ${r[3]} ${r[2] === "C" ? "call" : "put"} expiring ${day(r[1])}, volume ${num(r[6], 0)} against ${num(r[7], 0)} open, ${usd(r[8])} premium`, false, "options");
    return out.sort((a, b) => b.date.localeCompare(a.date));
  }

  // the tab's count, on every page but the watchlist's own
  async function badge(a) {
    const w = list(); if (!w.length || !a) return;
    try {
      const ix = await index(), seen = read("watch-seen", null), key = [dataKey(ix), seen && seen.data, w.join(",")].join("#"), kept = read("watch-count", null);
      stamp(ix, w);
      let n;
      if (kept && kept.key === key) n = kept.n;
      else if (seen && seen.data === dataKey(ix)) n = 0;      // nothing has arrived since the page was last opened
      else { const b = baseFor(ix, seen); n = (await load(w)).reduce((s, c) => s + news(c, b, ix).length, 0); write("watch-count", {key, n}); }
      if (n) a.append(h("span", {class: "nb"}, `${n} new`));
      a.setAttribute("aria-label", n ? `Watchlist, ${n} new` : "Watchlist");
    } catch {}
  }

  // the page
  const PERIODS = [["1 day", 1], ["1 week", 5], ["1 month", 21], ["1 year", 252]];
  const back_ = (px, k) => { const n = px.v.length - 1; return n - k >= 0 && px.v[n - k] > 0 ? px.v[n] / px.v[n - k] - 1 : null; };
  const colored = v => h("span", {class: tone(v)}, sgn(v));
  const link = t => h("a", {href: "company.html#" + encodeURIComponent(t)}, t);

  async function page() {
    const P = $("page"), title = h("h1", {}, "Watchlist");
    document.title = "Watchlist · " + APP;
    let w = list();
    if (!w.length) {
      const sync = typeof SYNC !== "undefined" ? SYNC.panel({onApplied: () => location.reload()}) : [];
      return P.replaceChildren(title,
        h("div", {class: "box watch-empty"}, glyph("star"), h("h2", {}, "Your watchlist is empty."), h("p", {}, "Open a company on ", h("a", {href: "company.html"}, "Research"), " and press ☆ Add to watchlist. It shows here, with what changed since your last visit: new filings and accounts, big price moves, lens scores that moved, and new warnings.")),
        ...sync,
        h("p", {class: "muted small privacy"}, glyph("lock"), "The watchlist and your notes stay in this browser. Use Sync & backup to move them to another device."));
    }
    P.replaceChildren(title, h("p", {class: "muted"}, "Loading…"));
    let ix, cs, cal;
    try { [ix, cs, cal] = await Promise.all([index(), load(w), calendar()]); } catch { return P.replaceChildren(title, h("p", {}, "Couldn't load the data. Reload the page to try again.")); }
    const seen = read("watch-seen", null), base = baseFor(ix, seen), since = stamp(ix, w);
    const all = {...(seen && seen.snap || {})}; for (const c of cs) all[c.t] = snap(c, ix);
    for (const t of Object.keys(all)) if (!w.includes(t)) delete all[t];
    write("watch-seen", {at: ix.prices, data: dataKey(ix), snap: all, base});
    write("watch-count", {key: [dataKey(ix), dataKey(ix), w.join(",")].join("#"), n: 0});
    const notes = read("research-notes", {});
    // live answers for this page open, by ticker; the alert rules read them through alertCtx, the table doesn't
    const liveQ = {};
    const live = {timer: null, cursor: 0, misses: {}, noRoute: 0, dropped: new Set(), gone: false, last: null, running: false, busy: false, gen: 0};
    const alertCtx = () => ({
      ix, calendar: cal, asOf: typeof ALERTS !== "undefined" ? ALERTS.todayIso() : (cal && cal.as_of) || ix.prices, tickers: w.slice(),
      companies: Object.fromEntries(cs.filter(c => w.includes(c.t)).map(c => [c.t, liveQ[c.t] ? liveMerge(c, liveQ[c.t]) : c]))
    });
    const syncAlerts = () => {
      if (typeof ALERTS === "undefined") return null;
      const res = ALERTS.evaluateStored(alertCtx());
      ALERTS.notify(res.fresh);
      return res;
    };
    const draw = () => {
      const by = new Map(cs.map(c => [c.t, c])), shown = w.filter(t => by.has(t)).map(t => by.get(t)), missing = w.filter(t => !by.has(t));
      const alerts = syncAlerts();
      const remove = t => { w = w.filter(x => x !== t); write("research-watch", w); stamp(ix, w); if (typeof ALERTS !== "undefined") ALERTS.forgetTicker(t); draw(); };
      P.replaceChildren(title,
        h("p", {class: "muted"}, `${shown.length} compan${shown.length === 1 ? "y" : "ies"} · prices as of ${day(ix.prices)}`),
        ...(alerts ? ALERTS.triggered(alerts.shown, {rules: alerts.rules,
          ack: id => { ALERTS.acknowledgeStored(id); draw(); },
          ackAll: () => { ALERTS.acknowledgeStored("all"); draw(); }}) : []),
        ...whatsNew(shown, base, ix), ...companies(shown, since, notes, remove),
        missing.length ? h("p", {class: "muted small"}, `No data now for ${missing.join(", ")}.`) : "",
        ...filings(shown, ix),
        ...(alerts ? ALERTS.panel(alertCtx(), draw) : []),
        ...livePanel(),
        ...(typeof SYNC !== "undefined" ? SYNC.calendarPanel({calendar: cal, tickers: w}) : []),
        ...(typeof SYNC !== "undefined" ? SYNC.panel({onApplied: () => location.reload()}) : []),
        h("p", {class: "muted small privacy"}, glyph("lock"), "The watchlist, your notes, alerts and what you've seen stay in this browser; use Sync & backup to move them to another device."));
    };
    // live checking: up to 10 starred companies a minute, a second apart, while the page is open, the tab is visible
    // and the toggle is on. Answers go into liveQ, and each cycle that got one redraws, which re-runs the alert checks.
    const liveUsable = () => { const have = new Set(cs.map(c => c.t)); return w.filter(t => have.has(t) && !live.dropped.has(t)); };
    const liveNote = (t, err) => {
      const st = liveStep(live, t, err && err.status === 404 && !err.payload ? "route" : "bad");
      live.misses = st.misses; live.noRoute = st.noRoute;
      if (st.drop) live.dropped.add(t);
      if (st.stop) live.gone = true;
      return !st.stop;
    };
    async function liveCycle() {
      if (!live.running || live.gone || live.busy) return;
      if (document.visibilityState !== "visible") return;
      if (typeof navigator !== "undefined" && navigator.onLine === false) return;
      const tickers = liveUsable();
      if (!tickers.length) return;
      live.busy = true;
      const mine = ++live.gen, picks = liveBatch(tickers, live.cursor % tickers.length, LIVE_BATCH);
      live.cursor = (live.cursor + LIVE_BATCH) % tickers.length;
      let got = 0, answered = 0;
      try {
        for (let i = 0; i < picks.length; i++) {
          if (!live.running || live.gone || live.gen !== mine) return;
          if (i) await livePause(LIVE_GAP);
          let q = null, err = null;
          try { q = await INTRADAY.fetchQuote(picks[i]); } catch (e) { err = e; }
          if (!live.running || live.gone || live.gen !== mine) return;
          if (err && err.offline) return;                       // off the network: pick up again next cycle
          if (err) { answered++; if (!liveNote(picks[i], err)) break; continue; }
          if (!q || !INTRADAY.validBars(q.bars)) { answered++; if (!liveNote(picks[i], {status: 200, payload: null})) break; continue; }
          answered++; liveQ[picks[i]] = q; got++;
        }
      } finally { live.busy = false; }
      if (answered) live.last = new Date();
      if (live.gone) { liveStop(); draw(); return; }
      if (got) draw();
    }
    function liveStart() {
      if (live.running || live.gone || typeof INTRADAY === "undefined" || typeof ALERTS === "undefined") return;
      live.running = true;
      live.timer = setInterval(liveCycle, LIVE_EVERY);
      liveCycle();
    }
    function liveStop() {
      live.running = false;
      if (live.timer) { clearInterval(live.timer); live.timer = null; }
      live.gen++;                                   // answers still in flight are left alone
      for (const t of Object.keys(liveQ)) delete liveQ[t];
    }
    const liveStatus = () => {
      if (live.gone) return "Live checks work on the deployed site only.";
      if (!live.running) return "Off.";
      return "On: checked every minute while this page is open" +
        (live.last ? `, last at ${live.last.toLocaleTimeString("en-US", {hour: "numeric", minute: "2-digit"})}` : "") + ".";
    };
    function livePanel() {
      if (typeof INTRADAY === "undefined") return [];
      const check = h("input", {type: "checkbox", checked: live.running, disabled: live.gone});
      check.addEventListener("change", () => {
        write(LIVE_KEY, check.checked);
        if (check.checked) liveStart(); else liveStop();
        draw();
      });
      return [h("h2", {}, "Live check"), h("div", {class: "box"},
        h("label", {class: "live-row"}, check, "Check live while the page is open"),
        h("p", {class: "muted small"}, "When this is on, your alerts are also checked every minute against the latest quote while this page stays open. The checks run in this browser only and store nothing; this setting is off by default."),
        h("p", {class: "muted small", role: "status"}, liveStatus()))];
    }
    if (liveSetting()) liveStart();
    draw();
  }

  function whatsNew(cs, base, ix) {
    const items = cs.map(c => [c, news(c, base, ix)]).filter(x => x[1].length), n = items.reduce((s, x) => s + x[1].length, 0);
    const when = base.first ? `Your first visit, so the last two weeks: since ${day(base.date)}.` : `Since your last visit, when prices were as of ${day(base.date)}.`;
    const rule = h("p", {class: "muted small"}, `Shows new filings and accounts, a move of ${100 * DAY}% or more in a day or ${100 * SINCE}% since your last visit, a lens score that moved ${MOVE} points or more, a new warning, new congressional or insider purchases, and new unusual option activity. Red marks bad news or a fall.`);
    if (!n) return [h("h2", {}, "What's new"), h("p", {}, `Nothing new. ${when}`), rule];
    return [h("h2", {}, `What's new: ${n} item${n === 1 ? "" : "s"}`), h("p", {class: "muted"}, when),
      h("div", {class: "wnews"}, items.map(([c, list_]) => h("div", {class: "box"},
        h("h3", {}, link(c.t), h("span", {class: "muted small"}, " " + c.name)),
        h("ul", {}, list_.map(x => h("li", {class: x.bad ? "bad" : ""}, h("span", {class: "muted small"}, day(x.date)), " ", x.text)))))), rule];
  }

  function companies(cs, since, notes, remove) {
    if (!cs.length) return [];
    const L = ["value", "quality", "growth", "momentum"], ts = cs.map(c => c.t);
    const rows = cs.map(c => {
      const px = c.px || {v: [], end: []}, s = since[c.t], i = s ? upto(px, s) : -1, m = move(px, i), n = notes[c.t];
      return [h("td", {class: "l"}, link(c.t), h("div", {class: "muted small"}, c.name)), "$" + num(c.close),
        ...PERIODS.map(([, k]) => colored(px.v.length ? back_(px, k) : null)),
        h("td", {}, has(m) ? colored(m) : "–", s ? h("div", {class: "muted small"}, "added " + day(s)) : ""),
        ...L.map(z => c.lens && c.lens[z] && has(c.lens[z][0]) ? c.lens[z][0] : "–"),
        h("td", {class: "w l small muted"}, n ? n.text.slice(0, 80) + (n.text.length > 80 ? "…" : "") : ""),
        h("td", {}, h("button", {class: "icon", type: "button", "aria-label": `Take ${c.t} off the watchlist`, title: "Take off the watchlist", onclick: () => remove(c.t)}, "✕"))];
    });
    return [h("h2", {}, "Your companies"),
      table(["Company", "Price", ...PERIODS.map(p => p[0]), "Since you added it", ...L.map(z => LENSES[z]), h("span", {class: "l"}, "Your note"), ""], rows),
      h("p", {class: "muted small"}, "Price changes leave out dividends. Since you added it counts from the close on the day it joined the list. Scores are percentiles against the company's industry; 100 is best. ",
        ts.length > 1 ? h("a", {href: "./#:compare?t=" + ts.slice(0, 5).map(encodeURIComponent).join(",")}, `Compare ${ts.length > 5 ? "the first 5" : "them"} side by side →`) : "")];
  }

  function filings(cs, ix) {
    const from = back(ix.prices, 90), rows = cs.flatMap(c => (c.events || []).filter(e => e[0] >= from).map(e => [e, c])).sort((a, b) => b[0][0].localeCompare(a[0][0]));
    if (!rows.length) return [h("h2", {}, "Recent filings"), h("p", {class: "muted"}, `None from your companies since ${day(from)}.`)];
    const hold = h("div", {class: "filings"}), draw = all => hold.replaceChildren(
      table(["Filed", h("span", {class: "l"}, "Company"), h("span", {class: "l"}, "Form"), h("span", {class: "l"}, "What it says")],
        (all ? rows : rows.slice(0, 15)).map(([e, c]) => [day(e[0]), h("td", {class: "l"}, link(c.t)), h("td", {class: "l"}, FORM[e[3]] || e[3]), h("td", {class: "w l" + (e[2] ? " down" : "")}, e[1].join(", "))])),
      !all && rows.length > 15 ? h("p", {}, h("button", {class: "btn", type: "button", onclick: () => draw(true)}, `Show all ${rows.length}`)) : "");
    draw(false);
    return [h("h2", {}, "Recent filings"), h("p", {class: "muted small"}, `Your companies' filings with the SEC over the last 90 days, newest first. The full list is on each company's Filings screen.`), hold];
  }

  return {badge, page, news, baseFor, snap, liveSetting, liveBatch, liveStep, liveDay, liveMerge, LIVE_KEY, LIVE_BATCH};
})();
