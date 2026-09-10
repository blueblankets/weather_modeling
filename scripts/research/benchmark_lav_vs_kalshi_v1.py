"""Sealed informational benchmark of frozen LAV forecasts versus Kalshi.

This program intentionally supports only the exact frozen inputs declared in
reports/research/lav_vs_kalshi_benchmark_v1/PREDECLARATION.md. It does not fit a
model, fetch data, or simulate execution.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import random
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from statistics import mean
from typing import Any, Iterable


AUDIT_ID = "lav_vs_kalshi_benchmark_v1"
REPORT_DIR = Path("reports/research/lav_vs_kalshi_benchmark_v1")
WEATHER_PATH = Path("reports/research/lav_native_feature_integration_v1/predictions.csv.gz")
MARKET_ROOT = Path("data/raw/kalshi_klax_model_contract_evaluator_v4")
COLLECTION_MANIFEST = MARKET_ROOT / "collection_manifest_v4.json"
EXPECTED_WEATHER_SHA256 = "d73e8c7b0b9a6d1706be86ff97e7daf7c6468f2284a807238ea6b50d8acab053"
EXPECTED_COLLECTION_SHA256 = "66f9f6c267518b6f7da0e3eb161f86315266fc42a6e9d8fbb8ff6f8fdc3c126f"
LAGS = (30, 45, 60)
DATES = ("2026-06-18", "2026-06-19")
BOOTSTRAP_SEED = 20260909
BOOTSTRAP_REPLICATES = 20_000
SUFFIXES = ("T66", "B66.5", "B68.5", "B70.5", "B72.5", "T73")


class BenchmarkError(RuntimeError):
    """Fail-closed benchmark error."""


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


def weather_partition(location: float, scale: float) -> list[float]:
    if not math.isfinite(location) or not math.isfinite(scale) or scale <= 0:
        raise BenchmarkError("invalid weather location/scale")
    survival = {t: stable_sigmoid((location - t) / scale) for t in (65, 67, 69, 71, 73)}
    masses = [
        1.0 - survival[65],
        survival[65] - survival[67],
        survival[67] - survival[69],
        survival[69] - survival[71],
        survival[71] - survival[73],
        survival[73],
    ]
    masses = [max(0.0, value) for value in masses]
    total = sum(masses)
    if abs(total - 1.0) > 1e-12:
        raise BenchmarkError(f"weather partition sum is {total}")
    return [value / total for value in masses]


def normalize(values: Iterable[float]) -> tuple[list[float], float]:
    vector = list(values)
    if not vector or any(not math.isfinite(x) or x < 0 or x > 1 for x in vector):
        raise BenchmarkError("invalid market probability vector")
    total = sum(vector)
    if total <= 0:
        raise BenchmarkError("zero market probability mass")
    return [x / total for x in vector], total


def winner_from_temperature(value: float) -> int:
    if not math.isfinite(value) or value != round(value):
        raise BenchmarkError(f"non-integer settlement value {value}")
    if value <= 65:
        return 0
    if value <= 67:
        return 1
    if value <= 69:
        return 2
    if value <= 71:
        return 3
    if value <= 73:
        return 4
    return 5


def rps(probability: list[float], winner: int) -> float:
    cumulative_probability = 0.0
    cumulative_outcome = 0.0
    total = 0.0
    for index in range(len(probability) - 1):
        cumulative_probability += probability[index]
        cumulative_outcome += 1.0 if winner == index else 0.0
        total += (cumulative_probability - cumulative_outcome) ** 2
    return total / (len(probability) - 1)


def brier(probability: list[float], winner: int) -> float:
    return sum((p - (1.0 if i == winner else 0.0)) ** 2 for i, p in enumerate(probability)) / len(probability)


def log_loss(probability: list[float], winner: int) -> float:
    return -math.log(min(1.0 - 1e-15, max(1e-15, probability[winner])))


def entropy(probability: list[float]) -> float:
    return -sum(p * math.log(p) for p in probability if p > 0)


def vector_metrics(probability: list[float], winner: int) -> dict[str, float]:
    return {
        "rps": rps(probability, winner),
        "brier": brier(probability, winner),
        "log_loss": log_loss(probability, winner),
        "correct_bracket": float(max(range(len(probability)), key=probability.__getitem__) == winner),
        "winning_probability": probability[winner],
        "max_probability": max(probability),
        "entropy": entropy(probability),
    }


def iso_to_epoch(value: str) -> int:
    return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp())


def verify_collection(repo: Path) -> dict[str, Any]:
    manifest_path = repo / COLLECTION_MANIFEST
    require_hash(manifest_path, EXPECTED_COLLECTION_SHA256)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("attempt_count") != 39:
        raise BenchmarkError("unexpected collection attempt count")
    attempts = manifest.get("attempts", [])
    if len(attempts) != 39:
        raise BenchmarkError("collection attempts length mismatch")
    for attempt in attempts:
        local_path = repo / Path(attempt["local_path"])
        if not local_path.is_file():
            raise BenchmarkError(f"missing collected payload {local_path}")
        if local_path.stat().st_size != int(attempt["response_bytes"]):
            raise BenchmarkError(f"byte mismatch for {local_path}")
        require_hash(local_path, attempt["raw_sha256"])
    return manifest


def load_events(repo: Path, manifest: dict[str, Any]) -> tuple[dict[str, Any], dict[str, dict[str, dict[int, Any]]]]:
    events: dict[str, Any] = {}
    candles: dict[str, dict[str, dict[int, Any]]] = defaultdict(dict)
    manifest_events = manifest["events"]
    for date in DATES:
        spec = manifest_events[date]
        event_path = repo / Path(spec["event_local_path"])
        require_hash(event_path, spec["event_raw_sha256"])
        payload = json.loads(event_path.read_text(encoding="utf-8"))
        if payload["event"]["event_ticker"] != spec["ticker"]:
            raise BenchmarkError("event ticker mismatch")
        markets = payload["markets"]
        if len(markets) != 6:
            raise BenchmarkError("event does not contain six markets")
        by_suffix = {market["ticker"].rsplit("-", 1)[-1]: market for market in markets}
        if tuple(suffix for suffix in SUFFIXES if suffix in by_suffix) != SUFFIXES:
            raise BenchmarkError("contract suffix partition mismatch")
        winners = [suffix for suffix in SUFFIXES if str(by_suffix[suffix].get("result", "")).lower() == "yes"]
        if len(winners) != 1:
            raise BenchmarkError(f"event {date} lacks one exact winner")
        expiration_values = {float(by_suffix[suffix]["expiration_value"]) for suffix in SUFFIXES}
        if len(expiration_values) != 1:
            raise BenchmarkError("inconsistent expiration values")
        exact_winner = SUFFIXES.index(winners[0])
        expiration_value = expiration_values.pop()
        if winner_from_temperature(expiration_value) != exact_winner:
            raise BenchmarkError("payout result conflicts with bracket semantics")
        events[date] = {
            "event_ticker": spec["ticker"],
            "winner": exact_winner,
            "expiration_value": expiration_value,
            "markets": by_suffix,
        }
        for market_spec in spec["markets"]:
            ticker = market_spec["market_ticker"]
            suffix = ticker.rsplit("-", 1)[-1]
            by_time: dict[int, Any] = {}
            for chunk in market_spec["candle_chunks"]:
                chunk_path = repo / Path(chunk["local_path"])
                payload = json.loads(chunk_path.read_text(encoding="utf-8"))
                if payload["ticker"] != ticker:
                    raise BenchmarkError("candle ticker mismatch")
                for candle in payload["candlesticks"]:
                    timestamp = int(candle["end_period_ts"])
                    if timestamp in by_time and by_time[timestamp] != candle:
                        raise BenchmarkError(f"conflicting duplicate candle {ticker} {timestamp}")
                    by_time[timestamp] = candle
            candles[date][suffix] = by_time
    return events, candles


def read_weather(repo: Path) -> list[dict[str, str]]:
    path = repo / WEATHER_PATH
    require_hash(path, EXPECTED_WEATHER_SHA256)
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        rows = [
            row
            for row in csv.DictReader(handle)
            if row["station"] == "KLAX" and row["event_local_date"] in DATES
        ]
    if len(rows) != 342:
        raise BenchmarkError(f"expected 342 weather rows, got {len(rows)}")
    return rows


def extract_market(candles: dict[str, dict[int, Any]], timestamp: int) -> tuple[dict[str, list[float]], dict[str, float]]:
    bids: list[float] = []
    asks: list[float] = []
    for suffix in SUFFIXES:
        candle = candles[suffix].get(timestamp)
        if candle is None:
            raise BenchmarkError(f"missing_exact_candle:{suffix}")
        try:
            bid = float(candle["yes_bid"]["close_dollars"])
            ask = float(candle["yes_ask"]["close_dollars"])
        except (KeyError, TypeError, ValueError) as exc:
            raise BenchmarkError(f"missing_complete_bbo:{suffix}") from exc
        if not (math.isfinite(bid) and math.isfinite(ask) and 0 <= bid <= ask <= 1):
            raise BenchmarkError(f"invalid_bbo:{suffix}")
        bids.append(bid)
        asks.append(ask)
    mids = [(bid + ask) / 2.0 for bid, ask in zip(bids, asks)]
    market, midpoint_sum = normalize(mids)
    normalized_bid, bid_sum = normalize(bids)
    normalized_ask, ask_sum = normalize(asks)
    return (
        {"market": market, "market_bid": normalized_bid, "market_ask": normalized_ask},
        {"market_midpoint_sum": midpoint_sum, "market_bid_sum": bid_sum, "market_ask_sum": ask_sum},
    )


def encode(vector: list[float]) -> str:
    return "|".join(f"{value:.12f}" for value in vector)


def evaluate(repo: Path) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
    manifest = verify_collection(repo)
    events, candles = load_events(repo, manifest)
    weather_rows = read_weather(repo)
    paired: list[dict[str, Any]] = []
    exclusions: Counter[str] = Counter()
    candidate_by_lag: Counter[int] = Counter()
    eligible_by_lag: Counter[int] = Counter()
    for weather in weather_rows:
        lag = int(weather["availability_lag_minutes"])
        candidate_by_lag[lag] += 1
        timestamp = iso_to_epoch(weather["decision_time_utc"])
        try:
            market_vectors, mass = extract_market(candles[weather["event_local_date"]], timestamp)
        except BenchmarkError as exc:
            exclusions[str(exc)] += 1
            continue
        event = events[weather["event_local_date"]]
        winner = event["winner"]
        proxy_winner = winner_from_temperature(float(weather["label_max_temp_f"]))
        vectors = {
            "c0": weather_partition(float(weather["c0_location_f"]), float(weather["c0_scale_f"])),
            "c1": weather_partition(float(weather["c1_location_f"]), float(weather["c1_scale_f"])),
            **market_vectors,
        }
        metrics = {name: vector_metrics(vector, winner) for name, vector in vectors.items()}
        proxy_metrics = {name: vector_metrics(vector, proxy_winner) for name, vector in vectors.items()}
        output: dict[str, Any] = {
            "station": weather["station"],
            "event_local_date": weather["event_local_date"],
            "decision_time_utc": weather["decision_time_utc"],
            "availability_lag_minutes": lag,
            "fold_id": int(weather["fold_id"]),
            "event_ticker": event["event_ticker"],
            "exact_winner_index": winner,
            "exact_winner_suffix": SUFFIXES[winner],
            "expiration_value_f": event["expiration_value"],
            "proxy_winner_index": proxy_winner,
            **mass,
        }
        for name, vector in vectors.items():
            output[f"{name}_probabilities"] = encode(vector)
            for metric, value in metrics[name].items():
                output[f"{name}_{metric}"] = value
            for metric, value in proxy_metrics[name].items():
                output[f"{name}_{metric}_proxy"] = value
        for left, right in (("c1", "c0"), ("c1", "market"), ("c0", "market")):
            for metric in ("rps", "brier", "log_loss"):
                output[f"{left}_minus_{right}_{metric}"] = metrics[left][metric] - metrics[right][metric]
        output["c0_market_argmax_disagree"] = float(
            max(range(6), key=vectors["c0"].__getitem__) != max(range(6), key=vectors["market"].__getitem__)
        )
        output["c1_moves_winner_probability_up_vs_c0"] = float(
            vectors["c1"][winner] > vectors["c0"][winner]
        )
        output["c1_market_l1"] = sum(abs(a - b) for a, b in zip(vectors["c1"], vectors["market"]))
        output["c0_market_l1"] = sum(abs(a - b) for a, b in zip(vectors["c0"], vectors["market"]))
        paired.append(output)
        eligible_by_lag[lag] += 1
    coverage = {
        "schema_version": 1,
        "audit_id": AUDIT_ID,
        "market_evidence_class": "ONE_MINUTE_CANDLE_BBO_INFORMATIONAL",
        "candidate_decisions_by_lag": {str(lag): candidate_by_lag[lag] for lag in LAGS},
        "eligible_decisions_by_lag": {str(lag): eligible_by_lag[lag] for lag in LAGS},
        "eligible_station_dates_by_lag": {
            str(lag): len({(r["station"], r["event_local_date"]) for r in paired if r["availability_lag_minutes"] == lag})
            for lag in LAGS
        },
        "eligible_stations": sorted({r["station"] for r in paired}),
        "eligible_dates": sorted({r["event_local_date"] for r in paired}),
        "exclusion_reasons_all_lags": dict(sorted(exclusions.items())),
        "minimum_comparative_station_dates": 20,
        "minimum_comparative_unique_dates": 20,
        "minimum_comparative_stations": 4,
        "comparative_coverage_gate_pass": False,
    }
    metrics = summarize(paired, coverage)
    return paired, coverage, metrics


def event_weighted_mean(rows: list[dict[str, Any]], field: str) -> float:
    grouped: dict[tuple[str, str], list[float]] = defaultdict(list)
    for row in rows:
        grouped[(row["station"], row["event_local_date"])].append(float(row[field]))
    return mean(mean(values) for values in grouped.values())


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
        station: {date: mean(values) for date, values in dates.items()}
        for station, dates in grouped.items()
    }
    rng = random.Random(BOOTSTRAP_SEED)
    draws: list[float] = []
    for _ in range(BOOTSTRAP_REPLICATES):
        station_draws = []
        for values_by_date in event_values.values():
            values = list(values_by_date.values())
            station_draws.append(mean(rng.choice(values) for _ in values))
        draws.append(mean(station_draws))
    return {
        "point_estimate": event_weighted_mean(rows, field),
        "ci_95_low": percentile(draws, 0.025),
        "ci_95_high": percentile(draws, 0.975),
        "replicates": BOOTSTRAP_REPLICATES,
        "seed": BOOTSTRAP_SEED,
        "interpretation": "MECHANICAL_DESCRIPTIVE_ONLY_TWO_DATES_ONE_STATION",
    }


def calibration(rows: list[dict[str, Any]], model: str) -> list[dict[str, Any]]:
    bins: dict[int, list[tuple[float, float]]] = defaultdict(list)
    for row in rows:
        vector = [float(x) for x in row[f"{model}_probabilities"].split("|")]
        winner = int(row["exact_winner_index"])
        for index, probability in enumerate(vector):
            bin_index = min(9, int(probability * 10))
            bins[bin_index].append((probability, float(index == winner)))
    return [
        {
            "bin_low": index / 10,
            "bin_high": (index + 1) / 10,
            "count": len(values),
            "mean_probability": mean(p for p, _ in values),
            "observed_frequency": mean(y for _, y in values),
        }
        for index, values in sorted(bins.items())
    ]


def summarize(paired: list[dict[str, Any]], coverage: dict[str, Any]) -> dict[str, Any]:
    by_lag: dict[str, Any] = {}
    for lag in LAGS:
        rows = [row for row in paired if row["availability_lag_minutes"] == lag]
        model_results: dict[str, Any] = {}
        for model in ("c0", "c1", "market", "market_bid", "market_ask"):
            model_results[model] = {
                metric: {
                    "event_weighted": event_weighted_mean(rows, f"{model}_{metric}"),
                    "row_weighted": mean(float(row[f"{model}_{metric}"]) for row in rows),
                }
                for metric in ("rps", "brier", "log_loss", "correct_bracket", "winning_probability", "max_probability", "entropy")
            }
        differences = {
            name: bootstrap_interval(rows, f"{name}_rps")
            for name in ("c1_minus_c0", "c1_minus_market", "c0_minus_market")
        }
        disagree = [row for row in rows if row["c0_market_argmax_disagree"] == 1.0]
        label_disagreements = sum(int(row["exact_winner_index"] != row["proxy_winner_index"]) for row in rows)
        by_lag[str(lag)] = {
            "eligible_rows": len(rows),
            "eligible_station_dates": len({(row["station"], row["event_local_date"]) for row in rows}),
            "models": model_results,
            "paired_rps_differences": differences,
            "market_mass": {
                name: {"mean": mean(float(row[name]) for row in rows), "min": min(float(row[name]) for row in rows), "max": max(float(row[name]) for row in rows)}
                for name in ("market_midpoint_sum", "market_bid_sum", "market_ask_sum")
            },
            "incremental_information_diagnostics": {
                "c0_market_argmax_disagreement_rows": len(disagree),
                "c1_minus_c0_rps_on_disagreement_rows": mean(float(row["c1_minus_c0_rps"]) for row in disagree) if disagree else None,
                "c1_moves_winner_probability_up_vs_c0_fraction": mean(float(row["c1_moves_winner_probability_up_vs_c0"]) for row in rows),
                "mean_c1_market_l1": mean(float(row["c1_market_l1"]) for row in rows),
                "mean_c0_market_l1": mean(float(row["c0_market_l1"]) for row in rows),
            },
            "exact_vs_proxy": {
                "winner_disagreement_rows": label_disagreements,
                "score_results_identical": label_disagreements == 0,
            },
            "calibration_descriptive": {model: calibration(rows, model) for model in ("c0", "c1", "market")},
        }
    return {
        "schema_version": 1,
        "audit_id": AUDIT_ID,
        "primary_lag_minutes": 30,
        "by_lag": by_lag,
        "verdicts": {
            "WEATHER_VS_MARKET_INFORMATIONAL_BENCHMARK": "DESCRIPTIVE_ONLY_INSUFFICIENT_COVERAGE" if paired else "NOT_TESTABLE",
            "INCREMENTAL_INFORMATION": "NOT_TESTABLE_INSUFFICIENT_EVENT_COVERAGE",
            "EXECUTABLE_VALUE": "NOT_TESTABLE_NO_SEQUENCE_LEVEL_BOOK",
            "SOURCE_TIMING_READINESS": "HISTORICAL_TIMING_UNCERTIFIED",
            "OVERALL": "NOT_TESTABLE_FOR_PROMOTION",
        },
        "coverage_gate_pass": coverage["comparative_coverage_gate_pass"],
        "combination_model": "NOT_FIT_MINIMUM_40_STATION_DATES_NOT_MET",
    }


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_gzip_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        raise BenchmarkError("cannot write empty paired score table")
    with path.open("wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    args = parser.parse_args()
    repo = args.repo.resolve()
    paired, coverage, metrics = evaluate(repo)
    output_dir = repo / REPORT_DIR
    output_dir.mkdir(parents=True, exist_ok=True)
    write_gzip_csv(output_dir / "paired_scores.csv.gz", paired)
    coverage["paired_scores"] = {
        "path": str((REPORT_DIR / "paired_scores.csv.gz").as_posix()),
        "rows": len(paired),
        "sha256": sha256(output_dir / "paired_scores.csv.gz"),
    }
    write_json(output_dir / "COVERAGE.json", coverage)
    metrics["artifact_hashes"] = {
        "paired_scores": coverage["paired_scores"]["sha256"],
        "coverage": sha256(output_dir / "COVERAGE.json"),
    }
    write_json(output_dir / "METRICS.json", metrics)
    print(json.dumps({"paired_rows": len(paired), "verdicts": metrics["verdicts"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
