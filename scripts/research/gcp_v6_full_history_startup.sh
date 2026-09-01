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
AUTH_OBJECT="$(metadata V6FH_AUTH_OBJECT)"
AUTH_GENERATION="$(metadata V6FH_AUTH_GENERATION)"
AUTH_SHA256="$(metadata V6FH_AUTH_SHA256)"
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
gcloud storage cp "gs://$BUCKET/$AUTH_OBJECT#$AUTH_GENERATION" "$WORK/authorization.json"
[[ "$(sha256sum "$WORK/authorization.json" | awk '{print $1}')" == "$AUTH_SHA256" ]] || exit 96

unzip -q "$WORK/bundle.zip" -d "$WORK/package"
python3 "$WORK/package/scripts/research/validate_v6_full_history_launch_bundle.py" \
  --bundle "$WORK/bundle.zip"

[[ "$(sha256sum "$WORK/package/configs/intraday_probability_forecast_adapter_v6_full_history_launch.json" | awk '{print $1}')" == "$LAUNCH_CONFIG_SHA256" ]] || exit 92
[[ "$(sha256sum "$WORK/package/configs/intraday_data_foundation_v1_stations.txt" | awk '{print $1}')" == "$CATALOG_SHA256" ]] || exit 95

python3 - "$WORK/authorization.json" "$WORK/package/launch_manifest.json" \
  "$WORK/package/configs/intraday_probability_forecast_adapter_v6_full_history_launch.json" \
  "$BUNDLE_SHA256" "$AUTH_SHA256" "$OUTPUT_PREFIX" "$IMAGE_IDENTITY" <<'PY'
import hashlib
import json
import sys
from datetime import datetime, timezone

auth_path, manifest_path, config_path = sys.argv[1:4]
bundle_sha, auth_sha, output_prefix, image_identity = sys.argv[4:8]
auth = json.load(open(auth_path, encoding="utf-8"))
manifest = json.load(open(manifest_path, encoding="utf-8"))
config = json.load(open(config_path, encoding="utf-8"))
verdicts = manifest.get("verdicts") or {}
if any(verdicts.get(key) != "GO" for key in (
    "package_engineering", "source_data_readiness", "iam_runtime_readiness"
)):
    raise SystemExit("readiness manifest has a non-authorization blocker")
if manifest.get("launch_readiness") != "NO-GO" or verdicts.get("execution_authorization") != "NO-GO":
    raise SystemExit("bundle does not contain the expected readiness-only manifest")
required = {
    "schema_version", "scope", "approved_at_utc", "expires_at_utc",
    "approval_identity", "launch_manifest_sha256", "bundle_sha256",
    "evidence_lock_sha256", "output_prefix", "service_account_email",
    "image_self_link", "project", "zone", "vm_name", "machine_type",
    "max_budget_usd", "resume_from",
}
if required - set(auth):
    raise SystemExit("authorization artifact is incomplete")
if auth.get("scope") != "v6_full_history_materialization":
    raise SystemExit("authorization scope mismatch")
if auth.get("launch_manifest_sha256") != manifest.get("manifest_sha256"):
    raise SystemExit("authorization launch-manifest binding mismatch")
if auth.get("bundle_sha256") != bundle_sha:
    raise SystemExit("authorization bundle binding mismatch")
if auth.get("evidence_lock_sha256") != manifest.get("reviewed_evidence_lock_sha256"):
    raise SystemExit("authorization evidence-lock binding mismatch")
if auth.get("output_prefix") != output_prefix:
    raise SystemExit("authorization output-prefix binding mismatch")
if auth.get("service_account_email") != config["iam_contract"]["service_account_email"]:
    raise SystemExit("authorization service-account binding mismatch")
if auth.get("image_self_link") != image_identity:
    raise SystemExit("authorization image binding mismatch")
if auth.get("machine_type") != config["runtime_contract"]["machine_type"]:
    raise SystemExit("authorization machine-type binding mismatch")
if not (0 < float(auth.get("max_budget_usd")) <= 10):
    raise SystemExit("authorization budget ceiling mismatch")
resume = auth.get("resume_from")
resume_keys = {
    "checkpoint_sha256", "bundle_sha256", "authorization_sha256"
}
if not isinstance(resume, dict) or set(resume) != resume_keys:
    raise SystemExit("authorization predecessor binding is incomplete")
if any(
    not isinstance(resume[key], str)
    or len(resume[key]) != 64
    or any(char not in "0123456789abcdef" for char in resume[key])
    for key in resume_keys
):
    raise SystemExit("authorization predecessor binding is malformed")
if resume["bundle_sha256"] == bundle_sha or resume["authorization_sha256"] == auth_sha:
    raise SystemExit("authorization predecessor must identify an older lineage")
expires = datetime.fromisoformat(str(auth["expires_at_utc"]).replace("Z", "+00:00"))
if expires <= datetime.now(timezone.utc):
    raise SystemExit("authorization artifact expired")
if hashlib.sha256(open(auth_path, "rb").read()).hexdigest() != auth_sha:
    raise SystemExit("authorization file hash mismatch")
PY

mapfile -t RESUME_FROM < <(python3 - "$WORK/authorization.json" <<'PY'
import json
import sys

resume = json.load(open(sys.argv[1], encoding="utf-8"))["resume_from"]
print(resume["checkpoint_sha256"])
print(resume["bundle_sha256"])
print(resume["authorization_sha256"])
PY
)
[[ "${#RESUME_FROM[@]}" -eq 3 ]] || exit 97

gcsfuse -o ro --implicit-dirs --only-dir intraday-data-foundation-v1 "$BUCKET" "$MOUNT"
MOUNT_LINE="$(mount | grep -F " $MOUNT " || true)"
if [[ "$MOUNT_LINE" != *'(ro,'* ]]; then
  echo "raw-data mount is not reported read-only: $MOUNT_LINE" >&2
  exit 93
fi
READONLY_PROBE="$MOUNT/v6-full-history-forecast-v1/_readonly_mount_probe_${AUTH_SHA256}.txt"
if [[ -e "$READONLY_PROBE" ]]; then
  echo "read-only mount probe path unexpectedly exists" >&2
  exit 94
fi
set +e
(printf 'must not be written\n' > "$READONLY_PROBE") 2>/dev/null
READONLY_PROBE_RC=$?
set -e
if [[ "$READONLY_PROBE_RC" -eq 0 ]]; then
  echo "raw-data mount unexpectedly accepted a write" >&2
  exit 94
fi
echo "read-only raw-data mount verified"

python3 "$WORK/package/scripts/research/run_v6_full_history_months.py" \
  --package-root "$WORK/package" \
  --raw-root "$MOUNT" \
  --output-prefix "gs://$BUCKET/$OUTPUT_PREFIX" \
  --work-root "$WORK/months" \
  --resume \
  --bundle-sha256 "$BUNDLE_SHA256" \
  --authorization-sha256 "$AUTH_SHA256" \
  --resume-from-checkpoint-sha256 "${RESUME_FROM[0]}" \
  --resume-from-bundle-sha256 "${RESUME_FROM[1]}" \
  --resume-from-authorization-sha256 "${RESUME_FROM[2]}" \
  --max-transient-retries 3
