"""Independently reconstruct a consensus-centered V4 station cohort."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs/intraday_probability_model_v4_consensus_development.json"


class ConsensusV4ValidationError(RuntimeError):
    """Raised when V4 cannot be reconstructed from locked inputs."""


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def canonical(value: Any) -> bytes:
    return (
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        + "\n"
    ).encode("ascii")


def resolve(value: str) -> Path:
    path = Path(value)
    return path.resolve() if path.is_absolute() else (ROOT / path).resolve()


def utc(value: str) -> datetime:
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ConsensusV4ValidationError("naive timestamp")
    return result


def band(value: str, timezone_name: str) -> str:
    hour = utc(value).astimezone(ZoneInfo(timezone_name)).hour
    if 5 <= hour < 10:
        return "early_05_10"
    if 10 <= hour < 15:
        return "mid_10_15"
    if 15 <= hour < 20:
        return "late_15_19"
    raise ConsensusV4ValidationError("decision is outside local band surface")


def load_view(config: dict[str, Any], station: str) -> list[dict[str, Any]]:
    station_config = config["stations"][station]
    contract = station_config["training_view"]
    path = resolve(contract["path"])
    if path.stat().st_size != contract["bytes"] or digest(path) != contract["sha256"]:
        raise ConsensusV4ValidationError(f"{station} view identity mismatch")
    for prefix in ("manifest", "validation"):
        source = resolve(contract[f"{prefix}_path"])
        if digest(source) != contract[f"{prefix}_sha256"]:
            raise ConsensusV4ValidationError(f"{station} {prefix} identity mismatch")
        if json.loads(source.read_text(encoding="utf-8")).get("verdict") != "PASS":
            raise ConsensusV4ValidationError(f"{station} {prefix} is not PASS")
    rows = []
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        for source in csv.DictReader(handle):
            if source["station"] != station:
                raise ConsensusV4ValidationError("station substitution")
            rows.append(
                {
                    "date": source["event_local_date"],
                    "time": source["decision_time_utc"],
                    "available": source["label_available_at_utc"],
                    "label": float(source["label_max_temp_f"]),
                    "consensus": float(source["consensus_remaining_max_f"]),
                    "band": band(source["decision_time_utc"], station_config["timezone"]),
                }
            )
    keys = [(row["date"], row["time"]) for row in rows]
    if not rows or keys != sorted(keys) or len(keys) != len(set(keys)):
        raise ConsensusV4ValidationError("invalid training-view key surface")
    return rows


def expected_folds(
    dates: list[str], policy: dict[str, Any], count: int
) -> list[dict[str, Any]]:
    initial = int(policy["initial_train_dates"])
    calibration = int(policy["calibration_dates"])
    embargo = int(policy["label_embargo_dates"])
    test = int(policy["test_dates_per_fold"])
    result = []
    for index in range(count):
        train_end = initial + index * test
        calibration_end = train_end + calibration
        test_start = calibration_end + embargo
        test_end = test_start + test
        if test_end > len(dates):
            raise ConsensusV4ValidationError("fold exceeds view dates")
        result.append(
            {
                "fold_id": index + 1,
                "train_dates": dates[:train_end],
                "calibration_dates": dates[train_end:calibration_end],
                "embargo_dates": dates[calibration_end:test_start],
                "test_dates": dates[test_start:test_end],
            }
        )
    return result


def select(rows: list[dict[str, Any]], dates: list[str]) -> list[dict[str, Any]]:
    accepted = set(dates)
    return [row for row in rows if row["date"] in accepted]


def reconstruct_bias(rows: list[dict[str, Any]]) -> dict[str, float]:
    date_band: dict[tuple[str, str], list[float]] = defaultdict(list)
    for row in rows:
        date_band[(row["date"], row["band"])].append(
            row["label"] - row["consensus"]
        )
    grouped: dict[str, list[float]] = defaultdict(list)
    for (_, name), values in date_band.items():
        grouped[name].append(float(np.mean(values)))
    return {name: float(np.mean(values)) for name, values in sorted(grouped.items())}


def grid(config: dict[str, Any]) -> np.ndarray:
    policy = config["threshold_grid"]
    return np.arange(float(policy["start_f"]), float(policy["end_f"]) + 1.0)


def candidate_scales(config: dict[str, Any]) -> np.ndarray:
    policy = config["scale_search"]
    return np.arange(
        float(policy["minimum_degf"]),
        float(policy["maximum_degf"]) + float(policy["step_degf"]) / 2,
        float(policy["step_degf"]),
    )


def target(rows: list[dict[str, Any]], thresholds: np.ndarray) -> np.ndarray:
    values = np.asarray([row["label"] for row in rows])
    return (values[:, None] >= thresholds[None, :]).astype(float)


def location(rows: list[dict[str, Any]], biases: dict[str, float] | None) -> np.ndarray:
    return np.asarray(
        [
            row["consensus"] + (0.0 if biases is None else biases[row["band"]])
            for row in rows
        ]
    )


def soft(location_values: np.ndarray, thresholds: np.ndarray, scale: float) -> np.ndarray:
    logits = np.clip(
        (location_values[:, None] - thresholds[None, :]) / scale, -40.0, 40.0
    )
    return 1.0 / (1.0 + np.exp(-logits))


def point(location_values: np.ndarray, thresholds: np.ndarray) -> np.ndarray:
    return (location_values[:, None] >= thresholds[None, :]).astype(float)


def row_crps(y: np.ndarray, probabilities: np.ndarray) -> np.ndarray:
    return np.sum((probabilities - y) ** 2, axis=1)


def best_scale(
    rows: list[dict[str, Any]],
    thresholds: np.ndarray,
    scales: np.ndarray,
    biases: dict[str, float] | None,
) -> tuple[float, float]:
    y = target(rows, thresholds)
    locations = location(rows, biases)
    scores = [float(np.mean(row_crps(y, soft(locations, thresholds, value)))) for value in scales]
    index = min(range(len(scales)), key=lambda item: (scores[item], scales[item]))
    return float(scales[index]), scores[index]


def vector(value: str, size: int) -> np.ndarray:
    result = np.asarray([float(item) for item in value.split("|")])
    if len(result) != size:
        raise ConsensusV4ValidationError("prediction vector length mismatch")
    return result


def close(actual: Any, expected: Any, name: str, tolerance: float = 1e-12) -> None:
    if not math.isclose(float(actual), float(expected), rel_tol=tolerance, abs_tol=tolerance):
        raise ConsensusV4ValidationError(f"{name} mismatch")


def bootstrap(values: list[float], seed: int, resamples: int) -> list[float]:
    array = np.asarray(values)
    rng = np.random.default_rng(seed)
    choices = rng.integers(0, len(array), size=(resamples, len(array)))
    return [float(item) for item in np.quantile(np.mean(array[choices], axis=1), [0.025, 0.975])]


def validate(config: dict[str, Any], directory: Path) -> dict[str, Any]:
    outputs = config["outputs"]
    manifest_path = directory / outputs["manifest"]
    folds_path = directory / outputs["folds"]
    metrics_path = directory / outputs["metrics"]
    predictions_path = directory / outputs["predictions"]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    folds = json.loads(folds_path.read_text(encoding="utf-8"))
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    trainer = ROOT / "scripts/research/train_intraday_probability_model_v4_consensus.py"
    if manifest["program_sha256"] != digest(trainer):
        raise ConsensusV4ValidationError("trainer identity mismatch")
    if manifest["config_canonical_sha256"] != hashlib.sha256(canonical(config)).hexdigest():
        raise ConsensusV4ValidationError("config identity mismatch")
    expected_claim_scope = str(
        config.get("claim_scope", "four_station_development_weather_distribution_only")
    )
    if manifest.get("model_id") != config["model_id"]:
        raise ConsensusV4ValidationError("model identity mismatch")
    if manifest.get("claim_scope") != expected_claim_scope:
        raise ConsensusV4ValidationError("claim scope mismatch")
    if manifest.get("station_count") != len(config["stations"]):
        raise ConsensusV4ValidationError("station count mismatch")
    for name, path in (
        ("predictions", predictions_path),
        ("folds", folds_path),
        ("metrics", metrics_path),
    ):
        contract = manifest["artifacts"][name]
        if path.stat().st_size != contract["bytes"] or digest(path) != contract["sha256"]:
            raise ConsensusV4ValidationError(f"{name} artifact identity mismatch")

    with gzip.open(predictions_path, "rt", encoding="utf-8", newline="") as handle:
        predictions = list(csv.DictReader(handle))
    prediction_map = {
        (row["station"], row["event_local_date"], row["decision_time_utc"]): row
        for row in predictions
    }
    if len(prediction_map) != len(predictions):
        raise ConsensusV4ValidationError("duplicate prediction key")

    thresholds = grid(config)
    scales = candidate_scales(config)
    stored_fold_map = {(fold["station"], fold["fold_id"]): fold for fold in folds}
    expected_prediction_keys = set()
    rebuilt_daily: list[dict[str, Any]] = []
    daily_by_station: dict[str, list[dict[str, Any]]] = {}
    for station, station_config in config["stations"].items():
        rows = load_view(config, station)
        dates = sorted({row["date"] for row in rows})
        station_folds = expected_folds(
            dates, config["walk_forward"], int(station_config["fold_count"])
        )
        station_daily = []
        for fold in station_folds:
            stored = stored_fold_map.get((station, fold["fold_id"]))
            if stored is None:
                raise ConsensusV4ValidationError("missing fold manifest")
            for key in (
                "train_dates",
                "calibration_dates",
                "embargo_dates",
                "test_dates",
            ):
                if stored[key] != fold[key]:
                    raise ConsensusV4ValidationError(f"{station} fold {key} mismatch")
            train = select(rows, fold["train_dates"])
            calibration = select(rows, fold["calibration_dates"])
            test_rows = select(rows, fold["test_dates"])
            biases = reconstruct_bias(train)
            for name, value in biases.items():
                close(stored["training_date_weighted_band_bias_f"][name], value, "bias")
            unadjusted_scale, unadjusted_calibration_crps = best_scale(
                calibration, thresholds, scales, None
            )
            adjusted_scale, adjusted_calibration_crps = best_scale(
                calibration, thresholds, scales, biases
            )
            close(stored["unadjusted_scale_f"], unadjusted_scale, "unadjusted scale")
            close(stored["adjusted_scale_f"], adjusted_scale, "adjusted scale")
            close(
                stored["unadjusted_calibration_crps_degf"],
                unadjusted_calibration_crps,
                "unadjusted calibration CRPS",
            )
            close(
                stored["adjusted_calibration_crps_degf"],
                adjusted_calibration_crps,
                "adjusted calibration CRPS",
            )
            y = target(test_rows, thresholds)
            base_location = location(test_rows, None)
            adjusted_location = location(test_rows, biases)
            deterministic = point(base_location, thresholds)
            unadjusted = soft(base_location, thresholds, unadjusted_scale)
            adjusted = soft(adjusted_location, thresholds, adjusted_scale)
            for index, source in enumerate(test_rows):
                key = (station, source["date"], source["time"])
                expected_prediction_keys.add(key)
                actual = prediction_map.get(key)
                if actual is None or int(actual["fold_id"]) != fold["fold_id"]:
                    raise ConsensusV4ValidationError("missing or wrong-fold prediction")
                if actual["local_band"] != source["band"]:
                    raise ConsensusV4ValidationError("prediction band mismatch")
                close(actual["label_max_temp_f"], source["label"], "label")
                close(actual["consensus_location_f"], base_location[index], "location", 1e-10)
                close(actual["adjusted_location_f"], adjusted_location[index], "adjusted location", 1e-10)
                close(actual["unadjusted_scale_f"], unadjusted_scale, "scale")
                close(actual["adjusted_scale_f"], adjusted_scale, "scale")
                for field, expected in (
                    ("target_survival", y[index]),
                    ("deterministic_consensus_survival", deterministic[index]),
                    ("unadjusted_probabilistic_survival", unadjusted[index]),
                    ("adjusted_probabilistic_survival", adjusted[index]),
                ):
                    observed = vector(actual[field], len(thresholds))
                    if not np.allclose(observed, expected, rtol=1e-10, atol=1e-10):
                        raise ConsensusV4ValidationError(f"{field} mismatch")
            for event_date in fold["test_dates"]:
                indices = [
                    index for index, source in enumerate(test_rows) if source["date"] == event_date
                ]
                selected_y = y[indices]
                result = {
                    "station": station,
                    "fold_id": fold["fold_id"],
                    "event_local_date": event_date,
                    "decision_count": len(indices),
                    "deterministic_consensus_crps_degf": float(
                        np.mean(row_crps(selected_y, deterministic[indices]))
                    ),
                    "unadjusted_probabilistic_crps_degf": float(
                        np.mean(row_crps(selected_y, unadjusted[indices]))
                    ),
                    "adjusted_probabilistic_crps_degf": float(
                        np.mean(row_crps(selected_y, adjusted[indices]))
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
                rebuilt_daily.append(result)
        daily_by_station[station] = station_daily

    if expected_prediction_keys != set(prediction_map):
        raise ConsensusV4ValidationError("prediction key surface mismatch")
    if len(rebuilt_daily) != len(metrics["daily"]):
        raise ConsensusV4ValidationError("daily metric count mismatch")
    for expected, actual in zip(rebuilt_daily, metrics["daily"], strict=True):
        for key, value in expected.items():
            if isinstance(value, (str, int)):
                if actual[key] != value:
                    raise ConsensusV4ValidationError(f"daily {key} mismatch")
            else:
                close(actual[key], value, f"daily {key}")

    for station, daily in daily_by_station.items():
        stored_summary = metrics["stations"][station]
        weights = np.asarray([row["decision_count"] for row in daily])
        for label, key in (
            ("deterministic_consensus", "deterministic_consensus_crps_degf"),
            ("unadjusted_probabilistic", "unadjusted_probabilistic_crps_degf"),
            ("adjusted_probabilistic", "adjusted_probabilistic_crps_degf"),
        ):
            expected = float(np.average([row[key] for row in daily], weights=weights))
            close(stored_summary["crps_degf"][label], expected, "station CRPS")
        for name in ("adjusted_minus_deterministic", "adjusted_minus_unadjusted"):
            values = [row[f"{name}_crps_degf"] for row in daily]
            stored_comparison = stored_summary["comparisons"][name]
            close(stored_comparison["mean_date_crps_degf"], np.mean(values), "station mean")
            expected_interval = bootstrap(
                values,
                int(config["bootstrap"]["seed"])
                + int(hashlib.sha256(f"{station}:{name}".encode()).hexdigest()[:8], 16),
                int(config["bootstrap"]["resamples"]),
            )
            for actual, expected in zip(
                stored_comparison["date_bootstrap_95pct_ci"], expected_interval, strict=True
            ):
                close(actual, expected, "station interval")

    rng = np.random.default_rng(int(config["bootstrap"]["seed"]))
    pooled_pass = True
    for name in ("adjusted_minus_deterministic", "adjusted_minus_unadjusted"):
        arrays = [
            np.asarray([row[f"{name}_crps_degf"] for row in daily_by_station[station]])
            for station in config["stations"]
        ]
        means = [float(np.mean(array)) for array in arrays]
        draws = np.empty(int(config["bootstrap"]["resamples"]))
        for index in range(len(draws)):
            draws[index] = float(
                np.mean(
                    [
                        np.mean(array[rng.integers(0, len(array), size=len(array))])
                        for array in arrays
                    ]
                )
            )
        expected_interval = [float(item) for item in np.quantile(draws, [0.025, 0.975])]
        stored = metrics["comparisons"][name]
        close(stored["equal_station_mean_date_crps_degf"], np.mean(means), "pooled mean")
        for actual, expected in zip(
            stored["station_stratified_bootstrap_95pct_ci"], expected_interval, strict=True
        ):
            close(actual, expected, "pooled interval")
        pooled_pass = pooled_pass and expected_interval[1] < 0

    no_station_degraded = all(
        metrics["stations"][station]["comparisons"][name]["date_bootstrap_95pct_ci"][0]
        <= 0
        for station in config["stations"]
        for name in ("adjusted_minus_deterministic", "adjusted_minus_unadjusted")
    )
    gate_labels = config.get(
        "gate_labels",
        {
            "pass": "PASS_V4_DEVELOPMENT_ADVANCE_TO_RESERVED_STATIONS",
            "fail": "NO_GO_V4_DEVELOPMENT_GATE",
        },
    )
    expected_verdict = (
        str(gate_labels["pass"])
        if pooled_pass and no_station_degraded
        else str(gate_labels["fail"])
    )
    if metrics["verdict"] != expected_verdict or manifest["verdict"] != expected_verdict:
        raise ConsensusV4ValidationError("verdict mismatch")
    return {
        "schema_version": 1,
        "validation_id": str(
            config.get(
                "validation_id",
                "intraday_probability_model_v4_consensus_validation_v1",
            )
        ),
        "verdict": "PASS",
        "model_verdict": expected_verdict,
        "reconstructed_station_count": len(config["stations"]),
        "reconstructed_station_dates": len(rebuilt_daily),
        "reconstructed_prediction_rows": len(predictions),
        "reconstructed_probability_count_per_model": len(predictions) * len(thresholds),
        "trainer_sha256": digest(trainer),
        "validator_sha256": digest(Path(__file__)),
        "predictions_sha256": digest(predictions_path),
        "checks": [
            "exact config, trainer, input, and artifact identities",
            "date-ordered walk-forward partitions and label availability",
            "training-only date-weighted local-band biases",
            "calibration-only exhaustive scale selection and tie-break",
            "every target, location, scale, and survival vector",
            "every daily, station, bootstrap, pooled, and verdict calculation",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output-directory", type=Path)
    parser.add_argument("--result", type=Path)
    args = parser.parse_args()
    try:
        config = json.loads(args.config.read_text(encoding="utf-8"))
        directory = args.output_directory or resolve(config["outputs"]["directory"])
        result = validate(config, directory)
        result_path = args.result or directory / "validation_result.json"
        result_path.write_bytes(canonical(result))
    except (
        OSError,
        KeyError,
        ValueError,
        json.JSONDecodeError,
        ConsensusV4ValidationError,
    ) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(
        f"PASS: reconstructed {result['reconstructed_prediction_rows']:,} rows and "
        f"{result['reconstructed_probability_count_per_model']:,} probabilities per model"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
