"""
train_model.py
==============
Phase 4: Train Ridge Regression model to predict delta_mu from
physically-motivated Tier C features.

Uses TimeSeriesSplit CV on 2025 data, one-shot holdout eval on 2026.
"""

import pandas as pd
import numpy as np
from pathlib import Path
from sklearn.linear_model import RidgeCV, LassoCV
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import TimeSeriesSplit
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.metrics import mean_absolute_error, r2_score
import warnings
warnings.filterwarnings("ignore")

DATA = Path(__file__).parent.parent / "data" / "processed"

FEATURES = [
    "days_since_rain",
    "rain_3d_total",
    "sst_anomaly",
    "lts_anomaly",
    "eddy_flag",
    "model_spread_24h",
]

TARGET = "delta_mu"
TRAIN_END = "2025-12-31"
HOLDOUT_START = "2026-01-01"


def load_data():
    df = pd.read_csv(DATA / "ml_dataset.csv")
    df = df.dropna(subset=[TARGET])  # must have delta_mu
    df = df.sort_values("event_date").reset_index(drop=True)
    return df


def split_data(df):
    train = df[df["event_date"] <= TRAIN_END].copy()
    holdout = df[df["event_date"] >= HOLDOUT_START].copy()
    return train, holdout


def train_and_evaluate():
    print("="*60)
    print("Ridge Regression: Predicting delta_mu")
    print("="*60)

    df = load_data()
    train, holdout = split_data(df)

    print(f"\nTrain:   {len(train)} rows ({train['event_date'].min()} to {train['event_date'].max()})")
    print(f"Holdout: {len(holdout)} rows ({holdout['event_date'].min()} to {holdout['event_date'].max()})")

    X_train = train[FEATURES].values
    y_train = train[TARGET].values
    X_holdout = holdout[FEATURES].values
    y_holdout = holdout[TARGET].values

    # â”€â”€ Step 1: Imputation (fit on train only) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    imputer = SimpleImputer(strategy="median")
    X_train_imp = imputer.fit_transform(X_train)
    X_holdout_imp = imputer.transform(X_holdout)

    print(f"\nImputed values (training medians used for holdout):")
    for i, feat in enumerate(FEATURES):
        n_imp_train = np.isnan(X_train[:, i]).sum()
        n_imp_hold = np.isnan(X_holdout[:, i]).sum()
        if n_imp_train > 0 or n_imp_hold > 0:
            print(f"  {feat}: train={n_imp_train} imputed, holdout={n_imp_hold} imputed "
                  f"(median={imputer.statistics_[i]:.3f})")

    # â”€â”€ Step 2: Scaling (fit on train only) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    scaler = StandardScaler()
    X_train_sc = scaler.fit_transform(X_train_imp)
    X_holdout_sc = scaler.transform(X_holdout_imp)

    # â”€â”€ Step 3: Time-series cross-validation â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    tscv = TimeSeriesSplit(n_splits=5, gap=7)
    alphas = [0.001, 0.01, 0.1, 1, 10, 100, 1000]

    ridge = RidgeCV(alphas=alphas, cv=tscv, scoring="neg_mean_absolute_error")
    ridge.fit(X_train_sc, y_train)

    print(f"\nSelected Ridge alpha: {ridge.alpha_}")

    # â”€â”€ Step 4: Cross-validation fold-by-fold â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    print("\n--- Cross-Validation Results ---")
    fold_maes = []
    fold_baselines = []
    for fold_i, (tr_idx, val_idx) in enumerate(tscv.split(X_train_sc)):
        from sklearn.linear_model import Ridge
        fold_model = Ridge(alpha=ridge.alpha_)
        fold_model.fit(X_train_sc[tr_idx], y_train[tr_idx])
        preds = fold_model.predict(X_train_sc[val_idx])

        mae = mean_absolute_error(y_train[val_idx], preds)
        baseline_mae = np.abs(y_train[val_idx]).mean()
        improve = (1 - mae / baseline_mae) * 100 if baseline_mae > 0 else 0
        direction = (np.sign(preds) == np.sign(y_train[val_idx])).mean()

        fold_maes.append(mae)
        fold_baselines.append(baseline_mae)

        dates = train.iloc[val_idx]
        print(f"  Fold {fold_i+1}: MAE={mae:.3f}F  Baseline={baseline_mae:.3f}F  "
              f"Improve={improve:+.1f}%  DirAcc={direction*100:.1f}%  "
              f"({dates['event_date'].iloc[0]} to {dates['event_date'].iloc[-1]})")

    mean_mae = np.mean(fold_maes)
    mean_base = np.mean(fold_baselines)
    print(f"\n  Mean CV MAE:      {mean_mae:.3f}F")
    print(f"  Mean Baseline:    {mean_base:.3f}F")
    print(f"  Mean Improvement: {(1 - mean_mae/mean_base)*100:+.1f}%")

    # â”€â”€ Step 5: Coefficient inspection â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    print("\n--- Standardized Coefficients ---")
    print("  (Impact on delta_mu per 1 std-dev change in feature)")
    
    coef_df = pd.DataFrame({
        "feature": FEATURES,
        "coefficient": ridge.coef_,
        "abs_coeff": np.abs(ridge.coef_),
    }).sort_values("abs_coeff", ascending=False)

    for _, row in coef_df.iterrows():
        sign = "+" if row["coefficient"] > 0 else "-"
        print(f"  {row['feature']:25s}: {sign}{abs(row['coefficient']):.4f}F")

    print(f"\n  Intercept: {ridge.intercept_:+.4f}F")

    # Physical plausibility check
    print("\n--- Physical Plausibility ---")
    coef_dict = dict(zip(FEATURES, ridge.coef_))
    checks = [
        ("days_since_rain", "negative", "recent rain -> cold bias (LSM too wet)"),
        ("sst_anomaly", "positive", "warm ocean -> model underestimates temp"),
        ("eddy_flag", "negative", "eddy -> marine layer -> model warm bias"),
        ("model_spread_24h", None, "ambiguous sign expected"),
    ]
    for feat, expected_sign, reason in checks:
        if feat in coef_dict:
            actual = "positive" if coef_dict[feat] > 0 else "negative"
            match = "MATCH" if expected_sign is None or actual == expected_sign else "MISMATCH"
            print(f"  {feat:25s}: {actual:8s} ({match}) - {reason}")

    # â”€â”€ Step 6: HOLDOUT (one shot, final evaluation) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    print("\n" + "="*60)
    print("OUT-OF-SAMPLE HOLDOUT EVALUATION (2026)")
    print("="*60)

    holdout_preds = ridge.predict(X_holdout_sc)
    holdout_mae = mean_absolute_error(y_holdout, holdout_preds)
    holdout_baseline = np.abs(y_holdout).mean()
    holdout_r2 = r2_score(y_holdout, holdout_preds)
    holdout_direction = (np.sign(holdout_preds) == np.sign(y_holdout)).mean()

    print(f"\n  Holdout MAE:         {holdout_mae:.3f}F")
    print(f"  Baseline MAE:        {holdout_baseline:.3f}F")
    print(f"  Improvement:         {(1 - holdout_mae/holdout_baseline)*100:+.1f}%")
    print(f"  R-squared:           {holdout_r2:.4f}")
    print(f"  Direction Accuracy:  {holdout_direction*100:.1f}% (random=50%)")

    # Interpretation
    if holdout_mae < holdout_baseline * 0.95:
        print("\n  RESULT: Model shows genuine out-of-sample improvement (>5%)")
    elif holdout_mae < holdout_baseline:
        print("\n  RESULT: Marginal improvement â€” signal may exist but is weak")
    else:
        print("\n  RESULT: No improvement over baseline â€” features do not predict delta_mu")

    # â”€â”€ Step 7: Lasso for feature selection â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    print("\n" + "="*60)
    print("LASSO FEATURE SELECTION (for comparison)")
    print("="*60)

    lasso = LassoCV(alphas=np.logspace(-4, 2, 50), cv=tscv, max_iter=10000)
    lasso.fit(X_train_sc, y_train)

    print(f"\nSelected Lasso alpha: {lasso.alpha_:.6f}")
    print("\nLasso coefficients (0 = feature dropped):")
    for feat, coef in zip(FEATURES, lasso.coef_):
        status = "KEPT" if abs(coef) > 0.001 else "DROPPED"
        print(f"  {feat:25s}: {coef:+.4f}  [{status}]")

    lasso_preds = lasso.predict(X_holdout_sc)
    lasso_mae = mean_absolute_error(y_holdout, lasso_preds)
    print(f"\nLasso holdout MAE: {lasso_mae:.3f}F (vs Ridge: {holdout_mae:.3f}F)")

    # â”€â”€ Summary â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    print("\n" + "="*60)
    print("SUMMARY")
    print("="*60)
    print(f"\n  Training samples:        {len(train)}")
    print(f"  Features:                {len(FEATURES)}")
    print(f"  Samples/feature:         {len(train)/len(FEATURES):.0f}")
    print(f"  Ridge CV MAE:            {mean_mae:.3f}F")
    print(f"  Ridge Holdout MAE:       {holdout_mae:.3f}F")
    print(f"  Baseline (naive) MAE:    {holdout_baseline:.3f}F")
    print(f"  Holdout Direction Acc:   {holdout_direction*100:.1f}%")


if __name__ == "__main__":
    train_and_evaluate()



