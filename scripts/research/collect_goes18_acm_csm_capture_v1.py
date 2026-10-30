"""Capture public GOES-18 CONUS Clear Sky Mask objects with local GET receipts.

This collector preserves source bytes and provenance.  It does not construct a
forecast feature, join a settlement label, score a model, or inspect a market.
S3 LastModified is retained as source metadata; only the local completed GET
time is a proven time at which this collector possessed an object.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import re
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import quote

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = ROOT / "data/raw/goes18_acm_csm_prospective_capture_v1"
BUCKET_URL = "https://noaa-goes18.s3.amazonaws.com"
PRODUCT_PREFIX = "ABI-L2-ACMC"
DEFAULT_END_UTC = "2026-11-13T08:00:00Z"
DEFAULT_MAX_BYTES = 20_000_000_000
LIST_TIMEOUT_SECONDS = 30
GET_TIMEOUT_SECONDS = 90
RETRYABLE_HTTP = {408, 425, 429, 500, 502, 503, 504}
OBJECT_RE = re.compile(
    r"^OR_ABI-L2-ACMC-M6_G18_s(?P<start>\d{14})_e(?P<end>\d{14})_"
    r"c(?P<created>\d{14})\.nc$"
)
SCHEMA_VERSION = 1


class CaptureError(RuntimeError):
    """A collector failure with an explicit ledger status."""

    def __init__(self, status: str, reason: str) -> None:
        super().__init__(reason)
        if status not in {"missing", "retryable", "terminal"}:
            raise ValueError(f"unsupported capture status: {status}")
        self.status = status
        self.reason = reason


@dataclass(frozen=True)
class ListedObject:
    key: str
    size_bytes: int
    etag: str
    last_modified_utc: str
    listed_at_utc: str

    @property
    def filename(self) -> str:
        return self.key.rsplit("/", 1)[-1]


def iso_utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace(
        "+00:00", "Z"
    )


def parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("UTC timestamps must include an offset")
    return parsed.astimezone(timezone.utc)


def parse_key_times(key: str) -> tuple[datetime, datetime, datetime]:
    """Decode NOAA YYYYJJJHHMMSSd timestamps from an ABI object key."""
    match = OBJECT_RE.fullmatch(key.rsplit("/", 1)[-1])
    if not match:
        raise CaptureError("terminal", "object_key_filename_not_g18_acm_m6")

    def decode(value: str) -> datetime:
        year = int(value[0:4])
        day_of_year = int(value[4:7])
        hour = int(value[7:9])
        minute = int(value[9:11])
        second = int(value[11:13])
        tenth = int(value[13])
        if not 1 <= day_of_year <= (366 if is_leap_year(year) else 365):
            raise CaptureError("terminal", "object_key_day_of_year_invalid")
        try:
            beginning = datetime(year, 1, 1, tzinfo=timezone.utc)
            return beginning + timedelta(
                days=day_of_year - 1,
                hours=hour,
                minutes=minute,
                seconds=second,
                milliseconds=tenth * 100,
            )
        except ValueError as exc:
            raise CaptureError("terminal", "object_key_timestamp_invalid") from exc

    return tuple(decode(match.group(name)) for name in ("start", "end", "created"))  # type: ignore[return-value]


def is_leap_year(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json_atomic(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False
    ) as handle:
        temporary = Path(handle.name)
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def append_jsonl(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(serialized + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def read_ledger(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    records: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise CaptureError("terminal", f"ledger_json_invalid_line_{line_number}") from exc
            if not isinstance(record, dict):
                raise CaptureError("terminal", f"ledger_record_not_object_line_{line_number}")
            records.append(record)
    return records


@contextlib.contextmanager
def collector_lock(path: Path) -> Iterator[None]:
    """Hold a cross-process lock while using one output directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+b")
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                handle.write(b"\0")
                handle.flush()
            handle.seek(0)
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise CaptureError("terminal", "output_directory_already_locked") from exc
        else:
            import fcntl

            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise CaptureError("terminal", "output_directory_already_locked") from exc
        handle.seek(0)
        handle.truncate()
        handle.write(str(os.getpid()).encode("ascii"))
        handle.flush()
        yield
    finally:
        if os.name == "nt":
            import msvcrt

            try:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
        else:
            import fcntl

            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
        handle.close()


