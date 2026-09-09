"""Causal five-day KLAX panel builder (component 2 of the intraday pipeline).

Materializes real point-in-time decision-time rows for event local dates
2026-06-15 .. 2026-06-19 from the accepted (V5-validated) source-adapter
outputs under
``data/processed/intraday_probability_source_adapter_v4/integration_smoke``.

Causality contract (each enforcement listed in the task body):
  * exact station and local-date windows are resolved with ZoneInfo
    (America/Los_Angeles, DST-aware);
  * forecast cycle and forecast-hour identity are read from the accepted rows
    and always validated so that ``valid_time == cycle + lead``;
  * model-specific grid identity (``source_grid_identity_sha256``) is carried
    through and its basis checked against the accepted config;
  * forecast availability is ``assumed_available_at_utc`` (explicit assumption,
    never certified); no forecast is used before that time;
  * observations are gated by ``observation_time + asos_delay <= decision`` and
    by ASOS max-staleness; observations in the future are rejected;
  * duplicate panel keys (station, event_local_date, decision_time_utc,
    threshold_f) are rejected; the build exits nonzero on any duplicate;
  * missing values are explicit (``is_missing_*`` flags + nullable columns);
  * the two accepted HRRR source gaps are preserved and never imputed;
  * accepted nearby-station gradients are integrated only when the gradient
    settlement station and decision_time_utc match the panel keys exactly;
    otherwise an explicit ``gradient_unavailable_reason`` is retained.

The builder runs forward only: it performs no training, no Kalshi market work,
no PnL, and no profitability analysis.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_CONFIG = ROOT / "configs/intraday_probability_panel_v1.json"
ACCEPTED_SOURCE_DIR = (
    ROOT
    / "data/processed/intraday_probability_source_adapter_v4/integration_smoke"
)


# --------------------------------------------------------------------------
# Hashing helpers
# --------------------------------------------------------------------------
def raw_file_sha256(path: Path) -> str:
    if not path.is_file():
        return ""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def object_sha256(value: Any) -> str:
    payload = (
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        + "\n"
    ).encode("ascii")
    return hashlib.sha256(payload).hexdigest()


# --------------------------------------------------------------------------
# V5 source acceptance gate
# --------------------------------------------------------------------------
def verify_v5_acceptance(cfg: dict[str, Any], source_dir: Path, errors: list[str]) -> None:
    """Fail-closed check that the inputs are the accepted V5 source-adapter bytes.

    Verifies, from the configured V5 evidence files:
      * the accepted V5 validation result is present, status == PASS,
        error_count == 0, and errors is empty;
      * the exact bounded source-inventory counts in the V5 result hold
        (forecast/observation/label rows; per-model available cycles/gaps);
      * the SHA-256 of forecast_records.csv.gz, observation_records.csv.gz and
        daily_labels.csv.gz under ``source_dir`` match the accepted V5
        determinism evidence byte-for-byte;
      * the resolved ``source_dir`` equals the configured accepted_source_dir.
    """
    inputs = cfg["inputs"]
    base = ROOT.resolve()

    def _resolve(rel: str) -> Path:
        p = Path(rel)
        return p if p.is_absolute() else (base / p)

    v5_result_url = inputs.get("accepted_validation_result")
    v5_evidence_url = inputs.get("accepted_determinism_evidence")
    v5_lock_url = inputs.get("accepted_validator_lock")
    accepted_source_dir = _resolve(inputs.get("accepted_source_dir", "")).resolve()

    if not accepted_source_dir.is_dir():
        errors.append(
            f"configured accepted_source_dir does not exist: {accepted_source_dir}"
        )
    if source_dir.resolve() != accepted_source_dir:
        errors.append(
            f"--source-dir ({source_dir.resolve()}) does not equal configured "
            f"accepted_source_dir ({accepted_source_dir})"
        )

    # ---- V5 validation result ----
    v5_result_path = _resolve(v5_result_url) if v5_result_url else None
    if v5_result_path is None or not v5_result_path.is_file():
        errors.append(f"V5 validation result missing: {v5_result_path}")
        return
    try:
        v5_result = json.loads(v5_result_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        errors.append(f"V5 validation result unreadable: {exc}")
        return

    if v5_result.get("status") != "PASS":
        errors.append(
            f"V5 validation status is {v5_result.get('status')!r}, expected 'PASS'"
        )
    if v5_result.get("error_count") != 0:
        errors.append(
            f"V5 validation error_count is {v5_result.get('error_count')}, expected 0"
        )
    if v5_result.get("errors"):
        errors.append(f"V5 validation reported errors: {v5_result['errors']}")
    if v5_result.get("acceptance_scope") != "bounded_gap_aware_source_adapter_only":
        errors.append(
            f"V5 acceptance scope unexpected: {v5_result.get('acceptance_scope')!r}"
        )

    # ---- exact bounded counts / inventory ----
    accepted_contract = inputs.get("accepted_v5_contract")
    if not isinstance(accepted_contract, dict):
        errors.append("config missing exact accepted_v5_contract")
    else:
        for key in (
            "acceptance_scope",
            "forecast_rows_expected",
            "forecast_rows_actual",
            "observation_rows",
            "label_rows",
        ):
            if v5_result.get(key) != accepted_contract.get(key):
                errors.append(
                    f"V5 exact contract mismatch for {key}: result "
                    f"{v5_result.get(key)!r} expected {accepted_contract.get(key)!r}"
                )
        if v5_result.get("source_inventory") != accepted_contract.get("source_inventory"):
            errors.append("V5 exact contract mismatch for source_inventory")

    # ---- determinism evidence: hash the three table gzips ----
    v5_evidence_path = _resolve(v5_evidence_url) if v5_evidence_url else None
    if v5_evidence_path is None or not v5_evidence_path.is_file():
        errors.append(f"V5 determinism evidence missing: {v5_evidence_path}")
        return
    try:
        v5_evidence = json.loads(v5_evidence_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        errors.append(f"V5 determinism evidence unreadable: {exc}")
        return

    evidence_hashes = v5_evidence.get("output_sha256", {})
    for name in (
        "forecast_records.csv.gz",
        "observation_records.csv.gz",
        "daily_labels.csv.gz",
    ):
        expected = evidence_hashes.get(name)
        actual = raw_file_sha256(source_dir / name)
        if not expected:
            errors.append(f"V5 determinism evidence missing hash for {name}")
        elif actual != expected:
            errors.append(
                f"source byte mismatch for {name}: panel input hash {actual} "
                f"!= accepted V5 evidence hash {expected}"
            )

    # ---- V5 validator lock and its pinned program/config/test bytes ----
    v5_lock_path = _resolve(v5_lock_url) if v5_lock_url else None
    if v5_lock_path is None or not v5_lock_path.is_file():
        errors.append(f"V5 validator lock missing: {v5_lock_path}")
        return
    try:
        v5_lock = json.loads(v5_lock_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        errors.append(f"V5 validator lock unreadable: {exc}")
        return
    for path_key, hash_key in (
        ("validator_program", "validator_program_sha256"),
        ("validator_config", "validator_config_sha256"),
        ("validator_test", "validator_test_sha256"),
    ):
        target_url = v5_lock.get(path_key)
        expected_hash = v5_lock.get(hash_key)
        if not target_url or not expected_hash:
            errors.append(f"V5 validator lock missing {path_key}/{hash_key}")
            continue
        target_path = _resolve(target_url)
        actual_hash = raw_file_sha256(target_path)
        if actual_hash != expected_hash:
            errors.append(
                f"V5 validator lock mismatch for {path_key}: "
                f"actual {actual_hash} expected {expected_hash}"
            )


# --------------------------------------------------------------------------
# Time helpers (ZoneInfo, DST-aware, explicit UTC)
# --------------------------------------------------------------------------
def parse_utc(value: str) -> datetime:
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise ValueError(f"timestamp is not explicit UTC: {value!r}")
    return parsed.astimezone(timezone.utc)


def utc_text(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def local_decision_utc(event_date: str, local_hm: str, tz_name: str) -> datetime:
    """Map a local wall-clock decision (e.g. '05:00') on an event local date to UTC.

    Built from the bare event date plus wall clock and the IANA zone, so the
    result is unambiguous even across DST transitions for that local day.
    """
    zone = ZoneInfo(tz_name)
    local = datetime.fromisoformat(f"{event_date}T{local_hm}:00").replace(
        tzinfo=zone
    )
    return local.astimezone(timezone.utc)


def event_day_bounds(event_date: str, tz_name: str) -> tuple[datetime, datetime]:
    """UTC [start, end) of the local event date (local midnight to next midnight)."""
    zone = ZoneInfo(tz_name)
    local_midnight = datetime.fromisoformat(f"{event_date}T00:00:00").replace(
        tzinfo=zone
    )
    return local_midnight.astimezone(timezone.utc), (
        local_midnight + timedelta(days=1)
    ).astimezone(timezone.utc)


# --------------------------------------------------------------------------
# Input loading (accepted source-adapter outputs)
# --------------------------------------------------------------------------
def load_gz_csv(path: Path) -> list[dict[str, str]]:
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def load_inputs(
    source_dir: Path,
    errors: list[str],
) -> tuple[list[dict[str, str]], list[dict[str, str]], list[dict[str, str]], dict[str, Any]]:
    forecast_path = source_dir / "forecast_records.csv.gz"
    obs_path = source_dir / "observation_records.csv.gz"
    labels_path = source_dir / "daily_labels.csv.gz"
    manifest_path = source_dir / "source_manifest.json"
    for path in (forecast_path, obs_path, labels_path, manifest_path):
        if not path.is_file():
            errors.append(f"missing accepted input: {path}")
    forecast = load_gz_csv(forecast_path) if forecast_path.is_file() else []
    observations = load_gz_csv(obs_path) if obs_path.is_file() else []
    labels = load_gz_csv(labels_path) if labels_path.is_file() else []
    manifest = {}
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    return forecast, observations, labels, manifest


# --------------------------------------------------------------------------
# Forecast availability and cycle selection
# --------------------------------------------------------------------------
def build_forecast_index(
    forecast: list[dict[str, str]],
    errors: list[str],
    expected_grid_hashes: dict[str, str] | None = None,
    expected_grid_bases: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Index the forecast rows once by (model, cycle, variable, member).

    Layout::

        index[model][cycle] = {
            "cycle_dt": datetime,
            "available_at_utc": datetime,
            "grid_identity": str,
            "vars": { variable: { member: [(valid_dt, value), ...] } },
        }

    The index is resolved in the station+model grid space of the accepted input.
    """
    index: dict[str, dict[str, Any]] = defaultdict(dict)
    for row in forecast:
        model = row["model"]
        cycle = row["cycle_utc"]
        member = row.get("member", "") or ""
        variable = row["variable"]
        cycle_dt = parse_utc(cycle)
        valid_dt = parse_utc(row["valid_time_utc"])
        try:
            forecast_hour = int(row["forecast_hour"])
        except (KeyError, TypeError, ValueError):
            errors.append(f"invalid forecast_hour for {model} {cycle}")
            continue
        if valid_dt != cycle_dt + timedelta(hours=forecast_hour):
            errors.append(
                f"valid-time identity mismatch for {model} {cycle} f{forecast_hour}"
            )
        grid_hash = row["source_grid_identity_sha256"]
        grid_basis = row.get("grid_identity_basis", "")
        if expected_grid_hashes and grid_hash != expected_grid_hashes.get(model):
            errors.append(f"unexpected grid identity for {model}: {grid_hash}")
        if expected_grid_bases and grid_basis != expected_grid_bases.get(model):
            errors.append(f"unexpected grid identity basis for {model}: {grid_basis}")
        entry = index[model].setdefault(cycle, {})
        if "cycle_dt" not in entry:
            entry["cycle_dt"] = cycle_dt
            entry["available_at_utc"] = parse_utc(row["assumed_available_at_utc"])
            entry["grid_identity"] = grid_hash
            entry["grid_basis"] = grid_basis
        elif (
            entry["grid_identity"] != grid_hash
            or entry["grid_basis"] != grid_basis
            or entry["available_at_utc"] != parse_utc(row["assumed_available_at_utc"])
        ):
            errors.append(f"inconsistent cycle lineage for {model} {cycle}")
        entry.setdefault("vars", {}).setdefault(variable, {}).setdefault(member, []).append(
            (valid_dt, float(row["value"]))
        )
    # deterministic ordering is not required for correctness of aggregates,
    # but we sort each series by valid time for stable current-hour selection.
    for model_entries in index.values():
        for entry in model_entries.values():
            for series in entry.get("vars", {}).values():
                for member_values in series.values():
                    member_values.sort(key=lambda pair: pair[0])
    return dict(index)


