// The search box and what the Market Overview (the home, index.html) and Research (a company's sheet, company.html) share.
// Needs ui.js. A page calls start(route) once its own code is in: it loads the list of companies, then routes on every change of address.
"use strict";
const DATA = "stock-data/";
let IX = null, C = null, AT = {tab: "des", sub: ""};      // C is the open company, set only on company.html
// a link to a company: within the page on company.html, to company.html from the home; and back to the home's screener and compare
const SHEET = $("tabs") ? "" : "company.html", HOME = SHEET ? "" : "./";
// the screens: id, code (Bloomberg's own where it has one), name
const TABS = [
  ["des", "DES", "Summary"],
  ["prof", "PRO", "Profile"],
  ["lens", "LENS", "Factor lenses"],
  ["ern", "ERN", "Latest quarter"],
  ["anr", "ANR", "Analysts"],
  ["val", "VAL", "Valuation"],
  ["mod", "MOD", "Valuation models"],
  ["fa", "FA", "Financials"],
  ["debt", "DEBT", "Debt and accounts"],
  ["div", "DVD", "Dividends"],
  ["gp", "GP", "Price"],
  ["vol", "VOL", "Volatility"],
  ["mac", "MAC", "Macro"],
  ["opt", "OPT", "Options"],
  ["tech", "TECH", "Technicals"],
  ["season", "SEAS", "Seasonality"],
  ["rv", "RV", "Peers"],
  ["cf", "CF", "Filings"],
  ["news", "NEWS", "News"],
  ["trns", "TRNS", "Transcripts"],
  ["own", "OWN", "Fund holders"],
  ["inst", "INST", "Institutions"],
  ["all", "ALL", "Full report"]];
