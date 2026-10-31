#!/usr/bin/env python3
"""Inspect scalar GOES-18 DSR quality-angle coordinates under a byte cap."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import h5py
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.research.audit_goes18_dsr_window_ranges_v1 import BLOCK_SIZE, HTTPRangeFile, RangeReadError

EXPERIMENT_ID = "goes18_dsr_quality_angle_receipt_qa_v1"
OBJECT_KEY = "ABI-L2-DSRF/2026/304/04/OR_ABI-L2-DSRF-M6_G18_s20263040440210_e20263040449518_c20263040455133.nc"
OBJECT_SIZE = 9_264_828
OBJECT_ETAG = "b937a7e4432fa3fedcb471dd2ec0a0ca"
RECEIPT_SHA256 = "f2939e5e4fe93be49eb719073edec2d71d08ddd258ecc3799b8fd058fdb894bf"
MAX_NEW_RANGE_BYTES = 2_097_152
FIELDS = (
    "retrieval_local_zenith_angle",
    "quantitative_local_zenith_angle",
    "retrieval_solar_zenith_angle",
    "quantitative_solar_zenith_angle",
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def safe(value: Any) -> Any:
    if isinstance(value, np.ndarray):
        return safe(value.tolist())
    if isinstance(value, np.generic):
        return safe(value.item())
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if isinstance(value, dict):
        return {str(k): safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [safe(v) for v in value]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def load_accepted_receipt(path: Path) -> tuple[dict[str, Any], bytes, str]:
    raw = path.read_bytes()
    file_digest = hashlib.sha256(raw).hexdigest()
    receipt = json.loads(raw)
    claimed = receipt.get("receipt_sha256")
    payload = dict(receipt)
    payload.pop("receipt_sha256", None)
    canonical = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")
    digest = hashlib.sha256(canonical).hexdigest()
    if digest != RECEIPT_SHA256 or claimed != digest:
        raise RangeReadError(f"canonical receipt SHA-256 mismatch: claimed={claimed}, computed={digest}")
    if receipt.get("object_key") != OBJECT_KEY:
        raise RangeReadError("accepted receipt object key mismatch")
    identity = receipt.get("object_identity", {})
    if int(identity.get("head_size_bytes", -1)) != OBJECT_SIZE:
        raise RangeReadError("accepted receipt object-size mismatch")
    if str(identity.get("head_etag", "")).strip('"') != OBJECT_ETAG:
        raise RangeReadError("accepted receipt ETag mismatch")
    stations = {"KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA"}
    if set(receipt.get("station_windows", {})) != stations:
        raise RangeReadError("accepted receipt station set mismatch")
    for station, window in receipt["station_windows"].items():
        if len(window.get("raw_dsr_5x5", [])) != 5 or len(window.get("raw_dqf_5x5", [])) != 5:
            raise RangeReadError(f"accepted receipt window shape mismatch: {station}")
        if any(len(row) != 5 for row in window["raw_dsr_5x5"] + window["raw_dqf_5x5"]):
            raise RangeReadError(f"accepted receipt row shape mismatch: {station}")
    return receipt, raw, file_digest


def blocks_for_extent(offset: int, size: int, object_size: int) -> set[int]:
    if offset < 0 or size <= 0 or offset + size > object_size:
        raise RangeReadError(f"invalid chunk extent: offset={offset}, size={size}")
    first = offset // BLOCK_SIZE * BLOCK_SIZE
    last = (offset + size - 1) // BLOCK_SIZE * BLOCK_SIZE
    return set(range(first, last + 1, BLOCK_SIZE))


def scalar_storage_extent(dataset: h5py.Dataset) -> tuple[int, int]:
    if dataset.shape != ():
        raise RangeReadError(f"expected scalar coordinate {dataset.name}; got shape {dataset.shape}")
    if dataset.dtype.kind not in "fiub" or dataset.dtype.itemsize < 1:
        raise RangeReadError(f"unsupported scalar dtype for {dataset.name}: {dataset.dtype}")
    if dataset.chunks:
        info = dataset.id.get_chunk_info_by_coord(())
        offset, size = info.byte_offset, int(info.size)
    else:
        offset, size = dataset.id.get_offset(), int(dataset.dtype.itemsize)
    if offset is None or size <= 0:
        raise RangeReadError(f"could not bound scalar storage for {dataset.name}")
    return int(offset), size


def load_prior_ledger(path: Path) -> tuple[int, list[dict[str, Any]], list[dict[str, Any]]]:
    if not path.exists():
        return 0, [], []
    prior = json.loads(path.read_text(encoding="utf-8"))
    expected = {
        "experiment_id": EXPERIMENT_ID,
        "accepted_receipt_sha256": RECEIPT_SHA256,
        "object_key": OBJECT_KEY,
        "object_size_bytes": OBJECT_SIZE,
        "object_etag": OBJECT_ETAG,
        "hard_cap_bytes": MAX_NEW_RANGE_BYTES,
    }
    for key, value in expected.items():
        if prior.get(key) != value:
            raise RangeReadError(f"prior sidecar ledger identity mismatch at {key}")
    receipts = list(prior.get("range_receipts", []))
    payload_bytes = sum(
        int(item.get("bytes_received", 0))
        for item in receipts
    )
    recorded = int(prior.get("cumulative_range_payload_bytes", prior.get("range_payload_bytes", 0)))
    if payload_bytes != recorded:
        raise RangeReadError(
            f"prior sidecar ledger byte mismatch: receipts={payload_bytes}, recorded={recorded}"
        )
    if recorded > MAX_NEW_RANGE_BYTES:
        raise RangeReadError("prior sidecar ledger already exceeds the cumulative cap")
    attempts = list(prior.get("attempts", []))
    if not attempts and receipts:
        attempts = [{
            "started_at_utc": prior.get("started_at_utc"),
            "finished_at_utc": prior.get("finished_at_utc"),
            "status": prior.get("status"),
            "error": prior.get("error"),
            "range_payload_bytes": recorded,
            "range_request_count": len(receipts),
            "range_receipts": receipts,
        }]
    return recorded, attempts, receipts


def make_pinned_opener(phase: dict[str, Any]):
    def opener(request: urllib.request.Request, timeout: float = 60):
        if request.get_method().upper() != "GET":
            return urllib.request.urlopen(request, timeout=timeout)
        range_value = request.get_header("Range") or request.get_header("range")
        if not range_value or not range_value.startswith("bytes="):
            raise RangeReadError("blocked request without a byte range")
        range_start, range_end = range_value[6:].split("-", 1)
        start, end = int(range_start), int(range_end)
        if phase["name"] == "payload" and start not in phase["allowed_blocks"]:
            raise RangeReadError(f"blocked unplanned range before request: {range_value}")
        headers = dict(request.header_items())
        pinned = urllib.request.Request(request.full_url, headers=headers, method="GET")
        pinned.add_header("If-Match", f'"{OBJECT_ETAG}"')
        response = urllib.request.urlopen(pinned, timeout=timeout)
        expected_range = f"bytes {start}-{end}/{OBJECT_SIZE}"
        expected_length = end - start + 1
        if (
            int(response.status) != 206
            or response.headers.get("Content-Range") != expected_range
            or response.headers.get("ETag") != f'"{OBJECT_ETAG}"'
            or int(response.headers.get("Content-Length", "-1")) != expected_length
        ):
            response.close()
            raise RangeReadError("rejected range response headers before reading its body")
        return response
    return opener


def write_result(path: Path, result: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(safe(result), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)


def run(receipt_path: Path, output_path: Path) -> int:
    receipt, _, receipt_file_sha256 = load_accepted_receipt(receipt_path)
    prior_bytes, prior_attempts, prior_receipts = load_prior_ledger(output_path)
    remaining_cap = MAX_NEW_RANGE_BYTES - prior_bytes
    phase: dict[str, Any] = {"name": "metadata", "allowed_blocks": set()}
    remote: HTTPRangeFile | None = None
    result: dict[str, Any] = {
        "schema_version": 1,
        "experiment_id": EXPERIMENT_ID,
        "started_at_utc": utc_now(),
        "status": "no_go",
        "accepted_receipt_sha256": RECEIPT_SHA256,
        "accepted_receipt_file_sha256": receipt_file_sha256,
        "object_key": OBJECT_KEY,
        "object_size_bytes": OBJECT_SIZE,
        "object_etag": OBJECT_ETAG,
        "hard_cap_bytes": MAX_NEW_RANGE_BYTES,
        "field_metadata": {},
        "scalar_values": {},
        "attempts": list(prior_attempts),
        "range_receipts": list(prior_receipts),
        "prior_range_payload_bytes": prior_bytes,
        "remaining_cap_before_attempt_bytes": remaining_cap,
        "prohibited_inputs_used": [],
    }
    try:
        url = f"https://noaa-goes18.s3.amazonaws.com/{OBJECT_KEY}"
        remote = HTTPRangeFile(
            url,
            block_size=BLOCK_SIZE,
            byte_cap=remaining_cap,
            urlopen_fn=make_pinned_opener(phase),
            timeout=60,
        )
        if remote.size != OBJECT_SIZE or str(remote.etag_header).strip('"') != OBJECT_ETAG:
            raise RangeReadError("HEAD size or ETag does not match accepted receipt")
        if remote.accept_ranges != "bytes":
            raise RangeReadError("source does not advertise byte ranges")
        result["head_receipt"] = remote.head_receipt
        with h5py.File(remote, "r") as source:
            absent = [name for name in FIELDS if name not in source]
            if absent:
                raise RangeReadError(f"angle fields missing: {absent}")
            datasets = {name: source[name] for name in FIELDS}
            extents: dict[str, tuple[int, int]] = {}
            for name, dataset in datasets.items():
                if dataset.shape != ():
                    raise RangeReadError(f"expected scalar coordinate for {name}; got {dataset.shape}")
                offset, size = scalar_storage_extent(dataset)
                extents[name] = (offset, size)
                result["field_metadata"][name] = {
                    "shape": list(dataset.shape),
                    "dtype": str(dataset.dtype),
                    "chunks": list(dataset.chunks) if dataset.chunks else None,
                    "compression": dataset.compression,
                    "storage_size_bytes": int(dataset.id.get_storage_size()),
                    "scalar_storage_extent": {"byte_offset": offset, "size_bytes": size},
                    "fill_value": safe(dataset.fillvalue),
                    "attributes": {str(k): safe(v) for k, v in dataset.attrs.items()},
                }
            planned_blocks: set[int] = set()
            for offset, size in extents.values():
                planned_blocks.update(blocks_for_extent(offset, size, OBJECT_SIZE))
            preflight_count = len(remote.range_receipts)
            preflight_blocks = {
                int(item["range"].removeprefix("bytes=").split("-", 1)[0])
                for item in remote.range_receipts
                if item.get("status") == 206 and item.get("range")
            }
            new_blocks = planned_blocks - preflight_blocks
            data_bytes = sum(min(BLOCK_SIZE, OBJECT_SIZE - start) for start in new_blocks)
            projected_attempt = remote.bytes_transferred + data_bytes
            projected_cumulative = prior_bytes + projected_attempt
            result["preflight"] = {
                "metadata_request_count": preflight_count,
                "metadata_payload_bytes": remote.bytes_transferred,
                "planned_scalar_block_starts": sorted(new_blocks),
                "planned_scalar_payload_bytes": data_bytes,
                "projected_attempt_payload_bytes": projected_attempt,
                "projected_cumulative_payload_bytes": projected_cumulative,
                "prior_attempt_payload_bytes": prior_bytes,
                "remaining_cap_before_attempt_bytes": remaining_cap,
                "hard_cap_bytes": MAX_NEW_RANGE_BYTES,
            }
            if projected_cumulative > MAX_NEW_RANGE_BYTES:
                raise RangeReadError(f"cumulative precomputed ranges exceed cap: {projected_cumulative}")
            phase["name"] = "payload"
            phase["allowed_blocks"] = planned_blocks | preflight_blocks
            for name, dataset in datasets.items():
                result["scalar_values"][name] = safe(dataset[()])
            result["status"] = "accepted_scalar_coordinate_metadata"
        result["finished_at_utc"] = utc_now()
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
        result["finished_at_utc"] = utc_now()
    finally:
        if remote is not None:
            current_receipts = list(remote.range_receipts)
            current_bytes = remote.bytes_transferred
            remote.close()
        else:
            current_receipts = []
            current_bytes = 0
        finished = result.get("finished_at_utc", utc_now())
        result["attempt_range_receipts"] = current_receipts
        result["attempt_range_payload_bytes"] = current_bytes
        result["attempt_range_request_count"] = len(current_receipts)
        result["range_receipts"] = prior_receipts + current_receipts
        result["cumulative_range_payload_bytes"] = prior_bytes + current_bytes
        result["range_payload_bytes"] = prior_bytes + current_bytes
        result["range_request_count"] = len(result["range_receipts"])
        result["attempts"] = prior_attempts + [{
            "started_at_utc": result.get("started_at_utc"),
            "finished_at_utc": finished,
            "status": result.get("status"),
            "error": result.get("error"),
            "range_payload_bytes": current_bytes,
            "range_request_count": len(current_receipts),
            "range_receipts": current_receipts,
        }]
        write_result(output_path, result)
    print(json.dumps({
        "status": result["status"],
        "error": result.get("error"),
        "attempt_range_payload_bytes": result.get("attempt_range_payload_bytes"),
        "cumulative_range_payload_bytes": result.get("cumulative_range_payload_bytes"),
        "range_request_count": result.get("range_request_count"),
        "preflight": result.get("preflight"),
        "output": str(output_path),
    }, indent=2))
    return 0 if result["status"] == "accepted_scalar_coordinate_metadata" else 2


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", required=True, type=Path, help="task-34 accepted receipt JSON")
    parser.add_argument("--output", type=Path, default=ROOT / "data/raw" / EXPERIMENT_ID / "angle_receipt.json")
    args = parser.parse_args()
    return run(args.receipt, args.output)


if __name__ == "__main__":
    raise SystemExit(main())
