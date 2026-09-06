from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pytest


ROOT = Path(__file__).resolve().parent.parent
PROGRAM = ROOT / "scripts/research/validate_intraday_probability_model_v5_conditional_width.py"
SPEC = importlib.util.spec_from_file_location("validate_v5_conditional_width", PROGRAM)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_date_weights_give_each_date_equal_total_weight() -> None:
    dates = ["a", "a", "a", "b"]
    result = MODULE.weights(dates)
    assert np.sum(result[:3]) == pytest.approx(result[3])


def test_independent_ridge_recovers_constant_log_error() -> None:
    matrix = np.asarray([[0.0], [1.0], [2.0]])
    target = np.asarray([math_value := 1.25, math_value, math_value])
    model = MODULE.fit_ridge(matrix, target, ["a", "b", "c"], 1.0)
    assert model["intercept"] == pytest.approx(1.25)
    assert model["coefficients"][0] == pytest.approx(0.0)


@pytest.mark.parametrize("value", ["0|0.5|1", "1|nan|0", "1.1|0.5|0", "1|0.5"])
def test_vector_rejects_bad_survival_probabilities(value: str) -> None:
    with pytest.raises(MODULE.ConditionalWidthValidationError):
        MODULE.vector(value, 3, "fixture")


def test_close_rejects_material_difference() -> None:
    with pytest.raises(MODULE.ConditionalWidthValidationError):
        MODULE.close(1.0, 1.1, "fixture")
