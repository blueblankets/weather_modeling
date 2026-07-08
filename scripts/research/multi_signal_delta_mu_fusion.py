"""
multi_signal_delta_mu_fusion.py
================================
Fuse three independent delta_mu prediction signal families
(error persistence / hourly gap / model-level bias) into a unified
prediction framework and test whether the combined model achieves
tradeable PnL.

Outputs in reports/research/multi_signal_delta_mu_fusion/
"""
import json, sys, math, warnings
from pathlib import Path
from datetime import datetime, timedelta
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

warnings.filterwarnings("ignore")
np.random.seed(42)

ROOT = Path("E:/Projects/kalshi_weather_agent_loops")
HG_PATH = ROOT / "reports" / "research" / "hourly_gap_delta_mu_prediction" / "hourly_gap_features.csv"
PH3_PATH = ROOT / "reports" / "research" / "model_error_decomposition" / "phase3_delta_mu" / "phase3_features.csv"
OUT_DIR = ROOT / "reports" / "research" / "multi_signal_delta_mu_fusion"
OUT_DIR.mkdir(parents=True, exist_ok=True)

ALL_CITIES = sorted([
    "KLAX", "KBOS", "KDCA", "KATL", "KSFO", "KNYC", "KPHL",
    "KHOU", "KPHX", "KMIA", "KDEN", "KSEA", "KORD",
])

# =========================================================================
# 1. Load and Merge Feature Datasets
# =========================================================================

def load_and_merge():
    hg = pd.read_csv(HG_PATH)
    ph3 = pd.read_csv(PH3_PATH)
    
    # Convert Phase3 errors from C to F
    for col in ['err_gfs', 'err_icon', 'err_gem', 'err_ensemble',
                'abs_err_gfs', 'abs_err_icon', 'abs_err_gem', 'abs_err_ensemble',
                'rolling_bias_gfs', 'rolling_bias_icon', 'rolling_bias_gem',
                'rolling_abs_err_gfs', 'rolling_abs_err_icon', 'rolling_abs_err_gem',
                'rolling_mae_gfs', 'rolling_mae_icon', 'rolling_mae_gem',
                'regime_bias_gfs', 'regime_bias_icon', 'regime_bias_gem',
                'bias_leader_mag', 'outlier_model_mag', 'rank_reversal_magnitude']:
        if col in ph3.columns:
            ph3[col] = ph3[col] * 9.0 / 5.0
    
    rename_map = {}
    for c in ph3.columns:
        if c not in ['city', 'date', 'mu_k', 'actual_temp', 'delta_mu', 'station']:
            rename_map[c] = f"ph3_{c}"
    ph3 = ph3.rename(columns=rename_map)
    
    merged = pd.merge(hg, ph3, on=['city', 'date'], how='inner', suffixes=('', '_dup'))
    for c in ['mu_k_dup', 'actual_temp_dup', 'delta_mu_dup', 'station_dup']:
        if c in merged.columns:
            merged = merged.drop(columns=[c])
    
    merged['date_parsed'] = pd.to_datetime(merged['date'])
    merged = merged.sort_values(['city', 'date_parsed']).reset_index(drop=True)
    
    print(f"Merged dataset: {len(merged)} rows, {merged['city'].nunique()} cities")
    print(f"Date range: {merged['date_parsed'].min().date()} to {merged['date_parsed'].max().date()}")
    return merged

# =========================================================================
# 2. Build Error Persistence Features
# =========================================================================

