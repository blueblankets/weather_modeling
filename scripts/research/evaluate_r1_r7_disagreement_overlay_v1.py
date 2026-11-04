#!/usr/bin/env python3
"""Test a past-only high-disagreement R7 #53 overlay on exact-time midpoint PMFs."""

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


EXPERIMENT_ID = "r1_r7_disagreement_overlay_v1"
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
TV_QUANTILE = 0.90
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


def total_variation_distance(weather: np.ndarray, market: np.ndarray) -> np.ndarray:
    if weather.shape != market.shape or weather.ndim != 2 or weather.shape[1] != 6:
        raise ValueError("weather and market PMF arrays must both have six bins")
    distance = 0.5 * np.abs(weather - market).sum(axis=1)
    if not np.isfinite(distance).all() or np.any(distance < -1e-12) or np.any(distance > 1.0 + 1e-12):
        raise ValueError("total-variation distance is invalid")
    return distance


def fit_daily_thresholds(exact: pd.DataFrame, distance: np.ndarray) -> tuple[dict[pd.Timestamp, float | None], dict[str, Any]]:
    """Set each day's threshold from past PMF disagreements only; labels are not used."""
    if len(exact) != len(distance):
        raise ValueError("distance length differs from matched rows")
    timestamps = pd.to_datetime(exact["decision_time_utc"], utc=True, errors="raise")
    utc_days = timestamps.dt.floor("D")
    threshold_by_day: dict[pd.Timestamp, float | None] = {}
    eligible_days = 0
    default_days = 0
    for day in sorted(utc_days.unique()):
        test_day = pd.Timestamp(day)
        cutoff = test_day - pd.Timedelta(days=EMBARGO_DAYS)
        train_mask = timestamps < cutoff
        train_indices = np.flatnonzero(train_mask.to_numpy())
        threshold: float | None = None
        if len(train_indices) >= MIN_TRAIN_ROWS:
            train_keys = exact.loc[train_mask, ["station", "event_local_date"]]
            station_dates = int(train_keys.drop_duplicates().shape[0])
            station_count = int(train_keys["station"].nunique())
            if station_dates >= MIN_TRAIN_STATION_DATES and station_count >= MIN_TRAIN_STATIONS:
                threshold = float(np.quantile(distance[train_indices], TV_QUANTILE, method="linear"))
                eligible_days += 1
            else:
                default_days += 1
        else:
            default_days += 1
        threshold_by_day[test_day] = threshold
    return threshold_by_day, {
        "utc_days": int(len(threshold_by_day)),
        "eligible_threshold_days": int(eligible_days),
        "default_no_trigger_days": int(default_days),
        "threshold_quantile": TV_QUANTILE,
        "threshold_quantile_method": "linear",
        "threshold_rule": "trigger only when current distance is strictly greater than the past-only threshold",
        "minimum_train_rows": MIN_TRAIN_ROWS,
        "minimum_train_station_dates": MIN_TRAIN_STATION_DATES,
        "minimum_train_stations": MIN_TRAIN_STATIONS,
        "embargo_days": EMBARGO_DAYS,
    }


def daily_trigger_mask(exact: pd.DataFrame, distance: np.ndarray,
                       threshold_by_day: dict[pd.Timestamp, float | None]) -> tuple[np.ndarray, np.ndarray]:
    timestamps = pd.to_datetime(exact["decision_time_utc"], utc=True, errors="raise")
    days = timestamps.dt.floor("D")
    thresholds = np.asarray([threshold_by_day[pd.Timestamp(day)] for day in days], dtype=object)
    eligible = np.asarray([value is not None for value in thresholds], dtype=bool)
    numeric_thresholds = np.asarray([float(value) if value is not None else np.nan for value in thresholds])
    trigger = eligible & (distance > numeric_thresholds)
    return trigger, numeric_thresholds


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


