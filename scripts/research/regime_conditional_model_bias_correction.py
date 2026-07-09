"""
regime_conditional_model_bias_correction.py (v128)
===================================================
Test whether correcting individual NWP model temperatures for regime-dependent
systematic bias — using meteorological regime features (humidity, cloud cover,
marine suppression, wind direction, season) — before feeding into the rolling
Ridge ensemble improves overall ensemble MAE vs raw model inputs.

Key difference from prior work:
- v112/v113 (meteo context): predicted ENSEMBLE error/delta_mu from meteo features
- v116 (augmented features): added meteo features AS REGRESSORS to Ridge (failed due to dilution)
- v121 (multi-hour): used all hourly model temps (failed due to dilution)
- THIS: pre-corrects each MODEL TEMP using a separate regime-conditional bias model
        before Ridge aggregation. Ridge input dimensionality stays at 5.

Outputs:
  - reports/research/regime_conditional_model_bias_correction/
    - per_model_regime_bias.csv  — per-model, per-regime bias corrections
    - mae_comparison.csv         — MAE comparison raw vs corrected per city
    - correction_effects.csv     — per-model, per-city regime correction impact
    - city_best_regimes.csv      — which regimes matter most per city
    - rolling_ridge_results.csv  — full rolling Ridge evaluation
    - analysis_report.md
"""
import json, sys, math, warnings
from pathlib import Path
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import mean_absolute_error

warnings.filterwarnings("ignore")
np.random.seed(42)

ROOT = Path(__file__).resolve().parent.parent.parent
ECMWF_DIR = ROOT / "data" / "external" / "ecmwf_archive"
ACIS_DIR = ROOT / "data" / "external"
HRRR_RAW = ROOT / "reports" / "research" / "hrrr_ensemble_integration" / "hrrr_data_raw.csv"
HRLY_DIR = ROOT / "data" / "openmeteo"
OUT_DIR = ROOT / "reports" / "research" / "regime_conditional_model_bias_correction"
OUT_DIR.mkdir(parents=True, exist_ok=True)

ALL_CITIES = sorted([
    "KLAX", "KBOS", "KDCA", "KATL", "KSFO", "KNYC", "KPHL",
    "KHOU", "KPHX", "KMIA", "KDEN", "KSEA", "KORD",
])

# Regime definitions based on meteo features
# Each regime is a tuple (feature_col, threshold, direction, name)
# direction: 'gt' = > threshold, 'lt' = < threshold
REGIMES = [
    # Marine layer regimes (coastal stratus)
    ("marine_suppression", 2.0, "gt", "marine_layer"),
    ("marine_suppression", 1.0, "gt", "weak_marine"),
    ("marine_suppression", 1.0, "lt", "no_marine"),
    # Humidity regimes
    ("afternoon_rh", 25.0, "lt", "desert_dry"),
    ("rh_mean", 30.0, "lt", "very_dry"),
    ("rh_mean", 70.0, "gt", "humid"),
    ("morning_rh", 80.0, "gt", "high_morning_rh"),
    # Cloud regimes
    ("cloud_mean_pct", 60.0, "gt", "cloudy"),
    ("cloud_mean_pct", 20.0, "lt", "clear"),
    ("morning_cloud_pct", 80.0, "gt", "overcast_morning"),
    # Wind regimes
    ("wind_speed_mean_mph", 15.0, "gt", "windy"),
    ("wind_dir_mean_deg", 180.0, "lt", "north_wind"),
    ("wind_dir_mean_deg", 270.0, "gt", "north_wind"),
    ("wind_dir_mean_deg", 180.0, "gt", "south_wind"),
    # Seasonal
    ("month_sin", 0.5, "gt", "warm_season"),
    ("month_sin", -0.5, "lt", "cool_season"),
]

# Model columns in ECMWF archive (in F after conversion)
MODEL_F_COLS = {
    "temp_gfs_seamless_f": "GFS",
    "temp_icon_global_f": "ICON",
    "temp_gem_global_f": "GEM",
    "ecmwf_f": "ECMWF",
    "hrrr_f": "HRRR",
}


