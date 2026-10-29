import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from scripts.research.audit_goes19_acm_capture_integrity_v1 import AuditError, audit_capture


def _synthetic_capture(root: Path) -> None:
    payload = b"small immutable fake object"
    object_rel = Path("objects") / "one.nc"
    object_path = root / object_rel
    object_path.parent.mkdir(parents=True)
    object_path.write_bytes(payload)
    digest = hashlib.sha256(payload).hexdigest()
    row = {
        "event_type": "accepted",
        "status": "accepted",
        "source_key": "ABI-L2-ACMC/test/one.nc",
        "stored_relative_path": object_rel.as_posix(),
        "size_bytes": len(payload),
        "sha256": digest,
        "scan_start_utc": "2026-10-29T04:26:17.200Z",
        "scan_end_utc": "2026-10-29T04:28:54.600Z",
        "retrieved_at_utc": "2026-10-29T04:30:09.103Z",
    }
    manifest = {
        "experiment_id": "goes19-acm-cloud-transition-feasibility-v1",
        "status": "running",
        "capture_start_utc": "2026-10-29T04:24:45.000Z",
        "capture_end_utc": "2026-11-13T08:00:00.000Z",
        "last_poll_finished_at_utc": "2026-10-29T04:30:10.000Z",
        "accepted_objects": 1,
        "accepted_bytes": len(payload),
        "max_bytes": 1000,
    }
    (root / "capture_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (root / "capture_ledger.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")


def _test_root():
    return TemporaryDirectory(
        prefix=".goes19-acm-integrity-test-",
        dir=Path(__file__).resolve().parents[1],
    )


def test_audit_capture_checks_manifest_ledger_and_raw_hashes() -> None:
    with _test_root() as temp_root:
        root = Path(temp_root)
        _synthetic_capture(root)

        result = audit_capture(root)

        assert result["summary"]["accepted_objects"] == 1
        assert result["summary"]["accepted_bytes"] == len(b"small immutable fake object")
        assert result["summary"]["all_size_and_sha256_checks_passed"] is True
        assert result["summary"]["post_capture_scan_receipt_lags"][0]["seconds_after_scan_end"] == 74.503


def test_audit_capture_rejects_corrupted_raw_object() -> None:
    with _test_root() as temp_root:
        root = Path(temp_root)
        _synthetic_capture(root)
        (root / "objects" / "one.nc").write_bytes(b"corrupted")

        with pytest.raises(AuditError, match="integrity mismatch"):
            audit_capture(root)
