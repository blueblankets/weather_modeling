#!/usr/bin/env bash
# Read-only cloud canary for canonical FORECAST adapter V6 (April 2025).
#
# Mounts the data bucket READ-ONLY via gcsfuse (zero-copy filesystem view --
# no raw archives are downloaded or retained), runs the builder against the
# mounted checkpoint roots with the April-2025 multi-station canary config,
# independently validates the output, exercises no-op resume and failed-build
# atomicity, records exact commands / source prefixes / byte reads / rows /
# runtime / peak disk / RAM / open files / deterministic shard hashes, and
# uploads ONLY small canonical canary output + report to a dedicated GCS
# prefix. If gcsfuse is unavailable the run STOPS TRUTHFULLY (exit 78) and
# never copies raw data.
set -Eeuo pipefail

exec >> /var/log/v6-april2025-canary.log 2>&1
echo "=== v6 April 2025 multi-station canary run started $(date -u +%Y-%m-%dT%H:%M:%SZ) ==="

checkpoint_pid=""
failed_command=""
failed_line=""
process_status=0

metadata() {
  curl --fail --silent --show-error -H 'Metadata-Flavor: Google' \
    "http://metadata.google.internal/computeMetadata/v1/instance/attributes/$1"
}

BUCKET="$(metadata V6CANARY_BUCKET)"
CANARY_BUNDLE_OBJECT="$(metadata V6CANARY_BUNDLE_OBJECT)"
CANARY_BUNDLE_GENERATION="$(metadata V6CANARY_BUNDLE_GENERATION)"
CANARY_BUNDLE_SHA256="$(metadata V6CANARY_BUNDLE_SHA256)"
CANARY_RUNNER_SHA256="$(metadata V6CANARY_RUNNER_SHA256)"
CANARY_CONFIG_SHA256="$(metadata V6CANARY_CONFIG_SHA256)"
CANARY_CATALOG_SHA256="$(metadata V6CANARY_CATALOG_SHA256)"
CANARY_STATIONS="$(metadata V6CANARY_STATIONS)"
# metadata avoids commas (gcloud --metadata separates dict pairs by comma), so
# the station list arrives semicolon-separated; convert to comma-separated.
CANARY_STATIONS_COMMA="${CANARY_STATIONS//;/,}"
CANARY_START="$(metadata V6CANARY_START)"
CANARY_END="$(metadata V6CANARY_END)"
CANARY_BUCKET_PREFIX="$(metadata V6CANARY_BUCKET_PREFIX)"
CANARY_OUTPUT_PREFIX="$(metadata V6CANARY_OUTPUT_PREFIX)"

SELF_SHA256="$(sha256sum "$0" | awk '{print $1}')"
if [ "$SELF_SHA256" != "$CANARY_RUNNER_SHA256" ]; then
  echo "startup runner SHA-256 mismatch: self=$SELF_SHA256 expected=$CANARY_RUNNER_SHA256"
  exit 90
fi

ATTEMPT_ID="$(date -u +%Y%m%dT%H%M%SZ)-$(hostname)"
WORK_DIR="/opt/v6-april2025-canary/$ATTEMPT_ID"
OUTPUT_DIR="$WORK_DIR/output"
MOUNT_DIR="/mnt/v6canary"
BUNDLE="/tmp/v6-canary-bundle.zip"
VENV="$WORK_DIR/.venv"
STATUS_PATH="$WORK_DIR/run-status.json"
METRICS_PATH="$WORK_DIR/metrics.json"
COMMANDS_PATH="$WORK_DIR/exact-commands.txt"
ADMIN_LOG="/var/log/v6-april2025-canary.log"
IAM_VERIFICATION="$WORK_DIR/iam-verification.json"

# Version pinning for the V6 builder package (all files in the bundle are
# verified below against the bundle SHA; the individual config/catalog are
# additionally pinned by CANARY_CONFIG_SHA256 / CANARY_CATALOG_SHA256).

