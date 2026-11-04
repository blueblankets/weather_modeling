from __future__ import annotations

import gzip
import hashlib
import io
import json
import math
from collections import defaultdict
from datetime import date, datetime, time, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

WORKTREE_ROOT = Path(__file__).resolve().parents[2]
PROJECT_ROOT = WORKTREE_ROOT.parents[1]
EXPERIMENT_ID = "researcher2_remaining_maximum_analog_v1"
EXPERIMENT_DIR = WORKTREE_ROOT / "reports/research" / EXPERIMENT_ID
PANEL_ROOT = PROJECT_ROOT / "data/processed/full_history_causal_training_panel_v1"
PANEL_MANIFEST = PANEL_ROOT / "PANEL_MANIFEST.json"
SCHEMA_PATH = WORKTREE_ROOT / "reports/research/full_history_c1_b_shadow_v1/SHADOW_INPUT_SCHEMA.json"
PREFLIGHT = EXPERIMENT_DIR / "PREFLIGHT.json"
PREDICTION_REL = Path(".worktrees/researcher7-prequential-width-v1/reports/research/researcher7_prequential_width_v1/scored/predictions.csv.gz")
PREDICTIONS = PROJECT_ROOT / PREDICTION_REL
REGISTRY = WORKTREE_ROOT / "experiments/registry" / f"{EXPERIMENT_ID}.json"
SCORED_DIR = EXPERIMENT_DIR / "scored"
CANDIDATE_PREDICTIONS = SCORED_DIR / "CANDIDATE_PREDICTIONS.csv.gz"
SCORED_PREDICTIONS = SCORED_DIR / "predictions.csv.gz"
SCORE_STARTED = SCORED_DIR / "OUTCOME_SCORE_STARTED.json"
METRICS_PATH = SCORED_DIR / "metrics.json"
EXPECTED_PREFLIGHT_SHA256 = "d92c23b56d0943c8b88d2d396a4043d641276cf16649d96975c8bc51233bed17"
EXPECTED_PREDICTIONS_SHA256 = "41dc2784d466a56ed46a03e4b52a604c6ebca05dcde7d69ff96f83de7e2a5264"
EXPECTED_PANEL_SHA256 = "3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325"
EXPECTED_SCHEMA_SHA256 = "b856bd4b2471bc9a563bee04567d1cefb8b43a9d9204953a8791dc3812c4ec8c"
EXPECTED_K = 50
GRID = np.arange(40.0, 111.0, 1.0)
KEY = ["station", "event_local_date", "decision_time_utc"]
FORECAST_COLUMNS = [*KEY, "fold_id", "local_time", "prequential_location_f", "candidate_scale_f", "composite_survival_40_to_110_f"]
OUTCOME_COLUMNS = [*KEY, "label_f", "composite_crps_f"]
PANEL_FEATURE_COLUMNS = [*KEY, "max_temp_so_far_f", "consensus_remaining_max_f", "label_max_temp_f"]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def parse_date(value: object) -> date:
    return date.fromisoformat(str(value)[:10])


def parse_utc(value: object) -> datetime:
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError(f"naive decision timestamp: {value}")
    return parsed


def local_slot(value: object, timezone_name: str) -> int:
    local = parse_utc(value).astimezone(ZoneInfo(timezone_name))
    return local.hour * 60 + local.minute


def doy366(value: date) -> int:
    return date(2000, value.month, value.day).timetuple().tm_yday


def seasonal_distance(left: int, right: int) -> int:
    difference = abs(left - right)
    return min(difference, 366 - difference)


def finite(value: object) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def parse_survival(value: object) -> np.ndarray:
    result = np.asarray([float(part) for part in str(value).split("|")], dtype=float)
    if result.size != len(GRID) or not np.isfinite(result).all():
        raise RuntimeError("invalid frozen #53 survival vector")
    if np.any(result < -1e-12) or np.any(result > 1 + 1e-12) or np.any(np.diff(result) > 1e-10):
        raise RuntimeError("frozen #53 survival vector is not a valid monotone probability")
    return result


def crps_grid(survival: np.ndarray, label: float) -> float:
    truth = label >= GRID
    return float(np.square(survival - truth).sum())


