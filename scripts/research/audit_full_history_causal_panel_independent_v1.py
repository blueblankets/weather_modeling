"""Independently audit sampled Stage-1 full-history causal panel decisions.

This auditor intentionally does not import the full-history materializer (or
the V2 panel builder).  It re-reads immutable/source-oriented artifacts and
checks the causal contract around a bounded sample of materialized decisions.
It never fits or scores a model and never reads Kalshi prices or payouts.

The audit is fail-closed.  A sampled row must have independently recoverable
forecast, observation, outcome, and LAV evidence.  ACIS daily maxima are
treated strictly as outcome-only proxy labels and must be unavailable at the
decision time.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import heapq
import json
import math
import os
import random
import statistics
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = ROOT / "reports/research/full_history_causal_training_panel_v1/FINAL_PANEL_AUDIT.json"
C1_STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
EXPECTED_MONTHS = tuple(
    f"{year:04d}-{month:02d}"
    for year in range(2018, 2027)
    for month in range(1, 13)
    if "2018-07" <= f"{year:04d}-{month:02d}" <= "2026-06"
)
FORECAST_MAX_STALENESS_HOURS = {
    "hrrr": 6.0,
    "hrrr_supp": 6.0,
    "gfs": 12.0,
    "gefs": 12.0,
}
FORECAST_MISSING_FIELDS = {
    "hrrr": "is_missing_hrrr",
    "hrrr_supp": "is_missing_hrrr_supp",
    "gfs": "is_missing_gfs",
    "gefs": "is_missing_gefs",
}
FORECAST_VALUE_FIELDS = {
    "hrrr": ("hrrr_remaining_max_f",),
    "gfs": ("gfs_remaining_max_f",),
    "gefs": ("gefs_mean_max_f", "gefs_std_max_f"),
    "hrrr_supp": (
        "hrrr_supp_dewpoint_f",
        "hrrr_supp_u_wind_ms",
        "hrrr_supp_v_wind_ms",
        "hrrr_supp_cloud_pct",
    ),
}
LAV_DELAY_MINUTES = 30
KEY_FIELDS = ("station", "event_local_date", "decision_time_utc")
OBS_QC_LOOKBACK_MINUTES = 10
OBS_QC_CONFIRMATION_WINDOW_MINUTES = 5
OBS_QC_MINIMUM_PRIOR = 3
OBS_QC_DEVIATION_F = 5.0
OBS_QC_CONFIRMATION_TOLERANCE_F = 2.0
OBS_MAX_STALENESS_HOURS = 3.0


class AuditError(RuntimeError):
    """Raised when source evidence cannot establish a causal invariant."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_json_bytes(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def parse_utc(value: str) -> datetime:
    if not value:
        raise AuditError("blank UTC timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise AuditError(f"invalid UTC timestamp: {value}") from exc
    if parsed.tzinfo is None:
        raise AuditError(f"timestamp lacks timezone: {value}")
    return parsed.astimezone(timezone.utc)


def format_utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def open_text(path: Path):
    return gzip.open(path, "rt", encoding="utf-8", newline="") if path.suffix == ".gz" else path.open("r", encoding="utf-8", newline="")


def iter_csv(path: Path) -> Iterator[dict[str, str]]:
    with open_text(path) as handle:
        yield from csv.DictReader(handle)


def read_csv(path: Path) -> list[dict[str, str]]:
    return list(iter_csv(path))


def iter_jsonl(path: Path) -> Iterator[dict[str, Any]]:
    with open_text(path) as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError as exc:
                raise AuditError(f"invalid JSONL at {path}:{line_number}") from exc
            if not isinstance(value, dict):
                raise AuditError(f"non-object JSONL row at {path}:{line_number}")
            yield value


def fixed_lst_bounds(event_local_date: str, rule: dict[str, Any]) -> tuple[datetime, datetime]:
    """Compute the 24-hour settlement window without calling project helpers."""
    try:
        fixed_offset = timezone(timedelta(minutes=int(rule["standard_utc_offset_minutes"])))
        local_midnight = datetime.combine(date.fromisoformat(event_local_date), datetime.min.time(), tzinfo=fixed_offset)
    except (KeyError, TypeError, ValueError) as exc:
        raise AuditError("invalid fixed-LST settlement rule") from exc
    start = local_midnight.astimezone(timezone.utc)
    return start, start + timedelta(hours=24)


def expected_lav_initialization(decision: datetime) -> datetime:
    """Frozen C1 rule: newest HH30 nominal archive object available after +30m."""
    cutoff = decision - timedelta(minutes=LAV_DELAY_MINUTES)
    candidate = cutoff.replace(minute=30, second=0, microsecond=0)
    if candidate > cutoff:
        candidate -= timedelta(hours=1)
    return candidate


def required_lav_valid_times(decision: datetime, settlement_end: datetime) -> list[datetime]:
    first = decision.replace(minute=0, second=0, microsecond=0)
    if first < decision:
        first += timedelta(hours=1)
    required: list[datetime] = []
    while first < settlement_end:
        required.append(first)
        first += timedelta(hours=1)
    if not required:
        raise AuditError("sampled decision has no remaining fixed-LST hourly horizon")
    return required


def _source_paths(root_or_file: Path, suffixes: tuple[str, ...]) -> list[Path]:
    if root_or_file.is_file():
        return [root_or_file]
    if not root_or_file.is_dir():
        raise AuditError(f"source path not found: {root_or_file}")
    return sorted(path for path in root_or_file.rglob("*") if path.is_file() and any(path.name.endswith(s) for s in suffixes))


def load_settlement_rules(path: Path) -> tuple[dict[str, Any], str]:
    if not path.is_file():
        raise AuditError(f"settlement rules missing: {path}")
    digest = sha256_file(path)
    document = json.loads(path.read_text(encoding="utf-8"))
    if document.get("window_operator") != "fixed_local_standard_time":
        raise AuditError("settlement rules are not fixed_local_standard_time")
    rules = document.get("rules")
    if not isinstance(rules, dict):
        raise AuditError("settlement rules document lacks rules mapping")
    return rules, digest


def discover_partitions(panel_root: Path, station: str | None = None, month: str | None = None) -> list[tuple[Path, Path]]:
    if not panel_root.is_dir():
        raise AuditError(f"panel root not found: {panel_root}")
    found: list[tuple[Path, Path]] = []
    for data_path in sorted(panel_root.rglob("training_view.csv.gz")):
        manifest_path = data_path.with_name("manifest.json")
        if not manifest_path.is_file():
            raise AuditError(f"partition data lacks manifest: {data_path}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        partition_id = str(manifest.get("partition_id", ""))
        if ":" not in partition_id:
            raise AuditError(f"invalid partition_id in {manifest_path}")
        p_station, p_month = partition_id.split(":", 1)
        if station and p_station != station:
            continue
        if month and p_month != month:
            continue
        found.append((data_path, manifest_path))
    if not found:
        raise AuditError("no matching station-month partitions found")
    return found


def validate_full_panel_layout(panel_root: Path) -> dict[str, Any]:
    """Require the exact all-eight, 96-month Stage-1 partition surface.

    ``panel_root`` is the partition root used by the existing CLI.  The build's
    top-level PANEL_MANIFEST.json therefore lives one directory above it.
    """
    expected = {(station, month) for station in C1_STATIONS for month in EXPECTED_MONTHS}
    found_data: dict[tuple[str, str], Path] = {}
    found_manifests: dict[tuple[str, str], Path] = {}
    for path in panel_root.rglob("training_view.csv.gz"):
        try:
            station_part = next(part for part in path.parts if part.startswith("station="))
            month_part = next(part for part in path.parts if part.startswith("month="))
        except StopIteration as exc:
            raise AuditError(f"partition data path lacks station/month keys: {path}") from exc
        key = (station_part.split("=", 1)[1], month_part.split("=", 1)[1])
        if key in found_data:
            raise AuditError(f"duplicate partition data file for {key}")
        found_data[key] = path
    for path in panel_root.rglob("manifest.json"):
        try:
            station_part = next(part for part in path.parts if part.startswith("station="))
            month_part = next(part for part in path.parts if part.startswith("month="))
        except StopIteration as exc:
            raise AuditError(f"partition manifest path lacks station/month keys: {path}") from exc
        key = (station_part.split("=", 1)[1], month_part.split("=", 1)[1])
        if key in found_manifests:
            raise AuditError(f"duplicate partition manifest for {key}")
        found_manifests[key] = path
    if set(found_data) != expected or set(found_manifests) != expected:
        missing_data = sorted(expected - set(found_data))
        missing_manifests = sorted(expected - set(found_manifests))
        extra_data = sorted(set(found_data) - expected)
        extra_manifests = sorted(set(found_manifests) - expected)
        raise AuditError(
            "all-eight partition surface mismatch: "
            f"expected={len(expected)} data={len(found_data)} manifests={len(found_manifests)} "
            f"missing_data={missing_data[:5]} missing_manifests={missing_manifests[:5]} "
            f"extra_data={extra_data[:5]} extra_manifests={extra_manifests[:5]}"
        )

    top_path = panel_root.parent / "PANEL_MANIFEST.json"
    if not top_path.is_file():
        raise AuditError(f"top PANEL_MANIFEST.json missing: {top_path}")
    top = json.loads(top_path.read_text(encoding="utf-8"))
    expected_count = len(expected)
    if top.get("verdict") != "PASS" or top.get("stage") != 1:
        raise AuditError("top PANEL_MANIFEST.json is not Stage-1 PASS")
    if top.get("model_scoring_performed") is not False:
        raise AuditError("top PANEL_MANIFEST.json does not affirm no model scoring")
    if set(top.get("stations", [])) != set(C1_STATIONS) or len(top.get("stations", [])) != len(C1_STATIONS):
        raise AuditError("top PANEL_MANIFEST.json does not bind exactly the corrected eight stations")
    if int(top.get("partition_count", -1)) != expected_count:
        raise AuditError(
            f"top PANEL_MANIFEST.json partition_count {top.get('partition_count')} != {expected_count}"
        )
    station_summaries = top.get("station_summaries")
    if not isinstance(station_summaries, dict) or set(station_summaries) != set(C1_STATIONS):
        raise AuditError("top PANEL_MANIFEST.json station_summaries do not bind exactly eight stations")
    for station in C1_STATIONS:
        summaries = station_summaries[station].get("partitions")
        if not isinstance(summaries, list) or len(summaries) != len(EXPECTED_MONTHS):
            raise AuditError(f"top PANEL_MANIFEST.json partition summary count mismatch: {station}")
        by_month = {str(item.get("month", "")): item for item in summaries}
        if set(by_month) != set(EXPECTED_MONTHS):
            raise AuditError(f"top PANEL_MANIFEST.json partition months mismatch: {station}")
        for month in EXPECTED_MONTHS:
            manifest = json.loads(found_manifests[(station, month)].read_text(encoding="utf-8"))
            summary = by_month[month]
            if int(summary.get("rows", -1)) != int(manifest.get("row_count", -2)):
                raise AuditError(f"top/partition row-count binding mismatch: {station}/{month}")
            if str(summary.get("sha256", "")) != str(manifest.get("output", {}).get("sha256", "")):
                raise AuditError(f"top/partition output SHA binding mismatch: {station}/{month}")
    return {"path": top_path, "sha256": sha256_file(top_path), "manifest": top}


def verify_partition_identity(data_path: Path, manifest_path: Path, rules_sha256: str) -> dict[str, Any]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("verdict") != "PASS" or manifest.get("stage") != 1:
        raise AuditError(f"partition manifest is not Stage-1 PASS: {manifest_path}")
    if manifest.get("model_scoring_performed") is not False:
        raise AuditError(f"partition manifest does not affirm no scoring: {manifest_path}")
    output = manifest.get("output")
    if not isinstance(output, dict):
        raise AuditError(f"partition manifest lacks output identity: {manifest_path}")
    if int(output.get("bytes", -1)) != data_path.stat().st_size:
        raise AuditError(f"partition byte identity mismatch: {data_path}")
    actual_sha = sha256_file(data_path)
    if output.get("sha256") != actual_sha:
        raise AuditError(f"partition SHA-256 mismatch: {data_path}")
    contract = manifest.get("contract")
    if not isinstance(contract, dict):
        raise AuditError(f"partition manifest lacks contract: {manifest_path}")
    expected_contract_sha = hashlib.sha256(canonical_json_bytes(contract)).hexdigest()
    if manifest.get("contract_sha256") != expected_contract_sha:
        raise AuditError(f"partition contract SHA-256 mismatch: {manifest_path}")
    if contract.get("settlement_rule_sha256") != rules_sha256:
        raise AuditError(f"partition settlement-rule identity mismatch: {manifest_path}")
    if contract.get("lav_primary_delay_minutes") != LAV_DELAY_MINUTES:
        raise AuditError(f"partition LAV delay contract drift: {manifest_path}")
    if contract.get("lav_older_run_fallback") is not False:
        raise AuditError(f"partition permits forbidden older LAV fallback: {manifest_path}")
    labels = contract.get("labels", {})
    if labels.get("role") != "outcome_only" or labels.get("market_authoritative") is not False:
        raise AuditError(f"partition label contract is not outcome-only proxy: {manifest_path}")
    return manifest


def scan_panel(partitions: list[tuple[Path, Path]], rules: dict[str, Any], rules_sha256: str) -> tuple[list[dict[str, str]], list[dict[str, Any]]]:
    rows: list[dict[str, str]] = []
    manifests: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for data_path, manifest_path in partitions:
        manifest = verify_partition_identity(data_path, manifest_path, rules_sha256)
        manifests.append(manifest)
        partition_rows = read_csv(data_path)
        if int(manifest.get("row_count", -1)) != len(partition_rows):
            raise AuditError(f"partition row_count mismatch: {data_path}")
        p_station, p_month = str(manifest["partition_id"]).split(":", 1)
        if p_station not in C1_STATIONS:
            raise AuditError(f"partition outside corrected C1 stations: {p_station}")
        if p_station not in rules:
            raise AuditError(f"no fixed-LST rule for {p_station}")
        embedded_rule = manifest["contract"].get("settlement_rule")
        if embedded_rule != rules[p_station]:
            raise AuditError(f"embedded settlement rule drift for {p_station}")
        for row in partition_rows:
            key = tuple(str(row.get(field, "")) for field in KEY_FIELDS)
            if any(not value for value in key):
                raise AuditError(f"blank panel key in {data_path}")
            if key in seen:
                raise AuditError(f"duplicate panel key: {key}")
            seen.add(key)
            station, event_date, decision_text = key
            if station != p_station or not event_date.startswith(p_month):
                raise AuditError(f"partition key disagrees with manifest: {key}")
            decision = parse_utc(decision_text)
            start, end = fixed_lst_bounds(event_date, rules[station])
            if not (start <= decision < end):
                raise AuditError(f"decision lies outside fixed-LST event day: {key}")
            # Every output row must bind to the same source identities recorded
            # in the partition manifest; this prevents silent source swapping.
            identities = manifest.get("source_identities", {})
            for source_name, field in (("forecast", "forecast_source_identity_sha256"), ("observations", "observation_source_identity_sha256"), ("labels", "label_source_identity_sha256")):
                if row.get(field) != identities.get(source_name):
                    raise AuditError(f"row/manifest source identity mismatch ({source_name}): {key}")
            rows.append(row)
    return rows, manifests


def scan_panel_bounded(
    partitions: list[tuple[Path, Path]],
    rules: dict[str, Any],
    rules_sha256: str,
    *,
    max_samples: int,
    seed: int,
) -> tuple[list[dict[str, str]], list[dict[str, Any]], dict[str, int]]:
    """Verify every panel row while retaining only a bounded deterministic sample.

    Station/month partitions are disjoint by contract.  Once a row's station and
    event-month are proven to match its partition, duplicate detection therefore
    needs only a partition-local key set rather than a 1.3M-row global set.
    Sampling is deterministic: one lowest-hash representative per
    (station,row_status) stratum, then lowest-hash global rows fill the remainder.
    """
    if max_samples <= 0:
        raise AuditError("max_samples must be positive")
    manifests: list[dict[str, Any]] = []
    stratum_best: dict[tuple[str, str], tuple[int, tuple[str, str, str], dict[str, str]]] = {}
    global_heap: list[tuple[int, tuple[str, str, str], dict[str, str]]] = []
    total_rows = complete_rows = explicit_missing_rows = 0

    def priority(kind: str, key: tuple[str, str, str]) -> int:
        payload = f"{seed}|{kind}|{'|'.join(key)}".encode("utf-8")
        return int.from_bytes(hashlib.sha256(payload).digest()[:8], "big")

    for data_path, manifest_path in partitions:
        manifest = verify_partition_identity(data_path, manifest_path, rules_sha256)
        manifests.append(manifest)
        p_station, p_month = str(manifest["partition_id"]).split(":", 1)
        if p_station not in C1_STATIONS:
            raise AuditError(f"partition outside corrected C1 stations: {p_station}")
        if p_station not in rules:
            raise AuditError(f"no fixed-LST rule for {p_station}")
        embedded_rule = manifest["contract"].get("settlement_rule")
        if embedded_rule != rules[p_station]:
            raise AuditError(f"embedded settlement rule drift for {p_station}")

        local_seen: set[tuple[str, str, str]] = set()
        partition_count = 0
        for row in iter_csv(data_path):
            partition_count += 1
            total_rows += 1
            key = tuple(str(row.get(field, "")) for field in KEY_FIELDS)
            if any(not value for value in key):
                raise AuditError(f"blank panel key in {data_path}")
            if key in local_seen:
                raise AuditError(f"duplicate panel key: {key}")
            local_seen.add(key)
            station, event_date, decision_text = key
            if station != p_station or not event_date.startswith(p_month):
                raise AuditError(f"partition key disagrees with manifest: {key}")
            decision = parse_utc(decision_text)
            start, end = fixed_lst_bounds(event_date, rules[station])
            if not (start <= decision < end):
                raise AuditError(f"decision lies outside fixed-LST event day: {key}")
            identities = manifest.get("source_identities", {})
            for source_name, field in (
                ("forecast", "forecast_source_identity_sha256"),
                ("observations", "observation_source_identity_sha256"),
                ("labels", "label_source_identity_sha256"),
            ):
                if row.get(field) != identities.get(source_name):
                    raise AuditError(f"row/manifest source identity mismatch ({source_name}): {key}")

            status = row.get("row_status", "complete")
            if status == "complete":
                complete_rows += 1
            elif status == "explicit_missing":
                explicit_missing_rows += 1

            stratum = (station, status)
            s_priority = priority(f"stratum:{station}:{status}", key)
            current = stratum_best.get(stratum)
            if current is None or (s_priority, key) < (current[0], current[1]):
                stratum_best[stratum] = (s_priority, key, dict(row))

            g_priority = priority("global", key)
            item = (-g_priority, key, dict(row))
            if len(global_heap) < max_samples:
                heapq.heappush(global_heap, item)
            elif item > global_heap[0]:
                heapq.heapreplace(global_heap, item)

        if int(manifest.get("row_count", -1)) != partition_count:
            raise AuditError(f"partition row_count mismatch: {data_path}")

    if total_rows == 0:
        raise AuditError("no panel rows are eligible for direct-source sampling")
    selected: list[dict[str, str]] = []
    selected_keys: set[tuple[str, str, str]] = set()
    for stratum in sorted(stratum_best):
        if len(selected) >= max_samples:
            break
        _, key, row = stratum_best[stratum]
        selected.append(row)
        selected_keys.add(key)
    global_candidates = sorted(
        ((-neg_priority, key, row) for neg_priority, key, row in global_heap),
        key=lambda item: (item[0], item[1]),
    )
    for _, key, row in global_candidates:
        if len(selected) >= max_samples:
            break
        if key in selected_keys:
            continue
        selected.append(row)
        selected_keys.add(key)
    selected.sort(key=lambda row: tuple(row[field] for field in KEY_FIELDS))
    return selected, manifests, {
        "eligible_rows": total_rows,
        "eligible_complete_rows": complete_rows,
        "eligible_explicit_missing_rows": explicit_missing_rows,
    }


def load_forecast_records(
    path: Path,
    sample_stations: set[str],
    months: set[str],
    expected_output_sha_by_station: dict[str, str] | None = None,
    sample_decisions_by_station: dict[str, list[datetime]] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    records: list[dict[str, Any]] = []
    source_hashes: dict[str, str] = {}
    sources = _source_paths(path, (".csv", ".csv.gz"))
    if path.is_dir():
        named_forecasts = [source for source in sources if "forecast" in source.name.lower()]
        if named_forecasts:
            sources = named_forecasts
    for source in sources:
        # Avoid reading unrelated station/month shards when path names expose them.
        name = source.as_posix()
        if "station=" in name and not any(f"station={s}" in name for s in sample_stations):
            continue
        if "/months/" in name and not any(f"/months/{m}/" in name for m in months):
            continue
        source_stations: set[str] = set()
        for row in iter_csv(source):
            station = str(row.get("station", ""))
            if station not in sample_stations:
                continue
            source_stations.add(station)
            cycle_text = str(row.get("cycle_utc", ""))
            availability_text = str(row.get("assumed_available_at_utc", ""))
            if not cycle_text or not availability_text:
                continue
            cycle = parse_utc(cycle_text)
            model = str(row.get("model", ""))
            if sample_decisions_by_station is not None:
                decisions = sample_decisions_by_station.get(station, [])
                max_stale = FORECAST_MAX_STALENESS_HOURS.get(model)
                if max_stale is None:
                    continue
                if not any(
                    decision - timedelta(hours=max_stale) <= cycle <= decision
                    for decision in decisions
                ):
                    continue
            valid_text = str(row.get("valid_time_utc", ""))
            value_text = str(row.get("value", ""))
            if not valid_text or not value_text:
                continue
            try:
                numeric_value = float(value_text)
            except ValueError as exc:
                raise AuditError(f"invalid forecast value in direct source: {source}") from exc
            records.append({
                **row,
                "_cycle": cycle,
                "_available": parse_utc(availability_text),
                "_valid": parse_utc(valid_text),
                "_value": numeric_value,
            })
        for station in source_stations:
            if station in source_hashes:
                raise AuditError(f"multiple direct forecast source files for sampled station: {station}")
            digest = sha256_file(source)
            expected = (expected_output_sha_by_station or {}).get(station)
            if expected and digest != expected:
                raise AuditError(
                    f"direct forecast source SHA mismatch for {station}: source={digest} top_manifest={expected}"
                )
            source_hashes[station] = digest
    if not records:
        raise AuditError("no usable forecast source records for sample")
    missing_sources = sample_stations - set(source_hashes)
    if missing_sources:
        raise AuditError(f"no direct forecast source file for sampled stations: {sorted(missing_sources)}")
    return records, source_hashes


def reconstruct_forecast_cycles(records: list[dict[str, Any]], station: str, decision: datetime) -> dict[str, dict[str, Any]]:
    by_model: dict[str, dict[datetime, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    for row in records:
        if row.get("station") != station:
            continue
        cycle = row["_cycle"]
        available = row["_available"]
        model = str(row.get("model", ""))
        if model in FORECAST_MAX_STALENESS_HOURS and cycle <= decision and available <= decision:
            by_model[model][cycle].append(row)
    selected: dict[str, dict[str, Any]] = {}
    for model, max_staleness in FORECAST_MAX_STALENESS_HOURS.items():
        lower = decision - timedelta(hours=max_staleness)
        candidates = [cycle for cycle in by_model.get(model, {}) if lower <= cycle <= decision]
        if not candidates:
            continue
        cycle = max(candidates)
        selected_rows = by_model[model][cycle]
        if any(r["_available"] > decision for r in selected_rows):
            raise AuditError(f"selected {model} cycle is not wholly available by decision")
        availability_times = {r["_available"] for r in selected_rows}
        if len(availability_times) != 1:
            raise AuditError(f"selected {model} cycle has inconsistent direct-source availability identity")
        if decision - cycle > timedelta(hours=max_staleness):
            raise AuditError(f"selected {model} cycle exceeds configured max staleness")
        grids = {str(r.get("source_grid_identity_sha256", "")) for r in selected_rows}
        if len(grids) != 1 or not next(iter(grids)):
            raise AuditError(f"selected {model} cycle lacks a unique direct-source grid identity")
        selected[model] = {"cycle": cycle, "rows": selected_rows, "grid_identity": next(iter(grids))}
    return selected


def _std_population(values: list[float]) -> float:
    mean = sum(values) / len(values)
    return math.sqrt(sum((value - mean) ** 2 for value in values) / len(values))


def reconstruct_forecast_features(
    selected: dict[str, dict[str, Any]],
    decision: datetime,
    day_start: datetime,
    day_end: datetime,
) -> dict[str, float | int | None]:
    result: dict[str, float | int | None] = {}
    deterministic_maxima: list[float] = []
    for model, field in (("hrrr", "hrrr_remaining_max_f"), ("gfs", "gfs_remaining_max_f")):
        bundle = selected.get(model)
        value: float | None = None
        if bundle:
            candidates = [
                r["_value"] for r in bundle["rows"]
                if str(r.get("variable", "")) == "temperature_2m"
                and not str(r.get("member", ""))
                and day_start <= r["_valid"] < day_end
                and decision < r["_valid"]
            ]
            if candidates:
                value = max(candidates)
                deterministic_maxima.append(value)
        result[field] = value

    supp = selected.get("hrrr_supp")
    for variable, field in (
        ("dewpoint_2m", "hrrr_supp_dewpoint_f"),
        ("u_wind_10m", "hrrr_supp_u_wind_ms"),
        ("v_wind_10m", "hrrr_supp_v_wind_ms"),
        ("total_cloud_cover", "hrrr_supp_cloud_pct"),
    ):
        current: float | None = None
        if supp:
            prior = sorted(
                (r["_valid"], r["_value"])
                for r in supp["rows"]
                if str(r.get("variable", "")) == variable
                and not str(r.get("member", ""))
                and r["_valid"] <= decision
            )
            if prior:
                current = prior[-1][1]
        result[field] = current

    gefs = selected.get("gefs")
    member_maxima: list[float] = []
    if gefs:
        by_member: dict[str, list[float]] = defaultdict(list)
        for source_row in gefs["rows"]:
            member = str(source_row.get("member", ""))
            if (
                str(source_row.get("variable", "")) == "temperature_2m"
                and member
                and day_start <= source_row["_valid"] < day_end
                and decision < source_row["_valid"]
            ):
                by_member[member].append(source_row["_value"])
        member_maxima = [max(values) for values in by_member.values() if values]
    result["gefs_mean_max_f"] = sum(member_maxima) / len(member_maxima) if member_maxima else None
    result["gefs_std_max_f"] = (
        _std_population(member_maxima) if len(member_maxima) > 1
        else (0.0 if len(member_maxima) == 1 else None)
    )
    if result["gefs_mean_max_f"] is not None:
        deterministic_maxima.append(float(result["gefs_mean_max_f"]))
    result["consensus_remaining_max_f"] = (
        sum(deterministic_maxima) / len(deterministic_maxima) if deterministic_maxima else None
    )
    result["model_disagreement_std_f"] = (
        _std_population(deterministic_maxima) if len(deterministic_maxima) > 1 else None
    )
    return result


def load_observation_records(
    path: Path,
    rules: dict[str, Any],
    sample_stations: set[str],
    sample_months: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Load direct normalized observations or reconstruct accepted raw NCEI rows.

    A CSV source is considered a direct source object when it carries observed
    and assumed-available timestamps.  For the real NCEI recovery root, raw
    Page-2 and five-minute files are selected only through terminal_records.jsonl
    and parsed here rather than through project normalization code.
    """
    records: list[dict[str, Any]] = []
    csv_sources = _source_paths(path, (".csv", ".csv.gz")) if path.is_file() or path.is_dir() else []
    if path.is_dir():
        named_observations = [source for source in csv_sources if "observation" in source.name.lower()]
        if named_observations:
            csv_sources = named_observations
    for source in csv_sources:
        for row in iter_csv(source):
            if row.get("station") not in sample_stations:
                continue
            observed = row.get("observation_time_utc")
            available = row.get("assumed_available_at_utc")
            if observed and available:
                parsed_observed = parse_utc(observed)
                if sample_months and parsed_observed.strftime("%Y-%m") not in sample_months:
                    continue
                records.append({**row, "_observed": parsed_observed, "_available": parse_utc(available)})
    if records:
        return records

    root = path if path.is_dir() else path.parent
    ledger = root / "terminal_records.jsonl"
    if not ledger.is_file():
        raise AuditError("observation source has neither normalized records nor terminal NCEI ledger")
    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in iter_jsonl(ledger):
        ledger_month = str(row.get("month", row.get("target_month", "")))
        product = str(row.get("product", row.get("source_product", ""))).lower()
        if (
            row.get("station") in sample_stations
            and product in {"page2", "five_minute"}
            and (not sample_months or not ledger_month or ledger_month in sample_months)
        ):
            grouped[(str(row["station"]), ledger_month, product)].append(row)
    selected_sources: list[dict[str, Any]] = []
    station_months = sorted({(station, month) for station, month, _ in grouped})
    for station, month in station_months:
        terminal: dict[str, dict[str, Any]] = {}
        for product in ("page2", "five_minute"):
            candidates = grouped.get((station, month, product), [])
            if not candidates:
                continue
            statuses = {
                "ok" if row.get("event") == "accepted" else str(row.get("status", ""))
                for row in candidates
            }
            if len(statuses) != 1:
                raise AuditError(
                    f"conflicting NCEI terminal statuses: {station}/{month}/{product} {sorted(statuses)}"
                )
            terminal[product] = sorted(
                candidates, key=lambda item: str(item.get("recorded_at_utc", ""))
            )[-1]
        # Independently reproduce corrected-C0 selection: an accepted Page2
        # object is authoritative for the entire station-month. Five-minute is
        # considered only when Page2 for that month is non-ok or absent.
        page2 = terminal.get("page2")
        five = terminal.get("five_minute")
        page2_ok = page2 is not None and (
            page2.get("event") == "accepted" or page2.get("status") == "ok"
        )
        five_ok = five is not None and (
            five.get("event") == "accepted" or five.get("status") == "ok"
        )
        if page2_ok:
            selected_sources.append(page2)
        elif five_ok:
            selected_sources.append(five)
    if not selected_sources:
        raise AuditError("NCEI terminal ledger has no accepted Page2/five-minute sample objects")
    t_pattern = __import__("re").compile(r"(?:^| )T([01])(\d{3})([01])(\d{3})(?: |$)")
    by_timestamp: dict[tuple[str, datetime], dict[str, Any]] = {}
    for meta in selected_sources:
        station = str(meta["station"])
        product = str(meta.get("product", meta.get("source_product", ""))).lower()
        stored = root / str(meta.get("stored_object_path", ""))
        if not stored.is_file():
            raise AuditError(f"accepted NCEI object missing: {stored}")
        expected_sha = str(meta.get("stored_object_sha256", ""))
        if not expected_sha:
            raise AuditError(f"accepted NCEI object lacks stored SHA-256: {stored}")
        if sha256_file(stored) != expected_sha:
            raise AuditError(f"accepted NCEI object SHA mismatch: {stored}")
        offset_minutes = int(rules[station]["standard_utc_offset_minutes"])
        # local = UTC + offset => UTC = local - offset
        utc_delta = timedelta(minutes=-offset_minutes)
        source_rows: dict[datetime, dict[str, Any]] = {}
        source_values: dict[datetime, float] = {}
        source_conflicts: set[datetime] = set()
        with gzip.open(stored, "rt", encoding="ascii", errors="replace") if stored.suffix == ".gz" else stored.open("r", encoding="ascii", errors="replace") as handle:
            physical_lines = iter(enumerate(handle, start=1))
            for line_number, line in physical_lines:
                if product == "page2":
                    text = line.rstrip("\r\n")
                    if len(text) < 103:
                        try:
                            next_line_number, next_line = next(physical_lines)
                        except StopIteration as exc:
                            raise AuditError(
                                f"Page-2 short record is not followed by a complete duplicate: "
                                f"{stored}:{line_number} length={len(text)}"
                            ) from exc
                        next_text = next_line.rstrip("\r\n")
                        if (
                            not text
                            or len(next_text) < 103
                            or not next_text.startswith(text)
                            or next_text[5:9] != station
                        ):
                            raise AuditError(
                                f"Page-2 short record is not an exact prefix of the next complete "
                                f"station record: {stored}:{line_number} length={len(text)} "
                                f"next_line={next_line_number} next_length={len(next_text)}"
                            )
                        line = next_line
                    if line[5:9] != station:
                        raise AuditError(f"Page-2 station substitution in accepted source: {stored}")
                    try:
                        local_dt = datetime.strptime(line[13:25], "%Y%m%d%H%M")
                    except ValueError as exc:
                        raise AuditError(f"invalid Page-2 local date/time in accepted source: {stored}") from exc
                else:
                    if len(line) < 29 or line[5:9] != station:
                        continue
                    try:
                        local_dt = datetime.strptime(line[13:25], "%Y%m%d%H%M")
                    except ValueError:
                        continue
                observed = (local_dt + utc_delta).replace(tzinfo=timezone.utc)
                if sample_months and local_dt.strftime("%Y-%m") not in sample_months:
                    continue
                value: float | None = None
                if product == "page2":
                    utc_clock = line[25:29]
                    if len(utc_clock) != 4 or not utc_clock.isdigit() or observed.strftime("%H%M") != utc_clock:
                        raise AuditError(f"Page-2 local/UTC clock mismatch in accepted source: {stored}")
                    token = line[93:98].strip().strip("[] ")
                    if token and token.upper() != "M":
                        try:
                            value = float(token)
                        except ValueError:
                            value = None
                elif product == "five_minute":
                    matches = list(t_pattern.finditer(line))
                    if len(matches) == 1:
                        sign = -1.0 if matches[0].group(1) == "1" else 1.0
                        celsius = sign * int(matches[0].group(2)) / 10.0
                        value = celsius * 9.0 / 5.0 + 32.0
                if value is None or not math.isfinite(value) or not -100 <= value <= 150:
                    continue
                available = observed + timedelta(minutes=15)
                record = {
                    "station": station,
                    "observation_time_utc": format_utc(observed),
                    "assumed_available_at_utc": format_utc(available),
                    "value": str(value),
                    "source_product": product,
                    "_observed": observed,
                    "_available": available,
                }
                if observed in source_conflicts:
                    continue
                if observed in source_values:
                    if abs(source_values[observed] - value) <= 1e-9:
                        continue
                    source_conflicts.add(observed)
                    source_values.pop(observed, None)
                    source_rows.pop(observed, None)
                    continue
                source_values[observed] = value
                source_rows[observed] = record
        for observed, record in source_rows.items():
            key = (station, observed)
            if key in by_timestamp:
                raise AuditError(
                    f"cross-month duplicate observation timestamp: {station} {format_utc(observed)}"
                )
            by_timestamp[key] = record
    records = sorted(by_timestamp.values(), key=lambda row: (str(row["station"]), row["_observed"]))
    if not records:
        raise AuditError("no temperature observations reconstructed from accepted NCEI objects")
    return records


def apply_observation_qc_independent(
    rows: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Reproduce corrected-C0 causal isolated-spike QC without project helpers."""
    ordered = sorted(rows, key=lambda row: row["_observed"])
    lookback = timedelta(minutes=OBS_QC_LOOKBACK_MINUTES)
    confirmation_window = timedelta(minutes=OBS_QC_CONFIRMATION_WINDOW_MINUTES)
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    for position, candidate in enumerate(ordered):
        candidate_value = float(candidate["value"])
        lower = candidate["_observed"] - lookback
        prior: list[float] = []
        for prior_position in range(position - 1, -1, -1):
            previous = ordered[prior_position]
            if previous["_observed"] < lower:
                break
            prior.append(float(previous["value"]))
        if len(prior) < OBS_QC_MINIMUM_PRIOR:
            accepted.append(candidate)
            continue
        if abs(candidate_value - statistics.median(prior)) <= OBS_QC_DEVIATION_F:
            accepted.append(candidate)
            continue
        upper = candidate["_observed"] + confirmation_window
        confirmed = False
        for later_position in range(position + 1, len(ordered)):
            later = ordered[later_position]
            if later["_observed"] > upper:
                break
            if abs(float(later["value"]) - candidate_value) <= OBS_QC_CONFIRMATION_TOLERANCE_F:
                confirmed = True
                break
        (accepted if confirmed else rejected).append(candidate)
    return accepted, rejected


def reconstruct_current_observation(
    records: list[dict[str, Any]], station: str, decision: datetime, start: datetime, end: datetime
) -> dict[str, Any] | None:
    eligible = [r for r in records if r.get("station") == station and start <= r["_observed"] < end and r["_observed"] <= decision and r["_available"] <= decision]
    if not eligible:
        return None
    quality_rows, _ = apply_observation_qc_independent(eligible)
    fresh = [
        row for row in quality_rows
        if decision - row["_observed"] <= timedelta(hours=OBS_MAX_STALENESS_HOURS)
    ]
    if not fresh:
        return None
    chosen = max(fresh, key=lambda r: (r["_observed"], r["_available"], str(r.get("source_product", ""))))
    if chosen["_observed"] > decision or chosen["_available"] > decision:
        raise AuditError("future observation selected")
    return chosen


def load_outcomes(path: Path, sample_stations: set[str]) -> dict[tuple[str, str], dict[str, str]]:
    outcomes: dict[tuple[str, str], dict[str, str]] = {}
    sources: list[Path]
    if path.is_file():
        sources = [path]
    else:
        sources = sorted(path.rglob("daily_max_*.csv"))
        if not sources:
            sources = _source_paths(path, (".csv", ".csv.gz"))
    for source in sources:
        for row in read_csv(source):
            station = str(row.get("station", ""))
            event_date = str(row.get("event_local_date", row.get("date", row.get("local_date", ""))))
            if station not in sample_stations or not event_date:
                continue
            key = (station, event_date)
            if key in outcomes:
                raise AuditError(f"duplicate outcome key: {key}")
            outcomes[key] = row
    if not outcomes:
        raise AuditError("no outcome rows found for sample stations")
    return outcomes


def outcome_value(row: dict[str, str]) -> str:
    for field in ("settlement_max_temp_f", "daily_max_temp_f", "max_temp_f", "label_max_temp_f", "maxt", "value"):
        value = str(row.get(field, "")).strip()
        if value:
            return value
    raise AuditError("outcome source row lacks daily maximum value")


def load_lav_index(path: Path, stations: set[str]) -> dict[tuple[str, datetime], dict[str, Any]]:
    index: dict[tuple[str, datetime], dict[str, Any]] = {}
    sources: list[Path] = []
    if path.is_file():
        sources = [path]
    elif path.is_dir():
        sources = sorted(path.rglob("*.jsonl.gz")) + sorted(path.rglob("*.jsonl"))
    if not sources:
        raise AuditError("no LAV extracted JSONL source objects found")
    for source in sources:
        for row in iter_jsonl(source):
            station = str(row.get("station", ""))
            if station not in stations:
                continue
            model_initialization = parse_utc(str(row.get("model_initialization_utc", "")))
            nominal_text = str(row.get("archive_nominal_time_utc", ""))
            nominal = parse_utc(nominal_text) if nominal_text else model_initialization
            if nominal != model_initialization:
                if nominal.minute == 30 and model_initialization.minute == 0:
                    # Independently reproduce exact frozen-C1 eligibility. The
                    # preserved early archive contains HH30 archive objects with
                    # embedded HH00 model initializations; do not relabel those
                    # as C1 HH30 runs.
                    continue
                raise AuditError(
                    f"LAV archive/model initialization disagreement: {station} "
                    f"{model_initialization} vs {nominal}"
                )
            if nominal.minute != 30:
                raise AuditError(f"LAV object is not HH30 nominal archive time: {station} {nominal}")
            # The frozen C1 selection is by the hourly HH30 archive object.
            key = (station, nominal)
            if key in index:
                raise AuditError(f"duplicate LAV station/HH30 source row: {station} {nominal}")
            valid_times = [parse_utc(str(v)) for v in row.get("valid_times_utc", [])]
            values = list(row.get("temperature_2m_f", []))
            if len(valid_times) != len(values) or len(valid_times) != len(set(valid_times)):
                raise AuditError(f"invalid LAV valid-time vector: {station} {nominal}")
            numeric_valid_times = {
                valid for valid, value in zip(valid_times, values, strict=True)
                if value is not None
                and str(value).strip() != ""
                and math.isfinite(float(value))
            }
            index[key] = {
                **row,
                "_nominal": nominal,
                "_valid_times": set(valid_times),
                "_numeric_valid_times": numeric_valid_times,
            }
    if not index:
        raise AuditError("LAV sources contain no sample-station rows")
    return index


def _float_equal(left: str, right: str, tolerance: float = 1e-6) -> bool:
    try:
        return abs(float(left) - float(right)) <= tolerance
    except (TypeError, ValueError):
        return False


def audit_sample_row(
    row: dict[str, str],
    rules: dict[str, Any],
    forecast_records: list[dict[str, Any]],
    observation_records: list[dict[str, Any]],
    outcomes: dict[tuple[str, str], dict[str, str]],
    lav_index: dict[tuple[str, datetime], dict[str, Any]],
) -> dict[str, Any]:
    station = row["station"]
    event_date = row["event_local_date"]
    decision = parse_utc(row["decision_time_utc"])
    start, end = fixed_lst_bounds(event_date, rules[station])
    if not (start <= decision < end):
        raise AuditError("sample decision violates fixed-LST day bounds")

    cycles = reconstruct_forecast_cycles(forecast_records, station, decision)
    forecast_features = reconstruct_forecast_features(cycles, decision, start, end)
    for model, bundle in cycles.items():
        selected = bundle["cycle"]
        panel_field = f"{model}_selected_cycle_utc"
        if row.get(panel_field) and parse_utc(row[panel_field]) != selected:
            raise AuditError(f"panel/source selected-cycle mismatch: {model}")
        grid_field = f"{model}_selected_grid_identity_sha256"
        if row.get(grid_field) and row[grid_field] != bundle["grid_identity"]:
            raise AuditError(f"panel/source selected-grid identity mismatch: {model}")
    for model, missing_field in FORECAST_MISSING_FIELDS.items():
        raw_missing = str(row.get(missing_field, "")).strip()
        if raw_missing == "":
            raise AuditError(f"panel row lacks forecast missingness field: {missing_field}")
        expected_missing = int(model not in cycles)
        try:
            observed_missing = int(float(raw_missing))
        except ValueError as exc:
            raise AuditError(f"non-numeric forecast missingness field: {missing_field}") from exc
        if observed_missing != expected_missing:
            raise AuditError(f"panel/source forecast missingness mismatch: {model}")
    for field, expected_value in forecast_features.items():
        panel_value = str(row.get(field, "")).strip()
        if expected_value is None:
            if panel_value:
                raise AuditError(f"panel forecast value present without direct-source support: {field}")
        elif not panel_value or not _float_equal(panel_value, str(expected_value), tolerance=0.011):
            raise AuditError(f"panel/direct-source forecast value mismatch: {field}")

    observation = reconstruct_current_observation(observation_records, station, decision, start, end)
    if observation is None:
        if str(row.get("current_temp_f", "")).strip():
            raise AuditError("panel current_temp_f present without a causal fresh source observation")
    else:
        if row.get("current_observation_time_utc") and parse_utc(row["current_observation_time_utc"]) != observation["_observed"]:
            raise AuditError("panel/source current observation timestamp mismatch")
        if row.get("current_observation_assumed_available_at_utc") and parse_utc(row["current_observation_assumed_available_at_utc"]) != observation["_available"]:
            raise AuditError("panel/source observation availability mismatch")
        if not row.get("current_temp_f") or not _float_equal(row["current_temp_f"], str(observation.get("value", "")), tolerance=0.011):
            raise AuditError("panel current_temp_f does not match independently selected observation")

    outcome = outcomes.get((station, event_date))
    if outcome is None:
        raise AuditError(f"missing outcome source row for {station} {event_date}")
    source_value = outcome_value(outcome)
    if row.get("label_max_temp_f") and not _float_equal(row["label_max_temp_f"], source_value, tolerance=0.011):
        raise AuditError("panel label does not match outcome source")
    label_available_text = row.get("label_available_at_utc", "")
    if not label_available_text:
        raise AuditError("panel label availability is blank")
    label_available = parse_utc(label_available_text)
    if label_available <= decision:
        raise AuditError("outcome label was available at/before decision")
    if row.get("label_authoritative_for_kalshi", "").strip().lower() not in ("false", "0"):
        raise AuditError("ACIS proxy label is not marked non-authoritative")

    expected_init = expected_lav_initialization(decision)
    expected_available = expected_init + timedelta(minutes=LAV_DELAY_MINUTES)
    if expected_available > decision:
        raise AuditError("expected LAV initialization is not available by decision")
    panel_init = row.get("lav_selected_initialization_utc", "")
    if not panel_init or parse_utc(panel_init) != expected_init:
        raise AuditError("panel LAV initialization is not exact frozen HH30 selection")
    panel_available = row.get("lav_selected_availability_time_utc", "")
    if not panel_available or parse_utc(panel_available) != expected_available:
        raise AuditError("panel LAV availability is not initialization+30 minutes")
    required = required_lav_valid_times(decision, end)
    if row.get("lav_required_valid_count") and int(row["lav_required_valid_count"]) != len(required):
        raise AuditError("panel LAV required-valid count mismatch")
    lav = lav_index.get((station, expected_init))
    source_available_count = 0
    source_complete = False
    if lav is not None:
        source_available_count = sum(value in lav["_numeric_valid_times"] for value in required)
        source_complete = source_available_count == len(required)
    panel_available_count = int(row.get("lav_available_required_count", "0") or 0)
    panel_complete = row.get("lav_coverage_complete", "").strip().lower() in ("true", "1")
    if panel_complete and not source_complete:
        raise AuditError(f"LAV source lacks required hourly valid times: {station} {event_date}")
    if panel_available_count != source_available_count:
        raise AuditError("panel LAV available-valid count mismatch")
    panel_missing = str(row.get("is_missing_lav", "")).strip() in ("1", "1.0", "true")
    if panel_complete != source_complete or panel_missing == source_complete:
        raise AuditError("panel/source LAV missingness or completeness mismatch")

    return {
        "key": {field: row[field] for field in KEY_FIELDS},
        "fixed_lst_start_utc": format_utc(start),
        "fixed_lst_end_utc": format_utc(end),
        "row_status": row.get("row_status", ""),
        "missing_reason": row.get("missing_reason", ""),
        "forecast_selected_cycles": {name: format_utc(value["cycle"]) for name, value in sorted(cycles.items())},
        "forecast_selected_grid_identities": {name: value["grid_identity"] for name, value in sorted(cycles.items())},
        "forecast_reconstructed_values": forecast_features,
        "current_observation_time_utc": format_utc(observation["_observed"]) if observation else "",
        "current_observation_available_at_utc": format_utc(observation["_available"]) if observation else "",
        "label_available_at_utc": format_utc(label_available),
        "label_role": "outcome_only_proxy",
        "lav_initialization_utc": format_utc(expected_init),
        "lav_available_at_utc": format_utc(expected_available),
        "lav_required_hour_count": len(required),
        "verdict": "PASS",
    }


def choose_sample(rows: list[dict[str, str]], max_samples: int, seed: int) -> list[dict[str, str]]:
    if max_samples <= 0:
        raise AuditError("max_samples must be positive")
    # Explicit-missing rows are deliberately eligible.  Direct reconstruction
    # below distinguishes source-absent cases instead of sampling only complete
    # rows and thereby hiding structural missingness errors.
    eligible_rows = list(rows)
    if not eligible_rows:
        raise AuditError("no panel rows are eligible for direct-source sampling")
    if len(eligible_rows) <= max_samples:
        return list(eligible_rows)
    # Stratify by station and structural row status first, so explicit-missing
    # rows cannot disappear from a bounded audit sample when they exist.
    rng = random.Random(seed)
    by_stratum: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    for row in eligible_rows:
        by_stratum[(row["station"], row.get("row_status", "complete"))].append(row)
    selected: list[dict[str, str]] = []
    for stratum in sorted(by_stratum):
        candidates = sorted(by_stratum[stratum], key=lambda r: (r["event_local_date"], r["decision_time_utc"]))
        if candidates and len(selected) < max_samples:
            selected.append(candidates[rng.randrange(len(candidates))])
    selected_keys = {tuple(r[field] for field in KEY_FIELDS) for r in selected}
    remainder = [r for r in eligible_rows if tuple(r[field] for field in KEY_FIELDS) not in selected_keys]
    rng.shuffle(remainder)
    selected.extend(remainder[: max_samples - len(selected)])
    return sorted(selected, key=lambda r: tuple(r[field] for field in KEY_FIELDS))


def run_audit(
    *,
    panel_root: Path,
    settlement_rules_path: Path,
    forecast_records_path: Path,
    observation_records_path: Path,
    outcome_root: Path,
    lav_root: Path,
    max_samples: int,
    seed: int = 0,
    station: str | None = None,
    month: str | None = None,
) -> dict[str, Any]:
    rules, rules_sha = load_settlement_rules(settlement_rules_path)
    top_binding = validate_full_panel_layout(panel_root)
    partitions = discover_partitions(panel_root, station=station, month=month)
    sample, manifests, panel_stats = scan_panel_bounded(
        partitions,
        rules,
        rules_sha,
        max_samples=max_samples,
        seed=seed,
    )
    sample_stations = {row["station"] for row in sample}
    sample_months = {row["event_local_date"][:7] for row in sample}
    sample_decisions_by_station: dict[str, list[datetime]] = defaultdict(list)
    for row in sample:
        sample_decisions_by_station[row["station"]].append(parse_utc(row["decision_time_utc"]))
    top_manifest = top_binding["manifest"]
    expected_forecast_sha_by_station = {
        station_name: str(top_manifest["station_summaries"][station_name]["forecast"]["sha256"])
        for station_name in sample_stations
    }
    forecast, forecast_source_hashes = load_forecast_records(
        forecast_records_path,
        sample_stations,
        sample_months,
        expected_forecast_sha_by_station,
        sample_decisions_by_station,
    )
    observations = load_observation_records(observation_records_path, rules, sample_stations, sample_months)
    outcomes = load_outcomes(outcome_root, sample_stations)
    lav = load_lav_index(lav_root, sample_stations)
    audited = [audit_sample_row(row, rules, forecast, observations, outcomes, lav) for row in sample]
    return {
        "schema_version": 1,
        "audit": "full_history_causal_panel_independent_v1",
        "verdict": "PASS",
        "stage": 1,
        "model_scoring_performed": False,
        "kalshi_prices_or_payouts_read": False,
        "independent_of_materializer_implementation": True,
        "top_panel_manifest": {
            "path": top_binding["path"].as_posix(),
            "sha256": top_binding["sha256"],
            "station_count": len(top_manifest["stations"]),
            "partition_count": int(top_manifest["partition_count"]),
        },
        "settlement_rules": {"path": settlement_rules_path.as_posix(), "sha256": rules_sha, "operator": "fixed_local_standard_time"},
        "partition_count": len(partitions),
        "partition_rows_scanned_for_duplicate_keys": panel_stats["eligible_rows"],
        "duplicate_key_count": 0,
        "partition_identities": [
            {
                "partition_id": manifest["partition_id"],
                "contract_sha256": manifest["contract_sha256"],
                "output_sha256": manifest["output"]["sha256"],
                "output_bytes": manifest["output"]["bytes"],
            }
            for manifest in manifests
        ],
        "sample_policy": {
            "max_samples": max_samples,
            "seed": seed,
            "eligible_rows": panel_stats["eligible_rows"],
            "eligible_complete_rows": panel_stats["eligible_complete_rows"],
            "eligible_explicit_missing_rows": panel_stats["eligible_explicit_missing_rows"],
            "sampled_rows": len(audited),
            "sampled_explicit_missing_rows": sum(row.get("row_status", "complete") == "explicit_missing" for row in sample),
        },
        "direct_forecast_source_sha256_by_sampled_station": dict(sorted(forecast_source_hashes.items())),
        "checks": {
            "all_eight_96_month_partition_surface_and_top_manifest_binding": "PASS",
            "fixed_lst_day_bounds": "PASS",
            "forecast_cycle_availability_lte_decision": "PASS",
            "forecast_cycle_max_staleness": "PASS",
            "forecast_direct_source_identity_and_value_reconstruction": "PASS",
            "current_observation_observed_and_available_lte_decision": "PASS",
            "label_outcome_only_and_unavailable_at_decision": "PASS",
            "lav_exact_hh30_plus_30_and_required_hourly_valid_times": "PASS",
            "partition_sha_manifest_identity": "PASS",
            "duplicate_keys": "PASS",
        },
        "sampled_decisions": audited,
    }


def write_json_atomic(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(canonical_json_bytes(value))
    os.replace(temporary, path)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel-root", type=Path, required=True)
    parser.add_argument("--settlement-rules", type=Path, required=True)
    parser.add_argument("--forecast-records", type=Path, required=True, help="direct normalized forecast source CSV/shard root")
    parser.add_argument("--observation-records", type=Path, required=True, help="direct normalized obs artifact or NCEI recovery root")
    parser.add_argument("--outcome-root", type=Path, required=True, help="ACIS proxy outcome station CSV root")
    parser.add_argument("--lav-root", type=Path, required=True, help="LAV extracted JSONL object/root")
    parser.add_argument("--max-samples", type=int, default=32)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--station", choices=C1_STATIONS)
    parser.add_argument("--month", help="optional YYYY-MM partition bound")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        report = run_audit(
            panel_root=args.panel_root,
            settlement_rules_path=args.settlement_rules,
            forecast_records_path=args.forecast_records,
            observation_records_path=args.observation_records,
            outcome_root=args.outcome_root,
            lav_root=args.lav_root,
            max_samples=args.max_samples,
            seed=args.seed,
            station=args.station,
            month=args.month,
        )
        write_json_atomic(args.output, report)
    except (AuditError, OSError, KeyError, ValueError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"verdict": report["verdict"], "sampled_rows": report["sample_policy"]["sampled_rows"], "output": args.output.as_posix()}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
