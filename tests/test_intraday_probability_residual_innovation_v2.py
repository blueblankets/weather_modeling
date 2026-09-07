from __future__ import annotations

import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
RESEARCH = ROOT / "scripts/research"
if str(RESEARCH) not in sys.path:
    sys.path.insert(0, str(RESEARCH))

import collect_intraday_probability_residual_innovation_v2_forecasts as source
import build_intraday_probability_residual_innovation_v2_training as training
import build_intraday_probability_residual_innovation_v2_fresh_surface as fresh


CONFIG = json.loads((ROOT / "configs/intraday_probability_residual_innovation_v2.json").read_text())


def test_selected_cycle_respects_frozen_delays():
    decision = datetime(2026, 7, 15, 12, tzinfo=timezone.utc)
    assert source.utc_text(source.selected_cycle(decision, 45, 1)) == "2026-07-15T11:00:00Z"
    assert source.utc_text(source.selected_cycle(decision, 210, 6)) == "2026-07-15T06:00:00Z"
    assert source.utc_text(source.selected_cycle(decision, 240, 6)) == "2026-07-15T06:00:00Z"


def test_interpolation_is_same_run_and_bounded():
    cycle = datetime(2026, 7, 15, 11, tzinfo=timezone.utc)
    obs = datetime(2026, 7, 15, 11, 45, tzinfo=timezone.utc)
    value = training.interpolate(obs, cycle, 0, 1, 60.0, 64.0, 60.0)
    assert value == pytest.approx(63.0)
    too_old = datetime(2026, 7, 15, 9, 45, tzinfo=timezone.utc)
    assert math.isnan(training.interpolate(too_old, cycle, 0, 1, 60.0, 64.0, 60.0))


@pytest.mark.parametrize(
    ("elevation", "expected"),
    [(-20, "deep_night"), (-12, "nautical"), (-6, "civil"), (0, "sun_up")],
)
def test_solar_regimes_are_frozen(elevation, expected):
    assert training.solar_regime(CONFIG, float(elevation)) == expected


def test_expected_bias_uses_only_strictly_prior_120_days():
    rows = []
    start = datetime(2026, 1, 1).date()
    for index in range(35):
        day = start.fromordinal(start.toordinal() + index)
        rows.append({
            "station": "KSEA",
            "event_local_date": day.isoformat(),
            "solar_regime": "deep_night",
            "aligned_hrrr_obs_error_f": float(index),
            "aligned_gfs_obs_error_f": float(index),
        })
    bias, method, count = training.expected_bias(rows, 34, "hrrr", CONFIG)
    assert method == "station_model_solar_120d"
    assert count == 34
    assert bias == pytest.approx(sum(range(34)) / 34)


def test_fixed_c0_selects_highest_already_committed_fold():
    models = fresh.fixed_c0_models(CONFIG)
    expected = {"KATL": 3, "KAUS": 2, "KBOS": 4, "KDEN": 4, "KLAX": 5, "KMSY": 3, "KPHX": 3, "KSEA": 4}
    assert {station: row["fold_id"] for station, row in models.items()} == expected


def test_label_config_is_fresh_and_non_market():
    label = json.loads((ROOT / "configs/intraday_probability_residual_innovation_v2_labels.json").read_text())
    assert label["date_start"] == "2026-07-01"
    assert label["date_end"] == "2026-08-31"
    assert label["expected_station_dates"] == 496
    assert "market" not in label["source"]["role"].lower()


def test_fresh_plan_preserves_full_496_key_universe_before_labels():
    states = {
        station: source.load_observation_state(CONFIG, station)
        for station in CONFIG["stations"]
    }
    planned = source.plan(CONFIG, states)
    ledger = planned["inclusion_ledger"]
    keys = [(row["station"], row["event_local_date"]) for row in ledger]
    assert len(ledger) == 496
    assert len(set(keys)) == 496
    included = {
        (row["station"], row["event_local_date"])
        for row in ledger
        if row["included_for_source_collection"]
    }
    planned_keys = {(row["station"], row["event_local_date"]) for row in planned["rows"]}
    assert included == planned_keys
    assert len(planned_keys) == 393


def test_fresh_bias_window_is_fixed_at_june_30_not_test_date():
    history = []
    for ordinal in range(1, 121):
        day = datetime(2026, 6, 30).date().fromordinal(
            datetime(2026, 6, 30).date().toordinal() - ordinal + 1
        )
        history.append({
            "station": "KSEA",
            "event_local_date": day.isoformat(),
            "solar_regime": "deep_night",
            "aligned_hrrr_obs_error_f": 2.0,
            "aligned_gfs_obs_error_f": 3.0,
        })
    july = {"station": "KSEA", "event_local_date": "2026-07-01", "solar_regime": "deep_night"}
    august = {"station": "KSEA", "event_local_date": "2026-08-31", "solar_regime": "deep_night"}
    assert fresh.fresh_expected_bias(history, july, "hrrr", CONFIG) == fresh.fresh_expected_bias(
        history, august, "hrrr", CONFIG
    )