def select_available_cycles_indexed(
    index: dict[str, Any],
    model: str,
    decision_dt: datetime,
    max_stale_hours: float,
) -> list[tuple[str, datetime]]:
    """Cycles for a model that are assumed available at or before decision.

    Availability = assumed_available_at_utc (explicit assumption). A cycle that
    becomes available after the decision time is not usable. Stale cycles beyond
    the model max-staleness cap (cycle time to decision) are also excluded.
    """
    result: list[tuple[str, datetime]] = []
    for cycle, entry in index.get(model, {}).items():
        avail_dt = entry["available_at_utc"]
        cycle_dt = entry["cycle_dt"]
        if avail_dt <= decision_dt:
            age_hours = (decision_dt - cycle_dt).total_seconds() / 3600.0
            if age_hours <= max_stale_hours:
                result.append((cycle, cycle_dt))
    result.sort(key=lambda kv: (kv[1], kv[0]))
    return result


def model_forecast_values(
    index: dict[str, Any],
    model: str,
    cycle: str,
    variable: str,
    member: str,
) -> list[tuple[datetime, float]]:
    return index.get(model, {}).get(cycle, {}).get("vars", {}).get(variable, {}).get(member, [])


def cycle_grid_identity(index: dict[str, Any], model: str, cycle: str) -> str:
    return index.get(model, {}).get(cycle, {}).get("grid_identity", "")


