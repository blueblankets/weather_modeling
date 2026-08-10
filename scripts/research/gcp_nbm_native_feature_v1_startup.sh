#!/usr/bin/env bash
# Pinned, resumable GCE startup runner for the NOAA-native NBM feature screen.
set -Eeuo pipefail

LOG_PATH=/var/log/nbm-native-feature-v1.log
mkdir -p "$(dirname "$LOG_PATH")"
exec >>"$LOG_PATH" 2>&1

checkpoint_pid=""
BUCKET=""
ATTEMPT_PREFIX=""
CHECKPOINT_PREFIX=""
WORK_DIR=""
STATE_DIR=""
RUN_OUTCOME="infrastructure_failure"
FAILED_STAGE="startup"
FAILED_COMMAND=""
FAILED_LINE=""
evaluation_status=99
nbm_katl_status=99
nbm_kden_status=99
nbm_klax_status=99
comparator_status=99
lcd_status=99
merge_status=99
recheck_status=99
artifact_upload_status=99

metadata() {
  curl --fail --silent --show-error -H 'Metadata-Flavor: Google' \
    "http://metadata.google.internal/computeMetadata/v1/instance/attributes/$1"
}

checkpoint_once() {
  [ -n "$BUCKET" ] && [ -n "$CHECKPOINT_PREFIX" ] && [ -d "$STATE_DIR" ] || return 0
  local lock_dir="$WORK_DIR/.checkpoint-lock"
  if ! mkdir "$lock_dir" 2>/dev/null; then
    return 0
  fi
  local snapshot="$WORK_DIR/checkpoint-snapshot"
  export STATE_DIR snapshot
  local status=0
  "$VENV/bin/python" - <<'PY_CHECKPOINT' || status=$?
import json
import os
import shutil
import tempfile
from pathlib import Path

source = Path(os.environ["STATE_DIR"]).resolve()
snapshot = Path(os.environ["snapshot"]).resolve()
work = Path(os.environ["WORK_DIR"]).resolve()
if (
    source == snapshot
    or work not in source.parents
    or work not in snapshot.parents
):
    raise SystemExit("checkpoint paths must be distinct children of the work directory")
snapshot.mkdir(parents=True, exist_ok=True)

for path in sorted(source.rglob("*")):
    if not path.is_file() or path.is_symlink():
        continue
    relative = path.relative_to(source)
    destination = snapshot / relative
    destination.parent.mkdir(parents=True, exist_ok=True)
    before = path.stat()
    payload = path.read_bytes()
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        continue
    if path.suffix == ".jsonl":
        if payload and not payload.endswith(b"\n"):
            continue
        try:
            for line in payload.splitlines():
                if line.strip():
                    json.loads(line)
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
    descriptor, temporary = tempfile.mkstemp(
        prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent
    )
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, destination)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise
PY_CHECKPOINT
  if [ "$status" -eq 0 ]; then
    gcloud storage rsync --recursive \
      "$snapshot" "gs://$BUCKET/$CHECKPOINT_PREFIX" || status=$?
  fi
  rmdir "$lock_dir" 2>/dev/null || true
  return "$status"
}

immutable_upload_file() {
  local source="$1"
  local destination="$2"
  [ -f "$source" ] || return 0
  gcloud storage cp --if-generation-match=0 \
    "$source" "gs://$BUCKET/$ATTEMPT_PREFIX/$destination"
}

immutable_upload_dir() {
  local source="$1"
  local destination="$2"
  [ -d "$source" ] || return 0
  local path relative status=0
  while IFS= read -r -d '' path; do
    relative="${path#"$source"/}"
    gcloud storage cp --if-generation-match=0 \
      "$path" "gs://$BUCKET/$ATTEMPT_PREFIX/$destination/$relative" || status=$?
  done < <(find "$source" -type f -print0 | sort -z)
  return "$status"
}

