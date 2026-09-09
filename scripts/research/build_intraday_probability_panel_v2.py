"""Build the hash-bound, causal KLAX Panel V2 pilot.

This builder consumes the already-normalized V6 forecast, NCEI observation,
and ACIS outcome layers.  It never recollects upstream data.  Every input and
its producer manifest must match the exact size and SHA-256 pinned in the
configuration before any panel output is written.
"""

from __future__ import annotations

import argparse
import bisect
import csv
import gzip
import hashlib
import io
import json
import math
import os
import statistics
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.research.build_intraday_probability_panel_causal_v1 import (  # noqa: E402
    _aggregate_gefs,
    _gefs_member_forecasts,
    _slope,
    _solar_elevation,
    _std,
    event_day_bounds as event_day_bounds,  # retained historical public alias
    parse_utc,
    remaining_max_and_current,
    utc_text,
)


from scripts.research.settlement_window import settlement_day_bounds, settlement_event_date  # noqa: E402


DEFAULT_CONFIG = ROOT / "configs/intraday_probability_panel_v2_pilot.json"

PANEL_FIELDS = (
    "station",
    "event_local_date",
    "decision_time_utc",
    "threshold_f",
    "current_temp_f",
    "max_temp_so_far_f",
    "observation_qc_excluded_count",
    "mins_since_max_temp",
    "current_minus_max_f",
    "near_max_count_1f",
    "near_max_duration_mins",
    "dist_threshold_max",
    "dist_threshold_current",
    "temp_slope_10m",
    "temp_slope_30m",
    "temp_slope_60m",
    "temp_acceleration_30m",
    "hrrr_remaining_max_f",
    "hrrr_obs_error_f",
    "hrrr_supp_dewpoint_f",
    "hrrr_supp_u_wind_ms",
    "hrrr_supp_v_wind_ms",
    "hrrr_supp_cloud_pct",
    "gfs_remaining_max_f",
    "gfs_obs_error_f",
    "gefs_member_count",
    "gefs_mean_max_f",
    "gefs_std_max_f",
    "gefs_skew_max_f",
    "gefs_q10_max_f",
    "gefs_q50_max_f",
    "gefs_q90_max_f",
    "gefs_raw_prob_ge_threshold",
    "gefs_eff_member_count",
    "gefs_weighted_prob_ge_threshold",
    "model_disagreement_std_f",
    "consensus_remaining_max_f",
    "solar_elevation_deg",
    "is_missing_asos",
    "asos_age_mins",
    "is_missing_hrrr",
    "is_missing_hrrr_supp",
    "is_missing_gfs",
    "is_missing_gefs",
    "deterministic_max_exceeded",
    "y_ge_threshold",
    "label_max_temp_f",
    "label_available_at_utc",
    "label_available_by_decision",
    "label_authoritative_for_kalshi",
    "label_proxy_reason",
    "label_settlement_source",
    "current_observation_time_utc",
    "current_observation_assumed_available_at_utc",
    "current_observation_source_product",
    "current_observation_source_artifact_sha256",
    "observation_causal_availability_certified",
    "hrrr_selected_cycle_utc",
    "hrrr_selected_grid_identity_sha256",
    "hrrr_supp_selected_cycle_utc",
    "hrrr_supp_selected_grid_identity_sha256",
    "gfs_selected_cycle_utc",
    "gfs_selected_grid_identity_sha256",
    "gefs_selected_cycle_utc",
    "gefs_selected_grid_identity_sha256",
)

MODEL_VARIABLES = {
    "gefs": {"temperature_2m"},
    "gfs": {"temperature_2m"},
    "hrrr": {"temperature_2m"},
    "hrrr_supp": {
        "dewpoint_2m",
        "total_cloud_cover",
        "u_wind_10m",
        "v_wind_10m",
    },
}


class PanelBuildError(RuntimeError):
    """Raised when a source identity or causal panel invariant fails."""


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


