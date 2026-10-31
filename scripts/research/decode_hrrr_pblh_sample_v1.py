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
DATA_ROOT = ROOT / "data/external/hrrr_pblh_mixing_feasibility_v1"
RAW_ROOT = ROOT / "data/external/hrrr_pblh_mixing_feasibility_v1/raw"
MANIFEST_PATH = REPORT_DIR / "SAMPLE_MANIFEST.json"
GRID_MAP_PATH = ROOT / "configs/hrrr_zarr_grid_map_v1.json"
OUTPUT_PATH = REPORT_DIR / "DECODE_REPRODUCTION.json"
LIVE_RECEIPT_PATH = REPORT_DIR / "LIVE_CAPTURE_T03Z_20261031.json"
LIVE_OUTPUT_PATH = REPORT_DIR / "LIVE_CAPTURE_DECODE_T03Z_20261031.json"
ARCHIVE_URL_RE = re.compile(
    r"/hrrr\.(?P<date>\d{8})/conus/hrrr\.t(?P<hour>\d{2})z\.wrfsfcf(?P<lead>\d{2})\.grib2$"
)
INDEX_LINE_RE = re.compile(
    r"^(?P<line>\d+):(?P<offset>\d+):d=(?P<date>\d{8})(?P<hour>\d{2}):HPBL:surface:1 hour fcst:$"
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


def parse_archive_cycle_and_lead(url: str) -> tuple[datetime, int]:
    match = ARCHIVE_URL_RE.search(urlparse(url).path)
    if match is None:
        raise ValueError(f"unrecognized HRRR archive URL: {url}")

    date = match.group("date")
    hour = int(match.group("hour"))
    lead = int(match.group("lead"))
    cycle = datetime.strptime(f"{date}{hour:02d}", "%Y%m%d%H").replace(
        tzinfo=timezone.utc
    )
    return cycle, lead


def parse_utc(value: str, field: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError) as exc:
        raise ValueError(f"invalid UTC timestamp in {field}") from exc
    if parsed.tzinfo is None:
        raise ValueError(f"UTC timestamp in {field} has no timezone")
    return parsed.astimezone(timezone.utc)


def derive_cycle_and_lead(sample: dict[str, Any]) -> tuple[datetime, int]:
    """Derive expected UTC cycle/lead from the official object URL and cross-check its manifest."""
    cycle, lead = parse_archive_cycle_and_lead(str(sample["grib_object_url"]))
    hour = cycle.hour
    date = cycle.strftime("%Y%m%d")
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


def validate_grid_coordinates(
    station: str, actual: dict[str, float], grid_point: dict[str, Any]
) -> None:
    for axis in ("lat", "lon"):
        expected = float(grid_point[f"grid_{axis}"])
        if abs(float(actual[f"grid_{axis}"]) - expected) > COORD_TOLERANCE_DEG:
            raise ValueError(f"decoded {axis} differs from frozen grid map for {station}")


def validate_station_point(
    station: str,
    actual: dict[str, float],
    sample_point: dict[str, Any],
    grid_point: dict[str, Any],
) -> None:
    if sample_point.get("matches_existing_hrrr_grid_map") is not True:
        raise ValueError(f"manifest grid-map match is false for {station}")
    validate_grid_coordinates(station, actual, grid_point)
    for axis in ("lat", "lon"):
        expected = float(grid_point[f"grid_{axis}"])
        recorded_value = float(sample_point[f"grid_{axis}"])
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
        expected_count = int(sample.get("finite_grid_values", metadata["numberOfPoints"]))
        if len(all_values) != expected_count:
            raise ValueError(f"grid-value count mismatch: expected {expected_count}, got {len(all_values)}")
        grid_min = float(min(all_values))
        grid_max = float(max(all_values))
        if "grid_min_m" in sample and abs(grid_min - float(sample["grid_min_m"])) > VALUE_TOLERANCE_M:
            raise ValueError("decoded grid minimum differs from the sample manifest")
        if "grid_max_m" in sample and abs(grid_max - float(sample["grid_max_m"])) > VALUE_TOLERANCE_M:
            raise ValueError("decoded grid maximum differs from the sample manifest")

        sample_points = sample.get("station_points")
        if sample_points is not None and set(sample_points) != set(TARGET_STATIONS):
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
            if sample_points is None:
                validate_grid_coordinates(station, actual_point, grid_map["stations"][station])
            else:
                validate_station_point(
                    station,
                    actual_point,
                    sample_points[station],
                    grid_map["stations"][station],
                )
            stations[station] = actual_point

        return {
            "sample_id": sample.get(
                "sample_id", Path(str(sample["range_path"]).replace("\\", "/")).name
            ),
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


def resolve_capture_payload_path(receipt: dict[str, Any]) -> Path:
    payload_path = Path(str(receipt["payload_path_outside_git"])).resolve()
    if not payload_path.is_relative_to(DATA_ROOT.resolve()):
        raise ValueError("live payload path escapes the HRRR PBLH data directory")
    return payload_path


def _validate_sha256(value: Any, label: str) -> None:
    if re.fullmatch(r"[0-9a-f]{64}", str(value)) is None:
        raise ValueError(f"live capture {label} is not a SHA-256 identity")


def build_capture_sample(receipt: dict[str, Any]) -> tuple[dict[str, Any], Path, datetime, datetime]:
    if receipt.get("schema_version") != 1 or receipt.get("status") != "accepted":
        raise ValueError("live capture receipt is not an accepted v1 record")
    if receipt.get("field") != "HPBL:surface:1 hour fcst":
        raise ValueError("live capture receipt field identity mismatch")
    if receipt.get("payload_grib_framing_valid") is not True:
        raise ValueError("live capture payload framing was not accepted")

    url = str(receipt["field_url"])
    if receipt.get("index_url") != f"{url}.idx":
        raise ValueError("live capture index URL does not match the GRIB object URL")
    cycle, lead = parse_archive_cycle_and_lead(url)
    if parse_utc(str(receipt["cycle_utc"]), "cycle_utc") != cycle:
        raise ValueError("live capture cycle disagrees with the GRIB object URL")
    valid_time = cycle + timedelta(hours=lead)
    if parse_utc(str(receipt["valid_time_utc"]), "valid_time_utc") != valid_time:
        raise ValueError("live capture valid time disagrees with the GRIB object URL")

    index_match = INDEX_LINE_RE.fullmatch(str(receipt["hpbl_index_line"]))
    if index_match is None:
        raise ValueError("live capture index line does not identify the expected HPBL field")
    if (
        int(index_match.group("offset")) != int(receipt["range_start"])
        or index_match.group("date") != cycle.strftime("%Y%m%d")
        or int(index_match.group("hour")) != cycle.hour
    ):
        raise ValueError("live capture index line disagrees with cycle or byte-range identity")

    range_start = int(receipt["range_start"])
    range_end = int(receipt["range_end_inclusive"])
    range_bytes = int(receipt["range_bytes"])
    if range_start < 0 or range_end < range_start or range_bytes != range_end - range_start + 1:
        raise ValueError("live capture range offsets and byte count disagree")
    if range_bytes > 8 * 1024 * 1024:
        raise ValueError("live capture range exceeds the bounded sample size")

    hash_fields = (
        "collector_sha256",
        "index_sha256",
        "ledger_sha256",
        "payload_sha256",
        "run_manifest_sha256",
    )
    for field in hash_fields:
        _validate_sha256(receipt.get(field, ""), field)

    payload_path = resolve_capture_payload_path(receipt)
    metadata = {
        **EXPECTED_STATIC_METADATA,
        "dataDate": int(cycle.strftime("%Y%m%d")),
        "dataTime": cycle.hour * 100,
        "forecastTime": lead,
    }
    sample = {
        "sample_id": f"{cycle.strftime('%Y%m%dT%H')}Z_f{lead:02d}_live",
        "grib_object_url": url,
        "range_path": str(payload_path),
        "range_sha256": receipt["payload_sha256"],
        "range_bytes": range_bytes,
        "model_cycle": f"{cycle.hour:02d}Z",
        "forecast_hour": lead,
        "finite_grid_values": EXPECTED_STATIC_METADATA["numberOfPoints"],
        "grib_metadata": metadata,
    }
    return sample, payload_path, cycle, valid_time


def validate_capture_sidecars(receipt_path: Path, receipt: dict[str, Any], payload_path: Path) -> None:
    index_path = payload_path.with_name("index.idx")
    index_bytes = index_path.read_bytes()
    if sha256_bytes(index_bytes) != receipt["index_sha256"]:
        raise ValueError("captured index bytes differ from the receipt hash")
    matching_lines = [
        line.decode("ascii").rstrip("\r\n")
        for line in index_bytes.splitlines()
        if b":HPBL:surface:1 hour fcst:" in line
    ]
    if matching_lines != [receipt["hpbl_index_line"]]:
        raise ValueError("captured index does not contain exactly the receipt-bound HPBL line")

    run_manifest_path = payload_path.with_name("run.json")
    if sha256_file(run_manifest_path) != receipt["run_manifest_sha256"]:
        raise ValueError("capture run manifest differs from the receipt hash")
    ledger_path = receipt_path.with_suffix(".jsonl")
    if sha256_file(ledger_path) != receipt["ledger_sha256"]:
        raise ValueError("capture ledger differs from the receipt hash")
    collector_path = ROOT / "scripts/research/monitor_hrrr_pblh_receipt_v1.py"
    if sha256_file(collector_path) != receipt["collector_sha256"]:
        raise ValueError("capture monitor code differs from the receipt hash")


def reproduce_capture(
    receipt_path: Path = LIVE_RECEIPT_PATH,
    manifest_path: Path = MANIFEST_PATH,
    grid_map_path: Path = GRID_MAP_PATH,
) -> dict[str, Any]:
    receipt_path = receipt_path.resolve()
    if not receipt_path.is_relative_to(REPORT_DIR.resolve()):
        raise ValueError("live receipt path must remain under the HRRR PBLH report directory")
    receipt_bytes = receipt_path.read_bytes()
    receipt = json.loads(receipt_bytes)
    sample, source_path, cycle, valid_time = build_capture_sample(receipt)
    validate_capture_sidecars(receipt_path, receipt, source_path)
    payload = source_path.read_bytes()
    if len(payload) != sample["range_bytes"]:
        raise ValueError("live payload byte count differs from its receipt")
    if sha256_bytes(payload) != sample["range_sha256"]:
        raise ValueError("live payload SHA-256 differs from its receipt")

    manifest_bytes = manifest_path.read_bytes()
    manifest = json.loads(manifest_bytes)
    grid_map_bytes = grid_map_path.read_bytes()
    grid_map = json.loads(grid_map_bytes)
    grid_hash = sha256_bytes(grid_map_bytes)
    if manifest.get("grid_map_config_sha256") != grid_hash:
        raise ValueError("frozen HRRR grid-map hash differs from the sample manifest")

    import eccodes

    eccodes_api_version = str(eccodes.codes_get_api_version())
    if manifest.get("ecCodes_api_version") != eccodes_api_version:
        raise ValueError("ecCodes API version differs from the frozen sample manifest")
    decoded = _decode_one(eccodes, payload, sample, grid_map)
    return {
        "artifact_id": "hrrr_pblh_live_capture_decode_v1",
        "status": "PASS",
        "decoder_sha256": sha256_file(Path(__file__).resolve()),
        "capture_receipt_sha256": sha256_bytes(receipt_bytes),
        "sample_manifest_sha256": sha256_bytes(manifest_bytes),
        "grid_map_config_sha256": grid_hash,
        "ecCodes_api_version": eccodes_api_version,
        "source_url": sample["grib_object_url"],
        "cycle_utc": cycle.isoformat().replace("+00:00", "Z"),
        "valid_time_utc": valid_time.isoformat().replace("+00:00", "Z"),
        "first_observed_index_200_utc": receipt["first_observed_index_200_utc"],
        "payload_received_utc": receipt["payload_received_utc"],
        "index_sha256": receipt["index_sha256"],
        "payload_sha256": receipt["payload_sha256"],
        "ledger_sha256": receipt["ledger_sha256"],
        "run_manifest_sha256": receipt["run_manifest_sha256"],
        "decoded_sample": decoded,
    }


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
    parser.add_argument("--capture-receipt", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.capture_receipt is None:
        output_path = args.output or OUTPUT_PATH
    else:
        output_path = args.output or LIVE_OUTPUT_PATH
    if not output_path.is_absolute():
        output_path = ROOT / output_path
    resolved_output = output_path.resolve()
    if not resolved_output.is_relative_to(REPORT_DIR.resolve()):
        parser.error("--output must remain under the HRRR PBLH report directory")

    try:
        if args.capture_receipt is None:
            result = reproduce()
        else:
            receipt_path = args.capture_receipt
            if not receipt_path.is_absolute():
                receipt_path = ROOT / receipt_path
            result = reproduce_capture(receipt_path)
        output_bytes = (json.dumps(result, indent=2, sort_keys=True) + "\n").encode("utf-8")
        write_atomic(resolved_output, output_bytes)
    except Exception as exc:
        parser.exit(2, f"FAIL: {type(exc).__name__}: {exc}\n")

    result_count = result.get("sample_count", 1)
    print(f"PASS: decoded {result_count} HPBL sample(s) with ecCodes {result['ecCodes_api_version']} -> {resolved_output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
