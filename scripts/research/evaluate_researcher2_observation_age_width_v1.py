#!/usr/bin/env python3
"""Frozen existing-data evaluation for observation-age width adjustment."""

from __future__ import annotations

import hashlib
import io
import json
import math
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


EXPERIMENT_ID = "researcher2_observation_age_width_v1"
REGISTRY_REL = Path("experiments/registry") / f"{EXPERIMENT_ID}.json"
SCORER_REL = Path("scripts/research") / f"evaluate_{EXPERIMENT_ID}.py"
RESULT_REL = Path("reports/research") / EXPERIMENT_ID
PANEL_ID = "full_history_causal_training_panel_v1"
PANEL_MANIFEST_SHA256 = "3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325"
QUALITY_POLICY_REL = Path("configs/intraday_observation_feature_qc_v1.json")
QUALITY_POLICY_SHA256 = "d0361fd4e529a56b317b27ef576415c800d691ca997ef268b0d14a98302e35fb"
PANEL_BUILDER_SHA256 = "b35e373e38a290ee4fa9786090e2dd118ff68c9c24dca75aa72720edffbcae90"
CANDIDATE_COMMIT = "ac17457c97db5069acb16c74c2d8aba00fff6a4a"
CANDIDATE_WORKTREE = ".worktrees/researcher7-prequential-width-v1"
CANDIDATE_REL = Path("reports/research/researcher7_prequential_width_v1/scored/predictions.csv.gz")
CANDIDATE_BYTES = 7_453_726
CANDIDATE_SHA256 = "41dc2784d466a56ed46a03e4b52a604c6ebca05dcde7d69ff96f83de7e2a5264"
BENCHMARK_COMMIT = "79768185f2a97ed9381e2f9e6b3c033eff791c9a"
BENCHMARK_REL = Path("reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz")
BENCHMARK_BYTES = 16_518_194
BENCHMARK_SHA256 = "0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77"
STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
KEYS = ("station", "event_local_date", "decision_time_utc")
N_CANDIDATE = 42_657
N_BENCHMARK = 31_412
N_OVERLAP = 29_979
N_FALLBACK = 1_433
EXPECTED_BASE_COMPOSITE_CRPS = 0.8886623427517313
EXPECTED_C1_RPS = 0.08820384644044978
EXPECTED_MIDPOINT_RPS = 0.05653957119684724
OBSERVATION_FILES = {
    "KATL": (31_742_826, "3f07cc4aae7bb6d6091866c4cb69f50fad47e1bc9a6db2ef061d67e896f52836"),
    "KAUS": (29_227_724, "80af205ca7785bc7449f3b37ad79e49ea1e631618a4a026a6837e2fa3b080be1"),
    "KBOS": (32_253_383, "0f43772f6a9995e065dde9d24cbc34bf8862888b433957a61b031feed8608ba3"),
    "KDEN": (31_875_877, "3d39906e9fce48443853e90b3853de95ce92da556fa3139a6877fc3fbdd33ea3"),
    "KLAX": (30_785_291, "5320994d6dc2b3e12cca02c001883e12ae10d4736db418ae338ea9bf67126cc2"),
    "KMSY": (32_074_546, "adc6ad97bfe1b886b98617f98ab62abeff5330d51bdff76d2eb7c0b6879f432f"),
    "KPHX": (31_457_865, "910ea199583cdf45c14f80d49aa3f5e62aeb00014cf374d0cd0d17d02c07ba44"),
    "KSEA": (31_785_439, "0c05494d5477dffffb847e2353488ee3361352ce86274c721ec6bb88e590d0d9"),
}
BETAS = np.round(np.arange(0.0, 1.00001, 0.05), 2)
THRESHOLDS_F = np.arange(40, 111, dtype=float)
MIN_TRAIN_ROWS = 1_000
MIN_TRAIN_STATION_DATES = 30
MIN_TRAIN_STATIONS = 8
EMBARGO_DAYS = 7
BOOTSTRAP_REPLICATES = 4_000


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def git_bytes(repo: Path, spec: str) -> bytes:
    result = subprocess.run(
        ["git", "show", spec], cwd=repo, check=True, capture_output=True
    )
    return result.stdout


def require_committed_protocol(repo: Path) -> tuple[dict[str, Any], str]:
    registry_path = repo / REGISTRY_REL
    scorer_path = repo / SCORER_REL
    registry_blob = git_bytes(repo, f"HEAD:{REGISTRY_REL.as_posix()}")
    scorer_blob = git_bytes(repo, f"HEAD:{SCORER_REL.as_posix()}")
    if registry_blob != registry_path.read_bytes() or scorer_blob != scorer_path.read_bytes():
        raise ValueError("protocol or scorer differs from the committed PREDECLARED version")
    registry = json.loads(registry_blob)
    if registry.get("status") != "PREDECLARED":
        raise ValueError("this experiment has already been scored or its status changed")
    scorer_hash = sha256_bytes(scorer_blob)
    if registry.get("scorer", {}).get("sha256") != scorer_hash:
        raise ValueError("registered scorer SHA-256 mismatch")
    prereg_commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    return registry, prereg_commit


