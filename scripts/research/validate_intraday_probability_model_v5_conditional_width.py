"""Independently validate the frozen V5 conditional-width experiment."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import importlib.util
import json
import math
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs/intraday_probability_model_v5_conditional_width.json"
PARENT_PROGRAM = ROOT / "scripts/research/train_intraday_probability_model_v5_operator_residual.py"
SPEC = importlib.util.spec_from_file_location("validated_parent_v5", PARENT_PROGRAM)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("cannot import bound parent V5 implementation")
V5 = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(V5)


class ConditionalWidthValidationError(RuntimeError):
    """Raised when independent reconstruction disagrees with an artifact."""


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def resolve(value: str) -> Path:
    path = Path(value)
    return path.resolve() if path.is_absolute() else (ROOT / path).resolve()


def close(actual: float, expected: float, name: str, tolerance: float = 5e-8) -> None:
    if not math.isclose(float(actual), float(expected), rel_tol=0.0, abs_tol=tolerance):
        raise ConditionalWidthValidationError(f"{name} mismatch: {actual} != {expected}")


def vector(value: str, size: int, name: str) -> np.ndarray:
    try:
        result = np.asarray([float(item) for item in value.split("|")], dtype=float)
    except ValueError as exc:
        raise ConditionalWidthValidationError(f"invalid {name}") from exc
    if (
        len(result) != size
        or not np.all(np.isfinite(result))
        or np.any(result < 0)
        or np.any(result > 1)
        or np.any(np.diff(result) > 1e-12)
    ):
        raise ConditionalWidthValidationError(f"invalid {name}")
    return result


def row_progress(time_utc: str, timezone_name: str) -> float:
    local = datetime.fromisoformat(time_utc.replace("Z", "+00:00")).astimezone(ZoneInfo(timezone_name))
    minute = local.hour * 60 + local.minute
    if minute < 300 or minute > 1140:
        raise ConditionalWidthValidationError("decision outside local grid")
    return (minute - 300) / 840


def make_width_matrix(
    rows: list[dict[str, Any]], corrections: np.ndarray, timezone_name: str
) -> np.ndarray:
    result = []
    for row, correction in zip(rows, corrections, strict=True):
        features = row["features"]
        flags = features[17:21]
        if not all(math.isfinite(value) for value in flags):
            raise ConditionalWidthValidationError("nonfinite missingness flags")
        result.append(
            [
                row_progress(row["time"], timezone_name),
                max(0.0, row["consensus"] - row["maximum"]),
                features[3],
                features[13],
                float(sum(flags)),
                abs(float(correction)),
            ]
        )
    return np.asarray(result, dtype=float)


def weights(dates: list[str]) -> np.ndarray:
    counts = Counter(dates)
    return np.asarray([1.0 / counts[date] for date in dates], dtype=float)


def fit_ridge(
    matrix: np.ndarray, target: np.ndarray, dates: list[str], alpha: float
) -> dict[str, Any]:
    weight = weights(dates)
    medians = np.asarray([
        float(np.median(column[np.isfinite(column)])) if np.any(np.isfinite(column)) else 0.0
        for column in matrix.T
    ])
    filled = np.where(np.isfinite(matrix), matrix, medians[None, :])
    means = np.average(filled, axis=0, weights=weight)
    scales = np.sqrt(np.average((filled - means) ** 2, axis=0, weights=weight))
    scales[scales < 1e-12] = 1.0
    transformed = (filled - means) / scales
    intercept = float(np.average(target, weights=weight))
    gram = transformed.T @ (transformed * weight[:, None]) + alpha * np.eye(matrix.shape[1])
    coefficients = np.linalg.solve(gram, transformed.T @ (weight * (target - intercept)))
    return {
        "alpha": float(alpha), "medians": medians, "means": means,
        "scales": scales, "intercept": intercept, "coefficients": coefficients,
    }


def predict(matrix: np.ndarray, model: dict[str, Any]) -> np.ndarray:
    medians = np.asarray(model["medians"], dtype=float)
    means = np.asarray(model["means"], dtype=float)
    scales = np.asarray(model["scales"], dtype=float)
    filled = np.where(np.isfinite(matrix), matrix, medians[None, :])
    return float(model["intercept"]) + ((filled - means) / scales) @ np.asarray(model["coefficients"], dtype=float)


def scales(matrix: np.ndarray, model: dict[str, Any], multiplier: float, low: float, high: float) -> np.ndarray:
    return np.clip(np.exp(np.clip(predict(matrix, model), -20, 20)) * multiplier, low, high)


def logistic(location: np.ndarray, grid: np.ndarray, scale: np.ndarray) -> np.ndarray:
    logits = np.clip((location[:, None] - grid[None, :]) / scale[:, None], -40, 40)
    result = 1.0 / (1.0 + np.exp(-logits))
    if np.any(np.diff(result, axis=1) > 1e-12):
        raise ConditionalWidthValidationError("reconstructed probabilities are nonmonotone")
    return result


def crps(probability: np.ndarray, labels: np.ndarray, grid: np.ndarray) -> np.ndarray:
    target = (labels[:, None] >= grid[None, :]).astype(float)
    return np.sum((probability - target) ** 2, axis=1)


def equal_date(values: np.ndarray, dates: list[str]) -> float:
    grouped: dict[str, list[float]] = defaultdict(list)
    for date, value in zip(dates, values, strict=True):
        grouped[date].append(float(value))
    return float(np.mean([np.mean(grouped[date]) for date in sorted(grouped)]))


def multiplier_values(rule: dict[str, Any]) -> list[float]:
    start, end, step = [float(rule[key]) for key in ("start", "end", "step")]
    return [round(start + index * step, 10) for index in range(int(round((end - start) / step)) + 1)]


def reconstruct_selection(
    train_rows: list[dict[str, Any]], calibration_rows: list[dict[str, Any]],
    parent_model: dict[str, Any], timezone_name: str, grid: np.ndarray,
    config: dict[str, Any],
) -> tuple[dict[str, Any], float, float]:
    train = V5.arrays(train_rows)
    calibration = V5.arrays(calibration_rows)
    train_correction = np.clip(V5.predict_ridge(train["features"], parent_model), -8, 8)
    calibration_correction = np.clip(V5.predict_ridge(calibration["features"], parent_model), -8, 8)
    train_location = V5.candidate_location(train, train_correction)
    calibration_location = V5.candidate_location(calibration, calibration_correction)
    train_matrix = make_width_matrix(train_rows, train_correction, timezone_name)
    calibration_matrix = make_width_matrix(calibration_rows, calibration_correction, timezone_name)
    target = np.log(np.abs(train["labels"] - train_location) + 0.5)
    rule = config["conditional_width"]
    candidates: list[tuple[float, float, float, dict[str, Any]]] = []
    for alpha in [float(value) for value in rule["l2_candidates"]]:
        model = fit_ridge(train_matrix, target, train["dates"], alpha)
        for multiplier in multiplier_values(rule["calibration_multiplier_grid"]):
            scale = scales(calibration_matrix, model, multiplier, float(rule["minimum_scale_f"]), float(rule["maximum_scale_f"]))
            score = equal_date(crps(logistic(calibration_location, grid, scale), calibration["labels"], grid), calibration["dates"])
            candidates.append((score, -alpha, multiplier, model))
    score, _negative_alpha, multiplier, model = min(candidates, key=lambda item: item[:3])
    return model, float(multiplier), float(score)


def compare_model(actual: dict[str, Any], expected: dict[str, Any]) -> None:
    for key in ("alpha", "intercept"):
        close(actual[key], expected[key], f"width model {key}", 1e-10)
    for key in ("medians", "means", "scales", "coefficients"):
        if not np.allclose(np.asarray(actual[key]), np.asarray(expected[key]), atol=1e-10, rtol=0):
            raise ConditionalWidthValidationError(f"width model {key} mismatch")


def date_values(rows: list[dict[str, Any]], values: list[float]) -> list[float]:
    grouped: dict[str, list[float]] = defaultdict(list)
    for row, value in zip(rows, values, strict=True):
        grouped[row["event_local_date"]].append(float(value))
    return [float(np.mean(grouped[key])) for key in sorted(grouped)]


def bootstrap(values: list[float], seed: int, count: int) -> list[float]:
    array = np.asarray(values)
    rng = np.random.default_rng(seed)
    indices = rng.integers(0, len(array), size=(count, len(array)))
    return [float(value) for value in np.quantile(np.mean(array[indices], axis=1), [0.025, 0.975])]


def run(config: dict[str, Any], config_path: Path) -> dict[str, Any]:
    if config.get("status") != "PREDECLARED_BEFORE_EXECUTION":
        raise ConditionalWidthValidationError("config not frozen")
    parent = config["parent_v5"]
    paths = {name: resolve(parent[f"{name}_path"]) for name in ("config", "manifest", "folds", "predictions")}
    for name, path in paths.items():
        if digest(path) != parent[f"{name}_sha256"]:
            raise ConditionalWidthValidationError(f"parent {name} identity mismatch")
    if paths["predictions"].stat().st_size != int(parent["predictions_bytes"]):
        raise ConditionalWidthValidationError("parent prediction byte mismatch")
    parent_config = json.loads(paths["config"].read_text(encoding="utf-8"))
    parent_manifest = json.loads(paths["manifest"].read_text(encoding="utf-8"))
    if digest(PARENT_PROGRAM) != parent_manifest["program_sha256"]:
        raise ConditionalWidthValidationError("parent trainer mismatch")
    parent_folds = json.loads(paths["folds"].read_text(encoding="utf-8"))
    parent_predictions: dict[tuple[str, str], dict[str, str]] = {}
    with gzip.open(paths["predictions"], "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            parent_predictions[(row["station"], row["decision_time_utc"])] = row

    directory = resolve(config["outputs"]["directory"])
    manifest_path = directory / config["outputs"]["manifest"]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest["config_sha256"] != digest(config_path) or manifest["program_sha256"] != digest(ROOT / "scripts/research/train_intraday_probability_model_v5_conditional_width.py"):
        raise ConditionalWidthValidationError("candidate producer identity mismatch")
    artifact_paths = {
        name: resolve(contract["path"])
        for name, contract in manifest["artifacts"].items()
    }
    for name, path in artifact_paths.items():
        contract = manifest["artifacts"][name]
        if digest(path) != contract["sha256"]:
            raise ConditionalWidthValidationError(f"candidate {name} hash mismatch")
        if "bytes" in contract and path.stat().st_size != int(contract["bytes"]):
            raise ConditionalWidthValidationError(f"candidate {name} byte mismatch")
    folds = json.loads(artifact_paths["folds"].read_text(encoding="utf-8"))
    metrics = json.loads(artifact_paths["metrics"].read_text(encoding="utf-8"))
    predictions: dict[tuple[str, str], dict[str, str]] = {}
    with gzip.open(artifact_paths["predictions"], "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            key = (row["station"], row["decision_time_utc"])
            if key in predictions:
                raise ConditionalWidthValidationError("duplicate candidate prediction")
            predictions[key] = row
    if set(predictions) != set(parent_predictions):
        raise ConditionalWidthValidationError("candidate/parent prediction coverage mismatch")

    grid_rule = config["evaluation"]["threshold_grid"]
    grid = np.arange(grid_rule["start_f"], grid_rule["end_f"] + 1, grid_rule["step_f"], dtype=float)
    low, high = float(config["conditional_width"]["minimum_scale_f"]), float(config["conditional_width"]["maximum_scale_f"])
    station_daily: dict[str, list[float]] = {}
    reconstructed_rows = 0
    for station in sorted(parent_config["stations"]):
        timezone_name = parent_config["stations"][station]["timezone"]
        source_rows = V5.load_station_rows(parent_config, station)
        station_differences: list[float] = []
        station_rows: list[dict[str, Any]] = []
        station_values: list[float] = []
        candidate_folds = [fold for fold in folds if fold["station"] == station]
        matching_parent = [fold for fold in parent_folds if fold["station"] == station]
        if len(candidate_folds) != len(matching_parent):
            raise ConditionalWidthValidationError("candidate fold count mismatch")
        for fold, parent_fold in zip(candidate_folds, matching_parent, strict=True):
            for key in ("fold_id", "train_dates", "calibration_dates", "embargo_dates", "test_dates"):
                if fold[key] != parent_fold[key]:
                    raise ConditionalWidthValidationError(f"fold {key} changed")
            train_rows = V5.select(source_rows, parent_fold["train_dates"])
            calibration_rows = V5.select(source_rows, parent_fold["calibration_dates"])
            test_rows = V5.select(source_rows, parent_fold["test_dates"])
            selected_model, selected_multiplier, selected_score = reconstruct_selection(
                train_rows, calibration_rows, parent_fold["ridge_model"], timezone_name, grid, config
            )
            compare_model(fold["width_model"], selected_model)
            close(fold["calibration_multiplier"], selected_multiplier, "calibration multiplier", 1e-12)
            close(fold["conditional_calibration_crps_degf"], selected_score, "calibration CRPS", 1e-10)
            test = V5.arrays(test_rows)
            correction = np.clip(V5.predict_ridge(test["features"], parent_fold["ridge_model"]), -8, 8)
            location = V5.candidate_location(test, correction)
            matrix = make_width_matrix(test_rows, correction, timezone_name)
            scale = scales(matrix, selected_model, selected_multiplier, low, high)
            probability = logistic(location, grid, scale)
            for index, source in enumerate(test_rows):
                key = (station, source["time"])
                row = predictions[key]
                parent_row = parent_predictions[key]
                if row["fixed_v5_survival"] != parent_row["v5_probabilistic_survival"]:
                    raise ConditionalWidthValidationError("frozen parent probability changed")
                close(row["frozen_v5_location_f"], location[index], "frozen location")
                close(row["conditional_scale_f"], scale[index], "conditional scale")
                close(row["decision_progress_fraction"], matrix[index, 0], "decision progress")
                actual_probability = vector(row["conditional_width_survival"], len(grid), "conditional probabilities")
                if not np.allclose(actual_probability, probability[index], atol=5e-10, rtol=0):
                    raise ConditionalWidthValidationError("conditional probability mismatch")
                fixed_probability = vector(row["fixed_v5_survival"], len(grid), "fixed probabilities")
                fixed_score = crps(fixed_probability[None, :], test["labels"][index:index+1], grid)[0]
                conditional_score = crps(actual_probability[None, :], test["labels"][index:index+1], grid)[0]
                station_rows.append(row)
                station_values.append(float(conditional_score - fixed_score))
                reconstructed_rows += 1
        station_daily[station] = date_values(station_rows, station_values)
        stored = metrics["stations"][station]
        close(stored["equal_date_conditional_minus_fixed_crps_degf"], np.mean(station_daily[station]), f"{station} score")
        expected_ci = bootstrap(
            station_daily[station],
            int(config["evaluation"]["bootstrap"]["seed"]) + int(hashlib.sha256(station.encode()).hexdigest()[:8], 16),
            int(config["evaluation"]["bootstrap"]["resamples"]),
        )
        for actual, expected in zip(stored["date_bootstrap_95pct_ci"], expected_ci, strict=True):
            close(actual, expected, f"{station} bootstrap", 1e-9)

    bootstrap_rule = config["evaluation"]["bootstrap"]
    sorted_stations = sorted(station_daily)
    pooled = float(np.mean([np.mean(station_daily[station]) for station in sorted_stations]))
    rng = np.random.default_rng(int(bootstrap_rule["seed"]))
    draws = []
    for _ in range(int(bootstrap_rule["resamples"])):
        draws.append(float(np.mean([
            np.mean(np.asarray(station_daily[station])[rng.integers(0, len(station_daily[station]), len(station_daily[station]))])
            for station in sorted_stations
        ])))
    pooled_ci = [float(value) for value in np.quantile(draws, [0.025, 0.975])]
    primary = metrics["primary_comparison"]
    close(primary["conditional_minus_fixed_equal_station_mean_date_crps_degf"], pooled, "pooled score")
    for actual, expected in zip(primary["station_stratified_date_bootstrap_95pct_ci"], pooled_ci, strict=True):
        close(actual, expected, "pooled bootstrap", 1e-9)
    leave_one_out = {
        station: float(np.mean([np.mean(station_daily[other]) for other in sorted_stations if other != station]))
        for station in sorted_stations
    }
    for station, expected in leave_one_out.items():
        close(metrics["leave_one_station_out"][station], expected, f"leave out {station}")
    improvements = int(sum(np.mean(values) < 0 for values in station_daily.values()))
    no_adverse = all(metrics["stations"][station]["date_bootstrap_95pct_ci"][0] <= 0 for station in sorted_stations)
    passes = pooled_ci[1] < 0 and improvements >= int(config["evaluation"]["advance_gate"]["minimum_station_point_improvements"]) and no_adverse and all(value < 0 for value in leave_one_out.values())
    verdict = "PASS_V5_CONDITIONAL_WIDTH_ENGINEERING_GATE" if passes else "NO_GO_V5_CONDITIONAL_WIDTH_ENGINEERING_GATE"
    if verdict != metrics["verdict"] or verdict != manifest["verdict"]:
        raise ConditionalWidthValidationError("verdict mismatch")

    validation = {
        "schema_version": 1,
        "validation_id": "intraday_probability_model_v5_conditional_width_validation_v1",
        "verdict": "PASS",
        "validated_model_verdict": verdict,
        "config_sha256": digest(config_path),
        "model_manifest_sha256": digest(manifest_path),
        "prediction_sha256": digest(artifact_paths["predictions"]),
        "prediction_rows": reconstructed_rows,
        "reconstructed_primary_comparison": {
            "conditional_minus_fixed_equal_station_mean_date_crps_degf": pooled,
            "station_stratified_date_bootstrap_95pct_ci": pooled_ci,
            "station_point_improvements": improvements,
            "every_leave_one_station_out_point_difference_below_zero": all(value < 0 for value in leave_one_out.values()),
        },
        "checks": {
            "input_and_artifact_identities": "PASS",
            "fold_partitions_unchanged": "PASS",
            "training_only_width_fit_and_calibration_selection": "PASS",
            "parent_locations_and_fixed_probabilities_unchanged": "PASS",
            "conditional_scales_and_probabilities": "PASS",
            "station_pooled_bootstrap_influence_and_gate": "PASS",
            "market_prices_or_payouts_used": False,
        },
        "validator_program_sha256": digest(Path(__file__)),
    }
    output = directory / config["outputs"]["validation"]
    output.write_bytes(canonical(validation))
    return validation


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    args = parser.parse_args()
    try:
        config_path = args.config.resolve()
        config = json.loads(config_path.read_text(encoding="utf-8"))
        result = run(config, config_path)
    except (OSError, KeyError, ValueError, json.JSONDecodeError, ConditionalWidthValidationError, V5.OperatorResidualV5Error) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(f"PASS: {result['validated_model_verdict']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
