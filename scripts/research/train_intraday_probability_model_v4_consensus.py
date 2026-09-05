"""Train a predeclared consensus-centered V4 station cohort."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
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
DEFAULT_CONFIG = ROOT / "configs/intraday_probability_model_v4_consensus_development.json"


class ConsensusV4Error(RuntimeError):
    """Raised when a V4 identity, causal, or model contract fails."""


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_json_bytes(value: Any) -> bytes:
    return (
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        + "\n"
    ).encode("ascii")


def resolve(value: str) -> Path:
    path = Path(value)
    return path.resolve() if path.is_absolute() else (ROOT / path).resolve()


def parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ConsensusV4Error("timestamp lacks timezone")
    return parsed


def threshold_grid(config: dict[str, Any]) -> np.ndarray:
    policy = config["threshold_grid"]
    start = float(policy["start_f"])
    end = float(policy["end_f"])
    step = float(policy["step_f"])
    count = int(round((end - start) / step))
    result = start + np.arange(count + 1) * step
    if step != 1.0 or result[-1] != end:
        raise ConsensusV4Error("V4 requires an inclusive one-degree grid")
    return result


def scale_grid(config: dict[str, Any]) -> np.ndarray:
    policy = config["scale_search"]
    start = float(policy["minimum_degf"])
    end = float(policy["maximum_degf"])
    step = float(policy["step_degf"])
    count = int(round((end - start) / step))
    result = start + np.arange(count + 1) * step
    if result[-1] != end or policy["tie_break"] != "smallest_scale":
        raise ConsensusV4Error("invalid scale-search contract")
    return result


def local_band(timestamp: str, timezone_name: str) -> str:
    hour = parse_utc(timestamp).astimezone(ZoneInfo(timezone_name)).hour
    if 5 <= hour < 10:
        return "early_05_10"
    if 10 <= hour < 15:
        return "mid_10_15"
    if 15 <= hour < 20:
        return "late_15_19"
    raise ConsensusV4Error(f"decision outside frozen local bands: {timestamp}")


def load_rows(config: dict[str, Any], station: str) -> list[dict[str, Any]]:
    station_config = config["stations"][station]
    contract = station_config["training_view"]
    view_path = resolve(contract["path"])
    if (
        not view_path.is_file()
        or view_path.stat().st_size != int(contract["bytes"])
        or file_sha256(view_path) != contract["sha256"]
    ):
        raise ConsensusV4Error(f"{station} training-view identity mismatch")
    manifest_path = resolve(contract["manifest_path"])
    validation_path = resolve(contract["validation_path"])
    if file_sha256(manifest_path) != contract["manifest_sha256"]:
        raise ConsensusV4Error(f"{station} training-view manifest mismatch")
    if file_sha256(validation_path) != contract["validation_sha256"]:
        raise ConsensusV4Error(f"{station} training-view validation mismatch")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    validation = json.loads(validation_path.read_text(encoding="utf-8"))
    if manifest.get("verdict") != "PASS" or validation.get("verdict") != "PASS":
        raise ConsensusV4Error(f"{station} training view is not validated")

    rows: list[dict[str, Any]] = []
    with gzip.open(view_path, "rt", encoding="utf-8", newline="") as handle:
        for line_number, raw in enumerate(csv.DictReader(handle), start=2):
            if raw["station"] != station:
                raise ConsensusV4Error(f"station substitution at line {line_number}")
            try:
                label = float(raw["label_max_temp_f"])
                consensus = float(raw["consensus_remaining_max_f"])
            except ValueError as exc:
                raise ConsensusV4Error(f"nonnumeric row at line {line_number}") from exc
            if not math.isfinite(label) or not math.isfinite(consensus):
                raise ConsensusV4Error(f"nonfinite row at line {line_number}")
            rows.append(
                {
                    "station": station,
                    "event_local_date": raw["event_local_date"],
                    "decision_time_utc": raw["decision_time_utc"],
                    "label_available_at_utc": raw["label_available_at_utc"],
                    "label_max_temp_f": label,
                    "consensus_remaining_max_f": consensus,
                    "band": local_band(
                        raw["decision_time_utc"], station_config["timezone"]
                    ),
                }
            )
    keys = [
        (row["event_local_date"], row["decision_time_utc"]) for row in rows
    ]
    if not rows or len(keys) != len(set(keys)) or keys != sorted(keys):
        raise ConsensusV4Error(f"{station} training rows are empty, duplicate, or unsorted")
    return rows


def build_folds(dates: list[str], config: dict[str, Any], fold_count: int) -> list[dict[str, Any]]:
    policy = config["walk_forward"]
    initial = int(policy["initial_train_dates"])
    calibration = int(policy["calibration_dates"])
    embargo = int(policy["label_embargo_dates"])
    test_size = int(policy["test_dates_per_fold"])
    folds = []
    for index in range(fold_count):
        train_end = initial + index * test_size
        calibration_end = train_end + calibration
        test_start = calibration_end + embargo
        test_end = test_start + test_size
        if test_end > len(dates):
            raise ConsensusV4Error("walk-forward policy exceeds represented dates")
        folds.append(
            {
                "fold_id": index + 1,
                "train_dates": dates[:train_end],
                "calibration_dates": dates[train_end:calibration_end],
                "embargo_dates": dates[calibration_end:test_start],
                "test_dates": dates[test_start:test_end],
            }
        )
    return folds


def rows_for_dates(rows: list[dict[str, Any]], dates: list[str]) -> list[dict[str, Any]]:
    selected = set(dates)
    return [row for row in rows if row["event_local_date"] in selected]


def verify_label_availability(rows: list[dict[str, Any]], folds: list[dict[str, Any]]) -> None:
    availability: dict[str, set[str]] = defaultdict(set)
    decisions: dict[str, list[datetime]] = defaultdict(list)
    for row in rows:
        availability[row["event_local_date"]].add(row["label_available_at_utc"])
        decisions[row["event_local_date"]].append(parse_utc(row["decision_time_utc"]))
    if any(len(values) != 1 for values in availability.values()):
        raise ConsensusV4Error("within-date label availability mismatch")
    for fold in folds:
        first_test = min(
            decision for day in fold["test_dates"] for decision in decisions[day]
        )
        for day in [*fold["train_dates"], *fold["calibration_dates"]]:
            if parse_utc(next(iter(availability[day]))) > first_test:
                raise ConsensusV4Error("fold uses a label unavailable by test start")


def fit_band_bias(rows: list[dict[str, Any]]) -> dict[str, float]:
    by_date_band: dict[tuple[str, str], list[float]] = defaultdict(list)
    for row in rows:
        by_date_band[(row["event_local_date"], row["band"])].append(
            row["label_max_temp_f"] - row["consensus_remaining_max_f"]
        )
    by_band: dict[str, list[float]] = defaultdict(list)
    for (_, band), residuals in by_date_band.items():
        by_band[band].append(float(np.mean(residuals)))
    expected = {"early_05_10", "mid_10_15", "late_15_19"}
    if set(by_band) != expected:
        raise ConsensusV4Error("training data lacks a frozen local band")
    return {band: float(np.mean(by_band[band])) for band in sorted(by_band)}


def targets(rows: list[dict[str, Any]], thresholds: np.ndarray) -> np.ndarray:
    labels = np.asarray([row["label_max_temp_f"] for row in rows])
    return (labels[:, None] >= thresholds[None, :]).astype(float)


def locations(rows: list[dict[str, Any]], biases: dict[str, float] | None) -> np.ndarray:
    return np.asarray(
        [
            row["consensus_remaining_max_f"]
            + (0.0 if biases is None else biases[row["band"]])
            for row in rows
        ]
    )


def logistic_survival(
    location: np.ndarray, thresholds: np.ndarray, scale: float
) -> np.ndarray:
    logits = np.clip(
        (location[:, None] - thresholds[None, :]) / float(scale), -40.0, 40.0
    )
    return 1.0 / (1.0 + np.exp(-logits))


def deterministic_survival(
    location: np.ndarray, thresholds: np.ndarray
) -> np.ndarray:
    return (location[:, None] >= thresholds[None, :]).astype(float)


def crps_rows(y: np.ndarray, probabilities: np.ndarray) -> np.ndarray:
    return np.sum((probabilities - y) ** 2, axis=1)


def choose_scale(
    rows: list[dict[str, Any]],
    thresholds: np.ndarray,
    candidates: np.ndarray,
    biases: dict[str, float] | None,
) -> tuple[float, float]:
    y = targets(rows, thresholds)
    location = locations(rows, biases)
    scores = [
        float(np.mean(crps_rows(y, logistic_survival(location, thresholds, scale))))
        for scale in candidates
    ]
    best = min(range(len(candidates)), key=lambda index: (scores[index], candidates[index]))
    return float(candidates[best]), scores[best]


def interval_summary(
    probabilities: np.ndarray, labels: np.ndarray, thresholds: np.ndarray
) -> dict[str, float]:
    brackets = np.column_stack(
        [
            1.0 - probabilities[:, 0],
            probabilities[:, :-1] - probabilities[:, 1:],
            probabilities[:, -1],
        ]
    )
    support = np.asarray([thresholds[0] - 1, *thresholds[:-1], thresholds[-1]])
    cumulative = np.cumsum(brackets, axis=1)
    result = {}
    for name, lower_probability, upper_probability in (
        ("50", 0.25, 0.75),
        ("90", 0.05, 0.95),
    ):
        lower = support[np.argmax(cumulative >= lower_probability, axis=1)]
        upper = support[np.argmax(cumulative >= upper_probability, axis=1)]
        result[f"interval_{name}_coverage"] = float(
            np.mean((labels >= lower) & (labels <= upper))
        )
        result[f"interval_{name}_mean_width_f"] = float(np.mean(upper - lower))
    return result


def bootstrap_ci(values: list[float], seed: int, resamples: int) -> list[float]:
    array = np.asarray(values)
    rng = np.random.default_rng(seed)
    indices = rng.integers(0, len(array), size=(resamples, len(array)))
    return [
        float(value) for value in np.quantile(np.mean(array[indices], axis=1), [0.025, 0.975])
    ]


def encode(values: np.ndarray) -> str:
    return "|".join(f"{float(value):.10f}" for value in values)


def write_predictions(path: Path, rows: list[dict[str, Any]]) -> None:
    fields = [
        "station",
        "fold_id",
        "event_local_date",
        "decision_time_utc",
        "local_band",
        "label_max_temp_f",
        "consensus_location_f",
        "adjusted_location_f",
        "unadjusted_scale_f",
        "adjusted_scale_f",
        "target_survival",
        "deterministic_consensus_survival",
        "unadjusted_probabilistic_survival",
        "adjusted_probabilistic_survival",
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


def station_summary(
    station: str,
    daily: list[dict[str, Any]],
    predictions: list[dict[str, Any]],
    config: dict[str, Any],
) -> dict[str, Any]:
    weights = np.asarray([row["decision_count"] for row in daily])

    def weighted(key: str) -> float:
        return float(np.average([row[key] for row in daily], weights=weights))

    comparisons = {}
    for name in ("adjusted_minus_deterministic", "adjusted_minus_unadjusted"):
        values = [float(row[f"{name}_crps_degf"]) for row in daily]
        comparisons[name] = {
            "mean_date_crps_degf": float(np.mean(values)),
            "date_bootstrap_95pct_ci": bootstrap_ci(
                values,
                int(config["bootstrap"]["seed"])
                + int(hashlib.sha256(f"{station}:{name}".encode()).hexdigest()[:8], 16),
                int(config["bootstrap"]["resamples"]),
            ),
        }
    labels = np.asarray([float(row["label_max_temp_f"]) for row in predictions])
    thresholds = threshold_grid(config)
    adjusted = np.vstack(
        [
            np.asarray([float(value) for value in row["adjusted_probabilistic_survival"].split("|")])
            for row in predictions
        ]
    )
    unadjusted = np.vstack(
        [
            np.asarray([float(value) for value in row["unadjusted_probabilistic_survival"].split("|")])
            for row in predictions
        ]
    )
    return {
        "held_out_dates": len(daily),
        "held_out_decisions": len(predictions),
        "crps_degf": {
            "deterministic_consensus": weighted("deterministic_consensus_crps_degf"),
            "unadjusted_probabilistic": weighted("unadjusted_probabilistic_crps_degf"),
            "adjusted_probabilistic": weighted("adjusted_probabilistic_crps_degf"),
        },
        "comparisons": comparisons,
        "intervals": {
            "unadjusted_probabilistic": interval_summary(unadjusted, labels, thresholds),
            "adjusted_probabilistic": interval_summary(adjusted, labels, thresholds),
        },
    }


def run(config: dict[str, Any], output_directory: Path) -> dict[str, Any]:
    thresholds = threshold_grid(config)
    candidates = scale_grid(config)
    all_predictions: list[dict[str, Any]] = []
    all_folds: list[dict[str, Any]] = []
    daily_by_station: dict[str, list[dict[str, Any]]] = {}
    summaries = {}

    for station in config["stations"]:
        rows = load_rows(config, station)
        dates = sorted({row["event_local_date"] for row in rows})
        folds = build_folds(
            dates, config, int(config["stations"][station]["fold_count"])
        )
        verify_label_availability(rows, folds)
        station_predictions: list[dict[str, Any]] = []
        station_daily: list[dict[str, Any]] = []
        for fold in folds:
            train = rows_for_dates(rows, fold["train_dates"])
            calibration = rows_for_dates(rows, fold["calibration_dates"])
            test = rows_for_dates(rows, fold["test_dates"])
            biases = fit_band_bias(train)
            unadjusted_scale, unadjusted_calibration_crps = choose_scale(
                calibration, thresholds, candidates, None
            )
            adjusted_scale, adjusted_calibration_crps = choose_scale(
                calibration, thresholds, candidates, biases
            )
            test_targets = targets(test, thresholds)
            base_location = locations(test, None)
            adjusted_location = locations(test, biases)
            deterministic = deterministic_survival(base_location, thresholds)
            unadjusted = logistic_survival(base_location, thresholds, unadjusted_scale)
            adjusted = logistic_survival(adjusted_location, thresholds, adjusted_scale)
            for values in (deterministic, unadjusted, adjusted):
                if np.any(np.diff(values, axis=1) > 1e-12):
                    raise ConsensusV4Error("nonmonotone survival probabilities")
            for index, row in enumerate(test):
                station_predictions.append(
                    {
                        "station": station,
                        "fold_id": fold["fold_id"],
                        "event_local_date": row["event_local_date"],
                        "decision_time_utc": row["decision_time_utc"],
                        "local_band": row["band"],
                        "label_max_temp_f": f"{row['label_max_temp_f']:.1f}",
                        "consensus_location_f": f"{base_location[index]:.10f}",
                        "adjusted_location_f": f"{adjusted_location[index]:.10f}",
                        "unadjusted_scale_f": f"{unadjusted_scale:.2f}",
                        "adjusted_scale_f": f"{adjusted_scale:.2f}",
                        "target_survival": encode(test_targets[index]),
                        "deterministic_consensus_survival": encode(
                            deterministic[index]
                        ),
                        "unadjusted_probabilistic_survival": encode(
                            unadjusted[index]
                        ),
                        "adjusted_probabilistic_survival": encode(adjusted[index]),
                    }
                )
            for event_date in fold["test_dates"]:
                indices = [
                    index
                    for index, row in enumerate(test)
                    if row["event_local_date"] == event_date
                ]
                target = test_targets[indices]
                result = {
                    "station": station,
                    "fold_id": fold["fold_id"],
                    "event_local_date": event_date,
                    "decision_count": len(indices),
                    "deterministic_consensus_crps_degf": float(
                        np.mean(crps_rows(target, deterministic[indices]))
                    ),
                    "unadjusted_probabilistic_crps_degf": float(
                        np.mean(crps_rows(target, unadjusted[indices]))
                    ),
                    "adjusted_probabilistic_crps_degf": float(
                        np.mean(crps_rows(target, adjusted[indices]))
                    ),
                }
                result["adjusted_minus_deterministic_crps_degf"] = (
                    result["adjusted_probabilistic_crps_degf"]
                    - result["deterministic_consensus_crps_degf"]
                )
                result["adjusted_minus_unadjusted_crps_degf"] = (
                    result["adjusted_probabilistic_crps_degf"]
                    - result["unadjusted_probabilistic_crps_degf"]
                )
                station_daily.append(result)
            all_folds.append(
                {
                    **fold,
                    "station": station,
                    "train_rows": len(train),
                    "calibration_rows": len(calibration),
                    "test_rows": len(test),
                    "training_date_weighted_band_bias_f": biases,
                    "unadjusted_scale_f": unadjusted_scale,
                    "adjusted_scale_f": adjusted_scale,
                    "unadjusted_calibration_crps_degf": unadjusted_calibration_crps,
                    "adjusted_calibration_crps_degf": adjusted_calibration_crps,
                }
            )
        daily_by_station[station] = station_daily
        summaries[station] = station_summary(
            station, station_daily, station_predictions, config
        )
        all_predictions.extend(station_predictions)

    comparisons = {}
    rng = np.random.default_rng(int(config["bootstrap"]["seed"]))
    resamples = int(config["bootstrap"]["resamples"])
    for name in ("adjusted_minus_deterministic", "adjusted_minus_unadjusted"):
        arrays = [
            np.asarray([row[f"{name}_crps_degf"] for row in daily_by_station[station]])
            for station in config["stations"]
        ]
        means = [float(np.mean(array)) for array in arrays]
        draws = np.empty(resamples)
        for index in range(resamples):
            draws[index] = float(
                np.mean(
                    [
                        np.mean(array[rng.integers(0, len(array), size=len(array))])
                        for array in arrays
                    ]
                )
            )
        comparisons[name] = {
            "equal_station_mean_date_crps_degf": float(np.mean(means)),
            "station_stratified_bootstrap_95pct_ci": [
                float(value) for value in np.quantile(draws, [0.025, 0.975])
            ],
        }

    pooled_pass = all(
        comparison["station_stratified_bootstrap_95pct_ci"][1] < 0
        for comparison in comparisons.values()
    )
    no_station_clearly_degraded = all(
        station_summary["comparisons"][name]["date_bootstrap_95pct_ci"][0] <= 0
        for station_summary in summaries.values()
        for name in comparisons
    )
    gate_labels = config.get(
        "gate_labels",
        {
            "pass": "PASS_V4_DEVELOPMENT_ADVANCE_TO_RESERVED_STATIONS",
            "fail": "NO_GO_V4_DEVELOPMENT_GATE",
        },
    )
    verdict = (
        str(gate_labels["pass"])
        if pooled_pass and no_station_clearly_degraded
        else str(gate_labels["fail"])
    )
    metrics = {
        "schema_version": 1,
        "verdict": verdict,
        "comparisons": comparisons,
        "stations": summaries,
        "daily": [
            row for station in config["stations"] for row in daily_by_station[station]
        ],
        "gate_checks": {
            "both_pooled_upper_ci_below_zero": pooled_pass,
            "no_station_clearly_degraded": no_station_clearly_degraded,
        },
    }

    output_directory.mkdir(parents=True, exist_ok=True)
    outputs = config["outputs"]
    prediction_path = output_directory / outputs["predictions"]
    folds_path = output_directory / outputs["folds"]
    metrics_path = output_directory / outputs["metrics"]
    manifest_path = output_directory / outputs["manifest"]
    write_predictions(prediction_path, all_predictions)
    folds_path.write_bytes(canonical_json_bytes(all_folds))
    metrics_path.write_bytes(canonical_json_bytes(metrics))
    manifest = {
        "schema_version": 1,
        "model_id": config["model_id"],
        "verdict": verdict,
        "claim_scope": str(
            config.get(
                "claim_scope", "four_station_development_weather_distribution_only"
            )
        ),
        "config_canonical_sha256": hashlib.sha256(
            canonical_json_bytes(config)
        ).hexdigest(),
        "program_sha256": file_sha256(Path(__file__)),
        "station_count": len(config["stations"]),
        "held_out_station_dates": len(metrics["daily"]),
        "held_out_decisions": len(all_predictions),
        "thresholds_f": thresholds.tolist(),
        "primary_comparisons": comparisons,
        "artifacts": {
            "predictions": {
                "path": prediction_path.name,
                "bytes": prediction_path.stat().st_size,
                "sha256": file_sha256(prediction_path),
            },
            "folds": {
                "path": folds_path.name,
                "bytes": folds_path.stat().st_size,
                "sha256": file_sha256(folds_path),
            },
            "metrics": {
                "path": metrics_path.name,
                "bytes": metrics_path.stat().st_size,
                "sha256": file_sha256(metrics_path),
            },
        },
        "scope_guardrails": config["scope_guardrails"],
    }
    manifest_path.write_bytes(canonical_json_bytes(manifest))
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output-directory", type=Path)
    args = parser.parse_args()
    try:
        config = json.loads(args.config.read_text(encoding="utf-8"))
        output = args.output_directory or resolve(config["outputs"]["directory"])
        manifest = run(config, output)
    except (OSError, KeyError, ValueError, json.JSONDecodeError, ConsensusV4Error) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(manifest["verdict"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
