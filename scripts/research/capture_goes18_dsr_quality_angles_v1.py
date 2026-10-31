#!/usr/bin/env python3
"""Capture selected GOES-18 DSR angle fields under a strict range-only budget."""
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


def coord_index(dataset: h5py.Dataset, row: int, col: int) -> tuple[int, ...]:
    shape = tuple(int(v) for v in dataset.shape)
    if shape == (5424, 5424):
        return row, col
    if len(shape) == 3 and shape[0] == 1 and shape[1:] == (5424, 5424):
        return 0, row, col
    raise RangeReadError(f"unexpected angle shape for {dataset.name}: {shape}")


def windows_slice(dataset: h5py.Dataset, row: int, col: int) -> tuple[slice, ...]:
    if dataset.ndim == 2:
        return slice(row - 2, row + 3), slice(col - 2, col + 3)
    if dataset.ndim == 3 and dataset.shape[0] == 1:
        return slice(0, 1), slice(row - 2, row + 3), slice(col - 2, col + 3)
    raise RangeReadError(f"unexpected angle shape for {dataset.name}: {dataset.shape}")


def blocks_for_extent(offset: int, size: int, object_size: int) -> set[int]:
    if offset < 0 or size <= 0 or offset + size > object_size:
        raise RangeReadError(f"invalid chunk extent: offset={offset}, size={size}")
    first = offset // BLOCK_SIZE * BLOCK_SIZE
    last = (offset + size - 1) // BLOCK_SIZE * BLOCK_SIZE
    return set(range(first, last + 1, BLOCK_SIZE))


def selected_chunk_plan(dataset: h5py.Dataset, windows: dict[str, Any]) -> tuple[set[int], list[dict[str, Any]]]:
    if not dataset.chunks:
        raise RangeReadError(f"preflight supports only chunked fields; got {dataset.name}")
    block_starts: set[int] = set()
    chunks: dict[tuple[int, ...], dict[str, Any]] = {}
    for station, window in windows.items():
        row0, col0 = int(window["row"]), int(window["column"])
        for row in range(row0 - 2, row0 + 3):
            for col in range(col0 - 2, col0 + 3):
                coord = coord_index(dataset, row, col)
                info = dataset.id.get_chunk_info_by_coord(coord)
                key = tuple(int(v) for v in info.chunk_offset) if info.chunk_offset else coord
                if key in chunks:
                    chunks[key]["stations"].add(station)
                    continue
                offset = info.byte_offset
                size = int(info.size)
                chunk = {
                    "chunk_offset": list(key),
                    "byte_offset": int(offset) if offset is not None else None,
                    "size_bytes": size,
                    "stations": {station},
                    "allocated": offset is not None and size > 0,
                }
                chunks[key] = chunk
                if chunk["allocated"]:
                    block_starts.update(blocks_for_extent(int(offset), size, OBJECT_SIZE))
    out = []
    for chunk in chunks.values():
        chunk["stations"] = sorted(chunk["stations"])
        out.append(chunk)
    return block_starts, out


def make_pinned_opener(phase: dict[str, Any]):
    def opener(request: urllib.request.Request, timeout: float = 60):
        if request.get_method().upper() != "GET":
            return urllib.request.urlopen(request, timeout=timeout)
        range_value = request.get_header("Range") or request.get_header("range")
        if not range_value or not range_value.startswith("bytes="):
            raise RangeReadError("blocked request without a byte range")
        start = int(range_value[6:].split("-", 1)[0])
        if phase["name"] == "payload" and start not in phase["allowed_blocks"]:
            raise RangeReadError(f"blocked unplanned range before request: {range_value}")
        headers = dict(request.header_items())
        pinned = urllib.request.Request(request.full_url, headers=headers, method="GET")
        pinned.add_header("If-Match", f'"{OBJECT_ETAG}"')
        return urllib.request.urlopen(pinned, timeout=timeout)
    return opener


