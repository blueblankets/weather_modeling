import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd


PATH = Path(__file__).parents[1] / "scripts/research/benchmark_full_history_c1_vs_expanded_kalshi_v2.py"
SPEC = importlib.util.spec_from_file_location("bench", PATH)
M = importlib.util.module_from_spec(SPEC)
assert SPEC.loader
SPEC.loader.exec_module(M)


def ladder():
    rows = [
        ("L", "less", np.nan, 51),
        ("B1", "between", 51, 52),
        ("B2", "between", 53, 54),
        ("B3", "between", 55, 56),
        ("B4", "between", 57, 58),
        ("G", "greater", 58, np.nan),
    ]
    return pd.DataFrame(rows, columns=["bracket_ticker", "strike_type", "floor_strike", "cap_strike"])


def test_validate_contracts_and_integer_boundaries():
    contracts = M.validate_contracts(ladder())
    assert [M.contains(c, 50) for c in contracts] == [True, False, False, False, False, False]
    assert [M.contains(c, 51) for c in contracts] == [False, True, False, False, False, False]
    assert [M.contains(c, 58) for c in contracts] == [False, False, False, False, True, False]
    assert [M.contains(c, 59) for c in contracts] == [False, False, False, False, False, True]


def test_rps_perfect_and_wrong_extreme():
    assert M.rps(np.array([1, 0, 0, 0, 0, 0], dtype=float), 0) == 0
    assert M.rps(np.array([0, 0, 0, 0, 0, 1], dtype=float), 0) == 1


def test_invalid_ladder_fails_closed():
    bad = ladder()
    bad.loc[2, "floor_strike"] = 54
    try:
        M.validate_contracts(bad)
    except M.BenchmarkError:
        return
    raise AssertionError("invalid ladder accepted")
