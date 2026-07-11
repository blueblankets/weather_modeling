"""
nn_weather_prediction.py (v5) — Debug version
==============================================
Quick debug of the NaN issue in cross-city walk-forward.
"""
import warnings
from pathlib import Path
from datetime import datetime
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.neural_network import MLPRegressor
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import mean_absolute_error
import time

warnings.filterwarnings('ignore')

ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = ROOT / "data" / "external"
OUTPUT_DIR = ROOT / "reports" / "research" / "nn_weather_prediction"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

CITIES = ["KLAX", "KNYC", "KATL", "KHOU", "KMIA", "KBOS", "KDCA",
          "KPHL", "KPHX", "KSFO", "KORD", "KSEA", "KDEN"]
ROLLING_WINDOW = 120
TEMP_MIN, TEMP_MAX = -20.0, 130.0

MLP_CONFIG = {
    "hidden_layer_sizes": (32, 16),
    "activation": "relu",
    "solver": "adam",
    "alpha": 1.0,
    "batch_size": 64,
    "learning_rate_init": 0.005,
    "max_iter": 400,
    "early_stopping": True,
    "validation_fraction": 0.1,
    "n_iter_no_change": 15,
    "random_state": 42,
    "tol": 1e-3,
}

RIDGE_ALPHA = 1.0


def load_all_cities():
    """Load all 13 cities into a single unified DataFrame."""
    all_dfs = []
    for station in CITIES:
        om_path = DATA_DIR / f"openmeteo_{station}_models.csv"
        if not om_path.exists():
            continue
        om = pd.read_csv(om_path)
        om["date"] = pd.to_datetime(om["date"])
        model_cols = [c for c in om.columns if c.startswith("temp_")]
        for mc in model_cols:
            short = mc.replace("temp_", "").replace("_global", "").replace("_seamless", "").replace("_ifs04", "")
            om[f"{short}_f"] = om[mc] * 9.0 / 5.0 + 32.0
        keep = ["date"] + [c for c in om.columns if c.endswith("_f")]
        om = om[keep].copy()
        acis_path = DATA_DIR / f"acis_{station}_daily.csv"
        if not acis_path.exists():
            continue
        acis = pd.read_csv(acis_path)
        acis["date"] = pd.to_datetime(acis["date"])
        acis = acis[["date", "maxt"]]
        df = om.merge(acis, on="date", how="inner")
        if len(df) < ROLLING_WINDOW + 10:
            continue
        df["station"] = station
        all_dfs.append(df)

    if not all_dfs:
        return None

    combined = pd.concat(all_dfs, ignore_index=True)
    combined = combined.sort_values(["date", "station"]).reset_index(drop=True)
    return combined


def add_engineered_features(combined):
    """Add seasonal, spread, mean, and city encoding features. Fill NaNs."""
    # Seasonal
    doy = combined["date"].dt.dayofyear
    combined["day_sin"] = np.sin(2 * np.pi * doy / 365.25)
    combined["day_cos"] = np.cos(2 * np.pi * doy / 365.25)

    # Model spread/mean — but only from non-NaN _f columns
    # Get columns ending with _f but NOT the engineered ones we're about to add
    raw_f_cols = [c for c in combined.columns if c.endswith("_f")]
    # Also exclude maxt (though maxt doesn't end with _f)
    if len(raw_f_cols) >= 2:
        # Compute mean and std per row, ignoring NaN
        row_vals = combined[raw_f_cols].values
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            row_mean = np.nanmean(row_vals, axis=1)
            row_std = np.nanstd(row_vals, axis=1)
            row_std = np.nan_to_num(row_std, nan=0.0)
        combined["model_mean_f"] = row_mean
        combined["model_spread_f"] = row_std
        # Add to raw_f_cols for potential future use
        raw_f_cols += ["model_mean_f", "model_spread_f"]

    # City encoding
    city_mean = combined.groupby("station")["maxt"].transform("mean")
    combined["city_enc"] = city_mean

    # Fill ALL remaining NaN in float columns (from ECMWF mismatched cities)
    float_cols = combined.select_dtypes(include=[np.float64, np.float32]).columns
    for col in float_cols:
        na_mask = combined[col].isna()
        if na_mask.any():
            col_median = combined[col].median()
            if pd.isna(col_median):
                # Entire column is NaN (e.g., ECMWF only for some cities) — fill with 0
                combined.loc[na_mask, col] = 0.0
            else:
                combined.loc[na_mask, col] = col_median

    # Verify no NaN remains
    remaining = combined.select_dtypes(include=[np.number]).isna().sum().sum()
    if remaining > 0:
        nan_cols = combined.columns[combined.isna().any()].tolist()
        print(f"  Warning: {remaining} NaN still in columns: {nan_cols}")

    return combined


