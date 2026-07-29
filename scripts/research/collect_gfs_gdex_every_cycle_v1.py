"""Collect compact station-level GFS trajectories from the GDEX archive.

Each forecast lead is read through the official THREDDS NCSS service as one
small 2 m temperature grid covering all configured stations. The collector
retains exact source-file and subset identities but discards source GRIB and
NetCDF payloads after decoding.

Archive Last-Modified timestamps are not historical publication certificates.
Decision-time research must apply a separately locked availability rule.
"""

from __future__ import annotations

import argparse
import gzip
import io
import json
import math
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlencode

import numpy as np
import requests
from requests.adapters import HTTPAdapter
from scipy.io import netcdf_file
from urllib3.util.retry import Retry


ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import intraday_data_quality as quality  # noqa: E402


DEFAULT_CONFIG = ROOT / "configs/gfs_gdex_every_cycle_v1.json"
DEFAULT_OUTPUT = ROOT / "data/raw/intraday_data_foundation_v1/gfs_gdex"
SCHEMA_VERSION = 1
THREAD_STATE = threading.local()


@dataclass(frozen=True)
class SourceIdentity:
    url: str
    last_modified_utc: str
    content_length: int
    accept_ranges: str
    accessed_at_utc: str
    http_status: int


@dataclass(frozen=True)
class SubsetObject:
    url: str
    content_length: int
    payload_sha256: str
    content_disposition: str
    accessed_at_utc: str
    http_status: int
    payload: bytes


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
        raise ValueError("GFS cycle must be an exact UTC hour")
    return parsed


def cycle_values(
    start: datetime, end: datetime, cycle_hours: Iterable[int]
) -> list[datetime]:
    if end < start:
        raise ValueError("history end precedes history start")
    allowed = {int(hour) for hour in cycle_hours}
    if allowed != {0, 6, 12, 18}:
        raise ValueError("GFS cycle hours must be 00/06/12/18 UTC")
    cycles: list[datetime] = []
    cursor = start
    while cursor <= end:
        if cursor.hour in allowed:
            cycles.append(cursor)
        cursor += timedelta(hours=1)
    if not cycles or cycles[0] != start or cycles[-1] != end:
        raise ValueError("history bounds must be configured GFS cycles")
    return cycles


def deterministic_gzip(payload: bytes) -> bytes:
    return gzip.compress(payload, compresslevel=9, mtime=0)