def load_input_scope(repo: Path, include_outcomes: bool) -> dict[str, Any]:
    _registry, protocol_commit = committed_protocol(repo)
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
        "contract_cap_strikes", "market_probabilities",
    ]
    if include_outcomes:
        benchmark_columns.extend(["winner_index", "market_rps"])
    benchmark_dtypes = {
        "station": str, "event_local_date": str, "decision_time_utc": str,
        "decision_epoch": str, "market_completion_epoch": str, "selected_quote_epochs": str,
    }
    benchmark = pd.read_csv(
        io.BytesIO(benchmark_blob), compression="gzip", usecols=benchmark_columns,
        dtype=benchmark_dtypes, engine="pyarrow",
    )
    if len(candidate) != N_CANDIDATE or candidate.duplicated(list(KEYS)).any():
        raise ValueError("frozen #53 candidate row/key count mismatch")
    if len(benchmark) != 31_412 or benchmark.duplicated(list(KEYS)).any():
        raise ValueError("frozen benchmark row/key count mismatch")
    if set(candidate["station"].unique()) != set(STATIONS) or set(benchmark["station"].unique()) != set(STATIONS):
        raise ValueError("frozen candidate or benchmark station set mismatch")
    params = candidate[["prequential_location_f", "candidate_scale_f"]].to_numpy(dtype=float)
    if not np.isfinite(params).all() or np.any(params[:, 1] <= 0):
        raise ValueError("frozen #53 location or positive scale invalid")

    exact_market = benchmark.loc[exact_quote_mask(benchmark)].copy()
    if (len(exact_market) != N_EXACT_MARKET
            or exact_market[["station", "event_local_date"]].drop_duplicates().shape[0] != N_STATION_DATES
            or exact_market.duplicated(list(KEYS)).any()
            or set(exact_market["station"].unique()) != set(STATIONS)):
        raise ValueError("exact-time market row/key census differs from preregistration")
    if (exact_market["event_local_date"].min() != "2026-01-31"
            or exact_market["event_local_date"].max() != "2026-06-29"):
        raise ValueError("exact-time market date range differs from preregistration")

    joined = exact_market.merge(candidate, on=list(KEYS), how="left", validate="one_to_one", indicator=True)
    matched_count = int(joined["_merge"].eq("both").sum())
    fallback_count = int(joined["_merge"].eq("left_only").sum())
    fallback_by_station = {
        str(key): int(value)
        for key, value in joined.loc[joined["_merge"].eq("left_only"), "station"].value_counts().to_dict().items()
    }
    if (matched_count, fallback_count) != (N_CANDIDATE_MATCH, N_MARKET_FALLBACK):
        raise ValueError("exact-time #53 match/fallback census differs from preregistration")
    if fallback_by_station != FALLBACK_BY_STATION:
        raise ValueError("exact-time #53 fallback station coverage differs")
    matched = joined.loc[joined["_merge"].eq("both")].copy().reset_index(drop=True)
    if (matched[["station", "event_local_date"]].drop_duplicates().shape[0] != N_MATCHED_STATION_DATES
            or matched["event_local_date"].nunique() != N_MATCHED_EVENT_DATES):
        raise ValueError("exact-time #53 matched date support differs from preregistration")

    edges = parse_edges(matched)
    location = matched["prequential_location_f"].to_numpy(dtype=float)
    scale = matched["candidate_scale_f"].to_numpy(dtype=float)
    weather = candidate_probability_grid(location, scale, edges)
    market_matched = np.vstack([
        parse_probability(value, "matched midpoint") for value in matched["market_probabilities"]
    ])
    distance = total_variation_distance(weather, market_matched)
    thresholds, fit_diagnostics = fit_daily_thresholds(matched, distance)
    trigger, threshold_values = daily_trigger_mask(matched, distance, thresholds)
    matched["tv_distance"] = distance
    matched["tv_threshold"] = threshold_values
    matched["triggered"] = trigger
    return {
        "protocol_commit": protocol_commit,
        "candidate_blob": candidate_blob,
        "benchmark_blob": benchmark_blob,
        "candidate": candidate,
        "benchmark": benchmark,
        "exact_market": exact_market,
        "joined": joined,
        "matched": matched,
        "weather_probabilities": weather,
        "market_matched": market_matched,
        "distance": distance,
        "threshold_values": threshold_values,
        "trigger": trigger,
        "fit_diagnostics": fit_diagnostics,
        "threshold_by_day": thresholds,
        "matched_count": matched_count,
        "fallback_count": fallback_count,
        "fallback_by_station": fallback_by_station,
    }


