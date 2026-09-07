from __future__ import annotations

import csv
import gzip
import io
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pytest

from scripts.research import build_intraday_probability_training_view_current_run_residual_v1 as builder
from scripts.research import train_intraday_probability_current_run_residual_augmentation_v1 as experiment
from scripts.research import validate_intraday_probability_current_run_residual_augmentation_v1 as model_validator
from scripts.research import validate_intraday_probability_training_view_current_run_residual_v1 as view_validator


def raw_feature_row(time: str = "2026-01-01T10:00:00Z") -> dict[str, str]:
    values = {
        "decision_time_utc": time,
        "consensus_remaining_max_f": "75",
        "max_temp_so_far_f": "70",
        "current_temp_f": "69",
        "hrrr_remaining_max_f": "76",
        "gfs_remaining_max_f": "74",
        "gefs_mean_max_f": "75",
        "gefs_std_max_f": "2",
        "current_minus_max_f": "-1",
        "mins_since_max_temp": "30",
        "near_max_count_1f": "2",
        "near_max_duration_mins": "2",
        "temp_slope_30m": "0.1",
        "temp_slope_60m": "0.2",
        "hrrr_supp_dewpoint_f": "60",
        "hrrr_supp_u_wind_ms": "3",
        "hrrr_supp_v_wind_ms": "4",
        "hrrr_supp_cloud_pct": "20",
        "model_disagreement_std_f": "1",
        "solar_elevation_deg": "5",
        "is_missing_hrrr": "0",
        "is_missing_hrrr_supp": "0",
        "is_missing_gfs": "0",
        "is_missing_gefs": "0",
        "hrrr_obs_error_f": "-2",
        "gfs_obs_error_f": "1",
        "is_missing_hrrr_obs_error": "0",
        "is_missing_gfs_obs_error": "0",
        "hrrr_selected_current_f": "71",
        "hrrr_selected_current_valid_time_utc": "2026-01-01T09:00:00Z",
        "gfs_selected_current_f": "68",
        "gfs_selected_current_valid_time_utc": "2026-01-01T09:00:00Z",
    }
    return values


def test_c0_is_exact_parent_v5_transform_and_c1_adds_only_four_columns() -> None:
    raw = raw_feature_row()
    model_validator.validate_c0_feature_equivalence(raw, "America/New_York")
    c0, c1 = experiment.paired_features(raw, "America/New_York")
    assert len(c0) == 21
    assert len(c1) == 25
    assert c1[-4:] == [-2.0, 1.0, 0.0, 0.0]


def test_residual_sign_and_missingness_are_fail_closed() -> None:
    raw = raw_feature_row()
    raw["hrrr_obs_error_f"] = "2"
    with pytest.raises(experiment.CurrentRunResidualExperimentError, match="observation minus model"):
        experiment.paired_features(raw, "America/New_York")

    raw = raw_feature_row()
    raw["hrrr_selected_current_f"] = ""
    raw["hrrr_obs_error_f"] = ""
    raw["is_missing_hrrr_obs_error"] = "0"
    with pytest.raises(experiment.CurrentRunResidualExperimentError, match="missingness"):
        experiment.paired_features(raw, "America/New_York")


def test_exact_0500_selection_rejects_nonzero_seconds_and_never_substitutes_later() -> None:
    rows = [
        {"date": "2026-01-01", "time": "2026-01-01T10:00:00Z"},
        {"date": "2026-01-02", "time": "2026-01-02T10:00:01Z"},
        {"date": "2026-01-03", "time": "2026-01-03T10:15:00Z"},
    ]
    assert experiment.select_exact_0500(rows, "America/New_York") == [rows[0]]


def test_exact_0500_duplicate_key_fails_closed() -> None:
    row = {"date": "2026-01-01", "time": "2026-01-01T10:00:00Z"}
    with pytest.raises(experiment.CurrentRunResidualExperimentError, match="duplicate"):
        experiment.select_exact_0500([row, dict(row)], "America/New_York")


