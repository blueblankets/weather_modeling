"""Prequential trailing station-bias update for frozen C1+B predictions."""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import importlib.util
import json
import math
import subprocess
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
EXPERIMENT_ID = "researcher3_online_center_bias_v2"
DECLARATION_PATH = ROOT / "experiments/registry" / f"{EXPERIMENT_ID}.json"
REPORT_DIR = ROOT / "reports/research" / EXPERIMENT_ID
OUTPUT_DIR = REPORT_DIR / "scored"
INPUT_PATH = ROOT / "reports/research/full_history_feature_mechanisms_v1/scored/B/predictions.csv.gz"
INPUT_SHA256 = "1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c"
INPUT_MANIFEST_PATH = ROOT / "reports/research/full_history_feature_mechanisms_v1/scored/B/manifest.json"
INPUT_MANIFEST_SHA256 = "b651294a6e1419d5ab540318df4844b778a8b08d30d9e3d0c32178ddcf9fd292"
INPUT_FOLDS_PATH = ROOT / "reports/research/researcher3_online_center_bias_v2/inputs/parent_B_folds.json"
INPUT_FOLDS_SHA256 = "e3ba376ecdf1ea6fc2fda33615511d61c257c917e942af6ef15deaeabed968ee"
V5_PATH = ROOT / "scripts/research/train_intraday_probability_model_v5_operator_residual.py"
V5_SHA256 = "d1cf8bfef163417e818f5c4f6641cdb8dea26e499f1abba4253c7e89a623a184"
EXPERIMENTS_PATH = ROOT / "scripts/coordination/experiments.py"

GRID = np.arange(40.0, 111.0, 1.0)
WINDOW_DAYS = 30
LABEL_LAG_DAYS = 7
MIN_HISTORY_DATES = 15
BOOTSTRAP_REPLICATES = 10_000
BOOTSTRAP_SEED = 20261105
BLOCK_DAYS = 30
EXPECTED_TIMES = tuple(
    f"{minute // 60:02d}:{minute % 60:02d}"
    for minute in range(5 * 60, 19 * 60 + 1, 15)
)


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


V5 = load_module("frozen_intraday_v5", V5_PATH)
EXPERIMENTS = load_module("experiment_registry_tool", EXPERIMENTS_PATH)


class ExperimentError(RuntimeError):
    pass


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def git(*args: str) -> str:
    proc = subprocess.run(
        ["git", *args], cwd=ROOT, text=True, capture_output=True, check=True
    )
    return proc.stdout.strip()


def verify_file(path: Path, expected_sha256: str, label: str) -> None:
    if not path.is_file():
        raise ExperimentError(f"missing {label}: {path}")
    actual = sha256(path)
    if actual != expected_sha256:
        raise ExperimentError(f"{label} SHA-256 mismatch: {actual}")


def load_rows() -> list[dict[str, Any]]:
    verify_file(INPUT_PATH, INPUT_SHA256, "parent predictions")
    verify_file(INPUT_MANIFEST_PATH, INPUT_MANIFEST_SHA256, "parent manifest")
    verify_file(INPUT_FOLDS_PATH, INPUT_FOLDS_SHA256, "parent folds")
    rows: list[dict[str, Any]] = []
    with gzip.open(INPUT_PATH, "rt", encoding="utf-8", newline="") as handle:
        for raw in csv.DictReader(handle):
            rows.append(
                {
                    "station": raw["station"],
                    "fold_id": int(raw["fold_id"]),
                    "event_local_date": date.fromisoformat(raw["event_local_date"]),
                    "decision_time_utc": raw["decision_time_utc"],
                    "local_time": raw["local_time"],
                    "label_f": float(raw["label_max_temp_f"]),
                    "parent_location_f": float(raw["parent_location_f"]),
                    "parent_scale_f": float(raw["parent_scale_f"]),
                    "parent_crps_f": float(raw["parent_crps_degf"]),
                }
            )
    if len(rows) != 42_657:
        raise ExperimentError(f"expected 42657 parent rows, found {len(rows)}")
    keys = [(row["station"], row["decision_time_utc"]) for row in rows]
    if len(set(keys)) != len(keys):
        raise ExperimentError("duplicate parent decision key")
    if len({row["station"] for row in rows}) != 8:
        raise ExperimentError("station count differs from frozen parent")
    if len({(row["station"], row["fold_id"]) for row in rows}) != 28:
        raise ExperimentError("fold count differs from frozen parent")
    return rows


