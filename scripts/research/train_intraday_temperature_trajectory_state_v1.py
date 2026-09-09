"""Run the frozen incremental intraday temperature-trajectory experiment.

The corrected fixed-LST V5 location and uncertainty models are immutable parents.
T/R/TR fit only station-specific incremental location corrections on the frozen
walk-forward partitions.  TR is the sole decisive arm.
"""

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
from zoneinfo import ZoneInfo

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs/intraday_temperature_trajectory_state_v1.json"
FROZEN_LOCK = ROOT / "reports/research/intraday_temperature_trajectory_state_v1/FROZEN_LOCK.json"
FEATURE_MANIFEST = ROOT / "reports/research/intraday_temperature_trajectory_state_v1/source_input_manifest.json"
FEATURE_COVERAGE = ROOT / "reports/research/intraday_temperature_trajectory_state_v1/coverage.json"
DETERMINISM_BASELINE = ROOT / "reports/research/intraday_temperature_trajectory_state_v1/DETERMINISM_BASELINE.json"
DETERMINISM_VALIDATION = ROOT / "reports/research/intraday_temperature_trajectory_state_v1/DETERMINISM_VALIDATION.json"
DETERMINISM_PROGRAM = ROOT / "scripts/research/audit_intraday_temperature_trajectory_determinism_v1.py"
V5_PROGRAM = ROOT / "scripts/research/train_intraday_probability_model_v5_operator_residual.py"
WIDTH_PROGRAM = ROOT / "scripts/research/train_intraday_probability_model_v5_conditional_width.py"


