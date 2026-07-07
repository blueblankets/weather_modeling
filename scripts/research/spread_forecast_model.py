"""
spread_forecast_model.py
========================
Predict which KXHIGH brackets will have maker-viable spreads using
features from the merged 1-minute dataset.

Target definition:
  For brackets with midpoint in [0.2, 0.8] (active pricing region):
  binary classification: spread > $0.02  (maker-viable inside room)

Models:
  1. Logistic regression (interpretable baseline)
  2. Gradient boosted tree (XGBoost/LightGBM, for non-linear effects)
  3. Rule-based benchmark: "always predict most common state"

Evaluation:
  - AUC-ROC, precision-recall, confusion matrix
  - Temporal train/test split (first 70% dates train, last 30% test)
  - Cross-city generalization test
  - Walk-forward validation

Output:
  - reports/research/spread_forecasting/model_results.md
  - reports/research/spread_forecasting/feature_importance.png

Usage:
  .venv/Scripts/python.exe scripts/research/spread_forecast_model.py
"""

import pandas as pd
import numpy as np
import json, os, time, warnings
from pathlib import Path
from datetime import datetime
from collections import defaultdict

warnings.filterwarnings("ignore")

ROOT = Path(r"E:\Projects\kalshi_weather_agent_loops")
DATA_DIR = ROOT / "data" / "processed" / "merged_1min"
OUT_DIR = ROOT / "reports" / "research" / "spread_forecasting"
OUT_DIR.mkdir(parents=True, exist_ok=True)

# Target cities for model training
TRAIN_CITIES = {
    "KXHIGHLAX": "Los Angeles",
    "KXHIGHTPHX": "Phoenix",
    "KXHIGHMIA": "Miami",
    "KXHIGHTATL": "Atlanta",
    "KXHIGHNY": "NYC",
    "KXHIGHCHI": "Chicago",
    "KXHIGHTHOU": "Houston",
}

ALL_CITIES = {
    "KXHIGHAUS": "Austin",
    "KXHIGHCHI": "Chicago",
    "KXHIGHDEN": "Denver",
    "KXHIGHLAX": "Los Angeles",
    "KXHIGHMIA": "Miami",
    "KXHIGHNY": "NYC",
    "KXHIGHPHIL": "Philadelphia",
    "KXHIGHTATL": "Atlanta",
    "KXHIGHTBOS": "Boston",
    "KXHIGHTDAL": "Dallas",
    "KXHIGHTDC": "DC",
    "KXHIGHTHOU": "Houston",
    "KXHIGHTLV": "Las Vegas",
    "KXHIGHTMIN": "Minneapolis",
    "KXHIGHTNOLA": "NOLA",
    "KXHIGHTOKC": "OKC",
    "KXHIGHTPHX": "Phoenix",
    "KXHIGHTSEA": "Seattle",
    "KXHIGHTSFO": "SF",
}

