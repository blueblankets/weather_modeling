#!/usr/bin/env bash
# Collect and evaluate the locked eight-city geographic replication.
set -Eeuo pipefail

exec >> /var/log/geographic-rich-native-v1.log 2>&1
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
BUNDLE=/tmp/geographic-rich-native-v1-bundle.zip
VENV="$WORK_DIR/.venv"
ATTEMPT_ID="$(date -u +%Y%m%dT%H%M%SZ)-$(hostname)"
ROOT_PREFIX=geographic-rich-native-v1
ATTEMPT_PREFIX="$ROOT_PREFIX/attempts/$ATTEMPT_ID/results"
CHECKPOINT_PREFIX="$ROOT_PREFIX/checkpoint"
POLICY="$WORK_DIR/configs/geographic_rich_native_transfer_v1.json"
QUOTE_DIR="$WORK_DIR/data/market_candles/geographic_holdout_v1"
NATIVE_DIR="$WORK_DIR/data/intraday_weather_model_backfill/geographic_holdout_v1"
REPORT_DIR="$WORK_DIR/reports/research/geographic_rich_native_transfer_v1"

echo "[$(date --iso-8601=seconds)] geographic replication starting"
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

export GEO_BUCKET="$BUCKET"
export GEO_BUNDLE="$BUNDLE"
export GEO_WORK_DIR="$WORK_DIR"
export GEO_CHECKPOINT_PREFIX="$CHECKPOINT_PREFIX"
"$VENV/bin/python" - <<'PY'
import os
from pathlib import Path
from google.cloud import storage

client = storage.Client()
bucket = client.bucket(os.environ["GEO_BUCKET"])
work = Path(os.environ["GEO_WORK_DIR"])
bucket.blob(
    "geographic-rich-native-v1/input/bundle.zip"
).download_to_filename(os.environ["GEO_BUNDLE"])

restore_sets = [
    (
        "noaa-native-core-t24/results/",
        work / "data/intraday_weather_model_backfill/noaa_native_core_t24",
        ("snapshots_", "summary_", "progress.json"),
    ),
    (
        "locked-t24-native/results/data/intraday_weather_model_backfill/"
        "locked_t24_native/",
        work / "data/intraday_weather_model_backfill/locked_t24_native",
        ("snapshots_", "summary_", "progress.json"),
    ),
    (
        "geographic-rich-native-v1/checkpoint/noaa/",
        work / "data/intraday_weather_model_backfill/geographic_holdout_v1",
        ("snapshots_", "summary_", "progress.json"),
    ),
    (
        "geographic-rich-native-v1/checkpoint/quotes/",
        work / "data/market_candles/geographic_holdout_v1",
        ("geographic_holdout_",),
    ),
]
for prefix, destination, allowed in restore_sets:
    destination.mkdir(parents=True, exist_ok=True)
    for blob in client.list_blobs(bucket, prefix=prefix):
        name = blob.name[len(prefix):]
        if not name or not name.startswith(allowed):
            continue
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        blob.download_to_filename(target)
PY

unzip -o "$BUNDLE" -d "$WORK_DIR" || {
  status=$?
  [ "$status" -eq 1 ] || exit "$status"
}

ARCHIVE_DIR="$WORK_DIR/geographic-rich-native-archive/$ATTEMPT_ID"
mkdir -p "$ARCHIVE_DIR"
if [ -e "$REPORT_DIR" ]; then
  mv "$REPORT_DIR" "$ARCHIVE_DIR/report"
fi

"$VENV/bin/python" - <<'PY' &
import os
import time
from pathlib import Path
from google.cloud import storage

work = Path(os.environ["GEO_WORK_DIR"])
bucket = storage.Client().bucket(os.environ["GEO_BUCKET"])
prefix = os.environ["GEO_CHECKPOINT_PREFIX"]
quote_dir = work / "data/market_candles/geographic_holdout_v1"
native_dir = (
    work / "data/intraday_weather_model_backfill/geographic_holdout_v1"
)
log = Path("/var/log/geographic-rich-native-v1.log")
while True:
    paths = [
        *quote_dir.glob("geographic_holdout_*"),
        native_dir / "progress.json",
        *native_dir.glob("snapshots_*.csv"),
        *native_dir.glob("summary_*.csv"),
        log,
    ]
    for local in paths:
        if not local.is_file():
            continue
        category = (
            "quotes"
            if local.parent == quote_dir
            else "noaa"
            if local.parent == native_dir
            else "logs"
        )
        try:
            bucket.blob(
                f"{prefix}/{category}/{local.name}"
            ).upload_from_filename(local)
        except Exception:
            pass
    time.sleep(900)