def _import(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


V5 = _import(V5_PROGRAM, "trajectory_parent_v5")
WIDTH = _import(WIDTH_PROGRAM, "trajectory_parent_width")


class TrajectoryModelError(RuntimeError):
    """Raised when a frozen identity, partition, or model invariant fails."""


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def verify_contract(root: Path, contract: dict[str, Any], name: str) -> Path:
    path = root / contract["path"]
    if not path.is_file():
        raise TrajectoryModelError(f"missing frozen {name}")
    if path.stat().st_size != int(contract["bytes"]) or digest(path) != contract["sha256"]:
        raise TrajectoryModelError(f"frozen {name} identity mismatch")
    return path


def decode_vector(value: str, size: int, name: str) -> np.ndarray:
    try:
        result = np.asarray([float(item) for item in value.split("|")], dtype=float)
    except ValueError as exc:
        raise TrajectoryModelError(f"invalid {name} vector") from exc
    if (
        len(result) != size
        or not np.all(np.isfinite(result))
        or np.any(result < 0.0)
        or np.any(result > 1.0)
        or np.any(np.diff(result) > 1e-10)
    ):
        raise TrajectoryModelError(f"invalid {name} survival vector")
    return result


def number(row: dict[str, str], name: str) -> float:
    text = row.get(name, "").strip()
    if not text:
        return float("nan")
    try:
        value = float(text)
    except ValueError as exc:
        raise TrajectoryModelError(f"invalid feature {name}") from exc
    return value if math.isfinite(value) else float("nan")


def feature_families(config: dict[str, Any]) -> dict[str, list[str]]:
    trajectory = list(config["trajectory_features"])
    relative = list(config["forecast_relative_features"])
    controls = list(config["control_features"])
    return {
        "T": trajectory + controls,
        "R": relative + controls,
        "TR": trajectory + relative + controls,
    }


def load_feature_sidecar(path: Path, expected_fields: set[str]) -> dict[tuple[str, str], dict[str, str]]:
    result: dict[tuple[str, str], dict[str, str]] = {}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None or not expected_fields.issubset(set(reader.fieldnames)):
            raise TrajectoryModelError("trajectory sidecar schema mismatch")
        for row in reader:
            key = (row["event_local_date"], row["decision_time_utc"])
            if key in result:
                raise TrajectoryModelError("duplicate trajectory sidecar key")
            result[key] = row
    if not result:
        raise TrajectoryModelError("trajectory sidecar is empty")
    return result


def load_station_rows(
    *,
    corrected: Path,
    location_config: dict[str, Any],
    station: str,
    sidecar_contract: dict[str, Any],
    all_feature_names: list[str],
) -> list[dict[str, Any]]:
    contract = location_config["stations"][station]
    source = corrected / contract["path"]
    if source.stat().st_size != int(contract["bytes"]) or digest(source) != contract["sha256"]:
        raise TrajectoryModelError(f"{station} corrected training-view identity mismatch")
    sidecar = ROOT / sidecar_contract["path"]
    if sidecar.stat().st_size != int(sidecar_contract["bytes"]) or digest(sidecar) != sidecar_contract["sha256"]:
        raise TrajectoryModelError(f"{station} trajectory sidecar identity mismatch")
    features = load_feature_sidecar(
        sidecar,
        {"station", "event_local_date", "decision_time_utc", *all_feature_names},
    )
    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    with gzip.open(source, "rt", encoding="utf-8", newline="") as handle:
        for raw in csv.DictReader(handle):
            key = (raw["event_local_date"], raw["decision_time_utc"])
            if key in seen or key not in features:
                raise TrajectoryModelError(f"{station} training/trajectory key mismatch")
            seen.add(key)
            label = number(raw, "label_max_temp_f")
            maximum = number(raw, "max_temp_so_far_f")
            consensus = number(raw, "consensus_remaining_max_f")
            if not all(math.isfinite(value) for value in (label, maximum, consensus)):
                raise TrajectoryModelError(f"{station} nonfinite core training row")
            if raw.get("label_authoritative_for_kalshi", "").lower() != "false":
                raise TrajectoryModelError("weather-proxy authority changed")
            if V5.parse_utc(raw["label_available_at_utc"]) <= V5.parse_utc(raw["decision_time_utc"]):
                raise TrajectoryModelError("training label available by decision")
            side = features[key]
            if side.get("station") != station:
                raise TrajectoryModelError("trajectory station substitution")
            rows.append(
                {
                    "station": station,
                    "date": raw["event_local_date"],
                    "time": raw["decision_time_utc"],
                    "label_available": raw["label_available_at_utc"],
                    "label": label,
                    "maximum": maximum,
                    "consensus": consensus,
                    "base": max(maximum, consensus),
                    "features": V5.feature_values(raw, contract["timezone"]),
                    "trajectory": {name: number(side, name) for name in all_feature_names},
                }
            )
    if set(features) != seen:
        raise TrajectoryModelError(f"{station} trajectory sidecar contains non-training decisions")
    keys = [(row["date"], row["time"]) for row in rows]
    if not rows or keys != sorted(keys) or len(keys) != len(set(keys)):
        raise TrajectoryModelError(f"{station} rows empty, unsorted, or duplicated")
    return rows


def select(rows: list[dict[str, Any]], dates: list[str]) -> list[dict[str, Any]]:
    wanted = set(dates)
    return [row for row in rows if row["date"] in wanted]


def parent_arrays(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "features": np.asarray([row["features"] for row in rows], dtype=float),
        "labels": np.asarray([row["label"] for row in rows], dtype=float),
        "base": np.asarray([row["base"] for row in rows], dtype=float),
        "maximum": np.asarray([row["maximum"] for row in rows], dtype=float),
        "dates": [row["date"] for row in rows],
    }


def arm_matrix(rows: list[dict[str, Any]], names: list[str]) -> np.ndarray:
    return np.asarray([[row["trajectory"][name] for name in names] for row in rows], dtype=float)


def c0_state(
    rows: list[dict[str, Any]], location_fold: dict[str, Any]
) -> tuple[dict[str, Any], np.ndarray, np.ndarray]:
    values = parent_arrays(rows)
    correction = np.clip(
        V5.predict_ridge(values["features"], location_fold["ridge_model"]), -8.0, 8.0
    )
    location = V5.candidate_location(values, correction)
    return values, correction, location


def frozen_conditional_scale(
    rows: list[dict[str, Any]],
    c0_correction: np.ndarray,
    width_fold: dict[str, Any],
    timezone_name: str,
    width_config: dict[str, Any],
) -> np.ndarray:
    matrix = WIDTH.width_features(rows, c0_correction, timezone_name)
    rule = width_config["conditional_width"]
    return WIDTH.predict_scale(
        matrix,
        width_fold["width_model"],
        float(width_fold["calibration_multiplier"]),
        float(rule["minimum_scale_f"]),
        float(rule["maximum_scale_f"]),
    )


def candidate_location(
    c0_location: np.ndarray,
    maximum: np.ndarray,
    delta: np.ndarray,
    clip_f: float,
) -> tuple[np.ndarray, np.ndarray]:
    clipped = np.clip(delta, -clip_f, clip_f)
    return clipped, np.maximum(maximum, c0_location + clipped)


def choose_incremental_model(
    *,
    training_rows: list[dict[str, Any]],
    calibration_rows: list[dict[str, Any]],
    training_c0_location: np.ndarray,
    calibration_c0_location: np.ndarray,
    calibration_maximum: np.ndarray,
    calibration_scale: np.ndarray,
    names: list[str],
    alphas: list[float],
    grid: np.ndarray,
    clip_f: float,
) -> tuple[dict[str, Any], float]:
    train_matrix = arm_matrix(training_rows, names)
    cal_matrix = arm_matrix(calibration_rows, names)
    target = np.asarray([row["label"] for row in training_rows]) - training_c0_location
    cal_labels = np.asarray([row["label"] for row in calibration_rows])
    cal_target = V5.target_survival(cal_labels, grid)
    candidates: list[tuple[float, float, dict[str, Any]]] = []
    for alpha in alphas:
        model = V5.fit_ridge(
            train_matrix, target, [row["date"] for row in training_rows], float(alpha)
        )
        raw = V5.predict_ridge(cal_matrix, model)
        _delta, location = candidate_location(
            calibration_c0_location, calibration_maximum, raw, clip_f
        )
        probability = WIDTH.logistic_rows(location, grid, calibration_scale)
        score = V5.equal_date_mean(
            V5.crps_rows(cal_target, probability), [row["date"] for row in calibration_rows]
        )
        candidates.append((float(score), -float(alpha), model))
    score, negative_alpha, model = min(candidates, key=lambda item: item[:2])
    if float(model["alpha"]) != -negative_alpha:
        raise TrajectoryModelError("incremental alpha selection inconsistency")
    return model, float(score)


def progress(row: dict[str, Any], timezone_name: str) -> float:
    return WIDTH.progress(row["time"], timezone_name)


def arm_width_matrix(
    rows: list[dict[str, Any]], clipped_delta: np.ndarray, timezone_name: str
) -> np.ndarray:
    values: list[list[float]] = []
    for row, delta in zip(rows, clipped_delta, strict=True):
        parent = row["features"]
        flags = parent[17:21]
        values.append(
            [
                progress(row, timezone_name),
                max(0.0, row["consensus"] - row["maximum"]),
                parent[3],
                parent[13],
                float(sum(flags)) if all(math.isfinite(item) for item in flags) else float("nan"),
                abs(float(delta)),
            ]
        )
    return np.asarray(values, dtype=float)


def leave_one_date_out_centers(
    *,
    training_rows: list[dict[str, Any]],
    training_c0_location: np.ndarray,
    names: list[str],
    alpha: float,
    clip_f: float,
) -> tuple[np.ndarray, np.ndarray]:
    """Exact leave-one-event-date-out centers for the secondary width diagnostic."""
    matrix = arm_matrix(training_rows, names)
    labels = np.asarray([row["label"] for row in training_rows], dtype=float)
    maximum = np.asarray([row["maximum"] for row in training_rows], dtype=float)
    dates = [row["date"] for row in training_rows]
    target = labels - training_c0_location
    result_delta = np.empty(len(training_rows), dtype=float)
    unique_dates = sorted(set(dates))
    for left_out in unique_dates:
        train_index = np.asarray([date != left_out for date in dates])
        test_index = ~train_index
        model = V5.fit_ridge(
            matrix[train_index],
            target[train_index],
            [date for date in dates if date != left_out],
            alpha,
        )
        result_delta[test_index] = np.clip(
            V5.predict_ridge(matrix[test_index], model), -clip_f, clip_f
        )
    location = np.maximum(maximum, training_c0_location + result_delta)
    return result_delta, location


def multiplier_grid(rule: dict[str, Any]) -> list[float]:
    start, end, step = [float(rule[key]) for key in ("start", "end", "step")]
    count = int(round((end - start) / step))
    return [round(start + index * step, 10) for index in range(count + 1)]


def fit_candidate_width(
    *,
    training_rows: list[dict[str, Any]],
    calibration_rows: list[dict[str, Any]],
    training_loo_delta: np.ndarray,
    training_loo_location: np.ndarray,
    calibration_delta: np.ndarray,
    calibration_location: np.ndarray,
    timezone_name: str,
    config: dict[str, Any],
    grid: np.ndarray,
) -> tuple[dict[str, Any], float, float]:
    rule = config["model"]["conditional_width"]
    training_matrix = arm_width_matrix(training_rows, training_loo_delta, timezone_name)
    calibration_matrix = arm_width_matrix(calibration_rows, calibration_delta, timezone_name)
    training_labels = np.asarray([row["label"] for row in training_rows], dtype=float)
    calibration_labels = np.asarray([row["label"] for row in calibration_rows], dtype=float)
    width_target = np.log(np.abs(training_labels - training_loo_location) + 0.5)
    survival = V5.target_survival(calibration_labels, grid)
    candidates: list[tuple[float, float, float, dict[str, Any]]] = []
    for alpha in [float(value) for value in rule["ridge_alphas"]]:
        model = V5.fit_ridge(
            training_matrix,
            width_target,
            [row["date"] for row in training_rows],
            alpha,
        )
        for multiplier in multiplier_grid(rule["multiplier_grid"]):
            scale = WIDTH.predict_scale(
                calibration_matrix,
                model,
                multiplier,
                float(rule["minimum_scale_f"]),
                float(rule["maximum_scale_f"]),
            )
            probability = WIDTH.logistic_rows(calibration_location, grid, scale)
            score = V5.equal_date_mean(
                V5.crps_rows(survival, probability),
                [row["date"] for row in calibration_rows],
            )
            candidates.append((float(score), -alpha, multiplier, model))
    score, negative_alpha, multiplier, model = min(candidates, key=lambda item: item[:3])
    if float(model["alpha"]) != -negative_alpha:
        raise TrajectoryModelError("candidate-width alpha selection inconsistency")
    return model, float(multiplier), float(score)


def candidate_width_scale(
    *,
    rows: list[dict[str, Any]],
    delta: np.ndarray,
    model: dict[str, Any],
    multiplier: float,
    timezone_name: str,
    config: dict[str, Any],
) -> np.ndarray:
    rule = config["model"]["conditional_width"]
    return WIDTH.predict_scale(
        arm_width_matrix(rows, delta, timezone_name),
        model,
        multiplier,
        float(rule["minimum_scale_f"]),
        float(rule["maximum_scale_f"]),
    )


def date_means(rows: list[dict[str, Any]], field: str) -> dict[str, float]:
    grouped: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        grouped[row["event_local_date"]].append(float(row[field]))
    return {date: float(np.mean(values)) for date, values in sorted(grouped.items())}


def station_bootstrap(values: list[float], seed: int, count: int) -> list[float]:
    return V5.bootstrap(values, seed, count)


def pooled_bootstrap(
    station_values: dict[str, list[float]], seed: int, count: int
) -> tuple[float, list[float]]:
    stations = sorted(station_values)
    arrays = {station: np.asarray(station_values[station], dtype=float) for station in stations}
    point = float(np.mean([np.mean(arrays[station]) for station in stations]))
    rng = np.random.default_rng(seed)
    draws = np.empty(count, dtype=float)
    for index in range(count):
        draws[index] = float(
            np.mean(
                [
                    np.mean(
                        arrays[station][
                            rng.integers(0, len(arrays[station]), size=len(arrays[station]))
                        ]
                    )
                    for station in stations
                ]
            )
        )
    return point, [float(value) for value in np.quantile(draws, [0.025, 0.975])]


def central_covered(label: float, location: float, scale: float, level: float) -> float:
    low_q = (1.0 - level) / 2.0
    high_q = 1.0 - low_q
    lower = location + scale * math.log(low_q / (1.0 - low_q))
    upper = location + scale * math.log(high_q / (1.0 - high_q))
    return float(lower <= label <= upper)


def write_predictions(path: Path, rows: list[dict[str, Any]]) -> None:
    fields = list(rows[0])
    temporary = path.with_name(path.name + ".tmp")
    path.parent.mkdir(parents=True, exist_ok=True)
    with temporary.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=fields, lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)
    os.replace(temporary, path)