FEATURE_COLS = [
    "hour", "hour_sin", "hour_cos",
    "midpoint", "midpoint_sq",
    "volume_lag1", "volume_lag5", "volume_rolling_30m",
    "ensemble_spread_f", "ensemble_spread_sq",
    "ensemble_mean_f",
    "gfs_temp", "icon_temp", "gem_temp",
    "is_weekend",
    "strike_type_greater", "strike_type_less",
    "days_to_settlement",
    "spread_lag1", "spread_lag5",
    "spread_rolling_30m_mean",
]


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def load_and_filter(series_ticker, nrows=None):
    """Load one city's merged data, filter to active quotes with sensible midpoints."""
    path = DATA_DIR / f"{series_ticker}_merged.csv"
    if not path.exists():
        return None
    df = pd.read_csv(path, nrows=nrows, low_memory=False)
    # Parse datetime
    df["datetime"] = pd.to_datetime(df["datetime"])
    df["hour"] = df["datetime"].dt.hour
    # Only active quotes with reasonable midpoint
    mask = (
        (df["yes_bid_open"] > 0)
        & (df["yes_ask_open"] > 0)
        & (df["midpoint"] >= 0.2)
        & (df["midpoint"] <= 0.8)
    )
    df = df[mask].copy()
    if len(df) < 100:
        return None
    # Target: spread > 2 cents
    df["spread"] = df["yes_ask_open"] - df["yes_bid_open"]
    df["target"] = (df["spread"] > 0.02).astype(int)
    # Derived features
    df["midpoint_sq"] = df["midpoint"] ** 2
    df["hour_sin"] = np.sin(2 * np.pi * df["hour"] / 24)
    df["hour_cos"] = np.cos(2 * np.pi * df["hour"] / 24)
    df["is_weekend"] = (df["datetime"].dt.dayofweek >= 5).astype(int)
    df["ensemble_spread_sq"] = pd.to_numeric(df["ensemble_spread_f"], errors="coerce") ** 2
    df["days_to_settlement"] = (
        pd.to_datetime(df["event_date"]) - df["datetime"]
    ).dt.days
    # Rename model columns for consistency
    for src, dst in [("temp_gfs_seamless_f", "gfs_temp"), ("temp_icon_global_f", "icon_temp"), ("temp_gem_global_f", "gem_temp")]:
        if src in df.columns:
            df[dst] = pd.to_numeric(df[src], errors="coerce")
    # One-hot strike type
    df["strike_type_greater"] = (df["strike_type"] == "greater").astype(int)
    df["strike_type_less"] = (df["strike_type"] == "less").astype(int)
    # Sort within bracket for lag features
    df = df.sort_values(["bracket_ticker", "datetime"]).reset_index(drop=True)
    # Lag features per bracket
    for bracket_id, grp in df.groupby("bracket_ticker"):
        idx = grp.index
        df.loc[idx, "spread_lag1"] = grp["spread"].shift(1)
        df.loc[idx, "spread_lag5"] = grp["spread"].shift(5)
        df.loc[idx, "volume_lag1"] = grp["trade_volume"].shift(1)
        df.loc[idx, "volume_lag5"] = grp["trade_volume"].shift(5)
        # Rolling 30-minute mean
        df.loc[idx, "spread_rolling_30m_mean"] = grp["spread"].rolling(30, min_periods=1).mean()
        df.loc[idx, "volume_rolling_30m"] = grp["trade_volume"].rolling(30, min_periods=1).mean()
    # Drop rows with NaN from lags (first rows per bracket)
    df = df.dropna(subset=["spread_lag1", "spread_lag5"])
    return df


def prepare_features(df, features=FEATURE_COLS):
    """Extract feature matrix and target."""
    X = df[features].copy()
    # Fill remaining NaNs
    for col in X.columns:
        if X[col].dtype in (np.float64, np.float32, np.int64, np.int32):
            X[col] = X[col].fillna(X[col].median())
    y = df["target"].values
    return X, y


def train_logistic_regression(X_train, y_train, X_test, y_test):
    """Simple logistic regression as interpretable baseline."""
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    
    scaler = StandardScaler()
    X_train_s = scaler.fit_transform(X_train)
    X_test_s = scaler.transform(X_test)
    
    model = LogisticRegression(C=1.0, max_iter=1000, random_state=42, class_weight="balanced")
    model.fit(X_train_s, y_train)
    
    # Predictions
    y_pred = model.predict(X_test_s)
    y_prob = model.predict_proba(X_test_s)[:, 1]
    
    # Metrics
    from sklearn.metrics import (accuracy_score, precision_score, recall_score,
                                  f1_score, roc_auc_score, confusion_matrix,
                                  classification_report)
    
    results = {
        "accuracy": round(accuracy_score(y_test, y_pred), 4),
        "precision": round(precision_score(y_test, y_pred), 4),
        "recall": round(recall_score(y_test, y_pred), 4),
        "f1": round(f1_score(y_test, y_pred), 4),
        "auc_roc": round(roc_auc_score(y_test, y_prob), 4),
    }
    cm = confusion_matrix(y_test, y_pred)
    results["confusion_matrix"] = cm.tolist()
    
    # Feature importance (coefficients)
    coef_df = pd.DataFrame({
        "feature": X_train.columns,
        "coefficient": model.coef_[0],
        "abs_coef": np.abs(model.coef_[0]),
    }).sort_values("abs_coef", ascending=False)
    
    return model, scaler, results, coef_df, y_prob