def build_error_persistence_features(df, max_lag=7):
    results = []
    for city in df['city'].unique():
        city_df = df[df['city'] == city].sort_values('date_parsed').copy()
        supplied_cols = ['supplied_gfs_f', 'supplied_icon_f', 'supplied_gem_f', 'supplied_ecmwf_f']
        avail = [c for c in supplied_cols if c in city_df.columns]
        city_df['ens_pred_f'] = city_df[avail].mean(axis=1, skipna=True)
        city_df['ens_error'] = city_df['ens_pred_f'] - city_df['actual_temp']
        
        n = len(city_df)
        if n < max_lag + 30:
            results.append(city_df)
            continue
        
        for lag in range(1, max_lag + 1):
            city_df[f'ens_error_lag{lag}'] = city_df['ens_error'].shift(lag)
        
        for window in [3, 7, 14, 30]:
            city_df[f'rolling_mae_{window}d'] = city_df['ens_error'].abs().rolling(window).mean()
            city_df[f'rolling_bias_{window}d'] = city_df['ens_error'].rolling(window).mean()
        
        city_df['error_sign'] = np.sign(city_df['ens_error'])
        streak, current_streak, current_sign = [], 0, 0
        for s in city_df['error_sign']:
            if np.isnan(s) or not np.isfinite(s):
                streak.append(0); current_streak = 0; current_sign = 0
            elif s == current_sign:
                current_streak += 1; streak.append(current_streak)
            else:
                current_streak = 1; current_sign = s; streak.append(current_streak)
        city_df['error_streak'] = streak
        
        model_cols = ['supplied_gfs_f', 'supplied_icon_f', 'supplied_gem_f', 'supplied_ecmwf_f']
        avail_m = [c for c in model_cols if c in city_df.columns]
        city_df['model_spread'] = city_df[avail_m].std(axis=1, skipna=True)
        city_df['model_range'] = city_df[avail_m].max(axis=1) - city_df[avail_m].min(axis=1)
        
        city_df['month'] = city_df['date_parsed'].dt.month
        city_df['day_of_year'] = city_df['date_parsed'].dt.dayofyear
        city_df['sin_doy'] = np.sin(2 * np.pi * city_df['day_of_year'] / 365.25)
        city_df['cos_doy'] = np.cos(2 * np.pi * city_df['day_of_year'] / 365.25)
        city_df['streak_times_spread'] = city_df['error_streak'] * city_df['model_spread']
        
        results.append(city_df)
    return pd.concat(results, ignore_index=True)

# =========================================================================
# 3. Feature Set Definitions
# =========================================================================

def get_feature_groups():
    set_a = [
        'gfs_hourly_gap', 'icon_hourly_gap', 'ensemble_gap',
        'gfs_hourly_gap_abs', 'icon_hourly_gap_abs',
    ]
    set_b = [
        'ph3_sign_agreement', 'ph3_sign_agreement_strength',
        'ph3_bias_leader_mag', 'ph3_bias_leader_dir',
        'ph3_n_pos_signs', 'ph3_n_neg_signs',
        'ph3_outlier_model_mag', 'ph3_outlier_dir',
        'ph3_rolling_bias_gfs', 'ph3_rolling_bias_icon', 'ph3_rolling_bias_gem',
        'ph3_rolling_mae_gfs', 'ph3_rolling_mae_icon', 'ph3_rolling_mae_gem',
        'ph3_rank_reversal', 'ph3_rank_reversal_magnitude',
    ]
    set_c = [
        'ens_error_lag1', 'ens_error_lag2', 'ens_error_lag3',
        'rolling_mae_3d', 'rolling_mae_7d', 'rolling_mae_14d',
        'rolling_bias_3d', 'rolling_bias_7d', 'rolling_bias_14d',
        'error_streak', 'model_spread', 'model_range',
        'month', 'sin_doy', 'cos_doy', 'streak_times_spread',
    ]
    return {
        'A_HourlyGap': set_a,
        'B_ModelBias': set_b,
        'C_ErrorPersistence': set_c,
        'D_HourlyGap_Bias': set_a + set_b,
        'E_HourlyGap_Error': set_a + set_c,
        'F_Bias_Error': set_b + set_c,
        'G_AllFusion': set_a + set_b + set_c,
    }

# =========================================================================
# 4. Walk-Forward Validation
# =========================================================================

