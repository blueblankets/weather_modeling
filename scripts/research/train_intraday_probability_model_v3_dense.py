#!/usr/bin/env python3
"""Train fixed- and conditional-width dense KLAX survival distributions."""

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
import sys
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs/intraday_probability_model_v3_dense_klax_pilot.json"
V2_PATH = ROOT / "scripts/research/train_intraday_probability_model_v2.py"
V2_SPEC = importlib.util.spec_from_file_location("dense_v3_v2_contract", V2_PATH)
if V2_SPEC is None or V2_SPEC.loader is None:
    raise RuntimeError("cannot load V2 contract implementation")
V2 = importlib.util.module_from_spec(V2_SPEC)
V2_SPEC.loader.exec_module(V2)


class DenseV3Error(RuntimeError):
    """Raised when a dense-model contract or invariant fails."""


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


def resolve_path(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


def thresholds_from_config(config: dict[str, Any]) -> list[float]:
    grid = config["threshold_grid"]
    start = int(grid["start_f"])
    end = int(grid["end_f"])
    step = int(grid["step_f"])
    if step != 1 or start >= end:
        raise DenseV3Error("V3 requires an ascending one-degree threshold grid")
    return [float(value) for value in range(start, end + 1, step)]


def verify_inputs(config: dict[str, Any]) -> tuple[Path, dict[str, Any]]:
    contract = config["training_view"]
    view_path = resolve_path(contract["path"])
    manifest_path = resolve_path(contract["manifest_path"])
    validation_path = resolve_path(contract["validation_path"])
    dependency_path = resolve_path(config["shared_v2_implementation"]["path"])
    checks = (
        (view_path, contract["bytes"], contract["sha256"], "training view"),
        (
            manifest_path,
            None,
            contract["manifest_sha256"],
            "training view manifest",
        ),
        (
            validation_path,
            None,
            contract["validation_sha256"],
            "training view validation",
        ),
        (
            dependency_path,
            None,
            config["shared_v2_implementation"]["sha256"],
            "shared V2 implementation",
        ),
    )
    for path, expected_bytes, expected_sha, name in checks:
        if not path.is_file():
            raise DenseV3Error(f"{name} is missing")
        if expected_bytes is not None and path.stat().st_size != int(expected_bytes):
            raise DenseV3Error(f"{name} size mismatch")
        if file_sha256(path) != expected_sha:
            raise DenseV3Error(f"{name} SHA-256 mismatch")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    validation = json.loads(validation_path.read_text(encoding="utf-8"))
    if manifest.get("verdict") != "PASS" or validation.get("verdict") != "PASS":
        raise DenseV3Error("training view is not independently accepted")
    if manifest.get("output", {}).get("sha256") != contract["sha256"]:
        raise DenseV3Error("training view producer identity mismatch")
    if validation.get("training_view_sha256") != contract["sha256"]:
        raise DenseV3Error("training view validator identity mismatch")
    if manifest.get("feature_allowlist") != config["feature_allowlist"]:
        raise DenseV3Error("feature allowlist differs from accepted training view")
    return view_path, manifest


def check_config(config: dict[str, Any]) -> None:
    V2.check_leakage(config)
    thresholds_from_config(config)
    width_features = list(config["width_feature_allowlist"])
    permitted = {"decision_progress_fraction", *config["feature_allowlist"]}
    if len(width_features) != len(set(width_features)):
        raise DenseV3Error("duplicate width feature")
    if not set(width_features) <= permitted:
        raise DenseV3Error("width feature is not causal or accepted")
    evaluation = config["evaluation"]
    if evaluation.get("seasonal_climatology_is_gate") is not False:
        raise DenseV3Error("seasonal climatology must not silently become the gate")
    if evaluation.get("absorbing_state_projection") is not False:
        raise DenseV3Error("cross-operator absorbing-state projection is unsafe")


def decision_progress(value: str, config: dict[str, Any]) -> float:
    instant = V2.parse_utc(value)
    local = instant.astimezone(ZoneInfo(config["timezone"]))
    minute = local.hour * 60 + local.minute
    start = int(config["decision_grid"]["local_start_hour"]) * 60
    end = int(config["decision_grid"]["local_end_hour"]) * 60
    if minute < start or minute > end or end <= start:
        raise DenseV3Error(f"decision time outside declared local grid: {value}")
    return (minute - start) / (end - start)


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
            raise DenseV3Error(f"training view columns missing: {missing}")
        for line_number, raw in enumerate(reader, start=2):
            if raw["station"] != config["station"]:
                raise DenseV3Error(f"station substitution at line {line_number}")
            key = (raw["station"], raw["event_local_date"], raw["decision_time_utc"])
            if key in seen:
                raise DenseV3Error(f"duplicate decision key at line {line_number}")
            seen.add(key)
            label = float(raw["label_max_temp_f"])
            if not math.isfinite(label) or label != round(label):
                raise DenseV3Error(f"noninteger or invalid label at line {line_number}")
            row: dict[str, Any] = {
                "station": raw["station"],
                "event_local_date": raw["event_local_date"],
                "decision_time_utc": raw["decision_time_utc"],
                "label_available_at_utc": raw["label_available_at_utc"],
                "label_authoritative_for_kalshi": raw[
                    "label_authoritative_for_kalshi"
                ],
                "label_max_temp_f": label,
                "decision_progress_fraction": decision_progress(
                    raw["decision_time_utc"], config
                ),
            }
            for feature in features:
                row[feature] = V2.parse_number(raw[feature])
            if row["label_authoritative_for_kalshi"] != "false":
                raise DenseV3Error("pilot label unexpectedly claims Kalshi authority")
            rows.append(row)
    if not rows:
        raise DenseV3Error("training view has no rows")
    ordered = sorted(
        rows,
        key=lambda row: (
            row["station"],
            row["event_local_date"],
            row["decision_time_utc"],
        ),
    )
    if rows != ordered:
        raise DenseV3Error("training view key order is not deterministic")
    return rows


def target_matrix(rows: list[dict[str, Any]], thresholds: list[float]) -> np.ndarray:
    values = np.asarray([row["label_max_temp_f"] for row in rows], dtype=float)
    return (values[:, None] >= np.asarray(thresholds)[None, :]).astype(float)


def date_weighted_climatology(
    rows: list[dict[str, Any]], thresholds: list[float]
) -> np.ndarray:
    labels: dict[str, float] = {}
    for row in rows:
        date = row["event_local_date"]
        value = float(row["label_max_temp_f"])
        if date in labels and labels[date] != value:
            raise DenseV3Error(f"inconsistent label within date {date}")
        labels[date] = value
    unique = [{"label_max_temp_f": labels[value]} for value in sorted(labels)]
    return np.mean(target_matrix(unique, thresholds), axis=0)


def sigmoid(values: np.ndarray) -> np.ndarray:
    clipped = np.clip(values, -40.0, 40.0)
    return 1.0 / (1.0 + np.exp(-clipped))


def predict_conditional_width(
    x_location: np.ndarray,
    x_width: np.ndarray,
    beta: np.ndarray,
    bias: float,
    gamma: np.ndarray,
    log_scale_bias: float,
    thresholds: list[float],
    minimum_scale: float,
    maximum_scale: float,
) -> tuple[np.ndarray, np.ndarray]:
    raw_eta = x_width @ gamma + log_scale_bias
    eta = np.clip(raw_eta, math.log(minimum_scale), math.log(maximum_scale))
    scale = np.exp(eta)
    location = x_location @ beta + bias
    logits = (location[:, None] - np.asarray(thresholds)[None, :]) / scale[:, None]
    return sigmoid(logits), scale


def fit_conditional_width(
    x_location: np.ndarray,
    x_width: np.ndarray,
    y: np.ndarray,
    thresholds: list[float],
    initial_beta: np.ndarray,
    initial_bias: float,
    config: dict[str, Any],
) -> tuple[np.ndarray, float, np.ndarray, float]:
    beta = initial_beta.astype(float).copy()
    bias = float(initial_bias)
    gamma = np.zeros(x_width.shape[1], dtype=float)
    log_scale_bias = math.log(float(config["initial_scale_degf"]))
    threshold_array = np.asarray(thresholds, dtype=float)
    minimum = float(config["minimum_scale_degf"])
    maximum = float(config["maximum_scale_degf"])
    denominator = y.shape[0] * y.shape[1]
    for _ in range(int(config["grad_steps"])):
        raw_eta = x_width @ gamma + log_scale_bias
        low = math.log(minimum)
        high = math.log(maximum)
        eta = np.clip(raw_eta, low, high)
        scale = np.exp(eta)
        location = x_location @ beta + bias
        logits = (location[:, None] - threshold_array[None, :]) / scale[:, None]
        probabilities = sigmoid(logits)
        error = probabilities - y
        location_row_gradient = np.sum(error / scale[:, None], axis=1) / denominator
        beta_gradient = (
            x_location.T @ location_row_gradient
            + float(config["location_regularization_l2"]) * beta
        )
        bias_gradient = float(np.sum(location_row_gradient))
        eta_row_gradient = np.sum(-error * logits, axis=1) / denominator
        unclipped = ((raw_eta > low) & (raw_eta < high)).astype(float)
        eta_row_gradient *= unclipped
        gamma_gradient = (
            x_width.T @ eta_row_gradient
            + float(config["width_regularization_l2"]) * gamma
        )
        eta_bias_gradient = float(np.sum(eta_row_gradient))
        beta -= float(config["location_learning_rate"]) * beta_gradient
        bias -= float(config["location_learning_rate"]) * bias_gradient
        gamma -= float(config["width_learning_rate"]) * gamma_gradient
        log_scale_bias -= float(config["width_learning_rate"]) * eta_bias_gradient
    return beta, bias, gamma, log_scale_bias


def fit_shared_logit_calibrator(
    probabilities: np.ndarray,
    y: np.ndarray,
    config: dict[str, Any],
) -> tuple[float, float]:
    clipped = np.clip(probabilities, 1e-9, 1 - 1e-9)
    logits = np.log(clipped / (1.0 - clipped))
    log_slope = 0.0
    intercept = 0.0
    low = math.log(float(config["slope_minimum"]))
    high = math.log(float(config["slope_maximum"]))
    for _ in range(int(config["grad_steps"])):
        slope = math.exp(log_slope)
        calibrated = sigmoid(slope * logits + intercept)
        error = calibrated - y
        log_slope_gradient = float(np.mean(error * slope * logits))
        intercept_gradient = float(np.mean(error))
        log_slope = float(
            np.clip(
                log_slope - float(config["learning_rate"]) * log_slope_gradient,
                low,
                high,
            )
        )
        intercept -= float(config["learning_rate"]) * intercept_gradient
    return math.exp(log_slope), intercept


def apply_shared_logit_calibrator(
    probabilities: np.ndarray, slope: float, intercept: float
) -> np.ndarray:
    clipped = np.clip(probabilities, 1e-9, 1 - 1e-9)
    logits = np.log(clipped / (1.0 - clipped))
    return sigmoid(slope * logits + intercept)


def verify_survival(probabilities: np.ndarray, name: str) -> None:
    if not np.all(np.isfinite(probabilities)):
        raise DenseV3Error(f"{name} contains nonfinite probabilities")
    if np.any(probabilities < 0.0) or np.any(probabilities > 1.0):
        raise DenseV3Error(f"{name} probability outside [0,1]")
    if np.any(np.diff(probabilities, axis=1) > 1e-12):
        raise DenseV3Error(f"{name} is nonmonotone in threshold")


def discrete_crps(y: np.ndarray, probabilities: np.ndarray, step_f: float = 1.0) -> float:
    return float(np.mean(np.sum((probabilities - y) ** 2, axis=1) * step_f))


def binary_brier(y: np.ndarray, probabilities: np.ndarray) -> float:
    return float(np.mean((probabilities - y) ** 2))


def binary_log_loss(y: np.ndarray, probabilities: np.ndarray) -> float:
    clipped = np.clip(probabilities, 1e-9, 1 - 1e-9)
    return float(np.mean(-(y * np.log(clipped) + (1.0 - y) * np.log(1.0 - clipped))))


def survival_to_brackets(probabilities: np.ndarray) -> np.ndarray:
    result = np.column_stack(
        [
            1.0 - probabilities[:, 0],
            probabilities[:, :-1] - probabilities[:, 1:],
            probabilities[:, -1],
        ]
    )
    if np.any(result < -1e-12) or not np.allclose(np.sum(result, axis=1), 1.0):
        raise DenseV3Error("survival-to-bracket conversion failed")
    return np.maximum(result, 0.0)


def interval_summary(
    probabilities: np.ndarray, labels: np.ndarray, thresholds: list[float]
) -> dict[str, float]:
    brackets = survival_to_brackets(probabilities)
    support = np.asarray([thresholds[0] - 1, *thresholds[:-1], thresholds[-1]])
    cumulative = np.cumsum(brackets, axis=1)

    def quantile(level: float) -> np.ndarray:
        indices = np.argmax(cumulative >= level, axis=1)
        return support[indices]

    result: dict[str, float] = {}
    for name, lower_level, upper_level in (("50", 0.25, 0.75), ("90", 0.05, 0.95)):
        lower = quantile(lower_level)
        upper = quantile(upper_level)
        result[f"interval_{name}_coverage"] = float(
            np.mean((labels >= lower) & (labels <= upper))
        )
        result[f"interval_{name}_mean_width_f"] = float(np.mean(upper - lower))
    return result


def encode_vector(values: np.ndarray) -> str:
    return "|".join(f"{float(value):.10f}" for value in values)


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(canonical_json_bytes(value))
    os.replace(temporary, path)


def write_predictions(path: Path, rows: list[dict[str, Any]]) -> None:
    fields = [
        "fold_id",
        "station",
        "event_local_date",
        "decision_time_utc",
        "label_max_temp_f",
        "fixed_scale_degf",
        "conditional_scale_degf",
        "target_survival",
        "raw_fixed_survival",
        "calibrated_fixed_survival",
        "raw_conditional_survival",
        "calibrated_conditional_survival",
        "date_weighted_climatology_survival",
        "consensus_survival",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=fields, lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)
    os.replace(temporary, path)


def metric_bundle(y: np.ndarray, probabilities: np.ndarray) -> dict[str, float]:
    return {
        "crps_degf": discrete_crps(y, probabilities),
        "mean_threshold_brier": binary_brier(y, probabilities),
        "binary_log_loss": binary_log_loss(y, probabilities),
    }


def run(config: dict[str, Any], output_directory: Path) -> dict[str, Any]:
    check_config(config)
    view_path, view_manifest = verify_inputs(config)
    rows = load_rows(view_path, config)
    dates = sorted({row["event_local_date"] for row in rows})
    folds = V2.build_folds(dates, config)
    V2.enforce_label_availability(rows, folds)
    thresholds = thresholds_from_config(config)
    features = list(config["feature_allowlist"])
    width_features = list(config["width_feature_allowlist"])
    prediction_rows: list[dict[str, Any]] = []
    daily_metrics: list[dict[str, Any]] = []
    fold_manifests: list[dict[str, Any]] = []

    for fold in folds:
        train = V2.rows_for_dates(rows, fold["train_dates"])
        calibration = V2.rows_for_dates(rows, fold["calibration_dates"])
        test = V2.rows_for_dates(rows, fold["test_dates"])
        location_preprocessor = V2.Preprocessor.fit(train, features)
        width_preprocessor = V2.Preprocessor.fit(train, width_features)
        x_train = location_preprocessor.transform(train)
        x_cal = location_preprocessor.transform(calibration)
        x_test = location_preprocessor.transform(test)
        w_train = width_preprocessor.transform(train)
        w_cal = width_preprocessor.transform(calibration)
        w_test = width_preprocessor.transform(test)
        y_train = target_matrix(train, thresholds)
        y_cal = target_matrix(calibration, thresholds)
        y_test = target_matrix(test, thresholds)

        fixed_cfg = config["fixed_width_model"]
        fixed_beta, fixed_bias = V2.fit_monotone_logistic_v2(
            x_train,
            y_train,
            thresholds,
            float(fixed_cfg["scale_degf"]),
            float(fixed_cfg["regularization_l2"]),
            int(fixed_cfg["grad_steps"]),
            float(fixed_cfg["learning_rate"]),
            float(fixed_cfg["initial_bias_degf"]),
        )
        fixed_beta = np.asarray([round(float(value), 10) for value in fixed_beta])
        fixed_bias = round(float(fixed_bias), 10)

        conditional_cfg = config["conditional_width_model"]
        conditional_beta, conditional_bias, gamma, log_scale_bias = (
            fit_conditional_width(
                x_train,
                w_train,
                y_train,
                thresholds,
                fixed_beta,
                fixed_bias,
                conditional_cfg,
            )
        )
        conditional_beta = np.asarray(
            [round(float(value), 10) for value in conditional_beta]
        )
        conditional_bias = round(float(conditional_bias), 10)
        gamma = np.asarray([round(float(value), 10) for value in gamma])
        log_scale_bias = round(float(log_scale_bias), 10)

        fixed_scale = float(fixed_cfg["scale_degf"])
        raw_fixed_cal = V2.predict_survival(
            x_cal, fixed_beta, fixed_bias, thresholds, fixed_scale
        )
        raw_fixed_test = V2.predict_survival(
            x_test, fixed_beta, fixed_bias, thresholds, fixed_scale
        )
        raw_conditional_cal, conditional_cal_scale = predict_conditional_width(
            x_cal,
            w_cal,
            conditional_beta,
            conditional_bias,
            gamma,
            log_scale_bias,
            thresholds,
            float(conditional_cfg["minimum_scale_degf"]),
            float(conditional_cfg["maximum_scale_degf"]),
        )
        raw_conditional_test, conditional_test_scale = predict_conditional_width(
            x_test,
            w_test,
            conditional_beta,
            conditional_bias,
            gamma,
            log_scale_bias,
            thresholds,
            float(conditional_cfg["minimum_scale_degf"]),
            float(conditional_cfg["maximum_scale_degf"]),
        )
        calibration_cfg = config["calibration"]
        fixed_cal_slope, fixed_cal_intercept = fit_shared_logit_calibrator(
            raw_fixed_cal, y_cal, calibration_cfg
        )
        conditional_cal_slope, conditional_cal_intercept = (
            fit_shared_logit_calibrator(
                raw_conditional_cal, y_cal, calibration_cfg
            )
        )
        calibrated_fixed = apply_shared_logit_calibrator(
            raw_fixed_test, fixed_cal_slope, fixed_cal_intercept
        )
        calibrated_conditional = apply_shared_logit_calibrator(
            raw_conditional_test, conditional_cal_slope, conditional_cal_intercept
        )
        climatology_vector = date_weighted_climatology(train, thresholds)
        climatology = np.tile(climatology_vector, (len(test), 1))
        consensus = (
            np.asarray([row["consensus_remaining_max_f"] for row in test])[:, None]
            >= np.asarray(thresholds)[None, :]
        ).astype(float)
        for name, values in (
            ("raw fixed", raw_fixed_test),
            ("calibrated fixed", calibrated_fixed),
            ("raw conditional", raw_conditional_test),
            ("calibrated conditional", calibrated_conditional),
            ("climatology", climatology),
            ("consensus", consensus),
        ):
            verify_survival(values, name)
            survival_to_brackets(values)

        for index, row in enumerate(test):
            prediction_rows.append(
                {
                    "fold_id": fold["fold_id"],
                    "station": row["station"],
                    "event_local_date": row["event_local_date"],
                    "decision_time_utc": row["decision_time_utc"],
                    "label_max_temp_f": f"{row['label_max_temp_f']:.1f}",
                    "fixed_scale_degf": f"{fixed_scale:.10f}",
                    "conditional_scale_degf": f"{conditional_test_scale[index]:.10f}",
                    "target_survival": encode_vector(y_test[index]),
                    "raw_fixed_survival": encode_vector(raw_fixed_test[index]),
                    "calibrated_fixed_survival": encode_vector(calibrated_fixed[index]),
                    "raw_conditional_survival": encode_vector(
                        raw_conditional_test[index]
                    ),
                    "calibrated_conditional_survival": encode_vector(
                        calibrated_conditional[index]
                    ),
                    "date_weighted_climatology_survival": encode_vector(
                        climatology[index]
                    ),
                    "consensus_survival": encode_vector(consensus[index]),
                }
            )

        for event_date in fold["test_dates"]:
            indices = [
                index
                for index, row in enumerate(test)
                if row["event_local_date"] == event_date
            ]
            labels = np.asarray([test[index]["label_max_temp_f"] for index in indices])
            bundles = {
                "raw_fixed": raw_fixed_test[indices],
                "calibrated_fixed": calibrated_fixed[indices],
                "raw_conditional": raw_conditional_test[indices],
                "calibrated_conditional": calibrated_conditional[indices],
                "date_weighted_climatology": climatology[indices],
                "consensus": consensus[indices],
            }
            daily: dict[str, Any] = {
                "fold_id": fold["fold_id"],
                "event_local_date": event_date,
                "decision_count": len(indices),
            }
            selected_y = y_test[indices]
            for name, values in bundles.items():
                for metric, value in metric_bundle(selected_y, values).items():
                    daily[f"{name}_{metric}"] = value
            daily.update(
                {
                    f"calibrated_fixed_{key}": value
                    for key, value in interval_summary(
                        calibrated_fixed[indices], labels, thresholds
                    ).items()
                }
            )
            daily.update(
                {
                    f"calibrated_conditional_{key}": value
                    for key, value in interval_summary(
                        calibrated_conditional[indices], labels, thresholds
                    ).items()
                }
            )
            daily["conditional_minus_fixed_crps_degf"] = (
                daily["calibrated_conditional_crps_degf"]
                - daily["calibrated_fixed_crps_degf"]
            )
            daily_metrics.append(daily)

        fold_manifests.append(
            {
                **fold,
                "train_rows": len(train),
                "calibration_rows": len(calibration),
                "test_rows": len(test),
                "location_preprocessor": location_preprocessor.state(),
                "width_preprocessor": width_preprocessor.state(),
                "fixed_model_state": {
                    "beta": fixed_beta.tolist(),
                    "bias": fixed_bias,
                    "scale_degf": fixed_scale,
                },
                "conditional_model_state": {
                    "beta": conditional_beta.tolist(),
                    "bias": conditional_bias,
                    "gamma": gamma.tolist(),
                    "log_scale_bias": log_scale_bias,
                    "minimum_scale_degf": float(
                        conditional_cfg["minimum_scale_degf"]
                    ),
                    "maximum_scale_degf": float(
                        conditional_cfg["maximum_scale_degf"]
                    ),
                    "calibration_scale_range_degf": [
                        float(np.min(conditional_cal_scale)),
                        float(np.max(conditional_cal_scale)),
                    ],
                    "test_scale_range_degf": [
                        float(np.min(conditional_test_scale)),
                        float(np.max(conditional_test_scale)),
                    ],
                },
                "calibration_state": {
                    "fixed": {
                        "slope": fixed_cal_slope,
                        "intercept": fixed_cal_intercept,
                    },
                    "conditional": {
                        "slope": conditional_cal_slope,
                        "intercept": conditional_cal_intercept,
                    },
                },
                "date_weighted_training_climatology": climatology_vector.tolist(),
            }
        )

    weights = [value["decision_count"] for value in daily_metrics]
    model_names = (
        "raw_fixed",
        "calibrated_fixed",
        "raw_conditional",
        "calibrated_conditional",
        "date_weighted_climatology",
        "consensus",
    )
    aggregate: dict[str, Any] = {
        "held_out_date_count": len(daily_metrics),
        "held_out_decision_count": len(prediction_rows),
    }
    for name in model_names:
        for metric in ("crps_degf", "mean_threshold_brier", "binary_log_loss"):
            key = f"{name}_{metric}"
            aggregate[key] = float(
                np.average([value[key] for value in daily_metrics], weights=weights)
            )
    for model_name in ("calibrated_fixed", "calibrated_conditional"):
        for key in (
            "interval_50_coverage",
            "interval_50_mean_width_f",
            "interval_90_coverage",
            "interval_90_mean_width_f",
        ):
            full_key = f"{model_name}_{key}"
            aggregate[full_key] = float(
                np.average(
                    [value[full_key] for value in daily_metrics], weights=weights
                )
            )
    differences = [
        value["conditional_minus_fixed_crps_degf"] for value in daily_metrics
    ]
    aggregate["mean_date_conditional_minus_fixed_crps_degf"] = float(
        np.mean(differences)
    )
    aggregate["date_block_bootstrap_95pct_ci"] = list(
        V2.bootstrap_mean_ci(
            differences,
            int(config["evaluation"]["bootstrap_resamples"]),
            int(config["evaluation"]["bootstrap_seed"]),
        )
    )
    aggregate["daily"] = daily_metrics
    primary_gate_passes = aggregate["date_block_bootstrap_95pct_ci"][1] < 0
    verdict = (
        "CONDITIONAL_WIDTH_CLEARS_PRIMARY_CRPS_GATE_PENDING_STABILITY_AUDIT"
        if primary_gate_passes
        else "NO_GO_CONDITIONAL_WIDTH_DOES_NOT_CLEAR_FIXED_WIDTH_CRPS_GATE"
    )

    output_directory.mkdir(parents=True, exist_ok=True)
    outputs = config["outputs"]
    prediction_path = output_directory / outputs["predictions"]
    folds_path = output_directory / outputs["folds"]
    metrics_path = output_directory / outputs["metrics"]
    manifest_path = output_directory / outputs["manifest"]
    write_predictions(prediction_path, prediction_rows)
    atomic_json(folds_path, fold_manifests)
    atomic_json(metrics_path, aggregate)
    manifest = {
        "schema_version": 1,
        "model_id": config["model_id"],
        "verdict": verdict,
        "claim_scope": "single_station_ten_month_dense_distribution_pilot",
        "config_canonical_sha256": hashlib.sha256(
            canonical_json_bytes(config)
        ).hexdigest(),
        "program_sha256": file_sha256(Path(__file__)),
        "shared_v2_implementation_sha256": config["shared_v2_implementation"][
            "sha256"
        ],
        "training_view": {
            "sha256": file_sha256(view_path),
            "rows": view_manifest["output"]["rows"],
            "manifest_sha256": config["training_view"]["manifest_sha256"],
            "validation_sha256": config["training_view"]["validation_sha256"],
        },
        "thresholds_f": thresholds,
        "fold_count": len(folds),
        "held_out_date_count": len(daily_metrics),
        "held_out_decision_count": len(prediction_rows),
        "feature_allowlist": features,
        "width_feature_allowlist": width_features,
        "primary_metrics": {
            key: aggregate[key]
            for key in (
                "calibrated_fixed_crps_degf",
                "calibrated_conditional_crps_degf",
                "date_weighted_climatology_crps_degf",
                "consensus_crps_degf",
                "mean_date_conditional_minus_fixed_crps_degf",
                "date_block_bootstrap_95pct_ci",
            )
        },
        "artifacts": {
            "predictions": {
                "path": prediction_path.name,
                "bytes": prediction_path.stat().st_size,
                "sha256": file_sha256(prediction_path),
            },
            "folds": {
                "path": folds_path.name,
                "bytes": folds_path.stat().st_size,
                "sha256": file_sha256(folds_path),
            },
            "metrics": {
                "path": metrics_path.name,
                "bytes": metrics_path.stat().st_size,
                "sha256": file_sha256(metrics_path),
            },
        },
        "scope_guardrails": config["scope_guardrails"],
    }
    atomic_json(manifest_path, manifest)
    return manifest


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output-directory", type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        config = json.loads(args.config.read_text(encoding="utf-8"))
        output_directory = args.output_directory or resolve_path(
            config["outputs"]["directory"]
        )
        manifest = run(config, output_directory)
    except (OSError, KeyError, ValueError, json.JSONDecodeError, DenseV3Error) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(
        f"{manifest['verdict']}: "
        f"fixed CRPS {manifest['primary_metrics']['calibrated_fixed_crps_degf']:.6f}; "
        "conditional CRPS "
        f"{manifest['primary_metrics']['calibrated_conditional_crps_degf']:.6f}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
