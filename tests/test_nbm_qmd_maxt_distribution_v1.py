import math
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "research"))
import nbm_qmd_maxt_distribution as distribution  # noqa: E402


def test_piecewise_crps_matches_midpoint_pinball_integration():
    quantiles = [40.0, 43.0, 47.0, 51.0, 56.0]
    observation = 49.0
    exact = distribution.crps_from_quantiles(quantiles, observation)
    levels, values = distribution.quantile_nodes(quantiles)
    steps = 100_000
    total = 0.0
    segment = 0
    for index in range(steps):
        p = (index + 0.5) / steps
        while segment < len(levels) - 2 and p > levels[segment + 1]:
            segment += 1
        p0, p1 = levels[segment], levels[segment + 1]
        q0, q1 = values[segment], values[segment + 1]
        forecast = q0 + (q1 - q0) * (p - p0) / (p1 - p0)
        pinball = p * (observation - forecast) if observation >= forecast else (1 - p) * (forecast - observation)
        total += 2 * pinball / steps
    assert exact == pytest.approx(total, abs=2e-5)


def test_point_distribution_crps_and_logistic_center_crps():
    assert distribution.crps_from_quantiles([55, 55, 55, 55, 55], 58) == pytest.approx(3.0)
    assert distribution.crps_from_quantiles([55, 55, 55, 55, 55], 50) == pytest.approx(5.0)
    assert distribution.logistic_crps(70, 70, 2) == pytest.approx(2 * math.log(2) * 2 - 2)


def test_integer_survival_brackets_and_canonical_rps():
    quantiles = [50, 50, 50, 50, 50]
    assert distribution.integer_survival(quantiles, 50) == pytest.approx(1.0)
    assert distribution.integer_survival(quantiles, 51) == pytest.approx(0.0)
    contracts = [
        {"kind": "less", "floor": None, "cap": 51},
        {"kind": "between", "floor": 51, "cap": 52},
        {"kind": "between", "floor": 53, "cap": 54},
        {"kind": "between", "floor": 55, "cap": 56},
        {"kind": "between", "floor": 57, "cap": 58},
        {"kind": "greater", "floor": 58, "cap": None},
    ]
    probabilities = distribution.bracket_probabilities(quantiles, contracts)
    assert probabilities == pytest.approx([1, 0, 0, 0, 0, 0])
    assert sum(probabilities) == pytest.approx(1)
    assert distribution.ranked_probability_score([0, 0, 0, 1, 0, 0], 3) == pytest.approx(0)


def test_invalid_quantiles_and_contract_partitions_fail_closed():
    with pytest.raises(distribution.DistributionError, match="cross"):
        distribution.quantile_nodes([1, 2, 4, 3, 5])
    with pytest.raises(distribution.DistributionError, match="partition"):
        distribution.bracket_probabilities(
            [50, 50, 50, 50, 50],
            [{"kind": "between", "floor": 1, "cap": 2}] * 6,
        )

