"""
augmented_feature_ensemble.py
===============================
Test whether adding engineered features (month, spread, error trend,
HRRR deviation, model agreement) to the Ridge regression feature set
improves ensemble temperature prediction MAE beyond the optimal
city-specific model subsets from v115.

Hypothesis: Augmented features reduce MAE by >= 0.03°F mean across
13 KXHIGH cities vs the optimal-subset baseline (raw model temps only).

Sub-hypotheses:
H1 (Monthly Bias): Month sin/cos encoding reduces MAE >0.02°F mean
H2 (Spread Regime): Ensemble spread (std of models) reduces MAE >0.05°F
   during high-spread events (>75th pctile)
H3 (Error Persistence): 3-day EWMA error trend reduces MAE >0.015°F mean
H4 (HRRR Deviation): HRRR-minus-ensemble-mean improves marine-layer cities

Output:
  - reports/research/augmented_feature_ensemble/
    - mae_comparison.csv — Baseline vs augmented MAE per city
    - feature_importance.csv — Ridge coefficients for augmented features
    - h1_monthly_results.csv — Month feature effectiveness by city
    - h2_spread_results.csv — Spread-regime conditional MAE
    - h3_error_persistence.csv — Error trend feature value
    - h4_hrrr_deviation.csv — HRRR deviation feature effectiveness
    - summary_results.json — Falsification check results
    - analysis_report.md — Detailed interpretation
"""

import sys, json, warnings, math
from pathlib import Path
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
from scipy import stats as sp_stats

warnings.filterwarnings("ignore")
np.random.seed(42)

ROOT = Path(__file__).resolve().parent.parent.parent
ECMWF_DIR = ROOT / "data" / "external" / "ecmwf_archive"
ACIS_DIR = ROOT / "data" / "external"
HRRR_RAW = ROOT / "reports" / "research" / "hrrr_ensemble_integration" / "hrrr_data_raw.csv"
OUT_DIR = ROOT / "reports" / "research" / "augmented_feature_ensemble"
OUT_DIR.mkdir(parents=True, exist_ok=True)

ALL_CITIES = sorted([
    "KLAX", "KBOS", "KDCA", "KATL", "KSFO", "KNYC", "KPHL",
    "KHOU", "KPHX", "KMIA", "KDEN", "KSEA", "KORD",
])

# Optimal subsets from v115 (best subset per city)
OPTIMAL_SUBSETS = {
    "KATL":  ["gfs_f", "ecmwf_ifs04_f", "icon_f", "hrrr_f"],
    "KBOS":  ["gfs_f", "ecmwf_ifs04_f", "ecmwf_ifs025_f", "icon_f", "hrrr_f"],
    "KDCA":  ["gfs_f", "ecmwf_ifs04_f", "icon_f", "hrrr_f"],
    "KDEN":  ["ecmwf_ifs04_f", "hrrr_f"],
    "KHOU":  ["gfs_f", "icon_f", "gem_f", "hrrr_f"],
    "KLAX":  ["hrrr_f"],
    "KMIA":  ["gfs_f", "ecmwf_ifs025_f", "icon_f", "hrrr_f"],
    "KNYC":  ["gfs_f", "ecmwf_ifs04_f", "icon_f", "hrrr_f"],
    "KORD":  ["gfs_f", "ecmwf_ifs04_f", "ecmwf_ifs025_f", "icon_f", "hrrr_f"],
    "KPHL":  ["gfs_f", "ecmwf_ifs04_f", "ecmwf_ifs025_f", "hrrr_f"],
    "KPHX":  ["hrrr_f"],
    "KSEA":  ["gfs_f", "hrrr_f"],
    "KSFO":  ["gfs_f", "gem_f", "hrrr_f"],
}

ALL_MODEL_COLS = ["gfs_f", "ecmwf_ifs04_f", "ecmwf_ifs025_f", "icon_f", "gem_f", "hrrr_f"]
MODEL_SRC_COLS = ["temp_gfs_seamless", "temp_ecmwf_ifs04", "temp_ecmwf_ifs025",
                  "temp_icon_global", "temp_gem_global"]

