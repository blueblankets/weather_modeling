"""
ensemble_to_market_error_transfer.py
======================================
Test whether recent ensemble prediction errors predict the market's
implied temperature error (delta_mu), using lagged error features
and gradient-boosted trees vs Ridge.

Outputs in reports/research/ensemble_to_market_error_transfer/
"""
import json, sys, math, warnings
from pathlib import Path
from datetime import datetime, timedelta
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge, RidgeCV
from sklearn.preprocessing import StandardScaler
from scipy import stats as sp_stats
from collections import defaultdict
warnings.filterwarnings("ignore")
np.random.seed(42)

ROOT = Path("E:/Projects/kalshi_weather_agent_loops")
ECMWF_DIR = ROOT / "data" / "external" / "ecmwf_archive"
ACIS_DIR = ROOT / "data" / "external"
HRRR_RAW = ROOT / "reports" / "research" / "hrrr_ensemble_integration" / "hrrr_data_raw.csv"
MARKET_DATA = ROOT / "data" / "processed" / "kalshi_allcities_t24h_2026_with_ground_truth.csv"
SIGMA_PATH = ROOT / "strategies" / "weather_modeling" / "section_c_sigma_estimates.json"
OUT_DIR = ROOT / "reports" / "research" / "ensemble_to_market_error_transfer"
OUT_DIR.mkdir(parents=True, exist_ok=True)

ALL_CITIES = sorted([
    "KLAX", "KBOS", "KDCA", "KATL", "KSFO", "KNYC", "KPHL",
    "KHOU", "KPHX", "KMIA", "KDEN", "KSEA", "KORD",
])

MARKET_CITY_TO_STATION = {
    "Los Angeles": "KLAX", "Miami": "KMIA", "Atlanta": "KATL",
    "Boston": "KBOS", "Washington DC": "KDCA", "New York City": "KNYC",
    "Phoenix": "KPHX", "San Francisco": "KSFO", "Philadelphia": "KPHL",
    "Houston": "KHOU", "Denver": "KDEN", "Seattle": "KSEA",
    "Chicago": "KORD",
}

ROLLING_WINDOW = 120

# =========================================================================
# 1. Data Loading
# =========================================================================

def load_ecmwf_all():
    dfs = []
    for f in sorted(ECMWF_DIR.glob("*_ecmwf.csv")):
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

def load_acis():
    dfs = []
    for st in ALL_CITIES:
        path = ACIS_DIR / f"acis_{st}_daily.csv"
        if path.exists():
            df = pd.read_csv(path)
            df["station"] = st
            df["date"] = pd.to_datetime(df["date"])
            dfs.append(df)
    acis = pd.concat(dfs, ignore_index=True)
    acis.rename(columns={"maxt": "actual_temp_f"}, inplace=True)
    return acis

def load_hrrr():
    hrrr = pd.read_csv(HRRR_RAW)
    hrrr["date"] = pd.to_datetime(hrrr["date"])
    hrrr.rename(columns={"temp_f": "hrrr_f"}, inplace=True)
    return hrrr

def build_feature_ds():
    ecmwf = load_ecmwf_all()
    acis = load_acis()
    hrrr = load_hrrr()
    merged = ecmwf.merge(
        acis[["date", "station", "actual_temp_f"]],
        on=["date", "station"], how="inner",
    )
    hrrr_sel = hrrr[["date", "station", "hrrr_f"]]
    merged = merged.merge(hrrr_sel, on=["date", "station"], how="left")
    feat_cols = ["temp_gfs_seamless_f", "temp_icon_global_f",
                 "temp_gem_global_f", "ecmwf_f", "hrrr_f"]
    merged = merged.dropna(subset=feat_cols + ["actual_temp_f"])
    merged["date_ord"] = merged["date"].map(lambda d: d.toordinal())
    print(f"  Feature dataset: {len(merged)} rows, {merged['station'].nunique()} cities")
    print(f"  Date range: {merged['date'].min().date()} to {merged['date'].max().date()}")
    return merged, feat_cols

