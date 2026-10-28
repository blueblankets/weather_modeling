"""Score locked NBP forecasts against settlement labels without market fields."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import os
import random
import subprocess
import tempfile
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any

from nbm_qmd_maxt_distribution import crps_from_quantiles, logistic_crps


ROOT = Path(__file__).resolve().parents[2]
LABEL_FIELDS = ("station", "event_local_date", "decision_epoch", "settlement_temperature_f")


class WeatherScoreError(RuntimeError):
    pass


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=path.name + ".", suffix=".partial", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def git_state() -> tuple[str, bool, str | None]:
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip())
    lock_commit = subprocess.run(
        ["git", "log", "-1", "--format=%H", "--", "reports/research/nbm_qmd_maxt_distribution_v1/forecast_lock.json"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip() or None
    return commit, dirty, lock_commit


def _read_labels(path: Path, expected_sha: str, keys: set[tuple[str, str, int]]) -> dict[tuple[str, str, int], float]:
    if sha256_file(path) != expected_sha:
        raise WeatherScoreError("benchmark label source SHA-256 mismatch")
    values: dict[tuple[str, str, int], float] = {}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if not set(LABEL_FIELDS).issubset(reader.fieldnames or []):
            raise WeatherScoreError("benchmark source lacks settlement label fields")
        for raw in reader:
            key = (raw["station"], raw["event_local_date"], int(raw["decision_epoch"]))
            if key not in keys:
                continue
            if key in values:
                raise WeatherScoreError(f"duplicate settlement label for {key}")
            value = float(raw["settlement_temperature_f"])
            if not math.isfinite(value):
                raise WeatherScoreError(f"invalid settlement label for {key}")
            values[key] = value
    if set(values) != keys:
        raise WeatherScoreError(f"label coverage mismatch: {len(values)} / {len(keys)}")
    return values


def percentile(sorted_values: list[float], probability: float) -> float:
    if not sorted_values:
        raise ValueError("empty percentile sample")
    position = (len(sorted_values) - 1) * probability
    low = int(position)
    high = min(len(sorted_values) - 1, low + 1)
    fraction = position - low
    return sorted_values[low] * (1.0 - fraction) + sorted_values[high] * fraction


def clustered_bootstrap(date_differences: dict[str, float], *, seed: int, draws: int) -> list[float]:
    by_month: dict[str, list[float]] = defaultdict(list)
    for event_date, difference in date_differences.items():
        by_month[event_date[:7]].append(float(difference))
    rng = random.Random(seed)
    months = [(month, values) for month, values in sorted(by_month.items())]
    samples: list[float] = []
    for _ in range(draws):
        draw = []
        for _month, values in months:
            draw.extend(rng.choice(values) for _ in range(len(values)))
        samples.append(sum(draw) / len(draw))
    samples.sort()
    return [percentile(samples, 0.025), percentile(samples, 0.975)]


def score_weather(*, config_path: Path, keys_path: Path, benchmark_path: Path, report_dir: Path) -> dict[str, Any]:
    config_bytes = config_path.read_bytes()
    config = json.loads(config_bytes)
    lock_path = report_dir / "forecast_lock.json"
    forecast_path = report_dir / "candidate_forecasts.csv"
    if not lock_path.is_file() or not forecast_path.is_file():
        raise WeatherScoreError("forecast lock and forecast file must exist")
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    if lock.get("status") != "locked_pre_score":
        raise WeatherScoreError("forecast lock is not marked pre-score")
    if lock.get("config_sha256") != hashlib.sha256(config_bytes).hexdigest():
        raise WeatherScoreError("forecast lock config hash mismatch")
    if lock.get("key_file_sha256") != sha256_file(keys_path):
        raise WeatherScoreError("forecast lock key hash mismatch")
    if lock.get("forecast_file_sha256") != sha256_file(forecast_path):
        raise WeatherScoreError("forecast file hash differs from forecast lock")
    if lock.get("baseline_source_sha256") != config["baseline"]["source_artifact_sha256"]:
        raise WeatherScoreError("forecast lock baseline source mismatch")
    code_commit, dirty, lock_commit = git_state()
    if dirty or not lock_commit:
        raise WeatherScoreError("weather scoring requires a clean checkout with committed forecast lock")

    key_payload = json.loads(keys_path.read_text(encoding="utf-8"))
    keys = {
        (row["station"], row["event_local_date"], int(row["decision_epoch"]))
        for row in key_payload["rows"]
    }
    labels = _read_labels(benchmark_path, config["baseline"]["source_artifact_sha256"], keys)
    scored: list[dict[str, Any]] = []
    with forecast_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        required = {"station", "event_local_date", "decision_epoch", "c1_location_f", "c1_scale_f", "TXNP1", "TXNP2", "TXNP5", "TXNP7", "TXNP9"}
        if not required.issubset(reader.fieldnames or []):
            raise WeatherScoreError("locked forecast file lacks required fields")
        seen: set[tuple[str, str, int]] = set()
        for raw in reader:
            key = (raw["station"], raw["event_local_date"], int(raw["decision_epoch"]))
            if key not in keys or key in seen:
                raise WeatherScoreError(f"unexpected or duplicate forecast key: {key}")
            seen.add(key)
            y = labels[key]
            q = [float(raw[name]) for name in ("TXNP1", "TXNP2", "TXNP5", "TXNP7", "TXNP9")]
            location, scale = float(raw["c1_location_f"]), float(raw["c1_scale_f"])
            candidate_score = crps_from_quantiles(q, y)
            baseline_score = logistic_crps(y, location, scale)
            scored.append({
                "station": key[0],
                "event_local_date": key[1],
                "decision_epoch": key[2],
                "settlement_temperature_f": y,
                "candidate_crps_f": candidate_score,
                "c1_crps_f": baseline_score,
                "candidate_minus_c1_crps_f": candidate_score - baseline_score,
                "candidate_median_error_f": q[2] - y,
                "c1_location_error_f": location - y,
                **{f"candidate_{name}_f": value for name, value in zip(("q10", "q25", "q50", "q75", "q90"), q)},
            })
    if set(row_key for row_key in ((r["station"], r["event_local_date"], r["decision_epoch"]) for r in scored)) != seen:
        raise WeatherScoreError("internal scored key identity mismatch")

    if not scored:
        raise WeatherScoreError("no forecast rows to score")
    date_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    station_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in scored:
        date_groups[row["event_local_date"]].append(row)
        station_groups[row["station"]].append(row)
    date_differences = {
        event_date: sum(row["candidate_minus_c1_crps_f"] for row in rows) / len(rows)
        for event_date, rows in date_groups.items()
    }
    primary = sum(date_differences.values()) / len(date_differences)
    bootstrap_ci = clustered_bootstrap(
        date_differences,
        seed=int(config["metrics"]["bootstrap_seed"]),
        draws=int(config["metrics"]["bootstrap_replicates"]),
    )
    # Parse the frozen four temporal folds from the machine-readable config.
    fold_metrics: dict[str, dict[str, Any]] = {}
    for fold in config["visible_folds"]:
        dates = [d for d in date_differences if fold["start"] <= d <= fold["end"]]
        fold_metrics[str(fold["fold"])] = {
            "start": fold["start"],
            "end": fold["end"],
            "event_dates": len(dates),
            "candidate_minus_c1_crps_f": sum(date_differences[d] for d in dates) / len(dates) if dates else None,
        }
    station_metrics = {
        station: {
            "rows": len(rows),
            "candidate_crps_f": sum(r["candidate_crps_f"] for r in rows) / len(rows),
            "c1_crps_f": sum(r["c1_crps_f"] for r in rows) / len(rows),
            "candidate_minus_c1_crps_f": sum(r["candidate_minus_c1_crps_f"] for r in rows) / len(rows),
            "candidate_median_mae_f": sum(abs(r["candidate_median_error_f"]) for r in rows) / len(rows),
            "c1_center_mae_f": sum(abs(r["c1_location_error_f"]) for r in rows) / len(rows),
        }
        for station, rows in sorted(station_groups.items())
    }
    frozen_by_station: dict[str, int] = defaultdict(int)
    for row in key_payload["rows"]:
        frozen_by_station[row["station"]] += 1
    coverage_station = {
        station: {"forecast_rows": station_metrics.get(station, {}).get("rows", 0), "frozen_keys": count,
                  "fraction": station_metrics.get(station, {}).get("rows", 0) / count}
        for station, count in sorted(frozen_by_station.items())
    }
    overall_coverage = len(scored) / len(keys)
    gates = config["advance_gate"]
    coverage_pass = overall_coverage >= float(gates["overall_min_coverage_fraction"]) and all(
        item["fraction"] >= float(gates["per_station_min_coverage_fraction"]) for item in coverage_station.values()
    )
    station_differences = [value["candidate_minus_c1_crps_f"] for value in station_metrics.values()]
    station_pass = (
        sum(value <= 0 for value in station_differences) >= int(gates["minimum_nonworse_station_count"])
        and max(station_differences) <= float(gates["maximum_station_degradation_f"])
    )
    fold_differences = [value["candidate_minus_c1_crps_f"] for value in fold_metrics.values() if value["candidate_minus_c1_crps_f"] is not None]
    fold_pass = sum(value <= 0 for value in fold_differences) >= int(gates["minimum_nonworse_fold_count"])
    primary_pass = primary <= -float(gates["minimum_primary_improvement_f"]) and bootstrap_ci[1] < 0
    weather_gate_pass = coverage_pass and station_pass and fold_pass and primary_pass
    if not coverage_pass or bootstrap_ci[0] > 0:
        verdict = "REJECTED"
    elif weather_gate_pass:
        verdict = "WEATHER_SCREEN_PASS_PENDING_MARKET_RPS"
    else:
        verdict = "INCONCLUSIVE"

    metrics = {
        "schema_version": 1,
        "experiment_id": config["experiment_id"],
        "verdict_before_market_stage": verdict,
        "scored_rows": len(scored),
        "frozen_keys": len(keys),
        "overall_coverage_fraction": overall_coverage,
        "coverage_by_station": coverage_station,
        "candidate_crps_f": sum(r["candidate_crps_f"] for r in scored) / len(scored),
        "c1_crps_f": sum(r["c1_crps_f"] for r in scored) / len(scored),
        "candidate_minus_c1_equal_event_date_crps_f": primary,
        "event_date_bootstrap_95pct_ci": bootstrap_ci,
        "bootstrap_replicates": int(config["metrics"]["bootstrap_replicates"]),
        "bootstrap_seed": int(config["metrics"]["bootstrap_seed"]),
        "station_metrics": station_metrics,
        "temporal_folds": fold_metrics,
        "gates": {
            "coverage_pass": coverage_pass,
            "primary_effect_pass": primary_pass,
            "station_safety_pass": station_pass,
            "temporal_safety_pass": fold_pass,
            "weather_screen_pass": weather_gate_pass,
        },
        "input_hashes": {
            "config_sha256": hashlib.sha256(config_bytes).hexdigest(),
            "keys_sha256": sha256_file(keys_path),
            "forecast_lock_sha256": sha256_file(lock_path),
            "forecast_file_sha256": sha256_file(forecast_path),
            "label_source_sha256": config["baseline"]["source_artifact_sha256"],
        },
        "code_commit_at_scoring": code_commit,
        "forecast_lock_commit": lock_commit,
        "market_columns_read": [],
        "exposure": "visible development data; not fresh confirmation",
    }
    scores_path = report_dir / "weather_scores.csv"
    metrics_path = report_dir / "weather_metrics.json"
    if scores_path.exists() or metrics_path.exists():
        raise WeatherScoreError("refusing to overwrite existing weather score")
    from io import StringIO
    buffer = StringIO(newline="")
    fields = list(scored[0])
    writer = csv.DictWriter(buffer, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(scored)
    scores_bytes = buffer.getvalue().encode("utf-8")
    metrics["weather_scores_sha256"] = hashlib.sha256(scores_bytes).hexdigest()
    atomic_write(scores_path, scores_bytes)
    atomic_write(metrics_path, (json.dumps(metrics, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    metrics["weather_metrics_sha256"] = sha256_file(metrics_path)
    return metrics


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("configs/nbm_qmd_maxt_distribution_v1.json"))
    parser.add_argument("--keys", type=Path, default=Path("reports/research/nbm_qmd_maxt_distribution_v1/evaluation_keys.json"))
    parser.add_argument("--benchmark", type=Path, required=True)
    parser.add_argument("--report-dir", type=Path, default=Path("reports/research/nbm_qmd_maxt_distribution_v1"))
    args = parser.parse_args()
    result = score_weather(config_path=args.config, keys_path=args.keys, benchmark_path=args.benchmark, report_dir=args.report_dir)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
