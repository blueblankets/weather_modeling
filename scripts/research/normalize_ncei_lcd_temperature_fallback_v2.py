"""Add exact-station, ledger-bound NCEI LCD temperatures as a final fallback."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import os
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.research.normalize_ncei_asos_temperature_fallback_v2 import (  # noqa: E402
    CSV_FIELDS,
    canonical_json_bytes,
    decision_count,
    file_sha256,
    missing_decision_count,
    relative_path,
    resolve_path,
)


DEFAULT_CONFIG = ROOT / "configs/intraday_observation_lcd_fallback_v2_pilot.json"
DEFAULT_OUTPUT = (
    ROOT
    / "data/processed/intraday_probability_panel_v2_pilot"
    / "observation_records_KLAX_2025-09_2026-06_fallback_lcd.csv.gz"
)
DEFAULT_MANIFEST = (
    ROOT
    / "reports/research/intraday_probability_full_history_panel_v2"
    / "OBSERVATION_LCD_FALLBACK_PILOT_V1.json"
)


class LCDFallbackError(RuntimeError):
    """Raised when LCD identity, parsing, or fallback invariants fail."""


def bytes_sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def verify_primary(config: dict[str, Any]) -> tuple[Path, dict[str, Any]]:
    contract = config["primary_input"]
    path = resolve_path(str(contract["path"]))
    manifest_path = resolve_path(str(contract["manifest_path"]))
    if not path.is_file() or not manifest_path.is_file():
        raise LCDFallbackError("primary observation input or manifest is missing")
    if path.stat().st_size != int(contract["bytes"]):
        raise LCDFallbackError("primary observation input size mismatch")
    if file_sha256(path) != str(contract["sha256"]):
        raise LCDFallbackError("primary observation input SHA-256 mismatch")
    if file_sha256(manifest_path) != str(contract["manifest_sha256"]):
        raise LCDFallbackError("primary observation manifest SHA-256 mismatch")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("verdict") != "PASS" or manifest.get("station") != config["station"]:
        raise LCDFallbackError("primary observation producer manifest is not accepted")
    output = manifest.get("output", {})
    if output.get("sha256") != str(contract["sha256"]):
        raise LCDFallbackError("primary observation producer output mismatch")
    return path, manifest


def load_primary(path: Path, config: dict[str, Any]) -> dict[str, dict[str, str]]:
    rows: dict[str, dict[str, str]] = {}
    allowed_products = set(config["selection_policy"]["priority"][:2])
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != CSV_FIELDS:
            raise LCDFallbackError("primary observation columns are unexpected")
        for line_number, row in enumerate(reader, start=2):
            if row["station"] != config["station"]:
                raise LCDFallbackError(f"primary station mismatch at line {line_number}")
            if row["source_product"] not in allowed_products:
                raise LCDFallbackError(f"primary product mismatch at line {line_number}")
            timestamp = row["observation_time_utc"]
            if timestamp in rows:
                raise LCDFallbackError(f"duplicate primary timestamp: {timestamp}")
            rows[timestamp] = row
    if not rows:
        raise LCDFallbackError("primary observation input has no rows")
    return rows


def select_lcd_sources(
    config: dict[str, Any], auxiliary_root: Path
) -> tuple[list[dict[str, Any]], str]:
    auxiliary_root = auxiliary_root.resolve()
    ledger_path = auxiliary_root / "terminal_records.jsonl"
    if not ledger_path.is_file():
        raise LCDFallbackError("auxiliary terminal ledger is missing")
    ledger_sha = file_sha256(ledger_path)
    if ledger_sha != str(config["accepted_auxiliary_ledger_sha256"]):
        raise LCDFallbackError("auxiliary terminal ledger SHA-256 mismatch")
    years = {str(value) for value in config["target_years"]}
    selected: dict[str, dict[str, Any]] = {}
    for line in ledger_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        year = str(row.get("target_period", ""))
        if (
            row.get("product") != "lcd"
            or row.get("station_id") != config["lcd_station_id"]
            or year not in years
        ):
            continue
        if year in selected:
            raise LCDFallbackError(f"duplicate LCD terminal key for {year}")
        if row.get("status") != "ok":
            raise LCDFallbackError(f"LCD source is not accepted for {year}")
        stored = (auxiliary_root / str(row.get("stored_object_path", ""))).resolve()
        if not stored.is_relative_to(auxiliary_root):
            raise LCDFallbackError("LCD stored path escapes auxiliary root")
        if not stored.is_file():
            raise LCDFallbackError(f"LCD source is missing for {year}")
        if stored.stat().st_size != int(row.get("stored_object_bytes", -1)):
            raise LCDFallbackError(f"LCD stored size mismatch for {year}")
        if file_sha256(stored) != row.get("stored_object_sha256"):
            raise LCDFallbackError(f"LCD stored SHA mismatch for {year}")
        with gzip.open(stored, "rb") as handle:
            raw_payload = handle.read()
        if len(raw_payload) != int(row.get("source_payload_bytes", -1)):
            raise LCDFallbackError(f"LCD raw size mismatch for {year}")
        if bytes_sha256(raw_payload) != row.get("source_payload_sha256"):
            raise LCDFallbackError(f"LCD raw SHA mismatch for {year}")
        copied = dict(row)
        copied["_stored_path"] = stored
        selected[year] = copied
    missing = sorted(years - set(selected))
    if missing:
        raise LCDFallbackError(f"missing accepted LCD years: {missing}")
    return [selected[year] for year in sorted(selected)], ledger_sha


def parse_lcd_sources(
    config: dict[str, Any], sources: list[dict[str, Any]], ledger_sha: str
) -> tuple[dict[str, dict[str, str]], dict[str, Any]]:
    accepted_reports = set(config["accepted_report_types"])
    offset = timedelta(hours=float(config["local_standard_to_utc_offset_hours"]))
    delay = timedelta(minutes=float(config["assumed_lcd_delay_minutes"]))
    candidates: dict[str, list[tuple[float, dict[str, str]]]] = defaultdict(list)
    counts: Counter[str] = Counter()
    rejected: Counter[str] = Counter()
    for source in sources:
        stored_path: Path = source["_stored_path"]
        target_year = str(source["target_period"])
        with gzip.open(stored_path, "rt", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            required = {
                "STATION",
                "DATE",
                "REPORT_TYPE",
                "HourlyDryBulbTemperature",
            }
            if not required.issubset(reader.fieldnames or []):
                raise LCDFallbackError(f"LCD columns are incomplete for {target_year}")
            for line_number, row in enumerate(reader, start=2):
                report_type = row["REPORT_TYPE"]
                if report_type not in accepted_reports:
                    continue
                counts[report_type] += 1
                if row["STATION"] != config["lcd_station_id"]:
                    raise LCDFallbackError(
                        f"LCD station mismatch for {target_year} line {line_number}"
                    )
                try:
                    local_standard = datetime.strptime(row["DATE"], "%Y-%m-%dT%H:%M:%S")
                except ValueError:
                    rejected["invalid_local_standard_time"] += 1
                    continue
                if str(local_standard.year) != target_year:
                    raise LCDFallbackError(
                        f"LCD target-year mismatch for {target_year} line {line_number}"
                    )
                value_text = row["HourlyDryBulbTemperature"].strip()
                if not value_text:
                    rejected["missing_temperature"] += 1
                    continue
                try:
                    temperature_c = float(value_text)
                except ValueError:
                    rejected["invalid_temperature"] += 1
                    continue
                temperature_f = temperature_c * 9.0 / 5.0 + 32.0
                if not math.isfinite(temperature_f) or not -100 <= temperature_f <= 150:
                    rejected["temperature_out_of_range"] += 1
                    continue
                observed = (local_standard + offset).replace(tzinfo=timezone.utc)
                available = observed + delay
                value = f"{temperature_f:.2f}".rstrip("0").rstrip(".")
                canonical = {
                    "station": str(config["station"]),
                    "observation_time_utc": observed.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "local_standard_time": local_standard.strftime("%Y-%m-%dT%H:%M:%S"),
                    "assumed_available_at_utc": available.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "availability_method": "historical_lcd_assumed_delay",
                    "causal_availability_certified": "false",
                    "variable": "temperature_2m",
                    "value": value,
                    "unit": "degF",
                    "source_quality_flag": f"lcd_{report_type.lower()}",
                    "source_product": "lcd_hourly",
                    "source_artifact_path": str(source["stored_object_path"]),
                    "source_artifact_sha256": str(source["stored_object_sha256"]),
                    "source_terminal_ledger_sha256": ledger_sha,
                }
                candidates[canonical["observation_time_utc"]].append(
                    (temperature_f, canonical)
                )

    parsed: dict[str, dict[str, str]] = {}
    identical_duplicates = 0
    conflicting_timestamps = 0
    for timestamp, values in candidates.items():
        unique = {value for value, _ in values}
        if len(unique) > 1:
            conflicting_timestamps += 1
            continue
        parsed[timestamp] = values[0][1]
        identical_duplicates += len(values) - 1
    total = sum(counts.values())
    rejected_fraction = sum(rejected.values()) / total if total else 1.0
    if rejected_fraction > float(config["quality_gate"]["max_rejected_lcd_fraction"]):
        raise LCDFallbackError(
            f"LCD rejection fraction exceeds gate: {rejected_fraction:.6f}"
        )
    return parsed, {
        "report_type_counts": dict(sorted(counts.items())),
        "rejected_record_counts": dict(sorted(rejected.items())),
        "rejected_record_fraction": rejected_fraction,
        "identical_duplicate_count": identical_duplicates,
        "conflicting_timestamp_count": conflicting_timestamps,
    }


def write_output(path: Path, rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=CSV_FIELDS, lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)
    os.replace(temporary, path)


def normalize(
    config: dict[str, Any], auxiliary_root: Path, output_path: Path
) -> dict[str, Any]:
    primary_path, primary_manifest = verify_primary(config)
    primary = load_primary(primary_path, config)
    sources, ledger_sha = select_lcd_sources(config, auxiliary_root)
    lcd_rows, parse_summary = parse_lcd_sources(config, sources, ledger_sha)
    minimum_timestamp = min(primary)
    maximum_timestamp = max(primary)
    added: dict[str, dict[str, str]] = {}
    overlap_differences: list[float] = []
    outside_primary_span = 0
    for timestamp, row in lcd_rows.items():
        if timestamp < minimum_timestamp or timestamp > maximum_timestamp:
            outside_primary_span += 1
            continue
        if timestamp in primary:
            overlap_differences.append(
                abs(float(row["value"]) - float(primary[timestamp]["value"]))
            )
        else:
            added[timestamp] = row
    combined = [*primary.values(), *added.values()]
    combined.sort(key=lambda row: row["observation_time_utc"])
    if len(combined) != len({row["observation_time_utc"] for row in combined}):
        raise LCDFallbackError("combined LCD output contains duplicate timestamps")

    coverage = config["decision_coverage_audit"]
    missing_before = missing_decision_count(list(primary.values()), coverage)
    missing_after = missing_decision_count(combined, coverage)
    recovered = missing_before - missing_after
    if recovered < int(config["quality_gate"]["min_recovered_decisions"]):
        raise LCDFallbackError(
            f"LCD fallback recovered too few decisions: {recovered}"
        )
    write_output(output_path, combined)
    return {
        "schema_version": 1,
        "normalization_id": str(config["normalization_id"]),
        "verdict": "PASS",
        "station": str(config["station"]),
        "lcd_station_id": str(config["lcd_station_id"]),
        "selection_policy": config["selection_policy"],
        "auxiliary_ledger_sha256": ledger_sha,
        "primary": {
            "rows": len(primary),
            "bytes": primary_path.stat().st_size,
            "sha256": file_sha256(primary_path),
            "producer_manifest_sha256": file_sha256(
                resolve_path(config["primary_input"]["manifest_path"])
            ),
            "producer_verdict": primary_manifest["verdict"],
        },
        "lcd_fallback": {
            "source_year_count": len(sources),
            "source_stored_bytes": sum(
                int(source["stored_object_bytes"]) for source in sources
            ),
            "unique_candidate_timestamps": len(lcd_rows),
            "overlap_with_primary_timestamps": len(overlap_differences),
            "overlap_mean_absolute_difference_f": (
                sum(overlap_differences) / len(overlap_differences)
                if overlap_differences
                else None
            ),
            "outside_primary_span_count": outside_primary_span,
            "fallback_rows_added": len(added),
            **parse_summary,
        },
        "decision_coverage": {
            "decision_count": decision_count(coverage),
            "missing_before": missing_before,
            "missing_after": missing_after,
            "recovered": recovered,
        },
        "output": {
            "relative_path": relative_path(output_path),
            "rows": len(combined),
            "bytes": output_path.stat().st_size,
            "sha256": file_sha256(output_path),
            "deterministic_gzip_mtime": 0,
        },
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--auxiliary-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        config = json.loads(args.config.read_text(encoding="utf-8"))
        manifest = normalize(config, args.auxiliary_root, args.output)
        args.manifest.parent.mkdir(parents=True, exist_ok=True)
        temporary = args.manifest.with_name(args.manifest.name + ".tmp")
        temporary.write_bytes(canonical_json_bytes(manifest))
        os.replace(temporary, args.manifest)
    except (OSError, KeyError, ValueError, json.JSONDecodeError, LCDFallbackError) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(
        f"PASS: added {manifest['lcd_fallback']['fallback_rows_added']} LCD rows; "
        f"missing decisions {manifest['decision_coverage']['missing_before']} -> "
        f"{manifest['decision_coverage']['missing_after']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
