#!/bin/zsh
# Share the app's raw data through the S3 bucket in settings.toml (the trading project's, same layout: raw/<dataset>/<UTC time>/).
#   scripts/sync_s3.sh pull           bring down only what the build reads (scripts/pick_raw.py): each Sharadar table's newest
#                                     whole-market snapshot and the daily fetches after it, the newest Yahoo (funds, fund facts,
#                                     cross-listed, estimates, news, profiles), crypto, options, perpetuals, prediction markets,
#                                     French, world-markets, St. Louis Fed economy and Motley Fool transcript folders, the newest quarter of the
#                                     SEC's fund holdings, every batch of bond term sheets, every 8-K fetch's filings.jsonl.gz (not
#                                     its docs.zip), the insider trading data sets and forms, every FINRA short selling fetch,
#                                     congressional trading and the newest two Form 13F institutional holdings data sets
#   scripts/sync_s3.sh pull --prune   the same, then delete local folders the build no longer reads (for the GitHub runner)
#   scripts/sync_s3.sh pull --all     every snapshot of these datasets, as before
#   scripts/sync_s3.sh push    send up raw folders fetched here (make ingest does this after fetching)
# Only the datasets the app reads move, and nothing is ever deleted on either side. Raw folders are written once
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
      --include 'sharadar/*/requests.json' --include 'sharadar/*/fetch-log.jsonl'
      --include 'sharadar/*/sep-delta*' --include 'sharadar/*/daily-delta*'
      --include 'yahoo-risk-funds/*' --include 'yahoo-funds/*' --include 'yahoo-crosslist/*' --include 'yahoo-estimates/*' --include 'yahoo-news/*' --include 'yahoo-profile/*' --include 'crypto-stocks/*' --include 'yahoo-options/*' --include 'crypto-perps/*' --include 'liquidation-heatmap/*' --include 'prediction-markets/*' --include 'french-factors/*' --include 'fred/*' --include 'transcripts/*' --include 'chokepoints/*' --include 'sec-nport/*' --include 'sec-8k/*' --include 'sec-form4/*' --include 'sec-13f/*' --include 'finra-short/*' --include 'congress-trades/*' --include 'yahoo-world/*' --exclude '*.DS_Store')
