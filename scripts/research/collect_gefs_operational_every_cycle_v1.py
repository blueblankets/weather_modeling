"""Collect compact station-level GEFS member trajectories for every cycle.

The collector reads only the TMP:2 m GRIB message from every configured
member/lead object. Raw GRIB slices are discarded after decoding; exact URLs,
HTTP identities, byte ranges, payload hashes, and embedded GRIB identities
remain in each compressed run record.

Archive Last-Modified timestamps are explicitly not treated as historical
publication certificates. This dataset is suitable for weather-model training
and model-comparison research, but any decision-time backtest must apply a
separate, locked model-availability rule.
"""

from __future__ import annotations

import argparse
import gzip
import json
import math
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import intraday_data_quality as quality  # noqa: E402


DEFAULT_CONFIG = ROOT / "configs/gefs_operational_every_cycle_v1.json"
DEFAULT_OUTPUT = (
    ROOT / "data/raw/intraday_data_foundation_v1/gefs_operational"
)
SCHEMA_VERSION = 1
THREAD_STATE = threading.local()
ECCODES_LOCK = threading.Lock()
ECCODES_GRID_CACHE: dict[str, dict[str, dict[str, Any]]] = {}
CONTENT_RANGE_RE = re.compile(r"bytes (\d+)-(\d+)/(\d+)")


@dataclass(frozen=True)
class SourceObject:
    url: str
    etag: str
    last_modified_utc: str
    content_length: int
    payload_sha256: str
    payload: bytes
    accessed_at_utc: str
    http_status: int


@dataclass(frozen=True)
class IndexRecord:
    line: str
    start: int
    end: int

    @property
    def byte_range(self) -> str:
        return f"{self.start}-{self.end}"


@dataclass(frozen=True)
class RangeObject:
    url: str
    etag: str
    last_modified_utc: str
    object_length: int
    byte_range: str
    content_range: str
    payload_sha256: str
    payload: bytes
    accessed_at_utc: str
    http_status: int


class CollectionFailure(RuntimeError):
    def __init__(self, status: str, reason: str) -> None:
        super().__init__(reason)
        self.status = status
        self.reason = reason


def parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamp lacks UTC offset")
    parsed = parsed.astimezone(timezone.utc)
    if any((parsed.minute, parsed.second, parsed.microsecond)):
        raise ValueError("GEFS cycle must be an exact UTC hour")
    return parsed


def cycle_values(
    start: datetime, end: datetime, cycle_hours: list[int]
) -> list[datetime]:
    if end < start:
        raise ValueError("history end precedes history start")
    allowed = {int(hour) for hour in cycle_hours}
    if allowed != {0, 6, 12, 18}:
        raise ValueError("GEFS operational cycle hours must be 00/06/12/18 UTC")
    values: list[datetime] = []
    cursor = start
    while cursor <= end:
        if cursor.hour in allowed:
            values.append(cursor)
        cursor += timedelta(hours=1)
    if not values or values[0] != start or values[-1] != end:
        raise ValueError("history bounds must be configured GEFS cycles")
    return values


def deterministic_gzip(payload: bytes) -> bytes:
    return gzip.compress(payload, compresslevel=9, mtime=0)


def build_session(config: dict[str, Any]) -> requests.Session:
    attempts = int(config["network"]["request_attempts"])
    retry = Retry(
        total=attempts - 1,
        connect=attempts - 1,
        read=attempts - 1,
        status=attempts - 1,
        allowed_methods=frozenset({"GET"}),
        status_forcelist=(408, 425, 429, 500, 502, 503, 504),
        backoff_factor=float(config["network"]["retry_backoff_seconds"]),
        respect_retry_after_header=True,
        raise_on_status=False,
    )
    session = requests.Session()
    session.mount("https://", HTTPAdapter(max_retries=retry))
    session.headers.update(
        {
            "User-Agent": (
                "kalshi-weather-research/"
                "gefs-operational-every-cycle-v1"
            ),
            "Accept-Encoding": "identity",
        }
    )
    return session


def thread_session(config: dict[str, Any]) -> requests.Session:
    session = getattr(THREAD_STATE, "session", None)
    if session is None:
        session = build_session(config)
        THREAD_STATE.session = session
    return session


