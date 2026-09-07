"""Frozen paired C0/C1 evaluator for current-run observation-minus-model residuals.

This module may be imported for pre-scoring validation.  The CLI refuses to
calculate held-out scores unless ``--approve-residual-scoring`` is supplied.
The caller is responsible for supplying that flag only after the user has said
the separately required approval phrase from the frozen predeclaration.
"""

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
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.research import build_intraday_probability_training_view_current_run_residual_v1 as view_builder
from scripts.research import train_intraday_probability_model_v5_operator_residual as v5


DEFAULT_CONFIG = ROOT / "configs/intraday_probability_current_run_residual_augmentation_v1.json"
PARENT_CONFIG = ROOT / "configs/intraday_probability_model_v5_operator_residual.json"
PARENT_TRAINER = ROOT / "scripts/research/train_intraday_probability_model_v5_operator_residual.py"
PREDECLARATION = ROOT / "reports/research/weather_model_next_experiment_audit_v1/NEXT_EXPERIMENT_PREDECLARATION.md"
VIEW_VALIDATOR = ROOT / "scripts/research/validate_intraday_probability_training_view_current_run_residual_v1.py"
VIEW_PACKAGE_BUILDER = ROOT / "scripts/research/build_intraday_probability_training_views_current_run_residual_v1.py"
PRE_SCORING_VALIDATOR = ROOT / "scripts/research/validate_intraday_probability_current_run_residual_augmentation_v1.py"

RESIDUAL_FEATURES = [
    "hrrr_obs_error_f",
    "gfs_obs_error_f",
    "is_missing_hrrr_obs_error",
    "is_missing_gfs_obs_error",
]


class CurrentRunResidualExperimentError(RuntimeError):
    """Raised when a frozen paired-experiment invariant fails closed."""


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


def number(raw: dict[str, str], name: str) -> float:
    text = raw.get(name, "").strip()
    if not text:
        return float("nan")
    try:
        value = float(text)
    except ValueError as exc:
        raise CurrentRunResidualExperimentError(f"invalid numeric field {name}") from exc
    return value if math.isfinite(value) else float("nan")


def _expected_parent_procedure(parent: dict[str, Any]) -> dict[str, Any]:
    return {
        "ridge_alphas": [float(value) for value in parent["location_residual_model"]["ridge_alphas"]],
        "correction_cap_f": 8.0,
        "uncertainty_minimum_degf": float(parent["uncertainty"]["minimum_degf"]),
        "uncertainty_maximum_degf": float(parent["uncertainty"]["maximum_degf"]),
        "uncertainty_step_degf": float(parent["uncertainty"]["step_degf"]),
        "bootstrap_resamples": int(parent["evaluation"]["bootstrap"]["resamples"]),
        "bootstrap_seed": int(parent["evaluation"]["bootstrap"]["seed"]),
        "advance_gate": {
            "pooled_ci_upper_below_zero": True,
            "minimum_station_point_improvements": int(
                parent["evaluation"]["advance_gate"]["minimum_station_point_improvements"]
            ),
            "no_station_ci_entirely_above_zero": True,
        },
        "reject_gate": {
            "pooled_ci_lower_at_or_above_zero": True,
            "minimum_station_point_degradations": 3,
        },
    }


