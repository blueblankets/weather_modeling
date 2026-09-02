from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent.parent
PROGRAM = ROOT / "scripts/research/analyze_intraday_probability_model_v2.py"
SPEC = importlib.util.spec_from_file_location("model_v2_stability", PROGRAM)
assert SPEC and SPEC.loader
AUDIT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(AUDIT)


BANDS = [
    {"name": "early", "start": "05:00", "end": "08:45"},
    {"name": "mid", "start": "09:00", "end": "13:45"},
    {"name": "late", "start": "14:00", "end": "19:00"},
]


def test_local_time_bands_cover_boundaries_without_overlap() -> None:
    assert AUDIT.time_band("05:00", BANDS) == "early"
    assert AUDIT.time_band("08:45", BANDS) == "early"
    assert AUDIT.time_band("09:00", BANDS) == "mid"
    assert AUDIT.time_band("13:45", BANDS) == "mid"
    assert AUDIT.time_band("14:00", BANDS) == "late"
    assert AUDIT.time_band("19:00", BANDS) == "late"
    with pytest.raises(AUDIT.StabilityAuditError, match="maps to 0 bands"):
        AUDIT.time_band("04:45", BANDS)


def test_summary_uses_event_dates_as_uncertainty_blocks() -> None:
    rows = []
    for event_date, model_probability in (
        ("2026-01-01", 0.9),
        ("2026-01-02", 0.8),
    ):
        for _ in range(3):
            rows.append(
                {
                    "event_local_date": event_date,
                    "thresholds": {
                        70: {
                            "y": 1,
                            "model": model_probability,
                            "raw_model": model_probability,
                            "climatology": 0.5,
                            "consensus": 1.0,
                        }
                    },
                }
            )
    result = AUDIT.summarize(
        rows,
        [70],
        {"resamples": 100, "seed": 2026, "minimum_dates_for_interval": 2},
    )
    assert result["row_count"] == 6
    assert result["date_count"] == 2
    assert result["model_brier"] == pytest.approx(0.025)
    assert result["climatology_brier"] == pytest.approx(0.25)
    assert result["date_block_95pct_ci"] is not None
    assert result["date_block_95pct_ci"][1] < 0


def test_identity_contract_rejects_changed_bytes(tmp_path: Path) -> None:
    path = tmp_path / "artifact.json"
    path.write_bytes(b"accepted\n")
    contract = {
        "path": str(path),
        "bytes": path.stat().st_size,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }
    assert AUDIT.verify_file(contract, "fixture") == path

    path.write_bytes(b"substituted\n")
    with pytest.raises(AUDIT.StabilityAuditError, match="size mismatch"):
        AUDIT.verify_file(contract, "fixture")
