#!/usr/bin/env python3
"""Score frozen R7 #53 contract probabilities with exact C1 fallback."""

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

EXPERIMENT_ID = "researcher2_r7_market_rps_fallback_v1"
CANDIDATE_COMMIT = "ac17457c97db5069acb16c74c2d8aba00fff6a4a"
CANDIDATE_PATH = "reports/research/researcher7_prequential_width_v1/scored/predictions.csv.gz"
CANDIDATE_SHA256 = "41dc2784d466a56ed46a03e4b52a604c6ebca05dcde7d69ff96f83de7e2a5264"
CANDIDATE_ROWS = 42657
BENCHMARK_COMMIT = "79768185f2a97ed9381e2f9e6b3c033eff791c9a"
BENCHMARK_PATH = "reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz"
BENCHMARK_SHA256 = "0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77"
BENCHMARK_ROWS = 31412
EXPECTED_OVERLAP = 29979
EXPECTED_FALLBACK = 1433
STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
KEYS = ["station", "event_local_date", "decision_time_utc"]
CANDIDATE_KEYS = KEYS + ["fold_id"]
BOOTSTRAP_SEED = 20260911
BOOTSTRAP_REPLICATES = 20_000
BASELINE_C1_RPS = 0.08820384644044978
BASELINE_MARKET_RPS = 0.05653957119684724
OUT_PATH = Path("reports/research/researcher2_r7_market_rps_fallback_v1/AUDIT.json")