def write_result(path: Path, result: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(safe(result), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)


def run(receipt_path: Path, output_path: Path) -> int:
    receipt, _, receipt_file_sha256 = load_accepted_receipt(receipt_path)
    windows = receipt["station_windows"]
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
        "station_windows": {},
        "field_metadata": {},
        "chunk_plan": {},
        "raw_angle_windows": {},
        "range_receipts": [],
        "prohibited_inputs_used": [],
    }
    try:
        url = f"https://noaa-goes18.s3.amazonaws.com/{OBJECT_KEY}"
        remote = HTTPRangeFile(
            url,
            block_size=BLOCK_SIZE,
            byte_cap=MAX_NEW_RANGE_BYTES,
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
            for name, dataset in datasets.items():
                coord_index(dataset, int(windows["KATL"]["row"]), int(windows["KATL"]["column"]))
                result["field_metadata"][name] = {
                    "shape": list(dataset.shape),
                    "dtype": str(dataset.dtype),
                    "chunks": list(dataset.chunks) if dataset.chunks else None,
                    "compression": dataset.compression,
                    "storage_size_bytes": int(dataset.id.get_storage_size()),
                    "fill_value": safe(dataset.fillvalue),
                    "attributes": {str(k): safe(v) for k, v in dataset.attrs.items()},
                }
            planned_blocks: set[int] = set()
            for name, dataset in datasets.items():
                starts, chunks = selected_chunk_plan(dataset, windows)
                planned_blocks.update(starts)
                result["chunk_plan"][name] = chunks
            preflight_count = len(remote.range_receipts)
            preflight_blocks = {
                int(item["range"].removeprefix("bytes=").split("-", 1)[0])
                for item in remote.range_receipts
                if item.get("status") == 206 and item.get("range")
            }
            new_blocks = planned_blocks - preflight_blocks
            data_bytes = sum(min(BLOCK_SIZE, OBJECT_SIZE - start) for start in new_blocks)
            projected = remote.bytes_transferred + data_bytes
            result["preflight"] = {
                "metadata_request_count": preflight_count,
                "metadata_payload_bytes": remote.bytes_transferred,
                "planned_data_block_starts": sorted(new_blocks),
                "planned_data_payload_bytes": data_bytes,
                "projected_total_payload_bytes": projected,
                "hard_cap_bytes": MAX_NEW_RANGE_BYTES,
            }
            if projected > MAX_NEW_RANGE_BYTES:
                raise RangeReadError(f"precomputed ranges exceed cap: {projected}")
            phase["name"] = "payload"
            phase["allowed_blocks"] = planned_blocks | preflight_blocks
            raw_windows: dict[str, Any] = {}
            for station, window in windows.items():
                row, col = int(window["row"]), int(window["column"])
                raw_windows[station] = {
                    "row": row,
                    "column": col,
                    "raw_dsr_5x5": window["raw_dsr_5x5"],
                    "raw_dqf_5x5": window["raw_dqf_5x5"],
                    "angles": {},
                }
                for name, dataset in datasets.items():
                    values = np.asarray(dataset[windows_slice(dataset, row, col)])
                    if values.ndim == 3:
                        values = values[0]
                    if values.shape != (5, 5):
                        raise RangeReadError(f"{name} returned {values.shape} at {station}")
                    raw_windows[station]["angles"][name] = {
                        "raw_5x5": safe(values),
                        "fill_value": safe(dataset.fillvalue),
                    }
            result["raw_angle_windows"] = raw_windows
            result["status"] = "accepted_metadata_and_angle_windows"
        result["finished_at_utc"] = utc_now()
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
        result["finished_at_utc"] = utc_now()
    finally:
        if remote is not None:
            result["range_receipts"] = list(remote.range_receipts)
            result["range_payload_bytes"] = remote.bytes_transferred
            result["range_request_count"] = len(remote.range_receipts)
            remote.close()
        write_result(output_path, result)
    print(json.dumps({
        "status": result["status"],
        "error": result.get("error"),
        "range_payload_bytes": result.get("range_payload_bytes"),
        "range_request_count": result.get("range_request_count"),
        "preflight": result.get("preflight"),
        "output": str(output_path),
    }, indent=2))
    return 0 if result["status"] == "accepted_metadata_and_angle_windows" else 2


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", required=True, type=Path, help="task-34 accepted receipt JSON")
    parser.add_argument("--output", type=Path, default=ROOT / "data/raw" / EXPERIMENT_ID / "angle_receipt.json")
    args = parser.parse_args()
    return run(args.receipt, args.output)


if __name__ == "__main__":
    raise SystemExit(main())
