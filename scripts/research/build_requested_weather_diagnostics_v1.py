"""Build the row-level diagnostics requested for the V5/legacy and V6/geographic comparisons."""

from __future__ import annotations

import calendar
import glob
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "reports" / "research" / "requested_weather_diagnostics_v1"


def read_csv(path: Path, **kwargs) -> pd.DataFrame:
    return pd.read_csv(path, **kwargs)


def parse_dt(series: pd.Series) -> pd.Series:
    return pd.to_datetime(series, utc=True, errors="coerce")


def build_v5_legacy() -> None:
    comparison = read_csv(
        ROOT / "reports/research/intraday_probability_v5_vs_legacy_rolling_ridge/matched_predictions.csv.gz"
    )
    comparison = comparison[comparison["decision_progress_fraction"].eq(0)].copy()
    parent = read_csv(
        ROOT / "reports/research/intraday_probability_model_v5_operator_residual/predictions.csv.gz"
    )
    parent_cols = [
        "station",
        "event_local_date",
        "decision_time_utc",
        "max_temp_so_far_f",
        "operator_base_location_f",
        "v5_residual_correction_f",
        "v5_location_f",
    ]
    parent = parent[parent_cols].copy()
    # The frozen prediction artifact contains the model centers but not the
    # component forecast columns. Those are retained in the exact training
    # view used to make each prediction.
    component_frames: list[pd.DataFrame] = []
    for station in ["KATL", "KBOS", "KDEN", "KLAX", "KPHX", "KSEA"]:
        config_path = ROOT / f"reports/research/intraday_probability_training_view_observation_qc_v1/{station}/TRAINING_VIEW_V1.json"
        config = json.loads(config_path.read_text())
        view = read_csv(ROOT / config["output"]["path"])
        component_frames.append(
            view[
                [
                    "station",
                    "event_local_date",
                    "decision_time_utc",
                    "consensus_remaining_max_f",
                    "hrrr_remaining_max_f",
                    "gfs_remaining_max_f",
                    "gefs_mean_max_f",
                    "gefs_std_max_f",
                ]
            ]
        )
    components = pd.concat(component_frames, ignore_index=True)
    legacy = read_csv(ROOT / "reports/research/ensemble_to_market_error_transfer/rolling_ridge_predictions.csv")
    legacy = legacy.rename(columns={"date": "event_local_date", "rolling_pred_f": "legacy_ridge_center_f"})
    legacy_cols = [
        "station",
        "event_local_date",
        "legacy_ridge_center_f",
        "gfs_f",
        "icon_f",
        "gem_f",
        "ecmwf_f",
        "hrrr_f",
    ]
    legacy = legacy[legacy_cols].copy()

    keys = ["station", "event_local_date"]
    comparison["event_local_date"] = comparison["event_local_date"].astype(str)
    parent["event_local_date"] = parent["event_local_date"].astype(str)
    components["event_local_date"] = components["event_local_date"].astype(str)
    legacy["event_local_date"] = legacy["event_local_date"].astype(str)
    comparison["decision_time_utc"] = comparison["decision_time_utc"].astype(str)
    parent["decision_time_utc"] = parent["decision_time_utc"].astype(str)
    components["decision_time_utc"] = components["decision_time_utc"].astype(str)

    # The parent artifact is one row per decision, while the legacy artifact is
    # one row per station-date.
    out = comparison.merge(parent, on=["station", "event_local_date", "decision_time_utc"], how="left", validate="one_to_one")
    out = out.merge(components, on=["station", "event_local_date", "decision_time_utc"], how="left", validate="one_to_one")
    out = out.merge(legacy, on=keys, how="left", validate="one_to_one")
    if len(out) != 647:
        raise AssertionError(f"expected 647 matched 05:00 rows, got {len(out)}")
    if out["v5_location_f"].isna().any() or out["legacy_ridge_center_f"].isna().any():
        raise AssertionError("V5 or legacy center missing after join")

    out = out.rename(
        columns={
            "label_max_temp_f": "final_acis_label_f",
            "operator_base_location_f": "v5_base_f",
            "v5_location_f": "v5_corrected_center_f",
            "max_temp_so_far_f": "observed_max_by_0500_f",
            "v5_residual_correction_f": "v5_correction_f",
            "consensus_remaining_max_f": "v5_consensus_remaining_max_f",
            "hrrr_remaining_max_f": "v5_hrrr_remaining_max_f",
            "gfs_remaining_max_f": "v5_gfs_remaining_max_f",
            "gefs_mean_max_f": "v5_gefs_mean_max_f",
            "gefs_std_max_f": "v5_gefs_spread_f",
            "gfs_f": "legacy_gfs_f",
            "icon_f": "legacy_icon_f",
            "gem_f": "legacy_gem_f",
            "ecmwf_f": "legacy_ecmwf_f",
            "hrrr_f": "legacy_hrrr_f",
        }
    )
    out["v5_abs_error_f"] = (out["final_acis_label_f"] - out["v5_corrected_center_f"]).abs()
    out["legacy_abs_error_f"] = (out["final_acis_label_f"] - out["legacy_ridge_center_f"]).abs()
    columns = [
        "station",
        "event_local_date",
        "decision_time_utc",
        "final_acis_label_f",
        "v5_base_f",
        "v5_corrected_center_f",
        "legacy_ridge_center_f",
        "observed_max_by_0500_f",
        "v5_correction_f",
        "v5_consensus_remaining_max_f",
        "v5_hrrr_remaining_max_f",
        "v5_gfs_remaining_max_f",
        "v5_gefs_mean_max_f",
        "v5_gefs_spread_f",
        "legacy_gfs_f",
        "legacy_icon_f",
        "legacy_gem_f",
        "legacy_ecmwf_f",
        "legacy_hrrr_f",
        "v5_abs_error_f",
        "legacy_abs_error_f",
    ]
    out = out[columns].sort_values(["station", "event_local_date"]).reset_index(drop=True)
    out.to_csv(OUT / "v5_legacy_647_matched_0500.csv", index=False, float_format="%.6f")

    mae = (
        out.assign(
            base_abs_error_f=(out["final_acis_label_f"] - out["v5_base_f"]).abs(),
            v5_center_abs_error_f=out["v5_abs_error_f"],
            legacy_center_abs_error_f=out["legacy_abs_error_f"],
        )
        .groupby("station", as_index=False)
        .agg(
            matched_dates=("event_local_date", "size"),
            base_mae_f=("base_abs_error_f", "mean"),
            v5_center_mae_f=("v5_center_abs_error_f", "mean"),
            legacy_center_mae_f=("legacy_center_abs_error_f", "mean"),
        )
    )
    overall = pd.DataFrame(
        [
            {
                "station": "ALL_POOLED",
                "matched_dates": len(out),
                "base_mae_f": (out["final_acis_label_f"] - out["v5_base_f"]).abs().mean(),
                "v5_center_mae_f": out["v5_abs_error_f"].mean(),
                "legacy_center_mae_f": out["legacy_abs_error_f"].mean(),
            },
            {
                "station": "ALL_STATION_MEAN",
                "matched_dates": len(out),
                "base_mae_f": mae["base_mae_f"].mean(),
                "v5_center_mae_f": mae["v5_center_mae_f"].mean(),
                "legacy_center_mae_f": mae["legacy_center_mae_f"].mean(),
            },
        ]
    )
    pd.concat([mae, overall], ignore_index=True).to_csv(OUT / "v5_legacy_per_station_mae.csv", index=False, float_format="%.6f")


