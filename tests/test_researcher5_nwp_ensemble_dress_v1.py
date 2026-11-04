"""Before-score tests for the no-fit, fixed NWP-geometry dressing protocol."""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT / "scripts/research"))
import score_researcher5_nwp_ensemble_dress_v1 as s


def test_registry_and_no_fitting_fixed_model_parameters():
    assert hashlib.sha256(s.REG.read_bytes()).hexdigest() == s.REG_SHA
    assert s.HALF == 0.5 and s.MAX_ABS_DEV_F == 20. and s.MIN_MEMBERS == 2
    assert s.FORECAST_KEYS == ("hrrr_remaining_max_f", "gfs_remaining_max_f", "gefs_mean_max_f")


def test_two_member_mixture_is_valid_and_symmetric_about_B_location():
    b=s.baseline_survival(75., 2.)
    c,n,mode,d=s.candidate_survival(75.,2.,[70.,80.,None])
    assert (n,mode)==(2,"ENSEMBLE_GEOMETRY_MIXTURE")
    assert d==pytest.approx([-5.,5.])
    assert c[35]==pytest.approx(0.5)
    assert 0<=min(c) and max(c)<=1
    assert np.all(np.diff(c)<=0.)
    assert not np.array_equal(c,b)


def test_three_member_mixture_retain_mean_but_can_have_asymmetric_shape():
    c,n,mode,d=s.candidate_survival(73.,2.5,[72.,77.,83.])
    assert (n,mode)==(3,"ENSEMBLE_GEOMETRY_MIXTURE")
    assert float(np.mean(d))==pytest.approx(0.,abs=1e-12)
    assert c[73-40]!=pytest.approx(.5,abs=1e-3)
    assert np.all(np.diff(c)<=0.)
    assert abs((1-c[0])+sum(c[i]-c[i+1] for i in range(70))+c[-1]-1.)<1e-10


@pytest.mark.parametrize("members,expected_reason", [
    ([None,75.,None],"INSUFFICIENT_NWP_MEMBERS_B_FALLBACK"),
    ([None,None,None],"INSUFFICIENT_NWP_MEMBERS_B_FALLBACK"),
    ([30.,100.,None],"IMPLAUSIBLE_MEMBER_DIVERGENCE_B_FALLBACK"),
    ([80.,80.,80.],"IDENTICAL_NWP_MEMBERS_B_FALLBACK"),
])
def test_missing_or_quality_failed_model_forecasts_return_exact_B(members,expected_reason):
    b=s.baseline_survival(79.,3.)
    candidate,_,reason,_=s.candidate_survival(79.,3.,members)
    assert reason==expected_reason
    assert np.array_equal(candidate,b)


def test_invalid_frozen_location_or_scale_fails_closed():
    with pytest.raises(RuntimeError,match="center/scale"):
        s.candidate_survival(80.,0.,[76.,84.,None])
    with pytest.raises(RuntimeError,match="center/scale"):
        s.candidate_survival(float("nan"),2.,[76.,84.,None])
