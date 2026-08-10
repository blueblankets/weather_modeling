#!/usr/bin/env bash
# Pinned, resumable auxiliary NOAA bronze collector.
set -Eeuo pipefail

exec >> /var/log/intraday-auxiliary-bronze-v1.log 2>&1

checkpoint_pid=""
failed_command=""
failed_line=""
process_status=0

metadata() {
  curl --fail --silent --show-error -H 'Metadata-Flavor: Google' \
    "http://metadata.google.internal/computeMetadata/v1/instance/attributes/$1"
}

BUCKET="$(metadata AUXILIARY_BUCKET)"
BUNDLE_OBJECT="$(metadata AUXILIARY_BUNDLE_OBJECT)"
BUNDLE_GENERATION="$(metadata AUXILIARY_BUNDLE_GENERATION)"
BUNDLE_SHA256="$(metadata AUXILIARY_BUNDLE_SHA256)"
RUNNER_SHA256="$(metadata AUXILIARY_RUNNER_SHA256)"
CONFIG_SHA256="$(metadata AUXILIARY_CONFIG_SHA256)"
RESTORE_CHECKPOINT_ID="$(
  metadata AUXILIARY_RESTORE_CHECKPOINT_ID 2>/dev/null || true
)"

SELF_SHA256="$(sha256sum "$0" | awk '{print $1}')"
if [ "$SELF_SHA256" != "$RUNNER_SHA256" ]; then
  echo "startup runner SHA-256 mismatch"
  exit 90
fi

ATTEMPT_ID="$(date -u +%Y%m%dT%H%M%SZ)-$(hostname)"
ROOT_PREFIX="intraday-data-foundation-v1/auxiliary-bronze-v1"
CHECKPOINT_PREFIX="$ROOT_PREFIX/checkpoints/$CONFIG_SHA256"
if [ -n "$RESTORE_CHECKPOINT_ID" ]; then
  RESTORE_CHECKPOINT_PREFIX="$ROOT_PREFIX/checkpoints/$RESTORE_CHECKPOINT_ID"
else
  RESTORE_CHECKPOINT_PREFIX="$CHECKPOINT_PREFIX"
fi
ATTEMPT_PREFIX="$ROOT_PREFIX/attempts/$ATTEMPT_ID"
WORK_DIR="/opt/intraday-auxiliary-bronze-v1/$ATTEMPT_ID"
STATE_DIR="$WORK_DIR/state"
OUTPUT_DIR="$STATE_DIR/auxiliary_bronze"
BUNDLE="/tmp/intraday-auxiliary-bronze-v1.zip"
VENV="$WORK_DIR/.venv"
STATUS_PATH="$WORK_DIR/run-status.json"

finish() {
  process_status=$?
  trap - EXIT ERR
  if [ -n "$checkpoint_pid" ]; then
    kill "$checkpoint_pid" 2>/dev/null || true
    wait "$checkpoint_pid" 2>/dev/null || true
  fi
  export ATTEMPT_ID BUNDLE_OBJECT BUNDLE_GENERATION BUNDLE_SHA256
  export RUNNER_SHA256 CONFIG_SHA256 process_status failed_command
  export RESTORE_CHECKPOINT_ID failed_line STATUS_PATH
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
    "config_file_sha256": os.environ["CONFIG_SHA256"],
    "restore_checkpoint_id": os.environ["RESTORE_CHECKPOINT_ID"],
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
  gcloud storage cp /var/log/intraday-auxiliary-bronze-v1.log \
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
request = urllib.request.Request(
    url, headers={"Authorization": f"Bearer {token}"}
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
  sha256sum "$WORK_DIR/configs/intraday_auxiliary_bronze_v1.json" |
  awk '{print $1}'
)"
if [ "$OBSERVED_CONFIG_SHA256" != "$CONFIG_SHA256" ]; then
  echo "config SHA-256 mismatch"
  exit 91
fi

python3 -m venv "$VENV"
"$VENV/bin/pip" install --disable-pip-version-check requests==2.34.2

if gcloud storage ls \
  "gs://$BUCKET/$RESTORE_CHECKPOINT_PREFIX/**" >/dev/null 2>&1; then
  gcloud storage rsync --recursive \
    "gs://$BUCKET/$RESTORE_CHECKPOINT_PREFIX" "$STATE_DIR"
fi

checkpoint_loop() {
  while true; do
    sleep 900
    gcloud storage rsync --recursive "$STATE_DIR" \
      "gs://$BUCKET/$CHECKPOINT_PREFIX" || true
    gcloud storage cp /var/log/intraday-auxiliary-bronze-v1.log \
      "gs://$BUCKET/$CHECKPOINT_PREFIX/run.log" || true
  done
}
checkpoint_loop &
checkpoint_pid=$!

for pass_number in 1 2 3; do
  echo "collector pass $pass_number"
  set +e
  "$VENV/bin/python" \
    "$WORK_DIR/scripts/research/collect_intraday_auxiliary_bronze_v1.py" \
    --config "$WORK_DIR/configs/intraday_auxiliary_bronze_v1.json" \
    --output-dir "$OUTPUT_DIR"
  process_status=$?
  set -e
  if [ "$process_status" -eq 0 ]; then
    break
  fi
  if [ "$process_status" -ne 2 ]; then
    exit "$process_status"
  fi
  gcloud storage rsync --recursive "$STATE_DIR" \
    "gs://$BUCKET/$CHECKPOINT_PREFIX" || true
  sleep 120
done

exit "$process_status"
