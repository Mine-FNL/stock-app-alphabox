// Copy the built terminal into ../web as flat files (the site's deploy script flattens web/ by basename).
// Removes the files this script published last time first, so stale hashed assets do not pile up.
import fs from "node:fs";
import path from "node:path";

const root = path.resolve(import.meta.dirname, "..");
const dist = path.join(root, "dist/public");
const web = path.resolve(root, "../web");
const manifestPath = path.join(root, ".published-files.json");

function walk(dir) {
  const out = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) out.push(...walk(full));
    else if (entry.isFile()) out.push(full);
  }
  return out;
}

let previous = [];
try { previous = JSON.parse(fs.readFileSync(manifestPath, "utf8")); } catch { previous = []; }
const previousSet = new Set(previous);
for (const name of previous) {
  try { fs.unlinkSync(path.join(web, name)); } catch { /* already gone */ }
}

const files = walk(dist).map((file) => ({ file, name: path.basename(file) }));
const names = new Set();
for (const { file, name } of files) {
  if (names.has(name)) throw new Error(`two built files share the name ${name}`);
  names.add(name);
  const target = path.join(web, name);
  if (fs.existsSync(target) && !previousSet.has(name)) throw new Error(`refusing to overwrite existing site file web/${name}`);
  fs.copyFileSync(file, target);
}
fs.writeFileSync(manifestPath, JSON.stringify(Array.from(names).sort(), null, 2));
console.log(`published ${files.length} files to ../web`);
