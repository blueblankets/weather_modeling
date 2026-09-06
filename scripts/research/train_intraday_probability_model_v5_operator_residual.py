"""Run the frozen eight-station V5 operator-residual weather experiment."""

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
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs/intraday_probability_model_v5_operator_residual.json"


class OperatorResidualV5Error(RuntimeError):
    """Raised when an input, causal, fold, or model invariant fails."""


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
        raise OperatorResidualV5Error("decision timestamp lacks timezone")
    return result


def number(raw: dict[str, str], name: str) -> float:
    text = raw.get(name, "").strip()
    if not text:
        return float("nan")
    try:
        value = float(text)
    except ValueError as exc:
        raise OperatorResidualV5Error(f"invalid numeric feature {name}") from exc
    return value if math.isfinite(value) else float("nan")


def thresholds(config: dict[str, Any]) -> np.ndarray:
    rule = config["threshold_grid"]
    result = np.arange(
        float(rule["start_f"]),
        float(rule["end_f"]) + float(rule["step_f"]) / 2.0,
        float(rule["step_f"]),
    )
    if float(rule["step_f"]) != 1.0 or result[-1] != float(rule["end_f"]):
        raise OperatorResidualV5Error("V5 requires an inclusive one-degree grid")
    return result


def scales(config: dict[str, Any]) -> np.ndarray:
    rule = config["uncertainty"]
    return np.arange(
        float(rule["minimum_degf"]),
        float(rule["maximum_degf"]) + float(rule["step_degf"]) / 2.0,
        float(rule["step_degf"]),
    )


def logistic(location: np.ndarray, grid: np.ndarray, scale: float) -> np.ndarray:
    logits = np.clip(
        (location[:, None] - grid[None, :]) / float(scale), -40.0, 40.0
    )
    result = 1.0 / (1.0 + np.exp(-logits))
    if np.any(np.diff(result, axis=1) > 1e-12):
        raise OperatorResidualV5Error("survival probabilities are not monotone")
    return result


def target_survival(labels: np.ndarray, grid: np.ndarray) -> np.ndarray:
    return (labels[:, None] >= grid[None, :]).astype(float)


def crps_rows(targets: np.ndarray, probabilities: np.ndarray) -> np.ndarray:
    return np.sum((probabilities - targets) ** 2, axis=1)


def equal_date_mean(values: np.ndarray, dates: list[str]) -> float:
    grouped: dict[str, list[float]] = defaultdict(list)
    for date, value in zip(dates, values, strict=True):
        grouped[date].append(float(value))
    return float(np.mean([np.mean(grouped[date]) for date in sorted(grouped)]))


def date_weights(dates: list[str]) -> np.ndarray:
    counts = Counter(dates)
    return np.asarray([1.0 / counts[date] for date in dates], dtype=float)


def feature_values(raw: dict[str, str], timezone_name: str) -> list[float]:
    consensus = number(raw, "consensus_remaining_max_f")
    maximum = number(raw, "max_temp_so_far_f")
    if not math.isfinite(consensus) or not math.isfinite(maximum):
        raise OperatorResidualV5Error("operator base input is missing")
    base = max(consensus, maximum)
    current = number(raw, "current_temp_f")
    dewpoint = number(raw, "hrrr_supp_dewpoint_f")
    u_wind = number(raw, "hrrr_supp_u_wind_ms")
    v_wind = number(raw, "hrrr_supp_v_wind_ms")
    local = parse_utc(raw["decision_time_utc"]).astimezone(ZoneInfo(timezone_name))
    hour = local.hour + local.minute / 60.0
    angle = 2.0 * math.pi * hour / 24.0

    def minus_base(name: str) -> float:
        value = number(raw, name)
        return value - base if math.isfinite(value) else float("nan")

    return [
        minus_base("hrrr_remaining_max_f"),
        minus_base("gfs_remaining_max_f"),
        minus_base("gefs_mean_max_f"),
        number(raw, "gefs_std_max_f"),
        number(raw, "current_minus_max_f"),
        number(raw, "mins_since_max_temp"),
        number(raw, "near_max_count_1f"),
        number(raw, "near_max_duration_mins"),
        number(raw, "temp_slope_30m"),
        number(raw, "temp_slope_60m"),
        current - dewpoint
        if math.isfinite(current) and math.isfinite(dewpoint)
        else float("nan"),
        math.hypot(u_wind, v_wind)
        if math.isfinite(u_wind) and math.isfinite(v_wind)
        else float("nan"),
        number(raw, "hrrr_supp_cloud_pct"),
        number(raw, "model_disagreement_std_f"),
        number(raw, "solar_elevation_deg"),
        math.sin(angle),
        math.cos(angle),
        number(raw, "is_missing_hrrr"),
        number(raw, "is_missing_hrrr_supp"),
        number(raw, "is_missing_gfs"),
        number(raw, "is_missing_gefs"),
    ]


