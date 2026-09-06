from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pytest


ROOT = Path(__file__).resolve().parent.parent
PROGRAM = ROOT / "scripts/research/train_intraday_probability_model_v5_conditional_width.py"
SPEC = importlib.util.spec_from_file_location("v5_conditional_width", PROGRAM)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_multiplier_grid_is_exact_and_inclusive() -> None:
    values = MODULE.multiplier_grid({"start": 0.5, "end": 2.0, "step": 0.05})
    assert len(values) == 31
    assert values[0] == 0.5
    assert values[-1] == 2.0


def test_predict_scale_obeys_frozen_bounds() -> None:
    matrix = np.asarray([[0.0], [100.0]])
    model = {
        "alpha": 1.0,
        "medians": [0.0],
        "means": [0.0],
        "scales": [1.0],
        "intercept": 0.0,
        "coefficients": [1.0],
    }
    values = MODULE.predict_scale(matrix, model, 1.0, 0.75, 12.0)
    assert values.tolist() == [1.0, 12.0]


def test_logistic_rows_are_monotone_and_width_changes_uncertainty() -> None:
    grid = np.asarray([68.0, 69.0, 70.0, 71.0, 72.0])
    location = np.asarray([70.0, 70.0])
    probability = MODULE.logistic_rows(location, grid, np.asarray([1.0, 3.0]))
    assert np.all(np.diff(probability, axis=1) <= 0)
    assert probability[1, 0] < probability[0, 0]
    assert probability[1, -1] > probability[0, -1]


def test_central_coverage_responds_to_scale() -> None:
    labels = np.asarray([68.0, 72.0])
    locations = np.asarray([70.0, 70.0])
    assert MODULE.central_coverage(labels, locations, np.asarray([1.0, 1.0]), 0.5) == 0.0
    assert MODULE.central_coverage(labels, locations, np.asarray([3.0, 3.0]), 0.5) == 1.0


def test_numpy_gate_counts_are_castable_to_canonical_json() -> None:
    count = int(sum(np.mean(values) < 0 for values in [[-1.0], [1.0], [-0.5]]))
    assert MODULE.canonical({"station_point_improvements": count}) == b'{"station_point_improvements":2}\n'


@pytest.mark.parametrize("value", ["0|0.5|1", "1|nan|0", "1.2|0.5|0"])
def test_parent_probability_parser_fails_closed(value: str) -> None:
    with pytest.raises(MODULE.ConditionalWidthError):
        MODULE.parse_vector(value, 3, "fixture")
