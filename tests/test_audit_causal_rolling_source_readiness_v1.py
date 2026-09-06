import importlib.util
from pathlib import Path

import pandas as pd
import pytest

PATH = Path(__file__).resolve().parents[1] / "scripts/research/audit_causal_rolling_source_readiness_v1.py"
SPEC = importlib.util.spec_from_file_location("readiness", PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_exact_five_handles_dst_without_later_row_substitution():
    frame = pd.DataFrame({
        "event_local_date": ["2026-03-07", "2026-03-08", "2026-03-08"],
        "decision_time_utc": ["2026-03-07T11:00:00Z", "2026-03-08T10:00:00Z", "2026-03-08T10:15:00Z"],
    })
    assert MODULE.exact_five(frame, "America/Chicago").index.tolist() == [0, 1]
    frame.loc[0, "event_local_date"] = "2026-03-06"
    with pytest.raises(ValueError, match="local date"):
        MODULE.exact_five(frame, "America/Chicago")


@pytest.mark.parametrize("flag,stamp,expected", [
    ("false", "", "assumed_only"),
    ("true", "2026-01-01T10:59:00Z", "certified_by_decision"),
    ("true", "", "certification flag"),
    ("true", "2026-01-01T11:01:00Z", "certified availability after"),
])
def test_assumption_never_becomes_certification(flag, stamp, expected):
    row = {"assumed_available_at_utc": "2026-01-01T11:00:00Z",
           "availability_certified": flag, "certified_available_at_utc": stamp}
    if expected in {"assumed_only", "certified_by_decision"}:
        assert MODULE.classify_timing(row, "2026-01-01T11:00:00Z") == expected
    else:
        with pytest.raises(ValueError, match=expected):
            MODULE.classify_timing(row, "2026-01-01T11:00:00Z")
    with pytest.raises(ValueError, match="assumed availability after"):
        MODULE.classify_timing(row, "2026-01-01T10:59:00Z")


def test_changed_artifact_rejected_even_if_same_length(tmp_path):
    path = tmp_path / "artifact.csv"
    path.write_bytes(b"original")
    contract = {"path": str(path), "sha256": MODULE.sha(path), "bytes": 8}
    assert MODULE.bound(contract, {}) == path
    path.write_bytes(b"modified")
    with pytest.raises(ValueError, match="hash mismatch"):
        MODULE.bound(contract, {})
