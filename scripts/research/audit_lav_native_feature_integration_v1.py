"""Independently audit the frozen LAV incremental-screen artifacts."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import importlib.util
import json
import math
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "reports/research/lav_native_feature_integration_v1/experiment.json"
TRAIN_PROGRAM = ROOT / "scripts/research/train_lav_native_feature_integration_v1.py"
SPEC = importlib.util.spec_from_file_location("lav_train_for_audit", TRAIN_PROGRAM)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("cannot import LAV trainer")
TRAIN = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(TRAIN)


class LavAuditError(RuntimeError):
    """Raised when independent reconstruction finds a mismatch."""


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def close(actual: float, expected: float, name: str, tolerance: float = 2e-8) -> None:
    if not math.isclose(float(actual), float(expected), rel_tol=0.0, abs_tol=tolerance):
        raise LavAuditError(f"{name} mismatch: {actual} != {expected}")


def logistic(location: float, grid: np.ndarray, scale: float) -> np.ndarray:
    logits = np.clip((float(location) - grid) / float(scale), -40.0, 40.0)
    result = 1.0 / (1.0 + np.exp(-logits))
    if np.any(np.diff(result) > 1e-12):
        raise LavAuditError("nonmonotone reconstructed survival")
    return result


def load_rows(path: Path) -> list[dict[str, str]]:
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def date_values(rows: list[dict[str, str]], field: str) -> list[float]:
    grouped: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        grouped[row["event_local_date"]].append(float(row[field]))
    return [float(np.mean(grouped[date])) for date in sorted(grouped)]


def pooled_bootstrap(station_daily: dict[str, list[float]], seed: int, count: int) -> list[float]:
    rng = np.random.default_rng(seed)
    arrays = [np.asarray(station_daily[station], dtype=float) for station in sorted(station_daily)]
    draws = np.empty(count)
    for index in range(count):
        draws[index] = float(np.mean([
            np.mean(values[rng.integers(0, len(values), size=len(values))])
            for values in arrays
        ]))
    return [float(value) for value in np.quantile(draws, [0.025, 0.975])]


def expected_initialization(decision: datetime, lag: int) -> datetime:
    cutoff = decision - timedelta(minutes=lag)
    result = cutoff.replace(minute=30, second=0, microsecond=0)
    return result - timedelta(hours=1) if result > cutoff else result


def audit_source_samples(
    feature_rows: list[dict[str, str]], rules: dict[str, Any], source_root: Path
) -> list[dict[str, Any]]:
    complete = [row for row in feature_rows if row["availability_lag_minutes"] == "30" and row["coverage_complete"] == "true"]
    choices = []
    for station in ("KATL", "KPHX", "KSEA"):
        rows = [row for row in complete if row["station"] == station]
        choices.extend([rows[0], rows[len(rows) // 2], rows[-1]])
    audited = []
    for row in choices:
        decision = TRAIN.PREP.parse_utc(row["decision_time_utc"])
        initialization = TRAIN.PREP.parse_utc(row["selected_initialization_utc"])
        if initialization != expected_initialization(decision, 30):
            raise LavAuditError("sample selected wrong initialization")
        if TRAIN.PREP.parse_utc(row["selected_availability_time_utc"]) > decision:
            raise LavAuditError("sample selected unavailable run")
        parts = row["source_object_id"].split("/")
        extracted = source_root / "extracted_v2" / parts[1] / f"lmp_lavtxt.{parts[1]}.{parts[2]}z.gz.jsonl.gz"
        record = None
        with gzip.open(extracted, "rt", encoding="utf-8") as handle:
            for line in handle:
                candidate = json.loads(line)
                if candidate["station"] == row["station"] and candidate["model_initialization_utc"] == row["selected_initialization_utc"]:
                    record = candidate
                    break
        if record is None or record["source_payload_sha256"] != row["source_payload_sha256"]:
            raise LavAuditError("sample source identity mismatch")
        raw_source = source_root / "source" / parts[1] / f"lmp_lavtxt.{parts[1]}.{parts[2]}z.gz"
        if digest(raw_source) != record["source_payload_sha256"]:
            raise LavAuditError("sample raw source SHA-256 mismatch")
        required = TRAIN.PREP.required_valid_times(
            decision,
            TRAIN.PREP.settlement_end(row["event_local_date"], rules[row["station"]]),
        )
        values = {
            TRAIN.PREP.parse_utc(timestamp): value
            for timestamp, value in zip(record["valid_times_utc"], record["temperature_2m_f"], strict=True)
        }
        if any(timestamp not in values or values[timestamp] is None for timestamp in required):
            raise LavAuditError("sample required coverage mismatch")
        direct = [float(values[timestamp]) for timestamp in required]
        close(float(row["lav_first_remaining_f"]), direct[0], "sample first remaining", 1e-9)
        close(float(row["lav_remaining_max_f"]), max(direct), "sample remaining max", 1e-9)
        audited.append(
            {
                "station": row["station"],
                "event_local_date": row["event_local_date"],
                "decision_time_utc": row["decision_time_utc"],
                "source_object_id": row["source_object_id"],
                "source_payload_sha256": row["source_payload_sha256"],
                "raw_source_bytes": raw_source.stat().st_size,
                "selected_initialization_utc": row["selected_initialization_utc"],
                "required_valid_count": len(required),
                "reconstructed_lav_remaining_max_f": max(direct),
            }
        )
    return audited


def run(config_path: Path) -> dict[str, Any]:
    config = json.loads(config_path.read_text(encoding="utf-8"))
    directory = TRAIN.PREP.resolve(config["outputs"]["directory"])
    manifest_path = directory / config["outputs"]["manifest"]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest["config_sha256"] != digest(config_path) or manifest["trainer_sha256"] != digest(TRAIN_PROGRAM):
        raise LavAuditError("producer identity mismatch")
    artifact_paths = {
        name: TRAIN.PREP.resolve(contract["path"])
        for name, contract in manifest["artifacts"].items()
    }
    for name, path in artifact_paths.items():
        contract = manifest["artifacts"][name]
        if digest(path) != contract["sha256"]:
            raise LavAuditError(f"{name} hash mismatch")
        if "bytes" in contract and path.stat().st_size != int(contract["bytes"]):
            raise LavAuditError(f"{name} byte mismatch")
    if manifest["baseline_predictions_sha256"] != config["baseline"]["predictions_sha256"]:
        raise LavAuditError("C0 prediction hash changed")
    baseline_path = TRAIN.PREP.resolve(config["baseline"]["predictions_path"])
    if digest(baseline_path) != config["baseline"]["predictions_sha256"]:
        raise LavAuditError("C0 file no longer matches predeclaration")
    baseline = TRAIN.load_parent_predictions(baseline_path)
    predictions = load_rows(artifact_paths["predictions"])
    metrics = json.loads(artifact_paths["metrics"].read_text(encoding="utf-8"))
    folds = json.loads(artifact_paths["folds"].read_text(encoding="utf-8"))
    baseline_config = json.loads(TRAIN.PREP.resolve(config["baseline"]["config_path"]).read_text(encoding="utf-8"))
    grid = TRAIN.V5.thresholds(baseline_config)
    lags = [int(config["availability"]["primary_lag_minutes"]), *map(int, config["availability"]["sensitivity_lag_minutes"])]
    by_lag_rows = {lag: [row for row in predictions if int(row["availability_lag_minutes"]) == lag] for lag in lags}
    reconstructed = 0
    for lag, rows in by_lag_rows.items():
        keys = [(row["station"], row["decision_time_utc"]) for row in rows]
        if len(keys) != len(set(keys)) or set(keys) != set(baseline):
            raise LavAuditError(f"row eligibility or key uniqueness changed at lag {lag}")
        for row in rows:
            key = (row["station"], row["decision_time_utc"])
            parent = baseline[key]
            if row["c0_location_f"] != parent["v5_location_f"] or row["c0_scale_f"] != parent["v5_scale_f"]:
                raise LavAuditError("C0 location or scale changed")
            label = float(row["label_max_temp_f"])
            target = (label >= grid).astype(float)
            c0 = TRAIN.parse_vector(parent["v5_probabilistic_survival"], len(grid))
            c1 = logistic(float(row["c1_location_f"]), grid, float(row["c1_scale_f"]))
            close(float(row["c0_crps_degf"]), float(np.sum((c0 - target) ** 2)), "C0 CRPS", 1e-8)
            close(float(row["c1_crps_degf"]), float(np.sum((c1 - target) ** 2)), "C1 CRPS", 1e-7)
            close(float(row["difference_crps_degf"]), float(row["c1_crps_degf"]) - float(row["c0_crps_degf"]), "paired CRPS", 1e-12)
            reconstructed += 1
        station_daily = {
            station: date_values([row for row in rows if row["station"] == station], "difference_crps_degf")
            for station in sorted(baseline_config["stations"])
        }
        pooled = float(np.mean([np.mean(values) for values in station_daily.values()]))
        stored = metrics["by_availability_lag_minutes"][str(lag)]["primary"]
        close(pooled, stored["c1_minus_c0_equal_station_mean_date_crps_degf"], f"lag {lag} pooled", 1e-12)
        bootstrap_rule = config["evaluation"]["bootstrap"]
        ci = pooled_bootstrap(station_daily, int(bootstrap_rule["seed"]), int(bootstrap_rule["resamples"]))
        for actual, expected in zip(stored["station_stratified_date_bootstrap_95pct_ci"], ci, strict=True):
            close(actual, expected, f"lag {lag} bootstrap", 1e-12)
    parent_folds = json.loads(TRAIN.PREP.resolve(config["baseline"]["folds_path"]).read_text(encoding="utf-8"))
    parent_keys = {(row["station"], int(row["fold_id"])): row for row in parent_folds}
    for fold in folds:
        key = (fold["station"], int(fold["fold_id"]))
        if key not in parent_keys:
            raise LavAuditError("candidate fold absent from C0")
        parent = parent_keys[key]
        for field in ("train_dates", "calibration_dates", "embargo_dates", "test_dates"):
            if fold[field] != parent[field]:
                raise LavAuditError(f"fold {field} changed")
        sets = [set(fold[field]) for field in ("train_dates", "calibration_dates", "embargo_dates", "test_dates")]
        if any(sets[i] & sets[j] for i in range(4) for j in range(i + 1, 4)):
            raise LavAuditError("fold boundary leakage")
        if max(fold["train_dates"] + fold["calibration_dates"]) >= min(fold["test_dates"]):
            raise LavAuditError("nonchronological fit/test boundary")
    feature_manifest_path = directory / "FEATURE_MANIFEST.json"
    feature_manifest = json.loads(feature_manifest_path.read_text(encoding="utf-8"))
    if digest(feature_manifest_path) != manifest["feature_manifest_sha256"]:
        raise LavAuditError("feature manifest changed after scoring")
    feature_path = TRAIN.PREP.resolve(feature_manifest["artifact"]["path"])
    feature_rows = load_rows(feature_path)
    rules_path = TRAIN.PREP.resolve(config["settlement_window"]["rules_path"])
    if digest(rules_path) != config["settlement_window"]["rules_sha256"]:
        raise LavAuditError("settlement rules changed")
    rules = json.loads(rules_path.read_text(encoding="utf-8"))["rules"]
    source_samples = audit_source_samples(feature_rows, rules, TRAIN.PREP.resolve(config["lav_source"]["data_root"]))
    primary = metrics["by_availability_lag_minutes"][str(config["availability"]["primary_lag_minutes"])]
    leave_one_out = {
        station: float(np.mean([
            values["c1_minus_c0_equal_date_crps_degf"]
            for other, values in primary["stations"].items()
            if other != station
        ]))
        for station in primary["stations"]
    }
    if not all(value < 0 for value in leave_one_out.values()):
        raise LavAuditError("pooled gain depends on one station")
    audit = {
        "schema_version": 1,
        "verdict": "PASS",
        "validated_experiment_verdict": metrics["verdict"],
        "config_sha256": digest(config_path),
        "manifest_sha256": digest(manifest_path),
        "predictions_sha256": digest(artifact_paths["predictions"]),
        "prediction_rows_reconstructed": reconstructed,
        "source_samples": source_samples,
        "leave_one_station_out_primary_difference": leave_one_out,
        "checks": {
            "input_and_output_hashes": "PASS",
            "C0_predictions_byte_unchanged": "PASS",
            "C0_C1_keys_and_row_eligibility_equal": "PASS",
            "paired_scores_and_grouped_bootstrap_reconstructed": "PASS",
            "fold_dates_match_C0_and_are_chronologically_disjoint": "PASS",
            "fixed_lst_source_selection_samples": "PASS",
            "availability_rule_samples": "PASS",
            "station_influence_not_single_station_dependent": "PASS",
            "all_lag_sensitivities_reconstructed": "PASS",
            "market_prices_or_payouts_used": False,
        },
        "auditor_sha256": digest(Path(__file__)),
    }
    output = directory / config["outputs"]["audit"]
    output.write_bytes(TRAIN.PREP.canonical(audit))
    return audit


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    args = parser.parse_args()
    try:
        result = run(args.config.resolve())
    except (OSError, KeyError, ValueError, json.JSONDecodeError, LavAuditError, TRAIN.LavTrainingError) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(f"PASS: {result['validated_experiment_verdict']}; {result['prediction_rows_reconstructed']} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
