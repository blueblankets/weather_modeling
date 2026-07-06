"""
seasonal_rolling_ridge.py
==========================
Upgrade the ensemble beyond a single static Ridge model.

Tests two hypotheses:
  1. **Seasonal Ridge**: Model biases change with season (winter vs summer).
     Per-season coefficients should outperform a single year-round model.
  2. **Rolling-window Ridge**: Model accuracy drifts over time. A rolling
     60-day retrain captures evolving biases better than a long static fit.

If either hypothesis holds, we replace the static ridge_coefficients_4model.json
with a time-aware ensemble that should improve the discrepancy signal.

Data:
  - ECMWF archive: data/external/ecmwf_archive/{station}_ecmwf.csv (2024-01 to 2026-06)
  - ACIS ground truth: data/external/acis_{station}_daily.csv

Outputs:
  - reports/research/seasonal_rolling_ridge/results.csv
  - reports/research/seasonal_rolling_ridge/seasonal_coefficients.json
  - reports/research/seasonal_rolling_ridge/rolling_vs_static_comparison.csv
"""

import json
import warnings
from pathlib import Path
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge

warnings.filterwarnings("ignore")
np.random.seed(42)

ROOT = Path(__file__).resolve().parent.parent.parent
ECMWF_DIR = ROOT / "data" / "external" / "ecmwf_archive"
ACIS_DIR = ROOT / "data" / "external"
OUT_DIR = ROOT / "reports" / "research" / "seasonal_rolling_ridge"
OUT_DIR.mkdir(parents=True, exist_ok=True)

STRONG_CITIES = ["KLAX", "KBOS", "KDCA", "KATL"]
ALL_CITIES = sorted([
    "KLAX", "KBOS", "KDCA", "KATL", "KSFO", "KNYC", "KPHL",
    "KHOU", "KPHX", "KMIA", "KDEN", "KSEA", "KORD",
])

# ---- Load Data ----

def load_data():
    """Load and merge ECMWF + ACIS data for all cities."""
    # Load ECMWF archive
    ecmwf_list = []
    for f in sorted(ECMWF_DIR.glob("*_ecmwf.csv")):
        st = f.stem.replace("_ecmwf", "")
        df = pd.read_csv(f)
        df["station"] = st
        ecmwf_list.append(df)
    ecmwf = pd.concat(ecmwf_list, ignore_index=True)
    ecmwf["date"] = pd.to_datetime(ecmwf["date"])

    # Convert model temps C -> F
    for col in ["temp_gfs_seamless", "temp_icon_global", "temp_gem_global", 
                "temp_ecmwf_ifs025", "temp_ecmwf_ifs04"]:
        if col in ecmwf.columns:
            ecmwf[f"{col}_f"] = ecmwf[col] * 9.0 / 5.0 + 32.0

    # Load ACIS
    acis_list = []
    for st in ALL_CITIES:
        path = ACIS_DIR / f"acis_{st}_daily.csv"
        if path.exists():
            df = pd.read_csv(path)
            df["station"] = st
            df["date"] = pd.to_datetime(df["date"])
            acis_list.append(df)
    acis = pd.concat(acis_list, ignore_index=True)

    # Merge
    merged = ecmwf.merge(acis[["date", "station", "maxt"]], on=["date", "station"], how="inner")
    merged.rename(columns={"maxt": "actual_temp_f"}, inplace=True)
    merged["month"] = merged["date"].dt.month
    merged["year"] = merged["date"].dt.year

    # Define seasons
    def season(m):
        if m in [12, 1, 2]:
            return "DJF"  # winter
        elif m in [3, 4, 5]:
            return "MAM"  # spring
        elif m in [6, 7, 8]:
            return "JJA"  # summer
        else:
            return "SON"  # fall

    merged["season"] = merged["month"].map(season)

    # Features for Ridge
    merged["model_spread_f"] = merged[
        ["temp_gfs_seamless_f", "temp_icon_global_f", "temp_gem_global_f", "temp_ecmwf_ifs025_f"]
    ].std(axis=1)
    merged["n_models"] = merged[
        ["temp_gfs_seamless_f", "temp_icon_global_f", "temp_gem_global_f", "temp_ecmwf_ifs025_f"]
    ].notna().sum(axis=1)

    return merged