def verify_git_blob(repo: Path, commit: str, relpath: Path,
                    expected_bytes: int, expected_sha: str, label: str) -> bytes:
    blob = git_bytes(repo, f"{commit}:{relpath.as_posix()}")
    if len(blob) != expected_bytes or sha256_bytes(blob) != expected_sha:
        raise ValueError(f"{label} committed artifact identity mismatch")
    return blob


def parse_utc(value: Any) -> datetime:
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def logistic_survival(location: float, scale: float, threshold: int | float) -> float:
    z = (float(location) - float(threshold)) / float(scale)
    if not math.isfinite(z):
        raise ValueError("nonfinite logistic argument")
    z = min(700.0, max(-700.0, z))
    return 1.0 / (1.0 + math.exp(-z))


def bracket_probabilities(location: float, scale: float, row: Any) -> list[float]:
    kinds = str(row["contract_strike_types"]).split("|")
    floors = str(row["contract_floor_strikes"]).split("|")
    caps = str(row["contract_cap_strikes"]).split("|")
    if not (len(kinds) == len(floors) == len(caps) == 6):
        raise ValueError("benchmark row does not define six contract brackets")
    probs: list[float] = []
    for kind, floor_token, cap_token in zip(kinds, floors, caps, strict=True):
        floor = None if floor_token.strip().lower() in {"none", "nan", "null", ""} else int(round(float(floor_token)))
        cap = None if cap_token.strip().lower() in {"none", "nan", "null", ""} else int(round(float(cap_token)))
        kind = kind.strip().lower()
        if kind == "less" and cap is not None:
            value = 1.0 - logistic_survival(location, scale, cap)
        elif kind == "between" and floor is not None and cap is not None:
            value = logistic_survival(location, scale, floor) - logistic_survival(location, scale, cap + 1)
        elif kind == "greater" and floor is not None:
            value = logistic_survival(location, scale, floor + 1)
        else:
            raise ValueError(f"invalid D011 bracket definition: {kind}")
        probs.append(max(0.0, value))
    if (not np.isfinite(probs).all() or min(probs) < -1e-12
            or max(probs) > 1 + 1e-12
            or not math.isclose(sum(probs), 1.0, rel_tol=0.0, abs_tol=2e-9)):
        raise ValueError("candidate bracket probabilities are invalid")
    return probs


def probability_vector(token: Any, name: str) -> np.ndarray:
    try:
        values = np.asarray([float(part) for part in str(token).split("|")], dtype=float)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid {name} probability vector") from exc
    if (len(values) != 6 or not np.isfinite(values).all()
            or np.min(values) < -1e-12 or np.max(values) > 1 + 1e-12
            or not math.isclose(float(values.sum()), 1.0, rel_tol=0.0, abs_tol=2e-9)):
        raise ValueError(f"invalid {name} probability vector")
    return values


def rps(probabilities: np.ndarray, winner: int) -> float:
    if not 0 <= int(winner) < 6:
        raise ValueError("winner_index outside six outcomes")
    cumulative = np.cumsum(probabilities)[:5]
    observed = (int(winner) <= np.arange(5)).astype(float)
    return float(np.mean((cumulative - observed) ** 2))


def crps_rows(location: np.ndarray, scale: np.ndarray,
              labels: np.ndarray) -> np.ndarray:
    if (not np.isfinite(location).all() or not np.isfinite(scale).all()
            or not np.isfinite(labels).all() or np.any(scale <= 0)):
        raise ValueError("nonfinite location/label or nonpositive scale")
    z = (location[:, None] - THRESHOLDS_F[None, :]) / scale[:, None]
    survival = 1.0 / (1.0 + np.exp(-np.clip(z, -700.0, 700.0)))
    event = (labels[:, None] >= THRESHOLDS_F[None, :]).astype(float)
    return np.square(survival - event).sum(axis=1)


def equal_station_date_means(frame: pd.DataFrame,
                             columns: list[str]) -> dict[str, Any]:
    daily = frame.groupby(["station", "event_local_date"], sort=True)[columns].mean().reset_index()
    station = daily.groupby("station", sort=True)[columns].mean()
    if tuple(station.index) != tuple(sorted(STATIONS)):
        raise ValueError("all eight stations must be represented")
    return {
        "station_dates": int(len(daily)),
        "means": {c: float(station[c].mean()) for c in columns},
        "stations": {
            str(name): {c: float(values[c]) for c in columns}
            for name, values in station.iterrows()
        },
    }


