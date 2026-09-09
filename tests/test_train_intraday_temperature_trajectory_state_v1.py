from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
PROGRAM = ROOT / "scripts/research/train_intraday_temperature_trajectory_state_v1.py"
SPEC = importlib.util.spec_from_file_location("trajectory_model_test", PROGRAM)
assert SPEC is not None and SPEC.loader is not None
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)


def test_feature_families_keep_tr_decisive_union():
    config = {
        "trajectory_features": ["t1", "t2"],
        "forecast_relative_features": ["r1"],
        "control_features": ["c1", "c2"],
    }
    families = MOD.feature_families(config)
    assert families["T"] == ["t1", "t2", "c1", "c2"]
    assert families["R"] == ["r1", "c1", "c2"]
    assert families["TR"] == ["t1", "t2", "r1", "c1", "c2"]


def test_candidate_location_uses_only_incremental_cap_and_parent_floor():
    c0 = np.asarray([70.0, 70.0, 70.0])
    maximum = np.asarray([68.0, 75.0, 68.0])
    raw = np.asarray([20.0, -20.0, -20.0])
    delta, location = MOD.candidate_location(c0, maximum, raw, 8.0)
    assert np.array_equal(delta, np.asarray([8.0, -8.0, -8.0]))
    assert np.array_equal(location, np.asarray([78.0, 75.0, 68.0]))


def test_pooled_bootstrap_is_equal_station_not_row_weighted():
    values = {"A": [-2.0, -2.0], "B": [1.0] * 50}
    point, interval = MOD.pooled_bootstrap(values, seed=7, count=200)
    assert point == -0.5
    assert len(interval) == 2
    assert interval[0] <= point <= interval[1]


def test_central_coverage_uses_logistic_quantiles():
    assert MOD.central_covered(70.0, 70.0, 2.0, 0.5) == 1.0
    assert MOD.central_covered(90.0, 70.0, 2.0, 0.5) == 0.0


def test_multiplier_grid_is_inclusive_and_deterministic():
    values = MOD.multiplier_grid({"start": 0.5, "end": 0.65, "step": 0.05})
    assert values == [0.5, 0.55, 0.6, 0.65]


def test_leave_one_date_out_center_never_trains_on_own_date(monkeypatch):
    rows = []
    for date_index, date in enumerate(("2026-01-01", "2026-01-02", "2026-01-03")):
        for decision in range(2):
            rows.append(
                {
                    "date": date,
                    "label": 70.0 + date_index,
                    "maximum": 60.0,
                    "trajectory": {"x": float(date_index + decision)},
                }
            )
    c0 = np.asarray([69.0] * len(rows))
    seen_training_dates: list[set[str]] = []

    def fake_fit(matrix, target, dates, alpha):
        seen_training_dates.append(set(dates))
        return {"alpha": alpha, "value": float(np.mean(target))}

    def fake_predict(matrix, model):
        return np.full(len(matrix), model["value"], dtype=float)

    monkeypatch.setattr(MOD.V5, "fit_ridge", fake_fit)
    monkeypatch.setattr(MOD.V5, "predict_ridge", fake_predict)
    delta, location = MOD.leave_one_date_out_centers(
        training_rows=rows,
        training_c0_location=c0,
        names=["x"],
        alpha=1.0,
        clip_f=8.0,
    )
    assert len(delta) == len(rows)
    assert len(location) == len(rows)
    assert seen_training_dates == [
        {"2026-01-02", "2026-01-03"},
        {"2026-01-01", "2026-01-03"},
        {"2026-01-01", "2026-01-02"},
    ]