def load_station_rows(
    config: dict[str, Any], station: str
) -> list[dict[str, Any]]:
    contract = config["stations"][station]
    path = resolve(contract["path"])
    if path.stat().st_size != int(contract["bytes"]) or digest(path) != contract["sha256"]:
        raise OperatorResidualV5Error(f"{station} training-view identity mismatch")
    for name in ("manifest", "validation"):
        evidence = resolve(contract[f"{name}_path"])
        if digest(evidence) != contract[f"{name}_sha256"]:
            raise OperatorResidualV5Error(f"{station} {name} identity mismatch")
        if json.loads(evidence.read_text(encoding="utf-8")).get("verdict") != "PASS":
            raise OperatorResidualV5Error(f"{station} {name} is not PASS")
    rows: list[dict[str, Any]] = []
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        for line_number, raw in enumerate(csv.DictReader(handle), start=2):
            if raw.get("station") != station:
                raise OperatorResidualV5Error(
                    f"{station} substitution at line {line_number}"
                )
            label = number(raw, "label_max_temp_f")
            consensus = number(raw, "consensus_remaining_max_f")
            maximum = number(raw, "max_temp_so_far_f")
            if not all(math.isfinite(value) for value in (label, consensus, maximum)):
                raise OperatorResidualV5Error(f"{station} nonfinite core row {line_number}")
            if raw.get("label_authoritative_for_kalshi", "").lower() != "false":
                raise OperatorResidualV5Error("weather proxy authority changed")
            if parse_utc(raw["label_available_at_utc"]) <= parse_utc(
                raw["decision_time_utc"]
            ):
                raise OperatorResidualV5Error("label was available by decision time")
            rows.append(
                {
                    "station": station,
                    "date": raw["event_local_date"],
                    "time": raw["decision_time_utc"],
                    "label_available": raw["label_available_at_utc"],
                    "label": label,
                    "consensus": consensus,
                    "maximum": maximum,
                    "base": max(consensus, maximum),
                    "features": feature_values(raw, contract["timezone"]),
                }
            )
    keys = [(row["date"], row["time"]) for row in rows]
    if not rows or keys != sorted(keys) or len(keys) != len(set(keys)):
        raise OperatorResidualV5Error(
            f"{station} rows are empty, duplicate, or unsorted"
        )
    return rows


def build_folds(
    dates: list[str], config: dict[str, Any], fold_count: int
) -> list[dict[str, Any]]:
    rule = config["walk_forward"]
    initial = int(rule["initial_train_dates"])
    calibration = int(rule["calibration_dates"])
    embargo = int(rule["label_embargo_dates"])
    test = int(rule["test_dates_per_fold"])
    result = []
    for index in range(fold_count):
        train_end = initial + index * test
        calibration_end = train_end + calibration
        test_start = calibration_end + embargo
        test_end = test_start + test
        if test_end > len(dates):
            raise OperatorResidualV5Error("fold policy exceeds represented dates")
        result.append(
            {
                "fold_id": index + 1,
                "train_dates": dates[:train_end],
                "calibration_dates": dates[train_end:calibration_end],
                "embargo_dates": dates[calibration_end:test_start],
                "test_dates": dates[test_start:test_end],
            }
        )
    return result


