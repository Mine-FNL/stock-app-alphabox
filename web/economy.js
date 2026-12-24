// The Rankings page's Economy tab: US Treasury yields, real yields and breakevens, spreads, the policy rate, inflation,
// jobs, growth, consumers, housing, trade and money, and the next four weeks of scheduled US releases, from
// stock-data/economy.json (scripts/build_economy.py). Needs ui.js.
// ECONOMY.draw fills the page; the address is #economy.
"use strict";
const ECONOMY = (() => {
  const FALLBACK = [["1M", "1 month"], ["3M", "3 months"], ["6M", "6 months"], ["1Y", "1 year"], ["2Y", "2 years"],
    ["3Y", "3 years"], ["5Y", "5 years"], ["7Y", "7 years"], ["10Y", "10 years"], ["20Y", "20 years"], ["30Y", "30 years"]];
  const SHORT = {"1M": "1 mo", "3M": "3 mo", "6M": "6 mo", "1Y": "1 yr", "2Y": "2 yr", "3Y": "3 yr",
    "5Y": "5 yr", "7Y": "7 yr", "10Y": "10 yr", "20Y": "20 yr", "30Y": "30 yr"};
  const TILES = [
    ["fed_funds", "Federal funds rate"],
    ["treasury_10y", "10-year Treasury yield"],
    ["real_yield_10y", "10-year real yield"],
    ["breakeven_10y", "10-year breakeven inflation"],
    ["spread_10y_2y", "10-year minus 2-year, points"],
    ["cpi_yoy", "Consumer prices, year over year"],
    ["unemployment", "Unemployment rate"],
    ["gdp_growth", "Real gross domestic product, annualized"]
  ];
  const TABLE_ORDER = ["fed_funds", "treasury_10y", "real_yield_10y", "breakeven_10y", "breakeven_5y",
    "spread_10y_2y", "spread_10y_3m", "credit_spread", "high_yield_spread", "cpi_yoy", "core_cpi_yoy", "pce_yoy",
    "unemployment", "payrolls", "initial_claims", "gdp_growth", "gdp_yoy", "industrial_production_yoy",
    "capacity_utilization", "retail_sales_yoy", "real_pce_yoy", "consumer_sentiment", "housing_starts",
    "trade_balance", "m2_yoy", "vix", "oil"];
  let D = null, wait = null;

  function signed(v, d = 2) {
    if (!has(v)) return "–";
    if (Math.abs(v) < .5 * 10 ** -d) return num(0, d);
    return (v > 0 ? "+" : "") + num(v, d);
  }
  const points = (v, d = 2) => has(v) ? signed(v, d) + " points" : "–";
  function format(unit, v, d = 2) {
    if (!has(v)) return "–";
    if (unit === "percent") return num(v, d) + "%";
    if (unit === "percentage points") return points(v, d);
    if (unit === "jobs") return signed(v, 0) + " jobs";
    if (unit === "claims") return num(v, 0) + " claims";
    if (unit === "thousands of units") return num(v, 0) + " thousand";
    if (unit === "billions of dollars") return (v < 0 ? "-$" : "$") + num(Math.abs(v), d) + "B";
    if (unit === "dollars a barrel") return (v < 0 ? "-$" : "$") + num(Math.abs(v), d);
    return num(v, d);
  }
  function formatChange(ind) {
    if (!ind || !has(ind.change)) return "–";
    const d = ind.decimals ?? 2;
    if (ind.unit === "jobs") return signed(ind.change, 0) + " jobs";
    if (ind.unit === "claims") return signed(ind.change, 0) + " claims";
    if (ind.unit === "thousands of units") return signed(ind.change, 0) + " thousand";
    if (ind.unit === "billions of dollars") return (ind.change > 0 ? "+$" : ind.change < 0 ? "-$" : "$") + num(Math.abs(ind.change), d) + "B";
    if (ind.unit === "dollars a barrel") return (ind.change > 0 ? "+$" : ind.change < 0 ? "-$" : "$") + num(Math.abs(ind.change), d);
    if (ind.unit === "index") return signed(ind.change, d);
    return points(ind.change, d);
  }
  function valueText(ind, v) {
    if (!ind || !has(v)) return "–";
    const d = ind.decimals ?? 2;
    return ind.unit === "percentage points" ? signed(v, d) : format(ind.unit, v, d);
  }
  function dateLabel(date, freq) {
    if (!date) return "–";
    const y = date.slice(0, 4), m = +date.slice(5, 7);
    if (freq === "monthly") return MON[m - 1] + " " + y;
    if (freq === "quarterly") return "Q" + (Math.floor((m - 1) / 3) + 1) + " " + y;
    return day(date);
  }

  // --- Release calendar: the "calendar" section of economy.json (scripts/build_economy.py works the dates out) ---
  const WD = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  const pad2 = n => String(n).padStart(2, "0");
  const stamp = d => { const t = Date.parse(d + "T00:00:00Z");
    return Number.isNaN(t) || new Date(t).toISOString().slice(0, 10) !== d ? null : t; };
  const clock = t => { const m = /^(\d{1,2}):(\d{2})$/.exec(String(t || ""));
    if (!m || +m[1] > 23 || +m[2] > 59) return "–";
    return (+m[1] % 12 || 12) + ":" + m[2] + (+m[1] < 12 ? " am" : " pm"); };
  const todayLocal = () => { const t = new Date();
    return t.getFullYear() + "-" + pad2(t.getMonth() + 1) + "-" + pad2(t.getDate()); };
  function weekOf(date) {                    // the Monday of the week the date falls in
    const t = stamp(date);
    return t == null ? "" : new Date(t - (new Date(t).getUTCDay() + 6) % 7 * 864e5).toISOString().slice(0, 10);
  }
  function daysAhead(date, today) {
    const a = stamp(date), b = stamp(today);
    return a == null || b == null ? null : Math.round((a - b) / 864e5);
  }
  function calendarRows(events, today) {
    // Upcoming calendar events as plain rows, past dates dropped: name, date, Eastern time, estimated flag,
    // whole days from `today`, and the Monday of the event's week for grouping.
    const rows = [];
    for (const e of Array.isArray(events) ? events : []) {
      if (!e || stamp(e.date) == null) continue;
      const n = daysAhead(e.date, today);
      if (n === null || n < 0) continue;                       // the release is already out
      rows.push({name: e.name || "–", date: e.date, time: e.time || null, est: !!e.est, days: n, week: weekOf(e.date)});
    }
    return rows.sort((a, b) => a.date.localeCompare(b.date) || String(a.name).localeCompare(String(b.name)));
  }
  function calendarBox(data) {
    const cal = data.calendar || {};
    if (!cal.as_of || !Array.isArray(cal.events)) return null;      // an older build has no calendar section
    const sub = "Scheduled releases for the four weeks from " + day(cal.as_of) +
      "; dates marked estimated are estimates and can change, and times are Eastern.";
    const rows = calendarRows(cal.events, todayLocal());
    if (!rows.length)
      return eBox("Next four weeks", sub, h("p", {class: "muted small"},
        "The four weeks in the latest data have passed. Wait for the next refresh."));
    const body = [];
    let week = null;
    for (const r of rows) {
      if (r.week !== week) {
        body.push(h("tr", {class: "econ-cal-week"}, h("td", {colspan: 4}, "Week of Mon " + day(r.week))));
        week = r.week;
      }
      body.push(h("tr", {},
        h("td", {}, r.name),
        h("td", {}, day(r.date), r.est ? h("span", {class: "cal-est"}, "(estimated)") : null),
        h("td", {}, clock(r.time)),
        h("td", {}, r.days === 0 ? "today" : r.days === 1 ? "tomorrow" : r.days + " days")));
    }
    return eBox("Next four weeks", sub, table(["Release", "Date", "Time (Eastern)", "Days away"], body));
  }

  function summary(data) {
    const c = (data && data.curve && data.curve.latest && data.curve.latest.values) || {};
    const ten = c["10Y"], two = c["2Y"];
    if (has(ten) && has(two)) return `10-year Treasury ${num(ten, 2)}%, 2-year ${num(two, 2)}%, spread ${points(ten - two, 2)}`;
    return data && data.as_of ? `Latest readings to ${day(data.as_of)}` : "";
  }
  function yieldText(v) { return has(v) ? num(v, 2) + "%" : "–"; }
  function curveRows(data) {
    const c = (data && data.curve) || {}, tenors = c.tenors && c.tenors.length ? c.tenors : FALLBACK;
    const val = (snap, k) => snap && snap.values && has(snap.values[k]) ? snap.values[k] : null;
    return tenors.map(([k, name]) => [name, yieldText(val(c.latest, k)), yieldText(val(c.month_ago, k)), yieldText(val(c.year_ago, k))]);
  }
  const eBox = (title, sub, ...kids) => { const e = box(title, sub, ...kids); e.classList.add("econ-box"); return e; };

  function tileFor(key, label) {
    const ind = D && D.indicators ? D.indicators[key] : null;
    const meta = ind && ind.date ? dateLabel(ind.date, ind.freq) +
      (has(ind.prior) ? ` · prior ${valueText(ind, ind.prior)}` : "") : "";
    return h("div", {class: "tile econ-tile"}, h("b", {}, valueText(ind, ind && ind.value)), h("span", {}, label),
      meta ? h("span", {class: "econ-meta"}, meta) : null);
  }
  function curveBox(data) {
    const c = data.curve || {}, latest = c.latest;
    if (!latest || !latest.values) return eBox("Treasury yield curve", null, h("p", {class: "muted small"}, "The yield curve isn't in the data."));
    const tenors = c.tenors && c.tenors.length ? c.tenors : FALLBACK, keys = tenors.map(t => t[0]);
    const val = (snap, k) => snap && snap.values && has(snap.values[k]) ? snap.values[k] : null;
    const series = [{name: "Latest", v: keys.map(k => val(latest, k)), col: S1}];
    if (c.month_ago && c.month_ago.values) series.push({name: "1 month ago", v: keys.map(k => val(c.month_ago, k)), col: S2});
    if (c.year_ago && c.year_ago.values) series.push({name: "1 year ago", v: keys.map(k => val(c.year_ago, k)), col: S3});
    const dates = [`Latest ${day(latest.date)}`];
    if (c.month_ago && c.month_ago.date) dates.push(`1 month ago ${day(c.month_ago.date)}`);
    if (c.year_ago && c.year_ago.date) dates.push(`1 year ago ${day(c.year_ago.date)}`);
    const chartEl = chart({x: keys.map(k => SHORT[k] || k), series, w: 900, h: 260,
      fmt: v => num(v, 2) + "%", tick: v => num(v, 1) + "%", name: "Treasury yields by time to maturity"});
    return eBox("Treasury yield curve", dates.join(" · "), chartEl,
      h("p", {class: "muted small"}, "Yields by time to maturity; higher means the Treasury pays more to borrow for longer."),
      table(["Maturity", "Latest", "1 month ago", "1 year ago"], curveRows(data)));
  }
  function historyBox(data, key, title, line, fmt, tick, col) {
    const hst = data.series && data.series[key];
    if (!hst || !Array.isArray(hst.dates) || hst.dates.length < 2)
      return eBox(title, null, h("p", {class: "muted small"}, "Not enough history to draw this."));
    const last = hst.dates[hst.dates.length - 1];
    const full = d => hst.freq === "monthly" ? dateLabel(d, "monthly") : hst.freq === "quarterly" ? dateLabel(d, "quarterly") : day(d);
    const ch = chart({x: hst.dates, series: [{name: title, v: hst.values, col}], w: 420, h: 220,
      lab: d => MON[+d.slice(5, 7) - 1] + " " + d.slice(2, 4), full, fmt, tick, name: title});
    return eBox(title, `to ${full(last)}`, ch, h("p", {class: "muted small"}, line));
  }
  function multiHistoryBox(data, entries, title, line, fmt, tick) {
    const hs = entries.map(e => ({...e, h: data.series && data.series[e.key]}))
      .filter(x => x.h && Array.isArray(x.h.dates) && x.h.dates.length >= 1);
    if (!hs.length || !hs.some(x => x.h.dates.length >= 2))
      return eBox(title, null, h("p", {class: "muted small"}, "Not enough history to draw this."));
    const dates = [...new Set(hs.flatMap(x => x.h.dates))].sort();
    const series = hs.map(x => {
      const by = new Map(x.h.dates.map((d, i) => [d, x.h.values[i]]));
      return {name: x.name, v: dates.map(d => by.has(d) ? by.get(d) : null), col: x.col};
    });
    const last = dates[dates.length - 1];
    const full = d => hs[0].h.freq === "monthly" ? dateLabel(d, "monthly") : hs[0].h.freq === "quarterly" ? dateLabel(d, "quarterly") : day(d);
    const ch = chart({x: dates, series, w: 420, h: 220,
      lab: d => MON[+d.slice(5, 7) - 1] + " " + d.slice(2, 4), full, fmt, tick, name: title});
    return eBox(title, `to ${full(last)}`, ch, h("p", {class: "muted small"}, line));
  }
  function indicatorsTable(data) {
    const inds = data.indicators || {};
    const keys = [...TABLE_ORDER.filter(k => Object.hasOwn(inds, k)), ...Object.keys(inds).filter(k => !TABLE_ORDER.includes(k))];
    const rows = keys.map(k => {
      const ind = inds[k];
      if (!ind) return null;
      const d = ind.decimals ?? 2;
      return [ind.name || k, format(ind.unit, ind.value, d), format(ind.unit, ind.prior, d), formatChange(ind), dateLabel(ind.date, ind.freq)];
    }).filter(Boolean);
    return eBox("Key indicators", "Latest reading, the one before, and the change; each row shows the date it is from.",
      table(["Indicator", "Latest", "Prior", "Change", "As of"], rows));
  }
  function empty(root) {
    document.title = "Economy · " + APP;
    root.replaceChildren(h("h1", {}, "Economy"), h("p", {class: "note"}, "No economy data is on file yet."));
  }
  function page() {
    const root = $("page");
    if (!D || (!D.as_of && !D.curve && !D.indicators)) { empty(root); return; }
    document.title = "Economy · " + APP;
    const title = summary(D);
    const meta = [D.as_of ? `As of ${day(D.as_of)}` : null, D.fetched ? `data fetched ${day(D.fetched)}` : null].filter(Boolean).join(" · ");
    const stale = D.stale && D.stale.length ? h("p", {class: "note"}, "Some readings are older than usual.") : null;
    root.replaceChildren(...[
      h("h1", {class: "rank-name"}, "Economy ", title ? h("span", {}, title) : null),
      meta ? h("p", {class: "muted"}, meta) : null,
      stale,
      h("div", {class: "tiles econ-tiles"}, TILES.map(([k, label]) => tileFor(k, label))),
      calendarBox(D),
      curveBox(D),
      h("div", {class: "econ-charts"},
        multiHistoryBox(D, [{key: "real_yield_10y", name: "Real yield", col: S1}, {key: "breakeven_10y", name: "Breakeven inflation", col: S2}],
          "Real yield and breakeven", "The 10-year inflation-protected yield and the market's expected inflation over 10 years, both in percent.", v => num(v, 2) + "%", v => num(v, 1) + "%"),
        historyBox(D, "credit_spread", "Credit spread", "Baa-rated corporate bond yields minus the 10-year Treasury yield; a wider gap means companies pay more to borrow.", v => num(v, 2) + " points", v => num(v, 1), S2),
        historyBox(D, "high_yield_spread", "High-yield spread", "The extra yield high-yield corporate bonds pay over Treasury bonds; a wider gap means riskier credit.", v => num(v, 2) + " points", v => num(v, 1), S3),
        historyBox(D, "cpi_yoy", "Consumer prices, year over year", "How fast consumer prices are rising compared with a year earlier.", v => num(v, 2) + "%", v => num(v, 1) + "%", S1),
        historyBox(D, "initial_claims", "Initial jobless claims", "The number of people filing for unemployment benefits for the first time each week.", v => num(v, 0), v => big(v), S2),
        historyBox(D, "unemployment", "Unemployment rate", "The share of people looking for work who don't have a job.", v => num(v, 1) + "%", v => num(v, 1) + "%", S3),
        historyBox(D, "retail_sales_yoy", "Retail sales, year over year", "How fast retail sales are rising compared with a year earlier.", v => num(v, 2) + "%", v => num(v, 1) + "%", S1),
        historyBox(D, "real_pce_yoy", "Real consumer spending, year over year", "How fast inflation-adjusted consumer spending is rising compared with a year earlier.", v => num(v, 2) + "%", v => num(v, 1) + "%", S2),
        historyBox(D, "consumer_sentiment", "Consumer sentiment", "How optimistic consumers say they are about the economy; higher is more optimistic.", v => num(v, 1), v => num(v, 0), S3),
        historyBox(D, "housing_starts", "Housing starts", "New homes started each month, at an annual rate in thousands.", v => num(v, 0) + " thousand", v => num(v, 0), S1)),
      indicatorsTable(D)
    ].filter(Boolean));
  }

  const load = () => wait ||= fetch("stock-data/economy.json").then(r => {
    if (r.status === 404) return {};
    if (!r.ok) throw new Error(r.status);
    return r.json();
  }).then(x => x || {}).catch(e => { wait = null; throw e; });
  function draw() {
    const root = $("page");
    if (D) { if (/^#economy/.test(location.hash)) page(); return; }
    document.title = "Economy · " + APP;
    root.replaceChildren(h("h1", {}, "Economy"), h("p", {class: "muted"}, "Loading the economy data…"));
    load().then(x => { D = x || {}; if (/^#economy/.test(location.hash)) page(); })
      .catch(e => { console.error(e); root.replaceChildren(h("h1", {}, "Economy"), h("p", {}, "Couldn't load the economy data. Reload the page to try again.")); });
  }
  return {draw, format, formatChange, dateLabel, summary, points, signed, valueText, curveRows, calendarRows,
    weekOf, daysAhead, clock, TILES};
})();
if (typeof module !== "undefined") module.exports = ECONOMY;
