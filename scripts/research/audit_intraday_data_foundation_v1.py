"""Generate a machine-readable audit of current versus required intraday data."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import intraday_data_quality as quality  # noqa: E402


DEFAULT_CONFIG = ROOT / "configs/intraday_data_foundation_v1.json"
DEFAULT_REPORT_DIR = (
    ROOT / "reports/research/intraday_data_foundation_v1"
)
DEFAULT_CLOUD_SNAPSHOT = DEFAULT_REPORT_DIR / "cloud_snapshot.json"
SCHEMA_VERSION = 1


def count_lines(path: Path) -> int:
    count = 0
    last = b""
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            count += chunk.count(b"\n")
            last = chunk[-1:] if chunk else last
    if path.stat().st_size and last != b"\n":
        count += 1
    return count


def csv_header(path: Path) -> list[str]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return next(csv.reader(handle), [])


def file_inventory(
    dataset: str,
    paths: list[Path],
    *,
    exact_rows: bool,
    hash_files: bool,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for path in sorted(paths):
        if not path.is_file():
            continue
        header: list[str] = []
        read_error = ""
        try:
            if path.suffix.lower() == ".csv":
                header = csv_header(path)
        except (OSError, UnicodeError, csv.Error) as exc:
            read_error = f"{type(exc).__name__}:{str(exc)[:300]}"
        line_count = count_lines(path) if exact_rows else None
        rows.append(
            {
                "dataset": dataset,
                "relative_path": path.relative_to(ROOT).as_posix(),
                "bytes": path.stat().st_size,
                "exact_line_count": line_count,
                "exact_data_row_count": (
                    max(line_count - 1, 0)
                    if line_count is not None and header
                    else None
                ),
                "columns": header,
                "sha256": quality.file_sha256(path) if hash_files else None,
                "hash_status": "computed" if hash_files else "not_computed",
                "read_error": read_error,
            }
        )
    return rows


def path_list(pattern: str) -> list[Path]:
    return list(ROOT.glob(pattern))


def summarize_inventory(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "file_count": len(rows),
        "bytes": sum(int(row["bytes"]) for row in rows),
        "exact_data_rows": (
            sum(int(row["exact_data_row_count"]) for row in rows)
            if rows
            and all(row["exact_data_row_count"] is not None for row in rows)
            else None
        ),
        "all_headers_readable": bool(rows)
        and all(not row["read_error"] for row in rows),
        "header_variants": sorted(
            {
                ",".join(str(value) for value in row["columns"])
                for row in rows
                if row["columns"]
            }
        ),
    }


def required_matrix(
    inventory: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    def present(name: str) -> bool:
        return inventory.get(name, {}).get("file_count", 0) > 0

    return [
        {
            "requirement": "Exact Kalshi contract rules and settlement station",
            "priority": "required",
            "current_status": "partial",
            "current_evidence": "Locked v2 station/rule regex catalog for 20 stations",
            "quality_gap": "No immutable historical rule-document archive by contract",
            "collection_action": "Archive rule documents and API metadata with hashes",
        },
        {
            "requirement": "Kalshi one-minute historical BBO candles",
            "priority": "required",
            "current_status": "available_legacy"
            if present("kalshi_merged_1min")
            else "missing",
            "current_evidence": (
                f"{inventory.get('kalshi_merged_1min', {}).get('file_count', 0)} "
                "merged city files"
            ),
            "quality_gap": "Legacy merged files mix market and approximate weather data",
            "collection_action": "Retain market-only canonical candles and exact lineage",
        },
        {
            "requirement": "Prospective Kalshi L2 snapshots, deltas, trades, sequence",
            "priority": "required_for_execution",
            "current_status": "insufficient_sample"
            if present("market_making_live")
            else "missing",
            "current_evidence": "Small July 2026 experiments only",
            "quality_gap": "No continuous multi-city history or reliable queue position",
            "collection_action": "Run continuous authenticated WebSocket collector",
        },
        {
            "requirement": "NOAA-native HRRR complete trajectories",
            "priority": "required",
            "current_status": "collecting",
            "current_evidence": "Geographic v2 cloud collector, 20 stations",
            "quality_gap": "Current job must finish and retry transient source gaps",
            "collection_action": "Complete v2 and source-identity recheck",
        },
        {
            "requirement": "NOAA-native GFS complete trajectories",
            "priority": "required",
            "current_status": "collecting",
            "current_evidence": "Geographic v2 cloud collector, 20 stations",
            "quality_gap": "Current job must finish and retry transient source gaps",
            "collection_action": "Complete v2 and source-identity recheck",
        },
        {
            "requirement": "Every hourly HRRR issuance for intraday decisions",
            "priority": "required",
            "current_status": "missing",
            "current_evidence": "Current v2 retains extended 00/06/12/18 cycles only",
            "quality_gap": "Cannot reconstruct every hourly intraday forecast update",
            "collection_action": "Add hourly-cycle station trajectory collector",
        },
        {
            "requirement": "Timestamp-native NBM deterministic temperature",
            "priority": "required_baseline",
            "current_status": "collected_pending_recheck",
            "current_evidence": "KATL/KDEN/KLAX 2023-02 through 2024-01 sampled panel",
            "quality_gap": "Transient HRRR comparator HEAD 503s block the all-or-nothing recheck",
            "collection_action": "Resume checkpoint and rerun source recheck",
        },
        {
            "requirement": "GEFS or EPS ensemble members",
            "priority": "required_for_member_reweighting",
            "current_status": "missing",
            "current_evidence": "No canonical member-level panel",
            "quality_gap": "Cannot estimate member threshold probabilities",
            "collection_action": "Collect GEFS members after compact baseline",
        },
        {
            "requirement": "NCEI ASOS one-minute Page 1 and Page 2 raw data",
            "priority": "required",
            "current_status": "legacy_temperature_only"
            if present("legacy_asos_1min")
            else "missing",
            "current_evidence": "Six-month IEM-derived valid_utc,tmpf files",
            "quality_gap": "No raw Page 1/2 evidence, receipt time, dew point, wind, pressure",
            "collection_action": "Run new NCEI bronze collector for 2018-2026",
        },
        {
            "requirement": "Five-minute and full hourly METAR reports",
            "priority": "required",
            "current_status": "missing",
            "current_evidence": "No canonical raw METAR archive",
            "quality_gap": "Cannot model reporting precision or exact public message state",
            "collection_action": "Add METAR bronze collector and parser",
        },
        {
            "requirement": "NWS CLI and NOAA LCD settlement labels",
            "priority": "required",
            "current_status": "partial"
            if present("acis_daily")
            else "missing",
            "current_evidence": "ACIS daily files plus limited native LCD panels",
            "quality_gap": "No complete immutable CLI occurrence-time archive",
            "collection_action": "Collect CLI/LCD evidence and retain revisions",
        },
        {
            "requirement": "NOAA HOMR station metadata history",
            "priority": "required",
            "current_status": "missing",
            "current_evidence": "Static coordinates in configuration only",
            "quality_gap": "Equipment and station moves are not represented",
            "collection_action": "Collect HOMR station histories",
        },
        {
            "requirement": "Nearby station observations and gradients",
            "priority": "required_for_spatial_nowcast",
            "current_status": "missing",
            "current_evidence": "Settlement stations only",
            "quality_gap": "No upwind or coast-to-inland propagation features",
            "collection_action": "Freeze nearby-station graph, then collect ASOS/MADIS",
        },
        {
            "requirement": "GOES cloud and burnoff evidence",
            "priority": "required_for_coastal_nowcast",
            "current_status": "missing",
            "current_evidence": "No GOES source objects found locally",
            "quality_gap": "No observed cloud fraction, edge motion, or burnoff timing",
            "collection_action": "Collect cropped source arrays and derived features",
        },
        {
            "requirement": "PORTS/NDBC coastal observations",
            "priority": "required_for_lax",
            "current_status": "missing",
            "current_evidence": "No LAX coastal source archive",
            "quality_gap": "Marine push and coastal SST are unobserved",
            "collection_action": "Collect configured buoy/PORTS stations with lineage",
        },
        {
            "requirement": "Lake Michigan surface temperature",
            "priority": "required_for_chicago",
            "current_status": "available"
            if present("kord_lake_temperature")
            else "missing",
            "current_evidence": "Hourly/daily KORD lake files and source registers",
            "quality_gap": "Must verify station mapping is KMDW for current contracts",
            "collection_action": "Retain as contextual data; audit settlement mapping",
        },
        {
            "requirement": "Unified bronze/silver/gold point-in-time architecture",
            "priority": "required",
            "current_status": "partial",
            "current_evidence": "Strong lineage in native NOAA collectors",
            "quality_gap": "Observation, satellite, labels, and market sources are not unified",
            "collection_action": "Apply shared quality contract to every new collector",
        },
    ]


def markdown_report(
    generated: str,
    inventory: dict[str, dict[str, Any]],
    matrix: list[dict[str, Any]],
    cloud: dict[str, Any],
) -> str:
    total_bytes = sum(item["bytes"] for item in inventory.values())
    lines = [
        "# Intraday Data Foundation V1 Audit",
        "",
        f"Generated: `{generated}`",
        "",
        "## Decision",
        "",
        "The repository has a useful forecast and market research base, but it "
        "does not yet contain the complete causal intraday stack. Existing "
        "HRRR/GFS collection must be preserved. Missing observation, model-"
        "issuance, satellite, spatial, and execution sources require separate "
        "immutable bronze collectors.",
        "",
        "No missing value may be encoded as `N/A`, zero, a substituted station, "
        "or a later revision. Missingness is represented by an empty nullable "
        "field plus a required machine-readable reason code.",
        "",
        "## Local Inventory",
        "",
        "| Dataset | Files | Bytes | Exact rows | Header readable |",
        "|---|---:|---:|---:|---|",
    ]
    for name, item in sorted(inventory.items()):
        exact = (
            str(item["exact_data_rows"])
            if item["exact_data_rows"] is not None
            else "not scanned"
        )
        lines.append(
            f"| {name} | {item['file_count']} | {item['bytes']} | "
            f"{exact} | {item['all_headers_readable']} |"
        )
    lines.extend(
        [
            "",
            f"Total inventoried bytes: `{total_bytes}`.",
            "",
            "## Cloud Inventory",
            "",
            f"Snapshot: `{cloud['observed_at_utc']}`.",
            "",
            "| Collection | VM state | Coverage | Quality state | Cloud bytes |",
            "|---|---|---|---|---:|",
            (
                "| geographic_hr_rich_native_v2 | "
                f"{cloud['geographic_v2']['vm_status']} | "
                f"{cloud['geographic_v2']['jobs_completed']} / "
                f"{cloud['geographic_v2']['jobs_total']} source jobs | "
                f"{cloud['geographic_v2']['quality_state']} | "
                f"{cloud['geographic_v2']['checkpoint_bytes']} |"
            ),
            (
                "| nbm_native_feature_v1 | "
                f"{cloud['nbm_v1']['vm_status']} | "
                f"{cloud['nbm_v1']['nbm_rows']} NBM rows; "
                f"{cloud['nbm_v1']['comparator_rows']} comparator rows | "
                f"{cloud['nbm_v1']['quality_state']} | "
                f"{cloud['nbm_v1']['checkpoint_bytes']} |"
            ),
            (
                "| ncei_asos_v1 | "
                f"{cloud['ncei_asos_v1']['vm_status']} | "
                f"{cloud['ncei_asos_v1']['source_records_processed']} / "
                f"{cloud['ncei_asos_v1']['expected_source_objects']} source "
                "objects | "
                f"{cloud['ncei_asos_v1']['quality_state']} | "
                f"{cloud['ncei_asos_v1']['local_state_bytes_approx']} |"
            ),
            "",
            "## Requirements Matrix",
            "",
            "| Requirement | Status | Current evidence | Quality gap | Action |",
            "|---|---|---|---|---|",
        ]
    )
    for row in matrix:
        lines.append(
            f"| {row['requirement']} | {row['current_status']} | "
            f"{row['current_evidence']} | {row['quality_gap']} | "
            f"{row['collection_action']} |"
        )
    lines.extend(
        [
            "",
            "## Acceptance Contract",
            "",
            "1. Preserve immutable raw source evidence and SHA-256.",
            "2. Preserve source valid, issue, available, ingest, and revision times separately.",
            "3. Require exact station identifiers; never substitute another station.",
            "4. Keep every failure and exclusion with a reason code.",
            "5. Recheck source identity before evaluation.",
            "6. Fail closed on schema drift, duplicate keys, changed source identity, or incomplete local-day trajectories.",
            "7. Keep weather-model development separate from Kalshi market validation.",
            "8. Split all model validation by complete event dates, never random intraday rows.",
            "",
            "## Collection Order",
            "",
            "1. Finish and recheck geographic HRRR/GFS v2.",
            "2. Retry the completed NBM panel's single transient source recheck.",
            "3. Backfill NCEI ASOS Page 1, Page 2, and five-minute raw station files.",
            "4. Add every-hour HRRR intraday cycles and canonical METAR messages.",
            "5. Add nearby stations and LAX PORTS/NDBC.",
            "6. Add compact GOES cloud/burnoff evidence.",
            "7. Add GEFS members only after the compact causal baseline is frozen.",
            "8. Run continuous Kalshi L2 collection prospectively.",
            "",
        ]
    )
    return "\n".join(lines)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--report-dir", type=Path, default=DEFAULT_REPORT_DIR)
    parser.add_argument(
        "--cloud-snapshot", type=Path, default=DEFAULT_CLOUD_SNAPSHOT
    )
    parser.add_argument(
        "--exact-large-row-counts",
        action="store_true",
        help="Scan the 4+ GB merged candle corpus for exact newline counts.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = quality.load_json(args.config.resolve())
    cloud = quality.load_json(args.cloud_snapshot.resolve())
    report_dir = args.report_dir.resolve()
    report_dir.mkdir(parents=True, exist_ok=True)
    specifications = [
        (
            "kalshi_merged_1min",
            path_list("data/processed/merged_1min/*.csv"),
            args.exact_large_row_counts,
            False,
        ),
        (
            "legacy_asos_1min",
            path_list(
                "reports/research/h2_asos_observation_lag/"
                "asos_1min_data/K*_asos_1min.csv"
            ),
            True,
            True,
        ),
        (
            "legacy_openmeteo_intraday",
            path_list(
                "data/intraday_weather_model_backfill/canonical_snapshots.csv"
            ),
            False,
            False,
        ),
        (
            "noaa_native_locked_t24",
            path_list(
                "reports/research/locked_t24_native_policy/"
                "cloud_run_weather_training_20260725/results/data/"
                "intraday_weather_model_backfill/locked_t24_native/"
                "snapshots_*.csv"
            ),
            True,
            True,
        ),
        (
            "noaa_native_kord",
            path_list(
                "data/intraday_weather_model_backfill/"
                "noaa_native_snapshots_kord*.csv"
            ),
            True,
            True,
        ),
        (
            "acis_daily",
            path_list("data/external/acis_K*_daily.csv"),
            True,
            True,
        ),
        (
            "kord_lake_temperature",
            path_list("data/external/*kord*surface_temp*.csv")
            + path_list("data/external/kord_lake_michigan_sst*.csv"),
            True,
            True,
        ),
        (
            "market_making_live",
            path_list("data/market_making/**/*"),
            False,
            False,
        ),
        (
            "prospective_live_orders",
            path_list("data/live_ensemble_verification/*"),
            True,
            True,
        ),
    ]
    file_rows: list[dict[str, Any]] = []
    inventory: dict[str, dict[str, Any]] = {}
    for name, paths, exact_rows, hash_files in specifications:
        rows = file_inventory(
            name,
            paths,
            exact_rows=exact_rows,
            hash_files=hash_files,
        )
        file_rows.extend(rows)
        inventory[name] = summarize_inventory(rows)
    matrix = required_matrix(inventory)
    generated = quality.iso_utc(datetime.now(timezone.utc))
    audit = {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": generated,
        "config_canonical_sha256": quality.object_sha256(config),
        "inventory": inventory,
        "requirements": matrix,
        "quality_contract": config["quality_contract"],
        "cloud_snapshot": cloud,
    }
    quality.validate_config_missing_tokens(config)
    quality.atomic_write_json(report_dir / "audit.json", audit)
    quality.atomic_write_json(report_dir / "file_inventory.json", file_rows)
    quality.atomic_write_bytes(
        report_dir / "DATA_AUDIT.md",
        markdown_report(generated, inventory, matrix, cloud).encode("ascii"),
    )
    print(json.dumps(audit, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
