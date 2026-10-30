#!/usr/bin/env python3
"""Read-only integrity audit for a bounded NWS rawinsonde receipt capture."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

from capture_nws_rawinsonde_receipts_v1 import read_jsonl


SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
REPORT_TYPES = {"TTAA", "TTBB", "TTCC", "TTDD", "PPAA", "PPBB"}
HEADER_KEYS = {"report_type", "time_group_yyggi", "wmo", "icao", "site_name"}
FORBIDDEN_DATA_KEYS = {
    "temperature", "dewpoint", "dew_point", "pressure", "geopotential_height",
    "levels", "raw_text", "raw_message", "profile_values", "sounding_values",
}


def parse_timestamp(value: Any) -> dt.datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone(dt.timezone.utc) if parsed.tzinfo else None


def find_forbidden_keys(value: Any, prefix: str = "") -> list[str]:
    found: list[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            path = f"{prefix}.{key}" if prefix else str(key)
            if str(key).lower() in FORBIDDEN_DATA_KEYS:
                found.append(path)
            found.extend(find_forbidden_keys(child, path))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            found.extend(find_forbidden_keys(child, f"{prefix}[{index}]"))
    return found


def file_sha256(path: Path) -> str | None:
    if not path.exists():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def audit_capture(output_dir: Path) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    manifest_path = output_dir / "run.json"
    if not manifest_path.exists():
        return {"status": "fail", "errors": ["run.json is missing"], "warnings": []}
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {"status": "fail", "errors": [f"run.json is unreadable: {exc}"], "warnings": []}

    ledger_names = ("poll_receipts.jsonl", "snapshot_receipts.jsonl", "session_receipts.jsonl")
    ledgers: dict[str, list[dict[str, Any]]] = {}
    ledger_hashes: dict[str, str | None] = {}
    corrupt_lines: dict[str, list[dict[str, Any]]] = {}
    for name in ledger_names:
        rows, issues = read_jsonl(output_dir / name)
        ledgers[name] = rows
        ledger_hashes[name] = file_sha256(output_dir / name)
        if issues:
            corrupt_lines[name] = issues
            errors.append(f"{name} has {len(issues)} malformed JSONL line(s)")

    snapshot_rows = ledgers["snapshot_receipts.jsonl"]
    accepted: set[str] = set()
    terminal: set[str] = set()
    seen_names: set[str] = set()
    snapshot_status_counts: dict[str, int] = {}
    for index, row in enumerate(snapshot_rows, start=1):
        name = row.get("snapshot_name")
        status = row.get("status", "accepted")  # v1 receipts had no explicit status field
        snapshot_status_counts[status] = snapshot_status_counts.get(status, 0) + 1
        if not isinstance(name, str) or not name:
            errors.append(f"snapshot receipt {index} has no snapshot_name")
            continue
        if name in seen_names:
            errors.append(f"snapshot {name} has more than one ledger receipt")
        seen_names.add(name)
        if status not in {"accepted", "missing", "terminal_failure"}:
            errors.append(f"snapshot {name} has invalid terminal status {status!r}")
        elif status == "accepted":
            accepted.add(name)
            required = ("url", "body_bytes", "sha256", "get_started_utc", "body_received_utc", "index_time_utc")
            missing_fields = [key for key in required if key not in row]
            if missing_fields:
                errors.append(f"accepted snapshot {name} lacks {', '.join(missing_fields)}")
            if not isinstance(row.get("body_bytes"), int) or row.get("body_bytes", 0) <= 0:
                errors.append(f"accepted snapshot {name} has invalid body_bytes")
            if not isinstance(row.get("sha256"), str) or not SHA256_RE.fullmatch(row["sha256"]):
                errors.append(f"accepted snapshot {name} has invalid SHA-256")
            started = parse_timestamp(row.get("get_started_utc"))
            received = parse_timestamp(row.get("body_received_utc"))
            if started is None or received is None or received < started:
                errors.append(f"accepted snapshot {name} has invalid local retrieval times")
            if parse_timestamp(row.get("index_time_utc")) is None:
                errors.append(f"accepted snapshot {name} has invalid index_time_utc")
            headers = row.get("matching_report_headers")
            if not isinstance(headers, list):
                errors.append(f"accepted snapshot {name} has no header list")
            else:
                for header_index, header in enumerate(headers, start=1):
                    if not isinstance(header, dict) or set(header) != HEADER_KEYS:
                        errors.append(f"snapshot {name} header {header_index} violates the metadata-only schema")
                        continue
                    if header.get("report_type") not in REPORT_TYPES or not re.fullmatch(r"\d{5}", str(header.get("wmo", ""))):
                        errors.append(f"snapshot {name} header {header_index} has invalid report identity")
                    if not re.fullmatch(r"\d{5}", str(header.get("time_group_yyggi", ""))):
                        errors.append(f"snapshot {name} header {header_index} has invalid time group")
        else:
            terminal.add(name)
        for path in find_forbidden_keys(row):
            errors.append(f"snapshot {name} contains disallowed profile field {path}")

    state_path = output_dir / "state.json"
    state_seen: set[str] = set()
    state_terminal: set[str] = set()
    if state_path.exists():
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
            state_seen = {name for name in state.get("seen_snapshot_names", []) if isinstance(name, str)}
            state_terminal = {name for name in state.get("terminal_snapshot_names", []) if isinstance(name, str)}
        except (OSError, json.JSONDecodeError, AttributeError) as exc:
            errors.append(f"state.json is unreadable: {exc}")
    else:
        warnings.append("state.json is missing; resume can reconstruct accepted names from the snapshot ledger")
    if accepted - state_seen:
        warnings.append(f"state.json trails {len(accepted - state_seen)} accepted ledger name(s); replay is recoverable")
    if state_seen - accepted:
        errors.append(f"state.json has {len(state_seen - accepted)} accepted name(s) absent from the ledger")
    if terminal - state_terminal:
        warnings.append(f"state.json trails {len(terminal - state_terminal)} terminal ledger name(s)")
    if state_terminal - terminal:
        errors.append(f"state.json has {len(state_terminal - terminal)} terminal name(s) absent from the ledger")

    if manifest.get("profile_values_persisted") is not False:
        errors.append("run.json does not affirm profile_values_persisted=false")
    for name, rows in ledgers.items():
        for index, row in enumerate(rows, start=1):
            for path in find_forbidden_keys(row):
                errors.append(f"{name} record {index} contains disallowed profile field {path}")

    poll_rows = ledgers["poll_receipts.jsonl"]
    retryable_poll_failures = sum(
        row.get("status") == "retryable_failure" or (row.get("status") is None and row.get("error") is not None)
        for row in poll_rows
    )
    missing_count = snapshot_status_counts.get("missing", 0)
    terminal_failure_count = snapshot_status_counts.get("terminal_failure", 0)
    complete_path = output_dir / "complete.json"
    complete = None
    if complete_path.exists():
        try:
            complete = json.loads(complete_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"complete.json is unreadable: {exc}")
    else:
        warnings.append("complete.json is absent; capture may still be running or may have been interrupted")
    if complete and complete.get("profile_values_persisted") is not False:
        errors.append("complete.json does not affirm profile_values_persisted=false")

    status = "fail" if errors else ("warn" if warnings else "pass")
    return {
        "schema_version": 1,
        "status": status,
        "output_dir": str(output_dir.resolve()),
        "capture_id": manifest.get("capture_id", manifest.get("run_id")),
        "complete_status": complete.get("status") if complete else None,
        "snapshot_status_counts": snapshot_status_counts,
        "unique_snapshot_count": len(seen_names),
        "accepted_snapshot_count": len(accepted),
        "missing_snapshot_count": missing_count,
        "terminal_failure_count": terminal_failure_count,
        "poll_count": len(poll_rows),
        "retryable_poll_failure_count": retryable_poll_failures,
        "ledger_sha256": ledger_hashes,
        "corrupt_lines": corrupt_lines,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture-dir", required=True)
    parser.add_argument("--output", help="optional path for the deterministic JSON audit report")
    args = parser.parse_args()
    result = audit_capture(Path(args.capture_dir))
    encoded = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.output:
        target = Path(args.output)
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(target.suffix + ".tmp")
        temporary.write_text(encoded, encoding="utf-8")
        temporary.replace(target)
    print(encoded, end="")
    return 0 if result["status"] != "fail" else 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"capture audit failed: {exc}", file=sys.stderr)
        raise
