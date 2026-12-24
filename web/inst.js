// The Institutions screen: who among large managers reports holding the company's shares, from quarterly filings
// (scripts/build_13f.py). Needs ui.js. INST.section(company) returns the screen's elements.
"use strict";
const INST = (() => {
  const share = (value, total) => has(value) && total > 0 ? value / total : null;
  const concentration = (top, total) => {
    if (!Array.isArray(top) || !(total > 0)) return null;
    const vals = top.slice(0, 10).map(r => r[1]).filter(has);
    return vals.length ? vals.reduce((a, b) => a + b, 0) / total : null;
  };
  const change = (shares, prev, hasPrev) => !hasPrev ? null : prev == null ? "new" : has(shares) && has(prev) && prev > 0 ? shares / prev - 1 : null;
  const changeText = (shares, prev, hasPrev) => { const c = change(shares, prev, hasPrev); return c === null ? "–" : c === "new" ? "New" : sgn(c, 0); };
  function section(C) {
    if (!("inst" in C)) return [h("h2", {}, "Institutions"), h("p", {class: "muted"}, "No institutional holdings data is on file yet.")];
    const I = C.inst;
    if (!I) return [h("h2", {}, "Institutions"), h("p", {class: "muted"}, "No quarterly institutional holdings reports are on file for this company.")];
    const top = Array.isArray(I.top) ? I.top : [], conc = concentration(top, I.value), hasPrev = !!I.prev;
    const title = `Institutions: ${usd(I.value)} reported held by ${I.filers.toLocaleString("en-US")} manager${I.filers === 1 ? "" : "s"} as of ${day(I.date)}`;
    const rows = top.map(([name, value, shares, prev]) => {
      const part = share(value, I.value), c = change(shares, prev, hasPrev);
      return [h("td", {class: "w l"}, name), usd(value), num(shares, 0), pct(part, part != null && part < .01 ? 2 : 1),
        ...(hasPrev ? [h("td", {class: c === "new" ? "up" : tone(c)}, changeText(shares, prev, hasPrev))] : [])];
    });
    return [
      h("h2", {}, title),
      h("div", {class: "tiles"},
        tile(usd(I.value), "reported value of shares held"),
        tile(I.filers.toLocaleString("en-US"), "managers reported holding shares"),
        tile(day(I.date), "latest report date"),
        tile(pct(conc, 1), "of reported value in the 10 largest holders")),
      table(["Holder", "Value", "Shares", "Of reported", ...(hasPrev ? ["Shares vs prior quarter"] : [])], rows),
      how("Managers running over $100 million in US-listed shares report long positions quarterly on Form 13F, up to 45 days after the quarter ends. Options, bonds and other share classes are left out, some owners do not have to report, and shared discretion can count the same shares more than once." + (hasPrev ? ` Changes compare reported shares with ${day(I.prev)}.` : ""))
    ];
  }
  return {section, share, concentration, change, changeText};
})();
