#!/usr/bin/env python3
"""Fit and score one past-only D011 scale adapter from existing outcomes."""

from __future__ import annotations

import hashlib
import io
import json
import math
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


EXPERIMENT_ID = "researcher2_prequential_asymmetric_bracket_scale_v1"
REGISTRY_REL = Path("experiments/registry") / f"{EXPERIMENT_ID}.json"
SCORER_REL = Path("scripts/research") / f"evaluate_{EXPERIMENT_ID}.py"
RESULT_REL = Path("reports/research") / EXPERIMENT_ID
CANDIDATE_COMMIT = "92b3c69d7976d076fd79ca1ed082db04746cead1"
CANDIDATE_REL = Path("reports/research/researcher6_asymmetric_logistic_v1/scored/predictions.csv.gz")
CANDIDATE_BYTES = 2_768_389
CANDIDATE_SHA256 = "88450c3bb59007c3967d83483cd8d678f809133a5cbaa3c817446e7cf532bb46"
BENCHMARK_COMMIT = "79768185f2a97ed9381e2f9e6b3c033eff791c9a"
BENCHMARK_REL = Path("reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz")
BENCHMARK_BYTES = 16_518_194
BENCHMARK_SHA256 = "0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77"
STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
KEYS = ("station", "event_local_date", "decision_time_utc")
N_CANDIDATE = 42_657
N_BENCHMARK = 31_412
N_MATCH = 29_979
N_FALLBACK = 1_433
N_CANDIDATE_ONLY = 12_678
SKEW_GRID = (-0.45, -0.30, -0.15, 0.0, 0.15, 0.30, 0.45)
EXPECTED_C1_RPS = 0.08820384644044978
EXPECTED_MIDPOINT_RPS = 0.05653957119684724
LAMBDA_GRID = np.round(np.arange(0.50, 2.00001, 0.05), 2)
LAMBDA_BASE_INDEX = int(np.flatnonzero(np.isclose(LAMBDA_GRID, 1.0))[0])
MIN_TRAIN_ROWS = 1_000
MIN_TRAIN_STATION_DATES = 30
MIN_TRAIN_STATIONS = 8
EMBARGO_DAYS = 7
BOOTSTRAP_REPLICATES = 4_000


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def git_bytes(repo: Path, spec: str) -> bytes:
    return subprocess.run(
        ["git", "show", spec], cwd=repo, check=True, capture_output=True
    ).stdout


def committed_protocol(repo: Path) -> tuple[dict[str, Any], str]:
    registry_path = repo / REGISTRY_REL
    scorer_path = repo / SCORER_REL
    registry_blob = git_bytes(repo, f"HEAD:{REGISTRY_REL.as_posix()}")
    scorer_blob = git_bytes(repo, f"HEAD:{SCORER_REL.as_posix()}")
    if registry_blob != registry_path.read_bytes() or scorer_blob != scorer_path.read_bytes():
        raise ValueError("registry or scorer differs from its committed PREDECLARED version")
    registry = json.loads(registry_blob)
    if registry.get("status") != "PREDECLARED":
        raise ValueError("experiment is already scored or is not PREDECLARED")
    scorer = registry.get("scorer", {})
    if scorer.get("bytes") != len(scorer_blob) or scorer.get("sha256") != sha256_bytes(scorer_blob):
        raise ValueError("frozen scorer identity mismatch")
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    return registry, commit


def verify_blob(repo: Path, commit: str, path: Path, size: int,
                expected_sha: str, name: str) -> bytes:
    blob = git_bytes(repo, f"{commit}:{path.as_posix()}")
    if len(blob) != size or sha256_bytes(blob) != expected_sha:
        raise ValueError(f"frozen {name} artifact identity mismatch")
    return blob


def as_optional_strike(token: Any) -> int | None:
    if str(token).strip().lower() in {"", "none", "nan", "null"}:
        return None
    return int(round(float(token)))