write_run_status() {
  local process_status="$1"
  export ATTEMPT_ID BUNDLE_OBJECT BUNDLE_GENERATION BUNDLE_SHA256
  export RUNNER_SHA256 SELF_SHA256 EXPECTED_CONFIG_SHA256 RUN_OUTCOME
  export FAILED_STAGE FAILED_COMMAND FAILED_LINE process_status
  export evaluation_status nbm_katl_status nbm_kden_status nbm_klax_status
  export comparator_status lcd_status merge_status recheck_status
  export artifact_upload_status
  "$STATUS_PYTHON" - <<'PY_STATUS'
import json
import os
from datetime import datetime, timezone
from pathlib import Path

payload = {
    "schema_version": 1,
    "attempt_id": os.environ["ATTEMPT_ID"],
    "finished_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    "outcome": os.environ["RUN_OUTCOME"],
    "process_status": int(os.environ["process_status"]),
    "failed_stage": os.environ["FAILED_STAGE"],
    "failed_command": os.environ["FAILED_COMMAND"],
    "failed_line": os.environ["FAILED_LINE"],
    "experiment_config_sha256": os.environ["EXPECTED_CONFIG_SHA256"],
    "bundle": {
        "object": os.environ["BUNDLE_OBJECT"],
        "generation": os.environ["BUNDLE_GENERATION"],
        "sha256": os.environ["BUNDLE_SHA256"],
    },
    "runner_raw_sha256": os.environ["SELF_SHA256"],
    "expected_runner_raw_sha256": os.environ["RUNNER_SHA256"],
    "statuses": {
        "nbm_KATL": int(os.environ["nbm_katl_status"]),
        "nbm_KDEN": int(os.environ["nbm_kden_status"]),
        "nbm_KLAX": int(os.environ["nbm_klax_status"]),
        "comparators": int(os.environ["comparator_status"]),
        "ncei_lcd": int(os.environ["lcd_status"]),
        "nbm_merge": int(os.environ["merge_status"]),
        "source_recheck": int(os.environ["recheck_status"]),
        "evaluation": int(os.environ["evaluation_status"]),
        "artifact_upload": int(os.environ["artifact_upload_status"]),
    },
}
status_path = Path(os.environ["WORK_DIR"]) / "nbm-native-feature-v1-run-status.json"
status_path.write_text(
    json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="ascii"
)
PY_STATUS
}

finalize() {
  local process_status=$?
  trap - EXIT ERR
  set +e
  if [ -n "$checkpoint_pid" ]; then
    kill "$checkpoint_pid" 2>/dev/null
    wait "$checkpoint_pid" 2>/dev/null
    checkpoint_pid=""
  fi
  STATUS_PYTHON=""
  if [ -n "${PYTHON_BIN:-}" ] && [ -x "$PYTHON_BIN" ]; then
    STATUS_PYTHON="$PYTHON_BIN"
  elif command -v python3 >/dev/null 2>&1; then
    STATUS_PYTHON="$(command -v python3)"
  fi
  export STATUS_PYTHON
  if [ -n "$WORK_DIR" ] && [ -n "$STATUS_PYTHON" ]; then
    if [ -n "${PYTHON_BIN:-}" ] && [ -x "$PYTHON_BIN" ]; then
      checkpoint_once
    fi
    if [ -n "$BUCKET" ] && [ -n "$ATTEMPT_PREFIX" ]; then
      upload_status=0
      immutable_upload_dir "$STATE_DIR" data || upload_status=$?
      immutable_upload_dir \
        "$WORK_DIR/materialized-configs" materialized-configs || upload_status=$?
      immutable_upload_dir "$WORK_DIR/manifests" manifests || upload_status=$?
      immutable_upload_dir "$WORK_DIR/reports" reports || upload_status=$?
      immutable_upload_file \
        "$POLICY" configs/nbm_native_feature_v1.json || upload_status=$?
      immutable_upload_file "$0" runner/startup-executed.sh || upload_status=$?
      immutable_upload_file \
        "$WORK_DIR/scripts/research/gcp_nbm_native_feature_v1_startup.sh" \
        runner/startup-from-bundle.sh || upload_status=$?
      immutable_upload_file \
        "$LOG_PATH" nbm-native-feature-v1.log || upload_status=$?
      artifact_upload_status="$upload_status"
      if [ "$artifact_upload_status" -ne 0 ] && [ "$process_status" -eq 0 ]; then
        process_status=97
        RUN_OUTCOME="infrastructure_failure"
        FAILED_STAGE="artifact_upload"
      fi
      write_run_status "$process_status"
      immutable_upload_file \
        "$WORK_DIR/nbm-native-feature-v1-run-status.json" \
        nbm-native-feature-v1-run-status.json || process_status=98
    else
      artifact_upload_status=98
      write_run_status "$process_status"
    fi
  fi
  shutdown -h now
  exit "$process_status"
}

