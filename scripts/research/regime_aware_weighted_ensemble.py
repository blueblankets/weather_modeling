"""
Regime-Aware Weighted Ensemble — Main Analysis
===============================================
New Direction: Test whether regime-conditioned ensemble weighting
outperforms static per-city Ridge regression for daily max temp.

Data source: ECMWF archive (GFS/ICON/GEM/ECMWF) + HRRR + ACIS
"""
import sys, csv, json, warnings, math
from pathlib import Path
from datetime import datetime, date
from collections import defaultdict

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge, RidgeCV
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import mean_absolute_error
from scipy.stats import ttest_rel, wilcoxon, pearsonr

warnings.filterwarnings('ignore')

ROOT = Path(__file__).resolve().parent.parent.parent
ECMWF_DIR = ROOT / "data" / "external" / "ecmwf_archive"
ACIS_DIR = ROOT / "data" / "external"
OUTPUT_DIR = ROOT / "reports" / "research" / "regime_aware_weighted_ensemble"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

STATIC_RESULTS = ROOT / "strategies" / "weather_modeling" / "section_c_gate_results.csv"
HRRR_RESULTS = ROOT / "reports" / "research" / "hrrr_ensemble_integration" / "ensemble_results.csv"

CITIES = [
    ("KLAX", "Los Angeles"), ("KNYC", "New York City"), ("KMIA", "Miami"),
    ("KDEN", "Denver"), ("KPHL", "Philadelphia"), ("KHOU", "Houston"),
    ("KATL", "Atlanta"), ("KSEA", "Seattle"), ("KPHX", "Phoenix"),
    ("KBOS", "Boston"), ("KDCA", "Washington DC"), ("KSFO", "San Francisco"),
    ("KORD", "Chicago"),
]
CITY_NAMES = {c[0]: c[1] for c in CITIES}

# ─── Data Loading ────────────────────────────────────────────────────────────

def load_actuals():
    """Load actual temps from ACIS files per city."""
    actuals = {}
    for station, _ in CITIES:
        acis_file = ACIS_DIR / f"acis_{station}_daily.csv"
        if not acis_file.exists():
            continue
        act = {}
        with open(acis_file, "r") as f:
            reader = csv.DictReader(f)
            for row in reader:
                d = row.get("date", "")
                try:
                    act[d] = float(row["maxt"])
                except (ValueError, TypeError, KeyError):
                    pass
        actuals[station] = act
    return actuals


def load_ecmwf_data():
    """Load ECMWF archive data (Celsius model temps) for each station."""
    model_data = {}
    for station, _ in CITIES:
        ecmwf_file = ECMWF_DIR / f"{station}_ecmwf.csv"
        if not ecmwf_file.exists():
            print(f"  WARN: No ECMWF archive for {station}")
            continue
        df = pd.read_csv(ecmwf_file)
        df["date"] = df["date"].astype(str)
        df["station"] = station
        model_data[station] = df
    return model_data


def load_hrrr_data():
    """Load HRRR data from the HRRR integration report output."""
    # HRRR data was saved as CSV during integration
    # Let's look for the raw HRRR data
    hrrr_raw = ROOT / "reports" / "research" / "hrrr_ensemble_integration" / "hrrr_data_raw.csv"
    if hrrr_raw.exists():
        df = pd.read_csv(hrrr_raw)
        return df
    
    # Try to load from the HRRR saved results
    # The HRRR integration fetched data and saved it
    hrrr_data = {}
    for station, _ in CITIES:
        hrrr_file = ROOT / "reports" / "research" / "hrrr_ensemble_integration" / f"hrrr_{station}.csv"
        if hrrr_file.exists():
            df = pd.read_csv(hrrr_file)
            hrrr_data[station] = df
    return hrrr_data


def c_to_f(c):
    return c * 9.0 / 5.0 + 32.0 if c is not None else None


