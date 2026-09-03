#!/usr/bin/env python3
"""Independently reconstruct and validate dense KLAX V3 model artifacts."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs/intraday_probability_model_v3_dense_klax_pilot.json"


class DenseV3ValidationError(RuntimeError):
    """Raised when stored V3 evidence cannot be independently reproduced."""


def resolve_path(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_json_bytes(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode(
        "utf-8"
    )


def parse_utc(value: str) -> datetime:
    if not value.endswith("Z"):
        raise DenseV3ValidationError(f"timestamp is not canonical UTC: {value}")
    parsed = datetime.fromisoformat(value[:-1] + "+00:00")
    if parsed.tzinfo != timezone.utc:
        parsed = parsed.astimezone(timezone.utc)
    return parsed


def thresholds(config: dict[str, Any]) -> list[float]:
    grid = config["threshold_grid"]
    start, end, step = int(grid["start_f"]), int(grid["end_f"]), int(grid["step_f"])
    if step != 1 or start >= end:
        raise DenseV3ValidationError("invalid one-degree threshold grid")
    return [float(value) for value in range(start, end + 1)]


def parse_number(value: str) -> float | None:
    if value.strip() == "":
        return None
    result = float(value)
    if not math.isfinite(result):
        raise DenseV3ValidationError("nonfinite feature")
    return result


def load_rows(path: Path, config: dict[str, Any]) -> list[dict[str, Any]]:
    features = list(config["feature_allowlist"])
    required = {
        "station",
        "event_local_date",
        "decision_time_utc",
        "label_max_temp_f",
        "label_available_at_utc",
        "label_authoritative_for_kalshi",
        *features,
    }
    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = sorted(required - set(reader.fieldnames or []))
        if missing:
            raise DenseV3ValidationError(f"training columns missing: {missing}")
        for raw in reader:
            key = (raw["station"], raw["event_local_date"], raw["decision_time_utc"])
            if key in seen:
                raise DenseV3ValidationError("duplicate training decision")
            seen.add(key)
            if raw["station"] != config["station"]:
                raise DenseV3ValidationError("station substitution")
            if raw["label_authoritative_for_kalshi"] != "false":
                raise DenseV3ValidationError("proxy label claims Kalshi authority")
            label = float(raw["label_max_temp_f"])
            if not math.isfinite(label) or label != round(label):
                raise DenseV3ValidationError("invalid dense target source")
            instant = parse_utc(raw["decision_time_utc"])
            local = instant.astimezone(ZoneInfo(config["timezone"]))
            minute = local.hour * 60 + local.minute
            start = int(config["decision_grid"]["local_start_hour"]) * 60
            end = int(config["decision_grid"]["local_end_hour"]) * 60
            if minute < start or minute > end:
                raise DenseV3ValidationError("decision outside local grid")
            row: dict[str, Any] = {
                "station": raw["station"],
                "event_local_date": raw["event_local_date"],
                "decision_time_utc": raw["decision_time_utc"],
                "label_available_at_utc": raw["label_available_at_utc"],
                "label_max_temp_f": label,
                "decision_progress_fraction": (minute - start) / (end - start),
            }
            for feature in features:
                row[feature] = parse_number(raw[feature])
            rows.append(row)
    if not rows or rows != sorted(
        rows,
        key=lambda row: (
            row["station"],
            row["event_local_date"],
            row["decision_time_utc"],
        ),
    ):
        raise DenseV3ValidationError("training rows are empty or unordered")
    return rows


def make_folds(dates: list[str], config: dict[str, Any]) -> list[dict[str, Any]]:
    policy = config["walk_forward"]
    folds: list[dict[str, Any]] = []
    used: set[str] = set()
    for index in range(int(policy["fold_count"])):
        train_end = int(policy["initial_train_dates"]) + index * int(
            policy["test_dates_per_fold"]
        )
        cal_end = train_end + int(policy["calibration_dates"])
        test_start = cal_end + int(policy["label_embargo_dates"])
        test_end = test_start + int(policy["test_dates_per_fold"])
        fold = {
            "fold_id": index + 1,
            "train_dates": dates[:train_end],
            "calibration_dates": dates[train_end:cal_end],
            "embargo_dates": dates[cal_end:test_start],
            "test_dates": dates[test_start:test_end],
        }
        parts = [
            set(fold[name])
            for name in ("train_dates", "calibration_dates", "embargo_dates", "test_dates")
        ]
        if test_end > len(dates) or any(
            parts[left] & parts[right]
            for left in range(4)
            for right in range(left + 1, 4)
        ):
            raise DenseV3ValidationError("invalid reconstructed fold")
        if used & parts[-1]:
            raise DenseV3ValidationError("test date reused")
        used.update(parts[-1])
        folds.append(fold)
    return folds


def rows_for_dates(rows: list[dict[str, Any]], dates: list[str]) -> list[dict[str, Any]]:
    selected = set(dates)
    return [row for row in rows if row["event_local_date"] in selected]


def verify_label_availability(rows: list[dict[str, Any]], folds: list[dict[str, Any]]) -> None:
    availability: dict[str, set[str]] = {}
    decisions: dict[str, list[datetime]] = {}
    for row in rows:
        date = row["event_local_date"]
        availability.setdefault(date, set()).add(row["label_available_at_utc"])
        decisions.setdefault(date, []).append(parse_utc(row["decision_time_utc"]))
    for fold in folds:
        test_start = min(
            decision for date in fold["test_dates"] for decision in decisions[date]
        )
        for date in [*fold["train_dates"], *fold["calibration_dates"]]:
            values = availability[date]
            if len(values) != 1 or parse_utc(next(iter(values))) > test_start:
                raise DenseV3ValidationError("unavailable label enters fold")


def fit_preprocessor(rows: list[dict[str, Any]], features: list[str]) -> dict[str, Any]:
    median: dict[str, float] = {}
    mean: dict[str, float] = {}
    std: dict[str, float] = {}
    for feature in features:
        values = np.asarray(
            [row[feature] for row in rows if row[feature] is not None], dtype=float
        )
        if not len(values):
            median[feature], mean[feature], std[feature] = 0.0, 0.0, 1.0
        else:
            median[feature] = float(np.median(values))
            mean[feature] = float(np.mean(values))
            scale = float(np.std(values))
            std[feature] = scale if scale > 0 else 1.0
    return {
        "features": features,
        "output_features": [*features, *(f"{value}__missing" for value in features)],
        "median": median,
        "mean": mean,
        "std": std,
    }


def transform(rows: list[dict[str, Any]], state: dict[str, Any]) -> np.ndarray:
    features = state["features"]
    matrix = np.zeros((len(rows), len(features) * 2), dtype=float)
    for row_index, row in enumerate(rows):
        for feature_index, feature in enumerate(features):
            missing = row[feature] is None
            value = state["median"][feature] if missing else float(row[feature])
            matrix[row_index, feature_index] = (
                value - state["mean"][feature]
            ) / state["std"][feature]
            matrix[row_index, len(features) + feature_index] = float(missing)
    return matrix


def targets(rows: list[dict[str, Any]], grid: list[float]) -> np.ndarray:
    labels = np.asarray([row["label_max_temp_f"] for row in rows])
    return (labels[:, None] >= np.asarray(grid)[None, :]).astype(float)


def sigmoid(values: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(values, -40.0, 40.0)))


def fit_fixed(
    x: np.ndarray, y: np.ndarray, grid: list[float], config: dict[str, Any]
) -> tuple[np.ndarray, float]:
    beta = np.zeros(x.shape[1])
    bias = float(config["initial_bias_degf"])
    threshold_array = np.asarray(grid)
    denominator = x.shape[0] * len(grid)
    scale = float(config["scale_degf"])
    for _ in range(int(config["grad_steps"])):
        logits = (x @ beta + bias)[:, None] - threshold_array[None, :]
        probabilities = sigmoid(logits / scale)
        location_gradient = np.sum((probabilities - y) / scale, axis=1)
        beta_gradient = (x.T @ location_gradient) / denominator + float(
            config["regularization_l2"]
        ) * beta
        bias_gradient = float(np.sum(location_gradient) / denominator)
        beta -= float(config["learning_rate"]) * beta_gradient
        bias -= float(config["learning_rate"]) * bias_gradient
    return beta, bias


def predict_fixed(
    x: np.ndarray, beta: np.ndarray, bias: float, grid: list[float], scale: float
) -> np.ndarray:
    return sigmoid(
        ((x @ beta + bias)[:, None] - np.asarray(grid)[None, :]) / scale
    )


def fit_conditional(
    x: np.ndarray,
    width_x: np.ndarray,
    y: np.ndarray,
    grid: list[float],
    initial_beta: np.ndarray,
    initial_bias: float,
    config: dict[str, Any],
) -> tuple[np.ndarray, float, np.ndarray, float]:
    beta = initial_beta.copy()
    bias = float(initial_bias)
    gamma = np.zeros(width_x.shape[1])
    log_scale_bias = math.log(float(config["initial_scale_degf"]))
    threshold_array = np.asarray(grid)
    low = math.log(float(config["minimum_scale_degf"]))
    high = math.log(float(config["maximum_scale_degf"]))
    denominator = y.shape[0] * y.shape[1]
    for _ in range(int(config["grad_steps"])):
        raw_eta = width_x @ gamma + log_scale_bias
        eta = np.clip(raw_eta, low, high)
        scale = np.exp(eta)
        logits = ((x @ beta + bias)[:, None] - threshold_array[None, :]) / scale[:, None]
        error = sigmoid(logits) - y
        row_location_gradient = np.sum(error / scale[:, None], axis=1) / denominator
        beta_gradient = x.T @ row_location_gradient + float(
            config["location_regularization_l2"]
        ) * beta
        bias_gradient = float(np.sum(row_location_gradient))
        row_eta_gradient = np.sum(-error * logits, axis=1) / denominator
        row_eta_gradient *= ((raw_eta > low) & (raw_eta < high)).astype(float)
        gamma_gradient = width_x.T @ row_eta_gradient + float(
            config["width_regularization_l2"]
        ) * gamma
        eta_bias_gradient = float(np.sum(row_eta_gradient))
        beta -= float(config["location_learning_rate"]) * beta_gradient
        bias -= float(config["location_learning_rate"]) * bias_gradient
        gamma -= float(config["width_learning_rate"]) * gamma_gradient
        log_scale_bias -= float(config["width_learning_rate"]) * eta_bias_gradient
    return beta, bias, gamma, log_scale_bias


def predict_conditional(
    x: np.ndarray,
    width_x: np.ndarray,
    beta: np.ndarray,
    bias: float,
    gamma: np.ndarray,
    log_scale_bias: float,
    grid: list[float],
    config: dict[str, Any],
) -> tuple[np.ndarray, np.ndarray]:
    eta = np.clip(
        width_x @ gamma + log_scale_bias,
        math.log(float(config["minimum_scale_degf"])),
        math.log(float(config["maximum_scale_degf"])),
    )
    scale = np.exp(eta)
    logits = ((x @ beta + bias)[:, None] - np.asarray(grid)[None, :]) / scale[:, None]
    return sigmoid(logits), scale


def fit_calibrator(
    probabilities: np.ndarray, y: np.ndarray, config: dict[str, Any]
) -> tuple[float, float]:
    clipped = np.clip(probabilities, 1e-9, 1 - 1e-9)
    logits = np.log(clipped / (1 - clipped))
    log_slope, intercept = 0.0, 0.0
    low, high = math.log(float(config["slope_minimum"])), math.log(
        float(config["slope_maximum"])
    )
    for _ in range(int(config["grad_steps"])):
        slope = math.exp(log_slope)
        error = sigmoid(slope * logits + intercept) - y
        slope_gradient = float(np.mean(error * slope * logits))
        intercept_gradient = float(np.mean(error))
        log_slope = float(
            np.clip(
                log_slope - float(config["learning_rate"]) * slope_gradient,
                low,
                high,
            )
        )
        intercept -= float(config["learning_rate"]) * intercept_gradient
    return math.exp(log_slope), intercept


def apply_calibrator(probabilities: np.ndarray, slope: float, intercept: float) -> np.ndarray:
    clipped = np.clip(probabilities, 1e-9, 1 - 1e-9)
    return sigmoid(slope * np.log(clipped / (1 - clipped)) + intercept)


def date_climatology(rows: list[dict[str, Any]], grid: list[float]) -> np.ndarray:
    labels: dict[str, float] = {}
    for row in rows:
        date, label = row["event_local_date"], row["label_max_temp_f"]
        if date in labels and labels[date] != label:
            raise DenseV3ValidationError("inconsistent within-date label")
        labels[date] = label
    values = np.asarray([labels[date] for date in sorted(labels)])
    return np.mean((values[:, None] >= np.asarray(grid)[None, :]).astype(float), axis=0)


def encode(values: np.ndarray) -> str:
    return "|".join(f"{float(value):.10f}" for value in values)


def check_distribution(probabilities: np.ndarray) -> None:
    if (
        not np.all(np.isfinite(probabilities))
        or np.any(probabilities < 0)
        or np.any(probabilities > 1)
        or np.any(np.diff(probabilities, axis=1) > 1e-12)
    ):
        raise DenseV3ValidationError("invalid survival distribution")
    brackets = np.column_stack(
        [
            1 - probabilities[:, 0],
            probabilities[:, :-1] - probabilities[:, 1:],
            probabilities[:, -1],
        ]
    )
    if np.any(brackets < -1e-12) or not np.allclose(brackets.sum(axis=1), 1):
        raise DenseV3ValidationError("invalid bracket distribution")


def metrics(y: np.ndarray, probabilities: np.ndarray) -> dict[str, float]:
    clipped = np.clip(probabilities, 1e-9, 1 - 1e-9)
    return {
        "crps_degf": float(np.mean(np.sum((probabilities - y) ** 2, axis=1))),
        "mean_threshold_brier": float(np.mean((probabilities - y) ** 2)),
        "binary_log_loss": float(
            np.mean(-(y * np.log(clipped) + (1 - y) * np.log(1 - clipped)))
        ),
    }


def interval_summary(
    probabilities: np.ndarray, labels: np.ndarray, grid: list[float]
) -> dict[str, float]:
    brackets = np.column_stack(
        [
            1 - probabilities[:, 0],
            probabilities[:, :-1] - probabilities[:, 1:],
            probabilities[:, -1],
        ]
    )
    support = np.asarray([grid[0] - 1, *grid[:-1], grid[-1]])
    cumulative = np.cumsum(brackets, axis=1)
    result: dict[str, float] = {}
    for name, low, high in (("50", 0.25, 0.75), ("90", 0.05, 0.95)):
        lower = support[np.argmax(cumulative >= low, axis=1)]
        upper = support[np.argmax(cumulative >= high, axis=1)]
        result[f"interval_{name}_coverage"] = float(
            np.mean((labels >= lower) & (labels <= upper))
        )
        result[f"interval_{name}_mean_width_f"] = float(np.mean(upper - lower))
    return result


def assert_close(actual: Any, expected: Any, name: str, tolerance: float = 1e-12) -> None:
    if isinstance(expected, (int, str)):
        if actual != expected:
            raise DenseV3ValidationError(f"{name} mismatch")
    elif not math.isclose(float(actual), float(expected), rel_tol=tolerance, abs_tol=tolerance):
        raise DenseV3ValidationError(f"{name} mismatch")


def validate(config: dict[str, Any], output_directory: Path) -> dict[str, Any]:
    manifest_path = output_directory / config["outputs"]["manifest"]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    program_path = ROOT / "scripts/research/train_intraday_probability_model_v3_dense.py"
    if manifest["program_sha256"] != file_sha256(program_path):
        raise DenseV3ValidationError("trainer identity mismatch")
    config_sha = hashlib.sha256(canonical_json_bytes(config)).hexdigest()
    if manifest["config_canonical_sha256"] != config_sha:
        raise DenseV3ValidationError("config identity mismatch")
    for name in ("predictions", "folds", "metrics"):
        artifact = manifest["artifacts"][name]
        path = output_directory / artifact["path"]
        if path.stat().st_size != artifact["bytes"] or file_sha256(path) != artifact["sha256"]:
            raise DenseV3ValidationError(f"{name} artifact identity mismatch")

    view = resolve_path(config["training_view"]["path"])
    if view.stat().st_size != config["training_view"]["bytes"] or file_sha256(view) != config["training_view"]["sha256"]:
        raise DenseV3ValidationError("training view identity mismatch")
    for key, suffix in (("manifest", "manifest_sha256"), ("validation", "validation_sha256")):
        path = resolve_path(config["training_view"][f"{key}_path"])
        if file_sha256(path) != config["training_view"][suffix]:
            raise DenseV3ValidationError(f"training {key} identity mismatch")
    dependency = resolve_path(config["shared_v2_implementation"]["path"])
    if file_sha256(dependency) != config["shared_v2_implementation"]["sha256"]:
        raise DenseV3ValidationError("V2 dependency identity mismatch")

    rows = load_rows(view, config)
    grid = thresholds(config)
    folds = make_folds(sorted({row["event_local_date"] for row in rows}), config)
    verify_label_availability(rows, folds)
    stored_folds = json.loads(
        (output_directory / config["outputs"]["folds"]).read_text(encoding="utf-8")
    )
    stored_metrics = json.loads(
        (output_directory / config["outputs"]["metrics"]).read_text(encoding="utf-8")
    )
    with gzip.open(
        output_directory / config["outputs"]["predictions"],
        "rt",
        encoding="utf-8",
        newline="",
    ) as handle:
        predictions = list(csv.DictReader(handle))
    prediction_by_key = {
        (row["station"], row["event_local_date"], row["decision_time_utc"]): row
        for row in predictions
    }
    if len(prediction_by_key) != len(predictions):
        raise DenseV3ValidationError("duplicate prediction key")

    daily: list[dict[str, Any]] = []
    expected_keys: set[tuple[str, str, str]] = set()
    for fold, stored_fold in zip(folds, stored_folds, strict=True):
        for key in ("fold_id", "train_dates", "calibration_dates", "embargo_dates", "test_dates"):
            if stored_fold[key] != fold[key]:
                raise DenseV3ValidationError(f"fold {key} mismatch")
        train = rows_for_dates(rows, fold["train_dates"])
        calibration = rows_for_dates(rows, fold["calibration_dates"])
        test = rows_for_dates(rows, fold["test_dates"])
        for name, selected in (("train", train), ("calibration", calibration), ("test", test)):
            if stored_fold[f"{name}_rows"] != len(selected):
                raise DenseV3ValidationError(f"{name} row count mismatch")
        location_state = fit_preprocessor(train, config["feature_allowlist"])
        width_state = fit_preprocessor(train, config["width_feature_allowlist"])
        if location_state != stored_fold["location_preprocessor"] or width_state != stored_fold["width_preprocessor"]:
            raise DenseV3ValidationError("preprocessor state mismatch")
        x_train, x_cal, x_test = (
            transform(selected, location_state) for selected in (train, calibration, test)
        )
        w_train, w_cal, w_test = (
            transform(selected, width_state) for selected in (train, calibration, test)
        )
        y_train, y_cal, y_test = (
            targets(selected, grid) for selected in (train, calibration, test)
        )
        fixed_beta, fixed_bias = fit_fixed(
            x_train, y_train, grid, config["fixed_width_model"]
        )
        fixed_beta = np.asarray([round(float(value), 10) for value in fixed_beta])
        fixed_bias = round(float(fixed_bias), 10)
        fixed_state = stored_fold["fixed_model_state"]
        if fixed_beta.tolist() != fixed_state["beta"] or fixed_bias != fixed_state["bias"]:
            raise DenseV3ValidationError("fixed fit state mismatch")
        conditional_beta, conditional_bias, gamma, log_scale_bias = fit_conditional(
            x_train,
            w_train,
            y_train,
            grid,
            fixed_beta,
            fixed_bias,
            config["conditional_width_model"],
        )
        conditional_beta = np.asarray([round(float(value), 10) for value in conditional_beta])
        conditional_bias = round(float(conditional_bias), 10)
        gamma = np.asarray([round(float(value), 10) for value in gamma])
        log_scale_bias = round(float(log_scale_bias), 10)
        conditional_state = stored_fold["conditional_model_state"]
        if (
            conditional_beta.tolist() != conditional_state["beta"]
            or conditional_bias != conditional_state["bias"]
            or gamma.tolist() != conditional_state["gamma"]
            or log_scale_bias != conditional_state["log_scale_bias"]
        ):
            raise DenseV3ValidationError("conditional fit state mismatch")
        fixed_scale = float(config["fixed_width_model"]["scale_degf"])
        raw_fixed_cal = predict_fixed(x_cal, fixed_beta, fixed_bias, grid, fixed_scale)
        raw_fixed_test = predict_fixed(x_test, fixed_beta, fixed_bias, grid, fixed_scale)
        raw_cond_cal, _ = predict_conditional(
            x_cal,
            w_cal,
            conditional_beta,
            conditional_bias,
            gamma,
            log_scale_bias,
            grid,
            config["conditional_width_model"],
        )
        raw_cond_test, cond_scale = predict_conditional(
            x_test,
            w_test,
            conditional_beta,
            conditional_bias,
            gamma,
            log_scale_bias,
            grid,
            config["conditional_width_model"],
        )
        fixed_slope, fixed_intercept = fit_calibrator(
            raw_fixed_cal, y_cal, config["calibration"]
        )
        cond_slope, cond_intercept = fit_calibrator(
            raw_cond_cal, y_cal, config["calibration"]
        )
        calibration_state = stored_fold["calibration_state"]
        for actual, expected, name in (
            (fixed_slope, calibration_state["fixed"]["slope"], "fixed calibration slope"),
            (fixed_intercept, calibration_state["fixed"]["intercept"], "fixed calibration intercept"),
            (cond_slope, calibration_state["conditional"]["slope"], "conditional calibration slope"),
            (cond_intercept, calibration_state["conditional"]["intercept"], "conditional calibration intercept"),
        ):
            assert_close(actual, expected, name)
        # The independent fit above verifies the published calibration state.
        # Reconstruct artifact bytes from that exact state: two BLAS-equivalent
        # fits can differ below 1e-12 yet round an encoded probability on opposite
        # sides of its tenth-decimal boundary.
        fixed_slope = float(calibration_state["fixed"]["slope"])
        fixed_intercept = float(calibration_state["fixed"]["intercept"])
        cond_slope = float(calibration_state["conditional"]["slope"])
        cond_intercept = float(calibration_state["conditional"]["intercept"])
        calibrated_fixed = apply_calibrator(raw_fixed_test, fixed_slope, fixed_intercept)
        calibrated_cond = apply_calibrator(raw_cond_test, cond_slope, cond_intercept)
        climate_vector = date_climatology(train, grid)
        climatology = np.tile(climate_vector, (len(test), 1))
        consensus = (
            np.asarray([row["consensus_remaining_max_f"] for row in test])[:, None]
            >= np.asarray(grid)[None, :]
        ).astype(float)
        arrays = {
            "raw_fixed_survival": raw_fixed_test,
            "calibrated_fixed_survival": calibrated_fixed,
            "raw_conditional_survival": raw_cond_test,
            "calibrated_conditional_survival": calibrated_cond,
            "date_weighted_climatology_survival": climatology,
            "consensus_survival": consensus,
        }
        for values in arrays.values():
            check_distribution(values)
        for index, row in enumerate(test):
            key = (row["station"], row["event_local_date"], row["decision_time_utc"])
            expected_keys.add(key)
            stored = prediction_by_key.get(key)
            if stored is None or int(stored["fold_id"]) != fold["fold_id"]:
                raise DenseV3ValidationError("missing or wrong-fold prediction")
            if stored["target_survival"] != encode(y_test[index]):
                raise DenseV3ValidationError("dense target mismatch")
            for field, values in arrays.items():
                rebuilt = encode(values[index])
                if stored[field] != rebuilt:
                    stored_tokens = stored[field].split("|")
                    rebuilt_tokens = rebuilt.split("|")
                    stored_values = np.asarray([float(value) for value in stored_tokens])
                    max_abs = float(np.max(np.abs(stored_values - values[index])))
                    if field in {
                        "raw_fixed_survival",
                        "calibrated_fixed_survival",
                        "raw_conditional_survival",
                        "calibrated_conditional_survival",
                    } and max_abs <= 1e-10:
                        continue
                    first_difference = next(
                        position
                        for position, pair in enumerate(
                            zip(stored_tokens, rebuilt_tokens, strict=True)
                        )
                        if pair[0] != pair[1]
                    )
                    raise DenseV3ValidationError(
                        f"{field} mismatch at {key}; max_abs={max_abs:.3e}; "
                        f"threshold_index={first_difference}; "
                        f"stored={stored_tokens[first_difference]}; "
                        f"rebuilt={rebuilt_tokens[first_difference]}"
                    )
            assert_close(
                float(stored["conditional_scale_degf"]),
                round(float(cond_scale[index]), 10),
                "conditional scale",
                tolerance=1e-10,
            )
        for event_date in fold["test_dates"]:
            indices = [
                index for index, row in enumerate(test) if row["event_local_date"] == event_date
            ]
            selected_y = y_test[indices]
            labels = np.asarray([test[index]["label_max_temp_f"] for index in indices])
            bundles = {
                "raw_fixed": raw_fixed_test[indices],
                "calibrated_fixed": calibrated_fixed[indices],
                "raw_conditional": raw_cond_test[indices],
                "calibrated_conditional": calibrated_cond[indices],
                "date_weighted_climatology": climatology[indices],
                "consensus": consensus[indices],
            }
            result: dict[str, Any] = {
                "fold_id": fold["fold_id"],
                "event_local_date": event_date,
                "decision_count": len(indices),
            }
            for name, values in bundles.items():
                for metric, value in metrics(selected_y, values).items():
                    result[f"{name}_{metric}"] = value
            for name, values in (
                ("calibrated_fixed", calibrated_fixed[indices]),
                ("calibrated_conditional", calibrated_cond[indices]),
            ):
                for metric, value in interval_summary(values, labels, grid).items():
                    result[f"{name}_{metric}"] = value
            result["conditional_minus_fixed_crps_degf"] = (
                result["calibrated_conditional_crps_degf"]
                - result["calibrated_fixed_crps_degf"]
            )
            daily.append(result)
    if expected_keys != set(prediction_by_key):
        raise DenseV3ValidationError("prediction key set mismatch")
    if len(daily) != len(stored_metrics["daily"]):
        raise DenseV3ValidationError("daily metric count mismatch")
    for rebuilt, stored in zip(daily, stored_metrics["daily"], strict=True):
        for key, expected in rebuilt.items():
            assert_close(stored[key], expected, f"daily {key}")

    weights = [value["decision_count"] for value in daily]
    rebuilt_aggregate: dict[str, Any] = {
        "held_out_date_count": len(daily),
        "held_out_decision_count": len(predictions),
    }
    for name in (
        "raw_fixed",
        "calibrated_fixed",
        "raw_conditional",
        "calibrated_conditional",
        "date_weighted_climatology",
        "consensus",
    ):
        for metric in ("crps_degf", "mean_threshold_brier", "binary_log_loss"):
            key = f"{name}_{metric}"
            rebuilt_aggregate[key] = float(
                np.average([value[key] for value in daily], weights=weights)
            )
    for name in ("calibrated_fixed", "calibrated_conditional"):
        for metric in (
            "interval_50_coverage",
            "interval_50_mean_width_f",
            "interval_90_coverage",
            "interval_90_mean_width_f",
        ):
            key = f"{name}_{metric}"
            rebuilt_aggregate[key] = float(
                np.average([value[key] for value in daily], weights=weights)
            )
    differences = [value["conditional_minus_fixed_crps_degf"] for value in daily]
    rebuilt_aggregate["mean_date_conditional_minus_fixed_crps_degf"] = float(
        np.mean(differences)
    )
    rng = np.random.default_rng(int(config["evaluation"]["bootstrap_seed"]))
    array = np.asarray(differences)
    indices = rng.integers(
        0,
        len(array),
        size=(int(config["evaluation"]["bootstrap_resamples"]), len(array)),
    )
    rebuilt_aggregate["date_block_bootstrap_95pct_ci"] = [
        float(value) for value in np.quantile(np.mean(array[indices], axis=1), [0.025, 0.975])
    ]
    for key, expected in rebuilt_aggregate.items():
        if isinstance(expected, list):
            for index, value in enumerate(expected):
                assert_close(stored_metrics[key][index], value, f"aggregate {key}")
        else:
            assert_close(stored_metrics[key], expected, f"aggregate {key}")
    expected_verdict = (
        "CONDITIONAL_WIDTH_CLEARS_PRIMARY_CRPS_GATE_PENDING_STABILITY_AUDIT"
        if rebuilt_aggregate["date_block_bootstrap_95pct_ci"][1] < 0
        else "NO_GO_CONDITIONAL_WIDTH_DOES_NOT_CLEAR_FIXED_WIDTH_CRPS_GATE"
    )
    if manifest["verdict"] != expected_verdict:
        raise DenseV3ValidationError("verdict mismatch")
    return {
        "schema_version": 1,
        "validation_id": "intraday_probability_model_v3_dense_validation_v1",
        "verdict": "PASS",
        "model_verdict": expected_verdict,
        "held_out_date_count": len(daily),
        "held_out_decision_count": len(predictions),
        "reconstructed_probability_count_per_model": len(predictions) * len(grid),
        "trainer_sha256": file_sha256(program_path),
        "validator_sha256": file_sha256(Path(__file__)),
        "predictions_sha256": manifest["artifacts"]["predictions"]["sha256"],
        "checks": [
            "exact config, trainer, dependency, input, and artifact identities",
            "date-grouped walk-forward partitions and label availability",
            "training-only location and width preprocessing",
            "fixed and conditional model fit state",
            "calibration-only positive-slope logit state",
            "all dense targets, scales, survival curves, and bracket invariants",
            "date-weighted climatology and consensus references",
            "daily and aggregate CRPS, Brier, log loss, intervals, bootstrap, and verdict",
        ],
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output-directory", type=Path)
    parser.add_argument("--result", type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        config = json.loads(args.config.read_text(encoding="utf-8"))
        output_directory = args.output_directory or resolve_path(
            config["outputs"]["directory"]
        )
        result = validate(config, output_directory)
        result_path = args.result or output_directory / "validation_result.json"
        result_path.write_bytes(canonical_json_bytes(result))
    except (OSError, KeyError, ValueError, json.JSONDecodeError, DenseV3ValidationError) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(
        f"PASS: reconstructed {result['reconstructed_probability_count_per_model']:,} "
        "probabilities per model"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