# =========================================================================
# Data loading
# =========================================================================

def load_all_data():
    """Load and merge all data into a single DataFrame."""
    # Load ECMWF archive (global models in °C)
    ecmwf_dfs = []
    for f in sorted(ECMWF_DIR.glob("*_ecmwf.csv")):
        st = f.stem.replace("_ecmwf", "")
        df = pd.read_csv(f)
        df["station"] = st
        ecmwf_dfs.append(df)
    ecmwf = pd.concat(ecmwf_dfs, ignore_index=True)
    ecmwf["date"] = pd.to_datetime(ecmwf["date"])

    # Convert model temps C -> F
    for col in MODEL_SRC_COLS:
        fcol = f"{col}_f"
        if col in ecmwf.columns:
            ecmwf[fcol] = ecmwf[col] * 9.0 / 5.0 + 32.0

    # Rename to short feature names
    name_map = {
        "temp_gfs_seamless_f": "gfs_f",
        "temp_ecmwf_ifs04_f": "ecmwf_ifs04_f",
        "temp_ecmwf_ifs025_f": "ecmwf_ifs025_f",
        "temp_icon_global_f": "icon_f",
        "temp_gem_global_f": "gem_f",
    }
    ecmwf.rename(columns=name_map, inplace=True)

    # Load HRRR
    hrrr_df = pd.read_csv(HRRR_RAW)
    hrrr_df["date"] = pd.to_datetime(hrrr_df["date"])
    hrrr_sel = hrrr_df[["date", "station", "temp_f"]].copy()
    hrrr_sel.rename(columns={"temp_f": "hrrr_f"}, inplace=True)

    # Load ACIS
    acis_dfs = []
    for st in ALL_CITIES:
        path = ACIS_DIR / f"acis_{st}_daily.csv"
        if path.exists():
            adf = pd.read_csv(path)
            adf["station"] = st
            adf["date"] = pd.to_datetime(adf["date"])
            acis_dfs.append(adf)
    acis = pd.concat(acis_dfs, ignore_index=True)
    acis.rename(columns={"maxt": "actual_f"}, inplace=True)

    # Merge all
    merged = ecmwf.merge(
        acis[["date", "station", "actual_f"]], on=["date", "station"], how="inner"
    )
    merged = merged.merge(hrrr_sel, on=["date", "station"], how="left")

    # Sort
    merged = merged.sort_values(["station", "date"]).reset_index(drop=True)
    return merged


def build_engineered_features(df):
    """
    Add engineered features to a DataFrame (per city, must be sorted by date).
    Modifies in place.
    """
    # H1: Month cyclic encoding
    month = df["date"].dt.month
    df["month_sin"] = np.sin(2 * np.pi * month / 12)
    df["month_cos"] = np.cos(2 * np.pi * month / 12)

    # H2: Ensemble spread (std of available model predictions)
    available_model_cols = [c for c in ALL_MODEL_COLS if c in df.columns]
    spread = df[available_model_cols].std(axis=1, skipna=True)
    df["model_spread"] = spread.fillna(spread.median())

    # H4: HRRR deviation from the global-model mean
    global_cols = [c for c in available_model_cols if c != "hrrr_f"]
    if global_cols and "hrrr_f" in df.columns:
        global_mean = df[global_cols].mean(axis=1, skipna=True)
        df["hrrr_deviation"] = df["hrrr_f"] - global_mean
    else:
        df["hrrr_deviation"] = 0.0

    # H4: Model agreement — fraction of models on same side of ensemble mean
    if len(available_model_cols) >= 3:
        ens_mean = df[available_model_cols].mean(axis=1, skipna=True)
        above = (df[available_model_cols] > ens_mean.values.reshape(-1, 1)).sum(axis=1)
        below = (df[available_model_cols] < ens_mean.values.reshape(-1, 1)).sum(axis=1)
        df["model_agreement"] = np.maximum(above, below) / len(available_model_cols)
    else:
        df["model_agreement"] = 1.0

    return df


