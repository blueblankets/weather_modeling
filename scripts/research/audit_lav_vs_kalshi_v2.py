"""Independent artifact-level audit of the LAV/Kalshi benchmark V2."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from statistics import mean
from typing import Any

import numpy as np


REPORT = Path("reports/research/lav_vs_kalshi_benchmark_v2")
LAGS = (30, 45, 60)
SEED = 20260911
REPLICATES = 20_000
TOLERANCE = 5e-10


class AuditError(RuntimeError):
    pass


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def close(left: float, right: float, label: str) -> None:
    if not math.isclose(left, right, rel_tol=TOLERANCE, abs_tol=TOLERANCE):
        raise AuditError(f"{label}: {left} != {right}")


def decode(value: str) -> list[float]:
    vector = [float(item) for item in value.split("|")]
    if len(vector) != 6 or any(not math.isfinite(item) or item < 0 or item > 1 for item in vector):
        raise AuditError("invalid probability vector")
    close(sum(vector), 1.0, "probability sum")
    return vector


def scores(vector: list[float], winner: int) -> dict[str, float]:
    cumulative = 0.0
    ordered_score = 0.0
    for index in range(5):
        cumulative += vector[index]
        ordered_score += (cumulative - float(winner <= index)) ** 2
    return {
        "rps": ordered_score / 5,
        "brier": sum((value - float(index == winner)) ** 2 for index, value in enumerate(vector)) / 6,
        "log_loss": -math.log(max(1e-15, min(1.0, vector[winner]))),
        "correct_bracket": float(max(range(6), key=vector.__getitem__) == winner),
        "winning_probability": vector[winner],
        "max_probability": max(vector),
        "entropy": -sum(value * math.log(value) for value in vector if value > 0),
    }


def equal_station_event_mean(rows: list[dict[str, str]], field: str) -> float:
    grouped: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        grouped[row["station"]][row["event_local_date"]].append(float(row[field]))
    return mean(mean(mean(values) for values in dates.values()) for dates in grouped.values())


def bootstrap(rows: list[dict[str, str]], field: str) -> tuple[float, float]:
    grouped: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        grouped[row["station"]][row["event_local_date"]].append(float(row[field]))
    station_values = {
        station: [mean(values) for values in dates.values()]
        for station, dates in grouped.items()
    }
    rng = np.random.default_rng(SEED)
    draw_sum = np.zeros(REPLICATES, dtype=np.float64)
    for values in station_values.values():
        vector = np.asarray(values, dtype=np.float64)
        indices = rng.integers(0, len(vector), size=(REPLICATES, len(vector)))
        draw_sum += vector[indices].mean(axis=1)
    draws = draw_sum / len(station_values)
    return float(np.quantile(draws, 0.025)), float(np.quantile(draws, 0.975))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    args = parser.parse_args()
    repo = args.repo.resolve()
    report = repo / REPORT
    coverage_path = report / "COVERAGE.json"
    metrics_path = report / "METRICS.json"
    diagnostics_path = report / "DIAGNOSTICS.json"
    paired_path = report / "paired_scores_v2.csv.gz"
    coverage = json.loads(coverage_path.read_text(encoding="utf-8"))
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    if digest(paired_path) != coverage["paired_scores"]["sha256"]:
        raise AuditError("paired table hash mismatch")
    if digest(coverage_path) != metrics["artifact_hashes"]["coverage"]:
        raise AuditError("coverage hash mismatch in metrics")
    if digest(paired_path) != metrics["artifact_hashes"]["paired_scores_v2"]:
        raise AuditError("paired hash mismatch in metrics")

    with gzip.open(paired_path, "rt", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    if len(rows) != coverage["paired_scores"]["rows"]:
        raise AuditError("paired row count mismatch")
    keys = set()
    market_by_decision: dict[tuple[str, str, str], tuple[str, ...]] = {}
    counts = {mode: Counter() for mode in ("expanded", "primary", "exact")}
    label_mismatches = 0
    for row in rows:
        lag = int(row["availability_lag_minutes"])
        key = (row["station"], row["event_local_date"], row["decision_time_utc"], lag)
        if key in keys:
            raise AuditError(f"duplicate paired key: {key}")
        keys.add(key)
        winner = int(row["exact_winner_index"])
        if winner not in range(6):
            raise AuditError("invalid winner index")
        vectors = {}
        for model in ("c0", "c1", "market", "market_bid", "market_ask"):
            vector = decode(row[f"{model}_probabilities"])
            vectors[model] = vector
            expected = scores(vector, winner)
            for metric, value in expected.items():
                close(float(row[f"{model}_{metric}"]), value, f"{model}/{metric}")
        for left, right in (("c1", "c0"), ("c1", "market"), ("c0", "market")):
            for metric in ("rps", "brier", "log_loss"):
                expected = scores(vectors[left], winner)[metric] - scores(vectors[right], winner)[metric]
                close(float(row[f"{left}_minus_{right}_{metric}"]), expected, f"{left}-{right}/{metric}")

        decision_epoch = int(datetime.fromisoformat(row["decision_time_utc"].replace("Z", "+00:00")).timestamp())
        completion = int(row["market_completion_epoch"])
        delay = completion - decision_epoch
        if delay != int(row["market_completion_delay_seconds"]) or not 0 <= delay <= 3600:
            raise AuditError("invalid completion delay")
        selected = [int(value) for value in row["selected_quote_epochs"].split("|")]
        if len(selected) != 6 or min(selected) < decision_epoch or max(selected) != completion:
            raise AuditError("invalid forward-selected quote epochs")
        if completion - min(selected) != int(row["oldest_quote_age_seconds"]):
            raise AuditError("oldest quote age mismatch")
        if max(selected) - min(selected) != int(row["quote_timestamp_spread_seconds"]):
            raise AuditError("quote spread mismatch")
        primary = int(delay <= 900)
        exact = int(delay == 0)
        if primary != int(row["primary_15m_eligible"]) or exact != int(row["exact_same_minute"]):
            raise AuditError("mode flag mismatch")
        counts["expanded"][lag] += 1
        counts["primary"][lag] += primary
        counts["exact"][lag] += exact
        label_mismatches += int(row["label_winner_mismatch"])

        decision_key = key[:3]
        market_state = (
            row["market_probabilities"], row["market_bid_probabilities"], row["market_ask_probabilities"],
            row["market_completion_epoch"], row["selected_quote_epochs"], row["exact_winner_index"],
        )
        prior = market_by_decision.setdefault(decision_key, market_state)
        if prior != market_state:
            raise AuditError("market state differs across LAV lag sensitivities")

    mode_names = {
        "expanded": "expanded_forward_complete_60m",
        "primary": "primary_forward_complete_15m",
        "exact": "exact_same_minute_reference",
    }
    for short, mode in mode_names.items():
        for lag in LAGS:
            expected = coverage["modes"][mode][str(lag)]["eligible_decisions"]
            if counts[short][lag] != expected:
                raise AuditError(f"coverage mismatch for {mode}/{lag}")

    primary30 = [row for row in rows if row["availability_lag_minutes"] == "30" and row["primary_15m_eligible"] == "1"]
    published = metrics["modes"]["primary_forward_complete_15m"]["30"]
    for model in ("c0", "c1", "market", "market_bid", "market_ask"):
        for metric in ("rps", "brier", "log_loss", "correct_bracket", "winning_probability", "max_probability", "entropy"):
            expected = equal_station_event_mean(primary30, f"{model}_{metric}")
            actual = published["models"][model][metric]["equal_station_event_weighted"]
            close(expected, actual, f"published primary {model}/{metric}")
    for difference in ("c1_minus_c0", "c1_minus_market", "c0_minus_market"):
        field = f"{difference}_rps"
        actual = published["paired_rps_differences"][difference]
        close(equal_station_event_mean(primary30, field), actual["point_estimate"], f"published {difference} point")
        low, high = bootstrap(primary30, field)
        close(low, actual["ci_95_low"], f"published {difference} low")
        close(high, actual["ci_95_high"], f"published {difference} high")

    result: dict[str, Any] = {
        "schema_version": 1,
        "audit_id": "lav_vs_kalshi_benchmark_v2_final_audit",
        "result": "PASS",
        "checks": {
            "paired_rows": len(rows),
            "unique_decision_lag_keys": len(keys),
            "unique_market_decisions": len(market_by_decision),
            "all_probability_vectors_recomputed": True,
            "all_scores_recomputed": True,
            "all_forward_timestamp_constraints_verified": True,
            "market_state_identical_across_lag_sensitivities": True,
            "coverage_recomputed": True,
            "primary_equal_station_event_metrics_recomputed": True,
            "primary_bootstrap_intervals_recomputed": True,
            "outcome_label_mismatch_rows": label_mismatches,
        },
        "artifact_hashes": {
            "paired_scores_v2.csv.gz": digest(paired_path),
            "COVERAGE.json": digest(coverage_path),
            "METRICS.json": digest(metrics_path),
            "DIAGNOSTICS.json": digest(diagnostics_path),
            "PREDECLARATION.md": digest(report / "PREDECLARATION.md"),
            "INPUT_MANIFEST.json": digest(report / "INPUT_MANIFEST.json"),
            "CONTRACT_MAPPING.json": digest(report / "CONTRACT_MAPPING.json"),
            "MARKET_METADATA_INVENTORY.json": digest(report / "MARKET_METADATA_INVENTORY.json"),
            "REPORT.md": digest(report / "REPORT.md"),
            "HANDOFF.md": digest(report / "HANDOFF.md"),
        },
        "non_claims": [
            "No execution, fill, book-depth, or source-reaction timing claim is audited.",
            "The future-advantaged informational comparison is not an alpha or profitability test.",
        ],
    }
    target = report / "FINAL_AUDIT.json"
    target.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"result": result["result"], "paired_rows": len(rows), "label_mismatches": label_mismatches}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
