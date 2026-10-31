#!/usr/bin/env python3
"""Audit HTTP range reads for airport windows in one GOES-18 DSR NetCDF file."""

from __future__ import annotations

import hashlib
import json
import math
import tempfile
import time
import urllib.error
import urllib.request
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import h5py
import netCDF4
import numpy as np
from pyproj import CRS, Transformer


EXPERIMENT_ID = "goes18_dsr_window_read_feasibility_v1"
OBJECT_KEY = (
    "ABI-L2-DSRF/2026/303/18/"
    "OR_ABI-L2-DSRF-M6_G18_s20263031800211_e20263031809520_c20263031815439.nc"
)
BUCKET = "noaa-goes18"
URL = f"https://{BUCKET}.s3.amazonaws.com/{OBJECT_KEY}"
EXPECTED_SIZE = 36_702_988
EXPECTED_ETAG = "f689e53901c63f15da25ef878552e0a0"
EXPECTED_SHA256 = "a02fd0bc4c0c9ee26b600d94a10516888efaaf236fed944e0903db92108227a3"
BLOCK_SIZE = 65_536
MAX_RANGE_BYTES = 9_175_747
USER_AGENT = "Researcher 2/GOES18-DSR-window-range-feasibility"
STATION_CONFIGS = {
    "KATL": "configs/intraday_probability_panel_v3_katl.json",
    "KAUS": "configs/intraday_probability_panel_v3_kaus.json",
    "KBOS": "configs/intraday_probability_panel_v4_kbos.json",
    "KDEN": "configs/intraday_probability_panel_v4_kden.json",
    "KLAX": "configs/intraday_probability_panel_v2_pilot.json",
    "KMSY": "configs/intraday_probability_panel_v4_kmsy.json",
    "KPHX": "configs/intraday_probability_panel_v4_kphx.json",
    "KSEA": "configs/intraday_probability_panel_v3_ksea.json",
}
ROOT = Path(__file__).resolve().parents[2]
REPORT_DIR = ROOT / "reports" / "research" / EXPERIMENT_ID
REFERENCE_PATH = REPORT_DIR / "source_receipts" / "task32_full_object_reference.json"
PREDECLARATION_PATH = REPORT_DIR / "PREDECLARATION.md"
OUTPUT_PATH = REPORT_DIR / "source_receipts" / "real_range_window_smoke_20261031.json"


