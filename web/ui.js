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

// Decorative line icons. Labels and shortcuts stay in text.
const ICONS = {
  research: "M4 3h5q1 0 1 1v6q0 1-1 1H4q-1 0-1-1V4q0-1 1-1zm11 0h5q1 0 1 1v3q0 1-1 1h-5q-1 0-1-1V4q0-1 1-1zM4 15h5q1 0 1 1v4q0 1-1 1H4q-1 0-1-1v-4q0-1 1-1zm11-3h5q1 0 1 1v7q0 1-1 1h-5q-1 0-1-1v-7q0-1 1-1z",
  rankings: "M3 20V10h6v10m0 0V4h6v16m0 0V13h6v7M2 20h20",
  portfolio: "M10 3a9 9 0 1 0 11 11H10zM14 2v8h8a9 9 0 0 0-8-8z",
  calendar: "M7 3v4m10-4v4M3 10h18M5 5h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2z",
  search: "M18 10.5A7.5 7.5 0 1 1 3 10.5a7.5 7.5 0 0 1 15 0zM16 16l5 5",
  rising: "M5 19 19 5M6 5h13v13",
  falling: "M5 5l14 14M6 19h13V6",
  layers: "M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5",
  chart: "M3 3v17h18M7 14l4-4 3 3 6-7",
  clock: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM12 7v5l3 2",
  exchange: "M3 8h18l-5-5M21 16H3l5 5",
  globe: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM3 12h18M12 3a15 15 0 0 0 0 18 15 15 0 0 0 0-18Z",
  check: "m5 12 4.5 4.5L19 7",
  question: "M9 9a3 3 0 1 1 4 2.8q-1 .45-1 2.2M12 17h.01M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0",
  "Basic Materials": "M12 2 3 7v10l9 5 9-5V7zM3 7l9 5 9-5M12 12v10M7.5 4.5l9 5",
  "Communication Services": "M8 8a6 6 0 0 0 0 8M4.8 4.7a10 10 0 0 0 0 14.6M16 8a6 6 0 0 1 0 8m3.2-11.3a10 10 0 0 1 0 14.6M14 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0M12 14v7",
  "Consumer Cyclical": "M5 7h14l1.2 13H3.8zM9 10V6a3 3 0 1 1 6 0v4",
  "Consumer Defensive": "M2 4h3l2.5 12H19l2-9H6M10 20a1 1 0 1 1-2 0 1 1 0 1 1 2 0M19 20a1 1 0 1 1-2 0 1 1 0 1 1 2 0",
  Energy: "M13 2 4 14h7l-1 8 10-13h-8z",
  "Financial Services": "M2 8l10-5 10 5H2zM5 11v7m4.7-7v7m4.6-7v7m4.7-7v7M2 21h20",
  Healthcare: "M9 3h6v6h6v6h-6v6H9v-6H3V9h6z",
  Industrials: "M3 21V4h4l1 8 6-4v4l7-4v13zM7 17h1m3 0h1m3 0h1",
  "Real Estate": "m2 11 10-8 10 8M5 9v12h5v-7h4v7h5V9",
  Technology: "M5 5h14v14H5zM9 9h6v6H9zM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3",
  Utilities: "M9 17c0-3-4-3.6-4-8a7 7 0 1 1 14 0c0 4.4-4 5-4 8H9zm1 4h4m-2-4v-5l-2-2m2 2 2-2",
  star: "M12 3l2.8 5.7 6.3.9-4.55 4.45 1.07 6.25L12 17.35 6.38 20.3l1.07-6.25L2.9 9.6l6.3-.9z",
  filters: "M3 7h3m4 0h11M3 17h11m4 0h3M10 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0zm8 10a2 2 0 1 1-4 0 2 2 0 1 1 4 0z",
  report: "M5 3h10l4 4v14H5zM14 3v5h5M9 12h6m-6 4h6",
  download: "M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4",
  upload: "M12 15V3m-5 5 5-5 5 5M4 16v4h16v-4",
  print: "M6 9V3h12v6M6 18H3V9h18v9h-3M6 14h12v7H6zM17 11.5h1",
  lock: "M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3m-4 5v2"
};
function glyph(name) {
  if (!Object.hasOwn(ICONS, name)) return null;
  const icon = s("svg", {class: "glyph", viewBox: "0 0 24 24", "aria-hidden": true});
  icon.append(s("path", {d: ICONS[name]}));
  return icon;
}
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
  // the Macro tab after Rankings, on pages whose own HTML doesn't list it
  if (!nav.querySelector('a[href="macro.html"]')) { const m = h("a", {href: "macro.html"}, "Macro"), rk = nav.querySelector('a[href="rankings.html"]'); rk ? rk.after(m) : nav.append(m); }
  let watched = []; try { watched = JSON.parse(localStorage.getItem("research-watch")) || []; } catch {}
  if (watched.length && !wl.hasAttribute("aria-current")) document.head.append(h("script", {src: "watchlist.js", onload: () => WATCH.badge(wl)}));
  // the IPOs page after Rankings, on pages whose own HTML doesn't list it
  let ipo = nav.querySelector('a[href="ipos.html"]');
  if (!ipo) { ipo = h("a", {href: "ipos.html"}, "IPOs"); const r = nav.querySelector('a[href="rankings.html"]'); r ? r.after(ipo) : nav.append(ipo); }
  // the Terminal page after Rankings, on pages whose own HTML doesn't list it
  let terminal = nav.querySelector('a[href="signalforge.html"]');
  if (!terminal) { terminal = h("a", {href: "signalforge.html"}, "Terminal"); const r = nav.querySelector('a[href="rankings.html"]'); r ? r.after(terminal) : nav.append(terminal); }
  // the Heatmap and Gamma links after IPOs, on pages whose own HTML doesn't list them
  let hm = nav.querySelector('a[href="heatmap.html"]');
  if (!hm) { hm = h("a", {href: "heatmap.html"}, "Heatmap"); const r = nav.querySelector('a[href="ipos.html"]') || nav.querySelector('a[href="rankings.html"]'); r ? r.after(hm) : nav.append(hm); }
  let gm = nav.querySelector('a[href="gamma.html"]');
  if (!gm) { gm = h("a", {href: "gamma.html"}, "Gamma"); hm.after(gm); }
  // the Option flow link after Gamma, on pages whose own HTML doesn't list them
  if (!nav.querySelector('a[href="flow.html"]')) { const fl = h("a", {href: "flow.html"}, "Flow"); gm.after(fl); }
  // no Arbitrage tab for now (owner, 2026-12-23): the page stays at arbitrage.html
  const pages = {"./": "research", "company.html": "report", "watchlist.html": "star", "rankings.html": "rankings", "markets.html": "chart", "bonds.html": "layers", "shipping.html": "globe", "ipos.html": "rising", "signalforge.html": "chart", "heatmap.html": "chart", "gamma.html": "layers", "flow.html": "layers", "arbitrage.html": "exchange", "macro.html": "filters", "risk.html": "portfolio", "world.html": "globe", "map.html": "layers"};
  for (const a of nav.querySelectorAll("a:not(.brand)")) a.prepend(glyph(pages[a.getAttribute("href")]));
  const find = document.querySelector(".find");
  if (find) {
    find.prepend(glyph("search"));
    find.append(h("kbd", {"aria-hidden": "true"}, "/"));
    $("keys").replaceChildren(glyph("question"));
  }
  const stamp = h("span", {class: "asof"}); nav.append(stamp);
  // a page whose figures come from its own prices names that file in <body data-prices="...">, so the stamp gives their date
  fetch(document.body.dataset.prices || "stock-data/index.json").then(r => r.ok ? r.json() : null).then(x => { const d = x && (x.prices || x.prices_to); if (d) stamp.append(glyph("calendar"), h("span", {}, "Prices as of ", h("time", {datetime: d}, day(d)))); }).catch(() => {});
  document.querySelector("main").after(h("footer", {class: "site"}, h("b", {}, APP), h("span", {}, `© ${new Date().getFullYear()}`)));
})();
