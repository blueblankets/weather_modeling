"""Audit whether V5's running temperature maximum is a settlement-safe lower bound.

This is a diagnostic/audit program.  It does not fit a model and it never rewrites
V5 artifacts.  The V5 predictions and dual-target payout layer are treated as
frozen evidence.  Observation rows are reconstructed from the exact panel inputs
to identify the source record that caused each running maximum.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PREDICTIONS = Path(
    "reports/research/intraday_probability_model_v5_operator_residual/predictions.csv.gz"
)
DEFAULT_DUAL_TARGETS = Path(
    "data/processed/intraday_dual_target_labels_v1/"
    "dual_target_labels_2025-09-01_2026-06-30.csv.gz"
)
DEFAULT_PANEL_INDEX = ROOT / (
    "reports/research/intraday_probability_observation_qc_v1/PANEL_REBUILD_INDEX_V1.json"
)
DEFAULT_SETTLEMENT_CONFIG = ROOT / "configs/intraday_kalshi_settlement_rule_audit_v1.json"
DEFAULT_OUTPUT = ROOT / "reports/research/intraday_settlement_running_lower_bound_v1"
GRID = list(range(40, 111))


class RunningBoundAuditError(RuntimeError):
    """Raised when frozen evidence cannot be reconstructed exactly."""


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise RunningBoundAuditError(f"naive timestamp: {value}")
    return parsed.astimezone(timezone.utc)


def resolve_evidence(root: Path, value: str | Path) -> Path:
    path = Path(value)
    return path if path.is_absolute() else (root / path)


def evidence_name(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def load_gzip_csv(path: Path) -> list[dict[str, str]]:
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def load_predictions(path: Path) -> list[dict[str, str]]:
    rows = load_gzip_csv(path)
    required = {
        "station",
        "event_local_date",
        "decision_time_utc",
        "label_max_temp_f",
        "max_temp_so_far_f",
        "operator_probabilistic_survival",
        "v5_probabilistic_survival",
    }
    if not rows or not required.issubset(rows[0]):
        raise RunningBoundAuditError("V5 predictions have unexpected columns")
    keys = [
        (row["station"], row["event_local_date"], row["decision_time_utc"])
        for row in rows
    ]
    if len(keys) != len(set(keys)):
        raise RunningBoundAuditError("V5 predictions contain duplicate decision keys")
    return rows


def load_dual_targets(path: Path) -> dict[tuple[str, str], dict[str, str]]:
    rows = load_gzip_csv(path)
    result: dict[tuple[str, str], dict[str, str]] = {}
    for row in rows:
        key = (row["station"], row["event_local_date"])
        if key in result:
            raise RunningBoundAuditError(f"duplicate dual target: {key}")
        result[key] = row
    return result


def event_day_bounds(day: str, timezone_name: str) -> tuple[datetime, datetime]:
    zone = ZoneInfo(timezone_name)
    start = datetime.fromisoformat(f"{day}T00:00:00").replace(tzinfo=zone)
    return start.astimezone(timezone.utc), (start + timedelta(days=1)).astimezone(
        timezone.utc
    )


def _quality_filter(
    rows: list[dict[str, Any]], policy: dict[str, Any] | None
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Exact local copy of V5 panel's causal isolated-spike QC rule."""
    if not policy:
        return list(rows), []
    if policy.get("policy_id") != "causal_isolated_spike_confirmation_v1":
        raise RunningBoundAuditError("unexpected observation QC policy")
    lookback = timedelta(minutes=float(policy["lookback_minutes"]))
    confirm_window = timedelta(minutes=float(policy["confirmation_window_minutes"]))
    minimum_prior = int(policy["minimum_prior_observations"])
    deviation_limit = float(policy["deviation_from_prior_median_f"])
    tolerance = float(policy["confirmation_tolerance_f"])
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    for position, candidate in enumerate(rows):
        prior: list[float] = []
        lower = candidate["_observed"] - lookback
        for prior_position in range(position - 1, -1, -1):
            prior_row = rows[prior_position]
            if prior_row["_observed"] < lower:
                break
            prior.append(prior_row["_value"])
        if len(prior) < minimum_prior:
            accepted.append(candidate)
            continue
        if abs(candidate["_value"] - statistics.median(prior)) <= deviation_limit:
            accepted.append(candidate)
            continue
        upper = candidate["_observed"] + confirm_window
        confirmed = False
        for later_position in range(position + 1, len(rows)):
            later = rows[later_position]
            if later["_observed"] > upper:
                break
            if abs(later["_value"] - candidate["_value"]) <= tolerance:
                confirmed = True
                break
        if confirmed:
            accepted.append(candidate)
        else:
            rejected.append(candidate)
    return accepted, rejected