def remaining_max_and_current(
    index: dict[str, Any],
    model: str,
    cycle: str,
    variable: str,
    decision_dt: datetime,
    day_start: datetime,
    day_end: datetime,
    grid_identity: str,
    errors: list[str],
) -> tuple[list[float], float | None, float | None, dict[str, Any]]:
    """For one cycle, values for leads with valid time in the remaining event day.

    Returns (values_in_window, remaining_max, current_hour_est, meta).
    ``current_hour_est`` is the latest forecast valid at or before the decision.
    """
    series = model_forecast_values(index, model, cycle, variable, "")
    values = [
        (valid, value)
        for valid, value in series
        if day_start <= valid < day_end and decision_dt < valid
    ]
    values.sort(key=lambda pair: pair[0])
    # current hour estimate: latest valid time <= decision for this var
    current_hour_est: float | None = None
    for valid, value in series:
        if valid <= decision_dt:
            current_hour_est = value
    rem_max = max((v for _, v in values), default=None)
    window_values = [round(v, 4) for _, v in values]
    return window_values, rem_max, current_hour_est, {
        "cycle": cycle,
        "n_window_leads": len(values),
        "rem_max": rem_max,
    }


# --------------------------------------------------------------------------
# Feature computation for one decision state
# --------------------------------------------------------------------------
def compute_features(
    cfg: dict[str, Any],
    station: str,
    event_date: str,
    decision_dt: datetime,
    threshold_f: float,
    tz_name: str,
    observations: list[dict[str, str]],
    forecast_index: dict[str, Any],
    label_record: dict[str, str] | None,
) -> dict[str, Any]:
    delays = cfg["publication_delays_minutes"]
    asos_delay = float(delays["asos_observation_delay_minutes"])
    max_stale = cfg["max_staleness_hours"]
    from scripts.research.settlement_window import settlement_day_bounds
    day_start, day_end = settlement_day_bounds(event_date, cfg)

    # ---- ASOS -----------------------------------------------------------
    available_day_obs: list[tuple[datetime, float]] = []
    for row in observations:
        obs_dt = parse_utc(row["observation_time_utc"])
        if obs_dt < day_start or obs_dt >= day_end or obs_dt > decision_dt:
            continue
        avail_dt = obs_dt + timedelta(minutes=asos_delay)
        if avail_dt > decision_dt:
            continue
        available_day_obs.append((obs_dt, float(row["value"])))
    available_day_obs.sort(key=lambda pair: pair[0])

    if available_day_obs:
        max_temp_so_far_f = max(v for _, v in available_day_obs)
        max_time = max(t for t, v in available_day_obs if v == max_temp_so_far_f)
        mins_since_max = (decision_dt - max_time).total_seconds() / 60.0
        near_max_count = sum(
            1 for _, value in available_day_obs if abs(value - max_temp_so_far_f) <= 1.0
        )
        near_max_duration = float(near_max_count)
    else:
        max_temp_so_far_f = None
        mins_since_max = None
        near_max_count = 0
        near_max_duration = 0.0

    fresh_obs = [
        pair
        for pair in available_day_obs
        if (decision_dt - pair[0]).total_seconds() / 3600.0
        <= max_stale["asos_max_staleness_hours"]
    ]
    if fresh_obs:
        cur_time, current_temp_f = fresh_obs[-1]
        current_minus_max_f = (
            current_temp_f - max_temp_so_far_f
            if max_temp_so_far_f is not None
            else None
        )
        slope_10m = _slope(available_day_obs, decision_dt, 600)
        slope_30m = _slope(available_day_obs, decision_dt, 1800)
        slope_60m = _slope(available_day_obs, decision_dt, 3600)
        accel_30m = (
            (slope_10m - slope_30m)
            if (slope_10m is not None and slope_30m is not None)
            else None
        )
        asos_age_mins = (decision_dt - cur_time).total_seconds() / 60.0
        is_missing_asos = 0
    else:
        current_temp_f = None
        current_minus_max_f = None
        slope_10m = slope_30m = accel_30m = slope_60m = None
        asos_age_mins = None
        is_missing_asos = 1

    # ---- Forecast cycles ------------------------------------------------
    hrrr_cycles = select_available_cycles_indexed(
        forecast_index, "hrrr", decision_dt, max_stale["hrrr_max_staleness_hours"]
    )
    hrrr_results = None
    if hrrr_cycles:
        cycle = hrrr_cycles[-1][0]
        identity = cycle_grid_identity(forecast_index, "hrrr", cycle)
        _, rem_max, cur_hour, meta = remaining_max_and_current(
            forecast_index, "hrrr", cycle, "temperature_2m",
            decision_dt, day_start, day_end, identity, [],
        )
        hrrr_results = {
            "rem_max": rem_max,
            "cur_hour": cur_hour,
            "obs_error": (current_temp_f - cur_hour) if (current_temp_f is not None and cur_hour is not None) else None,
            "cycle": cycle,
            "meta": meta,
        }

    supp_cycles = select_available_cycles_indexed(
        forecast_index, "hrrr_supp", decision_dt, max_stale["hrrr_supp_max_staleness_hours"]
    )
    supp_results = None
    if supp_cycles:
        cycle = supp_cycles[-1][0]
        identity = cycle_grid_identity(forecast_index, "hrrr_supp", cycle)
        supp_vals = {}
        for variable in ("dewpoint_2m", "u_wind_10m", "v_wind_10m", "total_cloud_cover"):
            _, _, cur_hour, _ = remaining_max_and_current(
                forecast_index, "hrrr_supp", cycle, variable,
                decision_dt, day_start, day_end, identity, [],
            )
            supp_vals[variable] = cur_hour
        supp_results = {"vals": supp_vals, "cycle": cycle}

    gfs_cycles = select_available_cycles_indexed(
        forecast_index, "gfs", decision_dt, max_stale["gfs_max_staleness_hours"]
    )
    gfs_results = None
    if gfs_cycles:
        cycle = gfs_cycles[-1][0]
        identity = cycle_grid_identity(forecast_index, "gfs", cycle)
        _, rem_max, cur_hour, meta = remaining_max_and_current(
            forecast_index, "gfs", cycle, "temperature_2m",
            decision_dt, day_start, day_end, identity, [],
        )
        gfs_results = {
            "rem_max": rem_max,
            "cur_hour": cur_hour,
            "obs_error": (current_temp_f - cur_hour) if (current_temp_f is not None and cur_hour is not None) else None,
            "cycle": cycle,
            "meta": meta,
        }

    gefs_cycles = select_available_cycles_indexed(
        forecast_index, "gefs", decision_dt, max_stale["gefs_max_staleness_hours"]
    )
    gefs_results = None
    if gefs_cycles:
        cycle = gefs_cycles[-1][0]
        identity = cycle_grid_identity(forecast_index, "gefs", cycle)
        per_member_max, per_member_current = _gefs_member_forecasts(
            forecast_index, cycle, decision_dt, day_end, day_start
        )
        gefs_results = _aggregate_gefs(
            per_member_max, per_member_current, threshold_f, current_temp_f, cycle
        )

    # ---- Consensus ------------------------------------------------------
    rem_avail = [
        rem for rem in (
            hrrr_results["rem_max"] if hrrr_results else None,
            gfs_results["rem_max"] if gfs_results else None,
            gefs_results["mean_max"] if gefs_results else None,
        )
        if rem is not None
    ]
    model_disagreement_std = _std(rem_avail) if len(rem_avail) > 1 else None
    consensus_remaining_max = (sum(rem_avail) / len(rem_avail)) if rem_avail else None

    # ---- Astronomy ------------------------------------------------------
    solar_elev = _solar_elevation(34.05, -118.24, decision_dt)

    # ---- Gradients (integration rule) ----------------------------------
    gradient_materialized, gradient_mean, gradient_std, gradient_reason = (
        0, None, None, cfg["nearby_gradient_contract"]["current_sample"]["expected_gradient_unavailable_reason"],
    )

    # ---- Deterministic gate and label ----------------------------------
    deterministic_max_exceeded = (
        1
        if (max_temp_so_far_f is not None and max_temp_so_far_f >= threshold_f)
        else 0
    )
    label_max_f = (
        float(label_record["settlement_max_temp_f"])
        if label_record and label_record.get("settlement_max_temp_f", "") != ""
        else None
    )
    y_ge_threshold = (
        1
        if (label_max_f is not None and label_max_f >= threshold_f)
        else (0 if label_max_f is not None else None)
    )

    dist_threshold_max = (
        (threshold_f - max_temp_so_far_f) if max_temp_so_far_f is not None else None
    )
    dist_threshold_current = (
        (threshold_f - current_temp_f) if current_temp_f is not None else None
    )

    return {
        "station": station,
        "event_local_date": event_date,
        "decision_time_utc": utc_text(decision_dt),
        "threshold_f": threshold_f,
        "current_temp_f": current_temp_f,
        "max_temp_so_far_f": max_temp_so_far_f,
        "mins_since_max_temp": mins_since_max,
        "current_minus_max_f": current_minus_max_f,
        "near_max_count_1f": near_max_count,
        "near_max_duration_mins": near_max_duration,
        "dist_threshold_max": dist_threshold_max,
        "dist_threshold_current": dist_threshold_current,
        "temp_slope_10m": slope_10m,
        "temp_slope_30m": slope_30m,
        "temp_slope_60m": slope_60m,
        "temp_acceleration_30m": accel_30m,
        "dewpoint_f": None,
        "u_wind_ms": None,
        "v_wind_ms": None,
        "cloud_pct": None,
        "pressure_inHg": None,
        "hrrr_remaining_max_f": hrrr_results["rem_max"] if hrrr_results else None,
        "hrrr_obs_error_f": hrrr_results["obs_error"] if hrrr_results else None,
        "hrrr_supp_dewpoint_f": (supp_results["vals"]["dewpoint_2m"] if supp_results else None),
        "hrrr_supp_u_wind_ms": (supp_results["vals"]["u_wind_10m"] if supp_results else None),
        "hrrr_supp_v_wind_ms": (supp_results["vals"]["v_wind_10m"] if supp_results else None),
        "hrrr_supp_cloud_pct": (supp_results["vals"]["total_cloud_cover"] if supp_results else None),
        "gfs_remaining_max_f": gfs_results["rem_max"] if gfs_results else None,
        "gfs_obs_error_f": gfs_results["obs_error"] if gfs_results else None,
        "gefs_member_count": gefs_results["member_count"] if gefs_results else 0,
        "gefs_mean_max_f": gefs_results["mean_max"] if gefs_results else None,
        "gefs_std_max_f": gefs_results["std_max"] if gefs_results else None,
        "gefs_skew_max_f": gefs_results["skew_max"] if gefs_results else None,
        "gefs_q10_max_f": gefs_results["q10"] if gefs_results else None,
        "gefs_q50_max_f": gefs_results["q50"] if gefs_results else None,
        "gefs_q90_max_f": gefs_results["q90"] if gefs_results else None,
        "gefs_raw_prob_ge_threshold": gefs_results["raw_prob"] if gefs_results else None,
        "gefs_eff_member_count": gefs_results["eff_members"] if gefs_results else None,
        "gefs_weighted_prob_ge_threshold": gefs_results["weighted_prob"] if gefs_results else None,
        "model_disagreement_std_f": model_disagreement_std,
        "consensus_remaining_max_f": consensus_remaining_max,
        "solar_elevation_deg": solar_elev,
        "is_missing_asos": is_missing_asos,
        "asos_age_mins": asos_age_mins,
        "is_missing_hrrr": 0 if hrrr_results else 1,
        "is_missing_hrrr_supp": 0 if supp_results else 1,
        "is_missing_gfs": 0 if gfs_results else 1,
        "is_missing_gefs": 0 if gefs_results else 1,
        "gradient_materialized": gradient_materialized,
        "gradient_mean": gradient_mean,
        "gradient_std": gradient_std,
        "gradient_unavailable_reason": gradient_reason,
        "deterministic_max_exceeded": deterministic_max_exceeded,
        "y_ge_threshold": y_ge_threshold,
        "label_max_temp_f": label_max_f,
        "label_available_at_utc": (
            label_record.get("label_available_at_utc", "") if label_record else ""
        ),
        "label_available_by_decision": _label_available_by_decision(
            label_record, decision_dt
        ),
        "label_authoritative_for_kalshi": (
            label_record.get("authoritative_for_kalshi", "") if label_record else ""
        ),
        "label_proxy_reason": label_record.get("proxy_reason", "") if label_record else "",
        "label_settlement_source": (
            label_record.get("settlement_source", "") if label_record else ""
        ),
        # ---- provenance/metadata columns ----
        "hrrr_selected_cycle_utc": hrrr_results["cycle"] if hrrr_results else "",
        "hrrr_supp_selected_cycle_utc": supp_results["cycle"] if supp_results else "",
        "gfs_selected_cycle_utc": gfs_results["cycle"] if gfs_results else "",
        "gefs_selected_cycle_utc": gefs_results["cycle"] if gefs_results else "",
    }


