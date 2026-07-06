"""
delta_mu_ensemble_prediction.py
=================================
Predict the Kalshi market's implied temperature error (delta_mu)
using multi-model ensemble forecasts as features.

Key hypothesis: If the ensemble of NWP models (GFS, ICON, GEM, ECMWF)
systematically predicts a different temperature than what the market's
implied temperature (mu_k) suggests, the ensemble may be more accurate,
creating a trading signal.

Prior work (weather_model_error_lax_t24h) used "Tier C" weather regime
features (days_since_rain, SST anomaly, eddy flag, etc.) and found
zero signal. This new approach uses the actual NWP model predictions
as features — the model values themselves carry more information.

Data sources:
  - Market: data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv
  - Weather: data/external/openmeteo_*_models.csv (GFS, ICON, GEM, ECMWF)
  - ECMWF: data/external/ecmwf_archive/*_ecmwf.csv (IFS025 resolution)

Output:
  - reports/research/delta_mu_ensemble_prediction/
    - results_summary.json
    - per_city_results.csv
    - feature_importance.csv
"""

import sys, json, warnings
from pathlib import Path
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from sklearn.linear_model import RidgeCV, LassoCV
from sklearn.preprocessing import StandardScaler
from sklearn.impute import SimpleImputer
from sklearn.model_selection import TimeSeriesSplit
from sklearn.metrics import mean_absolute_error, r2_score

warnings.filterwarnings("ignore")
np.random.seed(42)

ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = ROOT / "data"
OUTPUT_DIR = ROOT / "reports" / "research" / "delta_mu_ensemble_prediction"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Cities with both market data and Open-Meteo model data
OVERLAP_CITIES = [
    "KATL", "KBOS", "KDCA", "KDEN", "KHOU",
    "KLAX", "KMIA", "KNYC", "KPHL", "KPHX", "KSEA", "KSFO",
]

# Series -> nws_station mapping (from the market data)
SERIES_TO_STATION = {
    "KXHIGHTATL": "KATL", "KXHIGHTBOS": "KBOS", "KXHIGHTDC": "KDCA",
    "KXHIGHDEN": "KDEN", "KXHIGHTHOU": "KHOU", "KXHIGHLAX": "KLAX",
    "KXHIGHMIA": "KMIA", "KXHIGHNY": "KNYC", "KXHIGHPHIL": "KPHL",
    "KXHIGHTPHX": "KPHX", "KXHIGHTSEA": "KSEA", "KXHIGHTSFO": "KSFO",
}


def celsius_to_fahrenheit(c):
    """Convert Celsius to Fahrenheit."""
    return c * 9.0 / 5.0 + 32.0


def compute_mu_k(event_rows):
    """
    Compute mu_k (market implied temperature) from bracket prices.
    
    For each event, we have brackets at different strike prices.
    The midpoint price of each bracket represents the market's probability
    that actual temperature falls in that bracket.
    
    mu_k = sum(floor_strike_i * p_i + 0.5 * p_i) for between brackets
         = sum(cap_strike_i * p_i - 0.5 * p_i)
    
    A simpler approach: mu_k ≈ weighted average of bracket midpoints.
    
    For this analysis we use a simpler approximation since we only need
    delta_mu = actual_temp - mu_k
    """
    # For between brackets: probability-weighted center
    between = event_rows[event_rows["strike_type"] == "between"].copy()
    if len(between) == 0:
        return np.nan
    
    # Bracket center = (floor + cap) / 2
    between["center"] = (between["floor_strike"] + between["cap_strike"]) / 2.0
    mid = between["t24h_midpoint"].values
    centers = between["center"].values
    
    # mu_k = weighted average of bracket centers
    if mid.sum() > 0:
        mu_k = np.average(centers, weights=mid)
    else:
        mu_k = np.nan
    
    return mu_k


