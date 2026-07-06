"""
ensemble_improvement_gbm.py  (v2)
==================================
Test whether GBM can beat the Ridge ensemble for failing cities.
REMOVED lookahead bias features (gfs_error_today, is_heatwave, is_coldsnap).
Only uses legitimate time-series features.
"""
import sys, json, csv, warnings
from pathlib import Path
from datetime import datetime
import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error
from sklearn.preprocessing import StandardScaler

warnings.filterwarnings('ignore')

ROOT = Path(__file__).resolve().parent.parent.parent

CITIES = ["KHOU","KDCA","KNYC","KPHX","KSFO","KORD","KSEA","KDEN","KPHL"]

ECMWF_DIR = ROOT / "data" / "external" / "ecmwf_archive"
TRAINING_DATA = ROOT / "strategies" / "weather_modeling" / "engineered_features_training.csv"
MARKET_VS_ENSEMBLE = ROOT / "strategies" / "weather_modeling" / "market_vs_ensemble_4model.csv"
OUTPUT_DIR = ROOT / "strategies" / "weather_modeling"
OUTPUT_PATH = OUTPUT_DIR / "gbm_ensemble_comparison_v2.csv"

GBM_PARAMS = {"n_estimators": 300, "max_depth": 4, "learning_rate": 0.05,
              "subsample": 0.8, "min_samples_leaf": 10, "random_state": 42}

def train_and_evaluate(station, df, market_mae, n_oos):
    df = df.sort_values("date").reset_index(drop=True)

    # SAFE features only — no lookahead
    features = [
        "temp_gfs_seamless_f", "temp_icon_global_f", "temp_gem_global_f",
        "model_spread", "model_range", "model_std",
    ]

    # Add ECMWF from archive
    ecmwf_path = ECMWF_DIR / f"{station}_ecmwf.csv"
    if ecmwf_path.exists():
        ecmwf = pd.read_csv(ecmwf_path)
        ecmwf["date"] = ecmwf["date"].astype(str)
        if "temp_ecmwf_ifs04" in ecmwf.columns:
            ecmwf_col = ecmwf[["date","temp_ecmwf_ifs04"]].copy()
            ecmwf_col["temp_ecmwf_ifs04_f"] = ecmwf_col["temp_ecmwf_ifs04"] * 9/5 + 32
            df = df.merge(ecmwf_col[["date","temp_ecmwf_ifs04_f"]], on="date", how="left")

    # Add engineered features — SAFE ones only
    train_data = pd.read_csv(TRAINING_DATA)
    train_station = train_data[train_data["station"] == station].copy()
    train_station["date"] = train_station["date"].astype(str)

    # Only merge SAFE features: lags, bias, month, day_of_year, trends
    safe_extra = ["month", "day_of_year",
                  "gfs_error_lag1", "gfs_error_lag2", "gfs_error_lag3",
                  "gfs_bias_3d", "gfs_bias_7d", "gfs_mae_3d",
                  "temp_trend_3d", "temp_trend_sign",
                  "gfs_icon_diff", "gfs_gem_diff", "icon_gem_diff"]
    available_extra = [c for c in safe_extra if c in train_station.columns]
    merge_cols = ["date"] + available_extra
    df = df.merge(train_station[merge_cols], on="date", how="left")

    # Target
    if "actual_temp" not in df.columns and "maxt_f" in df.columns:
        df["actual_temp"] = df["maxt_f"]
    df = df.dropna(subset=["actual_temp"]).reset_index(drop=True)

    if len(df) < 30:
        return None, None, None, None

    # Time split
    if n_oos and n_oos < len(df):
        split_point = len(df) - n_oos
    else:
        split_point = int(len(df) * 0.8)
    train_df = df.iloc[:split_point]
    test_df = df.iloc[split_point:]

    # Build feature list
    avail = [f for f in features if f in df.columns]
    avail += [f for f in available_extra if f in df.columns]
    if "temp_ecmwf_ifs04_f" in df.columns:
        avail.append("temp_ecmwf_ifs04_f")

    avail_in_df = [f for f in avail if f in df.columns]

    X_train = train_df[avail_in_df].fillna(train_df[avail_in_df].median())
    y_train = train_df["actual_temp"]
    X_test = test_df[avail_in_df].fillna(train_df[avail_in_df].median())
    y_test = test_df["actual_temp"]

    if len(X_train) < 20 or len(X_test) < 5:
        return None, None, None, None

    scaler = StandardScaler()
    X_train_sc = scaler.fit_transform(X_train)
    X_test_sc = scaler.transform(X_test)

    # Ridge
    ridge = Ridge(alpha=1.0, random_state=42)
    ridge.fit(X_train_sc, y_train)
    ridge_mae = mean_absolute_error(y_test, ridge.predict(X_test_sc))

    # GBM
    gbm = GradientBoostingRegressor(**GBM_PARAMS)
    gbm.fit(X_train, y_train)
    gbm_mae = mean_absolute_error(y_test, gbm.predict(X_test))

    # Simple mean
    mean_cols = [c for c in ["temp_gfs_seamless_f","temp_icon_global_f","temp_gem_global_f"] if c in df.columns]
    mean_mae = mean_absolute_error(y_test[:len(X_test)], X_test[mean_cols].mean(axis=1)) if len(mean_cols) >= 2 else None

    return ridge_mae, gbm_mae, mean_mae, {"n_train":len(X_train),"n_test":len(X_test),"n_features":len(avail_in_df),"features":avail_in_df}

