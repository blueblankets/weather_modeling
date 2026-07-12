"""
Non-Core HRRR Integration — Ensemble MAE & Section C Gate Comparison

Tests whether adding HRRR daily max to the 2-model GFS+ICON hourly-derived
ensemble reduces MAE and closes the Section C gate for 7 non-core cities.

Steps:
1. Load HRRR daily max data
2. Load hourly ensemble data (GFS+ICON) and compute daily max
3. Merge HRRR + GFS + ICON + ACIS ground truth
4. Train per-city Ridge coefficients (3-model + HRRR) on 2024-2025
5. Evaluate MAE on 2026 OOS
6. Compare Section C gate results

Usage:
  .venv/Scripts/python.exe scripts/research/hrrr_noncore_integration.py

Output:
  reports/research/hrrr_noncore_integration/
    merged_features.csv   — Merged dataset with HRRR
    ensemble_results.csv  — Per-city MAE comparison
    gate_comparison.csv   — Section C gate comparison
"""

import csv
import json
import sys
import warnings
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parent.parent.parent
OUTPUT_DIR = ROOT / "reports" / "research" / "hrrr_noncore_integration"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

ENSEMBLE_DIR = ROOT / "data" / "external" / "ensemble_hourly"
ACIS_DIR = ROOT / "data" / "external"

# 7 non-core KXHIGH cities
NON_CORE_CITIES = ["KAUS", "KDFW", "KLAS", "KMSP", "KMSY", "KOKC", "KSAT"]

HRRR_RAW = OUTPUT_DIR / "hrrr_data_raw.csv"
MARKET_DATA = ROOT / "data" / "processed" / "kalshi_allcities_t24h_2026_with_ground_truth.csv"

MARKET_CITY_TO_ICAO = {
    "Austin": "KAUS", "Dallas": "KDFW", "Las Vegas": "KLAS",
    "Minneapolis": "KMSP", "New Orleans": "KMSY",
    "Oklahoma City": "KOKC", "San Antonio": "KSAT",
}


def load_hrrr():
    """Load collected HRRR daily max data."""
    df = pd.read_csv(HRRR_RAW)
    df["date"] = pd.to_datetime(df["date"])
    print(f"  HRRR data: {len(df)} rows, {df['station'].nunique()} cities")
    return df


def load_hourly_ensemble():
    """Load hourly GFS+ICON ensemble data and compute daily max per city."""
    daily_dfs = []
    for icao in NON_CORE_CITIES:
        path = ENSEMBLE_DIR / f"ensemble_{icao}_hourly.csv"
        if not path.exists():
            print(f"  WARNING: {path} not found")
            continue
        df_h = pd.read_csv(path)
        df_h["date"] = pd.to_datetime(df_h["date"])
        # Daily max from GFS and ICON
        d = df_h.groupby("date").agg(
            gfs_daily_max=("temp_gfs_seamless_f", "max"),
            icon_daily_max=("temp_icon_global_f", "max"),
        ).reset_index()
        d["station"] = icao
        daily_dfs.append(d)

    df = pd.concat(daily_dfs, ignore_index=True)
    print(f"  Hourly ensemble data: {len(df)} rows, {df['station'].nunique()} cities")
    return df


def load_acis():
    """Load ACIS ground truth daily max for non-core cities."""
    acis_dfs = []
    for icao in NON_CORE_CITIES:
        path = ACIS_DIR / f"acis_{icao}_daily.csv"
        if not path.exists():
            print(f"  WARNING: {path} not found for {icao}")
            continue
        a = pd.read_csv(path)
        a["date"] = pd.to_datetime(a["date"])
        a = a[["date", "maxt"]].rename(columns={"maxt": "actual_f"})
        a["station"] = icao
        acis_dfs.append(a)
    df = pd.concat(acis_dfs, ignore_index=True)
    print(f"  ACIS data: {len(df)} rows, {df['station'].nunique()} cities")
    return df


