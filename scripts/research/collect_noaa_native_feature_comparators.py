"""Collect the locked HRRR/GFS comparators for the NBM native feature panel.

Only ``comparator_jobs`` from the canonical panel config define collection
work.  Each NOAA object is identity-pinned with HEAD metadata, downloaded with
conditional requests, re-HEADed, and rejected unless it was causally available
at the station decision time.  Terminal observations and exclusions are
append-only; transient failures are preserved in a separate append-only event
ledger and retried on resume.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import tempfile
import threading
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

import requests


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs" / "nbm_native_feature_v1.json"
DEFAULT_OUTPUT = (
    ROOT
    / "data"
    / "intraday_weather_model_backfill"
    / "nbm_native_feature"
    / "noaa_native_comparators.jsonl"
)
NBM_COLLECTOR_RELATIVE_PATH = "scripts/research/collect_nbm_native_t24.py"
SOURCE_KIND = "noaa_native_indexed_grib"
LATENCY_MARGIN = timedelta(minutes=15)
MODELS = {
    "hrrr_conus": {
        "base_url": "https://noaa-hrrr-bdp-pds.s3.amazonaws.com",
        "key_pattern": "hrrr.YYYYMMDD/conus/hrrr.t00z.wrfnatfXX.grib2",
    },
    "gfs_025": {
        "base_url": "https://noaa-gfs-bdp-pds.s3.amazonaws.com",
        "key_pattern": "gfs.YYYYMMDD/00/atmos/gfs.t00z.pgrb2.0p25.fXXX",
    },
}
_CONTENT_RANGE_RE = re.compile(r"^bytes (\d+)-(\d+)/(\d+)$")


class ComparatorCollectionError(RuntimeError):
    """Base exception for comparator collection failures."""


class PermanentExclusion(ComparatorCollectionError):
    """A scheduled projection cannot be used and must be explicitly excluded."""


class ConfigError(PermanentExclusion):
    """The locked collection specification is invalid or has changed."""


class IndexSelectionError(PermanentExclusion):
    """The index does not select exactly one deterministic TMP:2m record."""


class AvailabilityError(PermanentExclusion):
    """The projection fails the event-time publication gate."""


class SourceIdentityError(PermanentExclusion):
    """NOAA object identity or response integrity is inconsistent."""


class SourceUnavailableError(PermanentExclusion):
    """A fixed NOAA archive object is absent."""


class DecodeError(PermanentExclusion):
    """The selected GRIB message cannot be decoded exactly as required."""


class HTTPCollectionError(ComparatorCollectionError):
    """An HTTP response failed a required status gate."""

    def __init__(self, method: str, url: str, status_code: int, expected: int):
        super().__init__(
            f"{method} {url} returned HTTP {status_code}; required {expected}"
        )
        self.status_code = status_code


@dataclass(frozen=True)
class ObjectMetadata:
    last_modified: datetime
    etag: str
    content_length: int
    accessed_at: datetime


@dataclass(frozen=True)
class IndexRecord:
    line: str
    start: int
    end: int

    @property
    def byte_range(self) -> str:
        return f"{self.start}-{self.end}"


@dataclass(frozen=True)
class ExpectedRow:
    job_id: str
    station: str
    station_lat: float
    station_lon: float
    target_date_local: str
    model: str
    cycle: datetime
    forecast_hour: int
    valid_time: datetime
    decision_time: datetime

    @property
    def key(self) -> tuple[str, str, str, int]:
        return (
            self.station,
            self.model,
            iso_utc(self.cycle),
            self.forecast_hour,
        )


@dataclass(frozen=True)
class ProjectionTask:
    model: str
    cycle: datetime
    forecast_hour: int
    targets: tuple[ExpectedRow, ...]


@dataclass(frozen=True)
class Outcome:
    target: ExpectedRow
    status: str
    row: Mapping[str, Any] | None = None
    error: BaseException | None = None


def parse_utc(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ConfigError(f"invalid timestamp {value!r}") from exc
    if parsed.tzinfo is None:
        raise ConfigError(f"timestamp must have a UTC offset: {value!r}")
    return parsed.astimezone(timezone.utc)


def iso_utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def comparator_urls(
    model: str, cycle: datetime, forecast_hour: int
) -> tuple[str, str]:
    cycle = cycle.astimezone(timezone.utc)
    if model not in MODELS:
        raise ConfigError(f"unsupported comparator model {model!r}")
    if cycle.hour != 0 or any((cycle.minute, cycle.second, cycle.microsecond)):
        raise ConfigError(f"{model} cycle must be exact 00Z: {iso_utc(cycle)}")
    if forecast_hour < 0:
        raise ConfigError("forecast hour must be non-negative")
    if model == "hrrr_conus":
        key = (
            f"hrrr.{cycle:%Y%m%d}/conus/"
            f"hrrr.t00z.wrfnatf{forecast_hour:02d}.grib2"
        )
    else:
        key = (
            f"gfs.{cycle:%Y%m%d}/00/atmos/"
            f"gfs.t00z.pgrb2.0p25.f{forecast_hour:03d}"
        )
    grib_url = f"{MODELS[model]['base_url']}/{key}"
    return grib_url, f"{grib_url}.idx"


def _required_header(headers: Mapping[str, str], name: str, *, url: str) -> str:
    value = headers.get(name)
    if not value or not value.strip():
        raise SourceIdentityError(f"missing {name} for {url}")
    return value.strip()


def _parse_last_modified(value: str, *, url: str) -> datetime:
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError) as exc:
        raise SourceIdentityError(
            f"invalid Last-Modified for {url}: {value!r}"
        ) from exc
    if parsed.tzinfo is None:
        raise SourceIdentityError(f"Last-Modified lacks timezone for {url}")
    return parsed.astimezone(timezone.utc)


def _metadata(
    response: Any, *, url: str, accessed_at: datetime
) -> ObjectMetadata:
    modified = _parse_last_modified(
        _required_header(response.headers, "Last-Modified", url=url), url=url
    )
    etag = _required_header(response.headers, "ETag", url=url)
    raw_length = _required_header(response.headers, "Content-Length", url=url)
    try:
        length = int(raw_length)
    except ValueError as exc:
        raise SourceIdentityError(
            f"invalid Content-Length for {url}: {raw_length!r}"
        ) from exc
    if length < 1:
        raise SourceIdentityError(f"non-positive Content-Length for {url}")
    return ObjectMetadata(modified, etag, length, accessed_at)


def _require_status(
    response: Any, expected: int, *, method: str, url: str
) -> None:
    if response.status_code == expected:
        return
    if response.status_code in {403, 404, 410}:
        raise SourceUnavailableError(
            f"{method} {url} returned HTTP {response.status_code}"
        )
    raise HTTPCollectionError(method, url, response.status_code, expected)


def _same_identity(
    expected: ObjectMetadata, observed: ObjectMetadata, *, url: str
) -> None:
    if (
        expected.last_modified != observed.last_modified
        or expected.etag != observed.etag
        or expected.content_length != observed.content_length
    ):
        raise SourceIdentityError(f"source identity changed for {url}")


def _head(
    session: Any,
    url: str,
    *,
    timeout_seconds: float,
    now_fn: Callable[[], datetime],
) -> ObjectMetadata:
    response = session.head(url, timeout=timeout_seconds)
    accessed_at = now_fn().astimezone(timezone.utc)
    _require_status(response, 200, method="HEAD", url=url)
    return _metadata(response, url=url, accessed_at=accessed_at)


def select_deterministic_tmp2m(
    index_text: str,
    grib_size: int,
    *,
    expected_cycle: datetime | None = None,
    expected_forecast_hour: int | None = None,
) -> IndexRecord:
    """Select one and only one non-ensemble TMP:2 m index record."""
    if grib_size < 1:
        raise IndexSelectionError("GRIB object size must be positive")
    parsed: list[tuple[str, int, list[str]]] = []
    for raw_line in index_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        fields = line.split(":")
        if len(fields) < 5:
            raise IndexSelectionError(f"malformed index line: {line!r}")
        try:
            offset = int(fields[1])
        except ValueError as exc:
            raise IndexSelectionError(f"invalid index offset: {line!r}") from exc
        if offset < 0:
            raise IndexSelectionError(f"negative index offset: {line!r}")
        if parsed and offset <= parsed[-1][1]:
            raise IndexSelectionError("index offsets are not strictly increasing")
        parsed.append((line, offset, fields))
    if not parsed:
        raise IndexSelectionError("empty GRIB index")

    candidates: list[int] = []
    for position, (line, _offset, fields) in enumerate(parsed):
        if (
            fields[3].strip() == "TMP"
            and fields[4].strip() == "2 m above ground"
            and "ens std dev" not in line.lower()
        ):
            candidates.append(position)
    if len(candidates) != 1:
        raise IndexSelectionError(
            "TMP:2 m deterministic selection is ambiguous or missing: "
            f"{len(candidates)} candidates"
        )
    position = candidates[0]
    line, start, fields = parsed[position]
    if expected_cycle is not None:
        cycle_token = f"d={expected_cycle.astimezone(timezone.utc):%Y%m%d%H}"
        if fields[2].strip() != cycle_token:
            raise IndexSelectionError(
                f"index cycle {fields[2].strip()!r} does not match {cycle_token!r}"
            )
    if expected_forecast_hour is not None:
        forecast_token = f"{expected_forecast_hour} hour fcst"
        qualifiers = [field.strip() for field in fields[5:] if field.strip()]
        if forecast_token not in qualifiers:
            raise IndexSelectionError(
                f"index qualifiers {qualifiers!r} do not contain "
                f"{forecast_token!r}"
            )
    end = parsed[position + 1][1] - 1 if position + 1 < len(parsed) else grib_size - 1
    if start >= grib_size or end < start or end >= grib_size:
        raise IndexSelectionError(
            f"selected range {start}-{end} is outside GRIB size {grib_size}"
        )
    return IndexRecord(line, start, end)


def _validate_index_get(
    response: Any, *, url: str, expected: ObjectMetadata
) -> bytes:
    _require_status(response, 200, method="GET index", url=url)
    observed = _metadata(response, url=url, accessed_at=expected.accessed_at)
    _same_identity(expected, observed, url=url)
    if len(response.content) != expected.content_length:
        raise SourceIdentityError(
            f"index payload length changed for {url}: "
            f"{len(response.content)} != {expected.content_length}"
        )
    return bytes(response.content)


def _validate_range_get(
    response: Any,
    *,
    url: str,
    expected: ObjectMetadata,
    record: IndexRecord,
) -> bytes:
    _require_status(response, 206, method="GET range", url=url)
    content_range = _required_header(response.headers, "Content-Range", url=url)
    match = _CONTENT_RANGE_RE.fullmatch(content_range)
    if not match:
        raise SourceIdentityError(f"invalid Content-Range for {url}: {content_range!r}")
    start, end, total = (int(value) for value in match.groups())
    if (start, end, total) != (record.start, record.end, expected.content_length):
        raise SourceIdentityError(
            f"Content-Range {content_range!r} does not exactly match "
            f"bytes {record.byte_range}/{expected.content_length}"
        )
    expected_payload_length = record.end - record.start + 1
    raw_length = _required_header(response.headers, "Content-Length", url=url)
    try:
        response_length = int(raw_length)
    except ValueError as exc:
        raise SourceIdentityError(
            f"invalid range Content-Length for {url}: {raw_length!r}"
        ) from exc
    if response_length != expected_payload_length:
        raise SourceIdentityError("range Content-Length does not match requested bytes")
    if len(response.content) != expected_payload_length:
        raise SourceIdentityError("range payload length does not match requested bytes")
    response_etag = _required_header(response.headers, "ETag", url=url)
    response_modified = _parse_last_modified(
        _required_header(response.headers, "Last-Modified", url=url), url=url
    )
    if (
        response_etag != expected.etag
        or response_modified != expected.last_modified
    ):
        raise SourceIdentityError(
            f"GRIB identity changed between HEAD and range GET for {url}"
        )
    return bytes(response.content)


def decode_tmp2m_stations(
    payload: bytes,
    stations: Mapping[str, Mapping[str, float]],
) -> dict[str, dict[str, float]]:
    """Decode the selected message and use the nearest frozen model grid point."""
    import numpy as np
    import xarray as xr

    with tempfile.TemporaryDirectory(prefix="noaa_native_comparator_") as temp_dir:
        path = Path(temp_dir) / "tmp2m.grib2"
        path.write_bytes(payload)
        try:
            dataset = xr.open_dataset(
                path, engine="cfgrib", backend_kwargs={"indexpath": ""}
            )
        except Exception as exc:
            raise DecodeError("cfgrib could not decode selected TMP:2 m message") from exc
        try:
            variables = list(dataset.data_vars)
            if len(variables) != 1:
                raise DecodeError(
                    f"expected one decoded variable, found {variables!r}"
                )
            values = np.asarray(dataset[variables[0]].values).squeeze()
            latitudes = np.asarray(dataset["latitude"].values)
            longitudes = np.asarray(dataset["longitude"].values)
            comparable_lon = np.where(longitudes > 180, longitudes - 360, longitudes)
            result: dict[str, dict[str, float]] = {}
            for station in sorted(stations):
                location = stations[station]
                target_lat = float(location["lat"])
                target_lon = float(location["lon"])
                if latitudes.ndim == 1 and comparable_lon.ndim == 1:
                    y_index = int(np.nanargmin(np.abs(latitudes - target_lat)))
                    x_index = int(np.nanargmin(np.abs(comparable_lon - target_lon)))
                    kelvin = float(values[y_index, x_index])
                    grid_lat = float(latitudes[y_index])
                    grid_lon = float(comparable_lon[x_index])
                else:
                    longitude_scale = math.cos(math.radians(target_lat))
                    distance2 = (latitudes - target_lat) ** 2 + (
                        (comparable_lon - target_lon) * longitude_scale
                    ) ** 2
                    indices = np.unravel_index(
                        np.nanargmin(distance2), distance2.shape
                    )
                    kelvin = float(values[indices])
                    grid_lat = float(latitudes[indices])
                    grid_lon = float(comparable_lon[indices])
                if not all(math.isfinite(value) for value in (kelvin, grid_lat, grid_lon)):
                    raise DecodeError(f"non-finite decoded value for {station}")
                result[station] = {
                    "temperature_2m_f": round(
                        (kelvin - 273.15) * 9 / 5 + 32, 4
                    ),
                    "grid_lat": round(grid_lat, 6),
                    "grid_lon": round(grid_lon, 6),
                }
            return result
        except DecodeError:
            raise
        except Exception as exc:
            raise DecodeError("failed nearest-grid TMP:2 m extraction") from exc
        finally:
            dataset.close()


def _base_row(target: ExpectedRow, lineage: Mapping[str, str]) -> dict[str, Any]:
    return {
        "record_id": (
            f"{target.model}_{target.cycle:%Y%m%dT%H%MZ}_"
            f"f{target.forecast_hour:03d}_{target.station}"
        ),
        "job_id": target.job_id,
        "station": target.station,
        "station_lat": target.station_lat,
        "station_lon": target.station_lon,
        "target_date_local": target.target_date_local,
        "model_key": target.model,
        "source_kind": SOURCE_KIND,
        "model_cycle_utc": iso_utc(target.cycle),
        "forecast_hour": target.forecast_hour,
        "forecast_valid_time_utc": iso_utc(target.valid_time),
        "decision_time_utc": iso_utc(target.decision_time),
        "config_sha256": lineage["config_sha256"],
        "nbm_collector_sha256": lineage["nbm_collector_sha256"],
        "comparator_collector_sha256": lineage["comparator_collector_sha256"],
    }


def _causal_times(
    idx: ObjectMetadata, grib: ObjectMetadata, decision: datetime
) -> tuple[datetime, datetime]:
    source_available = max(idx.last_modified, grib.last_modified)
    causal_available = source_available + LATENCY_MARGIN
    if causal_available > decision:
        raise AvailabilityError(
            f"object timestamp plus 15m is after decision: "
            f"{iso_utc(causal_available)} > {iso_utc(decision)}"
        )
    return source_available, causal_available


def collect_projection(
    task: ProjectionTask,
    *,
    session: Any,
    lineage: Mapping[str, str],
    decoder: Callable[
        [bytes, Mapping[str, Mapping[str, float]]], dict[str, dict[str, float]]
    ] = decode_tmp2m_stations,
    now_fn: Callable[[], datetime] = now_utc,
    timeout_seconds: float = 90.0,
) -> list[Outcome]:
    """Collect one unique NOAA object for all scheduled station targets."""
    grib_url, idx_url = comparator_urls(
        task.model, task.cycle, task.forecast_hour
    )
    idx_head = _head(
        session, idx_url, timeout_seconds=timeout_seconds, now_fn=now_fn
    )
    grib_head = _head(
        session, grib_url, timeout_seconds=timeout_seconds, now_fn=now_fn
    )

    eligible: list[
        tuple[ExpectedRow, datetime, datetime]
    ] = []
    outcomes: list[Outcome] = []
    for target in task.targets:
        try:
            source_available, causal_available = _causal_times(
                idx_head, grib_head, target.decision_time
            )
        except AvailabilityError as exc:
            outcomes.append(Outcome(target, "excluded", error=exc))
        else:
            eligible.append((target, source_available, causal_available))
    if not eligible:
        return outcomes

    idx_response = session.get(
        idx_url,
        headers={"If-Match": idx_head.etag},
        timeout=timeout_seconds,
    )
    idx_get_at = now_fn().astimezone(timezone.utc)
    index_payload = _validate_index_get(
        idx_response, url=idx_url, expected=idx_head
    )
    try:
        index_text = index_payload.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise IndexSelectionError("GRIB index is not valid UTF-8") from exc
    record = select_deterministic_tmp2m(
        index_text,
        grib_head.content_length,
        expected_cycle=task.cycle,
        expected_forecast_hour=task.forecast_hour,
    )

    range_response = session.get(
        grib_url,
        headers={
            "Range": f"bytes={record.byte_range}",
            "If-Match": grib_head.etag,
        },
        timeout=timeout_seconds,
    )
    range_get_at = now_fn().astimezone(timezone.utc)
    grib_payload = _validate_range_get(
        range_response, url=grib_url, expected=grib_head, record=record
    )

    frozen_stations = {
        target.station: {
            "lat": target.station_lat,
            "lon": target.station_lon,
        }
        for target, _source, _causal in eligible
    }
    samples = decoder(grib_payload, frozen_stations)
    if set(samples) != set(frozen_stations):
        raise DecodeError("decoder did not return exactly the requested stations")

    idx_post = _head(
        session, idx_url, timeout_seconds=timeout_seconds, now_fn=now_fn
    )
    grib_post = _head(
        session, grib_url, timeout_seconds=timeout_seconds, now_fn=now_fn
    )
    _same_identity(idx_head, idx_post, url=idx_url)
    _same_identity(grib_head, grib_post, url=grib_url)

    for target, source_available, causal_available in eligible:
        sample = samples[target.station]
        values = (
            float(sample["temperature_2m_f"]),
            float(sample["grid_lat"]),
            float(sample["grid_lon"]),
        )
        if not all(math.isfinite(value) for value in values):
            raise DecodeError(f"decoder returned non-finite values for {target.station}")
        row = _base_row(target, lineage)
        row.update(
            {
                "temperature_2m_f": values[0],
                "grid_lat": values[1],
                "grid_lon": values[2],
                "noaa_grib_url": grib_url,
                "noaa_idx_url": idx_url,
                "noaa_grib_last_modified_utc": iso_utc(
                    grib_head.last_modified
                ),
                "noaa_idx_last_modified_utc": iso_utc(idx_head.last_modified),
                "noaa_grib_etag": grib_head.etag,
                "noaa_idx_etag": idx_head.etag,
                "noaa_grib_head_status": 200,
                "noaa_idx_head_status": 200,
                "noaa_idx_http_status": 200,
                "noaa_grib_http_status": 206,
                "noaa_grib_content_length": grib_head.content_length,
                "noaa_idx_content_length": idx_head.content_length,
                "noaa_range_content_length": len(grib_payload),
                "noaa_byte_range": record.byte_range,
                "noaa_content_range": range_response.headers["Content-Range"],
                "noaa_index_record": record.line,
                "raw_index_sha256": sha256_bytes(index_payload),
                "raw_payload_sha256": sha256_bytes(grib_payload),
                "source_available_at_utc": iso_utc(source_available),
                "latency_margin_seconds": int(LATENCY_MARGIN.total_seconds()),
                "causal_available_at_utc": iso_utc(causal_available),
                "idx_head_accessed_at_utc": iso_utc(idx_head.accessed_at),
                "grib_head_accessed_at_utc": iso_utc(grib_head.accessed_at),
                "idx_get_accessed_at_utc": iso_utc(idx_get_at),
                "grib_range_accessed_at_utc": iso_utc(range_get_at),
                "idx_recheck_accessed_at_utc": iso_utc(idx_post.accessed_at),
                "grib_recheck_accessed_at_utc": iso_utc(grib_post.accessed_at),
                "status": "ok",
            }
        )
        outcomes.append(Outcome(target, "ok", row=row))
    return sorted(outcomes, key=lambda outcome: outcome.target.key)


def _error_outcomes(task: ProjectionTask, error: BaseException) -> list[Outcome]:
    status = "excluded" if isinstance(error, PermanentExclusion) else "failure"
    return [Outcome(target, status, error=error) for target in task.targets]


def execute_projection(
    task: ProjectionTask,
    *,
    session: Any,
    lineage: Mapping[str, str],
    decoder: Callable[
        [bytes, Mapping[str, Mapping[str, float]]], dict[str, dict[str, float]]
    ] = decode_tmp2m_stations,
    now_fn: Callable[[], datetime] = now_utc,
    timeout_seconds: float = 90.0,
) -> list[Outcome]:
    try:
        return collect_projection(
            task,
            session=session,
            lineage=lineage,
            decoder=decoder,
            now_fn=now_fn,
            timeout_seconds=timeout_seconds,
        )
    except Exception as exc:
        return _error_outcomes(task, exc)


def _finite_coordinate(value: Any, *, station: str, name: str) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"{station} has invalid {name}") from exc
    if not math.isfinite(result):
        raise ConfigError(f"{station} has non-finite {name}")
    return result


def build_expected_rows(config: Mapping[str, Any]) -> list[ExpectedRow]:
    """Validate and expand only the locked comparator_jobs schedule."""
    stations_raw = config.get("stations")
    if not isinstance(stations_raw, dict) or not stations_raw:
        raise ConfigError("config stations must be a non-empty object")
    stations: dict[str, tuple[float, float]] = {}
    for station, details in stations_raw.items():
        if not isinstance(details, dict):
            raise ConfigError(f"station {station!r} must be an object")
        lat = _finite_coordinate(details.get("lat"), station=station, name="lat")
        lon = _finite_coordinate(details.get("lon"), station=station, name="lon")
        if not -90 <= lat <= 90 or not -180 <= lon <= 180:
            raise ConfigError(f"station {station!r} coordinates out of range")
        stations[str(station)] = (lat, lon)

    jobs = config.get("comparator_jobs")
    if not isinstance(jobs, list) or not jobs:
        raise ConfigError("comparator_jobs must be a non-empty array")
    rows: list[ExpectedRow] = []
    seen_jobs: set[str] = set()
    seen_rows: set[tuple[str, str, str, int]] = set()
    for raw in jobs:
        if not isinstance(raw, dict):
            raise ConfigError("every comparator job must be an object")
        required = {
            "job_id",
            "station",
            "model",
            "cycle_utc",
            "cycle_hour_utc",
            "decision_time_utc",
            "target_date_local",
            "forecast_hours",
            "expected_valid_times_utc",
            "expected_projection_count",
            "selection",
        }
        missing = required - set(raw)
        if missing:
            raise ConfigError(f"comparator job missing fields: {sorted(missing)!r}")
        job_id = str(raw["job_id"])
        if not job_id or job_id in seen_jobs:
            raise ConfigError(f"duplicate or empty comparator job_id {job_id!r}")
        seen_jobs.add(job_id)
        station = str(raw["station"])
        if station not in stations:
            raise ConfigError(f"unknown comparator station {station!r}")
        model = str(raw["model"])
        if model not in MODELS:
            raise ConfigError(f"unsupported comparator model {model!r}")
        if raw["selection"] != "fixed_cycle_fail_closed_no_fallback":
            raise ConfigError(f"{job_id} has unlocked cycle selection")
        cycle = parse_utc(str(raw["cycle_utc"]))
        if int(raw["cycle_hour_utc"]) != 0 or cycle.hour != 0 or any(
            (cycle.minute, cycle.second, cycle.microsecond)
        ):
            raise ConfigError(f"{job_id} must use exact 00Z cycle")
        decision = parse_utc(str(raw["decision_time_utc"]))
        hours_raw = raw["forecast_hours"]
        valid_raw = raw["expected_valid_times_utc"]
        if not isinstance(hours_raw, list) or not isinstance(valid_raw, list):
            raise ConfigError(f"{job_id} forecast schedule must be arrays")
        try:
            hours = [int(value) for value in hours_raw]
        except (TypeError, ValueError) as exc:
            raise ConfigError(f"{job_id} has invalid forecast hours") from exc
        if (
            not hours
            or hours != sorted(set(hours))
            or any(hour < 0 for hour in hours)
            or int(raw["expected_projection_count"]) != len(hours)
            or len(valid_raw) != len(hours)
        ):
            raise ConfigError(f"{job_id} has inconsistent forecast schedule")
        lat, lon = stations[station]
        for forecast_hour, valid_text in zip(hours, valid_raw, strict=True):
            valid_time = parse_utc(str(valid_text))
            if valid_time != cycle + timedelta(hours=forecast_hour):
                raise ConfigError(
                    f"{job_id} f{forecast_hour:03d} valid time is inconsistent"
                )
            row = ExpectedRow(
                job_id=job_id,
                station=station,
                station_lat=lat,
                station_lon=lon,
                target_date_local=str(raw["target_date_local"]),
                model=model,
                cycle=cycle,
                forecast_hour=forecast_hour,
                valid_time=valid_time,
                decision_time=decision,
            )
            if row.key in seen_rows:
                raise ConfigError(f"duplicate expected row {row.key!r}")
            seen_rows.add(row.key)
            rows.append(row)
    return sorted(rows, key=lambda row: row.key)


def build_tasks(
    rows: Sequence[ExpectedRow],
    terminal_keys: set[tuple[str, str, str, int]] | None = None,
) -> list[ProjectionTask]:
    terminal = terminal_keys or set()
    grouped: dict[tuple[str, str, int], list[ExpectedRow]] = defaultdict(list)
    for row in rows:
        if row.key not in terminal:
            grouped[(row.model, iso_utc(row.cycle), row.forecast_hour)].append(row)
    return [
        ProjectionTask(
            model=model,
            cycle=parse_utc(cycle_text),
            forecast_hour=forecast_hour,
            targets=tuple(sorted(targets, key=lambda target: target.key)),
        )
        for (model, cycle_text, forecast_hour), targets in sorted(grouped.items())
    ]


def load_locked_config(
    path: Path,
    *,
    expected_config_sha256: str | None = None,
) -> tuple[dict[str, Any], dict[str, str]]:
    config_bytes = path.read_bytes()
    config_sha = sha256_bytes(config_bytes)
    if expected_config_sha256 is not None and config_sha != expected_config_sha256:
        raise ConfigError(
            f"config SHA-256 changed: {config_sha}; expected "
            f"{expected_config_sha256}"
        )
    try:
        config = json.loads(config_bytes)
    except json.JSONDecodeError as exc:
        raise ConfigError(f"invalid config JSON: {path}") from exc
    source_hashes = config.get("immutable_input_hashes_sha256")
    if not isinstance(source_hashes, dict):
        raise ConfigError("config lacks immutable_input_hashes_sha256")
    expected_nbm_sha = source_hashes.get(NBM_COLLECTOR_RELATIVE_PATH)
    if not isinstance(expected_nbm_sha, str):
        raise ConfigError("config lacks the NBM collector source hash")
    lineage = {
        "config_sha256": config_sha,
        "nbm_collector_sha256": expected_nbm_sha,
        "comparator_collector_sha256": sha256_file(Path(__file__).resolve()),
    }
    return config, lineage


def row_key(row: Mapping[str, Any]) -> tuple[str, str, str, int]:
    return (
        str(row["station"]),
        str(row["model_key"]),
        str(row["model_cycle_utc"]),
        int(row["forecast_hour"]),
    )


def _canonical_line(row: Mapping[str, Any]) -> str:
    return json.dumps(dict(row), sort_keys=True, separators=(",", ":")) + "\n"


def load_terminal_rows(
    path: Path,
    *,
    expected: Mapping[tuple[str, str, str, int], ExpectedRow],
    lineage: Mapping[str, str],
) -> dict[tuple[str, str, str, int], dict[str, Any]]:
    rows: dict[tuple[str, str, str, int], dict[str, Any]] = {}
    if not path.exists():
        return rows
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                key = row_key(row)
            except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
                raise ComparatorCollectionError(
                    f"invalid terminal row at {path}:{line_number}"
                ) from exc
            if key not in expected:
                raise ComparatorCollectionError(
                    f"unscheduled terminal row {key!r} at {path}:{line_number}"
                )
            if key in rows:
                raise ComparatorCollectionError(
                    f"duplicate terminal row {key!r} at {path}:{line_number}"
                )
            if row.get("status") not in {"ok", "excluded"}:
                raise ComparatorCollectionError(
                    f"non-terminal status at {path}:{line_number}"
                )
            for name, value in lineage.items():
                if row.get(name) != value:
                    raise ComparatorCollectionError(
                        f"lineage mismatch for {name} at {path}:{line_number}"
                    )
            target = expected[key]
            if (
                row.get("job_id") != target.job_id
                or row.get("forecast_valid_time_utc") != iso_utc(target.valid_time)
                or row.get("decision_time_utc") != iso_utc(target.decision_time)
            ):
                raise ComparatorCollectionError(
                    f"schedule mismatch at {path}:{line_number}"
                )
            rows[key] = row
    return rows


def append_jsonl(path: Path, rows: Iterable[Mapping[str, Any]]) -> int:
    materialized = list(rows)
    if not materialized:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        for row in materialized:
            handle.write(_canonical_line(row))
        handle.flush()
        os.fsync(handle.fileno())
    return len(materialized)


def _exclusion_row(
    outcome: Outcome, lineage: Mapping[str, str], access_time: datetime
) -> dict[str, Any]:
    if outcome.error is None:
        raise ComparatorCollectionError("excluded outcome lacks an error")
    row = _base_row(outcome.target, lineage)
    row.update(
        {
            "temperature_2m_f": None,
            "grid_lat": None,
            "grid_lon": None,
            "status": "excluded",
            "exclusion_class": type(outcome.error).__name__,
            "exclusion_reason": str(outcome.error),
            "recorded_at_utc": iso_utc(access_time),
        }
    )
    return row


def _failure_event(
    outcome: Outcome,
    lineage: Mapping[str, str],
    access_time: datetime,
    attempt: int,
) -> dict[str, Any]:
    if outcome.error is None:
        raise ComparatorCollectionError("failure outcome lacks an error")
    row = _base_row(outcome.target, lineage)
    row.update(
        {
            "event_type": "collection_failure",
            "attempt": attempt,
            "error_class": type(outcome.error).__name__,
            "error": str(outcome.error),
            "recorded_at_utc": iso_utc(access_time),
        }
    )
    return row


def load_failure_events(
    path: Path,
    *,
    expected_keys: set[tuple[str, str, str, int]],
    lineage: Mapping[str, str],
) -> tuple[list[dict[str, Any]], dict[tuple[str, str, str, int], int]]:
    events: list[dict[str, Any]] = []
    attempts: dict[tuple[str, str, str, int], int] = defaultdict(int)
    if not path.exists():
        return events, attempts
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                event = json.loads(line)
                key = row_key(event)
                attempt = int(event["attempt"])
            except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
                raise ComparatorCollectionError(
                    f"invalid failure event at {path}:{line_number}"
                ) from exc
            if key not in expected_keys or event.get("event_type") != "collection_failure":
                raise ComparatorCollectionError(
                    f"invalid failure event schedule at {path}:{line_number}"
                )
            for name, value in lineage.items():
                if event.get(name) != value:
                    raise ComparatorCollectionError(
                        f"failure lineage mismatch at {path}:{line_number}"
                    )
            if attempt < 1 or attempt <= attempts[key]:
                raise ComparatorCollectionError(
                    f"non-increasing failure attempt at {path}:{line_number}"
                )
            attempts[key] = attempt
            events.append(event)
    return events, attempts


def _frozen_grid_points(
    terminal: Mapping[
        tuple[str, str, str, int], Mapping[str, Any]
    ],
) -> dict[tuple[str, str], tuple[float, float]]:
    points: dict[tuple[str, str], tuple[float, float]] = {}
    for row in terminal.values():
        if row.get("status") != "ok":
            continue
        station_model = (str(row["station"]), str(row["model_key"]))
        point = (float(row["grid_lat"]), float(row["grid_lon"]))
        previous = points.get(station_model)
        if previous is not None and previous != point:
            raise ComparatorCollectionError(
                f"model grid point changed for {station_model!r}: "
                f"{previous!r} != {point!r}"
            )
        points[station_model] = point
    return points


def _write_json_atomic(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(dict(payload), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def build_manifest(
    *,
    expected_rows: Sequence[ExpectedRow],
    terminal: Mapping[tuple[str, str, str, int], Mapping[str, Any]],
    failure_events: Sequence[Mapping[str, Any]],
    lineage: Mapping[str, str],
    output_path: Path,
    events_path: Path,
    generated_at: datetime,
) -> dict[str, Any]:
    expected_keys = {row.key for row in expected_rows}
    ok = {key for key, row in terminal.items() if row["status"] == "ok"}
    excluded = {key for key, row in terminal.items() if row["status"] == "excluded"}
    unresolved = expected_keys - ok - excluded
    latest_failures: dict[tuple[str, str, str, int], Mapping[str, Any]] = {}
    for event in failure_events:
        key = row_key(event)
        if key in unresolved:
            latest_failures[key] = event

    jobs: dict[str, list[ExpectedRow]] = defaultdict(list)
    for row in expected_rows:
        jobs[row.job_id].append(row)
    complete_jobs: list[str] = []
    excluded_jobs: list[dict[str, Any]] = []
    incomplete_jobs: list[dict[str, Any]] = []
    for job_id, job_rows in sorted(jobs.items()):
        job_keys = {row.key for row in job_rows}
        excluded_count = len(job_keys & excluded)
        unresolved_count = len(job_keys & unresolved)
        if not excluded_count and not unresolved_count:
            complete_jobs.append(job_id)
        elif excluded_count:
            excluded_jobs.append(
                {
                    "job_id": job_id,
                    "excluded_projections": excluded_count,
                    "unresolved_projections": unresolved_count,
                    "policy": "exclude entire station-model-date",
                }
            )
        else:
            incomplete_jobs.append(
                {"job_id": job_id, "unresolved_projections": unresolved_count}
            )

    if unresolved:
        status = "incomplete"
    elif excluded:
        status = "complete_with_exclusions"
    else:
        status = "complete"
    frozen_grid_points = {
        f"{station}|{model}": {"grid_lat": grid_lat, "grid_lon": grid_lon}
        for (station, model), (grid_lat, grid_lon) in sorted(
            _frozen_grid_points(terminal).items()
        )
    }
    return {
        "schema_version": 1,
        "status": status,
        "generated_at_utc": iso_utc(generated_at),
        "lineage": dict(lineage),
        "output_jsonl": str(output_path),
        "failure_events_jsonl": str(events_path),
        "output_sha256": sha256_file(output_path) if output_path.exists() else None,
        "failure_events_sha256": (
            sha256_file(events_path) if events_path.exists() else None
        ),
        "scheduled_jobs": len(jobs),
        "scheduled_rows": len(expected_rows),
        "ok_rows": len(ok),
        "excluded_rows": len(excluded),
        "unresolved_rows": len(unresolved),
        "failure_attempts_preserved": len(failure_events),
        "frozen_grid_points": frozen_grid_points,
        "complete_jobs": complete_jobs,
        "excluded_jobs": excluded_jobs,
        "incomplete_jobs": incomplete_jobs,
        "exclusions": [
            terminal[key]
            for key in sorted(excluded)
        ],
        "unresolved_failures": [
            latest_failures[key]
            for key in sorted(latest_failures)
        ],
        "gates": {
            "jobs_source": "config comparator_jobs only",
            "fixed_cycles": "exact 00Z HRRR/GFS; no fallback",
            "causal_availability": "max(GRIB, index Last-Modified) + 15m <= decision",
            "common_projection_policy": "exclude entire station-model-date on any exclusion",
            "market_or_target_inputs": False,
        },
    }


class ThreadLocalSessions:
    def __init__(self, factory: Callable[[], Any]) -> None:
        self._factory = factory
        self._local = threading.local()
        self._sessions: list[Any] = []
        self._lock = threading.Lock()

    def get(self) -> Any:
        session = getattr(self._local, "session", None)
        if session is None:
            session = self._factory()
            self._local.session = session
            with self._lock:
                self._sessions.append(session)
        return session

    def close(self) -> None:
        for session in self._sessions:
            close = getattr(session, "close", None)
            if close is not None:
                close()


def run_collection(
    config: Mapping[str, Any],
    *,
    lineage: Mapping[str, str],
    output_path: Path,
    events_path: Path,
    manifest_path: Path,
    session_factory: Callable[[], Any] = requests.Session,
    decoder: Callable[
        [bytes, Mapping[str, Mapping[str, float]]], dict[str, dict[str, float]]
    ] = decode_tmp2m_stations,
    now_fn: Callable[[], datetime] = now_utc,
    timeout_seconds: float = 90.0,
    workers: int = 8,
) -> dict[str, Any]:
    if workers < 1:
        raise ValueError("workers must be at least 1")
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be positive")
    expected_rows = build_expected_rows(config)
    expected = {row.key: row for row in expected_rows}
    terminal = load_terminal_rows(
        output_path, expected=expected, lineage=lineage
    )
    frozen_grid_points = _frozen_grid_points(terminal)
    failure_events, attempts = load_failure_events(
        events_path, expected_keys=set(expected), lineage=lineage
    )
    tasks = build_tasks(expected_rows, set(terminal))
    sessions = ThreadLocalSessions(session_factory)

    def run(task: ProjectionTask) -> list[Outcome]:
        return execute_projection(
            task,
            session=sessions.get(),
            lineage=lineage,
            decoder=decoder,
            now_fn=now_fn,
            timeout_seconds=timeout_seconds,
        )

    try:
        with ThreadPoolExecutor(max_workers=workers) as executor:
            for outcomes in executor.map(run, tasks):
                terminal_rows: list[dict[str, Any]] = []
                new_events: list[dict[str, Any]] = []
                recorded_at = now_fn().astimezone(timezone.utc)
                for outcome in outcomes:
                    if outcome.target.key in terminal:
                        continue
                    if outcome.status == "ok":
                        if outcome.row is None:
                            raise ComparatorCollectionError(
                                "ok outcome lacks observation row"
                            )
                        row = dict(outcome.row)
                        station_model = (
                            outcome.target.station,
                            outcome.target.model,
                        )
                        point = (
                            float(row["grid_lat"]),
                            float(row["grid_lon"]),
                        )
                        frozen = frozen_grid_points.get(station_model)
                        if frozen is not None and point != frozen:
                            grid_error = DecodeError(
                                f"model grid point changed for {station_model!r}: "
                                f"{frozen!r} != {point!r}"
                            )
                            terminal_rows.append(
                                _exclusion_row(
                                    Outcome(
                                        outcome.target,
                                        "excluded",
                                        error=grid_error,
                                    ),
                                    lineage,
                                    recorded_at,
                                )
                            )
                        else:
                            frozen_grid_points[station_model] = point
                            terminal_rows.append(row)
                    elif outcome.status == "excluded":
                        terminal_rows.append(
                            _exclusion_row(outcome, lineage, recorded_at)
                        )
                    elif outcome.status == "failure":
                        attempts[outcome.target.key] += 1
                        new_events.append(
                            _failure_event(
                                outcome,
                                lineage,
                                recorded_at,
                                attempts[outcome.target.key],
                            )
                        )
                    else:
                        raise ComparatorCollectionError(
                            f"unknown outcome status {outcome.status!r}"
                        )
                append_jsonl(output_path, terminal_rows)
                for row in terminal_rows:
                    terminal[row_key(row)] = row
                append_jsonl(events_path, new_events)
                failure_events.extend(new_events)
                manifest = build_manifest(
                    expected_rows=expected_rows,
                    terminal=terminal,
                    failure_events=failure_events,
                    lineage=lineage,
                    output_path=output_path,
                    events_path=events_path,
                    generated_at=recorded_at,
                )
                _write_json_atomic(manifest_path, manifest)
    finally:
        sessions.close()

    manifest = build_manifest(
        expected_rows=expected_rows,
        terminal=terminal,
        failure_events=failure_events,
        lineage=lineage,
        output_path=output_path,
        events_path=events_path,
        generated_at=now_fn().astimezone(timezone.utc),
    )
    _write_json_atomic(manifest_path, manifest)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--events", type=Path)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--expected-config-sha256", required=True)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--timeout-seconds", type=float, default=90.0)
    args = parser.parse_args()
    events_path = args.events or args.output.with_suffix(".failures.jsonl")
    manifest_path = args.manifest or args.output.with_suffix(".manifest.json")

    config, lineage = load_locked_config(
        args.config.resolve(),
        expected_config_sha256=args.expected_config_sha256,
    )
    manifest = run_collection(
        config,
        lineage=lineage,
        output_path=args.output.resolve(),
        events_path=events_path.resolve(),
        manifest_path=manifest_path.resolve(),
        workers=args.workers,
        timeout_seconds=args.timeout_seconds,
    )
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0 if manifest["status"] == "complete" else 2


if __name__ == "__main__":
    raise SystemExit(main())