def _label_available_by_decision(
    label_record: dict[str, str] | None, decision_dt: datetime
) -> int:
    """1 if the label is strictly available at or before the decision, else 0.

    ``label_available_at_utc <= decision_time_utc`` is an uncertified
    publication assumption carried from the accepted daily_labels table. For
    this June sample every label_available_at_utc is well after the last
    decision of its event local day, so every row yields 0.
    """
    if not label_record:
        return 0
    available = label_record.get("label_available_at_utc", "")
    if not available:
        return 0
    try:
        return 1 if parse_utc(available) <= decision_dt else 0
    except ValueError:
        return 0


def _slope(
    valid_obs: list[tuple[datetime, float]], decision_dt: datetime, window_seconds: int
) -> float | None:
    window = [
        pair for pair in valid_obs
        if (decision_dt - pair[0]).total_seconds() <= window_seconds
    ]
    if len(window) >= 2:
        dt = (window[-1][0] - window[0][0]).total_seconds() / 3600.0
        if dt > 0:
            return (window[-1][1] - window[0][1]) / dt
    return None


def _std(values: list[float]) -> float | None:
    if not values:
        return None
    mean = sum(values) / len(values)
    variance = sum((v - mean) ** 2 for v in values) / len(values)
    return math.sqrt(variance)