def git_blob(root: Path, commit: str, path: str) -> bytes:
    result = subprocess.run(
        ["git", "show", f"{commit}:{path}"],
        cwd=root,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    return result.stdout


def verify_blob(root: Path, commit: str, path: str, expected_sha256: str, label: str) -> bytes:
    blob = git_blob(root, commit, path)
    actual = hashlib.sha256(blob).hexdigest()
    if actual != expected_sha256:
        raise ValueError(f"{label} SHA-256 mismatch: {actual}")
    return blob


def read_csv_blob(blob: bytes, columns: list[str], label: str) -> pd.DataFrame:
    frame = pd.read_csv(io.BytesIO(blob), compression="gzip", usecols=columns, low_memory=False)
    missing = set(columns) - set(frame.columns)
    if missing:
        raise ValueError(f"{label} is missing required columns: {sorted(missing)}")
    return frame


def normalize_keys(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    out["station"] = out["station"].astype(str)
    out["event_local_date"] = out["event_local_date"].astype(str)
    out["decision_time_utc"] = pd.to_datetime(out["decision_time_utc"], utc=True, errors="raise")
    return out


def optional_number(value: str) -> float | None:
    token = str(value).strip()
    if not token or token.lower() in {"none", "nan", "null", "na"}:
        return None
    return float(token)


def decode_pipe(value: str, label: str) -> list[float]:
    values = [float(x) for x in str(value).split("|")]
    validate_probability(values, label)
    return values


def validate_probability(values: list[float], label: str) -> None:
    if len(values) != 6:
        raise ValueError(f"{label} must contain six ordered probabilities")
    if not all(math.isfinite(x) for x in values):
        raise ValueError(f"{label} contains a nonfinite probability")
    if min(values) < -1e-12 or max(values) > 1.0 + 1e-12:
        raise ValueError(f"{label} contains probability outside [0,1]")
    if not math.isclose(sum(values), 1.0, rel_tol=0.0, abs_tol=2e-9):
        raise ValueError(f"{label} probabilities do not sum to one")


def logistic_survival(location: float, scale: float, threshold: int) -> float:
    if not math.isfinite(location) or not math.isfinite(scale) or scale <= 0:
        raise ValueError("candidate location and positive scale must be finite")
    z = (location - threshold) / scale
    if z >= 0.0:
        return 1.0 / (1.0 + math.exp(-z))
    e = math.exp(z)
    return e / (1.0 + e)


def bracket_probabilities(location: float, scale: float, row: Any) -> list[float]:
    kinds = str(row["contract_strike_types"]).split("|")
    floors = [optional_number(x) for x in str(row["contract_floor_strikes"]).split("|")]
    caps = [optional_number(x) for x in str(row["contract_cap_strikes"]).split("|")]
    if not (len(kinds) == len(floors) == len(caps) == 6):
        raise ValueError("benchmark rows must define six ordered contracts")

    result = []
    for kind, floor, cap in zip(kinds, floors, caps, strict=True):
        kind = kind.lower()
        if kind == "less" and cap is not None:
            result.append(1.0 - logistic_survival(location, scale, int(round(cap))))
        elif kind == "between" and floor is not None and cap is not None:
            result.append(
                logistic_survival(location, scale, int(round(floor)))
                - logistic_survival(location, scale, int(round(cap)) + 1)
            )
        elif kind == "greater" and floor is not None:
            result.append(logistic_survival(location, scale, int(round(floor)) + 1))
        else:
            raise ValueError(f"invalid bracket definition: {kind}")
    if min(result) < -1e-12:
        raise ValueError("candidate bracket probability is negative")
    result = [max(0.0, x) for x in result]
    validate_probability(result, "candidate bracket distribution")
    return result


def ranked_probability_score(probabilities: list[float], winner: int) -> float:
    if not 0 <= winner < 6:
        raise ValueError("winner_index must be in [0,5]")
    cumulative = 0.0
    total = 0.0
    for index in range(5):
        cumulative += probabilities[index]
        total += (cumulative - float(winner <= index)) ** 2
    return total / 5.0


def date_weighted(frame: pd.DataFrame, columns: list[str]) -> dict[str, Any]:
    daily = frame.groupby(["station", "event_local_date"], sort=True)[columns].mean().reset_index()
    station_means = daily.groupby("station", sort=True)[columns].mean()
    if tuple(station_means.index) != tuple(sorted(STATIONS)):
        raise ValueError("every frozen station must have valid rows")
    means = station_means.mean(axis=0)
    return {
        "equal_station_date_means": {name: float(means[name]) for name in columns},
        "station_date_count": int(len(daily)),
        "station_means": {
            str(station): {name: float(values[name]) for name in columns}
            for station, values in station_means.iterrows()
        },
    }


def stratified_bootstrap(frame: pd.DataFrame, columns: list[str]) -> dict[str, list[float]]:
    daily = frame.groupby(["station", "event_local_date"], sort=True)[columns].mean().reset_index()
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    draws_by_station = []
    for station in sorted(STATIONS):
        values = daily.loc[daily["station"].eq(station), columns].to_numpy(dtype=float)
        if values.shape[0] == 0:
            raise ValueError(f"no station-date rows for {station}")
        indices = rng.integers(0, values.shape[0], size=(BOOTSTRAP_REPLICATES, values.shape[0]))
        draws_by_station.append(values[indices].mean(axis=1))
    draws = np.mean(np.stack(draws_by_station, axis=0), axis=0)
    return {
        column: [float(x) for x in np.quantile(draws[:, index], [0.025, 0.975])]
        for index, column in enumerate(columns)
    }


def station_ci(values: np.ndarray, station: str) -> list[float]:
    offset = int(hashlib.sha256(station.encode("utf-8")).hexdigest()[:8], 16)
    rng = np.random.default_rng(BOOTSTRAP_SEED + offset)
    indices = rng.integers(0, len(values), size=(BOOTSTRAP_REPLICATES, len(values)))
    means = values[indices].mean(axis=1)
    return [float(x) for x in np.quantile(means, [0.025, 0.975])]


def subgroup_means(frame: pd.DataFrame, columns: list[str], group_column: str) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for group_value, subset in frame.groupby(group_column, sort=True, dropna=False):
        daily = subset.groupby(["station", "event_local_date"], sort=True)[columns].mean().reset_index()
        station_means = daily.groupby("station", sort=True)[columns].mean()
        means = station_means.mean(axis=0)
        result[str(group_value)] = {
            "decision_rows": int(len(subset)),
            "station_count": int(len(station_means)),
            "equal_station_date_means": {name: float(means[name]) for name in columns},
        }
    return result


def self_test() -> None:
    contracts = {
        "contract_strike_types": "less|between|between|between|between|greater",
        "contract_floor_strikes": "None|50|60|70|80|89",
        "contract_cap_strikes": "50|59|69|79|89|None",
    }
    probabilities = bracket_probabilities(69.0, 3.0, contracts)
    assert len(probabilities) == 6
    assert math.isclose(sum(probabilities), 1.0, abs_tol=1e-12)
    for winner in range(6):
        one_hot = [float(i == winner) for i in range(6)]
        assert ranked_probability_score(one_hot, winner) == 0.0
        assert 0.0 <= ranked_probability_score(probabilities, winner) <= 1.0
    print("self-test passed: six-bracket mapping, normalization, and RPS")


def run(root: Path, output_path: Path) -> dict[str, Any]:
    candidate_blob = verify_blob(
        root, CANDIDATE_COMMIT, CANDIDATE_PATH, CANDIDATE_SHA256, "frozen #53 candidate"
    )
    benchmark_blob = verify_blob(
        root, BENCHMARK_COMMIT, BENCHMARK_PATH, BENCHMARK_SHA256, "corrected benchmark"
    )
    candidate = read_csv_blob(
        candidate_blob,
        CANDIDATE_KEYS + ["prequential_location_f", "candidate_scale_f"],
        "frozen #53 candidate",
    )
    benchmark_columns = (
        KEYS
        + [
            "contract_strike_types",
            "contract_floor_strikes",
            "contract_cap_strikes",
            "winner_index",
            "c1_fixed_probabilities",
            "c1_fixed_rps",
            "market_probabilities",
            "market_rps",
            "local_time_band",
        ]
    )
    benchmark = read_csv_blob(benchmark_blob, benchmark_columns, "corrected benchmark")
    candidate = normalize_keys(candidate)
    benchmark = normalize_keys(benchmark)
    if len(candidate) != CANDIDATE_ROWS or len(benchmark) != BENCHMARK_ROWS:
        raise ValueError("immutable input row-count check failed")
    if candidate.duplicated(CANDIDATE_KEYS).any() or candidate.duplicated(KEYS).any():
        raise ValueError("candidate exact decision keys are duplicated")
    if benchmark.duplicated(KEYS).any():
        raise ValueError("benchmark exact decision keys are duplicated")
    if set(benchmark["station"].unique()) != set(STATIONS):
        raise ValueError("benchmark station set differs from frozen scope")

    candidate["prequential_location_f"] = pd.to_numeric(
        candidate["prequential_location_f"], errors="raise"
    )
    candidate["candidate_scale_f"] = pd.to_numeric(candidate["candidate_scale_f"], errors="raise")
    candidate_values = candidate[["prequential_location_f", "candidate_scale_f"]].to_numpy(dtype=float)
    if not np.isfinite(candidate_values).all() or (candidate["candidate_scale_f"] <= 0).any():
        raise ValueError("candidate center/scale has invalid values")

    merged = benchmark.merge(
        candidate[KEYS + ["prequential_location_f", "candidate_scale_f"]],
        on=KEYS,
        how="left",
        validate="one_to_one",
        indicator=True,
    )
    matched = merged["_merge"].eq("both")
    overlap = int(matched.sum())
    fallback_rows = int((~matched).sum())
    if overlap != EXPECTED_OVERLAP or fallback_rows != EXPECTED_FALLBACK:
        raise ValueError(
            f"exact-key coverage changed: overlap={overlap}, fallback={fallback_rows}"
        )

    metric_rows: list[dict[str, Any]] = []
    candidate_only_count = 0
    for record in merged.to_dict(orient="records"):
        c1 = decode_pipe(record["c1_fixed_probabilities"], "C1 probabilities")
        market = decode_pipe(record["market_probabilities"], "market probabilities")
        winner = int(record["winner_index"])
        c1_score = ranked_probability_score(c1, winner)
        market_score = ranked_probability_score(market, winner)
        if not math.isclose(c1_score, float(record["c1_fixed_rps"]), rel_tol=0.0, abs_tol=2e-12):
            raise ValueError("row-level C1 RPS reproduction failed")
        if not math.isclose(market_score, float(record["market_rps"]), rel_tol=0.0, abs_tol=2e-12):
            raise ValueError("row-level midpoint RPS reproduction failed")

        has_candidate = record["_merge"] == "both"
        if has_candidate:
            candidate_probability = bracket_probabilities(
                float(record["prequential_location_f"]),
                float(record["candidate_scale_f"]),
                record,
            )
            candidate_score = ranked_probability_score(candidate_probability, winner)
            candidate_only_count += 1
        else:
            candidate_score = c1_score

        metric_rows.append(
            {
                "station": record["station"],
                "event_local_date": record["event_local_date"],
                "local_time_band": str(record["local_time_band"]),
                "winner_index": winner,
                "is_tail_outcome": "tail" if winner in (0, 5) else "interior",
                "has_candidate": bool(has_candidate),
                "candidate_rps": candidate_score,
                "c1_rps": c1_score,
                "market_rps": market_score,
                "policy_minus_c1": candidate_score - c1_score,
                "policy_minus_market": candidate_score - market_score,
            }
        )
    scored = pd.DataFrame(metric_rows)
    if candidate_only_count != EXPECTED_OVERLAP:
        raise ValueError("candidate scoring row count differs from exact-key coverage")

    if not np.isclose(
        date_weighted(scored, ["c1_rps"])["equal_station_date_means"]["c1_rps"],
        BASELINE_C1_RPS,
        rtol=0.0,
        atol=2e-12,
    ):
        raise ValueError("published C1 baseline did not reproduce")
    if not np.isclose(
        date_weighted(scored, ["market_rps"])["equal_station_date_means"]["market_rps"],
        BASELINE_MARKET_RPS,
        rtol=0.0,
        atol=2e-12,
    ):
        raise ValueError("published midpoint baseline did not reproduce")

    valid = scored.loc[scored["has_candidate"]].copy()
    valid["valid_minus_c1"] = valid["candidate_rps"] - valid["c1_rps"]
    valid["valid_minus_market"] = valid["candidate_rps"] - valid["market_rps"]
    all_columns = ["candidate_rps", "c1_rps", "market_rps", "policy_minus_c1", "policy_minus_market"]
    valid_columns = ["candidate_rps", "c1_rps", "market_rps", "valid_minus_c1", "valid_minus_market"]
    all_summary = date_weighted(scored, all_columns)
    valid_summary = date_weighted(valid, valid_columns)
    all_ci = stratified_bootstrap(scored, ["policy_minus_c1", "policy_minus_market"])
    valid_ci = stratified_bootstrap(valid, ["valid_minus_c1", "valid_minus_market"])

    station_effects: dict[str, Any] = {}
    station_dates = (
        scored.groupby(["station", "event_local_date"], sort=True)[["policy_minus_c1"]]
        .mean()
        .reset_index()
    )
    station_improvements = 0
    no_significant_station_regression = True
    for station, subset in station_dates.groupby("station", sort=True):
        values = subset["policy_minus_c1"].to_numpy(dtype=float)
        mean = float(values.mean())
        interval = station_ci(values, str(station))
        station_improvements += int(mean < 0.0)
        no_significant_station_regression &= interval[0] <= 0.0
        station_effects[str(station)] = {
            "station_dates": int(len(subset)),
            "policy_minus_c1": mean,
            "ci95": interval,
            "fallback_decisions": int(
                ((scored["station"].eq(station)) & (~scored["has_candidate"])).sum()
            ),
        }

    c1_ci = all_ci["policy_minus_c1"]
    market_ci = all_ci["policy_minus_market"]
    c1_gate = (
        c1_ci[1] < 0.0
        and station_improvements >= 6
        and no_significant_station_regression
    )
    market_beat = market_ci[1] < 0.0
    all_summary["paired_station_stratified_ci95"] = all_ci
    valid_summary["paired_station_stratified_ci95"] = valid_ci
    all_summary["candidate_vs_c1_gate_passed"] = bool(c1_gate)
    all_summary["informational_market_beat_passed"] = bool(market_beat)
    all_summary["station_point_improvements"] = int(station_improvements)
    all_summary["no_significant_station_regression"] = bool(no_significant_station_regression)

    scored["fallback"] = ~scored["has_candidate"]
    fallback_by_station = {
        str(station): int(subset["fallback"].sum())
        for station, subset in scored.groupby("station", sort=True)
    }
    diagnostics = {
        "local_time_bands": subgroup_means(
            scored, ["policy_minus_c1", "policy_minus_market"], "local_time_band"
        ),
        "outcome_tail_vs_interior": subgroup_means(
            scored, ["policy_minus_c1", "policy_minus_market"], "is_tail_outcome"
        ),
    }
    result = {
        "schema_version": 1,
        "experiment_id": EXPERIMENT_ID,
        "protocol_status": "SCORING_COMPLETE",
        "verdict": "ADVANCE_FRESH_CONFIRMATION_ONLY" if c1_gate else "NO_ADVANCE",
        "beats_normalized_market_midpoint_informationally": bool(market_beat),
        "claim_scope": (
            "exposed retrospective ACIS-proxy contract-probability screen; "
            "no exact settlement, prospective skill, executable edge, or profitability claim"
        ),
        "inputs": {
            "candidate_commit": CANDIDATE_COMMIT,
            "candidate_path": CANDIDATE_PATH,
            "candidate_sha256": hashlib.sha256(candidate_blob).hexdigest(),
            "candidate_rows": int(len(candidate)),
            "benchmark_commit": BENCHMARK_COMMIT,
            "benchmark_path": BENCHMARK_PATH,
            "benchmark_sha256": hashlib.sha256(benchmark_blob).hexdigest(),
            "benchmark_rows": int(len(benchmark)),
            "overlap_rows": overlap,
            "fallback_rows": fallback_rows,
            "fallback_fraction": fallback_rows / len(benchmark),
            "fallback_by_station": fallback_by_station,
        },
        "population": {
            "stations": list(STATIONS),
            "station_dates_all_key": int(scored[["station", "event_local_date"]].drop_duplicates().shape[0]),
            "station_dates_valid_only": int(
                valid[["station", "event_local_date"]].drop_duplicates().shape[0]
            ),
            "decision_keys_all": int(len(scored)),
            "decision_keys_valid_only": int(len(valid)),
        },
        "scoring": {
            "aggregation": "mean within station-date, then mean dates within station, then equal mean of eight stations",
            "bootstrap": {
                "method": "paired station-stratified resampling of station-dates",
                "replicates": BOOTSTRAP_REPLICATES,
                "seed": BOOTSTRAP_SEED,
            },
            "all_key_c1_fallback_policy": all_summary,
            "valid_key_only_candidate": valid_summary,
            "station_effects_all_key_policy_vs_c1": station_effects,
            "fixed_diagnostics": diagnostics,
        },
        "limits": [
            "The 2026 ACIS labels are proxies, not verified event-specific Kalshi payouts or final NWS climate-report records.",
            "Historical source-ready timing for #53 is not independently certified.",
            "All evaluation dates and model selection evidence are exposed; intervals are descriptive, not fresh confirmation or multiplicity-adjusted evidence.",
            "The benchmark uses normalized historical midpoint probabilities, not executable prices; fees, spread, slippage, latency, queue position, fills, liquidity, and risk are not modeled.",
            "No weather or market data were collected; no candidate was refit; no row-level joined output was written.",
        ],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--output", type=Path, default=OUT_PATH)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0

    root = args.repo_root.resolve()
    output = args.output if args.output.is_absolute() else root / args.output
    result = run(root, output)
    print(
        json.dumps(
            {
                "experiment_id": EXPERIMENT_ID,
                "verdict": result["verdict"],
                "market_midpoint_beat": result["beats_normalized_market_midpoint_informationally"],
                "population": result["population"],
                "all_key_scores": result["scoring"]["all_key_c1_fallback_policy"]["equal_station_date_means"],
                "all_key_ci95": result["scoring"]["all_key_c1_fallback_policy"]["paired_station_stratified_ci95"],
                "output": str(output),
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
