#!/bin/zsh
# Put the whole app, pages and both data sets, on Cloudflare Pages as one deployment: https://<cloudflare_project>.pages.dev/
#   scripts/deploy_cloudflare.sh
# Pages from git HEAD (commit first), data from data/derived/. Cloudflare uploads only files that changed and switches the site
# to the new deployment in one step. Free tier limits: 20,000 files and 25 MiB a file; this checks both before uploading.
# Sign in once with `npx wrangler login` (or set CLOUDFLARE_API_TOKEN and CLOUDFLARE_ACCOUNT_ID). The project is made on first deploy.
set -euo pipefail
ROOT="${0:A:h:h}"
PY="$ROOT/.venv/bin/python"; [[ -x $PY ]] || PY=python3
PROJECT=$("$PY" "$ROOT/scripts/setting.py" cloudflare_project)
DATA=$("$PY" -c "import sys; sys.path.insert(0, '$ROOT'); import stockapp; print(stockapp.DERIVED)")
for s in stock-lookup risk-page; do [[ -s "$DATA/$s/site/index.json" ]] || { echo "nothing built in $DATA/$s/site: make data"; exit 1; }; done
STAGE=$(mktemp -d); trap 'rm -rf "$STAGE"' EXIT
for f in $(git -C "$ROOT" ls-files web); do git -C "$ROOT" show "HEAD:$f" > "$STAGE/${f:t}"; done
[[ -s "$STAGE/index.html" ]] || { echo "no web/index.html at HEAD: commit the pages first"; exit 1; }
cp -R "$DATA/stock-lookup/site" "$STAGE/stock-data"
cp -R "$DATA/risk-page/site" "$STAGE/risk-data"
N=$(find "$STAGE" -type f | wc -l | tr -d ' ')
(( N > 8000 )) || { echo "only $N files: a partial build is never deployed"; exit 1; }
(( N <= 20000 )) || { echo "$N files: over Cloudflare Pages' 20,000"; exit 1; }
BIG=$(find "$STAGE" -type f -size +25M | head -1); [[ -z $BIG ]] || { echo "$BIG is over 25 MiB"; exit 1; }
npx --yes wrangler@4 pages project list 2>/dev/null | grep -q "\b$PROJECT\b" || npx --yes wrangler@4 pages project create "$PROJECT" --production-branch main
npx --yes wrangler@4 pages deploy "$STAGE" --project-name "$PROJECT" --branch main --commit-dirty=true
echo "$N files: https://$PROJECT.pages.dev/"
