"""Black-box gates for the unlaunched V6 full-history package."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PREFLIGHT = ROOT / "scripts/research/preflight_intraday_probability_forecast_adapter_v6_full_history.py"
VALIDATOR = ROOT / "scripts/research/validate_intraday_probability_forecast_adapter_v6_full_history_launch.py"
CONFIG = ROOT / "configs/intraday_probability_forecast_adapter_v6_full_history_launch.json"


def _write_json(path, value):
    path.write_text(json.dumps(value, sort_keys=True), encoding="utf-8")


def _evidence(tmp_path, bare_gap=False, duplicate=False):
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    evidence = tmp_path / "evidence"
    evidence.mkdir()
    for family, item in cfg["source_families"].items():
        common = {
            "history_start_utc": item["history_start_utc"],
            "history_end_utc": item["history_end_utc"],
            "pending_cycles_utc": [], "failed_cycles_utc": [],
            "terminal_status_counts": {"ok": 1},
        }
        if family == "hrrr_supp_v1":
            common.update({"requested_start_utc": item["history_start_utc"], "requested_end_utc": item["history_end_utc"], "expected_cycles": 1, "ok_cycles": 1})
        elif family == "hrrr_temp_v1":
            common.update({"expected_run_count": 1, "terminal_run_count": 1})
        else:
            common.update({"expected_cycle_count": 1, "terminal_cycle_count": 1})
        if bare_gap:
            if family == "hrrr_supp_v1":
                common["expected_cycles"] = 2
            elif family == "hrrr_temp_v1":
                common["expected_run_count"] = 2
            else:
                common["expected_cycle_count"] = 2
        if duplicate:
            common["pending_cycles_utc"] = [item["history_start_utc"], item["history_start_utc"]]
        _write_json(evidence / f"{family}.progress.json", common)
    return evidence


def _run(tmp_path, config=CONFIG, evidence=None):
    out = tmp_path / "launch.json"
    result = subprocess.run([sys.executable, str(PREFLIGHT), "--config", str(config), "--evidence-dir", str(evidence), "--output", str(out)], text=True, capture_output=True)
    return result, out


def test_preflight_is_deterministic_metadata_only(tmp_path):
    evidence = _evidence(tmp_path)
    first, out1 = _run(tmp_path, evidence=evidence)
    second_out = tmp_path / "launch-second.json"
    second = subprocess.run([sys.executable, str(PREFLIGHT), "--evidence-dir", str(evidence), "--output", str(second_out)], text=True, capture_output=True)
    assert first.returncode == second.returncode == 0
    assert out1.read_bytes() == second_out.read_bytes()
    assert json.loads(out1.read_text())["payload_reads"] == 0


@pytest.mark.parametrize("mutation", ["omitted_month", "final_boundary", "stale_program"])
def test_validator_rejects_refreshed_hash_semantic_manifest_mutations(tmp_path, mutation):
    evidence = _evidence(tmp_path)
    result, manifest_path = _run(tmp_path, evidence=evidence)
    assert result.returncode == 0
    manifest = json.loads(manifest_path.read_text())
    if mutation == "omitted_month":
        del manifest["source_families"]["hrrr_temp_v1"]["months"]["2020-05"]
    elif mutation == "final_boundary":
        manifest["availability"]["union_utc_end"] = "2026-06-30T00:00:00Z"
    else:
        manifest["preflight_program_sha256"] = "f" * 64
    manifest.pop("manifest_sha256")
    manifest["manifest_sha256"] = hashlib.sha256(
        (json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n").encode("ascii")
    ).hexdigest()
    bad = tmp_path / f"{mutation}.manifest.json"
    _write_json(bad, manifest)
    rejected = subprocess.run([sys.executable, str(VALIDATOR), "--manifest", str(bad)], text=True, capture_output=True)
    assert rejected.returncode == 1


@pytest.mark.parametrize("mutation", ["wrong_root", "wrong_station", "wrong_delay", "rap"])
def test_independent_validator_rejects_external_contract_mutations(tmp_path, mutation):
    evidence = _evidence(tmp_path)
    ok, manifest = _run(tmp_path, evidence=evidence)
    assert ok.returncode == 0
    cfg = json.loads(CONFIG.read_text())
    if mutation == "wrong_root":
        cfg["source_families"]["gfs_gdex_v1"]["checkpoint_root"] += "-bad"
    if mutation == "wrong_station":
        cfg["station_catalog"]["stations"] = cfg["station_catalog"]["stations"][1:]
    if mutation == "wrong_delay":
        cfg["source_families"]["hrrr_temp_v1"]["publication_delay_minutes"] = 44
    if mutation == "rap":
        cfg["unsupported_families"] = {}
    bad = tmp_path / f"{mutation}.json"
    _write_json(bad, cfg)
    result = subprocess.run([sys.executable, str(VALIDATOR), "--config", str(bad), "--manifest", str(manifest)], text=True, capture_output=True)
    assert result.returncode == 1


@pytest.mark.parametrize("mode", ["bare", "duplicate"])
def test_preflight_rejects_unproved_or_duplicate_checkpoint_gaps(tmp_path, mode):
    result, _ = _run(tmp_path, evidence=_evidence(tmp_path, bare_gap=mode == "bare", duplicate=mode == "duplicate"))
    assert result.returncode == 1


def test_runner_refuses_writable_mount_raw_copy_and_output_collision_contracts():
    runner = (ROOT / "scripts/research/gcp_v6_full_history_startup.sh").read_text(encoding="utf-8")
    orchestrator = (ROOT / "scripts/research/run_v6_full_history_months.py").read_text(encoding="utf-8")
    assert "gcsfuse -o ro" in runner and "mount | grep" in runner
    assert "gcloud storage cp --recursive" not in runner
    assert "NO-GO preflight manifest may not be executed" in orchestrator
    assert "coverage_manifest_sha256" in orchestrator
    assert "shutil.rmtree(out)" in orchestrator
    helper = (ROOT / "scripts/research/launch_v6_full_history_vm.ps1").read_text(encoding="utf-8")
    assert "-not $Execute" in helper
    assert "Output prefix collision" in helper
    assert "NO-GO manifest cannot create a VM" in helper


def test_bundle_manifest_detects_stale_runner_hash(tmp_path):
    evidence = _evidence(tmp_path)
    ok, manifest = _run(tmp_path, evidence=evidence)
    assert ok.returncode == 0
    bad_bundle = tmp_path / "bundle.json"
    _write_json(bad_bundle, {"contains_raw_payloads": False, "launch_config_sha256": hashlib.sha256(CONFIG.read_bytes()).hexdigest(), "runner_sha256": "0" * 64})
    result = subprocess.run([sys.executable, str(VALIDATOR), "--manifest", str(manifest), "--bundle-manifest", str(bad_bundle)], text=True, capture_output=True)
    assert result.returncode == 1