def load_market_data():
    """Load and process market data with mu_k computation."""
    print("Loading market data...")
    df = pd.read_csv(DATA_DIR / "processed" / "kalshi_allcities_t24h_2026_with_ground_truth.csv")
    
    # Filter to overlap cities
    overlap_stations = [SERIES_TO_STATION.get(s) for s in df["series_ticker"].unique()]
    df = df[df["nws_station"].isin(OVERLAP_CITIES)].copy()
    
    # Compute mu_k per event
    print("Computing mu_k per event...")
    mu_k_values = {}
    for (series, event_date), group in df.groupby(["series_ticker", "event_date"]):
        mu_k = compute_mu_k(group)
        mu_k_values[(series, event_date)] = mu_k
    
    # Map mu_k back
    df["mu_k"] = df.apply(
        lambda r: mu_k_values.get((r["series_ticker"], r["event_date"]), np.nan),
        axis=1
    )
    
    # Delta_mu = actual_temp - mu_k
    df["delta_mu"] = df["actual_temp"] - df["mu_k"]
    
    print(f"  Rows: {len(df):,}")
    print(f"  Events with mu_k: {df['mu_k'].notna().sum():,}")
    print(f"  Date range: {df['event_date'].min()} -> {df['event_date'].max()}")
    
    return df


def load_weather_data():
    """Load Open-Meteo multi-model forecast data for all overlap cities."""
    print("\nLoading weather model data...")
    
    all_dfs = []
    for city in OVERLAP_CITIES:
        path = DATA_DIR / "external" / f"openmeteo_{city}_models.csv"
        if not path.exists():
            print(f"  WARNING: {path} not found, skipping {city}")
            continue
        df = pd.read_csv(path)
        df["nws_station"] = city
        all_dfs.append(df)
    
    weather = pd.concat(all_dfs, ignore_index=True)
    weather["date"] = pd.to_datetime(weather["date"]).dt.date
    
    # Also load ECMWF IFS025 data
    print("  Loading ECMWF IFS025 data...")
    ecmwf_dfs = []
    for city in OVERLAP_CITIES:
        path = DATA_DIR / "external" / "ecmwf_archive" / f"{city}_ecmwf.csv"
        if not path.exists():
            print(f"  WARNING: ECMWF {path} not found, skipping {city}")
            continue
        df = pd.read_csv(path)
        df["nws_station"] = city
        ecmwf_dfs.append(df)
    
    if ecmwf_dfs:
        ecmwf = pd.concat(ecmwf_dfs, ignore_index=True)
        ecmwf["date"] = pd.to_datetime(ecmwf["date"]).dt.date
        weather = weather.merge(
            ecmwf[["nws_station", "date", "temp_ecmwf_ifs025"]],
            on=["nws_station", "date"],
            how="left"
        )
    
    print(f"  Weather rows: {len(weather):,}")
    print(f"  Cities: {weather['nws_station'].nunique()}")
    print(f"  Date range: {weather['date'].min()} -> {weather['date'].max()}")
    
    return weather


def build_features(market_df, weather_df):
    """
    Merge market data with weather data and build feature set.
    
    For each event date, we have:
    - Bracket-level market data (bid/ask/midpoint per bracket)
    - Event-level mu_k (market implied temp)
    - Event-level actual_temp
    - Weather model predictions for that date
    
    We collapse to one row per event (unique series_ticker + event_date)
    and build features from the ensemble predictions.
    """
    print("\nBuilding feature matrix...")
    
    # Get unique events (one per series+date)
    events = market_df.drop_duplicates(subset=["series_ticker", "event_date"]).copy()
    events = events[["city", "nws_station", "series_ticker", "event_date",
                     "actual_temp", "mu_k", "delta_mu"]].copy()
    events = events.dropna(subset=["delta_mu"]).reset_index(drop=True)
    
    # Merge with weather data on nws_station and date
    weather_df["date"] = pd.to_datetime(weather_df["date"]).dt.date
    events["event_date_dt"] = pd.to_datetime(events["event_date"]).dt.date
    
    merged = events.merge(
        weather_df,
        left_on=["nws_station", "event_date_dt"],
        right_on=["nws_station", "date"],
        how="inner"
    )
    
    print(f"  Merged rows: {len(merged):,}")
    print(f"  Cities: {merged['nws_station'].nunique()}")
    
    if len(merged) == 0:
        print("  ERROR: No merged data! Check date/station alignment.")
        return merged
    
    # Convert model temps from Celsius to Fahrenheit
    temp_cols = ["temp_gfs_seamless", "temp_icon_global", "temp_gem_global",
                 "temp_ecmwf_ifs04", "temp_ecmwf_ifs025"]
    for col in temp_cols:
        if col in merged.columns:
            merged[f"{col}_F"] = celsius_to_fahrenheit(merged[col])
    
    # --- Feature Engineering ---
    
    # 1. Individual model predictions (in Fahrenheit)
    model_F_cols = [f"{c}_F" for c in temp_cols if f"{c}_F" in merged.columns]
    
    # 2. Model disagreement
    model_values = merged[model_F_cols].values
    merged["model_std"] = np.nanstd(model_values, axis=1)
    merged["model_range"] = np.nanmax(model_values, axis=1) - np.nanmin(model_values, axis=1)
    
    # 3. Ridge ensemble prediction (using saved coefficients from weather_modeling)
    ridge_coef_path = ROOT / "strategies" / "weather_modeling" / "ridge_coefficients_4model.json"
    try:
        with open(ridge_coef_path) as f:
            ridge_coefs = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        ridge_coefs = {}
        print("  WARNING: Ridge coefficients not found, skipping ensemble prediction")
    
    # 4. Model vs mu_k features: how much does each model disagree with the market?
    for col in model_F_cols:
        model_name = col.replace("_F", "")
        merged[f"{model_name}_vs_market"] = merged[col] - merged["mu_k"]
    
    # 5. Ensemble mean and best vs mu_k
    merged["ensemble_mean_F"] = np.nanmean(model_values, axis=1)
    merged["ensemble_vs_market"] = merged["ensemble_mean_F"] - merged["mu_k"]
    
    # 6. Model bias features (rolling bias if we had historical data - 
    #    for now use simple deviation from actual)
    #    We'll use absolute model error as a feature
    #    Note: this leaks information! We handle this properly in CV.
    
    print(f"\n  Features built:")
    print(f"    Model predictions (F): {len(model_F_cols)}")
    print(f"    Model vs market diffs: {len(model_F_cols)}")
    print(f"    Disagreement features: model_std, model_range")
    print(f"    Ensemble: ensemble_mean_F, ensemble_vs_market")
    
    return merged, model_F_cols


