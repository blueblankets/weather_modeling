"""Independent #94 beta-CDF saved score and week-block aggregation tests."""
from __future__ import annotations
import importlib.util
from datetime import date,timedelta
from pathlib import Path
import numpy as np
from scipy.special import betainc

SOURCE=Path(__file__).resolve().parents[1]/"scripts/research/audit_researcher6_prequential_beta_saved_v1.py"
SPEC=importlib.util.spec_from_file_location("beta_saved",SOURCE)
assert SPEC and SPEC.loader
M=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)


def test_beta_identity_full_score_equal_source_logistic():
    mu=np.array([65.,71.]);s=np.array([1.2,1.5]);e=np.array([-.45,.3]);y=np.array([66.,70.])
    d=mu[:,None]-M.GRID[None,:]
    denom=np.where(d>0,s[:,None]*(1+e[:,None]),s[:,None]*(1-e[:,None]))
    parent=1/(1+np.exp(-np.clip(d/denom,-40,40)))
    new=1-betainc(1.,1.,1-parent)
    assert np.allclose(new,parent,atol=1e-15,rtol=0)
    target=(y[:,None]>=M.GRID[None,:]).astype(float)
    assert np.allclose(np.sum((parent-target)**2,axis=1),np.sum((new-target)**2,axis=1))


def test_station_day_mean_not_row_weighted():
    records=[]
    for station in ("KATL","KAUS","KBOS","KDEN","KLAX","KMSY","KPHX","KSEA"):
        for day in ("2026-02-01","2026-02-02"):
            x=-.02 if station=="KATL" else -.01
            for _ in range(200 if station=="KATL" else 2):
                records.append({"station":station,"event_local_date":day,"delta":x})
    assert np.isclose(M.mean(records,"delta"),(-.02-7*.01)/8)


def test_seven_observed_day_bootstrap_resamples_daily_not_intraday():
    rows=[]
    for st in ("KATL","KAUS","KBOS","KDEN","KLAX","KMSY","KPHX","KSEA"):
        for i in range(21):
            d=(date(2026,2,1)+timedelta(days=i)).isoformat()
            rows.extend([{"station":st,"event_local_date":d,"delta":-.03}]*57)
    assert np.allclose(M.week_ci(rows,"delta",draws=80),[-.03,-.03])