def compute_metrics(y_true, y_pred):
    """Return dict of regression metrics."""
    err = y_true - y_pred
    return {
        "mae": float(np.abs(err).mean()),
        "rmse": float(np.sqrt((err**2).mean())),
        "bias": float(err.mean()),
        "max_err": float(np.abs(err).max()),
        "r2": float(1 - np.var(err) / np.var(y_true)) if np.var(y_true) > 0 else 0,
    }


# ---- Experiment 1: Seasonal Ridge ----

def run_seasonal_ridge(df, cities=STRONG_CITIES):
    """Train per-season Ridge models vs a single year-round Ridge.

    Train: 2024-2025 data (2 full years of seasons)
    Test:  2026 data
    """
    print("=" * 70)
    print("EXPERIMENT 1: Seasonal Ridge")
    print("=" * 70)

    train = df[df["year"] < 2026].copy()
    test = df[df["year"] == 2026].copy()

    feature_cols = ["temp_gfs_seamless_f", "temp_icon_global_f", 
                    "temp_gem_global_f", "temp_ecmwf_ifs025_f"]

    results = []
    seasonal_coefs = {}

    for st in cities:
        print(f"\n  {st}:")

        # ---- Static (full-year) Ridge ----
        train_st = train[train["station"] == st].dropna(subset=feature_cols + ["actual_temp_f"])
        test_st = test[test["station"] == st].dropna(subset=feature_cols + ["actual_temp_f"])

        if len(train_st) < 30 or len(test_st) < 5:
            print(f"    Skipping (insufficient data: train={len(train_st)}, test={len(test_st)})")
            continue

        X_train = train_st[feature_cols].values
        y_train = train_st["actual_temp_f"].values
        X_test = test_st[feature_cols].values
        y_test = test_st["actual_temp_f"].values

        model_static = Ridge(alpha=1.0)
        model_static.fit(X_train, y_train)
        pred_static = model_static.predict(X_test)
        metrics_static = compute_metrics(y_test, pred_static)

        print(f"    Static: MAE={metrics_static['mae']:.3f}F, Bias={metrics_static['bias']:+.3f}F, "
              f"N_train={len(train_st)}, N_test={len(test_st)}")

        # ---- Per-season Ridge ----
        season_metrics = {}
        season_models = {}

        for season_name in ["DJF", "MAM", "JJA", "SON"]:
            train_season = train_st[train_st["season"] == season_name]
            test_season = test_st[test_st["season"] == season_name]

            if len(train_season) < 10 or len(test_season) < 3:
                season_metrics[season_name] = None
                continue

            X_tr = train_season[feature_cols].values
            y_tr = train_season["actual_temp_f"].values
            X_te = test_season[feature_cols].values
            y_te = test_season["actual_temp_f"].values

            model_season = Ridge(alpha=1.0)
            model_season.fit(X_tr, y_tr)
            pred_season = model_season.predict(X_te)
            met = compute_metrics(y_te, pred_season)
            season_metrics[season_name] = met
            season_models[season_name] = model_season

            print(f"      {season_name}: MAE={met['mae']:.3f}F, Bias={met['bias']:+.3f}F, "
                  f"N_train={len(X_tr)}, N_test={len(X_te)}")

            delta = met["mae"] - metrics_static["mae"]
            delta_str = f"{delta:+.3f}F"
            if delta < -0.1:
                delta_str += " **BETTER**"
            elif delta > 0.1:
                delta_str += " WORSE"
            else:
                delta_str += " ~same"
            print(f"        vs static: {delta_str}")

        # ---- Compute blended prediction (season-aware) ----
        # For each test point, use the season-specific model
        pred_blended = np.full(len(test_st), np.nan)
        for season_name in ["DJF", "MAM", "JJA", "SON"]:
            mask = test_st["season"].values == season_name
            if mask.sum() == 0:
                continue
            if season_models.get(season_name) is not None:
                pred_blended[mask] = season_models[season_name].predict(
                    test_st[mask][feature_cols].values
                )
            else:
                # Fallback to static model
                pred_blended[mask] = model_static.predict(
                    test_st[mask][feature_cols].values
                )

        valid = ~np.isnan(pred_blended)
        if valid.sum() > 0:
            metrics_blended = compute_metrics(y_test[valid], pred_blended[valid])
            delta = metrics_blended["mae"] - metrics_static["mae"]
            delta_str = f"{delta:+.3f}F" + (" **BETTER**" if delta < -0.1 
                                            else " WORSE" if delta > 0.1 else " ~same")
            print(f"    Blended (season): MAE={metrics_blended['mae']:.3f}F, "
                  f"Bias={metrics_blended['bias']:+.3f}F")
            print(f"      vs static: {delta_str}")
        else:
            metrics_blended = None

        # Store coefficients for seasonal models
        seasonal_coefs[st] = {}
        for season_name in ["DJF", "MAM", "JJA", "SON"]:
            m = season_models.get(season_name)
            if m is not None:
                seasonal_coefs[st][season_name] = {
                    "gfs": float(m.coef_[0]),
                    "icon": float(m.coef_[1]),
                    "gem": float(m.coef_[2]),
                    "ecmwf": float(m.coef_[3]),
                    "intercept": float(m.intercept_),
                }
            else:
                seasonal_coefs[st][season_name] = None

        # Store static coefficients as fallback
        seasonal_coefs[st]["static"] = {
            "gfs": float(model_static.coef_[0]),
            "icon": float(model_static.coef_[1]),
            "gem": float(model_static.coef_[2]),
            "ecmwf": float(model_static.coef_[3]),
            "intercept": float(model_static.intercept_),
        }

        results.append({
            "station": st,
            "static_mae": metrics_static["mae"],
            "static_bias": metrics_static["bias"],
            "static_rmse": metrics_static["rmse"],
            "static_r2": metrics_static["r2"],
            "static_n_test": len(test_st),
            **{f"{s}_mae": (season_metrics[s]["mae"] if season_metrics.get(s) else None)
               for s in ["DJF", "MAM", "JJA", "SON"]},
            **{f"{s}_bias": (season_metrics[s]["bias"] if season_metrics.get(s) else None)
               for s in ["DJF", "MAM", "JJA", "SON"]},
            **{f"{s}_n_test": int((test_st["season"] == s).sum()) for s in ["DJF", "MAM", "JJA", "SON"]},
            "blended_mae": metrics_blended["mae"] if metrics_blended else None,
            "blended_bias": metrics_blended["bias"] if metrics_blended else None,
        })

    # Save
    result_df = pd.DataFrame(results)
    result_df.to_csv(OUT_DIR / "seasonal_ridge_results.csv", index=False)

    with open(OUT_DIR / "seasonal_coefficients.json", "w") as f:
        json.dump(seasonal_coefs, f, indent=2)

    print(f"\n{'─' * 70}")
    print("Seasonal Ridge Summary:")
    print(f"  {'City':6s} {'Static':>8s} {'Blended':>8s} {'Delta':>8s} {'BestSeason':>12s}")
    print(f"  {'-' * 50}")
    for _, r in result_df.iterrows():
        delta = (r["blended_mae"] - r["static_mae"]) if pd.notna(r.get("blended_mae")) else None
        if delta is not None:
            delta_str = f"{delta:+.3f}"
        else:
            delta_str = "N/A"
        # Find best season
        season_maes = {s: r.get(f"{s}_mae") for s in ["DJF", "MAM", "JJA", "SON"]}
        best_s = min(season_maes, key=lambda k: season_maes[k] if season_maes[k] is not None else 999)
        best_v = season_maes[best_s]
        best_str = f"{best_s}({best_v:.2f}F)" if best_v else "N/A"
        blended_str = f"{r['blended_mae']:.3f}" if pd.notna(r.get("blended_mae")) else "N/A"
        print(f"  {r['station']:6s} {r['static_mae']:>8.3f} {blended_str:>8s} {delta_str:>8s} {best_str:>12s}")

    return result_df, seasonal_coefs


