"""Prescore original B and hourly HRRR curvature head invariants; synthetic only."""
from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts/research"))
import score_researcher5_hrrr_thermal_curvature_v1 as score


def test_exact_three_hourly_issued_temperature_changes_and_original_daytime_gate():
    a=[180.,-3.,2.,3.]
    assert np.allclose(score.feature_row([4.,3.,1.],a,10),[1.,1.,.75,.25])
    assert np.array_equal(score.feature_row([4.,3.,1.],a,16),np.zeros(4))
    assert np.array_equal(score.feature_row([4.,3.,1.],[500.,-3.,2.,3.],10),np.zeros(4))
    assert np.array_equal(score.feature_row([float('nan'),3.,1.],a,10),np.zeros(4))
    assert np.allclose(score.feature_row([-10.,11.,100.],a,10),[1.,-2.,2.,2.])


def test_hourly_location_correction_bounded_and_original_B_exact_missing_fallback():
    base=np.asarray([65.,73.,80.])
    matrix=np.asarray([[1.,-2.,0.,1.],np.zeros(4),[1.,2.,2.,2.]])
    beta=np.asarray([-100.,10.,10.,10.])
    new,delta=score.location_adjust(base,np.asarray([65.,73.,78.]),matrix,beta)
    assert np.all(delta<=1.+1e-12) and np.all(delta>=-1.-1e-12)
    assert new[1]==base[1] and delta[1]==0.
    assert np.all(new>=np.asarray([65.,73.,78.]))


def test_date_weighted_calibration_ridge_uses_only_expected_four_columns():
    x=np.ones((40,4))
    x[:,1:]=0
    residual=np.r_[np.ones(30)*10.,np.ones(10)*(-10.)]
    dates=["2026-03-01"]*30+["2026-03-02"]*10
    weights=lambda ds:np.asarray([1. / ds.count(d) for d in ds])
    beta=score.fit_head(x,residual,dates,weights)
    assert beta.shape==(4,) and abs(beta[0])<1e-10
    with pytest.raises(RuntimeError):score.fit_head(np.ones((8,5)),np.ones(8),["2026-03-01"]*8,weights)


def test_registry_is_exact_precommitted_3f29489_and_source_not_a_fit():
    frozen=ROOT/"experiments/registry/researcher5_hrrr_thermal_curvature_v1.json"
    registered=subprocess.run(["git","show","3f29489:experiments/registry/researcher5_hrrr_thermal_curvature_v1.json"],
                              cwd=ROOT,check=True,capture_output=True).stdout
    assert registered==frozen.read_bytes()
    assert hashlib.sha256(registered).hexdigest()==score.REGISTRY_SHA
    assert score.GRID[0]==40. and score.GRID[-1]==110.
    assert score.ALPHA==25. and score.BOOTSTRAPS==3000
