"""Causal GEFS pre-day peak-phase feature construction for Researcher 3.

An intraday-selected GEFS cycle may begin after fixed-LST day start and cannot
describe earlier valid hours. This module therefore uses a cycle whose
recorded assumed-availability time precedes event-day start.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import subprocess
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

UTC = timezone.utc
GEFS_SOURCE_COMMIT = "74b9ae4a13a85f371dfc1fcd77f7f9ab3971cf79"
GEFS_SOURCE_MANIFEST = "reports/research/gefs_member_shape_timing_v1/SIDECAR_MANIFEST.json"
PANEL_MANIFEST_SHA256 = "3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325"
SETTLEMENT_RULES_SHA256 = "0d009c36e645d915f0e9e9d96787b138c36f7ec7f1108d39e5cdc66120e056bb"
OUTPUT_FIELDS = (
    "station",
    "event_local_date",
    "decision_time_utc",
    "gefs_predicted_peak_after_fraction",
    "selected_cycle_utc",
    "assumed_available_at_utc",
    "availability_certified",
    "complete_member_count",
    "observed_member_count",
    "source_artifact_sha256",
    "missing_reason",
)


class PeakPhaseError(RuntimeError):
    """Raised when a source identity or causal-time invariant fails."""


@dataclass(frozen=True)
class EventContext:
    station: str
    event_local_date: str
    start_utc: datetime
    end_utc: datetime
    decisions_utc: tuple[datetime, ...]
    candidate_cycles: tuple[datetime, ...]


def parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise PeakPhaseError(f"timestamp must include UTC timezone: {value!r}")
    return parsed.astimezone(UTC)


def utc_text(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def fixed_lstd_event_window(
    event_local_date: str, standard_utc_offset_minutes: int
) -> tuple[datetime, datetime]:
    """Return [event-date 00:00 LST, next date 00:00 LST) in UTC."""
    local = date.fromisoformat(event_local_date)
    offset = timezone(timedelta(minutes=int(standard_utc_offset_minutes)))
    start = datetime.combine(local, datetime.min.time()).replace(tzinfo=offset)
    end = start + timedelta(days=1)
    return start.astimezone(UTC), end.astimezone(UTC)


def preday_candidate_cycles(
    day_start_utc: datetime,
    *,
    interval_hours: int = 6,
    max_staleness_hours: float = 12.0,
) -> tuple[datetime, ...]:
    """Return schedule-aligned cycles within the inclusive pre-day age window."""
    if day_start_utc.tzinfo is None or day_start_utc.utcoffset() != timedelta(0):
        raise PeakPhaseError("day start must be explicitly UTC")
    if interval_hours <= 0 or max_staleness_hours <= 0:
        raise PeakPhaseError("cycle interval and staleness must be positive")
    hour = day_start_utc.hour - day_start_utc.hour % interval_hours
    current = day_start_utc.replace(hour=hour, minute=0, second=0, microsecond=0)
    lower = day_start_utc - timedelta(hours=max_staleness_hours)
    cycles: list[datetime] = []
    while current >= lower:
        cycles.append(current)
        current -= timedelta(hours=interval_hours)
    return tuple(cycles)


def choose_preday_cycle(
    available_at_by_cycle: dict[datetime, datetime],
    day_start_utc: datetime,
    *,
    max_staleness_hours: float = 12.0,
) -> datetime | None:
    """Choose the newest candidate available no later than fixed-LST day start."""
    lower = day_start_utc - timedelta(hours=max_staleness_hours)
    eligible = [
        cycle
        for cycle, available_at in available_at_by_cycle.items()
        if lower <= cycle <= day_start_utc and available_at <= day_start_utc
    ]
    return max(eligible) if eligible else None


def peak_times_for_complete_members(
    members: dict[str, dict[datetime, float]],
    day_start_utc: datetime,
    day_end_utc: datetime,
    *,
    expected_member_count: int | None = None,
    minimum_complete_fraction: float = 0.75,
    minimum_complete_members: int = 15,
    forecast_interval_hours: int = 3,
) -> tuple[dict[str, datetime], int, int, str | None]:
    """Find member peaks from the complete three-hourly source grid.

    GEFS temperature values are archived every three hours. The event-day
    grid therefore has eight timestamps; no interpolation is performed. Tied
    daily maxima use the earliest valid time. A feature is eligible only when
    at least max(15, ceil(75% of observed ensemble members)) are complete.
    """
    if day_end_utc - day_start_utc != timedelta(hours=24):
        raise PeakPhaseError("settlement window must be exactly 24 hours")
    if forecast_interval_hours <= 0:
        raise PeakPhaseError("forecast interval must be positive")
    first_hour = day_start_utc.hour + (
        -day_start_utc.hour % forecast_interval_hours
    )
    first_valid = day_start_utc.replace(minute=0, second=0, microsecond=0) + timedelta(
        hours=first_hour - day_start_utc.hour
    )
    expected_valids = set()
    current = first_valid
    while current < day_end_utc:
        expected_valids.add(current)
        current += timedelta(hours=forecast_interval_hours)
    peak_times: dict[str, datetime] = {}
    for member, series in members.items():
        in_day = {
            valid: float(value)
            for valid, value in series.items()
            if day_start_utc <= valid < day_end_utc
        }
        if set(in_day) != expected_valids:
            continue
        peak_value = max(in_day.values())
        peak_times[member] = min(
            valid for valid, value in in_day.items() if value == peak_value
        )
    observed_count = len(members) if expected_member_count is None else expected_member_count
    required = max(
        minimum_complete_members,
        math.ceil(minimum_complete_fraction * observed_count),
    )
    if len(peak_times) < required:
        return peak_times, len(peak_times), observed_count, "insufficient_complete_members"
    return peak_times, len(peak_times), observed_count, None


def future_peak_fraction(peak_times: Iterable[datetime], decision_utc: datetime) -> float:
    """Fraction of member peaks strictly after the decision timestamp."""
    values = tuple(peak_times)
    if not values:
        raise PeakPhaseError("future peak fraction requires at least one member")
    if decision_utc.tzinfo is None or decision_utc.utcoffset() != timedelta(0):
        raise PeakPhaseError("decision timestamp must be explicitly UTC")
    return sum(peak_time > decision_utc for peak_time in values) / len(values)


def sha256_file(path: Path) -> tuple[int, str]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
            size += len(chunk)
    return size, digest.hexdigest()


def load_git_json(root: Path, commit: str, relative_path: str) -> tuple[dict[str, Any], str]:
    result = subprocess.run(
        ["git", "show", f"{commit}:{relative_path}"],
        cwd=root,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    return json.loads(result.stdout), hashlib.sha256(result.stdout).hexdigest()


def read_prediction_contexts(
    predictions_path: Path, settlement_rules_path: Path
) -> tuple[list[EventContext], list[tuple[str, str, str]]]:
    """Read only #53 keys and decision timestamps; do not access label columns."""
    rules = json.loads(settlement_rules_path.read_text(encoding="utf-8"))["rules"]
    decisions: dict[tuple[str, str], list[datetime]] = defaultdict(list)
    keys: list[tuple[str, str, str]] = []
    seen: set[tuple[str, str, str]] = set()
    with gzip.open(predictions_path, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        required = {"station", "event_local_date", "decision_time_utc"}
        if not required.issubset(reader.fieldnames or ()):
            raise PeakPhaseError("#53 prediction key columns are incomplete")
        for row in reader:
            key = (row["station"], row["event_local_date"], row["decision_time_utc"])
            if key in seen:
                raise PeakPhaseError(f"duplicate #53 prediction key: {key}")
            seen.add(key)
            keys.append(key)
            decisions[(key[0], key[1])].append(parse_utc(key[2]))

    contexts: list[EventContext] = []
    for (station, event_date), times in sorted(decisions.items()):
        if station not in rules:
            raise PeakPhaseError(f"station missing from settlement rules: {station}")
        offset = int(rules[station]["standard_utc_offset_minutes"])
        start, end = fixed_lstd_event_window(event_date, offset)
        if any(not start < decision < end for decision in times):
            raise PeakPhaseError(f"decision outside fixed-LST event day: {station} {event_date}")
        contexts.append(
            EventContext(
                station=station,
                event_local_date=event_date,
                start_utc=start,
                end_utc=end,
                decisions_utc=tuple(sorted(times)),
                candidate_cycles=preday_candidate_cycles(start),
            )
        )
    return contexts, keys


def _cycle_month(cycle: datetime) -> str:
    return cycle.strftime("%Y-%m")


def materialize_peak_phase(
    *,
    worktree_root: Path,
    repo_root: Path,
    predictions_path: Path,
    panel_root: Path,
    settlement_rules_path: Path,
    output_path: Path,
    max_staleness_hours: float = 12.0,
) -> dict[str, Any]:
    """Build one hash-bound feature row per exact #53 prediction key."""
    contexts, prediction_keys = read_prediction_contexts(
        predictions_path, settlement_rules_path
    )
    rules = json.loads(settlement_rules_path.read_text(encoding="utf-8"))["rules"]
    panel_manifest_path = panel_root / "PANEL_MANIFEST.json"
    panel_size, panel_hash = sha256_file(panel_manifest_path)
    if panel_hash != PANEL_MANIFEST_SHA256:
        raise PeakPhaseError("Stage-1 panel manifest hash mismatch")

    source_manifest, source_manifest_hash = load_git_json(
        repo_root, GEFS_SOURCE_COMMIT, GEFS_SOURCE_MANIFEST
    )
    if not isinstance(source_manifest.get("cycle_cache_shards"), dict):
        raise PeakPhaseError("pinned GEFS sidecar manifest has no cycle cache hashes")

    context_by_cycle: dict[tuple[str, datetime], EventContext] = {}
    for context in contexts:
        for cycle in context.candidate_cycles:
            key = (context.station, cycle)
            if key in context_by_cycle and context_by_cycle[key] != context:
                raise PeakPhaseError(f"candidate cycle maps to two event days: {key}")
            context_by_cycle[key] = context

    by_station_month: dict[tuple[str, str], set[datetime]] = defaultdict(set)
    for station, cycle in context_by_cycle:
        by_station_month[(station, _cycle_month(cycle))].add(cycle)

    cycle_data: dict[tuple[str, datetime], dict[str, Any]] = {}
    source_shards: list[dict[str, Any]] = []
    absent_shards: list[str] = []
    absent_station_months: set[tuple[str, str]] = set()

    for (station, month), required_cycles in sorted(by_station_month.items()):
        shard_path = (
            panel_root / "prepared" / station / "forecast_cycle_month_cache"
            / f"cycle_{month}.forecast-shard.gz"
        )
        manifest_relative = (
            "processed/full_history_causal_training_panel_v1/prepared/"
            f"{station}/forecast_cycle_month_cache/cycle_{month}.forecast-shard.gz"
        )
        expected_identity = source_manifest["cycle_cache_shards"].get(manifest_relative)
        if expected_identity is None:
            raise PeakPhaseError(f"input shard missing from pinned manifest: {manifest_relative}")
        if not shard_path.exists():
            absent_shards.append(manifest_relative)
            absent_station_months.add((station, month))
            continue
        shard_size, shard_hash = sha256_file(shard_path)
        if shard_size != int(expected_identity["bytes"]) or shard_hash != expected_identity["sha256"]:
            raise PeakPhaseError(f"forecast cache shard identity mismatch: {manifest_relative}")
        source_shards.append({"path": manifest_relative, "bytes": shard_size, "sha256": shard_hash})

        with gzip.open(shard_path, "rt", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            for line, row in enumerate(reader, start=2):
                if row.get("model") != "gefs" or row.get("station") != station:
                    continue
                cycle = parse_utc(row["cycle_utc"])
                key = (station, cycle)
                if cycle not in required_cycles or row.get("variable") != "temperature_2m":
                    continue
                if row.get("unit") != "degF":
                    raise PeakPhaseError(f"unexpected GEFS unit at {manifest_relative}:{line}")
                context = context_by_cycle[key]
                valid = parse_utc(row["valid_time_utc"])
                if valid != cycle + timedelta(hours=int(row["forecast_hour"])):
                    raise PeakPhaseError(f"forecast-hour mismatch at {manifest_relative}:{line}")
                available_at = parse_utc(row["assumed_available_at_utc"])
                certified = row.get("availability_certified", "").lower() == "true"
                state = cycle_data.setdefault(
                    key,
                    {
                        "available_at": available_at,
                        "availability_certified": certified,
                        "source_artifact_sha256": row.get("source_artifact_sha256", ""),
                        "members": defaultdict(dict),
                        "members_seen": set(),
                    },
                )
                artifact_sha = row.get("source_artifact_sha256", "")
                if (
                    state["available_at"] != available_at
                    or state["availability_certified"] != certified
                    or state["source_artifact_sha256"] != artifact_sha
                ):
                    raise PeakPhaseError(f"inconsistent source metadata at {manifest_relative}:{line}")
                member = row.get("member", "").strip()
                if not member:
                    raise PeakPhaseError(f"missing GEFS member at {manifest_relative}:{line}")
                state["members_seen"].add(member)
                if context.start_utc <= valid < context.end_utc:
                    series = state["members"][member]
                    if valid in series:
                        raise PeakPhaseError(f"duplicate member/hour at {manifest_relative}:{line}")
                    series[valid] = float(row["value"])

    selected_peak_times: dict[tuple[str, str], tuple[datetime, ...]] = {}
    selected_meta: dict[tuple[str, str], dict[str, Any]] = {}
    missing_events: dict[tuple[str, str], str] = {}
    for context in contexts:
        event_key = (context.station, context.event_local_date)
        if any(
            (context.station, _cycle_month(cycle)) in absent_station_months
            for cycle in context.candidate_cycles
        ):
            missing_events[event_key] = "candidate_cycle_cache_missing"
            continue
        available_by_cycle = {
            cycle: cycle_data[(context.station, cycle)]["available_at"]
            for cycle in context.candidate_cycles
            if (context.station, cycle) in cycle_data
        }
        chosen = choose_preday_cycle(
            available_by_cycle,
            context.start_utc,
            max_staleness_hours=max_staleness_hours,
        )
        if chosen is None:
            missing_events[event_key] = "no_preday_cycle_available"
            continue
        state = cycle_data[(context.station, chosen)]
        peak_times, complete_count, expected_count, reason = peak_times_for_complete_members(
            state["members"],
            context.start_utc,
            context.end_utc,
            expected_member_count=len(state["members_seen"]),
        )
        if reason is not None:
            missing_events[event_key] = reason
            continue
        selected_peak_times[event_key] = tuple(peak_times.values())
        selected_meta[event_key] = {
            "selected_cycle_utc": utc_text(chosen),
            "assumed_available_at_utc": utc_text(state["available_at"]),
            "availability_certified": bool(state["availability_certified"]),
            "complete_member_count": complete_count,
            "observed_member_count": expected_count,
            "source_artifact_sha256": state["source_artifact_sha256"],
        }

    rows: list[dict[str, Any]] = []
    for station, event_date, decision_text in sorted(prediction_keys):
        event_key = (station, event_date)
        peak_times = selected_peak_times.get(event_key)
        reason = missing_events.get(event_key)
        if peak_times is None:
            rows.append(
                {
                    "station": station,
                    "event_local_date": event_date,
                    "decision_time_utc": decision_text,
                    "gefs_predicted_peak_after_fraction": "",
                    "selected_cycle_utc": "",
                    "assumed_available_at_utc": "",
                    "availability_certified": "",
                    "complete_member_count": "",
                    "observed_member_count": "",
                    "source_artifact_sha256": "",
                    "missing_reason": reason or "no_selected_preday_cycle",
                }
            )
            continue
        decision = parse_utc(decision_text)
        meta = selected_meta[event_key]
        start, _ = fixed_lstd_event_window(
            event_date, int(rules[station]["standard_utc_offset_minutes"])
        )
        if parse_utc(meta["assumed_available_at_utc"]) > start:
            raise PeakPhaseError("selected preday cycle was not available by event-day start")
        fraction = future_peak_fraction(peak_times, decision)
        rows.append(
            {
                "station": station,
                "event_local_date": event_date,
                "decision_time_utc": decision_text,
                "gefs_predicted_peak_after_fraction": f"{fraction:.12g}",
                **meta,
                "missing_reason": "",
            }
        )

    if not rows:
        raise PeakPhaseError("no prediction keys were materialized")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = output_path.with_suffix(output_path.suffix + ".tmp")
    with temporary_path.open("wb") as raw_handle:
        compressed = gzip.GzipFile(
            filename="", mode="wb", fileobj=raw_handle, mtime=0
        )
        with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=OUTPUT_FIELDS)
            writer.writeheader()
            writer.writerows(rows)
    temporary_path.replace(output_path)

    counts: dict[str, dict[str, int]] = defaultdict(lambda: {"rows": 0, "feature_rows": 0})
    values_by_station: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        station = row["station"]
        counts[station]["rows"] += 1
        value = row["gefs_predicted_peak_after_fraction"]
        if value != "":
            counts[station]["feature_rows"] += 1
            values_by_station[station].append(float(value))
    coverage: dict[str, Any] = {}
    for station, station_counts in sorted(counts.items()):
        values = values_by_station[station]
        coverage[station] = {
            **station_counts,
            "coverage": station_counts["feature_rows"] / station_counts["rows"],
            "unique_feature_values": len(set(values)),
            "mean": (sum(values) / len(values)) if values else None,
        }

    output_size, output_hash = sha256_file(output_path)
    source_shards.sort(key=lambda x: x["path"])
    manifest = {
        "schema_version": 1,
        "experiment_id": "researcher3_gefs_future_peak_phase_v1",
        "feature": "gefs_predicted_peak_after_fraction",
        "feature_definition": (
            "For each station/event date, select the latest GEFS cycle whose "
            "assumed_available_at_utc is no later than fixed-LST day start; among "
            "members with all eight three-hourly values in that day, calculate the "
            "fraction whose earliest-tied daily forecast maximum is strictly "
            "after each decision timestamp."
        ),
        "historical_availability_status": "assumed_unverified",
        "gefs_source_commit": GEFS_SOURCE_COMMIT,
        "gefs_source_manifest_path": GEFS_SOURCE_MANIFEST,
        "gefs_source_manifest_sha256": source_manifest_hash,
        "stage1_panel_manifest_path": str(panel_manifest_path),
        "stage1_panel_manifest_bytes": panel_size,
        "stage1_panel_manifest_sha256": panel_hash,
        "settlement_rules_path": str(settlement_rules_path),
        "settlement_rules_sha256": SETTLEMENT_RULES_SHA256,
        "predictions_path": str(predictions_path),
        "predictions_sha256": sha256_file(predictions_path)[1],
        "key_count": len(rows),
        "coverage_by_station": coverage,
        "source_shards": source_shards,
        "absent_source_shards": sorted(set(absent_shards)),
        "output": {"path": str(output_path), "bytes": output_size, "sha256": output_hash},
        "labels_or_outcomes_read": False,
        "market_data_used": False,
    }
    manifest_path = output_path.with_suffix(output_path.suffix + ".manifest.json")
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worktree-root", type=Path, required=True)
    parser.add_argument("--repo-root", type=Path, required=True)
    parser.add_argument("--predictions", type=Path, required=True)
    parser.add_argument("--panel-root", type=Path, required=True)
    parser.add_argument("--settlement-rules", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = materialize_peak_phase(
        worktree_root=args.worktree_root,
        repo_root=args.repo_root,
        predictions_path=args.predictions,
        panel_root=args.panel_root,
        settlement_rules_path=args.settlement_rules,
        output_path=args.output,
    )
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