def build_regime_features(row):
    """
    Build regime classification features from forecast data only.
    All features are observable at forecast time.
    """
    feats = {}
    
    # 1. Model spread quartiles (will be binned globally per city)
    model_spread_raw = row.get("model_spread")
    if model_spread_raw is not None and not (isinstance(model_spread_raw, float) and math.isnan(model_spread_raw)):
        feats["model_spread"] = model_spread_raw
    else:
        # Compute from available model temps
        model_names_spread = ["temp_gfs_seamless_f", "temp_icon_global_f", 
                              "temp_gem_global_f", "temp_ecmwf_ifs04_f",
                              "temp_ecmwf_ifs025_f", "temp_hrrr_f"]
        spread_temps = []
        for m in model_names_spread:
            v = row.get(m)
            if v is not None and not (isinstance(v, float) and math.isnan(v)):
                spread_temps.append(v)
        feats["model_spread"] = np.std(spread_temps) if len(spread_temps) >= 2 else 0
    
    # 2. Which model is the highest / lowest?
    model_names = ["temp_gfs_seamless_f", "temp_icon_global_f", 
                   "temp_gem_global_f", "temp_ecmwf_ifs04_f",
                   "temp_ecmwf_ifs025_f", "temp_hrrr_f"]
    temps = {}
    for m in model_names:
        v = row.get(m)
        if v is not None and not (isinstance(v, float) and math.isnan(v)):
            temps[m] = v
    
    if len(temps) >= 3:
        max_model = max(temps, key=temps.get)
        min_model = min(temps, key=temps.get)
        feats["max_model_idx"] = model_names.index(max_model) if max_model in model_names else -1
        feats["min_model_idx"] = model_names.index(min_model) if min_model in model_names else -1
        feats["model_range"] = temps[max_model] - temps[min_model]
    else:
        feats["max_model_idx"] = -1
        feats["min_model_idx"] = -1
        feats["model_range"] = 0
    
    # 3. AGFS - ICON differential (sign and magnitude)
    gfs = row.get("temp_gfs_seamless_f")
    icon = row.get("temp_icon_global_f")
    if gfs is not None and icon is not None:
        feats["gfs_icon_diff"] = gfs - icon
        feats["gfs_warmer"] = 1 if gfs > icon else 0
    else:
        feats["gfs_icon_diff"] = 0
        feats["gfs_warmer"] = 0
    
    # 4. Mean forecast temp
    temps_vals = [v for v in temps.values() if v is not None]
    feats["ensemble_mean_f"] = np.mean(temps_vals) if temps_vals else 0
    
    # 5. Month and season
    d = row.get("date", "")
    if d:
        try:
            dt = datetime.strptime(d, "%Y-%m-%d")
            feats["month"] = dt.month
            feats["day_of_year"] = dt.timetuple().tm_yday
            # Season: 0=DJF, 1=MAM, 2=JJA, 3=SON
            m = dt.month
            if m in [12, 1, 2]:
                feats["season"] = 0
            elif m in [3, 4, 5]:
                feats["season"] = 1
            elif m in [6, 7, 8]:
                feats["season"] = 2
            else:
                feats["season"] = 3
        except:
            feats["month"] = 0
            feats["day_of_year"] = 0
            feats["season"] = -1
    else:
        feats["month"] = 0
        feats["day_of_year"] = 0
        feats["season"] = -1
    
    # 6. n_models available
    feats["n_models"] = len(temps)
    
    return feats


