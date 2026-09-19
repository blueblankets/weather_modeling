"""Materialize resumable station-month shards for the Stage-1 causal panel.

This module deliberately stops at weather-training data materialization.  It
does not fit/score a model and it does not read Kalshi prices or payouts.

The public helpers are intentionally small and independently testable because
the full-history roots are external/read-only.  Upstream adapters may supply
normalized forecast/observation/label rows, but every emitted partition keeps
the exact C0 feature surface, the frozen C1 LAV append, source identities, and
availability-policy evidence.  Existing partitions are skipped only after
their data bytes and manifest are reverified.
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
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.research import build_intraday_probability_panel_v2 as PANEL_V2  # noqa: E402
from scripts.research import assemble_intraday_forecast_source_v2 as FORECAST_V2  # noqa: E402
SETTLEMENT_RULES_PATH = ROOT / "configs/intraday_settlement_window_rules_v1.json"
SETTLEMENT_RULES_SHA256 = "0d009c36e645d915f0e9e9d96787b138c36f7ec7f1108d39e5cdc66120e056bb"
C1_STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")

# Exact corrected-C0 training-view features.  Do not expand this surface in
# Stage 1: reconstruction and feature selection are separate gates.
C0_FEATURE_ALLOWLIST = (
    "consensus_remaining_max_f",
    "hrrr_remaining_max_f",
    "gfs_remaining_max_f",
    "gefs_mean_max_f",
    "gefs_std_max_f",
    "max_temp_so_far_f",
    "current_temp_f",
    "mins_since_max_temp",
    "current_minus_max_f",
    "near_max_count_1f",
    "near_max_duration_mins",
    "temp_slope_30m",
    "temp_slope_60m",
    "hrrr_supp_dewpoint_f",
    "hrrr_supp_u_wind_ms",
    "hrrr_supp_v_wind_ms",
    "hrrr_supp_cloud_pct",
    "model_disagreement_std_f",
    "solar_elevation_deg",
    "is_missing_hrrr",
    "is_missing_hrrr_supp",
    "is_missing_gfs",
    "is_missing_gefs",
)

# Exact b9ccf78 C1 append consumed by the trainer.  The two raw LAV values are
# retained as lineage/audit fields but are not part of the model allowlist.
C1_LAV_FEATURE_ALLOWLIST = (
    "lav_remaining_max_minus_operator_base_f",
    "lav_first_remaining_minus_current_temp_f",
    "lav_forecast_age_minutes",
    "is_missing_lav",
)
LAV_PRIMARY_DELAY_MINUTES = 30

KEY_FIELDS = ("station", "event_local_date", "decision_time_utc")
LABEL_FIELDS = (
    "label_max_temp_f",
    "label_available_at_utc",
    "label_authoritative_for_kalshi",
    "label_proxy_reason",
    "label_settlement_source",
)
LAV_AUDIT_FIELDS = (
    "lav_remaining_max_f",
    "lav_first_remaining_f",
    "lav_selected_initialization_utc",
    "lav_selected_availability_time_utc",
    "lav_required_valid_count",
    "lav_available_required_count",
    "lav_coverage_complete",
    "lav_exclusion_reason",
    "lav_source_object_id",
    "lav_source_payload_sha256",
)
LINEAGE_FIELDS = (
    "forecast_source_identity_sha256",
    "observation_source_identity_sha256",
    "label_source_identity_sha256",
    "availability_policy_sha256",
)
OUTPUT_FIELDS = (
    *KEY_FIELDS,
    *C0_FEATURE_ALLOWLIST,
    *C1_LAV_FEATURE_ALLOWLIST,
    *LAV_AUDIT_FIELDS,
    *LABEL_FIELDS,
    *LINEAGE_FIELDS,
    "row_status",
    "missing_reason",
)


class MaterializationError(RuntimeError):
    """Raised when a Stage-1 identity or causality invariant fails closed."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_json_bytes(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def canonical_sha256(value: Any) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def parse_utc(value: str) -> datetime:
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise MaterializationError("timestamp lacks timezone")
    return result.astimezone(timezone.utc)


