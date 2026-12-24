// The Fund holders screen: US mutual funds and ETFs that reported holding the company's shares, and the largest of them
// (scripts/build_holders.py). Needs ui.js. HOLDERS.section(company) returns the screen's elements.
"use strict";
const HOLDERS = (() => {
  const top = x => (x && x.top) || [];
  const headline = x => `Fund holders: ${x.funds.toLocaleString("en-US")} fund${x.funds === 1 ? "" : "s"} hold ${usd(x.value)}`;
  const rows = x => top(x).map(([name, value, shares]) => [name, usd(value), has(shares) ? num(shares, 0) : "–"]);
  function section(C) {
    if (!("own" in C)) return [h("h2", {}, "Fund holders"), h("p", {class: "muted"}, "Fund holdings aren't built yet.")];
    const x = C.own;
    if (!x) return [h("h2", {}, "Fund holders"), h("p", {class: "muted"}, "No fund holdings on file.")];
    return [
      h("h2", {}, headline(x)),
      h("div", {class: "tiles"}, tile(usd(x.value), "held by US mutual funds and ETFs"), tile(x.funds.toLocaleString("en-US"), "funds and ETFs hold shares"),
        tile(x.q || "–", "reported in quarter"), tile(x.date ? day(x.date) : "–", "latest report date")),
      h("p", {class: "muted small"}, "US mutual funds and ETFs report their holdings to the SEC each quarter on Form N-PORT, so this runs a few months behind; other owners, such as hedge funds, aren't covered. Shares show only where a fund reported them as a share count."),
      table([h("span", {class: "l"}, "Fund or ETF"), "Value", "Shares"], rows(x).map(r => [h("td", {class: "w"}, r[0]), r[1], r[2]])),
      h("p", {class: "muted small"}, "The largest holders by reported value.")
    ];
  }
  return { section, headline, rows };
})();