def build_merged_dataset(model_data, actuals, hrrr_df):
    """
    Merge ECMWF archive data with HRRR and ACIS actuals.
    Returns DataFrame per city with features + actual_temp.
    """
    city_dfs = {}
    
    for station, _ in CITIES:
        if station not in model_data or station not in actuals:
            continue
        
        df = model_data[station].copy()
        
        # Convert model temps to Fahrenheit
        temp_cols = [c for c in df.columns if c.startswith("temp_")]
        for tc in temp_cols:
            df[f"{tc}_f"] = df[tc].apply(lambda x: c_to_f(x) if pd.notna(x) else None)
        
        # Merge ACIS actuals
        acts = []
        for _, row in df.iterrows():
            d = row["date"]
            acts.append(actuals[station].get(d))
        df["actual_temp"] = acts
        
        # Merge HRRR if available
        if hrrr_df is not None and station in hrrr_df:
            if isinstance(hrrr_df, pd.DataFrame):
                hrrr_station = hrrr_df[hrrr_df["station"] == station] if "station" in hrrr_df.columns else hrrr_df
                if len(hrrr_station) > 0:
                    # HRRR has columns like date, temp_hrrr_conus_f, etc.
                    merge_cols = [c for c in hrrr_station.columns if c in ["date", "temp_hrrr_f", "hrrr_max_f", "temp_hrrr_conus", "temperature_2m_max"]]
                    if "date" in merge_cols:
                        hrrr_merge = hrrr_station[merge_cols].copy()
                        hrrr_merge["date"] = hrrr_merge["date"].astype(str)
                        # Find the HRRR temp column
                        hrrr_temp_cols = [c for c in merge_cols if c != "date" and c in hrrr_merge.columns]
                        if hrrr_temp_cols:
                            # Rename consistently
                            hrrr_merge = hrrr_merge[["date"] + hrrr_temp_cols]
                            # Check if values are in F or C
                            for htc in hrrr_temp_cols:
                                sample_val = hrrr_merge[htc].dropna().iloc[0] if len(hrrr_merge[htc].dropna()) > 0 else 70
                                if sample_val < 50:  # likely Celsius
                                    hrrr_merge[f"temp_hrrr_f"] = hrrr_merge[htc] * 9.0/5.0 + 32.0
                                else:
                                    hrrr_merge[f"temp_hrrr_f"] = hrrr_merge[htc]
                            df = df.merge(hrrr_merge[["date", "temp_hrrr_f"]], on="date", how="left")
        
        # Build regime features
        regime_feats = []
        for _, row in df.iterrows():
            regime_feats.append(build_regime_features(row.to_dict()))
        regime_df = pd.DataFrame(regime_feats)
        df = pd.concat([df, regime_df], axis=1)
        
        # Drop rows without actual_temp
        df = df.dropna(subset=["actual_temp"]).reset_index(drop=True)
        
        if len(df) < 50:
            print(f"  SKIP {station}: only {len(df)} rows after merge")
            continue
        
        city_dfs[station] = df
    
    return city_dfs


# ─── Model Definitions ────────────────────────────────────────────────────────

def train_static_ridge(df, n_oos=180):
    """Static Ridge baseline (per city)."""
    # Features: GFS, ICON, GEM, ECMWF, HRRR temps in F
    model_cols = [c for c in df.columns if c.startswith("temp_") and c.endswith("_f")]
    model_cols = [c for c in model_cols if c != "temp_ecmwf_ifs025_f" or "temp_ecmwf_ifs04_f" not in df.columns]
    
    # Prefer ifs04 over ifs025
    if "temp_ecmwf_ifs04_f" in df.columns and "temp_ecmwf_ifs025_f" in model_cols:
        model_cols.remove("temp_ecmwf_ifs025_f")
    
    df = df.sort_values("date").reset_index(drop=True)
    
    split = max(len(df) - n_oos, int(len(df) * 0.75))
    train = df.iloc[:split].copy()
    test = df.iloc[split:].copy()
    
    avail_cols = [c for c in model_cols if c in df.columns]
    X_train = train[avail_cols].fillna(train[avail_cols].median())
    y_train = train["actual_temp"]
    X_test = test[avail_cols].fillna(train[avail_cols].median())
    y_test = test["actual_temp"]
    
    scaler = StandardScaler()
    X_train_s = scaler.fit_transform(X_train)
    X_test_s = scaler.transform(X_test)
    
    alphas = [10**i for i in range(-3, 4)]
    ridge = RidgeCV(alphas=alphas, scoring="neg_mean_absolute_error")
    ridge.fit(X_train_s, y_train)
    pred = ridge.predict(X_test_s)
    mae = mean_absolute_error(y_test, pred)
    
    return {
        "mae": mae,
        "n_train": len(train),
        "n_test": len(test),
        "preds": list(pred),
        "actuals": list(y_test),
        "dates": list(test["date"]),
        "best_alpha": ridge.alpha_,
    }


