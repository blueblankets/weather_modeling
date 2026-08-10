"""Collect causally available NBM Core TMP:2m slices from NOAA's public archive.

The collector is intentionally a bounded sidecar.  A JSON configuration names
the exact model cycles, forecast hours, decision times, and stations to collect:

{
  "latency_margin_minutes": 15,
  "stations": {
    "KORD": {"lat": 41.9602, "lon": -87.9316}
  },
  "jobs": [
    {
      "cycle_utc": "2024-05-01T01:00:00Z",
      "forecast_hours": [24, 25],
      "decision_time_utc": "2024-05-01T04:00:00Z"
    }
  ]
}

For each cycle/lead, the NBM v4 Core index and GRIB object are inspected
independently.  The deterministic TMP:2 m above ground message is downloaded
by byte range only after both object timestamps, plus the configured latency
margin, pass the decision-time gate.  One decoded slice serves every configured
station.  Output is append-only JSONL and resumes by station/cycle/lead key.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import tempfile
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

import requests


NBM_BASE_URL = "https://noaa-nbm-grib2-pds.s3.amazonaws.com"
MODEL_KEY = "nbm_core_v4"
SOURCE_KIND = "noaa_native_indexed_grib"
DEFAULT_OUTPUT = Path("data/intraday_weather_model_backfill/nbm_native_t24.jsonl")
_CONTENT_RANGE_RE = re.compile(r"^bytes (\d+)-(\d+)/(\d+|\*)$")


class NBMCollectionError(RuntimeError):
    """Base class for fail-closed collection errors."""


class IndexSelectionError(NBMCollectionError):
    """The index does not identify exactly one deterministic TMP:2m message."""


class AvailabilityError(NBMCollectionError):
    """The source object was not causally available by the decision time."""


class SourceIdentityError(NBMCollectionError):
    """The archive response did not preserve the preflight source identity."""


@dataclass(frozen=True)
class ObjectMetadata:
    last_modified: datetime
    etag: str
    content_length: int | None
    accessed_at: datetime


@dataclass(frozen=True)
class IndexRecord:
    line: str
    start: int
    end: int

    @property
    def byte_range(self) -> str:
        return f"{self.start}-{self.end}"


def parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError(f"timestamp must include a UTC offset: {value!r}")
    return parsed.astimezone(timezone.utc)


def iso_utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def nbm_urls(cycle: datetime, forecast_hour: int) -> tuple[str, str]:
    cycle = cycle.astimezone(timezone.utc)
    if forecast_hour < 0:
        raise ValueError("forecast hour must be non-negative")
    key = (
        f"blend.{cycle:%Y%m%d}/{cycle:%H}/core/"
        f"blend.t{cycle:%H}z.core.f{forecast_hour:03d}.co.grib2"
    )
    grib_url = f"{NBM_BASE_URL}/{key}"
    return grib_url, f"{grib_url}.idx"


def _parse_last_modified(value: str | None, *, url: str) -> datetime:
    if not value:
        raise SourceIdentityError(f"missing Last-Modified for {url}")
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError) as exc:
        raise SourceIdentityError(f"invalid Last-Modified for {url}: {value!r}") from exc
    if parsed.tzinfo is None:
        raise SourceIdentityError(f"Last-Modified lacks timezone for {url}")
    return parsed.astimezone(timezone.utc)


def _required_etag(value: str | None, *, url: str) -> str:
    if not value or not value.strip():
        raise SourceIdentityError(f"missing ETag for {url}")
    return value.strip()


def _metadata_from_response(
    response: Any,
    *,
    url: str,
    accessed_at: datetime,
    require_length: bool,
) -> ObjectMetadata:
    raw_length = response.headers.get("Content-Length")
    content_length: int | None = None
    if raw_length is not None:
        try:
            content_length = int(raw_length)
        except ValueError as exc:
            raise SourceIdentityError(f"invalid Content-Length for {url}: {raw_length!r}") from exc
        if content_length < 1:
            raise SourceIdentityError(f"non-positive Content-Length for {url}")
    if require_length and content_length is None:
        raise SourceIdentityError(f"missing Content-Length for {url}")
    return ObjectMetadata(
        last_modified=_parse_last_modified(response.headers.get("Last-Modified"), url=url),
        etag=_required_etag(response.headers.get("ETag"), url=url),
        content_length=content_length,
        accessed_at=accessed_at,
    )


def _require_same_identity(
    expected: ObjectMetadata,
    observed: ObjectMetadata,
    *,
    url: str,
) -> None:
    if (
        expected.last_modified != observed.last_modified
        or expected.etag != observed.etag
        or expected.content_length != observed.content_length
    ):
        raise SourceIdentityError(f"source identity changed during collection: {url}")


def select_deterministic_tmp2m(index_text: str, grib_size: int) -> IndexRecord:
    """Select exactly one deterministic TMP:2m record and derive its byte range."""
    if grib_size < 1:
        raise IndexSelectionError("GRIB object size must be positive")

    parsed_lines: list[tuple[str, int, list[str]]] = []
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
        if parsed_lines and offset <= parsed_lines[-1][1]:
            raise IndexSelectionError("index offsets are not strictly increasing")
        parsed_lines.append((line, offset, fields))

    deterministic: list[int] = []
    excluded_std_dev = 0
    for position, (line, _offset, fields) in enumerate(parsed_lines):
        is_tmp2m = fields[3].strip() == "TMP" and fields[4].strip() == "2 m above ground"
        if not is_tmp2m:
            continue
        if "ens std dev" in line.lower():
            excluded_std_dev += 1
            continue
        deterministic.append(position)

    if len(deterministic) != 1:
        detail = (
            f"found {len(deterministic)} deterministic candidates"
            f" after excluding {excluded_std_dev} ensemble std-dev record(s)"
        )
        raise IndexSelectionError(f"TMP:2 m above ground selection is ambiguous or missing: {detail}")

    selected_position = deterministic[0]
    line, start, _fields = parsed_lines[selected_position]
    end = (
        parsed_lines[selected_position + 1][1] - 1
        if selected_position + 1 < len(parsed_lines)
        else grib_size - 1
    )
    if start >= grib_size or end < start or end >= grib_size:
        raise IndexSelectionError(
            f"selected byte range {start}-{end} is outside GRIB size {grib_size}"
        )
    return IndexRecord(line=line, start=start, end=end)


def causal_availability(
    idx_last_modified: datetime,
    grib_last_modified: datetime,
    decision_time: datetime,
    latency_margin: timedelta,
) -> tuple[datetime, datetime]:
    if latency_margin < timedelta(0):
        raise ValueError("latency margin must be non-negative")
    source_available = max(idx_last_modified, grib_last_modified)
    gated_available = source_available + latency_margin
    if gated_available > decision_time:
        raise AvailabilityError(
            "NBM source is unavailable at decision time: "
            f"max_last_modified={iso_utc(source_available)}, "
            f"margin_seconds={int(latency_margin.total_seconds())}, "
            f"decision_time={iso_utc(decision_time)}"
        )
    return source_available, gated_available


def decode_tmp2m_stations(
    payload: bytes,
    stations: Mapping[str, Mapping[str, float]],
) -> dict[str, dict[str, float]]:
    """Decode one GRIB message and sample the nearest grid point for all stations."""
    import numpy as np
    import xarray as xr

    with tempfile.TemporaryDirectory(prefix="noaa_nbm_core_") as temp_dir:
        path = Path(temp_dir) / "tmp2m.grib2"
        path.write_bytes(payload)
        dataset = xr.open_dataset(path, engine="cfgrib", backend_kwargs={"indexpath": ""})
        try:
            variables = list(dataset.data_vars)
            if len(variables) != 1:
                raise NBMCollectionError(
                    f"expected one decoded TMP variable, found {variables!r}"
                )
            values = np.asarray(dataset[variables[0]].values).squeeze()
            latitudes = np.asarray(dataset["latitude"].values)
            longitudes = np.asarray(dataset["longitude"].values)
            lon_comparable = np.where(longitudes > 180, longitudes - 360, longitudes)

            samples: dict[str, dict[str, float]] = {}
            for station, location in stations.items():
                target_lat = float(location["lat"])
                target_lon = float(location["lon"])
                if latitudes.ndim == 1 and lon_comparable.ndim == 1:
                    y_index = int(np.nanargmin(np.abs(latitudes - target_lat)))
                    x_index = int(np.nanargmin(np.abs(lon_comparable - target_lon)))
                    kelvin = float(values[y_index, x_index])
                    grid_lat = float(latitudes[y_index])
                    grid_lon = float(lon_comparable[x_index])
                else:
                    distance2 = (
                        (latitudes - target_lat) ** 2
                        + (lon_comparable - target_lon) ** 2
                    )
                    indices = np.unravel_index(np.nanargmin(distance2), distance2.shape)
                    kelvin = float(values[indices])
                    grid_lat = float(latitudes[indices])
                    grid_lon = float(lon_comparable[indices])
                if not math.isfinite(kelvin):
                    raise NBMCollectionError(f"non-finite TMP value for station {station}")
                samples[station] = {
                    "temperature_2m_f": round((kelvin - 273.15) * 9 / 5 + 32, 4),
                    "grid_lat": round(grid_lat, 6),
                    "grid_lon": round(grid_lon, 6),
                }
            return samples
        finally:
            dataset.close()


def _require_status(response: Any, expected: int, *, url: str, method: str) -> None:
    if response.status_code != expected:
        raise NBMCollectionError(
            f"{method} {url} returned HTTP {response.status_code}; required {expected}"
        )


def _validate_range_response(
    response: Any,
    *,
    grib_url: str,
    record: IndexRecord,
    metadata: ObjectMetadata,
) -> None:
    _require_status(response, 206, url=grib_url, method="GET range")
    content_range = response.headers.get("Content-Range", "")
    match = _CONTENT_RANGE_RE.fullmatch(content_range.strip())
    if not match:
        raise SourceIdentityError(f"missing or invalid Content-Range for {grib_url}")
    start, end = int(match.group(1)), int(match.group(2))
    if (start, end) != (record.start, record.end):
        raise SourceIdentityError(
            f"Content-Range {start}-{end} does not match request {record.byte_range}"
        )
    total = match.group(3)
    if total == "*" or int(total) != metadata.content_length:
        raise SourceIdentityError(
            f"Content-Range total {total!r} does not match GRIB size "
            f"{metadata.content_length}"
        )
    if len(response.content) != record.end - record.start + 1:
        raise SourceIdentityError("range payload length does not match requested byte range")
    response_etag = _required_etag(response.headers.get("ETag"), url=grib_url)
    response_modified = _parse_last_modified(
        response.headers.get("Last-Modified"), url=grib_url
    )
    if response_etag != metadata.etag or response_modified != metadata.last_modified:
        raise SourceIdentityError("GRIB object identity changed between HEAD and range GET")


def _validate_full_response(
    response: Any,
    *,
    url: str,
    metadata: ObjectMetadata,
) -> None:
    _require_status(response, 200, url=url, method="GET")
    response_etag = _required_etag(response.headers.get("ETag"), url=url)
    response_modified = _parse_last_modified(
        response.headers.get("Last-Modified"), url=url
    )
    if response_etag != metadata.etag or response_modified != metadata.last_modified:
        raise SourceIdentityError(
            "index object identity changed between HEAD and GET"
        )
    if metadata.content_length is None:
        raise SourceIdentityError(f"missing preflight Content-Length for {url}")
    raw_length = response.headers.get("Content-Length")
    if raw_length is None:
        raise SourceIdentityError(f"missing GET Content-Length for {url}")
    try:
        response_length = int(raw_length)
    except ValueError as exc:
        raise SourceIdentityError(
            f"invalid GET Content-Length for {url}: {raw_length!r}"
        ) from exc
    if response_length != metadata.content_length:
        raise SourceIdentityError(
            f"GET Content-Length {response_length} does not match HEAD "
            f"{metadata.content_length} for {url}"
        )
    if len(response.content) != metadata.content_length:
        raise SourceIdentityError(
            f"index payload length {len(response.content)} does not match "
            f"Content-Length {metadata.content_length}"
        )


def collect_slice(
    *,
    cycle: datetime,
    forecast_hour: int,
    decision_time: datetime,
    stations: Mapping[str, Mapping[str, float]],
    latency_margin: timedelta,
    session: Any,
    decoder: Callable[
        [bytes, Mapping[str, Mapping[str, float]]], dict[str, dict[str, float]]
    ] = decode_tmp2m_stations,
    now_fn: Callable[[], datetime] = _now_utc,
    timeout_seconds: float = 90.0,
) -> list[dict[str, Any]]:
    """Fetch, causally gate, decode, and sample one NBM cycle/lead slice."""
    grib_url, idx_url = nbm_urls(cycle, forecast_hour)

    idx_head = session.head(idx_url, timeout=timeout_seconds)
    idx_head_accessed_at = now_fn().astimezone(timezone.utc)
    _require_status(idx_head, 200, url=idx_url, method="HEAD")
    idx_metadata = _metadata_from_response(
        idx_head,
        url=idx_url,
        accessed_at=idx_head_accessed_at,
        require_length=True,
    )

    grib_head = session.head(grib_url, timeout=timeout_seconds)
    grib_head_accessed_at = now_fn().astimezone(timezone.utc)
    _require_status(grib_head, 200, url=grib_url, method="HEAD")
    grib_metadata = _metadata_from_response(
        grib_head,
        url=grib_url,
        accessed_at=grib_head_accessed_at,
        require_length=True,
    )
    if grib_metadata.content_length is None:
        raise SourceIdentityError(f"missing Content-Length for {grib_url}")

    source_available, gated_available = causal_availability(
        idx_metadata.last_modified,
        grib_metadata.last_modified,
        decision_time,
        latency_margin,
    )

    idx_response = session.get(
        idx_url,
        headers={"If-Match": idx_metadata.etag},
        timeout=timeout_seconds,
    )
    idx_accessed_at = now_fn().astimezone(timezone.utc)
    _validate_full_response(
        idx_response,
        url=idx_url,
        metadata=idx_metadata,
    )
    try:
        index_text = idx_response.content.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise IndexSelectionError("NBM index is not valid UTF-8") from exc
    index_sha256 = hashlib.sha256(idx_response.content).hexdigest()
    record = select_deterministic_tmp2m(index_text, grib_metadata.content_length)

    range_response = session.get(
        grib_url,
        headers={
            "Range": f"bytes={record.byte_range}",
            "If-Match": grib_metadata.etag,
        },
        timeout=timeout_seconds,
    )
    range_accessed_at = now_fn().astimezone(timezone.utc)
    _validate_range_response(
        range_response,
        grib_url=grib_url,
        record=record,
        metadata=grib_metadata,
    )
    payload_sha256 = hashlib.sha256(range_response.content).hexdigest()
    idx_recheck = session.head(idx_url, timeout=timeout_seconds)
    idx_recheck_at = now_fn().astimezone(timezone.utc)
    _require_status(idx_recheck, 200, url=idx_url, method="HEAD recheck")
    idx_recheck_metadata = _metadata_from_response(
        idx_recheck,
        url=idx_url,
        accessed_at=idx_recheck_at,
        require_length=True,
    )
    grib_recheck = session.head(grib_url, timeout=timeout_seconds)
    grib_recheck_at = now_fn().astimezone(timezone.utc)
    _require_status(grib_recheck, 200, url=grib_url, method="HEAD recheck")
    grib_recheck_metadata = _metadata_from_response(
        grib_recheck,
        url=grib_url,
        accessed_at=grib_recheck_at,
        require_length=True,
    )
    _require_same_identity(idx_metadata, idx_recheck_metadata, url=idx_url)
    _require_same_identity(grib_metadata, grib_recheck_metadata, url=grib_url)
    station_samples = decoder(range_response.content, stations)
    if set(station_samples) != set(stations):
        raise NBMCollectionError("decoder did not return exactly the configured stations")

    cycle = cycle.astimezone(timezone.utc)
    valid_time = cycle + timedelta(hours=forecast_hour)
    rows: list[dict[str, Any]] = []
    for station in sorted(stations):
        location = stations[station]
        sample = station_samples[station]
        rows.append(
            {
                "record_id": f"{MODEL_KEY}_{cycle:%Y%m%dT%H%MZ}_f{forecast_hour:03d}_{station}",
                "station": station,
                "station_lat": float(location["lat"]),
                "station_lon": float(location["lon"]),
                "model_key": MODEL_KEY,
                "source_kind": SOURCE_KIND,
                "model_cycle_utc": iso_utc(cycle),
                "forecast_hour": forecast_hour,
                "forecast_valid_time_utc": iso_utc(valid_time),
                "decision_time_utc": iso_utc(decision_time),
                "temperature_2m_f": sample["temperature_2m_f"],
                "grid_lat": sample["grid_lat"],
                "grid_lon": sample["grid_lon"],
                "noaa_grib_url": grib_url,
                "noaa_idx_url": idx_url,
                "noaa_grib_last_modified_utc": iso_utc(grib_metadata.last_modified),
                "noaa_idx_last_modified_utc": iso_utc(idx_metadata.last_modified),
                "noaa_grib_etag": grib_metadata.etag,
                "noaa_idx_etag": idx_metadata.etag,
                "noaa_grib_head_status": 200,
                "noaa_idx_head_status": 200,
                "noaa_idx_http_status": 200,
                "noaa_grib_http_status": 206,
                "noaa_grib_content_length": grib_metadata.content_length,
                "noaa_idx_content_length": idx_metadata.content_length,
                "noaa_range_content_length": len(range_response.content),
                "noaa_byte_range": record.byte_range,
                "noaa_content_range": range_response.headers.get(
                    "Content-Range"
                ),
                "noaa_index_record": record.line,
                "raw_index_sha256": index_sha256,
                "raw_payload_sha256": payload_sha256,
                "source_available_at_utc": iso_utc(source_available),
                "latency_margin_seconds": int(latency_margin.total_seconds()),
                "causal_available_at_utc": iso_utc(gated_available),
                "idx_accessed_at_utc": iso_utc(idx_metadata.accessed_at),
                "idx_get_accessed_at_utc": iso_utc(idx_accessed_at),
                "grib_head_accessed_at_utc": iso_utc(grib_metadata.accessed_at),
                "grib_range_accessed_at_utc": iso_utc(range_accessed_at),
                "idx_recheck_accessed_at_utc": iso_utc(
                    idx_recheck_metadata.accessed_at
                ),
                "grib_recheck_accessed_at_utc": iso_utc(
                    grib_recheck_metadata.accessed_at
                ),
                "request_access_time_utc": iso_utc(range_accessed_at),
                "status": "ok",
            }
        )
    return rows


def row_key(row: Mapping[str, Any]) -> tuple[str, str, int]:
    return (
        str(row["station"]),
        str(row["model_cycle_utc"]),
        int(row["forecast_hour"]),
    )


def load_completed_keys(
    path: Path,
    *,
    required_lineage: Mapping[str, str] | None = None,
) -> set[tuple[str, str, int]]:
    completed: set[tuple[str, str, int]] = set()
    if not path.exists():
        return completed
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                key = row_key(row)
            except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
                raise NBMCollectionError(
                    f"invalid resume row at {path}:{line_number}"
                ) from exc
            if row.get("status") != "ok":
                raise NBMCollectionError(
                    f"non-ok resume row at {path}:{line_number}"
                )
            for field, expected in (required_lineage or {}).items():
                if row.get(field) != expected:
                    raise NBMCollectionError(
                        f"resume lineage mismatch for {field} at "
                        f"{path}:{line_number}"
                    )
            if key in completed:
                raise NBMCollectionError(
                    f"duplicate resume key {key!r} at {path}:{line_number}"
                )
            completed.add(key)
    return completed


def append_new_rows(
    path: Path,
    rows: Iterable[Mapping[str, Any]],
    completed: set[tuple[str, str, int]],
) -> int:
    pending: list[tuple[tuple[str, str, int], Mapping[str, Any]]] = []
    seen = set(completed)
    for row in rows:
        key = row_key(row)
        if key in seen:
            continue
        seen.add(key)
        pending.append((key, row))
    if not pending:
        return 0

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        for _key, row in pending:
            handle.write(json.dumps(dict(row), sort_keys=True, separators=(",", ":")) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    completed.update(key for key, _row in pending)
    return len(pending)


def append_error(path: Path, record: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(
            json.dumps(dict(record), sort_keys=True, separators=(",", ":"))
            + "\n"
        )
        handle.flush()
        os.fsync(handle.fileno())


def _validated_stations(raw: Any) -> dict[str, dict[str, float]]:
    if not isinstance(raw, dict) or not raw:
        raise ValueError("config stations must be a non-empty object")
    stations: dict[str, dict[str, float]] = {}
    for station, location in raw.items():
        if not isinstance(location, dict) or "lat" not in location or "lon" not in location:
            raise ValueError(f"station {station!r} must define lat and lon")
        lat, lon = float(location["lat"]), float(location["lon"])
        if not math.isfinite(lat) or not math.isfinite(lon):
            raise ValueError(f"station {station!r} coordinates must be finite")
        if not -90 <= lat <= 90 or not -180 <= lon <= 180:
            raise ValueError(f"station {station!r} coordinates are out of range")
        stations[str(station)] = {"lat": lat, "lon": lon}
    return stations


def _expanded_jobs(raw: Any) -> list[tuple[datetime, int, datetime]]:
    if not isinstance(raw, list) or not raw:
        raise ValueError("config jobs must be a non-empty array")
    jobs: dict[tuple[datetime, int], datetime] = {}
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError("each job must be an object")
        cycle = parse_utc(str(item["cycle_utc"]))
        decision = parse_utc(str(item["decision_time_utc"]))
        raw_hours = item["forecast_hours"]
        hours = [raw_hours] if isinstance(raw_hours, int) else raw_hours
        if not isinstance(hours, list) or not hours:
            raise ValueError("forecast_hours must be an integer or non-empty array")
        for raw_hour in hours:
            hour = int(raw_hour)
            if hour < 0:
                raise ValueError("forecast hours must be non-negative")
            key = (cycle, hour)
            existing_decision = jobs.get(key)
            if existing_decision is not None and existing_decision != decision:
                raise ValueError(
                    "one cycle/forecast-hour cannot have conflicting decision times: "
                    f"{iso_utc(cycle)} f{hour:03d}"
                )
            jobs[key] = decision
    return sorted(
        (cycle, forecast_hour, decision)
        for (cycle, forecast_hour), decision in jobs.items()
    )


def run_collection(
    config: Mapping[str, Any],
    output_path: Path,
    *,
    session: Any,
    decoder: Callable[
        [bytes, Mapping[str, Mapping[str, float]]], dict[str, dict[str, float]]
    ] = decode_tmp2m_stations,
    now_fn: Callable[[], datetime] = _now_utc,
    timeout_seconds: float = 90.0,
    error_path: Path | None = None,
    continue_on_error: bool = True,
) -> dict[str, int]:
    stations = _validated_stations(config.get("stations"))
    jobs = _expanded_jobs(config.get("jobs"))
    margin = timedelta(minutes=float(config.get("latency_margin_minutes", 15)))
    if margin < timedelta(0):
        raise ValueError("latency_margin_minutes must be non-negative")

    required_lineage = {
        field: str(config[source])
        for field, source in (
            ("collection_config_sha256", "_collection_config_sha256"),
            ("collector_sha256", "_collector_sha256"),
            ("experiment_config_sha256", "_experiment_config_sha256"),
        )
        if config.get(source)
    }
    completed = load_completed_keys(
        output_path,
        required_lineage=required_lineage,
    )
    expected_station_keys = set(stations)
    skipped_jobs = 0
    fetched_jobs = 0
    failed_jobs = 0
    appended_rows = 0
    for cycle, forecast_hour, decision in jobs:
        cycle_text = iso_utc(cycle)
        existing_stations = {
            station
            for station in expected_station_keys
            if (station, cycle_text, forecast_hour) in completed
        }
        if existing_stations == expected_station_keys:
            skipped_jobs += 1
            continue
        try:
            rows = collect_slice(
                cycle=cycle,
                forecast_hour=forecast_hour,
                decision_time=decision,
                stations=stations,
                latency_margin=margin,
                session=session,
                decoder=decoder,
                now_fn=now_fn,
                timeout_seconds=timeout_seconds,
            )
            for row in rows:
                if config.get("_collection_config_sha256"):
                    row["collection_config_sha256"] = str(
                        config["_collection_config_sha256"]
                    )
                if config.get("_collector_sha256"):
                    row["collector_sha256"] = str(
                        config["_collector_sha256"]
                    )
                if config.get("_experiment_config_sha256"):
                    row["experiment_config_sha256"] = str(
                        config["_experiment_config_sha256"]
                    )
            fetched_jobs += 1
            appended_rows += append_new_rows(output_path, rows, completed)
        except Exception as exc:
            failed_jobs += 1
            if error_path is not None:
                append_error(
                    error_path,
                    {
                        "record_type": "collection_error",
                        "cycle_utc": iso_utc(cycle),
                        "forecast_hour": forecast_hour,
                        "decision_time_utc": iso_utc(decision),
                        "stations": sorted(stations),
                        "error_type": type(exc).__name__,
                        "error": repr(exc),
                        "failed_at_utc": iso_utc(
                            now_fn().astimezone(timezone.utc)
                        ),
                        "collection_config_sha256": config.get(
                            "_collection_config_sha256"
                        ),
                        "collector_sha256": config.get("_collector_sha256"),
                        "experiment_config_sha256": config.get(
                            "_experiment_config_sha256"
                        ),
                    },
                )
            if not continue_on_error:
                raise

    return {
        "jobs_configured": len(jobs),
        "jobs_fetched": fetched_jobs,
        "jobs_failed": failed_jobs,
        "jobs_skipped_complete": skipped_jobs,
        "rows_appended": appended_rows,
        "rows_complete": len(completed),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--errors", type=Path)
    parser.add_argument("--experiment-config-sha256", required=True)
    parser.add_argument("--timeout-seconds", type=float, default=90.0)
    parser.add_argument("--fail-fast", action="store_true")
    args = parser.parse_args()
    if args.timeout_seconds <= 0:
        raise ValueError("timeout-seconds must be positive")
    if not re.fullmatch(r"[0-9a-f]{64}", args.experiment_config_sha256):
        raise ValueError("experiment-config-sha256 must be a lowercase SHA-256")

    config_bytes = args.config.read_bytes()
    config = json.loads(config_bytes)
    config["_collection_config_sha256"] = hashlib.sha256(
        config_bytes
    ).hexdigest()
    config["_collector_sha256"] = hashlib.sha256(
        Path(__file__).read_bytes()
    ).hexdigest()
    config["_experiment_config_sha256"] = args.experiment_config_sha256
    error_path = args.errors or args.output.with_suffix(
        f"{args.output.suffix}.errors.jsonl"
    )
    with requests.Session() as session:
        summary = run_collection(
            config,
            args.output,
            session=session,
            timeout_seconds=args.timeout_seconds,
            error_path=error_path,
            continue_on_error=not args.fail_fast,
        )
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0 if summary["jobs_failed"] == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
