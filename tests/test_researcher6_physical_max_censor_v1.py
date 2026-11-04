"""#70 synthetic physical maximum distribution and source guard tests."""
from __future__ import annotations
import importlib.util
import json
import math
from pathlib import Path
import numpy as np
import pytest

SCRIPT=Path(__file__).resolve().parents[1]/"scripts/research/score_researcher6_physical_max_censor_v1.py"
SPEC=importlib.util.spec_from_file_location("r6_maximum",SCRIPT)
assert SPEC and SPEC.loader
M=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)


def original(mu,s,e):
    d=mu[:,None]-M.GRID[None,:]
    eff=np.where(d>0,s[:,None]*(1+e[:,None]),s[:,None]*(1-e[:,None]))
    return 1/(1+np.exp(-np.clip(d/eff,-40,40)))


def test_physical_maximum_support_is_one_below_max_and_unmodified_above():
    mu=np.array([70.,67.]);s=np.array([1.2,1.])
    e=np.array([-.45,.3]);m=np.array([70.,66.5])
    p=M.censored_survival(mu,s,e,m)
    old=original(mu,s,e)
    for row in range(2):
        assert np.array_equal(p[row,M.GRID<=m[row]],np.ones(np.sum(M.GRID<=m[row])))
        assert np.array_equal(p[row,M.GRID>m[row]],old[row,M.GRID>m[row]])
        assert np.all(np.diff(p[row])<=0)
    assert p[0,30]==1.
    assert p[0,31]==old[0,31]


def test_censored_quantiles_and_correct_operator_coverage():
    mu=np.array([70.]);s=np.array([1.]);skew=np.array([-.3])
    maximum=np.array([70.]);y=np.array([71.])
    low,high,lower,upper,covered=M.support_quantiles(mu,s,skew,maximum,y)
    assert low[0]==70.
    assert high[0]==mu[0]+math.log(19)*(1-skew[0])
    assert covered[0] and not lower[0] and not upper[0]


def test_censor_valid_distribution_atom_and_bracket_masses():
    mu=np.array([70.]);s=np.array([1.]);e=np.array([-.3]);m=np.array([70.])
    p=M.censored_survival(mu,s,e,m)
    # 72 bins: below 40, integer [40,41)...[109,110), >=110.
    mass=np.concatenate([1-p[:,:1],p[:,:-1]-p[:,1:],p[:,-1:]],axis=1)
    assert mass.shape==(1,72)
    assert np.all(mass>=0)
    assert np.isclose(np.sum(mass),1)
    # There is an atom at m but no impossible probability below m.
    assert np.all(mass[0,:31]==0)
    assert mass[0,31]>0


def test_reject_future_or_bad_floors_without_labels_or_fallback():
    with pytest.raises(ValueError,match="source floor"):
        M.censored_survival(np.array([70.]),np.array([1.]),np.array([0.]),np.array([70.1]))
    with pytest.raises(ValueError,match="source floor"):
        M.censored_survival(np.array([70.]),np.array([1.]),np.array([0.]),np.array([np.nan]))
    with pytest.raises(ValueError,match="source floor"):
        M.censored_survival(np.array([70.]),np.array([0.]),np.array([0.]),np.array([70.]))
    with pytest.raises(ValueError,match="source floor"):
        M.censored_survival(np.array([70.]),np.array([1.]),np.array([-.125]),np.array([70.]))


def test_frozen_registry_one_model_full_population_and_source_operator_warning():
    reg=json.loads(M.REGISTRY.read_text(encoding="utf-8"))
    assert reg["search_limit"]==1
    assert "if t<=m" in reg["method"]["exact_censoring"]
    assert ">1%" in " ".join(reg["safety_checks"])
    assert len(M.REFERENCE)==6
    assert M.N==42657 and M.NFOLDS==28