def load_station_observations(
    evidence_root: Path, panel_config: dict[str, Any]
) -> list[dict[str, Any]]:
    path = resolve_evidence(evidence_root, panel_config["inputs"]["observations"]["path"])
    expected_hash = str(panel_config["inputs"]["observations"]["sha256"])
    if digest(path) != expected_hash:
        raise RunningBoundAuditError(
            f"{panel_config['station']} observation input identity mismatch"
        )
    timezone_name = str(panel_config["timezone"])
    rows = []
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        for line_number, row in enumerate(csv.DictReader(handle), start=2):
            if row.get("station") != panel_config["station"]:
                raise RunningBoundAuditError(
                    f"station substitution in observations at line {line_number}"
                )
            observed = parse_utc(row["observation_time_utc"])
            available = parse_utc(row["assumed_available_at_utc"])
            value = float(row["value"])
            if not math.isfinite(value):
                raise RunningBoundAuditError("nonfinite observation")
            copied: dict[str, Any] = dict(row)
            copied["_observed"] = observed
            copied["_available"] = available
            copied["_value"] = value
            copied["_civil_date"] = observed.astimezone(ZoneInfo(timezone_name)).date().isoformat()
            local_standard = row.get("local_standard_time", "")
            copied["_lst_date"] = local_standard[:10] if len(local_standard) >= 10 else ""
            rows.append(copied)
    rows.sort(key=lambda item: item["_observed"])
    return rows


def reconstruct_decision_max(
    observations: list[dict[str, Any]],
    panel_config: dict[str, Any],
    event_date: str,
    decision_time: str,
    *,
    day_basis: str = "civil",
) -> tuple[float | None, dict[str, Any] | None, int]:
    decision = parse_utc(decision_time)
    day_start, _ = event_day_bounds(event_date, str(panel_config["timezone"]))
    if day_basis not in {"civil", "local_standard"}:
        raise ValueError(day_basis)
    if day_basis == "civil":
        candidates = [
            row
            for row in observations
            if row["_civil_date"] == event_date
            and day_start <= row["_observed"] <= decision
            and row["_available"] <= decision
        ]
    else:
        candidates = [
            row
            for row in observations
            if row["_lst_date"] == event_date
            and row["_observed"] <= decision
            and row["_available"] <= decision
        ]
    candidates.sort(key=lambda item: item["_observed"])
    accepted, rejected = _quality_filter(
        candidates, panel_config.get("observation_quality_policy")
    )
    if not accepted:
        return None, None, len(rejected)
    maximum = max(float(row["_value"]) for row in accepted)
    # Panel builder chooses the latest timestamp among tied maxima.
    record = max(
        (row for row in accepted if float(row["_value"]) == maximum),
        key=lambda item: item["_observed"],
    )
    return maximum, record, len(rejected)


