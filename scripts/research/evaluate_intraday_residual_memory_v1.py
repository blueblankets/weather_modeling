"""Evaluate one frozen causal memory feature on the existing C1+B OOF panel."""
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
from datetime import timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "reports/research/intraday_residual_memory_v1/config.json"
OUTPUT_ROOT = ROOT / "reports/research/intraday_residual_memory_v1"


class ResidualMemoryError(RuntimeError):
    """Raised when a frozen data, causal, fold, or scoring contract fails."""


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            value.update(chunk)
    return value.hexdigest()


def resolve(value: str | Path) -> Path:
    path = Path(value)
    return path.resolve() if path.is_absolute() else (ROOT / path).resolve()


def verify(path: Path, spec: dict[str, Any]) -> None:
    if not path.is_file():
        raise ResidualMemoryError(f"missing frozen input: {path}")
    if path.stat().st_size != int(spec["bytes"]):
        raise ResidualMemoryError(f"byte-count mismatch: {path}")
    if digest(path) != spec["sha256"]:
        raise ResidualMemoryError(f"sha256 mismatch: {path}")


def load_module(path: Path, name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ResidualMemoryError(f"cannot load frozen module: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def key_of(row: dict[str, Any]) -> tuple[str, str, str]:
    return (row["station"], row["date"], row["time"])


def utc_time(value: str, v5: Any) -> Any:
    return v5.parse_utc(value).astimezone(timezone.utc)


def load_parent_predictions(path: Path) -> dict[tuple[str, int, str, str], dict[str, str]]:
    result: dict[tuple[str, int, str, str], dict[str, str]] = {}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        required = {
            "station", "fold_id", "event_local_date", "decision_time_utc",
            "local_time", "label_max_temp_f", "candidate_location_f",
            "candidate_scale_f", "candidate_crps_degf", "candidate_abs_error_degf",
        }
        if not required.issubset(reader.fieldnames or []):
            raise ResidualMemoryError("frozen B OOF prediction schema changed")
        for row in reader:
            key = (
                row["station"], int(row["fold_id"]),
                row["event_local_date"], row["decision_time_utc"],
            )
            if key in result:
                raise ResidualMemoryError(f"duplicate frozen B OOF key: {key}")
            result[key] = row
    return result


def load_frozen_b_artifacts(config: dict[str, Any]) -> tuple[dict[str, Any], dict[tuple[str, int, str, str], dict[str, str]], dict[tuple[str, int], dict[str, Any]]]:
    manifest_spec = config["inputs"]["b_oof_manifest"]
    manifest_path = resolve(manifest_spec["path"])
    verify(manifest_path, manifest_spec)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("status") != "SCORED_FROZEN_COMPARISON" or manifest.get("family") != "B":
        raise ResidualMemoryError("frozen B scored manifest status/family changed")
    output: dict[str, Path] = {}
    for name in ("predictions", "folds"):
        source_spec = config["inputs"][f"b_oof_{name}"]
        recorded = manifest["artifacts"][name]
        if int(recorded["bytes"]) != int(source_spec["bytes"]):
            raise ResidualMemoryError(f"B manifest byte count differs for {name}")
        if recorded["sha256"] != source_spec["sha256"]:
            raise ResidualMemoryError(f"B manifest digest differs for {name}")
        if resolve(recorded["path"]) != resolve(source_spec["path"]):
            raise ResidualMemoryError(f"B manifest path differs for {name}")
        path = resolve(source_spec["path"])
        verify(path, source_spec)
        output[name] = path
    predictions = load_parent_predictions(output["predictions"])
    folds_rows = json.loads(output["folds"].read_text(encoding="utf-8"))
    folds: dict[tuple[str, int], dict[str, Any]] = {}
    for fold in folds_rows:
        key = (fold["station"], int(fold["fold_id"]))
        if key in folds:
            raise ResidualMemoryError(f"duplicate frozen B fold: {key}")
        folds[key] = fold
    if len(predictions) != int(config["inputs"]["b_oof_predictions"]["rows"]):
        raise ResidualMemoryError("frozen B OOF row count changed")
    return manifest, predictions, folds


def construct_memory(
    side: dict[tuple[str, str, str], list[float]], v5: Any,
    lag_minutes: list[int], half_life: float,
) -> tuple[dict[tuple[str, str, str], list[float]], set[tuple[str, str, str]]]:
    values_by_instant: dict[tuple[str, str, Any], list[float]] = {}
    parsed: dict[tuple[str, str, str], Any] = {}
    for key, values in side.items():
        station, event_date, stamp = key
        instant = utc_time(stamp, v5)
        if (station, event_date, instant) in values_by_instant:
            raise ResidualMemoryError("duplicate parsed B sidecar timestamp")
        values_by_instant[(station, event_date, instant)] = values
        parsed[key] = instant

    weights = np.asarray([2.0 ** (-float(lag) / half_life) for lag in lag_minutes])
    weights /= float(weights.sum())
    memory: dict[tuple[str, str, str], list[float]] = {}
    eligible: set[tuple[str, str, str]] = set()
    for key, instant in parsed.items():
        station, event_date, _ = key
        current = side[key]
        histories: list[list[float]] = []
        complete = math.isfinite(current[0]) and math.isfinite(current[2])
        for lag in lag_minutes:
            prior_key = (station, event_date, instant - timedelta(minutes=int(lag)))
            prior = values_by_instant.get(prior_key)
            if prior is None:
                complete = False
                histories.append([float("nan"), float("nan")])
                continue
            histories.append([prior[0], prior[2]])
            if not (math.isfinite(prior[0]) and math.isfinite(prior[2])):
                complete = False
        if complete:
            hrrr = np.asarray([row[0] for row in histories], dtype=float)
            gfs = np.asarray([row[1] for row in histories], dtype=float)
            features = [
                float(weights @ hrrr),
                float(weights @ hrrr) - current[0],
                float(weights @ gfs),
                float(weights @ gfs) - current[2],
            ]
            if not all(math.isfinite(value) for value in features):
                raise ResidualMemoryError("nonfinite memory feature on an eligible row")
            memory[key] = features
            eligible.add(key)
        else:
            memory[key] = [float("nan")] * 4
    return memory, eligible


def attach_features(
    rows: list[dict[str, Any]], side: dict[tuple[str, str, str], list[float]],
    memory: dict[tuple[str, str, str], list[float]], *, add_memory: bool,
) -> list[dict[str, Any]]:
    result = []
    for row in rows:
        key = key_of(row)
        if key not in side or key not in memory:
            raise ResidualMemoryError(f"missing frozen B sidecar key: {key}")
        features = list(row["features"]) + list(side[key])
        if len(features) != 29:
            raise ResidualMemoryError("C1+B feature width is not 29")
        if add_memory:
            features += list(memory[key])
            if len(features) != 33:
                raise ResidualMemoryError("C1+B+memory feature width is not 33")
        copied = dict(row)
        copied["features"] = features
        result.append(copied)
    return result


def build_context(config_path: Path) -> dict[str, Any]:
    config = json.loads(config_path.read_text(encoding="utf-8"))
    if config.get("status") != "PREDECLARED_NO_CANDIDATE_SCORING":
        raise ResidualMemoryError("protocol is not in frozen pre-scoring state")
    if config.get("collection_policy", {}).get("existing_data_only") is not True:
        raise ResidualMemoryError("existing-data-only policy changed")
    if any(config["collection_policy"].get(name) is not False for name in ("network_access", "downloads", "collectors", "market_prices_or_payouts")):
        raise ResidualMemoryError("collection/market-data guardrail changed")

    for name in (
        "stage1_panel_manifest", "feature_family_config", "feature_family_scorer",
        "b_sidecar_manifest", "b_sidecar", "b_oof_manifest", "b_oof_predictions",
        "b_oof_folds",
    ):
        spec = config["inputs"][name]
        verify(resolve(spec["path"]), spec)

    family_config_path = resolve(config["inputs"]["feature_family_config"]["path"])
    family_config = json.loads(family_config_path.read_text(encoding="utf-8"))
    c1_artifact_root = Path(config["resolution"]["c1_baseline_artifact_root"]).resolve()
    family_config["parent"]["baseline_config_path"] = str(c1_artifact_root / family_config["parent"]["baseline_config_path"])
    for artifact in family_config["parent"]["artifacts"].values():
        artifact["path"] = str(c1_artifact_root / artifact["path"])
    family_script_path = resolve(config["inputs"]["feature_family_scorer"]["path"])
    family = load_module(family_script_path, "frozen_full_history_feature_family")
    base, baseline_config, _, c1_folds, _, by_station, side, _, _, _, feature_columns = family.prepare(family_config, "B")
    expected_columns = [
        "hrrr_obs_residual_f", "hrrr_obs_residual_innovation_f",
        "gfs_obs_residual_f", "gfs_obs_residual_innovation_f",
    ]
    if feature_columns != expected_columns:
        raise ResidualMemoryError("B feature order changed")
    if len(side) != 1_332_318:
        raise ResidualMemoryError("B sidecar physical key count changed")

    b_manifest, b_predictions, b_folds = load_frozen_b_artifacts(config)
    c1_fold_map: dict[tuple[str, int], dict[str, Any]] = {}
    expected_test_keys: set[tuple[str, int, str, str]] = set()
    for fold in c1_folds:
        fold_key = (fold["station"], int(fold["fold_id"]))
        if fold_key in c1_fold_map:
            raise ResidualMemoryError(f"duplicate C1 fold key: {fold_key}")
        c1_fold_map[fold_key] = fold
        station_rows = by_station[fold["station"]]
        test_rows = base.rows_for_dates(station_rows, fold["test_dates"])
        for row in test_rows:
            expected_test_keys.add((fold["station"], int(fold["fold_id"]), row["date"], row["time"]))
    if set(b_folds) != set(c1_fold_map):
        raise ResidualMemoryError("B fold identities differ from frozen C1 fold identities")
    if set(b_predictions) != expected_test_keys:
        raise ResidualMemoryError("frozen B OOF keys differ from canonical C1 test keys")
    for fold_key, fold in c1_fold_map.items():
        b_fold = b_folds[fold_key]
        station_rows = by_station[fold_key[0]]
        calibration = base.rows_for_dates(station_rows, fold["calibration_dates"])
        test = base.rows_for_dates(station_rows, fold["test_dates"])
        full = [row for row in station_rows if row["date"] < min(fold["calibration_dates"])]
        for name, count in (("full_training_rows", len(full)), ("calibration_rows", len(calibration)), ("test_rows", len(test))):
            if int(b_fold[name]) != count:
                raise ResidualMemoryError(f"B {name} differs from canonical fold: {fold_key}")
        scale = float(b_fold["candidate_scale_f"])
        for row in test:
            prediction = b_predictions[(fold_key[0], fold_key[1], row["date"], row["time"])]
            if not math.isclose(float(prediction["candidate_scale_f"]), scale, rel_tol=0.0, abs_tol=1e-12):
                raise ResidualMemoryError(f"B prediction scale differs from fold scale: {fold_key}")
            if not math.isclose(float(prediction["label_max_temp_f"]), float(row["label"]), rel_tol=0.0, abs_tol=1e-9):
                raise ResidualMemoryError(f"B prediction label differs from Stage-1 label: {fold_key}")

    memory, eligible = construct_memory(
        side, base.V5, list(map(int, config["design"]["lags_minutes"])),
        float(config["design"]["ewm_half_life_minutes"]),
    )
    fold_coverage = []
    station_eligible_dates: dict[str, set[str]] = defaultdict(set)
    local_coverage: dict[str, dict[str, int]] = defaultdict(lambda: {"total": 0, "eligible": 0})
    date_coverage: dict[tuple[str, str], dict[str, int]] = defaultdict(lambda: {"total": 0, "eligible": 0})
    eligible_test_keys: set[tuple[str, int, str, str]] = set()
    for fold_key, fold in c1_fold_map.items():
        station = fold_key[0]
        station_rows = by_station[station]
        full = [row for row in station_rows if row["date"] < min(fold["calibration_dates"])]
        calibration = base.rows_for_dates(station_rows, fold["calibration_dates"])
        test = base.rows_for_dates(station_rows, fold["test_dates"])
        full_eligible = [row for row in full if key_of(row) in eligible]
        calibration_eligible = [row for row in calibration if key_of(row) in eligible]
        test_eligible = [row for row in test if key_of(row) in eligible]
        fold_coverage.append({
            "station": station, "fold_id": fold_key[1],
            "full_training_rows": len(full), "calibration_rows": len(calibration), "test_rows": len(test),
            "eligible_full_training_rows": len(full_eligible),
            "eligible_full_training_dates": len({row["date"] for row in full_eligible}),
            "eligible_calibration_rows": len(calibration_eligible),
            "eligible_calibration_dates": len({row["date"] for row in calibration_eligible}),
            "eligible_test_rows": len(test_eligible),
            "eligible_test_dates": len({row["date"] for row in test_eligible}),
            "frozen_b_scale_f": float(b_folds[fold_key]["candidate_scale_f"]),
        })
        for row in test:
            pred_key = (station, fold_key[1], row["date"], row["time"])
            eligible_flag = key_of(row) in eligible
            if eligible_flag:
                eligible_test_keys.add(pred_key)
                station_eligible_dates[station].add(row["date"])
            local_time = b_predictions[pred_key]["local_time"]
            local_coverage[local_time]["total"] += 1
            local_coverage[local_time]["eligible"] += int(eligible_flag)
            counts = date_coverage[(station, row["date"])]
            counts["total"] += 1
            counts["eligible"] += int(eligible_flag)

    minimum = config["evaluation"]["minimum_coverage_gate"]
    per_station_counts = defaultdict(lambda: {"total": 0, "eligible": 0, "eligible_station_dates": 0})
    for prediction_key in expected_test_keys:
        station, _, date, stamp = prediction_key
        per_station_counts[station]["total"] += 1
        if (station, date, stamp) in eligible:
            per_station_counts[station]["eligible"] += 1
    for station, dates in station_eligible_dates.items():
        per_station_counts[station]["eligible_station_dates"] = len(dates)
    all_stations = sorted({key[0] for key in expected_test_keys})
    eligible_count = len(eligible_test_keys)
    coverage_pass = eligible_count >= int(minimum["eligible_test_decisions"])
    coverage_pass &= all(per_station_counts[station]["eligible_station_dates"] >= int(minimum["eligible_station_dates_per_station"]) for station in all_stations)
    fold_minimums = config["evaluation"].get("fit_minimums", {})
    for fold in fold_coverage:
        if fold["eligible_test_rows"] == 0:
            continue
        coverage_pass &= fold["eligible_full_training_rows"] >= int(fold_minimums.get("training_rows", 1))
        coverage_pass &= fold["eligible_full_training_dates"] >= int(fold_minimums.get("training_dates", 1))
        coverage_pass &= fold["eligible_calibration_rows"] >= int(fold_minimums.get("calibration_rows", 1))
        coverage_pass &= fold["eligible_calibration_dates"] >= int(fold_minimums.get("calibration_dates", 1))

    return {
        "config": config, "config_path": config_path, "config_sha256": digest(config_path),
        "input_hashes": {name: spec["sha256"] for name, spec in config["inputs"].items()},
        "family": family, "baseline_config": baseline_config, "base": base,
        "c1_folds": c1_folds, "c1_fold_map": c1_fold_map, "by_station": by_station,
        "side": side, "memory": memory, "eligible": eligible,
        "b_manifest": b_manifest, "b_predictions": b_predictions, "b_folds": b_folds,
        "expected_test_keys": expected_test_keys, "eligible_test_keys": eligible_test_keys,
        "fold_coverage": fold_coverage, "per_station_coverage": per_station_counts,
        "station_eligible_dates": station_eligible_dates, "local_coverage": local_coverage,
        "date_coverage": date_coverage, "coverage_pass": bool(coverage_pass),
        "eligible_test_rows": eligible_count,
    }


def preflight_result(context: dict[str, Any]) -> dict[str, Any]:
    config = context["config"]
    return {
        "schema_version": 1,
        "status": "PASS_SAMPLE_GATE_NO_MODEL_FIT" if context["coverage_pass"] else "STOP_SAMPLE_GATE_NO_MODEL_FIT",
        "candidate_scoring_performed": False,
        "config_sha256": context["config_sha256"],
        "scorer_sha256": digest(Path(__file__)),
        "input_hashes": context["input_hashes"],
        "parent_b_manifest_verdict": context["b_manifest"].get("verdict"),
        "parent_b_prediction_rows": len(context["b_predictions"]),
        "parent_b_fold_count": len(context["b_folds"]),
        "parent_test_key_parity": len(context["expected_test_keys"]) == len(context["b_predictions"]),
        "eligible_test_rows": context["eligible_test_rows"],
        "eligible_test_fraction": context["eligible_test_rows"] / len(context["expected_test_keys"]),
        "minimum_coverage_gate": config["evaluation"]["minimum_coverage_gate"],
        "fit_minimums": config["evaluation"].get("fit_minimums", {}),
        "by_station": {station: dict(values) for station, values in sorted(context["per_station_coverage"].items())},
        "fold_coverage": context["fold_coverage"],
        "coverage_by_local_time": {
            local_time: {
                **values,
                "eligible_fraction": values["eligible"] / values["total"] if values["total"] else 0.0,
            }
            for local_time, values in sorted(context["local_coverage"].items())
        },
    }


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")


def preflight(config_path: Path) -> dict[str, Any]:
    context = build_context(config_path)
    result = preflight_result(context)
    write_json(OUTPUT_ROOT / "PREFLIGHT.json", result)
    return result


def station_date_values(rows: list[dict[str, Any]], field: str) -> dict[str, dict[str, float]]:
    grouped: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        grouped[row["station"]][row["event_local_date"]].append(float(row[field]))
    return {
        station: {date: float(np.mean(values)) for date, values in dates.items()}
        for station, dates in grouped.items()
    }


def equal_station_date(rows: list[dict[str, Any]], field: str) -> float:
    grouped = station_date_values(rows, field)
    return float(np.mean([np.mean(list(dates.values())) for dates in grouped.values()]))


def bootstrap_ci(rows: list[dict[str, Any]], field: str, seed: int, count: int, confidence: float = 0.95) -> list[float]:
    grouped = station_date_values(rows, field)
    if not grouped or any(not dates for dates in grouped.values()):
        raise ResidualMemoryError("bootstrap has an empty station")
    stations = sorted(grouped)
    samples = [np.asarray(list(grouped[station].values()), dtype=float) for station in stations]
    rng = np.random.default_rng(seed)
    distribution = np.empty(count, dtype=float)
    for index in range(count):
        distribution[index] = np.mean([
            np.mean(values[rng.integers(0, len(values), size=len(values))])
            for values in samples
        ])
    alpha = 1.0 - confidence
    return [float(value) for value in np.quantile(distribution, [alpha / 2.0, 1.0 - alpha / 2.0])]


def station_bootstrap_ci(rows: list[dict[str, Any]], field: str, station: str, seed: int, count: int) -> list[float]:
    grouped = station_date_values(rows, field).get(station, {})
    values = np.asarray(list(grouped.values()), dtype=float)
    if not len(values):
        raise ResidualMemoryError(f"station has no rows for bootstrap: {station}")
    station_seed = seed + int(hashlib.sha256(station.encode("utf-8")).hexdigest()[:8], 16)
    rng = np.random.default_rng(station_seed)
    indices = rng.integers(0, len(values), size=(count, len(values)))
    result = np.mean(values[indices], axis=1)
    return [float(value) for value in np.quantile(result, [0.025, 0.975])]


def fit_fixed_scale(
    training: list[dict[str, Any]], calibration: list[dict[str, Any]],
    grid: np.ndarray, scale: float, alphas: list[float], v5: Any,
) -> tuple[dict[str, Any], float, float]:
    if not training or not calibration:
        raise ResidualMemoryError("eligible training/calibration sample is empty")
    train = v5.arrays(training)
    cal = v5.arrays(calibration)
    targets = v5.target_survival(cal["labels"], grid)
    candidates: list[tuple[float, float, dict[str, Any]]] = []
    residuals = train["labels"] - train["base"]
    for alpha in alphas:
        model = v5.fit_ridge(train["features"], residuals, train["dates"], alpha)
        correction = v5.predict_ridge(cal["features"], model)
        location = v5.candidate_location(cal, correction)
        probabilities = v5.logistic(location, grid, scale)
        row_crps = v5.crps_rows(targets, probabilities)
        score = v5.equal_date_mean(row_crps, cal["dates"])
        candidates.append((float(score), -float(alpha), model))
    score, _, model = min(candidates, key=lambda value: (value[0], value[1]))
    return model, float(model["alpha"]), float(score)


def predict(model: dict[str, Any], rows: list[dict[str, Any]], grid: np.ndarray, scale: float, v5: Any) -> dict[str, np.ndarray]:
    values = v5.arrays(rows)
    correction = v5.predict_ridge(values["features"], model)
    location = v5.candidate_location(values, correction)
    probabilities = v5.logistic(location, grid, scale)
    targets = v5.target_survival(values["labels"], grid)
    return {
        "location": location,
        "crps": v5.crps_rows(targets, probabilities),
        "survival_bias": np.mean(probabilities - targets, axis=1),
    }


def write_gzip_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    fields = list(rows[0])
    with temp.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)
    os.replace(temp, path)


def score(config_path: Path) -> dict[str, Any]:
    context = build_context(config_path)
    if not context["coverage_pass"]:
        raise ResidualMemoryError("frozen sample gate failed; no candidate fit permitted")
    preflight_path = OUTPUT_ROOT / "PREFLIGHT.json"
    if not preflight_path.is_file():
        raise ResidualMemoryError("committed preflight artifact is required before scoring")
    prior_preflight = json.loads(preflight_path.read_text(encoding="utf-8"))
    current_preflight = preflight_result(context)
    if prior_preflight != current_preflight or prior_preflight.get("status") != "PASS_SAMPLE_GATE_NO_MODEL_FIT":
        raise ResidualMemoryError("preflight artifact differs from current frozen inputs/code")

    config = context["config"]
    v5 = context["base"].V5
    grid_rule = config["model"]["threshold_grid_degf"]
    grid = np.arange(float(grid_rule[0]), float(grid_rule[1]) + float(grid_rule[2]) / 2.0, float(grid_rule[2]))
    alpha_values = list(map(float, config["model"]["ridge_alphas"]))
    seed = int(config["evaluation"]["bootstrap"]["seed"])
    resamples = int(config["evaluation"]["bootstrap"]["resamples"])
    eligible_keys = context["eligible"]
    all_output: list[dict[str, Any]] = []
    fold_output: list[dict[str, Any]] = []

    for fold in context["c1_folds"]:
        fold_key = (fold["station"], int(fold["fold_id"]))
        station = fold["station"]
        station_rows = context["by_station"][station]
        full_rows = [row for row in station_rows if row["date"] < min(fold["calibration_dates"])]
        calibration_rows = context["base"].rows_for_dates(station_rows, fold["calibration_dates"])
        test_rows = context["base"].rows_for_dates(station_rows, fold["test_dates"])
        full_b = attach_features(full_rows, context["side"], context["memory"], add_memory=False)
        full_mem = attach_features(full_rows, context["side"], context["memory"], add_memory=True)
        calibration_b = attach_features(calibration_rows, context["side"], context["memory"], add_memory=False)
        calibration_mem = attach_features(calibration_rows, context["side"], context["memory"], add_memory=True)
        test_b_all = attach_features(test_rows, context["side"], context["memory"], add_memory=False)
        test_mem_all = attach_features(test_rows, context["side"], context["memory"], add_memory=True)

        eligible_full_indices = [i for i, row in enumerate(full_b) if key_of(row) in eligible_keys]
        eligible_cal_indices = [i for i, row in enumerate(calibration_b) if key_of(row) in eligible_keys]
        eligible_test_indices = [i for i, row in enumerate(test_b_all) if key_of(row) in eligible_keys]
        full_b = [full_b[i] for i in eligible_full_indices]
        full_mem = [full_mem[i] for i in eligible_full_indices]
        calibration_b = [calibration_b[i] for i in eligible_cal_indices]
        calibration_mem = [calibration_mem[i] for i in eligible_cal_indices]
        test_b = [test_b_all[i] for i in eligible_test_indices]
        test_mem = [test_mem_all[i] for i in eligible_test_indices]
        scale = float(context["b_folds"][fold_key]["candidate_scale_f"])

        if test_b:
            control_model, control_alpha, control_cal_crps = fit_fixed_scale(
                full_b, calibration_b, grid, scale, alpha_values, v5,
            )
            candidate_model, candidate_alpha, candidate_cal_crps = fit_fixed_scale(
                full_mem, calibration_mem, grid, scale, alpha_values, v5,
            )
            control_predictions = predict(control_model, test_b, grid, scale, v5)
            candidate_predictions = predict(candidate_model, test_mem, grid, scale, v5)
        else:
            control_alpha = candidate_alpha = None
            control_cal_crps = candidate_cal_crps = None
            control_predictions = candidate_predictions = {
                "location": np.asarray([]), "crps": np.asarray([]), "survival_bias": np.asarray([])
            }

        eligible_output_by_key: dict[tuple[str, int, str, str], dict[str, Any]] = {}
        for index, row in enumerate(test_b):
            local_key = key_of(row)
            pred_key = (station, int(fold["fold_id"]), local_key[1], local_key[2])
            eligible_output_by_key[pred_key] = {
                "control_location_f": float(control_predictions["location"][index]),
                "control_crps_degf": float(control_predictions["crps"][index]),
                "control_survival_bias": float(control_predictions["survival_bias"][index]),
                "candidate_location_f": float(candidate_predictions["location"][index]),
                "candidate_crps_degf": float(candidate_predictions["crps"][index]),
                "candidate_survival_bias": float(candidate_predictions["survival_bias"][index]),
                "memory_features": context["memory"][local_key],
            }

        test_by_key = {
            (station, int(fold["fold_id"]), row["date"], row["time"]): row
            for row in test_rows
        }
        if len(test_by_key) != len(test_rows):
            raise ResidualMemoryError("duplicate canonical test key")
        for pred_key in sorted(test_by_key):
            row = test_by_key[pred_key]
            frozen_b = context["b_predictions"][pred_key]
            local_key = key_of(row)
            entry = eligible_output_by_key.get(pred_key)
            is_eligible = entry is not None
            frozen_location = float(frozen_b["candidate_location_f"])
            frozen_scale = float(frozen_b["candidate_scale_f"])
            frozen_crps = float(frozen_b["candidate_crps_degf"])
            frozen_abs = float(frozen_b["candidate_abs_error_degf"])
            if is_eligible:
                control_location = entry["control_location_f"]
                control_crps = entry["control_crps_degf"]
                candidate_location = entry["candidate_location_f"]
                candidate_crps = entry["candidate_crps_degf"]
                candidate_abs = abs(candidate_location - float(row["label"]))
                composite_location, composite_scale = candidate_location, frozen_scale
                composite_crps, composite_abs = candidate_crps, candidate_abs
                candidate_delta_control = candidate_crps - control_crps
                candidate_delta_frozen_b = candidate_crps - frozen_crps
            else:
                control_location = control_crps = candidate_location = candidate_crps = candidate_abs = ""
                composite_location, composite_scale = frozen_location, frozen_scale
                composite_crps, composite_abs = frozen_crps, frozen_abs
                candidate_delta_control = candidate_delta_frozen_b = ""
                if composite_location != frozen_location or composite_scale != frozen_scale or composite_crps != frozen_crps:
                    raise ResidualMemoryError("ineligible-row fallback is not exact frozen B")

            memory_features = entry["memory_features"] if is_eligible else ["", "", "", ""]
            all_output.append({
                "station": station, "fold_id": int(fold["fold_id"]),
                "event_local_date": row["date"], "decision_time_utc": row["time"],
                "local_time": frozen_b["local_time"],
                "eligible_complete_lag_history": int(is_eligible),
                "label_max_temp_f": float(row["label"]),
                "hrrr_residual_ewm_15m_to_60m_f": memory_features[0],
                "hrrr_residual_ewm_minus_current_f": memory_features[1],
                "gfs_residual_ewm_15m_to_60m_f": memory_features[2],
                "gfs_residual_ewm_minus_current_f": memory_features[3],
                "frozen_b_location_f": frozen_location, "frozen_b_scale_f": frozen_scale,
                "frozen_b_crps_degf": frozen_crps, "frozen_b_abs_error_degf": frozen_abs,
                "control_location_f": control_location, "control_crps_degf": control_crps,
                "candidate_location_f": candidate_location, "candidate_crps_degf": candidate_crps,
                "candidate_minus_control_crps_degf": candidate_delta_control,
                "candidate_minus_frozen_b_crps_degf": candidate_delta_frozen_b,
                "candidate_abs_error_degf": candidate_abs,
                "composite_location_f": composite_location, "composite_scale_f": composite_scale,
                "composite_crps_degf": composite_crps, "composite_abs_error_degf": composite_abs,
                "composite_minus_frozen_b_crps_degf": composite_crps - frozen_crps,
            })

        fold_output.append({
            "station": station, "fold_id": int(fold["fold_id"]),
            "full_training_rows": len(full_rows), "calibration_rows": len(calibration_rows),
            "test_rows": len(test_rows), "eligible_full_training_rows": len(full_b),
            "eligible_calibration_rows": len(calibration_b), "eligible_test_rows": len(test_b),
            "eligible_test_dates": len({row["date"] for row in test_b}),
            "frozen_b_scale_f": scale, "control_alpha": control_alpha,
            "candidate_alpha": candidate_alpha,
            "control_calibration_crps_degf": control_cal_crps,
            "candidate_calibration_crps_degf": candidate_cal_crps,
        })

    if len(all_output) != len(context["expected_test_keys"]):
        raise ResidualMemoryError("scored output row count differs from frozen parent OOF")
    eligible_output = [row for row in all_output if int(row["eligible_complete_lag_history"]) == 1]
    if len(eligible_output) != context["eligible_test_rows"]:
        raise ResidualMemoryError("scored eligibility differs from preflight")

    primary_field = "candidate_minus_control_crps_degf"
    eligible_rows = [{**row, primary_field: float(row[primary_field])} for row in eligible_output]
    all_rows = list(all_output)
    eligible_b_rows = [{**row, "candidate_minus_frozen_b_crps_degf": float(row["candidate_minus_frozen_b_crps_degf"])} for row in eligible_output]
    primary = equal_station_date(eligible_rows, primary_field)
    primary_ci = bootstrap_ci(eligible_rows, primary_field, seed, resamples)
    all_delta = equal_station_date(all_rows, "composite_minus_frozen_b_crps_degf")
    all_ci = bootstrap_ci(all_rows, "composite_minus_frozen_b_crps_degf", seed + 1, resamples)
    eligible_vs_b = equal_station_date(eligible_b_rows, "candidate_minus_frozen_b_crps_degf")
    eligible_vs_b_ci = bootstrap_ci(eligible_b_rows, "candidate_minus_frozen_b_crps_degf", seed + 2, resamples)

    station_metrics: dict[str, Any] = {}
    for station in sorted({row["station"] for row in all_output}):
        primary_station = [row for row in eligible_rows if row["station"] == station]
        all_station = [row for row in all_rows if row["station"] == station]
        eligible_b_station = [row for row in eligible_b_rows if row["station"] == station]
        station_metrics[station] = {
            "eligible_test_decisions": len(primary_station),
            "eligible_station_dates": len({row["event_local_date"] for row in primary_station}),
            "primary_candidate_minus_control_crps_degf": equal_station_date(primary_station, primary_field),
            "primary_station_date_bootstrap_95pct_ci": station_bootstrap_ci(eligible_rows, primary_field, station, seed, resamples),
            "eligible_candidate_minus_frozen_b_crps_degf": equal_station_date(eligible_b_station, "candidate_minus_frozen_b_crps_degf"),
            "all_row_composite_minus_frozen_b_crps_degf": equal_station_date(all_station, "composite_minus_frozen_b_crps_degf"),
            "all_row_station_date_bootstrap_95pct_ci": station_bootstrap_ci(all_rows, "composite_minus_frozen_b_crps_degf", station, seed + 1, resamples),
            "frozen_b_mae_degf": float(np.mean([float(row["frozen_b_abs_error_degf"]) for row in all_station])),
            "composite_mae_degf": float(np.mean([float(row["composite_abs_error_degf"]) for row in all_station])),
        }

    by_local_time: dict[str, Any] = {}
    for local_time in sorted({row["local_time"] for row in all_output}):
        group = [row for row in all_output if row["local_time"] == local_time]
        selected = [row for row in group if int(row["eligible_complete_lag_history"]) == 1]
        by_local_time[local_time] = {
            "test_decisions": len(group), "eligible_decisions": len(selected),
            "eligible_fraction": len(selected) / len(group),
            "all_row_mean_composite_minus_frozen_b_crps_degf": float(np.mean([float(row["composite_minus_frozen_b_crps_degf"]) for row in group])),
            "eligible_mean_candidate_minus_control_crps_degf": float(np.mean([float(row[primary_field]) for row in selected])) if selected else None,
        }

    p95_abs_delta = float(
        np.quantile([float(row["composite_abs_error_degf"]) for row in all_output], 0.95)
        - np.quantile([float(row["frozen_b_abs_error_degf"]) for row in all_output], 0.95)
    )
    p99_crps_delta = float(
        np.quantile([float(row["composite_crps_degf"]) for row in all_output], 0.99)
        - np.quantile([float(row["frozen_b_crps_degf"]) for row in all_output], 0.99)
    )
    gate = config["evaluation"]["advance_gate"]
    station_improvements = sum(value["primary_candidate_minus_control_crps_degf"] < 0.0 for value in station_metrics.values())
    no_adverse_station = all(value["primary_station_date_bootstrap_95pct_ci"][0] <= 0.0 for value in station_metrics.values())
    max_station_all_row = max(value["all_row_composite_minus_frozen_b_crps_degf"] for value in station_metrics.values())
    primary_pass = (
        primary <= float(gate["primary_delta_crps_degf_at_most"])
        and primary_ci[1] < 0.0
        and station_improvements >= int(gate["primary_station_point_improvements_minimum"])
        and no_adverse_station
    )
    all_row_pass = (
        all_delta <= float(gate["all_row_delta_vs_frozen_b_degf_at_most"])
        and all_ci[1] < 0.0
        and max_station_all_row <= float(gate["maximum_station_all_row_degradation_degf"])
        and p95_abs_delta <= float(gate["p95_absolute_error_degradation_max_degf"])
        and p99_crps_delta <= float(gate["p99_crps_degradation_max_degf"])
    )
    metrics = {
        "schema_version": 1, "status": "SCORED_DEVELOPMENT_ONLY",
        "verdict": "ADVANCE_FRESH_CONFIRMATION_ONLY" if primary_pass and all_row_pass else "NO_ADVANCE",
        "candidate_scoring_performed": True,
        "config_sha256": context["config_sha256"], "scorer_sha256": digest(Path(__file__)),
        "input_hashes": context["input_hashes"],
        "exposure": config["evaluation"]["scope"], "market_prices_or_payouts_used": False,
        "parent_b_rows": len(context["b_predictions"]), "eligible_test_rows": len(eligible_rows),
        "eligible_test_fraction": len(eligible_rows) / len(all_output),
        "primary_candidate_minus_control_crps_degf": primary,
        "primary_station_stratified_date_bootstrap_95pct_ci": primary_ci,
        "primary_station_point_improvements": station_improvements,
        "primary_no_station_interval_entirely_adverse": no_adverse_station,
        "eligible_candidate_minus_frozen_b_crps_degf": eligible_vs_b,
        "eligible_candidate_minus_frozen_b_station_stratified_date_bootstrap_95pct_ci": eligible_vs_b_ci,
        "all_row_composite_minus_frozen_b_crps_degf": all_delta,
        "all_row_station_stratified_date_bootstrap_95pct_ci": all_ci,
        "p95_absolute_error_degradation_degf": p95_abs_delta,
        "p99_crps_degradation_degf": p99_crps_delta,
        "maximum_station_all_row_degradation_degf": max_station_all_row,
        "advance_gate": {
            "primary_pass": primary_pass, "all_row_fallback_pass": all_row_pass,
            "all_pass": primary_pass and all_row_pass,
            "station_point_improvements": station_improvements,
            "no_station_interval_entirely_adverse": no_adverse_station,
        },
        "stations": station_metrics, "by_local_time": by_local_time,
        "coverage_by_station": {station: dict(values) for station, values in sorted(context["per_station_coverage"].items())},
        "parent_reproduction": {
            "frozen_b_manifest_sha256": config["inputs"]["b_oof_manifest"]["sha256"],
            "frozen_b_predictions_sha256": config["inputs"]["b_oof_predictions"]["sha256"],
            "frozen_b_folds_sha256": config["inputs"]["b_oof_folds"]["sha256"],
            "exact_test_key_parity": len(all_output) == len(context["b_predictions"]),
            "ineligible_fallback_exact": True,
        },
    }

    scored_dir = OUTPUT_ROOT / "scored"
    scored_dir.mkdir(parents=True, exist_ok=True)
    predictions_path = scored_dir / "predictions.csv.gz"
    write_gzip_csv(predictions_path, all_output)
    folds_path = scored_dir / "folds.json"
    write_json(folds_path, fold_output)
    metrics_path = scored_dir / "metrics.json"
    write_json(metrics_path, metrics)
    station_date_path = scored_dir / "coverage_by_station_date.csv"
    with station_date_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["station", "event_local_date", "test_decisions", "eligible_decisions", "eligible_fraction"],
            lineterminator="\n",
        )
        writer.writeheader()
        for (station, event_date), values in sorted(context["date_coverage"].items()):
            writer.writerow({
                "station": station, "event_local_date": event_date,
                "test_decisions": values["total"], "eligible_decisions": values["eligible"],
                "eligible_fraction": values["eligible"] / values["total"] if values["total"] else 0.0,
            })

    def artifact(path: Path, rows: int | None = None) -> dict[str, Any]:
        result = {"path": path.relative_to(ROOT).as_posix(), "bytes": path.stat().st_size, "sha256": digest(path)}
        if rows is not None:
            result["rows"] = rows
        return result

    manifest = {
        "schema_version": 1, "experiment_id": config["experiment_id"],
        "status": "SCORED_DEVELOPMENT_ONLY", "verdict": metrics["verdict"],
        "config_sha256": context["config_sha256"], "scorer_sha256": digest(Path(__file__)),
        "input_hashes": context["input_hashes"], "market_prices_or_payouts_used": False,
        "artifacts": {
            "predictions": artifact(predictions_path, len(all_output)),
            "folds": artifact(folds_path, len(fold_output)),
            "metrics": artifact(metrics_path),
            "coverage_by_station_date": artifact(station_date_path, len(context["date_coverage"])),
        },
    }
    write_json(scored_dir / "manifest.json", manifest)
    return metrics


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--preflight-only", action="store_true")
    parser.add_argument("--score", action="store_true")
    args = parser.parse_args()
    if args.preflight_only == args.score:
        parser.error("choose exactly one of --preflight-only or --score")
    try:
        result = preflight(args.config) if args.preflight_only else score(args.config)
        print(json.dumps(result, sort_keys=True, indent=2))
        return 0
    except ResidualMemoryError as error:
        raise SystemExit(f"residual-memory evaluation stopped: {error}") from error


if __name__ == "__main__":
    raise SystemExit(main())
