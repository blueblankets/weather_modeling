#!/usr/bin/env python3
"""Build a deterministic metadata-only manifest for a stopped NWS receipt capture."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

from audit_nws_rawinsonde_receipt_capture_v1 import audit_capture
from capture_nws_rawinsonde_receipts_v1 import exclusive_run_lock, read_jsonl


TERMINAL_STATUSES = {"completed", "completed_with_retryable_failures", "interrupted"}


class ManifestError(ValueError):
    """Raised when a capture is not ready for a final source manifest."""


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ManifestError(f"{path.name} must contain a JSON object")
    return value


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def receipt_key(row: dict[str, Any]) -> tuple[str, str, str]:
    return (
        str(row.get("snapshot_name", "")),
        str(row.get("body_received_utc", "")),
        str(row.get("status", "")),
    )


def timestamp(value: Any) -> dt.datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone(dt.timezone.utc) if parsed.tzinfo else None


def _build_manifest_locked(capture_dir: Path) -> dict[str, Any]:
    capture_dir = capture_dir.resolve()
    audit = audit_capture(capture_dir)
    if audit.get("status") != "pass":
        raise ManifestError(
            f"capture audit must pass before manifest creation; got {audit.get('status')}: "
            f"{audit.get('errors', [])} {audit.get('warnings', [])}"
        )

    run = read_json(capture_dir / "run.json")
    complete = read_json(capture_dir / "complete.json")
    status = complete.get("status")
    if status not in TERMINAL_STATUSES:
        raise ManifestError(f"complete.json has nonterminal status {status!r}")
    planned_end = timestamp(run.get("planned_end_utc"))
    stopped = timestamp(complete.get("stopped_utc"))
    if planned_end is None or stopped is None:
        raise ManifestError("run or completion timestamps are invalid")

    snapshots, snapshot_issues = read_jsonl(capture_dir / "snapshot_receipts.jsonl")
    polls, poll_issues = read_jsonl(capture_dir / "poll_receipts.jsonl")
    sessions, session_issues = read_jsonl(capture_dir / "session_receipts.jsonl")
    if snapshot_issues or poll_issues or session_issues:
        raise ManifestError("a receipt ledger became malformed after the integrity audit")

    script_dir = Path(__file__).resolve().parent
    collector_path = script_dir / "capture_nws_rawinsonde_receipts_v1.py"
    auditor_path = script_dir / "audit_nws_rawinsonde_receipt_capture_v1.py"

    def session_key(row: dict[str, Any]) -> tuple[str, str, str]:
        return (
            str(row.get("session_id", "")),
            str(row.get("event", "")),
            str(row.get("started_utc", row.get("stopped_utc", ""))),
        )

    def poll_key(row: dict[str, Any]) -> tuple[str, int, str]:
        poll_number = row.get("poll_number", 0)
        return (
            str(row.get("poll_started_utc", "")),
            poll_number if isinstance(poll_number, int) else -1,
            str(row.get("session_id", "")),
        )

    return {
        "schema_version": 1,
        "manifest_type": "metadata_only_nws_rawinsonde_receipt_capture",
        "capture_id": audit.get("capture_id"),
        "profile_values_persisted": False,
        "completion": {
            "status": status,
            "planned_window_met": stopped >= planned_end,
            "planned_end_utc": run["planned_end_utc"],
            "stopped_utc": complete["stopped_utc"],
        },
        "run": run,
        "coverage": {
            "snapshot_status_counts": audit["snapshot_status_counts"],
            "unique_snapshot_count": audit["unique_snapshot_count"],
            "accepted_snapshot_count": audit["accepted_snapshot_count"],
            "missing_snapshot_count": audit["missing_snapshot_count"],
            "terminal_failure_count": audit["terminal_failure_count"],
            "poll_count": audit["poll_count"],
            "retryable_poll_failure_count": audit["retryable_poll_failure_count"],
        },
        "tool_sha256": {
            "collector": file_sha256(collector_path),
            "integrity_auditor": file_sha256(auditor_path),
            "manifest_builder": file_sha256(Path(__file__).resolve()),
        },
        "capture_artifact_sha256": {
            name: file_sha256(capture_dir / name)
            for name in ("run.json", "state.json", "complete.json")
        },
        "integrity_audit_status": audit["status"],
        "ledger_sha256": audit["ledger_sha256"],
        "snapshots": sorted(snapshots, key=receipt_key),
        "polls": sorted(polls, key=poll_key),
        "sessions": sorted(sessions, key=session_key),
        "completion_receipt": complete,
    }


def build_manifest(capture_dir: Path) -> dict[str, Any]:
    capture_dir = capture_dir.resolve()
    with exclusive_run_lock(capture_dir / ".collector.lock"):
        return _build_manifest_locked(capture_dir)


def write_manifest(capture_dir: Path, output: Path) -> dict[str, Any]:
    capture_dir = capture_dir.resolve()
    with exclusive_run_lock(capture_dir / ".collector.lock"):
        manifest = _build_manifest_locked(capture_dir)
        encoded = json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        output.parent.mkdir(parents=True, exist_ok=True)
        temporary_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                newline="\n",
                dir=output.parent,
                prefix=f"{output.name}.",
                suffix=".tmp",
                delete=False,
            ) as temporary:
                temporary_path = Path(temporary.name)
                temporary.write(encoded)
                temporary.flush()
                os.fsync(temporary.fileno())
            verified = json.loads(temporary_path.read_text(encoding="utf-8"))
            if verified != manifest:
                raise ManifestError("temporary manifest failed read-back verification")
            temporary_path.replace(output)
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture-dir", required=True)
    parser.add_argument("--output", required=True, help="final deterministic JSON manifest path")
    args = parser.parse_args()
    manifest = write_manifest(Path(args.capture_dir), Path(args.output))
    print(json.dumps({"status": "written", "capture_id": manifest["capture_id"], "output": args.output}, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"manifest build failed: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