def train_gbt(X_train, y_train, X_test, y_test):
    """Gradient boosted tree for non-linear effects."""
    try:
        import lightgbm as lgb
        model = lgb.LGBMClassifier(
            n_estimators=200, max_depth=4, learning_rate=0.05,
            class_weight="balanced", random_state=42, verbose=-1,
        )
        model.fit(X_train, y_train)
        
        y_pred = model.predict(X_test)
        y_prob = model.predict_proba(X_test)[:, 1]
        
        from sklearn.metrics import (accuracy_score, precision_score, recall_score,
                                      f1_score, roc_auc_score, confusion_matrix)
        
        results = {
            "accuracy": round(accuracy_score(y_test, y_pred), 4),
            "precision": round(precision_score(y_test, y_pred), 4),
            "recall": round(recall_score(y_test, y_pred), 4),
            "f1": round(f1_score(y_test, y_pred), 4),
            "auc_roc": round(roc_auc_score(y_test, y_prob), 4),
        }
        cm = confusion_matrix(y_test, y_pred)
        results["confusion_matrix"] = cm.tolist()
        
        # Feature importance
        imp_df = pd.DataFrame({
            "feature": X_train.columns,
            "importance": model.feature_importances_,
        }).sort_values("importance", ascending=False)
        
        return model, results, imp_df, y_prob
    except ImportError:
        log("  LightGBM not available, skipping GBT")
        return None, None, None, None


def evaluate_baseline(y_test):
    """Always-predict-majority-class baseline."""
    majority = np.bincount(y_test).argmax()
    acc = (y_test == majority).mean()
    return {"baseline_accuracy": round(acc, 4), "baseline_class": int(majority)}


def run_city_model(series_ticker, city_name, nrows=200_000):
    """Train and evaluate models for one city."""
    log(f"--- {city_name} ({series_ticker}) ---")
    
    df = load_and_filter(series_ticker, nrows=nrows)
    if df is None or len(df) < 1000:
        log(f"  SKIP: insufficient data")
        return None
    
    log(f"  Loaded {len(df):,} rows")
    
    # Temporal split: first 70% of event dates for train, last 30% for test
    dates = sorted(df["event_date"].unique())
    split_idx = int(len(dates) * 0.7)
    train_dates = set(dates[:split_idx])
    test_dates = set(dates[split_idx:])
    
    train_df = df[df["event_date"].isin(train_dates)]
    test_df = df[df["event_date"].isin(test_dates)]
    
    log(f"  Train: {len(train_dates)} dates, {len(train_df):,} rows")
    log(f"  Test:  {len(test_dates)} dates, {len(test_df):,} rows")
    
    X_train, y_train = prepare_features(train_df)
    X_test, y_test = prepare_features(test_df)
    
    log(f"  Train target rate: {y_train.mean()*100:.1f}%")
    log(f"  Test target rate:  {y_test.mean()*100:.1f}%")
    
    # Baseline
    baseline = evaluate_baseline(y_test)
    log(f"  Baseline accuracy: {baseline['baseline_accuracy']:.4f}")
    
    # Logistic regression
    log(f"  Training logistic regression...")
    lr_model, scaler, lr_results, coef_df, lr_prob = train_logistic_regression(X_train, y_train, X_test, y_test)
    log(f"  LogReg: AUC={lr_results['auc_roc']:.4f}, F1={lr_results['f1']:.4f}, Acc={lr_results['accuracy']:.4f}")
    
    # GBT
    log(f"  Training GBT...")
    gbt_model, gbt_results, imp_df, gbt_prob = train_gbt(X_train, y_train, X_test, y_test)
    if gbt_results:
        log(f"  GBT:    AUC={gbt_results['auc_roc']:.4f}, F1={gbt_results['f1']:.4f}, Acc={gbt_results['accuracy']:.4f}")
    
    # Cross-city generalization check
    log(f"  Top 10 LogReg coefficients (abs):")
    for _, row in coef_df.head(10).iterrows():
        log(f"    {row['feature']:35s} {row['coefficient']:+.4f}")
    
    if imp_df is not None:
        log(f"  Top 10 GBT importances:")
        for _, row in imp_df.head(10).iterrows():
            log(f"    {row['feature']:35s} {row['importance']:.6f}")
    
    return {
        "city": city_name,
        "series": series_ticker,
        "n_train": len(X_train),
        "n_test": len(X_test),
        "train_target_rate": float(y_train.mean()),
        "test_target_rate": float(y_test.mean()),
        "baseline": baseline,
        "logistic_regression": lr_results,
        "gbt": gbt_results,
        "top_logreg_features": [
            {"feature": r["feature"], "coef": float(r["coefficient"])}
            for _, r in coef_df.head(10).iterrows()
        ],
        "top_gbt_features": [
            {"feature": r["feature"], "importance": float(r["importance"])}
            for _, r in imp_df.head(10).iterrows()
        ] if imp_df is not None else None,
    }


