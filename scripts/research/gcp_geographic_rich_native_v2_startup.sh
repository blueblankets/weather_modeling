#!/usr/bin/env bash
# Pinned, resumable cloud runner for geographic replication v2.
set -Eeuo pipefail

exec >> /var/log/geographic-rich-native-v2.log 2>&1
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

BUCKET="$(metadata GEO_V2_BUCKET)"
BUNDLE_OBJECT="$(metadata GEO_V2_BUNDLE_OBJECT)"
BUNDLE_GENERATION="$(metadata GEO_V2_BUNDLE_GENERATION)"
BUNDLE_SHA256="$(metadata GEO_V2_BUNDLE_SHA256)"
RUNNER_SHA256="$(metadata GEO_V2_RUNNER_SHA256)"
POLICY_SHA256="$(metadata GEO_V2_POLICY_SHA256)"
CHECKPOINT_ID="$(metadata GEO_V2_CHECKPOINT_ID)"
SELF_SHA256="$(sha256sum "$0" | awk '{print $1}')"
if [ "$SELF_SHA256" != "$RUNNER_SHA256" ]; then
  echo "startup runner SHA-256 mismatch"
  exit 90
fi

ATTEMPT_ID="$(date -u +%Y%m%dT%H%M%SZ)-$(hostname)"
WORK_DIR="/opt/geographic-rich-native-v2/$ATTEMPT_ID"
BUNDLE=/tmp/geographic-rich-native-v2-bundle.zip
VENV="$WORK_DIR/.venv"
ROOT_PREFIX=geographic-rich-native-v2
ATTEMPT_PREFIX="$ROOT_PREFIX/attempts/$ATTEMPT_ID/results"
CHECKPOINT_PREFIX="$ROOT_PREFIX/checkpoints/$POLICY_SHA256/$BUNDLE_GENERATION/$CHECKPOINT_ID"
POLICY="$WORK_DIR/configs/geographic_rich_native_transfer_v2.json"
QUOTE_DIR="$WORK_DIR/data/market_candles/geographic_holdout_v2"
NATIVE_DIR="$WORK_DIR/data/intraday_weather_model_backfill/geographic_holdout_v2"
ACIS_DIR="$WORK_DIR/data/external/acis_geographic_v2"
ACIS_MANIFEST="$ACIS_DIR/manifest.json"
REPORT_DIR="$WORK_DIR/reports/research/geographic_rich_native_transfer_v2"
NOAA_RECHECK_MANIFEST="$NATIVE_DIR/noaa_source_recheck_manifest.json"

export BUNDLE BUCKET BUNDLE_OBJECT BUNDLE_GENERATION BUNDLE_SHA256
python3 - <<'PY'
import hashlib
import json
import os
import urllib.parse
import urllib.request

metadata_headers = {"Metadata-Flavor": "Google"}
token_request = urllib.request.Request(
    "http://metadata.google.internal/computeMetadata/v1/"
    "instance/service-accounts/default/token",
    headers=metadata_headers,
)
with urllib.request.urlopen(token_request, timeout=30) as response:
    token = json.load(response)["access_token"]

bucket = urllib.parse.quote(os.environ["BUCKET"], safe="")
name = urllib.parse.quote(os.environ["BUNDLE_OBJECT"], safe="")
generation = os.environ["BUNDLE_GENERATION"]
base = f"https://storage.googleapis.com/storage/v1/b/{bucket}/o/{name}"
headers = {"Authorization": f"Bearer {token}"}
request = urllib.request.Request(
    f"{base}?generation={generation}", headers=headers
)
with urllib.request.urlopen(request, timeout=60) as response:
    metadata = json.load(response)
if str(metadata.get("generation")) != generation:
    raise SystemExit("GCS generation mismatch")

