// Building blocks shared by the pages of the stock app (stock.html, rankings.html, risk.html): elements, number formats and charts.
"use strict";
const $ = id => document.getElementById(id), NS = "http://www.w3.org/2000/svg";
// building blocks: text always goes in as text, never as markup
function h(tag, props, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) k === "class" ? e.className = v : k.startsWith("on") ? e.addEventListener(k.slice(2), v) : v === true ? e.setAttribute(k, "") : v != null && v !== false && e.setAttribute(k, v);
  e.append(...kids.flat().filter(x => x != null && x !== false)); return e;
}
function s(tag, at, text) { const e = document.createElementNS(NS, tag); for (const k in at) e.setAttribute(k, at[k]); if (text != null) e.textContent = text; return e; }
const has = v => v != null && isFinite(v), neg = t => String(t).replace(/^-(?=0(\.0*)?$)/, "").replace(/^-/, "−");
const pct = (v, d = 1) => has(v) ? neg((100 * v).toLocaleString("en-US", {minimumFractionDigits: d, maximumFractionDigits: d})) + "%" : "–";
const flat = (v, d) => Math.abs(100 * v) < .5 * 10 ** -d, sgn = (v, d = 1) => has(v) ? flat(v, d) ? pct(0, d) : (v > 0 ? "+" : "") + pct(v, d) : "–";
const pts = v => has(v) ? (v >= 5e-4 ? "+" : "") + neg((flat(v, 1) ? 0 : 100 * v).toFixed(1)) + " pts" : "–";
const mult = (v, d = 1) => has(v) ? (Math.abs(v) >= 1000 ? Math.round(v).toLocaleString("en-US") : neg(v.toFixed(d))) + "×" : "–";
const num = (v, d = 2) => has(v) ? neg(v.toLocaleString("en-US", {minimumFractionDigits: d, maximumFractionDigits: d})) : "–";
const big = v => { if (!has(v)) return "–"; const a = Math.abs(v), u = a >= 1e12 ? [1e12, "T"] : a >= 1e9 ? [1e9, "B"] : a >= 1e6 ? [1e6, "M"] : a >= 1e3 ? [1e3, "K"] : [1, ""]; const x = v / u[0]; return neg(x.toFixed(Math.abs(x) >= 100 || u[0] === 1 ? 0 : Math.abs(x) >= 10 ? 1 : 2)) + u[1]; };
const usd = v => has(v) ? neg(v < 0 ? "-$" : "$") + big(Math.abs(v)) : "–";
const cash = v => C.currency === "USD" ? usd(v) : has(v) ? big(v) + " " + C.currency : "–";
const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const day = d => { const [y, m, x] = d.split("-"); return (x ? +x + " " : "") + MON[m - 1] + " " + y; };
const FMT = {pct: v => pct(v), x: v => mult(v, 2), pts: v => pts(v)};
const chg = (a, b) => has(a) && has(b) && b > 0 && a >= 0 ? a / b - 1 : null;
const pe = (v, yld) => v ? mult(v) : has(yld) && yld < 0 ? "Loss" : "–";
const tone = v => !has(v) || Math.abs(v) < 5e-4 ? "" : v > 0 ? "up" : "down";
const med = a => { const v = a.filter(has).sort((x, y) => x - y), n = v.length; return n ? n % 2 ? v[n >> 1] : (v[n / 2 - 1] + v[n / 2]) / 2 : null; };
const how = (...p) => h("details", {}, h("summary", {}, "How to read this"), p.map(x => h("p", {}, x)));
const table = (head, rows) => h("div", {class: "scroll"}, h("table", {}, head.some(x => x) && h("thead", {}, h("tr", {}, head.map(x => h("th", {class: x.className || null}, x)))), h("tbody", {}, rows.map(r => r instanceof Node ? r : h("tr", {}, r.map(c => c instanceof Node && c.tagName === "TD" ? c : h("td", {}, c)))))));
const tile = (v, label) => h("div", {class: "tile"}, h("b", {}, v), h("span", {}, label));

