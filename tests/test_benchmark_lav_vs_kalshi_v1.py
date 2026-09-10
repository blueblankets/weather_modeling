import importlib.util
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "benchmark_lav_vs_kalshi_v1",
    ROOT / "scripts/research/benchmark_lav_vs_kalshi_v1.py",
)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


def test_weather_partition_is_complete_and_ordered():
    probability = MODULE.weather_partition(70.0, 1.0)
    assert len(probability) == 6
    assert sum(probability) == pytest.approx(1.0)
    assert all(value >= 0 for value in probability)
    assert max(range(6), key=probability.__getitem__) == 3


@pytest.mark.parametrize(
    ("temperature", "winner"),
    [(65, 0), (66, 1), (67, 1), (68, 2), (69, 2), (70, 3), (71, 3), (72, 4), (73, 4), (74, 5)],
)
def test_integer_contract_boundaries(temperature, winner):
    assert MODULE.winner_from_temperature(float(temperature)) == winner


def test_ranked_probability_score_extremes():
    outcome = 3
    perfect = [0, 0, 0, 1, 0, 0]
    wrong_tail = [1, 0, 0, 0, 0, 0]
    assert MODULE.rps(perfect, outcome) == 0
    assert MODULE.rps(wrong_tail, outcome) == pytest.approx(3 / 5)


def test_normalize_preserves_relative_mass():
    probability, total = MODULE.normalize([0.1, 0.2, 0.3, 0.2, 0.1, 0.1])
    assert total == pytest.approx(1.0)
    assert probability[2] == pytest.approx(0.3)


def test_full_frozen_integration_is_deterministic():
    first_rows, first_coverage, first_metrics = MODULE.evaluate(ROOT)
    second_rows, second_coverage, second_metrics = MODULE.evaluate(ROOT)
    assert first_rows == second_rows
    assert first_coverage == second_coverage
    assert first_metrics == second_metrics
    assert first_coverage["candidate_decisions_by_lag"] == {"30": 114, "45": 114, "60": 114}
    assert first_metrics["verdicts"]["EXECUTABLE_VALUE"] == "NOT_TESTABLE_NO_SEQUENCE_LEVEL_BOOK"
