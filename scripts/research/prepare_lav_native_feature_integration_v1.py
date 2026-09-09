"""Prepare the frozen LAV availability surface without opening model outcomes."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import os
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "reports/research/lav_native_feature_integration_v1/experiment.json"
ACCEPT_EVENTS = {"accepted", "reextracted_accepted"}


class LavPreparationError(RuntimeError):
    """Raised when a source, selection, or output contract fails closed."""


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode(
        "ascii"
    )


def resolve(value: str) -> Path:
    path = Path(value)
    return path.resolve() if path.is_absolute() else (ROOT / path).resolve()


def parse_utc(value: str) -> datetime:
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise LavPreparationError("timestamp lacks timezone")
    return result.astimezone(timezone.utc)


def format_utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def verify_contract(path: Path, expected_sha256: str, expected_bytes: int | None = None) -> None:
    if not path.is_file():
        raise LavPreparationError(f"missing required file: {path}")
    if expected_bytes is not None and path.stat().st_size != expected_bytes:
        raise LavPreparationError(f"byte identity mismatch: {path}")
    if digest(path) != expected_sha256:
        raise LavPreparationError(f"SHA-256 identity mismatch: {path}")


def load_config(path: Path) -> dict[str, Any]:
    config = json.loads(path.read_text(encoding="utf-8"))
    if config.get("status") != "PREDECLARED_BEFORE_CANDIDATE_SCORING":
        raise LavPreparationError("experiment is not frozen before scoring")
    return config


def load_rules(config: dict[str, Any]) -> dict[str, Any]:
    contract = config["settlement_window"]
    path = resolve(contract["rules_path"])
    verify_contract(path, contract["rules_sha256"])
    rules = json.loads(path.read_text(encoding="utf-8"))
    if rules.get("window_operator") != "fixed_local_standard_time":
        raise LavPreparationError("settlement rules are not fixed LST")
    return rules["rules"]


def baseline_inputs(config: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    contract = config["baseline"]
    paths = {
        name: resolve(contract[f"{name}_path"])
        for name in ("config", "manifest", "folds", "predictions", "metrics", "validation")
    }
    for name, path in paths.items():
        verify_contract(
            path,
            contract[f"{name}_sha256"],
            int(contract["predictions_bytes"]) if name == "predictions" else None,
        )
    baseline_config = json.loads(paths["config"].read_text(encoding="utf-8"))
    validation = json.loads(paths["validation"].read_text(encoding="utf-8"))
    if validation.get("verdict") != "PASS":
        raise LavPreparationError("baseline independent validation is not PASS")
    return baseline_config, {name: str(path) for name, path in paths.items()}


def load_decisions(baseline_config: dict[str, Any]) -> dict[str, list[dict[str, str]]]:
    result: dict[str, list[dict[str, str]]] = {}
    for station, contract in sorted(baseline_config["stations"].items()):
        path = resolve(contract["path"])
        verify_contract(path, contract["sha256"], int(contract["bytes"]))
        rows: list[dict[str, str]] = []
        with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
            for raw in csv.DictReader(handle):
                if raw["station"] != station:
                    raise LavPreparationError(f"station substitution in {path}")
                rows.append(
                    {
                        "station": station,
                        "event_local_date": raw["event_local_date"],
                        "decision_time_utc": raw["decision_time_utc"],
                        "current_temp_f": raw["current_temp_f"],
                        "consensus_remaining_max_f": raw["consensus_remaining_max_f"],
                        "max_temp_so_far_f": raw["max_temp_so_far_f"],
                    }
                )
        keys = [(row["event_local_date"], row["decision_time_utc"]) for row in rows]
        if not rows or keys != sorted(keys) or len(keys) != len(set(keys)):
            raise LavPreparationError(f"invalid decision keys for {station}")
        result[station] = rows
    return result


def expected_initialization(decision: datetime, lag_minutes: int) -> datetime:
    cutoff = decision - timedelta(minutes=lag_minutes)
    candidate = cutoff.replace(minute=30, second=0, microsecond=0)
    if candidate > cutoff:
        candidate -= timedelta(hours=1)
    return candidate


def required_valid_times(decision: datetime, settlement_end: datetime) -> list[datetime]:
    first = decision.replace(minute=0, second=0, microsecond=0)
    if first < decision:
        first += timedelta(hours=1)
    result: list[datetime] = []
    while first < settlement_end:
        result.append(first)
        first += timedelta(hours=1)
    if not result:
        raise LavPreparationError("decision has no remaining settlement hours")
    return result


def settlement_end(event_date: str, station_rule: dict[str, Any]) -> datetime:
    offset = timezone(timedelta(minutes=int(station_rule["standard_utc_offset_minutes"])))
    start = datetime.fromisoformat(event_date).replace(tzinfo=offset)
    return (start + timedelta(days=1)).astimezone(timezone.utc)


def object_id(initialization: datetime) -> str:
    return f"lamp_lav/{initialization:%Y%m}/{initialization:%H}30"


def load_active_ledger(root: Path, plan_digest: str) -> dict[str, dict[str, Any]]:
    ledger = root / "ledger.jsonl"
    active: dict[str, dict[str, Any]] = {}
    with ledger.open("r", encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            if row.get("plan_sha256") != plan_digest:
                continue
            if row.get("event") in ACCEPT_EVENTS:
                active[row["object_id"]] = row
    return active


def source_requirements(
    decisions: dict[str, list[dict[str, str]]], lags: list[int]
) -> dict[str, set[datetime]]:
    requirements: dict[str, set[datetime]] = defaultdict(set)
    for station, rows in decisions.items():
        for row in rows:
            decision = parse_utc(row["decision_time_utc"])
            for lag in lags:
                requirements[object_id(expected_initialization(decision, lag))].add(
                    expected_initialization(decision, lag)
                )
    return requirements


def load_source_index(
    root: Path,
    requirements: dict[str, set[datetime]],
    stations: set[str],
    active: dict[str, dict[str, Any]],
) -> tuple[dict[tuple[str, datetime], dict[str, Any]], list[dict[str, Any]]]:
    index: dict[tuple[str, datetime], dict[str, Any]] = {}
    files: list[dict[str, Any]] = []
    for obj in sorted(requirements):
        acceptance = active.get(obj)
        if acceptance is None:
            raise LavPreparationError(f"object lacks active current-plan acceptance: {obj}")
        extracted = root / acceptance["stored_extracted_path"]
        source = root / acceptance["stored_source_path"]
        verify_contract(
            extracted,
            acceptance["extracted_sha256"],
            int(acceptance["extracted_size"]),
        )
        if source.stat().st_size != int(acceptance["downloaded_size"]):
            raise LavPreparationError(f"source byte identity mismatch: {obj}")
        represented = 0
        with gzip.open(extracted, "rt", encoding="utf-8") as handle:
            for line in handle:
                record = json.loads(line)
                if int(record.get("schema_version", -1)) != 2:
                    raise LavPreparationError(f"non-v2 record: {obj}")
                initialization = parse_utc(record["model_initialization_utc"])
                station = record["station"]
                if initialization not in requirements[obj] or station not in stations:
                    continue
                if record.get("availability_certified") is not False:
                    raise LavPreparationError("historical availability flag changed")
                key = (station, initialization)
                if key in index:
                    raise LavPreparationError(f"multiple active/conflicting LAV records: {key}")
                if not (
                    len(record["valid_times_utc"])
                    == len(record["temperature_2m_f"])
                    == len(record["forecast_lead_minutes"])
                    == 25
                ):
                    raise LavPreparationError(f"LAV vector contract mismatch: {key}")
                index[key] = record
                represented += 1
        files.append(
            {
                "object_id": obj,
                "source_path": str(source.relative_to(root)).replace("\\", "/"),
                "source_bytes": source.stat().st_size,
                "source_sha256": acceptance["source_sha256"],
                "extracted_path": str(extracted.relative_to(root)).replace("\\", "/"),
                "extracted_bytes": extracted.stat().st_size,
                "extracted_sha256": acceptance["extracted_sha256"],
                "parser_version_commit": acceptance["parser_version_commit"],
                "relevant_records_loaded": represented,
            }
        )
    return index, files


def select_features(
    row: dict[str, str],
    station_rule: dict[str, Any],
    lag: int,
    index: dict[tuple[str, datetime], dict[str, Any]],
) -> dict[str, Any]:
    decision = parse_utc(row["decision_time_utc"])
    initialization = expected_initialization(decision, lag)
    if initialization + timedelta(minutes=lag) > decision or initialization > decision:
        raise LavPreparationError("future or unavailable run selected")
    required = required_valid_times(
        decision, settlement_end(row["event_local_date"], station_rule)
    )
    base = max(
        float(row["consensus_remaining_max_f"]), float(row["max_temp_so_far_f"])
    )
    current = float(row["current_temp_f"])
    result: dict[str, Any] = {
        "station": row["station"],
        "event_local_date": row["event_local_date"],
        "decision_time_utc": row["decision_time_utc"],
        "availability_lag_minutes": lag,
        "selected_initialization_utc": format_utc(initialization),
        "selected_cycle": f"{initialization:%H}30Z",
        "forecast_age_minutes": int((decision - initialization).total_seconds() / 60),
        "required_valid_count": len(required),
        "available_required_count": 0,
        "coverage_complete": False,
        "exclusion_reason": "",
        "source_object_id": object_id(initialization),
        "source_payload_sha256": "",
        "first_required_valid_time_utc": format_utc(required[0]),
        "settlement_end_utc": format_utc(settlement_end(row["event_local_date"], station_rule)),
        "lav_remaining_max_f": math.nan,
        "lav_first_remaining_f": math.nan,
        "lav_remaining_max_minus_operator_base_f": math.nan,
        "lav_first_remaining_minus_current_temp_f": math.nan,
        "is_missing_lav": 1,
    }
    record = index.get((row["station"], initialization))
    if record is None:
        result["exclusion_reason"] = "expected_source_record_missing"
        return result
    result["source_payload_sha256"] = record["source_payload_sha256"]
    values = {
        parse_utc(timestamp): value
        for timestamp, value in zip(
            record["valid_times_utc"], record["temperature_2m_f"], strict=True
        )
    }
    present = [timestamp for timestamp in required if timestamp in values]
    numeric = [
        timestamp
        for timestamp in present
        if values[timestamp] is not None
        and math.isfinite(float(values[timestamp]))
    ]
    result["available_required_count"] = len(numeric)
    if len(present) != len(required):
        result["exclusion_reason"] = "required_valid_time_missing"
        return result
    if len(numeric) != len(required):
        result["exclusion_reason"] = "required_temperature_missing_or_anomalous"
        return result
    temperatures = [float(values[timestamp]) for timestamp in required]
    result.update(
        {
            "coverage_complete": True,
            "exclusion_reason": "none",
            "lav_remaining_max_f": max(temperatures),
            "lav_first_remaining_f": temperatures[0],
            "lav_remaining_max_minus_operator_base_f": max(temperatures) - base,
            "lav_first_remaining_minus_current_temp_f": temperatures[0] - current,
            "is_missing_lav": 0,
        }
    )
    return result


def write_gzip_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=fields, lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)
    os.replace(temporary, path)


def aggregate_coverage(
    selected: list[dict[str, Any]], timezones: dict[str, str]
) -> list[dict[str, Any]]:
    grouped: dict[tuple[Any, ...], Counter[str]] = defaultdict(Counter)
    for row in selected:
        local = parse_utc(row["decision_time_utc"]).astimezone(
            ZoneInfo(timezones[row["station"]])
        )
        key = (
            row["station"],
            row["event_local_date"][:7],
            local.strftime("%H:%M"),
            row["availability_lag_minutes"],
            row["selected_cycle"],
            row["forecast_age_minutes"],
            row["required_valid_count"],
            row["exclusion_reason"],
        )
        grouped[key]["decisions"] += 1
        grouped[key]["complete"] += int(row["coverage_complete"])
    rows = []
    for key in sorted(grouped):
        counts = grouped[key]
        rows.append(
            dict(
                zip(
                    (
                        "station",
                        "calendar_month",
                        "local_decision_time",
                        "availability_lag_minutes",
                        "selected_cycle",
                        "forecast_age_minutes",
                        "required_valid_count",
                        "exclusion_reason",
                    ),
                    key,
                    strict=True,
                ),
                decision_count=counts["decisions"],
                complete_count=counts["complete"],
            )
        )
    return rows


def make_exposure_ledger(
    folds_path: Path, decisions: dict[str, list[dict[str, str]]]
) -> dict[str, Any]:
    folds = json.loads(folds_path.read_text(encoding="utf-8"))
    last_folds: dict[str, dict[str, Any]] = {}
    for fold in folds:
        station = fold["station"]
        if station not in last_folds or int(fold["fold_id"]) > int(last_folds[station]["fold_id"]):
            last_folds[station] = fold
    return {
        "schema_version": 1,
        "all_candidate_evaluation_dates_have_prior_v5_outcome_exposure": True,
        "lav_candidate_previously_scored_on_this_surface": False,
        "untouched_confirmation_available_in_this_experiment": False,
        "consequence": "screening result only; any advance requires genuinely fresh confirmation",
        "represented_decisions": sum(len(rows) for rows in decisions.values()),
        "represented_station_dates": sum(
            len({row["event_local_date"] for row in rows}) for rows in decisions.values()
        ),
        "least_exposed_descriptive_subset": {
            station: {
                "fold_id": int(fold["fold_id"]),
                "test_dates": fold["test_dates"],
                "status": "previously exposed; descriptive only",
            }
            for station, fold in sorted(last_folds.items())
        },
    }


def run(config_path: Path) -> dict[str, Any]:
    config = load_config(config_path)
    baseline_config, baseline_paths = baseline_inputs(config)
    source = config["lav_source"]
    plan_path = resolve(source["plan_path"])
    verify_contract(plan_path, source["serialized_plan_sha256"])
    production_path = resolve(source["production_validation_path"])
    verify_contract(production_path, source["production_validation_sha256"])
    production = json.loads(production_path.read_text(encoding="utf-8"))
    if production.get("verdict") != "PASS" or production["plan"]["plan_sha256"] != source["canonical_plan_digest"]:
        raise LavPreparationError("terminal collection validation is not bound PASS")
    root = resolve(source["data_root"])
    rules = load_rules(config)
    decisions = load_decisions(baseline_config)
    lags = [int(config["availability"]["primary_lag_minutes"]), *map(int, config["availability"]["sensitivity_lag_minutes"])]
    requirements = source_requirements(decisions, lags)
    active = load_active_ledger(root, source["canonical_plan_digest"])
    index, source_files = load_source_index(root, requirements, set(decisions), active)
    selected = [
        select_features(row, rules[station], lag, index)
        for station, rows in decisions.items()
        for row in rows
        for lag in lags
    ]
    timezones = {
        station: contract["timezone"]
        for station, contract in baseline_config["stations"].items()
    }
    coverage = aggregate_coverage(selected, timezones)
    directory = resolve(config["outputs"]["directory"])
    coverage_path = directory / config["outputs"]["coverage"]
    coverage_fields = [
        "station", "calendar_month", "local_decision_time",
        "availability_lag_minutes", "selected_cycle", "forecast_age_minutes",
        "required_valid_count", "exclusion_reason", "decision_count", "complete_count",
    ]
    write_gzip_csv(coverage_path, coverage, coverage_fields)
    by_lag: dict[str, Any] = {}
    for lag in lags:
        rows = [row for row in selected if row["availability_lag_minutes"] == lag]
        reasons = Counter(row["exclusion_reason"] for row in rows)
        by_lag[str(lag)] = {
            "decision_count": len(rows),
            "complete_count": sum(bool(row["coverage_complete"]) for row in rows),
            "missing_count": sum(not bool(row["coverage_complete"]) for row in rows),
            "exclusion_reasons": dict(sorted(reasons.items())),
            "by_station": {
                station: {
                    "decision_count": sum(row["station"] == station for row in rows),
                    "complete_count": sum(row["station"] == station and row["coverage_complete"] for row in rows),
                }
                for station in sorted(decisions)
            },
        }
    summary = {
        "schema_version": 1,
        "verdict": "PASS_AVAILABILITY_ASSUMED_NOT_RECEIPT_CERTIFIED",
        "historical_receipt_certified": False,
        "selection_rows": len(selected),
        "baseline_decisions": sum(len(rows) for rows in decisions.values()),
        "baseline_station_dates": sum(len({row["event_local_date"] for row in rows}) for rows in decisions.values()),
        "source_objects_used": len(source_files),
        "availability_lags_minutes": lags,
        "by_lag": by_lag,
        "coverage_artifact": {
            "path": str(coverage_path.relative_to(ROOT)).replace("\\", "/"),
            "rows": len(coverage),
            "bytes": coverage_path.stat().st_size,
            "sha256": digest(coverage_path),
        },
        "checks": {
            "terminal_collection_pass_bound": True,
            "baseline_identities_bound": True,
            "schema_v2_only": True,
            "future_initializations_forbidden": True,
            "fixed_lag_enforced": True,
            "archive_last_modified_used_for_selection": False,
            "capture_time_used_for_selection": False,
            "fallback_to_older_run": False,
            "fixed_lst_window": True,
            "interpolation_used": False,
            "outcomes_used_for_selection_or_scored": False,
        },
    }
    summary_path = directory / config["outputs"]["availability_summary"]
    summary_path.write_bytes(canonical(summary))
    input_manifest = {
        "schema_version": 1,
        "experiment_config": {
            "path": str(config_path.relative_to(ROOT)).replace("\\", "/"),
            "sha256": digest(config_path),
        },
        "baseline": config["baseline"],
        "collection": {
            "canonical_plan_digest": source["canonical_plan_digest"],
            "serialized_plan_sha256": source["serialized_plan_sha256"],
            "production_validation_sha256": source["production_validation_sha256"],
            "terminal_verdict": production["verdict"],
        },
        "source_objects": source_files,
        "source_object_count": len(source_files),
        "note": "source hashes are terminal-verifier identities; relevant extracted file hashes were reread during preparation",
    }
    manifest_path = directory / config["outputs"]["input_manifest"]
    manifest_path.write_bytes(canonical(input_manifest))
    exposure = make_exposure_ledger(Path(baseline_paths["folds"]), decisions)
    exposure_path = directory / config["outputs"]["exposure_ledger"]
    exposure_path.write_bytes(canonical(exposure))
    summary["artifacts"] = {
        "input_manifest_sha256": digest(manifest_path),
        "exposure_ledger_sha256": digest(exposure_path),
    }
    summary_path.write_bytes(canonical(summary))
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    args = parser.parse_args()
    try:
        result = run(args.config.resolve())
    except (OSError, KeyError, ValueError, json.JSONDecodeError, LavPreparationError) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(
        f"{result['verdict']}: {result['baseline_decisions']} decisions; "
        f"{result['source_objects_used']} source objects"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
