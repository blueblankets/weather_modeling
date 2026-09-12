import importlib.util
import math
from pathlib import Path

import numpy as np
import pytest


PATH = Path(__file__).parents[1] / "scripts/research/train_settlement_aware_discrete_head_v1.py"
SPEC = importlib.util.spec_from_file_location("train_settlement_aware_discrete_head_v1", PATH)
head = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(head)


def test_centered_discrete_logistic_is_normalized_and_preserves_center():
    probability = head.centered_logistic_pmf(72.35, 1.25)
    assert probability.sum() == pytest.approx(1.0)
    assert probability @ head.SUPPORT == pytest.approx(72.35, abs=1e-9)
    assert np.all(probability >= 0)


def test_mean_tilt_preserves_shape_support_and_target():
    raw = np.zeros(len(head.SUPPORT))
    start = 70 - int(head.SUPPORT[0])
    raw[start:start + 5] = [0.1, 0.2, 0.4, 0.2, 0.1]
    result = head.tilt_to_mean(raw, 71.7)
    assert result.sum() == pytest.approx(1.0)
    assert result @ head.SUPPORT == pytest.approx(71.7, abs=1e-9)
    assert np.array_equal(result > 0, raw > 0)


def test_integer_pmf_sums_exact_contract_sets():
    probability = np.zeros(len(head.SUPPORT))
    for temperature, mass in ((50, 0.1), (51, 0.2), (52, 0.1), (53, 0.2), (55, 0.1), (58, 0.1), (59, 0.2)):
        probability[temperature - int(head.SUPPORT[0])] = mass
    row = {
        "contract_strike_types": "less|between|between|between|between|greater",
        "contract_floor_strikes": "|51|53|55|57|58",
        "contract_cap_strikes": "51|52|54|56|58|",
    }
    serialized = head.decode(head.encode(probability))
    assert head.contract_probabilities(serialized, row) == pytest.approx([0.1, 0.3, 0.2, 0.1, 0.1, 0.2])


def test_date_weights_give_each_date_equal_total_mass():
    rows = [{"date": "a"}, {"date": "a"}, {"date": "b"}]
    weights = head.date_weights(rows)
    assert weights.tolist() == pytest.approx([0.5, 0.5, 1.0])


def test_feature_contract_excludes_outcomes_and_market_values():
    forbidden = ("label", "result", "settlement", "market", "price", "bid", "ask", "future")
    assert len(head.HEAD_FEATURE_NAMES) == 49
    assert not [name for name in head.HEAD_FEATURE_NAMES if any(token in name for token in forbidden)]


def test_crps_is_zero_for_correct_integer_point_mass():
    probability = np.zeros((1, len(head.SUPPORT)))
    probability[0, 72 - int(head.SUPPORT[0])] = 1.0
    assert head.crps_rows(probability, np.asarray([72.0]))[0] == pytest.approx(0.0)