def reconstruct_page2_rolling5_lst_max(
    observations: list[dict[str, Any]],
    event_date: str,
    decision_time: str,
    *,
    quality_policy: dict[str, Any] | None = None,
) -> float | None:
    """Approximate the ASOS climate-extrema operator from Page-2 1-minute values.

    The ASOS User's Guide says the ACU computes a five-minute average once per
    minute when at least four valid one-minute averages are available, then
    rounds that average to the nearest degree Fahrenheit with midpoint values
    rounded upward.  This diagnostic deliberately uses only Page-2 rows on the
    recorded local-standard date; it does not claim to recreate private ASOS
    internal state or later WFO edits/revisions.
    """
    decision = parse_utc(decision_time)
    eligible = [
        row
        for row in observations
        if row.get("source_product") == "page2"
        and row.get("_lst_date") == event_date
        and row["_observed"] <= decision
        and row["_available"] <= decision
    ]
    eligible.sort(key=lambda row: row["_observed"])
    if quality_policy:
        eligible, _ = _quality_filter(eligible, quality_policy)
    if not eligible:
        return None
    window: list[dict[str, Any]] = []
    maximum: float | None = None
    four_minutes = timedelta(minutes=4)
    for row in eligible:
        cutoff = row["_observed"] - four_minutes
        window.append(row)
        while window and window[0]["_observed"] < cutoff:
            window.pop(0)
        # There can be at most one normalized row per timestamp.  A count of
        # four or five therefore mirrors the manual's validity threshold.
        if len(window) < 4:
            continue
        mean = sum(float(item["_value"]) for item in window) / len(window)
        rounded_f = float(math.floor(mean + 0.5))
        maximum = rounded_f if maximum is None else max(maximum, rounded_f)
    return maximum


def decode_probabilities(value: str) -> list[float]:
    result = [float(item) for item in value.split("|")]
    if len(result) != len(GRID):
        raise RunningBoundAuditError("survival vector length is not the frozen 71-point grid")
    return result


def target_survival(label: float) -> list[float]:
    return [1.0 if label >= threshold else 0.0 for threshold in GRID]


def crps(probabilities: Iterable[float], target: Iterable[float]) -> float:
    return sum((p - y) ** 2 for p, y in zip(probabilities, target, strict=True))


def apply_naive_absorbing_floor(probabilities: list[float], bound: float) -> list[float]:
    return [1.0 if threshold <= bound else probability for threshold, probability in zip(GRID, probabilities, strict=True)]


def aggregate_equal_station_date(rows: list[dict[str, Any]], value_key: str) -> float | None:
    by_station_date: dict[tuple[str, str], list[float]] = defaultdict(list)
    for row in rows:
        value = row.get(value_key)
        if value is None:
            continue
        by_station_date[(row["station"], row["event_local_date"])].append(float(value))
    if not by_station_date:
        return None
    station_dates: dict[str, list[float]] = defaultdict(list)
    for (station, _), values in by_station_date.items():
        station_dates[station].append(sum(values) / len(values))
    return sum(sum(values) / len(values) for values in station_dates.values()) / len(
        station_dates
    )