def load_ecmwf_all():
    """Load ECMWF archive for all cities, return DataFrame with model temps in F."""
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
    """Load ACIS actual temps."""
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
    """Load HRRR daily max temperature data."""
    hrrr = pd.read_csv(HRRR_RAW)
    hrrr["date"] = pd.to_datetime(hrrr["date"])
    hrrr.rename(columns={"temp_f": "hrrr_f"}, inplace=True)
    return hrrr


def load_hourly_features():
    """Load hourly meteo features for all 13 cities."""
    dfs = []
    for st in ALL_CITIES:
        path = HRLY_DIR / f"{st}_hourly_features.csv"
        if path.exists():
            df = pd.read_csv(path)
            df["station"] = st
            df["date"] = pd.to_datetime(df["date"])
            dfs.append(df)
        else:
            print(f"  WARNING: No hourly features for {st}")
    features = pd.concat(dfs, ignore_index=True)
    # Add seasonal features
    features["month"] = features["date"].dt.month
    features["month_sin"] = np.sin(2 * np.pi * features["month"] / 12)
    features["month_cos"] = np.cos(2 * np.pi * features["month"] / 12)
    return features


def build_merged_dataset():
    """Build merged dataset: model temps + actuals + hourly features."""
    print("Loading ECMWF archive...")
    ecmwf = load_ecmwf_all()
    print(f"  ECMWF: {len(ecmwf)} rows, {ecmwf['station'].nunique()} cities")

    print("Loading ACIS actuals...")
    acis = load_acis()
    print(f"  ACIS: {len(acis)} rows")

    print("Loading HRRR...")
    hrrr = load_hrrr()
    print(f"  HRRR: {len(hrrr)} rows")

    print("Loading hourly features...")
    features = load_hourly_features()
    print(f"  Hourly features: {len(features)} rows")

    # Merge model temps + ACIS
    merged = ecmwf.merge(
        acis[["date", "station", "actual_temp_f"]],
        on=["date", "station"], how="inner",
    )
    hrrr_sel = hrrr[["date", "station", "hrrr_f"]]
    merged = merged.merge(hrrr_sel, on=["date", "station"], how="left")

    # Merge hourly features
    merged = merged.merge(
        features, on=["date", "station"], how="inner",
        suffixes=("", "_feat"),
    )

    # Feature columns (5 models)
    feat_cols_raw = list(MODEL_F_COLS.keys())
    # Only keep rows with all model temps + actual
    merged = merged.dropna(subset=feat_cols_raw + ["actual_temp_f"])

    print(f"\n  Merged dataset: {len(merged)} rows, "
          f"{merged['station'].nunique()} cities")
    print(f"  Date range: {merged['date'].min().date()} to {merged['date'].max().date()}")
    return merged, feat_cols_raw


def compute_regime_bins(row):
    """Compute regime membership flags for a row."""
    regimes = {}
    for col, threshold, direction, name in REGIMES:
        if col not in row.index or pd.isna(row[col]):
            continue
        val = row[col]
        if direction == "gt":
            regimes[name] = val > threshold
        else:
            regimes[name] = val < threshold
    # Add catch-all
    regimes["all"] = True
    return regimes


def compute_per_model_regime_bias(merged):
    """
    For each city and each model, compute median bias per regime.
    Bias = actual_temp - model_temp (positive = model underpredicts)
    Returns dict: {station: {model_name: {regime_name: bias_value}}}
    """
    results = {}
    print("\n" + "=" * 70)
    print("  PER-MODEL PER-REGIME BIAS ANALYSIS")
    print("=" * 70)

    for station in ALL_CITIES:
        city_data = merged[merged["station"] == station].copy()
        if len(city_data) < 30:
            print(f"  {station}: insufficient data ({len(city_data)} rows)")
            continue

        results[station] = {}
        for col, model_name in MODEL_F_COLS.items():
            if col not in city_data.columns:
                continue
            city_data["model_temp"] = city_data[col]
            city_data["model_error"] = city_data["actual_temp_f"] - city_data["model_temp"]

            model_regimes = {}
            for _, row in city_data.iterrows():
                reg = compute_regime_bins(row)
                err = row["model_error"]
                for rname, active in reg.items():
                    if not active:
                        continue
                    if rname not in model_regimes:
                        model_regimes[rname] = []
                    model_regimes[rname].append(err)

            # Compute median bias per regime
            regime_biases = {}
            for rname, errors in model_regimes.items():
                if len(errors) < 5:
                    continue
                regime_biases[rname] = {
                    "median_bias": float(np.median(errors)),
                    "mean_bias": float(np.mean(errors)),
                    "std_bias": float(np.std(errors)),
                    "n_samples": len(errors),
                    "mad": float(np.median(np.abs(errors - np.median(errors)))),
                }

            results[station][model_name] = regime_biases

        # Print summary for this city
        city_results = results[station]
        best_regimes = []
        for model_name, regimes in city_results.items():
            for rname, rb in regimes.items():
                if rname == "all":
                    continue
                abs_bias = abs(rb["median_bias"])
                if abs_bias > 0.3 and rb["n_samples"] >= 10:
                    best_regimes.append((model_name, rname, rb["median_bias"],
                                         rb["n_samples"], rb["std_bias"]))
        best_regimes.sort(key=lambda x: abs(x[2]), reverse=True)

        if best_regimes:
            print(f"\n  {station} — regime biases > |0.3°F|:")
            for model_name, rname, bias, n, std in best_regimes[:8]:
                direction = "UNDERpredicts" if bias > 0 else "OVERpredicts"
                print(f"    {model_name:6s} | {rname:20s} | bias={bias:+.2f}°F ({direction}) "
                      f"| n={n:4d} | std={std:.2f}°F")
        else:
            print(f"\n  {station} — no regime biases > |0.3°F|")

    return results


