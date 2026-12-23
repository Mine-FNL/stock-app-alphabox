#!/bin/zsh
# The log of refresh runs behind the Data page: data/status/runs.jsonl here, s3://<bucket>/stock-app/status/runs.jsonl shared.
#   scripts/runs.sh pull                  bring the shared log down (a missing log is fine: it starts empty)
#   scripts/runs.sh add ok|failed [why]   add this run's line, then put the log back on S3
# GitHub Actions calls both; by hand, `make cloudflare` adds a line after a deploy. One line a run, never edited.
set -euo pipefail
ROOT="${0:A:h:h}"
PY="$ROOT/.venv/bin/python"; [[ -x $PY ]] || PY=python3
BUCKET=$("$PY" "$ROOT/scripts/setting.py" bucket)
export AWS_DEFAULT_REGION=$("$PY" "$ROOT/scripts/setting.py" region)
DATA=$("$PY" -c "import sys; sys.path.insert(0, '$ROOT'); import stockapp; print(stockapp.DATA)")
LOG="$DATA/status/runs.jsonl"; KEY="$BUCKET/stock-app/status/runs.jsonl"
mkdir -p "${LOG:h}"
case "${1:-}" in
  pull) aws s3 cp --only-show-errors "$KEY" "$LOG" 2>/dev/null || { [[ -e $LOG ]] || : > "$LOG"; echo "no run log on S3 yet"; } ;;
  add)
    aws s3 cp --only-show-errors "$KEY" "$LOG" 2>/dev/null || [[ -e $LOG ]] || : > "$LOG"   # the newest copy first, so no line is lost
    RESULT=${2:?ok or failed} WHY=${3:-} "$PY" - "$LOG" <<'PY'
import datetime as dt, json, os, sys
gh = os.environ.get("GITHUB_RUN_ID")
line = {"at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "result": os.environ["RESULT"],
        "how": (os.environ.get("GITHUB_EVENT_NAME") or "actions") if gh else "by hand",
        "sharadar": os.environ.get("SHARADAR") == "true", "why": os.environ.get("WHY") or None,
        "url": f"{os.environ['GITHUB_SERVER_URL']}/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{gh}" if gh else None}
open(sys.argv[1], "a").write(json.dumps(line) + "\n")
PY
    aws s3 cp --only-show-errors "$LOG" "$KEY" || echo "warning: the run log could not be put on S3"
    echo "run recorded: $2" ;;
  *) echo "usage: scripts/runs.sh pull | add ok|failed [why]"; exit 2 ;;
esac
