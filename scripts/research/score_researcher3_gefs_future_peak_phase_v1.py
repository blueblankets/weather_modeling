"""Single frozen development score for the GEFS future-peak phase experiment."""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import subprocess
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

EXPERIMENT = "researcher3_gefs_future_peak_phase_v1"
PREDICTIONS_REL = "reports/research/researcher7_prequential_width_v1/scored/predictions.csv.gz"
PREDICTIONS_SHA256 = "41dc2784d466a56ed46a03e4b52a604c6ebca05dcde7d69ff96f83de7e2a5264"
EXPECTED_ROWS = 42657
STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
GRID = np.arange(40, 111, dtype=float)
KEY = ("station", "event_local_date", "decision_time_utc")
TRAIN_START = date(2026, 2, 3)
TRAIN_END = date(2026, 4, 23)
TEST_START = date(2026, 5, 1)
TEST_END = date(2026, 6, 29)
BETA_GRID = np.round(np.arange(-2.0, 2.0001, 0.1), 10)
BOOTSTRAP_DRAWS = 4000
BOOTSTRAP_SEED = 20261104


def sha256_file(path: Path) -> tuple[int, str]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
            size += len(block)
    return size, digest.hexdigest()


def committed_blob(root: Path, relative_path: str, expected_sha256: str) -> None:
    blob = subprocess.check_output(
        ["git", "show", f"HEAD:{relative_path}"], cwd=root
    )
    actual = hashlib.sha256(blob).hexdigest()
    if actual != expected_sha256:
        raise RuntimeError(f"committed Git blob mismatch for {relative_path}: {actual}")


def _read_baseline(path: Path) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        needed = set(KEY) | {
            "prequential_location_f", "candidate_scale_f", "label_f", "local_time",
            "composite_crps_f",
        }
        if not needed.issubset(reader.fieldnames or ()):
            raise RuntimeError("frozen #53 prediction columns differ")
        for source in reader:
            key = tuple(source[name] for name in KEY)
            if key in seen:
                raise RuntimeError(f"duplicate #53 prediction key: {key}")
            seen.add(key)
            result.append({
                **dict(zip(KEY, key)),
                "location_f": float(source["prequential_location_f"]),
                "scale_f": float(source["candidate_scale_f"]),
                "label_f": float(source["label_f"]),
                "local_time": source["local_time"],
                "composite_crps_f": float(source["composite_crps_f"]),
            })
    if len(result) != EXPECTED_ROWS:
        raise RuntimeError(f"#53 has {len(result)} rows, expected {EXPECTED_ROWS}")
    if {row["station"] for row in result} != set(STATIONS):
        raise RuntimeError("#53 station population changed")
    return result


def _read_features(path: Path, manifest_path: Path) -> tuple[dict, dict]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("experiment_id") != EXPERIMENT:
        raise RuntimeError("feature manifest experiment identity mismatch")
    output_identity = manifest.get("output", {})
    output_size, output_hash = sha256_file(path)
    if output_size != output_identity.get("bytes") or output_hash != output_identity.get("sha256"):
        raise RuntimeError("feature output differs from its committed materializer manifest")
    if manifest.get("labels_or_outcomes_read") is not False:
        raise RuntimeError("feature materializer reports label access")
    if manifest.get("market_data_used") is not False:
        raise RuntimeError("feature materializer reports market data access")
    features: dict[tuple[str, str, str], float | None] = {}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if not set(KEY + ("gefs_predicted_peak_after_fraction", "missing_reason")).issubset(
            reader.fieldnames or ()
        ):
            raise RuntimeError("feature sidecar columns differ")
        for row in reader:
            key = tuple(row[name] for name in KEY)
            if key in features:
                raise RuntimeError(f"duplicate feature key: {key}")
            value = row["gefs_predicted_peak_after_fraction"]
            if value == "":
                features[key] = None
            else:
                numeric = float(value)
                if not 0.0 <= numeric <= 1.0 or not math.isfinite(numeric):
                    raise RuntimeError(f"invalid feature value for {key}")
                features[key] = numeric
    if len(features) != manifest.get("key_count"):
        raise RuntimeError("feature sidecar row count differs from its manifest")
    return features, manifest


