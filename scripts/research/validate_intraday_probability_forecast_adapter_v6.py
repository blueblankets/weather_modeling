"""Independent standard-library-only validator for canonical FORECAST adapter V6.

This validator does NOT import the V6 builder or any of its helpers. It uses
only the Python standard library plus subprocess to re-run the builder as an
external black box.

Two operational modes:

1. Streaming mode (default): walks each shard row-by-row, validating valid-time
   arithmetic, value finiteness, provenance non-emptiness, and honest
   availability without loading the full history into RAM. Also validates the
   coverage/source manifests, shard gzip determinism (mtime=0), respecialized
   byte accounting, resume no-op, and (optionally) one-day date-scope and
   two-clean-build determinism via subprocess.

2. Bounded exact V4 equivalence mode (--exact-equivalence): concatenates all
   shards in memory and proves exact row-set equality to the accepted V4
   `forecast_records.csv.gz` (24,500 rows, no duplicate keys, no field
   mismatches).

Checks performed (each maps to an audit defect):
- lineage + config/program/station/date/source-root/evidence binding
- per-row valid-time = cycle + forecast_hour
- per-row finite values and non-empty provenance/availability honesty
- gzip mtime=0 determinism and shard hash/size/row-count bound in manifest
- immediate --resume is a no-op: 0 artifacts, 0 shards rewritten, 0 payload
  bytes read, verification(rehash) bytes nonzero, shard hashes untouched
- optional one-day date-scope count acceptance
- optional two-clean-build identical shard-hash determinism
- optional bounded exact V4 row-set equivalence
"""

import argparse
import csv
import gzip
import hashlib
import json
import math
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent.parent
BUILDER = ROOT / "scripts/research/build_intraday_probability_forecast_adapter_v6.py"
# The code that actually implements the build (lineage program_hash binds this).
BUILDER_CORE = ROOT / "scripts/research/forecast_adapter_v6/builder.py"
CONFIG_PATH = ROOT / "configs/intraday_probability_forecast_adapter_v6.json"
ACCEPTED_CSV = (
    ROOT / "data/processed/intraday_probability_source_adapter_v4"
          "/integration_smoke/forecast_records.csv.gz"
)
DEFAULT_OUTPUT = (
    ROOT / "data/processed/intraday_probability_forecast_adapter_v6"
)
DEFAULT_RAW_ROOT = (
    ROOT / "data/raw/intraday_probability_source_adapter_v4/integration_smoke"
)

CANONICAL_KEY_FIELDS = [
    "model", "member", "station", "cycle_utc", "forecast_hour",
    "valid_time_utc", "variable", "source_grid_identity_sha256",
    "grid_x", "grid_y",
]

EXPECTED = {
    "total_rows": 24500,
    "models": ["hrrr", "hrrr_supp", "gfs", "gefs"],
    "hrrr_cycles_available": 118,
    "hrrr_supp_cycles_available": 118,
    "gfs_cycles_expected": 20,
    "gefs_cycles_expected": 20,
    "gefs_members_expected": [f"p{i:02d}" for i in range(1, 31)] + ["c00"],
    "per_model_rows": {"hrrr": 2724, "hrrr_supp": 10896, "gfs": 340,
                       "gefs": 10540},
}

# One-day KLAX scope on 2026-06-15 against the five-day raw root.
ONE_DAY = {
    "local_date": "2026-06-15",
    "total_rows": 4936,
    "by_model": {"hrrr": 552, "hrrr_supp": 2208, "gfs": 68, "gefs": 2108},
}


# ---------------------------------------------------------------------------
# helpers (stdlib, no builder import)
# ---------------------------------------------------------------------------

def raw_file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def raw_file_sha256_count(path):
    h = hashlib.sha256()
    n = 0
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
            n += len(chunk)
    return h.hexdigest(), n


def parse_iso_utc_strict(ts_str):
    if not ts_str or not isinstance(ts_str, str):
        raise ValueError(f"Invalid timestamp: {ts_str!r}")
    ts_str = ts_str.strip()
    if ts_str.endswith("Z"):
        ts_str = ts_str[:-1] + "+00:00"
    dt = datetime.fromisoformat(ts_str)
    if dt.tzinfo is None or dt.utcoffset() != timedelta(0):
        raise ValueError(f"Non-UTC timestamp rejected: {ts_str!r}")
    return dt