FEATURES_BASIC = [
    "temp_gfs_seamless_F", "temp_icon_global_F", "temp_gem_global_F",
    "temp_ecmwf_ifs04_F", "temp_ecmwf_ifs025_F",
]

FEATURES_DISAGREEMENT = [
    "model_std", "model_range",
]

FEATURES_VS_MARKET = [
    "temp_gfs_seamless_vs_market", "temp_icon_global_vs_market",
    "temp_gem_global_vs_market", "temp_ecmwf_ifs04_vs_market",
    "temp_ecmwf_ifs025_vs_market",
]

FEATURES_ENSEMBLE = [
    "ensemble_mean_F", "ensemble_vs_market",
]


def run_city_model(df, city, features, model_name="Ridge"):
    """Train and evaluate a per-city model predicting delta_mu."""
    city_df = df[df["nws_station"] == city].copy()
    city_df = city_df.sort_values("event_date_dt").reset_index(drop=True)
    
    if len(city_df) < 30:
        return None
    
    # Check feature availability
    available_features = [f for f in features if f in city_df.columns]
    if len(available_features) < 3:
        return None
    
    X = city_df[available_features].values
    y = city_df["delta_mu"].values
    
    # Baseline: predict 0 (mean reversion baseline)
    baseline_mae = np.abs(y).mean()
    
    # Time-series split
    tscv = TimeSeriesSplit(n_splits=5, gap=3)
    
    if model_name == "Ridge":
        alphas = [0.001, 0.01, 0.1, 1.0, 10.0, 100.0]
        model = RidgeCV(alphas=alphas, cv=tscv, scoring="neg_mean_absolute_error")
    elif model_name == "Lasso":
        alphas = np.logspace(-4, 1, 30)
        model = LassoCV(alphas=alphas, cv=tscv, max_iter=10000)
    else:
        return None
    
    # Impute + Scale + Train
    imputer = SimpleImputer(strategy="median")
    scaler = StandardScaler()
    
    X_imp = imputer.fit_transform(X)
    X_sc = scaler.fit_transform(X_imp)
    
    try:
        model.fit(X_sc, y)
    except Exception as e:
        print(f"    {model_name} failed for {city}: {e}")
        return None
    
    # Evaluate via time-series CV
    cv_maes = []
    cv_baselines = []
    cv_direction = []
    
    for fold_i, (tr_idx, val_idx) in enumerate(tscv.split(X_sc)):
        from sklearn.linear_model import Ridge, Lasso
        
        fold_model = Ridge(alpha=model.alpha_) if model_name == "Ridge" else Lasso(alpha=model.alpha_)
        fold_model.fit(X_sc[tr_idx], y[tr_idx])
        preds = fold_model.predict(X_sc[val_idx])
        
        mae = mean_absolute_error(y[val_idx], preds)
        base = np.abs(y[val_idx]).mean()
        direction = (np.sign(preds) == np.sign(y[val_idx])).mean()
        
        cv_maes.append(mae)
        cv_baselines.append(base)
        cv_direction.append(direction)
    
    mean_cv_mae = np.mean(cv_maes)
    mean_cv_base = np.mean(cv_baselines)
    improvement = (1 - mean_cv_mae / mean_cv_base) * 100 if mean_cv_base > 0 else 0
    
    # Feature importance
    coefs = model.coef_
    
    result = {
        "city": city,
        "model": model_name,
        "n_samples": len(city_df),
        "n_features": len(available_features),
        "baseline_mae_F": round(mean_cv_base, 3),
        "cv_mae_F": round(mean_cv_mae, 3),
        "improvement_pct": round(improvement, 1),
        "direction_accuracy_pct": round(np.mean(cv_direction) * 100, 1),
        "alpha": float(model.alpha_),
        "feature_names": available_features,
        "feature_coefs": {f: round(float(c), 4) for f, c in zip(available_features, coefs)},
    }
    
    return result


