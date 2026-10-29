#!/usr/bin/env python3
"""Verify Weather Index raw capture hashes, ledger references, and source coverage."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from scripts.research.collect_kalshi_weather_index_station_blend_feasibility_v1 import (  # noqa: E402
    atomic_write,
    load_config,
    sha256_bytes,
    validate_payload,
)


def _within_root(root: Path, relative: str) -> Path:
    candidate = (root / relative).resolve()
    resolved_root = root.resolve()
    if candidate != resolved_root and resolved_root not in candidate.parents:
        raise ValueError(f"Object path escapes capture root: {relative}")
    return candidate


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    with path.open("rb") as handle:
        for line_number, raw_line in enumerate(handle, start=1):
            if not raw_line.endswith(b"\n"):
                raise ValueError(f"Unterminated ledger record at line {line_number}")
            try:
                record = json.loads(raw_line)
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                raise ValueError(f"Invalid ledger JSON at line {line_number}") from exc
            if not isinstance(record, dict):
                raise ValueError(f"Ledger record {line_number} is not an object")
            records.append(record)
    return records


def audit_capture(root: Path, config_path: Path | None = None) -> dict[str, Any]:
    root = root.resolve()
    errors: list[str] = []
    manifest_path = root / "manifest.json"
    ledger_path = root / "events.jsonl"
    if not manifest_path.is_file() or not ledger_path.is_file():
        raise FileNotFoundError("Capture root must contain manifest.json and events.jsonl")
    manifest = json.loads(manifest_path.read_bytes())
    records = _read_jsonl(ledger_path)
    config_hash: str | None = None
    producer_hash = manifest.get("producer_sha256")
    producer_hashes = set(manifest.get("producer_sha256s", []))
    if producer_hash:
        producer_hashes.add(producer_hash)
    if config_path is not None:
        config, _raw, config_hash = load_config(config_path)
        if manifest.get("config_sha256") != config_hash:
            errors.append("manifest config SHA-256 does not match the supplied config")
        if manifest.get("experiment_id") != config.get("experiment_id"):
            errors.append("manifest experiment ID does not match the supplied config")

    request_counts: Counter[str] = Counter()
    kind_city_counts: dict[str, Counter[str]] = defaultdict(Counter)
    accepted_paths: dict[str, tuple[str, int]] = {}
    status_counts: dict[str, Counter[str]] = defaultdict(Counter)
    station_ids: dict[str, set[str]] = defaultdict(set)
    station_code_values: dict[str, set[str]] = defaultdict(set)
    point_count: Counter[str] = Counter()
    point_non_null: dict[str, Counter[str]] = defaultdict(Counter)
    station_non_null: dict[str, Counter[str]] = defaultdict(Counter)
    calibration_versions: dict[str, set[str]] = defaultdict(set)
    calibration_record_count: Counter[str] = Counter()
    calibration_records: dict[str, list[dict[str, Any]]] = defaultdict(list)
    calibration_station_ids: dict[str, set[str]] = defaultdict(set)
    member_receipt_age_seconds: dict[str, list[float]] = defaultdict(list)
    local_receipt_times: dict[str, list[str]] = defaultdict(list)
    cycle_ids: set[int] = set()
    accepted_request_count = 0
    calibration_attempt_count = 0
    index_attempt_count = 0
    total_response_bytes = 0
    verified_response_count = 0

    for record in records:
        event_type = record.get("event_type")
        if event_type == "cycle_summary":
            try:
                cycle_ids.add(int(record["cycle"]))
            except (KeyError, TypeError, ValueError):
                errors.append("cycle summary has no valid cycle ID")
            continue
        if event_type != "request_attempt":
            continue
        status = str(record.get("status", "<missing>"))
        kind = str(record.get("kind", "<missing>"))
        city = str(record.get("city", "<missing>"))
        request_counts[status] += 1
        kind_city_counts[kind][city] += 1
        if kind == "index":
            index_attempt_count += 1
        elif kind == "calibration":
            calibration_attempt_count += 1
        if config_hash and record.get("config_sha256") != config_hash:
            errors.append("request event config SHA-256 differs from the supplied config")
        if producer_hashes and record.get("producer_sha256") not in producer_hashes:
            errors.append("request event producer SHA-256 differs from the manifest")
        if status != "accepted":
            continue

        accepted_request_count += 1
        relative = record.get("raw_object_path")
        expected_hash = record.get("sha256")
        expected_size = record.get("bytes")
        if not isinstance(relative, str) or not isinstance(expected_hash, str):
            errors.append(f"accepted {kind} request for {city} has no object identity")
            continue
        try:
            object_path = _within_root(root, relative)
        except ValueError as exc:
            errors.append(str(exc))
            continue
        if not object_path.is_file():
            errors.append(f"accepted object is missing: {relative}")
            continue
        raw = object_path.read_bytes()
        digest = sha256_bytes(raw)
        if digest != expected_hash:
            errors.append(f"object hash mismatch: {relative}")
        if expected_size != len(raw):
            errors.append(f"object byte-size mismatch: {relative}")
        prior = accepted_paths.get(relative)
        if prior and prior != (digest, len(raw)):
            errors.append(f"conflicting accepted identity for {relative}")
        accepted_paths[relative] = (digest, len(raw))
        total_response_bytes += len(raw)
        verified_response_count += 1
        local_receipt_times[city].append(str(record.get("response_received_at_utc")))
        try:
            payload = json.loads(raw)
            summary = validate_payload(payload, city, kind)
        except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as exc:
            errors.append(f"invalid accepted payload {relative}: {exc}")
            continue
        if summary != record.get("summary"):
            errors.append(f"ledger summary does not match payload: {relative}")

        if kind == "index":
            points = payload.get("timeseries", [])
            point_count[city] += len(points)
            for point in points:
                value_status = str(point.get("status")) if point.get("status") is not None else "<null>"
                status_counts[city][value_status] += 1
                for name in ("v", "contributors", "receipt_basis", "stations"):
                    if name in point and point[name] is not None:
                        point_non_null[city][name] += 1
                for member in point.get("stations") or []:
                    if member.get("station_id") is not None:
                        station_ids[city].add(str(member["station_id"]))
                    if member.get("code") is not None:
                        station_code_values[city].add(str(member["code"]))
                    for name in (
                        "station_id",
                        "code",
                        "source",
                        "temp_f",
                        "obs_time_ms",
                        "received_at_ms",
                        "primary_code",
                    ):
                        if name in member and member[name] is not None:
                            station_non_null[city][name] += 1
                    received_ms = member.get("received_at_ms")
                    local_receipt = record.get("response_received_at_utc")
                    if isinstance(received_ms, (int, float)) and local_receipt:
                        local_datetime = dt.datetime.fromisoformat(
                            str(local_receipt).replace("Z", "+00:00")
                        )
                        source_datetime = dt.datetime.fromtimestamp(received_ms / 1000, dt.timezone.utc)
                        member_receipt_age_seconds[city].append(
                            (local_datetime - source_datetime).total_seconds()
                        )
        elif kind == "calibration":
            calibration_record_count[city] += len(payload.get("calibrations", []))
            for item in payload.get("calibrations", []):
                if item.get("config_version") is not None:
                    calibration_versions[city].add(str(item["config_version"]))
                stations = item.get("stations") or []
                for station in stations:
                    if station.get("station_id") is not None:
                        calibration_station_ids[city].add(str(station["station_id"]))
                calibration_records[city].append(
                    {
                        key: item.get(key)
                        for key in (
                            "config_version",
                            "effective_at_ms",
                            "published_at_ms",
                            "city_reference_c",
                            "change_reason",
                            "calibration_window_start_ms",
                            "calibration_window_end_ms",
                        )
                    }
                    | {
                        "stations": [
                            {
                                key: station.get(key)
                                for key in ("station_id", "weight", "offset_c", "update_note")
                            }
                            for station in stations
                        ]
                    }
                )

    object_bytes = sum(size for _digest, size in accepted_paths.values())
    if manifest.get("stored_object_count") != len(accepted_paths):
        errors.append("manifest stored_object_count does not match unique accepted objects")
    if manifest.get("stored_bytes") != object_bytes:
        errors.append("manifest stored_bytes does not match unique accepted objects")
    unreferenced_files = []
    for object_path in (root / "objects").rglob("*") if (root / "objects").exists() else []:
        if object_path.is_file():
            relative = object_path.relative_to(root).as_posix()
            if relative not in accepted_paths:
                unreferenced_files.append(relative)
    if unreferenced_files:
        errors.append(f"{len(unreferenced_files)} object file(s) are not referenced by accepted events")

    city_summaries: dict[str, Any] = {}
    for city in sorted(set(manifest.get("cities", [])) | set(kind_city_counts.get("index", {}))):
        lags = member_receipt_age_seconds.get(city, [])
        city_summaries[city] = {
            "index_attempts": kind_city_counts["index"].get(city, 0),
            "calibration_attempts": kind_city_counts["calibration"].get(city, 0),
            "returned_index_points_including_overlap": point_count.get(city, 0),
            "raw_status_counts_including_overlap": dict(sorted(status_counts[city].items())),
            "index_point_non_null_field_counts": dict(sorted(point_non_null[city].items())),
            "member_station_ids": sorted(station_ids[city]),
            "member_code_values": sorted(station_code_values[city]),
            "member_field_non_null_counts": dict(sorted(station_non_null[city].items())),
            "calibration_station_ids": sorted(calibration_station_ids[city]),
            "calibration_record_count": calibration_record_count.get(city, 0),
            "calibration_config_versions": sorted(calibration_versions[city]),
            "calibration_records": calibration_records[city],
            "member_source_receipt_to_local_response_lag_seconds": (
                {
                    "n": len(lags),
                    "min": round(min(lags), 3),
                    "median": round(statistics.median(lags), 3),
                    "max": round(max(lags), 3),
                }
                if lags
                else None
            ),
            "first_local_response_receipt_utc": min(local_receipt_times[city])
            if local_receipt_times[city]
            else None,
            "last_local_response_receipt_utc": max(local_receipt_times[city])
            if local_receipt_times[city]
            else None,
        }

    return {
        "audit_version": "1.0.0",
        "audited_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds").replace(
            "+00:00", "Z"
        ),
        "capture_root": str(root),
        "experiment_id": manifest.get("experiment_id"),
        "manifest_status": manifest.get("status"),
        "manifest_config_sha256": manifest.get("config_sha256"),
        "manifest_producer_sha256": producer_hash,
        "manifest_producer_sha256s": sorted(producer_hashes),
        "supplied_config_sha256": config_hash,
        "ledger_event_count": len(records),
        "request_status_counts": dict(sorted(request_counts.items())),
        "accepted_request_count": accepted_request_count,
        "verified_response_count": verified_response_count,
        "index_request_attempt_count": index_attempt_count,
        "calibration_request_attempt_count": calibration_attempt_count,
        "unique_object_count": len(accepted_paths),
        "unique_object_bytes": object_bytes,
        "accepted_object_hashes": sorted(digest for digest, _size in accepted_paths.values()),
        "accepted_response_bytes_with_overlap": total_response_bytes,
        "cycle_count": len(cycle_ids),
        "city_summaries": city_summaries,
        "status_semantics": "Raw status labels are retained verbatim; this audit does not interpret them.",
        "errors": errors,
        "verdict": "PASS" if not errors else "FAIL",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture_root", type=Path)
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("configs/kalshi_weather_index_station_blend_feasibility_v1.json"),
    )
    parser.add_argument("--report", type=Path, help="Write the audit JSON to this path")
    args = parser.parse_args(argv)
    try:
        report = audit_capture(args.capture_root, args.config)
    except (FileNotFoundError, OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"verdict": "FAIL", "errors": [str(exc)]}, sort_keys=True))
        return 2
    output = (json.dumps(report, sort_keys=True, indent=2) + "\n").encode("utf-8")
    if args.report:
        atomic_write(args.report, output)
    print(output.decode("utf-8"), end="")
    return 0 if report["verdict"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