def walk_forward_evaluate(X, y, dates, model_type='ridge',
                          min_train=60, test_window=30, step=30, embargo=7):
    n = len(X)
    results = []
    sort_idx = np.argsort(dates)
    X_sorted = X[sort_idx]; y_sorted = y[sort_idx]; dates_sorted = dates[sort_idx]
    
    fold = 0
    train_end = min_train
    while train_end + test_window <= n:
        fold += 1
        test_start = train_end + embargo
        test_end = min(test_start + test_window, n)
        if test_start >= test_end or test_start <= train_end:
            train_end += step; continue
        
        X_train = X_sorted[:train_end]; y_train = y_sorted[:train_end]
        X_test = X_sorted[test_start:test_end]; y_test = y_sorted[test_start:test_end]
        fold_dates = dates_sorted[test_start:test_end]
        
        if len(X_train) < 30 or len(X_test) < 5:
            train_end += step; continue
        
        scaler = StandardScaler()
        X_train_s = scaler.fit_transform(X_train)
        X_test_s = scaler.transform(X_test)
        
        if model_type == 'ridge':
            best_alpha, best_score = 1.0, -np.inf
            for ac in [0.01, 0.1, 0.5, 1.0, 5.0, 10.0, 50.0, 100.0]:
                ridge = Ridge(alpha=ac)
                split = int(len(X_train_s) * 0.8)
                ridge.fit(X_train_s[:split], y_train[:split])
                score = ridge.score(X_train_s[split:], y_train[split:])
                if score > best_score:
                    best_score = score; best_alpha = ac
            model = Ridge(alpha=best_alpha)
            model.fit(X_train_s, y_train)
            preds = model.predict(X_test_s)
        elif model_type == 'xgb':
            try:
                import xgboost as xgb
                model = xgb.XGBRegressor(n_estimators=200, max_depth=3, learning_rate=0.05,
                    subsample=0.8, colsample_bytree=0.7, reg_alpha=1.0, reg_lambda=1.0,
                    random_state=42, verbosity=0)
                model.fit(X_train_s, y_train)
                preds = model.predict(X_test_s)
            except ImportError:
                model = Ridge(alpha=1.0)
                model.fit(X_train_s, y_train)
                preds = model.predict(X_test_s)
        elif model_type == 'gbm':
            try:
                from sklearn.ensemble import GradientBoostingRegressor
                model = GradientBoostingRegressor(n_estimators=200, max_depth=3, learning_rate=0.05,
                    subsample=0.8, random_state=42)
                model.fit(X_train_s, y_train)
                preds = model.predict(X_test_s)
            except ImportError:
                model = Ridge(alpha=1.0)
                model.fit(X_train_s, y_train)
                preds = model.predict(X_test_s)
        
        for j in range(len(y_test)):
            results.append({
                'fold': fold, 'date': fold_dates[j],
                'actual': float(y_test[j]), 'predicted': float(preds[j]),
                'residual': float(y_test[j] - preds[j]), 'model': model_type,
            })
        train_end += step
    return pd.DataFrame(results) if results else None

def evaluate_city(df_city, feature_cols, target_col='delta_mu'):
    df_c = df_city.dropna(subset=feature_cols + [target_col]).copy()
    if len(df_c) < 60:
        return None
    X = df_c[feature_cols].values
    y = df_c[target_col].values
    dates = df_c['date_parsed'].values.astype('datetime64[D]').astype(np.int64)
    results = {}
    for model_type in ['ridge', 'xgb', 'gbm']:
        rdf = walk_forward_evaluate(X, y, dates, model_type=model_type)
        if rdf is not None and len(rdf) > 5:
            results[model_type] = rdf
    return results if results else None

