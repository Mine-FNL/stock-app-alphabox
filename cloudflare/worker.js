// The site's only code: everything is a static file, but the Data page and the numbers behind it ask for a password first.
// The password is the Worker secret DATA_PASSWORD (npx wrangler secret put DATA_PASSWORD --name stock-app), never in git; any
// user name works. With no secret set, the private paths stay shut. scripts/deploy_cloudflare.sh sends only these paths here
// (run_worker_first); every other request is served straight from the files. /api/ is the JSON API (cloudflare/api.js).
// After the password is right once, a signed cookie remembers it for 30 days. The cookie is keyed with the password itself, so
// changing DATA_PASSWORD signs everyone out.
// Staging (the Worker <name>-staging, scripts/deploy_cloudflare.sh --staging, which sets STAGING and sends every request here):
// every path asks for the same password, with its own DATA_PASSWORD secret, and search engines are told not to index it.
import {api} from "./api.js";

const PRIVATE = /^\/(data(\.html)?\/?|status\.json)$/, API = /^\/api(\/|$)/;
const COOKIE = "data_auth", DAYS = 30;

const enc = new TextEncoder();
async function sign(secret, text) {
  const key = await crypto.subtle.importKey("raw", enc.encode(secret), {name: "HMAC", hash: "SHA-256"}, false, ["sign"]);
  const mac = new Uint8Array(await crypto.subtle.sign("HMAC", key, enc.encode(text)));
  return btoa(String.fromCharCode(...mac)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}
const same = (a, b) => { if (a.length !== b.length) return false; let d = 0; for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i); return d === 0; };
async function cookieOk(request, secret) {
  const m = (request.headers.get("Cookie") || "").match(new RegExp(`(?:^|;\\s*)${COOKIE}=(\\d+)\\.([\\w-]+)`));
  if (!m || +m[1] < Date.now() / 1000) return false;
  return same(m[2], await sign(secret, "data:" + m[1]));
}
function passwordOk(request, secret) {
  const [scheme, encoded] = (request.headers.get("Authorization") || "").split(" ");
  let password = null;
  try { password = scheme === "Basic" ? atob(encoded).split(":").slice(1).join(":") : null; } catch { /* not base64 */ }
  return password !== null && same(password, secret);
}

export default {
  async fetch(request, env) {
    const path = new URL(request.url).pathname, staging = !!env.STAGING;
    if (!staging && API.test(path)) return api(request, env);
    if (!staging && !PRIVATE.test(path)) return env.ASSETS.fetch(request);
    const secret = env.DATA_PASSWORD;
    const remembered = !!secret && await cookieOk(request, secret);
    if (!remembered && !(secret && passwordOk(request, secret)))
      return new Response("This page is private.", {status: 401, headers: {"WWW-Authenticate": `Basic realm="${staging ? "Stock app staging" : "Stock app data"}", charset="UTF-8"`,
                                                                            "Cache-Control": "no-store", "Content-Type": "text/plain", ...(staging && {"X-Robots-Tag": "noindex"})}});
    const page = staging && API.test(path) ? await api(request, env) : await env.ASSETS.fetch(request);
    const out = new Response(page.body, page);
    out.headers.set("Cache-Control", "private, no-cache");
    if (staging) out.headers.set("X-Robots-Tag", "noindex");
    if (!remembered) {
      const exp = Math.floor(Date.now() / 1000) + DAYS * 86400;
      out.headers.append("Set-Cookie", `${COOKIE}=${exp}.${await sign(secret, "data:" + exp)}; Max-Age=${DAYS * 86400}; Path=/; Secure; HttpOnly; SameSite=Strict`);
    }
    return out;
  },
};