trap 'FAILED_COMMAND=$BASH_COMMAND; FAILED_LINE=$LINENO' ERR
trap finalize EXIT

FAILED_STAGE="metadata"
BUCKET="$(metadata NBM_V1_BUCKET)"
BUNDLE_OBJECT="$(metadata NBM_V1_BUNDLE_OBJECT)"
BUNDLE_GENERATION="$(metadata NBM_V1_BUNDLE_GENERATION)"
BUNDLE_SHA256="$(metadata NBM_V1_BUNDLE_SHA256)"
RUNNER_SHA256="$(metadata NBM_V1_RUNNER_RAW_SHA256)"
EXPECTED_CONFIG_SHA256="$(metadata NBM_V1_EXPERIMENT_CONFIG_SHA256)"
HASH_PATTERN='^[0-9a-f]{64}$'
if [[ ! "$BUNDLE_GENERATION" =~ ^[0-9]+$ ]]; then
  echo "bundle generation metadata must be numeric"
  exit 90
fi
for digest in "$BUNDLE_SHA256" "$RUNNER_SHA256" "$EXPECTED_CONFIG_SHA256"; do
  if [[ ! "$digest" =~ $HASH_PATTERN ]]; then
    echo "metadata contains a malformed SHA-256"
    exit 90
  fi
done

SELF_SHA256="$(sha256sum "$0" | awk '{print $1}')"
if [ "$SELF_SHA256" != "$RUNNER_SHA256" ]; then
  echo "startup runner raw SHA-256 mismatch"
  exit 90
fi

ATTEMPT_ID="$(date -u +%Y%m%dT%H%M%SZ)-$(hostname)"
ROOT_PREFIX="nbm-native-feature-v1"
ATTEMPT_PREFIX="$ROOT_PREFIX/attempts/$ATTEMPT_ID/results"
CHECKPOINT_PREFIX="$ROOT_PREFIX/checkpoints/$EXPECTED_CONFIG_SHA256"
WORK_DIR="/opt/nbm-native-feature-v1/$ATTEMPT_ID"
STATE_DIR="$WORK_DIR/state"
BUNDLE_PATH="/tmp/nbm-native-feature-v1-bundle.zip"
VENV="$WORK_DIR/.venv"
POLICY="$WORK_DIR/configs/nbm_native_feature_v1.json"
PYTHON_BIN="$VENV/bin/python"
mkdir -p "$WORK_DIR" "$STATE_DIR"
export WORK_DIR

FAILED_STAGE="bundle_download"
export BUNDLE_PATH BUCKET BUNDLE_OBJECT BUNDLE_GENERATION BUNDLE_SHA256
python3 - <<'PY_BUNDLE'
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
metadata_request = urllib.request.Request(
    f"{base}?generation={generation}", headers=headers
)
with urllib.request.urlopen(metadata_request, timeout=60) as response:
    metadata = json.load(response)
if str(metadata.get("generation")) != generation:
    raise SystemExit("GCS bundle generation mismatch")

media_request = urllib.request.Request(
    f"{base}?alt=media&generation={generation}", headers=headers
)
digest = hashlib.sha256()
with urllib.request.urlopen(media_request, timeout=600) as response, open(
    os.environ["BUNDLE_PATH"], "wb"
) as output:
    while chunk := response.read(1024 * 1024):
        output.write(chunk)
        digest.update(chunk)
observed = digest.hexdigest()
if observed != os.environ["BUNDLE_SHA256"]:
    raise SystemExit(
        f"bundle SHA-256 mismatch: expected={os.environ['BUNDLE_SHA256']} "
        f"observed={observed}"
    )
PY_BUNDLE

FAILED_STAGE="bundle_extract"
export BUNDLE_PATH
python3 - <<'PY_EXTRACT'
import os
import zipfile
from pathlib import Path

