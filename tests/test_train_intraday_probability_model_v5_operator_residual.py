from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parent.parent
PROGRAM = ROOT / "scripts/research/train_intraday_probability_model_v5_operator_residual.py"
SPEC = importlib.util.spec_from_file_location("operator_residual_v5", PROGRAM)
assert SPEC and SPEC.loader
V5 = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(V5)


def test_date_weights_give_each_date_equal_total_weight() -> None:
    dates = ["a", "a", "a", "b"]
    weights = V5.date_weights(dates)
    assert np.isclose(weights[:3].sum(), 1.0)
    assert np.isclose(weights[3:].sum(), 1.0)


def test_ridge_prediction_uses_train_only_preprocessing() -> None:
    matrix = np.asarray([[0.0], [1.0], [2.0], [3.0]])
    target = np.asarray([1.0, 3.0, 5.0, 7.0])
    model = V5.fit_ridge(matrix, target, ["a", "a", "b", "b"], 0.1)
    prediction = V5.predict_ridge(np.asarray([[4.0]]), model)
    assert prediction.shape == (1,)
    assert prediction[0] > 7.0
    assert np.isclose(model["medians"][0], 1.5)


def test_candidate_location_cannot_fall_below_observed_maximum() -> None:
    values = {
        "base": np.asarray([70.0, 75.0]),
        "maximum": np.asarray([70.0, 72.0]),
    }
    result = V5.candidate_location(values, np.asarray([-100.0, -100.0]))
    assert np.allclose(result, [70.0, 72.0])


def test_candidate_correction_is_clipped_to_frozen_range() -> None:
    values = {"base": np.asarray([70.0]), "maximum": np.asarray([60.0])}
    assert np.allclose(V5.candidate_location(values, np.asarray([100.0])), [78.0])


def test_logistic_survival_is_bounded_and_monotone() -> None:
    result = V5.logistic(
        np.asarray([70.0]), np.arange(65.0, 76.0), scale=2.0
    )[0]
    assert np.all((result >= 0.0) & (result <= 1.0))
    assert np.all(np.diff(result) <= 0.0)


def test_equal_date_mean_does_not_overweight_dense_date() -> None:
    values = np.asarray([0.0, 0.0, 0.0, 2.0])
    assert V5.equal_date_mean(values, ["a", "a", "a", "b"]) == 1.0
