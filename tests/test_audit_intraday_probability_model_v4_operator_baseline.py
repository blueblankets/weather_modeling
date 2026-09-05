from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parent.parent
PROGRAM = ROOT / "scripts/research/audit_intraday_probability_model_v4_operator_baseline.py"
SPEC = importlib.util.spec_from_file_location("operator_audit", PROGRAM)
assert SPEC and SPEC.loader
AUDIT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(AUDIT)


def test_operator_location_never_forgets_observed_peak() -> None:
    consensus = np.asarray([70.0, 82.0, 76.0])
    maximum_so_far = np.asarray([75.0, 78.0, 76.0])

    result = AUDIT.operator_location(consensus, maximum_so_far)

    assert result.tolist() == [75.0, 82.0, 76.0]


def test_scale_selection_uses_operator_location_and_smaller_tie() -> None:
    rows = [
        {"label": 75.0, "consensus": 70.0, "maximum_so_far": 75.0},
        {"label": 80.0, "consensus": 80.0, "maximum_so_far": 72.0},
    ]
    thresholds = np.asarray([75.0, 80.0])
    scales = np.asarray([0.75, 1.0, 1.25])

    selected, score = AUDIT.choose_scale(rows, thresholds, scales)

    expected = [
        np.mean(
            AUDIT.crps(
                AUDIT.targets(np.asarray([75.0, 80.0]), thresholds),
                AUDIT.logistic(np.asarray([75.0, 80.0]), thresholds, scale),
            )
        )
        for scale in scales
    ]
    assert selected == scales[int(np.argmin(expected))]
    assert score == min(expected)


def test_deterministic_operator_baseline_is_monotone() -> None:
    thresholds = np.arange(65.0, 81.0)
    probabilities = AUDIT.deterministic(np.asarray([74.0, 77.0]), thresholds)

    assert np.all(np.diff(probabilities, axis=1) <= 0)
