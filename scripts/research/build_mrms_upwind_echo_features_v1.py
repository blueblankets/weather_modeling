"""Build causal, receipt-timed MRMS echo features without labels or scores."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
RESEARCH_DIR = Path(__file__).resolve().parent
if str(RESEARCH_DIR) not in sys.path:
    sys.path.insert(0, str(RESEARCH_DIR))

import capture_mrms_receipt_integrity_smoke_v1 as capture  # noqa: E402

UTC = timezone.utc
EXPERIMENT_ID = "mrms_upwind_echo_feature_adapter_v1"
PRODUCT_PREFIX = "CONUS/MergedReflectivityQC_02.00/"
FILENAME = re.compile(
    r"^CONUS/MergedReflectivityQC_02\.00/(?P<folder_date>\d{8})/"
    r"MRMS_MergedReflectivityQC_02\.00_(?P<filename_date>\d{8})-"
    r"(?P<time>\d{6})\.grib2\.gz$"
)
CURRENT_SCAN_MAX_AGE = timedelta(minutes=10)
LAG_MIN_AGE = timedelta(minutes=10)
LAG_MAX_AGE = timedelta(minutes=20)
ECHO_THRESHOLD_DBZ = 20.0
WIND_SECTOR_HALF_ANGLE_DEG = 45.0
WGS84_A_M = 6_378_137.0
WGS84_F = 1.0 / 298.257223563
WGS84_B_M = (1.0 - WGS84_F) * WGS84_A_M


class AdapterError(RuntimeError):
    """Input evidence does not satisfy the frozen source contract."""


@dataclass(frozen=True)
class GridSpec:
    ni: int
    nj: int
    first_lat: float
    first_lon: float
    i_increment: float
    j_increment: float
    missing_value: float


@dataclass(frozen=True)
class GridData:
    spec: GridSpec
    values: np.ndarray
    metadata: dict[str, Any]


@dataclass(frozen=True)
class ScanRecord:
    key: str
    record: dict[str, Any]
    product_time: datetime


def parse_utc(value: str | datetime) -> datetime:
    if isinstance(value, datetime):
        result = value
    else:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise AdapterError(f"timestamp must include a timezone: {value!r}")
    return result.astimezone(UTC)


def iso_utc(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest().upper()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def _float_close(actual: Any, expected: float, *, tolerance: float = 1e-6) -> bool:
    try:
        return math.isclose(float(actual), expected, rel_tol=0.0, abs_tol=tolerance)
    except (TypeError, ValueError):
        return False


def validate_grid_metadata(metadata: dict[str, Any], value_count: int) -> GridSpec:
    """Fail closed unless the exact MRMS grid, product level, and scan order match."""
    exact_integers = {
        "Ni": 7000,
        "Nj": 3500,
        "discipline": 209,
        "parameterCategory": 9,
        "parameterNumber": 0,
        "typeOfFirstFixedSurface": 102,
        "scaledValueOfFirstFixedSurface": 2000,
        "level": 2000,
        "scanningMode": 0,
        "iScansNegatively": 0,
        "jScansPositively": 0,
        "jPointsAreConsecutive": 0,
        "alternativeRowScanning": 0,
    }
    for key, expected in exact_integers.items():
        if int(metadata.get(key, -1)) != expected:
            raise AdapterError(
                f"unsupported MRMS grid metadata {key}: {metadata.get(key)!r} != {expected}"
            )
    if metadata.get("gridType") != "regular_ll":
        raise AdapterError(f"unsupported MRMS grid type: {metadata.get('gridType')!r}")
    if metadata.get("typeOfLevel") != "heightAboveSea":
        raise AdapterError(f"unsupported MRMS level type: {metadata.get('typeOfLevel')!r}")
    ni = int(metadata["Ni"])
    nj = int(metadata["Nj"])
    if value_count != ni * nj:
        raise AdapterError(f"GRIB value count {value_count} does not equal Ni*Nj ({ni * nj})")

    first_lat = float(metadata["latitudeOfFirstGridPointInDegrees"])
    first_lon = float(metadata["longitudeOfFirstGridPointInDegrees"])
    last_lat = float(metadata["latitudeOfLastGridPointInDegrees"])
    last_lon = float(metadata["longitudeOfLastGridPointInDegrees"])
    i_increment = float(metadata["iDirectionIncrementInDegrees"])
    j_increment = float(metadata["jDirectionIncrementInDegrees"])
    if not all(
        (
            _float_close(first_lat, 54.995),
            _float_close(first_lon, 230.005),
            _float_close(last_lat, 20.005),
            _float_close(last_lon, 299.995),
            _float_close(i_increment, 0.01),
            _float_close(j_increment, 0.01),
        )
    ):
        raise AdapterError("MRMS first/last grid points or increments changed")
    if not _float_close(first_lat - (nj - 1) * j_increment, last_lat):
        raise AdapterError("MRMS latitude endpoints disagree with row-major orientation")
    if not _float_close(first_lon + (ni - 1) * i_increment, last_lon):
        raise AdapterError("MRMS longitude endpoints disagree with row-major orientation")
    missing = float(metadata["missingValue"])
    if not math.isfinite(missing):
        raise AdapterError("MRMS GRIB missing value is not finite")
    return GridSpec(ni, nj, first_lat, first_lon, i_increment, j_increment, missing)


def _read_grib_metadata(eccodes: Any, handle: Any) -> dict[str, Any]:
    integer_keys = (
        "Ni",
        "Nj",
        "discipline",
        "parameterCategory",
        "parameterNumber",
        "typeOfFirstFixedSurface",
        "scaledValueOfFirstFixedSurface",
        "level",
        "scanningMode",
        "iScansNegatively",
        "jScansPositively",
        "jPointsAreConsecutive",
        "alternativeRowScanning",
        "dataDate",
    )
    float_keys = (
        "latitudeOfFirstGridPointInDegrees",
        "longitudeOfFirstGridPointInDegrees",
        "latitudeOfLastGridPointInDegrees",
        "longitudeOfLastGridPointInDegrees",
        "iDirectionIncrementInDegrees",
        "jDirectionIncrementInDegrees",
        "missingValue",
    )
    metadata: dict[str, Any] = {key: int(eccodes.codes_get(handle, key)) for key in integer_keys}
    metadata.update({key: float(eccodes.codes_get(handle, key)) for key in float_keys})
    metadata["gridType"] = str(eccodes.codes_get(handle, "gridType"))
    metadata["typeOfLevel"] = str(eccodes.codes_get(handle, "typeOfLevel"))
    return metadata


def decode_grib_payload(compressed: bytes, key: str) -> GridData:
    try:
        import eccodes
    except ImportError as exc:
        raise RuntimeError("EcCodes is required to decode MRMS GRIB2 objects") from exc
    try:
        uncompressed = capture.decompress_grib(compressed)
    except Exception as exc:
        raise AdapterError(f"could not decompress accepted MRMS object {key}: {exc}") from exc
    handle = eccodes.codes_new_from_message(uncompressed)
    if handle is None:
        raise AdapterError(f"EcCodes returned no GRIB message for {key}")
    try:
        metadata = _read_grib_metadata(eccodes, handle)
        filename_time = capture.source_time_from_key(key)
        if metadata["dataDate"] != int(filename_time.strftime("%Y%m%d")):
            raise AdapterError(f"GRIB dataDate disagrees with MRMS filename for {key}")
        # The second-level product clock is taken from the exact object key.
        # EcCodes' packed dataTime accessor logs a truncation warning when the
        # separate GRIB second field is nonzero, so the adapter does not use it
        # as an availability clock or override the filename timestamp.
        values = np.asarray(eccodes.codes_get_values(handle), dtype=np.float64)
        spec = validate_grid_metadata(metadata, int(values.size))
        return GridData(spec=spec, values=values.reshape(spec.nj, spec.ni), metadata=metadata)
    finally:
        eccodes.codes_release(handle)


def decode_grib(path: Path, key: str) -> GridData:
    """Decode one local source file; production code uses the hash-bound bytes helper."""
    return decode_grib_payload(path.read_bytes(), key)


def _normalize_delta_lon(delta: np.ndarray) -> np.ndarray:
    return (delta + 180.0) % 360.0 - 180.0


def wgs84_distance_and_bearing(
    station_lat: float,
    station_lon: float,
    grid_lats: np.ndarray,
    grid_lons: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Vectorized WGS84 inverse solution: distance in km and initial bearing in degrees."""
    phi1 = math.radians(station_lat)
    phi2 = np.radians(np.asarray(grid_lats, dtype=np.float64))
    longitude_delta = np.radians(
        _normalize_delta_lon(np.asarray(grid_lons, dtype=np.float64) - station_lon)
    )
    u1 = math.atan((1.0 - WGS84_F) * math.tan(phi1))
    u2 = np.arctan((1.0 - WGS84_F) * np.tan(phi2))
    sin_u1, cos_u1 = math.sin(u1), math.cos(u1)
    sin_u2, cos_u2 = np.sin(u2), np.cos(u2)
    lam = longitude_delta.copy()
    degenerate = np.zeros(lam.shape, dtype=bool)
    converged = np.zeros(lam.shape, dtype=bool)

    for _ in range(100):
        sin_lam = np.sin(lam)
        cos_lam = np.cos(lam)
        sin_sigma = np.sqrt(
            (cos_u2 * sin_lam) ** 2
            + (cos_u1 * sin_u2 - sin_u1 * cos_u2 * cos_lam) ** 2
        )
        cos_sigma = sin_u1 * sin_u2 + cos_u1 * cos_u2 * cos_lam
        sigma = np.arctan2(sin_sigma, cos_sigma)
        degenerate = sin_sigma < 1e-15
        sin_alpha = np.divide(
            cos_u1 * cos_u2 * sin_lam,
            sin_sigma,
            out=np.zeros_like(sin_sigma),
            where=~degenerate,
        )
        cos_sq_alpha = np.maximum(0.0, 1.0 - sin_alpha**2)
        cos_2_sigma_m = np.where(
            cos_sq_alpha > 1e-15,
            cos_sigma - 2.0 * sin_u1 * sin_u2 / np.maximum(cos_sq_alpha, 1e-15),
            0.0,
        )
        c = WGS84_F / 16.0 * cos_sq_alpha * (
            4.0 + WGS84_F * (4.0 - 3.0 * cos_sq_alpha)
        )
        next_lam = longitude_delta + (1.0 - c) * WGS84_F * sin_alpha * (
            sigma
            + c
            * sin_sigma
            * (
                cos_2_sigma_m
                + c * cos_sigma * (-1.0 + 2.0 * cos_2_sigma_m**2)
            )
        )
        delta = np.abs(next_lam - lam)
        converged = (delta < 1e-12) | degenerate
        lam = np.where(converged, lam, next_lam)
        if bool(np.all(converged)):
            break
    if not bool(np.all(converged)):
        raise AdapterError("WGS84 inverse calculation did not converge for local grid cells")

    sin_lam = np.sin(lam)
    cos_lam = np.cos(lam)
    sin_sigma = np.sqrt(
        (cos_u2 * sin_lam) ** 2
        + (cos_u1 * sin_u2 - sin_u1 * cos_u2 * cos_lam) ** 2
    )
    cos_sigma = sin_u1 * sin_u2 + cos_u1 * cos_u2 * cos_lam
    sigma = np.arctan2(sin_sigma, cos_sigma)
    sin_alpha = np.divide(
        cos_u1 * cos_u2 * sin_lam,
        sin_sigma,
        out=np.zeros_like(sin_sigma),
        where=sin_sigma >= 1e-15,
    )
    cos_sq_alpha = np.maximum(0.0, 1.0 - sin_alpha**2)
    cos_2_sigma_m = np.where(
        cos_sq_alpha > 1e-15,
        cos_sigma - 2.0 * sin_u1 * sin_u2 / np.maximum(cos_sq_alpha, 1e-15),
        0.0,
    )
    u_sq = cos_sq_alpha * (WGS84_A_M**2 - WGS84_B_M**2) / WGS84_B_M**2
    a_coeff = 1.0 + u_sq / 16384.0 * (
        4096.0 + u_sq * (-768.0 + u_sq * (320.0 - 175.0 * u_sq))
    )
    b_coeff = u_sq / 1024.0 * (
        256.0 + u_sq * (-128.0 + u_sq * (74.0 - 47.0 * u_sq))
    )
    delta_sigma = b_coeff * sin_sigma * (
        cos_2_sigma_m
        + b_coeff
        / 4.0
        * (
            cos_sigma * (-1.0 + 2.0 * cos_2_sigma_m**2)
            - b_coeff
            / 6.0
            * cos_2_sigma_m
            * (-3.0 + 4.0 * sin_sigma**2)
            * (-3.0 + 4.0 * cos_2_sigma_m**2)
        )
    )
    distance_km = WGS84_B_M * a_coeff * (sigma - delta_sigma) / 1000.0
    bearing = np.degrees(
        np.arctan2(
            cos_u2 * np.sin(lam),
            cos_u1 * sin_u2 - sin_u1 * cos_u2 * np.cos(lam),
        )
    )
    bearing = (bearing + 360.0) % 360.0
    bearing = np.where(sin_sigma < 1e-15, 0.0, bearing)
    return distance_km, bearing