def get_features(combined):
    """Get feature column names."""
    base = sorted([c for c in combined.columns if c.endswith("_f")])
    extra = [c for c in ["day_sin", "day_cos", "city_enc"] if c in combined.columns]
    return base + extra


def walkforward(combined, features, use_nn=False):
    """Walk-forward on pooled data. Train on rolling 120d window."""
    dates = sorted(combined["date"].unique())
    if len(dates) < ROLLING_WINDOW + 1:
        return []

    results = []
    for idx, test_date in enumerate(dates[ROLLING_WINDOW:]):
        if idx % 100 == 0 and use_nn:
            print(f"    [{idx}] ", end="", flush=True)

        train_cutoff = test_date - pd.Timedelta(days=ROLLING_WINDOW)
        train_df = combined[(combined["date"] >= train_cutoff) & (combined["date"] < test_date)]
        test_df = combined[combined["date"] == test_date]

        if len(train_df) < 100 or len(test_df) == 0:
            continue

        X_train = train_df[features].values.astype(np.float64)
        y_train = train_df["maxt"].values.ravel().astype(np.float64)
        X_test = test_df[features].values.astype(np.float64)
        y_test = test_df["maxt"].values.ravel().astype(np.float64)

        # Final NaN safety check with fill
        for arr in [X_train, X_test]:
            for ci in range(arr.shape[1]):
                m = np.isnan(arr[:, ci])
                if m.any():
                    arr[m, ci] = 0.0  # safe fallback

        scaler = StandardScaler()
        X_train_sc = scaler.fit_transform(X_train)
        X_test_sc = scaler.transform(X_test)

        try:
            if use_nn:
                model = MLPRegressor(**MLP_CONFIG, verbose=False)
            else:
                model = Ridge(alpha=RIDGE_ALPHA, random_state=42)
            model.fit(X_train_sc, y_train)
            preds = model.predict(X_test_sc)
            preds = np.clip(preds, TEMP_MIN, TEMP_MAX)

            for j, stn in enumerate(test_df["station"].values):
                results.append({
                    "station": stn,
                    "date": test_df.iloc[j]["date"].strftime("%Y-%m-%d"),
                    "actual": float(y_test[j]),
                    "predicted": float(preds[j]),
                })
        except Exception as e:
            continue

        if idx % 100 == 0 and use_nn:
            print(f"ok ({len(results)} so far)")

    return results


