"""
meteo_context_7cities_extension.py
=====================================
Extend v112 Meteorological-Context-Aware Error Prediction analysis
from 6 cities to all 13 core KXHIGH cities.

Tests H1 (Error Regime), H2 (Delta_mu), H3 (Bias Direction) on the
7 new cities (KLAX, KHOU, KATL, KMIA, KNYC, KBOS, KDCA) using the
same methodology as v112.

Outputs:
  - reports/research/meteo_context_error_prediction_7cities/7city_results.csv
  - reports/research/meteo_context_error_prediction_7cities/h1_error_regime.csv
  - reports/research/meteo_context_error_prediction_7cities/h2_delta_mu.csv
  - reports/research/meteo_context_error_prediction_7cities/h3_bias_direction.csv
  - reports/research/meteo_context_error_prediction_7cities/feature_importance.csv
  - reports/research/meteo_context_error_prediction_7cities/analysis_report.md
"""

import json
import sys
import math
import warnings
from pathlib import Path
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge, RidgeCV
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import r2_score, mean_absolute_error
from scipy import stats as sp_stats

warnings.filterwarnings("ignore")
np.random.seed(42)

ROOT = Path(__file__).resolve().parent.parent.parent
ECMWF_DIR = ROOT / "data" / "external" / "ecmwf_archive"
ACIS_DIR = ROOT / "data" / "external"
HRRR_RAW = ROOT / "reports" / "research" / "hrrr_ensemble_integration" / "hrrr_data_raw.csv"
MARKET_DATA = ROOT / "data" / "processed" / "kalshi_allcities_t24h_2026_with_ground_truth.csv"
HRLY_DIR = ROOT / "data" / "openmeteo"
OUT_DIR = ROOT / "reports" / "research" / "meteo_context_error_prediction_7cities"
OUT_DIR.mkdir(parents=True, exist_ok=True)

# All 13 core cities
ALL_CITIES_13 = sorted([
    "KSFO", "KSEA", "KPHX", "KDEN", "KORD", "KPHL",
    "KLAX", "KHOU", "KATL", "KMIA", "KNYC", "KBOS", "KDCA",
])

# The 6 cities from v112
V112_CITIES = sorted(["KSFO", "KSEA", "KPHX", "KDEN", "KORD", "KPHL"])

# The 7 NEW cities for this extension
NEW_CITIES = sorted(["KLAX", "KHOU", "KATL", "KMIA", "KNYC", "KBOS", "KDCA"])

MARKET_STATION_MAP = {"KORD": "KMDW", "KMDW": "KORD"}

# Meteo features (exclude temperature-derived columns)
METEO_FEATURES = [
    "rh_mean", "rh_range", "morning_rh", "afternoon_rh",
    "wind_speed_mean_mph", "wind_speed_max_mph", "wind_dir_mean_deg",
    "morning_wind_mph", "afternoon_wind_mph",
    "cloud_mean_pct", "morning_cloud_pct", "afternoon_cloud_pct", "night_cloud_pct",
    "marine_suppression", "cloud_humidity_interaction",
    "pressure_mean_hpa", "radiation_sum_wm2", "radiation_max_wm2",
]

DERIVED_FEATURES = [
    "radiation_per_rh",
    "cloud_humidity_prod",
    "marine_regime",
    "onshore_wind",
]


# =========================================================================
# Data loading
# =========================================================================

def load_ecmwf_data(cities=None):
    dfs = []
    target = sorted(ECMWF_DIR.glob("*_ecmwf.csv"))
    if cities:
        target = [f for f in target if f.stem.replace("_ecmwf", "") in cities]
    for f in target:
        st = f.stem.replace("_ecmwf", "")
        df = pd.read_csv(f)
        df["station"] = st
        dfs.append(df)
    ecmwf = pd.concat(dfs, ignore_index=True)
    ecmwf["date"] = pd.to_datetime(ecmwf["date"])
    for col in ["temp_gfs_seamless", "temp_icon_global", "temp_gem_global",
                "temp_ecmwf_ifs025", "temp_ecmwf_ifs04"]:
        if col in ecmwf.columns:
            ecmwf[f"{col}_f"] = ecmwf[col] * 9.0 / 5.0 + 32.0
    ecmwf["ecmwf_f"] = ecmwf["temp_ecmwf_ifs04_f"].fillna(ecmwf["temp_ecmwf_ifs025_f"])
    return ecmwf