def _station_grid_window(spec: GridSpec, station: Any) -> tuple[slice, slice]:
    """Find a conservative local grid window containing every cell within 100 km."""
    lat_radius_deg = 100.0 / 110.0 + spec.j_increment
    lon_radius_deg = 100.0 / (100.0 * max(math.cos(math.radians(station.lat)), 0.1))
    lon_radius_deg += spec.i_increment
    lon_delta = ((station.lon - spec.first_lon + 180.0) % 360.0) - 180.0
    center_row = (spec.first_lat - station.lat) / spec.j_increment
    center_col = lon_delta / spec.i_increment
    row_start = max(0, math.floor((spec.first_lat - (station.lat + lat_radius_deg)) / spec.j_increment) - 1)
    row_stop = min(spec.nj, math.ceil((spec.first_lat - (station.lat - lat_radius_deg)) / spec.j_increment) + 2)
    col_start = max(0, math.floor(center_col - lon_radius_deg / spec.i_increment) - 1)
    col_stop = min(spec.ni, math.ceil(center_col + lon_radius_deg / spec.i_increment) + 2)
    if row_start >= row_stop or col_start >= col_stop:
        raise AdapterError(f"station {station.station} lies outside the supported MRMS grid")
    if center_row < -1 or center_row > spec.nj or center_col < -1 or center_col > spec.ni:
        raise AdapterError(f"station {station.station} lies outside the supported MRMS grid")
    return slice(row_start, row_stop), slice(col_start, col_stop)