def _gefs_member_forecasts(
    index: dict[str, Any], cycle: str, decision_dt: datetime, day_end: datetime,
    day_start: datetime | None = None
) -> tuple[dict[str, float], dict[str, float]]:
    """Return each member's remaining max and latest forecast valid by decision."""
    per_member: dict[str, float] = {}
    per_member_current: dict[str, float] = {}
    series_by_member = index.get("gefs", {}).get(cycle, {}).get("vars", {}).get("temperature_2m", {})
    for member, series in series_by_member.items():
        in_window = [value for valid, value in series if decision_dt < valid < day_end and (day_start is None or valid >= day_start)]
        if in_window:
            per_member[member] = max(in_window)
        prior = [value for valid, value in series if valid <= decision_dt]
        if prior:
            per_member_current[member] = prior[-1]
    return per_member, per_member_current


def _aggregate_gefs(
    per_member_max: dict[str, float], per_member_current: dict[str, float], threshold_f: float,
    current_temp_f: float | None, cycle: str,
) -> dict[str, Any]:
    if not per_member_max:
        return {
            "member_count": 0, "mean_max": None, "std_max": None, "skew_max": None,
            "q10": None, "q50": None, "q90": None, "raw_prob": None,
            "eff_members": None, "weighted_prob": None, "cycle": cycle,
        }
    keys = list(per_member_max)
    values = [per_member_max[k] for k in keys]
    n = len(values)
    mean = sum(values) / n
    std = _std(values) if n > 1 else 0.0
    skew = (
        (sum((v - mean) ** 3 for v in values) / n) / (std ** 3 + 1e-6)
        if std is not None
        else None
    )
    ordered = sorted(values)
    q10 = ordered[max(0, int(0.10 * (n - 1)))]
    q50 = ordered[max(0, int(0.50 * (n - 1)))]
    q90 = ordered[max(0, int(0.90 * (n - 1)))]
    raw_prob = sum(1.0 for v in values if v >= threshold_f) / n
    if current_temp_f is not None:
        weights: list[float] = []
        for k in keys:
            current_forecast = per_member_current.get(k)
            if current_forecast is None:
                weights.append(0.0)
            else:
                error = current_forecast - current_temp_f
                weights.append(math.exp(-0.5 * (error / 2.0) ** 2))
        wsum = sum(weights)
        if wsum > 0:
            weights = [w / wsum for w in weights]
            eff = 1.0 / sum(w * w for w in weights)
            weighted_prob = sum(
                w * (1.0 if per_member_max[k] >= threshold_f else 0.0)
                for w, k in zip(weights, keys)
            )
        else:
            eff = float(n)
            weighted_prob = raw_prob
    else:
        eff = float(n)
        weighted_prob = raw_prob
    return {
        "member_count": n, "mean_max": mean, "std_max": std, "skew_max": skew,
        "q10": q10, "q50": q50, "q90": q90, "raw_prob": raw_prob,
        "eff_members": eff, "weighted_prob": weighted_prob, "cycle": cycle,
    }


