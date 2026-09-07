"""Build the pre-July exact-05 innovation training surface and frozen betas.

This program reads only the already-inspected historical weather rows and the
already-committed OOF C0 predictions.  It fetches native hourly HRRR/GFS values
for temporal alignment, validates native source consistency against the frozen
historical source at overlapping valid times, constructs past-only rolling
bias innovations, and fits the zero-intercept second-stage coefficients.

It never reads July-August labels or scores the fresh confirmation block.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import os
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "scripts/research"
if str(RESEARCH) not in sys.path:
    sys.path.insert(0, str(RESEARCH))

import collect_intraday_probability_residual_innovation_v2_forecasts as native  # noqa: E402


DEFAULT_CONFIG = ROOT / "configs/intraday_probability_residual_innovation_v2.json"
HRRR_CONFIG = ROOT / "configs/hrrr_zarr_every_cycle_v1.json"
GFS_CONFIG = ROOT / "configs/gfs_gdex_every_cycle_v1.json"
GRID_MAP = ROOT / "configs/hrrr_zarr_grid_map_v1.json"
STATION_CATALOG = ROOT / "configs/geographic_rich_native_transfer_v1.json"


class V2TrainingError(RuntimeError):
    pass


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def number(text: str | None) -> float:
    try:
        value = float((text or "").strip())
    except ValueError:
        return float("nan")
    return value if math.isfinite(value) else float("nan")


def exact05_rows(config: dict[str, Any]) -> list[dict[str, str]]:
    package_contract = config["historical_residual_training_package"]
    package_path = ROOT / package_contract["path"]
    if sha256(package_path) != package_contract["sha256"]:
        raise V2TrainingError("historical training package identity mismatch")
    package = json.loads(package_path.read_text(encoding="utf-8"))
    rows: list[dict[str, str]] = []
    for station, timezone_name in sorted(config["stations"].items()):
        entry = package["stations"][station]
        path = ROOT / entry["view_path"]
        if sha256(path) != entry["view_sha256"]:
            raise V2TrainingError(f"{station} historical view identity mismatch")
        tz = ZoneInfo(timezone_name)
        with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
            for raw in csv.DictReader(handle):
                decision = native.parse_utc(raw["decision_time_utc"])
                local = decision.astimezone(tz)
                if (local.hour, local.minute, local.second) == (5, 0, 0):
                    rows.append(dict(raw))
    rows.sort(key=lambda row: (row["station"], row["event_local_date"], row["decision_time_utc"]))
    return rows


def interpolate(
    observation: datetime, cycle: datetime, lower_hour: int, upper_hour: int,
    lower_value: float, upper_value: float, max_minutes: float
) -> float:
    lower_time = cycle + timedelta(hours=lower_hour)
    upper_time = cycle + timedelta(hours=upper_hour)
    if not (lower_time <= observation <= upper_time):
        return float("nan")
    if max(
        abs((observation - lower_time).total_seconds()) / 60.0,
        abs((upper_time - observation).total_seconds()) / 60.0,
    ) > max_minutes:
        return float("nan")
    if upper_time == lower_time:
        return lower_value
    fraction = (observation - lower_time).total_seconds() / (upper_time - lower_time).total_seconds()
    return lower_value + fraction * (upper_value - lower_value)


def solar_regime(config: dict[str, Any], elevation: float) -> str:
    for rule in config["bias_climatology"]["solar_regimes"]:
        if float(rule["min_inclusive"]) <= elevation < float(rule["max_exclusive"]):
            return str(rule["name"])
    raise V2TrainingError(f"solar elevation outside frozen regimes: {elevation}")


def expected_bias(
    all_rows: list[dict[str, Any]], index: int, model: str, config: dict[str, Any]
) -> tuple[float, str, int]:
    row = all_rows[index]
    station = row["station"]
    day = date.fromisoformat(row["event_local_date"])
    lookback = int(config["bias_climatology"]["lookback_calendar_days"])
    minimum_regime = int(config["bias_climatology"]["minimum_regime_values"])
    minimum_fallback = int(config["bias_climatology"]["minimum_fallback_values"])
    regime = row["solar_regime"]
    field = f"aligned_{model}_obs_error_f"
    candidates = []
    for prior in all_rows:
        if prior["station"] != station:
            continue
        prior_day = date.fromisoformat(prior["event_local_date"])
        delta = (day - prior_day).days
        if not (1 <= delta <= lookback):
            continue
        value = float(prior[field])
        if math.isfinite(value):
            candidates.append(prior)
    regime_values = [float(item[field]) for item in candidates if item["solar_regime"] == regime]
    if len(regime_values) >= minimum_regime:
        return float(np.mean(regime_values)), "station_model_solar_120d", len(regime_values)
    fallback = [float(item[field]) for item in candidates]
    if len(fallback) >= minimum_fallback:
        return float(np.mean(fallback)), "station_model_120d_fallback", len(fallback)
    return float("nan"), "insufficient_history", len(fallback)


def write_csv_gz(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=fields, lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)
    os.replace(temporary, path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    if config.get("status") != "FROZEN_BEFORE_FRESH_LABEL_COLLECTION_OR_SCORING":
        raise V2TrainingError("experiment is not in frozen pre-score status")

    prediction_contract = config["second_stage_training_predictions"]
    prediction_path = ROOT / prediction_contract["path"]
    if sha256(prediction_path) != prediction_contract["sha256"]:
        raise V2TrainingError("OOF prediction identity mismatch")
    predictions: dict[tuple[str, str, str], dict[str, str]] = {}
    with gzip.open(prediction_path, "rt", encoding="utf-8", newline="") as handle:
        for raw in csv.DictReader(handle):
            key = (raw["station"], raw["event_local_date"], raw["decision_time_utc"])
            predictions[key] = raw
    if len(predictions) != int(prediction_contract["expected_rows"]):
        raise V2TrainingError("OOF prediction row count mismatch")

    historical = exact05_rows(config)
    station_doc = json.loads(STATION_CATALOG.read_text(encoding="utf-8"))["stations"]
    stations = {station: station_doc[station] for station in config["stations"]}
    full_grid = json.loads(GRID_MAP.read_text(encoding="utf-8"))
    grid = dict(full_grid)
    grid["stations"] = {station: full_grid["stations"][station] for station in config["stations"]}
    hcfg = json.loads(HRRR_CONFIG.read_text(encoding="utf-8"))
    gcfg = json.loads(GFS_CONFIG.read_text(encoding="utf-8"))
    cache_root = ROOT / config["fresh_source_root"] / "historical_alignment_cache"

    requests: dict[str, dict[str, Any]] = {}
    for raw in historical:
        obs = native.parse_utc(raw["current_observation_time_utc"])
        for model in ("hrrr", "gfs"):
            cycle_text = raw[f"{model}_selected_cycle_utc"].strip()
            if raw.get("current_observation_source_product") != "page2":
                continue
            if not cycle_text:
                continue
            cycle = native.parse_utc(cycle_text)
            offset = (obs - cycle).total_seconds() / 3600.0
            hours = {int(math.floor(offset)), int(math.ceil(offset))}
            if model == "hrrr":
                # Also fetch the frozen current-valid hour for source reproduction.
                valid_text = raw["hrrr_selected_current_valid_time_utc"].strip()
                if valid_text:
                    hours.add(int(round((native.parse_utc(valid_text) - cycle).total_seconds() / 3600.0)))
                for hour in hours:
                    if 0 <= hour <= 19:
                        key = f"hrrr|{native.utc_text(cycle)}|{hour}|temperature_2m"
                        requests[key] = {"model": model, "cycle": cycle, "hour": hour}
            else:
                valid_text = raw["gfs_selected_current_valid_time_utc"].strip()
                if valid_text:
                    hours.add(int(round((native.parse_utc(valid_text) - cycle).total_seconds() / 3600.0)))
                for hour in hours:
                    if 0 <= hour <= 120:
                        key = f"gfs|{native.utc_text(cycle)}|{hour}"
                        requests[key] = {"model": model, "cycle": cycle, "hour": hour}

    def collect_one(item: tuple[str, dict[str, Any]]) -> str:
        key, request = item
        if request["model"] == "hrrr":
            fetch = lambda: native.hrrr_request(
                hcfg, grid, request["cycle"], request["hour"], ["temperature_2m"]
            )
        else:
            fetch = lambda: native.gfs_request(gcfg, stations, request["cycle"], request["hour"])
        native.cache_get_or_fetch(cache_root / request["model"], key, fetch)
        return key

    failures = []
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as executor:
        futures = {executor.submit(collect_one, item): item[0] for item in requests.items()}
        completed = 0
        for future in as_completed(futures):
            try:
                future.result()
            except Exception as exc:
                failures.append({"request_key": futures[future], "error": f"{type(exc).__name__}:{exc}"})
            completed += 1
            if completed == 1 or completed % 250 == 0:
                print(json.dumps({"historical_requests_completed": completed, "total": len(requests), "failures": len(failures)}), flush=True)
    if failures:
        raise V2TrainingError(f"historical native collection failures: {failures[:5]}")

    def load_request(key: str, model: str) -> dict[str, Any]:
        path = native.cache_path(cache_root / model, key)
        with gzip.open(path, "rt", encoding="ascii") as handle:
            record = json.load(handle)
        return record["payload"]

    output: list[dict[str, Any]] = []
    reproduction_diffs = {"hrrr": [], "gfs": []}
    max_minutes = float(config["time_alignment"]["maximum_bracket_distance_minutes"])
    for raw in historical:
        row: dict[str, Any] = {
            "station": raw["station"],
            "event_local_date": raw["event_local_date"],
            "decision_time_utc": raw["decision_time_utc"],
            "observation_time_utc": raw["current_observation_time_utc"],
            "observation_temp_f": number(raw["current_temp_f"]),
            "solar_elevation_deg": number(raw["solar_elevation_deg"]),
        }
        row["solar_regime"] = solar_regime(config, row["solar_elevation_deg"])
        observation = native.parse_utc(row["observation_time_utc"])
        for model in ("hrrr", "gfs"):
            cycle_text = raw[f"{model}_selected_cycle_utc"].strip()
            aligned = float("nan")
            model_at_obs = float("nan")
            if raw.get("current_observation_source_product") != "page2":
                row[f"aligned_{model}_model_temp_f"] = model_at_obs
                row[f"aligned_{model}_obs_error_f"] = aligned
                continue
            if cycle_text:
                cycle = native.parse_utc(cycle_text)
                offset = (observation - cycle).total_seconds() / 3600.0
                low, high = int(math.floor(offset)), int(math.ceil(offset))
                if model == "hrrr" and 0 <= low <= high <= 19:
                    lk = f"hrrr|{native.utc_text(cycle)}|{low}|temperature_2m"
                    hk = f"hrrr|{native.utc_text(cycle)}|{high}|temperature_2m"
                    lv = float(load_request(lk, model)["values"]["temperature_2m"][raw["station"]])
                    hv = float(load_request(hk, model)["values"]["temperature_2m"][raw["station"]])
                    model_at_obs = interpolate(observation, cycle, low, high, lv, hv, max_minutes)
                elif model == "gfs" and 0 <= low <= high <= 120:
                    lk = f"gfs|{native.utc_text(cycle)}|{low}"
                    hk = f"gfs|{native.utc_text(cycle)}|{high}"
                    lv = float(load_request(lk, model)["values"][raw["station"]])
                    hv = float(load_request(hk, model)["values"][raw["station"]])
                    model_at_obs = interpolate(observation, cycle, low, high, lv, hv, max_minutes)
                if math.isfinite(model_at_obs) and math.isfinite(row["observation_temp_f"]):
                    aligned = row["observation_temp_f"] - model_at_obs

                # Native-vs-frozen reproduction at the old selected-current valid time.
                valid_text = raw[f"{model}_selected_current_valid_time_utc"].strip()
                frozen_current = number(raw[f"{model}_selected_current_f"])
                if valid_text and math.isfinite(frozen_current):
                    valid = native.parse_utc(valid_text)
                    hour = int(round((valid - cycle).total_seconds() / 3600.0))
                    if model == "hrrr":
                        key = f"hrrr|{native.utc_text(cycle)}|{hour}|temperature_2m"
                        native_current = float(load_request(key, model)["values"]["temperature_2m"][raw["station"]])
                    else:
                        key = f"gfs|{native.utc_text(cycle)}|{hour}"
                        native_current = float(load_request(key, model)["values"][raw["station"]])
                    reproduction_diffs[model].append(native_current - frozen_current)
            row[f"aligned_{model}_model_temp_f"] = model_at_obs
            row[f"aligned_{model}_obs_error_f"] = aligned
        output.append(row)

    # Past-only innovation on the full exact-05 history.
    for index, row in enumerate(output):
        for model in ("hrrr", "gfs"):
            bias, method, n = expected_bias(output, index, model, config)
            raw_error = float(row[f"aligned_{model}_obs_error_f"])
            row[f"expected_{model}_bias_f"] = bias
            row[f"expected_{model}_bias_method"] = method
            row[f"expected_{model}_bias_n"] = n
            row[f"{model}_innovation_f"] = raw_error - bias if math.isfinite(raw_error) and math.isfinite(bias) else float("nan")

    # Join only the 791 old OOF C0 rows for the frozen second-stage target.
    training = []
    for row in output:
        key = (row["station"], row["event_local_date"], row["decision_time_utc"])
        pred = predictions.get(key)
        if pred is None:
            continue
        joined = dict(row)
        joined["c0_location_f"] = number(pred["c0_location_f"])
        joined["label_max_temp_f"] = number(pred["label_max_temp_f"])
        joined["second_stage_target_f"] = joined["label_max_temp_f"] - joined["c0_location_f"]
        training.append(joined)
    if len(training) != len(predictions):
        raise V2TrainingError(f"OOF training join mismatch: {len(training)} != {len(predictions)}")

    def fit_single(field: str) -> tuple[float, int]:
        finite = [row for row in training if math.isfinite(float(row[field]))]
        x = np.asarray([float(row[field]) for row in finite], dtype=float)
        y = np.asarray([float(row["second_stage_target_f"]) for row in finite], dtype=float)
        counts: dict[str, int] = {}
        for row in finite:
            counts[row["station"]] = counts.get(row["station"], 0) + 1
        weights = np.asarray([1.0 / counts[row["station"]] for row in finite], dtype=float)
        denom = float(np.sum(weights * x * x))
        if denom <= 0:
            raise V2TrainingError(f"zero information for {field}")
        return float(np.sum(weights * x * y) / denom), len(finite)

    beta_h, n_h = fit_single("hrrr_innovation_f")
    beta_g, n_g = fit_single("gfs_innovation_f")
    both = [
        row for row in training
        if math.isfinite(float(row["hrrr_innovation_f"])) and math.isfinite(float(row["gfs_innovation_f"]))
    ]
    x_both = np.asarray([[row["hrrr_innovation_f"], row["gfs_innovation_f"]] for row in both], dtype=float)
    y_both = np.asarray([row["second_stage_target_f"] for row in both], dtype=float)
    both_counts: dict[str, int] = {}
    for row in both:
        both_counts[row["station"]] = both_counts.get(row["station"], 0) + 1
    both_weights = np.asarray([1.0 / both_counts[row["station"]] for row in both], dtype=float)
    root_weights = np.sqrt(both_weights)
    beta_hg, *_ = np.linalg.lstsq(x_both * root_weights[:, None], y_both * root_weights, rcond=None)

    out_root = ROOT / config["fresh_feature_root"]
    report_root = ROOT / config["report_root"]
    fields = [
        "station", "event_local_date", "decision_time_utc", "observation_time_utc",
        "observation_temp_f", "solar_elevation_deg", "solar_regime",
        "aligned_hrrr_model_temp_f", "aligned_hrrr_obs_error_f", "expected_hrrr_bias_f",
        "expected_hrrr_bias_method", "expected_hrrr_bias_n", "hrrr_innovation_f",
        "aligned_gfs_model_temp_f", "aligned_gfs_obs_error_f", "expected_gfs_bias_f",
        "expected_gfs_bias_method", "expected_gfs_bias_n", "gfs_innovation_f",
        "c0_location_f", "label_max_temp_f", "second_stage_target_f",
    ]
    rendered = []
    for row in training:
        rendered.append({field: row.get(field, "") for field in fields})
    training_path = out_root / "second_stage_training_exact05.csv.gz"
    write_csv_gz(training_path, rendered, fields)

    historical_fields = [field for field in fields if field not in {
        "c0_location_f", "label_max_temp_f", "second_stage_target_f"
    }]
    historical_rendered = [
        {field: row.get(field, "") for field in historical_fields}
        for row in output
    ]
    historical_path = out_root / "historical_alignment_exact05.csv.gz"
    write_csv_gz(historical_path, historical_rendered, historical_fields)

    reproduction = {}
    for model, differences in reproduction_diffs.items():
        array = np.asarray(differences, dtype=float)
        reproduction[model] = {
            "comparisons": int(len(array)),
            "mean_native_minus_frozen_f": float(np.mean(array)) if len(array) else None,
            "max_abs_native_minus_frozen_f": float(np.max(np.abs(array))) if len(array) else None,
            "p99_abs_native_minus_frozen_f": float(np.quantile(np.abs(array), 0.99)) if len(array) else None,
        }
    model = {
        "schema_version": 1,
        "experiment_id": config["experiment_id"],
        "fresh_confirmation_labels_read": False,
        "training_rows": len(training),
        "primary": {"feature": "hrrr_innovation_f", "intercept": 0.0, "beta": beta_h, "finite_rows": n_h},
        "secondary_gfs": {"feature": "gfs_innovation_f", "intercept": 0.0, "beta": beta_g, "finite_rows": n_g},
        "secondary_hg": {
            "features": ["hrrr_innovation_f", "gfs_innovation_f"],
            "intercept": 0.0,
            "betas": [float(beta_hg[0]), float(beta_hg[1])],
            "finite_rows": len(both),
        },
        "native_vs_frozen_source_reproduction": reproduction,
        "station_weighting": "equal_total_weight_per_station_among_finite_rows",
        "training_surface": {
            "path": training_path.relative_to(ROOT).as_posix(),
            "bytes": training_path.stat().st_size,
            "sha256": sha256(training_path),
        },
        "historical_alignment_surface": {
            "path": historical_path.relative_to(ROOT).as_posix(),
            "rows": len(output),
            "bytes": historical_path.stat().st_size,
            "sha256": sha256(historical_path),
        },
    }
    report_root.mkdir(parents=True, exist_ok=True)
    model_path = report_root / "SECOND_STAGE_MODEL.json"
    model_path.write_text(json.dumps(model, sort_keys=True, separators=(",", ":")) + "\n", encoding="ascii")
    print(json.dumps(model, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
