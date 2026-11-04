from __future__ import annotations

import gzip
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "research"))

import audit_mrms_receipt_integrity_smoke_v1 as audit  # noqa: E402


def _fixture(tmp_path: Path) -> tuple[Path, Path]:
    root = tmp_path / "capture"
    (root / "objects").mkdir(parents=True)
    (root / "listings").mkdir()
    body = b"GRIB" + bytes(range(16)) + b"7777"
    raw = gzip.compress(body, mtime=0)
    key = "CONUS/MergedReflectivityQC_02.00/20261030/MRMS_MergedReflectivityQC_02.00_20261030-150000.grib2.gz"
    object_path = root / "objects" / key.split("/")[-1]
    object_path.write_bytes(raw)
    metadata = {
        "discipline": 209,
        "parameterCategory": 9,
        "parameterNumber": 0,
        "typeOfFirstFixedSurface": 102,
        "scaledValueOfFirstFixedSurface": 2000,
        "typeOfLevel": "heightAboveSea",
        "level": 2000,
        "gridType": "regular_ll",
        "Ni": 7000,
        "Nj": 3500,
    }
    stations = [
        {"station": code, "value_dbz": 20.0 if code == "KAUS" else None, "sentinel": None if code == "KAUS" else "missing"}
        for code in sorted(audit.TARGET_STATIONS)
    ]
    record = {
        "key": key,
        "status": "accepted",
        "size_bytes": len(raw),
        "accepted_object_bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest().upper(),
        "grib_uncompressed_bytes": len(body),
        "decoded_metadata": metadata,
        "station_nearest_points": stations,
        "product_time": "2026-10-30T15:00:00.000Z",
        "first_local_listing_at": "2026-10-30T15:00:01.000Z",
        "get_completed_at": "2026-10-30T15:00:02.000Z",
        "parse_started_at": "2026-10-30T15:00:03.000Z",
        "parse_completed_at": "2026-10-30T15:00:04.000Z",
        "local_path": f"objects/{object_path.name}",
    }
    listing_body = b"<ListBucketResult/>"
    listing_path = root / "listings" / "listing.xml.gz"
    listing_path.write_bytes(gzip.compress(listing_body, mtime=0))
    listing_hash = hashlib.sha256(listing_body).hexdigest().upper()
    listing_evidence = {
        "path": "listings/listing.xml.gz",
        "bytes": len(listing_body),
        "sha256": listing_hash,
        "compressed_bytes": listing_path.stat().st_size,
    }
    manifest = {
        "experiment_id": audit.EXPERIMENT_ID,
        "contract": {"experiment_id": audit.EXPERIMENT_ID, "product_prefix": audit.PRODUCT_PREFIX, "byte_cap": 500000000},
        "status": "complete",
        "started_at": "2026-10-30T15:00:00.000Z",
        "ended_at": "2026-10-30T15:00:05.000Z",
        "deadline_at": "2026-10-31T15:00:00.000Z",
        "objects": {key: record},
        "polls": [
            {
                "pages": [
                    {
                        "response_bytes": len(listing_body),
                        "response_sha256": listing_hash,
                        "evidence": listing_evidence,
                    }
                ]
            }
        ],
        "accepted_object_bytes": len(raw),
        "transfer_bytes": len(raw),
        "listings_payload_bytes": len(listing_body),
        "errors": [],
    }
    manifest_path = root / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    return root, object_path


def test_terminal_audit_checks_accepted_payload_and_compressed_listing(tmp_path: Path) -> None:
    root, _ = _fixture(tmp_path)

    result = audit.audit_run(root)

    assert result["integrity_status"] == "pass"
    assert result["audit_status"] == "pass"
    assert result["coverage"]["accepted_object_count"] == 1
    assert result["integrity_checks"]["listing_evidence_pages_verified"] == 1
    assert result["coverage"]["station_nearest_point_valid_counts"]["KAUS"] == 1


def test_unaccepted_complete_payload_is_reported_as_gap_not_accepted(tmp_path: Path) -> None:
    root, _ = _fixture(tmp_path)
    manifest_path = root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    key = "CONUS/MergedReflectivityQC_02.00/20261030/MRMS_MergedReflectivityQC_02.00_20261030-150200.grib2.gz"
    payload = gzip.compress(b"GRIB" + b"x" * 16 + b"7777", mtime=0)
    local = root / "objects" / key.split("/")[-1]
    local.write_bytes(payload)
    first = next(iter(manifest["objects"].values()))
    retry = dict(first)
    retry.update({"key": key, "status": "retryable_error", "local_path": f"objects/{local.name}", "size_bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest().upper(), "accepted_object_bytes": len(payload)})
    manifest["objects"][key] = retry
    manifest["accepted_object_bytes"] = first["accepted_object_bytes"]
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    result = audit.audit_run(root)

    assert result["integrity_status"] == "pass"
    assert result["coverage"]["accepted_object_count"] == 1
    assert result["coverage"]["unresolved_object_count"] == 1
    assert result["integrity_checks"]["all_local_payloads_verified"] == 2


def test_missing_listing_body_is_reported_as_partial_evidence(tmp_path: Path) -> None:
    root, _ = _fixture(tmp_path)
    manifest_path = root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["polls"][0]["pages"].append(
        {
            "listing_date": "20261029",
            "status": 200,
            "response_bytes": 17,
            "response_sha256": "A" * 64,
        }
    )
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    result = audit.audit_run(root)

    assert result["integrity_status"] == "pass"
    assert result["audit_status"] == "partial"
    assert result["integrity_checks"]["listing_evidence_pages_verified"] == 1
    assert result["integrity_checks"]["listing_evidence_pages_missing"] == 1
    assert result["evidence_gaps"][0]["code"] == "listing_response_body_not_retained"


def test_tampered_accepted_payload_fails_integrity_audit(tmp_path: Path) -> None:
    root, object_path = _fixture(tmp_path)
    object_path.write_bytes(object_path.read_bytes() + b"tamper")

    result = audit.audit_run(root)

    assert result["integrity_status"] == "fail"
    assert any(failure["code"] == "payload_hash_mismatch" for failure in result["failures"])