def main():
    t0 = time.time()
    print(f"{'='*72}")
    print(f"  NN WEATHER PREDICTION — Cross-City MLP (v5)")
    print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print(f"{'='*72}")

    print("\n  Loading data...")
    combined = load_all_cities()
    if combined is None:
        print("  FAILED: No data")
        return

    print(f"  Raw shape: {combined.shape}")
    combined = add_engineered_features(combined)
    features = get_features(combined)
    n_stations = combined["station"].nunique()
    print(f"  Final: {len(combined)} rows ({n_stations} cities), {len(features)} features: {features}")
    print(f"  Date range: {combined['date'].min().date()} → {combined['date'].max().date()}")

    # Ridge
    print(f"\n{'─'*72}")
    print(f"  RIDGE (pooled)")
    print(f"{'─'*72}")
    t1 = time.time()
    rr = walkforward(combined, features, use_nn=False)
    t2 = time.time()
    print(f"  Done: {len(rr)} predictions in {t2-t1:.1f}s")

    if not rr:
        print("  FAILED: No results")
        return

    rr_df = pd.DataFrame(rr)
    ridge_global = mean_absolute_error(rr_df["actual"], rr_df["predicted"])
    ridge_city = {}
    for s in sorted(rr_df["station"].unique()):
        sub = rr_df[rr_df["station"] == s]
        ridge_city[s] = round(mean_absolute_error(sub["actual"], sub["predicted"]), 4)

    print(f"  Global MAE: {ridge_global:.4f}F")
    for s, v in ridge_city.items():
        print(f"    {s}: {v:.4f}F")

    # NN
    print(f"\n{'─'*72}")
    print(f"  NN (cross-city MLP)")
    print(f"{'─'*72}")
    t3 = time.time()
    nr = walkforward(combined, features, use_nn=True)
    t4 = time.time()
    print(f"\n  Done: {len(nr)} predictions in {t4-t3:.1f}s")

    if not nr:
        print("  FAILED: No NN results")
        return

    nr_df = pd.DataFrame(nr)
    nn_global = mean_absolute_error(nr_df["actual"], nr_df["predicted"])
    nn_city = {}
    for s in sorted(nr_df["station"].unique()):
        sub = nr_df[nr_df["station"] == s]
        nn_city[s] = round(mean_absolute_error(sub["actual"], sub["predicted"]), 4)

    print(f"  Global MAE: {nn_global:.4f}F")
    for s, v in nn_city.items():
        print(f"    {s}: {v:.4f}F")

    # Summary
    print(f"\n{'='*72}")
    print(f"  RESULTS")
    print(f"{'='*72}")

    all_cities = sorted(set(ridge_city.keys()) | set(nn_city.keys()))
    print(f"\n  {'City':6s}  {'Ridge':8s}  {'NN':8s}  {'ΔMAE':8s}  {'Δ%':7s}")
    print(f"  {'─'*6}  {'─'*8}  {'─'*8}  {'─'*8}  {'─'*7}")
    n_better = 0
    n_c1 = 0
    for s in all_cities:
        rv = ridge_city.get(s, 999)
        nv = nn_city.get(s, 999)
        delta = nv - rv
        dpct = delta / rv * 100 if rv != 999 else 0
        c1 = delta < -0.03
        better = delta < 0
        if better:
            n_better += 1
        if c1:
            n_c1 += 1
        marker = " ✓✓" if c1 else ("  ✓" if better else "  ✗")
        print(f"  {s:6s}  {rv:<8.4f}  {nv:<8.4f}  {delta:+<8.4f}  {dpct:+<7.2f}%{marker}")

    delta_global = nn_global - ridge_global
    print(f"\n  GLOBAL:  {ridge_global:<8.4f}  {nn_global:<8.4f}  {delta_global:+<8.4f}  {(delta_global/ridge_global*100):+<7.2f}%")
    print(f"\n  NN beats Ridge: {n_better}/{len(all_cities)} | C1 pass: {n_c1}/{len(all_cities)}")
    print(f"  Global Δ: {delta_global:+.4f}°F")

    # Save
    rr_df.to_csv(OUTPUT_DIR / "cross_city_ridge_predictions.csv", index=False)
    nr_df.to_csv(OUTPUT_DIR / "cross_city_nn_predictions.csv", index=False)
    print(f"\n  Saved: {OUTPUT_DIR}")

    elapsed = time.time() - t0
    print(f"\n  Time: {elapsed:.1f}s")
    print(f"{'='*72}")


if __name__ == "__main__":
    main()