def resolve_path(value: str) -> Path:
    path = Path(value)
    return path.resolve() if path.is_absolute() else (ROOT / path).resolve()


def relative_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return resolved.as_posix()


def inclusive_dates(start: date, end: date) -> list[str]:
    if end < start:
        raise PanelBuildError("event_date_end precedes event_date_start")
    return [
        (start + timedelta(days=offset)).isoformat()
        for offset in range((end - start).days + 1)
    ]


def verify_input_bindings(config: dict[str, Any]) -> dict[str, dict[str, Any]]:
    verified: dict[str, dict[str, Any]] = {}
    station = str(config["station"])
    for name in ("forecast", "observations", "labels"):
        contract = config["inputs"][name]
        data_path = resolve_path(str(contract["path"]))
        manifest_path = resolve_path(str(contract["manifest_path"]))
        if not data_path.is_file() or not manifest_path.is_file():
            raise PanelBuildError(f"{name} input or manifest is missing")
        if data_path.stat().st_size != int(contract["bytes"]):
            raise PanelBuildError(f"{name} input size mismatch")
        data_sha = file_sha256(data_path)
        if data_sha != str(contract["sha256"]):
            raise PanelBuildError(f"{name} input SHA-256 mismatch")
        manifest_sha = file_sha256(manifest_path)
        if manifest_sha != str(contract["manifest_sha256"]):
            raise PanelBuildError(f"{name} manifest SHA-256 mismatch")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("verdict") != "PASS":
            raise PanelBuildError(f"{name} producer manifest is not PASS")
        if manifest.get("station") != station:
            raise PanelBuildError(f"{name} producer station mismatch")
        output = manifest.get("output", {})
        if output.get("sha256") != data_sha:
            raise PanelBuildError(f"{name} producer output SHA-256 mismatch")
        if int(output.get("bytes", -1)) != data_path.stat().st_size:
            raise PanelBuildError(f"{name} producer output size mismatch")
        producer_path = Path(str(output.get("relative_path", "")))
        if not producer_path.is_absolute():
            producer_path = Path(config.get("source_artifact_root", ROOT)) / producer_path
        if producer_path.resolve() != data_path:
            raise PanelBuildError(f"{name} producer output path mismatch")
        verified[name] = {
            "path": data_path,
            "bytes": data_path.stat().st_size,
            "sha256": data_sha,
            "manifest_path": manifest_path,
            "manifest_sha256": manifest_sha,
        }
    return verified