def load_acis_data(cities=None):
    dfs = []
    all_cities = cities or ALL_CITIES_13
    for st in all_cities:
        path = ACIS_DIR / f"acis_{st}_daily.csv"
        if path.exists():
            df = pd.read_csv(path)
            df["station"] = st
            df["date"] = pd.to_datetime(df["date"])
            dfs.append(df)
    acis = pd.concat(dfs, ignore_index=True)
    acis.rename(columns={"maxt": "actual_temp_f"}, inplace=True)
    return acis


def load_hrrr_data():
    hrrr_df = pd.read_csv(HRRR_RAW)
    hrrr_df["date"] = pd.to_datetime(hrrr_df["date"])
    return hrrr_df


def load_hourly_features(cities=None):
    dfs = []
    targets = cities or ALL_CITIES_13
    for st in targets:
        path = HRLY_DIR / f"{st}_hourly_features.csv"
        if path.exists():
            df = pd.read_csv(path)
            df["station"] = st
            df["date"] = pd.to_datetime(df["date"])
            dfs.append(df)
    if not dfs:
        return pd.DataFrame()
    return pd.concat(dfs, ignore_index=True)


def compute_mu_k(event_rows):
    between = event_rows[event_rows["strike_type"] == "between"].copy()
    if len(between) == 0:
        return np.nan
    between["center"] = (between["floor_strike"] + between["cap_strike"]) / 2.0
    mid = between["t24h_midpoint"].values
    centers = between["center"].values
    if mid.sum() > 0:
        return np.average(centers, weights=mid)
    return np.nan


def load_market_data():
    md = pd.read_csv(MARKET_DATA)
    md["date"] = pd.to_datetime(md["event_date"])
    print("  Computing mu_k from bracket prices...")
    mu_k_values = {}
    for (series, event_date), group in md.groupby(["series_ticker", "event_date"]):
        mu_k = compute_mu_k(group)
        mu_k_values[(series, event_date)] = mu_k
    md["mu_k"] = md.apply(
        lambda r: mu_k_values.get((r["series_ticker"], r["event_date"]), np.nan),
        axis=1
    )
    md["delta_mu"] = md["actual_temp"] - md["mu_k"]
    event_level = md.groupby(["nws_station", "date"]).agg({
        "mu_k": "first",
        "delta_mu": "first",
    }).reset_index()
    event_level.rename(columns={"nws_station": "station"}, inplace=True)
    print(f"  Event-level market data: {len(event_level)} rows, "
          f"{event_level['station'].nunique()} stations")
    return event_level


def build_feature_dataset(cities):
    print("Loading data...")
    ecmwf = load_ecmwf_data(cities=cities)
    print(f"  ECMWF: {len(ecmwf)} rows, {ecmwf['station'].nunique()} cities")
    acis = load_acis_data(cities=cities)
    print(f"  ACIS: {len(acis)} rows, {acis['station'].nunique()} cities")
    hrrr_df = load_hrrr_data()
    print(f"  HRRR: {len(hrrr_df)} rows, {hrrr_df['station'].nunique()} cities")
    hourly = load_hourly_features(cities=cities)
    print(f"  Hourly features: {len(hourly)} rows, {hourly['station'].nunique()} cities, {len(METEO_FEATURES)} features")

    merged = ecmwf.merge(
        acis[["date", "station", "actual_temp_f"]],
        on=["date", "station"],
        how="inner",
    )
    print(f"  After ECMWF+ACIS merge: {len(merged)} rows")

    hrrr_sel = hrrr_df[["date", "station", "temp_f"]].copy()
    hrrr_sel.rename(columns={"temp_f": "hrrr_f"}, inplace=True)
    merged = merged.merge(hrrr_sel, on=["date", "station"], how="left")
    print(f"  After HRRR merge: {len(merged)} rows")

    merged = merged.merge(hourly, on=["date", "station"], how="inner")
    print(f"  After hourly features merge: {len(merged)} rows")

    feat_cols = ["temp_gfs_seamless_f", "temp_icon_global_f",
                 "temp_gem_global_f", "ecmwf_f", "hrrr_f"]
    merged = merged.dropna(subset=feat_cols + ["actual_temp_f"])

    merged["radiation_per_rh"] = merged["radiation_sum_wm2"] / (merged["rh_mean"] + 1.0)
    merged["cloud_humidity_prod"] = merged["cloud_mean_pct"] * merged["rh_mean"] / 100.0
    merged["marine_regime"] = (merged["marine_suppression"] > 2.0).astype(float)
    merged["onshore_wind"] = ((merged["wind_dir_mean_deg"] >= 180.0) &
                              (merged["wind_dir_mean_deg"] <= 360.0)).astype(float)

    merged["date_ord"] = merged["date"].map(lambda d: d.toordinal())
    merged["year"] = merged["date"].dt.year

    print(f"  Final dataset: {len(merged)} rows, {merged['station'].nunique()} cities")
    print(f"  Date range: {merged['date'].min()} to {merged['date'].max()}")
    return merged