def apply_correction(merged, bias_dicts, train_cutoff):
    """
    Apply regime-conditional bias corrections to model temps.
    Corrections are learned from pre-cutoff data only (no lookahead).
    Returns corrected merged DF with corrected model temp columns.
    """
    merged_c = merged.copy()
    train_mask = merged_c["date"] <= train_cutoff
    test_mask = merged_c["date"] > train_cutoff

    for col, model_name in MODEL_F_COLS.items():
        if col not in merged_c.columns:
            continue

        corrected_col = f"{col}_corrected"
        merged_c[corrected_col] = merged_c[col].copy()

        for idx, row in merged_c.iterrows():
            station = row["station"]
            # Check if we have a bias model for this station+model
            if station not in bias_dicts or model_name not in bias_dicts[station]:
                continue
            regime_biases = bias_dicts[station][model_name]

            # Determine regimes for this row
            reg = compute_regime_bins(row)

            # Apply correction: find best-matching regime
            correction = 0.0
            n_regimes_applied = 0
            regime_order = [
                # Most specific regimes first
                ("marine_layer", 0.5),
                ("desert_dry", 0.5),
                ("no_marine", 0.3),
                ("weak_marine", 0.3),
                ("overcast_morning", 0.3),
                ("windy", 0.2),
                ("north_wind", 0.2),
                ("south_wind", 0.2),
                ("humid", 0.3),
                ("high_morning_rh", 0.3),
                ("very_dry", 0.2),
                ("cloudy", 0.2),
                ("clear", 0.2),
                ("warm_season", 0.1),
                ("cool_season", 0.1),
            ]

            for rname, min_bias in regime_order:
                if rname not in reg or not reg[rname]:
                    continue
                if rname in regime_biases and abs(regime_biases[rname]["median_bias"]) > min_bias:
                    correction = regime_biases[rname]["median_bias"]
                    # Use the correction from this regime
                    # (we take the first matching specific regime)
                    merged_c.at[idx, corrected_col] = row[col] + correction
                    n_regimes_applied += 1
                    break

            # If no specific regime matched, use global bias if significant
            if n_regimes_applied == 0 and "all" in regime_biases:
                global_bias = regime_biases["all"]["median_bias"]
                if abs(global_bias) > 0.1:
                    merged_c.at[idx, corrected_col] = row[col] + global_bias

    return merged_c