def compute_metrics(rdf):
    if rdf is None or len(rdf) < 5:
        return {'R2': np.nan, 'DirAcc': np.nan, 'n': 0}
    y_true = rdf['actual'].values
    y_pred = rdf['predicted'].values
    ss_res = np.sum((y_true - y_pred) ** 2)
    ss_tot = np.sum((y_true - y_true.mean()) ** 2)
    r2 = 1 - ss_res / ss_tot if ss_tot > 0 else np.nan
    dir_acc = np.mean(np.sign(y_true) == np.sign(y_pred))
    return {'R2': r2, 'DirAcc': dir_acc, 'n': len(rdf)}

# =========================================================================
# 5. Directional Trading Backtest with Proper Permutation
# =========================================================================

def directional_trading_backtest(df_city, feature_cols, target_col='delta_mu',
                                 threshold=0.5):
    """
    Walk-forward directional backtest using fused XGBoost model.
    - Predict delta_mu at each test fold
    - When |pred_delta| > threshold: take direction
    - Maker fill: trade at midpoint (no spread cost beyond the 0.05 cent fee)
    - PnL per contract = sign(pred) * actual_delta_mu / max_abs_delta  (normalized)
      but simpler: binary win/loss with $0.5 gross per correct guess
    - Also report: mean abs delta_mu for correct vs wrong predictions
    """
    df_c = df_city.dropna(subset=feature_cols + [target_col]).copy()
    if len(df_c) < 60:
        return None
    
    X = df_c[feature_cols].values
    y = df_c[target_col].values
    dates = df_c['date_parsed'].values.astype('datetime64[D]').astype(np.int64)
    
    import xgboost as xgb
    model = xgb.XGBRegressor(n_estimators=200, max_depth=3, learning_rate=0.05,
        subsample=0.8, colsample_bytree=0.7, reg_alpha=1.0, reg_lambda=1.0,
        random_state=42, verbosity=0)
    
    trades = []
    min_train, test_window, step, embargo = 60, 30, 30, 7
    n = len(X)
    sort_idx = np.argsort(dates)
    X_sorted = X[sort_idx]; y_sorted = y[sort_idx]; dates_sorted = dates[sort_idx]
    
    train_end = min_train
    while train_end + test_window <= n:
        test_start = train_end + embargo
        test_end = min(test_start + test_window, n)
        if test_start >= test_end or test_start <= train_end:
            train_end += step; continue
        
        X_train = X_sorted[:train_end]; y_train = y_sorted[:train_end]
        X_test = X_sorted[test_start:test_end]
        
        if len(X_train) < 30:
            train_end += step; continue
        
        scaler = StandardScaler()
        X_train_s = scaler.fit_transform(X_train)
        X_test_s = scaler.transform(X_test)
        model.fit(X_train_s, y_train)
        preds = model.predict(X_test_s)
        
        for j in range(len(preds)):
            pred_delta = float(preds[j])
            actual_delta = float(y_sorted[test_start + j])
            
            if pred_delta > threshold:
                # Long: expect actual > mu_k
                is_winner = 1 if actual_delta > 0 else 0
                gross_pnl = 0.5  # $0.5 gross per correct guess at $1/trade mid-fill
            elif pred_delta < -threshold:
                is_winner = 1 if actual_delta < 0 else 0
                gross_pnl = 0.5
            else:
                continue
            
            trades.append({
                'date': dates_sorted[test_start + j],
                'pred_delta_mu': pred_delta,
                'actual_delta_mu': actual_delta,
                'direction': 'long' if pred_delta > threshold else 'short',
                'winner': is_winner,
                'abs_actual_delta': abs(actual_delta),
            })
        train_end += step
    
    trade_df = pd.DataFrame(trades) if trades else None
    return trade_df

