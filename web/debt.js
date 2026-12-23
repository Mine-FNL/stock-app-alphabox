// The Debt screen's financing part (index.html): filings that report new debt, convertibles or preferred shares, debt by quarter, the
// company's other listed shares, and where to read each bond's terms. From stock-data/debt/<first character>.json
// (scripts/build_debt.py). Needs ui.js. DEBT.section(company) returns an element that fills itself in.
"use strict";
const DEBT = (() => {
  const files = new Map(), l = t => h("span", {class: "l"}, t), wide = t => h("td", {class: "w l"}, t), out = (url, text) => h("a", {href: url, target: "_blank", rel: "noreferrer"}, text + " ↗");
  const load = a => files.get(a) || files.set(a, fetch(`stock-data/debt/${encodeURIComponent(a)}.json`).then(r => { if (!r.ok) throw new Error(r.status); return r.json(); }).catch(e => { files.delete(a); throw e; })).get(a);
  // what a filing's items say, together: debt and a private sale in one 8-K is how most convertibles are reported
  function says(c) {
    const on = k => c.includes(k), w = [];
    if (on("13")) w.push("Bankruptcy or receivership"); if (on("24")) w.push("Debt repayment triggered early");
    if (on("23") && on("32")) w.push("New debt and a private sale of securities together, often a convertible"); else if (on("23")) w.push("New debt or credit line"); else if (on("32")) w.push("Private sale of shares or convertibles");
    if (on("33")) w.push(on("53") ? "Shareholder rights and charter changed, often new preferred shares or a stock split" : "Changed shareholders' rights");
    return w.join(". ");
  }
  const KINDS = [["all", "All", () => true], ["conv", "Likely convertibles", c => c.includes("23") && c.includes("32")], ["debt", "New debt", c => c.includes("23")], ["priv", "Private sales", c => c.includes("32")], ["rights", "Preferred and rights", c => c.includes("33")], ["bad", "Trouble", c => c.includes("13") || c.includes("24")]];
  const edgar = (n, type, before) => `https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=${n}&type=${encodeURIComponent(type)}${before ? "&dateb=" + before.replace(/-/g, "") : ""}&owner=exclude&count=40`;
  const text = (n, words, forms) => `https://www.sec.gov/edgar/search/#/q=${encodeURIComponent(words)}&ciks=${n.padStart(10, "0")}${forms ? "&forms=" + encodeURIComponent(forms) : ""}`;

  function draw(C, x) {
    const money = v => C.currency === "USD" ? usd(v) : has(v) ? big(v) + " " + C.currency : "–", n = x.cik, E = x.events, end = C.price_date, ago = `${end.slice(0, 4) - 1}${end.slice(4)}`, year = E.filter(e => e[0] > ago), conv = E.filter(e => KINDS[1][2](e[1])), fresh = year.filter(e => e[1].includes("23"));
    const abroad = !E.length && /ADR|Canadian/.test(C.kind || ""), debts = E.filter(e => e[1].includes("23")), times = fresh.length === 1 ? "once" : fresh.length + " times";
    const title = abroad ? "Financing" : fresh.length ? `Financing: 8-Ks flagged new debt ${times} in the past year, last on ${day(fresh[0][0])}` : debts.length ? `Financing: no 8-K flagged new debt in the past year; the last was on ${day(debts[0][0])}` : "Financing: no 8-K has flagged new debt since late 2016";
    const missing = abroad ? "Companies based abroad usually report on Form 6-K, which isn't in this data. The full-text search below covers it." : "Ordinary bonds sold to the public often aren't flagged this way, above all by large companies. They show up in the charts and under Prospectuses.";
    const hold = h("div", {}), st = {k: "all", n: 12}, seg = h("div", {class: "seg"});
    const list = () => {
      const rows = E.filter(e => KINDS.find(z => z[0] === st.k)[2](e[1]));
      seg.replaceChildren(...KINDS.map(([k, name, f]) => [k, name, E.filter(e => f(e[1])).length]).filter(z => z[2]).map(([k, name, m]) => h("button", {type: "button", "aria-pressed": String(k === st.k), onclick: () => { st.k = k; st.n = 12; list(); }}, `${name} ${m}`)));
      hold.replaceChildren(table(["Filed", l("What it reported"), ""], rows.slice(0, st.n).map(([d, c]) => [day(d), wide((c.includes("13") || c.includes("24") ? "⚠ " : "") + says(c)), h("td", {}, n && out(edgar(n, "8-K", d), "SEC"))])), ...(rows.length > st.n ? [h("button", {class: "btn", type: "button", onclick: () => { st.n = rows.length; list(); }}, `Show all ${rows.length}`)] : []));
    };
    if (E.length) list();
    const Q = x.q, lab = z => MON[z.slice(5, 7) - 1] + " " + z.slice(2, 4), some = v => v && v.filter(has).some(z => z !== 0), charts = [];
    if (Q && some(Q.debt)) charts.push(box("Debt by quarter", "as first reported", chart({x: Q.end, lab, full: day, series: [{name: "Debt", v: Q.debt, col: S1}, {name: "Due within a year", v: Q.debtc, col: S2}], kind: "col", fmt: big, name: "Debt by quarter"})));
    if (Q && (some(Q.ncfdebt) || some(Q.ncfcommon))) charts.push(box("Money raised by quarter", "below zero: repaid or bought back", chart({x: Q.end, lab, full: day, series: [{name: "Debt, less repaid", v: Q.ncfdebt, col: S1}, {name: "Shares, less bought back", v: Q.ncfcommon, col: S2}], kind: "col", fmt: big, name: "Money raised from debt and from shares by quarter"})));
    const p = x.shares, pref = p.filter(r => r.kind.startsWith("Preferred")).length, px = v => has(v) ? "$" + num(v) : "–";
    return [h("h2", {}, title), h("p", {class: "muted small"}, abroad ? missing : `Is it borrowing, and how? 8-Ks since late 2016 that report debt, private sales or changed rights.${conv.length ? ` ${conv.length} of ${E.length} look like convertibles.` : ""} ${missing}`),
      E.length ? [seg, hold] : null, charts.length > 0 && h("div", {class: "two"}, charts),
      n && [h("h2", {}, "Where to read the terms"), h("p", {class: "muted small"}, "Coupon, maturity, conversion price and early repayment rights are in these documents."), table(["Source", l("What to look for")], [
        [out(text(n, '"convertible" "conversion rate"', "8-K"), "Convertible terms in 8-Ks"), wide("Conversion rate and price, coupon, maturity. The full contract, the indenture, is usually attached as exhibit 4.1")],
        [out(text(n, '"indenture" "notes due"'), "Every mention of notes and indentures"), wide("Full-text search of the company's filings since 2001")],
        [out(edgar(n, "424B"), "Prospectuses"), wide("Final terms of public offerings, including preferred shares. Convertibles sold only to institutions have none")],
        [out(edgar(n, "S-3"), "Shelf registrations"), wide("What the company has cleared to sell, before it does")],
        [out(edgar(n, "10-"), "Annual and quarterly reports"), wide("The debt note lists every bond, with amounts and due dates")],
        [out("https://www.finra.org/finra-data/fixed-income/corp-and-agency", "FINRA bond search"), wide(`Trade prices and yields; search for “${C.name}” as the issuer`)]].map(([a, b]) => [h("td", {class: "l"}, a), b]))],
      p.length > 0 && [h("h2", {}, `Other shares of this company: ${[["common", p.length - pref], ["preferred or listed notes", pref]].filter(z => z[1]).map(([k, m]) => `${m} ${k}`).join(" and ")}`), pref > 0 && h("p", {class: "muted small"}, "Both rank ahead of the common stock. The data doesn't tell preferred shares from notes that trade on an exchange, which are ordinary debt."),
        table(["Ticker", l("What it is"), "Price", "Lowest in a year", "Paid in a year", "Yield on that", "Trading since"], p.map(r => [r.t, h("td", {class: "l"}, r.kind), px(r.px), px(r.low), px(r.paid), has(r.paid) && r.paid > 0 ? pct(r.paid / r.px) : "–", r.since ? day(r.since) : "–"]))],
      how("Each row is a type of filing, not its terms. A new debt filing covers bonds, loans and credit lines alike. A convertible is a judgement from the types filed together, so open the filing to be sure. The SEC link lists the company's 8-Ks up to that day, newest first.", "Paid in a year is worked out from dividend-adjusted prices, and left blank for shares listed under a year.")].flat(3).filter(Boolean);
  }
  function section(C) {
    const el = h("div", {}, h("h2", {}, "Financing"), h("p", {class: "muted"}, "Loading filings…"));
    load(C.t[0]).then(f => { const x = f[C.t]; el.replaceChildren(...(x ? draw(C, x) : [])); }).catch(e => { console.error(e); el.replaceChildren(h("h2", {}, "Financing"), h("p", {class: "muted"}, "Couldn't load the financing filings. Reload the page to try again.")); });
    return el;
  }
  return {section, says};
})();