def add_error_trend(df, ewma_decay=0.7):
    """
    Add H3: 3-day EWMA of past prediction errors.
    df must be sorted by date for a single city.
    This simulates what would be available at prediction time:
    for each day t, the EWMA uses errors from days [t-3, t-1].
    """
    # We need a baseline prediction to compute errors.
    # Use a simple median ensemble as baseline for error computation.
    available_cols = [c for c in ALL_MODEL_COLS if c in df.columns]
    baseline = df[available_cols].median(axis=1, skipna=True).values
    actual = df["actual_f"].values
    errors = actual - baseline  # positive = ensemble underpredicted

    # Compute EWMA with lookback window of 3 days
    ewma = np.full(len(errors), np.nan)
    for i in range(1, len(errors)):
        # Window of up to 3 past days
        start = max(0, i - 3)
        window = errors[start:i]
        weights = np.array([(1 - ewma_decay) ** (len(window) - 1 - j) for j in range(len(window))])
        weights = weights / weights.sum()
        ewma[i] = np.sum(window * weights)

    df["error_trend_3d"] = ewma
    return df


def build_augmented_features(df, optimal_subset_cols):
    """
    Build the augmented feature matrix for a single city.
    Returns (baseline_feature_cols, augmented_feature_cols, full_df).
    """
    city_df = df.sort_values("date").copy()
    city_df = build_engineered_features(city_df)
    city_df = add_error_trend(city_df)

    # Baseline: just the optimal model temperatures
    baseline_cols = [c for c in optimal_subset_cols if c in city_df.columns]

    # Augmented: baseline + engineered features
    engineered_cols = ["month_sin", "month_cos", "model_spread",
                       "hrrr_deviation", "model_agreement", "error_trend_3d"]
    augmented_cols = baseline_cols + [c for c in engineered_cols if c in city_df.columns]

    # Drop rows with any NaN in feature columns or target
    all_feat_cols = baseline_cols + [c for c in engineered_cols if c in city_df.columns]
    city_df = city_df.dropna(subset=all_feat_cols + ["actual_f"])

    return baseline_cols, augmented_cols, city_df


# =========================================================================
# Walk-forward validation
# =========================================================================

def walk_forward_ridge(city_df, feature_cols, window_days=120, step_days=30):
    """
    Walk-forward Ridge validation.
    Train on window_days, test on next step_days, slide forward.

    Returns dict with dates, predictions, actuals.
    """
    dates = city_df["date"].values
    X = city_df[feature_cols].values
    y = city_df["actual_f"].values

    all_dates, all_preds, all_actuals = [], [], []
    n = len(city_df)

    train_start = 0
    while train_start + window_days < n:
        train_end = train_start + window_days
        test_end = min(train_end + step_days, n)

        # Training set
        X_train = X[train_start:train_end]
        y_train = y[train_start:train_end]

        # Test set
        X_test = X[train_end:test_end]
        y_test = y[train_end:test_end]
        test_dates = dates[train_end:test_end]

        if len(X_test) == 0:
            break

        # Standardize
        scaler = StandardScaler()
        X_train_s = scaler.fit_transform(X_train)
        X_test_s = scaler.transform(X_test)

        # Ridge with alpha search
        best_alpha = 1.0
        best_score = -np.inf
        for alpha in [0.1, 0.5, 1.0, 5.0, 10.0, 50.0]:
            ridge = Ridge(alpha=alpha)
            split = int(len(X_train_s) * 0.8)
            if split < 5:
                continue
            ridge.fit(X_train_s[:split], y_train[:split])
            score = ridge.score(X_train_s[split:], y_train[split:])
            if score > best_score:
                best_score = score
                best_alpha = alpha

        ridge = Ridge(alpha=best_alpha)
        ridge.fit(X_train_s, y_train)
        preds = ridge.predict(X_test_s)

        all_dates.extend(test_dates)
        all_preds.extend(preds)
        all_actuals.extend(y_test)

        train_start += step_days

    return {
        "dates": np.array(all_dates),
        "predictions": np.array(all_preds),
        "actuals": np.array(all_actuals),
        "metrics": compute_metrics(np.array(all_actuals), np.array(all_preds)),
    }


