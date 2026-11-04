#!/usr/bin/env python3
"""One locked RPS screen of task #59's saved distribution on existing rows."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import math
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

EXPERIMENT_ID = "researcher1_r7_composite_market_rps_v1"
REGISTRY = "experiments/registry/researcher1_r7_composite_market_rps_v1.json"
LOCK = "experiments/registry/researcher1_r7_composite_market_rps_v1_CANDIDATE_LOCK.json"
SCRIPT = "scripts/research/evaluate_r1_r7_composite_market_rps_v1.py"
OUT = "reports/research/r1_r7_composite_market_rps_v1/AUDIT.json"
BENCH_COMMIT = "79768185f2a97ed9381e2f9e6b3c033eff791c9a"
BENCH_PATH = "reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz"
BENCH_SHA = "0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77"
BENCH_BYTES = 16_518_194
BENCH_ROWS = 31_412
CANDIDATE_ROWS = 42_657
EXACT_MATCHES = 29_979
FALLBACKS = 1_433
BASE_C1 = 0.08820384644044978
BASE_MARKET = 0.05653957119684724
STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
KEYS = ["station", "event_local_date", "decision_time_utc"]
BOOTSTRAP_SEED = 20260911
BOOTSTRAP_DRAWS = 20_000


def git_blob(root: Path, commit: str, path: str) -> bytes:
    return subprocess.run(
        ["git", "show", f"{commit}:{path}"], cwd=root, check=True,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    ).stdout


def sha256(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


def verify_blob(root: Path, commit: str, path: str, digest: str,
                size: int, label: str) -> bytes:
    blob = git_blob(root, commit, path)
    if len(blob) != size or sha256(blob) != digest:
        raise ValueError(f"{label} committed bytes do not match the frozen identity")
    return blob


def committed_protocol(root: Path) -> tuple[dict[str, Any], dict[str, Any], str]:
    dirty = subprocess.run(
        ["git", "status", "--porcelain"], cwd=root, check=True,
        capture_output=True, text=True,
    ).stdout
    if dirty.strip():
        raise ValueError("scoring requires a clean committed worktree")
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=root, check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    registry_bytes = git_blob(root, head, REGISTRY)
    lock_bytes = git_blob(root, head, LOCK)
    script_bytes = git_blob(root, head, SCRIPT)
    registry = json.loads(registry_bytes)
    lock = json.loads(lock_bytes)
    if registry.get("experiment_id") != EXPERIMENT_ID:
        raise ValueError("wrong experiment registry")
    if registry.get("state") != "PREDECLARED_AWAITING_TASK_59_RESULT":
        raise ValueError("the pre-score registry state has changed")
    if registry.get("scorer", {}).get("sha256") != sha256(script_bytes):
        raise ValueError("committed scorer bytes do not match the predeclared SHA")
    if lock.get("experiment_id") != EXPERIMENT_ID or lock.get("status") != "READY":
        raise ValueError("task #59 candidate lock is not READY")
    if lock.get("locked_before_market_outcome_read") is not True:
        raise ValueError("candidate identity was not locked before market outcomes")
    if lock.get("task_59_disposition") != "ADVANCE_FRESH_CONFIRMATION_ONLY":
        raise ValueError("task #59 did not clear its original weather gate")
    required = ("task_59_result_commit", "candidate_sha256", "candidate_bytes",
                "candidate_rows", "task_59_metrics_sha256")
    if any(lock.get(name) in (None, "") for name in required):
        raise ValueError("candidate lock is missing a committed identity")
    if lock["candidate_path"] != registry["candidate"]["source_path"]:
        raise ValueError("candidate path differs between registry and lock")
    return registry, lock, head


def normalize_keys(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    out["station"] = out["station"].astype(str)
    out["event_local_date"] = out["event_local_date"].astype(str)
    out["decision_time_utc"] = pd.to_datetime(
        out["decision_time_utc"], utc=True, errors="raise"
    )
    return out


def parse_vector(token: Any, label: str) -> list[float]:
    try:
        values = [float(part) for part in str(token).split("|")]
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} is not a pipe-delimited probability vector") from exc
    if len(values) != 6 or not all(math.isfinite(x) for x in values):
        raise ValueError(f"{label} must contain six finite bracket probabilities")
    if min(values) < -1e-10 or max(values) > 1.0 + 1e-10:
        raise ValueError(f"{label} contains a value outside [0,1]")
    if not math.isclose(sum(values), 1.0, rel_tol=0.0, abs_tol=2e-8):
        raise ValueError(f"{label} does not sum to one")
    return values


def parse_survival(token: Any) -> list[float]:
    try:
        values = [float(part) for part in str(token).split("|")]
    except (TypeError, ValueError) as exc:
        raise ValueError("task #59 survival is not pipe-delimited numeric data") from exc
    if len(values) != 71 or not all(math.isfinite(x) for x in values):
        raise ValueError("task #59 must provide S(k) for every integer k=40..110")
    if min(values) < -1e-9 or max(values) > 1.0 + 1e-9:
        raise ValueError("task #59 survival values leave [0,1]")
    if any(values[i] + 1e-8 < values[i + 1] for i in range(len(values) - 1)):
        raise ValueError("task #59 survival is not nonincreasing")
    return values


def survival_at(values: list[float], threshold: int) -> float:
    if threshold < 40:
        return 1.0
    if threshold > 110:
        return 0.0
    return values[threshold - 40]


def bracket_probabilities(survival: list[float], row: Any) -> list[float]:
    kinds = str(row["contract_strike_types"]).split("|")
    floors = str(row["contract_floor_strikes"]).split("|")
    caps = str(row["contract_cap_strikes"]).split("|")
    if not (len(kinds) == len(floors) == len(caps) == 6):
        raise ValueError("benchmark row does not define six ordered contracts")
    result: list[float] = []
    for kind, floor_token, cap_token in zip(kinds, floors, caps, strict=True):
        kind = kind.lower()
        floor = None if floor_token.strip().lower() in {"none", "nan", "null", ""} else int(round(float(floor_token)))
        cap = None if cap_token.strip().lower() in {"none", "nan", "null", ""} else int(round(float(cap_token)))
        if kind == "less" and cap is not None:
            probability = 1.0 - survival_at(survival, cap)
        elif kind == "between" and floor is not None and cap is not None:
            probability = survival_at(survival, floor) - survival_at(survival, cap + 1)
        elif kind == "greater" and floor is not None:
            probability = survival_at(survival, floor + 1)
        else:
            raise ValueError(f"invalid contract bracket: {kind}")
        result.append(probability)
    if min(result) < -2e-8:
        raise ValueError("candidate bracket probabilities contain negative mass")
    result = [max(0.0, value) for value in result]
    parse_vector("|".join(map(str, result)), "candidate probabilities")
    return result


def rps(probabilities: list[float], winner: int) -> float:
    if not 0 <= winner < 6:
        raise ValueError("winner index must be between zero and five")
    cumulative = 0.0
    score = 0.0
    for index in range(5):
        cumulative += probabilities[index]
        score += (cumulative - float(winner <= index)) ** 2
    return score / 5.0


def daily_means(frame: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    return frame.groupby(["station", "event_local_date"], sort=True)[columns].mean().reset_index()


def summaries(frame: pd.DataFrame, columns: list[str]) -> dict[str, Any]:
    daily = daily_means(frame, columns)
    stations = daily.groupby("station", sort=True)[columns].mean()
    if set(stations.index) != set(STATIONS):
        raise ValueError("all eight frozen stations must remain in the scored population")
    return {
        "station_date_count": int(len(daily)),
        "equal_station_date_means": {c: float(stations[c].mean()) for c in columns},
        "station_means": {
            str(station): {c: float(row[c]) for c in columns}
            for station, row in stations.iterrows()
        },
    }


def bootstrap(frame: pd.DataFrame, columns: list[str]) -> tuple[dict[str, list[float]], dict[str, list[float]]]:
    daily = daily_means(frame, columns)
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    station_draws: list[np.ndarray] = []
    by_station: dict[str, dict[str, list[float]]] = {}
    for station in STATIONS:
        values = daily.loc[daily["station"].eq(station), columns].to_numpy(dtype=float)
        if values.size == 0:
            raise ValueError(f"missing station-date rows for {station}")
        indices = rng.integers(0, len(values), size=(BOOTSTRAP_DRAWS, len(values)))
        draws = values[indices].mean(axis=1)
        station_draws.append(draws)
        by_station[station] = {
            column: np.percentile(draws[:, j], [2.5, 97.5]).astype(float).tolist()
            for j, column in enumerate(columns)
        }
    pooled = np.stack(station_draws, axis=1).mean(axis=1)
    overall = {
        column: np.percentile(pooled[:, j], [2.5, 97.5]).astype(float).tolist()
        for j, column in enumerate(columns)
    }
    return overall, by_station


def subgroup_summary(frame: pd.DataFrame, key: str, columns: list[str]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for value, subset in frame.groupby(key, sort=True, dropna=False):
        daily = daily_means(subset, columns)
        station_means = daily.groupby("station", sort=True)[columns].mean()
        result[str(value)] = {
            "decisions": int(len(subset)),
            "station_dates": int(len(daily)),
            "stations": int(len(station_means)),
            "means_equal_over_present_stations": {
                column: float(station_means[column].mean()) for column in columns
            },
        }
    return result


def run(root: Path) -> dict[str, Any]:
    registry, lock, head = committed_protocol(root)
    candidate_blob = verify_blob(
        root, lock["task_59_result_commit"], lock["candidate_path"],
        lock["candidate_sha256"], int(lock["candidate_bytes"]), "task #59 predictions",
    )
    metrics_blob = verify_blob(
        root, lock["task_59_result_commit"], lock["task_59_metrics_path"],
        lock["task_59_metrics_sha256"], int(lock["task_59_metrics_bytes"]),
        "task #59 aggregate metrics",
    )
    benchmark_blob = verify_blob(
        root, BENCH_COMMIT, BENCH_PATH, BENCH_SHA, BENCH_BYTES, "market benchmark",
    )
    candidate = pd.read_csv(
        io.BytesIO(candidate_blob), compression="gzip",
        usecols=KEYS + ["fold_id", "composite_survival_40_to_110_f"],
    )
    benchmark_columns = KEYS + [
        "contract_strike_types", "contract_floor_strikes", "contract_cap_strikes",
        "winner_index", "c1_fixed_probabilities", "c1_fixed_rps",
        "market_probabilities", "market_rps", "local_time_band",
    ]
    benchmark = pd.read_csv(
        io.BytesIO(benchmark_blob), compression="gzip", usecols=benchmark_columns,
        low_memory=False,
    )
    candidate = normalize_keys(candidate)
    benchmark = normalize_keys(benchmark)
    if len(candidate) != CANDIDATE_ROWS or len(benchmark) != BENCH_ROWS:
        raise ValueError("frozen input row count mismatch")
    if candidate.duplicated(KEYS + ["fold_id"]).any() or candidate.duplicated(KEYS).any():
        raise ValueError("candidate decision keys are not unique")
    if benchmark.duplicated(KEYS).any():
        raise ValueError("benchmark decision keys are not unique")
    if set(candidate["station"]) != set(STATIONS) or set(benchmark["station"]) != set(STATIONS):
        raise ValueError("station population differs from the frozen eight-station scope")

    joined = benchmark.merge(candidate, on=KEYS, how="left", validate="one_to_one", indicator=True)
    overlap = int(joined["_merge"].eq("both").sum())
    fallback_count = int(joined["_merge"].eq("left_only").sum())
    if overlap != EXACT_MATCHES or fallback_count != FALLBACKS:
        raise ValueError("exact-match/fallback counts differ from the preregistered population")
    fallback_stations = sorted(joined.loc[joined["_merge"].eq("left_only"), "station"].unique().tolist())
    if fallback_stations != ["KLAX"]:
        raise ValueError("the exact C1 fallback population is not confined to KLAX")

    candidate_scores: list[float] = []
    c1_scores: list[float] = []
    market_scores: list[float] = []
    for row in joined.to_dict(orient="records"):
        winner = int(row["winner_index"])
        c1_vector = parse_vector(row["c1_fixed_probabilities"], "C1 probabilities")
        market_vector = parse_vector(row["market_probabilities"], "market midpoint probabilities")
        c1_score = rps(c1_vector, winner)
        market_score = rps(market_vector, winner)
        if not math.isclose(c1_score, float(row["c1_fixed_rps"]), rel_tol=0.0, abs_tol=2e-12):
            raise ValueError("corrected C1 baseline does not reconstruct")
        if not math.isclose(market_score, float(row["market_rps"]), rel_tol=0.0, abs_tol=2e-12):
            raise ValueError("historical midpoint baseline does not reconstruct")
        if row["_merge"] == "both":
            candidate_vector = bracket_probabilities(
                parse_survival(row["composite_survival_40_to_110_f"]), row,
            )
        else:
            candidate_vector = c1_vector
        candidate_scores.append(rps(candidate_vector, winner))
        c1_scores.append(c1_score)
        market_scores.append(market_score)

    joined["policy_rps"] = candidate_scores
    joined["c1_rps_rebuilt"] = c1_scores
    joined["market_rps_rebuilt"] = market_scores
    joined["policy_minus_c1"] = joined["policy_rps"] - joined["c1_rps_rebuilt"]
    joined["policy_minus_market"] = joined["policy_rps"] - joined["market_rps_rebuilt"]
    joined["tail_class"] = np.where(joined["winner_index"].astype(int).isin([0, 5]), "open_tail", "interior")

    all_columns = ["policy_rps", "c1_rps_rebuilt", "market_rps_rebuilt",
                   "policy_minus_c1", "policy_minus_market"]
    all_summary = summaries(joined, all_columns)
    if not math.isclose(all_summary["equal_station_date_means"]["c1_rps_rebuilt"], BASE_C1,
                        rel_tol=0.0, abs_tol=2e-12):
        raise ValueError("corrected C1 benchmark mean did not reproduce")
    if not math.isclose(all_summary["equal_station_date_means"]["market_rps_rebuilt"], BASE_MARKET,
                        rel_tol=0.0, abs_tol=2e-12):
        raise ValueError("market midpoint benchmark mean did not reproduce")
    all_ci, station_ci = bootstrap(joined, ["policy_minus_c1", "policy_minus_market"])
    station_means = all_summary["station_means"]
    station_wins = sum(station_means[s]["policy_minus_c1"] < 0 for s in STATIONS)
    no_wholly_adverse_station = all(station_ci[s]["policy_minus_c1"][0] <= 0 for s in STATIONS)
    c1_gate = all_ci["policy_minus_c1"][1] < 0 and station_wins >= 6 and no_wholly_adverse_station
    market_gate = all_ci["policy_minus_market"][1] < 0

    valid = joined.loc[joined["_merge"].eq("both")].copy()
    valid_summary = summaries(valid, all_columns)
    valid_ci, _ = bootstrap(valid, ["policy_minus_c1", "policy_minus_market"])
    if market_gate:
        verdict = "INFORMATIONAL_MIDPOINT_RPS_PASS_REQUIRES_FRESH_SETTLEMENT_AND_EXECUTION_CONFIRMATION"
    elif c1_gate:
        verdict = "C1_RPS_IMPROVEMENT_ONLY_MARKET_BEAT_FAILED"
    else:
        verdict = "NO_ADVANCE"

    return {
        "schema_version": 1,
        "experiment_id": EXPERIMENT_ID,
        "status": "SCORING_COMPLETE",
        "verdict": verdict,
        "protocol": {
            "score_commit": head,
            "registry_sha256": sha256(git_blob(root, head, REGISTRY)),
            "scorer_sha256": sha256(git_blob(root, head, SCRIPT)),
            "candidate_lock_sha256": sha256(git_blob(root, head, LOCK)),
        },
        "candidate": {
            "task_59_result_commit": lock["task_59_result_commit"],
            "path": lock["candidate_path"],
            "sha256": sha256(candidate_blob),
            "bytes": len(candidate_blob),
            "rows": len(candidate),
            "task_59_metrics_sha256": sha256(metrics_blob),
            "task_59_disposition": lock["task_59_disposition"],
        },
        "benchmark": {
            "commit": BENCH_COMMIT,
            "path": BENCH_PATH,
            "sha256": sha256(benchmark_blob),
            "bytes": len(benchmark_blob),
            "rows": len(benchmark),
            "station_dates": all_summary["station_date_count"],
            "stations": list(STATIONS),
            "candidate_exact_matches": overlap,
            "c1_fallbacks": fallback_count,
            "fallback_by_station": {"KLAX": fallback_count},
        },
        "baselines": {
            "c1_rps": all_summary["equal_station_date_means"]["c1_rps_rebuilt"],
            "market_midpoint_rps": all_summary["equal_station_date_means"]["market_rps_rebuilt"],
            "expected_c1_rps": BASE_C1,
            "expected_market_rps": BASE_MARKET,
            "reconstruction_tolerance": 2e-12,
        },
        "all_key_policy": {
            "equal_station_date_means": all_summary["equal_station_date_means"],
            "paired_station_stratified_ci95": all_ci,
            "station_effects": {
                s: {
                    "candidate_minus_c1": station_means[s]["policy_minus_c1"],
                    "candidate_minus_c1_ci95": station_ci[s]["policy_minus_c1"],
                    "candidate_minus_market": station_means[s]["policy_minus_market"],
                }
                for s in STATIONS
            },
            "station_point_wins_vs_c1": station_wins,
            "no_wholly_adverse_station_vs_c1": no_wholly_adverse_station,
            "c1_screen_passed": c1_gate,
            "historical_midpoint_screen_passed": market_gate,
        },
        "exact_match_only": {
            "rows": overlap,
            "equal_station_date_means": valid_summary["equal_station_date_means"],
            "paired_station_stratified_ci95": valid_ci,
        },
        "diagnostics": {
            "local_time_band": subgroup_summary(joined, "local_time_band",
                                                  ["policy_minus_c1", "policy_minus_market"]),
            "outcome_tail_class": subgroup_summary(joined, "tail_class",
                                                    ["policy_minus_c1", "policy_minus_market"]),
        },
        "limits": [
            "Historical ACIS proxy outcomes are exposed and are not bound to each event's final source record or Kalshi adjudication.",
            "Market midpoint is informational; this screen has no executable bid/ask, fees, spread, latency, fills, liquidity, or risk model.",
            "This candidate uses the same exposed outcome panel as prior R2 #62/#67 and R1 #66 evaluations; it is not independent confirmation.",
            "No new data were collected, no model was fit or tuned, and no joined row-level artifact was persisted.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--score", action="store_true", help="spend the one frozen score")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    args = parser.parse_args()
    if not args.score:
        parser.error("one-score budget requires --score")
    root = args.root.resolve()
    output = root / OUT
    if output.exists():
        raise SystemExit("one-score budget already used; refusing overwrite")
    result = run(root)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2, sort_keys=True)
        stream.write("\n")
    print(json.dumps({"status": result["status"], "verdict": result["verdict"],
                      "result_path": OUT}, sort_keys=True))


if __name__ == "__main__":
    main()
