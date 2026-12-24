// The Gamma squeeze page (gamma.html): listed call/put gamma and open interest across US stocks, with the float and short
// interest. Reads stock-data/gamma.json (scripts/build_gamma.py): Black-Scholes gamma from real Yahoo option strikes, open
// interest and implied volatility (expiries up to 60 days), plus FINRA short interest and Yahoo float shares.
"use strict";
const GAMMA = (() => {
  const S = {n: 25, sort: "gammaScore"};
  const LONG_RGB = "236,72,153", SHORT_RGB = "20,184,166";
  const LONG_COL = "rgb(236,72,153)", SHORT_COL = "rgb(20,184,166)";
  let D = null, picked = null;
  const fmtCell = v => !has(v) || v <= 0 ? "–" : usd(v);
  const px = v => has(v) ? "$" + num(v, v < 1 ? 4 : 2) : "–";
  const short = s => s && s.length > 24 ? s.slice(0, 23) + "…" : (s || "");
  const pretty = s => { const m = /^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})Z$/.exec(s || ""); return m ? `${+m[3]} ${MON[+m[2] - 1]} ${m[1]}, ${m[4]}:${m[5]} UTC` : (s || "–"); };
  const scoreClass = s => !has(s) ? "cool" : s >= 70 ? "hot" : s >= 45 ? "warm" : "cool";
  const pctSh = v => pct(v, v < .01 ? 2 : 1);

  function scoreColor(s) {
    return scoreClass(s) === "hot" ? "var(--hm-long)" : scoreClass(s) === "warm" ? "var(--amber)" : "var(--s1)";
  }

  function plot(rows) {
    const pts = rows.filter(r => r.floatShares > 0 && has(r.shortPctFloat) && has(r.callOiNearPctFloat));
    if (pts.length < 2) return null;
    const small = innerWidth < 620, W = small ? 340 : 740, H = small ? 270 : 290, L = 54, R = 14, T = 16, B = 38;
    const xs = pts.map(r => r.shortPctFloat), ys = pts.map(r => r.callOiNearPctFloat);
    const xMax = Math.max(...xs, .01) * 1.12, yMax = Math.max(...ys, .01) * 1.15;
    const maxG = Math.max(...pts.map(r => r.callGamma || 0), 1);
    const X = v => L + (W - L - R) * v / (xMax || 1), Y = v => T + (H - T - B) * (1 - v / (yMax || 1));
    const svg = s("svg", {viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Gamma squeeze map: short % of float against near-spot call open interest as a share of float, bubble size call gamma"});
    for (const v of ticks(0, yMax, 4)) if (v >= 0 && v <= yMax) svg.append(s("line", {x1: L, x2: W - R, y1: Y(v), y2: Y(v), stroke: "var(--line)"}), s("text", {x: L - 7, y: Y(v) + 4, "text-anchor": "end"}, pct(v, 1)));
    for (const v of ticks(0, xMax, 4)) if (v >= 0 && v <= xMax) svg.append(s("text", {x: X(v), y: H - 20, "text-anchor": "middle"}, pct(v, 1)));
    svg.append(s("text", {x: (L + W - R) / 2, y: H - 4, "text-anchor": "middle"}, "Short % of float →"));
    const xmid = (T + H - B) / 2;
    svg.append(s("text", {x: 13, y: xmid, "text-anchor": "middle", transform: `rotate(-90 13 ${xmid})`}, "Call OI near spot, % of float ↑"));
    const top = rows.slice().sort((a, b) => (b.gammaScore || 0) - (a.gammaScore || 0)).slice(0, 5).map(r => r.t);
    for (const r of pts) {
      const rad = 3 + Math.sqrt((r.callGamma || 0) / maxG) * 13;
      const col = scoreColor(r.gammaScore);
      const c = s("circle", {cx: X(r.shortPctFloat), cy: Y(r.callOiNearPctFloat), r: rad.toFixed(1), fill: col, "fill-opacity": .34, stroke: col, "stroke-width": 1.6, style: "cursor:pointer"});
      const tip = ev => tipAt(ev, `${r.t} · ${r.name}`, [["Gamma score", has(r.gammaScore) ? String(Math.round(r.gammaScore)) : "–", col],
        ["Short % of float", pctSh(r.shortPctFloat)], ["Call OI near spot", pctSh(r.callOiNearPctFloat) + " of float"],
        ["Call gamma", usd(r.callGamma) + " per 1%"], ["Days to cover", has(r.shortCover) ? num(r.shortCover, 1) : "–"]]);
      c.addEventListener("pointermove", tip); c.addEventListener("pointerleave", tipOff);
      svg.append(c);
      if (top.includes(r.t)) svg.append(s("text", {x: X(r.shortPctFloat), y: Y(r.callOiNearPctFloat) - rad - 4, "text-anchor": "middle", style: "font-size:11px;font-weight:650;fill:var(--fg);paint-order:stroke;stroke:var(--card);stroke-width:4px;pointer-events:none"}, r.t));
    }
    return h("div", {class: "hm-sq-plot"}, svg);
  }

  function strikeChart(row) {
    if (!row || !row.strikes || !row.strikes.length) return h("p", {class: "muted small"}, "No gamma by strike stored for this stock.");
    const spot = row.spot;
    const near = row.strikes.filter(x => x[0] >= spot * .85 && x[0] <= spot * 1.15);
    const rows = (near.length >= 4 ? near : row.strikes).slice(0, 40);
    const x = rows.map(r => "$" + num(r[0], 2)), calls = rows.map(r => r[1]), puts = rows.map(r => -r[2]);
    return chart({x, series: [{name: "Call gamma", v: calls, col: S1}, {name: "Put gamma", v: puts, col: S2}], kind: "col", zero: true,
      fmt: v => usd(Math.abs(v)), tip: v => (v < 0 ? "−" : "") + usd(Math.abs(v)), w: 1050, h: 240,
      name: `Gamma by strike for ${row.t}: calls above zero, puts below`});
  }

  function draw() {
    if (!D) return;
    const all = D.rows || [];
    if (!all.length) { $("page").replaceChildren(h("h1", {}, "Gamma squeeze"), h("p", {}, "No gamma data built yet. It needs the Yahoo option chains and Yahoo float fetch.")); return; }
    const sorts = [["gammaScore", "Gamma score"], ["callGamma", "Call gamma"], ["callOiNearPctFloat", "Near call OI"], ["shortPctFloat", "Short % float"], ["alpha", "A–Z"]];
    const sortRow = r => S.sort === "alpha" ? r.t : (r[S.sort] ?? -Infinity);
    const sorted = all.slice().sort((a, b) => S.sort === "alpha" ? a.t.localeCompare(b.t) : (has(b[S.sort]) - has(a[S.sort])) || sortRow(b) - sortRow(a) || a.t.localeCompare(b.t));
    const shown = sorted.slice(0, S.n);
    const maxCell = Math.max(1, ...shown.map(r => r.gammaScore || 0));
    const top = all.slice().sort((a, b) => (b.gammaScore || 0) - (a.gammaScore || 0));
    const totalCallGamma = all.reduce((s, r) => s + (r.callGamma || 0), 0);
    const biggestWall = all.slice().sort((a, b) => (b.callGamma || 0) - (a.callGamma || 0))[0];
    const sel = picked && all.some(r => r.t === picked) ? picked : (top[0] && top[0].t);
    const rowSel = all.find(r => r.t === sel) || top[0];
    const cols = [
      {k: "gammaScore", n: "Gamma score", v: r => r.gammaScore, f: v => has(v) ? String(Math.round(v)) : "–"},
      {k: "callGamma", n: "Call gamma / 1%", v: r => r.callGamma, f: v => fmtCell(v)},
      {k: "callOiNearPctFloat", n: "Call OI near spot", v: r => r.callOiNearPctFloat, f: v => pctSh(v)},
      {k: "callPutRatio", n: "Call / put OI", v: r => r.callPutRatio, f: v => has(v) ? num(v, 2) : "–"},
      {k: "callWall", n: "Call wall", v: r => r.callWall, f: v => has(v) ? "$" + num(v, 2) : "–"},
      {k: "putWall", n: "Put wall", v: r => r.putWall, f: v => has(v) ? "$" + num(v, 2) : "–"},
      {k: "shortPctFloat", n: "Short % of float", v: r => r.shortPctFloat, f: v => has(v) ? pctSh(v) : "–"},
      {k: "shortCover", n: "Days to cover", v: r => r.shortCover, f: v => has(v) ? num(v, 1) : "–"},
      {k: "floatShares", n: "Float available", v: r => r.floatShares, f: v => big(v)},
    ];
    const seg = (items, pick, current) => h("div", {class: "seg"}, items.map(([v, n]) => h("button", {type: "button", "aria-pressed": String(v === current), onclick: () => { pick(v); draw(); }}, n)));
    const controls = h("div", {class: "ctl hm-ctl"}, seg([["gammaScore", "Gamma score"], ["callGamma", "Call gamma"], ["callOiNearPctFloat", "Near call OI"], ["shortPctFloat", "Short % float"], ["alpha", "A–Z"]], v => { S.sort = v; }, S.sort),
      seg([[15, "Top 15"], [25, "Top 25"], [40, "Top 40"]], v => { S.n = v; }, S.n));
    const p = plot(all);
    const leaders = top.slice(0, 5);
    const mapBox = p && box("Gamma squeeze map", "Up and right is more squeeze-prone; bubble size is call gamma, colour is the gamma score.", p);
    const leaderBox = box("Top gamma setups", "Highest gamma scores: call gamma and near-spot call OI against the float, plus short interest.", h("div", {class: "hm-leaders"}, leaders.map((r, i) => h("a", {class: "hm-leader", href: `company.html#${encodeURIComponent(r.t)}`, title: r.name},
      h("span", {class: "hm-rank"}, String(i + 1)),
      h("div", {class: "hm-leader-main"}, h("b", {}, r.t), h("span", {class: "muted small"}, " " + short(r.name)),
        h("div", {class: "hm-leader-meta"}, `${usd(r.callGamma)} gamma · ${pctSh(r.callOiNearPctFloat || 0)} call OI/float · ${has(r.shortPctFloat) ? pctSh(r.shortPctFloat) : "–"} short`)),
      h("span", {class: "hm-score-badge " + scoreClass(r.gammaScore)}, has(r.gammaScore) ? String(Math.round(r.gammaScore)) : "–")))));
    const cell = (r, c) => {
      const v = c.v(r);
      if (c.k === "gammaScore") return h("td", {}, h("div", {class: "hm-scorebar"}, h("span", {class: "hm-track"}, h("i", {style: `width:${has(v) ? Math.max(2, v) : 0}%;background:${scoreColor(v)}`})), h("b", {}, c.f(v))));
      if (c.k === "shortPctFloat") return h("td", {class: "hm-short"}, c.f(v));
      return h("td", {}, c.f(v));
    };
    const head = [h("th", {class: "l"}, "Company"),
      ...cols.map(c => h("th", {"aria-sort": S.sort === c.k ? "descending" : null},
        h("button", {type: "button", onclick: () => { S.sort = S.sort === c.k ? "gammaScore" : c.k; draw(); }}, c.n + (S.sort === c.k ? " ↓" : ""))))];
    const body = shown.map(r => h("tr", {class: top.slice(0, 3).some(x => x.t === r.t) ? "hm-top" : null},
      h("td", {class: "l hm-name", title: r.name}, h("a", {href: `company.html#${encodeURIComponent(r.t)}`}, r.t), h("span", {class: "muted small hm-co"}, " " + short(r.name))),
      ...cols.map(c => cell(r, c))));
    const select = h("select", {"aria-label": "Choose a stock for gamma by strike", onchange: ev => { picked = ev.target.value; draw(); }},
      all.slice().sort((a, b) => a.t.localeCompare(b.t)).map(r => { const o = h("option", {value: r.t}, `${r.t} · ${r.name}`); if (r.t === sel) o.selected = true; return o; }));
    const tint = h("section", {class: "hm-section hm-squeeze"},
      h("h2", {}, `${rowSel.t} gamma by strike`),
      h("div", {class: "ctl hm-ctl"}, h("label", {}, "Stock", select)),
      h("p", {class: "muted small"}, `Expiries up to ${D.maxDays || 60} days. Spot ${px(rowSel.spot)}; call wall ${rowSel.callWall != null ? "$" + num(rowSel.callWall, 2) : "–"}, put wall ${rowSel.putWall != null ? "$" + num(rowSel.putWall, 2) : "–"}. Call gamma above the line, put gamma below, dollars needed to hedge a 1% move.`),
      box("Gamma by strike", "Call gamma above the line, put gamma below; bars show dollars of stock to hedge per 1% move.", strikeChart(rowSel)));
    const parts = [
      h("div", {class: "hm-head"},
        h("p", {class: "hm-kicker"}, "Cascade map · listed options · US stocks"),
        h("h1", {}, "Gamma squeeze"),
        h("p", {class: "muted hm-intro"}, `Where listed call open interest and gamma sit against the float and short interest. Gamma is worked out from real option open interest and implied volatility on ${D.at ? pretty(D.at) : "the latest fetch"}, expiries up to ${D.maxDays || 60} days; calls and puts are shown separately. A model of hedging pressure, not dealer positions.`)),
      h("div", {class: "tiles hm-tiles"},
        tile(usd(totalCallGamma), `call gamma $ per 1% move across ${all.length} stocks`),
        top[0] && tile(`${Math.round(top[0].gammaScore)} · ${top[0].t}`, "highest gamma squeeze score"),
        biggestWall && tile(`${biggestWall.t} $${num(biggestWall.callWall, 2)}`, "largest call wall by call gamma")),
      controls,
      h("div", {class: "hm-meta muted small"}, h("span", {}, `Options fetched ${pretty(D.at)} · expiries to ${D.maxExpiry ? day(D.maxExpiry) : "–"}`), h("span", {}, "Gamma from real OI and IV · FINRA short interest · Yahoo float")),
      h("div", {class: "hm-sq-top"}, mapBox, leaderBox),
      h("div", {class: "box"}, h("div", {class: "scroll"}, h("table", {class: "hm-table hm-sq-table"},
        h("thead", {}, h("tr", {}, head)), h("tbody", {}, body)))),
      tint,
      how("Gamma is Black-Scholes gamma per share, phi(d1) / (S sigma sqrt(T)), with T to each expiry (expiries up to 60 days), sigma each contract's implied volatility from the chain and r = 4%. For each contract it is multiplied by open interest x 100 shares x S^2 x 0.01, the dollars of stock a delta hedger buys or sells when the stock moves 1%. Calls add, puts subtract for the net figure; call and put gamma are both shown separately because the data cannot see who is long or short. The call wall and put wall are the strikes with the largest gamma.",
        "Gamma squeeze score 0-100 is a percentile blend among scored stocks: 35% call gamma dollars per 1% move as a share of float value, 30% call open interest near spot (strikes within 10% of spot) x 100 divided by float shares, 20% FINRA short interest as a share of float, 15% days to cover. Missing short interest scores zero on those two factors. It is a screen, not a prediction; gamma changes every day as open interest and implied volatility move.")];
    $("page").replaceChildren(...parts);
    document.title = "Gamma squeeze · " + APP;
  }

  fetch("stock-data/gamma.json").then(r => { if (!r.ok) throw new Error(r.status); return r.json(); })
    .then(d => { D = d; draw(); })
    .catch(() => $("page").replaceChildren(h("h1", {}, "Gamma squeeze"), h("p", {}, "No gamma data built yet. It needs the Yahoo option chains and Yahoo float fetch.")));
  return {draw};
})();
