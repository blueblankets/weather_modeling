"""#65 fixed one-sided logistic correction and immutable registry semantics."""
from __future__ import annotations
import importlib.util
import json
from pathlib import Path
import numpy as np
import pytest

SRC=Path(__file__).resolve().parents[1]/"scripts/research/score_researcher6_fixed_lower_tail_v1.py"
SPEC=importlib.util.spec_from_file_location("lower_tail",SRC)
assert SPEC and SPEC.loader
model=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(model)


def test_registry_one_side_multiplier_exactly_fixed_before_score():
    p=json.loads(model.REGISTRY.read_text(encoding="utf-8"))
    assert p["search_limit"]==1
    assert p["method"]["fixed_lower_side_multiplier_if_negative_e"]==model.M_LOWER==1.20
    assert p["method"]["fixed_upper_side_multiplier"]==1.0
    assert model.N==42657


def test_negative_skew_lower_tail_changes_but_upper_is_identical_to_frozen_55():
    mu=np.array([70.]);s=np.array([1.5]);e=np.array([-.45])
    p=model.survival(mu,s,e)[0]
    original=model.r55.skewed_survival(mu,s[0],e[0])[0]
    assert p[20]<original[20]  # heavier lower tail => smaller survival at low t
    assert np.array_equal(p[30:],original[30:])  # upper entire survival unchanged
    assert np.isclose(p[30],.5)
    assert np.all(np.diff(p)<=0)
    assert np.all((p>=0)&(p<=1))


def test_positive_or_zero_skew_stays_exactly_55_and_zero_is_exact_B():
    mu=np.array([66.,71.])
    s=np.array([1.,2.])
    e=np.array([0.,.3])
    p=model.survival(mu,s,e)
    for i in range(2):
        assert np.array_equal(p[i],model.r55.skewed_survival(mu[i:i+1],float(s[i]),float(e[i]))[0])
    symmetric=1/(1+np.exp(-np.clip((mu[0]-model.GRID)/s[0],-40,40)))
    assert np.array_equal(p[0],symmetric)


def test_90_interval_upper_endpoint_unchanged_and_lower_only_expands():
    mu=np.array([70.,70.,70.]);s=np.ones(3)
    e=np.array([-.3,0.,.3]);y=np.array([68.,70.,72.])
    lo,hi,ll,up,cov=model.intervals(mu,s,e,y)
    assert np.isclose(hi[0],mu[0]+model.LOG19*s[0]*(1-e[0]))
    assert lo[0]<mu[0]-model.LOG19*s[0]*(1+e[0])
    assert np.isclose(lo[1],mu[1]-model.LOG19*s[1])
    assert np.isclose(lo[2],mu[2]-model.LOG19*s[2]*(1+e[2]))
    assert np.all((ll+up+cov)==1)


def test_invalid_source_shape_or_skew_fails_closed():
    with pytest.raises(ValueError):
        model.survival(np.array([70.]),np.array([0.]),np.array([-.3]))
    with pytest.raises(ValueError):
        model.survival(np.array([70.]),np.array([1.]),np.array([-.13]))
    with pytest.raises(ValueError):
        model.survival(np.array([np.nan]),np.array([1.]),np.array([-.3]))


def test_historical_55_parameters_are_original_parent_folds_only():
    folds,source=model.original_coefficients()
    assert len(folds)==len(source)==28
    assert sum(len(f["bands"]) for f in folds.values())==84
    for key,x in folds.items():
        assert x["calibration_end"]<x["test_start"]
        assert x["calibration_start"]<=x["calibration_end"]
