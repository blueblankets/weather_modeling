"""#72 source-only g, chronological T/V split, beta shrinkage and CRPS gate."""
from __future__ import annotations
import importlib.util
import json
from pathlib import Path
import numpy as np
import pytest

SCRIPT=Path(__file__).resolve().parents[1]/"scripts/research/score_researcher6_operator_aware_center_v1.py"
SPEC=importlib.util.spec_from_file_location("operator_center",SCRIPT)
assert SPEC and SPEC.loader
M=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)


def dates():
    return [f"2026-01-{d:02d}" for d in range(1,31)]


def test_first20_and_last10_calibration_dates_never_overlap():
    t,v=M.pretest_split(dates())
    assert len(t)==20 and len(v)==10
    assert max(t)<min(v) and not t&v
    assert M.pretest_split(dates()[::-1])==(t,v)
    with pytest.raises(ValueError,match="exactly 30"):
        M.pretest_split(dates()[:-1])


def test_source_g_is_decision_causal_and_zero_before_noon():
    mu=np.array([70.,70.,70.,70.])
    maximum=np.array([70.,69.,68.,68.])
    times=[
        "2026-02-03T16:00:00Z",  # KATL 11 local => zero
        "2026-02-03T22:00:00Z",  # KATL 17 local, near gap1 => .5
        "2026-02-03T22:00:00Z",  # KATL 17 local, gap2 => zero
        "2026-02-03T20:00:00Z"   # KATL 15 local, gap2 => zero
    ]
    g=M.operator_feature(mu,maximum,times,"America/New_York")
    assert np.isclose(g[0],0.)
    assert np.isclose(g[1],.5)
    assert g[2]==g[3]==0.
    with pytest.raises(ValueError,match="observed maximum"):
        M.operator_feature(np.array([65.]),np.array([66.]),times[:1],"America/New_York")


def test_first20_only_beta_estimator_is_conservative_nonpositive():
    all_dates=dates()
    t,_=M.pretest_split(all_dates)
    mu=np.full(30,70.)
    labels=np.full(30,69.)
    g=np.ones(30)
    beta,notes=M.fit_beta(mu,labels,g,all_dates,t)
    assert -2.5<=beta<0.
    assert notes["active_dates"]==20
    assert notes["status"]=="FITTED_EARLIER_CALIBRATION_LABELS_ONLY"
    assert np.isclose(beta,-20/22)
    beta2,notes2=M.fit_beta(mu,np.full(30,72.),g,all_dates,t)
    assert beta2==0.
    assert beta2>=M.NEGATIVE_LIMIT


def test_fixed_training_support_fallback_if_less_than_12_days():
    all_dates=dates()
    t,_=M.pretest_split(all_dates)
    g=np.array([1. if i<10 else 0. for i in range(30)])
    beta,notes=M.fit_beta(np.full(30,70.),np.full(30,65.),g,all_dates,t)
    assert beta==0.
    assert notes["status"]=="FALLBACK_T_SUPPORT"


def test_validation_selects_gain_only_from_last_ten_distinct_dates():
    all_dates=dates()
    _,v=M.pretest_split(all_dates)
    mu=np.full(30,70.);g=np.ones(30);skew=np.zeros(30)
    y=np.full(30,69.)
    a,note=M.select_blend(mu,y,g,all_dates,v,1.,skew,-1.)
    assert a in (.5,1.)
    assert note["status"]=="VALIDATION_ACTIVATED"
    assert note["total_validation_dates"]==10
    assert note["selected_improved_validation_dates"]==10
    a2,note2=M.select_blend(mu,mu,g,all_dates,v,1.,skew,-1.)
    assert a2==0. and note2["status"]=="FALLBACK_NO_VALIDATION_GAIN"


def test_logistic_fixed_55_shape_monotone_and_exact_B_when_skew_zero():
    mu=np.array([66.,70.]);skew=np.array([0.,-.3])
    p=M.skew_survival(mu,1.2,skew)
    ref=1/(1+np.exp(-np.clip((mu[0]-M.GRID)/1.2,-40,40)))
    assert np.array_equal(p[0],ref)
    assert p.shape==(2,71)
    assert np.all(np.diff(p,axis=1)<=0)
    assert np.all((p>=0)&(p<=1))


def test_registry_has_one_chronological_protocol_and_original_sources():
    reg=json.loads(M.REGISTRY.read_text(encoding="utf-8"))
    assert reg["search_limit"]==1
    assert reg["experiment_id"]==M.ID
    assert M.BLENDS==(0.,.5,1.)
    assert (M.T_DAYS,M.V_DAYS)==(20,10)
    assert (M.GAP_F,M.RAMP_BEGIN_H,M.RAMP_END_H)==(2.,12.,17.)
    assert (M.MIN_T_ACTIVE_DATES,M.MIN_V_ACTIVE_DATES)==(12,6)
    assert len(M.REFERENCE)==7
