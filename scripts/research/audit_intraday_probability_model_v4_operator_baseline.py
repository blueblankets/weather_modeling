"""Audit frozen V4 against a causal whole-day operator-aware baseline."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs/intraday_probability_model_v4_consensus_reserved.json"


class OperatorBaselineAuditError(RuntimeError):
    """Raised when an audit input or reconstruction fails closed."""


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode(
        "ascii"
    )


def resolve(value: str) -> Path:
    path = Path(value)
    return path.resolve() if path.is_absolute() else (ROOT / path).resolve()


def threshold_grid(config: dict[str, Any]) -> np.ndarray:
    rule = config["threshold_grid"]
    return np.arange(
        float(rule["start_f"]),
        float(rule["end_f"]) + float(rule["step_f"]) / 2.0,
        float(rule["step_f"]),
    )


def scale_grid(config: dict[str, Any]) -> np.ndarray:
    rule = config["scale_search"]
    return np.arange(
        float(rule["minimum_degf"]),
        float(rule["maximum_degf"]) + float(rule["step_degf"]) / 2.0,
        float(rule["step_degf"]),
    )


def operator_location(consensus: np.ndarray, maximum_so_far: np.ndarray) -> np.ndarray:
    return np.maximum(consensus, maximum_so_far)


def targets(labels: np.ndarray, thresholds: np.ndarray) -> np.ndarray:
    return (labels[:, None] >= thresholds[None, :]).astype(float)


def deterministic(location: np.ndarray, thresholds: np.ndarray) -> np.ndarray:
    return (location[:, None] >= thresholds[None, :]).astype(float)


def logistic(location: np.ndarray, thresholds: np.ndarray, scale: float) -> np.ndarray:
    logits = np.clip((location[:, None] - thresholds[None, :]) / scale, -40.0, 40.0)
    return 1.0 / (1.0 + np.exp(-logits))


def crps(y: np.ndarray, probabilities: np.ndarray) -> np.ndarray:
    return np.sum((probabilities - y) ** 2, axis=1)


def choose_scale(rows: list[dict[str, Any]], thresholds: np.ndarray, scales: np.ndarray) -> tuple[float, float]:
    labels = np.asarray([row["label"] for row in rows])
    location = operator_location(
        np.asarray([row["consensus"] for row in rows]),
        np.asarray([row["maximum_so_far"] for row in rows]),
    )
    y = targets(labels, thresholds)
    scores = [float(np.mean(crps(y, logistic(location, thresholds, scale)))) for scale in scales]
    best = min(range(len(scales)), key=lambda index: (scores[index], scales[index]))
    return float(scales[best]), scores[best]


def bootstrap(values: list[float], seed: int, count: int) -> list[float]:
    array = np.asarray(values)
    rng = np.random.default_rng(seed)
    indices = rng.integers(0, len(array), size=(count, len(array)))
    return [float(value) for value in np.quantile(np.mean(array[indices], axis=1), [0.025, 0.975])]


def load_rows(config: dict[str, Any], station: str) -> list[dict[str, Any]]:
    contract = config["stations"][station]["training_view"]
    path = resolve(contract["path"])
    if path.stat().st_size != contract["bytes"] or digest(path) != contract["sha256"]:
        raise OperatorBaselineAuditError(f"{station} training-view identity mismatch")
    for prefix in ("manifest", "validation"):
        evidence = resolve(contract[f"{prefix}_path"])
        if digest(evidence) != contract[f"{prefix}_sha256"]:
            raise OperatorBaselineAuditError(f"{station} {prefix} identity mismatch")
        if json.loads(evidence.read_text(encoding="utf-8")).get("verdict") != "PASS":
            raise OperatorBaselineAuditError(f"{station} {prefix} is not PASS")
    rows = []
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        for number, raw in enumerate(csv.DictReader(handle), start=2):
            try:
                values = {
                    "date": raw["event_local_date"],
                    "time": raw["decision_time_utc"],
                    "label": float(raw["label_max_temp_f"]),
                    "consensus": float(raw["consensus_remaining_max_f"]),
                    "maximum_so_far": float(raw["max_temp_so_far_f"]),
                }
            except (KeyError, ValueError) as exc:
                raise OperatorBaselineAuditError(f"{station} invalid row {number}") from exc
            if not all(math.isfinite(values[key]) for key in ("label", "consensus", "maximum_so_far")):
                raise OperatorBaselineAuditError(f"{station} nonfinite row {number}")
            rows.append(values)
    keys = [(row["date"], row["time"]) for row in rows]
    if not rows or keys != sorted(keys) or len(keys) != len(set(keys)):
        raise OperatorBaselineAuditError(f"{station} rows are empty, duplicate, or unsorted")
    return rows


def decode(value: str, expected: int) -> np.ndarray:
    result = np.asarray([float(item) for item in value.split("|")])
    if len(result) != expected or not np.all(np.isfinite(result)):
        raise OperatorBaselineAuditError("invalid stored V4 probability vector")
    return result


def run(config: dict[str, Any], directory: Path) -> dict[str, Any]:
    outputs = config["outputs"]
    manifest_path = directory / outputs["manifest"]
    folds_path = directory / outputs["folds"]
    predictions_path = directory / outputs["predictions"]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest["config_canonical_sha256"] != hashlib.sha256(canonical(config)).hexdigest():
        raise OperatorBaselineAuditError("model config identity mismatch")
    contract = manifest["artifacts"]["predictions"]
    if predictions_path.stat().st_size != contract["bytes"] or digest(predictions_path) != contract["sha256"]:
        raise OperatorBaselineAuditError("prediction artifact identity mismatch")
    folds = json.loads(folds_path.read_text(encoding="utf-8"))
    if digest(folds_path) != manifest["artifacts"]["folds"]["sha256"]:
        raise OperatorBaselineAuditError("fold artifact identity mismatch")
    with gzip.open(predictions_path, "rt", encoding="utf-8", newline="") as handle:
        prediction_rows = list(csv.DictReader(handle))
    prediction_map = {
        (row["station"], int(row["fold_id"]), row["event_local_date"], row["decision_time_utc"]): row
        for row in prediction_rows
    }
    if len(prediction_map) != len(prediction_rows):
        raise OperatorBaselineAuditError("duplicate stored prediction key")

    thresholds = threshold_grid(config)
    scales = scale_grid(config)
    daily_by_station: dict[str, list[dict[str, Any]]] = {}
    fold_results = []
    station_results = {}
    all_expected_keys = set()
    comparison_names = ("v4_minus_operator_deterministic", "v4_minus_operator_probabilistic")

    for station in config["stations"]:
        rows = load_rows(config, station)
        by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in rows:
            by_date[row["date"]].append(row)
        station_folds = [fold for fold in folds if fold["station"] == station]
        if len(station_folds) != int(config["stations"][station]["fold_count"]):
            raise OperatorBaselineAuditError(f"{station} fold count mismatch")
        station_daily = []
        station_decision_scores = defaultdict(list)
        for fold in station_folds:
            fold_id = int(fold["fold_id"])
            calibration = [row for day in fold["calibration_dates"] for row in by_date[day]]
            test = [row for day in fold["test_dates"] for row in by_date[day]]
            scale, calibration_score = choose_scale(calibration, thresholds, scales)
            labels = np.asarray([row["label"] for row in test])
            location = operator_location(
                np.asarray([row["consensus"] for row in test]),
                np.asarray([row["maximum_so_far"] for row in test]),
            )
            y = targets(labels, thresholds)
            floor_det = deterministic(location, thresholds)
            floor_prob = logistic(location, thresholds, scale)
            stored_v4 = []
            for row in test:
                key = (station, fold_id, row["date"], row["time"])
                if key not in prediction_map:
                    raise OperatorBaselineAuditError(f"missing stored prediction: {key}")
                all_expected_keys.add(key)
                stored_v4.append(decode(prediction_map[key]["adjusted_probabilistic_survival"], len(thresholds)))
            v4 = np.vstack(stored_v4)
            scores = {
                "v4": crps(y, v4),
                "operator_deterministic": crps(y, floor_det),
                "operator_probabilistic": crps(y, floor_prob),
            }
            for index in range(len(test)):
                for name, values in scores.items():
                    station_decision_scores[name].append(float(values[index]))
            for day in fold["test_dates"]:
                indices = [index for index, row in enumerate(test) if row["date"] == day]
                result = {"station": station, "fold_id": fold_id, "event_local_date": day, "decision_count": len(indices)}
                for name, values in scores.items():
                    result[f"{name}_crps_degf"] = float(np.mean(values[indices]))
                result["v4_minus_operator_deterministic_crps_degf"] = result["v4_crps_degf"] - result["operator_deterministic_crps_degf"]
                result["v4_minus_operator_probabilistic_crps_degf"] = result["v4_crps_degf"] - result["operator_probabilistic_crps_degf"]
                station_daily.append(result)
            fold_results.append({
                "station": station,
                "fold_id": fold_id,
                "calibration_dates": fold["calibration_dates"],
                "test_dates": fold["test_dates"],
                "calibration_rows": len(calibration),
                "test_rows": len(test),
                "operator_probabilistic_scale_f": scale,
                "operator_probabilistic_calibration_crps_degf": calibration_score,
            })
        daily_by_station[station] = station_daily
        comparisons = {}
        for name in comparison_names:
            values = [row[f"{name}_crps_degf"] for row in station_daily]
            comparisons[name] = {
                "mean_date_crps_degf": float(np.mean(values)),
                "date_bootstrap_95pct_ci": bootstrap(
                    values,
                    int(config["bootstrap"]["seed"]) + int(hashlib.sha256(f"{station}:{name}".encode()).hexdigest()[:8], 16),
                    int(config["bootstrap"]["resamples"]),
                ),
            }
        station_results[station] = {
            "held_out_dates": len(station_daily),
            "held_out_decisions": len(station_decision_scores["v4"]),
            "crps_degf": {name: float(np.mean(values)) for name, values in station_decision_scores.items()},
            "comparisons": comparisons,
        }
    if all_expected_keys != set(prediction_map):
        raise OperatorBaselineAuditError("stored and reconstructed prediction key sets differ")

    pooled = {}
    rng = np.random.default_rng(int(config["bootstrap"]["seed"]))
    count = int(config["bootstrap"]["resamples"])
    for name in comparison_names:
        arrays = [np.asarray([row[f"{name}_crps_degf"] for row in daily_by_station[station]]) for station in config["stations"]]
        draws = np.empty(count)
        for index in range(count):
            draws[index] = float(np.mean([np.mean(array[rng.integers(0, len(array), size=len(array))]) for array in arrays]))
        pooled[name] = {
            "equal_station_mean_date_crps_degf": float(np.mean([np.mean(array) for array in arrays])),
            "station_stratified_bootstrap_95pct_ci": [float(value) for value in np.quantile(draws, [0.025, 0.975])],
        }
    pooled_pass = all(result["station_stratified_bootstrap_95pct_ci"][1] < 0 for result in pooled.values())
    no_station_degraded = all(
        station_results[station]["comparisons"][name]["date_bootstrap_95pct_ci"][0] <= 0
        for station in station_results for name in comparison_names
    )
    return {
        "schema_version": 1,
        "audit_id": "intraday_probability_model_v4_operator_baseline_audit_v1",
        "verdict": "PASS_V4_OPERATOR_BASELINE_AUDIT" if pooled_pass and no_station_degraded else "NO_GO_V4_OPERATOR_BASELINE_AUDIT",
        "method": {
            "location": "max(max_temp_so_far_f, consensus_remaining_max_f)",
            "probabilistic_width": "same-fold calibration-only exhaustive scale grid",
            "v4_refit": false,
            "identified_after_reserved_result": true,
        },
        "model_manifest_sha256": digest(manifest_path),
        "prediction_artifact_sha256": digest(predictions_path),
        "program_sha256": digest(Path(__file__)),
        "gate_checks": {"both_pooled_upper_ci_below_zero": pooled_pass, "no_station_clearly_degraded": no_station_degraded},
        "comparisons": pooled,
        "stations": station_results,
        "folds": fold_results,
        "daily": [row for station in config["stations"] for row in daily_by_station[station]],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output-directory", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        config = json.loads(args.config.read_text(encoding="utf-8"))
        directory = args.output_directory or resolve(config["outputs"]["directory"])
        output = args.output or directory / "operator_baseline_audit.json"
        result = run(config, directory)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(canonical(result))
    except (OSError, KeyError, ValueError, json.JSONDecodeError, OperatorBaselineAuditError) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(result["verdict"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