def format_utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def load_settlement_rules(path: Path = SETTLEMENT_RULES_PATH) -> dict[str, dict[str, Any]]:
    if not path.is_file() or sha256_file(path) != SETTLEMENT_RULES_SHA256:
        raise MaterializationError("fixed-LST settlement rule identity mismatch")
    doc = json.loads(path.read_text(encoding="utf-8"))
    if doc.get("window_operator") != "fixed_local_standard_time":
        raise MaterializationError("settlement operator is not fixed Local Standard Time")
    rules = doc.get("rules", {})
    if not all(station in rules for station in C1_STATIONS):
        raise MaterializationError("settlement rules do not cover all corrected C1 stations")
    return rules


def settlement_bounds(event_date: str, rule: dict[str, Any]) -> tuple[datetime, datetime]:
    fixed = timezone(timedelta(minutes=int(rule["standard_utc_offset_minutes"])))
    start = datetime.fromisoformat(event_date).replace(tzinfo=fixed).astimezone(timezone.utc)
    return start, start + timedelta(days=1)


def decision_utc(event_date: str, local_hm: str, rule: dict[str, Any]) -> datetime:
    """Decision clock is civil local time; settlement membership is fixed LST."""
    civil = ZoneInfo(str(rule["civil_timezone"]))
    local_clock = datetime.strptime(local_hm, "%H:%M").time()
    return datetime.combine(date.fromisoformat(event_date), local_clock, tzinfo=civil).astimezone(timezone.utc)


def expected_lav_initialization(decision: datetime, delay_minutes: int = LAV_PRIMARY_DELAY_MINUTES) -> datetime:
    """Exact frozen C1 run selection; intentionally never searches older runs."""
    cutoff = decision - timedelta(minutes=delay_minutes)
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
        raise MaterializationError("decision has no remaining fixed-LST settlement hours")
    return required


def select_lav_features(
    baseline_row: dict[str, Any],
    rule: dict[str, Any],
    lav_index: dict[tuple[str, datetime], dict[str, Any]],
    *,
    delay_minutes: int = LAV_PRIMARY_DELAY_MINUTES,
) -> dict[str, Any]:
    decision = parse_utc(str(baseline_row["decision_time_utc"]))
    initialization = expected_lav_initialization(decision, delay_minutes)
    available = initialization + timedelta(minutes=delay_minutes)
    if available > decision or initialization > decision:
        raise MaterializationError("future LAV run selected")
    _, end = settlement_bounds(str(baseline_row["event_local_date"]), rule)
    required = required_lav_valid_times(decision, end)
    object_id = f"lamp_lav/{initialization:%Y%m}/{initialization:%H}30"
    result: dict[str, Any] = {
        "lav_remaining_max_f": "",
        "lav_first_remaining_f": "",
        "lav_remaining_max_minus_operator_base_f": "",
        "lav_first_remaining_minus_current_temp_f": "",
        "lav_forecast_age_minutes": int((decision - initialization).total_seconds() / 60),
        "is_missing_lav": 1,
        "lav_selected_initialization_utc": format_utc(initialization),
        "lav_selected_availability_time_utc": format_utc(available),
        "lav_required_valid_count": len(required),
        "lav_available_required_count": 0,
        "lav_coverage_complete": "false",
        "lav_exclusion_reason": "expected_source_record_missing",
        "lav_source_object_id": object_id,
        "lav_source_payload_sha256": "",
    }
    record = lav_index.get((str(baseline_row["station"]), initialization))
    if record is None:
        return result
    if record.get("availability_certified") not in (False, "false", None):
        raise MaterializationError("LAV historical availability certification unexpectedly changed")
    valid_times = list(record.get("valid_times_utc", []))
    temperatures = list(record.get("temperature_2m_f", []))
    if len(valid_times) != len(temperatures):
        raise MaterializationError("LAV time/value vector length mismatch")
    values: dict[datetime, Any] = {}
    for timestamp, value in zip(valid_times, temperatures, strict=True):
        parsed = parse_utc(str(timestamp))
        if parsed in values:
            raise MaterializationError("duplicate LAV valid time in selected run")
        values[parsed] = value
    present = [timestamp for timestamp in required if timestamp in values]
    numeric = [
        timestamp for timestamp in present
        if values[timestamp] is not None and math.isfinite(float(values[timestamp]))
    ]
    result["lav_available_required_count"] = len(numeric)
    result["lav_source_payload_sha256"] = str(record.get("source_payload_sha256", ""))
    if len(present) != len(required):
        result["lav_exclusion_reason"] = "required_valid_time_missing"
        return result
    if len(numeric) != len(required):
        result["lav_exclusion_reason"] = "required_temperature_missing_or_anomalous"
        return result
    selected = [float(values[timestamp]) for timestamp in required]
    result.update({
        "lav_remaining_max_f": max(selected),
        "lav_first_remaining_f": selected[0],
        "is_missing_lav": 0,
        "lav_coverage_complete": "true",
        "lav_exclusion_reason": "none",
    })

    def optional_finite(field: str) -> float | None:
        raw = baseline_row.get(field)
        if raw is None or str(raw).strip() == "":
            return None
        try:
            parsed = float(raw)
        except (TypeError, ValueError) as exc:
            raise MaterializationError(
                f"non-numeric C0 prerequisite for complete LAV row: {field}"
            ) from exc
        if not math.isfinite(parsed):
            raise MaterializationError(
                f"non-finite C0 prerequisite for complete LAV row: {field}"
            )
        return parsed

    consensus = optional_finite("consensus_remaining_max_f")
    max_so_far = optional_finite("max_temp_so_far_f")
    current = optional_finite("current_temp_f")
    if consensus is not None and max_so_far is not None:
        result["lav_remaining_max_minus_operator_base_f"] = max(selected) - max(
            consensus, max_so_far
        )
    if current is not None:
        result["lav_first_remaining_minus_current_temp_f"] = selected[0] - current
    return result


