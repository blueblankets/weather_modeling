"""Sealed broad LAV-versus-Kalshi recovered-candle benchmark V2.

The protocol is frozen in lav_vs_kalshi_benchmark_v2/PREDECLARATION.md at
commit 3fafa09. This script reads only the declared immutable inputs, fits
nothing, and treats the future-completed candle ladder as informational rather
than executable evidence.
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
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from statistics import mean
from typing import Any, Iterable
from zoneinfo import ZoneInfo

import numpy as np


AUDIT_ID = "lav_vs_kalshi_benchmark_v2"
REPORT_DIR = Path("reports/research/lav_vs_kalshi_benchmark_v2")
WEATHER_PATH = Path("reports/research/lav_native_feature_integration_v1/predictions.csv.gz")
EXPECTED_WEATHER_SHA256 = "d73e8c7b0b9a6d1706be86ff97e7daf7c6468f2284a807238ea6b50d8acab053"
EXPECTED_INVENTORY_SHA256 = "3367432127fb8969b60f068b633bee4284683d2d653cfacdc84902ef98361363"
LAGS = (30, 45, 60)
PRIMARY_CAP_SECONDS = 15 * 60
EXPANDED_CAP_SECONDS = 60 * 60
BOOTSTRAP_SEED = 20260911
BOOTSTRAP_REPLICATES = 20_000
MIN_STATION_DATES = 500
STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
FILES = {
    "KATL": ("KXHIGHTATL_1min_2026.csv", "ea63513f715e23c0782407d362d1d4d2517fff992dd6703bd8af99d9278d518d"),
    "KAUS": ("KXHIGHAUS_1min_2026.csv", "67a2347856ce62308ab86cf5560ffe0a88ead582aac2bc1fc762f61687ee02c0"),
    "KBOS": ("KXHIGHTBOS_1min_2026.csv", "8c8c6196015a3df0bcc754fa5a286ba3ffc984cd6c4b7756ae1d0ae7c17d1166"),
    "KDEN": ("KXHIGHDEN_1min_2026.csv", "826eca15d1e5f1334600e1251bd68620c435cb41489e09330e5251f33143796f"),
    "KLAX": ("KXHIGHLAX_1min_2026.csv", "63fc7a0d9bb0fe174884c1e18a44ebe0a63ce73939f7f653c6289cf65b8fdcd7"),
    "KMSY": ("KXHIGHTNOLA_1min_2026.csv", "4f2b7d8e620f60dbaf9d23915fb109c247a906cc07d2f37055303a3186a24841"),
    "KPHX": ("KXHIGHTPHX_1min_2026.csv", "e918d05cfca8fb3ba0ae560a27bff6e5d4196be41ce83d8544909befaa078d2c"),
    "KSEA": ("KXHIGHTSEA_1min_2026.csv", "d2ebcaceb7a71f17717b12f7b40607f3e74b7b0e3faf5a74efa3661b52e235bb"),
}
TIMEZONES = {
    "KATL": "America/New_York", "KAUS": "America/Chicago",
    "KBOS": "America/New_York", "KDEN": "America/Denver",
    "KLAX": "America/Los_Angeles", "KMSY": "America/Chicago",
    "KPHX": "America/Phoenix", "KSEA": "America/Los_Angeles",
}
HEADER = [
    "city", "nws_station", "series_ticker", "event_date", "event_ticker",
    "bracket_ticker", "strike_type", "floor_strike", "cap_strike",
    "candle_ts_utc", "end_period_ts", "yes_bid_open", "yes_bid_high",
    "yes_bid_low", "yes_bid_close", "yes_ask_open", "yes_ask_high",
    "yes_ask_low", "yes_ask_close", "midpoint", "trade_open", "trade_high",
    "trade_low", "trade_close", "trade_volume", "actual_temp", "result",
]
METRIC_NAMES = (
    "rps", "brier", "log_loss", "correct_bracket", "winning_probability",
    "max_probability", "entropy",
)


class BenchmarkError(RuntimeError):
    """Fail-closed validation error."""


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def require_hash(path: Path, expected: str) -> None:
    actual = sha256(path)
    if actual != expected:
        raise BenchmarkError(f"hash mismatch for {path}: {actual} != {expected}")


def stable_sigmoid(value: float) -> float:
    if value >= 0:
        z = math.exp(-value)
        return 1.0 / (1.0 + z)
    z = math.exp(value)
    return z / (1.0 + z)


def validate_contracts(definitions: dict[str, tuple[str, str, str]]) -> list[dict[str, Any]]:
    if len(definitions) != 6:
        raise BenchmarkError(f"expected six contracts, got {len(definitions)}")
    less = []
    between = []
    greater = []
    for ticker, (kind, floor_raw, cap_raw) in definitions.items():
        if kind == "less" and not floor_raw and cap_raw:
            less.append({"ticker": ticker, "kind": kind, "floor": None, "cap": int(float(cap_raw))})
        elif kind == "between" and floor_raw and cap_raw:
            between.append({"ticker": ticker, "kind": kind, "floor": int(float(floor_raw)), "cap": int(float(cap_raw))})
        elif kind == "greater" and floor_raw and not cap_raw:
            greater.append({"ticker": ticker, "kind": kind, "floor": int(float(floor_raw)), "cap": None})
        else:
            raise BenchmarkError(f"invalid contract definition {ticker}: {(kind, floor_raw, cap_raw)}")
    if len(less) != 1 or len(between) != 4 or len(greater) != 1:
        raise BenchmarkError("partition is not one less, four between, one greater")
    between.sort(key=lambda item: item["floor"])
    if any(item["cap"] - item["floor"] != 1 for item in between):
        raise BenchmarkError("between contract is not a two-integer-degree interval")
    if less[0]["cap"] != between[0]["floor"]:
        raise BenchmarkError("lower tail does not meet first between contract")
    for left, right in zip(between, between[1:]):
        if left["cap"] + 1 != right["floor"]:
            raise BenchmarkError("between contracts contain a gap or overlap")
    if greater[0]["floor"] != between[-1]["cap"]:
        raise BenchmarkError("upper tail does not meet last between contract")
    return less + between + greater


def weather_partition(location: float, scale: float, contracts: list[dict[str, Any]]) -> list[float]:
    if not math.isfinite(location) or not math.isfinite(scale) or scale <= 0:
        raise BenchmarkError("invalid weather location/scale")

    def survival(x: int) -> float:
        return stable_sigmoid((location - x) / scale)

    masses = []
    for contract in contracts:
        if contract["kind"] == "less":
            masses.append(1.0 - survival(contract["cap"] - 1))
        elif contract["kind"] == "between":
            masses.append(survival(contract["floor"] - 1) - survival(contract["cap"]))
        else:
            masses.append(survival(contract["floor"]))
    if any(not math.isfinite(value) or value < -1e-15 for value in masses):
        raise BenchmarkError(f"invalid weather masses: {masses}")
    masses = [max(0.0, value) for value in masses]
    total = sum(masses)
    if abs(total - 1.0) > 1e-12:
        raise BenchmarkError(f"weather partition sums to {total}")
    return [value / total for value in masses]


def normalize(values: Iterable[float]) -> tuple[list[float], float]:
    vector = list(values)
    if len(vector) != 6 or any(not math.isfinite(x) or x < 0 or x > 1 for x in vector):
        raise BenchmarkError("invalid market mass vector")
    total = sum(vector)
    if total <= 0:
        raise BenchmarkError("zero market mass")
    return [x / total for x in vector], total


def contract_contains(contract: dict[str, Any], temperature: float) -> bool:
    if contract["kind"] == "less":
        return temperature < contract["cap"]
    if contract["kind"] == "between":
        return contract["floor"] <= temperature <= contract["cap"]
    return temperature > contract["floor"]


def winner_from_temperature(value: float, contracts: list[dict[str, Any]]) -> int:
    if not math.isfinite(value) or value != round(value):
        raise BenchmarkError(f"settlement temperature is not an integer: {value}")
    winners = [index for index, contract in enumerate(contracts) if contract_contains(contract, value)]
    if len(winners) != 1:
        raise BenchmarkError(f"temperature maps to {len(winners)} contracts")
    return winners[0]


def rps(probability: list[float], winner: int) -> float:
    cumulative_probability = 0.0
    total = 0.0
    for index in range(len(probability) - 1):
        cumulative_probability += probability[index]
        cumulative_outcome = 1.0 if winner <= index else 0.0
        total += (cumulative_probability - cumulative_outcome) ** 2
    return total / (len(probability) - 1)


def vector_metrics(probability: list[float], winner: int) -> dict[str, float]:
    return {
        "rps": rps(probability, winner),
        "brier": sum((p - float(i == winner)) ** 2 for i, p in enumerate(probability)) / len(probability),
        "log_loss": -math.log(max(1e-15, min(1.0, probability[winner]))),
        "correct_bracket": float(max(range(6), key=probability.__getitem__) == winner),
        "winning_probability": probability[winner],
        "max_probability": max(probability),
        "entropy": -sum(p * math.log(p) for p in probability if p > 0),
    }


def encode(vector: list[float]) -> str:
    return "|".join(format(value, ".17g") for value in vector)


def iso_to_epoch(value: str) -> int:
    return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp())


def local_time_bin(station: str, value: str) -> str:
    local = datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(ZoneInfo(TIMEZONES[station]))
    hour = local.hour + local.minute / 60
    if hour < 8:
        return "before_08"
    if hour < 10:
        return "08_to_10"
    if hour < 12:
        return "10_to_12"
    if hour < 14:
        return "12_to_14"
    return "14_or_later"


def delay_bin(seconds: int) -> str:
    if seconds == 0:
        return "exact_0"
    if seconds <= 5 * 60:
        return "gt0_to_5"
    if seconds <= 15 * 60:
        return "gt5_to_15"
    if seconds <= 30 * 60:
        return "gt15_to_30"
    return "gt30_to_60"


def read_weather(repo: Path) -> tuple[dict[tuple[str, str], list[dict[str, str]]], Counter[int]]:
    path = repo / WEATHER_PATH
    require_hash(path, EXPECTED_WEATHER_SHA256)
    grouped: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    counts: Counter[int] = Counter()
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            station = row["station"]
            lag = int(row["availability_lag_minutes"])
            if station not in STATIONS or lag not in LAGS:
                raise BenchmarkError(f"unexpected station/lag: {station}/{lag}")
            grouped[(station, row["event_local_date"])].append(row)
            counts[lag] += 1
    if counts != Counter({30: 44367, 45: 44367, 60: 44367}):
        raise BenchmarkError(f"unexpected weather counts: {counts}")
    if len(grouped) != 840:
        raise BenchmarkError(f"expected 840 station-dates, got {len(grouped)}")
    return grouped, counts


def load_event_rows(rows: list[list[str]], station: str, date: str) -> dict[str, Any]:
    definitions: dict[str, tuple[str, str, str]] = {}
    event_tickers: set[str] = set()
    by_contract: dict[str, dict[int, tuple[tuple[str, ...], dict[str, Any]]]] = defaultdict(dict)
    for raw in rows:
        if raw[1] != station or raw[3] != date:
            raise BenchmarkError("station/date changed inside event block")
        event_tickers.add(raw[4])
        ticker = raw[5]
        definition = (raw[6], raw[7], raw[8])
        if ticker in definitions and definitions[ticker] != definition:
            raise BenchmarkError(f"contract definition conflict: {ticker}")
        definitions[ticker] = definition
        timestamp = int(raw[10])
        payload = {
            "bid": raw[14], "ask": raw[18], "actual": raw[25], "result": raw[26],
            "candle_ts_utc": raw[9],
        }
        prior = by_contract[ticker].get(timestamp)
        exact = tuple(raw)
        if prior is not None and prior[0] != exact:
            raise BenchmarkError(f"conflicting duplicate: {ticker}/{timestamp}")
        by_contract[ticker][timestamp] = (exact, payload)
    if len(event_tickers) != 1:
        raise BenchmarkError(f"event block has {len(event_tickers)} event tickers")
    contracts = validate_contracts(definitions)
    quote_lists: dict[str, dict[str, Any]] = {}
    for contract in contracts:
        ticker = contract["ticker"]
        entries = sorted((timestamp, value[1]) for timestamp, value in by_contract[ticker].items())
        quote_lists[ticker] = {
            "entries": entries,
            "timestamps": [timestamp for timestamp, _ in entries],
        }
    return {
        "event_ticker": next(iter(event_tickers)),
        "contracts": contracts,
        "quotes": quote_lists,
        "raw_rows": rows,
    }


def select_forward_state(event: dict[str, Any], decision_epoch: int, cap_seconds: int = EXPANDED_CAP_SECONDS) -> dict[str, Any] | None:
    first_times = []
    for contract in event["contracts"]:
        quote_data = event["quotes"][contract["ticker"]]
        quotes = quote_data["entries"]
        timestamps = quote_data["timestamps"]
        index = bisect.bisect_left(timestamps, decision_epoch)
        if index == len(timestamps):
            return None
        first_times.append(timestamps[index])
    completion = max(first_times)
    if completion - decision_epoch > cap_seconds:
        return None
    selected = []
    for contract in event["contracts"]:
        quote_data = event["quotes"][contract["ticker"]]
        quotes = quote_data["entries"]
        timestamps = quote_data["timestamps"]
        index = bisect.bisect_right(timestamps, completion) - 1
        timestamp, payload = quotes[index]
        if timestamp < decision_epoch:
            raise BenchmarkError("forward selector used a pre-decision quote")
        selected.append((timestamp, payload))
    return {
        "completion_epoch": completion,
        "completion_delay_seconds": completion - decision_epoch,
        "oldest_quote_age_seconds": completion - min(timestamp for timestamp, _ in selected),
        "quote_timestamp_spread_seconds": max(timestamp for timestamp, _ in selected) - min(timestamp for timestamp, _ in selected),
        "selected": selected,
    }


def validate_outcome(event: dict[str, Any]) -> tuple[float, int]:
    actual_values: set[float] = set()
    results: dict[str, set[str]] = defaultdict(set)
    for raw in event["raw_rows"]:
        if raw[25]:
            actual_values.add(float(raw[25]))
        if raw[26]:
            results[raw[5]].add(raw[26].strip().lower())
    if len(actual_values) != 1:
        raise BenchmarkError(f"expected one actual temperature, got {actual_values}")
    actual = actual_values.pop()
    if any(values - {"yes", "no"} or len(values) != 1 for values in results.values()):
        raise BenchmarkError("unstable or invalid contract result")
    winners = [i for i, contract in enumerate(event["contracts"]) if results[contract["ticker"]] == {"yes"}]
    if len(winners) != 1:
        raise BenchmarkError(f"expected one payout winner, got {winners}")
    semantic = winner_from_temperature(actual, event["contracts"])
    if winners[0] != semantic:
        raise BenchmarkError("payout winner conflicts with settlement temperature")
    return actual, winners[0]


def market_vectors(selected: list[tuple[int, dict[str, Any]]]) -> tuple[dict[str, list[float]], dict[str, float]]:
    bids = []
    asks = []
    for _, payload in selected:
        try:
            bid = float(payload["bid"])
            ask = float(payload["ask"])
        except (TypeError, ValueError) as exc:
            raise BenchmarkError("missing complete closing BBO") from exc
        if not (math.isfinite(bid) and math.isfinite(ask) and 0 <= bid <= ask <= 1):
            raise BenchmarkError(f"invalid BBO: {bid}/{ask}")
        bids.append(bid)
        asks.append(ask)
    midpoint = [(bid + ask) / 2 for bid, ask in zip(bids, asks)]
    market, midpoint_sum = normalize(midpoint)
    market_bid, bid_sum = normalize(bids)
    market_ask, ask_sum = normalize(asks)
    return (
        {"market": market, "market_bid": market_bid, "market_ask": market_ask},
        {"market_midpoint_sum": midpoint_sum, "market_bid_sum": bid_sum, "market_ask_sum": ask_sum},
    )


def evaluate_event(event: dict[str, Any], weather_rows: list[dict[str, str]]) -> tuple[list[dict[str, Any]], Counter[str]]:
    selections: dict[int, dict[str, Any] | None] = {}
    for weather in weather_rows:
        epoch = iso_to_epoch(weather["decision_time_utc"])
        if epoch not in selections:
            selections[epoch] = select_forward_state(event, epoch)
    # Outcome fields are interpreted only after all quote-state inclusions are fixed.
    actual, winner = validate_outcome(event)
    output_rows = []
    exclusions: Counter[str] = Counter()
    for weather in weather_rows:
        decision_epoch = iso_to_epoch(weather["decision_time_utc"])
        selection = selections[decision_epoch]
        if selection is None:
            exclusions["no_complete_forward_state_within_60m"] += 1
            continue
        try:
            market, mass = market_vectors(selection["selected"])
        except BenchmarkError as exc:
            exclusions[str(exc)] += 1
            continue
        contracts = event["contracts"]
        lag = int(weather["availability_lag_minutes"])
        proxy_winner = winner_from_temperature(float(weather["label_max_temp_f"]), contracts)
        vectors = {
            "c0": weather_partition(float(weather["c0_location_f"]), float(weather["c0_scale_f"]), contracts),
            "c1": weather_partition(float(weather["c1_location_f"]), float(weather["c1_scale_f"]), contracts),
            **market,
        }
        metrics = {model: vector_metrics(vector, winner) for model, vector in vectors.items()}
        proxy_metrics = {model: vector_metrics(vector, proxy_winner) for model, vector in vectors.items()}
        delay = selection["completion_delay_seconds"]
        row: dict[str, Any] = {
            "station": weather["station"],
            "event_local_date": weather["event_local_date"],
            "decision_time_utc": weather["decision_time_utc"],
            "decision_local_time_bin": local_time_bin(weather["station"], weather["decision_time_utc"]),
            "calendar_month": weather["event_local_date"][:7],
            "availability_lag_minutes": lag,
            "fold_id": int(weather["fold_id"]),
            "event_ticker": event["event_ticker"],
            "contract_tickers": "|".join(contract["ticker"] for contract in contracts),
            "exact_winner_index": winner,
            "exact_winner_ticker": contracts[winner]["ticker"],
            "settlement_temperature_f": actual,
            "weather_label_max_temp_f": float(weather["label_max_temp_f"]),
            "c0_location_f": float(weather["c0_location_f"]),
            "c1_location_f": float(weather["c1_location_f"]),
            "c0_scale_f": float(weather["c0_scale_f"]),
            "c1_scale_f": float(weather["c1_scale_f"]),
            "c0_center_error_f": float(weather["c0_location_f"]) - actual,
            "c1_center_error_f": float(weather["c1_location_f"]) - actual,
            "winner_is_tail": int(winner in (0, 5)),
            "proxy_winner_index": proxy_winner,
            "label_winner_mismatch": int(winner != proxy_winner),
            "market_completion_epoch": selection["completion_epoch"],
            "market_completion_delay_seconds": delay,
            "market_completion_delay_minutes": delay / 60,
            "market_delay_bin": delay_bin(delay),
            "oldest_quote_age_seconds": selection["oldest_quote_age_seconds"],
            "quote_timestamp_spread_seconds": selection["quote_timestamp_spread_seconds"],
            "primary_15m_eligible": int(delay <= PRIMARY_CAP_SECONDS),
            "exact_same_minute": int(delay == 0),
            "selected_quote_epochs": "|".join(str(timestamp) for timestamp, _ in selection["selected"]),
            **mass,
        }
        for model, vector in vectors.items():
            row[f"{model}_probabilities"] = encode(vector)
            for metric, value in metrics[model].items():
                row[f"{model}_{metric}"] = value
            for metric, value in proxy_metrics[model].items():
                row[f"{model}_{metric}_proxy"] = value
        for left, right in (("c1", "c0"), ("c1", "market"), ("c0", "market")):
            for metric in ("rps", "brier", "log_loss"):
                row[f"{left}_minus_{right}_{metric}"] = metrics[left][metric] - metrics[right][metric]
        row["c0_market_argmax_disagree"] = int(
            max(range(6), key=vectors["c0"].__getitem__) != max(range(6), key=vectors["market"].__getitem__)
        )
        row["c1_market_argmax_disagree"] = int(
            max(range(6), key=vectors["c1"].__getitem__) != max(range(6), key=vectors["market"].__getitem__)
        )
        row["c1_moves_winner_probability_up_vs_c0"] = int(vectors["c1"][winner] > vectors["c0"][winner])
        row["c1_market_l1"] = sum(abs(a - b) for a, b in zip(vectors["c1"], vectors["market"]))
        row["c0_market_l1"] = sum(abs(a - b) for a, b in zip(vectors["c0"], vectors["market"]))
        output_rows.append(row)
    return output_rows, exclusions


def iter_station_events(path: Path, station: str):
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        if next(reader) != HEADER:
            raise BenchmarkError(f"schema mismatch: {path}")
        current_date = None
        block: list[list[str]] = []
        seen_dates: set[str] = set()
        for raw in reader:
            date = raw[3]
            if current_date is None:
                current_date = date
            if date != current_date:
                if date in seen_dates:
                    raise BenchmarkError(f"noncontiguous event date in {path}: {date}")
                seen_dates.add(current_date)
                yield current_date, load_event_rows(block, station, current_date)
                current_date = date
                block = []
            block.append(raw)
        if block:
            yield current_date, load_event_rows(block, station, current_date)


def equal_station_event_mean(rows: list[dict[str, Any]], field: str) -> float:
    events: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        events[row["station"]][row["event_local_date"]].append(float(row[field]))
    if not events:
        raise BenchmarkError(f"empty summary for {field}")
    return mean(mean(mean(values) for values in dates.values()) for dates in events.values())


def percentile(values: list[float], probability: float) -> float:
    ordered = sorted(values)
    position = (len(ordered) - 1) * probability
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] * (upper - position) + ordered[upper] * (position - lower)


def bootstrap_interval(rows: list[dict[str, Any]], field: str) -> dict[str, Any]:
    grouped: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        grouped[row["station"]][row["event_local_date"]].append(float(row[field]))
    event_values = {
        station: [mean(values) for values in dates.values()]
        for station, dates in grouped.items()
    }
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    draw_sum = np.zeros(BOOTSTRAP_REPLICATES, dtype=np.float64)
    for values in event_values.values():
        vector = np.asarray(values, dtype=np.float64)
        indices = rng.integers(0, len(vector), size=(BOOTSTRAP_REPLICATES, len(vector)))
        draw_sum += vector[indices].mean(axis=1)
    draws = draw_sum / len(event_values)
    return {
        "point_estimate": equal_station_event_mean(rows, field),
        "ci_95_low": float(np.quantile(draws, 0.025)),
        "ci_95_high": float(np.quantile(draws, 0.975)),
        "replicates": BOOTSTRAP_REPLICATES,
        "seed": BOOTSTRAP_SEED,
        "unit": "station-stratified station-date bootstrap; decisions averaged within station-date; stations equal-weighted",
    }


def distribution(values: list[float]) -> dict[str, float]:
    return {
        "mean": mean(values), "min": min(values), "p25": percentile(values, 0.25),
        "median": percentile(values, 0.5), "p75": percentile(values, 0.75), "max": max(values),
    }


def model_summary(rows: list[dict[str, Any]], include_bootstrap: bool = True) -> dict[str, Any]:
    result: dict[str, Any] = {
        "rows": len(rows),
        "station_dates": len({(row["station"], row["event_local_date"]) for row in rows}),
        "stations": sorted({row["station"] for row in rows}),
        "models": {
            model: {
                metric: {
                    "equal_station_event_weighted": equal_station_event_mean(rows, f"{model}_{metric}"),
                    "row_weighted": mean(float(row[f"{model}_{metric}"]) for row in rows),
                }
                for metric in METRIC_NAMES
            }
            for model in ("c0", "c1", "market", "market_bid", "market_ask")
        },
        "market_mass": {
            name: distribution([float(row[name]) for row in rows])
            for name in ("market_midpoint_sum", "market_bid_sum", "market_ask_sum")
        },
        "quote_timing": {
            "completion_delay_minutes": distribution([float(row["market_completion_delay_minutes"]) for row in rows]),
            "oldest_quote_age_minutes": distribution([float(row["oldest_quote_age_seconds"]) / 60 for row in rows]),
            "quote_timestamp_spread_minutes": distribution([float(row["quote_timestamp_spread_seconds"]) / 60 for row in rows]),
        },
        "diagnostics": {
            "c0_market_argmax_disagreement_fraction": mean(float(row["c0_market_argmax_disagree"]) for row in rows),
            "c1_market_argmax_disagreement_fraction": mean(float(row["c1_market_argmax_disagree"]) for row in rows),
            "c1_moves_winner_probability_up_vs_c0_fraction": mean(float(row["c1_moves_winner_probability_up_vs_c0"]) for row in rows),
            "mean_c1_market_l1": mean(float(row["c1_market_l1"]) for row in rows),
            "mean_c0_market_l1": mean(float(row["c0_market_l1"]) for row in rows),
            "label_winner_mismatch_rows": sum(int(row["label_winner_mismatch"]) for row in rows),
        },
    }
    differences = {}
    for name in ("c1_minus_c0", "c1_minus_market", "c0_minus_market"):
        field = f"{name}_rps"
        differences[name] = (
            bootstrap_interval(rows, field) if include_bootstrap
            else {"point_estimate": equal_station_event_mean(rows, field)}
        )
    result["paired_rps_differences"] = differences
    return result


def grouped_summaries(rows: list[dict[str, Any]], field: str) -> dict[str, Any]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[str(row[field])].append(row)
    return {name: model_summary(values, include_bootstrap=False) for name, values in sorted(groups.items())}


def calibration(rows: list[dict[str, Any]], model: str) -> list[dict[str, Any]]:
    bins: dict[int, list[tuple[float, float]]] = defaultdict(list)
    for row in rows:
        vector = [float(value) for value in row[f"{model}_probabilities"].split("|")]
        winner = int(row["exact_winner_index"])
        for index, probability in enumerate(vector):
            bins[min(9, int(probability * 10))].append((probability, float(index == winner)))
    return [
        {
            "bin_low": index / 10, "bin_high": (index + 1) / 10,
            "contract_predictions": len(values),
            "mean_probability": mean(value[0] for value in values),
            "observed_frequency": mean(value[1] for value in values),
        }
        for index, values in sorted(bins.items())
    ]


def summarize(paired: list[dict[str, Any]], coverage: dict[str, Any]) -> dict[str, Any]:
    modes: dict[str, Any] = {}
    for mode, predicate in (
        ("primary_forward_complete_15m", lambda row: int(row["primary_15m_eligible"]) == 1),
        ("expanded_forward_complete_60m", lambda row: True),
        ("exact_same_minute_reference", lambda row: int(row["exact_same_minute"]) == 1),
    ):
        modes[mode] = {}
        for lag in LAGS:
            rows = [row for row in paired if int(row["availability_lag_minutes"]) == lag and predicate(row)]
            modes[mode][str(lag)] = model_summary(rows)
    primary30 = [
        row for row in paired
        if int(row["availability_lag_minutes"]) == 30 and int(row["primary_15m_eligible"]) == 1
    ]
    expanded30 = [row for row in paired if int(row["availability_lag_minutes"]) == 30]
    key_interval = modes["primary_forward_complete_15m"]["30"]["paired_rps_differences"]["c1_minus_market"]
    if not coverage["comparative_coverage_gate_pass"]:
        market_verdict = "NOT_TESTABLE_INSUFFICIENT_COVERAGE"
    elif key_interval["ci_95_low"] > 0:
        market_verdict = "FUTURE_ADVANTAGED_MARKET_OUTPERFORMS_C1"
    elif key_interval["ci_95_high"] < 0:
        market_verdict = "C1_OUTPERFORMS_FUTURE_ADVANTAGED_MARKET"
    else:
        market_verdict = "NO_CLEAR_DIFFERENCE"
    incremental = modes["primary_forward_complete_15m"]["30"]["paired_rps_differences"]["c1_minus_c0"]
    if incremental["ci_95_high"] < 0:
        incremental_verdict = "C1_OUTPERFORMS_C0"
    elif incremental["ci_95_low"] > 0:
        incremental_verdict = "C0_OUTPERFORMS_C1"
    else:
        incremental_verdict = "NO_CLEAR_DIFFERENCE"
    return {
        "schema_version": 2,
        "audit_id": AUDIT_ID,
        "primary_lag_minutes": 30,
        "modes": modes,
        "primary_lag30_breakdowns": {
            "by_station": grouped_summaries(primary30, "station"),
            "by_local_decision_time": grouped_summaries(primary30, "decision_local_time_bin"),
            "by_calendar_month": grouped_summaries(primary30, "calendar_month"),
            "by_delay_bin_expanded_60m": grouped_summaries(expanded30, "market_delay_bin"),
        },
        "calibration_primary_lag30": {
            model: calibration(primary30, model) for model in ("c0", "c1", "market")
        },
        "verdicts": {
            "WEATHER_VS_MARKET_INFORMATIONAL_BENCHMARK": market_verdict,
            "INCREMENTAL_LAV": incremental_verdict,
            "EXECUTABLE_VALUE": "NOT_TESTABLE_NO_SEQUENCE_LEVEL_BOOK",
            "SOURCE_TIMING_READINESS": "HISTORICAL_TIMING_UNCERTIFIED",
            "OVERALL": "INFORMATIONAL_ONLY_FUTURE_ADVANTAGED_MARKET",
        },
        "coverage_gate_pass": coverage["comparative_coverage_gate_pass"],
        "combination_model": "NOT_FIT_PREDECLARED_BENCHMARK_ONLY",
    }


def evaluate(repo: Path, market_root: Path) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
    require_hash(repo / REPORT_DIR / "MARKET_METADATA_INVENTORY.json", EXPECTED_INVENTORY_SHA256)
    weather, candidates = read_weather(repo)
    paired: list[dict[str, Any]] = []
    exclusions: Counter[str] = Counter()
    processed_station_dates: set[tuple[str, str]] = set()
    file_observations = []
    for station in STATIONS:
        filename, expected_hash = FILES[station]
        path = market_root / filename
        require_hash(path, expected_hash)
        file_observations.append({"station": station, "filename": filename, "bytes": path.stat().st_size, "sha256": expected_hash})
        for date, event in iter_station_events(path, station):
            key = (station, date)
            if key not in weather:
                continue
            rows, event_exclusions = evaluate_event(event, weather[key])
            paired.extend(rows)
            exclusions.update(event_exclusions)
            processed_station_dates.add(key)
    missing_station_dates = sorted(set(weather) - processed_station_dates)
    if missing_station_dates:
        raise BenchmarkError(f"missing market events for weather station-dates: {missing_station_dates[:5]}")
    if not paired:
        raise BenchmarkError("no paired rows")
    coverage: dict[str, Any] = {
        "schema_version": 2,
        "audit_id": AUDIT_ID,
        "market_evidence_class": "ONE_MINUTE_CANDLE_BBO_INFORMATIONAL_FUTURE_ADVANTAGED",
        "candidate_decisions_by_lag": {str(lag): candidates[lag] for lag in LAGS},
        "modes": {},
        "exclusion_reasons_all_lags": dict(sorted(exclusions.items())),
        "input_market_files": file_observations,
        "minimum_comparative_station_dates": MIN_STATION_DATES,
        "required_stations": list(STATIONS),
    }
    for mode, predicate in (
        ("primary_forward_complete_15m", lambda row: int(row["primary_15m_eligible"]) == 1),
        ("expanded_forward_complete_60m", lambda row: True),
        ("exact_same_minute_reference", lambda row: int(row["exact_same_minute"]) == 1),
    ):
        coverage["modes"][mode] = {}
        for lag in LAGS:
            rows = [row for row in paired if int(row["availability_lag_minutes"]) == lag and predicate(row)]
            coverage["modes"][mode][str(lag)] = {
                "eligible_decisions": len(rows),
                "eligible_fraction": len(rows) / candidates[lag],
                "eligible_station_dates": len({(row["station"], row["event_local_date"]) for row in rows}),
                "eligible_stations": sorted({row["station"] for row in rows}),
            }
    primary = coverage["modes"]["primary_forward_complete_15m"]["30"]
    coverage["comparative_coverage_gate_pass"] = (
        primary["eligible_station_dates"] >= MIN_STATION_DATES
        and primary["eligible_stations"] == list(STATIONS)
    )
    metrics = summarize(paired, coverage)
    return paired, coverage, metrics


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_gzip_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--market-root", type=Path)
    args = parser.parse_args()
    repo = args.repo.resolve()
    market_root = (args.market_root or (repo.parent / "data/external/legacy_gce_20260703/kalshi_1min")).resolve()
    paired, coverage, metrics = evaluate(repo, market_root)
    output = repo / REPORT_DIR
    output.mkdir(parents=True, exist_ok=True)
    paired_path = output / "paired_scores_v2.csv.gz"
    write_gzip_csv(paired_path, paired)
    coverage["paired_scores"] = {
        "path": str((REPORT_DIR / paired_path.name).as_posix()),
        "rows": len(paired), "bytes": paired_path.stat().st_size, "sha256": sha256(paired_path),
    }
    write_json(output / "COVERAGE.json", coverage)
    metrics["artifact_hashes"] = {
        "paired_scores_v2": coverage["paired_scores"]["sha256"],
        "coverage": sha256(output / "COVERAGE.json"),
    }
    write_json(output / "METRICS.json", metrics)
    print(json.dumps({
        "paired_rows": len(paired),
        "primary_rows_lag30": coverage["modes"]["primary_forward_complete_15m"]["30"]["eligible_decisions"],
        "expanded_rows_lag30": coverage["modes"]["expanded_forward_complete_60m"]["30"]["eligible_decisions"],
        "verdicts": metrics["verdicts"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
