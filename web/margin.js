// The Margin liquidation levels part of the Price screen on a company's Research page: if the price hits a level, where a leveraged long
// or short is liquidated, and how often the stock has moved that far before. Worked out in the browser from the daily closes the price
// chart already loads (stock-data/ohlc/<ticker>.json), so it adds no file. No broker's positions are visible here: a liquidation level
// is what the rules give for today's close, standard maintenance margins, and a stated leverage.
// The sums are MARGIN.math, checked in tests/test_margin_math.py.
"use strict";
const MARGIN = (() => {
  const LEVERAGES = [1.5, 2, 3, 4], KEEP_LONG = .25, KEEP_SHORT = .30;

  // ---- the sums
  // side "long" or "short"; entry, upkeep (the maintenance margin, as a share of the position); leverage as the position over the equity
  function callPrice(side, entry, leverage, upkeep) {
    if (!(entry > 0) || !(leverage > 1) || !(upkeep >= 0 && upkeep < 1)) return {price: null, move: null, room: false};
    if (leverage * upkeep >= 1 - 1e-12) return {price: null, move: null, room: false};        // the equity at entry is already at the floor
    const ratio = side === "short" ? (1 + 1 / leverage) / (1 + upkeep) : (leverage - 1) / (leverage * (1 - upkeep));
    return {price: entry * ratio, move: ratio - 1, room: true};
  }
  // how far the price moves against the position at the call, as a positive share of the entry
  const toCall = (side, c) => !c || !c.room ? null : Math.abs(c.move);
  // distance from each running high (long, zero or negative) or low (short, zero or positive)
  function path(closes, side) {
    if (!closes.length) return [];
    let extreme = closes[0];
    return closes.map(v => {
      if (side === "short") { if (v < extreme) extreme = v; return v / extreme - 1; }
      if (v > extreme) extreme = v;
      return v / extreme - 1;
    });
  }
  // how many times the price moved `move` (positive share) against a position from a high (long) or low (short), and the worst such move
  // on record. Each run starts at a new high (low) and counts once when it first reaches the call.
  function episodes(closes, side, move) {
    if (!(move > 0) || !closes.length) return {count: 0, worst: null};
    let extreme = closes[0], hit = false, count = 0, worst = 0;
    for (const v of closes) {
      if (!(v > 0)) continue;
      if (side === "short") {
        if (v < extreme) { extreme = v; hit = false; }
        const r = v / extreme - 1; if (r > worst) worst = r;
        if (r >= move - 1e-12 && !hit) { count++; hit = true; }
      } else {
        if (v > extreme) { extreme = v; hit = false; }
        const d = 1 - v / extreme; if (d > worst) worst = d;
        if (d >= move - 1e-12 && !hit) { count++; hit = true; }
      }
    }
    return {count, worst};
  }
  const math = {callPrice, toCall, path, episodes, LEVERAGES};

  // ---- the screen (browser only)
  const bars = new Map();
  function decode(j) {
    let ms = Date.parse(j.d0 + "T00:00:00Z"); const date = [];
    for (const g of j.d) { ms += g * 864e5; date.push(new Date(ms).toISOString().slice(0, 10)); }
    return {date, c: j.c};
  }
  const load = t => bars.get(t) || bars.set(t, fetch(`stock-data/ohlc/${encodeURIComponent(t)}.json`).then(r => { if (!r.ok) throw new Error(r.status); return r.json(); }).then(decode).catch(e => { bars.delete(t); throw e; })).get(t);
  const px = v => has(v) ? "$" + num(v, v < 1 ? 4 : 2) : "–";
  const levName = L => (Number.isInteger(L) ? String(L) : L.toFixed(1)) + "×";
  const movePct = m => pct(m, m < .1 ? 1 : 0);

  function levels(closes, entry, side, upkeep) {
    const rows = LEVERAGES.map(L => {
      const c = callPrice(side, entry, L, upkeep), move = toCall(side, c);
      return {L, c, move, count: move != null ? episodes(closes, side, move).count : null};
    });
    rows.sort((a, b) => a.c.room === b.c.room ? (a.move ?? Infinity) - (b.move ?? Infinity) : a.c.room ? -1 : 1);
    return rows;
  }
  function historyLine(count, side, year) {
    const fall = side === "long", part = fall ? "fallen" : "risen", past = fall ? "Fell" : "Rose", ext = fall ? "high" : "low";
    return count === 0 ? `Has not ${part} this far from a ${ext} since ${year}`
      : `${past} this far from a ${ext} ${count === 1 ? "once" : `${count} times`} since ${year}`;
  }

  function draw(C, D) {
    const entry = C.close, dates = D.date, closes = D.c, since = dates[0];
    if (!(entry > 0) || closes.length < 2) return [h("h2", {}, "Liquidation levels"), h("p", {class: "muted"}, "Too little price history to work this out.")];
    const long = levels(closes, entry, "long", KEEP_LONG), short = levels(closes, entry, "short", KEEP_SHORT);
    const maxMove = Math.max(...long.concat(short).map(r => r.move ?? 0));
    const nextLong = long.find(r => r.c.room), nextShort = short.find(r => r.c.room);
    const title = `Liquidation levels: if the price falls ${movePct(nextLong.move)} to ${px(nextLong.c.price)}, a ${levName(nextLong.L)} long is liquidated; if it rises ${movePct(nextShort.move)} to ${px(nextShort.c.price)}, a ${levName(nextShort.L)} short is liquidated`;
    const row = (side, r) => {
      const short_ = side === "short", tag = `${levName(r.L)} ${side}`;
      if (!r.c.room) return h("div", {class: `liq-row ${side} noroom`},
        h("span", {class: "liq-badge"}, tag),
        h("div", {class: "liq-main"}, h("p", {class: "liq-say"}, `No room at ${pct(short_ ? KEEP_SHORT : KEEP_LONG, 0)} upkeep: the trade's equity is already at or below the floor.`)));
      const width = Math.max(2, 100 * r.move / maxMove);
      return h("div", {class: `liq-row ${side}`},
        h("span", {class: "liq-badge"}, tag),
        h("div", {class: "liq-main"},
          h("p", {class: "liq-say"}, short_ ? "If the price rises " : "If the price falls ", h("b", {}, movePct(r.move)), " to ", h("b", {}, px(r.c.price)), `, a ${tag} is liquidated.`),
          h("div", {class: "liq-track", "aria-hidden": "true"}, h("i", {style: `width:${width.toFixed(1)}%`})),
          h("p", {class: "liq-meta"}, historyLine(r.count, side, since.slice(0, 4)))));
    };
    const panel = (side, rows, upkeep) => box(side === "short" ? "Shorts liquidated if the price rises" : "Longs liquidated if the price falls",
      `From today's ${px(entry)} close, at ${pct(upkeep, 0)} upkeep`, h("div", {class: "liq-rows"}, rows.map(r => row(side, r))));
    return [
      h("h2", {}, title),
      h("div", {class: "two liq-grid"}, panel("long", long, KEEP_LONG), panel("short", short, KEEP_SHORT)),
      how("A long at 2× puts up half the position and borrows the rest; a short sells borrowed stock and posts half its value as margin. The liquidation price is where the equity left in the trade falls to the maintenance margin: for a long, entry × (leverage − 1) ÷ (leverage × (1 − maintenance margin)); for a short, entry × (1 + 1 ÷ leverage) ÷ (1 + maintenance margin). Entries use today's close, with the standard upkeep of 25% on long stock and 30% on shorts.",
        `Counts use daily closing prices since ${day(since)}: each time the stock moved that far from a high (or a low for a short) before making a new one counts once. Reg T requires half the purchase price in equity (at most 2×) and 25% maintenance on long stock, 30% on shorts; brokers can ask for more, and often do on volatile or concentrated shares. No rule shows where anyone's actual positions are.`)
    ];
  }

  // a holder on a company's page, filled once the bars are in
  function section(c) {
    const hold = h("div", {}, h("h2", {}, "Liquidation levels"), h("p", {class: "muted"}, "Working it out from the daily prices…"));
    load(c.t).then(D => hold.replaceChildren(...draw(c, D)), () => hold.replaceChildren(h("h2", {}, "Liquidation levels"), h("p", {class: "muted"}, "No daily prices for this company.")));
    return hold;
  }
  return {section, math};
})();
if (typeof module !== "undefined") module.exports = MARGIN.math;
