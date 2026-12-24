// The Dividends screen on a company's Research page: what it pays a share, the yield, what that takes out of earnings and free
// cash flow, its safety checks, where its yield and payout sit against its peer group, how the dividend has grown over the
// last ten fiscal years, and dividends and earnings by fiscal year. Worked out from the company's own JSON (years, quarters,
// x, m) and the comparison group the page already loads. The sums are DIV.math (tests/test_dividend_math.py).
"use strict";
const DIV = (() => {
  const ok = v => v != null && isFinite(v);
  const lastIndex = a => { for (let i = a.length - 1; i >= 0; i--) if (ok(a[i])) return i; return -1; };
  const DAY = 864e5, days = (a, b) => (Date.parse(b) - Date.parse(a)) / DAY;
  const QUARTER_MIN = 75, QUARTER_MAX = 105;       // days between the ends of consecutive quarterly reports
  const MAX_AGE = 200;                              // days a latest quarter may sit behind the price or account date

  // whether the reports on file are consecutive quarters rather than half-years or irregular reports
  function quarterly(Q) {
    const e = (Q && Q.end) || [];
    if (e.length < 2) return false;
    for (let i = Math.max(1, e.length - 8); i < e.length; i++) {
      const gap = days(e[i - 1], e[i]);
      if (!ok(gap) || gap < QUARTER_MIN || gap > QUARTER_MAX) return false;
    }
    return true;
  }

  // what a share pays over 12 months: the last four quarterly reports added together only when they are consecutive quarters,
  // align with the latest fiscal year, and end near the price or account date; otherwise the latest full year with figures
  function current(c) {
    const Q = c.quarters || {}, Y = c.years || {};
    if (Array.isArray(Q.end) && Array.isArray(Q.dps) && Q.dps.length >= Q.end.length) {
      const n = Q.end.length;
      if (n >= 4) {
        const ends = Q.end.slice(n - 4), d = Q.dps.slice(n - 4);
        let good = d.every(ok);
        for (let i = 1; good && i < 4; i++) {
          const gap = days(ends[i - 1], ends[i]);
          if (!ok(gap) || gap < QUARTER_MIN || gap > QUARTER_MAX) good = false;
        }
        const lastEnd = ends[3], yEnd = (Y.end || [])[(Y.end || []).length - 1];
        if (good && yEnd) { const behind = days(lastEnd, yEnd); if (ok(behind) && behind > 14) good = false; }
        const ref = c.price_date || c.period;
        if (good && ref) { const age = days(lastEnd, ref); if (ok(age) && age > MAX_AGE) good = false; }
        if (good) {
          const e = (Q.epsdil || []).slice(n - 4);
          return {dps: d.reduce((a, b) => a + b, 0), eps: e.length === 4 && e.every(ok) ? e.reduce((a, b) => a + b, 0) : null, basis: "quarters", end: lastEnd, n: 4};
        }
      }
    }
    if (Array.isArray(Y.dps)) {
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

  // growth a year in a series over n years; needs both ends above zero and n years apart by the dates
  function growthOf(d, e, n) {
    d = d || []; e = e || [];
    const i = lastIndex(d), j = i - n;
    if (i < 0 || j < 0 || !ok(d[j]) || !ok(d[i]) || d[j] <= 0 || d[i] <= 0) return null;
    if (e[i] && e[j]) { const years = (Date.parse(e[i]) - Date.parse(e[j])) / DAY / 365.25; if (Math.abs(years - n) > .35) return null; }
    return (d[i] / d[j]) ** (1 / n) - 1;
  }
  const growth = (Y, n) => growthOf(Y && Y.dps, Y && Y.end, n);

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
  const payout = (dps, eps) => ok(dps) && ok(eps) && eps > 0 && dps >= 0 ? dps / eps : null;

  // one row per fiscal year, oldest first
  function annual(c) {
    const Y = c.years || {}, end = Y.end || [], dps = Y.dps || [], eps = Y.epsdil || [];
    return end.map((d, i) => {
      const v = ok(dps[i]) ? dps[i] : null, e = ok(eps[i]) ? eps[i] : null;
      return {end: d, year: d.slice(0, 4), dps: v, eps: e, payout: payout(v, e)};
    });
  }

  // dividends plus net buybacks, as a share of market value; both are fractions of the same market value
  const totalYield = m => m && ok(m.divy) && ok(m.bby) ? m.divy + m.bby : null;

  // dividends paid against profit, worked out from two yields against market value: (dividends / market value) / (profit / market value)
  const cashPayout = r => r && ok(r.divy) && ok(r.ey) && r.ey > 0 && r.divy >= 0 ? r.divy / r.ey : null;

  // the median of a list of figures and how many lie strictly below a value, with missing figures left out
  function rankOf(values, v) {
    const xs = (values || []).filter(ok).sort((a, b) => a - b), n = xs.length;
    if (!n) return {n: 0, median: null, below: null, share: null};
    const median = n % 2 ? xs[(n - 1) / 2] : (xs[n / 2 - 1] + xs[n / 2]) / 2;
    if (!ok(v)) return {n, median, below: null, share: null};
    const below = xs.filter(x => x < v).length;
    return {n, median, below, share: below / n};
  }

  // where a company's dividend yield, payout of earnings and shareholder yield sit among its other peers
  function peerStats(others, mine, ownPay) {
    others = others || []; mine = mine || {};
    const yields = others.map(r => ok(r.divy) ? r.divy : null), withYield = yields.filter(ok).length;
    const payers = others.filter(r => ok(r.divy) && r.divy > 0).length;
    const myYield = ok(mine.divy) ? mine.divy : null;
    const myPay = ok(ownPay) ? ownPay : cashPayout(mine);
    return {
      total: others.length,
      yield: {...rankOf(yields, myYield), value: myYield, payers, withYield, payerShare: withYield ? payers / withYield : null},
      payout: {...rankOf(others.map(cashPayout), myPay), value: myPay},
      shareholder: {...rankOf(others.map(totalYield), totalYield(mine)), value: totalYield(mine)}
    };
  }

  // fixed rules on the figures already on the page; each check is pass, close, fail, or skip when it doesn't apply or has no figure
  function safety(c, cur) {
    cur = cur || current(c);
    const x = c.x || {}, Y = c.years || {}, st = streak(Y), out = [];
    const add = (key, state, value, why) => out.push({key, state, value: ok(value) ? value : null, why: why || null});
    const financial = !!c.financial, realestate = c.sector === "Real Estate";

    if (realestate) add("payout_earnings", "skip", null, "real_estate");
    else if (!ok(cur.eps)) add("payout_earnings", "skip", null, "missing_eps");
    else if (cur.eps <= 0) add("payout_earnings", "fail", null, "loss");
    else { const v = payout(cur.dps, cur.eps); if (ok(v)) add("payout_earnings", v <= .6 ? "pass" : v <= .8 ? "close" : "fail", v); else add("payout_earnings", "skip", null, "missing"); }

    if (financial) add("payout_fcf", "skip", null, "financial");
    else if (realestate) add("payout_fcf", "skip", null, "real_estate");
    else if (!ok(x.fcf)) add("payout_fcf", "skip", null, "missing_fcf");
    else if (x.fcf <= 0) add("payout_fcf", "fail", null, "negative_fcf");
    else if (!ok(x.payout)) add("payout_fcf", "skip", null, "missing");
    else add("payout_fcf", x.payout <= .7 ? "pass" : x.payout <= .9 ? "close" : "fail", x.payout);

    if (financial) add("debt", "skip", null, "financial");
    else if (ok(x.nd_ebitda)) add("debt", x.nd_ebitda < 2 ? "pass" : x.nd_ebitda <= 4 ? "close" : "fail", x.nd_ebitda, x.nd_ebitda < 0 ? "net_cash" : null);
    else if (!ok(x.netdebt)) add("debt", "skip", null, "missing");
    else if (x.netdebt <= 0) add("debt", "pass", null, "net_cash");
    else if (!ok(x.ebitda)) add("debt", "skip", null, "missing");
    else if (x.ebitda <= 0) add("debt", "fail", null, "no_ebitda");
    else add("debt", "skip", null, "missing");

    if (financial) add("interest", "skip", null, "financial");
    else if (!ok(x.cover)) add("interest", "skip", null, "no_interest");
    else add("interest", x.cover >= 4 ? "pass" : x.cover >= 2 ? "close" : "fail", x.cover);

    if (financial) add("current", "skip", null, "financial");
    else if (!ok(x.current)) add("current", "skip", null, "missing");
    else add("current", x.current >= 1.5 ? "pass" : x.current >= 1 ? "close" : "fail", x.current);

    if (st.span <= 1 || st.latest == null) add("record", "skip", null, "too_few_years");
    else if (st.prior == null) add("record", "skip", null, "missing_prior");
    else if (st.latest < st.prior) add("record", "fail", st.prior > 0 ? st.latest / st.prior - 1 : null, "cut");
    else if (st.latest === st.prior) add("record", "close", 0, "flat");
    else if (st.prior <= 0) add("record", "close", 0, "started");
    else add("record", st.n >= 5 ? "pass" : "close", st.n, "rising");

    const counted = out.filter(ch => ch.state !== "skip");
    return {checks: out, counted: counted.length, passes: counted.filter(ch => ch.state === "pass").length};
  }

  const math = {current, noDividend, growth, growthOf, streak, payout, annual, quarterly, totalYield, cashPayout, rankOf, peerStats, safety};

  // ---- the screen (browser only)
  function share(v, cur = "USD") {
    if (!has(v)) return "–";
    const a = Math.abs(v), d = a > 0 && a < .01 ? 4 : a < 1 ? 3 : 2;
    let x = num(v, d);
    if (d > 2) x = x.replace(/(\.\d{2}\d*?)0+$/, "$1");
    const minus = x.startsWith("−"), body = minus ? x.slice(1) : x;
    return (minus ? "−" : "") + (cur === "USD" || !cur ? "$" + body : body + " " + cur);
  }
  const yld = v => pct(v, has(v) && Math.abs(v) > 0 && Math.abs(v) < .01 ? 2 : 1);

  const CHECK_NAMES = {
    payout_earnings: "Payout of earnings", payout_fcf: "Payout of free cash flow", debt: "Debt, less cash, against EBITDA",
    interest: "Operating profit against interest", current: "Current assets against bills due in a year", record: "Dividend record"
  };
  function checkRules(ch) {
    switch (ch.key) {
      case "payout_earnings": return {pass: "60% or less", close: "60% to 80%", fail: ch.why === "loss" ? "paid while making a loss" : "over 80%"};
      case "payout_fcf": return {pass: "70% or less", close: "70% to 90%", fail: ch.why === "negative_fcf" ? "free cash flow was negative" : "over 90%"};
      case "debt": return {pass: "under 2×", close: "2× to 4×", fail: ch.why === "no_ebitda" ? "in debt, with no positive EBITDA" : "over 4×"};
      case "interest": return {pass: "4× or more", close: "2× to 4×", fail: "under 2×"};
      case "current": return {pass: "1.5× or more", close: "1× to 1.5×", fail: "under 1×"};
      case "record": return {
        pass: "5 years or more of increases",
        close: ch.why === "started" ? "started paying" : ch.why === "flat" ? "held flat" : "rising less than 5 years",
        fail: "cut from the year before"
      };
    }
  }
  function checkFigure(ch) {
    switch (ch.key) {
      case "payout_earnings": return ch.value != null ? pct(ch.value) : ch.why === "loss" ? "loss" : "–";
      case "payout_fcf": return ch.value != null ? pct(ch.value) : ch.why === "negative_fcf" ? "negative" : "–";
      case "debt": return ch.why === "net_cash" ? "net cash" : ch.value != null ? mult(ch.value) : ch.why === "no_ebitda" ? "no EBITDA" : "–";
      case "interest": return ch.value != null ? mult(ch.value) : "–";
      case "current": return ch.value != null ? mult(ch.value, 2) : "–";
      case "record":
        if (ch.why === "rising") return `${ch.value} ${ch.value === 1 ? "year" : "years"} rising`;
        if (ch.why === "started") return "started";
        if (ch.why === "flat") return "held";
        if (ch.why === "cut") return ch.value != null ? sgn(ch.value, 0) : "cut";
        return "–";
    }
    return "–";
  }
  function skipReason(ch) {
    switch (ch.why) {
      case "financial": return "Not counted: banks and insurers";
      case "real_estate": return ch.key === "payout_fcf" ? "Not counted: property purchases count as investment" : "Not counted: depreciation lowers earnings";
      case "no_interest": return "Not counted: interest isn't reported separately";
      case "too_few_years": case "missing_prior": return "Not counted: fewer than two years on file";
      case "missing_eps": case "missing_fcf": case "missing": return "Not counted: no figure on file";
      default: return "Not counted";
    }
  }
  function safetyBox(c, cur) {
    const S = math.safety(c, cur);
    if (!S.counted) return null;
    const rows = S.checks.map(ch => {
      const result = ch.state === "skip" ? h("td", {class: "l muted"}, skipReason(ch))
        : (() => { const r = checkRules(ch), word = ch.state === "pass" ? "Pass" : ch.state === "close" ? "Close" : "Fail";
            return h("td", {class: "l " + (ch.state === "pass" ? "ok" : ch.state === "close" ? "late" : "bad")}, h("b", {}, word), " · " + r[ch.state]); })();
      return [CHECK_NAMES[ch.key], checkFigure(ch), result];
    });
    const title = `Dividend safety checks: passes ${S.passes} of ${S.counted} check${S.counted === 1 ? "" : "s"}`;
    return box(title, "Fixed rules on the figures above", table(["Check", "Figure", h("span", {class: "l"}, "Result")], rows));
  }

  function rankText(r) {
    if (!ok(r.share)) return "–";
    if (r.median != null && ok(r.value) && Math.abs(r.value - r.median) < 1e-12) return "at the peer median";
    if (r.below === 0) return "below the peer median";
    if (r.below === r.n) return "above all peers";
    return `higher than ${pct(r.share, 0)} of peers`;
  }
  function peerBox(c, cur) {
    if (typeof later !== "function" || typeof withOwn !== "function") return null;
    return later(g => {
      const others = withOwn(g).filter(r => r.t !== c.t);
      if (!others.length) return [box("Against its peers", g.name, h("p", {class: "muted"}, "No other companies in the comparison group."))];
      const epay = math.payout(cur.dps, cur.eps), P = math.peerStats(others, c.m || {}, epay);
      const rows = [
        ["Dividend yield", yld(P.yield.value), yld(P.yield.median), h("td", {class: "l"}, rankText(P.yield))],
        ["Payout of earnings", P.payout.value != null ? pct(P.payout.value) : has(cur.eps) && cur.eps <= 0 ? "loss" : "–", pct(P.payout.median), h("td", {class: "l"}, rankText(P.payout))],
        ["Shareholder yield", yld(P.shareholder.value), yld(P.shareholder.median), h("td", {class: "l"}, rankText(P.shareholder))]
      ];
      const withY = P.yield.withYield, payers = P.yield.payers;
      const payerText = !withY ? "No peer dividend figures on file."
        : !payers ? `None of the ${withY} peers with figures pay a dividend.`
        : `${payers} of ${withY} peers with figures pay a dividend (${pct(P.yield.payerShare, 0)}).`;
      return [box("Against its peers", `${P.total} other ${P.total === 1 ? "company" : "companies"} in ${g.name}`,
        table(["", c.t, "Peer median", h("span", {class: "l"}, "Standing")], rows), h("p", {class: "muted small", style: "margin:10px 0 0"}, payerText))];
    });
  }

  function draw(c) {
    const m = c.m || {}, x = c.x || {}, Y = c.years || {}, Q = c.quarters || {}, cur = math.current(c);
    const links = () => [openTab("lens", "See the Payout lens", "payout"), openTab("debt", "See where the cash went"), openTab("fa", "See the accounts by year")];
    const linkRow = () => h("div", {class: "row", style: "flex-wrap:wrap;gap:0 20px"}, ...links());
    if (math.noDividend(c)) {
      const ten = (Y.end || []).length >= 10, when = ten ? "in the last ten years" : "on record";
      return [
        h("h2", {}, `Dividends: none ${when}`),
        h("p", {}, `The company paid no dividend ${when}.`),
        has(m.bby) && h("p", {class: "muted small"}, `Shares bought back, less sold, come to a net buyback yield of ${yld(m.bby)}.`),
        peerBox(c, cur),
        linkRow()
      ].filter(Boolean);
    }
    if (cur.dps == null) return [h("h2", {}, "Dividends"), h("p", {class: "muted"}, "No dividend figures on file."), linkRow()];

    const sh = v => share(v, c.currency);
    const epay = math.payout(cur.dps, cur.eps), fpay = has(x.payout) ? x.payout : null, st = math.streak(Y);
    const phrase = cur.basis === "quarters" ? "in the last 12 months" : cur.end ? `in the ${cur.end.slice(0, 4)} full year` : "in the latest year";
    const where = cur.basis === "quarters" ? "last 12 months" : cur.end ? `${cur.end.slice(0, 4)} full year` : "latest";
    const head = cur.dps > 0 ? `Dividends: ${sh(cur.dps)} a share ${phrase}, ${yld(m.divy)} yield` : `Dividends: no dividend ${phrase}`;
    const ty = math.totalYield(m);

    const notes = [];
    if (has(cur.dps) && cur.dps > 0) {
      if (c.sector === "Real Estate") {
        if (fpay == null) notes.push("Property purchases count as investment and depreciation lowers profit: payout is shown against earnings, not free cash flow, and is often above 100%.");
      } else if (c.financial) {
        if (fpay == null) notes.push("Banks and insurers: free cash flow doesn't describe lending, so payout is shown against earnings only.");
      } else if (fpay == null && has(x.fcf) && x.fcf <= 0) {
        notes.push("Free cash flow was negative over the last 12 months, so a payout against it isn't meaningful.");
      }
      if (epay == null && has(cur.eps) && cur.eps <= 0) notes.push(`The company made a loss ${cur.basis === "quarters" ? "over the last 12 months" : cur.end ? `in the ${cur.end.slice(0, 4)} full year` : "in its latest year"}, so payout against earnings isn't meaningful.`);
    }

    const charts = [];
    const yn = (Y.end || []).length;
    if (yn >= 2 && (Y.dps || []).filter(has).length >= 2) {
      charts.push(box("Dividends a share by fiscal year", `per share, ${c.currency}, over the last ${yn >= 10 ? "ten" : yn} fiscal years`,
        chart({x: Y.end, lab: z => z.slice(0, 4), full: day, series: [{name: "Dividends a share", v: Y.dps, col: S1}], kind: "col", fmt: sh, name: "Dividends a share by fiscal year"})));
    }
    const qd = Q.dps || [], qe = Q.end || [];
    if (qe.length >= 2 && qd.length >= 2 && qd.slice(-12).filter(v => has(v) && v > 0).length >= 2) {
      const n = Math.min(qe.length, qd.length, 12), xs = qe.slice(-n), vs = qd.slice(-n), isQ = math.quarterly(Q);
      charts.push(box(isQ ? "Dividends a share by quarter" : "Dividends a share by report", isQ ? `per share, ${c.currency}, over the last ${n} quarters` : `per share, ${c.currency}, the last ${n} reports`,
        chart({x: xs, lab: z => MON[z.slice(5, 7) - 1] + " " + z.slice(2, 4), full: day, series: [{name: "Dividends a share", v: vs, col: S1}], kind: "col", fmt: sh, name: isQ ? "Dividends a share by quarter" : "Dividends a share by report"})));
    }

    const win = st.span >= 10 ? "the last ten years" : `the last ${st.span} years`;
    let line = null;
    if (st.span > 1) {
      if (st.n > 0 && st.full) line = `Increased the dividend every year since ${st.since}, as far back as ${win} on record.`;
      else if (st.n >= 2) line = `Raised its dividend ${st.n} years in a row, in ${win}.`;
      else if (st.n === 1) line = `Raised its dividend in the latest year, in ${win}.`;
      else if (st.latest > 0 && st.prior === 0) line = `Started paying a dividend in ${st.year}.`;
      else if (st.prior != null && st.latest < st.prior) line = `Cut its dividend in ${st.year}, from ${sh(st.prior)} to ${sh(st.latest)}.`;
      else if (st.prior != null && st.latest === st.prior) line = `Held its dividend at ${sh(st.latest)} in ${st.year}.`;
      else line = `Did not raise its dividend in ${st.year || "the latest year"}.`;
    }
    const growBox = box("Dividend growth", `a year, over ${yn >= 10 ? "the last ten fiscal years" : "the fiscal years on file"}`,
      table(["", "1 year", "3 years", "5 years"], [
        ["Dividends a share", ...[1, 3, 5].map(n => sgn(math.growth(Y, n)))],
        ["Earnings a share", ...[1, 3, 5].map(n => sgn(math.growthOf(Y.epsdil, Y.end, n)))]
      ]), line && h("p", {class: "small", style: "margin:10px 0 0"}, line));

    const rows = math.annual(c).slice().reverse();
    const yearTable = rows.length ? box("By fiscal year", `newest first${c.currency !== "USD" ? `, in ${c.currency}` : ""}; payout is dividends a share against diluted earnings a share`,
      table(["Fiscal year", "Dividends a share", "Earnings a share", "Payout of earnings"], rows.map(r => [r.year, sh(r.dps), has(r.eps) ? num(r.eps) : "–", pct(r.payout)]))) : null;

    return [
      h("h2", {}, head),
      h("div", {class: "tiles"},
        tile(sh(cur.dps), `a share, ${where}`),
        tile(yld(m.divy), "dividend yield"),
        tile(yld(ty), "shareholder yield, dividends plus net buybacks"),
        tile(pct(epay), "of earnings paid as dividends"),
        tile(fpay != null ? pct(fpay) : "–", "of free cash flow paid as dividends"),
        tile(has(m.bby) ? yld(m.bby) : "–", "net buyback yield")),
      notes.length > 0 && h("p", {class: "muted small"}, notes.join(" ")),
      safetyBox(c, cur),
      peerBox(c, cur),
      charts.length > 0 && h("div", {class: "two"}, ...charts),
      h("div", {class: "two"}, growBox, yearTable),
      linkRow(),
      how("Dividends a share are what the company paid on each share. The latest figure adds the last four reports only when they are consecutive quarters close to the latest accounts; otherwise it uses the latest full fiscal year with figures.",
        "Payout of earnings is dividends a share against diluted earnings a share over the same period; a dash means earnings were negative or missing. Payout of free cash flow is dividends paid against free cash flow over the last 12 months, not shown for banks, insurers or property companies. Shareholder yield adds net buybacks to the dividend yield.",
        "Growth is a year, from the fiscal-year figures on file; the run of increases counts only the years on file. The safety checks are fixed rules on the figures above, with measures that don't fit banks, insurers or property companies left out; they flag what to check, not whether a cut will happen.",
        "Peer figures compare with the other companies in the company's comparison group; payout uses dividends paid against profit, and peer medians use the companies with figures.")
    ].filter(Boolean);
  }

  function section(c) {
    return h("div", {}, ...draw(c));
  }
  return {section, math};
})();
if (typeof module !== "undefined") module.exports = DIV.math;