finish() {
  process_status=$?
  trap - EXIT ERR
  if [ -n "$checkpoint_pid" ]; then
    kill "$checkpoint_pid" 2>/dev/null || true
    wait "$checkpoint_pid" 2>/dev/null || true
  fi
  export ATTEMPT_ID BUCKET CANARY_OUTPUT_PREFIX CANARY_BUCKET_PREFIX
  export CANARY_BUNDLE_OBJECT CANARY_BUNDLE_GENERATION CANARY_STATIONS CANARY_STATIONS_COMMA
  export CANARY_START CANARY_END \
    process_status failed_command failed_line STATUS_PATH METRICS_PATH \
    COMMANDS_PATH WORK_DIR OUTPUT_DIR MOUNT_DIR ADMIN_LOG CANARY_CONFIG_SHA256 \
    CANARY_CATALOG_SHA256 CANARY_RUNNER_SHA256 CANARY_BUCKET_PREFIX \
    IAM_VERIFICATION
  python3 - <<'PY'
import json, os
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
    "stations": os.environ["CANARY_STATIONS_COMMA"].split(","),
    "start_local_date": os.environ["CANARY_START"],
    "end_local_date": os.environ["CANARY_END"],
    "bucket": os.environ["BUCKET"],
    "bucket_prefix": os.environ["CANARY_BUCKET_PREFIX"],
    "mounted_at": os.environ["MOUNT_DIR"],
    "bundle": {
        "object": os.environ["CANARY_BUNDLE_OBJECT"],
        "generation": os.environ["CANARY_BUNDLE_GENERATION"],
        "sha256": os.environ["CANARY_BUNDLE_SHA256"],
    },
    "runner_sha256": os.environ["CANARY_RUNNER_SHA256"],
    "config_sha256": os.environ["CANARY_CONFIG_SHA256"],
    "catalog_sha256": os.environ["CANARY_CATALOG_SHA256"],
}
Path(os.environ["STATUS_PATH"]).write_text(json.dumps(status, indent=2, sort_keys=True) + "\n", encoding="ascii")
PY
  # Upload ONLY small canonical canary output + evidence to the dedicated
  # output prefix. Raw source archives are never copied (read via mount).
  if command -v gcloud >/dev/null 2>&1; then
    gcloud storage cp "$STATUS_PATH" \
      "gs://$BUCKET/$CANARY_OUTPUT_PREFIX/run-status.json" || true
    gcloud storage cp "$COMMANDS_PATH" \
      "gs://$BUCKET/$CANARY_OUTPUT_PREFIX/exact-commands.txt" || true
    gcloud storage cp "$METRICS_PATH" \
      "gs://$BUCKET/$CANARY_OUTPUT_PREFIX/metrics.json" || true
    gcloud storage cp "$ADMIN_LOG" \
      "gs://$BUCKET/$CANARY_OUTPUT_PREFIX/run.log" || true
    if [ -f "$IAM_VERIFICATION" ]; then
      gcloud storage cp "$IAM_VERIFICATION" \
        "gs://$BUCKET/$CANARY_OUTPUT_PREFIX/iam-verification.json" || true
    fi
    # The authoritative report is written into the repo from the collected
    # run results (this VM just records evidence; upload a placeholder report).
    gcloud storage cp "$WORK_DIR/APRIL_2025_MULTI_STATION_CANARY.md" \
      "gs://$BUCKET/$CANARY_OUTPUT_PREFIX/APRIL_2025_MULTI_STATION_CANARY.md" || true
    gcloud storage cp "$WORK_DIR/validation_result_april2025.json" \
      "gs://$BUCKET/$CANARY_OUTPUT_PREFIX/validation_result_april2025.json" || true
    if [ -n "${COVERAGE_MANIFEST:-}" ] && [ -f "$COVERAGE_MANIFEST" ]; then
      gcloud storage cp "$COVERAGE_MANIFEST" \
        "gs://$BUCKET/$CANARY_OUTPUT_PREFIX/coverage_manifest.json" || true
    fi
    if [ -f "$OUTPUT_DIR/CURRENT" ]; then
      gcloud storage cp "$OUTPUT_DIR/CURRENT" \
        "gs://$BUCKET/$CANARY_OUTPUT_PREFIX/current.txt" || true
    fi
    # Resolve the active generation and upload its manifests + lineage + shards
    # (small canonical canary output). Raw source archives are never copied.
    GEN_ID="$(cat "$OUTPUT_DIR/CURRENT" 2>/dev/null || true)"
    if [ -n "$GEN_ID" ] && [ -d "$OUTPUT_DIR/generations/$GEN_ID" ]; then
      GEN="$OUTPUT_DIR/generations/$GEN_ID"
      gcloud storage cp "$GEN/coverage_manifest.json" \
        "gs://$BUCKET/$CANARY_OUTPUT_PREFIX/generation/coverage_manifest.json" || true
      gcloud storage cp "$GEN/source_manifest.json" \
        "gs://$BUCKET/$CANARY_OUTPUT_PREFIX/generation/source_manifest.json" || true
      if [ -f "$GEN/lineage.jsonl.gz" ]; then
        gcloud storage cp "$GEN/lineage.jsonl.gz" \
          "gs://$BUCKET/$CANARY_OUTPUT_PREFIX/generation/lineage.jsonl.gz" || true
      fi
      if [ -d "$GEN/shards" ]; then
        gcloud storage cp --recursive "$GEN/shards" \
          "gs://$BUCKET/$CANARY_OUTPUT_PREFIX/generation/" || true
      fi
    fi
    if [ -f "$WORK_DIR/failed_atomicity_probe.json" ]; then
      gcloud storage cp "$WORK_DIR/failed_atomicity_probe.json" \
        "gs://$BUCKET/$CANARY_OUTPUT_PREFIX/failed_atomicity_probe.json" || true
    fi
  fi
  shutdown -h now || true
  exit "$process_status"
}

