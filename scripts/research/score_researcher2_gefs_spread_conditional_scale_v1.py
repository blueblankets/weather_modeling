"""One-shot, existing-data test of GEFS peak-time IQR as a #53 scale input.

The scorer reads only hash-pinned Git blobs. ``--preflight-only`` reads keys
and the feature column, never label/outcome columns. A development score can
run only after the registry, scorer, and focused tests match committed HEAD;
the exclusive attempt marker prevents a second score after a failure or run.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import math
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
EXPERIMENT = "researcher2_gefs_spread_conditional_scale_v1"
SPEC_PATH = ROOT / "experiments/registry" / f"{EXPERIMENT}.json"
TEST_PATH = ROOT / "tests/test_researcher2_gefs_spread_conditional_scale_v1.py"
OUT = ROOT / "reports/research" / EXPERIMENT / "scored"
FEATURE = "gefs_member_peak_time_iqr_hours"
RAW_KEY = ["station", "event_local_date", "decision_time_utc"]
KEY = ["station", "event_local_date", "_decision_epoch_ns"]
STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
GRID = np.arange(40, 111, dtype=float)
EXPECTED_ROWS = {"baseline": 42657, "features": 1332318, "benchmark": 31412}
EXPECTED_OVERLAP = {"benchmark_model": 29979, "benchmark_c1_fallback": 1433}
EXPECTED_STATION_DATES = {"baseline": 814, "benchmark": 840}
MIN_FEATURE_STATION_DATES = 200
MIN_FEATURE_STATIONS = 6
BOOTSTRAP_DRAWS = 4000
BOOTSTRAP_SEED = 20261105

SOURCE_PATHS = {
    "baseline": "reports/research/researcher7_prequential_width_v1/scored/predictions.csv.gz",
    "features": "reports/research/gefs_member_shape_timing_v1/gefs_member_shape_timing.csv.gz",
    "benchmark": "reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz",
    "rules": "configs/intraday_settlement_window_rules_v1.json",
}


class ExperimentError(RuntimeError):
    """Raised when immutable inputs or the frozen scoring protocol do not match."""


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def git_bytes(commit: str, path: str) -> bytes:
    try:
        return subprocess.check_output(
            ["git", "-C", str(ROOT), "show", f"{commit}:{path}"],
            stderr=subprocess.PIPE,
        )
    except subprocess.CalledProcessError as exc:
        message = exc.stderr.decode(errors="replace") if exc.stderr else str(exc)
        raise ExperimentError(f"cannot read pinned Git input {commit}:{path}: {message}") from exc


def load_spec() -> dict[str, Any]:
    spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
    if spec.get("experiment_id") != EXPERIMENT or spec.get("search_limit") != 1:
        raise ExperimentError("registry identity or fixed search limit changed")
    if spec.get("state") != "frozen_before_development_scoring":
        raise ExperimentError("registry is not frozen before scoring")
    return spec


def source_specs(spec: dict[str, Any]) -> dict[str, dict[str, Any]]:
    by_path = {entry["path"]: entry for entry in spec["allowed_datasets"]}
    if set(by_path) != set(SOURCE_PATHS.values()):
        raise ExperimentError("registry source paths differ from the frozen scorer inputs")
    return {name: by_path[path] for name, path in SOURCE_PATHS.items()}


def load_pinned_bytes(spec: dict[str, Any]) -> dict[str, bytes]:
    result: dict[str, bytes] = {}
    for name, source in source_specs(spec).items():
        materialized = source.get("materialized_path")
        if materialized:
            materialized_path = (ROOT / materialized).resolve()
            if ROOT.resolve() not in materialized_path.parents:
                raise ExperimentError(f"materialized input escapes repository root: {materialized}")
            payload = materialized_path.read_bytes()
        else:
            payload = git_bytes(source["commit"], source["path"])
        digest = sha256_bytes(payload)
        if digest != source["sha256"]:
            raise ExperimentError(
                f"{name} source hash mismatch: expected {source['sha256']}, got {digest}"
            )
        result[name] = payload
    return result


def csv_bytes(payload: bytes, *, usecols: list[str] | None = None) -> pd.DataFrame:
    return pd.read_csv(io.BytesIO(payload), compression="gzip", usecols=usecols)


def canonical_keys(frame: pd.DataFrame) -> pd.DataFrame:
    missing = set(RAW_KEY) - set(frame.columns)
    if missing:
        raise ExperimentError(f"source key columns missing: {sorted(missing)}")
    out = frame.copy()
    out["station"] = out["station"].astype(str).str.upper()
    out["event_local_date"] = pd.to_datetime(
        out["event_local_date"], errors="raise"
    ).dt.strftime("%Y-%m-%d")
    decisions = pd.to_datetime(out["decision_time_utc"], utc=True, errors="raise")
    if decisions.isna().any():
        raise ExperimentError("decision_time_utc contains missing values")
    out["_decision_epoch_ns"] = decisions.astype("int64")
    return out.drop(columns="decision_time_utc")


def with_output_decision_time(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    out["decision_time_utc"] = pd.to_datetime(
        out["_decision_epoch_ns"], unit="ns", utc=True
    ).dt.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    return out


def assert_unique_keys(frame: pd.DataFrame, name: str, expected_rows: int | None = None) -> None:
    if expected_rows is not None and len(frame) != expected_rows:
        raise ExperimentError(f"{name} row count mismatch: {len(frame)} != {expected_rows}")
    if frame.duplicated(KEY).any():
        raise ExperimentError(f"{name} has duplicate station/date/decision keys")
    unknown = set(frame["station"]) - set(STATIONS)
    if unknown:
        raise ExperimentError(f"{name} contains unknown stations: {sorted(unknown)}")


def key_only_preflight(blobs: dict[str, bytes]) -> dict[str, Any]:
    """Validate identities, schema, and joins without loading outcome columns."""
    baseline = canonical_keys(csv_bytes(blobs["baseline"], usecols=RAW_KEY))
    features = canonical_keys(csv_bytes(blobs["features"], usecols=RAW_KEY + [FEATURE]))
    benchmark = canonical_keys(csv_bytes(blobs["benchmark"], usecols=RAW_KEY))
    assert_unique_keys(baseline, "#53 baseline", EXPECTED_ROWS["baseline"])
    assert_unique_keys(features, "GEFS feature sidecar", EXPECTED_ROWS["features"])
    assert_unique_keys(benchmark, "corrected benchmark", EXPECTED_ROWS["benchmark"])
    date_counts = {
        "baseline": int(baseline[["station", "event_local_date"]].drop_duplicates().shape[0]),
        "benchmark": int(benchmark[["station", "event_local_date"]].drop_duplicates().shape[0]),
    }
    if date_counts != EXPECTED_STATION_DATES:
        raise ExperimentError(f"station-date population changed: {date_counts}")

    feature_values = pd.to_numeric(features[FEATURE], errors="coerce")
    invalid_feature = features[FEATURE].notna() & (
        feature_values.isna() | ~np.isfinite(feature_values.to_numpy(dtype=float))
    )
    if invalid_feature.any():
        raise ExperimentError("GEFS feature contains nonfinite or nonnumeric nonmissing values")
    weather_join = baseline[KEY].merge(
        features[KEY + [FEATURE]], on=KEY, how="left", validate="one_to_one"
    )
    market_join = benchmark[KEY].merge(
        baseline[KEY], on=KEY, how="left", validate="one_to_one", indicator=True
    )
    overlap = int((market_join["_merge"] == "both").sum())
    fallback = int((market_join["_merge"] == "left_only").sum())
    if overlap != EXPECTED_OVERLAP["benchmark_model"] or fallback != EXPECTED_OVERLAP["benchmark_c1_fallback"]:
        raise ExperimentError(
            f"benchmark/#53 overlap changed: model={overlap}, C1 fallback={fallback}"
        )
    return {
        "status": "PASS_KEY_ONLY_NO_LABELS_OR_OUTCOMES_READ",
        "rows": {"baseline": len(baseline), "features": len(features), "benchmark": len(benchmark)},
        "station_dates": date_counts,
        "benchmark_overlap_with_53": overlap,
        "benchmark_c1_fallback": fallback,
        "weather_keys_with_feature": int(weather_join[FEATURE].notna().sum()),
        "weather_feature_missing": int(weather_join[FEATURE].isna().sum()),
        "source_hashes": {name: sha256_bytes(payload) for name, payload in blobs.items()},
    }


@dataclass(frozen=True)
class ContractArrays:
    kinds: np.ndarray
    floors: np.ndarray
    caps: np.ndarray

    def subset(self, indices: np.ndarray) -> "ContractArrays":
        return ContractArrays(self.kinds[indices], self.floors[indices], self.caps[indices])


def parse_contract_arrays(frame: pd.DataFrame) -> ContractArrays:
    kind_rows = [str(value).split("|") for value in frame["contract_strike_types"]]
    floor_rows = [str(value).split("|") for value in frame["contract_floor_strikes"]]
    cap_rows = [str(value).split("|") for value in frame["contract_cap_strikes"]]
    if any(len(row) != 6 for row in kind_rows + floor_rows + cap_rows):
        raise ExperimentError("benchmark contract ladder is not a six-bracket partition")
    kinds = np.asarray(kind_rows, dtype=object)
    floors = np.full((len(frame), 6), np.nan, dtype=float)
    caps = np.full((len(frame), 6), np.nan, dtype=float)
    for i, (kind_row, floor_row, cap_row) in enumerate(zip(kind_rows, floor_rows, cap_rows, strict=True)):
        if kind_row != ["less", "between", "between", "between", "between", "greater"]:
            raise ExperimentError("unexpected contract ordering or type")
        for j, (kind, floor, cap) in enumerate(zip(kind_row, floor_row, cap_row, strict=True)):
            if floor:
                floors[i, j] = float(floor)
            if cap:
                caps[i, j] = float(cap)
            if kind == "less" and not np.isfinite(caps[i, j]):
                raise ExperimentError("lower-tail contract lacks a cap strike")
            if kind == "between" and not (np.isfinite(floors[i, j]) and np.isfinite(caps[i, j])):
                raise ExperimentError("interior contract lacks a floor or cap strike")
            if kind == "greater" and not np.isfinite(floors[i, j]):
                raise ExperimentError("upper-tail contract lacks a floor strike")
    return ContractArrays(kinds, floors, caps)


def logistic_survival(location: np.ndarray, scale: np.ndarray, threshold: np.ndarray) -> np.ndarray:
    location = np.asarray(location, dtype=float)
    scale = np.asarray(scale, dtype=float)
    threshold = np.asarray(threshold, dtype=float)
    if location.shape != scale.shape or location.ndim != 1 or threshold.shape != location.shape:
        raise ValueError("location, scale, and threshold must be equal-length 1D arrays")
    if not (np.isfinite(location).all() and np.isfinite(scale).all() and (scale > 0).all()):
        raise ValueError("location/scale contains invalid values")
    logits = np.clip((location - threshold) / scale, -40.0, 40.0)
    return 1.0 / (1.0 + np.exp(-logits))


def bracket_probabilities(
    location: np.ndarray, scale: np.ndarray, contracts: ContractArrays
) -> np.ndarray:
    location = np.asarray(location, dtype=float)
    scale = np.asarray(scale, dtype=float)
    if contracts.kinds.shape != (len(location), 6):
        raise ValueError("contract rows do not align with forecast rows")
    probabilities = np.zeros((len(location), 6), dtype=float)
    for j in range(6):
        kind = contracts.kinds[:, j]
        lower = kind == "less"
        interior = kind == "between"
        upper = kind == "greater"
        if lower.any():
            probabilities[lower, j] = 1.0 - logistic_survival(
                location[lower], scale[lower], contracts.caps[lower, j]
            )
        if interior.any():
            probabilities[interior, j] = logistic_survival(
                location[interior], scale[interior], contracts.floors[interior, j]
            ) - logistic_survival(
                location[interior], scale[interior], contracts.caps[interior, j] + 1.0
            )
        if upper.any():
            probabilities[upper, j] = logistic_survival(
                location[upper], scale[upper], contracts.floors[upper, j] + 1.0
            )
    if not np.isfinite(probabilities).all() or np.min(probabilities) < -1e-12:
        raise ExperimentError("D011 bracket probabilities are invalid")
    if np.max(np.abs(probabilities.sum(axis=1) - 1.0)) > 1e-10:
        raise ExperimentError("D011 bracket probabilities do not normalize")
    return probabilities


def ranked_probability_score(probabilities: np.ndarray, winner_index: np.ndarray) -> np.ndarray:
    probabilities = np.asarray(probabilities, dtype=float)
    winner_index = np.asarray(winner_index, dtype=int)
    if probabilities.ndim != 2 or probabilities.shape[1] != 6 or len(winner_index) != len(probabilities):
        raise ValueError("RPS inputs must contain six brackets and one winner per row")
    if (winner_index < 0).any() or (winner_index >= 6).any():
        raise ValueError("winner_index is outside the six-bracket range")
    cumulative = np.cumsum(probabilities, axis=1)[:, :5]
    observed_cumulative = winner_index[:, None] <= np.arange(5)[None, :]
    return np.mean((cumulative - observed_cumulative) ** 2, axis=1)


def threshold_crps(location: np.ndarray, scale: np.ndarray, labels: np.ndarray) -> np.ndarray:
    location = np.asarray(location, dtype=float)
    scale = np.asarray(scale, dtype=float)
    labels = np.asarray(labels, dtype=float)
    logits = np.clip((location[:, None] - GRID[None, :]) / scale[:, None], -40.0, 40.0)
    survival = 1.0 / (1.0 + np.exp(-logits))
    truth = labels[:, None] >= GRID[None, :]
    return np.sum((survival - truth) ** 2, axis=1)


def adjusted_scale(
    base_scale: np.ndarray,
    feature: np.ndarray,
    beta: float,
    train_mean: float,
    train_sd: float,
) -> np.ndarray:
    base_scale = np.asarray(base_scale, dtype=float)
    feature = np.asarray(feature, dtype=float)
    if base_scale.shape != feature.shape or (base_scale <= 0).any() or not np.isfinite(base_scale).all():
        raise ValueError("invalid base scale or feature shape")
    result = base_scale.copy()
    valid = np.isfinite(feature)
    if beta != 0.0 and valid.any() and math.isfinite(train_sd) and train_sd > 0:
        z = np.clip((feature[valid] - train_mean) / train_sd, -3.0, 3.0)
        result[valid] = base_scale[valid] * np.exp(float(beta) * z)
    if not np.isfinite(result).all() or (result <= 0).any():
        raise ExperimentError("candidate scale is not finite and positive")
    return result


def station_date_estimate(frame: pd.DataFrame, column: str) -> float:
    daily = frame.groupby(["station", "event_local_date"], as_index=False)[column].mean()
    station_means = daily.groupby("station")[column].mean()
    return float(station_means.mean())


def fit_objective(frame: pd.DataFrame, rps: np.ndarray) -> float:
    scored = frame[["station", "event_local_date"]].copy()
    scored["rps"] = rps
    daily = scored.groupby(["station", "event_local_date"], as_index=False)["rps"].mean()
    return float(daily.groupby("station")["rps"].mean().mean())


def choose_beta(
    train: pd.DataFrame,
    contract_arrays: ContractArrays,
    beta_grid: list[float],
) -> dict[str, Any]:
    feature = train[FEATURE].to_numpy(dtype=float)
    valid = np.isfinite(feature)
    support_dates = int(train.loc[valid, ["station", "event_local_date"]].drop_duplicates().shape[0])
    support_stations = int(train.loc[valid, "station"].nunique())
    record: dict[str, Any] = {
        "train_rows": int(len(train)),
        "feature_rows": int(valid.sum()),
        "feature_station_dates": support_dates,
        "feature_stations": support_stations,
        "beta": 0.0,
        "train_mean": 0.0,
        "train_sd": 1.0,
        "fit_rps": None,
        "fit_status": "INSUFFICIENT_SUPPORT_EXACT_53_FALLBACK",
    }
    if support_dates < MIN_FEATURE_STATION_DATES or support_stations < MIN_FEATURE_STATIONS:
        return record
    mean = float(np.mean(feature[valid]))
    sd = float(np.std(feature[valid], ddof=0))
    if not math.isfinite(sd) or sd <= 1e-12:
        record["fit_status"] = "ZERO_FEATURE_VARIANCE_EXACT_53_FALLBACK"
        return record
    loc = train["prequential_location_f"].to_numpy(dtype=float)
    base = train["candidate_scale_f"].to_numpy(dtype=float)
    winners = train["winner_index"].to_numpy(dtype=int)
    indices = train.index.to_numpy(dtype=int)
    best: tuple[float, float, float] | None = None
    for beta in beta_grid:
        scale = adjusted_scale(base, feature, float(beta), mean, sd)
        probs = bracket_probabilities(loc, scale, contract_arrays.subset(indices))
        objective = fit_objective(train, ranked_probability_score(probs, winners))
        choice = (objective, abs(float(beta)), float(beta))
        if best is None or choice < best:
            best = choice
    assert best is not None
    record.update(
        beta=best[2], train_mean=mean, train_sd=sd, fit_rps=best[0], fit_status="FIT_OK"
    )
    return record


def settlement_label_availability(
    frame: pd.DataFrame, offsets_minutes: dict[str, int]
) -> pd.Series:
    offsets = frame["station"].map(offsets_minutes)
    if offsets.isna().any():
        raise ExperimentError("fixed-LST offset is missing for a benchmark station")
    event_start_utc = pd.to_datetime(frame["event_local_date"], utc=True, errors="raise")
    # Event date 00:00 LST through next date 00:00 LST, then seven full days.
    return event_start_utc + pd.Timedelta(days=8) - pd.to_timedelta(offsets.astype(int), unit="m")


def build_coefficients(
    weather: pd.DataFrame,
    market: pd.DataFrame,
    contract_arrays: ContractArrays,
    beta_grid: list[float],
) -> dict[str, dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    target_days = sorted(weather["_target_utc_day"].drop_duplicates())
    exact = market.loc[market["_model_present"]].copy()
    for target_day in target_days:
        eligible = exact["_label_available_utc"] <= target_day
        train = exact.loc[eligible]
        record = choose_beta(train, contract_arrays, beta_grid) if len(train) else {
            "train_rows": 0, "feature_rows": 0, "feature_station_dates": 0,
            "feature_stations": 0, "beta": 0.0, "train_mean": 0.0,
            "train_sd": 1.0, "fit_rps": None,
            "fit_status": "NO_PAST_LABELS_EXACT_53_FALLBACK",
        }
        record["target_utc_date"] = target_day.strftime("%Y-%m-%d")
        record["eligible_label_cutoff_utc"] = target_day.isoformat()
        rows[record["target_utc_date"]] = record
    return rows


def read_full_frames(blobs: dict[str, bytes], spec: dict[str, Any]) -> tuple[pd.DataFrame, pd.DataFrame, ContractArrays]:
    baseline_cols = RAW_KEY + [
        "fold_id", "local_time", "band", "label_f", "prequential_location_f",
        "candidate_scale_f", "composite_crps_f",
    ]
    base = canonical_keys(csv_bytes(blobs["baseline"], usecols=baseline_cols))
    assert_unique_keys(base, "#53 baseline", EXPECTED_ROWS["baseline"])
    base["_target_utc_day"] = pd.to_datetime(
        base["_decision_epoch_ns"], unit="ns", utc=True
    ).dt.normalize()
    base["prequential_location_f"] = pd.to_numeric(base["prequential_location_f"], errors="raise")
    base["candidate_scale_f"] = pd.to_numeric(base["candidate_scale_f"], errors="raise")
    base["label_f"] = pd.to_numeric(base["label_f"], errors="raise")
    base["composite_crps_f"] = pd.to_numeric(base["composite_crps_f"], errors="raise")
    if not set(base["station"]) == set(STATIONS):
        raise ExperimentError("#53 station population changed")
    if base.groupby(["station", "event_local_date"]).ngroups != EXPECTED_STATION_DATES["baseline"]:
        raise ExperimentError("#53 station-date population changed")
    if base.groupby(["station", "fold_id"]).ngroups != 28:
        raise ExperimentError("#53 station-fold population changed")

    feature = canonical_keys(csv_bytes(blobs["features"], usecols=RAW_KEY + [FEATURE]))
    assert_unique_keys(feature, "GEFS feature sidecar", EXPECTED_ROWS["features"])
    feature[FEATURE] = pd.to_numeric(feature[FEATURE], errors="coerce")
    weather = base.merge(feature[KEY + [FEATURE]], on=KEY, how="left", validate="one_to_one")
    if len(weather) != EXPECTED_ROWS["baseline"]:
        raise ExperimentError("weather feature join changed the frozen #53 population")

    market_cols = RAW_KEY + [
        "local_time_band", "winner_index", "winner_type", "contract_strike_types",
        "contract_floor_strikes", "contract_cap_strikes", "c1_location_f", "c1_scale_f",
        "c1_fixed_probabilities", "c1_fixed_rps", "market_probabilities", "market_rps",
    ]
    market = canonical_keys(csv_bytes(blobs["benchmark"], usecols=market_cols))
    assert_unique_keys(market, "corrected benchmark", EXPECTED_ROWS["benchmark"])
    market["_target_utc_day"] = pd.to_datetime(
        market["_decision_epoch_ns"], unit="ns", utc=True
    ).dt.normalize()
    market["winner_index"] = pd.to_numeric(market["winner_index"], errors="raise").astype(int)
    for column in ("c1_location_f", "c1_scale_f", "c1_fixed_rps", "market_rps"):
        market[column] = pd.to_numeric(market[column], errors="raise")
    market = market.merge(
        weather[KEY + ["prequential_location_f", "candidate_scale_f", FEATURE]],
        on=KEY, how="left", validate="one_to_one", indicator="_model_merge",
    )
    market["_model_present"] = market["_model_merge"] == "both"
    market = market.drop(columns="_model_merge").reset_index(drop=True)
    if int(market["_model_present"].sum()) != EXPECTED_OVERLAP["benchmark_model"]:
        raise ExperimentError("full score #53 overlap differs from key-only preflight")
    if int((~market["_model_present"]).sum()) != EXPECTED_OVERLAP["benchmark_c1_fallback"]:
        raise ExperimentError("full score C1 fallback population differs from key-only preflight")
    if market.groupby(["station", "event_local_date"]).ngroups != EXPECTED_STATION_DATES["benchmark"]:
        raise ExperimentError("corrected benchmark station-date population changed")

    offsets = {
        station: int(value["standard_utc_offset_minutes"])
        for station, value in json.loads(blobs["rules"].decode("utf-8"))["rules"].items()
    }
    market["_label_available_utc"] = settlement_label_availability(market, offsets)
    contracts = parse_contract_arrays(market)
    return weather, market, contracts


def decode_probability_vectors(values: pd.Series, name: str) -> np.ndarray:
    rows = [str(value).split("|") for value in values]
    if any(len(row) != 6 for row in rows):
        raise ExperimentError(f"{name} does not contain six bracket probabilities")
    result = np.asarray(rows, dtype=float)
    if not np.isfinite(result).all() or np.min(result) < -1e-10:
        raise ExperimentError(f"{name} contains invalid probabilities")
    if np.max(np.abs(result.sum(axis=1) - 1.0)) > 1e-7:
        raise ExperimentError(f"{name} probabilities do not normalize")
    return result


def stratified_bootstrap_ci(daily: pd.DataFrame, column: str) -> list[float]:
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    draws = np.zeros(BOOTSTRAP_DRAWS, dtype=float)
    stations = sorted(daily["station"].unique())
    for station in stations:
        values = daily.loc[daily["station"] == station, column].to_numpy(dtype=float)
        if len(values) == 0:
            raise ExperimentError(f"no station-date evidence for {station}")
        samples = values[rng.integers(0, len(values), size=(BOOTSTRAP_DRAWS, len(values)))].mean(axis=1)
        draws += samples / len(stations)
    return [float(value) for value in np.quantile(draws, [0.025, 0.975])]


def grouped_diagnostics(frame: pd.DataFrame, group: str, columns: list[str]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for value, chunk in frame.groupby(group, dropna=False, sort=True):
        result[str(value)] = {
            "rows": int(len(chunk)),
            **{column: station_date_estimate(chunk, column) for column in columns},
        }
    return result


def score_once(
    weather: pd.DataFrame,
    market: pd.DataFrame,
    contracts: ContractArrays,
    spec: dict[str, Any],
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    beta_grid = [float(value) for value in spec["fixed_beta_grid"]]
    if len(beta_grid) != 21 or beta_grid != [round(x, 2) for x in np.arange(-0.5, 0.5001, 0.05)]:
        raise ExperimentError("fixed beta search grid differs from the registry")
    coefficients = build_coefficients(weather, market, contracts, beta_grid)
    date_keys = weather["_target_utc_day"].dt.strftime("%Y-%m-%d")
    beta = date_keys.map(lambda value: coefficients[value]["beta"]).to_numpy(dtype=float)
    base_scale = weather["candidate_scale_f"].to_numpy(dtype=float)
    feature_values = weather[FEATURE].to_numpy(dtype=float)
    candidate_scale = base_scale.copy()
    for target_date in sorted(set(date_keys)):
        mask = date_keys.to_numpy() == target_date
        record = coefficients[target_date]
        if record["fit_status"] == "FIT_OK":
            candidate_scale[mask] = adjusted_scale(
                base_scale[mask], feature_values[mask], record["beta"],
                record["train_mean"], record["train_sd"],
            )
    weather["beta"] = beta
    weather["baseline_scale_f"] = base_scale
    weather["candidate_scale_f"] = candidate_scale
    weather["baseline_crps_f"] = threshold_crps(
        weather["prequential_location_f"].to_numpy(dtype=float),
        base_scale,
        weather["label_f"].to_numpy(dtype=float),
    )
    weather["candidate_crps_f"] = threshold_crps(
        weather["prequential_location_f"].to_numpy(dtype=float),
        candidate_scale,
        weather["label_f"].to_numpy(dtype=float),
    )
    weather["delta_crps_f"] = weather["candidate_crps_f"] - weather["baseline_crps_f"]
    baseline_error = float(np.max(np.abs(
        weather["baseline_crps_f"].to_numpy(dtype=float)
        - weather["composite_crps_f"].to_numpy(dtype=float)
    )))
    if not math.isfinite(baseline_error) or baseline_error > 1e-6:
        raise ExperimentError(f"#53 CRPS reproduction mismatch: {baseline_error}")

    market["beta"] = market["_target_utc_day"].dt.strftime("%Y-%m-%d").map(
        lambda value: coefficients.get(value, {}).get("beta", 0.0)
    ).astype(float)
    market_base_location = np.where(
        market["_model_present"], market["prequential_location_f"], market["c1_location_f"]
    ).astype(float)
    market_base_scale = np.where(
        market["_model_present"], market["candidate_scale_f"], market["c1_scale_f"]
    ).astype(float)
    market_candidate_scale = market_base_scale.copy()
    exact_indices = np.flatnonzero(market["_model_present"].to_numpy())
    exact = market.iloc[exact_indices]
    for target_date in sorted(set(exact["_target_utc_day"].dt.strftime("%Y-%m-%d"))):
        local_mask = exact["_target_utc_day"].dt.strftime("%Y-%m-%d").to_numpy() == target_date
        row_indices = exact_indices[local_mask]
        record = coefficients.get(target_date, {"beta": 0.0, "train_mean": 0.0, "train_sd": 1.0,
                                                "fit_status": "NO_TARGET_DAY_FALLBACK"})
        if record["fit_status"] == "FIT_OK":
            market_candidate_scale[row_indices] = adjusted_scale(
                market_base_scale[row_indices],
                market.iloc[row_indices][FEATURE].to_numpy(dtype=float),
                record["beta"], record["train_mean"], record["train_sd"],
            )
    market["baseline_scale_f"] = market_base_scale
    market["candidate_scale_f"] = market_candidate_scale
    market["forecast_location_f"] = market_base_location
    winner = market["winner_index"].to_numpy(dtype=int)
    c1_probs = decode_probability_vectors(market["c1_fixed_probabilities"], "frozen C1")
    midpoint_probs = decode_probability_vectors(market["market_probabilities"], "market midpoint")
    candidate_probs = bracket_probabilities(market_base_location, market_candidate_scale, contracts)
    baseline_probs = bracket_probabilities(market_base_location, market_base_scale, contracts)
    candidate_rps = ranked_probability_score(candidate_probs, winner)
    baseline_rps = ranked_probability_score(baseline_probs, winner)
    c1_rps = ranked_probability_score(c1_probs, winner)
    midpoint_rps = ranked_probability_score(midpoint_probs, winner)
    stored_c1_error = float(np.max(np.abs(c1_rps - market["c1_fixed_rps"].to_numpy(dtype=float))))
    stored_midpoint_error = float(np.max(np.abs(midpoint_rps - market["market_rps"].to_numpy(dtype=float))))
    if stored_c1_error > 1e-7 or stored_midpoint_error > 1e-7:
        raise ExperimentError(
            f"benchmark RPS reconstruction mismatch: C1={stored_c1_error}, midpoint={stored_midpoint_error}"
        )
    market["candidate_rps"] = candidate_rps
    market["baseline_rps"] = baseline_rps
    market["c1_rps_recomputed"] = c1_rps
    market["midpoint_rps_recomputed"] = midpoint_rps
    market["delta_rps"] = candidate_rps - baseline_rps
    market["candidate_probabilities"] = ["|".join(f"{p:.12g}" for p in row) for row in candidate_probs]
    market["baseline_probabilities"] = ["|".join(f"{p:.12g}" for p in row) for row in baseline_probs]

    weather_daily = weather.groupby(["station", "event_local_date"], as_index=False)[
        ["baseline_crps_f", "candidate_crps_f", "delta_crps_f"]
    ].mean()
    market_daily = market.groupby(["station", "event_local_date"], as_index=False)[
        ["baseline_rps", "candidate_rps", "delta_rps", "midpoint_rps_recomputed", "c1_rps_recomputed"]
    ].mean()
    market_station = {
        station: {
            "station_dates": int(len(chunk)),
            "baseline_rps": float(chunk["baseline_rps"].mean()),
            "candidate_rps": float(chunk["candidate_rps"].mean()),
            "delta_rps": float(chunk["delta_rps"].mean()),
        }
        for station, chunk in market_daily.groupby("station", sort=True)
    }
    weather_station = {
        station: {
            "station_dates": int(len(chunk)),
            "baseline_crps_f": float(chunk["baseline_crps_f"].mean()),
            "candidate_crps_f": float(chunk["candidate_crps_f"].mean()),
            "delta_crps_f": float(chunk["delta_crps_f"].mean()),
        }
        for station, chunk in weather_daily.groupby("station", sort=True)
    }
    market_delta = station_date_estimate(market, "delta_rps")
    weather_delta = station_date_estimate(weather, "delta_crps_f")
    market_ci = stratified_bootstrap_ci(market_daily, "delta_rps")
    weather_ci = stratified_bootstrap_ci(weather_daily, "delta_crps_f")
    improved_stations = sum(value["delta_rps"] < 0 for value in market_station.values())
    worst_station_delta = max(value["delta_rps"] for value in market_station.values())
    if len(market_station) != 8 or len(weather_station) != 8:
        raise ExperimentError("one or more frozen stations disappeared from evaluation")

    if (
        market_delta <= -0.001 and market_ci[1] < 0 and improved_stations >= 6
        and worst_station_delta <= 0.010 and weather_delta <= 0.005
    ):
        verdict = "ADVANCE_FRESH_CONFIRMATION_ONLY"
    elif market_delta >= 0 or worst_station_delta > 0.010 or weather_delta > 0.005:
        verdict = "REJECT"
    else:
        verdict = "INCONCLUSIVE"

    market_primary = {
        "rows": int(len(market)),
        "station_dates": int(len(market_daily)),
        "baseline_rps": station_date_estimate(market, "baseline_rps"),
        "candidate_rps": station_date_estimate(market, "candidate_rps"),
        "candidate_minus_baseline_rps": market_delta,
        "paired_station_date_ci95": market_ci,
        "candidate_rps_vs_midpoint": station_date_estimate(market, "midpoint_rps_recomputed"),
        "c1_rps": station_date_estimate(market, "c1_rps_recomputed"),
        "stations_improved": improved_stations,
        "worst_station_delta_rps": worst_station_delta,
    }
    weather_secondary = {
        "rows": int(len(weather)),
        "station_dates": int(len(weather_daily)),
        "baseline_crps_f": station_date_estimate(weather, "baseline_crps_f"),
        "candidate_crps_f": station_date_estimate(weather, "candidate_crps_f"),
        "candidate_minus_baseline_crps_f": weather_delta,
        "paired_station_date_ci95_f": weather_ci,
    }
    beta_values = [row["beta"] for row in coefficients.values()]
    fit_rows = [row for row in coefficients.values() if row["fit_status"] == "FIT_OK"]
    metrics = {
        "experiment_id": EXPERIMENT,
        "board_task": 92,
        "status": "EXPOSED_ACIS_PROXY_DEVELOPMENT_ONLY",
        "verdict": verdict,
        "primary_market_rps": market_primary,
        "weather_crps_secondary": weather_secondary,
        "market_by_station": market_station,
        "weather_by_station": weather_station,
        "market_by_local_time_band": grouped_diagnostics(
            market.assign(delta_rps=market["delta_rps"]), "local_time_band",
            ["baseline_rps", "candidate_rps", "delta_rps", "midpoint_rps_recomputed"],
        ),
        "market_by_winner_type": grouped_diagnostics(
            market, "winner_type", ["baseline_rps", "candidate_rps", "delta_rps", "midpoint_rps_recomputed"],
        ),
        "weather_by_local_time_band": grouped_diagnostics(
            weather.assign(delta_crps_f=weather["delta_crps_f"]), "band",
            ["baseline_crps_f", "candidate_crps_f", "delta_crps_f"],
        ),
        "feature_coverage": {
            "weather_rows_with_feature": int(weather[FEATURE].notna().sum()),
            "weather_rows_missing_feature": int(weather[FEATURE].isna().sum()),
            "benchmark_rows_with_53": int(market["_model_present"].sum()),
            "benchmark_rows_c1_fallback": int((~market["_model_present"]).sum()),
            "benchmark_53_rows_missing_feature": int((market["_model_present"] & market[FEATURE].isna()).sum()),
        },
        "prequential_fit": {
            "target_utc_dates": len(coefficients),
            "dates_fit_ok": len(fit_rows),
            "dates_fallback": len(coefficients) - len(fit_rows),
            "beta_min": float(min(beta_values)) if beta_values else 0.0,
            "beta_max": float(max(beta_values)) if beta_values else 0.0,
            "beta_zero_dates": int(sum(value == 0.0 for value in beta_values)),
            "minimum_support_station_dates": MIN_FEATURE_STATION_DATES,
            "minimum_support_stations": MIN_FEATURE_STATIONS,
            "by_target_date": list(coefficients.values()),
        },
        "safety": {
            "all_station_rps_delta_at_most_plus_0p010": worst_station_delta <= 0.010,
            "weather_crps_delta_at_most_plus_0p005f": weather_delta <= 0.005,
            "all_bracket_probabilities_normalized": True,
            "all_31412_benchmark_rows_retained": len(market) == EXPECTED_ROWS["benchmark"],
            "all_42657_weather_rows_retained": len(weather) == EXPECTED_ROWS["baseline"],
        },
        "limitations": [
            "All ACIS labels and market outcomes are exposed retrospective development evidence.",
            "GEFS historical availability is based on assumed cycle timing, not certified historical receipts.",
            "The market midpoint is an informational comparator only; no executable quote, fees, fills, or trade decisions are evaluated.",
            "This result does not certify exact Kalshi settlement labels or production readiness.",
        ],
    }
    return weather, market, metrics


def assert_protocol_committed() -> str:
    head = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
    branch = subprocess.check_output(["git", "-C", str(ROOT), "branch", "--show-current"], text=True).strip()
    if branch != "codex/researcher2-gefs-spread-conditional-scale-v1":
        raise ExperimentError(f"wrong scoring branch: {branch}")
    materialized_feature = ROOT / "reports/research/researcher2_gefs_spread_conditional_scale_v1/inputs/gefs_member_shape_timing.csv.gz"
    for path in (SPEC_PATH, Path(__file__), TEST_PATH, materialized_feature):
        relative = path.resolve().relative_to(ROOT).as_posix()
        committed = git_bytes(head, relative)
        if committed != path.read_bytes():
            raise ExperimentError(f"protocol file differs from committed HEAD: {relative}")
    return head


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes((json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    temporary.replace(path)


def write_gzip_csv(path: Path, frame: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, filename="") as zipped:
            frame.to_csv(zipped, index=False, float_format="%.12g")
    temporary.replace(path)


def create_attempt_marker(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
        handle.write("\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--preflight-only", action="store_true")
    actions.add_argument("--score-once", action="store_true")
    args = parser.parse_args()
    spec = load_spec()
    blobs = load_pinned_bytes(spec)
    preflight = key_only_preflight(blobs)
    if args.preflight_only:
        print(json.dumps(preflight, indent=2, sort_keys=True))
        return

    protocol_head = assert_protocol_committed()
    OUT.mkdir(parents=True, exist_ok=True)
    attempt_path = OUT / "SCORING_ATTEMPT.json"
    attempt = {
        "experiment_id": EXPERIMENT,
        "status": "started",
        "protocol_commit": protocol_head,
        "source_hashes": preflight["source_hashes"],
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "key_only_preflight": preflight,
    }
    try:
        create_attempt_marker(attempt_path, attempt)
    except FileExistsError as exc:
        raise ExperimentError("the one-score attempt marker already exists; refusing a second score") from exc

    try:
        weather, market, contracts = read_full_frames(blobs, spec)
        weather, market, metrics = score_once(weather, market, contracts, spec)
        weather_columns = RAW_KEY + [FEATURE, "beta", "prequential_location_f", "baseline_scale_f", "candidate_scale_f",
                                     "baseline_crps_f", "candidate_crps_f", "delta_crps_f"]
        market_columns = RAW_KEY + ["local_time_band", "winner_index", "winner_type", "_model_present",
                                    FEATURE, "beta", "forecast_location_f", "baseline_scale_f",
                                    "candidate_scale_f", "baseline_rps",
                                    "candidate_rps", "midpoint_rps_recomputed", "c1_rps_recomputed",
                                    "delta_rps", "baseline_probabilities", "candidate_probabilities"]
        weather_path = OUT / "weather_predictions.csv.gz"
        market_path = OUT / "market_predictions.csv.gz"
        metrics_path = OUT / "metrics.json"
        write_gzip_csv(weather_path, with_output_decision_time(weather)[weather_columns])
        write_gzip_csv(market_path, with_output_decision_time(market)[market_columns])
        write_json(metrics_path, metrics)
        manifest = {
            "experiment_id": EXPERIMENT,
            "board_task": 92,
            "protocol_commit": protocol_head,
            "registry_sha256": sha256_file(SPEC_PATH),
            "scorer_sha256": sha256_file(Path(__file__)),
            "input_hashes": preflight["source_hashes"],
            "weather_predictions_sha256": sha256_file(weather_path),
            "market_predictions_sha256": sha256_file(market_path),
            "metrics_sha256": sha256_file(metrics_path),
            "weather_rows": len(weather),
            "market_rows": len(market),
            "score_attempts": 1,
            "new_data_collected": False,
            "production_qualified": False,
            "verdict": metrics["verdict"],
        }
        write_json(OUT / "manifest.json", manifest)
        attempt.update(status="complete", finished_at_utc=datetime.now(timezone.utc).isoformat())
        write_json(attempt_path, attempt)
        print(json.dumps({
            "verdict": metrics["verdict"],
            "primary_market_rps": metrics["primary_market_rps"],
            "weather_crps_secondary": metrics["weather_crps_secondary"],
            "outputs": str(OUT),
        }, indent=2, sort_keys=True))
    except Exception as exc:
        attempt.update(
            status="failed_no_retry",
            finished_at_utc=datetime.now(timezone.utc).isoformat(),
            error_type=type(exc).__name__,
            error=str(exc),
        )
        write_json(attempt_path, attempt)
        raise


if __name__ == "__main__":
    main()
