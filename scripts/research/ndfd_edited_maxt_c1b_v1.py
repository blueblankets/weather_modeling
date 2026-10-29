"""Capture and audit the public NDFD Daytime Maximum GRIB2 stream.

The collector records raw source bytes and local first-receipt times only. It
does not create predictions, read labels, or access Kalshi data.
"""
from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes
import hashlib
import json
import math
import os
import re
import sys
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, time as datetime_time, timedelta, timezone
from pathlib import Path, PurePosixPath
from typing import Any
from zoneinfo import ZoneInfo

import requests

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs" / "ndfd_edited_maxt_c1b_v1.json"
LEDGER_VERSION = 1
PARSER_VERSION = "ndfd_maxt_rasterio_v1"
UTC = timezone.utc
S3_NS = "http://s3.amazonaws.com/doc/2006-03-01/"
FILE_FLAG = re.compile(rb"^\*{4}(\d{10})\*{4}\n")
WMO_HEADER = re.compile(rb"(YGUZ98)\s+(KWBN)\s+(\d{6})\r\r\n")


class SourceRequestError(RuntimeError):
    """A source request failed after its configured retry budget."""


class SourceIntegrityError(ValueError):
    """A source response disagreed with the listing metadata."""


class ObjectTerminalError(ValueError):
    """Object bytes failed frozen product or GRIB validation."""


class RawDataCapExceeded(RuntimeError):
    """The configured raw-data budget would be exceeded."""


class ParserDependencyError(RuntimeError):
    """A required local GRIB parsing dependency is unavailable."""


def utc_now() -> datetime:
    return datetime.now(UTC)


def iso_utc(value: datetime | None = None) -> str:
    value = value or utc_now()
    if value.tzinfo is None:
        raise ValueError("timestamps must be timezone-aware")
    return value.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError(f"timestamp is missing a UTC offset: {value}")
    return parsed.astimezone(UTC)


def fixed_lstd_utc_offset(timezone_name: str, year: int) -> timedelta:
    """Return the station's fixed local-standard-time offset from UTC.

    The frozen settlement day is measured in LST, not civil time. The target
    stations are U.S. zones; January and July samples distinguish their
    standard and daylight offsets for the session year.
    """
    zone = ZoneInfo(timezone_name)
    offsets = [
        datetime(year, month, 15, 12, tzinfo=zone).utcoffset()
        for month in (1, 7)
    ]
    if any(offset is None for offset in offsets):
        raise ValueError(f"cannot determine fixed LST offset for {timezone_name}")
    return min(offsets, key=lambda offset: offset.total_seconds())


