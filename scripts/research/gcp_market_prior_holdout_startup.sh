#!/usr/bin/env bash
# Collect and evaluate the sealed July market-prior holdout on the existing VM.
set -Eeuo pipefail

exec >> /var/log/market-prior-holdout.log 2>&1
checkpoint_pid=""
cleanup() {
  if [ -n "$checkpoint_pid" ]; then
    kill "$checkpoint_pid" 2>/dev/null || true
  fi
  shutdown -h now || true
}
trap cleanup EXIT

metadata() {
  curl --fail --silent --show-error -H 'Metadata-Flavor: Google' \
    "http://metadata.google.internal/computeMetadata/v1/instance/attributes/$1"
}

BUCKET="$(metadata NOAA_GCP_BUCKET)"
WORK_DIR=/opt/noaa-native-collector
BUNDLE=/tmp/market-prior-holdout-bundle.zip
VENV="$WORK_DIR/.venv"
ATTEMPT_ID="$(date -u +%Y%m%dT%H%M%SZ)-$(hostname)"
PREFIX="market-prior-holdout/attempts/$ATTEMPT_ID/results"
CHECKPOINT_PREFIX=market-prior-holdout/checkpoint
QUOTE_DIR="$WORK_DIR/data/market_candles/market_prior_holdout"
INPUT_DIR="$QUOTE_DIR/evaluation_inputs"
WEATHER_OUT="$WORK_DIR/reports/research/market_prior_correction/holdout_weather_base"
FINAL_OUT="$WORK_DIR/reports/research/market_prior_correction/holdout_2026_07_01_25"

echo "[$(date --iso-8601=seconds)] market-prior holdout pipeline starting"
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y \
  python3-venv libeccodes0 unzip
mkdir -p "$WORK_DIR"
if [ ! -x "$VENV/bin/python" ]; then
  python3 -m venv "$VENV"
fi
"$VENV/bin/pip" install --upgrade pip
"$VENV/bin/pip" install \
  numpy pandas requests scikit-learn xarray cfgrib eccodes google-cloud-storage

export HOLDOUT_BUCKET="$BUCKET"
export HOLDOUT_BUNDLE="$BUNDLE"
export HOLDOUT_WORK_DIR="$WORK_DIR"
"$VENV/bin/python" - <<'PY'
import os
from pathlib import Path
from google.cloud import storage

bucket = storage.Client().bucket(os.environ["HOLDOUT_BUCKET"])
bucket.blob("market-prior-holdout/input/bundle.zip").download_to_filename(
    os.environ["HOLDOUT_BUNDLE"]
)
work = Path(os.environ["HOLDOUT_WORK_DIR"])

restore_sets = [
    (
        "noaa-native-core-t24/results/",
        work / "data/intraday_weather_model_backfill/noaa_native_core_t24",
        ("snapshots_", "summary_", "progress.json"),
    ),
    (
        "locked-t24-native/results/data/intraday_weather_model_backfill/locked_t24_native/",
        work / "data/intraday_weather_model_backfill/locked_t24_native",
        ("snapshots_", "summary_", "progress.json"),
    ),
]
for prefix, destination, allowed in restore_sets:
    if destination.exists() and len(list(destination.glob("snapshots_*.csv"))) >= 12:
        continue
    for blob in storage.Client().list_blobs(bucket, prefix=prefix):
        name = blob.name[len(prefix):]
        if not name.startswith(allowed):
            continue
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        blob.download_to_filename(target)

market_target = (
    work
    / "data/market_candles/locked_t24_native/kalshi_exact_t24_candles.csv"
)
if not market_target.exists():
    remote = (
        "locked-t24-native/results/data/market_candles/locked_t24_native/"
        "kalshi_exact_t24_candles.csv"
    )
    market_target.parent.mkdir(parents=True, exist_ok=True)
    bucket.blob(remote).download_to_filename(market_target)

evidence = (
    work
    / "data/market_candles/market_prior_holdout/holdout_quote_evidence.jsonl"
)
if not evidence.exists():
    checkpoint = bucket.blob(
        "market-prior-holdout/checkpoint/holdout_quote_evidence.jsonl"
    )
    if checkpoint.exists():
        evidence.parent.mkdir(parents=True, exist_ok=True)
        checkpoint.download_to_filename(evidence)
PY
unzip -o "$BUNDLE" -d "$WORK_DIR" || {
  status=$?
  [ "$status" -eq 1 ] || exit "$status"
}

ARCHIVE_DIR="$WORK_DIR/market-prior-holdout-archive/$ATTEMPT_ID"
mkdir -p "$ARCHIVE_DIR"
for stale in "$INPUT_DIR" "$WEATHER_OUT" "$FINAL_OUT"; do
  if [ -e "$stale" ]; then
    mv "$stale" "$ARCHIVE_DIR/$(basename "$stale")"
  fi
done

export HOLDOUT_WORK_DIR="$WORK_DIR"
export HOLDOUT_CHECKPOINT_PREFIX="$CHECKPOINT_PREFIX"
"$VENV/bin/python" - <<'PY' &
import os
import time
from pathlib import Path
from google.cloud import storage

work = Path(os.environ["HOLDOUT_WORK_DIR"])
bucket = storage.Client().bucket(os.environ["HOLDOUT_BUCKET"])
prefix = os.environ["HOLDOUT_CHECKPOINT_PREFIX"]
paths = [
    work / "data/market_candles/market_prior_holdout/holdout_quote_evidence.jsonl",
    work / "data/market_candles/market_prior_holdout/holdout_quote_evidence_canonical.jsonl",
    work / "data/market_candles/locked_t24_native/kalshi_exact_t24_state.json",
    work / "data/intraday_weather_model_backfill/locked_t24_native/progress.json",
    Path("/var/log/market-prior-holdout.log"),
]
while True:
    for local in paths:
        if local.exists():
            remote = f"{prefix}/{local.name}"
            try:
                bucket.blob(remote).upload_from_filename(local)
            except Exception:
                pass
    time.sleep(300)
