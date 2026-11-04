#!/usr/bin/env python3
"""Aggregate-only bracket RPS screen of the frozen GEFS task #2 candidate."""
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

EXPERIMENT_ID = "researcher2_gefs_shape_market_rps_v1"
CANDIDATE_COMMIT = "74b9ae4a13a85f371dfc1fcd77f7f9ab3971cf79"
CANDIDATE_PATH = "reports/research/gefs_member_shape_timing_v1/scored/predictions.csv.gz"
CANDIDATE_SHA256 = "dde9877d6c32a6df0c5feca6bc31a75b1f91aaf1aff5770b3695f92b2e416ea5"
CANDIDATE_BYTES = 3_090_811
CANDIDATE_ROWS = 42_657
BENCHMARK_COMMIT = "79768185f2a97ed9381e2f9e6b3c033eff791c9a"
BENCHMARK_PATH = "reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz"
BENCHMARK_SHA256 = "0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77"
BENCHMARK_BYTES = 16_518_194
BENCHMARK_ROWS = 31_412
EXPECTED_OVERLAP = 29_979
EXPECTED_FALLBACK = 1_433
EXPECTED_CANDIDATE_ONLY = 12_678
STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
KEYS = ["station", "event_local_date", "decision_time_utc"]
BOOTSTRAP_SEED = 20261104
BOOTSTRAP_REPLICATES = 20_000
BASELINE_C1_RPS = 0.08820384644044978
BASELINE_MARKET_RPS = 0.05653957119684724
REGISTRY_PATH = Path("experiments/registry/researcher2_gefs_shape_market_rps_v1.json")
SCRIPT_PATH = Path("scripts/research/evaluate_researcher2_gefs_shape_market_rps_v1.py")
OUT_PATH = Path("reports/research/researcher2_gefs_shape_market_rps_v1/AUDIT.json")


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
    script_bytes = git_blob(root, head, SCRIPT_PATH.as_posix())
    registry = json.loads(registry_bytes)
    if registry.get("experiment_id") != EXPERIMENT_ID or registry.get("status") != "PREDECLARED":
        raise ValueError("registry is not the committed pre-score declaration")
    expected_scorer_sha = registry.get("scorer", {}).get("sha256")
    if expected_scorer_sha != sha256(script_bytes):
        raise ValueError("committed scorer does not match frozen registry")
    return {
        "head": head,
        "registry_sha256": sha256(registry_bytes),
        "scorer_sha256": sha256(script_bytes),
        "registry": registry,
    }