def test_training_and_calibration_remain_mixed_intraday_but_test_is_exact_0500() -> None:
    rows = [
        {"date": "2026-01-01", "time": "2026-01-01T09:30:00Z", "label_available": "2026-01-01T20:00:00Z"},
        {"date": "2026-01-01", "time": "2026-01-01T10:00:00Z", "label_available": "2026-01-01T20:00:00Z"},
        {"date": "2026-01-02", "time": "2026-01-02T09:45:00Z", "label_available": "2026-01-02T20:00:00Z"},
        {"date": "2026-01-03", "time": "2026-01-03T10:00:00Z", "label_available": "2026-01-03T20:00:00Z"},
        {"date": "2026-01-03", "time": "2026-01-03T10:15:00Z", "label_available": "2026-01-03T20:00:00Z"},
    ]
    fold = {
        "train_dates": ["2026-01-01"],
        "calibration_dates": ["2026-01-02"],
        "embargo_dates": [],
        "test_dates": ["2026-01-03"],
    }
    parts = experiment.build_fold_rows(rows, fold, "America/New_York")
    assert len(parts["training"]) == 2
    assert len(parts["calibration"]) == 1
    assert len(parts["test"]) == 1
    assert parts["test"][0]["time"].endswith("10:00:00Z")
    assert parts["exact_0500_ledger"] == [{
        "event_local_date": "2026-01-03",
        "included": True,
        "decision_time_utc": "2026-01-03T10:00:00Z",
        "exclusion_reason": None,
    }]


def test_fold_label_embargo_uses_actual_timestamps() -> None:
    rows = [
        {"date": "2026-01-01", "time": "2026-01-01T10:00:00Z", "label_available": "2026-01-04T00:00:00Z"},
        {"date": "2026-01-02", "time": "2026-01-02T10:00:00Z", "label_available": "2026-01-02T20:00:00Z"},
        {"date": "2026-01-03", "time": "2026-01-03T10:00:00Z", "label_available": "2026-01-03T20:00:00Z"},
    ]
    fold = {
        "train_dates": ["2026-01-01"],
        "calibration_dates": ["2026-01-02"],
        "embargo_dates": [],
        "test_dates": ["2026-01-03"],
    }
    with pytest.raises(experiment.CurrentRunResidualExperimentError, match="label unavailable"):
        experiment.build_fold_rows(rows, fold, "America/New_York")


def test_residual_imputation_uses_training_fold_only() -> None:
    training = np.asarray([[1.0, np.nan], [3.0, 10.0], [5.0, 20.0]])
    test = np.asarray([[1000.0, -999.0]])
    model = model_validator.validate_training_only_imputation(training, test, ["a", "b", "c"], 1.0)
    assert np.allclose(model["medians"], [3.0, 15.0])


def test_date_weights_total_one_per_training_date() -> None:
    training = np.asarray([[1.0], [2.0], [3.0]])
    test = np.asarray([[999.0]])
    model_validator.validate_training_only_imputation(
        training, test, ["2026-01-01", "2026-01-01", "2026-01-02"], 1.0
    )


def test_parent_identity_guard_fails_closed() -> None:
    config = {
        "parent_v5": {"config_sha256": "0" * 64, "trainer_sha256": "0" * 64},
        "market_inputs_used_for_fit_or_tuning": False,
    }
    with pytest.raises(experiment.CurrentRunResidualExperimentError, match="parent V5 config"):
        experiment.verify_parent(config)


def write_gzip_rows(path: Path, fields: list[str], rows: list[dict[str, str]]) -> None:
    with path.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=fields, lineterminator="\n")
                writer.writeheader()
                writer.writerows([{field: row.get(field, "") for field in fields} for row in rows])


def forecast_context() -> dict:
    cycle_text = "2026-01-01T06:00:00Z"
    cycle_dt = datetime(2026, 1, 1, 6, tzinfo=timezone.utc)
    available = datetime(2026, 1, 1, 7, tzinfo=timezone.utc)
    valid = datetime(2026, 1, 1, 9, tzinfo=timezone.utc)
    return {
        "derived_config": {"max_staleness_hours": {"hrrr": 6.0, "gfs": 12.0}},
        "index": {
            "hrrr": {cycle_text: {
                "cycle_dt": cycle_dt, "available_at_utc": available,
                "grid_identity": "b" * 64,
                "vars": {"temperature_2m": {"": [(valid, 71.0)]}},
            }},
            "gfs": {cycle_text: {
                "cycle_dt": cycle_dt, "available_at_utc": available,
                "grid_identity": "c" * 64,
                "vars": {"temperature_2m": {"": [(valid, 68.0)]}},
            }},
        },
        "cycle_times": {"hrrr": [cycle_dt], "gfs": [cycle_dt]},
        "cycle_names": {"hrrr": [cycle_text], "gfs": [cycle_text]},
    }


