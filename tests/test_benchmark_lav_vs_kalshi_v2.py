import importlib.util
import math
from pathlib import Path

import pytest


MODULE_PATH = Path(__file__).parents[1] / "scripts/research/benchmark_lav_vs_kalshi_v2.py"
SPEC = importlib.util.spec_from_file_location("benchmark_lav_vs_kalshi_v2", MODULE_PATH)
benchmark = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(benchmark)


def definitions():
    return {
        "L": ("less", "", "51"),
        "B1": ("between", "51", "52"),
        "B2": ("between", "53", "54"),
        "B3": ("between", "55", "56"),
        "B4": ("between", "57", "58"),
        "G": ("greater", "58", ""),
    }


def test_generic_partition_and_temperature_mapping():
    contracts = benchmark.validate_contracts(definitions())
    masses = benchmark.weather_partition(55.25, 1.2, contracts)
    assert len(masses) == 6
    assert all(value >= 0 for value in masses)
    assert math.isclose(sum(masses), 1.0, abs_tol=1e-12)
    assert benchmark.winner_from_temperature(50.0, contracts) == 0
    assert benchmark.winner_from_temperature(51.0, contracts) == 1
    assert benchmark.winner_from_temperature(58.0, contracts) == 4
    assert benchmark.winner_from_temperature(59.0, contracts) == 5


def test_partition_matches_integer_survival_thresholds():
    contracts = benchmark.validate_contracts(definitions())
    location, scale = 55.25, 1.2
    survival = lambda threshold: 1 / (1 + math.exp(-(location - threshold) / scale))
    expected = [
        1 - survival(51),
        survival(51) - survival(53),
        survival(53) - survival(55),
        survival(55) - survival(57),
        survival(57) - survival(59),
        survival(59),
    ]
    assert benchmark.weather_partition(location, scale, contracts) == pytest.approx(expected)


def test_partition_rejects_gap():
    broken = definitions()
    broken["B2"] = ("between", "54", "55")
    with pytest.raises(benchmark.BenchmarkError):
        benchmark.validate_contracts(broken)


def test_forward_selector_uses_first_complete_state_and_latest_quotes():
    contracts = benchmark.validate_contracts(definitions())
    first = [100, 120, 180, 240, 300, 600]
    quotes = {}
    for contract, timestamp in zip(contracts, first):
        entries = [(timestamp, {"bid": ".1", "ask": ".2"})]
        if timestamp == 100:
            entries.append((550, {"bid": ".2", "ask": ".3"}))
        quotes[contract["ticker"]] = {
            "entries": entries,
            "timestamps": [item[0] for item in entries],
        }
    event = {"contracts": contracts, "quotes": quotes}
    selected = benchmark.select_forward_state(event, 100, cap_seconds=900)
    assert selected is not None
    assert selected["completion_epoch"] == 600
    assert selected["completion_delay_seconds"] == 500
    assert selected["selected"][0][0] == 550
    assert benchmark.select_forward_state(event, 100, cap_seconds=499) is None


def test_forward_selector_never_carries_a_predecision_quote():
    contracts = benchmark.validate_contracts(definitions())
    quotes = {}
    for index, contract in enumerate(contracts):
        times = [90, 110 + index]
        entries = [(timestamp, {"bid": ".1", "ask": ".2"}) for timestamp in times]
        quotes[contract["ticker"]] = {"entries": entries, "timestamps": times}
    selected = benchmark.select_forward_state({"contracts": contracts, "quotes": quotes}, 100)
    assert selected is not None
    assert min(timestamp for timestamp, _ in selected["selected"]) >= 100


def test_scores_and_normalization():
    probability, raw_sum = benchmark.normalize([0.1, 0.2, 0.3, 0.2, 0.1, 0.1])
    assert math.isclose(raw_sum, 1.0)
    assert benchmark.rps([0, 0, 1, 0, 0, 0], 2) == 0
    assert benchmark.vector_metrics(probability, 2)["winning_probability"] == pytest.approx(0.3)
