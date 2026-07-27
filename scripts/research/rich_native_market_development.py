"""Explore richer NOAA-native weather states on development data only.

This script never reads the sealed July holdout. It derives trajectory and
revision features from timestamp-certified HRRR/GFS forecast-hour records,
generates monthly prequential weather predictions, and evaluates market-prior
corrections on April-June 2026 development quotes.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import ExtraTreesRegressor, GradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from market_prior_weather_correction import (  # noqa: E402
    ModelSpec,
    build_feature_rows,
    candidate_summary,
    load_valid_candles,
    moving_block_p,
    predict_model,
    sign_flip_p,
    trades_for,
)


PANEL_PATH = (
    ROOT
    / "reports/research/locked_t24_native_policy"
    / "cloud_run_weather_training_20260725/corrected_evaluator"
    / "causal_event_panel.csv"
)
NATIVE_DIRS = [
    ROOT / "data/intraday_weather_model_backfill/noaa_native_core_t24",
    ROOT
    / "reports/research/locked_t24_native_policy"
    / "cloud_run_weather_training_20260725/results/data"
    / "intraday_weather_model_backfill/locked_t24_native",
]
QUOTE_PATH = (
    ROOT
    / "reports/research/market_prior_correction/frozen_inputs"
    / "t24_one_minute_executable_dev.csv"
)
KALSHI_LABEL_PATH = (
    ROOT
    / "reports/research/locked_t24_native_policy"
    / "cloud_run_weather_training_20260725/results/data"
    / "market_candles/locked_t24_native/kalshi_exact_t24_candles.csv"
)
OUTPUT_DIR = ROOT / "reports/research/rich_native_market_development"
MODELS = ["hrrr_conus", "gfs_025"]
TIMEZONES = {
    "KATL": "America/New_York",
    "KBOS": "America/New_York",
    "KDCA": "America/New_York",
    "KDEN": "America/Denver",
    "KHOU": "America/Chicago",
    "KLAX": "America/Los_Angeles",
    "KMIA": "America/New_York",
    "KNYC": "America/New_York",
    "KPHL": "America/New_York",
    "KPHX": "America/Phoenix",
    "KSEA": "America/Los_Angeles",
    "KSFO": "America/Los_Angeles",
}
RAW_COLUMNS = [
    "station",
    "model_key",
    "run_time_utc",
    "forecast_valid_time_utc",
    "forecast_horizon_hour",
    "temperature_2m_f",
    "daily_target_date_local",
    "daily_max_temp_f_for_target_date",
    "daily_min_temp_f_for_target_date",
    "daily_extrema_availability_time_utc",
    "noaa_object_last_modified_utc",
    "raw_response_sha256",
    "status",
]
TRAJECTORY_HOURS = [0, 3, 6, 9, 12, 15, 18, 21]


def read_station_native(station: str, needed_dates: set[str]) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for directory in NATIVE_DIRS:
        path = directory / f"snapshots_{station.lower()}.csv"
        if not path.exists():
            continue
        frame = pd.read_csv(path, usecols=RAW_COLUMNS, low_memory=False)
        frame["daily_target_date_local"] = frame[
            "daily_target_date_local"
        ].astype(str)
        frame = frame[
            frame["model_key"].isin(MODELS)
            & frame["daily_target_date_local"].isin(needed_dates)
            & frame["daily_max_temp_f_for_target_date"].notna()
            & frame["status"].eq("ok")
        ]
        frames.append(frame)
    if not frames:
        return pd.DataFrame(columns=RAW_COLUMNS)
    rows = pd.concat(frames, ignore_index=True)
    datetime_columns = [
        "run_time_utc",
        "forecast_valid_time_utc",
        "daily_extrema_availability_time_utc",
        "noaa_object_last_modified_utc",
    ]
    for column in datetime_columns:
        rows[column] = pd.to_datetime(rows[column], utc=True, errors="coerce")
    rows["temperature_2m_f"] = pd.to_numeric(
        rows["temperature_2m_f"], errors="coerce"
    )
    rows = rows.dropna(
        subset=[
            "run_time_utc",
            "forecast_valid_time_utc",
            "daily_extrema_availability_time_utc",
            "temperature_2m_f",
        ]
    )
    key = [
        "station",
        "model_key",
        "run_time_utc",
        "forecast_valid_time_utc",
    ]
    conflict = (
        rows.groupby(key, dropna=False)[
            [
                "temperature_2m_f",
                "daily_max_temp_f_for_target_date",
                "daily_min_temp_f_for_target_date",
                "daily_extrema_availability_time_utc",
                "raw_response_sha256",
            ]
        ]
        .nunique(dropna=False)
        .gt(1)
        .any(axis=1)
    )
    if conflict.any():
        bad = conflict[conflict].rename("conflict").reset_index()
        rows = rows.merge(bad, on=key, how="left")
        rows = rows[rows["conflict"].isna()].drop(columns="conflict")
    return rows.sort_values("noaa_object_last_modified_utc").drop_duplicates(
        key, keep="last"
    )


def market_labeled_panel() -> pd.DataFrame:
    panel = pd.read_csv(PANEL_PATH, low_memory=False)
    panel["event_date"] = panel["event_date"].astype(str)
    labels = pd.read_csv(KALSHI_LABEL_PATH, low_memory=False)
    labels["event_date"] = labels["event_date"].astype(str)
    labels["actual_temp"] = pd.to_numeric(
        labels["actual_temp"], errors="coerce"
    )
    labels = labels[
        labels["status"].eq("ok")
        & labels["strike_type"].eq("between")
        & labels["result"].astype(str).str.lower().isin(["yes", "no"])
        & labels["actual_temp"].notna()
    ].copy()
    grouped = labels.groupby(["station", "event_date"])["actual_temp"].agg(
        ["min", "max"]
    )
    grouped = grouped[np.isclose(grouped["min"], grouped["max"])][
        "min"
    ].rename("kalshi_actual_temp")
    panel = panel.merge(
        grouped.reset_index(),
        on=["station", "event_date"],
        how="inner",
        validate="one_to_one",
    )
    panel["actual_temp"] = panel["kalshi_actual_temp"]
    panel["decision_time"] = pd.to_datetime(panel["decision_time"], utc=True)
    # A label from month M is eligible no earlier than the first day of M+2.
    # Prospective operation additionally requires an observed Kalshi settlement
    # receipt, but the full-month lag removes historical receipt-time ambiguity.
    panel["outcome_available_time"] = (
        pd.to_datetime(panel["event_date"])
        .dt.to_period("M")
        .add(2)
        .dt.start_time
        .dt.tz_localize("UTC")
    )
    return panel.drop(columns=["kalshi_actual_temp"])


def acis_labeled_panel() -> pd.DataFrame:
    panel = pd.read_csv(PANEL_PATH, low_memory=False)
    panel["event_date"] = panel["event_date"].astype(str)
    panel["decision_time"] = pd.to_datetime(panel["decision_time"], utc=True)
    panel["outcome_available_time"] = pd.to_datetime(
        panel["outcome_available_time"], utc=True
    )
    return panel


def aggregate_runs(rows: pd.DataFrame, station: str) -> pd.DataFrame:
    if rows.empty:
        return pd.DataFrame()
    local = rows["forecast_valid_time_utc"].dt.tz_convert(
        ZoneInfo(TIMEZONES[station])
    )
    rows = rows.copy()
    rows["local_hour"] = local.dt.hour
    records: list[dict] = []
    key = [
        "station",
        "model_key",
        "run_time_utc",
        "daily_target_date_local",
    ]
    for values, group in rows.groupby(key, sort=False):
        group = group.sort_values("forecast_valid_time_utc")
        if group["forecast_valid_time_utc"].nunique() != 24:
            continue
        temperatures = group["temperature_2m_f"].to_numpy(dtype=float)
        record = dict(zip(key, values, strict=True))
        record.update(
            {
                "availability_time": group[
                    "daily_extrema_availability_time_utc"
                ].max(),
                "traj_max": float(np.max(temperatures)),
                "traj_min": float(np.min(temperatures)),
                "traj_mean": float(np.mean(temperatures)),
                "traj_std": float(np.std(temperatures, ddof=1)),
                "traj_range": float(np.ptp(temperatures)),
                "max_hour_local": int(
                    group.iloc[int(np.argmax(temperatures))]["local_hour"]
                ),
                "min_hour_local": int(
                    group.iloc[int(np.argmin(temperatures))]["local_hour"]
                ),
            }
        )
        by_hour = group.groupby("local_hour")["temperature_2m_f"].mean()
        for hour in TRAJECTORY_HOURS:
            record[f"temp_h{hour:02d}"] = float(by_hour.get(hour, np.nan))
        record["heating_06_12"] = record["temp_h12"] - record["temp_h06"]
        record["heating_09_15"] = record["temp_h15"] - record["temp_h09"]
        record["cooling_15_21"] = record["temp_h21"] - record["temp_h15"]
        records.append(record)
    return pd.DataFrame(records)


def selected_trajectory_features(
    panel: pd.DataFrame, safety_margin_minutes: int = 15
) -> pd.DataFrame:
    records: list[dict] = []
    for station, station_panel in panel.groupby("station", sort=True):
        native = read_station_native(
            station, set(station_panel["event_date"].astype(str))
        )
        runs = aggregate_runs(native, station)
        for event in station_panel.itertuples(index=False):
            decision = pd.Timestamp(event.decision_time)
            record = {
                "station": station,
                "event_date": event.event_date,
                "decision_time": decision,
                "outcome_available_time": pd.Timestamp(
                    event.outcome_available_time
                ),
                "actual_temp": float(event.actual_temp),
            }
            complete = True
            for model in MODELS:
                cutoff = decision - pd.Timedelta(
                    minutes=safety_margin_minutes
                )
                matches = runs[
                    runs["model_key"].eq(model)
                    & runs["daily_target_date_local"].eq(event.event_date)
                    & runs["availability_time"].le(cutoff)
                ].sort_values(["run_time_utc", "availability_time"])
                if matches.empty:
                    complete = False
                    break
                current = matches.iloc[-1]
                selected_run = current["run_time_utc"]
                candidates = runs[
                    runs["model_key"].eq(model)
                    & runs["daily_target_date_local"].eq(event.event_date)
                    & runs["run_time_utc"].lt(selected_run)
                    & runs["availability_time"].le(decision)
                ].sort_values("run_time_utc")
                previous = candidates.iloc[-1] if not candidates.empty else None
                for column in [
                    "traj_max",
                    "traj_min",
                    "traj_mean",
                    "traj_std",
                    "traj_range",
                    "max_hour_local",
                    "min_hour_local",
                    *[f"temp_h{hour:02d}" for hour in TRAJECTORY_HOURS],
                    "heating_06_12",
                    "heating_09_15",
                    "cooling_15_21",
                ]:
                    record[f"{model}_{column}"] = float(current[column])
                record[f"{model}_run_age_hours"] = (
                    decision - current["run_time_utc"]
                ).total_seconds() / 3600
                record[f"{model}_availability_age_hours"] = (
                    decision - current["availability_time"]
                ).total_seconds() / 3600
                record[f"{model}_selected_run_time"] = selected_run
                record[f"{model}_revision_max"] = (
                    float(current["traj_max"] - previous["traj_max"])
                    if previous is not None
                    else 0.0
                )
                record[f"{model}_revision_mean"] = (
                    float(current["traj_mean"] - previous["traj_mean"])
                    if previous is not None
                    else 0.0
                )
                record[f"{model}_has_previous_run"] = float(previous is not None)
            if not complete:
                continue
            for column in [
                "traj_max",
                "traj_min",
                "traj_mean",
                "traj_range",
                "max_hour_local",
                "temp_h06",
                "temp_h12",
                "temp_h18",
                "heating_06_12",
                "cooling_15_21",
            ]:
                hrrr = record[f"hrrr_conus_{column}"]
                gfs = record[f"gfs_025_{column}"]
                record[f"ensemble_{column}_mean"] = (hrrr + gfs) / 2
                record[f"ensemble_{column}_diff"] = hrrr - gfs
            date = pd.Timestamp(event.event_date)
            record["month"] = str(date.month)
            record["doy_sin"] = float(
                np.sin(2 * np.pi * date.dayofyear / 365.25)
            )
            record["doy_cos"] = float(
                np.cos(2 * np.pi * date.dayofyear / 365.25)
            )
            records.append(record)
    return pd.DataFrame(records).sort_values(
        ["event_date", "station"]
    ).reset_index(drop=True)


def weather_model_specs(
    numeric: list[str], categorical: list[str]
) -> dict[str, Pipeline]:
    linear_preprocess = ColumnTransformer(
        [
            (
                "numeric",
                Pipeline(
                    [
                        ("impute", SimpleImputer(strategy="median")),
                        ("scale", StandardScaler()),
                    ]
                ),
                numeric,
            ),
            (
                "categorical",
                OneHotEncoder(handle_unknown="ignore"),
                categorical,
            ),
        ]
    )
    tree_preprocess = ColumnTransformer(
        [
            (
                "numeric",
                SimpleImputer(strategy="median"),
                numeric,
            ),
            (
                "categorical",
                OneHotEncoder(handle_unknown="ignore", sparse_output=False),
                categorical,
            ),
        ],
        sparse_threshold=0,
    )
    return {
        "rich_ridge_010": Pipeline(
            [("preprocess", linear_preprocess), ("model", Ridge(alpha=10))]
        ),
        "rich_ridge_100": Pipeline(
            [("preprocess", linear_preprocess), ("model", Ridge(alpha=100))]
        ),
        "rich_extra_depth6": Pipeline(
            [
                ("preprocess", tree_preprocess),
                (
                    "model",
                    ExtraTreesRegressor(
                        n_estimators=300,
                        max_depth=6,
                        min_samples_leaf=20,
                        max_features=0.8,
                        random_state=20260727,
                        n_jobs=-1,
                    ),
                ),
            ]
        ),
        "rich_extra_depth10": Pipeline(
            [
                ("preprocess", tree_preprocess),
                (
                    "model",
                    ExtraTreesRegressor(
                        n_estimators=300,
                        max_depth=10,
                        min_samples_leaf=12,
                        max_features=0.8,
                        random_state=20260727,
                        n_jobs=-1,
                    ),
                ),
            ]
        ),
        "rich_gbr_depth1": Pipeline(
            [
                ("preprocess", tree_preprocess),
                (
                    "model",
                    GradientBoostingRegressor(
                        loss="huber",
                        n_estimators=150,
                        learning_rate=0.03,
                        max_depth=1,
                        min_samples_leaf=20,
                        random_state=20260727,
                    ),
                ),
            ]
        ),
        "rich_gbr_depth2": Pipeline(
            [
                ("preprocess", tree_preprocess),
                (
                    "model",
                    GradientBoostingRegressor(
                        loss="huber",
                        n_estimators=150,
                        learning_rate=0.03,
                        max_depth=2,
                        min_samples_leaf=20,
                        random_state=20260727,
                    ),
                ),
            ]
        ),
    }


def prequential_weather_predictions(features: pd.DataFrame) -> pd.DataFrame:
    excluded = {
        "station",
        "event_date",
        "decision_time",
        "outcome_available_time",
        "actual_temp",
        "month",
    }
    numeric = [
        column
        for column in features.columns
        if column not in excluded and pd.api.types.is_numeric_dtype(features[column])
    ]
    categorical = ["station", "month"]
    specs = weather_model_specs(numeric, categorical)
    outputs: list[pd.DataFrame] = []
    months = pd.period_range("2025-12", "2026-06", freq="M").astype(str)
    for month in months:
        test = features[features["event_date"].str[:7].eq(month)].copy()
        if test.empty:
            continue
        fold_decision = test["decision_time"].min()
        train = features[
            features["event_date"].lt(f"{month}-01")
            & features["outcome_available_time"].le(fold_decision)
        ].copy()
        if len(train) < 250:
            continue
        for name, model in specs.items():
            model.fit(train[numeric + categorical], train["actual_temp"])
            scored = test[
                [
                    "station",
                    "event_date",
                    "decision_time",
                    "outcome_available_time",
                    "actual_temp",
                    "hrrr_conus_traj_max",
                    "gfs_025_traj_max",
                ]
            ].copy()
            scored = scored.rename(
                columns={
                    "hrrr_conus_traj_max": "hrrr_conus",
                    "gfs_025_traj_max": "gfs_025",
                }
            )
            scored["weather_model"] = name
            scored["pred_f"] = model.predict(test[numeric + categorical])
            scored["residual_f"] = scored["pred_f"] - scored["actual_temp"]
            scored["train_events"] = len(train)
            outputs.append(scored)
        baseline = test[
            [
                "station",
                "event_date",
                "decision_time",
                "outcome_available_time",
                "actual_temp",
                "hrrr_conus_traj_max",
                "gfs_025_traj_max",
            ]
        ].copy()
        baseline = baseline.rename(
            columns={
                "hrrr_conus_traj_max": "hrrr_conus",
                "gfs_025_traj_max": "gfs_025",
            }
        )
        baseline["weather_model"] = "native_equal_mean"
        baseline["pred_f"] = (
            baseline["hrrr_conus"] + baseline["gfs_025"]
        ) / 2
        baseline["residual_f"] = baseline["pred_f"] - baseline["actual_temp"]
        baseline["train_events"] = len(train)
        outputs.append(baseline)
    return pd.concat(outputs, ignore_index=True)


def monthly_frozen_residual_features(
    candles: pd.DataFrame,
    predictions: pd.DataFrame,
    months: list[str],
) -> pd.DataFrame:
    adjusted = predictions.copy()
    true_availability = predictions.set_index(["station", "event_date"])[
        "outcome_available_time"
    ].to_dict()
    next_month = (
        pd.to_datetime(adjusted["event_date"])
        .dt.to_period("M")
        .add(1)
        .dt.start_time
        .dt.tz_localize("UTC")
    )
    original = pd.to_datetime(adjusted["outcome_available_time"], utc=True)
    adjusted["outcome_available_time"] = pd.concat(
        [original, next_month], axis=1
    ).max(axis=1)
    features, _ = build_feature_rows(candles, adjusted, 90, 10)
    features = features[features["event_date"].str[:7].isin(months)].copy()
    features["outcome_available_time"] = [
        true_availability[(row.station, row.event_date)]
        for row in features.itertuples(index=False)
    ]
    return features


def market_development(
    weather_predictions: pd.DataFrame, candles: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame]:
    summaries: list[pd.DataFrame] = []
    market_specs = [
        ModelSpec("blend_010", "blend", 0.10),
        ModelSpec("blend_025", "blend", 0.25),
        ModelSpec("blend_050", "blend", 0.50),
        ModelSpec("logistic_c100", "logistic", 1.0),
        ModelSpec("ridge_010", "ridge", 10.0),
    ]
    thresholds = [0.01, 0.03, 0.05, 0.07, 0.10, 0.15]
    for weather_model, predictions in weather_predictions.groupby(
        "weather_model", sort=True
    ):
        feature_rows = monthly_frozen_residual_features(
            candles,
            predictions,
            [
                "2026-01",
                "2026-02",
                "2026-03",
                "2026-04",
                "2026-05",
                "2026-06",
            ],
        )
        feature_rows["month"] = feature_rows["event_date"].str[:7]
        scored_outputs: list[pd.DataFrame] = []
        for month in ["2026-04", "2026-05", "2026-06"]:
            test = feature_rows[feature_rows["month"].eq(month)].copy()
            if test.empty:
                continue
            fold_decision = test["decision_time"].min()
            train = feature_rows[
                feature_rows["event_date"].lt(f"{month}-01")
                & feature_rows["outcome_available_time"].le(fold_decision)
            ].copy()
            for spec in market_specs:
                train_events = train[
                    ["station", "event_ticker"]
                ].drop_duplicates().shape[0]
                if spec.kind not in {"blend", "market"} and train_events < 150:
                    continue
                scored = test.copy()
                scored["model"] = spec.name
                scored["probability"] = predict_model(spec, train, test)
                scored_outputs.append(scored)
        if not scored_outputs:
            continue
        all_scored = pd.concat(scored_outputs, ignore_index=True)
        summary = candidate_summary(all_scored, thresholds, 0.07)
        summary.insert(0, "weather_model", weather_model)
        summaries.append(summary)
    combined = pd.concat(summaries, ignore_index=True)
    return combined, pd.DataFrame()


def locked_candidate_diagnostics(
    weather_predictions: pd.DataFrame, candles: pd.DataFrame
) -> tuple[pd.DataFrame, dict]:
    predictions = weather_predictions[
        weather_predictions["weather_model"].eq("rich_ridge_100")
    ].copy()
    feature_rows = monthly_frozen_residual_features(
        candles,
        predictions,
        [
            "2026-01",
            "2026-02",
            "2026-03",
            "2026-04",
            "2026-05",
            "2026-06",
        ],
    )
    feature_rows["month"] = feature_rows["event_date"].str[:7]
    outputs: list[pd.DataFrame] = []
    spec = ModelSpec("ridge_010", "ridge", 10.0)
    for month in ["2026-04", "2026-05", "2026-06"]:
        test = feature_rows[feature_rows["month"].eq(month)].copy()
        fold_decision = test["decision_time"].min()
        train = feature_rows[
            feature_rows["event_date"].lt(f"{month}-01")
            & feature_rows["outcome_available_time"].le(fold_decision)
        ].copy()
        if train.empty:
            return pd.DataFrame(), {
                "status": "not_evaluable_with_conservative_label_lag",
                "month": month,
            }
        scored = test.copy()
        scored["model"] = spec.name
        scored["probability"] = predict_model(spec, train, test)
        scored["train_events"] = train[
            ["station", "event_ticker"]
        ].drop_duplicates().shape[0]
        outputs.append(scored)
    scored = pd.concat(outputs, ignore_index=True)
    trades = trades_for(scored, 0.03, 0.07)
    sign_p, interval = sign_flip_p(
        trades, 100_000, 20260727, "2026-04-01", "2026-06-30"
    )
    block_p = moving_block_p(
        trades,
        100_000,
        20260729,
        "2026-04-01",
        "2026-06-30",
        3,
    )
    diagnostics = {
        "weather_model": "rich_ridge_100",
        "market_model": "ridge_010",
        "minimum_expected_ev": 0.03,
        "trades": len(trades),
        "event_dates": trades["event_date"].nunique(),
        "total_net_pnl": float(trades["pnl"].sum()),
        "mean_pnl": float(trades["pnl"].mean()),
        "date_sign_flip_p": sign_p,
        "three_day_moving_block_p": block_p,
        "date_bootstrap_95pct_total_pnl": interval,
        "monthly_pnl": trades.groupby(
            trades["event_date"].str[:7]
        )["pnl"].sum().to_dict(),
        "side_pnl": trades.groupby("side")["pnl"].sum().to_dict(),
        "station_pnl": trades.groupby("station")["pnl"].sum().to_dict(),
    }
    return trades, diagnostics


def frozen_quarter_diagnostics(
    trajectory: pd.DataFrame,
    weather_predictions: pd.DataFrame,
    candles: pd.DataFrame,
) -> tuple[pd.DataFrame, dict]:
    fold_decision = trajectory[
        trajectory["event_date"].ge("2026-04-01")
    ]["decision_time"].min()
    train_weather = trajectory[
        trajectory["event_date"].lt("2026-04-01")
        & trajectory["outcome_available_time"].le(fold_decision)
    ].copy()
    test_weather = trajectory[
        trajectory["event_date"].between("2026-04-01", "2026-06-30")
    ].copy()
    excluded = {
        "station",
        "event_date",
        "decision_time",
        "outcome_available_time",
        "actual_temp",
        "month",
    }
    numeric = [
        column
        for column in trajectory.columns
        if column not in excluded
        and pd.api.types.is_numeric_dtype(trajectory[column])
    ]
    categorical = ["station", "month"]
    weather_model = weather_model_specs(numeric, categorical)["rich_ridge_100"]
    weather_model.fit(
        train_weather[numeric + categorical], train_weather["actual_temp"]
    )
    future = test_weather[
        [
            "station",
            "event_date",
            "decision_time",
            "outcome_available_time",
            "actual_temp",
            "hrrr_conus_traj_max",
            "gfs_025_traj_max",
        ]
    ].rename(
        columns={
            "hrrr_conus_traj_max": "hrrr_conus",
            "gfs_025_traj_max": "gfs_025",
        }
    )
    future["weather_model"] = "rich_ridge_100_frozen_20260401"
    future["pred_f"] = weather_model.predict(
        test_weather[numeric + categorical]
    )
    future["residual_f"] = future["pred_f"] - future["actual_temp"]
    future["train_events"] = len(train_weather)
    history = weather_predictions[
        weather_predictions["weather_model"].eq("rich_ridge_100")
        & weather_predictions["event_date"].lt("2026-04-01")
    ].copy()
    combined_predictions = pd.concat([history, future], ignore_index=True)

    train_feature_rows = monthly_frozen_residual_features(
        candles,
        history,
        ["2026-01", "2026-02", "2026-03"],
    )
    frozen_predictions = combined_predictions.copy()
    unavailable = frozen_predictions["outcome_available_time"].gt(fold_decision)
    frozen_predictions.loc[unavailable, "outcome_available_time"] = pd.Timestamp(
        "2100-01-01", tz="UTC"
    )
    all_features, _ = build_feature_rows(
        candles, frozen_predictions, 90, 10
    )
    test_features = all_features[
        all_features["event_date"].between("2026-04-01", "2026-06-30")
    ].copy()
    market_train = train_feature_rows[
        train_feature_rows["outcome_available_time"].le(fold_decision)
    ].copy()
    if market_train.empty:
        return pd.DataFrame(), {
            "status": "not_evaluable_with_conservative_label_lag"
        }
    spec = ModelSpec("ridge_010", "ridge", 10.0)
    test_features["model"] = spec.name
    test_features["probability"] = predict_model(
        spec, market_train, test_features
    )
    trades = trades_for(test_features, 0.03, 0.07)
    sign_p, interval = sign_flip_p(
        trades, 100_000, 20260730, "2026-04-01", "2026-06-30"
    )
    block_p = moving_block_p(
        trades,
        100_000,
        20260731,
        "2026-04-01",
        "2026-06-30",
        7,
    )
    diagnostics = {
        "freeze_time": str(fold_decision),
        "weather_train_events": len(train_weather),
        "market_train_events": int(
            market_train[["station", "event_ticker"]]
            .drop_duplicates()
            .shape[0]
        ),
        "minimum_expected_ev": 0.03,
        "trades": len(trades),
        "event_dates": trades["event_date"].nunique(),
        "total_net_pnl": float(trades["pnl"].sum()),
        "mean_pnl": float(trades["pnl"].mean()) if len(trades) else 0.0,
        "date_sign_flip_p": sign_p,
        "seven_day_moving_block_p": block_p,
        "date_bootstrap_95pct_total_pnl": interval,
        "monthly_pnl": trades.groupby(
            trades["event_date"].str[:7]
        )["pnl"].sum().to_dict(),
        "side_pnl": trades.groupby("side")["pnl"].sum().to_dict(),
        "station_pnl": trades.groupby("station")["pnl"].sum().to_dict(),
    }
    return trades, diagnostics


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--label-source", choices=["acis", "kalshi"], default="acis"
    )
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    output_dir = args.output_dir or (
        ROOT
        / "reports/research"
        / f"rich_native_market_development_{args.label_source}"
    )
    panel = (
        acis_labeled_panel()
        if args.label_source == "acis"
        else market_labeled_panel()
    )
    trajectory = selected_trajectory_features(panel)
    weather_predictions = prequential_weather_predictions(trajectory)
    weather_test = weather_predictions[
        weather_predictions["event_date"].between("2026-04-01", "2026-06-30")
    ]
    metric_records = []
    for weather_model, group in weather_test.groupby("weather_model"):
        metric_records.append(
            {
                "weather_model": weather_model,
                "events": len(group),
                "mae_f": mean_absolute_error(
                    group["actual_temp"], group["pred_f"]
                ),
                "rmse_f": mean_squared_error(
                    group["actual_temp"], group["pred_f"]
                )
                ** 0.5,
                "bias_f": float(
                    (group["pred_f"] - group["actual_temp"]).mean()
                ),
            }
        )
    weather_metrics = pd.DataFrame(metric_records)
    candles = load_valid_candles(
        QUOTE_PATH, "2025-12-01", "2026-06-30"
    )
    market_summary, _ = market_development(weather_predictions, candles)
    market_summary = market_summary.sort_values(
        ["p_value", "pnl"], ascending=[True, False]
    ).reset_index(drop=True)
    selected_trades, selected_diagnostics = locked_candidate_diagnostics(
        weather_predictions, candles
    )
    frozen_trades, frozen_diagnostics = frozen_quarter_diagnostics(
        trajectory, weather_predictions, candles
    )

    output_dir.mkdir(parents=True, exist_ok=True)
    trajectory.to_csv(output_dir / "trajectory_features.csv", index=False)
    weather_predictions.to_csv(
        output_dir / "prequential_weather_predictions.csv", index=False
    )
    weather_metrics.to_csv(output_dir / "weather_metrics.csv", index=False)
    market_summary.to_csv(
        output_dir / "market_candidate_summary.csv", index=False
    )
    selected_trades.to_csv(
        output_dir / "selected_candidate_trades.csv", index=False
    )
    (output_dir / "selected_candidate_diagnostics.json").write_text(
        json.dumps(selected_diagnostics, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    frozen_trades.to_csv(
        output_dir / "frozen_quarter_trades.csv", index=False
    )
    (output_dir / "frozen_quarter_diagnostics.json").write_text(
        json.dumps(frozen_diagnostics, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    report = [
        "# Rich NOAA-Native Market Development",
        "",
        "Exploratory development only. All model families and thresholds were",
        "compared on April-June 2026, so no p-value below is confirmatory.",
        "Every selected NOAA trajectory was fully available at least 15 minutes",
        "before its decision; the latest older complete run is the fallback.",
        (
            "Labels are final Kalshi expiration values with month-M eligibility "
            "delayed until M+2."
            if args.label_source == "kalshi"
            else "Labels are ACIS final values with the upstream conservative 48-hour delay."
        ),
        "Residual calibration is frozen at each test month's first decision;",
        "same-month realized temperatures never update its feature distribution.",
        "",
        "## Weather Models",
        "",
        "```",
        weather_metrics.to_string(index=False),
        "```",
        "",
        "## Top Market Candidates",
        "",
        "```",
        market_summary.head(20).to_string(index=False),
        "```",
        "",
        "## Selected Prospective Candidate",
        "",
        "```json",
        json.dumps(selected_diagnostics, indent=2, sort_keys=True),
        "```",
        "",
        "## Fully Frozen Quarter Simulation",
        "",
        "Weather, residual calibration, and market correction are all fitted",
        "once before April and receive no label updates through June.",
        "",
        "```json",
        json.dumps(frozen_diagnostics, indent=2, sort_keys=True),
        "```",
        "",
    ]
    (output_dir / "analysis_report.md").write_text(
        "\n".join(report), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "trajectory_events": len(trajectory),
                "weather_prediction_rows": len(weather_predictions),
                "top_market_candidates": market_summary.head(5).to_dict(
                    "records"
                ),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
