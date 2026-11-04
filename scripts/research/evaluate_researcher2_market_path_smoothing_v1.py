"""Frozen prequential market-path smoothing experiment, board task #84."""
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

EXPERIMENT_ID = "researcher2_market_path_smoothing_v1"
REGISTRY_REL = Path("experiments/registry") / f"{EXPERIMENT_ID}.json"
RESULT_REL = Path("reports/research") / EXPERIMENT_ID
SCORER_REL = Path("scripts/research") / f"evaluate_{EXPERIMENT_ID}.py"
PREFLIGHT_REL = RESULT_REL / "coverage_preflight.json"
PREDECL_REL = RESULT_REL / "PREDECLARATION.md"
SOURCE_REL = RESULT_REL / "SOURCE_REGISTER.md"
PREFLIGHT_SCRIPT_REL = Path("scripts/research/preflight_researcher2_market_path_smoothing_v1.py"
)
BENCHMARK_COMMIT = "79768185f2a97ed9381e2f9e6b3c033eff791c9a"
BENCHMARK_REL = Path("reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz")
BENCHMARK_BYTES = 16_518_194
BENCHMARK_SHA256 = "0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77"
STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
KEYS = ("station", "event_local_date", "decision_time_utc")
N_PARENT = 31_412
N_EXACT = 10_652
N_STATION_DATES = 755
N_ELIGIBLE_PAIRS = 8_089
N_ELIGIBLE_STATION_DATES = 562
N_FALLBACK = 2_563
N_NONZERO_CHANGES = 6_738
ALPHA_GRID = np.round(np.arange(0.0, 0.30001, 0.05), 2)
BASE_ALPHA_INDEX = 0
MIN_PAIR_ROWS = 1_000
MIN_PAIR_STATION_DATES = 30
MIN_PAIR_STATIONS = 8
EMBARGO_DAYS = 7
BOOTSTRAP_REPLICATES = 20_000
BOOTSTRAP_SEED_ALL = 20261119
BOOTSTRAP_SEED_VALID = 20261120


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


def verify_locked_protocol(repo: Path) -> tuple[dict[str, Any], str, bytes]:
    registry_path = repo / REGISTRY_REL
    registry_blob = git_bytes(repo, f"HEAD:{REGISTRY_REL.as_posix()}")
    if registry_blob != registry_path.read_bytes():
        raise ValueError("working registry differs from committed predeclared bytes")
    registry = json.loads(registry_blob)
    if registry.get("experiment_id") != EXPERIMENT_ID or registry.get("status") != "PREDECLARED":
        raise ValueError("registry is not the frozen PREDECLARED version")
    scorer_blob = git_bytes(repo, f"HEAD:{SCORER_REL.as_posix()}")
    if scorer_blob != Path(__file__).read_bytes():
        raise ValueError("working scorer differs from committed predeclared bytes")
    scorer_meta = registry.get("scorer", {})
    if scorer_meta.get("bytes") != len(scorer_blob) or scorer_meta.get("sha256") != sha256_bytes(scorer_blob):
        raise ValueError("frozen scorer identity mismatch")
    for item in registry.get("locked_files", []):
        path = Path(item["path"])
        committed = git_bytes(repo, f"HEAD:{path.as_posix()}")
        local = (repo / path).read_bytes()
        if committed != local or len(committed) != item["bytes"] or sha256_bytes(committed) != item["sha256"]:
            raise ValueError(f"locked pre-score file differs: {path.as_posix()}")
    predecl_commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    return registry, predecl_commit, registry_blob


def verify_benchmark(repo: Path) -> bytes:
    blob = git_bytes(repo, f"{BENCHMARK_COMMIT}:{BENCHMARK_REL.as_posix()}")
    if len(blob) != BENCHMARK_BYTES or sha256_bytes(blob) != BENCHMARK_SHA256:
        raise ValueError("frozen benchmark byte count or SHA-256 mismatch")
    return blob