PY
checkpoint_pid=$!

set +e
"$VENV/bin/python" "$WORK_DIR/scripts/data/collect_acis_weather.py"
acis_status=$?

"$VENV/bin/python" \
  "$WORK_DIR/scripts/research/collect_locked_t24_kalshi_candles.py" \
  --start 2026-07-01 --end 2026-07-25 --enumerate-api
hourly_market_status=$?

"$VENV/bin/python" \
  "$WORK_DIR/scripts/research/collect_market_prior_holdout_quotes.py" &
quote_pid=$!

if [ "$hourly_market_status" -eq 0 ]; then
  "$VENV/bin/python" \
    "$WORK_DIR/scripts/research/collect_locked_t24_noaa_features.py" \
    --fallback-cycles 0 --workers 20 --include-daily-training \
    --training-start 2026-07-01 --training-end 2026-07-25
  noaa_status=$?
else
  noaa_status=99
fi

wait "$quote_pid"
quote_status=$?

if [ "$acis_status" -eq 0 ] && [ "$noaa_status" -eq 0 ]; then
  "$VENV/bin/python" \
    "$WORK_DIR/scripts/research/evaluate_locked_t24_native_policy.py" \
    --warmup-start 2025-09-01 --start 2026-07-01 --end 2026-07-25 \
    --output-dir "$WEATHER_OUT"
  weather_status=$?
else
  weather_status=99
fi

if [ "$weather_status" -eq 0 ] && [ "$quote_status" -eq 0 ]; then
  "$VENV/bin/python" \
    "$WORK_DIR/scripts/research/build_market_prior_holdout_lineage.py"
  lineage_status=$?
else
  lineage_status=99
fi

if [ "$lineage_status" -eq 0 ]; then
  "$VENV/bin/python" \
    "$WORK_DIR/scripts/research/evaluate_market_prior_holdout.py" \
    --holdout-predictions "$INPUT_DIR/holdout_predictions.csv" \
    --holdout-quotes "$QUOTE_DIR/holdout_quotes.csv" \
    --holdout-coverage "$QUOTE_DIR/holdout_quotes.coverage.csv" \
    --holdout-lineage "$INPUT_DIR/holdout_lineage.json" \
    --output-dir "$FINAL_OUT"
  evaluation_status=$?
else
  evaluation_status=99
fi
set -e

echo "[$(date --iso-8601=seconds)] statuses" \
  "acis=$acis_status hourly_market=$hourly_market_status quote=$quote_status" \
  "noaa=$noaa_status weather=$weather_status lineage=$lineage_status" \
  "evaluation=$evaluation_status"

export HOLDOUT_PREFIX="$PREFIX"
export HOLDOUT_ATTEMPT_ID="$ATTEMPT_ID"
export STATUS_ACIS="$acis_status"
export STATUS_HOURLY_MARKET="$hourly_market_status"
export STATUS_QUOTE="$quote_status"
export STATUS_NOAA="$noaa_status"
export STATUS_WEATHER="$weather_status"
export STATUS_LINEAGE="$lineage_status"
export STATUS_EVALUATION="$evaluation_status"
"$VENV/bin/python" - <<'PY'
import json
import os
from datetime import datetime, timezone
from pathlib import Path

body = {
    "attempt_id": os.environ["HOLDOUT_ATTEMPT_ID"],
    "finished_at_utc": datetime.now(timezone.utc).isoformat(),
    "statuses": {
        key.lower().removeprefix("status_"): int(value)
        for key, value in os.environ.items()
        if key.startswith("STATUS_")
    },
}
Path(os.environ["HOLDOUT_WORK_DIR"], "market-prior-run-status.json").write_text(
    json.dumps(body, indent=2, sort_keys=True), encoding="utf-8"
)
PY
"$VENV/bin/python" - <<'PY'
import os
from pathlib import Path
from google.cloud import storage

work = Path(os.environ["HOLDOUT_WORK_DIR"])
bucket = storage.Client().bucket(os.environ["HOLDOUT_BUCKET"])
paths = [
    work / "market-prior-run-status.json",
    work / "data/market_candles/market_prior_holdout",
    work / "data/market_candles/locked_t24_native",
    work / "data/intraday_weather_model_backfill/locked_t24_native",
    work / "reports/research/market_prior_correction/holdout_weather_base",
    work / "reports/research/market_prior_correction/holdout_2026_07_01_25",
]
for base in paths:
    if not base.exists():
        continue
    candidates = [base] if base.is_file() else base.rglob("*")
    for local in candidates:
        if local.is_file():
            remote = (
                f"{os.environ['HOLDOUT_PREFIX']}/"
                f"{local.relative_to(work).as_posix()}"
            )
            bucket.blob(remote).upload_from_filename(local)
log = Path("/var/log/market-prior-holdout.log")
if log.exists():
    bucket.blob(
        f"{os.environ['HOLDOUT_PREFIX']}/market-prior-holdout.log"
    ).upload_from_filename(log)
PY

# Evaluation status 2 means the locked strategy was validly falsified, not that
# collection failed. Preserve it in the log/results and shut down normally.
if [ "$evaluation_status" -eq 2 ]; then
  exit 0
fi
exit $((acis_status || hourly_market_status || quote_status || noaa_status || weather_status || lineage_status || evaluation_status))