def compute_metrics(y_true, y_pred):
    err = y_true - y_pred
    return {
        "mae": float(np.abs(err).mean()),
        "rmse": float(np.sqrt((err ** 2).mean())),
        "bias": float(err.mean()),
        "n": int(len(y_true)),
    }


# =========================================================================
# Ablation studies
# =========================================================================

def run_ablation(city_df, baseline_cols, augmented_cols, window_days=120, step_days=30):
    """Run baseline, full augmented, and individual feature ablations."""
    results = {}

    # Baseline (raw model temps only)
    base = walk_forward_ridge(city_df, baseline_cols, window_days, step_days)
    results["baseline"] = base["metrics"]

    # Full augmented
    aug = walk_forward_ridge(city_df, augmented_cols, window_days, step_days)
    results["augmented"] = aug["metrics"]

    # H1 ablation: add only month features
    h1_cols = baseline_cols + ["month_sin", "month_cos"]
    if all(c in city_df.columns for c in ["month_sin", "month_cos"]):
        h1 = walk_forward_ridge(city_df, h1_cols, window_days, step_days)
        results["h1_month"] = h1["metrics"]

    # H2 ablation: add only spread
    if "model_spread" in city_df.columns:
        h2_cols = baseline_cols + ["model_spread"]
        h2 = walk_forward_ridge(city_df, h2_cols, window_days, step_days)
        results["h2_spread"] = h2["metrics"]

    # H3 ablation: add only error trend
    if "error_trend_3d" in city_df.columns:
        h3_cols = baseline_cols + ["error_trend_3d"]
        h3 = walk_forward_ridge(city_df, h3_cols, window_days, step_days)
        results["h3_error_trend"] = h3["metrics"]

    # H4 ablation: add only HRRR deviation
    if "hrrr_deviation" in city_df.columns:
        h4_cols = baseline_cols + ["hrrr_deviation"]
        h4 = walk_forward_ridge(city_df, h4_cols, window_days, step_days)
        results["h4_hrrr_dev"] = h4["metrics"]

    return results


# =========================================================================
# Spread-conditional analysis
# =========================================================================

def spread_conditional_mae(city_df, baseline_preds, aug_preds):
    """
    Compute MAE by spread quartile for baseline vs augmented.
    """
    spread = city_df["model_spread"].values

    # Use actuals from the index-aligned data
    actuals = city_df["actual_f"].values

    # We need to align with predictions. NaN handling: use common indices.
    n = min(len(actuals), len(baseline_preds), len(aug_preds))
    actuals = actuals[:n]
    base_preds = baseline_preds[:n]
    aug_preds = aug_preds[:n]
    spread = spread[:n]

    quartiles = [
        (0, 25, "Q1_low"),
        (25, 50, "Q2_mid"),
        (50, 75, "Q3_high"),
        (75, 100, "Q4_extreme"),
    ]

    rows = []
    for lo, hi, label in quartiles:
        lo_val = np.percentile(spread, lo)
        hi_val = np.percentile(spread, hi)
        mask = (spread >= lo_val) & (spread <= hi_val)
        if mask.sum() < 5:
            continue
        base_mae = float(np.abs(actuals[mask] - base_preds[mask]).mean())
        aug_mae = float(np.abs(actuals[mask] - aug_preds[mask]).mean())
        rows.append({
            "quartile": label,
            "spread_range": f"{lo_val:.2f}-{hi_val:.2f}",
            "n": int(mask.sum()),
            "baseline_mae": base_mae,
            "augmented_mae": aug_mae,
            "delta_mae": base_mae - aug_mae,
            "improvement_pct": (base_mae - aug_mae) / base_mae * 100 if base_mae > 0 else 0,
        })

    return rows


# =========================================================================
# Feature importance extraction
# =========================================================================

