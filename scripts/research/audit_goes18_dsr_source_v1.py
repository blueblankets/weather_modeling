#!/usr/bin/env python3
"""Bounded public-source smoke for the GOES-18 Enterprise DSR product.

Lists one object from a fixed historical daylight hour, records a complete
anonymous HEAD/GET receipt and content hash, then reads only airport-centered
5x5 pixel windows from the NetCDF object.  The downloaded sample is temporary
and is removed after the audit; the JSON receipt binds the source object.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import netCDF4
import numpy as np
from pyproj import CRS, Transformer


BUCKET = "noaa-goes18"
PREFIX = "ABI-L2-DSRF/2026/303/18/"
BASE_URL = f"https://{BUCKET}.s3.amazonaws.com/"
STATION_CONFIGS = {
    "KATL": "configs/intraday_probability_panel_v3_katl.json",
    "KAUS": "configs/intraday_probability_panel_v3_kaus.json",
    "KBOS": "configs/intraday_probability_panel_v4_kbos.json",
    "KDEN": "configs/intraday_probability_panel_v4_kden.json",
    "KLAX": "configs/intraday_probability_panel_v2_pilot.json",
    "KMSY": "configs/intraday_probability_panel_v4_kmsy.json",
    "KPHX": "configs/intraday_probability_panel_v4_kphx.json",
    "KSEA": "configs/intraday_probability_panel_v3_ksea.json",
}
NS = {"s3": "http://s3.amazonaws.com/doc/2006-03-01/"}


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def json_value(value: Any) -> Any:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if isinstance(value, np.ndarray):
        if value.ndim == 0:
            return json_value(value.item())
        return [json_value(v) for v in value.tolist()]
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, (list, tuple)):
        return [json_value(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def list_objects() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    url = f"{BASE_URL}?list-type=2&prefix={urllib.parse.quote(PREFIX, safe='/')}&max-keys=5"
    request = urllib.request.Request(url, headers={"User-Agent": "Nimbostrade/GOES-DSR-source-feasibility"})
    started = now_utc()
    monotonic_start = time.monotonic()
    with urllib.request.urlopen(request, timeout=45) as response:
        body = response.read()
        status = response.status
        headers = dict(response.headers.items())
    elapsed = time.monotonic() - monotonic_start
    ended = now_utc()
    root = ET.fromstring(body)
    rows = []
    for node in root.findall("s3:Contents", NS):
        rows.append({
            "key": node.findtext("s3:Key", namespaces=NS),
            "size_bytes": int(node.findtext("s3:Size", namespaces=NS)),
            "last_modified": node.findtext("s3:LastModified", namespaces=NS),
            "etag": (node.findtext("s3:ETag", namespaces=NS) or "").strip('"'),
        })
    return ({"url": url, "status": status, "request_start_utc": started,
             "request_end_utc": ended, "elapsed_seconds": elapsed,
             "response_headers": headers, "response_sha256": hashlib.sha256(body).hexdigest(),
             "key_count": int(root.findtext("s3:KeyCount", namespaces=NS) or 0)}, rows)


def get_headers(url: str, method: str) -> dict[str, Any]:
    request = urllib.request.Request(url, method=method,
                                     headers={"User-Agent": "Nimbostrade/GOES-DSR-source-feasibility"})
    started = now_utc()
    monotonic_start = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            status = response.status
            headers = dict(response.headers.items())
    except urllib.error.HTTPError as exc:
        status = exc.code
        headers = dict(exc.headers.items())
    return {"method": method, "status": status, "request_start_utc": started,
            "request_end_utc": now_utc(), "elapsed_seconds": time.monotonic() - monotonic_start,
            "response_headers": headers}


def projection_and_station_samples(dataset: netCDF4.Dataset) -> dict[str, Any]:
    projection_var = dataset.variables.get("goes_imager_projection")
    if projection_var is None:
        raise ValueError("Missing goes_imager_projection")
    projection = {name: json_value(projection_var.getncattr(name))
                  for name in projection_var.ncattrs()}
    height = float(projection["perspective_point_height"])
    lon0 = float(projection["longitude_of_projection_origin"])
    a = float(projection["semi_major_axis"])
    b = float(projection.get("semi_minor_axis", a * (1.0 - 1.0 / float(projection["inverse_flattening"]))))
    sweep = str(projection.get("sweep_angle_axis", "x"))
    crs = CRS.from_proj4(f"+proj=geos +h={height} +lon_0={lon0} +sweep={sweep} +a={a} +b={b} +units=m +no_defs")
    transformer = Transformer.from_crs("EPSG:4326", crs, always_xy=True)

    if "x" not in dataset.variables or "y" not in dataset.variables:
        raise ValueError("Missing x/y coordinate variables")
    xvar, yvar = dataset.variables["x"], dataset.variables["y"]
    x_values = np.asarray(xvar[:], dtype=float)
    y_values = np.asarray(yvar[:], dtype=float)
    x_units = str(getattr(xvar, "units", ""))
    y_units = str(getattr(yvar, "units", ""))
    # GOES fixed-grid axes are stored as scan angles in radians; some derived
    # products may instead store projected meters.
    x_factor = height if np.nanmax(np.abs(x_values)) < 2.0 else 1.0
    y_factor = height if np.nanmax(np.abs(y_values)) < 2.0 else 1.0

    dsr_candidates = [name for name in dataset.variables if name.lower() in {"dsr", "dsr_surface", "downward_shortwave_radiation_surface"}]
    if not dsr_candidates:
        dsr_candidates = [name for name in dataset.variables if "dsr" in name.lower() and "quality" not in name.lower() and "dqf" not in name.lower()]
    if not dsr_candidates:
        raise ValueError("Could not identify DSR science variable")
    dsr_name = dsr_candidates[0]
    dsr = dataset.variables[dsr_name]
    dims = tuple(dsr.dimensions)
    if "x" not in dims or "y" not in dims:
        raise ValueError(f"Unexpected DSR dimensions: {dims}")
    x_axis = dims.index("x")
    y_axis = dims.index("y")
    if len(dims) != 2:
        raise ValueError(f"Expected two-dimensional DSR, got {dims}")

    quality_candidates = [name for name in dataset.variables
                          if ("dqf" in name.lower() or "quality" in name.lower())
                          and tuple(dataset.variables[name].dimensions) == dims]
    quality_name = quality_candidates[0] if quality_candidates else None
    quality_attrs = {}
    if quality_name:
        qvar = dataset.variables[quality_name]
        quality_attrs = {name: json_value(qvar.getncattr(name)) for name in qvar.ncattrs()}

    field_metadata = {
        "dsr_variable": dsr_name,
        "dsr_dimensions": list(dims),
        "dsr_dtype": str(dsr.dtype),
        "dsr_attributes": {name: json_value(dsr.getncattr(name)) for name in dsr.ncattrs()},
        "quality_variable": quality_name,
        "quality_attributes": quality_attrs,
        "coordinate_x_units": x_units,
        "coordinate_y_units": y_units,
        "x_size": int(x_values.size),
        "y_size": int(y_values.size),
        "x_first_last": [float(x_values[0]), float(x_values[-1])],
        "y_first_last": [float(y_values[0]), float(y_values[-1])],
        "projection": projection,
    }

    samples = {}
    repository_root = Path(__file__).resolve().parents[2]
    for station, config_relative_path in STATION_CONFIGS.items():
        config_path = repository_root / config_relative_path
        station_config = json.loads(config_path.read_text(encoding="utf-8"))
        lat = float(station_config["station_latitude"])
        lon = float(station_config["station_longitude"])
        x_projected, y_projected = transformer.transform(lon, lat)
        x_target = x_projected / x_factor
        y_target = y_projected / y_factor
        col = int(np.nanargmin(np.abs(x_values - x_target)))
        row = int(np.nanargmin(np.abs(y_values - y_target)))
        y_slice = slice(max(0, row - 2), min(y_values.size, row + 3))
        x_slice = slice(max(0, col - 2), min(x_values.size, col + 3))
        selectors = [slice(None)] * 2
        selectors[y_axis] = y_slice
        selectors[x_axis] = x_slice
        values = np.ma.asarray(dsr[tuple(selectors)])
        compressed = values.compressed().astype(float)
        center = float(np.ma.asarray(dsr[tuple(row if i == y_axis else col for i in range(2))]).filled(np.nan))
        sample = {
            "latitude": lat, "longitude": lon, "coordinate_config": config_relative_path,
            "row": row, "column": col,
            "window_shape": list(values.shape),
            "window_valid_pixels": int(compressed.size),
            "window_total_pixels": int(values.size),
            "center_dsr": center,
            "window_median_dsr": float(np.median(compressed)) if compressed.size else None,
            "window_min_dsr": float(np.min(compressed)) if compressed.size else None,
            "window_max_dsr": float(np.max(compressed)) if compressed.size else None,
            "window_std_dsr": float(np.std(compressed)) if compressed.size else None,
        }
        if quality_name:
            qvar = dataset.variables[quality_name]
            qvalues = np.ma.asarray(qvar[tuple(selectors)]).compressed()
            codes, counts = np.unique(qvalues, return_counts=True)
            sample["quality_code_counts"] = {str(json_value(code)): int(count)
                                              for code, count in zip(codes, counts)}
            qcenter = np.ma.asarray(qvar[tuple(row if i == y_axis else col for i in range(2))])
            sample["center_quality_code"] = json_value(qcenter.filled(-9999))
        samples[station] = sample
    return {"file_metadata": field_metadata, "station_pixel_samples": samples,
            "global_attributes": {name: json_value(dataset.getncattr(name))
                                  for name in dataset.ncattrs()},
            "variables": {name: {"dimensions": list(var.dimensions), "dtype": str(var.dtype),
                                 "attributes": {attr: json_value(var.getncattr(attr)) for attr in var.ncattrs()}}
                          for name, var in dataset.variables.items()}}


def audit(output: Path, temp_dir: Path | None = None) -> dict[str, Any]:
    listing, rows = list_objects()
    if not rows:
        raise RuntimeError(f"No objects in NOAA prefix {PREFIX}")
    row = rows[0]
    key = row["key"]
    url = BASE_URL + urllib.parse.quote(key, safe="/")
    head = get_headers(url, "HEAD")

    temp_context = tempfile.TemporaryDirectory(dir=str(temp_dir) if temp_dir else None)
    with temp_context as tmp:
        path = Path(tmp) / Path(key).name
        request = urllib.request.Request(url, headers={"User-Agent": "Nimbostrade/GOES-DSR-source-feasibility"})
        started = now_utc()
        monotonic_start = time.monotonic()
        digest = hashlib.sha256()
        byte_count = 0
        with urllib.request.urlopen(request, timeout=180) as response, path.open("wb") as handle:
            status = response.status
            headers = dict(response.headers.items())
            while True:
                block = response.read(1024 * 1024)
                if not block:
                    break
                handle.write(block)
                digest.update(block)
                byte_count += len(block)
        elapsed = time.monotonic() - monotonic_start
        ended = now_utc()
        with netCDF4.Dataset(path, "r") as dataset:
            parsed = projection_and_station_samples(dataset)

    result = {
        "schema_version": 1,
        "experiment_id": "goes_abi_dsr_source_feasibility_v1",
        "capture_handle": "Nimbostrade",
        "capture_note": "Archive retrieval receipt; historical S3 LastModified is not treated as a prospective first-availability proof.",
        "source": {"bucket": BUCKET, "prefix": PREFIX, "key": key, "url": url,
                   "list_receipt": listing, "listed_object": row,
                   "head_receipt": head,
                   "get_receipt": {"status": status, "request_start_utc": started,
                                   "request_end_utc": ended, "elapsed_seconds": elapsed,
                                   "response_headers": headers, "bytes": byte_count,
                                   "sha256": digest.hexdigest()}},
        "parse": parsed,
        "disclaimer": "A historical archived sample establishes object identity and parseability only. It does not prove first public availability at the historical S3 LastModified time or causal availability in a backtest.",
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--temp-dir", type=Path)
    args = parser.parse_args()
    result = audit(args.output, args.temp_dir)
    source = result["source"]
    print(json.dumps({"output": str(args.output), "key": source["key"],
                      "bytes": source["get_receipt"]["bytes"], "sha256": source["get_receipt"]["sha256"],
                      "elapsed_seconds": source["get_receipt"]["elapsed_seconds"],
                      "stations": result["parse"]["station_pixel_samples"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