def parse_source_identity(
    response: requests.Response, url: str, payload: bytes
) -> tuple[str, str, int, str]:
    etag = str(response.headers.get("ETag") or "")
    modified_raw = str(response.headers.get("Last-Modified") or "")
    length_raw = str(response.headers.get("Content-Length") or "")
    if not etag or etag.startswith("W/"):
        raise CollectionFailure(
            "source_identity_invalid", f"source_lacks_strong_etag:{url}"
        )
    try:
        modified = parsedate_to_datetime(modified_raw).astimezone(timezone.utc)
    except (TypeError, ValueError) as exc:
        raise CollectionFailure(
            "source_identity_invalid",
            f"source_has_invalid_last_modified:{url}",
        ) from exc
    try:
        length = int(length_raw)
    except ValueError as exc:
        raise CollectionFailure(
            "source_identity_invalid",
            f"source_has_invalid_content_length:{url}",
        ) from exc
    if length != len(payload):
        raise CollectionFailure(
            "source_payload_invalid",
            f"source_content_length_mismatch:{url}",
        )
    return etag, quality.iso_utc(modified), length, quality.bytes_sha256(payload)


def fetch_index(config: dict[str, Any], url: str) -> SourceObject:
    try:
        response = thread_session(config).get(
            url, timeout=int(config["network"]["request_timeout_seconds"])
        )
    except requests.RequestException as exc:
        raise CollectionFailure(
            "source_request_failed",
            f"index_get_failed:{type(exc).__name__}:{url}",
        ) from exc
    if response.status_code == 404:
        raise CollectionFailure(
            "source_not_listed", f"index_returned_http_404:{url}"
        )
    if response.status_code != 200:
        raise CollectionFailure(
            "source_request_failed",
            f"index_returned_http_{response.status_code}:{url}",
        )
    payload = bytes(response.content)
    if not payload:
        raise CollectionFailure(
            "source_payload_invalid", f"index_returned_empty_payload:{url}"
        )
    etag, modified, length, digest = parse_source_identity(
        response, url, payload
    )
    return SourceObject(
        url=url,
        etag=etag,
        last_modified_utc=modified,
        content_length=length,
        payload_sha256=digest,
        payload=payload,
        accessed_at_utc=quality.iso_utc(quality.utc_now()),
        http_status=response.status_code,
    )


def select_tmp2m(
    index_payload: bytes,
    cycle: datetime,
    forecast_hour: int,
) -> IndexRecord:
    try:
        text = index_payload.decode("ascii")
    except UnicodeDecodeError as exc:
        raise CollectionFailure(
            "source_payload_invalid", "index_is_not_ascii"
        ) from exc
    parsed: list[tuple[str, int, list[str]]] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        fields = line.split(":")
        if len(fields) < 6:
            raise CollectionFailure(
                "index_selection_failed", "malformed_index_line"
            )
        try:
            offset = int(fields[1])
        except ValueError as exc:
            raise CollectionFailure(
                "index_selection_failed", "invalid_index_offset"
            ) from exc
        if offset < 0 or (parsed and offset <= parsed[-1][1]):
            raise CollectionFailure(
                "index_selection_failed", "non_monotonic_index_offsets"
            )
        parsed.append((line, offset, fields))
    candidates = [
        position
        for position, (_line, _offset, fields) in enumerate(parsed)
        if fields[3].strip() == "TMP"
        and fields[4].strip() == "2 m above ground"
    ]
    if len(candidates) != 1:
        raise CollectionFailure(
            "index_selection_failed",
            f"tmp2m_candidate_count_{len(candidates)}",
        )
    position = candidates[0]
    line, start, fields = parsed[position]
    if position + 1 >= len(parsed):
        raise CollectionFailure(
            "index_selection_failed", "tmp2m_is_last_index_record"
        )
    expected_cycle = f"d={cycle:%Y%m%d%H}"
    if fields[2].strip() != expected_cycle:
        raise CollectionFailure(
            "index_selection_failed", "embedded_index_cycle_mismatch"
        )
    qualifiers = [value.strip() for value in fields[5:] if value.strip()]
    expected_step = "anl" if forecast_hour == 0 else (
        f"{forecast_hour} hour fcst"
    )
    if expected_step not in qualifiers:
        raise CollectionFailure(
            "index_selection_failed", "embedded_index_step_mismatch"
        )
    end = parsed[position + 1][1] - 1
    if end < start:
        raise CollectionFailure(
            "index_selection_failed", "invalid_tmp2m_byte_range"
        )
    return IndexRecord(line=line, start=start, end=end)


