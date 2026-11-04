"""Check independent published-score reconstruction and block uncertainty."""

from __future__ import annotations

import importlib.util
from datetime import date, timedelta
from pathlib import Path

import numpy as np

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/research/audit_researcher6_prequential_outputs_v1.py"
SPEC = importlib.util.spec_from_file_location("prequential_output_audit", SCRIPT)
assert SPEC and SPEC.loader
AUDIT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(AUDIT)


def test_reconstruct_crps_zero_for_perfect_integer_climate_day():
    # Narrow logistic mass around an integer temperature: score approaches zero.
    near_perfect = AUDIT.crps_from_location(70., 70.5, 0.001)
    poor = AUDIT.crps_from_location(70., 78., 1.)
    assert near_perfect < 1e-10
    assert poor > near_perfect


def test_moving_week_blocks_respect_station_date_unit_and_constant_delta():
    days = [(date(2026, 1, 1) + timedelta(days=i)).isoformat() for i in range(28)]
    scores = {(f"ST{i}", d): [-.02, -.02, -.02] for i in range(8) for d in days}
    assert np.isclose(AUDIT.pooled_equal_station_date(scores), -0.02)
    ci = AUDIT.moving_week_block_bootstrap(scores)
    assert all(np.isclose(x, -0.02) for x in ci)
