#!/usr/bin/env python3
"""Score frozen R6 #55 probabilities against corrected C1 and Kalshi midpoint."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

EXPERIMENT_ID = "researcher2_r6_asymmetric_market_rps_v1"
CANDIDATE_COMMIT = "92b3c69d7976d076fd79ca1ed082db04746cead1"
CANDIDATE_PATH = "reports/research/researcher6_asymmetric_logistic_v1/scored/predictions.csv.gz"
CANDIDATE_SHA256 = "88450c3bb59007c3967d83483cd8d678f809133a5cbaa3c817446e7cf532bb46"
CANDIDATE_BYTES = 2_768_389
CANDIDATE_ROWS = 42_657
BENCHMARK_COMMIT = "79768185f2a97ed9381e2f9e6b3c033eff791c9a"
BENCHMARK_PATH = "reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz"
BENCHMARK_SHA256 = "0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77"
BENCHMARK_BYTES = 16_518_194
BENCHMARK_ROWS = 31_412
EXPECTED_OVERLAP = 29_979
EXPECTED_FALLBACK = 1_433
STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
KEYS = ["station", "event_local_date", "decision_time_utc"]
CANDIDATE_KEYS = KEYS + ["fold_id"]
SKEW_GRID = (-0.45, -0.30, -0.15, 0.0, 0.15, 0.30, 0.45)
BOOTSTRAP_SEED = 20260911
BOOTSTRAP_REPLICATES = 20_000
BASELINE_C1_RPS = 0.08820384644044978
BASELINE_MARKET_RPS = 0.05653957119684724
REGISTRY_PATH = Path("experiments/registry/researcher2_r6_asymmetric_market_rps_v1.json")
OUT_PATH = Path("reports/research/researcher2_r6_asymmetric_market_rps_v1/AUDIT.json")


def git_blob(root: Path, commit: str, path: str) -> bytes:
    result = subprocess.run(
        ["git", "show", f"{commit}:{path}"], cwd=root, check=True,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    return result.stdout


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def verify_blob(root: Path, commit: str, path: str, expected_sha: str,
                expected_bytes: int, label: str) -> bytes:
    blob = git_blob(root, commit, path)
    if len(blob) != expected_bytes or sha256(blob) != expected_sha:
        raise ValueError(f"{label} byte count or SHA-256 mismatch")
    return blob


def committed_protocol(root: Path) -> dict[str, Any]:
    status = subprocess.run(
        ["git", "status", "--porcelain"], cwd=root, check=True,
        capture_output=True, text=True,
    ).stdout
    if status.strip():
        raise ValueError("scoring requires a clean committed worktree")
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=root, check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    registry_bytes = git_blob(root, head, REGISTRY_PATH.as_posix())
    script_bytes = git_blob(root, head, "scripts/research/evaluate_researcher2_r6_asymmetric_market_rps_v1.py")
    registry = json.loads(registry_bytes)
    if registry.get("experiment_id") != EXPERIMENT_ID or registry.get("status") != "PREDECLARED":
        raise ValueError("registry is not the committed pre-score declaration")
    expected_scorer_sha = registry.get("scorer", {}).get("sha256")
    if expected_scorer_sha != sha256(script_bytes):
        raise ValueError("committed scorer does not match frozen registry")
    return {"head": head, "registry_sha256": sha256(registry_bytes),
            "scorer_sha256": sha256(script_bytes), "registry": registry}


def normalize_keys(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    out["station"] = out["station"].astype(str)
    out["event_local_date"] = out["event_local_date"].astype(str)
    out["decision_time_utc"] = pd.to_datetime(out["decision_time_utc"], utc=True, errors="raise")
    return out


def parse_probability_vector(token: Any, label: str) -> list[float]:
    try:
        values = [float(part) for part in str(token).split("|")]
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} is not a pipe-delimited probability vector") from exc
    validate_probability_vector(values, label)
    return values


def validate_probability_vector(values: list[float], label: str) -> None:
    if len(values) != 6:
        raise ValueError(f"{label} must contain six ordered probabilities")
    if not all(math.isfinite(value) for value in values):
        raise ValueError(f"{label} contains a nonfinite probability")
    if min(values) < -1e-12 or max(values) > 1.0 + 1e-12:
        raise ValueError(f"{label} contains a probability outside [0,1]")
    if not math.isclose(sum(values), 1.0, rel_tol=0.0, abs_tol=2e-9):
        raise ValueError(f"{label} does not sum to one")


def split_logistic_survival(location: float, scale: float, skew: float, threshold: int) -> float:
    if not all(math.isfinite(value) for value in (location, scale, skew)) or scale <= 0:
        raise ValueError("location, positive scale, and skew must be finite")
    if skew not in SKEW_GRID:
        raise ValueError("selected skew is outside the frozen grid")
    denominator = scale * (1.0 + skew if threshold < location else 1.0 - skew)
    z = (location - threshold) / denominator
    if z >= 0.0:
        return 1.0 / (1.0 + math.exp(-z))
    exp_z = math.exp(z)
    return exp_z / (1.0 + exp_z)


def candidate_bracket_probabilities(location: float, scale: float, skew: float,
                                    row: Any) -> list[float]:
    kinds = str(row["contract_strike_types"]).split("|")
    floors = str(row["contract_floor_strikes"]).split("|")
    caps = str(row["contract_cap_strikes"]).split("|")
    if not (len(kinds) == len(floors) == len(caps) == 6):
        raise ValueError("benchmark row must define six ordered contracts")
    values: list[float] = []
    for kind, floor_token, cap_token in zip(kinds, floors, caps, strict=True):
        kind = kind.lower()
        floor = None if floor_token.strip().lower() in {"none", "nan", "null", ""} else int(round(float(floor_token)))
        cap = None if cap_token.strip().lower() in {"none", "nan", "null", ""} else int(round(float(cap_token)))
        if kind == "less" and cap is not None:
            value = 1.0 - split_logistic_survival(location, scale, skew, cap)
        elif kind == "between" and floor is not None and cap is not None:
            value = split_logistic_survival(location, scale, skew, floor) - split_logistic_survival(location, scale, skew, cap + 1)
        elif kind == "greater" and floor is not None:
            value = split_logistic_survival(location, scale, skew, floor + 1)
        else:
            raise ValueError(f"invalid contract bracket: {kind}")
        values.append(value)
    if min(values) < -1e-12:
        raise ValueError("candidate bracket distribution has negative mass")
    values = [max(0.0, value) for value in values]
    validate_probability_vector(values, "candidate bracket distribution")
    return values


def ranked_probability_score(probabilities: list[float], winner: int) -> float:
    if not 0 <= winner < 6:
        raise ValueError("winner index must be in [0,5]")
    cumulative = 0.0
    score = 0.0
    for index in range(5):
        cumulative += probabilities[index]
        score += (cumulative - float(winner <= index)) ** 2
    return score / 5.0


def equal_station_date_means(frame: pd.DataFrame, columns: list[str]) -> dict[str, Any]:
    daily = frame.groupby(["station", "event_local_date"], sort=True)[columns].mean().reset_index()
    station_means = daily.groupby("station", sort=True)[columns].mean()
    if tuple(station_means.index) != tuple(sorted(STATIONS)):
        raise ValueError("all eight frozen stations must remain represented")
    means = station_means.mean(axis=0)
    return {
        "station_date_count": int(len(daily)),
        "equal_station_date_means": {column: float(means[column]) for column in columns},
        "station_means": {
            str(station): {column: float(values[column]) for column in columns}
            for station, values in station_means.iterrows()
        },
    }


def stratified_bootstrap(frame: pd.DataFrame, columns: list[str]) -> dict[str, list[float]]:
    daily = frame.groupby(["station", "event_local_date"], sort=True)[columns].mean().reset_index()
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    station_draws = []
    for station in sorted(STATIONS):
        values = daily.loc[daily["station"].eq(station), columns].to_numpy(dtype=float)
        if values.size == 0:
            raise ValueError(f"no station-date samples for {station}")
        indices = rng.integers(0, len(values), size=(BOOTSTRAP_REPLICATES, len(values)))
        station_draws.append(values[indices].mean(axis=1))
    draws = np.mean(np.stack(station_draws, axis=0), axis=0)
    return {
        column: [float(value) for value in np.quantile(draws[:, index], [0.025, 0.975])]
        for index, column in enumerate(columns)
    }


def station_intervals(frame: pd.DataFrame, column: str) -> dict[str, list[float]]:
    daily = frame.groupby(["station", "event_local_date"], sort=True)[column].mean().reset_index()
    intervals: dict[str, list[float]] = {}
    for station in sorted(STATIONS):
        values = daily.loc[daily["station"].eq(station), column].to_numpy(dtype=float)
        seed_offset = int(hashlib.sha256(station.encode("utf-8")).hexdigest()[:8], 16)
        rng = np.random.default_rng(BOOTSTRAP_SEED + seed_offset)
        indices = rng.integers(0, len(values), size=(BOOTSTRAP_REPLICATES, len(values)))
        draws = values[indices].mean(axis=1)
        intervals[station] = [float(value) for value in np.quantile(draws, [0.025, 0.975])]
    return intervals


def subgroup_means(frame: pd.DataFrame, columns: list[str], group_column: str) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, subset in frame.groupby(group_column, sort=True, dropna=False):
        daily = subset.groupby(["station", "event_local_date"], sort=True)[columns].mean().reset_index()
        station_means = daily.groupby("station", sort=True)[columns].mean()
        result[str(key)] = {
            "decision_rows": int(len(subset)),
            "station_count": int(len(station_means)),
            "equal_station_date_means": {
                column: float(station_means[column].mean()) for column in columns
            },
        }
    return result


def run(root: Path, output_path: Path) -> dict[str, Any]:
    protocol = committed_protocol(root)
    candidate_blob = verify_blob(root, CANDIDATE_COMMIT, CANDIDATE_PATH,
                                 CANDIDATE_SHA256, CANDIDATE_BYTES, "R6 #55 candidate")
    benchmark_blob = verify_blob(root, BENCHMARK_COMMIT, BENCHMARK_PATH,
                                 BENCHMARK_SHA256, BENCHMARK_BYTES, "corrected benchmark")
    candidate_columns = CANDIDATE_KEYS + ["b_location_f", "candidate_location_f", "b_scale_f", "selected_skew"]
    candidate = pd.read_csv(io.BytesIO(candidate_blob), compression="gzip",
                            usecols=candidate_columns, low_memory=False)
    benchmark_columns = KEYS + [
        "contract_strike_types", "contract_floor_strikes", "contract_cap_strikes",
        "winner_index", "c1_fixed_probabilities", "c1_fixed_rps",
        "market_probabilities", "market_rps", "local_time_band",
    ]
    benchmark = pd.read_csv(io.BytesIO(benchmark_blob), compression="gzip",
                            usecols=benchmark_columns, low_memory=False)
    candidate = normalize_keys(candidate)
    benchmark = normalize_keys(benchmark)
    if len(candidate) != CANDIDATE_ROWS or len(benchmark) != BENCHMARK_ROWS:
        raise ValueError("frozen input row count mismatch")
    if candidate.duplicated(CANDIDATE_KEYS).any() or candidate.duplicated(KEYS).any():
        raise ValueError("candidate decision keys are not unique")
    if benchmark.duplicated(KEYS).any():
        raise ValueError("benchmark decision keys are not unique")
    if set(benchmark["station"].unique()) != set(STATIONS):
        raise ValueError("benchmark station set differs from frozen scope")
    if set(candidate["station"].unique()) != set(STATIONS):
        raise ValueError("candidate station set differs from frozen scope")
    if not np.allclose(candidate["candidate_location_f"].to_numpy(dtype=float),
                       candidate["b_location_f"].to_numpy(dtype=float), rtol=0.0, atol=1e-12):
        raise ValueError("R6 #55 changed the frozen B location")
    skew_values = set(pd.to_numeric(candidate["selected_skew"], errors="raise").unique())
    if not skew_values.issubset(set(SKEW_GRID)):
        raise ValueError("R6 #55 selected skew outside the frozen seven-value grid")

    joined = benchmark.merge(candidate, on=KEYS, how="left", validate="one_to_one", indicator=True)
    overlap = int(joined["_merge"].eq("both").sum())
    fallback_count = int(joined["_merge"].eq("left_only").sum())
    fallback_by_station = joined.loc[joined["_merge"].eq("left_only")].groupby("station").size().to_dict()
    fallback_by_station = {str(key): int(value) for key, value in sorted(fallback_by_station.items())}
    if overlap != EXPECTED_OVERLAP or fallback_count != EXPECTED_FALLBACK:
        raise ValueError("candidate overlap/fallback count differs from the frozen census")
    if fallback_by_station != {"KLAX": EXPECTED_FALLBACK}:
        raise ValueError("fallback station coverage differs from the frozen census")

    c1_scores: list[float] = []
    market_scores: list[float] = []
    candidate_scores: list[float] = []
    for r in joined.to_dict(orient="records"):
        winner = int(r["winner_index"])
        c1_vector = parse_probability_vector(r["c1_fixed_probabilities"], "C1 probability")
        market_vector = parse_probability_vector(r["market_probabilities"], "midpoint probability")
        c1_score = ranked_probability_score(c1_vector, winner)
        market_score = ranked_probability_score(market_vector, winner)
        if not math.isclose(c1_score, float(r["c1_fixed_rps"]), rel_tol=0.0, abs_tol=2e-12):
            raise ValueError("row-level corrected C1 RPS does not reconstruct")
        if not math.isclose(market_score, float(r["market_rps"]), rel_tol=0.0, abs_tol=2e-12):
            raise ValueError("row-level midpoint RPS does not reconstruct")
        if r["_merge"] == "both":
            candidate_vector = candidate_bracket_probabilities(
                float(r["b_location_f"]), float(r["b_scale_f"]),
                float(r["selected_skew"]), r,
            )
        else:
            candidate_vector = c1_vector.copy()
        candidate_score = ranked_probability_score(candidate_vector, winner)
        if not math.isfinite(candidate_score) or not 0.0 <= candidate_score <= 1.0:
            raise ValueError("candidate RPS outside [0,1]")
        c1_scores.append(c1_score)
        market_scores.append(market_score)
        candidate_scores.append(candidate_score)

    joined["c1_rps_rebuilt"] = c1_scores
    joined["market_rps_rebuilt"] = market_scores
    joined["policy_rps"] = candidate_scores
    joined["policy_minus_c1"] = joined["policy_rps"] - joined["c1_rps_rebuilt"]
    joined["policy_minus_market"] = joined["policy_rps"] - joined["market_rps_rebuilt"]
    joined["tail_class"] = np.where(joined["winner_index"].astype(int).isin([0, 5]), "open_tail", "interior")

    c1_mean = equal_station_date_means(joined, ["c1_rps_rebuilt"])["equal_station_date_means"]["c1_rps_rebuilt"]
    market_mean = equal_station_date_means(joined, ["market_rps_rebuilt"])["equal_station_date_means"]["market_rps_rebuilt"]
    if not math.isclose(c1_mean, BASELINE_C1_RPS, rel_tol=0.0, abs_tol=2e-12):
        raise ValueError(f"C1 baseline failed reproduction: {c1_mean}")
    if not math.isclose(market_mean, BASELINE_MARKET_RPS, rel_tol=0.0, abs_tol=2e-12):
        raise ValueError(f"midpoint baseline failed reproduction: {market_mean}")

    all_means = equal_station_date_means(joined, ["policy_rps", "c1_rps_rebuilt", "market_rps_rebuilt", "policy_minus_c1", "policy_minus_market"])
    all_intervals = stratified_bootstrap(joined, ["policy_minus_c1", "policy_minus_market"])
    station_effects: dict[str, Any] = {}
    station_delta_ci = station_intervals(joined, "policy_minus_c1")
    station_means = all_means["station_means"]
    for station in STATIONS:
        station_effects[station] = {
            "station_dates": int(joined.loc[joined["station"].eq(station), "event_local_date"].nunique()),
            "candidate_minus_c1": station_means[station]["policy_minus_c1"],
            "candidate_minus_midpoint": station_means[station]["policy_minus_market"],
            "candidate_minus_c1_ci95": station_delta_ci[station],
            "fallback_decisions": int(fallback_by_station.get(station, 0)),
        }
    station_wins = sum(station_effects[s]["candidate_minus_c1"] < 0 for s in STATIONS)
    no_significant_station_regression = all(station_delta_ci[s][0] <= 0 for s in STATIONS)
    candidate_c1_gate = (
        all_intervals["policy_minus_c1"][1] < 0.0
        and station_wins >= 6
        and no_significant_station_regression
    )
    market_beat_gate = all_intervals["policy_minus_market"][1] < 0.0

    valid = joined.loc[joined["_merge"].eq("both")].copy()
    valid_summary = equal_station_date_means(valid, ["policy_rps", "c1_rps_rebuilt", "market_rps_rebuilt", "policy_minus_c1", "policy_minus_market"])
    valid_ci = stratified_bootstrap(valid, ["policy_minus_c1", "policy_minus_market"])
    clock_summary = subgroup_means(joined, ["policy_rps", "c1_rps_rebuilt", "market_rps_rebuilt", "policy_minus_c1", "policy_minus_market"], "local_time_band")
    tail_summary = subgroup_means(joined, ["policy_rps", "c1_rps_rebuilt", "market_rps_rebuilt", "policy_minus_c1", "policy_minus_market"], "tail_class")

    if market_beat_gate:
        verdict = "INFORMATIONAL_MIDPOINT_RPS_PASS_REQUIRES_FRESH_EXECUTION_CONFIRMATION"
    elif candidate_c1_gate:
        verdict = "C1_SCORE_IMPROVEMENT_ONLY_MARKET_BEAT_FAILED"
    else:
        verdict = "NO_ADVANCE"
    result = {
        "schema_version": 1,
        "experiment_id": EXPERIMENT_ID,
        "status": "SCORING_COMPLETE",
        "verdict": verdict,
        "protocol": {
            "committed_head": protocol["head"],
            "registry_sha256": protocol["registry_sha256"],
            "scorer_sha256": protocol["scorer_sha256"],
        },
        "inputs": {
            "candidate_commit": CANDIDATE_COMMIT,
            "candidate_path": CANDIDATE_PATH,
            "candidate_sha256": CANDIDATE_SHA256,
            "candidate_rows": CANDIDATE_ROWS,
            "benchmark_commit": BENCHMARK_COMMIT,
            "benchmark_path": BENCHMARK_PATH,
            "benchmark_sha256": BENCHMARK_SHA256,
            "benchmark_rows": BENCHMARK_ROWS,
        },
        "coverage": {
            "benchmark_decisions": BENCHMARK_ROWS,
            "benchmark_station_dates": all_means["station_date_count"],
            "candidate_exact_matches": overlap,
            "c1_fallback_decisions": fallback_count,
            "fallback_fraction": fallback_count / BENCHMARK_ROWS,
            "fallback_by_station": fallback_by_station,
            "stations": list(STATIONS),
        },
        "baseline_reproduction": {
            "c1_rps": c1_mean,
            "market_midpoint_rps": market_mean,
            "expected_absolute_tolerance": 2e-12,
            "candidate_only_columns_loaded": ["b_location_f", "b_scale_f", "selected_skew"],
            "candidate_labels_or_saved_crps_used": False,
        },
        "all_key_policy": {
            "equal_station_date_means": all_means["equal_station_date_means"],
            "paired_station_stratified_ci95": all_intervals,
            "station_point_wins_vs_c1": station_wins,
            "no_significant_station_regression_vs_c1": no_significant_station_regression,
            "candidate_vs_c1_gate_passed": candidate_c1_gate,
            "informational_midpoint_beat_passed": market_beat_gate,
            "station_effects": station_effects,
        },
        "exact_match_only": {
            "candidate_rows": overlap,
            "station_dates": valid_summary["station_date_count"],
            "equal_station_date_means": valid_summary["equal_station_date_means"],
            "paired_station_stratified_ci95": valid_ci,
        },
        "fixed_diagnostics": {
            "local_time_band": clock_summary,
            "outcome_open_tails_vs_interior": tail_summary,
        },
        "uncertainty": {
            "method": "paired station-stratified bootstrap of station-dates",
            "replicates": BOOTSTRAP_REPLICATES,
            "seed": BOOTSTRAP_SEED,
        },
        "limits": [
            "Exposed retrospective ACIS-proxy outcomes; no fresh confirmation.",
            "Historical normalized midpoint probabilities are informational, not executable quotes.",
            "Candidate source-ready timing and exact event-specific settlement lineage are unverified.",
            "No fees, spread, slippage, latency, queue position, fills, liquidity, capital or risk evaluation.",
            "No weather or market data collected; no refit, tuning, or row-level joined artifact written.",
        ],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return result


def self_test() -> None:
    def logistic(z: float) -> float:
        return 1.0 / (1.0 + math.exp(-z))
    for threshold in range(50, 90):
        actual = split_logistic_survival(69.0, 3.0, 0.0, threshold)
        expected = logistic((69.0 - threshold) / 3.0)
        if not math.isclose(actual, expected, rel_tol=0.0, abs_tol=1e-15):
            raise AssertionError("zero skew must reproduce symmetric B survival")
    contract = {
        "contract_strike_types": "less|between|between|between|between|greater",
        "contract_floor_strikes": "None|50|60|70|80|89",
        "contract_cap_strikes": "50|59|69|79|89|None",
    }
    vector = candidate_bracket_probabilities(69.0, 3.0, 0.15, contract)
    if not math.isclose(sum(vector), 1.0, rel_tol=0.0, abs_tol=1e-12):
        raise AssertionError("six bracket probabilities must normalize")
    if any(value < 0.0 or value > 1.0 for value in vector):
        raise AssertionError("six bracket probabilities must be bounded")
    for winner in range(6):
        one_hot = [float(index == winner) for index in range(6)]
        if ranked_probability_score(one_hot, winner) != 0.0:
            raise AssertionError("RPS must be zero for a correct one-hot vector")
    print("self-test passed: symmetric limit, split logistic, bracket normalization, RPS")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--score", action="store_true", help="score only after preregistration is committed")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--output", type=Path, default=OUT_PATH)
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return
    if not args.score:
        parser.error("select --self-test or --score")
    result = run(args.root.resolve(), args.output)
    print(json.dumps({"experiment_id": EXPERIMENT_ID, "verdict": result["verdict"],
                      "all_key": result["all_key_policy"]["equal_station_date_means"],
                      "ci95": result["all_key_policy"]["paired_station_stratified_ci95"]}, indent=2))


if __name__ == "__main__":
    main()


