// Cross-device sync without a server, and the watchlist's calendar export.
// Sync code: compact JSON (export of the personal localStorage keys) -> deflate-raw when the browser supports CompressionStream
// -> URL-safe base64, prefixed AB1.z. (or AB1.p. when uncompressed). Only the keys in KEYS are ever included.
// Backup file: the same object as readable JSON. Applying replaces those keys; it asks before replacing.
// Calendar export: upcoming events for the watchlist from stock-data/calendar.json as an .ics file.
// Pure encode/decode/validate/ICS code is tested in node; the panels need ui.js.
"use strict";
const SYNC = (() => {
  const VERSION = 1, APP = "alphabox";
  const KEYS = [
    "research-watch", "research-notes", "research-screens", "stocks-recent",
    "watch-since", "watch-seen", "watch-count",
    "research-alerts", "research-alert-state",
    "risk-portfolio", "risk-portfolios",
    "price-log", "price-shape"
  ];
  const PLAIN_KEYS = new Set(["price-log", "price-shape"]);
  const JSON_KEYS = new Set(KEYS.filter(k => !PLAIN_KEYS.has(k)));

  // ---- personal data export / import ----
  function collect(storage, now = new Date()) {
    const keys = {};
    for (const k of KEYS) {
      let v = null;
      try { v = storage.getItem(k); } catch {}
      if (typeof v === "string") keys[k] = v;
    }
    const at = new Date(now == null ? undefined : now);
    return {app: APP, version: VERSION, at: Number.isNaN(at.getTime()) ? "" : at.toISOString(), keys};
  }
  function validate(obj) {
    if (!obj || typeof obj !== "object" || Array.isArray(obj) || obj.app !== APP) return {ok: false, error: "That isn't an AlphaBox backup."};
    if (!Number.isInteger(obj.version) || obj.version < 1) return {ok: false, error: "That backup has no version."};
    if (obj.version > VERSION) return {ok: false, error: "That backup was made by a newer version of AlphaBox."};
    if (!obj.keys || typeof obj.keys !== "object" || Array.isArray(obj.keys)) return {ok: false, error: "That backup has no personal data."};
    const keys = {};
    for (const [k, v] of Object.entries(obj.keys)) {
      if (!KEYS.includes(k)) continue;
      if (typeof v !== "string") return {ok: false, error: "That backup contains data this page can't read."};
      if (JSON_KEYS.has(k)) { try { JSON.parse(v); } catch { return {ok: false, error: "That backup contains data this page can't read."}; } }
      keys[k] = v;
    }
    if (!Object.keys(keys).length) return {ok: false, error: "No personal data found in that backup."};
    return {ok: true, data: {app: APP, version: VERSION, at: typeof obj.at === "string" ? obj.at : "", keys}};
  }
  function apply(storage, obj) {
    const v = validate(obj);
    if (!v.ok) throw new Error(v.error);
    let n = 0;
    for (const k of KEYS) {
      if (Object.hasOwn(v.data.keys, k)) { storage.setItem(k, v.data.keys[k]); n++; }
      else { try { storage.removeItem(k); } catch {} }
    }
    return n;
  }
  function backupText(obj) { return JSON.stringify(obj, null, 2) + "\n"; }

  // ---- URL-safe base64 ----
  function b64url(bytes) {
    let s = "";
    for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    const b = typeof btoa === "function" ? btoa(s) : Buffer.from(bytes).toString("base64");
    return b.replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  }
  function unb64url(str) {
    if (!/^[A-Za-z0-9_-]+$/.test(str) || str.length % 4 === 1) throw new Error("bad base64url");
    let bytes;
    if (typeof atob === "function") {
      const bin = atob(str.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - str.length % 4) % 4));
      bytes = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    } else bytes = new Uint8Array(Buffer.from(str, "base64url"));
    return bytes;
  }
  async function streamThrough(bytes, Ctor, format) {
    const stream = new Blob([bytes]).stream().pipeThrough(new Ctor(format));
    return new Uint8Array(await new Response(stream).arrayBuffer());
  }

  // ---- sync code ----
  async function encode(obj, opts = {}) {
    const json = JSON.stringify(obj);
    if (typeof json !== "string") throw new Error("Nothing to encode.");
    const bytes = new TextEncoder().encode(json);
    const Ctor = opts.CompressionStream !== undefined ? opts.CompressionStream : (typeof CompressionStream !== "undefined" ? CompressionStream : null);
    let body = bytes, flag = "p";
    if (Ctor) {
      try { const packed = await streamThrough(bytes, Ctor, "deflate-raw"); if (packed && packed.length) { body = packed; flag = "z"; } }
      catch { body = bytes; flag = "p"; }
    }
    return `AB${VERSION}.${flag}.${b64url(body)}`;
  }
  async function decode(code, opts = {}) {
    const t = String(code == null ? "" : code).replace(/\s+/g, "");
    const m = /^AB(\d+)\.([zp])\.([A-Za-z0-9_-]+)$/.exec(t);
    if (!m) throw new Error("That doesn't look like a sync code.");
    const ver = +m[1];
    if (ver > VERSION) throw new Error("That sync code was made by a newer version of AlphaBox.");
    if (ver !== VERSION) throw new Error("That sync code isn't supported.");
    let bytes;
    try { bytes = unb64url(m[3]); } catch { throw new Error("That sync code is damaged or incomplete."); }
    if (m[2] === "z") {
      const Ctor = opts.DecompressionStream !== undefined ? opts.DecompressionStream : (typeof DecompressionStream !== "undefined" ? DecompressionStream : null);
      if (!Ctor) throw new Error("This browser can't unpack a compressed sync code. Use a backup file instead.");
      try { bytes = await streamThrough(bytes, Ctor, "deflate-raw"); } catch { throw new Error("That sync code is damaged or incomplete."); }
    }
    let obj;
    try { obj = JSON.parse(new TextDecoder().decode(bytes)); } catch { throw new Error("That sync code is damaged or incomplete."); }
    const v = validate(obj);
    if (!v.ok) throw new Error(v.error);
    return v.data;
  }
  async function decodeAny(text, opts = {}) {
    const t = String(text == null ? "" : text).trim();
    if (!t) throw new Error("Paste a sync code or backup first.");
    if (/^AB\d+\./.test(t)) return decode(t, opts);
    let obj;
    try { obj = JSON.parse(t); } catch { throw new Error("That isn't a sync code or backup."); }
    const v = validate(obj);
    if (!v.ok) throw new Error(v.error);
    return v.data;
  }

  // ---- calendar export (.ics) ----
  const EVENT_TYPE = {earnings: "Earnings", exdiv: "Ex-dividend", dividend: "Dividend payment"};
  const TYPE_ORDER = {earnings: 0, exdiv: 1, dividend: 2};
  const ICS_LABEL = {earnings: "earnings", exdiv: "ex-dividend", dividend: "dividend payment"};
  const ISO = /^\d{4}-\d{2}-\d{2}$/;
  const pad2 = n => String(n).padStart(2, "0");
  const stamp = d => { if (typeof d !== "string" || !ISO.test(d)) return null; const t = Date.parse(d + "T00:00:00Z"); return Number.isNaN(t) || new Date(t).toISOString().slice(0, 10) !== d ? null : t; };
  const diffDays = (a, b) => { const x = stamp(a), y = stamp(b); return x == null || y == null ? null : Math.round((y - x) / 864e5); };
  const todayIso = () => { const t = new Date(); return `${t.getFullYear()}-${pad2(t.getMonth() + 1)}-${pad2(t.getDate())}`; };
  const nthSunday = (y, m, n) => { const first = new Date(Date.UTC(y, m - 1, 1)).getUTCDay(); return 1 + ((7 - first) % 7) + 7 * (n - 1); };
  const etOffset = d => {       // US Eastern hours from UTC: -4 in daylight saving time, -5 otherwise
    const y = +d.slice(0, 4), start = `${y}-03-${pad2(nthSunday(y, 3, 2))}`, end = `${y}-11-${pad2(nthSunday(y, 11, 1))}`;
    return d >= start && d < end ? -4 : -5;
  };
  const parseTime = t => { const m = /^(\d{1,2}):(\d{2})$/.exec(String(t || "")); if (!m) return null; const h = +m[1], mi = +m[2]; return h > 23 || mi > 59 ? null : [h, mi]; };
  const utcIcs = x => { const dt = new Date(x); return `${dt.getUTCFullYear()}${pad2(dt.getUTCMonth() + 1)}${pad2(dt.getUTCDate())}T${pad2(dt.getUTCHours())}${pad2(dt.getUTCMinutes())}${pad2(dt.getUTCSeconds())}Z`; };
  const etMs = (d, h, m) => { const [y, mo, da] = d.split("-").map(Number); return Date.UTC(y, mo - 1, da, h, m) - etOffset(d) * 3600e3; };
  const nextDay = d => new Date(stamp(d) + 864e5).toISOString().slice(0, 10);
  const escapeIcs = v => String(v == null ? "" : v).replace(/\\/g, "\\\\").replace(/\r\n|\r|\n/g, "\\n").replace(/;/g, "\\;").replace(/,/g, "\\,");
  function foldLine(line) {
    const out = [], enc = new TextEncoder(); let cur = "", bytes = 0;
    for (const ch of String(line)) {
      const n = enc.encode(ch).length;
      if (bytes + n > 75) { out.push(cur); cur = " " + ch; bytes = 1 + n; }
      else { cur += ch; bytes += n; }
    }
    out.push(cur);
    return out.join("\r\n");
  }
  function watchlistEvents(cal, tickers, asOf) {
    const set = new Set((Array.isArray(tickers) ? tickers : []).map(t => String(t).toUpperCase()));
    const from = stamp(asOf) != null ? asOf : todayIso();
    const list = cal && Array.isArray(cal.events) ? cal.events : [];
    return list.filter(e => e && set.has(String(e.t || "").toUpperCase()) && Object.hasOwn(EVENT_TYPE, e.type) && stamp(e.d) != null && diffDays(from, e.d) >= 0)
      .map(e => ({...e}))
      .sort((a, b) => a.d.localeCompare(b.d) || (TYPE_ORDER[a.type] ?? 9) - (TYPE_ORDER[b.type] ?? 9) || String(a.t).localeCompare(String(b.t)));
  }
  function vevent(e, dtstamp) {
    if (!e || !e.t || !stamp(e.d) || !Object.hasOwn(ICS_LABEL, e.type)) return [];
    const t = String(e.t).toUpperCase(), label = ICS_LABEL[e.type], summary = `${t} ${label}`, tm = parseTime(e.time);
    const uid = `alphabox-${t.replace(/[^A-Za-z0-9._-]/g, "_")}-${e.type}-${e.d.replace(/-/g, "")}${tm ? "-" + pad2(tm[0]) + pad2(tm[1]) : ""}@alphabox`;
    const lines = ["BEGIN:VEVENT", `UID:${uid}`, `DTSTAMP:${dtstamp}`];
    if (tm) {
      const start = etMs(e.d, tm[0], tm[1]);
      lines.push(`DTSTART:${utcIcs(start)}`, `DTEND:${utcIcs(start + 3600e3)}`);
    } else {
      lines.push(`DTSTART;VALUE=DATE:${e.d.replace(/-/g, "")}`, `DTEND;VALUE=DATE:${nextDay(e.d).replace(/-/g, "")}`);
    }
    lines.push(`SUMMARY:${escapeIcs(summary)}`);
    const desc = [];
    if (e.name) desc.push(String(e.name));
    if (e.est) desc.push("Estimated date, not confirmed");
    if (desc.length) lines.push(`DESCRIPTION:${escapeIcs(desc.join(" · "))}`);
    lines.push("TRANSP:TRANSPARENT", "BEGIN:VALARM", "ACTION:DISPLAY", `DESCRIPTION:${escapeIcs(summary)}`, `TRIGGER:${tm ? "-PT1H" : "-PT15H"}`, "END:VALARM", "END:VEVENT");
    return lines;
  }
  function buildIcs(events, opts = {}) {
    const now = opts.now == null ? new Date() : new Date(opts.now);
    const dtstamp = utcIcs(Number.isNaN(now.getTime()) ? new Date() : now);
    const sorted = [...(Array.isArray(events) ? events : [])].sort((a, b) => String(a.d || "").localeCompare(String(b.d || "")) ||
      (TYPE_ORDER[a.type] ?? 9) - (TYPE_ORDER[b.type] ?? 9) || String(a.t || "").localeCompare(String(b.t || "")));
    const lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//AlphaBox//Watchlist events//EN", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
      `X-WR-CALNAME:${escapeIcs(opts.calName || "AlphaBox watchlist events")}`];
    for (const e of sorted) lines.push(...vevent(e, dtstamp));
    lines.push("END:VCALENDAR");
    return lines.map(foldLine).join("\r\n") + "\r\n";
  }

  // ---- browser pieces ----
  async function copyText(text) {
    try { if (navigator.clipboard && navigator.clipboard.writeText) { await navigator.clipboard.writeText(text); return true; } } catch {}
    try {
      const ta = document.createElement("textarea");
      ta.value = text; ta.setAttribute("readonly", ""); ta.style.position = "fixed"; ta.style.opacity = "0";
      document.body.append(ta); ta.select();
      const ok = !!(document.execCommand && document.execCommand("copy"));
      ta.remove(); return ok;
    } catch { return false; }
  }
  function downloadText(name, text, type) {
    const url = URL.createObjectURL(new Blob([text], {type})), a = document.createElement("a");
    a.href = url; a.download = name; a.rel = "noopener";
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function calendarPanel(ctx = {}) {
    const cal = ctx.calendar || null, tickers = ctx.tickers || [], hasCal = !!(cal && Array.isArray(cal.events));
    const status = h("span", {class: "muted small", role: "status"});
    const btn = h("button", {class: "btn", type: "button", onclick: () => {
      if (!hasCal) { status.textContent = "No calendar dates are on file yet."; return; }
      const events = watchlistEvents(cal, tickers);
      if (!events.length) { status.textContent = "No upcoming calendar events for your watchlist."; return; }
      downloadText("alphabox-watchlist.ics", buildIcs(events, {now: new Date(), calName: "AlphaBox watchlist events"}), "text/calendar");
      status.textContent = `Downloaded ${events.length} event${events.length === 1 ? "" : "s"}. Open the file to add them to your calendar.`;
    }}, "Add events to calendar (.ics)");
    if (!hasCal) btn.disabled = true;
    return [h("h2", {}, "Calendar reminders"),
      h("div", {class: "box cal-reminders"},
        h("p", {class: "muted small"}, "Add your watchlist's upcoming earnings, ex-dividend and dividend payment dates to your phone or computer calendar."),
        h("div", {class: "set alert-buttons"}, btn, status),
        h("p", {class: "muted small"}, hasCal ? "Dates can change; estimated earnings dates are marked in the file." : "No calendar dates are on file yet."))];
  }

  function panel(ctx = {}) {
    const onApplied = ctx.onApplied || (() => location.reload());
    const msg = h("span", {class: "muted small sync-msg", role: "status"});
    const ta = h("textarea", {class: "sync-code", spellcheck: "false", autocomplete: "off", "aria-label": "Sync code or backup",
      placeholder: "Create a sync code to move your data to another device, or paste a code or backup here."});
    const say = text => { msg.textContent = text || ""; };
    async function makeCode(copy) {
      try {
        const code = await encode(collect(localStorage));
        ta.value = code;
        if (!copy) { say("Sync code ready. Copy it to your other device."); return; }
        const ok = await copyText(code);
        say(ok ? "Sync code copied. Paste it on your other device and press Apply pasted code." : "Sync code ready. Select it above and copy it to your other device.");
      } catch { say("Couldn't create a sync code in this browser."); }
    }
    async function applyText(text) {
      try {
        const data = await decodeAny(text);
        if (!confirm("Replace your watchlist, notes, alerts, settings and saved portfolios in this browser with this backup?")) { say("Nothing was replaced."); return; }
        apply(localStorage, data);
        say("Applied. Reloading…");
        onApplied();
      } catch (e) { say((e && e.message) || "Couldn't read that code or backup."); }
    }
    const makeBtn = h("button", {class: "btn", type: "button", onclick: () => makeCode(true)}, "Create sync code");
    const copyBtn = h("button", {class: "btn", type: "button", onclick: async () => {
      if (!ta.value.trim()) return makeCode(true);
      const ok = await copyText(ta.value.trim());
      say(ok ? "Sync code copied." : "Select the code above and copy it.");
    }}, "Copy code");
    const dlBtn = h("button", {class: "btn", type: "button", onclick: () => {
      try { downloadText(`alphabox-backup-${todayIso()}.json`, backupText(collect(localStorage)), "application/json"); say("Backup file downloaded."); }
      catch { say("Couldn't download the backup."); }
    }}, "Download backup (.json)");
    const file = h("input", {type: "file", accept: ".json,application/json", hidden: true, onchange: async () => {
      const f = file.files && file.files[0]; if (!f) return;
      try { const text = await f.text(); ta.value = text; await applyText(text); }
      catch { say("Couldn't read that file."); }
      file.value = "";
    }});
    const fileBtn = h("button", {class: "btn", type: "button", onclick: () => file.click()}, "Import backup file");
    const applyBtn = h("button", {class: "btn main", type: "button", onclick: () => applyText(ta.value)}, "Apply pasted code");
    return [h("h2", {}, "Sync & backup"),
      h("div", {class: "box sync-box"},
        h("p", {class: "muted small"}, "Move your watchlist, notes, screens, alerts, settings and saved portfolios between devices with a sync code or a backup file. Everything stays in your browser; no server is involved."),
        h("div", {class: "set sync-actions"}, makeBtn, copyBtn, dlBtn, fileBtn, file),
        ta,
        h("div", {class: "set sync-apply"}, applyBtn, msg),
        h("p", {class: "muted small"}, "A sync code holds your notes and portfolios in readable form; keep it private."))];
  }

  return {VERSION, KEYS, collect, validate, apply, backupText, b64url, unb64url, encode, decode, decodeAny,
    watchlistEvents, buildIcs, foldLine, escapeIcs, etOffset, todayIso, calendarPanel, panel};
})();
if (typeof module !== "undefined") module.exports = SYNC;
