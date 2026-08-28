"""Create a deterministic, raw-free V6 full-history launch bundle."""

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKAGE_LOCK = "configs/intraday_probability_forecast_adapter_v6_full_history_package_lock.json"
ZIP_VALIDATOR = "scripts/research/validate_v6_full_history_launch_bundle.py"


def package_files():
    files = [
        "configs/intraday_probability_forecast_adapter_v6.json",
        "configs/intraday_probability_forecast_adapter_v6_full_history_launch.json",
        "configs/intraday_probability_forecast_adapter_v6_full_history_evidence_lock.json",
        "configs/intraday_probability_forecast_adapter_v6_source_recovery_overlay_lock.json",
        PACKAGE_LOCK,
        "configs/intraday_data_foundation_v1_stations.txt",
        "reports/research/intraday_probability_forecast_adapter_v6/source_gap_retry_v3/gcs_publication_receipt.json",
        "reports/research/intraday_probability_forecast_adapter_v6/source_gap_retry_v3/recovered_cycles.json",
        "reports/research/intraday_probability_forecast_adapter_v6/source_gap_retry_v3/remaining_non_ok_cycles.json",
        "reports/research/intraday_probability_forecast_adapter_v6/source_gap_retry_v3/terminal_source_gap_evidence.json",
        "scripts/research/build_intraday_probability_forecast_adapter_v6.py",
        "scripts/research/validate_intraday_probability_forecast_adapter_v6.py",
        "scripts/research/capture_v6_full_history_gcs_evidence.py",
        "scripts/research/audit_intraday_probability_terminal_source_gaps_v2.py",
        "scripts/research/preflight_intraday_probability_forecast_adapter_v6_full_history.py",
        "scripts/research/validate_intraday_probability_forecast_adapter_v6_full_history_launch.py",
        "scripts/research/validate_v6_full_history_launch_bundle.py",
        "scripts/research/gcp_v6_full_history_startup.sh",
        "scripts/research/launch_v6_full_history_vm.ps1",
        "scripts/research/run_v6_full_history_months.py",
    ]
    files.extend(
        str(path.relative_to(ROOT)).replace("\\", "/")
        for path in sorted((ROOT / "scripts/research/forecast_adapter_v6").glob("*.py"))
    )
    return sorted(files)


def verify_reviewed_package_lock(files):
    lock_path = ROOT / PACKAGE_LOCK
    lock = read_json(lock_path)
    expected = lock.get("files") or {}
    # The independent ZIP validator is the trust root that verifies this lock,
    # so it cannot be self-hashed inside the lock it interprets.
    protected = [name for name in files if name not in (PACKAGE_LOCK, ZIP_VALIDATOR)]
    if sorted(expected) != protected:
        raise SystemExit("reviewed package lock file set mismatch")
    for rel in protected:
        path = ROOT / rel
        rec = expected[rel]
        if rec.get("sha256") != sha_file(path) or int(rec.get("size_bytes", -1)) != path.stat().st_size:
            raise SystemExit(f"reviewed package lock mismatch: {rel}")
    return sha_file(lock_path)


def sha_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def run_validator(manifest, evidence_dir, bundle_manifest=None):
    cmd = [
        sys.executable,
        str(ROOT / "scripts/research/validate_intraday_probability_forecast_adapter_v6_full_history_launch.py"),
        "--manifest", str(manifest),
        "--evidence-dir", str(evidence_dir),
    ]
    if bundle_manifest:
        cmd.extend(["--bundle-manifest", str(bundle_manifest)])
    proc = subprocess.run(cmd, text=True, capture_output=True, check=False)
    if proc.returncode != 0:
        raise SystemExit(proc.stdout + proc.stderr)
    return json.loads(proc.stdout)


def validate_bundle(path):
    cmd = [sys.executable, str(ROOT / "scripts/research/validate_v6_full_history_launch_bundle.py"), "--bundle", str(path)]
    proc = subprocess.run(cmd, text=True, capture_output=True, check=False)
    if proc.returncode != 0:
        raise SystemExit(proc.stdout + proc.stderr)
    return json.loads(proc.stdout)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--launch-manifest", required=True)
    parser.add_argument("--evidence-dir", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--launchable", action="store_true")
    args = parser.parse_args(argv)
    launch_manifest = Path(args.launch_manifest)
    evidence_dir = Path(args.evidence_dir)
    validation = run_validator(launch_manifest, evidence_dir)
    manifest = read_json(launch_manifest)
    if args.launchable:
        verdicts = manifest.get("verdicts") or {}
        if manifest.get("launch_readiness") != "GO" or verdicts.get("execution_authorization") != "GO":
            raise SystemExit("launchable bundle requires GO data readiness and separate execution authorization")
    names = package_files()
    package_lock_sha256 = verify_reviewed_package_lock(names)
    files = {}
    for rel in names:
        path = ROOT / rel
        if not path.is_file():
            raise SystemExit(f"missing package file: {rel}")
        if rel.startswith("data/") or rel.endswith(".json.gz") or "/runs/" in rel:
            raise SystemExit(f"refusing raw/data payload in bundle: {rel}")
        files[rel] = {"sha256": sha_file(path), "size_bytes": path.stat().st_size}
    bundle_manifest = {
        "schema_version": 2,
        "bundle_id": "v6_full_history_launch_bundle_v1",
        "launchable": bool(args.launchable),
        "contains_raw_payloads": False,
        "launch_manifest_sha256": sha_file(launch_manifest),
        "launch_config_sha256": files["configs/intraday_probability_forecast_adapter_v6_full_history_launch.json"]["sha256"],
        "runner_sha256": files["scripts/research/gcp_v6_full_history_startup.sh"]["sha256"],
        "validator_status": validation["status"],
        "reviewed_package_lock_sha256": package_lock_sha256,
        "files": files,
    }
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        for rel in files:
            dst = stage / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / rel, dst)
        shutil.copy2(launch_manifest, stage / "launch_manifest.json")
        (stage / "bundle_manifest.json").write_text(json.dumps(bundle_manifest, sort_keys=True, indent=2) + "\n", encoding="ascii")
        with zipfile.ZipFile(args.output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
            for path in sorted(stage.rglob("*")):
                if not path.is_file():
                    continue
                rel = str(path.relative_to(stage)).replace("\\", "/")
                info = zipfile.ZipInfo(rel, date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(info, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    zip_validation = validate_bundle(Path(args.output))
    print(json.dumps({
        "bundle_sha256": sha_file(args.output),
        "bundle_manifest": bundle_manifest,
        "zip_validator_status": zip_validation["status"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
