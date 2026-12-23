// Reads an Excel workbook (.xlsx) in the browser, so a portfolio file never leaves it. Cell values only: no styles, no formulas re-worked.
"use strict";
const XLSX_READ = (() => {
  const LIMIT = 4e7, text = b => new TextDecoder().decode(b), plain = t => t.replace(/&(?:#x([\da-f]+)|#(\d+)|(amp|lt|gt|quot|apos));/gi, (_, x, n, w) => w ? {amp: "&", lt: "<", gt: ">", quot: '"', apos: "'"}[w.toLowerCase()] : String.fromCodePoint(x ? parseInt(x, 16) : +n));
  async function inflate(b) { const r = new Blob([b]).stream().pipeThrough(new DecompressionStream("deflate-raw")).getReader(), out = []; let n = 0; for (;;) { const {done, value} = await r.read(); if (done) break; n += value.length; if (n > LIMIT) throw new Error("too large"); out.push(value); } const all = new Uint8Array(n); let at = 0; for (const x of out) { all.set(x, at); at += x.length; } return all; }
  function unzip(buf) {
    const v = new DataView(buf), u = new Uint8Array(buf), files = new Map(); let e = buf.byteLength - 22; while (e >= 0 && v.getUint32(e, true) !== 0x06054b50) e--; if (e < 0) throw new Error("not a workbook");
    let p = v.getUint32(e + 16, true); for (let i = v.getUint16(e + 10, true); i > 0; i--) { if (v.getUint32(p, true) !== 0x02014b50) throw new Error("damaged"); const n = v.getUint16(p + 28, true); files.set(text(u.subarray(p + 46, p + 46 + n)), {how: v.getUint16(p + 10, true), size: v.getUint32(p + 20, true), at: v.getUint32(p + 42, true)}); p += 46 + n + v.getUint16(p + 30, true) + v.getUint16(p + 32, true); }
    return async name => { const f = files.get(name); if (!f) return null; const from = f.at + 30 + v.getUint16(f.at + 26, true) + v.getUint16(f.at + 28, true), b = u.subarray(from, from + f.size); return text(f.how === 0 ? b : await inflate(b)); };
  }
  const attr = (t, k) => { const m = t.match(new RegExp(`(?:^|\\s)${k}="([^"]*)"`)); return m ? plain(m[1]) : null; };
  const words = x => plain([...x.replace(/<(?:\w+:)?rPh\b[\s\S]*?<\/(?:\w+:)?rPh>/g, "").matchAll(/<(?:\w+:)?t(?:\s[^>]*)?>([\s\S]*?)<\/(?:\w+:)?t>/g)].map(m => m[1]).join(""));
  const column = ref => { let n = 0; for (const c of ref.replace(/\d+/g, "")) n = n * 26 + c.charCodeAt(0) - 64; return n - 1; };
  // every visible sheet, in order: [{name, rows}], each row a list of strings
  async function read(buf) {
    const get = unzip(buf), book = await get("xl/workbook.xml"), rels = await get("xl/_rels/workbook.xml.rels"); if (!book || !rels) throw new Error("not a workbook");
    const path = Object.fromEntries([...rels.matchAll(/<(?:\w+:)?Relationship\b([^>]*)>/g)].map(m => [attr(m[1], "Id"), attr(m[1], "Target")])), shared = [...((await get("xl/sharedStrings.xml")) || "").matchAll(/<(?:\w+:)?si\b[^>]*?(?:\/>|>([\s\S]*?)<\/(?:\w+:)?si>)/g)].map(m => words(m[1] || "")), out = [];
    for (const m of book.matchAll(/<(?:\w+:)?sheet\b([^>]*)>/g)) { if (/hidden/i.test(attr(m[1], "state") || "")) continue; const to = path[attr(m[1], "r:id")]; if (!to) continue; const xml = await get(to.startsWith("/") ? to.slice(1) : "xl/" + to.replace(/^\.\//, "")); if (!xml) continue;
      const rows = []; for (const r of xml.matchAll(/<(?:\w+:)?row\b[^>]*?(?:\/>|>([\s\S]*?)<\/(?:\w+:)?row>)/g)) { const row = []; for (const c of (r[1] || "").matchAll(/<(?:\w+:)?c\b([^>]*?)(?:\/>|>([\s\S]*?)<\/(?:\w+:)?c>)/g)) { const ref = attr(c[1], "r"), k = ref ? column(ref) : row.length, kind = attr(c[1], "t"), val = ((c[2] || "").match(/<(?:\w+:)?v(?:\s[^>]*)?>([\s\S]*?)<\/(?:\w+:)?v>/) || [])[1]; if (k > 500) continue; row[k] = kind === "s" ? shared[+val] ?? "" : kind === "inlineStr" ? words(c[2] || "") : kind === "e" || val == null ? "" : plain(val); } rows.push(Array.from(row, x => x ?? "")); }
      out.push({name: attr(m[1], "name"), rows}); }
    return out;
  }
  const csv = rows => rows.map(r => r.map(v => { v = String(v).replace(/[\r\n]+/g, " ").replace(/"/g, "'"); return v.includes(",") ? `"${v}"` : v; }).join(",")).join("\n");
  return {read, csv};
})();
if (typeof module !== "undefined") module.exports = XLSX_READ;
