from __future__ import annotations

import importlib.util
import json
from copy import deepcopy
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
PROGRAM = ROOT / "scripts/research/train_lav_native_feature_integration_v1.py"
SPEC = importlib.util.spec_from_file_location("train_lav_v1", PROGRAM)
assert SPEC and SPEC.loader
MODEL = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODEL)


def base_row(date: str, index: int) -> dict:
    base = 70.0 + index * 0.2
    return {
        "station": "TEST",
        "date": date,
        "time": f"2026-01-{index + 1:02d}T12:00:00Z",
        "label_available": f"2026-01-{index + 2:02d}T12:00:00Z",
        "label": base + (index % 3) - 1,
        "consensus": base,
        "maximum": base - 2,
        "base": base,
        "features": [float((index + column) % 7) for column in range(25)],
    }


def test_feature_artifact_is_exact_unique_and_complete_for_every_lag() -> None:
    config = json.loads(
        (ROOT / "reports/research/lav_native_feature_integration_v1/experiment.json").read_text(encoding="utf-8")
    )
    features, manifest = MODEL.load_features(config)
    assert sorted(features) == [30, 45, 60]
    assert all(len(rows) == 111577 for rows in features.values())
    assert manifest["checks"]["keys_unique_and_sorted"] is True
    assert manifest["checks"]["no_outcomes_or_labels_in_feature_artifact"] is True


def test_lav_join_does_not_mutate_or_multiply_c0_rows() -> None:
    original = {
        "station": "KATL", "date": "2026-01-01", "time": "2026-01-01T10:00:00Z",
        "features": [float(value) for value in range(21)],
    }
    feature = {
        "lav_remaining_max_minus_operator_base_f": "1.5",
        "lav_first_remaining_minus_current_temp_f": "-0.5",
        "forecast_age_minutes": "30",
        "is_missing_lav": "0",
    }
    untouched = deepcopy(original)
    enriched = MODEL.enrich_rows([original], "KATL", {("KATL", original["time"]): feature})
    assert original == untouched
    assert len(enriched) == 1
    assert enriched[0]["features"][:21] == original["features"]
    assert enriched[0]["features"][21:] == [1.5, -0.5, 30.0, 0.0]


def test_fold_fit_cannot_access_or_change_with_test_labels() -> None:
    training = [base_row(f"2026-01-{index + 1:02d}", index) for index in range(8)]
    calibration = [base_row(f"2026-02-{index + 1:02d}", index + 8) for index in range(4)]
    test = [base_row(f"2026-03-{index + 1:02d}", index + 12) for index in range(3)]
    grid = np.arange(40.0, 111.0, 1.0)
    scale_grid = np.asarray([1.0, 2.0, 3.0])
    first = MODEL.fit_candidate_fold(training, calibration, test, grid, scale_grid, [1.0, 10.0])
    changed_test = deepcopy(test)
    for row in changed_test:
        row["label"] += 1000
        row["features"] = [value * -50 for value in row["features"]]
    second = MODEL.fit_candidate_fold(training, calibration, changed_test, grid, scale_grid, [1.0, 10.0])
    for key in ("alpha", "intercept"):
        assert first[0][key] == second[0][key]
    for key in ("medians", "means", "scales", "coefficients"):
        assert np.array_equal(first[0][key], second[0][key])
    assert first[1] == second[1]
    assert first[2] == second[2]


def test_c0_artifact_hashes_remain_the_predeclared_baseline() -> None:
    config = json.loads(
        (ROOT / "reports/research/lav_native_feature_integration_v1/experiment.json").read_text(encoding="utf-8")
    )
    _baseline_config, paths = MODEL.PREP.baseline_inputs(config)
    assert MODEL.digest(Path(paths["predictions"])) == config["baseline"]["predictions_sha256"]
    reproduction = json.loads(
        (ROOT / "reports/research/lav_native_feature_integration_v1/BASELINE_REPRODUCTION.json").read_text(encoding="utf-8")
    )
    assert reproduction["verdict"] == "PASS_BYTE_IDENTICAL_CORRECTED_FIXED_LST_V5"
    assert reproduction["checks"]["LAV_data_entered_C0"] is False


def test_metric_summary_uses_json_native_gate_scalars() -> None:
    rows = []
    for station in ("A", "B"):
        for day in ("2026-01-01", "2026-01-02"):
            rows.append(
                {
                    "station": station,
                    "event_local_date": day,
                    "decision_time_utc": f"{day}T12:00:00Z",
                    "difference_crps_degf": -0.02,
                    "c0_crps_degf": 1.0,
                    "c1_crps_degf": 0.98,
                    "c0_abs_error_degf": 1.2,
                    "c1_abs_error_degf": 1.1,
                    "c0_survival_bias": 0.01,
                    "c1_survival_bias": 0.005,
                    "is_missing_lav": 0,
                    "coverage_label": "complete",
                    "forecast_age_minutes": 30,
                }
            )
    config = {
        "evaluation": {"bootstrap": {"resamples": 20, "seed": 7}}
    }
    result = MODEL.summarize_lag(rows, config, {"A": "UTC", "B": "UTC"})
    assert type(result["primary"]["station_point_improvements"]) is int
    assert type(result["primary"]["no_station_95pct_ci_entirely_above_zero"]) is bool
    json.dumps(result)


def test_secondary_mae_uses_equal_dates_not_dense_decision_weighting() -> None:
    rows = []
    for index in range(10):
        rows.append(
            {
                "station": "A", "event_local_date": "2026-01-01",
                "decision_time_utc": f"2026-01-01T{index:02d}:00:00Z",
                "difference_crps_degf": 0.0, "c0_crps_degf": 1.0, "c1_crps_degf": 1.0,
                "c0_abs_error_degf": 0.0, "c1_abs_error_degf": 0.0,
                "c0_survival_bias": 0.0, "c1_survival_bias": 0.0,
                "is_missing_lav": 0, "coverage_label": "complete", "forecast_age_minutes": 30,
            }
        )
    rows.append(
        {
            "station": "A", "event_local_date": "2026-01-02", "decision_time_utc": "2026-01-02T00:00:00Z",
            "difference_crps_degf": 0.0, "c0_crps_degf": 1.0, "c1_crps_degf": 1.0,
            "c0_abs_error_degf": 10.0, "c1_abs_error_degf": 8.0,
            "c0_survival_bias": 0.1, "c1_survival_bias": 0.08,
            "is_missing_lav": 0, "coverage_label": "complete", "forecast_age_minutes": 30,
        }
    )
    result = MODEL.summarize_lag(rows, {"evaluation": {"bootstrap": {"resamples": 20, "seed": 7}}}, {"A": "UTC"})
    assert result["stations"]["A"]["c0_center_mae_degf"] == 5.0
    assert result["stations"]["A"]["c1_center_mae_degf"] == 4.0
