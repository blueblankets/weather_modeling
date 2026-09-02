"""Add a ledger-bound NCEI five-minute temperature fallback to Page-2 data."""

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
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_CONFIG = (
    ROOT / "configs/intraday_observation_temperature_fallback_v2_pilot.json"
)
DEFAULT_OUTPUT = (
    ROOT
    / "data/processed/intraday_probability_panel_v2_pilot"
    / "observation_records_KLAX_2025-09_2026-06_fallback.csv.gz"
)
DEFAULT_MANIFEST = (
    ROOT
    / "reports/research/intraday_probability_full_history_panel_v2"
    / "OBSERVATION_TEMPERATURE_FALLBACK_PILOT_V1.json"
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


class FallbackNormalizationError(RuntimeError):
    """Raised when a source identity or fallback rule fails closed."""


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def bytes_sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def canonical_json_bytes(value: Any) -> bytes:
    return (
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        + "\n"
    ).encode("ascii")


def resolve_path(value: str) -> Path:
    path = Path(value)
    return path.resolve() if path.is_absolute() else (ROOT / path).resolve()


def relative_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return resolved.as_posix()


def month_range(start: str, end: str) -> list[str]:
    current = date.fromisoformat(f"{start}-01")
    final = date.fromisoformat(f"{end}-01")
    values: list[str] = []
    while current <= final:
        values.append(current.strftime("%Y-%m"))
        current = (
            date(current.year + 1, 1, 1)
            if current.month == 12
            else date(current.year, current.month + 1, 1)
        )
    return values


def verify_primary(config: dict[str, Any]) -> tuple[Path, dict[str, Any]]:
    contract = config["primary_input"]
    path = resolve_path(str(contract["path"]))
    manifest_path = resolve_path(str(contract["manifest_path"]))
    if not path.is_file() or not manifest_path.is_file():
        raise FallbackNormalizationError("primary Page-2 input or manifest is missing")
    if path.stat().st_size != int(contract["bytes"]):
        raise FallbackNormalizationError("primary Page-2 input size mismatch")
    if file_sha256(path) != str(contract["sha256"]):
        raise FallbackNormalizationError("primary Page-2 input SHA-256 mismatch")
    if file_sha256(manifest_path) != str(contract["manifest_sha256"]):
        raise FallbackNormalizationError("primary Page-2 manifest SHA-256 mismatch")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("verdict") != "PASS" or manifest.get("station") != config["station"]:
        raise FallbackNormalizationError("primary Page-2 producer manifest is not accepted")
    if manifest.get("output", {}).get("sha256") != str(contract["sha256"]):
        raise FallbackNormalizationError("primary Page-2 producer output mismatch")
    return path, manifest


def load_primary_rows(path: Path, station: str) -> dict[str, dict[str, str]]:
    rows: dict[str, dict[str, str]] = {}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != CSV_FIELDS:
            raise FallbackNormalizationError("primary Page-2 columns are unexpected")
        for line_number, row in enumerate(reader, start=2):
            if row["station"] != station or row["source_product"] != "page2":
                raise FallbackNormalizationError(
                    f"primary Page-2 identity mismatch at line {line_number}"
                )
            timestamp = row["observation_time_utc"]
            if timestamp in rows:
                raise FallbackNormalizationError(
                    f"duplicate primary Page-2 timestamp: {timestamp}"
                )
            rows[timestamp] = row
    if not rows:
        raise FallbackNormalizationError("primary Page-2 input has no rows")
    return rows


def select_five_minute_sources(
    config: dict[str, Any], observation_root: Path
) -> tuple[list[dict[str, Any]], str]:
    observation_root = observation_root.resolve()
    ledger_path = observation_root / "terminal_records.jsonl"
    if not ledger_path.is_file():
        raise FallbackNormalizationError("terminal observation ledger is missing")
    ledger_sha = file_sha256(ledger_path)
    if ledger_sha != str(config["accepted_terminal_ledger_sha256"]):
        raise FallbackNormalizationError("terminal observation ledger SHA-256 mismatch")
    months = set(month_range(config["history_start_month"], config["history_end_month"]))
    selected: dict[str, dict[str, Any]] = {}
    for line_number, line in enumerate(
        ledger_path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not line.strip():
            continue
        row = json.loads(line)
        if (
            row.get("station") != config["station"]
            or row.get("product") != "five_minute"
            or row.get("target_month") not in months
        ):
            continue
        month = str(row["target_month"])
        if month in selected:
            raise FallbackNormalizationError(
                f"duplicate five-minute terminal ledger key for {month}"
            )
        if row.get("status") != "ok":
            raise FallbackNormalizationError(
                f"five-minute source is not accepted for {month}: {row.get('status')}"
            )
        stored = (observation_root / str(row.get("stored_object_path", ""))).resolve()
        if not stored.is_relative_to(observation_root):
            raise FallbackNormalizationError("five-minute stored path escapes root")
        if not stored.is_file():
            raise FallbackNormalizationError(f"five-minute source is missing for {month}")
        if stored.stat().st_size != int(row.get("stored_object_bytes", -1)):
            raise FallbackNormalizationError(f"five-minute stored size mismatch for {month}")
        if file_sha256(stored) != row.get("stored_object_sha256"):
            raise FallbackNormalizationError(f"five-minute stored SHA mismatch for {month}")
        with gzip.open(stored, "rb") as handle:
            raw_payload = handle.read()
        if len(raw_payload) != int(row.get("raw_payload_bytes", -1)):
            raise FallbackNormalizationError(f"five-minute raw size mismatch for {month}")
        if bytes_sha256(raw_payload) != row.get("raw_payload_sha256"):
            raise FallbackNormalizationError(f"five-minute raw SHA mismatch for {month}")
        copied = dict(row)
        copied["_stored_path"] = stored
        selected[month] = copied
    missing = sorted(months - set(selected))
    if missing:
        raise FallbackNormalizationError(f"missing accepted five-minute months: {missing}")
    return [selected[month] for month in sorted(selected)], ledger_sha


def parse_five_minute_record(
    line: str,
    *,
    station: str,
    target_month: str,
    offset_hours: float,
    delay_minutes: float,
    pattern: re.Pattern[str],
) -> tuple[dict[str, str] | None, str]:
    if len(line) < 28:
        return None, "short_record"
    if line[5:9] != station:
        return None, "station_mismatch"
    try:
        local_standard = datetime.strptime(line[13:25], "%Y%m%d%H%M")
    except ValueError:
        return None, "invalid_local_standard_time"
    if local_standard.strftime("%Y-%m") != target_month:
        return None, "target_month_mismatch"
    matches = list(pattern.finditer(line))
    if not matches:
        return None, "missing_temperature_t_group"
    if len(matches) != 1:
        return None, "multiple_temperature_t_groups"
    match = matches[0]
    sign = -1.0 if match.group(1) == "1" else 1.0
    temperature_c = sign * int(match.group(2)) / 10.0
    temperature_f = temperature_c * 9.0 / 5.0 + 32.0
    if not math.isfinite(temperature_f) or not -100 <= temperature_f <= 150:
        return None, "temperature_out_of_range"
    observed = (local_standard + timedelta(hours=offset_hours)).replace(
        tzinfo=timezone.utc
    )
    available = observed + timedelta(minutes=delay_minutes)
    value = f"{temperature_f:.2f}".rstrip("0").rstrip(".")
    return (
        {
            "station": station,
            "observation_time_utc": observed.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "local_standard_time": local_standard.strftime("%Y-%m-%dT%H:%M:%S"),
            "assumed_available_at_utc": available.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "availability_method": "historical_archive_assumed_delay",
            "causal_availability_certified": "false",
            "variable": "temperature_2m",
            "value": value,
            "unit": "degF",
            "source_quality_flag": "five_minute_metar_t_group",
            "source_product": "five_minute",
        },
        "ok",
    )


def decision_times(start: str, end: str, interval_minutes: int) -> list[str]:
    current = datetime.strptime(start, "%H:%M")
    final = datetime.strptime(end, "%H:%M")
    values: list[str] = []
    while current <= final:
        values.append(current.strftime("%H:%M"))
        current += timedelta(minutes=interval_minutes)
    return values


def missing_decision_count(
    rows: list[dict[str, str]], coverage: dict[str, Any]
) -> int:
    station_tz = ZoneInfo(str(coverage["timezone"]))
    by_date: dict[str, list[tuple[datetime, datetime]]] = defaultdict(list)
    for row in rows:
        observed = datetime.fromisoformat(
            row["observation_time_utc"].replace("Z", "+00:00")
        )
        available = datetime.fromisoformat(
            row["assumed_available_at_utc"].replace("Z", "+00:00")
        )
        event_date = observed.astimezone(station_tz).date().isoformat()
        by_date[event_date].append((observed, available))
    start = date.fromisoformat(str(coverage["event_date_start"]))
    end = date.fromisoformat(str(coverage["event_date_end"]))
    local_times = decision_times(
        str(coverage["decision_start_local"]),
        str(coverage["decision_end_local"]),
        int(coverage["decision_interval_minutes"]),
    )
    max_staleness = timedelta(hours=float(coverage["max_observation_staleness_hours"]))
    missing = 0
    current = start
    while current <= end:
        event_date = current.isoformat()
        for local_hm in local_times:
            decision = datetime.combine(
                current,
                datetime.strptime(local_hm, "%H:%M").time(),
                tzinfo=station_tz,
            ).astimezone(timezone.utc)
            eligible = any(
                observed <= decision
                and available <= decision
                and decision - observed <= max_staleness
                for observed, available in by_date.get(event_date, [])
            )
            missing += int(not eligible)
        current += timedelta(days=1)
    return missing


def decision_count(coverage: dict[str, Any]) -> int:
    start = date.fromisoformat(str(coverage["event_date_start"]))
    end = date.fromisoformat(str(coverage["event_date_end"]))
    local_times = decision_times(
        str(coverage["decision_start_local"]),
        str(coverage["decision_end_local"]),
        int(coverage["decision_interval_minutes"]),
    )
    return ((end - start).days + 1) * len(local_times)


def write_deterministic_gzip_csv(path: Path, rows: list[dict[str, str]]) -> None:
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
    primary_path, primary_manifest = verify_primary(config)
    primary = load_primary_rows(primary_path, str(config["station"]))
    sources, ledger_sha = select_five_minute_sources(config, observation_root)
    pattern = re.compile(str(config["fallback_source"]["temperature_pattern"]))
    candidates: dict[str, list[tuple[float, dict[str, str]]]] = defaultdict(list)
    rejected: Counter[str] = Counter()
    parsed_count = 0
    for source in sources:
        stored_path: Path = source["_stored_path"]
        with gzip.open(stored_path, "rt", encoding="ascii", errors="replace") as handle:
            for raw_line in handle:
                row, status = parse_five_minute_record(
                    raw_line.rstrip("\r\n"),
                    station=str(config["station"]),
                    target_month=str(source["target_month"]),
                    offset_hours=float(config["local_standard_to_utc_offset_hours"]),
                    delay_minutes=float(config["assumed_observation_delay_minutes"]),
                    pattern=pattern,
                )
                if row is None:
                    rejected[status] += 1
                    continue
                parsed_count += 1
                row["source_artifact_path"] = str(source["stored_object_path"])
                row["source_artifact_sha256"] = str(source["stored_object_sha256"])
                row["source_terminal_ledger_sha256"] = ledger_sha
                candidates[row["observation_time_utc"]].append((float(row["value"]), row))

    fallback: dict[str, dict[str, str]] = {}
    identical_duplicates = 0
    conflicting_timestamps = 0
    for timestamp, values in candidates.items():
        unique = {value for value, _ in values}
        if len(unique) > 1:
            conflicting_timestamps += 1
            continue
        fallback[timestamp] = values[0][1]
        identical_duplicates += len(values) - 1

    overlap_differences: list[float] = []
    fallback_added: dict[str, dict[str, str]] = {}
    for timestamp, row in fallback.items():
        if timestamp in primary:
            overlap_differences.append(
                abs(float(row["value"]) - float(primary[timestamp]["value"]))
            )
        else:
            fallback_added[timestamp] = row
    combined = [*primary.values(), *fallback_added.values()]
    combined.sort(key=lambda row: row["observation_time_utc"])
    if len(combined) != len({row["observation_time_utc"] for row in combined}):
        raise FallbackNormalizationError("combined output contains duplicate timestamps")

    total_raw_records = parsed_count + sum(rejected.values())
    rejected_fraction = sum(rejected.values()) / total_raw_records if total_raw_records else 1.0
    if rejected_fraction > float(config["quality_gate"]["max_rejected_five_minute_fraction"]):
        raise FallbackNormalizationError(
            f"five-minute rejection fraction exceeds gate: {rejected_fraction:.6f}"
        )
    if len(fallback_added) < int(config["quality_gate"]["min_fallback_rows_added"]):
        raise FallbackNormalizationError("five-minute fallback added too few rows")

    coverage = config["decision_coverage_audit"]
    primary_rows = list(primary.values())
    missing_before = missing_decision_count(primary_rows, coverage)
    missing_after = missing_decision_count(combined, coverage)
    if missing_after > missing_before:
        raise FallbackNormalizationError("fallback worsened decision coverage")
    write_deterministic_gzip_csv(output_path, combined)
    return {
        "schema_version": 1,
        "normalization_id": str(config["normalization_id"]),
        "verdict": "PASS",
        "station": str(config["station"]),
        "history_start_month": str(config["history_start_month"]),
        "history_end_month": str(config["history_end_month"]),
        "terminal_ledger_sha256": ledger_sha,
        "selection_policy": config["selection_policy"],
        "primary": {
            "product": "page2",
            "rows": len(primary),
            "bytes": primary_path.stat().st_size,
            "sha256": file_sha256(primary_path),
            "producer_manifest_sha256": file_sha256(
                resolve_path(config["primary_input"]["manifest_path"])
            ),
            "producer_verdict": primary_manifest["verdict"],
        },
        "fallback": {
            "product": "five_minute",
            "source_month_count": len(sources),
            "source_stored_bytes": sum(
                int(source["stored_object_bytes"]) for source in sources
            ),
            "parsed_temperature_records": parsed_count,
            "rejected_record_counts": dict(sorted(rejected.items())),
            "rejected_record_fraction": rejected_fraction,
            "identical_duplicate_count": identical_duplicates,
            "conflicting_timestamp_count": conflicting_timestamps,
            "unique_candidate_timestamps": len(fallback),
            "overlap_with_primary_timestamps": len(overlap_differences),
            "overlap_mean_absolute_difference_f": (
                sum(overlap_differences) / len(overlap_differences)
                if overlap_differences
                else None
            ),
            "fallback_rows_added": len(fallback_added),
            "documentation_url": config["fallback_source"]["documentation_url"],
            "documentation_sha256": config["fallback_source"]["documentation_sha256"],
        },
        "decision_coverage": {
            "decision_count": decision_count(coverage),
            "missing_before": missing_before,
            "missing_after": missing_after,
            "recovered": missing_before - missing_after,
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
    parser.add_argument("--observation-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        config = json.loads(args.config.read_text(encoding="utf-8"))
        manifest = normalize(config, args.observation_root, args.output)
        args.manifest.parent.mkdir(parents=True, exist_ok=True)
        temporary = args.manifest.with_name(args.manifest.name + ".tmp")
        temporary.write_bytes(canonical_json_bytes(manifest))
        os.replace(temporary, args.manifest)
    except (
        OSError,
        KeyError,
        ValueError,
        json.JSONDecodeError,
        FallbackNormalizationError,
    ) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(
        f"PASS: added {manifest['fallback']['fallback_rows_added']} fallback rows; "
        f"missing decisions {manifest['decision_coverage']['missing_before']} -> "
        f"{manifest['decision_coverage']['missing_after']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
