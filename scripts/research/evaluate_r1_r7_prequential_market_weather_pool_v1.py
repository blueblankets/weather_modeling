#!/usr/bin/env python3
"""Prequentially test whether frozen R7 #53 adds to exact-time midpoint PMFs."""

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


EXPERIMENT_ID = "r1_r7_prequential_market_weather_pool_v1"
REGISTRY_REL = Path("experiments/registry") / f"{EXPERIMENT_ID}.json"
SCORER_REL = Path("scripts/research") / f"evaluate_{EXPERIMENT_ID}.py"
RESULT_REL = Path("reports/research") / EXPERIMENT_ID
CANDIDATE_COMMIT = "ac17457c97db5069acb16c74c2d8aba00fff6a4a"
CANDIDATE_REL = Path("reports/research/researcher7_prequential_width_v1/scored/predictions.csv.gz")
CANDIDATE_BYTES = 7_453_726
CANDIDATE_SHA256 = "41dc2784d466a56ed46a03e4b52a604c6ebca05dcde7d69ff96f83de7e2a5264"
BENCHMARK_COMMIT = "79768185f2a97ed9381e2f9e6b3c033eff791c9a"
BENCHMARK_REL = Path("reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz")
BENCHMARK_BYTES = 16_518_194
BENCHMARK_SHA256 = "0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77"
STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
KEYS = ("station", "event_local_date", "decision_time_utc")
N_CANDIDATE = 42_657
N_EXACT_MARKET = 10_652
N_STATION_DATES = 755
N_CANDIDATE_MATCH = 9_890
N_MATCHED_STATION_DATES = 727
N_MATCHED_EVENT_DATES = 138
N_MARKET_FALLBACK = 762
FALLBACK_BY_STATION = {"KLAX": 762}
LAMBDA_GRID = np.round(np.arange(0.00, 1.00001, 0.05), 2)
BASE_LAMBDA_INDEX = 0
MIN_TRAIN_ROWS = 1_000
MIN_TRAIN_STATION_DATES = 30
MIN_TRAIN_STATIONS = 8
EMBARGO_DAYS = 7
BOOTSTRAP_REPLICATES = 20_000


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def normalized_working_bytes(path: Path) -> bytes:
    """Normalize Windows CRLF so the worktree matches Git's text blob bytes."""
    return path.read_bytes().replace(b"\r\n", b"\n")


def git_bytes(repo: Path, spec: str) -> bytes:
    return subprocess.run(
        ["git", "show", spec], cwd=repo, check=True, capture_output=True
    ).stdout


def committed_protocol(repo: Path) -> tuple[dict[str, Any], str]:
    registry_path = repo / REGISTRY_REL
    scorer_path = repo / SCORER_REL
    registry_blob = git_bytes(repo, f"HEAD:{REGISTRY_REL.as_posix()}")
    scorer_blob = git_bytes(repo, f"HEAD:{SCORER_REL.as_posix()}")
    if (registry_blob != normalized_working_bytes(registry_path)
            or scorer_blob != normalized_working_bytes(scorer_path)):
        raise ValueError("registry or scorer differs from its committed PREDECLARED version")
    registry = json.loads(registry_blob)
    if registry.get("experiment_id") != EXPERIMENT_ID or registry.get("status") != "PREDECLARED":
        raise ValueError("registry is already scored or is not PREDECLARED")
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
        raise ValueError(f"frozen {name} byte count or SHA-256 mismatch")
    return blob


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


def parse_optional_strike(token: Any) -> int | None:
    if str(token).strip().lower() in {"", "none", "nan", "null"}:
        return None
    return int(round(float(token)))


def parse_edges(frame: pd.DataFrame) -> np.ndarray:
    edges = np.empty((len(frame), 10), dtype=float)
    expected_kinds = ["less", "between", "between", "between", "between", "greater"]
    for index, row in enumerate(frame.to_dict(orient="records")):
        kinds = str(row["contract_strike_types"]).lower().split("|")
        floors = str(row["contract_floor_strikes"]).split("|")
        caps = str(row["contract_cap_strikes"]).split("|")
        if len(kinds) != 6 or len(floors) != 6 or len(caps) != 6 or kinds != expected_kinds:
            raise ValueError("benchmark brackets differ from the frozen six-bin mapping")
        values: list[int] = []
        cap0 = parse_optional_strike(caps[0])
        if cap0 is None:
            raise ValueError("less bracket is missing its upper cap")
        values.append(cap0)
        for bracket in range(1, 5):
            floor = parse_optional_strike(floors[bracket])
            cap = parse_optional_strike(caps[bracket])
            if floor is None or cap is None:
                raise ValueError("between bracket is missing a boundary")
            values.extend([floor, cap + 1])
        floor5 = parse_optional_strike(floors[5])
        if floor5 is None:
            raise ValueError("greater bracket is missing its lower floor")
        values.append(floor5 + 1)
        if len(values) != 10:
            raise AssertionError("unexpected threshold count")
        edges[index, :] = values
    return edges