def paired_cluster_interval(frame: pd.DataFrame, delta: str,
                            seed: int) -> dict[str, float]:
    daily = frame.groupby(["station", "event_local_date"], sort=True)[delta].mean().reset_index()
    by_station = {
        station: group[delta].to_numpy(dtype=float)
        for station, group in daily.groupby("station", sort=True)
    }
    if tuple(by_station) != tuple(sorted(STATIONS)):
        raise ValueError("bootstrap requires all eight stations")
    rng = np.random.default_rng(seed)
    draws = np.zeros(BOOTSTRAP_REPLICATES, dtype=float)
    for values in by_station.values():
        sampled = rng.integers(0, len(values), size=(BOOTSTRAP_REPLICATES, len(values)))
        draws += values[sampled].mean(axis=1) / len(STATIONS)
    return {
        "lower_95": float(np.quantile(draws, 0.025)),
        "upper_95": float(np.quantile(draws, 0.975)),
        "replicates": BOOTSTRAP_REPLICATES,
        "seed": seed,
        "unit": "station-date, resampled independently within each station",
    }


def factor_for_age(age: np.ndarray, beta: float) -> np.ndarray:
    valid = np.isfinite(age)
    factor = np.ones(len(age), dtype=float)
    excess = np.maximum(age[valid] - 15.0, 0.0) / 15.0
    factor[valid] = np.exp(np.minimum(math.log(2.0), beta * np.log1p(excess)))
    return factor


def expected_partition_hash(manifest: dict[str, Any], station: str,
                            month: str) -> str:
    matches = [p for p in manifest["station_summaries"][station]["partitions"]
               if p["month"] == month]
    if len(matches) != 1:
        raise ValueError(f"missing/duplicate panel manifest partition: {station} {month}")
    return str(matches[0]["sha256"])


def reconstruct_age_map(repo: Path, project_root: Path,
                        candidate: pd.DataFrame) -> tuple[dict[tuple[str, str, str], float | None], dict[str, Any]]:
    import build_intraday_probability_panel_v2 as panel_v2  # noqa: PLC0415

    data_root = project_root / "data/processed" / PANEL_ID
    manifest_path = data_root / "PANEL_MANIFEST.json"
    if sha256_file(manifest_path) != PANEL_MANIFEST_SHA256:
        raise ValueError("frozen Stage-1 panel manifest SHA-256 mismatch")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    policy_path = repo / QUALITY_POLICY_REL
    if sha256_file(policy_path) != QUALITY_POLICY_SHA256:
        raise ValueError("frozen observation-quality policy SHA-256 mismatch")
    builder_path = repo / "scripts/research/build_intraday_probability_panel_v2.py"
    if sha256_file(builder_path) != PANEL_BUILDER_SHA256:
        raise ValueError("frozen panel-builder SHA-256 mismatch")
    policy = json.loads(policy_path.read_text(encoding="utf-8"))

    ages: dict[tuple[str, str, str], float | None] = {}
    current_temperatures: dict[tuple[str, str, str], float | None] = {}
    age_values: list[float] = []
    station_counts: dict[str, dict[str, int]] = {}
    for station in STATIONS:
        station_frame = candidate.loc[candidate["station"].eq(station), list(KEYS)]
        station_dates = sorted(station_frame["event_local_date"].unique())
        station_key_set = set(map(tuple, station_frame.itertuples(index=False, name=None)))
        date_set = set(station_dates)
        obs_path = data_root / "prepared" / station / "observation_records.csv.gz"
        expected_bytes, expected_sha = OBSERVATION_FILES[station]
        if obs_path.stat().st_size != expected_bytes or sha256_file(obs_path) != expected_sha:
            raise ValueError(f"frozen {station} observation archive identity mismatch")
        observations = pd.read_csv(
            obs_path, compression="gzip",
            usecols=["local_standard_time", "observation_time_utc",
                     "assumed_available_at_utc", "variable", "value", "unit",
                     "source_quality_flag"],
            dtype=str, engine="pyarrow",
        )
        observations = observations[["local_standard_time", "observation_time_utc",
                                     "assumed_available_at_utc", "variable", "value",
                                     "unit", "source_quality_flag"]]
        observations = observations.loc[
            observations["local_standard_time"].str[:10].isin(date_set)
            & observations["variable"].eq("temperature_2m")
            & observations["unit"].eq("degF")
        ]
        by_date: dict[str, list[dict[str, Any]]] = {d: [] for d in station_dates}
        for row in observations.itertuples(index=False, name=None):
            lst, observed, available, _variable, value, _unit, quality_flag = row
            day = str(lst)[:10]
            by_date[day].append({
                "_observed": panel_v2.parse_utc(observed),
                "_available": panel_v2.parse_utc(available),
                "_value": float(value),
                "observation_time_utc": str(observed),
                "source_quality_flag": str(quality_flag),
            })
        for day in station_dates:
            by_date[day].sort(key=lambda item: item["_observed"])

        panel_values: dict[tuple[str, str, str], float | None] = {}
        partitions_root = data_root / "partitions" / f"station={station}"
        for month in sorted({d[:7] for d in station_dates}):
            view_path = partitions_root / f"month={month}" / "training_view.csv.gz"
            if sha256_file(view_path) != expected_partition_hash(manifest, station, month):
                raise ValueError(f"frozen Stage-1 partition identity mismatch: {station} {month}")
            view = pd.read_csv(
                view_path, compression="gzip",
                usecols=["station", "event_local_date", "decision_time_utc", "current_temp_f"],
                dtype=str, engine="pyarrow",
            )
            view = view[["station", "event_local_date", "decision_time_utc", "current_temp_f"]]
            for row in view.itertuples(index=False, name=None):
                key = (str(row[0]), str(row[1]), str(row[2]))
                if key in station_key_set:
                    token = str(row[3])
                    panel_values[key] = None if token.strip().lower() in {"", "nan", "none", "null"} else float(token)

        station_missing = 0
        station_matched = 0
        station_keys = list(map(tuple, station_frame.itertuples(index=False, name=None)))
        if len(panel_values) != len(station_keys):
            raise ValueError(f"candidate/Stage-1 key parity failed for {station}")
        for key in station_keys:
            _station, day, decision_text = key
            decision = panel_v2.parse_utc(decision_text)
            eligible = [
                row for row in by_date[day]
                if row["_observed"] <= decision and row["_available"] <= decision
            ]
            accepted, _rejected = panel_v2.apply_observation_quality_policy(eligible, policy)
            fresh = [
                row for row in accepted
                if (decision - row["_observed"]).total_seconds() <= 10_800
            ]
            selected = fresh[-1] if fresh else None
            stored_temp = panel_values[key]
            if stored_temp is None:
                if selected is not None:
                    raise ValueError(f"panel missing-temp parity failed at {key}")
                age = None
                station_missing += 1
                current_temperatures[key] = None
            else:
                if selected is None or not math.isclose(
                    stored_temp, float(selected["_value"]), rel_tol=0.0, abs_tol=1e-6
                ):
                    raise ValueError(f"current-temp source parity failed at {key}")
                age = (decision - selected["_observed"]).total_seconds() / 60.0
                if not 0.0 <= age <= 180.0:
                    raise ValueError(f"observation age outside frozen 3h cap at {key}")
                age_values.append(age)
                current_temperatures[key] = float(selected["_value"])
                station_matched += 1
            ages[key] = age
        station_counts[station] = {
            "keys": len(station_keys),
            "matched_current_temperature": station_matched,
            "missing_current_temperature": station_missing,
        }

    if len(ages) != N_CANDIDATE or len(age_values) != 42_003:
        raise ValueError("age-sidecar coverage differs from the frozen label-free preflight")
    age_array = np.asarray(age_values, dtype=float)
    age_summary = {
        "keys": len(ages),
        "matched_current_temperature_and_age": len(age_values),
        "missing_age_fallback_to_base": len(ages) - len(age_values),
        "age_minutes_min": float(np.min(age_array)),
        "age_minutes_median": float(np.median(age_array)),
        "age_minutes_p90": float(np.quantile(age_array, 0.90)),
        "age_minutes_max": float(np.max(age_array)),
        "age_gt_15m": int(np.sum(age_array > 15.0)),
        "age_gt_30m": int(np.sum(age_array > 30.0)),
        "age_gt_60m": int(np.sum(age_array > 60.0)),
        "age_gt_120m": int(np.sum(age_array > 120.0)),
        "station_counts": station_counts,
        "parity": "all nonmissing current_temp_f exactly matched the latest eligible, QC-accepted source value",
    }
    return ages, age_summary


