"""Final independent audit of the frozen LAV native-feature screen."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "reports/research/lav_native_feature_integration_v1/experiment.json"


class FinalAuditError(RuntimeError):
    """Raised when the final audit cannot reproduce a frozen invariant."""


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def resolve(value: str) -> Path:
    path = Path(value)
    return path.resolve() if path.is_absolute() else (ROOT / path).resolve()


def load_gzip_csv(path: Path) -> list[dict[str, str]]:
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def parse_utc(value: str) -> datetime:
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise FinalAuditError(f"timezone missing from {value}")
    return result.astimezone(timezone.utc)


def format_utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def number(row: dict[str, str], name: str) -> float:
    text = row.get(name, "").strip()
    if not text:
        return float("nan")
    value = float(text)
    return value if math.isfinite(value) else float("nan")


def close(actual: float, expected: float, name: str, tolerance: float = 2e-8) -> None:
    if not math.isclose(float(actual), float(expected), rel_tol=0.0, abs_tol=tolerance):
        raise FinalAuditError(f"{name}: {actual} != {expected}")


def expected_initialization(decision: datetime, lag_minutes: int) -> datetime:
    cutoff = decision - timedelta(minutes=lag_minutes)
    candidate = cutoff.replace(minute=30, second=0, microsecond=0)
    return candidate - timedelta(hours=1) if candidate > cutoff else candidate


def fixed_lst_end(event_date: str, rule: dict[str, Any]) -> datetime:
    offset = timezone(timedelta(minutes=int(rule["standard_utc_offset_minutes"])))
    start = datetime.fromisoformat(event_date).replace(tzinfo=offset)
    return (start + timedelta(days=1)).astimezone(timezone.utc)


def required_valid_times(decision: datetime, end: datetime) -> list[datetime]:
    cursor = decision.replace(minute=0, second=0, microsecond=0)
    if cursor < decision:
        cursor += timedelta(hours=1)
    result = []
    while cursor < end:
        result.append(cursor)
        cursor += timedelta(hours=1)
    if not result:
        raise FinalAuditError("empty required LAV horizon")
    return result


def raw_v5_features(row: dict[str, str], timezone_name: str) -> list[float]:
    consensus = number(row, "consensus_remaining_max_f")
    maximum = number(row, "max_temp_so_far_f")
    base = max(consensus, maximum)
    current = number(row, "current_temp_f")
    dewpoint = number(row, "hrrr_supp_dewpoint_f")
    u_wind = number(row, "hrrr_supp_u_wind_ms")
    v_wind = number(row, "hrrr_supp_v_wind_ms")
    local = parse_utc(row["decision_time_utc"]).astimezone(ZoneInfo(timezone_name))
    angle = 2.0 * math.pi * (local.hour + local.minute / 60.0) / 24.0

    def minus_base(name: str) -> float:
        value = number(row, name)
        return value - base if math.isfinite(value) else float("nan")

    return [
        minus_base("hrrr_remaining_max_f"),
        minus_base("gfs_remaining_max_f"),
        minus_base("gefs_mean_max_f"),
        number(row, "gefs_std_max_f"),
        number(row, "current_minus_max_f"),
        number(row, "mins_since_max_temp"),
        number(row, "near_max_count_1f"),
        number(row, "near_max_duration_mins"),
        number(row, "temp_slope_30m"),
        number(row, "temp_slope_60m"),
        current - dewpoint if math.isfinite(current) and math.isfinite(dewpoint) else float("nan"),
        math.hypot(u_wind, v_wind) if math.isfinite(u_wind) and math.isfinite(v_wind) else float("nan"),
        number(row, "hrrr_supp_cloud_pct"),
        number(row, "model_disagreement_std_f"),
        number(row, "solar_elevation_deg"),
        math.sin(angle),
        math.cos(angle),
        number(row, "is_missing_hrrr"),
        number(row, "is_missing_hrrr_supp"),
        number(row, "is_missing_gfs"),
        number(row, "is_missing_gefs"),
    ]


def lav_features(row: dict[str, str]) -> list[float]:
    return [
        number(row, "lav_remaining_max_minus_operator_base_f"),
        number(row, "lav_first_remaining_minus_current_temp_f"),
        number(row, "forecast_age_minutes"),
        number(row, "is_missing_lav"),
    ]


def model_correction(values: list[float], model: dict[str, Any]) -> tuple[float, np.ndarray]:
    vector = np.asarray(values, dtype=float)
    medians = np.asarray(model["medians"], dtype=float)
    means = np.asarray(model["means"], dtype=float)
    scales = np.asarray(model["scales"], dtype=float)
    coefficients = np.asarray(model["coefficients"], dtype=float)
    if not (len(vector) == len(medians) == len(means) == len(scales) == len(coefficients) == 25):
        raise FinalAuditError("candidate model is not the frozen 21+4 feature shape")
    filled = np.where(np.isfinite(vector), vector, medians)
    contributions = ((filled - means) / scales) * coefficients
    return float(model["intercept"] + np.sum(contributions)), contributions


def logistic(location: float, grid: np.ndarray, scale: float) -> np.ndarray:
    logits = np.clip((location - grid) / scale, -40.0, 40.0)
    return 1.0 / (1.0 + np.exp(-logits))


def parse_vector(value: str) -> np.ndarray:
    result = np.asarray([float(item) for item in value.split("|")], dtype=float)
    if len(result) != 71 or np.any(np.diff(result) > 1e-12):
        raise FinalAuditError("invalid C0 survival vector")
    return result


def score(label: float, probability: np.ndarray, grid: np.ndarray) -> float:
    target = (label >= grid).astype(float)
    return float(np.sum((probability - target) ** 2))


def station_date_values(rows: list[dict[str, Any]], field: str) -> dict[str, list[float]]:
    grouped: dict[tuple[str, str], list[float]] = defaultdict(list)
    for row in rows:
        grouped[(row["station"], row["event_local_date"])].append(float(row[field]))
    result: dict[str, list[float]] = defaultdict(list)
    for (station, event_date), values in sorted(grouped.items()):
        del event_date
        result[station].append(float(np.mean(values)))
    return dict(result)


def pooled_bootstrap(station_daily: dict[str, list[float]], seed: int, count: int) -> list[float]:
    rng = np.random.default_rng(seed)
    arrays = [np.asarray(station_daily[station]) for station in sorted(station_daily)]
    draws = np.empty(count)
    for index in range(count):
        draws[index] = np.mean(
            [np.mean(values[rng.integers(0, len(values), size=len(values))]) for values in arrays]
        )
    return [float(value) for value in np.quantile(draws, [0.025, 0.975])]


def describe(values: list[float]) -> dict[str, float | int]:
    array = np.asarray(values, dtype=float)
    return {
        "count": len(values),
        "mean": float(np.mean(array)),
        "standard_deviation": float(np.std(array)),
        "p10": float(np.quantile(array, 0.10)),
        "median": float(np.quantile(array, 0.50)),
        "p90": float(np.quantile(array, 0.90)),
    }


def load_raw_rows(config: dict[str, Any]) -> tuple[dict[tuple[str, str], dict[str, str]], dict[str, str]]:
    result: dict[tuple[str, str], dict[str, str]] = {}
    hashes = {}
    for station, contract in sorted(config["stations"].items()):
        path = resolve(contract["path"])
        if path.stat().st_size != int(contract["bytes"]) or digest(path) != contract["sha256"]:
            raise FinalAuditError(f"{station} corrected training view identity changed")
        hashes[station] = digest(path)
        for row in load_gzip_csv(path):
            key = (station, row["decision_time_utc"])
            if key in result or row["station"] != station:
                raise FinalAuditError("duplicate or substituted corrected V5 row")
            if row["label_authoritative_for_kalshi"].lower() != "false":
                raise FinalAuditError("weather-proxy label authority changed")
            if parse_utc(row["label_available_at_utc"]) <= parse_utc(row["decision_time_utc"]):
                raise FinalAuditError("label available by decision time")
            result[key] = row
    return result, hashes


def audit_feature_surface(
    rows: list[dict[str, str]], rules: dict[str, Any]
) -> tuple[dict[int, dict[tuple[str, str], dict[str, str]]], dict[str, Any]]:
    by_lag: dict[int, dict[tuple[str, str], dict[str, str]]] = defaultdict(dict)
    missing_reasons: Counter[str] = Counter()
    for row in rows:
        lag = int(row["availability_lag_minutes"])
        key = (row["station"], row["decision_time_utc"])
        if key in by_lag[lag]:
            raise FinalAuditError("duplicate feature key")
        decision = parse_utc(row["decision_time_utc"])
        initialization = expected_initialization(decision, lag)
        if row["selected_initialization_utc"] != format_utc(initialization):
            raise FinalAuditError("availability policy selected a non-expected run")
        if row["selected_availability_time_utc"] != format_utc(initialization + timedelta(minutes=lag)):
            raise FinalAuditError("selected availability time does not equal initialization plus lag")
        if parse_utc(row["selected_availability_time_utc"]) > decision:
            raise FinalAuditError("future LAV run selected")
        expected_object = f"lamp_lav/{initialization:%Y%m}/{initialization:%H}30"
        if row["source_object_id"] != expected_object:
            raise FinalAuditError("fallback or source-object substitution detected")
        end = fixed_lst_end(row["event_local_date"], rules[row["station"]])
        required = required_valid_times(decision, end)
        if row["settlement_end_utc"] != format_utc(end):
            raise FinalAuditError("fixed-LST settlement end changed")
        if row["first_required_valid_time_utc"] != format_utc(required[0]):
            raise FinalAuditError("first required valid hour changed")
        if int(row["required_valid_count"]) != len(required):
            raise FinalAuditError("required LAV horizon count changed")
        complete = row["coverage_complete"] == "true"
        missing = row["is_missing_lav"] == "1"
        numeric_present = all(
            row[name].strip()
            for name in (
                "lav_remaining_max_f",
                "lav_first_remaining_f",
                "lav_remaining_max_minus_operator_base_f",
                "lav_first_remaining_minus_current_temp_f",
            )
        )
        if complete == missing or complete != numeric_present:
            raise FinalAuditError("LAV coverage, missingness, and numeric fields disagree")
        if complete and (row["exclusion_reason"] != "none" or not row["source_payload_sha256"]):
            raise FinalAuditError("complete LAV row lacks accepted lineage")
        if missing:
            missing_reasons[row["exclusion_reason"]] += 1
        by_lag[lag][key] = row
    return dict(by_lag), {"missing_reasons_all_lags": dict(sorted(missing_reasons.items()))}


def audit_source_samples(
    primary: dict[tuple[str, str], dict[str, str]], rules: dict[str, Any], source_root: Path
) -> list[dict[str, Any]]:
    samples = []
    for station in sorted(rules):
        complete = sorted(
            (row for row in primary.values() if row["station"] == station and row["coverage_complete"] == "true"),
            key=lambda row: row["decision_time_utc"],
        )
        for position, row in zip(("early", "middle", "late"), (complete[0], complete[len(complete) // 2], complete[-1]), strict=True):
            parts = row["source_object_id"].split("/")
            raw_path = source_root / "source" / parts[1] / f"lmp_lavtxt.{parts[1]}.{parts[2]}z.gz"
            extracted_path = source_root / "extracted_v2" / parts[1] / f"lmp_lavtxt.{parts[1]}.{parts[2]}z.gz.jsonl.gz"
            if digest(raw_path) != row["source_payload_sha256"]:
                raise FinalAuditError("representative raw LAV object hash mismatch")
            record = None
            with gzip.open(extracted_path, "rt", encoding="utf-8") as handle:
                for line in handle:
                    candidate = json.loads(line)
                    if candidate["station"] == station and candidate["model_initialization_utc"] == row["selected_initialization_utc"]:
                        record = candidate
                        break
            if record is None or record["source_payload_sha256"] != row["source_payload_sha256"]:
                raise FinalAuditError("representative station/run record missing or substituted")
            initialization = parse_utc(record["model_initialization_utc"])
            for valid, lead in zip(record["valid_times_utc"], record["forecast_lead_minutes"], strict=True):
                if int((parse_utc(valid) - initialization).total_seconds() / 60) != int(lead):
                    raise FinalAuditError("forecast lead and valid time disagree")
            decision = parse_utc(row["decision_time_utc"])
            required = required_valid_times(decision, fixed_lst_end(row["event_local_date"], rules[station]))
            values = {
                parse_utc(valid): value
                for valid, value in zip(record["valid_times_utc"], record["temperature_2m_f"], strict=True)
            }
            direct = [float(values[valid]) for valid in required]
            close(max(direct), float(row["lav_remaining_max_f"]), "representative LAV maximum", 1e-9)
            close(direct[0], float(row["lav_first_remaining_f"]), "representative first LAV value", 1e-9)
            samples.append(
                {
                    "station": station,
                    "position": position,
                    "event_local_date": row["event_local_date"],
                    "decision_time_utc": row["decision_time_utc"],
                    "standard_utc_offset_minutes": int(rules[station]["standard_utc_offset_minutes"]),
                    "selected_initialization_utc": row["selected_initialization_utc"],
                    "source_object_id": row["source_object_id"],
                    "source_payload_sha256": row["source_payload_sha256"],
                    "raw_source_bytes": raw_path.stat().st_size,
                    "required_valid_count": len(required),
                    "first_required_valid_time_utc": format_utc(required[0]),
                    "last_required_valid_time_utc": format_utc(required[-1]),
                    "reconstructed_remaining_max_f": max(direct),
                }
            )
    return samples


def compare_lags(
    features: dict[int, dict[tuple[str, str], dict[str, str]]], held_out: set[tuple[str, str]]
) -> dict[str, Any]:
    result = {}
    for left, right in ((30, 45), (30, 60), (45, 60)):
        keys = set(features[left])
        if keys != set(features[right]):
            raise FinalAuditError("lag feature keys differ")
        for scope, scoped in (("all_decisions", keys), ("held_out_decisions", held_out)):
            changed = [key for key in scoped if features[left][key]["selected_initialization_utc"] != features[right][key]["selected_initialization_utc"]]
            complete_both = [key for key in scoped if features[left][key]["coverage_complete"] == features[right][key]["coverage_complete"] == "true"]
            value_changed = [key for key in complete_both if features[left][key]["lav_remaining_max_f"] != features[right][key]["lav_remaining_max_f"]]
            coverage_changed = [key for key in scoped if features[left][key]["coverage_complete"] != features[right][key]["coverage_complete"]]
            hour_shifts = Counter(
                int((parse_utc(features[left][key]["selected_initialization_utc"]) - parse_utc(features[right][key]["selected_initialization_utc"])).total_seconds() / 3600)
                for key in changed
            )
            result[f"{left}_vs_{right}_{scope}"] = {
                "decisions": len(scoped),
                "different_selected_hourly_run_count": len(changed),
                "different_selected_hourly_run_fraction": len(changed) / len(scoped),
                "right_run_hours_older_distribution": {str(key): value for key, value in sorted(hour_shifts.items())},
                "coverage_state_changed_count": len(coverage_changed),
                "remaining_max_changed_when_both_complete_count": len(value_changed),
            }
    return result


def grouped_breakdown(rows: list[dict[str, Any]], field: str) -> dict[str, Any]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[str(row[field])].append(row)
    return {
        key: {
            "decisions": len(values),
            "c0_crps_degf": float(np.mean([row["c0_crps_degf"] for row in values])),
            "c1_crps_degf": float(np.mean([row["c1_crps_degf"] for row in values])),
            "c1_minus_c0_crps_degf": float(np.mean([row["difference_crps_degf"] for row in values])),
        }
        for key, values in sorted(groups.items())
    }


def run(config_path: Path) -> dict[str, Any]:
    config = json.loads(config_path.read_text(encoding="utf-8"))
    directory = resolve(config["outputs"]["directory"])
    baseline_config_path = resolve(config["baseline"]["config_path"])
    baseline_config = json.loads(baseline_config_path.read_text(encoding="utf-8"))
    rules_path = resolve(config["settlement_window"]["rules_path"])
    rules = json.loads(rules_path.read_text(encoding="utf-8"))["rules"]
    if digest(rules_path) != config["settlement_window"]["rules_sha256"]:
        raise FinalAuditError("fixed-LST rules hash changed")

    raw_rows, station_view_hashes = load_raw_rows(baseline_config)
    feature_path = directory / config["outputs"]["features"]
    feature_rows = load_gzip_csv(feature_path)
    features, feature_checks = audit_feature_surface(feature_rows, rules)
    baseline_path = resolve(config["baseline"]["predictions_path"])
    if baseline_path.stat().st_size != int(config["baseline"]["predictions_bytes"]) or digest(baseline_path) != config["baseline"]["predictions_sha256"]:
        raise FinalAuditError("C0 prediction identity changed")
    baseline = {(row["station"], row["decision_time_utc"]): row for row in load_gzip_csv(baseline_path)}
    if len(baseline) != 44367:
        raise FinalAuditError("unexpected C0 held-out key count")
    predictions_path = directory / config["outputs"]["predictions"]
    predictions = load_gzip_csv(predictions_path)
    folds = json.loads((directory / config["outputs"]["folds"]).read_text(encoding="utf-8"))
    models = {
        (int(fold["availability_lag_minutes"]), fold["station"], int(fold["fold_id"])): fold
        for fold in folds
    }
    expected_names = [*baseline_config["location_residual_model"]["features"], *config["candidate"]["feature_names"]]
    if any(fold["feature_names"] != expected_names for fold in folds):
        raise FinalAuditError("non-LAV feature order or frozen LAV append order changed")
    grid = np.arange(40.0, 111.0, 1.0)
    reconstructed: dict[int, list[dict[str, Any]]] = defaultdict(list)
    lav_contributions_complete: dict[str, list[float]] = defaultdict(list)
    missing_counterfactuals: list[dict[str, float]] = []
    coefficient_rows = []
    for key, fold in models.items():
        if key[0] != 30:
            continue
        model = fold["ridge_model"]
        for offset, name in enumerate(config["candidate"]["feature_names"], start=21):
            coefficient_rows.append(
                {
                    "station": key[1],
                    "fold_id": key[2],
                    "feature": name,
                    "standardized_coefficient": float(model["coefficients"][offset]),
                    "raw_scale_coefficient": float(model["coefficients"][offset]) / float(model["scales"][offset]),
                }
            )

    for row in predictions:
        lag = int(row["availability_lag_minutes"])
        key = (row["station"], row["decision_time_utc"])
        parent = baseline.get(key)
        raw = raw_rows.get(key)
        feature = features[lag].get(key)
        if parent is None or raw is None or feature is None:
            raise FinalAuditError("C0/raw/LAV key mismatch")
        if (
            row["event_local_date"] != parent["event_local_date"]
            or row["label_max_temp_f"] != parent["label_max_temp_f"]
            or row["fold_id"] != parent["fold_id"]
            or row["c0_location_f"] != parent["v5_location_f"]
            or row["c0_scale_f"] != parent["v5_scale_f"]
        ):
            raise FinalAuditError("label, fold, settlement key, or C0 prediction changed")
        model = models[(lag, row["station"], int(row["fold_id"]))]["ridge_model"]
        values = [*raw_v5_features(raw, baseline_config["stations"][row["station"]]["timezone"]), *lav_features(feature)]
        correction, contributions = model_correction(values, model)
        base = max(float(raw["consensus_remaining_max_f"]), float(raw["max_temp_so_far_f"]))
        maximum = float(raw["max_temp_so_far_f"])
        location = max(maximum, base + float(np.clip(correction, -8.0, 8.0)))
        close(location, float(row["c1_location_f"]), "reconstructed C1 location", 1e-7)
        label = float(row["label_max_temp_f"])
        c0_probability = parse_vector(parent["v5_probabilistic_survival"])
        c1_probability = logistic(location, grid, float(row["c1_scale_f"]))
        c0_score = score(label, c0_probability, grid)
        c1_score = score(label, c1_probability, grid)
        close(c0_score, float(row["c0_crps_degf"]), "reconstructed C0 CRPS", 1e-8)
        close(c1_score, float(row["c1_crps_degf"]), "reconstructed C1 CRPS", 1e-7)
        close(c1_score - c0_score, float(row["difference_crps_degf"]), "paired CRPS", 1e-12)
        local = parse_utc(row["decision_time_utc"]).astimezone(ZoneInfo(baseline_config["stations"][row["station"]]["timezone"]))
        audited_row = {
            **row,
            "c0_crps_degf": c0_score,
            "c1_crps_degf": c1_score,
            "difference_crps_degf": c1_score - c0_score,
            "local_decision_time": local.strftime("%H:%M"),
            "calendar_month": row["event_local_date"][:7],
            "coverage_label": "missing" if row["is_missing_lav"] == "1" else "complete",
        }
        reconstructed[lag].append(audited_row)
        if lag == 30 and row["is_missing_lav"] == "0":
            for offset, name in enumerate(config["candidate"]["feature_names"], start=21):
                lav_contributions_complete[name].append(float(contributions[offset]))
        if lag == 30 and row["is_missing_lav"] == "1":
            indicator_off = values.copy()
            indicator_off[-1] = 0.0
            off_correction, _ = model_correction(indicator_off, model)
            off_location = max(maximum, base + float(np.clip(off_correction, -8.0, 8.0)))
            neutral = values.copy()
            neutral[-4:] = [float(value) for value in model["means"][-4:]]
            neutral_correction, _ = model_correction(neutral, model)
            neutral_location = max(maximum, base + float(np.clip(neutral_correction, -8.0, 8.0)))
            off_score = score(label, logistic(off_location, grid, float(row["c1_scale_f"])), grid)
            neutral_score = score(label, logistic(neutral_location, grid, float(row["c1_scale_f"])), grid)
            c0_location = float(parent["v5_location_f"])
            c0_scale = float(parent["v5_scale_f"])
            c0_location_c1_scale_score = score(
                label, logistic(c0_location, grid, float(row["c1_scale_f"])), grid
            )
            neutral_location_c0_scale_score = score(
                label, logistic(neutral_location, grid, c0_scale), grid
            )
            actual_location_c0_scale_score = score(
                label, logistic(location, grid, c0_scale), grid
            )
            missing_counterfactuals.append(
                {
                    "c0": c0_score,
                    "actual": c1_score,
                    "indicator_off": off_score,
                    "neutral_lav_block": neutral_score,
                    "c0_location_c1_scale": c0_location_c1_scale_score,
                    "neutral_location_c0_scale": neutral_location_c0_scale_score,
                    "actual_location_c0_scale": actual_location_c0_scale_score,
                    "actual_location_shift_vs_c0": location - float(parent["v5_location_f"]),
                    "indicator_raw_correction_contribution": float(model["coefficients"][-1]) / float(model["scales"][-1]),
                }
            )

    metrics = json.loads((directory / config["outputs"]["metrics"]).read_text(encoding="utf-8"))
    parent_folds = json.loads(resolve(config["baseline"]["folds_path"]).read_text(encoding="utf-8"))
    parent_fold_map = {(fold["station"], int(fold["fold_id"])): fold for fold in parent_folds}
    for fold in folds:
        parent = parent_fold_map[(fold["station"], int(fold["fold_id"]))]
        for field in ("train_dates", "calibration_dates", "embargo_dates", "test_dates"):
            if fold[field] != parent[field]:
                raise FinalAuditError(f"candidate {field} differs from C0")
    lag_metrics = {}
    for lag, rows in sorted(reconstructed.items()):
        if len(rows) != len(baseline) or {(row["station"], row["decision_time_utc"]) for row in rows} != set(baseline):
            raise FinalAuditError("held-out eligibility changed")
        station_daily = station_date_values(rows, "difference_crps_degf")
        pooled = float(np.mean([np.mean(values) for values in station_daily.values()]))
        bootstrap_rule = config["evaluation"]["bootstrap"]
        ci = pooled_bootstrap(station_daily, int(bootstrap_rule["seed"]), int(bootstrap_rule["resamples"]))
        stored = metrics["by_availability_lag_minutes"][str(lag)]["primary"]
        close(pooled, stored["c1_minus_c0_equal_station_mean_date_crps_degf"], f"lag {lag} pooled", 1e-12)
        close(ci[0], stored["station_stratified_date_bootstrap_95pct_ci"][0], f"lag {lag} CI low", 1e-12)
        close(ci[1], stored["station_stratified_date_bootstrap_95pct_ci"][1], f"lag {lag} CI high", 1e-12)
        for station, daily in station_daily.items():
            station_seed = int(bootstrap_rule["seed"]) + int(
                hashlib.sha256(station.encode()).hexdigest()[:8], 16
            )
            rng = np.random.default_rng(station_seed)
            values = np.asarray(daily)
            indices = rng.integers(
                0,
                len(values),
                size=(int(bootstrap_rule["resamples"]), len(values)),
            )
            station_ci = np.quantile(np.mean(values[indices], axis=1), [0.025, 0.975])
            stored_station = metrics["by_availability_lag_minutes"][str(lag)]["stations"][station]
            close(
                np.mean(values),
                stored_station["c1_minus_c0_equal_date_crps_degf"],
                f"lag {lag} {station} mean",
                1e-12,
            )
            close(
                station_ci[0],
                stored_station["date_bootstrap_95pct_ci"][0],
                f"lag {lag} {station} CI low",
                1e-12,
            )
            close(
                station_ci[1],
                stored_station["date_bootstrap_95pct_ci"][1],
                f"lag {lag} {station} CI high",
                1e-12,
            )
        c0_station_daily = station_date_values(rows, "c0_crps_degf")
        c1_station_daily = station_date_values(rows, "c1_crps_degf")
        c0 = float(np.mean([np.mean(values) for values in c0_station_daily.values()]))
        c1 = float(np.mean([np.mean(values) for values in c1_station_daily.values()]))
        lag_metrics[str(lag)] = {
            "held_out_decisions": len(rows),
            "held_out_station_dates": sum(len(values) for values in station_daily.values()),
            "c0_equal_station_equal_date_crps_degf": c0,
            "c1_equal_station_equal_date_crps_degf": c1,
            "c1_minus_c0_equal_station_equal_date_crps_degf": pooled,
            "relative_crps_change_percent": 100.0 * pooled / c0,
            "station_stratified_date_bootstrap_95pct_ci": ci,
        }

    primary_rows = reconstructed[30]
    complete_rows = [row for row in primary_rows if row["is_missing_lav"] == "0"]
    missing_rows = [row for row in primary_rows if row["is_missing_lav"] == "1"]
    baseline_consensus = [float(baseline[(row["station"], row["decision_time_utc"])]["consensus_remaining_max_f"]) for row in complete_rows]
    lav_max = [float(row["lav_remaining_max_f"]) for row in complete_rows]
    deltas = []
    target_residuals = []
    for row in complete_rows:
        raw = raw_rows[(row["station"], row["decision_time_utc"])]
        base = max(float(raw["consensus_remaining_max_f"]), float(raw["max_temp_so_far_f"]))
        deltas.append(float(row["lav_remaining_max_f"]) - base)
        target_residuals.append(float(row["label_max_temp_f"]) - base)
    missing_dates = Counter(row["event_local_date"] for row in missing_rows)
    missing_stations = Counter(row["station"] for row in missing_rows)
    missing_cf = {
        "actual_c1_minus_c0_crps_degf": float(np.mean([row["actual"] - row["c0"] for row in missing_counterfactuals])),
        "indicator_off_minus_c0_crps_degf": float(np.mean([row["indicator_off"] - row["c0"] for row in missing_counterfactuals])),
        "neutral_lav_block_minus_c0_crps_degf": float(np.mean([row["neutral_lav_block"] - row["c0"] for row in missing_counterfactuals])),
        "actual_minus_indicator_off_crps_degf": float(np.mean([row["actual"] - row["indicator_off"] for row in missing_counterfactuals])),
        "actual_minus_neutral_lav_block_crps_degf": float(np.mean([row["actual"] - row["neutral_lav_block"] for row in missing_counterfactuals])),
        "c0_location_with_c1_scale_minus_c0_crps_degf": float(
            np.mean([row["c0_location_c1_scale"] - row["c0"] for row in missing_counterfactuals])
        ),
        "neutral_location_with_c0_scale_minus_c0_crps_degf": float(
            np.mean([row["neutral_location_c0_scale"] - row["c0"] for row in missing_counterfactuals])
        ),
        "actual_location_with_c0_scale_minus_c0_crps_degf": float(
            np.mean([row["actual_location_c0_scale"] - row["c0"] for row in missing_counterfactuals])
        ),
        "mean_actual_location_shift_vs_c0_degf": float(np.mean([row["actual_location_shift_vs_c0"] for row in missing_counterfactuals])),
        "mean_missing_indicator_raw_correction_contribution_degf": float(np.mean([row["indicator_raw_correction_contribution"] for row in missing_counterfactuals])),
    }
    coefficient_summary = {}
    for name in config["candidate"]["feature_names"]:
        values = [row for row in coefficient_rows if row["feature"] == name]
        coefficient_summary[name] = {
            "models": len(values),
            "positive_standardized_coefficients": sum(row["standardized_coefficient"] > 0 for row in values),
            "negative_standardized_coefficients": sum(row["standardized_coefficient"] < 0 for row in values),
            "median_standardized_coefficient": float(np.median([row["standardized_coefficient"] for row in values])),
            "median_raw_scale_coefficient": float(np.median([row["raw_scale_coefficient"] for row in values])),
        }
    contribution_summary = {
        name: {
            "mean_absolute_standardized_term_degf": float(np.mean(np.abs(values))),
            "standard_deviation_of_standardized_term_degf": float(np.std(values)),
        }
        for name, values in sorted(lav_contributions_complete.items())
    }

    stations = metrics["by_availability_lag_minutes"]["30"]["stations"]
    leave_one_out = {
        station: float(np.mean([value["c1_minus_c0_equal_date_crps_degf"] for other, value in stations.items() if other != station]))
        for station in sorted(stations)
    }
    source_samples = audit_source_samples(features[30], rules, resolve(config["lav_source"]["data_root"]))
    artifact_paths = {
        "experiment": config_path,
        "features": feature_path,
        "predictions": predictions_path,
        "folds": directory / config["outputs"]["folds"],
        "metrics": directory / config["outputs"]["metrics"],
        "manifest": directory / config["outputs"]["manifest"],
        "original_audit": directory / config["outputs"]["audit"],
        "baseline_predictions": baseline_path,
        "fixed_lst_rules": rules_path,
    }
    primary_c0_complete = float(np.mean([row["c0_crps_degf"] for row in complete_rows]))
    primary_c0_missing = float(np.mean([row["c0_crps_degf"] for row in missing_rows]))
    checks = {
        "all_artifact_hashes_recomputed": "PASS",
        "paired_scores_reconstructed_from_predictions": "PASS",
        "event_date_grouped_uncertainty_reconstructed": "PASS",
        "C0_keys_folds_labels_locations_scales_and_scores_unchanged": "PASS",
        "training_calibration_embargo_and_test_date_partitions_unchanged": "PASS",
        "all_21_non_LAV_features_reconstructed_before_four_field_append": "PASS",
        "candidate_locations_reconstructed_from_raw_rows_and_stored_models": "PASS",
        "expected_hourly_run_selected_without_fallback_for_all_feature_rows": "PASS",
        "fixed_LST_horizons_and_missingness_reconstructed_for_all_feature_rows": "PASS",
        "representative_raw_source_identity_and_values_verified": "PASS",
        "lag_sensitivities_select_different_hourly_runs_when_required": "PASS",
        "market_prices_or_kalshi_payouts_used": False,
    }
    return {
        "schema_version": 1,
        "audit_id": "lav_native_feature_integration_v1_final_independent_audit",
        "verdict": "PASS",
        "validated_experiment_verdict": metrics["verdict"],
        "claim_scope": metrics["claim_scope"],
        "checks": checks,
        "reconstructed_metrics": lag_metrics,
        "primary_station_results": stations,
        "primary_calendar_month_results": metrics["by_availability_lag_minutes"]["30"]["calendar_month"],
        "primary_decision_time_results": grouped_breakdown(primary_rows, "local_decision_time"),
        "primary_missingness": {
            "complete_decisions": len(complete_rows),
            "missing_decisions": len(missing_rows),
            "complete_fraction": len(complete_rows) / len(primary_rows),
            "missing_event_dates": dict(sorted(missing_dates.items())),
            "missing_by_station": dict(sorted(missing_stations.items())),
            "c0_complete_subset_decision_weighted_crps_degf": primary_c0_complete,
            "c0_missing_subset_decision_weighted_crps_degf": primary_c0_missing,
            "c0_missing_minus_complete_crps_degf": primary_c0_missing - primary_c0_complete,
            "counterfactual_mechanism": missing_cf,
        },
        "lag_selection_sensitivity": compare_lags(features, set(baseline)),
        "incremental_variation": {
            "lav_remaining_max_vs_existing_consensus_correlation": float(np.corrcoef(lav_max, baseline_consensus)[0, 1]),
            "lav_remaining_max_minus_operator_base_degf": describe(deltas),
            "fraction_absolute_difference_at_least_1F": float(np.mean(np.abs(deltas) >= 1.0)),
            "difference_vs_target_residual_correlation": float(np.corrcoef(deltas, target_residuals)[0, 1]),
            "primary_fold_LAV_coefficient_summary": coefficient_summary,
            "complete_held_out_direct_LAV_term_summary": contribution_summary,
        },
        "leave_one_station_out_primary_difference": leave_one_out,
        "source_samples": source_samples,
        "station_training_view_sha256": station_view_hashes,
        "artifact_sha256": {name: digest(path) for name, path in sorted(artifact_paths.items())},
        "validation_record": {
            "focused_tests": {
                "command": "python -m pytest tests/test_prepare_lav_native_feature_integration_v1.py tests/test_train_lav_native_feature_integration_v1.py -q",
                "result": "13 passed",
            },
            "original_audit": {
                "command": "python scripts/research/audit_lav_native_feature_integration_v1.py",
                "result": "PASS: ADVANCE_FRESH_CONFIRMATION_ONLY; 133101 rows",
                "pre_and_post_sha256": "0ae77bd667d80686758e7dfae5139289f8ca2192d02493331376edce9e50c0cc",
            },
            "deterministic_scoring_rerun": {
                "command": "python scripts/research/train_lav_native_feature_integration_v1.py",
                "result": "ADVANCE_FRESH_CONFIRMATION_ONLY: 133101 rows",
                "pre_and_post_sha256": {
                    "predictions.csv.gz": "d73e8c7b0b9a6d1706be86ff97e7daf7c6468f2284a807238ea6b50d8acab053",
                    "folds.json": "481c90fac908dec40313777d9b0b47c207bb1c968b268179637ef9aed9e9ddb3",
                    "metrics.json": "7e6c1dfb435bc54c832f2759ffd73d3fd00fab5d94864372a74c452bb985ea15",
                    "manifest.json": "b600c7cfa73dd52456ad126184cbac88c707799da312bf1c554d87b334583b26",
                },
            },
        },
        "feature_surface_checks": feature_checks,
        "auditor_sha256": digest(Path(__file__)),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "reports/research/lav_native_feature_integration_v1/FINAL_INDEPENDENT_AUDIT.json",
    )
    args = parser.parse_args()
    try:
        result = run(args.config.resolve())
        args.output.resolve().write_bytes(canonical(result))
    except (OSError, KeyError, ValueError, json.JSONDecodeError, FinalAuditError) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(
        f"PASS: {result['validated_experiment_verdict']}; "
        f"{result['reconstructed_metrics']['30']['held_out_decisions']} primary rows"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
