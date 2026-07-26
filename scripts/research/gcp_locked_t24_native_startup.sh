#!/usr/bin/env bash
# Resume the timestamp-certified T-24 rerun on the existing collector VM.
set -Eeuo pipefail

exec >> /var/log/locked-t24-native.log 2>&1

metadata() {
  curl --fail --silent --show-error -H 'Metadata-Flavor: Google' \
    "http://metadata.google.internal/computeMetadata/v1/instance/attributes/$1"
}

BUCKET="$(metadata NOAA_GCP_BUCKET)"
WORK_DIR=/opt/noaa-native-collector
BUNDLE=/tmp/locked-t24-native-bundle.zip
VENV="$WORK_DIR/.venv"
RESULT_PREFIX=locked-t24-native/results

echo "[$(date --iso-8601=seconds)] locked T-24 pipeline starting"
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y python3-venv libeccodes0 unzip
mkdir -p "$WORK_DIR"
python3 -m venv "$VENV"
"$VENV/bin/pip" install --upgrade pip
"$VENV/bin/pip" install numpy pandas requests scikit-learn xarray cfgrib eccodes google-cloud-storage

export LOCKED_BUCKET="$BUCKET"
export LOCKED_BUNDLE="$BUNDLE"
export LOCKED_WORK_DIR="$WORK_DIR"

"$VENV/bin/python" - <<'PY'
import os
from pathlib import Path
from google.cloud import storage

bucket = storage.Client().bucket(os.environ["LOCKED_BUCKET"])
bucket.blob("locked-t24-native/input/locked-t24-native-bundle.zip").download_to_filename(
    os.environ["LOCKED_BUNDLE"]
)

# The native archive already exists on the persistent disk in normal resumes.
# Restore it from the private bucket only if the disk is missing it.
native_dir = Path(os.environ["LOCKED_WORK_DIR"]) / "data/intraday_weather_model_backfill/noaa_native_core_t24"
if not (native_dir / "snapshots_klax.csv").exists():
    prefix = "noaa-native-core-t24/results/"
    for blob in storage.Client().list_blobs(bucket, prefix=prefix):
        name = blob.name[len(prefix):]
        if name.startswith(("snapshots_", "summary_")) or name == "progress.json":
            target = native_dir / name
            target.parent.mkdir(parents=True, exist_ok=True)
            blob.download_to_filename(target)
PY

unzip -o "$BUNDLE" -d "$WORK_DIR" || {
  status=$?
  [ "$status" -eq 1 ] || exit "$status"
}

set +e
"$VENV/bin/python" "$WORK_DIR/scripts/research/collect_locked_t24_kalshi_candles.py" \
  --start 2025-09-01 --end 2026-06-30 --enumerate-api
kalshi_status=$?
if [ "$kalshi_status" -eq 0 ]; then
  "$VENV/bin/python" "$WORK_DIR/scripts/research/collect_locked_t24_noaa_features.py" \
    --fallback-cycles 0 --workers 20 --include-daily-training \
    --training-start 2025-09-01 --training-end 2026-06-30
  noaa_status=$?
else
  noaa_status=99
fi
if [ "$kalshi_status" -eq 0 ] && [ "$noaa_status" -eq 0 ]; then
  "$VENV/bin/python" "$WORK_DIR/scripts/research/evaluate_locked_t24_native_policy.py" \
    --warmup-start 2025-09-01 --start 2026-05-01 --end 2026-06-30
  evaluation_status=$?
else
  evaluation_status=99
fi
set -e

export LOCKED_RESULT_PREFIX="$RESULT_PREFIX"
"$VENV/bin/python" - <<'PY'
import os
from pathlib import Path
from google.cloud import storage

work = Path(os.environ["LOCKED_WORK_DIR"])
bucket = storage.Client().bucket(os.environ["LOCKED_BUCKET"])
paths = [
    work / "data/market_candles/locked_t24_native",
    work / "data/intraday_weather_model_backfill/locked_t24_native",
    work / "reports/research/locked_t24_native_policy",
]
for base in paths:
    if not base.exists():
        continue
    for local in base.rglob("*"):
        if local.is_file():
            remote = f"{os.environ['LOCKED_RESULT_PREFIX']}/{local.relative_to(work).as_posix()}"
            bucket.blob(remote).upload_from_filename(local)
log = Path("/var/log/locked-t24-native.log")
if log.exists():
    bucket.blob(f"{os.environ['LOCKED_RESULT_PREFIX']}/locked-t24-native.log").upload_from_filename(log)
PY

echo "[$(date --iso-8601=seconds)] statuses kalshi=$kalshi_status noaa=$noaa_status evaluation=$evaluation_status"
shutdown -h now
exit $((kalshi_status || noaa_status || evaluation_status))
