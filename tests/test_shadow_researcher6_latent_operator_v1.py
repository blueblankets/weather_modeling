"""#95 future state permanently disabled; synthetic source receipt guards."""
from __future__ import annotations
import importlib.util
from pathlib import Path
import numpy as np
import pytest

SOURCE=Path(__file__).resolve().parents[1]/"scripts/research/shadow_researcher6_latent_operator_v1.py"
SPEC=importlib.util.spec_from_file_location("shadow95",SOURCE)
assert SPEC and SPEC.loader
M=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)


def event():
    return {
        "station":"KATL","event_local_date":"2026-11-05",
        "decision_time_utc":"2026-11-05T20:00:00Z",
        "source_cycle_utc":"2026-11-05T17:00:00Z",
        "first_received_utc":"2026-11-05T17:10:00Z",
        "parser_ready_utc":"2026-11-05T17:12:00Z",
        "feature_ready_utc":"2026-11-05T17:13:00Z",
        "consumer_ready_utc":"2026-11-05T17:14:00Z",
        "original_B_location_f":67.0,"original_B_scale_f":1.5,
        "original_55_skew":-.3,"max_temp_so_far_f":66.0
    }


def test_real_inference_blocked_unconditionally():
    with pytest.raises(RuntimeError,match="DISABLED"):
        M.real_inference()


def test_hash_bound_state_only_renders_synthetic_not_live():
    state=M.disabled_state()
    assert state["real_inference_enabled"] is False
    assert state["original_B_real_accepted_events_in_freeze_ledger"]==0
    assert state["required_original_B_feature_count"]==29
    result=M.synthetic_only(event(),state)
    assert result["status"]=="SYNTHETIC_ONLY_NO_REAL_SOURCE_EVENT"
    assert result["historical_example_lambda"]==0
    a=np.array(result["hypothetical_two_mode_survival_40_to_110"])
    b=np.array(result["original_55_survival_40_to_110"])
    assert np.array_equal(a,b)
    assert len(a)==71 and np.all(np.diff(a)<=0)


def test_source_receipt_chronology_and_historical_date_fail():
    state=M.disabled_state()
    e=event();e["consumer_ready_utc"]="2026-11-05T20:01:00Z"
    with pytest.raises(ValueError,match="future"):
        M.synthetic_only(e,state)
    e=event();e["parser_ready_utc"]="2026-11-05T17:30:00Z"
    with pytest.raises(ValueError,match="inverted"):
        M.synthetic_only(e,state)
    e=event();e["event_local_date"]="2026-05-01"
    with pytest.raises(ValueError,match="historically exposed"):
        M.synthetic_only(e,state)