def train_regime_weighted_ensemble(df, n_oos=180, n_regimes=3):
    """
    Regime-conditioned weighted ensemble.
    Steps:
    1. Cluster training data into N regimes using forecast features.
    2. For each regime, find optimal model weights (simple average or Ridge).
    3. For test data, classify regime and use that regime's weights.
    """
    df = df.sort_values("date").reset_index(drop=True)
    split = max(len(df) - n_oos, int(len(df) * 0.75))
    train = df.iloc[:split].copy()
    test = df.iloc[split:].copy()
    
    model_cols = [c for c in df.columns if c.startswith("temp_") and c.endswith("_f")]
    if "temp_ecmwf_ifs04_f" in df.columns and "temp_ecmwf_ifs025_f" in model_cols:
        model_cols.remove("temp_ecmwf_ifs025_f")
    
    avail_cols = [c for c in model_cols if c in df.columns]
    
    # ─── Regime classification features (observable at forecast time) ───
    regime_feats = ["model_spread", "model_range", "gfs_icon_diff", 
                    "season", "n_models", "gfs_warmer"]
    avail_regime = [c for c in regime_feats if c in df.columns]
    
    # Also add ensemble_mean_f if available (helps with summer/winter regime)
    if "ensemble_mean_f" in df.columns:
        avail_regime.append("ensemble_mean_f")
    
    # ─── Method 1: Spread-based regime (simple, interpretable) ───
    # Bin model_spread into n_regimes categories based on training quantiles
    spread_vals = train["model_spread"].dropna().values
    if len(spread_vals) < 10:
        spread_bins = [-np.inf, np.inf]  # single regime
    else:
        if n_regimes == 2:
            bins = [np.percentile(spread_vals, 50)]
        elif n_regimes == 3:
            bins = [np.percentile(spread_vals, 33.3), np.percentile(spread_vals, 66.7)]
        elif n_regimes == 4:
            bins = [np.percentile(spread_vals, 25), np.percentile(spread_vals, 50), np.percentile(spread_vals, 75)]
        else:
            bins = [np.percentile(spread_vals, 100 * i / n_regimes) for i in range(1, n_regimes)]
        spread_bins = [-np.inf] + bins + [np.inf]
    
    def get_spread_regime(spread):
        for i in range(len(spread_bins) - 1):
            if spread_bins[i] <= spread < spread_bins[i + 1]:
                return i
        return len(spread_bins) - 2
    
    train["spread_regime"] = train["model_spread"].apply(get_spread_regime)
    test["spread_regime"] = test["model_spread"].apply(get_spread_regime)
    
    # Train Ridge per spread regime
    spread_preds = np.zeros(len(test))
    spread_maes = []
    
    for regime in range(len(spread_bins) - 1):
        r_train = train[train["spread_regime"] == regime]
        r_test = test[test["spread_regime"] == regime]
        
        if len(r_train) < 20:
            r_train = train
        
        if len(r_test) < 3:
            # Not enough test samples for this regime
            continue
        
        X_rt = r_train[avail_cols].fillna(r_train[avail_cols].median())
        y_rt = r_train["actual_temp"]
        X_rs = r_test[avail_cols].fillna(r_train[avail_cols].median())
        
        scaler = StandardScaler()
        X_rt_s = scaler.fit_transform(X_rt)
        X_rs_s = scaler.transform(X_rs)
        
        alphas = [10**i for i in range(-3, 4)]
        ridge = RidgeCV(alphas=alphas, scoring="neg_mean_absolute_error")
        ridge.fit(X_rt_s, y_rt)
        
        row_mask = test.index.isin(r_test.index)
        spread_preds[row_mask] = ridge.predict(X_rs_s)
    
    # ─── Method 2: Season-based regime ───
    season_preds = np.zeros(len(test))
    
    for season in range(4):
        s_train = train[train["season"] == season]
        s_test = test[test["season"] == season]
        
        if len(s_train) < 20:
            s_train = train
        
        if len(s_test) < 3:
            continue
        
        X_st = s_train[avail_cols].fillna(s_train[avail_cols].median())
        y_st = s_train["actual_temp"]
        X_ss = s_test[avail_cols].fillna(s_train[avail_cols].median())
        
        scaler = StandardScaler()
        X_st_s = scaler.fit_transform(X_st)
        X_ss_s = scaler.transform(X_ss)
        
        alphas = [10**i for i in range(-3, 4)]
        ridge = RidgeCV(alphas=alphas, scoring="neg_mean_absolute_error")
        ridge.fit(X_st_s, y_st)
        
        row_mask = test.index.isin(s_test.index)
        season_preds[row_mask] = ridge.predict(X_ss_s)
    
    # ─── Method 3: Temperature-anomaly regime ───
    # High vs normal vs low temp regimes
    mean_temp = train["ensemble_mean_f"].dropna().median() if "ensemble_mean_f" in train.columns else train["actual_temp"].median()
    temp_std = train["ensemble_mean_f"].dropna().std() if "ensemble_mean_f" in train.columns else train["actual_temp"].std()
    
    temp_preds = np.zeros(len(test))
    regimes_t = [(-np.inf, mean_temp - 0.5*temp_std, "cold"),
                 (mean_temp - 0.5*temp_std, mean_temp + 0.5*temp_std, "normal"),
                 (mean_temp + 0.5*temp_std, np.inf, "hot")]
    
    for lo, hi, label in regimes_t:
        if "ensemble_mean_f" in train.columns:
            t_train = train[(train["ensemble_mean_f"] >= lo) & (train["ensemble_mean_f"] < hi)]
            t_test = test[(test["ensemble_mean_f"] >= lo) & (test["ensemble_mean_f"] < hi)]
        else:
            t_train = train.copy()
            t_test = test.copy()
        
        if len(t_train) < 20 or len(t_test) < 3:
            continue
        
        X_tt = t_train[avail_cols].fillna(t_train[avail_cols].median())
        y_tt = t_train["actual_temp"]
        X_ts = t_test[avail_cols].fillna(t_train[avail_cols].median())
        
        scaler = StandardScaler()
        X_tt_s = scaler.fit_transform(X_tt)
        X_ts_s = scaler.transform(X_ts)
        
        alphas = [10**i for i in range(-3, 4)]
        ridge = RidgeCV(alphas=alphas, scoring="neg_mean_absolute_error")
        ridge.fit(X_tt_s, y_tt)
        
        row_mask = test.index.isin(t_test.index)
        temp_preds[row_mask] = ridge.predict(X_ts_s)
    
    # ─── Method 4: Model disagreement regime ───
    # High model_range (models disagree) → different weighting
    if "model_range" in train.columns:
        range_median = train["model_range"].median()
        disc_train_high = train[train["model_range"] > range_median]
        disc_train_low = train[train["model_range"] <= range_median]
        disc_test_high = test[test["model_range"] > range_median]
        
        disc_preds = np.zeros(len(test))
        
        for regime_name, r_train, r_test in [("high_disc", disc_train_high, disc_test_high),
                                              ("low_disc", disc_train_low, test[test["model_range"] <= range_median])]:
            if len(r_train) < 20:
                r_train = train
            
            if len(r_test) < 3:
                continue
            
            X_dt = r_train[avail_cols].fillna(r_train[avail_cols].median())
            y_dt = r_train["actual_temp"]
            X_ds = r_test[avail_cols].fillna(r_train[avail_cols].median())
            
            scaler = StandardScaler()
            X_dt_s = scaler.fit_transform(X_dt)
            X_ds_s = scaler.transform(X_ds)
            
            alphas = [10**i for i in range(-3, 4)]
            ridge = RidgeCV(alphas=alphas, scoring="neg_mean_absolute_error")
            ridge.fit(X_dt_s, y_dt)
            
            row_mask = test.index.isin(r_test.index)
            disc_preds[row_mask] = ridge.predict(X_ds_s)
    else:
        disc_preds = np.zeros(len(test))
    
    # ─── Collect results ───
    results = {}
    y_test_vals = test["actual_temp"].values
    
    # Static Ridge (baseline — re-train on same split)
    static = train_static_ridge(df, n_oos)
    results["static_ridge_mae"] = static["mae"]
    
    # Spread-regime
    spread_test_mask = spread_preds != 0
    if spread_test_mask.sum() > 0:
        results["spread_regime_mae"] = mean_absolute_error(
            test["actual_temp"].values[spread_test_mask], 
            spread_preds[spread_test_mask]
        )
        results["spread_regime_n"] = spread_test_mask.sum()
    else:
        results["spread_regime_mae"] = None
        results["spread_regime_n"] = 0
    
    # Season-regime
    season_test_mask = season_preds != 0
    if season_test_mask.sum() > 0:
        results["season_regime_mae"] = mean_absolute_error(
            test["actual_temp"].values[season_test_mask], 
            season_preds[season_test_mask]
        )
        results["season_regime_n"] = season_test_mask.sum()
    else:
        results["season_regime_mae"] = None
        results["season_regime_n"] = 0
    
    # Temp-regime
    temp_test_mask = temp_preds != 0
    if temp_test_mask.sum() > 0:
        results["temp_regime_mae"] = mean_absolute_error(
            test["actual_temp"].values[temp_test_mask], 
            temp_preds[temp_test_mask]
        )
        results["temp_regime_n"] = temp_test_mask.sum()
    else:
        results["temp_regime_mae"] = None
        results["temp_regime_n"] = 0
    
    # Disagreement-regime
    disc_test_mask = disc_preds != 0
    if disc_test_mask.sum() > 0:
        results["disc_regime_mae"] = mean_absolute_error(
            test["actual_temp"].values[disc_test_mask], 
            disc_preds[disc_test_mask]
        )
        results["disc_regime_n"] = disc_test_mask.sum()
    else:
        results["disc_regime_mae"] = None
        results["disc_regime_n"] = 0
    
    # Simple average of model temps (untrained baseline)
    simple_avg_series = test[avail_cols].mean(axis=1)
    simple_avg = simple_avg_series.values
    results["simple_avg_mae"] = mean_absolute_error(y_test_vals, simple_avg)
    
    # n_train, n_test
    results["n_train"] = len(train)
    results["n_test"] = len(test)
    
    return results, static


