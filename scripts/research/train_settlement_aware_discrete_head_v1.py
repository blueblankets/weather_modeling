"""Train and evaluate the frozen settlement-aware discrete probability head V1."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import importlib.util
import io
import json
import math
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from statistics import mean
from typing import Any, Iterable
from zoneinfo import ZoneInfo

import numpy as np
from sklearn.ensemble import ExtraTreesClassifier


REPORT = Path("reports/research/settlement_aware_discrete_head_v1")
SUPPORT = np.arange(-20, 151, dtype=float)
THRESHOLDS = np.arange(40, 111, dtype=float)
OFFSETS = np.arange(-12, 13, dtype=int)
BLENDS = np.arange(0.0, 1.01, 0.1)
PRIOR_WEIGHT = 0.02
BOOTSTRAP_REPLICATES = 20_000
BOOTSTRAP_SEED = 20260912
TIMEZONES = {
    "KATL": "America/New_York", "KAUS": "America/Chicago",
    "KBOS": "America/New_York", "KDEN": "America/Denver",
    "KLAX": "America/Los_Angeles", "KMSY": "America/Chicago",
    "KPHX": "America/Phoenix", "KSEA": "America/Los_Angeles",
}
HASHES = {
    "predictions": "d73e8c7b0b9a6d1706be86ff97e7daf7c6468f2284a807238ea6b50d8acab053",
    "features": "64e516bd3c8b794c063755e60c59f64012e6957397cb92af171fde49d6f4d9ad",
    "folds": "481c90fac908dec40313777d9b0b47c207bb1c968b268179637ef9aed9e9ddb3",
    "market_rows": "0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77",
}
HEAD_FEATURE_NAMES = [
    "c1_center_f", "observed_max_f", "current_temp_f",
    "c1_minus_observed_max_f", "c1_minus_current_f",
    "local_hour", "hours_to_19", "solar_elevation_deg",
    "positive_solar_elevation_deg", "is_afternoon",
    "current_minus_max_f", "mins_since_max_temp", "near_max_count_1f",
    "near_max_duration_mins", "temp_slope_30m", "temp_slope_60m",
    "slope_30m_projected_f", "slope_60m_projected_f",
    "consensus_minus_max_f", "hrrr_minus_max_f", "gfs_minus_max_f",
    "gefs_mean_minus_max_f", "consensus_minus_current_f",
    "hrrr_minus_current_f", "gfs_minus_current_f",
    "gefs_mean_minus_current_f", "consensus_minus_c1_f",
    "hrrr_minus_c1_f", "gfs_minus_c1_f", "gefs_mean_minus_c1_f",
    "gefs_std_max_f", "model_disagreement_std_f",
    "available_forecast_range_f", "available_forecast_std_f",
    "current_minus_dewpoint_f", "wind_speed_ms", "cloud_pct",
    "lav_remaining_max_minus_base_f", "lav_remaining_max_minus_observed_max_f",
    "lav_remaining_max_minus_current_f", "lav_remaining_max_minus_c1_f",
    "lav_first_remaining_minus_current_f", "lav_forecast_age_minutes",
    "is_missing_hrrr", "is_missing_hrrr_supp", "is_missing_gfs",
    "is_missing_gefs", "is_missing_lav", "solar_heating_opportunity",
]


class HeadError(RuntimeError):
    pass


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def require_hash(path: Path, expected: str) -> None:
    actual = digest(path)
    if actual != expected:
        raise HeadError(f"hash mismatch for {path}: {actual} != {expected}")


def project_root(repo: Path) -> Path:
    return repo.parent.parent if repo.parent.name == ".worktrees" else repo.parent


def audit_path(repo: Path, relative: str) -> Path:
    return project_root(repo) / ".weather-vs-kalshi-root-cause-audit-v1" / relative


def resolve_training(repo: Path, relative: str) -> Path:
    candidates = (
        repo / relative,
        project_root(repo) / relative,
        project_root(repo) / ".settlement-window-alignment" / relative,
    )
    for candidate in candidates:
        if candidate.exists():
            return candidate
    raise HeadError(f"cannot resolve training input {relative}")


def load_module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise HeadError(f"cannot import {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def number(row: dict[str, str], name: str) -> float:
    text = row.get(name, "").strip()
    if not text:
        return float("nan")
    value = float(text)
    return value if math.isfinite(value) else float("nan")


def finite_difference(value: float, reference: float) -> float:
    return value - reference if math.isfinite(value) and math.isfinite(reference) else float("nan")


def round_half_up(value: float) -> int:
    return math.floor(value + 0.5)


def sigmoid(values: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(values, -40.0, 40.0)))


def raw_logistic_pmf(center: float, scale: float) -> np.ndarray:
    survival = sigmoid((center - SUPPORT) / scale)
    probability = np.empty(len(SUPPORT), dtype=float)
    probability[0] = 1.0 - survival[1]
    probability[1:-1] = survival[1:-1] - survival[2:]
    probability[-1] = survival[-1]
    probability = np.maximum(probability, 0.0)
    probability /= probability.sum()
    return probability


def tilt_to_mean(probability: np.ndarray, target: float) -> np.ndarray:
    probability = np.asarray(probability, dtype=float)
    if len(probability) != len(SUPPORT) or probability.sum() <= 0:
        raise HeadError("invalid PMF for mean constraint")
    mask = probability > 0
    values = SUPPORT[mask]
    if not values.min() < target < values.max():
        raise HeadError(f"target center {target} outside PMF support")
    log_probability = np.log(probability[mask])

    def evaluate(multiplier: float) -> tuple[float, np.ndarray]:
        logits = log_probability + multiplier * (values - target)
        logits -= logits.max()
        weights = np.exp(logits)
        weights /= weights.sum()
        return float(weights @ values), weights

    low, high = -40.0, 40.0
    for _ in range(100):
        middle = (low + high) / 2.0
        expected, _ = evaluate(middle)
        if expected < target:
            low = middle
        else:
            high = middle
    expected, weights = evaluate((low + high) / 2.0)
    result = np.zeros(len(SUPPORT), dtype=float)
    result[mask] = weights
    if not math.isclose(expected, target, abs_tol=1e-9) or not math.isclose(result.sum(), 1.0, abs_tol=1e-12):
        raise HeadError("failed frozen-center constraint")
    return result


def centered_logistic_pmf(center: float, scale: float) -> np.ndarray:
    return tilt_to_mean(raw_logistic_pmf(center, scale), center)


def derive_head_features(raw: dict[str, str], lav: dict[str, str], center: float, timezone_name: str) -> list[float]:
    maximum = number(raw, "max_temp_so_far_f")
    current = number(raw, "current_temp_f")
    consensus = number(raw, "consensus_remaining_max_f")
    hrrr = number(raw, "hrrr_remaining_max_f")
    gfs = number(raw, "gfs_remaining_max_f")
    gefs = number(raw, "gefs_mean_max_f")
    forecasts = np.asarray([value for value in (consensus, hrrr, gfs, gefs) if math.isfinite(value)])
    local = datetime.fromisoformat(raw["decision_time_utc"].replace("Z", "+00:00")).astimezone(
        ZoneInfo(timezone_name)
    )
    local_hour = local.hour + local.minute / 60.0
    remaining = max(0.0, 19.0 - local_hour)
    solar = number(raw, "solar_elevation_deg")
    slope30, slope60 = number(raw, "temp_slope_30m"), number(raw, "temp_slope_60m")
    dewpoint = number(raw, "hrrr_supp_dewpoint_f")
    u, v = number(raw, "hrrr_supp_u_wind_ms"), number(raw, "hrrr_supp_v_wind_ms")
    lav_remaining = number(lav, "lav_remaining_max_f")
    lav_minus_base = number(lav, "lav_remaining_max_minus_operator_base_f")
    base = max(consensus, maximum)
    values = [
        center, maximum, current, center - maximum, center - current,
        local_hour, remaining, solar, max(0.0, solar), float(local_hour >= 12.0),
        number(raw, "current_minus_max_f"), number(raw, "mins_since_max_temp"),
        number(raw, "near_max_count_1f"), number(raw, "near_max_duration_mins"),
        slope30, slope60,
        slope30 * remaining if math.isfinite(slope30) else float("nan"),
        slope60 * remaining if math.isfinite(slope60) else float("nan"),
        finite_difference(consensus, maximum), finite_difference(hrrr, maximum),
        finite_difference(gfs, maximum), finite_difference(gefs, maximum),
        finite_difference(consensus, current), finite_difference(hrrr, current),
        finite_difference(gfs, current), finite_difference(gefs, current),
        finite_difference(consensus, center), finite_difference(hrrr, center),
        finite_difference(gfs, center), finite_difference(gefs, center),
        number(raw, "gefs_std_max_f"), number(raw, "model_disagreement_std_f"),
        float(np.ptp(forecasts)) if len(forecasts) else float("nan"),
        float(np.std(forecasts)) if len(forecasts) else float("nan"),
        current - dewpoint if math.isfinite(current) and math.isfinite(dewpoint) else float("nan"),
        math.hypot(u, v) if math.isfinite(u) and math.isfinite(v) else float("nan"),
        number(raw, "hrrr_supp_cloud_pct"), lav_minus_base,
        finite_difference(lav_remaining, maximum), finite_difference(lav_remaining, current),
        finite_difference(lav_remaining, center), number(lav, "lav_first_remaining_minus_current_temp_f"),
        number(lav, "forecast_age_minutes"), number(raw, "is_missing_hrrr"),
        number(raw, "is_missing_hrrr_supp"), number(raw, "is_missing_gfs"),
        number(raw, "is_missing_gefs"), number(lav, "is_missing_lav"),
        max(0.0, solar) * remaining if math.isfinite(solar) else float("nan"),
    ]
    if len(values) != len(HEAD_FEATURE_NAMES) or not math.isclose(base + lav_minus_base, lav_remaining, abs_tol=2e-5) and math.isfinite(lav_minus_base):
        raise HeadError("head feature construction inconsistency")
    return values


def date_weights(rows: list[dict[str, Any]]) -> np.ndarray:
    counts = Counter(row["date"] for row in rows)
    return np.asarray([1.0 / counts[row["date"]] for row in rows], dtype=float)


def imputation(matrix: np.ndarray) -> np.ndarray:
    return np.asarray([
        np.median(column[np.isfinite(column)]) if np.any(np.isfinite(column)) else 0.0
        for column in matrix.T
    ])


def fill(matrix: np.ndarray, medians: np.ndarray) -> np.ndarray:
    return np.where(np.isfinite(matrix), matrix, medians[None, :])


def probability_survival(probability: np.ndarray) -> np.ndarray:
    cumulative = np.flip(np.cumsum(np.flip(probability, axis=1), axis=1), axis=1)
    return cumulative[:, (THRESHOLDS - SUPPORT[0]).astype(int)]


def crps_rows(probability: np.ndarray, labels: np.ndarray) -> np.ndarray:
    target = (labels[:, None] >= THRESHOLDS[None, :]).astype(float)
    return np.sum((probability_survival(probability) - target) ** 2, axis=1)


def equal_date(values: Iterable[float], dates: list[str]) -> float:
    grouped: dict[str, list[float]] = defaultdict(list)
    for date, value in zip(dates, values, strict=True):
        grouped[date].append(float(value))
    return mean(mean(items) for items in grouped.values())


def predict_head(
    model: ExtraTreesClassifier,
    matrix: np.ndarray,
    centers: np.ndarray,
    scales: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    learned = model.predict_proba(matrix)
    residual_probability = np.zeros((len(matrix), len(OFFSETS)), dtype=float)
    for index, value in enumerate(model.classes_):
        residual_probability[:, int(value) - OFFSETS[0]] = learned[:, index]
    baseline = np.zeros((len(matrix), len(SUPPORT)), dtype=float)
    head = np.zeros_like(baseline)
    for index, (center, scale) in enumerate(zip(centers, scales, strict=True)):
        anchor = round_half_up(float(center))
        raw = raw_logistic_pmf(float(center), float(scale))
        prior = np.zeros(len(OFFSETS), dtype=float)
        for temperature, mass in zip(SUPPORT.astype(int), raw, strict=True):
            offset = min(OFFSETS[-1], max(OFFSETS[0], temperature - anchor))
            prior[offset - OFFSETS[0]] += mass
        residual = (1.0 - PRIOR_WEIGHT) * residual_probability[index] + PRIOR_WEIGHT * prior
        raw_head = np.zeros(len(SUPPORT), dtype=float)
        for offset, mass in zip(OFFSETS, residual, strict=True):
            temperature = min(int(SUPPORT[-1]), max(int(SUPPORT[0]), anchor + int(offset)))
            raw_head[temperature - int(SUPPORT[0])] += mass
        head[index] = tilt_to_mean(raw_head, float(center))
        baseline[index] = centered_logistic_pmf(float(center), float(scale))
    return head, baseline


def choose_blend(
    learned: np.ndarray,
    baseline: np.ndarray,
    labels: np.ndarray,
    dates: list[str],
) -> tuple[float, list[dict[str, float]]]:
    candidates = []
    for weight in BLENDS:
        probability = (1.0 - weight) * baseline + weight * learned
        score = equal_date(crps_rows(probability, labels), dates)
        candidates.append({"candidate_weight": float(round(weight, 10)), "calibration_crps": score})
    selected = min(candidates, key=lambda item: (item["calibration_crps"], item["candidate_weight"]))
    return selected["candidate_weight"], candidates


def rps(probability: list[float], outcome: int) -> float:
    cumulative = 0.0
    result = 0.0
    for index in range(5):
        cumulative += probability[index]
        result += (cumulative - float(outcome <= index)) ** 2
    return result / 5.0


def encode(values: Iterable[float]) -> str:
    return "|".join(format(float(value), ".17g") for value in values)


def decode(text: str) -> list[float]:
    return [float(value) for value in text.split("|")]


def local_band(station: str, timestamp: str) -> str:
    local = datetime.fromisoformat(timestamp.replace("Z", "+00:00")).astimezone(ZoneInfo(TIMEZONES[station]))
    hour = local.hour + local.minute / 60.0
    if hour < 8:
        return "before_08"
    if hour < 10:
        return "08_to_10"
    if hour < 12:
        return "10_to_12"
    if hour < 14:
        return "12_to_14"
    return "14_or_later"


def contract_probabilities(pmf: np.ndarray, row: dict[str, str]) -> list[float]:
    pmf = np.asarray(pmf, dtype=float)
    if len(pmf) != len(SUPPORT) or not math.isclose(float(pmf.sum()), 1.0, abs_tol=1e-11):
        raise HeadError("invalid integer PMF for contract aggregation")
    kinds = row["contract_strike_types"].split("|")
    floors = row["contract_floor_strikes"].split("|")
    caps = row["contract_cap_strikes"].split("|")
    masses = []
    for kind, floor, cap in zip(kinds, floors, caps, strict=True):
        if kind == "less":
            mask = SUPPORT < int(cap)
        elif kind == "between":
            mask = (SUPPORT >= int(floor)) & (SUPPORT <= int(cap))
        else:
            mask = SUPPORT > int(floor)
        masses.append(float(pmf[mask].sum()))
    if not math.isclose(sum(masses), 1.0, abs_tol=1e-11):
        raise HeadError("contract PMF does not normalize")
    return masses


def station_date_scores(rows: list[dict[str, Any]], fields: list[str]) -> dict[str, float]:
    grouped: dict[str, dict[str, dict[str, list[float]]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(list))
    )
    for row in rows:
        for field in fields:
            grouped[row["station"]][row["date"]][field].append(float(row[field]))
    return {
        field: mean(mean(mean(values[field]) for values in dates.values()) for dates in grouped.values())
        for field in fields
    }


def bootstrap_comparison(rows: list[dict[str, Any]], fields: list[str]) -> dict[str, Any]:
    events: dict[str, dict[str, dict[str, list[float]]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(list))
    )
    for row in rows:
        for field in fields:
            events[row["station"]][row["date"]][field].append(float(row[field]))
    scores = station_date_scores(rows, fields)
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    draws = np.zeros((BOOTSTRAP_REPLICATES, len(fields)))
    for dates in events.values():
        matrix = np.asarray([[mean(values[field]) for field in fields] for values in dates.values()])
        indices = rng.integers(0, len(matrix), size=(BOOTSTRAP_REPLICATES, len(matrix)))
        draws += matrix[indices].mean(axis=1)
    draws /= len(events)
    result = {
        "rows": len(rows), "station_dates": sum(len(value) for value in events.values()),
        "stations": len(events), "scores": scores,
    }
    candidate, comparator = fields.index("candidate"), fields.index("c1")
    difference = draws[:, candidate] - draws[:, comparator]
    result["candidate_minus_c1"] = scores["candidate"] - scores["c1"]
    result["candidate_minus_c1_ci95"] = [float(np.quantile(difference, 0.025)), float(np.quantile(difference, 0.975))]
    return result


def calibration_rmse(rows: list[dict[str, Any]], field: str) -> float:
    stations = sorted({row["station"] for row in rows})
    date_counts = {station: len({row["date"] for row in rows if row["station"] == station}) for station in stations}
    row_counts = Counter((row["station"], row["date"]) for row in rows)
    bins: list[list[tuple[float, float, float]]] = [[] for _ in range(10)]
    for row in rows:
        weight = 1.0 / len(stations) / date_counts[row["station"]] / row_counts[(row["station"], row["date"])] / 6.0
        probability = row[field]
        for index, value in enumerate(probability):
            bin_index = min(9, int(value * 10))
            bins[bin_index].append((value, float(index == row["winner"]), weight))
    squared = 0.0
    total = 0.0
    for values in bins:
        if not values:
            continue
        weight = sum(item[2] for item in values)
        prediction = sum(item[0] * item[2] for item in values) / weight
        observed = sum(item[1] * item[2] for item in values) / weight
        squared += weight * (prediction - observed) ** 2
        total += weight
    return math.sqrt(squared / total)


def write_json(path: Path, value: Any) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, indent=2, sort_keys=True)
        handle.write("\n")


def write_rows(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    args = parser.parse_args()
    repo = args.repo.resolve()
    v5 = load_module("discrete_head_v5", repo / "scripts/research/train_intraday_probability_model_v5_operator_residual.py")
    config = json.loads((repo / "reports/research/intraday_settlement_window_alignment_v1/model_configs/location.json").read_text(encoding="utf-8"))

    prediction_path = audit_path(repo, "reports/research/lav_native_feature_integration_v1/predictions.csv.gz")
    feature_path = audit_path(repo, "reports/research/lav_native_feature_integration_v1/features.csv.gz")
    fold_path = audit_path(repo, "reports/research/lav_native_feature_integration_v1/folds.json")
    market_path = audit_path(repo, "reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz")
    for path, key in ((prediction_path, "predictions"), (feature_path, "features"), (fold_path, "folds"), (market_path, "market_rows")):
        require_hash(path, HASHES[key])

    c1_predictions = {}
    with gzip.open(prediction_path, "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["availability_lag_minutes"] == "30":
                c1_predictions[(row["station"], row["decision_time_utc"])] = row
    lav_features = {}
    with gzip.open(feature_path, "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["availability_lag_minutes"] == "30":
                lav_features[(row["station"], row["decision_time_utc"])] = row
    folds = [row for row in json.loads(fold_path.read_text(encoding="utf-8")) if int(row["availability_lag_minutes"]) == 30]

    output: list[dict[str, Any]] = []
    fold_output = []
    assigned = set()
    clipped_targets = 0
    for station_index, station in enumerate(sorted(TIMEZONES)):
        contract = config["stations"][station]
        training_path = resolve_training(repo, contract["path"])
        require_hash(training_path, contract["sha256"])
        items = []
        with gzip.open(training_path, "rt", encoding="utf-8", newline="") as handle:
            for raw in csv.DictReader(handle):
                lav = lav_features[(station, raw["decision_time_utc"])]
                base_features = v5.feature_values(raw, contract["timezone"])
                c1_features = [
                    *base_features,
                    number(lav, "lav_remaining_max_minus_operator_base_f"),
                    number(lav, "lav_first_remaining_minus_current_temp_f"),
                    number(lav, "forecast_age_minutes"), number(lav, "is_missing_lav"),
                ]
                consensus, maximum = number(raw, "consensus_remaining_max_f"), number(raw, "max_temp_so_far_f")
                items.append({
                    "date": raw["event_local_date"], "time": raw["decision_time_utc"],
                    "label": number(raw, "label_max_temp_f"), "base": max(consensus, maximum),
                    "maximum": maximum, "c1_features": c1_features, "raw": raw, "lav": lav,
                })
        by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for item in items:
            by_date[item["date"]].append(item)
        for fold in [value for value in folds if value["station"] == station]:
            partitions = []
            for name in ("train_dates", "calibration_dates", "test_dates"):
                partitions.append([item for date in fold[name] for item in by_date[date]])
            centers = []
            for part in partitions:
                matrix = np.asarray([item["c1_features"] for item in part], dtype=float)
                correction = np.clip(v5.predict_ridge(matrix, fold["ridge_model"]), -8.0, 8.0)
                values = {
                    "base": np.asarray([item["base"] for item in part]),
                    "maximum": np.asarray([item["maximum"] for item in part]),
                }
                centers.append(v5.candidate_location(values, correction))
            matrices = []
            for part, locations in zip(partitions, centers, strict=True):
                matrices.append(np.asarray([
                    derive_head_features(item["raw"], item["lav"], float(location), contract["timezone"])
                    for item, location in zip(part, locations, strict=True)
                ], dtype=float))
            medians = imputation(matrices[0])
            matrices = [fill(matrix, medians) for matrix in matrices]
            anchors = np.asarray([round_half_up(float(value)) for value in centers[0]])
            labels_train = np.asarray([item["label"] for item in partitions[0]])
            raw_target = labels_train.astype(int) - anchors
            clipped_targets += int(np.sum((raw_target < OFFSETS[0]) | (raw_target > OFFSETS[-1])))
            target = np.clip(raw_target, OFFSETS[0], OFFSETS[-1])
            model = ExtraTreesClassifier(
                n_estimators=256, max_depth=8, min_samples_leaf=20,
                max_features=0.75, bootstrap=False, n_jobs=-1,
                random_state=20260911 + station_index * 100 + int(fold["fold_id"]),
            )
            model.fit(matrices[0], target, sample_weight=date_weights(partitions[0]))
            scales = [np.full(len(part), float(fold["candidate_scale_f"])) for part in partitions]
            learned_cal, baseline_cal = predict_head(model, matrices[1], centers[1], scales[1])
            calibration_labels = np.asarray([item["label"] for item in partitions[1]])
            blend, candidates = choose_blend(
                learned_cal, baseline_cal, calibration_labels,
                [item["date"] for item in partitions[1]],
            )
            learned_test, baseline_test = predict_head(model, matrices[2], centers[2], scales[2])
            candidate_test = (1.0 - blend) * baseline_test + blend * learned_test
            test_labels = np.asarray([item["label"] for item in partitions[2]])
            candidate_crps = crps_rows(candidate_test, test_labels)
            baseline_discrete_crps = crps_rows(baseline_test, test_labels)
            importance = sorted(
                zip(HEAD_FEATURE_NAMES, model.feature_importances_, strict=True),
                key=lambda item: item[1], reverse=True,
            )
            fold_output.append({
                "station": station, "fold_id": int(fold["fold_id"]),
                "selected_candidate_weight": blend, "calibration_candidates": candidates,
                "training_rows": len(partitions[0]), "calibration_rows": len(partitions[1]),
                "test_rows": len(partitions[2]), "classes": [int(value) for value in model.classes_],
                "feature_importance": [{"feature": name, "importance": float(value)} for name, value in importance],
                "imputation_medians": {name: float(value) for name, value in zip(HEAD_FEATURE_NAMES, medians, strict=True)},
            })
            for index, (item, center) in enumerate(zip(partitions[2], centers[2], strict=True)):
                key = (station, item["time"])
                frozen = c1_predictions[key]
                if int(frozen["fold_id"]) != int(fold["fold_id"]):
                    raise HeadError("fold identity mismatch")
                for observed, expected in (
                    (center, float(frozen["c1_location_f"])),
                    (item["label"], float(frozen["label_max_temp_f"])),
                    (fold["candidate_scale_f"], float(frozen["c1_scale_f"])),
                ):
                    if not math.isclose(float(observed), float(expected), abs_tol=5e-9):
                        raise HeadError("frozen C1 reconstruction mismatch")
                pmf = candidate_test[index]
                discrete = baseline_test[index]
                expected_temperature = float(pmf @ SUPPORT)
                if not math.isclose(expected_temperature, float(center), abs_tol=1e-9):
                    raise HeadError("test center changed")
                output.append({
                    "station": station, "date": item["date"], "decision_time_utc": item["time"],
                    "fold_id": int(fold["fold_id"]), "local_time_band": local_band(station, item["time"]),
                    "label_max_temp_f": float(item["label"]), "c1_location_f": float(center),
                    "c1_scale_f": float(fold["candidate_scale_f"]), "selected_candidate_weight": blend,
                    "integer_support_min_f": int(SUPPORT[0]), "integer_support_max_f": int(SUPPORT[-1]),
                    "candidate_expected_temp_f": expected_temperature,
                    "candidate_integer_probabilities": encode(pmf),
                    "discrete_centered_logistic_probabilities": encode(discrete),
                    "c1": float(frozen["c1_crps_degf"]), "candidate": float(candidate_crps[index]),
                    "discrete_centered_logistic": float(baseline_discrete_crps[index]),
                })
                assigned.add(key)
    if assigned != set(c1_predictions) or len(output) != 44_367:
        raise HeadError(f"test assignment mismatch: {len(assigned)}")

    weather = bootstrap_comparison(output, ["c1", "candidate", "discrete_centered_logistic"])
    market_source = {}
    with gzip.open(market_path, "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            market_source[(row["station"], row["decision_time_utc"])] = row
    market_rows = []
    by_key = {(row["station"], row["decision_time_utc"]): row for row in output}
    for key, source in market_source.items():
        predicted = by_key[key]
        candidate_probability = contract_probabilities(decode(predicted["candidate_integer_probabilities"]), source)
        discrete_probability = contract_probabilities(decode(predicted["discrete_centered_logistic_probabilities"]), source)
        winner_index = int(source["winner_index"])
        c1_probability = decode(source["c1_fixed_probabilities"])
        market_probability = decode(source["market_probabilities"])
        market_rows.append({
            "station": source["station"], "date": source["event_local_date"],
            "decision_time_utc": source["decision_time_utc"], "local_time_band": source["local_time_band"],
            "winner_type": source["winner_type"], "match_type": source["match_type"], "winner": winner_index,
            "c1_probability": c1_probability, "candidate_probability": candidate_probability,
            "market_probability": market_probability, "discrete_probability": discrete_probability,
            "c1": rps(c1_probability, winner_index), "candidate": rps(candidate_probability, winner_index),
            "market": rps(market_probability, winner_index),
            "discrete_centered_logistic": rps(discrete_probability, winner_index),
        })
    if len(market_rows) != 31_412:
        raise HeadError("market population changed")

    fields = ["c1", "candidate", "market", "discrete_centered_logistic"]
    overall_market = bootstrap_comparison(market_rows, fields)
    if not math.isclose(overall_market["scores"]["c1"], 0.08820384644044978, abs_tol=1e-12):
        raise HeadError("authoritative C1 RPS was not reproduced")
    sections = {}
    for field in ("local_time_band", "station", "winner_type", "match_type"):
        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in market_rows:
            grouped[str(row[field])].append(row)
        sections[field] = {name: bootstrap_comparison(values, fields) for name, values in sorted(grouped.items())}
    calibration = {
        "overall": {
            "c1": calibration_rmse(market_rows, "c1_probability"),
            "candidate": calibration_rmse(market_rows, "candidate_probability"),
            "market": calibration_rmse(market_rows, "market_probability"),
        },
        "14_or_later": {
            "c1": calibration_rmse([row for row in market_rows if row["local_time_band"] == "14_or_later"], "c1_probability"),
            "candidate": calibration_rmse([row for row in market_rows if row["local_time_band"] == "14_or_later"], "candidate_probability"),
            "market": calibration_rmse([row for row in market_rows if row["local_time_band"] == "14_or_later"], "market_probability"),
        },
    }
    station_results = sections["station"]
    late = sections["local_time_band"]["14_or_later"]
    gates = {
        "weather_crps_ci_below_zero": weather["candidate_minus_c1_ci95"][1] < 0,
        "bracket_rps_ci_below_zero": overall_market["candidate_minus_c1_ci95"][1] < 0,
        "six_of_eight_station_point_improvements": sum(value["candidate_minus_c1"] < 0 for value in station_results.values()) >= 6,
        "no_station_ci_wholly_worse": all(value["candidate_minus_c1_ci95"][0] <= 0 for value in station_results.values()),
        "late_rps_improves": late["candidate_minus_c1"] < 0,
        "late_calibration_not_worse": calibration["14_or_later"]["candidate"] <= calibration["14_or_later"]["c1"],
        "pmf_and_center_invariants": True,
    }
    metrics = {
        "schema_version": 1, "experiment_id": "settlement_aware_discrete_head_v1",
        "status": "PASS" if all(gates.values()) else "REJECT", "gates": gates,
        "weather_crps": weather, "market_bracket_rps": overall_market,
        "market_slices": sections, "calibration_rmse": calibration,
        "training_target_clipped_rows": clipped_targets,
        "feature_names": HEAD_FEATURE_NAMES,
        "market_values_used_in_fit_or_selection": False,
        "limitations": [
            "Retrospective outcome-exposed evaluation; no production promotion.",
            "Historical LAV receipt timing remains assumed.",
            "Kalshi midpoint comparison is informational and not executable.",
        ],
    }
    out = repo / REPORT
    prediction_output = out / "predictions.csv.gz"
    write_rows(prediction_output, output)
    write_json(out / "folds.json", fold_output)
    metrics["artifacts"] = {
        "predictions": {"rows": len(output), "bytes": prediction_output.stat().st_size, "sha256": digest(prediction_output)},
        "folds": {"bytes": (out / "folds.json").stat().st_size, "sha256": digest(out / "folds.json")},
    }
    write_json(out / "METRICS.json", metrics)
    print(json.dumps({
        "status": metrics["status"], "weather_candidate_minus_c1": weather["candidate_minus_c1"],
        "market_candidate_minus_c1": overall_market["candidate_minus_c1"],
        "late_candidate_minus_c1": late["candidate_minus_c1"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