def fetch_range(
    config: dict[str, Any], url: str, record: IndexRecord
) -> RangeObject:
    try:
        response = thread_session(config).get(
            url,
            headers={"Range": f"bytes={record.byte_range}"},
            timeout=int(config["network"]["request_timeout_seconds"]),
        )
    except requests.RequestException as exc:
        raise CollectionFailure(
            "source_request_failed",
            f"grib_range_get_failed:{type(exc).__name__}:{url}",
        ) from exc
    if response.status_code == 404:
        raise CollectionFailure(
            "source_not_listed", f"grib_returned_http_404:{url}"
        )
    if response.status_code != 206:
        raise CollectionFailure(
            "source_request_failed",
            f"grib_range_returned_http_{response.status_code}:{url}",
        )
    payload = bytes(response.content)
    expected_length = record.end - record.start + 1
    if len(payload) != expected_length:
        raise CollectionFailure(
            "source_payload_invalid", "grib_range_payload_length_mismatch"
        )
    content_range = str(response.headers.get("Content-Range") or "")
    match = CONTENT_RANGE_RE.fullmatch(content_range)
    if not match:
        raise CollectionFailure(
            "source_identity_invalid", "invalid_grib_content_range"
        )
    start, end, total = (int(value) for value in match.groups())
    if (start, end) != (record.start, record.end) or total <= end:
        raise CollectionFailure(
            "source_identity_invalid", "grib_content_range_mismatch"
        )
    etag = str(response.headers.get("ETag") or "")
    modified_raw = str(response.headers.get("Last-Modified") or "")
    if not etag or etag.startswith("W/"):
        raise CollectionFailure(
            "source_identity_invalid", "grib_lacks_strong_etag"
        )
    try:
        modified = parsedate_to_datetime(modified_raw).astimezone(timezone.utc)
    except (TypeError, ValueError) as exc:
        raise CollectionFailure(
            "source_identity_invalid", "grib_has_invalid_last_modified"
        ) from exc
    return RangeObject(
        url=url,
        etag=etag,
        last_modified_utc=quality.iso_utc(modified),
        object_length=total,
        byte_range=record.byte_range,
        content_range=content_range,
        payload_sha256=quality.bytes_sha256(payload),
        payload=payload,
        accessed_at_utc=quality.iso_utc(quality.utc_now()),
        http_status=response.status_code,
    )


def generation_for(
    config: dict[str, Any], cycle: datetime
) -> dict[str, Any]:
    matches = [
        generation
        for generation in config["generations"]
        if parse_utc(generation["start_utc"])
        <= cycle
        <= parse_utc(generation["end_utc"])
    ]
    if len(matches) != 1:
        raise ValueError(
            f"cycle {quality.iso_utc(cycle)} matches {len(matches)} generations"
        )
    return matches[0]


def generation_members(generation: dict[str, Any]) -> list[str]:
    count = int(generation["ensemble_perturbation_count"])
    return ["c00", *[f"p{number:02d}" for number in range(1, count + 1)]]


def grib_url(
    config: dict[str, Any],
    generation: dict[str, Any],
    cycle: datetime,
    member: str,
    forecast_hour: int,
) -> str:
    base = str(config["source"]["base_url"]).rstrip("/")
    date = cycle.strftime("%Y%m%d")
    hour = cycle.strftime("%H")
    stem = f"ge{member}.t{hour}z"
    layout = generation["layout"]
    if layout == "flat_pgrb2a_1p00":
        relative = (
            f"gefs.{date}/{hour}/{stem}.pgrb2af{forecast_hour:03d}"
        )
    elif layout == "folder_pgrb2a_1p00":
        relative = (
            f"gefs.{date}/{hour}/pgrb2a/"
            f"{stem}.pgrb2af{forecast_hour:02d}"
        )
    elif layout == "atmos_pgrb2ap5_0p50":
        relative = (
            f"gefs.{date}/{hour}/atmos/pgrb2ap5/"
            f"{stem}.pgrb2a.0p50.f{forecast_hour:03d}"
        )
    else:
        raise ValueError(f"unsupported GEFS layout {layout!r}")
    return f"{base}/{relative}"


