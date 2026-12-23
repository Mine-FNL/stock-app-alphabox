#!/bin/zsh
# Put the app on the server named in settings.toml, at https://<host><base>/.
#   scripts/deploy.sh              the pages, from git HEAD (commit first: uncommitted edits are not sent)
#   scripts/deploy.sh stock-data   the company files (scripts/build_stock_pages.py)
#   scripts/deploy.sh risk-data    the return files behind Portfolio risk (scripts/build_risk_data.py)
#   PASSWORD=on scripts/deploy.sh  the pages, behind a sign-in (see server/setup.sh)
# Data is swapped for the new set in one step, so a reader never sees half of each.
set -euo pipefail
ROOT="${0:A:h:h}"
PY="$ROOT/.venv/bin/python"; [[ -x $PY ]] || PY=python3
SERVER=$("$PY" "$ROOT/scripts/setting.py" server)
case "${1:-pages}" in
  pages)
    HOST=$("$PY" "$ROOT/scripts/setting.py" host); BASE=$("$PY" "$ROOT/scripts/setting.py" base)
    STAGE=$(mktemp -d); trap 'rm -rf "$STAGE"' EXIT
    mkdir "$STAGE/pages"
    for f in $(git -C "$ROOT" ls-files web); do git -C "$ROOT" show "HEAD:$f" > "$STAGE/pages/${f:t}"; done
    [[ -s "$STAGE/pages/index.html" ]] || { echo "no web/index.html at HEAD: commit the pages first"; exit 1; }
    cp "$ROOT/server/setup.sh" "$STAGE/"
    DIR=$(ssh "$SERVER" 'mktemp -d /tmp/stocks-app-deploy.XXXXXX')
    [[ "$DIR" == /tmp/stocks-app-deploy.* ]] || { echo "no deploy folder on the server"; exit 1; }
    COPYFILE_DISABLE=1 tar -C "$STAGE" -cf - . | ssh "$SERVER" "tar -C $DIR --no-same-owner -xf -"
    # the same lock as any other deploy that edits Caddy's files on that server (the trading review site's uses it too)
    ssh "$SERVER" "mkdir -p /run/lock; PASSWORD=${PASSWORD:-off} flock -w 300 /run/lock/review-site-deploy.lock bash $DIR/setup.sh $DIR/pages $HOST $BASE; rc=\$?; rm -rf $DIR; exit \$rc" ;;
  stock-data|risk-data)
    NAME=$1
    DATA=$("$PY" -c "import sys; sys.path.insert(0, '$ROOT'); import stockapp; print(stockapp.DERIVED)")
    [[ $NAME == stock-data ]] && SITE="$DATA/stock-lookup/site" || SITE="$DATA/risk-page/site"
    [[ -s "$SITE/index.json" ]] || { echo "nothing built in $SITE"; exit 1; }
    N=$(ls "$SITE" | wc -l | tr -d ' ')
    (( N > 4000 )) || { echo "only $N files: a partial build is never deployed"; exit 1; }
    DIR=$(ssh "$SERVER" "mkdir -p /var/lib && mktemp -d /var/lib/$NAME.XXXXXX")
    [[ "$DIR" == /var/lib/$NAME.* ]] || { echo "no deploy folder on the server"; exit 1; }
    COPYFILE_DISABLE=1 tar -C "$SITE" -czf - . | ssh "$SERVER" "tar -C $DIR --no-same-owner -xzf -"
    ssh "$SERVER" "mkdir -p /run/lock; flock -w 300 /run/lock/$NAME-deploy.lock bash -ec '
      [[ \$(ls $DIR | wc -l) == $N ]] || { echo \"files missing on arrival\"; rm -rf $DIR; exit 1; }
      chmod -R a+rX $DIR; rm -rf /var/lib/$NAME.old
      if [[ -d /var/lib/$NAME ]]; then mv /var/lib/$NAME /var/lib/$NAME.old; fi
      mv $DIR /var/lib/$NAME; rm -rf /var/lib/$NAME.old'"
    echo "$NAME: $N files on the server" ;;
  *) echo "usage: scripts/deploy.sh [pages|stock-data|risk-data]"; exit 2 ;;
esac