def _geographic_masks(grid: GridData, station: Any) -> dict[str, Any]:
    row_slice, col_slice = _station_grid_window(grid.spec, station)
    row_ids = np.arange(row_slice.start, row_slice.stop, dtype=np.float64)
    col_ids = np.arange(col_slice.start, col_slice.stop, dtype=np.float64)
    lats = grid.spec.first_lat - row_ids[:, None] * grid.spec.j_increment
    lons = grid.spec.first_lon + col_ids[None, :] * grid.spec.i_increment
    lats = np.broadcast_to(lats, (row_ids.size, col_ids.size))
    lons = np.broadcast_to(lons, (row_ids.size, col_ids.size))
    distance_km, bearing_deg = wgs84_distance_and_bearing(station.lat, station.lon, lats, lons)
    nearest_flat = int(np.argmin(distance_km))
    local_row, local_col = np.unravel_index(nearest_flat, distance_km.shape)
    nearest_grid_row = row_slice.start + local_row
    nearest_grid_col = col_slice.start + local_col
    nearest_grid_index = nearest_grid_row * grid.spec.ni + nearest_grid_col
    return {
        "row_slice": row_slice,
        "col_slice": col_slice,
        "distance_km": distance_km,
        "bearing_deg": bearing_deg,
        "nearest_grid_index": nearest_grid_index,
        "nearest_grid_lat": float(lats[local_row, local_col]),
        "nearest_grid_lon": float(lons[local_row, local_col]),
    }