destination = Path(os.environ["WORK_DIR"]).resolve()
with zipfile.ZipFile(os.environ["BUNDLE_PATH"]) as archive:
    for member in archive.infolist():
        target = (destination / member.filename).resolve()
        if target != destination and destination not in target.parents:
            raise SystemExit(f"unsafe bundle member: {member.filename}")
    archive.extractall(destination)
PY_EXTRACT

FAILED_STAGE="bundle_lineage_verification"
export POLICY RUNNER_SHA256 EXPECTED_CONFIG_SHA256
python3 - <<'PY_VERIFY'
import hashlib
import json
import os
import re
from pathlib import Path

work = Path(os.environ["WORK_DIR"]).resolve()
policy_path = Path(os.environ["POLICY"]).resolve()
if work not in policy_path.parents:
    raise SystemExit("experiment config escaped extracted work directory")
config_bytes = policy_path.read_bytes()
config_sha = hashlib.sha256(config_bytes).hexdigest()
if config_sha != os.environ["EXPECTED_CONFIG_SHA256"]:
    raise SystemExit(
        f"experiment config SHA-256 mismatch: {config_sha} != "
        f"{os.environ['EXPECTED_CONFIG_SHA256']}"
    )
config = json.loads(config_bytes)
locked = config.get("immutable_input_hashes_sha256")
if not isinstance(locked, dict) or not locked:
    raise SystemExit("experiment config lacks immutable input hashes")
for relative, expected in sorted(locked.items()):
    if expected in (None, ""):
        continue
    if not isinstance(relative, str) or not re.fullmatch(r"[0-9a-f]{64}", str(expected)):
        raise SystemExit(f"malformed immutable input hash: {relative!r}")
    path = (work / relative).resolve()
    if work not in path.parents or not path.is_file():
        raise SystemExit(f"missing or unsafe immutable input: {relative}")
    observed = hashlib.sha256(path.read_bytes()).hexdigest()
    if observed != expected:
        raise SystemExit(
            f"immutable input SHA-256 mismatch for {relative}: "
            f"{observed} != {expected}"
        )
runner = work / "scripts/research/gcp_nbm_native_feature_v1_startup.sh"
if hashlib.sha256(runner.read_bytes()).hexdigest() != os.environ["RUNNER_SHA256"]:
    raise SystemExit("bundled runner does not match raw startup runner pin")
PY_VERIFY

FAILED_STAGE="dependencies"
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y python3-venv libeccodes0
python3 -m venv "$VENV"
"$VENV/bin/pip" install --disable-pip-version-check \
  numpy==2.2.6 \
  pandas==2.3.3 \
  requests==2.34.2 \
  scikit-learn==1.7.2 \
  xarray==2025.6.1 \
  cfgrib==0.9.15.1 \
  eccodes==2.47.0

FAILED_STAGE="materialize_configs"
MATERIALIZED_CONFIG_DIR="$WORK_DIR/materialized-configs"
MANIFEST_DIR="$WORK_DIR/manifests"
NBM_DIR="$STATE_DIR/nbm"
COMPARATOR_DIR="$STATE_DIR/comparators"
LCD_DIR="$STATE_DIR/ncei-lcd"
REPORT_DIR="$WORK_DIR/reports/research/nbm_native_feature"
mkdir -p \
  "$MATERIALIZED_CONFIG_DIR" "$MANIFEST_DIR" "$NBM_DIR" \
  "$COMPARATOR_DIR" "$LCD_DIR" "$REPORT_DIR"
export MATERIALIZED_CONFIG_DIR MANIFEST_DIR
"$PYTHON_BIN" - <<'PY_MATERIALIZE'
import hashlib
import json
import os
from pathlib import Path

policy_path = Path(os.environ["POLICY"])
output_dir = Path(os.environ["MATERIALIZED_CONFIG_DIR"])
manifest_path = Path(os.environ["MANIFEST_DIR"]) / "materialized-configs.json"
policy = json.loads(policy_path.read_text(encoding="utf-8"))
embedded = policy.get("nbm_collector_configs")
expected_stations = ("KATL", "KDEN", "KLAX")
if not isinstance(embedded, dict) or tuple(sorted(embedded)) != expected_stations:
    raise SystemExit("expected exactly three embedded NBM collector configs")