def coverage_diagnostics(matched: pd.DataFrame) -> dict[str, Any]:
    trigger_count = int(matched["triggered"].sum())
    station_date_counts = matched.groupby(
        ["station", "event_local_date"], sort=True
    )["triggered"].sum()
    by_station = {}
    for station, subset in matched.groupby("station", sort=True):
        by_station[str(station)] = {
            "matched_rows": int(len(subset)),
            "triggered_rows": int(subset["triggered"].sum()),
            "trigger_rate": float(subset["triggered"].mean()),
        }
    by_local_time_band = {}
    for name, subset in matched.groupby("local_time_band", sort=True, dropna=False):
        by_local_time_band[str(name)] = {
            "matched_rows": int(len(subset)),
            "triggered_rows": int(subset["triggered"].sum()),
            "trigger_rate": float(subset["triggered"].mean()),
        }
    months = pd.to_datetime(matched["event_local_date"], errors="raise").dt.strftime("%Y-%m")
    by_month = {}
    for name, positions in months.groupby(months).groups.items():
        subset = matched.loc[positions]
        by_month[str(name)] = {
            "matched_rows": int(len(subset)),
            "triggered_rows": int(subset["triggered"].sum()),
            "trigger_rate": float(subset["triggered"].mean()),
        }
    eligible_thresholds = matched.loc[np.isfinite(matched["tv_threshold"]), "tv_threshold"].to_numpy(dtype=float)
    threshold_summary = {
        "eligible_row_threshold_min": float(np.min(eligible_thresholds)) if len(eligible_thresholds) else None,
        "eligible_row_threshold_median": float(np.median(eligible_thresholds)) if len(eligible_thresholds) else None,
        "eligible_row_threshold_max": float(np.max(eligible_thresholds)) if len(eligible_thresholds) else None,
    }
    return {
        "matched_rows": int(len(matched)),
        "triggered_rows": trigger_count,
        "trigger_rate": float(trigger_count / len(matched)) if len(matched) else 0.0,
        "station_dates": int(len(station_date_counts)),
        "station_dates_with_any_trigger": int((station_date_counts > 0).sum()),
        "station_dates_without_trigger": int((station_date_counts == 0).sum()),
        "threshold_summary": threshold_summary,
        "by_station": by_station,
        "by_local_time_band": by_local_time_band,
        "by_month": by_month,
    }


def input_only_preflight(repo: Path) -> dict[str, Any]:
    scope = load_input_scope(repo, include_outcomes=False)
    return {
        "experiment_id": EXPERIMENT_ID,
        "protocol_commit": scope["protocol_commit"],
        "outcome_fields_loaded": False,
        "candidate": {
            "commit": CANDIDATE_COMMIT,
            "bytes": len(scope["candidate_blob"]),
            "sha256": sha256_bytes(scope["candidate_blob"]),
            "rows": len(scope["candidate"]),
            "unique_keys": int(scope["candidate"].drop_duplicates(list(KEYS)).shape[0]),
        },
        "benchmark": {
            "commit": BENCHMARK_COMMIT,
            "bytes": len(scope["benchmark_blob"]),
            "sha256": sha256_bytes(scope["benchmark_blob"]),
            "parent_rows": len(scope["benchmark"]),
            "exact_time_rows": len(scope["exact_market"]),
            "station_dates": int(scope["exact_market"][["station", "event_local_date"]].drop_duplicates().shape[0]),
            "date_range": [scope["exact_market"]["event_local_date"].min(), scope["exact_market"]["event_local_date"].max()],
        },
        "exact_time_candidate_matches": scope["matched_count"],
        "matched_station_dates": N_MATCHED_STATION_DATES,
        "matched_event_dates": N_MATCHED_EVENT_DATES,
        "midpoint_only_fallback_rows": scope["fallback_count"],
        "fallback_by_station": scope["fallback_by_station"],
        "threshold_fit": scope["fit_diagnostics"],
        "trigger_coverage": coverage_diagnostics(scope["matched"]),
    }