def canonical_bytes(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")


def hash_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def entry_hash(entry: dict[str, Any]) -> str:
    content = dict(entry)
    content.pop("entry_hash", None)
    return hash_bytes(canonical_bytes(content))


def load_config(path: Path = DEFAULT_CONFIG) -> dict[str, Any]:
    config = json.loads(path.read_text(encoding="utf-8"))
    if config.get("schema_version") != 1:
        raise ValueError("unsupported NDFD config schema")
    source = config["source"]
    if (source.get("bucket"), source.get("object_prefix"), source.get("product_key_prefix")) != (
        "noaa-ndfd-pds", "wmo/maxt", "YGUZ98_KWBN_"
    ):
        raise ValueError("source does not match the frozen NDFD MaxT product identity")
    if set(config["stations"]) != set(config["station_timezones"]):
        raise ValueError("station coordinates and time zones differ")
    if len(config["stations"]) != 8:
        raise ValueError("the frozen C1+B target set must contain exactly eight stations")
    coordinate_hash = hash_bytes(canonical_bytes(config["stations"]))
    if coordinate_hash != config["station_identity"].get("station_coordinates_sha256"):
        raise ValueError("station coordinates do not match the frozen coordinate hash")
    if config["collection"]["max_concurrent_downloads"] != 1:
        raise ValueError("this collector is deliberately sequential")
    if int(config["collection"]["max_total_bytes"]) <= 0:
        raise ValueError("raw-data cap must be positive")
    return config


def resolve_path(config: dict[str, Any], field: str, repo_root: Path = ROOT) -> Path:
    value = Path(config["collection"][field])
    return value if value.is_absolute() else repo_root / value


def _xml_text(parent: ET.Element, name: str, required: bool = True) -> str | None:
    node = parent.find(f"{{{S3_NS}}}{name}")
    if node is None or node.text is None:
        if required:
            raise ValueError(f"S3 listing missing {name}")
        return None
    return node.text


def parse_listing_page(xml_bytes: bytes, expected_prefix: str, bucket: str) -> dict[str, Any]:
    root = ET.fromstring(xml_bytes)
    if _xml_text(root, "Name") != bucket:
        raise ValueError("S3 listing returned the wrong bucket")
    if _xml_text(root, "Prefix") != expected_prefix:
        raise ValueError("S3 listing returned the wrong prefix")
    objects: list[dict[str, Any]] = []
    for node in root.findall(f"{{{S3_NS}}}Contents"):
        key = _xml_text(node, "Key")
        if key is None or not key.startswith(expected_prefix):
            raise ValueError("S3 returned a key outside the requested prefix")
        size = int(_xml_text(node, "Size") or "0")
        etag = (_xml_text(node, "ETag") or "").strip('"')
        modified = _xml_text(node, "LastModified")
        if size <= 0 or not re.fullmatch(r"[0-9a-fA-F]{32,64}(?:-\d+)?", etag):
            raise ValueError(f"invalid size or ETag for {key}")
        objects.append({
            "key": key,
            "size": size,
            "etag": etag.lower(),
            "bucket_object_modified_utc": iso_utc(datetime.fromisoformat(modified.replace("Z", "+00:00"))),
        })
    truncated = (_xml_text(root, "IsTruncated") or "false").lower() == "true"
    token = _xml_text(root, "NextContinuationToken", required=False)
    if truncated and not token:
        raise ValueError("truncated S3 page has no continuation token")
    return {"objects": objects, "truncated": truncated, "continuation_token": token}


def parse_key_issue_time(key: str, product_key_prefix: str) -> datetime:
    basename = PurePosixPath(key).name
    match = re.fullmatch(re.escape(product_key_prefix) + r"(\d{12})", basename)
    if not match:
        raise ValueError(f"unexpected NDFD object name: {basename}")
    return datetime.strptime(match.group(1), "%Y%m%d%H%M").replace(tzinfo=UTC)


def parse_wmo_header(raw: bytes, key: str, product_key_prefix: str) -> dict[str, str]:
    flag = FILE_FLAG.match(raw)
    if not flag:
        raise ValueError("NDFD file-size flag is missing or malformed")
    declared_payload_bytes = int(flag.group(1))
    if declared_payload_bytes + len(flag.group(0)) != len(raw):
        raise ValueError("NDFD file-size flag does not match the downloaded object")
    header_match = WMO_HEADER.search(raw[len(flag.group(0)):len(flag.group(0)) + 80])
    if not header_match:
        raise ValueError("NDFD Daytime Maximum WMO super-header is missing")
    product, center, day_hhmm = (part.decode("ascii") for part in header_match.groups())
    issue_time = parse_key_issue_time(key, product_key_prefix)
    if product != "YGUZ98" or center != "KWBN":
        raise ValueError("object WMO header does not match the frozen NDFD product")
    if issue_time.strftime("%d%H%M") != day_hhmm:
        raise ValueError("object key time and WMO super-header time disagree")
    return {"product": product, "center": center, "issue_time_utc": iso_utc(issue_time)}


def _epoch_iso(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        return iso_utc(datetime.fromtimestamp(int(value), tz=UTC))
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"invalid GRIB epoch timestamp: {value}") from None


def parse_grib_file(path: Path, config: dict[str, Any], key: str) -> dict[str, Any]:
    """Read the actual GRIB bands and nearest native-grid cells for all targets."""
    try:
        import rasterio
        from pyproj import Geod, Transformer
    except ImportError as exc:
        raise ParserDependencyError("NDFD parsing requires the project optional dependencies: pip install -e .[ndfd]") from exc

    raw = path.read_bytes()
    wmo = parse_wmo_header(raw, key, config["source"]["product_key_prefix"])
    with rasterio.open(path, driver="GRIB") as dataset:
        if dataset.count < 1 or dataset.width < 1 or dataset.height < 1 or dataset.crs is None:
            raise ValueError("GRIB grid has no bands, dimensions, or projection")
        to_grid = Transformer.from_crs("EPSG:4326", dataset.crs, always_xy=True)
        to_lonlat = Transformer.from_crs(dataset.crs, "EPSG:4326", always_xy=True)
        geod = Geod(ellps="WGS84")
        grid_cells: dict[str, dict[str, Any]] = {}
        for station, coords in config["stations"].items():
            x, y = to_grid.transform(float(coords["lon"]), float(coords["lat"]))
            row, col = dataset.index(x, y)
            if not (0 <= row < dataset.height and 0 <= col < dataset.width):
                raise ValueError(f"{station} falls outside the NDFD grid")
            center_x, center_y = dataset.xy(row, col)
            center_lon, center_lat = to_lonlat.transform(center_x, center_y)
            distance_m = geod.inv(float(coords["lon"]), float(coords["lat"]), center_lon, center_lat)[2]
            if distance_m > 2_000:
                raise ValueError(f"{station} nearest NDFD cell is {distance_m:.1f} m away")
            grid_cells[station] = {
                "row": int(row),
                "col": int(col),
                "cell_center_distance_m": round(float(distance_m), 3),
            }

        bands: list[dict[str, Any]] = []
        station_bands: dict[str, list[dict[str, Any]]] = {station: [] for station in config["stations"]}
        grid_id_obj = {
            "width": dataset.width,
            "height": dataset.height,
            "crs_wkt": dataset.crs.to_wkt(),
            "transform": tuple(float(v) for v in dataset.transform),
        }
        grid_id = hash_bytes(canonical_bytes(grid_id_obj))
        for band in range(1, dataset.count + 1):
            tags = dataset.tags(band)
            if tags.get("GRIB_ELEMENT") not in {"MaxT", "TMAX"}:
                raise ValueError(f"band {band} is not a maximum-temperature field")
            if "PROD_STATUS=0(Operational)" not in tags.get("GRIB_IDS", ""):
                raise ValueError(f"band {band} is not marked operational")
            unit_raw = tags.get("GRIB_UNIT", "").strip().strip("[]").upper()
            if unit_raw not in {"C", "F", "K"}:
                raise ValueError(f"unsupported NDFD temperature unit {unit_raw!r}")
            array = dataset.read(band)
            band_summary = {
                "band": band,
                "element": tags["GRIB_ELEMENT"],
                "unit": unit_raw,
                "forecast_reference_time_utc": _epoch_iso(tags.get("GRIB_REF_TIME")),
                "valid_time_utc": _epoch_iso(tags.get("GRIB_VALID_TIME")),
                "forecast_seconds": int(tags["GRIB_FORECAST_SECONDS"]) if tags.get("GRIB_FORECAST_SECONDS") else None,
            }
            bands.append(band_summary)
            nodata = dataset.nodatavals[band - 1]
            for station, cell in grid_cells.items():
                value = float(array[cell["row"], cell["col"]])
                valid = math.isfinite(value) and (nodata is None or value != float(nodata))
                if not valid:
                    celsius = fahrenheit = None
                elif unit_raw == "C":
                    celsius, fahrenheit = value, value * 9.0 / 5.0 + 32.0
                elif unit_raw == "F":
                    fahrenheit, celsius = value, (value - 32.0) * 5.0 / 9.0
                else:
                    celsius, fahrenheit = value - 273.15, (value - 273.15) * 9.0 / 5.0 + 32.0
                station_bands[station].append({
                    **band_summary,
                    "max_temperature_c": None if celsius is None else round(celsius, 6),
                    "max_temperature_f": None if fahrenheit is None else round(fahrenheit, 6),
                })
        missing = [station for station, values in station_bands.items() if not any(v["max_temperature_f"] is not None for v in values)]
        if missing:
            raise ValueError(f"NDFD has no valid maximum-temperature value at: {', '.join(missing)}")
        return {
            "parser_version": PARSER_VERSION,
            "wmo": wmo,
            "grid": {
                "driver": dataset.driver,
                "width": dataset.width,
                "height": dataset.height,
                "grid_id_sha256": grid_id,
                "cells": grid_cells,
            },
            "bands": bands,
            "station_values": station_bands,
        }


class HashChainLedger:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.entries: list[dict[str, Any]] = []
        if path.exists():
            for line_number, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if not raw_line.strip():
                    continue
                entry = json.loads(raw_line)
                expected_sequence = len(self.entries)
                previous = self.entries[-1]["entry_hash"] if self.entries else None
                if entry.get("sequence") != expected_sequence or entry.get("previous_hash") != previous:
                    raise RuntimeError(f"ledger chain order failure at line {line_number}")
                if entry.get("entry_hash") != entry_hash(entry):
                    raise RuntimeError(f"ledger hash failure at line {line_number}")
                self.entries.append(entry)

    def append(self, payload: dict[str, Any]) -> dict[str, Any]:
        previous = self.entries[-1]["entry_hash"] if self.entries else None
        entry = {
            "sequence": len(self.entries),
            "previous_hash": previous,
            "timestamp_utc": iso_utc(),
            **payload,
        }
        entry["entry_hash"] = entry_hash(entry)
        with self.path.open("ab") as stream:
            stream.write(canonical_bytes(entry))
            stream.flush()
            os.fsync(stream.fileno())
        self.entries.append(entry)
        return entry


def _windows_process_info(pid: int) -> tuple[bool, str | None, int]:
    """Return process liveness, creation-time identity, and Win32 error code."""
    if os.name != "nt":
        return False, None, 0

    class FileTime(ctypes.Structure):
        _fields_ = [("low", ctypes.wintypes.DWORD), ("high", ctypes.wintypes.DWORD)]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = [ctypes.wintypes.DWORD, ctypes.wintypes.BOOL, ctypes.wintypes.DWORD]
    kernel32.OpenProcess.restype = ctypes.wintypes.HANDLE
    kernel32.GetExitCodeProcess.argtypes = [ctypes.wintypes.HANDLE, ctypes.POINTER(ctypes.wintypes.DWORD)]
    kernel32.GetExitCodeProcess.restype = ctypes.wintypes.BOOL
    kernel32.GetProcessTimes.argtypes = [
        ctypes.wintypes.HANDLE,
        ctypes.POINTER(FileTime),
        ctypes.POINTER(FileTime),
        ctypes.POINTER(FileTime),
        ctypes.POINTER(FileTime),
    ]
    kernel32.GetProcessTimes.restype = ctypes.wintypes.BOOL
    kernel32.CloseHandle.argtypes = [ctypes.wintypes.HANDLE]
    kernel32.CloseHandle.restype = ctypes.wintypes.BOOL

    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False, None, ctypes.get_last_error()
    try:
        exit_code = ctypes.wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
            return False, None, ctypes.get_last_error()
        if exit_code.value != 259:  # STILL_ACTIVE
            return False, None, 0
        created, exited, kernel, user = FileTime(), FileTime(), FileTime(), FileTime()
        if not kernel32.GetProcessTimes(handle, ctypes.byref(created), ctypes.byref(exited), ctypes.byref(kernel), ctypes.byref(user)):
            return True, None, ctypes.get_last_error()
        token = f"{created.high:08x}{created.low:08x}"
        return True, token, 0
    finally:
        kernel32.CloseHandle(handle)


def _windows_pid_exists(pid: int) -> bool | None:
    """Check the process table without opening another process handle."""
    if os.name != "nt":
        return None

    class ProcessEntry32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", ctypes.wintypes.DWORD),
            ("cntUsage", ctypes.wintypes.DWORD),
            ("th32ProcessID", ctypes.wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", ctypes.wintypes.DWORD),
            ("cntThreads", ctypes.wintypes.DWORD),
            ("th32ParentProcessID", ctypes.wintypes.DWORD),
            ("pcPriClassBase", ctypes.wintypes.LONG),
            ("dwFlags", ctypes.wintypes.DWORD),
            ("szExeFile", ctypes.wintypes.WCHAR * 260),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.argtypes = [ctypes.wintypes.DWORD, ctypes.wintypes.DWORD]
    kernel32.CreateToolhelp32Snapshot.restype = ctypes.wintypes.HANDLE
    kernel32.Process32FirstW.argtypes = [ctypes.wintypes.HANDLE, ctypes.POINTER(ProcessEntry32W)]
    kernel32.Process32FirstW.restype = ctypes.wintypes.BOOL
    kernel32.Process32NextW.argtypes = [ctypes.wintypes.HANDLE, ctypes.POINTER(ProcessEntry32W)]
    kernel32.Process32NextW.restype = ctypes.wintypes.BOOL
    kernel32.CloseHandle.argtypes = [ctypes.wintypes.HANDLE]
    kernel32.CloseHandle.restype = ctypes.wintypes.BOOL

    snapshot = kernel32.CreateToolhelp32Snapshot(0x00000002, 0)  # TH32CS_SNAPPROCESS
    if not snapshot or snapshot == ctypes.c_void_p(-1).value:
        return None
    try:
        entry = ProcessEntry32W()
        entry.dwSize = ctypes.sizeof(ProcessEntry32W)
        if not kernel32.Process32FirstW(snapshot, ctypes.byref(entry)):
            return None
        while True:
            if int(entry.th32ProcessID) == pid:
                return True
            if not kernel32.Process32NextW(snapshot, ctypes.byref(entry)):
                return False
    finally:
        kernel32.CloseHandle(snapshot)


def _windows_process_status(pid: int) -> tuple[bool, str | None]:
    """Return liveness and start identity, resolving stale process-table snapshots."""
    exists = _windows_pid_exists(pid)
    process_alive, token, error = _windows_process_info(pid)

    # A process can exit between the process-table snapshot and OpenProcess, or
    # a PID can be reused in that interval. Access denied alone must not revive a
    # PID the process table says is absent; confirm that ambiguous case once.
    if exists is False:
        if process_alive:
            exists = True
        elif error == 5:
            confirmed = _windows_pid_exists(pid)
            exists = confirmed

    if exists is None:
        return process_alive or error == 5, token
    return exists, token


def _pid_alive(pid: int) -> bool:
    if os.name == "nt":
        alive, _token = _windows_process_status(pid)
        return alive
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


class ProcessLock:
    def __init__(self, path: Path):
        self.path = path
        self.fd: int | None = None

    def __enter__(self) -> "ProcessLock":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                existing = json.loads(self.path.read_text(encoding="utf-8"))
                pid = int(existing["pid"])
            except (OSError, ValueError, KeyError, json.JSONDecodeError):
                raise RuntimeError(f"collector lock is unreadable; preserve and inspect {self.path}") from None
            if os.name == "nt":
                alive, live_token = _windows_process_status(pid)
                expected_token = existing.get("process_start_token")
                if alive and expected_token and live_token and expected_token != live_token:
                    alive = False
            else:
                alive = _pid_alive(pid)
                live_token = None
            if alive:
                raise RuntimeError(f"collector already running under process id {pid}")
            self.path.unlink()
            self.fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        process_start_token = _windows_process_info(os.getpid())[1] if os.name == "nt" else None
        payload = canonical_bytes({"pid": os.getpid(), "started_utc": iso_utc(), "process_start_token": process_start_token})
        os.write(self.fd, payload)
        os.fsync(self.fd)
        return self

    def __exit__(self, *_: Any) -> None:
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass


def _product_objects(items: list[dict[str, Any]], product_prefix: str) -> list[dict[str, Any]]:
    return sorted(
        (obj for obj in items if PurePosixPath(obj["key"]).name.startswith(product_prefix)),
        key=lambda obj: obj["key"],
    )


def _safe_relative_key(key: str, object_prefix: str) -> PurePosixPath:
    if not key.startswith(object_prefix + "/"):
        raise ValueError("object key outside configured source prefix")
    relative = PurePosixPath(key)
    if ".." in relative.parts or relative.is_absolute():
        raise ValueError("unsafe object key")
    return relative


class NdfdCollector:
    def __init__(
        self,
        config: dict[str, Any],
        repo_root: Path = ROOT,
        session: Any | None = None,
        config_path: Path = DEFAULT_CONFIG,
    ):
        self.config = config
        self.repo_root = repo_root
        self.config_path = config_path
        self.source = config["source"]
        self.collection = config["collection"]
        self.raw_root = resolve_path(config, "raw_root", repo_root)
        self.ledger = HashChainLedger(resolve_path(config, "ledger_path", repo_root))
        self.lock_path = resolve_path(config, "lock_path", repo_root)
        self.session = session or requests.Session()
        self._objects = [entry for entry in self.ledger.entries if entry.get("entry_type") in {"OBJECT_READY", "OBJECT_REPAIRED"}]
        self._ready_by_key: dict[str, dict[str, Any]] = {}
        self._terminal_by_key: dict[str, tuple[str, str]] = {}
        for entry in self._objects:
            self._ready_by_key[entry["key"]] = entry
        self._discovered: dict[str, dict[str, Any]] = {}
        self._seen_by_date: dict[str, set[str]] = {}
        for entry in self.ledger.entries:
            if entry.get("entry_type") == "POLL":
                day = entry["utc_date"]
                for obj in entry.get("new_objects", []):
                    self._discovered[obj["key"]] = obj
                    self._seen_by_date.setdefault(day, set()).add(obj["key"])
            elif entry.get("entry_type") == "DATE_FINALIZED":
                self._seen_by_date.setdefault(entry["utc_date"], set()).update(entry.get("listed_keys", []))
            elif entry.get("entry_type") == "OBJECT_TERMINAL_FAILURE":
                self._terminal_by_key[entry["key"]] = (entry["etag"], entry.get("parser_version", ""))

    def _request(self, method: str, url: str, *, params: dict[str, str] | None = None, attempts: int | None = None) -> tuple[Any, str, str, int]:
        maximum = int(attempts or self.collection["max_retries"])
        last_error: Exception | None = None
        for attempt in range(maximum):
            started = iso_utc()
            try:
                response = self.session.request(method, url, params=params, timeout=(15, 120))
                received = iso_utc()
                status = int(response.status_code)
                if status == 429 or status >= 500:
                    raise requests.HTTPError(f"retryable HTTP {status}", response=response)
                response.raise_for_status()
                return response, started, received, attempt
            except (requests.RequestException, TimeoutError, OSError) as exc:
                last_error = exc
                retryable = not isinstance(exc, requests.HTTPError) or exc.response is None or exc.response.status_code == 429 or exc.response.status_code >= 500
                if not retryable or attempt + 1 >= maximum:
                    break
                time.sleep(min(2**attempt, 30))
        raise SourceRequestError(f"source request failed after {maximum} attempts: {last_error}") from last_error

    def list_prefix(self, prefix: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        objects: list[dict[str, Any]] = []
        requests_meta: list[dict[str, Any]] = []
        token: str | None = None
        while True:
            params = {"list-type": "2", "prefix": prefix}
            if token:
                params["continuation-token"] = token
            response, started, received, retries = self._request("GET", self.source["base_url"] + "/", params=params)
            page = parse_listing_page(response.content, prefix, self.source["bucket"])
            objects.extend(page["objects"])
            requests_meta.append({
                "request_started_utc": started,
                "response_received_utc": received,
                "http_status": int(response.status_code),
                "retry_count": retries,
                "response_bytes": len(response.content),
            })
            if not page["truncated"]:
                break
            token = page["continuation_token"]
        return objects, requests_meta

    def _object_path(self, key: str) -> Path:
        relative = _safe_relative_key(key, self.source["object_prefix"])
        path = self.raw_root / relative
        return path.with_name(path.name + ".grb2")

    def _local_is_verified(self, obj: dict[str, Any]) -> bool:
        entry = self._ready_by_key.get(obj["key"])
        if not entry:
            return False
        path = self.repo_root / entry["raw_path"]
        if not path.is_file() or path.stat().st_size != int(obj["size"]):
            return False
        if obj["etag"] != entry["etag"] or hash_file(path) != entry["sha256"]:
            return False
        return True

    def _download_payload(self, obj: dict[str, Any]) -> tuple[bytes, dict[str, Any]]:
        url = self.source["base_url"].rstrip("/") + "/" + requests.utils.quote(obj["key"], safe="/")
        response, started, received, retries = self._request("GET", url)
        response_etag = response.headers.get("ETag", "").strip('"').lower()
        if response_etag != obj["etag"]:
            raise SourceIntegrityError("download ETag differs from the listing ETag")
        payload = response.content
        if len(payload) != int(obj["size"]):
            raise SourceIntegrityError("download size differs from the listing size")
        return payload, {
            "download_started_utc": started,
            "download_received_utc": received,
            "download_retry_count": retries,
            "http_status": int(response.status_code),
        }

    def _persist_verified(self, obj: dict[str, Any], payload: bytes) -> tuple[Path, str]:
        path = self._object_path(obj["key"])
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(path.name + ".part")
        digest = hash_bytes(payload)
        with temp.open("wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        if temp.stat().st_size != int(obj["size"]) or hash_file(temp) != digest:
            temp.unlink(missing_ok=True)
            raise RuntimeError("temporary object failed size/SHA verification")
        os.replace(temp, path)
        return path, digest

    def _current_raw_bytes(self) -> int:
        return sum(path.stat().st_size for path in self.raw_root.rglob("*.grb2")) if self.raw_root.exists() else 0

    def _capture_object(self, obj: dict[str, Any], list_meta: dict[str, Any], prior_ready: bool) -> bool:
        if self._local_is_verified(obj):
            return False
        if self._terminal_by_key.get(obj["key"]) == (obj["etag"], PARSER_VERSION):
            return False
        if self._current_raw_bytes() + int(obj["size"]) > int(self.collection["max_total_bytes"]):
            self.ledger.append({"entry_type": "CAP_REACHED", "key": obj["key"], "limit_bytes": int(self.collection["max_total_bytes"])})
            raise RawDataCapExceeded("configured raw data cap would be exceeded")
        try:
            payload, request_meta = self._download_payload(obj)
            path, digest = self._persist_verified(obj, payload)
            try:
                parsed = parse_grib_file(path, self.config, obj["key"])
            except ParserDependencyError:
                raise
            except Exception as exc:
                terminal = ObjectTerminalError(f"GRIB/product validation failed: {type(exc).__name__}: {exc}")
                terminal.raw_path = path.relative_to(self.repo_root).as_posix()
                terminal.sha256 = digest
                terminal.request = request_meta
                raise terminal from exc
            event = {
                "entry_type": "OBJECT_REPAIRED" if prior_ready else "OBJECT_READY",
                "key": obj["key"],
                "etag": obj["etag"],
                "bucket_object_modified_utc": obj["bucket_object_modified_utc"],
                "bytes": int(obj["size"]),
                "sha256": digest,
                "raw_path": path.relative_to(self.repo_root).as_posix(),
                "list_request_started_utc": list_meta["request_started_utc"],
                "list_response_received_utc": list_meta["response_received_utc"],
                "source_receipt_utc": request_meta["download_received_utc"],
                "parser_completed_utc": iso_utc(),
                "request": request_meta,
                "parsed": parsed,
            }
            self.ledger.append(event)
            self._ready_by_key[obj["key"]] = event
            self._objects.append(event)
            return True
        except RawDataCapExceeded:
            raise
        except ParserDependencyError:
            raise
        except ObjectTerminalError as exc:
            self._terminal_by_key[obj["key"]] = (obj["etag"], PARSER_VERSION)
            self.ledger.append({
                "entry_type": "OBJECT_TERMINAL_FAILURE",
                "key": obj["key"],
                "etag": obj["etag"],
                "bytes_expected": int(obj["size"]),
                "raw_path": getattr(exc, "raw_path", None),
                "sha256": getattr(exc, "sha256", None),
                "source_receipt_utc": getattr(exc, "request", {}).get("download_received_utc"),
                "error": f"{type(exc).__name__}: {exc}"[:1000],
                "repair_attempt": bool(prior_ready),
                "parser_version": PARSER_VERSION,
            })
            raise
        except Exception as exc:
            self.ledger.append({
                "entry_type": "OBJECT_RETRYABLE_FAILURE",
                "key": obj["key"],
                "etag": obj["etag"],
                "bytes_expected": int(obj["size"]),
                "error": f"{type(exc).__name__}: {exc}"[:1000],
                "repair_attempt": bool(prior_ready),
            })
            raise

    def _finalize_previous_dates(self, current_date: date) -> None:
        session_start = next((e for e in self.ledger.entries if e.get("entry_type") == "SESSION_START"), None)
        if not session_start:
            return
        first_date = date.fromisoformat(session_start["capture_start_utc_date"])
        last_poll_date = max(
            (date.fromisoformat(e["utc_date"]) for e in self.ledger.entries if e.get("entry_type") == "POLL"),
            default=current_date - timedelta(days=1),
        )
        finalized = {e["utc_date"] for e in self.ledger.entries if e.get("entry_type") == "DATE_FINALIZED"}
        last_to_finalize = min(current_date - timedelta(days=1), last_poll_date)
        day = first_date
        while day <= last_to_finalize:
            day_key = day.isoformat()
            if day_key not in finalized:
                prefix = f"{self.source['object_prefix']}/{day:%Y/%m/%d}/"
                try:
                    items, metas = self.list_prefix(prefix)
                    products = _product_objects(items, self.source["product_key_prefix"])
                    listed = {obj["key"]: obj for obj in products}
                    ready = {
                        key for key, entry in self._ready_by_key.items()
                        if "/".join(PurePosixPath(key).parts[2:5]) == day.strftime("%Y/%m/%d")
                        and key in listed and entry.get("etag") == listed[key]["etag"]
                    }
                    self.ledger.append({
                        "entry_type": "DATE_FINALIZED",
                        "utc_date": day_key,
                        "audit_requests": metas,
                        "listed_keys": sorted(listed),
                        "ready_keys": sorted(ready),
                        "missed_asof_keys": sorted(set(listed) - ready),
                        "collection_rule": "late retrieval after UTC date close is not first-capture evidence for prior decision times",
                    })
                except Exception as exc:
                    self.ledger.append({"entry_type": "DATE_AUDIT_RETRYABLE_FAILURE", "utc_date": day_key, "error": str(exc)[:1000]})
            day += timedelta(days=1)

    def ensure_session(self, now: datetime | None = None) -> dict[str, Any]:
        existing = next((e for e in self.ledger.entries if e.get("entry_type") == "SESSION_START"), None)
        if existing:
            return existing
        now = (now or utc_now()).astimezone(UTC)
        lst_offsets = {
            station: fixed_lstd_utc_offset(timezone_name, now.year)
            for station, timezone_name in self.config["station_timezones"].items()
        }
        first_dates: list[date] = []
        for offset in lst_offsets.values():
            local = (now + offset).replace(tzinfo=None)
            local_midnight = local.time() == datetime_time.min
            first_dates.append(local.date() if local_midnight else local.date() + timedelta(days=1))
        first_complete = max(first_dates)
        last_date = first_complete + timedelta(days=74)
        stop_times = [
            datetime.combine(last_date + timedelta(days=1), datetime_time.min, UTC) - offset
            for offset in lst_offsets.values()
        ]
        end = max(stop_times)
        return self.ledger.append({
            "entry_type": "SESSION_START",
            "config_sha256": hash_file(self.config_path) if self.config_path.is_file() else hash_bytes(canonical_bytes(self.config)),
            "station_graph_source_commit": self.config["station_identity"]["source_commit"],
            "station_graph_sha256": self.config["station_identity"]["source_sha256"],
            "station_coordinates_sha256": self.config["station_identity"]["station_coordinates_sha256"],
            "ledger_version": LEDGER_VERSION,
            "start_utc": iso_utc(now),
            "capture_start_utc_date": now.date().isoformat(),
            "first_complete_event_local_date": first_complete.isoformat(),
            "last_complete_event_local_date": last_date.isoformat(),
            "planned_end_utc": iso_utc(end),
            "target_complete_dates": 75,
            "target_stations": sorted(self.config["stations"]),
            "station_lstd_utc_offsets_hours": {
                station: int(offset.total_seconds() // 3600)
                for station, offset in sorted(lst_offsets.items())
            },
            "run_mode": "prospective_source_capture_only",
            "labels_or_market_data_read": False,
        })

    def poll_once(self, now: datetime | None = None) -> dict[str, Any]:
        now = (now or utc_now()).astimezone(UTC)
        session_start = self.ensure_session(now)
        current_date = now.date()
        self._finalize_previous_dates(current_date)
        prefix = f"{self.source['object_prefix']}/{current_date:%Y/%m/%d}/"
        items, request_meta = self.list_prefix(prefix)
        products = _product_objects(items, self.source["product_key_prefix"])
        date_key = current_date.isoformat()
        known_keys = self._seen_by_date.setdefault(date_key, set())
        new_objects = [obj for obj in products if obj["key"] not in known_keys]
        for obj in new_objects:
            known_keys.add(obj["key"])
            self._discovered[obj["key"]] = obj
        first_meta = request_meta[0]
        self.ledger.append({
            "entry_type": "POLL",
            "utc_date": date_key,
            "prefix": prefix,
            "request_started_utc": first_meta["request_started_utc"],
            "response_received_utc": request_meta[-1]["response_received_utc"],
            "page_requests": request_meta,
            "product_key_count": len(products),
            "new_objects": new_objects,
            "start_utc": session_start["start_utc"],
        })
        ready_count = 0
        failures: list[dict[str, str]] = []
        list_meta_by_key = {obj["key"]: first_meta for obj in products}
        for obj in products:
            prior = obj["key"] in self._ready_by_key
            try:
                if self._capture_object(obj, list_meta_by_key[obj["key"]], prior):
                    ready_count += 1
                    time.sleep(float(self.collection["object_gap_seconds"]))
            except RawDataCapExceeded:
                raise
            except ParserDependencyError:
                raise
            except Exception as exc:
                failures.append({"key": obj["key"], "error": f"{type(exc).__name__}: {exc}"[:400]})
        return {
            "utc_date": date_key,
            "listed_product_keys": len(products),
            "newly_discovered_keys": len(new_objects),
            "newly_ready_objects": ready_count,
            "failures": failures,
            "local_receipt_basis": "S3 GET response receipt time recorded by this collector; bucket LastModified is archival metadata only",
        }

    def run(self, once: bool = False) -> int:
        with ProcessLock(self.lock_path):
            session_start = self.ensure_session()
            stop_at = parse_utc(session_start["planned_end_utc"])
            poll_seconds = int(self.collection["poll_interval_seconds"])
            while True:
                now = utc_now()
                if now >= stop_at:
                    self.ledger.append({"entry_type": "SESSION_END", "ended_utc": iso_utc(now), "planned_end_reached": True})
                    break
                try:
                    print(json.dumps(self.poll_once(now), sort_keys=True), flush=True)
                except RawDataCapExceeded as exc:
                    self.ledger.append({"entry_type": "SESSION_END", "ended_utc": iso_utc(), "status": "raw_cap_reached", "error": str(exc)})
                    print(f"collector stopped: {exc}", file=sys.stderr, flush=True)
                    return 2
                except ParserDependencyError as exc:
                    self.ledger.append({"entry_type": "SESSION_END", "ended_utc": iso_utc(), "status": "parser_dependency_missing", "error": str(exc)})
                    print(f"collector stopped: {exc}", file=sys.stderr, flush=True)
                    return 2
                except Exception as exc:
                    self.ledger.append({"entry_type": "POLL_RETRYABLE_FAILURE", "at_utc": iso_utc(), "error": f"{type(exc).__name__}: {exc}"[:1000]})
                    print(f"poll failed: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
                if once:
                    return 0
                remaining = max(0.0, (stop_at - utc_now()).total_seconds())
                time.sleep(min(float(poll_seconds), remaining))
        return 0


def audit(config: dict[str, Any], repo_root: Path = ROOT, reparse: bool = True) -> dict[str, Any]:
    ledger_path = resolve_path(config, "ledger_path", repo_root)
    ledger = HashChainLedger(ledger_path)
    latest: dict[str, dict[str, Any]] = {}
    for entry in ledger.entries:
        if entry.get("entry_type") in {"OBJECT_READY", "OBJECT_REPAIRED"}:
            latest[entry["key"]] = entry
    checked = 0
    reparsed_verified = 0
    bytes_total = 0
    by_date: dict[str, dict[str, Any]] = {}
    for key, entry in sorted(latest.items()):
        path = repo_root / entry["raw_path"]
        if not path.is_file() or path.stat().st_size != int(entry["bytes"]):
            raise RuntimeError(f"missing or wrong-size raw object: {key}")
        digest = hash_file(path)
        if digest != entry["sha256"]:
            raise RuntimeError(f"raw object hash mismatch: {key}")
        if reparse:
            parsed = parse_grib_file(path, config, key)
            if parsed["grid"]["grid_id_sha256"] != entry["parsed"]["grid"]["grid_id_sha256"]:
                raise RuntimeError(f"grid identity changed on reparse: {key}")
            recorded_parsed = entry.get("parsed")
            if not isinstance(recorded_parsed, dict):
                raise RuntimeError(f"captured parser output missing from ledger: {key}")
            if canonical_bytes(parsed) != canonical_bytes(recorded_parsed):
                expected = hash_bytes(canonical_bytes(recorded_parsed))
                actual = hash_bytes(canonical_bytes(parsed))
                raise RuntimeError(
                    f"parsed payload changed on reparse: {key} "
                    f"(captured={expected}, reparsed={actual})"
                )
            reparsed_verified += 1
        day = "/".join(PurePosixPath(key).parts[2:5])
        cell = by_date.setdefault(day, {"object_count": 0, "bytes": 0, "keys": []})
        cell["object_count"] += 1
        cell["bytes"] += int(entry["bytes"])
        cell["keys"].append(key)
        checked += 1
        bytes_total += int(entry["bytes"])
    finalized = [entry for entry in ledger.entries if entry.get("entry_type") == "DATE_FINALIZED"]
    return {
        "schema_version": 1,
        "status": "PASS",
        "ledger_path": ledger_path.as_posix(),
        "ledger_entries": len(ledger.entries),
        "ledger_tail_sha256": ledger.entries[-1]["entry_hash"] if ledger.entries else None,
        "unique_verified_objects": checked,
        "verified_bytes": bytes_total,
        "audit_mode": "full_parser_reparse" if reparse else "hash_only",
        "reparsed_verified_objects": reparsed_verified,
        "date_coverage": by_date,
        "finalized_utc_dates": len(finalized),
        "missed_asof_key_count": sum(len(entry.get("missed_asof_keys", [])) for entry in finalized),
        "labels_or_market_data_read": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Capture/audit public NDFD Daytime Maximum GRIB objects")
    parser.add_argument("command", choices=["once", "run", "audit", "parse-sample"])
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--input", type=Path, help="GRIB source file for parse-sample")
    parser.add_argument("--no-reparse", action="store_true", help="hash-only integrity audit")
    args = parser.parse_args(argv)
    config = load_config(args.config)
    if args.command == "parse-sample":
        if not args.input:
            parser.error("parse-sample requires --input")
        key = "wmo/maxt/2026/10/28/YGUZ98_KWBN_202610282346"
        print(json.dumps(parse_grib_file(args.input, config, key), indent=2, sort_keys=True))
        return 0
    if args.command == "audit":
        print(json.dumps(audit(config, reparse=not args.no_reparse), indent=2, sort_keys=True))
        return 0
    return NdfdCollector(config, config_path=args.config).run(once=args.command == "once")


if __name__ == "__main__":
    raise SystemExit(main())
