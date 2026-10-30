"""Capture a bounded, receipt-timed MRMS source smoke (no model or market inputs)."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date, datetime, time as wall_time, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

UTC = timezone.utc
EXPERIMENT_ID = "mrms_receipt_integrity_smoke_v1"
PRODUCT_PREFIX = "CONUS/MergedReflectivityQC_02.00/"
DEFAULT_BUCKET_URL = "https://noaa-mrms-pds.s3.amazonaws.com/"
DEFAULT_DURATION_SECONDS = 24 * 60 * 60
MAX_DURATION_SECONDS = 24 * 60 * 60
DEFAULT_BYTE_CAP = 500_000_000
MAX_BYTE_CAP = 500_000_000
DEFAULT_POLL_SECONDS = 120
CHECKPOINT_CHUNK_BYTES = 256 * 1024
MAX_DECOMPRESSED_BYTES = 64 * 1024 * 1024
EXPECTED_COORDINATE_SHA256 = "3EB7638563F288FC6F593BA727B7400CB0E70ABC8916EE0C58FE96154758073C"
TARGET_STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
FILENAME_TIME = re.compile(r"MRMS_MergedReflectivityQC_02\.00_(\d{8})-(\d{6})\.grib2\.gz$")


class IntegrityError(RuntimeError):
    """An object did not match its source or parser contract."""


class AcceptedObjectCorrupt(IntegrityError):
    """A previously accepted local object failed its immutable size/hash check."""


class SimulatedInterruption(RuntimeError):
    """Test-only interruption raised after preserving the current partial object."""


@dataclass(frozen=True)
class Station:
    station: str
    lat: float
    lon: float
    timezone_name: str


def now_utc() -> datetime:
    return datetime.now(UTC)


def iso_utc(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("timestamps must be timezone-aware")
    return value.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def parse_utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().upper()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    payload = json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n"
    with temporary.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def load_stations(config_path: Path) -> tuple[dict[str, Station], str]:
    digest = sha256_file(config_path)
    if digest != EXPECTED_COORDINATE_SHA256:
        raise IntegrityError(
            f"station coordinate config hash changed: expected {EXPECTED_COORDINATE_SHA256}, got {digest}"
        )
    config = json.loads(config_path.read_text(encoding="utf-8"))
    source = config.get("stations")
    if not isinstance(source, dict):
        raise IntegrityError("station config has no stations map")
    stations: dict[str, Station] = {}
    for station_code in TARGET_STATIONS:
        row = source.get(station_code)
        if not isinstance(row, dict):
            raise IntegrityError(f"target station {station_code} is absent from the coordinate config")
        stations[station_code] = Station(
            station=station_code,
            lat=float(row["lat"]),
            lon=float(row["lon"]),
            timezone_name=str(row["timezone"]),
        )
    return stations, digest


def source_time_from_key(key: str) -> datetime:
    match = FILENAME_TIME.search(Path(key).name)
    if not match:
        raise IntegrityError(f"unexpected MRMS product filename: {key}")
    return datetime.strptime("".join(match.groups()), "%Y%m%d%H%M%S").replace(tzinfo=UTC)


def in_target_window(instant: datetime, stations: dict[str, Station]) -> bool:
    """True when any target station is in its civil-local 05:00-19:00 window."""
    from zoneinfo import ZoneInfo

    for station in stations.values():
        local = instant.astimezone(ZoneInfo(station.timezone_name)).time().replace(tzinfo=None)
        if wall_time(5, 0) <= local <= wall_time(19, 0):
            return True
    return False


def xml_local(element: ET.Element, name: str) -> str | None:
    for child in element:
        if child.tag.rsplit("}", 1)[-1] == name:
            return child.text
    return None


def parse_listing(body: bytes) -> tuple[list[dict[str, Any]], bool, str | None]:
    root = ET.fromstring(body)
    contents = []
    for element in root.iter():
        if element.tag.rsplit("}", 1)[-1] != "Contents":
            continue
        key = xml_local(element, "Key")
        size = xml_local(element, "Size")
        etag = xml_local(element, "ETag")
        last_modified = xml_local(element, "LastModified")
        if key is None or size is None or etag is None:
            raise IntegrityError("S3 listing entry lacks Key, Size, or ETag")
        contents.append(
            {
                "key": key,
                "size_bytes": int(size),
                "etag": etag.strip().strip('"'),
                "s3_last_modified": last_modified,
            }
        )
    truncated = (xml_local(root, "IsTruncated") or "false").lower() == "true"
    token = xml_local(root, "NextContinuationToken")
    return contents, truncated, token


def build_listing_url(bucket_url: str, utc_date: date, token: str | None = None) -> str:
    prefix = f"{PRODUCT_PREFIX}{utc_date:%Y%m%d}/"
    query = {"list-type": "2", "prefix": prefix, "max-keys": "1000"}
    if token:
        query["continuation-token"] = token
    return bucket_url.rstrip("/") + "/?" + urllib.parse.urlencode(query)


def object_url(bucket_url: str, key: str) -> str:
    if not key.startswith(PRODUCT_PREFIX) or ".." in Path(key).parts:
        raise IntegrityError(f"object key is outside the registered MRMS product prefix: {key}")
    return bucket_url.rstrip("/") + "/" + urllib.parse.quote(key, safe="/")


def _header(headers: Any, key: str) -> str | None:
    try:
        value = headers.get(key)
    except AttributeError:
        return None
    return str(value) if value is not None else None


def _normal_etag(value: str | None) -> str | None:
    return value.strip().strip('"') if value else None


def decompress_grib(payload: bytes) -> bytes:
    result = bytearray()
    with gzip.GzipFile(fileobj=__import__("io").BytesIO(payload), mode="rb") as stream:
        while True:
            chunk = stream.read(1024 * 1024)
            if not chunk:
                break
            result.extend(chunk)
            if len(result) > MAX_DECOMPRESSED_BYTES:
                raise IntegrityError("decompressed GRIB exceeds the 64 MiB smoke safety bound")
    return bytes(result)


def parse_grib(payload: bytes, stations: dict[str, Station]) -> dict[str, Any]:
    try:
        import eccodes
    except ImportError as exc:
        raise RuntimeError("EcCodes is required; install the project optional grib dependencies") from exc
    grib = eccodes.codes_new_from_message(payload)
    if grib is None:
        raise IntegrityError("EcCodes returned no GRIB message")
    try:
        metadata = {
            "Ni": int(eccodes.codes_get(grib, "Ni")),
            "Nj": int(eccodes.codes_get(grib, "Nj")),
            "typeOfLevel": str(eccodes.codes_get(grib, "typeOfLevel")),
            "level": int(eccodes.codes_get(grib, "level")),
            "discipline": int(eccodes.codes_get(grib, "discipline")),
            "parameterCategory": int(eccodes.codes_get(grib, "parameterCategory")),
            "parameterNumber": int(eccodes.codes_get(grib, "parameterNumber")),
            "typeOfFirstFixedSurface": int(eccodes.codes_get(grib, "typeOfFirstFixedSurface")),
            "scaledValueOfFirstFixedSurface": int(
                eccodes.codes_get(grib, "scaledValueOfFirstFixedSurface")
            ),
            "gridType": str(eccodes.codes_get(grib, "gridType")),
        }
        expected = {
            "Ni": 7000,
            "Nj": 3500,
            "typeOfLevel": "heightAboveSea",
            "level": 2000,
            "discipline": 209,
            "parameterCategory": 9,
            "parameterNumber": 0,
            "typeOfFirstFixedSurface": 102,
            "scaledValueOfFirstFixedSurface": 2000,
            "gridType": "regular_ll",
        }
        if metadata != expected:
            raise IntegrityError(f"unexpected GRIB product/grid metadata: {metadata}")
        station_rows = []
        for station_code in TARGET_STATIONS:
            station = stations[station_code]
            nearest = eccodes.codes_grib_find_nearest(grib, station.lat, station.lon, False, 1)[0]
            value = float(nearest["value"])
            sentinel = "missing" if value == -99.0 else "no_coverage" if value == -999.0 else None
            station_rows.append(
                {
                    "station": station_code,
                    "lat": station.lat,
                    "lon": station.lon,
                    "nearest_grid_lat": float(nearest["lat"]),
                    "nearest_grid_lon": float(nearest["lon"]),
                    "distance_km": float(nearest["distance"]),
                    "grid_index": int(nearest["index"]),
                    "value_dbz": None if sentinel else value,
                    "sentinel": sentinel,
                }
            )
        return {"metadata": metadata, "station_nearest_points": station_rows}
    finally:
        eccodes.codes_release(grib)


class MRMSCollector:
    def __init__(
        self,
        output_dir: Path,
        stations: dict[str, Station],
        station_config_sha256: str,
        bucket_url: str = DEFAULT_BUCKET_URL,
        byte_cap: int = DEFAULT_BYTE_CAP,
        duration_seconds: int = DEFAULT_DURATION_SECONDS,
        poll_seconds: int = DEFAULT_POLL_SECONDS,
        opener: Callable[..., Any] | None = None,
        clock: Callable[[], datetime] = now_utc,
        interrupt_after_transfer_bytes: int | None = None,
        repair_corrupt: bool = False,
    ) -> None:
        if byte_cap <= 0 or byte_cap > MAX_BYTE_CAP:
            raise ValueError(f"byte cap must be between 1 and {MAX_BYTE_CAP}")
        if duration_seconds <= 0 or duration_seconds > MAX_DURATION_SECONDS:
            raise ValueError(f"duration must be between 1 and {MAX_DURATION_SECONDS} seconds")
        if poll_seconds < 30:
            raise ValueError("poll interval must be at least 30 seconds")
        self.output_dir = output_dir
        self.objects_dir = output_dir / "objects"
        self.partials_dir = output_dir / "partials"
        self.listings_dir = output_dir / "listings"
        self.corrupt_dir = output_dir / "corrupt"
        self.manifest_path = output_dir / "manifest.json"
        self.stations = stations
        self.station_config_sha256 = station_config_sha256
        self.bucket_url = bucket_url
        self.byte_cap = byte_cap
        self.duration_seconds = duration_seconds
        self.poll_seconds = poll_seconds
        self.opener = opener or urllib.request.urlopen
        self.clock = clock
        self.interrupt_after_transfer_bytes = interrupt_after_transfer_bytes
        self.repair_corrupt = repair_corrupt
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.objects_dir.mkdir(parents=True, exist_ok=True)
        self.partials_dir.mkdir(parents=True, exist_ok=True)
        self.listings_dir.mkdir(parents=True, exist_ok=True)
        self.corrupt_dir.mkdir(parents=True, exist_ok=True)
        self.manifest = self._load_or_create_manifest()
        self._verified_accepted_this_session: set[str] = set()
        self._reconcile_accepted_bytes()

    def _reconcile_accepted_bytes(self) -> None:
        accepted_bytes = sum(
            int(record.get("accepted_object_bytes", 0))
            for record in self.manifest["objects"].values()
            if record.get("status") == "accepted"
        )
        if accepted_bytes > self.byte_cap:
            raise IntegrityError("manifest accepted-object bytes exceed the frozen byte cap")
        self.manifest["accepted_object_bytes"] = accepted_bytes
        self._save()

    def _load_or_create_manifest(self) -> dict[str, Any]:
        if self.manifest_path.exists():
            manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
            contract = manifest.get("contract", {})
            expected = {
                "experiment_id": EXPERIMENT_ID,
                "product_prefix": PRODUCT_PREFIX,
                "station_config_sha256": self.station_config_sha256,
                "byte_cap": self.byte_cap,
                "duration_seconds": self.duration_seconds,
                "poll_seconds": self.poll_seconds,
            }
            if contract != expected:
                raise IntegrityError("existing collector manifest does not match the requested frozen contract")
            if not isinstance(manifest.get("objects"), dict) or not isinstance(
                manifest.get("polls"), list
            ):
                raise IntegrityError("existing collector manifest has invalid object/poll ledgers")
            return manifest
        started = self.clock()
        manifest = {
            "schema_version": 1,
            "experiment_id": EXPERIMENT_ID,
            "contract": {
                "experiment_id": EXPERIMENT_ID,
                "product_prefix": PRODUCT_PREFIX,
                "station_config_sha256": self.station_config_sha256,
                "byte_cap": self.byte_cap,
                "duration_seconds": self.duration_seconds,
                "poll_seconds": self.poll_seconds,
            },
            "bucket_url": self.bucket_url,
            "started_at": iso_utc(started),
            "deadline_at": iso_utc(started + timedelta(seconds=self.duration_seconds)),
            "status": "running",
            "transfer_bytes": 0,
            "accepted_object_bytes": 0,
            "listings_payload_bytes": 0,
            "objects": {},
            "polls": [],
            "errors": [],
        }
        self.manifest = manifest
        self._save()
        return manifest

    def _save(self) -> None:
        self.manifest["updated_at"] = iso_utc(self.clock())
        atomic_json(self.manifest_path, self.manifest)

    def _fetch_listing_page(self, utc_date: date, token: str | None) -> tuple[bytes, dict[str, str], int]:
        url = build_listing_url(self.bucket_url, utc_date, token)
        request = urllib.request.Request(
            url,
            headers={"User-Agent": f"{EXPERIMENT_ID}/1.0", "Accept-Encoding": "identity"},
        )
        with self.opener(request, timeout=30) as response:
            status_value = getattr(response, "status", None)
            status = int(status_value if status_value is not None else response.getcode())
            body = response.read()
            headers = {key: str(value) for key, value in response.headers.items()}
        if status != 200:
            raise RuntimeError(f"S3 listing returned HTTP {status}")
        return body, headers, status

    def _listing_pages(self, utc_date: date) -> list[dict[str, Any]]:
        pages: list[dict[str, Any]] = []
        token: str | None = None
        seen_tokens: set[str] = set()
        while True:
            requested_at = self.clock()
            body, headers, status = self._fetch_listing_page(utc_date, token)
            received_at = self.clock()
            entries, truncated, next_token = parse_listing(body)
            pages.append(
                {
                    "requested_at": iso_utc(requested_at),
                    "received_at": iso_utc(received_at),
                    "listing_date": utc_date.strftime("%Y%m%d"),
                    "status": status,
                    "headers": headers,
                    "body": body,
                    "entries": entries,
                    "truncated": truncated,
                    "next_token": next_token,
                }
            )
            if not truncated:
                break
            if not next_token or next_token in seen_tokens:
                raise IntegrityError("S3 listing pagination returned a missing/repeated continuation token")
            seen_tokens.add(next_token)
            token = next_token
        return pages

    def _listing_evidence(self, page: dict[str, Any], utc_date: date) -> dict[str, Any]:
        body = page["body"]
        name = f"listing_{page['received_at'].replace(':', '').replace('-', '').replace('.', '')}_{utc_date:%Y%m%d}.xml.gz"
        path = self.listings_dir / name
        compressed = gzip.compress(body, mtime=0)
        if not path.exists():
            temporary = path.with_name(path.name + ".tmp")
            with temporary.open("wb") as stream:
                stream.write(compressed)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        elif gzip.decompress(path.read_bytes()) != body:
            raise IntegrityError(f"listing evidence path collision with different bytes: {path.name}")
        return {
            "path": str(path.relative_to(self.output_dir)).replace("\\", "/"),
            "bytes": len(body),
            "sha256": sha256_bytes(body),
            "compressed_bytes": path.stat().st_size,
        }

    def poll_once(self, now: datetime | None = None) -> dict[str, Any]:
        poll_time = now or self.clock()
        listing_dates = (poll_time.date() - timedelta(days=1), poll_time.date())
        pages = [page for listing_date in listing_dates for page in self._listing_pages(listing_date)]
        poll_result = {
            "poll_started_at": iso_utc(poll_time),
            "utc_date": poll_time.strftime("%Y%m%d"),
            "listing_dates": [day.strftime("%Y%m%d") for day in listing_dates],
            "pages": [],
            "new_eligible_keys": [],
            "eligible_pre_run_keys_excluded": 0,
            "eligible_window": in_target_window(poll_time, self.stations),
        }
        self.manifest["polls"].append(poll_result)
        for page in pages:
            entries = page["entries"]
            page_result = {
                "listing_date": page["listing_date"],
                "requested_at": page["requested_at"],
                "received_at": page["received_at"],
                "status": page["status"],
                "key_count": len(entries),
                "response_bytes": len(page["body"]),
                "response_sha256": sha256_bytes(page["body"]),
                "truncated": page["truncated"],
            }
            evidence_date = datetime.strptime(page["listing_date"], "%Y%m%d").date()
            evidence = self._listing_evidence(page, evidence_date)
            page_result["evidence"] = evidence
            self.manifest["listings_payload_bytes"] += evidence["bytes"]
            for entry in entries:
                key = entry["key"]
                if not key.startswith(PRODUCT_PREFIX):
                    raise IntegrityError(f"listing returned an unexpected product key: {key}")
                product_time = source_time_from_key(key)
                if not in_target_window(product_time, self.stations):
                    continue
                if product_time < parse_utc(self.manifest["started_at"]):
                    poll_result["eligible_pre_run_keys_excluded"] += 1
                    continue
                if key not in self.manifest["objects"]:
                    record = {
                        **entry,
                        "product_time": iso_utc(product_time),
                        "first_local_listing_at": page["received_at"],
                        "listing_page_sha256": page_result["response_sha256"],
                        "status": "listed",
                        "partial_bytes": 0,
                        "attempts": [],
                        "station_output": None,
                    }
                    self.manifest["objects"][key] = record
                    poll_result["new_eligible_keys"].append(key)
                else:
                    existing = self.manifest["objects"][key]
                    if existing["size_bytes"] != entry["size_bytes"] or existing["etag"] != entry["etag"]:
                        raise IntegrityError(f"source identity changed after first listing for {key}")
            poll_result["pages"].append(page_result)
        self._save()

        for page in pages:
            for entry in page["entries"]:
                key = entry["key"]
                record = self.manifest["objects"].get(key)
                if record and record["status"] in (
                    "listed",
                    "partial",
                    "retryable_error",
                    "validating",
                    "accepted",
                ):
                    if (
                        record["status"] == "accepted"
                        and key in self._verified_accepted_this_session
                    ):
                        continue
                    try:
                        self._download_and_accept(key, record)
                    except SimulatedInterruption:
                        self._save()
                        raise
                    except AcceptedObjectCorrupt as exc:
                        record["status"] = "corrupt_rejected"
                        record["corrupt_rejection_at"] = iso_utc(self.clock())
                        record["corrupt_rejection_error"] = repr(exc)
                        self.manifest["errors"].append(
                            {"key": key, "at": iso_utc(self.clock()), "error": repr(exc)}
                        )
                        self._save()
                    except Exception as exc:  # recorded so the next poll can retry
                        record["status"] = "retryable_error"
                        record.setdefault("attempts", []).append(
                            {"status": "retryable_error", "error": repr(exc), "at": iso_utc(self.clock())}
                        )
                        self.manifest["errors"].append(
                            {"key": key, "at": iso_utc(self.clock()), "error": repr(exc)}
                        )
                        self._save()
        poll_result["poll_completed_at"] = iso_utc(self.clock())
        self._save()
        return poll_result

    def _part_path(self, key: str) -> Path:
        filename = Path(key).name
        return self.partials_dir / (filename + ".part")

    def _object_path(self, key: str) -> Path:
        return self.objects_dir / Path(key).name

    def _verify_accepted(self, key: str, record: dict[str, Any]) -> bool:
        path = self.output_dir / record.get("local_path", "")
        return (
            path.is_file()
            and path.stat().st_size == record["size_bytes"]
            and sha256_file(path) == record.get("sha256")
        )

    def _quarantine_corrupt(self, key: str, record: dict[str, Any], path: Path) -> None:
        digest = sha256_file(path)
        destination = self.corrupt_dir / (path.name + "." + digest[:12] + ".corrupt")
        if destination.exists():
            raise IntegrityError(f"corrupt-object quarantine path already exists: {destination}")
        os.replace(path, destination)
        record.setdefault("corrupt_backups", []).append(
            {
                "path": str(destination.relative_to(self.output_dir)).replace("\\", "/"),
                "bytes": destination.stat().st_size,
                "sha256": digest,
                "quarantined_at": iso_utc(self.clock()),
            }
        )

    def _checkpoint_download(self, key: str, record: dict[str, Any], part: Path, offset: int) -> None:
        part.flush()
        os.fsync(part.fileno())
        record["partial_bytes"] = offset
        record["status"] = "partial" if offset else "listed"
        self._save()

    def _download_and_accept(self, key: str, record: dict[str, Any]) -> None:
        final_path = self._object_path(key)
        part_path = self._part_path(key)
        if record["status"] == "accepted":
            if self._verify_accepted(key, record):
                record["idempotent_skip_count"] = record.get("idempotent_skip_count", 0) + 1
                self._verified_accepted_this_session.add(key)
                return
            if not self.repair_corrupt:
                raise AcceptedObjectCorrupt(
                    f"accepted local object failed size/hash verification: {key}"
                )
            if final_path.exists():
                self._quarantine_corrupt(key, record, final_path)
            record["status"] = "listed"
            record["partial_bytes"] = 0
            record["accepted_object_bytes"] = 0
            self._reconcile_accepted_bytes()
            self._save()
        elif record["status"] == "validating":
            if final_path.is_file() and final_path.stat().st_size == int(record["size_bytes"]):
                if sha256_file(final_path) == record.get("sha256"):
                    record["status"] = "accepted"
                    record["accepted_object_bytes"] = int(record["size_bytes"])
                    self._reconcile_accepted_bytes()
                    self._save()
                    self._verified_accepted_this_session.add(key)
                    return
            if final_path.exists():
                self._quarantine_corrupt(key, record, final_path)
            record["status"] = "partial" if part_path.exists() else "listed"
            record["accepted_object_bytes"] = 0
            self._reconcile_accepted_bytes()
            self._save()

        expected_size = int(record["size_bytes"])
        offset = 0
        if part_path.exists():
            actual_part_size = part_path.stat().st_size
            checkpoint_size = int(record.get("partial_bytes", 0))
            if actual_part_size < checkpoint_size:
                checkpoint_size = actual_part_size
                record["partial_bytes"] = checkpoint_size
            elif actual_part_size > checkpoint_size:
                with part_path.open("r+b") as stream:
                    stream.truncate(checkpoint_size)
            offset = checkpoint_size
        else:
            record["partial_bytes"] = 0
        if offset == expected_size:
            # Re-fetch the final byte with If-Match to durably establish receipt time
            # after a crash that left a complete checkpoint but no completion record.
            offset = expected_size - 1
            with part_path.open("r+b") as stream:
                stream.truncate(offset)
            record["partial_bytes"] = offset
        remaining = expected_size - offset
        if remaining < 0:
            self._quarantine_corrupt(key, record, part_path)
            offset = 0
            remaining = expected_size
        accepted = int(self.manifest["accepted_object_bytes"])
        if accepted + expected_size > self.byte_cap:
            self.manifest["status"] = "cap_reached"
            self.manifest["cap_stop_at"] = iso_utc(self.clock())
            self.manifest["cap_stop_key"] = key
            self._save()
            return

        headers = {"User-Agent": f"{EXPERIMENT_ID}/1.0", "Accept-Encoding": "identity"}
        if offset:
            headers["Range"] = f"bytes={offset}-"
            headers["If-Match"] = f'"{record["etag"]}"'
        request = urllib.request.Request(object_url(self.bucket_url, key), headers=headers, method="GET")
        get_started = self.clock()
        attempt = {"get_started_at": iso_utc(get_started), "range_start": offset, "bytes_received": 0}
        record.setdefault("attempts", []).append(attempt)
        self._save()
        try:
            response_context = self.opener(request, timeout=60)
        except Exception as exc:
            attempt.update({"status": "request_error", "error": repr(exc), "finished_at": iso_utc(self.clock())})
            self._save()
            raise

        bytes_in_attempt = 0
        last_checkpoint = offset
        try:
            with response_context as response:
                status_value = getattr(response, "status", None)
                status = int(status_value if status_value is not None else response.getcode())
                response_etag = _normal_etag(_header(response.headers, "ETag"))
                if response_etag and response_etag != record["etag"]:
                    raise IntegrityError(f"GET ETag differs from the first-listing ETag for {key}")
                if offset and status != 206:
                    raise IntegrityError(f"resumed GET did not return HTTP 206 for {key}: {status}")
                if not offset and status != 200:
                    raise IntegrityError(f"initial GET did not return HTTP 200 for {key}: {status}")
                content_range = _header(response.headers, "Content-Range")
                if offset:
                    expected_range = f"bytes {offset}-{expected_size - 1}/{expected_size}"
                    if content_range != expected_range:
                        raise IntegrityError(f"bad Content-Range for resumed GET: {content_range!r}")
                content_length = _header(response.headers, "Content-Length")
                expected_response_bytes = expected_size - offset
                if content_length is not None and int(content_length) != expected_response_bytes:
                    raise IntegrityError(
                        f"GET Content-Length mismatch for {key}: {content_length} != {expected_response_bytes}"
                    )
                record["last_get_response"] = {
                    "status": status,
                    "etag": response_etag,
                    "last_modified": _header(response.headers, "Last-Modified"),
                    "content_length": content_length,
                    "content_range": content_range,
                }
                mode = "ab" if offset else "wb"
                with part_path.open(mode) as part:
                    while True:
                        chunk = response.read(64 * 1024)
                        if not chunk:
                            break
                        if offset + bytes_in_attempt + len(chunk) > expected_size:
                            raise IntegrityError(f"GET response exceeded listed size for {key}")
                        part.write(chunk)
                        bytes_in_attempt += len(chunk)
                        self.manifest["transfer_bytes"] += len(chunk)
                        attempt["bytes_received"] = bytes_in_attempt
                        record["partial_bytes"] = offset + bytes_in_attempt
                        if (
                            self.interrupt_after_transfer_bytes is not None
                            and bytes_in_attempt >= self.interrupt_after_transfer_bytes
                        ):
                            self._checkpoint_download(key, record, part, offset + bytes_in_attempt)
                            attempt.update(
                                {"status": "simulated_interruption", "finished_at": iso_utc(self.clock())}
                            )
                            self._save()
                            raise SimulatedInterruption(f"simulated interruption after {bytes_in_attempt} bytes")
                        if offset + bytes_in_attempt - last_checkpoint >= CHECKPOINT_CHUNK_BYTES:
                            self._checkpoint_download(key, record, part, offset + bytes_in_attempt)
                            last_checkpoint = offset + bytes_in_attempt
                    part.flush()
                    os.fsync(part.fileno())
            get_completed = self.clock()
            record["get_completed_at"] = iso_utc(get_completed)
            record["get_response_bytes"] = bytes_in_attempt
            total = offset + bytes_in_attempt
            attempt.update({"status": "downloaded", "finished_at": iso_utc(self.clock())})
            record["partial_bytes"] = total
            self._save()
            if total != expected_size or part_path.stat().st_size != expected_size:
                raise IntegrityError(f"downloaded object size mismatch for {key}: {total} != {expected_size}")
            compressed = part_path.read_bytes()
            raw_grib = decompress_grib(compressed)
            record["parse_started_at"] = iso_utc(self.clock())
            self._save()
            parsed = parse_grib(raw_grib, self.stations)
            record["parse_completed_at"] = iso_utc(self.clock())
            raw_time = source_time_from_key(key)
            record["parser"] = {"name": "EcCodes", "version": self._eccodes_version()}
            record["decoded_metadata"] = parsed["metadata"]
            record["station_nearest_points"] = parsed["station_nearest_points"]
            record["grib_uncompressed_bytes"] = len(raw_grib)
            record["product_time"] = iso_utc(raw_time)
            record["status"] = "validating"
            self._save()
            local_sha = sha256_bytes(compressed)
            record["sha256"] = local_sha
            record["accepted_object_bytes"] = expected_size
            record["local_path"] = str(final_path.relative_to(self.output_dir)).replace("\\", "/")
            if self.manifest["accepted_object_bytes"] + expected_size > self.byte_cap:
                raise IntegrityError("accepted raw-object byte cap would be exceeded")
            os.replace(part_path, final_path)
            record["status"] = "accepted"
            record["first_seen_to_get_seconds"] = (
                parse_utc(record["get_completed_at"]) - parse_utc(record["first_local_listing_at"])
            ).total_seconds()
            self.manifest["accepted_object_bytes"] = sum(
                int(item.get("accepted_object_bytes", 0))
                for item in self.manifest["objects"].values()
                if item.get("status") == "accepted"
            )
            self._save()
            self._verified_accepted_this_session.add(key)
        except SimulatedInterruption:
            raise
        except Exception as exc:
            attempt.update({"status": "integrity_or_transfer_error", "error": repr(exc), "finished_at": iso_utc(self.clock())})
            self._save()
            if part_path.exists() and part_path.stat().st_size >= expected_size:
                self._quarantine_corrupt(key, record, part_path)
                record["partial_bytes"] = 0
            raise

    @staticmethod
    def _eccodes_version() -> str:
        import eccodes

        return str(eccodes.__version__)

    def run(self, once: bool = False, stop_after_polls: int | None = None) -> dict[str, Any]:
        poll_count = 0
        deadline = parse_utc(self.manifest["deadline_at"])
        previous_status = self.manifest.get("status")
        session_start = iso_utc(self.clock())
        sessions = self.manifest.setdefault("execution_sessions", [])
        for old_session in sessions:
            if "ended_at" not in old_session:
                old_session["ended_at"] = session_start
                old_session["termination"] = "unrecorded_exit_before_resume"
        current_session = {
            "started_at": session_start,
            "mode": "once" if once else "continuous",
            "previous_status": previous_status,
        }
        sessions.append(current_session)
        self.manifest["status"] = "running"
        self._save()
        try:
            while self.clock() < deadline and self.manifest["status"] not in ("cap_reached",):
                now = self.clock()
                try:
                    self.poll_once(now)
                except SimulatedInterruption:
                    self.manifest["status"] = "interrupted"
                    current_session["ended_at"] = iso_utc(self.clock())
                    current_session["termination"] = "simulated_interruption"
                    self._save()
                    raise
                except Exception as exc:
                    self.manifest["errors"].append(
                        {"at": iso_utc(self.clock()), "phase": "poll", "error": repr(exc)}
                    )
                    self._save()
                poll_count += 1
                if once or (stop_after_polls is not None and poll_count >= stop_after_polls):
                    self.manifest["status"] = "paused"
                    self._save()
                    break
                remaining = (deadline - self.clock()).total_seconds()
                if remaining > 0:
                    time.sleep(min(self.poll_seconds, remaining))
            else:
                if self.manifest["status"] != "cap_reached":
                    self.manifest["status"] = "complete"
                self.manifest["ended_at"] = iso_utc(self.clock())
                self._save()
        except KeyboardInterrupt:
            self.manifest["status"] = "interrupted"
            current_session["ended_at"] = iso_utc(self.clock())
            current_session["termination"] = "keyboard_interrupt"
            self._save()
            raise
        if "ended_at" not in current_session:
            current_session["ended_at"] = iso_utc(self.clock())
            current_session["termination"] = self.manifest["status"]
            self._save()
        return self.manifest


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("data/raw/mrms_receipt_integrity_smoke_v1"))
    parser.add_argument("--station-config", type=Path, default=Path("configs/geographic_rich_native_transfer_v1.json"))
    parser.add_argument("--bucket-url", default=DEFAULT_BUCKET_URL)
    parser.add_argument("--byte-cap", type=int, default=DEFAULT_BYTE_CAP)
    parser.add_argument("--duration-seconds", type=int, default=DEFAULT_DURATION_SECONDS)
    parser.add_argument("--poll-seconds", type=int, default=DEFAULT_POLL_SECONDS)
    parser.add_argument("--once", action="store_true", help="perform one listing poll and pause")
    parser.add_argument("--stop-after-polls", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--repair-corrupt", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    stations, config_sha = load_stations(args.station_config)
    collector = MRMSCollector(
        output_dir=args.output_dir,
        stations=stations,
        station_config_sha256=config_sha,
        bucket_url=args.bucket_url,
        byte_cap=args.byte_cap,
        duration_seconds=args.duration_seconds,
        poll_seconds=args.poll_seconds,
        repair_corrupt=args.repair_corrupt,
    )
    result = collector.run(once=args.once, stop_after_polls=args.stop_after_polls)
    print(
        json.dumps(
            {
                "status": result["status"],
                "started_at": result["started_at"],
                "deadline_at": result["deadline_at"],
                "accepted_objects": sum(
                    item.get("status") == "accepted" for item in result["objects"].values()
                ),
                "transfer_bytes": result["transfer_bytes"],
                "accepted_object_bytes": result["accepted_object_bytes"],
                "manifest_path": str(collector.manifest_path),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
