// The Rankings page's Economy tab: US Treasury yields, the policy rate, inflation, jobs and growth, from
// stock-data/economy.json (scripts/build_economy.py). Needs ui.js. ECONOMY.draw fills the page; the address is #economy.
"use strict";
const ECONOMY = (() => {
  const FALLBACK = [["1M", "1 month"], ["3M", "3 months"], ["6M", "6 months"], ["1Y", "1 year"], ["2Y", "2 years"],
    ["3Y", "3 years"], ["5Y", "5 years"], ["7Y", "7 years"], ["10Y", "10 years"], ["20Y", "20 years"], ["30Y", "30 years"]];
  const SHORT = {"1M": "1 mo", "3M": "3 mo", "6M": "6 mo", "1Y": "1 yr", "2Y": "2 yr", "3Y": "3 yr",
    "5Y": "5 yr", "7Y": "7 yr", "10Y": "10 yr", "20Y": "20 yr", "30Y": "30 yr"};
  const TILES = [
    ["fed_funds", "Federal funds rate"],
    ["treasury_10y", "10-year Treasury yield"],
    ["spread_10y_2y", "10-year minus 2-year, points"],
    ["cpi_yoy", "Consumer prices, year over year"],
    ["unemployment", "Unemployment rate"],
    ["gdp_growth", "Real gross domestic product, annualized"]
  ];
  const TABLE_ORDER = ["fed_funds", "treasury_10y", "spread_10y_2y", "spread_10y_3m", "credit_spread", "cpi_yoy",
    "core_cpi_yoy", "pce_yoy", "unemployment", "payrolls", "gdp_growth", "gdp_yoy", "industrial_production_yoy", "vix", "oil"];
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
    if (unit === "dollars a barrel") return (v < 0 ? "-$" : "$") + num(Math.abs(v), d);
    return num(v, d);
  }
  function formatChange(ind) {
    if (!ind || !has(ind.change)) return "–";
    const d = ind.decimals ?? 2;
    if (ind.unit === "jobs") return signed(ind.change, 0) + " jobs";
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
      curveBox(D),
      h("div", {class: "econ-charts"},
        historyBox(D, "credit_spread", "Credit spread", "Baa-rated corporate bond yields minus the 10-year Treasury yield; a wider gap means companies pay more to borrow.", v => num(v, 2) + " points", v => num(v, 1), S2),
        historyBox(D, "cpi_yoy", "Consumer prices, year over year", "How fast consumer prices are rising compared with a year earlier.", v => num(v, 2) + "%", v => num(v, 1) + "%", S1),
        historyBox(D, "unemployment", "Unemployment rate", "The share of people looking for work who don't have a job.", v => num(v, 1) + "%", v => num(v, 1) + "%", S3)),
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
  return {draw, format, formatChange, dateLabel, summary, points, signed, valueText, curveRows, TILES};
})();
if (typeof module !== "undefined") module.exports = ECONOMY;
