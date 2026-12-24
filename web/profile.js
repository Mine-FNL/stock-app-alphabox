// The Profile screen on a company's Research page: the company's own description, size and contact details, executives and
// directors with reported pay, and governance risk scores. Data is "prof" in stock-data/<ticker>.json (scripts/build_profile.py).
// Needs ui.js. Pay is in the company's reporting currency; a missing field shows as a dash, never as zero.
"use strict";
const PROFILE = (() => {
  const money = (v, ccy) => !has(v) ? "–" : !ccy || ccy === "USD" ? usd(v) : big(v) + " " + ccy;
  const employees = v => has(v) ? Math.round(v).toLocaleString("en-US") : "–";
  const age = v => has(v) ? String(Math.round(v)) : "–";
  const link = u => /^https?:\/\//i.test(u || "")
    ? h("a", {href: u, rel: "noreferrer", target: "_blank"}, u.replace(/^https?:\/\/(www\.)?/i, "").replace(/\/$/, ""))
    : (u || "–");

  function section(c) {
    if (!c.prof) return [h("h2", {}, "Profile"), h("p", {class: "muted"}, "No company profile on file.")];
    const P = c.prof;
    const note = `As of ${P.asof ? day(P.asof) : "–"}. Description from the company; pay as reported in the latest proxy or filing`
      + (P.currency && P.currency !== "USD" ? `, in ${P.currency}.` : ".");
    const details = [
      ["Employees", employees(P.employees)],
      ["Headquarters", P.address || "–"],
      ["Website", link(P.website)],
      P.phone && ["Phone", P.phone],
    ].filter(Boolean);
    const out = [h("h2", {}, "Profile"), h("p", {class: "muted small"}, note)];
    if (P.desc) out.push(h("p", {class: "profile-desc"}, P.desc));
    out.push(box("Company details", null, table(["", ""], details.map(([k, v]) => [h("td", {}, k), h("td", {class: "w l"}, v)]))));
    const O = P.officers || [];
    out.push(h("h2", {}, "Executives and directors"));
    if (!O.length) out.push(h("p", {class: "muted"}, "No executives or directors on file."));
    else out.push(table(["Name", h("span", {class: "l"}, "Title"), "Age", "Pay"],
      O.map(([name, title, a, pay]) => [h("td", {class: "l"}, name || "–"), h("td", {class: "w l"}, title || "–"), age(a), money(pay, P.currency)])));
    const R = P.risks || {};
    const tiles = [["Overall", R.overall], ["Audit", R.audit], ["Board", R.board], ["Compensation", R.compensation], ["Shareholder rights", R.shareholder_rights]]
      .filter(([, v]) => has(v));
    if (tiles.length) out.push(h("h2", {}, "Board and governance risk"),
      h("p", {class: "muted small"}, "Score from 1 to 10; lower is better."),
      h("div", {class: "tiles"}, tiles.map(([label, v]) => tile(num(v, 0), label.toLowerCase()))));
    return out;
  }
  return {section, money, employees, age};
})();
if (typeof module !== "undefined") module.exports = PROFILE;