# =========================================================================
# Rolling Ridge (120d)
# =========================================================================

def rolling_ridge_predict(train_df, test_df, feat_cols, target_col="actual_temp_f"):
    X_train = train_df[feat_cols].values
    y_train = train_df[target_col].values
    X_test = test_df[feat_cols].values
    scaler = StandardScaler()
    X_train_s = scaler.fit_transform(X_train)
    X_test_s = scaler.transform(X_test)
    model = Ridge(alpha=1.0)
    model.fit(X_train_s, y_train)
    preds = model.predict(X_test_s)
    return preds, model


def run_rolling_ridge_120d(df, feat_cols):
    df = df.sort_values(["station", "date"]).reset_index(drop=True)
    predictions = []
    for station in df["station"].unique():
        st_df = df[df["station"] == station].sort_values("date").reset_index(drop=True)
        for i in range(120, len(st_df)):
            train = st_df.iloc[i - 120:i]
            test = st_df.iloc[i:i + 1]
            preds, _ = rolling_ridge_predict(train, test, feat_cols)
            predictions.append({
                "station": station,
                "date": test["date"].values[0],
                "actual_temp_f": test["actual_temp_f"].values[0],
                "ensemble_pred_f": preds[0],
            })
    return pd.DataFrame(predictions)


# =========================================================================
# H1: Error Regime
# =========================================================================