def _months_for_dates(dates: pd.Series) -> set[str]:
    vals = pd.to_datetime(dates).dt.to_period("M").astype(str).tolist()
    result: set[str] = set(vals)
    for value in vals:
        year, month = map(int, value.split("-"))
        prev_year, prev_month = (year - 1, 12) if month == 1 else (year, month - 1)
        next_year, next_month = (year + 1, 1) if month == 12 else (year, month + 1)
        result.update({f"{prev_year:04d}-{prev_month:02d}", f"{next_year:04d}-{next_month:02d}"})
    return result


def _v6_daily_stats(lineage: pd.DataFrame, station_tz: dict[str, str], model: str) -> pd.DataFrame:
    selected = lineage[lineage["model"].eq(model) & lineage["cycle_utc"].notna()].copy()
    if selected.empty:
        return pd.DataFrame()
    selected["event_local_date"] = selected["event_local_date"].astype(str)
    selected["cycle_utc"] = selected["cycle_utc"].astype(str)
    wanted_cycles = set(selected["cycle_utc"])
    wanted_dates = set(selected["event_local_date"])
    wanted_months = _months_for_dates(pd.Series(list(wanted_dates)))
    frames: list[pd.DataFrame] = []
    data_root = ROOT / "data/processed/v6_full_history_20260829T040324Z/months"
    stations = sorted(selected["station"].unique())
    for station in stations:
        pattern = str(data_root / "*" / "shards" / f"model={model}" / f"station={station}" / "*" / "*.csv.gz")
        for path in glob.glob(pattern):
            norm = path.replace("\\", "/")
            if not any(f"/{month}/shards/" in norm for month in wanted_months):
                continue
            frame = pd.read_csv(
                path,
                usecols=["model", "station", "cycle_utc", "valid_time_utc", "variable", "member", "value"],
            )
            frame = frame[
                frame["cycle_utc"].isin(wanted_cycles)
                & frame["station"].eq(station)
                & frame["variable"].eq("temperature_2m")
            ].copy()
            if not frame.empty:
                frames.append(frame)
    if not frames:
        return pd.DataFrame()
    raw = pd.concat(frames, ignore_index=True).drop_duplicates()
    raw["valid_time_utc_dt"] = parse_dt(raw["valid_time_utc"])
    raw["cycle_utc_dt"] = parse_dt(raw["cycle_utc"])
    raw["local_date"] = ""
    for station, idx in raw.groupby("station").groups.items():
        raw.loc[idx, "local_date"] = raw.loc[idx, "valid_time_utc_dt"].dt.tz_convert(station_tz[station]).dt.strftime("%Y-%m-%d")
    raw = raw[raw["local_date"].isin(wanted_dates)].copy()
    raw["value"] = pd.to_numeric(raw["value"], errors="coerce")
    raw = raw.dropna(subset=["value"])
    if model == "gefs":
        daily_member = (
            raw.groupby(["station", "local_date", "cycle_utc", "member"], dropna=False)["value"]
            .max()
            .reset_index(name="gefs_member_daily_max_f")
        )
        out = (
            daily_member.groupby(["station", "local_date", "cycle_utc"], dropna=False)["gefs_member_daily_max_f"]
            .agg(
                v6_gefs_daily_max_mean_f="mean",
                v6_gefs_daily_max_spread_f=lambda s: s.std(ddof=0),
                v6_gefs_members_used="count",
            )
            .reset_index()
            .rename(columns={"local_date": "event_local_date"})
        )
    else:
        out = (
            raw.groupby(["station", "local_date", "cycle_utc"], as_index=False)
            .agg(v6_daily_max_f=("value", "max"))
            .rename(columns={"local_date": "event_local_date"})
        )
    # Keep only station-date-cycle selections that appear in the lineage.
    out = out.merge(
        selected[["station", "event_local_date", "cycle_utc"]].drop_duplicates(),
        on=["station", "event_local_date", "cycle_utc"],
        how="inner",
        validate="one_to_one",
    )
    return out