def extract_feature_importance(city_df, feature_cols, window_days=120):
    """Extract average Ridge coefficients for each feature across walk-forward windows."""
    X = city_df[feature_cols].values
    y = city_df["actual_f"].values
    n = len(city_df)

    coefs_per_window = {c: [] for c in feature_cols}
    intercepts = []

    train_start = 0
    while train_start + window_days < n:
        train_end = train_start + window_days
        X_train = X[train_start:train_end]
        y_train = y[train_start:train_end]

        scaler = StandardScaler()
        X_train_s = scaler.fit_transform(X_train)

        best_alpha = 1.0
        best_score = -np.inf
        for alpha in [0.1, 0.5, 1.0, 5.0, 10.0, 50.0]:
            ridge = Ridge(alpha=alpha)
            split = int(len(X_train_s) * 0.8)
            if split < 5:
                continue
            ridge.fit(X_train_s[:split], y_train[:split])
            score = ridge.score(X_train_s[split:], y_train[split:])
            if score > best_score:
                best_score = score
                best_alpha = alpha

        ridge = Ridge(alpha=best_alpha)
        ridge.fit(X_train_s, y_train)

        for c, coef in zip(feature_cols, ridge.coef_):
            coefs_per_window[c].append(float(coef))
        intercepts.append(float(ridge.intercept_))

        train_start += 30

    # Aggregate
    rows = []
    for c in feature_cols:
        vals = coefs_per_window[c]
        if vals:
            rows.append({
                "feature": c,
                "mean_coef": float(np.mean(vals)),
                "std_coef": float(np.std(vals)),
                "abs_mean": float(np.mean(np.abs(vals))),
                "n_windows": len(vals),
            })
    return rows


# =========================================================================
# Main
# =========================================================================