def verify_parent(config: dict[str, Any]) -> dict[str, Any]:
    parent_contract = config["parent_v5"]
    if digest(PARENT_CONFIG) != parent_contract["config_sha256"]:
        raise CurrentRunResidualExperimentError("parent V5 config identity mismatch")
    if digest(PARENT_TRAINER) != parent_contract["trainer_sha256"]:
        raise CurrentRunResidualExperimentError("parent V5 trainer identity mismatch")
    if config.get("market_inputs_used_for_fit_or_tuning") is not False:
        raise CurrentRunResidualExperimentError("market-input guard changed")
    if digest(PREDECLARATION) != config["predeclaration"]["sha256"]:
        raise CurrentRunResidualExperimentError("predeclaration identity mismatch")
    parent = json.loads(PARENT_CONFIG.read_text(encoding="utf-8"))
    if config.get("status") != "FROZEN_READY_FOR_APPROVAL_NOT_SCORED":
        raise CurrentRunResidualExperimentError("experiment status is not frozen pre-score status")
    if config.get("residual_feature_family") != RESIDUAL_FEATURES:
        raise CurrentRunResidualExperimentError("residual feature family changed")
    if config.get("evaluation_time_local") != "05:00:00":
        raise CurrentRunResidualExperimentError("exact evaluation time changed")
    if config.get("v5_model_feature_names") != parent["location_residual_model"]["features"]:
        raise CurrentRunResidualExperimentError("C0 model feature identity differs from parent V5")
    if config.get("walk_forward") != parent["walk_forward"]:
        raise CurrentRunResidualExperimentError("walk-forward policy differs from parent V5")
    bounded = config["bounded_survival_grid"]
    threshold = parent["threshold_grid"]
    if (
        float(bounded["start_f"]) != float(threshold["start_f"])
        or float(bounded["end_f"]) != float(threshold["end_f"])
        or float(bounded["step_f"]) != float(threshold["step_f"])
    ):
        raise CurrentRunResidualExperimentError("bounded CRPS grid differs from parent V5")
    if config.get("frozen_parent_procedure") != _expected_parent_procedure(parent):
        raise CurrentRunResidualExperimentError("frozen parent procedure changed")
    if set(config["stations"]) != set(parent["stations"]):
        raise CurrentRunResidualExperimentError("station set differs from parent V5")
    for station, contract in config["stations"].items():
        parent_station = parent["stations"][station]
        if contract["timezone"] != parent_station["timezone"]:
            raise CurrentRunResidualExperimentError(f"{station} timezone differs from parent V5")
        if int(contract["fold_count"]) != int(parent_station["fold_count"]):
            raise CurrentRunResidualExperimentError(f"{station} fold count differs from parent V5")
    return parent


