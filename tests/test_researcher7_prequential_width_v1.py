"""Focused tests for frozen composition provenance and statistical weighting."""
from __future__ import annotations

import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

SRC = Path(__file__).resolve().parents[1] / "scripts/research"
sys.path.insert(0, str(SRC))
import score_researcher7_prequential_width_v1 as exp  # noqa: E402


def test_combination_center_and_scale_are_both_used():
    original = exp.prior.logistic_survival(np.array([70.0]), np.array([1.0]))
    moved_center = exp.prior.logistic_survival(np.array([72.0]), np.array([1.0]))
    composite = exp.prior.logistic_survival(np.array([72.0]), np.array([1.5]))
    assert not np.allclose(original, moved_center)
    assert not np.allclose(moved_center, composite)
    masses = exp.prior.probability_masses(composite)
    assert masses.min() >= 0
    assert masses.sum(axis=1)[0] == pytest.approx(1)


def test_same_calendar_week_blocks_all_stations_jointly():
    rows = []
    for k in range(28):
        date_key = (date(2026, 2, 1) + timedelta(days=k)).isoformat()
        for st in exp.STATIONS:
            rows.append({"station": st, "event_local_date": date_key,
                         "delta_vs_b_f": k * 0.01})
    frame = pd.DataFrame(rows)
    a = exp.joint_calendar_week_ci(frame, "delta_vs_b_f", draws=120, seed=1)
    b = exp.joint_calendar_week_ci(frame, "delta_vs_b_f", draws=120, seed=1)
    assert a == b
    assert a[0] < a[1]


def test_uncommitted_source_fails_closed(tmp_path):
    bogus = tmp_path / "predictions.csv.gz"
    bogus.write_bytes(b"not a source")
    with pytest.raises((ValueError, subprocess.CalledProcessError, RuntimeError)):
        exp.check_committed_blob(bogus, "0" * 64)
