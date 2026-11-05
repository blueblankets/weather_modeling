"""Synthetic independent score and serial calendar-date audit for R6 #72."""
from __future__ import annotations
import importlib.util
from pathlib import Path
from datetime import date,timedelta
import numpy as np

SOURCE=Path(__file__).resolve().parents[1]/"scripts/research/audit_researcher6_operator_aware_saved_v1.py"
SPEC=importlib.util.spec_from_file_location("audit72",SOURCE)
assert SPEC and SPEC.loader
M=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)


def test_independent_original_B_and_asymmetric_55_survival():
    loc=np.array([67.,71.]);scale=np.array([1.25,1.25]);e=np.array([0.,-.30])
    probs=M.independent_survival(loc,scale,e)
    b=1/(1+np.exp(-np.clip((loc[0]-M.GRID)/scale[0],-40,40)))
    assert np.array_equal(probs[0],b)
    assert np.all(np.diff(probs,axis=1)<=0)
    assert np.all((probs>=0)&(probs<=1))


def test_station_date_aggregation_exactly_equal_station_not_row_count():
    rows=[]
    for station,count,delta in (("KATL",2,-.02),("KAUS",18,-.01),
                                ("KBOS",2,-.02),("KDEN",2,-.02),
                                ("KLAX",2,-.02),("KMSY",2,-.02),
                                ("KPHX",2,-.02),("KSEA",2,-.02)):
        for day in ("2026-02-01","2026-02-02"):
            for _ in range(count):
                rows.append({"station":station,"event_local_date":day,"delta":delta})
    assert np.isclose(M.pooled(rows,"delta"),(-.15)/8)


def test_seven_day_bootstrap_of_constant_station_date_deltas():
    rows=[]
    for station in ("KATL","KAUS","KBOS","KDEN","KLAX","KMSY","KPHX","KSEA"):
        for n in range(21):
            day=(date(2026,2,1)+timedelta(days=n)).isoformat()
            rows.extend([{"station":station,"event_local_date":day,"delta":-.012}]*16)
    assert np.allclose(M.prior70.week_ci(rows,"delta",draws=50),[-.012,-.012])