def _check_recorded_nearest_points(scan: ScanRecord, grid: GridData, stations: dict[str, Any]) -> None:
    points = scan.record.get("station_nearest_points")
    if not isinstance(points, list):
        raise AdapterError(f"accepted scan has no recorded EcCodes nearest-point audit: {scan.key}")
    by_station = {row.get("station"): row for row in points if isinstance(row, dict)}
    for code, station in stations.items():
        point = by_station.get(code)
        if point is None:
            raise AdapterError(f"accepted scan nearest-point audit lacks {code}: {scan.key}")
        geometry = _geographic_masks(grid, station)
        if int(point.get("grid_index", -1)) != geometry["nearest_grid_index"]:
            raise AdapterError(
                f"EcCodes nearest index differs from verified row-major mapping for {code}: {scan.key}"
            )
        if not _float_close(point.get("nearest_grid_lat"), geometry["nearest_grid_lat"]):
            raise AdapterError(f"EcCodes nearest latitude differs for {code}: {scan.key}")
        if not _float_close(point.get("nearest_grid_lon"), geometry["nearest_grid_lon"]):
            raise AdapterError(f"EcCodes nearest longitude differs for {code}: {scan.key}")


def _angle_difference(left: np.ndarray | float, right: float) -> np.ndarray:
    return np.abs((np.asarray(left) - right + 180.0) % 360.0 - 180.0)


def _region_summary(values: np.ndarray, region: np.ndarray, missing_value: float) -> tuple[float | None, float | None]:
    total = int(np.count_nonzero(region))
    if total == 0:
        return None, None
    valid = (
        region
        & np.isfinite(values)
        & (values != -99.0)
        & (values != -999.0)
        & (values != missing_value)
    )
    valid_count = int(np.count_nonzero(valid))
    coverage = valid_count / total
    if valid_count == 0:
        return None, round(coverage, 8)
    echo_fraction = float(np.count_nonzero(valid & (values >= ECHO_THRESHOLD_DBZ)) / valid_count)
    return round(echo_fraction, 8), round(coverage, 8)


def summarize_scan_for_station(
    grid: GridData, station: Any, wind_from_deg: float | None
) -> dict[str, float | None]:
    geometry = _geographic_masks(grid, station)
    rows = geometry["row_slice"]
    cols = geometry["col_slice"]
    values = grid.values[rows, cols]
    distance = geometry["distance_km"]
    near = distance <= 10.0
    near_fraction, near_coverage = _region_summary(values, near, grid.spec.missing_value)
    result: dict[str, float | None] = {
        "mrms_echo_fraction_near": near_fraction,
        "mrms_echo_valid_fraction_near": near_coverage,
        "mrms_echo_fraction_upwind_10_50km": None,
        "mrms_echo_valid_fraction_upwind_10_50km": None,
        "mrms_echo_fraction_upwind_50_100km": None,
        "mrms_echo_valid_fraction_upwind_50_100km": None,
    }
    if wind_from_deg is None:
        return result
    sector = _angle_difference(geometry["bearing_deg"], wind_from_deg) <= WIND_SECTOR_HALF_ANGLE_DEG
    middle = (distance > 10.0) & (distance <= 50.0) & sector
    far = (distance > 50.0) & (distance <= 100.0) & sector
    middle_fraction, middle_coverage = _region_summary(values, middle, grid.spec.missing_value)
    far_fraction, far_coverage = _region_summary(values, far, grid.spec.missing_value)
    result.update(
        {
            "mrms_echo_fraction_upwind_10_50km": middle_fraction,
            "mrms_echo_valid_fraction_upwind_10_50km": middle_coverage,
            "mrms_echo_fraction_upwind_50_100km": far_fraction,
            "mrms_echo_valid_fraction_upwind_50_100km": far_coverage,
        }
    )
    return result


def _latest_valid(values: list[tuple[datetime, float]], decision_dt: datetime) -> tuple[datetime, float] | None:
    eligible = [(valid_dt, value) for valid_dt, value in values if valid_dt <= decision_dt]
    return max(eligible, key=lambda item: item[0]) if eligible else None


