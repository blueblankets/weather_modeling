"""The #60 interface is explicitly synthetic-only, never real event scoring."""
from __future__ import annotations
import importlib.util
from pathlib import Path
import numpy as np
import pytest

SCRIPT=Path(__file__).resolve().parents[1]/"scripts/research/shadow_researcher6_split_tail_v1.py"
SPEC=importlib.util.spec_from_file_location("r6_tail_shadow",SCRIPT)
assert SPEC and SPEC.loader
SHADOW=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SHADOW)


def sample():
    return {
        "station":"KATL","event_local_date":"2026-11-05",
        "decision_time_utc":"2026-11-05T14:00:00Z",
        "source_cycle_utc":"2026-11-05T12:00:00Z",
        "first_received_utc":"2026-11-05T12:15:00Z",
        "parser_ready_utc":"2026-11-05T12:16:00Z",
        "feature_ready_utc":"2026-11-05T12:18:00Z",
        "consumer_ready_utc":"2026-11-05T12:19:00Z",
        "frozen_B_location_f":65.0,
        "frozen_B_scale_f":1.2,
    }


def test_real_candidate_is_permanently_disabled_without_future_certificates():
    with pytest.raises(RuntimeError,match="disabled"):
        SHADOW.live_inference()


def test_hash_pinned_disabled_state_and_synthetic_survival():
    state=SHADOW.export_disabled_state()
    assert not state["real_inference_enabled"]
    assert not state["final_architecture_model_frozen"]
    assert state["real_producer_accepted_events"]==0
    assert len(state["reference_coefficients_illustrative_not_approved_for_live"])==8
    p=SHADOW.synthetic_only(sample(),state)
    assert p["state"]=="SYNTHETIC_ONLY_NOT_ACCEPTED"
    assert not p["source_proof_certified"]
    assert len(p["candidate_survival_40_to_110"])==71
    assert np.all(np.diff(p["candidate_survival_40_to_110"])<=0)


def test_mock_rejects_future_or_noncausal_ready_time():
    state=SHADOW.export_disabled_state()
    example=sample();example["consumer_ready_utc"]="2026-11-05T14:01:00Z"
    with pytest.raises(ValueError,match="future"):
        SHADOW.synthetic_only(example,state)
    example=sample();example["parser_ready_utc"]="2026-11-05T12:30:00Z"
    with pytest.raises(ValueError,match="noncausal"):
        SHADOW.synthetic_only(example,state)
    example=sample();example["event_local_date"]="2026-06-20"
    with pytest.raises(ValueError,match="retrospective"):
        SHADOW.synthetic_only(example,state)
