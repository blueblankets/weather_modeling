"""Collect compact HRRR temperature trajectories for every archived issuance.

The MesoWest HRRR-Zarr archive stores all forecast leads for one 150x150 tile
in a single compressed object. The twenty frozen stations occupy eighteen
tiles, making a complete hourly-run backfill tractable without retaining full
CONUS grids. Each run record preserves:

* embedded forecast reference time and forecast-period coordinates;
* every available forecast lead at every frozen station grid point;
* ETag, Last-Modified, byte length, and SHA-256 for metadata, coordinate, and
  temperature chunks; and
* an explicit distinction between near-operational Zarr timestamps and later
  archive migration/conversion timestamps.

The transformed Zarr chunks are not retained because doing so would violate
the project's 200 GB package budget. Their immutable source identities and
payload hashes are retained, and sampled runs must be compared against NOAA's
native GRIB archive before this layer is admitted to strategy research.
"""

from __future__ import annotations

import argparse
import gzip
import json
import math
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Iterable

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import intraday_data_quality as quality  # noqa: E402


DEFAULT_CONFIG = ROOT / "configs/hrrr_zarr_every_cycle_v1.json"
DEFAULT_OUTPUT = ROOT / "data/raw/intraday_data_foundation_v1/hrrr_zarr"
SCHEMA_VERSION = 1
THREAD_STATE = threading.local()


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
        raise ValueError("HRRR cycle must be an exact UTC hour")
    return parsed


def cycle_values(start: datetime, end: datetime) -> list[datetime]:
    if end < start:
        raise ValueError("history end precedes history start")
    values: list[datetime] = []
    current = start
    while current <= end:
        values.append(current)
        current += timedelta(hours=1)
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
            "User-Agent": "kalshi-weather-research/hrrr-zarr-every-cycle-v1",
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