trap 'failed_command=$BASH_COMMAND; failed_line=$LINENO' ERR
trap finish EXIT

# ---- fetch pinned bundle (config + V6 builder package + station catalog) ----
export BUCKET CANARY_BUNDLE_OBJECT CANARY_BUNDLE_GENERATION CANARY_BUNDLE_SHA256 BUNDLE
python3 - <<'PY'
import hashlib, json, os, urllib.parse, urllib.request
req = urllib.request.Request(
    "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token",
    headers={"Metadata-Flavor": "Google"})
with urllib.request.urlopen(req, timeout=30) as r:
    token = json.load(r)["access_token"]
bucket = urllib.parse.quote(os.environ["BUCKET"], safe="")
name = urllib.parse.quote(os.environ["CANARY_BUNDLE_OBJECT"], safe="")
generation = os.environ["CANARY_BUNDLE_GENERATION"]
url = (f"https://storage.googleapis.com/storage/v1/b/{bucket}/o/{name}?alt=media&generation={generation}")
req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
digest = hashlib.sha256()
with urllib.request.urlopen(req, timeout=900) as r, open(os.environ["BUNDLE"], "wb") as out:
    while True:
        chunk = r.read(1024 * 1024)
        if not chunk:
            break
        out.write(chunk)
        digest.update(chunk)
if digest.hexdigest() != os.environ["CANARY_BUNDLE_SHA256"]:
    raise SystemExit("bundle SHA-256 mismatch")
PY

echo "=== provisioning $(date -u +%H:%M:%SZ) ==="
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y python3-venv unzip time
mkdir -p "$WORK_DIR" "$OUTPUT_DIR" "$MOUNT_DIR"
unzip -o "$BUNDLE" -d "$WORK_DIR"

OBSERVED_CONFIG_SHA256="$(
  sha256sum "$WORK_DIR/configs/intraday_probability_forecast_adapter_v6_april2025_canary.json" | awk '{print $1}'
)"
OBSERVED_CATALOG_SHA256="$(
  sha256sum "$WORK_DIR/configs/intraday_data_foundation_v1_stations.txt" | awk '{print $1}'
)"
if [ "$OBSERVED_CONFIG_SHA256" != "$CANARY_CONFIG_SHA256" ]; then
  echo "canary config SHA-256 mismatch"; exit 91
