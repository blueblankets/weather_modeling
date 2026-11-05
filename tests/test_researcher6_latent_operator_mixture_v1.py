"""Prescore synthetic tests for #95 two-mode source-conditioned inference."""
from __future__ import annotations
import importlib.util
import json
from datetime import date,timedelta
from pathlib import Path
import numpy as np
import pytest

SOURCE=Path(__file__).resolve().parents[1]/"scripts/research/score_researcher6_latent_operator_mixture_v1.py"
SPEC=importlib.util.spec_from_file_location("r6_mixture95",SOURCE)
assert SPEC and SPEC.loader
M=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)


def synthetic_groups(n=20):
    groups=[]
    for i in range(n):
        day=(date(2026,2,1)+timedelta(days=i)).isoformat()
        for station in ("KATL","KAUS","KBOS","KDEN","KLAX","KMSY","KPHX","KSEA"):
            loss=np.ones(5)
            cov=np.full(5,.85)
            lower=np.full(5,.10)
            upper=np.full(5,.05)
            groups.append({"station":station,"day":day,"band":"morning",
                           "loss":loss,"coverage":cov,"lower":lower,"upper":upper})
    return groups


def test_original_component_and_shifted_mixture_survival_is_normalized():
    mu=np.array([65.,71.]);s=np.array([1.,1.5]);e=np.array([-.30,.30])
    old=M.prior.original_survival(mu,s,e)
    shifted=M.prior.original_survival(mu+M.COOL_OFFSET,s,e)
    w=np.array([0.,.35])
    prob=old+w[:,None]*(shifted-old)
    assert np.array_equal(prob[0],old[0])
    assert prob.shape==(2,71)
    assert np.all(np.diff(prob,axis=1)<=1e-12)
    assert np.all((prob>=0)&(prob<=1))
    mass=np.concatenate([1-prob[:,:1],prob[:,:-1]-prob[:,1:],prob[:,-1:]],axis=1)
    assert mass.shape==(2,72) and np.allclose(mass.sum(axis=1),1.)


def test_decision_causal_regime_weight_uses_prior_max_and_clock_only():
    mu=np.array([70.,70.,70.]);m=np.array([70.,69.,68.])
    times=["2026-02-04T16:00:00Z","2026-02-04T22:00:00Z","2026-02-04T22:00:00Z"]
    h=M.regime_feature(mu,m,times,"America/New_York")
    assert np.isclose(h[0],.25)
    assert np.isclose(h[1],.625)
    assert h[2]==.25
    with pytest.raises(ValueError,match="maximum"):
        M.regime_feature(np.array([69.]),np.array([70.]),times[:1],"America/New_York")


def test_fixed_mixture_quantiles_cover_and_identity_is_bitwise_exact():
    mu=np.array([65.,70.]);s=np.array([1.,1.2]);e=np.array([-.3,.3])
    h=np.array([.5,1.])
    weight=np.array([0.,.4])*h
    median=M.mixture_quantile(mu,s,e,weight,.5)
    assert median[0]==mu[0]
    lower=M.mixture_quantile(mu,s,e,weight,.05)
    upper=M.mixture_quantile(mu,s,e,weight,.95)
    assert np.isclose(lower[0],mu[0]-M.LOG19*s[0]*(1+e[0]))
    assert np.isclose(upper[0],mu[0]+M.LOG19*s[0]*(1-e[0]))
    assert np.all(lower<=median) and np.all(median<=upper)


def test_frozen_monday_seven_day_training_lag():
    groups=synthetic_groups()
    lam,note=M.fit_week(date(2026,2,16),"morning",groups)
    assert note["last_eligible_day"]=="2026-02-09"
    assert note["prior_station_days"]==72
    assert lam==0.
    early,note2=M.fit_week(date(2026,2,9),"morning",groups)
    assert early==0. and note2["state"]=="FALLBACK_PRIOR_SUPPORT"
    assert note2["prior_station_days"]==16


def test_training_selects_prior_scoring_gain_and_tail_guards():
    groups=synthetic_groups()
    for g in groups:
        g["loss"][2]=.970
        g["coverage"][2]=.860
        g["lower"][2]=.090
        g["upper"][2]=.051
    lam,note=M.fit_week(date(2026,2,23),"morning",groups)
    assert lam==M.LAMBDA[2]
    assert note["state"].startswith("ACTIVATED")
    assert note["prior_station_improvements"]==8
    for g in groups:g["lower"][2]=.100
    lam2,note2=M.fit_week(date(2026,2,23),"morning",groups)
    assert lam2==0 and note2["state"].startswith("FALLBACK")


def test_all_five_fixed_weights_and_no_new_data_semantics_registered():
    r=json.loads(M.REGISTRY.read_text(encoding="utf8"))
    assert r["experiment_id"]==M.ID and r["search_limit"]==1
    assert M.LAMBDA==(0.,.1,.2,.3,.4)
    assert M.COOL_OFFSET==-2.0
    assert M.N==42657 and M.MIN_PAST_STATION_DATES==60
    assert r["uses_market_prices"] is False and r["produces_trade_decisions"] is False
