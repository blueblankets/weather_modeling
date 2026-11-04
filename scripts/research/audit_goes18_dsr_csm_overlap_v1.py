#!/usr/bin/env python3
"""Read-only, receipt-validated scan-coverage audit for GOES-18 DSR and CSM."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from pathlib import Path
from statistics import median
from typing import Any
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.research.collect_goes18_dsr_prospective_v1 import (
    atomic_write_json,
    parse_object_key,
    parse_utc,
    verify_receipt,
)

DSR_EXPERIMENT_ID = "goes18_dsr_prospective_capture_v1"
CSM_EXPERIMENT_ID = "goes18-acm-csm-prospective-receipt-v1"
STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
DSR_DEFAULT = ROOT / "data" / "raw" / DSR_EXPERIMENT_ID
CSM_DEFAULT = (
    ROOT.parent
    / "goes18-ksea-csm-source-feasibility-v1"
    / "data"
    / "raw"
    / "goes18_acm_csm_prospective_capture_v1"
)


class AuditError(RuntimeError):
    """Raised when a source receipt cannot be safely bound to its identity."""


def json_file(path: Path) -> tuple[dict[str, Any], str]:
    raw = path.read_bytes()
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise AuditError(f"expected a JSON object: {path}")
    return value, hashlib.sha256(raw).hexdigest()


def read_jsonl(paths: list[Path]) -> tuple[list[dict[str, Any]], list[str]]:
    """Read complete JSONL records without repairing or modifying the source."""
    events: list[dict[str, Any]] = []
    partial_tails: list[str] = []
    for path_index, path in enumerate(paths):
        lines = path.read_bytes().splitlines(keepends=True)
        for line_index, line in enumerate(lines):
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError as exc:
                is_last_partial = (
                    path_index == len(paths) - 1
                    and line_index == len(lines) - 1
                    and not line.endswith(b"\n")
                )
                if is_last_partial:
                    partial_tails.append(path.name)
                    continue
                raise AuditError(f"malformed non-tail JSONL record in {path}") from exc
            if not isinstance(event, dict):
                raise AuditError(f"JSONL record is not an object in {path}")
            events.append(event)
    return events, partial_tails


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def require_sha(value: Any, context: str) -> str:
    text = str(value or "").lower()
    if not SHA256_RE.fullmatch(text):
        raise AuditError(f"invalid SHA-256 identity: {context}")
    return text


def require_goes18_url(url: Any, key: str, product_prefix: str) -> None:
    parsed = urlparse(str(url or ""))
    if parsed.scheme != "https" or parsed.netloc != "noaa-goes18.s3.amazonaws.com":
        raise AuditError(f"unexpected NOAA source URL for {key}")
    if parsed.path.lstrip("/") != key or not key.startswith(product_prefix + "/"):
        raise AuditError(f"source URL/key mismatch for {key}")
    if "M6_G18_" not in key:
        raise AuditError(f"source key is not GOES-18 Mode 6: {key}")


def latency_summary(values: list[float]) -> dict[str, int | float | None]:
    if not values:
        return {"count": 0, "min": None, "median": None, "p90": None, "max": None}
    ordered = sorted(values)
    return {
        "count": len(ordered),
        "min": float(ordered[0]),
        "median": float(median(ordered)),
        "p90": float(ordered[min(len(ordered) - 1, math.ceil(0.9 * len(ordered)) - 1)]),
        "max": float(ordered[-1]),
    }


def load_dsr_receipts(run_dir: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    config_path = run_dir / "run_config.json"
    config, config_sha = json_file(config_path)
    if config.get("experiment_id") != DSR_EXPERIMENT_ID or config.get("mode") != "prospective":
        raise AuditError("DSR run configuration is not the registered prospective run")
    capture_start = parse_utc(str(config["capture_start_utc"]))
    capture_stop = parse_utc(str(config["stop_utc"]))
    ledger_paths = sorted((run_dir / "ledger").glob("events_*.jsonl"))
    if not ledger_paths:
        raise AuditError("DSR run has no receipt ledger")
    ledger_events, partial_tails = read_jsonl(ledger_paths)
    configured_script_hash = str(config.get("collector_script_sha256") or "")
    require_sha(configured_script_hash, "DSR run-config collector script")
    accepted_script_hashes = {configured_script_hash}
    for event in ledger_events:
        if event.get("event") != "collector_resume_code_identity":
            continue
        if str(event.get("original_run_config_script_sha256") or "") != configured_script_hash:
            raise AuditError("collector resume identity does not bind to the original run configuration")
        accepted_script_hashes.add(
            require_sha(event.get("active_script_sha256"), "DSR resume collector script")
        )
    event_state: dict[str, tuple[str, str | None]] = {}
    for event in ledger_events:
        key = event.get("object_key")
        if not key:
            continue
        if event.get("event") == "object_accepted":
            event_state[str(key)] = ("accepted", str(event.get("receipt_sha256") or ""))
        elif event.get("event") == "object_state":
            event_state[str(key)] = (str(event.get("state", "unknown")), None)

    accepted: list[dict[str, Any]] = []
    rejected_receipts: list[dict[str, str]] = []
    receipt_paths = sorted((run_dir / "objects").glob("*.json"))
    for path in receipt_paths:
        try:
            receipt, _ = json_file(path)
            if not verify_receipt(receipt):
                raise AuditError("receipt digest mismatch")
            key = str(receipt.get("object_key") or "")
            if receipt.get("experiment_id") != DSR_EXPERIMENT_ID:
                raise AuditError("unexpected experiment ID")
            if receipt.get("source_mode") != "prospective":
                raise AuditError("receipt is not from prospective mode")
            require_goes18_url(receipt.get("url"), key, "ABI-L2-DSRF")
            accepted_event = event_state.get(key)
            if (
                accepted_event is None
                or accepted_event[0] != "accepted"
                or accepted_event[1] != receipt.get("receipt_sha256")
            ):
                raise AuditError("no matching accepted ledger event")
            scan = parse_object_key(key)
            if (
                scan["scan_start_utc"] != receipt.get("scan", {}).get("scan_start_utc")
                or scan["scan_end_utc"] != receipt.get("scan", {}).get("scan_end_utc")
            ):
                raise AuditError("scan timestamps disagree with object key")
            scan_start = parse_utc(scan["scan_start_utc"])
            scan_end = parse_utc(scan["scan_end_utc"])
            if not (capture_start <= scan_end <= capture_stop) or scan_start >= scan_end:
                raise AuditError("scan interval falls outside the registered capture window")

            listing = receipt.get("s3_listing", {})
            retrieval = receipt.get("retrieval", {})
            identity = receipt.get("object_identity", {})
            parser = receipt.get("parser", {})
            listed_etag = str(listing.get("listed_etag") or "").strip('"')
            head_etag = str(identity.get("head_etag") or "").strip('"')
            listed_size = int(listing.get("listed_size_bytes", 0))
            if not listed_etag or listed_etag != head_etag:
                raise AuditError("DSR listing and HEAD ETags disagree")
            if listed_size <= 0 or int(identity.get("head_size_bytes", 0)) != listed_size:
                raise AuditError("DSR listing and HEAD sizes disagree")
            if str(parser.get("script_sha256") or "") not in accepted_script_hashes:
                raise AuditError("DSR parser hash is not bound by run configuration or recovery ledger")
            if parser.get("range_reader_sha256") != config.get("range_reader_sha256"):
                raise AuditError("DSR range-reader hash does not match run configuration")
            if parser.get("task32_reference_sha256") != config.get("task32_reference_sha256"):
                raise AuditError("DSR station reference hash does not match run configuration")
            raw_fill_value = (
                receipt.get("source_metadata", {})
                .get("dsr_attributes", {})
                .get("_FillValue", 65535)
            )
            if isinstance(raw_fill_value, list):
                if len(raw_fill_value) != 1:
                    raise AuditError("DSR fill value metadata is not scalar")
                raw_fill_value = raw_fill_value[0]
            fill_value = int(raw_fill_value)
            windows = receipt.get("station_windows", {})
            if set(windows) != set(STATIONS):
                raise AuditError("DSR receipt does not contain exactly the eight frozen stations")
            for station in STATIONS:
                values = windows[station]
                raw_dqf = values.get("raw_dqf_5x5", [])
                raw_dsr = values.get("raw_dsr_5x5", [])
                decoded = values.get("decoded_dsr_5x5_w_m2", [])
                matrices = (raw_dqf, raw_dsr, decoded)
                if any(len(matrix) != 5 or any(len(row) != 5 for row in matrix) for matrix in matrices):
                    raise AuditError(f"invalid raw/decoded DSR window at {station}")
                dqf0_pixels = sum(int(pixel) == 0 for row in raw_dqf for pixel in row)
                valid_flux_pixels = sum(
                    int(raw_dqf[row][column]) == 0
                    and int(raw_dsr[row][column]) != fill_value
                    and decoded[row][column] is not None
                    and math.isfinite(float(decoded[row][column]))
                    for row in range(5)
                    for column in range(5)
                )
                fill_pixels = sum(int(pixel) == fill_value for row in raw_dsr for pixel in row)
                if int(values.get("dqf_zero_pixels", -1)) != dqf0_pixels:
                    raise AuditError(f"DQF=0 count disagrees with raw window at {station}")
                if int(values.get("fill_pixels", -1)) != fill_pixels:
                    raise AuditError(f"fill count disagrees with raw DSR window at {station}")
                values["audited_dqf0_pixels"] = dqf0_pixels
                values["audited_valid_flux_pixels"] = valid_flux_pixels

            range_receipts = retrieval.get("range_receipts", [])
            if not range_receipts:
                raise AuditError("accepted DSR receipt has no range response identities")
            range_bytes = 0
            for item in range_receipts:
                requested = re.fullmatch(r"bytes=(\d+)-(\d+)", str(item.get("range") or ""))
                content_range = re.fullmatch(
                    r"bytes (\d+)-(\d+)/(\d+)", str(item.get("content_range") or "")
                )
                if not requested or not content_range:
                    raise AuditError("DSR range receipt omits a valid requested/returned byte interval")
                requested_start, requested_end = map(int, requested.groups())
                returned_start, returned_end, returned_size = map(int, content_range.groups())
                expected = requested_end - requested_start + 1
                received = int(item.get("bytes_received", -1))
                if (
                    int(item.get("status", 0)) != 206
                    or expected <= 0
                    or received != expected
                    or (returned_start, returned_end) != (requested_start, requested_end)
                    or returned_size != listed_size
                ):
                    raise AuditError("DSR receipt contains an incomplete/non-206 range")
                require_sha(item.get("sha256"), f"DSR range {key}")
                if str(item.get("etag") or "").strip('"') != head_etag:
                    raise AuditError("DSR range ETag disagrees with HEAD identity")
                range_bytes += received
            if range_bytes != int(retrieval.get("range_payload_bytes_actual", -1)):
                raise AuditError("DSR range-byte total disagrees with range receipts")
            first_listed = parse_utc(str(listing["first_observed_listing_utc"]))
            received = parse_utc(str(retrieval["end_utc"]))
            if first_listed < capture_start or received < first_listed:
                raise AuditError("DSR local availability times violate capture order")
            accepted.append(
                {
                    "key": key,
                    "start": scan_start,
                    "end": scan_end,
                    "first_listed": first_listed,
                    "received": received,
                    "receipt_sha256": receipt["receipt_sha256"],
                    "range_bytes": range_bytes,
                    "windows": windows,
                }
            )
        except Exception as exc:
            rejected_receipts.append({"path": path.name, "reason": f"{type(exc).__name__}: {exc}"})

    return accepted, {
        "config": config,
        "capture_start": capture_start,
        "capture_stop": capture_stop,
        "inputs": {
            "run_config_sha256": config_sha,
            "collector_script_sha256_identities": sorted(accepted_script_hashes),
            "ledger_segments": [
                {"path": path.name, "sha256": file_sha256(path)} for path in ledger_paths
            ],
            "partial_ledger_tails": partial_tails,
            "receipt_files_seen": len(receipt_paths),
            "rejected_receipts": rejected_receipts,
        },
    }


def load_csm_receipts(run_dir: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    manifest_path = run_dir / "capture_manifest.json"
    ledger_path = run_dir / "capture_ledger.jsonl"
    manifest, manifest_sha = json_file(manifest_path)
    if manifest.get("experiment_id") != CSM_EXPERIMENT_ID:
        raise AuditError("CSM manifest is not the registered task-26 capture")
    if manifest.get("source", {}).get("product_prefix") != "ABI-L2-ACMC":
        raise AuditError("CSM manifest does not identify ABI-L2-ACMC")
    events, partial_tails = read_jsonl([ledger_path])
    accepted_by_key: dict[str, dict[str, Any]] = {}
    for event in events:
        if event.get("event_type") != "accepted" or event.get("status") != "accepted":
            continue
        if event.get("experiment_id") != CSM_EXPERIMENT_ID:
            continue
        key = str(event.get("source_key") or "")
        try:
            require_goes18_url(event.get("source_url"), key, "ABI-L2-ACMC")
            if int(event.get("http_status", 0)) != 200:
                raise AuditError("CSM object was not retrieved with HTTP 200")
            etag = str(event.get("s3_etag") or "").strip('"')
            response_etag = str(event.get("response_etag") or "").strip('"')
            if not etag or etag != response_etag:
                raise AuditError("CSM S3 and response ETags disagree")
            size = int(event.get("size_bytes", 0))
            if size <= 0 or int(event.get("content_length_header", 0)) != size:
                raise AuditError("CSM content length disagrees with accepted object size")
            digest = require_sha(event.get("sha256"), f"CSM object {key}")
            identity = event.get("netcdf_identity", {})
            if identity.get("platform_id") != "G18" or identity.get("scene_id") != "CONUS":
                raise AuditError("CSM NetCDF identity is not GOES-18 CONUS")
            start = parse_utc(str(event["scan_start_utc"]))
            end = parse_utc(str(event["scan_end_utc"]))
            first_listed = parse_utc(str(event["first_listed_at_local_utc"]))
            received = parse_utc(str(event["retrieved_at_utc"]))
            if start >= end or received < first_listed:
                raise AuditError("invalid CSM scan or receipt times")
            local_path = str(event.get("stored_relative_path") or "")
            if not local_path:
                raise AuditError("CSM accepted receipt omits stored object path")
            record = {
                "key": key,
                "start": start,
                "end": end,
                "first_listed": first_listed,
                "received": received,
                "etag": etag,
                "size_bytes": size,
                "sha256": digest,
                "stored_relative_path": local_path,
            }
            prior = accepted_by_key.get(key)
            if prior and any(
                prior[field] != record[field]
                for field in ("etag", "size_bytes", "sha256", "start", "end")
            ):
                raise AuditError(f"conflicting accepted CSM identity for {key}")
            accepted_by_key[key] = record
        except Exception as exc:
            raise AuditError(f"invalid accepted CSM event {key!r}: {type(exc).__name__}: {exc}") from exc

    manifest_accepts = int(manifest.get("accepted_objects", 0))
    accepted = sorted(accepted_by_key.values(), key=lambda item: (item["start"], item["key"]))
    return accepted, {
        "manifest_sha256": manifest_sha,
        "ledger_sha256": file_sha256(ledger_path),
        "partial_ledger_tails": partial_tails,
        "manifest_accepted_object_count": manifest_accepts,
        "identity_valid_accepted_event_count": len(accepted),
        "manifest_event_count_diff": manifest_accepts - len(accepted),
        "status": manifest.get("status"),
        "last_poll_finished_at_utc": manifest.get("last_poll_finished_at_utc"),
    }


def build_audit(dsr_run_dir: Path, csm_run_dir: Path) -> dict[str, Any]:
    dsr, dsr_meta = load_dsr_receipts(dsr_run_dir)
    csm, csm_meta = load_csm_receipts(csm_run_dir)
    capture_start = dsr_meta["capture_start"]
    capture_stop = dsr_meta["capture_stop"]
    csm_in_window = [
        record
        for record in csm
        if record["end"] > capture_start and record["start"] < capture_stop
    ]
    pairs: list[dict[str, Any]] = []
    dsr_matched: set[str] = set()
    csm_matched: set[str] = set()
    for dsr_record in dsr:
        for csm_record in csm_in_window:
            overlap_start = max(dsr_record["start"], csm_record["start"])
            overlap_end = min(dsr_record["end"], csm_record["end"])
            overlap_seconds = (overlap_end - overlap_start).total_seconds()
            if overlap_seconds <= 0:
                continue
            dsr_matched.add(dsr_record["key"])
            csm_matched.add(csm_record["key"])
            pairs.append(
                {
                    "dsr_key": dsr_record["key"],
                    "dsr_receipt_sha256": dsr_record["receipt_sha256"],
                    "csm_key": csm_record["key"],
                    "csm_etag": csm_record["etag"],
                    "csm_sha256": csm_record["sha256"],
                    "overlap_start_utc": overlap_start.isoformat().replace("+00:00", "Z"),
                    "overlap_end_utc": overlap_end.isoformat().replace("+00:00", "Z"),
                    "overlap_seconds": overlap_seconds,
                }
            )
    pairs.sort(key=lambda item: (item["dsr_key"], item["csm_key"]))

    dsr_list_lag: list[float] = []
    dsr_retrieval_lag: list[float] = []
    station_quality: dict[str, dict[str, Any]] = {
        station: {
            "all_dqf0_pixels": 0,
            "all_valid_flux_pixels": 0,
            "all_pixels": 0,
            "matched_dqf0_pixels": 0,
            "matched_valid_flux_pixels": 0,
            "matched_pixels": 0,
        }
        for station in STATIONS
    }
    for record in dsr:
        dsr_list_lag.append((record["first_listed"] - record["end"]).total_seconds())
        dsr_retrieval_lag.append((record["received"] - record["end"]).total_seconds())
        for station, window in record["windows"].items():
            dqf0 = int(window["audited_dqf0_pixels"])
            valid_flux = int(window["audited_valid_flux_pixels"])
            station_quality[station]["all_dqf0_pixels"] += dqf0
            station_quality[station]["all_valid_flux_pixels"] += valid_flux
            station_quality[station]["all_pixels"] += 25
            if record["key"] in dsr_matched:
                station_quality[station]["matched_dqf0_pixels"] += dqf0
                station_quality[station]["matched_valid_flux_pixels"] += valid_flux
                station_quality[station]["matched_pixels"] += 25
    for values in station_quality.values():
        values["all_dqf0_fraction"] = (
            values["all_dqf0_pixels"] / values["all_pixels"] if values["all_pixels"] else None
        )
        values["all_valid_flux_fraction"] = (
            values["all_valid_flux_pixels"] / values["all_pixels"] if values["all_pixels"] else None
        )
        values["matched_dqf0_fraction"] = (
            values["matched_dqf0_pixels"] / values["matched_pixels"]
            if values["matched_pixels"]
            else None
        )
        values["matched_valid_flux_fraction"] = (
            values["matched_valid_flux_pixels"] / values["matched_pixels"]
            if values["matched_pixels"]
            else None
        )

    csm_list_lag = [(item["first_listed"] - item["end"]).total_seconds() for item in csm_in_window]
    csm_retrieval_lag = [(item["received"] - item["end"]).total_seconds() for item in csm_in_window]
    return {
        "schema_version": 1,
        "experiment_id": DSR_EXPERIMENT_ID,
        "audit_id": "goes18_dsr_csm_source_overlap_v1",
        "status": (
            "not_yet_estimable_no_accepted_post_start_dsr_receipts"
            if not dsr
            else "computed_single_receipt"
            if len(dsr) == 1
            else "computed"
        ),
        "method": {
            "positive_scan_interval_intersection": True,
            "overlap_condition": "max(start) < min(end)",
            "pairs_are_temporal_coverage_only": True,
            "first_publication_time_inferred": False,
            "csm_station_quality_compared": False,
            "weather_labels_forecasts_market_prices_scores_used": False,
        },
        "input_identities": {
            "dsr_run_config_sha256": dsr_meta["inputs"]["run_config_sha256"],
            "dsr_collector_script_sha256_identities": dsr_meta["inputs"][
                "collector_script_sha256_identities"
            ],
            "dsr_ledger_segments": dsr_meta["inputs"]["ledger_segments"],
            "dsr_partial_ledger_tails": dsr_meta["inputs"]["partial_ledger_tails"],
            "csm_manifest_sha256": csm_meta["manifest_sha256"],
            "csm_ledger_sha256": csm_meta["ledger_sha256"],
            "csm_partial_ledger_tails": csm_meta["partial_ledger_tails"],
        },
        "csm_capture": csm_meta,
        "counts": {
            "accepted_identity_valid_dsr_receipts": len(dsr),
            "dsr_receipt_files_seen": dsr_meta["inputs"]["receipt_files_seen"],
            "rejected_dsr_receipts": dsr_meta["inputs"]["rejected_receipts"],
            "identity_valid_accepted_csm_scans_in_dsr_window": len(csm_in_window),
            "unique_overlapping_dsr_csm_pairs": len(pairs),
            "dsr_scans_with_any_csm_overlap": len(dsr_matched),
            "csm_scans_with_any_dsr_overlap": len(csm_matched),
            "unmatched_accepted_dsr_scans": len(dsr) - len(dsr_matched),
            "unmatched_accepted_csm_scans_in_window": len(csm_in_window) - len(csm_matched),
            "accepted_dsr_range_payload_bytes": sum(item["range_bytes"] for item in dsr),
        },
        "latency_seconds_from_scan_end": {
            "dsr_to_first_local_listing": latency_summary(dsr_list_lag),
            "dsr_to_accepted_local_retrieval": latency_summary(dsr_retrieval_lag),
            "csm_to_first_local_listing": latency_summary(csm_list_lag),
            "csm_to_accepted_local_retrieval": latency_summary(csm_retrieval_lag),
            "interpretation": "Local receipt intervals only; not NOAA first-public latency.",
        },
        "per_station_dsr_dqf0_coverage": station_quality,
        "overlapping_pairs": pairs,
        "source_limits": [
            "The accepted DSR scan sample is too small to establish a coverage distribution.",
            "Temporal interval overlap does not establish identical pixel acquisition or data assimilation.",
            "The task-26 stream is full-object CONUS CSM; its prospective capture has KSEA geometry coverage only, not eight-station CSM quality coverage.",
            "S3 LastModified is retained by source receipts but is not interpreted as first public availability.",
        ],
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dsr-run-dir", type=Path, default=DSR_DEFAULT)
    parser.add_argument("--csm-run-dir", type=Path, default=CSM_DEFAULT)
    parser.add_argument(
        "--output",
        type=Path,
        default=DSR_DEFAULT / "audits" / "goes18_dsr_csm_overlap_v1.json",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    result = build_audit(args.dsr_run_dir.resolve(), args.csm_run_dir.resolve())
    atomic_write_json(args.output, result)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

