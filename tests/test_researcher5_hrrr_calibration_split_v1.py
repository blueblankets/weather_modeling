"""Frozen #64 head selection: synthetic regression tests, no historical score."""
from __future__ import annotations

import hashlib
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/research"))
import score_researcher5_hrrr_calibration_split_v1 as model


def make_validation(vals, active_days=10):
    dates = [f"2026-03-{i+1:02d}" for i in range(10)]
    x = np.zeros((10, 5), dtype=float)
    x[:active_days, 0] = 1
    return model.split_activation(dates, x, np.asarray(vals, dtype=float))


def test_split_selection_is_date_equal_and_requires_two_successful_halves():
    success = make_validation([-.02]*10)
    assert success["active"] and success["date_wins"] == 10
    assert success["validation_dates"] == 10
    assert not make_validation([-.02]*5 + [.001]*5)["active"]
    assert not make_validation([-.01]*6 + [.001]*4)["active"]
    assert not make_validation([-.02]*10, active_days=4)["active"]
    assert not make_validation([0]*10)["active"]
    assert not model.split_activation(["2026-03-01"]*10, np.ones((10,5)), np.full(10,-.04))["active"]


def test_dates_for_head_uses_original_assumed_label_availability_and_actual_distinct_dates():
    dates = [f"2026-03-{i+1:02d}" for i in range(30)]
    cal = [{"date": day} for day in dates for _ in range(5)]
    eligible, early, late = model.dates_for_head(cal, "America/Chicago", datetime(2026,4,4,tzinfo=timezone.utc))
    assert len(eligible) == 150
    assert early == dates[:20] and late == dates[-10:]
    cal_short = cal[:17*5]
    _, early_short, late_short = model.dates_for_head(cal_short, "America/Chicago", datetime(2026,4,4,tzinfo=timezone.utc))
    assert len(early_short) == 7  # preserve KLAX-like insufficient support
    assert len(late_short) == 10
    cal_late = [{"date": "2026-03-30"}, {"date": "2026-03-31"}]
    eligible_late, _, _ = model.dates_for_head(cal_late, "America/Chicago", datetime(2026,3,31,8,tzinfo=timezone.utc))
    assert eligible_late == []


def test_same_physical_gate_in_original_and_split_head_and_B_fallback():
    physical = model.prior_head.feature_row([240., -3., 2., 4.], 10)
    assert len(physical) == 5 and physical[0] == 1.
    assert np.array_equal(model.prior_head.feature_row([500., -3., 2., 4.], 10), np.zeros(5))
    b = np.asarray([75., 80.])
    x = np.asarray([physical, np.zeros(5)])
    plus, delta = model.prior_head.location_adjust(b, np.asarray([74., 80.]), x, np.ones(5))
    assert delta[0] <= 1. and delta[1] == 0.
    assert plus[1] == b[1]


def test_preregistry_has_unchanged_precommit_hash_and_single_search_limit():
    m = model.verify_registry()
    committed = subprocess.run(["git", "show", "c21069d:experiments/registry/researcher5_hrrr_calibration_split_v1.json"],
                               cwd=ROOT, check=True, capture_output=True).stdout
    assert hashlib.sha256(committed).hexdigest() == model.REGISTRY_SHA
    assert hashlib.sha256(model.REGISTRY.read_bytes()).hexdigest() == model.REGISTRY_SHA
    assert m["search_limit"] == 1


def test_head_regression_uses_train_only_and_equal_date_weights():
    x = np.ones((40, 5), dtype=float)
    dates = ["2026-02-01"]*30 + ["2026-02-02"]*10
    target = np.r_[np.ones(30)*10., np.ones(10)*(-10.)]
    fitted = model.prior_head.fit_head(x, target, dates, lambda ds: np.asarray([1. / ds.count(d) for d in ds]))
    assert np.max(np.abs(fitted)) <= 1.0  # regularized balanced dates cancel
