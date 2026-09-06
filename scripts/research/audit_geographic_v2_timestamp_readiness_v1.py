"""Audit geographic-v2 NOAA source certificates and 05:00 selections.

This is an offline source audit.  It reads one exact mirrored geographic-v2
attempt, validates the source certificates for the eight stations used by the
earlier 05:00 views, and emits a complete candidate ledger plus selected
full-day HRRR/GFS evidence.  It deliberately does not run the geographic
market evaluator, contact NOAA, or modify the mirrored source files.

The candidate set is reconstructed from the locked geographic-v2 collector
rule.  The audited decision used for selection is 05:00 in the station's
local timezone, as required by this milestone; source availability is the
maximum GRIB/index Last-Modified timestamp over the whole trajectory.
"""

import argparse
import csv
import gzip
import hashlib
import json
import math
import os
import re
import subprocess
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SOURCE_DIR = (
    ROOT
    / "data/external/google_cloud/kalshi-weather-research-noaa-native-20260712"
    / "geographic-rich-native-v2/attempts/20260730T072558Z-geo-rich-native-v2-1"
    / "results/data/intraday_weather_model_backfill/geographic_holdout_v2"
)
DEFAULT_POLICY = ROOT / "configs/geographic_rich_native_transfer_v2.json"
DEFAULT_CATALOG = ROOT / "configs/geographic_rich_native_transfer_v1.json"
DEFAULT_V6_LINEAGE = (
    ROOT
    / "reports/research/causal_rolling_source_readiness_v1"
    / "selected_source_lineage.csv.gz"
)
DEFAULT_REPORT_DIR = ROOT / "reports/research/geographic_v2_timestamp_readiness_v1"

EXPECTED_SOURCE_MANIFEST_SHA256 = (
    "f765ab159e2a47362345232a543d75e961af334c0548fae8c57cf4fb6ca718ab"
)
EXPECTED_POLICY_RAW_SHA256 = (
    "f6e03cb2438922b4b2b7b8f41044603e285dd612cbf8274c498b556e757a1b53"
)
EXPECTED_POLICY_CANONICAL_SHA256 = (
    "6cd7b6aba1a2da9f8161c132cc8c891a14d43d5531f052714a55e2cf87089f6c"
)
EXPECTED_V6_LINEAGE_SHA256 = (
    "6c89c04fba924e927aabffd673e37578ef04304b8edef036975debb7b5a688dc"
)
EXPECTED_COLLECTOR_SHA256 = (
    "c66598738d968ea2661bfb95772863056f836bf295c7bc3d7bdf4f4ccc36b2bd"
)
EXPECTED_CATALOG_NORMALIZED_SHA256 = (
    "3eb7638563f288fc6f593ba727b7400cb0e70abc8916ee0c58fe96154758073c"
)
EXPECTED_START = "2025-09-01"
EXPECTED_END = "2026-06-30"
TARGET_STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
MODELS = ("hrrr_conus", "gfs_025")
ALLOWED_CYCLE_HOURS = frozenset({0, 6, 12, 18})
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
ETAG_FIELDS = {
    "hrrr_conus": (
        "noaa_grib_etag",
        "noaa_grib_range_etag",
        "noaa_grib_recheck_etag",
        "noaa_idx_etag",
        "noaa_idx_get_etag",
        "noaa_idx_recheck_etag",
    ),
    "gfs_025": (
        "noaa_grib_etag",
        "noaa_grib_range_etag",
        "noaa_grib_recheck_etag",
        "noaa_idx_etag",
        "noaa_idx_get_etag",
        "noaa_idx_recheck_etag",
    ),
}

SNAPSHOT_COLUMNS = [
    "source_schema_version",
    "source_record_sha256",
    "policy_canonical_sha256",
    "collector_normalized_sha256",
    "station",
    "city_name",
    "latitude",
    "longitude",
    "timezone",
    "event_date",
    "model_key",
    "run_time_utc",
    "forecast_horizon_hour",
    "forecast_valid_time_utc",
    "temperature_2m_f",
    "grid_latitude",
    "grid_longitude",
    "noaa_grib_url",
    "noaa_idx_url",
    "noaa_byte_range",
    "noaa_grib_last_modified_utc",
    "noaa_idx_last_modified_utc",
    "source_availability_time_utc",
    "noaa_initial_access_time_utc",
    "noaa_recheck_access_time_utc",
    "noaa_grib_etag",
    "noaa_idx_etag",
    "noaa_grib_range_etag",
    "noaa_idx_get_etag",
    "noaa_grib_recheck_etag",
    "noaa_idx_recheck_etag",
    "noaa_grib_range_last_modified_utc",
    "noaa_idx_get_last_modified_utc",
    "noaa_grib_recheck_last_modified_utc",
    "noaa_idx_recheck_last_modified_utc",
    "noaa_grib_object_length",
    "noaa_idx_object_length",
    "noaa_grib_range_content_length",
    "noaa_grib_content_range",
    "noaa_grib_range_payload_sha256",
    "noaa_idx_full_payload_sha256",
    "noaa_grib_sha256",
    "noaa_idx_sha256",
    "http_status_grib_head_initial",
    "http_status_idx_head_initial",
    "http_status_grib_range_get",
    "http_status_idx_get",
    "http_status_grib_head_recheck",
    "http_status_idx_head_recheck",
    "http_status_grib",
    "http_status_idx",
    "status",
    "error",
]

SUMMARY_COLUMNS = [
    "policy_canonical_sha256",
    "collector_normalized_sha256",
    "station",
    "event_date",
    "model_key",
    "run_time_utc",
    "expected_valid_hours",
    "collected_valid_hours",
    "expected_valid_time_sha256",
    "collected_valid_time_sha256",
    "trajectory_availability_time_utc",
    "complete_trajectory",
    "status",
    "error",
]

COVERAGE_COLUMNS = [
    "station",
    "event_date",
    "model_key",
    "candidate_cycles_required",
    "candidate_cycles_complete",
    "all_candidate_cycles_complete",
]

EXPECTED_HTTP_CODES = {
    "http_status_grib_head_initial": "200",
    "http_status_idx_head_initial": "200",
    "http_status_grib_range_get": "206",
    "http_status_idx_get": "200",
    "http_status_grib_head_recheck": "200",
    "http_status_idx_head_recheck": "200",
    "http_status_grib": "206",
    "http_status_idx": "200",
}

UTC_FIELDS = (
    "run_time_utc",
    "forecast_valid_time_utc",
    "noaa_grib_last_modified_utc",
    "noaa_idx_last_modified_utc",
    "source_availability_time_utc",
    "noaa_initial_access_time_utc",
    "noaa_recheck_access_time_utc",
    "noaa_grib_range_last_modified_utc",
    "noaa_idx_get_last_modified_utc",
    "noaa_grib_recheck_last_modified_utc",
    "noaa_idx_recheck_last_modified_utc",
)

MODEL_SPEC = {
    "hrrr_conus": {
        "host": "noaa-hrrr-bdp-pds.s3.amazonaws.com",
        "base": "https://noaa-hrrr-bdp-pds.s3.amazonaws.com",
        "key": lambda run, lead: (
            f"hrrr.{run:%Y%m%d}/conus/hrrr.t{run:%H}z.wrfnatf{lead:02d}.grib2"
        ),
    },
    "gfs_025": {
        "host": "noaa-gfs-bdp-pds.s3.amazonaws.com",
        "base": "https://noaa-gfs-bdp-pds.s3.amazonaws.com",
        "key": lambda run, lead: (
            f"gfs.{run:%Y%m%d}/{run:%H}/atmos/gfs.t{run:%H}z.pgrb2.0p25.f{lead:03d}"
        ),
    },
}


class AuditTrustError(RuntimeError):
    """Raised when an input trust invariant blocks dependent extraction."""


@dataclass(frozen=True)
class CandidateCycle:
    station: str
    event_date: str
    model_key: str
    run_time_utc: datetime
    valid_times_utc: tuple[datetime, ...]

    @property
    def key(self) -> tuple[str, str, str, str]:
        return (
            self.station,
            self.event_date,
            self.model_key,
            iso_utc(self.run_time_utc),
        )


@dataclass(frozen=True, slots=True)
class CompactSnapshotRow:
    source_record_sha256: str
    forecast_valid_time_utc: datetime
    temperature_2m_f: float
    source_availability_time_utc: datetime
    noaa_initial_access_time_utc: datetime
    noaa_recheck_access_time_utc: datetime


@dataclass
class CandidateAudit:
    candidate: CandidateCycle
    timezone: str
    decision_local: str
    decision_utc: datetime
    cutoff_utc: datetime
    summary_row: dict[str, str] | None
    summary_row_sha256: str
    summary_error_history: list[dict[str, str]]
    snapshot_file: str
    snapshot_file_sha256: str
    valid_hours: int
    availability_utc: datetime | None
    row_hashes: list[str]
    max_temperature_f: float | None
    max_temperature_valid_time_utc: datetime | None
    eligible: bool
    selection_status: str
    reason_codes: list[str]


def canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=True, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")


def object_sha256(value: Any) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalized_file_sha256(path: Path) -> str:
    return hashlib.sha256(
        path.read_text(encoding="utf-8").replace("\r\n", "\n").encode("utf-8")
    ).hexdigest()


def rel_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return str(path.resolve()).replace("\\", "/")


def iso_utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc(value: Any, field: str = "timestamp") -> datetime:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{field} is not a UTC timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} is not an ISO timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise ValueError(f"{field} must have an explicit UTC offset")
    return parsed.astimezone(timezone.utc)


