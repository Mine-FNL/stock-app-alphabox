#!/bin/zsh
# Share the app's raw data through the S3 bucket in settings.toml (the trading project's, same layout: raw/<dataset>/<UTC time>/).
#   scripts/sync_s3.sh pull    bring down what the builders read: the Sharadar zips, the Yahoo funds and the French factors
#   scripts/sync_s3.sh push    send up raw folders fetched here (make ingest does this after fetching)
# Only the three datasets the app reads move, and nothing is ever deleted on either side. Raw folders are written once
# and named by fetch time, so a folder fetched here never collides with one fetched by the trading project.
# Needs the AWS CLI with a key that can list, read and add to the bucket (aws configure).
set -euo pipefail
ROOT="${0:A:h:h}"
PY="$ROOT/.venv/bin/python"; [[ -x $PY ]] || PY=python3
BUCKET=$("$PY" "$ROOT/scripts/setting.py" bucket)
export AWS_DEFAULT_REGION=$("$PY" "$ROOT/scripts/setting.py" region)
RAW=$("$PY" -c "import sys; sys.path.insert(0, '$ROOT'); import stockapp; print(stockapp.RAW)")
ONLY=(--exclude '*' --include 'sharadar/*/tickers.zip' --include 'sharadar/*/sf1.zip' --include 'sharadar/*/sep.zip'
      --include 'sharadar/*/daily.zip' --include 'sharadar/*/events.zip' --include 'sharadar/*/manifest.json'
      --include 'yahoo-risk-funds/*' --include 'french-factors/*' --exclude '*.DS_Store')
mkdir -p "$RAW"
case "${1:-}" in
  pull) aws s3 sync --only-show-errors "${ONLY[@]}" "$BUCKET/raw/" "$RAW/" ;;
  push)
    aws s3 sync --only-show-errors "${ONLY[@]}" "$RAW/" "$BUCKET/raw/"
    here=$(cd "$RAW" && find sharadar yahoo-risk-funds french-factors -type f \( -name '*.zip' -o -name '*.csv' \) 2>/dev/null | sort)
    there=$(aws s3 ls --recursive "$BUCKET/raw/" | awk '{print $4}' | sed 's#^raw/##' | sort)
    missing=$(comm -23 <(echo "$here") <(echo "$there") | grep -c . || true)
    (( missing == 0 )) || { echo "FAILED: $missing files are not on S3" >&2; exit 1; }
    echo "pushed: every raw file here is on S3" ;;
  *) echo "usage: scripts/sync_s3.sh pull|push"; exit 2 ;;
esac
