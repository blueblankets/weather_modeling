from __future__ import annotations

import importlib.util
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "scripts" / "research" / "generate_nbm_native_feature_panel.py"
CONFIG_PATH = ROOT / "configs" / "nbm_native_feature_v1.json"
SPEC = importlib.util.spec_from_file_location("generate_nbm_native_feature_panel", MODULE_PATH)
assert SPEC and SPEC.loader
panel_generator = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = panel_generator
SPEC.loader.exec_module(panel_generator)


def load_config() -> dict:
    return json.loads(CONFIG_PATH.read_text(encoding="ascii"))


def rows_for_date(config: dict, target_date: str) -> list[dict]:
    return [row for row in config["panel"] if row["target_date_local"] == target_date]


def test_checked_in_config_is_canonical_and_deterministic() -> None:
    built = panel_generator.build_config(ROOT)
    assert CONFIG_PATH.read_bytes() == panel_generator.canonical_json_bytes(built)
    assert panel_generator.build_config(ROOT) == built
    assert built["status"] == "locked_pre_access"
    assert panel_generator.PENDING_RELOCK_PATHS == set()
    assert "pending" not in built["immutable_input_hashes_sha256"].values()


def test_exact_stations_dates_and_360_station_dates() -> None:
    config = load_config()
    expected_days = [2, 5, 8, 11, 14, 17, 20, 23, 26, 28]
    dates = sorted({row["target_date_local"] for row in config["panel"]})

    assert list(config["stations"]) == ["KATL", "KDEN", "KLAX"]
    assert len(dates) == 120
    assert dates[0] == "2023-02-02"
    assert dates[-1] == "2024-01-28"
    assert all(int(value[-2:]) in expected_days for value in dates)
    assert {
        value[:7] for value in dates
    } == {
        "2023-02",
        "2023-03",
        "2023-04",
        "2023-05",
        "2023-06",
        "2023-07",
        "2023-08",
        "2023-09",
        "2023-10",
        "2023-11",
        "2023-12",
        "2024-01",
    }
    assert len(config["panel"]) == 360
    assert len({row["station_date_id"] for row in config["panel"]}) == 360
    assert all(len(rows_for_date(config, value)) == 3 for value in dates)


def test_station_specific_decisions_follow_local_end_midnight_minus_24h() -> None:
    config = load_config()
    by_key = {
        (row["station"], row["target_date_local"]): row for row in config["panel"]
    }
    assert by_key[("KATL", "2023-02-02")]["decision_time_utc"] == "2023-02-02T05:00:00Z"
    assert by_key[("KDEN", "2023-02-02")]["decision_time_utc"] == "2023-02-02T07:00:00Z"
    assert by_key[("KLAX", "2023-02-02")]["decision_time_utc"] == "2023-02-02T08:00:00Z"
    assert by_key[("KATL", "2023-07-02")]["decision_time_utc"] == "2023-07-02T04:00:00Z"
    assert by_key[("KDEN", "2023-07-02")]["decision_time_utc"] == "2023-07-02T06:00:00Z"
    assert by_key[("KLAX", "2023-07-02")]["decision_time_utc"] == "2023-07-02T07:00:00Z"
    assert by_key[("KATL", "2023-11-05")]["decision_time_local"] == (
        "2023-11-05T01:00:00-04:00"
    )
    assert by_key[("KDEN", "2023-11-05")]["decision_time_local"] == (
        "2023-11-05T01:00:00-06:00"
    )
    assert by_key[("KLAX", "2023-11-05")]["decision_time_local"] == (
        "2023-11-05T01:00:00-07:00"
    )

    for row in config["panel"]:
        zone = ZoneInfo(config["stations"][row["station"]]["timezone"])
        end = datetime.fromisoformat(row["target_interval_end_local"])
        decision = datetime.fromisoformat(row["decision_time_utc"].replace("Z", "+00:00"))
        assert decision == end.astimezone(decision.tzinfo) - panel_generator.timedelta(hours=24)
        expected_local = decision.astimezone(zone)
        serialized_local = datetime.fromisoformat(row["decision_time_local"])
        assert serialized_local.replace(tzinfo=None) == expected_local.replace(tzinfo=None)
        assert serialized_local.utcoffset() == expected_local.utcoffset()


def test_expected_valid_hours_preserve_fall_dst_25_hour_day() -> None:
    config = load_config()
    november_fifth = rows_for_date(config, "2023-11-05")
    assert len(november_fifth) == 3
    for row in november_fifth:
        assert row["expected_local_day_hours"] == 25
        assert len(row["expected_valid_times_utc"]) == 25
        assert len(set(row["expected_valid_times_utc"])) == 25

        zone = ZoneInfo(config["stations"][row["station"]]["timezone"])
        local_hours = [
            datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(zone)
            for value in row["expected_valid_times_utc"]
        ]
        assert all(value.date().isoformat() == "2023-11-05" for value in local_hours)
        assert sum(value.hour == 1 for value in local_hours) == 2

    ordinary = rows_for_date(config, "2023-07-02")
    assert all(row["expected_local_day_hours"] == 24 for row in ordinary)


