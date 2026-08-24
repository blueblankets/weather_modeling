import importlib.util
import json
import shutil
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


OUTPUT = ROOT / "reports/research/intraday_probability_forecast_adapter_v6/source_remediation_v1"


def copied_output(tmp_path):
    target = tmp_path / "output"
    shutil.copytree(OUTPUT, target)
    return target


def refresh_build_manifest(output):
    manifest_path = output / "build_manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["files"] = {
        path.name: builder.sha_file(path)
        for path in sorted(output.iterdir())
        if path.is_file() and path.name != "build_manifest.json"
    }
    manifest_path.write_bytes(builder.canonical(manifest))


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


def test_validator_rejects_status_classification_attack_with_refreshed_hash(tmp_path):
    output = copied_output(tmp_path)
    path = output / "final_non_ok_cycles.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    rows[0]["final_status"] = "source_request_failed"
    rows[0]["retry_classification"] = "retry_candidate"
    path.write_bytes(b"".join(builder.canonical(row) for row in rows))
    refresh_build_manifest(output)
    result = validator.validate(ROOT / "configs/intraday_probability_forecast_source_remediation_v1.json", output)
    assert result["status"] == "FAIL"
    assert any("terminal-ledger reconstruction" in error for error in result["errors"])


def test_validator_rejects_duplicate_omit_attack_with_preserved_counts(tmp_path):
    output = copied_output(tmp_path)
    path = output / "final_non_ok_cycles.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    family = rows[0]["family"]
    indices = [index for index, row in enumerate(rows) if row["family"] == family]
    rows[indices[-1]] = dict(rows[indices[0]])
    path.write_bytes(b"".join(builder.canonical(row) for row in rows))
    refresh_build_manifest(output)
    result = validator.validate(ROOT / "configs/intraday_probability_forecast_source_remediation_v1.json", output)
    assert result["status"] == "FAIL"


def test_validator_rejects_retry_manifest_semantic_mutation_with_refreshed_hash(tmp_path):
    output = copied_output(tmp_path)
    path = output / "retry_manifest_gfs_gdex_v1.json"
    manifest = json.loads(path.read_text())
    manifest["jobs"][0]["missing_reason"] = "fabricated"
    path.write_bytes(builder.canonical(manifest))
    refresh_build_manifest(output)
    result = validator.validate(ROOT / "configs/intraday_probability_forecast_source_remediation_v1.json", output)
    assert result["status"] == "FAIL"
    assert any("retry manifest" in error for error in result["errors"])


def test_validator_rejects_cross_family_summary_mutation_with_refreshed_hash(tmp_path):
    output = copied_output(tmp_path)
    path = output / "cross_family_cycle_summary.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    rows[0]["hrrr_pair_preserved"] = False
    path.write_bytes(b"".join(builder.canonical(row) for row in rows))
    refresh_build_manifest(output)
    result = validator.validate(ROOT / "configs/intraday_probability_forecast_source_remediation_v1.json", output)
    assert result["status"] == "FAIL"
    assert any("cross-family cycle summary" in error for error in result["errors"])


def test_validator_rejects_coordinated_mutable_evidence_trust_root(tmp_path):
    output = copied_output(tmp_path)
    config = json.loads((ROOT / "configs/intraday_probability_forecast_source_remediation_v1.json").read_text())
    config["evidence_lock_canonical_sha256"] = "refreshed-by-attacker"
    config_path = tmp_path / "mutated_config.json"
    config_path.write_bytes(builder.canonical(config))
    manifest = json.loads((output / "build_manifest.json").read_text())
    manifest["config_sha256"] = builder.sha_file(config_path)
    (output / "build_manifest.json").write_bytes(builder.canonical(manifest))
    result = validator.validate(config_path, output)
    assert result["status"] == "FAIL"
    assert any("trust root" in error or "evidence lock" in error for error in result["errors"])


def test_gfs_probe_uses_file_server_identity_url():
    cfg = config()
    entries, _ = builder.transfer_entries(cfg, evidence_root(cfg))
    rows, _ = builder.final_rows(cfg, evidence_root(cfg), entries)
    row = next(row for row in rows if row["family"] == "gfs_gdex_v1")
    url, method, _ = builder.source_url(row["family"], row)
    assert method == "HEAD"
    assert "/fileServer/" in url
    assert "/ncss/" not in url
    assert url.endswith(".grib2")


def test_family_selection_cannot_remove_canonical_offline_rows(tmp_path):
    cfg = config()
    config_path = tmp_path / "config.json"
    config_path.write_bytes(builder.canonical(cfg))
    output = tmp_path / "output"
    builder.build(config_path, output, families=["gfs_gdex_v1"])
    families = {json.loads(line)["family"] for line in (output / "final_non_ok_cycles.jsonl").read_text().splitlines()}
    assert families == set(cfg["families"])
