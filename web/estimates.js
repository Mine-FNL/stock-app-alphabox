// The Analysts screen on a company's Research page: analyst price targets, ratings, earnings and revenue estimates,
// estimate revisions, past results against estimates, the next results date and recent rating changes. The data is the
// "est" object built into the company's JSON by scripts/build_estimates.py; nothing extra is fetched and nothing is worked
// out as a recommendation. The pure sums and formats are EST.math (tested in tests/test_estimates.py).
"use strict";
const EST = (() => {
  const ok = v => typeof v === "number" && Number.isFinite(v);
  const math = {
    upside(mean, close) { return ok(mean) && ok(close) && close > 0 ? mean / close - 1 : null; },
    forwardPE(close, eps) { return ok(close) && ok(eps) && close > 0 && eps > 0 ? close / eps : null; },
    growth(now, then) { return ok(now) && ok(then) && then > 0 && now >= 0 ? now / then - 1 : null; },
    ratingTotal(c) { if (!Array.isArray(c) || !c.length) return null; const v = c.filter(ok); return v.length ? v.reduce((a, b) => a + b, 0) : null; },
    ratingShare(c, i) { const t = math.ratingTotal(c); return t > 0 && Array.isArray(c) && ok(c[i]) ? c[i] / t : null; },
    clock(t) {
      const m = /^(\d{1,2}):(\d{2})$/.exec(String(t || ""));
      if (!m) return null;
      let h = +m[1], mi = +m[2];
      if (h > 23 || mi > 59) return null;
      const ap = h < 12 ? "am" : "pm";
      h = h % 12 || 12;
      return `${h}:${String(mi).padStart(2, "0")} ${ap}`;
    },
    stale(at, ref, days = 30) {
      const d = x => /^\d{4}-\d{2}-\d{2}$/.test(x || "") ? Date.parse(x + "T00:00:00Z") : NaN;
      const a = d(at), r = d(ref);
      return isFinite(a) && isFinite(r) ? (r - a) / 864e5 > days : false;
    },
    upcoming(next, ref) {
      if (!next || !/^\d{4}-\d{2}-\d{2}$/.test(next.d || "")) return false;
      return !/^\d{4}-\d{2}-\d{2}$/.test(ref || "") || next.d >= ref;
    },
    action(a, pt) {
      const base = {up: "Upgrade", down: "Downgrade", main: "Keeps rating", init: "Starts coverage", reit: "Repeats rating"}[a] || "Changes rating";
      const t = {Raises: "raises target", Lowers: "lowers target", Maintains: "keeps target", Announces: "sets target"}[pt];
      return t ? `${base}, ${t}` : base;
    },
    rating(from, to) {
      return from && to ? (from === to ? to : `${from} → ${to}`) : to || from || null;
    }
  };

  const PERIODS = [["0q", "Current quarter"], ["+1q", "Next quarter"], ["0y", "Current year"], ["+1y", "Next year"]];
  const RATINGS = ["Strong buy", "Buy", "Hold", "Sell", "Strong sell"];
  const RCOLS = ["var(--good)", "color-mix(in srgb, var(--good) 55%, var(--card))", "var(--muted)", "color-mix(in srgb, var(--bad) 55%, var(--card))", "var(--bad)"];

  const nothing = () => [h("h2", {}, "Analysts"), h("p", {class: "muted"}, "No analyst estimates on file yet.")];
  const filled = E => {
    if (!E || typeof E !== "object") return false;
    const any = o => !!o && typeof o === "object" && Object.keys(o).length > 0;
    return any(E.px) || any(E.rat) || any(E.eps) || any(E.rev) || any(E.tr) || any(E.rv) ||
      (Array.isArray(E.surp) && E.surp.length > 0) || !!E.next || (Array.isArray(E.ud) && E.ud.length > 0);
  };
  const epsDigits = v => Math.abs(v) < 1 ? 3 : 2;
  const epsFmt = v => has(v) ? num(v, epsDigits(v)) : "–";
  const money = (v, cur) => cur === "USD" ? usd(v) : has(v) ? big(v) + " " + cur : "–";
  const monthYear = d => /^\d{4}-\d{2}/.test(d || "") ? MON[+d.slice(5, 7) - 1] + " " + d.slice(0, 4) : "";
  const plural = (n, one, many) => n === 1 ? one : many;

  function rangeBar(px, close) {
    const marks = [];
    if (has(px.low)) marks.push(["Low", px.low, "var(--muted)"]);
    if (has(px.median)) marks.push(["Median", px.median, S2]);
    if (has(px.mean)) marks.push(["Mean", px.mean, S1]);
    if (has(px.high)) marks.push(["High", px.high, "var(--muted)"]);
    if (has(close)) marks.push(["Last close", close, "var(--fg)"]);
    const vals = marks.map(m => m[1]).filter(has);
    if (vals.length < 2) return null;
    const lo = Math.min(...vals), hi = Math.max(...vals), pad = (hi - lo || Math.abs(hi) || 1) * .08;
    const a = lo - pad, b = hi + pad, W = 620, H = 48, L = 16, R = 16, y = 24;
    const X = v => L + (W - L - R) * (v - a) / (b - a);
    const svg = s("svg", {viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Analyst price targets and the last close"});
    svg.append(s("line", {x1: L, x2: W - R, y1: y, y2: y, stroke: "var(--line)", "stroke-width": 1}));
    if (has(px.low) && has(px.high) && px.high > px.low) svg.append(s("rect", {x: X(px.low), y: y - 5, width: Math.max(1, X(px.high) - X(px.low)), height: 10, rx: 5, fill: "color-mix(in srgb, var(--s1) 16%, var(--card))"}));
    for (const [name, v, col] of marks) {
      const x = X(v);
      if (name === "Mean") svg.append(s("circle", {cx: x, cy: y, r: 6, fill: S1, stroke: "var(--card)", "stroke-width": 2}));
      else if (name === "Median") svg.append(s("line", {x1: x, x2: x, y1: y - 9, y2: y + 9, stroke: S2, "stroke-width": 3}));
      else if (name === "Last close") svg.append(s("line", {x1: x, x2: x, y1: y - 12, y2: y + 12, stroke: "var(--fg)", "stroke-width": 2}));
      else svg.append(s("circle", {cx: x, cy: y, r: 3, fill: "var(--muted)"}));
    }
    const key = h("div", {class: "key"}, marks.map(([name, v, col]) => { const i = h("i"); i.style.background = col; return h("span", {}, i, `${name} $${num(v, 2)}`); }));
    return h("div", {}, svg, key);
  }

  function ratings(E) {
    const r = E.rat; if (!r || !r.now) return null;
    const periods = [["now", "Now"], ["m1", "1 month ago"], ["m3", "3 months ago"]].filter(([k]) => Array.isArray(r[k]));
    if (!periods.length) return null;
    const total = math.ratingTotal(r.now);
    const bar = h("div", {class: "row", style: "height:12px;border-radius:6px;overflow:hidden;background:var(--track);margin:4px 0 14px", "aria-hidden": "true"});
    RATINGS.forEach((name, i) => {
      const share = math.ratingShare(r.now, i);
      if (share > 0) { const seg = h("span"); seg.style.cssText = `display:block;height:100%;width:${(100 * share).toFixed(3)}%;background:${RCOLS[i]}`; seg.title = `${name}: ${r.now[i]}`; bar.append(seg); }
    });
    const rows = RATINGS.map((name, i) => [h("td", {class: "l"}, name), ...periods.map(([k]) => has(r[k][i]) ? String(r[k][i]) : "–"), has(r.now[i]) && total > 0 ? pct(r.now[i] / total, 0) : "–"]);
    rows.push([h("td", {class: "l"}, h("b", {}, "Total")), ...periods.map(([k]) => { const t = math.ratingTotal(r[k]); return has(t) ? h("td", {}, h("b", {}, String(t))) : "–"; }), has(total) && total > 0 ? "100%" : "–"]);
    return box("Consensus ratings", "How analysts rate the shares now, from strong buy on the left to strong sell on the right.",
      bar, table(["Rating", ...periods.map(p => p[1]), "Share now"], rows));
  }

  function estimatesTable(block, kind, cur) {
    const rows = PERIODS.filter(([p]) => block && block[p] && ["avg", "low", "high", "n", "ya", "g"].some(k => block[p][k] != null));
    if (!rows.length) return null;
    const fmt = kind === "eps" ? epsFmt : v => money(v, cur);
    return table(["Period", "Average", "Low", "High", "Analysts", "Year before", "Growth"], rows.map(([p, label]) => {
      const x = block[p], end = monthYear(x.end);
      const g = math.growth(x.avg, x.ya);
      return [`${label}${end ? " · " + end : ""}`, fmt(x.avg), fmt(x.low), fmt(x.high), has(x.n) ? String(x.n) : "–", fmt(x.ya),
        h("td", {class: tone(g)}, has(g) ? sgn(g, 1) : "–")];
    }));
  }

  function revisions(E) {
    const tr = E.tr || {}, rv = E.rv || {};
    const rows = PERIODS.filter(([p]) => tr[p] || rv[p]);
    if (!rows.length) return null;
    const fmt = epsFmt, mark = (v, up) => !has(v) ? "–" : v === 0 ? "0" : (up ? "▲ " : "▼ ") + v;
    return box("Earnings estimate revisions", "The average earnings-a-share estimate over 90 days, and how many analysts raised or cut it.",
      table(["Period", "Now", "7 days ago", "30 days ago", "60 days ago", "90 days ago", "Raised, 7 days", "Cut, 7 days", "Raised, 30 days", "Cut, 30 days"],
        rows.map(([p, label]) => {
          const t = tr[p] || {}, v = rv[p] || {};
          return [label, fmt(t.cur), fmt(t.d7), fmt(t.d30), fmt(t.d60), fmt(t.d90),
            h("td", {class: has(v.u7) && v.u7 > 0 ? "up" : ""}, mark(v.u7, true)), h("td", {class: has(v.d7) && v.d7 > 0 ? "down" : ""}, mark(v.d7, false)),
            h("td", {class: has(v.u30) && v.u30 > 0 ? "up" : ""}, mark(v.u30, true)), h("td", {class: has(v.d30) && v.d30 > 0 ? "down" : ""}, mark(v.d30, false))];
        })));
  }

  function surprises(E) {
    const rows = E.surp || []; if (!rows.length) return null;
    return box("Past results against estimates", "Earnings a share reported against what analysts expected at the time.",
      table(["Quarter end", "Reported", "Estimated", "Difference", "Surprise"], rows.map(([d, actual, est, surprise]) => {
        const diff = has(actual) && has(est) ? actual - est : null;
        return [day(d), epsFmt(actual), epsFmt(est),
          h("td", {class: tone(diff)}, has(diff) ? (diff > 0 ? "+" : "") + num(diff, epsDigits(diff)) : "–"), h("td", {class: tone(surprise)}, has(surprise) ? sgn(surprise, 1) : "–")];
      })));
  }

  function changes(E) {
    const rows = E.ud || []; if (!rows.length) return null;
    return box("Rating and price-target changes", "Recent analyst rating changes and price targets; newest first.",
      table(["Date", "Firm", "Action", "Rating", "Price target"], rows.map(([d, firm, action, from, to, ptAction, target, prior]) => {
        let pt = "–";
        if (has(target) && has(prior) && target !== prior) pt = h("span", {}, "$" + num(target, 2), h("span", {class: "muted small"}, ` was $${num(prior, 2)}`));
        else if (has(target)) pt = "$" + num(target, 2);
        else if (has(prior)) pt = h("span", {class: "muted"}, "was $" + num(prior, 2));
        return [day(d), h("td", {class: "l"}, firm), h("td", {class: "l"}, math.action(action, ptAction)), h("td", {class: "l"}, math.rating(from, to) || "–"), pt];
      })));
  }

  function section(C) {
    const E = C && C.est;
    if (!filled(E)) return nothing();
    const out = [], px = E.px, cur = E.cur || {}, close = C.close;
    const u = px ? math.upside(px.mean, close) : null;
    const rel = has(u) ? (flat(u, 1) ? "level with the close" : `${pct(Math.abs(u), 1)} ${u > 0 ? "above" : "below"} the close`) : null;
    const nRat = E.rat && E.rat.now ? math.ratingTotal(E.rat.now) : null;
    out.push(h("h2", {}, has(u) ? `Analysts: mean price target $${num(px.mean, 2)}, ${rel}`
      : has(nRat) && nRat > 0 ? `Analysts: ${nRat} ${plural(nRat, "rating", "ratings")} on file` : "Analyst estimates"));
    out.push(h("p", {class: "muted"}, `Estimates as of ${E.at ? day(E.at) : "an unknown date"}.`));
    if (E.at && typeof IX !== "undefined" && IX && math.stale(E.at, IX.prices, 30))
      out.push(h("p", {class: "note"}, `No recent analyst estimates on file: these figures are from ${day(E.at)}.`));

    const tiles = [];
    if (px) {
      if (has(px.mean)) tiles.push(tile("$" + num(px.mean, 2), "mean price target" + (rel ? ", " + rel : "")));
      if (has(px.median)) { const um = math.upside(px.median, close); tiles.push(tile("$" + num(px.median, 2), "median price target" + (has(um) && !flat(um, 1) ? `, ${pct(Math.abs(um), 1)} ${um > 0 ? "above" : "below"} the close` : ""))); }
      if (has(px.high)) tiles.push(tile("$" + num(px.high, 2), "high price target"));
      if (has(px.low)) tiles.push(tile("$" + num(px.low, 2), "low price target"));
      if (has(px.n)) tiles.push(tile(String(px.n), `analyst${px.n === 1 ? "" : "s"} covering the stock`));
    }
    const next = E.next;
    if (next && math.upcoming(next, typeof IX !== "undefined" && IX ? IX.prices : null)) {
      const t = math.clock(next.t);
      tiles.push(tile(day(next.d), `next results${t ? ", " + t + " New York time" : ""}${next.est ? " (estimated date)" : ""}`));
    }
    if (tiles.length) out.push(h("div", {class: "tiles"}, ...tiles));

    if (px) {
      const rb = rangeBar(px, close);
      if (rb) out.push(h("div", {class: "box"}, h("h3", {}, "Price targets"), h("div", {class: "muted small"}, "Low to high among the analysts covering the stock; the blue dot is the mean, the orange tick the median and the dark line the last close."), rb));
    }
    const rt = ratings(E); if (rt) out.push(rt);

    if ((E.eps && Object.keys(E.eps).length) || (E.rev && Object.keys(E.rev).length)) {
      const epsCur = cur.eps || C.currency, revCur = cur.rev || C.currency;
      const cards = [];
      const et = estimatesTable(E.eps, "eps", epsCur);
      if (et) cards.push(box("Earnings a share estimates", `Average, low and high of the analysts' forecasts; ${epsCur} a share.`, et));
      const rv = estimatesTable(E.rev, "rev", revCur);
      if (rv) cards.push(box("Revenue estimates", `Average, low and high of the analysts' forecasts; ${revCur}.`, rv));
      if (cards.length) out.push(h("div", {class: "two"}, ...cards));
      const fpe = [];
      if (E.eps && E.eps["0y"] && has(E.eps["0y"].avg)) {
        const v = math.forwardPE(close, E.eps["0y"].avg);
        fpe.push(tile(mult(v), "price to earnings, current year estimate" + (E.eps["0y"].avg <= 0 ? " (a loss)" : "")));
      }
      if (E.eps && E.eps["+1y"] && has(E.eps["+1y"].avg)) {
        const v = math.forwardPE(close, E.eps["+1y"].avg);
        fpe.push(tile(mult(v), "price to earnings, next year estimate" + (E.eps["+1y"].avg <= 0 ? " (a loss)" : "")));
      }
      if (fpe.length) out.push(h("div", {class: "tiles"}, ...fpe));
    }
    const rv = revisions(E); if (rv) out.push(rv);
    const sp = surprises(E); if (sp) out.push(sp);
    const ch = changes(E); if (ch) out.push(ch);
    out.push(how("Price targets are the mean, median, high and low of the analysts' targets. Ratings are the counts of analysts at each level. Estimates are the average of the analysts covering the company; the raised and cut counts are how many changed their earnings estimate in the last week or month.",
      "Forward price to earnings divides the last close by the average earnings-a-share estimate. The earnings date comes from the company's or analysts' latest indication; a date marked estimated is not confirmed yet."));
    return out;
  }

  return {section, math};
})();
if (typeof module !== "undefined") module.exports = EST.math;