def fit_prequential_betas(candidate: pd.DataFrame, age: np.ndarray,
                          score_by_beta: np.ndarray) -> tuple[np.ndarray, dict[str, Any]]:
    timestamps = pd.to_datetime(candidate["decision_time_utc"], utc=True, errors="raise")
    utc_days = timestamps.dt.floor("D")
    beta_by_row = np.zeros(len(candidate), dtype=float)
    diagnostics: dict[str, Any] = {"utc_days": 0, "beta_updates": 0, "beta_zero_updates": 0,
                                   "fit_beta_counts": {}, "min_train_rows": MIN_TRAIN_ROWS,
                                   "min_train_station_dates": MIN_TRAIN_STATION_DATES,
                                   "min_train_stations": MIN_TRAIN_STATIONS,
                                   "embargo_days": EMBARGO_DAYS}
    score_columns = [f"b{int(round(b * 100)):03d}" for b in BETAS]
    for day in sorted(utc_days.unique()):
        test = utc_days.eq(day).to_numpy()
        cutoff = day - pd.Timedelta(days=EMBARGO_DAYS)
        train = (timestamps < cutoff).to_numpy()
        beta = 0.0
        if train.sum() >= MIN_TRAIN_ROWS:
            train_frame = candidate.loc[train, ["station", "event_local_date"]].copy()
            n_station_dates = train_frame.drop_duplicates().shape[0]
            n_stations = train_frame["station"].nunique()
            if n_station_dates >= MIN_TRAIN_STATION_DATES and n_stations >= MIN_TRAIN_STATIONS:
                scores = pd.DataFrame(score_by_beta[train], columns=score_columns)
                scores["station"] = train_frame["station"].to_numpy()
                scores["event_local_date"] = train_frame["event_local_date"].to_numpy()
                daily = scores.groupby(["station", "event_local_date"], sort=True)[score_columns].mean()
                station = daily.groupby("station", sort=True)[score_columns].mean()
                objective = station.mean(axis=0).to_numpy(dtype=float)
                best = int(np.argmin(objective))
                if objective[best] < objective[0] - 1e-12:
                    beta = float(BETAS[best])
                diagnostics["beta_updates"] += 1
            else:
                diagnostics["beta_zero_updates"] += 1
        else:
            diagnostics["beta_zero_updates"] += 1
        beta_by_row[test] = beta
        key = f"{beta:.2f}"
        diagnostics["fit_beta_counts"][key] = diagnostics["fit_beta_counts"].get(key, 0) + int(test.sum())
        diagnostics["utc_days"] += 1
    return beta_by_row, diagnostics