fi
if [ "$OBSERVED_CATALOG_SHA256" != "$CANARY_CATALOG_SHA256" ]; then
  echo "station catalog SHA-256 mismatch"; exit 92
fi

# ---- install gcsfuse (read-only zero-copy bucket mount) --------------------
echo "=== installing gcsfuse $(date -u +%H:%M:%SZ) ==="
if ! command -v gcsfuse >/dev/null 2>&1; then
  # Identify Debian/Ubuntu codename
  CODENAME="$(. /etc/os-release && echo "$VERSION_CODENAME")"
  case "$CODENAME" in
    bookworm|bullseye|jammy|noble) ;;
    *) echo "unsupported OS codename $CODENAME"; exit 78 ;;
  esac
  curl -s -o /tmp/gcsfuse.asc "https://packages.cloud.google.com/apt/doc/apt-key.gpg"
  echo "deb https://packages.cloud.google.com/apt gcsfuse-$CODENAME main" \
    > /etc/apt/sources.list.d/gcsfuse.list
  apt-get update
  DEBIAN_FRONTEND=noninteractive apt-get install -y gcsfuse
fi
if ! command -v gcsfuse >/dev/null 2>&1; then
  # gcsfuse unavailable / failed to install -> STOP TRUTHFULLY, never copy.
  echo "gcsfuse is unavailable; refusing to copy raw data. (honest stop)"
  exit 78
fi

# ---- mount the bucket READ-ONLY at the partition root ----------------------
echo "=== mounting gcsfuse (read-only) $(date -u +%H:%M:%SZ) ==="
# --only-dir makes the mount root == $CANARY_BUCKET_PREFIX, so the canary
# config's exact bucket-relative checkpoint roots resolve under $MOUNT_DIR.
# Note: gcsfuse v2+ removed the --readonly flag; the read-only mount is
# expressed as the kernel mount option "-o ro" (zero-copy, no writes allowed).
gcsfuse -o ro --implicit-dirs --only-dir "$CANARY_BUCKET_PREFIX" \
  "$BUCKET" "$MOUNT_DIR"
# Verify the four checkpoint roots are present on the zero-copy view.
for rel in \
  "hrrr-zarr-every-cycle-v1/checkpoints/be3897fb5554cab1f31b0c8e35abc31fe2ef076eb9b7aa0626d08d149746bcc7-34452665627672a201486e87206c6a3ddbf8b9be568eab4efb27b5f645837d4f/hrrr_zarr/runs/2025/04" \
  "hrrr-zarr-supplemental-variables-v1-97944a73/checkpoints/97944a73-7644baf7-0cae249e/runs/2025/04" \
  "gfs-gdex-every-cycle-v1/checkpoints/da3a7bf6d851393939412e1a90b16bc33fa466c1d451b9789bf0b48218d81eb9-3eb7638563f288fc6f593ba727b7400cb0e70abc8916ee0c58fe96154758073c/gfs_gdex/runs/2025/04" \
  "gefs-operational-every-cycle-v1/checkpoints/09d1976437f3f64e59b6f3f25c4385bbab00ee930d2294bcf8f4ae7dd0f40de0-3eb7638563f288fc6f593ba727b7400cb0e70abc8916ee0c58fe96154758073c/gefs_operational/runs/2025/04"; do
  if [ ! -d "$MOUNT_DIR/$rel" ]; then
    echo "checkpoint root missing on mount: $rel"; exit 93
  fi
done
echo "all four April-2025 checkpoint roots verified on the read-only mount"