def date_range(start: str, end: str) -> list[str]:
    current = date.fromisoformat(start)
    final = date.fromisoformat(end)
    result: list[str] = []
    while current <= final:
        result.append(current.isoformat())
        current += timedelta(days=1)
    return result


def expected_valid_times(event_date: str, timezone_name: str) -> tuple[datetime, ...]:
    """Return every real UTC hour in a local calendar day."""

    target = date.fromisoformat(event_date)
    zone = ZoneInfo(timezone_name)
    start = datetime.combine(target, time.min, tzinfo=zone).astimezone(timezone.utc)
    end = datetime.combine(
        target + timedelta(days=1), time.min, tzinfo=zone
    ).astimezone(timezone.utc)
    values: list[datetime] = []
    current = start
    while current < end:
        values.append(current)
        current += timedelta(hours=1)
    if len(values) not in {23, 24, 25}:
        raise ValueError(f"unexpected local-day duration {len(values)} for {event_date}")
    return tuple(values)


def contractual_signal(event_date: str, timezone_name: str, policy: Mapping[str, Any]) -> datetime:
    ltt_text = str(policy["contractual_last_trading_time_local"])
    local_ltt = datetime.combine(
        date.fromisoformat(event_date), time.fromisoformat(ltt_text), tzinfo=ZoneInfo(timezone_name)
    )
    return local_ltt.astimezone(timezone.utc) + timedelta(
        seconds=int(policy["signal_offset_seconds"])
    )


def decision_0500(event_date: str, timezone_name: str) -> tuple[str, datetime]:
    local = datetime.combine(
        date.fromisoformat(event_date), time(5, 0), tzinfo=ZoneInfo(timezone_name)
    )
    return local.isoformat(), local.astimezone(timezone.utc)


