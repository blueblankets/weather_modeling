"""Strict, separate risk-shape saved-output audit arithmetic/blocked resampling."""
from __future__ import annotations
import importlib.util
from datetime import date,timedelta
from pathlib import Path
import numpy as np

SCRIPT=Path(__file__).resolve().parents[1]/"scripts/research/audit_researcher6_risk_robust_saved_v1.py"
SPEC=importlib.util.spec_from_file_location("risk_saved",SCRIPT)
assert SPEC and SPEC.loader
AUDIT=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(AUDIT)


def test_independent_symmetric_score_matches_original_B_logistic():
    location=np.array([66.4,70.0])
    scale=np.array([1.1,1.8])
    label=np.array([67.0,70.0])
    actual=AUDIT.grid_crps(label,location,scale,np.zeros(2))
    logits=np.clip((location[:,None]-AUDIT.GRID[None,:])/scale[:,None],-40,40)
    expected=np.sum((1/(1+np.exp(-logits))-(label[:,None]>=AUDIT.GRID[None,:]))**2,axis=1)
    assert np.array_equal(actual,expected)


def test_chronological_seven_day_bootstrap_uses_814_station_date_unit():
    rows=[]
    for st in ("KATL","KAUS","KBOS","KDEN","KLAX","KMSY","KPHX","KSEA"):
        for k in range(21):
            day=(date(2026,2,1)+timedelta(days=k)).isoformat()
            for _ in range(57):
                rows.append({"station":st,"event_local_date":day,"delta":-.01})
    assert np.isclose(AUDIT.grouped_mean(rows,"delta"),-.01)
    assert np.allclose(AUDIT.stationary_week_ci(rows,"delta",draws=120),[-.01,-.01])
