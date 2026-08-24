"""Collect supplemental multivariable HRRR forecast trajectories.

Requires explicit bounds and bounding safety checks. Does NOT collect temperature.
"""

import argparse
import gzip
import json
import math
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import requests
from numcodecs.blosc import Blosc

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import intraday_data_quality as quality  # noqa: E402

DEFAULT_CONFIG = ROOT / "configs/hrrr_zarr_supplemental_variables_v1.json"
SCHEMA_VERSION = 1


class CollectionFailure(Exception):
    def __init__(self, status: str, detail: str):
        super().__init__(f"{status}: {detail}")
        self.status = status
        self.detail = detail


@dataclass(frozen=True)
class SourceObject:
    url: str
    etag: str
    last_modified_utc: str
    bytes: int
    payload_sha256: str
    payload: bytes
    accessed_at_utc: str
    http_status: int


class NetworkTracker:
    def __init__(self):
        self.lock = threading.Lock()
        self.http_attempts = 0
        self.downloaded_objects = 0
        self.downloaded_bytes = 0

    def reset(self):
        with self.lock:
            self.http_attempts = 0
            self.downloaded_objects = 0
            self.downloaded_bytes = 0

    def record_attempt(self):
        with self.lock:
            self.http_attempts += 1

    def record_download(self, size_bytes: int):
        with self.lock:
            self.downloaded_objects += 1
            self.downloaded_bytes += size_bytes


NETWORK_TRACKER = NetworkTracker()
_thread_local = threading.local()


def thread_session(config: dict[str, Any]) -> requests.Session:
    if not hasattr(_thread_local, "session"):
        session = requests.Session()
        session.headers.update({"User-Agent": "kalshi-weather-research/1.0"})
        # Disable internal urllib3 retries so every HTTP request increments http_attempts exactly once
        adapter = requests.adapters.HTTPAdapter(
            pool_connections=1,
            pool_maxsize=1,
            max_retries=0,
        )
        session.mount("https://", adapter)
        session.mount("http://", adapter)
        _thread_local.session = session
    return _thread_local.session


def fetch_source(
    config: dict[str, Any],
    url: str,
    *,
    missing_is_terminal: bool = True,
) -> SourceObject:
    max_attempts = int(config["network"].get("request_attempts", 3))
    backoff_sec = float(config["network"].get("retry_backoff_seconds", 1.0))
    timeout_sec = int(config["network"].get("request_timeout_seconds", 30))

    response = None
    last_exc = None

    for attempt in range(max_attempts):
        NETWORK_TRACKER.record_attempt()
        try:
            response = thread_session(config).get(url, timeout=timeout_sec)
            if response.status_code == 200:
                break
            if response.status_code == 404 and missing_is_terminal:
                confirmations = int(
                    config["network"].get("source_not_listed_confirmation_attempts", 1)
                )
                if attempt + 1 >= confirmations:
                    break
        except requests.RequestException as exc:
            last_exc = exc

        if attempt + 1 < max_attempts:
            time.sleep(backoff_sec * (attempt + 1))

    if response is None:
        raise CollectionFailure(
            "source_request_failed",
            f"source_get_failed_all_attempts:{type(last_exc).__name__ if last_exc else 'unknown'}",
        ) from last_exc

    if response.status_code == 404 and missing_is_terminal:
        raise CollectionFailure(
            "source_not_listed",
            "zarr_run_source_returned_http_404",
        )

    if response.status_code != 200:
        raise CollectionFailure(
            "source_request_failed",
            f"source_get_returned_http_{response.status_code}",
        )

    payload = bytes(response.content)
    if not payload:
        raise CollectionFailure(
            "source_payload_invalid", "source_returned_empty_payload"
        )

    # Record downloaded objects and bytes ONLY for successful 200 bodies
    NETWORK_TRACKER.record_download(len(payload))

    etag = str(response.headers.get("ETag") or "")
    modified_raw = str(response.headers.get("Last-Modified") or "")
    try:
        modified_utc = (
            datetime.strptime(modified_raw, "%a, %d %b %Y %H:%M:%S %Z")
            .replace(tzinfo=timezone.utc)
            .strftime("%Y-%m-%dT%H:%M:%SZ")
        )
    except ValueError:
        modified_utc = "1970-01-01T00:00:00Z"

    return SourceObject(
        url=url,
        etag=etag,
        last_modified_utc=modified_utc,
        bytes=len(payload),
        payload_sha256=quality.bytes_sha256(payload),
        payload=payload,
        accessed_at_utc=datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        ),
        http_status=response.status_code,
    )