def parse_edges(frame: pd.DataFrame) -> np.ndarray:
    edges = np.empty((len(frame), 10), dtype=float)
    for i, row in enumerate(frame.itertuples(index=False)):
        kinds = str(row.contract_strike_types).split("|")
        floors = str(row.contract_floor_strikes).split("|")
        caps = str(row.contract_cap_strikes).split("|")
        if (len(kinds) != 6 or len(floors) != 6 or len(caps) != 6
                or [kind.lower() for kind in kinds] != ["less", "between", "between", "between", "between", "greater"]):
            raise ValueError("benchmark brackets differ from frozen D011 six-bin mapping")
        edge_list: list[int] = []
        cap0 = as_optional_strike(caps[0])
        if cap0 is None:
            raise ValueError("less bracket must have an upper cap")
        edge_list.append(cap0)
        for j in range(1, 5):
            floor = as_optional_strike(floors[j])
            cap = as_optional_strike(caps[j])
            if floor is None or cap is None:
                raise ValueError("between brackets must have both strikes")
            edge_list.extend([floor, cap + 1])
        floor5 = as_optional_strike(floors[5])
        if floor5 is None:
            raise ValueError("greater bracket must have a lower floor")
        edge_list.append(floor5 + 1)
        if len(edge_list) != 10:
            raise AssertionError("unexpected D011 threshold count")
        edges[i, :] = edge_list
    return edges


def score_matrix(location: np.ndarray, scale: np.ndarray, skew: np.ndarray, edges: np.ndarray,
                 winner: np.ndarray, multipliers: np.ndarray) -> np.ndarray:
    """Return one six-bracket RPS column per scale multiplier, retaining #55 skew."""
    if (not np.isfinite(location).all() or not np.isfinite(scale).all()
            or np.any(scale <= 0) or not np.isfinite(skew).all()
            or not set(np.unique(skew)).issubset(set(SKEW_GRID))
            or not np.isfinite(edges).all()):
        raise ValueError("invalid location, scale, skew, or D011 bracket threshold")
    indicator = (winner[:, None] <= np.arange(5)[None, :]).astype(float)
    output = np.empty((len(location), len(multipliers)), dtype=float)
    left_of_location = edges < location[:, None]
    for j, multiplier in enumerate(multipliers):
        tail_factor = np.where(left_of_location, 1.0 + skew[:, None], 1.0 - skew[:, None])
        denominator = scale[:, None] * float(multiplier) * tail_factor
        z = (location[:, None] - edges) / denominator
        survival = 1.0 / (1.0 + np.exp(-np.clip(z, -700.0, 700.0)))
        probabilities = np.column_stack([
            1.0 - survival[:, 0],
            survival[:, 1] - survival[:, 2],
            survival[:, 3] - survival[:, 4],
            survival[:, 5] - survival[:, 6],
            survival[:, 7] - survival[:, 8],
            survival[:, 9],
        ])
        if (not np.isfinite(probabilities).all() or np.min(probabilities) < -1e-12
                or np.max(probabilities) > 1.0 + 1e-12
                or np.max(np.abs(probabilities.sum(axis=1) - 1.0)) > 2e-9):
            raise ValueError("candidate D011 probabilities are invalid")
        cumulative = np.cumsum(probabilities, axis=1)[:, :5]
        output[:, j] = np.square(cumulative - indicator).mean(axis=1)
    return output


def parse_probability(token: Any, name: str) -> np.ndarray:
    try:
        values = np.asarray([float(part) for part in str(token).split("|")], dtype=float)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid {name} probability vector") from exc
    if (len(values) != 6 or not np.isfinite(values).all()
            or np.min(values) < -1e-12 or np.max(values) > 1.0 + 1e-12
            or not math.isclose(float(values.sum()), 1.0, rel_tol=0.0, abs_tol=2e-9)):
        raise ValueError(f"invalid {name} six-bin probability vector")
    return values


def rps(probabilities: np.ndarray, winner: int) -> float:
    cumulative = np.cumsum(probabilities)[:5]
    observed = (int(winner) <= np.arange(5)).astype(float)
    return float(np.mean(np.square(cumulative - observed)))


def equal_station_date_means(frame: pd.DataFrame,
                             columns: list[str]) -> dict[str, Any]:
    daily = frame.groupby(["station", "event_local_date"], sort=True)[columns].mean().reset_index()
    station = daily.groupby("station", sort=True)[columns].mean()
    if tuple(station.index) != tuple(sorted(STATIONS)):
        raise ValueError("all eight stations must remain represented")
    return {
        "station_dates": int(len(daily)),
        "means": {col: float(station[col].mean()) for col in columns},
        "stations": {
            str(key): {col: float(values[col]) for col in columns}
            for key, values in station.iterrows()
        },
    }


