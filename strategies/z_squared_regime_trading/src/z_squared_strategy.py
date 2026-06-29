"""
z_squared_strategy.py
=====================
Trade based on whether the market was overconfident or underconfident.

z^2 = (delta_mu / sigma_k)^2
- z^2 > 1: Market was overconfident (actual more extreme than implied)
- z^2 < 1: Market was underconfident (actual closer to mean than implied)

Since we know z^2 AFTER the fact, this is NOT a predictive strategy.
BUT: if z^2 is predictable using features available at T-24h (model spread,
marine layer, eddy, etc.), we can condition trades on predicted z^2.

This tests whether the features that predict z^2 can be used to 
dynamically choose between 'buy wings' (z^2>1) and 'sell wings' (z^2<1).
"""
import pandas as pd
import numpy as np
from pathlib import Path
from scipy import stats
from sklearn.linear_model import RidgeCV, LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import TimeSeriesSplit
from sklearn.impute import SimpleImputer

ROOT = Path(__file__).parent.parent.parent.parent
DATA = ROOT / "strategies" / "weather_model_error_lax_t24h" / "data" / "processed"
STRAT = ROOT / "strategies" / "z_squared_regime_trading"

ml = pd.read_csv(DATA / "ml_dataset.csv")
ml['event_date'] = pd.to_datetime(ml['event_date'])
ml = ml.sort_values('event_date').reset_index(drop=True)
ml = ml.dropna(subset=['z_squared', 'sigma_k', 'delta_mu']).copy()

def maker_fee(price):
    return 0.25 * 0.07 * price * (1 - price)

print("=" * 70)
print("Z^2 REGIME TRADING")
print("=" * 70)

# ============================================================
# 1. Can we predict z^2 > 1?
# ============================================================
print("\n1. PREDICTING OVERCONFIDENCE (z^2 > 1)")
print("-" * 50)

overconfident = (ml['z_squared'] > 1).mean()
print(f"  Fraction of days with z^2 > 1: {overconfident:.1%} ({ (ml['z_squared'] > 1).sum()}/{len(ml)})")

# Features available at T-24h
features = ['model_spread_24h', 'sigma_k', 'days_since_rain', 'sst_anomaly', 
            'lts_anomaly', 'eddy_flag', 'rain_3d_total', 'marine_layer_evening']

train = ml[ml['event_date'] < '2026-01-01'].copy()
holdout = ml[ml['event_date'] >= '2026-01-01'].copy()

X_train = train[features].values
y_train = (train['z_squared'] > 1).astype(int).values
X_hold = holdout[features].values
y_hold = (holdout['z_squared'] > 1).astype(int).values

# Impute + scale
imp = SimpleImputer(strategy='median')
X_train_imp = imp.fit_transform(X_train)
X_hold_imp = imp.transform(X_hold)
scaler = StandardScaler()
X_train_sc = scaler.fit_transform(X_train_imp)
X_hold_sc = scaler.transform(X_hold_imp)

# Logistic regression with time-series CV
tscv = TimeSeriesSplit(n_splits=5)
logreg = LogisticRegression(C=1.0, penalty='l2', max_iter=1000)

# Cross-validated
cv_scores = []
for tr_idx, val_idx in tscv.split(X_train_sc):
    logreg.fit(X_train_sc[tr_idx], y_train[tr_idx])
    score = logreg.score(X_train_sc[val_idx], y_train[val_idx])
    baseline = max(y_train[val_idx].mean(), 1 - y_train[val_idx].mean())
    cv_scores.append((score, baseline))

mean_cv = np.mean([s for s, _ in cv_scores])
mean_base = np.mean([b for _, b in cv_scores])
print(f"  CV accuracy: {mean_cv:.1%} (baseline: {mean_base:.1%})")

# Holdout
logreg.fit(X_train_sc, y_train)
hold_score = logreg.score(X_hold_sc, y_hold)
hold_base = max(y_hold.mean(), 1 - y_hold.mean())
print(f"  Holdout accuracy: {hold_score:.1%} (baseline: {hold_base:.1%})")

