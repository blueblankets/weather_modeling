"""#61 historical calibration never authorizes real weather-market inference."""
from __future__ import annotations
import importlib.util
from pathlib import Path
import numpy as np
import pytest

SCRIPT=Path(__file__).resolve().parents[1]/"scripts/research/shadow_researcher6_risk_robust_v1.py"
SPEC=importlib.util.spec_from_file_location("robust_shadow",SCRIPT)
assert SPEC and SPEC.loader
SHADOW=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SHADOW)


def example_event():
    return {
        "station":"KATL","event_local_date":"2026-11-05",
        "decision_time_utc":"2026-11-05T14:00:00Z",
        "source_cycle_utc":"2026-11-05T12:00:00Z",
        "first_received_utc":"2026-11-05T12:10:00Z",
        "parser_ready_utc":"2026-11-05T12:13:00Z",
        "feature_ready_utc":"2026-11-05T12:15:00Z",
        "consumer_ready_utc":"2026-11-05T12:20:00Z",
        "original_B_location_f":65.0,"original_B_scale_f":1.2
    }


def test_real_source_model_inference_fails_closed():
    with pytest.raises(RuntimeError,match="DISABLED"):
        SHADOW.real_inference()


def test_synthetic_uses_verified_eight_station_disabled_freeze_only():
    state=SHADOW.export_disabled_state()
    assert not state["live_inference_enabled"]
    assert not state["model_transfer_approved"]
    assert state["original_B_real_accepted_events"]==0
    assert len(state["historical_last_fold_skew_illustrative_only"])==8
    out=SHADOW.synthetic_diagnostic(example_event(),state)
    assert out["status"]=="SYNTHETIC_ONLY_NO_SOURCE_OR_OUTCOME_CERTIFICATION"
    assert len(out["candidate_survival_40_to_110"])==71
    assert np.all(np.diff(out["candidate_survival_40_to_110"])<=0)
    assert not out["model_refit_performed"]


def test_future_event_timestamps_must_be_causally_ordered():
    state=SHADOW.export_disabled_state()
    obj=example_event()
    obj["feature_ready_utc"]="2026-11-05T15:01:00Z"
    with pytest.raises(ValueError,match="post-decision"):
        SHADOW.synthetic_diagnostic(obj,state)
    obj=example_event()
    obj["parser_ready_utc"]="2026-11-05T12:30:00Z"
    with pytest.raises(ValueError,match="chronology inconsistent"):
        SHADOW.synthetic_diagnostic(obj,state)
    obj=example_event()
    obj["event_local_date"]="2026-06-01"
    with pytest.raises(ValueError,match="historically exposed"):
        SHADOW.synthetic_diagnostic(obj,state)