def source_lineage(source: SourceObject) -> dict[str, Any]:
    return {
        "source_url": source.url,
        "source_etag": source.etag,
        "source_last_modified_utc": source.last_modified_utc,
        "source_payload_bytes": source.bytes,
        "source_payload_sha256": source.payload_sha256,
        "source_accessed_at_utc": source.accessed_at_utc,
        "source_http_status": source.http_status,
    }


def array_root(config: dict[str, Any], cycle: datetime) -> str:
    source = config["source"]
    relative = source["array_path_template"].format(
        date=cycle.strftime("%Y%m%d"), hour=cycle.strftime("%H")
    )
    return f"{str(source['base_url']).rstrip('/')}/{relative}"


def selected_station_catalog_object(
    station_catalog: dict[str, Any],
    selected_stations: Iterable[str],
) -> dict[str, Any]:
    catalog_stations = station_catalog.get("stations", station_catalog)
    sorted_selected = sorted(set(selected_stations))
    return {
        station: catalog_stations[station]
        for station in sorted_selected
        if station in catalog_stations
    }


def _validate_single_variable(
    catalog: dict[str, Any],
    var_spec: dict[str, Any],
    config: dict[str, Any],
    forecast_length: int | None,
) -> tuple[dict[str, Any], int]:
    group = str(var_spec["variable_group_path"]).strip("/")
    data_array = str(var_spec["data_array_path"]).strip("/")
    variable_key = f"{group}/{data_array}"
    canonical = var_spec["canonical_name"]

    zarray_key = f"{variable_key}/.zarray"
    zattrs_key = f"{variable_key}/.zattrs"
    if zarray_key not in catalog or zattrs_key not in catalog:
        raise CollectionFailure(
            "source_payload_invalid",
            f"zarr_metadata_lacks_{canonical}_arrays",
        )
    variable = catalog[zarray_key]
    attrs = catalog[zattrs_key]

    shape = [int(value) for value in variable.get("shape", [])]
    chunks = [int(value) for value in variable.get("chunks", [])]
    expected_grid = [
        int(value) for value in config["source"]["expected_grid_shape"]
    ]
    allowed_lengths = {
        int(value) for value in config["source"]["allowed_forecast_lengths"]
    }
    if (
        len(shape) != 3
        or shape[1:] != expected_grid
        or shape[0] not in allowed_lengths
        or chunks != [shape[0], 150, 150]
    ):
        raise CollectionFailure(
            "source_identity_invalid",
            f"zarr_array_shape_or_chunks_mismatch:{canonical}",
        )
    if variable.get("dtype") not in config["source"]["allowed_dtypes"]:
        raise CollectionFailure(
            "source_identity_invalid",
            f"zarr_array_dtype_not_allowed:{canonical}",
        )
    compressor = variable.get("compressor")
    if (
        not isinstance(compressor, dict)
        or compressor.get("id") != "blosc"
        or compressor.get("cname") != "lz4"
        or variable.get("filters") is not None
    ):
        raise CollectionFailure(
            "source_identity_invalid",
            f"zarr_codec_contract_mismatch:{canonical}",
        )
    if attrs.get("_ARRAY_DIMENSIONS") != [
        "time",
        "projection_y_coordinate",
        "projection_x_coordinate",
    ]:
        raise CollectionFailure(
            "source_identity_invalid",
            f"zarr_array_dimensions_mismatch:{canonical}",
        )
    expected_param = [int(value) for value in var_spec["grib_param"]]
    if attrs.get("GRIB_PARAM") != expected_param:
        raise CollectionFailure(
            "source_identity_invalid",
            f"zarr_grib_param_mismatch:{canonical}",
        )
    if var_spec["source_units_origin"] == "zarr_zattrs":
        if attrs.get("units") != var_spec["source_units"]:
            raise CollectionFailure(
                "source_identity_invalid",
                f"zarr_units_mismatch:{canonical}",
            )
    this_length = shape[0]
    if forecast_length is not None and this_length != forecast_length:
        raise CollectionFailure(
            "source_identity_invalid",
            f"zarr_forecast_length_inconsistent:{canonical}",
        )
    return variable, this_length


