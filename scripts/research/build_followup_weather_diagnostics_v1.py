"""Build non-retraining follow-up diagnostics for V6/geographic-v2 and V5/legacy."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "reports" / "research" / "followup_weather_diagnostics_v1"
PREVIOUS = ROOT / "reports" / "research" / "requested_weather_diagnostics_v1"


def load_acis_labels() -> pd.DataFrame:
    root = ROOT / "data/external/acis_geographic_v2_complete/acis-20260728T232906Z-complete/stations"
    frames = []
    for path in sorted(root.glob("acis_*_daily_max.csv")):
        station = path.stem.replace("acis_", "").replace("_daily_max", "")
        frame = pd.read_csv(path)
        frame["station"] = station
        frame["event_local_date"] = frame["date"].astype(str)
        frame["acis_label_f"] = pd.to_numeric(frame["maxt"], errors="coerce")
        frames.append(frame[["station", "event_local_date", "acis_label_f"]])
    return pd.concat(frames, ignore_index=True)


def metric_row(frame: pd.DataFrame, family: str, scope: str, station: str) -> dict[str, object]:
    frame = frame.dropna(subset=["v6_forecast_f", "geo_forecast_f", "acis_label_f"]).copy()
    v6_error = frame["v6_forecast_f"] - frame["acis_label_f"]
    geo_error = frame["geo_forecast_f"] - frame["acis_label_f"]
    v6_abs = v6_error.abs()
    geo_abs = geo_error.abs()
    return {
        "family": family,
        "scope": scope,
        "station": station,
        "n": len(frame),
        "v6_mae_f": v6_abs.mean(),
        "geo_mae_f": geo_abs.mean(),
        "v6_bias_f": v6_error.mean(),
        "geo_bias_f": geo_error.mean(),
        "v6_rmse_f": np.sqrt(np.mean(v6_error**2)),
        "geo_rmse_f": np.sqrt(np.mean(geo_error**2)),
        "geo_minus_v6_paired_abs_error_f": (geo_abs - v6_abs).mean(),
        "geo_more_accurate_fraction": (geo_abs < v6_abs).mean(),
        "tie_fraction": (geo_abs == v6_abs).mean(),
    }


def build_source_skill() -> None:
    rows = pd.read_csv(PREVIOUS / "geographic_v2_vs_v6_shared_1949.csv")
    labels = load_acis_labels()
    rows = rows.merge(labels, on=["station", "event_local_date"], how="left", validate="many_to_one")
    if rows["acis_label_f"].isna().any():
        raise AssertionError("ACIS labels missing for shared decisions")

    long_rows = []
    for family, v6_col, geo_col, same_col, horizon_col in [
        ("hrrr", "v6_hrrr_daily_max_f", "geo_hrrr_daily_max_f", None, "v6_hrrr_horizon_truncated"),
        ("gfs", "v6_gfs_daily_max_f", "geo_gfs_daily_max_f", "gfs_same_initialization", None),
    ]:
        base = rows[["station", "event_local_date", "acis_label_f", v6_col, geo_col] + ([same_col] if same_col else []) + ([horizon_col] if horizon_col else [])].copy()
        base = base.rename(columns={v6_col: "v6_forecast_f", geo_col: "geo_forecast_f"})
        base["family"] = family
        base["split"] = "all"
        if same_col:
            base.loc[base[same_col].eq(True), "split"] = "same_initialization"
            base.loc[base[same_col].eq(False), "split"] = "different_initialization"
        if horizon_col:
            base.loc[base[horizon_col].eq(False), "split"] = "horizon_complete"
            base.loc[base[horizon_col].eq(True), "split"] = "horizon_truncated"
        for split in ["all", "same_initialization", "different_initialization", "horizon_complete", "horizon_truncated"]:
            if split == "all":
                sub = base
            elif split in base["split"].unique():
                sub = base[base["split"].eq(split)]
            else:
                continue
            long_rows.append(metric_row(sub, family, split, "ALL_POOLED"))
            for station, station_rows in sub.groupby("station"):
                long_rows.append(metric_row(station_rows, family, split, station))
            station_metrics = [metric_row(x, family, split, station) for station, x in sub.groupby("station")]
            station_metrics = pd.DataFrame(station_metrics)
            if not station_metrics.empty:
                equal = station_metrics.mean(numeric_only=True).to_dict()
                equal.update({"family": family, "scope": split, "station": "ALL_STATION_EQUAL", "n": int(station_metrics["n"].sum())})
                long_rows.append(equal)
    pd.DataFrame(long_rows).to_csv(OUT / "v6_geographic_v2_label_skill_summary.csv", index=False, float_format="%.6f")

    # Preserve a compact paired row-level table for direct inspection.
    paired = rows[[
        "station", "event_local_date", "acis_label_f",
        "v6_hrrr_daily_max_f", "geo_hrrr_daily_max_f", "v6_hrrr_horizon_truncated", "hrrr_abs_daily_max_diff_f",
        "v6_gfs_daily_max_f", "geo_gfs_daily_max_f", "gfs_same_initialization", "gfs_abs_daily_max_diff_f",
    ]].copy()
    for family in ["hrrr", "gfs"]:
        paired[f"v6_{family}_abs_error_f"] = (paired[f"v6_{family}_daily_max_f"] - paired["acis_label_f"]).abs()
        paired[f"geo_{family}_abs_error_f"] = (paired[f"geo_{family}_daily_max_f"] - paired["acis_label_f"]).abs()
        paired[f"geo_minus_v6_{family}_abs_error_f"] = paired[f"geo_{family}_abs_error_f"] - paired[f"v6_{family}_abs_error_f"]
    paired.to_csv(OUT / "v6_geographic_v2_label_skill_paired_rows.csv", index=False, float_format="%.6f")


def build_legacy_history() -> None:
    matched = pd.read_csv(PREVIOUS.parent / "requested_weather_diagnostics_v1/v5_legacy_647_matched_0500.csv")
    matched["target_date"] = pd.to_datetime(matched["event_local_date"])
    matched["v5_abs_error_f"] = (matched["final_acis_label_f"] - matched["v5_corrected_center_f"]).abs()
    matched["legacy_abs_error_f"] = (matched["final_acis_label_f"] - matched["legacy_ridge_center_f"]).abs()
    matched["legacy_minus_v5_abs_error_f"] = matched["legacy_abs_error_f"] - matched["v5_abs_error_f"]

    legacy = pd.read_csv(ROOT / "reports/research/ensemble_to_market_error_transfer/rolling_ridge_predictions.csv")
    legacy["date"] = pd.to_datetime(legacy["date"])
    usable = {station: sorted(group["date"].drop_duplicates()) for station, group in legacy.groupby("station")}
    counts = []
    oldest = []
    for row in matched.itertuples(index=False):
        dates = pd.Series(usable[row.station])
        prior = dates[(dates >= row.target_date - pd.Timedelta(days=120)) & (dates < row.target_date)]
        counts.append(int(prior.nunique()))
        oldest.append(prior.min() if len(prior) else pd.NaT)
    matched["legacy_usable_training_dates_120d"] = counts
    matched["legacy_oldest_training_date"] = oldest
    matched["legacy_training_history_age_days"] = (
        matched["target_date"] - pd.to_datetime(matched["legacy_oldest_training_date"])
    ).dt.days
    matched["month"] = matched["target_date"].dt.to_period("M").astype(str)
    matched["season"] = matched["target_date"].dt.month.map(
        lambda m: "DJF" if m in (12, 1, 2) else "MAM" if m in (3, 4, 5) else "JJA" if m in (6, 7, 8) else "SON"
    )

    row_cols = [
        "station", "event_local_date", "final_acis_label_f", "v5_corrected_center_f", "legacy_ridge_center_f",
        "v5_abs_error_f", "legacy_abs_error_f", "legacy_minus_v5_abs_error_f",
        "legacy_usable_training_dates_120d", "legacy_oldest_training_date", "legacy_training_history_age_days", "month", "season",
    ]
    matched.sort_values(["station", "target_date"])[row_cols].to_csv(
        OUT / "legacy_v5_647_time_history_rows.csv", index=False, float_format="%.6f"
    )

    def summary(grouped: pd.core.groupby.DataFrameGroupBy) -> pd.DataFrame:
        return grouped.agg(
            matched_rows=("station", "size"),
            stations=("station", "nunique"),
            v5_mae_f=("v5_abs_error_f", "mean"),
            legacy_mae_f=("legacy_abs_error_f", "mean"),
            legacy_minus_v5_abs_error_f=("legacy_minus_v5_abs_error_f", "mean"),
            mean_legacy_usable_training_dates_120d=("legacy_usable_training_dates_120d", "mean"),
            min_legacy_usable_training_dates_120d=("legacy_usable_training_dates_120d", "min"),
            max_legacy_usable_training_dates_120d=("legacy_usable_training_dates_120d", "max"),
            mean_legacy_training_history_age_days=("legacy_training_history_age_days", "mean"),
        ).reset_index()

    monthly = summary(matched.groupby("month"))
    monthly.to_csv(OUT / "legacy_v5_monthly_history.csv", index=False, float_format="%.6f")
    seasonal = summary(matched.groupby("season"))
    seasonal.to_csv(OUT / "legacy_v5_seasonal_history.csv", index=False, float_format="%.6f")

    # Equal-station monthly and seasonal summaries, matching the prior V5/legacy primary convention.
    equal_month = []
    for month, frame in matched.groupby("month"):
        station_rows = summary(frame.groupby("station"))
        numeric = station_rows.mean(numeric_only=True).to_dict()
        numeric.update({"month": month, "stations": len(station_rows), "scope": "station_equal"})
        equal_month.append(numeric)
    pd.DataFrame(equal_month).to_csv(OUT / "legacy_v5_monthly_history_station_equal.csv", index=False, float_format="%.6f")
    equal_season = []
    for season, frame in matched.groupby("season"):
        station_rows = summary(frame.groupby("station"))
        numeric = station_rows.mean(numeric_only=True).to_dict()
        numeric.update({"season": season, "stations": len(station_rows), "scope": "station_equal"})
        equal_season.append(numeric)
    pd.DataFrame(equal_season).to_csv(OUT / "legacy_v5_seasonal_history_station_equal.csv", index=False, float_format="%.6f")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    build_source_skill()
    build_legacy_history()
    print(f"wrote follow-up diagnostics to {OUT}")


if __name__ == "__main__":
    main()