def candidate_cycles(
    event_date: str,
    station: Mapping[str, Any],
    model_key: str,
    policy: Mapping[str, Any],
) -> list[CandidateCycle]:
    """Independent reconstruction of the locked geographic-v2 cycle rule."""

    if model_key not in MODELS:
        raise ValueError(f"unsupported model {model_key}")
    allowed = {int(value) for value in policy["allowed_cycle_hours_utc"][model_key]}
    if allowed != ALLOWED_CYCLE_HOURS:
        raise ValueError(f"{model_key} must use 00/06/12/18 UTC cycles")
    valid_times = expected_valid_times(event_date, str(station["timezone"]))
    signal = contractual_signal(event_date, str(station["timezone"]), policy)
    cursor = signal.replace(minute=0, second=0, microsecond=0)
    cursor -= timedelta(hours=cursor.hour % 6)
    forecast_hours = int(policy["noaa_forecast_hours"])
    candidates: list[CandidateCycle] = []
    for step in range(20):
        run = cursor - timedelta(hours=6 * step)
        leads = [int((valid - run).total_seconds() // 3600) for valid in valid_times]
        exact = all(
            run + timedelta(hours=lead) == valid
            for lead, valid in zip(leads, valid_times, strict=True)
        )
        if (
            run.hour in allowed
            and run <= signal
            and exact
            and min(leads) >= 0
            and max(leads) < forecast_hours
        ):
            candidates.append(
                CandidateCycle(
                    station=str(station["station"]),
                    event_date=event_date,
                    model_key=model_key,
                    run_time_utc=run,
                    valid_times_utc=valid_times,
                )
            )
    minimum = int(policy["minimum_noaa_candidate_cycles_per_event"])
    if len(candidates) < minimum:
        raise ValueError(
            f"{station['station']} {event_date} {model_key}: only {len(candidates)} candidates"
        )
    return candidates


def expected_key_map(
    stations: Mapping[str, Mapping[str, Any]], policy: Mapping[str, Any]
) -> dict[tuple[str, str, str], list[CandidateCycle]]:
    result: dict[tuple[str, str, str], list[CandidateCycle]] = {}
    for station in stations.values():
        station_name = str(station["station"])
        for event_date in date_range(str(policy["data_start"]), str(policy["holdout_end"])):
            for model in MODELS:
                result[(station_name, event_date, model)] = candidate_cycles(
                    event_date, station, model, policy
                )
    return result


def load_station_catalog(policy: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    catalog_path = ROOT / str(policy["station_catalog_source"])
    try:
        observed = normalized_file_sha256(catalog_path)
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AuditTrustError(f"station catalog cannot be read: {exc}") from exc
    expected = str(policy["station_catalog_source_normalized_sha256"])
    if observed != expected or observed != EXPECTED_CATALOG_NORMALIZED_SHA256:
        raise AuditTrustError(
            f"station catalog hash mismatch: expected={expected}, observed={observed}"
        )
    result: dict[str, dict[str, Any]] = {}
    for station, details in sorted(catalog["stations"].items()):
        result[str(station)] = {
            "station": str(station),
            "city_name": str(details["name"]),
            "lat": float(details["lat"]),
            "lon": float(details["lon"]),
            "timezone": str(details["timezone"]),
        }
    return result


def load_locked_policy(path: Path) -> tuple[dict[str, Any], dict[str, dict[str, Any]], dict[str, str]]:
    try:
        raw_sha = file_sha256(path)
        policy = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AuditTrustError(f"locked policy cannot be read: {exc}") from exc
    canonical_sha = object_sha256(policy)
    failures: list[str] = []
    if path.resolve() != DEFAULT_POLICY.resolve():
        failures.append("policy path is not the locked geographic-v2 policy")
    if raw_sha != EXPECTED_POLICY_RAW_SHA256:
        failures.append(f"policy raw SHA mismatch: {raw_sha}")
    if canonical_sha != EXPECTED_POLICY_CANONICAL_SHA256:
        failures.append(f"policy canonical SHA mismatch: {canonical_sha}")
    if policy.get("data_start") != EXPECTED_START or policy.get("holdout_end") != EXPECTED_END:
        failures.append("policy source window changed")
    if tuple(policy.get("models", [])) != MODELS:
        failures.append("policy model set changed")
    if failures:
        raise AuditTrustError("; ".join(failures))
    stations = load_station_catalog(policy)
    if set(stations) != set(policy["core_market_training_stations"]) | set(
        policy["holdout_stations"]
    ):
        raise AuditTrustError("policy/catalog station set mismatch")
    hashes = {
        "raw_sha256": raw_sha,
        "normalized_sha256": normalized_file_sha256(path),
        "canonical_sha256": canonical_sha,
        "station_catalog_normalized_sha256": normalized_file_sha256(
            ROOT / str(policy["station_catalog_source"])
        ),
    }
    return policy, stations, hashes


def source_manifest_inventory(source_dir: Path) -> tuple[dict[str, Any], dict[str, str], list[dict[str, Any]]]:
    manifest_path = source_dir / "manifest.json"
    if not manifest_path.is_file():
        raise AuditTrustError(f"missing source manifest: {manifest_path}")
    observed_manifest_sha = file_sha256(manifest_path)
    discrepancies: list[dict[str, Any]] = []
    if observed_manifest_sha != EXPECTED_SOURCE_MANIFEST_SHA256:
        discrepancies.append(
            {
                "name": "manifest.json",
                "expected_sha256": EXPECTED_SOURCE_MANIFEST_SHA256,
                "observed_sha256": observed_manifest_sha,
                "reason": "manifest_sha256_mismatch",
            }
        )
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AuditTrustError(f"source manifest is not valid JSON: {exc}") from exc
    listed = manifest.get("file_hashes_sha256")
    if not isinstance(listed, dict):
        raise AuditTrustError("source manifest lacks file_hashes_sha256")
    expected_names = {
        "coverage.csv",
        "progress.json",
        *{f"snapshots_{station.lower()}.csv" for station in stations_for_manifest(manifest)},
        *{f"summary_{station.lower()}.csv" for station in stations_for_manifest(manifest)},
    }
    if set(listed) != expected_names:
        discrepancies.append(
            {
                "reason": "manifest_file_set_mismatch",
                "expected_names": sorted(expected_names),
                "observed_names": sorted(str(name) for name in listed),
            }
        )
    observed_hashes: dict[str, str] = {}
    for name, expected in sorted(listed.items()):
        path = source_dir / str(name)
        observed = file_sha256(path) if path.is_file() else "missing"
        observed_hashes[str(name)] = observed
        if observed != expected:
            discrepancies.append(
                {
                    "name": str(name),
                    "expected_sha256": expected,
                    "observed_sha256": observed,
                    "reason": "file_sha256_mismatch",
                }
            )
    if manifest.get("dataset_complete") is not False:
        discrepancies.append(
            {
                "reason": "global_dataset_complete_changed",
                "expected": False,
                "observed": manifest.get("dataset_complete"),
            }
        )
    try:
        observed_jobs_complete = int(manifest.get("jobs_complete", -1))
        observed_jobs_total = int(manifest.get("jobs_total", -1))
    except (TypeError, ValueError):
        observed_jobs_complete = observed_jobs_total = -1
    if observed_jobs_complete != 48475 or observed_jobs_total != 48480:
        discrepancies.append(
            {
                "reason": "global_job_totals_changed",
                "expected": {"jobs_complete": 48475, "jobs_total": 48480},
                "observed": {
                    "jobs_complete": manifest.get("jobs_complete"),
                    "jobs_total": manifest.get("jobs_total"),
                },
            }
        )
    if discrepancies:
        raise AuditTrustError(
            "source manifest/file hash discrepancies: "
            + json.dumps(discrepancies, ensure_ascii=True, sort_keys=True)
        )
    return manifest, observed_hashes, discrepancies


def stations_for_manifest(manifest: Mapping[str, Any]) -> tuple[str, ...]:
    del manifest
    return (
        "KATL",
        "KAUS",
        "KBOS",
        "KDCA",
        "KDEN",
        "KDFW",
        "KHOU",
        "KLAS",
        "KLAX",
        "KMDW",
        "KMIA",
        "KMSP",
        "KMSY",
        "KNYC",
        "KOKC",
        "KPHL",
        "KPHX",
        "KSAT",
        "KSEA",
        "KSFO",
    )


def _is_sha(value: Any) -> bool:
    return isinstance(value, str) and bool(SHA256_RE.fullmatch(value))


def _parse_int(value: Any, field: str, *, positive: bool = False) -> int:
    try:
        parsed = int(str(value))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field}_not_integer") from exc
    if positive and parsed < 1:
        raise ValueError(f"{field}_not_positive")
    return parsed


def _strong_etag(value: Any, field: str) -> None:
    if not isinstance(value, str) or not value or value.startswith("W/"):
        raise ValueError(f"{field}_invalid_strong_etag")


def _canonical_url(value: Any, source_type: str) -> None:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{source_type}_url_empty")
    parsed = urlsplit(value)
    if (
        parsed.scheme != "https"
        or parsed.hostname not in {spec["host"] for spec in MODEL_SPEC.values()}
        or parsed.netloc != parsed.hostname
        or parsed.port is not None
        or parsed.username
        or parsed.password
        or not parsed.path.startswith("/")
        or parsed.path == "/"
        or parsed.query
        or parsed.fragment
        or "\\" in parsed.path
        or "//" in parsed.path
    ):
        raise ValueError(f"{source_type}_url_noncanonical")
    if source_type == "idx" and not parsed.path.endswith(".idx"):
        raise ValueError("idx_url_suffix")
    if source_type == "grib" and parsed.path.endswith(".idx"):
        raise ValueError("grib_url_suffix")


def normalized_source_row_hash(row: Mapping[str, Any]) -> str:
    return object_sha256(
        {
            column: "" if row.get(column) is None else str(row.get(column))
            for column in SNAPSHOT_COLUMNS
            if column != "source_record_sha256"
        }
    )


def validate_snapshot_row(
    row: Mapping[str, str],
    station: Mapping[str, Any],
    *,
    expected_policy_sha256: str = EXPECTED_POLICY_CANONICAL_SHA256,
    expected_collector_sha256: str = EXPECTED_COLLECTOR_SHA256,
) -> list[str]:
    """Return stable reason codes for one NOAA row; an empty list means valid."""

    failures: list[str] = []

    def check(condition: bool, reason: str) -> None:
        if not condition:
            failures.append(reason)

    check(row.get("source_schema_version") == "3", "source_schema_version")
    check(row.get("source_record_sha256") == normalized_source_row_hash(row), "source_record_sha256")
    check(row.get("policy_canonical_sha256") == expected_policy_sha256, "policy_canonical_sha256")
    check(row.get("collector_normalized_sha256") == expected_collector_sha256, "collector_normalized_sha256")
    check(row.get("station") == station["station"], "station")
    check(row.get("city_name") == station["city_name"], "city_name")
    check(row.get("timezone") == station["timezone"], "timezone")
    try:
        lat = float(row.get("latitude", "nan"))
        lon = float(row.get("longitude", "nan"))
        grid_lat = float(row.get("grid_latitude", "nan"))
        grid_lon = float(row.get("grid_longitude", "nan"))
        check(math.isfinite(lat) and abs(lat - float(station["lat"])) <= 1e-6, "latitude")
        check(math.isfinite(lon) and abs(lon - float(station["lon"])) <= 1e-6, "longitude")
        check(math.isfinite(grid_lat) and abs(grid_lat - float(station["lat"])) <= 2.0, "grid_latitude")
        check(math.isfinite(grid_lon) and abs(grid_lon - float(station["lon"])) <= 2.0, "grid_longitude")
    except (TypeError, ValueError):
        failures.append("coordinates")
    try:
        run = parse_utc(row.get("run_time_utc"), "run_time_utc")
        valid = parse_utc(row.get("forecast_valid_time_utc"), "forecast_valid_time_utc")
        lead = _parse_int(row.get("forecast_horizon_hour"), "forecast_horizon_hour")
        check(run.hour in ALLOWED_CYCLE_HOURS, "run_cycle_hour")
        check(run + timedelta(hours=lead) == valid, "run_lead_valid_time")
        event_day = date.fromisoformat(str(row.get("event_date")))
        check(EXPECTED_START <= event_day.isoformat() <= EXPECTED_END, "event_date")
    except (TypeError, ValueError):
        failures.append("run_or_valid_time")
    try:
        temp = float(row.get("temperature_2m_f", "nan"))
        check(math.isfinite(temp), "temperature_2m_f")
    except (TypeError, ValueError):
        failures.append("temperature_2m_f")

    model = str(row.get("model_key") or "")
    check(model in MODELS, "model_key")
    if model in MODEL_SPEC:
        try:
            expected_grib = (
                f"{MODEL_SPEC[model]['base']}/"
                f"{MODEL_SPEC[model]['key'](run, lead)}"
            )
            check(row.get("noaa_grib_url") == expected_grib, "noaa_grib_url")
            check(row.get("noaa_idx_url") == f"{expected_grib}.idx", "noaa_idx_url")
            _canonical_url(row.get("noaa_grib_url"), "grib")
            _canonical_url(row.get("noaa_idx_url"), "idx")
        except (NameError, TypeError, ValueError):
            failures.append("noaa_url_identity")

    for field, expected in EXPECTED_HTTP_CODES.items():
        check(row.get(field) == expected, field)
    check(row.get("status") == "ok" and not row.get("error"), "status_or_error")

    for field in (
        "noaa_grib_range_payload_sha256",
        "noaa_idx_full_payload_sha256",
        "noaa_grib_sha256",
        "noaa_idx_sha256",
    ):
        check(_is_sha(row.get(field)), field)
    for field in ETAG_FIELDS.get(model, ETAG_FIELDS["hrrr_conus"]):
        try:
            _strong_etag(row.get(field), field)
        except ValueError:
            failures.append(field)
    check(
        row.get("noaa_grib_etag") == row.get("noaa_grib_range_etag") == row.get("noaa_grib_recheck_etag"),
        "grib_etag_lineage",
    )
    check(
        row.get("noaa_idx_etag") == row.get("noaa_idx_get_etag") == row.get("noaa_idx_recheck_etag"),
        "idx_etag_lineage",
    )
    check(
        row.get("noaa_grib_sha256") == row.get("noaa_grib_range_payload_sha256"),
        "grib_payload_lineage",
    )
    check(
        row.get("noaa_idx_sha256") == row.get("noaa_idx_full_payload_sha256"),
        "idx_payload_lineage",
    )

    parsed_times: dict[str, datetime] = {}
    for field in UTC_FIELDS:
        try:
            parsed_times[field] = parse_utc(row.get(field), field)
        except ValueError:
            failures.append(field)
    if len(parsed_times) == len(UTC_FIELDS):
        check(
            parsed_times["source_availability_time_utc"]
            == max(
                parsed_times["noaa_grib_last_modified_utc"],
                parsed_times["noaa_idx_last_modified_utc"],
            ),
            "source_availability_max",
        )
        check(
            parsed_times["noaa_grib_last_modified_utc"]
            == parsed_times["noaa_grib_range_last_modified_utc"]
            == parsed_times["noaa_grib_recheck_last_modified_utc"],
            "grib_last_modified_lineage",
        )
        check(
            parsed_times["noaa_idx_last_modified_utc"]
            == parsed_times["noaa_idx_get_last_modified_utc"]
            == parsed_times["noaa_idx_recheck_last_modified_utc"],
            "idx_last_modified_lineage",
        )
        check(
            parsed_times["noaa_initial_access_time_utc"]
            <= parsed_times["noaa_recheck_access_time_utc"],
            "access_chronology",
        )
        check(
            parsed_times["source_availability_time_utc"]
            <= parsed_times["noaa_initial_access_time_utc"],
            "source_before_initial_access",
        )

    try:
        start_text, end_text = str(row.get("noaa_byte_range")).split("-", 1)
        start, end = int(start_text), int(end_text)
        grib_length = _parse_int(row.get("noaa_grib_object_length"), "grib_length", positive=True)
        idx_length = _parse_int(row.get("noaa_idx_object_length"), "idx_length", positive=True)
        range_length = _parse_int(
            row.get("noaa_grib_range_content_length"), "range_length", positive=True
        )
        check(start >= 0 and end >= start and end < grib_length, "byte_range_bounds")
        check(range_length == end - start + 1, "range_content_length")
        content = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", str(row.get("noaa_grib_content_range")))
        check(content is not None, "content_range_format")
        if content:
            c_start, c_end, c_total = (int(item) for item in content.groups())
            check((c_start, c_end) == (start, end), "content_range_bounds")
            check(c_total == grib_length, "content_range_object_length")
        check(idx_length > 0, "idx_object_length")
    except (TypeError, ValueError):
        failures.append("byte_range_certificate")
    return sorted(set(failures))


def _summary_row_hash(row: Mapping[str, str]) -> str:
    return object_sha256({column: str(row.get(column) or "") for column in SUMMARY_COLUMNS})


def _summary_key(row: Mapping[str, str]) -> tuple[str, str, str, str]:
    return (
        str(row.get("station") or ""),
        str(row.get("event_date") or ""),
        str(row.get("model_key") or ""),
        str(row.get("run_time_utc") or ""),
    )


def read_summary_inventory(
    source_dir: Path,
    stations: Mapping[str, Mapping[str, Any]],
    expected_candidates: Mapping[tuple[str, str, str], list[CandidateCycle]],
    policy: Mapping[str, Any],
) -> dict[str, Any]:
    rows_by_key: dict[tuple[str, str, str, str], list[dict[str, str]]] = {}
    errors: list[dict[str, str]] = []
    per_station: dict[str, dict[str, int]] = {}
    failures: list[str] = []
    for station in sorted(stations):
        path = source_dir / f"summary_{station.lower()}.csv"
        per_station[station] = {"rows": 0, "complete_rows": 0, "error_rows": 0}
        try:
            with path.open(newline="", encoding="utf-8") as handle:
                reader = csv.DictReader(handle)
                if reader.fieldnames != SUMMARY_COLUMNS:
                    failures.append(f"{path.name}:schema")
                    continue
                for line_number, row in enumerate(reader, start=2):
                    clean = {column: str(row.get(column) or "") for column in SUMMARY_COLUMNS}
                    key = _summary_key(clean)
                    rows_by_key.setdefault(key, []).append(clean)
                    per_station[station]["rows"] += 1
                    if clean["status"] == "complete":
                        per_station[station]["complete_rows"] += 1
                    else:
                        per_station[station]["error_rows"] += 1
                        errors.append(
                            {
                                "station": clean["station"],
                                "event_date": clean["event_date"],
                                "model_key": clean["model_key"],
                                "run_time_utc": clean["run_time_utc"],
                                "line_number": str(line_number),
                                "error": clean["error"],
                                "status": clean["status"],
                                "expected_valid_hours": clean["expected_valid_hours"],
                                "collected_valid_hours": clean["collected_valid_hours"],
                            }
                        )
        except OSError as exc:
            failures.append(f"{path.name}:read:{exc}")

    expected_keys = {
        candidate.key
        for candidates in expected_candidates.values()
        for candidate in candidates
    }
    observed_keys = set(rows_by_key)
    if observed_keys != expected_keys:
        failures.append(
            "summary_candidate_key_set:" + json.dumps(
                {
                    "missing": sorted(expected_keys - observed_keys)[:20],
                    "extra": sorted(observed_keys - expected_keys)[:20],
                },
                sort_keys=True,
            )
        )

    valid_complete: dict[tuple[str, str, str, str], dict[str, str]] = {}
    conflicting_complete: list[dict[str, Any]] = []
    for key, rows in sorted(rows_by_key.items()):
        complete_rows = [row for row in rows if row["status"] == "complete"]
        if len(complete_rows) > 1:
            hashes = {_summary_row_hash(row) for row in complete_rows}
            if len(hashes) > 1:
                conflicting_complete.append(
                    {"key": key, "hashes": sorted(hashes), "count": len(complete_rows)}
                )
                continue
        if complete_rows:
            row = complete_rows[0]
            station = stations.get(key[0])
            expected_times = (
                expected_valid_times(key[1], str(station["timezone"]))
                if station is not None
                else ()
            )
            expected_hash = object_sha256([iso_utc(item) for item in expected_times])
            try:
                expected_hours = int(row["expected_valid_hours"])
                collected_hours = int(row["collected_valid_hours"])
            except ValueError:
                expected_hours = collected_hours = -1
            summary_failures = []
            if row["policy_canonical_sha256"] != EXPECTED_POLICY_CANONICAL_SHA256:
                summary_failures.append("policy_canonical_sha256")
            if row["collector_normalized_sha256"] != EXPECTED_COLLECTOR_SHA256:
                summary_failures.append("collector_normalized_sha256")
            if expected_hours != len(expected_times):
                summary_failures.append("expected_valid_hours")
            if collected_hours != expected_hours:
                summary_failures.append("collected_valid_hours")
            if row["expected_valid_time_sha256"] != expected_hash:
                summary_failures.append("expected_valid_time_sha256")
            if row["collected_valid_time_sha256"] != expected_hash:
                summary_failures.append("collected_valid_time_sha256")
            if row["complete_trajectory"] != "True" or row["error"]:
                summary_failures.append("complete_trajectory_or_error")
            try:
                parse_utc(row["trajectory_availability_time_utc"], "trajectory_availability_time_utc")
            except ValueError:
                summary_failures.append("trajectory_availability_time_utc")
            if summary_failures:
                failures.append(f"summary_invalid:{key}:{','.join(summary_failures)}")
            else:
                valid_complete[key] = row

    if conflicting_complete:
        failures.append(f"conflicting_complete_summaries:{len(conflicting_complete)}")
    if failures:
        raise AuditTrustError("; ".join(failures))
    unresolved = sorted(set(rows_by_key) - set(valid_complete))
    recovered = [
        key
        for key, rows in rows_by_key.items()
        if any(row["status"] != "complete" for row in rows) and key in valid_complete
    ]
    return {
        "rows_by_key": rows_by_key,
        "valid_complete": valid_complete,
        "errors": errors,
        "per_station": per_station,
        "row_count": sum(item["rows"] for item in per_station.values()),
        "complete_row_count": sum(item["complete_rows"] for item in per_station.values()),
        "error_row_count": len(errors),
        "unresolved_keys": [list(key) for key in unresolved],
        "failed_then_recovered_keys": [list(key) for key in sorted(recovered)],
        "conflicting_complete": conflicting_complete,
        "expected_key_count": len(expected_keys),
        "unique_key_count": len(observed_keys),
    }


def _coverage_bool(value: str) -> bool:
    return str(value).strip().lower() == "true"


def read_coverage_inventory(
    source_dir: Path,
    expected_candidates: Mapping[tuple[str, str, str], list[CandidateCycle]],
    valid_complete: Mapping[tuple[str, str, str, str], dict[str, str]],
) -> dict[str, Any]:
    rows: list[dict[str, str]] = []
    failures: list[str] = []
    path = source_dir / "coverage.csv"
    try:
        with path.open(newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames != COVERAGE_COLUMNS:
                failures.append("coverage:schema")
            else:
                rows = [
                    {column: str(item.get(column) or "") for column in COVERAGE_COLUMNS}
                    for item in reader
                ]
    except OSError as exc:
        failures.append(f"coverage:read:{exc}")
    by_key: dict[tuple[str, str, str], dict[str, str]] = {}
    for row in rows:
        key = (row["station"], row["event_date"], row["model_key"])
        if key in by_key:
            failures.append(f"coverage:duplicate:{key}")
        by_key[key] = row
    expected_keys = set(expected_candidates)
    if set(by_key) != expected_keys:
        failures.append(
            "coverage:key_set:" + json.dumps(
                {
                    "missing": sorted(expected_keys - set(by_key))[:20],
                    "extra": sorted(set(by_key) - expected_keys)[:20],
                },
                sort_keys=True,
            )
        )
    complete_counts: dict[tuple[str, str, str], int] = {}
    for key, candidates in expected_candidates.items():
        complete_counts[key] = sum(candidate.key in valid_complete for candidate in candidates)
        row = by_key.get(key)
        if row is None:
            continue
        try:
            required = int(row["candidate_cycles_required"])
            complete = int(row["candidate_cycles_complete"])
        except ValueError:
            failures.append(f"coverage:integer:{key}")
            continue
        expected_complete = complete_counts[key]
        if required != len(candidates) or complete != expected_complete:
            failures.append(
                f"coverage:count:{key}:expected={len(candidates)}/{expected_complete}:"
                f"observed={required}/{complete}"
            )
        if _coverage_bool(row["all_candidate_cycles_complete"]) != (
            expected_complete == len(candidates)
        ):
            failures.append(f"coverage:all_flag:{key}")
    if failures:
        raise AuditTrustError("; ".join(failures))
    per_station: dict[str, dict[str, int]] = {}
    for row in rows:
        station = row["station"]
        details = per_station.setdefault(station, {"rows": 0, "all_complete": 0, "complete_candidates": 0})
        details["rows"] += 1
        details["all_complete"] += int(_coverage_bool(row["all_candidate_cycles_complete"]))
        details["complete_candidates"] += int(row["candidate_cycles_complete"])
    return {
        "rows": rows,
        "row_count": len(rows),
        "per_station": per_station,
        "complete_candidate_count": sum(complete_counts.values()),
        "expected_candidate_count": sum(len(item) for item in expected_candidates.values()),
        "all_candidate_cycles_complete_count": sum(
            int(value == len(expected_candidates[key])) for key, value in complete_counts.items()
        ),
    }


def _compact_snapshot_row(row: Mapping[str, str]) -> CompactSnapshotRow:
    return CompactSnapshotRow(
        source_record_sha256=str(row["source_record_sha256"]),
        forecast_valid_time_utc=parse_utc(row["forecast_valid_time_utc"], "forecast_valid_time_utc"),
        temperature_2m_f=float(row["temperature_2m_f"]),
        source_availability_time_utc=parse_utc(
            row["source_availability_time_utc"], "source_availability_time_utc"
        ),
        noaa_initial_access_time_utc=parse_utc(
            row["noaa_initial_access_time_utc"], "noaa_initial_access_time_utc"
        ),
        noaa_recheck_access_time_utc=parse_utc(
            row["noaa_recheck_access_time_utc"], "noaa_recheck_access_time_utc"
        ),
    )


def validate_trajectory_rows(
    expected_times: Sequence[datetime],
    rows: Sequence[CompactSnapshotRow],
    summary: Mapping[str, str] | None,
    cutoff_utc: datetime,
) -> dict[str, Any]:
    """Validate one candidate's full-day row set and return derived evidence.

    The row sequence is intentionally accepted without first converting it to a
    mapping.  That preserves duplicate-hour evidence for focused tests and for
    callers that want to validate an untrusted row stream.  The production
    snapshot reader rejects duplicate valid times before candidate selection.
    """

    expected = tuple(expected_times)
    actual = tuple(sorted(row.forecast_valid_time_utc for row in rows))
    failures: list[str] = []
    if len(actual) != len(set(actual)):
        failures.append("duplicate_valid_hour")
    expected_set = set(expected)
    actual_set = set(actual)
    if expected_set - actual_set:
        failures.append("missing_valid_hour")
    if actual_set - expected_set:
        failures.append("unexpected_valid_hour")
    if not failures and actual != expected:
        failures.append("trajectory_valid_time_mismatch")

    availability: datetime | None = None
    row_hashes: list[str] = []
    max_temperature: float | None = None
    max_temperature_time: datetime | None = None
    if not failures and rows:
        rows_by_time = {row.forecast_valid_time_utc: row for row in rows}
        ordered = [rows_by_time[value] for value in expected]
        availability = max(row.source_availability_time_utc for row in ordered)
        row_hashes = [row.source_record_sha256 for row in ordered]
        max_temperature = max(row.temperature_2m_f for row in ordered)
        max_temperature_time = next(
            row.forecast_valid_time_utc
            for row in ordered
            if row.temperature_2m_f == max_temperature
        )
        if availability > cutoff_utc:
            failures.append("late_whole_trajectory_availability")

    expected_hash = object_sha256([iso_utc(value) for value in expected])
    actual_hash = object_sha256([iso_utc(value) for value in actual])
    if summary is None:
        failures.append("summary_failure_or_missing")
    else:
        if summary.get("expected_valid_time_sha256") != expected_hash:
            failures.append("summary_expected_valid_time_hash")
        if summary.get("collected_valid_time_sha256") != actual_hash:
            failures.append("summary_collected_valid_time_hash")
        try:
            summary_availability = parse_utc(
                summary.get("trajectory_availability_time_utc"),
                "trajectory_availability_time_utc",
            )
        except ValueError:
            failures.append("summary_availability_invalid")
        else:
            if availability is not None and summary_availability != availability:
                failures.append("summary_availability_mismatch")

    return {
        "valid_hours": len(actual),
        "availability_utc": availability,
        "row_hashes": row_hashes,
        "max_temperature_f": max_temperature,
        "max_temperature_valid_time_utc": max_temperature_time,
        "reason_codes": sorted(set(failures)),
    }


def read_target_snapshots(
    source_dir: Path,
    stations: Mapping[str, Mapping[str, Any]],
    expected_candidates: Mapping[tuple[str, str, str], list[CandidateCycle]],
    source_file_hashes: Mapping[str, str],
) -> dict[str, Any]:
    groups: dict[tuple[str, str, str, str], dict[datetime, CompactSnapshotRow]] = {}
    row_counts: dict[str, int] = {}
    invalid_counts: dict[str, int] = {}
    violations: list[dict[str, Any]] = []
    expected_keys = {
        candidate.key
        for key in expected_candidates
        if key[0] in TARGET_STATIONS
        for candidate in expected_candidates[key]
    }
    target_station_map = {station: stations[station] for station in TARGET_STATIONS}
    for station in TARGET_STATIONS:
        filename = f"snapshots_{station.lower()}.csv"
        path = source_dir / filename
        row_counts[station] = 0
        invalid_counts[station] = 0
        previous_sort_key: tuple[str, str, str, str, str] | None = None
        try:
            with path.open(newline="", encoding="utf-8") as handle:
                reader = csv.DictReader(handle)
                if reader.fieldnames != SNAPSHOT_COLUMNS:
                    violations.append({"file": filename, "reason": "schema"})
                    continue
                for line_number, raw in enumerate(reader, start=2):
                    row = {column: str(raw.get(column) or "") for column in SNAPSHOT_COLUMNS}
                    row_counts[station] += 1
                    sort_key = (
                        row["event_date"],
                        row["model_key"],
                        row["run_time_utc"],
                        row["forecast_valid_time_utc"],
                        row["source_record_sha256"],
                    )
                    if previous_sort_key is not None and sort_key < previous_sort_key:
                        violations.append({"file": filename, "line": line_number, "reason": "row_order"})
                    previous_sort_key = sort_key
                    reasons = validate_snapshot_row(row, target_station_map[station])
                    key = (
                        row["station"],
                        row["event_date"],
                        row["model_key"],
                        row["run_time_utc"],
                    )
                    if key not in expected_keys:
                        reasons.append("unexpected_candidate_key")
                    if reasons:
                        invalid_counts[station] += 1
                        if len(violations) < 200:
                            violations.append(
                                {
                                    "file": filename,
                                    "line": line_number,
                                    "key": list(key),
                                    "reason_codes": sorted(set(reasons)),
                                }
                            )
                        continue
                    try:
                        compact = _compact_snapshot_row(row)
                    except (TypeError, ValueError) as exc:
                        invalid_counts[station] += 1
                        if len(violations) < 200:
                            violations.append(
                                {
                                    "file": filename,
                                    "line": line_number,
                                    "key": list(key),
                                    "reason_codes": [f"compact:{exc}"],
                                }
                            )
                        continue
                    by_valid = groups.setdefault(key, {})
                    if compact.forecast_valid_time_utc in by_valid:
                        invalid_counts[station] += 1
                        if len(violations) < 200:
                            violations.append(
                                {
                                    "file": filename,
                                    "line": line_number,
                                    "key": list(key),
                                    "reason_codes": ["duplicate_valid_time"],
                                }
                            )
                        continue
                    by_valid[compact.forecast_valid_time_utc] = compact
        except OSError as exc:
            violations.append({"file": filename, "reason": f"read:{exc}"})
    if sum(invalid_counts.values()) or violations:
        raise AuditTrustError(
            f"target snapshot validation failed: invalid_rows={sum(invalid_counts.values())}, "
            f"violations={len(violations)}"
        )
    return {
        "groups": groups,
        "row_counts": row_counts,
        "invalid_counts": invalid_counts,
        "violations": violations,
        "target_row_count": sum(row_counts.values()),
        "source_file_hashes": {
            f"snapshots_{station.lower()}.csv": source_file_hashes[
                f"snapshots_{station.lower()}.csv"
            ]
            for station in TARGET_STATIONS
        },
    }


def audit_candidates(
    expected_candidates: Mapping[tuple[str, str, str], list[CandidateCycle]],
    stations: Mapping[str, Mapping[str, Any]],
    policy: Mapping[str, Any],
    summary_inventory: Mapping[str, Any],
    snapshot_inventory: Mapping[str, Any],
    source_file_hashes: Mapping[str, str],
    source_manifest_sha256: str,
) -> tuple[list[CandidateAudit], dict[tuple[str, str, str], CandidateAudit | None]]:
    valid_complete = summary_inventory["valid_complete"]
    rows_by_key = summary_inventory["rows_by_key"]
    groups = snapshot_inventory["groups"]
    audited: list[CandidateAudit] = []
    selected: dict[tuple[str, str, str], CandidateAudit | None] = {}
    for slot in sorted(expected_candidates):
        station_name, event_date, model = slot
        if station_name not in TARGET_STATIONS:
            continue
        station = stations[station_name]
        local_decision, decision = decision_0500(event_date, str(station["timezone"]))
        cutoff = decision - timedelta(minutes=int(policy["noaa_safety_margin_minutes"]))
        candidates = expected_candidates[slot]
        slot_audits: list[CandidateAudit] = []
        for candidate in candidates:
            summary = valid_complete.get(candidate.key)
            history = [
                {
                    "status": row["status"],
                    "error": row["error"],
                    "run_time_utc": row["run_time_utc"],
                }
                for row in rows_by_key.get(candidate.key, [])
                if row["status"] != "complete"
            ]
            group = groups.get(candidate.key, {})
            trajectory = validate_trajectory_rows(
                candidate.valid_times_utc,
                list(group.values()),
                summary,
                cutoff,
            )
            reason_codes = list(trajectory["reason_codes"])
            snapshot_name = f"snapshots_{station_name.lower()}.csv"
            row = CandidateAudit(
                candidate=candidate,
                timezone=str(station["timezone"]),
                decision_local=local_decision,
                decision_utc=decision,
                cutoff_utc=cutoff,
                summary_row=summary,
                summary_row_sha256=_summary_row_hash(summary) if summary is not None else "",
                summary_error_history=history,
                snapshot_file=snapshot_name,
                snapshot_file_sha256=source_file_hashes[snapshot_name],
                valid_hours=trajectory["valid_hours"],
                availability_utc=trajectory["availability_utc"],
                row_hashes=trajectory["row_hashes"],
                max_temperature_f=trajectory["max_temperature_f"],
                max_temperature_valid_time_utc=trajectory["max_temperature_valid_time_utc"],
                eligible=not reason_codes,
                selection_status="eligible_pending_selection" if not reason_codes else "excluded",
                reason_codes=sorted(set(reason_codes)),
            )
            slot_audits.append(row)
        eligible = [item for item in slot_audits if item.eligible]
        selected_row: CandidateAudit | None = None
        if eligible:
            max_run = max(item.candidate.run_time_utc for item in eligible)
            latest = [item for item in eligible if item.candidate.run_time_utc == max_run]
            if len(latest) != 1:
                raise AuditTrustError(f"duplicate latest eligible run for {slot}")
            selected_row = latest[0]
            for item in slot_audits:
                if item is selected_row:
                    item.selection_status = "selected"
                    item.reason_codes = ["selected_latest_eligible_run"]
                elif item.eligible:
                    item.selection_status = "eligible_older_than_selected"
                    item.reason_codes = ["eligible_older_than_selected"]
        selected[slot] = selected_row
        audited.extend(slot_audits)
    return audited, selected


def _json_compact(value: Any) -> str:
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"), sort_keys=True)


def candidate_ledger_rows(
    audited: Sequence[CandidateAudit],
    policy: Mapping[str, Any],
    source_manifest_sha256: str,
) -> list[dict[str, Any]]:
    fields: list[dict[str, Any]] = []
    for item in sorted(
        audited,
        key=lambda row: (
            row.candidate.station,
            row.candidate.event_date,
            row.candidate.model_key,
            row.candidate.run_time_utc,
        ),
    ):
        summary = item.summary_row or {}
        fields.append(
            {
                "station": item.candidate.station,
                "event_date": item.candidate.event_date,
                "timezone": item.timezone,
                "model_key": item.candidate.model_key,
                "decision_time_local": item.decision_local,
                "decision_time_utc": iso_utc(item.decision_utc),
                "cutoff_time_utc": iso_utc(item.cutoff_utc),
                "run_time_utc": iso_utc(item.candidate.run_time_utc),
                "expected_valid_hours": len(item.candidate.valid_times_utc),
                "observed_valid_hours": item.valid_hours,
                "summary_status": summary.get("status", "error"),
                "summary_error_history_count": len(item.summary_error_history),
                "summary_error_history": _json_compact(item.summary_error_history),
                "summary_row_sha256": item.summary_row_sha256,
                "trajectory_availability_time_utc": (
                    iso_utc(item.availability_utc) if item.availability_utc else ""
                ),
                "source_availability_cutoff_pass": bool(
                    item.availability_utc is not None and item.availability_utc <= item.cutoff_utc
                ),
                "snapshot_file": item.snapshot_file,
                "snapshot_file_sha256": item.snapshot_file_sha256,
                "input_manifest_sha256": source_manifest_sha256,
                "eligible": item.eligible,
                "selection_status": item.selection_status,
                "reason_codes": _json_compact(item.reason_codes),
            }
        )
    return fields


def selected_daily_rows(
    selected: Mapping[tuple[str, str, str], CandidateAudit | None],
    stations: Mapping[str, Mapping[str, Any]],
    policy: Mapping[str, Any],
    source_manifest_sha256: str,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for slot in sorted(selected):
        station_name, event_date, model = slot
        if station_name not in TARGET_STATIONS:
            continue
        station = stations[station_name]
        local_decision, decision = decision_0500(event_date, str(station["timezone"]))
        item = selected[slot]
        base: dict[str, Any] = {
            "station": station_name,
            "city_name": station["city_name"],
            "timezone": station["timezone"],
            "latitude": station["lat"],
            "longitude": station["lon"],
            "event_date": event_date,
            "model_key": model,
            "decision_time_local": local_decision,
            "decision_time_utc": iso_utc(decision),
            "cutoff_time_utc": iso_utc(
                decision - timedelta(minutes=int(policy["noaa_safety_margin_minutes"]))
            ),
            "utc_day_start": "",
            "utc_day_end": "",
            "expected_valid_hours": len(expected_valid_times(event_date, str(station["timezone"]))),
            "valid_hour_count": 0,
            "full_day_max_temperature_f": "",
            "max_temperature_valid_time_utc": "",
            "run_time_utc": "",
            "trajectory_availability_time_utc": "",
            "snapshot_file": "",
            "snapshot_file_sha256": "",
            "summary_row_sha256": "",
            "input_manifest_sha256": source_manifest_sha256,
            "ordered_source_row_hash_list_sha256": "",
            "selected_source_row_count": 0,
            "selection_status": "missing",
            "selection_reason": "no_eligible_candidate",
        }
        if item is not None:
            valid_times = item.candidate.valid_times_utc
            base.update(
                {
                    "utc_day_start": iso_utc(valid_times[0]),
                    "utc_day_end": iso_utc(valid_times[-1] + timedelta(hours=1)),
                    "valid_hour_count": len(valid_times),
                    "full_day_max_temperature_f": item.max_temperature_f,
                    "max_temperature_valid_time_utc": iso_utc(item.max_temperature_valid_time_utc)
                    if item.max_temperature_valid_time_utc
                    else "",
                    "run_time_utc": iso_utc(item.candidate.run_time_utc),
                    "trajectory_availability_time_utc": iso_utc(item.availability_utc)
                    if item.availability_utc
                    else "",
                    "snapshot_file": item.snapshot_file,
                    "snapshot_file_sha256": item.snapshot_file_sha256,
                    "summary_row_sha256": item.summary_row_sha256,
                    "ordered_source_row_hash_list_sha256": object_sha256(item.row_hashes),
                    "selected_source_row_count": len(item.row_hashes),
                    "selection_status": "selected",
                    "selection_reason": "latest_eligible_run",
                }
            )
        rows.append(base)
    return rows


def write_gz_csv(path: Path, fieldnames: Sequence[str], rows: Iterable[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    with temporary.open("wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", filename="", mtime=0, compresslevel=9) as gz:
            with gzip_text_writer(gz) as text_handle:
                writer = csv.DictWriter(
                    text_handle,
                    fieldnames=list(fieldnames),
                    extrasaction="raise",
                    lineterminator="\n",
                )
                writer.writeheader()
                for row in rows:
                    writer.writerow({field: row.get(field, "") for field in fieldnames})
    os.replace(temporary, path)


class gzip_text_writer:
    def __init__(self, gzip_handle: gzip.GzipFile):
        self.gzip_handle = gzip_handle
        self.text = None

    def __enter__(self):
        import io

        self.text = io.TextIOWrapper(self.gzip_handle, encoding="utf-8", newline="")
        return self.text

    def __exit__(self, exc_type, exc, tb):
        if self.text is not None:
            self.text.flush()
            self.text.detach()


def selected_source_rows(
    source_dir: Path,
    selected: Mapping[tuple[str, str, str], CandidateAudit | None],
    source_file_hashes: Mapping[str, str],
    source_manifest_sha256: str,
    output_path: Path,
) -> dict[str, Any]:
    selected_keys = {
        item.candidate.key: item
        for item in selected.values()
        if item is not None
    }
    evidence_fields = [
        "source_file_sha256",
        "input_manifest_sha256",
        "selected_trajectory_key",
        "selected_row_order",
        *SNAPSHOT_COLUMNS,
    ]
    counts: dict[tuple[str, str, str, str], int] = {}
    hash_lists: dict[tuple[str, str, str, str], list[str]] = {}
    previous_key: tuple[str, str, str, str, str] | None = None

    def rows() -> Iterable[dict[str, Any]]:
        nonlocal previous_key
        for station in TARGET_STATIONS:
            filename = f"snapshots_{station.lower()}.csv"
            path = source_dir / filename
            with path.open(newline="", encoding="utf-8") as handle:
                reader = csv.DictReader(handle)
                for raw in reader:
                    row = {column: str(raw.get(column) or "") for column in SNAPSHOT_COLUMNS}
                    key = (
                        row["station"],
                        row["event_date"],
                        row["model_key"],
                        row["run_time_utc"],
                    )
                    sort_key = (*key, row["forecast_valid_time_utc"])
                    if previous_key is not None and sort_key < previous_key:
                        raise AuditTrustError("selected source rows are not stably ordered")
                    previous_key = sort_key
                    item = selected_keys.get(key)
                    if item is None:
                        continue
                    order = counts.get(key, 0)
                    expected_time = item.candidate.valid_times_utc[order]
                    if row["forecast_valid_time_utc"] != iso_utc(expected_time):
                        raise AuditTrustError(f"selected source valid-time order mismatch for {key}")
                    counts[key] = order + 1
                    hash_lists.setdefault(key, []).append(row["source_record_sha256"])
                    yield {
                        "source_file_sha256": source_file_hashes[filename],
                        "input_manifest_sha256": source_manifest_sha256,
                        "selected_trajectory_key": "|".join(key),
                        "selected_row_order": order,
                        **row,
                    }

    write_gz_csv(output_path, evidence_fields, rows())
    expected_counts = {
        key: len(item.candidate.valid_times_utc) for key, item in selected_keys.items()
    }
    mismatches = [
        {
            "key": list(key),
            "expected": expected,
            "observed": counts.get(key, 0),
        }
        for key, expected in expected_counts.items()
        if counts.get(key, 0) != expected
    ]
    if mismatches:
        raise AuditTrustError(f"selected source row count mismatch: {mismatches[:5]}")
    digest_mismatches = [
        list(key)
        for key, item in selected_keys.items()
        if object_sha256(hash_lists.get(key, [])) != object_sha256(item.row_hashes)
    ]
    if digest_mismatches:
        raise AuditTrustError(f"selected source row hash digest mismatch: {digest_mismatches[:5]}")
    return {
        "row_count": sum(counts.values()),
        "trajectory_count": len(selected_keys),
        "trajectory_row_counts": {"|".join(key): counts[key] for key in sorted(counts)},
    }


def load_v6_joins(
    v6_path: Path,
    selected_daily: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    try:
        observed_hash = file_sha256(v6_path)
    except OSError as exc:
        raise AuditTrustError(f"V6 source-lineage file cannot be read: {exc}") from exc
    if observed_hash != EXPECTED_V6_LINEAGE_SHA256:
        raise AuditTrustError(
            f"V6 source-lineage gzip hash mismatch: expected={EXPECTED_V6_LINEAGE_SHA256}, observed={observed_hash}"
        )
    records: list[dict[str, str]] = []
    try:
        with gzip.open(v6_path, "rt", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            required = {
                "station",
                "event_local_date",
                "decision_time_utc",
                "model",
                "cycle_utc",
                "timing_status",
            }
            if reader.fieldnames is None or not required.issubset(reader.fieldnames):
                raise AuditTrustError("V6 source-lineage schema lacks required join columns")
            for row in reader:
                if row.get("station") in TARGET_STATIONS:
                    records.append({key: str(value or "") for key, value in row.items()})
    except (OSError, gzip.BadGzipFile, UnicodeError) as exc:
        raise AuditTrustError(f"V6 source-lineage archive cannot be read: {exc}") from exc
    # Keep the eight explicit missing-cycle rows in the lineage join.  They are
    # retained V6 decision records and explain why the family denominator is
    # 1,949 while the nonempty cycle comparison denominator is 1,945.
    retained = records
    by_decision: dict[tuple[str, str], list[dict[str, str]]] = {}
    for row in retained:
        by_decision.setdefault((row["station"], row["event_local_date"]), []).append(row)
    if len(by_decision) != 1949:
        raise AuditTrustError(f"V6 retained decision count changed: {len(by_decision)}")
    bad_groups = [key for key, rows in by_decision.items() if len(rows) != 4]
    if bad_groups:
        raise AuditTrustError(f"V6 retained decisions do not have four family rows: {bad_groups[:5]}")
    selected_map = {
        (str(row["station"]), str(row["event_date"]), str(row["model_key"])): row
        for row in selected_daily
    }
    joined = 0
    decision_matches = 0
    v2_missing = 0
    family_stats: dict[str, dict[str, int]] = {}
    for key, rows in sorted(by_decision.items()):
        station, event_date = key
        for row in rows:
            model = {"hrrr": "hrrr_conus", "gfs": "gfs_025"}.get(row["model"])
            if model is None:
                continue
            joined += 1
            v2 = selected_map.get((station, event_date, model))
            if v2 is None or v2.get("selection_status") != "selected":
                v2_missing += 1
                continue
            if v2["decision_time_utc"].replace("+00:00", "Z") == row["decision_time_utc"]:
                decision_matches += 1
            stats = family_stats.setdefault(model, {"joins": 0, "v6_nonmissing": 0, "run_matches": 0})
            stats["joins"] += 1
            if row.get("cycle_utc"):
                stats["v6_nonmissing"] += 1
                if v2.get("run_time_utc") == row["cycle_utc"]:
                    stats["run_matches"] += 1
    return {
        "path": rel_path(v6_path),
        "sha256": observed_hash,
        "retained_decisions": len(by_decision),
        "retained_lineage_rows": len(retained),
        "exact_station_date_joins": len(by_decision),
        "family_join_rows": joined,
        "decision_time_matches": decision_matches,
        "v2_missing_for_v6_family_joins": v2_missing,
        "family": family_stats,
        "cycle_comparison_definition": "v2 selected 05:00 full-day candidate versus V6 lineage cycle; no rows merged",
    }


def _git_code_commit() -> str:
    try:
        result = subprocess.run(
            ["git", "log", "-1", "--format=%H", "--", rel_path(Path(__file__))],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
        return result.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def write_json(path: Path, value: Mapping[str, Any]) -> None:
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(
        json.dumps(value, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    os.replace(temporary, path)


def build_report(validation: Mapping[str, Any], output_hashes: Mapping[str, str]) -> str:
    summary = validation["summary_inventory"]
    coverage = validation["coverage_inventory"]
    selection = validation["selection"]
    v6 = validation["v6_join"]
    lines = [
        "# Geographic-v2 Timestamp Readiness V1",
        "",
        "This is an offline source qualification of one exact mirrored geographic-v2 NOAA attempt.",
        "It does not run a model, market evaluator, or live NOAA recheck.",
        "",
        "## Verdict",
        "",
        "- Experiment readiness: **NO-GO** for the full geographic-v2 experiment.",
        "- Validated subset: **qualified for source characterization only**.",
        "- Global mirrored dataset: **incomplete** (`48,475 / 48,480`; `dataset_complete=false`).",
        "- Fresh live NOAA recheck: **not performed** in this offline milestone.",
        "",
        "The eight target stations retain source rows with exact run/lead/valid-time, ETag,",
        "Last-Modified, payload, byte-range, and station/grid lineage. A selected trajectory is",
        "accepted only when every DST-aware local-day hour is present and the maximum GRIB/index",
        "Last-Modified is at least 15 minutes before the independently derived 05:00 local decision.",
        "These certificates record NOAA object metadata; later retrieval timestamps are not",
        "contemporaneous receipt proof.",
        "",
        "## Source and completeness",
        "",
        f"- Mirrored source manifest SHA-256: `{validation['input_hashes']['source_manifest_sha256']}`",
        f"- Source files hash-checked: {validation['input_hashes']['source_manifest_file_count']} (all declared files)",
        f"- Summary rows: {summary['row_count']} ({summary['complete_row_count']} complete, {summary['error_row_count']} explicit error rows)",
        f"- Unique summary keys: {summary['unique_key_count']} / {summary['expected_key_count']}",
        f"- Unresolved summary keys: {len(summary['unresolved_keys'])}",
        f"- Failed-then-recovered summary keys: {len(summary['failed_then_recovered_keys'])}",
        f"- Coverage rows: {coverage['row_count']} (expected 12,120)",
        f"- Coverage complete candidates: {coverage['complete_candidate_count']} / {coverage['expected_candidate_count']}",
        "",
        "The five incomplete jobs and all historical retry errors remain in the inventory. Error",
        "rows are never treated as accepted trajectories; a later complete row for the same key",
        "is retained as a recovered candidate with its error history preserved.",
        "",
        "## 05:00 candidate qualification",
        "",
        f"- Source window: {selection['source_window_start']} through {selection['source_window_end']} ({selection['source_window_dates']} dates)",
        f"- Target slots: {selection['expected_slots']} (8 stations × 303 dates × 2 families)",
        f"- Selected full-day trajectories: {selection['selected_slots']}",
        f"- Missing selections: {selection['missing_slots']}",
        f"- Selected source rows: {validation['selected_source_rows']['row_count']}",
        "",
        "Candidate cycles are the four originally declared extended 00/06/12/18 UTC cycles",
        "from the locked geographic-v2 rule. Selection uses initialization time after the whole",
        "trajectory passes the 05:00-local minus 15-minute source-availability cutoff.",
        "",
        "## Earlier V6 joins",
        "",
        f"- V6 lineage gzip SHA-256: `{v6['sha256']}`",
        f"- Retained V6 05:00 decisions: {v6['retained_decisions']}",
        f"- Exact station-date joins: {v6['exact_station_date_joins']}",
        f"- V6 family rows joined: {v6['family_join_rows']}",
        f"- Decision timestamp matches: {v6['decision_time_matches']}",
        f"- V2 family cycle matches: {json.dumps(v6['family'], sort_keys=True)}",
        "",
        "The V6-derived views use assumed publication delays and remain a separate lineage. No",
        "values are merged into V6. This collection certifies HRRR/GFS only; it does not certify",
        "GEFS or every-cycle V6 HRRR/GFS behavior by implication.",
        "",
        "## Freshness and limitations",
        "",
        "- The original collection's immediate re-HEAD fields are validated as row lineage.",
        "- The required immediate re-HEAD before evaluation is a new live operation and is not",
        "  satisfied by this offline audit; `noaa_source_recheck_manifest.json` is absent from the mirror.",
        "- The global `dataset_complete=false` verdict is preserved and blocks a full experiment.",
        "- This is a geographic replication after prior repository exposure, not pristine confirmation.",
        "- No model fitting, scoring, market data, GEFS qualification, or live source request was run.",
        "",
        "## Output hashes",
        "",
    ]
    lines.extend(f"- `{name}`: `{digest}`" for name, digest in sorted(output_hashes.items()))
    lines.append("")
    lines.append("Detailed row evidence is in `selected_source_rows.csv.gz`; all candidate reasons are in `candidate_ledger.csv.gz`.")
    lines.append("")
    return "\n".join(lines)


def run_audit(
    *,
    source_dir: Path = DEFAULT_SOURCE_DIR,
    policy_path: Path = DEFAULT_POLICY,
    v6_lineage_path: Path = DEFAULT_V6_LINEAGE,
    report_dir: Path = DEFAULT_REPORT_DIR,
) -> dict[str, Any]:
    policy, station_catalog, policy_hashes = load_locked_policy(policy_path)
    all_expected = expected_key_map(station_catalog, policy)
    source_manifest, source_file_hashes, _ = source_manifest_inventory(source_dir)
    source_manifest_sha = file_sha256(source_dir / "manifest.json")
    summary = read_summary_inventory(source_dir, station_catalog, all_expected, policy)
    coverage = read_coverage_inventory(source_dir, all_expected, summary["valid_complete"])
    snapshots = read_target_snapshots(source_dir, station_catalog, all_expected, source_file_hashes)
    audited, selected = audit_candidates(
        all_expected,
        station_catalog,
        policy,
        summary,
        snapshots,
        source_file_hashes,
        source_manifest_sha,
    )
    ledger_rows = candidate_ledger_rows(audited, policy, source_manifest_sha)
    daily_rows = selected_daily_rows(selected, station_catalog, policy, source_manifest_sha)
    report_dir.mkdir(parents=True, exist_ok=True)
    ledger_path = report_dir / "candidate_ledger.csv.gz"
    daily_path = report_dir / "selected_daily_forecasts.csv.gz"
    source_rows_path = report_dir / "selected_source_rows.csv.gz"
    ledger_fields = list(ledger_rows[0]) if ledger_rows else []
    daily_fields = list(daily_rows[0]) if daily_rows else []
    write_gz_csv(ledger_path, ledger_fields, ledger_rows)
    write_gz_csv(daily_path, daily_fields, daily_rows)
    selected_evidence = selected_source_rows(
        source_dir,
        selected,
        source_file_hashes,
        source_manifest_sha,
        source_rows_path,
    )
    selected_rows_count = sum(row["selection_status"] == "selected" for row in daily_rows)
    missing_count = sum(row["selection_status"] != "selected" for row in daily_rows)
    by_station_model: dict[str, dict[str, int]] = {}
    for row in daily_rows:
        item = by_station_model.setdefault(row["station"], {model: 0 for model in MODELS})
        if row["selection_status"] == "selected":
            item[row["model_key"]] += 1
    selection_metrics = {
        "source_window_start": EXPECTED_START,
        "source_window_end": EXPECTED_END,
        "source_window_dates": len(date_range(EXPECTED_START, EXPECTED_END)),
        "decision_definition": "05:00:00 station-local",
        "safety_margin_minutes": int(policy["noaa_safety_margin_minutes"]),
        "expected_slots": len(TARGET_STATIONS) * len(date_range(EXPECTED_START, EXPECTED_END)) * len(MODELS),
        "selected_slots": selected_rows_count,
        "missing_slots": missing_count,
        "by_station_selected_counts": by_station_model,
        "candidate_ledger_rows": len(ledger_rows),
    }
    v6_join = load_v6_joins(v6_lineage_path, daily_rows)
    input_hashes = {
        "source_manifest_sha256": source_manifest_sha,
        "source_manifest_file_count": len(source_file_hashes),
        "policy_path": rel_path(policy_path),
        "policy_raw_sha256": policy_hashes["raw_sha256"],
        "policy_normalized_sha256": policy_hashes["normalized_sha256"],
        "policy_canonical_sha256": policy_hashes["canonical_sha256"],
        "station_catalog_normalized_sha256": policy_hashes["station_catalog_normalized_sha256"],
        "v6_lineage_sha256": v6_join["sha256"],
    }
    output_hashes = {
        ledger_path.name: file_sha256(ledger_path),
        daily_path.name: file_sha256(daily_path),
        source_rows_path.name: file_sha256(source_rows_path),
    }
    validation: dict[str, Any] = {
        "audit_id": "geographic_v2_timestamp_readiness_v1",
        "scope": "offline source qualification; no model fitting or market evaluation",
        "verdict": "NO_GO_FOR_FULL_GEOGRAPHIC_EXPERIMENT",
        "validated_subset_verdict": "QUALIFIED_FOR_SOURCE_CHARACTERIZATION_ONLY",
        "fresh_live_recheck": {
            "performed": False,
            "verdict": "NOT_SATISFIED_OFFLINE",
            "required_by_policy": True,
            "reason": "No live NOAA request was made; mirrored attempt has no fresh recheck manifest.",
        },
        "global_manifest": {
            "dataset_complete": bool(source_manifest["dataset_complete"]),
            "jobs_complete": int(source_manifest["jobs_complete"]),
            "jobs_total": int(source_manifest["jobs_total"]),
            "generated_at_utc": source_manifest.get("generated_at_utc"),
        },
        "input_hashes": input_hashes,
        "summary_inventory": {
            key: value
            for key, value in summary.items()
            if key not in {"rows_by_key", "valid_complete"}
        },
        "coverage_inventory": {
            key: value for key, value in coverage.items() if key != "rows"
        },
        "snapshot_validation": {
            key: value for key, value in snapshots.items() if key != "groups"
        },
        "selection": selection_metrics,
        "selected_source_rows": selected_evidence,
        "v6_join": v6_join,
        "output_hashes_sha256": output_hashes,
        "code": {
            "path": rel_path(Path(__file__)),
            "raw_sha256": file_sha256(Path(__file__)),
            "normalized_sha256": normalized_file_sha256(Path(__file__)),
            "commit": _git_code_commit(),
        },
        "limitations": [
            "Source availability is NOAA GRIB/index Last-Modified metadata, distinct from contemporaneous receipt proof.",
            "A fresh immediate re-HEAD within 60 minutes before evaluation was not performed offline.",
            "The global mirrored dataset is incomplete and remains dataset_complete=false.",
            "Only HRRR extended cycles and GFS 0.25-degree cycles are qualified here; no GEFS claim follows.",
            "This is geographic replication after prior repository exposure, not pristine independent confirmation.",
            "No values are merged into V6 and no model or market evaluator was run.",
        ],
    }
    validation_path = report_dir / "validation.json"
    write_json(validation_path, validation)
    report_text = build_report(validation, output_hashes)
    report_path = report_dir / "REPORT.md"
    report_path.write_text(report_text, encoding="utf-8", newline="\n")
    final_output_hashes = {
        "REPORT.md": file_sha256(report_path),
        "validation.json": file_sha256(validation_path),
        **output_hashes,
    }
    manifest = {
        "manifest_schema_version": 1,
        "audit_id": validation["audit_id"],
        "scope": validation["scope"],
        "source_attempt": {
            "path": rel_path(source_dir),
            "manifest_path": rel_path(source_dir / "manifest.json"),
            "manifest_sha256": source_manifest_sha,
            "declared_file_count": len(source_file_hashes),
            "dataset_complete": source_manifest["dataset_complete"],
            "jobs_complete": source_manifest["jobs_complete"],
            "jobs_total": source_manifest["jobs_total"],
        },
        "input_hashes_sha256": {
            key: value
            for key, value in input_hashes.items()
            if key.endswith("_sha256")
        },
        "input_paths": {
            "policy": input_hashes["policy_path"],
            "source_attempt": rel_path(source_dir),
            "v6_lineage": rel_path(v6_lineage_path),
        },
        "code": validation["code"],
        "outputs_sha256": final_output_hashes,
        "deterministic_gzip": True,
        "output_manifest_excludes_self": True,
        "coverage": {
            "target_stations": list(TARGET_STATIONS),
            "models": list(MODELS),
            "source_window_start": EXPECTED_START,
            "source_window_end": EXPECTED_END,
            "selected_slots": selected_rows_count,
            "missing_slots": missing_count,
            "selected_source_rows": selected_evidence["row_count"],
        },
    }
    write_json(report_dir / "manifest.json", manifest)
    validation["output_hashes_sha256"] = output_hashes
    return validation


def _failure_outputs(report_dir: Path, message: str, context: Mapping[str, Any] | None = None) -> None:
    report_dir.mkdir(parents=True, exist_ok=True)
    for name in (
        "candidate_ledger.csv.gz",
        "selected_daily_forecasts.csv.gz",
        "selected_source_rows.csv.gz",
        "manifest.json",
        "HANDOFF.md",
    ):
        (report_dir / name).unlink(missing_ok=True)
    validation = {
        "audit_id": "geographic_v2_timestamp_readiness_v1",
        "verdict": "NO_GO_TRUST_INVARIANT_FAILURE",
        "dependent_extraction_stopped": True,
        "failure": message,
        "context": dict(context or {}),
    }
    write_json(report_dir / "validation.json", validation)
    (report_dir / "REPORT.md").write_text(
        "# Geographic-v2 Timestamp Readiness V1\n\n"
        "**NO-GO:** dependent extraction stopped after an input trust invariant failed.\n\n"
        f"Failure: `{message}`\n",
        encoding="utf-8",
        newline="\n",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, default=DEFAULT_SOURCE_DIR)
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    parser.add_argument("--v6-lineage", type=Path, default=DEFAULT_V6_LINEAGE)
    parser.add_argument("--report-dir", type=Path, default=DEFAULT_REPORT_DIR)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        result = run_audit(
            source_dir=args.source_dir.resolve(),
            policy_path=args.policy.resolve(),
            v6_lineage_path=args.v6_lineage.resolve(),
            report_dir=args.report_dir.resolve(),
        )
    except AuditTrustError as exc:
        _failure_outputs(args.report_dir.resolve(), str(exc))
        print(json.dumps({"verdict": "NO_GO_TRUST_INVARIANT_FAILURE", "failure": str(exc)}, indent=2))
        return 2
    print(json.dumps({
        "verdict": result["verdict"],
        "selected_slots": result["selection"]["selected_slots"],
        "missing_slots": result["selection"]["missing_slots"],
        "selected_source_rows": result["selected_source_rows"]["row_count"],
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