def metadata_spec(
    config: dict[str, Any], metadata: SourceObject
) -> dict[str, Any]:
    try:
        document = json.loads(metadata.payload)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CollectionFailure(
            "source_payload_invalid", "zarr_metadata_not_valid_json"
        ) from exc
    if document.get("zarr_consolidated_format") != 1:
        raise CollectionFailure(
            "source_payload_invalid", "unsupported_consolidated_zarr_format"
        )
    catalog = document.get("metadata")
    if not isinstance(catalog, dict):
        raise CollectionFailure(
            "source_payload_invalid", "zarr_metadata_lacks_catalog"
        )

    variables = config["source"]["variables"]
    variable_specs: dict[str, dict[str, Any]] = {}
    forecast_length: int | None = None
    for var_spec in variables:
        zarray, forecast_length = _validate_single_variable(
            catalog, var_spec, config, forecast_length
        )
        variable_specs[var_spec["canonical_name"]] = zarray

    first = variables[0]
    group = str(first["variable_group_path"]).strip("/")
    period_key = f"{group}/forecast_period"
    reference_key = f"{group}/forecast_reference_time"
    required_coords = {
        f"{period_key}/.zarray",
        f"{period_key}/.zattrs",
        f"{reference_key}/.zarray",
        f"{reference_key}/.zattrs",
    }
    if not required_coords.issubset(catalog):
        raise CollectionFailure(
            "source_payload_invalid",
            "zarr_metadata_lacks_coordinate_arrays",
        )
    assert forecast_length is not None
    return {
        "catalog": catalog,
        "variable_specs": variable_specs,
        "forecast_period": catalog[f"{period_key}/.zarray"],
        "forecast_reference_time": catalog[f"{reference_key}/.zarray"],
        "forecast_length": forecast_length,
    }


def get_codec(compressor: dict[str, Any]) -> Blosc:
    return Blosc(
        cname=compressor.get("cname", "lz4"),
        clevel=compressor.get("clevel", 5),
        shuffle=compressor.get("shuffle", Blosc.SHUFFLE),
    )


def decode_zarr_payload(payload: bytes, spec: dict[str, Any]) -> Any:
    compressor = spec.get("compressor")
    if compressor is None:
        decoded = payload
    else:
        try:
            decoded = get_codec(compressor).decode(payload)
        except Exception as exc:
            raise CollectionFailure(
                "decode_failed", "zarr_codec_decode_failed"
            ) from exc
    result = np.frombuffer(bytes(decoded), dtype=str(spec["dtype"]))
    shape = tuple(int(value) for value in spec.get("shape", []))
    if shape and result.size != math.prod(shape):
        raise CollectionFailure(
            "decode_failed", "decoded_zarr_element_count_mismatch"
        )
    return result.reshape(shape, order=str(spec.get("order") or "C"))


def validate_coordinates(
    cycle: datetime,
    root: str,
    specification: dict[str, Any],
    config: dict[str, Any],
) -> tuple[list[int], list[dict[str, Any]]]:
    first_var = config["source"]["variables"][0]
    group = str(first_var["variable_group_path"]).strip("/")

    period_source = fetch_source(
        config, f"{root}/{group}/forecast_period/0"
    )
    period_spec = dict(specification["forecast_period"])
    period_spec["shape"] = [specification["forecast_length"]]
    period = decode_zarr_payload(period_source.payload, period_spec)

    ref_source = fetch_source(
        config, f"{root}/{group}/forecast_reference_time/0"
    )
    ref_spec = dict(specification["forecast_reference_time"])
    ref_spec["shape"] = [1]
    reference = decode_zarr_payload(ref_source.payload, ref_spec)

    ref_attrs = specification["catalog"].get(
        f"{group}/forecast_reference_time/.zattrs", {}
    )
    ref_units = str(ref_attrs.get("units", ""))
    if not ref_units.startswith("hours since 1970-01-01"):
        raise CollectionFailure(
            "source_identity_invalid",
            f"unexpected_forecast_reference_units:{ref_units}",
        )

    ref_seconds = float(reference[0]) * 3600.0
    ref_time = datetime.fromtimestamp(ref_seconds, timezone.utc)
    if ref_time != cycle:
        raise CollectionFailure(
            "source_identity_invalid",
            "zarr_forecast_reference_time_mismatches_cycle",
        )
    origin = int(config["source"]["forecast_hour_origin"])
    length = specification["forecast_length"]
    expected_period = [float(h) for h in range(origin, origin + length)]
    if not np.array_equal(period, expected_period):
        raise CollectionFailure(
            "source_identity_invalid", "zarr_forecast_period_array_unexpected"
        )
    lineage = [
        {"source_role": "forecast_period", **source_lineage(period_source)},
        {
            "source_role": "forecast_reference_time",
            **source_lineage(ref_source),
        },
    ]
    return [int(h) for h in expected_period], lineage