def bootstrap_metric(frame: pd.DataFrame, delta_col: str, seed: int) -> dict[str, Any]:
    interval = paired_cluster_interval(frame, delta_col, seed)
    return interval


def score_market(candidate: pd.DataFrame, adjusted_scale: np.ndarray,
                 candidate_age: np.ndarray, benchmark_blob: bytes) -> dict[str, Any]:
    benchmark = pd.read_csv(
        io.BytesIO(benchmark_blob), compression="gzip",
        usecols=[*KEYS, "contract_strike_types", "contract_floor_strikes",
                 "contract_cap_strikes", "winner_index", "c1_fixed_probabilities",
                 "c1_fixed_rps", "market_probabilities", "market_rps", "local_time_band"],
        dtype={"station": str, "event_local_date": str, "decision_time_utc": str},
        engine="pyarrow",
    )
    if len(benchmark) != N_BENCHMARK or benchmark.duplicated(list(KEYS)).any():
        raise ValueError("frozen market benchmark row/key identity mismatch")
    if set(benchmark["station"].unique()) != set(STATIONS):
        raise ValueError("frozen market benchmark station set mismatch")
    cand = candidate[[*KEYS, "prequential_location_f"]].copy()
    cand["age_adjusted_scale_f"] = adjusted_scale
    cand["age_minutes"] = candidate_age
    joined = benchmark.merge(cand, on=list(KEYS), how="left", validate="one_to_one", indicator=True)
    overlap = int(joined["_merge"].eq("both").sum())
    fallback = int(joined["_merge"].eq("left_only").sum())
    candidate_only = int(len(candidate.merge(benchmark[list(KEYS)], on=list(KEYS), how="left", indicator=True).query("_merge == 'left_only'")))
    fallback_stations = joined.loc[joined["_merge"].eq("left_only"), "station"].value_counts().to_dict()
    if (overlap, fallback, candidate_only) != (N_OVERLAP, N_FALLBACK, N_CANDIDATE - N_OVERLAP):
        raise ValueError("frozen market key-census mismatch")
    if fallback_stations != {"KLAX": N_FALLBACK}:
        raise ValueError("frozen market fallback station mismatch")

    c1_scores: list[float] = []
    midpoint_scores: list[float] = []
    candidate_scores: list[float] = []
    exact_scores: list[float] = []
    for row in joined.to_dict(orient="records"):
        winner = int(row["winner_index"])
        c1 = probability_vector(row["c1_fixed_probabilities"], "C1")
        midpoint = probability_vector(row["market_probabilities"], "midpoint")
        c1_score = rps(c1, winner)
        midpoint_score = rps(midpoint, winner)
        if not math.isclose(c1_score, float(row["c1_fixed_rps"]), rel_tol=0.0, abs_tol=2e-12):
            raise ValueError("stored corrected C1 row-level RPS does not reproduce")
        if not math.isclose(midpoint_score, float(row["market_rps"]), rel_tol=0.0, abs_tol=2e-12):
            raise ValueError("stored normalized midpoint row-level RPS does not reproduce")
        if row["_merge"] == "both":
            probs = np.asarray(bracket_probabilities(
                float(row["prequential_location_f"]), float(row["age_adjusted_scale_f"]), row
            ), dtype=float)
            candidate_score = rps(probs, winner)
            exact_scores.append(candidate_score - c1_score)
        else:
            candidate_score = c1_score
        c1_scores.append(c1_score)
        midpoint_scores.append(midpoint_score)
        candidate_scores.append(candidate_score)
    joined["c1_rps_rebuilt"] = c1_scores
    joined["midpoint_rps_rebuilt"] = midpoint_scores
    joined["age_policy_rps"] = candidate_scores
    joined["delta_vs_c1"] = joined["age_policy_rps"] - joined["c1_rps_rebuilt"]
    joined["delta_vs_midpoint"] = joined["age_policy_rps"] - joined["midpoint_rps_rebuilt"]
    all_metrics = equal_station_date_means(
        joined, ["age_policy_rps", "c1_rps_rebuilt", "midpoint_rps_rebuilt",
                 "delta_vs_c1", "delta_vs_midpoint"]
    )
    if not math.isclose(all_metrics["means"]["c1_rps_rebuilt"], EXPECTED_C1_RPS, rel_tol=0.0, abs_tol=2e-12):
        raise ValueError("corrected C1 equal-station/date baseline failed reproduction")
    if not math.isclose(all_metrics["means"]["midpoint_rps_rebuilt"], EXPECTED_MIDPOINT_RPS, rel_tol=0.0, abs_tol=2e-12):
        raise ValueError("normalized midpoint equal-station/date baseline failed reproduction")
    joined["winner_class"] = np.where(joined["winner_index"].astype(int).isin([0, 5]), "open_tail", "interior")
    metrics = {
        "keys": {"benchmark": len(benchmark), "exact_candidate_match": overlap,
                 "c1_fallback": fallback, "candidate_only": candidate_only,
                 "fallback_by_station": {str(k): int(v) for k, v in fallback_stations.items()}},
        "all_key_equal_station_date": all_metrics,
        "delta_vs_c1_cluster_interval95": bootstrap_metric(joined, "delta_vs_c1", 20261106),
        "delta_vs_midpoint_cluster_interval95": bootstrap_metric(joined, "delta_vs_midpoint", 20261107),
        "exact_match_only_decision_mean_delta_vs_c1": float(np.mean(exact_scores)),
        "by_local_time_band": {},
        "by_winner_class": {},
    }
    for label, subset in joined.groupby("local_time_band", dropna=False, sort=True):
        metrics["by_local_time_band"][str(label)] = {
            "decisions": int(len(subset)),
            "mean_delta_vs_c1": float(subset["delta_vs_c1"].mean()),
            "mean_delta_vs_midpoint": float(subset["delta_vs_midpoint"].mean()),
        }
    for label, subset in joined.groupby("winner_class", sort=True):
        metrics["by_winner_class"][str(label)] = {
            "decisions": int(len(subset)),
            "mean_delta_vs_c1": float(subset["delta_vs_c1"].mean()),
            "mean_delta_vs_midpoint": float(subset["delta_vs_midpoint"].mean()),
        }
    return metrics


