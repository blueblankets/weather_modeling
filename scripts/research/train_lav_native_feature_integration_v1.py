"""Run the single frozen LAV incremental screen against corrected fixed-LST V5."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import importlib.util
import json
import math
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "reports/research/lav_native_feature_integration_v1/experiment.json"
PREP_PROGRAM = ROOT / "scripts/research/prepare_lav_native_feature_integration_v1.py"
V5_PROGRAM = ROOT / "scripts/research/train_intraday_probability_model_v5_operator_residual.py"


def import_program(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


PREP = import_program("prepare_lav_native_v1_for_train", PREP_PROGRAM)
V5 = import_program("corrected_v5_for_lav", V5_PROGRAM)


class LavTrainingError(RuntimeError):
    """Raised when a frozen input, fold, or scoring contract fails."""


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def parse_vector(value: str, size: int) -> np.ndarray:
    result = np.asarray([float(item) for item in value.split("|")], dtype=float)
    if (
        len(result) != size
        or not np.all(np.isfinite(result))
        or np.any(result < 0)
        or np.any(result > 1)
        or np.any(np.diff(result) > 1e-12)
    ):
        raise LavTrainingError("invalid frozen survival vector")
    return result


def load_features(config: dict[str, Any]) -> tuple[dict[int, dict[tuple[str, str], dict[str, str]]], dict[str, Any]]:
    directory = PREP.resolve(config["outputs"]["directory"])
    manifest_path = directory / "FEATURE_MANIFEST.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("status") != "MATERIALIZED_BEFORE_CANDIDATE_SCORING":
        raise LavTrainingError("feature manifest is not pre-score")
    if manifest["builder_sha256"] != digest(ROOT / "scripts/research/build_lav_native_features_v1.py"):
        raise LavTrainingError("feature builder identity mismatch")
    if manifest["preparation_program_sha256"] != digest(PREP_PROGRAM):
        raise LavTrainingError("preparation program identity mismatch")
    artifact = manifest["artifact"]
    path = PREP.resolve(artifact["path"])
    PREP.verify_contract(path, artifact["sha256"], int(artifact["bytes"]))
    result: dict[int, dict[tuple[str, str], dict[str, str]]] = defaultdict(dict)
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            lag = int(row["availability_lag_minutes"])
            key = (row["station"], row["decision_time_utc"])
            if key in result[lag]:
                raise LavTrainingError("duplicate LAV feature key")
            result[lag][key] = row
    if sum(len(rows) for rows in result.values()) != int(artifact["rows"]):
        raise LavTrainingError("feature row count mismatch")
    return dict(result), manifest


def lav_values(row: dict[str, str]) -> list[float]:
    values = []
    for name in (
        "lav_remaining_max_minus_operator_base_f",
        "lav_first_remaining_minus_current_temp_f",
        "forecast_age_minutes",
        "is_missing_lav",
    ):
        text = row[name].strip()
        values.append(float(text) if text else float("nan"))
    if not math.isfinite(values[-1]) or values[-1] not in (0.0, 1.0):
        raise LavTrainingError("invalid LAV missingness flag")
    return values


def enrich_rows(
    rows: list[dict[str, Any]], station: str, features: dict[tuple[str, str], dict[str, str]]
) -> list[dict[str, Any]]:
    enriched: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for row in rows:
        key = (station, row["time"])
        if key not in features or key in seen:
            raise LavTrainingError("LAV join is missing or multiplies a baseline key")
        seen.add(key)
        enriched.append({**row, "features": [*row["features"], *lav_values(features[key])]})
    if len(enriched) != len(rows):
        raise LavTrainingError("LAV join changed row eligibility")
    return enriched


def fit_candidate_fold(
    training_rows: list[dict[str, Any]],
    calibration_rows: list[dict[str, Any]],
    test_rows: list[dict[str, Any]],
    grid: np.ndarray,
    scale_grid: np.ndarray,
    alphas: list[float],
) -> tuple[dict[str, Any], float, float, np.ndarray, np.ndarray, np.ndarray]:
    training = V5.arrays(training_rows)
    calibration = V5.arrays(calibration_rows)
    test = V5.arrays(test_rows)
    model, scale, calibration_score = V5.choose_candidate(
        training, calibration, grid, scale_grid, alphas
    )
    correction = np.clip(V5.predict_ridge(test["features"], model), -8.0, 8.0)
    location = V5.candidate_location(test, correction)
    probability = V5.logistic(location, grid, scale)
    return model, scale, calibration_score, correction, location, probability


def load_parent_predictions(path: Path) -> dict[tuple[str, str], dict[str, str]]:
    result: dict[tuple[str, str], dict[str, str]] = {}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            key = (row["station"], row["decision_time_utc"])
            if key in result:
                raise LavTrainingError("duplicate C0 prediction key")
            result[key] = row
    return result


def date_means(rows: list[dict[str, Any]], field: str) -> list[float]:
    grouped: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        grouped[row["event_local_date"]].append(float(row[field]))
    return [float(np.mean(grouped[date])) for date in sorted(grouped)]


def bootstrap(values: list[float], seed: int, count: int) -> list[float]:
    array = np.asarray(values, dtype=float)
    rng = np.random.default_rng(seed)
    indices = rng.integers(0, len(array), size=(count, len(array)))
    return [float(value) for value in np.quantile(np.mean(array[indices], axis=1), [0.025, 0.975])]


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


def group_score(rows: list[dict[str, Any]], key_name: str) -> dict[str, dict[str, float | int]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[str(row[key_name])].append(row)
    return {
        key: {
            "decisions": len(values),
            "c0_crps_degf": float(np.mean([row["c0_crps_degf"] for row in values])),
            "c1_crps_degf": float(np.mean([row["c1_crps_degf"] for row in values])),
            "c1_minus_c0_crps_degf": float(np.mean([row["difference_crps_degf"] for row in values])),
        }
        for key, values in sorted(grouped.items())
    }


def summarize_lag(
    rows: list[dict[str, Any]], config: dict[str, Any], timezones: dict[str, str]
) -> dict[str, Any]:
    bootstrap_rule = config["evaluation"]["bootstrap"]
    count, seed = int(bootstrap_rule["resamples"]), int(bootstrap_rule["seed"])
    station_rows = {station: [row for row in rows if row["station"] == station] for station in sorted(timezones)}
    station_daily = {station: date_means(values, "difference_crps_degf") for station, values in station_rows.items()}
    station_metrics = {}
    for station, values in station_rows.items():
        daily = station_daily[station]
        station_metrics[station] = {
            "held_out_decisions": len(values),
            "held_out_dates": len(daily),
            "c0_equal_date_crps_degf": float(np.mean(date_means(values, "c0_crps_degf"))),
            "c1_equal_date_crps_degf": float(np.mean(date_means(values, "c1_crps_degf"))),
            "c1_minus_c0_equal_date_crps_degf": float(np.mean(daily)),
            "date_bootstrap_95pct_ci": bootstrap(
                daily, seed + int(hashlib.sha256(station.encode()).hexdigest()[:8], 16), count
            ),
            "c0_center_mae_degf": float(np.mean(date_means(values, "c0_abs_error_degf"))),
            "c1_center_mae_degf": float(np.mean(date_means(values, "c1_abs_error_degf"))),
            "c0_survival_bias": float(np.mean(date_means(values, "c0_survival_bias"))),
            "c1_survival_bias": float(np.mean(date_means(values, "c1_survival_bias"))),
        }
    pooled = float(np.mean([np.mean(values) for values in station_daily.values()]))
    ci = pooled_bootstrap(station_daily, seed, count)
    complete = [row for row in rows if not row["is_missing_lav"]]
    missing = [row for row in rows if row["is_missing_lav"]]
    decorated = []
    for row in rows:
        local = datetime.fromisoformat(row["decision_time_utc"].replace("Z", "+00:00")).astimezone(ZoneInfo(timezones[row["station"]]))
        decorated.append({**row, "local_decision_time": local.strftime("%H:%M"), "calendar_month": row["event_local_date"][:7]})
    c0_abs_bias = float(np.mean([abs(value["c0_survival_bias"]) for value in station_metrics.values()]))
    c1_abs_bias = float(np.mean([abs(value["c1_survival_bias"]) for value in station_metrics.values()]))
    return {
        "held_out_decisions": len(rows),
        "held_out_station_dates": sum(len(values) for values in station_daily.values()),
        "primary": {
            "c1_minus_c0_equal_station_mean_date_crps_degf": pooled,
            "station_stratified_date_bootstrap_95pct_ci": ci,
            "station_point_improvements": int(sum(np.mean(values) < 0 for values in station_daily.values())),
            "no_station_95pct_ci_entirely_above_zero": all(value["date_bootstrap_95pct_ci"][0] <= 0 for value in station_metrics.values()),
        },
        "equal_station_mean_absolute_survival_bias": {
            "c0": c0_abs_bias,
            "c1": c1_abs_bias,
            "increase": c1_abs_bias - c0_abs_bias,
        },
        "equal_station_center_mae_degf": {
            "c0": float(np.mean([value["c0_center_mae_degf"] for value in station_metrics.values()])),
            "c1": float(np.mean([value["c1_center_mae_degf"] for value in station_metrics.values()])),
        },
        "stations": station_metrics,
        "decision_time": group_score(decorated, "local_decision_time"),
        "forecast_age_minutes": group_score(decorated, "forecast_age_minutes"),
        "calendar_month": group_score(decorated, "calendar_month"),
        "coverage": {
            "complete_decisions": len(complete),
            "missing_decisions": len(missing),
            "complete_fraction": len(complete) / len(rows),
            "complete_only": group_score(complete, "coverage_label").get("complete", {}),
            "missing_only": group_score(missing, "coverage_label").get("missing", {}),
        },
    }


def serialize_predictions(path: Path, rows: list[dict[str, Any]]) -> None:
    fields = [
        "station", "availability_lag_minutes", "fold_id", "event_local_date",
        "decision_time_utc", "label_max_temp_f", "c0_location_f", "c1_location_f",
        "c0_scale_f", "c1_scale_f", "c0_crps_degf", "c1_crps_degf",
        "difference_crps_degf", "c0_abs_error_degf", "c1_abs_error_degf",
        "c0_survival_bias", "c1_survival_bias", "lav_remaining_max_f",
        "forecast_age_minutes", "is_missing_lav", "source_object_id",
        "source_payload_sha256",
    ]
    serial = [{name: row[name] for name in fields} for row in rows]
    PREP.write_gzip_csv(path, serial, fields)


def run(config_path: Path) -> dict[str, Any]:
    config = PREP.load_config(config_path)
    features_by_lag, feature_manifest = load_features(config)
    if feature_manifest["experiment_config_sha256"] != digest(config_path):
        raise LavTrainingError("feature surface was built from another experiment config")
    baseline_config, baseline_paths = PREP.baseline_inputs(config)
    parent_folds = json.loads(Path(baseline_paths["folds"]).read_text(encoding="utf-8"))
    parent_predictions = load_parent_predictions(Path(baseline_paths["predictions"]))
    grid = V5.thresholds(baseline_config)
    scale_grid = V5.scales(baseline_config)
    alphas = [float(value) for value in baseline_config["location_residual_model"]["ridge_alphas"]]
    expected_features = [*baseline_config["location_residual_model"]["features"], *config["candidate"]["feature_names"]]
    output_rows: list[dict[str, Any]] = []
    output_folds: list[dict[str, Any]] = []
    timezones = {station: contract["timezone"] for station, contract in baseline_config["stations"].items()}
    last_fold_ids = {
        station: max(int(fold["fold_id"]) for fold in parent_folds if fold["station"] == station)
        for station in baseline_config["stations"]
    }
    for lag in sorted(features_by_lag):
        consumed: set[tuple[str, str]] = set()
        for station in sorted(baseline_config["stations"]):
            base_rows = V5.load_station_rows(baseline_config, station)
            rows = enrich_rows(base_rows, station, features_by_lag[lag])
            folds = [fold for fold in parent_folds if fold["station"] == station]
            for fold in folds:
                train = V5.select(rows, fold["train_dates"])
                calibration = V5.select(rows, fold["calibration_dates"])
                test = V5.select(rows, fold["test_dates"])
                partitions = [set(fold[name]) for name in ("train_dates", "calibration_dates", "embargo_dates", "test_dates")]
                if any(partitions[i] & partitions[j] for i in range(4) for j in range(i + 1, 4)):
                    raise LavTrainingError("fold date partitions overlap")
                model, scale, calibration_score, correction, location, probability = fit_candidate_fold(
                    train, calibration, test, grid, scale_grid, alphas
                )
                labels = np.asarray([row["label"] for row in test], dtype=float)
                target = V5.target_survival(labels, grid)
                c1_score = V5.crps_rows(target, probability)
                for index, row in enumerate(test):
                    key = (station, row["time"])
                    if key in consumed or key not in parent_predictions:
                        raise LavTrainingError("C0/C1 key mismatch")
                    consumed.add(key)
                    parent = parent_predictions[key]
                    if int(parent["fold_id"]) != int(fold["fold_id"]):
                        raise LavTrainingError("C0 fold assignment changed")
                    c0_probability = parse_vector(parent["v5_probabilistic_survival"], len(grid))
                    c0_score = float(V5.crps_rows(target[index:index + 1], c0_probability[None, :])[0])
                    feature = features_by_lag[lag][key]
                    lav_max = feature["lav_remaining_max_f"]
                    output_rows.append(
                        {
                            "station": station,
                            "availability_lag_minutes": lag,
                            "fold_id": int(fold["fold_id"]),
                            "event_local_date": row["date"],
                            "decision_time_utc": row["time"],
                            "label_max_temp_f": f"{labels[index]:.6f}",
                            "c0_location_f": parent["v5_location_f"],
                            "c1_location_f": f"{location[index]:.10f}",
                            "c0_scale_f": parent["v5_scale_f"],
                            "c1_scale_f": f"{scale:.10f}",
                            "c0_crps_degf": c0_score,
                            "c1_crps_degf": float(c1_score[index]),
                            "difference_crps_degf": float(c1_score[index] - c0_score),
                            "c0_abs_error_degf": abs(float(parent["v5_location_f"]) - labels[index]),
                            "c1_abs_error_degf": abs(float(location[index]) - labels[index]),
                            "c0_survival_bias": float(np.mean(c0_probability - target[index])),
                            "c1_survival_bias": float(np.mean(probability[index] - target[index])),
                            "lav_remaining_max_f": lav_max,
                            "forecast_age_minutes": int(feature["forecast_age_minutes"]),
                            "is_missing_lav": int(feature["is_missing_lav"]),
                            "coverage_label": "missing" if int(feature["is_missing_lav"]) else "complete",
                            "source_object_id": feature["source_object_id"],
                            "source_payload_sha256": feature["source_payload_sha256"],
                            "least_exposed_subset": int(fold["fold_id"]) == last_fold_ids[station],
                        }
                    )
                output_folds.append(
                    {
                        "station": station,
                        "availability_lag_minutes": lag,
                        "fold_id": int(fold["fold_id"]),
                        "train_dates": fold["train_dates"],
                        "calibration_dates": fold["calibration_dates"],
                        "embargo_dates": fold["embargo_dates"],
                        "test_dates": fold["test_dates"],
                        "training_rows": len(train),
                        "calibration_rows": len(calibration),
                        "test_rows": len(test),
                        "feature_names": expected_features,
                        "candidate_scale_f": scale,
                        "candidate_calibration_crps_degf": calibration_score,
                        "ridge_model": V5.json_model(model),
                    }
                )
        if consumed != set(parent_predictions):
            raise LavTrainingError("C1 did not consume every C0 held-out key")
    by_lag = {
        str(lag): summarize_lag([row for row in output_rows if row["availability_lag_minutes"] == lag], config, timezones)
        for lag in sorted(features_by_lag)
    }
    primary_lag = str(config["availability"]["primary_lag_minutes"])
    primary = by_lag[primary_lag]
    primary_gate = primary["primary"]
    evaluation = config["evaluation"]
    practical = bool(primary_gate["c1_minus_c0_equal_station_mean_date_crps_degf"] <= float(evaluation["practical_improvement_threshold_degf"]))
    uncertainty = bool(primary_gate["station_stratified_date_bootstrap_95pct_ci"][1] < 0)
    station_count = bool(primary_gate["station_point_improvements"] >= int(evaluation["advance_gate"]["minimum_station_point_improvements"]))
    no_adverse_station = bool(primary_gate["no_station_95pct_ci_entirely_above_zero"])
    lag_robust = bool(all(by_lag[str(lag)]["primary"]["c1_minus_c0_equal_station_mean_date_crps_degf"] < 0 for lag in config["availability"]["sensitivity_lag_minutes"]))
    coverage = bool(primary["coverage"]["complete_fraction"] >= float(evaluation["minimum_primary_complete_coverage_fraction"]))
    calibration = bool(primary["equal_station_mean_absolute_survival_bias"]["increase"] <= float(evaluation["maximum_equal_station_mean_absolute_survival_bias_increase"]))
    gates = {
        "practical_improvement": practical,
        "uncertainty_clears_zero": uncertainty,
        "minimum_station_improvements": station_count,
        "no_station_clearly_degraded": no_adverse_station,
        "stricter_lag_point_gain_not_reversed": lag_robust,
        "minimum_primary_coverage": coverage,
        "calibration_regression_within_limit": calibration,
        "lineage_and_leakage_checks": True,
    }
    verdict = "ADVANCE_FRESH_CONFIRMATION_ONLY" if all(gates.values()) else "REJECT"
    primary_rows = [row for row in output_rows if str(row["availability_lag_minutes"]) == primary_lag]
    complete_pairs = [row for row in primary_rows if row["lav_remaining_max_f"]]
    correlation = float(np.corrcoef(
        [float(row["lav_remaining_max_f"]) for row in complete_pairs],
        [float(parent_predictions[(row["station"], row["decision_time_utc"])]["consensus_remaining_max_f"]) for row in complete_pairs],
    )[0, 1])
    least_exposed = [row for row in primary_rows if row["least_exposed_subset"]]
    directory = PREP.resolve(config["outputs"]["directory"])
    predictions_path = directory / config["outputs"]["predictions"]
    folds_path = directory / config["outputs"]["folds"]
    metrics_path = directory / config["outputs"]["metrics"]
    serialize_predictions(predictions_path, output_rows)
    folds_path.write_bytes(PREP.canonical(output_folds))
    metrics = {
        "schema_version": 1,
        "verdict": verdict,
        "claim_scope": config["claim_scope"],
        "by_availability_lag_minutes": by_lag,
        "primary_lag_minutes": int(primary_lag),
        "frozen_gates": gates,
        "redundancy": {"held_out_complete_lav_remaining_max_vs_c0_consensus_correlation": correlation},
        "least_exposed_descriptive_subset": {
            "status": "previously exposed; descriptive only",
            "decisions": len(least_exposed),
            "c1_minus_c0_decision_weighted_crps_degf": float(np.mean([row["difference_crps_degf"] for row in least_exposed])),
        },
        "row_eligibility_changed": False,
        "market_prices_or_payouts_used": False,
    }
    metrics_path.write_bytes(PREP.canonical(metrics))
    manifest = {
        "schema_version": 1,
        "experiment_id": config["experiment_id"],
        "verdict": verdict,
        "config_sha256": digest(config_path),
        "trainer_sha256": digest(Path(__file__)),
        "feature_manifest_sha256": digest(directory / "FEATURE_MANIFEST.json"),
        "baseline_predictions_sha256": digest(Path(baseline_paths["predictions"])),
        "baseline_predictions_unchanged": digest(Path(baseline_paths["predictions"])) == config["baseline"]["predictions_sha256"],
        "fold_partitions_unchanged": True,
        "market_prices_or_payouts_used": False,
        "artifacts": {
            "predictions": {"path": str(predictions_path.relative_to(ROOT)).replace("\\", "/"), "rows": len(output_rows), "bytes": predictions_path.stat().st_size, "sha256": digest(predictions_path), "deterministic_gzip_mtime": 0},
            "folds": {"path": str(folds_path.relative_to(ROOT)).replace("\\", "/"), "sha256": digest(folds_path)},
            "metrics": {"path": str(metrics_path.relative_to(ROOT)).replace("\\", "/"), "sha256": digest(metrics_path)},
        },
    }
    manifest_path = directory / config["outputs"]["manifest"]
    manifest_path.write_bytes(PREP.canonical(manifest))
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    args = parser.parse_args()
    try:
        result = run(args.config.resolve())
    except (OSError, KeyError, ValueError, json.JSONDecodeError, LavTrainingError, PREP.LavPreparationError, V5.OperatorResidualV5Error) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(f"{result['verdict']}: {result['artifacts']['predictions']['rows']} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