def residual_view_fixture(tmp_path: Path) -> tuple[dict, Path, Path, Path, dict]:
    config = json.loads((Path(__file__).resolve().parents[1] / "configs/intraday_probability_current_run_residual_augmentation_v1.json").read_text())
    config["stations"] = {"KATL": dict(config["stations"]["KATL"])}
    panel = tmp_path / "panel.csv.gz"
    row = raw_feature_row()
    row.update({
        "station": "KATL", "event_local_date": "2026-01-01", "threshold_f": "70",
        "label_max_temp_f": "74", "label_available_at_utc": "2026-01-02T12:00:00Z",
        "label_available_by_decision": "0", "label_authoritative_for_kalshi": "false",
        "label_proxy_reason": "fixture", "label_settlement_source": "fixture", "is_missing_asos": "0",
        "current_observation_time_utc": "2026-01-01T09:55:00Z",
        "current_observation_assumed_available_at_utc": "2026-01-01T09:56:00Z",
        "current_observation_source_product": "asos", "current_observation_source_artifact_sha256": "a" * 64,
        "observation_causal_availability_certified": "true", "hrrr_selected_cycle_utc": "2026-01-01T06:00:00Z",
        "hrrr_selected_grid_identity_sha256": "b" * 64, "gfs_selected_cycle_utc": "2026-01-01T06:00:00Z",
        "gfs_selected_grid_identity_sha256": "c" * 64,
    })
    fields = list(dict.fromkeys([*builder.KEY_COLUMNS, "threshold_f", *config["v5_training_view_raw_feature_columns"], "hrrr_obs_error_f", "gfs_obs_error_f", *builder.PROVENANCE_COLUMNS, "label_max_temp_f", "label_available_at_utc", "label_available_by_decision", "label_authoritative_for_kalshi", "label_proxy_reason", "label_settlement_source", "is_missing_asos"]))
    write_gzip_rows(panel, fields, [row])
    panel_manifest = tmp_path / "panel_manifest.json"
    panel_manifest.write_text(json.dumps({"verdict": "PASS", "thresholds_f": [70], "output": {"sha256": builder.digest(panel)}}) + "\n")
    panel_validation = tmp_path / "panel_validation.json"
    panel_validation.write_text(json.dumps({"verdict": "PASS", "panel_sha256": builder.digest(panel)}) + "\n")
    contract = config["stations"]["KATL"]
    contract.update({
        "panel_path": str(panel), "panel_bytes": panel.stat().st_size, "panel_sha256": builder.digest(panel),
        "manifest_path": str(panel_manifest), "manifest_sha256": builder.digest(panel_manifest),
        "validation_path": str(panel_validation), "validation_sha256": builder.digest(panel_validation),
    })
    station_config = dict(contract)
    station_config.update({
        "station": "KATL",
        "v5_training_view_raw_feature_columns": config["v5_training_view_raw_feature_columns"],
        "expected_thresholds_f": [70],
    })
    view = tmp_path / "view.csv.gz"
    context = forecast_context()
    rows, _ = builder.reconstruct_rows(panel, station_config, context)
    builder.write_output(view, builder.output_fields(config), rows)
    manifest_path = tmp_path / "view_manifest.json"
    manifest_path.write_text(json.dumps({"verdict": "PASS", "station": "KATL", "output": {"sha256": builder.digest(view)}}) + "\n")
    return config, view, manifest_path, panel, context