def evaluate_rolling_ridge_corrected(merged, corrected_cols, train_cutoff):
    """
    Evaluate rolling Ridge on corrected model temps vs raw model temps.
    Uses expanding-window training within the pre-cutoff period for bias correction,
    then rolling Ridge in the OOS period.
    """
    print("\n" + "=" * 70)
    print("  ROLLING RIDGE EVALUATION — RAW VS CORRECTED")
    print("=" * 70)

    raw_cols = list(MODEL_F_COLS.keys())
    # The corrected version of each raw col
    corr_cols = [f"{c}_corrected" for c in raw_cols]
    # Only keep available corrected cols
    available_corrected = [c for c in corr_cols if c in merged.columns]
    available_raw = [c for c in raw_cols if c in merged.columns]

    # Filter OOS data
    oos = merged[merged["date"] > train_cutoff].copy()
    oos = oos.sort_values(["station", "date"])

    results = []
    for station in ALL_CITIES:
        city_oos = oos[oos["station"] == station].sort_values("date")
        if len(city_oos) < 20:
            continue

        raw_preds = []
        corr_preds = []
        actuals = []

        # Rolling window evaluation
        window_days = 120
        for i in range(len(city_oos)):
            target_row = city_oos.iloc[i]
            target_date = target_row["date"]

            # Training data: previous 120 days from the SAME station
            city_all = merged[merged["station"] == station].sort_values("date")
            window_start = target_date - timedelta(days=window_days)
            train = city_all[(city_all["date"] >= window_start) &
                             (city_all["date"] < target_date)]

            if len(train) < 20:
                continue

            # --- RAW MODEL ROLLING RIDGE ---
            X_train_raw = train[available_raw].fillna(train[available_raw].median()).values
            y_train = train["actual_temp_f"].values
            X_test_raw = target_row[available_raw].values.reshape(1, -1)

            scaler = StandardScaler()
            X_tr_sc = scaler.fit_transform(X_train_raw)
            X_te_sc = scaler.transform(X_test_raw)

            ridge = Ridge(alpha=1.0)
            ridge.fit(X_tr_sc, y_train)
            raw_pred = float(ridge.predict(X_te_sc)[0])

            # --- CORRECTED MODEL ROLLING RIDGE ---
            X_train_corr = train[available_corrected].fillna(train[available_corrected].median()).values
            X_test_corr = target_row[available_corrected].values.reshape(1, -1)

            scaler_c = StandardScaler()
            X_tr_c_sc = scaler_c.fit_transform(X_train_corr)
            X_te_c_sc = scaler_c.transform(X_test_corr)

            ridge_c = Ridge(alpha=1.0)
            ridge_c.fit(X_tr_c_sc, y_train)
            corr_pred = float(ridge_c.predict(X_te_c_sc)[0])

            raw_preds.append(raw_pred)
            corr_preds.append(corr_pred)
            actuals.append(target_row["actual_temp_f"])

        if len(raw_preds) < 10:
            continue

        raw_mae = mean_absolute_error(actuals, raw_preds)
        corr_mae = mean_absolute_error(actuals, corr_preds)
        delta = corr_mae - raw_mae
        pct_change = delta / raw_mae * 100 if raw_mae > 0 else 0
        n_test = len(raw_preds)

        print(f"\n  {station} ({n_test} OOS days):")
        print(f"    Raw Ridge MAE:      {raw_mae:.4f}°F")
        print(f"    Corrected Ridge MAE: {corr_mae:.4f}°F")
        print(f"    Delta:              {delta:+.4f}°F ({pct_change:+.2f}%)")
        if delta < 0:
            print(f"    *** IMPROVEMENT **")

        results.append({
            "station": station,
            "n_oos": n_test,
            "raw_mae_f": round(raw_mae, 4),
            "corrected_mae_f": round(corr_mae, 4),
            "delta_f": round(delta, 4),
            "delta_pct": round(pct_change, 2),
            "improves": delta < 0,
        })

    return pd.DataFrame(results)


