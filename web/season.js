// The Seasonality screen on a company's Research page: how the share price has moved by calendar month and by weekday, worked
// out in the browser from the daily bars the price chart already loads (stock-data/ohlc/<ticker>.json), so it adds no file.
// Prices are adjusted for splits, not dividends.
//   heatmap   each month's price change by calendar year and month; the month so far is marked MTD
//   months    average, median, share up, best and worst for each calendar month over 5, 10 or 20 years, or all
//   weekdays  average daily price change by day of the week, with the count of days
// The sums are SEASON.math, tested in node (tests/test_season_math.py).
"use strict";
const SEASON = (() => {
  // ---- the sums
  const addMonths = (ym, n) => {
    const m = +ym.slice(5, 7) - 1 + n, y = +ym.slice(0, 4) + Math.floor(m / 12);
    return `${y}-${String(((m % 12) + 12) % 12 + 1).padStart(2, "0")}`;
  };
  const mean = a => a.reduce((s, v) => s + v, 0) / a.length;

  // the last bar of a month is the current month so far if there are still weekdays left to trade and it isn't near month end
  function incomplete(dateStr) {
    const [y, m, d] = dateStr.split("-").map(Number), dim = new Date(Date.UTC(y, m, 0)).getUTCDate();
    if (d >= dim - 2) return false;
    for (let day = d + 1; day <= dim; day++) {
      const wd = new Date(Date.UTC(y, m - 1, day)).getUTCDay();
      if (wd >= 1 && wd <= 5) return true;
    }
    return false;
  }

  // close-to-close monthly returns from month-end closes: {ym, y, m (0-11), r, date, partial}. The first month on file gives no
  // return (there is no earlier month-end), and a gap of a calendar month is not bridged.
  function monthlyReturns(date, close) {
    const ends = [];
    for (let i = 0; i < date.length; i++) {
      const ym = date[i].slice(0, 7), last = ends[ends.length - 1];
      if (last && last.ym === ym) { last.date = date[i]; last.close = close[i]; }
      else ends.push({ym, date: date[i], close: close[i]});
    }
    const lastPartial = ends.length > 1 && incomplete(ends[ends.length - 1].date), out = [];
    for (let i = 1; i < ends.length; i++) {
      const a = ends[i - 1], b = ends[i];
      if (addMonths(a.ym, 1) !== b.ym || !(a.close > 0) || !(b.close > 0)) continue;
      out.push({ym: b.ym, y: +b.ym.slice(0, 4), m: +b.ym.slice(5, 7) - 1, r: b.close / a.close - 1, date: b.date, partial: i === ends.length - 1 && lastPartial});
    }
    return out;
  }

  // daily close-to-close returns on weekdays: {date, wd (1 Mon .. 5 Fri), r}. A Monday's return is measured from Friday's close.
  function dailyReturns(date, close) {
    const out = [];
    for (let i = 1; i < date.length; i++) {
      const p = close[i - 1], v = close[i];
      if (!(p > 0) || !(v > 0)) continue;
      const [y, m, d] = date[i].split("-").map(Number), wd = new Date(Date.UTC(y, m - 1, d)).getUTCDay();
      if (wd < 1 || wd > 5) continue;
      out.push({date: date[i], wd, r: v / p - 1});
    }
    return out;
  }

  // the months a window covers: the last years*12 complete months to the latest complete month, or all complete months
  function range(returns, years) {
    const done = returns.filter(x => !x.partial);
    if (!done.length) return null;
    const to = done[done.length - 1].ym;
    return {from: years == null ? done[0].ym : addMonths(to, -(years * 12 - 1)), to};
  }

  // per calendar month, Jan to Dec: {m, n, avg, median, upShare, upCount, best, worst}; partial months are excluded
  function monthStats(returns, years = 10) {
    const w = range(returns, years), bucket = Array.from({length: 12}, () => []);
    if (w) for (const x of returns) {
      if (x.partial || x.ym < w.from || x.ym > w.to || !(x.m >= 0 && x.m < 12) || !isFinite(x.r)) continue;
      bucket[x.m].push(x.r);
    }
    return bucket.map((a, m) => {
      const n = a.length;
      if (!n) return {m, n: 0, avg: null, median: null, upShare: null, upCount: 0, best: null, worst: null};
      const s = [...a].sort((x, y) => x - y), upCount = a.filter(v => v > 0).length;
      return {m, n, avg: mean(a), median: n % 2 ? s[n >> 1] : (s[n / 2 - 1] + s[n / 2]) / 2, upShare: upCount / n, upCount, best: s[n - 1], worst: s[0]};
    });
  }

  // per weekday, Mon to Fri: {wd, n, avg, upShare, upCount}, for daily returns in the same complete-month window
  function weekdayStats(daily, returns, years = 10) {
    const w = range(returns, years), bucket = [[], [], [], [], []];
    if (w) for (const d of daily) {
      const ym = d.date.slice(0, 7);
      if (ym < w.from || ym > w.to || d.wd < 1 || d.wd > 5 || !isFinite(d.r)) continue;
      bucket[d.wd - 1].push(d.r);
    }
    return bucket.map((a, i) => {
      const n = a.length;
      if (!n) return {wd: i + 1, n: 0, avg: null, upShare: null, upCount: 0};
      const upCount = a.filter(v => v > 0).length;
      return {wd: i + 1, n, avg: mean(a), upShare: upCount / n, upCount};
    });
  }

  // rows of calendar years covered by the window, newest first: {y, cells: 12 x {r, partial, date} | null}
  function heatmap(returns, years = 10) {
    if (!returns.length) return [];
    const ys = returns.map(x => x.y), maxY = Math.max(...ys), minY = Math.min(...ys);
    const start = years == null ? minY : Math.max(minY, maxY - years + 1), at = new Map(returns.map(x => [x.ym, x])), out = [];
    for (let y = maxY; y >= start; y--) {
      const cells = [];
      for (let m = 0; m < 12; m++) {
        const x = at.get(`${y}-${String(m + 1).padStart(2, "0")}`);
        cells.push(x ? {r: x.r, partial: x.partial, date: x.date} : null);
      }
      out.push({y, cells});
    }
    return out;
  }

  function decode(j) {
    let ms = Date.parse(j.d0 + "T00:00:00Z");
    const date = [];
    for (const g of j.d) { ms += g * 864e5; date.push(new Date(ms).toISOString().slice(0, 10)); }
    return {date, c: j.c};
  }

  const math = {monthlyReturns, dailyReturns, monthStats, weekdayStats, range, heatmap, decode};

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

  function heatBox(returns, win) {
    const rows = heatmap(returns, win === "all" ? null : win);
    if (!rows.length) return null;
    const body = rows.map(({y, cells}) => h("tr", {}, h("th", {scope: "row"}, String(y)), cells.map((x, m) => {
      if (!x) return h("td", {class: "muted", title: `${MONTHS[m]} ${y}: no data`}, "–");
      const td = h("td", {class: x.partial ? "mtd" : "", title: `${MONTHS[m]} ${y}${x.partial ? " so far" : ""}: ${sgn(x.r, 1)}`}, sgn(x.r, 1), x.partial && h("span", {class: "mtd-tag"}, "MTD"));
      const bg = shade(x.r); if (bg) td.style.background = bg;
      return td;
    })));
    return box("Monthly price change by year", "Each column is a calendar month; green up, red down. MTD is the current month so far, left out of the averages.",
      h("div", {class: "scroll season-heat"}, h("table", {class: "heat"}, h("thead", {}, h("tr", {}, h("th", {}, "Year"), MON.map(x => h("th", {}, x)))), h("tbody", {}, body))));
  }

  function monthBox(stats, label, bestM) {
    const rows = stats.map(s => h("tr", {class: s.m === bestM ? "me" : ""},
      h("td", {}, MONTHS[s.m]),
      h("td", {class: tone(s.avg)}, sgn(s.avg)),
      h("td", {class: tone(s.median)}, sgn(s.median)),
      h("td", {}, pct(s.upShare, 0)),
      h("td", {class: tone(s.best)}, sgn(s.best)),
      h("td", {class: tone(s.worst)}, sgn(s.worst)),
      h("td", {}, String(s.n))));
    return box("By calendar month", `Average, median, share of months up, best and worst for each month, ${label}.`,
      table(["Month", "Average", "Median", "Share up", "Best", "Worst", "Years"], rows));
  }

  function weekBox(returns, daily, win, label) {
    const stats = weekdayStats(daily, returns, win === "all" ? null : win);
    const c = chart({x: DAYS, series: [{name: "Average change", v: stats.map(s => s.avg), col: S1}], kind: "col", fmt: v => sgn(v, 2), tip: v => sgn(v, 2), zero: true, w: 440, h: 190, name: "Average daily price change by day of the week"});
    const rows = stats.map((s, i) => [DAYS_LONG[i], h("td", {class: tone(s.avg)}, sgn(s.avg, 2)), pct(s.upShare, 0), String(s.n)]);
    return box("By day of the week", `Average daily price change on each weekday, ${label}.`, c, table(["Day", "Average", "Share up", "Days"], rows));
  }

  function paint(returns, daily, win) {
    const yrs = win === "all" ? null : win, stats = monthStats(returns, yrs), avail = stats.filter(s => s.n > 0);
    const best = avail.reduce((a, b) => b.avg > a.avg ? b : a), worst = avail.reduce((a, b) => b.avg < a.avg ? b : a);
    const done = returns.filter(x => !x.partial), w = range(returns, yrs), inWin = done.filter(x => x.ym >= w.from && x.ym <= w.to);
    const allR = inWin.map(x => x.r), up = allR.filter(r => r > 0).length;
    const label = win === "all" ? "all years" : inWin.length < win * 12 || done[0].ym > w.from ? `since ${done[0].y}` : `the last ${win} years`;
    const title = `Seasonality: ${MONTHS[best.m]} has been the strongest month, up in ${best.upCount} of ${best.n} ${best.n === 1 ? "year" : "years"}`;
    const tiles = h("div", {class: "tiles"},
      tile(sgn(best.avg), `${MONTHS[best.m]} average; up in ${best.upCount} of ${best.n}`),
      tile(sgn(worst.avg), `${MONTHS[worst.m]} average; up in ${worst.upCount} of ${worst.n}`),
      tile(pct(allR.length ? up / allR.length : null, 0), `${up} of ${allR.length} months up`),
      tile(sgn(allR.length ? mean(allR) : null), "average month"));
    return {title, body: [tiles, heatBox(returns, win), h("div", {class: "two"}, monthBox(stats, label, best.m), weekBox(returns, daily, win, label))]};
  }

  function section(c) {
    const root = h("div", {}, h("h2", {}, "Seasonality"), h("p", {class: "muted"}, "Working it out from the daily prices…"));
    load(c.t).then(B => {
      const returns = monthlyReturns(B.date, B.c);
      if (returns.filter(x => !x.partial).length < 12) { root.replaceChildren(h("h2", {}, "Seasonality"), h("p", {class: "muted"}, "Not enough monthly history.")); return; }
      const daily = dailyReturns(B.date, B.c), st = {win: 10}, title = h("h2", {}), body = h("div", {}), seg = h("div", {class: "seg"});
      const render = () => {
        const out = paint(returns, daily, st.win);
        title.textContent = out.title;
        body.replaceChildren(...out.body);
        seg.querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.win === String(st.win))));
      };
      for (const [w, text] of WINDOWS) seg.append(h("button", {type: "button", "aria-pressed": "false", "data-win": String(w), onclick: () => { if (st.win === w) return; st.win = w; render(); }}, text));
      render();
      root.replaceChildren(title, h("p", {class: "muted small", style: "max-width:none"}, "Price only, adjusted for splits, not dividends. Month-end closes; MTD means month to date and is left out of the averages."),
        seg, body,
        how("Each month's return is its month-end close against the previous month-end close; each day's return is its close against the day before. Prices are adjusted for splits, not dividends, so returns leave out dividends. A window of 5, 10 or 20 years is that many years back from the latest complete month; All uses every month on file. The month so far is left out of the averages.",
          "The heatmap shows the monthly returns by calendar year, newest first. Each day's change belongs to the day whose close changed, so a Monday's return is measured from Friday's close."));
    }, () => root.replaceChildren(h("h2", {}, "Seasonality"), h("p", {class: "muted"}, "No daily prices for this company.")));
    return root;
  }

  return {section, math};
})();
if (typeof module !== "undefined") module.exports = SEASON.math;
