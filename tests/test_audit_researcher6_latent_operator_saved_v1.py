"""No-fit #95 saved-score arithmetic and station/date robustness tests."""
from __future__ import annotations
import importlib.util
from datetime import date,timedelta
from pathlib import Path
import numpy as np

SOURCE=Path(__file__).resolve().parents[1]/"scripts/research/audit_researcher6_latent_operator_saved_v1.py"
SPEC=importlib.util.spec_from_file_location("audit95",SOURCE)
assert SPEC and SPEC.loader
M=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)


def test_survival_mixture_monotonic_and_exact_no_weight_identity():
    grid=np.arange(40.,111.)
    mu=np.array([65.,70.]);s=np.array([1.,1.5]);e=np.array([-.2,.3])
    parent=M.survive(grid[None,:],mu[:,None],s[:,None],e[:,None])
    cooler=M.survive(grid[None,:],(mu-2)[:,None],s[:,None],e[:,None])
    w=np.array([0.,.4])
    mixture=parent+w[:,None]*(cooler-parent)
    assert np.array_equal(mixture[0],parent[0])
    assert np.all(np.diff(mixture,axis=1)<=1e-12)
    assert np.all((mixture>=0)&(mixture<=1))


def test_independent_bisection_valid_and_exact_zero_weight_quantiles():
    mu=np.array([66.,71.]);s=np.array([1.,1.4]);e=np.array([-.3,.45])
    w=np.array([0.,.4])
    low=M.mixed_quantile(mu,s,e,w,.05)
    middle=M.mixed_quantile(mu,s,e,w,.5)
    high=M.mixed_quantile(mu,s,e,w,.95)
    assert middle[0]==mu[0]
    assert np.all(low<=middle) and np.all(middle<=high)
    assert np.isclose(low[0],mu[0]-M.LOG19*s[0]*(1+e[0]))


def test_calendar_week_resampling_of_constant_date_differences():
    rows=[]
    for st in ("KATL","KAUS","KBOS","KDEN","KLAX","KMSY","KPHX","KSEA"):
        for day in range(21):
            event=(date(2026,2,1)+timedelta(days=day)).isoformat()
            rows.extend([{"station":st,"event_local_date":event,"delta":0.015}]*47)
    assert np.allclose(M.previous.week_ci(rows,"delta",draws=80),[.015,.015])
    assert np.isclose(M.previous.mean(rows,"delta"),.015)
