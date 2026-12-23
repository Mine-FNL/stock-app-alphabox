// Broker exports that the plain reader (RISK.parse) gets wrong, turned into a plain "Ticker,Value" or "Ticker,Shares" list.
// read(text) gives {broker, text, notes} for a file it knows, {broker, error} for one that holds no positions, or null to leave
// the text to RISK.parse, which already reads most positions files (Schwab, TD Ameritrade, Fidelity, E*TRADE, Merrill and others).
// No page in it: the Portfolio Risk page and the API both use it.
"use strict";
const BROKERS = (() => {
  const GUIDES = [
    ["schwab", "Charles Schwab", "Accounts › Positions, then Export (top right of the table). Choose CSV."],
    ["td", "TD Ameritrade", "TD accounts have moved to Schwab: export from Schwab's Positions page. An older TD Positions export works too."],
    ["fidelity", "Fidelity", "Accounts & Trade › Portfolio › Positions, then Download (the arrow, top right of the table)."],
    ["ibkr", "Interactive Brokers", "Performance & Reports › Statements › Activity statement, format CSV. A Flex Query of Open Positions works too."],
    ["vanguard", "Vanguard", "My Accounts › Download center: choose the accounts, CSV, and a recent date range. The file's positions part is used."],
    ["etrade", "E*TRADE", "Portfolios › the account, then the Download icon above the positions table."],
    ["merrill", "Merrill", "Holdings, then Export / Download, as CSV or Excel."],
    ["robinhood", "Robinhood", "Robinhood has no positions export, only trade history, which can't show what you hold. Type your holdings in instead."],
  ];
  function cells(line) { const out = []; let q = false, v = ""; for (const c of line) { if (c === '"') q = !q; else if (c === "," && !q) { out.push(v.trim()); v = ""; } else v += c; } out.push(v.trim()); return out; }
  const num = s => { const t = String(s || "").replace(/[$,\s]/g, ""); return t !== "" && Number.isFinite(+t) ? +t : null; };
  const COIN = {BTC: "BTC-USD", ETH: "ETH-USD"};
  const lines = text => text.replace(/^\uFEFF/, "").split(/\r?\n/);

  // Interactive Brokers activity statement: every section in one file, each line "Section,Header|Data|Total,..."
  function ibkrStatement(L) {
    if (!L.some(l => /^"?Open Positions"?,"?Header"?,/.test(l))) return null;
    let head = null, cash = null; const rows = [], skipped = new Set(), other = new Set();
    for (const l of L) {
      const c = cells(l);
      if (c[0] === "Open Positions" && c[1] === "Header") { head = c.slice(2); continue; }
      if (c[0] === "Open Positions" && c[1] === "Data" && head) {
        const r = Object.fromEntries(head.map((k, i) => [k, c[i + 2]]));
        if (r.DataDiscriminator && r.DataDiscriminator !== "Summary") continue;
        const kind = r["Asset Category"] || "";
        if (/^stocks$|^etfs?$|^crypto/i.test(kind)) { if (r.Currency && r.Currency !== "USD") other.add(r.Currency); rows.push([COIN[r.Symbol] || r.Symbol, num(r.Value)]); }
        else skipped.add(kind);
      }
      if (c[0] === "Cash Report" && c[1] === "Data" && /^Ending Cash$/i.test(c[2]) && /Base Currency/i.test(c[3])) cash = num(c[4]);
    }
    if (!rows.length) return {broker: "Interactive Brokers", error: "This Interactive Brokers statement has no stock, fund or crypto positions to read."};
    const notes = [];
    if (skipped.size) notes.push(`Left out ${[...skipped].join(", ").toLowerCase()}: only stocks, funds and crypto are measured.`);
    if (other.size) notes.push(`Values in ${[...other].join(", ")} are read as US dollars.`);
    return {broker: "Interactive Brokers", text: "Ticker,Value\n" + rows.map(r => r.join(",")).concat(cash ? [`CASH,${cash}`] : []).join("\n"), notes};
  }
  // Interactive Brokers Flex Query or portfolio export: one table with an asset class column
  function ibkrFlex(L) {
    const i = L.findIndex(l => /"?AssetClass"?/.test(l) && /"?Symbol"?/.test(l)); if (i < 0) return null;
    const head = cells(L[i]), at = k => head.indexOf(k), s = at("Symbol"), a = at("AssetClass"), v = at("PositionValue"), q = at("Quantity");
    if (s < 0 || (v < 0 && q < 0)) return null;
    const rows = [], skipped = new Set();
    for (const l of L.slice(i + 1)) { const c = cells(l); if (!c[s]) continue; if (/^(STK|ETF|CRYPTO)$/i.test(c[a] || "STK")) rows.push([COIN[c[s]] || c[s], v >= 0 ? num(c[v]) : num(c[q])]); else skipped.add(c[a]); }
    return {broker: "Interactive Brokers", text: `Ticker,${v >= 0 ? "Value" : "Shares"}\n` + rows.map(r => r.join(",")).join("\n"), notes: skipped.size ? [`Left out ${[...skipped].join(", ")} positions: only stocks, funds and crypto are measured.`] : []};
  }
  // Vanguard: positions, a gap, then the transactions in the same file, under their own header
  function vanguard(L) {
    const i = L.findIndex(l => /^Account Number,Investment Name,Symbol,Shares,Share Price,Total Value/i.test(l)); if (i < 0) return null;
    const end = L.findIndex((l, j) => j > i && (/^Account Number,Trade Date/i.test(l) || !l.trim()));
    return {broker: "Vanguard", text: L.slice(i, end < 0 ? undefined : end).join("\n"), notes: []};
  }
  // trade history with no positions: Robinhood's only export, and any broker's transactions file
  function history(L) {
    const h = L.slice(0, 15).map(l => cells(l).map(x => x.toLowerCase()));
    const r = h.find(c => c.includes("trans code") && c.includes("activity date")); if (r) return {broker: "Robinhood", error: "This is Robinhood's trade history, which can't show what you hold now. Robinhood has no positions export: type your holdings in instead."};
    const t = h.find(c => c.some(x => /^(trade date|activity date|run date|transaction date|date)$/.test(x)) && c.some(x => /^(action|transaction type|trans code|activity|type of activity)$/.test(x)) && !c.some(x => /value|market/.test(x)));
    return t ? {broker: null, error: "This looks like a list of trades, not of holdings. Export the positions or holdings page instead."} : null;
  }
  function read(text) {
    const L = lines(text);
    return ibkrStatement(L) || ibkrFlex(L) || vanguard(L) || history(L);
  }
  return {GUIDES, read};
})();
if (typeof module !== "undefined") module.exports = BROKERS;
