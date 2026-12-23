#!/bin/zsh
# Make the old server address, https://<server's site>/<base>/..., send each visitor to the same page on the Cloudflare site
# (cloudflare_url in settings.toml). A 302, not a 301: browsers keep a 301 forever, and the Cloudflare address may still change.
#   REDIRECT_SERVER=user@host scripts/redirect.sh      (the trading server; its address is kept out of git)
# Writes only /etc/caddy/apps/stocks.caddy on the server; Caddy checks the config before reloading, and the old file comes back
# if it refuses. The server's Caddyfile must import /etc/caddy/apps/*.caddy (the trading server's does).
set -euo pipefail
ROOT="${0:A:h:h}"
PY="$ROOT/.venv/bin/python"; [[ -x $PY ]] || PY=python3
SERVER=${REDIRECT_SERVER:-}
[[ -n $SERVER ]] || { echo "set REDIRECT_SERVER to the trading server's ssh address (user@host)"; exit 1; }
BASE=$("$PY" "$ROOT/scripts/setting.py" base)
TO=$("$PY" "$ROOT/scripts/setting.py" cloudflare_url); TO=${TO%/}
[[ $TO == https://* && $BASE == /?* ]] || { echo "settings.toml needs base like /stocks and an https cloudflare_url"; exit 1; }
ssh "$SERVER" "mkdir -p /run/lock; flock -w 300 /run/lock/review-site-deploy.lock bash -s" <<SH
set -euo pipefail
SNIPPET=/etc/caddy/apps/stocks.caddy
grep -q "import /etc/caddy/apps/" /etc/caddy/Caddyfile || { echo "the Caddyfile doesn't import /etc/caddy/apps/*.caddy"; exit 1; }
BACKUP=\$(mktemp); [[ -e \$SNIPPET ]] && cp -p \$SNIPPET \$BACKUP
cat > \$SNIPPET <<'CADDY'
	# the stock app moved to Cloudflare (repo aurtistictrader/stock-app): every old address goes to the same page there
	redir $BASE $TO/ 302
	handle_path $BASE/* {
		redir * $TO{uri} 302
	}
CADDY
chmod 640 \$SNIPPET && chown root:caddy \$SNIPPET
if ! caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null 2>&1; then
  if [[ -s \$BACKUP ]]; then cp -p \$BACKUP \$SNIPPET; fi
  echo "Caddy refused the redirect: put the old routes back"; exit 1
fi
systemctl reload caddy
echo "$BASE/ now redirects to $TO/"
SH