def decode_stations(
    payload: bytes,
    stations: dict[str, Any],
    cycle: datetime,
    forecast_hour: int,
    member: str,
    generation: dict[str, Any],
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    ECCODES_LOCK.acquire()
    handle = None
    try:
        try:
            import eccodes
        except ImportError as exc:
            raise CollectionFailure(
                "decode_failed", "eccodes_dependency_missing"
            ) from exc
        handle = eccodes.codes_new_from_message(payload)
        embedded = {
            "short_name": str(eccodes.codes_get(handle, "shortName")),
            "type_of_level": str(
                eccodes.codes_get(handle, "typeOfLevel")
            ),
            "level": int(eccodes.codes_get(handle, "level")),
            "data_date": int(eccodes.codes_get(handle, "dataDate")),
            "data_time": int(eccodes.codes_get(handle, "dataTime")),
            "forecast_step_hours": int(eccodes.codes_get(handle, "step")),
            "perturbation_number": int(
                eccodes.codes_get(handle, "perturbationNumber")
            ),
            "ensemble_perturbation_count": int(
                eccodes.codes_get(handle, "numberOfForecastsInEnsemble")
            ),
            "grid_type": str(eccodes.codes_get(handle, "gridType")),
            "grid_ni": int(eccodes.codes_get(handle, "Ni")),
            "grid_nj": int(eccodes.codes_get(handle, "Nj")),
            "latitude_first_degrees": float(
                eccodes.codes_get(
                    handle, "latitudeOfFirstGridPointInDegrees"
                )
            ),
            "longitude_first_degrees": float(
                eccodes.codes_get(
                    handle, "longitudeOfFirstGridPointInDegrees"
                )
            ),
            "i_increment_degrees": float(
                eccodes.codes_get(handle, "iDirectionIncrementInDegrees")
            ),
            "j_increment_degrees": float(
                eccodes.codes_get(handle, "jDirectionIncrementInDegrees")
            ),
            "i_scans_negatively": int(
                eccodes.codes_get(handle, "iScansNegatively")
            ),
            "j_scans_positively": int(
                eccodes.codes_get(handle, "jScansPositively")
            ),
            "j_points_are_consecutive": int(
                eccodes.codes_get(handle, "jPointsAreConsecutive")
            ),
        }
        expected_perturbation = 0 if member == "c00" else int(member[1:])
        expected_shape = (
            (360, 181)
            if float(generation["grid_resolution_degrees"]) == 1.0
            else (720, 361)
        )
        if (
            embedded["short_name"] != "2t"
            or embedded["type_of_level"] != "heightAboveGround"
            or embedded["level"] != 2
            or embedded["data_date"] != int(cycle.strftime("%Y%m%d"))
            or embedded["data_time"] != int(cycle.strftime("%H")) * 100
            or embedded["forecast_step_hours"] != forecast_hour
            or embedded["perturbation_number"] != expected_perturbation
            or embedded["ensemble_perturbation_count"]
            != int(generation["ensemble_perturbation_count"])
            or embedded["grid_type"] != "regular_ll"
            or (embedded["grid_ni"], embedded["grid_nj"]) != expected_shape
            or embedded["latitude_first_degrees"] != 90.0
            or embedded["longitude_first_degrees"] != 0.0
            or embedded["i_increment_degrees"]
            != float(generation["grid_resolution_degrees"])
            or embedded["j_increment_degrees"]
            != float(generation["grid_resolution_degrees"])
            or embedded["i_scans_negatively"] != 0
            or embedded["j_scans_positively"] != 0
            or embedded["j_points_are_consecutive"] != 0
        ):
            raise CollectionFailure(
                "source_identity_invalid",
                "embedded_grib_identity_mismatch",
            )
        cache_key = (
            f"{generation['generation']}:"
            f"{quality.object_sha256(stations)}"
        )
        grid_points = ECCODES_GRID_CACHE.get(cache_key)
        if grid_points is None:
            grid_points = {}
            for station in sorted(stations):
                target = stations[station]
                nearest = eccodes.codes_grib_find_nearest(
                    handle,
                    float(target["lat"]),
                    float(target["lon"]),
                )
                if len(nearest) != 1:
                    raise CollectionFailure(
                        "decode_failed",
                        "nearest_grid_result_count_invalid",
                    )
                point = nearest[0]
                grid_lon = float(point["lon"])
                if grid_lon > 180:
                    grid_lon -= 360
                grid_points[station] = {
                    "grid_lat": round(float(point["lat"]), 6),
                    "grid_lon": round(grid_lon, 6),
                    "grid_index": int(point["index"]),
                    "grid_distance_km": round(
                        float(point["distance"]), 6
                    ),
                }
            ECCODES_GRID_CACHE[cache_key] = grid_points
        ordered_stations = sorted(stations)
        indexes = [
            int(grid_points[station]["grid_index"])
            for station in ordered_stations
        ]
        decoded = eccodes.codes_get_double_elements(
            handle, "values", indexes
        )
        result: dict[str, dict[str, Any]] = {}
        for station, raw_kelvin in zip(ordered_stations, decoded):
            kelvin = float(raw_kelvin)
            identity = grid_points[station]
            grid_lat = float(identity["grid_lat"])
            grid_lon = float(identity["grid_lon"])
            distance_km = float(identity["grid_distance_km"])
            if not all(
                math.isfinite(value)
                for value in (kelvin, grid_lat, grid_lon, distance_km)
            ) or not 180 <= kelvin <= 340:
                raise CollectionFailure(
                    "decode_failed", f"invalid_station_value:{station}"
                )
            result[station] = {
                "temperature_2m_kelvin": round(kelvin, 4),
                "temperature_2m_f": round(
                    (kelvin - 273.15) * 9.0 / 5.0 + 32.0, 4
                ),
                **identity,
            }
        return result, embedded
    except CollectionFailure:
        raise
    except Exception as exc:
        raise CollectionFailure(
            "decode_failed", f"eccodes_decode_failed:{type(exc).__name__}"
        ) from exc
    finally:
        if handle is not None:
            eccodes.codes_release(handle)
        ECCODES_LOCK.release()


def collect_slice(
    config: dict[str, Any],
    generation: dict[str, Any],
    stations: dict[str, Any],
    cycle: datetime,
    member: str,
    forecast_hour: int,
) -> dict[str, Any]:
    url = grib_url(
        config, generation, cycle, member, forecast_hour
    )
    index = fetch_index(config, f"{url}.idx")
    selected = select_tmp2m(index.payload, cycle, forecast_hour)
    grib = fetch_range(config, url, selected)
    values, embedded = decode_stations(
        grib.payload,
        stations,
        cycle,
        forecast_hour,
        member,
        generation,
    )
    return {
        "member": member,
        "forecast_hour": forecast_hour,
        "forecast_valid_time_utc": quality.iso_utc(
            cycle + timedelta(hours=forecast_hour)
        ),
        "station_values": values,
        "embedded_grib_identity": embedded,
        "source_lineage": {
            "index_url": index.url,
            "index_etag": index.etag,
            "index_last_modified_utc": index.last_modified_utc,
            "index_content_length": index.content_length,
            "index_payload_sha256": index.payload_sha256,
            "index_accessed_at_utc": index.accessed_at_utc,
            "index_http_status": index.http_status,
            "selected_index_record": selected.line,
            "grib_url": grib.url,
            "grib_etag": grib.etag,
            "grib_last_modified_utc": grib.last_modified_utc,
            "grib_object_length": grib.object_length,
            "grib_byte_range": grib.byte_range,
            "grib_content_range": grib.content_range,
            "grib_range_payload_sha256": grib.payload_sha256,
            "grib_accessed_at_utc": grib.accessed_at_utc,
            "grib_http_status": grib.http_status,
        },
    }


def terminal_base(
    config: dict[str, Any],
    station_hash: str,
    cycle: datetime,
    status: str,
    reason: str,
) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "collection_id": config["collection_id"],
        "config_canonical_sha256": quality.object_sha256(config),
        "station_catalog_canonical_sha256": station_hash,
        "collector_sha256": quality.file_sha256(Path(__file__).resolve()),
        "recorded_at_utc": quality.iso_utc(quality.utc_now()),
        "model_key": config["source"]["model_key"],
        "model_cycle_utc": quality.iso_utc(cycle),
        "status": status,
        "missing_reason": reason,
    }