def candidate_probability_grid(location: np.ndarray, scale: np.ndarray,
                               edges: np.ndarray) -> np.ndarray:
    if (not np.isfinite(location).all() or not np.isfinite(scale).all()
            or np.any(scale <= 0) or not np.isfinite(edges).all()):
        raise ValueError("invalid #53 location/scale or D011 boundaries")
    z = (location[:, None] - edges) / scale[:, None]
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
        raise ValueError("frozen #53 bracket probabilities are invalid")
    return probabilities


def blend_score_grid(weather_probabilities: np.ndarray, market: np.ndarray,
                     winner: np.ndarray) -> np.ndarray:
    if weather_probabilities.shape != (len(market), 6):
        raise ValueError("weather probability grid shape mismatch")
    observed = (winner[:, None] <= np.arange(5)[None, :]).astype(float)
    scores = np.empty((len(market), len(LAMBDA_GRID)), dtype=float)
    for index, weather_weight in enumerate(LAMBDA_GRID):
        if weather_weight == 0.0:
            blended = market
        else:
            blended = ((1.0 - weather_weight) * market
                       + weather_weight * weather_probabilities)
        if (not np.isfinite(blended).all() or np.min(blended) < -1e-12
                or np.max(blended) > 1.0 + 1e-12
                or np.max(np.abs(blended.sum(axis=1) - 1.0)) > 2e-9):
            raise ValueError("market-weather linear-pool probabilities are invalid")
        cumulative = np.cumsum(blended, axis=1)[:, :5]
        scores[:, index] = np.square(cumulative - observed).mean(axis=1)
    return scores


def score_rows(probabilities: np.ndarray, winner: np.ndarray) -> np.ndarray:
    cumulative = np.cumsum(probabilities, axis=1)[:, :5]
    observed = (winner[:, None] <= np.arange(5)[None, :]).astype(float)
    return np.square(cumulative - observed).mean(axis=1)


def equal_station_date_means(frame: pd.DataFrame, columns: list[str]) -> dict[str, Any]:
    daily = frame.groupby(["station", "event_local_date"], sort=True)[columns].mean().reset_index()
    station = daily.groupby("station", sort=True)[columns].mean()
    if tuple(station.index) != tuple(sorted(STATIONS)):
        raise ValueError("all eight frozen stations must remain represented")
    means = station.mean(axis=0)
    return {
        "station_dates": int(len(daily)),
        "means": {column: float(means[column]) for column in columns},
        "stations": {
            str(key): {column: float(values[column]) for column in columns}
            for key, values in station.iterrows()
        },
    }


def date_cluster_interval(frame: pd.DataFrame, column: str, seed: int) -> dict[str, Any]:
    daily = frame.groupby(["station", "event_local_date"], sort=True)[column].mean().reset_index()
    dates = tuple(sorted(daily["event_local_date"].unique()))
    date_to_index = {date: index for index, date in enumerate(dates)}
    station_data: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    for station, subset in daily.groupby("station", sort=True):
        station_data[str(station)] = (
            np.asarray([date_to_index[date] for date in subset["event_local_date"]], dtype=int),
            subset[column].to_numpy(dtype=float),
        )
    if tuple(station_data) != tuple(sorted(STATIONS)):
        raise ValueError("calendar-date bootstrap requires all eight stations")
    rng = np.random.default_rng(seed)
    draws = np.empty(BOOTSTRAP_REPLICATES, dtype=float)
    for replicate in range(BOOTSTRAP_REPLICATES):
        sampled_dates = rng.integers(0, len(dates), size=len(dates))
        counts = np.bincount(sampled_dates, minlength=len(dates))
        station_means = []
        for date_indices, values in station_data.values():
            weights = counts[date_indices]
            total_weight = int(weights.sum())
            if total_weight == 0:
                raise ValueError("a calendar-date bootstrap draw omitted a station")
            station_means.append(float(np.dot(values, weights) / total_weight))
        draws[replicate] = float(np.mean(station_means))
    return {
        "lower_95": float(np.quantile(draws, 0.025)),
        "upper_95": float(np.quantile(draws, 0.975)),
        "replicates": BOOTSTRAP_REPLICATES,
        "seed": seed,
        "unit": "calendar event date, resampled jointly across stations",
    }


