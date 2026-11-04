"""Chronology, leakage, fallback, and proper-probability checks."""

from __future__ import annotations

import importlib.util
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pytest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/research/score_researcher6_prequential_residual_v1.py"
SPEC = importlib.util.spec_from_file_location("prequential_candidate", SCRIPT)
assert SPEC and SPEC.loader
model = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(model)


def test_fixed_four_block_schedule_and_seven_day_gaps():
    c = date(2026, 1, 11)
    blocks = model.windows(c)
    assert len(blocks) == 4
    assert [x[0] for x in blocks] == [
        date(2025, 10, 12),
        date(2025, 11, 2),
        date(2025, 11, 23),
        date(2025, 12, 14),
    ]
    assert blocks[-1][1] == c - timedelta(days=7)
    for start, end, last_train in blocks:
        assert (end - start).days == 21
        assert (start - last_train).days == 7


def test_outer_and_inner_date_indices_disjoint_and_future_free():
    d = np.array(["2025-10-01", "2025-10-02", "2025-10-03", "2025-10-09"])
    train, target = model.choose_block_indices(
        d, date(2025, 10, 9), date(2025, 10, 10), date(2025, 10, 2)
    )
    assert train.tolist() == [0, 1]
    assert target.tolist() == [3]
    assert not np.intersect1d(train, target).size
    with pytest.raises(ValueError, match="chronological"):
        model.choose_block_indices(
            d, date(2025, 10, 9), date(2025, 10, 10), date(2025, 10, 11)
        )


class FakeV5:
    """Instrument temporary ridges to ensure every target is unseen."""

    def __init__(self):
        self.fitted_before = []

    def fit_ridge(self, features, target, dates, alpha):
        assert alpha == 10.
        assert len(features) == len(target) == len(dates)
        assert all(np.isfinite(target))
        self.fitted_before.append(max(dates))
        return {"train_end": max(dates)}

    def predict_ridge(self, x, ridge):
        return np.zeros(len(x), dtype=float)

    def candidate_location(self, values, correction):
        return np.maximum(values["maximum"], values["base"] + correction)

    def date_weights(self, dates):
        counts = {d: dates.count(d) for d in set(dates)}
        return np.asarray([1 / counts[d] for d in dates])


def sample_history(completely_observed: bool):
    c = date(2026, 1, 11)
    days = [c - timedelta(days=200-i) for i in range(193)]
    d = [day.isoformat() for day in days for _ in range(15)]
    x = np.full((len(d), 29), 0.0)
    if not completely_observed:
        x[:, -4:] = np.nan
    # Not an actual weather example, only chronology/testing.
    return c, {
        "features": x,
        "labels": np.full(len(d), 70.),
        "base": np.full(len(d), 68.),
        "maximum": np.full(len(d), 65.),
        "dates": d,
    }


def test_oof_booster_only_uses_prior_dates_and_does_not_reuse_targets():
    c, example = sample_history(True)
    dummy = FakeV5()
    booster, info = model.train_oof_booster(dummy, example, c)
    assert booster is not None
    assert info["disabled_no_B_support"] is False
    assert info["oof_target_dates"] == 84
    assert info["oof_complete_B_dates"] == 84
    assert len(dummy.fitted_before) == 4
    for last_training_date, block in zip(dummy.fitted_before, info["blocks"]):
        assert last_training_date <= block["latest_allowed_ridge_train_date"]
        assert block["actual_last_ridge_train_date"] < block["target_first_date"]
        assert block["target_end_exclusive"] <= (c-timedelta(days=7)).isoformat()
    assert info["oof_row_disjoint"]


def test_source_sparse_fold_disables_booster_without_dropping_decisions():
    c, example = sample_history(False)
    booster, info = model.train_oof_booster(FakeV5(), example, c)
    assert booster is None
    assert info["disabled_no_B_support"] is True
    assert info["oof_complete_B_dates"] == 0


def test_survival_and_integer_bracket_normalization():
    grid = model.GRID
    survival = 1 / (1 + np.exp((grid[None, :] - np.array([68, 74])[:, None]) / 1.5))
    model.check_survival(survival)
    bad = survival.copy()
    bad[:, 30] = 2.0
    with pytest.raises(ValueError):
        model.check_survival(bad)