def load_forecast_index(
    path: Path, config: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, list[datetime]], dict[str, list[str]], Counter[str]]:
    station = str(config["station"])
    grid_contract = config["grid_identity"]
    index: dict[str, dict[str, Any]] = defaultdict(dict)
    row_counts: Counter[str] = Counter()
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        for line_number, row in enumerate(csv.DictReader(handle), start=2):
            model = row.get("model", "")
            if model not in MODEL_VARIABLES:
                raise PanelBuildError(f"unexpected model at forecast line {line_number}")
            if row.get("station") != station:
                raise PanelBuildError(f"station substitution at forecast line {line_number}")
            variable = row.get("variable", "")
            if variable not in MODEL_VARIABLES[model]:
                raise PanelBuildError(
                    f"unexpected {model} variable at forecast line {line_number}"
                )
            identity = grid_contract[model]
            if row.get("source_grid_identity_sha256") != identity["sha256"]:
                raise PanelBuildError(f"grid hash mismatch at forecast line {line_number}")
            if row.get("grid_identity_basis") != identity["basis"]:
                raise PanelBuildError(f"grid basis mismatch at forecast line {line_number}")
            cycle_text = row["cycle_utc"]
            cycle_dt = parse_utc(cycle_text)
            valid_dt = parse_utc(row["valid_time_utc"])
            try:
                forecast_hour = int(row["forecast_hour"])
                value = float(row["value"])
            except ValueError as exc:
                raise PanelBuildError(
                    f"invalid forecast number at line {line_number}"
                ) from exc
            if valid_dt != cycle_dt + timedelta(hours=forecast_hour):
                raise PanelBuildError(f"forecast valid-time mismatch at line {line_number}")
            if not math.isfinite(value):
                raise PanelBuildError(f"nonfinite forecast at line {line_number}")
            available_dt = parse_utc(row["assumed_available_at_utc"])
            entry = index[model].setdefault(
                cycle_text,
                {
                    "cycle_dt": cycle_dt,
                    "available_at_utc": available_dt,
                    "grid_identity": identity["sha256"],
                    "grid_basis": identity["basis"],
                    "vars": {},
                },
            )
            if (
                entry["cycle_dt"] != cycle_dt
                or entry["available_at_utc"] != available_dt
                or entry["grid_identity"] != row["source_grid_identity_sha256"]
            ):
                raise PanelBuildError(f"inconsistent cycle identity for {model} {cycle_text}")
            member = row.get("member", "") or ""
            entry["vars"].setdefault(variable, {}).setdefault(member, []).append(
                (valid_dt, value)
            )
            row_counts[model] += 1

    cycle_times: dict[str, list[datetime]] = {}
    cycle_names: dict[str, list[str]] = {}
    for model, cycles in index.items():
        ordered = sorted((entry["cycle_dt"], name) for name, entry in cycles.items())
        cycle_times[model] = [item[0] for item in ordered]
        cycle_names[model] = [item[1] for item in ordered]
        for entry in cycles.values():
            for members in entry["vars"].values():
                for series in members.values():
                    series.sort(key=lambda pair: pair[0])
    if set(index) != set(MODEL_VARIABLES):
        raise PanelBuildError(f"forecast models are incomplete: {sorted(index)}")
    return dict(index), cycle_times, cycle_names, row_counts


def select_latest_cycle(
    index: dict[str, Any],
    cycle_times: dict[str, list[datetime]],
    cycle_names: dict[str, list[str]],
    model: str,
    decision_dt: datetime,
    max_stale_hours: float,
) -> str | None:
    times = cycle_times.get(model, [])
    names = cycle_names.get(model, [])
    lower = decision_dt - timedelta(hours=max_stale_hours)
    left = bisect.bisect_left(times, lower)
    right = bisect.bisect_right(times, decision_dt)
    for position in range(right - 1, left - 1, -1):
        name = names[position]
        if index[model][name]["available_at_utc"] <= decision_dt:
            return name
    return None


def load_observations(
    path: Path, config: dict[str, Any], expected_dates: set[str]
) -> tuple[dict[str, list[dict[str, Any]]], int]:
    station = str(config["station"])
    by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
    seen: set[str] = set()
    total = 0
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        for line_number, row in enumerate(csv.DictReader(handle), start=2):
            if row.get("station") != station:
                raise PanelBuildError(
                    f"station substitution at observation line {line_number}"
                )
            if row.get("variable") != "temperature_2m" or row.get("unit") != "degF":
                raise PanelBuildError(
                    f"unexpected observation variable/unit at line {line_number}"
                )
            observed = parse_utc(row["observation_time_utc"])
            available = parse_utc(row["assumed_available_at_utc"])
            if available < observed:
                raise PanelBuildError(
                    f"observation available before observation time at line {line_number}"
                )
            if row["observation_time_utc"] in seen:
                raise PanelBuildError(f"duplicate observation timestamp at line {line_number}")
            seen.add(row["observation_time_utc"])
            try:
                value = float(row["value"])
            except ValueError as exc:
                raise PanelBuildError(
                    f"invalid observation value at line {line_number}"
                ) from exc
            if not math.isfinite(value):
                raise PanelBuildError(f"nonfinite observation at line {line_number}")
            event_date = settlement_event_date(observed, config)
            if config.get("settlement_window") and row.get("local_standard_time"):
                if row["local_standard_time"][:10] != event_date:
                    raise PanelBuildError("captured source LST date mismatch")
            if event_date in expected_dates:
                enriched: dict[str, Any] = dict(row)
                enriched["_observed"] = observed
                enriched["_available"] = available
                enriched["_value"] = value
                by_date[event_date].append(enriched)
            total += 1
    for rows in by_date.values():
        rows.sort(key=lambda row: row["_observed"])
    return dict(by_date), total


