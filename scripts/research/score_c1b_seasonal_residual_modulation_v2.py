from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import importlib.util
import io
import json
import math
import subprocess
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = ROOT / "configs/c1b_seasonal_residual_modulation_v2.json"
BASELINE_SCRIPT = ROOT / "scripts/research/evaluate_full_history_c1_baseline_v1.py"
V5_SCRIPT = ROOT / "scripts/research/train_intraday_probability_model_v5_operator_residual.py"
FEATURES = [
    "hrrr_obs_residual_f",
    "hrrr_obs_residual_innovation_f",
    "gfs_obs_residual_f",
    "gfs_obs_residual_innovation_f",
]
CANDIDATE_FEATURES = [
    "annual_sin",
    "annual_cos",
    "hrrr_obs_residual_f_x_annual_sin",
    "hrrr_obs_residual_f_x_annual_cos",
]
KEY_FIELDS = ("station", "event_local_date", "decision_time_utc")
PREDICTION_FIELDS = [
    "station",
    "event_local_date",
    "decision_time_utc",
    "test_month",
    "arm",
    "label_f",
    "operator_base_f",
    "location_f",
    "scale_f",
    "crps_f",
    "abs_error_f",
    "local_hour",
    "season",
    "covered_90pct",
    "central_90_width_f",
]


class ExperimentError(RuntimeError):
    pass


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify(path: Path, *, size: int, digest: str) -> None:
    if not path.is_file() or path.stat().st_size != int(size) or sha256(path) != digest:
        raise ExperimentError(f"frozen identity mismatch: {path}")


