"""Invariants that would invalidate the new composition's probability output."""
import importlib.util
from pathlib import Path

import numpy as np
import pytest

SRC = Path(__file__).resolve().parents[1] / "scripts/research/score_researcher7_composite_center_width_v1.py"
spec = importlib.util.spec_from_file_location("r7_composition", SRC)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_probability_mass_from_logistic_survival_has_correct_tails():
    loc = np.array([65.0, 36.0, 112.0])
    scale = np.array([1.0, 2.0, 1.5])
    probs = module.logistic_survival(loc, scale)
    masses = module.probability_masses(probs)
    assert masses.shape == (3, 72)
    assert np.min(masses) >= 0
    np.testing.assert_allclose(masses.sum(axis=1), 1.0, atol=1e-12)
    assert probs[0, 25] == pytest.approx(0.5)
    assert masses[1, 0] > 0.8
    assert masses[2, -1] > 0.7


def test_crps_is_zero_for_nearly_point_forecast_on_integer_target():
    probs = module.logistic_survival(np.array([65.5]), np.array([0.001]))
    score = module.crps_grid(probs, np.array([65.0]))
    # An almost point mass between 65 and 66 predicts exactly integer-bin 65.
    assert score[0] == pytest.approx(0.0, abs=1e-8)
    perfect = module.logistic_survival(np.array([64.5]), np.array([0.001]))
    assert module.crps_grid(perfect, np.array([65.0]))[0] == pytest.approx(1.0, abs=1e-8)


def test_invalid_scales_fail_closed():
    with pytest.raises(ValueError, match="scale"):
        module.logistic_survival(np.array([65.0]), np.array([0.0]))
    with pytest.raises(ValueError, match="scale"):
        module.logistic_survival(np.array([65.0]), np.array([float("nan")]))
