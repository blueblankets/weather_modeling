"""Materialize frozen causal intraday temperature-trajectory features.

The research grid is 57 fifteen-minute civil-local decisions, but the core
``materialize_decision_state`` function accepts any timezone-aware decision
timestamp.  Observations retain the corrected panel's fixed-LST event
membership and decision-time causal availability/QC contract.
"""

from __future__ import annotations

import argparse
import bisect
import csv
import gzip
import hashlib
import importlib.util
import io
import json
import math
import os
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs/intraday_temperature_trajectory_state_v1.json"
FROZEN_LOCK = ROOT / "reports/research/intraday_temperature_trajectory_state_v1/FROZEN_LOCK.json"
PANEL_PROGRAM = ROOT / "scripts/research/build_intraday_probability_panel_v2.py"
SPEC = importlib.util.spec_from_file_location("trajectory_parent_panel", PANEL_PROGRAM)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("cannot import corrected panel builder")
PANEL = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PANEL)


class TrajectoryStateError(RuntimeError):
    """Raised when a source identity, causal invariant, or feature rule fails."""


FEATURE_FIELDS = [
    "rolling5_temp_f",
    "rolling5_minus_mean15_f",
    "mean15_minus_mean60_f",
    "robust_trend_30m_f_per_hr",
    "trend_acceleration_f_per_hr",
    "rolling5_range_60m_f",
    "rolling5_robust_volatility_60m_f",
    "drawdown_from_recent_peak_f",
    "minutes_since_recent_peak",
    "recent_peak_persistence_minutes",
    "trajectory_reversal_count_60m",
    "current_forecast_residual_f",
    "forecast_residual_trend_30m_f_per_hr",
    "observed_minus_forecast_heating_60m_f",
]

CONTROL_FIELDS = [
    "newest_observation_age_minutes",
    "rolling5_observation_count",
    "rolling5_effective_span_minutes",
    "rolling5_endpoint_count_15m",
    "rolling5_endpoint_span_15m",
    "rolling5_endpoint_count_30m",
    "rolling5_endpoint_span_30m",
    "rolling5_endpoint_count_60m",
    "rolling5_endpoint_span_60m",
    "is_missing_trajectory_family",
    "is_missing_forecast_relative_family",
]

OUTPUT_FIELDS = [
    "station",
    "event_local_date",
    "decision_time_utc",
    "latest_observation_time_utc",
    "latest_observation_available_at_utc",
    "latest_observation_source_product",
    "latest_observation_source_artifact_sha256",
    "hrrr_selected_cycle_utc",
    "hrrr_current_reference_cycle_utc",
    "hrrr_trend_reference_cycle_utc",
    "hrrr_heating_reference_cycle_utc",
    *FEATURE_FIELDS,
    *CONTROL_FIELDS,
]


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode(
        "ascii"
    )


def finite(value: float | None) -> bool:
    return value is not None and math.isfinite(float(value))


