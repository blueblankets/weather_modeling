"""
KSFO Focused Ensemble Improvement
==================================
KSFO showed the most promise in the expanded features experiment:
- Expanded only features MAE = 1.839F (vs market 1.763F, gap +0.076F)
- Original SAFE+ECMWF MAE = 2.077F (gap +0.314F)
- Improvement: -0.238F from marine layer + nonlinear + trend features

This script does a more careful time-split evaluation for KSFO with
the original gate-test methodology (last 180 days OOS), and tests
various marine-layer-specific feature combinations.

Hypothesis: KSFO's summer stratus/marine layer is poorly captured
by all NWP models. Adding a marine-layer proxy (model disagreement
signature at cool temps) should calibrate this bias.
"""
import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import RidgeCV
from sklearn.metrics import mean_absolute_error
from sklearn.preprocessing import StandardScaler

warnings.filterwarnings("ignore")
np.random.seed(42)

ROOT = Path(r"E:\Projects\kalshi_weather_agent_loops")
TRAINING = ROOT / "strategies" / "weather_modeling" / "engineered_features_training.csv"
ECMWF_DIR = ROOT / "data" / "external" / "ecmwf_archive"
ACIS_DIR = ROOT / "data" / "external"

station = "KSFO"

# Load data
df = pd.read_csv(TRAINING)
df = df[df["station"] == station].copy()
df["date"] = pd.to_datetime(df["date"])

# Load ACIS for precipitation
acis = pd.read_csv(ACIS_DIR / f"acis_{station}_daily.csv")
acis["date"] = pd.to_datetime(acis["date"])
df = df.merge(acis[["date", "pcpn", "mint"]], on="date", how="left")

# Load ECMWF
ecmwf = pd.read_csv(ECMWF_DIR / f"{station}_ecmwf.csv")
ecmwf["date"] = pd.to_datetime(ecmwf["date"])
if "temp_ecmwf_ifs025" in ecmwf.columns:
    ecmwf["temp_ecmwf_f"] = ecmwf["temp_ecmwf_ifs025"] * 9.0 / 5.0 + 32.0
df = df.merge(ecmwf[["date", "temp_ecmwf_f"]], on="date", how="left")

print(f"KSFO data: {len(df)} rows from {df['date'].min()} to {df['date'].max()}")

# Split: last 180 days OOS (matching original gate-test methodology)
df = df.sort_values("date").reset_index(drop=True)
test_days = 180
train = df.iloc[:-test_days].copy()
test = df.iloc[-test_days:].copy()

actual = "actual_temp"
base_model_cols = ["temp_gfs_seamless_f", "temp_icon_global_f", "temp_gem_global_f", "temp_ecmwf_f"]

def make_features(df_in, extra_only=False):
    """Build feature sets for KSFO, with marine layer specialization."""
    feats = {}

    # Base model temps
    for c in base_model_cols:
        if c in df_in.columns:
            feats[c] = df_in[c]

    if extra_only:
        feats = {}

    # Model disagreement
    feats["model_spread"] = df_in["model_spread"]
    feats["model_std"] = df_in["model_std"]
    feats["model_range"] = df_in["model_range"]

    # Model diffs
    feats["gfs_icon_diff"] = df_in["gfs_icon_diff"]
    feats["gfs_gem_diff"] = df_in["gfs_gem_diff"]
    feats["icon_gem_diff"] = df_in["icon_gem_diff"]

    # Calendar
    feats["month"] = df_in["month"]
    feats["day_of_year"] = df_in["day_of_year"]

    # Seasonal cycle
    doy_rad = df_in["day_of_year"] * 2 * np.pi / 365.25
    feats["doy_sin"] = np.sin(doy_rad)
    feats["doy_cos"] = np.cos(doy_rad)

    # Nonlinear model terms
    feats["gfs_sq"] = df_in["temp_gfs_seamless_f"] ** 2
    feats["model_spread_sq"] = df_in["model_spread"] ** 2

    # --- KSFO-specific marine layer features ---

    # Marine layer indicator: models tend to overpredict temps
    # when there's a shallow marine layer (stratus/fog).
    # Signature: all models agree (low spread) at moderate temps (55-70F)
    feats["marine_present"] = (
        (df_in["model_spread"] < 3.0) & (df_in["temp_gfs_seamless_f"] < 72)
    ).astype(float)

    # Marine layer severity: when present, how much colder should it be?
    feats["marine_severity"] = feats["marine_present"] * (
        70 - df_in["temp_gfs_seamless_f"]
    ).clip(lower=0)

    # GFS warm bias in marine layer conditions
    feats["marine_gfs_bias"] = feats["marine_present"] * df_in["temp_gfs_seamless_f"]

    # Precipitation as proxy for marine layer depth
    if "pcpn" in df_in.columns:
        feats["pcpn_yes"] = (df_in["pcpn"] > 0.01).astype(float)
        feats["pcpn_amount"] = df_in["pcpn"].fillna(0)

    # Lagged error features
    for lag in [1, 2, 3]:
        c = f"gfs_error_lag{lag}"
        if c in df_in.columns:
            feats[c] = df_in[c]

    # Rolling bias
    for c in ["gfs_bias_3d", "gfs_bias_7d"]:
        if c in df_in.columns:
            feats[c] = df_in[c]

    # Trend
    if "temp_trend_3d" in df_in.columns:
        feats["temp_trend_3d"] = df_in["temp_trend_3d"]

    # Month × model temp interaction
    feats["month_gfs"] = df_in["month"] * df_in["temp_gfs_seamless_f"]

    return pd.DataFrame(feats, index=df_in.index)

