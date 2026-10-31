#!/usr/bin/env python3
"""Reproduce the frozen HRRR HPBL sample decodes without reading outcomes."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


ROOT = Path(__file__).resolve().parents[2]
REPORT_DIR = ROOT / "reports/research/hrrr_pblh_mixing_feasibility_v1"
RAW_ROOT = ROOT / "data/external/hrrr_pblh_mixing_feasibility_v1/raw"
MANIFEST_PATH = REPORT_DIR / "SAMPLE_MANIFEST.json"
GRID_MAP_PATH = ROOT / "configs/hrrr_zarr_grid_map_v1.json"
OUTPUT_PATH = REPORT_DIR / "DECODE_REPRODUCTION.json"
ARCHIVE_URL_RE = re.compile(
    r"/hrrr\.(?P<date>\d{8})/conus/hrrr\.t(?P<hour>\d{2})z\.wrfsfcf(?P<lead>\d{2})\.grib2$"
)
TARGET_STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
COORD_TOLERANCE_DEG = 1e-5
VALUE_TOLERANCE_M = 1e-5
EXPECTED_STATIC_METADATA = {
    "shortName": "blh",
    "name": "Boundary layer height",
    "units": "m",
    "typeOfLevel": "surface",
    "level": 0,
    "stepType": "instant",
    "gridType": "lambert",
    "Ni": 1799,
    "Nj": 1059,
    "numberOfPoints": 1_905_141,
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def resolve_raw_sample_path(sample: dict[str, Any]) -> Path:
    source_path = (ROOT / Path(str(sample["range_path"]))).resolve()
    if not source_path.is_relative_to(RAW_ROOT.resolve()):
        raise ValueError("manifest sample path escapes the HRRR PBLH raw-data directory")
    return source_path


def derive_cycle_and_lead(sample: dict[str, Any]) -> tuple[datetime, int]:
    """Derive expected UTC cycle/lead from the official object URL and cross-check its manifest."""
    match = ARCHIVE_URL_RE.search(urlparse(str(sample["grib_object_url"])).path)
    if match is None:
        raise ValueError(f"unrecognized HRRR archive URL: {sample.get('grib_object_url')}")

    date = match.group("date")
    hour = int(match.group("hour"))
    lead = int(match.group("lead"))
    cycle = datetime.strptime(f"{date}{hour:02d}", "%Y%m%d%H").replace(
        tzinfo=timezone.utc
    )
    if sample.get("model_cycle") != f"{hour:02d}Z":
        raise ValueError("manifest model_cycle disagrees with the archive URL")
    if int(sample.get("forecast_hour", -1)) != lead:
        raise ValueError("manifest forecast_hour disagrees with the archive URL")

    recorded = sample.get("grib_metadata", {})
    if int(recorded.get("dataDate", -1)) != int(date):
        raise ValueError("manifest dataDate disagrees with the archive URL")
    if int(recorded.get("dataTime", -1)) != hour * 100:
        raise ValueError("manifest dataTime disagrees with the archive URL")
    if int(recorded.get("forecastTime", -1)) != lead:
        raise ValueError("manifest forecastTime disagrees with the archive URL")
    return cycle, lead


def validate_grib_metadata(sample: dict[str, Any], actual: dict[str, Any]) -> None:
    cycle, lead = derive_cycle_and_lead(sample)
    valid_time = cycle + timedelta(hours=lead)
    expected = {
        **EXPECTED_STATIC_METADATA,
        "dataDate": int(cycle.strftime("%Y%m%d")),
        "dataTime": cycle.hour * 100,
        "forecastTime": lead,
        "endStep": lead,
        "validityDate": int(valid_time.strftime("%Y%m%d")),
        "validityTime": valid_time.hour * 100,
    }
    recorded = sample.get("grib_metadata", {})
    for key, value in expected.items():
        if actual.get(key) != value:
            raise ValueError(f"GRIB {key} mismatch: expected {value!r}, got {actual.get(key)!r}")
        if key in recorded and recorded[key] != value:
            raise ValueError(f"manifest {key} mismatch: expected {value!r}, got {recorded[key]!r}")


def normalize_longitude(longitude: float) -> float:
    return longitude - 360.0 if longitude > 180.0 else longitude


def validate_station_point(
    station: str,
    actual: dict[str, float],
    sample_point: dict[str, Any],
    grid_point: dict[str, Any],
) -> None:
    if sample_point.get("matches_existing_hrrr_grid_map") is not True:
        raise ValueError(f"manifest grid-map match is false for {station}")
    for axis in ("lat", "lon"):
        expected = float(grid_point[f"grid_{axis}"])
        actual_value = float(actual[f"grid_{axis}"])
        recorded_value = float(sample_point[f"grid_{axis}"])
        if abs(actual_value - expected) > COORD_TOLERANCE_DEG:
            raise ValueError(f"decoded {axis} differs from frozen grid map for {station}")
        if abs(recorded_value - expected) > COORD_TOLERANCE_DEG:
            raise ValueError(f"manifest {axis} differs from frozen grid map for {station}")
    actual_value = float(actual["value_m"])
    expected_value = float(sample_point["value_m"])
    if not math.isfinite(actual_value) or abs(actual_value - expected_value) > VALUE_TOLERANCE_M:
        raise ValueError(f"decoded HPBL value differs from manifest for {station}")


def _decode_one(
    eccodes: Any,
    payload: bytes,
    sample: dict[str, Any],
    grid_map: dict[str, Any],
) -> dict[str, Any]:
    handle = eccodes.codes_new_from_message(payload)
    if handle is None:
        raise ValueError("ecCodes did not create a GRIB handle")
    try:
        metadata = {
            key: eccodes.codes_get(handle, key)
            for key in (
                "shortName",
                "name",
                "units",
                "typeOfLevel",
                "level",
                "stepType",
                "gridType",
                "Ni",
                "Nj",
                "numberOfPoints",
                "dataDate",
                "dataTime",
                "forecastTime",
                "endStep",
                "validityDate",
                "validityTime",
            )
        }
        validate_grib_metadata(sample, metadata)

        all_values = eccodes.codes_get_values(handle)
        finite_count = sum(math.isfinite(float(value)) for value in all_values)
        if finite_count != len(all_values):
            raise ValueError(f"non-finite HPBL values found: {len(all_values) - finite_count}")
        expected_count = int(sample["finite_grid_values"])
        if len(all_values) != expected_count:
            raise ValueError(f"grid-value count mismatch: expected {expected_count}, got {len(all_values)}")
        grid_min = float(min(all_values))
        grid_max = float(max(all_values))
        if abs(grid_min - float(sample["grid_min_m"])) > VALUE_TOLERANCE_M:
            raise ValueError("decoded grid minimum differs from the sample manifest")
        if abs(grid_max - float(sample["grid_max_m"])) > VALUE_TOLERANCE_M:
            raise ValueError("decoded grid maximum differs from the sample manifest")

        sample_points = sample["station_points"]
        if set(sample_points) != set(TARGET_STATIONS):
            raise ValueError("sample manifest target-station set changed")
        missing = sorted(set(TARGET_STATIONS) - set(grid_map.get("stations", {})))
        if missing:
            raise ValueError(f"frozen grid map lacks stations: {missing}")

        nearest_by_station: dict[str, dict[str, float | int]] = {}
        for station in TARGET_STATIONS:
            station_map = grid_map["stations"][station]
            nearest = eccodes.codes_grib_find_nearest(
                handle,
                float(station_map["grid_lat"]),
                float(station_map["grid_lon"]),
                is_lsm=False,
                npoints=1,
            )[0]
            nearest_by_station[station] = {
                "index": int(nearest["index"]),
                "grid_lat": float(nearest["lat"]),
                "grid_lon": normalize_longitude(float(nearest["lon"])),
            }

        indices = [int(nearest_by_station[station]["index"]) for station in TARGET_STATIONS]
        station_values = eccodes.codes_get_double_elements(handle, "values", indices)
        stations: dict[str, dict[str, float]] = {}
        for station, raw_value in zip(TARGET_STATIONS, station_values):
            actual_point = {
                "grid_lat": float(nearest_by_station[station]["grid_lat"]),
                "grid_lon": float(nearest_by_station[station]["grid_lon"]),
                "value_m": float(raw_value),
            }
            validate_station_point(
                station,
                actual_point,
                sample_points[station],
                grid_map["stations"][station],
            )
            stations[station] = actual_point

        return {
            "sample_id": Path(str(sample["range_path"]).replace("\\", "/")).name,
            "grib_object_url": sample["grib_object_url"],
            "range_sha256": sample["range_sha256"],
            "metadata": metadata,
            "finite_grid_values": finite_count,
            "grid_min_m": grid_min,
            "grid_max_m": grid_max,
            "station_points": stations,
        }
    finally:
        eccodes.codes_release(handle)


def reproduce(
    manifest_path: Path = MANIFEST_PATH,
    grid_map_path: Path = GRID_MAP_PATH,
) -> dict[str, Any]:
    manifest_bytes = manifest_path.read_bytes()
    manifest = json.loads(manifest_bytes)
    grid_map_bytes = grid_map_path.read_bytes()
    grid_map = json.loads(grid_map_bytes)
    grid_hash = sha256_bytes(grid_map_bytes)
    if manifest.get("experiment_id") != "hrrr_pblh_mixing_feasibility_v1":
        raise ValueError("unexpected sample-manifest experiment identity")
    if manifest.get("grid_map_config_sha256") != grid_hash:
        raise ValueError("frozen HRRR grid-map hash differs from the sample manifest")
    if not manifest.get("samples"):
        raise ValueError("sample manifest contains no GRIB samples")

    import eccodes

    eccodes_api_version = str(eccodes.codes_get_api_version())
    if manifest.get("ecCodes_api_version") != eccodes_api_version:
        raise ValueError(
            "ecCodes API version differs from the sample manifest: "
            f"expected {manifest.get('ecCodes_api_version')}, got {eccodes_api_version}"
        )

    results = []
    for sample in manifest["samples"]:
        source_path = resolve_raw_sample_path(sample)
        payload = source_path.read_bytes()
        payload_hash = sha256_bytes(payload)
        if payload_hash != sample["range_sha256"]:
            raise ValueError(f"raw HPBL range hash mismatch: {source_path}")
        if len(payload) != int(sample["range_bytes"]):
            raise ValueError(f"raw HPBL range byte-count mismatch: {source_path}")
        decoded = _decode_one(eccodes, payload, sample, grid_map)
        results.append(decoded)

    return {
        "artifact_id": "hrrr_pblh_sample_decode_reproduction_v1",
        "status": "PASS",
        "decoder_sha256": sha256_file(Path(__file__).resolve()),
        "sample_manifest_sha256": sha256_bytes(manifest_bytes),
        "grid_map_config_sha256": grid_hash,
        "ecCodes_api_version": eccodes_api_version,
        "sample_count": len(results),
        "samples": results,
    }


def write_atomic(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb", prefix=f".{path.name}.", suffix=".tmp", dir=path.parent, delete=False
        ) as stream:
            temporary_path = Path(stream.name)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH)
    args = parser.parse_args()
    output_path = args.output if args.output.is_absolute() else ROOT / args.output
    resolved_output = output_path.resolve()
    if not resolved_output.is_relative_to(REPORT_DIR.resolve()):
        parser.error("--output must remain under the HRRR PBLH report directory")

    try:
        result = reproduce()
        output_bytes = (json.dumps(result, indent=2, sort_keys=True) + "\n").encode("utf-8")
        write_atomic(resolved_output, output_bytes)
    except Exception as exc:
        parser.exit(2, f"FAIL: {type(exc).__name__}: {exc}\n")

    print(
        f"PASS: reproduced {result['sample_count']} HPBL samples with ecCodes "
        f"{result['ecCodes_api_version']} -> {resolved_output}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