def fetch_source(
    config: dict[str, Any],
    url: str,
    *,
    missing_is_terminal: bool = True,
) -> SourceObject:
    try:
        response = thread_session(config).get(
            url, timeout=int(config["network"]["request_timeout_seconds"])
        )
    except requests.RequestException as exc:
        raise CollectionFailure(
            "source_request_failed",
            f"source_get_failed:{type(exc).__name__}",
        ) from exc
    if response.status_code == 404 and missing_is_terminal:
        raise CollectionFailure(
            "source_not_listed", "zarr_run_source_returned_http_404"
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
    etag = str(response.headers.get("ETag") or "")
    modified_raw = str(response.headers.get("Last-Modified") or "")
    length_raw = str(response.headers.get("Content-Length") or "")
    if not etag or etag.startswith("W/"):
        raise CollectionFailure(
            "source_identity_invalid", "source_lacks_strong_etag"
        )
    try:
        modified = parsedate_to_datetime(modified_raw).astimezone(timezone.utc)
    except (TypeError, ValueError) as exc:
        raise CollectionFailure(
            "source_identity_invalid", "source_has_invalid_last_modified"
        ) from exc
    try:
        length = int(length_raw)
    except ValueError as exc:
        raise CollectionFailure(
            "source_identity_invalid", "source_has_invalid_content_length"
        ) from exc
    if length != len(payload):
        raise CollectionFailure(
            "source_payload_invalid", "source_content_length_mismatch"
        )
    return SourceObject(
        url=url,
        etag=etag,
        last_modified_utc=quality.iso_utc(modified),
        content_length=length,
        payload_sha256=quality.bytes_sha256(payload),
        payload=payload,
        accessed_at_utc=quality.iso_utc(datetime.now(timezone.utc)),
        http_status=response.status_code,
    )


def source_lineage(source: SourceObject) -> dict[str, Any]:
    return {
        "source_url": source.url,
        "source_etag": source.etag,
        "source_last_modified_utc": source.last_modified_utc,
        "source_content_length": source.content_length,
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
    group = str(config["source"]["variable_group_path"]).strip("/")
    data_array = str(config["source"]["data_array_path"]).strip("/")
    variable_key = f"{group}/{data_array}"
    period_key = f"{group}/forecast_period"
    reference_key = f"{group}/forecast_reference_time"
    required = {
        f"{variable_key}/.zarray",
        f"{variable_key}/.zattrs",
        f"{period_key}/.zarray",
        f"{period_key}/.zattrs",
        f"{reference_key}/.zarray",
        f"{reference_key}/.zattrs",
    }
    if not required.issubset(catalog):
        raise CollectionFailure(
            "source_payload_invalid", "zarr_metadata_lacks_required_arrays"
        )
    variable = catalog[f"{variable_key}/.zarray"]
    attrs = catalog[f"{variable_key}/.zattrs"]
    shape = [int(value) for value in variable.get("shape", [])]
    chunks = [int(value) for value in variable.get("chunks", [])]
    expected_grid = [int(value) for value in config["source"]["expected_grid_shape"]]
    allowed_lengths = {
        int(value) for value in config["source"]["allowed_forecast_lengths"]
    }
    if (
        len(shape) != 3
        or shape[0] not in allowed_lengths
        or shape[1:] != expected_grid
        or chunks != [shape[0], 150, 150]
    ):
        raise CollectionFailure(
            "source_identity_invalid", "zarr_array_shape_or_chunks_mismatch"
        )
    if variable.get("dtype") not in config["source"]["allowed_dtypes"]:
        raise CollectionFailure(
            "source_identity_invalid", "zarr_array_dtype_not_allowed"
        )
    compressor = variable.get("compressor")
    if (
        not isinstance(compressor, dict)
        or compressor.get("id") != "blosc"
        or variable.get("order") != "C"
        or variable.get("filters") is not None
    ):
        raise CollectionFailure(
            "source_identity_invalid", "zarr_codec_contract_mismatch"
        )
    if (
        attrs.get("units") != config["source"]["units"]
        or attrs.get("_ARRAY_DIMENSIONS")
        != ["time", "projection_y_coordinate", "projection_x_coordinate"]
        or attrs.get("GRIB_PARAM") != [2, 0, 0, 0]
    ):
        raise CollectionFailure(
            "source_identity_invalid", "zarr_variable_identity_mismatch"
        )
    return {
        "catalog": catalog,
        "variable": variable,
        "forecast_period": catalog[f"{period_key}/.zarray"],
        "forecast_reference_time": catalog[
            f"{reference_key}/.zarray"
        ],
        "forecast_length": shape[0],
    }


def decode_zarr_payload(payload: bytes, spec: dict[str, Any]) -> Any:
    import numpy as np
    from numcodecs import get_codec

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
    if result.size != math.prod(shape):
        raise CollectionFailure(
            "decode_failed", "decoded_zarr_element_count_mismatch"
        )
    return result.reshape(shape, order=str(spec.get("order") or "C"))


def validate_coordinates(
    cycle: datetime,
    root: str,
    metadata_specification: dict[str, Any],
    config: dict[str, Any],
) -> tuple[list[int], list[dict[str, Any]]]:
    group = str(config["source"]["variable_group_path"]).strip("/")
    reference_source = fetch_source(
        config, f"{root}/{group}/forecast_reference_time/0"
    )
    period_source = fetch_source(
        config, f"{root}/{group}/forecast_period/0"
    )
    reference = decode_zarr_payload(
        reference_source.payload,
        metadata_specification["forecast_reference_time"],
    )
    if reference.size != 1:
        raise CollectionFailure(
            "source_identity_invalid", "forecast_reference_time_not_scalar"
        )
    embedded = datetime.fromtimestamp(
        float(reference.reshape(-1)[0]) * 3600.0, tz=timezone.utc
    )
    if embedded != cycle:
        raise CollectionFailure(
            "source_identity_invalid", "embedded_model_cycle_mismatch"
        )
    periods = decode_zarr_payload(
        period_source.payload, metadata_specification["forecast_period"]
    )
    hours = [int(value) for value in periods.reshape(-1).tolist()]
    expected_start = int(config["source"]["forecast_hour_origin"])
    expected = list(range(expected_start, expected_start + len(hours)))
    if hours != expected:
        raise CollectionFailure(
            "source_identity_invalid", "embedded_forecast_periods_mismatch"
        )
    return hours, [
        {
            "source_role": "forecast_reference_time",
            **source_lineage(reference_source),
        },
        {
            "source_role": "forecast_period",
            **source_lineage(period_source),
        },
    ]


def decode_temperature_chunk(
    source: SourceObject,
    variable_spec: dict[str, Any],
    chunk_id: str,
) -> Any:
    import numpy as np

    y_chunk, x_chunk = (int(value) for value in chunk_id.split("."))
    shape = [int(value) for value in variable_spec["shape"]]
    y_size = min(150, shape[1] - y_chunk * 150)
    x_size = min(150, shape[2] - x_chunk * 150)
    if y_size <= 0 or x_size <= 0:
        raise CollectionFailure(
            "source_identity_invalid", "station_chunk_outside_zarr_grid"
        )
    local_spec = dict(variable_spec)
    local_spec["shape"] = [shape[0], y_size, x_size]
    values = decode_zarr_payload(source.payload, local_spec)
    fill_value = float(variable_spec["fill_value"])
    if not np.all(np.isfinite(values)) or np.any(values == fill_value):
        raise CollectionFailure(
            "decode_failed", "temperature_chunk_contains_invalid_values"
        )
    return values


def timestamp_classification(
    cycle: datetime, sources: Iterable[dict[str, Any]]
) -> dict[str, Any]:
    modified = [
        parse_utc_loose(str(source["source_last_modified_utc"]))
        for source in sources
    ]
    latest = max(modified)
    if any(value < cycle for value in modified):
        raise CollectionFailure(
            "source_identity_invalid", "archive_timestamp_precedes_model_cycle"
        )
    near_operational = latest <= cycle + timedelta(hours=6)
    return {
        "latest_archive_object_last_modified_utc": quality.iso_utc(latest),
        "archive_timestamp_class": (
            "near_operational_zarr_conversion"
            if near_operational
            else "archive_backfill_or_migration"
        ),
        "zarr_conversion_timestamp_near_operational": near_operational,
        "native_model_publication_timestamp_certified": False,
    }


def parse_utc_loose(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("source timestamp lacks timezone")
    return parsed.astimezone(timezone.utc)


def collect_cycle(
    config: dict[str, Any],
    grid_map: dict[str, Any],
    station_catalog: dict[str, Any],
    output_dir: Path,
    cycle: datetime,
) -> dict[str, Any]:
    config_hash = quality.object_sha256(config)
    grid_hash = quality.object_sha256(grid_map)
    collector_hash = quality.file_sha256(Path(__file__).resolve())
    run_id = cycle.strftime("%Y%m%dT%H%MZ")
    try:
        root = array_root(config, cycle)
        metadata = fetch_source(config, f"{root}/.zmetadata")
        specification = metadata_spec(config, metadata)
        forecast_hours, coordinate_lineage = validate_coordinates(
            cycle, root, specification, config
        )
        stations_by_chunk: dict[str, list[str]] = {}
        for station, mapping in grid_map["stations"].items():
            stations_by_chunk.setdefault(
                str(mapping["chunk_id"]), []
            ).append(station)

        def load_chunk(chunk_id: str) -> tuple[str, SourceObject, Any]:
            source_config = config["source"]
            group = str(source_config["variable_group_path"]).strip("/")
            data_array = str(source_config["data_array_path"]).strip("/")
            url = f"{root}/{group}/{data_array}/0.{chunk_id}"
            source = fetch_source(config, url)
            values = decode_temperature_chunk(
                source, specification["variable"], chunk_id
            )
            return chunk_id, source, values

        chunks: dict[str, Any] = {}
        chunk_lineage: list[dict[str, Any]] = []
        workers = min(
            int(config["network"]["chunk_worker_count"]),
            len(stations_by_chunk),
        )
        with ThreadPoolExecutor(max_workers=max(1, workers)) as executor:
            futures = {
                executor.submit(load_chunk, chunk_id): chunk_id
                for chunk_id in stations_by_chunk
            }
            for future in as_completed(futures):
                chunk_id, source, values = future.result()
                chunks[chunk_id] = values
                chunk_lineage.append(
                    {
                        "source_role": "temperature_chunk",
                        "chunk_id": chunk_id,
                        **source_lineage(source),
                    }
                )
        station_records: list[dict[str, Any]] = []
        for station in sorted(grid_map["stations"]):
            mapping = grid_map["stations"][station]
            values = chunks[str(mapping["chunk_id"])][
                :,
                int(mapping["in_chunk_y"]),
                int(mapping["in_chunk_x"]),
            ]
            kelvin = [float(value) for value in values.tolist()]
            fahrenheit = [
                round((value - 273.15) * 9.0 / 5.0 + 32.0, 4)
                for value in kelvin
            ]
            catalog = station_catalog[station]
            station_records.append(
                {
                    "station": station,
                    "station_lat": float(catalog["lat"]),
                    "station_lon": float(catalog["lon"]),
                    "grid_y": int(mapping["grid_y"]),
                    "grid_x": int(mapping["grid_x"]),
                    "grid_lat": float(mapping["grid_lat"]),
                    "grid_lon": float(mapping["grid_lon"]),
                    "chunk_id": str(mapping["chunk_id"]),
                    "in_chunk_y": int(mapping["in_chunk_y"]),
                    "in_chunk_x": int(mapping["in_chunk_x"]),
                    "temperature_2m_kelvin": kelvin,
                    "temperature_2m_f": fahrenheit,
                }
            )
        lineage = [
            {
                "source_role": "consolidated_metadata",
                **source_lineage(metadata),
            },
            *coordinate_lineage,
            *sorted(chunk_lineage, key=lambda row: row["chunk_id"]),
        ]
        timestamp = timestamp_classification(cycle, lineage)
        run_record = {
            "schema_version": SCHEMA_VERSION,
            "collection_id": config["collection_id"],
            "config_canonical_sha256": config_hash,
            "grid_map_canonical_sha256": grid_hash,
            "collector_sha256": collector_hash,
            "model_key": config["source"]["model_key"],
            "model_cycle_utc": quality.iso_utc(cycle),
            "forecast_hours": forecast_hours,
            "forecast_valid_times_utc": [
                quality.iso_utc(cycle + timedelta(hours=hour))
                for hour in forecast_hours
            ],
            "forecast_length": len(forecast_hours),
            "source_archive": config["source"]["archive"],
            "source_array_root": root,
            "source_variable": config["source"]["variable"],
            "source_level": config["source"]["level"],
            "source_dtype": specification["variable"]["dtype"],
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
        compressed = deterministic_gzip(serialized)
        run_hash = quality.bytes_sha256(serialized)
        relative = (
            Path("runs")
            / cycle.strftime("%Y/%m/%d")
            / f"{run_id}.{run_hash}.json.gz"
        )
        quality.atomic_write_bytes(output_dir / relative, compressed)
        terminal = terminal_base(config, grid_map, cycle, "ok", "")
        terminal.update(
            {
                "forecast_length": len(forecast_hours),
                "station_count": len(station_records),
                "source_chunk_count": len(chunk_lineage),
                "source_array_root": root,
                "source_metadata_sha256": metadata.payload_sha256,
                **timestamp,
                "stored_object_path": relative.as_posix(),
                "stored_object_bytes": len(compressed),
                "stored_object_sha256": quality.bytes_sha256(compressed),
                "run_record_sha256": run_hash,
            }
        )
    except CollectionFailure as exc:
        terminal = terminal_base(
            config, grid_map, cycle, exc.status, exc.reason
        )
    validate_terminal(config, terminal)
    return terminal


def terminal_base(
    config: dict[str, Any],
    grid_map: dict[str, Any],
    cycle: datetime,
    status: str,
    reason: str,
) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "collection_id": config["collection_id"],
        "config_canonical_sha256": quality.object_sha256(config),
        "grid_map_canonical_sha256": quality.object_sha256(grid_map),
        "collector_sha256": quality.file_sha256(Path(__file__).resolve()),
        "recorded_at_utc": quality.iso_utc(quality.utc_now()),
        "model_key": config["source"]["model_key"],
        "model_cycle_utc": quality.iso_utc(cycle),
        "status": status,
        "missing_reason": reason,
    }


def validate_terminal(
    config: dict[str, Any], record: dict[str, Any]
) -> None:
    quality.reject_forbidden_tokens(
        record, config["quality_contract"]["forbidden_missing_tokens"]
    )
    status = record["status"]
    if status not in config["quality_contract"]["allowed_terminal_statuses"]:
        raise ValueError(f"unsupported terminal status {status!r}")
    if status == "ok":
        if record["missing_reason"]:
            raise ValueError("successful run has missing_reason")
        quality.require_keys(
            record,
            (
                "forecast_length",
                "station_count",
                "source_chunk_count",
                "source_metadata_sha256",
                "stored_object_path",
                "stored_object_sha256",
                "run_record_sha256",
            ),
            "successful HRRR-Zarr terminal record",
        )
    elif not record["missing_reason"]:
        raise ValueError("unsuccessful run lacks missing_reason")


def load_terminal(
    path: Path,
    config: dict[str, Any],
    grid_map: dict[str, Any],
) -> dict[str, str]:
    terminal: dict[str, str] = {}
    if not path.exists():
        return terminal
    permanent = set(
        config["quality_contract"]["permanent_terminal_statuses"]
    )
    expected_lineage = (
        quality.object_sha256(config),
        quality.object_sha256(grid_map),
        quality.file_sha256(Path(__file__).resolve()),
    )
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            cycle = str(row.get("model_cycle_utc") or "")
            observed_lineage = (
                row.get("config_canonical_sha256"),
                row.get("grid_map_canonical_sha256"),
                row.get("collector_sha256"),
            )
            if observed_lineage != expected_lineage:
                continue
            status = str(row.get("status") or "")
            if status in permanent:
                terminal[cycle] = status
            else:
                terminal.pop(cycle, None)
    return terminal


def progress_manifest(
    config: dict[str, Any],
    grid_map: dict[str, Any],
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
    return {
        "schema_version": SCHEMA_VERSION,
        "collection_id": config["collection_id"],
        "generated_at_utc": quality.iso_utc(quality.utc_now()),
        "config_canonical_sha256": quality.object_sha256(config),
        "grid_map_canonical_sha256": quality.object_sha256(grid_map),
        "collector_sha256": quality.file_sha256(Path(__file__).resolve()),
        "history_start_utc": quality.iso_utc(cycles[0]),
        "history_end_utc": quality.iso_utc(cycles[-1]),
        "expected_run_count": len(cycles),
        "terminal_run_count": len(applicable),
        "pending_run_count": len(pending),
        "terminal_status_counts": dict(sorted(counts.items())),
        "coverage_complete": not pending,
        "status": (
            "complete_with_source_gaps"
            if not pending
            else "incomplete_retry_required"
        ),
        "pending_cycles_utc": pending[:1000],
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--start", default="")
    parser.add_argument("--end", default="")
    parser.add_argument("--workers", type=int, default=0)
    parser.add_argument("--max-runs", type=int, default=0)
    parser.add_argument("--discovery-only", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = quality.load_json(args.config.resolve())
    quality.validate_config_missing_tokens(config)
    grid_map = quality.load_json(ROOT / config["grid_map_source"])
    station_catalog = quality.load_json(
        ROOT / config["station_catalog_source"]
    )["stations"]
    if set(grid_map["stations"]) != set(station_catalog):
        raise ValueError("grid map and frozen station catalog differ")
    start = parse_utc(args.start or config["history_start_utc"])
    end = parse_utc(args.end or config["history_end_utc"])
    cycles = cycle_values(start, end)
    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    terminal_path = output_dir / "terminal_records.jsonl"
    terminal = load_terminal(terminal_path, config, grid_map)
    pending = [
        cycle for cycle in cycles if quality.iso_utc(cycle) not in terminal
    ]
    discovery = {
        "schema_version": SCHEMA_VERSION,
        "collection_id": config["collection_id"],
        "generated_at_utc": quality.iso_utc(quality.utc_now()),
        "config_canonical_sha256": quality.object_sha256(config),
        "grid_map_canonical_sha256": quality.object_sha256(grid_map),
        "history_start_utc": quality.iso_utc(start),
        "history_end_utc": quality.iso_utc(end),
        "expected_run_count": len(cycles),
        "station_count": len(grid_map["stations"]),
        "unique_chunk_count": len(
            {row["chunk_id"] for row in grid_map["stations"].values()}
        ),
        "raw_chunk_retention": config["quality_contract"][
            "raw_chunk_retention"
        ],
        "raw_chunk_hash_retention": config["quality_contract"][
            "raw_chunk_hash_retention"
        ],
    }
    quality.atomic_write_json(
        output_dir / "discovery_manifest.json", discovery
    )
    if args.discovery_only:
        print(json.dumps(discovery, indent=2, sort_keys=True))
        return 0
    if args.max_runs:
        pending = pending[: args.max_runs]
    workers = args.workers or int(config["network"]["run_worker_count"])
    completed = 0
    with ThreadPoolExecutor(max_workers=max(1, workers)) as executor:
        futures = {
            executor.submit(
                collect_cycle,
                config,
                grid_map,
                station_catalog,
                output_dir,
                cycle,
            ): cycle
            for cycle in pending
        }
        for future in as_completed(futures):
            row = future.result()
            quality.append_jsonl(terminal_path, [row])
            completed += 1
            if completed == 1 or completed % 25 == 0:
                terminal = load_terminal(terminal_path, config, grid_map)
                current = progress_manifest(
                    config, grid_map, cycles, terminal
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
                            "terminal_run_count": current[
                                "terminal_run_count"
                            ],
                        },
                        sort_keys=True,
                    ),
                    flush=True,
                )
    terminal = load_terminal(terminal_path, config, grid_map)
    final = progress_manifest(config, grid_map, cycles, terminal)
    quality.atomic_write_json(output_dir / "progress.json", final)
    print(json.dumps(final, indent=2, sort_keys=True))
    return 0 if final["coverage_complete"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