def diagnostic_scores(
    predictions: list[dict[str, str]], dual: dict[tuple[str, str], dict[str, str]]
) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for raw in predictions:
        station = raw["station"]
        day = raw["event_local_date"]
        bound = float(raw["max_temp_so_far_f"])
        acis = float(raw["label_max_temp_f"])
        dual_row = dual.get((station, day))
        if dual_row is None:
            raise RunningBoundAuditError(f"dual target missing for {(station, day)}")
        if abs(float(dual_row["weather_proxy_acis_f"]) - acis) > 1e-9:
            raise RunningBoundAuditError(f"V5/dual ACIS identity mismatch for {(station, day)}")
        item: dict[str, Any] = {"station": station, "event_local_date": day}
        for model, column in (
            ("operator", "operator_probabilistic_survival"),
            ("v5", "v5_probabilistic_survival"),
        ):
            probability = decode_probabilities(raw[column])
            target = target_survival(acis)
            floored = apply_naive_absorbing_floor(probability, bound)
            item[f"{model}_acis_base"] = crps(probability, target)
            item[f"{model}_acis_floor"] = crps(floored, target)
            item[f"{model}_acis_delta"] = item[f"{model}_acis_floor"] - item[f"{model}_acis_base"]
            if dual_row.get("market_payout_exact") == "1":
                market_target = target_survival(float(dual_row["market_payout_f"]))
                item[f"{model}_market_base"] = crps(probability, market_target)
                item[f"{model}_market_floor"] = crps(floored, market_target)
                item[f"{model}_market_delta"] = item[f"{model}_market_floor"] - item[f"{model}_market_base"]
            else:
                item[f"{model}_market_base"] = None
                item[f"{model}_market_floor"] = None
                item[f"{model}_market_delta"] = None
        rows.append(item)

    result: dict[str, Any] = {
        "status": "POST_HOC_DIAGNOSTIC_ONLY_NOT_MODEL_SELECTION",
        "aggregation": "mean decisions within station-date, mean dates within station, equal mean across stations",
        "prediction_rows": len(rows),
        "exact_market_prediction_rows": sum(
            dual[(raw["station"], raw["event_local_date"])].get("market_payout_exact") == "1"
            for raw in predictions
        ),
    }
    for target in ("acis", "market"):
        result[target] = {}
        for model in ("operator", "v5"):
            base = aggregate_equal_station_date(rows, f"{model}_{target}_base")
            floor = aggregate_equal_station_date(rows, f"{model}_{target}_floor")
            result[target][model] = {
                "base_crps_degf": base,
                "naive_floor_crps_degf": floor,
                "naive_floor_minus_base_crps_degf": (
                    None if base is None or floor is None else floor - base
                ),
            }
    by_station: dict[str, Any] = {}
    for station in sorted({row["station"] for row in rows}):
        subset = [row for row in rows if row["station"] == station]
        by_station[station] = {}
        for target in ("acis", "market"):
            by_station[station][target] = {}
            for model in ("operator", "v5"):
                base = aggregate_equal_station_date(subset, f"{model}_{target}_base")
                floor = aggregate_equal_station_date(subset, f"{model}_{target}_floor")
                by_station[station][target][model] = {
                    "base_crps_degf": base,
                    "naive_floor_crps_degf": floor,
                    "delta_crps_degf": None if base is None or floor is None else floor - base,
                }
    result["stations"] = by_station
    return result


def candidate_value(name: str, raw: float, lst_value: float | None) -> float | None:
    if name == "raw_v5_max":
        return raw
    if name == "floor_raw":
        return float(math.floor(raw))
    if name == "strict_integer_below_raw":
        return float(math.ceil(raw) - 1)
    if name == "raw_minus_1f":
        return raw - 1.0
    if name == "raw_minus_2f":
        return raw - 2.0
    if name == "raw_minus_3f":
        return raw - 3.0
    if name == "raw_minus_4f":
        return raw - 4.0
    if name == "lst_aligned_max":
        return lst_value
    if name == "page2_rolling5_lst_max":
        return lst_value
    if name == "qc_page2_rolling5_lst_max":
        return lst_value
    raise ValueError(name)