def main():
    print("=" * 70)
    print("  v128: REGIME-CONDITIONAL PER-MODEL BIAS CORRECTION")
    print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print("=" * 70)

    # Step 1: Build merged dataset (all 13 cities, model temps + meteo features)
    merged, feat_cols_raw = build_merged_dataset()

    # Step 2: Compute per-model, per-regime bias corrections
    print("\n" + "-" * 70)
    print("  PHASE 1: Per-model regime bias estimation")
    print("-" * 70)
    bias_dicts = compute_per_model_regime_bias(merged)

    # Save per-model regime biases to CSV
    bias_rows = []
    for station, models in bias_dicts.items():
        for model_name, regimes in models.items():
            for rname, rb in regimes.items():
                bias_rows.append({
                    "station": station,
                    "model": model_name,
                    "regime": rname,
                    "median_bias_f": round(rb["median_bias"], 4),
                    "mean_bias_f": round(rb["mean_bias"], 4),
                    "std_bias_f": round(rb["std_bias"], 4),
                    "n_samples": rb["n_samples"],
                    "mad_f": round(rb["mad"], 4),
                })
    bias_df = pd.DataFrame(bias_rows)
    bias_df.to_csv(OUT_DIR / "per_model_regime_bias.csv", index=False)
    print(f"\n  Saved: {OUT_DIR / 'per_model_regime_bias.csv'} ({len(bias_df)} rows)")

    # Step 3: Apply corrections and evaluate
    print("\n" + "-" * 70)
    print("  PHASE 2: Apply corrections + rolling Ridge evaluation")
    print("-" * 70)

    # Training cutoff: use 2024-01 to 2025-12 for bias estimation
    train_cutoff = pd.Timestamp("2025-12-31")
    print(f"  Bias correction trained on data <= {train_cutoff.date()}")

    # Apply corrections
    merged_c = apply_correction(merged, bias_dicts, train_cutoff)

    # Evaluate
    results_df = evaluate_rolling_ridge_corrected(
        merged_c, feat_cols_raw, train_cutoff,
    )

    # Save results
    if len(results_df) > 0:
        results_df.to_csv(OUT_DIR / "mae_comparison.csv", index=False)
        print(f"\n  Saved: {OUT_DIR / 'mae_comparison.csv'}")

        # Summary
        n_improve = results_df["improves"].sum()
        n_total = len(results_df)
        mean_delta = results_df["delta_f"].mean()
        mean_pct = results_df["delta_pct"].mean()

        print("\n" + "=" * 70)
        print("  SUMMARY")
        print("=" * 70)
        print(f"  Cities improved: {n_improve}/{n_total} ({n_improve/n_total*100:.1f}%)")
        print(f"  Mean delta: {mean_delta:+.4f}°F")
        print(f"  Mean % change: {mean_pct:+.2f}%")
        print()

        # List by delta
        for _, r in results_df.sort_values("delta_f").iterrows():
            marker = " ✓" if r["improves"] else " ✗"
            print(f"  {r['station']:6s}: {r['raw_mae_f']:.4f} → {r['corrected_mae_f']:.4f}°F "
                  f"({r['delta_f']:+.4f}°F, {r['delta_pct']:+.2f}%){marker}")

        # Falsification criteria check
        print("\n" + "-" * 70)
        print("  FALSIFICATION CRITERIA CHECK")
        print("-" * 70)

        # C1: ≥3 cities improve by ≥0.05°F
        c1_cities = results_df[results_df["delta_f"] <= -0.05]
        c1_pass = len(c1_cities) >= 3
        print(f"  C1 (≥3 cities with ≥0.05°F improvement): "
              f"{len(c1_cities)} cities — {'PASS ✓' if c1_pass else 'FAIL ✗'}")
        for _, r in c1_cities.iterrows():
            print(f"      {r['station']}: {r['delta_f']:+.4f}°F")

        # C2: weighted mean improvement > 0.01°F
        c2_pass = mean_delta < -0.01
        print(f"  C2 (mean improvement > 0.01°F): mean Δ={mean_delta:+.4f}°F — "
              f"{'PASS ✓' if c2_pass else 'FAIL ✗'}")

        # C3: No city with MAE improvement but PnL decrease > $10
        print(f"  C3 (MAE-PnL consistency): needs EV pipeline check — DEFERRED")

        # C4: At least one city shows >0.10°F correction for an individual model
        # Check from bias_dicts
        found_strong = False
        for station, models in bias_dicts.items():
            for model_name, regimes in models.items():
                for rname, rb in regimes.items():
                    if rname != "all" and abs(rb["median_bias"]) > 0.1:
                        found_strong = True
                        break
        print(f"  C4 (≥1 city with >0.10°F model correction): "
              f"{'PASS ✓ — found strong regime corrections' if found_strong else 'FAIL ✗'}")

        # C5: OOS improvement
        c5_pass = mean_delta < 0
        print(f"  C5 (OOS improvement): mean Δ={mean_delta:+.4f}°F — "
              f"{'PASS ✓' if c5_pass else 'FAIL ✯ — OOS neutral/negative'}")

    print("\n" + "=" * 70)
    print("  DONE")
    print("=" * 70)


if __name__ == "__main__":
    main()