def compute_mu_k_prob_weighted(event_df):
    """Probability-weighted mean mu_k from bracket prices (pw_mean method)."""
    total_weight = 0
    weighted_sum = 0
    for _, r in event_df.iterrows():
        midpoint = r["t24h_midpoint"]
        if pd.isna(midpoint) or midpoint <= 0:
            continue
        stype = str(r.get("strike_type", "")).strip()
        if stype == "between":
            floor, cap = r.get("floor_strike"), r.get("cap_strike")
            if pd.notna(floor) and pd.notna(cap):
                bracket_center = (floor + cap) / 2
                weighted_sum += bracket_center * midpoint
                total_weight += midpoint
        elif stype == "greater":
            floor = r.get("floor_strike")
            if pd.notna(floor):
                weighted_sum += (floor + 0.5) * midpoint
                total_weight += midpoint
        elif stype == "less":
            cap = r.get("cap_strike")
            if pd.notna(cap):
                weighted_sum += (cap - 0.5) * midpoint
                total_weight += midpoint
    if total_weight > 0:
        return weighted_sum / total_weight
    return None

def load_market_data():
    kdf = pd.read_csv(MARKET_DATA)
    kdf["event_date"] = pd.to_datetime(kdf["event_date"])
    mu_k_records = []
    for (city, event_date), grp in kdf.groupby(["city", "event_date"]):
        mu_k = compute_mu_k_prob_weighted(grp)
        if mu_k is not None:
            actual_temp = grp["actual_temp"].iloc[0]
            mu_k_records.append({
                "city": city,
                "event_date": event_date,
                "mu_k": mu_k,
                "actual_temp": actual_temp,
                "nws_station": grp["nws_station"].iloc[0],
                "delta_mu": actual_temp - mu_k,
            })
    mu_df = pd.DataFrame(mu_k_records)
    mu_df["station"] = mu_df["city"].map(MARKET_CITY_TO_STATION)
    print(f"  Market data: {len(mu_df)} events, {mu_df['city'].nunique()} cities")
    print(f"  Mean |delta_mu|: {mu_df['delta_mu'].abs().mean():.2f}F")
    return mu_df

# =========================================================================
# 2. Rolling Ridge Predictions with Residual Tracking
# =========================================================================

def predict_rolling_with_residuals(feature_ds, station, feat_cols, window_days=120):
    city_ds = feature_ds[feature_ds["station"] == station].sort_values("date").copy()
    results = []
    for i in range(len(city_ds)):
        target_row = city_ds.iloc[i]
        target_date = target_row["date"]
        window_start = target_date - timedelta(days=window_days)
        train_set = city_ds[(city_ds["date"] >= window_start) & (city_ds["date"] < target_date)]
        if len(train_set) < 20:
            feat_vals = target_row[feat_cols].values.astype(float)
            if np.all(np.isfinite(feat_vals)):
                pred = float(np.nanmean(feat_vals))
            else:
                pred = np.nan
        else:
            X_train = train_set[feat_cols].values
            y_train = train_set["actual_temp_f"].values
            X_mean = X_train.mean(axis=0)
            X_std = X_train.std(axis=0)
            X_std[X_std == 0] = 1
            X_train_s = (X_train - X_mean) / X_std
            best_alpha, best_score = 1.0, -np.inf
            for ac in [0.1, 0.5, 1.0, 5.0, 10.0, 50.0, 100.0]:
                ridge = Ridge(alpha=ac)
                split = int(len(X_train_s) * 0.8)
                ridge.fit(X_train_s[:split], y_train[:split])
                score = ridge.score(X_train_s[split:], y_train[split:])
                if score > best_score:
                    best_score = score
                    best_alpha = ac
            ridge = Ridge(alpha=best_alpha)
            ridge.fit(X_train_s, y_train)
            X_test = target_row[feat_cols].values.reshape(1, -1)
            X_test_s = (X_test - X_mean) / X_std
            pred = float(ridge.predict(X_test_s)[0])
        actual = target_row["actual_temp_f"]
        residual = actual - pred if np.isfinite(pred) else np.nan
        results.append({
            "date": target_date,
            "station": station,
            "actual_temp_f": actual,
            "rolling_pred_f": pred if np.isfinite(pred) else np.nan,
            "ensemble_error": residual if np.isfinite(residual) else np.nan,
            "gfs_f": target_row["temp_gfs_seamless_f"],
            "icon_f": target_row["temp_icon_global_f"],
            "gem_f": target_row["temp_gem_global_f"],
            "ecmwf_f": target_row["ecmwf_f"],
            "hrrr_f": target_row.get("hrrr_f", np.nan),
        })
    return pd.DataFrame(results)

