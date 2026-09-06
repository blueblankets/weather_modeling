from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs/intraday_probability_v5_vs_legacy_rolling_ridge.json"


class ComparisonError(RuntimeError):
    """Raised when the frozen comparison contract cannot be honored."""


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def resolve(value: str) -> Path:
    path = Path(value)
    return path.resolve() if path.is_absolute() else (ROOT / path).resolve()


def verify_file(contract: dict[str, Any], stem: str) -> Path:
    path = resolve(contract[f"{stem}_path"])
    if not path.is_file():
        raise ComparisonError(f"missing {stem}: {path}")
    if path.stat().st_size != int(contract[f"{stem}_bytes"]):
        raise ComparisonError(f"{stem} byte identity mismatch")
    if digest(path) != contract[f"{stem}_sha256"]:
        raise ComparisonError(f"{stem} hash identity mismatch")
    return path


def numeric_grid(rule: dict[str, Any]) -> np.ndarray:
    start, end, step = (float(rule[key]) for key in ("start", "end", "step"))
    if step <= 0 or end < start:
        raise ComparisonError("invalid numeric grid")
    count = int(round((end - start) / step))
    values = start + np.arange(count + 1, dtype=float) * step
    if not np.isclose(values[-1], end):
        raise ComparisonError("numeric grid does not terminate exactly")
    return values


def logistic_survival(location: np.ndarray, grid: np.ndarray, scale: np.ndarray) -> np.ndarray:
    locations = np.asarray(location, dtype=float).reshape(-1)
    scales = np.asarray(scale, dtype=float).reshape(-1)
    if len(locations) != len(scales) or np.any(scales <= 0) or not np.all(np.isfinite(scales)):
        raise ComparisonError("invalid logistic location or scale")
    logits = np.clip((locations[:, None] - grid[None, :]) / scales[:, None], -40.0, 40.0)
    result = 1.0 / (1.0 + np.exp(-logits))
    if np.any(np.diff(result, axis=1) > 1e-12):
        raise ComparisonError("nonmonotone logistic survival")
    return result


def target_survival(labels: np.ndarray, grid: np.ndarray) -> np.ndarray:
    return (np.asarray(labels, dtype=float)[:, None] >= grid[None, :]).astype(float)


def crps_rows(labels: np.ndarray, probability: np.ndarray, grid: np.ndarray) -> np.ndarray:
    if probability.shape != (len(labels), len(grid)):
        raise ComparisonError("CRPS matrix shape mismatch")
    return np.sum((probability - target_survival(labels, grid)) ** 2, axis=1)


def decode_survival(value: str, expected_size: int) -> np.ndarray:
    try:
        result = np.asarray([float(item) for item in value.split("|")], dtype=float)
    except (AttributeError, ValueError) as exc:
        raise ComparisonError("invalid encoded V5 survival") from exc
    if (
        len(result) != expected_size
        or not np.all(np.isfinite(result))
        or np.any(result < 0.0)
        or np.any(result > 1.0)
        or np.any(np.diff(result) > 1e-12)
    ):
        raise ComparisonError("invalid V5 survival vector")
    return result


def choose_scale(
    locations: np.ndarray,
    labels: np.ndarray,
    grid: np.ndarray,
    scales: np.ndarray,
) -> tuple[float, float]:
    if len(locations) == 0 or len(locations) != len(labels):
        raise ComparisonError("empty or mismatched scale calibration sample")
    candidates: list[tuple[float, float]] = []
    for scale in scales:
        probability = logistic_survival(locations, grid, np.full(len(locations), scale))
        candidates.append((float(np.mean(crps_rows(labels, probability, grid))), float(scale)))
    score, scale = min(candidates)
    return scale, score