def fit_daily_weights(exact: pd.DataFrame, scores: np.ndarray) -> tuple[dict[pd.Timestamp, int], dict[str, Any]]:
    timestamps = pd.to_datetime(exact["decision_time_utc"], utc=True, errors="raise")
    utc_days = timestamps.dt.floor("D")
    columns = [f"w{value:.2f}" for value in LAMBDA_GRID]
    fit_by_day: dict[pd.Timestamp, int] = {}
    counts = {f"{value:.2f}": 0 for value in LAMBDA_GRID}
    eligible_days = 0
    default_days = 0
    for day in sorted(utc_days.unique()):
        test_day = pd.Timestamp(day)
        cutoff = test_day - pd.Timedelta(days=EMBARGO_DAYS)
        train_mask = timestamps < cutoff
        train_indices = np.flatnonzero(train_mask.to_numpy())
        selected = BASE_LAMBDA_INDEX
        if len(train_indices) >= MIN_TRAIN_ROWS:
            train_keys = exact.loc[train_mask, ["station", "event_local_date"]]
            station_dates = int(train_keys.drop_duplicates().shape[0])
            station_count = int(train_keys["station"].nunique())
            if station_dates >= MIN_TRAIN_STATION_DATES and station_count >= MIN_TRAIN_STATIONS:
                objective_frame = pd.DataFrame(scores[train_indices], columns=columns)
                objective_frame["station"] = train_keys["station"].to_numpy()
                objective_frame["event_local_date"] = train_keys["event_local_date"].to_numpy()
                station_date_means = objective_frame.groupby(
                    ["station", "event_local_date"], sort=True
                )[columns].mean()
                station_means = station_date_means.groupby("station", sort=True)[columns].mean()
                objective = station_means.mean(axis=0).to_numpy(dtype=float)
                best = float(np.min(objective))
                baseline = float(objective[BASE_LAMBDA_INDEX])
                if best < baseline - 1e-12:
                    tied = np.flatnonzero(np.isclose(objective, best, rtol=0.0, atol=1e-12))
                    selected = min(tied.tolist(), key=lambda index: float(LAMBDA_GRID[index]))
                eligible_days += 1
            else:
                default_days += 1
        else:
            default_days += 1
        fit_by_day[test_day] = selected
        counts[f"{LAMBDA_GRID[selected]:.2f}"] += int((utc_days == day).sum())
    return fit_by_day, {
        "utc_days": int(len(fit_by_day)),
        "eligible_fit_days": int(eligible_days),
        "default_weight_days": int(default_days),
        "assigned_matched_rows_by_weather_weight": counts,
        "grid_min": float(LAMBDA_GRID[0]),
        "grid_max": float(LAMBDA_GRID[-1]),
        "grid_step": 0.05,
        "baseline_weather_weight": 0.0,
        "minimum_train_rows": MIN_TRAIN_ROWS,
        "minimum_train_station_dates": MIN_TRAIN_STATION_DATES,
        "minimum_train_stations": MIN_TRAIN_STATIONS,
        "embargo_days": EMBARGO_DAYS,
    }


def exact_quote_mask(frame: pd.DataFrame) -> pd.Series:
    mask = frame["match_type"].astype(str).eq("exact_minute")
    if not mask.any():
        raise ValueError("benchmark has no frozen exact_minute rows")
    exact = frame.loc[mask]
    aligned: list[bool] = []
    for row in exact[["decision_epoch", "market_completion_epoch", "selected_quote_epochs"]].itertuples(index=False):
        try:
            decision_epoch = int(row.decision_epoch)
            quote_epochs = [int(value) for value in str(row.selected_quote_epochs).split("|")]
            aligned.append(
                len(quote_epochs) == 6
                and all(value == decision_epoch for value in quote_epochs)
                and int(row.market_completion_epoch) == decision_epoch
            )
        except (TypeError, ValueError):
            aligned.append(False)
    keep = pd.Series(False, index=frame.index)
    keep.loc[exact.index] = aligned
    return keep