def causal_wind_context_from_forecast_index(
    forecast_index: dict[str, Any], decision_dt: datetime, max_stale_hours: float
) -> dict[str, Any]:
    """Apply the existing C1 causal HRRR-supplemental cycle/valid-time gates."""
    try:
        import build_intraday_probability_panel_causal_v1 as panel
    except ImportError as exc:
        raise RuntimeError("the existing causal panel builder is required for wind selection") from exc
    cycles = panel.select_available_cycles_indexed(
        forecast_index, "hrrr_supp", decision_dt, max_stale_hours
    )
    if not cycles:
        return {"wind": None, "wind_missing_reason": "no_causally_available_hrrr_supp_cycle"}
    cycle = cycles[-1][0]
    entry = forecast_index["hrrr_supp"][cycle]
    u = _latest_valid(
        panel.model_forecast_values(forecast_index, "hrrr_supp", cycle, "u_wind_10m", ""),
        decision_dt,
    )
    v = _latest_valid(
        panel.model_forecast_values(forecast_index, "hrrr_supp", cycle, "v_wind_10m", ""),
        decision_dt,
    )
    if u is None or v is None:
        return {"wind": None, "wind_missing_reason": "causal_wind_component_missing"}
    if u[0] != v[0]:
        return {"wind": None, "wind_missing_reason": "causal_wind_valid_time_mismatch"}
    cycle_dt = entry["cycle_dt"]
    available_dt = entry["available_at_utc"]
    if (
        cycle_dt > decision_dt
        or available_dt > decision_dt
        or available_dt < cycle_dt
        or u[0] > decision_dt
        or u[0] < cycle_dt
        or (decision_dt - cycle_dt).total_seconds() > max_stale_hours * 3600.0
    ):
        return {"wind": None, "wind_missing_reason": "causal_wind_not_available_by_decision"}
    return {
        "wind": {
            "source_model": "hrrr_supp",
            "u_ms": float(u[1]),
            "v_ms": float(v[1]),
            "cycle_utc": iso_utc(cycle_dt),
            "available_at_utc": iso_utc(available_dt),
            "valid_time_utc": iso_utc(u[0]),
            "max_staleness_hours": float(max_stale_hours),
        },
        "wind_missing_reason": None,
    }


def wind_from_decision_row(row: dict[str, Any], decision_dt: datetime) -> tuple[float | None, dict[str, Any]]:
    wind = row.get("wind")
    if not isinstance(wind, dict):
        return None, {
            "status": "missing",
            "reason": row.get("wind_missing_reason") or "causal_wind_context_missing",
        }
    required = ("source_model", "u_ms", "v_ms", "cycle_utc", "available_at_utc", "valid_time_utc", "max_staleness_hours")
    if any(key not in wind for key in required):
        return None, {"status": "missing", "reason": "causal_wind_lineage_incomplete"}
    if wind["source_model"] != "hrrr_supp":
        return None, {"status": "missing", "reason": "wind_source_not_existing_hrrr_supp"}
    try:
        u = float(wind["u_ms"])
        v = float(wind["v_ms"])
        cycle_dt = parse_utc(wind["cycle_utc"])
        available_dt = parse_utc(wind["available_at_utc"])
        valid_dt = parse_utc(wind["valid_time_utc"])
        max_stale = float(wind["max_staleness_hours"])
    except (TypeError, ValueError) as exc:
        return None, {"status": "missing", "reason": f"invalid_causal_wind_lineage:{exc}"}
    if not all(math.isfinite(value) for value in (u, v, max_stale)) or max_stale <= 0:
        return None, {"status": "missing", "reason": "nonfinite_causal_wind_input"}
    if cycle_dt > decision_dt or valid_dt > decision_dt or available_dt > decision_dt:
        return None, {"status": "missing", "reason": "causal_wind_after_decision"}
    if available_dt < cycle_dt or valid_dt < cycle_dt:
        return None, {"status": "missing", "reason": "causal_wind_time_order_invalid"}
    if (decision_dt - cycle_dt).total_seconds() > max_stale * 3600.0:
        return None, {"status": "missing", "reason": "causal_wind_cycle_stale"}
    if u == 0.0 and v == 0.0:
        return None, {
            "status": "missing",
            "reason": "calm_wind_direction_undefined",
            "source_model": "hrrr_supp",
            "cycle_utc": iso_utc(cycle_dt),
            "available_at_utc": iso_utc(available_dt),
            "valid_time_utc": iso_utc(valid_dt),
        }
    wind_from = (math.degrees(math.atan2(-u, -v)) + 360.0) % 360.0
    return wind_from, {
        "status": "available",
        "source_model": "hrrr_supp",
        "u_ms": u,
        "v_ms": v,
        "wind_from_deg": round(wind_from, 8),
        "cycle_utc": iso_utc(cycle_dt),
        "available_at_utc": iso_utc(available_dt),
        "valid_time_utc": iso_utc(valid_dt),
    }


def _complete_get_receipt(record: dict[str, Any]) -> bool:
    try:
        size = int(record["size_bytes"])
        if int(record.get("partial_bytes", -1)) != size:
            return False
        response = record["last_get_response"]
        status = int(response["status"])
        content_length = int(response["content_length"])
        response_bytes = int(record["get_response_bytes"])
        attempts = record["attempts"]
        if not attempts or attempts[-1].get("status") != "downloaded":
            return False
        if int(attempts[-1].get("bytes_received", -1)) != response_bytes:
            return False
        if status == 200:
            return content_length == size and response_bytes == size and not response.get("content_range")
        if status == 206:
            match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", str(response.get("content_range", "")))
            if not match:
                return False
            start, end, total = map(int, match.groups())
            return total == size and end == size - 1 and content_length == end - start + 1 and response_bytes == content_length
        return False
    except (KeyError, TypeError, ValueError):
        return False


