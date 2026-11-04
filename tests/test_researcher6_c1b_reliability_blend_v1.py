"""Synthetic checks for the frozen walk-forward C1+B reliability experiment."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pytest


PATH = Path(__file__).resolve().parents[1] / "scripts/research/score_researcher6_c1b_reliability_blend_v1.py"
SPEC = importlib.util.spec_from_file_location("researcher6_blend", PATH)
assert SPEC is not None and SPEC.loader is not None
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)


def test_analytic_weight_defaults_to_b_without_safe_history():
    c = np.full((1, 71), 0.2)
    b = np.full((1, 71), 0.8)
    target = np.full((1, 71), 0.2)
    assert MOD.fit_weight(np.array([], dtype=int), c, b, target, ["2026-01-01"]) == 1
    weight = MOD.fit_weight(np.array([0]), c, b, target, ["2026-01-01"])
    assert 0 < weight < 0.01


def test_train_only_from_previous_folds_with_seven_day_lag():
    stations = [f"ST{i}" for i in range(8)]
    keys = [
        (station, fold, day, "2026-01-12T12:00:00Z")
        for station in stations
        for fold, day in [(1, "2026-01-01"), (2, "2026-01-05"), (3, "2026-01-12")]
    ]
    # C has perfect survival; B is worse. Fold 2 is too soon to use fold 1.
    c = np.full((len(keys), 71), 0.2)
    b = np.full((len(keys), 71), 0.8)
    target = np.full((len(keys), 71), 0.2)
    result, metadata = MOD.walk_forward(keys, c, b, target)
    for station in stations:
        assert metadata[(station, 1)]["weight_B"] == 1
        assert metadata[(station, 2)]["weight_B"] == 1
        assert metadata[(station, 2)]["previous_fold_rows_used"] == 0
        assert metadata[(station, 3)]["previous_fold_rows_used"] == 2
        assert metadata[(station, 3)]["weight_B"] < 0.01
    assert np.isfinite(result).all()


def test_monotone_mixture_and_integer_contract_mapping():
    c = MOD.logistic_survival(np.array([66.0]), np.array([1.0]))
    b = MOD.logistic_survival(np.array([68.0]), np.array([1.5]))
    p = 0.4 * c + 0.6 * b
    low, bracket, high = MOD.map_contracts(p, floor=65, ceiling=70)
    assert all(np.min(x) >= 0 and np.max(x) <= 1 for x in (low, bracket, high))
    assert np.all(np.diff(p, axis=1) <= 0)
    assert np.allclose(bracket, p[:, 25] - p[:, 31])  # S(65)-S(71)
    with pytest.raises(ValueError):
        MOD.map_contracts(p, floor=70, ceiling=65)
