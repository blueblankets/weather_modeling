#!/usr/bin/env bash
# Compute Engine startup script for the resumable NOAA-native core backfill.
set -Eeuo pipefail

exec >> /var/log/noaa-native-collector.log 2>&1

metadata() {
  curl --fail --silent --show-error \
    -H 'Metadata-Flavor: Google' \
    "http://metadata.google.internal/computeMetadata/v1/instance/attributes/$1"
}

BUCKET="$(metadata NOAA_GCP_BUCKET)"
WORK_DIR=/opt/noaa-native-collector
BUNDLE=/tmp/noaa-native-collector-bundle.zip
OUTPUT_DIR="$WORK_DIR/data/intraday_weather_model_backfill/noaa_native_core_t24"

echo "[$(date --iso-8601=seconds)] bootstrapping collector"
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y python3-venv libeccodes0 unzip

mkdir -p "$WORK_DIR"
python3 -m venv "$WORK_DIR/.venv"
"$WORK_DIR/.venv/bin/pip" install --upgrade pip
"$WORK_DIR/.venv/bin/pip" install numpy requests xarray cfgrib eccodes google-cloud-storage

export NOAA_GCP_BUCKET="$BUCKET"

if [ ! -f "$OUTPUT_DIR/progress.json" ]; then
  export NOAA_GCP_BUNDLE="$BUNDLE"
  "$WORK_DIR/.venv/bin/python" - <<'PY'
import os
from google.cloud import storage

bucket = storage.Client().bucket(os.environ["NOAA_GCP_BUCKET"])
bucket.blob("noaa-native-core-t24/checkpoint_bundle.zip").download_to_filename(
    os.environ["NOAA_GCP_BUNDLE"]
)
PY

  # Windows Compress-Archive stores backslash member paths. GNU unzip extracts
  # them correctly but returns 1 for that warning, which is not a failed bundle.
  unzip -o "$BUNDLE" -d "$WORK_DIR" || {
    unzip_status=$?
    if [ "$unzip_status" -ne 1 ]; then
      exit "$unzip_status"
    fi
  }
else
  echo "[$(date --iso-8601=seconds)] existing checkpoint found; resuming it"
fi

set +e
"$WORK_DIR/.venv/bin/python" "$WORK_DIR/scripts/research/collect_noaa_native_core_t24.py" \
  --workers 20 --forecast-hours 48
COLLECTOR_STATUS=$?
set -e

export NOAA_GCP_OUTPUT="$OUTPUT_DIR"
export NOAA_GCP_LOG=/var/log/noaa-native-collector.log
"$WORK_DIR/.venv/bin/python" - <<'PY'
import os
from pathlib import Path
from google.cloud import storage

bucket = storage.Client().bucket(os.environ["NOAA_GCP_BUCKET"])
for local_path in Path(os.environ["NOAA_GCP_OUTPUT"]).rglob("*"):
    if local_path.is_file():
        remote = "noaa-native-core-t24/results/" + local_path.relative_to(
            os.environ["NOAA_GCP_OUTPUT"]
        ).as_posix()
        bucket.blob(remote).upload_from_filename(local_path)
bucket.blob("noaa-native-core-t24/results/vm.log").upload_from_filename(
    os.environ["NOAA_GCP_LOG"]
)
PY

echo "[$(date --iso-8601=seconds)] collector exit status: $COLLECTOR_STATUS"
shutdown -h now
exit "$COLLECTOR_STATUS"
