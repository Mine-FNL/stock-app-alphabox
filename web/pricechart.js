// The price chart on every page that shows one price: daily, weekly or monthly candles (or a line, if the reader picks it) with volume,
// two moving averages and the S&P 500 to compare with, drawn by TradingView's
// Lightweight Charts (lightweight-charts.js, Apache 2.0; loaded the first time a chart is shown). Bars come from
// stock-data/ohlc/<ticker>.json (scripts/build_stock_pages.py, ohlc()): prices adjusted for splits, not dividends.
"use strict";
const PriceChart = (() => {
  let lib, live = null;
  const bars = new Map();
  const load = () => lib ||= new Promise((ok, no) => { const sc = document.createElement("script"); sc.src = "lightweight-charts.js"; sc.onload = () => ok(window.LightweightCharts); sc.onerror = () => { lib = null; no(new Error("chart library")); }; document.head.append(sc); });
  const fetchBars = t => bars.get(t) || bars.set(t, fetch(`stock-data/ohlc/${encodeURIComponent(t)}.json`).then(r => { if (!r.ok) throw new Error(r.status); return r.json(); }).then(decode).catch(e => { bars.delete(t); throw e; })).get(t);
  const iso = ms => new Date(ms).toISOString().slice(0, 10);

  function decode(j) {        // days from one bar to the next -> dates; one row per bar
    let ms = Date.parse(j.d0 + "T00:00:00Z");
    return j.d.map((gap, i) => { ms += gap * 864e5; return {time: iso(ms), open: j.o[i], high: j.h[i], low: j.l[i], close: j.c[i], value: j.v[i], traded: j.u[i]}; });
  }
  function group(rows, every) {   // weekly (weeks from Monday) or monthly bars from daily ones
    if (every === "D") return rows;
    const key = t => { if (every === "M") return t.slice(0, 7); const d = new Date(t + "T00:00:00Z"); d.setUTCDate(d.getUTCDate() - (d.getUTCDay() + 6) % 7); return iso(+d); };
    const out = [];
    for (const r of rows) {
      const k = key(r.time), b = out[out.length - 1];
      if (b && b.k === k) { b.high = Math.max(b.high, r.high); b.low = Math.min(b.low, r.low); b.close = r.close; b.traded = r.traded; b.value = (b.value ?? 0) + (r.value ?? 0); }
      else out.push({...r, k});
    }
    return out;
  }
  const average = (rows, n) => rows.map((r, i) => i + 1 < n ? null : {time: r.time, value: rows.slice(i + 1 - n, i + 1).reduce((a, z) => a + z.close, 0) / n}).filter(Boolean);
  // the date axis: years as 2026, months as Mar, and a day as Mar 17 (the library's own label for a day is the bare number). A day
  // in a month's first week is labelled with the month: the library sometimes marks such a day where the month's own tick is hidden.
  const ymd = t => typeof t === "string" ? t.split("-").map(Number) : typeof t === "number" ? (d => [d.getUTCFullYear(), d.getUTCMonth() + 1, d.getUTCDate()])(new Date(t * 1000)) : [t.year, t.month, t.day];
  const tick = (t, kind) => { const [y, m, d] = ymd(t); return kind === 0 ? String(y) : kind === 1 || (kind === 2 && d <= 7) ? MON[m - 1] : `${MON[m - 1]} ${d}`; };
  const money = v => { if (v == null) return "–"; const d = v !== 0 && Math.abs(v) < 1 ? 4 : 2; return v.toLocaleString("en-US", {minimumFractionDigits: d, maximumFractionDigits: d}); };
  const vol = v => v == null ? "–" : v >= 1e9 ? (v / 1e9).toFixed(2) + "B" : v >= 1e6 ? (v / 1e6).toFixed(1) + "M" : v >= 1e3 ? (v / 1e3).toFixed(0) + "K" : String(Math.round(v));

  const kept = (k, v) => { try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch { return null; } };     // choices kept for every chart
  const INDEX = "SPY";                                     // the S&P 500, as the fund that tracks it

  // ticker -> an element holding the chart and its controls; the chart is drawn once the bars and the library are in.
  // o.from: show from this date and leave the period buttons out (the page has its own); o.name: what to call it; o.small: a lower chart
  return function priceChart(t, o = {}) {
    live?.remove(); live = null;
    const legend = h("div", {class: "pc-legend"}), area = h("div", {class: o.small ? "pc-area small-pc" : "pc-area"}, h("p", {class: "muted"}, "Loading the chart…"));
    const every = h("div", {class: "seg"}), span = h("div", {class: "seg"}), lines = h("div", {class: "seg"}), shape = h("div", {class: "seg"});
    const root = h("div", {class: "box pc"}, h("div", {class: "pc-ctl"}, every, o.from ? null : span, lines, shape), legend, area,
                   h("div", {class: "muted small"}, "Prices adjusted for splits, not dividends. Chart by ", h("a", {href: "https://www.tradingview.com/", target: "_blank", rel: "noopener"}, "TradingView Lightweight Charts™"), "."));
    Promise.all([fetchBars(t), load()]).then(([daily, L]) => {
      area.replaceChildren();
      // The market chart has its own dark palette, even in light mode.
      const css = v => getComputedStyle(root.isConnected ? root : document.documentElement).getPropertyValue(v).trim();
      const look = () => ({layout: {background: {type: "solid", color: "transparent"}, textColor: css("--muted"), fontFamily: "Inter, system-ui, sans-serif", fontSize: 12, attributionLogo: true,
                                    panes: {separatorColor: css("--line"), separatorHoverColor: css("--line")}},
                           grid: {vertLines: {color: css("--line") + "80"}, horzLines: {color: css("--line") + "80"}},
                           rightPriceScale: {borderColor: css("--line")}, timeScale: {borderColor: css("--line"), rightOffset: 4, minBarSpacing: 0.05}});
      const chart = L.createChart(area, {...look(), autoSize: true, crosshair: {mode: L.CrosshairMode.Normal}});
      chart.applyOptions({timeScale: {tickMarkFormatter: tick}, localization: {timeFormatter: t => { const [y, m, d] = ymd(t); return `${d} ${MON[m - 1]} ${y}`; }}});
      live = chart;
      const up = css("--good"), down = css("--bad");
      const candles = chart.addSeries(L.CandlestickSeries, {upColor: up, downColor: down, borderUpColor: up, borderDownColor: down, wickUpColor: up, wickDownColor: down, priceLineVisible: false,
                                                     priceFormat: {type: "custom", formatter: v => v < 0 ? "" : money(v), minMove: 0.0001}});   // no label below 0: only the padding under the lowest bar goes there
      const plain = chart.addSeries(L.LineSeries, {color: css("--price-line"), lineWidth: 2, priceLineVisible: false, visible: false, priceFormat: {type: "custom", formatter: v => v < 0 ? "" : money(v), minMove: 0.0001}});
      const index = chart.addSeries(L.LineSeries, {color: css("--s3"), lineWidth: 2, priceLineVisible: false, lastValueVisible: true, title: "S&P 500"});
      const volume = chart.addSeries(L.HistogramSeries, {priceFormat: {type: "custom", formatter: vol, minMove: 1}, priceLineVisible: false, lastValueVisible: false}, 1);
      const ma = [[50, css("--s1")], [200, css("--s2")]].map(([n, color]) => ({n, s: chart.addSeries(L.LineSeries, {color, lineWidth: 1.5, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false})}));
      try { chart.panes()[1].setHeight(o.small ? 50 : 90); } catch { /* older library: one pane */ }
      let rows = [], at = "D", showMa = true, versus = null;           // versus: the S&P 500's bars while it is shown
      const say = r => {
        if (!r) return legend.replaceChildren();
        const i = rows.findIndex(z => z.time === r.time), prev = rows[i - 1], ch = prev ? r.close / prev.close - 1 : null;
        const field = (key, value) => h("span", {}, h("span", {class: "muted"}, `  ${key} `), value);
        legend.replaceChildren(h("span", {class: "pc-symbol"}, h("b", {}, o.name || t), " ", h("span", {class: "muted"}, r.time)),
          field("O", money(r.open)), field("H", money(r.high)), field("L", money(r.low)), field("C", money(r.close)),
          ch == null ? "" : h("span", {class: ch >= 0 ? "up" : "down"}, `  ${ch >= 0 ? "+" : ""}${(ch * 100).toFixed(2)}%`), field("Vol", vol(r.value)),
          r.traded && Math.abs(r.traded / r.close - 1) > 1e-3 ? h("span", {class: "muted"}, `  (traded at ${money(r.traded)})`) : "");
      };
      const draw = () => {
        rows = group(daily, at);
        candles.setData(rows.map(({time, open, high, low, close}) => ({time, open, high, low, close})));
        plain.setData(rows.map(r => ({time: r.time, value: r.close})));
        const first = rows[0].time;
        index.setData(versus ? group(versus, at).filter(r => r.time >= first).map(r => ({time: r.time, value: r.close})) : []);
        volume.setData(rows.map(r => ({time: r.time, value: r.value ?? 0, color: (r.close >= r.open ? up : down) + "80"})));
        for (const m of ma) { m.s.setData(showMa && !versus ? average(rows, m.n) : []); }
        say(rows[rows.length - 1]);
      };
      const zoom = k => {
        const end = rows[rows.length - 1].time;
        if (o.from) return chart.timeScale().setVisibleRange({from: o.from, to: end});
        const months = {"3M": 3, "6M": 6, "1Y": 12, "3Y": 36, "5Y": 60}[k];
        if (!months) return chart.timeScale().fitContent();
        const d = new Date(end + "T00:00:00Z"); d.setUTCMonth(d.getUTCMonth() - months);
        chart.timeScale().setVisibleRange({from: iso(+d), to: end});
      };
      const seg = (holder, names, pick, first) => names.forEach(k => holder.append(h("button", {type: "button", "aria-pressed": String(k === first),
        onclick: ev => { holder.querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", String(b === ev.currentTarget))); pick(k); }}, k)));
      let range = "1Y";
      seg(every, ["D", "W", "M"], k => { at = k; draw(); zoom(range); }, "D");
      seg(span, ["3M", "6M", "1Y", "3Y", "5Y", "All"], k => { range = k; zoom(k); }, "1Y");
      const mas = h("button", {type: "button", "aria-pressed": "true", title: "Moving averages of 50 and 200 bars",
        onclick: ev => { showMa = !showMa; ev.currentTarget.setAttribute("aria-pressed", String(showMa)); draw(); }}, "MA 50 / 200");
      lines.append(mas);
      // a log scale gives equal percentage moves equal height, so early years stay readable; the choice is kept for every chart
      let log = kept("price-log") === "1";
      const scale = () => { mas.disabled = logs.disabled = !!versus; candles.priceScale().applyOptions({mode: versus ? L.PriceScaleMode.Percentage : log ? L.PriceScaleMode.Logarithmic : L.PriceScaleMode.Normal}); };     // against the S&P 500 the scale is percent, and averages in dollars mean nothing
      const logs = h("button", {type: "button", "aria-pressed": String(log), title: "Log price scale: equal percentage moves take equal height",
        onclick: ev => { log = !log; ev.currentTarget.setAttribute("aria-pressed", String(log)); scale(); kept("price-log", log ? "1" : "0"); }}, "Log scale");
      lines.append(logs);
      if (t !== INDEX) lines.append(h("button", {type: "button", "aria-pressed": "false", title: "Add the S&P 500; both then show percent change from the left edge, without dividends",
        onclick: ev => { const b = ev.currentTarget; if (versus) { versus = null; b.setAttribute("aria-pressed", "false"); scale(); draw(); return; }
          b.disabled = true; fetchBars(INDEX).then(r => { versus = r; b.setAttribute("aria-pressed", "true"); if (live === chart) { scale(); draw(); } }).catch(e => { console.error(e); b.textContent = "S&P 500 didn't load"; }).finally(() => { b.disabled = false; }); }}, "vs S&P 500"));
      const form = k => { candles.applyOptions({visible: k !== "Line"}); plain.applyOptions({visible: k === "Line"}); };
      const first = kept("price-shape") === "Line" ? "Line" : "Candles";
      seg(shape, ["Candles", "Line"], k => { form(k); kept("price-shape", k); }, first); form(first);
      scale();
      draw(); zoom(range);
      chart.subscribeCrosshairMove(p => say(p.time ? rows.find(r => r.time === (typeof p.time === "string" ? p.time : iso(Date.UTC(p.time.year, p.time.month - 1, p.time.day)))) : rows[rows.length - 1]));
      matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => live === chart && chart.applyOptions(look()));
    }, () => area.replaceChildren(h("p", {class: "note"}, "No price chart for this company.")));
    return root;
  };
})();