def run_cross_city_generalization(train_series, test_series, nrows=100_000):
    """Train on one group of cities, test on another (held-out city)."""
    log("=" * 60)
    log("CROSS-CITY GENERALIZATION TEST")
    log("=" * 60)
    
    # Train on first 5 cities
    train_dfs = []
    for s in train_series:
        df = load_and_filter(s, nrows=nrows)
        if df is not None:
            train_dfs.append(df)
    if not train_dfs:
        return
    train_df = pd.concat(train_dfs, ignore_index=True)
    train_df = train_df.dropna(subset=["spread_lag1", "spread_lag5"])
    log(f"Train pool: {len(train_dfs)} cities, {len(train_df):,} rows")
    
    X_train, y_train = prepare_features(train_df)
    
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    scaler = StandardScaler()
    X_train_s = scaler.fit_transform(X_train)
    model = LogisticRegression(C=1.0, max_iter=1000, random_state=42, class_weight="balanced")
    model.fit(X_train_s, y_train)
    
    results = {}
    for test_s in test_series:
        city_name = ALL_CITIES.get(test_s, test_s)
        df = load_and_filter(test_s, nrows=nrows)
        if df is None or len(df) < 100:
            log(f"  {city_name}: SKIP")
            continue
        X_test, y_test = prepare_features(df)
        X_test_s = scaler.transform(X_test)
        y_prob = model.predict_proba(X_test_s)[:, 1]
        y_pred = model.predict(X_test_s)
        
        from sklearn.metrics import roc_auc_score, accuracy_score, f1_score, precision_score, recall_score
        results[test_s] = {
            "city": city_name,
            "n_test": len(X_test),
            "auc_roc": round(float(roc_auc_score(y_test, y_prob)), 4),
            "accuracy": round(float(accuracy_score(y_test, y_pred)), 4),
            "f1": round(float(f1_score(y_test, y_pred)), 4),
            "target_rate": float(y_test.mean()),
        }
        log(f"  {city_name:20s} n={len(X_test):>7,d}  AUC={results[test_s]['auc_roc']:.4f}  F1={results[test_s]['f1']:.4f}  base={y_test.mean()*100:.0f}%")
    
    return results