def decode_variable_chunk(
    source: SourceObject,
    variable_spec: dict[str, Any],
    chunk_id: str,
    canonical_name: str,
    physical_range: list[float],
) -> Any:
    y_chunk, x_chunk = (int(value) for value in chunk_id.split("."))
    shape = [int(value) for value in variable_spec["shape"]]
    y_size = min(150, shape[1] - y_chunk * 150)
    x_size = min(150, shape[2] - x_chunk * 150)
    if y_size <= 0 or x_size <= 0:
        raise CollectionFailure(
            "source_identity_invalid",
            f"chunk_outside_zarr_grid:{canonical_name}",
        )
    local_spec = dict(variable_spec)
    local_spec["shape"] = [shape[0], y_size, x_size]
    values = decode_zarr_payload(source.payload, local_spec)

    fill_value = variable_spec.get("fill_value")
    if fill_value is not None:
        try:
            fv = float(fill_value)
            if np.any(values == fv):
                raise CollectionFailure(
                    "decode_failed",
                    f"chunk_contains_fill_value:{canonical_name}",
                )
        except (TypeError, ValueError):
            pass

    if not np.all(np.isfinite(values)):
        raise CollectionFailure(
            "decode_failed",
            f"chunk_contains_non_finite_values:{canonical_name}",
        )

    min_val, max_val = physical_range
    if np.any((values < min_val) | (values > max_val)):
        raise CollectionFailure(
            "decode_failed",
            f"chunk_violates_physical_range:{canonical_name}",
        )
    return values


def convert_values(
    raw: list[float],
    field_spec: dict[str, Any],
) -> list[float]:
    conversion = str(field_spec.get("conversion", "identity"))
    digits = field_spec.get("round_digits")
    if conversion == "identity":
        result = [float(value) for value in raw]
    elif conversion == "K_to_F":
        result = [(value - 273.15) * 9.0 / 5.0 + 32.0 for value in raw]
    else:
        raise ValueError(f"unsupported conversion: {conversion}")
    if digits is not None:
        result = [round(value, int(digits)) for value in result]
    return result


def timestamp_classification(
    cycle: datetime, sources: Iterable[dict[str, Any]]
) -> dict[str, Any]:
    latest = cycle
    near_operational = True
    for source in sources:
        modified = datetime.strptime(
            source["source_last_modified_utc"], "%Y-%m-%dT%H:%M:%SZ"
        ).replace(tzinfo=timezone.utc)
        if modified > latest:
            latest = modified
    if (latest - cycle) > timedelta(hours=24):
        near_operational = False
    return {
        "latest_archive_object_last_modified_utc": latest.strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        ),
        "native_model_publication_timestamp_certified": False,
        "archive_timestamp_class": (
            "near_operational_zarr_conversion"
            if near_operational
            else "historical_zarr_conversion"
        ),
        "zarr_conversion_timestamp_near_operational": near_operational,
    }


