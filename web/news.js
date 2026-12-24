// The News screen on a company's Research page: recent headlines stored in the company's JSON (scripts/build_news.py).
// Each row is [published UTC ISO, title, publisher, link]. Links are checked again here and only http(s) opens.
"use strict";
const NEWS = (() => {
  const LIMIT = 20, DAY = 864e5;
  const link_ok = u => typeof u === "string" && /^https?:\/\/[^\s]+$/i.test(u.trim());

  function clean(rows) {
    if (!Array.isArray(rows)) return [];
    const out = [], seen = new Set();
    for (const r of rows) {
      if (!Array.isArray(r) || r.length < 4) continue;
      const [when, title, publisher, link] = r;
      if (typeof when !== "string" || !/^\d{4}-\d{2}-\d{2}/.test(when) || !Number.isFinite(Date.parse(when))) continue;
      const t = typeof title === "string" ? title.trim() : "", p = typeof publisher === "string" ? publisher.trim() : "", l = typeof link === "string" ? link.trim() : "";
      if (!t || !link_ok(l)) continue;
      const k = t.toLowerCase() + "|" + l;
      if (seen.has(k)) continue;
      seen.add(k);
      out.push({when, ms: Date.parse(when), title: t, publisher: p, link: l});
    }
    return out.sort((a, b) => b.ms - a.ms).slice(0, LIMIT);
  }

  function stamp(iso) {
    const d = iso.slice(0, 10), t = iso.slice(11, 16);
    return day(d) + (t ? ", " + t + " UTC" : "");
  }

  function section(c, ix) {
    const head = h("h2", {}, "Recent news");
    const raw = ix && typeof ix.news === "string" ? ix.news : "";
    const asof = /^\d{4}-\d{2}-\d{2}/.test(raw) ? raw : "";
    const items = clean(c && c.news);
    const meta = asof ? Date.now() - Date.parse(asof) > 7 * DAY
      ? h("p", {class: "note"}, `News was last updated ${day(asof.slice(0, 10))}. Times are UTC.`)
      : h("p", {class: "small muted"}, `Updated ${day(asof.slice(0, 10))}. Times are UTC.`) : null;
    if (!items.length) return [head, meta, h("p", {class: "muted"}, "No recent news on file.")].filter(Boolean);
    const rows = items.map(x => [
      h("td", {class: "small muted"}, h("time", {datetime: x.when}, stamp(x.when))),
      h("td", {class: "small muted"}, x.publisher || "–"),
      h("td", {class: "l w"}, h("a", {href: x.link, target: "_blank", rel: "noreferrer"}, x.title))]);
    return [head, meta, h("div", {class: "news"}, table(["Published", "Publisher", h("span", {class: "l"}, "Headline")], rows))].filter(Boolean);
  }

  return {clean, section, link_ok};
})();