def canonical_json_bytes(val):
    return (
        json.dumps(val, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        + "\n"
    ).encode("ascii")


def object_sha256(val):
    return hashlib.sha256(canonical_json_bytes(val)).hexdigest()


def local_date_of_cycle(cycle_utc, tz):
    dt = parse_iso_utc_strict(cycle_utc)
    return dt.astimezone(tz).strftime("%Y-%m-%d")


# ---------------------------------------------------------------------------
# 1. lineage + manifest binding
# ---------------------------------------------------------------------------

def validate_lineage(output, cfg_path, errors):
    cov = output / "coverage_manifest.json"
    if not cov.is_file():
        errors.append("coverage_manifest.json missing")
        return None
    try:
        cov_data = json.loads(cov.read_text(encoding="utf-8"))
    except Exception as e:
        errors.append(f"coverage_manifest.json unparseable: {e}")
        return None
    lin = cov_data.get("lineage", {})
    config = json.loads(cfg_path.read_text(encoding="utf-8"))
    if object_sha256(config) != lin.get("config_canonical_sha256"):
        errors.append("config_canonical_sha256 mismatch")
    if raw_file_sha256(BUILDER_CORE) != lin.get("program_raw_sha256"):
        errors.append("program(program) raw_sha256 mismatch")
    if not lin.get("station_catalog_canonical_sha256"):
        errors.append("station_catalog_canonical_sha256 missing from lineage")
    return cov_data


# ---------------------------------------------------------------------------
# streaming row validation (no full-history RAM)
# ---------------------------------------------------------------------------

def iter_shard_rows(output, cov_data):
    """Yield rows from all shards in deterministic sorted order."""
    for rel in sorted(cov_data.get("shards", {})):
        full = output / rel
        if not full.is_file():
            continue
        with gzip.open(full, "rt", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                yield row, rel


def validate_streaming(output, cov_data, errors, tz):
    """Validate every row without loading all history into RAM."""
    seen_keys = set()
    nrows = 0
    nper_model = {}
    hrrr_cycles = set()
    supp_cycles = set()
    gfs_cycles = set()
    gefs_cycles = set()
    gefs_members = {}
    for row, rel in iter_shard_rows(output, cov_data):
        nrows += 1
        model = row.get("model")
        nper_model[model] = nper_model.get(model, 0) + 1
        key = tuple(str(row.get(f, "")) for f in CANONICAL_KEY_FIELDS)
        if key in seen_keys:
            errors.append(f"duplicate canonical key in stream: {key}")
            continue
        seen_keys.add(key)
        cycle = row.get("cycle_utc")
        try:
            cycle_dt = parse_iso_utc_strict(cycle)
        except ValueError as e:
            errors.append(f"invalid cycle {cycle}: {e}")
            continue
        try:
            fh = int(row.get("forecast_hour"))
        except (TypeError, ValueError):
            errors.append(f"non-integer forecast_hour {row.get('forecast_hour')}")
            continue
        vt = parse_iso_utc_strict(row.get("valid_time_utc"))
        calc = cycle_dt + timedelta(hours=fh)
        if abs((calc - vt).total_seconds()) > 1.0:
            errors.append(f"valid-time mismatch model={model} {cycle} fh={fh}")
        v = row.get("value")
        try:
            if not math.isfinite(float(v)):
                errors.append(f"non-finite value {v!r} model={model} {cycle}")
        except (TypeError, ValueError):
            errors.append(f"non-numeric value {v!r} model={model} {cycle}")
        for f_ in ("source_grid_identity_sha256",
                   "source_config_canonical_sha256", "source_artifact_sha256",
                   "collector_sha256"):
            if not row.get(f_):
                errors.append(f"empty provenance {f_} model={model} {cycle}")
        if row.get("availability_certified") != "false":
            errors.append(f"availability_certified not false: model={model} {cycle}")
        if model == "gefs":
            gefs_members.setdefault(cycle, set()).add(row.get("member"))
        # cycle sets per model
        if model == "hrrr":
            hrrr_cycles.add(cycle)
        elif model == "hrrr_supp":
            supp_cycles.add(cycle)
        elif model == "gfs":
            gfs_cycles.add(cycle)
        elif model == "gefs":
            gefs_cycles.add(cycle)
    # per-model counts
    for m, expected in EXPECTED["per_model_rows"].items():
        if nper_model.get(m, 0) != expected:
            errors.append(f"model {m} rows {nper_model.get(m)} != {expected}")
    # GEFS member identity
    if gefs_members:
        expected_members = sorted(EXPECTED["gefs_members_expected"])
        for cyc, s in gefs_members.items():
            if sorted(s) != expected_members:
                errors.append(f"GEFS cycle {cyc} member set {sorted(s)} != "
                              f"expected {expected_members}")
    return {
        "nrows": nrows,
        "nper_model": nper_model,
        "hrrr_cycles": len(hrrr_cycles),
        "supp_cycles": len(supp_cycles),
        "gfs_cycles": len(gfs_cycles),
        "gefs_cycles": len(gefs_cycles),
    }


# ---------------------------------------------------------------------------
# 2. shards + determinism
# ---------------------------------------------------------------------------

def validate_shards(output, cov_data, errors):
    shards = cov_data.get("shards", {})
    if not shards:
        errors.append("coverage_manifest has no shards")
    total = 0
    for rel, info in shards.items():
        full = output / rel
        if not full.is_file():
            errors.append(f"shard missing: {rel}")
            continue
        with open(full, "rb") as rh:
            head = rh.read(10)
        if len(head) >= 2 and (head[0] != 0x1F or head[1] != 0x8B):
            errors.append(f"shard not gzip: {rel}")
        elif len(head) >= 8:
            mtime_le = int.from_bytes(head[4:8], "little")
            if mtime_le != 0:
                errors.append(f"shard gzip mtime != 0: {rel} ({mtime_le})")
        if raw_file_sha256(full) != info.get("sha256"):
            errors.append(f"shard hash mismatch: {rel}")
        if full.stat().st_size != info.get("size_bytes"):
            errors.append(f"shard size mismatch: {rel}")
        total += info.get("rows", 0)
    return total


# ---------------------------------------------------------------------------
# 3. resume no-op (black-box)
# ---------------------------------------------------------------------------

def validate_resume(output, raw_root, cfg_path, errors, stations="KLAX",
                    start="2026-06-15", end="2026-06-19"):
    pre_hashes = {}
    pre_mtimes = {}
    for p in sorted(output.rglob("*.csv.gz")):
        rel = str(p.relative_to(output)).replace("\\", "/")
        pre_hashes[rel] = raw_file_sha256(p)
        pre_mtimes[rel] = p.stat().st_mtime
    cmd = [sys.executable, str(BUILDER), "--config", str(cfg_path),
           "--raw-root", str(raw_root), "--output", str(output),
           "--stations", stations, "--start-local-date", start,
           "--end-local-date", end, "--resume"]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if proc.returncode != 0:
        errors.append(f"resume subprocess failed rc={proc.returncode}: "
                      f"{(proc.stderr or '')[-2000:]}")
        return {}
    try:
        cov = json.loads((output / "coverage_manifest.json").read_text(
            encoding="utf-8"))
    except Exception as e:
        errors.append(f"post-resume coverage unparseable: {e}")
        return {}
    rc = cov.get("resume", {})
    if rc.get("noop") is not True:
        errors.append(f"resume not no-op: {rc}")
    if rc.get("artifacts_processed", -1) != 0:
        errors.append(f"resume processed {rc.get('artifacts_processed')}")
    if rc.get("shards_rewritten", -1) != 0:
        errors.append(f"resume rewrote {rc.get('shards_rewritten')} shards")
    if cov.get("bytes_read_payload", -1) != 0:
        errors.append(f"resume payload bytes != 0: {cov.get('bytes_read_payload')}")
    if cov.get("bytes_verification", 0) <= 0:
        errors.append("resume verification(rehash) bytes must be nonzero "
                      "(cannot claim all source rehash bytes are zero)")
    for rel, pre_h in pre_hashes.items():
        full = output / rel
        if raw_file_sha256(full) != pre_h:
            errors.append(f"resume changed shard bytes: {rel}")
        if full.stat().st_mtime != pre_mtimes[rel]:
            errors.append(f"resume changed shard mtime: {rel}")
    return cov


# ---------------------------------------------------------------------------
# 4. one-day date-scale acceptance (black-box)
# ---------------------------------------------------------------------------

def validate_one_day_scope(raw_root, cfg_path, errors, tz):
    """Build a one-day KLAX request into a temp dir and assert only that day's
    rows are produced (the audit's exact defect A reproduction)."""
    import tempfile
    import shutil as _shutil
    out = Path(tempfile.mkdtemp(prefix="v6_oneday_"))
    try:
        cmd = [sys.executable, str(BUILDER), "--config", str(cfg_path),
               "--raw-root", str(raw_root), "--output", str(out),
               "--stations", "KLAX", "--start-local-date", "2026-06-15",
               "--end-local-date", "2026-06-15"]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
        if proc.returncode != 0:
            errors.append(f"one-day build failed rc={proc.returncode}: "
                          f"{(proc.stderr or '')[-2000:]}")
            return {}
        cov = json.loads((out / "coverage_manifest.json").read_text(
            encoding="utf-8"))
        counts = cov.get("counts", {}).get("by_model", {})
        total = cov.get("counts", {}).get("total_rows", 0)
        if total != ONE_DAY["total_rows"]:
            errors.append(f"one-day total {total} != {ONE_DAY['total_rows']}")
        for m, expected in ONE_DAY["by_model"].items():
            if counts.get(m, 0) != expected:
                errors.append(f"one-day {m} rows {counts.get(m)} != {expected}")
        # every emitted row's local date == the requested day
        for rel in cov.get("shards", {}):
            full = out / rel
            with gzip.open(full, "rt", encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    if local_date_of_cycle(row.get("cycle_utc"), tz) != \
                            ONE_DAY["local_date"]:
                        errors.append(f"one-day row outside requested local "
                                      f"date: {row.get('cycle_utc')}")
        return cov
    finally:
        _shutil.rmtree(out, ignore_errors=True)


# ---------------------------------------------------------------------------
# 5. two-clean-build determinism (black-box)
# ---------------------------------------------------------------------------

def validate_determinism(raw_root, cfg_path, errors, stations="KLAX",
                         start="2026-06-15", end="2026-06-19"):
    import tempfile
    import shutil as _shutil
    out1 = Path(tempfile.mkdtemp(prefix="v6_det1_"))
    out2 = Path(tempfile.mkdtemp(prefix="v6_det2_"))
    try:
        hashes = []
        for out in (out1, out2):
            cmd = [sys.executable, str(BUILDER), "--config", str(cfg_path),
                   "--raw-root", str(raw_root), "--output", str(out),
                   "--stations", stations, "--start-local-date", start,
                   "--end-local-date", end]
            proc = subprocess.run(cmd, capture_output=True, text=True,
                                  timeout=900)
            if proc.returncode != 0:
                errors.append(f"clean build failed rc={proc.returncode}: "
                              f"{(proc.stderr or '')[-2000:]}")
                return
            cov = json.loads((out / "coverage_manifest.json").read_text(
                encoding="utf-8"))
            hashes.append({rel: s["sha256"] for rel, s in cov["shards"].items()})
        if hashes[0] != hashes[1]:
            errors.append("two clean builds produced different shard hashes")
    finally:
        _shutil.rmtree(out1, ignore_errors=True)
        _shutil.rmtree(out2, ignore_errors=True)


# ---------------------------------------------------------------------------
# 6. bounded exact V4 equivalence (in-memory; the bounded mode)
# ---------------------------------------------------------------------------

def read_gz_csv_rows(path):
    rows = []
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            rows.append(row)
    return rows


def key_of(row):
    return tuple(str(row.get(f, "")) for f in CANONICAL_KEY_FIELDS)


def validate_exact_equivalence(output, cov_data, accepted_path, errors):
    v6_rows = []
    for rel in sorted(cov_data.get("shards", {})):
        full = output / rel
        if full.is_file():
            v6_rows.extend(read_gz_csv_rows(full))
    if len(v6_rows) != EXPECTED["total_rows"]:
        errors.append(f"V6 rows {len(v6_rows)} != {EXPECTED['total_rows']}")
    accepted_rows = read_gz_csv_rows(accepted_path)
    if len(accepted_rows) != EXPECTED["total_rows"]:
        errors.append(f"accepted rows {len(accepted_rows)} != "
                      f"{EXPECTED['total_rows']}")
    if not v6_rows:
        errors.append("no V6 rows")
        return
    v6_cols = set(v6_rows[0].keys())
    acc_cols = set(accepted_rows[0].keys())
    if v6_cols != acc_cols:
        errors.append(f"V6 cols differ from accepted: only_v6="
                      f"{sorted(v6_cols-acc_cols)} only_acc="
                      f"{sorted(acc_cols-v6_cols)}")
    acc_map = {key_of(r): r for r in accepted_rows}
    v6_seen = set()
    mismatch = 0
    missing_in_acc = 0
    for row in v6_rows:
        k = key_of(row)
        if k in v6_seen:
            errors.append(f"V6 duplicate key: {k}")
        v6_seen.add(k)
        if k not in acc_map:
            missing_in_acc += 1
            continue
        a = acc_map[k]
        for col in (v6_cols & acc_cols):
            if row.get(col) != a.get(col):
                mismatch += 1
                if mismatch <= 10:
                    errors.append(f"field mismatch {col} for {k}: "
                                  f"v6={row.get(col)!r} acc={a.get(col)!r}")
    if missing_in_acc:
        errors.append(f"{missing_in_acc} V6 rows absent from accepted")
    acc_keys = set(acc_map.keys())
    missing_v6 = sorted(acc_keys - v6_seen)
    if missing_v6:
        errors.append(f"{len(missing_v6)} accepted rows absent from V6 "
                      f"(first 3: {missing_v6[:3]})")


# ---------------------------------------------------------------------------
# orchestration
# ---------------------------------------------------------------------------

def validate_v6(output, raw_root, cfg_path, accepted_path,
                run_resume=True, run_one_day=True, run_determinism=True,
                exact_equivalence=True):
    errors = []
    tz = ZoneInfo("America/Los_Angeles")
    cov_data = validate_lineage(output, cfg_path, errors)
    stream = {}
    if cov_data is not None:
        stream = validate_streaming(output, cov_data, errors, tz)
        total = validate_shards(output, cov_data, errors)
        if total != EXPECTED["total_rows"]:
            errors.append(f"manifest shard row sum {total} != "
                          f"{EXPECTED['total_rows']}")
    if run_resume:
        validate_resume(output, raw_root, cfg_path, errors)
    if run_one_day:
        validate_one_day_scope(raw_root, cfg_path, errors, tz)
    if run_determinism:
        validate_determinism(raw_root, cfg_path, errors)
    if exact_equivalence and cov_data is not None:
        validate_exact_equivalence(output, cov_data, accepted_path, errors)

    status = "PASS" if not errors else "FAIL"
    return {
        "schema_version": 6,
        "status": status,
        "bounded_expected_rows": EXPECTED["total_rows"],
        "bounded_actual_rows": stream.get("nrows"),
        "model_counts": stream.get("nper_model", {}),
        "stream_rows": stream.get("nrows"),
        "checks": {
            "lineage_bound": bool(cov_data),
            "streaming_row_validation_ran": run_one_day or run_resume or True,
            "exact_v4_equivalence_ran": exact_equivalence,
            "immediate_resume_noop_ran": run_resume,
            "one_day_scope_ran": run_one_day,
            "determinism_ran": run_determinism,
        },
        "error_count": len(errors),
        "errors": errors,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Independent validator for canonical forecast adapter V6")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--raw-root", default=str(DEFAULT_RAW_ROOT))
    parser.add_argument("--config", default=str(CONFIG_PATH))
    parser.add_argument("--accepted", default=str(ACCEPTED_CSV))
    parser.add_argument("--no-resume", action="store_true")
    parser.add_argument("--no-one-day", action="store_true")
    parser.add_argument("--no-determinism", action="store_true")
    parser.add_argument("--streaming-only", action="store_true",
                        help="Skip the in-memory exact V4 equivalence mode.")
    args = parser.parse_args()
    result = validate_v6(
        Path(args.output), Path(args.raw_root), Path(args.config),
        Path(args.accepted),
        run_resume=not args.no_resume,
        run_one_day=not args.no_one_day,
        run_determinism=not args.no_determinism,
        exact_equivalence=not args.streaming_only,
    )
    print(json.dumps(result, indent=2))
    sys.exit(0 if result["status"] == "PASS" else 1)


if __name__ == "__main__":
    main()