def run(repo: Path) -> dict[str, Any]:
    scope = load_input_scope(repo, include_outcomes=True)
    joined = scope["joined"].copy()
    matched = scope["matched"].copy()
    winners_all = joined["winner_index"].to_numpy(dtype=int)
    if not np.isin(winners_all, np.arange(6)).all():
        raise ValueError("winner index outside the six ordered D011 outcomes")
    market_all = np.vstack([
        parse_probability(value, "midpoint") for value in joined["market_probabilities"]
    ])
    market_rps = score_rows(market_all, winners_all)
    stored_market_rps = joined["market_rps"].to_numpy(dtype=float)
    if not np.isfinite(stored_market_rps).all() or not np.allclose(
        market_rps, stored_market_rps, rtol=0.0, atol=2e-12
    ):
        raise ValueError("row-level exact-time midpoint RPS failed reproduction")

    matched_positions = np.flatnonzero(joined["_merge"].eq("both").to_numpy())
    triggered_within_matched = np.flatnonzero(scope["trigger"])
    triggered_positions = matched_positions[triggered_within_matched]
    adapted_probabilities = market_all.copy()
    adapted_probabilities[triggered_positions] = scope["weather_probabilities"][scope["trigger"]]
    if (not np.isfinite(adapted_probabilities).all()
            or np.min(adapted_probabilities) < -1e-12
            or np.max(adapted_probabilities) > 1.0 + 1e-12
            or np.max(np.abs(adapted_probabilities.sum(axis=1) - 1.0)) > 2e-9):
        raise ValueError("sparse overlay PMFs are invalid")
    adapted_rps = score_rows(adapted_probabilities, winners_all)

    joined["market_rps_rebuilt"] = market_rps
    joined["adapted_rps"] = adapted_rps
    joined["delta_vs_market"] = adapted_rps - market_rps
    joined["winner_class"] = np.where(joined["winner_index"].isin([0, 5]), "open_tail", "interior")
    joined["triggered"] = False
    joined["tv_distance"] = np.nan
    joined["tv_threshold"] = np.nan
    joined.loc[matched_positions, "triggered"] = scope["trigger"]
    joined.loc[matched_positions, "tv_distance"] = scope["distance"]
    joined.loc[matched_positions, "tv_threshold"] = scope["threshold_values"]
    matched = joined.loc[joined["_merge"].eq("both")].copy().reset_index(drop=True)
    matched["candidate_rps"] = score_rows(scope["weather_probabilities"], matched["winner_index"].to_numpy(dtype=int))
    matched["candidate_delta_vs_market"] = matched["candidate_rps"] - matched["market_rps_rebuilt"]

    columns = ["adapted_rps", "market_rps_rebuilt", "delta_vs_market"]
    all_metrics = equal_station_date_means(joined, columns)
    matched_metrics = equal_station_date_means(matched, columns)
    all_ci = date_cluster_interval(joined, "delta_vs_market", 20261122)
    matched_ci = date_cluster_interval(matched, "delta_vs_market", 20261123)
    station_deltas = {
        station: all_metrics["stations"][station]["delta_vs_market"] for station in STATIONS
    }
    station_wins = sum(value < 0.0 for value in station_deltas.values())
    tail_delta = float(joined.loc[joined["winner_class"].eq("open_tail"), "delta_vs_market"].mean())
    primary_delta = all_metrics["means"]["delta_vs_market"]
    gate = (
        primary_delta <= -0.001 and all_ci["upper_95"] < 0.0
        and station_wins >= 6 and max(station_deltas.values()) <= 0.005
        and tail_delta <= 0.005
    )
    if gate:
        verdict = "DEVELOPMENT_MARKET_SCORE_IMPROVEMENT"
    elif primary_delta > 0.0:
        verdict = "REJECT_ON_EXPOSED_DEVELOPMENT_DATA"
    else:
        verdict = "INCONCLUSIVE_ON_EXPOSED_DEVELOPMENT_DATA"

    triggered = joined.loc[joined["triggered"]].copy()
    conditional = {
        "rows": int(len(triggered)),
        "row_mean_overlay_rps": float(triggered["adapted_rps"].mean()) if len(triggered) else None,
        "row_mean_midpoint_rps": float(triggered["market_rps_rebuilt"].mean()) if len(triggered) else None,
        "row_mean_delta_vs_midpoint": float(triggered["delta_vs_market"].mean()) if len(triggered) else None,
        "by_station": {},
    }
    for station, subset in triggered.groupby("station", sort=True):
        conditional["by_station"][str(station)] = {
            "rows": int(len(subset)),
            "row_mean_delta_vs_midpoint": float(subset["delta_vs_market"].mean()),
        }
    by_winner_class = {}
    for name, subset in joined.groupby("winner_class", sort=True):
        by_winner_class[str(name)] = {
            "rows": int(len(subset)),
            "triggered_rows": int(subset["triggered"].sum()),
            "delta_vs_midpoint": float(subset["delta_vs_market"].mean()),
        }
    station_results = {}
    for station in STATIONS:
        station_subset = joined.loc[joined["station"].eq(station)]
        station_results[station] = {
            "station_dates": int(station_subset["event_local_date"].nunique()),
            "adapted_rps": all_metrics["stations"][station]["adapted_rps"],
            "midpoint_rps": all_metrics["stations"][station]["market_rps_rebuilt"],
            "delta_vs_midpoint": all_metrics["stations"][station]["delta_vs_market"],
            "triggered_rows": int(station_subset["triggered"].sum()),
            "candidate_matches": int(station_subset["_merge"].eq("both").sum()),
            "midpoint_only_fallback_rows": int(scope["fallback_by_station"].get(station, 0)),
        }
    coverage = coverage_diagnostics(matched)
    trigger_count = int(joined["triggered"].sum())
    return {
        "experiment_id": EXPERIMENT_ID,
        "status": "SCORED_DEVELOPMENT_ONLY",
        "verdict": verdict,
        "preregistration_commit": scope["protocol_commit"],
        "data_collection": {"new_weather_data": False, "new_market_data": False, "new_outcome_data": False},
        "candidate": {
            "source_task": 53, "commit": CANDIDATE_COMMIT, "sha256": CANDIDATE_SHA256,
            "bytes": CANDIDATE_BYTES, "rows": len(scope["candidate"]),
            "distribution": "frozen prequential_location_f and candidate_scale_f; S(k)=sigmoid((location-k)/scale)",
        },
        "benchmark": {
            "commit": BENCHMARK_COMMIT, "sha256": BENCHMARK_SHA256, "bytes": BENCHMARK_BYTES,
            "parent_rows": len(scope["benchmark"]), "exact_time_rows": len(joined),
            "station_dates": all_metrics["station_dates"], "exact_candidate_matches": scope["matched_count"],
            "midpoint_only_fallback_rows": scope["fallback_count"], "fallback_by_station": scope["fallback_by_station"],
            "date_range": [str(joined["event_local_date"].min()), str(joined["event_local_date"].max())],
        },
        "threshold_fit": scope["fit_diagnostics"],
        "trigger_coverage": {**coverage,
                             "all_row_trigger_rate": float(trigger_count / len(joined)),
                             "all_row_triggered_rows": trigger_count},
        "all_row_equal_station_date": {"means": all_metrics["means"], "stations": station_results},
        "matched_only_equal_station_date": {
            "rows": len(matched), "station_dates": matched_metrics["station_dates"],
            "means": matched_metrics["means"], "delta_vs_midpoint_ci95": matched_ci,
        },
        "triggered_only_conditional_diagnostic": conditional,
        "paired_date_cluster_intervals95": {"all_rows_delta_vs_midpoint": all_ci,
                                              "matched_rows_delta_vs_midpoint": matched_ci},
        "diagnostics": {"by_winner_class": by_winner_class,
                        "open_tail_delta_vs_midpoint": tail_delta,
                        "gate": {"passed": bool(gate), "delta_vs_midpoint": float(primary_delta),
                                 "ci_upper_95": all_ci["upper_95"],
                                 "stations_improved": int(station_wins),
                                 "worst_station_delta": float(max(station_deltas.values())),
                                 "open_tail_delta": tail_delta}},
        "limitations": [
            "The winner_index is an ACIS proxy and historical quote rows do not bind event-rule versions or independently verified settlement.",
            "All exact-time rows and the #53 source output are exposed historical development evidence; intervals are descriptive only.",
            "Trigger thresholds use only past forecast/market PMF disagreement, but historical source-ready timing for #53 is not certified.",
            "This panel overlaps #66, #82, #83, #84, and #85; results are correlated and are not independent confirmation.",
            "Normalized midpoint PMFs are not executable bids or asks; fees, spread, latency, queue position, fills, liquidity, capital, and risk are not evaluated.",
            "No historical score establishes market inefficiency, trading edge, fresh confirmation, or production eligibility.",
        ],
    }


