from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/research"))
import score_researcher5_hrrr_signed_geometry_v1 as candidate


def test_signed_path_times_displacement_exact_physical_definitions():
    # HRRR offset +4F, other GFS/GEFS offsets 0/0 => d=+1.
    assert candidate.feature_row([180., -2., 3., 3.], 11., [4., 0., 0.]).tolist() == pytest.approx([.75, -.5, 0.])
    # Reversing relative HRRR placement must reverse predictor signs.
    assert candidate.feature_row([180., -2., 3., 3.], 11., [-4., 0., 0.]).tolist() == pytest.approx([-.75, .5, 0.])
    # Future issued forecast peak lead contributes independent signed term.
    assert candidate.feature_row([420., -2., 3., 3.], 11., [4., 0., 0.]).tolist() == pytest.approx([.75, -.5, 1.])


def test_missing_global_or_hrrr_forecast_or_a_or_off_gate_is_exact_B():
    missing = float("nan")
    zero = np.zeros(3)
    for args in (
        ([180., -2., 3., 3.], 11., [4., missing, missing]),
        ([180., -2., 3., 3.], 11., [missing, 0., 0.]),
        ([missing, -2., 3., 3.], 11., [4., 0., 0.]),
        ([60., -2., 3., 3.], 11., [4., 0., 0.]),
        ([180., -2., 3., .5], 11., [4., 0., 0.]),
        ([180., -2., 3., 3.], 16., [4., 0., 0.]),
        ([180., -2., 3., 3.], 11., [1., 1., 1.]),
    ):
        assert np.array_equal(candidate.feature_row(*args), zero)
    # Exactly one global NWP forecast is enough, with deterministic mean rule.
    assert candidate.feature_row([180., -2., 3., 3.], 11., [4., 0., missing])[0] == pytest.approx(.75)


def test_original_b_floor_and_fixed_delta_bound():
    head = np.array([10., 10., 10.])
    x = np.array([[.75, -.5, 1.], [0., 0., 0.]])
    loc, delta = candidate.location_adjust(np.array([80., 79.]), np.array([70., 79.]), x, head)
    assert abs(delta[0]) <= 1. and delta[1] == 0.
    assert loc[0] == pytest.approx(81.)
    assert loc[1] == pytest.approx(79.)


def test_weighted_calibration_head_uses_no_intercept_and_exact_alpha():
    x = np.zeros((20, 3))
    beta = candidate.fit_head(x, np.arange(20., dtype=float), ["2026-02-01"] * 20,
                              lambda days: np.ones(len(days))/len(days))
    assert np.array_equal(beta, np.zeros(3))
    with pytest.raises(RuntimeError, match="shape"):
        candidate.fit_head(np.zeros((20, 5)), np.ones(20), ["2026-02-01"] * 20,
                           lambda days: np.ones(len(days)))


def test_prescore_registry_hash_is_commit_pinned():
    path = candidate.REGISTRY
    assert hashlib.sha256(path.read_bytes()).hexdigest() == "777dcd91ee4d4aabdef065b03adeae2fab047511b5ca3ccaf29ed3d15716e625"