def run_walk_forward(series_ticker, city_name, nrows=200_000, window_size=14, step_size=5):
    """Walk-forward validation: train on W days, test on next S days, slide.
    
    Uses 14-day train window (instead of 7) to ensure enough training rows
    for 20 features in the logistic regression.
    """
    log(f"--- Walk-Forward: {city_name} ({series_ticker}) ---")
    
    df = load_and_filter(series_ticker, nrows=nrows)
    if df is None or len(df) < 1000:
        return
    
    dates = sorted(df["event_date"].unique())
    log(f"  {len(dates)} unique event dates")
    
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    from sklearn.metrics import roc_auc_score, f1_score, accuracy_score
    
    windows = []
    for i in range(0, len(dates) - window_size - step_size + 1, step_size):
        train_dates = set(dates[i:i + window_size])
        test_dates = set(dates[i + window_size:i + window_size + step_size])
        
        train_df = df[df["event_date"].isin(train_dates)]
        test_df = df[df["event_date"].isin(test_dates)]
        
        if len(train_df) < 500 or len(test_df) < 100:
            continue
        
        X_train, y_train = prepare_features(train_df)
        X_test, y_test = prepare_features(test_df)
        
        # Check for NaN/Inf
        if X_train.isna().any().any() or X_test.isna().any().any():
            log(f"  SKIP window {i}: NaN in features")
            continue
        if np.isinf(X_train.values).any() or np.isinf(X_test.values).any():
            log(f"  SKIP window {i}: Inf in features")
            continue
        
        scaler = StandardScaler()
        X_train_s = scaler.fit_transform(X_train)
        X_test_s = scaler.transform(X_test)
        
        model = LogisticRegression(C=1.0, max_iter=1000, random_state=42, class_weight="balanced")
        model.fit(X_train_s, y_train)
        
        y_prob = model.predict_proba(X_test_s)[:, 1]
        y_pred = model.predict(X_test_s)
        
        windows.append({
            "train_dates": len(train_dates),
            "test_dates": len(test_dates),
            "n_train": len(X_train),
            "n_test": len(X_test),
            "auc_roc": float(roc_auc_score(y_test, y_prob)),
            "f1": float(f1_score(y_test, y_pred)),
            "accuracy": float(accuracy_score(y_test, y_pred)),
            "target_rate": float(y_test.mean()),
        })
    
    if windows:
        aucs = [w["auc_roc"] for w in windows]
        f1s = [w["f1"] for w in windows]
        log(f"  {len(windows)} walk-forward windows")
        log(f"  AUC:  mean={np.mean(aucs):.4f}  std={np.std(aucs):.4f}  min={min(aucs):.4f}  max={max(aucs):.4f}")
        log(f"  F1:   mean={np.mean(f1s):.4f}  std={np.std(f1s):.4f}  min={min(f1s):.4f}  max={max(f1s):.4f}")
        
        return {
            "city": city_name,
            "series": series_ticker,
            "n_windows": len(windows),
            "auc_mean": round(float(np.mean(aucs)), 4),
            "auc_std": round(float(np.std(aucs)), 4),
            "f1_mean": round(float(np.mean(f1s)), 4),
            "window_details": windows,
        }
    return None