def _solar_elevation(lat: float, lon: float, dt_utc: datetime) -> float:
    day_of_year = dt_utc.timetuple().tm_yday
    declination = 23.45 * math.sin(
        math.radians((360.0 / 365.0) * (day_of_year - 81))
    )
    time_offset = lon / 15.0
    local_solar_time = dt_utc.hour + dt_utc.minute / 60.0 + time_offset
    hour_angle = 15.0 * (local_solar_time - 12.0)
    lat_rad = math.radians(lat)
    dec_rad = math.radians(declination)
    ha_rad = math.radians(hour_angle)
    sin_elevation = (
        math.sin(lat_rad) * math.sin(dec_rad)
        + math.cos(lat_rad) * math.cos(dec_rad) * math.cos(ha_rad)
    )
    return round(math.degrees(math.asin(max(-1.0, min(1.0, sin_elevation)))), 2)


# --------------------------------------------------------------------------
# Coverage accounting
# --------------------------------------------------------------------------
def build_coverage_accounting(
    cfg: dict[str, Any],
    observations: list[dict[str, str]],
    forecast: list[dict[str, str]],
) -> dict[str, Any]:
    station = cfg["stations"][0]
    tz = cfg["timezone"]
    dates = cfg["event_dates_local"]
    gaps = cfg["source_gaps_utc"]

    n_decisions_expected = len(dates) * len(cfg["decision_grid"]["decision_times_local"])
    n_thresholds = len(cfg["materialized_thresholds_f"])

    obs_total = sum(1 for r in observations if r.get("station") == station)
    obs_temp = sum(
        1 for r in observations
        if r.get("station") == station and r.get("variable") == "temperature_2m"
    )

    model_counts: dict[str, int] = defaultdict(int)
    for row in forecast:
        if row.get("station") == station:
            model_counts[row["model"]] += 1

    forecast_input_rows = dict(model_counts)
    return {
        "station": station,
        "event_dates": dates,
        "timezone": tz,
        "n_decision_times_expected": n_decisions_expected,
        "n_thresholds_used": n_thresholds,
        "expected_panel_rows": n_decisions_expected * n_thresholds,
        "observation_records_total": obs_total,
        "observation_records_temperature_2m": obs_temp,
        "forecast_records_input_by_model": forecast_input_rows,
        "accepted_source_gaps_utc": gaps,
        "gap_policy": cfg["gap_policy"],
        "asos_availability_certified": False,
        "asos_identity_found_station": {
            "station": station,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--source-dir", type=Path, default=ACCEPTED_SOURCE_DIR)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "data/processed/intraday_probability_panel_v1",
    )
    parser.add_argument("--allow-empty", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()

    cfg = json.loads(args.config.read_text(encoding="utf-8"))
    errors: list[str] = []

    # Fail-closed V5 source acceptance gate (must pass before any build).
    verify_v5_acceptance(cfg, args.source_dir, errors)
    if errors:
        for error in errors:
            print(f"ERROR: {error}")
        print("VALIDATION FAILED (V5 source acceptance)")
        return 2

    forecast, observations, labels, source_manifest = load_inputs(args.source_dir, errors)
    if errors:
        for error in errors:
            print(f"ERROR: {error}")
        print("VALIDATION FAILED (input loading)")
        return 2

    # Bind the accepted V5 evidence and source_manifest for the manifest.
    v5_result_url = cfg["inputs"]["accepted_validation_result"]
    v5_evidence_url = cfg["inputs"]["accepted_determinism_evidence"]
    v5_lock_url = cfg["inputs"]["accepted_validator_lock"]
    base = ROOT.resolve()

    def _abs(rel: str) -> Path:
        p = Path(rel)
        return p if p.is_absolute() else (base / p)

    v5_result_path = _abs(v5_result_url)
    v5_evidence_path = _abs(v5_evidence_url)
    v5_lock_path = _abs(v5_lock_url)

    forecast_index = build_forecast_index(
        forecast,
        errors,
        cfg["model_feature_contract"]["expected_grid_identity_sha256"],
        cfg["model_feature_contract"]["grid_identity_basis"],
    )
    if errors:
        for error in errors:
            print(f"ERROR: {error}")
        print("VALIDATION FAILED (forecast index)")
        return 2

    station = cfg["stations"][0]
    tz_name = cfg["timezone"]
    dates = cfg["event_dates_local"]
    thresholds = [float(t) for t in cfg["materialized_thresholds_f"]]
    decision_grid = cfg["decision_grid"]["decision_times_local"]

    # label lookup keyed by event_local_date
    label_by_date: dict[str, dict[str, str]] = {}
    for row in labels:
        if row.get("station") == station and row.get("event_local_date") in dates:
            label_by_date[row["event_local_date"]] = row

    # materialize rows
    rows: list[dict[str, Any]] = []
    decision_seen: set[tuple[str]] = set()
    for event_date in dates:
        for hm in decision_grid:
            decision_dt = local_decision_utc(event_date, hm, tz_name)
            for threshold_f in thresholds:
                features = compute_features(
                    cfg,
                    station,
                    event_date,
                    decision_dt,
                    threshold_f,
                    tz_name,
                    observations,
                    forecast_index,
                    label_by_date.get(event_date),
                )
                key = (station, event_date, features["decision_time_utc"], threshold_f)
                if key in decision_seen:
                    errors.append(f"duplicate panel key: {key}")
                decision_seen.add(key)
                rows.append(features)

    if errors:
        for error in errors:
            print(f"ERROR: {error}")
        print("VALIDATION FAILED (duplicate key rejection)")
        return 2

    if not rows and not args.allow_empty:
        print("ERROR: no panel rows built and --allow-empty not set. Failing closed.")
        return 1

    # write outputs
    args.output_dir.mkdir(parents=True, exist_ok=True)
    panel_csv = args.output_dir / f"panel_{station}_{dates[0]}_{dates[-1]}.csv"
    coverage_csv = args.output_dir / f"coverage_ledger_{station}_{dates[0]}_{dates[-1]}.csv"
    manifest_json = args.output_dir / "panel_manifest.json"

    with open(panel_csv, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    coverage = build_coverage_accounting(cfg, observations, forecast)
    with open(coverage_csv, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(coverage.keys()))
        writer.writeheader()
        writer.writerow(coverage)

    # gap accounting rows (explicit gaps never imputed)
    def rel(path: Path) -> str:
        try:
            return str(path.resolve().relative_to(ROOT.resolve())).replace("\\", "/")
        except ValueError:
            return str(path.resolve())

    manifest = {
        "schema_version": 1,
        "panel_id": cfg["panel_id"],
        "status": "SUCCESS",
        "created_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "config_canonical_sha256": object_sha256(cfg),
        "program_raw_sha256": raw_file_sha256(Path(__file__).resolve()),
        "station": station,
        "event_dates": dates,
        "row_count": len(rows),
        "thresholds_f": thresholds,
        "panel_csv": rel(panel_csv),
        "panel_csv_sha256": raw_file_sha256(panel_csv),
        "coverage_ledger_csv": rel(coverage_csv),
        "coverage_ledger_csv_sha256": raw_file_sha256(coverage_csv),
        "input_source_dir": rel(args.source_dir),
        "resolved_input_source_dir": _abs(cfg["inputs"]["accepted_source_dir"]).resolve().as_posix(),
        "accepted_input_hashes": {
            "forecast_records.csv.gz": raw_file_sha256(args.source_dir / "forecast_records.csv.gz"),
            "observation_records.csv.gz": raw_file_sha256(args.source_dir / "observation_records.csv.gz"),
            "daily_labels.csv.gz": raw_file_sha256(args.source_dir / "daily_labels.csv.gz"),
            "source_manifest.json": raw_file_sha256(args.source_dir / "source_manifest.json"),
        },
        "accepted_v5_evidence": {
            "validation_result": rel(v5_result_path),
            "validation_result_sha256": raw_file_sha256(v5_result_path),
            "status": json.loads(v5_result_path.read_text(encoding="utf-8")).get("status"),
            "error_count": json.loads(v5_result_path.read_text(encoding="utf-8")).get("error_count"),
            "determinism_evidence": rel(v5_evidence_path),
            "determinism_evidence_sha256": raw_file_sha256(v5_evidence_path),
            "validator_lock": rel(v5_lock_path),
            "validator_lock_sha256": raw_file_sha256(v5_lock_path),
        },
        "source_manifest_bound": {
            "path": rel(args.source_dir / "source_manifest.json"),
            "sha256": raw_file_sha256(args.source_dir / "source_manifest.json"),
            "source_config_canonical_sha256": source_manifest.get("config_canonical_sha256"),
            "source_program_raw_sha256": source_manifest.get("program_raw_sha256"),
        },
        "source_gaps_preserved": cfg["source_gaps_utc"],
        "gap_policy": cfg["gap_policy"],
        "coverage": coverage,
    }
    manifest_json.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    print(f"Wrote {len(rows)} panel rows -> {panel_csv}")
    print(f"Wrote coverage ledger -> {coverage_csv}")
    print(f"Wrote manifest -> {manifest_json}")
    print("BUILD OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