def build_lagged_features(city_results, city_df, max_lag=7):
    df = city_results.set_index("date").sort_index().copy()
    city_market = city_df.set_index("event_date").sort_index()
    common_dates = df.index.intersection(city_market.index)
    df = df.loc[common_dates]
    city_market = city_market.loc[common_dates]
    df["delta_mu"] = city_market["delta_mu"]
    df["mu_k"] = city_market["mu_k"]
    if len(df) < max_lag + 30:
        return None, None, None
    for lag in range(1, max_lag + 1):
        df[f"ensemble_error_lag{lag}"] = df["ensemble_error"].shift(lag)
        df[f"delta_mu_lag{lag}"] = df["delta_mu"].shift(lag)
    for window in [3, 7, 14, 30]:
        df[f"rolling_mae_{window}d"] = df["ensemble_error"].abs().rolling(window).mean()
        df[f"rolling_bias_{window}d"] = df["ensemble_error"].rolling(window).mean()
    df["error_sign"] = np.sign(df["ensemble_error"])
    df["prev_error_sign"] = df["error_sign"].shift(1)
    streak, current_streak, current_sign = [], 0, 0
    for s in df["error_sign"]:
        if np.isnan(s):
            streak.append(0); current_streak = 0; current_sign = 0
        elif s == current_sign:
            current_streak += 1; streak.append(current_streak)
        else:
            current_streak = 1; current_sign = s; streak.append(current_streak)
    df["error_streak"] = streak
    model_cols = ["gfs_f", "icon_f", "gem_f", "ecmwf_f", "hrrr_f"]
    avail_models = [c for c in model_cols if c in df.columns]
    df["model_spread"] = df[avail_models].std(axis=1)
    df["model_range"] = df[avail_models].max(axis=1) - df[avail_models].min(axis=1)
    df["month"] = df.index.month
    df["day_of_year"] = df.index.dayofyear
    df["sin_doy"] = np.sin(2 * np.pi * df["day_of_year"] / 365.25)
    df["cos_doy"] = np.cos(2 * np.pi * df["day_of_year"] / 365.25)
    df["streak_times_spread"] = df["error_streak"] * df["model_spread"]
    feature_cols = (
        [f"ensemble_error_lag{lag}" for lag in range(1, max_lag + 1)]
        + [f"delta_mu_lag{lag}" for lag in range(1, max_lag + 1)]
        + [f"rolling_mae_{w}d" for w in [3, 7, 14, 30]]
        + [f"rolling_bias_{w}d" for w in [3, 7, 14, 30]]
        + ["error_streak", "model_spread", "model_range",
           "month", "sin_doy", "cos_doy", "streak_times_spread"]
    )
    df_clean = df.dropna(subset=feature_cols + ["delta_mu"])
    if len(df_clean) < 30:
        return None, None, None
    X = df_clean[feature_cols].values
    y = df_clean["delta_mu"].values
    dates = df_clean.index.values
    print(f"    {station}: {len(df_clean)} rows, {len(feature_cols)} features")
    return X, y, dates

# =========================================================================
# 3. Walk-Forward Validation
# =========================================================================