def load_labels(
    path: Path, config: dict[str, Any], expected_dates: list[str]
) -> tuple[dict[str, dict[str, str]], int]:
    station = str(config["station"])
    labels: dict[str, dict[str, str]] = {}
    total = 0
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        for line_number, row in enumerate(csv.DictReader(handle), start=2):
            if row.get("station") != station:
                raise PanelBuildError(f"station substitution at label line {line_number}")
            event_date = row.get("event_local_date", "")
            if event_date in labels:
                raise PanelBuildError(f"duplicate label date: {event_date}")
            try:
                value = float(row["settlement_max_temp_f"])
                parse_utc(row["label_available_at_utc"])
            except ValueError as exc:
                raise PanelBuildError(f"invalid label at line {line_number}") from exc
            if not math.isfinite(value):
                raise PanelBuildError(f"nonfinite label at line {line_number}")
            labels[event_date] = row
            total += 1
    missing = sorted(set(expected_dates) - set(labels))
    if missing:
        raise PanelBuildError(f"missing pilot labels: {missing}")
    return labels, total


def _forecast_result(
    index: dict[str, Any],
    cycle: str | None,
    model: str,
    variable: str,
    decision_dt: datetime,
    day_start: datetime,
    day_end: datetime,
) -> dict[str, Any] | None:
    if cycle is None:
        return None
    grid_identity = index[model][cycle]["grid_identity"]
    _, remaining_max, current, _ = remaining_max_and_current(
        index,
        model,
        cycle,
        variable,
        decision_dt,
        day_start,
        day_end,
        grid_identity,
        [],
    )
    return {
        "cycle": cycle,
        "grid_identity": grid_identity,
        "remaining_max": remaining_max,
        "current": current,
    }


