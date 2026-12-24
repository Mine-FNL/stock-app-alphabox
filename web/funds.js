// The Rankings page's Funds & ETFs tab: every fund on Portfolio risk with fees, size, yield, returns and risk, from
// stock-data/funds.json (scripts/build_funds.py), with holdings, allocation and a total-return chart for each, and a compare of up to
// four. Needs ui.js. The address holds the view: #funds?sort=assets&dir=down&group=&category=&q=&open=SPY&compare=SPY,QQQ&range=5Y
"use strict";
const FUNDS = (() => {
  const INK = ["var(--s1)", "var(--s2)", "var(--s3)", "#8e6cd1"];
  const RANGES = [["1Y", "1 year"], ["3Y", "3 years"], ["5Y", "5 years"], ["All", "All"]];
  const RANGE_MONTHS = {"1Y": 12, "3Y": 36, "5Y": 60, "All": null};
  const F = {
    expense: v => pct(v, 2), assets: usd, yield: v => pct(v, 2), ret: v => sgn(v, 1),
    vol: v => pct(v, 1), dd: v => pct(v, 1), turnover: v => pct(v, 1),
    price: v => has(v) ? "$" + num(v, 2) : "–", weight: v => pct(v, 2)
  };
  const COLS = [
    {k: "t", n: "Fund", num: false, v: f => f.t},
    {k: "category", n: "Category", num: false, v: f => f.category || f.group || ""},
    {k: "expense", n: "Expense ratio", num: true, v: f => f.expense, f: F.expense},
    {k: "assets", n: "Assets", num: true, v: f => f.assets, f: F.assets},
    {k: "yield", n: "Yield", num: true, v: f => f.yield, f: F.yield},
    {k: "1Y", n: "1-year", num: true, v: f => f.returns && f.returns["1Y"], f: F.ret, tone: true},
    {k: "3Y", n: "3-year, a year", num: true, v: f => f.returns && f.returns["3Y"], f: F.ret, tone: true},
    {k: "5Y", n: "5-year, a year", num: true, v: f => f.returns && f.returns["5Y"], f: F.ret, tone: true},
    {k: "vol", n: "Volatility", num: true, v: f => f.vol, f: F.vol},
    {k: "max_drawdown", n: "Worst drawdown", num: true, v: f => f.max_drawdown, f: F.dd}
  ];
  const format = (k, v) => F[k] ? F[k](v) : "–";
  let D = null, wait = null, S = null, refs = null, byT = new Map();

  function filterFunds(funds, q) {
    const query = String(q.q || "").trim().toLowerCase();
    const group = q.group || "", category = q.category || "";
    return funds.filter(f => {
      if (group && f.group !== group) return false;
      if (category && (f.category || "") !== category) return false;
      if (!query) return true;
      return [f.t, f.name, f.category, f.group, f.family].some(s => (s || "").toLowerCase().includes(query));
    });
  }
  function sortFunds(rows, col, dir) {
    const c = COLS.find(x => x.k === col) || COLS[0], s = dir === "up" ? 1 : -1;
    return [...rows].sort((a, b) => {
      const va = c.v(a), vb = c.v(b), ha = has(va), hb = has(vb);
      if (!ha && !hb) return a.t < b.t ? -1 : a.t > b.t ? 1 : 0;
      if (!ha) return 1;
      if (!hb) return -1;
      const d = c.num ? va - vb : String(va).toLowerCase().localeCompare(String(vb).toLowerCase());
      return s * d || (a.t < b.t ? -1 : a.t > b.t ? 1 : 0);
    });
  }

  function readHash() {
    const i = location.hash.indexOf("?"), p = new URLSearchParams(i >= 0 ? location.hash.slice(i + 1) : "");
    const sort = p.get("sort") || "", col = COLS.some(c => c.k === sort) ? sort : "assets", c = COLS.find(c => c.k === col);
    const dir = p.get("dir") === "up" ? "up" : p.get("dir") === "down" ? "down" : c.num ? "down" : "up";
    const rg = k => RANGES.some(r => r[0] === p.get(k)) ? p.get(k) : "5Y";
    return {col, dir, group: p.get("group") || "", category: p.get("category") || "", q: p.get("q") || "",
            open: p.get("open") || "", compare: (p.get("compare") || "").split(",").filter(Boolean).slice(0, 4),
            range: rg("range"), cmpRange: rg("cr"), note: ""};
  }
  function sync() {
    if (!location.hash.startsWith("#funds")) return;
    const p = new URLSearchParams();
    if (S.col !== "assets" || S.dir !== "down") { p.set("sort", S.col); p.set("dir", S.dir); }
    if (S.group) p.set("group", S.group);
    if (S.category) p.set("category", S.category);
    if (S.q) p.set("q", S.q);
    if (S.open) p.set("open", S.open);
    if (S.compare.length) p.set("compare", S.compare.join(","));
    if (S.range !== "5Y") p.set("range", S.range);
    if (S.cmpRange !== "5Y") p.set("cr", S.cmpRange);
    const s = p.toString();
    history.replaceState(null, "", "#funds" + (s ? "?" + s : ""));
  }
  function norm() {
    const groups = [...new Set(D.funds.map(f => f.group).filter(Boolean))].sort();
    const cats = [...new Set(D.funds.map(f => f.category).filter(Boolean))].sort();
    if (S.group && !groups.includes(S.group)) S.group = "";
    if (S.category && !cats.includes(S.category)) S.category = "";
    S.compare = S.compare.filter((t, i, a) => byT.has(t) && a.indexOf(t) === i).slice(0, 4);
    if (S.open && !byT.has(S.open)) S.open = "";
    return {groups, cats};
  }
  const currentRows = () => sortFunds(filterFunds(D.funds, S), S.col, S.dir);
  const retVal = v => h("td", {class: tone(v)}, sgn(v, 1));

  function rangeSeg(current, pick) {
    const seg = h("div", {class: "seg"});
    RANGES.forEach(([k, label]) => seg.append(h("button", {type: "button", "aria-pressed": String(k === current),
      onclick: ev => { ev.stopPropagation(); pick(k); }}, label)));
    return seg;
  }
  function seriesFor(f, rangeKey) {
    const n = RANGE_MONTHS[rangeKey], start = n == null ? 0 : Math.max(0, D.months.length - n);
    let first = -1;
    for (let i = start; i < D.months.length; i++) if (has(f.monthly && f.monthly[i])) { first = i; break; }
    if (first < 0) return null;
    const x = D.months.slice(first), base = f.monthly[first];
    const series = [{name: f.t === D.spy ? "S&P 500 (SPY)" : f.t,
      v: f.monthly.slice(first).map(v => has(v) ? v / base * 100 : null), col: S1}];
    const spy = byT.get(D.spy);
    if (f.t !== D.spy && spy && spy.monthly && has(spy.monthly[first])) {
      const sb = spy.monthly[first];
      series.push({name: "S&P 500", v: spy.monthly.slice(first).map(v => has(v) ? v / sb * 100 : null), col: "var(--muted)"});
    }
    return {x, series};
  }
  function compareSeries(picked, rangeKey) {
    if (!picked.length) return null;
    const n = RANGE_MONTHS[rangeKey], start0 = n == null ? 0 : Math.max(0, D.months.length - n);
    let start = start0;
    for (const f of picked) {
      let first = -1;
      for (let i = start0; i < D.months.length; i++) if (has(f.monthly && f.monthly[i])) { first = i; break; }
      if (first < 0) return null;
      start = Math.max(start, first);
    }
    if (start >= D.months.length) return null;
    const x = D.months.slice(start), series = [];
    picked.forEach((f, i) => {
      const base = f.monthly[start];
      if (!has(base)) return;
      series.push({name: f.t, v: f.monthly.slice(start).map(v => has(v) ? v / base * 100 : null), col: INK[i % INK.length]});
    });
    return series.length ? {x, series} : null;
  }

  function mixBlock(title, rows) {
    return rows.length ? [h("h4", {class: "fund-sub"}, title), table([null, null], rows)] : null;
  }
  function detail(f) {
    const facts = h("dl", {class: "fund-facts"}, [
      ["Category", f.category || "–"], ["Group", f.group || "–"], ["Family", f.family || "–"],
      ["Started", f.inception ? day(f.inception) : "–"], ["Expense ratio", F.expense(f.expense)],
      ["Assets", F.assets(f.assets)], ["Yield", F.yield(f.yield)], ["Turnover", F.turnover(f.turnover)]
    ].map(([k, v]) => h("div", {class: "fund-fact" + (k === "Family" ? " fund-fact-wide" : "")}, h("dt", {}, k), h("dd", {}, v))));
    const data = seriesFor(f, S.range);
    const chartBox = h("div", {class: "box"}, h("div", {class: "fund-range"}, h("h3", {}, `${f.t} total return`),
      rangeSeg(S.range, k => { S.range = k; sync(); refresh(); })),
      data ? chart({x: data.x, lab: d => MON[+d.slice(5, 7) - 1] + " " + d.slice(2, 4), full: d => day(d),
        w: 700, h: 260, series: data.series, fmt: v => num(v, 1), tick: v => num(v, 0), name: `${f.t} total return`})
        : h("p", {class: "muted small"}, "Not enough history to draw this."),
      h("p", {class: "muted small"}, f.t === D.spy ? "Growth of $100 with dividends added back, over the period picked."
        : "Growth of $100 with dividends added back, against the S&P 500, over the period picked."));
    const retRows = [["1 month", "1M"], ["3 months", "3M"], ["6 months", "6M"], ["This year", "YTD"],
      ["1 year", "1Y"], ["3 years a year", "3Y"], ["5 years a year", "5Y"]]
      .map(([label, k]) => [label, retVal(f.returns && f.returns[k])]);
    const riskRows = [["Volatility a year", pct(f.vol, 1)], ["Sharpe, 3 years", num(f.sharpe, 2)],
      ["Worst drawdown", h("td", {}, pct(f.max_drawdown, 1),
        f.dd_from && f.dd_to ? h("div", {class: "muted small"}, `${day(f.dd_from)} to ${day(f.dd_to)}`) : null)]];
    const statsBox = h("div", {class: "box fund-stats"}, h("h3", {}, "Returns and risk"),
      table(["Period", "Return"], retRows), h("h4", {class: "fund-sub"}, "Risk"), table([null, null], riskRows));
    const holdBox = h("div", {class: "box"}, h("h3", {}, "Top holdings"),
      f.holdings && f.holdings.length ? table(["Holding", "Weight"], f.holdings.map(([sym, name, w]) =>
        [h("td", {class: "l"}, h("b", {}, sym), " ", h("span", {class: "muted small"}, name)), pct(w, 2)]))
        : h("p", {class: "muted small"}, "Holdings aren't listed for this fund."));
    const alloc = Object.entries(f.allocation || {}).sort((a, b) => b[1] - a[1]).map(([k, v]) => [k, pct(v, 1)]);
    const sectors = Object.entries(f.sectors || {}).sort((a, b) => b[1] - a[1]).map(([k, v]) => [k, pct(v, 1)]);
    const credit = Object.entries(f.bond_ratings || {}).sort((a, b) => b[1] - a[1]).map(([k, v]) => [k, pct(v, 1)]);
    if (has(f.bond_duration)) credit.push(["Average duration, years", num(f.bond_duration, 1)]);
    if (has(f.bond_maturity)) credit.push(["Average maturity, years", num(f.bond_maturity, 1)]);
    const mix = [mixBlock("Assets", alloc), mixBlock("Sectors", sectors), mixBlock("Credit quality", credit)].flat().filter(Boolean);
    const mixBox = h("div", {class: "box fund-mix"}, h("h3", {}, "Mix"),
      mix.length ? mix : h("p", {class: "muted small"}, "Allocation isn't listed for this fund."));
    return h("div", {class: "fund-detail"}, facts, h("div", {class: "fund-top"}, chartBox, statsBox), h("div", {class: "two"}, holdBox, mixBox));
  }
  function comparePanel() {
    const picked = S.compare.map(t => byT.get(t)).filter(Boolean);
    if (!picked.length) return null;
    const head = ["Measure", ...picked.map(f => h("span", {class: "fund-cmp-head"}, h("b", {}, f.t), " ",
      h("button", {type: "button", class: "fund-remove", "aria-label": `Take ${f.t} off the comparison`, title: "Take off the comparison",
        onclick: ev => { ev.stopPropagation(); toggleCompare(f.t); }}, "×")))];
    const row = (label, fn) => [label, ...picked.map(fn)];
    const text = (label, fn) => [h("td", {class: "l"}, label), ...picked.map(f => h("td", {class: "l"}, fn(f)))];
    const rows = [
      text("Category", f => f.category || "–"), text("Group", f => f.group || "–"), text("Family", f => f.family || "–"),
      text("Started", f => f.inception ? day(f.inception) : "–"),
      row("Expense ratio", f => F.expense(f.expense)), row("Assets", f => F.assets(f.assets)), row("Yield", f => F.yield(f.yield)),
      row("1-month return", f => retVal(f.returns && f.returns["1M"])),
      row("3-month return", f => retVal(f.returns && f.returns["3M"])),
      row("6-month return", f => retVal(f.returns && f.returns["6M"])),
      row("This year", f => retVal(f.returns && f.returns["YTD"])),
      row("1-year return", f => retVal(f.returns && f.returns["1Y"])),
      row("3-year return, a year", f => retVal(f.returns && f.returns["3Y"])),
      row("5-year return, a year", f => retVal(f.returns && f.returns["5Y"])),
      row("Volatility a year", f => pct(f.vol, 1)), row("Sharpe, 3 years", f => num(f.sharpe, 2)),
      row("Worst drawdown", f => h("td", {}, pct(f.max_drawdown, 1)))
    ];
    const data = compareSeries(picked, S.cmpRange);
    const chartBox = h("div", {class: "box"}, h("div", {class: "fund-range"}, h("h3", {}, "Total return"),
      rangeSeg(S.cmpRange, k => { S.cmpRange = k; sync(); refresh(); })),
      data ? chart({x: data.x, lab: d => MON[+d.slice(5, 7) - 1] + " " + d.slice(2, 4), full: d => day(d),
        w: 900, h: 260, series: data.series, fmt: v => num(v, 1), tick: v => num(v, 0), name: "Total return of the funds compared"})
        : h("p", {class: "muted small"}, "Not enough history to draw this."),
      h("p", {class: "muted small"}, "Growth of $100 with dividends added back; starts when every fund picked has data."));
    return h("div", {class: "fund-compare"}, h("h2", {}, picked.length === 1 ? `${picked[0].t} on its own` : `Comparing ${picked.length} funds`),
      chartBox, table(head, rows));
  }
  function compareButton(f) {
    const on = S.compare.includes(f.t);
    return h("button", {type: "button", class: "pf-pick", "aria-pressed": String(on),
      "aria-label": on ? `Take ${f.t} off the comparison` : `Compare ${f.t}`,
      title: on ? "Take off the comparison" : "Add to the comparison",
      onclick: ev => { ev.stopPropagation(); toggleCompare(f.t); }});
  }
  function tableView(rows) {
    if (!rows.length) return [h("p", {class: "note"}, "No funds match these filters.")];
    const out = [];
    if (rows.length !== D.funds.length) out.push(h("p", {class: "muted small"}, `Showing ${rows.length} of ${D.funds.length} funds.`));
    const head = h("tr", {}, COLS.map(c => h("th", {"aria-sort": c.k === S.col ? (S.dir === "up" ? "ascending" : "descending") : null, class: c.k === "category" ? "l" : null},
      h("button", {type: "button", title: "Sort by " + c.n, onclick: () => {
        if (S.col === c.k) S.dir = S.dir === "up" ? "down" : "up";
        else { S.col = c.k; S.dir = c.num ? "down" : "up"; }
        S.note = ""; sync(); refresh();
      }}, c.n + (c.k === S.col ? (S.dir === "up" ? " ↑" : " ↓") : "")))));
    const body = rows.flatMap(f => {
      const isOpen = S.open === f.t;
      const tr = h("tr", {class: "fund-row", onclick: ev => { if (ev.target.closest("button,a,input,select")) return; setOpen(f.t); }},
        h("td", {}, h("div", {class: "fund-cell"}, compareButton(f),
          h("button", {type: "button", class: "fund-toggle", "aria-expanded": String(isOpen), title: isOpen ? "Hide details" : "Show details",
            onclick: ev => { ev.stopPropagation(); setOpen(f.t); }},
            h("span", {class: "fund-tick"}, h("span", {class: "fund-caret", "aria-hidden": "true"}, isOpen ? "▾" : "▸"), " ", h("b", {}, f.t)),
            h("span", {class: "muted small fund-long"}, f.name || "–")))),
        h("td", {class: "l"}, h("div", {}, f.category || f.group || "–"),
          f.category && f.group ? h("div", {class: "muted small"}, f.group) : null),
        ...COLS.slice(2).map(c => { const v = c.v(f); return h("td", {class: c.tone ? tone(v) : null}, c.f(v)); }));
      return isOpen ? [tr, h("tr", {class: "fund-detail-row"}, h("td", {colspan: COLS.length}, detail(f)))] : [tr];
    });
    out.push(h("div", {class: "scroll ranks funds"}, h("table", {}, h("thead", {}, head), h("tbody", {}, body))));
    return out;
  }
  function refresh() {
    if (!refs) return;
    refs.clearBtn.hidden = !(S.q || S.group || S.category);
    refs.note.replaceChildren(S.note ? h("p", {class: "note", role: "status"}, S.note) : "");
    const cmp = comparePanel();
    refs.cmp.replaceChildren(...(cmp ? [cmp] : []));
    refs.body.replaceChildren(...tableView(currentRows()));
  }
  function setOpen(t) { S.open = S.open === t ? "" : t; S.note = ""; sync(); refresh(); }
  function toggleCompare(t) {
    const i = S.compare.indexOf(t);
    if (i >= 0) { S.compare.splice(i, 1); S.note = ""; }
    else if (S.compare.length >= 4) S.note = "Up to four funds can be compared at once.";
    else { S.compare.push(t); S.note = ""; }
    sync(); refresh();
  }
  function selectField(labelText, first, opts, value, fn) {
    const e = h("select", {onchange: ev => fn(ev.target.value)},
      h("option", {value: ""}, first), opts.map(o => h("option", {value: o}, o)));
    e.value = value && opts.includes(value) ? value : "";
    return h("label", {}, labelText, e);
  }
  function saveCsv(rows) {
    const q = v => v == null ? "" : /[",\n]/.test(v) ? `"${String(v).replace(/"/g, '""')}"` : v;
    const keys = ["1M", "3M", "6M", "YTD", "1Y", "3Y", "5Y"];
    const head = ["Ticker", "Name", "Category", "Group", "Family", "Expense ratio", "Assets", "Yield", ...keys,
      "Volatility", "Sharpe", "Worst drawdown", "Started"];
    const data = rows.map(f => [f.t, f.name, f.category, f.group, f.family, f.expense, f.assets, f.yield,
      ...keys.map(k => f.returns ? f.returns[k] : null), f.vol, f.sharpe, f.max_drawdown, f.inception]);
    const a = h("a", {download: "funds.csv", href: URL.createObjectURL(new Blob([[head, ...data].map(r => r.map(q).join(",")).join("\n")], {type: "text/csv"}))});
    a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }

  function page() {
    const root = $("page"), {groups, cats} = norm();
    document.title = "Funds & ETFs · " + APP;
    if (!D.funds.length) {
      root.replaceChildren(h("h1", {}, "Funds & ETFs"), h("p", {class: "note"}, "No funds in the data."));
      refs = null; return;
    }
    const input = h("input", {class: "field", type: "search", placeholder: "Ticker, name or category", value: S.q,
      oninput: ev => { S.q = ev.target.value; S.note = ""; sync(); refresh(); }});
    const groupSel = selectField("Group", "Every group", groups, S.group, v => { S.group = v; S.note = ""; sync(); refresh(); });
    const catSel = selectField("Category", "Every category", cats, S.category, v => { S.category = v; S.note = ""; sync(); refresh(); });
    const clearBtn = h("button", {class: "btn fund-clear", type: "button", onclick: () => {
      S.q = ""; S.group = ""; S.category = ""; S.note = ""; input.value = "";
      groupSel.querySelector("select").value = ""; catSel.querySelector("select").value = "";
      sync(); refresh();
    }}, "Clear filters");
    const csvBtn = h("button", {class: "btn fund-csv", type: "button", onclick: () => saveCsv(currentRows())}, glyph("download"), "Download as CSV");
    const note = h("div", {}), cmp = h("div", {}), body = h("div", {});
    refs = {input, groupSel, catSel, clearBtn, note, cmp, body};
    root.replaceChildren(
      h("h1", {class: "rank-name"}, "Funds & ETFs ", h("span", {}, `${D.funds.length} funds and ETFs · prices to ${D.as_of ? day(D.as_of) : "–"}`)),
      h("p", {class: "muted"}, "Click a fund for holdings, allocation and its chart. Tick up to four to compare."),
      h("div", {class: "set rank-filters fund-filters"}, h("label", {}, "Search", input), groupSel, catSel, clearBtn, csvBtn),
      note, cmp, body,
      how("Returns include dividends and splits; 3-year and 5-year returns are a year, and volatility and Sharpe use the last three years (or since the fund started). Worst drawdown is the deepest fall from a high since 2007 or the fund's start.",
        "Expense ratio, yield and holdings are each fund's latest reported figures; a dash means that figure isn't in the data."));
    refresh();
  }

  const load = () => wait ||= fetch("stock-data/funds.json").then(r => { if (!r.ok) throw new Error(r.status); return r.json(); })
    .then(x => { byT = new Map(x.funds.map(f => [f.t, f])); return x; })
    .catch(e => { wait = null; throw e; });
  function draw() {
    S = readHash();
    if (D) { page(); return; }
    const root = $("page");
    root.replaceChildren(h("h1", {}, "Funds & ETFs"), h("p", {class: "muted"}, "Loading the funds…"));
    load().then(x => { D = x; if (/^#funds/.test(location.hash)) page(); })
      .catch(e => { console.error(e); root.replaceChildren(h("h1", {}, "Funds & ETFs"), h("p", {}, "Couldn't load the funds. Reload the page to try again.")); });
  }
  return {draw, filterFunds, sortFunds, format, COLS};
})();
if (typeof module !== "undefined") module.exports = FUNDS;
