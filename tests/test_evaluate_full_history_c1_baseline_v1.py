from __future__ import annotations

import importlib.util
import json
import math
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / "scripts/research/evaluate_full_history_c1_baseline_v1.py"
SPEC = importlib.util.spec_from_file_location("full_history_c1_baseline_v1", PATH)
assert SPEC and SPEC.loader
M = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)


def raw(**updates):
    value = {
        "label_max_temp_f": "80", "consensus_remaining_max_f": "79", "max_temp_so_far_f": "75",
        "label_available_at_utc": "2026-01-02T00:00:00Z", "decision_time_utc": "2026-01-01T12:00:00Z",
    }
    value.update(updates)
    return value


def row(date, time="12:00:00Z"):
    return {"date": date, "time": f"{date}T{time}"}


def test_eligibility_matches_v5_core_not_row_status():
    assert M.eligible_raw(raw(row_status="explicit_missing"))
    assert not M.eligible_raw(raw(label_max_temp_f=""))
    assert not M.eligible_raw(raw(consensus_remaining_max_f="nan"))
    assert not M.eligible_raw(raw(label_available_at_utc="2026-01-01T11:00:00Z"))
    assert M.core_ineligibility_reasons(raw(max_temp_so_far_f="")) == ["max_temp_so_far_f"]


def test_training_arms_add_only_prehistory():
    rows = [row("2024-01-01"), row("2025-09-01"), row("2025-09-02"), row("2025-09-03")]
    fold = {"train_dates": ["2025-09-01", "2025-09-02"], "calibration_dates": ["2025-09-03"]}
    short, full = M.training_arms(rows, fold, "2025-09-01")
    assert [x["date"] for x in short] == ["2025-09-01", "2025-09-02"]
    assert [x["date"] for x in full] == ["2024-01-01", "2025-09-01", "2025-09-02"]


def test_training_arms_fail_if_overlap_differs():
    rows = [row("2024-01-01"), row("2025-09-01"), row("2025-09-02")]
    fold = {"train_dates": ["2025-09-01"], "calibration_dates": ["2025-09-03"]}
    with pytest.raises(M.BaselineHistoryError, match="overlap training keys differ"):
        M.training_arms(rows, fold, "2025-09-01")


def test_equal_station_date_weighting_not_decision_weighting():
    rows = [
        {"station": "A", "event_local_date": "d1", "x": 0.0},
        {"station": "A", "event_local_date": "d1", "x": 2.0},
        {"station": "A", "event_local_date": "d2", "x": 4.0},
        {"station": "B", "event_local_date": "d1", "x": 10.0},
    ]
    # A: mean(date means)=2.5; B=10; equal station mean=6.25.
    assert M.equal_station_date(rows, "x") == pytest.approx(6.25)


def test_bootstrap_is_deterministic():
    rows = [
        {"station": station, "event_local_date": date, "x": value}
        for station, values in {"A": [1.0, 2.0, 3.0], "B": [4.0, 5.0, 6.0]}.items()
        for date, value in zip(("d1", "d2", "d3"), values)
    ]
    assert M.stratified_bootstrap(rows, "x", 7, 100) == M.stratified_bootstrap(rows, "x", 7, 100)


def test_c1_row_appends_exact_four_stage1_lav_fields():
    value = raw(
        event_local_date="2026-01-01",
        current_temp_f="77",
        lav_remaining_max_minus_operator_base_f="1.25",
        lav_first_remaining_minus_current_temp_f="-0.5",
        lav_forecast_age_minutes="60",
        is_missing_lav="0",
    )
    result = M.c1_row(value, "KATL", "America/New_York")
    assert len(result["features"]) == 25
    assert result["features"][-4:] == pytest.approx([1.25, -0.5, 60.0, 0.0])

    missing = dict(value)
    missing["lav_remaining_max_minus_operator_base_f"] = ""
    missing["lav_first_remaining_minus_current_temp_f"] = ""
    missing["lav_forecast_age_minutes"] = ""
    missing["is_missing_lav"] = "1"
    result = M.c1_row(missing, "KATL", "America/New_York")
    assert all(math.isnan(x) for x in result["features"][-4:-1])
    assert result["features"][-1] == 1.0


def test_frozen_config_binds_current_input_identities_and_model_contract():
    config_path = ROOT / "reports/research/full_history_c1_baseline_v1/config.json"
    config = M.load_config(config_path)
    accepted = config["accepted_primary_lag"]
    features = M.resolve(accepted["features_path"])
    folds = M.resolve(accepted["folds_path"])
    stage1_manifest = M.resolve(config["stage1"]["root"]) / "PANEL_MANIFEST.json"
    M.verify(features, accepted["features_sha256"], size=int(accepted["features_bytes"]))
    M.verify(folds, accepted["folds_sha256"], size=int(accepted["folds_bytes"]))
    M.verify(
        stage1_manifest,
        config["stage1"]["panel_manifest_sha256"],
        size=int(config["stage1"]["panel_manifest_bytes"]),
    )
    metadata = json.loads(stage1_manifest.read_text(encoding="utf-8"))
    assert metadata["verdict"] == "PASS"
    assert int(metadata["partition_count"]) == 768