def load_market_mu_k():
    """Load market implied mu_k (pw_mean method) from market data for gate comparison."""
    df = pd.read_csv(MARKET_DATA)
    df["event_date"] = pd.to_datetime(df["event_date"])
    df["mkt_icao"] = df["city"].map(MARKET_CITY_TO_ICAO)
    df = df.dropna(subset=["mkt_icao"])
    df = df[(df["event_date"] >= "2024-01-01") & (df["event_date"] <= "2026-06-30")].copy()

    # Estimate mu_k using probability-weighted mean
    mu_k_list = []
    for (icao, edate), grp in df.groupby(["mkt_icao", "event_date"]):
        yes_bid = grp["t24h_yes_bid"].values
        yes_ask = grp["t24h_yes_ask"].values
        midpoint = (yes_bid + yes_ask) / 2
        # Estimate market-implied mu from bracket midpoints
        if len(midpoint) > 0:
            pw_mean = np.average(range(len(midpoint)), weights=midpoint + 0.01) if midpoint.sum() > 0 else np.nan
        else:
            pw_mean = np.nan
        mu_k_list.append({"station": icao, "date": edate, "mu_k": pw_mean})
    mu_k = pd.DataFrame(mu_k_list)
    print(f"  Market mu_k: {len(mu_k)} rows, {mu_k['station'].nunique()} cities")
    return mu_k


def merge_datasets(hrrr, hourly, acis):
    """Merge HRRR + GFS/ICON daily max + ACIS ground truth."""
    merged = hourly.merge(hrrr, on=["station", "date"], how="left", suffixes=("", "_hrrr"))
    merged = merged.merge(acis, on=["station", "date"], how="inner")
    # Rename HRRR temp
    merged = merged.rename(columns={"temp_f": "hrrr_daily_max"})

    # Also compute 2-model mean as baseline
    merged["gfs_icon_mean"] = (merged["gfs_daily_max"] + merged["icon_daily_max"]) / 2

    merged = merged.dropna(subset=["gfs_daily_max", "icon_daily_max", "hrrr_daily_max", "actual_f"])
    merged = merged.sort_values(["station", "date"]).reset_index(drop=True)
    print(f"  Merged dataset: {len(merged)} rows, {merged['station'].nunique()} cities")

    # Save merged dataset for downstream use
    merged.to_csv(OUTPUT_DIR / "merged_features.csv", index=False)
    print(f"  Saved merged dataset to {OUTPUT_DIR / 'merged_features.csv'}")

    return merged