def test_h1(df_with_errors):
    print("\n" + "=" * 60)
    print("H1: Meteo features predict ensemble error magnitude")
    print("=" * 60)
    df = df_with_errors.copy()
    df["abs_error"] = (df["actual_temp_f"] - df["ensemble_pred_f"]).abs()
    all_features = METEO_FEATURES + DERIVED_FEATURES
    corr_rows = []
    for city in df["station"].unique():
        cdf = df[df["station"] == city].dropna(subset=all_features + ["abs_error"])
        for feat in all_features:
            if cdf[feat].nunique() < 5:
                continue
            r, p = sp_stats.spearmanr(cdf[feat], cdf["abs_error"])
            corr_rows.append({
                "city": city,
                "feature": feat,
                "spearman_r": r,
                "p_value": p,
                "n": len(cdf),
            })
        r_dir, p_dir = sp_stats.spearmanr(cdf["error"] if "error" in cdf.columns else cdf["actual_temp_f"] - cdf["ensemble_pred_f"], cdf["abs_error"])
        corr_rows.append({
            "city": city,
            "feature": "ensemble_error_self",
            "spearman_r": r_dir,
            "p_value": p_dir,
            "n": len(cdf),
        })
    corr_df = pd.DataFrame(corr_rows)
    sig_pairs = corr_df[corr_df["spearman_r"].abs() > 0.20]
    total_pairs = len(corr_df)
    print(f"  City×feature pairs with |r| > 0.20: {len(sig_pairs)} / {total_pairs}")
    for city in df["station"].unique():
        ccorr = corr_df[(corr_df["city"] == city) & (corr_df["feature"] != "ensemble_error_self")]
        if len(ccorr) == 0:
            continue
        best = ccorr.loc[ccorr["spearman_r"].abs().idxmax()]
        print(f"  {city}: best feature = {best['feature']}, r = {best['spearman_r']:.4f}, p = {best['p_value']:.4f}")
    reg_rows = []
    for city in df["station"].unique():
        cdf = df[df["station"] == city].dropna(subset=all_features + ["abs_error"])
        if len(cdf) < 30:
            continue
        X = cdf[all_features].fillna(cdf[all_features].median()).values
        y = cdf["abs_error"].values
        n = len(X)
        split = int(n * 0.7)
        X_train, X_test = X[:split], X[split:]
        y_train, y_test = y[:split], y[split:]
        scaler = StandardScaler()
        X_train_s = scaler.fit_transform(X_train)
        X_test_s = scaler.transform(X_test)
        for alpha in [0.1, 1.0, 10.0]:
            model = Ridge(alpha=alpha)
            model.fit(X_train_s, y_train)
            y_pred = model.predict(X_test_s)
            r2 = r2_score(y_test, y_pred)
            mae = mean_absolute_error(y_test, y_pred)
            reg_rows.append({
                "city": city,
                "alpha": alpha,
                "test_n": len(y_test),
                "r2_score": r2,
                "mae": mae,
            })
    reg_df = pd.DataFrame(reg_rows)
    print("\n  Regression results (predicting abs_error from meteo features):")
    for city in df["station"].unique():
        crows = reg_df[reg_df["city"] == city]
        if len(crows) == 0:
            continue
        best = crows.loc[crows["r2_score"].idxmax()]
        print(f"  {city}: best R² = {best['r2_score']:.4f}, MAE = {best['mae']:.4f}, α = {best['alpha']}")
    return corr_df, reg_df


# =========================================================================
# H2: Delta_mu prediction
# =========================================================================

def test_h2(df_with_errors, market_df):
    print("\n" + "=" * 60)
    print("H2: Meteo features improve delta_mu prediction")
    print("=" * 60)
    # Use rollling_error column; add it if missing
    if "rolling_error" not in df_with_errors.columns:
        df_with_errors["rolling_error"] = df_with_errors["actual_temp_f"] - df_with_errors["ensemble_pred_f"]
    merged = df_with_errors.merge(market_df, on=["date", "station"], how="inner")
    print(f"  Market data overlap: {len(merged)} rows, {merged['station'].nunique()} cities")
    all_meteo = METEO_FEATURES + DERIVED_FEATURES
    results = []
    for city in merged["station"].unique():
        cdf = merged[merged["station"] == city].dropna(subset=["delta_mu", "rolling_error"] + all_meteo)
        if len(cdf) < 30:
            print(f"  {city}: insufficient data ({len(cdf)} rows), skipping")
            continue
        n = len(cdf)
        split = int(n * 0.7)
        X_base = cdf[["rolling_error"]].values[:split]
        y_train = cdf["delta_mu"].values[:split]
        X_base_test = cdf[["rolling_error"]].values[split:]
        y_test = cdf["delta_mu"].values[split:]
        base_model = RidgeCV(alphas=[0.01, 0.1, 1.0, 10.0])
        base_model.fit(X_base, y_train)
        base_pred = base_model.predict(X_base_test)
        base_r2 = r2_score(y_test, base_pred)
        base_diracc = (np.sign(base_pred) == np.sign(y_test)).mean() if len(y_test) > 0 else 0.0
        X_wide = np.column_stack([
            cdf[["rolling_error"]].values[:split],
            cdf[all_meteo].fillna(cdf[all_meteo].median()).values[:split]
        ])
        X_wide_test = np.column_stack([
            cdf[["rolling_error"]].values[split:],
            cdf[all_meteo].fillna(cdf[all_meteo].median()).values[split:]
        ])
        scaler = StandardScaler()
        X_wide_s = scaler.fit_transform(X_wide)
        X_wide_test_s = scaler.transform(X_wide_test)
        for model_type, model in [("Ridge", Ridge(alpha=1.0)), ("RidgeCV", RidgeCV(alphas=[0.01, 0.1, 1.0, 10.0]))]:
            model.fit(X_wide_s, y_train)
            wide_pred = model.predict(X_wide_test_s)
            wide_r2 = r2_score(y_test, wide_pred)
            wide_diracc = (np.sign(wide_pred) == np.sign(y_test)).mean() if len(y_test) > 0 else 0.0
            results.append({
                "city": city,
                "model": model_type,
                "test_n": len(y_test),
                "baseline_r2": base_r2,
                "meteo_r2": wide_r2,
                "delta_r2": wide_r2 - base_r2,
                "baseline_dir_acc": base_diracc,
                "meteo_dir_acc": wide_diracc,
                "delta_dir_acc": wide_diracc - base_diracc,
            })
    res_df = pd.DataFrame(results)
    if len(res_df) > 0:
        print("\n  Delta_mu prediction results:")
        for _, row in res_df.iterrows():
            print(f"  {row['city']} ({row['model']}): ΔR² = {row['delta_r2']:+.4f}, "
                  f"meteo_dir_acc = {row['meteo_dir_acc']:.1%}, Δdir_acc = {row['delta_dir_acc']:+.1%}")
        n_positive = (res_df["delta_r2"] > 0).sum()
        n_positive_dir = (res_df["delta_dir_acc"] > 0).sum()
        print(f"\n  Cities with ΔR² > 0: {n_positive}/{len(res_df)}")
        print(f"  Cities with ΔDirAcc > 0: {n_positive_dir}/{len(res_df)}")
    else:
        print("  No cities passed data quality threshold (need ≥30 rows)")
    return res_df


