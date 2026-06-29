"""
confidence_analysis.py
======================
Test whether Tier C features predict z^2 (market confidence calibration).

z^2 = (actual - mu_k)^2 / sigma_k^2

If z^2 = 1.0: market confidence is correctly calibrated
If z^2 > 1.0: market is OVERCONFIDENT (sigma_k too small, tails underpriced)
If z^2 < 1.0: market is UNDERCONFIDENT (sigma_k too large, tails overpriced)

Key question: Do any Tier C features predict WHEN z^2 deviates from 1?
"""

import pandas as pd
import numpy as np
from pathlib import Path
from scipy import stats
from sklearn.linear_model import RidgeCV
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import TimeSeriesSplit
from sklearn.impute import SimpleImputer

DATA = Path(__file__).parent.parent / "data" / "processed"

FEATURES = [
    "days_since_rain",
    "rain_3d_total",
    "sst_anomaly",
    "lts_anomaly",
    "eddy_flag",
    "model_spread_24h",
]

# ============================================================
# Load data
# ============================================================
df = pd.read_csv(DATA / "ml_dataset.csv")
df = df.dropna(subset=["delta_mu", "sigma_k"]).copy()
df = df.sort_values("event_date").reset_index(drop=True)
df["z_squared"] = (df["delta_mu"] / df["sigma_k"]) ** 2
df["abs_error"] = df["delta_mu"].abs()

print("=" * 70)
print("CONFIDENCE CALIBRATION ANALYSIS")
print("=" * 70)
print(f"\nTotal events: {len(df)}")
print(f"Overall z^2 mean:  {df['z_squared'].mean():.4f}  (null = 1.000)")
print(f"Overall z^2 median:{df['z_squared'].median():.4f}")
print(f"Overall |error|:   {df['abs_error'].mean():.3f}F")
print(f"Overall sigma_k:   {df['sigma_k'].mean():.3f}F")

# ============================================================
# STEP 1: Regime split â€” z^2 by feature regime
# ============================================================
print("\n" + "=" * 70)
print("STEP 1: REGIME SPLIT â€” z^2 by Feature Regime")
print("=" * 70)
print("\nFor each feature, split into HIGH/LOW regime and compare z^2.")
print("If z^2 differs significantly, the market's confidence is wrong in that regime.\n")

splits = [
    ("days_since_rain", "<=", 2, "Just rained (0-2 days)", "> 2 days since rain"),
    ("rain_3d_total", ">", 0.1, "Rained recently (>0.1in)", "Dry spell"),
    ("sst_anomaly", ">", 2.0, "SST warm anomaly (>2F)", "SST normal/cold"),
    ("lts_anomaly", ">", 3.0, "Weak inversion (anomaly>3K)", "Normal/strong inversion"),
    ("eddy_flag", "==", 1, "Catalina Eddy active", "No eddy"),
    ("model_spread_24h", ">", 5.0, "High model spread (>5F)", "Low spread (<5F)"),
]

print(f"{'Feature':<22} {'Regime A':>25} {'Regime B':>25} {'Diff':>8} {'p-val':>8} {'Signal':>10}")
print("-" * 105)

significant_features = []

for feat, op, threshold, label_a, label_b in splits:
    col = df[feat].dropna()
    if len(col) < 30:
        continue

    if op == "<=":
        mask_a = df[feat] <= threshold
    elif op == ">":
        mask_a = df[feat] > threshold
    elif op == "==":
        mask_a = df[feat] == threshold

    z_a = df.loc[mask_a & df[feat].notna(), "z_squared"]
    z_b = df.loc[~mask_a & df[feat].notna(), "z_squared"]

    if len(z_a) < 10 or len(z_b) < 10:
        continue

    mean_a = z_a.mean()
    mean_b = z_b.mean()
    diff = mean_a - mean_b

    # Mann-Whitney U test (non-parametric, handles skewed z^2 distribution)
    stat, p_val = stats.mannwhitneyu(z_a, z_b, alternative="two-sided")

    sig = ""
    if p_val < 0.01:
        sig = "***"
        significant_features.append(feat)
    elif p_val < 0.05:
        sig = "**"
        significant_features.append(feat)
    elif p_val < 0.10:
        sig = "*"

    print(f"{feat:<22} {label_a:>15} z2={mean_a:.3f} (N={len(z_a):3d})  "
          f"{label_b:>15} z2={mean_b:.3f} (N={len(z_b):3d})  "
          f"{diff:+.3f}   {p_val:.4f}   {sig}")

print("\n*** p<0.01   ** p<0.05   * p<0.10")

# ============================================================
# STEP 2: Finer granularity â€” z^2 by quantile
# ============================================================
print("\n" + "=" * 70)
print("STEP 2: z^2 BY FEATURE QUANTILE")
print("=" * 70)

