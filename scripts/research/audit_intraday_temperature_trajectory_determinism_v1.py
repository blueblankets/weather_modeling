"""Record and compare real-data deterministic identities for trajectory-state V1."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
REPORT_ROOT = ROOT / "reports/research/intraday_temperature_trajectory_state_v1"
MANIFEST = REPORT_ROOT / "source_input_manifest.json"
BASELINE = REPORT_ROOT / "DETERMINISM_BASELINE.json"
VALIDATION = REPORT_ROOT / "DETERMINISM_VALIDATION.json"


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def snapshot() -> dict[str, Any]:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    artifacts: dict[str, Any] = {}
    paths = [MANIFEST, REPORT_ROOT / "coverage.json"]
    paths.extend(
        ROOT / contract["features"]["path"]
        for contract in manifest["stations"].values()
    )
    for path in sorted(paths, key=lambda item: item.as_posix()):
        artifacts[path.relative_to(ROOT).as_posix()] = {
            "bytes": path.stat().st_size,
            "sha256": digest(path),
        }
    return {
        "schema_version": 1,
        "experiment_id": manifest["experiment_id"],
        "artifacts": artifacts,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("record", "compare"))
    args = parser.parse_args()
    current = snapshot()
    if args.mode == "record":
        BASELINE.write_bytes(canonical({**current, "status": "RECORDED_BEFORE_IDENTICAL_REBUILD"}))
        print(f"RECORDED: {len(current['artifacts'])} real-data artifacts")
        return 0
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    expected = baseline["artifacts"]
    actual = current["artifacts"]
    mismatches = {
        path: {"before": expected.get(path), "after": actual.get(path)}
        for path in sorted(set(expected) | set(actual))
        if expected.get(path) != actual.get(path)
    }
    result = {
        "schema_version": 1,
        "validation_id": "intraday_temperature_trajectory_state_v1_real_data_determinism",
        "verdict": "PASS" if not mismatches else "FAIL",
        "artifact_count": len(actual),
        "mismatches": mismatches,
        "validated_artifacts": actual,
        "baseline_sha256": digest(BASELINE),
        "program_sha256": digest(Path(__file__)),
    }
    VALIDATION.write_bytes(canonical(result))
    if mismatches:
        print(f"FAIL: {len(mismatches)} deterministic identity mismatches")
        return 2
    print(f"PASS: {len(actual)} real-data artifact identities reproduced byte-for-byte")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