# ─── Ensemble of Regimes (soft weighting) ────────────────────────────────────

def train_ensemble_of_regimes(df, n_oos=180, n_clusters=3):
    """
    Train separate Ridge models per regime, then ensemble them
    at test time with soft (continuous) weights based on regime membership.
    """
    df = df.sort_values("date").reset_index(drop=True)
    split = max(len(df) - n_oos, int(len(df) * 0.75))
    train = df.iloc[:split].copy()
    test = df.iloc[split:].copy()
    
    model_cols = [c for c in df.columns if c.startswith("temp_") and c.endswith("_f")]
    if "temp_ecmwf_ifs04_f" in df.columns and "temp_ecmwf_ifs025_f" in model_cols:
        model_cols.remove("temp_ecmwf_ifs025_f")
    avail_cols = [c for c in model_cols if c in df.columns]
    
    # ─── Method: K-means clustering on regime features ───
    cluster_feats = ["model_spread", "model_range", "gfs_icon_diff", "season", "ensemble_mean_f"]
    avail_cluster = [c for c in cluster_feats if c in train.columns]
    
    from sklearn.cluster import KMeans
    
    train_features = train[avail_cluster].fillna(train[avail_cluster].median())
    scaler_c = StandardScaler()
    train_features_s = scaler_c.fit_transform(train_features)
    
    # Cluster training data
    kmeans = KMeans(n_clusters=n_clusters, random_state=42, n_init=10)
    train_clusters = kmeans.fit_predict(train_features_s)
    
    # Train one Ridge per cluster
    cluster_ridges = {}
    for c in range(n_clusters):
        c_train = train.iloc[train_clusters == c]
        if len(c_train) < 20:
            c_train = train  # fallback
        
        X_ct = c_train[avail_cols].fillna(c_train[avail_cols].median())
        y_ct = c_train["actual_temp"]
        
        scaler = StandardScaler()
        X_ct_s = scaler.fit_transform(X_ct)
        
        alphas = [10**i for i in range(-3, 4)]
        ridge = RidgeCV(alphas=alphas, scoring="neg_mean_absolute_error")
        ridge.fit(X_ct_s, y_ct)
        cluster_ridges[c] = (ridge, scaler)
    
    # For test: soft assignment via distance to cluster centers
    test_features = test[avail_cluster].fillna(train[avail_cluster].median())
    test_features_s = scaler_c.transform(test_features)
    
    # Compute soft weights (inverse Euclidean distance)
    all_preds = []
    for i in range(len(test)):
        dists = [np.linalg.norm(test_features_s[i] - kmeans.cluster_centers_[c]) 
                 for c in range(n_clusters)]
        # Convert to soft weights via softmin
        min_dist = min(dists)
        weights = np.exp(-(np.array(dists) - min_dist) / (max(dists) - min_dist + 1e-8))
        weights = weights / weights.sum()
        
        # Get prediction from each cluster ridge
        row = test.iloc[i]
        X_i = row[avail_cols].fillna(train[avail_cols].median()).values.reshape(1, -1)
        
        pred = 0
        for c in range(n_clusters):
            ridge_c, scaler_c = cluster_ridges[c]
            X_i_s = scaler_c.transform(X_i)
            pred += weights[c] * ridge_c.predict(X_i_s)[0]
        
        all_preds.append(pred)
    
    y_test = test["actual_temp"].values
    mae = mean_absolute_error(y_test, all_preds)
    
    return {
        "mae": mae,
        "n_clusters": n_clusters,
        "n_train": len(train),
        "n_test": len(test),
        "preds": all_preds,
    }


