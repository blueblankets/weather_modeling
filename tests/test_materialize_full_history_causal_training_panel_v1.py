from __future__ import annotations

import gzip
import importlib.util
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
PROGRAM = ROOT / "scripts/research/materialize_full_history_causal_training_panel_v1.py"
SPEC = importlib.util.spec_from_file_location("full_history_materializer_v1", PROGRAM)
assert SPEC and SPEC.loader
M = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)


def utc(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def baseline(station: str = "KBOS", event_date: str = "2026-05-18", decision: str = "2026-05-18T10:15:00Z") -> dict:
    row = {
        "station": station,
        "event_local_date": event_date,
        "decision_time_utc": decision,
        "label_max_temp_f": "75",
        "label_available_at_utc": "2026-05-20T00:00:00Z",
        "label_authoritative_for_kalshi": "false",
        "label_proxy_reason": "acis_proxy",
        "label_settlement_source": "acis_rcc_noaa",
    }
    for name in M.C0_FEATURE_ALLOWLIST:
        row[name] = "1"
    row["consensus_remaining_max_f"] = "70"
    row["max_temp_so_far_f"] = "64"
    row["current_temp_f"] = "61"
    return row


def lav_record(initialization: datetime, *, missing_index: int | None = None) -> dict:
    valid = [initialization + timedelta(minutes=30, hours=i) for i in range(25)]
    values = [60.0 + i for i in range(25)]
    if missing_index is not None:
        values[missing_index] = None
    return {
        "station": "KBOS",
        "model_initialization_utc": M.format_utc(initialization),
        "valid_times_utc": [M.format_utc(item) for item in valid],
        "temperature_2m_f": values,
        "source_payload_sha256": "a" * 64,
        "availability_certified": False,
    }


def identities() -> dict[str, str]:
    return {"forecast": "f" * 64, "observations": "o" * 64, "labels": "l" * 64}


def policy() -> dict:
    return {
        "forecast": "configured_delay_assumption",
        "observations": {"delay_minutes": 15, "certified": False},
        "lav": {"delay_minutes": 30, "certified": False},
        "labels": "outcome_only",
    }


def test_lav_cutoff_is_exact_and_never_falls_back_to_older_run() -> None:
    row = baseline()
    rule = M.load_settlement_rules()["KBOS"]
    expected = utc("2026-05-18T09:30:00Z")
    older = utc("2026-05-18T08:30:00Z")
    selected = M.select_lav_features(row, rule, {("KBOS", older): lav_record(older)})
    assert selected["lav_selected_initialization_utc"] == "2026-05-18T09:30:00Z"
    assert selected["lav_selected_availability_time_utc"] == "2026-05-18T10:00:00Z"
    assert selected["is_missing_lav"] == 1
    assert selected["lav_exclusion_reason"] == "expected_source_record_missing"
    complete = M.select_lav_features(row, rule, {("KBOS", expected): lav_record(expected)})
    assert complete["is_missing_lav"] == 0
    assert complete["lav_forecast_age_minutes"] == 45


def test_fixed_lst_settlement_bounds_do_not_follow_dst() -> None:
    rules = M.load_settlement_rules()
    # Boston civil midnight is 04Z in July, but settlement climate day remains
    # fixed EST (05Z) year-round.
    start, end = M.settlement_bounds("2026-07-15", rules["KBOS"])
    assert M.format_utc(start) == "2026-07-15T05:00:00Z"
    assert M.format_utc(end) == "2026-07-16T05:00:00Z"
    # Decision clocks *do* follow civil DST.
    assert M.format_utc(M.decision_utc("2026-07-15", "05:00", rules["KBOS"])) == "2026-07-15T09:00:00Z"
    assert M.format_utc(M.decision_utc("2026-01-15", "05:00", rules["KBOS"])) == "2026-01-15T10:00:00Z"


def test_duplicate_decision_fails_closed() -> None:
    row = baseline()
    with pytest.raises(M.MaterializationError, match="duplicate baseline decision key"):
        M.validate_baseline_rows([row, dict(row)], "KBOS", "2026-05")


def test_incomplete_lav_horizon_is_explicit_missing_row() -> None:
    row = baseline()
    rule = M.load_settlement_rules()["KBOS"]
    initialization = utc("2026-05-18T09:30:00Z")
    source = lav_record(initialization)
    # 11:00Z is the first required valid time and index 1 in a 09:30 init.
    source["temperature_2m_f"][1] = None
    selected = M.select_lav_features(row, rule, {("KBOS", initialization): source})
    assert selected["is_missing_lav"] == 1
    assert selected["lav_coverage_complete"] == "false"
    assert selected["lav_exclusion_reason"] == "required_temperature_missing_or_anomalous"


def test_complete_lav_source_stays_complete_when_c0_prerequisites_are_missing() -> None:
    row = baseline()
    row["consensus_remaining_max_f"] = ""
    row["current_temp_f"] = ""
    rule = M.load_settlement_rules()["KBOS"]
    initialization = utc("2026-05-18T09:30:00Z")
    selected = M.select_lav_features(
        row, rule, {("KBOS", initialization): lav_record(initialization)}
    )
    assert selected["is_missing_lav"] == 0
    assert selected["lav_coverage_complete"] == "true"
    assert selected["lav_exclusion_reason"] == "none"
    assert selected["lav_remaining_max_f"] != ""
    assert selected["lav_first_remaining_f"] != ""
    assert selected["lav_remaining_max_minus_operator_base_f"] == ""
    assert selected["lav_first_remaining_minus_current_temp_f"] == ""


def test_resume_verifies_before_skip_and_manifest_corruption_fails(tmp_path: Path) -> None:
    row = baseline()
    initialization = utc("2026-05-18T09:30:00Z")
    kwargs = dict(
        station="KBOS",
        month="2026-05",
        baseline_rows=[row],
        lav_index={("KBOS", initialization): lav_record(initialization)},
        output_dir=tmp_path,
        source_identities=identities(),
        availability_policy=policy(),
    )
    first, skipped = M.materialize_partition(**kwargs)
    assert skipped is False
    second, skipped = M.materialize_partition(**kwargs)
    assert skipped is True
    assert first["output"]["sha256"] == second["output"]["sha256"]
    manifest_path = tmp_path / "station=KBOS/month=2026-05/manifest.json"
    manifest_path.write_text("{not json", encoding="utf-8")
    with pytest.raises(M.MaterializationError, match="manifest is corrupt"):
        M.materialize_partition(**kwargs)


def test_resume_detects_data_corruption(tmp_path: Path) -> None:
    initialization = utc("2026-05-18T09:30:00Z")
    kwargs = dict(
        station="KBOS", month="2026-05", baseline_rows=[baseline()],
        lav_index={("KBOS", initialization): lav_record(initialization)},
        output_dir=tmp_path, source_identities=identities(), availability_policy=policy(),
    )
    M.materialize_partition(**kwargs)
    data_path = tmp_path / "station=KBOS/month=2026-05/training_view.csv.gz"
    data_path.write_bytes(data_path.read_bytes() + b"corruption")
    with pytest.raises(M.MaterializationError, match="byte count mismatch"):
        M.materialize_partition(**kwargs)


def test_output_has_exact_model_allowlists_and_outcome_only_label(tmp_path: Path) -> None:
    initialization = utc("2026-05-18T09:30:00Z")
    manifest, _ = M.materialize_partition(
        station="KBOS", month="2026-05", baseline_rows=[baseline()],
        lav_index={("KBOS", initialization): lav_record(initialization)},
        output_dir=tmp_path, source_identities=identities(), availability_policy=policy(),
    )
    assert manifest["contract"]["c0_feature_allowlist"] == list(M.C0_FEATURE_ALLOWLIST)
    assert manifest["contract"]["c1_lav_feature_allowlist"] == list(M.C1_LAV_FEATURE_ALLOWLIST)
    assert manifest["contract"]["labels"] == {"role": "outcome_only", "market_authoritative": False}
    data_path = tmp_path / "station=KBOS/month=2026-05/training_view.csv.gz"
    with gzip.open(data_path, "rt", encoding="utf-8") as handle:
        header = handle.readline().strip().split(",")
    assert tuple(header) == M.OUTPUT_FIELDS


def observation_lineage_fixture(tmp_path: Path) -> tuple[Path, Path, Path]:
    observation = tmp_path / "observations.csv.gz"
    with gzip.open(observation, "wt", encoding="utf-8") as handle:
        handle.write("station,observation_time_utc,value\nKBOS,2026-05-18T10:00:00Z,61\n")
    raw_root = tmp_path / "ncei"
    raw_root.mkdir()
    ledger = raw_root / "terminal_records.jsonl"
    ledger.write_text('{"status":"ok","station":"KBOS"}\n', encoding="utf-8")
    manifest = tmp_path / "observation_manifest.json"
    manifest.write_text(json.dumps({
        "verdict": "PASS",
        "terminal_ledger_sha256": M.sha256_file(ledger),
        "output": {"bytes": observation.stat().st_size, "sha256": M.sha256_file(observation)},
    }), encoding="utf-8")
    return observation, manifest, raw_root


def test_observation_lineage_is_computed_from_verified_artifacts(tmp_path: Path) -> None:
    observation, manifest, raw_root = observation_lineage_fixture(tmp_path)
    identity = M.verify_observation_lineage(observation, manifest, raw_root)
    expected = M.canonical_sha256({
        "normalized_observation_sha256": M.sha256_file(observation),
        "producer_manifest_sha256": M.sha256_file(manifest),
        "terminal_ledger_sha256": M.sha256_file(raw_root / "terminal_records.jsonl"),
    })
    assert identity == expected


def test_observation_lineage_rejects_normalized_artifact_tamper(tmp_path: Path) -> None:
    observation, manifest, raw_root = observation_lineage_fixture(tmp_path)
    observation.write_bytes(observation.read_bytes() + b"tamper")
    with pytest.raises(M.MaterializationError, match="byte count mismatch|SHA-256 mismatch"):
        M.verify_observation_lineage(observation, manifest, raw_root)


def test_observation_lineage_rejects_raw_ledger_tamper(tmp_path: Path) -> None:
    observation, manifest, raw_root = observation_lineage_fixture(tmp_path)
    ledger = raw_root / "terminal_records.jsonl"
    ledger.write_text(ledger.read_text(encoding="utf-8") + "{}\n", encoding="utf-8")
    with pytest.raises(M.MaterializationError, match="terminal ledger SHA-256 mismatch"):
        M.verify_observation_lineage(observation, manifest, raw_root)
