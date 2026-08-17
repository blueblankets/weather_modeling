"""Create a deterministic, raw-free bundle for the unlaunched V6 runner."""

import argparse
import hashlib
import json
import shutil
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FILES = [
    "configs/intraday_probability_forecast_adapter_v6.json",
    "configs/intraday_probability_forecast_adapter_v6_full_history_launch.json",
    "configs/intraday_data_foundation_v1_stations.txt",
    "scripts/research/build_intraday_probability_forecast_adapter_v6.py",
    "scripts/research/validate_intraday_probability_forecast_adapter_v6.py",
    "scripts/research/preflight_intraday_probability_forecast_adapter_v6_full_history.py",
    "scripts/research/validate_intraday_probability_forecast_adapter_v6_full_history_launch.py",
    "scripts/research/gcp_v6_full_history_startup.sh",
    "scripts/research/launch_v6_full_history_vm.ps1",
    "scripts/research/run_v6_full_history_months.py",
] + [
    str(path.relative_to(ROOT)).replace("\\", "/")
    for path in sorted((ROOT / "scripts/research/forecast_adapter_v6").glob("*.py"))
]

def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(65536), b""):
            h.update(block)
    return h.hexdigest()

def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--launch-manifest", required=True)
    p.add_argument("--output", required=True)
    args = p.parse_args(argv)
    manifest = Path(args.launch_manifest)
    if json.loads(manifest.read_text(encoding="utf-8")).get("execution_started"):
        raise SystemExit("refusing manifest that records an execution")
    records = {rel: sha(ROOT / rel) for rel in FILES}
    bundle_manifest = {"schema_version": 1, "contains_raw_payloads": False, "launch_config_sha256": records["configs/intraday_probability_forecast_adapter_v6_full_history_launch.json"], "runner_sha256": records["scripts/research/gcp_v6_full_history_startup.sh"], "files": records}
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        for rel in FILES:
            dst = stage / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / rel, dst)
        shutil.copy2(manifest, stage / "launch_manifest.json")
        (stage / "bundle_manifest.json").write_text(json.dumps(bundle_manifest, sort_keys=True, indent=2) + "\n", encoding="ascii")
        with zipfile.ZipFile(args.output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for path in sorted(stage.rglob("*")):
                if path.is_file():
                    info = zipfile.ZipInfo(str(path.relative_to(stage)).replace("\\", "/"), date_time=(1980, 1, 1, 0, 0, 0))
                    info.compress_type = zipfile.ZIP_DEFLATED
                    z.writestr(info, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    print(json.dumps({"bundle_sha256": sha(args.output), "bundle_manifest": bundle_manifest}, sort_keys=True))

if __name__ == "__main__":
    main()
