"""Independently audit the bytes and ledger of a GOES-18 CSM capture snapshot.

This audit checks captured-object integrity only. It does not parse NetCDF
variables, infer first public availability, construct features, or score models.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import tempfile
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CAPTURE_ROOT = ROOT / "data/raw/goes18_acm_csm_prospective_capture_v1"
EXPECTED_EXPERIMENT_ID = "goes18-acm-csm-prospective-receipt-v1"
EXPECTED_BUCKET_URL = "https://noaa-goes18.s3.amazonaws.com"
GOES18_ACM_KEY = re.compile(
    r"^ABI-L2-ACMC/\d{4}/\d{3}/\d{2}/OR_ABI-L2-ACMC-M6_G18_s\d{14}_e\d{14}_c\d{14}\.nc$"
)


class AuditError(RuntimeError):
    """Raised when the captured snapshot is inconsistent or changes mid-audit."""


def _sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.utcoffset() is None:
        raise AuditError(f"timestamp lacks timezone: {value}")
    return parsed


def _read_snapshot(manifest_path: Path, ledger_path: Path) -> tuple[bytes, bytes]:
    try:
        return manifest_path.read_bytes(), ledger_path.read_bytes()
    except OSError as exc:
        raise AuditError(f"unable to read capture state: {exc}") from exc


def audit_capture(capture_root: Path) -> dict[str, Any]:
    """Verify a stable capture snapshot and return a deterministic audit record."""
    capture_root = capture_root.resolve()
    manifest_path = capture_root / "capture_manifest.json"
    ledger_path = capture_root / "capture_ledger.jsonl"
    manifest_bytes, ledger_bytes = _read_snapshot(manifest_path, ledger_path)

    try:
        manifest = json.loads(manifest_bytes)
        ledger = [json.loads(line) for line in ledger_bytes.splitlines() if line.strip()]
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise AuditError(f"capture manifest or ledger is not valid JSON: {exc}") from exc
    if not isinstance(manifest, dict):
        raise AuditError("capture manifest root is not an object")
    if manifest.get("experiment_id") != EXPECTED_EXPERIMENT_ID:
        raise AuditError("capture manifest experiment identity mismatch")
    source = manifest.get("source")
    if not isinstance(source, dict) or source.get("bucket_url") != EXPECTED_BUCKET_URL:
        raise AuditError("capture manifest source bucket identity mismatch")
    if source.get("product_prefix") != "ABI-L2-ACMC":
        raise AuditError("capture manifest product prefix identity mismatch")

    accepted_events = [row for row in ledger if row.get("event_type") == "accepted"]
    if any(row.get("status") != "accepted" for row in accepted_events):
        raise AuditError("accepted event has a non-accepted status")
    accepted = accepted_events
    accepted_keys = [row.get("source_key") for row in accepted]
    if any(not isinstance(key, str) or not key for key in accepted_keys):
        raise AuditError("accepted ledger record has no source key")
    if any(not GOES18_ACM_KEY.fullmatch(key) for key in accepted_keys):
        raise AuditError("accepted source key is not a GOES-18 CONUS ACM object")
    if any(row.get("experiment_id") != EXPECTED_EXPERIMENT_ID for row in accepted):
        raise AuditError("accepted event experiment identity mismatch")

    latest_state: dict[str, str] = {}
    for row in ledger:
        key = row.get("source_key")
        status = row.get("status")
        if isinstance(key, str) and isinstance(status, str) and row.get("event_type") in {
            "attempt", "accepted", "missing", "retryable", "terminal"
        }:
            latest_state[key] = status

    duplicate_keys = sorted(key for key, count in Counter(accepted_keys).items() if count > 1)
    if duplicate_keys:
        raise AuditError(f"duplicate accepted source keys: {duplicate_keys[:3]}")

    object_root = capture_root / "objects"
    materialized = sorted(path for path in object_root.rglob("*") if path.is_file())
    checks: list[dict[str, Any]] = []
    total_bytes = 0
    for row in accepted:
        relative = Path(row["stored_relative_path"])
        expected_relative = Path("objects") / Path(*str(row["source_key"]).split("/"))
        if relative != expected_relative:
            raise AuditError(f"accepted object path does not match its source key: {relative}")
        path = (capture_root / relative).resolve()
        try:
            path.relative_to(capture_root)
        except ValueError as exc:
            raise AuditError(f"accepted path escapes capture root: {relative}") from exc
        if not path.is_file():
            raise AuditError(f"accepted object is missing: {row['source_key']}")
        size = path.stat().st_size
        digest = _sha256_file(path)
        size_match = size == int(row["size_bytes"])
        hash_match = digest == row["sha256"]
        if not size_match or not hash_match:
            raise AuditError(
                f"accepted object integrity mismatch: {row['source_key']} "
                f"(size_match={size_match}, hash_match={hash_match})"
            )
        total_bytes += size
        checks.append(
            {
                "source_key": row["source_key"],
                "size_bytes": size,
                "sha256": digest,
                "scan_start_utc": row["scan_start_utc"],
                "scan_end_utc": row["scan_end_utc"],
                "retrieved_at_utc": row["retrieved_at_utc"],
            }
        )

    if len(materialized) != len(accepted):
        raise AuditError(
            f"materialized object count {len(materialized)} != accepted count {len(accepted)}"
        )
    if len(accepted) != int(manifest["accepted_objects"]):
        raise AuditError("accepted ledger count does not match manifest")
    if total_bytes != int(manifest["accepted_bytes"]):
        raise AuditError("accepted ledger bytes do not match manifest")
    if total_bytes > int(manifest["max_bytes"]):
        raise AuditError("accepted bytes exceed configured capture cap")

    unresolved = {
        key: status
        for key, status in latest_state.items()
        if status in {"missing", "retryable", "terminal"}
    }
    if unresolved:
        raise AuditError(f"capture has unresolved objects: {unresolved}")

    scans = sorted(
        {
            _parse_utc(row["scan_start_utc"]): row
            for row in accepted
        }.items()
    )
    gaps = [int((right[0] - left[0]).total_seconds()) for left, right in zip(scans, scans[1:])]
    capture_start = _parse_utc(manifest["capture_start_utc"])
    live_rows = [
        row for row in accepted if _parse_utc(row["scan_start_utc"]) >= capture_start
    ]
    receipt_lags = [
        {
            "source_key": row["source_key"],
            "seconds_after_scan_end": round(
                (_parse_utc(row["retrieved_at_utc"]) - _parse_utc(row["scan_end_utc"])).total_seconds(),
                3,
            ),
        }
        for row in live_rows
    ]

    # Reject a mixed snapshot if the collector appended or rewrote its state
    # while objects were being verified.
    if _read_snapshot(manifest_path, ledger_path) != (manifest_bytes, ledger_bytes):
        raise AuditError("capture state changed during audit; rerun after the next poll")
    current_materialized = sorted(path for path in object_root.rglob("*") if path.is_file())
    if current_materialized != materialized:
        raise AuditError("object directory changed during audit; rerun after the next poll")

    return {
        "schema_version": 1,
        "experiment_id": manifest["experiment_id"],
        "audit_as_of_utc": manifest["last_poll_finished_at_utc"],
        "capture_status": manifest["status"],
        "capture_window_utc": [manifest["capture_start_utc"], manifest["capture_end_utc"]],
        "manifest_sha256": _sha256_bytes(manifest_bytes),
        "ledger_sha256": _sha256_bytes(ledger_bytes),
        "summary": {
            "accepted_objects": len(accepted),
            "accepted_bytes": total_bytes,
            "materialized_objects": len(materialized),
            "unique_accepted_keys": len(set(accepted_keys)),
            "all_size_and_sha256_checks_passed": True,
            "unresolved_missing_retryable_or_terminal_objects": 0,
            "scan_start_min_utc": scans[0][0].isoformat().replace("+00:00", "Z") if scans else None,
            "scan_start_max_utc": scans[-1][0].isoformat().replace("+00:00", "Z") if scans else None,
            "scan_interval_seconds_counts": dict(sorted(Counter(gaps).items())),
            "scans_started_during_capture_window": len(live_rows),
            "post_capture_scan_receipt_lags": receipt_lags,
        },
        "objects": checks,
        "interpretation": (
            "Integrity applies only to objects materialized in this snapshot. "
            "Local receipt times prove when this collector possessed an object; "
            "they do not prove first public availability or predictive value."
        ),
    }


def _write_json_atomic(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False, newline="\n"
        ) as output:
            temporary = output.name
            json.dump(value, output, indent=2, sort_keys=True)
            output.write("\n")
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture-root", type=Path, default=DEFAULT_CAPTURE_ROOT)
    parser.add_argument("--output", type=Path, help="atomically write the audit JSON to this path")
    args = parser.parse_args()
    try:
        result = audit_capture(args.capture_root)
    except (AuditError, KeyError, TypeError, ValueError, OSError) as exc:
        parser.error(str(exc))
    if args.output:
        _write_json_atomic(args.output, result)
        print(json.dumps(result["summary"], indent=2, sort_keys=True))
    else:
        print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
