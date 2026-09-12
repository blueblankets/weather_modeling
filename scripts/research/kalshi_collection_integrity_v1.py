"""Shared fail-closed integrity checks for the Kalshi backfill terminal ledger."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from typing import Any


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical_terminal_ledger_bytes(records: list[dict[str, Any]]) -> bytes:
    ordered = sorted(records, key=lambda row: (str(row["event_date"]), str(row["series_ticker"])))
    return b"".join((json.dumps(row, sort_keys=True) + "\n").encode("utf-8") for row in ordered)


def read_terminal_records(collector_dir: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for path in sorted((collector_dir / "terminal").glob("KXHIGH*/*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        key = (str(record.get("series_ticker") or ""), str(record.get("event_date") or ""))
        if not all(key):
            raise ValueError(f"terminal missing series/date identity: {path}")
        if key in seen:
            raise ValueError(f"duplicate terminal key {key}")
        seen.add(key)
        records.append(record)
    return sorted(records, key=lambda row: (str(row["event_date"]), str(row["series_ticker"])))


def expected_terminal_keys(manifest: dict[str, Any]) -> set[tuple[str, str]]:
    series = manifest.get("expected_series")
    if not isinstance(series, list) or not series:
        raise ValueError("collection manifest missing expected_series")
    start_raw = manifest.get("start_date")
    end_raw = manifest.get("end_date")
    if not start_raw or not end_raw:
        raise ValueError("collection manifest missing date bounds")
    start = date.fromisoformat(str(start_raw))
    end = date.fromisoformat(str(end_raw))
    if end < start:
        raise ValueError("collection manifest end_date precedes start_date")
    out: set[tuple[str, str]] = set()
    current = start
    while current <= end:
        day = current.isoformat()
        out.update((str(item), day) for item in series)
        current += timedelta(days=1)
    return out


def verify_collection_terminal_ledger(collector_dir: Path) -> dict[str, Any]:
    collector_dir = collector_dir.resolve()
    manifest_path = collector_dir / "COLLECTION_MANIFEST.json"
    if not manifest_path.exists():
        raise FileNotFoundError(manifest_path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("missing_or_unexamined"):
        raise ValueError("collection manifest is incomplete: missing_or_unexamined is nonempty")

    records = read_terminal_records(collector_dir)
    actual_keys = {(str(row["series_ticker"]), str(row["event_date"])) for row in records}
    expected_keys = expected_terminal_keys(manifest)
    missing = sorted(expected_keys - actual_keys)
    extras = sorted(actual_keys - expected_keys)
    if missing or extras:
        raise ValueError(
            f"terminal key-set mismatch: missing={missing[:10]} extras={extras[:10]} "
            f"missing_count={len(missing)} extra_count={len(extras)}"
        )

    expected_count = int(manifest.get("expected_target_count", -1))
    if expected_count != len(expected_keys):
        raise ValueError(
            f"manifest expected_target_count {expected_count} != implied key count {len(expected_keys)}"
        )
    if int(manifest.get("terminal_rows", -1)) != len(records):
        raise ValueError(
            f"manifest terminal_rows {manifest.get('terminal_rows')} != terminal files {len(records)}"
        )

    statuses = dict(sorted(Counter(str(row.get("terminal_status") or "") for row in records).items()))
    manifest_statuses = {
        str(key): int(value)
        for key, value in dict(manifest.get("terminal_status_counts") or {}).items()
    }
    if statuses != manifest_statuses:
        raise ValueError(f"terminal status counts mismatch: manifest={manifest_statuses} actual={statuses}")

    canonical_bytes = canonical_terminal_ledger_bytes(records)
    canonical_sha = hashlib.sha256(canonical_bytes).hexdigest()
    expected_sha = str(manifest.get("terminal_ledger_sha256") or "")
    if not expected_sha or canonical_sha != expected_sha:
        raise ValueError(
            f"terminal ledger SHA-256 mismatch: manifest={expected_sha or '<missing>'} actual={canonical_sha}"
        )

    ledger_path = collector_dir / "terminal_ledger.jsonl"
    if not ledger_path.exists():
        raise FileNotFoundError(ledger_path)
    file_sha = sha256_file(ledger_path)
    if file_sha != expected_sha:
        raise ValueError(f"terminal_ledger.jsonl SHA-256 mismatch: manifest={expected_sha} file={file_sha}")
    if ledger_path.read_bytes() != canonical_bytes:
        raise ValueError("terminal_ledger.jsonl bytes do not equal canonical reconstruction from terminal files")

    return {
        "verified": True,
        "manifest_path": str(manifest_path),
        "manifest_sha256": sha256_file(manifest_path),
        "terminal_ledger_path": str(ledger_path),
        "terminal_ledger_sha256": canonical_sha,
        "terminal_rows": len(records),
        "terminal_status_counts": statuses,
        "start_date": str(manifest["start_date"]),
        "end_date": str(manifest["end_date"]),
        "expected_target_count": expected_count,
        "records": records,
        "manifest": manifest,
    }