# ---- Experiment 2: Rolling-window Ridge ----

def run_rolling_ridge(df, cities=STRONG_CITIES, window_days=60):
    """Compare rolling-window Ridge (retrained every N days) vs static Ridge.

    For each test month in 2026, train on the last `window_days` of data
    and evaluate on that month. Then compare cumulative performance.
    """
    print(f"\n{'=' * 70}")
    print(f"EXPERIMENT 2: Rolling-window Ridge (window={window_days}d)")
    print("=" * 70)

    feature_cols = ["temp_gfs_seamless_f", "temp_icon_global_f", 
                    "temp_gem_global_f", "temp_ecmwf_ifs025_f"]

    # Sort by date
    df = df.sort_values("date").reset_index(drop=True)

    results = []

    for st in cities:
        print(f"\n  {st}:")

        city_df = df[df["station"] == st].dropna(subset=feature_cols + ["actual_temp_f"])
        city_df = city_df.sort_values("date").reset_index(drop=True)

        if len(city_df) < 100:
            print(f"    Insufficient data: {len(city_df)}")
            continue

        # Static model (full history, all 2024-2025)
        static_train_mask = (city_df["year"] < 2026)
        static_train = city_df[static_train_mask]
        static_test = city_df[~static_train_mask]

        if len(static_train) < 30 or len(static_test) < 5:
            print(f"    Skipping static (train={len(static_train)}, test={len(static_test)})")
            continue

        X_static_train = static_train[feature_cols].values
        y_static_train = static_train["actual_temp_f"].values
        X_static_test = static_test[feature_cols].values
        y_static_test = static_test["actual_temp_f"].values

        model_static = Ridge(alpha=1.0)
        model_static.fit(X_static_train, y_static_train)
        pred_static = model_static.predict(X_static_test)

        # Monthly test periods
        city_df["month_label"] = city_df["date"].dt.to_period("M")

        rolling_preds = []
        static_preds = []
        actuals = []
        test_months = []

        # For each month in 2026, retrain on preceding window
        for month in sorted(city_df[city_df["year"] == 2026]["month_label"].unique()):
            month_start = month.start_time
            month_end = month.end_time

            # Training window: last `window_days` days before this month
            train_end = month_start - timedelta(days=1)
            train_start = train_end - timedelta(days=window_days)

            train_window = city_df[
                (city_df["date"] >= train_start) & (city_df["date"] <= train_end)
            ]
            test_month = city_df[
                (city_df["date"] >= month_start) & (city_df["date"] <= month_end)
            ]

            if len(train_window) < 15 or len(test_month) < 2:
                continue

            X_tr = train_window[feature_cols].values
            y_tr = train_window["actual_temp_f"].values
            X_te = test_month[feature_cols].values
            y_te = test_month["actual_temp_f"].values

            # Rolling model
            model_roll = Ridge(alpha=1.0)
            model_roll.fit(X_tr, y_tr)
            pred_roll = model_roll.predict(X_te)

            # Static prediction for same points
            pred_stat = model_static.predict(X_te)

            rolling_preds.extend(pred_roll.tolist())
            static_preds.extend(pred_stat.tolist())
            actuals.extend(y_te.tolist())
            test_months.extend([str(month)] * len(y_te))

        if len(actuals) < 10:
            print(f"    Insufficient test months: {len(actuals)} predictions")
            continue

        rolling_preds = np.array(rolling_preds)
        static_preds = np.array(static_preds)
        actuals_arr = np.array(actuals)

        met_roll = compute_metrics(actuals_arr, rolling_preds)
        met_static = compute_metrics(actuals_arr, static_preds)
        delta = met_roll["mae"] - met_static["mae"]
        delta_str = f"{delta:+.3f}F" + (" **BETTER**" if delta < -0.1 
                                        else " WORSE" if delta > 0.1 else " ~same")

        print(f"    Static:   MAE={met_static['mae']:.3f}F, Bias={met_static['bias']:+.3f}F, "
              f"N={len(actuals_arr)}")
        print(f"    Rolling:  MAE={met_roll['mae']:.3f}F, Bias={met_roll['bias']:+.3f}F")
        print(f"    Delta:    {delta_str}")

        results.append({
            "station": st,
            "static_mae": met_static["mae"],
            "static_bias": met_static["bias"],
            "static_rmse": met_static["rmse"],
            "rolling_mae": met_roll["mae"],
            "rolling_bias": met_roll["bias"],
            "rolling_rmse": met_roll["rmse"],
            "delta_mae": delta,
            "n_predictions": len(actuals_arr),
            "window_days": window_days,
        })

    result_df = pd.DataFrame(results)
    result_df.to_csv(OUT_DIR / "rolling_vs_static_comparison.csv", index=False)

    print(f"\n{'─' * 70}")
    print("Rolling Ridge Summary:")
    if len(result_df) > 0:
        print(f"  {'City':6s} {'Static':>8s} {'Rolling':>8s} {'Delta':>8s} {'N':>5s}")
        print(f"  {'-' * 50}")
        for _, r in result_df.iterrows():
            delta = r["delta_mae"]
            delta_str = f"{delta:+.3f}F"
            print(f"  {r['station']:6s} {r['static_mae']:>8.3f} {r['rolling_mae']:>8.3f} "
                  f"{delta_str:>8s} {r['n_predictions']:>5d}")
    else:
        print("  No results generated.")

    return result_df