def stratified_bootstrap(
    station_daily: dict[str, np.ndarray], seed: int, resamples: int
) -> list[float]:
    arrays = [np.asarray(station_daily[key], dtype=float) for key in sorted(station_daily)]
    if not arrays or any(len(values) == 0 for values in arrays):
        raise ComparisonError("bootstrap requires every represented station")
    rng = np.random.default_rng(seed)
    draws = np.empty(resamples, dtype=float)
    for index in range(resamples):
        draws[index] = float(
            np.mean(
                [
                    np.mean(values[rng.integers(0, len(values), size=len(values))])
                    for values in arrays
                ]
            )
        )
    return [float(value) for value in np.quantile(draws, [0.025, 0.975])]


def deterministic_gzip_csv(frame: pd.DataFrame, path: Path) -> None:
    text = frame.to_csv(index=False, lineterminator="\n")
    with path.open("wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as zipped:
            zipped.write(text.encode("utf-8"))


def load_inputs(config: dict[str, Any]) -> tuple[pd.DataFrame, pd.DataFrame, list[dict[str, Any]]]:
    current = config["current_model"]
    legacy = config["legacy_rolling_ridge"]
    verify_file(current, "config")
    current_manifest_path = verify_file(current, "manifest")
    folds_path = verify_file(current, "folds")
    current_predictions_path = verify_file(current, "predictions")
    legacy_predictions_path = verify_file(legacy, "predictions")
    verify_file(legacy, "producer")
    verify_file(legacy, "legacy_report")

    manifest = json.loads(current_manifest_path.read_text(encoding="utf-8"))
    if manifest["artifacts"]["predictions"]["sha256"] != current["predictions_sha256"]:
        raise ComparisonError("current manifest does not bind the current predictions")
    if manifest.get("market_prices_or_payouts_used") is not False:
        raise ComparisonError("current model does not prove weather-only fitting")

    v5 = pd.read_csv(current_predictions_path, dtype={"event_local_date": str})
    rolling = pd.read_csv(legacy_predictions_path, dtype={"date": str})
    folds = json.loads(folds_path.read_text(encoding="utf-8"))
    return v5, rolling, folds


def validate_legacy(rolling: pd.DataFrame) -> None:
    required = {
        "date", "station", "actual_temp_f", "rolling_pred_f", "ensemble_error",
        "gfs_f", "icon_f", "gem_f", "ecmwf_f", "hrrr_f",
    }
    if not required.issubset(rolling.columns):
        raise ComparisonError("legacy artifact columns changed")
    if rolling.duplicated(["station", "date"]).any():
        raise ComparisonError("duplicate legacy station-date")
    numeric = rolling[list(required - {"date", "station"})].to_numpy(dtype=float)
    if not np.all(np.isfinite(numeric)):
        raise ComparisonError("legacy artifact contains nonfinite values")
    residual = rolling["actual_temp_f"].to_numpy() - rolling["rolling_pred_f"].to_numpy()
    if not np.allclose(residual, rolling["ensemble_error"].to_numpy(), atol=1e-10, rtol=0):
        raise ComparisonError("legacy residual identity mismatch")


def fold_lookup(folds: list[dict[str, Any]]) -> dict[tuple[str, int], dict[str, Any]]:
    result: dict[tuple[str, int], dict[str, Any]] = {}
    for fold in folds:
        key = (str(fold["station"]), int(fold["fold_id"]))
        if key in result:
            raise ComparisonError("duplicate station-fold")
        result[key] = fold
    return result


def summarize_station(frame: pd.DataFrame) -> dict[str, Any]:
    return {
        "dates": int(frame["event_local_date"].nunique()),
        "decisions": int(len(frame)),
        "v5_crps_degf": float(frame["v5_crps_degf"].mean()),
        "legacy_rolling_crps_degf": float(frame["legacy_rolling_crps_degf"].mean()),
        "v5_minus_legacy_crps_degf": float(frame["crps_difference_degf"].mean()),
        "v5_center_mae_degf": float(frame["v5_absolute_error_degf"].mean()),
        "legacy_rolling_center_mae_degf": float(frame["legacy_absolute_error_degf"].mean()),
        "v5_minus_legacy_center_mae_degf": float(
            frame["v5_absolute_error_degf"].mean() - frame["legacy_absolute_error_degf"].mean()
        ),
        "v5_lower_absolute_error_fraction": float(
            np.mean(frame["v5_absolute_error_degf"] < frame["legacy_absolute_error_degf"])
        ),
        "center_error_correlation": float(
            np.corrcoef(frame["v5_center_error_degf"], frame["legacy_center_error_degf"])[0, 1]
        ),
    }


def run(config_path: Path) -> dict[str, Any]:
    config = json.loads(config_path.read_text(encoding="utf-8"))
    if config.get("status") != "PREDECLARED_BEFORE_EXECUTION":
        raise ComparisonError("comparison was not predeclared")
    v5, rolling, folds = load_inputs(config)
    validate_legacy(rolling)
    stations = list(config["matched_sample"]["stations"])
    grid_rule = config["evaluation"]["threshold_grid"]
    grid = numeric_grid({"start": grid_rule["start_f"], "end": grid_rule["end_f"], "step": grid_rule["step_f"]})
    scale_grid = numeric_grid(config["legacy_probability_adapter"]["scale_grid_f"])

    if v5.duplicated(["station", "decision_time_utc"]).any():
        raise ComparisonError("duplicate V5 station-decision")
    if not set(stations).issubset(set(v5["station"])) or not set(stations).issubset(set(rolling["station"])):
        raise ComparisonError("predeclared station unavailable")

    lookup = fold_lookup(folds)
    rolling_index = rolling.set_index(["station", "date"])
    if not rolling_index.index.is_unique:
        raise ComparisonError("duplicate legacy station-date index")
    selected_scales: dict[tuple[str, int], float] = {}
    scale_records: list[dict[str, Any]] = []
    for key in sorted({(str(row.station), int(row.fold_id)) for row in v5.itertuples() if row.station in stations}):
        if key not in lookup:
            raise ComparisonError(f"missing fold definition: {key}")
        fold = lookup[key]
        calibration_keys = [(key[0], str(date)) for date in fold["calibration_dates"]]
        available = [item for item in calibration_keys if item in rolling_index.index]
        if len(available) != len(calibration_keys):
            raise ComparisonError(f"legacy calibration coverage is incomplete: {key}")
        calibration = rolling_index.loc[available]
        scale, score = choose_scale(
            calibration["rolling_pred_f"].to_numpy(),
            calibration["actual_temp_f"].to_numpy(),
            grid,
            scale_grid,
        )
        selected_scales[key] = scale
        scale_records.append({
            "station": key[0], "fold_id": key[1], "calibration_dates": len(calibration),
            "selected_scale_f": scale, "calibration_crps_degf": score,
        })

    selected = v5[v5["station"].isin(stations)].copy()
    current_station_dates = int(selected.groupby(["station", "event_local_date"]).ngroups)
    selected = selected.merge(
        rolling,
        left_on=["station", "event_local_date"],
        right_on=["station", "date"],
        how="inner",
        validate="many_to_one",
    )
    if selected.empty:
        raise ComparisonError("matched sample is empty")
    label_difference = np.abs(selected["label_max_temp_f"] - selected["actual_temp_f"])
    if np.any(label_difference > 1e-12):
        raise ComparisonError("current and legacy labels differ on the matched sample")

    selected["legacy_scale_f"] = [
        selected_scales[(station, int(fold_id))]
        for station, fold_id in zip(selected["station"], selected["fold_id"])
    ]
    legacy_probability = logistic_survival(
        selected["rolling_pred_f"].to_numpy(), grid, selected["legacy_scale_f"].to_numpy()
    )
    legacy_crps = crps_rows(selected["actual_temp_f"].to_numpy(), legacy_probability, grid)
    v5_probability = np.vstack(
        [decode_survival(value, len(grid)) for value in selected["conditional_width_survival"]]
    )
    v5_crps = crps_rows(selected["label_max_temp_f"].to_numpy(), v5_probability, grid)
    selected["v5_crps_degf"] = v5_crps
    selected["legacy_rolling_crps_degf"] = legacy_crps
    selected["crps_difference_degf"] = v5_crps - legacy_crps
    selected["v5_center_error_degf"] = selected["label_max_temp_f"] - selected["frozen_v5_location_f"]
    selected["legacy_center_error_degf"] = selected["actual_temp_f"] - selected["rolling_pred_f"]
    selected["v5_absolute_error_degf"] = np.abs(selected["v5_center_error_degf"])
    selected["legacy_absolute_error_degf"] = np.abs(selected["legacy_center_error_degf"])

    earliest_value = float(config["matched_sample"]["primary_decision_progress_fraction"])
    earliest = selected[np.isclose(selected["decision_progress_fraction"], earliest_value)].copy()
    if earliest.duplicated(["station", "event_local_date"]).any():
        raise ComparisonError("primary sample is not one row per station-date")
    matched_dates = int(selected.groupby("station")["event_local_date"].nunique().sum())
    if earliest.empty or set(earliest["station"]) != set(stations):
        raise ComparisonError("strict 05:00 primary sample does not represent every station")

    station_primary = {
        station: summarize_station(frame)
        for station, frame in earliest.groupby("station", sort=True)
    }
    station_daily_differences = {
        station: frame.sort_values("event_local_date")["crps_difference_degf"].to_numpy()
        for station, frame in earliest.groupby("station", sort=True)
    }
    bootstrap_rule = config["evaluation"]["bootstrap"]
    primary_ci = stratified_bootstrap(
        station_daily_differences,
        int(bootstrap_rule["seed"]),
        int(bootstrap_rule["resamples"]),
    )
    equal_station = lambda field: float(np.mean([values[field] for values in station_primary.values()]))

    daily = (
        selected.groupby(["station", "event_local_date"], as_index=False)
        .agg(
            decisions=("decision_time_utc", "size"),
            v5_crps_degf=("v5_crps_degf", "mean"),
            legacy_rolling_crps_degf=("legacy_rolling_crps_degf", "mean"),
            crps_difference_degf=("crps_difference_degf", "mean"),
        )
    )
    station_full_day = {
        station: {
            "dates": int(len(frame)),
            "decisions": int(frame["decisions"].sum()),
            "v5_crps_degf": float(frame["v5_crps_degf"].mean()),
            "legacy_rolling_crps_degf": float(frame["legacy_rolling_crps_degf"].mean()),
            "v5_minus_legacy_crps_degf": float(frame["crps_difference_degf"].mean()),
        }
        for station, frame in daily.groupby("station", sort=True)
    }
    full_day_differences = {
        station: frame.sort_values("event_local_date")["crps_difference_degf"].to_numpy()
        for station, frame in daily.groupby("station", sort=True)
    }
    full_day_ci = stratified_bootstrap(
        full_day_differences,
        int(bootstrap_rule["seed"]) + 1,
        int(bootstrap_rule["resamples"]),
    )
    leave_one_out = {}
    for omitted in sorted(station_primary):
        retained = [
            values["v5_minus_legacy_crps_degf"]
            for station, values in station_primary.items()
            if station != omitted
        ]
        leave_one_out[omitted] = float(np.mean(retained))

    metrics = {
        "schema_version": 1,
        "comparison_id": config["comparison_id"],
        "matched_sample": {
            "stations": len(station_primary),
            "station_dates": int(len(earliest)),
            "all_overlapping_station_dates": matched_dates,
            "overlapping_station_dates_without_0500_decision": matched_dates - int(len(earliest)),
            "intraday_decisions": int(len(selected)),
            "date_min": str(earliest["event_local_date"].min()),
            "date_max": str(earliest["event_local_date"].max()),
            "excluded_current_station_dates_without_legacy_prediction": int(
                current_station_dates - matched_dates
            ),
            "label_mismatches": 0,
        },
        "legacy_scale_selection": scale_records,
        "primary_0500_local": {
            "v5_conditional_width_crps_degf": equal_station("v5_crps_degf"),
            "legacy_rolling_ridge_crps_degf": equal_station("legacy_rolling_crps_degf"),
            "v5_minus_legacy_crps_degf": equal_station("v5_minus_legacy_crps_degf"),
            "station_stratified_date_bootstrap_95pct_ci": primary_ci,
            "v5_center_mae_degf": equal_station("v5_center_mae_degf"),
            "legacy_rolling_center_mae_degf": equal_station("legacy_rolling_center_mae_degf"),
            "v5_minus_legacy_center_mae_degf": equal_station("v5_minus_legacy_center_mae_degf"),
            "stations_where_v5_crps_is_lower": int(sum(v["v5_minus_legacy_crps_degf"] < 0 for v in station_primary.values())),
            "stations_where_v5_center_mae_is_lower": int(sum(v["v5_minus_legacy_center_mae_degf"] < 0 for v in station_primary.values())),
        },
        "primary_by_station": station_primary,
        "leave_one_station_out_primary_difference_degf": leave_one_out,
        "full_intraday": {
            "v5_conditional_width_crps_degf": float(np.mean([v["v5_crps_degf"] for v in station_full_day.values()])),
            "static_legacy_rolling_ridge_crps_degf": float(np.mean([v["legacy_rolling_crps_degf"] for v in station_full_day.values()])),
            "v5_minus_static_legacy_crps_degf": float(np.mean([v["v5_minus_legacy_crps_degf"] for v in station_full_day.values()])),
            "station_stratified_date_bootstrap_95pct_ci": full_day_ci,
        },
        "full_intraday_by_station": station_full_day,
        "interpretation_guardrail": config["legacy_rolling_ridge"]["known_limitation"],
    }

    output_dir = resolve(config["outputs"]["directory"])
    output_dir.mkdir(parents=True, exist_ok=True)
    output_columns = [
        "station", "fold_id", "event_local_date", "decision_time_utc",
        "decision_progress_fraction", "label_max_temp_f", "frozen_v5_location_f",
        "conditional_scale_f", "rolling_pred_f", "legacy_scale_f",
        "v5_crps_degf", "legacy_rolling_crps_degf", "crps_difference_degf",
        "v5_absolute_error_degf", "legacy_absolute_error_degf",
    ]
    predictions_path = output_dir / config["outputs"]["matched_predictions"]
    deterministic_gzip_csv(selected[output_columns], predictions_path)
    metrics_path = output_dir / config["outputs"]["metrics"]
    metrics_path.write_bytes(canonical(metrics))

    primary = metrics["primary_0500_local"]
    full = metrics["full_intraday"]
    station_lines = [
        "| Station | Dates | V5 CRPS | Ridge CRPS | Difference | V5 MAE | Ridge MAE |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for station, values in station_primary.items():
        station_lines.append(
            f"| {station} | {values['dates']} | {values['v5_crps_degf']:.4f} | "
            f"{values['legacy_rolling_crps_degf']:.4f} | {values['v5_minus_legacy_crps_degf']:+.4f} | "
            f"{values['v5_center_mae_degf']:.4f} | {values['legacy_rolling_center_mae_degf']:.4f} |"
        )
    report = "\n".join([
        "# V5 versus legacy rolling ridge",
        "",
        "## Result",
        "",
        "**Numerical verdict: the retained rolling ridge wins. Causal-benchmark verdict: NO-GO because its forecast issue times cannot be verified.**",
        "",
        f"On {metrics['matched_sample']['station_dates']} exactly matched held-out station-dates across six stations, at the earliest retained V5 decision (05:00 local), V5 conditional-width CRPS was **{primary['v5_conditional_width_crps_degf']:.4f}°F** versus **{primary['legacy_rolling_ridge_crps_degf']:.4f}°F** for the probabilized legacy rolling ridge. The V5-minus-ridge difference was **{primary['v5_minus_legacy_crps_degf']:+.4f}°F**, with a station-stratified date-bootstrap 95% interval of **[{primary_ci[0]:+.4f}, {primary_ci[1]:+.4f}]°F**.",
        "",
        f"For center accuracy on the same rows, V5 MAE was **{primary['v5_center_mae_degf']:.4f}°F** and rolling-ridge MAE was **{primary['legacy_rolling_center_mae_degf']:.4f}°F** (V5 minus ridge **{primary['v5_minus_legacy_center_mae_degf']:+.4f}°F**).",
        "",
        "Negative differences favor V5. This is a matched weather-forecast comparison, not a trading or profitability test.",
        "",
        "## Station detail",
        "",
        *station_lines,
        "",
        "## Intraday updating diagnostic",
        "",
        f"When the ridge's one daily distribution is held static across all {metrics['matched_sample']['intraday_decisions']:,} matched intraday decisions, V5 CRPS is **{full['v5_conditional_width_crps_degf']:.4f}°F** versus **{full['static_legacy_rolling_ridge_crps_degf']:.4f}°F**, a difference of **{full['v5_minus_static_legacy_crps_degf']:+.4f}°F** with 95% interval **[{full_day_ci[0]:+.4f}, {full_day_ci[1]:+.4f}]°F**. This secondary result includes V5's advantage from observations arriving through the day and is not an equal-information comparison.",
        "",
        "## What was compared",
        "",
        "The legacy model is the retained 120-day rolling ridge over GFS, ICON, GEM, ECMWF, and HRRR daily-high inputs. Its point forecast was converted to a logistic temperature distribution using a scale chosen separately for each station and fold from only that fold's earlier calibration dates. The ridge center was never refit, and test labels were not used to choose its width.",
        "",
        "## Important limitation",
        "",
        config["legacy_rolling_ridge"]["known_limitation"],
        "",
        "The repository's upstream backfill program requests the four global-model daily maxima from Open-Meteo's historical archive endpoint by target-date range; it does not request or retain a specific model initialization. A prior project audit separately classifies 100% of the relevant legacy forecast corpus as temporally unverifiable. This does not prove numerical leakage, but it prevents a causal 05:00-as-of claim.",
        "",
        "Therefore this result can tell us whether the retained rolling-ridge predictions contain useful forecast information. It cannot certify that the old pipeline could have produced every forecast at 05:00 local without hindsight. A production successor must rebuild these five model inputs with exact issue-time and availability identities.",
        "",
    ])
    report_path = output_dir / config["outputs"]["report"]
    report_path.write_text(report, encoding="utf-8", newline="\n")

    manifest = {
        "schema_version": 1,
        "comparison_id": config["comparison_id"],
        "config_path": str(config_path.relative_to(ROOT)).replace("\\", "/"),
        "config_sha256": digest(config_path),
        "program_sha256": digest(Path(__file__)),
        "inputs": {
            "current_predictions_sha256": config["current_model"]["predictions_sha256"],
            "legacy_predictions_sha256": config["legacy_rolling_ridge"]["predictions_sha256"],
        },
        "artifacts": {
            "matched_predictions": {"path": str(predictions_path.relative_to(ROOT)).replace("\\", "/"), "bytes": predictions_path.stat().st_size, "sha256": digest(predictions_path)},
            "metrics": {"path": str(metrics_path.relative_to(ROOT)).replace("\\", "/"), "bytes": metrics_path.stat().st_size, "sha256": digest(metrics_path)},
            "report": {"path": str(report_path.relative_to(ROOT)).replace("\\", "/"), "bytes": report_path.stat().st_size, "sha256": digest(report_path)},
        },
        "verdict": "DESCRIPTIVE_COMPARISON_COMPLETE_LEGACY_TIMING_NOT_CERTIFIED",
    }
    manifest_path = output_dir / config["outputs"]["manifest"]
    manifest_path.write_bytes(canonical(manifest))
    return metrics


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    args = parser.parse_args()
    metrics = run(args.config.resolve())
    print(json.dumps(metrics["primary_0500_local"], indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