def test_fixed_cycles_and_forecast_hours_exactly_cover_local_day() -> None:
    config = load_config()
    jobs = config["nbm_jobs"] + config["comparator_jobs"]
    assert len(config["nbm_jobs"]) == 360
    assert len(config["comparator_jobs"]) == 720
    assert len({job["job_id"] for job in jobs}) == 1080

    expected_hours = {"nbm_core_v4": 1, "hrrr_conus": 0, "gfs_025": 0}
    for job in jobs:
        cycle = datetime.fromisoformat(job["cycle_utc"].replace("Z", "+00:00"))
        decision = datetime.fromisoformat(job["decision_time_utc"].replace("Z", "+00:00"))
        assert cycle.hour == expected_hours[job["model"]]
        assert cycle.date() == decision.date()
        assert cycle < decision
        assert job["selection"] == "fixed_cycle_fail_closed_no_fallback"
        assert len(job["forecast_hours"]) == job["expected_projection_count"]
        assert [
            panel_generator.iso_utc(
                cycle + panel_generator.timedelta(hours=forecast_hour)
            )
            for forecast_hour in job["forecast_hours"]
        ] == job["expected_valid_times_utc"]

    assert set(config["nbm_collector_configs"]) == {"KATL", "KDEN", "KLAX"}
    assert sum(
        len(value["jobs"]) for value in config["nbm_collector_configs"].values()
    ) == 360
    assert all(
        list(value["stations"]) == [station]
        for station, value in config["nbm_collector_configs"].items()
    )


def test_panel_never_uses_sealed_stations_or_dates() -> None:
    config = load_config()
    sealed_stations = set(config["panel_specification"]["sealed_geographic_stations"])
    assert not sealed_stations.intersection(config["stations"])
    assert all(
        not (
            "2026-04-01" <= row["target_date_local"] <= "2026-06-30"
            or row["station"] in sealed_stations
        )
        for row in config["panel"]
    )


def test_locked_sources_formulas_coverage_and_inference() -> None:
    config = load_config()
    gates = config["source_and_version_gates"]
    assert gates["nbm_core_v4"]["version"] == "NBM v4.1"
    assert gates["nbm_core_v4"]["version_start_cycle_utc_inclusive"] == (
        "2023-01-17T12:00:00Z"
    )
    assert gates["nbm_core_v4"]["version_end_cycle_utc_exclusive"] == (
        "2024-05-15T12:00:00Z"
    )
    assert gates["open_meteo_permitted"] is False
    assert config["fixed_formulas"]["candidate_expanded"] == (
        "C = 0.375 * H + 0.375 * G + 0.25 * N"
    )
    assert config["fixed_formulas"]["candidate_count"] == 1
    assert (
        config["fixed_formulas"]["role"]
        == "diagnostic_only_not_decisive"
    )
    ridge = config["rolling_ridge"]
    assert ridge == {
        "alpha": 1.0,
        "alpha_tuning_permitted": False,
        "baseline_features": [
            "hrrr_daily_max_f",
            "gfs_daily_max_f",
        ],
        "candidate_features": [
            "hrrr_daily_max_f",
            "gfs_daily_max_f",
            "nbm_daily_max_f",
        ],
        "common_training_rows_required": True,
        "expected_prediction_dates_if_complete": 80,
        "fit_scope": "separate_per_station",
        "intercept": True,
        "minimum_history_observations": 40,
        "minimum_outcome_availability_lag_hours": 24,
        "minimum_prediction_dates": 74,
        "minimum_prediction_rows": 222,
        "outcome_availability_timestamp": (
            "UTC(local midnight immediately after training target date)"
        ),
        "outcome_eligibility_gate": (
            "outcome_available_at_utc + 24 hours <= "
            "prediction decision_time_utc"
        ),
        "role": "decisive",
        "standardization": "training_window_population_statistics",
        "standardization_ddof": 0,
        "target_date_gate": (
            "training target_date < prediction target_date"
        ),
        "training_window_observations": 60,
    }
    assert config["coverage_gates"]["minimum_complete_dates"] == 114
    assert config["coverage_gates"]["minimum_complete_station_dates"] == 342
    assert config["inference"]["block_length_scheduled_dates"] == 7
    assert config["inference"]["draws"] == 100000
    assert config["inference"]["seed"] == 20260726
    assert config["inference"]["analysis_looks"] == 1
    assert config["inference"]["optional_stopping_permitted"] is False
    assert config["inference"]["primary_metric"] == (
        "paired walk-forward mean absolute error improvement for "
        "station-level rolling Ridge"
    )
    assert config["data_access_boundary"]["market_files_required"] is False
