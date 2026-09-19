import importlib.util
from pathlib import Path
import pytest

ROOT=Path(__file__).resolve().parents[1]; P=ROOT/"scripts/research/audit_full_history_c1_baseline_v1.py"
S=importlib.util.spec_from_file_location("audit_c1",P); M=importlib.util.module_from_spec(S); S.loader.exec_module(M)

def test_equal_station_date_is_not_decision_weighted():
    rows=[{"station":"A","event_local_date":"d1","x":0},{"station":"A","event_local_date":"d1","x":2},{"station":"A","event_local_date":"d2","x":4},{"station":"B","event_local_date":"d1","x":10}]
    assert M.equal_station_date(rows,"x")==pytest.approx(6.25)

def test_bootstrap_deterministic():
    rows=[{"station":s,"event_local_date":d,"full_minus_short_crps_degf":v} for s,vs in {"A":[1,2,3],"B":[4,5,6]}.items() for d,v in zip(["d1","d2","d3"],vs)]
    assert M.bootstrap(rows,17,100)==M.bootstrap(rows,17,100)

def test_frozen_nonmodel_audit_passes_current_scored_artifacts():
    result=M.audit(); assert result["verdict"]=="PASS", [k for k,v in result["checks"].items() if not v]
    assert result["details"]["prediction_rows_by_station"]=={"KATL":4966,"KAUS":3067,"KBOS":6077,"KDEN":6485,"KLAX":6835,"KMSY":4577,"KPHX":4325,"KSEA":6325}