def collect_cycle(
    cycle: datetime,
    config: dict[str, Any],
    grid_map: dict[str, Any],
    station_catalog: dict[str, Any],
    output_dir: Path,
    *,
    discovery_only: bool = False,
    stations_to_process: list[str] | None = None,
) -> tuple[dict[str, Any], str, bytes]:
    config_hash = quality.object_sha256(config)
    grid_hash = quality.object_sha256(grid_map)
    collector_hash = quality.file_sha256(Path(__file__).resolve())
    
    requested_stations = (
        sorted(set(stations_to_process))
        if stations_to_process
        else sorted(grid_map["stations"].keys())
    )
    sel_catalog_obj = selected_station_catalog_object(station_catalog, requested_stations)
    selected_catalog_hash = quality.object_sha256(sel_catalog_obj)

    variables = config["source"]["variables"]
    variable_names = [var["canonical_name"] for var in variables]

    if "temperature_2m" in variable_names:
        raise ValueError("Supplemental collector must NOT extract temperature.")

    matched_grid_stations = {
        s: grid_map["stations"][s]
        for s in requested_stations
        if s in grid_map["stations"]
    }
    if not matched_grid_stations:
        raise CollectionFailure(
            "source_identity_invalid", "no_requested_stations_found_in_grid_map"
        )

    root = array_root(config, cycle)
    try:
        metadata = fetch_source(config, f"{root}/.zmetadata")
        specification = metadata_spec(config, metadata)
        forecast_hours, coordinate_lineage = validate_coordinates(
            cycle, root, specification, config
        )

        if discovery_only:
            summary = {
                "collection_id": config["collection_id"],
                "cycle": cycle.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "forecast_length": len(forecast_hours),
                "variable_names": variable_names,
                "status": "ok",
            }
            return summary, "", b""

        stations_by_chunk: dict[str, list[str]] = {}
        for station, mapping in matched_grid_stations.items():
            stations_by_chunk.setdefault(
                str(mapping["chunk_id"]), []
            ).append(station)

        all_chunks: dict[str, dict[str, Any]] = {
            var["canonical_name"]: {} for var in variables
        }
        chunk_lineage: list[dict[str, Any]] = []

        def load_chunk(
            var_spec: dict[str, Any],
            chunk_id: str,
        ) -> tuple[str, str, SourceObject, Any]:
            group = str(var_spec["variable_group_path"]).strip("/")
            data_array = str(var_spec["data_array_path"]).strip("/")
            url = f"{root}/{group}/{data_array}/0.{chunk_id}"
            source = fetch_source(config, url)
            canonical = var_spec["canonical_name"]
            zarray = specification["variable_specs"][canonical]
            physical_range = var_spec["physical_range"]
            values = decode_variable_chunk(
                source, zarray, chunk_id, canonical, physical_range
            )
            return canonical, chunk_id, source, values

        workers = min(
            int(config["network"]["chunk_worker_count"]),
            max(1, len(stations_by_chunk) * len(variables)),
        )
        with ThreadPoolExecutor(max_workers=max(1, workers)) as executor:
            futures = {}
            for var_spec in variables:
                for chunk_id in stations_by_chunk:
                    futures[
                        executor.submit(load_chunk, var_spec, chunk_id)
                    ] = (var_spec["canonical_name"], chunk_id)
            for future in as_completed(futures):
                canonical, chunk_id, source, values = future.result()
                all_chunks[canonical][chunk_id] = values
                if config["quality_contract"]["raw_chunk_hash_retention"]:
                    chunk_lineage.append(
                        {
                            "source_role": f"{canonical}_chunk",
                            "chunk_id": chunk_id,
                            **source_lineage(source),
                        }
                    )

        catalog_stations = station_catalog.get("stations", station_catalog)
        station_records: list[dict[str, Any]] = []
        for station in sorted(matched_grid_stations):
            mapping = matched_grid_stations[station]
            cat = catalog_stations[station]
            record: dict[str, Any] = {
                "station": station,
                "station_lat": float(cat["lat"]),
                "station_lon": float(cat["lon"]),
                "grid_y": int(mapping["grid_y"]),
                "grid_x": int(mapping["grid_x"]),
                "grid_lat": float(mapping["grid_lat"]),
                "grid_lon": float(mapping["grid_lon"]),
                "chunk_id": str(mapping["chunk_id"]),
                "in_chunk_y": int(mapping["in_chunk_y"]),
                "in_chunk_x": int(mapping["in_chunk_x"]),
            }
            for var_spec in variables:
                canonical = var_spec["canonical_name"]
                raw_values = all_chunks[canonical][str(mapping["chunk_id"])][
                    :,
                    int(mapping["in_chunk_y"]),
                    int(mapping["in_chunk_x"]),
                ]
                raw_list = [float(value) for value in raw_values.tolist()]
                for field_name, field_spec in var_spec[
                    "output_fields"
                ].items():
                    record[field_name] = convert_values(raw_list, field_spec)
            station_records.append(record)

        lineage = [
            {
                "source_role": "consolidated_metadata",
                **source_lineage(metadata),
            },
            *coordinate_lineage,
            *sorted(
                chunk_lineage,
                key=lambda row: (row["source_role"], row["chunk_id"]),
            ),
        ]
        timestamp = timestamp_classification(cycle, lineage)
        run_record = {
            "schema_version": SCHEMA_VERSION,
            "collection_id": config["collection_id"],
            "model_key": config["source"]["model_key"],
            "model_cycle_utc": cycle.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "grid_map_canonical_sha256": grid_hash,
            "config_canonical_sha256": config_hash,
            "selected_station_catalog_canonical_sha256": selected_catalog_hash,
            "collector_sha256": collector_hash,
            "recorded_at_utc": datetime.now(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            ),
            "station_count": len(station_records),
            "forecast_hours": forecast_hours,
            "forecast_valid_times_utc": [
                (cycle + timedelta(hours=hour)).strftime("%Y-%m-%dT%H:%M:%SZ")
                for hour in forecast_hours
            ],
            "forecast_length": len(forecast_hours),
            "variable_count": len(variables),
            "variable_names": variable_names,
            "source_archive": config["source"]["archive"],
            "source_array_root": root,
            "source_variables": variable_names,
            "source_lineage": lineage,
            "source_chunk_count": len(chunk_lineage),
            "source_timestamp_interpretation": config["source"][
                "timestamp_interpretation"
            ],
            "availability_certification": config["source"][
                "availability_certification"
            ],
            **timestamp,
            "stations": station_records,
        }
        quality.reject_forbidden_tokens(
            run_record, config["quality_contract"]["forbidden_missing_tokens"]
        )

        serialized = quality.canonical_json_bytes(run_record)
        compressed = gzip.compress(serialized, mtime=0)
        maximum_bytes = int(
            config["quality_contract"]["max_compressed_run_bytes"]
        )
        if len(compressed) > maximum_bytes:
            raise CollectionFailure(
                "source_payload_invalid", "compressed_run_exceeds_storage_cap"
            )
        run_hash = quality.bytes_sha256(serialized)
        run_id = cycle.strftime("%Y%m%dT%H%MZ")
        relative = (
            Path("runs")
            / cycle.strftime("%Y/%m/%d")
            / f"{run_id}.{run_hash}.json.gz"
        )
        terminal_record = {
            "schema_version": SCHEMA_VERSION,
            "collection_id": config["collection_id"],
            "config_canonical_sha256": config_hash,
            "grid_map_canonical_sha256": grid_hash,
            "selected_station_catalog_canonical_sha256": selected_catalog_hash,
            "collector_sha256": collector_hash,
            "model_key": config["source"]["model_key"],
            "model_cycle_utc": cycle.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "recorded_at_utc": datetime.now(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            ),
            "status": "ok",
            "missing_reason": "",
            "forecast_length": len(forecast_hours),
            "station_count": len(station_records),
            "variable_count": len(variables),
            "source_chunk_count": len(chunk_lineage),
            "source_array_root": root,
            "source_metadata_sha256": metadata.payload_sha256,
            "stored_object_path": relative.as_posix(),
            "stored_object_bytes": len(compressed),
            "stored_object_sha256": quality.bytes_sha256(compressed),
            "run_record_sha256": run_hash,
            **timestamp,
        }
        return terminal_record, relative.as_posix(), compressed
    except CollectionFailure as exc:
        record = {
            "schema_version": SCHEMA_VERSION,
            "collection_id": config["collection_id"],
            "config_canonical_sha256": config_hash,
            "grid_map_canonical_sha256": grid_hash,
            "selected_station_catalog_canonical_sha256": selected_catalog_hash,
            "collector_sha256": collector_hash,
            "model_key": config["source"]["model_key"],
            "model_cycle_utc": cycle.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "recorded_at_utc": datetime.now(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            ),
            "status": exc.status,
            "missing_reason": exc.detail,
        }
        return record, "", b""


