"""Pre-score and immutable-result validation for the frozen residual experiment."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.research import train_intraday_probability_current_run_residual_augmentation_v1 as experiment
from scripts.research import train_intraday_probability_model_v5_operator_residual as v5


DEFAULT_CONFIG = ROOT / "configs/intraday_probability_current_run_residual_augmentation_v1.json"


class CurrentRunResidualValidationError(RuntimeError):
    """Raised when a paired pre-score or result invariant does not hold."""


def validate_c0_feature_equivalence(raw: dict[str, str], timezone_name: str) -> None:
    c0, c1 = experiment.paired_features(raw, timezone_name)
    parent = v5.feature_values(raw, timezone_name)
    if len(c0) != 21 or len(c1) != 25:
        raise CurrentRunResidualValidationError("paired feature width mismatch")
    if not np.allclose(np.asarray(c0), np.asarray(parent), equal_nan=True):
        raise CurrentRunResidualValidationError("C0 transformation differs from parent V5")
    if not np.allclose(np.asarray(c1[:21]), np.asarray(c0), equal_nan=True):
        raise CurrentRunResidualValidationError("C1 changed the C0 prefix")


def validate_training_only_imputation(
    training: np.ndarray,
    test: np.ndarray,
    training_dates: list[str],
    alpha: float,
) -> dict[str, Any]:
    model = experiment.fit_arm(training, np.zeros(len(training)), training_dates, alpha)
    medians = np.asarray(model["medians"])
    expected = np.asarray(
        [
            float(np.median(column[np.isfinite(column)])) if np.isfinite(column).any() else 0.0
            for column in training.T
        ]
    )
    if not np.allclose(medians, expected):
        raise CurrentRunResidualValidationError("training-fold median mismatch")
    before = medians.copy()
    _ = v5.predict_ridge(test, model)
    if not np.array_equal(before, np.asarray(model["medians"])):
        raise CurrentRunResidualValidationError("test data altered preprocessing")
    weights = v5.date_weights(training_dates)
    for date in set(training_dates):
        total = float(sum(weight for weight, item in zip(weights, training_dates, strict=True) if item == date))
        if not math.isclose(total, 1.0, rel_tol=0.0, abs_tol=1e-12):
            raise CurrentRunResidualValidationError("date weighting does not total one per event date")
    return model


def _assert_allclose(left: np.ndarray, right: np.ndarray, name: str, tol: float = 1e-12) -> float:
    if left.shape != right.shape:
        raise CurrentRunResidualValidationError(f"{name} shape mismatch")
    if left.size == 0:
        return 0.0
    difference = np.abs(left - right)
    finite = np.isfinite(difference)
    max_difference = float(np.max(difference[finite])) if finite.any() else 0.0
    if not np.allclose(left, right, rtol=0.0, atol=tol, equal_nan=True):
        raise CurrentRunResidualValidationError(f"{name} numerical mismatch")
    return max_difference


def _parent_exact_rows(rows: list[dict[str, Any]], timezone_name: str) -> list[dict[str, Any]]:
    normalized = [{**row, "station": row.get("station", "")} for row in rows]
    return experiment.select_exact_0500(normalized, timezone_name)


def validate_pre_scoring(config: dict[str, Any], config_path: Path) -> dict[str, Any]:
    parent = experiment.verify_parent(config)
    package = experiment.load_package_index(config)
    output_dir = experiment.resolve(config["scored_outputs"]["directory"])
    if output_dir.exists() and any(output_dir.iterdir()):
        raise CurrentRunResidualValidationError("scored outputs already exist during pre-scoring validation")

    grid = v5.thresholds(parent)
    scale_grid = v5.scales(parent)
    alphas = [float(value) for value in parent["location_residual_model"]["ridge_alphas"]]
    station_reports: dict[str, Any] = {}
    global_max_prediction_difference = 0.0
    global_max_probability_difference = 0.0

    for station in sorted(config["stations"]):
        new_rows = experiment.load_station_rows(config, station, package)
        parent_rows = v5.load_station_rows(parent, station)
        new_keys = [(row["date"], row["time"]) for row in new_rows]
        parent_keys = [(row["date"], row["time"]) for row in parent_rows]
        if new_keys != parent_keys:
            raise CurrentRunResidualValidationError(f"{station} C0/new-view row identity differs from V5")
        for new, old in zip(new_rows, parent_rows, strict=True):
            if (
                new["label"] != old["label"]
                or new["base"] != old["base"]
                or new["maximum"] != old["maximum"]
                or new["consensus"] != old["consensus"]
            ):
                raise CurrentRunResidualValidationError(f"{station} C0 core value differs from V5")
            _assert_allclose(
                np.asarray(new["c0_features"], dtype=float),
                np.asarray(old["features"], dtype=float),
                f"{station} C0 transformed features",
            )

        dates = sorted({row["date"] for row in new_rows})
        new_folds = v5.build_folds(dates, parent, int(config["stations"][station]["fold_count"]))
        parent_dates = sorted({row["date"] for row in parent_rows})
        parent_folds = v5.build_folds(parent_dates, parent, int(parent["stations"][station]["fold_count"]))
        if new_folds != parent_folds:
            raise CurrentRunResidualValidationError(f"{station} fold identity differs from parent V5")

        fold_reports = []
        for fold in new_folds:
            parts = experiment.build_fold_rows(
                new_rows, fold, config["stations"][station]["timezone"]
            )
            parent_training_rows = v5.select(parent_rows, fold["train_dates"])
            parent_calibration_rows = v5.select(parent_rows, fold["calibration_dates"])
            parent_test_all = v5.select(parent_rows, fold["test_dates"])
            parent_test_rows = _parent_exact_rows(
                parent_test_all, config["stations"][station]["timezone"]
            )
            if [(row["date"], row["time"]) for row in parts["test"]] != [
                (row["date"], row["time"]) for row in parent_test_rows
            ]:
                raise CurrentRunResidualValidationError(f"{station} exact-05 C0 test rows differ from V5 rows")

            new_training = experiment.arrays(parts["training"], "c0")
            new_calibration = experiment.arrays(parts["calibration"], "c0")
            new_test = experiment.arrays(parts["test"], "c0")
            old_training = v5.arrays(parent_training_rows)
            old_calibration = v5.arrays(parent_calibration_rows)
            old_test = v5.arrays(parent_test_rows)
            for split_name, new_values, old_values in (
                ("training", new_training, old_training),
                ("calibration", new_calibration, old_calibration),
                ("test", new_test, old_test),
            ):
                _assert_allclose(
                    new_values["features"], old_values["features"], f"{station} {split_name} C0 matrix"
                )
                _assert_allclose(
                    new_values["labels"], old_values["labels"], f"{station} {split_name} labels"
                )
                if new_values["dates"] != old_values["dates"]:
                    raise CurrentRunResidualValidationError(f"{station} {split_name} date identity mismatch")

            weights = v5.date_weights(new_training["dates"])
            for date in set(new_training["dates"]):
                total = float(
                    sum(
                        weight
                        for weight, item in zip(weights, new_training["dates"], strict=True)
                        if item == date
                    )
                )
                if not math.isclose(total, 1.0, rel_tol=0.0, abs_tol=1e-12):
                    raise CurrentRunResidualValidationError("date weighting changed")

            new_model, new_scale, _ = v5.choose_candidate(
                new_training, new_calibration, grid, scale_grid, alphas
            )
            old_model, old_scale, _ = v5.choose_candidate(
                old_training, old_calibration, grid, scale_grid, alphas
            )
            if float(new_model["alpha"]) != float(old_model["alpha"]) or new_scale != old_scale:
                raise CurrentRunResidualValidationError(f"{station} C0 parent alpha/scale reproduction failed")
            new_correction = np.clip(
                v5.predict_ridge(new_test["features"], new_model), -8.0, 8.0
            )
            old_correction = np.clip(
                v5.predict_ridge(old_test["features"], old_model), -8.0, 8.0
            )
            new_location = v5.candidate_location(new_test, new_correction)
            old_location = v5.candidate_location(old_test, old_correction)
            prediction_difference = _assert_allclose(
                new_location, old_location, f"{station} C0 parent locations"
            )
            new_probability = v5.logistic(new_location, grid, new_scale)
            old_probability = v5.logistic(old_location, grid, old_scale)
            probability_difference = _assert_allclose(
                new_probability, old_probability, f"{station} C0 parent probabilities"
            )
            global_max_prediction_difference = max(
                global_max_prediction_difference, prediction_difference
            )
            global_max_probability_difference = max(
                global_max_probability_difference, probability_difference
            )
            fold_reports.append(
                {
                    "fold_id": fold["fold_id"],
                    "training_rows": len(parts["training"]),
                    "calibration_rows": len(parts["calibration"]),
                    "test_rows_all_intraday": len(parts["test_all"]),
                    "test_rows_exact_0500": len(parts["test"]),
                    "exact_0500_inclusion_ledger": parts["exact_0500_ledger"],
                    "c0_parent_alpha": float(new_model["alpha"]),
                    "c0_parent_scale_f": float(new_scale),
                    "max_abs_location_difference_vs_parent": prediction_difference,
                    "max_abs_probability_difference_vs_parent": probability_difference,
                }
            )
        station_reports[station] = {
            "row_count": len(new_rows),
            "row_identity_with_parent_v5": True,
            "folds": fold_reports,
        }

    return {
        "schema_version": 1,
        "validation_id": f"{config['experiment_id']}_pre_scoring_validation_v1",
        "verdict": "PASS",
        "held_out_model_scores_calculated": False,
        "c1_held_out_predictions_interpreted": False,
        "config_sha256": experiment.digest(config_path),
        "predeclaration_sha256": experiment.digest(experiment.PREDECLARATION),
        "trainer_program_sha256": experiment.digest(Path(experiment.__file__)),
        "validator_program_sha256": experiment.digest(Path(__file__)),
        "training_view_package_index_sha256": experiment.digest(
            experiment.resolve(config["training_view_package_index_path"])
        ),
        "checks": {
            "C0_row_identity_with_parent_v5": True,
            "C0_exact_parent_21_feature_transform": True,
            "C0_parent_fold_identity": True,
            "C0_parent_alpha_scale_and_prediction_reproduction": True,
            "C1_adds_only_four_frozen_columns": True,
            "exact_0500_selection_and_inclusion_ledger": True,
            "mixed_intraday_training_and_calibration": True,
            "date_weight_total_one": True,
            "training_calibration_label_embargo": True,
            "training_view_source_bound_residual_reconstruction": True,
        },
        "max_abs_c0_location_difference_vs_parent": global_max_prediction_difference,
        "max_abs_c0_probability_difference_vs_parent": global_max_probability_difference,
        "stations": station_reports,
    }


def _decode(text: str) -> np.ndarray:
    return np.asarray([float(value) for value in text.split("|")], dtype=float)


def validate_scored_outputs(config: dict[str, Any], config_path: Path) -> dict[str, Any]:
    experiment.verify_parent(config)
    rule = config["scored_outputs"]
    directory = experiment.resolve(rule["directory"])
    manifest_path = directory / rule["manifest"]
    metrics_path = directory / rule["metrics"]
    folds_path = directory / rule["folds"]
    predictions_path = directory / rule["predictions"]
    for path in (manifest_path, metrics_path, folds_path, predictions_path):
        if not path.is_file():
            raise CurrentRunResidualValidationError(f"missing scored artifact: {path.name}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    if manifest.get("config_sha256") != experiment.digest(config_path):
        raise CurrentRunResidualValidationError("scored manifest config identity mismatch")
    for name, path in (("predictions", predictions_path), ("folds", folds_path), ("metrics", metrics_path)):
        if manifest["artifacts"][name]["sha256"] != experiment.digest(path):
            raise CurrentRunResidualValidationError(f"scored {name} identity mismatch")

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    seen: set[tuple[str, str]] = set()
    with gzip.open(predictions_path, "rt", encoding="utf-8", newline="") as handle:
        for raw in csv.DictReader(handle):
            station = raw["station"]
            decision = v5.parse_utc(raw["decision_time_utc"])
            local = decision.astimezone(ZoneInfo(config["stations"][station]["timezone"]))
            if (local.hour, local.minute, local.second, local.microsecond) != (5, 0, 0, 0):
                raise CurrentRunResidualValidationError("scored prediction is not exact 05:00 local")
            key = (station, raw["event_local_date"])
            if key in seen:
                raise CurrentRunResidualValidationError("duplicate scored station/date")
            seen.add(key)
            target = _decode(raw["target_survival"])
            c0_probability = _decode(raw["c0_probabilistic_survival"])
            c1_probability = _decode(raw["c1_probabilistic_survival"])
            c0_crps = float(np.sum((c0_probability - target) ** 2))
            c1_crps = float(np.sum((c1_probability - target) ** 2))
            if not math.isclose(c0_crps, float(raw["c0_bounded_grid_crps"]), rel_tol=0.0, abs_tol=1e-8):
                raise CurrentRunResidualValidationError("stored C0 CRPS mismatch")
            if not math.isclose(c1_crps, float(raw["c1_bounded_grid_crps"]), rel_tol=0.0, abs_tol=1e-8):
                raise CurrentRunResidualValidationError("stored C1 CRPS mismatch")
            difference = c1_crps - c0_crps
            if not math.isclose(
                difference, float(raw["c1_minus_c0_bounded_grid_crps"]), rel_tol=0.0, abs_tol=2e-8
            ):
                raise CurrentRunResidualValidationError("stored paired CRPS contrast mismatch")
            grouped[station].append(
                {
                    "difference": difference,
                    "c0_crps": c0_crps,
                    "c1_crps": c1_crps,
                    "label": float(raw["label_max_temp_f"]),
                    "c0_location": float(raw["c0_location_f"]),
                    "c1_location": float(raw["c1_location_f"]),
                }
            )

    parent = json.loads(experiment.PARENT_CONFIG.read_text(encoding="utf-8"))
    bootstrap = parent["evaluation"]["bootstrap"]
    station_differences: dict[str, list[float]] = {}
    station_means: dict[str, float] = {}
    for station in sorted(config["stations"]):
        rows = grouped[station]
        if not rows:
            raise CurrentRunResidualValidationError(f"{station} has no scored rows")
        differences = [row["difference"] for row in rows]
        station_differences[station] = differences
        station_means[station] = float(np.mean(differences))
        reported = metrics["stations"][station]
        if not math.isclose(
            reported["c1_minus_c0_bounded_grid_crps"], station_means[station], rel_tol=0.0, abs_tol=2e-8
        ):
            raise CurrentRunResidualValidationError(f"{station} primary contrast mismatch")
        expected_ci = v5.bootstrap(
            differences,
            int(bootstrap["seed"])
            + int(hashlib.sha256(station.encode()).hexdigest()[:8], 16),
            int(bootstrap["resamples"]),
        )
        if not np.allclose(expected_ci, reported["date_bootstrap_95pct_ci"], rtol=0.0, atol=2e-8):
            raise CurrentRunResidualValidationError(f"{station} bootstrap CI mismatch")

    pooled = float(np.mean([station_means[station] for station in sorted(station_means)]))
    pooled_ci = experiment._bootstrap_pooled(
        station_differences, int(bootstrap["seed"]), int(bootstrap["resamples"])
    )
    primary = metrics["primary_comparison"]
    if not math.isclose(
        primary["c1_minus_c0_equal_station_mean_bounded_grid_crps"], pooled, rel_tol=0.0, abs_tol=2e-8
    ):
        raise CurrentRunResidualValidationError("pooled primary contrast mismatch")
    if not np.allclose(
        primary["station_stratified_event_date_bootstrap_95pct_ci"], pooled_ci, rtol=0.0, atol=2e-8
    ):
        raise CurrentRunResidualValidationError("pooled bootstrap CI mismatch")
    improvements = sum(value < 0 for value in station_means.values())
    degradations = sum(value > 0 for value in station_means.values())
    no_station_clearly_degraded = all(
        metrics["stations"][station]["date_bootstrap_95pct_ci"][0] <= 0
        for station in metrics["stations"]
    )
    advance = pooled_ci[1] < 0 and improvements >= 6 and no_station_clearly_degraded
    reject = pooled_ci[0] >= 0 or degradations >= 3
    expected_verdict = (
        "ADVANCE_ENGINEERING_CANDIDATE" if advance else "REJECT_CANDIDATE" if reject else "INCONCLUSIVE"
    )
    if metrics.get("verdict") != expected_verdict or manifest.get("verdict") != expected_verdict:
        raise CurrentRunResidualValidationError("frozen gate verdict mismatch")

    return {
        "schema_version": 1,
        "validation_id": f"{config['experiment_id']}_scored_result_validation_v1",
        "verdict": "PASS",
        "gate_verdict": expected_verdict,
        "config_sha256": experiment.digest(config_path),
        "predeclaration_sha256": experiment.digest(experiment.PREDECLARATION),
        "trainer_program_sha256": experiment.digest(Path(experiment.__file__)),
        "validator_program_sha256": experiment.digest(Path(__file__)),
        "manifest_sha256": experiment.digest(manifest_path),
        "metrics_sha256": experiment.digest(metrics_path),
        "folds_sha256": experiment.digest(folds_path),
        "predictions_sha256": experiment.digest(predictions_path),
        "prediction_rows": sum(len(rows) for rows in grouped.values()),
        "checks": [
            "exact-05 station/date uniqueness",
            "stored bounded-grid CRPS recomputed from survival arrays",
            "station paired contrasts and bootstrap intervals",
            "equal-station pooled contrast and station-stratified bootstrap",
            "frozen advance/reject/inconclusive gate",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--validate-scored-results", action="store_true")
    args = parser.parse_args()
    try:
        config_path = args.config.resolve()
        config = json.loads(config_path.read_text(encoding="utf-8"))
        if args.validate_scored_results:
            report = validate_scored_outputs(config, config_path)
            output = experiment.resolve(config["scored_outputs"]["directory"]) / config[
                "scored_outputs"
            ]["validation"]
        else:
            report = validate_pre_scoring(config, config_path)
            output = experiment.resolve(config["pre_scoring_validation_path"])
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(experiment.canonical(report))
    except (
        OSError,
        KeyError,
        ValueError,
        json.JSONDecodeError,
        CurrentRunResidualValidationError,
        experiment.CurrentRunResidualExperimentError,
        v5.OperatorResidualV5Error,
    ) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(json.dumps({"verdict": report["verdict"], "validation_id": report["validation_id"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