def collect_cycle(
    config: dict[str, Any],
    stations: dict[str, Any],
    output_dir: Path,
    cycle: datetime,
) -> dict[str, Any]:
    station_hash = quality.object_sha256(stations)
    generation = generation_for(config, cycle)
    members = generation_members(generation)
    forecast_hours = [int(value) for value in generation["forecast_hours"]]
    expected_projection_count = len(members) * len(forecast_hours)
    try:
        projections: list[dict[str, Any]] = []
        workers = min(
            int(config["network"]["slice_worker_count"]),
            expected_projection_count,
        )
        with ThreadPoolExecutor(max_workers=max(1, workers)) as executor:
            future_targets = {
                executor.submit(
                    collect_slice,
                    config,
                    generation,
                    stations,
                    cycle,
                    member,
                    forecast_hour,
                ): (member, forecast_hour)
                for member in members
                for forecast_hour in forecast_hours
            }
            for future in as_completed(future_targets):
                member, forecast_hour = future_targets[future]
                try:
                    projections.append(future.result())
                except CollectionFailure as exc:
                    raise CollectionFailure(
                        exc.status,
                        f"{member}:f{forecast_hour:03d}:{exc.reason}",
                    ) from exc
        projections.sort(
            key=lambda row: (row["member"], row["forecast_hour"])
        )
        if len(projections) != expected_projection_count:
            raise CollectionFailure(
                "source_payload_invalid",
                "incomplete_member_lead_matrix",
            )
        grid_identity: dict[str, dict[str, Any]] = {}
        station_rows: list[dict[str, Any]] = []
        for station in sorted(stations):
            first = projections[0]["station_values"][station]
            identity = {
                key: first[key]
                for key in (
                    "grid_lat",
                    "grid_lon",
                    "grid_index",
                    "grid_distance_km",
                )
            }
            for projection in projections[1:]:
                observed = projection["station_values"][station]
                if any(observed[key] != identity[key] for key in identity):
                    raise CollectionFailure(
                        "source_identity_invalid",
                        f"station_grid_changed_within_cycle:{station}",
                    )
            grid_identity[station] = identity
            trajectories: dict[str, list[float]] = {}
            trajectories_kelvin: dict[str, list[float]] = {}
            for member in members:
                selected = [
                    row
                    for row in projections
                    if row["member"] == member
                ]
                trajectories[member] = [
                    row["station_values"][station]["temperature_2m_f"]
                    for row in selected
                ]
                trajectories_kelvin[member] = [
                    row["station_values"][station][
                        "temperature_2m_kelvin"
                    ]
                    for row in selected
                ]
            station_rows.append(
                {
                    "station": station,
                    "station_lat": float(stations[station]["lat"]),
                    "station_lon": float(stations[station]["lon"]),
                    **identity,
                    "temperature_2m_f_by_member": trajectories,
                    "temperature_2m_kelvin_by_member": trajectories_kelvin,
                }
            )
        lineage = [
            {
                "member": projection["member"],
                "forecast_hour": projection["forecast_hour"],
                "embedded_grib_identity": projection[
                    "embedded_grib_identity"
                ],
                **projection["source_lineage"],
            }
            for projection in projections
        ]
        run_record = {
            "schema_version": SCHEMA_VERSION,
            "collection_id": config["collection_id"],
            "config_canonical_sha256": quality.object_sha256(config),
            "station_catalog_canonical_sha256": station_hash,
            "collector_sha256": quality.file_sha256(
                Path(__file__).resolve()
            ),
            "model_key": config["source"]["model_key"],
            "model_generation": generation["generation"],
            "model_cycle_utc": quality.iso_utc(cycle),
            "members": members,
            "member_count": len(members),
            "forecast_hours": forecast_hours,
            "forecast_valid_times_utc": [
                quality.iso_utc(cycle + timedelta(hours=hour))
                for hour in forecast_hours
            ],
            "forecast_length": len(forecast_hours),
            "source_archive": config["source"]["archive"],
            "source_variable": config["source"]["variable"],
            "source_level": config["source"]["level"],
            "source_timestamp_interpretation": config["source"][
                "timestamp_interpretation"
            ],
            "availability_certification": config["source"][
                "availability_certification"
            ],
            "projection_count": len(projections),
            "source_lineage": lineage,
            "stations": station_rows,
        }
        quality.reject_forbidden_tokens(
            run_record,
            config["quality_contract"]["forbidden_missing_tokens"],
        )
        serialized = quality.canonical_json_bytes(run_record)
        compressed = deterministic_gzip(serialized)
        run_hash = quality.bytes_sha256(serialized)
        run_id = cycle.strftime("%Y%m%dT%H%MZ")
        relative = (
            Path("runs")
            / cycle.strftime("%Y/%m/%d")
            / f"{run_id}.{run_hash}.json.gz"
        )
        quality.atomic_write_bytes(output_dir / relative, compressed)
        terminal = terminal_base(
            config, station_hash, cycle, "ok", ""
        )
        terminal.update(
            {
                "model_generation": generation["generation"],
                "member_count": len(members),
                "forecast_length": len(forecast_hours),
                "projection_count": len(projections),
                "station_count": len(station_rows),
                "stored_object_path": relative.as_posix(),
                "stored_object_bytes": len(compressed),
                "stored_object_sha256": quality.bytes_sha256(compressed),
                "run_record_sha256": run_hash,
            }
        )
    except CollectionFailure as exc:
        terminal = terminal_base(
            config, station_hash, cycle, exc.status, exc.reason
        )
        terminal["model_generation"] = generation["generation"]
    validate_terminal(config, terminal)
    return terminal


