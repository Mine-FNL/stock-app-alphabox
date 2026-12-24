// The Models screen on a company's Research page: weighted average cost of capital, a dividend model, a simple free cash
// flow model, the enterprise value bridge and the growth and multiples those figures imply. Everything is worked out in
// the browser from the company's own JSON (x, m, years, quarters, inp, close, currency) and the latest US Treasury 10-year
// yield from stock-data/economy.json when that file exists; every assumption is editable and the sums are MODELS.math
// (tests/test_models.py). A result that can't be worked out is null and shows as a dash, never zero.
"use strict";
const MODELS = (() => {
  const ok = v => typeof v === "number" && Number.isFinite(v);
  const DAY = 864e5;
  const days = (a, b) => (Date.parse(b) - Date.parse(a)) / DAY;
  const lastIndex = a => { for (let i = (a || []).length - 1; i >= 0; i--) if (ok(a[i])) return i; return -1; };

  // ---- the sums
  function riskFreeFromEconomy(econ) {
    if (!econ) return null;
    const curve = econ.curve && econ.curve.latest && econ.curve.latest.values;
    let v = curve && ok(curve["10Y"]) ? curve["10Y"] : null;
    if (v == null && econ.indicators && econ.indicators.treasury_10y && ok(econ.indicators.treasury_10y.value)) v = econ.indicators.treasury_10y.value;
    return ok(v) ? v / 100 : null;
  }

  // weighted average cost of capital: weights by market value of equity, debt and preferred stock
  function wacc(a) {
    a = a || {};
    const rf = a.rf, erp = a.erp, beta = a.beta, kd = a.kd, tax = a.tax, equity = a.equity, debt = a.debt;
    const preferred = a.preferred == null ? 0 : a.preferred;
    if (!ok(rf) || !ok(erp) || !ok(beta) || !ok(tax) || tax < 0 || tax > 1) return null;
    if (!ok(equity) || equity <= 0 || !ok(debt) || debt < 0 || !ok(preferred) || preferred < 0) return null;
    const total = equity + debt + preferred;
    if (!(total > 0)) return null;
    if (debt > 0 && (!ok(kd) || kd < 0)) return null;
    if (preferred > 0 && (!ok(a.kp) || a.kp < 0)) return null;
    const costEquity = rf + beta * erp;
    const costDebtAfterTax = debt > 0 ? kd * (1 - tax) : null;
    const costPreferred = preferred > 0 ? a.kp : null;
    const wE = equity / total, wD = debt / total, wP = preferred / total;
    const value = wE * costEquity + (debt > 0 ? wD * costDebtAfterTax : 0) + (preferred > 0 ? wP * costPreferred : 0);
    return {costEquity, costDebtAfterTax, costPreferred, weights: {equity: wE, debt: wD, preferred: wP}, value};
  }

  // Gordon growth dividend model: next year's dividend divided by the discount rate less growth
  function ddm(dps, g, r) {
    if (!ok(dps) || dps <= 0 || !ok(g) || !ok(r) || g <= -1 || r <= g) return null;
    return dps * (1 + g) / (r - g);
  }

  // growth the current price implies in the Gordon model, given the dividend and discount rate
  function ddmImpliedGrowth(price, dps, r) {
    if (!ok(price) || price <= 0 || !ok(dps) || dps <= 0 || !ok(r)) return null;
    const g = (price * r - dps) / (price + dps);
    return g > -1 ? g : null;
  }

  // enterprise value from market value of equity: market cap + debt + preferred stock - cash
  function evBridge(cap, debt, preferred, cash) {
    if (!ok(cap) || cap < 0 || !ok(debt) || debt < 0 || !ok(cash)) return null;
    const pref = preferred == null ? 0 : preferred;
    if (!ok(pref) || pref < 0) return null;
    return {marketCap: cap, debt, preferred: pref, cash, value: cap + debt + pref - cash};
  }

  // the other way: equity value from enterprise value, less debt and preferred stock, plus cash
  function equityFromEv(ev, debt, preferred, cash) {
    if (!ok(ev) || !ok(debt) || !ok(cash)) return null;
    const pref = preferred == null ? 0 : preferred;
    if (!ok(pref)) return null;
    return ev - debt - pref + cash;
  }

  function dcfEnterprise(fcf, g1, r, gT, years) {
    const n = Number.isInteger(years) && years >= 1 && years <= 20 ? years : 5;
    if (!ok(fcf) || fcf <= 0 || !ok(g1) || !ok(gT) || !ok(r) || g1 <= -1 || gT <= -1 || r <= gT) return null;
    let f = fcf, pv = 0;
    const periods = [];
    for (let i = 1; i <= n; i++) {
      f *= 1 + g1;
      const p = f / (1 + r) ** i;
      pv += p;
      periods.push({year: i, fcf: f, pv: p});
    }
    const terminalValue = f * (1 + gT) / (r - gT);
    const pvTerminal = terminalValue / (1 + r) ** n;
    return {pvExplicit: pv, pvTerminal, terminalValue, enterprise: pv + pvTerminal, periods, years: n};
  }

  // simple five-year free cash flow model: grow the latest free cash flow for five years, then a steady terminal rate
  function dcf(a) {
    a = a || {};
    const core = dcfEnterprise(a.fcf, a.g1, a.r, a.gT, a.years == null ? 5 : a.years);
    if (!core) return null;
    const equity = ok(a.debt) && ok(a.cash) ? core.enterprise - a.debt + a.cash : null;
    const perShare = ok(equity) && ok(a.shares) && a.shares > 0 ? equity / a.shares : null;
    return {...core, equity, perShare};
  }

  // the five-year free cash flow growth that gives a target enterprise value with the other inputs fixed
  function impliedDcfGrowth(a) {
    a = a || {};
    const fcf = a.fcf, target = a.target, r = a.r, gT = a.gT, years = a.years == null ? 5 : a.years;
    if (!ok(fcf) || fcf <= 0 || !ok(target) || target <= 0 || !ok(r) || !ok(gT) || r <= gT || gT <= -1) return null;
    const need = g => { const v = dcfEnterprise(fcf, g, r, gT, years); return v ? v.enterprise : null; };
    let lo = -.99, hi = 1;
    const vlo = need(lo), vhi = need(hi);
    if (vlo == null || vhi == null || vlo > target || vhi < target) return null;
    for (let i = 0; i < 80; i++) {
      const m = (lo + hi) / 2;
      if (need(m) < target) lo = m; else hi = m;
    }
    return (lo + hi) / 2;
  }

  // valuation multiples; a loss (or a missing or negative denominator) leaves that multiple null
  function multiples(a) {
    a = a || {};
    const d = (num, den) => ok(num) && ok(den) && den > 0 ? num / den : null;
    return {
      pe: d(a.marketCap, a.netIncome),
      evEbitda: d(a.enterpriseValue, a.ebitda),
      evSales: d(a.enterpriseValue, a.revenue),
      pfcf: d(a.marketCap, a.fcf),
      pb: d(a.marketCap, a.book),
      ps: d(a.marketCap, a.revenue)
    };
  }

  // ---- figures taken from the company JSON
  function costOfDebt(c) {
    c = c || {};
    const x = c.x || {};
    if (!ok(x.debt) || x.debt <= 0) return null;
    let interest = ok(x.intexp) ? Math.abs(x.intexp) : null;
    if (interest == null && ok(x.cover) && x.cover > 0 && c.inp && ok(c.inp.ebit) && c.inp.ebit > 0) interest = c.inp.ebit / x.cover;
    if (!ok(interest) || interest < 0) return null;
    return interest / x.debt;
  }

  // dividends a share over 12 months: the last four consecutive quarters when they line up with the latest year, else the latest year
  function dividendPerShare(c) {
    c = c || {};
    const Q = c.quarters || {}, Y = c.years || {};
    if (Array.isArray(Q.end) && Array.isArray(Q.dps) && Q.end.length >= 4 && Q.dps.length >= Q.end.length) {
      const n = Q.end.length, ends = Q.end.slice(n - 4), d = Q.dps.slice(n - 4);
      let good = d.every(ok);
      for (let i = 1; good && i < 4; i++) {
        const gap = days(ends[i - 1], ends[i]);
        if (!ok(gap) || gap < 75 || gap > 105) good = false;
      }
      const yEnd = (Y.end || [])[(Y.end || []).length - 1];
      if (good && yEnd) { const behind = days(ends[3], yEnd); if (ok(behind) && behind > 14) good = false; }
      const ref = c.price_date || c.period;
      if (good && ref) { const age = days(ends[3], ref); if (ok(age) && age > 200) good = false; }
      if (good) return d.reduce((a, b) => a + b, 0);
    }
    if (Array.isArray(Y.dps)) {
      const i = lastIndex(Y.dps);
      if (i >= 0) return Y.dps[i];
    }
    return null;
  }

  function growthOf(series, ends, n) {
    series = series || []; ends = ends || [];
    const i = lastIndex(series), j = i - n;
    if (i < 0 || j < 0 || !ok(series[j]) || !ok(series[i]) || series[j] <= 0 || series[i] <= 0) return null;
    if (ends[i] && ends[j]) {
      const yrs = (Date.parse(ends[i]) - Date.parse(ends[j])) / DAY / 365.25;
      if (Math.abs(yrs - n) > .35) return null;
    }
    return (series[i] / series[j]) ** (1 / n) - 1;
  }

  function dividendGrowthDefault(c) {
    const Y = (c && c.years) || {};
    for (const n of [5, 3]) {
      const g = growthOf(Y.dps, Y.end, n);
      if (ok(g) && g > -.1 && g < .25) return g;
    }
    return .03;
  }

  function fcfDefault(c) {
    if (!c || c.financial || c.sector === "Real Estate") return null;
    const x = c.x || {};
    if (ok(x.fcf)) return x.fcf;
    const Y = c.years || {};
    if (Array.isArray(Y.fcf)) { const i = lastIndex(Y.fcf); if (i >= 0) return Y.fcf[i]; }
    return null;
  }

  // editable starting assumptions for the screen, all from reported figures where the JSON has them
  function companyInputs(c, econ) {
    c = c || {};
    const x = c.x || {}, m = c.m || {};
    const capLocal = ok(x.local) ? x.local : ok(c.cap) ? c.cap * (ok(c.fx) && c.fx > 0 ? c.fx : 1) : null;
    const fcf = fcfDefault(c);
    const gFcf = ok(x.fcf_c3) && x.fcf_c3 > -.3 && x.fcf_c3 < .4 ? x.fcf_c3 : .05;
    const dps = dividendPerShare(c);
    const s = {
      rf: riskFreeFromEconomy(econ),
      erp: .045,
      beta: ok(m.beta) ? m.beta : null,
      kd: costOfDebt(c),
      tax: ok(x.tax) ? x.tax : null,
      cap: ok(capLocal) ? capLocal / 1e6 : null,
      debt: ok(x.debt) ? x.debt / 1e6 : null,
      preferred: 0,
      cash: ok(x.cash) ? x.cash / 1e6 : null,
      shares: ok(x.shares) ? x.shares / 1e6 : null,
      dps: ok(dps) && dps > 0 ? dps : null,
      ddmGrowth: dividendGrowthDefault(c),
      ddmRate: null,
      ddmRateTouched: false,
      fcf: ok(fcf) ? fcf / 1e6 : null,
      fcfGrowth: gFcf,
      terminal: .025,
      dcfRate: null,
      dcfRateTouched: false
    };
    const w = wacc({rf: s.rf, erp: s.erp, beta: s.beta, kd: s.kd, tax: s.tax, equity: s.cap, debt: s.debt, preferred: s.preferred});
    s.ddmRate = ok(s.rf) && ok(s.erp) && ok(s.beta) ? s.rf + s.beta * s.erp : .08;
    s.dcfRate = w ? w.value : .09;
    return s;
  }

  const math = {
    wacc, ddm, ddmImpliedGrowth, dcf, dcfEnterprise, impliedDcfGrowth, evBridge, equityFromEv, multiples,
    riskFreeFromEconomy, costOfDebt, dividendPerShare, dividendGrowthDefault, companyInputs
  };

  // ---- the screen
  const inputText = (v, scale = 1) => v == null ? "" : String(+((v * scale).toFixed(6)));
  const money = (c, v) => !ok(v) ? "–" : c.currency === "USD" ? usd(v * 1e6) : big(v * 1e6) + " " + c.currency;
  const share = (c, v) => !ok(v) ? "–" : c.currency === "USD" ? (v < 0 ? "-$" : "$") + num(Math.abs(v), 2) : num(v, 2) + " " + c.currency;
  const up = (v, price) => ok(v) && ok(price) && price > 0 ? v / price - 1 : null;

  let econ = null, econDone = false, econWait = null;
  const loadEconomy = () => econWait ||= fetch("stock-data/economy.json")
    .then(r => r.ok ? r.json() : null).catch(() => null)
    .then(x => { econ = x || null; econDone = true; return econ; });
  const st = {t: null};
  let fields = {};

  function buildScreen(c) {
    const price = c.currency === "USD" && ok(c.close) && c.close > 0 ? c.close : null;
    const x = c.x || {};
    const out = h("div", {});
    fields = {};

    const field = (label, key, scale = 1) => {
      const inp = h("input", {type: "number", step: "any", "aria-label": label, style: "width:150px",
        oninput: ev => {
          const raw = ev.target.value.trim();
          const v = raw === "" ? null : Number(raw);
          st[key] = raw !== "" && Number.isFinite(v) ? v / scale : null;
          if (key === "rf") st.rfTouched = true;
          if (key === "ddmRate") st.ddmRateTouched = true;
          if (key === "dcfRate") st.dcfRateTouched = true;
          draw();
        }});
      inp.value = inputText(st[key], scale);
      fields[key] = inp;
      return h("label", {}, label, inp);
    };

    const evBox = box("Enterprise value bridge", `In ${c.currency} millions. Market value of equity plus debt and preferred stock, less cash.`,
      h("div", {class: "ctl"},
        field(`Market value of equity, ${c.currency} millions`, "cap"),
        field(`Debt, ${c.currency} millions`, "debt"),
        field(`Preferred stock, ${c.currency} millions`, "preferred"),
        field(`Cash, ${c.currency} millions`, "cash")),
      h("div", {class: "ev-out"}));

    const waccBox = box("Weighted average cost of capital",
      "Risk-free rate starts at the latest 10-year Treasury yield when the site has one; cost of debt starts at interest expense over debt, worked out from the accounts when they show both. Weights come from the market value, debt and preferred stock above. Every input can be changed.",
      h("div", {class: "ctl"},
        field("Risk-free rate, %", "rf", 100),
        field("Equity risk premium, %", "erp", 100),
        field("Beta", "beta"),
        field("Cost of debt, %", "kd", 100),
        field("Tax rate, %", "tax", 100)),
      h("div", {class: "wacc-out"}));

    const ddmBox = box("Dividend discount model", "Gordon growth: next year's dividend divided by the discount rate less growth.",
      h("div", {class: "ctl"},
        field(`Dividend a share, ${c.currency}`, "dps"),
        field("Dividend growth a year, %", "ddmGrowth", 100),
        field("Discount rate, %", "ddmRate", 100)),
      h("div", {class: "ddm-out"}));

    const dcfBox = box("Free cash flow model", "Five years of free cash flow grown at the yearly rate below, then a terminal value growing at the steady rate after that, discounted at the discount rate. Equity value is enterprise value less debt plus cash.",
      h("div", {class: "ctl"},
        field(`Free cash flow, ${c.currency} millions`, "fcf"),
        field("Free cash flow growth a year, next five years, %", "fcfGrowth", 100),
        field("Terminal growth, %", "terminal", 100),
        field("Discount rate, %", "dcfRate", 100)),
      h("div", {class: "dcf-out"}));

    const impBox = box("Implied growth and multiples", "Growth today's figures imply, and multiples from the reported accounts and the values above.",
      h("div", {class: "imp-out"}));

    const head = h("div", {},
      h("h2", {}, "Valuation models"),
      h("p", {class: "muted"}, "Worked out from the company's reported figures and the assumptions below, which you can change. These are models, not market forecasts or advice."),
      c.currency !== "USD" && h("p", {class: "muted small"}, `The company reports in ${c.currency}; model values are in ${c.currency}, so they aren't compared with the US-listed price.`),
      h("div", {class: "tiles model-tiles"}));

    const tiles = head.querySelector ? head.querySelector(".model-tiles") : head.children.find(n => n && n.className === "tiles model-tiles");

    function draw() {
      const cap = st.cap, debt = st.debt, pref = st.preferred == null ? 0 : st.preferred, cash = st.cash;
      const ev = evBridge(cap, debt, pref, cash);
      const w = wacc({rf: st.rf, erp: st.erp, beta: st.beta, kd: st.kd, tax: st.tax, equity: cap, debt, preferred: pref});
      const ke = w ? w.costEquity : ok(st.rf) && ok(st.erp) && ok(st.beta) ? st.rf + st.beta * st.erp : null;
      if (!st.ddmRateTouched && ke != null) { st.ddmRate = ke; if (fields.ddmRate) fields.ddmRate.value = inputText(ke, 100); }
      if (!st.dcfRateTouched && w) { st.dcfRate = w.value; if (fields.dcfRate) fields.dcfRate.value = inputText(w.value, 100); }

      const ddmValue = ddm(st.dps, st.ddmGrowth, st.ddmRate);
      const ddmImp = price != null ? ddmImpliedGrowth(price, st.dps, st.ddmRate) : null;
      const dcfOut = dcf({fcf: st.fcf, g1: st.fcfGrowth, gT: st.terminal, r: st.dcfRate, years: 5, debt, cash, shares: st.shares});
      const dcfImp = ev && ev.value > 0 && ok(st.fcf) && st.fcf > 0
        ? impliedDcfGrowth({fcf: st.fcf, target: ev.value, r: st.dcfRate, gT: st.terminal, years: 5}) : null;
      const mc = ok(cap) ? cap * 1e6 : null;
      const evRaw = ev && !c.financial ? ev.value * 1e6 : null;
      const ebitda = c.inp && ok(c.inp.ebitda) ? c.inp.ebitda : (ok(x.ent) && ok(x.evebitda) && x.evebitda > 0 ? x.ent / x.evebitda : null);
      const fcfMult = c.financial || c.sector === "Real Estate" ? null : x.fcf;
      const mlt = multiples({marketCap: mc, enterpriseValue: evRaw, netIncome: x.netinc, ebitda, revenue: x.revenue, fcf: fcfMult, book: x.equity});

      tiles.replaceChildren(
        tile(money(c, ev && ev.value), "enterprise value"),
        tile(pct(w && w.value, 2), "weighted average cost of capital"),
        tile(pct(w && w.costEquity, 2), "cost of equity"),
        tile(share(c, ddmValue), "dividend model, a share"),
        tile(share(c, dcfOut && dcfOut.perShare), "free cash flow model, a share"),
        tile(sgn(up(dcfOut && dcfOut.perShare, price), 0), "free cash flow model against the price"));

      const evOut = evBox.querySelector ? evBox.querySelector(".ev-out") : evBox.children.find(n => n && n.className === "ev-out");
      evOut.replaceChildren(table(["Bridge", c.currency], [
        ["Market value of equity", money(c, cap)],
        ["Add: debt", money(c, debt)],
        ["Add: preferred stock", money(c, pref)],
        ["Less: cash", money(c, cash)],
        [h("b", {}, "Enterprise value"), h("b", {}, money(c, ev && ev.value))]
      ]));

      const wOut = waccBox.querySelector ? waccBox.querySelector(".wacc-out") : waccBox.children.find(n => n && n.className === "wacc-out");
      wOut.replaceChildren(table(["Cost of capital", "Value"], [
        ["Cost of equity", pct(w && w.costEquity, 2)],
        ["Cost of debt, after tax", pct(w && w.costDebtAfterTax, 2)],
        ["Weight of equity", pct(w && w.weights.equity, 1)],
        ["Weight of debt", pct(w && w.weights.debt, 1)],
        ["Weight of preferred stock", pct(w && w.weights.preferred, 1)],
        [h("b", {}, "Weighted average cost of capital"), h("b", {}, pct(w && w.value, 2))]
      ]));

      const ddmOut = ddmBox.querySelector ? ddmBox.querySelector(".ddm-out") : ddmBox.children.find(n => n && n.className === "ddm-out");
      ddmOut.replaceChildren(table(["Dividend model", "Value"], [
        ["Dividend a share", share(c, st.dps)],
        ["Growth a year", pct(st.ddmGrowth, 2)],
        ["Discount rate", pct(st.ddmRate, 2)],
        ["Value a share", share(c, ddmValue)],
        ["Price now", share(c, price)],
        ["Value against price", sgn(up(ddmValue, price), 0)],
        ["Dividend growth the price implies", pct(ddmImp, 2)]
      ]));

      const dcfOutBox = dcfBox.querySelector ? dcfBox.querySelector(".dcf-out") : dcfBox.children.find(n => n && n.className === "dcf-out");
      const dcfKids = [
        table(["Free cash flow model", c.currency], [
          ["Present value of five years", money(c, dcfOut && dcfOut.pvExplicit)],
          ["Present value of terminal value", money(c, dcfOut && dcfOut.pvTerminal)],
          ["Enterprise value", money(c, dcfOut && dcfOut.enterprise)],
          ["Equity value, less debt plus cash", money(c, dcfOut && dcfOut.equity)],
          ["Shares, millions", ok(st.shares) ? num(st.shares, 1) : "–"],
          ["Value a share", share(c, dcfOut && dcfOut.perShare)],
          ["Price now", share(c, price)],
          ["Value against price", sgn(up(dcfOut && dcfOut.perShare, price), 0)]
        ])
      ];
      if (dcfOut && dcfOut.periods) {
        dcfKids.push(table(["Year", "Free cash flow", "Present value"], dcfOut.periods.map(p => [`Year ${p.year}`, money(c, p.fcf), money(c, p.pv)])));
      }
      dcfOutBox.replaceChildren(...dcfKids);

      const impOut = impBox.querySelector ? impBox.querySelector(".imp-out") : impBox.children.find(n => n && n.className === "imp-out");
      const impKids = [
        table(["Implied growth and multiples", "Value"], [
          ["Five-year free cash flow growth the enterprise value implies", pct(dcfImp, 2)],
          ["Dividend growth the price implies", pct(ddmImp, 2)],
          ["Price to earnings", mult(mlt.pe, 1)],
          ["Enterprise value to EBITDA", mult(mlt.evEbitda, 1)],
          ["Enterprise value to sales", mult(mlt.evSales, 1)],
          ["Price to free cash flow", mult(mlt.pfcf, 1)],
          ["Price to book", mult(mlt.pb, 2)],
          ["Price to sales", mult(mlt.ps, 1)]
        ])
      ];
      if (dcfOut && ok(st.dcfRate) && ok(st.fcfGrowth)) {
        const rates = [st.dcfRate - .01, st.dcfRate, st.dcfRate + .01];
        const gs = [st.fcfGrowth - .02, st.fcfGrowth, st.fcfGrowth + .02];
        impKids.push(table(["Value a share", ...rates.map(r => `Discount ${pct(r, 1)}`)],
          gs.map(g => [pct(g, 1), ...rates.map(r => {
            const v = dcf({fcf: st.fcf, g1: g, gT: st.terminal, r, years: 5, debt, cash, shares: st.shares});
            return share(c, v && v.perShare);
          })])));
      }
      impOut.replaceChildren(...impKids);
    }

    draw();
    if (!econDone && typeof window !== "undefined" && typeof fetch === "function") loadEconomy().then(x => {
      if (st.t !== c.t) return;
      const rf = riskFreeFromEconomy(x);
      if (!st.rfTouched && rf != null) { st.rf = rf; if (fields.rf) fields.rf.value = inputText(rf, 100); }
      draw();
    });
    return [head, evBox, waccBox, ddmBox, dcfBox, impBox,
      how("Weighted average cost of capital weights the cost of equity (risk-free rate plus beta times the equity risk premium) and the after-tax cost of debt by the market value of equity, debt and preferred stock.",
        "The dividend model values a share as next year's dividend divided by the discount rate less growth; it needs a positive dividend and a discount rate above growth.",
        "The free cash flow model grows the latest free cash flow for five years, adds a terminal value that grows steadily after that, discounts both at the discount rate, then subtracts debt and adds cash to reach equity value; it needs positive free cash flow and a discount rate above terminal growth.",
        "A dash means the model can't be worked out from the figures on file or the inputs entered.")];
  }

  function section(c) {
    if (st.t !== c.t) {
      const init = companyInputs(c, econ);
      for (const k of Object.keys(st)) delete st[k];
      Object.assign(st, init, {t: c.t});
    }
    return h("div", {class: "model-screen"}, ...buildScreen(c));
  }

  return {section, math};
})();
if (typeof module !== "undefined") module.exports = MODELS.math;
