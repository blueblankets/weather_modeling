"""Bind the accepted corrected Kalshi midpoint panel before market scoring.

This preflight reads forecast keys, quote timestamps, market vectors, and
contract definitions. It does not read labels or calculate candidate scores.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import os
from collections import Counter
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
CONFIG_PATH = EXPERIMENT_DIR / "config.json"
BENCHMARK_PATH = ROOT / "reports/research/weather_vs_kalshi_authoritative_benchmark_v1/BENCHMARK.json"
DEFAULT_MARKET_ROWS = (
    REPO_ROOT
    / ".weather-vs-kalshi-root-cause-audit-v1"
    / "reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz"
)
OUTPUT_PATH = EXPERIMENT_DIR / "MARKET_PREFLIGHT.json"
GRID_MIN = 40
GRID_MAX = 110
STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
EXPECTED_MARKET_SHA256 = "0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77"
EXPECTED_MARKET_BYTES = 16518194


class PreflightError(RuntimeError):
    """Raised when the frozen quote panel cannot be safely joined."""


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def key_digest(keys: set[tuple[str, str, str]]) -> str:
    digest = hashlib.sha256()
    for station, event_date, decision in sorted(keys):
        digest.update(f"{station}\t{event_date}\t{decision}\n".encode("utf-8"))
    return digest.hexdigest()


def parse_ints(value: str) -> list[int | None]:
    return [None if item == "" else int(item) for item in value.split("|")]


def validate_contracts(row: dict[str, str]) -> list[int]:
    kinds = row["contract_strike_types"].split("|")
    floors = parse_ints(row["contract_floor_strikes"])
    caps = parse_ints(row["contract_cap_strikes"])
    tickers = row["contract_tickers"].split("|")
    if not (len(kinds) == len(floors) == len(caps) == len(tickers) == 6):
        raise PreflightError("market row does not define exactly six contracts")
    if kinds != ["less", "between", "between", "between", "between", "greater"]:
        raise PreflightError("contract strike types differ from the accepted six-bracket schema")
    if floors[0] is not None or caps[0] is None or floors[-1] is None or caps[-1] is not None:
        raise PreflightError("lower/upper open-tail strike shape is invalid")
    previous_cap = caps[0]
    thresholds = [caps[0]]
    for index in range(1, 5):
        floor, cap = floors[index], caps[index]
        if floor is None or cap is None or cap != floor + 1:
            raise PreflightError("interior bracket is not two consecutive integer outcomes")
        expected_floor = previous_cap if index == 1 else previous_cap + 1
        if floor != expected_floor:
            raise PreflightError("interior contracts are not contiguous")
        thresholds.extend((floor, cap + 1))
        previous_cap = cap
    if floors[-1] != previous_cap:
        raise PreflightError("upper-tail boundary is invalid")
    thresholds.append(floors[-1] + 1)
    return thresholds


def validate_market_vector(value: str) -> None:
    probabilities = [float(item) for item in value.split("|")]
    if len(probabilities) != 6 or not all(math.isfinite(p) and 0.0 <= p <= 1.0 for p in probabilities):
        raise PreflightError("normalized midpoint row has invalid probabilities")
    if abs(sum(probabilities) - 1.0) > 1e-10:
        raise PreflightError("normalized midpoint probabilities do not sum to one")


def run(market_rows_path: Path) -> dict[str, Any]:
    if OUTPUT_PATH.exists():
        raise PreflightError(f"refusing to overwrite {OUTPUT_PATH}")
    if not FORECAST_PATH.is_file() or not FORECAST_MANIFEST_PATH.is_file():
        raise PreflightError("locked forecasts are missing")
    forecast_manifest = json.loads(FORECAST_MANIFEST_PATH.read_text(encoding="utf-8"))
    weather_score = json.loads(WEATHER_SCORE_PATH.read_text(encoding="utf-8"))
    benchmark = json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    if forecast_manifest.get("status") != "FORECASTS_LOCKED_NO_TEST_SCORE":
        raise PreflightError("forecast artifact is not the frozen no-score release")
    if weather_score.get("status") != "WEATHER_SCORED_MARKET_NOT_EVALUATED":
        raise PreflightError("weather score must be committed before this market preflight")
    if weather_score.get("market_data_read") is not False or weather_score.get("market_score_emitted") is not False:
        raise PreflightError("weather score artifact violates score separation")
    if benchmark.get("mapping", {}).get("survival_semantics") != "S(k)=P(integer settlement temperature >= k)":
        raise PreflightError("accepted benchmark mapping contract changed")
    if benchmark.get("source_row_artifact_sha256") != EXPECTED_MARKET_SHA256:
        raise PreflightError("benchmark source-row hash differs from registered corrected artifact")
    if sha256(FORECAST_PATH) != forecast_manifest["artifacts"]["forecasts"]["sha256"]:
        raise PreflightError("locked forecast file hash mismatch")
    if sha256(market_rows_path) != EXPECTED_MARKET_SHA256:
        raise PreflightError("corrected market source rows fail their registered hash")
    if EXPECTED_MARKET_BYTES and market_rows_path.stat().st_size != EXPECTED_MARKET_BYTES:
        raise PreflightError("corrected market source rows fail their registered byte size")

    forecast_keys: set[tuple[str, str, str]] = set()
    with gzip.open(FORECAST_PATH, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or tuple(reader.fieldnames[:3]) != ("station", "fold_id", "event_local_date"):
            raise PreflightError("forecast key schema changed")
        if "decision_time_utc" not in reader.fieldnames:
            raise PreflightError("forecast decision timestamp is missing")
        for row in reader:
            key = (row["station"], row["event_local_date"], row["decision_time_utc"])
            if key in forecast_keys:
                raise PreflightError(f"duplicate forecast key {key}")
            forecast_keys.add(key)
    if len(forecast_keys) != int(forecast_manifest["out_of_fold_rows"]):
        raise PreflightError("forecast key count differs from its lock manifest")

    market_keys: set[tuple[str, str, str]] = set()
    completion_delays: list[int] = []
    quote_epochs_checked = 0
    market_counts = Counter()
    matched_counts = Counter()
    matched_dates: dict[str, set[str]] = {station: set() for station in STATIONS}
    boundary_values: set[int] = set()
    rows_with_out_of_grid_boundaries = 0
    with gzip.open(market_rows_path, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        required = {
            "station", "event_local_date", "decision_time_utc", "decision_epoch",
            "market_completion_epoch", "selected_quote_epochs", "market_probabilities",
            "contract_tickers", "contract_strike_types", "contract_floor_strikes", "contract_cap_strikes",
        }
        if not required.issubset(set(reader.fieldnames or [])):
            raise PreflightError("corrected market source schema is incomplete")
        for row in reader:
            key = (row["station"], row["event_local_date"], row["decision_time_utc"])
            if row["station"] not in STATIONS or key in market_keys:
                raise PreflightError(f"invalid station or duplicate market key {key}")
            market_keys.add(key)
            market_counts[row["station"]] += 1
            boundaries = validate_contracts(row)
            boundary_values.update(boundaries)
            rows_with_out_of_grid_boundaries += int(any(k < GRID_MIN or k > GRID_MAX for k in boundaries))
            validate_market_vector(row["market_probabilities"])
            decision_epoch = int(row["decision_epoch"])
            completion_epoch = int(row["market_completion_epoch"])
            epochs = [int(item) for item in row["selected_quote_epochs"].split("|")]
            if len(epochs) != 6 or max(epochs) != completion_epoch:
                raise PreflightError("quote completion identity is inconsistent")
            if min(epochs) < decision_epoch or max(epochs) - decision_epoch > 900:
                raise PreflightError("a selected quote is outside the accepted 0–15 minute forward window")
            completion_delays.append(completion_epoch - decision_epoch)
            quote_epochs_checked += len(epochs)
            if key in forecast_keys:
                matched_counts[row["station"]] += 1
                matched_dates[row["station"]].add(row["event_local_date"])

    expected_population = benchmark["population"]
    if len(market_keys) != int(expected_population["decisions"]):
        raise PreflightError("corrected market key count differs from the accepted benchmark")
    if len(market_counts) != int(expected_population["stations"]) or sum(bool(market_counts[s]) for s in STATIONS) != len(STATIONS):
        raise PreflightError("corrected market panel does not cover all registered stations")
    shared = market_keys & forecast_keys
    if len(shared) != sum(matched_counts.values()):
        raise PreflightError("paired-key accounting mismatch")
    if not shared:
        raise PreflightError("no eligible quote-available market rows match locked forecasts")

    calendars: list[list[str]] = []
    for fold in config["folds"]:
        start, end = map(date.fromisoformat, fold["test_dates"])
        days = []
        while start <= end:
            days.append(start.isoformat())
            start += timedelta(days=1)
        if len(days) != 30:
            raise PreflightError("market bootstrap fold does not contain 30 calendar dates")
        calendars.append(days)
    date_folds = {day: index for index, days in enumerate(calendars) for day in days}
    matched_dates_by_fold: dict[str, list[set[str]]] = {
        station: [set() for _ in calendars] for station in STATIONS
    }
    for station, event_date, _ in shared:
        if event_date not in date_folds:
            raise PreflightError(f"paired quote key falls outside the frozen test blocks: {event_date}")
        matched_dates_by_fold[station][date_folds[event_date]].add(event_date)

    rng = np.random.default_rng(20261028)
    invalid_bootstrap_draws = 0
    for _ in range(10_000):
        sampled = [rng.integers(0, 30, size=30) for _ in calendars]
        station_empty = False
        for station in STATIONS:
            present = any(
                any(calendars[fold_index][day_index] in matched_dates_by_fold[station][fold_index] for day_index in indices)
                for fold_index, indices in enumerate(sampled)
            )
            if not present:
                station_empty = True
                break
        invalid_bootstrap_draws += int(station_empty)
    by_station = {
        station: {
            "quote_panel_rows": int(market_counts[station]),
            "forecast_matched_rows": int(matched_counts[station]),
            "quote_only_rows": int(market_counts[station] - matched_counts[station]),
        }
        for station in STATIONS
    }
    station_date_keys = {(station, day) for station, day, _ in shared}
    result = {
        "schema_version": 1,
        "experiment_id": EXPERIMENT,
        "status": "MARKET_INPUTS_BOUND_NO_CANDIDATE_SCORE",
        "forecast_file_sha256": sha256(FORECAST_PATH),
        "forecast_manifest_sha256": sha256(FORECAST_MANIFEST_PATH),
        "weather_score_sha256": sha256(WEATHER_SCORE_PATH),
        "accepted_benchmark_path": BENCHMARK_PATH.relative_to(ROOT).as_posix(),
        "accepted_benchmark_sha256": sha256(BENCHMARK_PATH),
        "market_source_branch": "codex/weather-vs-kalshi-root-cause-audit-v1",
        "market_source_artifact_commit": "488f5e7f659a839a9dff00ae8e1d92ce44128b87",
        "market_source_mapping_fix_commit": "792759098c80caa6df2a959313e7c8d5c63fa64e",
        "market_source_artifact_path_in_source_branch": "reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz",
        "market_source_local_path": market_rows_path.relative_to(REPO_ROOT).as_posix(),
        "market_source_artifact_sha256": sha256(market_rows_path),
        "market_source_artifact_bytes": market_rows_path.stat().st_size,
        "forecast_keys": len(forecast_keys),
        "quote_panel_keys": len(market_keys),
        "quote_available_paired_keys": len(shared),
        "quote_panel_rows_without_forecast": len(market_keys - forecast_keys),
        "forecast_keys_without_quote_panel": len(forecast_keys - market_keys),
        "quote_available_paired_station_dates": len(station_date_keys),
        "quote_available_paired_key_sha256": key_digest(shared),
        "quote_available_paired_decisions_by_station": {station: int(matched_counts[station]) for station in STATIONS},
        "quote_available_paired_station_dates_by_station": {station: len(matched_dates[station]) for station in STATIONS},
        "quote_available_paired_station_dates_by_fold": {
            str(index + 1): {station: len(matched_dates_by_fold[station][index]) for station in STATIONS}
            for index in range(len(calendars))
        },
        "bootstrap_coverage_simulation": {
            "resamples": 10_000,
            "seed": 20261028,
            "draws_with_any_empty_station": invalid_bootstrap_draws,
        },
        "by_station": by_station,
        "selected_quote_epochs_checked": quote_epochs_checked,
        "completion_delay_seconds_min": min(completion_delays),
        "completion_delay_seconds_max": max(completion_delays),
        "contract_definitions_checked": len(market_keys),
        "all_six_normalized_midpoint_vectors_valid": True,
        "contract_threshold_min_f": min(boundary_values),
        "contract_threshold_max_f": max(boundary_values),
        "distinct_contract_thresholds_outside_40_110f_crps_grid": sorted(k for k in boundary_values if k < GRID_MIN or k > GRID_MAX),
        "quote_rows_with_contract_boundaries_outside_40_110f_crps_grid": rows_with_out_of_grid_boundaries,
        "bracket_mapping_uses_frozen_parametric_logistic_at_contract_thresholds": True,
        "quote_rule": "reuse audited corrected normalized BBO midpoints; every selected contract quote is between decision time and 15 minutes after it",
        "key_rule": "exact (station, event_local_date, decision_time_utc) intersection; no nearest-key rematching or quote imputation",
        "mapping_rule": "lower 1-S(c); inclusive interior S(f)-S(c+1); upper S(f+1)",
        "outcome_columns_read": False,
        "candidate_score_emitted": False,
        "market_data_read": True,
    }
    tmp = OUTPUT_PATH.with_name(OUTPUT_PATH.name + ".tmp")
    tmp.write_bytes((json.dumps(result, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8"))
    os.replace(tmp, OUTPUT_PATH)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--market-rows", type=Path, default=DEFAULT_MARKET_ROWS)
    args = parser.parse_args()
    print(json.dumps(run(args.market_rows.resolve()), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