# ─── Main ────────────────────────────────────────────────────────────────────

def main():
    print("=" * 78)
    print("  REGIME-AWARE WEIGHTED ENSEMBLE — Main Analysis")
    print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print("=" * 78)
    
    # Load data
    print("\nLoading data...")
    actuals = load_actuals()
    model_data = load_ecmwf_data()
    
    # Load HRRR data
    hrrr_raw = ROOT / "reports" / "research" / "hrrr_ensemble_integration" / "hrrr_data_raw.csv"
    hrrr_df = None
    if hrrr_raw.exists():
        hrrr_df = pd.read_csv(hrrr_raw)
        print(f"  Loaded HRRR data: {len(hrrr_df)} rows")
    else:
        print("  WARN: No HRRR raw data found. Using 4-model only (GFS/ICON/GEM/ECMWF).")
    
    # Build merged dataset
    print("\nBuilding merged dataset with regime features...")
    city_dfs = build_merged_dataset(model_data, actuals, hrrr_df)
    print(f"  {len(city_dfs)} cities with valid data")
    
    # Also load the HRRR integration results (merged data from prior work)
    hrrr_merged = ROOT / "reports" / "research" / "hrrr_ensemble_integration" / "merged_features.csv"
    if hrrr_merged.exists():
        merged_df = pd.read_csv(hrrr_merged)
        print(f"  Loaded HRRR merged features: {len(merged_df)} rows, cols: {list(merged_df.columns)[:15]}")
    
    # ─── Run experiments ────────────────────────────────────────────────
    print("\n" + "=" * 78)
    print("  RUNNING EXPERIMENTS")
    print("=" * 78)
    
    results = []
    for station, city_name in CITIES:
        if station not in city_dfs:
            print(f"\n  SKIP {station} ({city_name}): no data")
            continue
        
        df = city_dfs[station]
        print(f"\n  {'─' * 60}")
        print(f"  {station} ({city_name}) — {len(df)} days")
        print(f"  {'─' * 60}")
        
        # 1. Static Ridge baseline
        static = train_static_ridge(df)
        print(f"  Static Ridge:        MAE={static['mae']:.4f}°F [{static['n_train']} train, {static['n_test']} test]")
        
        # 2. Regime-conditioned methods
        regime_results, _ = train_regime_weighted_ensemble(df)
        
        # Print each regime method
        for method in ["spread_regime", "season_regime", "temp_regime", "disc_regime"]:
            mae = regime_results.get(f"{method}_mae")
            n = regime_results.get(f"{method}_n", 0)
            if mae is not None and n > 0:
                delta = static['mae'] - mae
                pct = (delta / static['mae']) * 100
                better = "BETTER" if delta > 0.01 else ("worse" if delta < -0.01 else "≈")
                print(f"  {method:20s}: MAE={mae:.4f}°F (Δ={delta:+.4f}, {pct:+.2f}%) [{n} test] {better}")
            else:
                print(f"  {method:20s}: SKIP (insufficient data)")
        
        simple_mae = regime_results.get("simple_avg_mae", 0)
        if simple_mae:
            delta_s = static['mae'] - simple_mae
            print(f"  {'simple_avg':20s}: MAE={simple_mae:.4f}°F (Δ={delta_s:+.4f})")
        
        # 3. K-means ensemble of regimes
        for k in [3, 4]:
            eor = train_ensemble_of_regimes(df, n_clusters=k)
            delta_e = static['mae'] - eor['mae']
            pct_e = (delta_e / static['mae']) * 100
            better_e = "BETTER" if delta_e > 0.01 else ("worse" if delta_e < -0.01 else "≈")
            print(f"  {'kmeans_k' + str(k):20s}: MAE={eor['mae']:.4f}°F (Δ={delta_e:+.4f}, {pct_e:+.2f}%) {better_e}")
        
        # ─── Store results ───
        row = {
            "station": station,
            "city": city_name,
            "n_train": static['n_train'],
            "n_test": static['n_test'],
            "static_ridge_mae": round(static['mae'], 4),
            "static_ridge_best_alpha": static.get('best_alpha', None),
        }
        for method in ["spread_regime", "season_regime", "temp_regime", "disc_regime"]:
            mae = regime_results.get(f"{method}_mae")
            row[f"{method}_mae"] = round(mae, 4) if mae else None
            row[f"{method}_delta"] = round(static['mae'] - mae, 4) if mae else None
            row[f"{method}_pct"] = round(((static['mae'] - mae) / static['mae']) * 100, 2) if mae and static['mae'] > 0 else None
            row[f"{method}_n"] = regime_results.get(f"{method}_n", 0)
        
        row["simple_avg_mae"] = round(simple_mae, 4) if simple_mae else None
        
        for k in [3, 4]:
            eor = train_ensemble_of_regimes(df, n_clusters=k)
            row[f"kmeans_k{k}_mae"] = round(eor['mae'], 4)
            row[f"kmeans_k{k}_delta"] = round(static['mae'] - eor['mae'], 4)
            row[f"kmeans_k{k}_pct"] = round(((static['mae'] - eor['mae']) / static['mae']) * 100, 2)
        
        results.append(row)
    
    # ─── Save results ───────────────────────────────────────────────────
    if results:
        result_path = OUTPUT_DIR / "regime_ensemble_results.csv"
        with open(result_path, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=results[0].keys())
            writer.writeheader()
            writer.writerows(results)
        print(f"\n{'=' * 78}")
        print(f"  SAVED: {result_path}")
    
        # ─── Summary table ──────────────────────────────────────────────
        print(f"\n{'=' * 78}")
        print(f"  SUMMARY — MAE comparison vs Static Ridge (Δ = negative = worse)")
        print(f"{'=' * 78}")
        
        header = f"{'City':-<22s} {'Ridge_MAE':>10s} {'Spread':>10s} {'Season':>10s} {'TempReg':>10s} {'DiscReg':>10s} {'KM3':>10s} {'KM4':>10s}"
        print(header)
        print("-" * len(header))
        
        for r in results:
            ridge = r['static_ridge_mae']
            spread = r.get('spread_regime_delta', '')
            season = r.get('season_regime_delta', '')
            temp_r = r.get('temp_regime_delta', '')
            disc = r.get('disc_regime_delta', '')
            km3 = r.get('kmeans_k3_delta', '')
            km4 = r.get('kmeans_k4_delta', '')
            
            def fmt(v):
                if v is None or v == '':
                    return '    -   '
                return f"{v:>+8.4f}"
            
            print(f"{r['city']:<22s} {ridge:>10.4f} {fmt(spread)} {fmt(season)} {fmt(temp_r)} {fmt(disc)} {fmt(km3)} {fmt(km4)}")
        
        # ─── Win count summary ──────────────────────────────────────────
        print(f"\n{'=' * 78}")
        print(f"  WIN COUNTS (methods that beat static Ridge per city)")
        print(f"{'=' * 78}")
        
        method_names = ["spread_regime", "season_regime", "temp_regime", "disc_regime", "kmeans_k3", "kmeans_k4"]
        method_labels = ["Spread", "Season", "TempReg", "DiscReg", "KM3", "KM4"]
        
        # Count wins (delta > 0.01) and losses (delta < -0.01)
        from collections import Counter
        wins = Counter()
        losses = Counter()
        totals = Counter()
        
        for r in results:
            for meth in method_names:
                delta = r.get(f"{meth}_delta")
                n = r.get(f"{meth}_n", 0) if meth in ["spread_regime", "season_regime", "temp_regime", "disc_regime"] else r.get("n_test", 0)
                if delta is not None and n >= 10:
                    totals[meth] += 1
                    if delta > 0.01:
                        wins[meth] += 1
                    elif delta < -0.01:
                        losses[meth] += 1
        
        print(f"{'Method':<20s} {'Wins':>6s} {'Losses':>8s} {'Total':>6s} {'Win%':>6s}")
        print("-" * 48)
        for m, l in zip(method_names, method_labels):
            w = wins.get(m, 0)
            ls = losses.get(m, 0)
            t = totals.get(m, 0)
            wp = w / t * 100 if t > 0 else 0
            print(f"{l:<20s} {w:>6d} {ls:>8d} {t:>6d} {wp:>5.0f}%")
        
    print("\nDone.")


if __name__ == "__main__":
    main()