def candidate_diagnostics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    names = [
        "raw_v5_max",
        "floor_raw",
        "strict_integer_below_raw",
        "raw_minus_1f",
        "raw_minus_2f",
        "raw_minus_3f",
        "raw_minus_4f",
        "lst_aligned_max",
        "page2_rolling5_lst_max",
        "qc_page2_rolling5_lst_max",
    ]
    result: dict[str, Any] = {}
    for name in names:
        acis_violations = 0
        market_violations = 0
        market_comparable = 0
        missing = 0
        max_acis_excess = 0.0
        max_market_excess = 0.0
        for row in rows:
            alternative = (
                row["page2_rolling5_lst_max_f"]
                if name == "page2_rolling5_lst_max"
                else (
                    row["qc_page2_rolling5_lst_max_f"]
                    if name == "qc_page2_rolling5_lst_max"
                    else row["lst_aligned_max_f"]
                )
            )
            value = candidate_value(name, row["max_temp_so_far_f"], alternative)
            if value is None:
                missing += 1
                continue
            acis_excess = value - row["acis_target_f"]
            if acis_excess > 1e-9:
                acis_violations += 1
                max_acis_excess = max(max_acis_excess, acis_excess)
            if row["market_payout_exact"]:
                market_comparable += 1
                market_excess = value - float(row["market_payout_f"])
                if market_excess > 1e-9:
                    market_violations += 1
                    max_market_excess = max(max_market_excess, market_excess)
        result[name] = {
            "classification": (
                "INVALID_ON_EVALUATED_ACIS_PERIOD"
                if acis_violations
                else "EMPIRICALLY_CONSERVATIVE_ON_EVALUATED_ACIS_PERIOD_NOT_GUARANTEED"
            ),
            "rows": len(rows),
            "missing_candidate_rows": missing,
            "acis_violation_rows": acis_violations,
            "maximum_acis_excess_f": max_acis_excess,
            "exact_market_comparable_rows": market_comparable,
            "exact_market_violation_rows": market_violations,
            "maximum_exact_market_excess_f": max_market_excess,
            "note": "classification is observational only; zero violations is not a mathematical guarantee",
        }
    return result


def load_panel_contracts() -> dict[str, tuple[dict[str, Any], str]]:
    index = json.loads(DEFAULT_PANEL_INDEX.read_text(encoding="utf-8"))
    result: dict[str, tuple[dict[str, Any], str]] = {}
    for station, contract in index["stations"].items():
        config_path = ROOT / contract["derived_panel_config_path"]
        if digest(config_path) != contract["derived_panel_config_sha256"]:
            raise RunningBoundAuditError(f"{station} panel config identity mismatch")
        result[station] = (
            json.loads(config_path.read_text(encoding="utf-8")),
            contract["derived_panel_config_sha256"],
        )
    return result


def scan_captured_rules(
    evidence_root: Path, event_tickers: set[str]
) -> dict[str, dict[str, Any]]:
    if not event_tickers:
        return {}
    config = json.loads(DEFAULT_SETTLEMENT_CONFIG.read_text(encoding="utf-8"))
    path = resolve_evidence(evidence_root, config["market_evidence"]["path"])
    if digest(path) != config["market_evidence"]["sha256"]:
        raise RunningBoundAuditError("captured market evidence identity mismatch")
    found: dict[str, dict[str, Any]] = {}
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            record = json.loads(line)
            ticker = str(record.get("event_ticker", ""))
            if ticker not in event_tickers or ticker in found:
                continue
            found[ticker] = {
                "station": record.get("station"),
                "event_date": record.get("event_date"),
                "event_ticker": ticker,
                "rules_primary": record.get("rules_primary", ""),
                "rules_secondary": record.get("rules_secondary", ""),
                "expiration_value": record.get("expiration_value"),
                "representative_market_ticker": record.get("market_ticker"),
                "representative_market_record_sha256": record.get("market_record_sha256"),
            }
            if len(found) == len(event_tickers):
                break
    return found