# Feature importance
coef_df = pd.DataFrame({'feature': features, 'coef': logreg.coef_[0]}).sort_values('coef', key=abs, ascending=False)
print(f"\n  Feature importance:")
for _, r in coef_df.iterrows():
    print(f"    {r['feature']:25s}: {r['coef']:+.4f}")

# Predict probabilities on all data
ml['pred_overconf'] = logreg.predict_proba(scaler.transform(imp.transform(ml[features].values)))[:, 1]

# ============================================================
# 2. Strategy: Trade based on predicted regime
# ============================================================
print("\n\n2. REGIME-BASED STRATEGY")
print("-" * 50)

# Load bracket data
raw = ROOT / "strategies" / "weather_model_error_lax_t24h" / "data" / "raw"
df1 = pd.read_csv(raw / "kalshi_lax_t24h_prices.csv")
df2 = pd.read_csv(raw / "kalshi_lax_t24h_prices_2026.csv")
df = pd.concat([df1, df2], ignore_index=True)

for idx, row in df.iterrows():
    if pd.isna(row['strike_type']) and pd.notna(row['bracket_ticker']):
        bt = str(row['bracket_ticker'])
        if '-B' in bt:
            num = float(bt.split('-B')[-1])
            df.at[idx, 'strike_type'] = 'between'
            df.at[idx, 'floor_strike'] = int(np.floor(num))
            df.at[idx, 'cap_strike'] = int(np.floor(num)) + 1
        elif '-T' in bt:
            num = float(bt.split('-T')[-1])
            if pd.notna(row['result']) and pd.notna(row['actual_temp']):
                if row['actual_temp'] >= num:
                    df.at[idx, 'strike_type'] = 'greater'
                    df.at[idx, 'floor_strike'] = num
                else:
                    df.at[idx, 'strike_type'] = 'less'
                    df.at[idx, 'cap_strike'] = num

valid = df.dropna(subset=['t24h_midpoint', 'result', 'actual_temp']).copy()
valid['kalshi_won'] = (valid['result'] == 'yes').astype(int)
valid['event_date'] = pd.to_datetime(valid['event_date'])
valid['t24h_yes_bid'] = pd.to_numeric(valid['t24h_yes_bid'], errors='coerce')
valid['t24h_yes_ask'] = pd.to_numeric(valid['t24h_yes_ask'], errors='coerce')
valid = valid.merge(ml[['event_date', 'pred_overconf', 'z_squared', 'sigma_k']], on='event_date', how='left')

def rank_brackets(group):
    group = group.sort_values('t24h_midpoint', ascending=False)
    group['rank'] = range(1, len(group) + 1)
    return group

valid = valid.groupby('event_date', group_keys=False).apply(rank_brackets)

# Strategy: 
# If predicted overconfident (z^2 > 1 expected): BUY wings (market sigma too narrow)
# If predicted underconfident (z^2 < 1 expected): SELL wings (market sigma too wide)
# 
# Predicted overconfident: buy ranks 3+ (tails), sell rank 1 (center)
# Predicted underconfident: buy rank 1 (center), sell ranks 3+ (tails)

for regime_name, conf_mask, buy_r, sell_r in [
    ("Predicted overconfident", valid['pred_overconf'] > 0.5, 3, 1),
    ("Predicted underconfident", valid['pred_overconf'] <= 0.5, 1, 3),
]:
    sub = valid[conf_mask].copy()
    
    buy = sub[sub['rank'] == buy_r].copy()
    sell = sub[sub['rank'] >= sell_r].copy() if sell_r < 9 else pd.DataFrame()
    
    if len(buy) > 0:
        buy['net'] = buy.apply(lambda r: (1 - r['t24h_yes_ask']) if r['kalshi_won'] == 1 else -r['t24h_yes_ask'], axis=1) - buy['t24h_yes_ask'].apply(maker_fee)
    if len(sell) > 0:
        sell['net'] = sell.apply(lambda r: r['t24h_yes_bid'] if r['kalshi_won'] == 0 else -(1 - r['t24h_yes_bid']), axis=1) - sell['t24h_yes_bid'].apply(maker_fee)
    
    parts = []
    if len(buy) > 0: parts.append(buy['net'])
    if len(sell) > 0: parts.append(sell['net'])
    
    if parts:
        combined = pd.concat(parts)
        total = combined.sum()
        mean_n = combined.mean()
        sh = mean_n / combined.std() * np.sqrt(365) if combined.std() > 0 else 0
        t, p = stats.ttest_1samp(combined, 0)
        print(f"  {regime_name:30s}: N={len(combined):4d}  Net=${total*100:+8.2f}  Sharpe={sh:+.2f}  p={p:.4f}")

