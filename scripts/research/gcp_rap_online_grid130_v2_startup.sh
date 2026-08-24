#!/usr/bin/env bash
# Immutable V2 pinned, resumable RAP online (AWS Grid-130) collector runner.
# Consumes the validated V2 inventory; collects ONLY the aws_text_index_range
# cycles (2021-02-22 .. 2026-06-30). Does NOT rerun HAS. Never submits tape
# orders. Never deletes V1 objects.
set -Eeuo pipefail

exec >> /var/log/rap-online-grid130-v2.log 2>&1

checkpoint_pid=""
process_status=0
failed_command=""
failed_line=""

metadata() {
  curl --fail --silent --show-error -H 'Metadata-Flavor: Google' \
    "http://metadata.google.internal/computeMetadata/v1/instance/attributes/$1"
}

BUCKET="$(metadata RAP_BUCKET)"
BUNDLE_OBJECT="$(metadata RAP_BUNDLE_OBJECT)"
BUNDLE_GENERATION="$(metadata RAP_BUNDLE_GENERATION)"
BUNDLE_SHA256="$(metadata RAP_BUNDLE_SHA256)"
RUNNER_SHA256="$(metadata RAP_RUNNER_SHA256)"
COLLECTOR_CONFIG_FILE_SHA256="$(metadata RAP_COLLECTOR_CONFIG_FILE_SHA256)"
STATION_FILE_SHA256="$(metadata RAP_STATION_FILE_SHA256)"
INVENTORY_SUMMARY_SHA256="$(metadata RAP_INVENTORY_SUMMARY_SHA256)"

SELF_SHA256="$(sha256sum "$0" | awk '{print $1}')"
if [ "$SELF_SHA256" != "$RUNNER_SHA256" ]; then
  echo "startup runner SHA-256 mismatch"
  exit 90
fi

ATTEMPT_ID="$(date -u +%Y%m%dT%H%M%SZ)-$(hostname)"
ROOT_PREFIX="intraday-data-foundation-v1/rap-online-grid130-v2"
CHECKPOINT_ID="$COLLECTOR_CONFIG_FILE_SHA256-$STATION_FILE_SHA256"
CHECKPOINT_PREFIX="$ROOT_PREFIX/checkpoints/$CHECKPOINT_ID"
ATTEMPT_PREFIX="$ROOT_PREFIX/attempts/$ATTEMPT_ID"
WORK_DIR="/opt/rap-online-grid130-v2/$ATTEMPT_ID"
STATE_DIR="$WORK_DIR/state"
OUTPUT_DIR="$STATE_DIR/rap_aws_grid130"
BUNDLE="/tmp/rap-online-grid130-v2.zip"
STATUS_PATH="$WORK_DIR/run-status.json"
INVENTORY_DIR="$WORK_DIR/configs/rap_inventory_grid130_v1"

finish() {
  process_status=$?
  trap - EXIT ERR
  if [ -n "$checkpoint_pid" ]; then
    kill "$checkpoint_pid" 2>/dev/null || true
    wait "$checkpoint_pid" 2>/dev/null || true
  fi
  export ATTEMPT_ID BUNDLE_OBJECT BUNDLE_GENERATION BUNDLE_SHA256
  export RUNNER_SHA256 COLLECTOR_CONFIG_FILE_SHA256 STATION_FILE_SHA256
  export INVENTORY_SUMMARY_SHA256 process_status failed_command failed_line STATUS_PATH
  python3 - <<'PY'
import json
import os
from datetime import datetime, timezone
from pathlib import Path

status = {
    "schema_version": 2,
    "attempt_id": os.environ["ATTEMPT_ID"],
    "finished_at_utc": datetime.now(timezone.utc).isoformat(),
    "process_status": int(os.environ["process_status"]),
    "outcome": (
        "complete" if int(os.environ["process_status"]) == 0 else "incomplete"
    ),
    "failed_command": os.environ["failed_command"],
    "failed_line": os.environ["failed_line"],
    "bundle": {
        "object": os.environ["BUNDLE_OBJECT"],
        "generation": os.environ["BUNDLE_GENERATION"],
        "sha256": os.environ["BUNDLE_SHA256"],
    },
    "runner_sha256": os.environ["RUNNER_SHA256"],
    "collector_config_file_sha256": os.environ["COLLECTOR_CONFIG_FILE_SHA256"],
    "station_file_sha256": os.environ["STATION_FILE_SHA256"],
    "inventory_summary_sha256": os.environ["INVENTORY_SUMMARY_SHA256"],
    "orders_submitted": False,
}
Path(os.environ["STATUS_PATH"]).write_text(
    json.dumps(status, indent=2, sort_keys=True) + "\n", encoding="ascii",
)
PY
  gcloud storage rsync --recursive "$STATE_DIR" "gs://$BUCKET/$CHECKPOINT_PREFIX" || true
  gcloud storage rsync --recursive "$STATE_DIR" "gs://$BUCKET/$ATTEMPT_PREFIX/data" || true
  gcloud storage cp "$STATUS_PATH" "gs://$BUCKET/$ATTEMPT_PREFIX/run-status.json" || true
  gcloud storage cp /var/log/rap-online-grid130-v2.log \
    "gs://$BUCKET/$ATTEMPT_PREFIX/run.log" || true
  shutdown -h now || true
  exit "$process_status"
}