def select(rows: list[dict[str, Any]], dates: list[str]) -> list[dict[str, Any]]:
    wanted = set(dates)
    return [row for row in rows if row["date"] in wanted]


def preprocessing(matrix: np.ndarray, weights: np.ndarray) -> dict[str, np.ndarray]:
    medians = np.zeros(matrix.shape[1])
    for index in range(matrix.shape[1]):
        present = matrix[:, index][np.isfinite(matrix[:, index])]
        medians[index] = float(np.median(present)) if len(present) else 0.0
    filled = np.where(np.isfinite(matrix), matrix, medians[None, :])
    means = np.average(filled, axis=0, weights=weights)
    variances = np.average((filled - means) ** 2, axis=0, weights=weights)
    standard_deviations = np.sqrt(variances)
    standard_deviations[standard_deviations < 1e-12] = 1.0
    return {"medians": medians, "means": means, "scales": standard_deviations}


def transform(matrix: np.ndarray, prep: dict[str, np.ndarray]) -> np.ndarray:
    filled = np.where(np.isfinite(matrix), matrix, prep["medians"][None, :])
    return (filled - prep["means"][None, :]) / prep["scales"][None, :]


def fit_ridge(
    matrix: np.ndarray,
    target: np.ndarray,
    dates: list[str],
    alpha: float,
) -> dict[str, Any]:
    weights = date_weights(dates)
    prep = preprocessing(matrix, weights)
    transformed = transform(matrix, prep)
    target_mean = float(np.average(target, weights=weights))
    centered = target - target_mean
    weighted_x = transformed * weights[:, None]
    gram = transformed.T @ weighted_x + float(alpha) * np.eye(matrix.shape[1])
    rhs = transformed.T @ (weights * centered)
    coefficients = np.linalg.solve(gram, rhs)
    return {
        "alpha": float(alpha),
        "medians": prep["medians"],
        "means": prep["means"],
        "scales": prep["scales"],
        "intercept": target_mean,
        "coefficients": coefficients,
    }


def predict_ridge(matrix: np.ndarray, model: dict[str, Any]) -> np.ndarray:
    prep = {
        "medians": np.asarray(model["medians"]),
        "means": np.asarray(model["means"]),
        "scales": np.asarray(model["scales"]),
    }
    return float(model["intercept"]) + transform(matrix, prep) @ np.asarray(
        model["coefficients"]
    )


def arrays(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "features": np.asarray([row["features"] for row in rows], dtype=float),
        "labels": np.asarray([row["label"] for row in rows], dtype=float),
        "base": np.asarray([row["base"] for row in rows], dtype=float),
        "maximum": np.asarray([row["maximum"] for row in rows], dtype=float),
        "dates": [row["date"] for row in rows],
    }


def candidate_location(
    values: dict[str, Any], correction: np.ndarray
) -> np.ndarray:
    clipped = np.clip(correction, -8.0, 8.0)
    result = np.maximum(values["maximum"], values["base"] + clipped)
    if np.any(result + 1e-12 < values["maximum"]):
        raise OperatorResidualV5Error("absorbing maximum floor failed")
    return result


def choose_baseline_scale(
    calibration: dict[str, Any], grid: np.ndarray, scale_grid: np.ndarray
) -> tuple[float, float]:
    target = target_survival(calibration["labels"], grid)
    scores = []
    for scale in scale_grid:
        score = equal_date_mean(
            crps_rows(target, logistic(calibration["base"], grid, float(scale))),
            calibration["dates"],
        )
        scores.append(score)
    index = min(range(len(scale_grid)), key=lambda item: (scores[item], scale_grid[item]))
    return float(scale_grid[index]), float(scores[index])