def validate_terminal(
    config: dict[str, Any], record: dict[str, Any]
) -> None:
    quality.reject_forbidden_tokens(
        record, config["quality_contract"]["forbidden_missing_tokens"]
    )
    status = str(record["status"])
    allowed = set(
        config["quality_contract"]["allowed_terminal_statuses"]
    )
    if status not in allowed:
        raise ValueError(f"unsupported terminal status {status!r}")
    if status == "ok":
        if record["missing_reason"]:
            raise ValueError("successful cycle has missing_reason")
        quality.require_keys(
            record,
            (
                "member_count",
                "forecast_length",
                "projection_count",
                "station_count",
                "stored_object_path",
                "stored_object_sha256",
                "run_record_sha256",
            ),
            "successful GEFS terminal record",
        )
    elif not record["missing_reason"]:
        raise ValueError("unsuccessful cycle lacks missing_reason")


def lineage_tuple(
    config: dict[str, Any], stations: dict[str, Any]
) -> tuple[str, str, str]:
    return (
        quality.object_sha256(config),
        quality.object_sha256(stations),
        quality.file_sha256(Path(__file__).resolve()),
    )


def load_terminal(
    path: Path,
    config: dict[str, Any],
    stations: dict[str, Any],
) -> dict[str, str]:
    terminal: dict[str, str] = {}
    if not path.exists():
        return terminal
    expected = lineage_tuple(config, stations)
    permanent = set(
        config["quality_contract"]["permanent_terminal_statuses"]
    )
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            observed = (
                row.get("config_canonical_sha256"),
                row.get("station_catalog_canonical_sha256"),
                row.get("collector_sha256"),
            )
            if observed != expected:
                continue
            cycle = str(row.get("model_cycle_utc") or "")
            status = str(row.get("status") or "")
            if status in permanent:
                terminal[cycle] = status
            else:
                terminal.pop(cycle, None)
    return terminal


