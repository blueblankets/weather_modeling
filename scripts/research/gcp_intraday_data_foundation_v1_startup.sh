#!/usr/bin/env bash
# Pinned, resumable bronze-layer collector for the intraday data foundation.
set -Eeuo pipefail

exec >> /var/log/intraday-data-foundation-v1.log 2>&1

checkpoint_pid=""
failed_command=""
failed_line=""
process_status=0

metadata() {
  curl --fail --silent --show-error -H 'Metadata-Flavor: Google' \
    "http://metadata.google.internal/computeMetadata/v1/instance/attributes/$1"
}

BUCKET="$(metadata INTRADAY_DATA_BUCKET)"
BUNDLE_OBJECT="$(metadata INTRADAY_DATA_BUNDLE_OBJECT)"
BUNDLE_GENERATION="$(metadata INTRADAY_DATA_BUNDLE_GENERATION)"
BUNDLE_SHA256="$(metadata INTRADAY_DATA_BUNDLE_SHA256)"
RUNNER_SHA256="$(metadata INTRADAY_DATA_RUNNER_SHA256)"
CONFIG_SHA256="$(metadata INTRADAY_DATA_CONFIG_SHA256)"
START_MONTH="$(metadata INTRADAY_DATA_START_MONTH)"
END_MONTH="$(metadata INTRADAY_DATA_END_MONTH)"
STATIONS="$(metadata INTRADAY_DATA_STATIONS)"

SELF_SHA256="$(sha256sum "$0" | awk '{print $1}')"
if [ "$SELF_SHA256" != "$RUNNER_SHA256" ]; then
  echo "startup runner SHA-256 mismatch"
  exit 90
fi

ATTEMPT_ID="$(date -u +%Y%m%dT%H%M%SZ)-$(hostname)"
ROOT_PREFIX="intraday-data-foundation-v1"
CHECKPOINT_PREFIX="$ROOT_PREFIX/checkpoints/$CONFIG_SHA256"
ATTEMPT_PREFIX="$ROOT_PREFIX/attempts/$ATTEMPT_ID/results"
WORK_DIR="/opt/intraday-data-foundation-v1/$ATTEMPT_ID"
STATE_DIR="$WORK_DIR/state"
OUTPUT_DIR="$STATE_DIR/ncei_asos"
BUNDLE="/tmp/intraday-data-foundation-v1.zip"
VENV="$WORK_DIR/.venv"
STATUS_PATH="$WORK_DIR/run-status.json"

finish() {
  process_status=$?
  trap - EXIT ERR
  if [ -n "$checkpoint_pid" ]; then
    kill "$checkpoint_pid" 2>/dev/null || true
    wait "$checkpoint_pid" 2>/dev/null || true
  fi
  mkdir -p "$WORK_DIR/results"
  export ATTEMPT_ID BUNDLE_OBJECT BUNDLE_GENERATION BUNDLE_SHA256
  export RUNNER_SHA256 CONFIG_SHA256 START_MONTH END_MONTH STATIONS
  export process_status failed_command failed_line STATUS_PATH
  python3 - <<'PY'
import json
import os
from datetime import datetime, timezone
from pathlib import Path

status = {
    "schema_version": 1,
    "attempt_id": os.environ["ATTEMPT_ID"],
    "finished_at_utc": datetime.now(timezone.utc).isoformat(),
    "process_status": int(os.environ["process_status"]),
    "outcome": "complete" if int(os.environ["process_status"]) == 0 else "incomplete",
    "failed_command": os.environ["failed_command"],
    "failed_line": os.environ["failed_line"],
    "bundle": {
        "object": os.environ["BUNDLE_OBJECT"],
        "generation": os.environ["BUNDLE_GENERATION"],
        "sha256": os.environ["BUNDLE_SHA256"],
    },
    "runner_sha256": os.environ["RUNNER_SHA256"],
    "config_sha256": os.environ["CONFIG_SHA256"],
    "start_month": os.environ["START_MONTH"],
    "end_month": os.environ["END_MONTH"],
    "stations": os.environ["STATIONS"],
}
Path(os.environ["STATUS_PATH"]).write_text(
    json.dumps(status, indent=2, sort_keys=True) + "\n",
    encoding="ascii",
)
PY
  gcloud storage rsync --recursive "$STATE_DIR" \
    "gs://$BUCKET/$CHECKPOINT_PREFIX" || true
  gcloud storage rsync --recursive "$STATE_DIR" \
    "gs://$BUCKET/$ATTEMPT_PREFIX/data" || true
  gcloud storage cp "$STATUS_PATH" \
    "gs://$BUCKET/$ATTEMPT_PREFIX/run-status.json" || true
  gcloud storage cp /var/log/intraday-data-foundation-v1.log \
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

headers = {"Metadata-Flavor": "Google"}
request = urllib.request.Request(
    "http://metadata.google.internal/computeMetadata/v1/"
    "instance/service-accounts/default/token",
    headers=headers,
)
with urllib.request.urlopen(request, timeout=30) as response:
    token = json.load(response)["access_token"]

bucket = urllib.parse.quote(os.environ["BUCKET"], safe="")
name = urllib.parse.quote(os.environ["BUNDLE_OBJECT"], safe="")
generation = os.environ["BUNDLE_GENERATION"]
base = f"https://storage.googleapis.com/storage/v1/b/{bucket}/o/{name}"
auth = {"Authorization": f"Bearer {token}"}
request = urllib.request.Request(
    f"{base}?alt=media&generation={generation}", headers=auth
)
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
DEBIAN_FRONTEND=noninteractive apt-get install -y python3-venv unzip
mkdir -p "$WORK_DIR" "$STATE_DIR"
unzip -o "$BUNDLE" -d "$WORK_DIR"

OBSERVED_CONFIG_SHA256="$(
  sha256sum "$WORK_DIR/configs/intraday_data_foundation_v1.json" |
  awk '{print $1}'
)"
if [ "$OBSERVED_CONFIG_SHA256" != "$CONFIG_SHA256" ]; then
  echo "config SHA-256 mismatch"
  exit 91
fi

python3 -m venv "$VENV"
"$VENV/bin/pip" install --disable-pip-version-check requests==2.34.2

if gcloud storage ls "gs://$BUCKET/$CHECKPOINT_PREFIX/**" >/dev/null 2>&1; then
  gcloud storage rsync --recursive \
    "gs://$BUCKET/$CHECKPOINT_PREFIX" "$STATE_DIR"
fi

checkpoint_loop() {
  while true; do
    sleep 900
    gcloud storage rsync --recursive "$STATE_DIR" \
      "gs://$BUCKET/$CHECKPOINT_PREFIX" || true
    gcloud storage cp /var/log/intraday-data-foundation-v1.log \
      "gs://$BUCKET/$CHECKPOINT_PREFIX/run.log" || true
  done
}
checkpoint_loop &
checkpoint_pid=$!

set +e
"$VENV/bin/python" \
  "$WORK_DIR/scripts/research/collect_ncei_asos_bronze_v1.py" \
  --config "$WORK_DIR/configs/intraday_data_foundation_v1.json" \
  --output-dir "$OUTPUT_DIR" \
  --start-month "$START_MONTH" \
  --end-month "$END_MONTH" \
  --stations "$STATIONS"
process_status=$?
set -e

if [ "$process_status" -ne 0 ] && [ "$process_status" -ne 2 ]; then
  exit "$process_status"
fi
exit "$process_status"