def load_config(path: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    config = json.loads(path.read_text(encoding="utf-8"))
    parent = verify_parent(config)
    return config, parent


def load_package_index(config: dict[str, Any]) -> dict[str, Any]:
    path = resolve(config["training_view_package_index_path"])
    if not path.is_file():
        raise CurrentRunResidualExperimentError("training-view package index is missing")
    package = json.loads(path.read_text(encoding="utf-8"))
    if package.get("verdict") != "PASS":
        raise CurrentRunResidualExperimentError("training-view package is not PASS")
    if package.get("model_fitting_performed") is not False or package.get("model_scoring_performed") is not False:
        raise CurrentRunResidualExperimentError("training-view package execution scope changed")
    expected_programs = {
        "builder_program_sha256": digest(Path(view_builder.__file__)),
        "validator_program_sha256": digest(VIEW_VALIDATOR),
        "program_sha256": digest(VIEW_PACKAGE_BUILDER),
    }
    for key, expected in expected_programs.items():
        if package.get(key) != expected:
            raise CurrentRunResidualExperimentError(f"training-view package {key} is stale")
    if set(package.get("stations", {})) != set(config["stations"]):
        raise CurrentRunResidualExperimentError("training-view package station coverage mismatch")
    return package


def paired_features(raw: dict[str, str], timezone_name: str) -> tuple[list[float], list[float]]:
    """Return exact-parent C0 features and C1=C0 plus four frozen residual columns."""
    c0 = v5.feature_values(raw, timezone_name)
    values: list[float] = []
    current = number(raw, "current_temp_f")
    for model in ("hrrr", "gfs"):
        residual = number(raw, f"{model}_obs_error_f")
        selected_current = number(raw, f"{model}_selected_current_f")
        missing = number(raw, f"is_missing_{model}_obs_error")
        expected_missing = float(not math.isfinite(selected_current))
        if missing not in {0.0, 1.0} or missing != expected_missing:
            raise CurrentRunResidualExperimentError("residual missingness flag mismatch")
        if math.isfinite(selected_current):
            if not math.isfinite(current) or not math.isfinite(residual):
                raise CurrentRunResidualExperimentError("residual/source-current missingness mismatch")
            expected = current - selected_current
            if not math.isclose(residual, expected, rel_tol=0.0, abs_tol=1e-9):
                raise CurrentRunResidualExperimentError("residual sign/value is not observation minus model")
        elif math.isfinite(residual):
            raise CurrentRunResidualExperimentError("residual present without selected forecast current")
        values.extend([residual])
    hrrr, gfs = values
    hrrr_missing = number(raw, "is_missing_hrrr_obs_error")
    gfs_missing = number(raw, "is_missing_gfs_obs_error")
    return c0, [*c0, hrrr, gfs, hrrr_missing, gfs_missing]


def _verify_package_entry(package: dict[str, Any], station: str) -> Path:
    entry = package["stations"][station]
    view = resolve(entry["view_path"])
    if view.stat().st_size != int(entry["view_bytes"]) or digest(view) != entry["view_sha256"]:
        raise CurrentRunResidualExperimentError(f"{station} residual training-view identity mismatch")
    for name in ("manifest", "validation"):
        evidence = resolve(entry[f"{name}_path"])
        if digest(evidence) != entry[f"{name}_sha256"]:
            raise CurrentRunResidualExperimentError(f"{station} residual training-view {name} identity mismatch")
        payload = json.loads(evidence.read_text(encoding="utf-8"))
        if payload.get("verdict") != "PASS" or payload.get("station") != station:
            raise CurrentRunResidualExperimentError(f"{station} residual training-view {name} is not PASS")
    return view


def load_station_rows(
    config: dict[str, Any], station: str, package: dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    package = package or load_package_index(config)
    path = _verify_package_entry(package, station)
    timezone = ZoneInfo(config["stations"][station]["timezone"])
    expected_fields = view_builder.output_fields(config)
    rows: list[dict[str, Any]] = []
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if list(reader.fieldnames or []) != expected_fields:
            raise CurrentRunResidualExperimentError(f"{station} residual training-view schema mismatch")
        for line_number, raw in enumerate(reader, start=2):
            if raw.get("station") != station:
                raise CurrentRunResidualExperimentError(f"{station} substitution at line {line_number}")
            decision = v5.parse_utc(raw["decision_time_utc"])
            local = decision.astimezone(timezone)
            if local.date().isoformat() != raw["event_local_date"]:
                raise CurrentRunResidualExperimentError(f"{station} event-date/timezone mismatch")
            label_available = v5.parse_utc(raw["label_available_at_utc"])
            if label_available <= decision:
                raise CurrentRunResidualExperimentError("label was available by decision time")
            for model in ("hrrr", "gfs"):
                selected_current = number(raw, f"{model}_selected_current_f")
                valid_text = raw.get(f"{model}_selected_current_valid_time_utc", "").strip()
                if math.isfinite(selected_current):
                    if not valid_text or v5.parse_utc(valid_text) > decision:
                        raise CurrentRunResidualExperimentError(
                            f"{model} selected current is not valid at or before decision"
                        )
                elif valid_text:
                    raise CurrentRunResidualExperimentError(
                        f"{model} selected-current valid time present without value"
                    )
            label = number(raw, "label_max_temp_f")
            consensus = number(raw, "consensus_remaining_max_f")
            maximum = number(raw, "max_temp_so_far_f")
            if not all(math.isfinite(value) for value in (label, consensus, maximum)):
                raise CurrentRunResidualExperimentError(f"{station} nonfinite core row {line_number}")
            if raw.get("label_authoritative_for_kalshi", "").lower() != "false":
                raise CurrentRunResidualExperimentError("weather proxy authority changed")
            c0, c1 = paired_features(raw, config["stations"][station]["timezone"])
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
                    "c0_features": c0,
                    "c1_features": c1,
                    "raw": raw,
                }
            )
    keys = [(row["date"], row["time"]) for row in rows]
    if not rows or keys != sorted(keys) or len(keys) != len(set(keys)):
        raise CurrentRunResidualExperimentError(f"{station} rows are empty, duplicate, or unsorted")
    return rows