files = {}
for station in expected_stations:
    config = embedded[station]
    if not isinstance(config, dict) or tuple(sorted(config.get("stations", {}))) != (
        station,
    ):
        raise SystemExit(f"embedded collector config station mismatch: {station}")
    payload = (
        json.dumps(config, indent=2, sort_keys=True, ensure_ascii=True) + "\n"
    ).encode("ascii")
    path = output_dir / f"nbm-{station.lower()}.json"
    path.write_bytes(payload)
    files[station] = {
        "path": str(path.resolve()),
        "sha256": hashlib.sha256(payload).hexdigest(),
    }
manifest_path.write_text(
    json.dumps(
        {
            "schema_version": 1,
            "experiment_config_sha256": os.environ["EXPECTED_CONFIG_SHA256"],
            "files": files,
        },
        indent=2,
        sort_keys=True,
    )
    + "\n",
    encoding="ascii",
)
PY_MATERIALIZE

FAILED_STAGE="checkpoint_restore"
if gcloud storage ls "gs://$BUCKET/$CHECKPOINT_PREFIX/**" >/dev/null 2>&1; then
  gcloud storage rsync --recursive \
    "gs://$BUCKET/$CHECKPOINT_PREFIX" "$STATE_DIR"
fi

(
  while true; do
    checkpoint_once || echo "periodic checkpoint failed"
    sleep 900
  done
) &
checkpoint_pid=$!

run_nbm_station() {
  local station="$1"
  local lower="${station,,}"
  local config="$MATERIALIZED_CONFIG_DIR/nbm-$lower.json"
  local output="$NBM_DIR/nbm-$lower.jsonl"
  local errors="$NBM_DIR/nbm-$lower.errors.jsonl"
  local collector="$WORK_DIR/scripts/research/collect_nbm_native_t24.py"
  local attempt command_status check_status completion delay
  for attempt in 1 2 3 4 5 6; do
    echo "NBM $station collection pass $attempt"
    if "$PYTHON_BIN" "$collector" \
        --config "$config" \
        --output "$output" \
        --errors "$errors" \
        --experiment-config-sha256 "$EXPECTED_CONFIG_SHA256"; then
      command_status=0
    else
      command_status=$?
    fi
    if [ "$command_status" -ne 0 ] && [ "$command_status" -ne 2 ]; then
      return "$command_status"
    fi
    if completion="$("$PYTHON_BIN" - "$config" "$output" \
        "$EXPECTED_CONFIG_SHA256" "$collector" <<'PY_NBM_COMPLETE'
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

config_path = Path(sys.argv[1])
output_path = Path(sys.argv[2])
experiment_sha = sys.argv[3]
collector_path = Path(sys.argv[4])
config_bytes = config_path.read_bytes()
config_sha = hashlib.sha256(config_bytes).hexdigest()
collector_sha = hashlib.sha256(collector_path.read_bytes()).hexdigest()
config = json.loads(config_bytes)

def normalize(value):
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("naive timestamp")
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")

expected = set()
for station in sorted(config["stations"]):
    for job in config["jobs"]:
        cycle = normalize(job["cycle_utc"])
        for forecast_hour in job["forecast_hours"]:
            expected.add((station, cycle, int(forecast_hour)))

if not output_path.is_file():
    print("incomplete")
    raise SystemExit(0)
seen = {}
with output_path.open(encoding="utf-8") as handle:
    for line_number, line in enumerate(handle, start=1):
        if not line.strip():
            continue
        row = json.loads(line)
        key = (
            str(row.get("station", "")).upper(),
            normalize(row.get("model_cycle_utc")),
            int(row.get("forecast_hour")),
        )
        if key not in expected:
            raise SystemExit(f"unscheduled row at {output_path}:{line_number}")
        if key in seen:
            prior = json.dumps(seen[key], sort_keys=True, separators=(",", ":"))
            current = json.dumps(row, sort_keys=True, separators=(",", ":"))
            kind = "duplicate" if prior == current else "conflict"
            raise SystemExit(f"{kind} row at {output_path}:{line_number}")
        if row.get("status") != "ok" or row.get("model_key") != "nbm_core_v4":
            raise SystemExit(f"invalid terminal row at {output_path}:{line_number}")
        if row.get("collection_config_sha256") != config_sha:
            raise SystemExit(f"collection config lineage mismatch at line {line_number}")
        if row.get("collector_sha256") != collector_sha:
            raise SystemExit(f"collector lineage mismatch at line {line_number}")
        if row.get("experiment_config_sha256") != experiment_sha:
            raise SystemExit(f"experiment lineage mismatch at line {line_number}")
        seen[key] = row
print("complete" if set(seen) == expected else "incomplete")
PY_NBM_COMPLETE
)"; then
      check_status=0
    else
      check_status=$?
    fi
    if [ "$check_status" -ne 0 ]; then
      return 91
    fi
    if [ "$completion" = "complete" ]; then
      return 0
    fi
    checkpoint_once || true
    delay=$((60 * (2 ** (attempt - 1))))
    if [ "$delay" -gt 900 ]; then
      delay=900
    fi
    sleep "$delay"
  done
  return 2
}

