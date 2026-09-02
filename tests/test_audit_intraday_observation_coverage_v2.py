from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "research"))

import audit_intraday_observation_coverage_v2 as coverage  # noqa: E402


def write_ledger(root: Path, rows: list[dict]) -> str:
    payload = b"".join(coverage.canonical_json_bytes(row) for row in rows)
    path = root / "terminal_records.jsonl"
    path.write_bytes(payload)
    return hashlib.sha256(payload).hexdigest()


def base_config(ledger_sha: str) -> dict:
    return {
        "audit_id": "test-audit",
        "history_start_month": "2026-01",
        "history_end_month": "2026-01",
        "stations": ["KLAX"],
        "products": ["page2", "five_minute"],
        "accepted_terminal_ledger_sha256": ledger_sha,
        "allowed_terminal_statuses": ["ok", "source_not_listed"],
        "expected_unique_key_count": 2,
        "expected_status_counts": {
            "page2": {"ok": 1},
            "five_minute": {"source_not_listed": 1},
        },
    }


def ok_row(path: str, payload: bytes) -> dict:
    return {
        "product": "page2",
        "station": "KLAX",
        "target_month": "2026-01",
        "status": "ok",
        "missing_reason": "",
        "recorded_at_utc": "2026-07-01T00:00:00Z",
        "stored_object_path": path,
        "stored_object_bytes": len(payload),
        "stored_object_sha256": hashlib.sha256(payload).hexdigest(),
    }


def gap_row() -> dict:
    return {
        "product": "five_minute",
        "station": "KLAX",
        "target_month": "2026-01",
        "status": "source_not_listed",
        "missing_reason": "source_returned_http_404",
        "recorded_at_utc": "2026-07-01T00:00:00Z",
    }


def test_audit_verifies_bytes_and_preserves_explicit_gap(tmp_path: Path) -> None:
    payload = b"immutable observation bytes"
    raw = tmp_path / "raw" / "page2" / "klax" / "2026-01.dat.gz"
    raw.parent.mkdir(parents=True)
    raw.write_bytes(payload)
    rows = [ok_row(raw.relative_to(tmp_path).as_posix(), payload), gap_row()]
    config = base_config(write_ledger(tmp_path, rows))

    report = coverage.audit(config, tmp_path)

    assert report["verdict"] == "PASS"
    assert report["coverage"]["ok_key_count"] == 1
    assert report["coverage"]["gap_key_count"] == 1
    assert report["raw_object_audit"] == {
        "content_hash_verification_performed": True,
        "verified_object_count": 1,
        "verified_stored_bytes": len(payload),
    }


def test_conflicting_duplicate_status_fails_closed(tmp_path: Path) -> None:
    payload = b"observation"
    raw = tmp_path / "raw.dat.gz"
    raw.write_bytes(payload)
    accepted = ok_row(raw.name, payload)
    conflict = dict(accepted, status="source_not_listed", missing_reason="404")
    rows = [accepted, conflict, gap_row()]
    config = base_config(write_ledger(tmp_path, rows))

    with pytest.raises(coverage.AuditError, match="conflicting terminal statuses"):
        coverage.audit(config, tmp_path)


def test_wrong_content_hash_fails_closed(tmp_path: Path) -> None:
    payload = b"original"
    raw = tmp_path / "raw.dat.gz"
    raw.write_bytes(b"modified")
    rows = [ok_row(raw.name, payload), gap_row()]
    config = base_config(write_ledger(tmp_path, rows))

    with pytest.raises(coverage.AuditError, match="size mismatch|SHA-256 mismatch"):
        coverage.audit(config, tmp_path)


def test_stored_path_cannot_escape_observation_root(tmp_path: Path) -> None:
    payload = b"outside"
    outside = tmp_path.parent / "outside.dat.gz"
    outside.write_bytes(payload)
    rows = [ok_row("../outside.dat.gz", payload), gap_row()]
    config = base_config(write_ledger(tmp_path, rows))

    with pytest.raises(coverage.AuditError, match="escapes observation root"):
        coverage.audit(config, tmp_path)
