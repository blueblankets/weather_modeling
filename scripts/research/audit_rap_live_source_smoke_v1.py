"""Audit one live RAP Grid-130 TMP:2m source message and repeat its fetch.

This is a bounded source-feasibility smoke, not a model evaluation.
"""
from __future__ import annotations

import argparse
import importlib.metadata
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "research"))

import collect_gefs_operational_every_cycle_v1 as network  # noqa: E402
import collect_noaa_native_feature_comparators as decoder  # noqa: E402
import collect_rap_aws_grid130_every_cycle_v1 as rap  # noqa: E402
import intraday_data_quality as quality  # noqa: E402
import rap_text_index  # noqa: E402

TARGET_STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
DEFAULT_CYCLE = "2026-10-29T12:00:00Z"
DEFAULT_LEAD = 5
DEFAULT_OUTPUT = (
    ROOT
    / "reports/research/rap_grid130_prospective_source_feasibility_v1/"
    / "LIVE_SOURCE_SMOKE.json"
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cycle", default=DEFAULT_CYCLE)
    parser.add_argument("--forecast-hour", type=int, default=DEFAULT_LEAD)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--config",
        type=Path,
        default=ROOT / "configs/rap_aws_grid130_every_cycle_v1.json",
    )
    parser.add_argument(
        "--station-catalog",
        type=Path,
        default=ROOT / "configs/geographic_rich_native_transfer_v1.json",
    )
    return parser.parse_args()


def get_cycle(cycle_text: str) -> datetime:
    cycle = datetime.fromisoformat(cycle_text.replace("Z", "+00:00"))
    if cycle.tzinfo is None:
        raise ValueError("cycle must contain an explicit UTC offset")
    cycle = cycle.astimezone(timezone.utc)
    if any((cycle.minute, cycle.second, cycle.microsecond)):
        raise ValueError("cycle must be an exact UTC hour")
    return cycle


def fetch_once(
    config: dict[str, Any],
    stations: dict[str, Any],
    cycle: datetime,
    forecast_hour: int,
) -> dict[str, Any]:
    base = str(config["source"]["base_url"]).rstrip("/")
    object_key = (
        f"rap.{cycle:%Y%m%d}/rap.t{cycle:%H}z."
        f"{config['source']['product']}f{forecast_hour:02d}.grib2"
    )
    index_url = f"{base}/{object_key}.idx"
    grib_url = f"{base}/{object_key}"

    index = network.fetch_index(config, index_url)
    selected = rap_text_index.select_tmp2m(index.payload, cycle, forecast_hour)
    range_record = network.IndexRecord(
        line=selected.line, start=selected.start, end=selected.end
    )
    grib = network.fetch_range(config, grib_url, range_record)
    identity = rap.embedded_identity(grib.payload, cycle, forecast_hour)
    station_values = decoder.decode_tmp2m_stations(grib.payload, stations)

    return {
        "forecast_valid_time_utc": quality.iso_utc(
            cycle + timedelta(hours=forecast_hour)
        ),
        "index": {
            "url": index.url,
            "http_status": index.http_status,
            "etag": index.etag,
            "last_modified_utc": index.last_modified_utc,
            "content_length": index.content_length,
            "payload_sha256": index.payload_sha256,
            "local_receipt_utc": index.accessed_at_utc,
        },
        "field": {
            "url": grib.url,
            "http_status": grib.http_status,
            "etag": grib.etag,
            "last_modified_utc": grib.last_modified_utc,
            "object_length": grib.object_length,
            "byte_range": grib.byte_range,
            "content_range": grib.content_range,
            "payload_bytes": len(grib.payload),
            "payload_sha256": grib.payload_sha256,
            "local_receipt_utc": grib.accessed_at_utc,
        },
        "embedded_grib_identity": identity,
        "stations": station_values,
    }


def stable_identity(record: dict[str, Any]) -> dict[str, Any]:
    """Exclude local receipt timestamps while comparing repeated source bytes."""
    return {
        "forecast_valid_time_utc": record["forecast_valid_time_utc"],
        "index": {
            key: value
            for key, value in record["index"].items()
            if key != "local_receipt_utc"
        },
        "field": {
            key: value
            for key, value in record["field"].items()
            if key != "local_receipt_utc"
        },
        "embedded_grib_identity": record["embedded_grib_identity"],
        "stations": record["stations"],
    }


def main() -> int:
    args = parse_args()
    cycle = get_cycle(args.cycle)
    if not 0 <= args.forecast_hour <= 51:
        raise ValueError("forecast hour is outside the RAP Grid-130 limit")
    config = quality.load_json(args.config.resolve())
    station_doc = quality.load_json(args.station_catalog.resolve())
    all_stations = station_doc["stations"]
    absent = sorted(set(TARGET_STATIONS) - set(all_stations))
    if absent:
        raise ValueError(f"target stations absent from frozen catalog: {absent}")
    stations = {station: all_stations[station] for station in TARGET_STATIONS}

    first = fetch_once(config, stations, cycle, args.forecast_hour)
    second = fetch_once(config, stations, cycle, args.forecast_hour)
    if stable_identity(first) != stable_identity(second):
        raise RuntimeError("repeated source request changed identity or decoded values")

    index_receipt = datetime.fromisoformat(
        first["index"]["local_receipt_utc"].replace("Z", "+00:00")
    )
    field_receipt = datetime.fromisoformat(
        first["field"]["local_receipt_utc"].replace("Z", "+00:00")
    )
    complete_receipt = max(index_receipt, field_receipt)
    valid_time = cycle + timedelta(hours=args.forecast_hour)

    result = {
        "schema_version": 1,
        "audit_id": "rap_grid130_prospective_source_feasibility_v1",
        "scope": "one current source message, repeated twice; no model scoring",
        "result": "PASS" if stable_identity(first) == stable_identity(second) else "FAIL",
        "cycle_utc": quality.iso_utc(cycle),
        "forecast_hour": args.forecast_hour,
        "forecast_valid_time_utc": quality.iso_utc(valid_time),
        "latest_local_receipt_utc": quality.iso_utc(complete_receipt),
        "received_before_valid_time": complete_receipt <= valid_time,
        "first_fetch": first,
        "repeat_fetch": second,
        "repeat_source_identity_and_values_match": stable_identity(first)
        == stable_identity(second),
        "station_catalog_sha256": quality.file_sha256(args.station_catalog.resolve()),
        "collector_config_sha256": quality.file_sha256(args.config.resolve()),
        "collector_code_sha256": quality.file_sha256(Path(__file__)),
        "parser_versions": {
            "eccodes": importlib.metadata.version("eccodes"),
            "cfgrib": importlib.metadata.version("cfgrib"),
        },
        "availability_caveat": (
            "Local receipt proves this collector had the selected bytes by "
            "the recorded time. S3 Last-Modified and this one smoke do not "
            "prove first-public time or general cycle latency."
        ),
        "used_labels_market_data_or_scores": False,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    quality.atomic_write_json(args.output.resolve(), result)
    print(json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
