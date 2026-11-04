"""High-value invariants for two-piece logistic composition and source gates."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/research"))
import score_researcher7_prequential_width_skew_v1 as skew_model  # noqa: E402


def test_skew_zero_matches_frozen_symmetric_center_width():
    center = np.array([50., 65., 88.])
    scale = np.array([1., 1.4, 1.8])
    zero = np.zeros_like(center)
    expected = skew_model.parent.prior.logistic_survival(center, scale)
    actual = skew_model.asymmetric_survival(center, scale, zero)
    np.testing.assert_allclose(actual, expected, rtol=0, atol=1e-12)
    np.testing.assert_allclose(
        skew_model.parent.prior.probability_masses(actual).sum(axis=1), 1
    )


def test_skew_keeps_median_and_normalizes_open_tails():
    center = np.array([65., 65.])
    scale = np.array([1., 1.])
    e = np.array([-.45, .45])
    actual = skew_model.asymmetric_survival(center, scale, e)
    assert actual.shape == (2, 71)
    assert actual[0, 25] == pytest.approx(.5)
    assert actual[1, 25] == pytest.approx(.5)
    assert np.all(np.diff(actual, axis=1) <= 0)
    probs = skew_model.parent.prior.probability_masses(actual)
    assert np.min(probs) >= 0
    np.testing.assert_allclose(probs.sum(axis=1), 1., atol=1e-12)
    assert actual[0, 20] > actual[1, 20]
    assert actual[0, 30] > actual[1, 30]


def test_central_90_interval_is_analytic_and_skew_asymmetric():
    center = np.array([70., 70.])
    scale = np.array([2., 2.])
    lo, hi = skew_model.central_interval_90(center, scale, np.array([0., .45]))
    assert lo[0] == pytest.approx(70. - 2.*np.log(19))
    assert hi[0] == pytest.approx(70. + 2.*np.log(19))
    assert lo[1] < lo[0]
    assert hi[1] < hi[0]


def test_invalid_scales_or_skews_fail_closed():
    with pytest.raises(ValueError):
        skew_model.asymmetric_survival(np.array([65.]), np.array([0.]), np.array([0.]))
    with pytest.raises(ValueError):
        skew_model.asymmetric_survival(np.array([65.]), np.array([1.]), np.array([1.]))
    with pytest.raises(ValueError):
        skew_model.asymmetric_survival(np.array([65.]), np.array([1.]), np.array([np.nan]))
