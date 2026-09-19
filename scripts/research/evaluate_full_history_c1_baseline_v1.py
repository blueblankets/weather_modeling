"""Frozen short-history versus full-history C1 evaluator.

This evaluator never reads market prices, payouts, or market outcomes.  It
uses the accepted +30 minute C1 key/fold universe only as an identity and
partition contract, then sources every weather feature and label from the
immutable Stage-1 canonical panel.  The two arms differ only in training
history before the accepted calibration boundary.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import importlib.util
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "reports/research/full_history_c1_baseline_v1/config.json"
V5_PATH = ROOT / "scripts/research/train_intraday_probability_model_v5_operator_residual.py"
SPEC = importlib.util.spec_from_file_location("frozen_v5_for_full_history_c1", V5_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError(f"cannot import {V5_PATH}")
V5 = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(V5)


class BaselineHistoryError(RuntimeError):
    """Fail-closed contract violation."""


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def resolve(value: str) -> Path:
    path = Path(value)
    return path.resolve() if path.is_absolute() else (ROOT / path).resolve()


def verify(path: Path, sha256: str, *, size: int | None = None) -> None:
    if not path.is_file():
        raise BaselineHistoryError(f"missing frozen input: {path}")
    if size is not None and path.stat().st_size != size:
        raise BaselineHistoryError(f"byte-count mismatch: {path}")
    if digest(path) != sha256:
        raise BaselineHistoryError(f"sha256 mismatch: {path}")


def load_config(path: Path) -> dict[str, Any]:
    config = json.loads(path.read_text(encoding="utf-8"))
    if config.get("experiment_id") != "full_history_c1_baseline_v1":
        raise BaselineHistoryError("wrong experiment id")
    if config.get("status") != "PREDECLARED_AMENDED_BEFORE_SCORING":
        raise BaselineHistoryError("baseline protocol is not the frozen amended predeclaration")
    if config["model"]["market_data_used"] is not False:
        raise BaselineHistoryError("market-data guardrail changed")
    verify(V5_PATH, config["model"]["v5_trainer_sha256"])
    expected = {
        "ridge_alphas": [0.1, 1.0, 10.0, 100.0, 1000.0],
        "residual_clip_degf": 8.0,
        "threshold_grid_degf": [40, 110, 1],
        "scale_grid_degf": [0.75, 12.0, 0.25],
        "lav_features": [
            "lav_remaining_max_minus_operator_base_f",
            "lav_first_remaining_minus_current_temp_f",
            "lav_forecast_age_minutes",
            "is_missing_lav",
        ],
    }
    for name, value in expected.items():
        if config["model"].get(name) != value:
            raise BaselineHistoryError(f"frozen model contract changed: {name}")
    return config


def accepted_contract(config: dict[str, Any]) -> tuple[dict[str, set[tuple[str, str]]], list[dict[str, Any]]]:
    accepted = config["accepted_primary_lag"]
    features_path = resolve(accepted["features_path"])
    folds_path = resolve(accepted["folds_path"])
    verify(features_path, accepted["features_sha256"], size=int(accepted["features_bytes"]))
    verify(folds_path, accepted["folds_sha256"], size=int(accepted["folds_bytes"]))

    keys: dict[str, set[tuple[str, str]]] = defaultdict(set)
    primary_rows = 0
    with gzip.open(features_path, "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if int(row["availability_lag_minutes"]) != int(accepted["lag_minutes"]):
                continue
            key = (row["event_local_date"], row["decision_time_utc"])
            station = row["station"]
            if key in keys[station]:
                raise BaselineHistoryError("duplicate accepted primary-lag key")
            keys[station].add(key)
            primary_rows += 1
    if primary_rows != int(accepted["primary_key_count"]):
        raise BaselineHistoryError("accepted primary-lag key count changed")
    if set(keys) != set(config["stations"]):
        raise BaselineHistoryError("accepted station universe changed")

    all_folds = json.loads(folds_path.read_text(encoding="utf-8"))
    folds = [x for x in all_folds if int(x["availability_lag_minutes"]) == int(accepted["lag_minutes"])]
    if len(folds) != int(accepted["primary_fold_count"]):
        raise BaselineHistoryError("accepted primary fold count changed")
    identities = [(x["station"], int(x["fold_id"])) for x in folds]
    if len(identities) != len(set(identities)):
        raise BaselineHistoryError("duplicate primary fold identity")
    for fold in folds:
        parts = [set(fold[name]) for name in ("train_dates", "calibration_dates", "embargo_dates", "test_dates")]
        if any(parts[i] & parts[j] for i in range(4) for j in range(i + 1, 4)):
            raise BaselineHistoryError("accepted fold partitions overlap")
        for name in ("train_dates", "calibration_dates", "embargo_dates", "test_dates"):
            if fold[name] != sorted(fold[name]) or len(fold[name]) != len(set(fold[name])):
                raise BaselineHistoryError(f"accepted {name} are not unique/sorted")
    return dict(keys), folds


def eligible_raw(raw: dict[str, str]) -> bool:
    """Exact V5 core eligibility; intentionally does not inspect row_status."""
    try:
        values = [float(raw[name]) for name in ("label_max_temp_f", "consensus_remaining_max_f", "max_temp_so_far_f")]
    except (KeyError, TypeError, ValueError):
        return False
    if not all(math.isfinite(value) for value in values):
        return False
    try:
        return V5.parse_utc(raw["label_available_at_utc"]) > V5.parse_utc(raw["decision_time_utc"])
    except (KeyError, TypeError, ValueError):
        return False


def core_ineligibility_reasons(raw: dict[str, str]) -> list[str]:
    reasons: list[str] = []
    for name in ("label_max_temp_f", "consensus_remaining_max_f", "max_temp_so_far_f"):
        text = raw.get(name, "").strip()
        try:
            value = float(text)
        except (TypeError, ValueError):
            value = float("nan")
        if not text or not math.isfinite(value):
            reasons.append(name)
    try:
        if V5.parse_utc(raw["label_available_at_utc"]) <= V5.parse_utc(raw["decision_time_utc"]):
            reasons.append("label_not_strictly_unavailable_at_decision")
    except (KeyError, TypeError, ValueError):
        reasons.append("invalid_label_or_decision_time")
    return reasons


def c1_row(raw: dict[str, str], station: str, timezone: str) -> dict[str, Any]:
    if not eligible_raw(raw):
        raise BaselineHistoryError("attempted to model an ineligible Stage-1 row")
    label = float(raw["label_max_temp_f"])
    consensus = float(raw["consensus_remaining_max_f"])
    maximum = float(raw["max_temp_so_far_f"])
    features = V5.feature_values(raw, timezone)
    for name in (
        "lav_remaining_max_minus_operator_base_f",
        "lav_first_remaining_minus_current_temp_f",
        "lav_forecast_age_minutes",
        "is_missing_lav",
    ):
        text = raw.get(name, "").strip()
        features.append(float(text) if text else float("nan"))
    if not math.isfinite(features[-1]) or features[-1] not in (0.0, 1.0):
        raise BaselineHistoryError("invalid Stage-1 LAV missingness flag")
    return {
        "station": station,
        "date": raw["event_local_date"],
        "time": raw["decision_time_utc"],
        "label": label,
        "consensus": consensus,
        "maximum": maximum,
        "base": max(consensus, maximum),
        "features": features,
    }


def load_stage1(
    config: dict[str, Any], accepted_keys: dict[str, set[tuple[str, str]]]
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, Any]]:
    stage = config["stage1"]
    root = resolve(stage["root"])
    manifest = root / "PANEL_MANIFEST.json"
    verify(manifest, stage["panel_manifest_sha256"], size=int(stage["panel_manifest_bytes"]))
    metadata = json.loads(manifest.read_text(encoding="utf-8"))
    if metadata.get("verdict") != "PASS" or int(metadata.get("stage", -1)) != 1:
        raise BaselineHistoryError("Stage-1 manifest is not PASS stage 1")
    if int(metadata["partition_count"]) != int(stage["partition_count"]):
        raise BaselineHistoryError("Stage-1 partition count changed")

    cutoff = config["history_policy"]["accepted_overlap_start_date"]
    result: dict[str, list[dict[str, Any]]] = {}
    audit_by_station: dict[str, Any] = {}
    for station, contract in sorted(config["stations"].items()):
        rows: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()
        physical_accepted: set[tuple[str, str]] = set()
        eligible_accepted: set[tuple[str, str]] = set()
        ineligible_reasons: dict[str, int] = defaultdict(int)
        ineligible_dates: set[str] = set()
        station_root = root / "partitions" / f"station={station}"
        paths = sorted(station_root.glob("month=*/training_view.csv.gz"))
        if len(paths) != int(stage["months_per_station"]):
            raise BaselineHistoryError(f"{station} Stage-1 month count changed")
        for path in paths:
            with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
                for raw in csv.DictReader(handle):
                    if raw.get("station") != station:
                        raise BaselineHistoryError(f"{station} substitution in {path}")
                    key = (raw["event_local_date"], raw["decision_time_utc"])
                    if key in seen:
                        raise BaselineHistoryError(f"duplicate Stage-1 physical key {station} {key}")
                    seen.add(key)
                    # After the overlap boundary, accepted +30m C1 keys are the
                    # entire allowed universe.  Prehistory is the only added data.
                    if key[0] >= cutoff and key not in accepted_keys[station]:
                        continue
                    if key in accepted_keys[station]:
                        physical_accepted.add(key)
                    if not eligible_raw(raw):
                        if key in accepted_keys[station]:
                            reasons = core_ineligibility_reasons(raw)
                            if not reasons:
                                raise BaselineHistoryError("ineligible accepted row has no diagnosed reason")
                            for reason in reasons:
                                ineligible_reasons[reason] += 1
                            ineligible_dates.add(key[0])
                        continue
                    if key in accepted_keys[station]:
                        eligible_accepted.add(key)
                    rows.append(c1_row(raw, station, contract["timezone"]))
        rows.sort(key=lambda row: (row["date"], row["time"]))
        missing_physical = accepted_keys[station] - physical_accepted
        if missing_physical:
            sample = sorted(missing_physical)[:3]
            raise BaselineHistoryError(f"{station} physically missing accepted Stage-1 keys: {sample}")
        station_audit = {
            "accepted_primary_keys": len(accepted_keys[station]),
            "physical_accepted_primary_keys": len(physical_accepted),
            "model_eligible_primary_keys": len(eligible_accepted),
            "model_ineligible_primary_keys": len(accepted_keys[station] - eligible_accepted),
            "ineligibility_reasons": dict(sorted(ineligible_reasons.items())),
            "ineligible_date_count": len(ineligible_dates),
            "ineligible_date_span": [min(ineligible_dates), max(ineligible_dates)] if ineligible_dates else [],
        }
        expected = config["accepted_stage1_eligibility"]["by_station"][station]
        if station_audit != expected:
            raise BaselineHistoryError(
                f"{station} accepted/Stage-1 eligibility surface changed: {station_audit} != {expected}"
            )
        audit_by_station[station] = station_audit
        result[station] = rows
    audit = {
        "policy": config["accepted_stage1_eligibility"]["policy"],
        "accepted_primary_key_count": sum(x["accepted_primary_keys"] for x in audit_by_station.values()),
        "model_eligible_primary_key_count": sum(x["model_eligible_primary_keys"] for x in audit_by_station.values()),
        "model_ineligible_primary_key_count": sum(x["model_ineligible_primary_keys"] for x in audit_by_station.values()),
        "by_station": audit_by_station,
    }
    for name in ("accepted_primary_key_count", "model_eligible_primary_key_count", "model_ineligible_primary_key_count"):
        if int(audit[name]) != int(config["accepted_stage1_eligibility"][name]):
            raise BaselineHistoryError(f"accepted/Stage-1 eligibility total changed: {name}")
    return result, audit


def preflight(config_path: Path) -> dict[str, Any]:
    config = load_config(config_path)
    accepted_keys, folds = accepted_contract(config)
    rows_by_station, eligibility = load_stage1(config, accepted_keys)
    cutoff = config["history_policy"]["accepted_overlap_start_date"]
    eligible_keys = {
        station: {(row["date"], row["time"]) for row in rows if row["date"] >= cutoff}
        for station, rows in rows_by_station.items()
    }
    fold_counts = []
    for fold in sorted(folds, key=lambda x: (x["station"], int(x["fold_id"]))):
        station = fold["station"]
        item: dict[str, Any] = {"station": station, "fold_id": int(fold["fold_id"])}
        for part in ("train_dates", "calibration_dates", "embargo_dates", "test_dates"):
            dates = set(fold[part])
            accepted = {key for key in accepted_keys[station] if key[0] in dates}
            eligible = accepted & eligible_keys[station]
            item[part.replace("_dates", "_accepted_rows")] = len(accepted)
            item[part.replace("_dates", "_eligible_rows")] = len(eligible)
            item[part.replace("_dates", "_eligible_dates")] = len({key[0] for key in eligible})
        fold_counts.append(item)
    result = {
        "schema_version": 1,
        "experiment_id": config["experiment_id"],
        "status": "PREFLIGHT_ONLY_NO_MODEL_FIT",
        "config_sha256": digest(config_path),
        "evaluator_sha256": digest(Path(__file__)),
        "eligibility": eligibility,
        "fold_counts": fold_counts,
        "scoring_performed": False,
    }
    path = resolve(config["outputs"]["preflight"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")
    return result


def rows_for_dates(rows: list[dict[str, Any]], dates: list[str]) -> list[dict[str, Any]]:
    wanted = set(dates)
    return [row for row in rows if row["date"] in wanted]


def training_arms(rows: list[dict[str, Any]], fold: dict[str, Any], overlap_start: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    short = rows_for_dates(rows, fold["train_dates"])
    calibration_start = min(fold["calibration_dates"])
    full = [row for row in rows if row["date"] < calibration_start]
    # Exact experiment invariant: within accepted history the full arm contains
    # exactly the same dated rows as short; only earlier history may be added.
    short_overlap = {(r["date"], r["time"]) for r in short if r["date"] >= overlap_start}
    full_overlap = {(r["date"], r["time"]) for r in full if r["date"] >= overlap_start}
    if short_overlap != full_overlap:
        raise BaselineHistoryError("full/short overlap training keys differ")
    if not short or not full:
        raise BaselineHistoryError("empty training arm")
    return short, full


def fit_score(train: list[dict[str, Any]], calibration: list[dict[str, Any]], test: list[dict[str, Any]], grid: np.ndarray, scales: np.ndarray, alphas: list[float]) -> dict[str, Any]:
    model, scale, calibration_score = V5.choose_candidate(
        V5.arrays(train), V5.arrays(calibration), grid, scales, alphas
    )
    test_arrays = V5.arrays(test)
    correction = V5.predict_ridge(test_arrays["features"], model)
    location = V5.candidate_location(test_arrays, correction)
    probability = V5.logistic(location, grid, scale)
    target = V5.target_survival(test_arrays["labels"], grid)
    return {
        "model": model, "scale": scale, "calibration_score": calibration_score,
        "location": location, "probability": probability,
        "crps": V5.crps_rows(target, probability), "target": target,
    }


def station_date_means(rows: list[dict[str, Any]], field: str) -> dict[str, dict[str, float]]:
    grouped: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        grouped[row["station"]][row["event_local_date"]].append(float(row[field]))
    return {s: {d: float(np.mean(v)) for d, v in dates.items()} for s, dates in grouped.items()}


def equal_station_date(rows: list[dict[str, Any]], field: str) -> float:
    daily = station_date_means(rows, field)
    return float(np.mean([np.mean(list(dates.values())) for dates in daily.values()]))


def stratified_bootstrap(rows: list[dict[str, Any]], field: str, seed: int, count: int) -> list[float]:
    daily = station_date_means(rows, field)
    arrays = [np.asarray(list(daily[s].values()), dtype=float) for s in sorted(daily)]
    rng = np.random.default_rng(seed)
    draws = np.empty(count)
    for index in range(count):
        draws[index] = np.mean([np.mean(a[rng.integers(0, len(a), len(a))]) for a in arrays])
    return [float(x) for x in np.quantile(draws, [0.025, 0.975])]


def summarize(rows: list[dict[str, Any]], config: dict[str, Any]) -> dict[str, Any]:
    diff = "full_minus_short_crps_degf"
    stations = {}
    for station in sorted({row["station"] for row in rows}):
        subset = [row for row in rows if row["station"] == station]
        stations[station] = {
            "decisions": len(subset),
            "station_date_mean_crps_difference_degf": equal_station_date(subset, diff),
            "mae_short_degf": float(np.mean([r["short_abs_error_degf"] for r in subset])),
            "mae_full_degf": float(np.mean([r["full_abs_error_degf"] for r in subset])),
            "mean_survival_bias_short": float(np.mean([r["short_survival_bias"] for r in subset])),
            "mean_survival_bias_full": float(np.mean([r["full_survival_bias"] for r in subset])),
        }
    by_local_time: dict[str, dict[str, float | int]] = {}
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[row["local_time"]].append(row)
    for local_time, subset in sorted(grouped.items()):
        by_local_time[local_time] = {
            "decisions": len(subset),
            "mean_full_minus_short_crps_degf": float(np.mean([r[diff] for r in subset])),
            "mean_full_minus_short_abs_error_degf": float(np.mean([r["full_abs_error_degf"] - r["short_abs_error_degf"] for r in subset])),
        }
    return {
        "decisions": len(rows),
        "full_minus_short_equal_station_mean_date_crps_degf": equal_station_date(rows, diff),
        "station_stratified_date_bootstrap_95pct_ci": stratified_bootstrap(
            rows, diff, int(config["evaluation"]["bootstrap_seed"]), int(config["evaluation"]["bootstrap_resamples"])
        ),
        "short_equal_station_mean_date_crps_degf": equal_station_date(rows, "short_crps_degf"),
        "full_equal_station_mean_date_crps_degf": equal_station_date(rows, "full_crps_degf"),
        "stations": stations,
        "by_local_time": by_local_time,
    }


def run(config_path: Path) -> dict[str, Any]:
    config = load_config(config_path)
    accepted_keys, folds = accepted_contract(config)
    rows_by_station, eligibility = load_stage1(config, accepted_keys)
    threshold_start, threshold_end, threshold_step = [
        float(x) for x in config["model"]["threshold_grid_degf"]
    ]
    scale_start, scale_end, scale_step = [
        float(x) for x in config["model"]["scale_grid_degf"]
    ]
    grid = np.arange(
        threshold_start, threshold_end + threshold_step / 2.0, threshold_step
    )
    scales = np.arange(scale_start, scale_end + scale_step / 2.0, scale_step)
    alphas = [float(x) for x in config["model"]["ridge_alphas"]]
    overlap_start = config["history_policy"]["accepted_overlap_start_date"]
    eligible_accepted_keys = {
        station: {(row["date"], row["time"]) for row in rows if row["date"] >= overlap_start}
        for station, rows in rows_by_station.items()
    }
    output: list[dict[str, Any]] = []
    fold_output: list[dict[str, Any]] = []
    test_seen: set[tuple[str, str]] = set()
    for fold in sorted(folds, key=lambda x: (x["station"], int(x["fold_id"]))):
        station = fold["station"]
        rows = rows_by_station[station]
        short_train, full_train = training_arms(rows, fold, overlap_start)
        calibration = rows_for_dates(rows, fold["calibration_dates"])
        test = rows_for_dates(rows, fold["test_dates"])
        expected_cal = {(d, t) for d, t in eligible_accepted_keys[station] if d in set(fold["calibration_dates"])}
        expected_test = {(d, t) for d, t in eligible_accepted_keys[station] if d in set(fold["test_dates"])}
        if {(r["date"], r["time"]) for r in calibration} != expected_cal:
            raise BaselineHistoryError("calibration key mismatch")
        if {(r["date"], r["time"]) for r in test} != expected_test:
            raise BaselineHistoryError("test key mismatch")
        short = fit_score(short_train, calibration, test, grid, scales, alphas)
        full = fit_score(full_train, calibration, test, grid, scales, alphas)
        labels = np.asarray([row["label"] for row in test])
        for i, row in enumerate(test):
            key = (station, row["time"])
            if key in test_seen:
                raise BaselineHistoryError("test decision appears in multiple folds")
            test_seen.add(key)
            target = short["target"][i]
            if not np.array_equal(target, full["target"][i]):
                raise BaselineHistoryError("arm target mismatch")
            local = V5.parse_utc(row["time"]).astimezone(__import__("zoneinfo").ZoneInfo(config["stations"][station]["timezone"]))
            output.append({
                "station": station, "fold_id": int(fold["fold_id"]), "event_local_date": row["date"],
                "decision_time_utc": row["time"], "local_time": local.strftime("%H:%M"),
                "label_max_temp_f": labels[i], "short_location_f": float(short["location"][i]),
                "full_location_f": float(full["location"][i]), "short_scale_f": short["scale"], "full_scale_f": full["scale"],
                "short_crps_degf": float(short["crps"][i]), "full_crps_degf": float(full["crps"][i]),
                "full_minus_short_crps_degf": float(full["crps"][i] - short["crps"][i]),
                "short_abs_error_degf": abs(float(short["location"][i]) - labels[i]),
                "full_abs_error_degf": abs(float(full["location"][i]) - labels[i]),
                "short_survival_bias": float(np.mean(short["probability"][i] - target)),
                "full_survival_bias": float(np.mean(full["probability"][i] - target)),
            })
        fold_output.append({
            "station": station, "fold_id": int(fold["fold_id"]),
            "accepted_train_dates": fold["train_dates"], "calibration_dates": fold["calibration_dates"],
            "embargo_dates": fold["embargo_dates"], "test_dates": fold["test_dates"],
            "short_training_dates": len({r["date"] for r in short_train}), "short_training_rows": len(short_train),
            "full_training_dates": len({r["date"] for r in full_train}), "full_training_rows": len(full_train),
            "added_training_dates": len({r["date"] for r in full_train} - {r["date"] for r in short_train}),
            "added_training_rows": len(full_train) - len(short_train),
            "calibration_rows": len(calibration), "test_rows": len(test),
            "short_alpha": float(short["model"]["alpha"]), "full_alpha": float(full["model"]["alpha"]),
            "short_scale_f": short["scale"], "full_scale_f": full["scale"],
            "short_calibration_crps_degf": short["calibration_score"], "full_calibration_crps_degf": full["calibration_score"],
        })

    expected_test_keys = {
        (fold["station"], time)
        for fold in folds
        for date, time in eligible_accepted_keys[fold["station"]]
        if date in set(fold["test_dates"])
    }
    if test_seen != expected_test_keys:
        raise BaselineHistoryError("final accepted test-key universe mismatch")

    directory = resolve(config["outputs"]["directory"])
    directory.mkdir(parents=True, exist_ok=True)
    predictions = directory / "predictions.csv.gz"
    fields = list(output[0])
    with predictions.open("wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as zipped:
            import io
            with io.TextIOWrapper(zipped, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=fields, lineterminator="\n")
                writer.writeheader(); writer.writerows(output)
    folds_path = directory / "folds.json"
    folds_path.write_text(json.dumps(fold_output, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")
    metrics = summarize(output, config)
    metrics["training_history"] = {
        "short_training_rows_total_across_folds": sum(x["short_training_rows"] for x in fold_output),
        "full_training_rows_total_across_folds": sum(x["full_training_rows"] for x in fold_output),
        "added_training_rows_total_across_folds": sum(x["added_training_rows"] for x in fold_output),
    }
    metrics["accepted_stage1_eligibility"] = eligibility
    metrics_path = directory / "metrics.json"
    metrics_path.write_text(json.dumps(metrics, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")
    manifest_out = {
        "schema_version": 1, "experiment_id": config["experiment_id"], "status": "SCORED_FROZEN_COMPARISON",
        "config_sha256": digest(config_path), "trainer_sha256": digest(Path(__file__)),
        "stage1_panel_manifest_sha256": config["stage1"]["panel_manifest_sha256"],
        "accepted_features_sha256": config["accepted_primary_lag"]["features_sha256"],
        "accepted_folds_sha256": config["accepted_primary_lag"]["folds_sha256"],
        "market_prices_or_payouts_used": False,
        "artifacts": {name: {"sha256": digest(path), "bytes": path.stat().st_size} for name, path in (("predictions", predictions), ("folds", folds_path), ("metrics", metrics_path))},
    }
    manifest_path = directory / "manifest.json"
    manifest_path.write_text(json.dumps(manifest_out, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")
    return manifest_out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--preflight-only", action="store_true")
    args = parser.parse_args()
    try:
        result = preflight(args.config.resolve()) if args.preflight_only else run(args.config.resolve())
    except (OSError, KeyError, ValueError, json.JSONDecodeError, BaselineHistoryError, V5.OperatorResidualV5Error) as exc:
        print(f"ERROR: {exc}")
        return 2
    if args.preflight_only:
        print(
            f"{result['status']}: {result['eligibility']['model_eligible_primary_key_count']} "
            "common eligible accepted keys"
        )
    else:
        print(f"{result['status']}: {result['artifacts']['predictions']['bytes']} prediction bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
