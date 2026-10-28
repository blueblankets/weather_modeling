"""Generate locked out-of-fold forecasts for station-residual partial pooling.

This stage uses labels only for fitting and calibration. It does not read market
prices, access test targets for scoring, or emit any test-score metric.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import math
import os
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import numpy as np

import evaluate_full_history_c1_baseline_v1 as EVAL
import train_intraday_probability_model_v5_operator_residual as V5

ROOT = Path(__file__).resolve().parents[2]
EXPERIMENT = "station_residual_partial_pooling_v1"
EXPERIMENT_DIR = ROOT / "reports/research" / EXPERIMENT
CONFIG_PATH = EXPERIMENT_DIR / "config.json"
PREFLIGHT_PATH = EXPERIMENT_DIR / "ELIGIBILITY_PREFLIGHT.json"
BASELINE_CONFIG_PATH = ROOT / "reports/research/full_history_c1_baseline_v1/config.json"
OUTPUT_DIR = EXPERIMENT_DIR / "forecasts"
FORECAST_PATH = OUTPUT_DIR / "forecasts.csv.gz"
FOLD_PATH = OUTPUT_DIR / "folds.json"
MANIFEST_PATH = OUTPUT_DIR / "forecast_manifest.json"
STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
ALPHAS = (0.1, 1.0, 10.0, 100.0, 1000.0)
DEVIATION_RATIOS = (0.01, 0.1, 1.0, 10.0, 100.0)
GRID = np.arange(40.0, 111.0, 1.0)
SCALE_GRID = np.arange(0.75, 12.0 + 0.125, 0.25)
OUTPUT_FIELDS = (
    "station",
    "fold_id",
    "event_local_date",
    "decision_time_utc",
    "synchronized_c1_location_f",
    "synchronized_c1_scale_f",
    "synchronized_c1_survival",
    "pooled_location_f",
    "pooled_scale_f",
    "pooled_survival",
)


class ExperimentError(RuntimeError):
    """Raised when frozen source, fold, or forecast invariants do not hold."""


def raw_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalized_text_sha256(path: Path) -> str:
    data = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def canonical_json(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def equal_station_date(values_by_station_date: dict[str, dict[str, list[float]]]) -> float:
    station_means = []
    for station in STATIONS:
        by_date = values_by_station_date.get(station, {})
        if not by_date:
            raise ExperimentError(f"calibration station has no scored dates: {station}")
        station_means.append(float(np.mean([np.mean(v) for _, v in sorted(by_date.items())])))
    return float(np.mean(station_means))


def pooled_training_stats(train_rows: list[dict[str, Any]]) -> tuple[dict[str, np.ndarray], dict[str, dict[str, np.ndarray]]]:
    matrices: dict[str, np.ndarray] = {}
    labels: dict[str, np.ndarray] = {}
    bases: dict[str, np.ndarray] = {}
    dates: dict[str, list[str]] = {}
    date_counts: dict[str, Counter[str]] = {}
    date_count_by_station: dict[str, int] = {}

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in train_rows:
        grouped[row["station"]].append(row)
    if set(grouped) != set(STATIONS):
        raise ExperimentError("pooled training station set changed")

    for station in STATIONS:
        station_rows = grouped[station]
        station_rows.sort(key=lambda row: (row["date"], row["time"]))
        matrices[station] = np.asarray([row["features"] for row in station_rows], dtype=float)
        labels[station] = np.asarray([row["label"] for row in station_rows], dtype=float)
        bases[station] = np.asarray([row["base"] for row in station_rows], dtype=float)
        dates[station] = [row["date"] for row in station_rows]
        date_counts[station] = Counter(dates[station])
        date_count_by_station[station] = len(date_counts[station])

    mean_training_dates = float(np.mean(list(date_count_by_station.values())))
    weights: dict[str, np.ndarray] = {}
    for station in STATIONS:
        counts = date_counts[station]
        days = date_count_by_station[station]
        weights[station] = np.asarray(
            [mean_training_dates / (days * counts[d]) for d in dates[station]],
            dtype=float,
        )

    n_features = next(iter(matrices.values())).shape[1]
    medians = np.zeros(n_features, dtype=float)
    for j in range(n_features):
        finite_values = [matrix[:, j][np.isfinite(matrix[:, j])] for matrix in matrices.values()]
        finite_values = [values for values in finite_values if len(values)]
        medians[j] = float(np.median(np.concatenate(finite_values))) if finite_values else 0.0

    weight_sum = sum(float(w.sum()) for w in weights.values())
    means = np.zeros(n_features, dtype=float)
    for station in STATIONS:
        filled = np.where(np.isfinite(matrices[station]), matrices[station], medians[None, :])
        means += np.sum(filled * weights[station][:, None], axis=0)
    means /= weight_sum

    variances = np.zeros(n_features, dtype=float)
    for station in STATIONS:
        filled = np.where(np.isfinite(matrices[station]), matrices[station], medians[None, :])
        variances += np.sum(((filled - means) ** 2) * weights[station][:, None], axis=0)
    scales = np.sqrt(variances / weight_sum)
    scales[scales < 1e-12] = 1.0
    prep = {"medians": medians, "means": means, "scales": scales}

    # Each station contributes a small sufficient-statistics block. This avoids
    # constructing an n-by-(26*9) expanded design matrix.
    stats: dict[str, dict[str, np.ndarray]] = {}
    for station in STATIONS:
        filled = np.where(np.isfinite(matrices[station]), matrices[station], medians[None, :])
        transformed = (filled - means) / scales
        z = np.column_stack((np.ones(len(transformed), dtype=float), transformed))
        residual = labels[station] - bases[station]
        w = weights[station]
        stats[station] = {
            "gram": z.T @ (z * w[:, None]),
            "rhs": z.T @ (w * residual),
            "training_dates": np.asarray(sorted(date_counts[station]), dtype="U10"),
        }
    return prep, stats


def solve_pooled_model(
    prep: dict[str, np.ndarray],
    stats: dict[str, dict[str, np.ndarray]],
    alpha: float,
    deviation_ratio: float,
) -> dict[str, Any]:
    p = len(prep["medians"])
    block = p + 1
    width = block * (1 + len(STATIONS))
    hessian = np.zeros((width, width), dtype=float)
    rhs = np.zeros(width, dtype=float)
    common = slice(0, block)

    for station_index, station in enumerate(STATIONS):
        local = slice(block * (station_index + 1), block * (station_index + 2))
        gram = stats[station]["gram"]
        target = stats[station]["rhs"]
        hessian[common, common] += gram
        hessian[common, local] = gram
        hessian[local, common] = gram
        hessian[local, local] = gram
        rhs[common] += target
        rhs[local] = target

    # Common intercept is unpenalized; shared feature slopes use alpha.
    hessian[1:block, 1:block] += float(alpha) * np.eye(p)
    # Each station's intercept and slope departures shrink toward the common fit.
    for station_index in range(len(STATIONS)):
        local = slice(block * (station_index + 1), block * (station_index + 2))
        hessian[local, local] += float(alpha) * float(deviation_ratio) * np.eye(block)

    try:
        theta = np.linalg.solve(hessian, rhs)
    except np.linalg.LinAlgError as exc:
        raise ExperimentError("pooled penalized normal equations are singular") from exc

    deviations = {}
    for station_index, station in enumerate(STATIONS):
        local = slice(block * (station_index + 1), block * (station_index + 2))
        deviations[station] = theta[local].copy()
    return {
        "alpha": float(alpha),
        "deviation_ratio": float(deviation_ratio),
        "intercept": float(theta[0]),
        "coefficients": theta[1:block].copy(),
        "station_deviations": deviations,
        "medians": prep["medians"].copy(),
        "means": prep["means"].copy(),
        "scales": prep["scales"].copy(),
    }


def predict_pooled(features: np.ndarray, station: str, model: dict[str, Any]) -> np.ndarray:
    prep = {name: np.asarray(model[name]) for name in ("medians", "means", "scales")}
    transformed = V5.transform(features, prep)
    deviation = model["station_deviations"][station]
    return (
        float(model["intercept"])
        + transformed @ np.asarray(model["coefficients"])
        + float(deviation[0])
        + transformed @ np.asarray(deviation[1:])
    )


def test_location(features: np.ndarray, base: np.ndarray, maximum: np.ndarray, station: str, model: dict[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    residual = np.clip(predict_pooled(features, station, model), -8.0, 8.0)
    return residual, np.maximum(maximum, base + residual)


def survival_text(probabilities: np.ndarray) -> str:
    if np.any(np.diff(probabilities) > 1e-12):
        raise ExperimentError("survival probabilities are not monotone")
    return ",".join(f"{value:.8f}" for value in probabilities)


def write_forecasts(path: Path, rows: list[dict[str, Any]]) -> None:
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=OUTPUT_FIELDS, lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)
    os.replace(tmp, path)


def run() -> dict[str, Any]:
    if OUTPUT_DIR.exists() or FORECAST_PATH.exists() or FOLD_PATH.exists() or MANIFEST_PATH.exists():
        raise ExperimentError(f"refusing to overwrite existing forecast artifacts: {OUTPUT_DIR}")

    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    v5_config = json.loads((ROOT / "configs/intraday_probability_model_v5_operator_residual.json").read_text(encoding="utf-8"))
    preflight = json.loads(PREFLIGHT_PATH.read_text(encoding="utf-8"))
    if config.get("status") != "PREDECLARED_BEFORE_IMPLEMENTATION":
        raise ExperimentError("experiment config is not the committed predeclaration")
    if normalized_text_sha256(PREFLIGHT_PATH) != config["inputs"]["eligibility_preflight_sha256"]:
        raise ExperimentError("eligibility preflight identity mismatch")
    if raw_sha256(BASELINE_CONFIG_PATH) != config["inputs"]["baseline_config_sha256"]:
        raise ExperimentError("baseline C1 config identity mismatch")
    if config["features"] and len(config["features"]) != 25:
        raise ExperimentError("expected exactly 25 frozen features")
    if config["inputs"]["stations"] != list(STATIONS):
        raise ExperimentError("frozen station universe changed")
    expected_features = list(v5_config["location_residual_model"]["features"]) + [
        "lav_remaining_max_minus_operator_base_f",
        "lav_first_remaining_minus_current_temp_f",
        "lav_forecast_age_minutes",
        "is_missing_lav",
    ]
    if config["features"] != expected_features:
        raise ExperimentError("frozen feature names/order differ from accepted C1")
    if not all(fold["availability_gate_pass"] for fold in config["folds"]):
        raise ExperimentError("a predeclared causal label-availability gate failed")

    baseline_config = EVAL.load_config(BASELINE_CONFIG_PATH)
    accepted_keys, _ = EVAL.accepted_contract(baseline_config)
    rows_by_station, _ = EVAL.load_stage1(baseline_config, accepted_keys)
    if not np.array_equal(V5.thresholds(v5_config), GRID):
        raise ExperimentError("frozen integer survival grid differs from the accepted V5 config")
    if not np.array_equal(V5.scales(v5_config), SCALE_GRID):
        raise ExperimentError("frozen local scale grid differs from the accepted V5 config")

    forecast_rows: list[dict[str, Any]] = []
    fold_records: list[dict[str, Any]] = []
    total_test = 0
    key_digest = hashlib.sha256()

    for fold in config["folds"]:
        fold_id = int(fold["fold_id"])
        calibration_start, calibration_end = fold["calibration_dates"]
        test_start, test_end = fold["test_dates"]
        train_rows = [row for station in STATIONS for row in rows_by_station[station] if row["date"] < calibration_start]
        calibration_by_station = {
            station: [row for row in rows_by_station[station] if calibration_start <= row["date"] <= calibration_end]
            for station in STATIONS
        }
        test_by_station = {
            station: [row for row in rows_by_station[station] if test_start <= row["date"] <= test_end]
            for station in STATIONS
        }
        for station in STATIONS:
            calibration_by_station[station].sort(key=lambda row: (row["date"], row["time"]))
            test_by_station[station].sort(key=lambda row: (row["date"], row["time"]))
        test_count = sum(len(v) for v in test_by_station.values())
        if test_count != int(fold["eligible_test_rows"]):
            raise ExperimentError(f"fold {fold_id} test key count differs from preflight")
        preflight_fold = preflight["test_blocks"][fold_id - 1]
        expected_by_station = preflight_fold["counts"]["test"]["eligible_rows"]
        actual_by_station = {station: len(test_by_station[station]) for station in STATIONS}
        if actual_by_station != expected_by_station:
            raise ExperimentError(f"fold {fold_id} station test-key counts differ from preflight")
        if any(not calibration_by_station[s] or not test_by_station[s] for s in STATIONS):
            raise ExperimentError(f"fold {fold_id} has an empty calibration or test station")

        # Refit the accepted local C1 model on the same synchronized dates.
        local_models: dict[str, dict[str, Any]] = {}
        local_scales: dict[str, float] = {}
        local_fit_meta: dict[str, dict[str, float]] = {}
        for station in STATIONS:
            local_training = [row for row in rows_by_station[station] if row["date"] < calibration_start]
            training = V5.arrays(local_training)
            calibration = V5.arrays(calibration_by_station[station])
            model, scale, _ = V5.choose_candidate(
                training, calibration, GRID, SCALE_GRID, list(ALPHAS)
            )
            local_models[station] = model
            local_scales[station] = float(scale)
            local_fit_meta[station] = {"alpha": float(model["alpha"]), "scale_f": float(scale)}

        # Fit and tune the shared-plus-local residual model using only the fold's
        # training and calibration partitions. Calibration CRPS is a selection
        # criterion; no test labels or market fields enter this loop.
        prep, sufficient_stats = pooled_training_stats(train_rows)
        best: tuple[float, float, float, dict[str, Any]] | None = None
        for alpha in ALPHAS:
            for ratio in DEVIATION_RATIOS:
                model = solve_pooled_model(prep, sufficient_stats, alpha, ratio)
                calibration_scores: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
                for station in STATIONS:
                    calibration_rows = calibration_by_station[station]
                    features = np.asarray([row["features"] for row in calibration_rows], dtype=float)
                    base = np.asarray([row["base"] for row in calibration_rows], dtype=float)
                    maximum = np.asarray([row["maximum"] for row in calibration_rows], dtype=float)
                    labels = np.asarray([row["label"] for row in calibration_rows], dtype=float)
                    correction = np.clip(predict_pooled(features, station, model), -8.0, 8.0)
                    location = np.maximum(maximum, base + correction)
                    probability = V5.logistic(location, GRID, local_scales[station])
                    target = V5.target_survival(labels, GRID)
                    scores = V5.crps_rows(target, probability)
                    for row, score in zip(calibration_rows, scores, strict=True):
                        calibration_scores[station][row["date"]].append(float(score))
                calibration_crps = equal_station_date(calibration_scores)
                candidate_key = (calibration_crps, -float(alpha), float(ratio), model)
                if best is None or candidate_key[:3] < best[:3]:
                    best = candidate_key
        if best is None:
            raise ExperimentError(f"fold {fold_id} candidate grid produced no model")
        selected_calibration_crps, negative_alpha, selected_ratio, pooled_model = best
        if not math.isfinite(selected_calibration_crps):
            raise ExperimentError(f"fold {fold_id} candidate calibration score is not finite")

        # Emit forecast-only rows. Test labels are deliberately not accessed in
        # this block and are excluded from the artifact schema.
        fold_keys = hashlib.sha256()
        for station in STATIONS:
            rows = test_by_station[station]
            features = np.asarray([row["features"] for row in rows], dtype=float)
            base = np.asarray([row["base"] for row in rows], dtype=float)
            maximum = np.asarray([row["maximum"] for row in rows], dtype=float)
            local_correction = np.clip(
                V5.predict_ridge(features, local_models[station]), -8.0, 8.0
            )
            _, pooled_location = test_location(
                features, base, maximum, station, pooled_model
            )
            local_location = np.maximum(maximum, base + local_correction)
            local_survival = V5.logistic(local_location, GRID, local_scales[station])
            pooled_survival = V5.logistic(pooled_location, GRID, local_scales[station])
            for index, row in enumerate(rows):
                key_line = f"{station}\t{row['date']}\t{row['time']}\n".encode("utf-8")
                fold_keys.update(key_line)
                key_digest.update(key_line)
                forecast_rows.append({
                    "station": station,
                    "fold_id": fold_id,
                    "event_local_date": row["date"],
                    "decision_time_utc": row["time"],
                    "synchronized_c1_location_f": f"{local_location[index]:.8f}",
                    "synchronized_c1_scale_f": f"{local_scales[station]:.8f}",
                    "synchronized_c1_survival": survival_text(local_survival[index]),
                    "pooled_location_f": f"{pooled_location[index]:.8f}",
                    "pooled_scale_f": f"{local_scales[station]:.8f}",
                    "pooled_survival": survival_text(pooled_survival[index]),
                })
        total_test += test_count
        fold_records.append({
            "fold_id": fold_id,
            "training_rows": len(train_rows),
            "calibration_rows_by_station": {s: len(calibration_by_station[s]) for s in STATIONS},
            "test_rows_by_station": {s: len(test_by_station[s]) for s in STATIONS},
            "test_rows": test_count,
            "test_key_sha256": fold_keys.hexdigest(),
            "synchronized_c1_selection_by_station": local_fit_meta,
            "pooled_alpha": -negative_alpha,
            "pooled_deviation_ratio": selected_ratio,
            "test_scores_emitted": False,
        })

    if total_test != int(config["inputs"]["eligible_test_decisions"]):
        raise ExperimentError("total out-of-fold row count differs from the frozen preflight")
    if len(forecast_rows) != total_test:
        raise ExperimentError("forecast serialization row count changed")
    identities = [(row["station"], row["event_local_date"], row["decision_time_utc"]) for row in forecast_rows]
    if len(identities) != len(set(identities)):
        raise ExperimentError("duplicate forecast key")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=False)
    write_forecasts(FORECAST_PATH, forecast_rows)
    FOLD_PATH.write_bytes(canonical_json({
        "schema_version": 1,
        "experiment_id": EXPERIMENT,
        "status": "FORECASTS_LOCKED_NO_TEST_SCORE",
        "folds": fold_records,
    }))
    manifest = {
        "schema_version": 1,
        "experiment_id": EXPERIMENT,
        "status": "FORECASTS_LOCKED_NO_TEST_SCORE",
        "configuration_sha256": raw_sha256(CONFIG_PATH),
        "preflight_sha256": normalized_text_sha256(PREFLIGHT_PATH),
        "baseline_config_sha256": raw_sha256(BASELINE_CONFIG_PATH),
        "accepted_features_sha256": config["inputs"]["accepted_features_sha256"],
        "accepted_folds_sha256": config["inputs"]["accepted_folds_sha256"],
        "stage1_manifest_sha256": config["inputs"]["stage1_manifest_sha256"],
        "trainer_sha256": raw_sha256(Path(__file__)),
        "out_of_fold_rows": total_test,
        "out_of_fold_key_sha256": key_digest.hexdigest(),
        "threshold_count": len(GRID),
        "market_data_read": False,
        "test_scores_emitted": False,
        "labels_in_forecast_file": False,
        "artifacts": {
            "forecasts": {"path": FORECAST_PATH.name, "bytes": FORECAST_PATH.stat().st_size, "sha256": raw_sha256(FORECAST_PATH)},
            "folds": {"path": FOLD_PATH.name, "bytes": FOLD_PATH.stat().st_size, "sha256": raw_sha256(FOLD_PATH)},
        },
    }
    MANIFEST_PATH.write_bytes(canonical_json(manifest))
    return manifest


if __name__ == "__main__":
    result = run()
    print(json.dumps(result, sort_keys=True))
