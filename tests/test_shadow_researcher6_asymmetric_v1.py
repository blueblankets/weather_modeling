"""Future #55 is disabled; synthetic adapters must preserve timing/probability."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

SCRIPT=Path(__file__).resolve().parents[1]/"scripts/research/shadow_researcher6_asymmetric_v1.py"
SPEC=importlib.util.spec_from_file_location("asym_shadow",SCRIPT)
assert SPEC and SPEC.loader
SHADOW=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SHADOW)


def test_synthetic_only_no_real_prospective_inference():
    with pytest.raises(RuntimeError, match="candidate disabled"):
        SHADOW.prospective_shadow({"station":"KATL"})


def _event():
    return {
        "station":"KATL","event_local_date":"2026-11-05",
        "decision_time_utc":"2026-11-05T14:00:00Z",
        "source_cycle_utc":"2026-11-05T12:00:00Z",
        "first_received_utc":"2026-11-05T12:15:00Z",
        "feature_ready_utc":"2026-11-05T12:18:00Z",
        "consumer_ready_utc":"2026-11-05T12:19:00Z",
        "b_location_f":65.0,"b_scale_f":1.0
    }


def test_synthetic_input_and_probabilities_only():
    state=SHADOW.export_disabled_state()
    assert len(state["stations"])==8
    assert state["candidate_enabled_for_real_events"] is False
    out=SHADOW.synthetic_shadow(_event(),state)
    assert out["status"]=="SYNTHETIC_DIAGNOSTIC_NOT_ACCEPTED_NO_DEPLOYMENT"
    assert len(out["baseline_survival_40_to_110"])==71
    assert np.all(np.diff(out["candidate_survival_40_to_110"])<=0)
    assert np.isclose(out["baseline_survival_40_to_110"][25],.5)
    assert out["source_receipt_certified"] is False
    assert out["model_refit_performed"] is False


def test_future_receipt_invalid_and_reordered_rejected():
    state=SHADOW.export_disabled_state()
    x=_event();x["consumer_ready_utc"]="2026-11-05T14:00:01Z"
    with pytest.raises(ValueError,match="after decision"):
        SHADOW.synthetic_shadow(x,state)
    x=_event();x["feature_ready_utc"]="2026-11-05T12:25:00Z"
    with pytest.raises(ValueError,match="noncausal"):
        SHADOW.synthetic_shadow(x,state)
    x=_event();x["event_local_date"]="2026-06-15"
    with pytest.raises(ValueError,match="pre-freeze"):
        SHADOW.synthetic_shadow(x,state)