def compute_trading_metrics(trade_df):
    """Compute PnL and permutation test."""
    if trade_df is None or len(trade_df) < 5:
        return {'n': 0, 'pnl': 0, 'wr': 0, 'p_perm': 1.0}
    
    n_trades = len(trade_df)
    win_rate = trade_df['winner'].mean()
    # Each correct guess at $1 trade size with midpoint fill = $0.5 gross
    # Each wrong guess = -$0.5
    total_pnl = (win_rate * 2 - 1) * n_trades * 0.5
    
    # Proper permutation test: shuffle the actual_delta_mu signs
    # (breaks the link between prediction and outcome while preserving
    #  the distribution of both)
    actual_signs = np.sign(trade_df['actual_delta_mu'].values)
    n_wins_null = []
    for seed in range(500):
        shuffled = np.random.RandomState(seed).permutation(actual_signs)
        # The model's predictions are fixed; shuffle the actual outcome
        null_wins = np.mean(shuffled == 1)  # doesn't depend on trade direction
        # Actually, need to factor in direction
        dirs = trade_df['direction'].values
        null_correct = np.mean([
            (dirs[i] == 'long' and shuffled[i] > 0) or
            (dirs[i] == 'short' and shuffled[i] < 0)
            for i in range(len(shuffled))
        ])
        n_wins_null.append(null_correct)
    
    n_wins_null = np.array(n_wins_null)
    p_val = np.mean(n_wins_null >= win_rate)
    
    # Also compute: mean abs delta on correct vs wrong predictions
    correct = trade_df[trade_df['winner'] == 1]
    wrong = trade_df[trade_df['winner'] == 0]
    
    return {
        'n': n_trades,
        'pnl': round(total_pnl, 2),
        'wr': round(win_rate, 4),
        'p_perm': round(p_val, 4),
        'mean_abs_delta_correct': round(correct['abs_actual_delta'].mean(), 3) if len(correct) > 0 else 0,
        'mean_abs_delta_wrong': round(wrong['abs_actual_delta'].mean(), 3) if len(wrong) > 0 else 0,
    }

# =========================================================================
# 6. Main Analysis
# =========================================================================