def walk_forward_validate(X, y, dates, station, model_type="ridge",
                          min_train=60, test_window=60, step=30, embargo=7):
    n = len(X)
    results = []
    sort_idx = np.argsort(dates)
    X_sorted = X[sort_idx]; y_sorted = y[sort_idx]; dates_sorted = dates[sort_idx]
    fold = 0
    train_end = min_train
    while train_end + test_window <= n:
        fold += 1
        test_start = train_end + embargo
        test_end = min(test_start + test_window, n)
        if test_start >= test_end:
            train_end += step; continue
        X_train = X_sorted[:train_end]; y_train = y_sorted[:train_end]
        X_test = X_sorted[test_start:test_end]; y_test = y_sorted[test_start:test_end]
        test_dates = dates_sorted[test_start:test_end]
        if len(X_train) < 30 or len(X_test) < 5:
            train_end += step; continue
        scaler = StandardScaler()
        X_train_s = scaler.fit_transform(X_train)
        X_test_s = scaler.transform(X_test)
        if model_type == "ridge":
            best_alpha, best_score = 1.0, -np.inf
            for ac in [0.01, 0.1, 0.5, 1.0, 5.0, 10.0, 50.0, 100.0]:
                ridge = Ridge(alpha=ac)
                split = int(len(X_train_s) * 0.8)
                ridge.fit(X_train_s[:split], y_train[:split])
                score = ridge.score(X_train_s[split:], y_train[split:])
                if score > best_score:
                    best_score = score; best_alpha = ac
            model = Ridge(alpha=best_alpha)
            model.fit(X_train_s, y_train)
            preds = model.predict(X_test_s)
        elif model_type == "xgb":
            try:
                import xgboost as xgb
                model = xgb.XGBRegressor(
                    n_estimators=200, max_depth=4, learning_rate=0.1,
                    subsample=0.8, colsample_bytree=0.8,
                    random_state=42, verbosity=0)
                model.fit(X_train_s, y_train)
                preds = model.predict(X_test_s)
            except ImportError:
                model = Ridge(alpha=1.0)
                model.fit(X_train_s, y_train)
                preds = model.predict(X_test_s)
        elif model_type == "gbm":
            try:
                from sklearn.ensemble import GradientBoostingRegressor
                model = GradientBoostingRegressor(
                    n_estimators=200, max_depth=3, learning_rate=0.1,
                    subsample=0.8, random_state=42)
                model.fit(X_train_s, y_train)
                preds = model.predict(X_test_s)
            except ImportError:
                model = Ridge(alpha=1.0)
                model.fit(X_train_s, y_train)
                preds = model.predict(X_test_s)
        for j in range(len(y_test)):
            results.append({
                "date": pd.Timestamp(test_dates[j]),
                "station": station,
                "actual": float(y_test[j]),
                "predicted": float(preds[j]),
                "fold": fold,
                "residual": float(y_test[j] - preds[j]),
            })
        train_end += step
    return results

# =========================================================================
# 4. Main
# =========================================================================
print("=" * 72)
print("  ENSEMBLE ERROR -> MARKET ERROR TRANSFER ANALYSIS")
print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M UTC')}")
print("=" * 72)

print("\n[1/5] Loading data...")
feature_ds, feat_cols = build_feature_ds()
market_df = load_market_data()

print("\n[2/5] Computing rolling Ridge predictions with residuals...")
all_rolling_results = []
all_lag_results = []

# Track per-city metrics
per_city_r2 = {m: {} for m in ["ridge", "xgb", "gbm"]}
per_city_acc = {m: {} for m in ["ridge", "xgb", "gbm"]}