def utc_text(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


def minute_span(times: list[datetime]) -> float:
    if len(times) < 2:
        return 0.0
    return (times[-1] - times[0]).total_seconds() / 60.0


def window_values(
    rolling: list[tuple[datetime, float, int, float]], endpoint: datetime, minutes: float
) -> list[tuple[datetime, float, int, float]]:
    lower = endpoint - timedelta(minutes=minutes)
    return [row for row in rolling if lower < row[0] <= endpoint]


def robust_slope(rows: list[tuple[datetime, float, int, float]]) -> float | None:
    """Median of every pairwise slope, in degF/hour."""
    if len(rows) < 2:
        return None
    seconds = np.asarray([(row[0] - rows[0][0]).total_seconds() for row in rows])
    values = np.asarray([row[1] for row in rows], dtype=float)
    slopes: list[np.ndarray] = []
    for left in range(len(rows) - 1):
        denominator = seconds[left + 1 :] - seconds[left]
        valid = denominator > 0
        if np.any(valid):
            slopes.append(
                (values[left + 1 :][valid] - values[left])
                / denominator[valid]
                * 3600.0
            )
    if not slopes:
        return None
    return float(np.median(np.concatenate(slopes)))


def rolling5_series(
    accepted: list[dict[str, Any]], rules: dict[str, Any]
) -> list[tuple[datetime, float, int, float]]:
    """Return (endpoint, mean, contributing count, effective span minutes)."""
    result: list[tuple[datetime, float, int, float]] = []
    times = [row["_observed"] for row in accepted]
    start = 0
    for right, row in enumerate(accepted):
        endpoint = row["_observed"]
        lower = endpoint - timedelta(minutes=5)
        while start <= right and times[start] <= lower:
            start += 1
        contributors = accepted[start : right + 1]
        count = len(contributors)
        span = minute_span([item["_observed"] for item in contributors])
        if (
            count >= int(rules["rolling5_min_observations"])
            and span >= float(rules["rolling5_min_span_minutes"])
        ):
            result.append(
                (
                    endpoint,
                    float(np.mean([item["_value"] for item in contributors])),
                    count,
                    span,
                )
            )
    return result


def interpolate_forecast(
    series: list[tuple[datetime, float]], when: datetime, max_distance_minutes: float
) -> float | None:
    times = [row[0] for row in series]
    position = bisect.bisect_left(times, when)
    if position < len(series) and times[position] == when:
        return float(series[position][1])
    if position == 0 or position >= len(series):
        return None
    left_time, left_value = series[position - 1]
    right_time, right_value = series[position]
    left_minutes = (when - left_time).total_seconds() / 60.0
    right_minutes = (right_time - when).total_seconds() / 60.0
    if (
        left_minutes < 0
        or right_minutes < 0
        or left_minutes > max_distance_minutes
        or right_minutes > max_distance_minutes
    ):
        return None
    total = (right_time - left_time).total_seconds()
    if total <= 0:
        raise TrajectoryStateError("forecast valid times are not strictly ordered")
    weight = (when - left_time).total_seconds() / total
    return float(left_value + weight * (right_value - left_value))


def hrrr_temperature_series(
    forecast_index: dict[str, Any], cycle: str
) -> list[tuple[datetime, float]]:
    if cycle not in forecast_index.get("hrrr", {}):
        raise TrajectoryStateError(f"corrected selected HRRR cycle missing: {cycle}")
    members = forecast_index["hrrr"][cycle]["vars"].get("temperature_2m", {})
    if set(members) != {""}:
        raise TrajectoryStateError("HRRR temperature member identity changed")
    series = members[""]
    if not series or any(series[index][0] >= series[index + 1][0] for index in range(len(series) - 1)):
        raise TrajectoryStateError("HRRR temperature valid times are empty/unsorted")
    return series


def select_hrrr_reference_cycle(
    *,
    forecast_index: dict[str, Any],
    corrected_selected_cycle: str,
    decision_dt: datetime,
    required_times: list[datetime],
    maximum_bracket_distance_minutes: float,
    maximum_staleness_hours: float,
) -> str:
    """Latest causal HRRR run, no newer than parent selection, spanning all times."""
    if not corrected_selected_cycle or not required_times:
        return ""
    cycles = forecast_index.get("hrrr", {})
    if corrected_selected_cycle not in cycles:
        raise TrajectoryStateError(
            f"corrected selected HRRR cycle missing: {corrected_selected_cycle}"
        )
    parent_cycle_dt = cycles[corrected_selected_cycle]["cycle_dt"]
    lower = decision_dt - timedelta(hours=maximum_staleness_hours)
    cache = forecast_index.setdefault("_trajectory_state_cache", {})
    ordered_names = cache.get("hrrr_cycle_names_ascending")
    positions = cache.get("hrrr_cycle_positions")
    if ordered_names is None or positions is None:
        ordered_names = [
            name
            for _cycle_dt, name in sorted(
                (entry["cycle_dt"], name) for name, entry in cycles.items()
            )
        ]
        positions = {name: index for index, name in enumerate(ordered_names)}
        cache["hrrr_cycle_names_ascending"] = ordered_names
        cache["hrrr_cycle_positions"] = positions
    parent_position = positions.get(corrected_selected_cycle)
    if parent_position is None:
        raise TrajectoryStateError("corrected selected HRRR cycle missing from cached order")
    for position in range(parent_position, -1, -1):
        name = ordered_names[position]
        entry = cycles[name]
        cycle_dt = entry["cycle_dt"]
        if cycle_dt > parent_cycle_dt:
            raise TrajectoryStateError("cached HRRR order violates parent-cycle ceiling")
        if cycle_dt < lower:
            break
        if entry["available_at_utc"] > decision_dt:
            continue
        series = hrrr_temperature_series(forecast_index, name)
        if all(
            interpolate_forecast(series, when, maximum_bracket_distance_minutes)
            is not None
            for when in required_times
        ):
            return name
    return ""


def _requirements(
    rows: list[tuple[datetime, float, int, float]], minimum_count: int, minimum_span: float
) -> bool:
    return len(rows) >= minimum_count and minute_span([row[0] for row in rows]) >= minimum_span


def materialize_decision_state(
    *,
    station: str,
    event_local_date: str,
    decision_dt: datetime,
    station_config: dict[str, Any],
    observations: list[dict[str, Any]],
    forecast_index: dict[str, Any],
    selected_hrrr_cycle: str,
    experiment_config: dict[str, Any],
) -> dict[str, Any]:
    """Materialize one causal trajectory state for an arbitrary decision time."""
    if decision_dt.tzinfo is None:
        raise TrajectoryStateError("decision timestamp must be timezone-aware")
    if PANEL.settlement_event_date(decision_dt, station_config) != event_local_date:
        # A civil-local early decision may belong to the preceding fixed-LST day
        # around DST.  Membership here is for observations, not the decision
        # instant itself, so validate using the configured event-day bounds.
        day_start, day_end = PANEL.settlement_day_bounds(event_local_date, station_config)
        if not day_start <= decision_dt < day_end + timedelta(hours=24):
            raise TrajectoryStateError("decision/event date contract is inconsistent")
    day_start, day_end = PANEL.settlement_day_bounds(event_local_date, station_config)
    available = [
        row
        for row in observations
        if day_start <= row["_observed"] < day_end
        and row["_observed"] <= decision_dt
        and row["_available"] <= decision_dt
    ]
    accepted, _rejected = PANEL.apply_observation_quality_policy(
        available, station_config.get("observation_quality_policy")
    )
    # Parent loader already proves unique timestamps. Recheck here so this core
    # function also fails closed when called directly by tests/other consumers.
    seen: dict[datetime, tuple[float, str, str]] = {}
    for row in accepted:
        identity = (
            float(row["_value"]),
            str(row.get("source_product", "")),
            str(row.get("source_artifact_sha256", "")),
        )
        prior = seen.get(row["_observed"])
        if prior is not None and prior != identity:
            raise TrajectoryStateError("conflicting observation timestamp")
        seen[row["_observed"]] = identity
    accepted = sorted(
        {row["_observed"]: row for row in accepted}.values(), key=lambda row: row["_observed"]
    )

    rules = experiment_config["observation_qc"]
    rolling = rolling5_series(accepted, rules)
    result: dict[str, Any] = {
        "station": station,
        "event_local_date": event_local_date,
        "decision_time_utc": utc_text(decision_dt),
        "latest_observation_time_utc": "",
        "latest_observation_available_at_utc": "",
        "latest_observation_source_product": "",
        "latest_observation_source_artifact_sha256": "",
        "hrrr_selected_cycle_utc": selected_hrrr_cycle,
        "hrrr_current_reference_cycle_utc": "",
        "hrrr_trend_reference_cycle_utc": "",
        "hrrr_heating_reference_cycle_utc": "",
    }
    for field in FEATURE_FIELDS:
        result[field] = None
    for field in CONTROL_FIELDS:
        result[field] = None

    latest_raw = accepted[-1] if accepted else None
    if latest_raw is not None:
        result.update(
            {
                "latest_observation_time_utc": latest_raw["observation_time_utc"],
                "latest_observation_available_at_utc": latest_raw["assumed_available_at_utc"],
                "latest_observation_source_product": latest_raw.get("source_product", ""),
                "latest_observation_source_artifact_sha256": latest_raw.get(
                    "source_artifact_sha256", ""
                ),
                "newest_observation_age_minutes": (
                    decision_dt - latest_raw["_observed"]
                ).total_seconds()
                / 60.0,
            }
        )

    if not rolling:
        result["is_missing_trajectory_family"] = 1
        result["is_missing_forecast_relative_family"] = 1
        return result

    endpoint, latest_value, latest_count, latest_span = rolling[-1]
    w15 = window_values(rolling, endpoint, 15.0)
    w30 = window_values(rolling, endpoint, 30.0)
    w60 = window_values(rolling, endpoint, 60.0)
    span15 = minute_span([row[0] for row in w15])
    span30 = minute_span([row[0] for row in w30])
    span60 = minute_span([row[0] for row in w60])
    result.update(
        {
            "rolling5_temp_f": latest_value,
            "rolling5_observation_count": latest_count,
            "rolling5_effective_span_minutes": latest_span,
            "rolling5_endpoint_count_15m": len(w15),
            "rolling5_endpoint_span_15m": span15,
            "rolling5_endpoint_count_30m": len(w30),
            "rolling5_endpoint_span_30m": span30,
            "rolling5_endpoint_count_60m": len(w60),
            "rolling5_endpoint_span_60m": span60,
        }
    )

    valid15 = _requirements(
        w15, int(rules["mean15_min_endpoints"]), float(rules["mean15_min_span_minutes"])
    )
    valid30 = _requirements(
        w30, int(rules["trend30_min_endpoints"]), float(rules["trend30_min_span_minutes"])
    )
    valid60 = _requirements(
        w60, int(rules["window60_min_endpoints"]), float(rules["window60_min_span_minutes"])
    )
    mean15 = float(np.mean([row[1] for row in w15])) if valid15 else None
    mean60 = float(np.mean([row[1] for row in w60])) if valid60 else None
    trend30 = robust_slope(w30) if valid30 else None
    trend60 = robust_slope(w60) if valid60 else None
    if mean15 is not None:
        result["rolling5_minus_mean15_f"] = latest_value - mean15
    if mean15 is not None and mean60 is not None:
        result["mean15_minus_mean60_f"] = mean15 - mean60
    if trend30 is not None:
        result["robust_trend_30m_f_per_hr"] = trend30
    if trend30 is not None and trend60 is not None:
        result["trend_acceleration_f_per_hr"] = trend30 - trend60
    if valid60:
        values60 = np.asarray([row[1] for row in w60], dtype=float)
        peak = float(np.max(values60))
        median = float(np.median(values60))
        peak_index = max(index for index, row in enumerate(w60) if row[1] == peak)
        result.update(
            {
                "rolling5_range_60m_f": float(np.ptp(values60)),
                "rolling5_robust_volatility_60m_f": float(
                    1.4826 * np.median(np.abs(values60 - median))
                ),
                "drawdown_from_recent_peak_f": latest_value - peak,
                "minutes_since_recent_peak": (
                    endpoint - w60[peak_index][0]
                ).total_seconds()
                / 60.0,
                "recent_peak_persistence_minutes": int(
                    np.sum(np.abs(values60 - peak) <= float(rules["peak_band_f"]))
                ),
            }
        )
        tolerance = float(rules["reversal_min_change_f"])
        signs: list[int] = []
        for left, right in zip(w60, w60[1:]):
            change = right[1] - left[1]
            if abs(change) >= tolerance:
                signs.append(1 if change > 0 else -1)
        result["trajectory_reversal_count_60m"] = sum(
            left != right for left, right in zip(signs, signs[1:])
        )

    observation_family = experiment_config["trajectory_features"]
    result["is_missing_trajectory_family"] = int(
        any(not finite(result[name]) for name in observation_family)
    )

    # Forecast-relative family uses causal same-run references no newer than the
    # exact corrected V5-selected HRRR cycle. A separate run may be required for
    # each feature because the newest selected run does not necessarily extend
    # backward across the observed trajectory window.
    if selected_hrrr_cycle:
        max_distance = float(
            experiment_config["forecast_relative"]["maximum_bracket_distance_minutes"]
        )
        max_staleness = float(station_config["max_staleness_hours"]["hrrr"])

        current_cycle = select_hrrr_reference_cycle(
            forecast_index=forecast_index,
            corrected_selected_cycle=selected_hrrr_cycle,
            decision_dt=decision_dt,
            required_times=[endpoint],
            maximum_bracket_distance_minutes=max_distance,
            maximum_staleness_hours=max_staleness,
        )
        if current_cycle:
            result["hrrr_current_reference_cycle_utc"] = current_cycle
            current_forecast = interpolate_forecast(
                hrrr_temperature_series(forecast_index, current_cycle), endpoint, max_distance
            )
            if current_forecast is None:
                raise TrajectoryStateError("selected current HRRR reference lost coverage")
            result["current_forecast_residual_f"] = latest_value - current_forecast

        if valid30:
            trend_cycle = select_hrrr_reference_cycle(
                forecast_index=forecast_index,
                corrected_selected_cycle=selected_hrrr_cycle,
                decision_dt=decision_dt,
                required_times=[row[0] for row in w30],
                maximum_bracket_distance_minutes=max_distance,
                maximum_staleness_hours=max_staleness,
            )
            if trend_cycle:
                result["hrrr_trend_reference_cycle_utc"] = trend_cycle
                trend_series = hrrr_temperature_series(forecast_index, trend_cycle)
                residual_rows: list[tuple[datetime, float, int, float]] = []
                for row in w30:
                    forecast = interpolate_forecast(trend_series, row[0], max_distance)
                    if forecast is None:
                        raise TrajectoryStateError("selected trend HRRR reference lost coverage")
                    residual_rows.append((row[0], row[1] - forecast, row[2], row[3]))
                result["forecast_residual_trend_30m_f_per_hr"] = robust_slope(
                    residual_rows
                )

        target = endpoint - timedelta(minutes=float(rules["heating_start_target_minutes"]))
        tolerance = float(rules["heating_start_tolerance_minutes"])
        candidates = [
            row
            for row in rolling
            if abs((row[0] - target).total_seconds()) / 60.0 <= tolerance
            and row[0] <= endpoint
        ]
        if candidates:
            start = min(
                candidates,
                key=lambda row: (abs((row[0] - target).total_seconds()), -row[0].timestamp()),
            )
            heating_cycle = select_hrrr_reference_cycle(
                forecast_index=forecast_index,
                corrected_selected_cycle=selected_hrrr_cycle,
                decision_dt=decision_dt,
                required_times=[start[0], endpoint],
                maximum_bracket_distance_minutes=max_distance,
                maximum_staleness_hours=max_staleness,
            )
            if heating_cycle:
                result["hrrr_heating_reference_cycle_utc"] = heating_cycle
                heating_series = hrrr_temperature_series(forecast_index, heating_cycle)
                start_forecast = interpolate_forecast(
                    heating_series, start[0], max_distance
                )
                end_forecast = interpolate_forecast(
                    heating_series, endpoint, max_distance
                )
                if start_forecast is None or end_forecast is None:
                    raise TrajectoryStateError("selected heating HRRR reference lost coverage")
                result["observed_minus_forecast_heating_60m_f"] = (
                    latest_value - start[1]
                ) - (end_forecast - start_forecast)

    result["is_missing_forecast_relative_family"] = int(
        any(not finite(result[name]) for name in experiment_config["forecast_relative_features"])
    )
    if result["latest_observation_time_utc"]:
        if PANEL.parse_utc(result["latest_observation_time_utc"]) > decision_dt:
            raise TrajectoryStateError("post-decision observation escaped causal gate")
        if PANEL.parse_utc(result["latest_observation_available_at_utc"]) > decision_dt:
            raise TrajectoryStateError("not-yet-available observation escaped causal gate")
    return result


def load_corrected_decision_cycles(
    panel_path: Path,
) -> dict[tuple[str, str], str]:
    result: dict[tuple[str, str], str] = {}
    threshold_seen: dict[tuple[str, str], set[str]] = defaultdict(set)
    with gzip.open(panel_path, "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            key = (row["event_local_date"], row["decision_time_utc"])
            threshold_seen[key].add(row["threshold_f"])
            cycle = row["hrrr_selected_cycle_utc"]
            prior = result.get(key)
            if prior is not None and prior != cycle:
                raise TrajectoryStateError("selected HRRR cycle differs across threshold rows")
            result[key] = cycle
    if any(len(values) != 3 for values in threshold_seen.values()):
        raise TrajectoryStateError("corrected panel threshold replication changed")
    return result


def write_feature_rows(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=OUTPUT_FIELDS, lineterminator="\n")
                writer.writeheader()
                for row in rows:
                    encoded = {
                        name: "" if row.get(name) is None else row.get(name, "")
                        for name in OUTPUT_FIELDS
                    }
                    writer.writerow(encoded)
    os.replace(temporary, path)


def verify_experiment_config(config: dict[str, Any], config_path: Path) -> tuple[Path, dict[str, Any]]:
    if config.get("status") != "FROZEN_BEFORE_FEATURE_SCORE_INSPECTION_OR_MODEL_SCORING":
        raise TrajectoryStateError("experiment config is not frozen")
    if config["guardrails"].get("no_lav") is not True:
        raise TrajectoryStateError("LAV guardrail changed")
    lock = json.loads(FROZEN_LOCK.read_text(encoding="utf-8"))
    if lock.get("status") != config.get("status"):
        raise TrajectoryStateError("frozen lock status mismatch")
    if digest(config_path) != lock["config_sha256"]:
        raise TrajectoryStateError("frozen config identity changed")
    predeclaration = ROOT / lock["predeclaration_path"]
    if digest(predeclaration) != lock["predeclaration_sha256"]:
        raise TrajectoryStateError("frozen predeclaration identity changed")
    corrected = (ROOT / config["corrected_worktree"]).resolve()
    index_path = corrected / config["corrected_panel_index"]["path"]
    if digest(index_path) != config["corrected_panel_index"]["sha256"]:
        raise TrajectoryStateError("corrected panel index identity mismatch")
    index = json.loads(index_path.read_text(encoding="utf-8"))
    if sorted(index["stations"]) != sorted(config["stations"]):
        raise TrajectoryStateError("corrected station universe changed")
    return corrected, index


def build(config: dict[str, Any], config_path: Path) -> dict[str, Any]:
    corrected, index = verify_experiment_config(config, config_path)
    output_root = ROOT / config["outputs"]["feature_data_root"]
    report_root = ROOT / config["outputs"]["report_root"]
    report_root.mkdir(parents=True, exist_ok=True)
    stations_manifest: dict[str, Any] = {}
    coverage_rows: list[dict[str, Any]] = []

    for station in config["stations"]:
        artifacts = index["stations"][station]["artifacts"]
        panel_config_path = corrected / artifacts["panel_config"]["path"]
        panel_path = corrected / artifacts["panel"]["path"]
        training_path = corrected / artifacts["view"]["path"]
        for name, path in (("panel_config", panel_config_path), ("panel", panel_path), ("view", training_path)):
            contract = artifacts[name]
            if path.stat().st_size != int(contract["bytes"]) or digest(path) != contract["sha256"]:
                raise TrajectoryStateError(f"{station} corrected {name} identity mismatch")
        station_config = json.loads(panel_config_path.read_text(encoding="utf-8"))
        verified = PANEL.verify_input_bindings(station_config)
        forecast_index, _cycle_times, _cycle_names, _counts = PANEL.load_forecast_index(
            verified["forecast"]["path"], station_config
        )
        expected_dates = set(
            PANEL.inclusive_dates(
                datetime.fromisoformat(config["date_start"]).date(),
                datetime.fromisoformat(config["date_end"]).date(),
            )
        )
        observations, _observation_count = PANEL.load_observations(
            verified["observations"]["path"], station_config, expected_dates
        )
        cycles = load_corrected_decision_cycles(panel_path)
        decision_keys: list[tuple[str, str]] = []
        with gzip.open(training_path, "rt", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                decision_keys.append((row["event_local_date"], row["decision_time_utc"]))
        if len(decision_keys) != len(set(decision_keys)):
            raise TrajectoryStateError(f"{station} corrected training decisions duplicate")
        missing_parent_decisions = set(decision_keys) - set(cycles)
        if missing_parent_decisions:
            raise TrajectoryStateError(
                f"{station} frozen V5 training decisions missing from corrected panel"
            )

        feature_rows: list[dict[str, Any]] = []
        for event_date, decision_text in decision_keys:
            decision_dt = PANEL.parse_utc(decision_text)
            feature_rows.append(
                materialize_decision_state(
                    station=station,
                    event_local_date=event_date,
                    decision_dt=decision_dt,
                    station_config=station_config,
                    observations=observations.get(event_date, []),
                    forecast_index=forecast_index,
                    selected_hrrr_cycle=cycles[(event_date, decision_text)],
                    experiment_config=config,
                )
            )
        if len(feature_rows) != len(decision_keys):
            raise TrajectoryStateError("feature row count changed")
        output = output_root / station / "trajectory_features.csv.gz"
        write_feature_rows(output, feature_rows)
        trajectory_present = np.asarray(
            [1 - int(row["is_missing_trajectory_family"]) for row in feature_rows]
        )
        relative_present = np.asarray(
            [1 - int(row["is_missing_forecast_relative_family"]) for row in feature_rows]
        )
        coverage = {
            "station": station,
            "decisions": len(feature_rows),
            "trajectory_complete_fraction": float(np.mean(trajectory_present)),
            "forecast_relative_complete_fraction": float(np.mean(relative_present)),
            "rolling5_present_fraction": float(
                np.mean([finite(row["rolling5_temp_f"]) for row in feature_rows])
            ),
        }
        coverage_rows.append(coverage)
        stations_manifest[station] = {
            "corrected_panel": artifacts["panel"],
            "corrected_training_view": artifacts["view"],
            "corrected_panel_config": artifacts["panel_config"],
            "observation_input": {
                "path": verified["observations"]["path"].as_posix(),
                "bytes": verified["observations"]["bytes"],
                "sha256": verified["observations"]["sha256"],
                "manifest_sha256": verified["observations"]["manifest_sha256"],
            },
            "forecast_input": {
                "path": verified["forecast"]["path"].as_posix(),
                "bytes": verified["forecast"]["bytes"],
                "sha256": verified["forecast"]["sha256"],
                "manifest_sha256": verified["forecast"]["manifest_sha256"],
            },
            "features": {
                "path": output.relative_to(ROOT).as_posix(),
                "rows": len(feature_rows),
                "bytes": output.stat().st_size,
                "sha256": digest(output),
                "deterministic_gzip_mtime": 0,
            },
            "key_contract": {
                "corrected_panel_decisions": len(cycles),
                "frozen_v5_training_decisions": len(decision_keys),
                "training_decisions_are_subset_of_panel": True,
            },
            "coverage": coverage,
        }

    coverage_path = report_root / "coverage.json"
    manifest_path = report_root / "source_input_manifest.json"
    coverage_payload = {
        "schema_version": 1,
        "stations": coverage_rows,
        "overall": {
            "trajectory_complete_fraction": float(
                np.mean([row["trajectory_complete_fraction"] for row in coverage_rows])
            ),
            "forecast_relative_complete_fraction": float(
                np.mean([row["forecast_relative_complete_fraction"] for row in coverage_rows])
            ),
            "rolling5_present_fraction": float(
                np.mean([row["rolling5_present_fraction"] for row in coverage_rows])
            ),
        },
    }
    coverage_path.write_bytes(canonical(coverage_payload))
    manifest = {
        "schema_version": 1,
        "experiment_id": config["experiment_id"],
        "verdict": "PASS",
        "config_sha256": digest(config_path),
        "program_sha256": digest(Path(__file__)),
        "corrected_panel_index_sha256": config["corrected_panel_index"]["sha256"],
        "stations": stations_manifest,
        "coverage": {
            "path": coverage_path.relative_to(ROOT).as_posix(),
            "bytes": coverage_path.stat().st_size,
            "sha256": digest(coverage_path),
        },
        "market_data_used": False,
        "lav_used": False,
    }
    manifest_path.write_bytes(canonical(manifest))
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    args = parser.parse_args()
    try:
        path = args.config.resolve()
        result = build(json.loads(path.read_text(encoding="utf-8")), path)
    except (OSError, KeyError, ValueError, json.JSONDecodeError, TrajectoryStateError, PANEL.PanelBuildError) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(
        f"PASS: {sum(item['features']['rows'] for item in result['stations'].values())} decision states"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
