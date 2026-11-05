#!/usr/bin/env python3
"""Audit receipt-bound GOES ABI FSC pixels at frozen airport reference points."""

from __future__ import annotations

import hashlib
import json
import platform
from datetime import datetime, timezone
from pathlib import Path

import netCDF4
import numpy as np
import pyproj
from netCDF4 import Dataset


ROOT = Path(__file__).resolve().parents[2]
SAMPLE_ROOT = ROOT / "reports/research/goes_abi_fsc_snow_source_feasibility_v1/samples"
INPUT_RECEIPTS = [
    SAMPLE_ROOT / "20261104T18Z/receipt.json",
    SAMPLE_ROOT / "stratified_source_preflight_v1/receipt.json",
    SAMPLE_ROOT / "winter_storm_20260125_v1/receipt.json",
    SAMPLE_ROOT / "winter_poststorm_20260126_v1/receipt.json",
]
STATION_GRID = ROOT / "configs/hrrr_zarr_grid_map_v1.json"
STATION_SET = ROOT / "configs/full_history_feature_mechanisms_v1.json"
AIRPORT_RECEIPT = ROOT / "reports/research/goes_abi_fsc_snow_source_feasibility_v1/station_metadata/receipt.json"
OUT = ROOT / "reports/research/goes_abi_fsc_snow_source_feasibility_v1/PIXEL_AUDIT.json"
DQF_MEANINGS = {
    0: "good_retrieval",
    105: "water",
    110: "cloud",
    111: "rejected_snow_due_inconsist_with_snow_clim",
    112: "rejected_snow_inconsist_with_surf_temp_clim",
    113: "rejected_snow_failed_spatial_consist_test",
    114: "rejected_snow_failed_temp_uniformity_test",
    121: "night_insufficient_solar_illumination",
    122: "undetermined",
    124: "bad_pixel_SDR",
    125: "fill_value",
    128: "no_retrieval",
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def scalar(value):
    if np.ma.is_masked(value):
        return None
    return float(value)


def load_receipts() -> list[dict]:
    objects = []
    for receipt_path in INPUT_RECEIPTS:
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        for item in receipt["objects"]:
            path = ROOT / item["path"]
            if not path.is_file():
                raise FileNotFoundError(path)
            actual_hash = sha256(path)
            if actual_hash != item["sha256"]:
                raise ValueError(f"receipt SHA mismatch for {path}")
            if path.stat().st_size != item["bytes"]:
                raise ValueError(f"receipt byte mismatch for {path}")
            objects.append(
                {
                    **item,
                    "local_path": path,
                    "sample": item.get("sample", path.parent.name),
                    "request_completed_utc": item.get("request_completed_utc")
                    or item.get("get_completed_utc"),
                }
            )
    if len({obj["key"] for obj in objects}) != len(objects):
        raise ValueError("duplicate source object key across receipt sets")
    return objects


def load_airport_coordinates(stations: set[str]) -> tuple[dict, dict]:
    receipt = json.loads(AIRPORT_RECEIPT.read_text(encoding="utf-8"))
    raw_path = ROOT / receipt["raw_path"]
    if not raw_path.is_file():
        raise FileNotFoundError(raw_path)
    if raw_path.stat().st_size != receipt["bytes"] or sha256(raw_path) != receipt["sha256"]:
        raise ValueError("airport-coordinate raw response does not match its receipt")
    raw = json.loads(raw_path.read_text(encoding="utf-8"))
    by_station = {row["icaoId"]: row for row in raw}
    if set(by_station) != stations or len(by_station) != receipt["station_count"]:
        raise ValueError("airport-coordinate station set does not match the frozen station set")
    if any(row.get("type") != "ARP" or row.get("source") != "FAA" for row in by_station.values()):
        raise ValueError("airport-coordinate response contains a non-FAA ARP record")
    return by_station, receipt


def main() -> int:
    stations = json.loads(STATION_SET.read_text(encoding="utf-8"))["panel_config_sha256"]
    grid = json.loads(STATION_GRID.read_text(encoding="utf-8"))["stations"]
    airports, airport_receipt = load_airport_coordinates(set(stations))
    records = []
    by_product = []

    for obj in load_receipts():
        with Dataset(obj["local_path"]) as ds:
            fsc = ds.variables["FSC"]
            dqf = ds.variables["DQF"]
            projvar = ds.variables["goes_imager_projection"]
            if fsc.shape != dqf.shape or fsc.ndim != 2:
                raise ValueError(f"unexpected FSC/DQF shape in {obj['key']}")
            h = float(projvar.perspective_point_height)
            projection = pyproj.Proj(
                proj="geos",
                h=h,
                lon_0=float(projvar.longitude_of_projection_origin),
                sweep=projvar.sweep_angle_axis,
                a=float(projvar.semi_major_axis),
                b=float(projvar.semi_minor_axis),
            )
            x = np.asarray(ds.variables["x"][:], dtype=float) * h
            y = np.asarray(ds.variables["y"][:], dtype=float) * h
            dx_grid = float(np.median(np.diff(x)))
            dy_grid = float(np.median(np.diff(y)))

            dqf_values, dqf_counts = np.unique(dqf[:].filled(125), return_counts=True)
            quality_counts = {int(code): int(count) for code, count in zip(dqf_values, dqf_counts)}
            product = {
                "sample": obj["sample"],
                "satellite": obj["satellite"],
                "key": obj["key"],
                "sha256": obj["sha256"],
                "bytes": obj["bytes"],
                "request_completed_utc": obj["request_completed_utc"],
                "last_modified": obj.get("last_modified"),
                "scan_start_utc": ds.getncattr("time_coverage_start"),
                "scan_end_utc": ds.getncattr("time_coverage_end"),
                "created_utc": ds.getncattr("date_created"),
                "shape": list(fsc.shape),
                "grid_spacing_m": {"x": abs(dx_grid), "y": abs(dy_grid)},
                "projection_origin_longitude": float(projvar.longitude_of_projection_origin),
                "fsc_units": getattr(fsc, "units", None),
                "fsc_fill_value": int(fsc.getncattr("_FillValue")),
                "dqf_fill_value": int(dqf.getncattr("_FillValue")),
                "dqf_counts": {str(k): v for k, v in sorted(quality_counts.items())},
                "dqf_meanings": {str(k): DQF_MEANINGS.get(k, "unknown") for k in quality_counts},
                "lza_retrieval_threshold_deg": scalar(ds.variables["retrieval_local_zenith_angle"][:]),
                "lza_quantitative_threshold_deg": scalar(ds.variables["quantitative_local_zenith_angle"][:]),
                "sza_retrieval_threshold_deg": scalar(ds.variables["retrieval_solar_zenith_angle"][:]),
                "sza_quantitative_threshold_deg": scalar(ds.variables["quantitative_solar_zenith_angle"][:]),
                "pixels": [],
            }

            for station in stations:
                lat = float(airports[station]["lat"])
                lon = float(airports[station]["lon"])
                target_x, target_y = projection(lon, lat)
                ix = int(np.abs(x - target_x).argmin())
                iy = int(np.abs(y - target_y).argmin())
                offset_x = float(x[ix] - target_x)
                offset_y = float(y[iy] - target_y)
                in_domain = (
                    0 < ix < len(x) - 1
                    and 0 < iy < len(y) - 1
                    and abs(offset_x) <= abs(dx_grid) / 2 + 5
                    and abs(offset_y) <= abs(dy_grid) / 2 + 5
                )
                raw_qf = dqf[iy, ix]
                raw_fsc = fsc[iy, ix]
                qf = None if np.ma.is_masked(raw_qf) else int(raw_qf)
                fsc_value = None if np.ma.is_masked(raw_fsc) else int(raw_fsc)
                valid = bool(in_domain and qf == 0 and fsc_value is not None and 0 <= fsc_value <= 100)
                if not in_domain:
                    reason = "off_product_grid"
                elif qf == 0 and valid:
                    reason = "good_retrieval"
                else:
                    reason = DQF_MEANINGS.get(qf, "invalid_fsc_or_unknown_dqf")
                product["pixels"].append(
                    {
                        "station": station,
                        "anchor_source": "FAA airport reference point from receipt-bound AviationWeather.gov API response",
                        "anchor_lat": lat,
                        "anchor_lon": lon,
                        "hrrr_grid_lat_reference": float(grid[station]["grid_lat"]),
                        "hrrr_grid_lon_reference": float(grid[station]["grid_lon"]),
                        "pixel_x": ix,
                        "pixel_y": iy,
                        "offset_x_m": round(offset_x, 1),
                        "offset_y_m": round(offset_y, 1),
                        "inside_product_grid": in_domain,
                        "fsc_raw_percent": fsc_value,
                        "dqf": qf,
                        "dqf_meaning": DQF_MEANINGS.get(qf, "masked_or_unknown"),
                        "eligible_good_retrieval": valid,
                        "eligibility_reason": reason,
                    }
                )
            product["good_retrieval_stations"] = sum(p["eligible_good_retrieval"] for p in product["pixels"])
            product["pixels_in_domain"] = sum(p["inside_product_grid"] for p in product["pixels"])
            by_product.append(product)

    for row in by_product:
        records.append(row)

    result = {
        "schema": "goes_fsc_station_pixel_feasibility_audit_v1",
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "software": {"python": platform.python_version(), "netCDF4": netCDF4.__version__, "pyproj": pyproj.__version__},
        "source_receipts": [str(path.relative_to(ROOT)).replace("\\", "/") for path in INPUT_RECEIPTS],
        "station_mapping": "Nearest GOES fixed-grid pixel to FAA airport reference point coordinates; HRRR gridpoint coordinates are recorded only as references.",
        "airport_coordinate_receipt": {
            "path": str(AIRPORT_RECEIPT.relative_to(ROOT)).replace("\\", "/"),
            "raw_path": airport_receipt["raw_path"],
            "sha256": airport_receipt["sha256"],
            "request_completed_utc": airport_receipt["request_completed_utc"],
            "station_count": airport_receipt["station_count"],
            "coordinate_type": "FAA ARP",
        },
        "eligibility_rule": "in product grid, DQF=good_retrieval (0), FSC in [0,100] percent.",
        "products": records,
        "summary": {
            "products": len(records),
            "station_pixels": sum(len(product["pixels"]) for product in records),
            "good_retrieval_station_pixels": sum(product["good_retrieval_stations"] for product in records),
            "station_pixels_with_fsc_gt_zero": sum(
                p["eligible_good_retrieval"] and p["fsc_raw_percent"] > 0
                for product in records for p in product["pixels"]
            ),
        },
    }
    OUT.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result["summary"], sort_keys=True))
    print(OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
