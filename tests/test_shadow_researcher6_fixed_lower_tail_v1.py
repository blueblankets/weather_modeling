"""#65 has synthetic research-only support; real producer events always fail."""
from __future__ import annotations
import importlib.util
from pathlib import Path
import numpy as np
import pytest

SRC=Path(__file__).resolve().parents[1]/"scripts/research/shadow_researcher6_fixed_lower_tail_v1.py"
SPEC=importlib.util.spec_from_file_location("shadow65",SRC)
assert SPEC and SPEC.loader
S=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(S)


def example():
    return {
        "station":"KATL","event_local_date":"2026-11-05",
        "decision_time_utc":"2026-11-05T14:00:00Z",
        "source_cycle_utc":"2026-11-05T12:00:00Z",
        "first_received_utc":"2026-11-05T12:10:00Z",
        "parser_ready_utc":"2026-11-05T12:11:00Z",
        "feature_ready_utc":"2026-11-05T12:12:00Z",
        "consumer_ready_utc":"2026-11-05T12:13:00Z",
        "original_B_location_f":65.0,
        "original_B_scale_f":1.25
    }


def test_real_event_inference_not_allowed():
    with pytest.raises(RuntimeError,match="DISABLED"):
        S.real_inference()


def test_original_B_and_55_sha_bound_shadow_is_synthetic_only():
    st=S.export_disabled_state()
    assert not st["real_inference_enabled"]
    assert st["original_B_accepted_events_in_freeze_ledger"]==0
    assert len(st["historical_last_fold_coefficients_synthetic_only"])==8
    d=S.synthetic_only(example(),st)
    assert d["status"]=="SYNTHETIC_ONLY_NOT_SOURCE_CERTIFIED"
    assert not d["real_market_inference_enabled"]
    assert len(d["candidate_survival_40_to_110"])==71
    assert np.all(np.diff(d["candidate_survival_40_to_110"])<=0)


def test_mock_rejects_late_or_unordered_sources_and_old_dates():
    state=S.export_disabled_state()
    x=example();x["consumer_ready_utc"]="2026-11-05T14:01:00Z"
    with pytest.raises(ValueError,match="after decision"):
        S.synthetic_only(x,state)
    x=example();x["parser_ready_utc"]="2026-11-05T12:20:00Z"
    with pytest.raises(ValueError,match="out of order"):
        S.synthetic_only(x,state)
    x=example();x["event_local_date"]="2026-06-01"
    with pytest.raises(ValueError,match="retrospective"):
        S.synthetic_only(x,state)