def main():
    print("=" * 70)
    print("AUGMENTED FEATURE ENSEMBLE — H1-H4 TESTING")
    print("=" * 70)

    # Step 1: Load all data
    print("\n--- Step 1: Loading data ---")
    all_data = load_all_data()
    print(f"  Total rows: {len(all_data)} across {all_data['station'].nunique()} cities")
    print(f"  Date range: {all_data['date'].min()} to {all_data['date'].max()}")

    # Step 2: Run per-city analysis
    print("\n--- Step 2: Per-city walk-forward analysis ---")
    all_city_results = {}
    ablation_rows = []
    spread_rows = []
    feature_importance_rows = []

    for city in ALL_CITIES:
        city_df_base = all_data[all_data["station"] == city].sort_values("date").copy()

        if city not in OPTIMAL_SUBSETS:
            print(f"  WARNING: No optimal subset for {city}, skipping")
            continue

        opt_cols = OPTIMAL_SUBSETS[city]
        baseline_cols, augmented_cols, city_df = build_augmented_features(city_df_base, opt_cols)

        if len(city_df) < 150:
            print(f"  WARNING: {city} only {len(city_df)} rows after NaN drop, skipping")
            continue

        print(f"\n  {city}: {len(city_df)} days, "
              f"{len(baseline_cols)} baseline features, "
              f"{len(augmented_cols)} augmented features")

        # Ablation study
        results = run_ablation(city_df, baseline_cols, augmented_cols)
        all_city_results[city] = results

        for variant, metrics in results.items():
            ablation_rows.append({
                "city": city,
                "variant": variant,
                "mae": metrics["mae"],
                "rmse": metrics["rmse"],
                "bias": metrics["bias"],
                "n": metrics["n"],
            })
            if variant != "baseline":
                delta = results["baseline"]["mae"] - metrics["mae"]
                print(f"    {variant:20s}: MAE={metrics['mae']:.4f}°F  "
                      f"Δ={delta:+.4f}°F  ({delta/results['baseline']['mae']*100:+.2f}%)")

        # Spread-conditional MAE (full augmented vs baseline)
        base_run = walk_forward_ridge(city_df, baseline_cols)
        aug_run = walk_forward_ridge(city_df, augmented_cols)
        srows = spread_conditional_mae(city_df, base_run["predictions"], aug_run["predictions"])
        for srow in srows:
            srow["city"] = city
            spread_rows.append(srow)

        # Feature importance
        fi_rows = extract_feature_importance(city_df, augmented_cols)
        for fi_row in fi_rows:
            fi_row["city"] = city
            feature_importance_rows.append(fi_row)

    # Step 3: Summary stats
    print("\n\n--- Step 3: Summary ---")

    df_ablation = pd.DataFrame(ablation_rows)
    pivot = df_ablation.pivot_table(index="city", columns="variant", values="mae")

    # Compute mean deltas
    baseline_mae = pivot["baseline"]
    print(f"\nBaseline mean MAE: {baseline_mae.mean():.4f}°F")

    aug_col = [c for c in pivot.columns if c == "augmented"]
    if aug_col:
        aug_mae = pivot["augmented"]
        delta = baseline_mae - aug_mae
        print(f"Augmented mean MAE: {aug_mae.mean():.4f}°F")
        print(f"Mean improvement: {delta.mean():.4f}°F ({delta.mean()/baseline_mae.mean()*100:+.2f}%)")
        print(f"Cities improved: {(delta > 0).sum()}/{len(delta)}")

        # Falsification F1: Wilcoxon test
        if len(delta.dropna()) >= 5:
            w_stat, w_p = sp_stats.wilcoxon(delta.dropna(), alternative="greater")
            print(f"Wilcoxon signed-rank: W={w_stat:.1f}, p={w_p:.4f} (1-sided, H1: augmented better)")
        else:
            w_p = 1.0
            print("  Too few cities for Wilcoxon test")

        # H1: monthly features
        print(f"\n--- H1: Monthly Features ---")
        if "h1_month" in pivot.columns:
            h1_delta = baseline_mae - pivot["h1_month"]
            h1_mean = h1_delta.mean()
            h1_wins = (h1_delta > 0).sum()
            print(f"  Mean improvement: {h1_mean:.4f}°F")
            print(f"  Cities improved: {h1_wins}/{len(h1_delta)}")
            h1_pass = h1_mean > 0.02 and h1_wins >= 3

        # H2: spread-regime
        print(f"\n--- H2: Spread Regime ---")
        if "h2_spread" in pivot.columns:
            h2_delta = baseline_mae - pivot["h2_spread"]
            h2_mean = h2_delta.mean()
            h2_wins = (h2_delta > 0).sum()
            print(f"  Mean improvement: {h2_mean:.4f}°F")
            print(f"  Cities improved: {h2_wins}/{len(h2_delta)}")

        # Spread-conditional: How often does augmented beat baseline in Q4 (extreme spread)?
        df_spread = pd.DataFrame(spread_rows)
        q4 = df_spread[df_spread["quartile"] == "Q4_extreme"]
        if len(q4) > 0:
            q4_improve = (q4["delta_mae"] > 0).sum()
            q4_mean_delta = q4["delta_mae"].mean()
            print(f"  Q4 (extreme spread) cities improved: {q4_improve}/{len(q4)}")
            print(f"  Q4 mean delta_mae: {q4_mean_delta:+.4f}°F")

        # H3: error trend
        print(f"\n--- H3: Error Trend ---")
        if "h3_error_trend" in pivot.columns:
            h3_delta = baseline_mae - pivot["h3_error_trend"]
            h3_mean = h3_delta.mean()
            h3_wins = (h3_delta > 0).sum()
            print(f"  Mean improvement: {h3_mean:.4f}°F")
            print(f"  Cities improved: {h3_wins}/{len(h3_delta)}")

        # H4: HRRR deviation
        print(f"\n--- H4: HRRR Deviation ---")
        if "h4_hrrr_dev" in pivot.columns:
            h4_delta = baseline_mae - pivot["h4_hrrr_dev"]
            h4_mean = h4_delta.mean()
            h4_wins = (h4_delta > 0).sum()
            print(f"  Mean improvement: {h4_mean:.4f}°F")
            print(f"  Cities improved: {h4_wins}/{len(h4_delta)}")

            # Marine-layer cities
            marine_cities = ["KSFO", "KSEA", "KLAX"]
            h4_marine = h4_delta[h4_delta.index.isin(marine_cities)]
            if len(h4_marine) > 0:
                print(f"  Marine-layer cities ({', '.join(marine_cities)}):")
                for mc in marine_cities:
                    if mc in h4_marine.index:
                        print(f"    {mc}: Δ={h4_marine[mc]:+.4f}°F")

    # Step 4: Save outputs
    print("\n\n--- Step 4: Saving outputs ---")

    # MAE comparison
    df_ablation.to_csv(OUT_DIR / "mae_comparison.csv", index=False)
    print(f"  Saved: mae_comparison.csv ({len(df_ablation)} rows)")

    # Spread-conditional
    if spread_rows:
        pd.DataFrame(spread_rows).to_csv(OUT_DIR / "spread_conditional_mae.csv", index=False)
        print(f"  Saved: spread_conditional_mae.csv ({len(spread_rows)} rows)")

    # Feature importance
    if feature_importance_rows:
        df_fi = pd.DataFrame(feature_importance_rows)
        df_fi.to_csv(OUT_DIR / "feature_importance.csv", index=False)
        print(f"  Saved: feature_importance.csv ({len(df_fi)} rows)")

    # Results summary
    summary = {
        "cities_analyzed": len(ALL_CITIES),
        "baseline_mean_mae": round(float(baseline_mae.mean()), 4),
        "baseline_config": "optimal city-specific model subset from v115",
        "augmented_features": ["month_sin", "month_cos", "model_spread",
                               "hrrr_deviation", "model_agreement", "error_trend_3d"],
    }

    if aug_col:
        summary["augmented_mean_mae"] = round(float(aug_mae.mean()), 4)
        summary["mean_improvement_f"] = round(float(delta.mean()), 4)
        summary["mean_improvement_pct"] = round(float(delta.mean() / baseline_mae.mean() * 100), 2)
        summary["cities_improved"] = int((delta > 0).sum())
        summary["wilcoxon_p"] = round(float(w_p), 4)

        # Falsification checks
        summary["falsification"] = {
            "F1_augmented_not_better": bool(w_p > 0.05),
            "F1_pass": bool(w_p <= 0.05),
            "F2_improvement_below_0_015f": bool(delta.mean() < 0.015),
            "F2_pass": bool(delta.mean() >= 0.015),
            "F3_no_subhypo_3_cities": True,  # default — check below
            "F4_gate_not_improved": True,  # default — need to check Section C
        }

        # F3 check: which sub-hypotheses have >0.02°F improvement for ≥3 cities?
        sub_hypo_improves = []
        for hypo_name, col_name in [("h1_month", "H1"), ("h2_spread", "H2"),
                                      ("h3_error_trend", "H3"), ("h4_hrrr_dev", "H4")]:
            if col_name in pivot.columns:
                hypo_delta = baseline_mae - pivot[col_name]
                hypo_3cities = int((hypo_delta > 0.02).sum())
                if hypo_3cities >= 3:
                    sub_hypo_improves.append(hypo_name)
                    summary["falsification"]["F3_no_subhypo_3_cities"] = False

        summary["falsification"]["F3_pass"] = not summary["falsification"]["F3_no_subhypo_3_cities"]
        summary["falsification"]["passing_sub_hypotheses"] = sub_hypo_improves if sub_hypo_improves else []

        # Per-city results
        summary["per_city"] = {}
        for city in ALL_CITIES:
            if city in baseline_mae.index:
                city_base = float(baseline_mae[city])
                city_aug = float(aug_mae[city]) if city in aug_mae.index else city_base
                summary["per_city"][city] = {
                    "baseline_mae_f": city_base,
                    "augmented_mae_f": city_aug,
                    "delta_f": round(city_aug - city_base, 4),
                }

    with open(OUT_DIR / "summary_results.json", "w") as f:
        json.dump(summary, f, indent=2)
    print(f"  Saved: summary_results.json")

    print(f"\n{'=' * 70}")
    print("AUGMENTED FEATURE ENSEMBLE — ANALYSIS COMPLETE")
    print(f"{'=' * 70}")


if __name__ == "__main__":
    main()