def run(repo: Path) -> dict[str, Any]:
    registry, prereg_commit = require_committed_protocol(repo)
    project_root = repo.parent.parent
    candidate_blob = verify_git_blob(
        repo, CANDIDATE_COMMIT, CANDIDATE_REL, CANDIDATE_BYTES, CANDIDATE_SHA256,
        "committed #53 candidate",
    )
    benchmark_blob = verify_git_blob(
        repo, BENCHMARK_COMMIT, BENCHMARK_REL, BENCHMARK_BYTES, BENCHMARK_SHA256,
        "corrected six-bracket benchmark",
    )
    candidate = pd.read_csv(
        io.BytesIO(candidate_blob), compression="gzip",
        usecols=[*KEYS, "prequential_location_f", "candidate_scale_f",
                 "label_f", "composite_crps_f"],
        dtype={"station": str, "event_local_date": str, "decision_time_utc": str},
        engine="pyarrow",
    )
    # decision_time_utc appears in KEYS; keep only one copy after column selection.
    candidate = candidate.loc[:, ~candidate.columns.duplicated()].copy()
    if len(candidate) != N_CANDIDATE or candidate.duplicated(list(KEYS)).any():
        raise ValueError("frozen candidate row/key identity mismatch")
    if set(candidate["station"].unique()) != set(STATIONS):
        raise ValueError("frozen candidate station set mismatch")
    if (candidate["event_local_date"].min(), candidate["event_local_date"].max()) != ("2026-02-03", "2026-06-29"):
        raise ValueError("frozen candidate date scope mismatch")
    age_map, age_summary = reconstruct_age_map(repo, project_root, candidate)
    candidate_keys = list(map(tuple, candidate[list(KEYS)].itertuples(index=False, name=None)))
    age = np.asarray([np.nan if age_map[k] is None else age_map[k] for k in candidate_keys], dtype=float)
    location = candidate["prequential_location_f"].to_numpy(dtype=float)
    base_scale = candidate["candidate_scale_f"].to_numpy(dtype=float)
    labels = candidate["label_f"].to_numpy(dtype=float)
    saved_base_crps = candidate["composite_crps_f"].to_numpy(dtype=float)
    score_by_beta = np.empty((len(candidate), len(BETAS)), dtype=float)
    for index, beta in enumerate(BETAS):
        score_by_beta[:, index] = crps_rows(location, base_scale * factor_for_age(age, float(beta)), labels)
    if not np.isfinite(saved_base_crps).all() or np.max(np.abs(score_by_beta[:, 0] - saved_base_crps)) > 1e-6:
        raise ValueError("frozen #53 composite per-row weather CRPS did not reproduce")
    beta_by_row, beta_diagnostics = fit_prequential_betas(candidate, age, score_by_beta)
    beta_indices = np.rint(beta_by_row / 0.05).astype(int)
    rows = np.arange(len(candidate))
    base_crps = score_by_beta[:, 0]
    age_crps = score_by_beta[rows, beta_indices]
    adjusted_scale = base_scale * factor_for_age(age, 0.0)
    for beta in sorted(set(beta_by_row)):
        mask = beta_by_row == beta
        adjusted_scale[mask] = base_scale[mask] * factor_for_age(age[mask], float(beta))

    scored = candidate[list(KEYS)].copy()
    scored["base_crps"] = base_crps
    scored["age_crps"] = age_crps
    scored["delta_crps"] = age_crps - base_crps
    scored["beta"] = beta_by_row
    scored["age_minutes"] = age
    weather = equal_station_date_means(scored, ["base_crps", "age_crps", "delta_crps"])
    if not math.isclose(weather["means"]["base_crps"], EXPECTED_BASE_COMPOSITE_CRPS, rel_tol=0.0, abs_tol=2e-12):
        raise ValueError("#53 equal-station/date composite CRPS baseline failed reproduction")
    station_crps_deltas = {
        station: weather["stations"][station]["delta_crps"] for station in STATIONS
    }
    station_improvements = sum(value < 0.0 for value in station_crps_deltas.values())
    weather_metrics = {
        "decision_rows": int(len(scored)),
        "station_dates": weather["station_dates"],
        "equal_station_date_means_f": weather["means"],
        "station_means_f": weather["stations"],
        "delta_vs_base_cluster_interval95": bootstrap_metric(scored, "delta_crps", 20261105),
        "stations_improved_vs_base": int(station_improvements),
        "age_bins": {},
        "beta_diagnostics": beta_diagnostics,
    }
    age_labels = np.select(
        [~np.isfinite(age), age <= 15, age <= 30, age <= 60, age <= 120, age <= 180],
        ["missing", "0-15m", "15-30m", "30-60m", "60-120m", "120-180m"],
        default="over_180m",
    )
    scored["age_bin"] = age_labels
    for label, subset in scored.groupby("age_bin", sort=True):
        weather_metrics["age_bins"][str(label)] = {
            "decisions": int(len(subset)),
            "base_crps_f": float(subset["base_crps"].mean()),
            "age_crps_f": float(subset["age_crps"].mean()),
            "mean_delta_f": float(subset["delta_crps"].mean()),
        }
    weather_metrics["station_point_gate"] = {
        "stations_improved": int(station_improvements),
        "required": 6,
        "largest_station_worsening_f": float(max(station_crps_deltas.values())),
        "maximum_allowed_worsening_f": 0.02,
    }
    market_metrics = score_market(candidate, adjusted_scale, age, benchmark_blob)
    weather_delta = weather["means"]["delta_crps"]
    weather_ci = weather_metrics["delta_vs_base_cluster_interval95"]
    weather_gate = (
        weather_delta <= -0.005 and weather_ci["upper_95"] < 0.0
        and station_improvements >= 6 and max(station_crps_deltas.values()) <= 0.02
    )
    market_delta_c1 = market_metrics["all_key_equal_station_date"]["means"]["delta_vs_c1"]
    market_ci = market_metrics["delta_vs_c1_cluster_interval95"]
    market_c1_gate = market_delta_c1 < 0.0 and market_ci["upper_95"] < 0.0
    market_delta_midpoint = market_metrics["all_key_equal_station_date"]["means"]["delta_vs_midpoint"]
    market_midpoint_ci = market_metrics["delta_vs_midpoint_cluster_interval95"]
    market_beat = market_delta_midpoint < 0.0 and market_midpoint_ci["upper_95"] < 0.0
    if weather_delta > 0.0 or market_delta_c1 > 0.0:
        verdict = "REJECT_ON_EXPOSED_DEVELOPMENT_DATA"
    elif weather_gate and market_c1_gate and market_beat:
        verdict = "DEVELOPMENT_MODEL_IMPROVEMENT_AND_MIDPOINT_SCORE_BEAT"
    elif weather_gate and market_c1_gate:
        verdict = "DEVELOPMENT_MODEL_IMPROVEMENT_NO_MIDPOINT_BEAT"
    else:
        verdict = "INCONCLUSIVE_ON_EXPOSED_DEVELOPMENT_DATA"
    return {
        "experiment_id": EXPERIMENT_ID,
        "status": "SCORED_DEVELOPMENT_ONLY",
        "verdict": verdict,
        "preregistration_commit": prereg_commit,
        "data_collection": {"new_weather_data": False, "new_market_data": False},
        "candidate": {"commit": CANDIDATE_COMMIT, "sha256": CANDIDATE_SHA256,
                      "bytes": CANDIDATE_BYTES, "rows": len(candidate),
                      "base_distribution": "#53 prequential_location_f with candidate_scale_f"},
        "age_feature": age_summary,
        "weather_crps": weather_metrics,
        "market_rps": market_metrics,
        "gates": {
            "weather_crps_incremental_pass": bool(weather_gate),
            "market_rps_vs_c1_pass": bool(market_c1_gate),
            "market_rps_better_than_midpoint_informational": bool(market_beat),
            "market_rps_delta_vs_midpoint": float(market_delta_midpoint),
            "market_rps_delta_vs_midpoint_ci_upper": float(market_midpoint_ci["upper_95"]),
        },
        "limitations": [
            "All 2026 candidate rows and outcomes are exposed historical development data; intervals are descriptive and do not provide fresh confirmation.",
            "Observation availability uses the frozen 15-minute archive-delay assumption; actual receipt times are not certified.",
            "The outcomes are ACIS proxies, not independently verified event-specific Kalshi settlements.",
            "Historical normalized midpoint probabilities are informational, not executable quotes; fees, spread, slippage, latency, queue position, fills, liquidity, capital, and risk are not evaluated.",
            "A model-score improvement does not establish live edge or production readiness.",
        ],
    }