def cycle_values(start: datetime, end: datetime) -> list[datetime]:
    cycles = []
    current = start
    while current <= end:
        cycles.append(current)
        current += timedelta(hours=1)
    return cycles


def load_terminal(
    path: Path,
    config: dict[str, Any],
    grid_map: dict[str, Any],
    station_catalog: dict[str, Any],
    selected_stations: Iterable[str],
    output_dir: Path,
) -> tuple[dict[str, str], list[str]]:
    terminal: dict[str, str] = {}
    restored_cycles_utc: list[str] = []
    if not path.is_file():
        return terminal, []

    sel_catalog_obj = selected_station_catalog_object(station_catalog, selected_stations)
    expected_lineage = (
        quality.object_sha256(config),
        quality.object_sha256(grid_map),
        quality.object_sha256(sel_catalog_obj),
        quality.file_sha256(Path(__file__).resolve()),
    )

    with open(path, "r", encoding="utf-8") as file:
        for line in file:
            if not line.strip():
                continue
            row = json.loads(line)
            cycle = str(row.get("model_cycle_utc") or "")
            status = str(row.get("status") or "")

            if status != "ok":
                terminal.pop(cycle, None)
                if cycle in restored_cycles_utc:
                    restored_cycles_utc.remove(cycle)
                continue

            observed_lineage = (
                row.get("config_canonical_sha256"),
                row.get("grid_map_canonical_sha256"),
                row.get("selected_station_catalog_canonical_sha256"),
                row.get("collector_sha256"),
            )
            if observed_lineage != expected_lineage:
                terminal.pop(cycle, None)
                if cycle in restored_cycles_utc:
                    restored_cycles_utc.remove(cycle)
                continue

            rel_path = str(row.get("stored_object_path") or "")
            art_path = output_dir / rel_path
            if not rel_path or not art_path.is_file():
                terminal.pop(cycle, None)
                if cycle in restored_cycles_utc:
                    restored_cycles_utc.remove(cycle)
                continue

            art_bytes = art_path.read_bytes()
            if len(art_bytes) != row.get("stored_object_bytes"):
                terminal.pop(cycle, None)
                if cycle in restored_cycles_utc:
                    restored_cycles_utc.remove(cycle)
                continue

            if quality.bytes_sha256(art_bytes) != row.get("stored_object_sha256"):
                terminal.pop(cycle, None)
                if cycle in restored_cycles_utc:
                    restored_cycles_utc.remove(cycle)
                continue

            try:
                raw_payload = gzip.decompress(art_bytes)
            except Exception:
                terminal.pop(cycle, None)
                if cycle in restored_cycles_utc:
                    restored_cycles_utc.remove(cycle)
                continue

            if quality.bytes_sha256(raw_payload) != row.get("run_record_sha256"):
                terminal.pop(cycle, None)
                if cycle in restored_cycles_utc:
                    restored_cycles_utc.remove(cycle)
                continue

            try:
                payload = json.loads(raw_payload.decode("utf-8"))
            except Exception:
                terminal.pop(cycle, None)
                if cycle in restored_cycles_utc:
                    restored_cycles_utc.remove(cycle)
                continue

            if payload.get("model_cycle_utc") != cycle or payload.get("collection_id") != config["collection_id"]:
                terminal.pop(cycle, None)
                if cycle in restored_cycles_utc:
                    restored_cycles_utc.remove(cycle)
                continue

            terminal[cycle] = "ok"
            if cycle not in restored_cycles_utc:
                restored_cycles_utc.append(cycle)

    return terminal, sorted(restored_cycles_utc)