def main() -> int:
    repo = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preflight-only", action="store_true",
                        help="verify frozen inputs and trigger support without loading outcomes")
    args = parser.parse_args()
    if args.preflight_only:
        print(json.dumps(input_only_preflight(repo), indent=2, sort_keys=True))
        return 0
    result = run(repo)
    out_dir = repo / RESULT_REL
    out_dir.mkdir(parents=True, exist_ok=True)
    metrics_path = out_dir / "metrics.json"
    metrics_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    means = result["all_row_equal_station_date"]["means"]
    ci = result["paired_date_cluster_intervals95"]["all_rows_delta_vs_midpoint"]
    matched_ci = result["paired_date_cluster_intervals95"]["matched_rows_delta_vs_midpoint"]
    conditional = result["triggered_only_conditional_diagnostic"]
    report = [
        f"# R7 #53 High-Disagreement Overlay ({EXPERIMENT_ID})",
        "",
        f"**Verdict:** `{result['verdict']}`. Exposed ACIS-proxy development only; no trading or settlement claim.",
        "",
        "## Frozen method",
        "",
        "Compute total-variation distance `0.5*sum(abs(p53-p_midpoint))` on exact-time rows with exact #53 keys. For each UTC day, use the 90th percentile of distances from exact matched rows strictly earlier than the day minus seven calendar days. Require 1,000 past rows, 30 station-dates, and all eight stations; otherwise trigger no rows that day. Use NumPy's linear quantile definition and trigger only on strict `distance > threshold`. Triggered rows use the frozen #53 PMF; all others and missing-candidate rows use midpoint exactly. Threshold selection uses no outcome labels.",
        "",
        "## Results",
        "",
        f"All-row policy RPS: {means['adapted_rps']:.8f}; midpoint RPS: {means['market_rps_rebuilt']:.8f}; delta: {means['delta_vs_market']:+.8f}.",
        f"All-row paired calendar-date 95% interval: [{ci['lower_95']:+.8f}, {ci['upper_95']:+.8f}].",
        f"Matched-only delta: {result['matched_only_equal_station_date']['means']['delta_vs_market']:+.8f}; paired interval: [{matched_ci['lower_95']:+.8f}, {matched_ci['upper_95']:+.8f}].",
        f"Triggered rows: {result['trigger_coverage']['triggered_rows']:,} of {result['benchmark']['exact_candidate_matches']:,} matched rows ({result['trigger_coverage']['trigger_rate']:.1%}); all-row trigger rate: {result['trigger_coverage']['all_row_trigger_rate']:.1%}.",
        f"Triggered-row raw mean delta versus midpoint: {conditional['row_mean_delta_vs_midpoint'] if conditional['row_mean_delta_vs_midpoint'] is not None else 'no triggers'}.",
        f"Station means improved: {result['diagnostics']['gate']['stations_improved']}/8; open-tail delta: {result['diagnostics']['open_tail_delta_vs_midpoint']:+.8f}.",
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
        "metrics": {"path": metrics_path.name, "bytes": len(normalized_working_bytes(metrics_path)),
                    "sha256": sha256_bytes(normalized_working_bytes(metrics_path))},
        "report": {"path": report_path.name, "bytes": len(normalized_working_bytes(report_path)),
                   "sha256": sha256_bytes(normalized_working_bytes(report_path))},
        "row_level_join_persisted": False,
        "new_data_collected": False,
    }
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"experiment_id": EXPERIMENT_ID, "verdict": result["verdict"],
                      "means": means, "gate": result["diagnostics"]["gate"],
                      "metrics": str(metrics_path), "report": str(report_path),
                      "manifest": str(manifest_path)}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