# Verify the runtime identity can create only inside the derived namespace.
# The denied probe targets a unique, nonexistent object and can never mutate
# source data. A surprising success is a hard failure before the build starts.
printf 'v6 IAM probe %s\n' "$ATTEMPT_ID" > "$WORK_DIR/iam-probe.txt"
DENIED_URI="gs://$BUCKET/intraday-data-foundation-v1/iam-denial-probes/$ATTEMPT_ID.txt"
ALLOWED_URI="gs://$BUCKET/$CANARY_OUTPUT_PREFIX/iam-create-probe.txt"
set +e
gcloud storage cp "$WORK_DIR/iam-probe.txt" "$DENIED_URI" \
  > "$WORK_DIR/iam-denied.stdout" 2>&1
DENIED_RC=$?
set -e
if [ "$DENIED_RC" -eq 0 ]; then
  echo "runtime identity unexpectedly wrote outside the derived namespace"
  exit 96
fi
gcloud storage cp "$WORK_DIR/iam-probe.txt" "$ALLOWED_URI"
python3 - "$DENIED_URI" "$ALLOWED_URI" "$DENIED_RC" "$IAM_VERIFICATION" <<'PY'
import json
import sys

record = {
    "schema_version": 1,
    "forbidden_raw_write_uri": sys.argv[1],
    "allowed_derived_write_uri": sys.argv[2],
    "forbidden_raw_write_return_code": int(sys.argv[3]),
    "forbidden_raw_write_denied": int(sys.argv[3]) != 0,
    "allowed_derived_write_succeeded": True,
}
with open(sys.argv[4], "w", encoding="ascii") as handle:
    json.dump(record, handle, indent=2, sort_keys=True)
    handle.write("\n")
PY

CANARY_CFG="$WORK_DIR/configs/intraday_probability_forecast_adapter_v6_april2025_canary.json"
python3 -m venv "$VENV"
"$VENV/bin/pip" install --disable-pip-version-check --quiet \
  pyyaml 2>/dev/null || true   # V6 builder is stdlib-only; nothing heavy needed

# ---- resource tracking ------------------------------------------------------
: > "$COMMANDS_PATH"
record_cmd() { echo "\$ $*" >> "$COMMANDS_PATH"; }

df_before="$(df -B1 -P "$WORK_DIR" | awk 'NR==2{print $4}')"
ram_before="$(grep MemTotal /proc/meminfo | awk '{print $2}')"

# ---- 1) real build against the read-only mount -----------------------------
BUILD_CMD=( "$VENV/bin/python" \
  "$WORK_DIR/scripts/research/build_intraday_probability_forecast_adapter_v6.py" \
  --config "$CANARY_CFG" \
  --raw-root "$MOUNT_DIR" \
  --output "$OUTPUT_DIR" \
  --stations "$CANARY_STATIONS_COMMA" \
  --start-local-date "$CANARY_START" \
  --end-local-date "$CANARY_END" \
  --verbose )
record_cmd "${BUILD_CMD[@]}"
echo "=== building April 2025 canary $(date -u +%H:%M:%SZ) ==="
/usr/bin/time -v "${BUILD_CMD[@]}" > "$WORK_DIR/build_stdout.json" 2> "$WORK_DIR/time_build.txt"
BUILD_RC=$?
record_cmd "[build rc=$BUILD_RC]"
if [ "$BUILD_RC" -ne 0 ]; then
  echo "canary build FAILED rc=$BUILD_RC"; exit 1
fi

# The builder atomically publishes a coverage_manifest.json into the active
# generation dir (see publish_generation). That manifest is AUTHORITATIVE and
# is written by the same code path that assembled the manifest in memory, so
# we source metrics from it directly. (The builder's stdout mirror may be
# block-buffered/empty under time -v in the cloud; the published artifact is
# the ground truth and is what the validator and metrics operate on.)
GEN_ID="$(cat "$OUTPUT_DIR/CURRENT" 2>/dev/null || true)"
if [ -z "$GEN_ID" ]; then
  echo "no CURRENT generation published by build"; exit 1
