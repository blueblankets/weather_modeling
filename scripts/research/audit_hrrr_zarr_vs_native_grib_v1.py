"""Audit compact HRRR-Zarr station values against NOAA-native GRIB.

This is an admission test for the every-cycle Zarr backfill. It reuses the
locked NOAA byte-range downloader and cfgrib station decoder, then compares
the same cycle, lead, and nearest model-grid point for every frozen station.
"""

from __future__ import annotations

import argparse
import gzip
import json
import math
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import requests


ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import collect_hrrr_zarr_every_cycle_v1 as zarr_collector  # noqa: E402
import collect_noaa_native_feature_comparators as comparator  # noqa: E402
import collect_noaa_native_geographic_v2 as native  # noqa: E402
import intraday_data_quality as quality  # noqa: E402


DEFAULT_CONFIG = ROOT / "configs/hrrr_zarr_every_cycle_v1.json"
DEFAULT_GRID = ROOT / "configs/hrrr_zarr_grid_map_v1.json"
DEFAULT_STATIONS = ROOT / "configs/geographic_rich_native_transfer_v1.json"
DEFAULT_OUTPUT = (
    ROOT
    / "reports/research/intraday_data_foundation_v1"
    / "hrrr_zarr_vs_native_grib_v1.json"
)


def load_run(path: Path) -> dict[str, Any]:
    with gzip.open(path, "rb") as handle:
        document = json.loads(handle.read())
    if document.get("collection_id") != "hrrr_zarr_every_cycle_v1":
        raise ValueError(f"unexpected collection in {path}")
    return document


def run_path(root: Path, cycle: datetime) -> Path:
    parent = root / "runs" / cycle.strftime("%Y/%m/%d")
    matches = sorted(parent.glob(f"{cycle:%Y%m%dT%H%MZ}.*.json.gz"))
    if len(matches) != 1:
        raise ValueError(
            f"expected one Zarr record for {quality.iso_utc(cycle)}, "
            f"found {len(matches)}"
        )
    return matches[0]


