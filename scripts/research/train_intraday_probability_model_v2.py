"""Train the first date-grouped KLAX V2 weather probability baseline."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np


ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.research.train_intraday_probability_model_v1 import (  # noqa: E402
    IsotonicSurvivalCalibrator,
    predict_survival,
    survival_to_brackets,
)


DEFAULT_CONFIG = ROOT / "configs/intraday_probability_model_v2_pilot.json"


class ModelV2Error(RuntimeError):
    """Raised when identity, split, leakage, or fitting invariants fail."""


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
        raise ModelV2Error(f"timestamp lacks timezone: {value}")
    return parsed.astimezone(timezone.utc)


def verify_inputs(config: dict[str, Any]) -> tuple[Path, dict[str, Any]]:
    contract = config["training_view"]
    view_path = resolve_path(str(contract["path"]))
    manifest_path = resolve_path(str(contract["manifest_path"]))
    validation_path = resolve_path(str(contract["validation_path"]))
    shared_path = resolve_path(str(config["shared_model_implementation"]["path"]))
    for name, path in (
        ("training view", view_path),
        ("training view manifest", manifest_path),
        ("training view validation", validation_path),
        ("shared model implementation", shared_path),
    ):
        if not path.is_file():
            raise ModelV2Error(f"{name} is missing")
    if view_path.stat().st_size != int(contract["bytes"]):
        raise ModelV2Error("training view size mismatch")
    if file_sha256(view_path) != contract["sha256"]:
        raise ModelV2Error("training view SHA-256 mismatch")
    if file_sha256(manifest_path) != contract["manifest_sha256"]:
        raise ModelV2Error("training view manifest SHA-256 mismatch")
    if file_sha256(validation_path) != contract["validation_sha256"]:
        raise ModelV2Error("training view validation SHA-256 mismatch")
    if file_sha256(shared_path) != config["shared_model_implementation"]["sha256"]:
        raise ModelV2Error("shared model implementation SHA-256 mismatch")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    validation = json.loads(validation_path.read_text(encoding="utf-8"))
    if manifest.get("verdict") != "PASS" or validation.get("verdict") != "PASS":
        raise ModelV2Error("training view is not independently accepted")
    if manifest.get("output", {}).get("sha256") != contract["sha256"]:
        raise ModelV2Error("training view producer identity mismatch")
    if validation.get("training_view_sha256") != contract["sha256"]:
        raise ModelV2Error("training view validator identity mismatch")
    if manifest.get("feature_allowlist") != config["feature_allowlist"]:
        raise ModelV2Error("model feature allowlist differs from training view")
    return view_path, manifest


def parse_number(value: str) -> float | None:
    text = value.strip()
    if text == "":
        return None
    number = float(text)
    if not math.isfinite(number):
        raise ModelV2Error("nonfinite numeric value in training view")
    return number


def load_rows(path: Path, config: dict[str, Any]) -> list[dict[str, Any]]:
    features = list(config["feature_allowlist"])
    thresholds = [int(float(value)) for value in config["thresholds_f"]]
    required = {
        "station",
        "event_local_date",
        "decision_time_utc",
        "label_max_temp_f",
        "label_available_at_utc",
        "label_authoritative_for_kalshi",
        *features,
        *(f"y_ge_{value}" for value in thresholds),
    }
    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = sorted(required - set(reader.fieldnames or []))
        if missing:
            raise ModelV2Error(f"training view columns missing: {missing}")
        for line_number, raw in enumerate(reader, start=2):
            if raw["station"] != config["station"]:
                raise ModelV2Error(f"station substitution at line {line_number}")
            key = (raw["station"], raw["event_local_date"], raw["decision_time_utc"])
            if key in seen:
                raise ModelV2Error(f"duplicate decision key at line {line_number}")
            seen.add(key)
            row: dict[str, Any] = {
                "station": raw["station"],
                "event_local_date": raw["event_local_date"],
                "decision_time_utc": raw["decision_time_utc"],
                "label_available_at_utc": raw["label_available_at_utc"],
                "label_authoritative_for_kalshi": raw[
                    "label_authoritative_for_kalshi"
                ],
                "label_max_temp_f": float(raw["label_max_temp_f"]),
            }
            for feature in features:
                row[feature] = parse_number(raw[feature])
            row["targets"] = [int(raw[f"y_ge_{value}"]) for value in thresholds]
            if any(value not in (0, 1) for value in row["targets"]):
                raise ModelV2Error(f"invalid target at line {line_number}")
            if row["targets"] != sorted(row["targets"], reverse=True):
                raise ModelV2Error(f"nonmonotone targets at line {line_number}")
            if raw["label_authoritative_for_kalshi"] != "false":
                raise ModelV2Error("pilot label unexpectedly claims Kalshi authority")
            rows.append(row)
    if not rows:
        raise ModelV2Error("training view has no rows")
    if rows != sorted(
        rows,
        key=lambda row: (
            row["station"],
            row["event_local_date"],
            row["decision_time_utc"],
        ),
    ):
        raise ModelV2Error("training view key order is not deterministic")
    return rows


def check_leakage(config: dict[str, Any]) -> None:
    features = config["feature_allowlist"]
    if len(features) != len(set(features)):
        raise ModelV2Error("duplicate feature in allowlist")
    for feature in features:
        lower = feature.lower()
        for pattern in config["forbidden_feature_patterns"]:
            if pattern.lower() in lower:
                raise ModelV2Error(f"forbidden feature pattern in {feature}")
    guardrails = config["scope_guardrails"]
    if not all(
        guardrails[key]
        for key in ("weather_only", "no_market_data", "no_pnl_or_strategy")
    ):
        raise ModelV2Error("weather-only scope guardrails must remain enabled")


def build_folds(dates: list[str], config: dict[str, Any]) -> list[dict[str, Any]]:
    policy = config["walk_forward"]
    initial = int(policy["initial_train_dates"])
    calibration = int(policy["calibration_dates"])
    embargo = int(policy["label_embargo_dates"])
    test_size = int(policy["test_dates_per_fold"])
    fold_count = int(policy["fold_count"])
    folds: list[dict[str, Any]] = []
    used_test: set[str] = set()
    for index in range(fold_count):
        train_end = initial + index * test_size
        cal_start = train_end
        cal_end = cal_start + calibration
        test_start = cal_end + embargo
        test_end = test_start + test_size
        if test_end > len(dates):
            raise ModelV2Error("walk-forward policy exceeds available dates")
        train_dates = dates[:train_end]
        cal_dates = dates[cal_start:cal_end]
        embargo_dates = dates[cal_end:test_start]
        test_dates = dates[test_start:test_end]
        sets = [set(train_dates), set(cal_dates), set(embargo_dates), set(test_dates)]
        if any(sets[i] & sets[j] for i in range(4) for j in range(i + 1, 4)):
            raise ModelV2Error("walk-forward fold partitions overlap")
        if used_test & set(test_dates):
            raise ModelV2Error("a test date is reused")
        used_test.update(test_dates)
        folds.append(
            {
                "fold_id": index + 1,
                "train_dates": train_dates,
                "calibration_dates": cal_dates,
                "embargo_dates": embargo_dates,
                "test_dates": test_dates,
            }
        )
    return folds


def enforce_label_availability(
    rows: list[dict[str, Any]], folds: list[dict[str, Any]]
) -> None:
    availability: dict[str, set[str]] = {}
    decisions: dict[str, list[datetime]] = {}
    for row in rows:
        date = row["event_local_date"]
        availability.setdefault(date, set()).add(row["label_available_at_utc"])
        decisions.setdefault(date, []).append(parse_utc(row["decision_time_utc"]))
    for date, values in availability.items():
        if len(values) != 1 or "" in values:
            raise ModelV2Error(f"label availability inconsistent for {date}")
    for fold in folds:
        test_start = min(
            value for date in fold["test_dates"] for value in decisions[date]
        )
        for date in [*fold["train_dates"], *fold["calibration_dates"]]:
            if parse_utc(next(iter(availability[date]))) > test_start:
                raise ModelV2Error(
                    f"fold {fold['fold_id']} uses unavailable label for {date}"
                )


class Preprocessor:
    def __init__(
        self,
        features: list[str],
        median: dict[str, float],
        mean: dict[str, float],
        std: dict[str, float],
    ) -> None:
        self.features = features
        self.median = median
        self.mean = mean
        self.std = std

    @classmethod
    def fit(cls, rows: list[dict[str, Any]], features: list[str]) -> "Preprocessor":
        median: dict[str, float] = {}
        mean: dict[str, float] = {}
        std: dict[str, float] = {}
        for feature in features:
            values = np.array(
                [row[feature] for row in rows if row[feature] is not None],
                dtype=float,
            )
            if len(values) == 0:
                median[feature] = 0.0
                mean[feature] = 0.0
                std[feature] = 1.0
                continue
            median[feature] = float(np.median(values))
            mean[feature] = float(np.mean(values))
            scale = float(np.std(values))
            std[feature] = scale if scale > 0 else 1.0
        return cls(features=features, median=median, mean=mean, std=std)

    def transform(self, rows: list[dict[str, Any]]) -> np.ndarray:
        matrix = np.zeros((len(rows), len(self.features) * 2), dtype=float)
        for row_index, row in enumerate(rows):
            for feature_index, feature in enumerate(self.features):
                missing = row[feature] is None
                value = self.median[feature] if missing else float(row[feature])
                matrix[row_index, feature_index] = (
                    value - self.mean[feature]
                ) / self.std[feature]
                matrix[row_index, len(self.features) + feature_index] = float(missing)
        return matrix

    def state(self) -> dict[str, Any]:
        return {
            "features": self.features,
            "output_features": [
                *self.features,
                *(f"{feature}__missing" for feature in self.features),
            ],
            "median": self.median,
            "mean": self.mean,
            "std": self.std,
        }


def rows_for_dates(
    rows: list[dict[str, Any]], dates: list[str]
) -> list[dict[str, Any]]:
    accepted = set(dates)
    return [row for row in rows if row["event_local_date"] in accepted]


def binary_brier(y: np.ndarray, probabilities: np.ndarray) -> float:
    return float(np.mean((probabilities - y) ** 2))


def binary_log_loss(y: np.ndarray, probabilities: np.ndarray) -> float:
    clipped = np.clip(probabilities, 1e-9, 1 - 1e-9)
    return float(np.mean(-(y * np.log(clipped) + (1 - y) * np.log(1 - clipped))))


def fit_monotone_logistic_v2(
    x: np.ndarray,
    y: np.ndarray,
    thresholds: list[float],
    scale: float,
    l2: float,
    steps: int,
    learning_rate: float,
    initial_bias: float,
) -> tuple[np.ndarray, float]:
    """Fit the convex shared-location likelihood from a realistic fixed bias."""
    beta = np.zeros(x.shape[1], dtype=float)
    bias = float(initial_bias)
    threshold_array = np.asarray(thresholds, dtype=float)
    denominator = x.shape[0] * len(thresholds)
    for _ in range(steps):
        location = x @ beta + bias
        logits = np.clip(
            (location[:, None] - threshold_array[None, :]) / scale,
            -40.0,
            40.0,
        )
        survival = 1.0 / (1.0 + np.exp(-logits))
        location_gradient = np.sum((survival - y) / scale, axis=1)
        beta_gradient = (x.T @ location_gradient) / denominator + l2 * beta
        bias_gradient = float(np.sum(location_gradient) / denominator)
        beta -= learning_rate * beta_gradient
        bias -= learning_rate * bias_gradient
    return beta, bias


def prediction_fields(thresholds: list[float]) -> list[str]:
    suffixes = [str(int(value)) for value in thresholds]
    return [
        "fold_id",
        "station",
        "event_local_date",
        "decision_time_utc",
        *(f"y_ge_{value}" for value in suffixes),
        *(f"raw_p_ge_{value}" for value in suffixes),
        *(f"calibrated_p_ge_{value}" for value in suffixes),
        *(f"climatology_p_ge_{value}" for value in suffixes),
        *(f"consensus_p_ge_{value}" for value in suffixes),
        "prob_lt_65",
        "prob_65_70",
        "prob_70_75",
        "prob_ge_75",
        "bracket_probability_sum",
    ]


def write_predictions(
    path: Path, fields: list[str], rows: list[dict[str, Any]]
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=fields, lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)
    os.replace(temporary, path)


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(canonical_json_bytes(value))
    os.replace(temporary, path)


def bootstrap_mean_ci(
    values: list[float], resamples: int, seed: int
) -> tuple[float, float]:
    rng = np.random.default_rng(seed)
    array = np.asarray(values, dtype=float)
    indices = rng.integers(0, len(array), size=(resamples, len(array)))
    means = np.mean(array[indices], axis=1)
    low, high = np.quantile(means, [0.025, 0.975])
    return float(low), float(high)


def run(config: dict[str, Any], output_directory: Path) -> dict[str, Any]:
    check_leakage(config)
    view_path, view_manifest = verify_inputs(config)
    rows = load_rows(view_path, config)
    dates = sorted({row["event_local_date"] for row in rows})
    folds = build_folds(dates, config)
    enforce_label_availability(rows, folds)
    features = list(config["feature_allowlist"])
    thresholds = [float(value) for value in config["thresholds_f"]]
    prediction_rows: list[dict[str, Any]] = []
    fold_manifests: list[dict[str, Any]] = []
    daily_metrics: list[dict[str, Any]] = []

    for fold in folds:
        train = rows_for_dates(rows, fold["train_dates"])
        calibration = rows_for_dates(rows, fold["calibration_dates"])
        test = rows_for_dates(rows, fold["test_dates"])
        preprocessor = Preprocessor.fit(train, features)
        x_train = preprocessor.transform(train)
        x_cal = preprocessor.transform(calibration)
        x_test = preprocessor.transform(test)
        y_train = np.asarray([row["targets"] for row in train], dtype=float)
        y_cal = np.asarray([row["targets"] for row in calibration], dtype=float)
        y_test = np.asarray([row["targets"] for row in test], dtype=float)
        model = config["model"]
        beta, bias = fit_monotone_logistic_v2(
            x_train,
            y_train,
            thresholds,
            float(model["scale_degf"]),
            float(model["regularization_l2"]),
            int(model["grad_steps"]),
            float(model["learning_rate"]),
            float(model["initial_bias_degf"]),
        )
        stored_beta = np.asarray([round(float(value), 10) for value in beta], dtype=float)
        stored_bias = round(float(bias), 10)
        raw_cal = predict_survival(
            x_cal, stored_beta, stored_bias, thresholds, float(model["scale_degf"])
        )
        calibrator = IsotonicSurvivalCalibrator(fallback_is_identity=True)
        calibrator.fit(raw_cal, y_cal, thresholds)
        raw_test = predict_survival(
            x_test, stored_beta, stored_bias, thresholds, float(model["scale_degf"])
        )
        calibrated = calibrator.transform(raw_test)
        brackets = survival_to_brackets(calibrated, thresholds)
        climatology_vector = np.mean(y_train, axis=0)
        climatology = np.tile(climatology_vector, (len(test), 1))
        consensus = np.asarray(
            [
                [
                    float(float(row["consensus_remaining_max_f"]) >= threshold)
                    for threshold in thresholds
                ]
                for row in test
            ],
            dtype=float,
        )

        for index, row in enumerate(test):
            output: dict[str, Any] = {
                "fold_id": fold["fold_id"],
                "station": row["station"],
                "event_local_date": row["event_local_date"],
                "decision_time_utc": row["decision_time_utc"],
            }
            for threshold_index, threshold in enumerate(thresholds):
                suffix = int(threshold)
                output[f"y_ge_{suffix}"] = int(y_test[index, threshold_index])
                output[f"raw_p_ge_{suffix}"] = f"{raw_test[index, threshold_index]:.10f}"
                output[f"calibrated_p_ge_{suffix}"] = (
                    f"{calibrated[index, threshold_index]:.10f}"
                )
                output[f"climatology_p_ge_{suffix}"] = (
                    f"{climatology[index, threshold_index]:.10f}"
                )
                output[f"consensus_p_ge_{suffix}"] = (
                    f"{consensus[index, threshold_index]:.10f}"
                )
            output["prob_lt_65"] = f"{brackets[index, 0]:.10f}"
            output["prob_65_70"] = f"{brackets[index, 1]:.10f}"
            output["prob_70_75"] = f"{brackets[index, 2]:.10f}"
            output["prob_ge_75"] = f"{brackets[index, 3]:.10f}"
            output["bracket_probability_sum"] = f"{sum(brackets[index]):.10f}"
            prediction_rows.append(output)

        for event_date in fold["test_dates"]:
            indices = [
                index
                for index, row in enumerate(test)
                if row["event_local_date"] == event_date
            ]
            selected_y = y_test[indices]
            selected_model = calibrated[indices]
            selected_raw = raw_test[indices]
            selected_climatology = climatology[indices]
            selected_consensus = consensus[indices]
            daily_metrics.append(
                {
                    "fold_id": fold["fold_id"],
                    "event_local_date": event_date,
                    "decision_count": len(indices),
                    "model_brier": binary_brier(selected_y, selected_model),
                    "raw_model_brier": binary_brier(selected_y, selected_raw),
                    "climatology_brier": binary_brier(
                        selected_y, selected_climatology
                    ),
                    "consensus_brier": binary_brier(selected_y, selected_consensus),
                    "model_log_loss": binary_log_loss(selected_y, selected_model),
                    "climatology_log_loss": binary_log_loss(
                        selected_y, selected_climatology
                    ),
                }
            )

        fold_manifests.append(
            {
                **fold,
                "train_rows": len(train),
                "calibration_rows": len(calibration),
                "test_rows": len(test),
                "preprocessing_fit": "training_fold_only",
                "model_fit": "training_fold_only",
                "calibration_fit": "calibration_fold_only",
                "preprocessor": preprocessor.state(),
                "model_state": {
                    "beta": stored_beta.tolist(),
                    "bias": stored_bias,
                    "scale_degf": float(model["scale_degf"]),
                },
                "calibration_state": {
                    "centers": calibrator.centers,
                    "values": calibrator.values,
                    "fallback_used": calibrator.fallback_used,
                },
                "training_climatology": climatology_vector.tolist(),
            }
        )

    differences = [
        value["model_brier"] - value["climatology_brier"]
        for value in daily_metrics
    ]
    evaluation = config["evaluation"]
    confidence_interval = bootstrap_mean_ci(
        differences,
        int(evaluation["bootstrap_resamples"]),
        int(evaluation["bootstrap_seed"]),
    )
    metrics = {
        "held_out_date_count": len(daily_metrics),
        "held_out_decision_count": len(prediction_rows),
        "model_brier": float(np.average(
            [value["model_brier"] for value in daily_metrics],
            weights=[value["decision_count"] for value in daily_metrics],
        )),
        "raw_model_brier": float(np.average(
            [value["raw_model_brier"] for value in daily_metrics],
            weights=[value["decision_count"] for value in daily_metrics],
        )),
        "climatology_brier": float(np.average(
            [value["climatology_brier"] for value in daily_metrics],
            weights=[value["decision_count"] for value in daily_metrics],
        )),
        "consensus_brier": float(np.average(
            [value["consensus_brier"] for value in daily_metrics],
            weights=[value["decision_count"] for value in daily_metrics],
        )),
        "mean_date_model_minus_climatology_brier": float(np.mean(differences)),
        "date_block_bootstrap_95pct_ci": list(confidence_interval),
        "daily": daily_metrics,
    }
    verdict = (
        "GO_FOR_BOUNDED_KLAX_MODEL_RESEARCH"
        if confidence_interval[1] < 0
        else "NO_GO_MODEL_DOES_NOT_CLEAR_CLIMATOLOGY_UNCERTAINTY_GATE"
    )

    output_directory.mkdir(parents=True, exist_ok=True)
    names = config["outputs"]
    prediction_path = output_directory / names["predictions"]
    folds_path = output_directory / names["folds"]
    metrics_path = output_directory / names["metrics"]
    manifest_path = output_directory / names["manifest"]
    write_predictions(prediction_path, prediction_fields(thresholds), prediction_rows)
    atomic_json(folds_path, fold_manifests)
    atomic_json(metrics_path, metrics)
    manifest = {
        "schema_version": 1,
        "model_id": config["model_id"],
        "verdict": verdict,
        "claim_scope": "single_station_ten_month_weather_only_research_pilot",
        "config_canonical_sha256": hashlib.sha256(
            canonical_json_bytes(config)
        ).hexdigest(),
        "program_sha256": file_sha256(Path(__file__)),
        "shared_model_implementation_sha256": config[
            "shared_model_implementation"
        ]["sha256"],
        "training_view": {
            "sha256": file_sha256(view_path),
            "rows": view_manifest["output"]["rows"],
            "manifest_sha256": config["training_view"]["manifest_sha256"],
            "validation_sha256": config["training_view"]["validation_sha256"],
        },
        "fold_count": len(folds),
        "held_out_date_count": len(daily_metrics),
        "held_out_decision_count": len(prediction_rows),
        "thresholds_f": thresholds,
        "feature_allowlist": features,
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
        "primary_metrics": {
            key: metrics[key]
            for key in (
                "model_brier",
                "raw_model_brier",
                "climatology_brier",
                "consensus_brier",
                "mean_date_model_minus_climatology_brier",
                "date_block_bootstrap_95pct_ci",
            )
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
    except (OSError, KeyError, ValueError, json.JSONDecodeError, ModelV2Error) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(
        f"{manifest['verdict']}: {manifest['held_out_date_count']} held-out dates; "
        f"model Brier {manifest['primary_metrics']['model_brier']:.6f}; "
        f"climatology {manifest['primary_metrics']['climatology_brier']:.6f}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
