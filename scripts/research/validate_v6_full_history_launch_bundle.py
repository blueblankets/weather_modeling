"""Independent ZIP validator for the V6 full-history launch bundle."""

import argparse
import hashlib
import json
import sys
import zipfile
from pathlib import Path


PACKAGE_LOCK_PATH = "configs/intraday_probability_forecast_adapter_v6_full_history_package_lock.json"
# Filled from a reviewed, committed package lock.  This validator is the code
# trust root and intentionally does not trust a bundle-authored manifest.
REVIEWED_PACKAGE_LOCK_SHA256 = "3a26312cfec34cd055b4c4c53ead3b85a55fcbbd2978a3befd914c12480a174e"


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def read_json_bytes(data):
    return json.loads(data.decode("utf-8"))


def validate_zip(path):
    errors = []
    launch_manifest_sha256 = None
    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = sorted(name for name in zf.namelist() if not name.endswith("/"))
            if "bundle_manifest.json" not in names:
                return {"status": "FAIL", "errors": ["missing bundle_manifest.json"]}
            if "launch_manifest.json" not in names:
                return {"status": "FAIL", "errors": ["missing launch_manifest.json"]}
            bundle = read_json_bytes(zf.read("bundle_manifest.json"))
            launch_bytes = zf.read("launch_manifest.json")
            launch_manifest_sha256 = sha_bytes(launch_bytes)
            if bundle.get("launch_manifest_sha256") != launch_manifest_sha256:
                errors.append("launch manifest SHA mismatch")
            files = bundle.get("files") or {}
            if bundle.get("reviewed_package_lock_sha256") != REVIEWED_PACKAGE_LOCK_SHA256:
                errors.append("bundle reviewed package lock hash mismatch")
            if PACKAGE_LOCK_PATH not in files:
                errors.append("bundle missing reviewed package lock")
                return {"status": "FAIL", "errors": errors}
            lock_bytes = zf.read(PACKAGE_LOCK_PATH)
            if sha_bytes(lock_bytes) != REVIEWED_PACKAGE_LOCK_SHA256:
                errors.append("reviewed package lock content hash mismatch")
            lock = read_json_bytes(lock_bytes)
            locked_files = lock.get("files") or {}
            protected_names = sorted(
                name for name in files
                if name not in (PACKAGE_LOCK_PATH, "scripts/research/validate_v6_full_history_launch_bundle.py")
            )
            if sorted(locked_files) != protected_names:
                errors.append("reviewed package lock path set mismatch")
            expected_names = sorted(list(files) + ["bundle_manifest.json", "launch_manifest.json"])
            if names != expected_names:
                errors.append(f"ZIP file set mismatch: expected {len(expected_names)} got {len(names)}")
            if bundle.get("contains_raw_payloads") is not False:
                errors.append("bundle claims or contains raw payloads")
            for rel, rec in files.items():
                if rel.endswith(".json.gz") or "/runs/" in rel or rel.startswith("data/") or "\\runs\\" in rel:
                    errors.append(f"raw/data payload path in bundle: {rel}")
                    continue
                try:
                    payload = zf.read(rel)
                except KeyError:
                    errors.append(f"missing packaged file: {rel}")
                    continue
                if sha_bytes(payload) != rec.get("sha256"):
                    errors.append(f"packaged file SHA mismatch: {rel}")
                if len(payload) != int(rec.get("size_bytes", -1)):
                    errors.append(f"packaged file size mismatch: {rel}")
                if rel not in (PACKAGE_LOCK_PATH, "scripts/research/validate_v6_full_history_launch_bundle.py"):
                    locked = locked_files.get(rel) or {}
                    if locked.get("sha256") != sha_bytes(payload) or int(locked.get("size_bytes", -1)) != len(payload):
                        errors.append(f"reviewed package lock mismatch: {rel}")
            for name in names:
                info = zf.getinfo(name)
                if info.date_time != (1980, 1, 1, 0, 0, 0):
                    errors.append(f"nondeterministic ZIP timestamp: {name}")
    except Exception as exc:
        return {"status": "FAIL", "errors": [str(exc)]}
    return {
        "status": "PASS" if not errors else "FAIL",
        "errors": errors,
        "launch_manifest_sha256": launch_manifest_sha256,
    }


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", required=True)
    args = parser.parse_args(argv)
    result = validate_zip(Path(args.bundle))
    print(json.dumps(result, sort_keys=True))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