fi
COVERAGE_MANIFEST="$OUTPUT_DIR/generations/$GEN_ID/coverage_manifest.json"
if [ ! -s "$COVERAGE_MANIFEST" ]; then
  echo "published coverage_manifest.json missing or empty: $COVERAGE_MANIFEST"
  exit 1
fi

# ---- 2) independent generic validation + no-op resume (black-box) ----------
VAL_CMD=( "$VENV/bin/python" \
  "$WORK_DIR/scripts/research/validate_intraday_probability_forecast_adapter_v6.py" \
  --config "$CANARY_CFG" \
  --raw-root "$MOUNT_DIR" \
  --output "$OUTPUT_DIR" \
  --stations "$CANARY_STATIONS_COMMA" \
  --start-local-date "$CANARY_START" \
  --end-local-date "$CANARY_END" \
  --run-resume )
record_cmd "${VAL_CMD[@]}"
echo "=== validating April 2025 canary (independent) $(date -u +%H:%M:%SZ) ==="
"${VAL_CMD[@]}" > "$WORK_DIR/validation_result_april2025.json" 2> "$WORK_DIR/val_stderr.txt"
VAL_RC=$?
record_cmd "[validator rc=$VAL_RC]"
VALIDATION_RESULT="$WORK_DIR/validation_result_april2025.json"

# ---- 3) failed-build atomicity probe (live, read-only, fresh output dir) ---
PROBE_OUT="$WORK_DIR/probe_fail_out"
mkdir -p "$PROBE_OUT"
# A config whose one source root is a nonexistent checkpoint path -> must fail
# closed and publish nothing, proving atomicity without touching the good gen.
python3 - "$CANARY_CFG" "$WORK_DIR/probe_config.json" <<'PY'
import json, sys
cfg = json.load(open(sys.argv[1], encoding="utf-8"))
# point hrrr_temp at a nonexistent bucket-relative root
cfg["source_roots"]["hrrr_temp_v1"]["root_relative"] = (
    "hrrr-zarr-every-cycle-v1/checkpoints/nonexistent-deliberate/hrrr_zarr")
json.dump(cfg, open(sys.argv[2], "w", encoding="utf-8"), indent=2, sort_keys=True)
PY
PROBE_CMD=( "$VENV/bin/python" \
  "$WORK_DIR/scripts/research/build_intraday_probability_forecast_adapter_v6.py" \
  --config "$WORK_DIR/probe_config.json" \
  --raw-root "$MOUNT_DIR" \
  --output "$PROBE_OUT" \
  --stations "$CANARY_STATIONS_COMMA" \
  --start-local-date "$CANARY_START" \
  --end-local-date "$CANARY_END" )
record_cmd "${PROBE_CMD[@]}"
set +e
"${PROBE_CMD[@]}" > "$WORK_DIR/probe_stdout.txt" 2>&1
PROBE_RC=$?
set -e
record_cmd "[failed-build probe rc=$PROBE_RC]"
# Atomicity: fresh probe output must contain no published generation / CURRENT
if [ -e "$PROBE_OUT/CURRENT" ]; then
  echo "failed-build probe unexpectedly published a generation"; exit 94
fi
python3 - "$PROBE_RC" "$PROBE_OUT" "$WORK_DIR/failed_atomicity_probe.json" <<'PY'
import json, os, sys
published = os.path.exists(os.path.join(sys.argv[2], "CURRENT"))
rc = int(sys.argv[1])
obj = {
    "schema_version": 1,
    "probe_type": "failed_build_atomicity",
    "launcher_rc": rc,
    "published_generation": published,
    "atomic": (rc != 0 and not published),
    "note": "A build whose required HRRR root resolves to a nonexistent checkpoint path must exit nonzero and publish nothing (fail-closed atomicity).",
}
json.dump(obj, open(sys.argv[3], "w", encoding="utf-8"), indent=2, sort_keys=True)
PY
_FAIL_ATOMICITY="$WORK_DIR/failed_atomicity_probe.json"

