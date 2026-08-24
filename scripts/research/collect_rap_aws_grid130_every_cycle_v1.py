"""Collect compact RAP Grid-130 station trajectories from audited AWS routes."""

from __future__ import annotations

import argparse
import gzip
import json
import math
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import collect_gefs_operational_every_cycle_v1 as network  # noqa: E402
import collect_noaa_native_feature_comparators as decoder  # noqa: E402
import intraday_data_quality as quality  # noqa: E402
import noaa_backfill_resume as resume  # noqa: E402
import rap_text_index  # noqa: E402


DEFAULT_CONFIG = ROOT / "configs/rap_aws_grid130_every_cycle_v1.json"
DEFAULT_STATIONS = ROOT / "configs/geographic_rich_native_transfer_v1.json"
DEFAULT_INVENTORY = (
    ROOT / "data/raw/intraday_data_foundation_v1/"
    "rap_inventory_grid130_v1"
)
DEFAULT_OUTPUT = (
    ROOT / "data/raw/intraday_data_foundation_v1/rap_aws_grid130"
)
SCHEMA_VERSION = 1
TERMINAL_LOCK = threading.Lock()
ECCODES_LOCK = threading.Lock()


class CollectionFailure(RuntimeError):
    def __init__(self, status: str, reason: str):
        super().__init__(reason)
        self.status = status
        self.reason = reason


def parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamp lacks UTC offset")
    return parsed.astimezone(timezone.utc)


def deterministic_gzip(payload: bytes) -> bytes:
    return gzip.compress(payload, compresslevel=9, mtime=0)


def read_gzip_json(path: Path) -> Any:
    return json.loads(gzip.decompress(path.read_bytes()).decode("ascii"))


def inventory_cycles(
    inventory_dir: Path, inventory_summary: Path | None = None
) -> list[dict[str, Any]]:
    """Return the AWS-route cycle plans from the Grid-130 inventory.

    Without ``inventory_summary`` this validates the historical single-lineage
    ``summary.json``.  With a validated V2 inventory summary
    (``RAP_INVENTORY_SUMMARY_V2.json``) it validates each month by its exact
    stored file hash and producer, which correctly accommodates the two real
    producers (original probe + tolerant completion) without conflating them.
    """
    rows: list[dict[str, Any]] = []
    if inventory_summary is not None:
        v2 = quality.load_json(inventory_summary)
        v2_months = {rec["month"]: rec for rec in v2["months"]}
        for path in sorted((inventory_dir / "months").glob("*.json.gz")):
            month_name = path.name[:6]
            rec = v2_months.get(month_name)
            if rec is None:
                raise ValueError(
                    f"month {month_name} absent from V2 inventory summary"
                )
            if quality.bytes_sha256(path.read_bytes()) != rec["file_sha256"]:
                raise ValueError(
                    f"month {month_name} on-disk hash != V2 summary"
                )
            month = read_gzip_json(path)
            rows.extend(
                row
                for row in month["cycle_plan"]
                if row["acquisition_route"] == "aws_text_index_range"
            )
    else:
        summary = quality.load_json(inventory_dir / "summary.json")
        if summary["status"] not in {"complete", "complete_with_source_gaps"}:
            raise ValueError("RAP route inventory is not terminal")
        for path in sorted((inventory_dir / "months").glob("*.json.gz")):
            month = read_gzip_json(path)
            if month["lineage"] != summary["lineage"]:
                raise ValueError(f"RAP inventory lineage mismatch: {path}")
            rows.extend(
                row
                for row in month["cycle_plan"]
                if row["acquisition_route"] == "aws_text_index_range"
            )
    identities = [row["cycle_utc"] for row in rows]
    if len(identities) != len(set(identities)):
        raise ValueError("RAP inventory contains duplicate AWS cycles")
    return sorted(rows, key=lambda row: row["cycle_utc"])


def source_urls(
    config: dict[str, Any], index_object_key: str
) -> tuple[str, str]:
    base = str(config["source"]["base_url"]).rstrip("/")
    index_url = f"{base}/{index_object_key}"
    return index_url, index_url.removesuffix(".idx")