def progress_manifest(
    config: dict[str, Any],
    stations: dict[str, Any],
    cycles: list[datetime],
    terminal: dict[str, str],
) -> dict[str, Any]:
    expected = {quality.iso_utc(cycle) for cycle in cycles}
    applicable = {
        cycle: status
        for cycle, status in terminal.items()
        if cycle in expected
    }
    counts: dict[str, int] = {}
    for status in applicable.values():
        counts[status] = counts.get(status, 0) + 1
    pending = sorted(expected - set(applicable))
    if pending:
        status = "incomplete_retry_required"
    elif counts.get("source_not_listed", 0):
        status = "complete_with_source_gaps"
    else:
        status = "complete"
    return {
        "schema_version": SCHEMA_VERSION,
        "collection_id": config["collection_id"],
        "generated_at_utc": quality.iso_utc(quality.utc_now()),
        "config_canonical_sha256": quality.object_sha256(config),
        "station_catalog_canonical_sha256": quality.object_sha256(stations),
        "collector_sha256": quality.file_sha256(Path(__file__).resolve()),
        "history_start_utc": quality.iso_utc(cycles[0]),
        "history_end_utc": quality.iso_utc(cycles[-1]),
        "expected_cycle_count": len(cycles),
        "terminal_cycle_count": len(applicable),
        "pending_cycle_count": len(pending),
        "terminal_status_counts": dict(sorted(counts.items())),
        "coverage_complete": not pending,
        "status": status,
        "pending_cycles_utc": pending[:1000],
    }