def _manifest_scan_records(manifest: dict[str, Any]) -> list[ScanRecord]:
    objects = manifest.get("objects")
    if not isinstance(objects, dict):
        raise AdapterError("collector manifest has no object ledger")
    scans: list[ScanRecord] = []
    for key, record in objects.items():
        if not str(key).startswith(PRODUCT_PREFIX):
            continue
        if not isinstance(record, dict):
            raise AdapterError(f"invalid collector object record for {key}")
        match = FILENAME.fullmatch(str(key))
        if not match:
            raise AdapterError(f"unexpected MRMS object key layout: {key}")
        if match.group("folder_date") != match.group("filename_date"):
            raise AdapterError(f"MRMS object folder date disagrees with filename: {key}")
        try:
            product_time = capture.source_time_from_key(str(key))
        except Exception as exc:
            raise AdapterError(f"invalid MRMS object key {key!r}: {exc}") from exc
        if record.get("product_time"):
            if parse_utc(record["product_time"]) != product_time:
                raise AdapterError(f"collector product time disagrees with filename for {key}")
        scans.append(ScanRecord(str(key), record, product_time))
    return scans


def select_asof_scans(
    manifest: dict[str, Any], decision_dt: datetime
) -> tuple[ScanRecord | None, ScanRecord | None, str | None, str | None]:
    """Select newest current scan and optional 10–20 minute lag using only completed receipts."""
    scans = _manifest_scan_records(manifest)
    ready: list[ScanRecord] = []
    pending_current = False
    for scan in scans:
        age = decision_dt - scan.product_time
        if age < timedelta(0) or age > CURRENT_SCAN_MAX_AGE + LAG_MAX_AGE:
            continue
        if scan.record.get("status") != "accepted":
            if age <= CURRENT_SCAN_MAX_AGE:
                pending_current = True
            continue
        if not _complete_get_receipt(scan.record):
            raise AdapterError(f"accepted MRMS object has an incomplete GET receipt: {scan.key}")
        get_completed = parse_utc(scan.record["get_completed_at"])
        parse_completed = parse_utc(scan.record["parse_completed_at"])
        if get_completed > decision_dt or parse_completed > decision_dt:
            if age <= CURRENT_SCAN_MAX_AGE:
                pending_current = True
            continue
        ready.append(scan)

    current = [scan for scan in ready if timedelta(0) <= decision_dt - scan.product_time <= CURRENT_SCAN_MAX_AGE]
    if current:
        current.sort(key=lambda scan: (scan.product_time, scan.key))
        selected = current[-1]
        pending_lag = False
        for scan in scans:
            lag = selected.product_time - scan.product_time
            if not LAG_MIN_AGE <= lag <= LAG_MAX_AGE:
                continue
            if scan.record.get("status") != "accepted":
                pending_lag = True
                continue
            if not _complete_get_receipt(scan.record):
                raise AdapterError(f"accepted lag scan has an incomplete GET receipt: {scan.key}")
            if (
                parse_utc(scan.record["get_completed_at"]) > decision_dt
                or parse_utc(scan.record["parse_completed_at"]) > decision_dt
            ):
                pending_lag = True
        prior = [
            scan
            for scan in ready
            if LAG_MIN_AGE <= selected.product_time - scan.product_time <= LAG_MAX_AGE
        ]
        prior.sort(key=lambda scan: (scan.product_time, scan.key))
        previous = prior[-1] if prior else None
        prior_gap = None if previous else (
            "prior_scan_receipt_or_parse_not_complete_by_decision"
            if pending_lag
            else "no_eligible_scan_10_to_20_minutes_before"
        )
        return selected, previous, None, prior_gap
    reason = (
        "current_scan_receipt_or_parse_not_complete_by_decision"
        if pending_current
        else "no_accepted_scan_within_10_minute_age_cap"
    )
    return None, None, reason, "no_current_scan"


def _read_verified_raw_bytes(manifest_path: Path, scan: ScanRecord) -> tuple[bytes, str]:
    relative = scan.record.get("local_path")
    if not isinstance(relative, str) or not relative:
        raise AdapterError(f"accepted MRMS object has no local_path: {scan.key}")
    root = manifest_path.resolve().parent
    path = (root / relative).resolve()
    if not path.is_relative_to(root):
        raise AdapterError(f"accepted MRMS local_path escapes the collector directory: {scan.key}")
    if not path.is_file():
        raise AdapterError(f"accepted MRMS raw object is absent: {scan.key}")
    expected_size = int(scan.record.get("size_bytes", -1))
    if path.stat().st_size != expected_size:
        raise AdapterError(f"accepted MRMS raw object size changed: {scan.key}")
    payload = path.read_bytes()
    if len(payload) != expected_size:
        raise AdapterError(f"accepted MRMS raw object size changed while reading: {scan.key}")
    expected_hash = str(scan.record.get("sha256", "")).upper()
    actual_hash = sha256_bytes(payload)
    if not re.fullmatch(r"[0-9A-F]{64}", expected_hash) or actual_hash != expected_hash:
        raise AdapterError(f"accepted MRMS raw object hash changed: {scan.key}")
    return payload, actual_hash


def _check_station_config(manifest: dict[str, Any], config_hash: str) -> None:
    contract = manifest.get("contract")
    if not isinstance(contract, dict):
        raise AdapterError("collector manifest has no frozen contract")
    if contract.get("experiment_id") != "mrms_receipt_integrity_smoke_v1":
        raise AdapterError("collector manifest belongs to a different experiment")
    if contract.get("product_prefix") != PRODUCT_PREFIX:
        raise AdapterError("collector product prefix differs from the frozen MRMS product")
    if str(contract.get("station_config_sha256", "")).upper() != config_hash.upper():
        raise AdapterError("collector and adapter station-coordinate hashes differ")