def write_deterministic_gzip_csv(frame: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                frame.to_csv(text, index=False, float_format="%.12g")


def load_and_verify_inputs() -> tuple[dict, dict, pd.DataFrame]:
    registration = json.loads(REGISTRY.read_text(encoding="utf-8"))
    if registration.get("experiment_id") != EXPERIMENT_ID or registration.get("status") != "FROZEN_PRE_SCORE":
        raise RuntimeError("experiment registration is not in frozen pre-score state")
    if registration.get("scorer", {}).get("sha256") != sha256_file(Path(__file__)):
        raise RuntimeError("registered scorer identity mismatch")
    for item in registration.get("locked_files", []):
        path = WORKTREE_ROOT / Path(item["path"])
        if (not path.is_file() or path.stat().st_size != int(item["bytes"])
                or sha256_file(path) != item["sha256"]):
            raise RuntimeError(f"locked experiment file identity mismatch: {item['path']}")
    if sha256_file(PREFLIGHT) != EXPECTED_PREFLIGHT_SHA256:
        raise RuntimeError("input-only preflight identity mismatch")
    preflight = json.loads(PREFLIGHT.read_text(encoding="utf-8"))
    if preflight.get("status") != "PASS_INPUT_ONLY" or preflight.get("outcome_values_loaded") is not False:
        raise RuntimeError("input-only preflight did not pass as declared")
    if sha256_file(PANEL_MANIFEST) != EXPECTED_PANEL_SHA256:
        raise RuntimeError("Stage-1 panel manifest SHA mismatch")
    if sha256_file(SCHEMA_PATH) != EXPECTED_SCHEMA_SHA256:
        raise RuntimeError("frozen model-space schema SHA mismatch")
    if sha256_file(PREDICTIONS) != EXPECTED_PREDICTIONS_SHA256:
        raise RuntimeError("frozen #53 prediction SHA mismatch")
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    panel = json.loads(PANEL_MANIFEST.read_text(encoding="utf-8"))
    zones = schema["station_timezones"]

    source_root = PROJECT_ROOT / ".worktrees/researcher7-prequential-width-v1"
    source_head = __import__("subprocess").run(
        ["git", "-C", str(source_root), "rev-parse", "HEAD"],
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    source_status = __import__("subprocess").run(
        ["git", "-C", str(source_root), "status", "--porcelain"],
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    if source_head != "ac17457c97db5069acb16c74c2d8aba00fff6a4a" or source_status:
        raise RuntimeError("#53 source worktree commit or cleanliness changed")

    expected_partitions = preflight["partition_hashes"]
    for item in expected_partitions:
        path = PROJECT_ROOT / Path(item["path"])
        if not path.is_file() or path.stat().st_size != int(item["bytes"]):
            raise RuntimeError(f"Stage-1 partition size mismatch: {item['path']}")
        if sha256_file(path) != item["sha256"]:
            raise RuntimeError(f"Stage-1 partition SHA mismatch: {item['path']}")
    forecast = pd.read_csv(PREDICTIONS, usecols=FORECAST_COLUMNS, dtype={
        "station": "string", "event_local_date": "string", "decision_time_utc": "string", "local_time": "string",
    })[FORECAST_COLUMNS]
    if len(forecast) != 42657 or forecast.duplicated(KEY).any():
        raise RuntimeError("frozen #53 forecast key population changed")
    if forecast.groupby(KEY[:2]).ngroups != 814 or forecast.groupby(["station", "fold_id"]).ngroups != 28:
        raise RuntimeError("frozen #53 station-date/fold population changed")
    if set(forecast["station"].astype(str).unique()) != set(zones):
        raise RuntimeError("frozen #53 station set changed")
    return preflight, {"schema": schema, "panel": panel, "zones": zones, "source_head": source_head}, forecast


def build_candidate_forecasts(forecast: pd.DataFrame, schema: dict, preflight: dict) -> pd.DataFrame:
    zones = schema["station_timezones"]
    query_keys: dict[tuple[str, str, str], dict] = {}
    for row in forecast.itertuples(index=False, name=None):
        station, date_text, decision_utc, fold_id, local_text, location, scale, survival_text = row
        event_date = parse_date(date_text)
        local_time = time.fromisoformat(str(local_text))
        query_keys[(str(station), str(date_text), str(decision_utc))] = {
            "station": str(station), "event_date": event_date, "date_ordinal": event_date.toordinal(),
            "doy": doy366(event_date), "slot": local_time.hour * 60 + local_time.minute,
            "fold_id": int(fold_id), "local_time": str(local_text),
            "base_location": float(location), "base_scale": float(scale),
            "base_survival": parse_survival(survival_text),
        }

    groups: dict[tuple[str, int], list[tuple[int, int, float, float, float]]] = defaultdict(list)
    test_state: dict[tuple[str, str, str], tuple[float | None, float | None]] = {}
    seen_test: set[tuple[str, str, str]] = set()
    for item in preflight["partition_hashes"]:
        path = PROJECT_ROOT / Path(item["path"])
        for chunk in pd.read_csv(path, usecols=PANEL_FEATURE_COLUMNS, chunksize=50000, dtype={
            "station": "string", "event_local_date": "string", "decision_time_utc": "string",
        }):
            chunk = chunk[PANEL_FEATURE_COLUMNS]
            for station, date_text, decision_utc, maximum, consensus, label in chunk.itertuples(index=False, name=None):
                station_name = str(station)
                event_date = parse_date(date_text)
                slot = local_slot(decision_utc, zones[station_name])
                key = (station_name, str(date_text), str(decision_utc))
                if key in query_keys:
                    if key in seen_test:
                        raise RuntimeError(f"duplicate Stage-1 test key: {key}")
                    seen_test.add(key)
                    expected_slot = int(query_keys[key]["slot"])
                    if slot != expected_slot:
                        raise RuntimeError(f"#53/Stage-1 local time mismatch at {key}")
                    max_value = float(maximum) if finite(maximum) else None
                    consensus_value = float(consensus) if finite(consensus) else None
                    test_state[key] = (max_value, consensus_value)
                if finite(maximum) and finite(consensus) and finite(label):
                    max_value = float(maximum)
                    consensus_value = float(consensus)
                    label_value = float(label)
                    groups[(station_name, slot)].append((
                        event_date.toordinal(), doy366(event_date), consensus_value - max_value,
                        label_value - max_value, parse_utc(decision_utc).timestamp(),
                    ))
    if seen_test != set(query_keys):
        raise RuntimeError(f"Stage-1 exact test key mismatch: {len(seen_test)} / {len(query_keys)}")

    arrays = {}
    for group_key, rows in groups.items():
        rows.sort(key=lambda item: item[0])
        ordinals = np.asarray([row[0] for row in rows], dtype=np.int32)
        arrays[group_key] = (
            ordinals,
            np.asarray([row[1] for row in rows], dtype=np.int16),
            np.asarray([row[2] for row in rows], dtype=float),
            np.asarray([row[3] for row in rows], dtype=float),
            np.asarray([row[4] for row in rows], dtype=float),
        )

    output = []
    for key, query in query_keys.items():
        maximum, consensus = test_state[key]
        baseline = query["base_survival"]
        support = 0
        reason = ""
        samples = None
        if maximum is None:
            reason = "missing_asof_maximum"
        elif consensus is None:
            reason = "missing_consensus"
        else:
            group = arrays.get((query["station"], query["slot"]))
            if group is None:
                reason = "no_station_time_history"
            else:
                ordinals, doys, gaps, residuals, utc_timestamps = group
                mask = (ordinals < query["date_ordinal"] - 7) & (
                    np.minimum(np.abs(doys - query["doy"]), 366 - np.abs(doys - query["doy"])) <= 45
                )
                eligible = np.flatnonzero(mask)
                # DST can create two UTC rows at one civil-local slot. Each date
                # contributes once: use its closest gap, breaking exact ties by
                # the later UTC observation.
                gap = consensus - maximum
                if eligible.size:
                    distances = np.abs(gaps[eligible] - gap)
                    by_date = np.lexsort((
                        -utc_timestamps[eligible], distances, ordinals[eligible],
                    ))
                    date_order = ordinals[eligible][by_date]
                    first_for_date = np.r_[True, date_order[1:] != date_order[:-1]]
                    distinct_eligible = eligible[by_date[first_for_date]]
                else:
                    distinct_eligible = np.asarray([], dtype=int)
                support = int(len(distinct_eligible))
                if len(distinct_eligible) < EXPECTED_K:
                    reason = "fewer_than_50_eligible_labeled_analogs"
                else:
                    distances = np.abs(gaps[distinct_eligible] - gap)
                    # Nearest forecast-to-maximum gap; ties favor the most recent eligible event date.
                    order = np.lexsort((-ordinals[distinct_eligible], distances))
                    selected = distinct_eligible[order[:EXPECTED_K]]
                    samples = maximum + residuals[selected]
        if samples is None:
            survival = baseline
            if not reason:
                reason = "fallback"
            median = query["base_location"]
            logit_95 = math.log(19.0)
            lower = query["base_location"] - query["base_scale"] * logit_95
            upper = query["base_location"] + query["base_scale"] * logit_95
            analog_count = 0
        else:
            survival = (samples[:, None] >= GRID[None, :]).mean(axis=0)
            median = float(np.quantile(samples, 0.50, method="linear"))
            lower = float(np.quantile(samples, 0.05, method="linear"))
            upper = float(np.quantile(samples, 0.95, method="linear"))
            analog_count = EXPECTED_K
            reason = "analog_ensemble"
        if np.any(np.diff(survival) > 1e-12) or not np.isfinite(survival).all():
            raise RuntimeError(f"candidate survival invalid at {key}")
        if np.min(survival) < -1e-12 or np.max(survival) > 1 + 1e-12:
            raise RuntimeError(f"candidate survival outside [0,1] at {key}")
        output.append({
            "station": query["station"], "event_local_date": key[1], "decision_time_utc": key[2],
            "fold_id": query["fold_id"], "local_time": query["local_time"],
            "max_temp_so_far_f": maximum, "consensus_remaining_max_f": consensus,
            "baseline_location_f": query["base_location"], "baseline_scale_f": query["base_scale"],
            "analog_gap_f": (consensus - maximum) if maximum is not None and consensus is not None else None,
            "eligible_analog_count": support, "analog_count_used": analog_count,
            "fallback_reason": reason, "candidate_median_f": median,
            "candidate_q05_f": lower, "candidate_q95_f": upper,
            "candidate_survival_40_to_110_f": "|".join(f"{value:.12g}" for value in survival),
            "baseline_survival_40_to_110_f": "|".join(f"{value:.12g}" for value in baseline),
        })
    return pd.DataFrame(output)


def bootstrap_delta(scored: pd.DataFrame, draws: int = 4000, seed: int = 20261105) -> dict:
    daily = scored.groupby(["station", "event_local_date"], as_index=False).agg(
        baseline_crps_f=("baseline_crps_f", "mean"), candidate_crps_f=("candidate_crps_f", "mean"),
    )
    daily["delta_f"] = daily["candidate_crps_f"] - daily["baseline_crps_f"]
    stations = sorted(daily["station"].unique())
    station_values = {
        station: daily.loc[daily["station"] == station, "delta_f"].to_numpy(dtype=float)
        for station in stations
    }
    rng = np.random.default_rng(seed)
    bootstrap = np.empty(draws, dtype=float)
    for index in range(draws):
        means = []
        for station in stations:
            values = station_values[station]
            sampled = rng.integers(0, len(values), size=len(values))
            means.append(float(values[sampled].mean()))
        bootstrap[index] = float(np.mean(means))
    return {
        "draws": draws, "seed": seed,
        "ci95_low": float(np.quantile(bootstrap, 0.025, method="linear")),
        "ci95_high": float(np.quantile(bootstrap, 0.975, method="linear")),
        "station_date_counts": {station: int(len(values)) for station, values in station_values.items()},
    }


def main() -> None:
    if SCORE_STARTED.exists() or METRICS_PATH.exists() or SCORED_PREDICTIONS.exists():
        raise RuntimeError("the single locked outcome-scoring allowance has already been used")
    preflight, inputs, forecast = load_and_verify_inputs()
    # The Stage-1 target values are used only as training analogs under the strict date embargo.
    candidate = build_candidate_forecasts(forecast, inputs["schema"], preflight)
    if len(candidate) != 42657 or candidate.duplicated(KEY).any():
        raise RuntimeError("candidate prediction key population changed")
    write_deterministic_gzip_csv(candidate, CANDIDATE_PREDICTIONS)
    candidate_hash = sha256_file(CANDIDATE_PREDICTIONS)

    SCORED_DIR.mkdir(parents=True, exist_ok=True)
    state = {
        "experiment_id": EXPERIMENT_ID,
        "outcome_scoring_started_utc": datetime.now(timezone.utc).isoformat(),
        "candidate_predictions_sha256": candidate_hash,
        "scorer_sha256": sha256_file(Path(__file__)),
        "preflight_sha256": sha256_file(PREFLIGHT),
        "score_allowance": "consumed before loading #53 label_f or saved CRPS fields",
    }
    SCORE_STARTED.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # Outcome fields are opened only after the candidate distribution file is frozen on disk.
    outcomes = pd.read_csv(PREDICTIONS, usecols=OUTCOME_COLUMNS, dtype={
        "station": "string", "event_local_date": "string", "decision_time_utc": "string",
    })[OUTCOME_COLUMNS]
    if len(outcomes) != len(candidate) or outcomes.duplicated(KEY).any():
        raise RuntimeError("outcome key population differs from frozen candidate")
    scored = candidate.merge(outcomes, on=KEY, how="inner", validate="one_to_one")
    if len(scored) != 42657:
        raise RuntimeError("candidate/outcome exact key join failed")
    if scored["label_f"].isna().any() or not np.isfinite(scored["label_f"].to_numpy(dtype=float)).all():
        raise RuntimeError("nonfinite #53 test labels")
    survival_candidates = [parse_survival(value) for value in scored["candidate_survival_40_to_110_f"].to_numpy()]
    survival_baselines = [parse_survival(value) for value in scored["baseline_survival_40_to_110_f"].to_numpy()]
    labels = scored["label_f"].to_numpy(dtype=float)
    saved_baseline = scored["composite_crps_f"].to_numpy(dtype=float)
    candidate_scores = np.empty(len(scored), dtype=float)
    baseline_scores = np.empty(len(scored), dtype=float)
    for index, label in enumerate(labels):
        candidate_scores[index] = crps_grid(survival_candidates[index], float(label))
        baseline_scores[index] = crps_grid(survival_baselines[index], float(label))
    max_baseline_reproduction_error = float(np.max(np.abs(baseline_scores - saved_baseline)))
    if max_baseline_reproduction_error > 1e-6:
        raise RuntimeError(f"#53 parent CRPS reproduction failed: {max_baseline_reproduction_error}")
    scored["candidate_crps_f"] = candidate_scores
    scored["baseline_crps_f"] = baseline_scores
    scored["crps_delta_f"] = candidate_scores - baseline_scores
    scored["candidate_central90_covered"] = (
        (labels >= scored["candidate_q05_f"].to_numpy(dtype=float))
        & (labels <= scored["candidate_q95_f"].to_numpy(dtype=float))
    )
    base_lower = scored["baseline_location_f"].to_numpy(dtype=float) - math.log(19.0) * scored["baseline_scale_f"].to_numpy(dtype=float)
    base_upper = scored["baseline_location_f"].to_numpy(dtype=float) + math.log(19.0) * scored["baseline_scale_f"].to_numpy(dtype=float)
    scored["baseline_central90_covered"] = (labels >= base_lower) & (labels <= base_upper)

    station_date = scored.groupby(["station", "event_local_date"], as_index=False).agg(
        baseline_crps_f=("baseline_crps_f", "mean"), candidate_crps_f=("candidate_crps_f", "mean"),
        candidate_central90_covered=("candidate_central90_covered", "mean"),
        baseline_central90_covered=("baseline_central90_covered", "mean"),
        eligible_analog_count=("eligible_analog_count", "mean"), fallback_rows=("analog_count_used", lambda values: int((values < EXPECTED_K).sum())),
    )
    baseline_by_station = station_date.groupby("station")["baseline_crps_f"].mean()
    candidate_by_station = station_date.groupby("station")["candidate_crps_f"].mean()
    station_delta = candidate_by_station - baseline_by_station
    baseline_mean = float(baseline_by_station.mean())
    candidate_mean = float(candidate_by_station.mean())
    delta = candidate_mean - baseline_mean
    ci = bootstrap_delta(scored)
    candidate_coverage = float(station_date.groupby("station")["candidate_central90_covered"].mean().mean())
    baseline_coverage = float(station_date.groupby("station")["baseline_central90_covered"].mean().mean())
    coverage_error_degradation = abs(candidate_coverage - 0.90) - abs(baseline_coverage - 0.90)
    candidate_p99 = float(np.quantile(candidate_scores, 0.99, method="linear"))
    baseline_p99 = float(np.quantile(baseline_scores, 0.99, method="linear"))
    improving_stations = int((station_delta < 0).sum())
    worst_station_delta = float(station_delta.max())
    gates = {
        "practical_crps_delta_le_minus_0_005f": delta <= -0.005,
        "paired_station_date_ci_upper_below_zero": ci["ci95_high"] < 0,
        "at_least_6_of_8_station_means_improve": improving_stations >= 6,
        "no_station_worsens_more_than_0_02f": worst_station_delta <= 0.02,
        "central90_absolute_coverage_error_degrades_at_most_1pp": coverage_error_degradation <= 0.01,
        "p99_row_crps_degrades_at_most_0_25f": candidate_p99 - baseline_p99 <= 0.25,
    }
    passes = all(gates.values())
    verdict = "ADVANCE_FRESH_CONFIRMATION_ONLY" if passes else (
        "INCONCLUSIVE" if delta <= -0.005 and not ci["ci95_high"] < 0 else "REJECT"
    )
    scored_path = SCORED_PREDICTIONS
    scored_columns = [*KEY, "fold_id", "local_time", "label_f", "max_temp_so_far_f",
                      "consensus_remaining_max_f", "baseline_location_f", "baseline_scale_f",
                      "eligible_analog_count", "analog_count_used",
                      "fallback_reason", "candidate_median_f", "candidate_q05_f", "candidate_q95_f",
                      "candidate_crps_f", "baseline_crps_f", "crps_delta_f",
                      "candidate_survival_40_to_110_f", "baseline_survival_40_to_110_f"]
    write_deterministic_gzip_csv(scored[scored_columns], scored_path)
    scored_hash = sha256_file(scored_path)
    candidate_station_means = []
    for station in sorted(station_delta.index):
        group = station_date[station_date["station"] == station]
        candidate_station_means.append({
            "station": station, "station_dates": int(len(group)),
            "candidate_crps_f": float(candidate_by_station.loc[station]),
            "baseline_crps_f": float(baseline_by_station.loc[station]),
            "delta_f": float(station_delta.loc[station]),
        })
    band_rows = scored.copy()
    band_rows["local_hour"] = band_rows["local_time"].map(lambda value: time.fromisoformat(str(value)).hour)
    band_rows["local_time_band"] = np.where(band_rows["local_hour"] < 10, "05-09",
                                             np.where(band_rows["local_hour"] < 15, "10-14", "15-19"))
    band_summary = []
    for band, group in band_rows.groupby("local_time_band"):
        station_means = group.groupby(["station", "event_local_date"])[["candidate_crps_f", "baseline_crps_f"]].mean().groupby("station").mean()
        band_summary.append({
            "band": band, "rows": int(len(group)),
            "candidate_crps_f": float(station_means["candidate_crps_f"].mean()),
            "baseline_crps_f": float(station_means["baseline_crps_f"].mean()),
            "delta_f": float((station_means["candidate_crps_f"] - station_means["baseline_crps_f"]).mean()),
        })
    monthly_summary = []
    scored["month"] = scored["event_local_date"].str[:7]
    for month, group in scored.groupby("month"):
        station_means = group.groupby(["station", "event_local_date"])[["candidate_crps_f", "baseline_crps_f"]].mean().groupby("station").mean()
        monthly_summary.append({
            "month": month, "rows": int(len(group)),
            "candidate_crps_f": float(station_means["candidate_crps_f"].mean()),
            "baseline_crps_f": float(station_means["baseline_crps_f"].mean()),
            "delta_f": float((station_means["candidate_crps_f"] - station_means["baseline_crps_f"]).mean()),
        })
    metrics = {
        "experiment_id": EXPERIMENT_ID, "board_task": 87, "verdict": verdict,
        "exposure": "exposed ACIS-proxy development only; no settlement/execution/production claim",
        "data_collection": "none; existing local files only",
        "scope": {"rows": len(scored), "station_dates": int(scored.groupby(KEY[:2]).ngroups),
                  "station_fold_groups": int(scored.groupby(["station", "fold_id"]).ngroups),
                  "stations": sorted(scored["station"].unique().tolist())},
        "primary": {"candidate_crps_f": candidate_mean, "baseline_r7_53_crps_f": baseline_mean,
                    "delta_f": delta, "paired_station_date_bootstrap_95ci_f": [ci["ci95_low"], ci["ci95_high"]],
                    "bootstrap": ci, "improving_stations": improving_stations,
                    "worst_station_delta_f": worst_station_delta},
        "station_results": candidate_station_means,
        "distribution_diagnostics": {
            "candidate_central90_coverage": candidate_coverage,
            "baseline_central90_coverage": baseline_coverage,
            "central90_absolute_coverage_error_degradation_pp": coverage_error_degradation * 100,
            "candidate_p99_row_crps_f": candidate_p99,
            "baseline_p99_row_crps_f": baseline_p99,
            "p99_row_crps_delta_f": candidate_p99 - baseline_p99,
        },
        "analog_support": {
            "k": EXPECTED_K,
            "rows_using_analog_distribution": int((scored["analog_count_used"] == EXPECTED_K).sum()),
            "rows_fallback": int((scored["analog_count_used"] < EXPECTED_K).sum()),
            "support_count_quantiles": {
                "min": int(scored["eligible_analog_count"].min()),
                "p25": float(scored["eligible_analog_count"].quantile(0.25)),
                "median": float(scored["eligible_analog_count"].median()),
                "p75": float(scored["eligible_analog_count"].quantile(0.75)),
                "max": int(scored["eligible_analog_count"].max()),
            },
            "fallback_reasons": {str(key): int(value) for key, value in scored["fallback_reason"].value_counts(dropna=False).items()},
        },
        "by_local_time_band": band_summary, "by_event_month": monthly_summary,
        "advance_gates": gates,
        "input_identities": {
            "preflight_sha256": sha256_file(PREFLIGHT), "preflight_inventory_sha256": preflight["read_partition_inventory_sha256"],
            "panel_manifest_sha256": sha256_file(PANEL_MANIFEST), "schema_sha256": sha256_file(SCHEMA_PATH),
            "r7_53_predictions_sha256": sha256_file(PREDICTIONS), "r7_53_source_commit": inputs["source_head"],
            "partition_count": len(preflight["partition_hashes"]),
            "candidate_predictions_sha256": candidate_hash,
            "scored_predictions_sha256": scored_hash,
            "scorer_sha256": sha256_file(Path(__file__)),
            "registry_sha256": sha256_file(REGISTRY),
        },
        "notes": [
            "Candidate distribution is built and written before #53 label_f and stored score columns are opened.",
            "The source maximum is a soft distribution origin; negative historical increments are retained.",
            "Training analog eligibility is strictly earlier than the target event date minus seven calendar days.",
            "All scores are retrospective, exposed ACIS-proxy development results; source receipt and exact settlement operators are unresolved.",
        ],
    }
    METRICS_PATH.write_text(json.dumps(metrics, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"verdict": verdict, "candidate_crps_f": candidate_mean,
                      "baseline_crps_f": baseline_mean, "delta_f": delta,
                      "ci95": [ci["ci95_low"], ci["ci95_high"]],
                      "improving_stations": improving_stations,
                      "rows_using_analog_distribution": metrics["analog_support"]["rows_using_analog_distribution"],
                      "rows_fallback": metrics["analog_support"]["rows_fallback"],
                      "metrics_path": str(METRICS_PATH)}, sort_keys=True))


if __name__ == "__main__":
    main()