def run_global_model(df, features, model_name="Ridge"):
    """Train a pooled model across all cities."""
    print(f"\n  Running global {model_name} model...")
    
    df = df.sort_values(["event_date_dt", "nws_station"]).reset_index(drop=True)
    available_features = [f for f in features if f in df.columns]
    
    city_dummies = pd.get_dummies(df["nws_station"], prefix="city")
    
    X = np.column_stack([df[available_features].values, city_dummies.values])
    y = df["delta_mu"].values
    
    all_features = available_features + list(city_dummies.columns)
    
    baseline_mae = np.abs(y).mean()
    
    tscv = TimeSeriesSplit(n_splits=5, gap=3)
    
    if model_name == "Ridge":
        alphas = [0.001, 0.01, 0.1, 1.0, 10.0, 100.0]
        model = RidgeCV(alphas=alphas, cv=tscv, scoring="neg_mean_absolute_error")
    else:
        alphas = np.logspace(-4, 1, 30)
        model = LassoCV(alphas=alphas, cv=tscv, max_iter=10000)
    
    imputer = SimpleImputer(strategy="median")
    scaler = StandardScaler()
    
    X_imp = imputer.fit_transform(X)
    X_sc = scaler.fit_transform(X_imp)
    
    try:
        model.fit(X_sc, y)
    except Exception as e:
        print(f"    Global {model_name} failed: {e}")
        return None
    
    cv_maes = []
    cv_baselines = []
    cv_direction = []
    
    for fold_i, (tr_idx, val_idx) in enumerate(tscv.split(X_sc)):
        from sklearn.linear_model import Ridge, Lasso
        fold_model = Ridge(alpha=model.alpha_) if model_name == "Ridge" else Lasso(alpha=model.alpha_)
        fold_model.fit(X_sc[tr_idx], y[tr_idx])
        preds = fold_model.predict(X_sc[val_idx])
        
        cv_maes.append(mean_absolute_error(y[val_idx], preds))
        cv_baselines.append(np.abs(y[val_idx]).mean())
        cv_direction.append((np.sign(preds) == np.sign(y[val_idx])).mean())
    
    mean_cv_mae = np.mean(cv_maes)
    mean_cv_base = np.mean(cv_baselines)
    improvement = (1 - mean_cv_mae / mean_cv_base) * 100 if mean_cv_base > 0 else 0
    
    # Feature importance
    coef_dict = {}
    for feat_name, coef in zip(all_features, model.coef_):
        coef_dict[feat_name] = round(float(coef), 4)
    
    result = {
        "city": "ALL (pooled)",
        "model": model_name,
        "n_samples": len(df),
        "n_features": len(all_features),
        "baseline_mae_F": round(mean_cv_base, 3),
        "cv_mae_F": round(mean_cv_mae, 3),
        "improvement_pct": round(improvement, 1),
        "direction_accuracy_pct": round(np.mean(cv_direction) * 100, 1),
        "alpha": float(model.alpha_),
        "feature_names": all_features,
        "feature_coefs": coef_dict,
    }
    
    return result


