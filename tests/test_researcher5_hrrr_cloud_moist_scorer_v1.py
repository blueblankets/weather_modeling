"""Prescore original-B and issued HRRR cloud/moisture head invariants."""
from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts/research'))
import score_researcher5_hrrr_cloud_moist_v1 as model


def test_physical_gate_and_new_future_issued_moisture_signs():
    a=[180.,-2.,3.,3.]
    actual=model.feature_row([-50.,-20.,5.],a,10)
    assert np.allclose(actual,[1.,-.5,-.2,.5])
    assert np.array_equal(model.feature_row([50.,-20.,4.],a,16),np.zeros(4))
    assert np.array_equal(model.feature_row([-50.,-20.,4.],[500.,-2.,3.,3.],10),np.zeros(4))
    assert np.array_equal(model.feature_row([float('nan'),0,0],a,10),np.zeros(4))
    assert np.allclose(model.feature_row([-1000,1000,999],a,10),[1.,-1.,1.,2.])


def test_delta_is_bounded_and_missing_head_is_exact_original_B():
    b=np.asarray([67.,74.,82.])
    x=np.asarray([[1.,-.5,-.5,1.],np.zeros(4),[1.,1.,1.,1.]])
    beta=np.asarray([100.,10.,10.,10.])
    pred,d=model.location_adjust(b,np.asarray([65.,74.,80.]),x,beta)
    assert np.all(d<=1.+1e-12) and np.all(d>=-1.-1e-12)
    assert pred[1]==b[1] and d[1]==0.
    assert np.all(pred>=np.asarray([65.,74.,80.]))


def test_calibration_fit_is_no_intercept_l2_alpha25_and_date_weighted():
    x=np.tile([1.,0.,0.,0.],(25,1))
    r=np.ones(25)
    w=lambda dates:np.full(len(dates),1/len(dates))
    beta=model.fit_head(x,r,['2026-02-01']*25,w)
    assert beta.shape==(4,) and beta[0]>0 and np.all(beta[1:]==0.)
    with pytest.raises(RuntimeError):model.fit_head(np.ones((3,5)),np.ones(3),['2026-02-01']*3,w)


def test_original_pinned_registry_committed_before_model_fit():
    payload=(ROOT/'experiments/registry/researcher5_hrrr_cloud_moist_path_v1.json').read_bytes()
    assert hashlib.sha256(payload).hexdigest()==model.REGISTRY_SHA
    original=subprocess.run(['git','show','5920b82:experiments/registry/researcher5_hrrr_cloud_moist_path_v1.json'],cwd=ROOT,check=True,capture_output=True).stdout
    assert original==payload
    assert model.GRID[0]==40 and model.GRID[-1]==110
    assert model.ALPHA==25. and model.BOOTSTRAPS==3000