def main():
    print("=" * 60)
    print("Multi-Signal Delta_mu Fusion")
    print("=" * 60)
    
    print("\n[1] Loading and merging feature datasets...")
    df = load_and_merge()
    
    print("\n[2] Building error persistence features...")
    df = build_error_persistence_features(df)
    print(f"   Dataset: {len(df)} rows, {df['city'].nunique()} cities")
    
    feature_sets = get_feature_groups()
    
    print("\n[3] Running per-city walk-forward evaluation...")
    all_city_results = []
    
    for city in sorted(df['city'].unique()):
        if city not in ALL_CITIES:
            continue
        df_city = df[df['city'] == city].copy()
        print(f"\n  === {city} ({len(df_city)} events) ===")
        city_row = {'city': city, 'n_events': len(df_city)}
        
        # Evaluate ALL feature sets (including fusion)
        for set_name, feat_cols in feature_sets.items():
            avail = [c for c in feat_cols if c in df_city.columns]
            if len(avail) < 3:
                continue
            results = evaluate_city(df_city, avail)
            if results is None:
                continue
            for model_type, rdf in results.items():
                metrics = compute_metrics(rdf)
                key = f"{set_name}_{model_type}"
                city_row[f'R2_{key}'] = round(metrics['R2'], 4) if np.isfinite(metrics['R2']) else 'NA'
                city_row[f'DirAcc_{key}'] = round(metrics['DirAcc'], 4) if np.isfinite(metrics['DirAcc']) else 'NA'
                city_row[f'n_{key}'] = metrics['n']
        
        # Best single-family (exclude G_AllFusion)
        best_single_r2 = -np.inf
        best_single_name = ''
        for set_name in ['A_HourlyGap', 'B_ModelBias', 'C_ErrorPersistence',
                         'D_HourlyGap_Bias', 'E_HourlyGap_Error', 'F_Bias_Error']:
            for mt in ['ridge', 'xgb', 'gbm']:
                key = f'R2_{set_name}_{mt}'
                val = city_row.get(key)
                if isinstance(val, (int, float)) and np.isfinite(val) and val > best_single_r2:
                    best_single_r2 = val
                    best_single_name = f'{set_name}_{mt}'
        
        fusion_r2 = -np.inf
        fusion_model = ''
        for mt in ['ridge', 'xgb', 'gbm']:
            val = city_row.get(f'R2_G_AllFusion_{mt}')
            if isinstance(val, (int, float)) and np.isfinite(val) and val > fusion_r2:
                fusion_r2 = val
                fusion_model = mt
        
        city_row['fusion_best_R2'] = round(fusion_r2, 4) if np.isfinite(fusion_r2) else 'NA'
        city_row['fusion_best_model'] = fusion_model
        city_row['best_single_R2'] = round(best_single_r2, 4) if np.isfinite(best_single_r2) else 'NA'
        city_row['best_single_name'] = best_single_name
        
        delta = fusion_r2 - best_single_r2 if (np.isfinite(fusion_r2) and np.isfinite(best_single_r2)) else np.nan
        city_row['delta_R2_vs_best_single'] = round(delta, 4) if np.isfinite(delta) else 'NA'
        
        # Directional backtest with fusion features
        all_cols = [c for c in feature_sets['G_AllFusion'] if c in df_city.columns]
        trades_df = directional_trading_backtest(df_city, all_cols)
        if trades_df is not None:
            tm = compute_trading_metrics(trades_df)
            city_row['trading_n'] = tm['n']
            city_row['trading_pnl'] = tm['pnl']
            city_row['trading_wr'] = tm['wr']
            city_row['trading_p_perm'] = tm['p_perm']
            city_row['mean_delta_correct'] = tm['mean_abs_delta_correct']
            city_row['mean_delta_wrong'] = tm['mean_abs_delta_wrong']
            print(f"    Trading: {tm['n']} trades, ${tm['pnl']} PnL, {tm['wr']:.1%} WR, "
                  f"p={tm['p_perm']:.4f}, |delta| correct={tm['mean_abs_delta_correct']:.2f}F vs wrong={tm['mean_abs_delta_wrong']:.2f}F")
        else:
            print(f"    Trading: No trades (insufficient data)")
        
        all_city_results.append(city_row)
    
    # Summary
    print("\n" + "=" * 60)
    print("RESULTS SUMMARY")
    print("=" * 60)
    
    results_df = pd.DataFrame(all_city_results)
    
    # Falsification criteria
    print("\n[4] Falsification Criteria Check:\n")
    
    # F1: ≥5 cities with fusion R² > 0.05
    f1_cities = 0
    best_city_r2 = -np.inf
    best_city = ''
    for _, row in results_df.iterrows():
        fr2 = row.get('fusion_best_R2', -np.inf)
        if isinstance(fr2, (int, float)) and np.isfinite(fr2):
            if fr2 > 0.05:
                f1_cities += 1
            if fr2 > best_city_r2:
                best_city_r2 = fr2
                best_city = row['city']
    
    print(f"  F1 (≥5 cities fusion R² > 0.05): {f1_cities} cities (best: {best_city} R²={best_city_r2:.4f})")
    print(f"    {'✅ PASS' if f1_cities >= 5 else '❌ FAIL'}")
    
    # F2: Incremental ΔR² > 0.03 for any city
    max_delta = -np.inf
    best_delta_city = ''
    for _, row in results_df.iterrows():
        d = row.get('delta_R2_vs_best_single')
        if isinstance(d, (int, float)) and np.isfinite(d) and d > max_delta:
            max_delta = d
            best_delta_city = row['city']
    
    print(f"\n  F2 (fusion ΔR² > 0.03 over best single family): max ΔR²={max_delta:.4f} ({best_delta_city})")
    print(f"    {'✅ PASS' if max_delta > 0.03 else '❌ FAIL'}")
    
    # F3: Pooled maker PnL > $+50
    total_pnl = 0
    pnl_cities = 0
    for _, row in results_df.iterrows():
        pnl = row.get('trading_pnl', 0)
        if isinstance(pnl, (int, float)) and abs(pnl) > 0.01:
            total_pnl += pnl
            pnl_cities += 1
    
    print(f"\n  F3 (pooled maker PnL > $+50): ${total_pnl:.2f} across {pnl_cities} trading cities")
    print(f"    {'✅ PASS' if total_pnl > 50 else '❌ FAIL'}")
    
    # F4: ≥1 city with DirAcc > 60%
    best_dir_acc = 0
    best_dir_city = ''
    for _, row in results_df.iterrows():
        for mt in ['ridge', 'xgb', 'gbm']:
            val = row.get(f'DirAcc_G_AllFusion_{mt}')
            if isinstance(val, (int, float)) and np.isfinite(val) and val > best_dir_acc:
                best_dir_acc = val
                best_dir_city = row['city']
    
    print(f"\n  F4 (≥1 city fusion DirAcc > 60%): best={best_dir_city} DirAcc={best_dir_acc:.1%}")
    print(f"    {'✅ PASS' if best_dir_acc > 0.60 else '❌ FAIL'}")
    
    pass_count = sum([f1_cities >= 5, max_delta > 0.03, total_pnl > 50, best_dir_acc > 0.60])
    print(f"\n  Overall: {pass_count}/4 criteria pass")
    
    # Per-city fusion R² table
    print("\n\n  City-by-City Fusion Results:")
    print(f"  {'City':<8} {'R²':<10} {'Best Model':<12} {'N':<6} {'DirAcc':<10} {'Trades':<8} {'PnL':<10}")
    print(f"  {'-'*64}")
    for _, row in results_df.iterrows():
        fr2 = row.get('fusion_best_R2', 'NA')
        fmod = row.get('fusion_best_model', '')
        da = max([row.get(f'DirAcc_G_AllFusion_{mt}', 0) for mt in ['ridge', 'xgb', 'gbm'] 
                  if isinstance(row.get(f'DirAcc_G_AllFusion_{mt}'), (int, float))], default=0)
        tn = row.get('trading_n', 0)
        tp = row.get('trading_pnl', 0)
        print(f"  {row['city']:<8} {fr2 if isinstance(fr2, str) else f'{fr2:.4f}':<10} {fmod:<12} {row['n_events']:<6} {da:<10.1%} {tn:<8} {'$' + str(tp) if isinstance(tp, (int, float)) else 'N/A':<10}")
    
    # Summary
    summary = {
        'f1_pass': f1_cities >= 5, 'f1_cities': f1_cities, 'f1_best_city': best_city, 'f1_best_R2': round(best_city_r2, 4),
        'f2_pass': max_delta > 0.03, 'f2_max_delta_R2': round(max_delta, 4), 'f2_best_city': best_delta_city,
        'f3_pass': total_pnl > 50, 'f3_total_pnl': round(total_pnl, 2), 'f3_cities': pnl_cities,
        'f4_pass': best_dir_acc > 0.60, 'f4_best_dir_acc': round(best_dir_acc, 4), 'f4_best_city': best_dir_city,
        'overall_pass_count': pass_count,
        'overall_verdict': 'CONFIRMED' if pass_count >= 3 else 'NOT CONFIRMED',
    }
    
    with open(OUT_DIR / "combined_results.json", 'w') as f:
        json.dump(summary, f, indent=2, default=str)
    
    results_df.to_csv(OUT_DIR / "per_city_results.csv", index=False)
    
    print(f"\nResults saved to {OUT_DIR}")
    print(f"\n{'='*60}")
    print(f"VERDICT: {summary['overall_verdict']}")
    print(f"{'='*60}")
    
    return results_df, summary

if __name__ == '__main__':
    results_df, summary = main()
