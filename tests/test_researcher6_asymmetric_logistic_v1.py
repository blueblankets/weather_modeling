"""The #55 asymmetric logistic head must respect frozen median/time/score."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pytest

SCRIPT = Path(__file__).resolve().parents[1]/"scripts/research/score_researcher6_asymmetric_logistic_v1.py"
SPEC = importlib.util.spec_from_file_location("asym",SCRIPT)
assert SPEC and SPEC.loader
asym=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(asym)


def test_zero_skew_is_exact_original_symmetric_logistic():
    locations=np.array([55.3,70.,86.1])
    scale=1.25
    target=1/(1+np.exp(-np.clip((locations[:,None]-asym.GRID[None,:])/scale,-40,40)))
    assert np.array_equal(asym.skewed_survival(locations,scale,0.),target)


def test_skew_keeps_median_and_is_normalized_and_monotone():
    for e in asym.SKEWS:
        p=asym.skewed_survival(np.array([70.]),1.,e)
        assert p.shape==(1,71)
        assert p[0,30]==0.5
        assert np.all(np.diff(p,axis=1)<=0)
        assert np.all((0<=p)&(p<=1))
        below=1-p[0,20]; middle=p[0,20]-p[0,26];above=p[0,26]
        assert np.isclose(below+middle+above,1.)
        assert all(0<=v<=1 for v in (below,middle,above))


def test_asymmetric_direction_and_true_central90_coverage():
    loc=np.array([70.])
    # Positive skew broadens the low-temperature tail and narrows the high tail.
    sym=asym.skewed_survival(loc,1.,0.)
    pos=asym.skewed_survival(loc,1.,.45)
    # Larger lower-side spread means MORE probability below 65, and a
    # narrower upper side means LESS probability above 75.
    assert pos[0,25]<sym[0,25]
    assert pos[0,35]<sym[0,35]
    inside,width=asym.central90(70.,1.,.45,70.)
    assert inside==1
    assert np.isclose(width,2*np.log(19))
    outside,_=asym.central90(70.,1.,.45,80.)
    assert outside==0


def test_calibration_fallback_and_date_mean_weighting():
    loc=np.full(5,70.)
    labs=np.full(5,70.)
    chosen, scores, n=asym.calibrate_band(loc,labs,["2025-10-01"]*4+["2025-10-02"],1.)
    assert chosen==0 and n==2 and all(v is None for v in scores.values())
    assert np.isclose(asym.date_mean(np.array([1.,1.,1.,1.,9.]),["a"]*4+["b"]),5.)


def test_predeclared_local_bands_and_timezone():
    # Civil summer local time matters rather than fixed-LST offset.
    assert asym.local_band("2026-07-01T12:00:00Z","America/Chicago")=="morning"
    assert asym.local_band("2026-07-01T15:00:00Z","America/Chicago")=="midday"
    assert asym.local_band("2026-07-01T23:00:00Z","America/Chicago")=="late"
    with pytest.raises(ValueError):
        asym.local_band("2026-07-01T05:00:00Z","America/Chicago")
    with pytest.raises(ValueError):
        asym.local_band("2026-07-01T12:00:00","America/Chicago")


def test_reject_invalid_distribution_parameters():
    with pytest.raises(ValueError):
        asym.skewed_survival(np.array([70.]),1.,1.)
    with pytest.raises(ValueError):
        asym.skewed_survival(np.array([70.]),0.,.1)
    with pytest.raises(ValueError):
        asym.skewed_survival(np.array([np.nan]),1.,.1)
