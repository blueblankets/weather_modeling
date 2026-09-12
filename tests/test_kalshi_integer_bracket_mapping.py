import importlib.util
import math
from pathlib import Path

import pytest


PATH = Path(__file__).parents[1] / "scripts/research/kalshi_integer_bracket_mapping.py"
SPEC = importlib.util.spec_from_file_location("kalshi_integer_bracket_mapping", PATH)
mapping = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(mapping)


def contracts():
    return [
        {"kind": "less", "floor": None, "cap": 51},
        {"kind": "between", "floor": 51, "cap": 52},
        {"kind": "between", "floor": 53, "cap": 54},
        {"kind": "between", "floor": 55, "cap": 56},
        {"kind": "between", "floor": 57, "cap": 58},
        {"kind": "greater", "floor": 58, "cap": None},
    ]


def test_manual_integer_survival_mapping():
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
    actual = mapping.bracket_probabilities(location, scale, contracts())
    assert actual == pytest.approx(expected)
    assert sum(actual) == pytest.approx(1.0)


def test_invalid_partition_fails_closed():
    broken = contracts()
    broken[-1] = {"kind": "unknown", "floor": 58, "cap": None}
    with pytest.raises(mapping.BracketMappingError):
        mapping.bracket_probabilities(55.25, 1.2, broken)