def build_session() -> requests.Session:
    retry = Retry(
        total=5,
        connect=5,
        read=5,
        status=5,
        backoff_factor=0.8,
        status_forcelist=tuple(sorted(RETRYABLE_HTTP)),
        allowed_methods=frozenset({"GET"}),
        respect_retry_after_header=True,
        raise_on_status=False,
    )
    session = requests.Session()
    session.mount("https://", HTTPAdapter(max_retries=retry))
    session.headers.update(
        {"User-Agent": "weather-market-research/goes18-acm-capture-v1", "Accept-Encoding": "identity"}
    )
    return session


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def list_prefix(session: requests.Session, prefix: str) -> list[ListedObject]:
    objects: list[ListedObject] = []
    token: str | None = None
    while True:
        params: dict[str, str] = {"list-type": "2", "prefix": prefix}
        if token:
            params["continuation-token"] = token
        try:
            response = session.get(BUCKET_URL, params=params, timeout=LIST_TIMEOUT_SECONDS)
        except requests.RequestException as exc:
            raise CaptureError("retryable", f"s3_listing_request_failed:{type(exc).__name__}") from exc
        listed_at = iso_utc(datetime.now(timezone.utc))
        if response.status_code in RETRYABLE_HTTP:
            raise CaptureError("retryable", f"s3_listing_http_{response.status_code}")
        if response.status_code != 200:
            raise CaptureError("terminal", f"s3_listing_http_{response.status_code}")
        try:
            root = ET.fromstring(response.content)
        except ET.ParseError as exc:
            raise CaptureError("retryable", "s3_listing_xml_parse_failed") from exc
        values: dict[str, str] = {}
        is_truncated = False
        for node in root.iter():
            name = local_name(node.tag)
            if name == "Contents":
                row: dict[str, str] = {}
                for child in node:
                    row[local_name(child.tag)] = child.text or ""
                key = row.get("Key", "")
                filename = key.rsplit("/", 1)[-1]
                if not OBJECT_RE.fullmatch(filename):
                    continue
                try:
                    size = int(row["Size"])
                    modified = parse_utc(row["LastModified"])
                except (KeyError, ValueError) as exc:
                    raise CaptureError("retryable", "s3_listing_object_identity_invalid") from exc
                if size <= 0:
                    raise CaptureError("retryable", "s3_listing_object_empty")
                objects.append(
                    ListedObject(
                        key=key,
                        size_bytes=size,
                        etag=row.get("ETag", "").strip(),
                        last_modified_utc=iso_utc(modified),
                        listed_at_utc=listed_at,
                    )
                )
            elif name == "IsTruncated":
                is_truncated = (node.text or "").strip().lower() == "true"
            elif name == "NextContinuationToken":
                values[name] = node.text or ""
        if not is_truncated:
            return objects
        token = values.get("NextContinuationToken")
        if not token:
            raise CaptureError("retryable", "truncated_s3_listing_missing_token")


def hour_prefix(value: datetime) -> str:
    return f"{PRODUCT_PREFIX}/{value:%Y}/{value.timetuple().tm_yday:03d}/{value:%H}/"


def prefixes_for_catchup(
    through: datetime,
    scan_floor: datetime,
    last_successful_listing: datetime | None,
) -> list[str]:
    # The one-hour overlap covers a failed/partial listing cycle at the edge.
    # With no prior successful listing, walk from the manifest's scan floor so
    # a restart after a long outage can recover all still-retained source files.
    first = (
        max(scan_floor, last_successful_listing - timedelta(hours=1))
        if last_successful_listing
        else scan_floor
    )
    first_hour = first.replace(minute=0, second=0, microsecond=0)
    last_hour = through.replace(minute=0, second=0, microsecond=0)
    result: list[str] = []
    cursor = first_hour
    while cursor <= last_hour:
        result.append(hour_prefix(cursor))
        cursor += timedelta(hours=1)
    return result