const to = (tab, sub, tick) => SHEET + "#" + encodeURIComponent(tick || C.t) + (tab === "des" ? "" : "/" + tab + (sub ? "/" + sub : ""));
const LENS = {value: ["Value", "how cheap it is for what it earns and owns"], quality: ["Quality", "how much it earns on what it uses, and whether the profit is cash"], growth: ["Growth", "how fast sales and margins are rising"], momentum: ["Momentum", "how the share price has done lately"], stability: ["Stability", "how steady the price is, and how little debt it carries"], payout: ["Payout", "what it hands back to shareholders"]};
// looking up
const key = "stocks-recent", recent = () => { try { return JSON.parse(localStorage.getItem(key)) || []; } catch { return []; } };
const row = t => IX.list.find(x => x[0] === t), f = t => t.toUpperCase().replace(/[.\-/ ]/g, "");
function tickers(q) { const u = q.trim().toUpperCase(); if (!u) return []; const a = [], b = [], c = [], d = []; for (const r of IX.list) { const n = (r[1] || "").toUpperCase(); if (f(r[0]) === f(u)) a.push(r); else if (f(r[0]).startsWith(f(u))) b.push(r); else if (n.startsWith(u)) c.push(r); else if (n.includes(u)) d.push(r); } const al = Object.keys(IX.alias).find(t => f(t) === f(u)); if (al && !a.length) a.push([al, (row(IX.alias[al]) || [])[1]]); return u.length >= 4 ? [...a, ...c, ...b, ...d] : [...a, ...b, ...c, ...d]; }
const screens = w => { const u = w.trim().toUpperCase(); return u.length < 2 ? [] : TABS.filter(([, code, name]) => code === u).concat(TABS.filter(([, code, name]) => code !== u && (code.startsWith(u) || name.toUpperCase().split(" ").some(z => z.startsWith(u))))); };
// One box: a ticker or name opens the company on the screen you're on; "AAPL RV" opens a screen; with a company open, "RV" or "dividend" does too.
function search(q) {
  const w = q.trim().split(/\s+/).filter(Boolean), out = [], keep = C && AT.tab !== "des" ? [AT.tab, AT.sub] : ["des", ""];
  if (!w.length) return recent().filter(row).slice(0, 8).map(t => ({b: t, s: row(t)[1], go: to(keep[0], keep[1], t)}));
  if (w.length > 1) { const tick = w.slice(0, -1).join(" "), hit = tickers(tick)[0]; if (hit && (f(hit[0]) === f(tick) || tick.length >= 4)) for (const z of screens(w[w.length - 1])) out.push({b: `${hit[0]} ${z[1]}`, s: `${z[2]}, ${hit[1]}`, go: to(z[0], "", hit[0])}); }
  const own_ = [];
  if (C) { for (const z of screens(q)) own_.push({b: `${C.t} ${z[1]}`, s: z[2], go: to(z[0])}); if (q.trim().length > 3) { const u = q.trim().toLowerCase(); for (const [k, v] of Object.entries(LENS)) if (v[0].toLowerCase().startsWith(u)) own_.push({b: C.t, s: v[0] + " lens", go: to("lens", k)}); for (const [k, m] of Object.entries(IX.metrics)) if (has(C.m[k]) && m[1].toLowerCase().includes(u)) own_.push({b: C.t, s: m[1], go: to("lens", k)}); } }
  const hits = tickers(q).map(r => ({b: r[0], s: r[1], go: to(keep[0], keep[1], r[0]), exact: f(r[0]) === f(q)}));
  return [...out, ...hits.filter(x => x.exact), ...own_.slice(0, 4), ...hits.filter(x => !x.exact)].slice(0, 9);
}
const SAYS = {des: "The case for and against, with the key data", prof: "The company's description, size, headquarters, executives and pay, governance risk", lens: "Six factor scores, down to each measure and its ranking", ern: "The latest results against the quarter and year before", anr: "Analyst estimates, price targets, ratings and recent changes", inst: "The largest managers reporting holdings of the shares, and how many report", val: "Multiples, and the growth today's price needs", mod: "Cost of capital, dividend and cash flow models, values, implied growth and multiples from the reported figures", fa: "The accounts by quarter or year, any row drawn", debt: "Debt, cash, where the money went and warning scores", div: "Dividends a share, yield, payout, safety checks, growth and peers", gp: "Returns and risk against the S&P 500", vol: "How much the price moves: cone, history, five measures and a model surface", mac: "How the price moves with rates, credit, the dollar, oil and gold", opt: "Option prices and the smile, witching dates, leveraged liquidations and perpetual liquidations", tech: "Price against its averages and range, relative strength to the S&P 500, RSI, MACD, Bollinger bands, stochastic, ATR, ADX, volume, pivot levels and conditions", season: "How the price has changed by month of the year and day of the week", rv: "Every peer, sorted any way, and a plot of any two measures", cf: "What the company has told the SEC", news: "Recent company headlines, newest first", trns: "Recent earnings-call transcripts, newest first", own: "US mutual funds and ETFs holding shares, and the largest of them", all: "Everything on one page, to read through or print"};
const codes = () => table(["Type after a ticker", h("span", {class: "l"}, "Screen"), h("span", {class: "l"}, "What it shows")], TABS.map(([id, code, name]) => [h("td", {}, h("kbd", {}, code)), h("td", {class: "l"}, C ? h("a", {href: to(id), onclick: () => $("help").close()}, name) : name), h("td", {class: "w l"}, SAYS[id])]));
function help() { $("help").replaceChildren(h("h3", {}, "Getting around"), h("p", {class: "small"}, "Type a ticker, or a ticker and a code such as ", h("kbd", {}, "AAPL RV"), ". With a company open, type a code or a measure's name on its own. A new ticker opens on the screen you're on."), h("p", {class: "small"}, h("kbd", {}, "/"), " search   ", h("kbd", {}, "1"), " to ", h("kbd", {}, "9"), " screens in order   ", h("kbd", {}, "0"), " full report   ", h("kbd", {}, "?"), " this list"), codes(), h("button", {class: "icon", style: "padding:0 14px", onclick: () => $("help").close()}, "Close")); $("help").showModal(); }
const inp = $("q"), list = $("list"); let hits = [], sel = 0;
const close_ = () => { list.hidden = true; inp.setAttribute("aria-expanded", "false"); inp.removeAttribute("aria-activedescendant"); };
const go = x => { close_(); inp.value = ""; inp.blur(); if (!x.go.startsWith("#")) location.href = x.go; else location.hash === x.go ? scrollTo(0, 0) : location.hash = x.go; };
function paint() { list.replaceChildren(...hits.map((r, i) => h("li", {role: "option", id: "o" + i, "aria-selected": String(i === sel), onpointerdown: e => e.preventDefault(), onclick: () => go(r)}, h("b", {}, r.b), h("span", {}, r.s || "")))); list.hidden = !hits.length; inp.setAttribute("aria-expanded", String(!!hits.length)); hits.length ? inp.setAttribute("aria-activedescendant", "o" + sel) : inp.removeAttribute("aria-activedescendant"); }
const look = () => { if (!IX) return; hits = search(inp.value); sel = 0; paint(); };
inp.addEventListener("input", look); inp.addEventListener("focus", look); inp.addEventListener("blur", close_);
inp.addEventListener("keydown", e => { if (e.key === "ArrowDown" || e.key === "ArrowUp") { if (!hits.length) return; e.preventDefault(); sel = (sel + (e.key === "ArrowDown" ? 1 : hits.length - 1)) % hits.length; paint(); } else if (e.key === "Enter" && inp.value.trim()) go(hits[sel] || {go: to("des", "", inp.value.trim().toUpperCase())}); else if (e.key === "Escape") { close_(); inp.blur(); } });
$("keys").addEventListener("click", () => IX && help());
addEventListener("keydown", e => { if (e.metaKey || e.ctrlKey || e.altKey || /^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName) || $("help").open) return; if (e.key === "/") { e.preventDefault(); inp.focus(); } else if (e.key === "?" && IX) help(); else if (C && /^[0-9]$/.test(e.key)) location.hash = to(TABS[e.key === "0" ? TABS.length - 1 : +e.key - 1][0]); });
function start(route) { fetch(DATA + "index.json").then(r => { if (!r.ok) throw new Error(r.status); return r.json(); }).then(x => { IX = x; addEventListener("hashchange", route); route(); }).catch(() => $("page").replaceChildren(h("h1", {}, "Research"), h("p", {}, "Couldn't load the list of companies. Reload the page to try again."))); }