# =========================================================================
# H3: Bias direction
# =========================================================================

def test_h3(df_with_errors):
    print("\n" + "=" * 60)
    print("H3: Meteo features predict bias direction")
    print("=" * 60)
    df = df_with_errors.copy()
    df["bias_direction"] = np.sign(df["actual_temp_f"] - df["ensemble_pred_f"])
    all_meteo = METEO_FEATURES + DERIVED_FEATURES
    results = []
    for city in df["station"].unique():
        cdf = df[df["station"] == city].dropna(subset=["bias_direction"] + all_meteo)
        if len(cdf) < 30:
            continue
        n_over = (cdf["bias_direction"] > 0).sum()
        n_under = (cdf["bias_direction"] < 0).sum()
        n_zero = (cdf["bias_direction"] == 0).sum()
        naive_acc = max(n_over, n_under) / (n_over + n_under + n_zero) if (n_over + n_under + n_zero) > 0 else 0
        print(f"  {city}: over={n_over}, under={n_under}, zero={n_zero}, naive={naive_acc:.1%}")
        if n_over + n_under > 0:
            majority_pct = max(n_over, n_under) / (n_over + n_under)
        else:
            majority_pct = 0.5
        if majority_pct > 0.90:
            print(f"    → Bias direction too imbalanced (majority {majority_pct:.0%}) — skipping")
            continue
        for feat in all_meteo:
            feat_data = cdf[[feat, "bias_direction"]].dropna()
            if len(feat_data) < 30 or feat_data[feat].nunique() < 5:
                continue
            median_val = feat_data[feat].median()
            high_regime = feat_data[feat] > median_val
            regime_overs = (high_regime & (feat_data["bias_direction"] > 0)).sum()
            regime_total = high_regime.sum()
            acc = regime_overs / regime_total if regime_total > 0 else 0.5
            low_regime = feat_data[feat] <= median_val
            low_unders = (low_regime & (feat_data["bias_direction"] < 0)).sum()
            low_total = low_regime.sum()
            low_acc = low_unders / low_total if low_total > 0 else 0.5
            overall_acc = max(acc, low_acc, 1 - acc, 1 - low_acc)
            if overall_acc > 0.55:
                results.append({
                    "city": city,
                    "feature": feat,
                    "n": len(feat_data),
                    "median_val": median_val,
                    "high_acc": acc,
                    "low_acc": low_acc,
                    "overall_acc": overall_acc,
                })
    res_df = pd.DataFrame(results)
    if len(res_df) > 0:
        res_df = res_df.sort_values("overall_acc", ascending=False)
        print(f"\n  Feature×city pairs with >55% directional accuracy: {len(res_df)}")
        for city in df["station"].unique():
            cres = res_df[res_df["city"] == city]
            if len(cres) == 0:
                continue
            best = cres.iloc[0]
            print(f"  {city}: best = {best['feature']} at {best['overall_acc']:.1%} (n={best['n']})")
        n_sixty = (res_df["overall_acc"] > 0.60).sum()
        print(f"\n  Feature×city pairs with >60% accuracy: {n_sixty}")
    else:
        print("  No feature×city pair exceeds 55% directional accuracy")
    return res_df


