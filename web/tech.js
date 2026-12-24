// The Technicals screen on a company's Research page: where the price sits against its recent averages and range, and the usual
// technical measures, all worked out in the browser from the daily bars the price chart already loads
// (stock-data/ohlc/<ticker>.json), so it adds no file. Split-adjusted prices, not dividends.
//   summary  price and date, simple moving averages (20/50/100/200 days), 52-week range position, RSI(14), MACD(12,26,9),
//            Bollinger bands (20 days, 2 standard deviations), stochastic (14, 3), ATR(14), ADX(14) and volume against its 50-day average
//   charts   RSI, MACD, price against its 50/200-day averages, and Bollinger bands
// It describes conditions ("conditions leaning up") and gives no trading signal or advice.
// The sums are TECH.math, tested against numpy and pandas (tests/test_tech_math.py).
"use strict";
const TECH = (() => {
  // ---- the sums
  const has = v => v != null && isFinite(v);

  // simple moving average of the closes, null before there are n
  function sma(values, n) {
    const out = new Array(values.length).fill(null);
    if (!(n > 0)) return out;
    let sum = 0;
    for (let i = 0; i < values.length; i++) {
      sum += values[i];
      if (i >= n) sum -= values[i - n];
      if (i >= n - 1) out[i] = sum / n;
    }
    return out;
  }

  // exponential moving average, seeded with the simple average of the first n values (the usual start)
  function ema(values, n) {
    const out = new Array(values.length).fill(null);
    if (!(n > 0) || values.length < n) return out;
    let sum = 0;
    for (let i = 0; i < n; i++) sum += values[i];
    let prev = sum / n;
    out[n - 1] = prev;
    const a = 2 / (n + 1);
    for (let i = n; i < values.length; i++) { prev = a * values[i] + (1 - a) * prev; out[i] = prev; }
    return out;
  }

  // Wilder's RSI: the first average gain and loss are simple averages of the first n changes, then smoothed
  function rsi(closes, n = 14) {
    const N = closes.length, out = new Array(N).fill(null);
    if (N <= n) return out;
    let gain = 0, loss = 0;
    for (let i = 1; i <= n; i++) {
      const d = closes[i] - closes[i - 1];
      if (d > 0) gain += d; else loss -= d;
    }
    let avgG = gain / n, avgL = loss / n;
    out[n] = avgL === 0 ? (avgG === 0 ? 50 : 100) : 100 - 100 / (1 + avgG / avgL);
    for (let i = n + 1; i < N; i++) {
      const d = closes[i] - closes[i - 1], g = d > 0 ? d : 0, l = d < 0 ? -d : 0;
      avgG = (avgG * (n - 1) + g) / n;
      avgL = (avgL * (n - 1) + l) / n;
      out[i] = avgL === 0 ? (avgG === 0 ? 50 : 100) : 100 - 100 / (1 + avgG / avgL);
    }
    return out;
  }

  // MACD: the fast EMA less the slow EMA, a signal EMA of that line, and the gap (histogram)
  function macd(closes, fast = 12, slow = 26, signalN = 9) {
    const N = closes.length;
    const f = ema(closes, fast), s = ema(closes, slow);
    const line = new Array(N).fill(null), signal = new Array(N).fill(null), histogram = new Array(N).fill(null);
    const start = Math.max(fast, slow) - 1;
    if (N <= start) return {line, signal, histogram};
    const raw = [];
    for (let i = start; i < N; i++) { line[i] = f[i] - s[i]; raw.push(line[i]); }
    const sig = ema(raw, signalN);
    for (let j = 0; j < raw.length; j++) if (sig[j] != null) {
      const i = start + j;
      signal[i] = sig[j];
      histogram[i] = raw[j] - sig[j];
    }
    return {line, signal, histogram};
  }

  // Bollinger bands: an n-day average with bands k population standard deviations either side; %B is the close's place between them
  function bollinger(closes, n = 20, k = 2) {
    const N = closes.length, middle = sma(closes, n);
    const upper = new Array(N).fill(null), lower = new Array(N).fill(null), pctB = new Array(N).fill(null);
    for (let i = n - 1; i < N; i++) {
      const m = middle[i];
      if (m == null) continue;
      let ss = 0;
      for (let j = i - n + 1; j <= i; j++) ss += (closes[j] - m) ** 2;
      const sd = Math.sqrt(ss / n);
      upper[i] = m + k * sd;
      lower[i] = m - k * sd;
      if (upper[i] > lower[i]) pctB[i] = (closes[i] - lower[i]) / (upper[i] - lower[i]);
    }
    return {middle, upper, lower, pctB};
  }

  // stochastic oscillator: where the close sits in the n-day high-to-low range, and a d-day average of that
  function stochastic(high, low, close, n = 14, d = 3) {
    const N = close.length, k = new Array(N).fill(null), dLine = new Array(N).fill(null);
    for (let i = n - 1; i < N; i++) {
      let hh = -Infinity, ll = Infinity;
      for (let j = i - n + 1; j <= i; j++) { if (high[j] > hh) hh = high[j]; if (low[j] < ll) ll = low[j]; }
      if (hh > ll) k[i] = 100 * (close[i] - ll) / (hh - ll);
    }
    for (let i = n - 1 + d - 1; i < N; i++) {
      let sum = 0, ok = true;
      for (let j = i - d + 1; j <= i; j++) { if (k[j] == null) ok = false; else sum += k[j]; }
      if (ok) dLine[i] = sum / d;
    }
    return {k, d: dLine};
  }

  // true range: the day's high-to-low range, or the larger gap from the day before's close
  function trueRange(high, low, close) {
    const N = high.length, out = new Array(N).fill(null);
    for (let i = 0; i < N; i++) {
      const h = high[i], l = low[i];
      out[i] = i === 0 ? h - l : Math.max(h - l, Math.abs(h - close[i - 1]), Math.abs(l - close[i - 1]));
    }
    return out;
  }

  // Wilder's ATR: the first value is the simple average of the n true ranges after the first bar, then smoothed
  function atr(high, low, close, n = 14) {
    const N = high.length, tr = trueRange(high, low, close), out = new Array(N).fill(null);
    if (N < n + 1) return out;
    let sum = 0;
    for (let i = 1; i <= n; i++) sum += tr[i];
    let prev = sum / n;
    out[n] = prev;
    for (let i = n + 1; i < N; i++) { prev = (prev * (n - 1) + tr[i]) / n; out[i] = prev; }
    return out;
  }

  // Wilder's ADX: directional movement and true range smoothed over n days; +DI and -DI come from those, DX from the two DIs,
  // and ADX is an n-day Wilder average of DX (so it first appears at bar 2n-1)
  function adx(high, low, close, n = 14) {
    const N = high.length;
    const out = new Array(N).fill(null), plusDI = new Array(N).fill(null), minusDI = new Array(N).fill(null), dx = new Array(N).fill(null);
    if (N < n + 1) return {adx: out, plusDI, minusDI};
    const tr = new Array(N).fill(0), pdm = new Array(N).fill(0), mdm = new Array(N).fill(0);
    for (let i = 1; i < N; i++) {
      const up = high[i] - high[i - 1], down = low[i - 1] - low[i];
      pdm[i] = up > down && up > 0 ? up : 0;
      mdm[i] = down > up && down > 0 ? down : 0;
      tr[i] = Math.max(high[i] - low[i], Math.abs(high[i] - close[i - 1]), Math.abs(low[i] - close[i - 1]));
    }
    let sTR = 0, sP = 0, sM = 0;
    for (let i = 1; i <= n; i++) { sTR += tr[i]; sP += pdm[i]; sM += mdm[i]; }
    const put = i => {
      if (!(sTR > 0)) return;
      const p = 100 * sP / sTR, m = 100 * sM / sTR;
      plusDI[i] = p; minusDI[i] = m;
      dx[i] = p + m > 0 ? 100 * Math.abs(p - m) / (p + m) : 0;
    };
    put(n);
    for (let i = n + 1; i < N; i++) {
      sTR = sTR - sTR / n + tr[i];
      sP = sP - sP / n + pdm[i];
      sM = sM - sM / n + mdm[i];
      put(i);
    }
    const start = 2 * n - 1;
    if (N <= start) return {adx: out, plusDI, minusDI};
    let sumDX = 0, ok = true;
    for (let i = n; i <= start; i++) { if (dx[i] == null) { ok = false; break; } sumDX += dx[i]; }
    if (!ok) return {adx: out, plusDI, minusDI};
    let prev = sumDX / n;
    out[start] = prev;
    for (let i = start + 1; i < N; i++) {
      prev = (prev * (n - 1) + (dx[i] == null ? 0 : dx[i])) / n;
      out[i] = prev;
    }
    return {adx: out, plusDI, minusDI};
  }

  // the latest day's volume against the average of the last n days
  function volumeRatio(volume, n = 50) {
    const N = volume.length;
    if (N < n || !has(volume[N - 1])) return null;
    let sum = 0, count = 0;
    for (let i = N - n; i < N; i++) if (has(volume[i])) { sum += volume[i]; count++; }
    if (!count || !(sum > 0)) return null;
    return volume[N - 1] / (sum / count);
  }

  // where the close sits between the lowest low and highest high of the last n bars (or since listing when there are fewer)
  function rangePosition(high, low, close, n = 252) {
    const N = close.length;
    if (N < 2) return {high: null, low: null, position: null, days: N};
    const start = Math.max(0, N - n);
    let hi = -Infinity, lo = Infinity;
    for (let i = start; i < N; i++) { if (high[i] > hi) hi = high[i]; if (low[i] < lo) lo = low[i]; }
    return {high: hi, low: lo, position: hi > lo ? (close[N - 1] - lo) / (hi - lo) : null, days: N - start};
  }

  // everything the screen shows, worked out in one pass over the bars; arrays stay aligned to the bars, null for warm-up
  function analyse(b) {
    const c = b.c, h = b.h, l = b.l, v = b.v, N = c.length;
    const series = {
      sma: {20: sma(c, 20), 50: sma(c, 50), 100: sma(c, 100), 200: sma(c, 200)},
      rsi: rsi(c, 14),
      macd: macd(c, 12, 26, 9),
      boll: bollinger(c, 20, 2),
      stoch: stochastic(h, l, c, 14, 3),
      atr: atr(h, l, c, 14),
      adx: adx(h, l, c, 14),
    };
    const last = a => N ? a[N - 1] : null;
    const lastDate = b.date && b.date.length ? b.date[b.date.length - 1] : null;
    const atrVal = last(series.atr), close = last(c), rp = rangePosition(h, l, c, 252);
    return {
      n: N, date: lastDate, close, volume: last(v),
      sma: {20: last(series.sma[20]), 50: last(series.sma[50]), 100: last(series.sma[100]), 200: last(series.sma[200])},
      rsi: last(series.rsi),
      macd: {line: last(series.macd.line), signal: last(series.macd.signal), histogram: last(series.macd.histogram)},
      boll: {middle: last(series.boll.middle), upper: last(series.boll.upper), lower: last(series.boll.lower), pctB: last(series.boll.pctB)},
      stoch: {k: last(series.stoch.k), d: last(series.stoch.d)},
      atr: atrVal, atrPct: has(atrVal) && close > 0 ? atrVal / close : null,
      adx: last(series.adx.adx), plusDI: last(series.adx.plusDI), minusDI: last(series.adx.minusDI),
      volumeRatio: volumeRatio(v, 50),
      range: rp, series,
    };
  }

  // the simple conditions the summary counts: how many lean up, down or neither
  function conditions(A) {
    const list = [];
    const add = d => { if (has(d)) list.push(d > 0 ? 1 : d < 0 ? -1 : 0); };
    for (const n of [20, 50, 100, 200]) if (has(A.sma[n])) add(A.close - A.sma[n]);
    if (has(A.rsi)) add(A.rsi - 50);
    if (has(A.macd.line) && has(A.macd.signal)) add(A.macd.line - A.macd.signal);
    if (has(A.stoch.k) && has(A.stoch.d)) add(A.stoch.k - A.stoch.d);
    if (has(A.plusDI) && has(A.minusDI)) add(A.plusDI - A.minusDI);
    const up = list.filter(x => x > 0).length, down = list.filter(x => x < 0).length;
    return {up, down, flat: list.length - up - down, total: list.length};
  }

  const math = {sma, ema, rsi, macd, bollinger, stochastic, trueRange, atr, adx, volumeRatio, rangePosition, analyse, conditions};

  // ---- the screen (browser only)
  const bars = new Map();
  function decode(j) {
    let ms = Date.parse(j.d0 + "T00:00:00Z"); const date = [];
    for (const g of j.d) { ms += g * 864e5; date.push(new Date(ms).toISOString().slice(0, 10)); }
    return {date, o: j.o, h: j.h, l: j.l, c: j.c, u: j.u, v: j.v};
  }
  const load = t => bars.get(t) || bars.set(t, fetch(`stock-data/ohlc/${encodeURIComponent(t)}.json`).then(r => { if (!r.ok) throw new Error(r.status); return r.json(); }).then(decode).catch(e => { bars.delete(t); throw e; })).get(t);
  const money = v => "$" + num(v);

  // A line or histogram chart with optional guide lines, drawn for RSI and MACD (chart() handles the other two).
  function techLine(o) {
    const W = innerWidth < 560 ? 340 : o.w || 560, H = o.h || 230, L = 48, R = 12, T = 14, B = 26, n = o.x.length;
    const series = (o.series || []).filter(q => q.v.filter(has).length >= 2);
    const refs = (o.refs || []).filter(r => has(r.v));
    const hist = o.hist || null;
    const all = [...series.flatMap(q => q.v), ...(hist || []), ...refs.map(r => r.v)].filter(has);
    if (n < 2 || all.length < 2) return h("p", {class: "muted small"}, "Not enough history to draw this yet.");
    let lo = o.lo != null ? o.lo : Math.min(...all), hi = o.hi != null ? o.hi : Math.max(...all);
    if (o.lo == null && (hist || o.zero)) lo = Math.min(lo, 0);
    if (o.hi == null && (hist || o.zero)) hi = Math.max(hi, 0);
    if (!o.fixed) {
      const pad = (hi - lo || Math.abs(hi) || 1) * .06;
      if (o.lo == null) lo -= pad;
      if (o.hi == null) hi += pad;
    }
    const X = i => L + (W - L - R) * i / (n - 1), Y = v => T + (H - T - B) * (hi - v) / (hi - lo);
    const svg = s("svg", {viewBox: `0 0 ${W} ${H}`, role: "img", tabindex: 0, "aria-label": o.name});
    for (const v of ticks(lo, hi, o.yticks || 4)) if (v >= lo && v <= hi)
      svg.append(s("line", {x1: L, x2: W - R, y1: Y(v), y2: Y(v), stroke: "var(--line)"}), s("text", {x: L - 7, y: Y(v) + 4, "text-anchor": "end"}, o.fmt(v).replace(/\.0+(?=\D|$)/, "")));
    for (const r of refs) {
      svg.append(s("line", {x1: L, x2: W - R, y1: Y(r.v), y2: Y(r.v), stroke: "var(--muted)", "stroke-width": 1, "stroke-dasharray": "5 4"}));
      if (r.label) svg.append(s("text", {x: W - R - 2, y: Y(r.v) - 4, "text-anchor": "end", fill: "var(--muted)", style: "paint-order:stroke;stroke:var(--card);stroke-width:4px"}, r.label));
    }
    if (hist) {
      const slot = (W - L - R) / (n - 1), bw = Math.max(1, Math.min(6, slot * .7)), y0 = Y(0);
      svg.append(s("line", {x1: L, x2: W - R, y1: y0, y2: y0, stroke: "var(--muted)", "stroke-width": 1.5}));
      for (let i = 0; i < n; i++) if (has(hist[i])) {
        const y = Y(hist[i]);
        svg.append(s("rect", {x: (X(i) - bw / 2).toFixed(2), y: Math.min(y, y0).toFixed(2), width: bw.toFixed(2), height: Math.max(.5, Math.abs(y - y0)).toFixed(2), fill: hist[i] >= 0 ? "var(--good)" : "var(--bad)", opacity: .55, "shape-rendering": "crispEdges"}));
      }
    }
    for (const q of series) {
      let d = "", pen = false;
      q.v.forEach((v, i) => { if (has(v)) { d += `${pen ? "L" : "M"}${X(i).toFixed(1)} ${Y(v).toFixed(1)}`; pen = true; } else pen = false; });
      svg.append(s("path", {d, fill: "none", stroke: q.col, "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round"}));
      let z = n - 1; while (z > 0 && !has(q.v[z])) z--;
      if (has(q.v[z])) svg.append(s("circle", {cx: X(z), cy: Y(q.v[z]), r: 3.5, fill: q.col, stroke: "var(--card)", "stroke-width": 2}));
    }
    const every = Math.ceil(n / (W < 320 ? 3 : W < 400 ? 4 : 5)), lab = o.lab || (z => z);
    for (let i = n - 1; i >= 0; i -= every) {
      const x = X(i), edge = i === n - 1;
      if (x > L + 8 || edge) svg.append(s("text", {x: edge ? W - R : x, y: H - 7, "text-anchor": edge ? "end" : "middle"}, lab(o.x[i])));
    }
    const hair = s("line", {y1: T, y2: H - B, stroke: "var(--muted)", visibility: "hidden"}); svg.append(hair);
    let cur = n - 1;
    const show = (i, ev) => {
      cur = i; hair.setAttribute("x1", X(i)); hair.setAttribute("x2", X(i)); hair.setAttribute("visibility", "visible");
      const rows = [];
      if (hist) rows.push([o.histName || "Histogram", has(hist[i]) ? (o.histFmt || o.fmt)(hist[i]) : "–", "var(--muted)"]);
      for (const q of series) rows.push([q.name, has(q.v[i]) ? (o.tip || o.fmt)(q.v[i]) : "–", q.col]);
      tipAt(ev, (o.full || lab)(o.x[i]), rows);
    };
    const off = () => { hair.setAttribute("visibility", "hidden"); tipOff(); };
    svg.addEventListener("pointermove", ev => { const b = svg.getBoundingClientRect(), x = (ev.clientX - b.left) * W / b.width; show(Math.max(0, Math.min(n - 1, Math.round((x - L) / (W - L - R) * (n - 1)))), ev); });
    svg.addEventListener("pointerleave", off); svg.addEventListener("blur", off);
    const keyAt = i => { const b = svg.getBoundingClientRect(); show(i, {clientX: b.left + X(i) * b.width / W, clientY: b.top + 30}); };
    svg.addEventListener("keydown", ev => { if (ev.key === "ArrowLeft" || ev.key === "ArrowRight") { ev.preventDefault(); keyAt(Math.max(0, Math.min(n - 1, cur + (ev.key === "ArrowLeft" ? -1 : 1)))); } });
    const out = h("div", {});
    const entries = series.map(q => [q.name, q.col]);
    if (hist) entries.push([o.histName || "Histogram", "linear-gradient(90deg, var(--good) 50%, var(--bad) 50%)"]);
    if (entries.length > 1) out.append(h("div", {class: "key"}, entries.map(([name, col]) => { const i = h("i"); i.style.background = col; return h("span", {}, i, name); })));
    out.append(svg); return out;
  }

  function title(A, R) {
    if (R.total) {
      const cond = `${R.total} ${R.total === 1 ? "condition" : "conditions"}`;
      let t = `${R.up} of ${cond} ${R.up === 1 ? "leans" : "lean"} up`;
      if (R.down) t += `, ${R.down} ${R.down === 1 ? "leans" : "lean"} down`;
      if (R.flat) t += `, ${R.flat} ${R.flat === 1 ? "is" : "are"} level`;
      return "Technicals: " + t;
    }
    return "Technicals";
  }

  function draw(B) {
    const N = B.c.length;
    if (N < 2) return [h("h2", {}, "Technicals"), h("p", {class: "muted"}, "Too little price history to work out technicals.")];
    const A = math.analyse(B), R = math.conditions(A), out = [];
    out.push(h("h2", {}, title(A, R)));
    out.push(h("div", {class: "tiles"},
      tile(money(A.close), `close on ${day(A.date)}`),
      R.total ? tile(`${R.up} of ${R.total}`, `conditions lean up${R.down ? `, ${R.down} lean down` : ""}`) : "",
      tile(has(A.rsi) ? num(A.rsi, 1) : "–", "RSI (14 days)"),
      tile(has(A.adx) ? num(A.adx, 1) : "–", "trend strength (ADX, 14 days)"),
      tile(has(A.atrPct) ? pct(A.atrPct, 1) : "–", "average daily range (ATR, 14 days)"),
      tile(has(A.volumeRatio) ? mult(A.volumeRatio, 2) : "–", "volume against its 50-day average")));

    const smaRow = n => {
      const m = A.sma[n];
      if (!has(m)) return [h("td", {class: "l"}, `Price vs ${n}-day average`), "–", h("td", {class: "w l"}, `Not enough history (needs ${n} days).`)];
      const d = A.close / m - 1;
      const read = Math.abs(d) < .0005 ? `Price is about level with its ${n}-day average of ${money(m)}.` : `Price is ${pct(Math.abs(d), 1)} ${d > 0 ? "above" : "below"} its ${n}-day average of ${money(m)}.`;
      return [h("td", {class: "l"}, `Price vs ${n}-day average`), h("td", {class: tone(d)}, sgn(d)), h("td", {class: "w l"}, read)];
    };

    const rp = A.range;
    let rangeLabel = "52-week range position", rangeVal = "–", rangeRead = "Not enough history.";
    if (has(rp.position)) {
      const yr = rp.days >= 252;
      rangeLabel = yr ? "52-week range position" : `Range position since listing (${rp.days} days)`;
      rangeVal = pct(rp.position, 0) + " of range";
      const part = rp.position >= .9 ? "near the top" : rp.position >= .6 ? "in the upper part" : rp.position > .4 ? "in the middle" : rp.position > .1 ? "in the lower part" : "near the bottom";
      rangeRead = `Price is ${part} of its ${yr ? "52-week" : `${rp.days}-day`} range of ${money(rp.low)} to ${money(rp.high)}.`;
    } else if (N >= 2) rangeRead = "The price has not moved across a range yet.";

    const rsiVal = has(A.rsi) ? num(A.rsi, 1) : "–";
    const rsiRead = !has(A.rsi) ? "Not enough history (needs 15 days)."
      : A.rsi >= 70 ? "Above 70: the price has been hot lately."
      : A.rsi <= 30 ? "Below 30: the price has been sold heavily lately."
      : A.rsi >= 55 ? "Between 55 and 70: gains have outweighed losses lately."
      : A.rsi > 45 ? "Near the middle: gains and losses balance."
      : "Between 30 and 45: losses have outweighed gains lately.";

    const M = A.macd, hasMacd = has(M.line) && has(M.signal);
    const macdVal = hasMacd ? `${num(M.line, 2)} (signal ${num(M.signal, 2)})` : "–";
    const dSig = hasMacd ? M.line - M.signal : null;
    const macdRead = !hasMacd ? "Not enough history (needs 34 days)."
      : Math.abs(dSig) < 1e-12 ? "The line and its signal are level."
      : dSig > 0 ? (M.line >= 0 ? "Above its signal and above zero: rising recently." : "Above its signal but below zero: falling more slowly.")
      : (M.line < 0 ? "Below its signal and below zero: falling recently." : "Below its signal but above zero: rising more slowly.");

    const BL = A.boll, hasBoll = has(BL.pctB);
    const bollVal = hasBoll ? pct(BL.pctB, 0) + " of band" : "–";
    const bollRead = !hasBoll ? "Not enough history (needs 20 days)."
      : BL.pctB > 1 ? "Above the upper band: stretched above its 20-day average."
      : BL.pctB >= .8 ? "Near the upper band: stretched above its 20-day average."
      : BL.pctB >= .5 ? "In the upper half of the band."
      : BL.pctB > .2 ? "In the lower half of the band."
      : BL.pctB >= 0 ? "Near the lower band: stretched below its 20-day average."
      : "Below the lower band: stretched below its 20-day average.";

    const S = A.stoch, hasSt = has(S.k) && has(S.d);
    const stVal = hasSt ? `K ${num(S.k, 1)}, D ${num(S.d, 1)}` : "–";
    const stRead = !hasSt ? "Not enough history (needs 16 days)."
      : S.k >= 80 ? "80 or more: near the top of its 14-day range."
      : S.k <= 20 ? "20 or less: near the bottom of its 14-day range."
      : S.k > S.d ? "In the middle of its 14-day range, K above D."
      : S.k < S.d ? "In the middle of its 14-day range, K below D."
      : "K and D are level.";

    const atrVal = has(A.atrPct) ? pct(A.atrPct, 1) : "–";
    const atrRead = has(A.atr) && has(A.atrPct) ? `A typical day's range is about ${money(A.atr)} (${pct(A.atrPct, 1)} of the price).` : "Not enough history (needs 15 days).";

    const adxVal = has(A.adx) ? num(A.adx, 1) : "–";
    let adxRead = "Not enough history (needs 28 days).";
    if (has(A.adx)) {
      adxRead = A.adx >= 50 ? "50 or more: a very strong trend" : A.adx >= 25 ? "25 or more: a strong trend" : A.adx >= 20 ? "20 to 25: a trend is forming" : "Below 20: no clear trend";
      if (A.adx >= 20 && has(A.plusDI) && has(A.minusDI) && A.plusDI !== A.minusDI) adxRead += `, leaning ${A.plusDI > A.minusDI ? "up" : "down"}`;
      adxRead += ".";
    }

    const vr = A.volumeRatio;
    const volVal = has(vr) ? mult(vr, 2) : "–";
    const volRead = !has(A.volume) ? "No volume figure for the latest day."
      : !has(vr) ? "Not enough history (needs 50 days)."
      : Math.abs(vr - 1) < .005 ? "About equal to its 50-day average."
      : `The latest day's volume is ${pct(Math.abs(vr - 1), 0)} ${vr > 1 ? "above" : "below"} its 50-day average.`;

    out.push(table(["Indicator", "Value", "What it shows"], [
      smaRow(20), smaRow(50), smaRow(100), smaRow(200),
      [h("td", {class: "l"}, rangeLabel), rangeVal, h("td", {class: "w l"}, rangeRead)],
      [h("td", {class: "l"}, "RSI (14 days)"), rsiVal, h("td", {class: "w l"}, rsiRead)],
      [h("td", {class: "l"}, "MACD (12, 26, 9)"), macdVal, h("td", {class: "w l"}, macdRead)],
      [h("td", {class: "l"}, "Bollinger bands (20 days, two standard deviations)"), bollVal, h("td", {class: "w l"}, bollRead)],
      [h("td", {class: "l"}, "Stochastic (14 days, 3-day smoothing)"), stVal, h("td", {class: "w l"}, stRead)],
      [h("td", {class: "l"}, "ATR (14 days)"), atrVal, h("td", {class: "w l"}, atrRead)],
      [h("td", {class: "l"}, "Trend strength (ADX, 14 days)"), adxVal, h("td", {class: "w l"}, adxRead)],
      [h("td", {class: "l"}, "Volume vs 50-day average"), volVal, h("td", {class: "w l"}, volRead)],
    ]));

    const start2 = Math.max(0, N - 504), start1 = Math.max(0, N - 252);
    const x2 = B.date.slice(start2), x1 = B.date.slice(start1), sl = (a, s) => a.slice(s);
    const lab = z => MON[+z.slice(5, 7) - 1] + " " + z.slice(2, 4);
    const rsiV = sl(A.series.rsi, start2);
    const rsiBox = box("Relative strength (RSI, 14 days)", "How strong have recent gains been against losses? Above 70 is hot; below 30 sold heavily.",
      rsiV.filter(has).length >= 2
        ? techLine({x: x2, series: [{name: "RSI (14 days)", v: rsiV, col: S1}], refs: [{v: 70, label: "70"}, {v: 30, label: "30"}], lo: 0, hi: 100, fixed: true, yticks: 2,
          fmt: v => num(v, 0), tip: v => num(v, 1), lab, full: day, w: 560, h: 230, name: "RSI over the last two years, with guide lines at 70 and 30"})
        : h("p", {class: "muted small"}, "Not enough history to draw RSI yet (needs 15 days)."));

    const MS = A.series.macd;
    const mL = sl(MS.line, start2), mS = sl(MS.signal, start2), mH = sl(MS.histogram, start2);
    const macdBox = box("MACD (12, 26, 9)", "Is the recent trend speeding up? The line above its signal means upward momentum is building; bars show the gap.",
      mS.filter(has).length >= 2
        ? techLine({x: x2, series: [{name: "MACD", v: mL, col: S1}, {name: "Signal", v: mS, col: S2}], hist: mH, histName: "Histogram", fmt: v => num(v, 2), tip: v => num(v, 2), histFmt: v => num(v, 2), lab, full: day, w: 560, h: 230, name: "MACD line, signal line and histogram over the last two years"})
        : h("p", {class: "muted small"}, "Not enough history to draw MACD yet (needs 34 days)."));

    const c2 = B.c.slice(start2), s50 = sl(A.series.sma[50], start2), s200 = sl(A.series.sma[200], start2);
    const have50 = s50.filter(has).length >= 2, have200 = s200.filter(has).length >= 2;
    const priceBox = box("Price against its 50- and 200-day averages", "Is the price above its usual level? Above a line means above that average.",
      have50 || have200
        ? chart({x: x2, lab, full: day, series: [{name: "Price", v: c2, col: S1}, ...(have50 ? [{name: "50-day average", v: s50, col: S2}] : []), ...(have200 ? [{name: "200-day average", v: s200, col: S3}] : [])], fmt: money, tip: money, w: 560, h: 230, name: "Price against its 50- and 200-day averages over the last two years"})
        : h("p", {class: "muted small"}, "Not enough history to draw the averages yet (needs 50 days)."));

    const BB = A.series.boll;
    const c1 = B.c.slice(start1), mid = sl(BB.middle, start1), up = sl(BB.upper, start1), low = sl(BB.lower, start1);
    const bollBox = box("Bollinger bands around price", "How far has the price stretched from its 20-day average? Bands sit two standard deviations either side; price near a band is stretched.",
      mid.filter(has).length >= 2
        ? chart({x: x1, lab, full: day, series: [{name: "Price", v: c1, col: S1}, {name: "Upper band", v: up, col: S3}, {name: "Lower band", v: low, col: S3}, {name: "20-day average", v: mid, col: S2}], fmt: money, tip: money, w: 560, h: 230, name: "Bollinger bands around the price over the last year"})
        : h("p", {class: "muted small"}, "Not enough history to draw the bands yet (needs 20 days)."));

    out.push(h("div", {class: "two"}, rsiBox, macdBox, priceBox, bollBox));
    out.push(how(
      "Worked out from the split-adjusted daily high, low, close and volume. RSI compares gains with losses over 14 days; above 70 has been hot, below 30 sold heavily. MACD is the 12-day average less the 26-day, its signal a 9-day average of that line, and the bars the gap. Bollinger bands sit two standard deviations around the 20-day average. The stochastic puts the close inside its 14-day high-to-low range, smoothed over 3 days. ATR is the average daily range over 14 days. ADX measures trend strength: below 20 no clear trend, 25 or more a strong trend. The condition count adds up the signs of price against the 20-, 50-, 100- and 200-day averages, RSI against 50, MACD against its signal, stochastic K against D, and +DI against −DI. A dash: not enough history."));
    return out;
  }

  // the screen: a holder now, filled once the bars are in
  function section(c) {
    const hold = h("div", {}, h("h2", {}, "Technicals"), h("p", {class: "muted"}, "Working it out from the daily prices…"));
    load(c.t).then(B => hold.replaceChildren(...draw(B)), () => hold.replaceChildren(h("h2", {}, "Technicals"), h("p", {class: "muted"}, "No daily prices for this company.")));
    return hold;
  }

  return {section, math};
})();
if (typeof module !== "undefined") module.exports = TECH.math;