def build_geographic_v6() -> None:
    lineage = read_csv(ROOT / "reports/research/causal_rolling_source_readiness_v1/selected_source_lineage.csv.gz")
    geo = read_csv(ROOT / "reports/research/geographic_v2_timestamp_readiness_v1/selected_daily_forecasts.csv.gz")
    geo_rows = read_csv(ROOT / "reports/research/geographic_v2_timestamp_readiness_v1/selected_source_rows.csv.gz")
    geo["event_local_date"] = geo["event_date"].astype(str)
    geo["decision_time_utc_dt"] = parse_dt(geo["decision_time_utc"])
    geo["run_time_utc_dt"] = parse_dt(geo["run_time_utc"])
    geo["cutoff_time_utc_dt"] = parse_dt(geo["cutoff_time_utc"])
    geo["trajectory_availability_time_utc_dt"] = parse_dt(geo["trajectory_availability_time_utc"])
    geo["geo_forecast_age_hours"] = (geo["decision_time_utc_dt"] - geo["run_time_utc_dt"]).dt.total_seconds() / 3600.0
    geo["geo_last_valid_time_utc"] = geo["max_temperature_valid_time_utc"]

    # The cutoff margin is computed from the latest rechecked NOAA GRIB/IDX
    # Last-Modified timestamp in the selected trajectory.
    geo_rows["event_local_date"] = geo_rows["event_date"].astype(str)
    for col in [
        "noaa_grib_recheck_last_modified_utc",
        "noaa_idx_recheck_last_modified_utc",
        "source_availability_time_utc",
    ]:
        geo_rows[col + "_dt"] = parse_dt(geo_rows[col])
    geo_rows["source_last_modified_utc_dt"] = geo_rows[["noaa_grib_recheck_last_modified_utc_dt", "noaa_idx_recheck_last_modified_utc_dt"]].max(axis=1)
    lm = (
        geo_rows.groupby(["station", "event_local_date", "model_key"], as_index=False)
        .agg(geo_source_last_modified_utc=("source_last_modified_utc_dt", "max"))
    )
    geo = geo.merge(lm, on=["station", "event_local_date", "model_key"], how="left", validate="one_to_one")
    geo["geo_source_last_modified_cutoff_margin_minutes"] = (
        geo["cutoff_time_utc_dt"] - geo["geo_source_last_modified_utc"]
    ).dt.total_seconds() / 60.0

    station_tz = geo.drop_duplicates("station").set_index("station")["timezone"].to_dict()
    v6_parts = {model: _v6_daily_stats(lineage, station_tz, model) for model in ["hrrr", "gfs", "gefs"]}

    decisions = lineage[["station", "event_local_date", "decision_time_utc"]].drop_duplicates().copy()
    if len(decisions) != 1949:
        raise AssertionError(f"expected 1949 shared decisions, got {len(decisions)}")
    decisions["decision_time_utc_dt"] = parse_dt(decisions["decision_time_utc"])
    for model in ["hrrr", "gfs", "gefs"]:
        cols = [
            "station",
            "event_local_date",
            "cycle_utc",
        ]
        if model == "gefs":
            cols += ["v6_gefs_daily_max_mean_f", "v6_gefs_daily_max_spread_f", "v6_gefs_members_used"]
        else:
            cols += ["v6_daily_max_f"]
        rename = {"cycle_utc": f"v6_{model}_cycle_utc"}
        if model == "gefs":
            rename.update({c: c for c in cols if c.startswith("v6_")})
        else:
            rename["v6_daily_max_f"] = f"v6_{model}_daily_max_f"
        part = v6_parts[model].rename(columns=rename)
        decisions = decisions.merge(part, on=["station", "event_local_date"], how="left", validate="one_to_one")
    v6_cycle_cols = ["v6_hrrr_cycle_utc", "v6_gfs_cycle_utc", "v6_gefs_cycle_utc"]
    for col in v6_cycle_cols:
        decisions[col + "_dt"] = parse_dt(decisions[col])
        decisions[col.replace("cycle_utc", "forecast_age_hours")] = (
            decisions["decision_time_utc_dt"] - decisions[col + "_dt"]
        ).dt.total_seconds() / 3600.0

    line_cols = [
        "station",
        "event_local_date",
        "model",
        "last_valid_time_utc",
        "ends_before_last_local_hour",
    ]
    l = lineage[line_cols].copy()
    for model in ["hrrr", "gfs", "gefs"]:
        part = l[l["model"].eq(model)].drop(columns="model").rename(
            columns={
                "last_valid_time_utc": f"v6_{model}_last_valid_time_utc",
                "ends_before_last_local_hour": f"v6_{model}_horizon_truncated",
            }
        )
        decisions = decisions.merge(part, on=["station", "event_local_date"], how="left", validate="one_to_one")

    for model, key in [("hrrr", "hrrr_conus"), ("gfs", "gfs_025")]:
        part = geo[geo["model_key"].eq(key)].copy()
        rename = {
            "run_time_utc": f"geo_{model}_run_time_utc",
            "geo_forecast_age_hours": f"geo_{model}_forecast_age_hours",
            "geo_source_last_modified_utc": f"geo_{model}_source_last_modified_utc",
            "geo_source_last_modified_cutoff_margin_minutes": f"geo_{model}_source_last_modified_cutoff_margin_minutes",
            "geo_last_valid_time_utc": f"geo_{model}_last_valid_time_utc",
            "full_day_max_temperature_f": f"geo_{model}_daily_max_f",
            "valid_hour_count": f"geo_{model}_valid_hour_count",
            "expected_valid_hours": f"geo_{model}_expected_valid_hours",
            "selection_status": f"geo_{model}_selection_status",
        }
        part = part[["station", "event_local_date"] + list(rename)].rename(columns=rename)
        decisions = decisions.merge(part, on=["station", "event_local_date"], how="left", validate="one_to_one")
        decisions[f"{model}_same_initialization"] = decisions[f"v6_{model}_cycle_utc"].eq(decisions[f"geo_{model}_run_time_utc"])
        decisions[f"{model}_abs_daily_max_diff_f"] = (
            decisions[f"v6_{model}_daily_max_f"] - decisions[f"geo_{model}_daily_max_f"]
        ).abs()

    decisions = decisions.drop(columns=["decision_time_utc_dt"] + [c for c in decisions.columns if c.endswith("_dt")])
    decisions = decisions.sort_values(["station", "event_local_date"]).reset_index(drop=True)
    decisions.to_csv(OUT / "geographic_v2_vs_v6_shared_1949.csv", index=False, float_format="%.6f")

    summaries: list[dict[str, object]] = []
    for model in ["hrrr", "gfs"]:
        diff_col = f"{model}_abs_daily_max_diff_f"
        for split_name, mask in [
            ("all", pd.Series(True, index=decisions.index)),
            ("same_initialization", decisions[f"{model}_same_initialization"]),
            ("different_initialization", ~decisions[f"{model}_same_initialization"]),
        ]:
            values = decisions.loc[mask & decisions[diff_col].notna(), diff_col]
            summaries.append(
                {
                    "family": model,
                    "split": split_name,
                    "count": len(values),
                    "mean_abs_daily_max_diff_f": values.mean(),
                    "median_abs_daily_max_diff_f": values.median(),
                    "p90_abs_daily_max_diff_f": values.quantile(0.90),
                }
            )
        if model == "hrrr":
            for split_name, mask in [
                ("horizon_complete", decisions["v6_hrrr_horizon_truncated"].eq(False)),
                ("horizon_truncated", decisions["v6_hrrr_horizon_truncated"].eq(True)),
            ]:
                values = decisions.loc[mask & decisions[diff_col].notna(), diff_col]
                summaries.append(
                    {
                        "family": model,
                        "split": split_name,
                        "count": len(values),
                        "mean_abs_daily_max_diff_f": values.mean(),
                        "median_abs_daily_max_diff_f": values.median(),
                        "p90_abs_daily_max_diff_f": values.quantile(0.90),
                    }
                )
    pd.DataFrame(summaries).to_csv(OUT / "geographic_v2_vs_v6_abs_diff_summary.csv", index=False, float_format="%.6f")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    build_v5_legacy()
    build_geographic_v6()
    print(f"wrote diagnostics to {OUT}")


if __name__ == "__main__":
    main()
