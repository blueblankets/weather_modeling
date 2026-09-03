from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parent.parent
PROGRAM = ROOT / "scripts/research/train_intraday_probability_model_v3_dense.py"
SPEC = importlib.util.spec_from_file_location("dense_v3", PROGRAM)
assert SPEC and SPEC.loader
MODEL = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODEL)


def test_dense_targets_come_from_bound_maximum_not_sparse_target_columns() -> None:
    thresholds = [68.0, 69.0, 70.0, 71.0]
    rows = [
        {
            "label_max_temp_f": 70.0,
            "y_ge_65": 0,
            "y_ge_70": 0,
            "y_ge_75": 1,
        }
    ]

    targets = MODEL.target_matrix(rows, thresholds)

    assert targets.tolist() == [[1.0, 1.0, 1.0, 0.0]]


def test_date_weighted_climatology_gives_each_date_one_vote() -> None:
    rows = [
        *[
            {"event_local_date": "2026-01-01", "label_max_temp_f": 75.0}
            for _ in range(50)
        ],
        {"event_local_date": "2026-01-02", "label_max_temp_f": 65.0},
    ]

    climatology = MODEL.date_weighted_climatology(rows, [70.0])

    assert climatology.tolist() == [0.5]


def test_conditional_width_changes_sharpness_without_breaking_distribution() -> None:
    x_location = np.zeros((2, 1))
    x_width = np.asarray([[-1.0], [1.0]])
    probabilities, scales = MODEL.predict_conditional_width(
        x_location=x_location,
        x_width=x_width,
        beta=np.zeros(1),
        bias=70.0,
        gamma=np.asarray([0.6]),
        log_scale_bias=np.log(4.0),
        thresholds=[68.0, 69.0, 70.0, 71.0, 72.0],
        minimum_scale=0.75,
        maximum_scale=12.0,
    )

    MODEL.verify_survival(probabilities, "conditional fixture")
    brackets = MODEL.survival_to_brackets(probabilities)
    assert scales[0] < scales[1]
    assert probabilities[0, 0] > probabilities[1, 0]
    assert probabilities[0, -1] < probabilities[1, -1]
    assert np.allclose(brackets.sum(axis=1), 1.0)


def test_positive_slope_calibration_preserves_threshold_order() -> None:
    raw = np.asarray([[0.95, 0.80, 0.52, 0.20, 0.03]])
    calibrated = MODEL.apply_shared_logit_calibrator(
        raw, slope=1.7, intercept=-0.25
    )

    MODEL.verify_survival(calibrated, "calibrated fixture")
    assert calibrated[0, 0] > calibrated[0, -1]


def test_dense_crps_penalizes_a_farther_temperature_miss() -> None:
    thresholds = np.arange(60.0, 81.0)
    y = (72.0 >= thresholds)[None, :].astype(float)
    one_degree_low = (71.0 >= thresholds)[None, :].astype(float)
    ten_degrees_low = (62.0 >= thresholds)[None, :].astype(float)

    near_score = MODEL.discrete_crps(y, one_degree_low)
    far_score = MODEL.discrete_crps(y, ten_degrees_low)

    assert near_score == 1.0
    assert far_score == 10.0