def parse_pmf(token: Any) -> np.ndarray:
    try:
        values = np.asarray([float(part) for part in str(token).split("|")], dtype=float)
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid market probability vector") from exc
    if (
        len(values) != 6 or not np.isfinite(values).all()
        or np.min(values) < -1e-12 or np.max(values) > 1.0 + 1e-12
        or not math.isclose(float(values.sum()), 1.0, rel_tol=0.0, abs_tol=2e-9)
    ):
        raise ValueError("invalid six-bin midpoint PMF")
    return values


def exact_quote_mask(frame: pd.DataFrame) -> pd.Series:
    is_exact = frame["match_type"].astype(str).eq("exact_minute")
    keep = pd.Series(False, index=frame.index)
    exact = frame.loc[is_exact]
    for index, row in exact[
        ["decision_epoch", "market_completion_epoch", "selected_quote_epochs"]
    ].iterrows():
        try:
            epoch = int(row["decision_epoch"])
            quote_epochs = [int(x) for x in str(row["selected_quote_epochs"]).split("|")]
            keep.loc[index] = (
                len(quote_epochs) == 6
                and all(value == epoch for value in quote_epochs)
                and int(row["market_completion_epoch"]) == epoch
            )
        except (TypeError, ValueError):
            keep.loc[index] = False
    return keep


def score_rows(probabilities: np.ndarray, winner: np.ndarray) -> np.ndarray:
    if probabilities.shape != (len(winner), 6):
        raise ValueError("probability/winner shape mismatch")
    if (
        not np.isfinite(probabilities).all()
        or np.min(probabilities) < -1e-12
        or np.max(probabilities) > 1.0 + 1e-12
        or np.max(np.abs(probabilities.sum(axis=1) - 1.0)) > 2e-9
    ):
        raise ValueError("invalid candidate PMF")
    cumulative = np.cumsum(probabilities, axis=1)[:, :5]
    observed = (winner[:, None] <= np.arange(5)[None, :]).astype(float)
    return np.square(cumulative - observed).mean(axis=1)


