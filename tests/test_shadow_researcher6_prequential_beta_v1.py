"""#94 fail-closed live path and SHA-bound source-timing synthetic tests."""
from __future__ import annotations
import importlib.util
from pathlib import Path
import numpy as np
import pytest

SOURCE=Path(__file__).resolve().parents[1]/"scripts/research/shadow_researcher6_prequential_beta_v1.py"
SPEC=importlib.util.spec_from_file_location("shadow_beta",SOURCE)
assert SPEC and SPEC.loader
M=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)


def synthetic():
    return {
        "station":"KATL","event_local_date":"2026-11-05",
        "decision_time_utc":"2026-11-05T14:00:00Z",
        "source_cycle_utc":"2026-11-05T12:00:00Z",
        "first_received_utc":"2026-11-05T12:10:00Z",
        "parser_ready_utc":"2026-11-05T12:11:00Z",
        "feature_ready_utc":"2026-11-05T12:12:00Z",
        "consumer_ready_utc":"2026-11-05T12:13:00Z",
        "frozen_B_location_f":66.0,"frozen_B_scale_f":1.2,"original_55_skew":-.3
    }


def test_never_allows_real_inference():
    with pytest.raises(RuntimeError,match="DISABLED"):
        M.real_inference()


def test_frozen_B_and_55_sha_check_and_synthetic_only():
    state=M.disabled_state()
    assert state["real_inference_enabled"] is False
    assert state["original_B_real_accepted_events_in_freeze_ledger"]==0
    assert state["original_B_feature_count"]==29
    result=M.synthetic_only(synthetic(),state)
    assert result["status"]=="SYNTHETIC_ONLY_NO_ACTUAL_PRODUCER_EVENT"
    probs=np.array(result["hypothetical_beta_survival_40_to_110"])
    assert len(probs)==71 and np.all(np.diff(probs)<=1e-10)
    assert result["market_orders_enabled"] is False


def test_late_or_inverted_source_receipt_fails_closed():
    state=M.disabled_state()
    bad=synthetic();bad["consumer_ready_utc"]="2026-11-05T14:01:00Z"
    with pytest.raises(ValueError,match="future"):
        M.synthetic_only(bad,state)
    bad=synthetic();bad["parser_ready_utc"]="2026-11-05T12:30:00Z"
    with pytest.raises(ValueError,match="sequence"):
        M.synthetic_only(bad,state)
    bad=synthetic();bad["event_local_date"]="2026-06-01"
    with pytest.raises(ValueError,match="old exposed"):
        M.synthetic_only(bad,state)
