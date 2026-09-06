"""Run the frozen V5 conditional-width experiment."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import importlib.util
import io
import json
import math
import os
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs/intraday_probability_model_v5_conditional_width.json"
PARENT_PROGRAM = ROOT / "scripts/research/train_intraday_probability_model_v5_operator_residual.py"
SPEC = importlib.util.spec_from_file_location("frozen_parent_v5", PARENT_PROGRAM)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("cannot import frozen parent V5 implementation")
V5 = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(V5)


class ConditionalWidthError(RuntimeError):
    """Raised when a frozen identity, model, or evaluation invariant fails."""


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def resolve(value: str) -> Path:
    path = Path(value)
    return path.resolve() if path.is_absolute() else (ROOT / path).resolve()


def verify_file(contract: dict[str, Any], stem: str) -> Path:
    path = resolve(contract[f"{stem}_path"])
    if not path.is_file():
        raise ConditionalWidthError(f"missing parent {stem}")
    expected_bytes = contract.get(f"{stem}_bytes")
    if expected_bytes is not None and path.stat().st_size != int(expected_bytes):
        raise ConditionalWidthError(f"parent {stem} byte mismatch")
    if digest(path) != contract[f"{stem}_sha256"]:
        raise ConditionalWidthError(f"parent {stem} hash mismatch")
    return path


def parse_vector(value: str, size: int, name: str) -> np.ndarray:
    try:
        result = np.asarray([float(item) for item in value.split("|")], dtype=float)
    except ValueError as exc:
        raise ConditionalWidthError(f"invalid {name} vector") from exc
    if (
        len(result) != size
        or not np.all(np.isfinite(result))
        or np.any(result < 0.0)
        or np.any(result > 1.0)
        or np.any(np.diff(result) > 1e-12)
    ):
        raise ConditionalWidthError(f"invalid {name} survival vector")
    return result


def progress(time_utc: str, timezone_name: str) -> float:
    instant = datetime.fromisoformat(time_utc.replace("Z", "+00:00"))
    local = instant.astimezone(ZoneInfo(timezone_name))
    minute = local.hour * 60 + local.minute
    start, end = 5 * 60, 19 * 60
    if minute < start or minute > end:
        raise ConditionalWidthError("decision outside frozen 05:00-19:00 local grid")
    return (minute - start) / (end - start)


def width_features(
    rows: list[dict[str, Any]], corrections: np.ndarray, timezone_name: str
) -> np.ndarray:
    if len(rows) != len(corrections):
        raise ConditionalWidthError("width feature/correction length mismatch")
    values: list[list[float]] = []
    for row, correction in zip(rows, corrections, strict=True):
        raw = row["features"]
        missing = raw[17:21]
        if not all(math.isfinite(value) for value in missing):
            raise ConditionalWidthError("source missing flags are nonfinite")
        values.append(
            [
                progress(row["time"], timezone_name),
                max(0.0, row["consensus"] - row["maximum"]),
                raw[3],
                raw[13],
                float(sum(missing)),
                abs(float(correction)),
            ]
        )
    return np.asarray(values, dtype=float)


def fit_width_model(
    matrix: np.ndarray,
    labels: np.ndarray,
    locations: np.ndarray,
    dates: list[str],
    alpha: float,
) -> dict[str, Any]:
    target = np.log(np.abs(labels - locations) + 0.5)
    model = V5.fit_ridge(matrix, target, dates, alpha)
    return V5.json_model(model)


def predict_scale(
    matrix: np.ndarray,
    model: dict[str, Any],
    multiplier: float,
    minimum: float,
    maximum: float,
) -> np.ndarray:
    raw = np.exp(np.clip(V5.predict_ridge(matrix, model), -20.0, 20.0))
    result = np.clip(raw * float(multiplier), minimum, maximum)
    if not np.all(np.isfinite(result)) or np.any(result < minimum) or np.any(result > maximum):
        raise ConditionalWidthError("conditional scale outside frozen bounds")
    return result


def logistic_rows(location: np.ndarray, grid: np.ndarray, scale: np.ndarray) -> np.ndarray:
    logits = np.clip((location[:, None] - grid[None, :]) / scale[:, None], -40.0, 40.0)
    result = 1.0 / (1.0 + np.exp(-logits))
    if np.any(np.diff(result, axis=1) > 1e-12):
        raise ConditionalWidthError("conditional probabilities are nonmonotone")
    return result


def multiplier_grid(rule: dict[str, Any]) -> list[float]:
    start, end, step = (float(rule[key]) for key in ("start", "end", "step"))
    count = int(round((end - start) / step))
    values = [round(start + index * step, 10) for index in range(count + 1)]
    if values[0] != start or values[-1] != end or step <= 0:
        raise ConditionalWidthError("invalid multiplier grid")
    return values


def choose_width(
    training: dict[str, Any],
    calibration: dict[str, Any],
    training_matrix: np.ndarray,
    calibration_matrix: np.ndarray,
    training_location: np.ndarray,
    calibration_location: np.ndarray,
    grid: np.ndarray,
    config: dict[str, Any],
) -> tuple[dict[str, Any], float, float]:
    rule = config["conditional_width"]
    target = V5.target_survival(calibration["labels"], grid)
    candidates: list[tuple[float, float, float, dict[str, Any]]] = []
    for alpha in [float(value) for value in rule["l2_candidates"]]:
        model = fit_width_model(
            training_matrix,
            training["labels"],
            training_location,
            training["dates"],
            alpha,
        )
        for multiplier in multiplier_grid(rule["calibration_multiplier_grid"]):
            scale = predict_scale(
                calibration_matrix,
                model,
                multiplier,
                float(rule["minimum_scale_f"]),
                float(rule["maximum_scale_f"]),
            )
            probability = logistic_rows(calibration_location, grid, scale)
            score = V5.equal_date_mean(
                V5.crps_rows(target, probability), calibration["dates"]
            )
            candidates.append((score, -alpha, multiplier, model))
    score, negative_alpha, multiplier, model = min(candidates, key=lambda item: item[:3])
    if float(model["alpha"]) != -negative_alpha:
        raise ConditionalWidthError("conditional-width alpha selection mismatch")
    return model, float(multiplier), float(score)


def load_parent_predictions(path: Path) -> dict[tuple[str, str], dict[str, str]]:
    rows: dict[tuple[str, str], dict[str, str]] = {}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            key = (row["station"], row["decision_time_utc"])
            if key in rows:
                raise ConditionalWidthError("duplicate parent prediction key")
            rows[key] = row
    if not rows:
        raise ConditionalWidthError("parent predictions are empty")
    return rows


def date_means(rows: list[dict[str, Any]], field: str) -> list[float]:
    grouped: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        grouped[row["event_local_date"]].append(float(row[field]))
    return [float(np.mean(grouped[key])) for key in sorted(grouped)]


def bootstrap(values: list[float], seed: int, count: int) -> list[float]:
    return V5.bootstrap(values, seed, count)


def central_coverage(labels: np.ndarray, locations: np.ndarray, scales: np.ndarray, level: float) -> float:
    lower_q = (1.0 - level) / 2.0
    upper_q = 1.0 - lower_q
    lower = locations + scales * math.log(lower_q / (1.0 - lower_q))
    upper = locations + scales * math.log(upper_q / (1.0 - upper_q))
    return float(np.mean((labels >= lower) & (labels <= upper)))


def write_predictions(path: Path, rows: list[dict[str, Any]]) -> None:
    fields = [
        "station", "fold_id", "event_local_date", "decision_time_utc",
        "label_max_temp_f", "frozen_v5_location_f", "fixed_v5_scale_f",
        "conditional_scale_f", "decision_progress_fraction",
        "fixed_v5_survival", "conditional_width_survival",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=fields, lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)
    os.replace(temporary, path)


def run(config: dict[str, Any], config_path: Path) -> dict[str, Any]:
    if config.get("status") != "PREDECLARED_BEFORE_EXECUTION":
        raise ConditionalWidthError("conditional-width config is not frozen")
    if config["frozen_location"].get("refit_or_retune_location") is not False:
        raise ConditionalWidthError("parent location freeze was weakened")
    guardrails = config["scope_guardrails"]
    if guardrails.get("no_market_prices_or_payouts") is not True:
        raise ConditionalWidthError("market-data guardrail was weakened")

    parent = config["parent_v5"]
    parent_config_path = verify_file(parent, "config")
    parent_manifest_path = verify_file(parent, "manifest")
    parent_folds_path = verify_file(parent, "folds")
    parent_predictions_path = verify_file(parent, "predictions")
    parent_config = json.loads(parent_config_path.read_text(encoding="utf-8"))
    parent_manifest = json.loads(parent_manifest_path.read_text(encoding="utf-8"))
    if digest(PARENT_PROGRAM) != parent_manifest["program_sha256"]:
        raise ConditionalWidthError("imported parent trainer identity mismatch")
    if parent_manifest.get("market_payout_layer_used_for_fit_or_tuning") is not False:
        raise ConditionalWidthError("parent market-data isolation not proven")
    fold_rows = json.loads(parent_folds_path.read_text(encoding="utf-8"))
    parent_predictions = load_parent_predictions(parent_predictions_path)

    grid_rule = config["evaluation"]["threshold_grid"]
    grid = np.arange(grid_rule["start_f"], grid_rule["end_f"] + 1, grid_rule["step_f"], dtype=float)
    width_rule = config["conditional_width"]
    minimum, maximum = float(width_rule["minimum_scale_f"]), float(width_rule["maximum_scale_f"])
    output_rows: list[dict[str, Any]] = []
    output_folds: list[dict[str, Any]] = []
    station_test_rows: dict[str, list[dict[str, Any]]] = {}
    consumed_parent_keys: set[tuple[str, str]] = set()

    for station in sorted(parent_config["stations"]):
        timezone_name = parent_config["stations"][station]["timezone"]
        source_rows = V5.load_station_rows(parent_config, station)
        station_outputs: list[dict[str, Any]] = []
        station_folds = [row for row in fold_rows if row["station"] == station]
        if len(station_folds) != int(parent_config["stations"][station]["fold_count"]):
            raise ConditionalWidthError(f"{station} parent fold count mismatch")
        for fold in station_folds:
            training_rows = V5.select(source_rows, fold["train_dates"])
            calibration_rows = V5.select(source_rows, fold["calibration_dates"])
            test_rows = V5.select(source_rows, fold["test_dates"])
            partitions = [V5.arrays(values) for values in (training_rows, calibration_rows, test_rows)]
            corrections = [
                np.clip(V5.predict_ridge(values["features"], fold["ridge_model"]), -8.0, 8.0)
                for values in partitions
            ]
            locations = [
                V5.candidate_location(values, correction)
                for values, correction in zip(partitions, corrections, strict=True)
            ]
            matrices = [
                width_features(values, correction, timezone_name)
                for values, correction in zip((training_rows, calibration_rows, test_rows), corrections, strict=True)
            ]
            width_model, multiplier, calibration_crps = choose_width(
                partitions[0], partitions[1], matrices[0], matrices[1],
                locations[0], locations[1], grid, config,
            )
            conditional_scale = predict_scale(
                matrices[2], width_model, multiplier, minimum, maximum
            )
            conditional_probability = logistic_rows(locations[2], grid, conditional_scale)
            target = V5.target_survival(partitions[2]["labels"], grid)
            conditional_score = V5.crps_rows(target, conditional_probability)
            fixed_score: list[float] = []
            fixed_scale: list[float] = []
            fixed_probabilities: list[np.ndarray] = []
            for index, row in enumerate(test_rows):
                key = (station, row["time"])
                if key not in parent_predictions or key in consumed_parent_keys:
                    raise ConditionalWidthError("parent test prediction coverage mismatch")
                frozen = parent_predictions[key]
                consumed_parent_keys.add(key)
                if int(frozen["fold_id"]) != int(fold["fold_id"]):
                    raise ConditionalWidthError("parent fold assignment changed")
                if not math.isclose(float(frozen["v5_location_f"]), float(locations[2][index]), abs_tol=5e-9):
                    raise ConditionalWidthError("parent V5 location reconstruction mismatch")
                probability = parse_vector(frozen["v5_probabilistic_survival"], len(grid), "parent V5")
                fixed_probabilities.append(probability)
                fixed_scale.append(float(frozen["v5_scale_f"]))
                fixed_score.append(float(V5.crps_rows(target[index:index+1], probability[None, :])[0]))
                station_outputs.append(
                    {
                        "station": station,
                        "fold_id": fold["fold_id"],
                        "event_local_date": row["date"],
                        "decision_time_utc": row["time"],
                        "label_max_temp_f": f"{row['label']:.6f}",
                        "frozen_v5_location_f": f"{locations[2][index]:.10f}",
                        "fixed_v5_scale_f": frozen["v5_scale_f"],
                        "conditional_scale_f": f"{conditional_scale[index]:.10f}",
                        "decision_progress_fraction": f"{matrices[2][index, 0]:.10f}",
                        "fixed_v5_survival": frozen["v5_probabilistic_survival"],
                        "conditional_width_survival": V5.encode(conditional_probability[index]),
                        "fixed_score": fixed_score[-1],
                        "conditional_score": float(conditional_score[index]),
                    }
                )
            fixed_array = np.asarray(fixed_score)
            difference = conditional_score - fixed_array
            for index, row in enumerate(test_rows):
                station_outputs[-len(test_rows) + index]["difference"] = float(difference[index])
            fixed_probability_array = np.asarray(fixed_probabilities)
            reconstructed = logistic_rows(locations[2], grid, np.asarray(fixed_scale))
            if not np.allclose(fixed_probability_array, reconstructed, atol=5e-10, rtol=0.0):
                raise ConditionalWidthError("parent fixed probability formula mismatch")
            output_folds.append(
                {
                    "station": station,
                    "fold_id": fold["fold_id"],
                    "train_dates": fold["train_dates"],
                    "calibration_dates": fold["calibration_dates"],
                    "embargo_dates": fold["embargo_dates"],
                    "test_dates": fold["test_dates"],
                    "width_model": width_model,
                    "calibration_multiplier": multiplier,
                    "conditional_calibration_crps_degf": calibration_crps,
                    "parent_fixed_scale_f": float(fold["v5_scale_f"]),
                    "conditional_test_scale_quantiles_f": {
                        str(q): float(np.quantile(conditional_scale, q))
                        for q in (0.0, 0.1, 0.5, 0.9, 1.0)
                    },
                }
            )
        station_test_rows[station] = station_outputs
        output_rows.extend(station_outputs)

    if consumed_parent_keys != set(parent_predictions):
        raise ConditionalWidthError("not every frozen parent prediction was consumed")

    bootstrap_rule = config["evaluation"]["bootstrap"]
    station_results: dict[str, Any] = {}
    station_daily: dict[str, list[float]] = {}
    for station, rows in sorted(station_test_rows.items()):
        differences = date_means(rows, "difference")
        station_daily[station] = differences
        labels = np.asarray([float(row["label_max_temp_f"]) for row in rows])
        locations = np.asarray([float(row["frozen_v5_location_f"]) for row in rows])
        fixed_scales = np.asarray([float(row["fixed_v5_scale_f"]) for row in rows])
        conditional_scales = np.asarray([float(row["conditional_scale_f"]) for row in rows])
        bands: dict[str, list[float]] = defaultdict(list)
        for row in rows:
            value = float(row["decision_progress_fraction"])
            band = "early" if value < 1 / 3 else "mid" if value < 2 / 3 else "late"
            bands[band].append(float(row["difference"]))
        station_results[station] = {
            "held_out_dates": len(differences),
            "held_out_decisions": len(rows),
            "equal_date_conditional_minus_fixed_crps_degf": float(np.mean(differences)),
            "date_bootstrap_95pct_ci": bootstrap(
                differences,
                int(bootstrap_rule["seed"]) + int(hashlib.sha256(station.encode()).hexdigest()[:8], 16),
                int(bootstrap_rule["resamples"]),
            ),
            "decision_weighted_crps_degf": {
                "fixed_v5": float(np.mean([row["fixed_score"] for row in rows])),
                "conditional_width": float(np.mean([row["conditional_score"] for row in rows])),
            },
            "conditional_scale_quantiles_f": {
                str(q): float(np.quantile(conditional_scales, q)) for q in (0.0, 0.1, 0.5, 0.9, 1.0)
            },
            "coverage": {
                "fixed_v5_50pct": central_coverage(labels, locations, fixed_scales, 0.5),
                "conditional_50pct": central_coverage(labels, locations, conditional_scales, 0.5),
                "fixed_v5_90pct": central_coverage(labels, locations, fixed_scales, 0.9),
                "conditional_90pct": central_coverage(labels, locations, conditional_scales, 0.9),
            },
            "local_time_bands": {
                band: {"decisions": len(values), "mean_difference_degf": float(np.mean(values))}
                for band, values in sorted(bands.items())
            },
        }

    sorted_stations = sorted(station_daily)
    pooled = float(np.mean([np.mean(station_daily[station]) for station in sorted_stations]))
    rng = np.random.default_rng(int(bootstrap_rule["seed"]))
    draws = []
    for _ in range(int(bootstrap_rule["resamples"])):
        draws.append(
            float(np.mean([
                np.mean(np.asarray(station_daily[station])[rng.integers(0, len(station_daily[station]), len(station_daily[station]))])
                for station in sorted_stations
            ]))
        )
    pooled_ci = [float(value) for value in np.quantile(draws, [0.025, 0.975])]
    leave_one_out = {
        station: float(np.mean([np.mean(station_daily[other]) for other in sorted_stations if other != station]))
        for station in sorted_stations
    }
    improvements = int(sum(np.mean(values) < 0 for values in station_daily.values()))
    no_adverse = all(result["date_bootstrap_95pct_ci"][0] <= 0 for result in station_results.values())
    gate = config["evaluation"]["advance_gate"]
    passes = (
        pooled_ci[1] < 0
        and improvements >= int(gate["minimum_station_point_improvements"])
        and no_adverse
        and all(value < 0 for value in leave_one_out.values())
    )
    verdict = "PASS_V5_CONDITIONAL_WIDTH_ENGINEERING_GATE" if passes else "NO_GO_V5_CONDITIONAL_WIDTH_ENGINEERING_GATE"

    directory = resolve(config["outputs"]["directory"])
    directory.mkdir(parents=True, exist_ok=True)
    prediction_path = directory / config["outputs"]["predictions"]
    serializable_rows = [
        {key: value for key, value in row.items() if key not in {"fixed_score", "conditional_score", "difference"}}
        for row in output_rows
    ]
    write_predictions(prediction_path, serializable_rows)
    folds_path = directory / config["outputs"]["folds"]
    metrics_path = directory / config["outputs"]["metrics"]
    folds_path.write_bytes(canonical(output_folds))
    metrics = {
        "schema_version": 1,
        "verdict": verdict,
        "primary_comparison": {
            "conditional_minus_fixed_equal_station_mean_date_crps_degf": pooled,
            "station_stratified_date_bootstrap_95pct_ci": pooled_ci,
            "station_point_improvements": improvements,
            "station_count": len(station_results),
            "no_station_95pct_ci_entirely_above_zero": no_adverse,
            "every_leave_one_station_out_point_difference_below_zero": all(value < 0 for value in leave_one_out.values()),
        },
        "leave_one_station_out": leave_one_out,
        "stations": station_results,
    }
    metrics_path.write_bytes(canonical(metrics))
    manifest = {
        "schema_version": 1,
        "model_id": config["model_id"],
        "verdict": verdict,
        "claim_scope": config["claim_scope"],
        "config_sha256": digest(config_path),
        "program_sha256": digest(Path(__file__)),
        "parent_identities": {
            "config_sha256": digest(parent_config_path),
            "manifest_sha256": digest(parent_manifest_path),
            "folds_sha256": digest(parent_folds_path),
            "predictions_sha256": digest(parent_predictions_path),
            "trainer_sha256": digest(PARENT_PROGRAM),
        },
        "parent_location_refit_or_retuned": False,
        "market_prices_or_payouts_used": False,
        "artifacts": {
            "predictions": {"path": str(prediction_path.relative_to(ROOT)).replace("\\", "/"), "rows": len(serializable_rows), "bytes": prediction_path.stat().st_size, "sha256": digest(prediction_path), "deterministic_gzip_mtime": 0},
            "folds": {"path": str(folds_path.relative_to(ROOT)).replace("\\", "/"), "sha256": digest(folds_path)},
            "metrics": {"path": str(metrics_path.relative_to(ROOT)).replace("\\", "/"), "sha256": digest(metrics_path)},
        },
    }
    manifest_path = directory / config["outputs"]["manifest"]
    manifest_path.write_bytes(canonical(manifest))
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    args = parser.parse_args()
    try:
        config_path = args.config.resolve()
        config = json.loads(config_path.read_text(encoding="utf-8"))
        result = run(config, config_path)
    except (OSError, KeyError, ValueError, json.JSONDecodeError, ConditionalWidthError, V5.OperatorResidualV5Error) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(f"{result['verdict']}: {result['artifacts']['predictions']['rows']} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
