"""Independent arithmetic and date-dependence checks for #60 output audit."""
from __future__ import annotations
import importlib.util
from datetime import date,timedelta
from pathlib import Path
import numpy as np

SCRIPT=Path(__file__).resolve().parents[1]/"scripts/research/audit_researcher6_split_tail_saved_v1.py"
SPEC=importlib.util.spec_from_file_location("r6_tail_audit",SCRIPT)
assert SPEC and SPEC.loader
AUDIT=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(AUDIT)


def test_score_of_original_symmetric_logistic_matches_direct_formula():
    loc=np.array([65.,70.5])
    s=np.array([1.,1.5])
    y=np.array([66.,69.])
    expected=np.sum((1/(1+np.exp(-np.clip((loc[:,None]-AUDIT.GRID[None,:])/s[:,None],-40,40)))-
                    (y[:,None]>=AUDIT.GRID[None,:]))**2,axis=1)
    got=AUDIT.crps_vec(y,loc,s,np.zeros(2),np.ones(2),np.ones(2))
    assert np.array_equal(got,expected)


def test_week_block_ci_preserves_calendar_day_unit_under_57_updates():
    stations=("KATL","KAUS","KBOS","KDEN","KLAX","KMSY","KPHX","KSEA")
    items=[]
    for s in stations:
        for k in range(21):
            d=(date(2026,2,1)+timedelta(days=k)).isoformat()
            for update in range(57):
                items.append({"station":s,"event_local_date":d,"delta":-.015})
    assert np.isclose(AUDIT.pooled(items,"delta"),-.015)
    interval=AUDIT.weekly_ci(items,"delta",draws=70)
    assert np.allclose(interval,[-.015,-.015])