def analyze_delta_mu_distribution(df):
    """Analyze the distribution and structure of delta_mu."""
    print("\n" + "=" * 60)
    print("Delta_mu Distribution Analysis")
    print("=" * 60)
    
    valid = df.dropna(subset=["delta_mu", "actual_temp", "mu_k"])
    
    print(f"\n  Total events with valid mu_k: {len(valid):,}")
    print(f"  Mean delta_mu: {valid['delta_mu'].mean():+.3f}F")
    print(f"  Median delta_mu: {valid['delta_mu'].median():+.3f}F")
    print(f"  Std delta_mu: {valid['delta_mu'].std():.3f}F")
    print(f"  |delta_mu| > 1F: {(valid['delta_mu'].abs() > 1).sum()} events ({(valid['delta_mu'].abs() > 1).mean()*100:.1f}%)")
    print(f"  |delta_mu| > 2F: {(valid['delta_mu'].abs() > 2).sum()} events ({(valid['delta_mu'].abs() > 2).mean()*100:.1f}%)")
    
    # Per-city stats
    print(f"\n  Per-city delta_mu stats:")
    for city in OVERLAP_CITIES:
        cv = valid[valid["nws_station"] == city]
        if len(cv) < 10:
            continue
        print(f"    {city:6s}: mean={cv['delta_mu'].mean():+.2f}F  std={cv['delta_mu'].std():.2f}F  "
              f"|>1F={((cv['delta_mu'].abs() > 1).mean()*100):.0f}%  n={len(cv)}")
    
    # Directional bias: does mu_k tend to overestimate or underestimate?
    warm_bias = (valid["delta_mu"] < 0).mean()  # delta_mu < 0 means actual < mu_k (market too warm)
    print(f"\n  Market too warm (actual < mu_k): {warm_bias*100:.1f}%")
    print(f"  Market too cold (actual > mu_k): {(1-warm_bias)*100:.1f}%")
    
    # Mu_k vs actual_temp MAE
    market_mae = valid["delta_mu"].abs().mean()
    print(f"\n  Market mu_k MAE vs actual: {market_mae:.3f}F")
    
    return valid


