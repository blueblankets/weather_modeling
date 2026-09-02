"""Independently validate the KLAX V2 walk-forward probability baseline."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np


ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_CONFIG = ROOT / "configs/intraday_probability_model_v2_pilot.json"
DEFAULT_REPORT = (
    ROOT
    / "reports/research/intraday_probability_model_v2_pilot"
    / "validation_result.json"
)


class ModelV2ValidationError(RuntimeError):
    """Raised when independent reconstruction finds a contract violation."""


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_json_bytes(value: Any) -> bytes:
    return (
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        + "\n"
    ).encode("ascii")


def resolve_path(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


def parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ModelV2ValidationError(f"timestamp lacks timezone: {value}")
    return parsed.astimezone(timezone.utc)


def verify_artifacts(
    config: dict[str, Any], output_directory: Path
) -> tuple[Path, dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    contract = config["training_view"]
    view_path = resolve_path(str(contract["path"]))
    view_manifest_path = resolve_path(str(contract["manifest_path"]))
    view_validation_path = resolve_path(str(contract["validation_path"]))
    names = config["outputs"]
    model_manifest_path = output_directory / names["manifest"]
    folds_path = output_directory / names["folds"]
    metrics_path = output_directory / names["metrics"]
    predictions_path = output_directory / names["predictions"]
    required = [
        view_path,
        view_manifest_path,
        view_validation_path,
        model_manifest_path,
        folds_path,
        metrics_path,
        predictions_path,
    ]
    if any(not path.is_file() for path in required):
        raise ModelV2ValidationError("one or more bound artifacts are missing")
    if view_path.stat().st_size != int(contract["bytes"]):
        raise ModelV2ValidationError("training view size mismatch")
    if file_sha256(view_path) != contract["sha256"]:
        raise ModelV2ValidationError("training view SHA-256 mismatch")
    if file_sha256(view_manifest_path) != contract["manifest_sha256"]:
        raise ModelV2ValidationError("training view manifest SHA-256 mismatch")
    if file_sha256(view_validation_path) != contract["validation_sha256"]:
        raise ModelV2ValidationError("training view validation SHA-256 mismatch")
    view_manifest = json.loads(view_manifest_path.read_text(encoding="utf-8"))
    view_validation = json.loads(view_validation_path.read_text(encoding="utf-8"))
    if view_manifest.get("verdict") != "PASS" or view_validation.get("verdict") != "PASS":
        raise ModelV2ValidationError("training view is not independently accepted")

    manifest = json.loads(model_manifest_path.read_text(encoding="utf-8"))
    config_hash = hashlib.sha256(canonical_json_bytes(config)).hexdigest()
    if manifest.get("config_canonical_sha256") != config_hash:
        raise ModelV2ValidationError("model config identity mismatch")
    trainer_path = ROOT / "scripts/research/train_intraday_probability_model_v2.py"
    if manifest.get("program_sha256") != file_sha256(trainer_path):
        raise ModelV2ValidationError("trainer program identity mismatch")
    shared_path = resolve_path(config["shared_model_implementation"]["path"])
    if file_sha256(shared_path) != config["shared_model_implementation"]["sha256"]:
        raise ModelV2ValidationError("shared model implementation identity mismatch")
    if manifest.get("shared_model_implementation_sha256") != file_sha256(shared_path):
        raise ModelV2ValidationError("manifest shared implementation mismatch")
    for name, path in (
        ("predictions", predictions_path),
        ("folds", folds_path),
        ("metrics", metrics_path),
    ):
        binding = manifest.get("artifacts", {}).get(name, {})
        if path.stat().st_size != int(binding.get("bytes", -1)):
            raise ModelV2ValidationError(f"{name} size mismatch")
        if file_sha256(path) != binding.get("sha256"):
            raise ModelV2ValidationError(f"{name} SHA-256 mismatch")
    folds = json.loads(folds_path.read_text(encoding="utf-8"))
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    return view_path, manifest, folds, metrics


def load_view(path: Path, config: dict[str, Any]) -> list[dict[str, Any]]:
    features = list(config["feature_allowlist"])
    thresholds = [int(float(value)) for value in config["thresholds_f"]]
    rows: list[dict[str, Any]] = []
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        for raw in csv.DictReader(handle):
            row: dict[str, Any] = {
                "station": raw["station"],
                "event_local_date": raw["event_local_date"],
                "decision_time_utc": raw["decision_time_utc"],
                "label_available_at_utc": raw["label_available_at_utc"],
                "targets": [int(raw[f"y_ge_{value}"]) for value in thresholds],
            }
            for feature in features:
                text = raw[feature].strip()
                row[feature] = None if text == "" else float(text)
            rows.append(row)
    return rows


def derive_folds(dates: list[str], config: dict[str, Any]) -> list[dict[str, Any]]:
    policy = config["walk_forward"]
    initial = int(policy["initial_train_dates"])
    calibration = int(policy["calibration_dates"])
    embargo = int(policy["label_embargo_dates"])
    test_size = int(policy["test_dates_per_fold"])
    folds: list[dict[str, Any]] = []
    for index in range(int(policy["fold_count"])):
        train_end = initial + index * test_size
        cal_end = train_end + calibration
        test_start = cal_end + embargo
        test_end = test_start + test_size
        folds.append(
            {
                "fold_id": index + 1,
                "train_dates": dates[:train_end],
                "calibration_dates": dates[train_end:cal_end],
                "embargo_dates": dates[cal_end:test_start],
                "test_dates": dates[test_start:test_end],
            }
        )
    return folds


def subset(rows: list[dict[str, Any]], dates: list[str]) -> list[dict[str, Any]]:
    accepted = set(dates)
    return [row for row in rows if row["event_local_date"] in accepted]


def reconstruct_preprocessor(
    rows: list[dict[str, Any]], features: list[str]
) -> dict[str, Any]:
    state: dict[str, Any] = {
        "features": features,
        "output_features": [
            *features,
            *(f"{feature}__missing" for feature in features),
        ],
        "median": {},
        "mean": {},
        "std": {},
    }
    for feature in features:
        values = np.asarray(
            [row[feature] for row in rows if row[feature] is not None], dtype=float
        )
        if len(values) == 0:
            state["median"][feature] = 0.0
            state["mean"][feature] = 0.0
            state["std"][feature] = 1.0
        else:
            state["median"][feature] = float(np.median(values))
            state["mean"][feature] = float(np.mean(values))
            scale = float(np.std(values))
            state["std"][feature] = scale if scale > 0 else 1.0
    return state


def vectorize(
    rows: list[dict[str, Any]], features: list[str], state: dict[str, Any]
) -> np.ndarray:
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


def predict_survival(
    matrix: np.ndarray,
    beta: np.ndarray,
    bias: float,
    thresholds: list[float],
    scale: float,
) -> np.ndarray:
    location = matrix @ beta + bias
    logits = np.clip(
        (location[:, None] - np.asarray(thresholds)[None, :]) / scale,
        -40.0,
        40.0,
    )
    return 1.0 / (1.0 + np.exp(-logits))


def fit_isotonic(x_values: list[float], y_values: list[float]) -> tuple[list[float], list[float]]:
    points = sorted(zip(x_values, y_values), key=lambda item: item[0])
    blocks_x = [[item[0]] for item in points]
    blocks_y = [[item[1]] for item in points]
    index = 0
    while index < len(blocks_x) - 1:
        left = sum(blocks_y[index]) / len(blocks_y[index])
        right = sum(blocks_y[index + 1]) / len(blocks_y[index + 1])
        if left > right + 1e-12:
            blocks_x[index].extend(blocks_x.pop(index + 1))
            blocks_y[index].extend(blocks_y.pop(index + 1))
            index = max(0, index - 1)
        else:
            index += 1
    return (
        [sum(values) / len(values) for values in blocks_x],
        [sum(values) / len(values) for values in blocks_y],
    )


def fit_calibration(raw: np.ndarray, labels: np.ndarray) -> dict[str, Any]:
    centers: list[list[float]] = []
    values: list[list[float]] = []
    fallback: list[bool] = []
    for index in range(raw.shape[1]):
        x_values = [float(value) for value in raw[:, index]]
        y_values = [float(value) for value in labels[:, index]]
        if (
            len(set(round(value, 6) for value in x_values)) < 2
            or len(set(int(value) for value in y_values)) < 2
        ):
            centers.append([])
            values.append([])
            fallback.append(True)
        else:
            fitted_centers, fitted_values = fit_isotonic(x_values, y_values)
            centers.append(fitted_centers)
            values.append(fitted_values)
            fallback.append(False)
    return {"centers": centers, "values": values, "fallback_used": fallback}


def apply_calibration(raw: np.ndarray, state: dict[str, Any]) -> np.ndarray:
    output = np.zeros_like(raw)
    for threshold_index in range(raw.shape[1]):
        centers = state["centers"][threshold_index]
        values = state["values"][threshold_index]
        for row_index, probability in enumerate(raw[:, threshold_index]):
            if not centers:
                calibrated = float(probability)
            elif probability <= centers[0]:
                calibrated = values[0]
            elif probability >= centers[-1]:
                calibrated = values[-1]
            else:
                calibrated = values[-1]
                for index in range(len(centers) - 1):
                    if centers[index] <= probability <= centers[index + 1]:
                        span = centers[index + 1] - centers[index]
                        fraction = 0.0 if span == 0 else (probability - centers[index]) / span
                        calibrated = values[index] + fraction * (
                            values[index + 1] - values[index]
                        )
                        break
            output[row_index, threshold_index] = calibrated
    output = np.clip(output, 0.0, 1.0)
    for row_index in range(len(output)):
        for threshold_index in range(1, output.shape[1]):
            output[row_index, threshold_index] = min(
                output[row_index, threshold_index],
                output[row_index, threshold_index - 1],
            )
    return output


def brackets(survival: np.ndarray) -> np.ndarray:
    output = np.zeros((len(survival), survival.shape[1] + 1), dtype=float)
    output[:, 0] = 1 - survival[:, 0]
    for index in range(1, survival.shape[1]):
        output[:, index] = survival[:, index - 1] - survival[:, index]
    output[:, -1] = survival[:, -1]
    output = np.maximum(output, 0.0)
    return output / np.sum(output, axis=1, keepdims=True)


def load_predictions(path: Path) -> list[dict[str, str]]:
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def assert_close(actual: float, expected: float, label: str) -> None:
    if not math.isclose(actual, expected, rel_tol=0.0, abs_tol=5e-10):
        raise ModelV2ValidationError(
            f"{label} mismatch: actual={actual} expected={expected}"
        )


def reconstruct_predictions(
    rows: list[dict[str, Any]],
    derived_folds: list[dict[str, Any]],
    stored_folds: list[dict[str, Any]],
    predictions: list[dict[str, str]],
    config: dict[str, Any],
) -> list[dict[str, Any]]:
    features = list(config["feature_allowlist"])
    thresholds = [float(value) for value in config["thresholds_f"]]
    expected_keys: list[tuple[int, str, str, str]] = []
    daily: list[dict[str, Any]] = []
    prediction_by_key = {
        (
            int(row["fold_id"]),
            row["station"],
            row["event_local_date"],
            row["decision_time_utc"],
        ): row
        for row in predictions
    }
    if len(prediction_by_key) != len(predictions):
        raise ModelV2ValidationError("duplicate prediction key")
    for derived, stored in zip(derived_folds, stored_folds, strict=True):
        for key in (
            "fold_id",
            "train_dates",
            "calibration_dates",
            "embargo_dates",
            "test_dates",
        ):
            if stored.get(key) != derived[key]:
                raise ModelV2ValidationError(f"stored fold mismatch: {key}")
        train = subset(rows, derived["train_dates"])
        calibration = subset(rows, derived["calibration_dates"])
        test = subset(rows, derived["test_dates"])
        state = reconstruct_preprocessor(train, features)
        if stored.get("preprocessor") != state:
            raise ModelV2ValidationError("training-fold preprocessing state mismatch")
        x_calibration = vectorize(calibration, features, state)
        x_test = vectorize(test, features, state)
        y_train = np.asarray([row["targets"] for row in train], dtype=float)
        y_calibration = np.asarray([row["targets"] for row in calibration], dtype=float)
        y_test = np.asarray([row["targets"] for row in test], dtype=float)
        model_state = stored["model_state"]
        beta = np.asarray(model_state["beta"], dtype=float)
        bias = float(model_state["bias"])
        scale = float(model_state["scale_degf"])
        raw_calibration = predict_survival(
            x_calibration, beta, bias, thresholds, scale
        )
        calibration_state = fit_calibration(raw_calibration, y_calibration)
        stored_calibration = stored["calibration_state"]
        calibration_matches = (
            calibration_state["fallback_used"] == stored_calibration["fallback_used"]
            and all(
                len(calibration_state[name][index])
                == len(stored_calibration[name][index])
                and all(
                    math.isclose(left, right, rel_tol=0.0, abs_tol=1e-12)
                    for left, right in zip(
                        calibration_state[name][index],
                        stored_calibration[name][index],
                        strict=True,
                    )
                )
                for name in ("centers", "values")
                for index in range(len(thresholds))
            )
        )
        if not calibration_matches:
            details = [
                {
                    "threshold": int(thresholds[index]),
                    "derived_blocks": len(calibration_state["centers"][index]),
                    "stored_blocks": len(stored_calibration["centers"][index]),
                    "derived_fallback": calibration_state["fallback_used"][index],
                    "stored_fallback": stored_calibration["fallback_used"][index],
                }
                for index in range(len(thresholds))
            ]
            raise ModelV2ValidationError(
                f"calibration state mismatch in fold {derived['fold_id']}: {details}"
            )
        raw_test = predict_survival(x_test, beta, bias, thresholds, scale)
        calibrated = apply_calibration(raw_test, calibration_state)
        bracket_values = brackets(calibrated)
        climatology_vector = np.mean(y_train, axis=0)
        if stored["training_climatology"] != climatology_vector.tolist():
            raise ModelV2ValidationError("training climatology state mismatch")
        climatology = np.tile(climatology_vector, (len(test), 1))
        consensus = np.asarray(
            [
                [
                    float(float(row["consensus_remaining_max_f"]) >= threshold)
                    for threshold in thresholds
                ]
                for row in test
            ]
        )
        for index, source in enumerate(test):
            key = (
                int(derived["fold_id"]),
                source["station"],
                source["event_local_date"],
                source["decision_time_utc"],
            )
            expected_keys.append(key)
            actual = prediction_by_key.get(key)
            if actual is None:
                raise ModelV2ValidationError(f"missing prediction key: {key}")
            for threshold_index, threshold in enumerate(thresholds):
                suffix = int(threshold)
                if int(actual[f"y_ge_{suffix}"]) != int(y_test[index, threshold_index]):
                    raise ModelV2ValidationError("prediction target mismatch")
                for prefix, expected in (
                    ("raw", raw_test[index, threshold_index]),
                    ("calibrated", calibrated[index, threshold_index]),
                    ("climatology", climatology[index, threshold_index]),
                    ("consensus", consensus[index, threshold_index]),
                ):
                    assert_close(
                        float(actual[f"{prefix}_p_ge_{suffix}"]),
                        float(expected),
                        f"{prefix} probability",
                    )
            for column, expected in zip(
                ("prob_lt_65", "prob_65_70", "prob_70_75", "prob_ge_75"),
                bracket_values[index],
                strict=True,
            ):
                assert_close(float(actual[column]), float(expected), column)
            assert_close(
                float(actual["bracket_probability_sum"]),
                1.0,
                "bracket probability sum",
            )
        for event_date in derived["test_dates"]:
            indices = [
                index
                for index, row in enumerate(test)
                if row["event_local_date"] == event_date
            ]
            selected_y = y_test[indices]
            daily.append(
                {
                    "fold_id": derived["fold_id"],
                    "event_local_date": event_date,
                    "decision_count": len(indices),
                    "model_brier": float(np.mean((calibrated[indices] - selected_y) ** 2)),
                    "raw_model_brier": float(np.mean((raw_test[indices] - selected_y) ** 2)),
                    "climatology_brier": float(
                        np.mean((climatology[indices] - selected_y) ** 2)
                    ),
                    "consensus_brier": float(
                        np.mean((consensus[indices] - selected_y) ** 2)
                    ),
                }
            )
    if set(prediction_by_key) != set(expected_keys):
        raise ModelV2ValidationError("prediction key set differs from walk-forward tests")
    return daily


def validate(config: dict[str, Any], output_directory: Path) -> dict[str, Any]:
    view_path, manifest, stored_folds, stored_metrics = verify_artifacts(
        config, output_directory
    )
    rows = load_view(view_path, config)
    dates = sorted({row["event_local_date"] for row in rows})
    derived_folds = derive_folds(dates, config)
    predictions_path = output_directory / config["outputs"]["predictions"]
    predictions = load_predictions(predictions_path)
    daily = reconstruct_predictions(
        rows, derived_folds, stored_folds, predictions, config
    )
    stored_daily = stored_metrics.get("daily", [])
    if len(stored_daily) != len(daily):
        raise ModelV2ValidationError("daily metric count mismatch")
    metric_names = (
        "model_brier",
        "raw_model_brier",
        "climatology_brier",
        "consensus_brier",
    )
    for actual, expected in zip(stored_daily, daily, strict=True):
        for key in ("fold_id", "event_local_date", "decision_count"):
            if actual[key] != expected[key]:
                raise ModelV2ValidationError(f"daily metric key mismatch: {key}")
        for metric in metric_names:
            assert_close(float(actual[metric]), float(expected[metric]), metric)
    differences = [
        value["model_brier"] - value["climatology_brier"] for value in daily
    ]
    evaluation = config["evaluation"]
    rng = np.random.default_rng(int(evaluation["bootstrap_seed"]))
    values = np.asarray(differences)
    indices = rng.integers(
        0,
        len(values),
        size=(int(evaluation["bootstrap_resamples"]), len(values)),
    )
    confidence_interval = np.quantile(np.mean(values[indices], axis=1), [0.025, 0.975])
    stored_ci = stored_metrics["date_block_bootstrap_95pct_ci"]
    assert_close(float(stored_ci[0]), float(confidence_interval[0]), "bootstrap CI low")
    assert_close(float(stored_ci[1]), float(confidence_interval[1]), "bootstrap CI high")
    expected_verdict = (
        "GO_FOR_BOUNDED_KLAX_MODEL_RESEARCH"
        if confidence_interval[1] < 0
        else "NO_GO_MODEL_DOES_NOT_CLEAR_CLIMATOLOGY_UNCERTAINTY_GATE"
    )
    if manifest.get("verdict") != expected_verdict:
        raise ModelV2ValidationError("model verdict does not follow configured gate")
    return {
        "schema_version": 1,
        "validation_id": "intraday_probability_model_v2_pilot_validation_v1",
        "verdict": "PASS",
        "model_verdict": expected_verdict,
        "training_view_sha256": file_sha256(view_path),
        "predictions_sha256": file_sha256(predictions_path),
        "fold_count": len(derived_folds),
        "held_out_date_count": len(daily),
        "held_out_decision_count": len(predictions),
        "reconstructed_probability_count": len(predictions)
        * len(config["thresholds_f"]),
        "date_block_bootstrap_95pct_ci": confidence_interval.tolist(),
        "checks": [
            "exact accepted training-view and model artifact identities",
            "date-grouped expanding fold and two-date embargo reconstruction",
            "training-only median, mean, standard deviation, and missing indicators",
            "raw shared-location monotone survival reconstruction",
            "calibration-only isotonic state and monotone projection reconstruction",
            "training-only climatology and deterministic consensus baselines",
            "exact held-out prediction key set, targets, probabilities, and brackets",
            "held-out-date Brier metrics and date-block bootstrap verdict",
        ],
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output-directory", type=Path)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        config = json.loads(args.config.read_text(encoding="utf-8"))
        output_directory = args.output_directory or resolve_path(
            config["outputs"]["directory"]
        )
        report = validate(config, output_directory)
        args.report.parent.mkdir(parents=True, exist_ok=True)
        temporary = args.report.with_name(args.report.name + ".tmp")
        temporary.write_bytes(canonical_json_bytes(report))
        os.replace(temporary, args.report)
    except (
        OSError,
        KeyError,
        ValueError,
        json.JSONDecodeError,
        ModelV2ValidationError,
    ) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(
        f"PASS: independently reconstructed {report['reconstructed_probability_count']} "
        f"probabilities over {report['held_out_date_count']} held-out dates"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