PY
checkpoint_pid=$!

set +e
"$VENV/bin/python" "$WORK_DIR/scripts/data/collect_acis_weather.py"
acis_status=$?

"$VENV/bin/python" \
  "$WORK_DIR/scripts/research/collect_geographic_holdout_quotes.py" \
  --policy "$POLICY" --output-dir "$QUOTE_DIR" &
quote_pid=$!

"$VENV/bin/python" \
  "$WORK_DIR/scripts/research/collect_noaa_native_core_t24.py" \
  --start 2025-09-01T00:00 --end 2026-06-30T00:00 \
  --stations KAUS,KMDW,KDFW,KLAS,KMSP,KMSY,KOKC,KSAT \
  --station-config "$POLICY" \
  --output-dir "$NATIVE_DIR" --workers 24
noaa_status=$?

wait "$quote_pid"
quote_status=$?

if [ "$acis_status" -eq 0 ] \
  && [ "$noaa_status" -eq 0 ] \
  && [ "$quote_status" -eq 0 ]; then
  "$VENV/bin/python" \
    "$WORK_DIR/scripts/research/evaluate_geographic_rich_native_holdout.py" \
    --quotes "$QUOTE_DIR/geographic_holdout_quotes.csv" \
    --manifest "$QUOTE_DIR/geographic_holdout_manifest.json" \
    --output-dir "$REPORT_DIR"
  evaluation_status=$?
else
  evaluation_status=99
fi
set -e

echo "[$(date --iso-8601=seconds)] statuses" \
  "acis=$acis_status quote=$quote_status noaa=$noaa_status" \
  "evaluation=$evaluation_status"

export GEO_ATTEMPT_ID="$ATTEMPT_ID"
export STATUS_ACIS="$acis_status"
export STATUS_QUOTE="$quote_status"
export STATUS_NOAA="$noaa_status"
export STATUS_EVALUATION="$evaluation_status"
"$VENV/bin/python" - <<'PY'
import json
import os
from datetime import datetime, timezone
from pathlib import Path

body = {
    "attempt_id": os.environ["GEO_ATTEMPT_ID"],
    "finished_at_utc": datetime.now(timezone.utc).isoformat(),
    "statuses": {
        key.removeprefix("STATUS_").lower(): int(value)
        for key, value in os.environ.items()
        if key.startswith("STATUS_")
    },
}
Path(
    os.environ["GEO_WORK_DIR"], "geographic-rich-native-run-status.json"
).write_text(json.dumps(body, indent=2, sort_keys=True), encoding="utf-8")
PY

export GEO_ATTEMPT_PREFIX="$ATTEMPT_PREFIX"
"$VENV/bin/python" - <<'PY'
import os
from pathlib import Path
from google.cloud import storage

work = Path(os.environ["GEO_WORK_DIR"])
bucket = storage.Client().bucket(os.environ["GEO_BUCKET"])
paths = [
    work / "geographic-rich-native-run-status.json",
    work / "configs/geographic_rich_native_transfer_v1.json",
    work / "data/market_candles/geographic_holdout_v1",
    work / "data/intraday_weather_model_backfill/geographic_holdout_v1",
    work / "reports/research/geographic_rich_native_transfer_v1",
]
for base in paths:
    if not base.exists():
        continue
    candidates = [base] if base.is_file() else base.rglob("*")
    for local in candidates:
        if local.is_file():
            remote = (
                f"{os.environ['GEO_ATTEMPT_PREFIX']}/"
                f"{local.relative_to(work).as_posix()}"
            )
            bucket.blob(remote).upload_from_filename(local)
log = Path("/var/log/geographic-rich-native-v1.log")
if log.exists():
    bucket.blob(
        f"{os.environ['GEO_ATTEMPT_PREFIX']}/{log.name}"
    ).upload_from_filename(log)
PY

# Evaluator status 2 is a valid locked falsification. Preserve and stop.
if [ "$evaluation_status" -eq 2 ]; then
  exit 0
fi
exit $((acis_status || quote_status || noaa_status || evaluation_status))