def choose_candidate(
    training: dict[str, Any],
    calibration: dict[str, Any],
    grid: np.ndarray,
    scale_grid: np.ndarray,
    alphas: list[float],
) -> tuple[dict[str, Any], float, float]:
    target = target_survival(calibration["labels"], grid)
    candidates: list[tuple[float, float, float, dict[str, Any]]] = []
    training_residual = training["labels"] - training["base"]
    for alpha in alphas:
        model = fit_ridge(
            training["features"], training_residual, training["dates"], alpha
        )
        correction = predict_ridge(calibration["features"], model)
        location = candidate_location(calibration, correction)
        for scale in scale_grid:
            score = equal_date_mean(
                crps_rows(target, logistic(location, grid, float(scale))),
                calibration["dates"],
            )
            candidates.append((score, -float(alpha), float(scale), model))
    score, negative_alpha, scale, model = min(candidates, key=lambda item: item[:3])
    if float(model["alpha"]) != -negative_alpha:
        raise OperatorResidualV5Error("alpha selection inconsistency")
    return model, scale, float(score)


def bootstrap(values: list[float], seed: int, count: int) -> list[float]:
    array = np.asarray(values, dtype=float)
    rng = np.random.default_rng(seed)
    indices = rng.integers(0, len(array), size=(count, len(array)))
    return [
        float(value)
        for value in np.quantile(np.mean(array[indices], axis=1), [0.025, 0.975])
    ]


def encode(values: np.ndarray) -> str:
    return "|".join(f"{float(value):.10f}" for value in values)


def json_model(model: dict[str, Any]) -> dict[str, Any]:
    return {
        "alpha": float(model["alpha"]),
        "medians": [float(value) for value in model["medians"]],
        "means": [float(value) for value in model["means"]],
        "scales": [float(value) for value in model["scales"]],
        "intercept": float(model["intercept"]),
        "coefficients": [float(value) for value in model["coefficients"]],
    }