for feat in FEATURES:
    valid = df.dropna(subset=[feat, "z_squared"])
    if len(valid) < 50:
        continue
    
    # Split into 4 quantiles
    try:
        valid["q"] = pd.qcut(valid[feat], q=4, labels=["Q1(low)", "Q2", "Q3", "Q4(high)"], duplicates="drop")
    except ValueError:
        # Binary or low-cardinality features can't be split into 4 quantiles
        continue
    q_stats = valid.groupby("q", observed=True).agg(
        n=("z_squared", "count"),
        z2_mean=("z_squared", "mean"),
        z2_median=("z_squared", "median"),
        abs_err=("abs_error", "mean"),
        sigma_k=("sigma_k", "mean"),
    )
    
    if len(q_stats) < 3:
        continue
    
    # Correlation between feature value and z^2
    corr = valid[feat].corr(valid["z_squared"])
    
    print(f"\n  {feat} (corr with z^2 = {corr:+.3f}):")
    for q_name, row in q_stats.iterrows():
        bar_len = int(row["z2_mean"] * 20)
        bar = "#" * bar_len
        overunder = "OVER" if row["z2_mean"] > 1.1 else ("UNDER" if row["z2_mean"] < 0.9 else "OK")
        print(f"    {q_name:>12}: z2={row['z2_mean']:.3f}  |err|={row['abs_err']:.2f}F  "
              f"sig_k={row['sigma_k']:.2f}F  (N={int(row['n']):3d})  [{overunder:>5}]  {bar}")

# ============================================================
# STEP 3: Ridge Regression on z^2
# ============================================================
print("\n" + "=" * 70)
print("STEP 3: RIDGE REGRESSION â€” Predicting z^2 from Features")
print("=" * 70)

train = df[df["event_date"] <= "2025-12-31"].copy()
holdout = df[df["event_date"] >= "2026-01-01"].copy()

X_train = train[FEATURES].values
y_train = train["z_squared"].values
X_holdout = holdout[FEATURES].values
y_holdout = holdout["z_squared"].values

imputer = SimpleImputer(strategy="median")
X_train_imp = imputer.fit_transform(X_train)
X_holdout_imp = imputer.transform(X_holdout)

scaler = StandardScaler()
X_train_sc = scaler.fit_transform(X_train_imp)
X_holdout_sc = scaler.transform(X_holdout_imp)

tscv = TimeSeriesSplit(n_splits=5, gap=7)
ridge = RidgeCV(alphas=[0.01, 0.1, 1, 10, 100, 1000], cv=tscv)
ridge.fit(X_train_sc, y_train)

print(f"\nRidge alpha: {ridge.alpha_}")
print(f"Train R^2:   {ridge.score(X_train_sc, y_train):.4f}")

print("\nStandardized Coefficients (impact on z^2 per 1-sigma feature change):")
for feat, coef in sorted(zip(FEATURES, ridge.coef_), key=lambda x: abs(x[1]), reverse=True):
    direction = ""
    if coef > 0.01:
        direction = "  -> market MORE wrong when this is high"
    elif coef < -0.01:
        direction = "  -> market LESS wrong when this is high"
    print(f"  {feat:25s}: {coef:+.4f}{direction}")

# Holdout
holdout_preds = ridge.predict(X_holdout_sc)
baseline_z2 = np.abs(y_holdout - 1).mean()  # baseline: always predict z^2 = 1
model_z2 = np.abs(y_holdout - holdout_preds).mean()
print(f"\nHoldout MAE (predict z^2):")
print(f"  Baseline (predict 1.0):  {baseline_z2:.4f}")
print(f"  Model:                   {model_z2:.4f}")
print(f"  Improvement:             {(1 - model_z2/baseline_z2)*100:+.1f}%")

# ============================================================
# STEP 4: The Money Question â€” When should we bet on tails?
# ============================================================
print("\n" + "=" * 70)
print("STEP 4: ACTIONABLE REGIMES")
print("=" * 70)
print("\nLooking for regimes where z^2 is consistently > 1")
print("(= market overconfident = tail brackets underpriced = BUY tails)\n")

for feat, op, threshold, label_a, label_b in splits:
    if feat not in df.columns:
        continue
    valid = df.dropna(subset=[feat])
    if op == "<=":
        regime = valid[valid[feat] <= threshold]
    elif op == ">":
        regime = valid[valid[feat] > threshold]
    elif op == "==":
        regime = valid[valid[feat] == threshold]
    
    if len(regime) < 10:
        continue
    
    z2 = regime["z_squared"]
    # One-sample t-test: is z^2 significantly different from 1?
    t_stat, p_val = stats.ttest_1samp(z2, 1.0)
    
    if z2.mean() > 1.0:
        action = "BUY TAILS (market overconfident)"
    else:
        action = "SELL TAILS (market underconfident)"
    
    sig_marker = ""
    if p_val < 0.05:
        sig_marker = " ***"
    elif p_val < 0.10:
        sig_marker = " *"
    
    print(f"  {label_a:30s}: z2={z2.mean():.3f}  (N={len(regime):3d})  "
          f"p={p_val:.4f}  {action}{sig_marker}")