def equal_station_date_means(frame: pd.DataFrame, columns: list[str]) -> dict[str, Any]:
    daily = frame.groupby(["station", "event_local_date"], sort=True)[columns].mean().reset_index()
    station = daily.groupby("station", sort=True)[columns].mean()
    if tuple(station.index) != tuple(sorted(STATIONS)):
        raise ValueError("all eight stations must be present for equal-station scoring")
    means = station.mean(axis=0)
    return {
        "station_dates": int(len(daily)),
        "means": {key: float(means[key]) for key in columns},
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
        sampled = rng.integers(0, len(dates), size=len(dates))
        counts = np.bincount(sampled, minlength=len(dates))
        station_means = []
        for date_indices, values in station_data.values():
            weights = counts[date_indices]
            total = int(weights.sum())
            if total == 0:
                raise ValueError("bootstrap draw omitted a station")
            station_means.append(float(np.dot(values, weights) / total))
        draws[replicate] = float(np.mean(station_means))
    return {
        "lower_95": float(np.quantile(draws, 0.025)),
        "upper_95": float(np.quantile(draws, 0.975)),
        "replicates": BOOTSTRAP_REPLICATES,
        "seed": seed,
        "unit": "calendar event date, resampled jointly across stations",
    }


def prepare_exact_frame(blob: bytes) -> pd.DataFrame:
    columns = [
        *KEYS, "local_time_band", "match_type", "decision_epoch",
        "market_completion_epoch", "selected_quote_epochs",
        "contract_strike_types", "contract_floor_strikes",
        "contract_cap_strikes", "winner_index", "market_probabilities", "market_rps",
    ]
    frame = pd.read_csv(
        io.BytesIO(blob), compression="gzip", usecols=columns,
        dtype={
            "station": str, "event_local_date": str, "decision_time_utc": str,
            "decision_epoch": str, "market_completion_epoch": str,
            "selected_quote_epochs": str,
        },
        engine="pyarrow",
    )
    if len(frame) != N_PARENT or frame.duplicated(list(KEYS)).any():
        raise ValueError("benchmark parent row/key census differs")
    exact = frame.loc[exact_quote_mask(frame)].copy()
    if (
        len(exact) != N_EXACT
        or exact[["station", "event_local_date"]].drop_duplicates().shape[0] != N_STATION_DATES
        or tuple(sorted(exact["station"].unique())) != tuple(sorted(STATIONS))
        or exact["event_local_date"].min() != "2026-01-31"
        or exact["event_local_date"].max() != "2026-06-29"
    ):
        raise ValueError("exact-time row/date/station census differs")
    exact["decision_dt"] = pd.to_datetime(exact["decision_time_utc"], utc=True, errors="raise")
    exact["decision_epoch_int"] = pd.to_numeric(exact["decision_epoch"], errors="raise").astype("int64")
    exact = exact.sort_values(
        ["station", "event_local_date", "decision_dt"], kind="mergesort"
    ).reset_index(drop=True)
    return exact


def build_previous(exact: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray, dict[str, Any]]:
    groups = exact.groupby(["station", "event_local_date"], sort=False)
    previous_dt = groups["decision_dt"].shift(1)
    previous_epoch = groups["decision_epoch_int"].shift(1)
    previous_types = groups["contract_strike_types"].shift(1)
    previous_floors = groups["contract_floor_strikes"].shift(1)
    previous_caps = groups["contract_cap_strikes"].shift(1)
    previous_pmf_token = groups["market_probabilities"].shift(1)
    gap_minutes = (exact["decision_dt"] - previous_dt).dt.total_seconds() / 60.0
    eligible = (
        previous_dt.notna()
        & gap_minutes.gt(0)
        & gap_minutes.le(30)
        & previous_epoch.lt(exact["decision_epoch_int"])
        & previous_types.eq(exact["contract_strike_types"])
        & previous_floors.eq(exact["contract_floor_strikes"])
        & previous_caps.eq(exact["contract_cap_strikes"])
    ).to_numpy(dtype=bool)
    previous = np.zeros((len(exact), 6), dtype=float)
    positions = np.flatnonzero(eligible)
    for index in positions:
        previous[index] = parse_pmf(previous_pmf_token.iloc[index])
    current = np.vstack([parse_pmf(token) for token in exact["market_probabilities"]])
    l1_change = np.abs(current[eligible] - previous[eligible]).sum(axis=1)
    pairs = exact.loc[eligible, ["station", "event_local_date"]].drop_duplicates()
    preflight = {
        "eligible_rows": int(eligible.sum()),
        "eligible_station_dates": int(len(pairs)),
        "fallback_rows": int((~eligible).sum()),
        "nonzero_change_rows": int(np.sum(l1_change > 1e-12)),
    }
    if preflight != {
        "eligible_rows": N_ELIGIBLE_PAIRS,
        "eligible_station_dates": N_ELIGIBLE_STATION_DATES,
        "fallback_rows": N_FALLBACK,
        "nonzero_change_rows": N_NONZERO_CHANGES,
    }:
        raise ValueError(f"prior quote eligibility differs from frozen preflight: {preflight}")
    return current, previous, eligible, preflight


def score_alpha_grid(current: np.ndarray, previous: np.ndarray, eligible: np.ndarray,
                     winner: np.ndarray) -> np.ndarray:
    scores = np.empty((len(current), len(ALPHA_GRID)), dtype=float)
    for column, alpha in enumerate(ALPHA_GRID):
        candidate = current.copy()
        candidate[eligible] = (
            (1.0 - alpha) * current[eligible] + alpha * previous[eligible]
        )
        scores[:, column] = score_rows(candidate, winner)
    return scores


def fit_daily_alpha(exact: pd.DataFrame, eligible: np.ndarray,
                    scores: np.ndarray) -> tuple[dict[pd.Timestamp, int], dict[str, Any]]:
    timestamps = exact["decision_dt"]
    utc_days = timestamps.dt.floor("D")
    columns = [f"a{value:.2f}" for value in ALPHA_GRID]
    fit_by_day: dict[pd.Timestamp, int] = {}
    row_counts = {f"{value:.2f}": 0 for value in ALPHA_GRID}
    eligible_row_counts = {f"{value:.2f}": 0 for value in ALPHA_GRID}
    eligible_days = 0
    default_days = 0
    for day in sorted(utc_days.unique()):
        test_day = pd.Timestamp(day)
        cutoff = test_day - pd.Timedelta(days=EMBARGO_DAYS)
        train_mask = (timestamps < cutoff).to_numpy()
        pair_train = eligible & train_mask
        pair_rows = int(pair_train.sum())
        support = exact.loc[pair_train, ["station", "event_local_date"]]
        pair_station_dates = int(support.drop_duplicates().shape[0])
        pair_stations = int(support["station"].nunique())
        selected = BASE_ALPHA_INDEX
        if (
            pair_rows >= MIN_PAIR_ROWS
            and pair_station_dates >= MIN_PAIR_STATION_DATES
            and pair_stations >= MIN_PAIR_STATIONS
        ):
            train_keys = exact.loc[train_mask, ["station", "event_local_date"]]
            objective_frame = pd.DataFrame(scores[train_mask], columns=columns)
            objective_frame["station"] = train_keys["station"].to_numpy()
            objective_frame["event_local_date"] = train_keys["event_local_date"].to_numpy()
            station_dates = objective_frame.groupby(
                ["station", "event_local_date"], sort=True
            )[columns].mean()
            station_means = station_dates.groupby("station", sort=True)[columns].mean()
            objective = station_means.mean(axis=0).to_numpy(dtype=float)
            best = float(np.min(objective))
            baseline = float(objective[BASE_ALPHA_INDEX])
            if best < baseline - 1e-12:
                tied = np.flatnonzero(np.isclose(objective, best, rtol=0.0, atol=1e-12))
                selected = int(min(tied.tolist(), key=lambda i: float(ALPHA_GRID[i])))
            eligible_days += 1
        else:
            default_days += 1
        fit_by_day[test_day] = selected
        key = f"{ALPHA_GRID[selected]:.2f}"
        row_counts[key] += int((utc_days == day).sum())
        eligible_row_counts[key] += int(((utc_days == day).to_numpy() & eligible).sum())
    return fit_by_day, {
        "utc_days": int(len(fit_by_day)),
        "eligible_fit_days": eligible_days,
        "default_alpha_days": default_days,
        "assigned_alpha_by_all_rows": row_counts,
        "assigned_alpha_by_eligible_rows": eligible_row_counts,
        "grid_min": float(ALPHA_GRID[0]),
        "grid_max": float(ALPHA_GRID[-1]),
        "grid_step": 0.05,
        "baseline_alpha": 0.0,
        "minimum_eligible_pair_rows": MIN_PAIR_ROWS,
        "minimum_eligible_station_dates": MIN_PAIR_STATION_DATES,
        "minimum_eligible_stations": MIN_PAIR_STATIONS,
        "embargo_days": EMBARGO_DAYS,
    }


def main() -> int:
    repo = Path(__file__).resolve().parents[2]
    registry, predecl_commit, registry_blob = verify_locked_protocol(repo)
    benchmark_blob = verify_benchmark(repo)
    exact = prepare_exact_frame(benchmark_blob)
    current, previous, eligible, preflight = build_previous(exact)
    winner = pd.to_numeric(exact["winner_index"], errors="raise").to_numpy(dtype=int)
    if not np.isin(winner, np.arange(6)).all():
        raise ValueError("winner index outside six ordered outcomes")
    market_score = score_rows(current, winner)
    for index, row in enumerate(exact["market_rps"].to_numpy(dtype=float)):
        if not math.isclose(market_score[index], row, rel_tol=0.0, abs_tol=2e-12):
            raise ValueError("frozen current-midpoint RPS failed row-level reproduction")

    scores = score_alpha_grid(current, previous, eligible, winner)
    fit_by_day, fit_meta = fit_daily_alpha(exact, eligible, scores)
    utc_days = exact["decision_dt"].dt.floor("D")
    selected = np.asarray([fit_by_day[pd.Timestamp(day)] for day in utc_days], dtype=int)
    alpha = ALPHA_GRID[selected]
    adapted_score = scores[np.arange(len(exact)), selected]

    evaluated = exact[
        ["station", "event_local_date", "local_time_band", "winner_index"]
    ].copy()
    evaluated["adapted_rps"] = adapted_score
    evaluated["market_rps"] = market_score
    evaluated["delta_vs_market"] = adapted_score - market_score
    evaluated["alpha"] = alpha
    evaluated["eligible_prior"] = eligible
    all_metrics = equal_station_date_means(
        evaluated, ["adapted_rps", "market_rps", "delta_vs_market"]
    )
    all_ci = date_cluster_interval(evaluated, "delta_vs_market", BOOTSTRAP_SEED_ALL)
    valid = evaluated.loc[evaluated["eligible_prior"]].copy()
    valid_metrics = equal_station_date_means(
        valid, ["adapted_rps", "market_rps", "delta_vs_market"]
    )
    valid_ci = date_cluster_interval(valid, "delta_vs_market", BOOTSTRAP_SEED_VALID)

    station_results = {}
    for station in STATIONS:
        subset = evaluated.loc[evaluated["station"].eq(station)]
        station_results[station] = {
            "rows": int(len(subset)),
            "station_dates": int(subset["event_local_date"].nunique()),
            "eligible_prior_rows": int(subset["eligible_prior"].sum()),
            "adapted_rps": all_metrics["stations"][station]["adapted_rps"],
            "midpoint_rps": all_metrics["stations"][station]["market_rps"],
            "delta_vs_midpoint": all_metrics["stations"][station]["delta_vs_market"],
        }
    station_deltas = {
        station: station_results[station]["delta_vs_midpoint"] for station in STATIONS
    }
    station_wins = sum(value < 0.0 for value in station_deltas.values())
    open_tail = evaluated["winner_index"].astype(int).isin([0, 5])
    tail_delta = float(evaluated.loc[open_tail, "delta_vs_market"].mean())
    positive_alpha_fraction = float(np.mean(alpha[eligible] > 0.0))
    mean_alpha = float(np.mean(alpha[eligible]))
    alpha_counts = {
        f"{value:.2f}": int(np.sum(eligible & (alpha == value))) for value in ALPHA_GRID
    }
    all_row_alpha_counts = {
        f"{value:.2f}": int(np.sum(alpha == value)) for value in ALPHA_GRID
    }
    by_time_band = {}
    for band, subset in evaluated.groupby("local_time_band", sort=True):
        by_time_band[str(band)] = {
            "rows": int(len(subset)),
            "eligible_prior_rows": int(subset["eligible_prior"].sum()),
            "delta_vs_midpoint": float(subset["delta_vs_market"].mean()),
        }
    by_winner_class = {}
    winner_class = np.where(evaluated["winner_index"].astype(int).isin([0, 5]), "open_tail", "interior")
    evaluated["winner_class"] = winner_class
    for name, subset in evaluated.groupby("winner_class", sort=True):
        by_winner_class[str(name)] = {
            "rows": int(len(subset)),
            "delta_vs_midpoint": float(subset["delta_vs_market"].mean()),
        }
    delta = all_metrics["means"]["delta_vs_market"]
    primary_gate = (
        delta <= -0.001
        and all_ci["upper_95"] < 0.0
        and station_wins >= 6
        and max(station_deltas.values()) <= 0.005
        and tail_delta <= 0.005
    )
    if primary_gate:
        verdict = "DEVELOPMENT_MARKET_SCORE_IMPROVEMENT"
    elif delta > 0.0:
        verdict = "REJECT_ON_EXPOSED_DEVELOPMENT_DATA"
    elif delta >= -1e-12 and positive_alpha_fraction == 0.0:
        verdict = "NO_INCREMENTAL_MARKET_PATH_VALUE_ON_EXPOSED_DEVELOPMENT_DATA"
    else:
        verdict = "INCONCLUSIVE_ON_EXPOSED_DEVELOPMENT_DATA"

    result = {
        "experiment_id": EXPERIMENT_ID,
        "status": "SCORED_DEVELOPMENT_ONLY",
        "verdict": verdict,
        "board_task": 84,
        "predeclaration_commit": predecl_commit,
        "data_collection": {"new_weather_data": False, "new_market_data": False, "new_outcome_data": False},
        "benchmark": {
            "commit": BENCHMARK_COMMIT,
            "sha256": BENCHMARK_SHA256,
            "bytes": BENCHMARK_BYTES,
            "parent_rows": N_PARENT,
            "exact_time_rows": len(exact),
            "station_dates": int(exact[["station", "event_local_date"]].drop_duplicates().shape[0]),
            "calendar_dates": int(exact["event_local_date"].nunique()),
            "date_range": [str(exact["event_local_date"].min()), str(exact["event_local_date"].max())],
        },
        "prior_quote_feature": {
            **preflight,
            "eligible_rule": "same station/event date; previous exact-time row; strictly earlier decision time and decision_epoch; 15-30 minutes old; identical six-bracket type/floor/cap fields",
            "assigned_alpha_mean_on_eligible_rows": mean_alpha,
            "positive_alpha_fraction_on_eligible_rows": positive_alpha_fraction,
            "alpha_rows_on_eligible_pairs": alpha_counts,
            "alpha_rows_on_all_exact_rows": all_row_alpha_counts,
        },
        "fit": fit_meta,
        "all_key_equal_station_date": {
            "means": all_metrics["means"],
            "stations": station_results,
        },
        "eligible_pair_equal_station_date": {
            "means": valid_metrics["means"],
            "stations": valid_metrics["stations"],
            "paired_date_cluster_interval95": valid_ci,
        },
        "paired_date_cluster_interval95": all_ci,
        "diagnostics": {
            "by_local_time_band": by_time_band,
            "by_winner_class": by_winner_class,
            "open_tail_delta_vs_midpoint": tail_delta,
        },
        "gates": {
            "market_path_rps_pass": bool(primary_gate),
            "primary_delta_vs_midpoint": float(delta),
            "primary_ci_upper": all_ci["upper_95"],
            "station_means_improved": int(station_wins),
            "open_tail_delta": tail_delta,
            "minimum_practical_delta": -0.001,
        },
        "limitations": [
            "The winner_index is an exposed ACIS proxy rather than independently verified event-specific settlement.",
            "Exact stored quote epochs establish timestamp alignment in this artifact, not exchange-feed availability latency or executable fills.",
            "Normalized midpoint probabilities are informational; spreads, fees, slippage, latency, liquidity, queue position, capital, and risk are not evaluated.",
            "All dates and outcomes in this experiment have been exposed in prior development work; confidence intervals are descriptive, not fresh confirmation.",
            "This experiment uses no weather forecast and cannot establish a weather-model improvement.",
        ],
    }

    out_dir = repo / RESULT_REL
    out_dir.mkdir(parents=True, exist_ok=True)
    metrics_path = out_dir / "metrics.json"
    metrics_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    all_means = all_metrics["means"]
    valid_means = valid_metrics["means"]
    report_lines = [
        f"# Exact-time Market Path Smoothing ({EXPERIMENT_ID})",
        "",
        f"**Verdict:** {verdict}. Exposed ACIS-proxy informational development only.",
        "",
        "## Frozen method",
        "",
        "The candidate pools the current exact-time market midpoint with the immediately preceding exact-time midpoint from the same station/event date, only when the quote is 15-30 minutes old and all six bracket definitions match. One alpha is fit per UTC day on rows strictly earlier than the seven-day embargo cutoff, using the fixed 0.00-0.30 grid and equal station-date then station scoring. Rows without an eligible prior PMF use current midpoint exactly.",
        "",
        "## Primary all-row result",
        "",
        f"Exact-time population: {len(exact):,} rows, {result['benchmark']['station_dates']:,} station-dates, {result['benchmark']['calendar_dates']:,} dates, all eight stations.",
        f"Adapted RPS: {all_means['adapted_rps']:.8f}; current midpoint RPS: {all_means['market_rps']:.8f}; delta: {all_means['delta_vs_market']:+.8f}.",
        f"Paired date-cluster 95% interval: [{all_ci['lower_95']:+.8f}, {all_ci['upper_95']:+.8f}] ({all_ci['replicates']:,} replicates; seed {all_ci['seed']}).",
        f"Eligible prior-PMF rows: {preflight['eligible_rows']:,} across {preflight['eligible_station_dates']:,} station-dates; {preflight['fallback_rows']:,} rows fall back to current midpoint.",
        f"Mean alpha on eligible rows: {mean_alpha:.4f}; positive alpha on {positive_alpha_fraction:.1%} of eligible rows.",
        "",
        "## Eligible-pair-only diagnostic",
        "",
        f"Adapted RPS: {valid_means['adapted_rps']:.8f}; current midpoint RPS: {valid_means['market_rps']:.8f}; delta: {valid_means['delta_vs_market']:+.8f} on {len(valid):,} rows and {valid_metrics['station_dates']:,} station-dates.",
        f"Paired date-cluster 95% interval: [{valid_ci['lower_95']:+.8f}, {valid_ci['upper_95']:+.8f}].",
        "",
        "## Station results",
        "",
        "| Station | Rows | Eligible prior rows | Adapted minus midpoint RPS |",
        "|---|---:|---:|---:|",
    ]
    for station in STATIONS:
        stat = station_results[station]
        report_lines.append(
            f"| {station} | {stat['rows']:,} | {stat['eligible_prior_rows']:,} | {stat['delta_vs_midpoint']:+.8f} |"
        )
    report_lines += [
        "",
        "## Limits",
        "",
        *[f"- {item}" for item in result["limitations"]],
        "",
        f"Aggregate metrics: {metrics_path.relative_to(repo).as_posix()}.",
    ]
    report_path = out_dir / "REPORT.md"
    report_path.write_text("\n".join(report_lines) + "\n", encoding="utf-8")

    manifest = {
        "schema_version": 1,
        "experiment_id": EXPERIMENT_ID,
        "board_task": 84,
        "status": "SCORED_DEVELOPMENT_ONLY",
        "predeclaration_commit": predecl_commit,
        "predeclared_registry_sha256": sha256_bytes(registry_blob),
        "scorer_sha256": sha256_file(Path(__file__)),
        "metrics": {
            "path": metrics_path.name,
            "bytes": metrics_path.stat().st_size,
            "sha256": sha256_file(metrics_path),
        },
        "report": {
            "path": report_path.name,
            "bytes": report_path.stat().st_size,
            "sha256": sha256_file(report_path),
        },
        "coverage_preflight": {
            "path": PREFLIGHT_REL.name,
            "bytes": (repo / PREFLIGHT_REL).stat().st_size,
            "sha256": sha256_file(repo / PREFLIGHT_REL),
        },
        "row_level_join_persisted": False,
        "new_data_collected": False,
    }
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    registry["status"] = "SCORED_DEVELOPMENT_ONLY"
    registry["predeclaration_commit"] = predecl_commit
    registry["result"] = {
        "verdict": verdict,
        "adapted_rps": all_means["adapted_rps"],
        "midpoint_rps": all_means["market_rps"],
        "delta_vs_midpoint": delta,
        "delta_ci95": [all_ci["lower_95"], all_ci["upper_95"]],
        "eligible_pair_delta_vs_midpoint": valid_means["delta_vs_market"],
        "eligible_pair_ci95": [valid_ci["lower_95"], valid_ci["upper_95"]],
        "market_path_rps_pass": bool(primary_gate),
        "report": (RESULT_REL / "REPORT.md").as_posix(),
        "metrics": (RESULT_REL / "metrics.json").as_posix(),
    }
    (repo / REGISTRY_REL).write_text(json.dumps(registry, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "experiment_id": EXPERIMENT_ID,
        "verdict": verdict,
        "primary": all_means,
        "primary_ci95": all_ci,
        "eligible_pair_means": valid_means,
        "eligible_pair_ci95": valid_ci,
        "gates": result["gates"],
        "artifacts": {
            "report": str(report_path),
            "metrics": str(metrics_path),
            "manifest": str(manifest_path),
        },
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