def select_exact_0500(rows: list[dict[str, Any]], timezone_name: str) -> list[dict[str, Any]]:
    selected: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str, str]] = set()
    seen_dates: set[str] = set()
    timezone = ZoneInfo(timezone_name)
    for row in rows:
        local = v5.parse_utc(row["time"]).astimezone(timezone)
        if local.date().isoformat() != row["date"]:
            raise CurrentRunResidualExperimentError("event date does not match localized decision timestamp")
        if (local.hour, local.minute, local.second, local.microsecond) != (5, 0, 0, 0):
            continue
        key = (row.get("station", ""), row["date"], row["time"])
        if key in seen_keys or row["date"] in seen_dates:
            raise CurrentRunResidualExperimentError("duplicate exact-05:00 key")
        seen_keys.add(key)
        seen_dates.add(row["date"])
        selected.append(row)
    return selected


def exact_0500_ledger(
    test_rows: list[dict[str, Any]], test_dates: list[str], timezone_name: str
) -> list[dict[str, Any]]:
    exact = select_exact_0500(test_rows, timezone_name)
    by_date = {row["date"]: row for row in exact}
    return [
        {
            "event_local_date": date,
            "included": date in by_date,
            "decision_time_utc": by_date[date]["time"] if date in by_date else None,
            "exclusion_reason": None if date in by_date else "exact_05_00_00_local_absent",
        }
        for date in test_dates
    ]


def build_fold_rows(
    rows: list[dict[str, Any]], fold: dict[str, Any], timezone_name: str
) -> dict[str, Any]:
    training = v5.select(rows, fold["train_dates"])
    calibration = v5.select(rows, fold["calibration_dates"])
    test_all = v5.select(rows, fold["test_dates"])
    test = select_exact_0500(test_all, timezone_name)
    if not training or not calibration or not test_all or not test:
        raise CurrentRunResidualExperimentError("empty train/calibration/test/exact-05 partition")
    first_test = min(v5.parse_utc(row["time"]) for row in test_all)
    if any(
        v5.parse_utc(row["label_available"]) > first_test
        for row in [*training, *calibration]
    ):
        raise CurrentRunResidualExperimentError("training/calibration label unavailable by test start")
    ledger = exact_0500_ledger(test_all, fold["test_dates"], timezone_name)
    if sum(int(item["included"]) for item in ledger) != len(test):
        raise CurrentRunResidualExperimentError("exact-05 inclusion ledger mismatch")
    return {
        "training": training,
        "calibration": calibration,
        "test_all": test_all,
        "test": test,
        "exact_0500_ledger": ledger,
    }


def arrays(rows: list[dict[str, Any]], arm: str) -> dict[str, Any]:
    if arm not in {"c0", "c1"}:
        raise CurrentRunResidualExperimentError("unknown paired arm")
    feature_key = f"{arm}_features"
    return {
        "features": np.asarray([row[feature_key] for row in rows], dtype=float),
        "labels": np.asarray([row["label"] for row in rows], dtype=float),
        "base": np.asarray([row["base"] for row in rows], dtype=float),
        "maximum": np.asarray([row["maximum"] for row in rows], dtype=float),
        "dates": [row["date"] for row in rows],
    }


def fit_arm(matrix: np.ndarray, target: np.ndarray, dates: list[str], alpha: float) -> dict[str, Any]:
    """Use the exact V5 date weighting and train-fold-only median/scale procedure."""
    return v5.fit_ridge(matrix, target, dates, alpha)


def c0_matches_parent_transform(raw: dict[str, str], timezone_name: str) -> bool:
    c0, _ = paired_features(raw, timezone_name)
    return np.allclose(
        np.asarray(c0), np.asarray(v5.feature_values(raw, timezone_name)), equal_nan=True
    )