def embedded_identity(
    payload: bytes, cycle: datetime, forecast_hour: int
) -> dict[str, Any]:
    handle = None
    try:
        import eccodes

        handle = eccodes.codes_new_from_message(payload)
        value = {
            "short_name": str(eccodes.codes_get(handle, "shortName")),
            "type_of_level": str(
                eccodes.codes_get(handle, "typeOfLevel")
            ),
            "level": int(eccodes.codes_get(handle, "level")),
            "data_date": int(eccodes.codes_get(handle, "dataDate")),
            "data_time": int(eccodes.codes_get(handle, "dataTime")),
            "forecast_step_hours": int(eccodes.codes_get(handle, "step")),
            "grid_type": str(eccodes.codes_get(handle, "gridType")),
            "grid_ni": int(eccodes.codes_get(handle, "Ni")),
            "grid_nj": int(eccodes.codes_get(handle, "Nj")),
        }
        if (
            value["short_name"] != "2t"
            or value["type_of_level"] != "heightAboveGround"
            or value["level"] != 2
            or value["data_date"] != int(cycle.strftime("%Y%m%d"))
            or value["data_time"] != cycle.hour * 100
            or value["forecast_step_hours"] != forecast_hour
            or (value["grid_ni"], value["grid_nj"]) != (451, 337)
        ):
            raise CollectionFailure(
                "source_identity_invalid",
                "embedded_grib_identity_mismatch",
            )
        return value
    except CollectionFailure:
        raise
    except Exception as exc:
        raise CollectionFailure(
            "decode_failed", f"eccodes_identity_failed:{type(exc).__name__}"
        ) from exc
    finally:
        if handle is not None:
            eccodes.codes_release(handle)


def collect_lead(
    config: dict[str, Any],
    stations: dict[str, Any],
    cycle: datetime,
    forecast_hour: int,
    index_row: dict[str, Any],
) -> dict[str, Any]:
    index_url, grib_url = source_urls(
        config, str(index_row["index_object_key"])
    )
    try:
        index = network.fetch_index(config, index_url)
        if (
            index.etag.strip('"') != str(index_row["source_etag"])
            or index.content_length
            != int(index_row["index_object_bytes"])
            or parse_utc(index.last_modified_utc)
            != parse_utc(index_row["source_last_modified_utc"])
        ):
            raise CollectionFailure(
                "source_identity_invalid",
                "index_identity_changed_since_route_inventory",
            )
        selected = rap_text_index.select_tmp2m(
            index.payload, cycle, forecast_hour
        )
        range_record = network.IndexRecord(
            line=selected.line,
            start=selected.start,
            end=selected.end,
        )
        grib = network.fetch_range(config, grib_url, range_record)
        with ECCODES_LOCK:
            identity = embedded_identity(
                grib.payload, cycle, forecast_hour
            )
            values = decoder.decode_tmp2m_stations(
                grib.payload, stations
            )
    except network.CollectionFailure as exc:
        if exc.status == "source_not_listed":
            raise CollectionFailure(
                "source_request_failed",
                f"inventory_listed_object_unavailable:{exc.reason}",
            ) from exc
        raise CollectionFailure(exc.status, exc.reason) from exc
    except rap_text_index.TextIndexError as exc:
        raise CollectionFailure(
            "index_selection_failed", str(exc)
        ) from exc
    except decoder.DecodeError as exc:
        raise CollectionFailure("decode_failed", str(exc)) from exc

    for station, row in values.items():
        fahrenheit = float(row["temperature_2m_f"])
        if not math.isfinite(fahrenheit):
            raise CollectionFailure(
                "decode_failed", f"invalid_station_value:{station}"
            )
        row["temperature_2m_kelvin"] = round(
            (fahrenheit - 32.0) * 5.0 / 9.0 + 273.15, 4
        )
    return {
        "forecast_hour": forecast_hour,
        "station_values": values,
        "embedded_grib_identity": identity,
        "source_lineage": {
            "index_url": index.url,
            "index_etag": index.etag,
            "index_last_modified_utc": index.last_modified_utc,
            "index_content_length": index.content_length,
            "index_payload_sha256": index.payload_sha256,
            "index_accessed_at_utc": index.accessed_at_utc,
            "selected_index_line": selected.line,
            "grib_url": grib.url,
            "grib_etag": grib.etag,
            "grib_last_modified_utc": grib.last_modified_utc,
            "grib_object_length": grib.object_length,
            "grib_byte_range": grib.byte_range,
            "grib_content_range": grib.content_range,
            "grib_range_payload_sha256": grib.payload_sha256,
            "grib_accessed_at_utc": grib.accessed_at_utc,
        },
    }


