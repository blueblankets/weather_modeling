"""Exploratory diagnostics for prioritizing the next V5 weather feature family.

This is an audit-only analysis.  It consumes frozen V5 OOF predictions and the
hash-bound observation-QC panels used to build the V5 training views.  It does
not fit, score, or promote a candidate weather model.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf
from statsmodels.stats.multitest import multipletests


ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
PRED_PATH = ROOT / "reports/research/intraday_probability_model_v5_operator_residual/predictions.csv.gz"
KEYS = ["station", "event_local_date", "decision_time_utc"]
TZ = {
    "KATL": "America/New_York",
    "KAUS": "America/Chicago",
    "KBOS": "America/New_York",
    "KDEN": "America/Denver",
    "KLAX": "America/Los_Angeles",
    "KMSY": "America/Chicago",
    "KPHX": "America/Phoenix",
    "KSEA": "America/Los_Angeles",
}


def parse_survival(text: str) -> np.ndarray:
    return np.fromstring(str(text), sep="|")


def season(month: int) -> str:
    if month in (12, 1, 2):
        return "DJF_winter"
    if month in (3, 4, 5):
        return "MAM_spring"
    if month in (6, 7, 8):
        return "JJA_summer"
    return "SON_fall"


def solar_regime(value: float) -> str:
    if value < 0:
        return "night_lt_0"
    if value < 15:
        return "low_0_15"
    if value < 45:
        return "mid_15_45"
    return "high_ge_45"


def age_regime(value: float) -> str:
    if value < 2:
        return "lt_2h"
    if value < 4:
        return "2_4h"
    if value < 6:
        return "4_6h"
    return "ge_6h"


def load_frame() -> pd.DataFrame:
    pred = pd.read_csv(PRED_PATH)
    parts: list[pd.DataFrame] = []
    for station in sorted(pred["station"].unique()):
        path = (
            ROOT
            / "data/processed/intraday_probability_observation_qc_v1"
            / station
            / f"panel_{station}_2025-09-01_2026-06-29.csv.gz"
        )
        panel = pd.read_csv(path, low_memory=False).drop_duplicates(KEYS)
        parts.append(panel)
    panel = pd.concat(parts, ignore_index=True)
    frame = pred.merge(panel, on=KEYS, how="left", validate="one_to_one", suffixes=("", "_panel"))
    if len(frame) != len(pred):
        raise AssertionError("panel merge changed frozen V5 OOF row count")

    frame["signed_center_error_f"] = frame["label_max_temp_f"] - frame["v5_location_f"]
    frame["abs_center_error_f"] = frame["signed_center_error_f"].abs()
    frame["v5_crps_f"] = [
        float(np.square(parse_survival(p) - parse_survival(y)).sum())
        for p, y in zip(frame["v5_probabilistic_survival"], frame["target_survival"])
    ]
    frame["date"] = pd.to_datetime(frame["event_local_date"])
    frame["month"] = frame["date"].dt.month.astype(int)
    frame["broad_season"] = frame["month"].map(season)
    frame["day_of_year"] = frame["date"].dt.dayofyear.astype(int)
    frame["doy_sin"] = np.sin(2 * np.pi * frame["day_of_year"] / 365.25)
    frame["doy_cos"] = np.cos(2 * np.pi * frame["day_of_year"] / 365.25)

    decision = pd.to_datetime(frame["decision_time_utc"], utc=True)
    local_hour: list[float] = []
    for station, dt in zip(frame["station"], decision):
        local = dt.tz_convert(TZ[str(station)])
        local_hour.append(local.hour + local.minute / 60.0)
    frame["local_hour"] = local_hour
    frame["local_hour_int"] = np.floor(frame["local_hour"]).astype(int)
    frame["local_hour_sin"] = np.sin(2 * np.pi * frame["local_hour"] / 24.0)
    frame["local_hour_cos"] = np.cos(2 * np.pi * frame["local_hour"] / 24.0)
    frame["solar_regime"] = frame["solar_elevation_deg"].map(solar_regime)

    ages = []
    for model in ("hrrr", "gfs", "gefs"):
        cycle = pd.to_datetime(frame[f"{model}_selected_cycle_utc"], utc=True, errors="coerce")
        age = (decision - cycle).dt.total_seconds() / 3600.0
        frame[f"{model}_forecast_age_h"] = age
        ages.append(age)
    frame["mean_selected_forecast_age_h"] = pd.concat(ages, axis=1).mean(axis=1)
    frame["forecast_age_regime"] = frame["mean_selected_forecast_age_h"].map(age_regime)
    frame["station_fold"] = frame["station"].astype(str) + "_F" + frame["fold_id"].astype(str)
    frame["station_date_block"] = frame["station"].astype(str) + "|" + frame["event_local_date"].astype(str)
    return frame


def factor_summary(frame: pd.DataFrame, factor: str) -> pd.DataFrame:
    """Equal-weight station-date block summaries for one exploratory factor."""
    group_columns = ["station", "event_local_date"]
    if factor not in group_columns:
        group_columns.append(factor)
    block = (
        frame.groupby(group_columns, observed=True, as_index=False)
        .agg(
            signed_center_error_f=("signed_center_error_f", "mean"),
            abs_center_error_f=("abs_center_error_f", "mean"),
            v5_crps_f=("v5_crps_f", "mean"),
        )
    )
    rows = []
    for level, part in block.groupby(factor, observed=True):
        by_station = part.groupby("station", as_index=False).agg(
            signed_center_error_f=("signed_center_error_f", "mean"),
            abs_center_error_f=("abs_center_error_f", "mean"),
            v5_crps_f=("v5_crps_f", "mean"),
        )
        rows.append(
            {
                "factor": factor,
                "level": str(level),
                "station_date_blocks": int(len(part)),
                "stations": int(part["station"].nunique()),
                "signed_center_error_f": float(by_station["signed_center_error_f"].mean()),
                "abs_center_error_f": float(by_station["abs_center_error_f"].mean()),
                "v5_crps_f": float(by_station["v5_crps_f"].mean()),
            }
        )
    return pd.DataFrame(rows)


def clustered_factor_tests(frame: pd.DataFrame, factor: str, outcome: str) -> pd.DataFrame:
    """Cluster-robust contrasts versus the first factor level, Holm adjusted."""
    work = frame.copy()
    work[factor] = work[factor].astype("category")
    model = smf.ols(f"{outcome} ~ C({factor})", work).fit(
        cov_type="cluster", cov_kwds={"groups": work["station_date_block"]}
    )
    rows = []
    for name, estimate in model.params.items():
        if not name.startswith(f"C({factor})"):
            continue
        rows.append(
            {
                "factor": factor,
                "outcome": outcome,
                "contrast": name,
                "estimate": float(estimate),
                "std_error": float(model.bse[name]),
                "p_raw": float(model.pvalues[name]),
            }
        )
    if rows:
        adjusted = multipletests([row["p_raw"] for row in rows], method="holm")[1]
        for row, p_adj in zip(rows, adjusted):
            row["p_holm_within_factor"] = float(p_adj)
    return pd.DataFrame(rows)


def _joint_wald(model, parameter_prefixes: tuple[str, ...]) -> dict[str, float]:
    names = list(model.params.index)
    idx = [
        i
        for i, name in enumerate(names)
        if any(name.startswith(prefix) or name == prefix for prefix in parameter_prefixes)
    ]
    if not idx:
        return {"df": 0.0, "statistic": float("nan"), "p_value": float("nan")}
    r = np.zeros((len(idx), len(names)))
    for row, col in enumerate(idx):
        r[row, col] = 1.0
    test = model.wald_test(r, scalar=True)
    return {
        "df": float(len(idx)),
        "statistic": float(test.statistic),
        "p_value": float(test.pvalue),
    }


def pairwise_categorical_contrasts(
    model, factor: str, levels: list[object], outcome: str
) -> pd.DataFrame:
    """All pairwise treatment-coded contrasts with Holm multiplicity control."""
    names = list(model.params.index)
    rows: list[dict[str, object]] = []
    for i, level_a in enumerate(levels):
        for level_b in levels[i + 1 :]:
            contrast = np.zeros(len(names))
            key_a = f"C({factor})[T.{level_a}]"
            key_b = f"C({factor})[T.{level_b}]"
            if key_a in names:
                contrast[names.index(key_a)] += 1.0
            if key_b in names:
                contrast[names.index(key_b)] -= 1.0
            test = model.t_test(contrast)
            ci = np.asarray(test.conf_int()).reshape(-1, 2)[0]
            rows.append(
                {
                    "outcome": outcome,
                    "factor": factor,
                    "level_a": str(level_a),
                    "level_b": str(level_b),
                    "difference_a_minus_b": float(np.asarray(test.effect).reshape(-1)[0]),
                    "std_error": float(np.asarray(test.sd).reshape(-1)[0]),
                    "ci95_low": float(ci[0]),
                    "ci95_high": float(ci[1]),
                    "p_raw": float(np.asarray(test.pvalue).reshape(-1)[0]),
                }
            )
    if rows:
        adjusted = multipletests([row["p_raw"] for row in rows], method="holm")[1]
        for row, p_adj in zip(rows, adjusted):
            row["p_holm_within_factor_outcome"] = float(p_adj)
    return pd.DataFrame(rows)


def adjusted_seasonality_tests(frame: pd.DataFrame) -> dict[str, object]:
    # January has only one OOF station-date (KLAX 2026-01-31), so it cannot
    # support a month effect.  Exclude it from inferential calendar diagnostics.
    # Keep the original 15-minute OOF decisions but cluster covariance by
    # station-date; this preserves the exact V5 error surface without treating
    # the repeated intraday rows as independent statistical units.
    work = frame[frame["month"].between(2, 6)].copy()
    work["doy_sin"] = np.sin(2 * np.pi * work["day_of_year"] / 365.25)
    work["doy_cos"] = np.cos(2 * np.pi * work["day_of_year"] / 365.25)
    work["local_hour_sin2"] = np.sin(4 * np.pi * work["local_hour"] / 24.0)
    work["local_hour_cos2"] = np.cos(4 * np.pi * work["local_hour"] / 24.0)

    result: dict[str, object] = {
        "aggregation": "original V5 OOF decision rows; cluster covariance by station-date",
        "controls": [
            "station-specific rolling-fold fixed effects",
            "cubic B-spline of solar_elevation_deg (df=5, degree=3)",
            "first local-hour harmonic",
            "second local-hour harmonic",
        ],
        "outcomes": {},
    }
    base = (
        "C(station_fold) + bs(solar_elevation_deg, df=5, degree=3) + "
        "local_hour_sin + local_hour_cos + local_hour_sin2 + local_hour_cos2"
    )
    pairwise_frames: list[pd.DataFrame] = []
    for outcome in ("signed_center_error_f", "abs_center_error_f", "v5_crps_f"):
        month_model = smf.ols(f"{outcome} ~ {base} + C(month)", work).fit(
            cov_type="cluster",
            cov_kwds={"groups": work["station_date_block"], "use_correction": True},
        )
        season_model = smf.ols(f"{outcome} ~ {base} + C(broad_season)", work).fit(
            cov_type="cluster",
            cov_kwds={"groups": work["station_date_block"], "use_correction": True},
        )
        doy_model = smf.ols(f"{outcome} ~ {base} + doy_sin + doy_cos", work).fit(
            cov_type="cluster",
            cov_kwds={"groups": work["station_date_block"], "use_correction": True},
        )
        result["outcomes"][outcome] = {
            "month_joint": _joint_wald(month_model, ("C(month)",)),
            "broad_season_joint": _joint_wald(season_model, ("C(broad_season)",)),
            "day_of_year_sin_cos_joint": _joint_wald(doy_model, ("doy_sin", "doy_cos")),
            "month_model_r2": float(month_model.rsquared),
            "season_model_r2": float(season_model.rsquared),
            "doy_model_r2": float(doy_model.rsquared),
            "month_condition_number": float(np.linalg.cond(month_model.model.exog)),
            "season_condition_number": float(np.linalg.cond(season_model.model.exog)),
            "doy_condition_number": float(np.linalg.cond(doy_model.model.exog)),
        }
        pairwise_frames.append(
            pairwise_categorical_contrasts(
                month_model, "month", sorted(work["month"].unique().tolist()), outcome
            )
        )
        pairwise_frames.append(
            pairwise_categorical_contrasts(
                season_model,
                "broad_season",
                sorted(work["broad_season"].unique().tolist()),
                outcome,
            )
        )

    # Diagnostic only: test each already-materialized current-run temperature
    # residual as an association with remaining V5 signed error, then test
    # whether its association differs by broad season.  This is not a candidate
    # model fit and no predictive score is calculated.
    residual_tests: dict[str, object] = {}
    raw_interaction_ps = []
    residual_names = ["hrrr_obs_error_f", "gfs_obs_error_f"]
    for residual_name in residual_names:
        residual_work = work.dropna(subset=[residual_name]).copy()
        interaction = smf.ols(
            f"signed_center_error_f ~ {base} + {residual_name} * C(broad_season)",
            residual_work,
        ).fit(
            cov_type="cluster",
            cov_kwds={"groups": residual_work["station_date_block"], "use_correction": True},
        )
        interaction_test = _joint_wald(
            interaction, (f"{residual_name}:C(broad_season)",)
        )
        raw_interaction_ps.append(interaction_test["p_value"])
        residual_tests[residual_name] = {
            "rows": int(len(residual_work)),
            "station_dates": int(residual_work["station_date_block"].nunique()),
            "main_residual_slope": float(interaction.params.get(residual_name, np.nan)),
            "main_residual_p": float(interaction.pvalues.get(residual_name, np.nan)),
            "season_interaction_joint": interaction_test,
            "condition_number": float(np.linalg.cond(interaction.model.exog)),
        }
    adjusted = multipletests(raw_interaction_ps, method="holm")[1]
    for name, p_adj in zip(residual_names, adjusted):
        residual_tests[name]["season_interaction_p_holm_across_residuals"] = float(p_adj)
    result["temperature_residual_diagnostics"] = residual_tests
    result["inferential_rows"] = int(len(work))
    result["inferential_station_dates"] = int(work["station_date_block"].nunique())
    pairwise = pd.concat(pairwise_frames, ignore_index=True)
    return result, pairwise


def forecast_age_summary(frame: pd.DataFrame) -> pd.DataFrame:
    rows = []
    specs = {
        "hrrr": [(0, 1, "le_1h"), (1, 2, "1_2h")],
        "gfs": [(3, 6, "3_6h"), (6, 9, "6_9h"), (9, 12, "9_12h")],
        "gefs": [(4, 6, "4_6h"), (6, 9, "6_9h"), (9, 12, "9_12h")],
    }
    for model, bins in specs.items():
        age_col = f"{model}_forecast_age_h"
        for lower, upper, label in bins:
            if model == "hrrr" and label == "le_1h":
                mask = frame[age_col].le(1)
            else:
                mask = frame[age_col].gt(lower) & frame[age_col].le(upper)
            part = frame.loc[mask].copy()
            if part.empty:
                continue
            block = (
                part.groupby(["station", "event_local_date"], as_index=False)
                .agg(
                    signed_center_error_f=("signed_center_error_f", "mean"),
                    abs_center_error_f=("abs_center_error_f", "mean"),
                    v5_crps_f=("v5_crps_f", "mean"),
                )
            )
            rows.append(
                {
                    "model": model,
                    "age_bin": label,
                    "rows": int(len(part)),
                    "station_date_blocks": int(len(block)),
                    "signed_center_error_f": float(block["signed_center_error_f"].mean()),
                    "abs_center_error_f": float(block["abs_center_error_f"].mean()),
                    "v5_crps_f": float(block["v5_crps_f"].mean()),
                    "age_min_h": float(part[age_col].min()),
                    "age_median_h": float(part[age_col].median()),
                    "age_max_h": float(part[age_col].max()),
                }
            )
    return pd.DataFrame(rows)


def coverage_rows(frame: pd.DataFrame) -> pd.DataFrame:
    """Machine-readable coverage of fields physically present in the frozen V5 panel."""
    specs = [
        ("temperature", "raw_observed", "current_temp_f"),
        ("temperature", "obs_minus_forecast_residual", "hrrr_obs_error_f"),
        ("temperature", "obs_minus_forecast_residual", "gfs_obs_error_f"),
        ("temperature", "observed_tendency", "temp_slope_30m"),
        ("temperature", "observed_tendency", "temp_slope_60m"),
        ("dewpoint_humidity", "raw_forecast", "hrrr_supp_dewpoint_f"),
        ("wind_vector", "raw_forecast", "hrrr_supp_u_wind_ms"),
        ("wind_vector", "raw_forecast", "hrrr_supp_v_wind_ms"),
        ("cloud_ceiling", "raw_forecast", "hrrr_supp_cloud_pct"),
    ]
    rows = []
    for family, representation, column in specs:
        rows.append(
            {
                "family": family,
                "representation": representation,
                "column": column,
                "scope": "frozen_V5_OOF_decision_rows",
                "rows": int(len(frame)),
                "nonmissing_rows": int(frame[column].notna().sum()),
                "coverage_fraction": float(frame[column].notna().mean()),
                "stations_with_any": int(frame.loc[frame[column].notna(), "station"].nunique()),
            }
        )
    return pd.DataFrame(rows)


def main() -> None:
    frame = load_frame()
    OUT.mkdir(parents=True, exist_ok=True)
    factor_frames = []
    test_frames = []
    for factor in (
        "station",
        "month",
        "broad_season",
        "solar_regime",
        "local_hour_int",
        "forecast_age_regime",
    ):
        factor_frames.append(factor_summary(frame, factor))
        for outcome in ("signed_center_error_f", "v5_crps_f"):
            test = clustered_factor_tests(frame, factor, outcome)
            if not test.empty:
                test_frames.append(test)
    pd.concat(factor_frames, ignore_index=True).to_csv(
        OUT / "exploratory_error_by_factor.csv", index=False, float_format="%.8f"
    )
    pd.concat(test_frames, ignore_index=True).to_csv(
        OUT / "exploratory_factor_contrasts.csv", index=False, float_format="%.8f"
    )
    coverage_rows(frame).to_csv(OUT / "frozen_panel_coverage.csv", index=False, float_format="%.8f")
    forecast_age_summary(frame).to_csv(
        OUT / "forecast_age_by_model.csv", index=False, float_format="%.8f"
    )

    seasonality, calendar_pairwise = adjusted_seasonality_tests(frame)
    calendar_pairwise.to_csv(
        OUT / "calendar_pairwise_holm.csv", index=False, float_format="%.10f"
    )
    seasonality["data"] = {
        "prediction_rows": int(len(frame)),
        "station_dates": int(frame["station_date_block"].nunique()),
        "stations": int(frame["station"].nunique()),
        "first_oof_date": str(frame["event_local_date"].min()),
        "last_oof_date": str(frame["event_local_date"].max()),
        "months_present": sorted(int(x) for x in frame["month"].unique()),
        "broad_seasons_present": sorted(str(x) for x in frame["broad_season"].unique()),
    }
    (OUT / "seasonality_tests.json").write_text(
        json.dumps(seasonality, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