def complete_daily_errors(rows: list[dict[str, Any]]) -> tuple[dict[tuple[str, date], float], dict[str, Any]]:
    grouped: dict[tuple[str, date], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[(row["station"], row["event_local_date"])].append(row)

    errors: dict[tuple[str, date], float] = {}
    support: dict[str, Any] = {}
    for station in sorted({row["station"] for row in rows}):
        total = 0
        complete = 0
        incomplete = 0
        for (this_station, event_date), day_rows in grouped.items():
            if this_station != station:
                continue
            total += 1
            times = [row["local_time"] for row in day_rows]
            labels = {row["label_f"] for row in day_rows}
            if (
                len(day_rows) == len(EXPECTED_TIMES)
                and set(times) == set(EXPECTED_TIMES)
                and len(times) == len(set(times))
                and len(labels) == 1
            ):
                complete += 1
                label = next(iter(labels))
                errors[(station, event_date)] = float(
                    np.mean([label - row["parent_location_f"] for row in day_rows])
                )
            else:
                incomplete += 1
        support[station] = {
            "station_dates": total,
            "complete_station_dates": complete,
            "incomplete_station_dates": incomplete,
        }
    return errors, support


def eligible_history_dates(
    target_date: date, station_dates: set[date]
) -> list[date]:
    """Return complete dates in [D-37, D-7), exactly 30 dates wide."""
    start = target_date - timedelta(days=WINDOW_DAYS + LABEL_LAG_DAYS)
    stop = target_date - timedelta(days=LABEL_LAG_DAYS)
    return sorted(day for day in station_dates if start <= day < stop)


def prequential_corrections(
    rows: list[dict[str, Any]], errors: dict[tuple[str, date], float]
) -> tuple[dict[tuple[str, date], tuple[float, int, bool]], dict[str, Any]]:
    dates_by_station: dict[str, set[date]] = defaultdict(set)
    for station, event_date in errors:
        dates_by_station[station].add(event_date)

    correction_by_day: dict[tuple[str, date], tuple[float, int, bool]] = {}
    target_days = sorted({(row["station"], row["event_local_date"]) for row in rows})
    active_days: dict[str, int] = defaultdict(int)
    fallback_days: dict[str, int] = defaultdict(int)
    history_counts: list[int] = []
    for station, target_date in target_days:
        eligible = eligible_history_dates(target_date, dates_by_station[station])
        count = len(eligible)
        history_counts.append(count)
        fallback = count < MIN_HISTORY_DATES
        correction = (
            0.0
            if fallback
            else float(np.mean([errors[(station, prior_date)] for prior_date in eligible]))
        )
        if any(prior_date >= target_date - timedelta(days=LABEL_LAG_DAYS) for prior_date in eligible):
            raise ExperimentError("history date violates the seven-day label exclusion")
        if any(prior_date < target_date - timedelta(days=WINDOW_DAYS + LABEL_LAG_DAYS) for prior_date in eligible):
            raise ExperimentError("history date is older than the fixed 30-day window")
        correction_by_day[(station, target_date)] = (correction, count, fallback)
        if fallback:
            fallback_days[station] += 1
        else:
            active_days[station] += 1

    stats = {
        "target_station_dates": len(target_days),
        "correction_active_station_dates": dict(sorted(active_days.items())),
        "fallback_station_dates": dict(sorted(fallback_days.items())),
        "history_count_min": min(history_counts) if history_counts else 0,
        "history_count_median": float(np.median(history_counts)) if history_counts else 0.0,
        "history_count_max": max(history_counts) if history_counts else 0,
        "minimum_history_dates": MIN_HISTORY_DATES,
        "window_calendar_days": WINDOW_DAYS,
        "excluded_recent_calendar_days": LABEL_LAG_DAYS,
        "history_date_interval": "[target_date - 37d, target_date - 7d)",
    }
    return correction_by_day, stats


def reconstruct_parent_crps(rows: list[dict[str, Any]]) -> tuple[dict[tuple[str, str], float], float]:
    by_fold: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by_fold[(row["station"], row["fold_id"])].append(row)

    reconstructed: dict[tuple[str, str], float] = {}
    max_error = 0.0
    for fold_key, fold_rows in by_fold.items():
        scales = {row["parent_scale_f"] for row in fold_rows}
        if len(scales) != 1:
            raise ExperimentError(f"parent scale varies within frozen fold {fold_key}")
        location = np.asarray([row["parent_location_f"] for row in fold_rows], dtype=float)
        labels = np.asarray([row["label_f"] for row in fold_rows], dtype=float)
        probabilities = V5.logistic(location, GRID, float(next(iter(scales))))
        target = V5.target_survival(labels, GRID)
        crps = V5.crps_rows(target, probabilities)
        for row, score in zip(fold_rows, crps, strict=True):
            key = (row["station"], row["decision_time_utc"])
            reconstructed[key] = float(score)
            max_error = max(max_error, abs(float(score) - row["parent_crps_f"]))
    if max_error > 1e-8:
        raise ExperimentError(f"parent CRPS reconstruction mismatch: {max_error}")
    return reconstructed, max_error


def build_preflight() -> dict[str, Any]:
    rows = load_rows()
    daily_errors, daily_support = complete_daily_errors(rows)
    corrections, correction_stats = prequential_corrections(rows, daily_errors)
    _, max_parent_error = reconstruct_parent_crps(rows)
    return {
        "status": "PRE_SCORE_PREFLIGHT_PASS",
        "experiment_id": EXPERIMENT_ID,
        "input_sha256": INPUT_SHA256,
        "decision_count": len(rows),
        "station_count": len({row["station"] for row in rows}),
        "fold_count": len({(row["station"], row["fold_id"]) for row in rows}),
        "station_date_count": len({(row["station"], row["event_local_date"]) for row in rows}),
        "daily_support": daily_support,
        "candidate_support": correction_stats,
        "parent_crps_reconstruction_max_abs_error": max_parent_error,
        "candidate_crps_computed": False,
        "candidate_fit_performed": False,
    }


def station_date_means(rows: list[dict[str, Any]], field: str) -> dict[str, dict[date, float]]:
    grouped: dict[str, dict[date, list[float]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        grouped[row["station"]][row["event_local_date"]].append(float(row[field]))
    return {
        station: {day: float(np.mean(values)) for day, values in day_values.items()}
        for station, day_values in grouped.items()
    }


def equal_station_date(rows: list[dict[str, Any]], field: str) -> float:
    daily = station_date_means(rows, field)
    return float(np.mean([np.mean(list(day_values.values())) for day_values in daily.values()]))


def station_stratified_bootstrap(
    rows: list[dict[str, Any]], field: str, seed: int, replicates: int
) -> list[float]:
    daily = station_date_means(rows, field)
    station_arrays = [np.asarray(list(daily[s].values()), dtype=float) for s in sorted(daily)]
    rng = np.random.default_rng(seed)
    draws = np.empty(replicates, dtype=float)
    for index in range(replicates):
        draws[index] = np.mean(
            [np.mean(values[rng.integers(0, len(values), len(values))]) for values in station_arrays]
        )
    return [float(value) for value in np.quantile(draws, [0.025, 0.975])]


def calendar_moving_block_bootstrap(
    rows: list[dict[str, Any]], field: str, seed: int, replicates: int, block_days: int
) -> list[float]:
    daily = station_date_means(rows, field)
    start = min(day for values in daily.values() for day in values)
    end = max(day for values in daily.values() for day in values)
    calendar = [start + timedelta(days=offset) for offset in range((end - start).days + 1)]
    if len(calendar) < block_days:
        raise ExperimentError("calendar span is shorter than the declared moving block")
    n_blocks = math.ceil(len(calendar) / block_days)
    rng = np.random.default_rng(seed)
    draws: list[float] = []
    max_start = len(calendar) - block_days
    for _ in range(replicates):
        selected: list[date] = []
        for start_index in rng.integers(0, max_start + 1, size=n_blocks):
            selected.extend(calendar[int(start_index) : int(start_index) + block_days])
        selected = selected[: len(calendar)]
        station_means = []
        for station in sorted(daily):
            values = [daily[station][day] for day in selected if day in daily[station]]
            if values:
                station_means.append(float(np.mean(values)))
        if len(station_means) != len(daily):
            continue
        draws.append(float(np.mean(station_means)))
    if len(draws) < int(0.95 * replicates):
        raise ExperimentError("too many moving-block replicates lack station support")
    return [float(value) for value in np.quantile(draws, [0.025, 0.975])]


def metric_by_group(rows: list[dict[str, Any]], field: str, group_field: str) -> dict[str, float]:
    groups: dict[str, dict[str, dict[date, list[float]]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(list))
    )
    for row in rows:
        groups[str(row[group_field])][row["station"]][row["event_local_date"]].append(
            float(row[field])
        )
    result = {}
    for group, stations in sorted(groups.items()):
        station_means = [
            np.mean([np.mean(day_values) for day_values in dates.values()])
            for dates in stations.values()
        ]
        result[group] = float(np.mean(station_means))
    return result


def summarize(rows: list[dict[str, Any]], daily_support: dict[str, Any], correction_stats: dict[str, Any], max_parent_error: float) -> dict[str, Any]:
    delta = equal_station_date(rows, "candidate_minus_parent_crps_f")
    moving_ci = calendar_moving_block_bootstrap(
        rows,
        "candidate_minus_parent_crps_f",
        BOOTSTRAP_SEED,
        BOOTSTRAP_REPLICATES,
        BLOCK_DAYS,
    )
    iid_ci = station_stratified_bootstrap(
        rows,
        "candidate_minus_parent_crps_f",
        BOOTSTRAP_SEED + 1,
        BOOTSTRAP_REPLICATES,
    )
    station_metrics: dict[str, Any] = {}
    daily_delta = station_date_means(rows, "candidate_minus_parent_crps_f")
    for station in sorted(daily_delta):
        subset = [row for row in rows if row["station"] == station]
        station_metrics[station] = {
            "decisions": len(subset),
            "station_dates": len(daily_delta[station]),
            "parent_crps_f": equal_station_date(subset, "parent_crps_f"),
            "candidate_crps_f": equal_station_date(subset, "candidate_crps_f"),
            "candidate_minus_parent_crps_f": float(np.mean(list(daily_delta[station].values()))),
            "parent_central90_coverage": float(np.mean([row["parent_central90_hit"] for row in subset])),
            "candidate_central90_coverage": float(np.mean([row["candidate_central90_hit"] for row in subset])),
            "correction_active_station_dates": correction_stats["correction_active_station_dates"].get(station, 0),
            "fallback_station_dates": correction_stats["fallback_station_dates"].get(station, 0),
            "complete_history_station_dates": daily_support[station]["complete_station_dates"],
        }
    max_station_regression = max(
        metrics["candidate_minus_parent_crps_f"] for metrics in station_metrics.values()
    )
    p99_row_delta = float(np.quantile([row["candidate_minus_parent_crps_f"] for row in rows], 0.99))
    month = metric_by_group(rows, "candidate_minus_parent_crps_f", "month")
    time_band = metric_by_group(rows, "candidate_minus_parent_crps_f", "time_band")
    stations_improved = sum(
        metrics["candidate_minus_parent_crps_f"] < 0 for metrics in station_metrics.values()
    )
    decision = (
        "ADVANCE_DEVELOPMENT_ONLY"
        if delta <= -0.01
        and moving_ci[1] < 0
        and stations_improved >= 6
        and max_station_regression <= 0.02
        and p99_row_delta <= 0.25
        else "NO_ADVANCE"
    )
    return {
        "status": "EXPOSED_DEVELOPMENT_SCORE",
        "experiment_id": EXPERIMENT_ID,
        "decision": decision,
        "decision_count": len(rows),
        "station_count": len(station_metrics),
        "fold_count": len({(row["station"], row["fold_id"]) for row in rows}),
        "station_date_count": len({(row["station"], row["event_local_date"]) for row in rows}),
        "parent_equal_station_date_crps_f": equal_station_date(rows, "parent_crps_f"),
        "candidate_equal_station_date_crps_f": equal_station_date(rows, "candidate_crps_f"),
        "candidate_minus_parent_equal_station_date_crps_f": delta,
        "primary_30day_joint_calendar_moving_block_95pct_ci": moving_ci,
        "secondary_station_stratified_event_date_bootstrap_95pct_ci": iid_ci,
        "stations_improved": stations_improved,
        "maximum_station_mean_regression_f": max_station_regression,
        "p99_row_crps_delta_f": p99_row_delta,
        "month_equal_station_date_deltas_f": month,
        "time_band_equal_station_date_deltas_f": time_band,
        "station_metrics": station_metrics,
        "daily_support": daily_support,
        "candidate_support": correction_stats,
        "parent_crps_reconstruction_max_abs_error": max_parent_error,
        "outcome_scope": "exposed retrospective ACIS proxy labels",
        "historical_source_availability": "assumption-qualified from the frozen C1+B parent; not newly certified",
        "market_prices_or_payouts_used": False,
        "fresh_confirmation_or_edge_claim": False,
    }


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")


def write_gzip_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as zipped:
            import io

            with io.TextIOWrapper(zipped, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=list(rows[0]), lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)


def verify_frozen_pushed_declaration() -> tuple[str, str]:
    if not DECLARATION_PATH.is_file():
        raise ExperimentError("frozen declaration is missing")
    declaration_bytes = DECLARATION_PATH.read_bytes()
    declaration = json.loads(declaration_bytes.decode("utf-8"))
    branch = git("branch", "--show-current")
    if branch != declaration["branch"]:
        raise ExperimentError("branch does not match frozen declaration")
    if git("status", "--porcelain"):
        raise ExperimentError("working tree must be clean before score")
    commit = git("rev-parse", "HEAD")
    upstream = git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    if commit != git("rev-parse", upstream):
        raise ExperimentError("code and registration must be pushed before scoring")
    declaration_hash = hashlib.sha256(declaration_bytes).hexdigest()
    EXPERIMENTS.require_frozen_identity(ROOT, EXPERIMENT_ID, declaration_hash)
    return declaration_hash, commit


def preflight() -> dict[str, Any]:
    verify_frozen_pushed_declaration()
    if sha256(V5_PATH) != V5_SHA256:
        raise ExperimentError("frozen parent score implementation hash mismatch")
    rows = load_rows()
    daily_errors, daily_support = complete_daily_errors(rows)
    _, correction_stats = prequential_corrections(rows, daily_errors)
    _, max_parent_error = reconstruct_parent_crps(rows)
    return {
        "status": "PRE_SCORE_PREFLIGHT_PASS",
        "experiment_id": EXPERIMENT_ID,
        "input_sha256": INPUT_SHA256,
        "input_manifest_sha256": INPUT_MANIFEST_SHA256,
        "input_folds_sha256": INPUT_FOLDS_SHA256,
        "v5_score_implementation_sha256": V5_SHA256,
        "decision_count": len(rows),
        "station_count": len({row["station"] for row in rows}),
        "fold_count": len({(row["station"], row["fold_id"]) for row in rows}),
        "station_date_count": len({(row["station"], row["event_local_date"]) for row in rows}),
        "daily_support": daily_support,
        "candidate_support": correction_stats,
        "parent_crps_reconstruction_max_abs_error": max_parent_error,
        "candidate_fit_or_score_run": False,
    }


def score() -> dict[str, Any]:
    declaration_hash, score_commit = verify_frozen_pushed_declaration()
    if sha256(V5_PATH) != V5_SHA256:
        raise ExperimentError("frozen parent score implementation hash mismatch")
    rows = load_rows()
    daily_errors, daily_support = complete_daily_errors(rows)
    correction_by_day, correction_stats = prequential_corrections(rows, daily_errors)
    reconstructed, max_parent_error = reconstruct_parent_crps(rows)

    output: list[dict[str, Any]] = []
    for row in rows:
        station, day = row["station"], row["event_local_date"]
        correction, prior_count, fallback = correction_by_day[(station, day)]
        parent_crps = reconstructed[(station, row["decision_time_utc"])]
        probability = V5.logistic(
            np.asarray([row["parent_location_f"] + correction], dtype=float), GRID, row["parent_scale_f"]
        )
        target = V5.target_survival(np.asarray([row["label_f"]], dtype=float), GRID)
        candidate_crps = float(V5.crps_rows(target, probability)[0])
        half_width = row["parent_scale_f"] * math.log(19.0)
        local_time = row["local_time"]
        time_band = (
            "early_0500_0959" if local_time < "10:00" else
            "midday_1000_1459" if local_time < "15:00" else
            "late_1500_1900"
        )
        output.append(
            {
                "station": station,
                "fold_id": row["fold_id"],
                "event_local_date": day,
                "decision_time_utc": row["decision_time_utc"],
                "local_time": local_time,
                "time_band": time_band,
                "label_max_temp_f": row["label_f"],
                "parent_location_f": row["parent_location_f"],
                "candidate_location_f": row["parent_location_f"] + correction,
                "station_bias_correction_f": correction,
                "prior_complete_station_dates": prior_count,
                "used_parent_fallback": int(fallback),
                "parent_scale_f": row["parent_scale_f"],
                "candidate_scale_f": row["parent_scale_f"],
                "parent_crps_f": parent_crps,
                "candidate_crps_f": candidate_crps,
                "candidate_minus_parent_crps_f": candidate_crps - parent_crps,
                "parent_abs_error_f": abs(row["label_f"] - row["parent_location_f"]),
                "candidate_abs_error_f": abs(row["label_f"] - row["parent_location_f"] - correction),
                "parent_central90_hit": int(abs(row["label_f"] - row["parent_location_f"]) <= half_width),
                "candidate_central90_hit": int(abs(row["label_f"] - row["parent_location_f"] - correction) <= half_width),
                "month": day.strftime("%Y-%m"),
            }
        )
    metrics = summarize(output, daily_support, correction_stats, max_parent_error)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    prediction_path = OUTPUT_DIR / "predictions.csv.gz"
    metrics_path = OUTPUT_DIR / "metrics.json"
    write_gzip_csv(prediction_path, output)
    write_json(metrics_path, metrics)
    input_paths = {
        "parent_predictions": INPUT_PATH,
        "parent_manifest": INPUT_MANIFEST_PATH,
        "parent_folds": INPUT_FOLDS_PATH,
        "parent_score_implementation": V5_PATH,
        "declaration": DECLARATION_PATH,
    }
    manifest = {
        "schema_version": 1,
        "experiment_id": EXPERIMENT_ID,
        "status": metrics["status"],
        "decision": metrics["decision"],
        "score_commit": score_commit,
        "declaration_sha256": declaration_hash,
        "frozen_window_days": WINDOW_DAYS,
        "frozen_label_lag_days": LABEL_LAG_DAYS,
        "minimum_complete_history_dates": MIN_HISTORY_DATES,
        "bootstrap_block_days": BLOCK_DAYS,
        "bootstrap_replicates": BOOTSTRAP_REPLICATES,
        "market_prices_or_payouts_used": False,
        "input_hashes": {
            name: {"sha256": sha256(path), "bytes": path.stat().st_size}
            for name, path in input_paths.items()
        },
        "output_hashes": {
            "predictions": {"sha256": sha256(prediction_path), "bytes": prediction_path.stat().st_size},
            "metrics": {"sha256": sha256(metrics_path), "bytes": metrics_path.stat().st_size},
        },
    }
    write_json(OUTPUT_DIR / "manifest.json", manifest)
    print(
        json.dumps(
            {
                "status": metrics["status"],
                "decision": metrics["decision"],
                "rows": len(output),
                "delta_crps_f": metrics["candidate_minus_parent_equal_station_date_crps_f"],
                "moving_block_ci": metrics["primary_30day_joint_calendar_moving_block_95pct_ci"],
                "stations_improved": metrics["stations_improved"],
                "manifest": str(OUTPUT_DIR / "manifest.json"),
            },
            sort_keys=True,
        )
    )
    return metrics


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--preflight-only", action="store_true")
    group.add_argument("--score", action="store_true")
    args = parser.parse_args()
    if args.preflight_only:
        result = preflight()
        path = REPORT_DIR / "preflight.json"
        write_json(path, result)
        print(json.dumps({"status": result["status"], "preflight": str(path), **result}, sort_keys=True))
    else:
        score()


if __name__ == "__main__":
    main()
