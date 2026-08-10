from __future__ import annotations

import argparse
import sys
from datetime import timezone
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "research"))

import audit_hrrr_zarr_vs_native_grib_v1 as audit  # noqa: E402


def comparison(dtype: str, difference: float) -> dict:
    return {
        "model_cycle_utc": "2025-01-01T00:00:00Z",
        "forecast_hour": 1,
        "station": "KATL",
        "zarr_dtype": dtype,
        "absolute_difference_f": difference,
        "grid_lat_absolute_difference": 0.0,
        "grid_lon_absolute_difference": 0.0,
    }


def test_parse_cycle_spec_is_exact_and_repeatable():
    cycle, leads = audit.parse_cycle_spec(
        "2025-01-01T00:00:00Z=1,12,24"
    )
    assert cycle.tzinfo == timezone.utc
    assert leads == [1, 12, 24]


def test_summary_uses_dtype_specific_precision_gates():
    result = audit.summarize(
        [comparison("<f2", 0.25), comparison("<f4", 0.005)]
    )
    assert result["passes_all_gates"] is True
    failed = audit.summarize([comparison("<f4", 0.02)])
    assert failed["passes_all_gates"] is False


def test_parse_cycle_spec_rejects_missing_leads():
    with pytest.raises(argparse.ArgumentTypeError):
        audit.parse_cycle_spec("2025-01-01T00:00:00Z=")