def paired_interval(frame: pd.DataFrame, column: str, seed: int) -> dict[str, Any]:
    daily = frame.groupby(["station", "event_local_date"], sort=True)[column].mean().reset_index()
    samples = {station: group[column].to_numpy(dtype=float)
               for station, group in daily.groupby("station", sort=True)}
    if tuple(samples) != tuple(sorted(STATIONS)):
        raise ValueError("station-date bootstrap requires all eight stations")
    rng = np.random.default_rng(seed)
    draws = np.zeros(BOOTSTRAP_REPLICATES, dtype=float)
    for values in samples.values():
        index = rng.integers(0, len(values), size=(BOOTSTRAP_REPLICATES, len(values)))
        draws += values[index].mean(axis=1) / len(STATIONS)
    return {
        "lower_95": float(np.quantile(draws, 0.025)),
        "upper_95": float(np.quantile(draws, 0.975)),
        "replicates": BOOTSTRAP_REPLICATES,
        "seed": seed,
        "unit": "station-date, resampled independently within each station",
    }


def fit_daily_multipliers(exact: pd.DataFrame, score_by_lambda: np.ndarray) -> tuple[dict[pd.Timestamp, int], dict[str, Any]]:
    timestamps = pd.to_datetime(exact["decision_time_utc"], utc=True, errors="raise")
    utc_days = timestamps.dt.floor("D")
    columns = [f"l{value:.2f}" for value in LAMBDA_GRID]
    fit_index: dict[pd.Timestamp, int] = {}
    counts = {f"{value:.2f}": 0 for value in LAMBDA_GRID}
    updated = 0
    defaulted = 0
    for day in sorted(utc_days.unique()):
        test_day = pd.Timestamp(day)
        cutoff = test_day - pd.Timedelta(days=EMBARGO_DAYS)
        train = timestamps < cutoff
        train_index = np.flatnonzero(train.to_numpy())
        selected = LAMBDA_BASE_INDEX
        if len(train_index) >= MIN_TRAIN_ROWS:
            train_keys = exact.loc[train, ["station", "event_local_date"]]
            n_dates = train_keys.drop_duplicates().shape[0]
            n_stations = train_keys["station"].nunique()
            if n_dates >= MIN_TRAIN_STATION_DATES and n_stations >= MIN_TRAIN_STATIONS:
                objectives = pd.DataFrame(score_by_lambda[train_index], columns=columns)
                objectives["station"] = train_keys["station"].to_numpy()
                objectives["event_local_date"] = train_keys["event_local_date"].to_numpy()
                by_day = objectives.groupby(["station", "event_local_date"], sort=True)[columns].mean()
                by_station = by_day.groupby("station", sort=True)[columns].mean()
                objective = by_station.mean(axis=0).to_numpy(dtype=float)
                best_value = float(np.min(objective))
                baseline_value = float(objective[LAMBDA_BASE_INDEX])
                if best_value < baseline_value - 1e-12:
                    tied = np.flatnonzero(np.isclose(objective, best_value, rtol=0.0, atol=1e-12))
                    selected = min(tied.tolist(), key=lambda idx: (abs(float(LAMBDA_GRID[idx]) - 1.0), float(LAMBDA_GRID[idx])))
                updated += 1
            else:
                defaulted += 1
        else:
            defaulted += 1
        fit_index[test_day] = selected
        counts[f"{LAMBDA_GRID[selected]:.2f}"] += int((utc_days == day).sum())
    return fit_index, {
        "utc_days": len(fit_index),
        "eligible_fit_days": updated,
        "default_lambda_days": defaulted,
        "assigned_exact_match_rows_by_lambda": counts,
        "grid_min": float(LAMBDA_GRID[0]),
        "grid_max": float(LAMBDA_GRID[-1]),
        "grid_step": 0.05,
        "base_lambda": 1.0,
        "minimum_train_rows": MIN_TRAIN_ROWS,
        "minimum_train_station_dates": MIN_TRAIN_STATION_DATES,
        "minimum_train_stations": MIN_TRAIN_STATIONS,
        "embargo_days": EMBARGO_DAYS,
    }