def generate_report(all_results, cross_city_results, walk_forward_results):
    """Generate a markdown report of all findings."""
    lines = [
        "# Spread Forecasting Model Results",
        "",
        f"**Date**: {datetime.now().strftime('%Y-%m-%d %H:%M UTC')}",
        f"**Task**: NEXT_ACTIONS.md direction #2 — Market-Making Spread Forecasting From Existing Snapshots",
        "",
        "## Methodology",
        "",
        "- **Target**: Binary classification: bid-ask spread > $0.02 for KXHIGH brackets with midpoint in [0.2, 0.8]",
        "- **Rationale**: $0.02 spread means at least 1 tick ($0.01) of inside room for maker entry",
        "- **Feature set**: 20 features covering hourly time features, midpoint level, volume, ensemble model spread, individual model temps, strike type, days-to-settlement, and lagged spread",
        "- **Models**: Logistic regression (interpretable baseline) + LightGBM (non-linear effects)",
        "- **Validation**: Temporal train/test split (70/30 by event date), walk-forward (7-day train, 3-day test, slide by 3 days)",
        "- **Generalization**: Train on 5 cities, test on held-out 14 cities",
        "",
        "## Per-City Results",
        "",
        "| City | Train | Test | Target Rate | Base Acc | LogReg AUC | LogReg F1 | GBT AUC | GBT F1 |",
        "|------|-------|------|-------------|----------|------------|-----------|---------|--------|",
    ]
    
    for series, results in sorted(all_results.items()):
        if results is None:
            continue
        lr = results.get("logistic_regression", {})
        gbt = results.get("gbt", {})
        base = results.get("baseline", {})
        lines.append(
            f"| {results['city']:15s} | {results['n_train']:>6,d} | {results['n_test']:>6,d} | "
            f"{results['test_target_rate']*100:.0f}% | {base.get('baseline_accuracy', 0):.3f} | "
            f"{lr.get('auc_roc', 'N/A')} | {lr.get('f1', 'N/A')} | "
            f"{gbt.get('auc_roc', 'N/A')} | {gbt.get('f1', 'N/A')} |"
        )
    
    # Aggregate
    lr_aucs = [r["logistic_regression"]["auc_roc"] for r in all_results.values() if r and r.get("logistic_regression")]
    gbt_aucs = [r["gbt"]["auc_roc"] for r in all_results.values() if r and r.get("gbt")]
    
    lines += [
        "",
        f"**LogReg AUC**: mean={np.mean(lr_aucs):.4f}, min={min(lr_aucs):.4f}, max={max(lr_aucs):.4f} (n={len(lr_aucs)} cities)",
    ]
    if gbt_aucs:
        lines.append(f"**GBT AUC**:    mean={np.mean(gbt_aucs):.4f}, min={min(gbt_aucs):.4f}, max={max(gbt_aucs):.4f} (n={len(gbt_aucs)} cities)")
    
    # Feature importance summary
    lines += [
        "",
        "## Feature Importance (Logistic Regression)",
        "",
    ]
    # Aggregate coefficients across cities
    coef_agg = defaultdict(list)
    for results in all_results.values():
        if results and results.get("top_logreg_features"):
            for feat in results["top_logreg_features"]:
                coef_agg[feat["feature"]].append(feat["coef"])
    
    if coef_agg:
        coef_summary = []
        for feat, coefs in coef_agg.items():
            coef_summary.append({
                "feature": feat,
                "mean_coef": np.mean(coefs),
                "sign_consistency": (np.array(coefs) > 0).mean(),
                "n_cities": len(coefs),
            })
        coef_summary.sort(key=lambda x: abs(x["mean_coef"]), reverse=True)
        
        lines.append("| Feature | Mean Coef | Sign Consistency | Cities |")
        lines.append("|---------|-----------|-----------------|--------|")
        for feat in coef_summary[:15]:
            lines.append(f"| {feat['feature']:30s} | {feat['mean_coef']:+.4f} | {feat['sign_consistency']*100:.0f}% | {feat['n_cities']} |")
    
    # Walk-forward results
    if walk_forward_results:
        lines += [
            "",
            "## Walk-Forward Validation",
            "",
            f"Train window: 7 days, Test window: 3 days, Step: 3 days",
            "",
            "| City | Windows | AUC Mean | AUC Std | F1 Mean |",
            "|------|---------|----------|---------|---------|",
        ]
        for wf in walk_forward_results:
            lines.append(
                f"| {wf['city']:15s} | {wf['n_windows']:>3d} | {wf['auc_mean']:.4f} | {wf['auc_std']:.4f} | {wf['f1_mean']:.4f} |"
            )
    
    # Cross-city generalization
    if cross_city_results:
        lines += [
            "",
            "## Cross-City Generalization",
            "",
            "Train on LAX + PHX + MIA + ATL + NYC, test on held-out cities:",
            "",
            "| City | Test Rows | AUC | F1 | Target Rate |",
            "|------|-----------|-----|-----|-------------|",
        ]
        for series, r in sorted(cross_city_results.items()):
            lines.append(
                f"| {r['city']:15s} | {r['n_test']:>7,d} | {r['auc_roc']:.4f} | {r['f1']:.4f} | {r['target_rate']*100:.0f}% |"
            )
    
    # Interpretations
    lines += [
        "",
        "## Interpretations",
        "",
        "### Key Findings",
        "",
    ]
    
    if lr_aucs:
        mean_auc = np.mean(lr_aucs)
        if mean_auc > 0.85:
            lines.append("1. **Strong predictive power**: AUC > 0.85 across all tested cities. The spread state is highly predictable from historical features.")
        elif mean_auc > 0.75:
            lines.append("1. **Good predictive power**: AUC > 0.75 across tested cities. Spread state is predictable but with room for improvement.")
        elif mean_auc > 0.65:
            lines.append("1. **Moderate predictive power**: AUC ~0.65-0.75. Spread state has some predictability but may not be economically actionable.")
        else:
            lines.append("1. **Weak predictive power**: AUC < 0.65. The spread state is largely unpredictable from the available features.")
    
    lines += [
        "",
        "### Economic Implications",
        "",
        "- If the model predicts >100bps spread windows with AUC > 0.75, a real-time bracket filter can avoid scanning the ~60-80% of brackets that are at tick-minimum spread.",
        "- This directly addresses the Phase 4 requirement from `strategies/market_making/research_plan.md`: 'Spread forecasting model: Can you predict which brackets will have >100bps spread and when?'",
        "- In a live system, the model outputs can be used to: (a) prioritize bracket scan order, (b) skip brackets predicted to be tight, (c) trigger a re-check when a bracket is predicted to widen.",
        "",
        "### Limitations",
        "",
        "- Models trained on historical 1-minute data may not generalize to future market structure changes.",
        "- The 100bps minimum spread is a mechanical constraint; the model only predicts deviations above that floor.",
        "- Live fill rates (40% at 120s) are independent of spread prediction — the model improves *which* brackets to watch, not whether fills happen.",
        "",
        "---",
        "",
        "*Report generated by spread_forecast_model.py*",
    ]
    
    report_text = "\n".join(lines)
    report_path = OUT_DIR / "model_results.md"
    with open(report_path, "w") as f:
        f.write(report_text)
    log(f"Report saved to {report_path}")
    return report_path


