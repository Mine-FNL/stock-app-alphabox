// The Liquidation heatmap page (heatmap.html): how much gets forced out across stocks if price moves ±2/5/10/20% from spot.
// Reads stock-data/heatmap.json (scripts/build_heatmap.py). Two real datasets:
//   crypto  stock perpetuals on Hyperliquid xyz and OKX: real open interest, funding, max leverage, and OKX's reported liquidations
//   tradfi  US listed options: real open interest by strike (Yahoo chains), plus FINRA short interest (from each company's data)
// Estimated crypto liquidation notional uses mmflow's cascade map method; tradfi shows real listed-options open interest, because
// US brokers do not publish per-stock margin balances.
"use strict";
const HEATMAP = (() => {
  const LONG_RGB = "236,72,153", SHORT_RGB = "20,184,166";
  const LONG_COL = "rgb(236,72,153)", SHORT_COL = "rgb(20,184,166)";
  const S = {mode: "tradfi", venue: "all", n: 25, sort: "size"};
  const SQ = {sort: "squeezeScore", down: true, all: false};
  let D = null;
  const venueIds = () => (D.crypto.venues || []).map(v => v.id);
  const venueName = id => { const v = (D.crypto.venues || []).find(x => x.id === id); return v ? v.name : id; };
  const fmtCell = v => !has(v) || v <= 0 ? "–" : usd(v);
  const pretty = s => { const m = /^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})Z$/.exec(s || ""); return m ? `${+m[3]} ${MON[+m[2] - 1]} ${m[1]}, ${m[4]}:${m[5]} UTC` : (s || "–"); };
  const px = v => has(v) ? "$" + num(v, v < 1 ? 4 : 2) : "–";
  const short = s => s && s.length > 24 ? s.slice(0, 23) + "…" : (s || "");

  function cryptoAgg(venue) {
    const want = venue === "all" ? venueIds() : [venue];
    return D.crypto.rows.map(r => {
      const parts = want.map(v => [v, r.v[v]]).filter(([, x]) => x);
      if (!parts.length) return null;
      const oiUsd = parts.reduce((s, [, x]) => s + x.oiUsd, 0);
      if (!(oiUsd > 0)) return null;
      const buckets = D.moves.map((_, i) => parts.reduce((s, [, x]) => s + (x.buckets[i] || 0), 0));
      const mark = parts.reduce((s, [, x]) => s + x.mark * x.oiUsd, 0) / oiUsd;
      const longShare = parts.reduce((s, [, x]) => s + x.longShare * x.oiUsd, 0) / oiUsd;
      const liq = parts.reduce((a, [, x]) => { const q = x.liq24h; if (q) { a.long += q.long; a.short += q.short; a.n += q.n; } return a; }, {long: 0, short: 0, n: 0});
      return {t: r.t, name: r.name, mark, oiUsd, longShare, buckets, liq, parts};
    }).filter(Boolean);
  }

  function ordered(rows, sizeKey) {
    const out = rows.slice();
    if (S.sort === "alpha") out.sort((a, b) => a.t.localeCompare(b.t));
    else out.sort((a, b) => (b[sizeKey] || 0) - (a[sizeKey] || 0) || a.t.localeCompare(b.t));
    return out;
  }

  function cellStyle(v, maxCell, side) {
    if (!(v > 0) || !(maxCell > 0)) return "";
    const i = Math.pow(Math.min(v / maxCell, 1), .72);
    const rgb = side === "long" ? LONG_RGB : SHORT_RGB;
    return `background:rgba(${rgb},${(.08 + i * .76).toFixed(3)})`;
  }

  function tiles() {
    const cRows = cryptoAgg("all");
    const liq = D.crypto.rows.map(r => r.v.okx && r.v.okx.liq24h).filter(Boolean);
    const longUsd = liq.reduce((s, x) => s + (x.long || 0), 0), shortUsdLiq = liq.reduce((s, x) => s + (x.short || 0), 0);
    const cryptoOi = cRows.reduce((s, r) => s + r.oiUsd, 0);
    const tRows = D.tradfi.rows || [];
    const optOi = tRows.reduce((s, r) => s + (r.optOi || 0), 0);
    const shortUsd = tRows.reduce((s, r) => s + (r.shortUsd || 0), 0);
    const out = [
      tile(usd(optOi), `listed options open interest near the price, ${tRows.length} US stocks`),
      tile(usd(shortUsd), `short interest across those stocks, latest FINRA report`),
      tile(usd(cryptoOi), `crypto perpetual open interest, ${cRows.length} stocks across ${venueIds().length} venues`),
    ];
    if (longUsd + shortUsdLiq > 0) out.push(tile(usd(longUsd + shortUsdLiq), `reported forced closes last 24h · ${usd(longUsd)} longs, ${usd(shortUsdLiq)} shorts`));
    return h("div", {class: "tiles hm-tiles"}, out);
  }

  function controls() {
    const seg = (items, pick, current) => h("div", {class: "seg"}, items.map(([v, n]) => h("button", {type: "button", "aria-pressed": String(v === current), onclick: () => { pick(v); draw(); }}, n)));
    const modes = [["tradfi", "Tradfi venues"], ["crypto", "Crypto venues"]];
    const out = h("div", {class: "ctl hm-ctl"}, seg(modes, v => { S.mode = v; }, S.mode));
    if (S.mode === "crypto") {
      const venues = [["all", "All venues"], ...(D.crypto.venues || []).slice().sort((a, b) => a.name.localeCompare(b.name)).map(v => [v.id, v.name])];
      out.append(seg(venues, v => { S.venue = v; }, S.venue));
    }
    out.append(seg([[15, "Top 15"], [25, "Top 25"], [40, "Top 40"]], v => { S.n = v; }, S.n));
    out.append(seg([["size", S.mode === "tradfi" ? "By options OI" : "By open interest"], ["alpha", "A–Z"]], v => { S.sort = v; }, S.sort));
    return out;
  }

  function table(crypto) {
    const rows = crypto ? ordered(cryptoAgg(S.venue), "oiUsd") : ordered(D.tradfi.rows || [], "optOi");
    const shown = rows.slice(0, S.n);
    if (!shown.length) return h("p", {class: "muted"}, crypto ? "No crypto perpetual markets matched the companies on the site." : "No listed option chains stored yet.");
    const maxCell = Math.max(1, ...shown.flatMap(r => r.buckets.filter(has)));
    const moves = D.moves;
    const head = [h("th", {class: "l"}, "Company"),
      ...(crypto ? ["OI $"] : ["Options OI", "Short interest"]).map(x => h("th", {}, x)),
      ...moves.map(m => h("th", {class: m.m < 0 ? "hm-long hm-move" : "hm-short hm-move"}, `${m.m < 0 ? "↓" : "↑"} ${m.label}`))];
    const body = shown.map(r => {
      const cells = moves.map((m, i) => {
        const v = r.buckets[i], side = m.m < 0 ? "long" : "short";
        const style = cellStyle(v, maxCell, side);
        const tip = ev => {
          const name = `${r.t} · ${m.label}`;
          if (crypto) {
            const detail = r.parts.map(([vn, x]) => [`${venueName(vn)}, at ${m.label} (OI ${usd(x.oiUsd)})`, fmtCell(x.buckets[i])]);
            tipAt(ev, name, [[m.m < 0 ? "Longs liquidated (est.)" : "Shorts liquidated (est.)", fmtCell(v), side === "long" ? LONG_COL : SHORT_COL],
              ["Open interest", usd(r.oiUsd)], ["Mark", px(r.mark)], ["Long / short", `${pct(r.longShare, 0)} / ${pct(1 - r.longShare, 0)}`], ...detail]);
          } else {
            tipAt(ev, name, [[m.m < 0 ? "Puts at strikes reached" : "Calls at strikes reached", fmtCell(v), side === "long" ? LONG_COL : SHORT_COL],
              ["Spot", px(r.spot)], ["Options open interest", usd(r.optOi)],
              ["Short interest", r.shortUsd != null ? `${usd(r.shortUsd)}${r.shortPct != null ? " · " + pct(r.shortPct, 1) + " of shares" : ""}` : "–"]]);
          }
        };
        return h("td", {class: "hm-cell" + (v > 0 ? " has" : " empty"), style: style || null, onpointermove: tip, onpointerleave: tipOff}, fmtCell(v));
      });
      return h("tr", {},
        h("td", {class: "l hm-name", title: r.name}, h("a", {href: `company.html#${encodeURIComponent(r.t)}`}, r.t), h("span", {class: "muted small hm-co"}, " " + short(r.name))),
        ...(crypto ? [h("td", {}, usd(r.oiUsd))] : [h("td", {}, usd(r.optOi)), h("td", {}, r.shortUsd != null ? usd(r.shortUsd) : "–")]),
        ...cells);
    });
    return h("div", {class: "scroll hm-scroll"}, h("table", {class: "hm-table"},
      h("thead", {}, h("tr", {}, head)), h("tbody", {}, body)));
  }

  const scoreClass = s => !has(s) ? "cool" : s >= 70 ? "hot" : s >= 45 ? "warm" : "cool";

  function squeezePlot(rows) {
    const pts = rows.filter(r => r.floatShares > 0 && has(r.shortPctFloat) && has(r.shortUsd));
    if (pts.length < 2) return null;
    const small = innerWidth < 620, W = small ? 340 : 740, H = small ? 270 : 290, L = 54, R = 14, T = 16, B = 38;
    const lx = v => Math.log10(Math.max(1, v));
    const xs = pts.map(r => lx(r.floatShares)), ys = pts.map(r => r.shortPctFloat);
    const x0 = Math.floor(Math.min(...xs)), x1 = Math.ceil(Math.max(...xs));
    const yMax = Math.max(...ys, .01) * 1.12, maxUsd = Math.max(...pts.map(r => r.shortUsd || 0), 1);
    const X = v => L + (W - L - R) * (lx(v) - x0) / ((x1 - x0) || 1);
    const Y = v => T + (H - T - B) * (1 - v / (yMax || 1));
    const svg = s("svg", {viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Short squeeze map: float available against short % of float, bubble size short interest"});
    for (const v of ticks(0, yMax, 4)) if (v >= 0 && v <= yMax) svg.append(s("line", {x1: L, x2: W - R, y1: Y(v), y2: Y(v), stroke: "var(--line)"}), s("text", {x: L - 7, y: Y(v) + 4, "text-anchor": "end"}, pct(v, 1)));
    for (let e = x0; e <= x1; e++) { const v = 10 ** e; if (v < 1) continue; svg.append(s("text", {x: X(v), y: H - 20, "text-anchor": "middle"}, big(v))); }
    svg.append(s("text", {x: (L + W - R) / 2, y: H - 4, "text-anchor": "middle"}, "Float available (shares, log scale) →"));
    const ymid = (T + H - B) / 2;
    svg.append(s("text", {x: 13, y: ymid, "text-anchor": "middle", transform: `rotate(-90 13 ${ymid})`}, "Short % of float ↑"));
    const top = rows.slice().sort((a, b) => (b.squeezeScore || 0) - (a.squeezeScore || 0)).slice(0, 5).map(r => r.t);
    const circles = [];
    for (const r of pts) {
      const rad = 3 + Math.sqrt((r.shortUsd || 0) / maxUsd) * 13;
      const col = scoreClass(r.squeezeScore) === "hot" ? "var(--hm-long)" : scoreClass(r.squeezeScore) === "warm" ? "var(--amber)" : "var(--s1)";
      const c = s("circle", {cx: X(r.floatShares), cy: Y(r.shortPctFloat), r: rad.toFixed(1), fill: col, "fill-opacity": .34, stroke: col, "stroke-width": 1.6, style: "cursor:pointer"});
      const tip = ev => tipAt(ev, `${r.t} · ${r.name}`, [["Squeeze score", has(r.squeezeScore) ? String(Math.round(r.squeezeScore)) : "–", col],
        ["Short % of float", pct(r.shortPctFloat, r.shortPctFloat < .01 ? 2 : 1)], ["Days to cover", has(r.shortCover) ? num(r.shortCover, 1) : "–"],
        ["Float available", `${big(r.floatShares)} shares`, "var(--muted)"], ["Float value", usd(r.floatUsd)], ["Short interest", usd(r.shortUsd)]]);
      c.addEventListener("pointermove", tip); c.addEventListener("pointerleave", tipOff);
      svg.append(c);
      if (top.includes(r.t)) svg.append(s("text", {x: X(r.floatShares), y: Y(r.shortPctFloat) - rad - 4, "text-anchor": "middle", style: "font-size:11px;font-weight:650;fill:var(--fg);paint-order:stroke;stroke:var(--card);stroke-width:4px;pointer-events:none"}, r.t));
    }
    return h("div", {class: "hm-sq-plot"}, svg);
  }

  function squeezeSection() {
    const rows = (D.tradfi.rows || []).filter(r => (r.shortShares || 0) > 0 && (r.floatShares || 0) > 0 && has(r.shortPctFloat));
    if (!rows.length) return null;
    const cols = [
      {k: "squeezeScore", n: "Squeeze chance", v: r => r.squeezeScore, f: v => has(v) ? String(Math.round(v)) : "–"},
      {k: "shortPctFloat", n: "Short % of float", v: r => r.shortPctFloat, f: v => pct(v, v < .01 ? 2 : 1)},
      {k: "shortChg", n: "Short change", v: r => r.shortChg, f: v => has(v) ? sgn(v, 1) : "–"},
      {k: "shortCover", n: "Days to cover", v: r => r.shortCover, f: v => has(v) ? num(v, 1) : "–"},
      {k: "floatShares", n: "Float available", v: r => r.floatShares, f: v => big(v)},
      {k: "floatUsd", n: "Float value", v: r => r.floatUsd, f: v => usd(v)},
      {k: "shortShares", n: "Short (shares)", v: r => r.shortShares, f: v => big(v)},
      {k: "shortUsd", n: "Short interest", v: r => r.shortUsd, f: v => usd(v)},
    ];
    const by = cols.find(c => c.k === SQ.sort) || cols[0];
    const sorted = rows.slice().sort((a, b) => {
      const x = by.v(a), y = by.v(b);
      if (!has(x)) return 1;
      if (!has(y)) return -1;
      return (SQ.down ? -1 : 1) * (x - y) || a.t.localeCompare(b.t);
    });
    const leaders = rows.slice().sort((a, b) => (b.squeezeScore || 0) - (a.squeezeScore || 0)).slice(0, 5);
    const plot = squeezePlot(rows);
    const order = new Map(rows.slice().sort((a, b) => (b.squeezeScore || 0) - (a.squeezeScore || 0)).map((r, i) => [r.t, i]));
    const topRow = h("div", {class: "hm-sq-top"},
      plot && box("Squeeze map", "Up and left is more squeeze-prone; bubble size is short interest, colour is the squeeze score.", plot),
      box("Top squeeze setups", "Highest setup scores: short % of float, days to cover and smaller float.", h("div", {class: "hm-leaders"}, leaders.map((r, i) => h("a", {class: "hm-leader", href: `company.html#${encodeURIComponent(r.t)}`, title: r.name},
        h("span", {class: "hm-rank"}, String(i + 1)),
        h("div", {class: "hm-leader-main"}, h("b", {}, r.t), h("span", {class: "muted small"}, " " + short(r.name)),
          h("div", {class: "hm-leader-meta"}, `${pct(r.shortPctFloat, r.shortPctFloat < .01 ? 2 : 1)} of float · ${has(r.shortCover) ? num(r.shortCover, 1) : "–"} days · float ${big(r.floatShares)}`)),
        h("span", {class: "hm-score-badge " + scoreClass(r.squeezeScore)}, has(r.squeezeScore) ? String(Math.round(r.squeezeScore)) : "–"))))));
    const shown = SQ.all ? sorted : sorted.slice(0, 25);
    const head = cols.map(c => h("th", {"aria-sort": c === by ? (SQ.down ? "descending" : "ascending") : null},
      h("button", {type: "button", onclick: () => { if (SQ.sort === c.k) SQ.down = !SQ.down; else { SQ.sort = c.k; SQ.down = true; } draw(); }}, c.n + (c === by ? (SQ.down ? " ↓" : " ↑") : ""))));
    const cell = (r, c) => {
      const v = c.v(r);
      if (c.k === "squeezeScore") return h("td", {}, h("div", {class: "hm-scorebar"}, h("span", {class: "hm-track"}, h("i", {style: `width:${has(v) ? Math.max(2, v) : 0}%;background:${scoreClass(v) === "hot" ? "var(--hm-long)" : scoreClass(v) === "warm" ? "var(--amber)" : "var(--s1)"}`})), h("b", {}, c.f(v))));
      if (c.k === "shortPctFloat") return h("td", {class: "hm-short"}, h("div", {class: "hm-pctbar"}, h("span", {class: "hm-track"}, h("i", {style: `width:${Math.min(100, Math.max(2, 100 * v / .15))}%`})), h("b", {}, c.f(v))));
      return h("td", {class: c.k === "shortUsd" ? "hm-short" : null}, c.f(v));
    };
    const body = shown.map(r => h("tr", {class: (order.get(r.t) ?? 99) < 3 ? "hm-top" : null},
      h("td", {class: "l hm-name", title: r.name}, h("a", {href: `company.html#${encodeURIComponent(r.t)}`}, r.t), h("span", {class: "muted small hm-co"}, " " + short(r.name))),
      ...cols.map(c => cell(r, c))));
    return h("section", {class: "hm-section hm-squeeze"},
      h("h2", {}, `Short squeeze watch: ${rows.length} stocks with reported short interest and a known float`),
      h("p", {class: "muted small"}, "Ranked by the squeeze chance score: 40% short interest as a share of float, 25% days to cover, 20% change in short interest since the last report, 15% smaller float. Float available is the shares available to trade (Yahoo); short interest, days to cover and the change are FINRA's latest report."),
      topRow,
      h("div", {class: "box"}, h("div", {class: "scroll"}, h("table", {class: "hm-table hm-sq-table"},
        h("thead", {}, h("tr", {}, head)), h("tbody", {}, body)))),
      sorted.length > 25 && h("p", {class: "more"}, h("button", {class: "btn", type: "button", onclick: () => { SQ.all = !SQ.all; draw(); }}, SQ.all ? "Show top 25" : `Show all ${sorted.length}`)));
  }

  function liqBox() {
    if (S.venue !== "all" && S.venue !== "okx") return h("section", {class: "hm-section"},
      h("h2", {}, "Reported forced closes in the last day"),
      h("p", {class: "muted small"}, `${venueName(S.venue)} does not publish a public liquidation-order feed; OKX is the venue here that does. Choose All venues or OKX to see the reported forced closes.`));
    const rows = D.crypto.rows.map(r => {
      const q = r.v.okx && r.v.okx.liq24h;
      return q && q.n > 0 ? {t: r.t, name: r.name, ...q} : null;
    }).filter(Boolean).sort((a, b) => (b.long + b.short) - (a.long + a.short));
    if (!rows.length) return null;
    const body = rows.slice(0, 25).map(r => [h("td", {class: "l"}, h("a", {href: `company.html#${encodeURIComponent(r.t)}`}, r.t), h("span", {class: "muted small hm-co"}, " " + short(r.name))),
      h("td", {class: "hm-long"}, usd(r.long)), h("td", {class: "hm-short"}, usd(r.short)), h("td", {}, String(r.n))]);
    const tbl = h("table", {class: "hm-table hm-liq-table"},
      h("thead", {}, h("tr", {}, [h("th", {class: "l"}, "Company"), h("th", {class: "hm-long"}, "Longs liquidated"), h("th", {class: "hm-short"}, "Shorts liquidated"), h("th", {}, "Forced closes")].map(x => x))),
      h("tbody", {}, body.map(r => h("tr", {}, r))));
    return h("section", {class: "hm-section"},
      h("h2", {}, "Reported forced closes in the last day"),
      h("p", {class: "muted small"}, "OKX is the crypto venue here that publishes a public liquidation-orders feed; the others do not. Real filled orders in the 24 hours before the fetch, for the 120 largest OKX stock perpetuals; OKX caps its public list at 100 orders per market, so a total can be a floor."),
      h("div", {class: "box"}, h("div", {class: "scroll", style: "max-height:330px;overflow-y:auto"}, tbl)));
  }

  function draw() {
    if (!D) return;
    if (S.mode === "crypto" && S.venue !== "all" && !venueIds().includes(S.venue)) S.venue = "all";
    if (S.mode === "crypto" && !venueIds().length) S.mode = "tradfi";
    const mode = S.mode === "crypto";
    const names = (D.crypto.venues || []).slice().sort((a, b) => a.name.localeCompare(b.name)).map(v => v.name);
    const title = mode ? "Crypto stock perpetuals: estimated liquidation notional at each move" : "Tradfi venues: real listed options open interest whose strike each move reaches";
    const desc = mode
      ? `Real open interest across ${names.join(", ")} stock perpetuals. Long/short split from the mark-index premium (or funding where no index); leverage mix 35/30/20/15 across 5×/10×/20×/50×, capped at each market's maximum leverage. Read each row: if the stock moves N%, about $X on that side gets forced out.`
      : "US brokers do not publish per-stock margin balances. Real positioning data: listed options open interest by strike (expiries up to 120 days) and FINRA short interest. Pink: stock value behind puts whose strike a fall reaches; teal: calls a rise reaches. Option open interest, not forced margin selling.";
    const legend = h("div", {class: "key hm-key"}, [["Longs liquidated on a fall (pink)", LONG_COL], ["Shorts liquidated on a rise (teal)", SHORT_COL]].map(([n, c]) => { const i = h("i"); i.style.background = c; return h("span", {}, i, n); }));
    const stamp = mode ? (D.at ? `Data fetched ${pretty(D.at)}` : "") : (D.tradfi.at ? `Options fetched ${pretty(D.tradfi.at)}${D.tradfi.maxExpiry ? " · expiries to " + day(D.tradfi.maxExpiry) : ""}${D.tradfi.shortAt ? " · short interest " + day(D.tradfi.shortAt) : ""}` : "");
    const parts = [
      h("div", {class: "hm-head"},
        h("p", {class: "hm-kicker"}, "Cascade map · US stocks first, crypto stock perpetuals second"),
        h("h1", {}, "Liquidation heatmap"),
        h("p", {class: "muted hm-intro"}, `How much gets forced out across stocks if the price moves ±2%, ±5%, ±10% or ±20% from its last price. Tradfi venues: real listed options open interest by strike and FINRA short interest. Crypto venues: real open interest and funding across stock perpetuals on ${names.join(", ") || "the crypto exchanges"}.`)),
      tiles(),
      controls(),
      h("div", {class: "hm-meta muted small"}, h("span", {}, stamp || " "), h("span", {class: "hm-venue-note"}, mode ? `Venue: ${S.venue === "all" ? `All venues (${venueIds().length})` : venueName(S.venue)}` : "Tradfi venues: listed options (real quotes) · FINRA short interest")),
      h("section", {class: "hm-section"},
        h("h2", {}, title), h("p", {class: "muted hm-desc"}, desc), legend,
        h("div", {class: "box hm-box"}, table(mode))),
    ];
    if (mode) { const b = liqBox(); if (b) parts.push(b); }
    else { const sq = squeezeSection(); if (sq) parts.push(sq); }
    parts.push(how(
      "Crypto stock perps: a position at leverage L is liquidated after a move of about 1/L against it. The table multiplies each venue's reported open interest by the long/short split, then by the share of leverage tiers at or above 1/|move| using mmflow.ai's cascade-map mix (5× 35%, 10× 30%, 20× 20%, 50× 15%), keeping only tiers up to the market's maximum leverage and renormalising. Different venues cap leverage differently (some offer 50× on a few names, most 10–20×), so a venue with 50× shows the ±2% columns while a 20× market does not. These are estimates from real OI, not observed positions.",
      "Tradfi listed options: each cell sums open interest × 100 × spot for puts with strikes between the lower target and spot (falls) or calls with strikes between spot and the upper target (rises), across the stored expiries from the Yahoo chains (expiries up to 120 days). Real open interest, real strikes, real spot; no margin assumptions. Short interest is FINRA's reported shares sold short times spot; float available is Yahoo's float shares, and short % of float is reported short shares divided by that float. The short squeeze chance score is a percentile blend among scored stocks: 40% short % of float, 25% days to cover, 20% change in short interest since the previous report, 15% smaller float; a score, not a probability. US stock margin balances are not published per stock, so no real margin-liquidation figure exists to show. Spot tokenized shares on crypto exchanges are unlevered and have no liquidations; only perpetuals do.",
      "Pink cells are long liquidations on a fall; teal cells are short liquidations on a rise. Darker means more notional against the biggest cell in the table; every cell prints its value and hovering gives the breakdown."));
    $("page").replaceChildren(...parts);
    document.title = "Liquidation heatmap · " + APP;
  }

  function start() {
    fetch("stock-data/heatmap.json").then(r => { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(d => {
        D = d;
        draw();
      })
      .catch(() => $("page").replaceChildren(h("h1", {}, "Liquidation heatmap"), h("p", {}, "No heatmap data built yet. It needs the stock perpetuals and listed option open interest fetch (make ingest-heatmap).")));
  }
  start();
  return {state: S, draw};
})();