def compute_models(merged):
    """Compute MAE for each model variant per city on train/test splits."""
    results = []

    for icao in NON_CORE_CITIES:
        city = merged[merged["station"] == icao].copy()
        if len(city) < 60:
            continue

        # Train: 2024-01 to 2025-12-31, Test: 2026-01-01 to 2026-06-30
        train = city[(city["date"] >= "2024-01-01") & (city["date"] <= "2025-12-31")].copy()
        test = city[(city["date"] >= "2026-01-01") & (city["date"] <= "2026-06-30")].copy()

        if len(train) < 30 or len(test) < 10:
            continue

        row = {"station": icao, "n_train": len(train), "n_test": len(test)}

        # 1. GFS alone
        gfs_mae = abs(test["gfs_daily_max"] - test["actual_f"]).mean()
        row["gfs_mae"] = round(gfs_mae, 4)

        # 2. ICON alone
        icon_mae = abs(test["icon_daily_max"] - test["actual_f"]).mean()
        row["icon_mae"] = round(icon_mae, 4)

        # 3. HRRR alone
        hrrr_mae = abs(test["hrrr_daily_max"] - test["actual_f"]).mean()
        row["hrrr_mae"] = round(hrrr_mae, 4)

        # 4. GFS+ICON simple mean
        gfsicon_mae = abs(test["gfs_icon_mean"] - test["actual_f"]).mean()
        row["gfs_icon_mean_mae"] = round(gfsicon_mae, 4)

        # 5. Ridge 2-model (GFS + ICON) — trained on train, evaluated on test
        from sklearn.linear_model import Ridge

        X_train = train[["gfs_daily_max", "icon_daily_max"]].values
        y_train = train["actual_f"].values
        X_test = test[["gfs_daily_max", "icon_daily_max"]].values
        y_test = test["actual_f"].values

        ridge2 = Ridge(alpha=1.0)
        ridge2.fit(X_train, y_train)
        ridge2_preds = ridge2.predict(X_test)
        ridge2_mae = abs(ridge2_preds - y_test).mean()
        row["ridge_2model_mae"] = round(ridge2_mae, 4)
        row["ridge_2model_gfs_w"] = round(ridge2.coef_[0], 4)
        row["ridge_2model_icon_w"] = round(ridge2.coef_[1], 4)
        row["ridge_2model_intercept"] = round(ridge2.intercept_, 4)

        # 6. Ridge 3-model (GFS + ICON + HRRR)
        X_train3 = train[["gfs_daily_max", "icon_daily_max", "hrrr_daily_max"]].values
        X_test3 = test[["gfs_daily_max", "icon_daily_max", "hrrr_daily_max"]].values

        ridge3 = Ridge(alpha=1.0)
        ridge3.fit(X_train3, y_train)
        ridge3_preds = ridge3.predict(X_test3)
        ridge3_mae = abs(ridge3_preds - y_test).mean()
        row["ridge_3model_mae"] = round(ridge3_mae, 4)
        row["ridge_gfs_w"] = round(ridge3.coef_[0], 4)
        row["ridge_icon_w"] = round(ridge3.coef_[1], 4)
        row["ridge_hrrr_w"] = round(ridge3.coef_[2], 4)
        row["ridge_intercept"] = round(ridge3.intercept_, 4)

        # 7. GFS+HRRR mean (simple)
        city["gfs_hrrr_mean"] = (city["gfs_daily_max"] + city["hrrr_daily_max"]) / 2
        test_gfs_hrrr = city[city["date"] >= "2026-01-01"]
        gfs_hrrr_mae = abs(test_gfs_hrrr["gfs_hrrr_mean"] - test_gfs_hrrr["actual_f"]).mean()
        row["gfs_hrrr_mean_mae"] = round(gfs_hrrr_mae, 4)

        # Delta
        row["delta_2to3"] = round(ridge2_mae - ridge3_mae, 4)
        row["delta_pct"] = round((ridge2_mae - ridge3_mae) / ridge2_mae * 100, 2)
        row["improved"] = ridge3_mae < ridge2_mae

        results.append(row)

    df = pd.DataFrame(results)
    return df


def compute_rolling_ridge_2model(city_df, icao, window=365):
    """Compute walk-forward rolling Ridge - 2-model (GFS+ICON)."""
    city_df = city_df.sort_values("date").reset_index(drop=True)
    preds = []
    for i in range(len(city_df)):
        if i < window:
            continue
        train = city_df.iloc[i - window : i]
        X = train[["gfs_daily_max", "icon_daily_max"]].values
        y = train["actual_f"].values
        if len(X) < 30:
            continue
        from sklearn.linear_model import Ridge
        m = Ridge(alpha=1.0)
        m.fit(X, y)
        row = city_df.iloc[i]
        feat = np.array([[row["gfs_daily_max"], row["icon_daily_max"]]])
        pred = m.predict(feat)[0]
        actual = row["actual_f"]
        preds.append({"station": icao, "date": row["date"], "pred_f": pred, "actual_f": actual})
    return pd.DataFrame(preds)


def compute_rolling_ridge_3model(city_df, icao, window=365):
    """Compute walk-forward rolling Ridge - 3-model (GFS+ICON+HRRR)."""
    city_df = city_df.sort_values("date").reset_index(drop=True)
    preds = []
    for i in range(len(city_df)):
        if i < window:
            continue
        train = city_df.iloc[i - window : i]
        X = train[["gfs_daily_max", "icon_daily_max", "hrrr_daily_max"]].values
        y = train["actual_f"].values
        if len(X) < 30:
            continue
        from sklearn.linear_model import Ridge
        m = Ridge(alpha=1.0)
        m.fit(X, y)
        row = city_df.iloc[i]
        feat = np.array([[row["gfs_daily_max"], row["icon_daily_max"], row["hrrr_daily_max"]]])
        pred = m.predict(feat)[0]
        actual = row["actual_f"]
        preds.append({"station": icao, "date": row["date"], "pred_f": pred, "actual_f": actual})
    return pd.DataFrame(preds)


