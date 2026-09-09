from __future__ import annotations

import gzip
import hashlib
import importlib.util
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PROGRAM = ROOT / "scripts/research/prepare_lav_native_feature_integration_v1.py"
SPEC = importlib.util.spec_from_file_location("prepare_lav_v1", PROGRAM)
assert SPEC and SPEC.loader
LAV = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(LAV)


def utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def row(decision: str = "2026-05-18T10:15:00Z") -> dict[str, str]:
    return {
        "station": "KBOS",
        "event_local_date": "2026-05-18",
        "decision_time_utc": decision,
        "current_temp_f": "61",
        "consensus_remaining_max_f": "70",
        "max_temp_so_far_f": "64",
    }


def record(initialization: datetime, high_outside_day: bool = False) -> dict:
    valid = [initialization + timedelta(minutes=30, hours=index) for index in range(25)]
    values = [float(60 + index) for index in range(25)]
    if high_outside_day:
        values[19] = 150.0  # 2026-05-19 05:00Z: exclusive next fixed-LST midnight.
    return {
        "valid_times_utc": [LAV.format_utc(value) for value in valid],
        "temperature_2m_f": values,
        "source_payload_sha256": "a" * 64,
    }


RULE = {"standard_utc_offset_minutes": -300}


def test_unavailable_newer_run_cannot_be_selected_and_age_is_exact() -> None:
    decision = utc("2026-05-18T10:15:00Z")
    assert LAV.expected_initialization(decision, 30) == utc("2026-05-18T09:30:00Z")
    assert LAV.expected_initialization(decision, 45) == utc("2026-05-18T09:30:00Z")
    assert LAV.expected_initialization(decision, 60) == utc("2026-05-18T08:30:00Z")
    selected = LAV.select_features(
        row(), RULE, 30, {("KBOS", utc("2026-05-18T09:30:00Z")): record(utc("2026-05-18T09:30:00Z"))}
    )
    assert selected["selected_initialization_utc"] == "2026-05-18T09:30:00Z"
    assert selected["forecast_age_minutes"] == 45
    assert selected["coverage_complete"] is True


def test_fixed_lst_remaining_day_excludes_next_midnight_value() -> None:
    initialization = utc("2026-05-18T09:30:00Z")
    selected = LAV.select_features(
        row(), RULE, 30, {("KBOS", initialization): record(initialization, True)}
    )
    assert selected["settlement_end_utc"] == "2026-05-19T05:00:00Z"
    assert selected["first_required_valid_time_utc"] == "2026-05-18T11:00:00Z"
    assert selected["required_valid_count"] == 18
    assert selected["lav_remaining_max_f"] == 78.0


def test_incomplete_horizon_and_absent_expected_run_remain_explicit() -> None:
    initialization = utc("2026-05-18T09:30:00Z")
    incomplete = record(initialization)
    incomplete["temperature_2m_f"][5] = None
    selected = LAV.select_features(row(), RULE, 30, {("KBOS", initialization): incomplete})
    assert selected["coverage_complete"] is False
    assert selected["is_missing_lav"] == 1
    assert selected["exclusion_reason"] == "required_temperature_missing_or_anomalous"
    absent = LAV.select_features(row(), RULE, 30, {})
    assert absent["exclusion_reason"] == "expected_source_record_missing"
    assert absent["selected_initialization_utc"] == "2026-05-18T09:30:00Z"


def test_numeric_99_is_valid_temperature_not_missing_sentinel() -> None:
    initialization = utc("2026-05-18T09:30:00Z")
    source = record(initialization)
    source["temperature_2m_f"][5] = 99
    selected = LAV.select_features(row(), RULE, 30, {("KBOS", initialization): source})
    assert selected["coverage_complete"] is True
    assert selected["lav_remaining_max_f"] == 99.0


def test_real_anomaly_and_whole_model_date_omission_are_preserved() -> None:
    root = ROOT / "data/external/additional_forecast_collection_v1/lamp_lav"
    extracted = root / "extracted_v2/202309/lmp_lavtxt.202309.0930z.gz.jsonl.gz"
    anomaly = None
    with gzip.open(extracted, "rt", encoding="utf-8") as handle:
        for line in handle:
            candidate = json.loads(line)
            if (
                candidate["station"] == "KLAS"
                and candidate["model_initialization_utc"] == "2023-09-01T09:30:00Z"
            ):
                anomaly = candidate
                break
    assert anomaly is not None
    assert anomaly["temperature_missing_horizon_indices"] == [9]
    assert anomaly["temperature_2m_f"][9] is None
    assert anomaly["temperature_source_anomalies"][0]["raw_token"] == "177"
    raw_path = root / "source/202309/lmp_lavtxt.202309.0930z.gz"
    assert hashlib.sha256(raw_path.read_bytes()).hexdigest() == anomaly["source_payload_sha256"]

    omitted = root / "extracted_v2/202103/lmp_lavtxt.202103.1930z.gz.jsonl.gz"
    with gzip.open(omitted, "rt", encoding="utf-8") as handle:
        dates = {
            json.loads(line)["model_initialization_utc"][:10]
            for line in handle
        }
    assert "2021-03-30" not in dates