def validate_netcdf(path: Path, key: str) -> dict[str, Any]:
    """Validate a downloaded object without interpreting packed values."""
    try:
        from netCDF4 import Dataset
    except ImportError as exc:
        raise CaptureError("terminal", "netcdf4_dependency_missing_install_goes_extra") from exc
    scan_start, scan_end, created = parse_key_times(key)
    try:
        with Dataset(path, mode="r") as dataset:
            attrs = set(dataset.ncattrs())
            platform = str(getattr(dataset, "platform_ID", ""))
            scene = str(getattr(dataset, "scene_id", ""))
            title = str(getattr(dataset, "title", ""))
            production_source = str(getattr(dataset, "production_data_source", ""))
            dataset_name = str(getattr(dataset, "dataset_name", ""))
            coverage_start = parse_utc(str(getattr(dataset, "time_coverage_start", "")))
            coverage_end = parse_utc(str(getattr(dataset, "time_coverage_end", "")))
            if platform != "G18" or scene != "CONUS" or title != "ABI L2 Clear Sky Mask":
                raise CaptureError("terminal", "netcdf_product_identity_mismatch")
            if production_source != "Realtime":
                raise CaptureError("terminal", "netcdf_not_realtime_production_data")
            if dataset_name != Path(key).name:
                raise CaptureError("terminal", "netcdf_dataset_name_mismatch")
            if abs((coverage_start - scan_start).total_seconds()) > 1.1:
                raise CaptureError("terminal", "netcdf_scan_start_mismatch")
            if coverage_end < coverage_start or abs((created - coverage_end).total_seconds()) > 360:
                raise CaptureError("terminal", "netcdf_scan_time_order_invalid")
            if not {"y", "x"}.issubset(dataset.dimensions):
                raise CaptureError("terminal", "netcdf_spatial_dimensions_missing")
            shape = (dataset.dimensions["y"].size, dataset.dimensions["x"].size)
            variable_names = {"ACM", "BCM", "Cloud_Probabilities", "DQF"}
            if not variable_names.issubset(dataset.variables):
                raise CaptureError("terminal", "netcdf_required_csm_variables_missing")
            variable_shapes = {
                name: tuple(dataset.variables[name].shape) for name in sorted(variable_names)
            }
            if any(variable_shapes[name] != shape for name in variable_names):
                raise CaptureError("terminal", "netcdf_variable_shape_mismatch")
            probability = dataset.variables["Cloud_Probabilities"]
            if int(getattr(probability, "_FillValue", -1)) != 65535:
                raise CaptureError("terminal", "netcdf_cloud_probability_fill_mismatch")
            scale_factor = float(getattr(probability, "scale_factor", 0.0))
            if not 0.0 < scale_factor <= 1.0:
                raise CaptureError("terminal", "netcdf_cloud_probability_scale_invalid")
            if "license" not in attrs:
                raise CaptureError("retryable", "netcdf_license_provenance_missing")
            return {
                "platform_id": platform,
                "scene_id": scene,
                "title": title,
                "dimensions_yx": list(shape),
                "required_variables": sorted(variable_names),
                "cloud_probability_scale_factor": scale_factor,
                "source_time_coverage_start_utc": iso_utc(coverage_start),
                "source_time_coverage_end_utc": iso_utc(coverage_end),
                "source_date_created_utc": str(getattr(dataset, "date_created", "")),
                "production_data_source": production_source,
            }
    except CaptureError:
        raise
    except Exception as exc:  # netCDF4 raises several library-specific exception types
        raise CaptureError("retryable", f"netcdf_read_failed:{type(exc).__name__}") from exc


def atomic_store(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if sha256_file(path) != sha256_bytes(payload):
            raise CaptureError("terminal", "existing_raw_object_hash_conflict")
        return
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "wb", dir=path.parent, prefix=f".{path.name}.", suffix=".part", delete=False
        ) as handle:
            temporary = Path(handle.name)
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def event_record(
    event_type: str,
    status: str,
    *,
    experiment_id: str,
    key: str | None = None,
    **fields: Any,
) -> dict[str, Any]:
    record: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "experiment_id": experiment_id,
        "event_type": event_type,
        "status": status,
        "recorded_at_utc": iso_utc(datetime.now(timezone.utc)),
    }
    if key is not None:
        record["source_key"] = key
    record.update(fields)
    return record


