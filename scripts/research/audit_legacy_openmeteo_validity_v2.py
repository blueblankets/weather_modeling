"""Decide whether the legacy Open-Meteo rolling-ridge inputs were causal.

This audit does three things on the exact 647-row V5/legacy comparison set:

1. Replays the original Open-Meteo API requests and checks the retained model
   values against the current archived responses.
2. Locates the valid hour that supplied each stitched daily maximum and tests
   whether that hour is after the 05:00 local decision.
3. Rebuilds the same rolling Ridge using Open-Meteo ``previous_day1`` inputs,
   whose values were predicted 24 hours before each valid hour, to measure how
   much of the legacy score survives after the same-day look-ahead is removed.

The program deliberately preserves the original collectors' day definitions:
GMT for GFS/ICON/GEM/ECMWF and America/New_York for HRRR at every station.
That makes the fixed-lead replay a lead-time substitution, not an otherwise
redesigned forecast pipeline.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests
from sklearn.linear_model import Ridge


ROOT = Path(__file__).resolve().parent.parent.parent
MATCHED_PATH = ROOT / "reports/research/requested_weather_diagnostics_v1/v5_legacy_647_matched_0500.csv"
ROLLING_PATH = ROOT / "reports/research/ensemble_to_market_error_transfer/rolling_ridge_predictions.csv"
DEFAULT_OUTPUT = ROOT / "reports/research/legacy_openmeteo_validity_v2"

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
HISTORICAL_URL = "https://historical-forecast-api.open-meteo.com/v1/forecast"
PREVIOUS_URL = "https://previous-runs-api.open-meteo.com/v1/forecast"

GLOBAL_MODELS = ["gfs_seamless", "icon_global", "gem_global", "ecmwf_ifs04", "ecmwf_ifs025"]
STATION_COORDS = {
    "KATL": (33.64, -84.43),
    "KBOS": (42.36, -71.01),
    "KDEN": (39.86, -104.67),
    "KLAX": (33.94, -118.41),
    "KPHX": (33.43, -112.02),
    "KSEA": (47.45, -122.31),
}
LEGACY_COLUMNS = {
    "gfs": "legacy_gfs_f",
    "icon": "legacy_icon_f",
    "gem": "legacy_gem_f",
    "ecmwf": "legacy_ecmwf_f",
    "hrrr": "legacy_hrrr_f",
}
FEATURE_COLUMNS = ["gfs_f", "icon_f", "gem_f", "ecmwf_f", "hrrr_f"]
ALPHAS = [0.1, 0.5, 1.0, 5.0, 10.0, 50.0, 100.0]


def canonical_payload_sha256(payload: dict[str, Any]) -> str:
    stable = {key: value for key, value in payload.items() if key != "generationtime_ms"}
    raw = json.dumps(stable, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def fetch_json(session: requests.Session, url: str, params: dict[str, str]) -> tuple[dict[str, Any], str]:
    last_error: Exception | None = None
    for attempt in range(4):
        try:
            response = session.get(url, params=params, timeout=180)
            response.raise_for_status()
            return response.json(), response.url
        except Exception as exc:  # pragma: no cover - live-network retry
            last_error = exc
            time.sleep(2**attempt)
    assert last_error is not None
    raise last_error


def global_key(variable: str, model: str) -> str:
    return f"{variable}_{model}"


def daily_global_frame(payload: dict[str, Any]) -> pd.DataFrame:
    daily = payload["daily"]
    frame = pd.DataFrame({"date": daily["time"]})
    for model in GLOBAL_MODELS:
        values = daily.get(global_key("temperature_2m_max", model), [None] * len(frame))
        frame[model] = pd.to_numeric(values, errors="coerce") * 9.0 / 5.0 + 32.0
    frame["ecmwf"] = frame["ecmwf_ifs04"].fillna(frame["ecmwf_ifs025"])
    return frame


def daily_hrrr_frame(payload: dict[str, Any]) -> pd.DataFrame:
    daily = payload["daily"]
    return pd.DataFrame(
        {"date": daily["time"], "hrrr": pd.to_numeric(daily["temperature_2m_max"], errors="coerce")}
    )


def hourly_daily_max(payload: dict[str, Any], value_key: str, celsius: bool) -> pd.DataFrame:
    hourly = payload["hourly"]
    values = pd.to_numeric(hourly.get(value_key, []), errors="coerce")
    if celsius:
        values = values * 9.0 / 5.0 + 32.0
    frame = pd.DataFrame({"timestamp": hourly["time"], "value": values})
    frame["date"] = frame["timestamp"].str.slice(0, 10)
    return frame.groupby("date", as_index=False)["value"].max()


def utc_timestamp(local_timestamp: str, timezone_name: str) -> pd.Timestamp:
    parsed = datetime.fromisoformat(local_timestamp)
    tz = timezone.utc if timezone_name == "GMT" else ZoneInfo(timezone_name)
    return pd.Timestamp(parsed.replace(tzinfo=tz).astimezone(timezone.utc))


def peak_timing_rows(
    payload: dict[str, Any],
    value_key: str,
    celsius: bool,
    timezone_name: str,
    station_rows: pd.DataFrame,
    component: str,
) -> list[dict[str, Any]]:
    hourly = payload["hourly"]
    values = pd.to_numeric(hourly.get(value_key, []), errors="coerce")
    if celsius:
        values = values * 9.0 / 5.0 + 32.0
    frame = pd.DataFrame({"timestamp": hourly["time"], "value": values})
    frame["date"] = frame["timestamp"].str.slice(0, 10)
    decisions = station_rows.set_index("event_local_date")["decision_time_utc"].to_dict()
    output: list[dict[str, Any]] = []
    for date_value, group in frame.groupby("date"):
        if date_value not in decisions or group["value"].notna().sum() == 0:
            continue
        maximum = float(group["value"].max())
        peaks = group[np.isclose(group["value"], maximum, atol=0.051)]
        peak_times = [utc_timestamp(value, timezone_name) for value in peaks["timestamp"]]
        decision = pd.Timestamp(decisions[date_value])
        if decision.tzinfo is None:
            decision = decision.tz_localize("UTC")
        output.append(
            {
                "station": station_rows["station"].iloc[0],
                "date": date_value,
                "component": component,
                "decision_time_utc": decision.isoformat(),
                "daily_max_f": maximum,
                "first_peak_time_utc": min(peak_times).isoformat(),
                "last_peak_time_utc": max(peak_times).isoformat(),
                "first_peak_hours_after_decision": (min(peak_times) - decision).total_seconds() / 3600.0,
                "last_peak_hours_after_decision": (max(peak_times) - decision).total_seconds() / 3600.0,
            }
        )
    return output


def rolling_predictions(frame: pd.DataFrame) -> pd.DataFrame:
    output: list[dict[str, Any]] = []
    for station, station_frame in frame.groupby("station"):
        station_frame = station_frame.sort_values("date").reset_index(drop=True)
        for _, target in station_frame.iterrows():
            start = target["date"] - timedelta(days=120)
            train = station_frame[(station_frame["date"] >= start) & (station_frame["date"] < target["date"])]
            train = train.dropna(subset=FEATURE_COLUMNS + ["actual_temp_f"])
            if len(train) < 20 or target[FEATURE_COLUMNS].isna().any():
                prediction = np.nan
                alpha = np.nan
            else:
                x_train = train[FEATURE_COLUMNS].to_numpy(float)
                y_train = train["actual_temp_f"].to_numpy(float)
                mean = x_train.mean(axis=0)
                std = x_train.std(axis=0)
                std[std == 0] = 1.0
                x_scaled = (x_train - mean) / std
                split = int(len(x_scaled) * 0.8)
                best_alpha = 1.0
                best_score = -np.inf
                for candidate in ALPHAS:
                    model = Ridge(alpha=candidate).fit(x_scaled[:split], y_train[:split])
                    score = model.score(x_scaled[split:], y_train[split:])
                    if score > best_score:
                        best_score = score
                        best_alpha = candidate
                model = Ridge(alpha=best_alpha).fit(x_scaled, y_train)
                x_target = target[FEATURE_COLUMNS].to_numpy(float).reshape(1, -1)
                prediction = float(model.predict((x_target - mean) / std)[0])
                alpha = best_alpha
            output.append(
                {
                    "station": station,
                    "event_local_date": target["date"].date().isoformat(),
                    "fixed_day1_ridge_center_f": prediction,
                    "fixed_day1_alpha": alpha,
                    "fixed_day1_training_rows": len(train),
                }
            )
    return pd.DataFrame(output)


def error_summary(frame: pd.DataFrame, prediction_columns: list[str]) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for column in prediction_columns:
        valid = frame.dropna(subset=[column, "final_acis_label_f"])
        error = valid[column] - valid["final_acis_label_f"]
        results.append(
            {
                "prediction": column,
                "n": int(len(valid)),
                "mae_f": float(error.abs().mean()),
                "bias_f": float(error.mean()),
                "rmse_f": float(np.sqrt(np.mean(np.square(error)))),
            }
        )
    return results


def paired_station_bootstrap(frame: pd.DataFrame, draws: int = 10_000) -> dict[str, dict[str, Any]]:
    """Bootstrap paired absolute-error differences, weighting stations equally."""
    rng = np.random.default_rng(20260906)
    names = ["fixed_day1_minus_v5", "legacy_minus_v5", "fixed_day1_minus_legacy"]
    station_draws: list[np.ndarray] = []
    station_points: list[np.ndarray] = []
    for _, group in frame.groupby("station"):
        label = group["final_acis_label_f"].to_numpy(float)
        v5 = np.abs(group["v5_corrected_center_f"].to_numpy(float) - label)
        legacy = np.abs(group["legacy_ridge_center_f"].to_numpy(float) - label)
        fixed = np.abs(group["fixed_day1_ridge_center_f"].to_numpy(float) - label)
        differences = np.column_stack([fixed - v5, legacy - v5, fixed - legacy])
        sampled = rng.integers(0, len(group), size=(draws, len(group)))
        station_draws.append(differences[sampled].mean(axis=1))
        station_points.append(differences.mean(axis=0))
    combined = np.mean(station_draws, axis=0)
    points = np.mean(station_points, axis=0)
    return {
        name: {
            "equal_station_mean_difference_f": float(points[index]),
            "bootstrap_95pct_ci_f": [
                float(np.quantile(combined[:, index], 0.025)),
                float(np.quantile(combined[:, index], 0.975)),
            ],
        }
        for index, name in enumerate(names)
    }


def json_safe(value: Any) -> Any:
    """Replace non-finite floats so the output is strict JSON."""
    if isinstance(value, dict):
        return {key: json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [json_safe(item) for item in value]
    if isinstance(value, float) and not np.isfinite(value):
        return None
    return value


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    matched = pd.read_csv(MATCHED_PATH, dtype={"event_local_date": str})
    matched["decision_time_utc"] = pd.to_datetime(matched["decision_time_utc"], utc=True)
    rolling = pd.read_csv(ROLLING_PATH, parse_dates=["date"])
    rolling = rolling[rolling["station"].isin(STATION_COORDS)].copy()

    session = requests.Session()
    request_manifest: list[dict[str, Any]] = []
    reproduction_rows: list[dict[str, Any]] = []
    timing_rows: list[dict[str, Any]] = []
    fixed_frames: list[pd.DataFrame] = []

    for station, station_rows in matched.groupby("station"):
        latitude, longitude = STATION_COORDS[station]
        start = station_rows["event_local_date"].min()
        end = station_rows["event_local_date"].max()
        training_start = (pd.Timestamp(start) - timedelta(days=125)).date().isoformat()

        global_params = {
            "latitude": str(latitude),
            "longitude": str(longitude),
            "start_date": start,
            "end_date": end,
            "daily": "temperature_2m_max",
            "hourly": "temperature_2m",
            "models": ",".join(GLOBAL_MODELS),
            "timezone": "GMT",
        }
        archive_global, archive_url = fetch_json(session, ARCHIVE_URL, global_params)
        historical_global, historical_url = fetch_json(session, HISTORICAL_URL, global_params)

        hrrr_params = {
            "latitude": str(latitude),
            "longitude": str(longitude),
            "start_date": start,
            "end_date": end,
            "daily": "temperature_2m_max",
            "hourly": "temperature_2m",
            "models": "ncep_hrrr_conus",
            "temperature_unit": "fahrenheit",
            "timezone": "America/New_York",
        }
        hrrr_payload, hrrr_url = fetch_json(session, HISTORICAL_URL, hrrr_params)

        previous_global_params = {
            "latitude": str(latitude),
            "longitude": str(longitude),
            "start_date": training_start,
            "end_date": end,
            "hourly": "temperature_2m_previous_day1",
            "models": ",".join(GLOBAL_MODELS),
            "timezone": "GMT",
        }
        previous_global, previous_global_url = fetch_json(session, PREVIOUS_URL, previous_global_params)
        previous_hrrr_params = {
            "latitude": str(latitude),
            "longitude": str(longitude),
            "start_date": training_start,
            "end_date": end,
            "hourly": "temperature_2m_previous_day1",
            "models": "ncep_hrrr_conus",
            "temperature_unit": "fahrenheit",
            "timezone": "America/New_York",
        }
        previous_hrrr, previous_hrrr_url = fetch_json(session, PREVIOUS_URL, previous_hrrr_params)

        for kind, url, payload in [
            ("archive_global_original", archive_url, archive_global),
            ("historical_global_comparator", historical_url, historical_global),
            ("historical_hrrr_original", hrrr_url, hrrr_payload),
            ("previous_day1_global", previous_global_url, previous_global),
            ("previous_day1_hrrr", previous_hrrr_url, previous_hrrr),
        ]:
            request_manifest.append(
                {"station": station, "kind": kind, "url": url, "payload_sha256": canonical_payload_sha256(payload)}
            )

        archive_daily = daily_global_frame(archive_global).set_index("date")
        historical_daily = daily_global_frame(historical_global).set_index("date")
        hrrr_daily = daily_hrrr_frame(hrrr_payload).set_index("date")
        for _, row in station_rows.iterrows():
            date_value = row["event_local_date"]
            api_values = {
                "gfs": archive_daily.at[date_value, "gfs_seamless"],
                "icon": archive_daily.at[date_value, "icon_global"],
                "gem": archive_daily.at[date_value, "gem_global"],
                "ecmwf": archive_daily.at[date_value, "ecmwf"],
                "hrrr": hrrr_daily.at[date_value, "hrrr"],
            }
            historical_values = {
                "gfs": historical_daily.at[date_value, "gfs_seamless"],
                "icon": historical_daily.at[date_value, "icon_global"],
                "gem": historical_daily.at[date_value, "gem_global"],
                "ecmwf": historical_daily.at[date_value, "ecmwf"],
            }
            for component, api_value in api_values.items():
                stored = float(row[LEGACY_COLUMNS[component]])
                reproduction_rows.append(
                    {
                        "station": station,
                        "date": date_value,
                        "component": component,
                        "stored_legacy_f": stored,
                        "replayed_api_f": api_value,
                        "absolute_difference_f": abs(stored - api_value),
                        "archive_minus_historical_f": (
                            api_value - historical_values[component] if component in historical_values else np.nan
                        ),
                    }
                )

        for model, component in [
            ("gfs_seamless", "gfs"),
            ("icon_global", "icon"),
            ("gem_global", "gem"),
            ("ecmwf_ifs04", "ecmwf_ifs04"),
            ("ecmwf_ifs025", "ecmwf_ifs025"),
        ]:
            timing_rows.extend(
                peak_timing_rows(
                    archive_global,
                    global_key("temperature_2m", model),
                    True,
                    "GMT",
                    station_rows,
                    component,
                )
            )
        timing_rows.extend(
            peak_timing_rows(
                hrrr_payload,
                "temperature_2m",
                False,
                "America/New_York",
                station_rows,
                "hrrr",
            )
        )

        previous_parts: list[pd.DataFrame] = []
        for model, column in [
            ("gfs_seamless", "gfs_f"),
            ("icon_global", "icon_f"),
            ("gem_global", "gem_f"),
            ("ecmwf_ifs04", "ecmwf_ifs04_f"),
            ("ecmwf_ifs025", "ecmwf_ifs025_f"),
        ]:
            key = global_key("temperature_2m_previous_day1", model)
            part = hourly_daily_max(previous_global, key, True).rename(columns={"value": column})
            previous_parts.append(part)
        previous_frame = previous_parts[0]
        for part in previous_parts[1:]:
            previous_frame = previous_frame.merge(part, on="date", how="outer")
        previous_frame["ecmwf_f"] = previous_frame["ecmwf_ifs04_f"].fillna(previous_frame["ecmwf_ifs025_f"])
        previous_hrrr_frame = hourly_daily_max(
            previous_hrrr, "temperature_2m_previous_day1", False
        ).rename(columns={"value": "hrrr_f"})
        previous_frame = previous_frame.merge(previous_hrrr_frame, on="date", how="outer")
        previous_frame["station"] = station
        previous_frame["date"] = pd.to_datetime(previous_frame["date"])
        fixed_frames.append(previous_frame[["station", "date"] + FEATURE_COLUMNS])
        time.sleep(0.2)

    reproduction = pd.DataFrame(reproduction_rows)
    timing = pd.DataFrame(timing_rows)
    fixed = pd.concat(fixed_frames, ignore_index=True)
    fixed = fixed.merge(rolling[["station", "date", "actual_temp_f"]], on=["station", "date"], how="left")
    replay_predictions = rolling_predictions(fixed)

    comparison = matched.merge(replay_predictions, on=["station", "event_local_date"], how="left")
    comparison["fixed_day1_abs_error_f"] = (
        comparison["fixed_day1_ridge_center_f"] - comparison["final_acis_label_f"]
    ).abs()
    comparison["legacy_minus_fixed_day1_abs_error_f"] = (
        comparison["legacy_abs_error_f"] - comparison["fixed_day1_abs_error_f"]
    )

    reproduction_summary = (
        reproduction.groupby("component")
        .agg(
            n=("absolute_difference_f", "size"),
            exact_to_0_011f=("absolute_difference_f", lambda value: int((value <= 0.011).sum())),
            exact_to_0_101f=("absolute_difference_f", lambda value: int((value <= 0.101).sum())),
            mean_absolute_difference_f=("absolute_difference_f", "mean"),
            max_absolute_difference_f=("absolute_difference_f", "max"),
            max_archive_minus_historical_f=("archive_minus_historical_f", lambda value: value.abs().max()),
        )
        .reset_index()
    )
    timing_summary = (
        timing.groupby("component")
        .agg(
            n=("date", "size"),
            first_peak_after_decision=("first_peak_hours_after_decision", lambda value: int((value > 0).sum())),
            last_peak_after_decision=("last_peak_hours_after_decision", lambda value: int((value > 0).sum())),
            median_first_peak_hours_after_decision=("first_peak_hours_after_decision", "median"),
        )
        .reset_index()
    )
    timing_summary["first_peak_after_decision_pct"] = (
        timing_summary["first_peak_after_decision"] / timing_summary["n"] * 100.0
    )
    score_summary = error_summary(
        comparison,
        ["v5_corrected_center_f", "legacy_ridge_center_f", "fixed_day1_ridge_center_f"],
    )
    common = comparison.dropna(subset=["fixed_day1_ridge_center_f"]).copy()
    common_score_summary = error_summary(
        common,
        ["v5_corrected_center_f", "legacy_ridge_center_f", "fixed_day1_ridge_center_f"],
    )
    per_station = []
    for station, group in comparison.groupby("station"):
        for result in error_summary(
            group,
            ["v5_corrected_center_f", "legacy_ridge_center_f", "fixed_day1_ridge_center_f"],
        ):
            result["station"] = station
            per_station.append(result)

    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "classification": "HARD_DROP",
        "reason": (
            "The retained legacy values reproduce from Open-Meteo's stitched first-hours series. "
            "They are full-day maxima assembled using valid hours after the 05:00 decision, not forecasts frozen at 05:00."
        ),
        "matched_rows": int(len(matched)),
        "reproduction": reproduction_summary.to_dict(orient="records"),
        "peak_timing": timing_summary.to_dict(orient="records"),
        "scores": score_summary,
        "common_620_row_scores": common_score_summary,
        "paired_station_balanced_differences": paired_station_bootstrap(common),
        "per_station_scores": per_station,
        "fixed_day1_complete_predictions": int(comparison["fixed_day1_ridge_center_f"].notna().sum()),
        "request_manifest": request_manifest,
    }

    reproduction.to_csv(output_dir / "api_reproduction_rows.csv", index=False, lineterminator="\n")
    timing.to_csv(output_dir / "daily_max_peak_timing.csv", index=False, lineterminator="\n")
    comparison.to_csv(output_dir / "fixed_day1_replay_predictions.csv", index=False, lineterminator="\n")
    summary = json_safe(summary)
    (output_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8", newline="\n"
    )
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
