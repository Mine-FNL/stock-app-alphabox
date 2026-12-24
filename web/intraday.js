// The Intraday box on the Research Price screen (web/company.html). Nothing is requested until the reader presses Load intraday.
// It asks the site's own /api/v1/intraday/<ticker> (cloudflare/intraday.js; only on Cloudflare), shows the latest quote and the
// day's 5-minute bars in New York time with the previous close as a guide, and falls back to plain words when the route or the
// upstream feed is unavailable. Needs ui.js.
"use strict";
const INTRADAY = (() => {
  const LINE = "5-minute bars in New York time; may be delayed. Pre- and post-market trading is included when available.";
  const UNAVAILABLE = "Intraday quotes aren't available right now.";
  const NO_COPY = "Intraday quotes aren't available on this copy.";
  const STATES = {REGULAR: "Market open", PRE: "Pre-market", PREPRE: "Pre-market", POST: "After hours", POSTPOST: "After hours", CLOSED: "Market closed"};
  const SESSIONS = ["Regular session", "Pre-market", "After hours"];
  const ok = v => typeof v === "number" && Number.isFinite(v);

  function price(v, digits) {
    if (!has(v)) return "–";
    const d = digits != null ? digits : Math.abs(v) < 1 && v !== 0 ? 4 : 2;
    return (v < 0 ? "−$" : "$") + Math.abs(v).toLocaleString("en-US", {minimumFractionDigits: d, maximumFractionDigits: d});
  }
  function derive(data) {
    const last = data && has(data.price) ? data.price : null;
    const prev = data && has(data.previousClose) ? data.previousClose : null;
    const change = data && has(data.change) ? data.change : has(last) && has(prev) ? last - prev : null;
    const changePct = data && has(data.changePct) ? data.changePct : has(change) && has(prev) && prev > 0 ? change / prev : null;
    return {last, prev, change, changePct};
  }
  function change(data) {
    const n = derive(data);
    if (!has(n.change)) return "–";
    const d = has(n.last) && Math.abs(n.last) < 1 ? 4 : 2;
    const dollar = (n.change > 0 ? "+" : "") + price(n.change, d);
    return dollar + (has(n.changePct) ? ` (${sgn(n.changePct, 2)})` : "");
  }
  function range(low, high) { return has(low) && has(high) ? `${price(low)} – ${price(high)}` : "–"; }
  function volume(v) { return has(v) ? big(v) : "–"; }
  function stateLabel(s) { return !s ? "–" : STATES[s] || String(s); }
  function sessionLabel(s) { return SESSIONS[s] || SESSIONS[0]; }

  function zoned(epoch, tz, opts) {
    if (!ok(epoch)) return null;
    const date = new Date(epoch * 1000);
    if (Number.isNaN(date.getTime())) return null;
    try {
      const f = new Intl.DateTimeFormat("en-US", {timeZone: tz || "America/New_York", ...opts});
      const out = {};
      for (const p of f.formatToParts(date)) out[p.type] = p.value;
      return out;
    } catch {
      return null;
    }
  }
  function time(epoch, tz) {
    const p = zoned(epoch, tz, {hour: "numeric", minute: "2-digit", hour12: true});
    if (!p) return "–";
    const ap = (p.dayPeriod || "").toLowerCase().replace(/\s/g, "");
    return `${p.hour}:${p.minute}${ap ? " " + ap : ""}`;
  }
  function dateTime(epoch, tz) {
    const p = zoned(epoch, tz, {month: "short", day: "numeric", hour: "numeric", minute: "2-digit", hour12: true, timeZoneName: "short"});
    if (!p) return "–";
    const ap = (p.dayPeriod || "").toLowerCase();
    const zone = p.timeZoneName ? " " + p.timeZoneName : "";
    return `${p.month} ${p.day}, ${p.hour}:${p.minute}${ap ? " " + ap : ""}${zone}`.replace(/\s+/g, " ").trim();
  }
  function errorText(info) {
    if (!info || info.offline) return UNAVAILABLE;
    if (info.status === 404 && !info.payload) return NO_COPY;
    return UNAVAILABLE;
  }
  function validBars(bars) {
    if (!bars || !Array.isArray(bars.t) || !bars.t.length) return false;
    const n = bars.t.length;
    for (const k of ["o", "h", "l", "c"]) if (!Array.isArray(bars[k]) || bars[k].length !== n) return false;
    for (let i = 0; i < n; i++) if (!ok(bars.t[i]) || !ok(bars.o[i]) || !ok(bars.h[i]) || !ok(bars.l[i]) || !ok(bars.c[i])) return false;
    return true;
  }

  async function fetchQuote(ticker, fetchFn) {
    if (typeof navigator !== "undefined" && navigator.onLine === false) throw {offline: true};
    let res;
    try { res = await (fetchFn || fetch)(`/api/v1/intraday/${encodeURIComponent(ticker)}`, {headers: {Accept: "application/json"}}); }
    catch { throw {offline: true}; }
    if (!res.ok) {
      let payload = null;
      try {
        const ct = (res.headers && res.headers.get && res.headers.get("content-type")) || "";
        if (ct.includes("application/json")) payload = await res.json();
        else { const text = await res.text(); if (text && /^\s*\{/.test(text)) payload = JSON.parse(text); }
      } catch { /* not JSON: the route isn't on this copy */ }
      throw {status: res.status, payload};
    }
    try { return await res.json(); }
    catch { throw {status: res.status, payload: null}; }
  }

  function chart(data) {
    const b = data.bars, n = b.t.length;
    const small = (typeof innerWidth !== "undefined" ? innerWidth : 960) < 560;
    const W = small ? 340 : 960, H = small ? 300 : 380;
    const L = small ? 48 : 60, R = small ? 8 : 14, T = 14, B = 24, gap = 10, R_ = W - R, innerW = R_ - L;
    const vols = Array.isArray(b.v) && b.v.length === n ? b.v : [];
    const maxV = Math.max(0, ...vols.map(v => has(v) ? v : 0)), hasVol = maxV > 0;
    const volH = hasVol ? (small ? 50 : 64) : 0, priceB = H - B - (hasVol ? volH + gap : 0);
    const values = [];
    for (let i = 0; i < n; i++) for (const k of ["o", "h", "l", "c"]) if (has(b[k][i])) values.push(b[k][i]);
    if (has(data.previousClose)) values.push(data.previousClose);
    if (!values.length) return h("p", {class: "muted small"}, "Not enough figures to draw this.");
    let lo = Math.min(...values), hi = Math.max(...values);
    if (hi === lo) { const pad = Math.abs(hi) * .01 || 1; lo -= pad; hi += pad; }
    else { const pad = (hi - lo) * .06; lo -= pad; hi += pad; }
    const X = i => L + (n === 1 ? innerW / 2 : innerW * i / (n - 1));
    const Y = v => T + (priceB - T) * (hi - v) / (hi - lo);
    const Yv = v => H - B - (v / maxV) * (volH - 2);
    const slot = n > 1 ? innerW / (n - 1) : innerW;
    const bw = Math.max(1, Math.min(small ? 4 : 6, slot * .62));
    const flags = Array.isArray(b.s) && b.s.length === n ? b.s : null;
    const svg = s("svg", {viewBox: `0 0 ${W} ${H}`, role: "img", tabindex: 0, "aria-label": `5-minute price and volume bars for ${data.ticker || "this company"}`});

    if (flags) {
      let i = 0;
      while (i < n) {
        const kind = flags[i] | 0; let j = i;
        while (j + 1 < n && (flags[j + 1] | 0) === kind) j++;
        if (kind !== 0) {
          const x0 = n === 1 ? L : X(i) - slot * .5, x1 = n === 1 ? R_ : X(j) + slot * .5;
          const left = Math.max(L, x0), right = Math.min(R_, x1);
          if (right > left) svg.append(s("rect", {x: left, y: T, width: right - left, height: priceB - T, fill: "var(--line)", opacity: ".28"}));
        }
        i = j + 1;
      }
    }
    const axis = v => {
      const d = Math.abs(v) < 1 && v !== 0 ? 4 : 2;
      return v.toLocaleString("en-US", {minimumFractionDigits: d, maximumFractionDigits: d});
    };
    for (const v of ticks(lo, hi, 4)) {
      if (v < lo || v > hi) continue;
      svg.append(s("line", {x1: L, x2: R_, y1: Y(v), y2: Y(v), stroke: "var(--line)"}),
        s("text", {x: L - 6, y: Y(v) + 4, "text-anchor": "end"}, axis(v)));
    }
    if (has(data.previousClose)) {
      const py = Y(data.previousClose);
      svg.append(s("line", {x1: L, x2: R_, y1: py, y2: py, stroke: "var(--muted)", "stroke-width": 1.2, "stroke-dasharray": "5 4"}),
        s("text", {x: L + 4, y: py - 5, style: "paint-order:stroke;stroke:var(--card);stroke-width:4px", "font-size": small ? 10 : 12},
          `Previous close ${price(data.previousClose)}`));
    }
    for (let i = 0; i < n; i++) {
      const o = b.o[i], hi_ = b.h[i], l = b.l[i], c = b.c[i];
      if (![o, hi_, l, c].every(has)) continue;
      const kind = flags ? flags[i] | 0 : 0, col = c >= o ? "var(--good)" : "var(--bad)", alpha = kind === 0 ? 1 : .55;
      const x = X(i), yo = Y(o), yc = Y(c);
      svg.append(s("line", {x1: x, x2: x, y1: Y(hi_), y2: Y(l), stroke: col, "stroke-width": Math.max(1, Math.min(1.5, bw / 3)), opacity: alpha}));
      svg.append(s("rect", {x: x - bw / 2, y: Math.min(yo, yc), width: bw, height: Math.max(1, Math.abs(yc - yo)), fill: col, opacity: alpha}));
    }
    if (hasVol) {
      for (let i = 0; i < n; i++) {
        const v = vols[i]; if (!has(v) || v <= 0) continue;
        const kind = flags ? flags[i] | 0 : 0, col = b.c[i] >= b.o[i] ? "var(--good)" : "var(--bad)";
        const y = Yv(v);
        svg.append(s("rect", {x: X(i) - bw / 2, y, width: bw, height: Math.max(1, H - B - y), fill: col, opacity: kind === 0 ? .45 : .28}));
      }
    }
    const count = n === 1 ? 1 : Math.min(n, small ? 3 : 5), used = new Set();
    for (let j = 0; j < count; j++) {
      const i = count === 1 ? 0 : Math.round(j * (n - 1) / (count - 1));
      if (used.has(i)) continue; used.add(i);
      const anchor = i === 0 ? "start" : i === n - 1 ? "end" : "middle";
      const x = i === 0 ? L : i === n - 1 ? R_ : X(i);
      svg.append(s("text", {x, y: H - 6, "text-anchor": anchor}, time(b.t[i], data.timezone)));
    }
    const hair = s("line", {y1: T, y2: H - B, stroke: "var(--muted)", visibility: "hidden"});
    svg.append(hair);
    let cur = n - 1;
    const show = (i, ev) => {
      cur = i;
      const x = X(i);
      hair.setAttribute("x1", x); hair.setAttribute("x2", x); hair.setAttribute("visibility", "visible");
      const kind = flags ? flags[i] | 0 : 0;
      tipAt(ev, `${data.ticker || ""} ${dateTime(b.t[i], data.timezone)}`, [
        ["Open", price(b.o[i])], ["High", price(b.h[i])], ["Low", price(b.l[i])], ["Close", price(b.c[i])],
        ["Volume", has(b.v?.[i]) ? big(b.v[i]) : "–"], ["Session", sessionLabel(kind)]
      ]);
    };
    const hide = () => { hair.setAttribute("visibility", "hidden"); tipOff(); };
    svg.addEventListener("pointermove", ev => {
      const rect = svg.getBoundingClientRect(); if (!rect.width) return;
      const x = (ev.clientX - rect.left) * W / rect.width;
      const i = n === 1 ? 0 : Math.max(0, Math.min(n - 1, Math.round((x - L) / innerW * (n - 1))));
      show(i, ev);
    });
    svg.addEventListener("pointerleave", hide);
    svg.addEventListener("blur", hide);
    svg.addEventListener("keydown", ev => {
      if (ev.key !== "ArrowLeft" && ev.key !== "ArrowRight") return;
      ev.preventDefault();
      const i = Math.max(0, Math.min(n - 1, cur + (ev.key === "ArrowLeft" ? -1 : 1)));
      const rect = svg.getBoundingClientRect();
      show(i, {clientX: rect.left + X(i) * rect.width / W, clientY: rect.top + 24});
    });
    return h("div", {class: "intraday-chart"}, svg);
  }

  function section(ticker) {
    let data = null, loading = false, error = null, timer = null, seq = 0;
    const button = h("button", {class: "btn", type: "button"}, "Load intraday");
    const body = h("div", {class: "intraday-body"});
    const root = h("div", {class: "box intraday"}, h("div", {class: "intraday-head"}, h("h3", {}, "Intraday"), button), body,
      h("p", {class: "muted small intraday-line"}, LINE));

    const extLine = (label, q) => h("span", {class: "intraday-ext-item"}, h("b", {}, label + " "), price(q.price), " ",
      h("span", {class: tone(q.changePct)}, change(q)));
    function render() {
      if (!data) {
        if (loading) body.replaceChildren(h("p", {class: "muted"}, "Loading intraday quotes…"));
        else if (error) body.replaceChildren(h("p", {class: "note"}, error));
        else body.replaceChildren();
        return;
      }
      const n = derive(data);
      const priceTile = h("div", {class: "tile"}, h("b", {}, price(n.last)), h("span", {}, "Last price"));
      const changeTile = h("div", {class: "tile"}, h("b", {class: tone(n.changePct)}, change(data)), h("span", {}, "Change from previous close"));
      const rangeTile = h("div", {class: "tile"}, h("b", {}, range(data.low, data.high)), h("span", {}, "Day range"));
      const volTile = h("div", {class: "tile"}, h("b", {}, volume(data.volume)), h("span", {}, "Volume"));
      const meta = [stateLabel(data.marketState)];
      if (has(data.quoteTime)) meta.push("Quote at " + dateTime(data.quoteTime, data.timezone));
      if (has(data.previousClose)) meta.push("Previous close " + price(data.previousClose));
      if (has(data.open)) meta.push("Open " + price(data.open));
      const children = [];
      if (error) children.push(h("p", {class: "note"}, error));
      children.push(h("div", {class: "tiles intraday-tiles"}, priceTile, changeTile, rangeTile, volTile),
        h("p", {class: "small muted intraday-meta"}, meta.join(" · ")));
      const ext = [];
      if (data.preMarket) ext.push(extLine("Pre-market", data.preMarket));
      if (data.postMarket) ext.push(extLine("After hours", data.postMarket));
      if (ext.length) children.push(h("p", {class: "small intraday-ext"}, ...ext.flatMap((x, i) => i ? [" · ", x] : [x])));
      children.push(chart(data));
      body.replaceChildren(...children);
    }
    function visible() {
      if (!root.isConnected || typeof document === "undefined" || document.visibilityState === "hidden") return false;
      const r = root.getBoundingClientRect();
      return r.bottom > 0 && r.top < (innerHeight || 0) && r.right > 0 && r.left < (innerWidth || 0);
    }
    function startTimer() {
      if (timer) return;
      timer = setInterval(() => {
        if (!root.isConnected) { clearInterval(timer); timer = null; return; }
        if (!visible() || loading) return;
        load(false);
      }, 60000);
    }
    async function load(manual) {
      if (loading) return;
      loading = true;
      const mine = ++seq;
      button.disabled = true;
      if (manual && !data) {
        error = null;
        button.textContent = "Loading…";
        render();
      }
      try {
        const payload = await fetchQuote(ticker);
        if (mine !== seq || !root.isConnected) return;
        if (!payload || !validBars(payload.bars)) throw {status: 200, payload: null};
        data = payload; error = null;
        button.textContent = "Refresh";
        loading = false;
        render();
        startTimer();
      } catch (e) {
        if (mine !== seq || !root.isConnected) return;
        error = errorText(e);
        if (!data) button.textContent = "Try again";
        loading = false;
        render();
      } finally {
        if (mine === seq) { loading = false; button.disabled = false; }
      }
    }
    button.addEventListener("click", () => load(true));
    return root;
  }

  const format = {price, change, range, volume, time, dateTime, stateLabel, sessionLabel, errorText, derive};
  return {section, chart, fetchQuote, validBars, format, LINE, UNAVAILABLE, NO_COPY};
})();
if (typeof module !== "undefined") module.exports = INTRADAY;
