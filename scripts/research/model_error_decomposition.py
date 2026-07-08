"""
Systematic Model-Level Error Decomposition
============================================
Analyze individual weather model (GFS, ECMWF, ICON, GEM) daily max temperature
forecast errors across 13 KXHIGH cities.

Phase 1: Diagnostic decomposition
- Per-model MAE, bias, RMSE by city
- Bias breakdown by season, temperature quintile, model spread quintile
- Model win rate by regime cell
- Model error correlation matrix (when GFS is wrong, is everyone else wrong too?)
- ANOVA: how much error variance is explained by model × city × regime?
"""
import sys, os
sys.path.insert(0, str(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import pandas as pd
import numpy as np
from pathlib import Path
from scipy.stats import f_oneway, ttest_ind, chi2_contingency
from datetime import datetime
import json

REPORTS_DIR = Path('E:/Projects/kalshi_weather_agent_loops/reports/research/model_error_decomposition')
DATA_DIR = Path('E:/Projects/kalshi_weather_agent_loops/data/external')
OUTPUT_DIR = REPORTS_DIR
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

CITIES = [
    'KATL', 'KBOS', 'KDCA', 'KDEN', 'KHOU', 'KLAX', 'KMIA',
    'KMDW', 'KNYC', 'KORD', 'KPHL', 'KPHX', 'KSEA', 'KSFO'
]
# Remove KMDW if not in openmeteo (it's KORD in Open-Meteo)
# Actually KMDW = Chicago Midway, KORD = Chicago O'Hare. Let's check which are in openmeteo.
# Open-Meteo files: KATL, KBOS, KDCA, KDEN, KHOU, KLAX, KMIA, KNYC, KORD, KPHL, KPHX, KSEA, KSFO
# KMDW is NOT in Open-Meteo — it's Chicago Midway, while KORD is O'Hare.
OPENMETEO_CITIES = [
    'KATL', 'KBOS', 'KDCA', 'KDEN', 'KHOU', 'KLAX', 'KMIA',
    'KNYC', 'KORD', 'KPHL', 'KPHX', 'KSEA', 'KSFO'
]

MODEL_COLS = {
    'gfs': 'temp_gfs_seamless',
    'icon': 'temp_icon_global',
    'gem': 'temp_gem_global'
}
AVAILABLE_MODELS = list(MODEL_COLS.keys())  # ['gfs', 'icon', 'gem']

SEASON_MAP = {12: 'DJF', 1: 'DJF', 2: 'DJF',
              3: 'MAM', 4: 'MAM', 5: 'MAM',
              6: 'JJA', 7: 'JJA', 8: 'JJA',
              9: 'SON', 10: 'SON', 11: 'SON'}


def load_data():
    """Load and merge Open-Meteo + ACIS for all cities."""
    records = []
    for city in OPENMETEO_CITIES:
        omp_path = DATA_DIR / f'openmeteo_{city}_models.csv'
        acis_path = DATA_DIR / f'acis_{city}_daily.csv'
        if not omp_path.exists() or not acis_path.exists():
            print(f"  WARNING: Missing data for {city}")
            continue
        omp = pd.read_csv(omp_path)
        acis = pd.read_csv(acis_path)
        # Merge on date
        merged = omp.merge(acis[['date', 'maxt']], on='date', how='inner')
        # IMPORTANT: Open-Meteo returns temps in Celsius, ACIS returns Fahrenheit.
        # Convert ACIS maxt from Fahrenheit to Celsius for consistent comparison.
        merged['maxt_c'] = (merged['maxt'] - 32) * 5.0 / 9.0
        merged['city'] = city
        records.append(merged)
    df = pd.concat(records, ignore_index=True)
    df['date'] = pd.to_datetime(df['date'])
    df['month'] = df['date'].dt.month
    df['season'] = df['month'].map(SEASON_MAP)
    df['year'] = df['date'].dt.year
    return df


def compute_model_errors(df):
    """Compute per-model error = predicted - actual for each model."""
    actual = df['maxt_c'].values
    for model_name, col in MODEL_COLS.items():
        pred = df[col].values
        error = pred - actual
        df[f'err_{model_name}'] = error
        df[f'abs_err_{model_name}'] = np.abs(error)
    # Ensemble mean error using model_mean column
    if 'model_mean' in df.columns:
        df['err_ensemble'] = df['model_mean'].values - actual
        df['abs_err_ensemble'] = np.abs(df['err_ensemble'])
    return df


def compute_per_city_metrics(df):
    """Compute per-model MAE, bias, RMSE by city."""
    metrics = []
    for city in df['city'].unique():
        cdf = df[df['city'] == city]
        row = {'city': city, 'n_days': len(cdf)}
        for model_name in AVAILABLE_MODELS:
            ec = cdf[f'err_{model_name}'].dropna()
            if len(ec) < 10:
                row[f'{model_name}_mae'] = np.nan
                row[f'{model_name}_bias'] = np.nan
                row[f'{model_name}_rmse'] = np.nan
                row[f'{model_name}_n'] = 0
            else:
                row[f'{model_name}_mae'] = np.mean(np.abs(ec))
                row[f'{model_name}_bias'] = np.mean(ec)
                row[f'{model_name}_rmse'] = np.sqrt(np.mean(ec**2))
                row[f'{model_name}_n'] = len(ec)
        # Ensemble
        ec = cdf['err_ensemble'].dropna()
        row['ensemble_mae'] = np.mean(np.abs(ec))
        row['ensemble_bias'] = np.mean(ec)
        metrics.append(row)
    return pd.DataFrame(metrics)


def compute_model_availability(df):
    """Check availability of each model per city."""
    avail = []
    for city in df['city'].unique():
        cdf = df[df['city'] == city]
        total = len(cdf)
        row = {'city': city, 'total_days': total}
        for model_name, col in MODEL_COLS.items():
            avail_pct = cdf[col].notna().mean() * 100
            row[model_name] = avail_pct
        row['ensemble'] = cdf['model_mean'].notna().mean() * 100
        avail.append(row)
    return pd.DataFrame(avail)


def compute_seasonal_bias(df):
    """Compute per-model bias by season × city."""
    records = []
    for city in df['city'].unique():
        cdf = df[df['city'] == city]
        for season in ['DJF', 'MAM', 'JJA', 'SON']:
            sdf = cdf[cdf['season'] == season]
            if len(sdf) < 5:
                continue
            row = {'city': city, 'season': season, 'n_days': len(sdf)}
            for model_name in MODEL_COLS:
                ec = sdf[f'err_{model_name}'].dropna()
                if len(ec) >= 5:
                    row[f'{model_name}_mae'] = np.mean(np.abs(ec))
                    row[f'{model_name}_bias'] = np.mean(ec)
                    row[f'{model_name}_rmse'] = np.sqrt(np.mean(ec**2))
            ec = sdf['err_ensemble'].dropna()
            row['ensemble_mae'] = np.mean(np.abs(ec))
            row['ensemble_bias'] = np.mean(ec)
            records.append(row)
    return pd.DataFrame(records)


def compute_regime_wins(df):
    """For each regime cell (season × temp_quintile × spread_quintile),
    determine which model has lowest MAE."""
    records = []
    for city in df['city'].unique():
        cdf = df[df['city'] == city].copy()
        if len(cdf) < 100:
            continue
        # Create regime cells
        cdf['actual_q'] = pd.qcut(cdf['maxt_c'], 5, labels=['Q1_cold', 'Q2', 'Q3', 'Q4', 'Q5_hot'])
        cdf['spread_q'] = pd.qcut(cdf['model_spread'].fillna(cdf['model_spread'].median()), 
                                   5, labels=['Q1_low', 'Q2', 'Q3', 'Q4', 'Q5_high'])
        
        for season in ['DJF', 'MAM', 'JJA', 'SON']:
            sdf = cdf[cdf['season'] == season]
            if len(sdf) < 20:
                continue
            for aq in ['Q1_cold', 'Q2', 'Q3', 'Q4', 'Q5_hot']:
                a_df = sdf[sdf['actual_q'] == aq]
                if len(a_df) < 5:
                    continue
                for sq in ['Q1_low', 'Q2', 'Q3', 'Q4', 'Q5_high']:
                    cell = a_df[a_df['spread_q'] == sq]
                    if len(cell) < 5:
                        continue
                    # Which model wins?
                    mae_vals = {}
                    for model_name in MODEL_COLS:
                        ec = cell[f'abs_err_{model_name}'].dropna()
                        if len(ec) >= 5:
                            mae_vals[model_name] = ec.mean()
                    if not mae_vals:
                        continue
                    best_model = min(mae_vals, key=mae_vals.get)
                    worst_model = max(mae_vals, key=mae_vals.get)
                    ensemble_mae = cell['abs_err_ensemble'].mean()
                    # Does ensemble beat best model?
                    ensemble_beats_best = ensemble_mae <= mae_vals[best_model]
                    records.append({
                        'city': city, 'season': season,
                        'actual_quintile': aq, 'spread_quintile': sq,
                        'n_days': len(cell),
                        'best_model': best_model,
                        'worst_model': worst_model,
                        'best_mae': mae_vals[best_model],
                        'worst_mae': mae_vals[worst_model],
                        'ensemble_mae': ensemble_mae,
                        'ensemble_beats_best': ensemble_beats_best,
                        'mae_gfs': mae_vals.get('gfs', np.nan),
                        'mae_ecmwf': mae_vals.get('ecmwf', np.nan),
                        'mae_icon': mae_vals.get('icon', np.nan),
                        'mae_gem': mae_vals.get('gem', np.nan),
                    })
    return pd.DataFrame(records)


def compute_anova_decomposition(df):
    """ANOVA: how much of abs error variance is explained by each factor."""
    from scipy.stats import f_oneway
    results = {}
    
    for model_name in MODEL_COLS:
        edf = df[[f'abs_err_{model_name}', 'city', 'season', 'maxt_c']].dropna()
        if len(edf) < 50:
            results[model_name] = {'error': 'insufficient data'}
            continue
        
        # Simple variance decomposition: within-group vs between-group for each factor
        total_var = edf[f'abs_err_{model_name}'].var()
        
        # City effect
        city_means = edf.groupby('city')[f'abs_err_{model_name}'].mean()
        city_var = city_means.var()
        
        # Season effect
        season_means = edf.groupby('season')[f'abs_err_{model_name}'].mean()
        season_var = season_means.var()
        
        # Combined
        group_means = edf.groupby(['city', 'season'])[f'abs_err_{model_name}'].mean()
        group_var = group_means.var()
        
        # ANOVA test
        city_groups = [g.values for _, g in edf.groupby('city')[f'abs_err_{model_name}']]
        season_groups = [g.values for _, g in edf.groupby('season')[f'abs_err_{model_name}']]
        
        f_city, p_city = f_oneway(*city_groups) if len(city_groups) >= 2 else (0, 1)
        f_season, p_season = f_oneway(*season_groups) if len(season_groups) >= 2 else (0, 1)
        
        results[model_name] = {
            'total_var': total_var,
            'city_var_prop': city_var / total_var if total_var > 0 else 0,
            'season_var_prop': season_var / total_var if total_var > 0 else 0,
            'group_var_prop': group_var / total_var if total_var > 0 else 0,
            'f_city': f_city, 'p_city': p_city,
            'f_season': f_season, 'p_season': p_season,
            'n': len(edf)
        }
    return results


def compute_model_correlation(df):
    """When one model is wrong, how correlated are other models' errors?
    Also: do models all err in the same direction?"""
    corr_data = {}
    for city in df['city'].unique():
        cdf = df[df['city'] == city]
        err_cols = [f'err_{m}' for m in MODEL_COLS]
        corr = cdf[err_cols].dropna().corr()
        corr_data[city] = corr
    
    # Pooled correlation
    err_df = df[[f'err_{m}' for m in MODEL_COLS]].dropna()
    pooled_corr = err_df.corr()
    
    # Also compute sign agreement: % of days where all models agree on sign of error
    sign_agree = []
    for city in df['city'].unique():
        cdf = df[df['city'] == city]
        err_cols = [f'err_{m}' for m in MODEL_COLS]
        e = cdf[err_cols].dropna()
        if len(e) == 0:
            continue
        all_positive = (e > 0).all(axis=1).mean() * 100
        all_negative = (e < 0).all(axis=1).mean() * 100
        any_disagree = 100 - all_positive - all_negative
        sign_agree.append({
            'city': city, 'n_days': len(e),
            'all_overestimate_pct': all_positive,
            'all_underestimate_pct': all_negative,
            'mixed_sign_pct': any_disagree
        })
    
    return pooled_corr, corr_data, pd.DataFrame(sign_agree)


def compute_model_vs_ensemble_improvement(df):
    """How much does the ensemble (model_mean) improve over each individual model?"""
    records = []
    for city in df['city'].unique():
        cdf = df[df['city'] == city]
        row = {'city': city, 'n_days': len(cdf)}
        emae = cdf['abs_err_ensemble'].mean()
        row['ensemble_mae'] = emae
        for model_name in AVAILABLE_MODELS:
            mae = cdf[f'abs_err_{model_name}'].mean()
            row[f'{model_name}_mae'] = mae
            row[f'{model_name}_improvement'] = (mae - emae) / mae * 100 if mae > 0 else 0
        # Best single model
        best_single = min({m: cdf[f'abs_err_{m}'].mean() for m in AVAILABLE_MODELS if cdf[f'abs_err_{m}'].notna().sum() > 10}.values(), default=np.nan)
        row['best_single_model_mae'] = best_single
        row['ensemble_vs_best_single'] = (best_single - emae) / best_single * 100 if best_single > 0 and not np.isnan(best_single) else np.nan
        records.append(row)
    return pd.DataFrame(records)


def compute_market_delta_mu_link(df_full):
    """Phase 3 preview: Check if individual model bias features predict delta_mu.
    This is a lightweight version; full Phase 3 requires the T-24h market dataset."""
    # We need the merged T-24h dataset. For now, do a simple check using
    # the kalshi_allcities dataset.
    print("\nPhase 3: Model error → market mispricing link")
    print("  (Requires T-24h market data merge — deferred to Phase 3 if Phase 1-2 support it)")
    return None


def main():
    print("=" * 70)
    print("SYSTEMATIC MODEL-LEVEL ERROR DECOMPOSITION")
    print("=" * 70)
    print(f"Running at {datetime.now().isoformat()}")
    print()
    
    # Step 1: Load data
    print("Loading Open-Meteo + ACIS data...")
    df = load_data()
    print(f"  Loaded {len(df):,} rows across {df['city'].nunique()} cities")
    print(f"  Date range: {df['date'].min()} to {df['date'].max()}")
    print(f"  Cities: {', '.join(sorted(df['city'].unique()))}")
    
    # Step 2: Compute errors
    print("\nComputing per-model forecast errors...")
    df = compute_model_errors(df)
    print("  Done.")
    
    # Step 3: Model availability
    print("\n--- MODEL AVAILABILITY ---")
    avail = compute_model_availability(df)
    print("  City | GFS% | ICON% | GEM% | Ensemble%")
    for _, r in avail.iterrows():
        print(f"  {r['city']:6s} | {r['gfs']:5.1f} | {r['icon']:5.1f} | {r['gem']:5.1f} | {r['ensemble']:5.1f}")
    avail.to_csv(OUTPUT_DIR / 'model_availability.csv', index=False)
    
    # Step 4: Per-city metrics
    print("\n--- PER-CITY MODEL METRICS ---")
    metrics = compute_per_city_metrics(df)
    print("  City  | Days | GFS-MAE | ICON-MAE | GEM-MAE | Ens-MAE | GFS-Bias | ICON-Bias | GEM-Bias | Ens-Bias")
    print("  " + "-" * 90)
    for _, r in metrics.iterrows():
        print(f"  {r['city']:6s} | {r['n_days']:4d} | "
              f"{r['gfs_mae']:7.3f} | {r['icon_mae']:8.3f} | {r['gem_mae']:8.3f} | "
              f"{r['ensemble_mae']:8.3f} | "
              f"{r['gfs_bias']:8.3f} | {r['icon_bias']:9.3f} | {r['gem_bias']:8.3f} | "
              f"{r['ensemble_bias']:8.3f}")
    metrics.to_csv(OUTPUT_DIR / 'per_city_model_metrics.csv', index=False)
    
    # Step 5: Ensemble improvement over individual models
    print("\n--- ENSEMBLE IMPROVEMENT OVER BEST SINGLE MODEL ---")
    impr = compute_model_vs_ensemble_improvement(df)
    print("  City   | Ens-MAE | Best-Single | Ens vs Best | GFS impr% | ICON impr% | GEM impr%")
    print("  " + "-" * 80)
    for _, r in impr.iterrows():
        print(f"  {r['city']:6s} | {r['ensemble_mae']:7.3f} | {r['best_single_model_mae']:10.3f} | "
              f"{r['ensemble_vs_best_single']:11.2f}% | "
              f"{r['gfs_improvement']:9.1f}% | "
              f"{r['icon_improvement']:10.1f}% | {r['gem_improvement']:8.1f}%")
    impr.to_csv(OUTPUT_DIR / 'ensemble_improvement.csv', index=False)
    
    # Step 6: Seasonal bias by city
    print("\n--- SEASONAL BIAS (selected cities) ---")
    seas = compute_seasonal_bias(df)
    focus_cities = ['KPHX', 'KLAX', 'KORD', 'KHOU', 'KDEN', 'KSFO']
    for city in focus_cities:
        print(f"\n  {city}:")
        sdf = seas[seas['city'] == city]
        if len(sdf) == 0:
            continue
        for _, r in sdf.iterrows():
            bias_parts = ' | '.join([f"{m}: {r[f'{m}_bias']:+.3f}°F" for m in AVAILABLE_MODELS if not np.isnan(r.get(f'{m}_bias', np.nan))])
            print(f"    {r['season']:5s} (N={r['n_days']}): {bias_parts} | Ensemble: {r['ensemble_bias']:+.3f}°F")
    seas.to_csv(OUTPUT_DIR / 'seasonal_model_bias.csv', index=False)
    
    # Step 7: Regime win rates
    print("\n--- REGIME-LEVEL MODEL DOMINANCE ---")
    wins = compute_regime_wins(df)
    if len(wins) > 0:
        # Best model wins by city
        print("\n  Best model win rates by city (across all regime cells):")
        for city in sorted(wins['city'].unique()):
            wdf = wins[wins['city'] == city]
            total_cells = len(wdf)
            if total_cells < 5:
                continue
            best_counts = wdf['best_model'].value_counts()
            best_pct = (best_counts / total_cells * 100).round(1)
            parts = [f"{m}: {best_pct.get(m, 0):.1f}%" for m in ['gfs', 'icon', 'gem'] if m in best_pct.index]
            print(f"    {city:6s} ({total_cells:3d} cells): {', '.join(parts)}")
            # How often does ensemble beat best model?
            ens_wins = wdf['ensemble_beats_best'].mean() * 100
            print(f"           Ensemble beats best model: {ens_wins:.0f}% of cells")
        
        # Best model win rates by season
        print("\n  Best model win rates by season (all cities):")
        for season in ['DJF', 'MAM', 'JJA', 'SON']:
            wdf = wins[wins['season'] == season]
            if len(wdf) < 10:
                continue
            best_counts = wdf['best_model'].value_counts()
            total = len(wdf)
            parts = [f"{m}: {(best_counts.get(m, 0)/total*100):.1f}%" for m in ['gfs', 'icon', 'gem']]
            print(f"    {season:5s} ({total:3d} cells): {', '.join(parts)}")
        
        # Best model by temperature quintile
        print("\n  Best model by temperature quintile (all cities+seasons):")
        for aq in ['Q1_cold', 'Q2', 'Q3', 'Q4', 'Q5_hot']:
            wdf = wins[wins['actual_quintile'] == aq]
            if len(wdf) < 10:
                continue
            best_counts = wdf['best_model'].value_counts()
            total = len(wdf)
            parts = [f"{m}: {(best_counts.get(m, 0)/total*100):.1f}%" for m in ['gfs', 'icon', 'gem']]
            print(f"    {aq:10s} ({total:3d} cells): {', '.join(parts)}")
        
        wins.to_csv(OUTPUT_DIR / 'regime_wins.csv', index=False)
    else:
        print("  WARNING: No regime cells with sufficient data.")
    
    # Step 8: Model error correlation
    print("\n--- MODEL ERROR CORRELATION ---")
    pooled_corr, city_corrs, sign_agree = compute_model_correlation(df)
    print("\n  Pooled correlation matrix of model errors:")
    print(f"  {pooled_corr.to_string()}")
    
    print("\n  Sign agreement (all models same direction):")
    for _, r in sign_agree.iterrows():
        print(f"    {r['city']:6s}: All overestimate {r['all_overestimate_pct']:5.1f}%, "
              f"all underestimate {r['all_underestimate_pct']:5.1f}%, "
              f"mixed {r['mixed_sign_pct']:5.1f}%")
    sign_agree.to_csv(OUTPUT_DIR / 'sign_agreement.csv', index=False)
    
    # Step 9: ANOVA decomposition
    print("\n--- ERROR VARIANCE DECOMPOSITION (ANOVA) ---")
    anova_results = compute_anova_decomposition(df)
    for model_name, res in anova_results.items():
        if 'error' in res:
            print(f"  {model_name}: {res['error']}")
        else:
            print(f"  {model_name}:")
            print(f"    City effect: {res['city_var_prop']*100:.1f}% of variance (F={res['f_city']:.1f}, p={res['p_city']:.4f})")
            print(f"    Season effect: {res['season_var_prop']*100:.1f}% of variance (F={res['f_season']:.1f}, p={res['p_season']:.4f})")
            print(f"    City×Season groups: {res['group_var_prop']*100:.1f}% of variance")
            print(f"    N={res['n']}")
    
    # Save ANOVA results
    with open(OUTPUT_DIR / 'anova_results.json', 'w') as f:
        json.dump(anova_results, f, indent=2, default=str)
    
    # Step 10: Summary highlights
    print("\n" + "=" * 70)
    print("KEY FINDINGS")
    print("=" * 70)
    
    # Best single model per city
    print("\nBest single model per city (by MAE):")
    for _, r in metrics.iterrows():
        mae_vals = {m: r[f'{m}_mae'] for m in MODEL_COLS if not np.isnan(r.get(f'{m}_mae', np.nan))}
        if mae_vals:
            best = min(mae_vals, key=mae_vals.get)
            worst = max(mae_vals, key=mae_vals.get)
            print(f"  {r['city']:6s}: Best={best:6s} ({mae_vals[best]:.3f}°F)  "
                  f"Worst={worst:6s} ({mae_vals[worst]:.3f}°F)  "
                  f"Ensemble={r['ensemble_mae']:.3f}°F")
    
    # Model with largest bias spread by city
    print("\nModel bias range by city (max - min mean error among available models):")
    bias_ranges = []
    for _, r in metrics.iterrows():
        bias_vals = {m: r[f'{m}_bias'] for m in MODEL_COLS if not np.isnan(r.get(f'{m}_bias', np.nan))}
        if len(bias_vals) >= 2:
            br = max(bias_vals.values()) - min(bias_vals.values())
            bias_ranges.append({'city': r['city'], 'bias_range': br, 'max_bias_model': max(bias_vals, key=bias_vals.get),
                                'min_bias_model': min(bias_vals, key=bias_vals.get)})
    bias_ranges.sort(key=lambda x: x['bias_range'], reverse=True)
    for br in bias_ranges:
        print(f"  {br['city']:6s}: Range={br['bias_range']:.3f}°F  ({br['min_bias_model']}→{br['max_bias_model']})")
    
    # Is the ensemble always better than the best model?
    print("\nEnsemble vs best single model:")
    n_ens_better = (impr['ensemble_vs_best_single'].dropna() > 0).sum()
    n_total = impr['ensemble_vs_best_single'].notna().sum()
    print(f"  Ensemble beats best single model in {n_ens_better}/{n_total} cities")
    if n_total > 0:
        avg_impr = impr['ensemble_vs_best_single'].mean()
        print(f"  Average ensemble improvement over best model: {avg_impr:.2f}%")
    
    # Falsification checks
    print("\n--- FALSIFICATION CHECK ---")
    # F1: Systematic bias patterns
    print("\nF1: Are model biases systematic (not white noise)?")
    sig_cities = []
    for city in df['city'].unique():
        cdf = df[df['city'] == city]
        err_cols = [f'err_{m}' for m in MODEL_COLS]
        e = cdf[err_cols].dropna()
        if len(e) < 50:
            continue
        # Pairwise t-tests between models
        sig_pairs = 0
        total_pairs = 0
        model_names = list(MODEL_COLS.keys())
        for i, m1 in enumerate(model_names):
            for j, m2 in enumerate(model_names):
                if j <= i:
                    continue
                c1 = f'err_{m1}'
                c2 = f'err_{m2}'
                total_pairs += 1
                t, p = ttest_ind(e[c1].dropna(), e[c2].dropna(), equal_var=False)
                if p < 0.05:
                    sig_pairs += 1
        sig_cities.append({'city': city, 'sig_pairs': sig_pairs, 'total_pairs': total_pairs,
                           'pct_sig': sig_pairs/total_pairs*100 if total_pairs > 0 else 0})
    n_systematic = sum(1 for c in sig_cities if c['pct_sig'] > 50)
    print(f"  Cities with >50% significant model pairwise differences: {n_systematic}/{len(sig_cities)}")
    for c in sig_cities:
        status = "SYSTEMATIC" if c['pct_sig'] > 50 else "NOISY"
        print(f"    {c['city']:6s}: {c['sig_pairs']}/{c['total_pairs']} pairs sig ({c['pct_sig']:.0f}%) — {status}")
    
    # F3: Regime-conditional skill reversal
    print("\nF3: Does model ranking reverse by regime?")
    if len(wins) > 0:
        # Check if any single model wins >80% of cells for any city
        for city in sorted(wins['city'].unique()):
            wdf = wins[wins['city'] == city]
            if len(wdf) < 10:
                continue
            best_counts = wdf['best_model'].value_counts()
            top_pct = best_counts.max() / len(wdf) * 100
            print(f"    {city:6s}: Top model wins {top_pct:.0f}% of {len(wdf)} regime cells" +
                  (f" → REVERSAL EXISTS" if top_pct < 80 else " → ONE MODEL DOMINATES"))
    
    # Step 11: Save processed data
    print("\nSaving processed data...")
    df.to_csv(OUTPUT_DIR / 'model_errors_full.csv', index=False)
    
    # Summary JSON
    summary = {
        'n_cities': int(df['city'].nunique()),
        'n_days': len(df),
        'n_total_model_obs': int(df[[f'err_{m}' for m in MODEL_COLS]].notna().sum().sum()),
        'date_range': [str(df['date'].min()), str(df['date'].max())],
        'falsification_f1_systematic_biases': f"{n_systematic}/{len(sig_cities)} cities show systematic bias",
        'falsification_f3_regime_reversal': None,
        'best_single_model_per_city': {r['city']: min({m: r[f'{m}_mae'] for m in MODEL_COLS if not np.isnan(r.get(f'{m}_mae', np.nan))}, key=lambda m: r[f'{m}_mae']) for _, r in metrics.iterrows()},
        'ensemble_vs_best_single_n_cities_winning': int(n_ens_better),
        'ensemble_vs_best_single_total_cities': int(n_total),
        'ensemble_vs_best_single_avg_improvement_pct': float(avg_impr) if n_total > 0 else None,
    }
    with open(OUTPUT_DIR / 'summary.json', 'w') as f:
        json.dump(summary, f, indent=2)
    
    print(f"\nAll outputs saved to {OUTPUT_DIR}")
    print("Done.")


if __name__ == '__main__':
    main()