def test_source_reconstruction_rejects_coherently_wrong_panel_residual(tmp_path: Path) -> None:
    config, _, _, panel, context = residual_view_fixture(tmp_path)
    with gzip.open(panel, "rt", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
        fields = list(rows[0])
    rows[0]["hrrr_obs_error_f"] = "-1"
    write_gzip_rows(panel, fields, rows)
    station_config = dict(config["stations"]["KATL"])
    station_config.update({
        "station": "KATL",
        "v5_training_view_raw_feature_columns": config["v5_training_view_raw_feature_columns"],
        "expected_thresholds_f": [70],
    })
    with pytest.raises(builder.ResidualTrainingViewError, match="source reconstruction"):
        builder.reconstruct_rows(panel, station_config, context)


def test_source_reconstruction_rejects_unavailable_selected_cycle(tmp_path: Path) -> None:
    config, _, _, panel, context = residual_view_fixture(tmp_path)
    context["index"]["hrrr"]["2026-01-01T06:00:00Z"]["available_at_utc"] = datetime(
        2026, 1, 1, 11, tzinfo=timezone.utc
    )
    station_config = dict(config["stations"]["KATL"])
    station_config.update({
        "station": "KATL",
        "v5_training_view_raw_feature_columns": config["v5_training_view_raw_feature_columns"],
        "expected_thresholds_f": [70],
    })
    with pytest.raises(builder.ResidualTrainingViewError, match="selected cycle differs"):
        builder.reconstruct_rows(panel, station_config, context)


@pytest.mark.parametrize("field", [
    "hrrr_selected_current_f",
    "hrrr_selected_current_valid_time_utc",
    "current_temp_f",
    "hrrr_obs_error_f",
    "is_missing_hrrr_obs_error",
    "hrrr_selected_grid_identity_sha256",
    "current_observation_source_artifact_sha256",
    "label_available_at_utc",
])
def test_independent_view_validation_rejects_mutations_with_refreshed_output_hash(tmp_path: Path, field: str) -> None:
    config, view, manifest_path, panel, context = residual_view_fixture(tmp_path)
    producer = {"verdict": "PASS", "thresholds_f": [70], "output": {"sha256": builder.digest(panel)}}
    independent = {"verdict": "PASS", "panel_sha256": builder.digest(panel)}
    derived = {"station": "KATL", "output": {"panel_path": str(panel)}}
    original_verify_panel = view_validator.builder.verify_panel
    view_validator.builder.verify_panel = lambda _contract, _station=None: (panel, producer, independent, derived)
    try:
        assert view_validator.validate_station(
            config, "KATL", view, manifest_path, forecast_context=context
        )["verdict"] == "PASS"
    finally:
        view_validator.builder.verify_panel = original_verify_panel
    with gzip.open(view, "rt", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    rows[0][field] = "999" if field not in {
        "hrrr_selected_current_valid_time_utc",
        "hrrr_selected_grid_identity_sha256",
        "current_observation_source_artifact_sha256",
        "label_available_at_utc",
    } else "mutated"
    builder.write_output(view, builder.output_fields(config), rows)
    manifest = json.loads(manifest_path.read_text())
    manifest["output"]["sha256"] = builder.digest(view)
    manifest_path.write_text(json.dumps(manifest) + "\n")
    view_validator.builder.verify_panel = lambda _contract, _station=None: (panel, producer, independent, derived)
    try:
        with pytest.raises(view_validator.ResidualTrainingViewValidationError, match="independent reconstruction"):
            view_validator.validate_station(
                config, "KATL", view, manifest_path, forecast_context=context
            )
    finally:
        view_validator.builder.verify_panel = original_verify_panel


def test_scoring_requires_separate_approval_before_any_output(tmp_path: Path) -> None:
    config = {"scored_outputs": {"directory": str(tmp_path)}}
    with pytest.raises(experiment.CurrentRunResidualExperimentError, match="approval"):
        experiment.score(config, Path("unused.json"), approved=False)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("program", [
    "train_intraday_probability_current_run_residual_augmentation_v1.py",
    "validate_intraday_probability_current_run_residual_augmentation_v1.py",
])
def test_direct_entrypoints_load_repository_modules(program: str) -> None:
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, str(root / "scripts/research" / program), "--help"],
        cwd=root,
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
