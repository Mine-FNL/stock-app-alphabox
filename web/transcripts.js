// The Transcripts screen on a company's Research page: links to recent earnings-call transcripts stored in the company's JSON
// (scripts/build_transcripts.py). Each row is [date, title, link]. Links are checked again here and only http(s) opens.
"use strict";
const TRANSCRIPTS = (() => {
  const LIMIT = 8, PUBLISHER = "Motley Fool";
  const link_ok = u => typeof u === "string" && /^https?:\/\/[^\s]+$/i.test(u.trim());
  const date_ok = d => typeof d === "string" && /^\d{4}-\d{2}-\d{2}$/.test(d.trim()) && Number.isFinite(Date.parse(d.trim() + "T00:00:00Z"));

  function clean(rows) {
    if (!Array.isArray(rows)) return [];
    const out = [], seen = new Set();
    for (const r of rows) {
      if (!Array.isArray(r) || r.length < 3) continue;
      const [date, title, link] = r;
      if (!date_ok(date)) continue;
      const d = date.trim(), t = typeof title === "string" ? title.trim() : "", l = typeof link === "string" ? link.trim() : "";
      if (!t || !link_ok(l)) continue;
      const k = l.toLowerCase();
      if (seen.has(k)) continue;
      seen.add(k);
      out.push({date: d, ms: Date.parse(d + "T00:00:00Z"), title: t, link: l});
    }
    return out.sort((a, b) => b.ms - a.ms || a.title.localeCompare(b.title)).slice(0, LIMIT);
  }

  function section(c) {
    const head = h("h2", {}, "Recent earnings-call transcripts");
    const items = clean(c && c.tr);
    if (!items.length) return [head, h("p", {class: "muted"}, "No earnings-call transcripts on file.")];
    const rows = items.map(x => [
      h("td", {class: "small muted"}, h("time", {datetime: x.date}, day(x.date))),
      h("td", {class: "small muted"}, PUBLISHER),
      h("td", {class: "l w"}, h("a", {href: x.link, target: "_blank", rel: "noreferrer"}, x.title))]);
    return [head, h("p", {class: "small muted"}, "Opens the transcript on the publisher's page."),
      h("div", {class: "news trns"}, table(["Date", "Publisher", h("span", {class: "l"}, "Transcript")], rows))];
  }

  return {clean, section, link_ok, date_ok, PUBLISHER};
})();
