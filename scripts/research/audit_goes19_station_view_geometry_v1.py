#!/usr/bin/env python3
"""Audit station-window GOES-19 CSM view angles against product LZA bounds.

This is a source-geometry audit only. It verifies ledger identity and maps the
airport-centered diagnostic windows to the fixed geostationary grid; it does not
measure cloud-classification accuracy or score a weather model.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from netCDF4 import Dataset

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from audit_goes19_acm_station_coverage_v1 import (  # noqa: E402
    accepted_records,
    projection_for,
    sha256_file,
    station_pixels,
)


class ViewGeometryAuditError(RuntimeError):
    """Raised when the source identity or geometric calculation is invalid."""


def local_view_zenith_angle_degrees(
    latitude_degrees: Any, longitude_degrees: Any, projection_attrs: dict[str, Any]
) -> np.ndarray:
    """Compute geodetic view zenith angles from the nominal fixed-grid satellite."""
    a = float(projection_attrs["semi_major_axis"])
    b = float(projection_attrs["semi_minor_axis"])
    height = float(projection_attrs["perspective_point_height"])
    longitude0 = math.radians(float(projection_attrs["longitude_of_projection_origin"]))
    if a <= 0 or b <= 0 or height <= 0 or b > a:
        raise ViewGeometryAuditError("projection_ellipsoid_or_height_invalid")

    latitude = np.radians(np.asarray(latitude_degrees, dtype=np.float64))
    longitude = np.radians(np.asarray(longitude_degrees, dtype=np.float64))
    eccentricity_squared = 1.0 - (b / a) ** 2
    prime_vertical_radius = a / np.sqrt(
        1.0 - eccentricity_squared * np.sin(latitude) ** 2
    )
    station_x = prime_vertical_radius * np.cos(latitude) * np.cos(longitude)
    station_y = prime_vertical_radius * np.cos(latitude) * np.sin(longitude)
    station_z = prime_vertical_radius * (1.0 - eccentricity_squared) * np.sin(latitude)

    satellite_radius = a + height
    satellite_x = satellite_radius * math.cos(longitude0)
    satellite_y = satellite_radius * math.sin(longitude0)
    line_x = satellite_x - station_x
    line_y = satellite_y - station_y
    line_z = -station_z
    line_norm = np.sqrt(line_x**2 + line_y**2 + line_z**2)
    up_x = np.cos(latitude) * np.cos(longitude)
    up_y = np.cos(latitude) * np.sin(longitude)
    up_z = np.sin(latitude)
    cosine = (up_x * line_x + up_y * line_y + up_z * line_z) / line_norm
    return np.degrees(np.arccos(np.clip(cosine, -1.0, 1.0)))


def atomic_json_write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, delete=False
        ) as handle:
            temporary = Path(handle.name)
            json.dump(payload, handle, indent=2, sort_keys=True, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def audit_source(
    capture_root: Path,
    station_geometry_path: Path,
    source_key: str,
    window_sizes: tuple[int, ...],
) -> dict[str, Any]:
    if not window_sizes or any(size <= 0 or size % 2 == 0 for size in window_sizes):
        raise ViewGeometryAuditError("window_sizes_must_be_positive_odd_integers")

    ledger_path = capture_root / "capture_ledger.jsonl"
    accepted, ignored_tail = accepted_records(ledger_path)
    identities = [record for record in accepted if record.get("source_key") == source_key]
    if len(identities) != 1:
        raise ViewGeometryAuditError("source_key_not_unique_in_accepted_ledger")
    identity = identities[0]

    relative_path = Path(str(identity.get("stored_relative_path", "")))
    if relative_path.is_absolute() or ".." in relative_path.parts:
        raise ViewGeometryAuditError("stored_relative_path_invalid")
    source_path = (capture_root / relative_path).resolve()
    root_resolved = capture_root.resolve()
    if root_resolved not in source_path.parents or not source_path.is_file():
        raise ViewGeometryAuditError("accepted_source_file_missing_or_outside_capture")

    size_bytes = source_path.stat().st_size
    sha256 = sha256_file(source_path)
    if size_bytes != int(identity["size_bytes"]) or sha256 != identity["sha256"]:
        raise ViewGeometryAuditError("accepted_source_identity_mismatch")

    geometry = json.loads(station_geometry_path.read_text(encoding="utf-8"))
    stations = geometry.get("stations")
    if not isinstance(stations, list) or not stations:
        raise ViewGeometryAuditError("station_geometry_missing")

    with Dataset(source_path, "r") as dataset:
        if "goes_imager_projection" not in dataset.variables:
            raise ViewGeometryAuditError("source_projection_missing")
        projection_variable = dataset.variables["goes_imager_projection"]
        projection_attrs = {
            name: getattr(projection_variable, name)
            for name in projection_variable.ncattrs()
            if name != "long_name"
        }
        source_crs, _to_projected, from_projected, height = projection_for(dataset)
        if not math.isclose(
            height, float(projection_attrs["perspective_point_height"]), rel_tol=0, abs_tol=1e-6
        ):
            raise ViewGeometryAuditError("projection_height_disagreement")

        required = (
            "x",
            "y",
            "ACM",
            "Cloud_Probabilities",
            "DQF",
            "quantitative_local_zenith_angle_bounds",
            "retrieval_local_zenith_angle_bounds",
        )
        missing = [name for name in required if name not in dataset.variables]
        if missing:
            raise ViewGeometryAuditError("required_source_variable_missing:" + ",".join(missing))

        quantitative_bounds = np.asarray(
            dataset.variables["quantitative_local_zenith_angle_bounds"][:],
            dtype=np.float64,
        )
        retrieval_bounds = np.asarray(
            dataset.variables["retrieval_local_zenith_angle_bounds"][:],
            dtype=np.float64,
        )
        if quantitative_bounds.size != 2 or retrieval_bounds.size != 2:
            raise ViewGeometryAuditError("lza_bounds_invalid")
        quantitative_max = float(np.max(quantitative_bounds))
        retrieval_max = float(np.max(retrieval_bounds))

        mapped, _shape = station_pixels(dataset, stations, window_sizes)
        x_values = np.asarray(dataset.variables["x"][:], dtype=np.float64)
        y_values = np.asarray(dataset.variables["y"][:], dtype=np.float64)
        probability_fill = int(getattr(dataset.variables["Cloud_Probabilities"], "_FillValue"))
        acm = dataset.variables["ACM"]
        probability = dataset.variables["Cloud_Probabilities"]
        dqf = dataset.variables["DQF"]
        for variable in (acm, probability, dqf):
            variable.set_auto_maskandscale(False)
        result_stations: dict[str, Any] = {}

        for station, pixel in zip(stations, mapped, strict=True):
            station_id = str(station["station"])
            station_center_angle = float(
                local_view_zenith_angle_degrees(
                    station["latitude"], station["longitude"], projection_attrs
                )
            )
            window_results: dict[str, Any] = {}
            for window_size in window_sizes:
                y0, y1, x0, x1 = pixel["window_bounds_by_size_yx"][str(window_size)]
                scan_x, scan_y = np.meshgrid(
                    x_values[x0:x1] * height, y_values[y0:y1] * height
                )
                longitude, latitude = from_projected.transform(scan_x, scan_y)
                view_angle = local_view_zenith_angle_degrees(
                    latitude, longitude, projection_attrs
                )
                if not np.isfinite(view_angle).all():
                    raise ViewGeometryAuditError("station_window_geolocation_nonfinite")

                classes = np.asarray(acm[y0:y1, x0:x1])
                probabilities = np.asarray(probability[y0:y1, x0:x1])
                quality_flags = np.asarray(dqf[y0:y1, x0:x1])
                value_valid = (
                    (quality_flags == 0)
                    & np.isin(classes, (0, 1, 2, 3))
                    & (probabilities != probability_fill)
                )
                quantitative_pixels = view_angle <= quantitative_max + 1e-6
                window_results[str(window_size)] = {
                    "expected_pixels": int(view_angle.size),
                    "view_zenith_angle_deg": {
                        "minimum": round(float(view_angle.min()), 5),
                        "median": round(float(np.median(view_angle)), 5),
                        "maximum": round(float(view_angle.max()), 5),
                    },
                    "station_coordinate_view_zenith_angle_deg": round(
                        station_center_angle, 5
                    ),
                    "pixels_at_or_below_quantitative_lza_limit": int(
                        quantitative_pixels.sum()
                    ),
                    "quantitative_lza_coverage_fraction": round(
                        float(quantitative_pixels.mean()), 6
                    ),
                    "dqf0_valid_class_nonfill_pixels": int(value_valid.sum()),
                    "joint_good_and_quantitative_pixels": int(
                        (value_valid & quantitative_pixels).sum()
                    ),
                    "dqf0_valid_but_above_quantitative_lza_pixels": int(
                        (value_valid & ~quantitative_pixels).sum()
                    ),
                }
            result_stations[station_id] = {
                "latitude": float(station["latitude"]),
                "longitude": float(station["longitude"]),
                "window_diagnostics": window_results,
            }

    return {
        "schema_version": 1,
        "experiment_id": "goes19-acm-cloud-transition-feasibility-v1",
        "audit_type": "station-window-view-geometry",
        "audited_at_utc": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "source_key": source_key,
        "source_file_relative_path": str(relative_path).replace("\\", "/"),
        "source_size_bytes": size_bytes,
        "source_sha256": sha256,
        "source_scan_start_utc": identity.get("scan_start_utc"),
        "source_scan_end_utc": identity.get("scan_end_utc"),
        "source_local_get_receipt_utc": identity.get("retrieved_at_utc"),
        "source_ledger_status": identity.get("status"),
        "ignored_unterminated_ledger_tail": bool(ignored_tail),
        "station_geometry_sha256": sha256_file(station_geometry_path),
        "projection": {
            "longitude_of_projection_origin_deg": float(
                projection_attrs["longitude_of_projection_origin"]
            ),
            "perspective_point_height_m": height,
            "semi_major_axis_m": float(projection_attrs["semi_major_axis"]),
            "semi_minor_axis_m": float(projection_attrs["semi_minor_axis"]),
            "grid_mapping_name": source_crs.to_cf().get("grid_mapping_name"),
        },
        "product_lza_bounds_deg": {
            "quantitative_good_quality_max": quantitative_max,
            "retrieval_good_or_degraded_max": retrieval_max,
        },
        "method": (
            "Geostationary fixed-grid pixel centers are inverse-projected to geodetic "
            "latitude/longitude; local view zenith is computed from the nominal "
            "satellite position and ellipsoid. DQF/class/nonfill validity is reported "
            "separately from the product quantitative-LZA bound."
        ),
        "interpretation_limit": (
            "Geometry/flag feasibility only. DQF=0 does not override a window outside "
            "the product quantitative local-zenith-angle bound and does not establish "
            "cloud-classification accuracy or predictive value."
        ),
        "window_sizes_pixels": list(window_sizes),
        "stations": result_stations,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--capture-root",
        type=Path,
        default=Path("data/raw/goes19_acm_cloud_transition_v1"),
    )
    parser.add_argument(
        "--station-geometry",
        type=Path,
        default=Path(
            "reports/research/goes19_acm_cloud_transition_feasibility_v1/"
            "STATION_PIXEL_SMOKE.json"
        ),
    )
    parser.add_argument("--source-key", required=True)
    parser.add_argument(
        "--window-sizes", type=int, nargs="+", default=[5, 11, 21]
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = audit_source(
            args.capture_root,
            args.station_geometry,
            args.source_key,
            tuple(args.window_sizes),
        )
        atomic_json_write(args.output, result)
    except (OSError, ValueError, KeyError, TypeError, ViewGeometryAuditError) as exc:
        parser.error(str(exc))
    print(
        json.dumps(
            {
                "output": str(args.output),
                "source_key": result["source_key"],
                "source_sha256": result["source_sha256"],
                "quantitative_lza_max_deg": result["product_lza_bounds_deg"][
                    "quantitative_good_quality_max"
                ],
                "station_count": len(result["stations"]),
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
