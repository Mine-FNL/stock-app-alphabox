// The Seasonality screen on a company's Research page: how the share price has moved by calendar month and by weekday, worked
// out in the browser from the daily bars the price chart already loads (stock-data/ohlc/<ticker>.json), so it adds no file.
// Prices are adjusted for splits, not dividends.
//   heatmap   each month's price change by calendar year and month; the month so far is marked MTD, a stale partial month PARTIAL
//   months    average, median, standard deviation, margin of error, share up, best and worst for each calendar month over 5, 10 or
//             20 years, or all; a strongest or weakest month needs at least 3 complete years
//   weekdays  average daily price change by day of the week, with the count of days
// The sums are SEASON.math, tested in node (tests/test_season_math.py).
"use strict";
const SEASON = (() => {
  // ---- the sums
  const MIN_YEARS = 3, MIN_MONTHS = MIN_YEARS * 12;
  const has = v => v != null && isFinite(v);
  const addMonths = (ym, n) => {
    const m = +ym.slice(5, 7) - 1 + n, y = +ym.slice(0, 4) + Math.floor(m / 12);
    return `${y}-${String(((m % 12) + 12) % 12 + 1).padStart(2, "0")}`;
  };
  const mean = a => a.reduce((s, v) => s + v, 0) / a.length;
  const pad2 = n => String(n).padStart(2, "0");
  const daysInMonth = (y, m) => new Date(Date.UTC(y, m, 0)).getUTCDate();

  function parseDate(s) {
    if (typeof s !== "string") return null;
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s);
    if (!m) return null;
    const y = +m[1], mo = +m[2], d = +m[3];
    if (mo < 1 || mo > 12 || d < 1 || d > daysInMonth(y, mo)) return null;
    return {y, m: mo, d, ym: `${m[1]}-${m[2]}`};
  }

  // US market holidays: enough to tell whether any trading day is left in a month (Memorial Day at May's end, Good Friday at
  // March's end, and the rest so a date is never mistaken for a trading day).
  function nthWeekday(y, m, wd, n) {
    if (n > 0) {
      const first = new Date(Date.UTC(y, m - 1, 1)).getUTCDay();
      return 1 + ((wd - first + 7) % 7) + (n - 1) * 7;
    }
    const last = daysInMonth(y, m), lastWd = new Date(Date.UTC(y, m - 1, last)).getUTCDay();
    return last - ((lastWd - wd + 7) % 7);
  }
  function easter(y) {
    const a = y % 19, b = Math.floor(y / 100), c = y % 100, d = Math.floor(b / 4), e = b % 4,
      f = Math.floor((b + 8) / 25), g = Math.floor((b - f + 1) / 3), h = (19 * a + b - d - g + 15) % 30,
      i = Math.floor(c / 4), k = c % 4, l = (32 + 2 * e + 2 * i - h - k) % 7, m = Math.floor((a + 11 * h + 22 * l) / 451),
      t = h + l - 7 * m + 114;
    return {m: Math.floor(t / 31), d: (t % 31) + 1};
  }
  const holCache = new Map();
  function holidaySet(y) {
    if (holCache.has(y)) return holCache.get(y);
    const S = new Set(), add = (m, d) => S.add(`${y}-${pad2(m)}-${pad2(d)}`);
    add(1, 1);                                               // New Year's Day
    if (new Date(Date.UTC(y, 0, 1)).getUTCDay() === 0) add(1, 2);
    add(1, nthWeekday(y, 1, 1, 3));                          // Martin Luther King Jr. Day
    add(2, nthWeekday(y, 2, 1, 3));                          // Washington's Birthday
    const E = easter(y), gf = new Date(Date.UTC(y, E.m - 1, E.d - 2));
    add(gf.getUTCMonth() + 1, gf.getUTCDate());              // Good Friday
    add(5, nthWeekday(y, 5, 1, -1));                         // Memorial Day
    if (y >= 2022) {
      const wd = new Date(Date.UTC(y, 5, 19)).getUTCDay();
      add(6, wd === 6 ? 18 : wd === 0 ? 20 : 19);            // Juneteenth
    }
    const jul = new Date(Date.UTC(y, 6, 4)).getUTCDay();
    add(7, jul === 6 ? 3 : jul === 0 ? 5 : 4);               // Independence Day
    add(9, nthWeekday(y, 9, 1, 1));                          // Labor Day
    add(11, nthWeekday(y, 11, 4, 4));                        // Thanksgiving
    const xmas = new Date(Date.UTC(y, 11, 25)).getUTCDay();
    add(12, xmas === 6 ? 24 : xmas === 0 ? 26 : 25);         // Christmas
    holCache.set(y, S);
    return S;
  }
  const isTradingDay = (y, m, d) => {
    const wd = new Date(Date.UTC(y, m - 1, d)).getUTCDay();
    return wd >= 1 && wd <= 5 && !holidaySet(y).has(`${y}-${pad2(m)}-${pad2(d)}`);
  };

  // true when trading days remain after dateStr in its calendar month, so the month's last bar is a partial month
  function incomplete(dateStr) {
    const P = parseDate(dateStr);
    if (!P) return false;
    const dim = daysInMonth(P.y, P.m);
    for (let d = P.d + 1; d <= dim; d++) if (isTradingDay(P.y, P.m, d)) return true;
    return false;
  }

  // valid daily closes, sorted by date, one per date (the last one given if a date repeats), ignoring zero, negative, NaN and
  // infinite prices and malformed dates
  function cleanBars(date, close) {
    if (!Array.isArray(date) || !Array.isArray(close)) return [];
    const byDate = new Map(), n = Math.min(date.length, close.length);
    for (let i = 0; i < n; i++) {
      const P = parseDate(date[i]);
      if (!P) continue;
      const c = Number(close[i]);
      if (!Number.isFinite(c) || c <= 0) continue;
      byDate.set(date[i], {date: date[i], close: c, y: P.y, m: P.m, d: P.d, ym: P.ym});
    }
    return [...byDate.values()].sort((a, b) => a.date < b.date ? -1 : a.date > b.date ? 1 : 0);
  }

  // close-to-close monthly returns from month-end closes: {ym, y, m (0-11), r, date, partial, mtd}. The first month on file
  // gives no return (there is no earlier month-end), and a gap of a calendar month is not bridged. The latest month is partial
  // when trading days remain in it; mtd marks that partial month when it is asOf's month.
  function monthlyReturns(date, close, asOf) {
    const ends = [];
    for (const b of cleanBars(date, close)) {
      const last = ends[ends.length - 1];
      if (last && last.ym === b.ym) { last.date = b.date; last.close = b.close; }
      else ends.push({ym: b.ym, date: b.date, close: b.close});
    }
    const lastPartial = ends.length > 1 && incomplete(ends[ends.length - 1].date);
    const asYm = typeof asOf === "string" && parseDate(asOf) ? asOf.slice(0, 7) : null, out = [];
    for (let i = 1; i < ends.length; i++) {
      const a = ends[i - 1], b = ends[i];
      if (addMonths(a.ym, 1) !== b.ym) continue;
      const r = b.close / a.close - 1;
      if (!Number.isFinite(r)) continue;
      const partial = i === ends.length - 1 && lastPartial;
      out.push({ym: b.ym, y: +b.ym.slice(0, 4), m: +b.ym.slice(5, 7) - 1, r, date: b.date, partial, mtd: partial && asYm === b.ym});
    }
    return out;
  }

  // daily close-to-close returns on weekdays: {date, wd (1 Mon .. 5 Fri), r}. A Monday's return is measured from Friday's close.
  function dailyReturns(date, close) {
    const bars = cleanBars(date, close), out = [];
    for (let i = 1; i < bars.length; i++) {
      const p = bars[i - 1], v = bars[i], wd = new Date(Date.UTC(v.y, v.m - 1, v.d)).getUTCDay();
      if (wd < 1 || wd > 5) continue;
      const r = v.close / p.close - 1;
      if (Number.isFinite(r)) out.push({date: v.date, wd, r});
    }
    return out;
  }

  const cleanReturns = returns => (returns || []).filter(x => x && !x.partial && x.ym && Number.isFinite(x.r))
    .slice().sort((a, b) => a.ym < b.ym ? -1 : a.ym > b.ym ? 1 : 0);

  // the months a window covers: the last years*12 complete months to the latest complete month, or all complete months
  function range(returns, years) {
    const done = cleanReturns(returns);
    if (!done.length) return null;
    const to = done[done.length - 1].ym;
    return {from: years == null ? done[0].ym : addMonths(to, -(years * 12 - 1)), to};
  }

  // what a window holds: from/to, complete months on file in it, first/last month, whether the requested window fell back to a
  // shorter history
  function windowInfo(returns, years = 10) {
    const done = cleanReturns(returns);
    const requested = years == null ? null : years;
    if (!done.length) return {from: null, to: null, months: 0, first: null, last: null, startYear: null, endYear: null, requestedYears: requested, fellBack: false, historyShort: false, availableMonths: 0, availableFrom: null, availableTo: null};
    const w = range(done, years), inWin = done.filter(x => x.ym >= w.from && x.ym <= w.to);
    const first = inWin[0], last = inWin[inWin.length - 1], historyShort = requested != null && done[0].ym > w.from;
    return {
      from: w.from, to: w.to, months: inWin.length,
      first: first ? first.ym : null, last: last ? last.ym : null,
      startYear: first ? +first.ym.slice(0, 4) : null, endYear: last ? +last.ym.slice(0, 4) : null,
      requestedYears: requested, historyShort,
      fellBack: requested != null && (historyShort || inWin.length < requested * 12),
      availableMonths: done.length, availableFrom: done[0].ym, availableTo: done[done.length - 1].ym
    };
  }

  function sampleSd(a, avg) {
    if (!(a.length > 1)) return null;
    let sq = 0;
    for (const v of a) sq += (v - avg) ** 2;
    return Math.sqrt(sq / (a.length - 1));
  }

  // per calendar month, Jan to Dec: {m, n, avg, median, sd, se, upShare, upCount, best, worst}; partial months are excluded
  function monthStats(returns, years = 10) {
    const w = range(returns, years), bucket = Array.from({length: 12}, () => []);
    if (w) for (const x of returns || []) {
      if (!x || x.partial || !x.ym || !Number.isFinite(x.r)) continue;
      const m = +x.ym.slice(5, 7) - 1;
      if (x.ym < w.from || x.ym > w.to || !(m >= 0 && m < 12)) continue;
      bucket[m].push(x.r);
    }
    return bucket.map((a, m) => {
      const n = a.length;
      if (!n) return {m, n: 0, avg: null, median: null, sd: null, se: null, upShare: null, upCount: 0, best: null, worst: null};
      const s = [...a].sort((x, y) => x - y), avg = mean(a), upCount = a.filter(v => v > 0).length,
        sd = sampleSd(a, avg), se = sd == null ? null : sd / Math.sqrt(n);
      return {m, n, avg, median: n % 2 ? s[n >> 1] : (s[n / 2 - 1] + s[n / 2]) / 2, sd, se, upShare: upCount / n, upCount, best: s[n - 1], worst: s[0]};
    });
  }

  // per weekday, Mon to Fri: {wd, n, avg, upShare, upCount}, for daily returns in the same complete-month window
  function weekdayStats(daily, returns, years = 10) {
    const w = range(returns, years), bucket = [[], [], [], [], []];
    if (w) for (const d of daily || []) {
      const ym = d && typeof d.date === "string" ? d.date.slice(0, 7) : "";
      if (ym < w.from || ym > w.to || !(d.wd >= 1 && d.wd <= 5) || !Number.isFinite(d.r)) continue;
      bucket[d.wd - 1].push(d.r);
    }
    return bucket.map((a, i) => {
      const n = a.length;
      if (!n) return {wd: i + 1, n: 0, avg: null, upShare: null, upCount: 0};
      const upCount = a.filter(v => v > 0).length;
      return {wd: i + 1, n, avg: mean(a), upShare: upCount / n, upCount};
    });
  }

  // across the complete months of the window: totals, average up and down month, best and worst month, and enough history
  function windowSummary(returns, years = 10) {
    const info = windowInfo(returns, years), done = cleanReturns(returns), inWin = info.from ? done.filter(x => x.ym >= info.from && x.ym <= info.to) : [];
    const vals = inWin.map(x => x.r), n = vals.length;
    if (!n) return {...info, months: 0, avg: null, median: null, sd: null, se: null, upCount: 0, upShare: null, upAvg: null, downAvg: null, best: null, worst: null, enough: false, minYears: MIN_YEARS};
    const s = [...vals].sort((a, b) => a - b), avg = mean(vals), sd = sampleSd(vals, avg), se = sd == null ? null : sd / Math.sqrt(n),
      up = vals.filter(v => v > 0), down = vals.filter(v => v < 0),
      best = inWin.reduce((a, b) => b.r > a.r ? b : a), worst = inWin.reduce((a, b) => b.r < a.r ? b : a),
      rec = x => ({ym: x.ym, y: +x.ym.slice(0, 4), m: +x.ym.slice(5, 7) - 1, r: x.r, date: x.date});
    return {
      ...info, months: n, avg, sd, se,
      median: n % 2 ? s[n >> 1] : (s[n / 2 - 1] + s[n / 2]) / 2,
      upCount: up.length, upShare: up.length / n,
      upAvg: up.length ? mean(up) : null, downAvg: down.length ? mean(down) : null,
      best: rec(best), worst: rec(worst), enough: n >= MIN_MONTHS, minYears: MIN_YEARS
    };
  }

  // strongest and weakest calendar months by average, only with at least MIN_YEARS complete years in the window and at least
  // MIN_YEARS observations of the month
  function extremes(stats, months) {
    const eligible = (stats || []).filter(s => s && s.n >= MIN_YEARS && has(s.avg));
    if (!(months >= MIN_MONTHS) || eligible.length < 2) return {best: null, worst: null, eligible: eligible.length, minYears: MIN_YEARS};
    return {
      best: eligible.reduce((a, b) => b.avg > a.avg ? b : a),
      worst: eligible.reduce((a, b) => b.avg < a.avg ? b : a),
      eligible: eligible.length, minYears: MIN_YEARS
    };
  }

  // rows of calendar years covered by the window, newest first, plus any newer partial year: {y, cells: 12 x {r, partial, mtd, date} | null}
  function heatmap(returns, years = 10) {
    if (!returns || !returns.length) return [];
    const xs = returns.filter(x => x && x.ym && x.ym.length >= 7), ys = xs.map(x => +x.ym.slice(0, 4)).filter(Number.isFinite);
    if (!ys.length) return [];
    const minY = Math.min(...ys), maxY = Math.max(...ys), w = years == null ? null : range(returns, years);
    let start = w ? +w.from.slice(0, 4) : minY;
    const end = w ? Math.max(+w.to.slice(0, 4), maxY) : maxY;
    start = Math.max(start, minY);
    const at = new Map(xs.map(x => [x.ym, x])), out = [];
    for (let y = end; y >= start; y--) {
      const cells = [];
      for (let m = 0; m < 12; m++) {
        const x = at.get(`${y}-${pad2(m + 1)}`);
        cells.push(x ? {r: x.r, partial: !!x.partial, mtd: !!x.mtd, date: x.date} : null);
      }
      out.push({y, cells});
    }
    return out;
  }

  // the worst fall from a high close to a later low close inside each calendar month of daily bars: {ym, dd, peakDate, troughDate, n}
  function monthlyDrawdowns(date, close) {
    const by = new Map(), out = [];
    for (const b of cleanBars(date, close)) {
      if (!by.has(b.ym)) by.set(b.ym, []);
      by.get(b.ym).push(b);
    }
    for (const [ym, a] of by) {
      if (a.length < 2) continue;
      let peak = a[0].close, peakDate = a[0].date, dd = 0, troughDate = a[0].date, worstPeak = peakDate;
      for (let i = 1; i < a.length; i++) {
        if (a[i].close > peak) { peak = a[i].close; peakDate = a[i].date; }
        const d = a[i].close / peak - 1;
        if (d < dd) { dd = d; troughDate = a[i].date; worstPeak = peakDate; }
      }
      if (dd === 0) { worstPeak = peakDate; troughDate = peakDate; }
      out.push({ym, dd, peakDate: worstPeak, troughDate, n: a.length});
    }
    return out.sort((a, b) => a.ym < b.ym ? -1 : a.ym > b.ym ? 1 : 0);
  }

  function decode(j) {
    let ms = Date.parse(j.d0 + "T00:00:00Z");
    const date = [];
    for (const g of j.d) { ms += g * 864e5; date.push(new Date(ms).toISOString().slice(0, 10)); }
    return {date, c: j.c};
  }

  const math = {monthlyReturns, dailyReturns, monthStats, weekdayStats, windowInfo, windowSummary, extremes, range, heatmap, monthlyDrawdowns, incomplete, decode, MIN_YEARS};

  // ---- the screen (browser only)
  const bars = new Map();
  const load = t => bars.get(t) || bars.set(t, fetch(`stock-data/ohlc/${encodeURIComponent(t)}.json`).then(r => { if (!r.ok) throw new Error(r.status); return r.json(); }).then(decode).catch(e => { bars.delete(t); throw e; })).get(t);
  const shade = r => {
    if (!has(r) || Math.abs(r) < 1e-9) return "";
    const p = Math.round(8 + 36 * Math.min(1, Math.abs(r) / .3));
    return `color-mix(in srgb, var(${r > 0 ? "--good" : "--bad"}) ${p}%, var(--card))`;
  };
  const WINDOWS = [[5, "5Y"], [10, "10Y"], [20, "20Y"], ["all", "All"]];
  const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri"], DAYS_LONG = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"];
  const todayISO = () => { const t = new Date(); return `${t.getFullYear()}-${pad2(t.getMonth() + 1)}-${pad2(t.getDate())}`; };
  const margin = v => has(v) ? `±${(100 * v).toFixed(1)} pts` : "–";
  const spanFromTo = info => `${MONTHS[+info.first.slice(5, 7) - 1]} ${info.startYear} to ${MONTHS[+info.last.slice(5, 7) - 1]} ${info.endYear}`;
  const windowPhrase = info => info.requestedYears == null || info.historyShort ? `since ${info.startYear}` : `the last ${info.requestedYears} years`;
  const windowTail = info => info.requestedYears == null || info.historyShort ? `since ${info.startYear}` : `over the last ${info.requestedYears} years`;
  const yearWord = n => `${n} ${n === 1 ? "year" : "years"}`;
  const monthWord = n => `${n} ${n === 1 ? "month" : "months"}`;

  // average monthly price change, Jan to Dec, bars against zero with one-standard-deviation whiskers
  function monthChart(stats) {
    const n = 12, small = innerWidth < 560, W = small ? 340 : 1000, H = small ? 235 : 270, L = 48, R = 12, T = 16, B = 28;
    const vals = [];
    for (const s of stats) {
      if (!has(s.avg)) continue;
      vals.push(s.avg);
      if (has(s.sd)) vals.push(s.avg - s.sd, s.avg + s.sd);
    }
    if (!vals.length) return h("p", {class: "muted small"}, "Not enough figures to draw this.");
    let lo = Math.min(0, ...vals), hi = Math.max(0, ...vals);
    const pad = (hi - lo || 1) * .08;
    if (lo !== 0) lo -= pad;
    if (hi !== 0) hi += pad;
    if (!(hi > lo)) { lo = -0.01; hi = 0.01; }
    const slot = (W - L - R) / n, X = i => L + slot * (i + .5), Y = v => T + (H - T - B) * (hi - v) / (hi - lo), y0 = Y(0), bw = Math.min(small ? 16 : 30, slot * .5);
    const svg = s("svg", {viewBox: `0 0 ${W} ${H}`, role: "img", tabindex: 0, "aria-label": "Average monthly price change by calendar month, with one standard deviation either side"});
    for (const v of ticks(lo, hi)) svg.append(s("line", {x1: L, x2: W - R, y1: Y(v), y2: Y(v), stroke: "var(--line)"}), s("text", {x: L - 7, y: Y(v) + 4, "text-anchor": "end"}, sgn(v, 1).replace(/\.0+(?=\D|$)/, "")));
    stats.forEach((st, i) => {
      if (!has(st.avg)) return;
      const x = X(i), y = Y(st.avg), x0 = x - bw / 2, r = Math.min(4, Math.abs(y - y0), bw / 2), up = st.avg >= 0 ? -1 : 1;
      svg.append(s("path", {d: `M${x0.toFixed(1)} ${y0.toFixed(1)}V${(y - up * r).toFixed(1)}Q${x0.toFixed(1)} ${y.toFixed(1)} ${(x0 + r).toFixed(1)} ${y.toFixed(1)}H${(x0 + bw - r).toFixed(1)}Q${(x0 + bw).toFixed(1)} ${y.toFixed(1)} ${(x0 + bw).toFixed(1)} ${(y - up * r).toFixed(1)}V${y0.toFixed(1)}Z`, fill: st.avg >= 0 ? "var(--good)" : "var(--bad)", opacity: .82}));
      if (has(st.sd)) {
        const top = Y(st.avg + st.sd), bot = Y(st.avg - st.sd), cap = Math.min(7, bw / 2);
        svg.append(s("line", {x1: x, x2: x, y1: Math.min(top, bot), y2: Math.max(top, bot), stroke: "var(--fg)", "stroke-width": 1.1, opacity: .62}));
        svg.append(s("line", {x1: x - cap, x2: x + cap, y1: top, y2: top, stroke: "var(--fg)", "stroke-width": 1.1, opacity: .62}));
        svg.append(s("line", {x1: x - cap, x2: x + cap, y1: bot, y2: bot, stroke: "var(--fg)", "stroke-width": 1.1, opacity: .62}));
      }
    });
    svg.append(s("line", {x1: L, x2: W - R, y1: y0, y2: y0, stroke: "var(--muted)", "stroke-width": 1.3}));
    for (let i = 0; i < n; i++) svg.append(s("text", {x: X(i), y: H - 8, "text-anchor": "middle", style: small ? "font-size:10px" : null}, MON[i]));
    const hair = s("line", {y1: T, y2: H - B, stroke: "var(--muted)", "stroke-dasharray": "4 4", visibility: "hidden"});
    svg.append(hair);
    let cur = 0;
    const show = (i, ev) => {
      cur = i;
      const st = stats[i], x = X(i);
      hair.setAttribute("x1", x); hair.setAttribute("x2", x); hair.setAttribute("visibility", "visible");
      tipAt(ev, MONTHS[i], has(st.avg) ? [
        ["Average", sgn(st.avg), st.avg >= 0 ? "var(--good)" : "var(--bad)"],
        ["Median", sgn(st.median)],
        ["Share up", pct(st.upShare, 0)],
        ["Standard deviation", has(st.sd) ? pct(st.sd, 1) : "–"],
        ["Margin of error", margin(st.se)],
        ["Best", sgn(st.best)],
        ["Worst", sgn(st.worst)],
        ["Years", String(st.n)]
      ] : [["No data", "–"]]);
    };
    const off = () => { hair.setAttribute("visibility", "hidden"); tipOff(); };
    svg.addEventListener("pointermove", ev => {
      const b = svg.getBoundingClientRect(), x = (ev.clientX - b.left) * W / b.width;
      show(Math.max(0, Math.min(11, Math.floor((x - L) / slot))), ev);
    });
    svg.addEventListener("pointerleave", off);
    svg.addEventListener("blur", off);
    const keyAt = i => { const b = svg.getBoundingClientRect(); show(i, {clientX: b.left + X(i) * b.width / W, clientY: b.top + 30}); };
    svg.addEventListener("keydown", ev => { if (ev.key === "ArrowLeft" || ev.key === "ArrowRight") { ev.preventDefault(); keyAt(Math.max(0, Math.min(11, cur + (ev.key === "ArrowLeft" ? -1 : 1)))); } });
    return svg;
  }

  function heatBox(returns, win) {
    const rows = heatmap(returns, win === "all" ? null : win);
    if (!rows.length) return null;
    const body = rows.map(({y, cells}) => h("tr", {}, h("th", {scope: "row"}, String(y)), cells.map((x, m) => {
      if (!x) return h("td", {class: "na", title: `${MONTHS[m]} ${y}: no data`}, "no data");
      const tag = x.partial ? (x.mtd ? "MTD" : "PARTIAL") : "";
      const title = `${MONTHS[m]} ${y}${x.partial ? ` (partial, ${x.mtd ? "month so far" : `through ${day(x.date)}`}; left out of the averages)` : ""}: ${sgn(x.r, 1)}`;
      const td = h("td", {class: x.partial ? "mtd" : "", title}, sgn(x.r, 1), tag ? h("span", {class: "mtd-tag"}, tag) : null);
      const bg = shade(x.r); if (bg) td.style.background = bg;
      return td;
    })));
    return box("Monthly price change by year", "Each column is a calendar month; green up, red down. MTD is the month so far; partial months are left out of the averages.",
      h("div", {class: "scroll season-heat"}, h("table", {class: "heat"}, h("thead", {}, h("tr", {}, h("th", {}, "Year"), MON.map(x => h("th", {}, x)))), h("tbody", {}, body))));
  }

  function monthBox(stats, label, bestM) {
    const rows = stats.map(s => h("tr", {class: bestM != null && s.m === bestM ? "me" : ""},
      h("td", {}, MONTHS[s.m]),
      h("td", {class: tone(s.avg)}, sgn(s.avg)),
      h("td", {class: tone(s.median)}, sgn(s.median)),
      h("td", {}, pct(s.upShare, 0)),
      h("td", {}, pct(s.sd, 1)),
      h("td", {}, margin(s.se)),
      h("td", {class: tone(s.best)}, sgn(s.best)),
      h("td", {class: tone(s.worst)}, sgn(s.worst)),
      h("td", {}, String(s.n))));
    return box("By calendar month", `Average, median, share up, spread and range for each month, ${label}; margin is one standard error.`,
      table(["Month", "Average", "Median", "Share up", "Standard deviation", "Margin of error", "Best", "Worst", "Years"], rows));
  }

  function weekBox(daily, returns, win, label) {
    const stats = weekdayStats(daily, returns, win === "all" ? null : win);
    const c = chart({x: DAYS, series: [{name: "Average change", v: stats.map(s => s.avg), col: S1}], kind: "col", fmt: v => sgn(v, 2), tip: v => sgn(v, 2), zero: true, w: 900, h: 190, name: "Average daily price change by day of the week"});
    const rows = stats.map((s, i) => [DAYS_LONG[i], h("td", {class: tone(s.avg)}, sgn(s.avg, 2)), pct(s.upShare, 0), String(s.n)]);
    return box("By day of the week", `Average daily price change by weekday, ${label}; Monday includes the weekend.`, c, table(["Day", "Average", "Share up", "Days"], rows));
  }

  function paint(returns, daily, drawdowns, win) {
    const yrs = win === "all" ? null : win, info = windowInfo(returns, yrs), sum = windowSummary(returns, yrs),
      stats = monthStats(returns, yrs), ext = extremes(stats, info.months), label = windowPhrase(info), enough = !!(ext.best && ext.worst);
    const ddIn = info.from ? drawdowns.filter(d => d.ym >= info.from && d.ym <= info.to) : [];
    const worstDD = ddIn.length ? ddIn.reduce((a, b) => b.dd < a.dd ? b : a) : null;
    const title = ext.best && ext.worst
      ? `Seasonality: ${MONTHS[ext.best.m]} strongest on average, ${MONTHS[ext.worst.m]} weakest, ${windowTail(info)}`
      : `Seasonality: too short a history for a pattern (${monthWord(info.months)}, since ${info.startYear})`;
    const tiles = h("div", {class: "tiles"});
    if (ext.best && ext.worst) {
      tiles.append(
        tile(sgn(ext.best.avg), `${MONTHS[ext.best.m]} average: strongest month; up in ${ext.best.upCount} of ${yearWord(ext.best.n)}`),
        tile(sgn(ext.worst.avg), `${MONTHS[ext.worst.m]} average: weakest month; up in ${ext.worst.upCount} of ${yearWord(ext.worst.n)}`));
    } else {
      tiles.append(tile(String(info.months), `complete months, since ${info.startYear}; ${yearWord(MIN_YEARS)} needed for a pattern`));
    }
    const splitLabel = has(sum.upAvg) && has(sum.downAvg)
      ? `average month; up months ${sgn(sum.upAvg)}, down months ${sgn(sum.downAvg)}`
      : has(sum.upAvg) ? "average month; all rose" : has(sum.downAvg) ? "average month; all fell" : "average month";
    tiles.append(
      tile(sgn(sum.avg), splitLabel),
      tile(pct(sum.upShare, 0), `${sum.upCount} of ${sum.months} months up`),
      tile(worstDD ? pct(worstDD.dd, 1) : "–", worstDD && worstDD.dd < 0 ? `worst fall inside a month, ${MONTHS[+worstDD.ym.slice(5, 7) - 1]} ${worstDD.ym.slice(0, 4)}` : "worst fall inside a month"));
    let sample;
    if (info.requestedYears != null && info.historyShort) sample = `${info.months} complete months, ${spanFromTo(info)}; history on file starts in ${info.startYear}, so the ${info.requestedYears}-year window reaches back only that far.`;
    else if (info.requestedYears == null) sample = `${info.months} complete months, ${spanFromTo(info)} (all years on file).`;
    else if (info.months < info.requestedYears * 12) sample = `${info.months} complete months of ${info.requestedYears * 12} possible, ${spanFromTo(info)} (the last ${info.requestedYears} years); some months are missing from the data.`;
    else sample = `${info.months} complete months, ${spanFromTo(info)} (the last ${info.requestedYears} years).`;
    if (!enough) sample += info.months < MIN_MONTHS
      ? ` ${yearWord(MIN_YEARS)} (${MIN_MONTHS} months) are needed to name a strongest or weakest month.`
      : ` Each calendar month needs at least ${MIN_YEARS} observations to name a strongest or weakest month.`;
    const withN = stats.filter(s => s.n > 0), ses = withN.filter(s => s.se != null).map(s => s.se);
    const note = [sample];
    if (ses.length) {
      const ns = withN.map(s => s.n), minN = Math.min(...ns), maxN = Math.max(...ns), typical = med(ses);
      note.push(`With ${minN === maxN ? yearWord(minN) : `${minN} to ${maxN} years`} for each calendar month, an average month has a margin of about ±${(100 * typical).toFixed(1)} points.`);
    }
    return {title, body: [
      tiles,
      h("p", {class: "muted small", style: "max-width:none"}, note.join(" ")),
      box("Average by calendar month", `Average price change in each month, ${label}; whisker shows one standard deviation either side.`, monthChart(stats)),
      heatBox(returns, win),
      monthBox(stats, label, ext.best ? ext.best.m : null),
      weekBox(daily, returns, win, label)
    ]};
  }

  function section(c) {
    const root = h("div", {}, h("h2", {}, "Seasonality"), h("p", {class: "muted"}, "Working it out from the daily prices…"));
    load(c.t).then(B => {
      const returns = monthlyReturns(B.date, B.c, todayISO());
      if (returns.filter(x => !x.partial).length < 12) { root.replaceChildren(h("h2", {}, "Seasonality"), h("p", {class: "muted"}, "Not enough monthly history.")); return; }
      const daily = dailyReturns(B.date, B.c), drawdowns = monthlyDrawdowns(B.date, B.c), st = {win: 10}, title = h("h2", {}), body = h("div", {}), seg = h("div", {class: "seg"});
      const render = () => {
        const out = paint(returns, daily, drawdowns, st.win);
        title.textContent = out.title;
        body.replaceChildren(...out.body);
        seg.querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.win === String(st.win))));
      };
      for (const [w, text] of WINDOWS) seg.append(h("button", {type: "button", "aria-pressed": "false", "data-win": String(w), onclick: () => { if (st.win === w) return; st.win = w; render(); }}, text));
      render();
      root.replaceChildren(title, h("p", {class: "muted small", style: "max-width:none"}, "Price only, adjusted for splits, not dividends. Month-end closes; the latest partial month is marked MTD (month to date) or PARTIAL and left out of the averages."),
        seg, body,
        how("Each month's return is its month-end close against the previous month-end close; each day's return is its close against the day before. The first month on file gives no return, and a month after a gap in the data is left out rather than bridged. Prices are adjusted for splits, not dividends, so returns leave out dividends.",
          "A window of 5, 10 or 20 years is that many years back from the latest complete month; All uses every month on file. A partial month is the latest month on file when trading days remain in it: it is marked MTD when it is the current month, or PARTIAL when the data is older, and is left out of the averages, standard deviations and weekday figures.",
          "Standard deviation measures how far one year's return for a month usually strays from its average; the chart's whisker is one standard deviation either side. Margin of error is one standard error of the average: the standard deviation divided by the square root of the number of years. Naming a strongest or weakest month needs at least 3 complete years and at least 3 observations of that month.",
          "The heatmap shows the monthly returns by calendar year, newest first; a no data cell means the month has no bar or no earlier month-end beside it. Each day's change belongs to the day whose close changed, so a Monday's return is measured from Friday's close and includes the weekend's move. Worst fall inside a month is from the highest close in that month to the lowest later close in the same month."));
    }, () => root.replaceChildren(h("h2", {}, "Seasonality"), h("p", {class: "muted"}, "No daily prices for this company.")));
    return root;
  }

  return {section, math};
})();
if (typeof module !== "undefined") module.exports = SEASON.math;