run_manifest_collector() {
  local kind="$1"
  local manifest="$2"
  shift 2
  local attempt command_status terminal check_status delay
  for attempt in 1 2 3 4 5 6; do
    echo "$kind collection pass $attempt"
    if "$@"; then
      command_status=0
    else
      command_status=$?
    fi
    if [ "$command_status" -ne 0 ] && [ "$command_status" -ne 2 ]; then
      return "$command_status"
    fi
    if terminal="$("$PYTHON_BIN" - "$kind" "$manifest" <<'PY_MANIFEST_TERMINAL'
import json
import sys
from pathlib import Path

kind = sys.argv[1]
path = Path(sys.argv[2])
if not path.is_file():
    print("incomplete")
    raise SystemExit(0)
manifest = json.loads(path.read_text(encoding="utf-8"))
if kind == "comparators":
    print(
        "terminal"
        if manifest.get("status") in {"complete", "complete_with_exclusions"}
        else "incomplete"
    )
elif kind == "ncei-lcd":
    print("terminal" if manifest.get("complete") is True else "incomplete")
else:
    raise SystemExit("unknown manifest kind")
PY_MANIFEST_TERMINAL
)"; then
      check_status=0
    else
      check_status=$?
    fi
    if [ "$check_status" -ne 0 ]; then
      return 91
    fi
    if [ "$terminal" = "terminal" ]; then
      return 0
    fi
    checkpoint_once || true
    delay=$((60 * (2 ** (attempt - 1))))
    if [ "$delay" -gt 900 ]; then
      delay=900
    fi
    sleep "$delay"
  done
  return 2
}

FAILED_STAGE="nbm_KATL"
if run_nbm_station KATL; then
  nbm_katl_status=0
else
  nbm_katl_status=$?
fi
[ "$nbm_katl_status" -eq 0 ]

FAILED_STAGE="nbm_KDEN"
if run_nbm_station KDEN; then
  nbm_kden_status=0
else
  nbm_kden_status=$?
fi
[ "$nbm_kden_status" -eq 0 ]

FAILED_STAGE="nbm_KLAX"
if run_nbm_station KLAX; then
  nbm_klax_status=0
else
  nbm_klax_status=$?
fi
[ "$nbm_klax_status" -eq 0 ]

FAILED_STAGE="comparators"
COMPARATOR_JSONL="$COMPARATOR_DIR/noaa-native-comparators.terminal.jsonl"
COMPARATOR_EVENTS="$COMPARATOR_DIR/noaa-native-comparators.failures.jsonl"
COMPARATOR_MANIFEST="$COMPARATOR_DIR/noaa-native-comparators.manifest.json"
if run_manifest_collector comparators "$COMPARATOR_MANIFEST" \
    "$PYTHON_BIN" \
    "$WORK_DIR/scripts/research/collect_noaa_native_feature_comparators.py" \
    --config "$POLICY" \
    --output "$COMPARATOR_JSONL" \
    --events "$COMPARATOR_EVENTS" \
    --manifest "$COMPARATOR_MANIFEST" \
    --expected-config-sha256 "$EXPECTED_CONFIG_SHA256" \
    --workers 16; then
  comparator_status=0
