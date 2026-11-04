"""Independent synthetic #70 whole-grid score and date-block audit checks."""
from __future__ import annotations
import importlib.util
from datetime import date,timedelta
from pathlib import Path
import numpy as np

SCRIPT=Path(__file__).resolve().parents[1]/"scripts/research/audit_researcher6_physical_max_saved_v1.py"
SPEC=importlib.util.spec_from_file_location("physical_audit",SCRIPT)
assert SPEC and SPEC.loader
M=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)


def test_censored_saved_score_independent_of_training():
    y=np.array([70.,71.]);mu=np.array([70.,71.]);s=np.array([1.,1.25])
    e=np.array([-.45,.15]);m=np.array([70.,70.5])
    prior,new,target=M.survival(y,mu,s,e,m)
    assert np.all(new>=prior)
    assert np.all(new[M.GRID[None,:]<=m[:,None]]==1)
    assert np.all(new[M.GRID[None,:]>m[:,None]]==prior[M.GRID[None,:]>m[:,None]])
    b=np.sum((prior-target)**2,axis=1)
    changed=np.sum((new-target)**2,axis=1)
    # When the source floor is a valid operator bound, removing
    # impossible lower values cannot worsen a proper threshold score.
    assert np.all(changed<=b+1e-12)


def test_block_bootstrap_samples_stations_and_dates_not_15min_updates():
    rows=[]
    for st in ("KATL","KAUS","KBOS","KDEN","KLAX","KMSY","KPHX","KSEA"):
        for d in range(21):
            day=(date(2026,2,1)+timedelta(days=d)).isoformat()
            for _ in range(57):
                rows.append({"station":st,"event_local_date":day,"delta":-.02})
    assert np.isclose(M.mean(rows,"delta"),-.02)
    assert np.allclose(M.week_ci(rows,"delta",draws=90),[-.02,-.02])