def compute_section_c_gate(city_preds_2model, city_preds_3model, mu_k_df, icao):
    """Compare Section C gate for 2-model vs 3-model ensemble."""
    models = {
        "2-model Ridge (GFS+ICON)": city_preds_2model,
        "3-model Ridge (+HRRR)": city_preds_3model,
    }
    results = {}
    for label, preds in models.items():
        if preds.empty:
            results[label] = {"mae": None, "gate": "N/A"}
            continue
        # Merge with market mu_k
        mkt = mu_k_df[mu_k_df["station"] == icao].copy()
        mkt["date"] = pd.to_datetime(mkt["date"])
        merged = preds.merge(mkt[["date", "mu_k"]], on="date", how="inner")
        merged = merged.dropna(subset=["mu_k"])
        if len(merged) == 0:
            results[label] = {"mae": None, "gate": "N/A"}
            continue
        ensemble_mae = abs(merged["pred_f"] - merged["actual_f"]).mean()
        market_mae = abs(merged["mu_k"] - merged["actual_f"]).mean()
        delta = market_mae - ensemble_mae
        gate = "PASS" if delta > 0 else "FAIL"
        results[label] = {
            "mae": round(ensemble_mae, 4),
            "market_mae": round(market_mae, 4),
            "delta": round(delta, 4),
            "gate": gate,
            "n_events": len(merged),
        }
    return results