def build_session(config: dict[str, Any]) -> requests.Session:
    attempts = int(config["network"]["request_attempts"])
    retry = Retry(
        total=attempts - 1,
        connect=attempts - 1,
        read=attempts - 1,
        status=attempts - 1,
        allowed_methods=frozenset({"GET", "HEAD"}),
        status_forcelist=(408, 425, 429, 500, 502, 503, 504),
        backoff_factor=float(config["network"]["retry_backoff_seconds"]),
        respect_retry_after_header=True,
        raise_on_status=False,
    )
    session = requests.Session()
    session.mount("https://", HTTPAdapter(max_retries=retry))
    session.headers.update(
        {
            "User-Agent": "kalshi-weather-research/gfs-gdex-v1",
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


def source_paths(
    config: dict[str, Any], cycle: datetime, forecast_hour: int
) -> tuple[str, str]:
    date_path = cycle.strftime("%Y/%Y%m%d")
    filename = config["source"]["file_name_template"].format(
        cycle=cycle.strftime("%Y%m%d%H"),
        forecast_hour=forecast_hour,
    )
    relative = f"{date_path}/{filename}"
    return (
        f"{config['source']['file_server_base_url']}/{relative}",
        f"{config['source']['ncss_base_url']}/{relative}",
    )


def fetch_source_identity(
    config: dict[str, Any], url: str
) -> SourceIdentity:
    accessed = quality.iso_utc(quality.utc_now())
    confirmations = int(
        config["network"]["source_not_listed_confirmation_attempts"]
    )
    response: requests.Response | None = None
    for attempt in range(confirmations):
        try:
            response = thread_session(config).head(
                url,
                timeout=int(config["network"]["request_timeout_seconds"]),
            )
        except requests.RequestException as exc:
            raise CollectionFailure(
                "source_request_failed",
                f"source_head_failed:{type(exc).__name__}:{url}",
            ) from exc
        if response.status_code != 404:
            break
        if attempt + 1 < confirmations:
            time.sleep(
                float(config["network"]["retry_backoff_seconds"])
                * (attempt + 1)
            )
    assert response is not None
    if response.status_code == 404:
        raise CollectionFailure(
            "source_not_listed",
            f"source_returned_http_404_after_{confirmations}_confirmations:"
            f"{url}",
        )
    if response.status_code != 200:
        raise CollectionFailure(
            "source_request_failed",
            f"source_returned_http_{response.status_code}:{url}",
        )
    modified_raw = str(response.headers.get("Last-Modified") or "")
    length_raw = str(response.headers.get("Content-Length") or "")
    accept_ranges = str(response.headers.get("Accept-Ranges") or "")
    try:
        modified = parsedate_to_datetime(modified_raw).astimezone(timezone.utc)
        length = int(length_raw)
    except (TypeError, ValueError) as exc:
        raise CollectionFailure(
            "source_identity_invalid", f"source_headers_invalid:{url}"
        ) from exc
    if length <= 0 or accept_ranges.lower() != "bytes":
        raise CollectionFailure(
            "source_identity_invalid", f"source_identity_incomplete:{url}"
        )
    return SourceIdentity(
        url=url,
        last_modified_utc=quality.iso_utc(modified),
        content_length=length,
        accept_ranges=accept_ranges,
        accessed_at_utc=accessed,
        http_status=response.status_code,
    )


def subset_query(
    config: dict[str, Any], ncss_url: str
) -> tuple[str, dict[str, str]]:
    source = config["source"]
    bounds = source["subset_bounds"]
    params = {
        "var": str(source["variable"]),
        "north": str(bounds["north"]),
        "south": str(bounds["south"]),
        "west": str(bounds["west"]),
        "east": str(bounds["east"]),
        "vertCoord": str(source["level_meters"]),
        "accept": str(source["subset_format"]),
    }
    return f"{ncss_url}?{urlencode(params)}", params


def fetch_subset(
    config: dict[str, Any], ncss_url: str
) -> SubsetObject:
    exact_url, params = subset_query(config, ncss_url)
    accessed = quality.iso_utc(quality.utc_now())
    try:
        response = thread_session(config).get(
            ncss_url,
            params=params,
            timeout=int(config["network"]["request_timeout_seconds"]),
        )
    except requests.RequestException as exc:
        raise CollectionFailure(
            "source_request_failed",
            f"subset_get_failed:{type(exc).__name__}:{ncss_url}",
        ) from exc
    if response.status_code == 404:
        raise CollectionFailure(
            "source_request_failed",
            f"subset_index_temporarily_unavailable_http_404:{ncss_url}",
        )
    if response.status_code != 200:
        body = response.content[:200].decode("utf-8", errors="replace")
        raise CollectionFailure(
            "source_request_failed",
            f"subset_returned_http_{response.status_code}:{body}",
        )
    payload = bytes(response.content)
    length_raw = str(response.headers.get("Content-Length") or "")
    try:
        length = int(length_raw)
    except ValueError as exc:
        raise CollectionFailure(
            "source_identity_invalid", "subset_content_length_invalid"
        ) from exc
    if length != len(payload) or len(payload) < 1000:
        raise CollectionFailure(
            "source_payload_invalid", "subset_content_length_mismatch"
        )
    if not payload.startswith(b"CDF"):
        raise CollectionFailure(
            "source_payload_invalid", "subset_is_not_classic_netcdf"
        )
    return SubsetObject(
        url=exact_url,
        content_length=length,
        payload_sha256=quality.bytes_sha256(payload),
        content_disposition=str(
            response.headers.get("Content-Disposition") or ""
        ),
        accessed_at_utc=accessed,
        http_status=response.status_code,
        payload=payload,
    )


def text_attribute(value: Any) -> str:
    if isinstance(value, bytes):
        return value.decode("ascii")
    return str(value)


def haversine_km(
    lat1: float, lon1: float, lat2: float, lon2: float
) -> float:
    radius = 6371.0088
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = (
        math.sin(dphi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    )
    return radius * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def decode_subset(
    payload: bytes,
    config: dict[str, Any],
    stations: dict[str, Any],
    cycle: datetime,
    forecast_hour: int,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    try:
        with netcdf_file(io.BytesIO(payload), "r", mmap=False) as dataset:
            variable_name = str(config["source"]["variable"])
            variable = dataset.variables[variable_name]
            dimensions = tuple(variable.dimensions)
            if "latitude" not in dimensions or "longitude" not in dimensions:
                raise CollectionFailure(
                    "source_identity_invalid",
                    "temperature_variable_lacks_lat_lon_axes",
                )
            height_dimensions = [
                name for name in dimensions if name.startswith("height")
            ]
            time_dimensions = [
                name for name in dimensions if name.startswith("time")
            ]
            if len(height_dimensions) != 1 or len(time_dimensions) != 1:
                raise CollectionFailure(
                    "source_identity_invalid",
                    "temperature_variable_axes_invalid",
                )
            height_name = height_dimensions[0]
            time_name = time_dimensions[0]
            latitudes = np.asarray(
                dataset.variables["latitude"].data, dtype=float
            ).copy()
            longitudes = np.asarray(
                dataset.variables["longitude"].data, dtype=float
            ).copy()
            heights = np.asarray(
                dataset.variables[height_name].data, dtype=float
            ).copy()
            times = np.asarray(
                dataset.variables[time_name].data, dtype=float
            ).copy()
            reftime = float(np.asarray(dataset.variables["reftime"].data))
            values = np.asarray(variable.data, dtype=float).copy()
            units = text_attribute(getattr(variable, "units", ""))
            time_units = text_attribute(
                getattr(dataset.variables[time_name], "units", "")
            )
            reference_units = text_attribute(
                getattr(dataset.variables["reftime"], "units", "")
            )
        expected_units = (
            f"Hour since {cycle.strftime('%Y-%m-%dT%H:%M:%SZ')}"
        )
        resolution = float(config["source"]["grid_resolution_degrees"])
        expected_shape = (
            1,
            1,
            len(latitudes),
            len(longitudes),
        )
        if (
            values.shape != expected_shape
            or units != "K"
            or heights.shape != (1,)
            or not math.isclose(
                float(heights[0]),
                float(config["source"]["level_meters"]),
            )
            or times.shape != (1,)
            or not math.isclose(float(times[0]), forecast_hour)
            or not math.isclose(reftime, 0.0)
            or time_units != expected_units
            or reference_units != expected_units
            or len(latitudes) < 2
            or len(longitudes) < 2
            or not np.allclose(np.abs(np.diff(latitudes)), resolution)
            or not np.allclose(np.abs(np.diff(longitudes)), resolution)
        ):
            raise CollectionFailure(
                "source_identity_invalid",
                "embedded_netcdf_identity_mismatch",
            )
        station_values: dict[str, dict[str, Any]] = {}
        grid = values[0, 0]
        for station in sorted(stations):
            target = stations[station]
            target_lat = float(target["lat"])
            target_lon = float(target["lon"])
            target_lon_360 = target_lon % 360
            lat_index = int(np.argmin(np.abs(latitudes - target_lat)))
            lon_index = int(np.argmin(np.abs(longitudes - target_lon_360)))
            grid_lat = float(latitudes[lat_index])
            grid_lon_360 = float(longitudes[lon_index])
            grid_lon = (
                grid_lon_360 - 360
                if grid_lon_360 > 180
                else grid_lon_360
            )
            kelvin = float(grid[lat_index, lon_index])
            distance = haversine_km(
                target_lat, target_lon, grid_lat, grid_lon
            )
            if not all(
                math.isfinite(value)
                for value in (kelvin, grid_lat, grid_lon, distance)
            ) or not 180 <= kelvin <= 340:
                raise CollectionFailure(
                    "decode_failed", f"invalid_station_value:{station}"
                )
            station_values[station] = {
                "temperature_2m_kelvin": round(kelvin, 4),
                "temperature_2m_f": round(
                    (kelvin - 273.15) * 9.0 / 5.0 + 32.0, 4
                ),
                "grid_lat": round(grid_lat, 6),
                "grid_lon": round(grid_lon, 6),
                "grid_lat_index_in_subset": lat_index,
                "grid_lon_index_in_subset": lon_index,
                "grid_distance_km": round(distance, 6),
            }
        embedded = {
            "reference_time_utc": quality.iso_utc(cycle),
            "forecast_hour": forecast_hour,
            "valid_time_utc": quality.iso_utc(
                cycle + timedelta(hours=forecast_hour)
            ),
            "variable": variable_name,
            "units": units,
            "level_meters": float(heights[0]),
            "latitude_count": len(latitudes),
            "longitude_count": len(longitudes),
            "latitude_first": float(latitudes[0]),
            "latitude_last": float(latitudes[-1]),
            "longitude_first": float(longitudes[0]),
            "longitude_last": float(longitudes[-1]),
            "grid_resolution_degrees": resolution,
        }
        return station_values, embedded
    except CollectionFailure:
        raise
    except Exception as exc:
        raise CollectionFailure(
            "decode_failed",
            f"netcdf_decode_failed:{type(exc).__name__}",
        ) from exc


def collect_lead(
    config: dict[str, Any],
    stations: dict[str, Any],
    cycle: datetime,
    forecast_hour: int,
) -> dict[str, Any]:
    source_url, ncss_url = source_paths(config, cycle, forecast_hour)
    source = fetch_source_identity(config, source_url)
    subset = fetch_subset(config, ncss_url)
    values, embedded = decode_subset(
        subset.payload, config, stations, cycle, forecast_hour
    )
    return {
        "forecast_hour": forecast_hour,
        "forecast_valid_time_utc": quality.iso_utc(
            cycle + timedelta(hours=forecast_hour)
        ),
        "station_values": values,
        "embedded_netcdf_identity": embedded,
        "source_lineage": {
            "source_url": source.url,
            "source_last_modified_utc": source.last_modified_utc,
            "source_content_length": source.content_length,
            "source_accept_ranges": source.accept_ranges,
            "source_accessed_at_utc": source.accessed_at_utc,
            "source_http_status": source.http_status,
            "subset_url": subset.url,
            "subset_content_length": subset.content_length,
            "subset_payload_sha256": subset.payload_sha256,
            "subset_content_disposition": subset.content_disposition,
            "subset_accessed_at_utc": subset.accessed_at_utc,
            "subset_http_status": subset.http_status,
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
    forecast_hours = [int(value) for value in config["forecast_hours"]]
    try:
        leads = [
            collect_lead(config, stations, cycle, forecast_hour)
            for forecast_hour in forecast_hours
        ]
        if len(leads) != len(forecast_hours):
            raise CollectionFailure(
                "source_payload_invalid", "incomplete_lead_matrix"
            )
        station_rows: list[dict[str, Any]] = []
        for station in sorted(stations):
            first = leads[0]["station_values"][station]
            identity_keys = (
                "grid_lat",
                "grid_lon",
                "grid_lat_index_in_subset",
                "grid_lon_index_in_subset",
                "grid_distance_km",
            )
            identity = {key: first[key] for key in identity_keys}
            for lead in leads[1:]:
                observed = lead["station_values"][station]
                if any(observed[key] != identity[key] for key in identity):
                    raise CollectionFailure(
                        "source_identity_invalid",
                        f"station_grid_changed_within_cycle:{station}",
                    )
            station_rows.append(
                {
                    "station": station,
                    "station_lat": float(stations[station]["lat"]),
                    "station_lon": float(stations[station]["lon"]),
                    **identity,
                    "temperature_2m_f": [
                        lead["station_values"][station][
                            "temperature_2m_f"
                        ]
                        for lead in leads
                    ],
                    "temperature_2m_kelvin": [
                        lead["station_values"][station][
                            "temperature_2m_kelvin"
                        ]
                        for lead in leads
                    ],
                }
            )
        run_record = {
            "schema_version": SCHEMA_VERSION,
            "collection_id": config["collection_id"],
            "config_canonical_sha256": quality.object_sha256(config),
            "station_catalog_canonical_sha256": station_hash,
            "collector_sha256": quality.file_sha256(
                Path(__file__).resolve()
            ),
            "model_key": config["source"]["model_key"],
            "model_cycle_utc": quality.iso_utc(cycle),
            "forecast_hours": forecast_hours,
            "forecast_valid_times_utc": [
                quality.iso_utc(cycle + timedelta(hours=hour))
                for hour in forecast_hours
            ],
            "forecast_length": len(forecast_hours),
            "source_archive": config["source"]["archive"],
            "source_variable": config["source"]["variable"],
            "source_level_meters": config["source"]["level_meters"],
            "source_timestamp_interpretation": config["source"][
                "timestamp_interpretation"
            ],
            "availability_certification": config["source"][
                "availability_certification"
            ],
            "source_lineage": [
                {
                    "forecast_hour": lead["forecast_hour"],
                    "embedded_netcdf_identity": lead[
                        "embedded_netcdf_identity"
                    ],
                    **lead["source_lineage"],
                }
                for lead in leads
            ],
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
        terminal = terminal_base(config, station_hash, cycle, "ok", "")
        terminal.update(
            {
                "forecast_length": len(forecast_hours),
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
    validate_terminal(config, terminal)
    return terminal


def validate_terminal(
    config: dict[str, Any], record: dict[str, Any]
) -> None:
    quality.reject_forbidden_tokens(
        record, config["quality_contract"]["forbidden_missing_tokens"]
    )
    status = str(record["status"])
    if status not in set(
        config["quality_contract"]["allowed_terminal_statuses"]
    ):
        raise ValueError(f"unsupported terminal status {status!r}")
    if status == "ok":
        if record["missing_reason"]:
            raise ValueError("successful cycle has missing_reason")
        quality.require_keys(
            record,
            (
                "forecast_length",
                "station_count",
                "stored_object_path",
                "stored_object_sha256",
                "run_record_sha256",
            ),
            "successful GFS terminal record",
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
    status = (
        "incomplete_retry_required"
        if pending
        else (
            "complete_with_source_gaps"
            if counts.get("source_not_listed", 0)
            else "complete"
        )
    )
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


def validate_config(
    config: dict[str, Any], stations: dict[str, Any]
) -> None:
    hours = [int(value) for value in config["forecast_hours"]]
    if hours != list(range(0, 49, 3)):
        raise ValueError("GFS retained lead window must be 0 through 48h")
    bounds = config["source"]["subset_bounds"]
    for station, row in stations.items():
        if not (
            float(bounds["south"])
            <= float(row["lat"])
            <= float(bounds["north"])
            and float(bounds["west"])
            <= float(row["lon"])
            <= float(bounds["east"])
        ):
            raise ValueError(f"station outside NCSS subset: {station}")
    if (
        config["source"]["subset_format"] != "netcdf"
        or config["quality_contract"]["raw_grib_retention"]
        or config["quality_contract"]["raw_subset_retention"]
    ):
        raise ValueError("GFS compact-retention contract is invalid")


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
    validate_config(config, stations)
    start = parse_utc(args.start or config["history_start_utc"])
    end = parse_utc(args.end or config["history_end_utc"])
    cycles = cycle_values(start, end, config["cycle_hours_utc"])
    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    terminal_path = output_dir / "terminal_records.jsonl"
    terminal = load_terminal(terminal_path, config, stations)
    pending = [
        cycle for cycle in cycles if quality.iso_utc(cycle) not in terminal
    ]
    discovery = {
        "schema_version": SCHEMA_VERSION,
        "collection_id": config["collection_id"],
        "generated_at_utc": quality.iso_utc(quality.utc_now()),
        "config_canonical_sha256": quality.object_sha256(config),
        "station_catalog_canonical_sha256": quality.object_sha256(stations),
        "history_start_utc": quality.iso_utc(start),
        "history_end_utc": quality.iso_utc(end),
        "expected_cycle_count": len(cycles),
        "expected_lead_projection_count": (
            len(cycles) * len(config["forecast_hours"])
        ),
        "station_count": len(stations),
        "raw_grib_retention": config["quality_contract"][
            "raw_grib_retention"
        ],
        "raw_subset_retention": config["quality_contract"][
            "raw_subset_retention"
        ],
        "raw_subset_hash_retention": config["quality_contract"][
            "raw_subset_hash_retention"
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
                terminal = load_terminal(terminal_path, config, stations)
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