trap 'failed_command=$BASH_COMMAND; failed_line=$LINENO' ERR
trap finish EXIT

export BUCKET BUNDLE_OBJECT BUNDLE_GENERATION BUNDLE_SHA256 BUNDLE
python3 - <<'PY'
import hashlib
import json
import os
import urllib.parse
import urllib.request

request = urllib.request.Request(
    "http://metadata.google.internal/computeMetadata/v1/"
    "instance/service-accounts/default/token",
    headers={"Metadata-Flavor": "Google"},
)
with urllib.request.urlopen(request, timeout=30) as response:
    token = json.load(response)["access_token"]

bucket = urllib.parse.quote(os.environ["BUCKET"], safe="")
name = urllib.parse.quote(os.environ["BUNDLE_OBJECT"], safe="")
generation = os.environ["BUNDLE_GENERATION"]
url = (
    f"https://storage.googleapis.com/storage/v1/b/{bucket}/o/{name}"
    f"?alt=media&generation={generation}"
)
request = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
digest = hashlib.sha256()
with urllib.request.urlopen(request, timeout=600) as response, open(
    os.environ["BUNDLE"], "wb"
) as output:
    while True:
        chunk = response.read(1024 * 1024)
        if not chunk:
            break
        output.write(chunk)
        digest.update(chunk)
if digest.hexdigest() != os.environ["BUNDLE_SHA256"]:
    raise SystemExit("bundle SHA-256 mismatch")
PY

apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y python3-venv unzip libeccodes0
mkdir -p "$WORK_DIR" "$STATE_DIR"
unzip -o "$BUNDLE" -d "$WORK_DIR"

OBSERVED_COLLECTOR_CONFIG_SHA256="$(
  sha256sum "$WORK_DIR/configs/rap_aws_grid130_every_cycle_v1.json" | awk '{print $1}'
)"
OBSERVED_STATION_SHA256="$(
  sha256sum "$WORK_DIR/configs/geographic_rich_native_transfer_v1.json" | awk '{print $1}'
)"
OBSERVED_INVENTORY_SUMMARY_SHA256="$(
  sha256sum "$WORK_DIR/configs/rap_inventory_grid130_v1/inventory_summary_v2.json" | awk '{print $1}'
)"
if [ "$OBSERVED_COLLECTOR_CONFIG_SHA256" != "$COLLECTOR_CONFIG_FILE_SHA256" ]; then
  echo "collector config SHA-256 mismatch"
  exit 92
fi
if [ "$OBSERVED_STATION_SHA256" != "$STATION_FILE_SHA256" ]; then
  echo "station catalog SHA-256 mismatch"
  exit 93
fi
if [ "$OBSERVED_INVENTORY_SUMMARY_SHA256" != "$INVENTORY_SUMMARY_SHA256" ]; then
  echo "inventory summary SHA-256 mismatch"
  exit 94
fi

python3 -m venv "$WORK_DIR/.venv"
"$WORK_DIR/.venv/bin/pip" install --disable-pip-version-check \
  requests==2.34.2 \
  numpy==1.26.4 \
  xarray==2025.6.1 \
  cfgrib==0.9.15.1 \
  eccodes==2.47.0

if gcloud storage ls "gs://$BUCKET/$CHECKPOINT_PREFIX/**" >/dev/null 2>&1; then
  gcloud storage rsync --recursive "gs://$BUCKET/$CHECKPOINT_PREFIX" "$STATE_DIR"
fi

checkpoint_loop() {
  while true; do
    sleep 300
    gcloud storage rsync --recursive "$STATE_DIR" "gs://$BUCKET/$CHECKPOINT_PREFIX" || true
    gcloud storage cp /var/log/rap-online-grid130-v2.log \
      "gs://$BUCKET/$CHECKPOINT_PREFIX/run.log" || true
  done
}
checkpoint_loop &
checkpoint_pid=$!

for pass_number in 1 2 3; do
  echo "RAP AWS Grid-130 collector pass $pass_number"
  set +e
  "$WORK_DIR/.venv/bin/python" \
    "$WORK_DIR/scripts/research/collect_rap_aws_grid130_every_cycle_v1.py" \
    --config "$WORK_DIR/configs/rap_aws_grid130_every_cycle_v1.json" \
    --station-catalog "$WORK_DIR/configs/geographic_rich_native_transfer_v1.json" \
    --inventory-dir "$INVENTORY_DIR" \
    --inventory-summary "$WORK_DIR/configs/rap_inventory_grid130_v1/inventory_summary_v2.json" \
    --output-dir "$OUTPUT_DIR"
  process_status=$?
  set -e
  if [ "$process_status" -eq 0 ]; then
    break
  fi
  if [ "$process_status" -ne 2 ]; then
    exit "$process_status"
  fi
  gcloud storage rsync --recursive "$STATE_DIR" "gs://$BUCKET/$CHECKPOINT_PREFIX" || true
  sleep 120
done

exit "$process_status"
