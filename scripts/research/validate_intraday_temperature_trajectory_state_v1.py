"""Independently reconstruct and validate the frozen trajectory-state experiment."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import importlib.util
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs/intraday_temperature_trajectory_state_v1.json"
LOCK_PATH = ROOT / "reports/research/intraday_temperature_trajectory_state_v1/FROZEN_LOCK.json"
REPORT_ROOT = ROOT / "reports/research/intraday_temperature_trajectory_state_v1"
DETERMINISM_BASELINE = REPORT_ROOT / "DETERMINISM_BASELINE.json"
DETERMINISM_VALIDATION = REPORT_ROOT / "DETERMINISM_VALIDATION.json"
DETERMINISM_PROGRAM = ROOT / "scripts/research/audit_intraday_temperature_trajectory_determinism_v1.py"
V5_PROGRAM = ROOT / "scripts/research/train_intraday_probability_model_v5_operator_residual.py"
WIDTH_PROGRAM = ROOT / "scripts/research/train_intraday_probability_model_v5_conditional_width.py"
TRAINER_PROGRAM = ROOT / "scripts/research/train_intraday_temperature_trajectory_state_v1.py"
FEATURE_PROGRAM = ROOT / "scripts/research/build_intraday_temperature_trajectory_state_v1.py"


def _import(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


V5 = _import(V5_PROGRAM, "trajectory_validation_v5")
WIDTH = _import(WIDTH_PROGRAM, "trajectory_validation_width")


class TrajectoryValidationError(RuntimeError):
    """Raised when independent reconstruction differs from committed artifacts."""


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def close(actual: float, expected: float, label: str, tolerance: float = 5e-8) -> None:
    if not math.isclose(float(actual), float(expected), rel_tol=0.0, abs_tol=tolerance):
        raise TrajectoryValidationError(f"{label} mismatch: {actual} != {expected}")


def verify_contract(root: Path, contract: dict[str, Any], label: str) -> Path:
    path = root / contract["path"]
    if (
        not path.is_file()
        or path.stat().st_size != int(contract["bytes"])
        or digest(path) != contract["sha256"]
    ):
        raise TrajectoryValidationError(f"{label} identity mismatch")
    return path


def num(row: dict[str, str], name: str) -> float:
    text = row.get(name, "").strip()
    if not text:
        return float("nan")
    try:
        value = float(text)
    except ValueError as exc:
        raise TrajectoryValidationError(f"invalid {name}") from exc
    return value if math.isfinite(value) else float("nan")


def vector(value: str, size: int, label: str) -> np.ndarray:
    try:
        result = np.asarray([float(item) for item in value.split("|")], dtype=float)
    except ValueError as exc:
        raise TrajectoryValidationError(f"invalid {label} vector") from exc
    if (
        len(result) != size
        or not np.all(np.isfinite(result))
        or np.any(result < 0.0)
        or np.any(result > 1.0)
        or np.any(np.diff(result) > 1e-10)
    ):
        raise TrajectoryValidationError(f"invalid {label} survival vector")
    return result


def feature_names(config: dict[str, Any]) -> dict[str, list[str]]:
    t = list(config["trajectory_features"])
    r = list(config["forecast_relative_features"])
    c = list(config["control_features"])
    return {"T": t + c, "R": r + c, "TR": t + r + c}


def load_sidecar(path: Path, names: list[str]) -> dict[tuple[str, str], dict[str, str]]:
    result: dict[tuple[str, str], dict[str, str]] = {}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        required = {"station", "event_local_date", "decision_time_utc", *names}
        if reader.fieldnames is None or not required.issubset(set(reader.fieldnames)):
            raise TrajectoryValidationError("feature sidecar schema mismatch")
        for row in reader:
            key = (row["event_local_date"], row["decision_time_utc"])
            if key in result:
                raise TrajectoryValidationError("duplicate feature sidecar key")
            result[key] = row
    return result


def load_rows(
    *,
    corrected: Path,
    location_config: dict[str, Any],
    feature_manifest: dict[str, Any],
    station: str,
    names: list[str],
) -> list[dict[str, Any]]:
    contract = location_config["stations"][station]
    source = corrected / contract["path"]
    if source.stat().st_size != int(contract["bytes"]) or digest(source) != contract["sha256"]:
        raise TrajectoryValidationError("corrected training view identity mismatch")
    side_contract = feature_manifest["stations"][station]["features"]
    side_path = ROOT / side_contract["path"]
    if side_path.stat().st_size != int(side_contract["bytes"]) or digest(side_path) != side_contract["sha256"]:
        raise TrajectoryValidationError("feature sidecar identity mismatch")
    side = load_sidecar(side_path, names)
    result: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    with gzip.open(source, "rt", encoding="utf-8", newline="") as handle:
        for raw in csv.DictReader(handle):
            key = (raw["event_local_date"], raw["decision_time_utc"])
            if key in seen or key not in side:
                raise TrajectoryValidationError("training/feature key mismatch")
            seen.add(key)
            label = num(raw, "label_max_temp_f")
            maximum = num(raw, "max_temp_so_far_f")
            consensus = num(raw, "consensus_remaining_max_f")
            if V5.parse_utc(raw["label_available_at_utc"]) <= V5.parse_utc(raw["decision_time_utc"]):
                raise TrajectoryValidationError("outcome available by decision")
            result.append(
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
                    "trajectory": {name: num(side[key], name) for name in names},
                }
            )
    if set(side) != seen:
        raise TrajectoryValidationError("feature sidecar contains nontraining decisions")
    return result


def select(rows: list[dict[str, Any]], dates: list[str]) -> list[dict[str, Any]]:
    wanted = set(dates)
    return [row for row in rows if row["date"] in wanted]


def arrays(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "features": np.asarray([row["features"] for row in rows], dtype=float),
        "labels": np.asarray([row["label"] for row in rows], dtype=float),
        "maximum": np.asarray([row["maximum"] for row in rows], dtype=float),
        "base": np.asarray([row["base"] for row in rows], dtype=float),
        "dates": [row["date"] for row in rows],
    }


def extra_matrix(rows: list[dict[str, Any]], names: list[str]) -> np.ndarray:
    return np.asarray([[row["trajectory"][name] for name in names] for row in rows], dtype=float)


def c0(rows: list[dict[str, Any]], fold: dict[str, Any]) -> tuple[dict[str, Any], np.ndarray, np.ndarray]:
    values = arrays(rows)
    correction = np.clip(V5.predict_ridge(values["features"], fold["ridge_model"]), -8.0, 8.0)
    location = V5.candidate_location(values, correction)
    return values, correction, location


def conditional_scale(
    rows: list[dict[str, Any]],
    correction: np.ndarray,
    width_fold: dict[str, Any],
    timezone_name: str,
    width_config: dict[str, Any],
) -> np.ndarray:
    rule = width_config["conditional_width"]
    matrix = WIDTH.width_features(rows, correction, timezone_name)
    return WIDTH.predict_scale(
        matrix,
        width_fold["width_model"],
        float(width_fold["calibration_multiplier"]),
        float(rule["minimum_scale_f"]),
        float(rule["maximum_scale_f"]),
    )


def candidate(c0_location: np.ndarray, maximum: np.ndarray, raw: np.ndarray, clip_f: float):
    delta = np.clip(raw, -clip_f, clip_f)
    return delta, np.maximum(maximum, c0_location + delta)


def compare_model(actual: dict[str, Any], expected: dict[str, Any], label: str) -> None:
    close(actual["alpha"], expected["alpha"], f"{label} alpha", 1e-12)
    close(actual["intercept"], expected["intercept"], f"{label} intercept", 1e-10)
    for name in ("medians", "means", "scales", "coefficients"):
        if not np.allclose(
            np.asarray(actual[name], dtype=float),
            np.asarray(expected[name], dtype=float),
            atol=1e-10,
            rtol=0.0,
        ):
            raise TrajectoryValidationError(f"{label} {name} mismatch")


def select_incremental(
    train_rows: list[dict[str, Any]],
    cal_rows: list[dict[str, Any]],
    train_c0: np.ndarray,
    cal_c0: np.ndarray,
    cal_max: np.ndarray,
    cal_scale: np.ndarray,
    names: list[str],
    alphas: list[float],
    grid: np.ndarray,
    clip_f: float,
) -> tuple[dict[str, Any], float]:
    train_x = extra_matrix(train_rows, names)
    cal_x = extra_matrix(cal_rows, names)
    target = np.asarray([row["label"] for row in train_rows]) - train_c0
    cal_labels = np.asarray([row["label"] for row in cal_rows])
    survival = V5.target_survival(cal_labels, grid)
    choices = []
    for alpha in alphas:
        model = V5.fit_ridge(train_x, target, [row["date"] for row in train_rows], alpha)
        _delta, location = candidate(
            cal_c0, cal_max, V5.predict_ridge(cal_x, model), clip_f
        )
        score = V5.equal_date_mean(
            V5.crps_rows(survival, WIDTH.logistic_rows(location, grid, cal_scale)),
            [row["date"] for row in cal_rows],
        )
        choices.append((float(score), -alpha, model))
    score, _negative_alpha, model = min(choices, key=lambda item: item[:2])
    return model, score


def arm_width_matrix(rows: list[dict[str, Any]], delta: np.ndarray, timezone_name: str) -> np.ndarray:
    matrix = []
    for row, correction in zip(rows, delta, strict=True):
        parent = row["features"]
        flags = parent[17:21]
        matrix.append(
            [
                WIDTH.progress(row["time"], timezone_name),
                max(0.0, row["consensus"] - row["maximum"]),
                parent[3],
                parent[13],
                float(sum(flags)) if all(math.isfinite(item) for item in flags) else float("nan"),
                abs(float(correction)),
            ]
        )
    return np.asarray(matrix, dtype=float)


def loo_centers(
    train_rows: list[dict[str, Any]],
    train_c0: np.ndarray,
    names: list[str],
    alpha: float,
    clip_f: float,
) -> tuple[np.ndarray, np.ndarray]:
    x = extra_matrix(train_rows, names)
    labels = np.asarray([row["label"] for row in train_rows])
    maximum = np.asarray([row["maximum"] for row in train_rows])
    dates = [row["date"] for row in train_rows]
    target = labels - train_c0
    delta = np.empty(len(train_rows))
    for omitted in sorted(set(dates)):
        fit_mask = np.asarray([date != omitted for date in dates])
        pred_mask = ~fit_mask
        model = V5.fit_ridge(
            x[fit_mask],
            target[fit_mask],
            [date for date in dates if date != omitted],
            alpha,
        )
        delta[pred_mask] = np.clip(V5.predict_ridge(x[pred_mask], model), -clip_f, clip_f)
    return delta, np.maximum(maximum, train_c0 + delta)


def multiplier_values(rule: dict[str, Any]) -> list[float]:
    start, end, step = [float(rule[key]) for key in ("start", "end", "step")]
    return [
        round(start + index * step, 10)
        for index in range(int(round((end - start) / step)) + 1)
    ]


def select_width(
    train_rows: list[dict[str, Any]],
    cal_rows: list[dict[str, Any]],
    loo_delta: np.ndarray,
    loo_location: np.ndarray,
    cal_delta: np.ndarray,
    cal_location: np.ndarray,
    timezone_name: str,
    config: dict[str, Any],
    grid: np.ndarray,
) -> tuple[dict[str, Any], float, float]:
    rule = config["model"]["conditional_width"]
    train_x = arm_width_matrix(train_rows, loo_delta, timezone_name)
    cal_x = arm_width_matrix(cal_rows, cal_delta, timezone_name)
    train_labels = np.asarray([row["label"] for row in train_rows])
    cal_labels = np.asarray([row["label"] for row in cal_rows])
    target = np.log(np.abs(train_labels - loo_location) + 0.5)
    survival = V5.target_survival(cal_labels, grid)
    choices = []
    for alpha in [float(value) for value in rule["ridge_alphas"]]:
        model = V5.fit_ridge(train_x, target, [row["date"] for row in train_rows], alpha)
        for multiplier in multiplier_values(rule["multiplier_grid"]):
            scale = WIDTH.predict_scale(
                cal_x,
                model,
                multiplier,
                float(rule["minimum_scale_f"]),
                float(rule["maximum_scale_f"]),
            )
            score = V5.equal_date_mean(
                V5.crps_rows(survival, WIDTH.logistic_rows(cal_location, grid, scale)),
                [row["date"] for row in cal_rows],
            )
            choices.append((float(score), -alpha, multiplier, model))
    score, _negative_alpha, multiplier, model = min(choices, key=lambda item: item[:3])
    return model, float(multiplier), float(score)


def width_scale(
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


def date_values(rows: list[dict[str, str]], values: list[float]) -> list[float]:
    grouped: dict[str, list[float]] = defaultdict(list)
    for row, value in zip(rows, values, strict=True):
        grouped[row["event_local_date"]].append(float(value))
    return [float(np.mean(grouped[date])) for date in sorted(grouped)]


def pooled_bootstrap(station_values: dict[str, list[float]], seed: int, count: int):
    stations = sorted(station_values)
    arrays = {station: np.asarray(station_values[station]) for station in stations}
    point = float(np.mean([np.mean(arrays[station]) for station in stations]))
    rng = np.random.default_rng(seed)
    draws = np.empty(count)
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


def covered(label: float, location: float, scale: float, level: float) -> float:
    lower_q = (1.0 - level) / 2.0
    upper_q = 1.0 - lower_q
    lower = location + scale * math.log(lower_q / (1.0 - lower_q))
    upper = location + scale * math.log(upper_q / (1.0 - upper_q))
    return float(lower <= label <= upper)


def run(config: dict[str, Any], config_path: Path) -> dict[str, Any]:
    lock = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    if digest(config_path) != lock["config_sha256"]:
        raise TrajectoryValidationError("config identity mismatch")
    if digest(ROOT / lock["predeclaration_path"]) != lock["predeclaration_sha256"]:
        raise TrajectoryValidationError("predeclaration identity mismatch")
    corrected = (ROOT / config["corrected_worktree"]).resolve()
    parents = {
        name: verify_contract(corrected, contract, name)
        for name, contract in lock["corrected_parent_artifacts"].items()
    }
    location_config = json.loads(parents["location_config"].read_text(encoding="utf-8"))
    width_config = json.loads(parents["width_config"].read_text(encoding="utf-8"))
    if json.loads(parents["location_validation"].read_text(encoding="utf-8")).get("verdict") != "PASS":
        raise TrajectoryValidationError("corrected location validation is not PASS")
    if json.loads(parents["width_validation"].read_text(encoding="utf-8")).get("verdict") != "PASS":
        raise TrajectoryValidationError("corrected width validation is not PASS")
    location_folds = json.loads(parents["location_folds"].read_text(encoding="utf-8"))
    width_folds = json.loads(parents["width_folds"].read_text(encoding="utf-8"))
    location_map = {(row["station"], int(row["fold_id"])): row for row in location_folds}
    width_map = {(row["station"], int(row["fold_id"])): row for row in width_folds}
    parent_width_predictions: dict[tuple[str, str], dict[str, str]] = {}
    with gzip.open(parents["width_predictions"], "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            key = (row["station"], row["decision_time_utc"])
            if key in parent_width_predictions:
                raise TrajectoryValidationError("duplicate corrected width prediction")
            parent_width_predictions[key] = row
    parent_location_predictions: dict[tuple[str, str], dict[str, str]] = {}
    with gzip.open(parents["location_predictions"], "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            key = (row["station"], row["decision_time_utc"])
            if key in parent_location_predictions:
                raise TrajectoryValidationError("duplicate corrected location prediction")
            parent_location_predictions[key] = row
    if set(parent_width_predictions) != set(parent_location_predictions):
        raise TrajectoryValidationError("corrected parent prediction key sets differ")

    feature_manifest_path = REPORT_ROOT / "source_input_manifest.json"
    feature_manifest = json.loads(feature_manifest_path.read_text(encoding="utf-8"))
    if feature_manifest.get("config_sha256") != digest(config_path):
        raise TrajectoryValidationError("feature manifest/config mismatch")
    if feature_manifest.get("program_sha256") != digest(FEATURE_PROGRAM):
        raise TrajectoryValidationError("feature materializer identity mismatch")
    if feature_manifest.get("corrected_panel_index_sha256") != config["corrected_panel_index"]["sha256"]:
        raise TrajectoryValidationError("feature corrected-panel identity mismatch")
    coverage_path = REPORT_ROOT / "coverage.json"
    coverage_contract = feature_manifest.get("coverage", {})
    if (
        digest(coverage_path) != coverage_contract.get("sha256")
        or coverage_path.stat().st_size != int(coverage_contract.get("bytes", -1))
    ):
        raise TrajectoryValidationError("feature coverage identity mismatch")
    feature_coverage = json.loads(coverage_path.read_text(encoding="utf-8"))
    deterministic_feature_contracts = all(
        station_contract["features"].get("deterministic_gzip_mtime") == 0
        for station_contract in feature_manifest["stations"].values()
    )
    if not deterministic_feature_contracts:
        raise TrajectoryValidationError("feature deterministic-gzip contract failed")
    determinism_contract = lock["implementation_freeze"].get("determinism_audit")
    if determinism_contract is None:
        raise TrajectoryValidationError("frozen determinism-audit identity is missing")
    verify_contract(ROOT, determinism_contract, "determinism audit")
    if not DETERMINISM_BASELINE.is_file() or not DETERMINISM_VALIDATION.is_file():
        raise TrajectoryValidationError("two-pass real-data determinism audit is missing")
    determinism = json.loads(DETERMINISM_VALIDATION.read_text(encoding="utf-8"))
    if (
        determinism.get("verdict") != "PASS"
        or determinism.get("mismatches") != {}
        or int(determinism.get("artifact_count", -1)) != len(config["stations"]) + 2
        or determinism.get("program_sha256") != digest(DETERMINISM_PROGRAM)
        or determinism.get("baseline_sha256") != digest(DETERMINISM_BASELINE)
    ):
        raise TrajectoryValidationError("two-pass real-data determinism audit did not pass")
    validated_artifacts = determinism.get("validated_artifacts", {})
    expected_deterministic_paths = {
        feature_manifest_path.relative_to(ROOT).as_posix(),
        coverage_path.relative_to(ROOT).as_posix(),
        *(
            station_contract["features"]["path"]
            for station_contract in feature_manifest["stations"].values()
        ),
    }
    if set(validated_artifacts) != expected_deterministic_paths:
        raise TrajectoryValidationError("determinism audit artifact universe mismatch")
    for relative_path, contract in validated_artifacts.items():
        path = ROOT / relative_path
        if (
            not path.is_file()
            or path.stat().st_size != int(contract["bytes"])
            or digest(path) != contract["sha256"]
        ):
            raise TrajectoryValidationError("current feature package differs from determinism audit")

    manifest_path = REPORT_ROOT / "model_manifest.json"
    folds_path = REPORT_ROOT / "folds.json"
    metrics_path = REPORT_ROOT / "metrics.json"
    predictions_path = REPORT_ROOT / "oof_predictions.csv.gz"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    folds = json.loads(folds_path.read_text(encoding="utf-8"))
    if manifest["config_sha256"] != digest(config_path) or manifest["program_sha256"] != digest(TRAINER_PROGRAM):
        raise TrajectoryValidationError("trainer/config identity mismatch")
    if manifest["feature_manifest_sha256"] != digest(feature_manifest_path):
        raise TrajectoryValidationError("model/feature manifest identity mismatch")
    for name, path in (("predictions", predictions_path), ("folds", folds_path), ("metrics", metrics_path)):
        contract = manifest["artifacts"][name]
        if digest(path) != contract["sha256"] or path.stat().st_size != int(contract["bytes"]):
            raise TrajectoryValidationError(f"model {name} identity mismatch")

    predictions: dict[tuple[str, int, str, str], dict[str, str]] = {}
    with gzip.open(predictions_path, "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            key = (row["station"], int(row["fold_id"]), row["event_local_date"], row["decision_time_utc"])
            if key in predictions:
                raise TrajectoryValidationError("duplicate model prediction")
            predictions[key] = row
    fold_map = {(row["station"], int(row["fold_id"])): row for row in folds}
    if set(fold_map) != set(location_map) or set(fold_map) != set(width_map):
        raise TrajectoryValidationError("model/parent fold coverage mismatch")

    families = feature_names(config)
    all_names = list(
        dict.fromkeys(
            config["trajectory_features"]
            + config["forecast_relative_features"]
            + config["control_features"]
        )
    )
    grid_rule = config["model"]["threshold_grid"]
    grid = np.arange(
        float(grid_rule["start_f"]),
        float(grid_rule["end_f"]) + 0.5 * float(grid_rule["step_f"]),
        float(grid_rule["step_f"]),
    )
    alphas = [float(value) for value in config["model"]["ridge_alphas"]]
    clip_f = float(config["model"]["residual_correction_clip_f"])
    seen: set[tuple[str, int, str, str]] = set()
    parent_seen: set[tuple[str, str]] = set()
    station_primary: dict[str, dict[str, list[float]]] = {
        station: {arm: [] for arm in ("T", "R", "TR")} for station in config["stations"]
    }
    station_mae: dict[str, dict[str, list[float]]] = {
        station: {arm: [] for arm in ("T", "R", "TR")} for station in config["stations"]
    }
    station_coverage: dict[str, dict[str, dict[str, list[float]]]] = {
        station: {
            "C0": {"50": [], "90": []},
            "TR": {"50": [], "90": []},
        }
        for station in config["stations"]
    }

    for station in sorted(config["stations"]):
        rows = load_rows(
            corrected=corrected,
            location_config=location_config,
            feature_manifest=feature_manifest,
            station=station,
            names=all_names,
        )
        timezone_name = location_config["stations"][station]["timezone"]
        for key in sorted(k for k in location_map if k[0] == station):
            parent_fold = location_map[key]
            parent_width = width_map[key]
            produced_fold = fold_map[key]
            for part in ("train_dates", "calibration_dates", "embargo_dates", "test_dates"):
                if produced_fold[part] != parent_fold[part] or produced_fold[part] != parent_width[part]:
                    raise TrajectoryValidationError("fold partition changed")
            train_rows = select(rows, parent_fold["train_dates"])
            cal_rows = select(rows, parent_fold["calibration_dates"])
            test_rows = select(rows, parent_fold["test_dates"])
            partitions = [
                set(parent_fold[name])
                for name in ("train_dates", "calibration_dates", "embargo_dates", "test_dates")
            ]
            if any(
                partitions[left] & partitions[right]
                for left in range(len(partitions))
                for right in range(left + 1, len(partitions))
            ):
                raise TrajectoryValidationError("fold dates overlap")
            first_test = min(V5.parse_utc(row["time"]) for row in test_rows)
            if any(
                V5.parse_utc(row["label_available"]) > first_test
                for row in [*train_rows, *cal_rows]
            ):
                raise TrajectoryValidationError("train/cal label unavailable by test start")
            train_values, _train_corr, train_c0 = c0(train_rows, parent_fold)
            cal_values, cal_corr, cal_c0 = c0(cal_rows, parent_fold)
            test_values, test_corr, test_c0 = c0(test_rows, parent_fold)
            cal_scale = conditional_scale(cal_rows, cal_corr, parent_width, timezone_name, width_config)
            test_scale = conditional_scale(test_rows, test_corr, parent_width, timezone_name, width_config)
            target = V5.target_survival(test_values["labels"], grid)
            c0_probability = WIDTH.logistic_rows(test_c0, grid, test_scale)
            c0_score = V5.crps_rows(target, c0_probability)

            arm_results: dict[str, Any] = {}
            for arm in ("T", "R", "TR"):
                selected_model, cal_score = select_incremental(
                    train_rows,
                    cal_rows,
                    train_c0,
                    cal_c0,
                    cal_values["maximum"],
                    cal_scale,
                    families[arm],
                    alphas,
                    grid,
                    clip_f,
                )
                stored_arm = produced_fold["arms"][arm]
                if stored_arm["feature_names"] != families[arm]:
                    raise TrajectoryValidationError("arm feature contract changed")
                compare_model(stored_arm["incremental_model"], V5.json_model(selected_model), f"{station} {key[1]} {arm} incremental")
                close(stored_arm["calibration_primary_crps_degf"], cal_score, "incremental calibration score", 1e-10)
                cal_delta, cal_location = candidate(
                    cal_c0,
                    cal_values["maximum"],
                    V5.predict_ridge(extra_matrix(cal_rows, families[arm]), selected_model),
                    clip_f,
                )
                test_delta, test_location = candidate(
                    test_c0,
                    test_values["maximum"],
                    V5.predict_ridge(extra_matrix(test_rows, families[arm]), selected_model),
                    clip_f,
                )
                probability = WIDTH.logistic_rows(test_location, grid, test_scale)
                score = V5.crps_rows(target, probability)
                loo_delta, loo_location = loo_centers(
                    train_rows, train_c0, families[arm], float(selected_model["alpha"]), clip_f
                )
                selected_width, multiplier, width_cal_score = select_width(
                    train_rows,
                    cal_rows,
                    loo_delta,
                    loo_location,
                    cal_delta,
                    cal_location,
                    timezone_name,
                    config,
                    grid,
                )
                compare_model(stored_arm["candidate_width_model"], V5.json_model(selected_width), f"{station} {key[1]} {arm} width")
                close(stored_arm["candidate_width_multiplier"], multiplier, "width multiplier", 1e-12)
                close(stored_arm["candidate_width_calibration_crps_degf"], width_cal_score, "width calibration score", 1e-10)
                candidate_scale = width_scale(
                    test_rows, test_delta, selected_width, multiplier, timezone_name, config
                )
                arm_results[arm] = {
                    "delta": test_delta,
                    "location": test_location,
                    "score": score,
                    "candidate_scale": candidate_scale,
                }

            fold_prediction_rows: list[dict[str, str]] = []
            fold_differences: dict[str, list[float]] = {arm: [] for arm in ("T", "R", "TR")}
            fold_mae_differences: dict[str, list[float]] = {arm: [] for arm in ("T", "R", "TR")}
            fold_c0_cov50: list[float] = []
            fold_c0_cov90: list[float] = []
            fold_tr_cov50: list[float] = []
            fold_tr_cov90: list[float] = []
            for index, source in enumerate(test_rows):
                prediction_key = (station, key[1], source["date"], source["time"])
                if prediction_key in seen or prediction_key not in predictions:
                    raise TrajectoryValidationError("held-out prediction key mismatch")
                seen.add(prediction_key)
                stored = predictions[prediction_key]
                parent_key = (station, source["time"])
                if parent_key in parent_seen or parent_key not in parent_width_predictions:
                    raise TrajectoryValidationError("corrected parent prediction coverage mismatch")
                parent_seen.add(parent_key)
                frozen_width = parent_width_predictions[parent_key]
                frozen_location = parent_location_predictions[parent_key]
                if (
                    int(frozen_width["fold_id"]) != key[1]
                    or int(frozen_location["fold_id"]) != key[1]
                ):
                    raise TrajectoryValidationError("corrected parent fold assignment mismatch")
                close(
                    frozen_width["frozen_v5_location_f"],
                    test_c0[index],
                    "corrected parent C0 location",
                )
                close(
                    frozen_location["v5_location_f"],
                    test_c0[index],
                    "corrected location-parent C0 location",
                )
                close(
                    frozen_width["conditional_scale_f"],
                    test_scale[index],
                    "corrected parent conditional scale",
                )
                close(
                    frozen_width["fixed_v5_scale_f"],
                    float(parent_fold["v5_scale_f"]),
                    "corrected parent fixed scale",
                )
                parent_conditional_probability = WIDTH.logistic_rows(
                    test_c0[index : index + 1],
                    grid,
                    test_scale[index : index + 1],
                )[0]
                parent_fixed_probability = V5.logistic(
                    test_c0[index : index + 1],
                    grid,
                    float(parent_fold["v5_scale_f"]),
                )[0]
                if not np.allclose(
                    vector(
                        frozen_width["conditional_width_survival"],
                        len(grid),
                        "corrected conditional C0",
                    ),
                    parent_conditional_probability,
                    atol=5e-10,
                    rtol=0.0,
                ):
                    raise TrajectoryValidationError(
                        "corrected conditional parent probability mismatch"
                    )
                if not np.allclose(
                    vector(
                        frozen_location["v5_probabilistic_survival"],
                        len(grid),
                        "corrected location C0",
                    ),
                    parent_fixed_probability,
                    atol=5e-10,
                    rtol=0.0,
                ):
                    raise TrajectoryValidationError(
                        "corrected location parent probability mismatch"
                    )
                close(stored["c0_location_f"], test_c0[index], "C0 location")
                close(stored["c0_conditional_scale_f"], test_scale[index], "C0 scale")
                close(stored["c0_primary_crps"], c0_score[index], "C0 score", 2e-10)
                for arm in ("T", "R", "TR"):
                    actual = arm_results[arm]
                    close(stored[f"{arm}_delta_f"], actual["delta"][index], f"{arm} delta")
                    close(stored[f"{arm}_location_f"], actual["location"][index], f"{arm} location")
                    close(stored[f"{arm}_primary_crps"], actual["score"][index], f"{arm} score", 2e-10)
                    close(stored[f"{arm}_candidate_width_scale_f"], actual["candidate_scale"][index], f"{arm} candidate width scale")
                    fold_differences[arm].append(float(actual["score"][index] - c0_score[index]))
                    fold_mae_differences[arm].append(
                        abs(source["label"] - float(actual["location"][index]))
                        - abs(source["label"] - float(test_c0[index]))
                    )
                fold_c0_cov50.append(
                    covered(source["label"], float(test_c0[index]), float(test_scale[index]), 0.5)
                )
                fold_c0_cov90.append(
                    covered(source["label"], float(test_c0[index]), float(test_scale[index]), 0.9)
                )
                fold_tr_cov50.append(
                    covered(
                        source["label"],
                        float(arm_results["TR"]["location"][index]),
                        float(test_scale[index]),
                        0.5,
                    )
                )
                fold_tr_cov90.append(
                    covered(
                        source["label"],
                        float(arm_results["TR"]["location"][index]),
                        float(test_scale[index]),
                        0.9,
                    )
                )
                fold_prediction_rows.append(stored)
            for arm in ("T", "R", "TR"):
                station_primary[station][arm].extend(
                    date_values(fold_prediction_rows, fold_differences[arm])
                )
                station_mae[station][arm].extend(
                    date_values(fold_prediction_rows, fold_mae_differences[arm])
                )
            station_coverage[station]["C0"]["50"].extend(
                date_values(fold_prediction_rows, fold_c0_cov50)
            )
            station_coverage[station]["C0"]["90"].extend(
                date_values(fold_prediction_rows, fold_c0_cov90)
            )
            station_coverage[station]["TR"]["50"].extend(
                date_values(fold_prediction_rows, fold_tr_cov50)
            )
            station_coverage[station]["TR"]["90"].extend(
                date_values(fold_prediction_rows, fold_tr_cov90)
            )

    if seen != set(predictions):
        raise TrajectoryValidationError("prediction coverage mismatch")
    if parent_seen != set(parent_width_predictions):
        raise TrajectoryValidationError("corrected parent prediction consumption mismatch")
    if len(seen) != int(manifest["artifacts"]["predictions"]["rows"]):
        raise TrajectoryValidationError("prediction row count mismatch")

    seed = int(config["evaluation"]["bootstrap"]["seed"])
    count = int(config["evaluation"]["bootstrap"]["resamples"])
    reconstructed: dict[str, Any] = {}
    for arm in ("T", "R", "TR"):
        values = {station: station_primary[station][arm] for station in sorted(station_primary)}
        point, interval = pooled_bootstrap(values, seed, count)
        mae = float(np.mean([np.mean(station_mae[station][arm]) for station in station_mae]))
        stored = metrics["pooled_arms"][arm]
        close(stored["primary_minus_c0_equal_station_mean_date_crps_degf"], point, f"{arm} pooled")
        for actual, expected in zip(stored["station_stratified_date_bootstrap_95pct_ci"], interval, strict=True):
            close(actual, expected, f"{arm} pooled bootstrap", 1e-9)
        close(stored["equal_station_center_mae_difference_f"], mae, f"{arm} pooled MAE", 1e-9)
        reconstructed[arm] = {
            "primary_minus_c0_equal_station_mean_date_crps_degf": point,
            "station_stratified_date_bootstrap_95pct_ci": interval,
            "equal_station_center_mae_difference_f": mae,
        }

    tr = reconstructed["TR"]
    stored_primary = metrics["primary"]
    close(
        tr["primary_minus_c0_equal_station_mean_date_crps_degf"],
        stored_primary["primary_minus_c0_equal_station_mean_date_crps_degf"],
        "TR primary",
    )
    tr_station_points = {
        station: float(np.mean(station_primary[station]["TR"]))
        for station in sorted(station_primary)
    }
    station_improvements = int(sum(value < 0 for value in tr_station_points.values()))
    maximum_station_degradation = float(max(tr_station_points.values()))
    c0_cov50 = float(
        np.mean(
            [np.mean(station_coverage[station]["C0"]["50"]) for station in sorted(station_coverage)]
        )
    )
    c0_cov90 = float(
        np.mean(
            [np.mean(station_coverage[station]["C0"]["90"]) for station in sorted(station_coverage)]
        )
    )
    tr_cov50 = float(
        np.mean(
            [np.mean(station_coverage[station]["TR"]["50"]) for station in sorted(station_coverage)]
        )
    )
    tr_cov90 = float(
        np.mean(
            [np.mean(station_coverage[station]["TR"]["90"]) for station in sorted(station_coverage)]
        )
    )
    coverage50_worsening = abs(tr_cov50 - 0.5) - abs(c0_cov50 - 0.5)
    coverage90_worsening = abs(tr_cov90 - 0.9) - abs(c0_cov90 - 0.9)
    trajectory_coverage = float(feature_coverage["overall"]["trajectory_complete_fraction"])
    gate = config["evaluation"]["advance_gate"]
    reconstructed_lineage = all(
        [
            deterministic_feature_contracts,
            determinism.get("verdict") == "PASS",
            feature_manifest.get("verdict") == "PASS",
            feature_manifest.get("market_data_used") is False,
            feature_manifest.get("lav_used") is False,
            len(seen) == len(predictions),
            parent_seen == set(parent_width_predictions),
            digest(coverage_path) == coverage_contract.get("sha256"),
        ]
    )
    reconstructed_gate = {
        "difference_negative": tr["primary_minus_c0_equal_station_mean_date_crps_degf"] < 0,
        "ci_upper_below_zero": tr["station_stratified_date_bootstrap_95pct_ci"][1] < 0,
        "minimum_absolute_crps_improvement": -tr["primary_minus_c0_equal_station_mean_date_crps_degf"] >= float(gate["minimum_absolute_crps_improvement_f"]),
        "minimum_station_point_improvements": station_improvements >= int(gate["minimum_station_point_improvements"]),
        "maximum_station_point_degradation": maximum_station_degradation <= float(gate["maximum_station_point_degradation_crps_f"]),
        "maximum_center_mae_worsening": tr["equal_station_center_mae_difference_f"] <= float(gate["maximum_center_mae_worsening_f"]),
        "coverage50_error_worsening": coverage50_worsening <= float(gate["maximum_coverage_error_worsening_probability"]),
        "coverage90_error_worsening": coverage90_worsening <= float(gate["maximum_coverage_error_worsening_probability"]),
        "minimum_overall_trajectory_coverage": trajectory_coverage >= float(gate["minimum_overall_trajectory_coverage"]),
        "causal_lineage_identity_gates": reconstructed_lineage,
    }
    if reconstructed_gate != metrics["gate_checks"]:
        raise TrajectoryValidationError(
            f"gate checks mismatch: {reconstructed_gate} != {metrics['gate_checks']}"
        )
    close(stored_primary["coverage"]["50"]["c0"], c0_cov50, "C0 coverage50", 1e-10)
    close(stored_primary["coverage"]["50"]["candidate"], tr_cov50, "TR coverage50", 1e-10)
    close(
        stored_primary["coverage"]["50"]["absolute_error_worsening"],
        coverage50_worsening,
        "coverage50 worsening",
        1e-10,
    )
    close(stored_primary["coverage"]["90"]["c0"], c0_cov90, "C0 coverage90", 1e-10)
    close(stored_primary["coverage"]["90"]["candidate"], tr_cov90, "TR coverage90", 1e-10)
    close(
        stored_primary["coverage"]["90"]["absolute_error_worsening"],
        coverage90_worsening,
        "coverage90 worsening",
        1e-10,
    )
    if int(stored_primary["station_point_improvements"]) != station_improvements:
        raise TrajectoryValidationError("station improvement count mismatch")
    close(
        stored_primary["maximum_station_point_degradation_crps_degf"],
        maximum_station_degradation,
        "maximum station degradation",
        1e-10,
    )
    expected_pass = all(reconstructed_gate.values())
    expected_verdict = (
        "PASS_TR_RETROSPECTIVE_ENGINEERING_GATE"
        if expected_pass
        else "NO_GO_TR_RETROSPECTIVE_ENGINEERING_GATE"
    )
    if metrics["verdict"] != expected_verdict or manifest["verdict"] != expected_verdict:
        raise TrajectoryValidationError("gate verdict mismatch")

    validation = {
        "schema_version": 1,
        "validation_id": "intraday_temperature_trajectory_state_v1_independent_validation",
        "verdict": "PASS",
        "validated_model_verdict": expected_verdict,
        "config_sha256": digest(config_path),
        "frozen_lock_sha256": digest(LOCK_PATH),
        "model_manifest_sha256": digest(manifest_path),
        "prediction_sha256": digest(predictions_path),
        "prediction_rows": len(seen),
        "reconstructed": reconstructed,
        "reconstructed_decisive_gate": reconstructed_gate,
        "reconstructed_decisive_diagnostics": {
            "station_point_improvements": station_improvements,
            "maximum_station_point_degradation_crps_degf": maximum_station_degradation,
            "c0_coverage50": c0_cov50,
            "tr_coverage50": tr_cov50,
            "coverage50_error_worsening": coverage50_worsening,
            "c0_coverage90": c0_cov90,
            "tr_coverage90": tr_cov90,
            "coverage90_error_worsening": coverage90_worsening,
            "trajectory_complete_fraction": trajectory_coverage,
        },
        "checks": {
            "corrected_parent_identities": "PASS",
            "feature_sidecar_identities_and_exact_keys": "PASS",
            "fold_partitions_frozen": "PASS",
            "C0_locations_and_scales_reconstructed": "PASS",
            "incremental_models_and_alpha_selection_reconstructed": "PASS",
            "leave_one_date_out_width_centers_reconstructed": "PASS",
            "candidate_width_selection_reconstructed": "PASS",
            "held_out_locations_scales_and_scores_reconstructed": "PASS",
            "equal_date_equal_station_bootstrap_reconstructed": "PASS",
            "gate_verdict_reconstructed": "PASS",
            "market_data_used": False,
            "lav_used": False,
        },
        "validator_program_sha256": digest(Path(__file__)),
    }
    output = REPORT_ROOT / "independent_validation.json"
    output.write_bytes(canonical(validation))
    return validation


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    args = parser.parse_args()
    try:
        path = args.config.resolve()
        result = run(json.loads(path.read_text(encoding="utf-8")), path)
    except (
        OSError,
        KeyError,
        ValueError,
        json.JSONDecodeError,
        TrajectoryValidationError,
        V5.OperatorResidualV5Error,
        WIDTH.ConditionalWidthError,
    ) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(f"PASS: {result['validated_model_verdict']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
