#!/bin/bash
# Serve the app at https://<host><base>/ with Caddy. Run as root on the server by scripts/deploy.sh; idempotent.
#   setup.sh <dir of pages> <host> <base>
#
# Works on either kind of server:
#   - a fresh Ubuntu/Debian box: installs Caddy if missing and writes a Caddyfile for <host> (Caddy gets the HTTPS certificate itself;
#     ports 80 and 443 must be open)
#   - a server whose Caddyfile already imports /etc/caddy/apps/*.caddy, or the trading review site's (imports review-site.caddy):
#     only adds this app's routes there and leaves every other site alone
#
# PASSWORD=off serves it to anyone with the address. With PASSWORD=on, the first run makes a password, writes it to
# /root/stocks-app-password.txt (chmod 600) to read once and delete, and keeps only its bcrypt hash in /etc/caddy/stocks-app.hash.
# The sign-in name is "owner". To choose another: echo 'new password' | caddy hash-password > that file, then deploy again.
set -euo pipefail
PASSWORD=${PASSWORD:-off}
DIR=${1:?give the dir of pages}
HOST=${2:?give the host}
BASE=${3:-/stocks}
HASH_FILE=/etc/caddy/stocks-app.hash
SNIPPET=/etc/caddy/apps/stocks.caddy

if ! command -v caddy >/dev/null; then
  apt-get update -q && apt-get install -yq debian-keyring debian-archive-keyring apt-transport-https curl gnupg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' > /etc/apt/sources.list.d/caddy-stable.list
  apt-get update -q && apt-get install -yq caddy
fi
install -d -m 755 /etc/caddy/apps /var/lib/stock-data /var/lib/risk-data

AUTH=""
if [[ $PASSWORD == on ]]; then
  if [[ ! -s $HASH_FILE ]]; then
    PW=$(python3 -c "import secrets; print(secrets.token_urlsafe(15))")
    (umask 077; echo "$PW" > /root/stocks-app-password.txt)
    (umask 077; echo "$PW" | caddy hash-password > "$HASH_FILE")
    echo "Made the password: /root/stocks-app-password.txt on the server"
  fi
  HASH=$(cat "$HASH_FILE")
  [[ $HASH == \$2?\$* ]] || { echo "$HASH_FILE holds no bcrypt hash: nothing changed"; exit 1; }
  AUTH="basicauth {
			owner $HASH
		}"
fi

BACKUP=$(mktemp -d); trap 'rm -rf "$BACKUP"' EXIT
[[ -e /etc/caddy/Caddyfile ]] && cp -p /etc/caddy/Caddyfile "$BACKUP/Caddyfile"
[[ -e $SNIPPET ]] && cp -p "$SNIPPET" "$BACKUP/snippet"
cat > "$SNIPPET" <<CADDY
	redir $BASE $BASE/
	handle_path $BASE/* {
		$AUTH
		header Cache-Control "private, no-cache"
		encode gzip
		handle_path /stock-data/* {
			root * /var/lib/stock-data
			file_server
		}
		handle_path /risk-data/* {
			root * /var/lib/risk-data
			file_server
		}
		handle {
			root * /var/lib/stocks-app
			file_server
		}
	}
CADDY
chmod 640 "$SNIPPET" && chown root:caddy "$SNIPPET"

if grep -q "import /etc/caddy/apps/" /etc/caddy/Caddyfile 2>/dev/null; then
  :                                                     # routes already imported
elif grep -q "^\timport /etc/caddy/review-site.caddy$" /etc/caddy/Caddyfile 2>/dev/null; then
  sed -i 's#^\timport /etc/caddy/review-site.caddy$#&\n\timport /etc/caddy/apps/*.caddy#' /etc/caddy/Caddyfile
elif ! grep -q "^[^#[:space:]].*{$" /etc/caddy/Caddyfile 2>/dev/null || grep -q "^:80 {$" /etc/caddy/Caddyfile; then
  printf '%s {\n\timport /etc/caddy/apps/*.caddy\n}\n' "$HOST" > /etc/caddy/Caddyfile     # fresh box: Caddy's own sample, or none
else
  echo "/etc/caddy/Caddyfile already serves another site: add 'import /etc/caddy/apps/*.caddy' inside the block for $HOST, then deploy again"
  exit 1
fi
if ! caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null 2>"$BACKUP/why"; then
  cat "$BACKUP/why"
  if [[ -e $BACKUP/Caddyfile ]]; then cp -p "$BACKUP/Caddyfile" /etc/caddy/Caddyfile; fi
  if [[ -e $BACKUP/snippet ]]; then cp -p "$BACKUP/snippet" "$SNIPPET"; else rm -f "$SNIPPET"; fi
  echo "Caddy refused the new routes: put the old ones back"; exit 1
fi

rm -rf /var/lib/stocks-app.new && cp -r "$DIR" /var/lib/stocks-app.new && chmod -R a+rX /var/lib/stocks-app.new
rm -rf /var/lib/stocks-app.old && { [[ ! -d /var/lib/stocks-app ]] || mv /var/lib/stocks-app /var/lib/stocks-app.old; } && mv /var/lib/stocks-app.new /var/lib/stocks-app && rm -rf /var/lib/stocks-app.old
systemctl reload caddy || systemctl restart caddy
SITE=$(awk '/{$/ && !/^[ \t#]/ {print $1; exit}' /etc/caddy/Caddyfile)
echo "Stock app: https://$SITE$BASE/ (password: $PASSWORD)"
