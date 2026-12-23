#!/bin/zsh
# Run the app on this machine: http://localhost:${PORT:-8800}/
# Lays out dist/ the way the server does (the pages, with stock-data/ and risk-data/ beside them) and serves it.
# The data folders are links into data/derived/, so a rebuild shows on the next reload.
set -euo pipefail
ROOT="${0:A:h:h}"
PY="$ROOT/.venv/bin/python"; [[ -x $PY ]] || PY=python3
DATA=$("$PY" -c "import sys; sys.path.insert(0, '$ROOT'); import stockapp; print(stockapp.DERIVED)")
rm -rf "$ROOT/dist"; mkdir -p "$ROOT/dist"
cp "$ROOT"/web/* "$ROOT/dist/"
ln -s "$DATA/stock-lookup/site" "$ROOT/dist/stock-data"
ln -s "$DATA/risk-page/site" "$ROOT/dist/risk-data"
[[ -e "$DATA/status/status.json" ]] && ln -s "$DATA/status/status.json" "$ROOT/dist/status.json"
[[ -s "$DATA/stock-lookup/site/index.json" ]] || echo "warning: no company data built yet (make data)"
[[ -s "$DATA/risk-page/site/index.json" ]] || echo "warning: no risk data built yet (make data)"
echo "http://localhost:${PORT:-8800}/"
exec "$PY" -m http.server "${PORT:-8800}" --bind 127.0.0.1 --directory "$ROOT/dist"