def write_predictions(path: Path, rows: list[dict[str, Any]]) -> None:
    fields = [
        "station",
        "fold_id",
        "event_local_date",
        "decision_time_utc",
        "label_max_temp_f",
        "max_temp_so_far_f",
        "consensus_remaining_max_f",
        "operator_base_location_f",
        "v5_residual_correction_f",
        "v5_location_f",
        "operator_scale_f",
        "v5_scale_f",
        "target_survival",
        "operator_probabilistic_survival",
        "v5_probabilistic_survival",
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


def run(config: dict[str, Any], config_path: Path) -> dict[str, Any]:
    if config.get("status") != "PREDECLARED_BEFORE_EXECUTION":
        raise OperatorResidualV5Error("V5 config is not the frozen predeclaration")
    index_path = resolve(config["training_view_index"]["path"])
    if digest(index_path) != config["training_view_index"]["sha256"]:
        raise OperatorResidualV5Error("training-view index identity mismatch")
    grid = thresholds(config)
    scale_grid = scales(config)
    feature_names = config["location_residual_model"]["features"]
    if len(feature_names) != 21 or len(feature_names) != len(set(feature_names)):
        raise OperatorResidualV5Error("frozen feature list changed")
    alpha_grid = [float(value) for value in config["location_residual_model"]["ridge_alphas"]]
    prediction_rows: list[dict[str, Any]] = []
    fold_manifests: list[dict[str, Any]] = []
    station_daily: dict[str, list[dict[str, Any]]] = {}
    station_results: dict[str, Any] = {}

    for station in sorted(config["stations"]):
        rows = load_station_rows(config, station)
        represented_dates = sorted({row["date"] for row in rows})
        folds = build_folds(
            represented_dates, config, int(config["stations"][station]["fold_count"])
        )
        daily: list[dict[str, Any]] = []
        station_scores: dict[str, list[float]] = defaultdict(list)
        for fold in folds:
            training_rows = select(rows, fold["train_dates"])
            calibration_rows = select(rows, fold["calibration_dates"])
            test_rows = select(rows, fold["test_dates"])
            if not training_rows or not calibration_rows or not test_rows:
                raise OperatorResidualV5Error(f"{station} empty fold partition")
            first_test = min(parse_utc(row["time"]) for row in test_rows)
            if any(
                parse_utc(row["label_available"]) > first_test
                for row in [*training_rows, *calibration_rows]
            ):
                raise OperatorResidualV5Error("training label unavailable by test start")
            training = arrays(training_rows)
            calibration = arrays(calibration_rows)
            test = arrays(test_rows)
            operator_scale, operator_calibration_crps = choose_baseline_scale(
                calibration, grid, scale_grid
            )
            model, candidate_scale, candidate_calibration_crps = choose_candidate(
                training, calibration, grid, scale_grid, alpha_grid
            )
            correction = np.clip(
                predict_ridge(test["features"], model), -8.0, 8.0
            )
            location = candidate_location(test, correction)
            target = target_survival(test["labels"], grid)
            operator_probability = logistic(test["base"], grid, operator_scale)
            candidate_probability = logistic(location, grid, candidate_scale)
            operator_crps = crps_rows(target, operator_probability)
            candidate_crps = crps_rows(target, candidate_probability)
            difference = candidate_crps - operator_crps
            for index, row in enumerate(test_rows):
                prediction_rows.append(
                    {
                        "station": station,
                        "fold_id": fold["fold_id"],
                        "event_local_date": row["date"],
                        "decision_time_utc": row["time"],
                        "label_max_temp_f": f"{row['label']:.6f}",
                        "max_temp_so_far_f": f"{row['maximum']:.6f}",
                        "consensus_remaining_max_f": f"{row['consensus']:.6f}",
                        "operator_base_location_f": f"{row['base']:.6f}",
                        "v5_residual_correction_f": f"{correction[index]:.10f}",
                        "v5_location_f": f"{location[index]:.10f}",
                        "operator_scale_f": f"{operator_scale:.6f}",
                        "v5_scale_f": f"{candidate_scale:.6f}",
                        "target_survival": encode(target[index]),
                        "operator_probabilistic_survival": encode(
                            operator_probability[index]
                        ),
                        "v5_probabilistic_survival": encode(
                            candidate_probability[index]
                        ),
                    }
                )
                station_scores["operator"].append(float(operator_crps[index]))
                station_scores["v5"].append(float(candidate_crps[index]))
            for date in fold["test_dates"]:
                indices = [
                    index
                    for index, row in enumerate(test_rows)
                    if row["date"] == date
                ]
                daily.append(
                    {
                        "station": station,
                        "fold_id": fold["fold_id"],
                        "event_local_date": date,
                        "decision_count": len(indices),
                        "operator_crps_degf": float(np.mean(operator_crps[indices])),
                        "v5_crps_degf": float(np.mean(candidate_crps[indices])),
                        "v5_minus_operator_crps_degf": float(
                            np.mean(difference[indices])
                        ),
                    }
                )
            fold_manifests.append(
                {
                    "station": station,
                    **fold,
                    "training_rows": len(training_rows),
                    "calibration_rows": len(calibration_rows),
                    "test_rows": len(test_rows),
                    "feature_names": feature_names,
                    "operator_scale_f": operator_scale,
                    "operator_calibration_crps_degf": operator_calibration_crps,
                    "v5_scale_f": candidate_scale,
                    "v5_calibration_crps_degf": candidate_calibration_crps,
                    "ridge_model": json_model(model),
                }
            )
        station_daily[station] = daily
        differences = [row["v5_minus_operator_crps_degf"] for row in daily]
        station_results[station] = {
            "held_out_dates": len(daily),
            "held_out_decisions": len(station_scores["v5"]),
            "decision_weighted_crps_degf": {
                name: float(np.mean(values)) for name, values in station_scores.items()
            },
            "equal_date_v5_minus_operator_crps_degf": float(np.mean(differences)),
            "date_bootstrap_95pct_ci": bootstrap(
                differences,
                int(config["evaluation"]["bootstrap"]["seed"])
                + int(hashlib.sha256(station.encode()).hexdigest()[:8], 16),
                int(config["evaluation"]["bootstrap"]["resamples"]),
            ),
        }

    bootstrap_rule = config["evaluation"]["bootstrap"]
    rng = np.random.default_rng(int(bootstrap_rule["seed"]))
    resamples = int(bootstrap_rule["resamples"])
    station_arrays = [
        np.asarray(
            [row["v5_minus_operator_crps_degf"] for row in station_daily[station]]
        )
        for station in sorted(station_daily)
    ]
    draws = np.empty(resamples)
    for index in range(resamples):
        draws[index] = float(
            np.mean(
                [
                    np.mean(array[rng.integers(0, len(array), size=len(array))])
                    for array in station_arrays
                ]
            )
        )
    pooled_difference = float(np.mean([np.mean(array) for array in station_arrays]))
    pooled_ci = [float(value) for value in np.quantile(draws, [0.025, 0.975])]
    improved_stations = sum(
        result["equal_date_v5_minus_operator_crps_degf"] < 0
        for result in station_results.values()
    )
    no_station_clearly_degraded = all(
        result["date_bootstrap_95pct_ci"][0] <= 0
        for result in station_results.values()
    )
    gate = config["evaluation"]["advance_gate"]
    passes = (
        pooled_ci[1] < 0
        and improved_stations >= int(gate["minimum_station_point_improvements"])
        and no_station_clearly_degraded
    )

    directory = resolve(config["outputs"]["directory"])
    directory.mkdir(parents=True, exist_ok=True)
    prediction_path = directory / config["outputs"]["predictions"]
    folds_path = directory / config["outputs"]["folds"]
    metrics_path = directory / config["outputs"]["metrics"]
    write_predictions(prediction_path, prediction_rows)
    folds_path.write_bytes(canonical(fold_manifests))
    metrics = {
        "schema_version": 1,
        "verdict": (
            "PASS_V5_RETROSPECTIVE_ENGINEERING_GATE"
            if passes
            else "NO_GO_V5_RETROSPECTIVE_ENGINEERING_GATE"
        ),
        "primary_comparison": {
            "v5_minus_operator_equal_station_mean_date_crps_degf": pooled_difference,
            "station_stratified_date_bootstrap_95pct_ci": pooled_ci,
            "station_point_improvements": improved_stations,
            "station_count": len(station_results),
            "no_station_95pct_ci_entirely_above_zero": no_station_clearly_degraded,
        },
        "stations": station_results,
        "daily": [
            row for station in sorted(station_daily) for row in station_daily[station]
        ],
    }
    metrics_path.write_bytes(canonical(metrics))
    manifest = {
        "schema_version": 1,
        "model_id": config["model_id"],
        "verdict": metrics["verdict"],
        "claim_scope": config["claim_scope"],
        "config_sha256": digest(config_path),
        "program_sha256": digest(Path(__file__)),
        "training_view_index_sha256": digest(index_path),
        "station_inputs": {
            station: {
                "path": config["stations"][station]["path"],
                "bytes": config["stations"][station]["bytes"],
                "sha256": config["stations"][station]["sha256"],
                "manifest_sha256": config["stations"][station]["manifest_sha256"],
                "validation_sha256": config["stations"][station]["validation_sha256"],
            }
            for station in sorted(config["stations"])
        },
        "market_payout_layer_used_for_fit_or_tuning": False,
        "artifacts": {
            "predictions": {
                "path": str(prediction_path.relative_to(ROOT)).replace("\\", "/"),
                "rows": len(prediction_rows),
                "bytes": prediction_path.stat().st_size,
                "sha256": digest(prediction_path),
                "deterministic_gzip_mtime": 0,
            },
            "folds": {
                "path": str(folds_path.relative_to(ROOT)).replace("\\", "/"),
                "sha256": digest(folds_path),
            },
            "metrics": {
                "path": str(metrics_path.relative_to(ROOT)).replace("\\", "/"),
                "sha256": digest(metrics_path),
            },
        },
    }
    manifest_path = directory / config["outputs"]["manifest"]
    manifest_path.write_bytes(canonical(manifest))
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    args = parser.parse_args()
    try:
        config_path = args.config.resolve()
        config = json.loads(config_path.read_text(encoding="utf-8"))
        result = run(config, config_path)
    except (
        OSError,
        KeyError,
        ValueError,
        json.JSONDecodeError,
        OperatorResidualV5Error,
    ) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(f"{result['verdict']}: {result['artifacts']['predictions']['rows']} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