def terminal_base(
    config: dict[str, Any],
    stations: dict[str, Any],
    cycle: datetime,
    status: str,
    reason: str,
) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "collection_id": config["collection_id"],
        "config_canonical_sha256": quality.object_sha256(config),
        "station_catalog_canonical_sha256": quality.object_sha256(
            stations
        ),
        "collector_sha256": quality.file_sha256(Path(__file__)),
        "recorded_at_utc": quality.iso_utc(quality.utc_now()),
        "model_key": config["source"]["model_key"],
        "model_cycle_utc": quality.iso_utc(cycle),
        "status": status,
        "missing_reason": reason,
    }


def collect_cycle(
    config: dict[str, Any],
    stations: dict[str, Any],
    output_dir: Path,
    plan: dict[str, Any],
) -> dict[str, Any]:
    cycle = parse_utc(plan["cycle_utc"])
    forecast_hours = [
        int(value) for value in plan["expected_forecast_hours"]
    ]
    indices = {
        int(row["forecast_hour"]): row for row in plan["aws_indices"]
    }
    if set(indices) != set(forecast_hours):
        return terminal_base(
            config,
            stations,
            cycle,
            "source_not_listed",
            "inventory_exact_lead_set_missing",
        )
    try:
        leads: list[dict[str, Any]] = []
        workers = min(
            int(config["network"]["lead_worker_count"]),
            len(forecast_hours),
        )
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {
                executor.submit(
                    collect_lead,
                    config,
                    stations,
                    cycle,
                    forecast_hour,
                    indices[forecast_hour],
                ): forecast_hour
                for forecast_hour in forecast_hours
            }
            for future in as_completed(futures):
                forecast_hour = futures[future]
                try:
                    leads.append(future.result())
                except CollectionFailure as exc:
                    raise CollectionFailure(
                        exc.status,
                        f"f{forecast_hour:03d}:{exc.reason}",
                    ) from exc
        leads.sort(key=lambda row: row["forecast_hour"])
        station_rows = []
        for station in sorted(stations):
            station_rows.append(
                {
                    "station": station,
                    "station_lat": float(stations[station]["lat"]),
                    "station_lon": float(stations[station]["lon"]),
                    "temperature_2m_f": [
                        row["station_values"][station][
                            "temperature_2m_f"
                        ]
                        for row in leads
                    ],
                    "temperature_2m_kelvin": [
                        row["station_values"][station][
                            "temperature_2m_kelvin"
                        ]
                        for row in leads
                    ],
                    "grid_lat": [
                        row["station_values"][station]["grid_lat"]
                        for row in leads
                    ],
                    "grid_lon": [
                        row["station_values"][station]["grid_lon"]
                        for row in leads
                    ],
                }
            )
        record = {
            "schema_version": SCHEMA_VERSION,
            "collection_id": config["collection_id"],
            "config_canonical_sha256": quality.object_sha256(config),
            "station_catalog_canonical_sha256": quality.object_sha256(
                stations
            ),
            "collector_sha256": quality.file_sha256(Path(__file__)),
            "model_key": config["source"]["model_key"],
            "model_cycle_utc": quality.iso_utc(cycle),
            "forecast_hours": forecast_hours,
            "forecast_valid_times_utc": [
                quality.iso_utc(cycle + timedelta(hours=value))
                for value in forecast_hours
            ],
            "source_archive": config["source"]["archive"],
            "source_product": config["source"]["product"],
            "source_grid": config["source"]["grid"],
            "source_timestamp_interpretation": config["source"][
                "timestamp_interpretation"
            ],
            "availability_certification": config["source"][
                "availability_certification"
            ],
            "source_lineage": [
                {
                    "forecast_hour": row["forecast_hour"],
                    "embedded_grib_identity": row[
                        "embedded_grib_identity"
                    ],
                    **row["source_lineage"],
                }
                for row in leads
            ],
            "stations": station_rows,
        }
        quality.reject_forbidden_tokens(
            record,
            config["quality_contract"]["forbidden_missing_tokens"],
        )
        serialized = quality.canonical_json_bytes(record)
        compressed = deterministic_gzip(serialized)
        maximum_bytes = int(
            config["quality_contract"]["max_compressed_run_bytes"]
        )
        if len(compressed) > maximum_bytes:
            raise CollectionFailure(
                "source_payload_invalid", "compressed_run_exceeds_storage_cap"
            )
        digest = quality.bytes_sha256(serialized)
        relative = (
            Path("runs")
            / cycle.strftime("%Y/%m/%d")
            / f"rap_{cycle:%Y%m%d%H}.{digest}.json.gz"
        )
        quality.atomic_write_bytes(output_dir / relative, compressed)
        terminal = terminal_base(
            config, stations, cycle, "ok", ""
        )
        terminal.update(
            {
                "forecast_length": len(forecast_hours),
                "station_count": len(station_rows),
                "stored_object_path": relative.as_posix(),
                "stored_object_bytes": len(compressed),
                "stored_object_sha256": quality.bytes_sha256(compressed),
                "run_record_sha256": digest,
            }
        )
        return terminal
    except CollectionFailure as exc:
        return terminal_base(
            config, stations, cycle, exc.status, exc.reason
        )