def apply_observation_quality_policy(
    rows: list[dict[str, Any]], policy: dict[str, Any] | None
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Apply a decision-time-causal isolated-spike confirmation rule."""
    if not policy:
        return rows, []
    if policy.get("policy_id") != "causal_isolated_spike_confirmation_v1":
        raise PanelBuildError("unknown observation quality policy")
    lookback = timedelta(minutes=float(policy["lookback_minutes"]))
    confirmation_window = timedelta(
        minutes=float(policy["confirmation_window_minutes"])
    )
    minimum_prior = int(policy["minimum_prior_observations"])
    deviation_limit = float(policy["deviation_from_prior_median_f"])
    confirmation_tolerance = float(policy["confirmation_tolerance_f"])
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    for position, candidate in enumerate(rows):
        prior: list[float] = []
        lower = candidate["_observed"] - lookback
        for prior_position in range(position - 1, -1, -1):
            row = rows[prior_position]
            if row["_observed"] < lower:
                break
            prior.append(row["_value"])
        if len(prior) < minimum_prior:
            accepted.append(candidate)
            continue
        deviation = abs(candidate["_value"] - statistics.median(prior))
        if deviation <= deviation_limit:
            accepted.append(candidate)
            continue
        upper = candidate["_observed"] + confirmation_window
        confirmed = False
        for later_position in range(position + 1, len(rows)):
            row = rows[later_position]
            if row["_observed"] > upper:
                break
            if abs(row["_value"] - candidate["_value"]) <= confirmation_tolerance:
                confirmed = True
                break
        if confirmed:
            accepted.append(candidate)
        else:
            rejected.append(candidate)
    return accepted, rejected


def compute_panel_row(
    config: dict[str, Any],
    event_date: str,
    decision_dt: datetime,
    threshold_f: float,
    observations: list[dict[str, Any]],
    label: dict[str, str],
    forecast_index: dict[str, Any],
    cycle_times: dict[str, list[datetime]],
    cycle_names: dict[str, list[str]],
    observation_state: tuple[list[dict[str, Any]], list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    max_stale = config["max_staleness_hours"]
    day_start, day_end = settlement_day_bounds(event_date, config)
    available_rows = [
        row
        for row in observations
        if day_start <= row["_observed"] < day_end and row["_observed"] <= decision_dt
        and row["_available"] <= decision_dt
    ]
    quality_rows, quality_rejected = observation_state or (
        apply_observation_quality_policy(
            available_rows, config.get("observation_quality_policy")
        )
    )
    observation_pairs = [(row["_observed"], row["_value"]) for row in quality_rows]
    if observation_pairs:
        max_temp = max(value for _, value in observation_pairs)
        max_time = max(time for time, value in observation_pairs if value == max_temp)
        minutes_since_max = (decision_dt - max_time).total_seconds() / 60.0
        near_max_count = sum(
            1 for _, value in observation_pairs if abs(value - max_temp) <= 1.0
        )
    else:
        max_temp = None
        minutes_since_max = None
        near_max_count = 0

    fresh = [
        row
        for row in quality_rows
        if (decision_dt - row["_observed"]).total_seconds() / 3600.0
        <= float(max_stale["asos"])
    ]
    current_row = fresh[-1] if fresh else None
    current_temp = current_row["_value"] if current_row else None
    current_minus_max = (
        current_temp - max_temp
        if current_temp is not None and max_temp is not None
        else None
    )
    slope_10m = _slope(observation_pairs, decision_dt, 600) if fresh else None
    slope_30m = _slope(observation_pairs, decision_dt, 1800) if fresh else None
    slope_60m = _slope(observation_pairs, decision_dt, 3600) if fresh else None
    acceleration_30m = (
        slope_10m - slope_30m
        if slope_10m is not None and slope_30m is not None
        else None
    )

    selected = {
        model: select_latest_cycle(
            forecast_index,
            cycle_times,
            cycle_names,
            model,
            decision_dt,
            float(max_stale[model]),
        )
        for model in MODEL_VARIABLES
    }
    hrrr = _forecast_result(
        forecast_index,
        selected["hrrr"],
        "hrrr",
        "temperature_2m",
        decision_dt,
        day_start,
        day_end,
    )
    gfs = _forecast_result(
        forecast_index,
        selected["gfs"],
        "gfs",
        "temperature_2m",
        decision_dt,
        day_start,
        day_end,
    )
    supp_values: dict[str, float | None] = {}
    if selected["hrrr_supp"]:
        for variable in MODEL_VARIABLES["hrrr_supp"]:
            result = _forecast_result(
                forecast_index,
                selected["hrrr_supp"],
                "hrrr_supp",
                variable,
                decision_dt,
                day_start,
                day_end,
            )
            supp_values[variable] = result["current"] if result else None

    gefs = None
    if selected["gefs"]:
        per_member_max, per_member_current = _gefs_member_forecasts(
            forecast_index, selected["gefs"], decision_dt, day_end, day_start
        )
        gefs = _aggregate_gefs(
            per_member_max,
            per_member_current,
            threshold_f,
            current_temp,
            selected["gefs"],
        )

    remaining_values = [
        value
        for value in (
            hrrr["remaining_max"] if hrrr else None,
            gfs["remaining_max"] if gfs else None,
            gefs["mean_max"] if gefs else None,
        )
        if value is not None
    ]
    label_max = float(label["settlement_max_temp_f"])
    label_available = parse_utc(label["label_available_at_utc"])
    label_available_by_decision = int(label_available <= decision_dt)
    if label_available_by_decision:
        raise PanelBuildError(
            f"outcome was unexpectedly available at decision {utc_text(decision_dt)}"
        )

    def selected_grid(model: str) -> str:
        cycle = selected[model]
        return forecast_index[model][cycle]["grid_identity"] if cycle else ""

    return {
        "station": config["station"],
        "event_local_date": event_date,
        "decision_time_utc": utc_text(decision_dt),
        "threshold_f": threshold_f,
        "current_temp_f": current_temp,
        "max_temp_so_far_f": max_temp,
        "observation_qc_excluded_count": len(quality_rejected),
        "mins_since_max_temp": minutes_since_max,
        "current_minus_max_f": current_minus_max,
        "near_max_count_1f": near_max_count,
        "near_max_duration_mins": float(near_max_count),
        "dist_threshold_max": threshold_f - max_temp if max_temp is not None else None,
        "dist_threshold_current": (
            threshold_f - current_temp if current_temp is not None else None
        ),
        "temp_slope_10m": slope_10m,
        "temp_slope_30m": slope_30m,
        "temp_slope_60m": slope_60m,
        "temp_acceleration_30m": acceleration_30m,
        "hrrr_remaining_max_f": hrrr["remaining_max"] if hrrr else None,
        "hrrr_obs_error_f": (
            current_temp - hrrr["current"]
            if hrrr and current_temp is not None and hrrr["current"] is not None
            else None
        ),
        "hrrr_supp_dewpoint_f": supp_values.get("dewpoint_2m"),
        "hrrr_supp_u_wind_ms": supp_values.get("u_wind_10m"),
        "hrrr_supp_v_wind_ms": supp_values.get("v_wind_10m"),
        "hrrr_supp_cloud_pct": supp_values.get("total_cloud_cover"),
        "gfs_remaining_max_f": gfs["remaining_max"] if gfs else None,
        "gfs_obs_error_f": (
            current_temp - gfs["current"]
            if gfs and current_temp is not None and gfs["current"] is not None
            else None
        ),
        "gefs_member_count": gefs["member_count"] if gefs else 0,
        "gefs_mean_max_f": gefs["mean_max"] if gefs else None,
        "gefs_std_max_f": gefs["std_max"] if gefs else None,
        "gefs_skew_max_f": gefs["skew_max"] if gefs else None,
        "gefs_q10_max_f": gefs["q10"] if gefs else None,
        "gefs_q50_max_f": gefs["q50"] if gefs else None,
        "gefs_q90_max_f": gefs["q90"] if gefs else None,
        "gefs_raw_prob_ge_threshold": gefs["raw_prob"] if gefs else None,
        "gefs_eff_member_count": gefs["eff_members"] if gefs else None,
        "gefs_weighted_prob_ge_threshold": (
            gefs["weighted_prob"] if gefs else None
        ),
        "model_disagreement_std_f": (
            _std(remaining_values) if len(remaining_values) > 1 else None
        ),
        "consensus_remaining_max_f": (
            sum(remaining_values) / len(remaining_values) if remaining_values else None
        ),
        "solar_elevation_deg": _solar_elevation(
            float(config["station_latitude"]),
            float(config["station_longitude"]),
            decision_dt,
        ),
        "is_missing_asos": int(current_row is None),
        "asos_age_mins": (
            (decision_dt - current_row["_observed"]).total_seconds() / 60.0
            if current_row
            else None
        ),
        "is_missing_hrrr": int(hrrr is None),
        "is_missing_hrrr_supp": int(not selected["hrrr_supp"]),
        "is_missing_gfs": int(gfs is None),
        "is_missing_gefs": int(gefs is None),
        "deterministic_max_exceeded": int(
            max_temp is not None and max_temp >= threshold_f
        ),
        "y_ge_threshold": int(label_max >= threshold_f),
        "label_max_temp_f": label_max,
        "label_available_at_utc": label["label_available_at_utc"],
        "label_available_by_decision": label_available_by_decision,
        "label_authoritative_for_kalshi": label["authoritative_for_kalshi"],
        "label_proxy_reason": label["proxy_reason"],
        "label_settlement_source": label["settlement_source"],
        "current_observation_time_utc": (
            current_row["observation_time_utc"] if current_row else ""
        ),
        "current_observation_assumed_available_at_utc": (
            current_row["assumed_available_at_utc"] if current_row else ""
        ),
        "current_observation_source_product": (
            current_row["source_product"] if current_row else ""
        ),
        "current_observation_source_artifact_sha256": (
            current_row["source_artifact_sha256"] if current_row else ""
        ),
        "observation_causal_availability_certified": (
            current_row["causal_availability_certified"] if current_row else ""
        ),
        "hrrr_selected_cycle_utc": selected["hrrr"] or "",
        "hrrr_selected_grid_identity_sha256": selected_grid("hrrr"),
        "hrrr_supp_selected_cycle_utc": selected["hrrr_supp"] or "",
        "hrrr_supp_selected_grid_identity_sha256": selected_grid("hrrr_supp"),
        "gfs_selected_cycle_utc": selected["gfs"] or "",
        "gfs_selected_grid_identity_sha256": selected_grid("gfs"),
        "gefs_selected_cycle_utc": selected["gefs"] or "",
        "gefs_selected_grid_identity_sha256": selected_grid("gefs"),
    }


def build_panel(
    config: dict[str, Any], output_path: Path, manifest_path: Path
) -> dict[str, Any]:
    verified = verify_input_bindings(config)
    start = date.fromisoformat(str(config["event_date_start"]))
    end = date.fromisoformat(str(config["event_date_end"]))
    dates = inclusive_dates(start, end)
    if len(dates) != int(config["expected_date_count"]):
        raise PanelBuildError("configured expected_date_count is inconsistent")
    decision_times = list(config["decision_times_local"])
    if len(decision_times) != len(set(decision_times)):
        raise PanelBuildError("decision_times_local contains duplicates")
    thresholds = [float(value) for value in config["materialized_thresholds_f"]]
    if not thresholds or len(thresholds) != len(set(thresholds)):
        raise PanelBuildError("materialized thresholds are empty or duplicated")

    forecast_index, cycle_times, cycle_names, forecast_counts = load_forecast_index(
        verified["forecast"]["path"], config
    )
    observations, observation_count = load_observations(
        verified["observations"]["path"], config, set(dates)
    )
    labels, label_count = load_labels(verified["labels"]["path"], config, dates)

    station_tz = ZoneInfo(str(config["timezone"]))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_path.with_name(output_path.name + ".tmp")
    missing_decisions: Counter[str] = Counter()
    decisions_with_observation_qc_exclusions = 0
    row_count = 0
    panel_keys: set[tuple[str, str, str, float]] = set()
    with temporary.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(
                    text, fieldnames=PANEL_FIELDS, lineterminator="\n"
                )
                writer.writeheader()
                for event_date in dates:
                    for local_hm in decision_times:
                        local_time = datetime.strptime(local_hm, "%H:%M").time()
                        decision_dt = datetime.combine(
                            date.fromisoformat(event_date), local_time, tzinfo=station_tz
                        ).astimezone(timezone.utc)
                        day_start, day_end = settlement_day_bounds(event_date, config)
                        available_observations = [
                            row
                            for row in observations.get(event_date, [])
                            if day_start <= row["_observed"] < day_end and row["_observed"] <= decision_dt
                            and row["_available"] <= decision_dt
                        ]
                        observation_state = apply_observation_quality_policy(
                            available_observations,
                            config.get("observation_quality_policy"),
                        )
                        first_row: dict[str, Any] | None = None
                        for threshold in thresholds:
                            row = compute_panel_row(
                                config,
                                event_date,
                                decision_dt,
                                threshold,
                                observations.get(event_date, []),
                                labels[event_date],
                                forecast_index,
                                cycle_times,
                                cycle_names,
                                observation_state,
                            )
                            key = (
                                str(row["station"]),
                                event_date,
                                str(row["decision_time_utc"]),
                                threshold,
                            )
                            if key in panel_keys:
                                raise PanelBuildError(f"duplicate panel key: {key}")
                            panel_keys.add(key)
                            writer.writerow(row)
                            first_row = first_row or row
                            row_count += 1
                        if first_row:
                            if int(first_row["observation_qc_excluded_count"]):
                                decisions_with_observation_qc_exclusions += 1
                            for source in ("asos", "hrrr", "hrrr_supp", "gfs", "gefs"):
                                if int(first_row[f"is_missing_{source}"]):
                                    missing_decisions[source] += 1
    os.replace(temporary, output_path)

    expected_rows = len(dates) * len(decision_times) * len(thresholds)
    if row_count != expected_rows:
        raise PanelBuildError(
            f"panel row count mismatch: expected {expected_rows}, got {row_count}"
        )
    output_sha = file_sha256(output_path)
    manifest = {
        "schema_version": 1,
        "panel_id": str(config["panel_id"]),
        "verdict": "PASS",
        "claim_scope": str(config["claim_scope"]),
        "station": str(config["station"]),
        "timezone": str(config["timezone"]),
        "event_date_start": dates[0],
        "event_date_end": dates[-1],
        "date_count": len(dates),
        "decision_times_per_date": len(decision_times),
        "thresholds_f": thresholds,
        "row_count": row_count,
        "config_canonical_sha256": hashlib.sha256(
            canonical_json_bytes(config)
        ).hexdigest(),
        "program_sha256": file_sha256(Path(__file__).resolve()),
        "settlement_window": config.get("settlement_window"),
        "inputs": {
            name: {
                "path": relative_path(item["path"]),
                "bytes": item["bytes"],
                "sha256": item["sha256"],
                "manifest_path": relative_path(item["manifest_path"]),
                "manifest_sha256": item["manifest_sha256"],
            }
            for name, item in verified.items()
        },
        "input_rows": {
            "forecast_by_model": dict(sorted(forecast_counts.items())),
            "observations_total": observation_count,
            "labels_total": label_count,
        },
        "missing_decisions_by_source": dict(sorted(missing_decisions.items())),
        "observation_quality_policy": config.get("observation_quality_policy"),
        "decisions_with_observation_qc_exclusions": (
            decisions_with_observation_qc_exclusions
        ),
        "causality": {
            "forecast_selection": "assumed_available_at_utc <= decision_time_utc and cycle within model staleness cap",
            "observation_selection": "observation_time_utc <= decision_time_utc and assumed_available_at_utc <= decision_time_utc",
            "observation_quality": "candidate confirmation uses only observations assumed available by the same decision time",
            "label_available_by_decision_count": 0,
            "outcomes_excluded_from_weather_feature_allowlist": True,
        },
        "output": {
            "path": relative_path(output_path),
            "bytes": output_path.stat().st_size,
            "sha256": output_sha,
            "deterministic_gzip_mtime": 0,
        },
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_manifest = manifest_path.with_name(manifest_path.name + ".tmp")
    temporary_manifest.write_bytes(canonical_json_bytes(manifest))
    os.replace(temporary_manifest, manifest_path)
    return manifest


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--manifest", type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        config = json.loads(args.config.read_text(encoding="utf-8"))
        output = args.output or resolve_path(str(config["output"]["panel_path"]))
        manifest_path = args.manifest or resolve_path(
            str(config["output"]["manifest_path"])
        )
        manifest = build_panel(config, output, manifest_path)
    except (OSError, KeyError, ValueError, json.JSONDecodeError, PanelBuildError) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(
        f"PASS: wrote {manifest['row_count']} rows to "
        f"{manifest['output']['path']} ({manifest['output']['sha256']})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