mkdir -p "$RAW"
case "${1:-}" in
  pull)
    if [[ ${2:-} != --all ]]; then
      LIST=$(mktemp); trap 'rm -f "$LIST"' EXIT
      for ds in sharadar yahoo-risk-funds french-factors; do aws s3 ls --recursive "$BUCKET/raw/$ds/"; done > "$LIST"
      # an empty folder also makes this fail; without bonds the pages just leave them out
      aws s3 ls --recursive "$BUCKET/raw/yahoo-funds/" >> "$LIST" || echo "no fund facts pulled: raw/yahoo-funds/ is empty, or this key can't list it" >&2
      aws s3 ls --recursive "$BUCKET/raw/sec-nport/" >> "$LIST" || echo "no bond data pulled: raw/sec-nport/ is empty, or this key can't list it" >&2
      aws s3 ls --recursive "$BUCKET/raw/yahoo-crosslist/" >> "$LIST" || echo "no cross-listed prices pulled: raw/yahoo-crosslist/ is empty, or this key can't list it" >&2
      aws s3 ls --recursive "$BUCKET/raw/yahoo-estimates/" >> "$LIST" || echo "no analyst estimates pulled: raw/yahoo-estimates/ is empty, or this key can't list it" >&2
      aws s3 ls --recursive "$BUCKET/raw/yahoo-news/" >> "$LIST" || echo "no company news pulled: raw/yahoo-news/ is empty, or this key can't list it" >&2
      aws s3 ls --recursive "$BUCKET/raw/yahoo-profile/" >> "$LIST" || echo "no profiles pulled: raw/yahoo-profile/ is empty, or this key can't list it" >&2
      aws s3 ls --recursive "$BUCKET/raw/fred/" >> "$LIST" || echo "no economy data pulled: raw/fred/ is empty, or this key can't list it" >&2
      aws s3 ls --recursive "$BUCKET/raw/transcripts/" >> "$LIST" || echo "no transcript links pulled: raw/transcripts/ is empty, or this key can't list it" >&2
      aws s3 ls --recursive "$BUCKET/raw/chokepoints/" >> "$LIST" || echo "no shipping data pulled: raw/chokepoints/ is empty, or this key can't list it" >&2
      aws s3 ls --recursive "$BUCKET/raw/crypto-stocks/" >> "$LIST" || echo "no crypto stock listings pulled: raw/crypto-stocks/ is empty, or this key can't list it" >&2
      aws s3 ls --recursive "$BUCKET/raw/sec-8k/" >> "$LIST" || echo "no 8-K text pulled: raw/sec-8k/ is empty, or this key can't list it" >&2
      aws s3 ls --recursive "$BUCKET/raw/sec-form4/" >> "$LIST" || echo "no insider trading pulled: raw/sec-form4/ is empty, or this key can't list it" >&2
      aws s3 ls --recursive "$BUCKET/raw/sec-13f/" >> "$LIST" || echo "no institutional holdings pulled: raw/sec-13f/ is empty, or this key can't list it" >&2
      aws s3 ls --recursive "$BUCKET/raw/finra-short/" >> "$LIST" || echo "no short selling pulled: raw/finra-short/ is empty, or this key can't list it" >&2
      aws s3 ls --recursive "$BUCKET/raw/congress-trades/" >> "$LIST" || echo "no congressional trading pulled: raw/congress-trades/ is empty, or this key can't list it" >&2
      aws s3 ls --recursive "$BUCKET/raw/yahoo-options/" >> "$LIST" || echo "no option quotes pulled: raw/yahoo-options/ is empty, or this key can't list it" >&2
      aws s3 ls --recursive "$BUCKET/raw/crypto-perps/" >> "$LIST" || echo "no crypto perpetuals pulled: raw/crypto-perps/ is empty, or this key can't list it" >&2
      aws s3 ls --recursive "$BUCKET/raw/liquidation-heatmap/" >> "$LIST" || echo "no liquidation heatmap data pulled: raw/liquidation-heatmap/ is empty, or this key can't list it" >&2
      aws s3 ls --recursive "$BUCKET/raw/prediction-markets/" >> "$LIST" 2>/dev/null || echo "no prediction markets pulled: raw/prediction-markets/ is empty, or this key can't list it" >&2
      aws s3 ls --recursive "$BUCKET/raw/yahoo-world/" >> "$LIST" 2>/dev/null || echo "no world markets pulled: raw/yahoo-world/ is empty, or this key can't list it" >&2
      # each Sharadar folder's requests.json says what kind of fetch it was; they are small
      aws s3 sync --only-show-errors --exclude '*' --include '*/requests.json' "$BUCKET/raw/sharadar/" "$RAW/sharadar/"
      "$PY" "$ROOT/scripts/pick_raw.py" "$LIST" ${2:+$2} | while IFS=$'\t' read -r dir pats; do
        inc=(); for p in ${=pats}; do inc+=(--include "$p"); done
        aws s3 sync --only-show-errors --exclude '*' "${inc[@]}" --exclude '*.DS_Store' "$BUCKET/raw/$dir/" "$RAW/$dir/"
        echo "pulled $dir"
      done
      exit 0
    fi
    aws s3 sync --only-show-errors "${ONLY[@]}" "$BUCKET/raw/" "$RAW/"
    # pages only from whole-market fetches (requests.json "names" a count), never the trading project's S&P 500-only snapshots
    "$PY" - "$RAW/sharadar" <<'EOF2' | while read -r folder; do
import json, pathlib, sys
for r in sorted(pathlib.Path(sys.argv[1]).glob("*/requests.json")):
    q = json.loads(r.read_text())
    if isinstance(q.get("names"), int) and any("-p" in f["file"] for f in q["files"]):
        print(r.parent.name)
EOF2
      aws s3 sync --only-show-errors --exclude '*' --include '*-p[0-9][0-9].csv' "$BUCKET/raw/sharadar/$folder/" "$RAW/sharadar/$folder/"
    done ;;
  push)
    aws s3 sync --only-show-errors "${ONLY[@]}" --include 'sharadar/*/*-p[0-9][0-9].csv' "$RAW/" "$BUCKET/raw/"
    dirs=(); for d in sharadar yahoo-risk-funds yahoo-funds yahoo-crosslist yahoo-estimates yahoo-news yahoo-profile crypto-stocks yahoo-options crypto-perps liquidation-heatmap prediction-markets french-factors fred transcripts chokepoints sec-nport sec-8k sec-form4 sec-13f finra-short congress-trades yahoo-world; do [[ -d "$RAW/$d" ]] && dirs+=("$d"); done
    here=$(cd "$RAW" && find "${dirs[@]}" -type f \( -name '*.zip' -o -name '*.csv' -o -name '*.gz' -o -name '*.parquet' -o \( -path 'liquidation-heatmap/*' -name '*.json' \) \) 2>/dev/null | sort)
    there=$(aws s3 ls --recursive "$BUCKET/raw/" | awk '{print $4}' | sed 's#^raw/##' | sort)
    missing=$(comm -23 <(echo "$here") <(echo "$there") | grep -c . || true)
    (( missing == 0 )) || { echo "FAILED: $missing files are not on S3" >&2; exit 1; }
    echo "pushed: every raw file here is on S3" ;;
  *) echo "usage: scripts/sync_s3.sh pull|push"; exit 2 ;;
esac
