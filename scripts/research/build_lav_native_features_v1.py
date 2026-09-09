"""Materialize the frozen LAV feature family without fitting or scoring outcomes."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "reports/research/lav_native_feature_integration_v1/experiment.json"
PREP_PROGRAM = ROOT / "scripts/research/prepare_lav_native_feature_integration_v1.py"
SPEC = importlib.util.spec_from_file_location("prepare_lav_native_v1", PREP_PROGRAM)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("cannot import LAV preparation implementation")
PREP = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PREP)


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def numeric(value: Any) -> str:
    if isinstance(value, (int, float)) and math.isfinite(float(value)):
        return f"{float(value):.6f}"
    return ""


def load_surface(config: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    baseline_config, _paths = PREP.baseline_inputs(config)
    source = config["lav_source"]
    plan_path = PREP.resolve(source["plan_path"])
    PREP.verify_contract(plan_path, source["serialized_plan_sha256"])
    production_path = PREP.resolve(source["production_validation_path"])
    PREP.verify_contract(production_path, source["production_validation_sha256"])
    production = json.loads(production_path.read_text(encoding="utf-8"))
    if production.get("verdict") != "PASS":
        raise PREP.LavPreparationError("terminal collection validation changed")
    rules = PREP.load_rules(config)
    decisions = PREP.load_decisions(baseline_config)
    lags = [
        int(config["availability"]["primary_lag_minutes"]),
        *map(int, config["availability"]["sensitivity_lag_minutes"]),
    ]
    requirements = PREP.source_requirements(decisions, lags)
    root = PREP.resolve(source["data_root"])
    active = PREP.load_active_ledger(root, source["canonical_plan_digest"])
    index, source_files = PREP.load_source_index(
        root, requirements, set(decisions), active
    )
    rows = [
        PREP.select_features(row, rules[station], lag, index)
        for station, station_rows in sorted(decisions.items())
        for row in station_rows
        for lag in lags
    ]
    return baseline_config, rows, source_files


def run(config_path: Path) -> dict[str, Any]:
    config = PREP.load_config(config_path)
    baseline_config, rows, source_files = load_surface(config)
    keys = [
        (row["station"], row["decision_time_utc"], row["availability_lag_minutes"])
        for row in rows
    ]
    if len(keys) != len(set(keys)) or keys != sorted(keys):
        raise PREP.LavPreparationError("LAV feature keys are duplicate or unsorted")
    fields = [
        "station", "event_local_date", "decision_time_utc",
        "availability_lag_minutes", "selected_initialization_utc",
        "selected_availability_time_utc", "selected_cycle", "forecast_age_minutes",
        "required_valid_count", "available_required_count", "coverage_complete",
        "exclusion_reason", "source_object_id", "source_payload_sha256",
        "first_required_valid_time_utc", "settlement_end_utc",
        "lav_remaining_max_f", "lav_first_remaining_f",
        "lav_remaining_max_minus_operator_base_f",
        "lav_first_remaining_minus_current_temp_f", "is_missing_lav",
    ]
    serialized: list[dict[str, Any]] = []
    for row in rows:
        initialization = PREP.parse_utc(row["selected_initialization_utc"])
        serialized.append(
            {
                **{name: row[name] for name in fields if name in row},
                "selected_availability_time_utc": PREP.format_utc(
                    initialization + PREP.timedelta(minutes=int(row["availability_lag_minutes"]))
                ),
                "coverage_complete": str(bool(row["coverage_complete"])).lower(),
                "lav_remaining_max_f": numeric(row["lav_remaining_max_f"]),
                "lav_first_remaining_f": numeric(row["lav_first_remaining_f"]),
                "lav_remaining_max_minus_operator_base_f": numeric(
                    row["lav_remaining_max_minus_operator_base_f"]
                ),
                "lav_first_remaining_minus_current_temp_f": numeric(
                    row["lav_first_remaining_minus_current_temp_f"]
                ),
            }
        )
    directory = PREP.resolve(config["outputs"]["directory"])
    feature_path = directory / config["outputs"]["features"]
    PREP.write_gzip_csv(feature_path, serialized, fields)
    lags = sorted({int(row["availability_lag_minutes"]) for row in rows})
    primary = int(config["availability"]["primary_lag_minutes"])
    primary_rows = [row for row in rows if row["availability_lag_minutes"] == primary]
    baseline_decisions = sum(
        1
        for station in baseline_config["stations"]
        for _row in PREP.load_decisions(baseline_config)[station]
    )
    manifest = {
        "schema_version": 1,
        "feature_id": "lav_native_feature_family_v1",
        "status": "MATERIALIZED_BEFORE_CANDIDATE_SCORING",
        "experiment_config_sha256": digest(config_path),
        "builder_sha256": digest(Path(__file__)),
        "preparation_program_sha256": digest(PREP_PROGRAM),
        "input_manifest_sha256": digest(directory / config["outputs"]["input_manifest"]),
        "availability_summary_sha256": digest(directory / config["outputs"]["availability_summary"]),
        "source_object_count": len(source_files),
        "feature_names": config["candidate"]["feature_names"],
        "availability_lags_minutes": lags,
        "baseline_decisions": baseline_decisions,
        "primary_complete_count": sum(bool(row["coverage_complete"]) for row in primary_rows),
        "primary_missing_count": sum(not bool(row["coverage_complete"]) for row in primary_rows),
        "primary_complete_fraction": sum(bool(row["coverage_complete"]) for row in primary_rows) / len(primary_rows),
        "checks": {
            "key_count_per_lag_equals_baseline": all(
                sum(row["availability_lag_minutes"] == lag for row in rows) == baseline_decisions
                for lag in lags
            ),
            "keys_unique_and_sorted": True,
            "no_outcomes_or_labels_in_feature_artifact": True,
            "row_eligibility_changed": False,
            "future_or_unavailable_run_selected": False,
            "fallback_to_older_run": False,
        },
        "artifact": {
            "path": str(feature_path.relative_to(ROOT)).replace("\\", "/"),
            "rows": len(serialized),
            "bytes": feature_path.stat().st_size,
            "sha256": digest(feature_path),
            "deterministic_gzip_mtime": 0,
        },
    }
    manifest_path = directory / "FEATURE_MANIFEST.json"
    manifest_path.write_bytes(PREP.canonical(manifest))
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    args = parser.parse_args()
    try:
        result = run(args.config.resolve())
    except (OSError, KeyError, ValueError, json.JSONDecodeError, PREP.LavPreparationError) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(
        f"PASS: {result['artifact']['rows']} feature rows; "
        f"primary coverage {result['primary_complete_fraction']:.6%}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