def validate_baseline_rows(rows: Iterable[dict[str, Any]], station: str, month: str) -> list[dict[str, Any]]:
    """Validate exact one-row-per-decision baseline rows before C1 enrichment."""
    if station not in C1_STATIONS:
        raise MaterializationError(f"station is not in corrected C1 surface: {station}")
    materialized = list(rows)
    keys: set[tuple[str, str, str]] = set()
    previous: tuple[str, str, str] | None = None
    for row in materialized:
        missing = [field for field in (*KEY_FIELDS, *C0_FEATURE_ALLOWLIST, *LABEL_FIELDS) if field not in row]
        if missing:
            raise MaterializationError(f"baseline row missing required columns: {missing}")
        key = tuple(str(row[field]) for field in KEY_FIELDS)
        if key[0] != station or key[1][:7] != month:
            raise MaterializationError(f"station/month substitution in baseline key: {key}")
        if key in keys:
            raise MaterializationError(f"duplicate baseline decision key: {key}")
        if previous is not None and key <= previous:
            raise MaterializationError("baseline decisions must be strictly sorted")
        keys.add(key)
        previous = key
        decision = parse_utc(key[2])
        label_available = parse_utc(str(row["label_available_at_utc"]))
        if label_available <= decision:
            raise MaterializationError(f"outcome available by decision: {key}")
    return materialized


def enrich_rows(
    baseline_rows: Iterable[dict[str, Any]],
    station: str,
    month: str,
    rule: dict[str, Any],
    lav_index: dict[tuple[str, datetime], dict[str, Any]],
    source_identities: dict[str, str],
    availability_policy: dict[str, Any],
) -> list[dict[str, Any]]:
    rows = validate_baseline_rows(baseline_rows, station, month)
    availability_sha = canonical_sha256(availability_policy)
    required_identities = {"forecast", "observations", "labels"}
    if set(source_identities) != required_identities or not all(source_identities.values()):
        raise MaterializationError("partition source identities must bind forecast/observations/labels")
    output: list[dict[str, Any]] = []
    for baseline in rows:
        lav = select_lav_features(baseline, rule, lav_index)
        missing_reasons: list[str] = []
        # Preserve explicit missing rows.  Missing weather values never cause a
        # station-date/decision to disappear during Stage-1 reconstruction.
        for feature in C0_FEATURE_ALLOWLIST:
            value = baseline.get(feature)
            if value is None or str(value) == "":
                missing_reasons.append(f"missing_{feature}")
        if int(lav["is_missing_lav"]):
            missing_reasons.append(str(lav["lav_exclusion_reason"]))
        row = {field: baseline.get(field, "") for field in (*KEY_FIELDS, *C0_FEATURE_ALLOWLIST, *LABEL_FIELDS)}
        row.update(lav)
        row.update({
            "forecast_source_identity_sha256": source_identities["forecast"],
            "observation_source_identity_sha256": source_identities["observations"],
            "label_source_identity_sha256": source_identities["labels"],
            "availability_policy_sha256": availability_sha,
            "row_status": "explicit_missing" if missing_reasons else "complete",
            "missing_reason": ";".join(sorted(set(missing_reasons))),
        })
        output.append(row)
    return output