// charts
function tipAt(ev, head, rows) {
  const t = $("tip"); t.replaceChildren(h("div", {class: "muted"}, head), ...rows.map(([name, val, col]) => { const d = h("div", {}); if (col) { const i = h("i"); i.style.background = col; d.append(i); } d.append(h("b", {}, val), " " + name); return d; }));
  t.hidden = false; const r = t.getBoundingClientRect(); t.style.left = Math.max(6, Math.min(innerWidth - r.width - 6, ev.clientX + 14)) + "px"; t.style.top = Math.max(6, ev.clientY - r.height - 12) + "px";
}
const tipOff = () => { $("tip").hidden = true; };
function ticks(lo, hi, n = 4) { const raw = (hi - lo) / n || 1, p = 10 ** Math.floor(Math.log10(raw)), st = [1, 2, 2.5, 5, 10].map(k => k * p).find(k => k >= raw); const out = []; for (let v = Math.ceil(lo / st - 1e-9) * st; v <= hi + st * 1e-6; v += st) out.push(Math.abs(v) < st * 1e-9 ? 0 : v); return out; }
// o: {x: labels, series: [{name, v, col}], kind: "line"|"col", fmt, zero, ref: [label, value], name (spoken)}
function chart(o) {
  const W = innerWidth < 560 ? 340 : o.w || 480, H = o.h || 220, L = 52, R = 12, T = 14, B = 26, n = o.x.length, all = o.series.flatMap(q => q.v).filter(has);
  if (all.length < 2 || n < 2 || all.every(v => v === 0)) return h("p", {class: "muted small"}, "Not enough figures to draw this.");
  if (o.ref && has(o.ref[1])) all.push(o.ref[1]);
  let lo = Math.min(...all), hi = Math.max(...all); if (o.kind === "col" || o.zero) { lo = Math.min(0, lo); hi = Math.max(0, hi); }
  const pad = (hi - lo || Math.abs(hi) || 1) * .06; if (lo !== 0) lo -= pad; if (hi !== 0) hi += pad;
  const svg = s("svg", {viewBox: `0 0 ${W} ${H}`, role: "img", tabindex: 0, "aria-label": o.name}), Y = v => T + (H - T - B) * (hi - v) / (hi - lo), slot = (W - L - R) / n, X = o.kind === "col" ? i => L + slot * (i + .5) : i => L + (W - L - R) * i / (n - 1);
  const tick = v => (o.tick || o.fmt)(v).replace(/\.0+(?=\D|$)/, "");
  for (const v of ticks(lo, hi)) svg.append(s("line", {x1: L, x2: W - R, y1: Y(v), y2: Y(v), stroke: "var(--line)"}), s("text", {x: L - 7, y: Y(v) + 4, "text-anchor": "end"}, tick(v)));
  const every = Math.ceil(n / (W < 320 ? 3 : W < 400 ? 4 : o.kind === "col" ? 6 : 5)), lab = o.lab || (z => z);
  for (let i = n - 1; i >= 0; i -= every) { const x = X(i), edge = o.kind !== "col" && i === n - 1; if (x > L + 8 || o.kind === "col") svg.append(s("text", {x: edge ? W - R : x, y: H - 7, "text-anchor": edge ? "end" : "middle"}, lab(o.x[i]))); }
  const hair = s("line", {y1: T, y2: H - B, stroke: "var(--muted)", visibility: "hidden"});
  if (o.kind === "col") {
    const k = o.series.length, w = Math.min(24, (slot - 4) / k - 2);
    o.series.forEach((q, j) => q.v.forEach((v, i) => { if (!has(v)) return; const x = X(i) + (j - k / 2) * (w + 2) + 1, y0 = Y(0), y = Y(v), hh = Math.abs(y - y0), r = Math.min(4, hh, w / 2), up = v >= 0 ? -1 : 1;
      svg.append(s("path", {d: `M${x} ${y0}V${y - up * r}Q${x} ${y} ${x + r} ${y}H${x + w - r}Q${x + w} ${y} ${x + w} ${y - up * r}V${y0}Z`, fill: o.mark != null && o.mark !== i ? "var(--dim)" : q.col})); }));
    svg.append(s("line", {x1: L, x2: W - R, y1: Y(0), y2: Y(0), stroke: "var(--muted)"}));
  }
  if (o.ref && has(o.ref[1])) svg.append(s("line", {x1: L, x2: W - R, y1: Y(o.ref[1]), y2: Y(o.ref[1]), stroke: "var(--muted)", "stroke-width": 1.5, "stroke-dasharray": "6 4"}));
  svg.append(hair);
  if (o.kind !== "col") for (const q of o.series) { let d = "", pen = false; q.v.forEach((v, i) => { if (has(v)) { d += `${pen ? "L" : "M"}${X(i).toFixed(1)} ${Y(v).toFixed(1)}`; pen = true; } else pen = false; }); svg.append(s("path", {d, fill: "none", stroke: q.col, "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round"})); let z = n - 1; while (z > 0 && !has(q.v[z])) z--; svg.append(s("circle", {cx: X(z), cy: Y(q.v[z]), r: 4, fill: q.col, stroke: "var(--card)", "stroke-width": 2})); }
  if (o.ref && has(o.ref[1])) svg.append(s("text", {x: L + 4, y: Y(o.ref[1]) - 6, style: "paint-order:stroke;stroke:var(--card);stroke-width:4px"}, `${o.ref[0]} ${o.fmt(o.ref[1])}`));
  let cur = n - 1;
  const show = (i, ev) => { cur = i; hair.setAttribute("x1", X(i)); hair.setAttribute("x2", X(i)); hair.setAttribute("visibility", "visible"); tipAt(ev, (o.full || lab)(o.x[i]), o.series.map(q => [q.name, has(q.v[i]) ? (o.tip || o.fmt)(q.v[i]) : "–", q.col]).concat(o.ref && has(o.ref[1]) ? [[o.ref[0], o.fmt(o.ref[1])]] : [])); };
  const off = () => { hair.setAttribute("visibility", "hidden"); tipOff(); };
  svg.addEventListener("pointermove", ev => { const b = svg.getBoundingClientRect(), x = (ev.clientX - b.left) * W / b.width; show(Math.max(0, Math.min(n - 1, o.kind === "col" ? Math.floor((x - L) / slot) : Math.round((x - L) / (W - L - R) * (n - 1)))), ev); });
  svg.addEventListener("pointerleave", off); svg.addEventListener("blur", off);
  const key = i => { const b = svg.getBoundingClientRect(); show(i, {clientX: b.left + X(i) * b.width / W, clientY: b.top + 30}); };
  svg.addEventListener("keydown", ev => { if (ev.key === "ArrowLeft" || ev.key === "ArrowRight") { ev.preventDefault(); key(Math.max(0, Math.min(n - 1, cur + (ev.key === "ArrowLeft" ? -1 : 1)))); } });
  const out = h("div", {}); if (o.series.length > 1) out.append(h("div", {class: "key"}, o.series.map(q => { const i = h("i"); i.style.background = q.col; return h("span", {}, i, q.name); })));
  out.append(svg); return out;
}
const box = (title, sub, ...kids) => h("div", {class: "box"}, h("h3", {}, title), sub && h("div", {class: "muted small"}, sub), kids);
const S1 = "var(--s1)", S2 = "var(--s2)", S3 = "var(--s3)";
function switcher(names, draw) { const hold = h("div", {}), seg = h("div", {class: "seg"}); names.forEach(([k, label], i) => seg.append(h("button", {type: "button", "aria-pressed": String(i === 0), onclick: ev => { seg.querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", String(b === ev.currentTarget))); tipOff(); hold.replaceChildren(draw(k)); }}, label))); hold.append(draw(names[0][0])); return h("div", {}, names.length > 1 && seg, hold); }

// Site frame on every page: name and mark in the nav bar, one "prices as of" stamp, and a footer
const APP = "AlphaBox";
(() => {
  const nav = document.querySelector("nav.app"); if (!nav) return;
  nav.prepend(h("a", {class: "brand", href: "./", "aria-label": APP + " home"}, h("img", {src: "favicon.svg", alt: ""}), APP));
  nav.querySelectorAll('a[href="./"]:not(.brand)').forEach(a => { a.textContent = "Market Overview"; });      // the first page, whatever a page's own HTML calls it
  // the Watchlist tab after Research, on pages whose own HTML doesn't list it; with a watchlist, the count of what's new (watchlist.js)
  let wl = nav.querySelector('a[href="watchlist.html"]');
  if (!wl) { wl = h("a", {href: "watchlist.html"}, "Watchlist"); const r = nav.querySelector('a[href="company.html"]'); r ? r.after(wl) : nav.append(wl); }
  let watched = []; try { watched = JSON.parse(localStorage.getItem("research-watch")) || []; } catch {}
  if (watched.length && !wl.hasAttribute("aria-current")) document.head.append(h("script", {src: "watchlist.js", onload: () => WATCH.badge(wl)}));
  const stamp = h("span", {class: "asof"}); nav.append(stamp);
  fetch("stock-data/index.json").then(r => r.ok ? r.json() : null).then(x => { if (x && x.prices) stamp.textContent = "Prices as of " + day(x.prices); }).catch(() => {});
  document.querySelector("main").after(h("footer", {class: "site"}, h("b", {}, APP), h("span", {}, `© ${new Date().getFullYear()}`)));
})();