def normalize_keys(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    out["station"] = out["station"].astype(str)
    out["event_local_date"] = out["event_local_date"].astype(str)
    out["decision_time_utc"] = pd.to_datetime(
        out["decision_time_utc"], utc=True, errors="raise"
    )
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


def logistic_survival(location: float, scale: float, threshold: int) -> float:
    if not math.isfinite(location) or not math.isfinite(scale) or scale <= 0:
        raise ValueError("candidate location and positive scale must be finite")
    z = (location - threshold) / scale
    if z >= 0.0:
        return 1.0 / (1.0 + math.exp(-z))
    exp_z = math.exp(z)
    return exp_z / (1.0 + exp_z)


def candidate_bracket_probabilities(location: float, scale: float,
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
            value = 1.0 - logistic_survival(location, scale, cap)
        elif kind == "between" and floor is not None and cap is not None:
            value = logistic_survival(location, scale, floor) - logistic_survival(location, scale, cap + 1)
        elif kind == "greater" and floor is not None:
            value = logistic_survival(location, scale, floor + 1)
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


def equal_station_date_means(frame: pd.DataFrame,
                             columns: list[str]) -> dict[str, Any]:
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


def stratified_bootstrap(frame: pd.DataFrame,
                         columns: list[str]) -> dict[str, list[float]]:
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


def subgroup_means(frame: pd.DataFrame, columns: list[str],
                   group_column: str) -> dict[str, Any]:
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
    candidate_blob = verify_blob(
        root, CANDIDATE_COMMIT, CANDIDATE_PATH,
        CANDIDATE_SHA256, CANDIDATE_BYTES, "task #2 candidate",
    )
    benchmark_blob = verify_blob(
        root, BENCHMARK_COMMIT, BENCHMARK_PATH,
        BENCHMARK_SHA256, BENCHMARK_BYTES, "corrected benchmark",
    )

    candidate_columns = KEYS + ["candidate_location_f", "candidate_scale_f"]
    candidate = pd.read_csv(
        io.BytesIO(candidate_blob), compression="gzip",
        usecols=candidate_columns, low_memory=False,
    )
    benchmark_columns = KEYS + [
        "contract_strike_types", "contract_floor_strikes", "contract_cap_strikes",
        "winner_index", "c1_fixed_probabilities", "c1_fixed_rps",
        "market_probabilities", "market_rps", "local_time_band",
    ]
    benchmark = pd.read_csv(
        io.BytesIO(benchmark_blob), compression="gzip",
        usecols=benchmark_columns, low_memory=False,
    )
    candidate = normalize_keys(candidate)
    benchmark = normalize_keys(benchmark)

    if len(candidate) != CANDIDATE_ROWS or len(benchmark) != BENCHMARK_ROWS:
        raise ValueError("frozen input row count mismatch")
    if candidate.duplicated(KEYS).any():
        raise ValueError("candidate decision keys are not unique")
    if benchmark.duplicated(KEYS).any():
        raise ValueError("benchmark decision keys are not unique")
    if set(benchmark["station"].unique()) != set(STATIONS):
        raise ValueError("benchmark station set differs from frozen scope")
    if set(candidate["station"].unique()) != set(STATIONS):
        raise ValueError("candidate station set differs from frozen scope")
    candidate_params = candidate[["candidate_location_f", "candidate_scale_f"]].to_numpy(dtype=float)
    if not np.isfinite(candidate_params).all() or (candidate_params[:, 1] <= 0).any():
        raise ValueError("candidate location/scale are invalid")

    joined = benchmark.merge(
        candidate, on=KEYS, how="left", validate="one_to_one", indicator=True
    )
    overlap = int(joined["_merge"].eq("both").sum())
    fallback_count = int(joined["_merge"].eq("left_only").sum())
    candidate_only = len(candidate.merge(benchmark[KEYS], on=KEYS, how="left", indicator=True)
                         .query("_merge == 'left_only'"))
    fallback_by_station = joined.loc[joined["_merge"].eq("left_only")].groupby("station").size().to_dict()
    fallback_by_station = {str(key): int(value) for key, value in sorted(fallback_by_station.items())}
    if (overlap != EXPECTED_OVERLAP or fallback_count != EXPECTED_FALLBACK
            or candidate_only != EXPECTED_CANDIDATE_ONLY):
        raise ValueError("candidate overlap/fallback counts differ from the frozen census")
    if fallback_by_station != {"KLAX": EXPECTED_FALLBACK}:
        raise ValueError("fallback station coverage differs from the frozen census")

    c1_scores: list[float] = []
    market_scores: list[float] = []
    candidate_scores: list[float] = []
    for row in joined.to_dict(orient="records"):
        winner = int(row["winner_index"])
        c1_vector = parse_probability_vector(row["c1_fixed_probabilities"], "C1 probability")
        market_vector = parse_probability_vector(row["market_probabilities"], "midpoint probability")
        c1_score = ranked_probability_score(c1_vector, winner)
        market_score = ranked_probability_score(market_vector, winner)
        if not math.isclose(c1_score, float(row["c1_fixed_rps"]), rel_tol=0.0, abs_tol=2e-12):
            raise ValueError("row-level corrected C1 RPS does not reconstruct")
        if not math.isclose(market_score, float(row["market_rps"]), rel_tol=0.0, abs_tol=2e-12):
            raise ValueError("row-level midpoint RPS does not reconstruct")
        if row["_merge"] == "both":
            candidate_vector = candidate_bracket_probabilities(
                float(row["candidate_location_f"]),
                float(row["candidate_scale_f"]),
                row,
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
    joined["winner_class"] = np.where(
        joined["winner_index"].astype(int).isin([0, 5]), "open_tail", "interior"
    )

    all_means = equal_station_date_means(
        joined,
        ["policy_rps", "c1_rps_rebuilt", "market_rps_rebuilt",
         "policy_minus_c1", "policy_minus_market"],
    )
    c1_mean = all_means["equal_station_date_means"]["c1_rps_rebuilt"]
    market_mean = all_means["equal_station_date_means"]["market_rps_rebuilt"]
    if not math.isclose(c1_mean, BASELINE_C1_RPS, rel_tol=0.0, abs_tol=2e-12):
        raise ValueError(f"C1 baseline failed reproduction: {c1_mean}")
    if not math.isclose(market_mean, BASELINE_MARKET_RPS, rel_tol=0.0, abs_tol=2e-12):
        raise ValueError(f"midpoint baseline failed reproduction: {market_mean}")

    all_intervals = stratified_bootstrap(joined, ["policy_minus_c1", "policy_minus_market"])
    station_c1_intervals = station_intervals(joined, "policy_minus_c1")
    station_market_intervals = station_intervals(joined, "policy_minus_market")
    station_effects: dict[str, Any] = {}
    for station in STATIONS:
        station_effects[station] = {
            "station_dates": int(joined.loc[joined["station"].eq(station), "event_local_date"].nunique()),
            "candidate_minus_c1": all_means["station_means"][station]["policy_minus_c1"],
            "candidate_minus_midpoint": all_means["station_means"][station]["policy_minus_market"],
            "candidate_minus_c1_nominal_interval95": station_c1_intervals[station],
            "candidate_minus_midpoint_nominal_interval95": station_market_intervals[station],
            "c1_fallback_decisions": int(fallback_by_station.get(station, 0)),
        }
    station_wins = sum(station_effects[s]["candidate_minus_c1"] < 0 for s in STATIONS)
    station_midpoint_wins = sum(station_effects[s]["candidate_minus_midpoint"] < 0 for s in STATIONS)

    exact = joined.loc[joined["_merge"].eq("both")].copy()
    exact_means = equal_station_date_means(
        exact,
        ["policy_rps", "c1_rps_rebuilt", "market_rps_rebuilt",
         "policy_minus_c1", "policy_minus_market"],
    )
    exact_intervals = stratified_bootstrap(
        exact, ["policy_minus_c1", "policy_minus_market"]
    )
    local_time = subgroup_means(
        joined,
        ["policy_rps", "c1_rps_rebuilt", "market_rps_rebuilt",
         "policy_minus_c1", "policy_minus_market"],
        "local_time_band",
    )
    winner_class = subgroup_means(
        joined,
        ["policy_rps", "c1_rps_rebuilt", "market_rps_rebuilt",
         "policy_minus_c1", "policy_minus_market"],
        "winner_class",
    )

    candidate_minus_market = all_means["equal_station_date_means"]["policy_minus_market"]
    candidate_minus_c1 = all_means["equal_station_date_means"]["policy_minus_c1"]
    if candidate_minus_market < 0.0:
        verdict = "LOWER_MIDPOINT_RPS_ON_EXPOSED_PANEL_ONLY"
    else:
        verdict = "NO_MIDPOINT_RPS_IMPROVEMENT_ON_EXPOSED_PANEL"
    result = {
        "schema_version": 1,
        "experiment_id": EXPERIMENT_ID,
        "status": "SCORING_COMPLETE_DESCRIPTIVE_ONLY",
        "verdict": verdict,
        "interpretation": (
            "Exposed historical development screen only. Nominal station-date "
            "bootstrap intervals do not constitute confirmatory inference."
        ),
        "protocol": {
            "committed_head": protocol["head"],
            "registry_sha256": protocol["registry_sha256"],
            "scorer_sha256": protocol["scorer_sha256"],
        },
        "inputs": {
            "candidate_commit": CANDIDATE_COMMIT,
            "candidate_path": CANDIDATE_PATH,
            "candidate_sha256": CANDIDATE_SHA256,
            "candidate_bytes": CANDIDATE_BYTES,
            "candidate_rows": CANDIDATE_ROWS,
            "benchmark_commit": BENCHMARK_COMMIT,
            "benchmark_path": BENCHMARK_PATH,
            "benchmark_sha256": BENCHMARK_SHA256,
            "benchmark_bytes": BENCHMARK_BYTES,
            "benchmark_rows": BENCHMARK_ROWS,
        },
        "coverage": {
            "benchmark_decisions": BENCHMARK_ROWS,
            "benchmark_station_dates": all_means["station_date_count"],
            "candidate_exact_matches": overlap,
            "c1_fallback_decisions": fallback_count,
            "candidate_keys_outside_benchmark": candidate_only,
            "fallback_fraction": fallback_count / BENCHMARK_ROWS,
            "fallback_by_station": fallback_by_station,
            "stations": list(STATIONS),
        },
        "baseline_reproduction": {
            "c1_rps": c1_mean,
            "normalized_midpoint_rps": market_mean,
            "expected_c1_rps": BASELINE_C1_RPS,
            "expected_midpoint_rps": BASELINE_MARKET_RPS,
            "absolute_tolerance": 2e-12,
            "candidate_labels_or_saved_crps_used": False,
        },
        "all_key_policy": {
            "equal_station_date_means": all_means["equal_station_date_means"],
            "paired_station_stratified_nominal_interval95": all_intervals,
            "station_point_wins_vs_c1": station_wins,
            "station_point_wins_vs_midpoint": station_midpoint_wins,
            "station_effects": station_effects,
        },
        "exact_match_only": {
            "candidate_rows": overlap,
            "station_dates": exact_means["station_date_count"],
            "equal_station_date_means": exact_means["equal_station_date_means"],
            "paired_station_stratified_nominal_interval95": exact_intervals,
        },
        "fixed_diagnostics": {
            "local_time_band": local_time,
            "open_tail_vs_interior_winner": winner_class,
        },
        "uncertainty": {
            "method": "paired station-stratified bootstrap of station-dates",
            "replicates": BOOTSTRAP_REPLICATES,
            "seed": BOOTSTRAP_SEED,
            "interpretation": "nominal descriptive intervals only; exposure and model search are not adjusted",
        },
        "limits": [
            "Candidate model and outcome panel are already exposed; this is not fresh confirmation.",
            "ACIS-proxy contract outcomes are not exact event-specific settlement certification.",
            "Historical normalized midpoint probabilities are informational, not executable quotes; quote matching can occur after the weather decision.",
            "Task #2 historical forecast availability is assumed rather than certified.",
            "No fees, spreads, slippage, latency, queue position, fills, liquidity, capital, risk, or prospective execution are evaluated.",
            "No new weather or market data were collected; no model refit or tuning occurred.",
            "No row-level joined candidate, label, or quote artifact was written.",
        ],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return result


def self_test() -> None:
    def logistic(z: float) -> float:
        return 1.0 / (1.0 + math.exp(-z))

    for threshold in range(45, 95):
        actual = logistic_survival(72.0, 3.5, threshold)
        expected = logistic((72.0 - threshold) / 3.5)
        if not math.isclose(actual, expected, rel_tol=0.0, abs_tol=1e-15):
            raise AssertionError("candidate logistic survival formula mismatch")

    contract = {
        "contract_strike_types": "less|between|between|between|between|greater",
        "contract_floor_strikes": "None|50|60|70|80|89",
        "contract_cap_strikes": "50|59|69|79|89|None",
    }
    vector = candidate_bracket_probabilities(72.0, 3.5, contract)
    if not math.isclose(sum(vector), 1.0, rel_tol=0.0, abs_tol=1e-12):
        raise AssertionError("candidate bracket distribution does not normalize")
    if any(value < 0.0 or value > 1.0 for value in vector):
        raise AssertionError("candidate bracket probability outside [0,1]")
    for winner in range(6):
        one_hot = [float(index == winner) for index in range(6)]
        if ranked_probability_score(one_hot, winner) != 0.0:
            raise AssertionError("RPS must be zero for a correct one-hot vector")
    print("self-test passed: logistic survival, bracket mapping, normalization, RPS")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--output", type=Path, default=OUT_PATH)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return
    result = run(args.root.resolve(), args.output)
    print(json.dumps({
        "experiment_id": EXPERIMENT_ID,
        "status": result["status"],
        "verdict": result["verdict"],
        "all_key_policy": result["all_key_policy"]["equal_station_date_means"],
        "coverage": result["coverage"],
    }, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()