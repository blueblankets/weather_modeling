import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from scripts.research.audit_goes18_acm_capture_integrity_v1 import AuditError, audit_capture


KEY = "ABI-L2-ACMC/2026/303/03/OR_ABI-L2-ACMC-M6_G18_s20263030306176_e20263030308549_c20263030309280.nc"


def _synthetic_capture(root: Path) -> None:
    payload = b"small immutable fake object"
    object_rel = Path("objects") / Path(*KEY.split("/"))
    object_path = root / object_rel
    object_path.parent.mkdir(parents=True)
    object_path.write_bytes(payload)
    digest = hashlib.sha256(payload).hexdigest()
    row = {
        "event_type": "accepted",
        "status": "accepted",
        "source_key": KEY,
        "experiment_id": "goes18-acm-csm-prospective-receipt-v1",
        "stored_relative_path": object_rel.as_posix(),
        "size_bytes": len(payload),
        "sha256": digest,
        "scan_start_utc": "2026-10-30T03:06:17.600Z",
        "scan_end_utc": "2026-10-30T03:08:54.900Z",
        "retrieved_at_utc": "2026-10-30T03:10:09.403Z",
    }
    manifest = {
        "experiment_id": "goes18-acm-csm-prospective-receipt-v1",
        "status": "running",
        "capture_start_utc": "2026-10-30T03:05:00.000Z",
        "capture_end_utc": "2026-11-13T08:00:00.000Z",
        "last_poll_finished_at_utc": "2026-10-30T03:10:10.000Z",
        "accepted_objects": 1,
        "accepted_bytes": len(payload),
        "max_bytes": 1000,
        "source": {
            "bucket_url": "https://noaa-goes18.s3.amazonaws.com",
            "product_prefix": "ABI-L2-ACMC",
        },
    }
    (root / "capture_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (root / "capture_ledger.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")


def _test_root():
    return TemporaryDirectory(
        prefix=".goes18-acm-integrity-test-",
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
        (root / Path("objects") / Path(*KEY.split("/"))).write_bytes(b"corrupted")

        with pytest.raises(AuditError, match="integrity mismatch"):
            audit_capture(root)


def test_audit_capture_rejects_wrong_satellite_identity() -> None:
    with _test_root() as temp_root:
        root = Path(temp_root)
        _synthetic_capture(root)
        ledger_path = root / "capture_ledger.jsonl"
        row = json.loads(ledger_path.read_text(encoding="utf-8"))
        row["source_key"] = KEY.replace("_G18_", "_G19_")
        ledger_path.write_text(json.dumps(row) + "\n", encoding="utf-8")

        with pytest.raises(AuditError, match="not a GOES-18 CONUS ACM object"):
            audit_capture(root)


def test_audit_capture_rejects_wrong_experiment_identity() -> None:
    with _test_root() as temp_root:
        root = Path(temp_root)
        _synthetic_capture(root)
        manifest_path = root / "capture_manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["experiment_id"] = "goes19-acm-cloud-transition-feasibility-v1"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

        with pytest.raises(AuditError, match="experiment identity mismatch"):
            audit_capture(root)