def write_gzip_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=OUTPUT_FIELDS, lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)
    os.replace(temporary, path)


def write_json_atomic(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(canonical_json_bytes(value))
    os.replace(temporary, path)


def verify_existing_partition(data_path: Path, manifest_path: Path, expected_contract_sha256: str) -> dict[str, Any] | None:
    """Return a verified manifest or None when no partition exists.

    Presence of only one file, malformed/corrupt manifests, contract drift, and
    byte/hash drift all fail closed rather than silently triggering a skip.
    """
    if not data_path.exists() and not manifest_path.exists():
        return None
    if not data_path.is_file() or not manifest_path.is_file():
        raise MaterializationError("partial existing partition cannot be resumed")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise MaterializationError("existing partition manifest is corrupt") from exc
    if manifest.get("verdict") != "PASS":
        raise MaterializationError("existing partition manifest is not PASS")
    if manifest.get("contract_sha256") != expected_contract_sha256:
        raise MaterializationError("existing partition contract identity mismatch")
    output = manifest.get("output", {})
    if int(output.get("bytes", -1)) != data_path.stat().st_size:
        raise MaterializationError("existing partition byte count mismatch")
    if output.get("sha256") != sha256_file(data_path):
        raise MaterializationError("existing partition SHA-256 mismatch")
    return manifest


def materialize_partition(
    *,
    station: str,
    month: str,
    baseline_rows: Iterable[dict[str, Any]],
    lav_index: dict[tuple[str, datetime], dict[str, Any]],
    output_dir: Path,
    source_identities: dict[str, str],
    availability_policy: dict[str, Any],
    settlement_rules_path: Path = SETTLEMENT_RULES_PATH,
) -> tuple[dict[str, Any], bool]:
    rules = load_settlement_rules(settlement_rules_path)
    rule = rules[station]
    contract = {
        "schema_version": 1,
        "materializer": "full_history_causal_training_panel_v1",
        "station": station,
        "month": month,
        "c0_feature_allowlist": list(C0_FEATURE_ALLOWLIST),
        "c1_lav_feature_allowlist": list(C1_LAV_FEATURE_ALLOWLIST),
        "lav_primary_delay_minutes": LAV_PRIMARY_DELAY_MINUTES,
        "lav_older_run_fallback": False,
        "lav_required_horizon": "all hourly UTC valid times from ceiling(decision) through fixed-LST settlement end exclusive",
        "settlement_rule_sha256": sha256_file(settlement_rules_path),
        "settlement_rule": rule,
        "source_identities": source_identities,
        "availability_policy": availability_policy,
        "labels": {"role": "outcome_only", "market_authoritative": False},
    }
    contract_sha = canonical_sha256(contract)
    partition_dir = output_dir / f"station={station}" / f"month={month}"
    data_path = partition_dir / "training_view.csv.gz"
    manifest_path = partition_dir / "manifest.json"
    existing = verify_existing_partition(data_path, manifest_path, contract_sha)
    if existing is not None:
        return existing, True

    rows = enrich_rows(
        baseline_rows, station, month, rule, lav_index, source_identities, availability_policy
    )
    write_gzip_csv(data_path, rows)
    statuses: dict[str, int] = {}
    for row in rows:
        status = str(row["row_status"])
        statuses[status] = statuses.get(status, 0) + 1
    manifest = {
        "schema_version": 1,
        "partition_id": f"{station}:{month}",
        "verdict": "PASS",
        "stage": 1,
        "model_scoring_performed": False,
        "contract": contract,
        "contract_sha256": contract_sha,
        "row_count": len(rows),
        "row_status_counts": dict(sorted(statuses.items())),
        "source_identities": source_identities,
        "availability_policy": availability_policy,
        "output": {
            "bytes": data_path.stat().st_size,
            "sha256": sha256_file(data_path),
            "deterministic_gzip_mtime": 0,
        },
    }
    write_json_atomic(manifest_path, manifest)
    return manifest, False


def load_baseline_csv(path: Path) -> list[dict[str, str]]:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8", newline="") as handle:  # type: ignore[arg-type]
        return list(csv.DictReader(handle))


def verify_observation_lineage(
    observation_path: Path,
    producer_manifest_path: Path,
    raw_observation_root: Path,
) -> str:
    """Verify normalized observation bytes back to the immutable NCEI ledger.

    The returned identity is a canonical bundle hash, not a caller assertion.
    This helper is used by the CLI while direct materialize_partition callers
    remain independently testable with explicit synthetic identities.
    """
    if not observation_path.is_file():
        raise MaterializationError("normalized observation artifact is missing")
    if not producer_manifest_path.is_file():
        raise MaterializationError("observation producer manifest is missing")
    ledger_path = raw_observation_root / "terminal_records.jsonl"
    if not ledger_path.is_file():
        raise MaterializationError("raw observation terminal ledger is missing")
    manifest = json.loads(producer_manifest_path.read_text(encoding="utf-8"))
    if manifest.get("verdict") != "PASS":
        raise MaterializationError("observation producer manifest is not PASS")
    output = manifest.get("output")
    if not isinstance(output, dict):
        raise MaterializationError("observation producer manifest lacks output identity")
    observed_output_sha = sha256_file(observation_path)
    if int(output.get("bytes", -1)) != observation_path.stat().st_size:
        raise MaterializationError("normalized observation artifact byte count mismatch")
    if str(output.get("sha256", "")) != observed_output_sha:
        raise MaterializationError("normalized observation artifact SHA-256 mismatch")
    manifest_ledger_sha = str(manifest.get("terminal_ledger_sha256", ""))
    if not manifest_ledger_sha:
        raise MaterializationError("observation producer manifest lacks terminal ledger identity")
    observed_ledger_sha = sha256_file(ledger_path)
    if observed_ledger_sha != manifest_ledger_sha:
        raise MaterializationError("raw observation terminal ledger SHA-256 mismatch")
    return canonical_sha256({
        "normalized_observation_sha256": observed_output_sha,
        "producer_manifest_sha256": sha256_file(producer_manifest_path),
        "terminal_ledger_sha256": observed_ledger_sha,
    })


def baseline_rows_from_normalized_sources(
    config: dict[str, Any],
    forecast_path: Path,
    observation_path: Path,
    label_path: Path,
) -> list[dict[str, Any]]:
    """Reconstruct one-row-per-decision C0 inputs through canonical V2 helpers.

    ``observation_path`` is the direct normalized Page-2 plus five-minute
    fallback artifact.  ACIS is read only through the label helper and never
    enters weather features.  We call one arbitrary threshold because all C0
    training-view features are threshold-invariant; the threshold-specific
    target is discarded and independently reconstructed downstream by model
    code when/if Stage 1 eventually passes.
    """
    station = str(config["station"])
    if station not in C1_STATIONS:
        raise MaterializationError("normalized-source adapter is restricted to corrected C1 stations")
    start = date.fromisoformat(str(config["event_date_start"]))
    end = date.fromisoformat(str(config["event_date_end"]))
    expected_dates = PANEL_V2.inclusive_dates(start, end)
    forecast_index, cycle_times, cycle_names, _ = PANEL_V2.load_forecast_index(
        forecast_path, config
    )
    observations, _ = PANEL_V2.load_observations(
        observation_path, config, set(expected_dates)
    )
    labels, _ = PANEL_V2.load_labels(label_path, config, expected_dates)
    rules = load_settlement_rules()
    if str(config.get("timezone")) != str(rules[station]["civil_timezone"]):
        raise MaterializationError("panel timezone disagrees with fixed-LST rule civil timezone")
    decision_times = list(config["decision_times_local"])
    if len(decision_times) != len(set(decision_times)):
        raise MaterializationError("decision_times_local contains duplicates")
    rows: list[dict[str, Any]] = []
    threshold = float(config.get("materializer_reference_threshold_f", 70.0))
    for event_date in expected_dates:
        for local_hm in decision_times:
            decision = decision_utc(event_date, str(local_hm), rules[station])
            # Canonical V2 quality filtering receives only rows causally
            # observable at this decision.  The helper rechecks the same gates.
            day_start, day_end = settlement_bounds(event_date, rules[station])
            eligible = [
                row for row in observations.get(event_date, [])
                if day_start <= row["_observed"] < day_end
                and row["_observed"] <= decision
                and row["_available"] <= decision
            ]
            observation_state = PANEL_V2.apply_observation_quality_policy(
                eligible, config.get("observation_quality_policy")
            )
            panel_row = PANEL_V2.compute_panel_row(
                config,
                event_date,
                decision,
                threshold,
                observations.get(event_date, []),
                labels[event_date],
                forecast_index,
                cycle_times,
                cycle_names,
                observation_state,
            )
            baseline = {field: panel_row[field] for field in (*KEY_FIELDS, *C0_FEATURE_ALLOWLIST)}
            for field in LABEL_FIELDS:
                baseline[field] = panel_row[field]
            rows.append(baseline)
    return rows


def assemble_forecast_station_month(
    assembly_config: dict[str, Any], dataset_root: Path, output_path: Path
) -> dict[str, Any]:
    """Thin, identity-preserving reuse of the canonical V6 forecast assembler."""
    if str(assembly_config.get("station")) not in C1_STATIONS:
        raise MaterializationError("forecast assembly station is outside corrected C1 surface")
    if assembly_config.get("partition_start_month") != assembly_config.get("partition_end_month"):
        raise MaterializationError("full-history materializer requires one forecast station-month per partition")
    try:
        return FORECAST_V2.assemble(assembly_config, dataset_root, output_path)
    except FORECAST_V2.AssemblyError as exc:
        raise MaterializationError(str(exc)) from exc


def load_lav_jsonl(path: Path) -> dict[tuple[str, datetime], dict[str, Any]]:
    opener = gzip.open if path.suffix == ".gz" else open
    index: dict[tuple[str, datetime], dict[str, Any]] = {}
    with opener(path, "rt", encoding="utf-8") as handle:  # type: ignore[arg-type]
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            initialization = parse_utc(str(row["model_initialization_utc"]))
            nominal_text = str(row.get("archive_nominal_time_utc", ""))
            if nominal_text and parse_utc(nominal_text) != initialization:
                raise MaterializationError(
                    "LAV archive nominal/model initialization mismatch"
                )
            if initialization.minute != 30:
                raise MaterializationError("LAV extracted initialization is not HH30")
            key = (str(row["station"]), initialization)
            if key in index:
                raise MaterializationError(f"duplicate/conflicting LAV record: {key}")
            index[key] = row
    return index


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--station", choices=C1_STATIONS, required=True)
    parser.add_argument("--month", required=True, help="YYYY-MM station-month partition")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--baseline-training-view", type=Path)
    source.add_argument("--panel-config", type=Path)
    parser.add_argument("--forecast-records", type=Path)
    parser.add_argument("--observation-records", type=Path)
    parser.add_argument("--observation-producer-manifest", type=Path)
    parser.add_argument("--observation-raw-root", type=Path)
    parser.add_argument("--label-records", type=Path)
    parser.add_argument("--lav-records", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--forecast-source-sha256", required=True)
    parser.add_argument("--label-source-sha256", required=True)
    parser.add_argument("--availability-policy-json", type=Path, required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        availability_policy = json.loads(args.availability_policy_json.read_text(encoding="utf-8"))
        if not all((args.observation_records, args.observation_producer_manifest, args.observation_raw_root)):
            raise MaterializationError(
                "CLI requires --observation-records, --observation-producer-manifest, and --observation-raw-root"
            )
        observation_source_identity = verify_observation_lineage(
            args.observation_records,
            args.observation_producer_manifest,
            args.observation_raw_root,
        )
        if args.panel_config:
            if not all((args.forecast_records, args.observation_records, args.label_records)):
                raise MaterializationError(
                    "--panel-config requires --forecast-records, --observation-records, and --label-records"
                )
            panel_config = json.loads(args.panel_config.read_text(encoding="utf-8"))
            if panel_config.get("station") != args.station:
                raise MaterializationError("panel config station disagrees with partition station")
            baseline_rows = baseline_rows_from_normalized_sources(
                panel_config, args.forecast_records, args.observation_records, args.label_records
            )
        else:
            assert args.baseline_training_view is not None
            baseline_rows = load_baseline_csv(args.baseline_training_view)
        manifest, skipped = materialize_partition(
            station=args.station,
            month=args.month,
            baseline_rows=baseline_rows,
            lav_index=load_lav_jsonl(args.lav_records),
            output_dir=args.output_dir,
            source_identities={
                "forecast": args.forecast_source_sha256,
                "observations": observation_source_identity,
                "labels": args.label_source_sha256,
            },
            availability_policy=availability_policy,
        )
    except (OSError, KeyError, ValueError, json.JSONDecodeError, MaterializationError) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(json.dumps({
        "partition_id": manifest["partition_id"],
        "row_count": manifest["row_count"],
        "sha256": manifest["output"]["sha256"],
        "resume_skip": skipped,
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