def validate_generation_coverage(
    config: dict[str, Any], cycles: list[datetime]
) -> None:
    previous_end: datetime | None = None
    for generation in config["generations"]:
        start = parse_utc(generation["start_utc"])
        end = parse_utc(generation["end_utc"])
        if end < start:
            raise ValueError("generation end precedes start")
        if previous_end is not None and start != previous_end + timedelta(
            hours=6
        ):
            raise ValueError("generation boundaries are not contiguous")
        previous_end = end
        forecast_hours = [int(value) for value in generation["forecast_hours"]]
        if forecast_hours != sorted(set(forecast_hours)):
            raise ValueError("forecast hours are not strictly increasing")
        if forecast_hours[0] != 0 or forecast_hours[-1] != 48:
            raise ValueError("GEFS retained lead window must be 0 through 48h")
    for cycle in cycles:
        generation_for(config, cycle)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--start", default="")
    parser.add_argument("--end", default="")
    parser.add_argument("--workers", type=int, default=0)
    parser.add_argument("--max-cycles", type=int, default=0)
    parser.add_argument("--discovery-only", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = quality.load_json(args.config.resolve())
    quality.validate_config_missing_tokens(config)
    stations = quality.load_json(
        ROOT / config["station_catalog_source"]
    )["stations"]
    start = parse_utc(args.start or config["history_start_utc"])
    end = parse_utc(args.end or config["history_end_utc"])
    cycles = cycle_values(start, end, config["cycle_hours_utc"])
    validate_generation_coverage(config, cycles)
    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    terminal_path = output_dir / "terminal_records.jsonl"
    terminal = load_terminal(terminal_path, config, stations)
    pending = [
        cycle for cycle in cycles if quality.iso_utc(cycle) not in terminal
    ]
    generation_counts: dict[str, int] = {}
    expected_projection_count = 0
    for cycle in cycles:
        generation = generation_for(config, cycle)
        key = str(generation["generation"])
        generation_counts[key] = generation_counts.get(key, 0) + 1
        expected_projection_count += (
            len(generation_members(generation))
            * len(generation["forecast_hours"])
        )
    discovery = {
        "schema_version": SCHEMA_VERSION,
        "collection_id": config["collection_id"],
        "generated_at_utc": quality.iso_utc(quality.utc_now()),
        "config_canonical_sha256": quality.object_sha256(config),
        "station_catalog_canonical_sha256": quality.object_sha256(stations),
        "history_start_utc": quality.iso_utc(start),
        "history_end_utc": quality.iso_utc(end),
        "expected_cycle_count": len(cycles),
        "expected_projection_count": expected_projection_count,
        "station_count": len(stations),
        "generation_cycle_counts": dict(sorted(generation_counts.items())),
        "raw_grib_retention": config["quality_contract"][
            "raw_grib_retention"
        ],
        "raw_grib_range_hash_retention": config["quality_contract"][
            "raw_grib_range_hash_retention"
        ],
    }
    quality.atomic_write_json(
        output_dir / "discovery_manifest.json", discovery
    )
    if args.discovery_only:
        print(json.dumps(discovery, indent=2, sort_keys=True))
        return 0
    if args.max_cycles:
        pending = pending[: args.max_cycles]
    workers = args.workers or int(
        config["network"]["cycle_worker_count"]
    )
    completed = 0
    with ThreadPoolExecutor(max_workers=max(1, workers)) as executor:
        futures = {
            executor.submit(
                collect_cycle, config, stations, output_dir, cycle
            ): cycle
            for cycle in pending
        }
        for future in as_completed(futures):
            row = future.result()
            quality.append_jsonl(terminal_path, [row])
            completed += 1
            if completed == 1 or completed % 10 == 0:
                terminal = load_terminal(
                    terminal_path, config, stations
                )
                current = progress_manifest(
                    config, stations, cycles, terminal
                )
                quality.atomic_write_json(
                    output_dir / "progress.json", current
                )
                print(
                    json.dumps(
                        {
                            "completed_this_run": completed,
                            "pending_at_start": len(pending),
                            "latest_cycle_utc": row["model_cycle_utc"],
                            "latest_status": row["status"],
                            "terminal_cycle_count": current[
                                "terminal_cycle_count"
                            ],
                        },
                        sort_keys=True,
                    ),
                    flush=True,
                )
    terminal = load_terminal(terminal_path, config, stations)
    final = progress_manifest(config, stations, cycles, terminal)
    quality.atomic_write_json(output_dir / "progress.json", final)
    print(json.dumps(final, indent=2, sort_keys=True))
    return 0 if final["coverage_complete"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
