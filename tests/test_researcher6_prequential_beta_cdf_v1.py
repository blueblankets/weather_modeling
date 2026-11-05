"""Prescore tests for fixed nonlinear beta transfer and strict weekly lag."""
from __future__ import annotations
from datetime import date,timedelta
import importlib.util
import json
from pathlib import Path
import numpy as np
import pytest

SOURCE=Path(__file__).resolve().parents[1]/"scripts/research/score_researcher6_prequential_beta_cdf_v1.py"
SPEC=importlib.util.spec_from_file_location("r6_beta",SOURCE)
assert SPEC and SPEC.loader
M=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)


def test_frozen_probability_shape_grid_and_exact_identity():
    assert len(M.PAIRS)==25
    assert M.PAIRS[M.I0]==(1.,1.)
    mu=np.array([62.,71.]);s=np.array([1.2,.9]);e=np.array([-.3,.45]);y=np.array([63.,68.])
    original=M.original_survival(mu,s,e)
    loss,cover,low,up=M.probabilities_and_training_arrays(mu,s,e,y)
    truth=(y[:,None]>=M.GRID[None,:]).astype(float)
    assert np.array_equal(loss[:,M.I0],np.sum((original-truth)**2,axis=1))
    assert loss.shape==(2,25)
    assert np.all((cover+low+up)==1)


def test_beta_probabilities_are_normalized_monotone_and_change_entire_CDF():
    from scipy.special import betainc
    mu=np.array([70.]);s=np.array([1.]);e=np.array([-.45])
    original=M.original_survival(mu,s,e)
    altered=1-betainc(.7,1.3,1-original)
    assert not np.array_equal(original,altered)
    assert np.all(np.diff(altered,axis=1)<=1e-12)
    mass=np.concatenate([1-altered[:,:1],altered[:,:-1]-altered[:,1:],altered[:,-1:]],axis=1)
    assert mass.shape==(1,72)
    assert np.all(mass>=-1e-12)
    assert np.allclose(np.sum(mass,axis=1),1.)


def test_beta_inverse_quantiles_match_identity_logistic():
    mu=np.array([65.,71.]);s=np.array([1.,1.5]);e=np.array([-.3,.15])
    assert np.allclose(M.quantile(mu,s,e,1.,1.,.05),mu-M.LOG19*s*(1+e))
    assert np.allclose(M.quantile(mu,s,e,1.,1.,.95),mu+M.LOG19*s*(1-e))
    assert np.array_equal(M.quantile(mu,s,e,1.,1.,.5),mu)


def fake_groups(n_days=20):
    groups=[]
    for i in range(n_days):
        day=(date(2026,2,1)+timedelta(days=i)).isoformat()
        for st in ("KATL","KAUS","KBOS","KDEN","KLAX","KMSY","KPHX","KSEA"):
            l=np.ones(25)
            l[M.I0]=1.
            groups.append({"station":st,"event_day":day,"band":"morning",
                           "loss":l,"coverage":np.ones(25)*.9,
                           "upper_miss":np.ones(25)*.05})
    return groups


def test_monday_and_strict_seven_day_label_lag():
    assert M.monday(date(2026,2,8))==date(2026,2,2)
    groups=fake_groups()
    _,note=M.fit_week("morning",date(2026,2,16),groups)
    assert note["last_eligible_event_date"]=="2026-02-09"
    assert note["past_station_dates"]==72
    assert note["past_stations"]==8
    assert note["state"]=="IDENTITY_PAST_CALIBRATION_OR_SHARPNESS_GATE"
    _,early=M.fit_week("morning",date(2026,2,9),groups)
    assert early["past_station_dates"]==16
    assert early["state"]=="IDENTITY_INSUFFICIENT_PRIOR_SOURCE"


def test_fixed_beta_training_only_selects_prior_station_balanced_evidence():
    groups=fake_groups()
    good=M.PAIRS.index((.85,1.15))
    for g in groups:
        g["loss"][good]=.97
        g["coverage"][M.I0]=.88
        g["coverage"][good]=.91
        g["upper_miss"][M.I0]=.05
        g["upper_miss"][good]=.051
    chosen,note=M.fit_week("morning",date(2026,2,23),groups)
    assert chosen==(.85,1.15)
    assert note["state"].startswith("ACTIVATED")
    assert note["past_improving_stations"] if "past_improving_stations" in note else note["prior_improving_stations"]==8


def test_training_falls_back_without_coverage_gain_even_if_crps_improves():
    groups=fake_groups()
    good=M.PAIRS.index((.85,1.15))
    for g in groups:
        g["loss"][good]=.97
        g["coverage"][M.I0]=.9
        g["coverage"][good]=.9
    chosen,note=M.fit_week("morning",date(2026,2,23),groups)
    assert chosen==(1.,1.) and note["state"].startswith("IDENTITY")


def test_registry_is_frozen_no_market_input_and_original_keys():
    reg=json.loads(M.REGISTRY.read_text(encoding="utf8"))
    assert reg["experiment_id"]==M.ID and reg["search_limit"]==1
    assert reg["produces_trade_decisions"] is False
    assert M.N==42657 and M.HORIZON_DAYS==7
    assert M.MIN_STATION_DATES==60 and M.MIN_IMPROVED_STATIONS==5