# ============================================================
# 3. Compare: simple volatility trade vs z^2-informed
# ============================================================
print("\n\n3. COMPARISON: Simple vol trade vs z^2-informed")
print("-" * 50)

# Simple vol trade unconditional
sub_all = valid.copy()
buy_a = sub_all[sub_all['rank'] == 1].copy()
sell_a = sub_all[sub_all['rank'] >= 3].copy()
buy_a['net'] = buy_a.apply(lambda r: (1 - r['t24h_yes_ask']) if r['kalshi_won'] == 1 else -r['t24h_yes_ask'], axis=1) - buy_a['t24h_yes_ask'].apply(maker_fee)
sell_a['net'] = sell_a.apply(lambda r: r['t24h_yes_bid'] if r['kalshi_won'] == 0 else -(1 - r['t24h_yes_bid']), axis=1) - sell_a['t24h_yes_bid'].apply(maker_fee)
combined_a = pd.concat([buy_a['net'], sell_a['net']])
total_a = combined_a.sum()
sh_a = combined_a.mean() / combined_a.std() * np.sqrt(365) if combined_a.std() > 0 else 0
t_a, p_a = stats.ttest_1samp(combined_a, 0)
print(f"  Simple vol trade (unconditional): N={len(combined_a):4d}  Net=${total_a*100:+8.2f}  Sharpe={sh_a:+.2f}  p={p_a:.4f}")

# Train/holdout for the z^2-informed strategy
print(f"\n  Train/Holdout for z^2-informed strategy:")
for period_name, mask in [
    ("2025 (Train)", valid['event_date'] < '2026-01-01'),
    ("2026 (Holdout)", valid['event_date'] >= '2026-01-01'),
]:
    period = valid[mask].copy()
    
    conf_high = period[period['pred_overconf'] > 0.5]
    conf_low = period[period['pred_overconf'] <= 0.5]
    
    # Buy tails when overconfident predicted
    buy_tails = conf_high[conf_high['rank'] >= 3].copy()
    # Sell tails (buy center) when underconfident predicted
    buy_center = conf_low[conf_low['rank'] == 1].copy()
    sell_tails = conf_low[conf_low['rank'] >= 3].copy()
    
    all_trades = []
    if len(buy_tails) > 0:
        bt = buy_tails.copy()
        bt['net'] = bt.apply(lambda r: (1 - r['t24h_yes_ask']) if r['kalshi_won'] == 1 else -r['t24h_yes_ask'], axis=1) - bt['t24h_yes_ask'].apply(maker_fee)
        all_trades.append(bt['net'])
    if len(buy_center) > 0:
        bc = buy_center.copy()
        bc['net'] = bc.apply(lambda r: (1 - r['t24h_yes_ask']) if r['kalshi_won'] == 1 else -r['t24h_yes_ask'], axis=1) - bc['t24h_yes_ask'].apply(maker_fee)
        all_trades.append(bc['net'])
    if len(sell_tails) > 0:
        st = sell_tails.copy()
        st['net'] = st.apply(lambda r: r['t24h_yes_bid'] if r['kalshi_won'] == 0 else -(1 - r['t24h_yes_bid']), axis=1) - st['t24h_yes_bid'].apply(maker_fee)
        all_trades.append(st['net'])
    
    if all_trades:
        combined_p = pd.concat(all_trades)
        total_p = combined_p.sum()
        sh_p = combined_p.mean() / combined_p.std() * np.sqrt(365) if combined_p.std() > 0 else 0
        t_p, p_p = stats.ttest_1samp(combined_p, 0)
        print(f"    {period_name:20s}: N={len(combined_p):4d}  Net=${total_p*100:+8.2f}  Sharpe={sh_p:+.2f}  p={p_p:.4f}")
