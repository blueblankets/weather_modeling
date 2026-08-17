#!/usr/bin/env bash
# Immutable full-history V6 runner. This is intentionally unlaunched by this
# change. It only runs after a separately reviewed GO manifest is supplied.
set -Eeuo pipefail

metadata() { curl --fail --silent -H 'Metadata-Flavor: Google' "http://metadata.google.internal/computeMetadata/v1/instance/attributes/$1"; }
BUCKET="$(metadata V6FH_BUCKET)"
BUNDLE_OBJECT="$(metadata V6FH_BUNDLE_OBJECT)"
BUNDLE_GENERATION="$(metadata V6FH_BUNDLE_GENERATION)"
BUNDLE_SHA256="$(metadata V6FH_BUNDLE_SHA256)"
RUNNER_SHA256="$(metadata V6FH_RUNNER_SHA256)"
LAUNCH_CONFIG_SHA256="$(metadata V6FH_LAUNCH_CONFIG_SHA256)"
CATALOG_SHA256="$(metadata V6FH_CATALOG_SHA256)"
OUTPUT_PREFIX="$(metadata V6FH_OUTPUT_PREFIX)"
if [ "$(sha256sum "$0" | awk '{print $1}')" != "$RUNNER_SHA256" ]; then exit 90; fi

WORK="/opt/v6-full-history/$(date -u +%Y%m%dT%H%M%SZ)"
MOUNT="/mnt/v6-full-history-raw"
trap 'rc=$?; systemctl poweroff --no-block || true; exit "$rc"' EXIT
mkdir -p "$WORK" "$MOUNT"
gcloud storage cp "gs://$BUCKET/$BUNDLE_OBJECT#$BUNDLE_GENERATION" "$WORK/bundle.zip"
[ "$(sha256sum "$WORK/bundle.zip" | awk '{print $1}')" = "$BUNDLE_SHA256" ] || exit 91
unzip -q "$WORK/bundle.zip" -d "$WORK/package"
[ "$(sha256sum "$WORK/package/configs/intraday_probability_forecast_adapter_v6_full_history_launch.json" | awk '{print $1}')" = "$LAUNCH_CONFIG_SHA256" ] || exit 92
[ "$(sha256sum "$WORK/package/configs/intraday_data_foundation_v1_stations.txt" | awk '{print $1}')" = "$CATALOG_SHA256" ] || exit 95
gcsfuse -o ro --implicit-dirs --only-dir intraday-data-foundation-v1 "$BUCKET" "$MOUNT"
mount | grep -F " $MOUNT " | grep -q '(ro,' || exit 93

# The accepted preflight manifest is bundled and independently revalidated
# before any builder call. A NO-GO manifest stops without an output write.
python3 "$WORK/package/scripts/research/validate_intraday_probability_forecast_adapter_v6_full_history_launch.py" \
  --config "$WORK/package/configs/intraday_probability_forecast_adapter_v6_full_history_launch.json" \
  --manifest "$WORK/package/launch_manifest.json" \
  --bundle-manifest "$WORK/package/bundle_manifest.json"
[ "$(python3 -c "import json; print(json.load(open('$WORK/package/launch_manifest.json'))['launch_readiness'])")" = "GO" ] || exit 94

# Each month gets its own V6 atomic generation and a durable remote checkpoint.
# Raw input is accessed only through the read-only mount. The helper validates
# each uploaded manifest/shard hash before deleting its local month workspace.
python3 "$WORK/package/scripts/research/run_v6_full_history_months.py" \
  --package-root "$WORK/package" --raw-root "$MOUNT" --output-prefix "gs://$BUCKET/$OUTPUT_PREFIX" \
  --work-root "$WORK/months" --resume --max-transient-retries 3