for station in ALL_CITIES:
    print(f"\n  {station}...")
    city_results = predict_rolling_with_residuals(feature_ds, station, feat_cols, ROLLING_WINDOW)
    if len(city_results) == 0:
        print(f"    SKIPPED: no results"); continue
    valid = city_results.dropna(subset=["rolling_pred_f", "actual_temp_f"])
    mae = (valid["rolling_pred_f"] - valid["actual_temp_f"]).abs().mean()
    bias = (valid["rolling_pred_f"] - valid["actual_temp_f"]).mean()
    print(f"    Rolling Ridge: {len(valid)} predictions, MAE={mae:.3f}F, bias={bias:+.3f}F")
    residuals = city_results["ensemble_error"].dropna().values
    if len(residuals) > 30:
        ar1 = np.corrcoef(residuals[:-1], residuals[1:])[0, 1]
        print(f"    Residual AR(1): {ar1:.3f}")
    all_rolling_results.append(city_results)
    
    city_market = market_df[market_df["station"] == station]
    if len(city_market) < 30:
        print(f"    SKIPPED: insufficient market data"); continue
    
    X, y, dates = build_lagged_features(city_results, city_market, max_lag=7)
    if X is None or len(X) < 30:
        print(f"    SKIPPED: insufficient lagged features"); continue
    
    y_sq = np.mean(y ** 2)
    baseline_mse = y_sq
    print(f"    Baseline MSE (predict 0): {baseline_mse:.3f} (RMSE={np.sqrt(baseline_mse):.2f}F)")
    
    for model_type in ["ridge", "xgb", "gbm"]:
        wfv_results = walk_forward_validate(X, y, dates, station, model_type=model_type)
        if len(wfv_results) > 10:
            wfv_mse = np.mean([r["residual"] ** 2 for r in wfv_results])
            wfv_r2 = 1 - wfv_mse / baseline_mse
            wfv_acc = np.mean([1 if (r["actual"] > 0) == (r["predicted"] > 0) else 0 for r in wfv_results])
            print(f"    {model_type.upper():5s} WFV: N={len(wfv_results):4d}, "
                  f"MSE={wfv_mse:.3f}, R2={wfv_r2:+.4f}, Acc={wfv_acc:.1%}")
            per_city_r2[model_type][station] = wfv_r2
            per_city_acc[model_type][station] = wfv_acc
            for r in wfv_results:
                r["model"] = model_type
            all_lag_results.extend(wfv_results)

# Save results
rolling_out = pd.concat(all_rolling_results, ignore_index=True)
rolling_out.to_csv(OUT_DIR / "rolling_ridge_predictions.csv", index=False)
print(f"\n  Saved: {OUT_DIR / 'rolling_ridge_predictions.csv'}")
if all_lag_results:
    lag_df = pd.DataFrame(all_lag_results)
    lag_df.to_csv(OUT_DIR / "delta_mu_prediction_results.csv", index=False)
    print(f"  Saved: {OUT_DIR / 'delta_mu_prediction_results.csv'}")

# Print summary
print("\n\n" + "=" * 72)
print("  RESULTS SUMMARY")
print("=" * 72)
for model_type in ["ridge", "xgb", "gbm"]:
    r2s = {k: v for k, v in per_city_r2[model_type].items() if np.isfinite(v)}
    accs = {k: v for k, v in per_city_acc[model_type].items() if np.isfinite(v)}
    if not r2s:
        continue
    cities = sorted(r2s.keys())
    print(f"\n  {model_type.upper()} — Per city:")
    for c in cities:
        print(f"    {c:5s}: R²={r2s[c]:+.4f}  Acc={accs.get(c, 0):.1%}")
    mean_r2 = np.mean(list(r2s.values()))
    mean_acc = np.mean(list(accs.values()))
    n_pos = sum(1 for v in r2s.values() if v > 0)
    n_acc55 = sum(1 for v in accs.values() if v > 0.55)
    print(f"\n  {model_type.upper()} — Pooled: mean R²={mean_r2:.4f}, "
          f"mean Acc={mean_acc:.1%}, R²>0: {n_pos}/{len(cities)}, "
          f"Acc>55%: {n_acc55}/{len(cities)}")

print("\nDone.")
