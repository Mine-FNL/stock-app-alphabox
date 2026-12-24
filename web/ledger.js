// Holdings & P&L ledger: transactions to first-in, first-out lots, cost basis and profit, with no page in it so
// tests/test_portfolio_ledger.py can check it in node. Long only; fees are added to buys and taken off sells.
"use strict";
const LEDGER = (() => {
  const KINDS = {buy: "Buy", sell: "Sell", dividend: "Dividend"};
  const HEADER = ["Kind", "Ticker", "Date", "Shares", "Price", "Fee", "Note"];
  const ALIAS = {
    kind: ["kind", "action", "type", "transactiontype", "side", "activity"],
    ticker: ["ticker", "symbol", "stock", "security"],
    date: ["date", "tradedate", "transactiondate", "activitydate"],
    shares: ["shares", "quantity", "qty", "units"],
    price: ["price", "pricepershare", "tradeprice", "shareprice", "dividendpershare"],
    fee: ["fee", "fees", "commission", "commissions", "feesandcommissions", "tax", "withholding"],
    note: ["note", "notes", "memo", "description", "comment", "comments"]
  };
  const norm = s => String(s ?? "").toLowerCase().replace(/[^a-z0-9]/g, "");

  const toNumber = v => {
    if (typeof v === "number") return Number.isFinite(v) ? v : null;
    if (v == null) return null;
    let s = String(v).trim().replace(/[$,\s]/g, ""); if (!s) return null;
    if (/^\(.*\)$/.test(s)) s = "-" + s.slice(1, -1);
    if (!/^[-+]?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?$/i.test(s)) return null;
    const x = +s; return Number.isFinite(x) ? x : null;
  };
  const isoDate = s => {
    if (typeof s !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(s)) return false;
    const [y, m, d] = s.split("-").map(Number), t = new Date(Date.UTC(y, m - 1, d));
    return y >= 1900 && y <= 2200 && t.getUTCFullYear() === y && t.getUTCMonth() === m - 1 && t.getUTCDate() === d;
  };
  const normalizeKind = k => {
    const s = String(k ?? "").trim().toLowerCase();
    if (["buy", "purchase", "bought", "b"].includes(s)) return "buy";
    if (["sell", "sale", "sold", "s"].includes(s)) return "sell";
    if (["dividend", "dividends", "div"].includes(s)) return "dividend";
    return null;
  };
  const tickerOf = t => String(t ?? "").trim().toUpperCase().replace(/^\$/, "");
  const feeOf = f => f == null || String(f).trim() === "" ? 0 : toNumber(f);

  function check(raw) {
    if (!raw || typeof raw !== "object") return {errors: ["Not a transaction."]};
    const errors = [], kind = normalizeKind(raw.kind), ticker = tickerOf(raw.ticker), date = String(raw.date ?? "").trim();
    const shares = toNumber(raw.shares), price = toNumber(raw.price), fee = feeOf(raw.fee);
    if (!kind) errors.push("kind must be Buy, Sell or Dividend");
    if (!ticker) errors.push("ticker is missing");
    if (!isoDate(date)) errors.push("date must be YYYY-MM-DD");
    if (!(shares > 0)) errors.push("shares must be more than 0");
    if (!(price >= 0)) errors.push("price must be 0 or more");
    if (!(fee >= 0)) errors.push("fee must be 0 or more");
    if (errors.length) return {errors};
    return {tx: {kind, ticker, date, shares, price, fee, note: String(raw.note ?? "").trim(), id: raw.id}, errors: []};
  }

  // transactions in date order (same day: the order given) to open lots, per-ticker summaries and totals.
  // opts: {close(ticker), name(ticker)}. A missing latest close gives nulls, shown as dashes.
  function compute(txs, opts = {}) {
    const closeOf = t => { const v = typeof opts.close === "function" ? opts.close(t) : opts.close && opts.close[t]; return v != null && Number.isFinite(+v) ? +v : null; };
    const nameOf = t => typeof opts.name === "function" ? opts.name(t) : (opts.name && opts.name[t]) || "";
    const fail = errors => ({errors, positions: [], lots: [], totals: null});
    if (!Array.isArray(txs)) return fail(["Transactions must be a list."]);
    const errors = [], list = [];
    txs.forEach((raw, i) => {
      const r = check(raw);
      if (r.errors.length) errors.push(...r.errors.map(e => `Row ${i + 1}: ${e}`));
      else list.push({...r.tx, index: i});
    });
    if (errors.length) return fail(errors);
    list.sort((a, b) => a.date.localeCompare(b.date) || a.index - b.index);

    const lots = [], by = new Map();
    const pos = t => {
      if (!by.has(t)) by.set(t, {ticker: t, name: String(nameOf(t) || ""), shares: 0, costBasis: 0, avgCost: null, close: null, marketValue: 0, weight: null,
        buyCost: 0, sellProceeds: 0, realized: 0, dividends: 0, unrealized: 0, pnl: 0, returnPct: null});
      return by.get(t);
    };
    for (const t of list) {
      const p = pos(t.ticker), gross = t.shares * t.price;
      if (t.kind === "buy") {
        const cost = gross + t.fee;
        lots.push({ticker: t.ticker, date: t.date, shares: t.shares, cost, id: t.id, index: t.index});
        p.buyCost += cost;
      } else if (t.kind === "sell") {
        let held = 0; for (const lot of lots) if (lot.ticker === t.ticker && lot.shares > 1e-12) held += lot.shares;
        if (t.shares > held + 1e-9) return fail([`Sell of ${+t.shares} ${t.ticker} on ${t.date} is more than the ${+held.toFixed(6)} shares held then.`]);
        let left = t.shares, costSold = 0;
        for (const lot of lots) {
          if (left <= 1e-12) break;
          if (lot.ticker !== t.ticker || lot.shares <= 1e-12) continue;
          const take = Math.min(lot.shares, left), part = lot.cost * (take / lot.shares);
          lot.shares -= take; lot.cost -= part; left -= take; costSold += part;
          if (lot.shares <= 1e-9) { lot.shares = 0; lot.cost = 0; }
        }
        const proceeds = gross - t.fee;
        p.realized += proceeds - costSold; p.sellProceeds += proceeds;
      } else {
        p.dividends += gross - t.fee;
      }
    }
    // shares and cost basis come straight from what is left in the lots
    const open = lots.filter(l => l.shares > 1e-9);
    for (const p of by.values()) { p.shares = 0; p.costBasis = 0; }
    for (const lot of open) { const p = by.get(lot.ticker); p.shares += lot.shares; p.costBasis += lot.cost; }

    let missing = false;
    for (const p of by.values()) {
      if (p.shares < 1e-9) { p.shares = 0; p.costBasis = 0; }
      p.close = closeOf(p.ticker);
      p.avgCost = p.shares > 0 ? p.costBasis / p.shares : null;
      if (p.shares > 0) {
        if (p.close == null) { p.marketValue = null; p.unrealized = null; p.pnl = null; p.returnPct = null; missing = true; }
        else { p.marketValue = p.shares * p.close; p.unrealized = p.marketValue - p.costBasis; p.pnl = p.realized + p.dividends + p.unrealized; p.returnPct = p.buyCost > 0 ? p.pnl / p.buyCost : null; }
      } else {
        p.marketValue = 0; p.unrealized = 0; p.pnl = p.realized + p.dividends; p.returnPct = p.buyCost > 0 ? p.pnl / p.buyCost : null;
      }
    }
    const positions = [...by.values()];
    const total = {costBasis: 0, marketValue: missing ? null : 0, unrealized: missing ? null : 0, realized: 0, dividends: 0,
      pnl: null, buyCost: 0, sellProceeds: 0, returnPct: null};
    for (const p of positions) {
      total.costBasis += p.costBasis; total.realized += p.realized; total.dividends += p.dividends;
      total.buyCost += p.buyCost; total.sellProceeds += p.sellProceeds;
      if (!missing) { total.marketValue += p.marketValue; total.unrealized += p.unrealized; }
    }
    if (!missing) {
      total.pnl = total.realized + total.dividends + total.unrealized;
      total.returnPct = total.buyCost > 0 ? total.pnl / total.buyCost : null;
      if (total.marketValue > 0) for (const p of positions) if (p.shares > 0 && p.marketValue != null) p.weight = p.marketValue / total.marketValue;
    }
    positions.sort((a, b) => (b.shares > 0) - (a.shares > 0) || (b.marketValue ?? -1) - (a.marketValue ?? -1) || a.ticker.localeCompare(b.ticker));
    const outLots = open.map(l => ({ticker: l.ticker, date: l.date, shares: l.shares, cost: l.cost, costPerShare: l.cost / l.shares, id: l.id || ""}))
      .sort((a, b) => a.ticker.localeCompare(b.ticker) || a.date.localeCompare(b.date));
    return {errors: [], positions, lots: outLots, totals: total};
  }

  // CSV: comma separated, quoted fields with commas, quotes or line breaks. BOM, blank lines and # comments ignored.
  function grid(text) {
    const s = String(text ?? "").replace(/^\uFEFF/, ""), rows = [];
    let row = [], cell = "", q = false;
    for (let i = 0; i < s.length; i++) {
      const c = s[i];
      if (q) { if (c === '"') { if (s[i + 1] === '"') { cell += '"'; i++; } else q = false; } else cell += c; }
      else if (c === '"') q = true;
      else if (c === ",") { row.push(cell); cell = ""; }
      else if (c === "\n" || c === "\r") { if (c === "\r" && s[i + 1] === "\n") i++; row.push(cell); rows.push(row); row = []; cell = ""; }
      else cell += c;
    }
    if (cell !== "" || row.length) { row.push(cell); rows.push(row); }
    return rows.map(r => r.map(x => x.trim())).filter(r => r.some(Boolean) && !r[0].startsWith("#"));
  }
  function parseCSV(text, resolve) {
    const rows = grid(text), errors = [], out = [];
    if (!rows.length) return {rows: out, errors};
    const cols = {};
    for (const [key, names] of Object.entries(ALIAS)) {
      const at = rows[0].findIndex(c => names.includes(norm(c)));
      if (at >= 0) cols[key] = at;
    }
    let start = 0, map = cols;
    const recognized = Object.keys(cols).length;
    if (recognized >= 2 && (cols.ticker != null || cols.kind != null)) {
      start = 1;
      if (cols.kind == null || cols.ticker == null || cols.date == null || cols.shares == null || cols.price == null)
        return {rows: out, errors: [`CSV needs columns: ${HEADER.join(", ")}.`]};
    } else {
      map = {kind: 0, ticker: 1, date: 2, shares: 3, price: 4, fee: 5, note: 6};
    }
    for (let i = start; i < rows.length; i++) {
      const r = rows[i], line = i + 1, cell = k => map[k] == null ? "" : (r[map[k]] ?? "");
      const rowErr = [], kind = normalizeKind(cell("kind"));
      let ticker = tickerOf(cell("ticker"));
      const date = cell("date"), shares = toNumber(cell("shares")), price = toNumber(cell("price")), fee = feeOf(cell("fee"));
      if (!kind) rowErr.push("kind must be Buy, Sell or Dividend");
      if (!ticker) rowErr.push("ticker is missing");
      else if (typeof resolve === "function") { const t = resolve(ticker); if (!t) rowErr.push(`${ticker} isn't in the data`); else ticker = t; }
      if (!isoDate(date)) rowErr.push("date must be YYYY-MM-DD");
      if (!(shares > 0)) rowErr.push("shares must be more than 0");
      if (!(price >= 0)) rowErr.push("price must be 0 or more");
      if (!(fee >= 0)) rowErr.push("fee must be 0 or more");
      if (rowErr.length) errors.push(`Row ${line}: ${rowErr.join("; ")}.`);
      else out.push({kind, ticker, date, shares, price, fee, note: cell("note")});
    }
    return {rows: out, errors};
  }
  const quote = v => { const s = String(v ?? ""); return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; };
  function toCSV(txs) {
    const num = v => { const x = toNumber(v); return x == null ? "" : String(x); };
    const lines = [HEADER.join(",")];
    for (const t of txs || []) {
      const kind = normalizeKind(t.kind) || t.kind || "";
      lines.push([KINDS[kind] || kind, tickerOf(t.ticker), String(t.date ?? ""), num(t.shares), num(t.price), num(feeOf(t.fee)), String(t.note ?? "")].map(quote).join(","));
    }
    return lines.join("\r\n");
  }

  // localStorage shape: {v: 1, cur: ledger id, list: [{id, name, tx: [...]}]}
  function dump(state) {
    const list = (state && Array.isArray(state.list) ? state.list : []).map(l => ({
      id: String(l.id || ""), name: String(l.name || "Portfolio"),
      tx: (Array.isArray(l.tx) ? l.tx : []).map(t => ({
        id: String(t.id || ""), kind: normalizeKind(t.kind) || "buy", ticker: tickerOf(t.ticker), date: String(t.date ?? ""),
        shares: Number(t.shares), price: Number(t.price), fee: feeOf(t.fee) ?? 0, note: String(t.note ?? "")
      }))
    }));
    return JSON.stringify({v: 1, cur: String((state && state.cur) || ""), list});
  }
  function load(text) {
    let o; try { o = typeof text === "string" ? JSON.parse(text) : text; } catch { return null; }
    if (!o || typeof o !== "object" || !Array.isArray(o.list)) return null;
    const list = [];
    for (const l of o.list) {
      if (!l || typeof l !== "object" || typeof l.id !== "string" || !l.id) continue;
      const tx = [];
      if (Array.isArray(l.tx)) for (const t of l.tx) {
        const r = check(t); if (r.errors.length) continue;
        tx.push({...r.tx, id: typeof t.id === "string" ? t.id : "", note: String(t.note ?? "")});
      }
      list.push({id: l.id, name: typeof l.name === "string" && l.name.trim() ? l.name.trim() : "Portfolio", tx});
    }
    if (!list.length) return null;
    const cur = list.some(l => l.id === o.cur) ? o.cur : list[0].id;
    return {v: 1, cur, list};
  }
  let seq = 0;
  const newId = () => `${Date.now().toString(36)}${(++seq).toString(36)}${Math.random().toString(36).slice(2, 6)}`;
  return {KINDS, toNumber, isoDate, normalizeKind, check, compute, parseCSV, toCSV, dump, load, newId};
})();
if (typeof module !== "undefined") module.exports = LEDGER;