def canonical_json(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(canonical_json(value))


def resolve(path: str) -> Path:
    candidate = Path(path)
    return candidate.resolve() if candidate.is_absolute() else (ROOT / candidate).resolve()


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ExperimentError(f"cannot load frozen module: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def verify_source_tree(config: dict[str, Any], *, scoring: bool) -> tuple[str, str]:
    for section in (
        "feature_materialization_config",
        "parent_evaluator",
        "station_config",
        "v5_trainer",
        "v5_config",
    ):
        item = config["code_inputs"][section]
        path = resolve(item["path"])
        expected_size = item.get("bytes")
        if expected_size is not None:
            verify(path, size=int(expected_size), digest=item["sha256"])
        elif not path.is_file() or sha256(path) != item["sha256"]:
            raise ExperimentError(f"frozen code identity mismatch: {path}")
    if sha256(BASELINE_SCRIPT) != config["code_inputs"]["parent_evaluator"]["sha256"]:
        raise ExperimentError("parent evaluator SHA mismatch")
    if sha256(V5_SCRIPT) != config["code_inputs"]["v5_trainer"]["sha256"]:
        raise ExperimentError("V5 trainer SHA mismatch")
    if sha256(Path(__file__)) != config["scorer_sha256"] or config["scorer_sha256"].startswith("TO_FILL"):
        raise ExperimentError("scorer is not the frozen predeclared implementation")
    try:
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        base_is_ancestor = subprocess.run(
            ["git", "merge-base", "--is-ancestor", config["base_commit"], "HEAD"],
            cwd=ROOT,
            check=False,
        ).returncode == 0
        tracked_changes = subprocess.run(
            ["git", "diff", "--quiet", "--ignore-submodules", "HEAD", "--"], cwd=ROOT, check=False
        ).returncode
        staged_changes = subprocess.run(
            ["git", "diff", "--cached", "--quiet", "--"], cwd=ROOT, check=False
        ).returncode
        tracked = subprocess.run(
            ["git", "ls-files", "--error-unmatch", str(Path(__file__).resolve().relative_to(ROOT))],
            cwd=ROOT,
            capture_output=True,
            check=False,
        ).returncode == 0
        config_tracked = subprocess.run(
            ["git", "ls-files", "--error-unmatch", str(CONFIG_PATH.resolve().relative_to(ROOT))],
            cwd=ROOT,
            capture_output=True,
            check=False,
        ).returncode == 0
    except (OSError, ValueError) as exc:
        raise ExperimentError("cannot verify committed frozen code state") from exc
    if not base_is_ancestor:
        raise ExperimentError("declared base commit is not an ancestor of the frozen code commit")
    if scoring and (tracked_changes != 0 or staged_changes != 0 or not tracked or not config_tracked):
        raise ExperimentError("scoring requires the frozen scorer/config committed with no tracked edits")
    return head, sha256(CONFIG_PATH)


def load_inputs(config: dict[str, Any]):
    base = load_module(BASELINE_SCRIPT, "frozen_c1_baseline_v1_for_seasonal")
    v5 = base.V5
    cfg = config

    v5_cfg_path = resolve(cfg["code_inputs"]["v5_config"]["path"])
    v5_config = json.loads(v5_cfg_path.read_text(encoding="utf-8"))
    stations_cfg_path = resolve(cfg["code_inputs"]["station_config"]["path"])
    stations_cfg = json.loads(stations_cfg_path.read_text(encoding="utf-8"))["stations"]
    expected_stations = cfg["stage1"]["stations"]
    if sorted(stations_cfg) != sorted(expected_stations):
        raise ExperimentError("station/timezone set differs from frozen panel")
    if cfg["model"]["candidate_features"] != CANDIDATE_FEATURES:
        raise ExperimentError("candidate feature names/order changed")
    stage1_root = resolve(cfg["stage1"]["root"])
    panel_manifest_path = stage1_root / "PANEL_MANIFEST.json"
    verify(
        panel_manifest_path,
        size=int(cfg["stage1"]["panel_manifest_bytes"]),
        digest=cfg["stage1"]["panel_manifest_sha256"],
    )
    panel = json.loads(panel_manifest_path.read_text(encoding="utf-8"))
    if panel.get("verdict") != "PASS" or int(panel.get("stage", -1)) != 1:
        raise ExperimentError("Stage-1 panel is not PASS")
    if int(panel.get("partition_count", -1)) != int(cfg["stage1"]["partition_count"]):
        raise ExperimentError("Stage-1 partition count changed")
    if panel.get("merge_provenance", {}).get("partition_inventory_sha256") != cfg["stage1"]["partition_inventory_sha256"]:
        raise ExperimentError("Stage-1 partition inventory identity changed")
    if panel.get("kalshi_prices_or_payouts_read") is not False:
        raise ExperimentError("Stage-1 manifest market-data guard changed")

    sidecar_manifest_path = resolve(cfg["feature_sidecar"]["manifest_path"])
    sidecar_path = resolve(cfg["feature_sidecar"]["safe_data_path"])
    if not sidecar_path.is_relative_to(ROOT):
        raise ExperimentError("safe sidecar path escaped this checkout")
    verify(
        sidecar_manifest_path,
        size=int(cfg["feature_sidecar"]["manifest_bytes"]),
        digest=cfg["feature_sidecar"]["manifest_sha256"],
    )
    verify(
        sidecar_path,
        size=int(cfg["feature_sidecar"]["data_bytes"]),
        digest=cfg["feature_sidecar"]["data_sha256"],
    )
    sidecar_manifest = json.loads(sidecar_manifest_path.read_text(encoding="utf-8"))
    if sidecar_manifest.get("verdict") != "PASS" or sidecar_manifest.get("family") != "B":
        raise ExperimentError("B sidecar is not PASS")
    if int(sidecar_manifest.get("physical_decision_keys", -1)) != int(cfg["feature_sidecar"]["physical_rows"]):
        raise ExperimentError("B sidecar physical key count changed")
    if list(sidecar_manifest.get("feature_columns", [])) != FEATURES:
        raise ExperimentError("B sidecar feature names/order changed")
    checks = sidecar_manifest.get("checks", {})
    if checks.get("no_labels_or_outcomes") is not True or checks.get("no_market_data") is not True:
        raise ExperimentError("B sidecar label/market guard changed")

    # The manifest's absolute output.path identifies an unhanded worktree. Never
    # resolve it: only the exact hash-bound, tracked copy above may be opened.
    b_values: dict[tuple[str, str, str], list[float]] = {}
    b_counts = Counter()
    forbidden = ("market", "price", "payout", "outcome")
    with gzip.open(sidecar_path, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        required = {*KEY_FIELDS, *FEATURES}
        if not required.issubset(reader.fieldnames or []):
            raise ExperimentError("B sidecar schema is incomplete")
        if any(any(word in column.lower() for word in forbidden) for column in reader.fieldnames or []):
            raise ExperimentError("market/outcome-like B sidecar field present")
        for raw in reader:
            b_counts["rows"] += 1
            key = tuple(raw[field] for field in KEY_FIELDS)
            if key in b_values:
                raise ExperimentError(f"duplicate B sidecar key: {key}")
            values = []
            for field in FEATURES:
                text = raw.get(field, "").strip()
                try:
                    value = float(text) if text else float("nan")
                except ValueError:
                    value = float("nan")
                values.append(value if math.isfinite(value) else float("nan"))
            b_values[key] = values
    if int(b_counts["rows"]) != int(cfg["feature_sidecar"]["physical_rows"]):
        raise ExperimentError("B sidecar row count changed")

    v5_grid = v5.thresholds(v5_config)
    v5_scales = v5.scales(v5_config)
    model_cfg = v5_config["location_residual_model"]
    alphas = list(map(float, model_cfg["ridge_alphas"]))
    expected_model = cfg["model"]
    if alphas != expected_model["ridge_alphas"]:
        raise ExperimentError("V5 alpha grid changed")
    if [float(v5_grid[0]), float(v5_grid[-1]), float(v5_grid[1] - v5_grid[0])] != expected_model["threshold_grid_f"]:
        raise ExperimentError("V5 threshold grid changed")
    if [float(v5_scales[0]), float(v5_scales[-1]), float(v5_scales[1] - v5_scales[0])] != expected_model["logistic_scales_f"]:
        raise ExperimentError("V5 logistic scale grid changed")
    expected_location_rule = (
        "max(max_temp_so_far_f,operator_base_location_f+"
        f"clip(ridge_residual_f,-{float(expected_model['residual_clip_f']):g},"
        f"{float(expected_model['residual_clip_f']):g}))"
    )
    if model_cfg["candidate_location"] != expected_location_rule:
        raise ExperimentError("V5 residual clip or operator maximum floor changed")
    return base, v5, v5_grid, v5_scales, alphas, stations_cfg, panel, stage1_root, b_values, sidecar_manifest


def read_station_rows(
    config: dict[str, Any],
    base,
    v5,
    panel: dict[str, Any],
    stage1_root: Path,
    b_values: dict[tuple[str, str, str], list[float]],
    station: str,
    timezone_name: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    cutoff = config["stage1"]["read_through"]
    station_summary = panel["station_summaries"].get(station)
    if not station_summary:
        raise ExperimentError(f"station absent from Stage-1 manifest: {station}")
    partitions = [item for item in station_summary["partitions"] if item["month"] <= cutoff[:7]]
    expected_months = []
    month = date(2018, 7, 1)
    last_month = date.fromisoformat(cutoff).replace(day=1)
    while month <= last_month:
        expected_months.append(month.strftime("%Y-%m"))
        month = date(month.year + (month.month == 12), 1 if month.month == 12 else month.month + 1, 1)
    if [item["month"] for item in partitions] != expected_months:
        raise ExperimentError(f"{station} Stage-1 month inventory is incomplete")

    rows: list[dict[str, Any]] = []
    partition_audit: list[dict[str, Any]] = []
    physical_count = 0
    ineligible_reason_counts = Counter()
    seen: set[tuple[str, str]] = set()
    zone = ZoneInfo(timezone_name)
    for item in partitions:
        month_name = item["month"]
        path = stage1_root / "partitions" / f"station={station}" / f"month={month_name}" / "training_view.csv.gz"
        verify(path, size=path.stat().st_size, digest=item["sha256"])
        partition_rows = 0
        partition_eligible_rows = 0
        partition_ineligible_reasons = Counter()
        with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            required = {"station", "event_local_date", "decision_time_utc", "label_max_temp_f", "label_available_at_utc", "label_authoritative_for_kalshi"}
            if not required.issubset(reader.fieldnames or []):
                raise ExperimentError(f"Stage-1 schema changed in {path}")
            for raw in reader:
                partition_rows += 1
                physical_count += 1
                if raw["station"] != station:
                    raise ExperimentError(f"station substitution in {path}")
                event_date = raw["event_local_date"]
                if event_date[:7] != month_name or event_date > cutoff:
                    raise ExperimentError(f"partition date mismatch in {path}: {event_date}")
                key = (event_date, raw["decision_time_utc"])
                if key in seen:
                    raise ExperimentError(f"duplicate Stage-1 decision key {station} {key}")
                seen.add(key)
                if not base.eligible_raw(raw):
                    reasons = base.core_ineligibility_reasons(raw)
                    if not reasons:
                        raise ExperimentError("ineligible Stage-1 row lacks a diagnosed core reason")
                    ineligible_reason_counts.update(reasons)
                    partition_ineligible_reasons.update(reasons)
                    continue
                partition_eligible_rows += 1
                if raw["label_authoritative_for_kalshi"].strip().lower() != "false":
                    raise ExperimentError("ACIS proxy authority flag changed")
                b_key = (station, event_date, raw["decision_time_utc"])
                if b_key not in b_values:
                    raise ExperimentError(f"missing B sidecar key {b_key}")
                row = base.c1_row(raw, station, timezone_name)
                row["features"] = list(row["features"]) + b_values[b_key]
                if len(row["features"]) != int(config["model"]["baseline_feature_count"]):
                    raise ExperimentError("baseline feature width changed")
                row["label_available"] = v5.parse_utc(raw["label_available_at_utc"])
                row["label_available_text"] = raw["label_available_at_utc"]
                row["local_time"] = v5.parse_utc(raw["decision_time_utc"]).astimezone(zone).strftime("%H:%M")
                row["local_hour"] = int(row["local_time"][:2])
                rows.append(row)
        if partition_rows != int(item["rows"]):
            raise ExperimentError(f"Stage-1 row count mismatch in {path}")
        partition_audit.append({
            "month": month_name,
            "rows": partition_rows,
            "eligible_rows": partition_eligible_rows,
            "ineligible_rows": partition_rows - partition_eligible_rows,
            "ineligible_reasons": dict(sorted(partition_ineligible_reasons.items())),
            "sha256": item["sha256"],
        })
    rows.sort(key=lambda row: (row["date"], row["time"]))
    if len(seen) != physical_count:
        raise ExperimentError(f"physical key count mismatch for {station}")
    return rows, partition_audit, physical_count, dict(sorted(ineligible_reason_counts.items()))


def month_starts(first: date, last_inclusive: date) -> list[date]:
    result = []
    current = first
    while current <= last_inclusive:
        result.append(current)
        current = date(current.year + (current.month == 12), 1 if current.month == 12 else current.month + 1, 1)
    return result


def local_midnight_utc(day: date, timezone_name: str) -> datetime:
    return datetime.combine(day, time.min, tzinfo=ZoneInfo(timezone_name)).astimezone(timezone.utc)


def fold_parts(rows: list[dict[str, Any]], start: date, timezone_name: str, config: dict[str, Any]):
    cal_start = start + timedelta(days=int(config["walk_forward"]["calibration_start_offset_days"]))
    cal_end = start + timedelta(days=int(config["walk_forward"]["calibration_end_exclusive_offset_days"]))
    train_cut = start + timedelta(days=int(config["walk_forward"]["training_event_date_exclusive_offset_days"]))
    train_available_by = local_midnight_utc(cal_start, timezone_name)
    calibration_available_by = local_midnight_utc(start, timezone_name)
    train = [row for row in rows if row["date"] < train_cut.isoformat() and row["label_available"] <= train_available_by]
    calibration = [
        row for row in rows
        if cal_start.isoformat() <= row["date"] < cal_end.isoformat()
        and row["label_available"] <= calibration_available_by
    ]
    next_month = date(start.year + (start.month == 12), 1 if start.month == 12 else start.month + 1, 1)
    test = [row for row in rows if start.isoformat() <= row["date"] < next_month.isoformat()]
    train_dates = sorted({row["date"] for row in train})
    calibration_dates = sorted({row["date"] for row in calibration})
    test_dates = sorted({row["date"] for row in test})
    if len(train_dates) < int(config["walk_forward"]["minimum_training_calendar_dates"]):
        raise ExperimentError(f"insufficient training dates for {start} ({len(train_dates)})")
    if len(calibration_dates) < int(config["walk_forward"]["minimum_calibration_event_dates"]):
        raise ExperimentError(f"insufficient calibration dates for {start} ({len(calibration_dates)})")
    if len(test_dates) < int(config["walk_forward"]["minimum_test_event_dates_per_station_fold"]):
        raise ExperimentError(f"insufficient test dates for {start} ({len(test_dates)})")
    if not train or not calibration or not test:
        raise ExperimentError(f"empty fold partition for {start}")
    if max(row["label_available"] for row in train) > train_available_by:
        raise ExperimentError("training label availability crossed calibration cutoff")
    if max(row["label_available"] for row in calibration) > calibration_available_by:
        raise ExperimentError("calibration label availability crossed test cutoff")
    return train, calibration, test, {
        "test_month": start.strftime("%Y-%m"),
        "training_event_date_cutoff_exclusive": train_cut.isoformat(),
        "training_label_available_by_utc": train_available_by.isoformat().replace("+00:00", "Z"),
        "calibration_start_inclusive": cal_start.isoformat(),
        "calibration_end_exclusive": cal_end.isoformat(),
        "calibration_label_available_by_utc": calibration_available_by.isoformat().replace("+00:00", "Z"),
        "train_rows": len(train),
        "train_dates": len(train_dates),
        "train_first_date": train_dates[0],
        "train_last_date": train_dates[-1],
        "train_max_label_available_at_utc": max(row["label_available"] for row in train).isoformat().replace("+00:00", "Z"),
        "calibration_rows": len(calibration),
        "calibration_dates": len(calibration_dates),
        "calibration_max_label_available_at_utc": max(row["label_available"] for row in calibration).isoformat().replace("+00:00", "Z"),
        "test_rows": len(test),
        "test_dates": len(test_dates),
        "test_first_date": test_dates[0],
        "test_last_date": test_dates[-1],
    }


def season_for_month(month: int) -> str:
    if month in (12, 1, 2):
        return "DJF"
    if month in (3, 4, 5):
        return "MAM"
    if month in (6, 7, 8):
        return "JJA"
    return "SON"


def annual_terms(event_date: str, residual: float) -> list[float]:
    value = date.fromisoformat(event_date)
    days_in_year = 366 if value.year % 4 == 0 and (value.year % 100 != 0 or value.year % 400 == 0) else 365
    phase = 2.0 * math.pi * (value.timetuple().tm_yday - 1) / days_in_year
    sine, cosine = math.sin(phase), math.cos(phase)
    return [sine, cosine, residual * sine, residual * cosine]


def row_arm(row: dict[str, Any], candidate: bool) -> dict[str, Any]:
    out = dict(row)
    if candidate:
        residual = out["features"][25]
        out["features"] = list(out["features"]) + annual_terms(out["date"], residual)
    return out


def jsonable(value: Any) -> Any:
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, dict):
        return {str(key): jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(item) for item in value]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def fit_arm(v5, train: list[dict[str, Any]], calibration: list[dict[str, Any]], test: list[dict[str, Any]],
            grid: np.ndarray, scales: np.ndarray, alphas: list[float]):
    model, scale, calibration_score = v5.choose_candidate(
        v5.arrays(train), v5.arrays(calibration), grid, scales, alphas
    )
    test_arrays = v5.arrays(test)
    residual = v5.predict_ridge(test_arrays["features"], model)
    location = v5.candidate_location(test_arrays, residual)
    probability = v5.logistic(location, grid, scale)
    target = v5.target_survival(test_arrays["labels"], grid)
    scores = v5.crps_rows(target, probability)
    return model, float(scale), float(calibration_score), test_arrays, location, scores


def row_predictions(station: str, fold_month: str, arm: str, rows: list[dict[str, Any]],
                    arrays: dict[str, Any], location: np.ndarray, crps: np.ndarray, scale: float):
    interval_half = scale * math.log(19.0)
    out = []
    for index, row in enumerate(rows):
        label = float(arrays["labels"][index])
        loc = float(location[index])
        hour = int(row["local_hour"])
        out.append({
            "station": station,
            "event_local_date": row["date"],
            "decision_time_utc": row["time"],
            "test_month": fold_month,
            "arm": arm,
            "label_f": label,
            "operator_base_f": float(row["base"]),
            "location_f": loc,
            "scale_f": scale,
            "crps_f": float(crps[index]),
            "abs_error_f": abs(label - loc),
            "local_hour": hour,
            "season": season_for_month(date.fromisoformat(row["date"]).month),
            "covered_90pct": int(loc - interval_half <= label <= loc + interval_half),
            "central_90_width_f": 2.0 * interval_half,
        })
    return out


def score_station(config, base, v5, panel, stage1_root, b_values, station, timezone_name, grid, scales, alphas):
    rows, partition_audit, physical_count, ineligible_reasons = read_station_rows(
        config, base, v5, panel, stage1_root, b_values, station, timezone_name
    )
    starts = month_starts(
        date.fromisoformat(config["walk_forward"]["test_month_start"]),
        date.fromisoformat(config["walk_forward"]["test_month_end_inclusive"]).replace(day=1),
    )
    predictions: list[dict[str, Any]] = []
    fold_audit: list[dict[str, Any]] = []
    candidate_missing_counts = Counter()
    for fold_id, start in enumerate(starts, start=1):
        train_base, calibration_base, test_base, partition = fold_parts(rows, start, timezone_name, config)
        test_keys = [(row["date"], row["time"]) for row in test_base]
        if len(test_keys) != len(set(test_keys)):
            raise ExperimentError(f"duplicate test keys in {station} {start}")
        if len({row["date"] for row in test_base}) < int(config["walk_forward"]["minimum_test_event_dates_per_station_fold"]):
            raise ExperimentError(f"test fold coverage below gate in {station} {start}")
        arm_fits = {}
        for candidate, arm in ((False, "baseline"), (True, "candidate")):
            train = [row_arm(row, candidate) for row in train_base]
            calibration = [row_arm(row, candidate) for row in calibration_base]
            test = [row_arm(row, candidate) for row in test_base]
            if any(len(row["features"]) != (33 if candidate else 29) for row in train + calibration + test):
                raise ExperimentError("feature augmentation width changed")
            if candidate:
                for row in test:
                    for index, name in enumerate(FEATURES + CANDIDATE_FEATURES):
                        if not math.isfinite(float(row["features"][25 + index])):
                            candidate_missing_counts[name] += 1
            model, scale, calibration_score, arrays, location, scores = fit_arm(
                v5, train, calibration, test, grid, scales, alphas
            )
            predictions.extend(row_predictions(station, start.strftime("%Y-%m"), arm, test, arrays, location, scores, scale))
            arm_fits[arm] = {
                "alpha": float(model["alpha"]),
                "scale_f": scale,
                "calibration_crps_f": calibration_score,
                "feature_count": 33 if candidate else 29,
                "model_state": jsonable(model),
            }
        fold_audit.append({
            "station": station,
            "fold_id": fold_id,
            **partition,
            "baseline": arm_fits["baseline"],
            "candidate": arm_fits["candidate"],
        })
    test_station_dates = len({(row["station"], row["event_local_date"]) for row in predictions if row["arm"] == "baseline"})
    if test_station_dates < int(config["walk_forward"]["minimum_test_station_dates"]):
        raise ExperimentError(f"station test-date count below gate for {station}: {test_station_dates}")
    test_months = {start.strftime("%Y-%m") for start in starts}
    test_partition_rows = [item for item in partition_audit if item["month"] in test_months]
    test_physical_rows = sum(int(item["rows"]) for item in test_partition_rows)
    test_eligible_rows = sum(int(item["eligible_rows"]) for item in test_partition_rows)
    if test_eligible_rows != sum(row["arm"] == "baseline" for row in predictions):
        raise ExperimentError("eligible Stage-1 test-row count differs from paired prediction count")
    feature_missingness = {
        name: {
            "missing_rows": int(candidate_missing_counts[name]),
            "eligible_test_rows": test_eligible_rows,
            "missing_fraction": candidate_missing_counts[name] / test_eligible_rows,
        }
        for name in FEATURES + CANDIDATE_FEATURES
    }
    input_hash_payload = "\n".join(f"{x['month']}|{x['rows']}|{x['sha256']}" for x in partition_audit).encode("ascii")
    station_audit = {
        "station": station,
        "physical_stage1_rows_through_cutoff": physical_count,
        "eligible_stage1_rows": len(rows),
        "ineligible_stage1_rows": physical_count - len(rows),
        "ineligibility_reasons_through_cutoff": ineligible_reasons,
        "read_partitions": len(partition_audit),
        "selected_partition_identity_sha256": hashlib.sha256(input_hash_payload).hexdigest(),
        "test_station_dates": test_station_dates,
        "test_decision_rows": sum(row["arm"] == "baseline" for row in predictions),
        "test_period_physical_stage1_rows": test_physical_rows,
        "test_period_core_eligible_rows": test_eligible_rows,
        "test_period_core_eligibility_fraction": test_eligible_rows / test_physical_rows,
        "candidate_input_feature_missingness": feature_missingness,
    }
    return predictions, fold_audit, station_audit


def group_means(predictions: list[dict[str, Any]], field: str, *, by: tuple[str, ...]):
    groups: dict[tuple[str, ...], list[float]] = defaultdict(list)
    for row in predictions:
        key = tuple(str(row[name]) for name in by)
        groups[key].append(float(row[field]))
    return {key: float(np.mean(values)) for key, values in groups.items()}


def paired_diagnostics(predictions: list[dict[str, Any]], config: dict[str, Any]):
    by_key = {}
    for row in predictions:
        key = (row["station"], row["event_local_date"], row["decision_time_utc"])
        if key in by_key and row["arm"] in by_key[key]:
            raise ExperimentError(f"duplicate prediction key/arm {key}")
        by_key.setdefault(key, {})[row["arm"]] = row
    if any(set(arms) != {"baseline", "candidate"} for arms in by_key.values()):
        raise ExperimentError("baseline/candidate prediction key universe differs")

    candidates = list(predictions)
    base_rows = [row for row in candidates if row["arm"] == "baseline"]
    candidate_rows = [row for row in candidates if row["arm"] == "candidate"]
    station_date_delta: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    station_date_mae: dict[str, dict[str, dict[str, list[float]]]] = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for (station, event_date, _), arms in by_key.items():
        station_date_delta[station][event_date].append(arms["candidate"]["crps_f"] - arms["baseline"]["crps_f"])
        station_date_mae[station][event_date]["candidate"].append(arms["candidate"]["abs_error_f"])
        station_date_mae[station][event_date]["baseline"].append(arms["baseline"]["abs_error_f"])

    date_delta = {
        station: {event_date: float(np.mean(values)) for event_date, values in dates.items()}
        for station, dates in station_date_delta.items()
    }
    station_delta = {station: float(np.mean(list(dates.values()))) for station, dates in date_delta.items()}
    if set(station_delta) != set(config["stage1"]["stations"]):
        raise ExperimentError("test score does not cover all eight stations")
    primary = float(np.mean(list(station_delta.values())))

    first = date.fromisoformat(config["walk_forward"]["test_month_start"])
    last = date.fromisoformat(config["walk_forward"]["test_month_end_inclusive"])
    calendar = []
    current = first
    while current <= last:
        calendar.append(current.isoformat())
        current += timedelta(days=1)
    rng = np.random.default_rng(int(config["evaluation"]["bootstrap_seed"]))
    block = 7
    n_blocks = math.ceil(len(calendar) / block)
    pooled_boot = np.empty(int(config["evaluation"]["bootstrap_resamples"]), dtype=float)
    station_boot = {station: np.empty_like(pooled_boot) for station in station_delta}
    for replicate in range(len(pooled_boot)):
        starts = rng.integers(0, len(calendar), size=n_blocks)
        sampled_index = np.concatenate([(start + np.arange(block)) % len(calendar) for start in starts])[:len(calendar)]
        sampled_dates = [calendar[int(index)] for index in sampled_index]
        station_values = []
        for station, values_by_date in date_delta.items():
            values = [values_by_date[d] for d in sampled_dates if d in values_by_date]
            if not values:
                raise ExperimentError(f"bootstrap replicate omitted all dates for {station}")
            mean = float(np.mean(values))
            station_boot[station][replicate] = mean
            station_values.append(mean)
        pooled_boot[replicate] = float(np.mean(station_values))
    level = 0.95
    alpha = (1.0 - level) / 2.0
    pooled_ci = [float(np.quantile(pooled_boot, alpha, method="linear")), float(np.quantile(pooled_boot, 1.0 - alpha, method="linear"))]
    station_ci = {
        station: [float(np.quantile(values, alpha, method="linear")), float(np.quantile(values, 1.0 - alpha, method="linear"))]
        for station, values in station_boot.items()
    }

    metrics_by_arm = {}
    for arm, rows in (("baseline", base_rows), ("candidate", candidate_rows)):
        crps_station_dates = group_means(rows, "crps_f", by=("station", "event_local_date"))
        mae_station_dates = group_means(rows, "abs_error_f", by=("station", "event_local_date"))
        coverage_station_dates = group_means(rows, "covered_90pct", by=("station", "event_local_date"))
        width_station_dates = group_means(rows, "central_90_width_f", by=("station", "event_local_date"))
        metrics_by_arm[arm] = {
            "equal_station_mean_date_crps_f": float(np.mean([np.mean([value for (station, _), value in crps_station_dates.items() if station == s]) for s in config["stage1"]["stations"]])),
            "equal_station_mean_date_mae_f": float(np.mean([np.mean([value for (station, _), value in mae_station_dates.items() if station == s]) for s in config["stage1"]["stations"]])),
            "equal_station_mean_date_central_90_coverage": float(np.mean([np.mean([value for (station, _), value in coverage_station_dates.items() if station == s]) for s in config["stage1"]["stations"]])),
            "equal_station_mean_date_central_90_width_f": float(np.mean([np.mean([value for (station, _), value in width_station_dates.items() if station == s]) for s in config["stage1"]["stations"]])),
            "decisions": len(rows),
        }

    by_station = {}
    for station in config["stage1"]["stations"]:
        by_station[station] = {
            "station_date_mean_crps_delta_f": station_delta[station],
            "block_bootstrap_95pct_ci": station_ci[station],
            "station_dates": len(date_delta[station]),
        }
    station_point_improvements = sum(value < 0 for value in station_delta.values())
    gate = config["evaluation"]["advance_gate"]
    passes = (
        primary <= float(gate["primary_delta_at_or_below_f"])
        and pooled_ci[1] < 0
        and station_point_improvements >= int(gate["minimum_station_point_improvements"])
        and not any(interval[0] > 0 for interval in station_ci.values())
    )

    def subgroup(field: str):
        record = defaultdict(lambda: defaultdict(list))
        for row in predictions:
            if row["arm"] == "baseline":
                key = (row["station"], row[field])
                record[key]["baseline"].append(row)
        for row in predictions:
            if row["arm"] == "candidate":
                key = (row["station"], row[field])
                record[key]["candidate"].append(row)
        result = {}
        for (station, value), pair in record.items():
            if set(pair) != {"baseline", "candidate"}:
                raise ExperimentError(f"subgroup arm mismatch {station} {value}")
            bmean = float(np.mean([r["crps_f"] for r in pair["baseline"]]))
            cmean = float(np.mean([r["crps_f"] for r in pair["candidate"]]))
            result.setdefault(value, {})[station] = {
                "baseline_crps_f": bmean,
                "candidate_crps_f": cmean,
                "candidate_minus_baseline_crps_f": cmean - bmean,
                "baseline_decisions": len(pair["baseline"]),
            }
        return result

    return {
        "decisions": len(base_rows),
        "stations": sorted(station_delta),
        "test_station_dates": {station: len(values) for station, values in date_delta.items()},
        "baseline": metrics_by_arm["baseline"],
        "candidate": metrics_by_arm["candidate"],
        "candidate_minus_baseline_equal_station_mean_date_crps_f": primary,
        "synchronous_7day_block_bootstrap_95pct_ci": pooled_ci,
        "by_station": by_station,
        "station_point_improvements": station_point_improvements,
        "by_season": subgroup("season"),
        "by_local_hour": subgroup("local_hour"),
        "verdict": "ADVANCE_FRESH_CONFIRMATION_ONLY" if passes else "NO_ADVANCE",
        "gate": {"passes": passes, **gate},
    }


def write_gzip_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", filename="", mtime=0) as zipped:
            with io.TextIOWrapper(zipped, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=fields, extrasaction="raise", lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)


def preflight(config: dict[str, Any], head: str, config_sha: str) -> dict[str, Any]:
    base, v5, _, _, _, stations_cfg, panel, stage1_root, b_values, sidecar_manifest = load_inputs(config)
    stations = {}
    date_range = {}
    partition_identities = []
    test_starts = month_starts(
        date.fromisoformat(config["walk_forward"]["test_month_start"]),
        date.fromisoformat(config["walk_forward"]["test_month_end_inclusive"]).replace(day=1),
    )
    for station in config["stage1"]["stations"]:
        timezone_name = stations_cfg[station]["timezone"]
        rows, partitions, physical_count, ineligible_reasons = read_station_rows(
            config, base, v5, panel, stage1_root, b_values, station, timezone_name
        )
        fold_support = []
        for start in test_starts:
            _, _, _, audit = fold_parts(rows, start, timezone_name, config)
            fold_support.append(audit)
        eligible_dates = sorted({row["date"] for row in rows})
        date_range[station] = {"first": eligible_dates[0], "last": eligible_dates[-1], "eligible_dates": len(eligible_dates)}
        test_start = config["walk_forward"]["test_month_start"]
        test_end = config["walk_forward"]["test_month_end_inclusive"]
        test_station_dates = len({row["date"] for row in rows if test_start <= row["date"] <= test_end})
        if test_station_dates < int(config["walk_forward"]["minimum_test_station_dates"]):
            raise ExperimentError(f"total test-date coverage below gate for {station}: {test_station_dates}")
        partition_identities.extend(f"{station}|{p['month']}|{p['rows']}|{p['sha256']}" for p in partitions)
        stations[station] = {
            "physical_rows_through_cutoff": physical_count,
            "eligible_rows": len(rows),
            "ineligible_rows": physical_count - len(rows),
            "ineligibility_reasons_through_cutoff": ineligible_reasons,
            "read_partitions": len(partitions),
            "selected_partition_identity_sha256": hashlib.sha256("\n".join(f"{x['month']}|{x['rows']}|{x['sha256']}" for x in partitions).encode("ascii")).hexdigest(),
            "test_decision_rows": sum(item["test_rows"] for item in fold_support),
            "test_period_physical_stage1_rows": sum(int(item["rows"]) for item in partitions if item["month"] in {start.strftime("%Y-%m") for start in test_starts}),
            "test_period_core_eligible_rows": sum(int(item["eligible_rows"]) for item in partitions if item["month"] in {start.strftime("%Y-%m") for start in test_starts}),
            "test_station_dates": test_station_dates,
            "fold_support": fold_support,
        }
    inventory_hash = hashlib.sha256("\n".join(partition_identities).encode("ascii")).hexdigest()
    result = {
        "schema_version": 1,
        "experiment_id": config["experiment_id"],
        "status": "PREFLIGHT_PASS_NO_MODEL_FIT",
        "verdict": "PASS",
        "scoring_performed": False,
        "code_commit": head,
        "config_sha256": config_sha,
        "scorer_sha256": config["scorer_sha256"],
        "stage1_panel_manifest_sha256": config["stage1"]["panel_manifest_sha256"],
        "stage1_partition_count_read": sum(value["read_partitions"] for value in stations.values()),
        "selected_partition_identity_sha256": inventory_hash,
        "sidecar_manifest_sha256": config["feature_sidecar"]["manifest_sha256"],
        "sidecar_data_sha256": config["feature_sidecar"]["data_sha256"],
        "date_range_by_station": date_range,
        "stations": stations,
        "note": "Preflight validates existing inputs and fold coverage only; no model fit or score was run.",
    }
    write_json(resolve(config["outputs"]["preflight"]), result)
    return result


def score(config: dict[str, Any], head: str, config_sha: str) -> dict[str, Any]:
    preflight_path = resolve(config["outputs"]["preflight"])
    if not preflight_path.is_file():
        raise ExperimentError("passing no-fit preflight artifact required before scoring")
    prior = json.loads(preflight_path.read_text(encoding="utf-8"))
    if prior.get("verdict") != "PASS" or prior.get("scoring_performed") is not False:
        raise ExperimentError("preflight did not pass without scoring")
    if prior.get("code_commit") != head:
        raise ExperimentError("preflight belongs to a different committed code revision")
    if prior.get("config_sha256") != config_sha or prior.get("scorer_sha256") != config["scorer_sha256"]:
        raise ExperimentError("preflight belongs to a different frozen code/config")

    base, v5, grid, scales, alphas, stations_cfg, panel, stage1_root, b_values, sidecar_manifest = load_inputs(config)
    all_predictions: list[dict[str, Any]] = []
    all_folds: list[dict[str, Any]] = []
    station_audits = {}
    for station in config["stage1"]["stations"]:
        station_rows, fold_audit, station_audit = score_station(
            config,
            base,
            v5,
            panel,
            stage1_root,
            b_values,
            station,
            stations_cfg[station]["timezone"],
            grid,
            scales,
            alphas,
        )
        all_predictions.extend(station_rows)
        all_folds.extend(fold_audit)
        station_audits[station] = station_audit

    metrics = paired_diagnostics(all_predictions, config)
    metrics["eligibility_and_feature_missingness"] = {
        station: {
            "test_period_physical_stage1_rows": station_audits[station]["test_period_physical_stage1_rows"],
            "test_period_core_eligible_rows": station_audits[station]["test_period_core_eligible_rows"],
            "test_period_core_eligibility_fraction": station_audits[station]["test_period_core_eligibility_fraction"],
            "candidate_input_feature_missingness": station_audits[station]["candidate_input_feature_missingness"],
        }
        for station in config["stage1"]["stations"]
    }
    output_root = resolve(config["outputs"]["root"])
    pred_path = output_root / config["outputs"]["predictions"]
    fold_path = output_root / config["outputs"]["folds"]
    metric_path = output_root / config["outputs"]["metrics"]
    write_gzip_csv(pred_path, all_predictions, PREDICTION_FIELDS)
    write_json(fold_path, {"schema_version": 1, "folds": all_folds, "station_input_audits": station_audits})
    write_json(metric_path, metrics)
    manifest = {
        "schema_version": 1,
        "experiment_id": config["experiment_id"],
        "board_task_id": config["board_task_id"],
        "status": "SCORED_FROZEN_COMPARISON",
        "verdict": metrics["verdict"],
        "code_commit": head,
        "config_sha256": config_sha,
        "scorer_sha256": config["scorer_sha256"],
        "preflight_sha256": sha256(preflight_path),
        "inputs": {
            "stage1_panel_manifest_sha256": config["stage1"]["panel_manifest_sha256"],
            "selected_partition_identity_sha256": prior["selected_partition_identity_sha256"],
            "b_sidecar_manifest_sha256": config["feature_sidecar"]["manifest_sha256"],
            "b_sidecar_data_sha256": config["feature_sidecar"]["data_sha256"],
            "parent_evaluator_sha256": config["code_inputs"]["parent_evaluator"]["sha256"],
            "v5_trainer_sha256": config["code_inputs"]["v5_trainer"]["sha256"],
        },
        "data_collection": False,
        "market_inputs_used": False,
        "label": "ACIS weather-proxy daily maximum",
        "claims": config["claim_limits"],
        "artifacts": {
            "predictions": {"path": str(pred_path.relative_to(ROOT)).replace("\\", "/"), "bytes": pred_path.stat().st_size, "sha256": sha256(pred_path), "rows": len(all_predictions)},
            "folds": {"path": str(fold_path.relative_to(ROOT)).replace("\\", "/"), "bytes": fold_path.stat().st_size, "sha256": sha256(fold_path)},
            "metrics": {"path": str(metric_path.relative_to(ROOT)).replace("\\", "/"), "bytes": metric_path.stat().st_size, "sha256": sha256(metric_path)},
        },
    }
    manifest_path = output_root / config["outputs"]["manifest"]
    write_json(manifest_path, manifest)
    return {"metrics": metrics, "manifest": manifest}


def main() -> int:
    parser = argparse.ArgumentParser(description="Frozen C1+B annual-cycle residual modulation v2 experiment")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--preflight-only", action="store_true", help="validate existing input identities and fold support without fitting")
    group.add_argument("--score", action="store_true", help="run the once-frozen retrospective development comparison")
    args = parser.parse_args()
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    if config.get("status") != "PREDECLARED_NO_CANDIDATE_SCORING":
        raise ExperimentError("experiment config is not frozen before scoring")
    head, config_sha = verify_source_tree(config, scoring=args.score)
    if args.preflight_only:
        result = preflight(config, head, config_sha)
        print(json.dumps({"verdict": result["verdict"], "scoring_performed": False, "partition_count_read": result["stage1_partition_count_read"], "selected_partition_identity_sha256": result["selected_partition_identity_sha256"]}, sort_keys=True))
    else:
        result = score(config, head, config_sha)
        print(json.dumps({"verdict": result["metrics"]["verdict"], "delta_crps_f": result["metrics"]["candidate_minus_baseline_equal_station_mean_date_crps_f"], "ci": result["metrics"]["synchronous_7day_block_bootstrap_95pct_ci"], "rows": result["metrics"]["decisions"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ExperimentError as exc:
        raise SystemExit(f"experiment error: {exc}")