def json_model(model: dict[str, Any]) -> dict[str, Any]:
    return V5.json_model(model)


def run(config: dict[str, Any], config_path: Path) -> dict[str, Any]:
    if config.get("status") != "FROZEN_BEFORE_FEATURE_SCORE_INSPECTION_OR_MODEL_SCORING":
        raise TrajectoryModelError("experiment config is not frozen")
    lock = json.loads(FROZEN_LOCK.read_text(encoding="utf-8"))
    if digest(config_path) != lock["config_sha256"]:
        raise TrajectoryModelError("frozen config hash mismatch")
    predecl = ROOT / lock["predeclaration_path"]
    if digest(predecl) != lock["predeclaration_sha256"]:
        raise TrajectoryModelError("frozen predeclaration hash mismatch")
    corrected = (ROOT / config["corrected_worktree"]).resolve()
    parent_paths = {
        name: verify_contract(corrected, contract, name)
        for name, contract in lock["corrected_parent_artifacts"].items()
    }
    location_config = json.loads(parent_paths["location_config"].read_text(encoding="utf-8"))
    width_config = json.loads(parent_paths["width_config"].read_text(encoding="utf-8"))
    location_manifest = json.loads(parent_paths["location_manifest"].read_text(encoding="utf-8"))
    width_manifest = json.loads(parent_paths["width_manifest"].read_text(encoding="utf-8"))
    if digest(V5_PROGRAM) != location_manifest["program_sha256"]:
        raise TrajectoryModelError("imported V5 trainer does not match corrected parent")
    if digest(WIDTH_PROGRAM) != width_manifest["program_sha256"]:
        raise TrajectoryModelError("imported width trainer does not match corrected parent")
    if json.loads(parent_paths["location_validation"].read_text(encoding="utf-8")).get("verdict") != "PASS":
        raise TrajectoryModelError("corrected location validation is not PASS")
    if json.loads(parent_paths["width_validation"].read_text(encoding="utf-8")).get("verdict") != "PASS":
        raise TrajectoryModelError("corrected width validation is not PASS")

    if not FEATURE_MANIFEST.is_file() or not FEATURE_COVERAGE.is_file():
        raise TrajectoryModelError("trajectory features are not fully materialized")
    feature_manifest = json.loads(FEATURE_MANIFEST.read_text(encoding="utf-8"))
    feature_coverage = json.loads(FEATURE_COVERAGE.read_text(encoding="utf-8"))
    if feature_manifest.get("verdict") != "PASS" or feature_manifest.get("config_sha256") != digest(config_path):
        raise TrajectoryModelError("trajectory feature manifest mismatch")
    if feature_manifest.get("market_data_used") is not False or feature_manifest.get("lav_used") is not False:
        raise TrajectoryModelError("trajectory source guardrail changed")
    feature_program = ROOT / "scripts/research/build_intraday_temperature_trajectory_state_v1.py"
    if feature_manifest.get("program_sha256") != digest(feature_program):
        raise TrajectoryModelError("trajectory materializer identity mismatch")
    if feature_manifest.get("corrected_panel_index_sha256") != config["corrected_panel_index"]["sha256"]:
        raise TrajectoryModelError("trajectory corrected-panel identity mismatch")
    coverage_contract = feature_manifest.get("coverage", {})
    if (
        coverage_contract.get("sha256") != digest(FEATURE_COVERAGE)
        or int(coverage_contract.get("bytes", -1)) != FEATURE_COVERAGE.stat().st_size
    ):
        raise TrajectoryModelError("trajectory coverage artifact identity mismatch")
    determinism_contract = lock["implementation_freeze"].get("determinism_audit")
    if determinism_contract is None:
        raise TrajectoryModelError("frozen determinism-audit identity is missing")
    verify_contract(ROOT, determinism_contract, "determinism audit")
    if not DETERMINISM_BASELINE.is_file() or not DETERMINISM_VALIDATION.is_file():
        raise TrajectoryModelError("two-pass real-data determinism audit is missing")
    determinism = json.loads(DETERMINISM_VALIDATION.read_text(encoding="utf-8"))
    if (
        determinism.get("verdict") != "PASS"
        or determinism.get("mismatches") != {}
        or int(determinism.get("artifact_count", -1)) != len(config["stations"]) + 2
        or determinism.get("program_sha256") != digest(DETERMINISM_PROGRAM)
        or determinism.get("baseline_sha256") != digest(DETERMINISM_BASELINE)
    ):
        raise TrajectoryModelError("two-pass real-data determinism audit did not pass")
    expected_deterministic_paths = {
        FEATURE_MANIFEST.relative_to(ROOT).as_posix(),
        FEATURE_COVERAGE.relative_to(ROOT).as_posix(),
        *(
            station_contract["features"]["path"]
            for station_contract in feature_manifest["stations"].values()
        ),
    }
    validated_artifacts = determinism.get("validated_artifacts", {})
    if set(validated_artifacts) != expected_deterministic_paths:
        raise TrajectoryModelError("determinism audit artifact universe mismatch")
    for relative_path, contract in validated_artifacts.items():
        path = ROOT / relative_path
        if (
            not path.is_file()
            or path.stat().st_size != int(contract["bytes"])
            or digest(path) != contract["sha256"]
        ):
            raise TrajectoryModelError("current feature package differs from determinism audit")

    location_folds = json.loads(parent_paths["location_folds"].read_text(encoding="utf-8"))
    width_folds = json.loads(parent_paths["width_folds"].read_text(encoding="utf-8"))
    location_fold_map = {(row["station"], int(row["fold_id"])): row for row in location_folds}
    width_fold_map = {(row["station"], int(row["fold_id"])): row for row in width_folds}
    if set(location_fold_map) != set(width_fold_map):
        raise TrajectoryModelError("corrected location/width fold coverage mismatch")
    for key in location_fold_map:
        for part in ("train_dates", "calibration_dates", "embargo_dates", "test_dates"):
            if location_fold_map[key][part] != width_fold_map[key][part]:
                raise TrajectoryModelError("corrected location/width fold partition mismatch")

    width_predictions: dict[tuple[str, str], dict[str, str]] = {}
    with gzip.open(parent_paths["width_predictions"], "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            key = (row["station"], row["decision_time_utc"])
            if key in width_predictions:
                raise TrajectoryModelError("duplicate corrected width prediction")
            width_predictions[key] = row
    location_predictions: dict[tuple[str, str], dict[str, str]] = {}
    with gzip.open(parent_paths["location_predictions"], "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            key = (row["station"], row["decision_time_utc"])
            if key in location_predictions:
                raise TrajectoryModelError("duplicate corrected location prediction")
            location_predictions[key] = row
    if set(location_predictions) != set(width_predictions):
        raise TrajectoryModelError("corrected location/width prediction keys differ")

    families = feature_families(config)
    all_names = list(dict.fromkeys(config["trajectory_features"] + config["forecast_relative_features"] + config["control_features"]))
    grid_rule = config["model"]["threshold_grid"]
    grid = np.arange(
        float(grid_rule["start_f"]),
        float(grid_rule["end_f"]) + 0.5 * float(grid_rule["step_f"]),
        float(grid_rule["step_f"]),
    )
    alphas = [float(value) for value in config["model"]["ridge_alphas"]]
    clip_f = float(config["model"]["residual_correction_clip_f"])
    output_rows: list[dict[str, Any]] = []
    output_folds: list[dict[str, Any]] = []
    by_station: dict[str, list[dict[str, Any]]] = defaultdict(list)
    parent_seen: set[tuple[str, str]] = set()
    lineage_checks: dict[str, bool] = {
        "frozen_config_and_predeclaration": True,
        "corrected_parent_artifact_hashes": True,
        "corrected_parent_validations_pass": True,
        "trajectory_feature_manifest_hash_and_program": True,
        "trajectory_coverage_hash": True,
        "trajectory_sidecar_exact_training_keys": True,
        "fold_label_embargo_rechecked": True,
        "corrected_c0_prediction_reconstruction": True,
        "complete_parent_held_out_key_consumption": False,
        "deterministic_feature_gzip_contracts": all(
            station_contract["features"].get("deterministic_gzip_mtime") == 0
            for station_contract in feature_manifest["stations"].values()
        ),
        "two_pass_real_data_determinism": True,
    }

    for station in sorted(config["stations"]):
        side = feature_manifest["stations"][station]["features"]
        rows = load_station_rows(
            corrected=corrected,
            location_config=location_config,
            station=station,
            sidecar_contract=side,
            all_feature_names=all_names,
        )
        timezone_name = location_config["stations"][station]["timezone"]
        station_folds = sorted(
            [value for key, value in location_fold_map.items() if key[0] == station],
            key=lambda row: int(row["fold_id"]),
        )
        for fold in station_folds:
            fold_id = int(fold["fold_id"])
            width_fold = width_fold_map[(station, fold_id)]
            training_rows = select(rows, fold["train_dates"])
            calibration_rows = select(rows, fold["calibration_dates"])
            test_rows = select(rows, fold["test_dates"])
            if not training_rows or not calibration_rows or not test_rows:
                raise TrajectoryModelError("empty frozen partition")
            partitions = [
                set(fold[name])
                for name in ("train_dates", "calibration_dates", "embargo_dates", "test_dates")
            ]
            if any(
                partitions[left] & partitions[right]
                for left in range(len(partitions))
                for right in range(left + 1, len(partitions))
            ):
                raise TrajectoryModelError("frozen fold dates overlap")
            if not (
                max(partitions[0]) < min(partitions[1])
                < max(partitions[1]) < min(partitions[2])
                < max(partitions[2]) < min(partitions[3])
            ):
                raise TrajectoryModelError("frozen fold chronology changed")
            first_test = min(V5.parse_utc(row["time"]) for row in test_rows)
            if any(
                V5.parse_utc(row["label_available"]) > first_test
                for row in [*training_rows, *calibration_rows]
            ):
                raise TrajectoryModelError("train/cal label unavailable by test start")
            train_values, train_c0_corr, train_c0_loc = c0_state(training_rows, fold)
            cal_values, cal_c0_corr, cal_c0_loc = c0_state(calibration_rows, fold)
            test_values, test_c0_corr, test_c0_loc = c0_state(test_rows, fold)
            cal_c0_scale = frozen_conditional_scale(
                calibration_rows, cal_c0_corr, width_fold, timezone_name, width_config
            )
            test_c0_scale = frozen_conditional_scale(
                test_rows, test_c0_corr, width_fold, timezone_name, width_config
            )
            fixed_scale = float(fold["v5_scale_f"])
            test_target = V5.target_survival(test_values["labels"], grid)
            c0_primary_probability = WIDTH.logistic_rows(test_c0_loc, grid, test_c0_scale)
            c0_primary_score = V5.crps_rows(test_target, c0_primary_probability)
            c0_fixed_probability = V5.logistic(test_c0_loc, grid, fixed_scale)
            c0_fixed_score = V5.crps_rows(test_target, c0_fixed_probability)

            for index, row in enumerate(test_rows):
                key = (station, row["time"])
                frozen = width_predictions.get(key)
                loc_frozen = location_predictions.get(key)
                if frozen is None or loc_frozen is None or key in parent_seen:
                    raise TrajectoryModelError("corrected parent test coverage mismatch")
                parent_seen.add(key)
                if int(frozen["fold_id"]) != fold_id or int(loc_frozen["fold_id"]) != fold_id:
                    raise TrajectoryModelError("corrected parent fold assignment changed")
                if not math.isclose(float(frozen["frozen_v5_location_f"]), test_c0_loc[index], abs_tol=5e-8):
                    raise TrajectoryModelError("C0 location reconstruction mismatch")
                if not math.isclose(float(frozen["conditional_scale_f"]), test_c0_scale[index], abs_tol=5e-8):
                    raise TrajectoryModelError("C0 conditional scale reconstruction mismatch")
                if not math.isclose(float(frozen["fixed_v5_scale_f"]), fixed_scale, abs_tol=5e-8):
                    raise TrajectoryModelError("C0 fixed scale changed")
                stored_cond = decode_vector(frozen["conditional_width_survival"], len(grid), "C0 conditional")
                stored_fixed = decode_vector(frozen["fixed_v5_survival"], len(grid), "C0 fixed")
                if not np.allclose(stored_cond, c0_primary_probability[index], atol=5e-10, rtol=0.0):
                    raise TrajectoryModelError("C0 conditional probability reconstruction mismatch")
                if not np.allclose(stored_fixed, c0_fixed_probability[index], atol=5e-10, rtol=0.0):
                    raise TrajectoryModelError("C0 fixed probability reconstruction mismatch")

            selected: dict[str, Any] = {}
            arm_test: dict[str, Any] = {}
            for arm in ("T", "R", "TR"):
                names = families[arm]
                model, calibration_score = choose_incremental_model(
                    training_rows=training_rows,
                    calibration_rows=calibration_rows,
                    training_c0_location=train_c0_loc,
                    calibration_c0_location=cal_c0_loc,
                    calibration_maximum=cal_values["maximum"],
                    calibration_scale=cal_c0_scale,
                    names=names,
                    alphas=alphas,
                    grid=grid,
                    clip_f=clip_f,
                )
                cal_raw = V5.predict_ridge(arm_matrix(calibration_rows, names), model)
                cal_delta, cal_location = candidate_location(
                    cal_c0_loc, cal_values["maximum"], cal_raw, clip_f
                )
                test_raw = V5.predict_ridge(arm_matrix(test_rows, names), model)
                test_delta, test_location = candidate_location(
                    test_c0_loc, test_values["maximum"], test_raw, clip_f
                )
                primary_probability = WIDTH.logistic_rows(test_location, grid, test_c0_scale)
                fixed_probability = V5.logistic(test_location, grid, fixed_scale)
                primary_score = V5.crps_rows(test_target, primary_probability)
                fixed_score = V5.crps_rows(test_target, fixed_probability)

                loo_delta, loo_location = leave_one_date_out_centers(
                    training_rows=training_rows,
                    training_c0_location=train_c0_loc,
                    names=names,
                    alpha=float(model["alpha"]),
                    clip_f=clip_f,
                )
                width_model, width_multiplier, width_calibration_score = fit_candidate_width(
                    training_rows=training_rows,
                    calibration_rows=calibration_rows,
                    training_loo_delta=loo_delta,
                    training_loo_location=loo_location,
                    calibration_delta=cal_delta,
                    calibration_location=cal_location,
                    timezone_name=timezone_name,
                    config=config,
                    grid=grid,
                )
                candidate_scale = candidate_width_scale(
                    rows=test_rows,
                    delta=test_delta,
                    model=width_model,
                    multiplier=width_multiplier,
                    timezone_name=timezone_name,
                    config=config,
                )
                candidate_width_probability = WIDTH.logistic_rows(test_location, grid, candidate_scale)
                candidate_width_score = V5.crps_rows(test_target, candidate_width_probability)
                selected[arm] = {
                    "feature_names": names,
                    "incremental_model": json_model(model),
                    "calibration_primary_crps_degf": calibration_score,
                    "candidate_width_model": json_model(width_model),
                    "candidate_width_multiplier": width_multiplier,
                    "candidate_width_calibration_crps_degf": width_calibration_score,
                }
                arm_test[arm] = {
                    "delta": test_delta,
                    "location": test_location,
                    "primary_probability": primary_probability,
                    "primary_score": primary_score,
                    "fixed_score": fixed_score,
                    "candidate_width_scale": candidate_scale,
                    "candidate_width_score": candidate_width_score,
                }

            for index, row in enumerate(test_rows):
                output: dict[str, Any] = {
                    "station": station,
                    "fold_id": fold_id,
                    "event_local_date": row["date"],
                    "decision_time_utc": row["time"],
                    "label_max_temp_f": f"{row['label']:.6f}",
                    "max_temp_so_far_f": f"{row['maximum']:.6f}",
                    "c0_location_f": f"{test_c0_loc[index]:.10f}",
                    "c0_conditional_scale_f": f"{test_c0_scale[index]:.10f}",
                    "c0_fixed_scale_f": f"{fixed_scale:.10f}",
                    "c0_primary_crps": f"{c0_primary_score[index]:.12f}",
                    "c0_fixed_crps": f"{c0_fixed_score[index]:.12f}",
                    "c0_abs_error_f": f"{abs(row['label']-test_c0_loc[index]):.12f}",
                    "c0_coverage50": f"{central_covered(row['label'],test_c0_loc[index],test_c0_scale[index],0.5):.1f}",
                    "c0_coverage90": f"{central_covered(row['label'],test_c0_loc[index],test_c0_scale[index],0.9):.1f}",
                    "c0_survival_bias": f"{float(np.mean(c0_primary_probability[index]-test_target[index])):.12f}",
                    "decision_progress_fraction": f"{progress(row, timezone_name):.10f}",
                    "decision_local_hm": V5.parse_utc(row["time"]).astimezone(ZoneInfo(timezone_name)).strftime("%H:%M"),
                    "trajectory_present": str(
                        1 - int(row["trajectory"]["is_missing_trajectory_family"])
                    ),
                    "forecast_relative_present": str(
                        1 - int(row["trajectory"]["is_missing_forecast_relative_family"])
                    ),
                }
                for arm in ("T", "R", "TR"):
                    arm_result = arm_test[arm]
                    location = float(arm_result["location"][index])
                    output.update(
                        {
                            f"{arm}_delta_f": f"{arm_result['delta'][index]:.10f}",
                            f"{arm}_location_f": f"{location:.10f}",
                            f"{arm}_primary_crps": f"{arm_result['primary_score'][index]:.12f}",
                            f"{arm}_fixed_crps": f"{arm_result['fixed_score'][index]:.12f}",
                            f"{arm}_candidate_width_scale_f": f"{arm_result['candidate_width_scale'][index]:.10f}",
                            f"{arm}_candidate_width_crps": f"{arm_result['candidate_width_score'][index]:.12f}",
                            f"{arm}_abs_error_f": f"{abs(row['label']-location):.12f}",
                            f"{arm}_coverage50": f"{central_covered(row['label'],location,test_c0_scale[index],0.5):.1f}",
                            f"{arm}_coverage90": f"{central_covered(row['label'],location,test_c0_scale[index],0.9):.1f}",
                            f"{arm}_survival_bias": f"{float(np.mean(arm_result['primary_probability'][index]-test_target[index])):.12f}",
                        }
                    )
                output_rows.append(output)
                by_station[station].append(output)
            output_folds.append(
                {
                    "station": station,
                    "fold_id": fold_id,
                    "train_dates": fold["train_dates"],
                    "calibration_dates": fold["calibration_dates"],
                    "embargo_dates": fold["embargo_dates"],
                    "test_dates": fold["test_dates"],
                    "c0_parent_location_model": fold["ridge_model"],
                    "c0_parent_fixed_scale_f": fixed_scale,
                    "c0_parent_width_model": width_fold["width_model"],
                    "c0_parent_width_multiplier": width_fold["calibration_multiplier"],
                    "arms": selected,
                }
            )

    if parent_seen != set(width_predictions):
        raise TrajectoryModelError("not every corrected held-out C0 prediction was consumed")
    lineage_checks["complete_parent_held_out_key_consumption"] = True

    bootstrap_rule = config["evaluation"]["bootstrap"]
    seed = int(bootstrap_rule["seed"])
    resamples = int(bootstrap_rule["resamples"])
    station_metrics: dict[str, Any] = {}
    pooled_daily: dict[str, dict[str, list[float]]] = {
        arm: defaultdict(list) for arm in ("T", "R", "TR")
    }
    pooled_mae_daily: dict[str, dict[str, list[float]]] = {
        arm: defaultdict(list) for arm in ("T", "R", "TR")
    }
    pooled_coverage_daily: dict[str, dict[str, dict[str, list[float]]]] = {
        arm: {"50": defaultdict(list), "90": defaultdict(list)} for arm in ("T", "R", "TR")
    }
    c0_mae_station: dict[str, list[float]] = {}
    c0_coverage_station: dict[str, dict[str, list[float]]] = {}

    for station, rows in sorted(by_station.items()):
        c0_date_crps = date_means(rows, "c0_primary_crps")
        c0_date_mae = date_means(rows, "c0_abs_error_f")
        c0_cov50 = date_means(rows, "c0_coverage50")
        c0_cov90 = date_means(rows, "c0_coverage90")
        c0_bias = date_means(rows, "c0_survival_bias")
        c0_mae_station[station] = list(c0_date_mae.values())
        c0_coverage_station[station] = {"50": list(c0_cov50.values()), "90": list(c0_cov90.values())}
        arms_payload: dict[str, Any] = {}
        for arm in ("T", "R", "TR"):
            arm_date_crps = date_means(rows, f"{arm}_primary_crps")
            arm_date_mae = date_means(rows, f"{arm}_abs_error_f")
            arm_cov50 = date_means(rows, f"{arm}_coverage50")
            arm_cov90 = date_means(rows, f"{arm}_coverage90")
            arm_bias = date_means(rows, f"{arm}_survival_bias")
            differences = [arm_date_crps[date] - c0_date_crps[date] for date in sorted(c0_date_crps)]
            mae_differences = [arm_date_mae[date] - c0_date_mae[date] for date in sorted(c0_date_mae)]
            for value in differences:
                pooled_daily[arm][station].append(value)
            for value in mae_differences:
                pooled_mae_daily[arm][station].append(value)
            for value in arm_cov50.values():
                pooled_coverage_daily[arm]["50"][station].append(value)
            for value in arm_cov90.values():
                pooled_coverage_daily[arm]["90"][station].append(value)
            bands: dict[str, list[float]] = defaultdict(list)
            for row in rows:
                p = float(row["decision_progress_fraction"])
                band = "early" if p < 1 / 3 else "mid" if p < 2 / 3 else "late"
                bands[band].append(float(row[f"{arm}_primary_crps"]) - float(row["c0_primary_crps"]))
            arm_fixed_dates = date_means(rows, f"{arm}_fixed_crps")
            c0_fixed_dates = date_means(rows, "c0_fixed_crps")
            arm_candidate_width_dates = date_means(rows, f"{arm}_candidate_width_crps")
            fixed_diff = float(
                np.mean(
                    [arm_fixed_dates[date] - c0_fixed_dates[date] for date in sorted(c0_fixed_dates)]
                )
            )
            cand_width_diff = float(
                np.mean(
                    [
                        arm_candidate_width_dates[date] - c0_date_crps[date]
                        for date in sorted(c0_date_crps)
                    ]
                )
            )
            station_seed = seed + int(hashlib.sha256(f"{station}:{arm}".encode()).hexdigest()[:8], 16)
            arms_payload[arm] = {
                "held_out_dates": len(differences),
                "held_out_decisions": len(rows),
                "equal_date_primary_crps_degf": float(
                    np.mean(list(arm_date_crps.values()))
                ),
                "equal_date_primary_minus_c0_crps_degf": float(np.mean(differences)),
                "date_bootstrap_95pct_ci": station_bootstrap(differences, station_seed, resamples),
                "equal_date_center_mae_f": float(np.mean(list(arm_date_mae.values()))),
                "equal_date_center_mae_difference_f": float(np.mean(mae_differences)),
                "equal_date_fixed_width_minus_c0_crps_degf": fixed_diff,
                "equal_date_candidate_width_minus_c0_primary_crps_degf": cand_width_diff,
                "coverage50": float(np.mean(list(arm_cov50.values()))),
                "coverage90": float(np.mean(list(arm_cov90.values()))),
                "mean_survival_bias": float(np.mean(list(arm_bias.values()))),
                "mean_survival_bias_minus_c0": float(
                    np.mean(
                        [arm_bias[date] - c0_bias[date] for date in sorted(c0_bias)]
                    )
                ),
                "time_bands": {
                    band: {"decisions": len(values), "mean_primary_difference_degf": float(np.mean(values))}
                    for band, values in sorted(bands.items())
                },
            }
        station_metrics[station] = {
            "c0_equal_date_crps_degf": float(np.mean(list(c0_date_crps.values()))),
            "c0_equal_date_center_mae_f": float(np.mean(list(c0_date_mae.values()))),
            "c0_coverage50": float(np.mean(list(c0_cov50.values()))),
            "c0_coverage90": float(np.mean(list(c0_cov90.values()))),
            "c0_mean_survival_bias": float(np.mean(list(c0_bias.values()))),
            "held_out_feature_coverage_by_local_time": {
                hm: {
                    "decisions": len(values),
                    "trajectory_present_fraction": float(
                        np.mean([float(row["trajectory_present"]) for row in values])
                    ),
                    "forecast_relative_present_fraction": float(
                        np.mean([float(row["forecast_relative_present"]) for row in values])
                    ),
                }
                for hm, values in sorted(
                    {
                        hm: [row for row in rows if row["decision_local_hm"] == hm]
                        for hm in sorted({row["decision_local_hm"] for row in rows})
                    }.items()
                )
            },
            "arms": arms_payload,
        }

    pooled_arms: dict[str, Any] = {}
    for arm in ("T", "R", "TR"):
        diff_values = {station: list(values) for station, values in pooled_daily[arm].items()}
        pooled_point, pooled_ci = pooled_bootstrap(diff_values, seed, resamples)
        mae_point = float(np.mean([np.mean(values) for values in pooled_mae_daily[arm].values()]))
        coverage_metrics: dict[str, Any] = {}
        for level, nominal in (("50", 0.5), ("90", 0.9)):
            arm_cov = float(
                np.mean(
                    [np.mean(values) for values in pooled_coverage_daily[arm][level].values()]
                )
            )
            c0_cov = float(
                np.mean([np.mean(c0_coverage_station[station][level]) for station in sorted(c0_coverage_station)])
            )
            coverage_metrics[level] = {
                "c0": c0_cov,
                "candidate": arm_cov,
                "absolute_error_worsening": abs(arm_cov - nominal) - abs(c0_cov - nominal),
            }
        leave_one_out = {
            station: float(
                np.mean(
                    [
                        np.mean(values)
                        for other, values in diff_values.items()
                        if other != station
                    ]
                )
            )
            for station in sorted(diff_values)
        }
        pooled_arms[arm] = {
            "primary_minus_c0_equal_station_mean_date_crps_degf": pooled_point,
            "station_stratified_date_bootstrap_95pct_ci": pooled_ci,
            "equal_station_center_mae_difference_f": mae_point,
            "station_point_improvements": int(
                sum(station_metrics[station]["arms"][arm]["equal_date_primary_minus_c0_crps_degf"] < 0 for station in station_metrics)
            ),
            "maximum_station_point_degradation_crps_degf": float(
                max(station_metrics[station]["arms"][arm]["equal_date_primary_minus_c0_crps_degf"] for station in station_metrics)
            ),
            "leave_one_station_out": leave_one_out,
            "coverage": coverage_metrics,
        }

    tr = pooled_arms["TR"]
    gate = config["evaluation"]["advance_gate"]
    trajectory_coverage = float(
        feature_coverage["overall"]["trajectory_complete_fraction"]
    )
    gate_checks = {
        "difference_negative": tr["primary_minus_c0_equal_station_mean_date_crps_degf"] < 0,
        "ci_upper_below_zero": tr["station_stratified_date_bootstrap_95pct_ci"][1] < 0,
        "minimum_absolute_crps_improvement": -tr["primary_minus_c0_equal_station_mean_date_crps_degf"] >= float(gate["minimum_absolute_crps_improvement_f"]),
        "minimum_station_point_improvements": tr["station_point_improvements"] >= int(gate["minimum_station_point_improvements"]),
        "maximum_station_point_degradation": tr["maximum_station_point_degradation_crps_degf"] <= float(gate["maximum_station_point_degradation_crps_f"]),
        "maximum_center_mae_worsening": tr["equal_station_center_mae_difference_f"] <= float(gate["maximum_center_mae_worsening_f"]),
        "coverage50_error_worsening": tr["coverage"]["50"]["absolute_error_worsening"] <= float(gate["maximum_coverage_error_worsening_probability"]),
        "coverage90_error_worsening": tr["coverage"]["90"]["absolute_error_worsening"] <= float(gate["maximum_coverage_error_worsening_probability"]),
        "minimum_overall_trajectory_coverage": trajectory_coverage >= float(gate["minimum_overall_trajectory_coverage"]),
        "causal_lineage_identity_gates": all(lineage_checks.values()),
    }
    passes = all(gate_checks.values())
    verdict = "PASS_TR_RETROSPECTIVE_ENGINEERING_GATE" if passes else "NO_GO_TR_RETROSPECTIVE_ENGINEERING_GATE"

    report_root = ROOT / config["outputs"]["report_root"]
    report_root.mkdir(parents=True, exist_ok=True)
    prediction_path = report_root / "oof_predictions.csv.gz"
    folds_path = report_root / "folds.json"
    metrics_path = report_root / "metrics.json"
    write_predictions(prediction_path, output_rows)
    folds_path.write_bytes(canonical(output_folds))
    feature_influence: dict[str, Any] = {}
    for arm in ("T", "R", "TR"):
        by_feature: dict[str, list[float]] = defaultdict(list)
        for fold in output_folds:
            model = fold["arms"][arm]["incremental_model"]
            for name, coefficient in zip(
                fold["arms"][arm]["feature_names"], model["coefficients"], strict=True
            ):
                by_feature[name].append(float(coefficient))
        feature_influence[arm] = {
            name: {
                "fold_count": len(values),
                "mean_standardized_coefficient": float(np.mean(values)),
                "mean_absolute_standardized_coefficient": float(np.mean(np.abs(values))),
                "max_absolute_standardized_coefficient": float(np.max(np.abs(values))),
            }
            for name, values in sorted(by_feature.items())
        }

    metrics = {
        "schema_version": 1,
        "verdict": verdict,
        "primary_arm": "TR",
        "claim_scope": "retrospective_weather_feature_engineering_only_no_market_edge_or_production_claim",
        "primary": tr,
        "pooled_arms": pooled_arms,
        "stations": station_metrics,
        "trajectory_coverage": feature_coverage,
        "feature_influence": feature_influence,
        "lineage_identity_checks": lineage_checks,
        "gate_checks": gate_checks,
    }
    metrics_path.write_bytes(canonical(metrics))
    manifest = {
        "schema_version": 1,
        "experiment_id": config["experiment_id"],
        "verdict": verdict,
        "config_sha256": digest(config_path),
        "frozen_lock_sha256": digest(FROZEN_LOCK),
        "program_sha256": digest(Path(__file__)),
        "feature_manifest_sha256": digest(FEATURE_MANIFEST),
        "feature_coverage_sha256": digest(FEATURE_COVERAGE),
        "determinism_baseline_sha256": digest(DETERMINISM_BASELINE),
        "determinism_validation_sha256": digest(DETERMINISM_VALIDATION),
        "corrected_parent_artifacts": lock["corrected_parent_artifacts"],
        "parent_predictions_reconstructed": len(parent_seen),
        "market_prices_payouts_or_trades_used": False,
        "lav_used": False,
        "c0_refit_or_retuned": False,
        "artifacts": {
            "predictions": {"path": prediction_path.relative_to(ROOT).as_posix(), "rows": len(output_rows), "bytes": prediction_path.stat().st_size, "sha256": digest(prediction_path), "deterministic_gzip_mtime": 0},
            "folds": {"path": folds_path.relative_to(ROOT).as_posix(), "bytes": folds_path.stat().st_size, "sha256": digest(folds_path)},
            "metrics": {"path": metrics_path.relative_to(ROOT).as_posix(), "bytes": metrics_path.stat().st_size, "sha256": digest(metrics_path)},
        },
    }
    manifest_path = report_root / "model_manifest.json"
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
        TrajectoryModelError,
        V5.OperatorResidualV5Error,
        WIDTH.ConditionalWidthError,
    ) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(f"{result['verdict']}: {result['artifacts']['predictions']['rows']} held-out decisions")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