def state_from_ledger(records: list[dict[str, Any]]) -> tuple[set[str], set[str], dict[str, int], int]:
    accepted: set[str] = set()
    terminal: set[str] = set()
    attempts: dict[str, int] = {}
    total_bytes = 0
    for record in records:
        key = record.get("source_key")
        event_type = record.get("event_type")
        if not isinstance(key, str):
            continue
        if event_type == "attempt":
            attempts[key] = attempts.get(key, 0) + 1
        elif event_type == "accepted":
            accepted.add(key)
            terminal.discard(key)
            total_bytes += int(record.get("size_bytes", 0))
        elif event_type == "terminal":
            terminal.add(key)
    return accepted, terminal, attempts, total_bytes


def verify_accepted_files(output: Path, records: list[dict[str, Any]]) -> None:
    latest: dict[str, dict[str, Any]] = {}
    for record in records:
        if record.get("event_type") == "accepted" and isinstance(record.get("source_key"), str):
            latest[record["source_key"]] = record
    for key, record in latest.items():
        path = output / str(record["stored_relative_path"])
        if not path.is_file() or path.stat().st_size != int(record["size_bytes"]):
            raise CaptureError("terminal", f"accepted_raw_file_missing_or_size_changed:{key}")
        if sha256_file(path) != record["sha256"]:
            raise CaptureError("terminal", f"accepted_raw_file_hash_changed:{key}")


def fetch_object(session: requests.Session, obj: ListedObject) -> tuple[bytes, dict[str, Any]]:
    request_started = datetime.now(timezone.utc)
    try:
        response = session.get(
            f"{BUCKET_URL}/{quote(obj.key, safe='/')}",
            timeout=GET_TIMEOUT_SECONDS,
            headers={"Accept-Encoding": "identity"},
        )
    except requests.RequestException as exc:
        raise CaptureError("retryable", f"object_get_failed:{type(exc).__name__}") from exc
    request_finished = datetime.now(timezone.utc)
    if response.status_code == 404:
        raise CaptureError("missing", "listed_object_get_returned_404")
    if response.status_code in RETRYABLE_HTTP:
        raise CaptureError("retryable", f"object_get_http_{response.status_code}")
    if response.status_code != 200:
        raise CaptureError("terminal", f"object_get_http_{response.status_code}")
    payload = bytes(response.content)
    if not payload:
        raise CaptureError("retryable", "object_get_empty_body")
    if len(payload) != obj.size_bytes:
        raise CaptureError("retryable", "object_get_size_differs_from_s3_listing")
    content_length = response.headers.get("Content-Length")
    if content_length:
        try:
            if int(content_length) != len(payload):
                raise CaptureError("retryable", "object_get_content_length_mismatch")
        except ValueError as exc:
            raise CaptureError("retryable", "object_get_content_length_invalid") from exc
    response_etag = response.headers.get("ETag", "").strip()
    if obj.etag and response_etag and response_etag != obj.etag:
        raise CaptureError("retryable", "object_get_etag_differs_from_s3_listing")
    return payload, {
        "download_started_at_utc": iso_utc(request_started),
        "retrieved_at_utc": iso_utc(request_finished),
        "http_status": response.status_code,
        "http_date": response.headers.get("Date"),
        "response_etag": response_etag,
        "content_length_header": content_length,
    }


def object_relative_path(key: str) -> Path:
    parts = key.split("/")
    if len(parts) != 5 or parts[0] != PRODUCT_PREFIX:
        raise CaptureError("terminal", "unexpected_object_key_layout")
    return Path("objects") / Path(*parts)


