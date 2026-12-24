// The Market map (web/map.html): every company as one tile — size is market value, colour is the return over the period picked at
// the top, sectors kept together and labelled. Click a tile for the company's research sheet. The tiles come from
// stock-data/ranks.json (scripts/build_stock_pages.py); the breadth strip above from stock-data/market.json
// (scripts/build_market.py), which may be missing. The map is one SVG drawn by hand: a squarified treemap lays rows of tiles
// along the shorter side of what is left, each row as square as it can be (Bruls, Huizing and van Wijk). Needs ui.js.
"use strict";
(() => {
  const SPAN = {"1M": "1 month", "3M": "3 months", "YTD": "This year", "1Y": "1 year"}, KEY = {"1M": "r1m", "3M": "r3m", "YTD": "rytd", "1Y": "y1"};
  const LIMIT = {"r1m": .08, "r3m": .15, "rytd": .3, "y1": .5};        // a return this big is already fully saturated
  let RK = null, span = "3M", paint = [], W = 0, hold = null, wait = 0;
  const r2 = v => Math.round(v * 100) / 100;
  // fills from the page's card towards green or red; precomputed, so repainting 4,000 tiles is just attribute sets
  const SHADES = (() => { const out = []; for (let i = 0; i <= 20; i++) { const p = Math.round(8 + 72 * i / 20); out.push([`color-mix(in srgb, var(--good) ${p}%, var(--card))`, `color-mix(in srgb, var(--bad) ${p}%, var(--card))`]); } return out; })();
  const fill = r => { const v = r[KEY[span]]; if (!has(v)) return "var(--soft)"; if (v === 0) return "var(--card)"; return SHADES[Math.min(20, Math.round(20 * Math.min(1, Math.abs(v) / LIMIT[KEY[span]])))][v > 0 ? 0 : 1]; };
  const col = v => has(v) && v > 0 ? "var(--good)" : has(v) && v < 0 ? "var(--bad)" : null;

  // the squarified layout: items are {a: area, r: what the tile stands for}, biggest first
  function worst(band, len, side) {
    const thick = len / side;
    let m = 1;
    for (const it of band) { const along = it.a / thick; m = Math.max(m, along / thick, thick / along); }
    return m;
  }
  function treemap(items, x, y, w, h, out) {
    let i = 0;
    while (i < items.length) {
      const side = Math.min(w, h), band = [items[i]];
      let len = items[i].a, best = worst(band, len, side), j = i + 1;
      while (j < items.length) {
        const next = worst(band.concat(items[j]), len + items[j].a, side);
        if (next <= best) { band.push(items[j]); len += items[j].a; best = next; j++; } else break;
      }
      const thick = len / side;
      if (w >= h) { let cy = y; for (; i < j; i++) { const hh = items[i].a / thick; out.push({x, y: cy, w: thick, h: hh, r: items[i].r}); cy += hh; } x += thick; w -= thick; }
      else { let cx = x; for (; i < j; i++) { const ww = items[i].a / thick; out.push({x: cx, y, w: ww, h: thick, r: items[i].r}); cx += ww; } y += thick; h -= thick; }
    }
    return out;
  }

  function build() {
    const w = hold.clientWidth;
    if (!w || Math.abs(w - W) < 8 && paint.length) return;      // same width as before: nothing to redo
    W = w;
    const H = Math.round(Math.min(760, Math.max(420, W * .55))), rows = RK.rows, total = rows.reduce((s_, r) => s_ + r.cap, 0);
    if (!(total > 0)) return;
    const unit = W * H / total, groups = new Map();
    for (const r of rows) { const k = r.sector || "Other"; if (!groups.has(k)) groups.set(k, []); groups.get(k).push(r); }
    const secs = [...groups.entries()].map(([name, rs]) => ({name, rs, cap: rs.reduce((s_, r) => s_ + r.cap, 0)})).filter(g => g.cap > 0).sort((a, b) => b.cap - a.cap);
    for (const g of secs) g.rs.sort((a, b) => b.cap - a.cap);
    const svg = s("svg", {viewBox: `0 0 ${W} ${H}`, class: "map", role: "img", "aria-label": "The market as one map: a tile's size is the company's market value and its colour its return"}), paint_ = [];
    for (const sc of treemap(secs.map(g => ({a: g.cap * unit, r: g})), 0, 0, W, H, [])) {
      const g = s("g", {});
      for (const td of treemap(sc.r.rs.map(r => ({a: r.cap * unit, r})), sc.x, sc.y, sc.w, sc.h, [])) {
        const a = s("a", {href: "company.html#" + encodeURIComponent(td.r.t), tabindex: "-1"}),
              v = s("rect", {x: r2(td.x), y: r2(td.y), width: r2(td.w), height: r2(td.h), fill: fill(td.r), stroke: "var(--card)", "stroke-width": 1});
        v._r = td.r;
        a.append(v), g.append(a), paint_.push({el: v, r: td.r});
        if (td.w >= 46 && td.h >= 18) {
          const mid = {x: r2(td.x + td.w / 2), y: r2(td.y + td.h / 2 + 4), "text-anchor": "middle", "pointer-events": "none"};
          g.append(s("text", {...mid, class: "v", style: "font-size:11px"}, td.r.t));
          if (td.w >= 78 && td.h >= 36) { const t = s("text", {...mid, y: r2(td.y + td.h / 2 + 19), style: "font-size:10.5px"}, sgn(td.r[KEY[span]])); g.append(t); paint_.push({el: t, r: td.r, txt: true}); }
        }
      }
      if (sc.w >= 64 && sc.h >= 26) g.append(s("text", {x: r2(sc.x + 6), y: r2(sc.y + 18), class: "v", style: "font-size:12.5px;font-weight:620;paint-order:stroke;stroke:var(--card);stroke-width:3px", "pointer-events": "none"}, sc.r.name));
      g.append(s("rect", {x: r2(sc.x), y: r2(sc.y), width: r2(sc.w), height: r2(sc.h), fill: "none", stroke: "var(--edge)", "stroke-width": 2, "pointer-events": "none"}));
      svg.append(g);
    }
    paint = paint_;
    // the pointer's tile says what it is, what it did today and what it is worth
    svg.addEventListener("pointermove", ev => { const r = ev.target._r; if (!r) return tipOff();
      tipAt(ev, `${r.t} · ${r.name || ""}`, [["Day", sgn(r.d1), col(r.d1)], ["Market value", usd(r.cap)], [SPAN[span], sgn(r[KEY[span]]), col(r[KEY[span]])]]); });
    svg.addEventListener("pointerleave", tipOff);
    hold.replaceChildren(svg);
  }

  const repaint = () => { for (const p of paint) p.txt ? p.el.textContent = sgn(p.r[KEY[span]]) : p.el.setAttribute("fill", fill(p.r)); };

  // the market's breadth: how much of it rose or fell on the latest day, and where the extremes sit (dashes until the file is there)
  function strip(m) {
    const n = v => has(v) ? v.toLocaleString("en-US") : "–";
    return h("div", {class: "box"}, h("h3", {}, "The market's breadth", m ? h("span", {class: "muted"}, ` — ${day(m.day)}${has(m.companies) ? `, ${n(m.companies)} companies traded` : ""}`) : null),
      h("p", {class: "muted small"}, "How wide the latest day's move was: how many companies rose or fell, reached a new 52-week high or low, and the share above their 50- and 200-day averages."),
      h("div", {class: "tiles"}, tile(m && has(m.advancers) ? n(m.advancers) : "–", "Advancers"), tile(m && has(m.decliners) ? n(m.decliners) : "–", "Decliners"),
        tile(m && has(m.highs) ? n(m.highs) : "–", "New 52-week highs"), tile(m && has(m.lows) ? n(m.lows) : "–", "New 52-week lows"),
        tile(m ? pct(m.above50) : "–", "Above their 50-day average"), tile(m ? pct(m.above200) : "–", "Above their 200-day average")));
  }

  function ready(rk, mk) {
    RK = {rows: rk.rows.map(r => Object.fromEntries(rk.cols.map((c, i) => [c, r[i]]))).filter(r => has(r.cap) && r.cap > 0)};
    if (!RK.rows.length) return $("page").replaceChildren(h("h1", {}, "Market map"), h("p", {class: "muted"}, "No companies on file yet."));
    const seg = h("div", {class: "seg", style: "margin-left:auto"}, Object.entries(SPAN).map(([z, n]) => h("button", {type: "button", "aria-pressed": String(z === span), onclick: ev => { span = z; seg.querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", String(b === ev.currentTarget))); tipOff(); repaint(); }}, n)));
    hold = h("div", {});
    $("page").replaceChildren(h("h1", {}, "Market map"),
      h("p", {class: "muted"}, "Tile size is market value and colour is the return over the period picked beside the map: greener is up, redder is down, grey is no figure. Click a tile for the company's research sheet."),
      strip(mk),
      h("div", {class: "box"}, h("div", {class: "row"}, h("h3", {style: "margin:0"}, "Every company, by sector"), seg), hold));
    build();
    addEventListener("resize", () => { clearTimeout(wait); wait = setTimeout(build, 120); });
  }

  const load = u => fetch(u).then(r => { if (!r.ok) throw new Error(r.status); return r.json(); });
  Promise.all([load("stock-data/ranks.json"), load("stock-data/market.json").catch(() => null)]).then(([rk, mk]) => ready(rk, mk))
    .catch(() => $("page").replaceChildren(h("h1", {}, "Market map"), h("p", {class: "muted"}, "Couldn't load the companies. Reload the page to try again.")));
  if (typeof module !== "undefined") module.exports = {SPAN, KEY, LIMIT, worst, treemap};       // the layout's sums, for tests
})();