# ---- metrics ----------------------------------------------------------------
df_after="$(df -B1 -P "$WORK_DIR" | awk 'NR==2{print $4}')"
ram_after="$(grep MemTotal /proc/meminfo | awk '{print $2}')"
python3 - "$COVERAGE_MANIFEST" "$WORK_DIR/validation_result_april2025.json" \
  "$WORK_DIR/time_build.txt" "$df_before" "$df_after" "$ram_before" "$ram_after" \
  "$METRICS_PATH" <<'PY'
import json, os, re, sys
cov = json.load(open(sys.argv[1], encoding="utf-8"))
val = json.load(open(sys.argv[2], encoding="utf-8"))
t = open(sys.argv[3], encoding="utf-8").read()
def grab(pat):
    m = re.search(pat, t)
    return m.group(1) if m else None
metrics = {
    "schema_version": 1,
    "runtime_seconds": cov.get("runtime_seconds"),
    "output_rows": cov.get("counts", {}).get("total_rows"),
    "output_rows_by_model": cov.get("counts", {}).get("by_model"),
    "output_rows_by_month": cov.get("counts", {}).get("by_month"),
    "bytes_read_payload": cov.get("bytes_read_payload"),
    "bytes_written": cov.get("bytes_written"),
    "shard_count": len(cov.get("shards", {})),
    "shard_hashes": {rel: s.get("sha256") for rel, s in cov.get("shards", {}).items()},
    "lineage_shard_hashes": cov.get("lineage_shards"),
    "peak_open_shards": cov.get("peak_open_shards"),
    "peak_in_memory_keys": cov.get("peak_in_memory_keys"),
    "inventory_db_rows": cov.get("inventory_db_rows"),
    "partition_source_discovery": cov.get("partition_source_discovery"),
    "accepted_source_gaps": cov.get("accepted_source_gaps"),
    "gefs_era_cycles": len(cov.get("gefs_era", {})),
    "max_rss_kb_timev": grab(r"Maximum resident set size \(kbytes\): (\d+)"),
    "elapsed_time_timev": grab(r"Elapsed \(wall clock\) time \(h:mm:ss or m:ss\): (.*)"),
    "voluntary_context_switches": grab(r"Voluntary context switches: (\d+)"),
    "involuntary_context_switches": grab(r"Involuntary context switches: (\d+)"),
    "page_faults_major": grab(r"Major \(requiring I/O\) page faults: (\d+)"),
    "page_faults_minor": grab(r"Minor \(reclaiming a frame\) page faults: (\d+)"),
    "file_system_inputs": grab(r"File system inputs: (\d+)"),
    "file_system_outputs": grab(r"File system outputs: (\d+)"),
    "peak_workdir_free_bytes_before": int(sys.argv[4]),
    "peak_workdir_free_bytes_after": int(sys.argv[5]),
    "mem_total_kb_before": int(sys.argv[6]),
    "mem_total_kb_after": int(sys.argv[7]),
    "validator_status": val.get("status"),
    "validator_error_count": val.get("error_count"),
    "validator_stream_rows": val.get("stream_rows"),
    "validator_model_counts": val.get("model_counts"),
}
json.dump(metrics, open(sys.argv[8], "w", encoding="utf-8"), indent=2, sort_keys=True)
PY

# ---- assemble report --------------------------------------------------------
{
  echo "# April 2025 Multi-Station Canary — V6 Forecast Adapter (read-only cloud)"
  echo ""
  echo "Run details generated by the read-only gcsfuse canary runner are captured"
  echo "in metrics.json, exact-commands.txt, run-status.json, validation_result_april2025.json,"
  echo "and the deterministic shard hashes in coverage_manifest.json (all uploaded to"
  echo "gs://$BUCKET/$CANARY_OUTPUT_PREFIX/)."
} > "$WORK_DIR/APRIL_2025_MULTI_STATION_CANARY.md"

# mark success; finish() will upload canonical output + shutdown
echo "=== canary run complete (build OK, validator $(python3 -c "import json;print(json.load(open('$WORK_DIR/validation_result_april2025.json'))['status'])")), shutting down ==="
exit 0