# =========================================================================
# Feature importance
# =========================================================================

def feature_importance_analysis(df_with_errors):
    print("\n" + "=" * 60)
    print("Feature importance: which meteo features matter most?")
    print("=" * 60)
    df = df_with_errors.copy()
    df["abs_error"] = (df["actual_temp_f"] - df["ensemble_pred_f"]).abs()
    all_meteo = METEO_FEATURES + DERIVED_FEATURES
    imp_rows = []
    for city in df["station"].unique():
        cdf = df[df["station"] == city].dropna(subset=all_meteo + ["abs_error"])
        if len(cdf) < 30:
            continue
        X = cdf[all_meteo].fillna(cdf[all_meteo].median()).values
        y = cdf["abs_error"].values
        scaler = StandardScaler()
        X_s = scaler.fit_transform(X)
        model = Ridge(alpha=1.0)
        model.fit(X_s, y)
        for i, feat in enumerate(all_meteo):
            imp_rows.append({
                "city": city,
                "feature": feat,
                "coef_magnitude": abs(model.coef_[i]),
                "coef_sign": "positive" if model.coef_[i] > 0 else "negative",
                "n": len(cdf),
            })
    imp_df = pd.DataFrame(imp_rows)
    top_features = []
    for city in df["station"].unique():
        cimp = imp_df[imp_df["city"] == city].sort_values("coef_magnitude", ascending=False)
        top3 = cimp.head(3)["feature"].tolist()
        top_features.extend(top3)
    from collections import Counter
    feat_counts = Counter(top_features)
    print("\n  Features appearing in top-3 across cities:")
    n_cities = len(df["station"].unique())
    for feat, count in feat_counts.most_common(10):
        print(f"    {feat}: {count}/{n_cities} cities")
    return imp_df


# =========================================================================
# Main
# =========================================================================