def _load_decision_rows(path: Path, stations: dict[str, Any]) -> tuple[list[dict[str, Any]], bytes]:
    payload = path.read_bytes()
    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, datetime]] = set()
    forbidden_fragments = ("label", "kalshi", "price", "score", "pnl", "settlement")
    for line_number, line in enumerate(payload.decode("utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise AdapterError(f"invalid decision JSONL line {line_number}: {exc}") from exc
        if not isinstance(row, dict):
            raise AdapterError(f"decision line {line_number} must be a JSON object")
        forbidden = [key for key in row if any(fragment in key.lower() for fragment in forbidden_fragments)]
        if forbidden:
            raise AdapterError(f"non-source fields are prohibited in adapter input: {forbidden}")
        station_code = str(row.get("station", ""))
        if station_code not in stations:
            raise AdapterError(f"decision line {line_number} has unknown station {station_code!r}")
        decision_dt = parse_utc(row.get("decision_time_utc", ""))
        key = (station_code, decision_dt)
        if key in seen:
            raise AdapterError(f"duplicate station/decision key at line {line_number}: {key}")
        seen.add(key)
        row["station"] = station_code
        row["decision_time_utc"] = iso_utc(decision_dt)
        rows.append(row)
    rows.sort(key=lambda row: (row["decision_time_utc"], row["station"]))
    return rows, payload


def _empty_region_fields() -> dict[str, None]:
    return {
        "mrms_echo_fraction_near": None,
        "mrms_echo_valid_fraction_near": None,
        "mrms_echo_fraction_upwind_10_50km": None,
        "mrms_echo_valid_fraction_upwind_10_50km": None,
        "mrms_echo_fraction_upwind_50_100km": None,
        "mrms_echo_valid_fraction_upwind_50_100km": None,
        "mrms_upwind_echo_growth_15m": None,
        "mrms_upwind_echo_growth_15m_valid_fraction": None,
    }


def _get_verified_grid(
    manifest_path: Path,
    scan: ScanRecord,
    stations: dict[str, Any],
    cache: dict[str, GridData],
    raw_hashes: dict[str, str],
) -> GridData:
    if scan.key in cache:
        return cache[scan.key]
    raw_payload, raw_hash = _read_verified_raw_bytes(manifest_path, scan)
    raw_hashes[scan.key] = raw_hash
    grid = decode_grib_payload(raw_payload, scan.key)
    _check_recorded_nearest_points(scan, grid, stations)
    cache[scan.key] = grid
    return grid


def _decision_output(
    decision: dict[str, Any],
    decision_dt: datetime,
    current: ScanRecord | None,
    prior: ScanRecord | None,
    current_gap: str | None,
    prior_gap: str | None,
    manifest_path: Path,
    stations: dict[str, Any],
    cache: dict[str, GridData],
    raw_hashes: dict[str, str],
) -> dict[str, Any]:
    wind_from_deg, wind_state = wind_from_decision_row(decision, decision_dt)
    output: dict[str, Any] = {
        "station": decision["station"],
        "decision_time_utc": iso_utc(decision_dt),
        "scan_status": "accepted" if current else "missing",
        "scan_gap_reason": current_gap,
        "scan_key": current.key if current else None,
        "scan_product_time_utc": iso_utc(current.product_time) if current else None,
        "scan_age_minutes": round((decision_dt - current.product_time).total_seconds() / 60.0, 3) if current else None,
        "scan_get_completed_at_utc": current.record.get("get_completed_at") if current else None,
        "scan_parse_completed_at_utc": current.record.get("parse_completed_at") if current else None,
        "scan_etag": current.record.get("etag") if current else None,
        "scan_raw_sha256": str(current.record.get("sha256", "")).upper() if current else None,
        "wind_status": wind_state.get("status"),
        "wind_missing_reason": wind_state.get("reason"),
        "wind_source_model": wind_state.get("source_model"),
        "wind_from_deg": wind_state.get("wind_from_deg"),
        "wind_cycle_utc": wind_state.get("cycle_utc"),
        "wind_available_at_utc": wind_state.get("available_at_utc"),
        "wind_valid_time_utc": wind_state.get("valid_time_utc"),
        "prior_scan_key": prior.key if prior else None,
        "prior_scan_product_time_utc": iso_utc(prior.product_time) if prior else None,
        "prior_scan_raw_sha256": str(prior.record.get("sha256", "")).upper() if prior else None,
        "growth_missing_reason": None,
    }
    output.update(_empty_region_fields())
    if current is None:
        output["growth_missing_reason"] = "no_current_scan"
        return output

    current_grid = _get_verified_grid(manifest_path, current, stations, cache, raw_hashes)
    current_summary = summarize_scan_for_station(current_grid, stations[decision["station"]], wind_from_deg)
    output.update(current_summary)
    if wind_from_deg is None:
        output["growth_missing_reason"] = "causal_wind_unavailable"
        return output
    if prior is None:
        output["growth_missing_reason"] = prior_gap or "no_eligible_scan_10_to_20_minutes_before"
        return output

    prior_grid = _get_verified_grid(manifest_path, prior, stations, cache, raw_hashes)
    prior_summary = summarize_scan_for_station(prior_grid, stations[decision["station"]], wind_from_deg)
    current_near = current_summary["mrms_echo_fraction_near"]
    current_far = current_summary["mrms_echo_fraction_upwind_50_100km"]
    prior_near = prior_summary["mrms_echo_fraction_near"]
    prior_far = prior_summary["mrms_echo_fraction_upwind_50_100km"]
    if any(value is None for value in (current_near, current_far, prior_near, prior_far)):
        output["growth_missing_reason"] = "current_or_prior_echo_fraction_unavailable"
        return output
    current_gradient = float(current_far) - float(current_near)
    prior_gradient = float(prior_far) - float(prior_near)
    output["mrms_upwind_echo_growth_15m"] = round(current_gradient - prior_gradient, 8)
    coverage = [
        current_summary["mrms_echo_valid_fraction_near"],
        current_summary["mrms_echo_valid_fraction_upwind_50_100km"],
        prior_summary["mrms_echo_valid_fraction_near"],
        prior_summary["mrms_echo_valid_fraction_upwind_50_100km"],
    ]
    output["mrms_upwind_echo_growth_15m_valid_fraction"] = (
        round(min(float(value) for value in coverage), 8)
        if all(value is not None for value in coverage)
        else None
    )
    output["growth_missing_reason"] = None
    return output


def build_feature_rows(
    manifest_path: Path,
    decisions: list[dict[str, Any]],
    stations: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    cache: dict[str, GridData] = {}
    raw_hashes: dict[str, str] = {}
    output_rows: list[dict[str, Any]] = []
    decision_times = sorted({parse_utc(row["decision_time_utc"]) for row in decisions})
    by_time: dict[datetime, list[dict[str, Any]]] = {}
    for row in decisions:
        by_time.setdefault(parse_utc(row["decision_time_utc"]), []).append(row)
    for decision_dt in decision_times:
        group = sorted(by_time[decision_dt], key=lambda row: row["station"])
        selections = {
            row["station"]: select_asof_scans(manifest, decision_dt)
            for row in group
        }
        needed: dict[str, ScanRecord] = {}
        for current, prior, _, _ in selections.values():
            for scan in (current, prior):
                if scan is not None:
                    needed[scan.key] = scan
        cache.clear()
        for scan in needed.values():
            _get_verified_grid(manifest_path, scan, stations, cache, raw_hashes)
        for row in group:
            current, prior, current_gap, prior_gap = selections[row["station"]]
            output_rows.append(
                _decision_output(
                    row,
                    decision_dt,
                    current,
                    prior,
                    current_gap,
                    prior_gap,
                    manifest_path,
                    stations,
                    cache,
                    raw_hashes,
                )
            )
    output_rows.sort(key=lambda row: (row["decision_time_utc"], row["station"]))
    return output_rows, raw_hashes


def _atomic_write(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("wb") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def run_adapter(
    manifest_path: Path,
    decisions_path: Path,
    station_config_path: Path,
    output_path: Path,
) -> dict[str, Any]:
    stations, station_config_hash = capture.load_stations(station_config_path)
    manifest_bytes = manifest_path.read_bytes()
    manifest = json.loads(manifest_bytes.decode("utf-8"))
    _check_station_config(manifest, station_config_hash)
    decisions, decisions_bytes = _load_decision_rows(decisions_path, stations)
    rows, raw_hashes = build_feature_rows(manifest_path, decisions, stations)
    output_bytes = b"".join(
        (
            json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
            + "\n"
        ).encode("ascii")
        for row in rows
    )
    _atomic_write(output_path, output_bytes)
    sidecar = Path(str(output_path) + ".manifest.json")
    adapter_hash = sha256_file(Path(__file__))
    output_manifest = {
        "experiment_id": EXPERIMENT_ID,
        "schema_version": 1,
        "feature_contract": {
            "product_prefix": PRODUCT_PREFIX,
            "current_scan_max_age_minutes": 10,
            "echo_threshold_dbz": ECHO_THRESHOLD_DBZ,
            "upwind_sector_half_angle_deg": WIND_SECTOR_HALF_ANGLE_DEG,
            "regions_km": {"near": "[0,10]", "upwind_10_50": "(10,50]", "upwind_50_100": "(50,100]"},
            "lag_minutes": [10, 20],
            "growth_wind_direction": "same as-of decision wind direction for current and lag scans",
        },
        "station_config_sha256": station_config_hash,
        "collector_manifest_sha256": sha256_bytes(manifest_bytes),
        "decision_input_sha256": sha256_bytes(decisions_bytes),
        "adapter_script_sha256": adapter_hash,
        "output_rows_sha256": sha256_bytes(output_bytes),
        "output_row_count": len(rows),
        "raw_object_sha256_by_key": dict(sorted(raw_hashes.items())),
        "scored": False,
    }
    sidecar_bytes = (json.dumps(output_manifest, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("ascii")
    _atomic_write(sidecar, sidecar_bytes)
    return {
        "output_rows": len(rows),
        "output_sha256": output_manifest["output_rows_sha256"],
        "manifest_path": str(sidecar),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--collector-manifest", type=Path, required=True)
    parser.add_argument("--decisions-jsonl", type=Path, required=True)
    parser.add_argument(
        "--station-config",
        type=Path,
        default=ROOT / "configs/geographic_rich_native_transfer_v1.json",
    )
    parser.add_argument("--output", type=Path, required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = run_adapter(
        args.collector_manifest,
        args.decisions_jsonl,
        args.station_config,
        args.output,
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