# ---- Experiment 3: Nested Trading Signal Test ----

def test_signal_impact(df, seasonal_coefs, cities=STRONG_CITIES, threshold=1.5):
    """Test whether seasonal coefficients change predictions meaningfully.

    Compare static vs season-specific predictions for temperature directly
    (no market data needed). If the two predictions are practically
    identical, there's no point in deploying seasonal models.
    """
    print(f"\n{'=' * 70}")
    print("EXPERIMENT 3: Prediction Impact of Seasonal Models")
    print("=" * 70)

    feature_cols = ["temp_gfs_seamless_f", "temp_icon_global_f", 
                    "temp_gem_global_f", "temp_ecmwf_ifs025_f"]

    total_points = 0
    total_abs_diff = 0.0
    max_abs_diff = 0.0
    swaps = 0  # predictions that cross the mean

    for st in cities:
        if st not in seasonal_coefs:
            continue

        static_coef = seasonal_coefs[st].get("static")
        if static_coef is None:
            continue

        city_df = df[(df["station"] == st) & (df["year"] == 2026)].copy()
        city_df = city_df.dropna(subset=feature_cols)

        if len(city_df) == 0:
            continue

        # Static prediction
        X = city_df[feature_cols].values
        pred_static = (
            X[:, 0] * static_coef["gfs"]
            + X[:, 1] * static_coef["icon"]
            + X[:, 2] * static_coef["gem"]
            + X[:, 3] * static_coef["ecmwf"]
            + static_coef["intercept"]
        )

        # Season prediction
        pred_season = np.full(len(city_df), np.nan)
        for sname in ["DJF", "MAM", "JJA", "SON"]:
            mask = city_df["season"].values == sname
            if mask.sum() == 0:
                continue
            coef = seasonal_coefs[st].get(sname)
            if coef is not None:
                X_s = city_df[mask][feature_cols].values
                pred_season[mask] = (
                    X_s[:, 0] * coef["gfs"]
                    + X_s[:, 1] * coef["icon"]
                    + X_s[:, 2] * coef["gem"]
                    + X_s[:, 3] * coef["ecmwf"]
                    + coef["intercept"]
                )
            else:
                pred_season[mask] = pred_static[mask]

        valid = ~np.isnan(pred_season)
        if valid.sum() == 0:
            continue

        diffs = np.abs(pred_static[valid] - pred_season[valid])
        total_points += valid.sum()
        total_abs_diff += diffs.sum()
        max_abs_diff = max(max_abs_diff, diffs.max())

        # Count prediction swaps (crossing the actual temp line)
        actual = city_df.loc[city_df.index[valid], "actual_temp_f"].values
        pred_static_v = pred_static[valid]
        pred_season_v = pred_season[valid]
        static_errors = np.abs(actual - pred_static_v)
        season_errors = np.abs(actual - pred_season_v)
        better = (season_errors < static_errors).sum()
        worse = (season_errors > static_errors).sum()
        same = valid.sum() - better - worse

        print(f"  {st}: mean_diff={diffs.mean():.4f}F, max_diff={diffs.max():.4f}F, "
              f"better={better}, worse={worse}, same={same} (N={valid.sum()})")

    print(f"\n  Overall: mean_diff={total_abs_diff/total_points:.4f}F, max_diff={max_abs_diff:.4f}F"
          f" (N={total_points})")
    return {"mean_diff": total_abs_diff / total_points, "max_diff": max_abs_diff, "n": total_points}


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    print("=" * 70)
    print("  SEASONAL & ROLLING RIDGE ENSEMBLE ANALYSIS")
    print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M UTC')}")
    print("=" * 70)

    print("\n[1/4] Loading data...")
    df = load_data()
    print(f"  Loaded {len(df):,} rows for {df['station'].nunique()} cities")
    print(f"  Date range: {df['date'].min().date()} to {df['date'].max().date()}")

    # Experiment 1: Seasonal Ridge
    print("\n[2/4] Running seasonal Ridge experiment...")
    seasonal_results, seasonal_coefs = run_seasonal_ridge(df, cities=STRONG_CITIES + ["KSFO", "KNYC"])

    # Experiment 2: Rolling-window Ridge
    print("\n[3/4] Running rolling-window Ridge experiment...")
    rolling_results = run_rolling_ridge(df, cities=STRONG_CITIES, window_days=60)

    # Experiment 3: Signal impact
    print("\n[4/4] Testing signal impact of seasonal models...")
    signal_impact = test_signal_impact(df, seasonal_coefs, cities=STRONG_CITIES)

    # ---- Final summary ----
    print(f"\n\n{'=' * 70}")
    print("  FINAL SUMMARY")
    print("=" * 70)

    # Seasonal recommendation
    if seasonal_results is not None and len(seasonal_results) > 0:
        avg_static = seasonal_results["static_mae"].mean()
        blended_valid = seasonal_results["blended_mae"].dropna()
        if len(blended_valid) > 0:
            avg_blended = blended_valid.mean()
            delta = avg_blended - avg_static
            print(f"\n  Seasonal Ridge avg MAE: Static={avg_static:.3f}F, "
                  f"Blended={avg_blended:.3f}F (delta={delta:+.3f}F)")
            if delta < -0.05:
                print("  \u2713 Seasonal models IMPROVE accuracy vs static. "
                      "Replace static ridge_coefficients_4model.json with season-aware version.")
            elif delta < 0.05:
                print("  \u2248 Seasonal models: no significant improvement. "
                      "Static Ridge is sufficient.")
            else:
                print("  \u2716 Seasonal models WORSEN accuracy. "
                      "Keep static Ridge.")

    # Rolling recommendation
    if rolling_results is not None and len(rolling_results) > 0:
        avg_static_r = rolling_results["static_mae"].mean()
        avg_rolling = rolling_results["rolling_mae"].mean()
        delta_r = avg_rolling - avg_static_r
        print(f"\n  Rolling Ridge avg MAE: Static={avg_static_r:.3f}F, "
              f"Rolling={avg_rolling:.3f}F (delta={delta_r:+.3f}F)")
        if delta_r < -0.05:
            print("  \u2713 Rolling model IMPROVES accuracy. Consider 60-day rolling retrain.")
        elif delta_r < 0.05:
            print("  \u2248 Rolling model: no significant improvement. Static Ridge is sufficient.")
        else:
            print("  \u2716 Rolling model WORSENS accuracy. Keep static Ridge.")

    if signal_impact:
        print(f"\n  Seasonal vs Static prediction difference: "
              f"mean={signal_impact['mean_diff']:.3f}F, max={signal_impact['max_diff']:.3f}F")

    print(f"\n  Results saved to: {OUT_DIR}")
    print("    - seasonal_ridge_results.csv")
    print("    - seasonal_coefficients.json")
    print("    - rolling_vs_static_comparison.csv")


if __name__ == "__main__":
    main()
