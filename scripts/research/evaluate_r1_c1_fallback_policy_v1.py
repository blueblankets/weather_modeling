"""Compare saved #53 weather scores with C1 using exact keys and C1 fallback."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import random
import subprocess
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = ROOT / "reports/research/r1_c1_fallback_policy_v1/EXPERIMENT_CONFIG.json"
OUTPUT_PATH = ROOT / "reports/research/r1_c1_fallback_policy_v1/scored/summary.json"
BOOTSTRAP_REPLICATES = 20_000
BOOTSTRAP_SEED = 20261104


def git_blob(commit: str, path: str, expected_sha256: str) -> bytes:
    result = subprocess.run(
        ["git", "show", f"{commit}:{path}"],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )
    payload = result.stdout
    actual = hashlib.sha256(payload).hexdigest()
    if actual != expected_sha256:
        raise ValueError(f"SHA-256 mismatch for {commit}:{path}: {actual}")
    return payload


def parse_utc(value: str) -> str:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError(f"timestamp lacks timezone: {value}")
    return parsed.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_rows(blob: bytes, source: str) -> list[dict[str, str]]:
    with gzip.GzipFile(fileobj=io.BytesIO(blob), mode="rb") as compressed:
        text = io.TextIOWrapper(compressed, encoding="utf-8", newline="")
        reader = csv.DictReader(text)
        if reader.fieldnames is None:
            raise ValueError(f"CSV has no header: {source}")
        return list(reader)


def key_for(row: dict[str, str]) -> tuple[str, str, str, str]:
    return (
        row["station"],
        row["fold_id"],
        row["event_local_date"],
        parse_utc(row["decision_time_utc"]),
    )


def numeric(row: dict[str, str], name: str, *, allow_missing: bool = False) -> float | None:
    value = row.get(name, "")
    if value is None or value.strip() == "":
        if allow_missing:
            return None
        raise ValueError(f"missing {name}")
    parsed = float(value)
    if not math.isfinite(parsed):
        if allow_missing:
            return None
        raise ValueError(f"non-finite {name}: {value}")
    return parsed


def unique_by_key(rows: list[dict[str, str]], source: str) -> dict[tuple[str, str, str, str], dict[str, str]]:
    result: dict[tuple[str, str, str, str], dict[str, str]] = {}
    for row in rows:
        key = key_for(row)
        if key in result:
            raise ValueError(f"duplicate key in {source}: {key}")
        result[key] = row
    return result


def canonical_key_hash(keys: set[tuple[str, str, str, str]]) -> str:
    serialized = "\n".join("|".join(key) for key in sorted(keys)).encode("utf-8")
    return hashlib.sha256(serialized).hexdigest()


def quantile(values: list[float], probability: float) -> float:
    ordered = sorted(values)
    position = (len(ordered) - 1) * probability
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def station_date_effects(
    row_deltas: list[tuple[str, str, float]],
) -> dict[str, list[float]]:
    grouped: dict[tuple[str, str], list[float]] = defaultdict(list)
    for station, event_date, delta in row_deltas:
        grouped[(station, event_date)].append(delta)
    by_station: dict[str, list[float]] = defaultdict(list)
    for (station, _event_date), deltas in grouped.items():
        by_station[station].append(sum(deltas) / len(deltas))
    for values in by_station.values():
        values.sort()
    return dict(by_station)


def bootstrap_mean(by_station: dict[str, list[float]], seed: int) -> dict[str, float]:
    if not by_station or any(not values for values in by_station.values()):
        raise ValueError("bootstrap requires at least one station-date per station")
    stations = sorted(by_station)
    rng = random.Random(seed)
    draws: list[float] = []
    for _ in range(BOOTSTRAP_REPLICATES):
        station_means = []
        for station in stations:
            values = by_station[station]
            station_means.append(sum(rng.choices(values, k=len(values))) / len(values))
        draws.append(sum(station_means) / len(station_means))
    return {
        "lower_95": quantile(draws, 0.025),
        "upper_95": quantile(draws, 0.975),
        "replicates": BOOTSTRAP_REPLICATES,
        "seed": seed,
    }


def score_estimand(
    rows: list[tuple[dict[str, str], float, float, bool]],
    seed: int,
) -> dict[str, Any]:
    # Each tuple contains the C1 row, the C1 score, the policy score, and
    # whether the policy used #53 rather than its C1 fallback.
    deltas: list[tuple[str, str, float]] = []
    c1_values: list[tuple[str, str, float]] = []
    policy_values: list[tuple[str, str, float]] = []
    for c1_row, c1_score, policy_score, _used_candidate in rows:
        station = c1_row["station"]
        event_date = c1_row["event_local_date"]
        deltas.append((station, event_date, policy_score - c1_score))
        c1_values.append((station, event_date, c1_score))
        policy_values.append((station, event_date, policy_score))

    date_deltas = station_date_effects(deltas)
    date_c1 = station_date_effects(c1_values)
    date_policy = station_date_effects(policy_values)
    station_names = sorted(date_deltas)
    if len(station_names) != 8:
        raise ValueError(f"expected eight stations, found {len(station_names)}")
    mean_delta = sum(sum(date_deltas[s]) / len(date_deltas[s]) for s in station_names) / len(station_names)
    mean_c1 = sum(sum(date_c1[s]) / len(date_c1[s]) for s in station_names) / len(station_names)
    mean_policy = sum(sum(date_policy[s]) / len(date_policy[s]) for s in station_names) / len(station_names)
    station_results: dict[str, Any] = {}
    for index, station in enumerate(station_names):
        effects = date_deltas[station]
        station_results[station] = {
            "paired_station_dates": len(effects),
            "mean_delta_f": sum(effects) / len(effects),
            "ci95": bootstrap_mean({station: effects}, seed + 1000 + index),
        }
    return {
        "c1_equal_station_date_crps_f": mean_c1,
        "policy_equal_station_date_crps_f": mean_policy,
        "policy_minus_c1_crps_f": mean_delta,
        "ci95": bootstrap_mean(date_deltas, seed),
        "station_effects": station_results,
        "station_dates": {station: len(date_deltas[station]) for station in station_names},
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--preflight-only", action="store_true")
    mode.add_argument("--score", action="store_true")
    args = parser.parse_args()

    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    inputs = config["inputs"]
    for supporting in config["supporting_artifacts"].values():
        git_blob(supporting["commit"], supporting["path"], supporting["sha256"])
    candidate_blob = git_blob(
        inputs["candidate_predictions"]["commit"],
        inputs["candidate_predictions"]["path"],
        inputs["candidate_predictions"]["sha256"],
    )
    c1_blob = git_blob(
        inputs["c1_predictions"]["commit"],
        inputs["c1_predictions"]["path"],
        inputs["c1_predictions"]["sha256"],
    )
    candidate_rows = load_rows(candidate_blob, "#53")
    c1_rows = load_rows(c1_blob, "C1")
    candidate = unique_by_key(candidate_rows, "#53")
    c1 = unique_by_key(c1_rows, "C1")

    candidate_keys = set(candidate)
    c1_keys = set(c1)
    common = candidate_keys & c1_keys
    c1_only = c1_keys - candidate_keys
    candidate_only = candidate_keys - c1_keys
    label_mismatches = []
    local_time_mismatches = []
    valid_candidate_keys = set()
    for key in common:
        candidate_label = numeric(candidate[key], "label_f")
        c1_label = numeric(c1[key], "label_max_temp_f")
        if abs(candidate_label - c1_label) > 1e-9:
            label_mismatches.append(key)
        if candidate[key]["local_time"] != c1[key]["local_time"]:
            local_time_mismatches.append(key)
        score = numeric(candidate[key], "composite_crps_f", allow_missing=True)
        if score is not None:
            if score < 0:
                raise ValueError(f"negative #53 CRPS at {key}")
            valid_candidate_keys.add(key)

    if label_mismatches or local_time_mismatches:
        raise ValueError(
            f"key alignment failed: label mismatches={len(label_mismatches)}, "
            f"local-time mismatches={len(local_time_mismatches)}"
        )
    for key, row in c1.items():
        if numeric(row, "full_crps_degf") < 0:
            raise ValueError(f"negative C1 CRPS at {key}")

    common_keys = common & valid_candidate_keys
    all_c1_keys = c1_keys
    required_stations = set(config["required_stations"])
    if set(key[0] for key in c1_keys) != required_stations:
        raise ValueError("C1 station set differs from frozen required set")
    if set(key[0] for key in common_keys) != required_stations:
        raise ValueError("valid common-key station support differs from frozen required set")
    preflight = {
        "candidate_rows": len(candidate),
        "c1_rows": len(c1),
        "common_keys": len(common),
        "valid_candidate_common_keys": len(common_keys),
        "c1_only_keys_fallback": len(c1_only),
        "candidate_only_keys_excluded": len(candidate_only),
        "candidate_coverage_of_c1_keys": len(valid_candidate_keys & c1_keys) / len(c1_keys),
        "candidate_key_sha256": canonical_key_hash(candidate_keys),
        "c1_key_sha256": canonical_key_hash(c1_keys),
        "common_key_sha256": canonical_key_hash(common),
        "labels_match_on_common_keys": True,
        "local_times_match_on_common_keys": True,
    }
    expected = config["expected_counts"]
    if not common_keys:
        raise ValueError("no valid common prediction keys")
    for name, actual in (("candidate_rows", len(candidate)), ("c1_rows", len(c1))):
        if actual != expected[name]:
            raise ValueError(f"expected {name}={expected[name]}, got {actual}")
    if args.preflight_only:
        print(json.dumps({"preflight": "PASS", **preflight}, indent=2, sort_keys=True))
        return 0

    common_rows: list[tuple[dict[str, str], float, float, bool]] = []
    all_key_rows: list[tuple[dict[str, str], float, float, bool]] = []
    local_time_rows: dict[str, list[float]] = defaultdict(list)
    local_time_coverage: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    station_coverage: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for key, c1_row in c1.items():
        c1_score = numeric(c1_row, "full_crps_degf")
        candidate_row = candidate.get(key)
        candidate_score = None if candidate_row is None else numeric(
            candidate_row, "composite_crps_f", allow_missing=True
        )
        used_candidate = candidate_score is not None and candidate_score >= 0
        policy_score = candidate_score if used_candidate else c1_score
        all_key_rows.append((c1_row, c1_score, float(policy_score), used_candidate))
        station_coverage[c1_row["station"]][1] += 1
        local_time_coverage[c1_row["local_time"]][1] += 1
        if used_candidate:
            station_coverage[c1_row["station"]][0] += 1
            local_time_coverage[c1_row["local_time"]][0] += 1
            local_time_rows[c1_row["local_time"]].append(float(candidate_score - c1_score))
            common_rows.append((c1_row, c1_score, float(candidate_score), True))
        else:
            local_time_rows[c1_row["local_time"]].append(0.0)

    if len(common_rows) != len(common_keys):
        raise ValueError("common-key score count changed between preflight and scoring")
    common_result = score_estimand(common_rows, BOOTSTRAP_SEED)
    all_key_result = score_estimand(all_key_rows, BOOTSTRAP_SEED + 1)
    point_improving_stations = sum(
        1 for result in all_key_result["station_effects"].values()
        if result["mean_delta_f"] < 0
    )
    any_material_adverse_station = any(
        result["ci95"]["lower_95"] > 0.01
        for result in all_key_result["station_effects"].values()
    )
    coverage = len(valid_candidate_keys & c1_keys) / len(c1_keys)
    gates = {
        "common_delta_at_most_minus_0_01f": common_result["policy_minus_c1_crps_f"] <= -0.01,
        "all_key_delta_at_most_minus_0_01f": all_key_result["policy_minus_c1_crps_f"] <= -0.01,
        "common_ci95_below_zero": common_result["ci95"]["upper_95"] < 0,
        "all_key_ci95_below_zero": all_key_result["ci95"]["upper_95"] < 0,
        "at_least_six_stations_improve": point_improving_stations >= 6,
        "no_station_ci_wholly_worse_than_plus_0_01f": not any_material_adverse_station,
        "candidate_coverage_at_least_90pct": coverage >= 0.90,
    }
    decision = (
        "DEVELOPMENT_POSITIVE_FRESH_CONFIRMATION_ONLY"
        if all(gates.values())
        else "NO_ADVANCE"
    )
    summary = {
        "experiment_id": config["experiment_id"],
        "board_task": config["board_task"],
        "input_commits": {
            "candidate": inputs["candidate_predictions"]["commit"],
            "c1": inputs["c1_predictions"]["commit"],
        },
        "preflight": preflight,
        "common_key_estimand": common_result,
        "all_c1_key_fallback_estimand": all_key_result,
        "coverage": {
            "candidate_coverage": coverage,
            "fallback_rows": len(c1_only) + (len(common) - len(common_keys)),
            "by_station": {
                station: {"candidate_rows": counts[0], "c1_rows": counts[1], "coverage": counts[0] / counts[1]}
                for station, counts in sorted(station_coverage.items())
            },
            "by_local_time": {
                local_time: {
                    "candidate_rows": counts[0],
                    "c1_rows": counts[1],
                    "coverage": counts[0] / counts[1],
                    "mean_delta_f": sum(local_time_rows[local_time]) / len(local_time_rows[local_time]),
                }
                for local_time, counts in sorted(local_time_coverage.items())
            },
        },
        "gates": gates,
        "decision": decision,
        "market_prices_quotes_or_payouts_used": False,
        "data_collection_or_refit": False,
        "exposure": "exposed retrospective development evidence only",
    }
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = OUTPUT_PATH.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(OUTPUT_PATH)
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
