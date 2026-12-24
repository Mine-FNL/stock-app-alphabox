// The World page (scripts/build_world.py writes stock-data/world.json): US stock indexes, Treasury yields, the dollar and
// exchange rates, and commodities, each with its level, its change over the past day, week, month and year, and the past
// year of daily closes drawn as a small SVG sparkline (web/ui.js's s(), the way web/vol.js draws SVG). One file, no server.
"use strict";

// how each group's level is shown: decimals, a percent sign, a dollar sign
const FORM = {
  indices: {dp: 2},
  yields: {dp: 3, pct: true},
  fx: {dp: 4},
  commod: {dp: 2, usd: true},
};
// the four groups in their fixed order, each with its title and the one line above its table saying what it asks and how to read it
const GROUPS = [
  ["indices", "US stock indexes", "How are US shares doing? The line is the past year of daily closes; the level is the latest close, and each change is against the close one day, week, month or year before."],
  ["yields", "Treasury yields", "What are Treasuries paying? The level is the yield in percent a year, and the line is the past year of daily yields; the changes read the same way as the indexes."],
  ["fx", "The dollar and exchange rates", "What is the dollar worth? The index is against rich-world currencies and the rates are the dollars for each euro, yen and pound; the line is the past year of daily closes."],
  ["commod", "Commodities", "What are oil, gas and metals going for? The level is the latest close in dollars, at each market's usual unit, and the line is the past year of daily closes."],
];
const level = (r, v) => { const f = FORM[r.g] || FORM.indices; return (f.usd ? "$" : "") + (has(v) ? num(v, f.dp) : "–") + (f.pct && has(v) ? "%" : ""); };

// the sparkline: the row's aligned closes against the shared dates, a dot at the end, and the date and level on hover
function spark(row, dates) {
  const W = 128, HT = 30, PAD = 3, n = row.c.length, xy = [];
  for (let i = 0; i < n; i++) if (has(row.c[i])) xy.push([i, row.c[i]]);
  const col = (has(row.y1) ? row.y1 : row.d1) < 0 ? "var(--bad)" : "var(--good)";
  const svg = s("svg", {class: "spark", width: W, height: HT, viewBox: `0 0 ${W} ${HT}`, role: "img", "aria-label": `${row.n}: the past year of daily closes`});
  if (xy.length > 1) {
    let lo = Math.min(...xy.map(p => p[1])), hi = Math.max(...xy.map(p => p[1]));
    if (hi - lo < 1e-12) { hi += 1; lo -= 1; }        // a flat line still shows as a line
    const X = i => PAD + (W - 2 * PAD) * i / (n - 1), Y = v => PAD + (HT - 2 * PAD) * (hi - v) / (hi - lo);
    let d = "", pen = false;
    row.c.forEach((v, i) => { if (has(v)) { d += `${pen ? "L" : "M"}${X(i).toFixed(1)} ${Y(v).toFixed(1)}`; pen = true; } else pen = false; });
    svg.append(s("path", {d, fill: "none", stroke: col, "stroke-width": 1.5, "stroke-linejoin": "round", "stroke-linecap": "round"}));
    svg.append(s("circle", {cx: X(xy[xy.length - 1][0]).toFixed(1), cy: Y(xy[xy.length - 1][1]).toFixed(1), r: 2.2, fill: col}));
    svg.addEventListener("pointermove", ev => { const b = svg.getBoundingClientRect(), i = Math.max(0, Math.min(n - 1, Math.round((ev.clientX - b.left) * n / b.width))); if (has(row.c[i])) tipAt(ev, day(dates[i]), [[row.n, level(row, row.c[i])]]); });
    svg.addEventListener("pointerleave", tipOff);
  }
  return svg;
}

function groupBox(gid, title, caption, rows, dates) {
  const cols = ["1 day", "1 week", "1 month", "1 year"];
  return h("div", {class: "box"},
    h("h2", {}, title),
    h("div", {class: "muted small"}, caption),
    table(["Name", "Level", ...cols, "Past year"], rows.map(r =>
      h("tr", {}, h("td", {class: "l"}, h("b", {}, r.n)),
        h("td", {}, level(r, r.lv)),
        cols.map((_, i) => h("td", {class: tone(r[["d1", "w1", "m1", "y1"][i]])}, sgn(r[["d1", "w1", "m1", "y1"][i]], 1))),
        h("td", {}, spark(r, dates))))));
}

function draw(D) {
  tipOff();
  const rows = D.symbols || [], groups = [];
  for (const [gid, title, caption] of GROUPS) {
    const mine = rows.filter(r => r.g === gid);
    if (mine.length) groups.push(groupBox(gid, title, caption, mine, D.dates || []));
  }
  if (!groups.length) return empty();
  $("page").replaceChildren(
    h("h1", {}, "World"),
    h("p", {class: "muted"}, `US shares, Treasury yields, the dollar and commodities, as of ${D.as_of ? day(D.as_of) : "–"}. One line above each group says how to read it.`),
    ...groups,
    how("Levels are the latest close of each market as it trades, so indexes are points, yields are percent a year, exchange rates are dollars per unit and commodities are dollars per their usual unit. A change is worked out against the last close on or before the day, week, month or year before the latest one, so it is a price change: it does not add in a fund's dividends. A dash means there is no close to compare with."));
}

const empty = () => $("page").replaceChildren(h("h1", {}, "World"), h("p", {class: "note"}, "The world markets data hasn't been built yet, or couldn't be loaded. Reload the page to try again."));
fetch("stock-data/world.json").then(r => { if (!r.ok) throw new Error(r.status); return r.json(); }).then(draw).catch(empty);