def main():
    print("=" * 70)
    print("  Delta_mu Prediction from Ensemble Forecasts")
    print("  Hypothesis: Multi-model ensemble predictions"
          " predict market error")
    print("=" * 70)
    
    # 1. Load data
    market = load_market_data()
    weather = load_weather_data()
    
    # 2. Analyze baseline delta_mu
    valid = analyze_delta_mu_distribution(market)
    
    # 3. Build feature matrix
    feature_df, model_F_cols = build_features(market, weather)
    
    if len(feature_df) == 0:
        print("\nERROR: No merged data. Cannot proceed.")
        return
    
    # 4. Define feature sets
    feature_sets = {
        "model_F": [c for c in FEATURES_BASIC if c in feature_df.columns],
        "model_F + vs_market": (
            [c for c in FEATURES_BASIC if c in feature_df.columns] +
            [c for c in FEATURES_VS_MARKET if c in feature_df.columns]
        ),
        "model_F + disagreement + ensemble": (
            [c for c in FEATURES_BASIC if c in feature_df.columns] +
            [c for c in FEATURES_DISAGREEMENT if c in feature_df.columns] +
            [c for c in FEATURES_ENSEMBLE if c in feature_df.columns]
        ),
        "all_features": (
            [c for c in FEATURES_BASIC if c in feature_df.columns] +
            [c for c in FEATURES_DISAGREEMENT if c in feature_df.columns] +
            [c for c in FEATURES_VS_MARKET if c in feature_df.columns] +
            [c for c in FEATURES_ENSEMBLE if c in feature_df.columns]
        ),
    }
    
    # 5. Run per-city and global models
    print("\n" + "=" * 60)
    print("  Model Training Results")
    print("=" * 60)
    
    all_results = []
    
    for model_name in ["Ridge", "Lasso"]:
        for feat_set_name, feat_list in feature_sets.items():
            print(f"\n--- {model_name} / {feat_set_name} ---")
            
            # Per-city
            for city in OVERLAP_CITIES:
                result = run_city_model(feature_df, city, feat_list, model_name)
                if result:
                    all_results.append(result)
                    imp = result["improvement_pct"]
                    dir_acc = result["direction_accuracy_pct"]
                    print(f"    {city:6s}: MAE={result['cv_mae_F']:.3f}F  "
                          f"imp={imp:+.1f}%  dir={dir_acc:.0f}%  "
                          f"n={result['n_samples']}")
            
            # Global
            result = run_global_model(feature_df, feat_list, model_name)
            if result:
                all_results.append(result)
                imp = result["improvement_pct"]
                dir_acc = result["direction_accuracy_pct"]
                print(f"    ALL(pooled): MAE={result['cv_mae_F']:.3f}F  "
                      f"imp={imp:+.1f}%  dir={dir_acc:.0f}%  "
                      f"n={result['n_samples']}")
    
    # 6. Save results
    results_df = pd.DataFrame(all_results)
    
    # Summary across all models
    print("\n" + "=" * 70)
    print("  Summary (best improvement across all configurations)")
    print("=" * 70)
    
    # Best per city
    best_per_city = results_df.loc[
        results_df.groupby("city")["improvement_pct"].idxmax()
    ].sort_values("improvement_pct", ascending=False)
    
    print("\n  Best configuration per city:")
    print(f"  {'City':8s} {'Model':10s} {'Features':25s} {'Imp%':6s} {'MAE':6s} {'Dir%':5s} {'n':5s}")
    print(f"  {'-'*65}")
    for _, r in best_per_city.iterrows():
        feat_name = r.get("feature_names", [])
        if isinstance(feat_name, list):
            feat_name = str(len(feat_name)) + "feats"
        print(f"  {r['city']:8s} {r['model']:10s} {feat_name:25s} "
              f"{r['improvement_pct']:+.1f}% {r['cv_mae_F']:.3f} "
              f"{r['direction_accuracy_pct']:.0f}% {r['n_samples']:4d}")
    
    # Key question: does ANY configuration show meaningful improvement?
    meaningful = results_df[results_df["improvement_pct"] > 5].copy()
    if len(meaningful) > 0:
        print(f"\n  Configurations with >5% improvement: {len(meaningful)}")
        best = meaningful.loc[meaningful["improvement_pct"].idxmax()]
        print(f"  Best: {best['city']} / {best['model']} — "
              f"{best['improvement_pct']:+.1f}% improvement, "
              f"dir_acc={best['direction_accuracy_pct']:.0f}%")
    else:
        print("\n  NO configuration shows >5% improvement.")
        print("  The ensemble model predictions do not predict delta_mu.")
    
    # Save
    results_df.to_csv(OUTPUT_DIR / "delta_mu_prediction_results.csv", index=False)
    
    # Summary file
    mask_best = results_df.groupby("city")["improvement_pct"].idxmax()
    best_rows = results_df.loc[mask_best]
    summary = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "n_cities": len(OVERLAP_CITIES),
        "n_total_events": len(feature_df),
        "n_configurations": len(results_df),
        "has_signal": len(meaningful) > 0,
        "best_overall": float(meaningful["improvement_pct"].max()) if len(meaningful) > 0 else 0,
        "best_config": best_rows.to_dict("records") if len(best_rows) > 0 else [],
        "market_mu_k_mae": float(valid["delta_mu"].abs().mean()),
    }
    
    with open(OUTPUT_DIR / "results_summary.json", "w") as f:
        json.dump(summary, f, indent=2, default=str)
    
    print(f"\nResults saved to {OUTPUT_DIR}")
    
    # Final interpretation
    print("\n" + "=" * 60)
    print("  INTERPRETATION")
    print("=" * 60)
    
    if summary["has_signal"]:
        print(f"\n  SIGNAL FOUND: Ensemble forecasts predict delta_mu")
        print(f"  Best improvement: {summary['best_overall']:+.1f}%")
        print(f"  Market mu_k MAE: {summary['market_mu_k_mae']:.3f}F")
        print(f"\n  Next steps: Test strategy that trades against mu_k")
        print(f"  when ensemble disagrees by more than ensemble's typical error.")
    else:
        print(f"\n  NO SIGNAL: Ensemble forecasts do not predict delta_mu")
        print(f"  Market mu_k MAE: {summary['market_mu_k_mae']:.3f}F")
        print(f"\n  Interpretation: The market's implied temperature (mu_k)")
        print(f"  already incorporates all information available in NWP")
        print(f"  model forecasts. The ensemble does not have information")
        print(f"  about future temperature that the market lacks.")
        print(f"\n  This confirms the efficiency of Kalshi weather markets")
        print(f"  with respect to raw model forecasts.")
        print(f"\n  Research direction change: investigate timing-based edges")
        print(f"  (information arrival, stale prices) rather than")
        print(f"  temperature-prediction edges.")


if __name__ == "__main__":
    main()
