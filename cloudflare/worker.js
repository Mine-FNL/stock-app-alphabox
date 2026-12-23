// The site's only code: everything is a static file, but the Data page and the numbers behind it ask for a password first.
// The password is the Worker secret DATA_PASSWORD (npx wrangler secret put DATA_PASSWORD --name stock-app), never in git; any
// user name works. With no secret set, the private paths stay shut. scripts/deploy_cloudflare.sh sends only these paths here
// (run_worker_first); every other request is served straight from the files.
const PRIVATE = /^\/(data(\.html)?\/?|status\.json)$/;

export default {
  async fetch(request, env) {
    if (PRIVATE.test(new URL(request.url).pathname)) {
      const [scheme, encoded] = (request.headers.get("Authorization") || "").split(" ");
      let password = null;
      try { password = scheme === "Basic" ? atob(encoded).split(":").slice(1).join(":") : null; } catch { /* not base64 */ }
      if (!env.DATA_PASSWORD || password !== env.DATA_PASSWORD)
        return new Response("This page is private.", {status: 401, headers: {"WWW-Authenticate": 'Basic realm="Stock app data", charset="UTF-8"',
                                                                              "Cache-Control": "no-store", "Content-Type": "text/plain"}});
      const page = await env.ASSETS.fetch(request);
      const out = new Response(page.body, page);
      out.headers.set("Cache-Control", "private, no-cache");
      return out;
    }
    return env.ASSETS.fetch(request);
  },
};
