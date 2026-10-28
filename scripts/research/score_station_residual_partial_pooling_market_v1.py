"""Score locked station-pooling forecasts on the bound Kalshi panel.

This is a separate post-weather-lock step. It reads the immutable corrected
midpoint panel, maps each frozen logistic head to the event's six integer
brackets, and emits informational RPS and tail-Brier comparisons only.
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
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = ROOT.parent.parent
EXPERIMENT = "station_residual_partial_pooling_v1"
EXPERIMENT_DIR = ROOT / "reports/research" / EXPERIMENT
FORECAST_PATH = EXPERIMENT_DIR / "forecasts/forecasts.csv.gz"
FORECAST_MANIFEST_PATH = EXPERIMENT_DIR / "forecasts/forecast_manifest.json"
WEATHER_SCORE_PATH = EXPERIMENT_DIR / "weather_scored/weather_scores.json"
WEATHER_ROWS_PATH = EXPERIMENT_DIR / "weather_scored/scored_rows.csv.gz"
MARKET_PREFLIGHT_PATH = EXPERIMENT_DIR / "MARKET_PREFLIGHT.json"
BENCHMARK_PATH = ROOT / "reports/research/weather_vs_kalshi_authoritative_benchmark_v1/BENCHMARK.json"
OUTPUT_DIR = EXPERIMENT_DIR / "market_scored"
SCORED_ROWS_PATH = OUTPUT_DIR / "scored_rows.csv.gz"
SCORE_PATH = OUTPUT_DIR / "market_scores.json"
GRID = np.arange(40.0, 111.0, 1.0)
STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
BOOTSTRAP_REPLICATES = 10_000
BOOTSTRAP_SEED = 20261028
MARKET_ROW_FIELDS = (
    "station", "fold_id", "event_local_date", "decision_time_utc",
    "label_max_temp_f", "winner_index",
    "synchronized_c1_probabilities", "pooled_probabilities", "market_midpoint_probabilities",
    "synchronized_c1_rps", "pooled_rps", "market_midpoint_rps",
    "pooled_minus_c1_rps", "pooled_minus_market_rps",
    "synchronized_c1_lower_open_brier", "pooled_lower_open_brier", "pooled_minus_c1_lower_open_brier",
    "synchronized_c1_upper_open_brier", "pooled_upper_open_brier", "pooled_minus_c1_upper_open_brier",
)


class MarketScoringError(RuntimeError):
    """Raised when a locked input or exact quote-available comparison is invalid."""


def raw_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_json(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def paired_key_digest(keys: set[tuple[str, str, str]]) -> str:
    digest = hashlib.sha256()
    for station, event_date, decision in sorted(keys):
        digest.update(f"{station}\t{event_date}\t{decision}\n".encode("utf-8"))
    return digest.hexdigest()


def decode_curve(value: str) -> np.ndarray:
    result = np.asarray([float(item) for item in value.split(",")], dtype=float)
    if result.shape != GRID.shape or not np.all(np.isfinite(result)):
        raise MarketScoringError("forecast survival curve has invalid length or values")
    if np.any((result < 0.0) | (result > 1.0)) or np.any(np.diff(result) > 1e-10):
        raise MarketScoringError("forecast survival curve is invalid or non-monotone")
    return result


def validate_probability(values: list[float], name: str) -> None:
    if len(values) != 6 or not all(math.isfinite(value) and -1e-12 <= value <= 1.0 + 1e-12 for value in values):
        raise MarketScoringError(f"{name} bracket probability vector is invalid")
    if abs(sum(values) - 1.0) > 5e-10:
        raise MarketScoringError(f"{name} bracket probability vector sums to {sum(values)}")


def parse_market_probability(value: str) -> list[float]:
    values = [float(item) for item in value.split("|")]
    validate_probability(values, "market midpoint")
    return values


def parse_contracts(row: dict[str, str]) -> list[dict[str, Any]]:
    kinds = row["contract_strike_types"].split("|")
    floors_raw = row["contract_floor_strikes"].split("|")
    caps_raw = row["contract_cap_strikes"].split("|")
    tickers = row["contract_tickers"].split("|")
    if not (len(kinds) == len(floors_raw) == len(caps_raw) == len(tickers) == 6):
        raise MarketScoringError("market row does not contain six ordered contracts")
    contracts = [
        {
            "kind": kind,
            "floor": None if floor == "" else int(floor),
            "cap": None if cap == "" else int(cap),
            "ticker": ticker,
        }
        for kind, floor, cap, ticker in zip(kinds, floors_raw, caps_raw, tickers, strict=True)
    ]
    if [item["kind"] for item in contracts] != ["less", "between", "between", "between", "between", "greater"]:
        raise MarketScoringError("market contract ordering differs from the frozen six-bracket schema")
    if contracts[0]["floor"] is not None or contracts[0]["cap"] is None:
        raise MarketScoringError("lower-open bracket definition is invalid")
    if contracts[-1]["floor"] is None or contracts[-1]["cap"] is not None:
        raise MarketScoringError("upper-open bracket definition is invalid")
    previous_cap = contracts[0]["cap"]
    for index, contract in enumerate(contracts[1:5], start=1):
        floor, cap = contract["floor"], contract["cap"]
        expected_floor = previous_cap if index == 1 else previous_cap + 1
        if floor is None or cap is None or cap != floor + 1 or floor != expected_floor:
            raise MarketScoringError("interior bracket partition has a gap or overlap")
        previous_cap = cap
    if contracts[-1]["floor"] != previous_cap:
        raise MarketScoringError("upper-open bracket does not follow the last interior bracket")
    return contracts


def sigmoid(value: float) -> float:
    clipped = float(np.clip(value, -40.0, 40.0))
    return 1.0 / (1.0 + math.exp(-clipped))


def bracket_probabilities(location: float, scale: float, contracts: list[dict[str, Any]]) -> list[float]:
    if not (math.isfinite(location) and math.isfinite(scale) and scale > 0.0):
        raise MarketScoringError("forecast location or scale is invalid")

    def survival(threshold: int) -> float:
        return sigmoid((location - threshold) / scale)

    values: list[float] = []
    for contract in contracts:
        if contract["kind"] == "less":
            values.append(1.0 - survival(contract["cap"]))
        elif contract["kind"] == "between":
            values.append(survival(contract["floor"]) - survival(contract["cap"] + 1))
        else:
            values.append(survival(contract["floor"] + 1))
    validate_probability(values, "weather")
    return values


def contract_winner(label: float, contracts: list[dict[str, Any]]) -> int:
    if not math.isfinite(label) or abs(label - round(label)) > 1e-8:
        raise MarketScoringError(f"ACIS proxy label is not an integer settlement value: {label}")
    value = int(round(label))
    matches = []
    for index, contract in enumerate(contracts):
        if contract["kind"] == "less":
            match = value < contract["cap"]
        elif contract["kind"] == "between":
            match = contract["floor"] <= value <= contract["cap"]
        else:
            match = value > contract["floor"]
        if match:
            matches.append(index)
    if len(matches) != 1:
        raise MarketScoringError(f"ACIS proxy label maps to {len(matches)} brackets")
    return matches[0]


def rps(probabilities: list[float], winner: int) -> float:
    if winner not in range(6):
        raise MarketScoringError("winner index is outside the six-contract ladder")
    cumulative = 0.0
    score = 0.0
    for index in range(5):
        cumulative += probabilities[index]
        score += (cumulative - float(winner <= index)) ** 2
    return score / 5.0


def brier(probability: float, event: bool) -> float:
    return (probability - float(event)) ** 2


def serialize_probabilities(values: list[float]) -> str:
    return "|".join(format(value, ".17g") for value in values)


def make_calendars(config: dict[str, Any]) -> list[list[str]]:
    calendars = []
    for fold in config["folds"]:
        start, end = map(date.fromisoformat, fold["test_dates"])
        days = []
        while start <= end:
            days.append(start.isoformat())
            start += timedelta(days=1)
        if len(days) != 30:
            raise MarketScoringError(f"fold {fold['fold_id']} is not a 30-day test block")
        calendars.append(days)
    return calendars


def metric_daily(rows: list[dict[str, Any]]) -> dict[str, dict[str, dict[str, float]]]:
    grouped: dict[str, dict[str, dict[str, list[float]]]] = {
        metric: defaultdict(lambda: defaultdict(list))
        for metric in (
            "c1_rps", "pooled_rps", "market_rps", "pooled_minus_c1_rps", "pooled_minus_market_rps",
            "pooled_minus_c1_lower_open_brier", "pooled_minus_c1_upper_open_brier",
        )
    }
    for row in rows:
        station, day = row["station"], row["event_local_date"]
        for metric, field in (
            ("c1_rps", "synchronized_c1_rps"),
            ("pooled_rps", "pooled_rps"),
            ("market_rps", "market_midpoint_rps"),
            ("pooled_minus_c1_rps", "pooled_minus_c1_rps"),
            ("pooled_minus_market_rps", "pooled_minus_market_rps"),
            ("pooled_minus_c1_lower_open_brier", "pooled_minus_c1_lower_open_brier"),
            ("pooled_minus_c1_upper_open_brier", "pooled_minus_c1_upper_open_brier"),
        ):
            grouped[metric][station][day].append(float(row[field]))
    return {
        metric: {
            station: {day: float(np.mean(values)) for day, values in by_day.items()}
            for station, by_day in by_station.items()
        }
        for metric, by_station in grouped.items()
    }


def equal_station_date(daily: dict[str, dict[str, float]]) -> float:
    station_values = []
    for station in STATIONS:
        dates = daily.get(station, {})
        if not dates:
            raise MarketScoringError(f"station has no quote-available paired station-dates: {station}")
        station_values.append(float(np.mean(list(dates.values()))))
    return float(np.mean(station_values))


def bootstrap_intervals(
    daily: dict[str, dict[str, dict[str, float]]], calendars: list[list[str]]
) -> dict[str, list[float]]:
    date_lookup = [{day: index for index, day in enumerate(days)} for days in calendars]
    values = {
        metric: np.full((len(calendars), len(STATIONS), 30), np.nan, dtype=float)
        for metric in daily
    }
    for metric, by_station in daily.items():
        for station, by_date in by_station.items():
            station_position = STATIONS.index(station)
            for day, score in by_date.items():
                found = False
                for fold_index, lookup in enumerate(date_lookup):
                    index = lookup.get(day)
                    if index is not None:
                        values[metric][fold_index, station_position, index] = score
                        found = True
                        break
                if not found:
                    raise MarketScoringError(f"scored event date is outside locked folds: {day}")

    rng = np.random.default_rng(BOOTSTRAP_SEED)
    draws = {metric: np.empty(BOOTSTRAP_REPLICATES, dtype=float) for metric in daily}
    for replicate in range(BOOTSTRAP_REPLICATES):
        sampled = [rng.integers(0, 30, size=30) for _ in calendars]
        per_metric_station: dict[str, list[float]] = {metric: [] for metric in daily}
        for metric, matrix in values.items():
            for station_position in range(len(STATIONS)):
                pieces = [matrix[fold_index, station_position, indices] for fold_index, indices in enumerate(sampled)]
                selected = np.concatenate(pieces)
                selected = selected[np.isfinite(selected)]
                if not len(selected):
                    raise MarketScoringError("frozen bootstrap produced an empty station sample")
                per_metric_station[metric].append(float(np.mean(selected)))
        for metric in daily:
            draws[metric][replicate] = float(np.mean(per_metric_station[metric]))
    return {metric: [float(value) for value in np.quantile(sample, [0.025, 0.975])] for metric, sample in draws.items()}


def write_rows(path: Path, rows: list[dict[str, Any]]) -> None:
    temp = path.with_name(path.name + ".tmp")
    with temp.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=MARKET_ROW_FIELDS, lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)
    os.replace(temp, path)


def load_forecasts(manifest: dict[str, Any]) -> dict[tuple[str, str, str], dict[str, Any]]:
    if raw_sha256(FORECAST_PATH) != manifest["artifacts"]["forecasts"]["sha256"]:
        raise MarketScoringError("forecast file hash differs from the locked manifest")
    forecasts: dict[tuple[str, str, str], dict[str, Any]] = {}
    digest = hashlib.sha256()
    expected_fields = (
        "station", "fold_id", "event_local_date", "decision_time_utc",
        "synchronized_c1_location_f", "synchronized_c1_scale_f", "synchronized_c1_survival",
        "pooled_location_f", "pooled_scale_f", "pooled_survival",
    )
    with gzip.open(FORECAST_PATH, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != expected_fields:
            raise MarketScoringError("forecast schema changed")
        for row in reader:
            key = (row["station"], row["event_local_date"], row["decision_time_utc"])
            if key in forecasts:
                raise MarketScoringError(f"duplicate forecast key {key}")
            digest.update(f"{key[0]}\t{key[1]}\t{key[2]}\n".encode("utf-8"))
            row["fold_id"] = int(row["fold_id"])
            row["c1_location"] = float(row["synchronized_c1_location_f"])
            row["c1_scale"] = float(row["synchronized_c1_scale_f"])
            row["pooled_location"] = float(row["pooled_location_f"])
            row["pooled_scale"] = float(row["pooled_scale_f"])
            row["c1_curve"] = decode_curve(row["synchronized_c1_survival"])
            row["pooled_curve"] = decode_curve(row["pooled_survival"])
            c1_model_curve = 1.0 / (1.0 + np.exp(-np.clip((row["c1_location"] - GRID) / row["c1_scale"], -40.0, 40.0)))
            pooled_model_curve = 1.0 / (1.0 + np.exp(-np.clip((row["pooled_location"] - GRID) / row["pooled_scale"], -40.0, 40.0)))
            if not np.allclose(row["c1_curve"], c1_model_curve, atol=5e-8, rtol=0.0):
                raise MarketScoringError("C1 serialized grid does not reconstruct from frozen location/scale")
            if not np.allclose(row["pooled_curve"], pooled_model_curve, atol=5e-8, rtol=0.0):
                raise MarketScoringError("candidate serialized grid does not reconstruct from frozen location/scale")
            if abs(row["c1_scale"] - row["pooled_scale"]) > 1e-10:
                raise MarketScoringError("candidate and synchronized C1 scales differ despite the frozen shared-scale design")
            forecasts[key] = row
    if len(forecasts) != int(manifest["out_of_fold_rows"]):
        raise MarketScoringError("forecast row count differs from its lock manifest")
    if digest.hexdigest() != manifest["out_of_fold_key_sha256"]:
        raise MarketScoringError("forecast key digest differs from its lock manifest")
    return forecasts


def load_weather_rows(
    weather_score: dict[str, Any], paired_keys: set[tuple[str, str, str]]
) -> dict[tuple[str, str, str], dict[str, Any]]:
    expected = weather_score["scored_rows_artifact"]
    if raw_sha256(WEATHER_ROWS_PATH) != expected["sha256"] or WEATHER_ROWS_PATH.stat().st_size != int(expected["bytes"]):
        raise MarketScoringError("committed weather scored-row identity mismatch")
    rows: dict[tuple[str, str, str], dict[str, Any]] = {}
    seen: set[tuple[str, str, str]] = set()
    row_count = 0
    with gzip.open(WEATHER_ROWS_PATH, "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            row_count += 1
            key = (row["station"], row["event_local_date"], row["decision_time_utc"])
            if key in seen:
                raise MarketScoringError(f"duplicate weather score key {key}")
            seen.add(key)
            if key in paired_keys:
                rows[key] = row
    if row_count != int(weather_score["decisions"]):
        raise MarketScoringError("weather scored-row count differs from its summary")
    if set(rows) != paired_keys:
        raise MarketScoringError("paired market keys do not all have committed weather outcomes")
    return rows


def load_market_rows(
    market_path: Path,
    forecasts: dict[tuple[str, str, str], dict[str, Any]],
    preflight: dict[str, Any],
) -> dict[tuple[str, str, str], dict[str, str]]:
    paired: dict[tuple[str, str, str], dict[str, str]] = {}
    all_keys: set[tuple[str, str, str]] = set()
    with gzip.open(market_path, "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            key = (row["station"], row["event_local_date"], row["decision_time_utc"])
            if key in all_keys:
                raise MarketScoringError(f"duplicate corrected market key {key}")
            all_keys.add(key)
            if key in forecasts:
                paired[key] = row
    if len(all_keys) != int(preflight["quote_panel_keys"]):
        raise MarketScoringError("market source key count differs from its preflight identity")
    if len(paired) != int(preflight["quote_available_paired_keys"]):
        raise MarketScoringError("quote-available exact-key intersection differs from preflight")
    if paired_key_digest(set(paired)) != preflight["quote_available_paired_key_sha256"]:
        raise MarketScoringError("quote-available key digest differs from preflight")
    if len(all_keys - set(forecasts)) != int(preflight["quote_panel_rows_without_forecast"]):
        raise MarketScoringError("market rows without candidate forecasts differ from preflight")
    return paired


def run() -> dict[str, Any]:
    if OUTPUT_DIR.exists():
        raise MarketScoringError(f"refusing to overwrite market score artifacts: {OUTPUT_DIR}")
    config = json.loads((EXPERIMENT_DIR / "config.json").read_text(encoding="utf-8"))
    forecast_manifest = json.loads(FORECAST_MANIFEST_PATH.read_text(encoding="utf-8"))
    weather_score = json.loads(WEATHER_SCORE_PATH.read_text(encoding="utf-8"))
    preflight = json.loads(MARKET_PREFLIGHT_PATH.read_text(encoding="utf-8"))
    benchmark = json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))
    if forecast_manifest.get("status") != "FORECASTS_LOCKED_NO_TEST_SCORE":
        raise MarketScoringError("forecast manifest is not the locked no-score release")
    if weather_score.get("status") != "WEATHER_SCORED_MARKET_NOT_EVALUATED":
        raise MarketScoringError("weather-only score is missing or has been altered")
    if weather_score.get("market_data_read") is not False or weather_score.get("market_score_emitted") is not False:
        raise MarketScoringError("weather score crossed the market separation gate")
    if preflight.get("status") != "MARKET_INPUTS_BOUND_NO_CANDIDATE_SCORE" or preflight.get("candidate_score_emitted") is not False:
        raise MarketScoringError("market input set was not frozen before candidate market scoring")
    if preflight.get("outcome_columns_read") is not False or preflight.get("market_data_read") is not True:
        raise MarketScoringError("market preflight does not have the expected information boundary")
    if raw_sha256(BENCHMARK_PATH) != preflight["accepted_benchmark_sha256"]:
        raise MarketScoringError("accepted benchmark manifest identity mismatch")
    if benchmark["source_row_artifact_sha256"] != preflight["market_source_artifact_sha256"]:
        raise MarketScoringError("market source is not the accepted corrected benchmark artifact")
    if raw_sha256(FORECAST_MANIFEST_PATH) != preflight["forecast_manifest_sha256"]:
        raise MarketScoringError("locked forecast manifest changed after market preflight")
    if raw_sha256(WEATHER_SCORE_PATH) != preflight["weather_score_sha256"]:
        raise MarketScoringError("weather score changed after market preflight")
    if raw_sha256(FORECAST_PATH) != preflight["forecast_file_sha256"]:
        raise MarketScoringError("forecast file changed after market preflight")
    if int(preflight["bootstrap_coverage_simulation"]["draws_with_any_empty_station"]) != 0:
        raise MarketScoringError("frozen market bootstrap has a station-empty coverage draw")

    market_path = REPO_ROOT / preflight["market_source_local_path"]
    if raw_sha256(market_path) != preflight["market_source_artifact_sha256"]:
        raise MarketScoringError("audited market source row artifact changed after preflight")
    forecasts = load_forecasts(forecast_manifest)
    market_rows = load_market_rows(market_path, forecasts, preflight)
    paired_keys = set(market_rows)
    weather_rows = load_weather_rows(weather_score, paired_keys)

    calendars = make_calendars(config)
    day_to_fold = {
        day: int(config["folds"][index]["fold_id"])
        for index, days in enumerate(calendars)
        for day in days
    }
    score_rows: list[dict[str, Any]] = []
    station_counts: dict[str, int] = defaultdict(int)
    label_winner_matches = 0
    source_market_rps_matches = 0
    for key, market_row in market_rows.items():
            if key not in weather_rows:
                raise MarketScoringError("market key has no committed weather outcome score")
            forecast = forecasts[key]
            weather_row = weather_rows[key]
            label = float(weather_row["label_max_temp_f"])
            contracts = parse_contracts(market_row)
            winner = contract_winner(label, contracts)
            source_winner = int(market_row["winner_index"])
            if winner != source_winner:
                raise MarketScoringError(f"ACIS proxy bracket differs from audited market outcome for {key}")
            label_winner_matches += 1

            c1_probability = bracket_probabilities(forecast["c1_location"], forecast["c1_scale"], contracts)
            pooled_probability = bracket_probabilities(forecast["pooled_location"], forecast["pooled_scale"], contracts)
            market_probability = parse_market_probability(market_row["market_probabilities"])
            c1_rps = rps(c1_probability, winner)
            pooled_rps = rps(pooled_probability, winner)
            market_rps = rps(market_probability, winner)
            source_market_rps_matches += int(abs(market_rps - float(market_row["market_rps"])) <= 2e-10)
            if abs(market_rps - float(market_row["market_rps"])) > 2e-10:
                raise MarketScoringError(f"accepted market RPS does not reconstruct for {key}")

            lower_event = winner == 0
            upper_event = winner == 5
            c1_lower = brier(c1_probability[0], lower_event)
            pooled_lower = brier(pooled_probability[0], lower_event)
            c1_upper = brier(c1_probability[-1], upper_event)
            pooled_upper = brier(pooled_probability[-1], upper_event)
            fold_id = day_to_fold.get(key[1])
            if fold_id is None or fold_id != forecast["fold_id"]:
                raise MarketScoringError(f"market key is outside the locked forecast fold: {key}")
            station_counts[key[0]] += 1
            score_rows.append({
                "station": key[0],
                "fold_id": fold_id,
                "event_local_date": key[1],
                "decision_time_utc": key[2],
                "label_max_temp_f": f"{label:.6f}",
                "winner_index": winner,
                "synchronized_c1_probabilities": serialize_probabilities(c1_probability),
                "pooled_probabilities": serialize_probabilities(pooled_probability),
                "market_midpoint_probabilities": serialize_probabilities(market_probability),
                "synchronized_c1_rps": f"{c1_rps:.12f}",
                "pooled_rps": f"{pooled_rps:.12f}",
                "market_midpoint_rps": f"{market_rps:.12f}",
                "pooled_minus_c1_rps": f"{pooled_rps-c1_rps:.12f}",
                "pooled_minus_market_rps": f"{pooled_rps-market_rps:.12f}",
                "synchronized_c1_lower_open_brier": f"{c1_lower:.12f}",
                "pooled_lower_open_brier": f"{pooled_lower:.12f}",
                "pooled_minus_c1_lower_open_brier": f"{pooled_lower-c1_lower:.12f}",
                "synchronized_c1_upper_open_brier": f"{c1_upper:.12f}",
                "pooled_upper_open_brier": f"{pooled_upper:.12f}",
                "pooled_minus_c1_upper_open_brier": f"{pooled_upper-c1_upper:.12f}",
            })

    expected_shared_count = int(preflight["quote_available_paired_keys"])
    if len(paired_keys) != expected_shared_count or paired_key_digest(paired_keys) != preflight["quote_available_paired_key_sha256"]:
        raise MarketScoringError("scored paired market keys differ from the preflight lock")
    if label_winner_matches != expected_shared_count or source_market_rps_matches != expected_shared_count:
        raise MarketScoringError("ACIS label/outcome or midpoint-RPS reconstruction was incomplete")

    daily = metric_daily(score_rows)
    primary_delta = equal_station_date(daily["pooled_minus_market_rps"])
    c1_delta = equal_station_date(daily["pooled_minus_c1_rps"])
    lower_delta = equal_station_date(daily["pooled_minus_c1_lower_open_brier"])
    upper_delta = equal_station_date(daily["pooled_minus_c1_upper_open_brier"])
    intervals = bootstrap_intervals(
        {
            "pooled_minus_market_rps": daily["pooled_minus_market_rps"],
            "pooled_minus_c1_rps": daily["pooled_minus_c1_rps"],
            "pooled_minus_c1_lower_open_brier": daily["pooled_minus_c1_lower_open_brier"],
            "pooled_minus_c1_upper_open_brier": daily["pooled_minus_c1_upper_open_brier"],
        },
        calendars,
    )

    station_metrics: dict[str, Any] = {}
    for station in STATIONS:
        station_metrics[station] = {
            "decisions": station_counts[station],
            "station_dates": len(daily["pooled_rps"][station]),
            "synchronized_c1_equal_date_rps": float(np.mean(list(daily["c1_rps"][station].values()))),
            "pooled_equal_date_rps": float(np.mean(list(daily["pooled_rps"][station].values()))),
            "market_midpoint_equal_date_rps": float(np.mean(list(daily["market_rps"][station].values()))),
            "pooled_minus_c1_equal_date_rps": float(np.mean(list(daily["pooled_minus_c1_rps"][station].values()))),
            "pooled_minus_market_equal_date_rps": float(np.mean(list(daily["pooled_minus_market_rps"][station].values()))),
            "pooled_minus_c1_lower_open_brier": float(np.mean(list(daily["pooled_minus_c1_lower_open_brier"][station].values()))),
            "pooled_minus_c1_upper_open_brier": float(np.mean(list(daily["pooled_minus_c1_upper_open_brier"][station].values()))),
        }

    fold_metrics: dict[str, Any] = {}
    for fold in config["folds"]:
        fold_id = int(fold["fold_id"])
        start, end = map(date.fromisoformat, fold["test_dates"])
        fold_days = set()
        while start <= end:
            fold_days.add(start.isoformat())
            start += timedelta(days=1)
        fold_metrics[str(fold_id)] = {
            "decisions": sum(1 for row in score_rows if int(row["fold_id"]) == fold_id),
            "stations": {
                station: {
                    "station_dates": sum(day in fold_days for day in daily["pooled_rps"][station]),
                    "pooled_minus_c1_equal_date_rps": _fold_station_mean(daily["pooled_minus_c1_rps"][station], fold_days),
                    "pooled_minus_market_equal_date_rps": _fold_station_mean(daily["pooled_minus_market_rps"][station], fold_days),
                }
                for station in STATIONS
            },
        }

    weather_gate_pass = bool(weather_score["weather_gate_pass"])
    station_guardrails_pass = bool(weather_score["station_guardrails_pass"])
    tail_gate_pass = bool(lower_delta <= 0.005 and upper_delta <= 0.005)
    market_gate_pass = bool(primary_delta < 0.0 and intervals["pooled_minus_market_rps"][1] < 0.0)
    if not weather_gate_pass or not station_guardrails_pass:
        verdict = "REJECTED_WEATHER_STATION_SAFETY_GATE"
    elif not tail_gate_pass:
        verdict = "REJECTED_TAIL_BRIER_GATE"
    elif not market_gate_pass:
        verdict = "REJECTED_MARKET_MIDPOINT_RPS_GATE"
    else:
        verdict = "ALL_PREDECLARED_EVALUATION_GATES_PASS_NO_PROMOTION"

    result = {
        "schema_version": 1,
        "experiment_id": EXPERIMENT,
        "status": "MARKET_SCORED_NO_TRADE_DECISIONS",
        "verdict": verdict,
        "forecast_manifest_sha256": raw_sha256(FORECAST_MANIFEST_PATH),
        "forecast_file_sha256": raw_sha256(FORECAST_PATH),
        "weather_score_sha256": raw_sha256(WEATHER_SCORE_PATH),
        "weather_scored_rows_sha256": raw_sha256(WEATHER_ROWS_PATH),
        "market_preflight_sha256": raw_sha256(MARKET_PREFLIGHT_PATH),
        "market_source_sha256": raw_sha256(market_path),
        "paired_key_sha256": paired_key_digest(paired_keys),
        "decisions": len(score_rows),
        "station_dates": len({(row["station"], row["event_local_date"]) for row in score_rows}),
        "quote_panel_keys": int(preflight["quote_panel_keys"]),
        "quote_panel_rows_without_candidate_forecast": int(preflight["quote_panel_rows_without_forecast"]),
        "paired_decisions_by_station": {station: station_counts[station] for station in STATIONS},
        "weather_label_matches_audited_market_winner": label_winner_matches,
        "market_midpoint_rps_reconstruction_matches_source": source_market_rps_matches,
        "scoring_target": "ACIS proxy label from committed weather score rows, bucketed by the exact event contract definitions",
        "market_quote_timing": "audited selected normalized BBO midpoints may complete up to 15 minutes after decision; informational future-advantaged comparator, not causal-at-decision trading evidence",
        "mapping": {
            "survival_semantics": "S(k)=P(integer settlement temperature >= k)",
            "lower_open": "1-S(c)",
            "inclusive_interior": "S(f)-S(c+1)",
            "upper_open": "S(f+1)",
            "distribution": "frozen per-row logistic location/scale; thresholds evaluated directly, including values outside the 40–110°F CRPS grid",
            "ordinal_rps": "mean of five squared cumulative-probability errors",
        },
        "primary": {
            "synchronized_c1_equal_station_date_rps": equal_station_date(daily["c1_rps"]),
            "pooled_equal_station_date_rps": equal_station_date(daily["pooled_rps"]),
            "market_midpoint_equal_station_date_rps": equal_station_date(daily["market_rps"]),
            "pooled_minus_c1_equal_station_date_rps": c1_delta,
            "pooled_minus_c1_paired_event_date_stratified_bootstrap_95pct_ci": intervals["pooled_minus_c1_rps"],
            "pooled_minus_market_equal_station_date_rps": primary_delta,
            "pooled_minus_market_paired_event_date_stratified_bootstrap_95pct_ci": intervals["pooled_minus_market_rps"],
            "market_gate_pass": market_gate_pass,
        },
        "tail_brier": {
            "pooled_minus_c1_lower_open_brier": lower_delta,
            "pooled_minus_c1_lower_open_brier_95pct_ci": intervals["pooled_minus_c1_lower_open_brier"],
            "pooled_minus_c1_upper_open_brier": upper_delta,
            "pooled_minus_c1_upper_open_brier_95pct_ci": intervals["pooled_minus_c1_upper_open_brier"],
            "maximum_allowed_candidate_minus_c1": 0.005,
            "tail_gate_pass": tail_gate_pass,
        },
        "weather_gates": {
            "primary_weather_gate_pass": weather_gate_pass,
            "station_guardrails_pass": station_guardrails_pass,
            "station_guardrails": weather_score["station_guardrails"],
        },
        "stations": station_metrics,
        "folds": fold_metrics,
        "bootstrap": {
            "resamples": BOOTSTRAP_REPLICATES,
            "seed": BOOTSTRAP_SEED,
            "sampling": "30 calendar dates with replacement within each of five frozen test blocks; same dates across stations, both forecast arms, and market",
            "empty_station_draws": 0,
        },
        "source_identity": {
            "market_branch": preflight["market_source_branch"],
            "market_artifact_commit": preflight["market_source_artifact_commit"],
            "market_mapping_fix_commit": preflight["market_source_mapping_fix_commit"],
            "market_artifact_path_in_source_branch": preflight["market_source_artifact_path_in_source_branch"],
            "market_artifact_sha256": preflight["market_source_artifact_sha256"],
            "market_artifact_bytes": int(preflight["market_source_artifact_bytes"]),
        },
        "market_data_read": True,
        "trade_decisions_emitted": False,
        "execution_or_profitability_claim": False,
    }

    OUTPUT_DIR.mkdir(parents=True, exist_ok=False)
    write_rows(SCORED_ROWS_PATH, score_rows)
    result["scored_rows_artifact"] = {
        "path": SCORED_ROWS_PATH.name,
        "bytes": SCORED_ROWS_PATH.stat().st_size,
        "sha256": raw_sha256(SCORED_ROWS_PATH),
    }
    result["scorer_sha256"] = raw_sha256(Path(__file__))
    SCORE_PATH.write_bytes(canonical_json(result))
    return result


def _fold_station_mean(values: dict[str, float], fold_days: set[str]) -> float | None:
    selected = [value for day, value in values.items() if day in fold_days]
    return None if not selected else float(np.mean(selected))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    print(json.dumps(run(), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
