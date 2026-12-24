// The Markets page: sector and industry heat maps, movers, factor performance and market breadth, from
// stock-data/markets.json (scripts/build_markets.py). Needs ui.js. MARKETS.draw() fills the page; the address holds the
// view: #?period=3M&sector=Technology&vs=all
"use strict";
const MARKETS = (() => {
  const PERIODS = ["1M", "3M", "YTD", "1Y"];
  const PERF_PERIODS = ["1M", "3M", "6M", "YTD", "1Y"];
  const SPAN = {"1M": "1 month", "3M": "3 months", "6M": "6 months", "YTD": "This year", "1Y": "1 year"};
  const FACTOR = {all: "All six together", value: "Value", quality: "Quality", growth: "Growth", momentum: "Momentum",
    stability: "Stability", payout: "Payout"};
  let D = null, wait = null, S = {period: "3M", sector: "", vs: "all"}, bound = false;

  // ---- pure helpers (also exported for tests)
  const finite = v => typeof v === "number" && Number.isFinite(v);
  function lineReturn(line, from, key) {
    if (!Array.isArray(line) || !line.length || !from || typeof from !== "object") return null;
    const i = from[key];
    if (!Number.isInteger(i) || i < 0 || i >= line.length) return null;
    const a = line[i], b = line[line.length - 1];
    return finite(a) && finite(b) && a > 0 ? b / a - 1 : null;
  }
  function spreadAt(row, vs, key) {
    const cell = row && row[vs] && row[vs][key];
    if (!cell) return null;
    if (finite(cell.spread)) return cell.spread;
    return finite(cell.top) && finite(cell.bottom) ? cell.top - cell.bottom : null;
  }
  function heatAlpha(v, scale) {
    if (!finite(v) || !finite(scale) || scale <= 0) return 0;
    return Math.round(Math.min(1, Math.abs(v) / scale) * 45);
  }
  function sortByPeriod(rows, key, pick) {
    const get = pick || (r => r && r.ret ? r.ret[key] : null);
    const label = r => String((r && (r.name || r.t || r.key)) || "");
    return [...(rows || [])].sort((a, b) => {
      const x0 = get(a), y0 = get(b), x = finite(x0) ? x0 : null, y = finite(y0) ? y0 : null;
      if (x == null && y == null) return label(a).localeCompare(label(b));
      if (x == null) return 1;
      if (y == null) return -1;
      return y - x || label(a).localeCompare(label(b));
    });
  }

  // ---- view
  const readHash = (hash = typeof location !== "undefined" ? location.hash : "") => {
    const i = hash.indexOf("?"), p = new URLSearchParams(i >= 0 ? hash.slice(i + 1) : "");
    return {
      period: PERIODS.includes(p.get("period")) ? p.get("period") : "3M",
      sector: p.get("sector") || "",
      vs: p.get("vs") === "peer" ? "peer" : "all",
    };
  };
  const hashFor = s => {
    const p = new URLSearchParams();
    if (s.period && s.period !== "3M") p.set("period", s.period);
    if (s.sector) p.set("sector", s.sector);
    if (s.vs && s.vs !== "all") p.set("vs", s.vs);
    const q = p.toString();
    return "#" + (q ? "?" + q : "");
  };
  const sync = () => {
    if (typeof history !== "undefined" && history.replaceState) history.replaceState(null, "", hashFor(S));
  };
  const shortName = n => !n ? "" : n.length > 28 ? n.slice(0, 27).trim() + "…" : n;
  const heatTd = (v, scale) => {
    const e = h("td", {class: "mkt-num"}, has(v) ? sgn(v) : "–");
    const a = heatAlpha(v, scale);
    if (a) e.style.background = `color-mix(in srgb, var(--${v < 0 ? "s2" : "s1"}) ${a}%, var(--card))`;
    return e;
  };
  const scaleOf = rows => {
    let m = 0;
    for (const r of rows || []) for (const k of PERF_PERIODS) {
      const v = r.ret && r.ret[k];
      if (has(v)) m = Math.max(m, Math.abs(v));
    }
    return Math.max(m, .02);
  };
  const panel = (sub, ...kids) => h("div", {class: "box mkt-panel"}, sub ? h("div", {class: "muted small mkt-sub"}, sub) : null, ...kids);
  const econText = ind => {
    if (!ind || !has(ind.value)) return "–";
    const d = ind.decimals ?? 2, v = ind.value;
    if (ind.unit === "percent") return num(v, d) + "%";
    if (ind.unit === "percentage points") return (v > 0 ? "+" : "") + num(v, d);
    if (ind.unit === "index") return num(v, d);
    if (ind.unit === "dollars a barrel") return (v < 0 ? "-$" : "$") + num(Math.abs(v), d);
    return num(v, d);
  };

  function sectorTable(sectors) {
    const rows = sortByPeriod(sectors, S.period), scale = scaleOf(rows);
    const body = rows.map(r => [
      h("td", {class: "l mkt-name"}, r.name),
      h("td", {class: "mkt-num"}, has(r.n) ? r.n.toLocaleString("en-US") : "–"),
      ...PERF_PERIODS.map(k => heatTd(r.ret && r.ret[k], scale)),
    ]);
    return table(["Sector", "Companies", ...PERF_PERIODS.map(k => SPAN[k])], body);
  }

  function industryTable(industries) {
    const rows = sortByPeriod(industries, S.period), scale = scaleOf(rows);
    const body = rows.map(r => [
      h("td", {class: "l mkt-name"}, r.name),
      h("td", {class: "l muted small"}, r.sector || "–"),
      h("td", {class: "mkt-num"}, has(r.n) ? r.n.toLocaleString("en-US") : "–"),
      ...PERF_PERIODS.map(k => heatTd(r.ret && r.ret[k], scale)),
    ]);
    return table(["Industry", "Sector", "Companies", ...PERF_PERIODS.map(k => SPAN[k])], body);
  }

  function moverBox(title, list) {
    const body = (list || []).map(r => [
      h("td", {class: "l"}, h("a", {href: "company.html#" + encodeURIComponent(r.t), title: r.name || r.t}, h("b", {}, r.t)),
        r.name ? h("span", {class: "muted small"}, " " + shortName(r.name)) : ""),
      h("td", {class: "l small"}, r.sector || "–"),
      h("td", {class: tone(r.ret)}, sgn(r.ret)),
      h("td", {}, usd(r.cap)),
    ]);
    return box(title, null, body.length ? table(["Company", "Sector", "Return", "Market value"], body)
      : h("p", {class: "muted small"}, "No companies on file for this period."));
  }

  function factorTable(factors) {
    const vsSeg = h("div", {class: "seg", role: "group", "aria-label": "Factors scored against"}, [
      ["all", "Whole market"], ["peer", "Own industry or sector"],
    ].map(([k, n]) => h("button", {type: "button", "aria-pressed": String(k === S.vs), onclick: ev => {
      S.vs = k;
      for (const b of vsSeg.querySelectorAll("button")) b.setAttribute("aria-pressed", String(b === ev.currentTarget));
      sync(); page();
    }}, n)));
    const rows = sortByPeriod(factors, S.period, r => spreadAt(r, S.vs, S.period));
    const body = rows.map(r => {
      const cell = (r[S.vs] && r[S.vs][S.period]) || {}, spread = spreadAt(r, S.vs, S.period);
      return [
        h("td", {class: "l"}, FACTOR[r.key] || r.key),
        h("td", {class: tone(cell.top)}, sgn(cell.top)),
        h("td", {class: tone(cell.bottom)}, sgn(cell.bottom)),
        h("td", {class: tone(spread)}, pts(spread)),
        h("td", {}, r.n && has(r.n[S.vs]) ? r.n[S.vs].toLocaleString("en-US") : "–"),
      ];
    });
    return [
      h("div", {class: "set"}, vsSeg),
      body.length ? h("div", {class: "mkt-factor"}, table(["Factor", "Best fifth", "Worst fifth", "Best less worst", "Companies in each"], body))
        : h("p", {class: "muted small"}, "No factor returns are on file."),
    ];
  }

  function breadthTable(B) {
    if (!B || !B.all) return h("p", {class: "muted small"}, "No breadth data is on file.");
    const rowFor = (label, counts) => [
      h("td", {class: "l"}, label),
      h("td", {}, counts && counts[S.period] && has(counts[S.period].n) ? counts[S.period].n.toLocaleString("en-US") : "–"),
      ...PERIODS.map(k => {
        const up = counts && counts[k] ? counts[k].up : null;
        return h("td", {class: has(up) ? tone(up - .5) : null}, pct(up, 0));
      }),
    ];
    const body = [rowFor("All companies", B.all)];
    for (const b of B.buckets || []) body.push(rowFor(b.label, B.by_size && B.by_size[b.key]));
    return table(["Size", `Companies, ${SPAN[S.period].toLowerCase()}`, ...PERIODS.map(k => SPAN[k])], body);
  }

  function economySection(E) {
    if (!E || !E.indicators) return null;
    const defs = [["fed_funds", "Federal funds rate"], ["treasury_10y", "10-year Treasury yield"],
      ["spread_10y_2y", "10-year minus 2-year, points"], ["credit_spread", "Credit spread, points"],
      ["vix", "VIX"], ["oil", "WTI crude, $ a barrel"]];
    const keys = defs.filter(([k]) => E.indicators[k]);
    if (!keys.length) return null;
    return [
      h("h2", {}, "Rates and volatility"),
      E.as_of ? h("p", {class: "muted small"}, `Readings to ${day(E.as_of)}`) : null,
      h("div", {class: "tiles mkt-tiles"}, keys.map(([k, label]) => tile(econText(E.indicators[k]), label))),
    ];
  }

  function page() {
    const root = $("page");
    document.title = "Markets · " + APP;
    if (!D) { root.replaceChildren(h("h1", {}, "Markets"), h("p", {class: "muted"}, "No market data is on file yet.")); return; }
    const sectors = D.sectors || [], industries = D.industries || [];
    if (S.sector && !sectors.some(s => s.name === S.sector)) S.sector = "";
    const periodSeg = h("div", {class: "seg", role: "group", "aria-label": "Period"}, PERIODS.map(k =>
      h("button", {type: "button", "aria-pressed": String(k === S.period), onclick: ev => {
        S.period = k;
        for (const b of periodSeg.querySelectorAll("button")) b.setAttribute("aria-pressed", String(b === ev.currentTarget));
        sync(); page();
      }}, SPAN[k])));
    const spyRet = D.summary && D.summary.spy && D.summary.spy.returns ? D.summary.spy.returns[S.period] : null;
    const best = D.summary && D.summary.best_sector ? D.summary.best_sector[S.period] : null;
    const worst = D.summary && D.summary.worst_sector ? D.summary.worst_sector[S.period] : null;
    const br = D.breadth && D.breadth.all ? D.breadth.all[S.period] : null;
    const tiles = h("div", {class: "tiles mkt-tiles"}, [
      tile(h("span", {class: tone(spyRet)}, sgn(spyRet)), `S&P 500, ${SPAN[S.period].toLowerCase()}`),
      tile(h("span", {class: tone(best && best.ret)}, sgn(best && best.ret)), best ? `best sector: ${best.name}` : "best sector"),
      tile(h("span", {class: tone(worst && worst.ret)}, sgn(worst && worst.ret)), worst ? `worst sector: ${worst.name}` : "worst sector"),
      tile(br && has(br.up) ? pct(br.up, 0) : "–", `companies up over ${SPAN[S.period].toLowerCase()}`),
    ]);

    const sectorSel = h("select", {onchange: ev => { S.sector = ev.target.value; sync(); page(); }},
      [["", "Every sector"], ...sectors.map(s => [s.name, s.name])].map(([v, n]) => h("option", {value: v}, n)));
    sectorSel.value = S.sector;
    const inds = S.sector ? industries.filter(r => r.sector === S.sector) : industries;
    const mov = D.movers && D.movers[S.period];
    const meta = D.as_of ? `Prices to ${day(D.as_of)}` : "";

    root.replaceChildren(...[
      h("h1", {}, "Markets"),
      meta ? h("p", {class: "muted"}, meta) : null,
      h("div", {class: "set rank-filters mkt-controls"}, periodSeg),
      tiles,
      ...(economySection(D.economy) || []),
      h("h2", {}, "Sectors"),
      panel("Total return of every company in the sector, weighted by market value; blue is up and orange is down.",
        sectors.length ? sectorTable(sectors) : h("p", {class: "muted small"}, "No sector returns are on file.")),
      h("h2", {}, "Industries"),
      panel("The same, one level down; pick a sector to filter.",
        industries.length ? h("div", {class: "mkt-filter"}, h("label", {}, "Sector", sectorSel)) : null,
        industries.length ? (inds.length ? industryTable(inds) : h("p", {class: "muted small"}, "No industries on file for this sector."))
          : h("p", {class: "muted small"}, "No industry returns are on file.")),
      h("h2", {}, "Movers"),
      mov ? h("div", {class: "two"}, moverBox(`Best movers, ${SPAN[S.period].toLowerCase()}`, mov.best),
        moverBox(`Worst movers, ${SPAN[S.period].toLowerCase()}`, mov.worst))
        : h("p", {class: "muted small"}, "No movers are on file."),
      h("h2", {}, "Factors"),
      panel(`Best-scoring fifth's return less the worst fifth's over ${SPAN[S.period].toLowerCase()}; above zero means high scores were rewarded.`,
        ...factorTable(D.factors || [])),
      h("h2", {}, "Market breadth"),
      panel("Share of companies whose share price rose over each period, by market value; price change only, dividends not counted.",
        breadthTable(D.breadth)),
    ].filter(Boolean));
  }

  function draw() {
    S = readHash();
    if (!bound && typeof addEventListener !== "undefined") {
      bound = true;
      addEventListener("hashchange", () => { S = readHash(); page(); });
    }
    const root = $("page");
    if (D) { page(); return; }
    fetch("stock-data/markets.json").then(r => { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(x => { D = x || {}; page(); })
      .catch(e => {
        console.error(e);
        const empty = D && D.v ? page : () => root.replaceChildren(h("h1", {}, "Markets"),
          h("p", {class: "muted"}, "The market data hasn't been built yet, or couldn't be loaded. Reload the page to try again."));
        empty();
      });
  }
  return {draw, lineReturn, spreadAt, heatAlpha, sortByPeriod, PERIODS, PERF_PERIODS, SPAN, readHash, hashFor};
})();
if (typeof module !== "undefined") module.exports = MARKETS;