def analyze(
    evidence_root: Path, predictions_path: Path, dual_path: Path
) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any], dict[str, Any]]:
    predictions = load_predictions(predictions_path)
    dual = load_dual_targets(dual_path)
    panels = load_panel_contracts()
    observations = {
        station: load_station_observations(evidence_root, panel)
        for station, (panel, _) in panels.items()
    }
    # Avoid repeatedly scanning an entire station's full-history stream for each
    # held-out decision.  The panel itself assigns observations to civil dates;
    # the alternative diagnostic assigns them by the recorded local-standard date.
    civil_by_date: dict[str, dict[str, list[dict[str, Any]]]] = {}
    lst_by_date: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for station, station_rows in observations.items():
        civil: dict[str, list[dict[str, Any]]] = defaultdict(list)
        lst: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in station_rows:
            civil[row["_civil_date"]].append(row)
            if row["_lst_date"]:
                lst[row["_lst_date"]].append(row)
        civil_by_date[station] = dict(civil)
        lst_by_date[station] = dict(lst)
    all_rows: list[dict[str, Any]] = []
    mismatch_raw_rows: list[tuple[dict[str, str], dict[str, str], dict[str, Any]]] = []
    mismatches: list[dict[str, Any]] = []
    reconstruction_errors: list[str] = []
    for raw in predictions:
        station = raw["station"]
        day = raw["event_local_date"]
        dual_row = dual.get((station, day))
        if dual_row is None:
            raise RunningBoundAuditError(f"missing dual target for {(station, day)}")
        acis = float(dual_row["weather_proxy_acis_f"])
        if abs(acis - float(raw["label_max_temp_f"])) > 1e-9:
            raise RunningBoundAuditError(f"ACIS identity mismatch for {(station, day)}")
        v5_max = float(raw["max_temp_so_far_f"])
        exact = dual_row.get("market_payout_exact") == "1"
        item: dict[str, Any] = {
            "station": station,
            "event_local_date": day,
            "decision_time_utc": raw["decision_time_utc"],
            "fold_id": raw.get("fold_id", ""),
            "max_temp_so_far_f": v5_max,
            "acis_target_f": acis,
            "max_minus_acis_f": v5_max - acis,
            "market_event_ticker": dual_row.get("market_event_ticker", ""),
            "market_payout_exact": exact,
            "market_payout_f": (
                float(dual_row["market_payout_f"]) if exact else None
            ),
            "market_payout_status": dual_row.get("market_payout_status", ""),
            # Non-mismatch rows need no expensive source reconstruction.  At V5
            # decision times (05:00 local onward), the LST-date history is a
            # subset of the civil-date history when daylight time is in effect;
            # using raw here is therefore conservative for *violation counting*.
            # Exact LST values are reconstructed below for every mismatch row.
            "lst_aligned_max_f": v5_max,
            "lst_aligned_minus_acis_f": v5_max - acis,
            "page2_rolling5_lst_max_f": v5_max,
            "page2_rolling5_lst_minus_acis_f": v5_max - acis,
            "qc_page2_rolling5_lst_max_f": v5_max,
            "qc_page2_rolling5_lst_minus_acis_f": v5_max - acis,
            "observation_qc_rejected_count": None,
            "max_observation_time_utc": "",
            "max_observation_local_standard_time": "",
            "max_observation_assumed_available_at_utc": "",
            "max_observation_source_product": "",
            "max_observation_source_quality_flag": "",
            "max_observation_source_artifact_path": "",
            "max_observation_source_artifact_sha256": "",
            "max_observation_lst_date_matches_event": True,
            "lst_max_source_product": "",
        }
        all_rows.append(item)
        if item["max_minus_acis_f"] > 1e-9:
            mismatch_raw_rows.append((raw, dual_row, item))

    # Source/type attribution and LST-boundary diagnostics are needed only for
    # actual raw-bound violations.  This keeps the audit focused and makes a
    # full reproduction practical without changing the frozen data.
    for raw, _dual_row, item in mismatch_raw_rows:
        station = item["station"]
        day = item["event_local_date"]
        panel, _ = panels[station]
        reconstructed, max_record, rejected = reconstruct_decision_max(
            civil_by_date[station].get(day, []),
            panel,
            day,
            raw["decision_time_utc"],
            day_basis="civil",
        )
        v5_max = item["max_temp_so_far_f"]
        if reconstructed is None or abs(reconstructed - v5_max) > 0.051:
            reconstruction_errors.append(
                f"{station},{day},{raw['decision_time_utc']}: v5={v5_max} reconstructed={reconstructed}"
            )
        lst_max, lst_record, _ = reconstruct_decision_max(
            lst_by_date[station].get(day, []),
            panel,
            day,
            raw["decision_time_utc"],
            day_basis="local_standard",
        )
        page2_rolling5 = reconstruct_page2_rolling5_lst_max(
            lst_by_date[station].get(day, []), day, raw["decision_time_utc"]
        )
        qc_page2_rolling5 = reconstruct_page2_rolling5_lst_max(
            lst_by_date[station].get(day, []),
            day,
            raw["decision_time_utc"],
            quality_policy=panel.get("observation_quality_policy"),
        )
        item.update(
            {
                "lst_aligned_max_f": lst_max,
                "lst_aligned_minus_acis_f": (
                    None if lst_max is None else lst_max - item["acis_target_f"]
                ),
                "observation_qc_rejected_count": rejected,
                "max_observation_time_utc": max_record.get("observation_time_utc", "") if max_record else "",
                "max_observation_local_standard_time": max_record.get("local_standard_time", "") if max_record else "",
                "max_observation_assumed_available_at_utc": max_record.get("assumed_available_at_utc", "") if max_record else "",
                "max_observation_source_product": max_record.get("source_product", "") if max_record else "",
                "max_observation_source_quality_flag": max_record.get("source_quality_flag", "") if max_record else "",
                "max_observation_source_artifact_path": max_record.get("source_artifact_path", "") if max_record else "",
                "max_observation_source_artifact_sha256": max_record.get("source_artifact_sha256", "") if max_record else "",
                "max_observation_lst_date_matches_event": (
                    bool(max_record) and max_record.get("_lst_date") == day
                ),
                "lst_max_source_product": lst_record.get("source_product", "") if lst_record else "",
                "page2_rolling5_lst_max_f": page2_rolling5,
                "page2_rolling5_lst_minus_acis_f": (
                    None
                    if page2_rolling5 is None
                    else page2_rolling5 - item["acis_target_f"]
                ),
                "qc_page2_rolling5_lst_max_f": qc_page2_rolling5,
                "qc_page2_rolling5_lst_minus_acis_f": (
                    None
                    if qc_page2_rolling5 is None
                    else qc_page2_rolling5 - item["acis_target_f"]
                ),
            }
        )
        mismatches.append(item)
    if reconstruction_errors:
        raise RunningBoundAuditError(
            "V5 running-max reconstruction failed; first error: " + reconstruction_errors[0]
        )

    by_station = Counter(row["station"] for row in mismatches)
    by_magnitude = Counter(f"{row['max_minus_acis_f']:.2f}" for row in mismatches)
    by_source = Counter(row["max_observation_source_product"] for row in mismatches)
    by_local_decision = Counter(
        parse_utc(row["decision_time_utc"])
        .astimezone(ZoneInfo(str(panels[row["station"]][0]["timezone"])))
        .strftime("%H:%M")
        for row in mismatches
    )
    exact_mismatch_rows = [row for row in mismatches if row["market_payout_exact"]]
    summary = {
        "schema_version": 1,
        "verdict": "RAW_V5_MAX_IS_NOT_A_SETTLEMENT_GUARANTEED_LOWER_BOUND",
        "prediction_rows": len(predictions),
        "mismatch_rows_max_gt_acis": len(mismatches),
        "mismatch_event_dates": len({(row["station"], row["event_local_date"]) for row in mismatches}),
        "mismatch_by_station": dict(sorted(by_station.items())),
        "mismatch_by_magnitude_f": dict(sorted(by_magnitude.items(), key=lambda item: float(item[0]))),
        "mismatch_by_max_observation_source_product": dict(sorted(by_source.items())),
        "mismatch_by_local_decision_time": dict(sorted(by_local_decision.items())),
        "mismatch_rows_with_exact_market_payout": len(exact_mismatch_rows),
        "exact_market_mismatch_rows_where_raw_max_exceeds_payout": sum(
            row["max_temp_so_far_f"] > float(row["market_payout_f"]) + 1e-9
            for row in exact_mismatch_rows
        ),
        "mismatch_rows_max_record_outside_lst_event_date": sum(
            not row["max_observation_lst_date_matches_event"] for row in mismatches
        ),
        "mismatch_rows_resolved_by_lst_alignment_vs_acis": sum(
            row["lst_aligned_max_f"] is not None
            and row["lst_aligned_max_f"] <= row["acis_target_f"] + 1e-9
            for row in mismatches
        ),
        "inputs": {
            "predictions": {
                "path": evidence_name(evidence_root, predictions_path),
                "sha256": digest(predictions_path),
            },
            "dual_targets": {
                "path": evidence_name(evidence_root, dual_path),
                "sha256": digest(dual_path),
            },
            "panel_index_sha256": digest(DEFAULT_PANEL_INDEX),
        },
    }
    return mismatches, summary, candidate_diagnostics(all_rows), diagnostic_scores(predictions, dual)


