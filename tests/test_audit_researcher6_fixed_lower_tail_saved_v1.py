"""#65 independent scoring arithmetic and 7-day station/date resampling."""
from __future__ import annotations
import importlib.util
from datetime import date,timedelta
from pathlib import Path
import numpy as np

SRC=Path(__file__).resolve().parents[1]/"scripts/research/audit_researcher6_fixed_lower_tail_saved_v1.py"
SPEC=importlib.util.spec_from_file_location("audit65",SRC)
assert SPEC and SPEC.loader
AUDIT=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(AUDIT)


def test_independent_exact_original_symmetric_logistic_score():
    mu=np.array([65.5,70.]);s=np.array([1.1,1.5]);y=np.array([66.,69.])
    p=1/(1+np.exp(-np.clip((mu[:,None]-AUDIT.GRID[None,:])/s[:,None],-40,40)))
    expected=np.sum((p-(y[:,None]>=AUDIT.GRID[None,:]))**2,axis=1)
    got=AUDIT.independent_crps(y,mu,s,np.zeros(2),np.ones(2))
    assert np.array_equal(got,expected)


def test_fixed_negative_one_sided_curve_is_reproducible_not_equal_to_55():
    mu=np.array([70.]);s=np.array([1.]);y=np.array([65.])
    original=AUDIT.independent_crps(y,mu,s,np.array([-.45]),np.array([1.]))
    new=AUDIT.independent_crps(y,mu,s,np.array([-.45]),np.array([1.2]))
    assert not np.array_equal(original,new)


def test_nongating_block_uncertainty_uses_distinct_station_dates():
    rows=[]
    for st in ("KATL","KAUS","KBOS","KDEN","KLAX","KMSY","KPHX","KSEA"):
        for d in range(21):
            dt=(date(2026,2,1)+timedelta(days=d)).isoformat()
            for _ in range(57):
                rows.append({"station":st,"event_local_date":dt,"delta":-.02})
    assert np.isclose(AUDIT.saved_mean(rows,"delta"),-.02)
    assert np.allclose(AUDIT.old_audit.stationary_week_ci(rows,"delta",draws=40),[-.02,-.02])
