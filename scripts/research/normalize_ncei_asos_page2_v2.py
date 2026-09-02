"""Normalize recorded NCEI DSI-6406 Page-2 temperature observations.

The parser implements the official NCEI fixed-width Page-2 contract. Source
files are selected only through the accepted append-only terminal ledger and
are reverified by size and SHA-256 before parsing. Output gzip bytes are
deterministic for identical inputs and configuration.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import os
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_CONFIG = ROOT / "configs/intraday_observation_normalization_v2_pilot.json"
DEFAULT_OUTPUT = (
    ROOT
    / "data/processed/intraday_probability_panel_v2_pilot"
    / "observation_records_KLAX_2025-09_2026-06.csv.gz"
)
DEFAULT_MANIFEST = (
    ROOT
    / "reports/research/intraday_probability_full_history_panel_v2"
    / "OBSERVATION_NORMALIZATION_PILOT_V1.json"
)
CSV_FIELDS = (
    "station",
    "observation_time_utc",
    "local_standard_time",
    "assumed_available_at_utc",
    "availability_method",
    "causal_availability_certified",
    "variable",
    "value",
    "unit",
    "source_quality_flag",
    "source_product",
    "source_artifact_path",
    "source_artifact_sha256",
    "source_terminal_ledger_sha256",
)


class NormalizationError(RuntimeError):
    """Raised when a source identity or Page-2 record fails closed."""


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_json_bytes(value: Any) -> bytes:
    return (
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        + "\n"
    ).encode("ascii")


def month_values(start: str, end: str) -> list[str]:
    first = datetime.strptime(start, "%Y-%m")
    last = datetime.strptime(end, "%Y-%m")
    if last < first:
        raise NormalizationError("history_end_month precedes history_start_month")
    values: list[str] = []
    current = first
    while current <= last:
        values.append(current.strftime("%Y-%m"))
        year = current.year + int(current.month == 12)
        month = 1 if current.month == 12 else current.month + 1
        current = current.replace(year=year, month=month)
    return values


def parse_page2_line(
    line: str, *, expected_station: str, standard_utc_offset_hours: int
) -> dict[str, Any] | None:
    """Parse one NCEI Page-2 record; return None for a missing temperature."""
    line = line.rstrip("\r\n")
    if len(line) < 103:
        raise NormalizationError(f"Page-2 record is truncated: length={len(line)}")
    station = line[5:9]
    if station != expected_station:
        raise NormalizationError(
            f"Page-2 station substitution: expected={expected_station} observed={station}"
        )

    local_date = line[13:21]
    local_clock = line[21:25]
    utc_clock = line[25:29]
    try:
        local_dt = datetime.strptime(local_date + local_clock, "%Y%m%d%H%M")
    except ValueError as exc:
        raise NormalizationError("invalid Page-2 local date/time field") from exc
    if len(utc_clock) != 4 or not utc_clock.isdigit():
        raise NormalizationError("invalid Page-2 UTC clock field")

    utc_dt = (local_dt + timedelta(hours=standard_utc_offset_hours)).replace(
        tzinfo=timezone.utc
    )
    if utc_dt.strftime("%H%M") != utc_clock:
        raise NormalizationError(
            "Page-2 local/UTC clock mismatch: "
            f"local={local_date}{local_clock} utc_field={utc_clock} "
            f"offset_hours={standard_utc_offset_hours}"
        )

    raw_temperature = line[93:98].strip()
    if (
        not raw_temperature
        or raw_temperature.upper() == "M"
        or re.fullmatch(r"\[\s*M\s*\]", raw_temperature, flags=re.IGNORECASE)
    ):
        return None
    bracketed = re.fullmatch(
        r"\[\s*([+-]?\d+(?:\.\d+)?)\s*\]", raw_temperature
    )
    numeric_temperature = bracketed.group(1) if bracketed else raw_temperature
    try:
        temperature_f = float(numeric_temperature)
    except ValueError:
        return {
            "station": station,
            "observation_time_utc": utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "local_standard_time": local_dt.strftime("%Y-%m-%dT%H:%M:00"),
            "_reject_reason": "invalid_temperature_token",
        }
    if not math.isfinite(temperature_f) or not -100 <= temperature_f <= 150:
        return {
            "station": station,
            "observation_time_utc": utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "local_standard_time": local_dt.strftime("%Y-%m-%dT%H:%M:00"),
            "_reject_reason": "temperature_out_of_range",
        }

    return {
        "station": station,
        "observation_time_utc": utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "local_standard_time": local_dt.strftime("%Y-%m-%dT%H:%M:00"),
        "value": temperature_f,
        "source_quality_flag": (
            "bracketed_source_value" if bracketed else "unflagged"
        ),
    }


def load_ledger(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise NormalizationError(
                    f"invalid terminal ledger JSON at line {line_number}"
                ) from exc
            if not isinstance(row, dict):
                raise NormalizationError(
                    f"terminal ledger line {line_number} is not an object"
                )
            rows.append(row)
    return rows


def safe_source_path(root: Path, relative: str) -> Path:
    source = (root / relative).resolve()
    try:
        source.relative_to(root.resolve())
    except ValueError as exc:
        raise NormalizationError(f"source path escapes observation root: {relative}") from exc
    return source


def select_sources(
    config: dict[str, Any], observation_root: Path
) -> tuple[list[dict[str, Any]], str]:
    ledger = observation_root / "terminal_records.jsonl"
    if not ledger.is_file():
        raise NormalizationError(f"terminal ledger not found: {ledger}")
    ledger_sha = file_sha256(ledger)
    if ledger_sha != str(config["accepted_terminal_ledger_sha256"]):
        raise NormalizationError("terminal ledger SHA-256 mismatch")

    station = str(config["station"])
    product = str(config["product"])
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in load_ledger(ledger):
        if row.get("station") == station and row.get("product") == product:
            groups[str(row.get("target_month", ""))].append(row)

    selected: list[dict[str, Any]] = []
    for month in month_values(
        str(config["history_start_month"]), str(config["history_end_month"])
    ):
        candidates = groups.get(month, [])
        if not candidates:
            raise NormalizationError(f"terminal ledger lacks {product}/{station}/{month}")
        statuses = {str(row.get("status", "")) for row in candidates}
        if statuses != {"ok"}:
            raise NormalizationError(
                f"pilot source is not accepted for {product}/{station}/{month}: "
                f"{sorted(statuses)}"
            )
        row = sorted(candidates, key=lambda item: str(item.get("recorded_at_utc", "")))[-1]
        source = safe_source_path(
            observation_root, str(row.get("stored_object_path", ""))
        )
        if not source.is_file():
            raise NormalizationError(f"accepted source is absent: {source}")
        if source.stat().st_size != int(row.get("stored_object_bytes", -1)):
            raise NormalizationError(f"accepted source size mismatch for {month}")
        if file_sha256(source) != str(row.get("stored_object_sha256", "")):
            raise NormalizationError(f"accepted source SHA-256 mismatch for {month}")
        selected.append(dict(row, _resolved_path=source))
    return selected, ledger_sha


def write_deterministic_gzip_csv(path: Path, rows: list[dict[str, Any]]) -> None:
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
    config: dict[str, Any], observation_root: Path, output_path: Path
) -> dict[str, Any]:
    observation_root = observation_root.resolve()
    selected, ledger_sha = select_sources(config, observation_root)
    station = str(config["station"])
    delay = int(config["assumed_observation_delay_minutes"])
    availability_method = str(config["availability_policy"]["method"])

    output_by_timestamp: dict[str, dict[str, Any]] = {}
    missing_temperature_records = 0
    duplicate_identical_records = 0
    rejected_temperature_records: Counter[str] = Counter()
    conflicting_timestamps: set[str] = set()
    source_record_count = 0
    source_summaries: list[dict[str, Any]] = []
    seen: dict[str, float] = {}
    for source_row in selected:
        source = source_row.pop("_resolved_path")
        parsed_count = 0
        missing_count = 0
        with gzip.open(source, "rt", encoding="ascii", errors="strict", newline="") as handle:
            for line_number, line in enumerate(handle, start=1):
                source_record_count += 1
                try:
                    parsed = parse_page2_line(
                        line,
                        expected_station=station,
                        standard_utc_offset_hours=int(
                            config["local_standard_to_utc_offset_hours"]
                        ),
                    )
                except NormalizationError as exc:
                    raise NormalizationError(
                        f"{source.name}:{line_number}: {exc}"
                    ) from exc
                if parsed is None:
                    missing_count += 1
                    missing_temperature_records += 1
                    continue
                if "_reject_reason" in parsed:
                    rejected_temperature_records[str(parsed["_reject_reason"])] += 1
                    continue
                timestamp = str(parsed["observation_time_utc"])
                value = float(parsed["value"])
                if timestamp in conflicting_timestamps:
                    continue
                if timestamp in seen:
                    if seen[timestamp] != value:
                        conflicting_timestamps.add(timestamp)
                        output_by_timestamp.pop(timestamp, None)
                        rejected_temperature_records[
                            "conflicting_timestamp_values"
                        ] += 1
                        continue
                    duplicate_identical_records += 1
                    continue
                seen[timestamp] = value
                observed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
                available = observed + timedelta(minutes=delay)
                output_by_timestamp[timestamp] = {
                        "station": station,
                        "observation_time_utc": timestamp,
                        "local_standard_time": parsed["local_standard_time"],
                        "assumed_available_at_utc": available.strftime(
                            "%Y-%m-%dT%H:%M:%SZ"
                        ),
                        "availability_method": availability_method,
                        "causal_availability_certified": "false",
                        "variable": "temperature_2m",
                        "value": format(value, ".1f"),
                        "unit": "degF",
                        "source_quality_flag": parsed["source_quality_flag"],
                        "source_product": str(config["product"]),
                        "source_artifact_path": str(source_row["stored_object_path"]),
                        "source_artifact_sha256": str(
                            source_row["stored_object_sha256"]
                        ),
                        "source_terminal_ledger_sha256": ledger_sha,
                    }
                parsed_count += 1
        source_summaries.append(
            {
                "target_month": str(source_row["target_month"]),
                "source_artifact_path": str(source_row["stored_object_path"]),
                "source_artifact_sha256": str(source_row["stored_object_sha256"]),
                "temperature_rows": parsed_count,
                "missing_temperature_records": missing_count,
            }
        )

    output_rows = [output_by_timestamp[key] for key in sorted(output_by_timestamp)]
    if not output_rows:
        raise NormalizationError("normalization produced zero temperature rows")
    rejected_count = sum(rejected_temperature_records.values())
    rejected_fraction = rejected_count / source_record_count
    max_rejected_fraction = float(
        config.get("quality_gate", {}).get("max_rejected_temperature_fraction", 0.0)
    )
    if rejected_fraction > max_rejected_fraction:
        raise NormalizationError(
            "rejected temperature fraction exceeds quality gate: "
            f"observed={rejected_fraction} allowed={max_rejected_fraction}"
        )
    write_deterministic_gzip_csv(output_path, output_rows)
    return {
        "schema_version": 1,
        "normalization_id": str(config["normalization_id"]),
        "verdict": "PASS",
        "station": station,
        "product": str(config["product"]),
        "history_start_month": str(config["history_start_month"]),
        "history_end_month": str(config["history_end_month"]),
        "source_month_count": len(selected),
        "temperature_row_count": len(output_rows),
        "missing_temperature_record_count": missing_temperature_records,
        "rejected_temperature_record_count": rejected_count,
        "rejected_temperature_record_counts": dict(
            sorted(rejected_temperature_records.items())
        ),
        "rejected_temperature_fraction": rejected_fraction,
        "duplicate_identical_record_count": duplicate_identical_records,
        "conflicting_timestamp_count": len(conflicting_timestamps),
        "first_observation_time_utc": output_rows[0]["observation_time_utc"],
        "last_observation_time_utc": output_rows[-1]["observation_time_utc"],
        "terminal_ledger_sha256": ledger_sha,
        "source_documentation": config["source_format"],
        "availability_policy": config["availability_policy"],
        "output": {
            "relative_path": output_path.resolve().relative_to(ROOT.resolve()).as_posix()
            if output_path.resolve().is_relative_to(ROOT.resolve())
            else output_path.name,
            "bytes": output_path.stat().st_size,
            "sha256": file_sha256(output_path),
            "deterministic_gzip_mtime": 0,
        },
        "sources": source_summaries,
    }


def write_manifest(path: Path, manifest: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(canonical_json_bytes(manifest))
    os.replace(temporary, path)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--observation-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    manifest = normalize(config, args.observation_root, args.output)
    write_manifest(args.manifest, manifest)
    print(
        json.dumps(
            {
                "normalization_id": manifest["normalization_id"],
                "verdict": manifest["verdict"],
                "temperature_row_count": manifest["temperature_row_count"],
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
