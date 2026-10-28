"""Score committed out-of-fold forecasts on the frozen weather target only.

This scorer deliberately does not read Kalshi prices or market data. Market
mapping and RPS are evaluated in a later, separate step.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import os
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np

import evaluate_full_history_c1_baseline_v1 as EVAL
import train_intraday_probability_model_v5_operator_residual as V5

ROOT = Path(__file__).resolve().parents[2]
EXPERIMENT = "station_residual_partial_pooling_v1"
EXPERIMENT_DIR = ROOT / "reports/research" / EXPERIMENT
CONFIG_PATH = EXPERIMENT_DIR / "config.json"
PREFLIGHT_PATH = EXPERIMENT_DIR / "ELIGIBILITY_PREFLIGHT.json"
BASELINE_CONFIG_PATH = ROOT / "reports/research/full_history_c1_baseline_v1/config.json"
FORECAST_DIR = EXPERIMENT_DIR / "forecasts"
FORECAST_PATH = FORECAST_DIR / "forecasts.csv.gz"
FORECAST_MANIFEST_PATH = FORECAST_DIR / "forecast_manifest.json"
OUTPUT_DIR = EXPERIMENT_DIR / "weather_scored"
SCORED_ROWS_PATH = OUTPUT_DIR / "scored_rows.csv.gz"
SCORE_PATH = OUTPUT_DIR / "weather_scores.json"
STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
GRID = np.arange(40.0, 111.0, 1.0)
BOOTSTRAP_REPLICATES = 10000
BOOTSTRAP_SEED = 20261028
SCORED_FIELDS = (
    "station",
    "fold_id",
    "event_local_date",
    "decision_time_utc",
    "label_max_temp_f",
    "synchronized_c1_crps",
    "pooled_crps",
    "pooled_minus_c1_crps",
    "synchronized_c1_abs_error_f",
    "pooled_abs_error_f",
)


class ScoringError(RuntimeError):
    """Raised when the committed forecast or common scoring universe is invalid."""


def raw_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalized_text_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def canonical_json(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def parse_curve(value: str) -> np.ndarray:
    result = np.asarray([float(part) for part in value.split(",")], dtype=float)
    if result.shape != GRID.shape or not np.all(np.isfinite(result)):
        raise ScoringError("forecast survival curve has invalid length or values")
    if np.any((result < 0.0) | (result > 1.0)) or np.any(np.diff(result) > 1e-10):
        raise ScoringError("forecast survival curve is outside [0,1] or non-monotone")
    return result


def equal_station_date(values: dict[str, dict[str, list[float]]]) -> float:
    station_means = []
    for station in STATIONS:
        daily = values.get(station, {})
        if not daily:
            raise ScoringError(f"station has no scored station-dates: {station}")
        station_means.append(float(np.mean([np.mean(v) for _, v in sorted(daily.items())])))
    return float(np.mean(station_means))


def equal_station_date_means(daily: dict[str, dict[str, float]]) -> float:
    station_means = []
    for station in STATIONS:
        values = list(daily.get(station, {}).values())
        if not values:
            raise ScoringError(f"station has no scored dates: {station}")
        station_means.append(float(np.mean(values)))
    return float(np.mean(station_means))


def make_fold_calendar(config: dict[str, Any]) -> list[list[str]]:
    calendars = []
    for fold in config["folds"]:
        start, end = map(date.fromisoformat, fold["test_dates"])
        current = start
        days = []
        while current <= end:
            days.append(current.isoformat())
            current += timedelta(days=1)
        if len(days) != 30:
            raise ScoringError(f"fold {fold['fold_id']} is not 30 calendar days")
        calendars.append(days)
    return calendars


def date_cluster_bootstrap(
    daily_delta: dict[str, dict[str, float]],
    calendars: list[list[str]],
) -> list[float]:
    station_index = {station: index for index, station in enumerate(STATIONS)}
    date_index = [{day: index for index, day in enumerate(days)} for days in calendars]
    values = np.full((len(calendars), len(STATIONS), 30), np.nan, dtype=float)
    for station, by_date in daily_delta.items():
        for day, value in by_date.items():
            for fold_index, lookup in enumerate(date_index):
                position = lookup.get(day)
                if position is not None:
                    values[fold_index, station_index[station], position] = float(value)
                    break
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    draws = np.empty(BOOTSTRAP_REPLICATES, dtype=float)
    for replicate in range(BOOTSTRAP_REPLICATES):
        sampled = [rng.integers(0, 30, size=30) for _ in calendars]
        per_station = []
        for station_position in range(len(STATIONS)):
            pieces = [values[fold_index, station_position, indices] for fold_index, indices in enumerate(sampled)]
            array = np.concatenate(pieces)
            array = array[np.isfinite(array)]
            if not len(array):
                raise ScoringError("date-cluster bootstrap omitted all dates for one station")
            per_station.append(float(np.mean(array)))
        draws[replicate] = float(np.mean(per_station))
    return [float(x) for x in np.quantile(draws, [0.025, 0.975])]


def write_scored_rows(path: Path, rows: list[dict[str, Any]]) -> None:
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=SCORED_FIELDS, lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)
    os.replace(tmp, path)


def run() -> dict[str, Any]:
    if OUTPUT_DIR.exists():
        raise ScoringError(f"refusing to overwrite existing weather-score artifacts: {OUTPUT_DIR}")
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    preflight = json.loads(PREFLIGHT_PATH.read_text(encoding="utf-8"))
    forecast_manifest = json.loads(FORECAST_MANIFEST_PATH.read_text(encoding="utf-8"))
    if forecast_manifest.get("status") != "FORECASTS_LOCKED_NO_TEST_SCORE":
        raise ScoringError("forecast artifact was not locked before scoring")
    if forecast_manifest.get("market_data_read") or forecast_manifest.get("test_scores_emitted"):
        raise ScoringError("forecast manifest violates the score separation gate")
    if normalized_text_sha256(PREFLIGHT_PATH) != config["inputs"]["eligibility_preflight_sha256"]:
        raise ScoringError("eligibility preflight identity mismatch")
    forecast_spec = forecast_manifest["artifacts"]["forecasts"]
    if raw_sha256(FORECAST_PATH) != forecast_spec["sha256"] or FORECAST_PATH.stat().st_size != forecast_spec["bytes"]:
        raise ScoringError("committed forecast bytes do not match their manifest")
    if raw_sha256(BASELINE_CONFIG_PATH) != config["inputs"]["baseline_config_sha256"]:
        raise ScoringError("baseline C1 configuration identity mismatch")

    forecast_rows: list[dict[str, Any]] = []
    forecast_key_digest = hashlib.sha256()
    forecast_keys: set[tuple[str, str, str]] = set()
    with gzip.open(FORECAST_PATH, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != (
            "station", "fold_id", "event_local_date", "decision_time_utc",
            "synchronized_c1_location_f", "synchronized_c1_scale_f", "synchronized_c1_survival",
            "pooled_location_f", "pooled_scale_f", "pooled_survival",
        ):
            raise ScoringError("forecast file schema changed or contains extra outcome/market fields")
        for row in reader:
            key = (row["station"], row["event_local_date"], row["decision_time_utc"])
            if key in forecast_keys:
                raise ScoringError(f"duplicate forecast key: {key}")
            forecast_keys.add(key)
            forecast_key_digest.update(f"{key[0]}\t{key[1]}\t{key[2]}\n".encode("utf-8"))
            row["fold_id"] = int(row["fold_id"])
            row["c1_survival_array"] = parse_curve(row["synchronized_c1_survival"])
            row["pooled_survival_array"] = parse_curve(row["pooled_survival"])
            forecast_rows.append(row)
    if len(forecast_rows) != int(forecast_manifest["out_of_fold_rows"]):
        raise ScoringError("forecast row count differs from locked manifest")
    if forecast_key_digest.hexdigest() != forecast_manifest["out_of_fold_key_sha256"]:
        raise ScoringError("forecast key digest differs from locked manifest")

    # This is the separate outcome-scoring step. Targets are joined only now,
    # after the forecast file and its hashes have been committed.
    baseline_config = EVAL.load_config(BASELINE_CONFIG_PATH)
    accepted_keys, _ = EVAL.accepted_contract(baseline_config)
    rows_by_station, _ = EVAL.load_stage1(baseline_config, accepted_keys)
    target_rows: dict[tuple[str, str, str], dict[str, Any]] = {}
    for station in STATIONS:
        for row in rows_by_station[station]:
            key = (station, row["date"], row["time"])
            if key in forecast_keys:
                if key in target_rows:
                    raise ScoringError(f"duplicate eligible target key: {key}")
                target_rows[key] = row
    if set(target_rows) != forecast_keys:
        raise ScoringError("forecast keys and eligible target keys do not match exactly")

    by_arm_station_date: dict[str, dict[str, dict[str, list[float]]]] = {
        "c1": defaultdict(lambda: defaultdict(list)),
        "pooled": defaultdict(lambda: defaultdict(list)),
        "delta": defaultdict(lambda: defaultdict(list)),
        "c1_abs_error": defaultdict(lambda: defaultdict(list)),
        "pooled_abs_error": defaultdict(lambda: defaultdict(list)),
    }
    by_fold_station_date: dict[int, dict[str, dict[str, list[float]]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(list))
    )
    station_probability_sum = {s: {"c1": np.zeros(len(GRID)), "pooled": np.zeros(len(GRID))} for s in STATIONS}
    station_observation_sum = {s: np.zeros(len(GRID)) for s in STATIONS}
    scored_rows: list[dict[str, Any]] = []
    threshold_probability_sum = {"c1": np.zeros(len(GRID)), "pooled": np.zeros(len(GRID))}
    threshold_observation_sum = np.zeros(len(GRID))
    total_probability_error = {"c1": 0.0, "pooled": 0.0}
    total_decisions = 0
    fold_counts = Counter()

    for row in forecast_rows:
        station = row["station"]
        fold_id = int(row["fold_id"])
        key = (station, row["event_local_date"], row["decision_time_utc"])
        target = target_rows[key]
        label = float(target["label"])
        truth = (label >= GRID).astype(float)
        c1_probability = row["c1_survival_array"]
        pooled_probability = row["pooled_survival_array"]
        c1_crps = float(np.sum((c1_probability - truth) ** 2))
        pooled_crps = float(np.sum((pooled_probability - truth) ** 2))
        delta = pooled_crps - c1_crps
        c1_abs_error = abs(float(row["synchronized_c1_location_f"]) - label)
        pooled_abs_error = abs(float(row["pooled_location_f"]) - label)
        day = row["event_local_date"]
        by_arm_station_date["c1"][station][day].append(c1_crps)
        by_arm_station_date["pooled"][station][day].append(pooled_crps)
        by_arm_station_date["delta"][station][day].append(delta)
        by_arm_station_date["c1_abs_error"][station][day].append(c1_abs_error)
        by_arm_station_date["pooled_abs_error"][station][day].append(pooled_abs_error)
        by_fold_station_date[fold_id][station][day].append(delta)
        station_probability_sum[station]["c1"] += c1_probability
        station_probability_sum[station]["pooled"] += pooled_probability
        station_observation_sum[station] += truth
        threshold_probability_sum["c1"] += c1_probability
        threshold_probability_sum["pooled"] += pooled_probability
        threshold_observation_sum += truth
        total_probability_error["c1"] += float(np.sum(c1_probability - truth))
        total_probability_error["pooled"] += float(np.sum(pooled_probability - truth))
        total_decisions += 1
        fold_counts[fold_id] += 1
        scored_rows.append({
            "station": station,
            "fold_id": fold_id,
            "event_local_date": day,
            "decision_time_utc": row["decision_time_utc"],
            "label_max_temp_f": f"{label:.6f}",
            "synchronized_c1_crps": f"{c1_crps:.10f}",
            "pooled_crps": f"{pooled_crps:.10f}",
            "pooled_minus_c1_crps": f"{delta:.10f}",
            "synchronized_c1_abs_error_f": f"{c1_abs_error:.8f}",
            "pooled_abs_error_f": f"{pooled_abs_error:.8f}",
        })

    station_metrics = {}
    for station in STATIONS:
        c1_crps = float(np.mean([np.mean(v) for v in by_arm_station_date["c1"][station].values()]))
        pooled_crps = float(np.mean([np.mean(v) for v in by_arm_station_date["pooled"][station].values()]))
        delta_crps = float(np.mean([np.mean(v) for v in by_arm_station_date["delta"][station].values()]))
        station_metrics[station] = {
            "decisions": sum(len(v) for v in by_arm_station_date["delta"][station].values()),
            "station_dates": len(by_arm_station_date["delta"][station]),
            "synchronized_c1_equal_date_crps": c1_crps,
            "pooled_equal_date_crps": pooled_crps,
            "pooled_minus_c1_equal_date_crps": delta_crps,
            "synchronized_c1_equal_date_mae_f": float(np.mean([np.mean(v) for v in by_arm_station_date["c1_abs_error"][station].values()])),
            "pooled_equal_date_mae_f": float(np.mean([np.mean(v) for v in by_arm_station_date["pooled_abs_error"][station].values()])),
            "synchronized_c1_mean_survival_bias": float(np.sum(station_probability_sum[station]["c1"] - station_observation_sum[station]) / (sum(len(v) for v in by_arm_station_date["delta"][station].values()) * len(GRID))),
            "pooled_mean_survival_bias": float(np.sum(station_probability_sum[station]["pooled"] - station_observation_sum[station]) / (sum(len(v) for v in by_arm_station_date["delta"][station].values()) * len(GRID))),
        }

    daily_delta = {
        station: {day: float(np.mean(values)) for day, values in dates.items()}
        for station, dates in by_arm_station_date["delta"].items()
    }
    calendars = make_fold_calendar(config)
    delta_ci = date_cluster_bootstrap(daily_delta, calendars)
    station_delta = {s: station_metrics[s]["pooled_minus_c1_equal_date_crps"] for s in STATIONS}
    weather_gate = bool(
        equal_station_date_means(daily_delta) <= -0.01 and delta_ci[1] < 0.0
    )
    station_gates = {
        station: station_delta[station] <= (0.01 if station == "KMSY" else 0.02)
        for station in STATIONS
    }
    overall_c1_bias = total_probability_error["c1"] / (total_decisions * len(GRID))
    overall_pooled_bias = total_probability_error["pooled"] / (total_decisions * len(GRID))
    threshold_diagnostics = []
    for index, threshold in enumerate(GRID):
        threshold_diagnostics.append({
            "threshold_f": int(threshold),
            "synchronized_c1_mean_survival": float(threshold_probability_sum["c1"][index] / total_decisions),
            "pooled_mean_survival": float(threshold_probability_sum["pooled"][index] / total_decisions),
            "observed_exceedance_frequency": float(threshold_observation_sum[index] / total_decisions),
        })

    fold_metrics = {}
    for fold in config["folds"]:
        fold_id = int(fold["fold_id"])
        station_daily = {
            station: {day: float(np.mean(values)) for day, values in by_fold_station_date[fold_id][station].items()}
            for station in STATIONS
        }
        fold_metrics[str(fold_id)] = {
            "test_rows": int(fold_counts[fold_id]),
            "pooled_minus_c1_equal_station_date_crps": equal_station_date_means(station_daily),
            "station_dates_by_station": {station: len(station_daily[station]) for station in STATIONS},
        }

    result = {
        "schema_version": 1,
        "experiment_id": EXPERIMENT,
        "status": "WEATHER_SCORED_MARKET_NOT_EVALUATED",
        "forecast_manifest_sha256": raw_sha256(FORECAST_MANIFEST_PATH),
        "forecast_file_sha256": raw_sha256(FORECAST_PATH),
        "baseline_config_sha256": raw_sha256(BASELINE_CONFIG_PATH),
        "stage1_manifest_sha256": config["inputs"]["stage1_manifest_sha256"],
        "scorer_sha256": raw_sha256(Path(__file__)),
        "decisions": total_decisions,
        "station_dates": sum(len(v) for v in daily_delta.values()),
        "fold_decisions": {str(k): int(v) for k, v in sorted(fold_counts.items())},
        "pooled_minus_c1_equal_station_mean_date_crps_degf": equal_station_date_means(daily_delta),
        "paired_event_date_stratified_bootstrap_95pct_ci_degf": delta_ci,
        "synchronized_c1_equal_station_mean_date_crps_degf": equal_station_date(by_arm_station_date["c1"]),
        "pooled_equal_station_mean_date_crps_degf": equal_station_date(by_arm_station_date["pooled"]),
        "weather_gate_pass": weather_gate,
        "station_guardrails_pass": all(station_gates.values()),
        "station_guardrails": station_gates,
        "stations": station_metrics,
        "folds": fold_metrics,
        "overall_mean_survival_bias": {"synchronized_c1": overall_c1_bias, "pooled": overall_pooled_bias},
        "mean_survival_by_threshold": threshold_diagnostics,
        "bootstrap": {
            "resamples": BOOTSTRAP_REPLICATES,
            "seed": BOOTSTRAP_SEED,
            "sampling": "30 calendar dates with replacement within each of five folds; same date draws across stations and both arms",
        },
        "market_data_read": False,
        "market_score_emitted": False,
    }

    OUTPUT_DIR.mkdir(parents=True, exist_ok=False)
    write_scored_rows(SCORED_ROWS_PATH, scored_rows)
    result["scored_rows_artifact"] = {
        "path": SCORED_ROWS_PATH.name,
        "bytes": SCORED_ROWS_PATH.stat().st_size,
        "sha256": raw_sha256(SCORED_ROWS_PATH),
    }
    SCORE_PATH.write_bytes(canonical_json(result))
    return result


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True))