def validate_config(
    config: dict[str, Any], stations: dict[str, Any]
) -> None:
    quality.validate_config_missing_tokens(config)
    if config["source"]["product"] != "awp130pgrb":
        raise ValueError("RAP collector must use decodable Grid 130")
    if len(stations) != 20:
        raise ValueError("RAP collector requires the frozen 20 stations")


def lineage_tuple(
    config: dict[str, Any], stations: dict[str, Any]
) -> tuple[str, str, str]:
    return (
        quality.object_sha256(config),
        quality.object_sha256(stations),
        quality.file_sha256(Path(__file__)),
    )


def load_terminal(
    path: Path,
    config: dict[str, Any],
    stations: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    values: dict[str, dict[str, Any]] = {}
    if not path.exists():
        return values
    expected = lineage_tuple(config, stations)
    permanent = set(
        config["quality_contract"]["permanent_terminal_statuses"]
    )
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            observed = (
                row.get("config_canonical_sha256"),
                row.get("station_catalog_canonical_sha256"),
                row.get("collector_sha256"),
            )
            if observed != expected:
                continue
            cycle = str(row.get("model_cycle_utc") or "")
            if row.get("status") in permanent:
                if resume.stored_artifact_matches(row, path.parent):
                    values[cycle] = row
                else:
                    values.pop(cycle, None)
            else:
                values.pop(cycle, None)
    return values


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument(
        "--station-catalog", type=Path, default=DEFAULT_STATIONS
    )
    parser.add_argument(
        "--inventory-dir", type=Path, default=DEFAULT_INVENTORY
    )
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--inventory-summary", type=Path)
    parser.add_argument("--cycle")
    parser.add_argument("--max-cycles", type=int)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = quality.load_json(args.config.resolve())
    stations = quality.load_json(
        args.station_catalog.resolve()
    )["stations"]
    validate_config(config, stations)
    plans = inventory_cycles(
        args.inventory_dir.resolve(),
        args.inventory_summary.resolve() if args.inventory_summary else None,
    )
    if args.cycle:
        cycle = quality.iso_utc(parse_utc(args.cycle))
        plans = [row for row in plans if row["cycle_utc"] == cycle]
        if len(plans) != 1:
            raise ValueError("requested cycle is not an AWS inventory route")
    if args.max_cycles is not None:
        plans = plans[: args.max_cycles]

    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    terminal_path = output_dir / "terminal.jsonl"
    completed = load_terminal(
        terminal_path, config, stations
    )
    pending_plans = [
        row for row in plans if row["cycle_utc"] not in completed
    ]
    workers = int(config["network"]["cycle_worker_count"])
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {
            executor.submit(
                collect_cycle, config, stations, output_dir, plan
            ): plan["cycle_utc"]
            for plan in pending_plans
        }
        for position, future in enumerate(
            as_completed(futures), start=1
        ):
            row = future.result()
            quality.reject_forbidden_tokens(
                row,
                config["quality_contract"]["forbidden_missing_tokens"],
            )
            with TERMINAL_LOCK:
                quality.append_jsonl(terminal_path, [row])
            print(
                f"{position}/{len(pending_plans)} "
                f"{row['model_cycle_utc']} {row['status']}",
                flush=True,
            )
    completed = load_terminal(terminal_path, config, stations)
    counts: dict[str, int] = {}
    for row in completed.values():
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    pending = [
        row["cycle_utc"]
        for row in plans
        if row["cycle_utc"] not in completed
    ]
    progress = {
        "schema_version": SCHEMA_VERSION,
        "collection_id": config["collection_id"],
        "generated_at_utc": quality.iso_utc(quality.utc_now()),
        "selected_cycle_count": len(plans),
        "terminal_cycle_count": len(completed),
        "terminal_status_counts": counts,
        "pending_cycle_count": len(pending),
        "pending_cycles_utc": pending,
        "coverage_complete": not pending,
    }
    quality.atomic_write_json(output_dir / "progress.json", progress)
    print(json.dumps(progress, sort_keys=True))
    return 0 if progress["coverage_complete"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
