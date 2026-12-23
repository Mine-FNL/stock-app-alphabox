#!/bin/zsh
# Put the whole app, pages and both data sets, on Cloudflare as one deployment: a Worker that serves static files, with one small
# script (cloudflare/worker.js) that asks for a password on the Data page and its status.json (the secret DATA_PASSWORD) and answers
# the JSON API at /api/ (cloudflare/api.js),
# at https://<cloudflare_project>.<your subdomain>.workers.dev/. Cloudflare now runs new Pages sites this way (wrangler 4.17x).
#   scripts/deploy_cloudflare.sh             the website
#   scripts/deploy_cloudflare.sh --staging   the same, as the Worker <cloudflare_project>-staging, to try pages before they go live:
#                                            every page there asks for the Data password, search engines are told to skip it,
#                                            and the list of what the live site serves (live_data.py record) is left alone
# Pages from git HEAD (commit first), data from data/derived/. Cloudflare uploads only files that changed and switches the site
# to the new version in one step. Free plan limits: 20,000 files and 25 MiB a file; this checks both before uploading.
# Sign in once with `npx wrangler login` (or set CLOUDFLARE_API_TOKEN and CLOUDFLARE_ACCOUNT_ID). The Worker is made on first deploy.
set -euo pipefail
ROOT="${0:A:h:h}"
PY="$ROOT/.venv/bin/python"; [[ -x $PY ]] || PY=python3
PROJECT=$("$PY" "$ROOT/scripts/setting.py" cloudflare_project)
STAGING=0; [[ ${1:-} == --staging ]] && { STAGING=1; PROJECT="$PROJECT-staging"; }
[[ -z ${1:-} || $STAGING == 1 ]] || { echo "usage: scripts/deploy_cloudflare.sh [--staging]"; exit 1; }
DATA=$("$PY" -c "import sys; sys.path.insert(0, '$ROOT'); import stockapp; print(stockapp.DERIVED)")
for s in stock-lookup risk-page; do [[ -s "$DATA/$s/site/index.json" ]] || { echo "nothing built in $DATA/$s/site: make data"; exit 1; }; done
STAGE=$(mktemp -d); trap 'rm -rf "$STAGE"' EXIT
mkdir "$STAGE/site"
for f in $(git -C "$ROOT" ls-files web); do git -C "$ROOT" show "HEAD:$f" > "$STAGE/site/${f:t}"; done
[[ -s "$STAGE/site/index.html" ]] || { echo "no web/index.html at HEAD: commit the pages first"; exit 1; }
cp -R "$DATA/stock-lookup/site" "$STAGE/site/stock-data"
cp -R "$DATA/risk-page/site" "$STAGE/site/risk-data"
[[ -s "$DATA/status/status.json" ]] && cp "$DATA/status/status.json" "$STAGE/site/"     # the Data page
N=$(find "$STAGE/site" -type f | wc -l | tr -d ' ')
(( N > 8000 )) || { echo "only $N files: a partial build is never deployed"; exit 1; }
(( N <= 20000 )) || { echo "$N files: over the free plan's 20,000"; exit 1; }
(( N <= 18000 )) || echo "warning: $N files, near the free plan's 20,000: bundle per-company files (CLAUDE.md, Data)" >&2
BIG=$(find "$STAGE/site" -type f -size +25M | head -1); [[ -z $BIG ]] || { echo "$BIG is over 25 MiB"; exit 1; }
# the Worker: cloudflare/*.js, plus the page modules the API shares (wrangler bundles them), all from HEAD, in their repo layout
mkdir -p "$STAGE/cloudflare" "$STAGE/web"
for f in $(git -C "$ROOT" ls-files cloudflare | grep '\.js$') web/risk-math.js web/risk-run.js web/brokers.js; do git -C "$ROOT" show "HEAD:$f" > "$STAGE/$f"; done
# only the private paths and the API run the script first; everything else is served straight from the files. On staging the
# script sees every request, since every page there is private.
FIRST='["/data", "/data/", "/data.html", "/status.json", "/api", "/api/*"]'; VARS='{}'
(( STAGING )) && { FIRST=true; VARS='{"STAGING": "1"}'; }
cat > "$STAGE/wrangler.json" <<EOF
{"name": "$PROJECT", "main": "cloudflare/worker.js", "compatibility_date": "2026-12-01", "vars": $VARS,
 "assets": {"directory": "site", "binding": "ASSETS", "run_worker_first": $FIRST}}
EOF
cd "$STAGE"
WRANGLER_HIDE_BANNER=true npx --yes wrangler@4 deploy --message "$(git -C "$ROOT" log -1 --format='%h %s')"
echo "$N files deployed to $PROJECT"
(( STAGING )) && exit 0                     # staging never changes what a push to main takes as the live data
# what the site now serves, for the deploy a push starts (.github/workflows/deploy.yml)
"$PY" "$ROOT/scripts/live_data.py" record "$STAGE/site" || echo "warning: the list of data files was not stored; the next push may fail to deploy until a deploy stores it" >&2
