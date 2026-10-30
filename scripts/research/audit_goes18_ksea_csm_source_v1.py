#!/usr/bin/env python3
"""Capture and audit one public GOES-18 ACMC object at KSEA.

This is a bounded source-feasibility smoke, not a long-running collector or
forecast evaluation. Existing accepted samples are verified and reused.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.request import Request, urlopen

import numpy as np
from netCDF4 import Dataset
from pyproj import CRS, Geod, Transformer

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_KEY = (
    "ABI-L2-ACMC/2026/303/03/"
    "OR_ABI-L2-ACMC-M6_G18_s20263030306176_e20263030308549_c20263030309280.nc"
)
DEFAULT_CAPTURE_ROOT = ROOT / "data/raw/goes18_ksea_csm_source_feasibility_v1"
DEFAULT_STATION_CONFIG = ROOT / "configs/intraday_probability_panel_v3_ksea.json"
DEFAULT_WINDOWS = (5, 11, 21)


class AuditError(RuntimeError):
    """Raised when sample identity, parsing, or geometry is not trustworthy."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def atomic_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, delete=False, suffix=".tmp"
        ) as handle:
            temporary = Path(handle.name)
            json.dump(value, handle, indent=2, sort_keys=True, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def capture_one(capture_root: Path, source_key: str) -> tuple[Path, dict[str, Any]]:
    if Path(source_key).is_absolute() or ".." in Path(source_key).parts:
        raise AuditError("source_key_must_be_a_relative_object_key")
    if not source_key.startswith("ABI-L2-ACMC/") or "_G18_" not in source_key:
        raise AuditError("source_key_not_a_GOES18_CONUS_CSM_object")
    object_path = capture_root / "objects" / source_key
    receipt_path = capture_root / "receipt.json"
    if object_path.exists() or receipt_path.exists():
        if not object_path.is_file() or not receipt_path.is_file():
            raise AuditError("partial_existing_sample_state_requires_manual_review")
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        size = object_path.stat().st_size
        digest = sha256_file(object_path)
        if (
            receipt.get("source_key") != source_key
            or receipt.get("size_bytes") != size
            or receipt.get("sha256") != digest
        ):
            raise AuditError("existing_sample_identity_mismatch")
        return object_path, receipt

    capture_root.mkdir(parents=True, exist_ok=True)
    object_path.parent.mkdir(parents=True, exist_ok=True)
    url = "https://noaa-goes18.s3.amazonaws.com/" + source_key
    request_started = utc_now()
    request = Request(url, headers={"User-Agent": "weather-markets-source-audit/1.0"})
    with urlopen(request, timeout=60) as response:
        status = int(response.status)
        body = response.read()
        get_completed = utc_now()
        headers = {key.lower(): value for key, value in response.headers.items()}
    if status != 200:
        raise AuditError(f"unexpected_http_status:{status}")
    expected_size = int(headers["content-length"]) if "content-length" in headers else None
    if expected_size is not None and len(body) != expected_size:
        raise AuditError("http_body_size_mismatch")
    if not body:
        raise AuditError("empty_http_body")
    digest = hashlib.sha256(body).hexdigest()
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "wb", dir=object_path.parent, delete=False, suffix=".part"
        ) as handle:
            temporary = Path(handle.name)
            handle.write(body)
            handle.flush()
            os.fsync(handle.fileno())
        if temporary.stat().st_size != len(body) or sha256_file(temporary) != digest:
            raise AuditError("temporary_sample_integrity_failure")
        os.replace(temporary, object_path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()
    if object_path.stat().st_size != len(body) or sha256_file(object_path) != digest:
        raise AuditError("final_sample_integrity_failure")
    receipt = {
        "schema_version": 1,
        "source": "NOAA NODD public GOES-18 bucket",
        "source_key": source_key,
        "url": url,
        "http_status": status,
        "request_started_at_utc": request_started,
        "full_body_received_at_utc": get_completed,
        "receipt_time_definition": "local UTC time immediately after the complete HTTP response body was read",
        "s3_last_modified": headers.get("last-modified"),
        "s3_last_modified_is_first_availability": False,
        "size_bytes": len(body),
        "sha256": digest,
        "verified_after_atomic_finalization": True,
    }
    atomic_json(receipt_path, receipt)
    return object_path, receipt


def view_zenith_angle(
    latitude: np.ndarray | float, longitude: np.ndarray | float, projection: dict[str, float]
) -> np.ndarray:
    """Compute local view zenith from file projection's ellipsoid and satellite."""
    a = projection["semi_major_axis"]
    b = projection["semi_minor_axis"]
    height = projection["perspective_point_height"]
    lon0 = math.radians(projection["longitude_of_projection_origin"])
    if a <= 0 or b <= 0 or height <= 0 or b > a:
        raise AuditError("projection_geometry_invalid")
    lat = np.radians(np.asarray(latitude, dtype=np.float64))
    lon = np.radians(np.asarray(longitude, dtype=np.float64))
    e2 = 1.0 - (b / a) ** 2
    n = a / np.sqrt(1.0 - e2 * np.sin(lat) ** 2)
    gx = n * np.cos(lat) * np.cos(lon)
    gy = n * np.cos(lat) * np.sin(lon)
    gz = n * (1.0 - e2) * np.sin(lat)
    radius = a + height
    vx = radius * math.cos(lon0) - gx
    vy = radius * math.sin(lon0) - gy
    vz = -gz
    norm = np.sqrt(vx**2 + vy**2 + vz**2)
    dot = np.cos(lat) * np.cos(lon) * vx + np.cos(lat) * np.sin(lon) * vy + np.sin(lat) * vz
    return np.degrees(np.arccos(np.clip(dot / norm, -1.0, 1.0)))


def counter_json(values: np.ndarray) -> dict[str, int]:
    counts = Counter(int(value) for value in values.ravel())
    return {str(key): counts[key] for key in sorted(counts)}


def audit_sample(
    source_path: Path,
    receipt: dict[str, Any],
    station_config_path: Path,
    windows: tuple[int, ...] = DEFAULT_WINDOWS,
) -> dict[str, Any]:
    if not windows or any(size <= 0 or size % 2 == 0 for size in windows):
        raise AuditError("windows_must_be_positive_odd_widths")
    station = json.loads(station_config_path.read_text(encoding="utf-8"))
    station_id = str(station["station"])
    latitude = float(station["station_latitude"])
    longitude = float(station["station_longitude"])

    with Dataset(source_path, "r") as dataset:
        required = (
            "goes_imager_projection", "x", "y", "ACM", "Cloud_Probabilities", "DQF",
            "quantitative_local_zenith_angle_bounds", "retrieval_local_zenith_angle_bounds",
        )
        missing = [name for name in required if name not in dataset.variables]
        if missing:
            raise AuditError("required_variable_missing:" + ",".join(missing))
        if dataset.variables["goes_imager_projection"].grid_mapping_name != "geostationary":
            raise AuditError("source_grid_is_not_geostationary")
        proj_var = dataset.variables["goes_imager_projection"]
        projection = {
            "semi_major_axis": float(proj_var.semi_major_axis),
            "semi_minor_axis": float(proj_var.semi_minor_axis),
            "perspective_point_height": float(proj_var.perspective_point_height),
            "longitude_of_projection_origin": float(proj_var.longitude_of_projection_origin),
        }
        if abs(projection["longitude_of_projection_origin"] + 137.0) > 0.2:
            raise AuditError("source_projection_not_GOES18_west_longitude")
        height = projection["perspective_point_height"]
        source_crs = CRS.from_cf({
            "grid_mapping_name": "geostationary",
            "perspective_point_height": height,
            "semi_major_axis": projection["semi_major_axis"],
            "semi_minor_axis": projection["semi_minor_axis"],
            "longitude_of_projection_origin": projection["longitude_of_projection_origin"],
            "sweep_angle_axis": str(getattr(proj_var, "sweep_angle_axis", "x")),
        })
        to_grid = Transformer.from_crs("EPSG:4326", source_crs, always_xy=True)
        from_grid = Transformer.from_crs(source_crs, "EPSG:4326", always_xy=True)
        x_values = np.asarray(dataset.variables["x"][:], dtype=np.float64)
        y_values = np.asarray(dataset.variables["y"][:], dtype=np.float64)
        px, py = to_grid.transform(longitude, latitude)
        xi = int(np.abs(x_values - px / height).argmin())
        yi = int(np.abs(y_values - py / height).argmin())
        center_lon, center_lat = from_grid.transform(float(x_values[xi] * height), float(y_values[yi] * height))
        _, _, center_distance_m = Geod(ellps="WGS84").inv(longitude, latitude, center_lon, center_lat)
        lza_bounds = np.asarray(dataset.variables["quantitative_local_zenith_angle_bounds"][:], dtype=float)
        retrieval_bounds = np.asarray(dataset.variables["retrieval_local_zenith_angle_bounds"][:], dtype=float)
        if lza_bounds.size != 2 or retrieval_bounds.size != 2:
            raise AuditError("product_LZA_bounds_invalid")
        quant_max = float(np.max(lza_bounds))
        prob_var = dataset.variables["Cloud_Probabilities"]
        acm_var = dataset.variables["ACM"]
        dqf_var = dataset.variables["DQF"]
        for variable in (prob_var, acm_var, dqf_var):
            variable.set_auto_maskandscale(False)
        prob_fill = int(getattr(prob_var, "_FillValue"))
        scale = float(getattr(prob_var, "scale_factor", 1.0))
        offset = float(getattr(prob_var, "add_offset", 0.0))
        window_results: dict[str, Any] = {}
        for width in windows:
            radius = width // 2
            y0, y1 = yi - radius, yi + radius + 1
            x0, x1 = xi - radius, xi + radius + 1
            if y0 < 0 or x0 < 0 or y1 > len(y_values) or x1 > len(x_values):
                raise AuditError(f"window_out_of_grid:{width}")
            classes = np.asarray(acm_var[y0:y1, x0:x1])
            raw_probability = np.asarray(prob_var[y0:y1, x0:x1])
            dqf = np.asarray(dqf_var[y0:y1, x0:x1])
            xx, yy = np.meshgrid(x_values[x0:x1] * height, y_values[y0:y1] * height)
            pix_lon, pix_lat = from_grid.transform(xx, yy)
            angles = view_zenith_angle(pix_lat, pix_lon, projection)
            prob_valid = raw_probability != prob_fill
            decoded = raw_probability.astype(np.float64) * scale + offset
            class_valid = np.isin(classes, (0, 1, 2, 3))
            joint_good = (dqf == 0) & class_valid & prob_valid
            quant = angles <= quant_max + 1e-6
            good_and_quant = joint_good & quant
            valid_prob = decoded[joint_good]
            window_results[str(width)] = {
                "expected_pixels": int(angles.size),
                "grid_center_pixel_yx": [yi, xi],
                "station_to_grid_center_distance_m": round(float(center_distance_m), 3),
                "view_zenith_angle_deg": {
                    "min": round(float(angles.min()), 5),
                    "median": round(float(np.median(angles)), 5),
                    "max": round(float(angles.max()), 5),
                    "station_coordinate": round(float(view_zenith_angle(latitude, longitude, projection)), 5),
                },
                "quantitative_lza_limit_deg": quant_max,
                "pixels_at_or_below_quantitative_limit": int(quant.sum()),
                "dqf_zero_pixels": int((dqf == 0).sum()),
                "valid_acm_class_pixels": int(class_valid.sum()),
                "nonfill_probability_pixels": int(prob_valid.sum()),
                "joint_good_pixels": int(joint_good.sum()),
                "joint_good_and_quantitative_pixels": int(good_and_quant.sum()),
                "joint_good_and_quantitative_fraction": float(good_and_quant.mean()),
                "dqf_counts": counter_json(dqf),
                "acm_class_counts": counter_json(classes[class_valid]),
                "decoded_probability_range_joint_good": (
                    [round(float(valid_prob.min()), 7), round(float(valid_prob.max()), 7)]
                    if valid_prob.size else None
                ),
                "decoded_probabilities_all_in_0_1": bool(
                    not valid_prob.size or ((valid_prob >= -1e-7) & (valid_prob <= 1.0000001)).all()
                ),
            }
        attrs = {name: str(getattr(dataset, name)) for name in dataset.ncattrs()}
        projection_attrs = {
            name: str(getattr(proj_var, name)) for name in proj_var.ncattrs()
        }
        prob_attrs = {name: str(getattr(prob_var, name)) for name in prob_var.ncattrs()}
        return {
            "schema_version": 1,
            "audit_type": "one-object-goes18-csm-ksea-source-feasibility",
            "audited_at_utc": utc_now(),
            "source_identity": {
                **receipt,
                "file_size_on_disk": source_path.stat().st_size,
                "sha256_on_disk": sha256_file(source_path),
            },
            "station": {
                "station": station_id,
                "latitude": latitude,
                "longitude": longitude,
                "coordinate_config": str(station_config_path.relative_to(ROOT)),
                "coordinate_config_sha256": sha256_file(station_config_path),
            },
            "projection": projection,
            "product_LZA_bounds_deg": {
                "quantitative": [float(value) for value in lza_bounds],
                "retrieval": [float(value) for value in retrieval_bounds],
            },
            "window_diagnostics": window_results,
            "cloud_probability_encoding": {
                "dtype": str(prob_var.dtype),
                "fill_value": prob_fill,
                "scale_factor": scale,
                "add_offset": offset,
                "attributes": prob_attrs,
            },
            "source_global_attributes": attrs,
            "projection_variable_attributes": projection_attrs,
            "interpretation_limit": (
                "One GOES-18 nighttime CONUS scan only. This is a parse, flag, and geometry feasibility check; "
                "it does not establish first-public availability, operational receipt coverage, cloud-classification "
                "accuracy, incremental forecast value, settlement accuracy, or trading value."
            ),
        }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-key", default=DEFAULT_KEY)
    parser.add_argument("--capture-root", type=Path, default=DEFAULT_CAPTURE_ROOT)
    parser.add_argument("--station-config", type=Path, default=DEFAULT_STATION_CONFIG)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    object_path, receipt = capture_one(args.capture_root, args.source_key)
    result = audit_sample(object_path, receipt, args.station_config)
    atomic_json(args.output, result)
    print(json.dumps({
        "sample_sha256": result["source_identity"]["sha256"],
        "sample_size_bytes": result["source_identity"]["size_bytes"],
        "local_get_complete_utc": result["source_identity"]["full_body_received_at_utc"],
        "station": result["station"]["station"],
        "windows": {
            width: {
                "lza_min": details["view_zenith_angle_deg"]["min"],
                "lza_max": details["view_zenith_angle_deg"]["max"],
                "joint_good_and_quantitative_fraction": details["joint_good_and_quantitative_fraction"],
            }
            for width, details in result["window_diagnostics"].items()
        },
        "output": str(args.output),
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
