// The Dividends screen on a company's Research page: what it pays a share, the yield, what that takes out of earnings and free
// cash flow, how the dividend has grown over the last ten fiscal years, and dividends and earnings by fiscal year. Worked out
// from the company's own JSON (years, quarters, x, m); no other file. The sums are DIV.math (tests/test_dividend_math.py).
"use strict";
const DIV = (() => {
  const ok = v => v != null && isFinite(v);
  const lastIndex = a => { for (let i = a.length - 1; i >= 0; i--) if (ok(a[i])) return i; return -1; };

  // what a share pays over 12 months: the last four quarters added together when all four are on file, otherwise the latest full year
  function current(c) {
    const Q = c.quarters || {}, Y = c.years || {};
    if (Q.end && Q.dps && Q.dps.length >= 4 && Q.end.length >= 4) {
      const n = Q.dps.length, d = Q.dps.slice(n - 4), e = (Q.epsdil || []).slice(n - 4);
      if (d.every(ok)) return {dps: d.reduce((a, b) => a + b, 0), eps: e.length === 4 && e.every(ok) ? e.reduce((a, b) => a + b, 0) : null, basis: "quarters", end: Q.end[n - 1], n: 4};
    }
    if (Y.dps) {
      const i = lastIndex(Y.dps);
      if (i >= 0) return {dps: Y.dps[i], eps: ok((Y.epsdil || [])[i]) ? Y.epsdil[i] : null, basis: "years", end: (Y.end || [])[i] || null, n: 1};
    }
    return {dps: null, eps: null, basis: null, end: null, n: 0};
  }

  // no dividend paid at all in the ten years of annual figures or twelve quarters on file
  function noDividend(c) {
    const ys = (c.years || {}).dps || [], qs = (c.quarters || {}).dps || [], vals = [...ys, ...qs].filter(ok);
    return vals.length > 0 && !vals.some(v => v > 0) && !(ok(c.m && c.m.divy) && c.m.divy > 0);
  }

  // growth a year in dividends a share over n years; needs both ends above zero and n years apart by the dates
  function growth(Y, n) {
    const d = (Y && Y.dps) || [], e = (Y && Y.end) || [], i = lastIndex(d), j = i - n;
    if (i < 0 || j < 0 || !ok(d[j]) || !ok(d[i]) || d[j] <= 0 || d[i] <= 0) return null;
    if (e[i] && e[j]) { const years = (Date.parse(e[i]) - Date.parse(e[j])) / 864e5 / 365.25; if (Math.abs(years - n) > .35) return null; }
    return (d[i] / d[j]) ** (1 / n) - 1;
  }

  // the run of yearly increases ending in the latest year with figures; stops at a flat, cut or missing year, or a zero base
  function streak(Y) {
    const d = (Y && Y.dps) || [], e = (Y && Y.end) || [], i = lastIndex(d);
    if (i < 0) return {n: 0, span: 0, since: null, full: false, year: null, latest: null, prior: null};
    const latest = d[i], prior = i > 0 && ok(d[i - 1]) ? d[i - 1] : null;
    let k = i, n = 0;
    while (k > 0 && ok(d[k]) && ok(d[k - 1]) && d[k] > d[k - 1] && d[k - 1] > 0) { n++; k--; }
    return {n, span: i + 1, since: n > 0 && e[k + 1] ? e[k + 1].slice(0, 4) : null, full: n > 0 && k === 0, year: e[i] ? e[i].slice(0, 4) : null, latest, prior};
  }

  // dividends a share against earnings a share; a loss or missing figure means no payout ratio
  const payout = (dps, eps) => ok(dps, eps) && eps > 0 && dps >= 0 ? dps / eps : null;

  // one row per fiscal year, oldest first
  function annual(c) {
    const Y = c.years || {}, end = Y.end || [], dps = Y.dps || [], eps = Y.epsdil || [];
    return end.map((d, i) => {
      const v = ok(dps[i]) ? dps[i] : null, e = ok(eps[i]) ? eps[i] : null;
      return {end: d, year: d.slice(0, 4), dps: v, eps: e, payout: payout(v, e)};
    });
  }

  const math = {current, noDividend, growth, streak, payout, annual};

  // ---- the screen (browser only)
  const share = v => {
    if (!has(v)) return "–";
    const a = Math.abs(v), d = a > 0 && a < .01 ? 4 : a < 1 ? 3 : 2, x = num(v, d);
    return "$" + (d > 2 ? x.replace(/(\.\d{2}\d*?)0+$/, "$1") : x);
  };

  function draw(c) {
    const m = c.m || {}, x = c.x || {}, Y = c.years || {}, Q = c.quarters || {}, cur = math.current(c);
    const links = () => [openTab("lens", "See the Payout lens", "payout"), openTab("debt", "See where the cash went")];
    const linkRow = () => h("div", {class: "row", style: "flex-wrap:wrap;gap:0 20px"}, ...links());
    if (math.noDividend(c)) {
      return [
        h("h2", {}, "Dividends: none in the last ten years"),
        h("p", {}, "The company paid no dividend in the last ten years."),
        has(m.bby) && h("p", {class: "muted small"}, `Shares bought back, less sold, come to a net buyback yield of ${pct(m.bby)}.`),
        linkRow()
      ].filter(Boolean);
    }
    if (cur.dps == null) return [h("h2", {}, "Dividends"), h("p", {class: "muted"}, "No dividend figures on file."), linkRow()];

    const epay = math.payout(cur.dps, cur.eps), fpay = has(x.payout) ? x.payout : null, st = math.streak(Y);
    const phrase = cur.basis === "quarters" ? "in the last 12 months" : cur.end ? `in the ${cur.end.slice(0, 4)} full year` : "in the latest year";
    const where = cur.basis === "quarters" ? "last 12 months" : cur.end ? `${cur.end.slice(0, 4)} full year` : "latest";
    const head = cur.dps > 0 ? `Dividends: ${share(cur.dps)} a share ${phrase}, ${pct(m.divy)} yield` : `Dividends: no dividend ${phrase}`;

    const notes = [];
    if (has(cur.dps) && cur.dps > 0) {
      if (c.sector === "Real Estate") {
        if (fpay == null) notes.push("Property purchases count as investment and depreciation lowers profit: payout is shown against earnings, not free cash flow, and is often above 100%.");
      } else if (c.financial) {
        if (fpay == null) notes.push("Banks and insurers: free cash flow doesn't describe lending, so payout is shown against earnings only.");
      } else if (fpay == null && has(x.fcf) && x.fcf <= 0) {
        notes.push("Free cash flow was negative over the last 12 months, so a payout against it isn't meaningful.");
      }
      if (epay == null && has(cur.eps) && cur.eps <= 0) notes.push("The company made a loss over the last 12 months, so payout against earnings isn't meaningful.");
    }

    const charts = [];
    if ((Y.end || []).length >= 2 && (Y.dps || []).filter(has).length >= 2) {
      charts.push(box("Dividends a share by fiscal year", `per share, ${c.currency}, over the last ten fiscal years`,
        chart({x: Y.end, lab: z => z.slice(0, 4), full: day, series: [{name: "Dividends a share", v: Y.dps, col: S1}], kind: "col", fmt: share, name: "Dividends a share by fiscal year"})));
    }
    const qd = Q.dps || [], qe = Q.end || [];
    if (qe.length >= 2 && qd.length >= 2 && qd.slice(-12).filter(v => has(v) && v > 0).length >= 2) {
      const n = Math.min(qe.length, qd.length, 12), xs = qe.slice(-n), vs = qd.slice(-n);
      charts.push(box("Dividends a share by quarter", `per share, ${c.currency}, over the last ${n} quarters`,
        chart({x: xs, lab: z => MON[z.slice(5, 7) - 1] + " " + z.slice(2, 4), full: day, series: [{name: "Dividends a share", v: vs, col: S1}], kind: "col", fmt: share, name: "Dividends a share by quarter"})));
    }

    const win = st.span >= 10 ? "the last ten years" : `the last ${st.span} years`;
    let line = null;
    if (st.span > 1) {
      if (st.n > 0 && st.full) line = `Increased the dividend every year since ${st.since}, as far back as ${win} on record.`;
      else if (st.n >= 2) line = `Raised its dividend ${st.n} years in a row, in ${win}.`;
      else if (st.n === 1) line = `Raised its dividend in the latest year, in ${win}.`;
      else if (st.latest > 0 && st.prior === 0) line = `Started paying a dividend in ${st.year}.`;
      else if (st.prior != null && st.latest < st.prior) line = `Cut its dividend in ${st.year}, from ${share(st.prior)} to ${share(st.latest)}.`;
      else if (st.prior != null && st.latest === st.prior) line = `Held its dividend at ${share(st.latest)} in ${st.year}.`;
      else line = `Did not raise its dividend in ${st.year || "the latest year"}.`;
    }
    const growBox = box("Dividend growth", "a year, over the last ten fiscal years",
      table(["", "1 year", "3 years", "5 years"], [["Dividends a share", ...[1, 3, 5].map(n => sgn(math.growth(Y, n)))]]),
      line && h("p", {class: "small", style: "margin:10px 0 0"}, line));

    const rows = math.annual(c).slice().reverse();
    const yearTable = rows.length ? box("By fiscal year", "newest first; payout is dividends a share against diluted earnings a share",
      table(["Fiscal year", "Dividends a share", "Earnings a share", "Payout of earnings"], rows.map(r => [r.year, share(r.dps), has(r.eps) ? num(r.eps) : "–", pct(r.payout)]))) : null;

    return [
      h("h2", {}, head),
      h("div", {class: "tiles"},
        tile(share(cur.dps), `a share, ${where}`),
        tile(pct(m.divy), "dividend yield"),
        tile(pct(epay), "of earnings paid as dividends"),
        tile(fpay != null ? pct(fpay) : "–", "of free cash flow paid as dividends"),
        tile(has(m.bby) ? pct(m.bby) : "–", "net buyback yield")),
      notes.length > 0 && h("p", {class: "muted small"}, notes.join(" ")),
      charts.length > 0 && h("div", {class: "two"}, ...charts),
      h("div", {class: "two"}, growBox, yearTable),
      linkRow(),
      how("Dividends a share are what the company paid on each share. The latest figure adds the last four quarters, or uses the latest full year when quarterly figures aren't on file.",
        "Payout of earnings is dividends a share against diluted earnings a share over the same period; a dash means earnings were negative or missing. Payout of free cash flow is dividends paid against free cash flow, not shown for banks or property companies.",
        "Growth is a year, from the annual dividends a share over the last ten fiscal years; the run of increases counts only the years on file.")
    ].filter(Boolean);
  }

  function section(c) {
    return h("div", {}, ...draw(c));
  }
  return {section, math};
})();
if (typeof module !== "undefined") module.exports = DIV.math;
