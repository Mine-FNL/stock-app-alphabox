// The Technicals screen on a company's Research page: where the price sits against its recent averages and range, how it
// has done against the S&P 500, and the usual technical measures, all worked out in the browser from the daily bars the
// price chart already loads (stock-data/ohlc/<ticker>.json and SPY.json), so it adds no file. Split-adjusted prices, not
// dividends.
//   summary  price and date, simple moving averages (20/50/100/200 days), 50 vs 200-day structure (golden/death cross,
//            days since, 200-day slope), 52-week range with dates and distances, RSI(14), MACD(12,26,9), Bollinger bands
//            (20 days, 2 population standard deviations), stochastic (14,3), ATR(14), ADX(14), volume against its 50-day
//            average, 20-day volume-weighted average price, on-balance volume over 20 days
//   relative stock price against the S&P 500 (aligned by date, ratio re-based to 100) and relative returns over 1, 3, 6
//            and 12 months, price only
//   pivots   classic and Fibonacci pivot levels from the latest bar, last completed week and last completed month
//   charts   relative strength, RSI, MACD, price against its 50/200-day averages, and Bollinger bands
// It describes conditions ("conditions leaning up") and gives no trading signal or advice.
// The sums are TECH.math, tested against numpy and pandas (tests/test_tech_math.py).
"use strict";
const TECH = (() => {
  // ---- the sums
  const has = v => v != null && isFinite(v);

  // simple moving average of the closes, null before there are n valid values
  function sma(values, n) {
    const N = values.length, out = new Array(N).fill(null);
    if (!(n > 0)) return out;
    let sum = 0, bad = 0;
    for (let i = 0; i < N; i++) {
      const v = values[i];
      if (has(v)) sum += v; else bad++;
      if (i >= n) {
        const old = values[i - n];
        if (has(old)) sum -= old; else bad--;
      }
      if (i >= n - 1 && bad === 0) out[i] = sum / n;
    }
    return out;
  }

  // exponential moving average, seeded with the simple average of the first n valid values (the usual start). A missing
  // value leaves the average out for that bar and it picks up again from the last valid reading.
  function ema(values, n) {
    const N = values.length, out = new Array(N).fill(null);
    if (!(n > 0) || N < n) return out;
    const a = 2 / (n + 1);
    let run = 0, sum = 0, prev = null;
    for (let i = 0; i < N; i++) {
      const v = values[i];
      if (prev == null) {
        if (!has(v)) { run = 0; sum = 0; continue; }
        run++; sum += v;
        if (run === n) { prev = sum / n; out[i] = prev; }
      } else if (has(v)) {
        prev = a * v + (1 - a) * prev;
        out[i] = prev;
      }
    }
    return out;
  }

  // Wilder's RSI: the first average gain and loss are simple averages of the first n changes, then smoothed. Flat
  // stretches read 50, all gains 100 and all losses 0. A gap restarts the warm-up.
  function rsi(closes, n = 14) {
    const N = closes.length, out = new Array(N).fill(null);
    if (!(n > 0) || N <= n) return out;
    let run = 0, gainSum = 0, lossSum = 0, avgG = null, avgL = null;
    for (let i = 1; i < N; i++) {
      const p = closes[i - 1], q = closes[i];
      if (!has(p) || !has(q)) { run = 0; gainSum = 0; lossSum = 0; avgG = null; avgL = null; continue; }
      const d = q - p, g = d > 0 ? d : 0, l = d < 0 ? -d : 0;
      if (avgG == null) {
        run++; gainSum += g; lossSum += l;
        if (run === n) {
          avgG = gainSum / n; avgL = lossSum / n;
          out[i] = avgL === 0 ? (avgG === 0 ? 50 : 100) : 100 - 100 / (1 + avgG / avgL);
        }
      } else {
        avgG = (avgG * (n - 1) + g) / n;
        avgL = (avgL * (n - 1) + l) / n;
        out[i] = avgL === 0 ? (avgG === 0 ? 50 : 100) : 100 - 100 / (1 + avgG / avgL);
      }
    }
    return out;
  }

  // MACD: the fast EMA less the slow EMA, a signal EMA of that line, and the gap (histogram)
  function macd(closes, fast = 12, slow = 26, signalN = 9) {
    const N = closes.length;
    const f = ema(closes, fast), s = ema(closes, slow);
    const line = new Array(N).fill(null), signal = new Array(N).fill(null), histogram = new Array(N).fill(null);
    let first = -1;
    for (let i = 0; i < N; i++) if (has(f[i]) && has(s[i])) { line[i] = f[i] - s[i]; if (first < 0) first = i; }
    if (first < 0) return {line, signal, histogram};
    const raw = line.slice(first);
    const sig = ema(raw, signalN);
    for (let j = 0; j < raw.length; j++) if (has(sig[j])) {
      const i = first + j;
      signal[i] = sig[j];
      histogram[i] = raw[j] - sig[j];
    }
    return {line, signal, histogram};
  }

  // Bollinger bands: an n-day average with bands k population standard deviations either side; %B is the close's place
  // between them (null when the band has no width)
  function bollinger(closes, n = 20, k = 2) {
    const N = closes.length, middle = new Array(N).fill(null);
    const upper = new Array(N).fill(null), lower = new Array(N).fill(null), pctB = new Array(N).fill(null);
    if (!(n > 0)) return {middle, upper, lower, pctB};
    for (let i = n - 1; i < N; i++) {
      let sum = 0, ok = true;
      for (let j = i - n + 1; j <= i; j++) { const x = closes[j]; if (!has(x)) { ok = false; break; } sum += x; }
      if (!ok) continue;
      const m = sum / n;
      let ss = 0;
      for (let j = i - n + 1; j <= i; j++) ss += (closes[j] - m) ** 2;
      const sd = Math.sqrt(ss / n);
      middle[i] = m; upper[i] = m + k * sd; lower[i] = m - k * sd;
      if (upper[i] > lower[i]) pctB[i] = (closes[i] - lower[i]) / (upper[i] - lower[i]);
    }
    return {middle, upper, lower, pctB};
  }

  // stochastic oscillator: where the close sits in the n-day high-to-low range, and a d-day average of that
  function stochastic(high, low, close, n = 14, d = 3) {
    const N = close.length, k = new Array(N).fill(null), dLine = new Array(N).fill(null);
    if (!(n > 0) || !(d > 0)) return {k, d: dLine};
    for (let i = n - 1; i < N; i++) {
      let hh = -Infinity, ll = Infinity, ok = true;
      for (let j = i - n + 1; j <= i; j++) {
        if (!has(high[j]) || !has(low[j])) { ok = false; break; }
        if (high[j] > hh) hh = high[j];
        if (low[j] < ll) ll = low[j];
      }
      if (!ok || !has(close[i]) || !(hh > ll)) continue;
      k[i] = 100 * (close[i] - ll) / (hh - ll);
    }
    for (let i = n - 1 + d - 1; i < N; i++) {
      let sum = 0, ok = true;
      for (let j = i - d + 1; j <= i; j++) { if (!has(k[j])) { ok = false; break; } sum += k[j]; }
      if (ok) dLine[i] = sum / d;
    }
    return {k, d: dLine};
  }

  // true range: the day's high-to-low range, or the larger gap from the day before's close
  function trueRange(high, low, close) {
    const N = high.length, out = new Array(N).fill(null);
    for (let i = 0; i < N; i++) {
      const h = high[i], l = low[i];
      if (!has(h) || !has(l)) continue;
      if (i === 0) { out[i] = h - l; continue; }
      const pc = close[i - 1];
      if (!has(pc)) continue;
      out[i] = Math.max(h - l, Math.abs(h - pc), Math.abs(l - pc));
    }
    return out;
  }

  // Wilder's ATR: the first value is the simple average of the n true ranges after the first bar, then smoothed
  function atr(high, low, close, n = 14) {
    const N = high.length, tr = trueRange(high, low, close), out = new Array(N).fill(null);
    if (!(n > 0) || N < n + 1) return out;
    let run = 0, sum = 0, prev = null;
    for (let i = 1; i < N; i++) {
      const x = tr[i];
      if (prev == null) {
        if (!has(x)) { run = 0; sum = 0; continue; }
        run++; sum += x;
        if (run === n) { prev = sum / n; out[i] = prev; }
      } else if (has(x)) {
        prev = (prev * (n - 1) + x) / n;
        out[i] = prev;
      }
    }
    return out;
  }

  // Wilder's ADX: directional movement and true range smoothed over n days; +DI and -DI come from those, DX from the two
  // DIs, and ADX is an n-day Wilder average of DX (so it first appears at bar 2n-1)
  function adx(high, low, close, n = 14) {
    const N = high.length;
    const out = new Array(N).fill(null), plusDI = new Array(N).fill(null), minusDI = new Array(N).fill(null), dx = new Array(N).fill(null);
    if (!(n > 0) || N < n + 1) return {adx: out, plusDI, minusDI};
    const tr = new Array(N).fill(null), pdm = new Array(N).fill(null), mdm = new Array(N).fill(null);
    for (let i = 1; i < N; i++) {
      const h = high[i], l = low[i], ph = high[i - 1], pl = low[i - 1], pc = close[i - 1];
      if (!(has(h) && has(l) && has(ph) && has(pl) && has(pc))) continue;
      const up = h - ph, down = pl - l;
      pdm[i] = up > down && up > 0 ? up : 0;
      mdm[i] = down > up && down > 0 ? down : 0;
      tr[i] = Math.max(h - l, Math.abs(h - pc), Math.abs(l - pc));
    }
    let sTR = 0, sP = 0, sM = 0, run = 0, seeded = false;
    const put = i => {
      if (!(sTR > 0)) return;
      const p = 100 * sP / sTR, m = 100 * sM / sTR;
      plusDI[i] = p; minusDI[i] = m;
      dx[i] = p + m > 0 ? 100 * Math.abs(p - m) / (p + m) : 0;
    };
    for (let i = 1; i < N; i++) {
      if (tr[i] == null || pdm[i] == null || mdm[i] == null) {
        if (!seeded) { sTR = 0; sP = 0; sM = 0; run = 0; }
        continue;
      }
      if (!seeded) {
        sTR += tr[i]; sP += pdm[i]; sM += mdm[i]; run++;
        if (run === n) { seeded = true; put(i); }
      } else {
        sTR = sTR - sTR / n + tr[i];
        sP = sP - sP / n + pdm[i];
        sM = sM - sM / n + mdm[i];
        put(i);
      }
    }
    if (!seeded) return {adx: out, plusDI, minusDI};
    let sumDX = 0, runDX = 0, prev = null;
    for (let i = 0; i < N; i++) {
      if (!has(dx[i])) {
        if (prev == null) { sumDX = 0; runDX = 0; }
        continue;
      }
      if (prev == null) {
        sumDX += dx[i]; runDX++;
        if (runDX === n) { prev = sumDX / n; out[i] = prev; }
      } else {
        prev = (prev * (n - 1) + dx[i]) / n;
        out[i] = prev;
      }
    }
    return {adx: out, plusDI, minusDI};
  }

  // the latest day's volume against the average of the last n days
  function volumeRatio(volume, n = 50) {
    const N = volume.length;
    if (!(n > 0) || N < n || !has(volume[N - 1]) || volume[N - 1] < 0) return null;
    let sum = 0, count = 0;
    for (let i = N - n; i < N; i++) {
      const v = volume[i];
      if (has(v) && v >= 0) { sum += v; count++; }
    }
    if (!count || !(sum > 0)) return null;
    return volume[N - 1] / (sum / count);
  }

  // where the close sits between the lowest low and highest high of the last n bars (or since listing when there are
  // fewer), with the bar numbers of that high and low
  function rangePosition(high, low, close, n = 252) {
    const N = close.length;
    if (N < 2) return {high: null, low: null, position: null, days: N, highIndex: null, lowIndex: null};
    const start = Math.max(0, N - n);
    let hi = -Infinity, lo = Infinity, hiI = -1, loI = -1;
    for (let i = start; i < N; i++) {
      if (has(high[i]) && high[i] > hi) { hi = high[i]; hiI = i; }
      if (has(low[i]) && low[i] < lo) { lo = low[i]; loI = i; }
    }
    if (hiI < 0 || loI < 0) return {high: null, low: null, position: null, days: N - start, highIndex: null, lowIndex: null};
    const c = close[N - 1];
    return {high: hi, low: lo, position: has(c) && hi > lo ? (c - lo) / (hi - lo) : null, days: N - start, highIndex: hiI, lowIndex: loI};
  }

  // rolling volume-weighted average price of the typical price (high + low + close) / 3 over n days; missing volume or
  // prices are skipped, and a window with no volume has no value
  function vwap(high, low, close, volume, n = 20) {
    const N = close.length, out = new Array(N).fill(null);
    if (!(n > 0)) return out;
    for (let i = n - 1; i < N; i++) {
      let pv = 0, vv = 0, any = false;
      for (let j = i - n + 1; j <= i; j++) {
        const h = high[j], l = low[j], c = close[j], v = volume[j];
        if (!has(h) || !has(l) || !has(c) || !has(v) || v < 0) continue;
        const tp = (h + l + c) / 3;
        pv += tp * v; vv += v; any = true;
      }
      if (any && vv > 0) out[i] = pv / vv;
    }
    return out;
  }

  // on-balance volume: adds the day's volume when the close rises, subtracts it when the close falls
  function obv(close, volume) {
    const N = close.length, out = new Array(N).fill(null);
    let acc = 0, started = false;
    for (let i = 0; i < N; i++) {
      const c = close[i];
      if (!has(c)) continue;
      if (!started) { started = true; acc = 0; out[i] = 0; continue; }
      if (has(close[i - 1]) && has(volume[i]) && volume[i] >= 0) {
        if (c > close[i - 1]) acc += volume[i];
        else if (c < close[i - 1]) acc -= volume[i];
      }
      out[i] = acc;
    }
    return out;
  }

  // the change in on-balance volume over the last n bars, measured in days of average volume
  function obvTrend(close, volume, n = 20) {
    if (!(n > 0) || close.length < n + 1) return null;
    return obvTrendFrom(obv(close, volume), volume, n);
  }
  function obvTrendFrom(o, volume, n = 20) {
    const N = o.length;
    if (!(n > 0) || N < n + 1) return null;
    const a = o[N - 1], b = o[N - 1 - n];
    if (!has(a) || !has(b)) return null;
    let sum = 0, count = 0;
    for (let i = N - n; i < N; i++) {
      const v = volume[i];
      if (has(v) && v >= 0) { sum += v; count++; }
    }
    if (!count || !(sum > 0)) return null;
    const average = sum / count, change = a - b;
    return {change, days: change / average, average};
  }

  // 50-day against 200-day averages: where it stands, the last golden or death cross and whether the 200-day is rising
  function maStructure(closes, shortN = 50, longN = 200, slopeN = 20) {
    return structureFrom(sma(closes, shortN), sma(closes, longN), slopeN, closes.length);
  }
  function structureFrom(s, l, slopeN = 20, N = s.length) {
    const out = {sma50: null, sma200: null, position: null, lastCross: null, daysSinceCross: null, crossIndex: null, crossDate: null,
                 slope: null, slopePct: null};
    if (!N) return out;
    const last = N - 1;
    if (has(s[last])) out.sma50 = s[last];
    if (has(l[last])) out.sma200 = l[last];
    if (!has(out.sma50) || !has(out.sma200)) return out;
    const diff = out.sma50 - out.sma200;
    out.position = diff > 0 ? "above" : diff < 0 ? "below" : "level";
    let prevSign = 0, crossIdx = -1, crossSign = 0;
    for (let i = 0; i < N; i++) {
      if (!has(s[i]) || !has(l[i])) continue;
      const d = s[i] - l[i], sign = d > 0 ? 1 : d < 0 ? -1 : 0;
      if (sign === 0) continue;
      if (prevSign !== 0 && sign !== prevSign) { crossIdx = i; crossSign = sign; }
      prevSign = sign;
    }
    if (crossIdx >= 0) {
      out.lastCross = crossSign > 0 ? "golden" : "death";
      out.crossIndex = crossIdx;
      out.daysSinceCross = last - crossIdx;
    }
    if (slopeN > 0 && last - slopeN >= 0 && has(l[last - slopeN]) && l[last - slopeN] > 0) {
      out.slope = l[last] - l[last - slopeN];
      out.slopePct = l[last] / l[last - slopeN] - 1;
    }
    return out;
  }

  // classic and Fibonacci pivot levels for one period's high, low and close
  function pivotLevels(high, low, close) {
    if (!has(high) || !has(low) || !has(close)) return null;
    const p = (high + low + close) / 3, r = high - low;
    const classic = {p, r1: 2 * p - low, r2: p + r, r3: high + 2 * (p - low), s1: 2 * p - high, s2: p - r, s3: low - 2 * (high - p)};
    const fib = {p, r1: p + .382 * r, r2: p + .618 * r, r3: p + r, s1: p - .382 * r, s2: p - .618 * r, s3: p - r};
    return {classic, fib, high, low, close, range: r};
  }
  const isoDow = d => new Date(d + "T00:00:00Z").getUTCDay();
  function lastWeekdayOfMonth(y, m) {
    const d = new Date(Date.UTC(y, m, 0));
    while (d.getUTCDay() === 0 || d.getUTCDay() === 6) d.setUTCDate(d.getUTCDate() - 1);
    return d.toISOString().slice(0, 10);
  }
  function weekKey(d) {
    const [y, m, dd] = d.split("-").map(Number);
    const t = Date.UTC(y, m - 1, dd), dow = new Date(t).getUTCDay();
    return new Date(t - ((dow + 6) % 7) * 864e5).toISOString().slice(0, 10);
  }
  // pivot levels from the latest bar (day), the last completed calendar week and the last completed calendar month
  function periodPivots(dates, high, low, close) {
    const N = Array.isArray(dates) ? dates.length : 0;
    if (!N) return {day: null, week: null, month: null};
    const days = [], weeks = new Map(), months = new Map();
    const add = (map, key, date, h, l, c) => {
      const p = map.get(key);
      if (!p) map.set(key, {key, date, high: h, low: l, close: c, bars: 1});
      else { if (h > p.high) p.high = h; if (l < p.low) p.low = l; p.close = c; p.date = date; p.bars++; }
    };
    for (let i = 0; i < N; i++) {
      const d = dates[i], h = high[i], l = low[i], c = close[i];
      if (typeof d !== "string" || d.length < 10 || !has(h) || !has(l) || !has(c)) continue;
      days.push({date: d, high: h, low: l, close: c, bars: 1});
      add(weeks, weekKey(d), d, h, l, c);
      add(months, d.slice(0, 7), d, h, l, c);
    }
    if (!days.length) return {day: null, week: null, month: null};
    const last = days[days.length - 1];
    const pack = p => p ? {...p, ...pivotLevels(p.high, p.low, p.close)} : null;
    const pick = (map, cmp) => { let chosen = null; for (const p of map.values()) if (cmp(p.key)) chosen = p; return chosen; };
    const wk = weekKey(last.date), weekDone = isoDow(last.date) === 5;
    const mk = last.date.slice(0, 7), monthDone = last.date === lastWeekdayOfMonth(+mk.slice(0, 4), +mk.slice(5, 7));
    return {
      day: pack(last),
      week: pack(pick(weeks, k => weekDone ? k <= wk : k < wk)),
      month: pack(pick(months, k => monthDone ? k <= mk : k < mk)),
    };
  }

  // calendar month shift, clamping the day to the end of the target month (31 Mar less one month is 28/29 Feb)
  function shiftMonths(iso, months) {
    const y = +iso.slice(0, 4), m = +iso.slice(5, 7), d = +iso.slice(8, 10);
    const total = y * 12 + (m - 1) - months;
    const ny = Math.floor(total / 12), nm = ((total % 12) + 12) % 12;
    const dim = new Date(Date.UTC(ny, nm + 1, 0)).getUTCDate();
    const nd = Math.min(d, dim);
    return `${String(ny).padStart(4, "0")}-${String(nm + 1).padStart(2, "0")}-${String(nd).padStart(2, "0")}`;
  }

  // stock against a benchmark: exact dates present in both, ratio = stock close / benchmark close, and returns over 1, 3,
  // 6 and 12 months from the latest aligned date (nearest aligned date on or before the calendar target)
  function relativeStrength(stockDates, stockClose, benchDates, benchClose) {
    const byDate = new Map();
    for (let i = 0; i < benchDates.length; i++) if (has(benchClose[i]) && benchClose[i] > 0) byDate.set(benchDates[i], benchClose[i]);
    const dates = [], stock = [], bench = [], ratio = [];
    for (let i = 0; i < stockDates.length; i++) {
      const d = stockDates[i], c = stockClose[i], b = byDate.get(d);
      if (has(c) && c > 0 && has(b)) { dates.push(d); stock.push(c); bench.push(b); ratio.push(c / b); }
    }
    const out = {dates, stock, bench, ratio, lastDate: dates.length ? dates[dates.length - 1] : null, periods: [], returns: {}};
    if (dates.length < 2) return out;
    const last = dates.length - 1, end = dates[last];
    for (const months of [1, 3, 6, 12]) {
      const target = shiftMonths(end, months);
      let lo = 0, hi = last, idx = -1;
      while (lo <= hi) { const mid = (lo + hi) >> 1; if (dates[mid] <= target) { idx = mid; lo = mid + 1; } else hi = mid - 1; }
      let r = {months, target, startDate: null, stock: null, bench: null, relative: null};
      if (idx >= 0) {
        const sr = stock[last] / stock[idx] - 1, br = bench[last] / bench[idx] - 1;
        r = {months, target, startDate: dates[idx], stock: sr, bench: br, relative: sr - br};
      }
      out.periods.push(r); out.returns[months] = r;
    }
    return out;
  }

  // everything the screen shows, worked out in one pass over the bars; arrays stay aligned to the bars, null for warm-up
  function analyse(b) {
    const c = b.c || [], h = b.h || c, l = b.l || c, v = b.v || [], dates = Array.isArray(b.date) ? b.date : null, N = c.length;
    const series = {
      sma: {20: sma(c, 20), 50: sma(c, 50), 100: sma(c, 100), 200: sma(c, 200)},
      rsi: rsi(c, 14),
      macd: macd(c, 12, 26, 9),
      boll: bollinger(c, 20, 2),
      stoch: stochastic(h, l, c, 14, 3),
      atr: atr(h, l, c, 14),
      adx: adx(h, l, c, 14),
      vwap: vwap(h, l, c, v, 20),
      obv: obv(c, v),
    };
    const last = a => N && has(a[N - 1]) ? a[N - 1] : null;
    const lastDate = dates && dates.length ? dates[N - 1] : null;
    const atrVal = last(series.atr), close = last(c);
    const rp = rangePosition(h, l, c, 252);
    const range = {
      ...rp,
      highDate: dates && rp.highIndex != null ? dates[rp.highIndex] : null,
      lowDate: dates && rp.lowIndex != null ? dates[rp.lowIndex] : null,
    };
    range.toHigh = has(range.high) && has(close) && range.high > 0 ? close / range.high - 1 : null;
    range.fromLow = has(range.low) && has(close) && range.low > 0 ? close / range.low - 1 : null;
    range.span = has(range.high) && has(range.low) && range.low > 0 ? range.high / range.low - 1 : null;
    const structure = structureFrom(series.sma[50], series.sma[200], 20, N);
    if (structure.crossIndex != null && dates && dates[structure.crossIndex]) structure.crossDate = dates[structure.crossIndex];
    const vwapVal = last(series.vwap);
    return {
      n: N, date: lastDate, close, volume: last(v),
      sma: {20: last(series.sma[20]), 50: last(series.sma[50]), 100: last(series.sma[100]), 200: last(series.sma[200])},
      structure,
      rsi: last(series.rsi),
      macd: {line: last(series.macd.line), signal: last(series.macd.signal), histogram: last(series.macd.histogram)},
      boll: {middle: last(series.boll.middle), upper: last(series.boll.upper), lower: last(series.boll.lower), pctB: last(series.boll.pctB)},
      stoch: {k: last(series.stoch.k), d: last(series.stoch.d)},
      atr: atrVal, atrPct: has(atrVal) && close > 0 ? atrVal / close : null,
      adx: last(series.adx.adx), plusDI: last(series.adx.plusDI), minusDI: last(series.adx.minusDI),
      volumeRatio: volumeRatio(v, 50),
      vwap: vwapVal, vwapPct: has(vwapVal) && close > 0 && vwapVal > 0 ? close / vwapVal - 1 : null,
      obv: {value: last(series.obv), trend: obvTrendFrom(series.obv, v, 20)},
      range,
      pivots: dates && dates.length ? periodPivots(dates, h, l, c) : null,
      series,
    };
  }

  // the conditions the summary counts, each with the plain words of what leans which way
  function conditions(A, rel6 = null) {
    const list = [];
    const add = (key, diff, upName, downName, flatName) => {
      if (!has(diff)) return;
      const lean = diff > 0 ? 1 : diff < 0 ? -1 : 0;
      list.push({key, lean, name: lean > 0 ? upName : lean < 0 ? downName : flatName});
    };
    if (has(A.close)) for (const n of [20, 50, 100, 200]) if (has(A.sma[n]))
      add(`sma${n}`, A.close - A.sma[n], `Price above its ${n}-day average`, `Price below its ${n}-day average`, `Price at its ${n}-day average`);
    if (has(A.sma[50]) && has(A.sma[200]))
      add("ma50_200", A.sma[50] - A.sma[200], "50-day average above the 200-day average", "50-day average below the 200-day average", "50-day average level with the 200-day average");
    if (has(A.rsi)) add("rsi", A.rsi - 50, "RSI above 50", "RSI below 50", "RSI at 50");
    if (has(A.macd.line) && has(A.macd.signal)) add("macd", A.macd.line - A.macd.signal, "MACD line above its signal", "MACD line below its signal", "MACD line at its signal");
    if (has(A.stoch.k) && has(A.stoch.d)) add("stoch", A.stoch.k - A.stoch.d, "Stochastic K above D", "Stochastic K below D", "Stochastic K at D");
    if (has(A.plusDI) && has(A.minusDI)) add("di", A.plusDI - A.minusDI, "Up moves stronger than down moves (+DI above −DI)", "Down moves stronger than up moves (−DI above +DI)", "Up and down moves balanced");
    if (has(A.vwap) && has(A.close)) add("vwap", A.close - A.vwap, "Price above its 20-day volume-weighted average", "Price below its 20-day volume-weighted average", "Price at its 20-day volume-weighted average");
    if (A.obv && A.obv.trend && has(A.obv.trend.change)) add("obv", A.obv.trend.change, "On-balance volume rising over 20 days", "On-balance volume falling over 20 days", "On-balance volume unchanged over 20 days");
    if (has(rel6)) add("rel", rel6, "Ahead of the S&P 500 over 6 months", "Behind the S&P 500 over 6 months", "Level with the S&P 500 over 6 months");
    const up = list.filter(x => x.lean > 0).length, down = list.filter(x => x.lean < 0).length;
    return {up, down, flat: list.length - up - down, total: list.length, list};
  }

  const math = {sma, ema, rsi, macd, bollinger, stochastic, trueRange, atr, adx, volumeRatio, rangePosition, vwap, obv, obvTrend,
    maStructure, pivotLevels, periodPivots, shiftMonths, relativeStrength, analyse, conditions};

  // ---- the screen (browser only)
  const bars = new Map();
  function decode(j) {
    let ms = Date.parse(j.d0 + "T00:00:00Z"); const date = [];
    for (const g of j.d) { ms += g * 864e5; date.push(new Date(ms).toISOString().slice(0, 10)); }
    return {date, o: j.o, h: j.h, l: j.l, c: j.c, u: j.u, v: j.v};
  }
  const load = t => bars.get(t) || bars.set(t, fetch(`stock-data/ohlc/${encodeURIComponent(t)}.json`).then(r => { if (!r.ok) throw new Error(r.status); return r.json(); }).then(decode).catch(e => { bars.delete(t); throw e; })).get(t);
  const money = v => "$" + num(v);
  const signedNum = (v, d = 1) => has(v) ? (v > 0 ? "+" : "") + num(v, d) : "–";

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

  function pivotTable(P) {
    const levels = ["s3", "s2", "s1", "p", "r1", "r2", "r3"];
    const names = [["day", "Day (latest bar)"], ["week", "Week (last completed)"], ["month", "Month (last completed)"]];
    const rows = [];
    for (const [k, name] of names) {
      const p = P && P[k];
      if (!p || !p.classic || !p.fib) continue;
      rows.push(h("tr", {},
        h("td", {class: "l", rowspan: 2}, name),
        h("td", {class: "l"}, "Classic"),
        ...levels.map(x => h("td", {}, money(p.classic[x])))));
      rows.push(h("tr", {},
        h("td", {class: "l"}, "Fibonacci"),
        ...levels.map(x => h("td", {}, money(p.fib[x])))));
    }
    return table(["Period", "Method", "Support 3", "Support 2", "Support 1", "Pivot", "Resistance 1", "Resistance 2", "Resistance 3"], rows);
  }

  function draw(B, S) {
    const N = B.c.length;
    if (N < 2) return [h("h2", {}, "Technicals"), h("p", {class: "muted"}, "Too little price history to work out technicals.")];
    const RS = S && S.date && S.date.length ? math.relativeStrength(B.date, B.c, S.date, S.c) : null;
    const rel6 = RS && RS.returns[6] ? RS.returns[6].relative : null;
    const A = math.analyse(B), R = math.conditions(A, rel6), out = [];
    const lab = z => MON[+z.slice(5, 7) - 1] + " " + z.slice(2, 4);
    out.push(h("h2", {}, title(A, R)));

    const st = A.structure, r12 = RS && RS.returns[12] ? RS.returns[12].relative : null;
    let maTileVal = "–", maTileLbl = "50-day against 200-day average";
    if (has(st.sma50) && has(st.sma200)) {
      const gap = st.sma50 / st.sma200 - 1;
      maTileVal = sgn(gap);
      const where = st.position === "above" ? "50-day average above the 200-day" : st.position === "below" ? "50-day average below the 200-day" : "50-day and 200-day averages level";
      let cross = "";
      if (st.lastCross && has(st.daysSinceCross)) {
        const d = st.daysSinceCross;
        cross = `; ${st.lastCross} cross ${d === 0 ? "today" : d === 1 ? "1 trading day ago" : `${d} trading days ago`}`;
      }
      maTileLbl = where + cross;
    }
    out.push(h("div", {class: "tiles tech-tiles"},
      tile(money(A.close), `close on ${day(A.date)}`),
      R.total ? tile(`${R.up} of ${R.total}`, `conditions lean up${R.down ? `, ${R.down} lean down` : ""}`) : "",
      tile(has(A.rsi) ? num(A.rsi, 1) : "–", "RSI (14 days)"),
      tile(has(A.adx) ? num(A.adx, 1) : "–", "trend strength (ADX, 14 days)"),
      tile(has(A.atrPct) ? pct(A.atrPct, 1) : "–", "average daily range (ATR, 14 days)"),
      tile(has(A.volumeRatio) ? mult(A.volumeRatio, 2) : "–", "volume against its 50-day average"),
      tile(maTileVal, maTileLbl),
      tile(has(r12) ? pts(r12) : "–", "price move less the S&P 500 over 12 months")));

    // which of the conditions lean each way, in words
    if (R.list && R.list.length) {
      const side = lean => R.list.filter(x => x.lean === lean).map(x => x.name);
      const condBox = (heading, items, cls) => h("div", {class: "box"},
        h("h3", {class: cls || null}, heading),
        items.length ? h("ul", {}, items.map(x => h("li", {}, x))) : h("p", {class: "muted"}, "None."));
      const boxes = [condBox(`Leaning up (${R.up})`, side(1), "up"), condBox(`Leaning down (${R.down})`, side(-1), "down")];
      if (R.flat) boxes.push(condBox(`Level (${R.flat})`, side(0)));
      out.push(h("div", {class: "two"}, boxes));
    }

    const smaRow = n => {
      const m = A.sma[n];
      if (!has(m)) return [h("td", {class: "l"}, `Price vs ${n}-day average`), "–", h("td", {class: "w l"}, `Not enough history (needs ${n} days).`)];
      const d = A.close / m - 1;
      const read = Math.abs(d) < .0005 ? `Price is about level with its ${n}-day average of ${money(m)}.` : `Price is ${pct(Math.abs(d), 1)} ${d > 0 ? "above" : "below"} its ${n}-day average of ${money(m)}.`;
      return [h("td", {class: "l"}, `Price vs ${n}-day average`), h("td", {class: tone(d)}, sgn(d)), h("td", {class: "w l"}, read)];
    };

    let structVal = "–", structRead = "Not enough history (needs 200 days).";
    if (has(st.sma50) && has(st.sma200)) {
      const gap = st.sma50 / st.sma200 - 1;
      const posWord = st.position === "above" ? "Above" : st.position === "below" ? "Below" : "Level";
      structVal = `${posWord}, ${sgn(gap)}`;
      let read = st.position === "above" ? `The 50-day average of ${money(st.sma50)} is above the 200-day average of ${money(st.sma200)}.`
        : st.position === "below" ? `The 50-day average of ${money(st.sma50)} is below the 200-day average of ${money(st.sma200)}.`
        : `The 50-day and 200-day averages are level at ${money(st.sma200)}.`;
      if (st.lastCross && has(st.daysSinceCross)) {
        const d = st.daysSinceCross;
        read += ` The last cross was a ${st.lastCross} cross ${d === 0 ? "today" : d === 1 ? "1 trading day ago" : `${d} trading days ago`}${st.crossDate ? ` (${day(st.crossDate)})` : ""}.`;
      } else read += " No cross between the two averages in the history on file.";
      if (has(st.slopePct)) read += ` The 200-day average is ${Math.abs(st.slopePct) < 5e-4 ? "flat" : st.slopePct > 0 ? `rising ${pct(Math.abs(st.slopePct), 1)}` : `falling ${pct(Math.abs(st.slopePct), 1)}`} over the last 20 trading days.`;
      else read += " Not enough history to measure the 200-day average's 20-day slope.";
      structRead = read;
    }

    const rp = A.range;
    let rangeLabel = "52-week range position", rangeVal = "–", rangeRead = "Not enough history.";
    if (has(rp.position)) {
      const yr = rp.days >= 252;
      rangeLabel = yr ? "52-week range position" : `Range position since listing (${rp.days} days)`;
      rangeVal = pct(rp.position, 0) + " of range";
      const part = rp.position >= .9 ? "near the top" : rp.position >= .6 ? "in the upper part" : rp.position > .4 ? "in the middle" : rp.position > .1 ? "in the lower part" : "near the bottom";
      const loTxt = rp.lowDate ? ` on ${day(rp.lowDate)}` : "", hiTxt = rp.highDate ? ` on ${day(rp.highDate)}` : "";
      rangeRead = `Price is ${part} of its ${yr ? "52-week" : `${rp.days}-day`} range of ${money(rp.low)}${loTxt} to ${money(rp.high)}${hiTxt}`;
      if (has(rp.toHigh) || has(rp.fromLow)) {
        const bits = [];
        if (has(rp.toHigh)) bits.push(`${pct(Math.abs(rp.toHigh), 1)} below the high`);
        if (has(rp.fromLow)) bits.push(`${pct(rp.fromLow, 1)} above the low`);
        rangeRead += `; price is ${bits.join(" and ")}`;
      }
      rangeRead += ".";
      if (has(rp.span)) rangeRead += ` The high is ${pct(rp.span, 0)} above the low.`;
    } else if (N >= 2 && rp.high != null && rp.low != null && rp.high === rp.low) rangeRead = `The range is a single level of ${money(rp.high)}.`;
    else if (N >= 2) rangeRead = "The price has not moved across a range yet.";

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
    const bollRead = !hasBoll ? (!has(BL.middle) ? "Not enough history (needs 20 days)." : "The upper and lower bands meet: the price has not varied over the last 20 days.")
      : BL.pctB > 1 ? "Above the upper band: stretched above its 20-day average."
      : BL.pctB >= .8 ? "Near the upper band: stretched above its 20-day average."
      : BL.pctB >= .5 ? "In the upper half of the band."
      : BL.pctB > .2 ? "In the lower half of the band."
      : BL.pctB >= 0 ? "Near the lower band: stretched below its 20-day average."
      : "Below the lower band: stretched below its 20-day average.";

    const S_ = A.stoch, hasSt = has(S_.k) && has(S_.d);
    const stVal = hasSt ? `K ${num(S_.k, 1)}, D ${num(S_.d, 1)}` : "–";
    const stRead = !hasSt ? (N < 16 ? "Not enough history (needs 16 days)." : !has(S_.k) ? "The 14-day high and low are the same, so there is no range to place the close in." : "Not enough valid bars to smooth K over three days.")
      : S_.k >= 80 ? "80 or more: near the top of its 14-day range."
      : S_.k <= 20 ? "20 or less: near the bottom of its 14-day range."
      : S_.k > S_.d ? "In the middle of its 14-day range, K above D."
      : S_.k < S_.d ? "In the middle of its 14-day range, K below D."
      : "K and D are level.";

    const atrVal = has(A.atrPct) ? pct(A.atrPct, 1) : "–";
    const atrRead = has(A.atr) && has(A.atrPct) ? `A typical day's range is about ${money(A.atr)} (${pct(A.atrPct, 1)} of the price).` : "Not enough history (needs 15 days).";

    const adxVal = has(A.adx) ? num(A.adx, 1) : "–";
    let adxRead = "Not enough history (needs 28 days).";
    if (has(A.adx)) {
      adxRead = A.adx >= 50 ? "50 or more: a very strong trend" : A.adx >= 25 ? "25 or more: a strong trend" : A.adx >= 20 ? "20 to 25: a trend is forming" : "Below 20: no clear trend";
      if (A.adx >= 20 && has(A.plusDI) && has(A.minusDI) && A.plusDI !== A.minusDI) adxRead += `, leaning ${A.plusDI > A.minusDI ? "up" : "down"}`;
      adxRead += ".";
    } else if (N >= 28) adxRead = "Not enough range in the bars to measure a trend's strength.";

    const vr = A.volumeRatio;
    const volVal = has(vr) ? mult(vr, 2) : "–";
    const volRead = !has(A.volume) ? "No volume figure for the latest day."
      : !has(vr) ? "Not enough history (needs 50 days)."
      : Math.abs(vr - 1) < .005 ? "About equal to its 50-day average."
      : `The latest day's volume is ${pct(Math.abs(vr - 1), 0)} ${vr > 1 ? "above" : "below"} its 50-day average.`;

    const hasVwap = has(A.vwap) && has(A.vwapPct);
    const vwapVal = hasVwap ? sgn(A.vwapPct) : "–";
    const vwapRead = !hasVwap ? "Not enough history (needs 20 days of price and volume)."
      : Math.abs(A.vwapPct) < .0005 ? `Price is about level with its 20-day volume-weighted average of ${money(A.vwap)}.`
      : `The 20-day volume-weighted average price is ${money(A.vwap)}; the close is ${pct(Math.abs(A.vwapPct), 1)} ${A.vwapPct > 0 ? "above" : "below"} it.`;

    const ob = A.obv && A.obv.trend;
    const obvVal = ob ? `${signedNum(ob.days, 1)} days' volume` : "–";
    const obvRead = !ob ? "Not enough history (needs 21 days of price and volume)."
      : ob.change > 0 ? `Over the last 20 days, up days added more volume than down days removed: net ${signedNum(ob.days, 1)} days of average volume.`
      : ob.change < 0 ? `Over the last 20 days, down days removed more volume than up days added: net ${signedNum(ob.days, 1)} days of average volume.`
      : "Up-day and down-day volume balanced over the last 20 days.";

    out.push(table(["Indicator", "Value", "What it shows"], [
      smaRow(20), smaRow(50), smaRow(100), smaRow(200),
      [h("td", {class: "l"}, "50-day vs 200-day average"), h("td", {class: tone(st.position === "above" ? 1 : st.position === "below" ? -1 : null)}, structVal), h("td", {class: "w l"}, structRead)],
      [h("td", {class: "l"}, rangeLabel), rangeVal, h("td", {class: "w l"}, rangeRead)],
      [h("td", {class: "l"}, "RSI (14 days)"), rsiVal, h("td", {class: "w l"}, rsiRead)],
      [h("td", {class: "l"}, "MACD (12, 26, 9)"), macdVal, h("td", {class: "w l"}, macdRead)],
      [h("td", {class: "l"}, "Bollinger bands (20 days, two standard deviations)"), bollVal, h("td", {class: "w l"}, bollRead)],
      [h("td", {class: "l"}, "Stochastic (14 days, 3-day smoothing)"), stVal, h("td", {class: "w l"}, stRead)],
      [h("td", {class: "l"}, "ATR (14 days)"), atrVal, h("td", {class: "w l"}, atrRead)],
      [h("td", {class: "l"}, "Trend strength (ADX, 14 days)"), adxVal, h("td", {class: "w l"}, adxRead)],
      [h("td", {class: "l"}, "Volume vs 50-day average"), volVal, h("td", {class: "w l"}, volRead)],
      [h("td", {class: "l"}, "Price vs 20-day volume-weighted average"), h("td", {class: hasVwap ? tone(A.vwapPct) : ""}, vwapVal), h("td", {class: "w l"}, vwapRead)],
      [h("td", {class: "l"}, "On-balance volume, last 20 days"), obvVal, h("td", {class: "w l"}, obvRead)],
    ]));

    // relative strength: ratio series re-based to 100 over up to two years, and returns over 1, 3, 6 and 12 months
    const rsSub = "Is the stock ahead of the S&P 500? The line is the stock's price divided by the index, set to 100 at the start; rising means it is ahead.";
    let rsBody, relBody;
    if (RS && RS.dates.length >= 2) {
      const cutoff = math.shiftMonths(RS.lastDate, 24);
      let start = RS.dates.findIndex(d => d >= cutoff);
      if (start < 0) start = 0;
      const x = RS.dates.slice(start), base = RS.ratio[start];
      const vals = RS.ratio.slice(start).map(v => 100 * v / base);
      rsBody = chart({x, lab, full: day, series: [{name: "Stock vs S&P 500", v: vals, col: S1}], ref: ["Start", 100],
        fmt: v => num(v, 0), tip: v => num(v, 1), w: 560, h: 230, name: "Stock price divided by the S&P 500, set to 100 at the start"});
    } else {
      rsBody = h("p", {class: "muted small"}, "Not enough matching price history with the S&P 500 to draw this yet.");
    }
    if (RS && RS.dates.length) {
      const P = {1: "1 month", 3: "3 months", 6: "6 months", 12: "12 months"};
      relBody = table(["Period", "Stock", "S&P 500", "Stock less S&P 500"], [1, 3, 6, 12].map(m => {
        const r = RS.returns[m];
        return [P[m], sgn(r && r.stock), sgn(r && r.bench), h("td", {class: r ? tone(r.relative) : ""}, r ? pts(r.relative) : "–")];
      }));
    } else {
      relBody = h("p", {class: "muted small"}, "No matching S&P 500 price history on file.");
    }
    const relSub = RS && RS.lastDate ? `Stock price move less the S&P 500's, in percentage points, to ${day(RS.lastDate)}.` : "Stock price move less the S&P 500's, in percentage points, price only.";
    out.push(h("div", {class: "two"},
      box("Price relative to the S&P 500", rsSub, rsBody),
      box("Relative returns, price only", relSub, relBody)));

    if (A.pivots) {
      const any = A.pivots.day || A.pivots.week || A.pivots.month;
      out.push(h("div", {class: "box"},
        h("h3", {}, "Pivot levels from the last day, week and month"),
        h("div", {class: "muted small"}, `Arithmetic from each period's high, low and close${has(A.close) ? `; the close is ${money(A.close)}` : ""}. Day is the latest bar; week and month are the last completed calendar ones. Levels for the next period, not predictions.`),
        any ? pivotTable(A.pivots) : h("p", {class: "muted small"}, "Not enough history for pivot levels.")));
    }

    const start2 = Math.max(0, N - 504), start1 = Math.max(0, N - 252);
    const x2 = B.date.slice(start2), x1 = B.date.slice(start1), sl = (a, s) => a.slice(s);
    const rsiV = sl(A.series.rsi, start2);
    const rsiBox = box("RSI (14 days)", "How strong have recent gains been against losses? Above 70 is hot; below 30 sold heavily.",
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
      "Worked out from the split-adjusted daily high, low, close and volume. RSI compares gains with losses over 14 days; above 70 has been hot, below 30 sold heavily. MACD is the 12-day average less the 26-day, its signal a 9-day average of that line, and the bars the gap. Bollinger bands sit two standard deviations around the 20-day average. The stochastic puts the close inside its 14-day high-to-low range, smoothed over 3 days. ATR is the average daily range over 14 days. ADX measures trend strength: below 20 no clear trend, 25 or more a strong trend.",
      "The 50-day against the 200-day row shows their gap, the last golden cross (50 rising through 200) or death cross (50 falling through 200), trading days since, and the 200-day average's change over the last 20 trading days. The 52-week range uses the highest high and lowest low of the last 252 bars (or since listing), with their dates and the price's distance from each.",
      "Relative returns compare split-adjusted closing prices only, without dividends, on dates both the stock and the S&P 500 traded; the latest date both share is used, and the start of each period is the nearest shared date on or before the calendar date. The ratio chart divides the stock price by the S&P 500 and sets the start to 100. The 20-day volume-weighted average weights each day's typical price (the average of high, low and close) by volume. On-balance volume adds a day's volume when the price rises and subtracts it when it falls; the change over 20 days is shown in days of average volume.",
      "Pivot levels are arithmetic from each period's high, low and close: P is their average; classic resistance 1 and support 1 are 2P less the low or high; resistance 2 and support 2 are P plus or minus the high-low range; resistance 3 and support 3 are the high or low plus twice the distance from P. Fibonacci levels use 38.2%, 61.8% and 100% of the high-low range either side of P. Day is the latest bar; week and month are the last completed calendar week and month.",
      "The condition count includes price against the 20-, 50-, 100- and 200-day averages, the 50-day against the 200-day, RSI against 50, MACD against its signal, stochastic K against D, +DI against −DI, price against the 20-day volume-weighted average, on-balance volume over 20 days, and price against the S&P 500 over 6 months when there is enough history. A dash: not enough history."));
    return out;
  }

  // the screen: a holder now, filled once the bars are in
  function section(c) {
    const hold = h("div", {}, h("h2", {}, "Technicals"), h("p", {class: "muted"}, "Working it out from the daily prices…"));
    Promise.all([load(c.t), load("SPY").catch(() => null)]).then(([B, S]) => hold.replaceChildren(...draw(B, S)),
      () => hold.replaceChildren(h("h2", {}, "Technicals"), h("p", {class: "muted"}, "No daily prices for this company.")));
    return hold;
  }

  return {section, math};
})();
if (typeof module !== "undefined") module.exports = TECH.math;