# Build feature sets
feature_sets = []

# 1. Baseline: raw 4-model
feature_sets.append(("Raw 4-model", base_model_cols))

# 2. SAFE + ECMWF (current production)
safe_cols = base_model_cols + [
    "model_spread", "model_std", "model_range",
    "gfs_icon_diff", "gfs_gem_diff", "icon_gem_diff",
    "month", "day_of_year"
]
feature_sets.append(("SAFE+ECMWF", safe_cols))

# 3. Marine-focused: base + marine features + bias
marine_feats = ["model_spread", "model_std", "month", "day_of_year",
                "doy_sin", "doy_cos", "gfs_sq", "model_spread_sq",
                "marine_present", "marine_severity", "marine_gfs_bias",
                "pcpn_yes", "pcpn_amount",
                "gfs_error_lag1", "gfs_bias_3d", "gfs_bias_7d",
                "temp_trend_3d", "month_gfs"]

# Merge marine features into train/test
train_feats = make_features(train)
test_feats = make_features(test)

for c in train_feats.columns:
    train[c] = train_feats[c].values
    test[c] = test_feats[c].values

# 4. Marine-focused version (without base model temps)
marine_only = [c for c in marine_feats if c in train.columns]
feature_sets.append(("Marine only", marine_only))

# 5. Marine + model temps
marine_with_models = base_model_cols + marine_only
feature_sets.append(("Marine+Models", marine_with_models))

# 6. All features
all_feats = base_model_cols + [c for c in train_feats.columns if c not in base_model_cols]
feature_sets.append(("All features", all_feats))

print()
print(f"{'Feature Set':<25s} {'Train MAE':>10s} {'Test MAE':>10s} {'Alpha':>7s} {'N':>4s}")
print("-" * 65)

results = []
for fname, cols in feature_sets:
    cols_avail = [c for c in cols if c in train.columns]
    if len(cols_avail) < 2:
        continue

    # Drop NaN
    Xtr = train[cols_avail + [actual]].dropna()
    Xte = test[cols_avail + [actual]].dropna()

    if len(Xte) < 30:
        print(f"{fname:<25s} {'insufficient test data':>20s}")
        continue

    y_tr = Xtr[actual].values
    X_tr = Xtr[cols_avail].values
    y_te = Xte[actual].values
    X_te = Xte[cols_avail].values

    scaler = StandardScaler()
    X_tr_s = scaler.fit_transform(X_tr)
    X_te_s = scaler.transform(X_te)

    rcv = RidgeCV(alphas=[0.1, 1, 10, 50, 100, 200, 500], cv=5)
    rcv.fit(X_tr_s, y_tr)

    tr_pred = rcv.predict(X_tr_s)
    te_pred = rcv.predict(X_te_s)

    tr_mae = mean_absolute_error(y_tr, tr_pred)
    te_mae = mean_absolute_error(y_te, te_pred)

    results.append((fname, te_mae, rcv.alpha_, len(cols_avail)))
    print(f"{fname:<25s} {tr_mae:>8.3f}F  {te_mae:>8.3f}F  {rcv.alpha_:>5.0f}  {len(cols_avail):>3d}")

# Print best by test MAE
results.sort(key=lambda x: x[1])
print()
print(f"Best: {results[0][0]} — Test MAE={results[0][1]:.3f}F, alpha={results[0][2]:.0f}, features={results[0][3]}")
print(f"Market MAE (from gate test): 1.763F")
print(f"Gap: {results[0][1] - 1.763:+.3f}F")
print()

# Coefficient analysis for the best model
best_name = results[0][0]
best_cols = [c for c, _ in feature_sets if c == best_name][0] if not any(c == best_name for c, _ in feature_sets) else None

# Find the actual cols used
for fname, cols in feature_sets:
    if fname == best_name:
        best_cols = [c for c in cols if c in train.columns]
        break

if best_cols:
    # Retrain best model on full data to examine coefficients
    Xtr = train[best_cols + [actual]].dropna()
    Xte = test[best_cols + [actual]].dropna()
    y_tr_full = Xtr[actual].values
    X_tr_full = Xtr[best_cols].values
    y_te_full = Xte[actual].values
    X_te_full = Xte[best_cols].values

    from sklearn.linear_model import Ridge
    scaler = StandardScaler()
    X_s = scaler.fit_transform(X_tr_full)
    ridge = Ridge(alpha=results[0][2])
    ridge.fit(X_s, y_tr_full)

    coefs = list(zip(best_cols, ridge.coef_))
    coefs.sort(key=lambda x: abs(x[1]), reverse=True)

    print("Top 10 coefficients (best model):")
    for feat, coef in coefs[:10]:
        print(f"  {feat:<30s} {coef:>+8.4f}")
    print(f"  {'intercept':<30s} {ridge.intercept_:>+8.4f}")