MISMATCH_FIELDS = [
    "station",
    "event_local_date",
    "decision_time_utc",
    "fold_id",
    "max_temp_so_far_f",
    "acis_target_f",
    "max_minus_acis_f",
    "market_event_ticker",
    "market_payout_exact",
    "market_payout_f",
    "market_payout_status",
    "max_observation_time_utc",
    "max_observation_local_standard_time",
    "max_observation_assumed_available_at_utc",
    "max_observation_source_product",
    "max_observation_source_quality_flag",
    "max_observation_source_artifact_path",
    "max_observation_source_artifact_sha256",
    "max_observation_lst_date_matches_event",
    "lst_aligned_max_f",
    "lst_aligned_minus_acis_f",
    "lst_max_source_product",
    "page2_rolling5_lst_max_f",
    "page2_rolling5_lst_minus_acis_f",
    "qc_page2_rolling5_lst_max_f",
    "qc_page2_rolling5_lst_minus_acis_f",
    "observation_qc_rejected_count",
]


def write_outputs(
    output: Path,
    mismatches: list[dict[str, Any]],
    summary: dict[str, Any],
    candidates: dict[str, Any],
    scores: dict[str, Any],
    rules: dict[str, Any],
) -> None:
    output.mkdir(parents=True, exist_ok=True)
    with (output / "mismatches.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=MISMATCH_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(mismatches)
    for name, payload in (
        ("summary.json", summary),
        ("candidate_bounds.json", candidates),
        ("naive_absorbing_floor_diagnostic.json", scores),
        ("captured_rules_for_mismatch_events.json", rules),
    ):
        (output / name).write_text(
            json.dumps(payload, sort_keys=True, indent=2) + "\n", encoding="utf-8"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-root", type=Path, default=ROOT)
    parser.add_argument("--predictions", type=Path, default=DEFAULT_PREDICTIONS)
    parser.add_argument("--dual-targets", type=Path, default=DEFAULT_DUAL_TARGETS)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--skip-rule-scan",
        action="store_true",
        help="skip the hash-bound 108 MB raw captured-rule scan",
    )
    args = parser.parse_args()
    evidence_root = args.evidence_root.resolve()
    predictions_path = resolve_evidence(evidence_root, args.predictions)
    dual_path = resolve_evidence(evidence_root, args.dual_targets)
    try:
        mismatches, summary, candidates, scores = analyze(
            evidence_root, predictions_path, dual_path
        )
        event_tickers = {
            row["market_event_ticker"]
            for row in mismatches
            if row["market_payout_exact"] and row["market_event_ticker"]
        }
        rules = (
            {}
            if args.skip_rule_scan
            else scan_captured_rules(evidence_root, event_tickers)
        )
        write_outputs(args.output_dir, mismatches, summary, candidates, scores, rules)
    except (OSError, ValueError, KeyError, json.JSONDecodeError, RunningBoundAuditError) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(
        json.dumps(
            {
                "verdict": summary["verdict"],
                "mismatch_rows": summary["mismatch_rows_max_gt_acis"],
                "mismatch_event_dates": summary["mismatch_event_dates"],
                "output": str(args.output_dir),
            },
            sort_keys=True,
        )
    )
    return 0



if __name__ == "__main__":
    raise SystemExit(main())
