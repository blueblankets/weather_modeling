#!/usr/bin/env bash
# Immutable V6 full-history runner. This file is launch-ready only when a
# separate execution authorization artifact has been supplied and reviewed.
set -Eeuo pipefail

metadata() {
  curl --fail --silent -H 'Metadata-Flavor: Google' \
    "http://metadata.google.internal/computeMetadata/v1/instance/attributes/$1"
}

runtime_preflight() {
  for cmd in gcloud gcsfuse unzip python3 sha256sum awk; do
    command -v "$cmd" >/dev/null 2>&1 || {
      echo "missing required command: $cmd" >&2
      return 80
    }
  done
  python3 - <<'PY'
import gzip
import json
import sqlite3
import sys
import zoneinfo
if sys.version_info < (3, 11):
    raise SystemExit("Python 3.11+ required")
PY
}

if [[ "${1:-}" == "--self-test-runtime" ]]; then
  runtime_preflight
  exit $?
fi

BUCKET="$(metadata V6FH_BUCKET)"
BUNDLE_OBJECT="$(metadata V6FH_BUNDLE_OBJECT)"
BUNDLE_GENERATION="$(metadata V6FH_BUNDLE_GENERATION)"
BUNDLE_SHA256="$(metadata V6FH_BUNDLE_SHA256)"
RUNNER_SHA256="$(metadata V6FH_RUNNER_SHA256)"
LAUNCH_CONFIG_SHA256="$(metadata V6FH_LAUNCH_CONFIG_SHA256)"
CATALOG_SHA256="$(metadata V6FH_CATALOG_SHA256)"
OUTPUT_PREFIX="$(metadata V6FH_OUTPUT_PREFIX)"
IMAGE_IDENTITY="$(metadata V6FH_IMAGE_IDENTITY)"
EXPECTED_IMAGE_IDENTITY="$(metadata V6FH_EXPECTED_IMAGE_IDENTITY)"

if [[ "$(sha256sum "$0" | awk '{print $1}')" != "$RUNNER_SHA256" ]]; then
  exit 90
fi
if [[ -z "$IMAGE_IDENTITY" || "$IMAGE_IDENTITY" != "$EXPECTED_IMAGE_IDENTITY" ]]; then
  echo "runtime image identity is missing or unreviewed" >&2
  exit 89
fi
runtime_preflight

WORK="/opt/v6-full-history/$(date -u +%Y%m%dT%H%M%SZ)"
MOUNT="/mnt/v6-full-history-raw"
trap 'rc=$?; systemctl poweroff --no-block || true; exit "$rc"' EXIT
mkdir -p "$WORK" "$MOUNT"

gcloud storage cp "gs://$BUCKET/$BUNDLE_OBJECT#$BUNDLE_GENERATION" "$WORK/bundle.zip"
[[ "$(sha256sum "$WORK/bundle.zip" | awk '{print $1}')" == "$BUNDLE_SHA256" ]] || exit 91

unzip -q "$WORK/bundle.zip" -d "$WORK/package"
python3 "$WORK/package/scripts/research/validate_v6_full_history_launch_bundle.py" \
  --bundle "$WORK/bundle.zip"

[[ "$(sha256sum "$WORK/package/configs/intraday_probability_forecast_adapter_v6_full_history_launch.json" | awk '{print $1}')" == "$LAUNCH_CONFIG_SHA256" ]] || exit 92
[[ "$(sha256sum "$WORK/package/configs/intraday_data_foundation_v1_stations.txt" | awk '{print $1}')" == "$CATALOG_SHA256" ]] || exit 95

LAUNCH_READY="$(python3 -c "import json; print(json.load(open('$WORK/package/launch_manifest.json'))['launch_readiness'])")"
AUTH_READY="$(python3 -c "import json; print(json.load(open('$WORK/package/launch_manifest.json'))['verdicts']['execution_authorization'])")"
[[ "$LAUNCH_READY" == "GO" && "$AUTH_READY" == "GO" ]] || exit 94

gcsfuse -o ro --implicit-dirs --only-dir intraday-data-foundation-v1 "$BUCKET" "$MOUNT"
mount | grep -F " $MOUNT " | grep -q '(ro,' || exit 93

python3 "$WORK/package/scripts/research/run_v6_full_history_months.py" \
  --package-root "$WORK/package" \
  --raw-root "$MOUNT" \
  --output-prefix "gs://$BUCKET/$OUTPUT_PREFIX" \
  --work-root "$WORK/months" \
  --resume \
  --bundle-sha256 "$BUNDLE_SHA256" \
  --max-transient-retries 3
