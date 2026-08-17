"""Independent ZIP validator for the V6 full-history launch bundle."""

import argparse
import hashlib
import json
import sys
import zipfile
from pathlib import Path


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def read_json_bytes(data):
    return json.loads(data.decode("utf-8"))


def validate_zip(path):
    errors = []
    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = sorted(name for name in zf.namelist() if not name.endswith("/"))
            if "bundle_manifest.json" not in names:
                return {"status": "FAIL", "errors": ["missing bundle_manifest.json"]}
            if "launch_manifest.json" not in names:
                return {"status": "FAIL", "errors": ["missing launch_manifest.json"]}
            bundle = read_json_bytes(zf.read("bundle_manifest.json"))
            launch_bytes = zf.read("launch_manifest.json")
            if bundle.get("launch_manifest_sha256") != sha_bytes(launch_bytes):
                errors.append("launch manifest SHA mismatch")
            files = bundle.get("files") or {}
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
            for name in names:
                info = zf.getinfo(name)
                if info.date_time != (1980, 1, 1, 0, 0, 0):
                    errors.append(f"nondeterministic ZIP timestamp: {name}")
    except Exception as exc:
        return {"status": "FAIL", "errors": [str(exc)]}
    return {"status": "PASS" if not errors else "FAIL", "errors": errors}


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", required=True)
    args = parser.parse_args(argv)
    result = validate_zip(Path(args.bundle))
    print(json.dumps(result, sort_keys=True))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