def main():
    print("=" * 60)
    print("HRRR Integration — Non-Core KXHIGH Cities")
    print("=" * 60)

    print("\n[1/5] Loading data...")
    hrrr = load_hrrr()
    hourly = load_hourly_ensemble()
    acis = load_acis()

    print("\n[2/5] Merging datasets...")
    merged = merge_datasets(hrrr, hourly, acis)

    print("\n[3/5] Computing per-city MAE comparison...")
    results = compute_models(merged)
    print(f"\n  Results for {len(results)} cities:")
    for _, r in results.iterrows():
        imp = "✓" if r["improved"] else "✗"
        print(f"  {r['station']}: 2-model={r['ridge_2model_mae']:.4f}°F → "
              f"3-model={r['ridge_3model_mae']:.4f}°F "
              f"(Δ={r['delta_2to3']:+.4f}°F, {r['delta_pct']:+.1f}%) {imp}")

    # Write ensemble_results.csv
    results.to_csv(OUTPUT_DIR / "ensemble_results.csv", index=False)
    print(f"\n  Saved to {OUTPUT_DIR / 'ensemble_results.csv'}")

    # Count improvements
    improved_count = results["improved"].sum()
    total = len(results)
    print(f"\n  HRRR improves {improved_count}/{total} cities")

    print("\n[4/5] Computing walk-forward Section C gate comparison...")
    # Load market mu_k
    mu_k = load_market_mu_k()

    gate_rows = []
    for icao in NON_CORE_CITIES:
        city_df = merged[merged["station"] == icao].copy()
        if len(city_df) < 400:  # Need enough for rolling window
            continue
        print(f"\n  {icao}: running walk-forward Ridge...")
        # 2-model rolling Ridge
        p2 = compute_rolling_ridge_2model(city_df, icao)
        # 3-model rolling Ridge
        p3 = compute_rolling_ridge_3model(city_df, icao)
        gate = compute_section_c_gate(p2, p3, mu_k, icao)

        # Also add naive GFS+ICON mean and GFS+HRRR mean for comparison
        city_mkt = mu_k[mu_k["station"] == icao].copy()
        city_mkt["date"] = pd.to_datetime(city_mkt["date"])
        test = city_df[city_df["date"] >= "2026-01-01"]
        test_mkt = test.merge(city_mkt[["date", "mu_k"]], on="date", how="inner")

        gfsicon_mean_df = test_mkt.copy()
        gfsicon_mean_df["pred_f"] = gfsicon_mean_df["gfs_icon_mean"]
        gfsicon_mae = abs(gfsicon_mean_df["pred_f"] - gfsicon_mean_df["actual_f"]).mean()
        gfsicon_mkt_mae = abs(gfsicon_mean_df["mu_k"] - gfsicon_mean_df["actual_f"]).mean()
        gfsicon_gate = "PASS" if gfsicon_mkt_mae > gfsicon_mae else "FAIL"

        city_df["gfs_hrrr_mean"] = (city_df["gfs_daily_max"] + city_df["hrrr_daily_max"]) / 2
        gfs_hrrr_test = test_mkt.copy()
        if "gfs_hrrr_mean" in test_mkt.columns:
            gfs_hrrr_preds = gfs_hrrr_test["gfs_hrrr_mean"]
        else:
            test_tmp = city_df[city_df["date"] >= "2026-01-01"]
            test_tmp_mkt = test_tmp.merge(city_mkt[["date", "mu_k"]], on="date", how="inner")
            gfs_hrrr_preds = test_tmp_mkt["gfs_hrrr_mean"] if "gfs_hrrr_mean" in test_tmp_mkt.columns else None

        if gfs_hrrr_preds is not None and len(gfs_hrrr_preds) > 0:
            gfs_hrrr_mae = abs(gfs_hrrr_preds - test_mkt["actual_f"]).mean()
            gfs_hrrr_gate = "PASS" if gfsicon_mkt_mae > gfs_hrrr_mae else "FAIL"
        else:
            gfs_hrrr_mae = None
            gfs_hrrr_gate = "N/A"

        for model_label, g in gate.items():
            gate_rows.append({
                "station": icao,
                "model": model_label,
                "mae": g.get("mae"),
                "market_mae": g.get("market_mae"),
                "delta": g.get("delta"),
                "gate": g.get("gate"),
                "n_events": g.get("n_events"),
            })

        # Add naive means
        gate_rows.append({
            "station": icao, "model": "GFS+ICON simple mean (naive)",
            "mae": round(gfsicon_mae, 4), "market_mae": round(gfsicon_mkt_mae, 4),
            "delta": round(gfsicon_mkt_mae - gfsicon_mae, 4), "gate": gfsicon_gate,
            "n_events": len(gfsicon_mean_df),
        })
        if gfs_hrrr_mae is not None:
            gate_rows.append({
                "station": icao, "model": "GFS+HRRR simple mean (naive)",
                "mae": round(gfs_hrrr_mae, 4), "market_mae": round(gfsicon_mkt_mae, 4),
                "delta": round(gfsicon_mkt_mae - gfs_hrrr_mae, 4), "gate": gfs_hrrr_gate,
                "n_events": len(gfsicon_mean_df),
            })

    gate_df = pd.DataFrame(gate_rows)
    gate_df.to_csv(OUTPUT_DIR / "gate_comparison.csv", index=False)
    print(f"\n  Gate comparison saved to {OUTPUT_DIR / 'gate_comparison.csv'}")

    # Print gate summary
    print("\n\n[5/5] Section C Gate Summary:")
    print(f"{'City':<6} {'Model':<35} {'MAE':>8} {'Mkt MAE':>8} {'Δ':>8} {'Gate':<6} {'N':>5}")
    print("-" * 80)
    for _, r in gate_df.iterrows():
        mae_s = f"{r['mae']:.3f}" if r['mae'] is not None else "N/A"
        mkt_s = f"{r['market_mae']:.3f}" if r['market_mae'] is not None else "N/A"
        delta_s = f"{r['delta']:+.3f}" if r['delta'] is not None else "N/A"
        print(f"  {r['station']:<6} {r['model']:<35} {mae_s:>8} {mkt_s:>8} {delta_s:>8} {r['gate']:<6} {r['n_events']:<5}")

    # Count gates
    pass_count = len(gate_df[gate_df["gate"] == "PASS"])
    fail_count = len(gate_df[gate_df["gate"] == "FAIL"])
    print(f"\n  Model-level gates: {pass_count} PASS, {fail_count} FAIL")


if __name__ == "__main__":
    main()