def validate_resume_config(
    output: Path,
    requested_start: str | None,
    requested_end: str | None,
    poll_seconds: int,
    max_bytes: int,
    max_attempts: int,
) -> dict[str, Any]:
    manifest_path = output / "capture_manifest.json"
    if manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise CaptureError("terminal", "capture_manifest_invalid") from exc
        if manifest.get("schema_version") != SCHEMA_VERSION:
            raise CaptureError("terminal", "capture_manifest_schema_mismatch")
        if requested_start and iso_utc(parse_utc(requested_start)) != manifest["capture_start_utc"]:
            raise CaptureError("terminal", "resume_capture_start_differs_from_manifest")
        if requested_end and iso_utc(parse_utc(requested_end)) != manifest["capture_end_utc"]:
            raise CaptureError("terminal", "resume_capture_end_differs_from_manifest")
        if poll_seconds != int(manifest["poll_seconds"]):
            raise CaptureError("terminal", "resume_poll_interval_differs_from_manifest")
        if max_bytes != int(manifest["max_bytes"]):
            raise CaptureError("terminal", "resume_byte_cap_differs_from_manifest")
        if max_attempts != int(manifest["max_attempts"]):
            raise CaptureError("terminal", "resume_attempt_limit_differs_from_manifest")
        return manifest

    started = datetime.now(timezone.utc)
    start = parse_utc(requested_start) if requested_start else started
    end = parse_utc(requested_end) if requested_end else parse_utc(DEFAULT_END_UTC)
    if end <= start:
        raise CaptureError("terminal", "capture_end_must_follow_start")
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "experiment_id": "goes18-acm-csm-prospective-receipt-v1",
        "source": {
            "bucket_url": BUCKET_URL,
            "product_prefix": PRODUCT_PREFIX,
            "product": "GOES-18 ABI L2 Clear Sky Mask, CONUS, Mode 6",
        },
        "capture_start_utc": iso_utc(start),
        "capture_end_utc": iso_utc(end),
        "object_scan_start_floor_utc": iso_utc(start - timedelta(hours=1)),
        "poll_seconds": poll_seconds,
        "max_bytes": max_bytes,
        "max_attempts": max_attempts,
        "receipt_time_definition": "local_utc_time_after_full_http_get_body_received",
        "source_last_modified_is_first_availability": False,
        "status": "initialized",
        "created_at_utc": iso_utc(started),
    }
    output.mkdir(parents=True, exist_ok=True)
    write_json_atomic(manifest_path, manifest)
    return manifest


