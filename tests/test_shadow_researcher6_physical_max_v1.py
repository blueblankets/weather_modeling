"""#70 never uses a real event without independent source/operator receipts."""
from __future__ import annotations
import importlib.util
from pathlib import Path
import numpy as np
import pytest

SCRIPT=Path(__file__).resolve().parents[1]/"scripts/research/shadow_researcher6_physical_max_v1.py"
SPEC=importlib.util.spec_from_file_location("physical_shadow",SCRIPT)
assert SPEC and SPEC.loader
M=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)


def event():
    return {
        "station":"KATL","event_local_date":"2026-11-05",
        "decision_time_utc":"2026-11-05T14:00:00Z",
        "source_cycle_utc":"2026-11-05T12:00:00Z",
        "first_received_utc":"2026-11-05T12:10:00Z",
        "parser_ready_utc":"2026-11-05T12:12:00Z",
        "feature_ready_utc":"2026-11-05T12:13:00Z",
        "consumer_ready_utc":"2026-11-05T12:15:00Z",
        "original_B_location_f":65.0,
        "original_B_scale_f":1.0,
        "max_temp_so_far_f":64.2
    }


def test_no_real_inference():
    with pytest.raises(RuntimeError,match="DISABLED"):
        M.real_inference()


def test_source_frozen_mock_only_and_physical_bound():
    st=M.disabled_state()
    assert st["original_B_real_accepted_events_in_freeze_ledger"]==0
    assert st["original_B_model_feature_count"]==29
    assert not st["live_inference_enabled"]
    assert "max_temp_so_far_f" in st["original_B_required_operator_columns"]
    result=M.synthetic_only(event(),st)
    assert result["status"]=="SYNTHETIC_ONLY_NOT_ACCEPTED"
    p=np.array(result["physical_max_censored_survival_40_to_110"])
    old=np.array(result["original_55_survival_40_to_110"])
    assert len(p)==71 and np.all(np.diff(p)<=0)
    assert p[24]==1. and p[25]==old[25]


def test_reject_postdecision_source_and_noncausal_availability_order():
    st=M.disabled_state()
    e=event();e["consumer_ready_utc"]="2026-11-05T14:02:00Z"
    with pytest.raises(ValueError,match="future"):
        M.synthetic_only(e,st)
    e=event();e["parser_ready_utc"]="2026-11-05T12:30:00Z"
    with pytest.raises(ValueError,match="sequence"):
        M.synthetic_only(e,st)
    e=event();e["event_local_date"]="2026-06-20"
    with pytest.raises(ValueError,match="historically exposed"):
        M.synthetic_only(e,st)
