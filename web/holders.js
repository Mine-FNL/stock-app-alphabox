// The Fund holders screen: US mutual funds and ETFs that reported holding the company's shares, and the largest of them
// (scripts/build_holders.py). Needs ui.js. HOLDERS.section(company) returns the screen's elements.
"use strict";
const HOLDERS = (() => {
  const top = x => (x && Array.isArray(x.top)) ? x.top : [];
  const totalShares = v => has(v) ? (v >= 1e6 ? big(v) : num(v, 0)) : "–";
  const headline = x => `Fund holders: ${has(x.funds) ? x.funds.toLocaleString("en-US") : "–"} fund${x.funds === 1 ? " holds" : "s hold"} ${usd(x.value)}`;
  const rows = x => {
    const total = Number(x && x.value);
    return top(x).map(([name, value, shares]) => {
      const share = has(total) && total > 0 && has(value) ? value / total : null;
      return [name, usd(value), pct(share, 1), has(shares) ? num(shares, 0) : "–"];
    });
  };
  function section(C) {
    if (!("own" in C)) return [h("h2", {}, "Fund holders"), h("p", {class: "muted"}, "Fund holdings aren't built yet.")];
    const x = C.own;
    if (!x) return [h("h2", {}, "Fund holders"), h("p", {class: "muted"}, "No fund holdings on file.")];
    const when = x.q ? `${x.q} reports${x.date ? `, latest dated ${day(x.date)}` : ""}. ` : x.date ? `Latest report dated ${day(x.date)}. ` : "";
    const tiles = [
      tile(usd(x.value), "held by US mutual funds and ETFs"),
      tile(has(x.funds) ? x.funds.toLocaleString("en-US") : "–", "funds and ETFs hold shares"),
      tile(has(x.top5) ? pct(x.top5, 1) : "–", "of fund-held value is in the 5 largest"),
      tile(has(x.top10) ? pct(x.top10, 1) : "–", "of fund-held value is in the 10 largest"),
      tile(totalShares(x.shares), "shares reported by these funds"),
      has(x.pct) && tile(pct(x.pct, 1), "of shares outstanding, estimated")
    ].filter(Boolean);
    const shown = rows(x);
    return [
      h("h2", {}, headline(x)),
      h("div", {class: "tiles"}, ...tiles),
      h("p", {class: "muted small"}, when + "Quarterly reports lag a few months; values are as reported at each fund's report date, not today's price."),
      h("p", {class: "muted small"}, "Largest holders by reported value; shares show only where a fund reported a share count."),
      table([h("span", {class: "l"}, "Fund or ETF"), "Value", "Share of fund-held value", "Shares"], shown.map(r => [h("td", {class: "w"}, r[0]), r[1], r[2], r[3]])),
      how("US mutual funds and ETFs file their holdings quarterly, so these reports lag a few months and the values are as reported at each fund's report date, not today's price. Other owners, such as hedge funds, aren't covered. A dash for shares means that fund did not report a share count; the total shows a dash unless every fund did.",
        "Share of shares outstanding compares the shares the funds reported with the company's latest basic share count. It is left out for ADRs, Canadian shares, preferreds and companies with more than one common share class, where the two counts may not describe the same shares.")
    ];
  }
  return { section, headline, rows };
})();
