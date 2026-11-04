"""Test the A/B/C mixing rule and its temporal label boundary."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/research/score_researcher6_abc_stacking_v1.py"
spec = importlib.util.spec_from_file_location("researcher6_abc", SCRIPT)
assert spec is not None and spec.loader is not None
model = importlib.util.module_from_spec(spec)
spec.loader.exec_module(model)


def test_no_prior_rows_defaults_to_frozen_b():
    a = np.full((1, 71), 0.0)
    b = np.full((1, 71), 0.8)
    c = np.full((1, 71), 0.6)
    truth = np.zeros((1, 71))
    assert model.choose_weights(np.array([], dtype=int), a, b, c, truth, ["2026-01-01"]) == (0.0, 1.0, 0.0)


def test_simplex_minimum_chooses_better_expert_and_favors_b_on_tie():
    a = np.full((2, 71), 0.0)
    b = np.full((2, 71), 0.8)
    c = np.full((2, 71), 0.6)
    target = np.zeros((2, 71))
    dates = ["2026-01-01", "2026-01-02"]
    assert model.choose_weights(np.array([0, 1]), a, b, c, target, dates) == (1.0, 0.0, 0.0)
    assert model.choose_weights(np.array([0, 1]), b, b, b, target, dates) == (0.0, 1.0, 0.0)


def test_fold_boundary_never_trains_on_a_current_or_recent_date():
    stations = [f"ST{i}" for i in range(8)]
    keys = [
        (station, str(fold), day, "2026-01-12T12:00:00Z")
        for station in stations
        for fold, day in [(1, "2026-01-01"), (2, "2026-01-05"), (3, "2026-01-12")]
    ]
    a = np.full((len(keys), 71), 0.0)
    b = np.full((len(keys), 71), 0.8)
    c = np.full((len(keys), 71), 0.6)
    truth = np.zeros((len(keys), 71))
    mixed, metadata = model.score_weights(keys, {"A": a, "B": b, "C": c}, truth)
    for station in stations:
        assert metadata[f"{station}/1"]["weights_A_B_C"] == [0.0, 1.0, 0.0]
        assert metadata[f"{station}/2"]["weights_A_B_C"] == [0.0, 1.0, 0.0]
        assert metadata[f"{station}/2"]["eligible_prior_rows"] == 0
        assert metadata[f"{station}/3"]["eligible_prior_rows"] == 2
        assert metadata[f"{station}/3"]["weights_A_B_C"] == [1.0, 0.0, 0.0]
    assert np.isfinite(mixed).all()
