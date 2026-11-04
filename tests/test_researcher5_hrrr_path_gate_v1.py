from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/research"))
import score_researcher5_hrrr_path_gate_v1 as s


def test_gated_HRRR_forecast_only_when_heating_peak_is_ahead():
    assert s.feature_row([180, -2, 2, 3], 11).tolist() == pytest.approx([1, .5, .75, 0, -.5])
    assert np.array_equal(s.feature_row([60, -2, 2, 3], 11), np.zeros(5))
    assert np.array_equal(s.feature_row([481, -2, 2, 3], 11), np.zeros(5))
    assert np.array_equal(s.feature_row([180, -2, 2, .9], 11), np.zeros(5))
    assert np.array_equal(s.feature_row([180, -2, 2, 3], 16), np.zeros(5))
    assert np.array_equal(s.feature_row([float("nan"), -2, 2, 3], 11), np.zeros(5))
    assert s.feature_row([180, -40, 40, 100], 11).tolist() == pytest.approx([1, 2, 2, 0, -2])


def test_calibration_labels_ready_before_first_test_day_not_just_event_date():
    # Local civil clock fixed within the label-delay contract; tested UTC.
    ready = s.label_available("America/Chicago", "2026-03-05")
    assert ready == datetime(2026, 3, 7, 6, tzinfo=timezone.utc)
    # March 8 DST transition must not silently shift fixed-LST settlement.
    dst = s.label_available("America/Chicago", "2026-03-07")
    assert dst > ready
    assert dst.tzinfo == timezone.utc


def test_ridge_head_zero_when_unobserved_and_original_floor_retained():
    x = np.zeros((20, 5))
    residual = np.ones(20) * 5
    beta = s.fit_head(x, residual, ["2026-02-01"] * 20, lambda dates: np.ones(len(dates))/len(dates))
    assert np.all(beta == 0.)
    loc, delta = s.location_adjust(np.asarray([80., 77.]), np.asarray([78., 78.]),
                                   np.zeros((2, 5)), np.ones(5))
    assert np.array_equal(delta, np.zeros(2))
    assert np.array_equal(loc, [80., 78.])


def test_head_fixed_penalty_and_maximum_one_degree_change():
    x = np.ones((200, 5))
    y = np.ones(200) * 30
    beta = s.fit_head(x, y, ["2026-02-01"] * 200, lambda dates: np.ones(len(dates)))
    b = np.asarray([80.])
    loc, corr = s.location_adjust(b, np.asarray([75.]), np.ones((1, 5)), beta)
    assert corr[0] == pytest.approx(1.)
    assert loc[0] == pytest.approx(81.)
