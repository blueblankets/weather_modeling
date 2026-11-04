"""Arithmetic and grouped uncertainty checks independent of model trainer."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import numpy as np

SCRIPT=Path(__file__).resolve().parents[1]/"scripts/research/audit_researcher6_asymmetric_saved_v1.py"
SPEC=importlib.util.spec_from_file_location("asym_audit",SCRIPT)
assert SPEC and SPEC.loader
AUDIT=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(AUDIT)


def test_skew_zero_original_grid_logistic_and_tail_direction():
    y=70.;center=70.5;scale=1.0
    base=AUDIT.score(y,center,scale,0.)
    calc=np.sum((1/(1+np.exp(-np.clip((center-AUDIT.GRID)/scale,-40,40)))-
                 (y>=AUDIT.GRID))**2)
    assert np.isclose(base,calc,rtol=0,atol=1e-12)
    assert AUDIT.score(y,center,scale,.3)!=AUDIT.score(y,center,scale,-.3)


def test_observed_day_bootstrap_no_dense_update_pseudoreplication():
    rows=[]
    for station in ("KATL","KAUS","KBOS","KDEN","KLAX","KMSY","KPHX","KSEA"):
        for i in range(30):
            for k in range(57):
                rows.append({"station":station,"event_local_date":f"2026-03-{i+1:02d}",
                             "delta_crps_f":-.025})
    assert np.isclose(AUDIT.grouped(rows,"delta_crps_f"),-.025)
    interval=AUDIT.observed_week_ci(rows,"delta_crps_f",draws=50)
    assert all(np.isclose(z,-.025) for z in interval)
