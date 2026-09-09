from __future__ import annotations

import importlib.util
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
PROGRAM = ROOT / "scripts/research/build_intraday_temperature_trajectory_state_v1.py"
SPEC = importlib.util.spec_from_file_location("trajectory_state_v1", PROGRAM)
assert SPEC and SPEC.loader
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)
CFG = json.loads((ROOT / "configs/intraday_temperature_trajectory_state_v1.json").read_text())


def obs(minute: int, value: float, *, delay: int = 0) -> dict:
    when = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc) + timedelta(minutes=minute)
    available = when + timedelta(minutes=delay)
    return {
        "observation_time_utc": when.isoformat().replace("+00:00", "Z"),
        "assumed_available_at_utc": available.isoformat().replace("+00:00", "Z"),
        "source_product": "page2",
        "source_artifact_sha256": "a" * 64,
        "_observed": when,
        "_available": available,
        "_value": value,
    }


def test_rolling5_is_trailing_and_missing_minutes_are_not_invented():
    rows = [obs(0, 10), obs(1, 11), obs(2, 12), obs(4, 14)]
    series = MOD.rolling5_series(rows, CFG["observation_qc"])
    assert len(series) == 1
    endpoint, value, count, span = series[0]
    assert endpoint.minute == 4
    assert value == pytest.approx((10 + 11 + 12 + 14) / 4)
    assert count == 4
    assert span == 4.0