def _feature_coverage(rows: list[dict[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {"rows": len(rows)}
    for model in ("hrrr", "gfs"):
        present = sum(
            math.isfinite(number(row["raw"], f"{model}_obs_error_f")) for row in rows
        )
        result[f"{model}_obs_error_present"] = int(present)
        result[f"{model}_obs_error_missing"] = int(len(rows) - present)
    return result


def _bootstrap_pooled(
    station_differences: dict[str, list[float]], seed: int, resamples: int
) -> list[float]:
    rng = np.random.default_rng(seed)
    arrays_by_station = [
        np.asarray(station_differences[station], dtype=float)
        for station in sorted(station_differences)
    ]
    draws = np.empty(resamples, dtype=float)
    for index in range(resamples):
        draws[index] = float(
            np.mean(
                [
                    np.mean(values[rng.integers(0, len(values), size=len(values))])
                    for values in arrays_by_station
                ]
            )
        )
    return [float(value) for value in np.quantile(draws, [0.025, 0.975])]


def _encode(values: np.ndarray) -> str:
    return "|".join(f"{float(value):.10f}" for value in values)


def _json_model(model: dict[str, Any]) -> dict[str, Any]:
    return {
        "alpha": float(model["alpha"]),
        "medians": [float(value) for value in model["medians"]],
        "means": [float(value) for value in model["means"]],
        "scales": [float(value) for value in model["scales"]],
        "intercept": float(model["intercept"]),
        "coefficients": [float(value) for value in model["coefficients"]],
    }


def _write_predictions(path: Path, rows: list[dict[str, Any]]) -> None:
    fields = [
        "station",
        "fold_id",
        "event_local_date",
        "decision_time_utc",
        "label_max_temp_f",
        "max_temp_so_far_f",
        "operator_base_location_f",
        "c0_residual_correction_f",
        "c1_residual_correction_f",
        "c0_location_f",
        "c1_location_f",
        "c0_scale_f",
        "c1_scale_f",
        "c0_bounded_grid_crps",
        "c1_bounded_grid_crps",
        "c1_minus_c0_bounded_grid_crps",
        "hrrr_obs_error_f",
        "gfs_obs_error_f",
        "is_missing_hrrr_obs_error",
        "is_missing_gfs_obs_error",
        "target_survival",
        "c0_probabilistic_survival",
        "c1_probabilistic_survival",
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


def verify_pre_scoring_validation(config: dict[str, Any], config_path: Path) -> dict[str, Any]:
    path = resolve(config["pre_scoring_validation_path"])
    if not path.is_file():
        raise CurrentRunResidualExperimentError("pre-scoring validation artifact is missing")
    report = json.loads(path.read_text(encoding="utf-8"))
    expected = {
        "config_sha256": digest(config_path),
        "predeclaration_sha256": digest(PREDECLARATION),
        "trainer_program_sha256": digest(Path(__file__)),
        "validator_program_sha256": digest(PRE_SCORING_VALIDATOR),
        "training_view_package_index_sha256": digest(
            resolve(config["training_view_package_index_path"])
        ),
    }
    if report.get("verdict") != "PASS":
        raise CurrentRunResidualExperimentError("pre-scoring validation is not PASS")
    for key, value in expected.items():
        if report.get(key) != value:
            raise CurrentRunResidualExperimentError(f"pre-scoring validation is stale: {key}")
    return report


def score(config: dict[str, Any], config_path: Path, approved: bool = False) -> dict[str, Any]:
    if not approved:
        raise CurrentRunResidualExperimentError("separate residual scoring approval was not supplied")
    parent = verify_parent(config)
    package = load_package_index(config)
    preflight = verify_pre_scoring_validation(config, config_path)
    output_rule = config["scored_outputs"]
    directory = resolve(output_rule["directory"])
    if directory.exists() and any(directory.iterdir()):
        raise CurrentRunResidualExperimentError("scored output directory is not empty; evaluator is single-run")

    grid = v5.thresholds(parent)
    scale_grid = v5.scales(parent)
    alphas = [float(value) for value in parent["location_residual_model"]["ridge_alphas"]]
    bootstrap_rule = parent["evaluation"]["bootstrap"]

    predictions: list[dict[str, Any]] = []
    fold_rows: list[dict[str, Any]] = []
    station_results: dict[str, Any] = {}
    station_differences: dict[str, list[float]] = {}

    for station in sorted(config["stations"]):
        rows = load_station_rows(config, station, package)
        dates = sorted({row["date"] for row in rows})
        folds = v5.build_folds(dates, parent, int(config["stations"][station]["fold_count"]))
        station_diff: list[float] = []
        station_c0_crps: list[float] = []
        station_c1_crps: list[float] = []
        station_c0_locations: list[float] = []
        station_c1_locations: list[float] = []
        station_labels: list[float] = []
        station_test_rows: list[dict[str, Any]] = []

        for fold in folds:
            parts = build_fold_rows(rows, fold, config["stations"][station]["timezone"])
            c0_training = arrays(parts["training"], "c0")
            c0_calibration = arrays(parts["calibration"], "c0")
            c0_test = arrays(parts["test"], "c0")
            c1_training = arrays(parts["training"], "c1")
            c1_calibration = arrays(parts["calibration"], "c1")
            c1_test = arrays(parts["test"], "c1")
            if c0_test["dates"] != c1_test["dates"]:
                raise CurrentRunResidualExperimentError("C0/C1 test row identity changed")

            c0_model, c0_scale, c0_calibration_crps = v5.choose_candidate(
                c0_training, c0_calibration, grid, scale_grid, alphas
            )
            c1_model, c1_scale, c1_calibration_crps = v5.choose_candidate(
                c1_training, c1_calibration, grid, scale_grid, alphas
            )
            c0_correction = np.clip(
                v5.predict_ridge(c0_test["features"], c0_model), -8.0, 8.0
            )
            c1_correction = np.clip(
                v5.predict_ridge(c1_test["features"], c1_model), -8.0, 8.0
            )
            c0_location = v5.candidate_location(c0_test, c0_correction)
            c1_location = v5.candidate_location(c1_test, c1_correction)
            target = v5.target_survival(c0_test["labels"], grid)
            c0_probability = v5.logistic(c0_location, grid, c0_scale)
            c1_probability = v5.logistic(c1_location, grid, c1_scale)
            c0_crps = v5.crps_rows(target, c0_probability)
            c1_crps = v5.crps_rows(target, c1_probability)
            difference = c1_crps - c0_crps

            for index, row in enumerate(parts["test"]):
                raw = row["raw"]
                predictions.append(
                    {
                        "station": station,
                        "fold_id": fold["fold_id"],
                        "event_local_date": row["date"],
                        "decision_time_utc": row["time"],
                        "label_max_temp_f": f"{row['label']:.6f}",
                        "max_temp_so_far_f": f"{row['maximum']:.6f}",
                        "operator_base_location_f": f"{row['base']:.6f}",
                        "c0_residual_correction_f": f"{c0_correction[index]:.10f}",
                        "c1_residual_correction_f": f"{c1_correction[index]:.10f}",
                        "c0_location_f": f"{c0_location[index]:.10f}",
                        "c1_location_f": f"{c1_location[index]:.10f}",
                        "c0_scale_f": f"{c0_scale:.6f}",
                        "c1_scale_f": f"{c1_scale:.6f}",
                        "c0_bounded_grid_crps": f"{c0_crps[index]:.10f}",
                        "c1_bounded_grid_crps": f"{c1_crps[index]:.10f}",
                        "c1_minus_c0_bounded_grid_crps": f"{difference[index]:.10f}",
                        "hrrr_obs_error_f": raw["hrrr_obs_error_f"],
                        "gfs_obs_error_f": raw["gfs_obs_error_f"],
                        "is_missing_hrrr_obs_error": raw["is_missing_hrrr_obs_error"],
                        "is_missing_gfs_obs_error": raw["is_missing_gfs_obs_error"],
                        "target_survival": _encode(target[index]),
                        "c0_probabilistic_survival": _encode(c0_probability[index]),
                        "c1_probabilistic_survival": _encode(c1_probability[index]),
                    }
                )
                station_diff.append(float(difference[index]))
                station_c0_crps.append(float(c0_crps[index]))
                station_c1_crps.append(float(c1_crps[index]))
                station_c0_locations.append(float(c0_location[index]))
                station_c1_locations.append(float(c1_location[index]))
                station_labels.append(float(row["label"]))
                station_test_rows.append(row)

            fold_rows.append(
                {
                    "station": station,
                    "fold_id": fold["fold_id"],
                    "train_dates": fold["train_dates"],
                    "calibration_dates": fold["calibration_dates"],
                    "embargo_dates": fold["embargo_dates"],
                    "test_dates": fold["test_dates"],
                    "training_rows": len(parts["training"]),
                    "calibration_rows": len(parts["calibration"]),
                    "test_rows_all_intraday": len(parts["test_all"]),
                    "test_rows_exact_0500": len(parts["test"]),
                    "exact_0500_inclusion_ledger": parts["exact_0500_ledger"],
                    "c0_alpha": float(c0_model["alpha"]),
                    "c1_alpha": float(c1_model["alpha"]),
                    "c0_scale_f": float(c0_scale),
                    "c1_scale_f": float(c1_scale),
                    "c0_calibration_bounded_grid_crps": float(c0_calibration_crps),
                    "c1_calibration_bounded_grid_crps": float(c1_calibration_crps),
                    "c0_model": _json_model(c0_model),
                    "c1_model": _json_model(c1_model),
                    "training_feature_coverage": _feature_coverage(parts["training"]),
                    "calibration_feature_coverage": _feature_coverage(parts["calibration"]),
                    "test_feature_coverage": _feature_coverage(parts["test"]),
                }
            )

        station_differences[station] = station_diff
        c0_errors = np.asarray(station_c0_locations) - np.asarray(station_labels)
        c1_errors = np.asarray(station_c1_locations) - np.asarray(station_labels)
        station_ci = v5.bootstrap(
            station_diff,
            int(bootstrap_rule["seed"])
            + int(hashlib.sha256(station.encode()).hexdigest()[:8], 16),
            int(bootstrap_rule["resamples"]),
        )
        station_results[station] = {
            "held_out_exact_0500_decisions": len(station_diff),
            "c0_bounded_grid_crps": float(np.mean(station_c0_crps)),
            "c1_bounded_grid_crps": float(np.mean(station_c1_crps)),
            "c1_minus_c0_bounded_grid_crps": float(np.mean(station_diff)),
            "date_bootstrap_95pct_ci": station_ci,
            "c1_point_improves": float(np.mean(station_diff)) < 0,
            "location_diagnostics": {
                "c0_mae_f": float(np.mean(np.abs(c0_errors))),
                "c1_mae_f": float(np.mean(np.abs(c1_errors))),
                "c0_rmse_f": float(np.sqrt(np.mean(c0_errors**2))),
                "c1_rmse_f": float(np.sqrt(np.mean(c1_errors**2))),
                "c0_signed_bias_f": float(np.mean(c0_errors)),
                "c1_signed_bias_f": float(np.mean(c1_errors)),
            },
            "held_out_feature_coverage": _feature_coverage(station_test_rows),
        }

    pooled_difference = float(
        np.mean(
            [
                station_results[station]["c1_minus_c0_bounded_grid_crps"]
                for station in sorted(station_results)
            ]
        )
    )
    pooled_ci = _bootstrap_pooled(
        station_differences,
        int(bootstrap_rule["seed"]),
        int(bootstrap_rule["resamples"]),
    )
    improvements = sum(
        station_results[station]["c1_minus_c0_bounded_grid_crps"] < 0
        for station in station_results
    )
    degradations = sum(
        station_results[station]["c1_minus_c0_bounded_grid_crps"] > 0
        for station in station_results
    )
    no_station_clearly_degraded = all(
        station_results[station]["date_bootstrap_95pct_ci"][0] <= 0
        for station in station_results
    )
    advance_checks = {
        "pooled_ci_upper_below_zero": pooled_ci[1] < 0,
        "at_least_six_of_eight_station_point_estimates_improve": improvements >= 6,
        "no_station_ci_entirely_above_zero": no_station_clearly_degraded,
    }
    reject_checks = {
        "pooled_ci_lower_at_or_above_zero": pooled_ci[0] >= 0,
        "three_or_more_station_point_estimates_worse": degradations >= 3,
    }
    if all(advance_checks.values()):
        verdict = "ADVANCE_ENGINEERING_CANDIDATE"
    elif any(reject_checks.values()):
        verdict = "REJECT_CANDIDATE"
    else:
        verdict = "INCONCLUSIVE"

    directory.mkdir(parents=True, exist_ok=True)
    prediction_path = directory / output_rule["predictions"]
    folds_path = directory / output_rule["folds"]
    metrics_path = directory / output_rule["metrics"]
    manifest_path = directory / output_rule["manifest"]
    _write_predictions(prediction_path, predictions)
    folds_path.write_bytes(canonical(fold_rows))
    metrics = {
        "schema_version": 1,
        "verdict": verdict,
        "primary_comparison": {
            "name": "C1_minus_C0_equal_station_mean_exact_0500_bounded_survival_grid_CRPS",
            "c1_minus_c0_equal_station_mean_bounded_grid_crps": pooled_difference,
            "station_stratified_event_date_bootstrap_95pct_ci": pooled_ci,
            "station_point_improvements": improvements,
            "station_point_degradations": degradations,
            "station_count": len(station_results),
        },
        "advance_gate_checks": advance_checks,
        "reject_gate_checks": reject_checks,
        "stations": station_results,
    }
    metrics_path.write_bytes(canonical(metrics))
    manifest = {
        "schema_version": 1,
        "experiment_id": config["experiment_id"],
        "verdict": verdict,
        "scoring_approval_supplied": True,
        "config_sha256": digest(config_path),
        "predeclaration_sha256": digest(PREDECLARATION),
        "program_sha256": digest(Path(__file__)),
        "parent_config_sha256": digest(PARENT_CONFIG),
        "parent_trainer_sha256": digest(PARENT_TRAINER),
        "training_view_package_index_sha256": digest(
            resolve(config["training_view_package_index_path"])
        ),
        "pre_scoring_validation_sha256": digest(resolve(config["pre_scoring_validation_path"])),
        "pre_scoring_validation_verdict": preflight["verdict"],
        "market_prices_or_payouts_used_for_fit_or_tuning": False,
        "evaluation_time_local": config["evaluation_time_local"],
        "artifacts": {
            "predictions": {
                "path": prediction_path.relative_to(ROOT).as_posix(),
                "rows": len(predictions),
                "bytes": prediction_path.stat().st_size,
                "sha256": digest(prediction_path),
                "deterministic_gzip_mtime": 0,
            },
            "folds": {
                "path": folds_path.relative_to(ROOT).as_posix(),
                "sha256": digest(folds_path),
            },
            "metrics": {
                "path": metrics_path.relative_to(ROOT).as_posix(),
                "sha256": digest(metrics_path),
            },
        },
    }
    manifest_path.write_bytes(canonical(manifest))
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--approve-residual-scoring", action="store_true")
    args = parser.parse_args()
    try:
        config_path = args.config.resolve()
        config, _ = load_config(config_path)
        result = score(config, config_path, approved=args.approve_residual_scoring)
    except (
        OSError,
        KeyError,
        ValueError,
        json.JSONDecodeError,
        CurrentRunResidualExperimentError,
        v5.OperatorResidualV5Error,
    ) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(f"{result['verdict']}: {result['artifacts']['predictions']['rows']} exact-05 rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
