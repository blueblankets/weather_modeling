import importlib.util
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
BUILDER_PATH = ROOT / "scripts/research/build_intraday_probability_forecast_source_remediation_v1.py"
SPEC = importlib.util.spec_from_file_location("source_remediation_builder", BUILDER_PATH)
builder = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(builder)
VALIDATOR_PATH = ROOT / "scripts/research/validate_intraday_probability_forecast_source_remediation_v1.py"
VALIDATOR_SPEC = importlib.util.spec_from_file_location("source_remediation_validator", VALIDATOR_PATH)
validator = importlib.util.module_from_spec(VALIDATOR_SPEC)
VALIDATOR_SPEC.loader.exec_module(validator)


def config():
    return json.loads((ROOT / "configs/intraday_probability_forecast_source_remediation_v1.json").read_text())


def evidence_root(cfg):
    return ROOT / cfg["evidence_root"]


def test_final_row_reconciliation_counts_and_hrrr_overlap():
    cfg = config()
    entries, _ = builder.transfer_entries(cfg, evidence_root(cfg))
    rows, stats = builder.final_rows(cfg, evidence_root(cfg), entries)
    assert {family: stats[family]["final_non_ok_count"] for family in cfg["families"]} == {
        "gefs_operational_v1": 18,
        "gfs_gdex_v1": 37,
        "hrrr_supp_v1": 767,
        "hrrr_temp_v1": 766,
    }
    hrrr = {(row["family"], row["cycle_utc"]) for row in rows if row["family"].startswith("hrrr_")}
    shared = {cycle for family, cycle in hrrr if ("hrrr_temp_v1", cycle) in hrrr and ("hrrr_supp_v1", cycle) in hrrr}
    assert shared


def test_evidence_lock_mutation_fails_closed(tmp_path):
    cfg = config()
    lock = json.loads((ROOT / cfg["evidence_lock_path"]).read_text())
    lock["objects"][0]["generation"] = "fabricated"
    lock_path = tmp_path / "lock.json"
    lock_path.write_text(json.dumps(lock))
    cfg["evidence_lock_path"] = str(lock_path)
    with pytest.raises(builder.RemediationError, match="lock canonical hash"):
        builder.transfer_entries(cfg, evidence_root(config()))


def test_independent_validator_rejects_evidence_lock_mutation(tmp_path):
    cfg = config()
    lock = json.loads((ROOT / cfg["evidence_lock_path"]).read_text())
    lock["objects"][0]["generation"] = "fabricated"
    lock_path = tmp_path / "lock.json"
    lock_path.write_text(json.dumps(lock))
    cfg["evidence_lock_path"] = str(lock_path)
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps(cfg))
    result = validator.validate(
        config_path,
        ROOT / "reports/research/intraday_probability_forecast_adapter_v6/source_remediation_v1",
    )
    assert result["status"] == "FAIL"
    assert any("evidence lock" in error for error in result["errors"])


def test_unknown_status_and_count_mismatch_fail_closed(tmp_path):
    terminal = tmp_path / "terminal.jsonl"
    terminal.write_text(json.dumps({
        "model_cycle_utc": "2026-01-01T00:00:00Z", "status": "unknown", "collection_id": "x", "collector_sha256": "x", "config_canonical_sha256": "x", "station_catalog_canonical_sha256": "x", "model_key": "x"
    }) + "\n")
    cfg = {"families": {"x": {"terminal_relative_path": "terminal.jsonl", "cadence_hours": 1, "start_utc": "2026-01-01T00:00:00Z", "end_utc": "2026-01-01T00:00:00Z", "expected_cycles": 1, "expected_final_non_ok": 1, "known_statuses": ["ok"], "required_lineage_fields": ["collection_id", "collector_sha256", "config_canonical_sha256", "station_catalog_canonical_sha256", "model_key"]}}, "retry_classification": {"retry_candidate_statuses": [], "unresolved_pending_live_probe_statuses": []}}
    with pytest.raises(builder.RemediationError, match="unknown status"):
        builder.final_rows(cfg, tmp_path, {("x", "terminal"): {"generation": "1", "content_sha256": "x"}})


def test_offline_build_is_deterministic_and_probe_budget_rejects(tmp_path):
    cfg = config()
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps(cfg))
    one = tmp_path / "one"
    two = tmp_path / "two"
    builder.build(config_path, one)
    builder.build(config_path, two)
    assert {p.name: builder.sha_file(p) for p in one.iterdir()} == {p.name: builder.sha_file(p) for p in two.iterdir()}
    entries, _ = builder.transfer_entries(cfg, evidence_root(cfg))
    rows, _ = builder.final_rows(cfg, evidence_root(cfg), entries)
    with pytest.raises(builder.RemediationError, match="probe limit"):
        builder.live_probes(cfg, rows, 9)