def run(repo: Path) -> dict[str, Any]:
    _registry, prereg_commit = committed_protocol(repo)
    candidate_blob = verify_blob(repo, CANDIDATE_COMMIT, CANDIDATE_REL,
                                 CANDIDATE_BYTES, CANDIDATE_SHA256, "R6 #55 candidate")
    benchmark_blob = verify_blob(repo, BENCHMARK_COMMIT, BENCHMARK_REL,
                                 BENCHMARK_BYTES, BENCHMARK_SHA256, "corrected benchmark")
    candidate = pd.read_csv(
        io.BytesIO(candidate_blob), compression="gzip",
        usecols=[*KEYS, "b_location_f", "candidate_location_f", "b_scale_f", "selected_skew"],
        dtype={"station": str, "event_local_date": str, "decision_time_utc": str},
        engine="pyarrow",
    )
    benchmark = pd.read_csv(
        io.BytesIO(benchmark_blob), compression="gzip",
        usecols=[*KEYS, "contract_strike_types", "contract_floor_strikes",
                 "contract_cap_strikes", "winner_index", "c1_fixed_probabilities",
                 "c1_fixed_rps", "market_probabilities", "market_rps", "local_time_band"],
        dtype={"station": str, "event_local_date": str, "decision_time_utc": str},
        engine="pyarrow",
    )
    if len(candidate) != N_CANDIDATE or candidate.duplicated(list(KEYS)).any():
        raise ValueError("frozen R6 #55 candidate row/key count mismatch")
    if len(benchmark) != N_BENCHMARK or benchmark.duplicated(list(KEYS)).any():
        raise ValueError("frozen benchmark row/key count mismatch")
    if set(candidate["station"].unique()) != set(STATIONS) or set(benchmark["station"].unique()) != set(STATIONS):
        raise ValueError("frozen candidate or benchmark station set mismatch")
    params = candidate[["b_location_f", "candidate_location_f", "b_scale_f", "selected_skew"]].to_numpy(dtype=float)
    if (not np.isfinite(params).all() or np.any(params[:, 2] <= 0)
            or not np.allclose(params[:, 0], params[:, 1], rtol=0.0, atol=1e-12)
            or not set(np.unique(params[:, 3])).issubset(set(SKEW_GRID))):
        raise ValueError("frozen R6 #55 location, positive scale, or selected skew invalid")

    joined = benchmark.merge(candidate, on=list(KEYS), how="left", validate="one_to_one", indicator=True)
    overlap = int(joined["_merge"].eq("both").sum())
    fallback_count = int(joined["_merge"].eq("left_only").sum())
    candidate_only = int(len(candidate.merge(benchmark[list(KEYS)], on=list(KEYS), how="left", indicator=True).query("_merge == 'left_only'")))
    fallback_by_station = {
        str(key): int(value)
        for key, value in joined.loc[joined["_merge"].eq("left_only"), "station"].value_counts().to_dict().items()
    }
    if (overlap, fallback_count, candidate_only) != (N_MATCH, N_FALLBACK, N_CANDIDATE_ONLY):
        raise ValueError("frozen candidate/benchmark overlap census mismatch")
    if fallback_by_station != {"KLAX": N_FALLBACK}:
        raise ValueError("frozen C1 fallback station mismatch")

    exact = joined.loc[joined["_merge"].eq("both")].copy().reset_index(drop=True)
    exact["winner_index"] = exact["winner_index"].astype(int)
    if not exact["winner_index"].between(0, 5).all():
        raise ValueError("winner_index outside six ordered outcomes")
    edges = parse_edges(exact)
    locations = exact["b_location_f"].to_numpy(dtype=float)
    scales = exact["b_scale_f"].to_numpy(dtype=float)
    skews = exact["selected_skew"].to_numpy(dtype=float)
    winners = exact["winner_index"].to_numpy(dtype=int)
    scores_by_lambda = score_matrix(locations, scales, skews, edges, winners, LAMBDA_GRID)
    fit_by_day, fit_diagnostics = fit_daily_multipliers(exact, scores_by_lambda)

    exact_times = pd.to_datetime(exact["decision_time_utc"], utc=True, errors="raise")
    exact_days = exact_times.dt.floor("D")
    lambda_index_for_exact = np.asarray([fit_by_day[pd.Timestamp(day)] for day in exact_days], dtype=int)
    baseline55_exact = scores_by_lambda[:, LAMBDA_BASE_INDEX]
    adapted_exact = scores_by_lambda[np.arange(len(exact)), lambda_index_for_exact]
    exact_scores = {
        tuple(row): (float(baseline55_exact[i]), float(adapted_exact[i]))
        for i, row in enumerate(exact[list(KEYS)].itertuples(index=False, name=None))
    }

    base55_policy: list[float] = []
    adapted_policy: list[float] = []
    c1_score: list[float] = []
    midpoint_score: list[float] = []
    for row in joined.to_dict(orient="records"):
        winner = int(row["winner_index"])
        c1 = parse_probability(row["c1_fixed_probabilities"], "corrected C1")
        midpoint = parse_probability(row["market_probabilities"], "normalized midpoint")
        c1_value = rps(c1, winner)
        midpoint_value = rps(midpoint, winner)
        if not math.isclose(c1_value, float(row["c1_fixed_rps"]), rel_tol=0.0, abs_tol=2e-12):
            raise ValueError("corrected C1 row-level RPS did not reproduce")
        if not math.isclose(midpoint_value, float(row["market_rps"]), rel_tol=0.0, abs_tol=2e-12):
            raise ValueError("normalized midpoint row-level RPS did not reproduce")
        key = tuple(row[key_name] for key_name in KEYS)
        if row["_merge"] == "both":
            base_value, adapted_value = exact_scores[key]
        else:
            base_value = adapted_value = c1_value
        base55_policy.append(base_value)
        adapted_policy.append(adapted_value)
        c1_score.append(c1_value)
        midpoint_score.append(midpoint_value)
    joined["base55_policy_rps"] = base55_policy
    joined["adapted_policy_rps"] = adapted_policy
    joined["c1_rps_rebuilt"] = c1_score
    joined["midpoint_rps_rebuilt"] = midpoint_score
    joined["delta_vs_base55"] = joined["adapted_policy_rps"] - joined["base55_policy_rps"]
    joined["delta_vs_c1"] = joined["adapted_policy_rps"] - joined["c1_rps_rebuilt"]
    joined["delta_vs_midpoint"] = joined["adapted_policy_rps"] - joined["midpoint_rps_rebuilt"]
    joined["winner_class"] = np.where(joined["winner_index"].astype(int).isin([0, 5]), "open_tail", "interior")
    all_metrics = equal_station_date_means(
        joined, ["adapted_policy_rps", "base55_policy_rps", "c1_rps_rebuilt",
                 "midpoint_rps_rebuilt", "delta_vs_base55", "delta_vs_c1", "delta_vs_midpoint"]
    )
    if not math.isclose(all_metrics["means"]["c1_rps_rebuilt"], EXPECTED_C1_RPS, rel_tol=0.0, abs_tol=2e-12):
        raise ValueError("corrected C1 equal-station/date baseline failed reproduction")
    if not math.isclose(all_metrics["means"]["midpoint_rps_rebuilt"], EXPECTED_MIDPOINT_RPS, rel_tol=0.0, abs_tol=2e-12):
        raise ValueError("normalized midpoint equal-station/date baseline failed reproduction")

    station_deltas = {s: all_metrics["stations"][s]["delta_vs_base55"] for s in STATIONS}
    station_wins = sum(value < 0.0 for value in station_deltas.values())
    primary_delta = all_metrics["means"]["delta_vs_base55"]
    primary_ci = paired_interval(joined, "delta_vs_base55", 20261114)
    c1_ci = paired_interval(joined, "delta_vs_c1", 20261115)
    midpoint_ci = paired_interval(joined, "delta_vs_midpoint", 20261116)
    primary_gate = (
        primary_delta <= -0.001 and primary_ci["upper_95"] < 0.0
        and station_wins >= 6 and max(station_deltas.values()) <= 0.01
    )
    c1_mean = all_metrics["means"]["delta_vs_c1"]
    c1_gate = c1_mean < 0.0 and c1_ci["upper_95"] < 0.0
    midpoint_mean = all_metrics["means"]["delta_vs_midpoint"]
    midpoint_beat = midpoint_mean < 0.0 and midpoint_ci["upper_95"] < 0.0
    if primary_gate and midpoint_beat:
        verdict = "PREQUENTIAL_RPS_IMPROVEMENT_AND_EXPOSED_MIDPOINT_SCORE_BEAT"
    elif primary_delta > 0.0:
        verdict = "REJECT_ON_EXPOSED_DEVELOPMENT_DATA"
    elif primary_gate:
        verdict = "DEVELOPMENT_RPS_IMPROVEMENT_NO_MIDPOINT_BEAT"
    else:
        verdict = "INCONCLUSIVE_ON_EXPOSED_DEVELOPMENT_DATA"

    time_bands: dict[str, Any] = {}
    winner_classes: dict[str, Any] = {}
    for name, subframe in joined.groupby("local_time_band", dropna=False, sort=True):
        time_bands[str(name)] = {
            "decisions": int(len(subframe)),
            "mean_delta_vs_base55": float(subframe["delta_vs_base55"].mean()),
            "mean_delta_vs_midpoint": float(subframe["delta_vs_midpoint"].mean()),
        }
    for name, subframe in joined.groupby("winner_class", sort=True):
        winner_classes[str(name)] = {
            "decisions": int(len(subframe)),
            "mean_delta_vs_base55": float(subframe["delta_vs_base55"].mean()),
            "mean_delta_vs_midpoint": float(subframe["delta_vs_midpoint"].mean()),
        }
    station_results = {
        station: {
            "station_dates": int(joined.loc[joined["station"].eq(station), "event_local_date"].nunique()),
            "adapted_policy_rps": all_metrics["stations"][station]["adapted_policy_rps"],
            "base55_policy_rps": all_metrics["stations"][station]["base55_policy_rps"],
            "delta_vs_base55": all_metrics["stations"][station]["delta_vs_base55"],
            "delta_vs_c1": all_metrics["stations"][station]["delta_vs_c1"],
            "delta_vs_midpoint": all_metrics["stations"][station]["delta_vs_midpoint"],
            "c1_fallback_rows": int(fallback_by_station.get(station, 0)),
        }
        for station in STATIONS
    }
    return {
        "experiment_id": EXPERIMENT_ID,
        "status": "SCORED_DEVELOPMENT_ONLY",
        "verdict": verdict,
        "preregistration_commit": prereg_commit,
        "data_collection": {"new_weather_data": False, "new_market_data": False, "new_outcome_data": False},
        "candidate": {"source_task": 55, "commit": CANDIDATE_COMMIT,
                      "sha256": CANDIDATE_SHA256, "bytes": CANDIDATE_BYTES,
                      "rows": len(candidate), "base_distribution": "b_location_f, b_scale_f, and frozen selected_skew"},
        "benchmark": {"commit": BENCHMARK_COMMIT, "sha256": BENCHMARK_SHA256,
                      "bytes": BENCHMARK_BYTES, "rows": len(benchmark),
                      "exact_candidate_matches": overlap, "c1_fallback_rows": fallback_count,
                      "candidate_only_rows": candidate_only, "fallback_by_station": fallback_by_station},
        "fit": fit_diagnostics,
        "all_key_equal_station_date": {"station_dates": all_metrics["station_dates"],
                                       "means": all_metrics["means"],
                                       "stations": station_results},
        "paired_station_date_intervals95": {
            "delta_vs_base55": primary_ci,
            "delta_vs_c1": c1_ci,
            "delta_vs_midpoint": midpoint_ci,
        },
        "diagnostics": {"by_local_time_band": time_bands, "by_winner_class": winner_classes},
        "gates": {"incremental_rps_vs_base55_pass": bool(primary_gate),
                  "rps_vs_c1_pass": bool(c1_gate),
                  "midpoint_score_beat_informational": bool(midpoint_beat),
                  "incremental_rps_delta_vs_base55": float(primary_delta),
                  "midpoint_delta": float(midpoint_mean)},
        "limitations": [
            "All candidate rows, bracket outcomes, and market summaries are exposed historical development evidence; intervals are descriptive only.",
            "The winner_index is an ACIS proxy and is not independently certified against event-specific Kalshi settlement.",
            "Normalized midpoint probabilities are used only for evaluation, not fitting, and are not executable prices.",
            "No fees, spread, slippage, latency, queue position, fills, liquidity, capital constraints, or risk are evaluated.",
            "No historical result establishes live edge, fresh confirmation, or production eligibility.",
        ],
    }


