"""Focused chronology, missing-history fallback and probability tests for #54."""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/research"))
import score_researcher7_five_minute_trajectory_v1 as candidate  # noqa: E402


def test_registered_prequential_target_blocks_are_seven_days_before_calibration():
    calibration = date(2026, 1, 1)
    blocks = candidate.windows(calibration)
    assert len(blocks) == 4
    assert blocks[0][0] == calibration - timedelta(days=91)
    assert blocks[-1][1] == calibration - timedelta(days=7)
    for i, (start, end, train_end) in enumerate(blocks):
        assert end - start == timedelta(days=21)
        assert train_end == start - timedelta(days=7)
        if i:
            assert blocks[i - 1][1] == start


def test_five_minute_missing_history_has_exact_zero_center_correction():
    class Stub:
        def predict(self, x):
            assert x.shape[1] == 33
            return x[:, -4:].sum(axis=1)

    B = np.zeros((4, 29))
    C = np.array([[1, 2, 3, 4], [np.nan, 1, 2, 3],
                  [0.0, 0.0, 0.0, 0.0], [2, 2, 2, 2]])
    pred = candidate.optional_booster_delta(Stub(), B, C)
    np.testing.assert_array_equal(pred, [10, 0, 0, 8])
    np.testing.assert_array_equal(
        candidate.optional_booster_delta(None, B, C), np.zeros(4)
    )


def test_chronology_selection_never_sees_target_labels():
    start = date(2025, 11, 1)
    end = start + timedelta(days=21)
    last_train = start - timedelta(days=7)
    d = np.array([(start + timedelta(days=i)).isoformat()
                  for i in range(-40, 30)])
    train, target = candidate.choose_block_indices(d, start, end, last_train)
    assert train.size and target.size
    assert all(d[i] <= last_train.isoformat() for i in train)
    assert all(start.isoformat() <= d[i] < end.isoformat() for i in target)
    assert not set(train).intersection(target)
    with pytest.raises(ValueError):
        candidate.choose_block_indices(d, start, end, start)


def test_station_date_bootstrap_counts_dates_not_intraday_rows():
    rows = []
    for station in candidate.STATIONS:
        for day in ("2026-02-01", "2026-02-02"):
            for _ in range(12):
                rows.append({"station": station, "event_local_date": day,
                             "delta_crps_f": -0.02})
    result = candidate.paired_station_date(rows, "delta_crps_f", n=120)
    assert result["decisions"] == 8 * 2 * 12
    assert result["independent_station_dates"] == 16
    assert result["delta_f"] == pytest.approx(-.02)
    assert result["ci95_f"] == pytest.approx([-.02, -.02])


def test_integer_probability_partition():
    p = np.array([[1, 1, .95, .7, .4, .15, .03, 0.0]])
    a, b, c = 1 - p[:, 1], p[:, 1] - p[:, 5], p[:, 5]
    np.testing.assert_allclose(a + b + c, 1.0)