else
  comparator_status=$?
fi
[ "$comparator_status" -eq 0 ]

FAILED_STAGE="ncei_lcd"
LCD_MANIFEST="$LCD_DIR/ncei_lcd_daily_max_manifest.json"
LCD_TARGETS="$LCD_DIR/ncei_lcd_daily_max_targets.jsonl"
if run_manifest_collector ncei-lcd "$LCD_MANIFEST" \
    "$PYTHON_BIN" \
    "$WORK_DIR/scripts/research/collect_ncei_lcd_daily_max.py" \
    --config "$POLICY" \
    --output-dir "$LCD_DIR" \
    --expected-config-sha256 "$EXPECTED_CONFIG_SHA256"; then
  lcd_status=0
else
  lcd_status=$?
fi
[ "$lcd_status" -eq 0 ]

FAILED_STAGE="nbm_merge"
MERGED_NBM="$STATE_DIR/nbm-native-feature-v1.merged.jsonl"
MERGE_MANIFEST="$MANIFEST_DIR/nbm-merge-manifest.json"
export NBM_DIR MERGED_NBM MERGE_MANIFEST
if "$PYTHON_BIN" - <<'PY_MERGE'
import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

policy_path = Path(os.environ["POLICY"])
config_dir = Path(os.environ["MATERIALIZED_CONFIG_DIR"])
nbm_dir = Path(os.environ["NBM_DIR"])
output_path = Path(os.environ["MERGED_NBM"])
manifest_path = Path(os.environ["MERGE_MANIFEST"])
experiment_sha = os.environ["EXPECTED_CONFIG_SHA256"]
policy = json.loads(policy_path.read_text(encoding="utf-8"))
expected_collector_sha = policy["immutable_input_hashes_sha256"][
    "scripts/research/collect_nbm_native_t24.py"
]

def normalize(value):
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("naive timestamp")
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")

expected = set()
config_hashes = {}
for station in ("KATL", "KDEN", "KLAX"):
    config_path = config_dir / f"nbm-{station.lower()}.json"
    config_bytes = config_path.read_bytes()
    config_hashes[station] = hashlib.sha256(config_bytes).hexdigest()
    config = json.loads(config_bytes)
    for job in config["jobs"]:
        cycle = normalize(job["cycle_utc"])
        for forecast_hour in job["forecast_hours"]:
            expected.add((station, cycle, int(forecast_hour)))

rows = {}
input_hashes = {}
for station in ("KATL", "KDEN", "KLAX"):
    path = nbm_dir / f"nbm-{station.lower()}.jsonl"
    payload = path.read_bytes()
    input_hashes[str(path.resolve())] = hashlib.sha256(payload).hexdigest()
    for line_number, line in enumerate(payload.splitlines(), start=1):
        row = json.loads(line)
        if not isinstance(row, dict):
            raise SystemExit(f"non-object row at {path}:{line_number}")
        key = (
            str(row.get("station", "")).upper(),
            normalize(row.get("model_cycle_utc")),
            int(row.get("forecast_hour")),
        )
        if key not in expected:
            raise SystemExit(f"unscheduled NBM row at {path}:{line_number}: {key}")
        if key in rows:
            prior = json.dumps(rows[key], sort_keys=True, separators=(",", ":"))
            current = json.dumps(row, sort_keys=True, separators=(",", ":"))
            kind = "duplicate" if prior == current else "conflict"
            raise SystemExit(f"{kind} NBM row at {path}:{line_number}: {key}")
        if row.get("status") != "ok" or row.get("model_key") != "nbm_core_v4":
            raise SystemExit(f"non-ok or wrong-model NBM row at {path}:{line_number}")
        if row.get("experiment_config_sha256") != experiment_sha:
            raise SystemExit(f"experiment lineage mismatch at {path}:{line_number}")
        if row.get("collector_sha256") != expected_collector_sha:
            raise SystemExit(f"collector lineage mismatch at {path}:{line_number}")
        if row.get("collection_config_sha256") != config_hashes[station]:
            raise SystemExit(f"station config lineage mismatch at {path}:{line_number}")
        rows[key] = row