def _survival(location: np.ndarray, scale: np.ndarray) -> np.ndarray:
    if not (np.isfinite(location).all() and np.isfinite(scale).all() and (scale > 0).all()):
        raise RuntimeError("invalid #53 location or scale")
    logits = np.clip((location[:, None] - GRID[None, :]) / scale[:, None], -40, 40)
    return 1.0 / (1.0 + np.exp(-logits))


def _crps(location: np.ndarray, scale: np.ndarray, labels: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    survival = _survival(location, scale)
    target = labels[:, None] >= GRID[None, :]
    row_score = np.sum((survival - target) ** 2, axis=1)
    return row_score, survival


def _daily(values: np.ndarray, rows: list[dict[str, Any]]) -> pd.DataFrame:
    frame = pd.DataFrame({
        "station": [row["station"] for row in rows],
        "event_local_date": [row["event_local_date"] for row in rows],
        "value": values,
    })
    return frame.groupby(["station", "event_local_date"], as_index=False)["value"].mean()


def _equal_station_date(values: np.ndarray, rows: list[dict[str, Any]]) -> float:
    daily = _daily(values, rows)
    station_means = daily.groupby("station")["value"].mean().reindex(STATIONS)
    if station_means.isna().any():
        raise RuntimeError("score split is missing a station")
    return float(station_means.mean())


def _bootstrap(daily: pd.DataFrame) -> tuple[list[float], dict[str, list[float]]]:
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    total = np.zeros(BOOTSTRAP_DRAWS, dtype=float)
    by_station: dict[str, list[float]] = {}
    for station in STATIONS:
        sample = daily.loc[daily["station"] == station, "delta_crps_f"].to_numpy(dtype=float)
        if sample.size == 0:
            raise RuntimeError(f"no station-date test evidence for {station}")
        draws = sample[rng.integers(0, sample.size, size=(BOOTSTRAP_DRAWS, sample.size))].mean(axis=1)
        total += draws / len(STATIONS)
        by_station[station] = [float(q) for q in np.quantile(draws, [0.025, 0.975])]
    return [float(q) for q in np.quantile(total, [0.025, 0.975])], by_station


def _write_gzip_csv(path: Path, columns: list[str], rows: list[dict[str, Any]]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("wb") as raw:
        compressed = gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0)
        import io
        with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=columns)
            writer.writeheader()
            writer.writerows(rows)
    temporary.replace(path)


