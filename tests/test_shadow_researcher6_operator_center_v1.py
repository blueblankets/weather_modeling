"""Synthetic source chronology and fail-closed real inference contract #72."""
from __future__ import annotations
import importlib.util
from pathlib import Path
import numpy as np
import pytest

SOURCE=Path(__file__).resolve().parents[1]/"scripts/research/shadow_researcher6_operator_center_v1.py"
SPEC=importlib.util.spec_from_file_location("shadow72",SOURCE)
assert SPEC and SPEC.loader
M=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)


def synthetic():
    return {
        "station":"KATL","event_local_date":"2026-11-05",
        "decision_time_utc":"2026-11-05T20:00:00Z",
        "source_cycle_utc":"2026-11-05T18:00:00Z",
        "first_received_utc":"2026-11-05T18:10:00Z",
        "parser_ready_utc":"2026-11-05T18:11:00Z",
        "feature_ready_utc":"2026-11-05T18:12:00Z",
        "consumer_ready_utc":"2026-11-05T18:13:00Z",
        "original_B_center_f":65.0,"original_B_scale_f":1.2,
        "max_temp_so_far_f":64.2
    }


def test_real_event_rejected_unconditionally():
    with pytest.raises(RuntimeError,match="DISABLED"):
        M.real_inference()


def test_original_B_sha_bound_synthetic_only():
    state=M.disabled_state()
    assert state["original_B_accepted_events_in_freeze_ledger"]==0
    assert not state["real_inference_enabled"]
    assert state["original_B_feature_count"]==29
    assert "max_temp_so_far_f" in state["original_B_required_operator_columns"]
    x=M.synthetic_only(synthetic(),state)
    assert x["status"]=="SYNTHETIC_ONLY_NOT_SOURCE_CERTIFIED"
    assert len(x["candidate_survival_40_to_110"])==71
    assert np.all(np.diff(x["candidate_survival_40_to_110"])<=0)
    assert x["no_real_inference_or_market_order"]


def test_synthetic_guard_rejects_future_receipt_out_of_order_or_old_event():
    state=M.disabled_state()
    e=synthetic();e["consumer_ready_utc"]="2026-11-05T20:01:00Z"
    with pytest.raises(ValueError,match="future"):
        M.synthetic_only(e,state)
    e=synthetic();e["feature_ready_utc"]="2026-11-05T18:09:00Z"
    with pytest.raises(ValueError,match="out-of-order"):
        M.synthetic_only(e,state)
    e=synthetic();e["event_local_date"]="2026-06-01"
    with pytest.raises(ValueError,match="historical"):
        M.synthetic_only(e,state)