def main() -> int:
    repo = Path(__file__).resolve().parents[2]
    result = run(repo)
    out_dir = repo / RESULT_REL
    out_dir.mkdir(parents=True, exist_ok=True)
    metrics_path = out_dir / "metrics.json"
    metrics_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    means = result["all_key_equal_station_date"]["means"]
    intervals = result["paired_station_date_intervals95"]
    report = [
        f"# Prequential D011 Bracket-RPS Scale Calibration of Frozen R6 #55 ({EXPERIMENT_ID})",
        "",
        f"**Verdict:** `{result['verdict']}`. Exposed development result only; no market edge or deployment claim.",
        "",
        "## Frozen method",
        "",
        "The scorer keeps #55's saved B location and selected asymmetric-logistic skew fixed, applying one pooled scale multiplier to b_scale_f once per UTC day. It fits only on exact matched outcomes strictly earlier than the seven-day embargo cutoff and minimizes D011 six-bracket RPS over the fixed 0.50–2.00 grid in 0.05 steps, equally weighting station-dates and stations. Insufficient history and no-improvement ties keep 1.00. Midpoint probabilities are evaluation-only. Missing candidate keys use corrected C1 exactly.",
        "",
        "## All-key equal-station/date RPS",
        "",
        f"Adapted policy: {means['adapted_policy_rps']:.8f}; base #55+C1 fallback: {means['base55_policy_rps']:.8f}; incremental delta: {means['delta_vs_base55']:+.8f}.",
        f"Corrected C1: {means['c1_rps_rebuilt']:.8f}; policy delta: {means['delta_vs_c1']:+.8f}.",
        f"Normalized midpoint: {means['midpoint_rps_rebuilt']:.8f}; policy delta: {means['delta_vs_midpoint']:+.8f}.",
        f"Paired 95% intervals: vs #55+C1 [{intervals['delta_vs_base55']['lower_95']:+.8f}, {intervals['delta_vs_base55']['upper_95']:+.8f}]; vs C1 [{intervals['delta_vs_c1']['lower_95']:+.8f}, {intervals['delta_vs_c1']['upper_95']:+.8f}]; vs midpoint [{intervals['delta_vs_midpoint']['lower_95']:+.8f}, {intervals['delta_vs_midpoint']['upper_95']:+.8f}].",
        f"Exact candidate keys: {result['benchmark']['exact_candidate_matches']:,}; C1 fallback keys: {result['benchmark']['c1_fallback_rows']:,}.",
        "",
        "## Limits",
        "",
        *[f"- {item}" for item in result["limitations"]],
        "",
        f"Aggregate metrics: `{metrics_path.relative_to(repo).as_posix()}`.",
    ]
    report_path = out_dir / "REPORT.md"
    report_path.write_text("\n".join(report) + "\n", encoding="utf-8")
    manifest = {
        "schema_version": 1,
        "experiment_id": EXPERIMENT_ID,
        "status": "SCORED_DEVELOPMENT_ONLY",
        "preregistration_commit": result["preregistration_commit"],
        "scorer_sha256": sha256_file(Path(__file__).resolve()),
        "metrics": {"path": metrics_path.name, "bytes": metrics_path.stat().st_size,
                    "sha256": sha256_file(metrics_path)},
        "report": {"path": report_path.name, "bytes": report_path.stat().st_size,
                   "sha256": sha256_file(report_path)},
        "row_level_join_persisted": False,
        "new_data_collected": False,
    }
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"experiment_id": EXPERIMENT_ID, "verdict": result["verdict"],
                      "rps": means, "gates": result["gates"],
                      "metrics": str(metrics_path), "report": str(report_path),
                      "manifest": str(manifest_path)}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