def poll_once(
    *,
    output: Path,
    manifest: dict[str, Any],
    session: requests.Session,
) -> dict[str, Any]:
    ledger_path = output / "capture_ledger.jsonl"
    records = read_ledger(ledger_path)
    verify_accepted_files(output, records)
    accepted, terminal, attempts, total_bytes = state_from_ledger(records)
    start = parse_utc(manifest["object_scan_start_floor_utc"])
    end = parse_utc(manifest["capture_end_utc"])
    now = datetime.now(timezone.utc)
    end_deadline = end + timedelta(minutes=10)
    successful_listing_times = [
        parse_utc(str(record["recorded_at_utc"]))
        for record in records
        if record.get("event_type") == "listing" and record.get("status") == "accepted"
    ]
    last_successful_listing = max(successful_listing_times, default=None)
    if now > end_deadline and last_successful_listing and last_successful_listing >= end_deadline:
        summary = {
            "status": "capture_window_complete",
            "accepted_objects": len(accepted),
            "accepted_bytes": total_bytes,
            "last_poll_finished_at_utc": iso_utc(now),
        }
        manifest.update(summary)
        write_json_atomic(output / "capture_manifest.json", manifest)
        return summary
    listing_through = min(now, end_deadline)
    prefixes = prefixes_for_catchup(listing_through, start, last_successful_listing)

    listed: dict[str, ListedObject] = {}
    discovered: dict[str, ListedObject] = {}
    for record in records:
        if record.get("event_type") != "discovery":
            continue
        key = record.get("source_key")
        if not isinstance(key, str):
            continue
        discovered[key] = ListedObject(
            key=key,
            size_bytes=int(record["s3_size_bytes"]),
            etag=str(record.get("s3_etag", "")),
            last_modified_utc=str(record["s3_last_modified_utc"]),
            listed_at_utc=str(record["first_listed_at_local_utc"]),
        )
    for prefix in prefixes:
        try:
            objects = list_prefix(session, prefix)
            append_jsonl(
                ledger_path,
                event_record(
                    "listing", "accepted", experiment_id=manifest["experiment_id"],
                    prefix=prefix, listed_object_count=len(objects),
                ),
            )
            for obj in objects:
                listed[obj.key] = obj
                if obj.key not in {record.get("source_key") for record in records}:
                    append_jsonl(
                        ledger_path,
                        event_record(
                            "discovery", "accepted", experiment_id=manifest["experiment_id"],
                            key=obj.key, source_url=f"{BUCKET_URL}/{quote(obj.key, safe='/')}",
                            s3_size_bytes=obj.size_bytes, s3_etag=obj.etag,
                            s3_last_modified_utc=obj.last_modified_utc,
                            first_listed_at_local_utc=obj.listed_at_utc,
                        ),
                    )
                discovered[obj.key] = obj
        except CaptureError as exc:
            append_jsonl(
                ledger_path,
                event_record(
                    "listing", exc.status, experiment_id=manifest["experiment_id"],
                    prefix=prefix, reason=exc.reason,
                ),
            )

    # A listed object is eligible only when its encoded scan overlaps the
    # receipt window. Keep one preceding hour as warm-up for later as-of use.
    floor = parse_utc(manifest["object_scan_start_floor_utc"])
    end_time = parse_utc(manifest["capture_end_utc"])
    retryable_discoveries = {
        key: obj
        for key, obj in discovered.items()
        if key not in accepted and key not in terminal
    }
    for key, obj in sorted(retryable_discoveries.items(), key=lambda item: item[0]):
        if key in accepted or key in terminal:
            continue
        try:
            scan_start, scan_end, created = parse_key_times(key)
        except CaptureError as exc:
            append_jsonl(
                ledger_path,
                event_record("terminal", "terminal", experiment_id=manifest["experiment_id"], key=key, reason=exc.reason),
            )
            continue
        if scan_start < floor or scan_start > end_time:
            continue
        if total_bytes + obj.size_bytes > int(manifest["max_bytes"]):
            stop = event_record(
                "collector_stop", "terminal", experiment_id=manifest["experiment_id"],
                reason="capture_byte_budget_reached", max_bytes=int(manifest["max_bytes"]),
                accepted_bytes=total_bytes, next_object_size_bytes=obj.size_bytes,
            )
            append_jsonl(ledger_path, stop)
            summary = {
                "status": "budget_cap_reached",
                "last_poll_started_at_utc": iso_utc(now),
                "last_poll_finished_at_utc": iso_utc(datetime.now(timezone.utc)),
                "accepted_objects": len(accepted),
                "accepted_bytes": total_bytes,
                "terminal_objects": len(terminal),
            }
            manifest.update(summary)
            write_json_atomic(output / "capture_manifest.json", manifest)
            return summary
        attempt_number = attempts.get(key, 0) + 1
        append_jsonl(
            ledger_path,
            event_record(
                "attempt", "retryable", experiment_id=manifest["experiment_id"], key=key,
                attempt_number=attempt_number, s3_size_bytes=obj.size_bytes,
                s3_etag=obj.etag, s3_last_modified_utc=obj.last_modified_utc,
            ),
        )
        try:
            payload, receipt = fetch_object(session, obj)
            if total_bytes + len(payload) > int(manifest["max_bytes"]):
                raise CaptureError("terminal", "capture_byte_budget_exceeded_after_get")
            relative_path = object_relative_path(key)
            destination = output / relative_path
            with tempfile.NamedTemporaryFile(
                "wb", dir=destination.parent if destination.parent.exists() else output,
                prefix=f".{destination.name}.", suffix=".verify", delete=False,
            ) as handle:
                verify_path = Path(handle.name)
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            try:
                netcdf_identity = validate_netcdf(verify_path, key)
            finally:
                verify_path.unlink(missing_ok=True)
            atomic_store(destination, payload)
            relative = str(relative_path).replace("\\", "/")
            digest = sha256_bytes(payload)
            append_jsonl(
                ledger_path,
                event_record(
                    "accepted", "accepted", experiment_id=manifest["experiment_id"], key=key,
                    source_url=f"{BUCKET_URL}/{quote(key, safe='/')}",
                    scan_start_utc=iso_utc(scan_start), scan_end_utc=iso_utc(scan_end),
                    source_created_utc=iso_utc(created), retrieved_at_utc=receipt["retrieved_at_utc"],
                    download_started_at_utc=receipt["download_started_at_utc"],
                    s3_last_modified_utc=obj.last_modified_utc,
                    first_listed_at_local_utc=obj.listed_at_utc,
                    s3_etag=obj.etag, response_etag=receipt["response_etag"],
                    http_date=receipt["http_date"], http_status=receipt["http_status"],
                    content_length_header=receipt["content_length_header"],
                    size_bytes=len(payload), sha256=digest, stored_relative_path=relative,
                    netcdf_identity=netcdf_identity,
                ),
            )
            accepted.add(key)
            total_bytes += len(payload)
            attempts[key] = attempt_number
        except CaptureError as exc:
            status = exc.status
            event_type = status
            append_jsonl(
                ledger_path,
                event_record(
                    event_type, status, experiment_id=manifest["experiment_id"], key=key,
                    attempt_number=attempt_number, reason=exc.reason,
                    retrieved_at_utc=iso_utc(datetime.now(timezone.utc)),
                    s3_last_modified_utc=obj.last_modified_utc,
                ),
            )
            attempts[key] = attempt_number
            if attempt_number >= int(manifest["max_attempts"]):
                append_jsonl(
                    ledger_path,
                    event_record(
                        "terminal", "terminal", experiment_id=manifest["experiment_id"], key=key,
                        attempt_number=attempt_number, reason=f"max_attempts_reached:{exc.reason}",
                    ),
                )
                terminal.add(key)

    summary = {
        "status": "running" if now <= end + timedelta(minutes=10) else "capture_window_complete",
        "last_poll_started_at_utc": iso_utc(now),
        "last_poll_finished_at_utc": iso_utc(datetime.now(timezone.utc)),
        "accepted_objects": len(accepted),
        "accepted_bytes": total_bytes,
        "retryable_or_missing_objects": sum(
            1 for key in attempts if key not in accepted and key not in terminal
        ),
        "terminal_objects": len(terminal),
        "last_listing_prefix_count": len(prefixes),
    }
    manifest.update(summary)
    write_json_atomic(output / "capture_manifest.json", manifest)
    return summary


def positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be positive")
    return parsed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--start", help="UTC ISO timestamp; defaults to first launch time")
    parser.add_argument("--end", help=f"UTC ISO timestamp; default: {DEFAULT_END_UTC}")
    parser.add_argument("--poll-seconds", type=positive_int, default=60)
    parser.add_argument("--max-bytes", type=positive_int, default=DEFAULT_MAX_BYTES)
    parser.add_argument("--max-attempts", type=positive_int, default=12)
    parser.add_argument("--once", action="store_true", help="list and capture once, then exit")
    return parser


def run(args: argparse.Namespace) -> int:
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    manifest = validate_resume_config(
        output, args.start, args.end, args.poll_seconds, args.max_bytes, args.max_attempts
    )
    with collector_lock(output / "capture.lock"):
        session = build_session()
        try:
            while True:
                result = poll_once(output=output, manifest=manifest, session=session)
                print(json.dumps(result, sort_keys=True), flush=True)
                if args.once or result["status"] in {"capture_window_complete", "budget_cap_reached"}:
                    return 0
                now = datetime.now(timezone.utc)
                end = parse_utc(manifest["capture_end_utc"])
                sleep_seconds = min(
                    int(manifest["poll_seconds"]),
                    max(1, int((end + timedelta(minutes=10) - now).total_seconds())),
                )
                time.sleep(sleep_seconds)
        finally:
            session.close()


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        return run(args)
    except CaptureError as exc:
        print(json.dumps({"status": exc.status, "error": exc.reason}, sort_keys=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