def compare_lead(
    run: dict[str, Any],
    lead: int,
    stations: dict[str, dict[str, Any]],
    session: requests.Session,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    cycle = zarr_collector.parse_utc(str(run["model_cycle_utc"]))
    forecast_hours = [int(value) for value in run["forecast_hours"]]
    if lead not in forecast_hours:
        raise ValueError(
            f"lead {lead} absent from {quality.iso_utc(cycle)} Zarr record"
        )
    position = forecast_hours.index(lead)
    downloaded = native.download_slice(
        "hrrr_conus", cycle, lead, session=session
    )
    decoded = comparator.decode_tmp2m_stations(
        downloaded["payload"], stations
    )
    zarr_stations = {
        str(row["station"]): row for row in run["stations"]
    }
    rows: list[dict[str, Any]] = []
    for station in sorted(stations):
        zarr_row = zarr_stations[station]
        native_row = decoded[station]
        zarr_f = float(zarr_row["temperature_2m_f"][position])
        native_f = float(native_row["temperature_2m_f"])
        rows.append(
            {
                "model_cycle_utc": quality.iso_utc(cycle),
                "forecast_hour": lead,
                "station": station,
                "zarr_dtype": run["source_dtype"],
                "zarr_temperature_2m_f": zarr_f,
                "native_temperature_2m_f": native_f,
                "signed_difference_f": round(zarr_f - native_f, 6),
                "absolute_difference_f": round(abs(zarr_f - native_f), 6),
                "zarr_grid_lat": float(zarr_row["grid_lat"]),
                "zarr_grid_lon": float(zarr_row["grid_lon"]),
                "native_grid_lat": float(native_row["grid_lat"]),
                "native_grid_lon": float(native_row["grid_lon"]),
                "grid_lat_absolute_difference": round(
                    abs(
                        float(zarr_row["grid_lat"])
                        - float(native_row["grid_lat"])
                    ),
                    8,
                ),
                "grid_lon_absolute_difference": round(
                    abs(
                        float(zarr_row["grid_lon"])
                        - float(native_row["grid_lon"])
                    ),
                    8,
                ),
            }
        )
    lineage = {
        key: (
            quality.iso_utc(value)
            if isinstance(value, datetime)
            else value
        )
        for key, value in downloaded.items()
        if key != "payload"
    }
    return rows, lineage


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    if not rows:
        raise ValueError("comparison produced no rows")
    by_dtype: dict[str, list[float]] = {}
    for row in rows:
        by_dtype.setdefault(str(row["zarr_dtype"]), []).append(
            float(row["absolute_difference_f"])
        )
    dtype_limits_f = {"<f2": 0.3, "<f4": 0.01}
    dtype_summaries: dict[str, Any] = {}
    for dtype, values in sorted(by_dtype.items()):
        limit = dtype_limits_f[dtype]
        dtype_summaries[dtype] = {
            "comparison_count": len(values),
            "mean_absolute_difference_f": round(
                sum(values) / len(values), 8
            ),
            "max_absolute_difference_f": max(values),
            "acceptance_limit_f": limit,
            "passes_temperature_gate": max(values) <= limit,
        }
    grid_max = max(
        max(
            float(row["grid_lat_absolute_difference"]),
            float(row["grid_lon_absolute_difference"]),
        )
        for row in rows
    )
    return {
        "comparison_count": len(rows),
        "cycle_count": len(
            {str(row["model_cycle_utc"]) for row in rows}
        ),
        "station_count": len({str(row["station"]) for row in rows}),
        "dtype_summaries": dtype_summaries,
        "max_grid_coordinate_absolute_difference_degrees": grid_max,
        "grid_coordinate_acceptance_limit_degrees": 0.000001,
        "passes_grid_gate": grid_max <= 0.000001,
        "passes_all_gates": (
            grid_max <= 0.000001
            and all(
                row["passes_temperature_gate"]
                for row in dtype_summaries.values()
            )
        ),
    }


def parse_cycle_spec(value: str) -> tuple[datetime, list[int]]:
    cycle_text, separator, leads_text = value.partition("=")
    if not separator:
        raise argparse.ArgumentTypeError(
            "cycle spec must be ISO_CYCLE=lead,lead"
        )
    cycle = zarr_collector.parse_utc(cycle_text)
    try:
        leads = [int(item) for item in leads_text.split(",") if item]
    except ValueError as exc:
        raise argparse.ArgumentTypeError("lead is not an integer") from exc
    if not leads or any(lead < 0 for lead in leads):
        raise argparse.ArgumentTypeError("cycle spec has invalid leads")
    return cycle, leads


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--grid-map", type=Path, default=DEFAULT_GRID)
    parser.add_argument(
        "--station-catalog", type=Path, default=DEFAULT_STATIONS
    )
    parser.add_argument("--zarr-root", type=Path, required=True)
    parser.add_argument(
        "--cycle",
        action="append",
        type=parse_cycle_spec,
        required=True,
        help="ISO_CYCLE=lead,lead; repeat for multiple cycles",
    )
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = quality.load_json(args.config.resolve())
    grid_map = quality.load_json(args.grid_map.resolve())
    stations = quality.load_json(args.station_catalog.resolve())["stations"]
    expected = set(grid_map["stations"])
    if expected != set(stations):
        raise ValueError("grid map and station catalog differ")
    rows: list[dict[str, Any]] = []
    native_lineage: list[dict[str, Any]] = []
    with requests.Session() as session:
        for cycle, leads in args.cycle:
            run = load_run(run_path(args.zarr_root.resolve(), cycle))
            if (
                run["config_canonical_sha256"]
                != quality.object_sha256(config)
                or run["grid_map_canonical_sha256"]
                != quality.object_sha256(grid_map)
            ):
                raise ValueError("Zarr run lineage does not match audit inputs")
            for lead in leads:
                compared, lineage = compare_lead(
                    run, lead, stations, session
                )
                rows.extend(compared)
                native_lineage.append(lineage)
    summary = summarize(rows)
    report = {
        "schema_version": 1,
        "audit_id": "hrrr_zarr_vs_native_grib_v1",
        "generated_at_utc": quality.iso_utc(quality.utc_now()),
        "config_canonical_sha256": quality.object_sha256(config),
        "grid_map_canonical_sha256": quality.object_sha256(grid_map),
        "audit_script_sha256": quality.file_sha256(Path(__file__).resolve()),
        "method": (
            "Same HRRR model cycle, forecast lead, and nearest frozen "
            "station grid point; NOAA-native TMP:2m GRIB byte range."
        ),
        "summary": summary,
        "comparisons": rows,
        "native_source_lineage": native_lineage,
    }
    quality.reject_forbidden_tokens(
        report, config["quality_contract"]["forbidden_missing_tokens"]
    )
    quality.atomic_write_json(args.output.resolve(), report)
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0 if summary["passes_all_gates"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
