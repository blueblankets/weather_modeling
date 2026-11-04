"""Preflight and score a fixed Huber-loss center correction on frozen C1+B."""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import importlib.util
import io
import json
import math
import os
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "reports/research/huber_residual_center_v1/config.json"
OUTPUT_ROOT = ROOT / "reports/research/huber_residual_center_v1"


class HuberExperimentError(RuntimeError):
    """A frozen identity, chronology, parent-reproduction, or scoring contract failed."""


def digest(path: Path) -> str:
    result = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            result.update(block)
    return result.hexdigest()


def resolve(value: str | Path) -> Path:
    path = Path(value)
    return path.resolve() if path.is_absolute() else (ROOT / path).resolve()


def verify(path: Path, spec: dict[str, Any]) -> None:
    if not path.is_file():
        raise HuberExperimentError(f"missing frozen input: {path}")
    if path.stat().st_size != int(spec["bytes"]):
        raise HuberExperimentError(f"byte-count mismatch: {path}")
    if digest(path) != spec["sha256"]:
        raise HuberExperimentError(f"sha256 mismatch: {path}")


def load_module(path: Path, name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise HuberExperimentError(f"cannot load module: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def canonical_key(row: dict[str, Any]) -> tuple[str, str, str]:
    return row["station"], row["date"], row["time"]


def load_b_predictions(path: Path) -> dict[tuple[str, int, str, str], dict[str, str]]:
    result: dict[tuple[str, int, str, str], dict[str, str]] = {}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        required = {
            "station", "fold_id", "event_local_date", "decision_time_utc",
            "local_time", "candidate_location_f",
            "candidate_scale_f", "candidate_crps_degf", "candidate_abs_error_degf",
        }
        if not required.issubset(reader.fieldnames or []):
            raise HuberExperimentError("frozen B prediction schema changed")
        for row in reader:
            key = (
                row["station"], int(row["fold_id"]),
                row["event_local_date"], row["decision_time_utc"],
            )
            if key in result:
                raise HuberExperimentError(f"duplicate B OOF prediction key: {key}")
            result[key] = row
    return result


def load_b_artifacts(config: dict[str, Any]) -> tuple[dict[str, Any], dict[tuple[str, int, str, str], dict[str, str]], dict[tuple[str, int], dict[str, Any]]]:
    manifest_spec = config["inputs"]["b_oof_manifest"]
    path = resolve(manifest_spec["path"])
    verify(path, manifest_spec)
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if manifest.get("status") != "SCORED_FROZEN_COMPARISON" or manifest.get("family") != "B":
        raise HuberExperimentError("frozen B score manifest status/family changed")

    artifact_paths: dict[str, Path] = {}
    for name in ("predictions", "folds"):
        spec = config["inputs"][f"b_oof_{name}"]
        recorded = manifest["artifacts"][name]
        if int(recorded["bytes"]) != int(spec["bytes"]) or recorded["sha256"] != spec["sha256"]:
            raise HuberExperimentError(f"B score manifest identity differs for {name}")
        if resolve(recorded["path"]) != resolve(spec["path"]):
            raise HuberExperimentError(f"B score manifest path differs for {name}")
        artifact_path = resolve(spec["path"])
        verify(artifact_path, spec)
        artifact_paths[name] = artifact_path

    predictions = load_b_predictions(artifact_paths["predictions"])
    folds: dict[tuple[str, int], dict[str, Any]] = {}
    for row in json.loads(artifact_paths["folds"].read_text(encoding="utf-8")):
        key = (row["station"], int(row["fold_id"]))
        if key in folds:
            raise HuberExperimentError(f"duplicate B fold: {key}")
        folds[key] = row
    if len(predictions) != int(config["inputs"]["b_oof_predictions"]["rows"]):
        raise HuberExperimentError("B OOF row count changed")
    return manifest, predictions, folds


def attach_b(
    rows: list[dict[str, Any]], side: dict[tuple[str, str, str], list[float]],
) -> list[dict[str, Any]]:
    result = []
    for row in rows:
        key = canonical_key(row)
        if key not in side:
            raise HuberExperimentError(f"missing B sidecar key: {key}")
        features = list(row["features"]) + list(side[key])
        if len(features) != 29:
            raise HuberExperimentError("C1+B feature width is not 29")
        copied = dict(row)
        copied["features"] = features
        result.append(copied)
    return result


def build_context(config_path: Path) -> dict[str, Any]:
    config = json.loads(config_path.read_text(encoding="utf-8"))
    if config.get("status") != "PREDECLARED_NO_CANDIDATE_SCORING":
        raise HuberExperimentError("protocol is not frozen before candidate scoring")
    policy = config.get("collection_policy", {})
    if policy.get("existing_data_only") is not True or any(
        policy.get(name) is not False
        for name in ("network_access", "downloads", "collectors", "market_prices_or_payouts")
    ):
        raise HuberExperimentError("existing-data-only policy or market-data exclusion changed")

    for name, spec in config["inputs"].items():
        verify(resolve(spec["path"]), spec)

    family_config_path = resolve(config["inputs"]["feature_family_config"]["path"])
    family_config = json.loads(family_config_path.read_text(encoding="utf-8"))
    c1_root = Path(config["resolution"]["c1_baseline_artifact_root"]).resolve()
    family_config["parent"]["baseline_config_path"] = str(
        c1_root / family_config["parent"]["baseline_config_path"]
    )
    for artifact in family_config["parent"]["artifacts"].values():
        artifact["path"] = str(c1_root / artifact["path"])

    family_script_path = resolve(config["inputs"]["feature_family_scorer"]["path"])
    family = load_module(family_script_path, "frozen_c1b_feature_family")
    base, baseline_config, _, c1_folds, _, by_station, side, _, _, _, feature_columns = family.prepare(
        family_config, "B"
    )
    expected_columns = [
        "hrrr_obs_residual_f", "hrrr_obs_residual_innovation_f",
        "gfs_obs_residual_f", "gfs_obs_residual_innovation_f",
    ]
    if feature_columns != expected_columns:
        raise HuberExperimentError("B sidecar feature identity/order changed")
    if len(side) != 1_332_318:
        raise HuberExperimentError("physical B sidecar row count changed")

    b_manifest, b_predictions, b_folds = load_b_artifacts(config)
    c1_fold_map: dict[tuple[str, int], dict[str, Any]] = {}
    expected_keys: set[tuple[str, int, str, str]] = set()
    for fold in c1_folds:
        fold_key = (fold["station"], int(fold["fold_id"]))
        if fold_key in c1_fold_map:
            raise HuberExperimentError(f"duplicate C1 fold: {fold_key}")
        c1_fold_map[fold_key] = fold
        test_rows = base.rows_for_dates(by_station[fold["station"]], fold["test_dates"])
        for row in test_rows:
            expected_keys.add((fold_key[0], fold_key[1], row["date"], row["time"]))
    if len(c1_fold_map) != int(config["preflight_gate"]["fold_count"]):
        raise HuberExperimentError("frozen fold count changed")
    if set(b_folds) != set(c1_fold_map):
        raise HuberExperimentError("B and C1 fold identities differ")
    if set(b_predictions) != expected_keys:
        raise HuberExperimentError("B OOF keys differ from canonical C1 test keys")

    for fold_key, fold in c1_fold_map.items():
        b_fold = b_folds[fold_key]
        rows = by_station[fold_key[0]]
        full = [row for row in rows if row["date"] < min(fold["calibration_dates"])]
        calibration = base.rows_for_dates(rows, fold["calibration_dates"])
        test = base.rows_for_dates(rows, fold["test_dates"])
        for name, count in (
            ("full_training_rows", len(full)),
            ("calibration_rows", len(calibration)),
            ("test_rows", len(test)),
        ):
            if int(b_fold[name]) != count:
                raise HuberExperimentError(f"B {name} mismatch for fold {fold_key}")
        for row in test:
            pred_key = (fold_key[0], fold_key[1], row["date"], row["time"])
            frozen = b_predictions[pred_key]
            if not math.isclose(
                float(frozen["candidate_scale_f"]), float(b_fold["candidate_scale_f"]),
                rel_tol=0.0, abs_tol=1e-12,
            ):
                raise HuberExperimentError(f"frozen B scale differs inside fold {fold_key}")
            if not math.isclose(
                float(frozen["label_max_temp_f"]), float(row["label"]),
                rel_tol=0.0, abs_tol=1e-9,
            ):
                raise HuberExperimentError(f"frozen B label differs from Stage-1 for fold {fold_key}")

    return {
        "config": config,
        "config_path": config_path,
        "config_sha256": digest(config_path),
        "input_hashes": {name: spec["sha256"] for name, spec in config["inputs"].items()},
        "family": family,
        "base": base,
        "baseline_config": baseline_config,
        "c1_folds": c1_folds,
        "c1_fold_map": c1_fold_map,
        "by_station": by_station,
        "side": side,
        "b_manifest": b_manifest,
        "b_predictions": b_predictions,
        "b_folds": b_folds,
        "expected_keys": expected_keys,
    }


def choose_ridge(
    full_rows: list[dict[str, Any]], calibration_rows: list[dict[str, Any]],
    grid: np.ndarray, scale: float, alphas: list[float], v5: Any,
) -> tuple[dict[str, Any], float, float]:
    if not full_rows or not calibration_rows:
        raise HuberExperimentError("ridge reproduction has empty train/calibration rows")
    full = v5.arrays(full_rows)
    calibration = v5.arrays(calibration_rows)
    targets = v5.target_survival(calibration["labels"], grid)
    residuals = full["labels"] - full["base"]
    choices = []
    for alpha in alphas:
        model = v5.fit_ridge(full["features"], residuals, full["dates"], float(alpha))
        correction = v5.predict_ridge(calibration["features"], model)
        location = v5.candidate_location(calibration, correction)
        probabilities = v5.logistic(location, grid, scale)
        score = v5.equal_date_mean(
            v5.crps_rows(targets, probabilities), calibration["dates"]
        )
        choices.append((float(score), -float(alpha), model))
    score, _, model = min(choices, key=lambda item: (item[0], item[1]))
    return model, float(model["alpha"]), float(score)


def predict_locations(model: dict[str, Any], rows: list[dict[str, Any]], v5: Any) -> np.ndarray:
    features = np.asarray([row["features"] for row in rows], dtype=float)
    bases = np.asarray([row["base"] for row in rows], dtype=float)
    maxima = np.asarray([row["maximum"] for row in rows], dtype=float)
    correction = np.clip(v5.predict_ridge(features, model), -8.0, 8.0)
    return np.maximum(maxima, bases + correction)


def reproduce_parent(context: dict[str, Any]) -> dict[str, Any]:
    config = context["config"]
    v5 = context["base"].V5
    model_config = config["model"]
    rule = model_config["threshold_grid_degf"]
    grid = np.arange(float(rule[0]), float(rule[1]) + float(rule[2]) / 2.0, float(rule[2]))
    alphas = list(map(float, model_config["ridge_alphas"]))
    location_tolerance = float(config["preflight_gate"]["ridge_parent_location_max_abs_difference_degf"])
    fold_results = []

    for fold in context["c1_folds"]:
        fold_key = (fold["station"], int(fold["fold_id"]))
        station_rows = context["by_station"][fold_key[0]]
        full = [row for row in station_rows if row["date"] < min(fold["calibration_dates"])]
        calibration = context["base"].rows_for_dates(station_rows, fold["calibration_dates"])
        test = context["base"].rows_for_dates(station_rows, fold["test_dates"])
        full = attach_b(full, context["side"])
        calibration = attach_b(calibration, context["side"])
        test = attach_b(test, context["side"])
        scale = float(context["b_folds"][fold_key]["candidate_scale_f"])
        model, alpha, calibration_score = choose_ridge(full, calibration, grid, scale, alphas, v5)
        expected_alpha = float(context["b_folds"][fold_key]["candidate_alpha"])
        locations = predict_locations(model, test, v5)
        errors = []
        for row, location in zip(test, locations, strict=True):
            key = (fold_key[0], fold_key[1], row["date"], row["time"])
            frozen_location = float(context["b_predictions"][key]["candidate_location_f"])
            errors.append(abs(float(location) - frozen_location))
        max_error = max(errors) if errors else float("inf")
        fold_results.append({
            "station": fold_key[0], "fold_id": fold_key[1],
            "test_rows": len(test), "selected_alpha": alpha,
            "frozen_b_alpha": expected_alpha, "frozen_b_scale_f": scale,
            "ridge_alpha_match": math.isclose(alpha, expected_alpha, rel_tol=0.0, abs_tol=1e-12),
            "max_abs_parent_location_difference_degf": max_error,
            "ridge_calibration_crps_degf": calibration_score,
        })

    alpha_match = all(row["ridge_alpha_match"] for row in fold_results)
    maximum_error = max(row["max_abs_parent_location_difference_degf"] for row in fold_results)
    passed = alpha_match and maximum_error <= location_tolerance
    return {
        "schema_version": 1,
        "status": "PASS_PARENT_REPRODUCTION_NO_HUBER_FIT" if passed else "STOP_PARENT_REPRODUCTION_NO_HUBER_FIT",
        "candidate_huber_fit_performed": False,
        "config_sha256": context["config_sha256"],
        "scorer_sha256": digest(Path(__file__)),
        "input_hashes": context["input_hashes"],
        "parent_prediction_rows": len(context["b_predictions"]),
        "parent_key_parity": set(context["b_predictions"]) == context["expected_keys"],
        "fold_count": len(fold_results),
        "ridge_parent_alpha_match_every_fold": alpha_match,
        "ridge_parent_location_max_abs_difference_degf": maximum_error,
        "required_location_tolerance_degf": location_tolerance,
        "folds": fold_results,
    }


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")


def preflight(config_path: Path) -> dict[str, Any]:
    context = build_context(config_path)
    result = reproduce_parent(context)
    write_json(OUTPUT_ROOT / "PREFLIGHT.json", result)
    return result


def station_date_values(rows: list[dict[str, Any]], field: str) -> dict[str, dict[str, float]]:
    grouped: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        grouped[row["station"]][row["event_local_date"]].append(float(row[field]))
    return {
        station: {date: float(np.mean(values)) for date, values in dates.items()}
        for station, dates in grouped.items()
    }


def equal_station_date(rows: list[dict[str, Any]], field: str) -> float:
    grouped = station_date_values(rows, field)
    return float(np.mean([np.mean(list(dates.values())) for dates in grouped.values()]))


def bootstrap_ci(
    rows: list[dict[str, Any]], field: str, seed: int, count: int,
    confidence: float = 0.95,
) -> list[float]:
    grouped = station_date_values(rows, field)
    if not grouped or any(not dates for dates in grouped.values()):
        raise HuberExperimentError("bootstrap has an empty station")
    stations = sorted(grouped)
    values = [np.asarray(list(grouped[station].values()), dtype=float) for station in stations]
    rng = np.random.default_rng(seed)
    distribution = np.empty(count, dtype=float)
    for index in range(count):
        distribution[index] = np.mean([
            np.mean(sample[rng.integers(0, len(sample), size=len(sample))])
            for sample in values
        ])
    tail = (1.0 - confidence) / 2.0
    return [float(value) for value in np.quantile(distribution, [tail, 1.0 - tail])]


def station_bootstrap_ci(
    rows: list[dict[str, Any]], field: str, station: str,
    seed: int, count: int,
) -> list[float]:
    values_by_date = station_date_values(rows, field).get(station, {})
    values = np.asarray(list(values_by_date.values()), dtype=float)
    if not len(values):
        raise HuberExperimentError(f"no bootstrap dates for {station}")
    station_seed = seed + int(hashlib.sha256(station.encode("utf-8")).hexdigest()[:8], 16)
    rng = np.random.default_rng(station_seed)
    indices = rng.integers(0, len(values), size=(count, len(values)))
    return [
        float(value)
        for value in np.quantile(np.mean(values[indices], axis=1), [0.025, 0.975])
    ]


def fit_huber(
    x: np.ndarray, target: np.ndarray, dates: list[str], alpha: float,
    delta: float, maximum_iterations: int, tolerance: float, v5: Any,
) -> tuple[dict[str, Any], int, bool]:
    date_weights = v5.date_weights(dates)
    prep = v5.preprocessing(x, date_weights)
    standardized = v5.transform(x, prep)
    initial = v5.fit_ridge(x, target, dates, alpha)
    coefficients = np.asarray(initial["coefficients"], dtype=float)
    intercept = float(initial["intercept"])
    identity = np.eye(standardized.shape[1])
    converged = False

    for iteration in range(1, maximum_iterations + 1):
        residuals = target - (intercept + standardized @ coefficients)
        robust_weights = np.minimum(
            1.0, delta / np.maximum(np.abs(residuals), delta)
        )
        weights = date_weights * robust_weights
        weight_sum = float(weights.sum())
        if not math.isfinite(weight_sum) or weight_sum <= 0.0:
            raise HuberExperimentError("Huber IRLS produced invalid weights")
        x_mean = np.average(standardized, axis=0, weights=weights)
        y_mean = float(np.average(target, weights=weights))
        centered_x = standardized - x_mean
        centered_y = target - y_mean
        gram = centered_x.T @ (centered_x * weights[:, None]) + alpha * identity
        rhs = centered_x.T @ (weights * centered_y)
        new_coefficients = np.linalg.solve(gram, rhs)
        new_intercept = y_mean - float(x_mean @ new_coefficients)
        change = max(
            float(np.max(np.abs(new_coefficients - coefficients))),
            abs(new_intercept - intercept),
        )
        coefficients, intercept = new_coefficients, new_intercept
        if change <= tolerance:
            converged = True
            break

    model = {
        "alpha": float(alpha),
        "medians": np.asarray(prep["medians"], dtype=float),
        "means": np.asarray(prep["means"], dtype=float),
        "scales": np.asarray(prep["scales"], dtype=float),
        "intercept": float(intercept),
        "coefficients": coefficients,
    }
    return model, iteration, converged


def choose_huber(
    full_rows: list[dict[str, Any]], calibration_rows: list[dict[str, Any]],
    grid: np.ndarray, scale: float, alphas: list[float],
    delta: float, maximum_iterations: int, tolerance: float, v5: Any,
) -> tuple[dict[str, Any], float, float, int]:
    if not full_rows or not calibration_rows:
        raise HuberExperimentError("Huber train/calibration rows are empty")
    full = v5.arrays(full_rows)
    calibration = v5.arrays(calibration_rows)
    targets = v5.target_survival(calibration["labels"], grid)
    residuals = full["labels"] - full["base"]
    choices = []
    iteration_counts = []
    for alpha in alphas:
        model, iterations, converged = fit_huber(
            full["features"], residuals, full["dates"], float(alpha),
            delta, maximum_iterations, tolerance, v5,
        )
        if not converged:
            raise HuberExperimentError(
                f"Huber IRLS did not converge for alpha={alpha} after {iterations} iterations"
            )
        calibration_locations = predict_locations(model, calibration_rows, v5)
        probabilities = v5.logistic(calibration_locations, grid, scale)
        score = v5.equal_date_mean(
            v5.crps_rows(targets, probabilities), calibration["dates"]
        )
        choices.append((float(score), -float(alpha), model))
        iteration_counts.append(iterations)
    score, _, model = min(choices, key=lambda item: (item[0], item[1]))
    selected_iterations = iteration_counts[alphas.index(float(model["alpha"]))]
    return model, float(model["alpha"]), float(score), int(selected_iterations)


def write_gzip_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    temp = path.with_name(path.name + ".tmp")
    path.parent.mkdir(parents=True, exist_ok=True)
    with temp.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)
    os.replace(temp, path)


def score(config_path: Path) -> dict[str, Any]:
    context = build_context(config_path)
    preflight_path = OUTPUT_ROOT / "PREFLIGHT.json"
    if not preflight_path.is_file():
        raise HuberExperimentError("parent-reproduction preflight is required")
    frozen_preflight = json.loads(preflight_path.read_text(encoding="utf-8"))
    current_preflight = reproduce_parent(context)
    if frozen_preflight != current_preflight or frozen_preflight.get("status") != "PASS_PARENT_REPRODUCTION_NO_HUBER_FIT":
        raise HuberExperimentError("frozen ridge-parent preflight does not match current inputs")

    config = context["config"]
    v5 = context["base"].V5
    model_config = config["model"]
    rule = model_config["threshold_grid_degf"]
    grid = np.arange(float(rule[0]), float(rule[1]) + float(rule[2]) / 2.0, float(rule[2]))
    alphas = list(map(float, model_config["ridge_alphas"]))
    delta = float(config["design"]["huber_delta_degf"])
    max_iter = int(config["design"]["solver"]["maximum_iterations"])
    tolerance = float(config["design"]["solver"]["tolerance"])
    bootstrap = config["evaluation"]["bootstrap"]
    seed, resamples = int(bootstrap["seed"]), int(bootstrap["resamples"])
    records: list[dict[str, Any]] = []
    fold_records: list[dict[str, Any]] = []

    for fold in context["c1_folds"]:
        fold_key = (fold["station"], int(fold["fold_id"]))
        station_rows = context["by_station"][fold_key[0]]
        full = [row for row in station_rows if row["date"] < min(fold["calibration_dates"])]
        calibration = context["base"].rows_for_dates(station_rows, fold["calibration_dates"])
        test = context["base"].rows_for_dates(station_rows, fold["test_dates"])
        full = attach_b(full, context["side"])
        calibration = attach_b(calibration, context["side"])
        test = attach_b(test, context["side"])
        b_fold = context["b_folds"][fold_key]
        scale = float(b_fold["candidate_scale_f"])

        ridge_model, ridge_alpha, ridge_cal_score = choose_ridge(
            full, calibration, grid, scale, alphas, v5
        )
        if not math.isclose(ridge_alpha, float(b_fold["candidate_alpha"]), rel_tol=0.0, abs_tol=1e-12):
            raise HuberExperimentError(f"ridge control alpha changed after parent preflight: {fold_key}")
        ridge_locations = predict_locations(ridge_model, test, v5)
        parent_errors = []
        for row, location in zip(test, ridge_locations, strict=True):
            key = (fold_key[0], fold_key[1], row["date"], row["time"])
            parent_errors.append(
                abs(float(location) - float(context["b_predictions"][key]["candidate_location_f"]))
            )
        if max(parent_errors) > float(config["preflight_gate"]["ridge_parent_location_max_abs_difference_degf"]):
            raise HuberExperimentError(f"ridge control no longer reproduces frozen B: {fold_key}")

        huber_model, huber_alpha, huber_cal_score, huber_iterations = choose_huber(
            full, calibration, grid, scale, alphas, delta, max_iter, tolerance, v5
        )
        candidate_locations = predict_locations(huber_model, test, v5)
        values = v5.arrays(test)
        target_survival = v5.target_survival(values["labels"], grid)
        probabilities = v5.logistic(candidate_locations, grid, scale)
        candidate_crps = v5.crps_rows(target_survival, probabilities)
        control_probabilities = v5.logistic(ridge_locations, grid, scale)
        control_crps = v5.crps_rows(target_survival, control_probabilities)
        control_bias = np.mean(control_probabilities - target_survival, axis=1)
        candidate_bias = np.mean(probabilities - target_survival, axis=1)

        for index, row in enumerate(test):
            key = (fold_key[0], fold_key[1], row["date"], row["time"])
            parent = context["b_predictions"][key]
            label = float(row["label"])
            control_error = float(control_crps[index]) - float(parent["candidate_crps_degf"])
            if abs(control_error) > 1e-10:
                raise HuberExperimentError(f"ridge CRPS differs from frozen parent at {key}")
            records.append({
                "station": fold_key[0], "fold_id": fold_key[1],
                "event_local_date": row["date"], "decision_time_utc": row["time"],
                "local_time": parent["local_time"], "label_max_temp_f": label,
                "frozen_b_location_f": float(parent["candidate_location_f"]),
                "frozen_b_crps_degf": float(parent["candidate_crps_degf"]),
                "control_location_f": float(ridge_locations[index]),
                "control_crps_degf": float(control_crps[index]),
                "candidate_location_f": float(candidate_locations[index]),
                "candidate_crps_degf": float(candidate_crps[index]),
                "candidate_minus_control_crps_degf": float(candidate_crps[index] - control_crps[index]),
                "candidate_minus_frozen_b_crps_degf": float(candidate_crps[index] - float(parent["candidate_crps_degf"])),
                "frozen_b_abs_error_degf": float(parent["candidate_abs_error_degf"]),
                "control_abs_error_degf": abs(float(ridge_locations[index]) - label),
                "candidate_abs_error_degf": abs(float(candidate_locations[index]) - label),
                "control_survival_bias": float(control_bias[index]),
                "candidate_survival_bias": float(candidate_bias[index]),
                "scale_f": scale,
            })
        fold_records.append({
            "station": fold_key[0], "fold_id": fold_key[1],
            "full_training_rows": len(full), "calibration_rows": len(calibration),
            "test_rows": len(test), "ridge_alpha": ridge_alpha,
            "huber_alpha": huber_alpha, "huber_delta_degf": delta,
            "huber_selected_alpha_iterations": huber_iterations,
            "scale_f": scale, "ridge_calibration_crps_degf": ridge_cal_score,
            "huber_calibration_crps_degf": huber_cal_score,
            "max_parent_location_difference_degf": max(parent_errors),
        })

    if len(records) != len(context["expected_keys"]):
        raise HuberExperimentError("scored row count differs from frozen OOF key count")
    primary_field = "candidate_minus_control_crps_degf"
    primary = equal_station_date(records, primary_field)
    primary_ci = bootstrap_ci(records, primary_field, seed, resamples)
    station_metrics: dict[str, Any] = {}
    for station in sorted({row["station"] for row in records}):
        subset = [row for row in records if row["station"] == station]
        station_metrics[station] = {
            "decisions": len(subset),
            "station_dates": len({row["event_local_date"] for row in subset}),
            "candidate_minus_control_crps_degf": equal_station_date(subset, primary_field),
            "station_date_bootstrap_95pct_ci": station_bootstrap_ci(
                records, primary_field, station, seed, resamples
            ),
            "control_mae_degf": float(np.mean([row["control_abs_error_degf"] for row in subset])),
            "candidate_mae_degf": float(np.mean([row["candidate_abs_error_degf"] for row in subset])),
            "mean_control_survival_bias": float(np.mean([row["control_survival_bias"] for row in subset])),
            "mean_candidate_survival_bias": float(np.mean([row["candidate_survival_bias"] for row in subset])),
        }

    by_local_time: dict[str, Any] = {}
    for local_time in sorted({row["local_time"] for row in records}):
        subset = [row for row in records if row["local_time"] == local_time]
        by_local_time[local_time] = {
            "decisions": len(subset),
            "candidate_minus_control_crps_degf": float(np.mean([row[primary_field] for row in subset])),
            "candidate_minus_control_mae_degf": float(np.mean([
                row["candidate_abs_error_degf"] - row["control_abs_error_degf"] for row in subset
            ])),
        }

    p95_abs_delta = float(
        np.quantile([row["candidate_abs_error_degf"] for row in records], 0.95)
        - np.quantile([row["control_abs_error_degf"] for row in records], 0.95)
    )
    p99_crps_delta = float(
        np.quantile([row["candidate_crps_degf"] for row in records], 0.99)
        - np.quantile([row["control_crps_degf"] for row in records], 0.99)
    )
    gate = config["evaluation"]["advance_gate"]
    station_improvements = sum(
        value["candidate_minus_control_crps_degf"] < 0.0 for value in station_metrics.values()
    )
    no_adverse_station = all(
        value["station_date_bootstrap_95pct_ci"][0] <= 0.0
        for value in station_metrics.values()
    )
    max_station_degradation = max(
        value["candidate_minus_control_crps_degf"] for value in station_metrics.values()
    )
    primary_pass = (
        primary <= float(gate["primary_delta_crps_degf_at_most"])
        and primary_ci[1] < 0.0
        and station_improvements >= int(gate["minimum_station_point_improvements"])
        and no_adverse_station
    )
    safeguards_pass = (
        max_station_degradation <= float(gate["maximum_station_degradation_degf"])
        and p95_abs_delta <= float(gate["p95_absolute_error_degradation_max_degf"])
        and p99_crps_delta <= float(gate["p99_crps_degradation_max_degf"])
    )
    metrics = {
        "schema_version": 1, "status": "SCORED_DEVELOPMENT_ONLY",
        "verdict": "ADVANCE_FRESH_CONFIRMATION_ONLY" if primary_pass and safeguards_pass else "NO_ADVANCE",
        "candidate_scoring_performed": True,
        "config_sha256": context["config_sha256"],
        "scorer_sha256": digest(Path(__file__)),
        "input_hashes": context["input_hashes"],
        "exposure": config["design"]["population"],
        "market_prices_or_payouts_used": False,
        "decisions": len(records), "fold_count": len(fold_records),
        "primary_candidate_minus_control_crps_degf": primary,
        "primary_station_stratified_date_bootstrap_95pct_ci": primary_ci,
        "primary_station_point_improvements": station_improvements,
        "primary_no_station_interval_entirely_adverse": no_adverse_station,
        "p95_absolute_error_degradation_degf": p95_abs_delta,
        "p99_crps_degradation_degf": p99_crps_delta,
        "maximum_station_degradation_degf": max_station_degradation,
        "advance_gate": {
            "primary_pass": primary_pass, "station_tail_safeguards_pass": safeguards_pass,
            "all_pass": primary_pass and safeguards_pass,
        },
        "stations": station_metrics, "by_local_time": by_local_time,
        "alpha_counts": {
            str(alpha): sum(row["huber_alpha"] == alpha for row in fold_records)
            for alpha in alphas
        },
        "huber_iterations": {
            "maximum": max(row["huber_selected_alpha_iterations"] for row in fold_records),
            "mean": float(np.mean([row["huber_selected_alpha_iterations"] for row in fold_records])),
        },
        "parent_reproduction": {
            "exact_test_key_parity": len(records) == len(context["b_predictions"]),
            "ridge_parent_alpha_match_each_fold": all(
                math.isclose(row["ridge_alpha"], float(context["b_folds"][(row["station"], row["fold_id"])]["candidate_alpha"]), rel_tol=0.0, abs_tol=1e-12)
                for row in fold_records
            ),
            "max_abs_ridge_location_difference_degf": max(row["max_parent_location_difference_degf"] for row in fold_records),
            "ridge_crps_max_abs_difference_degf": max(
                abs(float(row["control_crps_degf"]) - float(row["frozen_b_crps_degf"]))
                for row in records
            ),
        },
    }

    scored_dir = OUTPUT_ROOT / "scored"
    scored_dir.mkdir(parents=True, exist_ok=True)
    predictions_path = scored_dir / "predictions.csv.gz"
    write_gzip_csv(predictions_path, records)
    folds_path = scored_dir / "folds.json"
    write_json(folds_path, fold_records)
    metrics_path = scored_dir / "metrics.json"
    write_json(metrics_path, metrics)
    coverage_path = scored_dir / "coverage_by_station_date.csv"
    grouped: dict[tuple[str, str], int] = defaultdict(int)
    for row in records:
        grouped[(row["station"], row["event_local_date"])] += 1
    with coverage_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=["station", "event_local_date", "decisions"],
            lineterminator="\n",
        )
        writer.writeheader()
        for (station, event_date), count in sorted(grouped.items()):
            writer.writerow({"station": station, "event_local_date": event_date, "decisions": count})

    def artifact(path: Path, rows: int | None = None) -> dict[str, Any]:
        result = {"path": path.relative_to(ROOT).as_posix(), "bytes": path.stat().st_size, "sha256": digest(path)}
        if rows is not None:
            result["rows"] = rows
        return result

    manifest = {
        "schema_version": 1, "experiment_id": config["experiment_id"],
        "status": "SCORED_DEVELOPMENT_ONLY", "verdict": metrics["verdict"],
        "config_sha256": context["config_sha256"], "scorer_sha256": digest(Path(__file__)),
        "preflight_sha256": digest(preflight_path),
        "input_hashes": context["input_hashes"], "market_prices_or_payouts_used": False,
        "artifacts": {
            "predictions": artifact(predictions_path, len(records)),
            "folds": artifact(folds_path, len(fold_records)),
            "metrics": artifact(metrics_path),
            "coverage_by_station_date": artifact(coverage_path, len(grouped)),
        },
    }
    write_json(scored_dir / "manifest.json", manifest)
    return metrics


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--preflight-only", action="store_true")
    parser.add_argument("--score", action="store_true")
    args = parser.parse_args()
    if args.preflight_only == args.score:
        parser.error("choose exactly one of --preflight-only or --score")
    try:
        result = preflight(args.config) if args.preflight_only else score(args.config)
        print(json.dumps(result, sort_keys=True, indent=2))
        return 0
    except HuberExperimentError as error:
        raise SystemExit(f"Huber evaluation stopped: {error}") from error


if __name__ == "__main__":
    raise SystemExit(main())