request = urllib.request.Request(
    f"{base}?alt=media&generation={generation}", headers=headers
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
observed = digest.hexdigest()
if observed != os.environ["BUNDLE_SHA256"]:
    raise SystemExit(
        f"bundle SHA-256 mismatch: expected={os.environ['BUNDLE_SHA256']} "
        f"observed={observed}"
    )
PY

apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y \
  python3-venv libeccodes0 unzip
mkdir -p "$WORK_DIR"
unzip -o "$BUNDLE" -d "$WORK_DIR"

export WORK_DIR RUNNER_SHA256 POLICY_SHA256
python3 - <<'PY'
import hashlib
import json
import os
from pathlib import Path

work = Path(os.environ["WORK_DIR"])
runner = work / "scripts/research/gcp_geographic_rich_native_v2_startup.sh"
raw = hashlib.sha256(runner.read_bytes()).hexdigest()
if raw != os.environ["RUNNER_SHA256"]:
    raise SystemExit("bundled runner does not match startup runner pin")
policy = json.loads(
    (work / "configs/geographic_rich_native_transfer_v2.json").read_text(
        encoding="utf-8"
    )
)
policy_raw = hashlib.sha256(
    (work / "configs/geographic_rich_native_transfer_v2.json").read_bytes()
).hexdigest()
if policy_raw != os.environ["POLICY_SHA256"]:
    raise SystemExit("policy raw SHA-256 does not match deployment pin")
normalized = hashlib.sha256(
    runner.read_text(encoding="utf-8").replace("\r\n", "\n").encode("utf-8")
).hexdigest()
expected = policy["implementation_hashes_normalized_sha256"][
    "scripts/research/gcp_geographic_rich_native_v2_startup.sh"
]
if normalized != expected:
    raise SystemExit("runner normalized hash does not match locked policy")
PY

if [ ! -x "$VENV/bin/python" ]; then
  python3 -m venv "$VENV"
fi
"$VENV/bin/pip" install --disable-pip-version-check \
  numpy==2.2.6 \
  pandas==2.3.3 \
  requests==2.34.2 \
  scikit-learn==1.7.2 \
  xarray==2025.6.1 \
  cfgrib==0.9.15.1 \
  eccodes==2.47.0

mkdir -p "$QUOTE_DIR" "$NATIVE_DIR" "$ACIS_DIR" "$REPORT_DIR"
restore_checkpoint() {
  local source="$1"
  local destination="$2"
  if gcloud storage ls "$source/**" >/dev/null 2>&1; then
    gcloud storage rsync "$source" "$destination"
  else
    echo "No prior checkpoint at $source"
  fi
}
restore_checkpoint \
  "gs://$BUCKET/$CHECKPOINT_PREFIX/quotes" "$QUOTE_DIR"
restore_checkpoint \
  "gs://$BUCKET/$CHECKPOINT_PREFIX/noaa" "$NATIVE_DIR"
restore_checkpoint \
  "gs://$BUCKET/$CHECKPOINT_PREFIX/acis" "$ACIS_DIR"

export BUCKET CHECKPOINT_PREFIX QUOTE_DIR NATIVE_DIR
(
  while true; do
    gcloud storage rsync "$QUOTE_DIR" \
      "gs://$BUCKET/$CHECKPOINT_PREFIX/quotes" || true
    gcloud storage rsync "$NATIVE_DIR" \
      "gs://$BUCKET/$CHECKPOINT_PREFIX/noaa" || true
    gcloud storage rsync "$ACIS_DIR" \
      "gs://$BUCKET/$CHECKPOINT_PREFIX/acis" || true
    gcloud storage cp /var/log/geographic-rich-native-v2.log \
      "gs://$BUCKET/$CHECKPOINT_PREFIX/logs/" || true
    sleep 900
  done
) &
checkpoint_pid=$!

set +e
"$VENV/bin/python" \
  "$WORK_DIR/scripts/research/collect_acis_geographic_v2.py" \
  --policy "$POLICY" --output-dir "$ACIS_DIR"
acis_status=$?
acis_manifest_status=$acis_status

"$VENV/bin/python" \
  "$WORK_DIR/scripts/research/collect_geographic_holdout_quotes_v2.py" \
  --policy "$POLICY" --output-dir "$QUOTE_DIR" &
quote_pid=$!

"$VENV/bin/python" \
  "$WORK_DIR/scripts/research/collect_noaa_native_geographic_v2.py" \
  --policy "$POLICY" --output-dir "$NATIVE_DIR" --workers 24
noaa_status=$?

wait "$quote_pid"
quote_status=$?

kill "$checkpoint_pid" 2>/dev/null
wait "$checkpoint_pid" 2>/dev/null
checkpoint_pid=""

if [ "$noaa_status" -eq 0 ]; then
  "$VENV/bin/python" \
    "$WORK_DIR/scripts/research/recheck_geographic_v2_noaa_sources.py" \
    --noaa-directory "$NATIVE_DIR" \
    --policy "$POLICY" \
    --expected-policy-sha256 "$POLICY_SHA256" \
    --output-manifest "$NOAA_RECHECK_MANIFEST" \
    --workers 16 \
    --timeout 30
  noaa_recheck_status=$?
else
  noaa_recheck_status=99
fi

if [ "$acis_status" -eq 0 ] \
  && [ "$acis_manifest_status" -eq 0 ] \
  && [ "$noaa_status" -eq 0 ] \
  && [ "$noaa_recheck_status" -eq 0 ] \
  && [ "$quote_status" -eq 0 ]; then
  "$VENV/bin/python" \
    "$WORK_DIR/scripts/research/evaluate_geographic_rich_native_holdout_v2.py" \
    --quote-raw "$QUOTE_DIR/geographic_holdout_v2_evidence.raw.jsonl" \
    --quote-canonical \
      "$QUOTE_DIR/geographic_holdout_v2_evidence.canonical.jsonl" \
    --quotes "$QUOTE_DIR/geographic_holdout_v2_quotes.csv" \
    --quote-coverage "$QUOTE_DIR/geographic_holdout_v2_coverage.csv" \
    --quote-manifest "$QUOTE_DIR/geographic_holdout_v2_manifest.json" \
    --noaa-dir "$NATIVE_DIR" \
    --noaa-manifest "$NATIVE_DIR/manifest.json" \
    --noaa-source-recheck-manifest "$NOAA_RECHECK_MANIFEST" \
    --acis-manifest "$ACIS_MANIFEST" \
    --expected-policy-sha256 "$POLICY_SHA256" \
    --output-dir "$REPORT_DIR"
  evaluation_status=$?
else
  evaluation_status=99
fi
set -e

export ATTEMPT_ID WORK_DIR BUNDLE_OBJECT BUNDLE_GENERATION BUNDLE_SHA256
export SELF_SHA256 POLICY_SHA256 CHECKPOINT_ID
export acis_status acis_manifest_status quote_status noaa_status
export noaa_recheck_status
export evaluation_status
"$VENV/bin/python" - <<'PY'
import json
import os
from datetime import datetime, timezone
from pathlib import Path

body = {
    "attempt_id": os.environ["ATTEMPT_ID"],
    "finished_at_utc": datetime.now(timezone.utc).isoformat(),
    "bundle": {
        "object": os.environ["BUNDLE_OBJECT"],
        "generation": os.environ["BUNDLE_GENERATION"],
        "sha256": os.environ["BUNDLE_SHA256"],
    },
    "runner_sha256": os.environ["SELF_SHA256"],
    "policy_sha256": os.environ["POLICY_SHA256"],
    "checkpoint_id": os.environ["CHECKPOINT_ID"],
    "statuses": {
        "acis": int(os.environ["acis_status"]),
        "acis_manifest": int(os.environ["acis_manifest_status"]),
        "quotes": int(os.environ["quote_status"]),
        "noaa": int(os.environ["noaa_status"]),
        "noaa_source_recheck": int(os.environ["noaa_recheck_status"]),
        "evaluation": int(os.environ["evaluation_status"]),
    },
}
Path(os.environ["WORK_DIR"], "geographic-rich-native-v2-run-status.json").write_text(
    json.dumps(body, indent=2, sort_keys=True) + "\n", encoding="utf-8"
)
PY

gcloud storage rsync "$QUOTE_DIR" \
  "gs://$BUCKET/$ATTEMPT_PREFIX/data/market_candles/geographic_holdout_v2"
gcloud storage rsync "$NATIVE_DIR" \
  "gs://$BUCKET/$ATTEMPT_PREFIX/data/intraday_weather_model_backfill/geographic_holdout_v2"
gcloud storage cp "$ACIS_MANIFEST" \
  "gs://$BUCKET/$ATTEMPT_PREFIX/data/external/"
gcloud storage rsync "$WORK_DIR/data/external" \
  "gs://$BUCKET/$ATTEMPT_PREFIX/data/external"
gcloud storage rsync "$REPORT_DIR" \
  "gs://$BUCKET/$ATTEMPT_PREFIX/reports/research/geographic_rich_native_transfer_v2"
gcloud storage cp "$POLICY" \
  "gs://$BUCKET/$ATTEMPT_PREFIX/configs/"
gcloud storage cp "$WORK_DIR/scripts/research/gcp_geographic_rich_native_v2_startup.sh" \
  "gs://$BUCKET/$ATTEMPT_PREFIX/scripts/research/"
gcloud storage cp "$WORK_DIR/geographic-rich-native-v2-run-status.json" \
  "gs://$BUCKET/$ATTEMPT_PREFIX/"
gcloud storage cp /var/log/geographic-rich-native-v2.log \
  "gs://$BUCKET/$ATTEMPT_PREFIX/"

# Exit 2 is a valid locked falsification after all evidence has been preserved.
if [ "$evaluation_status" -eq 2 ]; then
  exit 0
fi
exit $((acis_status || acis_manifest_status || quote_status || noaa_status || noaa_recheck_status || evaluation_status))