def main() -> int:
    repo = Path(__file__).resolve().parents[2]
    result = run(repo)
    out_dir = repo / RESULT_REL
    out_dir.mkdir(parents=True, exist_ok=True)
    metrics_path = out_dir / "metrics.json"
    metrics_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    weather = result["weather_crps"]
    market = result["market_rps"]
    means = market["all_key_equal_station_date"]["means"]
    report = [
        f"# Existing-Data Observation-Age Width Adjustment ({EXPERIMENT_ID})",
        "",
        f"**Verdict:** `{result['verdict']}`. This is exposed development evidence, not fresh confirmation or a trading-edge claim.",
        "",
        "## Frozen experiment",
        "",
        "The candidate keeps the committed #53 prequential center and width. Once per UTC day it fits one pooled beta from strictly earlier #53 rows with a seven-day embargo, requiring at least 1,000 rows, 30 station-dates, and all eight stations. Beta is chosen from 0.00–1.00 in 0.05 steps by equal-station/date CRPS; ties and no improvement keep beta at zero. The selected width factor is capped at 2.0 and uses only the age of the latest quality-accepted temperature available under the existing 15-minute archive-delay assumption. Missing temperature ages use the frozen #53 distribution exactly.",
        "",
        "## Weather CRPS",
        "",
        f"Equal-station/date baseline #53 CRPS: {weather['equal_station_date_means_f']['base_crps']:.8f} F.",
        f"Age-adjusted CRPS: {weather['equal_station_date_means_f']['age_crps']:.8f} F; delta: {weather['equal_station_date_means_f']['delta_crps']:+.8f} F.",
        f"Paired station-date 95% interval for delta: [{weather['delta_vs_base_cluster_interval95']['lower_95']:+.8f}, {weather['delta_vs_base_cluster_interval95']['upper_95']:+.8f}] F. Improved station means: {weather['stations_improved_vs_base']}/8.",
        "",
        "## Six-bracket market RPS",
        "",
        f"Corrected C1: {means['c1_rps_rebuilt']:.8f}; age policy: {means['age_policy_rps']:.8f}; delta vs C1: {means['delta_vs_c1']:+.8f}.",
        f"Normalized midpoint: {means['midpoint_rps_rebuilt']:.8f}; age-policy delta vs midpoint: {means['delta_vs_midpoint']:+.8f}.",
        f"Paired 95% intervals: vs C1 [{market['delta_vs_c1_cluster_interval95']['lower_95']:+.8f}, {market['delta_vs_c1_cluster_interval95']['upper_95']:+.8f}]; vs midpoint [{market['delta_vs_midpoint_cluster_interval95']['lower_95']:+.8f}, {market['delta_vs_midpoint_cluster_interval95']['upper_95']:+.8f}].",
        f"Exact candidate keys: {market['keys']['exact_candidate_match']:,}; C1 fallback keys: {market['keys']['c1_fallback']:,}.",
        "",
        "## Data checks and limits",
        "",
        f"Age source parity matched {result['age_feature']['matched_current_temperature_and_age']:,} keys; {result['age_feature']['missing_age_fallback_to_base']:,} keys used exact #53 fallback. No new weather or market data were collected.",
        "",
        *[f"- {item}" for item in result["limitations"]],
        "",
        f"Aggregate metrics: `{metrics_path.relative_to(repo).as_posix()}`.",
    ]
    report_path = out_dir / "REPORT.md"
    report_path.write_text("\n".join(report) + "\n", encoding="utf-8")
    manifest = {
        "schema_version": 1,
        "experiment_id": EXPERIMENT_ID,
        "status": "SCORED_DEVELOPMENT_ONLY",
        "preregistration_commit": result["preregistration_commit"],
        "scorer_sha256": sha256_file(Path(__file__).resolve()),
        "metrics": {"path": metrics_path.name, "bytes": metrics_path.stat().st_size,
                    "sha256": sha256_file(metrics_path)},
        "report": {"path": report_path.name, "bytes": report_path.stat().st_size,
                   "sha256": sha256_file(report_path)},
        "row_level_join_persisted": False,
        "new_data_collected": False,
    }
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"experiment_id": EXPERIMENT_ID, "verdict": result["verdict"],
                      "weather_crps": result["weather_crps"]["equal_station_date_means_f"],
                      "market_rps": result["market_rps"]["all_key_equal_station_date"]["means"],
                      "gates": result["gates"], "metrics": str(metrics_path),
                      "report": str(report_path), "manifest": str(manifest_path)},
                     indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