class RangeReadError(RuntimeError):
    """Raised when an HTTP range response cannot be trusted."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace(
        "+00:00", "Z"
    )


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def scalar(value: Any) -> Any:
    array = np.asarray(value)
    if array.size == 1:
        value = array.item()
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


class HTTPRangeFile:
    """Small cached, fail-closed, read-only HTTP byte-range file object."""

    def __init__(
        self,
        url: str,
        *,
        block_size: int = BLOCK_SIZE,
        byte_cap: int = MAX_RANGE_BYTES,
        urlopen_fn: Callable[..., Any] | None = None,
        timeout: float = 60,
    ) -> None:
        if block_size <= 0 or byte_cap < 0:
            raise ValueError("block_size must be positive and byte_cap nonnegative")
        self.url = url
        self.block_size = block_size
        self.byte_cap = byte_cap
        self.urlopen_fn = urlopen_fn or urllib.request.urlopen
        self.timeout = timeout
        self.position = 0
        self.closed = False
        self.cache: OrderedDict[int, bytes] = OrderedDict()
        self.max_cache_blocks = max(1, byte_cap // block_size + 1)
        self.range_receipts: list[dict[str, Any]] = []
        self.bytes_transferred = 0

        started = utc_now()
        request = urllib.request.Request(
            url, method="HEAD", headers={"User-Agent": USER_AGENT}
        )
        with self.urlopen_fn(request, timeout=timeout) as response:
            self.size = int(response.headers["Content-Length"])
            self.etag_header = response.headers.get("ETag")
            self.accept_ranges = response.headers.get("Accept-Ranges")
            self.head_receipt = {
                "status": int(response.status),
                "request_start_utc": started,
                "request_end_utc": utc_now(),
                "content_length": self.size,
                "etag": self.etag_header,
                "accept_ranges": self.accept_ranges,
            }
        if self.head_receipt["status"] != 200:
            raise RangeReadError(f"HEAD status was {self.head_receipt['status']}")
        if not self.etag_header:
            raise RangeReadError("HEAD response did not include an ETag")
        if self.accept_ranges != "bytes":
            raise RangeReadError(
                f"HEAD did not advertise byte ranges: {self.accept_ranges!r}"
            )

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def writable(self) -> bool:
        return False

    def tell(self) -> int:
        return self.position

    def seek(self, offset: int, whence: int = 0) -> int:
        if whence == 0:
            position = offset
        elif whence == 1:
            position = self.position + offset
        elif whence == 2:
            position = self.size + offset
        else:
            raise ValueError(f"invalid whence: {whence}")
        if position < 0:
            raise ValueError("negative seek position")
        self.position = position
        return position

    def read(self, size: int = -1) -> bytes:
        if self.closed:
            raise ValueError("I/O operation on closed range file")
        if size is None or size < 0:
            size = max(0, self.size - self.position)
        end = min(self.size, self.position + size)
        output = bytearray()
        while self.position < end:
            block_start = (self.position // self.block_size) * self.block_size
            block = self._get_block(block_start)
            within_block = self.position - block_start
            take = min(end - self.position, len(block) - within_block)
            if take <= 0:
                break
            output.extend(block[within_block : within_block + take])
            self.position += take
        return bytes(output)

    def readinto(self, buffer: bytearray | memoryview) -> int:
        data = self.read(len(buffer))
        buffer[: len(data)] = data
        return len(data)

    def flush(self) -> None:
        return None

    def close(self) -> None:
        self.closed = True

    def _get_block(self, start: int) -> bytes:
        if start in self.cache:
            block = self.cache.pop(start)
            self.cache[start] = block
            return block

        end = min(self.size - 1, start + self.block_size - 1)
        expected_bytes = end - start + 1
        if self.bytes_transferred + expected_bytes > self.byte_cap:
            raise RangeReadError(
                f"range byte cap reached before requesting bytes={start}-{end}"
            )

        request_start = utc_now()
        request = urllib.request.Request(
            self.url,
            headers={
                "Range": f"bytes={start}-{end}",
                "User-Agent": USER_AGENT,
            },
        )
        monotonic_start = time.monotonic()
        response_record: dict[str, Any] = {
            "range": f"bytes={start}-{end}",
            "request_start_utc": request_start,
        }
        try:
            with self.urlopen_fn(request, timeout=self.timeout) as response:
                data = response.read()
                status = int(response.status)
                content_range = response.headers.get("Content-Range")
                response_etag = response.headers.get("ETag")
                response_record.update(
                    {
                        "status": status,
                        "content_range": content_range,
                        "etag": response_etag,
                        "bytes_received": len(data),
                        "sha256": sha256_bytes(data),
                        "request_end_utc": utc_now(),
                        "elapsed_seconds": round(
                            time.monotonic() - monotonic_start, 6
                        ),
                    }
                )
        except Exception as exc:
            response_record.update(
                {
                    "request_end_utc": utc_now(),
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
            self.range_receipts.append(response_record)
            raise

        self.range_receipts.append(response_record)
        expected_content_range = f"bytes {start}-{end}/{self.size}"
        if status != 206:
            raise RangeReadError(f"range request returned HTTP {status}")
        if content_range != expected_content_range:
            raise RangeReadError(
                f"unexpected Content-Range {content_range!r}; "
                f"expected {expected_content_range!r}"
            )
        if response_etag != self.etag_header:
            raise RangeReadError("ETag changed between HEAD and range GET")
        if len(data) != expected_bytes:
            raise RangeReadError(
                f"range returned {len(data)} bytes; expected {expected_bytes}"
            )

        self.bytes_transferred += len(data)
        self.cache[start] = data
        while len(self.cache) > self.max_cache_blocks:
            self.cache.popitem(last=False)
        return data


def station_rows_and_columns(
    dataset: h5py.File, reference: dict[str, Any]
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    projection = {key: scalar(value) for key, value in dataset["goes_imager_projection"].attrs.items()}
    height = float(projection["perspective_point_height"])
    lon0 = float(projection["longitude_of_projection_origin"])
    semi_major = float(projection["semi_major_axis"])
    semi_minor = float(projection["semi_minor_axis"])
    sweep = str(projection.get("sweep_angle_axis", "x"))
    crs = CRS.from_proj4(
        f"+proj=geos +h={height} +lon_0={lon0} +sweep={sweep} "
        f"+a={semi_major} +b={semi_minor} +units=m +no_defs"
    )
    transformer = Transformer.from_crs("EPSG:4326", crs, always_xy=True)

    x_variable = dataset["x"]
    y_variable = dataset["y"]
    x_units = str(scalar(x_variable.attrs.get("units", "")))
    y_units = str(scalar(y_variable.attrs.get("units", "")))
    if x_units != "rad" or y_units != "rad":
        raise RangeReadError(f"unexpected GOES coordinate units: {x_units}, {y_units}")

    x_raw = np.asarray(x_variable[:], dtype=np.float64)
    y_raw = np.asarray(y_variable[:], dtype=np.float64)
    x = x_raw * float(scalar(x_variable.attrs.get("scale_factor", 1.0))) + float(
        scalar(x_variable.attrs.get("add_offset", 0.0))
    )
    y = y_raw * float(scalar(y_variable.attrs.get("scale_factor", 1.0))) + float(
        scalar(y_variable.attrs.get("add_offset", 0.0))
    )

    locations: dict[str, dict[str, Any]] = {}
    for station, config_relative in STATION_CONFIGS.items():
        config_path = ROOT / config_relative
        config_bytes = config_path.read_bytes()
        expected_config = reference["station_configs"][station]
        if sha256_bytes(config_bytes) != expected_config["sha256"]:
            raise RangeReadError(f"station config hash changed for {station}")
        config = json.loads(config_bytes)
        longitude = float(config["station_longitude"])
        latitude = float(config["station_latitude"])
        projected_x, projected_y = transformer.transform(longitude, latitude)
        column = int(np.nanargmin(np.abs(x - projected_x / height)))
        row = int(np.nanargmin(np.abs(y - projected_y / height)))
        if row < 2 or column < 2 or row + 2 >= len(y) or column + 2 >= len(x):
            raise RangeReadError(f"5x5 window is out of bounds for {station}")
        expected = reference["station_windows"][station]
        if row != int(expected["row"]) or column != int(expected["column"]):
            raise RangeReadError(
                f"{station} grid index mismatch: {(row, column)} != "
                f"{(expected['row'], expected['column'])}"
            )
        locations[station] = {
            "row": row,
            "column": column,
            "latitude": latitude,
            "longitude": longitude,
            "config_path": config_relative,
            "config_sha256": expected_config["sha256"],
        }

    coordinate_metadata = {
        "projection": projection,
        "x_units": x_units,
        "y_units": y_units,
        "x_dtype": str(x_variable.dtype),
        "y_dtype": str(y_variable.dtype),
        "x_scale_factor": float(scalar(x_variable.attrs.get("scale_factor", 1.0))),
        "x_add_offset": float(scalar(x_variable.attrs.get("add_offset", 0.0))),
        "y_scale_factor": float(scalar(y_variable.attrs.get("scale_factor", 1.0))),
        "y_add_offset": float(scalar(y_variable.attrs.get("add_offset", 0.0))),
        "x_shape": list(x.shape),
        "y_shape": list(y.shape),
    }
    return locations, coordinate_metadata


def fetch_full_reference(temp_path: Path) -> dict[str, Any]:
    started = utc_now()
    monotonic_start = time.monotonic()
    request = urllib.request.Request(URL, headers={"User-Agent": USER_AGENT})
    digest = hashlib.sha256()
    size = 0
    with urllib.request.urlopen(request, timeout=180) as response:
        if int(response.status) != 200:
            raise RangeReadError(f"full-reference GET returned HTTP {response.status}")
        etag = response.headers.get("ETag")
        if etag != f'"{EXPECTED_ETAG}"' and etag != EXPECTED_ETAG:
            raise RangeReadError(f"full-reference ETag mismatch: {etag!r}")
        with temp_path.open("wb") as output:
            while True:
                block = response.read(1024 * 1024)
                if not block:
                    break
                output.write(block)
                digest.update(block)
                size += len(block)
    sha256 = digest.hexdigest()
    result = {
        "status": 200,
        "request_start_utc": started,
        "request_end_utc": utc_now(),
        "elapsed_seconds": round(time.monotonic() - monotonic_start, 6),
        "etag": etag,
        "content_length_header": int(size),
        "bytes_received": size,
        "sha256": sha256,
    }
    if size != EXPECTED_SIZE:
        raise RangeReadError(f"full reference size mismatch: {size}")
    if sha256 != EXPECTED_SHA256:
        raise RangeReadError(f"full reference SHA-256 mismatch: {sha256}")
    return result


def read_full_windows(
    temp_path: Path, locations: dict[str, dict[str, Any]]
) -> dict[str, dict[str, list[list[int]]]]:
    windows: dict[str, dict[str, list[list[int]]]] = {}
    with netCDF4.Dataset(str(temp_path), "r") as dataset:
        if dataset.variables["DSR"].shape != (5424, 5424):
            raise RangeReadError("full reference DSR shape mismatch")
        if dataset.variables["DQF"].shape != (5424, 5424):
            raise RangeReadError("full reference DQF shape mismatch")
        dsr = dataset.variables["DSR"]
        dqf = dataset.variables["DQF"]
        dsr.set_auto_maskandscale(False)
        dqf.set_auto_maskandscale(False)
        for station, location in locations.items():
            row = location["row"]
            column = location["column"]
            selectors = (
                slice(row - 2, row + 3),
                slice(column - 2, column + 3),
            )
            windows[station] = {
                "raw_dsr_5x5": np.asarray(dsr[selectors], dtype=np.uint16)
                .astype(int)
                .tolist(),
                "raw_dqf_5x5": np.asarray(dqf[selectors], dtype=np.uint8)
                .astype(int)
                .tolist(),
            }
    return windows


def summarize_window(window: dict[str, Any], dsr_scale_factor: float) -> dict[str, Any]:
    raw_dsr = np.asarray(window["raw_dsr_5x5"], dtype=np.uint16)
    raw_dqf = np.asarray(window["raw_dqf_5x5"], dtype=np.uint8)
    packed = np.asarray(raw_dsr, dtype=np.float64)
    dsr_scale = dsr_scale_factor
    scaled = packed * dsr_scale
    counts = {
        str(int(value)): int(np.count_nonzero(raw_dqf == value))
        for value in np.unique(raw_dqf)
    }
    return {
        "center_dsr": float(scaled[2, 2]),
        "center_dqf": int(raw_dqf[2, 2]),
        "dqf_counts": counts,
        "min_dsr": float(np.min(scaled)),
        "max_dsr": float(np.max(scaled)),
        "median_dsr": float(np.median(scaled)),
        "valid_dqf_zero_pixels": int(np.count_nonzero(raw_dqf == 0)),
    }


def compare_windows(
    ranged: dict[str, dict[str, Any]],
    full: dict[str, dict[str, list[list[int]]]],
    reference: dict[str, Any],
    dsr_scale_factor: float,
) -> dict[str, dict[str, Any]]:
    results: dict[str, dict[str, Any]] = {}
    for station, window in ranged.items():
        full_window = full[station]
        dsr_equal = window["raw_dsr_5x5"] == full_window["raw_dsr_5x5"]
        dqf_equal = window["raw_dqf_5x5"] == full_window["raw_dqf_5x5"]
        summary = summarize_window(window, dsr_scale_factor)
        prior = reference["station_windows"][station]
        summary_equal = (
            summary["center_dqf"] == int(prior["center_quality_code"])
            and summary["dqf_counts"] == prior["quality_code_counts"]
            and math.isclose(
                summary["center_dsr"], float(prior["center_dsr"]), abs_tol=0.0001
            )
            and math.isclose(
                summary["min_dsr"], float(prior["window_min_dsr"]), abs_tol=0.0001
            )
            and math.isclose(
                summary["max_dsr"], float(prior["window_max_dsr"]), abs_tol=0.0001
            )
            and math.isclose(
                summary["median_dsr"],
                float(prior["window_median_dsr"]),
                abs_tol=0.0001,
            )
        )
        results[station] = {
            "row": window["row"],
            "column": window["column"],
            "row_column_matches_task32": (
                window["row"] == int(prior["row"])
                and window["column"] == int(prior["column"])
            ),
            "raw_dsr_exact_match": dsr_equal,
            "raw_dqf_exact_match": dqf_equal,
            "task32_summary_matches": summary_equal,
            "summary": summary,
            "range_raw_dsr_5x5": window["raw_dsr_5x5"],
            "range_raw_dqf_5x5": window["raw_dqf_5x5"],
        }
    return results


def write_receipt(receipt: dict[str, Any]) -> None:
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    if OUTPUT_PATH.exists():
        raise FileExistsError(f"refusing to overwrite {OUTPUT_PATH}")
    OUTPUT_PATH.write_text(
        json.dumps(receipt, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def run() -> int:
    if OUTPUT_PATH.exists():
        raise FileExistsError(f"refusing to overwrite {OUTPUT_PATH}")
    reference_bytes = REFERENCE_PATH.read_bytes()
    reference = json.loads(reference_bytes)
    reference_sha256 = sha256_bytes(reference_bytes)
    predeclaration_sha256 = sha256_bytes(PREDECLARATION_PATH.read_bytes())
    if reference["source_key"] != OBJECT_KEY:
        raise RangeReadError("task-32 reference object key mismatch")
    if int(reference["source_size_bytes"]) != EXPECTED_SIZE:
        raise RangeReadError("task-32 reference object size mismatch")
    if str(reference["source_etag"]).strip('"') != EXPECTED_ETAG:
        raise RangeReadError("task-32 reference ETag mismatch")
    if reference["source_payload_sha256"] != EXPECTED_SHA256:
        raise RangeReadError("task-32 reference payload hash mismatch")

    receipt: dict[str, Any] = {
        "schema_version": 1,
        "experiment_id": EXPERIMENT_ID,
        "researcher": "Researcher 2",
        "created_utc": utc_now(),
        "disclaimer": (
            "One historical archive object tests byte-range correctness and "
            "transfer volume only. It does not prove historical first-public "
            "availability, forecast skill, or market value."
        ),
        "predeclaration_sha256": predeclaration_sha256,
        "reference_artifact": {
            "path": str(REFERENCE_PATH.relative_to(ROOT)),
            "sha256": reference_sha256,
            "parent_receipt_sha256": reference["parent_receipt_sha256"],
            "parent_commit": reference["parent_commit"],
        },
        "source": {
            "bucket": BUCKET,
            "key": OBJECT_KEY,
            "url": URL,
            "expected_size_bytes": EXPECTED_SIZE,
            "expected_etag": EXPECTED_ETAG,
            "expected_payload_sha256": EXPECTED_SHA256,
        },
        "range_read": {
            "block_size_bytes": BLOCK_SIZE,
            "byte_cap": MAX_RANGE_BYTES,
            "range_bytes": 0,
            "range_fraction": None,
            "range_requests": [],
            "head_receipt": None,
        },
        "full_reference_get": None,
        "station_results": {},
        "producer": {
            "script_path": str(Path(__file__).resolve().relative_to(ROOT)),
            "script_sha256": sha256_bytes(Path(__file__).read_bytes()),
            "python_version": __import__("sys").version,
            "h5py_version": h5py.__version__,
            "netcdf4_version": netCDF4.__version__,
            "numpy_version": np.__version__,
        },
    }

    ranged_file: HTTPRangeFile | None = None
    ranged_windows: dict[str, dict[str, Any]] = {}
    locations: dict[str, dict[str, Any]] = {}
    hdf5_metadata: dict[str, Any] = {}
    try:
        ranged_file = HTTPRangeFile(URL)
        if ranged_file.size != EXPECTED_SIZE:
            raise RangeReadError(f'HEAD size mismatch: {ranged_file.size}')
        if str(ranged_file.etag_header).strip(chr(34)) != EXPECTED_ETAG:
            raise RangeReadError('HEAD ETag mismatch')
        receipt["range_read"]["head_receipt"] = ranged_file.head_receipt
        with h5py.File(ranged_file, "r") as dataset:
            locations, coordinate_metadata = station_rows_and_columns(
                dataset, reference
            )
            if dataset["DSR"].shape != (5424, 5424):
                raise RangeReadError("unexpected DSR shape")
            if dataset["DQF"].shape != dataset["DSR"].shape:
                raise RangeReadError("DQF shape does not match DSR")
            if dataset["DSR"].chunks != (24, 5424):
                raise RangeReadError("unexpected DSR chunk shape")
            if dataset["DQF"].chunks != (48, 5424):
                raise RangeReadError("unexpected DQF chunk shape")
            for station, location in locations.items():
                row = location["row"]
                column = location["column"]
                selectors = (
                    slice(row - 2, row + 3),
                    slice(column - 2, column + 3),
                )
                raw_dsr = np.asarray(dataset["DSR"][selectors], dtype=np.uint16)
                raw_dqf = np.asarray(dataset["DQF"][selectors], dtype=np.uint8)
                if raw_dsr.shape != (5, 5) or raw_dqf.shape != (5, 5):
                    raise RangeReadError(f"window shape mismatch for {station}")
                ranged_windows[station] = {
                    **location,
                    "raw_dsr_5x5": raw_dsr.astype(int).tolist(),
                    "raw_dqf_5x5": raw_dqf.astype(int).tolist(),
                }
            hdf5_metadata = {
                "dsr_shape": list(dataset["DSR"].shape),
                "dsr_dtype": str(dataset["DSR"].dtype),
                "dsr_chunks": list(dataset["DSR"].chunks),
                "dsr_compression": dataset["DSR"].compression,
                "dsr_compression_opts": dataset["DSR"].compression_opts,
                "dsr_scale_factor": float(scalar(dataset["DSR"].attrs["scale_factor"])),
                "dsr_add_offset": float(scalar(dataset["DSR"].attrs["add_offset"])),
                "dsr_fill_value": int(scalar(dataset["DSR"].attrs["_FillValue"])),
                "dqf_shape": list(dataset["DQF"].shape),
                "dqf_dtype": str(dataset["DQF"].dtype),
                "dqf_chunks": list(dataset["DQF"].chunks),
                "dqf_compression": dataset["DQF"].compression,
                "dqf_compression_opts": dataset["DQF"].compression_opts,
                "dqf_fill_value": int(scalar(dataset["DQF"].attrs["_FillValue"])),
                "coordinate_metadata": coordinate_metadata,
            }

        range_bytes = ranged_file.bytes_transferred
        range_pass = range_bytes <= MAX_RANGE_BYTES
        all_indices_match = all(
            location["row"] == int(reference["station_windows"][station]["row"])
            and location["column"]
            == int(reference["station_windows"][station]["column"])
            for station, location in locations.items()
        )
        receipt["range_read"].update(
            {
                "range_bytes": range_bytes,
                "range_fraction": range_bytes / EXPECTED_SIZE,
                "range_requests": ranged_file.range_receipts,
                "head_receipt": ranged_file.head_receipt,
                "all_requests_http_206_exact_range_stable_etag": all(
                    item.get("status") == 206
                    and item.get("content_range")
                    == "bytes "
                    + item["range"].removeprefix("bytes=")
                    + f"/{EXPECTED_SIZE}"
                    and item.get("etag") == ranged_file.etag_header
                    for item in ranged_file.range_receipts
                ),
            }
        )
        receipt["hdf5_metadata"] = hdf5_metadata
        if not range_pass or not all_indices_match:
            receipt["verdict"] = "NO_GO"
            receipt["reason"] = (
                "range transfer cap or station-index gate failed; "
                "full-reference GET was not attempted"
            )
            write_receipt(receipt)
            return 2

        with tempfile.TemporaryDirectory(prefix="goes18-dsr-range-") as temp_dir:
            temp_path = Path(temp_dir) / "reference.nc"
            full_get = fetch_full_reference(temp_path)
            full_windows = read_full_windows(temp_path, locations)
            comparisons = compare_windows(ranged_windows, full_windows, reference, hdf5_metadata["dsr_scale_factor"])
            receipt["full_reference_get"] = full_get
            receipt["station_results"] = comparisons

        range_integrity = bool(
            receipt["range_read"]["all_requests_http_206_exact_range_stable_etag"]
        )
        station_integrity = all(
            result["row_column_matches_task32"]
            and result["raw_dsr_exact_match"]
            and result["raw_dqf_exact_match"]
            and result["task32_summary_matches"]
            for result in receipt["station_results"].values()
        )
        receipt["verdict"] = (
            "PASS"
            if range_integrity
            and station_integrity
            and range_pass
            and all_indices_match
            else "NO_GO"
        )
        receipt["acceptance"] = {
            "range_status_gate": range_integrity,
            "exact_station_grid_gate": all_indices_match,
            "raw_dsr_dqf_parity_gate": station_integrity,
            "range_byte_fraction_gate": range_pass,
            "range_byte_threshold": MAX_RANGE_BYTES,
        }
    except Exception as exc:
        if ranged_file is not None:
            receipt["range_read"].update(
                {
                    "range_bytes": ranged_file.bytes_transferred,
                    "range_fraction": ranged_file.bytes_transferred / EXPECTED_SIZE,
                    "range_requests": ranged_file.range_receipts,
                    "head_receipt": ranged_file.head_receipt,
                }
            )
        receipt["verdict"] = "NO_GO"
        receipt["error"] = f"{type(exc).__name__}: {exc}"

    write_receipt(receipt)
    return 0 if receipt["verdict"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(run())