def atomic_write_manifest(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(f"{path.suffix}.tmp")
    tmp_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    tmp_path.replace(path)


def main():
    start_time = time.time()
    NETWORK_TRACKER.reset()

    parser = argparse.ArgumentParser(
        description="Supplemental HRRR Variable Collector"
    )
    parser.add_argument(
        "--config",
        type=str,
        default=str(DEFAULT_CONFIG),
        help="Path to JSON configuration.",
    )
    parser.add_argument(
        "--output",
        type=str,
        required=True,
        help="Path to output directory.",
    )
    parser.add_argument(
        "--start",
        type=str,
        required=True,
        help="Start UTC cycle (YYYY-MM-DDTHH:MM:SSZ).",
    )
    parser.add_argument(
        "--end",
        type=str,
        required=True,
        help="End UTC cycle (YYYY-MM-DDTHH:MM:SSZ).",
    )
    parser.add_argument(
        "--stations",
        type=str,
        required=True,
        help="Comma-separated list of station IDs to collect.",
    )
    parser.add_argument(
        "--allow-large-run",
        action="store_true",
        help="Allow collections exceeding 744 cycles.",
    )
    parser.add_argument(
        "--discovery-only",
        action="store_true",
        help="Only fetch metadata, skip chunk downloads.",
    )
    args = parser.parse_args()

    config_path = Path(args.config)
    if not config_path.is_file():
        print(f"Error: Config file not found: {config_path}")
        sys.exit(1)

    with open(config_path, "r", encoding="utf-8") as file:
        config = json.load(file)

    hist_start = datetime.strptime(config["history_start_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    hist_end = datetime.strptime(config["history_end_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)

    # Date and request validations BEFORE ANY NETWORK CALL
    try:
        start_dt = datetime.strptime(args.start, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        end_dt = datetime.strptime(args.end, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        print("Error: --start and --end must be in format YYYY-MM-DDTHH:MM:SSZ")
        sys.exit(1)

    if start_dt > end_dt:
        print(f"Error: start ({start_dt}) cannot be later than end ({end_dt})")
        sys.exit(1)

    if start_dt < hist_start:
        print(f"Error: start ({start_dt}) is before history_start_utc ({hist_start})")
        sys.exit(1)

    if end_dt > hist_end:
        print(f"Error: end ({end_dt}) is after history_end_utc ({hist_end})")
        sys.exit(1)

    raw_stations = [s.strip() for s in args.stations.split(",") if s.strip()]
    if not raw_stations:
        print("Error: --stations parameter cannot be empty.")
        sys.exit(1)

    if len(raw_stations) != len(set(raw_stations)):
        print(f"Error: Duplicate stations detected in input: {raw_stations}")
        sys.exit(1)

    with open(ROOT / config["grid_map_source"], "r", encoding="utf-8") as file:
        grid_map = json.load(file)
    with open(ROOT / config["station_catalog_source"], "r", encoding="utf-8") as file:
        station_catalog = json.load(file)

    catalog_stations = station_catalog.get("stations", station_catalog)
    grid_stations = grid_map.get("stations", {})

    for st in raw_stations:
        if st not in catalog_stations or st not in grid_stations:
            print(f"Error: Unknown station '{st}' not present in station catalog or grid map.")
            sys.exit(1)

    stations = sorted(raw_stations)
    cycles = cycle_values(start_dt, end_dt)
    expected_cycles_utc = [c.strftime("%Y-%m-%dT%H:%M:%SZ") for c in cycles]

    if len(cycles) > 744 and not args.allow_large_run:
        print(f"Error: Run size {len(cycles)} exceeds 744 limit. Use --allow-large-run to override.")
        sys.exit(1)

    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    config_hash = quality.object_sha256(config)
    grid_hash = quality.object_sha256(grid_map)
    sel_cat_obj = selected_station_catalog_object(station_catalog, stations)
    sel_cat_hash = quality.object_sha256(sel_cat_obj)
    collector_hash = quality.file_sha256(Path(__file__).resolve())

    lineage_hashes = {
        "config_canonical_sha256": config_hash,
        "grid_map_canonical_sha256": grid_hash,
        "selected_station_catalog_canonical_sha256": sel_cat_hash,
        "collector_sha256": collector_hash,
    }

    if args.discovery_only:
        print("Discovery-only mode enabled.")
        disc_ok = 0
        disc_failed = 0
        reasons: dict[str, int] = {}
        for cycle in cycles:
            summary, _, _ = collect_cycle(
                cycle,
                config,
                grid_map,
                station_catalog,
                output_dir,
                discovery_only=True,
                stations_to_process=stations,
            )
            st = summary.get("status", "unknown")
            print(f"Cycle {cycle.strftime('%Y-%m-%dT%H:%M:%SZ')}: status={st}")
            if st == "ok":
                disc_ok += 1
            else:
                disc_failed += 1
                reasons[st] = reasons.get(st, 0) + 1

        disc_manifest = {
            "schema_version": SCHEMA_VERSION,
            "mode": "discovery_only",
            "requested_start_utc": args.start,
            "requested_end_utc": args.end,
            "expected_cycles": len(cycles),
            "ok_cycles": disc_ok,
            "failed_cycles": disc_failed,
            "http_attempts": NETWORK_TRACKER.http_attempts,
            "downloaded_objects": NETWORK_TRACKER.downloaded_objects,
            "downloaded_bytes": NETWORK_TRACKER.downloaded_bytes,
            "runtime_seconds": round(time.time() - start_time, 4),
            "exact_lineage_hashes": lineage_hashes,
            "failure_reasons_grouped_by_status": reasons,
        }
        atomic_write_manifest(output_dir / "discovery_manifest.json", disc_manifest)
        if disc_failed > 0:
            sys.exit(1)
        sys.exit(0)

    terminal_path = output_dir / "terminal_records.jsonl"
    terminal_statuses, restored_cycles_utc = load_terminal(
        terminal_path, config, grid_map, station_catalog, stations, output_dir
    )
    
    pending = [
        c
        for c in cycles
        if c.strftime("%Y-%m-%dT%H:%M:%SZ") not in terminal_statuses
    ]

    collected_cycles_utc: list[str] = []
    failed_cycles_utc: list[str] = []
    failure_reasons: dict[str, int] = {}

    non_ok_count = 0
    with open(terminal_path, "a", encoding="utf-8") as terminal_file:
        for cycle in pending:
            cycle_str = cycle.strftime("%Y-%m-%dT%H:%M:%SZ")
            record, rel_path, payload = collect_cycle(
                cycle,
                config,
                grid_map,
                station_catalog,
                output_dir,
                discovery_only=False,
                stations_to_process=stations,
            )

            status = record.get("status", "unknown")
            print(f"Cycle {cycle_str}: status={status}")

            if status == "ok":
                collected_cycles_utc.append(cycle_str)
                obj_path = output_dir / rel_path
                quality.atomic_write_bytes(obj_path, payload)
            else:
                failed_cycles_utc.append(cycle_str)
                non_ok_count += 1
                failure_reasons[status] = failure_reasons.get(status, 0) + 1

            terminal_file.write(
                json.dumps(record, separators=(",", ":")) + "\n"
            )
            terminal_file.flush()

    retained_bytes = 0
    for gz_f in output_dir.rglob("*.json.gz"):
        retained_bytes += gz_f.stat().st_size

    ok_cycles_utc = sorted(set(restored_cycles_utc) | set(collected_cycles_utc))
    pending_cycles_utc = [c for c in expected_cycles_utc if c not in set(ok_cycles_utc) and c not in set(failed_cycles_utc)]

    progress_manifest = {
        "schema_version": SCHEMA_VERSION,
        "mode": "normal",
        "requested_start_utc": args.start,
        "requested_end_utc": args.end,
        "expected_cycles": len(cycles),
        "ok_cycles": len(ok_cycles_utc),
        "failed_cycles": len(failed_cycles_utc),
        "pending_cycles": len(pending_cycles_utc),
        "restored_cycles": len(restored_cycles_utc),
        "collected_cycles": len(collected_cycles_utc),
        "expected_cycles_utc": expected_cycles_utc,
        "restored_cycles_utc": restored_cycles_utc,
        "collected_cycles_utc": collected_cycles_utc,
        "failed_cycles_utc": failed_cycles_utc,
        "pending_cycles_utc": pending_cycles_utc,
        "http_attempts": NETWORK_TRACKER.http_attempts,
        "downloaded_objects": NETWORK_TRACKER.downloaded_objects,
        "downloaded_bytes": NETWORK_TRACKER.downloaded_bytes,
        "retained_artifact_bytes": retained_bytes,
        "runtime_seconds": round(time.time() - start_time, 4),
        "exact_lineage_hashes": lineage_hashes,
        "failure_reasons_grouped_by_status": failure_reasons,
    }
    atomic_write_manifest(output_dir / "progress_manifest.json", progress_manifest)

    if non_ok_count > 0 or len(pending_cycles_utc) > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()

