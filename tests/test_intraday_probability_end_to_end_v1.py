from __future__ import annotations

import csv
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
VALIDATOR = ROOT / "scripts/research/validate_intraday_probability_end_to_end_v1.py"
RUNNER = ROOT / "scripts/research/run_intraday_probability_end_to_end_v1.py"
CONFIG = ROOT / "configs/intraday_probability_end_to_end_v1.json"
LOCK = ROOT / "reports/research/intraday_probability_end_to_end_v1/validator_lock_v1.json"
MANIFEST = ROOT / "reports/research/intraday_probability_end_to_end_v1/integration_manifest_v1.json"


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_validator(manifest: Path, result: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable, str(VALIDATOR), "--config", str(CONFIG),
            "--manifest", str(manifest), "--lock", str(LOCK),
            "--result-out", str(result),
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )


def copied_run(tmp_path: Path) -> tuple[Path, Path]:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    source_run = ROOT / manifest["run_dir"]
    target_run = tmp_path / "run"
    shutil.copytree(source_run, target_run)
    manifest["run_dir"] = str(target_run)
    for command in manifest["commands"]:
        command["log"] = str(
            target_run / "command_logs" / f"{command['stage']}.json"
        )
    target_manifest = tmp_path / "integration_manifest_v1.json"
    target_manifest.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return target_run, target_manifest


def test_canonical_end_to_end_accepts(tmp_path: Path) -> None:
    result = tmp_path / "result.json"
    completed = run_validator(MANIFEST, result)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    payload = json.loads(result.read_text(encoding="utf-8"))
    assert payload["status"] == "PASS"
    assert payload["model_verdict"] == "NO-GO_FOR_STATISTICAL_EVALUATION"


def test_refreshed_hash_trade_action_mutation_rejected(tmp_path: Path) -> None:
    run_dir, manifest_path = copied_run(tmp_path)
    candidate = run_dir / "component_4_market_evaluator/candidate_table_canonical.csv"
    with candidate.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
        fields = list(rows[0])
    rows[0]["trade_action"] = "BUY"
    with candidate.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["output_files"]["component_4"][candidate.name] = file_sha256(candidate)
    manifest["handoffs"]["market_to_integration"]["candidate_sha256"] = file_sha256(candidate)
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    completed = run_validator(manifest_path, tmp_path / "result.json")
    assert completed.returncode != 0
    assert "trading action" in completed.stdout


def test_refreshed_hash_source_handoff_mutation_rejected(tmp_path: Path) -> None:
    run_dir, manifest_path = copied_run(tmp_path)
    source = run_dir / "component_1_source_adapter/forecast_records.csv.gz"
    source.write_bytes(source.read_bytes() + b"\n")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    new_hash = file_sha256(source)
    manifest["output_files"]["component_1"][source.name] = new_hash
    manifest["handoffs"]["source_to_panel"]["hashes"][source.name] = new_hash
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    completed = run_validator(manifest_path, tmp_path / "result.json")
    assert completed.returncode != 0
    assert "staged Component 1 forecast_records.csv.gz hash mismatch" in completed.stdout


def test_manifest_cannot_promote_model(tmp_path: Path) -> None:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    manifest["model_verdict"] = "GO_FOR_STATISTICAL_EVALUATION"
    path = tmp_path / "promoted.json"
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    completed = run_validator(path, tmp_path / "result.json")
    assert completed.returncode != 0
    assert "promoted Component 3" in completed.stdout


def test_duplicate_transfer_with_refreshed_bindings_rejected(tmp_path: Path) -> None:
    run_dir, manifest_path = copied_run(tmp_path)
    component = run_dir / "component_4_market_evaluator"
    transfer_path = component / "transfer_manifest_canonical.json"
    transfer = json.loads(transfer_path.read_text(encoding="utf-8"))
    transfer["raw_units"][-1] = transfer["raw_units"][-2]
    transfer_path.write_text(
        json.dumps(transfer, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    transfer_hash = file_sha256(transfer_path)
    acceptance_path = component / "validator_acceptance_lock.json"
    acceptance = json.loads(acceptance_path.read_text(encoding="utf-8"))
    acceptance["artifact_hashes"]["transfer_manifest_sha256"] = transfer_hash
    acceptance["bound_hashes"]["transfer_manifest_sha256"] = transfer_hash
    acceptance_path.write_text(
        json.dumps(acceptance, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["output_files"]["component_4"][transfer_path.name] = transfer_hash
    manifest["output_files"]["component_4"][acceptance_path.name] = file_sha256(
        acceptance_path
    )
    manifest["handoffs"]["market_to_integration"][
        "transfer_manifest_sha256"
    ] = transfer_hash
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    completed = run_validator(manifest_path, tmp_path / "result.json")
    assert completed.returncode != 0
    assert "duplicate raw units" in completed.stdout


def test_runner_refuses_nonempty_run_directory(tmp_path: Path) -> None:
    run_dir = tmp_path / "not_empty"
    run_dir.mkdir()
    (run_dir / "sentinel.txt").write_text("preserve", encoding="utf-8")
    completed = subprocess.run(
        [
            sys.executable, str(RUNNER), "--config", str(CONFIG),
            "--run-dir", str(run_dir), "--output-dir", str(tmp_path / "reports"),
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    assert completed.returncode != 0
    assert "refusing to overwrite" in completed.stderr
    assert (run_dir / "sentinel.txt").read_text(encoding="utf-8") == "preserve"