def run(
    root: Path,
    predictions_path: Path,
    feature_path: Path,
    feature_manifest_path: Path,
    output_dir: Path,
) -> dict[str, Any]:
    registry_rel = f"experiments/registry/{EXPERIMENT}.json"
    registry_path = root / registry_rel
    declaration = json.loads(registry_path.read_text(encoding="utf-8"))
    registry_bytes = registry_path.read_bytes()
    registry_hash = hashlib.sha256(registry_bytes).hexdigest()
    committed_blob(root, registry_rel, registry_hash)

    prediction_size, prediction_hash = sha256_file(predictions_path)
    if prediction_hash != PREDICTIONS_SHA256:
        raise RuntimeError("frozen #53 prediction SHA-256 mismatch")
    committed_blob(root, PREDICTIONS_REL, PREDICTIONS_SHA256)
    baseline_manifest_path = predictions_path.with_name("manifest.json")
    baseline_manifest_size, baseline_manifest_hash = sha256_file(baseline_manifest_path)
    committed_blob(
        root,
        "reports/research/researcher7_prequential_width_v1/scored/manifest.json",
        baseline_manifest_hash,
    )
    baseline_manifest = json.loads(baseline_manifest_path.read_text(encoding="utf-8"))
    if baseline_manifest.get("predictions_sha256") != PREDICTIONS_SHA256:
        raise RuntimeError("#53 manifest does not bind the frozen prediction artifact")
    features, feature_manifest = _read_features(feature_path, feature_manifest_path)

    if output_dir.exists() and any(output_dir.iterdir()):
        raise RuntimeError("refusing to overwrite existing scored artifacts")
    output_dir.mkdir(parents=True, exist_ok=True)

    rows = _read_baseline(predictions_path)
    baseline_keys = {tuple(row[name] for name in KEY) for row in rows}
    if set(features) != baseline_keys:
        missing = len(baseline_keys - set(features))
        extra = len(set(features) - baseline_keys)
        raise RuntimeError(f"baseline/feature key mismatch: missing={missing}, extra={extra}")

    for row in rows:
        row["feature_q"] = features[tuple(row[name] for name in KEY)]
    labels = np.asarray([row["label_f"] for row in rows], dtype=float)
    center = np.asarray([row["location_f"] for row in rows], dtype=float)
    scale = np.asarray([row["scale_f"] for row in rows], dtype=float)
    baseline_row_score, baseline_survival = _crps(center, scale, labels)
    saved_crps = np.asarray([row["composite_crps_f"] for row in rows], dtype=float)
    reconstruction_error = float(np.max(np.abs(baseline_row_score - saved_crps)))
    if reconstruction_error > 1e-6:
        raise RuntimeError(f"#53 probability reconstruction failed: {reconstruction_error}")

    train_indices = [
        i for i, row in enumerate(rows)
        if TRAIN_START <= date.fromisoformat(row["event_local_date"]) <= TRAIN_END
    ]
    test_indices = [
        i for i, row in enumerate(rows)
        if TEST_START <= date.fromisoformat(row["event_local_date"]) <= TEST_END
    ]
    if not train_indices or not test_indices:
        raise RuntimeError("registered train/test date range is empty")
    train_rows = [rows[i] for i in train_indices]
    test_rows = [rows[i] for i in test_indices]
    train_dates = {row["event_local_date"] for row in train_rows}
    test_dates = {row["event_local_date"] for row in test_rows}
    if train_dates & test_dates or set(row["station"] for row in train_rows) != set(STATIONS) or set(
        row["station"] for row in test_rows
    ) != set(STATIONS):
        raise RuntimeError("temporal split overlaps or omits a station")

    train_center = center[train_indices]
    train_scale = scale[train_indices]
    train_labels = labels[train_indices]
    train_q = np.asarray([
        0.5 if rows[i]["feature_q"] is None else rows[i]["feature_q"]
        for i in train_indices
    ], dtype=float)
    scored_grid = []
    for beta in BETA_GRID:
        candidate = train_center + beta * (train_q - 0.5)
        row_scores, _ = _crps(candidate, train_scale, train_labels)
        scored_grid.append((_equal_station_date(row_scores, train_rows), abs(beta), beta))
    train_score, _, beta = min(scored_grid, key=lambda value: (round(value[0], 12), value[1], value[2]))

    test_center = center[test_indices]
    test_scale = scale[test_indices]
    test_labels = labels[test_indices]
    test_q_values = [rows[i]["feature_q"] for i in test_indices]
    test_q = np.asarray([0.5 if q is None else q for q in test_q_values], dtype=float)
    candidate_center = test_center + beta * (test_q - 0.5)
    baseline_test_score, baseline_test_survival = _crps(test_center, test_scale, test_labels)
    candidate_test_score, candidate_survival = _crps(candidate_center, test_scale, test_labels)
    mass = np.column_stack((
        1.0 - candidate_survival[:, 0],
        -np.diff(candidate_survival, axis=1),
        candidate_survival[:, -1],
    ))
    if np.min(mass) < -1e-12 or np.max(np.abs(mass.sum(axis=1) - 1.0)) > 1e-12:
        raise RuntimeError("candidate contract probabilities are invalid")

    prediction_rows: list[dict[str, Any]] = []
    for local_i, row in enumerate(test_rows):
        prediction_rows.append({
            **{name: row[name] for name in KEY},
            "local_time": row["local_time"],
            "feature_q": "" if test_q_values[local_i] is None else f"{test_q_values[local_i]:.12g}",
            "feature_missing_fallback": test_q_values[local_i] is None,
            "baseline_location_f": f"{test_center[local_i]:.12g}",
            "candidate_location_f": f"{candidate_center[local_i]:.12g}",
            "scale_f": f"{test_scale[local_i]:.12g}",
            "label_f": f"{test_labels[local_i]:.12g}",
            "baseline_crps_f": f"{baseline_test_score[local_i]:.12g}",
            "candidate_crps_f": f"{candidate_test_score[local_i]:.12g}",
            "delta_crps_f": f"{candidate_test_score[local_i]-baseline_test_score[local_i]:.12g}",
            "integer_bracket_masses_40_to_110": "|".join(f"{value:.12f}" for value in mass[local_i]),
        })
    predictions_out = output_dir / "predictions.csv.gz"
    _write_gzip_csv(
        predictions_out,
        list(prediction_rows[0]),
        prediction_rows,
    )

    score_frame = pd.DataFrame({
        "station": [row["station"] for row in test_rows],
        "event_local_date": [row["event_local_date"] for row in test_rows],
        "local_time": [row["local_time"] for row in test_rows],
        "baseline_crps_f": baseline_test_score,
        "candidate_crps_f": candidate_test_score,
        "delta_crps_f": candidate_test_score - baseline_test_score,
    })
    daily = score_frame.groupby(["station", "event_local_date"], as_index=False)[
        ["baseline_crps_f", "candidate_crps_f", "delta_crps_f"]
    ].mean()
    ci, by_station_ci = _bootstrap(daily)
    station_summary = {}
    for station in STATIONS:
        subset = daily.loc[daily["station"] == station]
        station_summary[station] = {
            "station_dates": int(len(subset)),
            "decision_rows": int((score_frame["station"] == station).sum()),
            "delta_crps_f": float(subset["delta_crps_f"].mean()),
            "station_date_bootstrap_95pct_ci": by_station_ci[station],
        }

    baseline_coverage = float(np.mean(
        np.abs(test_labels - test_center) <= math.log(19.0) * test_scale
    ))
    candidate_coverage = float(np.mean(
        np.abs(test_labels - candidate_center) <= math.log(19.0) * test_scale
    ))
    baseline_p99 = float(np.quantile(baseline_test_score, 0.99))
    candidate_p99 = float(np.quantile(candidate_test_score, 0.99))
    mean_delta = float(daily.groupby("station")["delta_crps_f"].mean().reindex(STATIONS).mean())
    improved_stations = sum(
        station_summary[station]["delta_crps_f"] < 0.0 for station in STATIONS
    )
    safety = {
        "all_eight_stations_present": len(station_summary) == 8,
        "at_least_six_station_point_estimates_improve": improved_stations >= 6,
        "no_station_95pct_interval_entirely_adverse": all(
            station_summary[station]["station_date_bootstrap_95pct_ci"][0] <= 0.0
            for station in STATIONS
        ),
        "no_station_point_degradation_over_0p02f": all(
            station_summary[station]["delta_crps_f"] <= 0.02 for station in STATIONS
        ),
        "p99_crps_no_more_than_0p25f_worse": candidate_p99 <= baseline_p99 + 0.25,
        "central90_coverage_within_3pp_of_baseline": abs(candidate_coverage - baseline_coverage) <= 0.03,
    }
    feature_count = sum(q is not None for q in test_q_values)
    test_delta_ci_upper = ci[1]
    gate = (
        mean_delta <= -0.005
        and test_delta_ci_upper < 0.0
        and improved_stations >= 6
        and all(safety.values())
    )
    time_bands: dict[str, dict[str, float]] = {}
    for band, group in score_frame.groupby(
        score_frame["local_time"].map(
            lambda value: (
                "early_05_00_09_59" if value < "10:00"
                else "midday_10_00_14_59" if value < "15:00"
                else "late_15_00_19_00"
            )
        )
    ):
        time_bands[str(band)] = {
            "decisions": int(len(group)),
            "delta_crps_f": float(group["delta_crps_f"].mean()),
        }
    months: dict[str, dict[str, float]] = {}
    for month, group in score_frame.groupby(score_frame["event_local_date"].str.slice(0, 7)):
        months[str(month)] = {
            "decisions": int(len(group)),
            "delta_crps_f": float(group["delta_crps_f"].mean()),
        }

    candidate_output_size, prediction_sha = sha256_file(predictions_out)
    metrics = {
        "schema_version": 1,
        "experiment_id": EXPERIMENT,
        "verdict": "ADVANCE_FRESH_CONFIRMATION_ONLY" if gate else "NO_ADVANCE",
        "advance_gate_pass": bool(gate),
        "training": {
            "first_date": min(train_dates),
            "last_date": max(train_dates),
            "unique_event_dates": len(train_dates),
            "decision_rows": len(train_rows),
            "fit_metric_equal_station_date_crps_f": train_score,
            "selected_beta_f_per_fraction": float(beta),
            "search_values": [float(value) for value in BETA_GRID],
            "search_limit": int(len(BETA_GRID)),
        },
        "test": {
            "first_date": min(test_dates),
            "last_date": max(test_dates),
            "unique_event_dates": len(test_dates),
            "decision_rows": len(test_rows),
            "candidate_minus_baseline_equal_station_date_crps_f": mean_delta,
            "station_stratified_date_bootstrap_95pct_ci": ci,
            "stations_improved": int(improved_stations),
            "stations_count": len(STATIONS),
            "baseline_p99_decision_crps_f": baseline_p99,
            "candidate_p99_decision_crps_f": candidate_p99,
            "baseline_central90_coverage": baseline_coverage,
            "candidate_central90_coverage": candidate_coverage,
            "feature_rows": int(feature_count),
            "feature_coverage": feature_count / len(test_rows),
            "by_station": station_summary,
            "by_local_time_band": time_bands,
            "by_month": months,
            "safety_checks": safety,
        },
        "inputs": {
            "registry_sha256": registry_hash,
            "baseline_path": PREDICTIONS_REL,
            "baseline_bytes": prediction_size,
            "baseline_sha256": prediction_hash,
            "baseline_manifest_path": str(baseline_manifest_path),
            "baseline_manifest_bytes": baseline_manifest_size,
            "baseline_manifest_sha256": baseline_manifest_hash,
            "baseline_full_population_crps_f": 0.8886623427517313,
            "feature_path": str(feature_path),
            "feature_sha256": sha256_file(feature_path)[1],
            "feature_manifest_path": str(feature_manifest_path),
            "feature_manifest_sha256": sha256_file(feature_manifest_path)[1],
            "feature_manifest_source_shards": len(feature_manifest["source_shards"]),
            "feature_manifest_hash": feature_manifest["gefs_source_manifest_sha256"],
            "candidate_output": {
                "path": str(predictions_out),
                "bytes": candidate_output_size,
                "sha256": prediction_sha,
            },
            "scorer_sha256": sha256_file(Path(__file__))[1],
        },
        "probability_checks": {
            "integer_bins_per_row": 72,
            "normalized": True,
            "rows_checked": len(test_rows),
            "baseline_reconstruction_max_abs_error_f": reconstruction_error,
        },
        "limitations": (
            "Exposed 2026 ACIS-proxy labels and assumed historical GEFS availability; "
            "no settled Kalshi truth, market-price comparison, or executable trading test."
        ),
    }
    metrics_path = output_dir / "metrics.json"
    metrics_path.write_text(json.dumps(metrics, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    metrics_hash = sha256_file(metrics_path)[1]
    score_manifest = {
        "schema_version": 1,
        "experiment_id": EXPERIMENT,
        "verdict": metrics["verdict"],
        "registry_sha256": registry_hash,
        "metrics": {"path": str(metrics_path), "sha256": metrics_hash},
        "predictions": {"path": str(predictions_out), "bytes": candidate_output_size, "sha256": prediction_sha},
        "feature_manifest_sha256": sha256_file(feature_manifest_path)[1],
        "scorer_sha256": sha256_file(Path(__file__))[1],
    }
    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(json.dumps(score_manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    metrics["score_manifest_sha256"] = sha256_file(manifest_path)[1]
    return metrics


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument(
        "--predictions", type=Path,
        default=Path(__file__).resolve().parents[2] / PREDICTIONS_REL,
    )
    parser.add_argument("--features", type=Path, required=True)
    parser.add_argument("--feature-manifest", type=Path, required=True)
    parser.add_argument(
        "--output-dir", type=Path,
        default=Path(__file__).resolve().parents[2] / "reports/research" / EXPERIMENT / "scored",
    )
    args = parser.parse_args()
    result = run(
        args.repo_root.resolve(),
        args.predictions.resolve(),
        args.features.resolve(),
        args.feature_manifest.resolve(),
        args.output_dir.resolve(),
    )
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()