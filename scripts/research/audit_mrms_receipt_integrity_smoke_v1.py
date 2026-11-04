from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

EXPERIMENT_ID = "mrms_receipt_integrity_smoke_v1"
PRODUCT_PREFIX = "CONUS/MergedReflectivityQC_02.00/"
TARGET_STATIONS = {"KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA"}
EXPECTED_METADATA = {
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
KEY_TIME = re.compile(r"_(\d{8})-(\d{6})\.grib2\.gz$")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _safe_path(root: Path, relative: str, failures: list[dict[str, str]], code: str) -> Path | None:
    candidate_part = Path(relative)
    if candidate_part.is_absolute() or ".." in candidate_part.parts:
        failures.append({"code": code, "path": relative})
        return None
    root_resolved = root.resolve()
    candidate = (root / candidate_part).resolve()
    if not candidate.is_relative_to(root_resolved):
        failures.append({"code": code, "path": relative})
        return None
    return candidate


def _decompressed_gzip(path: Path) -> tuple[int, bytes, bytes]:
    size = 0
    head = bytearray()
    tail = b""
    with gzip.open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            if len(head) < 4:
                head.extend(chunk[: 4 - len(head)])
            size += len(chunk)
            tail = (tail + chunk)[-4:]
    return size, bytes(head), tail


def _parse_product_time(key: str) -> datetime | None:
    match = KEY_TIME.search(key)
    if not match:
        return None
    return datetime.strptime("".join(match.groups()), "%Y%m%d%H%M%S").replace(tzinfo=None)


def audit_run(data_dir: Path) -> dict[str, Any]:
    root = data_dir.resolve()
    manifest_path = root / "manifest.json"
    failures: list[dict[str, str]] = []
    if not manifest_path.is_file():
        return {"integrity_status": "fail", "failures": [{"code": "manifest_missing", "path": str(manifest_path)}]}
    manifest_bytes = manifest_path.read_bytes()
    manifest = json.loads(manifest_bytes.decode("utf-8"))
    manifest_hash = hashlib.sha256(manifest_bytes).hexdigest().upper()
    auditor_path = Path(__file__).resolve()
    collector_path = auditor_path.with_name("capture_mrms_receipt_integrity_smoke_v1.py")
    if manifest.get("experiment_id") != EXPERIMENT_ID:
        failures.append({"code": "experiment_id_mismatch", "observed": str(manifest.get("experiment_id"))})
    contract = manifest.get("contract") or {}
    if contract.get("experiment_id") != EXPERIMENT_ID or contract.get("product_prefix") != PRODUCT_PREFIX:
        failures.append({"code": "contract_mismatch", "observed": json.dumps(contract, sort_keys=True)})

    objects = manifest.get("objects") or {}
    status_counts = Counter(str(record.get("status", "missing_status")) for record in objects.values())
    accepted_records = [(key, record) for key, record in objects.items() if record.get("status") == "accepted"]
    unaccepted_records = [(key, record) for key, record in objects.items() if record.get("status") != "accepted"]
    local_paths: set[str] = set()
    verified_payloads: dict[str, dict[str, Any]] = {}
    station_valid_counts = Counter()
    station_total_counts = Counter()
    product_times: list[datetime] = []
    receipt_times: list[str] = []
    accepted_file_bytes = 0
    accepted_manifest_bytes = 0

    for key, record in objects.items():
        if record.get("key") != key or not key.startswith(PRODUCT_PREFIX):
            failures.append({"code": "object_key_mismatch", "key": str(key)})
        product_time = _parse_product_time(str(key))
        if product_time is None:
            failures.append({"code": "product_time_unparseable", "key": str(key)})
        elif record.get("status") == "accepted":
            product_times.append(product_time)
        if record.get("status") == "accepted":
            accepted_manifest_bytes += int(record.get("accepted_object_bytes", 0))
        relative = record.get("local_path")
        if not relative:
            continue
        relative = str(relative).replace("\\", "/")
        local_paths.add(relative)
        payload_path = _safe_path(root, relative, failures, "payload_path_escape")
        if payload_path is None:
            continue
        if not payload_path.is_file():
            failures.append({"code": "payload_file_missing", "key": str(key), "path": relative})
            continue
        size_bytes = payload_path.stat().st_size
        digest = _sha256(payload_path)
        expected_size = record.get("size_bytes")
        expected_hash = str(record.get("sha256", "")).upper()
        if expected_size is None or size_bytes != int(expected_size):
            failures.append({"code": "payload_size_mismatch", "key": str(key), "path": relative})
        if not expected_hash or digest != expected_hash:
            failures.append({"code": "payload_hash_mismatch", "key": str(key), "path": relative})
        try:
            uncompressed_size, first_four, last_four = _decompressed_gzip(payload_path)
        except (OSError, EOFError, gzip.BadGzipFile) as exc:
            failures.append({"code": "payload_gzip_invalid", "key": str(key), "detail": type(exc).__name__})
            continue
        if first_four != b"GRIB" or last_four != b"7777":
            failures.append({"code": "payload_grib_envelope_invalid", "key": str(key)})
        if record.get("grib_uncompressed_bytes") is not None and uncompressed_size != int(record["grib_uncompressed_bytes"]):
            failures.append({"code": "payload_uncompressed_size_mismatch", "key": str(key)})
        metadata = record.get("decoded_metadata") or {}
        if (record.get("status") == "accepted" or metadata) and any(
            metadata.get(name) != expected for name, expected in EXPECTED_METADATA.items()
        ):
            failures.append({"code": "decoded_metadata_mismatch", "key": str(key)})
        points = record.get("station_nearest_points") or []
        station_codes = [point.get("station") for point in points]
        if (record.get("status") == "accepted" or points) and (
            len(station_codes) != len(TARGET_STATIONS) or set(station_codes) != TARGET_STATIONS
        ):
            failures.append({"code": "station_identity_mismatch", "key": str(key)})
        if record.get("status") == "accepted":
            accepted_file_bytes += size_bytes
            verified_payloads[str(key)] = {"size_bytes": size_bytes, "sha256": digest}
            if record.get("get_completed_at"):
                receipt_times.append(str(record["get_completed_at"]))
            for point in points:
                station = str(point.get("station"))
                station_total_counts[station] += 1
                value = point.get("value_dbz")
                if point.get("sentinel") is None and isinstance(value, (int, float)) and math.isfinite(value):
                    station_valid_counts[station] += 1
        else:
            verified_payloads[str(key)] = {"size_bytes": size_bytes, "sha256": digest, "status": record.get("status")}

    if accepted_manifest_bytes != int(manifest.get("accepted_object_bytes", -1)):
        failures.append({"code": "accepted_byte_total_mismatch"})
    if accepted_file_bytes != accepted_manifest_bytes:
        failures.append({"code": "accepted_file_byte_total_mismatch"})

    object_dir = root / "objects"
    actual_object_paths = {
        str(path.relative_to(root)).replace("\\", "/")
        for path in object_dir.iterdir()
        if object_dir.exists() and path.is_file()
    } if object_dir.exists() else set()
    expected_object_paths = {path for path in local_paths if path.startswith("objects/")}
    if actual_object_paths != expected_object_paths:
        failures.append({"code": "object_directory_inventory_mismatch"})

    listing_page_count = 0
    listing_pages_seen = 0
    listing_evidence_gaps: list[dict[str, Any]] = []
    listing_bytes = 0
    listing_response_bytes_reported = 0
    for poll_index, poll in enumerate(manifest.get("polls", [])):
        for page_index, page in enumerate(poll.get("pages", [])):
            listing_pages_seen += 1
            if page.get("response_bytes") is not None:
                listing_response_bytes_reported += int(page["response_bytes"])
            evidence = page.get("evidence") or {}
            relative = evidence.get("path")
            if not relative:
                # The collector retains response status, byte count, and hash
                # for these pages, but the raw body was never persisted. This
                # is an evidence-completeness gap, not a hash mismatch in any
                # artifact that is present.
                listing_evidence_gaps.append(
                    {
                        "code": "listing_response_body_not_retained",
                        "poll_index": poll_index,
                        "page_index": page_index,
                        "status": page.get("status"),
                        "response_bytes": page.get("response_bytes"),
                        "response_sha256": page.get("response_sha256"),
                        "listing_date": page.get("listing_date"),
                    }
                )
                continue
            listing_page_count += 1
            listing_path = _safe_path(root, str(relative), failures, "listing_path_escape")
            if listing_path is None or not listing_path.is_file():
                failures.append({"code": "listing_evidence_file_missing", "path": str(relative)})
                continue
            compressed_size = listing_path.stat().st_size
            if evidence.get("compressed_bytes") is not None and compressed_size != int(evidence["compressed_bytes"]):
                failures.append({"code": "listing_compressed_size_mismatch", "path": str(relative)})
            try:
                body = gzip.decompress(listing_path.read_bytes())
            except (OSError, EOFError, gzip.BadGzipFile) as exc:
                failures.append({"code": "listing_gzip_invalid", "path": str(relative), "detail": type(exc).__name__})
                continue
            digest = hashlib.sha256(body).hexdigest().upper()
            if len(body) != int(evidence.get("bytes", -1)) or digest != str(evidence.get("sha256", "")).upper():
                failures.append({"code": "listing_body_identity_mismatch", "path": str(relative)})
            if digest != str(page.get("response_sha256", "")).upper():
                failures.append({"code": "listing_response_identity_mismatch", "path": str(relative)})
            if page.get("response_bytes") is not None and len(body) != int(page["response_bytes"]):
                failures.append({"code": "listing_response_size_mismatch", "path": str(relative)})
            listing_bytes += len(body)
    manifest_listing_bytes = int(manifest.get("listings_payload_bytes", -1))
    if listing_bytes != manifest_listing_bytes:
        failures.append({"code": "listing_manifest_evidence_byte_total_mismatch"})
    missing_listing_response_bytes = sum(
        int(gap.get("response_bytes") or 0) for gap in listing_evidence_gaps
    )
    if listing_response_bytes_reported - listing_bytes != missing_listing_response_bytes:
        failures.append({"code": "listing_response_byte_gap_mismatch"})

    referenced_corrupt: set[str] = set()
    corrupt_count = 0
    for key, record in objects.items():
        for backup in record.get("corrupt_backups", []):
            relative = str(backup.get("path", ""))
            referenced_corrupt.add(relative.replace("\\", "/"))
            backup_path = _safe_path(root, relative, failures, "corrupt_path_escape")
            if backup_path is None or not backup_path.is_file():
                failures.append({"code": "corrupt_backup_missing", "key": str(key), "path": relative})
                continue
            corrupt_count += 1
            if backup_path.stat().st_size != int(backup.get("bytes", -1)) or _sha256(backup_path) != str(backup.get("sha256", "")).upper():
                failures.append({"code": "corrupt_backup_identity_mismatch", "key": str(key), "path": relative})
    corrupt_dir = root / "corrupt"
    actual_corrupt = {str(p.relative_to(root)).replace("\\", "/") for p in corrupt_dir.iterdir() if p.is_file()} if corrupt_dir.exists() else set()
    if actual_corrupt != referenced_corrupt:
        failures.append({"code": "corrupt_directory_inventory_mismatch"})

    partial_dir = root / "partials"
    partial_summary = []
    if partial_dir.exists():
        for partial_path in sorted(p for p in partial_dir.iterdir() if p.is_file()):
            base_name = partial_path.name.removesuffix(".part")
            matching = [(key, record) for key, record in objects.items() if str(key).endswith("/" + base_name)]
            if len(matching) != 1:
                failures.append({"code": "partial_record_unmatched", "path": partial_path.name})
                continue
            key, record = matching[0]
            if int(record.get("partial_bytes", -1)) != partial_path.stat().st_size:
                failures.append({"code": "partial_size_mismatch", "key": str(key), "path": partial_path.name})
            partial_summary.append({"key": str(key), "bytes": partial_path.stat().st_size, "status": record.get("status")})

    errors = manifest.get("errors", [])
    error_kinds = Counter(str(error.get("error", "unknown")).split("(", 1)[0] for error in errors)
    unresolved = [{"key": str(key), "status": record.get("status"), "size_bytes": record.get("size_bytes"), "partial_bytes": record.get("partial_bytes", 0)} for key, record in unaccepted_records]
    cap_bytes = int(contract.get("byte_cap", 0))
    accepted_bytes = int(manifest.get("accepted_object_bytes", 0))
    transfer_bytes = int(manifest.get("transfer_bytes", 0))
    status = str(manifest.get("status", "unknown"))
    started = datetime.fromisoformat(str(manifest["started_at"]).replace("Z", "+00:00")) if manifest.get("started_at") else None
    ended = datetime.fromisoformat(str(manifest["ended_at"]).replace("Z", "+00:00")) if manifest.get("ended_at") else None
    deadline = datetime.fromisoformat(str(manifest["deadline_at"]).replace("Z", "+00:00")) if manifest.get("deadline_at") else None
    contract_duration = int(contract.get("duration_seconds", 0))
    if started and deadline and contract_duration and (deadline - started).total_seconds() != contract_duration:
        failures.append({"code": "deadline_contract_duration_mismatch"})
    if status in {"complete", "cap_reached"} and (not ended or not started):
        failures.append({"code": "terminal_timestamps_missing"})
    if ended and deadline and ended > deadline:
        failures.append({"code": "ended_after_deadline"})
    if accepted_bytes > cap_bytes:
        failures.append({"code": "accepted_object_byte_cap_exceeded"})
    if status == "cap_reached" and not manifest.get("cap_stop_key"):
        failures.append({"code": "cap_stop_key_missing"})
    cap_record = objects.get(str(manifest.get("cap_stop_key"))) if manifest.get("cap_stop_key") else None
    if status == "cap_reached" and cap_record and accepted_bytes + int(cap_record.get("size_bytes", 0)) <= cap_bytes:
        failures.append({"code": "cap_stop_not_supported_by_remaining_capacity"})

    integrity_status = "pass" if not failures else "fail"
    audit_status = "fail" if failures else "partial" if listing_evidence_gaps else "pass"
    return {
        "schema_version": 1,
        "experiment_id": EXPERIMENT_ID,
        "manifest_path": "data/raw/mrms_receipt_integrity_smoke_v1/manifest.json",
        "manifest_sha256": manifest_hash,
        "script_identities": {
            "auditor_path": "scripts/research/audit_mrms_receipt_integrity_smoke_v1.py",
            "auditor_sha256": _sha256(auditor_path),
            "collector_path": "scripts/research/capture_mrms_receipt_integrity_smoke_v1.py",
            "collector_sha256": _sha256(collector_path) if collector_path.is_file() else None,
        },
        "audit_status": audit_status,
        "integrity_status": integrity_status,
        "failures": failures,
        "evidence_gaps": listing_evidence_gaps,
        "capture_status": status,
        "capture_complete": not unaccepted_records and status == "complete",
        "terminal_reason": "unique_accepted_object_byte_cap_reached" if status == "cap_reached" else status,
        "started_at": manifest.get("started_at"),
        "ended_at": manifest.get("ended_at"),
        "deadline_at": manifest.get("deadline_at"),
        "duration_seconds": (ended - started).total_seconds() if ended and started else None,
        "cap_stop_at": manifest.get("cap_stop_at"),
        "cap_stop_key": manifest.get("cap_stop_key"),
        "cap_stop_record_status": cap_record.get("status") if cap_record else None,
        "byte_budget": {
            "configured_unique_accepted_object_cap": cap_bytes,
            "accepted_object_bytes": accepted_bytes,
            "accepted_object_cap_satisfied": accepted_bytes <= cap_bytes,
            "actual_get_payload_bytes_including_retries": transfer_bytes,
            "get_payload_over_cap_value_bytes": max(0, transfer_bytes - cap_bytes),
            "note": "The collector guards accepted_object_bytes; transfer_bytes counts repeated and unaccepted GET payloads separately.",
        },
        "coverage": {
            "poll_count": len(manifest.get("polls", [])),
            "object_status_counts": dict(sorted(status_counts.items())),
            "accepted_object_count": len(accepted_records),
            "accepted_source_time_start": min(product_times).isoformat() + "Z" if product_times else None,
            "accepted_source_time_end": max(product_times).isoformat() + "Z" if product_times else None,
            "accepted_local_receipt_start": min(receipt_times) if receipt_times else None,
            "accepted_local_receipt_end": max(receipt_times) if receipt_times else None,
            "unresolved_object_count": len(unresolved),
            "unresolved_objects": unresolved,
            "station_nearest_point_valid_counts": {station: station_valid_counts.get(station, 0) for station in sorted(TARGET_STATIONS)},
            "station_nearest_point_total_counts": {station: station_total_counts.get(station, 0) for station in sorted(TARGET_STATIONS)},
        },
        "integrity_checks": {
            "accepted_file_bytes": accepted_file_bytes,
            "manifest_accepted_bytes": accepted_manifest_bytes,
            "accepted_payload_files_verified": len(accepted_records),
            "all_local_payloads_verified": len(verified_payloads),
            "object_file_inventory_count": len(actual_object_paths),
            "listing_evidence_pages_verified": listing_page_count,
            "listing_pages_seen": listing_pages_seen,
            "listing_evidence_pages_missing": len(listing_evidence_gaps),
            "listing_uncompressed_bytes_verified": listing_bytes,
            "listing_response_bytes_reported": listing_response_bytes_reported,
            "listing_response_bytes_not_retained": max(0, listing_response_bytes_reported - listing_bytes),
            "manifest_listing_payload_bytes": manifest_listing_bytes,
            "corrupt_quarantine_files_verified": corrupt_count,
            "partial_files": partial_summary,
        },
        "error_kinds": dict(sorted(error_kinds.items())),
        "error_count": len(errors),
        "raw_storage_bytes": sum(p.stat().st_size for p in root.rglob("*") if p.is_file()),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Read-only terminal integrity audit for the bounded MRMS capture.")
    parser.add_argument("--data-dir", type=Path, default=Path("data/raw/mrms_receipt_integrity_smoke_v1"))
    parser.add_argument("--output", type=Path, help="optional JSON audit artifact path")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = audit_run(args.data_dir)
    encoded = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded, encoding="utf-8")
    print(encoded, end="")
    # A partial result means every retained artifact was checked, while the
    # manifest records one or more response bodies that were not retained.
    # Keep that distinction in JSON without treating missing evidence as a
    # corrupted payload.
    return 0 if result["audit_status"] in {"pass", "partial"} else 1


if __name__ == "__main__":
    sys.exit(main())