def key_only_preflight(repo: Path) -> dict[str, Any]:
    """Verify frozen input identities and exact-key coverage without outcome fields."""
    _registry, prereg_commit = committed_protocol(repo)
    candidate_blob = verify_blob(repo, CANDIDATE_COMMIT, CANDIDATE_REL,
                                 CANDIDATE_BYTES, CANDIDATE_SHA256, "R7 #53 predictions")
    benchmark_blob = verify_blob(repo, BENCHMARK_COMMIT, BENCHMARK_REL,
                                 BENCHMARK_BYTES, BENCHMARK_SHA256, "exact-time benchmark")
    candidate = pd.read_csv(
        io.BytesIO(candidate_blob), compression="gzip", usecols=list(KEYS),
        dtype={"station": str, "event_local_date": str, "decision_time_utc": str},
        engine="pyarrow",
    )
    benchmark_columns = [
        *KEYS, "match_type", "decision_epoch", "market_completion_epoch", "selected_quote_epochs",
    ]
    benchmark = pd.read_csv(
        io.BytesIO(benchmark_blob), compression="gzip", usecols=benchmark_columns,
        dtype={"station": str, "event_local_date": str, "decision_time_utc": str,
               "decision_epoch": str, "market_completion_epoch": str,
               "selected_quote_epochs": str},
        engine="pyarrow",
    )
    if len(candidate) != N_CANDIDATE or candidate.duplicated(list(KEYS)).any():
        raise ValueError("frozen #53 key census differs from preregistration")
    if len(benchmark) != 31_412 or benchmark.duplicated(list(KEYS)).any():
        raise ValueError("frozen benchmark key census differs from preregistration")
    if set(candidate["station"].unique()) != set(STATIONS):
        raise ValueError("frozen #53 key census omits a station")
    exact = benchmark.loc[exact_quote_mask(benchmark)].copy()
    if (len(exact) != N_EXACT_MARKET
            or exact[["station", "event_local_date"]].drop_duplicates().shape[0] != N_STATION_DATES
            or exact.duplicated(list(KEYS)).any()
            or set(exact["station"].unique()) != set(STATIONS)):
        raise ValueError("exact-time benchmark key census differs from preregistration")
    if (exact["event_local_date"].min() != "2026-01-31"
            or exact["event_local_date"].max() != "2026-06-29"):
        raise ValueError("exact-time benchmark date range differs from preregistration")
    joined = exact.merge(candidate, on=list(KEYS), how="left", validate="one_to_one", indicator=True)
    matched_count = int(joined["_merge"].eq("both").sum())
    fallback = joined.loc[joined["_merge"].eq("left_only"), "station"].value_counts().to_dict()
    fallback_by_station = {str(key): int(value) for key, value in fallback.items()}
    if (matched_count, len(joined) - matched_count) != (N_CANDIDATE_MATCH, N_MARKET_FALLBACK):
        raise ValueError("exact-time #53 match/fallback counts differ from preregistration")
    matched = joined.loc[joined["_merge"].eq("both")]
    if (matched[["station", "event_local_date"]].drop_duplicates().shape[0] != N_MATCHED_STATION_DATES
            or matched["event_local_date"].nunique() != N_MATCHED_EVENT_DATES):
        raise ValueError("exact-time #53 matched date support differs from preregistration")
    if fallback_by_station != FALLBACK_BY_STATION:
        raise ValueError("exact-time #53 fallback station coverage differs from preregistration")
    return {
        "experiment_id": EXPERIMENT_ID,
        "preregistration_commit": prereg_commit,
        "outcome_fields_loaded": False,
        "candidate": {"commit": CANDIDATE_COMMIT, "bytes": len(candidate_blob),
                      "sha256": sha256_bytes(candidate_blob), "rows": len(candidate),
                      "unique_keys": int(candidate.drop_duplicates(list(KEYS)).shape[0])},
        "benchmark": {"commit": BENCHMARK_COMMIT, "bytes": len(benchmark_blob),
                      "sha256": sha256_bytes(benchmark_blob), "parent_rows": len(benchmark),
                      "exact_time_rows": len(exact), "station_dates": N_STATION_DATES,
                      "date_range": [exact["event_local_date"].min(), exact["event_local_date"].max()]},
        "exact_time_candidate_matches": matched_count,
        "matched_station_dates": N_MATCHED_STATION_DATES,
        "matched_event_dates": N_MATCHED_EVENT_DATES,
        "midpoint_only_fallback_rows": len(joined) - matched_count,
        "fallback_by_station": fallback_by_station,
    }