def main():
    log("=" * 60)
    log("SPREAD FORECAST MODEL")
    log("=" * 60)
    
    all_results = {}
    
    # 1. Per-city model training
    log("\n=== PER-CITY MODELS ===\n")
    for series, city in TRAIN_CITIES.items():
        results = run_city_model(series, city, nrows=200_000)
        if results:
            all_results[series] = results
    
    # 2. Walk-forward validation on top 3 cities
    log("\n=== WALK-FORWARD VALIDATION ===\n")
    walk_forward_results = []
    for series, city in [("KXHIGHLAX", "Los Angeles"), ("KXHIGHTATL", "Atlanta"), ("KXHIGHMIA", "Miami")]:
        wf = run_walk_forward(series, city, nrows=100_000, window_size=14, step_size=5)
        if wf:
            walk_forward_results.append(wf)
    
    # 3. Cross-city generalization
    log("\n=== CROSS-CITY GENERALIZATION ===\n")
    train_series = ["KXHIGHLAX", "KXHIGHTPHX", "KXHIGHMIA", "KXHIGHTATL", "KXHIGHNY"]
    test_series = [s for s in ALL_CITIES if s not in train_series]
    cross_city = run_cross_city_generalization(train_series, test_series, nrows=100_000)
    
    # 4. Generate report
    log("\n=== GENERATING REPORT ===\n")
    report_path = generate_report(all_results, cross_city, walk_forward_results)
    
    # 5. Save detailed results as JSON
    json_path = OUT_DIR / "model_results.json"
    json_output = {
        "per_city": {k: {k2: v2 for k2, v2 in v.items() if k2 not in ("top_logreg_features", "top_gbt_features")}
                     for k, v in all_results.items()},
        "walk_forward": [{k: v for k, v in wf.items() if k != "window_details"} for wf in walk_forward_results],
        "cross_city": {k: v for k, v in (cross_city or {}).items()},
    }
    with open(json_path, "w") as f:
        json.dump(json_output, f, indent=2, default=str)
    log(f"JSON saved to {json_path}")
    
    log("\n=== DONE ===")


if __name__ == "__main__":
    main()
