"""Independently validate frozen V5 predictions, scoring, folds, and gate."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import os
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs/intraday_probability_model_v5_operator_residual.json"


class OperatorResidualV5ValidationError(RuntimeError):
    """Raised when independently reconstructed evidence differs from V5."""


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


def close(actual: float, expected: float, label: str, tolerance: float = 2e-8) -> None:
    if not math.isclose(actual, expected, rel_tol=0.0, abs_tol=tolerance):
        raise OperatorResidualV5ValidationError(
            f"{label} mismatch: {actual} != {expected}"
        )


def decode(value: str, size: int, label: str) -> np.ndarray:
    try:
        result = np.asarray([float(item) for item in value.split("|")])
    except ValueError as exc:
        raise OperatorResidualV5ValidationError(f"invalid {label} vector") from exc
    if (
        len(result) != size
        or not np.all(np.isfinite(result))
        or np.any(result < 0.0)
        or np.any(result > 1.0)
        or np.any(np.diff(result) > 1e-10)
    ):
        raise OperatorResidualV5ValidationError(f"invalid {label} survival vector")
    return result


def logistic(location: float, grid: np.ndarray, scale: float) -> np.ndarray:
    logits = np.clip((location - grid) / scale, -40.0, 40.0)
    return 1.0 / (1.0 + np.exp(-logits))


def bootstrap(values: list[float], seed: int, count: int) -> list[float]:
    array = np.asarray(values, dtype=float)
    rng = np.random.default_rng(seed)
    indices = rng.integers(0, len(array), size=(count, len(array)))
    return [
        float(value)
        for value in np.quantile(np.mean(array[indices], axis=1), [0.025, 0.975])
    ]


def load_source_rows(
    config: dict[str, Any], station: str
) -> dict[tuple[str, str], dict[str, str]]:
    contract = config["stations"][station]
    path = resolve(contract["path"])
    if path.stat().st_size != int(contract["bytes"]) or digest(path) != contract["sha256"]:
        raise OperatorResidualV5ValidationError(
            f"{station} training-view identity mismatch"
        )
    for name in ("manifest", "validation"):
        evidence = resolve(contract[f"{name}_path"])
        if digest(evidence) != contract[f"{name}_sha256"]:
            raise OperatorResidualV5ValidationError(
                f"{station} {name} identity mismatch"
            )
        if json.loads(evidence.read_text(encoding="utf-8")).get("verdict") != "PASS":
            raise OperatorResidualV5ValidationError(f"{station} {name} not PASS")
    result: dict[tuple[str, str], dict[str, str]] = {}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            key = (row["event_local_date"], row["decision_time_utc"])
            if row["station"] != station or key in result:
                raise OperatorResidualV5ValidationError(f"{station} source key conflict")
            result[key] = row
    if not result:
        raise OperatorResidualV5ValidationError(f"{station} has no source rows")
    return result


def validate(config: dict[str, Any], config_path: Path) -> dict[str, Any]:
    directory = resolve(config["outputs"]["directory"])
    manifest_path = directory / config["outputs"]["manifest"]
    folds_path = directory / config["outputs"]["folds"]
    metrics_path = directory / config["outputs"]["metrics"]
    predictions_path = directory / config["outputs"]["predictions"]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    folds = json.loads(folds_path.read_text(encoding="utf-8"))
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    if manifest.get("config_sha256") != digest(config_path):
        raise OperatorResidualV5ValidationError("config identity mismatch")
    if manifest.get("market_payout_layer_used_for_fit_or_tuning") is not False:
        raise OperatorResidualV5ValidationError("market payout usage guard changed")
    for name, path in (
        ("folds", folds_path),
        ("metrics", metrics_path),
        ("predictions", predictions_path),
    ):
        contract = manifest["artifacts"][name]
        if digest(path) != contract["sha256"]:
            raise OperatorResidualV5ValidationError(f"{name} identity mismatch")
        if "bytes" in contract and path.stat().st_size != int(contract["bytes"]):
            raise OperatorResidualV5ValidationError(f"{name} size mismatch")
    index_path = resolve(config["training_view_index"]["path"])
    if digest(index_path) != config["training_view_index"]["sha256"]:
        raise OperatorResidualV5ValidationError("training-view index mismatch")

    grid_rule = config["threshold_grid"]
    grid = np.arange(
        float(grid_rule["start_f"]),
        float(grid_rule["end_f"]) + 0.5 * float(grid_rule["step_f"]),
        float(grid_rule["step_f"]),
    )
    fold_map: dict[tuple[str, int], dict[str, Any]] = {}
    expected_keys: set[tuple[str, int, str, str]] = set()
    source_by_station: dict[str, dict[tuple[str, str], dict[str, str]]] = {}
    for station in sorted(config["stations"]):
        source = load_source_rows(config, station)
        source_by_station[station] = source
        station_folds = [fold for fold in folds if fold["station"] == station]
        if len(station_folds) != int(config["stations"][station]["fold_count"]):
            raise OperatorResidualV5ValidationError(f"{station} fold count mismatch")
        for fold in station_folds:
            fold_id = int(fold["fold_id"])
            key = (station, fold_id)
            if key in fold_map:
                raise OperatorResidualV5ValidationError("duplicate fold")
            fold_map[key] = fold
            partitions = [
                set(fold[name])
                for name in (
                    "train_dates",
                    "calibration_dates",
                    "embargo_dates",
                    "test_dates",
                )
            ]
            if any(
                partitions[left] & partitions[right]
                for left in range(len(partitions))
                for right in range(left + 1, len(partitions))
            ):
                raise OperatorResidualV5ValidationError("fold date overlap")
            if not (
                max(partitions[0]) < min(partitions[1])
                < max(partitions[1]) < min(partitions[2])
                < max(partitions[2]) < min(partitions[3])
            ):
                raise OperatorResidualV5ValidationError("fold chronology mismatch")
            if fold["feature_names"] != config["location_residual_model"]["features"]:
                raise OperatorResidualV5ValidationError("fold feature contract mismatch")
            model = fold["ridge_model"]
            feature_count = len(fold["feature_names"])
            if (
                float(model["alpha"])
                not in [
                    float(value)
                    for value in config["location_residual_model"]["ridge_alphas"]
                ]
                or any(
                    len(model[name]) != feature_count
                    for name in ("medians", "means", "scales", "coefficients")
                )
            ):
                raise OperatorResidualV5ValidationError("fold ridge contract mismatch")
            for date in fold["test_dates"]:
                keys = [source_key for source_key in source if source_key[0] == date]
                if not keys:
                    raise OperatorResidualV5ValidationError("test date has no source rows")
                expected_keys.update(
                    (station, fold_id, source_key[0], source_key[1])
                    for source_key in keys
                )

    daily_scores: dict[tuple[str, int, str], list[tuple[float, float]]] = defaultdict(list)
    station_decision: dict[str, list[tuple[float, float]]] = defaultdict(list)
    seen: set[tuple[str, int, str, str]] = set()
    with gzip.open(predictions_path, "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            station = row["station"]
            fold_id = int(row["fold_id"])
            source_key = (row["event_local_date"], row["decision_time_utc"])
            key = (station, fold_id, *source_key)
            if key in seen or key not in expected_keys:
                raise OperatorResidualV5ValidationError(f"prediction key conflict: {key}")
            seen.add(key)
            source = source_by_station[station][source_key]
            label = float(source["label_max_temp_f"])
            maximum = float(source["max_temp_so_far_f"])
            consensus = float(source["consensus_remaining_max_f"])
            base = max(maximum, consensus)
            location = float(row["v5_location_f"])
            correction = float(row["v5_residual_correction_f"])
            operator_scale = float(row["operator_scale_f"])
            v5_scale = float(row["v5_scale_f"])
            fold = fold_map[(station, fold_id)]
            close(float(row["label_max_temp_f"]), label, "label", 6e-7)
            close(float(row["max_temp_so_far_f"]), maximum, "maximum", 6e-7)
            close(
                float(row["consensus_remaining_max_f"]),
                consensus,
                "consensus",
                6e-7,
            )
            close(
                float(row["operator_base_location_f"]),
                base,
                "operator base",
                6e-7,
            )
            close(operator_scale, float(fold["operator_scale_f"]), "operator scale")
            close(v5_scale, float(fold["v5_scale_f"]), "V5 scale")
            if not -8.0 <= correction <= 8.0 or location < maximum - 1e-9:
                raise OperatorResidualV5ValidationError("V5 absorbing/clipping invariant")
            close(location, max(maximum, base + correction), "V5 location", 2e-7)
            target = decode(row["target_survival"], len(grid), "target")
            expected_target = (label >= grid).astype(float)
            if not np.array_equal(target, expected_target):
                raise OperatorResidualV5ValidationError("target reconstruction mismatch")
            operator = decode(
                row["operator_probabilistic_survival"], len(grid), "operator"
            )
            candidate = decode(row["v5_probabilistic_survival"], len(grid), "V5")
            if not np.allclose(
                operator, logistic(base, grid, operator_scale), atol=2e-10, rtol=0.0
            ):
                raise OperatorResidualV5ValidationError(
                    "operator probability reconstruction mismatch"
                )
            if not np.allclose(
                candidate, logistic(location, grid, v5_scale), atol=2e-10, rtol=0.0
            ):
                raise OperatorResidualV5ValidationError(
                    "V5 probability reconstruction mismatch"
                )
            operator_score = float(np.sum((operator - target) ** 2))
            candidate_score = float(np.sum((candidate - target) ** 2))
            daily_scores[(station, fold_id, source_key[0])].append(
                (operator_score, candidate_score)
            )
            station_decision[station].append((operator_score, candidate_score))
    if seen != expected_keys:
        raise OperatorResidualV5ValidationError("prediction coverage mismatch")
    if len(seen) != int(manifest["artifacts"]["predictions"]["rows"]):
        raise OperatorResidualV5ValidationError("prediction row count mismatch")

    metric_daily = {
        (row["station"], int(row["fold_id"]), row["event_local_date"]): row
        for row in metrics["daily"]
    }
    if set(metric_daily) != set(daily_scores):
        raise OperatorResidualV5ValidationError("daily metric key coverage mismatch")
    differences_by_station: dict[str, list[float]] = defaultdict(list)
    for key, scores in sorted(daily_scores.items()):
        operator_value = float(np.mean([score[0] for score in scores]))
        v5_value = float(np.mean([score[1] for score in scores]))
        difference = v5_value - operator_value
        stored = metric_daily[key]
        close(float(stored["operator_crps_degf"]), operator_value, "daily operator")
        close(float(stored["v5_crps_degf"]), v5_value, "daily V5")
        close(
            float(stored["v5_minus_operator_crps_degf"]),
            difference,
            "daily difference",
        )
        differences_by_station[key[0]].append(difference)

    station_results: dict[str, Any] = {}
    seed = int(config["evaluation"]["bootstrap"]["seed"])
    count = int(config["evaluation"]["bootstrap"]["resamples"])
    for station in sorted(config["stations"]):
        differences = differences_by_station[station]
        pair_scores = station_decision[station]
        result = {
            "held_out_dates": len(differences),
            "held_out_decisions": len(pair_scores),
            "decision_weighted_crps_degf": {
                "operator": float(np.mean([value[0] for value in pair_scores])),
                "v5": float(np.mean([value[1] for value in pair_scores])),
            },
            "equal_date_v5_minus_operator_crps_degf": float(np.mean(differences)),
            "date_bootstrap_95pct_ci": bootstrap(
                differences,
                seed + int(hashlib.sha256(station.encode()).hexdigest()[:8], 16),
                count,
            ),
        }
        stored = metrics["stations"][station]
        close(
            result["equal_date_v5_minus_operator_crps_degf"],
            float(stored["equal_date_v5_minus_operator_crps_degf"]),
            f"{station} difference",
        )
        for actual, expected in zip(
            result["date_bootstrap_95pct_ci"],
            stored["date_bootstrap_95pct_ci"],
            strict=True,
        ):
            close(actual, float(expected), f"{station} interval", 5e-8)
        station_results[station] = result

    arrays = [
        np.asarray(differences_by_station[station])
        for station in sorted(differences_by_station)
    ]
    rng = np.random.default_rng(seed)
    draws = np.empty(count)
    for index in range(count):
        draws[index] = float(
            np.mean(
                [
                    np.mean(array[rng.integers(0, len(array), size=len(array))])
                    for array in arrays
                ]
            )
        )
    pooled = float(np.mean([np.mean(array) for array in arrays]))
    interval = [float(value) for value in np.quantile(draws, [0.025, 0.975])]
    improvements = int(sum(bool(np.mean(array) < 0) for array in arrays))
    no_clear_degradation = all(
        station_results[station]["date_bootstrap_95pct_ci"][0] <= 0
        for station in station_results
    )
    primary = metrics["primary_comparison"]
    close(
        pooled,
        float(primary["v5_minus_operator_equal_station_mean_date_crps_degf"]),
        "pooled difference",
    )
    for actual, expected in zip(
        interval, primary["station_stratified_date_bootstrap_95pct_ci"], strict=True
    ):
        close(actual, float(expected), "pooled interval", 5e-8)
    gate = config["evaluation"]["advance_gate"]
    passes = (
        interval[1] < 0
        and improvements >= int(gate["minimum_station_point_improvements"])
        and no_clear_degradation
    )
    expected_verdict = (
        "PASS_V5_RETROSPECTIVE_ENGINEERING_GATE"
        if passes
        else "NO_GO_V5_RETROSPECTIVE_ENGINEERING_GATE"
    )
    if metrics["verdict"] != expected_verdict or manifest["verdict"] != expected_verdict:
        raise OperatorResidualV5ValidationError("gate verdict mismatch")
    return {
        "schema_version": 1,
        "validation_id": "intraday_probability_model_v5_operator_residual_validation_v1",
        "verdict": "PASS",
        "validated_model_verdict": expected_verdict,
        "claim_scope": config["claim_scope"],
        "config_sha256": digest(config_path),
        "validator_program_sha256": digest(Path(__file__)),
        "model_manifest_sha256": digest(manifest_path),
        "prediction_sha256": digest(predictions_path),
        "prediction_rows": len(seen),
        "reconstructed_primary_comparison": {
            "v5_minus_operator_equal_station_mean_date_crps_degf": pooled,
            "station_stratified_date_bootstrap_95pct_ci": interval,
            "station_point_improvements": improvements,
            "station_count": len(arrays),
            "no_station_95pct_ci_entirely_above_zero": no_clear_degradation,
        },
        "checks": {
            "input_identities": "PASS",
            "fold_chronology_and_disjointness": "PASS",
            "prediction_key_coverage": "PASS",
            "operator_base_reconstruction": "PASS",
            "absorbing_maximum_floor": "PASS",
            "probability_formula_and_monotonicity": "PASS",
            "daily_station_and_pooled_scores": "PASS",
            "bootstrap_and_gate": "PASS",
            "market_payout_used_for_fit_or_tuning": False,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    args = parser.parse_args()
    try:
        config_path = args.config.resolve()
        config = json.loads(config_path.read_text(encoding="utf-8"))
        result = validate(config, config_path)
        output = resolve(config["outputs"]["directory"]) / config["outputs"][
            "validation"
        ]
        temporary = output.with_name(output.name + ".tmp")
        temporary.write_bytes(canonical(result))
        os.replace(temporary, output)
    except (
        OSError,
        KeyError,
        ValueError,
        json.JSONDecodeError,
        OperatorResidualV5ValidationError,
    ) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(f"PASS: {result['validated_model_verdict']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