def run(repo: Path) -> dict[str, Any]:
    _registry, prereg_commit = committed_protocol(repo)
    candidate_blob = verify_blob(repo, CANDIDATE_COMMIT, CANDIDATE_REL,
                                 CANDIDATE_BYTES, CANDIDATE_SHA256, "R7 #53 predictions")
    benchmark_blob = verify_blob(repo, BENCHMARK_COMMIT, BENCHMARK_REL,
                                 BENCHMARK_BYTES, BENCHMARK_SHA256, "exact-time benchmark")
    candidate = pd.read_csv(
        io.BytesIO(candidate_blob), compression="gzip",
        usecols=[*KEYS, "candidate_scale_f", "prequential_location_f"],
        dtype={"station": str, "event_local_date": str, "decision_time_utc": str},
        engine="pyarrow",
    )
    benchmark_columns = [
        *KEYS, "local_time_band", "match_type", "decision_epoch", "market_completion_epoch",
        "selected_quote_epochs", "contract_strike_types", "contract_floor_strikes",
        "contract_cap_strikes", "winner_index", "market_probabilities", "market_rps",
    ]
    benchmark = pd.read_csv(
        io.BytesIO(benchmark_blob), compression="gzip", usecols=benchmark_columns,
        dtype={"station": str, "event_local_date": str, "decision_time_utc": str,
               "decision_epoch": str, "market_completion_epoch": str,
               "selected_quote_epochs": str},
        engine="pyarrow",
    )
    if len(candidate) != N_CANDIDATE or candidate.duplicated(list(KEYS)).any():
        raise ValueError("frozen #53 candidate row/key count mismatch")
    if len(benchmark) != 31_412 or benchmark.duplicated(list(KEYS)).any():
        raise ValueError("frozen parent benchmark row/key count mismatch")
    if set(candidate["station"].unique()) != set(STATIONS) or set(benchmark["station"].unique()) != set(STATIONS):
        raise ValueError("frozen candidate or benchmark station set mismatch")
    candidate_params = candidate[["prequential_location_f", "candidate_scale_f"]].to_numpy(dtype=float)
    if not np.isfinite(candidate_params).all() or np.any(candidate_params[:, 1] <= 0):
        raise ValueError("frozen #53 location or positive scale invalid")

    exact_market = benchmark.loc[exact_quote_mask(benchmark)].copy()
    if (len(exact_market) != N_EXACT_MARKET
            or exact_market[["station", "event_local_date"]].drop_duplicates().shape[0] != N_STATION_DATES
            or exact_market.duplicated(list(KEYS)).any()):
        raise ValueError("exact-time row/key or station-date census differs from preregistration")
    if set(exact_market["station"].unique()) != set(STATIONS):
        raise ValueError("exact-time market sample omits a frozen station")
    if (exact_market["event_local_date"].min() != "2026-01-31"
            or exact_market["event_local_date"].max() != "2026-06-29"):
        raise ValueError("exact-time event-date scope differs from preregistration")

    joined = exact_market.merge(candidate, on=list(KEYS), how="left", validate="one_to_one", indicator=True)
    matched_count = int(joined["_merge"].eq("both").sum())
    fallback_count = int(joined["_merge"].eq("left_only").sum())
    fallback_by_station = {
        str(key): int(value)
        for key, value in joined.loc[joined["_merge"].eq("left_only"), "station"].value_counts().to_dict().items()
    }
    if (matched_count, fallback_count) != (N_CANDIDATE_MATCH, N_MARKET_FALLBACK):
        raise ValueError("exact-time #53 match/fallback census differs from preregistration")
    matched_keys = joined.loc[joined["_merge"].eq("both")]
    if (matched_keys[["station", "event_local_date"]].drop_duplicates().shape[0] != N_MATCHED_STATION_DATES
            or matched_keys["event_local_date"].nunique() != N_MATCHED_EVENT_DATES):
        raise ValueError("exact-time #53 matched date support differs from preregistration")
    if fallback_by_station != FALLBACK_BY_STATION:
        raise ValueError("exact-time market-only fallback station coverage differs")

    all_rows = joined.to_dict(orient="records")
    winners_all = np.asarray([int(row["winner_index"]) for row in all_rows], dtype=int)
    if not np.isin(winners_all, np.arange(6)).all():
        raise ValueError("winner index outside the six ordered D011 outcomes")
    market_all = np.vstack([parse_probability(row["market_probabilities"], "midpoint") for row in all_rows])
    market_rps_all = score_rows(market_all, winners_all)
    for index, row in enumerate(all_rows):
        if not math.isclose(market_rps_all[index], float(row["market_rps"]), rel_tol=0.0, abs_tol=2e-12):
            raise ValueError("row-level exact-time midpoint RPS failed reproduction")

    matched = joined.loc[joined["_merge"].eq("both")].copy().reset_index(drop=True)
    matched_records = matched.to_dict(orient="records")
    edges = parse_edges(matched)
    location = matched["prequential_location_f"].to_numpy(dtype=float)
    scale = matched["candidate_scale_f"].to_numpy(dtype=float)
    winner = matched["winner_index"].to_numpy(dtype=int)
    market_matched = np.vstack([
        parse_probability(row["market_probabilities"], "matched midpoint")
        for row in matched_records
    ])
    weather_probabilities = candidate_probability_grid(location, scale, edges)
    scores_by_weight = blend_score_grid(weather_probabilities, market_matched, winner)
    fit_by_day, fit_diagnostics = fit_daily_weights(matched, scores_by_weight)
    matched_times = pd.to_datetime(matched["decision_time_utc"], utc=True, errors="raise")
    matched_days = matched_times.dt.floor("D")
    selected_indices = np.asarray(
        [fit_by_day[pd.Timestamp(day)] for day in matched_days], dtype=int
    )
    adapted_matched = scores_by_weight[np.arange(len(matched)), selected_indices]
    weather_matched = score_rows(weather_probabilities, winner)
    weights_assigned = LAMBDA_GRID[selected_indices]

    joined["market_rps_rebuilt"] = market_rps_all
    joined["adapted_rps"] = market_rps_all
    joined["weather_only_policy_rps"] = market_rps_all
    matched_positions = np.flatnonzero(joined["_merge"].eq("both").to_numpy())
    joined.loc[matched_positions, "adapted_rps"] = adapted_matched
    joined.loc[matched_positions, "weather_only_policy_rps"] = weather_matched
    joined["delta_vs_market"] = joined["adapted_rps"] - joined["market_rps_rebuilt"]
    joined["delta_vs_weather_policy"] = joined["adapted_rps"] - joined["weather_only_policy_rps"]
    joined["winner_class"] = np.where(joined["winner_index"].astype(int).isin([0, 5]), "open_tail", "interior")

    matched["adapted_rps"] = adapted_matched
    matched["market_rps_rebuilt"] = score_rows(market_matched, winner)
    matched["weather_only_policy_rps"] = weather_matched
    matched["delta_vs_market"] = matched["adapted_rps"] - matched["market_rps_rebuilt"]
    matched["delta_vs_weather_policy"] = matched["adapted_rps"] - matched["weather_only_policy_rps"]

    # Record the selected weight only for exact candidate matches; unmatched rows use market-only.
    joined["weather_weight"] = np.nan
    joined.loc[matched_positions, "weather_weight"] = weights_assigned
    all_metrics = equal_station_date_means(
        joined, ["adapted_rps", "market_rps_rebuilt", "weather_only_policy_rps",
                 "delta_vs_market", "delta_vs_weather_policy"]
    )
    primary_delta = all_metrics["means"]["delta_vs_market"]
    weather_delta = all_metrics["means"]["delta_vs_weather_policy"]
    primary_interval = date_cluster_interval(joined, "delta_vs_market", 20261117)
    weather_interval = date_cluster_interval(joined, "delta_vs_weather_policy", 20261118)
    matched_metrics = equal_station_date_means(
        matched, ["adapted_rps", "market_rps_rebuilt", "weather_only_policy_rps",
                  "delta_vs_market", "delta_vs_weather_policy"]
    )
    matched_interval = date_cluster_interval(matched, "delta_vs_market", 20261120)
    station_deltas = {
        station: all_metrics["stations"][station]["delta_vs_market"] for station in STATIONS
    }
    station_wins = sum(value < 0.0 for value in station_deltas.values())
    tail_delta = float(joined.loc[joined["winner_class"].eq("open_tail"), "delta_vs_market"].mean())
    positive_weight_fraction = float(np.mean(weights_assigned > 0.0))
    primary_gate = (
        primary_delta <= -0.001 and primary_interval["upper_95"] < 0.0
        and station_wins >= 6 and max(station_deltas.values()) <= 0.005
        and tail_delta <= 0.005
    )
    if primary_gate:
        verdict = "DEVELOPMENT_MARKET_SCORE_IMPROVEMENT"
    elif primary_delta >= -1e-12 and positive_weight_fraction == 0.0:
        verdict = "NO_INCREMENTAL_WEATHER_VALUE_ON_EXPOSED_DEVELOPMENT_DATA"
    elif primary_delta > 0.0:
        verdict = "REJECT_ON_EXPOSED_DEVELOPMENT_DATA"
    else:
        verdict = "INCONCLUSIVE_ON_EXPOSED_DEVELOPMENT_DATA"

    by_local_time_band = {}
    for name, subset in joined.groupby("local_time_band", sort=True, dropna=False):
        by_local_time_band[str(name)] = {
            "rows": int(len(subset)),
            "delta_vs_market": float(subset["delta_vs_market"].mean()),
            "positive_weather_weight_rows": int((subset["weather_weight"] > 0.0).sum()),
        }
    by_winner_class = {}
    for name, subset in joined.groupby("winner_class", sort=True):
        by_winner_class[str(name)] = {
            "rows": int(len(subset)),
            "delta_vs_market": float(subset["delta_vs_market"].mean()),
        }
    station_results = {
        station: {
            "station_dates": int(joined.loc[joined["station"].eq(station), "event_local_date"].nunique()),
            "adapted_rps": all_metrics["stations"][station]["adapted_rps"],
            "midpoint_rps": all_metrics["stations"][station]["market_rps_rebuilt"],
            "weather_only_with_market_fallback_rps": all_metrics["stations"][station]["weather_only_policy_rps"],
            "delta_vs_market": all_metrics["stations"][station]["delta_vs_market"],
            "candidate_matches": int(joined.loc[joined["station"].eq(station), "_merge"].eq("both").sum()),
            "market_only_fallback_rows": int(fallback_by_station.get(station, 0)),
        }
        for station in STATIONS
    }
    return {
        "experiment_id": EXPERIMENT_ID,
        "status": "SCORED_DEVELOPMENT_ONLY",
        "verdict": verdict,
        "preregistration_commit": prereg_commit,
        "data_collection": {"new_weather_data": False, "new_market_data": False, "new_outcome_data": False},
        "candidate": {"source_task": 53, "commit": CANDIDATE_COMMIT,
                      "sha256": CANDIDATE_SHA256, "bytes": CANDIDATE_BYTES,
                      "rows": len(candidate),
                      "distribution": "frozen prequential_location_f and candidate_scale_f; S(k)=sigmoid((location-k)/scale)"},
        "benchmark": {"commit": BENCHMARK_COMMIT, "sha256": BENCHMARK_SHA256,
                      "bytes": BENCHMARK_BYTES, "parent_rows": len(benchmark),
                      "exact_time_rows": len(joined), "station_dates": all_metrics["station_dates"],
                      "exact_candidate_matches": matched_count, "market_only_fallback_rows": fallback_count,
                      "fallback_by_station": fallback_by_station,
                      "date_range": [str(joined["event_local_date"].min()), str(joined["event_local_date"].max())]},
        "fit": {**fit_diagnostics,
                "positive_weather_weight_fraction_on_matched_rows": positive_weight_fraction,
                "mean_assigned_weather_weight": float(np.mean(weights_assigned))},
        "all_key_equal_station_date": {"means": all_metrics["means"], "stations": station_results},
        "matched_only_equal_station_date": {"rows": len(matched), "station_dates": matched_metrics["station_dates"],
                                            "means": matched_metrics["means"], "stations": matched_metrics["stations"],
                                            "delta_vs_market_ci95": matched_interval},
        "paired_date_cluster_intervals95": {
            "delta_vs_market": primary_interval,
            "delta_vs_weather_only_with_market_fallback": weather_interval,
        },
        "diagnostics": {"by_local_time_band": by_local_time_band,
                        "by_winner_class": by_winner_class,
                        "tail_delta_vs_market": tail_delta},
        "gates": {"market_incremental_rps_pass": bool(primary_gate),
                  "market_rps_delta": float(primary_delta),
                  "market_rps_delta_ci_upper": primary_interval["upper_95"],
                  "weather_only_policy_delta_vs_market": float(weather_delta),
                  "station_means_improved_vs_market": int(station_wins),
                  "positive_weather_weight_fraction": positive_weight_fraction,
                  "open_tail_delta_vs_market": tail_delta},
        "limitations": [
            "The winner_index remains an ACIS proxy; exact-time quotes do not bind historical event rule versions or independently verified settlement lineage.",
            "All candidate, outcome, and midpoint rows are exposed historical development evidence; intervals are descriptive only.",
            "Normalized midpoint probabilities are not executable bids or asks; fees, spread, slippage, latency, queue position, fills, liquidity, capital, and risk are not evaluated.",
            "Source-ready timing for the historical #53 forecasts is not independently certified.",
            "This exact-time panel overlaps R1 #82, R2 #83, and R2 #84 development; comparisons are correlated and are not independent confirmation.",
            "No historical score establishes market inefficiency, trading edge, fresh confirmation, or production eligibility.",
        ],
    }