def main():
    print(f"{'='*72}")
    print(f"  ENSEMBLE IMPROVEMENT v2 — NO lookahead features")
    print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print(f"{'='*72}")

    gate_results = {}
    try:
        with open(OUTPUT_DIR / "section_c_gate_results.csv") as f:
            for row in csv.DictReader(f):
                gate_results[row["station"]] = row
    except FileNotFoundError:
        pass

    results = []
    for station in CITIES:
        print(f"\n{'─'*60}")
        print(f"  {station}")
        print(f"{'─'*60}")

        ecmwf_path = ECMWF_DIR / f"{station}_ecmwf.csv"
        if not ecmwf_path.exists():
            print(f"    No ECMWF archive for {station}")
            continue

        df = pd.read_csv(ecmwf_path)
        for col in df.columns:
            if col.startswith("temp_") and col != "station":
                df[f"{col}_f"] = df[col] * 9/5 + 32
        df["date"] = df["date"].astype(str)

        # Get actual temps
        train_full = pd.read_csv(TRAINING_DATA)
        station_full = train_full[train_full["station"]==station][["date","actual_temp"]].copy()
        station_full["date"] = station_full["date"].astype(str)
        df = df.merge(station_full, on="date", how="left")

        acis_path = ROOT / "data" / "external" / f"acis_{station}_daily.csv"
        if acis_path.exists():
            acis = pd.read_csv(acis_path)
            acis = acis[["date","maxt"]]
            acis["date"] = acis["date"].astype(str)
            df = df.merge(acis, on="date", how="left")
            df["actual_temp"] = df["actual_temp"].fillna(df["maxt"])

        market_mae = None
        if station in gate_results:
            try: market_mae = float(gate_results[station]["market_mae_f"])
            except: pass

        n_oos = min(180, len(df)//4)
        ridge_mae, gbm_mae, mean_mae, details = train_and_evaluate(station, df, market_mae, n_oos)
        if ridge_mae is None:
            continue

        gate_status = gate_results.get(station,{}).get("gate_pass","UNKNOWN")

        print(f"    Mean ensemble MAE:  {mean_mae:.3f}F" if mean_mae else "")
        print(f"    Ridge MAE:         {ridge_mae:.3f}F")
        print(f"    GBM MAE:           {gbm_mae:.3f}F")
        if market_mae:
            print(f"    Market MAE:        {market_mae:.3f}F")
            print(f"    Ridge advantage:   {market_mae-ridge_mae:+.3f}F  [PASS={market_mae>ridge_mae}]")
            print(f"    GBM advantage:     {market_mae-gbm_mae:+.3f}F  [PASS={market_mae>gbm_mae}]")

        results.append({
            "station": station,
            "ridge_mae_f": round(ridge_mae,3),
            "gbm_mae_f": round(gbm_mae,3) if gbm_mae else None,
            "mean_mae_f": round(mean_mae,3) if mean_mae else None,
            "market_mae_f": round(market_mae,3) if market_mae else None,
            "ridge_advantage_vs_market": round(market_mae-ridge_mae,3) if market_mae else None,
            "gbm_advantage_vs_market": round(market_mae-gbm_mae,3) if market_mae and gbm_mae else None,
            "ridge_passes_gate": market_mae > ridge_mae if market_mae else None,
            "gbm_passes_gate": market_mae > gbm_mae if market_mae and gbm_mae else None,
            "n_test": details["n_test"],
            "n_train": details["n_train"],
            "n_features": details["n_features"],
        })

    if results:
        with open(OUTPUT_PATH, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=results[0].keys())
            writer.writeheader()
            writer.writerows(results)
        print(f"\n{'='*72}")
        print(f"  SAVED: {OUTPUT_PATH}")
        print(f"{'='*72}")
        print(f"\n{'Station':6s} {'Ridge_MAE':10s} {'GBM_MAE':9s} {'Market':8s} {'Ridge_Adv':9s} {'Ridge?':6s} {'GBM?' :5s}")
        print(f"{'─'*6} {'─'*10} {'─'*9} {'─'*8} {'─'*9} {'─'*6} {'─'*5}")
        for r in results:
            rp = 'PASS' if r['ridge_passes_gate'] else 'FAIL'
            gp = 'PASS' if r.get('gbm_passes_gate') else 'FAIL'
            print(f"{r['station']:6s} {r['ridge_mae_f']:>8.3f}F {str(r['gbm_mae_f'] or '-'):>8s} {str(r['market_mae_f'] or '-'):>7s} {str(r['ridge_advantage_vs_market'] or '-'):>8s} {rp:>6s} {gp:>5s}")
    else:
        print("\n  No results.")

if __name__ == "__main__":
    main()
