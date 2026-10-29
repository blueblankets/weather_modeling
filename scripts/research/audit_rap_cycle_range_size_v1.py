"""Measure RAP Grid-130 2-m index coverage and byte ranges for one live cycle.

This requests only small text index objects; it does not download GRIB fields,
read outcomes or score forecasts.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "research"))

import collect_gefs_operational_every_cycle_v1 as network  # noqa: E402
import intraday_data_quality as quality  # noqa: E402
import rap_text_index  # noqa: E402

DEFAULT_CYCLE = "2026-10-29T12:00:00Z"
DEFAULT_OUTPUT = (
    ROOT
    / "reports/research/rap_grid130_prospective_source_feasibility_v1/"
    / "CYCLE_RANGE_SIZE_20261029T12Z.json"
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cycle", default=DEFAULT_CYCLE)
    parser.add_argument("--config", type=Path, default=ROOT / "configs/rap_aws_grid130_every_cycle_v1.json")
    parser.add_argument("--inventory-config", type=Path, default=ROOT / "configs/rap_ncei_inventory_v1.json")
    parser.add_argument(
        "--capture-config",
        type=Path,
        default=ROOT / "configs/rap_grid130_prospective_capture_v1.json",
    )
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--delay-seconds", type=float, default=0.25)
    return parser.parse_args()


def parse_cycle(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("cycle requires a UTC offset")
    parsed = parsed.astimezone(timezone.utc)
    if any((parsed.minute, parsed.second, parsed.microsecond)):
        raise ValueError("cycle must be an exact UTC hour")
    return parsed


def main() -> int:
    args = parse_args()
    cycle = parse_cycle(args.cycle)
    config = quality.load_json(args.config.resolve())
    inventory_config = quality.load_json(args.inventory_config.resolve())
    capture_config = quality.load_json(args.capture_config.resolve())
    max_lead = int(inventory_config["forecast_lead_policy"]["standard_max_forecast_hour"])
    base = str(config["source"]["base_url"]).rstrip("/")
    rows: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []

    for lead in range(max_lead + 1):
        object_key = (
            f"rap.{cycle:%Y%m%d}/rap.t{cycle:%H}z."
            f"{config['source']['product']}f{lead:02d}.grib2"
        )
        index_url = f"{base}/{object_key}.idx"
        try:
            source = network.fetch_index(config, index_url)
            # The RAP collector uses its RAP-specific parser. The generic GEFS
            # parser rejects duplicate offsets that RAP indexes can contain,
            # even though the next strictly larger offset still bounds the
            # selected GRIB message correctly.
            selected = rap_text_index.select_tmp2m(source.payload, cycle, lead)
            rows.append(
                {
                    "forecast_hour": lead,
                    "valid_time_utc": quality.iso_utc(
                        cycle + timedelta(hours=lead)
                    ),
                    "index_url": source.url,
                    "http_status": source.http_status,
                    "index_etag": source.etag,
                    "index_last_modified_utc": source.last_modified_utc,
                    "index_bytes": source.content_length,
                    "index_sha256": source.payload_sha256,
                    "local_receipt_utc": source.accessed_at_utc,
                    "tmp2m_index_line": selected.line,
                    "tmp2m_range": f"{selected.start}-{selected.end}",
                    "tmp2m_range_bytes": selected.end - selected.start + 1,
                }
            )
        except Exception as exc:
            errors.append(
                {
                    "forecast_hour": lead,
                    "index_url": index_url,
                    "error_type": type(exc).__name__,
                    "error": str(exc),
                }
            )
        if args.delay_seconds > 0 and lead < max_lead:
            time.sleep(args.delay_seconds)

    expected = max_lead + 1
    total_index_bytes = sum(row["index_bytes"] for row in rows)
    total_selected_range_bytes = sum(row["tmp2m_range_bytes"] for row in rows)
    records_per_cycle = expected
    cycles_per_day = 24
    event_dates = 75
    projected_cycles = cycles_per_day * event_dates
    max_index_bytes = max((row["index_bytes"] for row in rows), default=0)
    poll_seconds = float(capture_config["network"]["poll_interval_seconds"])
    max_lag_seconds = (
        float(capture_config["network"]["max_cycle_lag_hours"]) * 3600.0
    )
    max_probe_attempts = math.ceil(max_lag_seconds / poll_seconds) + 1
    capture_request_attempts = int(
        capture_config["network"]["request_attempts"]
    )
    maximum_request_calls_one_cycle = (
        records_per_cycle * 3 + max_probe_attempts
    )
    max_stored_per_cycle = int(
        capture_config["quality_contract"]["max_compressed_run_bytes"]
    )
    max_preflight_and_recheck_index_bytes = (
        total_index_bytes * 2 * projected_cycles
    )
    max_probe_index_bytes = (
        max_index_bytes * max_probe_attempts * projected_cycles
    )
    max_total_index_bytes = (
        max_preflight_and_recheck_index_bytes + max_probe_index_bytes
    )
    max_total_range_bytes = total_selected_range_bytes * projected_cycles
    max_total_request_calls = (
        maximum_request_calls_one_cycle * projected_cycles
    )
    result = {
        "schema_version": 1,
        "audit_id": "rap_grid130_prospective_cycle_range_size_v1",
        "cycle_utc": quality.iso_utc(cycle),
        "product": config["source"]["product"],
        "grid": config["source"]["grid"],
        "field": "TMP:2 m above ground",
        "expected_forecast_hours": list(range(expected)),
        "accepted_forecast_hours": [row["forecast_hour"] for row in rows],
        "missing_forecast_hours": [
            lead for lead in range(expected) if lead not in {row["forecast_hour"] for row in rows}
        ],
        "accepted_index_count": len(rows),
        "index_errors": errors,
        "index_bytes_one_cycle": total_index_bytes,
        "selected_tmp2m_range_bytes_one_cycle": total_selected_range_bytes,
        "max_single_index_bytes_in_sample": max_index_bytes,
        "nominal_successful_collection_request_calls_per_cycle": records_per_cycle
        * 3
        + 1,
        "max_readiness_probe_calls_per_cycle": max_probe_attempts,
        "max_helper_request_calls_per_cycle_before_retries": maximum_request_calls_one_cycle,
        "helper_request_attempt_limit": capture_request_attempts,
        "projected_helper_request_calls_24_cycles_per_day_75_dates": max_total_request_calls,
        "projected_http_attempt_upper_bound_24_cycles_per_day_75_dates": max_total_request_calls
        * capture_request_attempts,
        "projected_index_bytes_two_scans_24_cycles_per_day_75_dates": max_preflight_and_recheck_index_bytes,
        "projected_index_bytes_readiness_probes_24_cycles_per_day_75_dates_upper_bound": max_probe_index_bytes,
        "projected_total_index_bytes_24_cycles_per_day_75_dates_upper_bound": max_total_index_bytes,
        "projected_range_bytes_24_cycles_per_day_75_dates": max_total_range_bytes,
        "projected_total_payload_bytes_before_retries_24_cycles_per_day_75_dates_upper_bound": max_total_index_bytes
        + max_total_range_bytes,
        "max_compact_store_bytes_per_cycle": max_stored_per_cycle,
        "upper_bound_compact_store_24_cycles_per_day_75_dates_bytes": max_stored_per_cycle
        * projected_cycles,
        "config_sha256": quality.file_sha256(args.config.resolve()),
        "inventory_config_sha256": quality.file_sha256(args.inventory_config.resolve()),
        "capture_config_sha256": quality.file_sha256(args.capture_config.resolve()),
        "collector_sha256": quality.file_sha256(Path(__file__)),
        "availability_caveat": (
            "Index Last-Modified and this one cycle's local index receipts do not "
            "establish first-public forecast availability. Range byte sizes are "
            "selected from indexes; no GRIB field bytes were downloaded."
        ),
        "rows": rows,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    quality.atomic_write_json(args.output.resolve(), result)
    print(json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False))
    return 0 if len(rows) == expected else 2


if __name__ == "__main__":
    raise SystemExit(main())