def main() -> int:
    repo = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preflight-only", action="store_true",
                        help="verify frozen input keys/coverage without loading labels, prices, or probabilities")
    args = parser.parse_args()
    if args.preflight_only:
        print(json.dumps(key_only_preflight(repo), indent=2, sort_keys=True))
        return 0
    result = run(repo)
    out_dir = repo / RESULT_REL
    out_dir.mkdir(parents=True, exist_ok=True)
    metrics_path = out_dir / "metrics.json"
    metrics_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    means = result["all_key_equal_station_date"]["means"]
    intervals = result["paired_date_cluster_intervals95"]
    report = [
        f"# Prequential R7 #53 Weather Contribution to Exact-time Market PMFs ({EXPERIMENT_ID})",
        "",
        f"**Verdict:** `{result['verdict']}`. Exposed proxy development only; no trading or settlement claim.",
        "",
        "## Frozen method",
        "",
        "On each exact-time benchmark row with a frozen #53 forecast, the candidate is an arithmetic pool `p=(1-w)*midpoint+w*#53`. The #53 six-bin PMF uses the already saved prequential center and scale with the frozen logistic survival mapping at each D011 bracket boundary. The score fits one pooled weather weight per UTC day from exact-key historical rows strictly earlier than the seven-day embargo cutoff. The fixed grid is 0.00–1.00 in 0.05 steps; fitting uses equal station-date and station weighting, with `w=0` for insufficient support or no training improvement. Rows without exact #53 forecasts remain market-only. Market probabilities are a contemporaneous input and are used in fitting; no new data were collected.",
        "",
        "## Results",
        "",
        f"Exact-time population: {result['benchmark']['exact_time_rows']:,} decisions across {result['benchmark']['station_dates']:,} station-dates and eight stations; {result['benchmark']['exact_candidate_matches']:,} #53 matches and {result['benchmark']['market_only_fallback_rows']:,} market-only rows.",
        f"Adapted policy RPS: {means['adapted_rps']:.8f}; midpoint RPS: {means['market_rps_rebuilt']:.8f}; delta: {means['delta_vs_market']:+.8f}.",
        f"Paired calendar-date 95% interval for adapted-minus-midpoint: [{intervals['delta_vs_market']['lower_95']:+.8f}, {intervals['delta_vs_market']['upper_95']:+.8f}].",
        f"#53-only policy with market fallback RPS: {means['weather_only_policy_rps']:.8f}; delta versus midpoint: {means['delta_vs_weather_policy']:+.8f}.",
        f"Matched-only #53 pool delta versus midpoint: {result['matched_only_equal_station_date']['means']['delta_vs_market']:+.8f}; paired date-cluster 95% interval: [{result['matched_only_equal_station_date']['delta_vs_market_ci95']['lower_95']:+.8f}, {result['matched_only_equal_station_date']['delta_vs_market_ci95']['upper_95']:+.8f}].",
        f"Positive weather weight assigned to {result['fit']['positive_weather_weight_fraction_on_matched_rows']:.1%} of matched rows; mean weight: {result['fit']['mean_assigned_weather_weight']:.4f}.",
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
        "scorer_sha256": sha256_bytes(normalized_working_bytes(Path(__file__).resolve())),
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
                      "means": means, "gates": result["gates"],
                      "metrics": str(metrics_path), "report": str(report_path),
                      "manifest": str(manifest_path)}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