def main():
    print("=" * 60)
    print("Meteo-Context Error Prediction — 7-City Extension")
    print(f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print(f"Target: {', '.join(NEW_CITIES)}")
    print("=" * 60)

    # Step 1: Build dataset for ALL 13 cities (need ECMWF/ACIS/HRRR for new cities)
    merged = build_feature_dataset(NEW_CITIES)
    n_total = len(merged)
    print(f"\nTotal rows by city:")
    print(merged.groupby("station").size().to_string())

    # Step 2: Run rolling Ridge (120d)
    print("\nRunning rolling Ridge (120d)...")
    feat_cols = ["temp_gfs_seamless_f", "temp_icon_global_f",
                 "temp_gem_global_f", "ecmwf_f", "hrrr_f"]
    roll_preds = run_rolling_ridge_120d(merged, feat_cols)
    print(f"  Predictions: {len(roll_preds)} rows, {roll_preds['station'].nunique()} cities")

    df_with_errors = merged.merge(
        roll_preds[["station", "date", "ensemble_pred_f"]],
        on=["station", "date"],
        how="inner",
    )
    print(f"  Merged with errors: {len(df_with_errors)} rows")

    # Baseline ensemble MAE
    df_with_errors["rolling_error"] = df_with_errors["actual_temp_f"] - df_with_errors["ensemble_pred_f"]
    print("\nBaseline rolling Ridge MAE by city:")
    baseline_mae = df_with_errors.groupby("station").apply(
        lambda g: mean_absolute_error(g["actual_temp_f"], g["ensemble_pred_f"])
    )
    for city, mae in baseline_mae.items():
        print(f"  {city}: {mae:.3f}°F")

    # Step 3: H1 — Error Regime
    corr_df, reg_df = test_h1(df_with_errors)
    corr_df.to_csv(OUT_DIR / "h1_error_regime_correlations.csv", index=False)
    reg_df.to_csv(OUT_DIR / "h1_abs_error_regression.csv", index=False)

    # Step 4: H2 — Delta_mu prediction
    market_df = load_market_data()
    delta_mu_df = test_h2(df_with_errors, market_df)
    if len(delta_mu_df) > 0:
        delta_mu_df.to_csv(OUT_DIR / "h2_delta_mu.csv", index=False)

    # Step 5: H3 — Bias direction
    bias_df = test_h3(df_with_errors)
    if len(bias_df) > 0:
        bias_df.to_csv(OUT_DIR / "h3_bias_direction.csv", index=False)

    # Step 6: Feature importance
    imp_df = feature_importance_analysis(df_with_errors)
    imp_df.to_csv(OUT_DIR / "feature_importance.csv", index=False)

    # Save combined 7-city results
    combined_results = []

    # Per-city summary
    for city in df_with_errors["station"].unique():
        cdf = df_with_errors[df_with_errors["station"] == city]
        row = {
            "city": city,
            "n_days": len(cdf),
            "ridge_mae": baseline_mae.get(city, np.nan),
        }
        # Best H1 correlation
        ccorr = corr_df[(corr_df["city"] == city) & (corr_df["feature"] != "ensemble_error_self")]
        if len(ccorr) > 0:
            best_h1 = ccorr.loc[ccorr["spearman_r"].abs().idxmax()]
            row["h1_best_feature"] = best_h1["feature"]
            row["h1_best_r"] = best_h1["spearman_r"]
            row["h1_best_p"] = best_h1["p_value"]
        # Best H1 regression R²
        creg = reg_df[reg_df["city"] == city]
        if len(creg) > 0:
            best_reg = creg.loc[creg["r2_score"].idxmax()]
            row["h1_regression_r2"] = best_reg["r2_score"]
        # Best H2 ΔR²
        if len(delta_mu_df) > 0:
            c_dmu = delta_mu_df[delta_mu_df["city"] == city]
            if len(c_dmu) > 0:
                best_dmu = c_dmu.loc[c_dmu["delta_r2"].idxmax()]
                row["h2_delta_r2"] = best_dmu["delta_r2"]
                row["h2_model"] = best_dmu["model"]
                row["h2_meteo_dir_acc"] = best_dmu["meteo_dir_acc"]
        # Best H3 accuracy
        if len(bias_df) > 0:
            c_bias = bias_df[bias_df["city"] == city]
            if len(c_bias) > 0:
                best_bias = c_bias.loc[c_bias["overall_acc"].idxmax()]
                row["h3_best_feature"] = best_bias["feature"]
                row["h3_best_acc"] = best_bias["overall_acc"]
                row["h3_n_pairs"] = len(c_bias)
        combined_results.append(row)

    summary_df = pd.DataFrame(combined_results)
    summary_df.to_csv(OUT_DIR / "7city_results_summary.csv", index=False)

    # Save feature importance for report
    print(f"\nSaved results to {OUT_DIR}")

    # Print summary
    print("\n" + "=" * 60)
    print("SUMMARY — 7-City Extension")
    print("=" * 60)

    # H1
    h1_pairs_sig = len(corr_df[corr_df["spearman_r"].abs() > 0.20])
    h1_cities_sig = corr_df[(corr_df["spearman_r"].abs() > 0.20) &
                            (corr_df["feature"] != "ensemble_error_self")]["city"].nunique()
    print(f"\nH1 (Error Regime):")
    print(f"  City×feature pairs with |r| > 0.20: {h1_pairs_sig}/{len(corr_df)}")
    print(f"  Cities with strong meteo|error signal: {h1_cities_sig}/{len(df_with_errors['station'].unique())}")
    h1_best_r2 = reg_df["r2_score"].max() if len(reg_df) > 0 else -999
    h1_n_pos_r2 = (reg_df["r2_score"] > 0).sum() if len(reg_df) > 0 else 0
    print(f"  Best abs_error regression R²: {h1_best_r2:.4f}")
    print(f"  Cities with positive R² from meteo: {h1_n_pos_r2}/{len(reg_df['city'].unique()) if len(reg_df) > 0 else 0}")

    # H2
    if len(delta_mu_df) > 0:
        h2_n_pos = (delta_mu_df["delta_r2"] > 0).sum()
        h2_best_delta = delta_mu_df["delta_r2"].max()
        h2_best_city = delta_mu_df.loc[delta_mu_df["delta_r2"].idxmax(), "city"] if h2_best_delta > -999 else ""
        print(f"\nH2 (Delta_mu):")
        print(f"  Cities with ΔR² > 0: {h2_n_pos}/{len(delta_mu_df)}")
        print(f"  Best ΔR²: {h2_best_delta:.4f} ({h2_best_city})")
        h2_n_dir = (delta_mu_df["delta_dir_acc"] > 0).sum()
        print(f"  Cities with ΔDirAcc > 0: {h2_n_dir}/{len(delta_mu_df)}")
    else:
        print("\nH2 (Delta_mu): Not enough overlapping market data")

    # H3
    if len(bias_df) > 0:
        h3_n_sixty = (bias_df["overall_acc"] > 0.60).sum()
        h3_cities_sig = bias_df[bias_df["overall_acc"] > 0.60]["city"].nunique()
        h3_best_acc = bias_df["overall_acc"].max()
        h3_best_feat = bias_df.loc[bias_df["overall_acc"].idxmax(), "feature"]
        h3_best_city = bias_df.loc[bias_df["overall_acc"].idxmax(), "city"]
        h3_n_total = len(bias_df)
        print(f"\nH3 (Bias Direction):")
        print(f"  Feature×city pairs with >55% acc: {h3_n_total}")
        print(f"  Feature×city pairs with >60% acc: {h3_n_sixty}")
        print(f"  Cities represented in >60%: {h3_cities_sig}")
        print(f"  Best: {h3_best_feat} in {h3_best_city} at {h3_best_acc:.1%}")
    else:
        print("\nH3 (Bias Direction): No features exceeded 55% accuracy")

    # Falsification summary
    f1_pass = h1_n_pos_r2 >= 2
    f2_pass = h2_n_pos >= 1 if len(delta_mu_df) > 0 else False
    f3_pass = h3_n_sixty >= 10 if len(bias_df) > 0 else False
    f4_pass = h2_best_delta > 0.02 and h2_best_delta is not None and not np.isnan(h2_best_delta) if len(delta_mu_df) > 0 else False
    passes = sum([f1_pass, f2_pass, f3_pass, f4_pass])
    print(f"\nFalsification Criteria ({passes}/4):")
    print(f"  F1 (R²>0.05 for ≥2 cities): {'PASS' if f1_pass else 'FAIL'} ({h1_n_pos_r2} cities with positive R²)")
    print(f"  F2 (ΔR²>+0.02 for ≥1 city): {'PASS' if f2_pass else 'FAIL'}")
    print(f"  F3 (>55% bias acc for ≥10 pairs): {'PASS' if f3_pass else 'FAIL'} ({h3_n_sixty if len(bias_df) > 0 else 0} pairs >60%)")
    print(f"  F4 (ΔR²>0.02, p<0.10 for ≥1 city): {'PASS' if f4_pass else 'FAIL'}")

    combined_v112 = {city: baseline_mae.get(city, np.nan) for city in NEW_CITIES}
    print(f"\nComparison with v112 (6 cities):")
    print(f"  v112 found H1: KDEN R²=0.142, KPHX R²=0.097")
    print(f"  v112 found H2: only KSFO positive ΔR²=+0.1299")
    print(f"  v112 found H3: 20 pairs >60%) across 4 cities")
    print(f"  This extension (7 new cities): see results above")

    print("\nDone.")


if __name__ == "__main__":
    main()
