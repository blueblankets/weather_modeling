"""Independent standard-library-only validator for canonical FORECAST adapter V6.

Proves, on the accepted bounded KLAX sample, that the V6 streaming shards are
semantically row-set-equivalent to the accepted V4 forecast_records.csv.gz:

- exact 24,500 forecast rows
- exact cycles and accepted source gaps per model (HRRR 118/120 with gaps
  2026-06-17T23Z and 2026-06-19T23Z; HRRR supplemental same; GFS 20/20;
  GEFS 20/20 with 31 members c00,p01..p30 in this era)
- exact per-model/variable/member row counts
- exact grid identity and provenance hashes for every row
- honest availability fields (certified=false, method=configured_delay_assumption,
  certified_available_at_utc empty)
- no duplicate canonical keys
- valid-time arithmetic consistent with cycle + forecast_hour
- config/program lineage bound via coverage_manifest
- gzip determinism (mtime=0) and shard byte hashes bound in the manifest
- immediate --resume is a no-op: zero artifacts processed, zero shards
  rewritten, zero input payload bytes read, shard hashes + mtimes unchanged

This validator does NOT import the V6 builder or any of its helpers. It uses
only the Python standard library plus subprocess to re-run the builder's
--resume path as an external black box.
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

ROOT = Path(__file__).resolve().parent.parent.parent

BUILDER = ROOT / "scripts/research/build_intraday_probability_forecast_adapter_v6.py"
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
    "hrrr_cycles_expected": 120,
    "hrrr_cycles_available": 118,
    "hrrr_gaps": ["2026-06-17T23:00:00Z", "2026-06-19T23:00:00Z"],
    "hrrr_supp_cycles_expected": 120,
    "hrrr_supp_cycles_available": 118,
    "hrrr_supp_gaps": ["2026-06-17T23:00:00Z", "2026-06-19T23:00:00Z"],
    "gfs_cycles_expected": 20,
    "gefs_cycles_expected": 20,
    "gefs_members_expected": [f"p{i:02d}" for i in range(1, 31)] + ["c00"],
}


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def raw_file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def parse_iso_utc_strict(ts_str):
    if not ts_str or not isinstance(ts_str, str):
        raise ValueError(f"Invalid timestamp: {ts_str!r}")
    ts_str = ts_str.strip()
    if ts_str.endswith("Z"):
        ts_str = ts_str[:-1] + "+00:00"
    dt = datetime.fromisoformat(ts_str)
    if dt.tzinfo is None:
        raise ValueError(f"Naive timestamp rejected: {ts_str!r}")
    if dt.utcoffset() != timedelta(0):
        raise ValueError(f"Non-UTC timestamp rejected: {ts_str!r}")
    return dt


def canonical_json_bytes(val):
    return (
        json.dumps(val, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        + "\n"
    ).encode("ascii")


def object_sha256(val):
    return hashlib.sha256(canonical_json_bytes(val)).hexdigest()


# ---------------------------------------------------------------------------
# 1. Lineage + manifest binding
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

    cond = cov_data.get("config_canonical_sha256", "") or (
        cov_data.get("lineage", {}).get("config_canonical_sha256", ""))
    prog = cov_data.get("program_raw_sha256", "") or (
        cov_data.get("lineage", {}).get("program_raw_sha256", ""))

    # config canonical hash
    config = json.loads(cfg_path.read_text(encoding="utf-8"))
    calc_cfg = object_sha256(config)
    if calc_cfg != cond:
        errors.append(
            f"config_canonical_sha256 mismatch: manifest {cond} vs computed {calc_cfg}")

    calc_prog = raw_file_sha256(BUILDER)
    if calc_prog != prog:
        errors.append(
            f"program_raw_sha256 mismatch: manifest {prog} vs computed {calc_prog}")

    return cov_data


def validate_canonical_key_fields(all_rows, errors):
    """Ensure every row has all canonical key fields populated.

    The `member` field is intentionally empty for deterministic (non-ensemble)
    models (hrrr, hrrr_supp, gfs); it must be non-empty for GEFS rows.
    """
    full_keys = list(all_rows[0].keys())
    for k in CANONICAL_KEY_FIELDS:
        if k not in full_keys:
            errors.append(f"canonical key field missing from schema: {k}")
    for row in all_rows:
        model = row.get("model")
        for k in CANONICAL_KEY_FIELDS:
            if k == "member":
                if model == "gefs" and (row.get(k) in (None, "")):
                    errors.append(
                        f"GEFS row missing member: {row.get('cycle_utc')} "
                        f"f{row.get('forecast_hour')}")
                # non-ensemble models legitimately have empty member
                continue
            if k == "grid_y" and model in ("gefs",):
                # GEFS has no 2-D grid_y index (grid_x is the flattened
                # grid_index); the accepted V4 output carries grid_y empty.
                continue
            v = row.get(k)
            if v is None or v == "":
                errors.append(
                    f"empty canonical key field {k} on row: {model} "
                    f"{row.get('cycle_utc')} f{row.get('forecast_hour')}")


# ---------------------------------------------------------------------------
# 2. Row-set equality to accepted V4 output
# ---------------------------------------------------------------------------

def read_gz_csv_rows(path):
    rows = []
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            rows.append(row)
    return rows


def key_of(row):
    return tuple(str(row.get(f, "")) for f in CANONICAL_KEY_FIELDS)


def validate_row_set_equivalence(v6_rows, accepted_path, errors):
    accepted_rows = read_gz_csv_rows(accepted_path)

    # Both should have identical column sets.
    v6_cols = list(v6_rows[0].keys())
    acc_cols = list(accepted_rows[0].keys())
    if set(v6_cols) != set(acc_cols):
        errors.append(
            f"V6 columns differ from accepted: only_v6={sorted(set(v6_cols)-set(acc_cols))}, "
            f"only_accepted={sorted(set(acc_cols)-set(v6_cols))}")

    # Row counts.
    if len(v6_rows) != len(accepted_rows):
        errors.append(
            f"V6 row count {len(v6_rows)} != accepted {len(accepted_rows)}")
    if len(v6_rows) != EXPECTED["total_rows"]:
        errors.append(
            f"V6 row count {len(v6_rows)} != expected {EXPECTED['total_rows']}")

    # Build accepted set keyed by canonical key and compare full row dicts.
    accepted_map = {}
    for row in accepted_rows:
        accepted_map[key_of(row)] = row

    # Compare every V6 row to its accepted counterpart across all shared cols.
    mismatch_fields = 0
    missing_in_accepted = 0
    v6_seen = set()
    dup_keys = []
    for row in v6_rows:
        k = key_of(row)
        if k in v6_seen:
            dup_keys.append(k)
        v6_seen.add(k)
        if k not in accepted_map:
            missing_in_accepted += 1
            continue
        acc = accepted_map[k]
        for col in set(v6_cols) & set(acc_cols):
            vv = row.get(col)
            av = acc.get(col)
            if vv != av:
                mismatch_fields += 1
                if mismatch_fields <= 10:
                    errors.append(
                        f"field mismatch on {col} for {k}: v6={vv!r} "
                        f"accepted={av!r}")

    if len(v6_seen) != len(v6_rows):
        errors.append(
            f"V6 has {len(v6_rows) - len(v6_seen)} duplicate canonical keys")
    if dup_keys:
        errors.append(f"V6 duplicate keys: {len(dup_keys)} (first {dup_keys[:3]})")
    if missing_in_accepted:
        errors.append(f"{missing_in_accepted} V6 rows absent from accepted set")
    if mismatch_fields:
        errors.append(f"{mismatch_fields} field mismatches vs accepted rows")
    # Extra accepted rows (V6 missing rows).
    acc_keys = set(accepted_map.keys())
    v6_keys = set(v6_seen)
    missing_v6 = sorted(acc_keys - v6_keys)
    if missing_v6:
        errors.append(f"{len(missing_v6)} accepted rows absent from V6 "
                      f"(first 3: {missing_v6[:3]})")


# ---------------------------------------------------------------------------
# 3. Per-model / member / gap coverage
# ---------------------------------------------------------------------------

def validate_coverage(v6_rows, errors):
    model_rows = {}
    for row in v6_rows:
        model_rows.setdefault(row["model"], []).append(row)

    present_models = set(model_rows.keys())
    if present_models != set(EXPECTED["models"]):
        errors.append(f"V6 models {sorted(present_models)} != "
                      f"expected {EXPECTED['models']}")

    for m, expected_rows in {
        "hrrr": 2724, "hrrr_supp": 10896, "gfs": 340, "gefs": 10540
    }.items():
        if len(model_rows.get(m, [])) != expected_rows:
            errors.append(
                f"model {m} rows {len(model_rows.get(m, []))} != expected {expected_rows}")

    # Cycle sets per model.
    hrrr_cycles = sorted({r["cycle_utc"] for r in model_rows.get("hrrr", [])})
    supp_cycles = sorted({r["cycle_utc"] for r in model_rows.get("hrrr_supp", [])})
    gfs_cycles = sorted({r["cycle_utc"] for r in model_rows.get("gfs", [])})
    gefs_cycles = sorted({r["cycle_utc"] for r in model_rows.get("gefs", [])})

    # Expected full cycle lists (algorithmic).
    exp_hrrr = _expected_cycles("2026-06-15T07:00:00Z", "2026-06-20T06:00:00Z", 1)
    hrrr_gaps = [c for c in exp_hrrr if c not in set(hrrr_cycles)]
    if hrrr_gaps != EXPECTED["hrrr_gaps"]:
        errors.append(f"HRRR gaps {hrrr_gaps} != expected {EXPECTED['hrrr_gaps']}")
    if len(hrrr_cycles) != EXPECTED["hrrr_cycles_available"]:
        errors.append(f"HRRR available cycles {len(hrrr_cycles)} != "
                      f"{EXPECTED['hrrr_cycles_available']}")

    supp_gaps = [c for c in exp_hrrr if c not in set(supp_cycles)]
    if supp_gaps != EXPECTED["hrrr_supp_gaps"]:
        errors.append(f"HRRR supp gaps {supp_gaps} != "
                      f"expected {EXPECTED['hrrr_supp_gaps']}")
    if len(supp_cycles) != EXPECTED["hrrr_supp_cycles_available"]:
        errors.append(f"HRRR supp available cycles {len(supp_cycles)} != "
                      f"{EXPECTED['hrrr_supp_cycles_available']}")

    if len(gfs_cycles) != EXPECTED["gfs_cycles_expected"]:
        errors.append(f"GFS cycles {len(gfs_cycles)} != "
                      f"{EXPECTED['gfs_cycles_expected']}")
    if len(gefs_cycles) != EXPECTED["gefs_cycles_expected"]:
        errors.append(f"GEFS cycles {len(gefs_cycles)} != "
                      f"{EXPECTED['gefs_cycles_expected']}")

    # GEFS member set: must be exactly c00 + p01..p30 in this era, and uniform
    # across cycles (per-cycle member preservation).
    gefs_members_per_cycle = {}
    for row in model_rows.get("gefs", []):
        gefs_members_per_cycle.setdefault(row["cycle_utc"], set()).add(row["member"])
    member_sets = sorted(
        sorted(s) for s in gefs_members_per_cycle.values())
    expected_members = sorted(EXPECTED["gefs_members_expected"])
    for cyc, s in gefs_members_per_cycle.items():
        if sorted(s) != expected_members:
            errors.append(f"GEFS cycle {cyc} member set {sorted(s)} != "
                          f"expected {expected_members}")
    if len(member_sets) > 1 and member_sets != [member_sets[0]] * len(member_sets):
        errors.append("GEFS member set differs across cycles (unexpected)")

    # Per-cycle member preservation must not be normalized to a fixed 31 count:
    # since this era is 31-member, each cycle must carry all 31.
    for cyc, s in gefs_members_per_cycle.items():
        if len(s) != 31:
            errors.append(f"GEFS cycle {cyc} has {len(s)} members (expected 31 "
                          f"in this era)")
    return model_rows


def _expected_cycles(start, end, cadence_hours):
    s = parse_iso_utc_strict(start)
    e = parse_iso_utc_strict(end)
    out = []
    c = s
    while c <= e:
        out.append(c.strftime("%Y-%m-%dT%H:%M:%SZ"))
        c += timedelta(hours=cadence_hours)
    return out


# ---------------------------------------------------------------------------
# 4. Valid times, provenance, availability
# ---------------------------------------------------------------------------

def validate_rows_semantics(v6_rows, errors):
    for row in v6_rows:
        model = row.get("model")
        cycle = row.get("cycle_utc")
        try:
            cycle_dt = parse_iso_utc_strict(cycle)
        except ValueError as e:
            errors.append(f"invalid cycle {cycle}: {e}")
            continue
        fh_str = row.get("forecast_hour")
        try:
            fh = int(fh_str)
        except (TypeError, ValueError):
            errors.append(f"non-integer forecast_hour {fh_str!r}")
            continue
        vt = row.get("valid_time_utc")
        try:
            vt_dt = parse_iso_utc_strict(vt)
        except ValueError as e:
            errors.append(f"invalid valid_time {vt}: {e}")
            continue
        calc = cycle_dt + timedelta(hours=fh)
        if abs((calc - vt_dt).total_seconds()) > 1.0:
            errors.append(
                f"valid-time arithmetic mismatch model={model} {cycle} "
                f"fh={fh}: valid={vt} expected={calc.strftime('%Y-%m-%dT%H:%M:%SZ')}")

        # Value finiteness + unit present.
        val_str = row.get("value")
        try:
            val = float(val_str)
            if not math.isfinite(val):
                errors.append(f"non-finite value {val_str} model={model} {cycle}")
        except (TypeError, ValueError):
            errors.append(f"non-numeric value {val_str!r} model={model} {cycle}")
        if not row.get("unit"):
            errors.append(f"missing unit model={model} {cycle}")

        # Provenance hashes.
        for f in ["source_grid_identity_sha256", "source_config_canonical_sha256",
                  "source_artifact_sha256", "collector_sha256"]:
            if not row.get(f):
                errors.append(f"empty provenance field {f} model={model} {cycle}")

        # Honest availability: never certified in this archive.
        if row.get("availability_certified") != "false":
            errors.append(f"availability_certified not false: {row.get('availability_certified')} "
                          f"model={model} {cycle}")
        if row.get("availability_method") != "configured_delay_assumption":
            errors.append(f"unexpected availability_method "
                          f"{row.get('availability_method')} model={model} {cycle}")
        if row.get("certified_available_at_utc") not in (None, ""):
            errors.append(f"certified_available_at_utc must be empty but is "
                          f"{row.get('certified_available_at_utc')} model={model} {cycle}")
        # assumed_available_at_utc must equal cycle + delay.
        try:
            delay_min = int(row.get("assumed_delay_minutes"))
            expected_assumed = cycle_dt + timedelta(minutes=delay_min)
            assumed_at = parse_iso_utc_strict(row.get("assumed_available_at_utc"))
            if abs((assumed_at - expected_assumed).total_seconds()) > 1.0:
                errors.append(
                    f"assumed_available_at_utc mismatch model={model} {cycle}: "
                    f"{row.get('assumed_available_at_utc')} expected "
                    f"{expected_assumed.strftime('%Y-%m-%dT%H:%M:%SZ')}")
        except (ValueError, TypeError) as e:
            errors.append(f"availability field error model={model} {cycle}: {e}")


# ---------------------------------------------------------------------------
# 5. Shard hashes / gzip determinism
# ---------------------------------------------------------------------------

def validate_shards(output, cov_data, errors):
    shards = cov_data.get("shards", {})
    if not shards:
        errors.append("coverage_manifest has no shards")
    total = 0
    for rel, info in shards.items():
        full = output / rel
        if not full.is_file():
            errors.append(f"shard missing on disk: {rel}")
            continue
        # gzip determinism: MTIME field in the gzip header (bytes 4..8, little
        # endian uint32) must be 0.
        with open(full, "rb") as rawf:
            head = rawf.read(10)
        if len(head) >= 8:
            if head[0] != 0x1F or head[1] != 0x8B:
                errors.append(f"shard is not gzip: {rel}")
            else:
                mtime_le = int.from_bytes(head[4:8], "little")
                if mtime_le != 0:
                    errors.append(f"shard gzip header mtime != 0: {rel} "
                                  f"({mtime_le})")
        h = raw_file_sha256(full)
        if h != info.get("sha256"):
            errors.append(f"shard hash mismatch: {rel}")
        size = full.stat().st_size
        if size != info.get("size_bytes"):
            errors.append(f"shard size mismatch: {rel} {size} vs {info.get('size_bytes')}")
        rows = info.get("rows")
        total += rows
    if total != EXPECTED["total_rows"]:
        errors.append(f"manifest shard row sum {total} != {EXPECTED['total_rows']}")


# ---------------------------------------------------------------------------
# 6. Resume determinism proof (black-box via subprocess)
# ---------------------------------------------------------------------------

def validate_resume(output, raw_root, cfg_path, errors, stations="KLAX",
                    start="2026-06-15", end="2026-06-19"):
    # gather pre-state of all shards
    pre_hashes = {}
    pre_mtimes = {}
    for p in sorted(output.rglob("*.csv.gz")):
        rel = str(p.relative_to(output)).replace("\\", "/")
        pre_hashes[rel] = raw_file_sha256(p)
        pre_mtimes[rel] = p.stat().st_mtime

    # run builder --resume
    cmd = [
        sys.executable, str(BUILDER),
        "--config", str(cfg_path),
        "--raw-root", str(raw_root),
        "--output", str(output),
        "--stations", stations,
        "--start-local-date", start,
        "--end-local-date", end,
        "--resume",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    stderr = proc.stderr or ""
    if proc.returncode != 0:
        errors.append(f"resume subprocess failed rc={proc.returncode}: "
                      f"{stderr[-2000:]}")
        return {}

    # Read the freshly-written coverage_manifest for authoritative resume counts.
    cov = {}
    cov_file = output / "coverage_manifest.json"
    if cov_file.is_file():
        try:
            cov = json.loads(cov_file.read_text(encoding="utf-8"))
        except Exception as e:
            errors.append(f"post-resume coverage_manifest unparseable: {e}")

    rc = cov.get("resume", {})
    if rc.get("noop") is not True:
        errors.append(f"resume not a no-op: {rc}")
    if rc.get("artifacts_processed", -1) != 0:
        errors.append(f"resume processed {rc.get('artifacts_processed')} artifacts")
    if rc.get("shards_rewritten", -1) != 0:
        errors.append(f"resume rewrote {rc.get('shards_rewritten')} shards")
    if cov.get("bytes_read", -1) != 0:
        errors.append(f"resume reported {cov.get('bytes_read')} input bytes read")

    # post-state: hashes + mtimes must be unchanged.
    for rel, pre_h in pre_hashes.items():
        full = output / rel
        if raw_file_sha256(full) != pre_h:
            errors.append(f"resume changed shard bytes: {rel}")
        if full.stat().st_mtime != pre_mtimes[rel]:
            errors.append(f"resume changed shard mtime: {rel}")
    return cov


# ---------------------------------------------------------------------------
# orchestration
# ---------------------------------------------------------------------------

def validate_v6(output, raw_root, cfg_path, accepted_path, run_resume=True):
    errors = []
    cov_data = validate_lineage(output, cfg_path, errors)

    # Concatenate all shards into one in-memory row list for equivalence.
    v6_rows = []
    if cov_data:
        for rel in sorted(cov_data.get("shards", {})):
            full = output / rel
            if full.is_file():
                v6_rows.extend(read_gz_csv_rows(full))

    if not v6_rows:
        errors.append("no V6 rows loaded from shards")

    validate_shards(output, cov_data or {}, errors)
    validate_canonical_key_fields(v6_rows, errors)
    validate_row_set_equivalence(v6_rows, accepted_path, errors)
    validate_coverage(v6_rows, errors)
    validate_rows_semantics(v6_rows, errors)

    resume_cov = {}
    if run_resume:
        resume_cov = validate_resume(output, raw_root, cfg_path, errors)

    status = "PASS" if not errors else "FAIL"
    return {
        "status": status,
        "expected_rows": EXPECTED["total_rows"],
        "actual_rows": len(v6_rows),
        "model_counts": {
            m: sum(1 for r in v6_rows if r.get("model") == m)
            for m in EXPECTED["models"]
        },
        "equivalence": {
            "row_set_equal": status == "PASS",
            "column_sets_equal": bool(v6_rows) and
            set(v6_rows[0].keys()) == set(read_gz_csv_rows(accepted_path)[0].keys()),
        },
        "resume": {
            "noop": resume_cov.get("resume", {}).get("noop", None),
            "artifacts_processed": resume_cov.get("resume", {}).get(
                "artifacts_processed", None),
            "shards_rewritten": resume_cov.get("resume", {}).get(
                "shards_rewritten", None),
            "bytes_read": resume_cov.get("bytes_read", None),
            "bytes_written": resume_cov.get("bytes_written", None),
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
    parser.add_argument("--no-resume", action="store_true",
                        help="Skip the resume determinism proof.")
    args = parser.parse_args()

    result = validate_v6(
        Path(args.output), Path(args.raw_root), Path(args.config),
        Path(args.accepted), run_resume=not args.no_resume,
    )
    print(json.dumps(result, indent=2))
    sys.exit(0 if result["status"] == "PASS" else 1)


if __name__ == "__main__":
    main()