def test_post_decision_and_not_yet_available_rows_are_excluded(monkeypatch):
    station_cfg = {
        "observation_quality_policy": None,
    }
    monkeypatch.setattr(
        MOD.PANEL,
        "settlement_day_bounds",
        lambda *_: (
            datetime(2026, 1, 1, tzinfo=timezone.utc),
            datetime(2026, 1, 2, tzinfo=timezone.utc),
        ),
    )
    monkeypatch.setattr(MOD.PANEL, "settlement_event_date", lambda *_: "2026-01-01")
    decision = datetime(2026, 1, 1, 12, 10, tzinfo=timezone.utc)
    rows = [obs(i, 70 + i / 10) for i in range(0, 11)]
    rows.append(obs(11, 99))  # measured after decision
    late = obs(9, 98, delay=5)  # measured before, available after decision
    late["observation_time_utc"] = datetime(2026, 1, 1, 11, 59, tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")
    late["_observed"] = datetime(2026, 1, 1, 11, 59, tzinfo=timezone.utc)
    late["assumed_available_at_utc"] = datetime(2026, 1, 1, 12, 11, tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")
    late["_available"] = datetime(2026, 1, 1, 12, 11, tzinfo=timezone.utc)
    rows.append(late)
    state = MOD.materialize_decision_state(
        station="TEST",
        event_local_date="2026-01-01",
        decision_dt=decision,
        station_config=station_cfg,
        observations=rows,
        forecast_index={},
        selected_hrrr_cycle="",
        experiment_config=CFG,
    )
    assert state["latest_observation_time_utc"].startswith("2026-01-01T12:10")
    assert state["rolling5_temp_f"] < 80


def _trajectory(values: list[float]):
    rows = [obs(index, value) for index, value in enumerate(values)]
    return MOD.rolling5_series(rows, CFG["observation_qc"])


def test_spike_plateau_and_level_states_differ():
    spike = _trajectory([70] * 45 + [70, 72, 76, 72, 70] + [70] * 11)
    plateau = _trajectory([70] * 40 + [71, 72, 73, 74, 75] + [75] * 16)
    low = _trajectory([55] * 61)
    assert spike[-1][1] != plateau[-1][1] or MOD.robust_slope(spike[-30:]) != MOD.robust_slope(plateau[-30:])
    assert plateau[-1][1] > low[-1][1]


def test_forecast_interpolation_same_run():
    base = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    series = [(base, 60.0), (base + timedelta(hours=1), 64.0)]
    assert MOD.interpolate_forecast(series, base + timedelta(minutes=30), 60) == pytest.approx(62.0)
    assert MOD.interpolate_forecast(series, base - timedelta(minutes=1), 60) is None


def test_hrrr_reference_cycle_is_causal_not_newer_and_spans_window():
    base = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)

    def entry(cycle_hour: int, available_minute: int, valid_start_hour: int):
        cycle = base + timedelta(hours=cycle_hour)
        series = [
            (base + timedelta(hours=valid_start_hour + offset), 60.0 + offset)
            for offset in range(4)
        ]
        return {
            "cycle_dt": cycle,
            "available_at_utc": base + timedelta(minutes=available_minute),
            "vars": {"temperature_2m": {"": series}},
        }

    forecast_index = {
        "hrrr": {
            "parent": entry(0, 45, 1),
            "older": entry(-1, -15, 0),
            "too_new": entry(1, 105, 1),
        }
    }
    decision = base + timedelta(hours=1)
    selected = MOD.select_hrrr_reference_cycle(
        forecast_index=forecast_index,
        corrected_selected_cycle="parent",
        decision_dt=decision,
        required_times=[base, base + timedelta(hours=1)],
        maximum_bracket_distance_minutes=60,
        maximum_staleness_hours=6,
    )
    assert selected == "older"


def test_hrrr_reference_cycle_prefers_parent_when_parent_spans_window():
    base = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
    series = [(base + timedelta(hours=offset), 60.0 + offset) for offset in range(4)]
    forecast_index = {
        "hrrr": {
            "parent": {
                "cycle_dt": base,
                "available_at_utc": base + timedelta(minutes=45),
                "vars": {"temperature_2m": {"": series}},
            },
            "older": {
                "cycle_dt": base - timedelta(hours=1),
                "available_at_utc": base - timedelta(minutes=15),
                "vars": {"temperature_2m": {"": series}},
            },
        }
    }
    selected = MOD.select_hrrr_reference_cycle(
        forecast_index=forecast_index,
        corrected_selected_cycle="parent",
        decision_dt=base + timedelta(hours=1),
        required_times=[base + timedelta(minutes=30)],
        maximum_bracket_distance_minutes=60,
        maximum_staleness_hours=6,
    )
    assert selected == "parent"


def test_hrrr_reference_cycle_rejects_unavailable_and_stale_runs():
    base = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
    series = [(base + timedelta(hours=offset), 60.0 + offset) for offset in range(4)]
    forecast_index = {
        "hrrr": {
            "parent": {
                "cycle_dt": base,
                "available_at_utc": base + timedelta(hours=2),
                "vars": {"temperature_2m": {"": series}},
            },
            "stale": {
                "cycle_dt": base - timedelta(hours=7),
                "available_at_utc": base - timedelta(hours=6),
                "vars": {"temperature_2m": {"": series}},
            },
        }
    }
    selected = MOD.select_hrrr_reference_cycle(
        forecast_index=forecast_index,
        corrected_selected_cycle="parent",
        decision_dt=base + timedelta(hours=1),
        required_times=[base + timedelta(minutes=30)],
        maximum_bracket_distance_minutes=60,
        maximum_staleness_hours=6,
    )
    assert selected == ""


def test_conflicting_timestamp_fails_closed(monkeypatch):
    station_cfg = {"observation_quality_policy": None}
    monkeypatch.setattr(
        MOD.PANEL,
        "settlement_day_bounds",
        lambda *_: (
            datetime(2026, 1, 1, tzinfo=timezone.utc),
            datetime(2026, 1, 2, tzinfo=timezone.utc),
        ),
    )
    monkeypatch.setattr(MOD.PANEL, "settlement_event_date", lambda *_: "2026-01-01")
    rows = [obs(i, 70) for i in range(5)]
    duplicate = dict(rows[-1])
    duplicate["_value"] = 90.0
    with pytest.raises(MOD.TrajectoryStateError, match="conflicting"):
        MOD.materialize_decision_state(
            station="TEST",
            event_local_date="2026-01-01",
            decision_dt=datetime(2026, 1, 1, 12, 10, tzinfo=timezone.utc),
            station_config=station_cfg,
            observations=[*rows, duplicate],
            forecast_index={},
            selected_hrrr_cycle="",
            experiment_config=CFG,
        )


def test_real_kphx_non_grid_decision_materializes_and_fixed_lst_is_invariant():
    config_path = ROOT / "configs/intraday_temperature_trajectory_state_v1.json"
    config = json.loads(config_path.read_text())
    corrected = (ROOT / config["corrected_worktree"]).resolve()
    index = json.loads((corrected / config["corrected_panel_index"]["path"]).read_text())
    artifacts = index["stations"]["KPHX"]["artifacts"]
    panel_cfg = json.loads((corrected / artifacts["panel_config"]["path"]).read_text())
    verified = MOD.PANEL.verify_input_bindings(panel_cfg)
    forecasts, times, names, _ = MOD.PANEL.load_forecast_index(verified["forecast"]["path"], panel_cfg)
    observations, _ = MOD.PANEL.load_observations(verified["observations"]["path"], panel_cfg, {"2026-05-01"})
    decision = datetime.fromisoformat("2026-05-01T12:07:00+00:00")
    cycle = MOD.PANEL.select_latest_cycle(
        forecasts, times, names, "hrrr", decision, float(panel_cfg["max_staleness_hours"]["hrrr"])
    )
    assert cycle
    state = MOD.materialize_decision_state(
        station="KPHX",
        event_local_date="2026-05-01",
        decision_dt=decision,
        station_config=panel_cfg,
        observations=observations["2026-05-01"],
        forecast_index=forecasts,
        selected_hrrr_cycle=cycle,
        experiment_config=config,
    )
    assert state["decision_time_utc"].endswith("Z")
    assert state["current_forecast_residual_f"] is not None
    assert state["forecast_residual_trend_30m_f_per_hr"] is not None
    assert state["observed_minus_forecast_heating_60m_f"] is not None
    assert state["is_missing_forecast_relative_family"] == 0
    assert state["hrrr_current_reference_cycle_utc"]
    for field in (
        "hrrr_current_reference_cycle_utc",
        "hrrr_trend_reference_cycle_utc",
        "hrrr_heating_reference_cycle_utc",
    ):
        assert state[field]
        assert MOD.PANEL.parse_utc(state[field]) <= MOD.PANEL.parse_utc(cycle)
    # Phoenix never changes offset, so civil and fixed-LST event dates coincide.
    assert MOD.PANEL.settlement_event_date(decision, panel_cfg) == "2026-05-01"