missing = sorted(expected - set(rows))
if missing:
    raise SystemExit(f"NBM merge is incomplete: {len(missing)} scheduled rows missing")

payload = "".join(
    json.dumps(rows[key], sort_keys=True, separators=(",", ":")) + "\n"
    for key in sorted(rows)
).encode("ascii")
output_path.parent.mkdir(parents=True, exist_ok=True)
descriptor, temporary = tempfile.mkstemp(
    prefix=f".{output_path.name}.", suffix=".tmp", dir=output_path.parent
)
with os.fdopen(descriptor, "wb") as handle:
    handle.write(payload)
    handle.flush()
    os.fsync(handle.fileno())
os.replace(temporary, output_path)
manifest = {
    "schema_version": 1,
    "status": "complete",
    "experiment_config_sha256": experiment_sha,
    "collector_sha256": expected_collector_sha,
    "materialized_config_sha256": config_hashes,
    "input_sha256": input_hashes,
    "rows": len(rows),
    "output_path": str(output_path.resolve()),
    "output_sha256": hashlib.sha256(payload).hexdigest(),
}
manifest_path.write_text(
    json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="ascii"
)
PY_MERGE
then
  merge_status=0
else
  merge_status=$?
fi
[ "$merge_status" -eq 0 ]

FAILED_STAGE="evaluator_input_isolation"
EVALUATOR_NATIVE_DIR="$WORK_DIR/evaluator-native-only"
if [ -e "$EVALUATOR_NATIVE_DIR" ]; then
  echo "evaluator native input directory already exists"
  exit 92
fi
mkdir "$EVALUATOR_NATIVE_DIR"
cp "$COMPARATOR_JSONL" "$EVALUATOR_NATIVE_DIR/noaa-native-comparators.terminal.jsonl"
native_file_count="$(find "$EVALUATOR_NATIVE_DIR" -maxdepth 1 -type f | wc -l)"
if [ "$native_file_count" -ne 1 ]; then
  echo "evaluator native directory must contain exactly one terminal JSONL"
  exit 92
fi

# Freeze periodic uploads so the source recheck is the immediately preceding
# operation before the locked, local-only evaluation.
if [ -n "$checkpoint_pid" ]; then
  kill "$checkpoint_pid" 2>/dev/null || true
  wait "$checkpoint_pid" 2>/dev/null || true
  checkpoint_pid=""
fi
checkpoint_once

FAILED_STAGE="source_recheck"
RECHECK_MANIFEST="$MANIFEST_DIR/source-recheck-manifest.json"
if "$PYTHON_BIN" "$WORK_DIR/scripts/research/recheck_nbm_feature_sources.py" \
    --nbm-jsonl "$MERGED_NBM" \
    --comparator-jsonl "$COMPARATOR_JSONL" \
    --output-manifest "$RECHECK_MANIFEST" \
    --expected-config-sha256 "$EXPECTED_CONFIG_SHA256" \
    --workers 16; then
  recheck_status=0
else
  recheck_status=$?
fi
[ "$recheck_status" -eq 0 ]

FAILED_STAGE="evaluation"
if "$PYTHON_BIN" "$WORK_DIR/scripts/research/evaluate_nbm_native_feature.py" \
    --policy "$POLICY" \
    --nbm-jsonl "$MERGED_NBM" \
    --native-dir "$EVALUATOR_NATIVE_DIR" \
    --lcd-targets "$LCD_TARGETS" \
    --source-recheck-manifest "$RECHECK_MANIFEST" \
    --output-dir "$REPORT_DIR"; then
  evaluation_status=0
else
  evaluation_status=$?
fi
if [ "$evaluation_status" -eq 0 ]; then
  RUN_OUTCOME="passed"
elif [ "$evaluation_status" -eq 2 ]; then
  RUN_OUTCOME="falsified"
else
  echo "evaluator failed with infrastructure/status code $evaluation_status"
  exit "$evaluation_status"
fi

FAILED_STAGE=""
FAILED_COMMAND=""
FAILED_LINE=""
exit 0
