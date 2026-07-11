"""
intraday_ml_streaming_features.py
====================================
H3: Machine Learning on Streaming Features for Intraday Daily Max Temp Prediction.

This tests whether Ridge regression on streaming features (hourly temperature
observations, rate-of-change, meteo features) can predict daily max temperature
at intraday horizons better than the T-24h GFS+ICON hourly-to-daily ensemble,
and whether this translates to a tradeable EV pipeline edge.

Three phases:
  Phase 1: Feature construction — build the streaming feature matrix
  Phase 2: Ridge prediction — train Ridge on 120d rolling windows, report MAE
           vs the T-24h GFS+ICON ensemble daily max baseline
  Phase 3: EV pipeline bracket selection change estimate

Usage:
  uv run python scripts/research/intraday_ml_streaming_features.py

Output:
  reports/research/intraday_ml_streaming_features/
    - research_brief.md, source_register.md (pre-existing)
    - streaming_features.csv
    - ridge_predictions.csv
    - per_city_mae.csv
    - bracket_selection_change.csv
    - summary_results.json
    - analysis_report.md
"""

import pandas as pd
import numpy as np
import json
import os
import sys
import csv
import warnings
from pathlib import Path
from datetime import datetime, timedelta
from collections import defaultdict
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, r2_score

warnings.filterwarnings('ignore')

ROOT = Path(__file__).resolve().parent.parent.parent

# Paths
OBS_FILE = ROOT / "reports" / "research" / "intraday_metar_spike_trading" / "hourly_obs_all_cities.csv"
MARKET_FILE = ROOT / "data" / "processed" / "kalshi_allcities_t24h_2026_with_ground_truth.csv"
METEOP_DIR = ROOT / "data" / "openmeteo"
ENSEMBLE_DIR = ROOT / "data" / "external" / "ensemble_hourly"
OUTPUT_DIR = ROOT / "reports" / "research" / "intraday_ml_streaming_features"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# 13 core KXHIGH cities (matches ensemble_hourly station naming)
CORE_CITIES = {
    "KLAX": "Los Angeles", "KNYC": "New York City", "KATL": "Atlanta",
    "KMIA": "Miami", "KPHX": "Phoenix", "KSFO": "San Francisco",
    "KHOU": "Houston", "KSEA": "Seattle", "KDCA": "Washington DC",
    "KBOS": "Boston", "KORD": "Chicago", "KPHL": "Philadelphia",
    "KDEN": "Denver",
}


def load_observations():
    """Load hourly temperature observations for all 13 core cities."""
    print("=" * 60)
    print("Phase 1: Load and prepare data")
    print("=" * 60)

    df = pd.read_csv(OBS_FILE)
    df['datetime_utc'] = pd.to_datetime(df['datetime_utc'])
    df['date_utc'] = pd.to_datetime(df['datetime_utc']).dt.date
    df['hour_utc'] = pd.to_datetime(df['datetime_utc']).dt.hour

    print(f"Loaded {len(df):,} hourly observations")
    print(f"Date range: {df['datetime_utc'].min()} to {df['datetime_utc'].max()}")
    print(f"Cities: {df['city_name'].nunique()}")

    return df


def load_ensemble_baseline():
    """
    Load hourly ensemble data for all core cities.
    Compute daily max ensemble prediction = max(hourly ensemble_mean) per day.
    This is the T-24h baseline that H3 must improve upon.
    """
    print("\nLoading ensemble baseline (T-24h GFS+ICON hourly-derived daily max)...")

    daily_max = {}
    for station in CORE_CITIES:
        path = ENSEMBLE_DIR / f"ensemble_{station}_hourly.csv"
        if not path.exists():
            continue
        df = pd.read_csv(path)
        df['datetime'] = pd.to_datetime(df['datetime'])
        df['date'] = df['datetime'].dt.date
        # For each day, compute max of hourly ensemble_mean_f
        # This is the hourly-to-daily improvement from the v109 finding
        daily = df.groupby('date')['ensemble_mean_f'].max().to_dict()
        for date, val in daily.items():
            daily_max[(station, date)] = val

    print(f"Loaded ensemble daily max for {len(daily_max)} city-date pairs")
    return daily_max


def load_market_data():
    """Load T-24h market data with ground truth."""
    df = pd.read_csv(MARKET_FILE)
    df['event_date'] = pd.to_datetime(df['event_date']).dt.date
    print(f"Loaded {len(df):,} market events")
    print(f"Date range: {min(df['event_date'])} to {max(df['event_date'])}")
    print(f"Cities: {df['nws_station'].nunique()}")
    return df


def load_meteo_features(station):
    """Load daily meteo features for a city."""
    path = METEOP_DIR / f"{station}_hourly_features.csv"
    if not path.exists():
        return None
    df = pd.read_csv(path)
    df['date'] = pd.to_datetime(df['date']).dt.date
    return df


def extract_streaming_features(obs_df, city_name, target_date):
    """
    Extract streaming observation features before the target settlement date.
    For daily max settling around 08Z the next morning:
    - T-8h obs at ~00Z (midnight local, 8h before ~08Z settlement)
    - T-12h obs at ~20Z
    - T-16h obs at ~16Z
    """
    target = pd.to_datetime(target_date) if isinstance(target_date, str) else pd.Timestamp(target_date)

    # Map settlement to ~08Z target_date
    settlement_time = target + pd.Timedelta(hours=8)  # 08Z

    # Extract obs at various times before settlement
    features = {}
    target_times = {
        'obs_tminus8h': settlement_time - pd.Timedelta(hours=8),    # 00Z target day
        'obs_tminus12h': settlement_time - pd.Timedelta(hours=12),  # 20Z previous day
        'obs_tminus16h': settlement_time - pd.Timedelta(hours=16),  # 16Z previous day
        'obs_tminus20h': settlement_time - pd.Timedelta(hours=20),  # 12Z previous day
        'obs_tminus24h': settlement_time - pd.Timedelta(hours=24),  # 08Z previous day
    }

    city_obs = obs_df[obs_df['city_name'] == city_name].copy()

    for feat_name, target_time in target_times.items():
        time_diff = (city_obs['datetime_utc'] - target_time).abs()
        if time_diff.min() <= pd.Timedelta(hours=2):
            idx = time_diff.idxmin()
            features[feat_name] = city_obs.loc[idx, 'temp_f']
        else:
            features[feat_name] = np.nan

    # Rate of change features
    for pair_name, later, earlier in [
        ('dT_dt_8to12', 'obs_tminus8h', 'obs_tminus12h'),
        ('dT_dt_12to16', 'obs_tminus12h', 'obs_tminus16h'),
        ('dT_dt_16to20', 'obs_tminus16h', 'obs_tminus20h'),
    ]:
        l = features.get(later, np.nan)
        e = features.get(earlier, np.nan)
        features[pair_name] = l - e if (not np.isnan(l) and not np.isnan(e)) else np.nan

    return features


def build_feature_matrix(obs_df, market_df, ensemble_baseline, meteo_dfs):
    """
    Build full feature matrix: for each core-city event, extract streaming obs
    features + meteo features + baseline ensemble prediction.
    """
    print("\nBuilding feature matrix...")

    rows = []
    skipped = {'obs': 0, 'meteo': 0, 'ground_truth': 0, 'ensemble': 0}

    for _, event in market_df.iterrows():
        station = event['nws_station']
        event_date = event['event_date']
        actual_temp = event['actual_temp']

        if station not in CORE_CITIES:
            continue

        # Skip events without ground truth
        if pd.isna(actual_temp) or actual_temp <= 0:
            skipped['ground_truth'] += 1
            continue

        city_name = CORE_CITIES[station]

        # Get baseline ensemble daily max
        baseline_temp = ensemble_baseline.get((station, event_date), np.nan)
        if pd.isna(baseline_temp):
            skipped['ensemble'] += 1
            continue

        # Extract streaming obs features
        obs_feats = extract_streaming_features(obs_df, city_name, event_date)

        # At least T-8h obs must exist
        if np.isnan(obs_feats.get('obs_tminus8h', np.nan)):
            skipped['obs'] += 1
            continue

        # Meteo features for target date
        meteo = meteo_dfs.get(station)
        meteo_feats = {}
        if meteo is not None:
            meteo_row = meteo[meteo['date'] == event_date]
            if len(meteo_row) > 0:
                mf = meteo_row.iloc[0]
                meteo_feats = {
                    'morning_temp_f': mf.get('morning_temp_f', np.nan),
                    'morning_rh': mf.get('morning_rh', np.nan),
                    'afternoon_rh': mf.get('afternoon_rh', np.nan),
                    'cloud_mean_pct': mf.get('cloud_mean_pct', np.nan),
                    'marine_suppression': mf.get('marine_suppression', np.nan),
                    'wind_speed_mean_mph': mf.get('wind_speed_mean_mph', np.nan),
                    'pressure_mean_hpa': mf.get('pressure_mean_hpa', np.nan),
                }
            else:
                skipped['meteo'] += 1
        else:
            skipped['meteo'] += 1

        row = {
            'station': station,
            'city_name': city_name,
            'event_date': event_date,
            'actual_temp': actual_temp,
            'baseline_ensemble_temp': baseline_temp,
            # Streaming obs features
            'obs_tminus8h': obs_feats.get('obs_tminus8h', np.nan),
            'obs_tminus12h': obs_feats.get('obs_tminus12h', np.nan),
            'obs_tminus16h': obs_feats.get('obs_tminus16h', np.nan),
            'obs_tminus20h': obs_feats.get('obs_tminus20h', np.nan),
            'dT_dt_8to12': obs_feats.get('dT_dt_8to12', np.nan),
            'dT_dt_12to16': obs_feats.get('dT_dt_12to16', np.nan),
            'dT_dt_16to20': obs_feats.get('dT_dt_16to20', np.nan),
            # Meteo features (from daily computation)
            **meteo_feats,
            # Market obs as additional validation
            't24h_midpoint': event.get('t24h_midpoint', np.nan),
        }
        rows.append(row)

    df = pd.DataFrame(rows)
    print(f"Built feature matrix: {len(df):,} events")
    for k, v in skipped.items():
        if v > 0:
            print(f"  Skipped ({k}): {v}")

    # Quick stats on baseline
    baseline_mae = mean_absolute_error(df['actual_temp'], df['baseline_ensemble_temp'])
    print(f"\nEnsemble baseline overall MAE: {baseline_mae:.3f}°F ({len(df)} events)")

    return df


def run_ridge_analysis(df_stream):
    """
    Phase 2: Ridge regression on streaming features.
    Walk-forward: train first 120d, test next 30d, slide by 30d.
    Full OOS: train Jan-May, test June.
    """
    print("\n" + "=" * 60)
    print("Phase 2: Ridge prediction on streaming features")
    print("=" * 60)

    # Feature columns
    streaming_cols = [
        'obs_tminus8h', 'obs_tminus12h', 'obs_tminus16h', 'obs_tminus20h',
        'dT_dt_8to12', 'dT_dt_12to16', 'dT_dt_16to20',
    ]
    meteo_cols = [
        'morning_temp_f', 'morning_rh', 'afternoon_rh',
        'cloud_mean_pct', 'marine_suppression', 'wind_speed_mean_mph',
        'pressure_mean_hpa',
    ]

    # Also test streaming-only subset
    streaming_only = streaming_cols

    per_city_results = []
    all_predictions = []

    for station in CORE_CITIES:
        df_city = df_stream[df_stream['station'] == station].copy()
        df_city = df_city.sort_values('event_date').reset_index(drop=True)

        if len(df_city) < 60:
            print(f"  {station}: too few rows ({len(df_city)}), skipping")
            continue

        # Test multiple feature variants
        variants = {
            'streaming_only': streaming_only,
            'streaming_plus_meteo': streaming_cols + [c for c in meteo_cols if c in df_city.columns],
        }

        city_results = {'station': station, 'city_name': CORE_CITIES[station], 'n_events': len(df_city)}

        for variant_name, feat_cols in variants.items():
            # Filter to available columns with data
            avail = [c for c in feat_cols if c in df_city.columns]
            X_raw = df_city[avail].values
            y = df_city['actual_temp'].values
            dates = df_city['event_date'].values

            # Walk-forward: 120d train, 30d test
            unique_dates = sorted(df_city['event_date'].unique())
            wf_preds = []
            i = 0
            while i + 120 + 30 <= len(unique_dates):
                train_end_idx = i + 120
                test_start_idx = train_end_idx
                test_end_idx = test_start_idx + 30

                train_dates = set(unique_dates[i:train_end_idx])
                test_dates = set(unique_dates[test_start_idx:test_end_idx])

                train_mask = df_city['event_date'].isin(train_dates)
                test_mask = df_city['event_date'].isin(test_dates)

                X_train = df_city.loc[train_mask, avail].values
                y_train = df_city.loc[train_mask, 'actual_temp'].values
                X_test = df_city.loc[test_mask, avail].values
                y_test = df_city.loc[test_mask, 'actual_temp'].values

                if len(X_train) < 30 or len(X_test) < 5:
                    i += 30
                    continue

                # Impute NaN with median of training column
                from sklearn.impute import SimpleImputer
                imputer = SimpleImputer(strategy='median')
                X_train_imp = imputer.fit_transform(X_train)
                X_test_imp = imputer.transform(X_test)

                ridge = Ridge(alpha=1.0)
                ridge.fit(X_train_imp, y_train)
                y_pred = ridge.predict(X_test_imp)

                for j in range(len(y_test)):
                    wf_preds.append({
                        'station': station,
                        'event_date': df_city.loc[test_mask.index[j], 'event_date'],
                        'actual_temp': y_test[j],
                        'pred_temp': y_pred[j],
                        'variant': variant_name,
                    })
                    all_predictions.append(wf_preds[-1])

                i += 30

            # Full OOS: train Jan-May, test June
            split_date = pd.Timestamp('2026-06-01').date()
            train_oos = df_city[df_city['event_date'] <= split_date]
            test_oos = df_city[df_city['event_date'] > split_date]

            oos_mae = np.nan
            wf_mae = np.nan
            if len(wf_preds) > 0:
                wf_mae = mean_absolute_error(
                    [p['actual_temp'] for p in wf_preds],
                    [p['pred_temp'] for p in wf_preds]
                )
            if len(train_oos) >= 30 and len(test_oos) >= 5:
                X_train = train_oos[avail].values
                y_train = train_oos['actual_temp'].values
                X_test_oos = test_oos[avail].values
                y_test = test_oos['actual_temp'].values
                # Impute NaN in OOS path too
                from sklearn.impute import SimpleImputer
                imp = SimpleImputer(strategy='median')
                X_train_imp = imp.fit_transform(X_train)
                X_test_imp = imp.transform(X_test_oos)
                ridge = Ridge(alpha=1.0)
                ridge.fit(X_train_imp, y_train)
                y_pred = ridge.predict(X_test_imp)
                oos_mae = mean_absolute_error(y_test, y_pred)

            city_results[f'{variant_name}_wf_mae'] = wf_mae
            city_results[f'{variant_name}_oos_mae'] = oos_mae

        # Baseline ensemble MAE for comparison
        baseline_mae = mean_absolute_error(
            df_city['actual_temp'], df_city['baseline_ensemble_temp']
        )
        city_results['baseline_ensemble_mae'] = baseline_mae

        # Delta for streaming_only variant
        s_wf = city_results.get('streaming_only_wf_mae', np.nan)
        if not np.isnan(s_wf):
            city_results['streaming_delta_vs_baseline'] = baseline_mae - s_wf
        else:
            city_results['streaming_delta_vs_baseline'] = np.nan

        per_city_results.append(city_results)

        delta = city_results.get('streaming_delta_vs_baseline', np.nan)
        delta_str = f"{delta:+.4f}" if not np.isnan(delta) else "N/A"
        s_mae = city_results.get('streaming_only_wf_mae', np.nan)
        s_mae_str = f"{s_mae:.3f}" if not np.isnan(s_mae) else "N/A"
        print(f"  {station} ({CORE_CITIES[station]:20s}): {len(df_city):3d} events | "
              f"Stream MAE={s_mae_str}°F | Baseline={baseline_mae:.3f}°F | Δ={delta_str}°F")

    df_results = pd.DataFrame(per_city_results)
    df_results.to_csv(OUTPUT_DIR / "per_city_mae.csv", index=False)

    df_preds = pd.DataFrame(all_predictions)
    if len(df_preds) > 0:
        df_preds.to_csv(OUTPUT_DIR / "ridge_predictions.csv", index=False)

    print(f"\nSaved per-city results to {OUTPUT_DIR / 'per_city_mae.csv'}")
    print(f"Saved predictions to {OUTPUT_DIR / 'ridge_predictions.csv'}")

    return df_results, all_predictions


def estimate_bracket_selection_change(df_stream, predictions):
    """
    Phase 3: Estimate bracket selection change vs baseline ensemble.
    Uses the streaming_only variant predictions.
    """
    print("\n" + "=" * 60)
    print("Phase 3: Bracket selection change")
    print("=" * 60)

    # Build prediction lookup
    pred_lookup = {}
    for p in predictions:
        if p['variant'] == 'streaming_only':
            key = (p['station'], p['event_date'])
            pred_lookup[key] = p['pred_temp']

    # For each city, compare bracket selected by baseline vs streaming-Ridge
    # KXHIGH brackets have ~1-2°F spacing. Use 2°F as conservative spacing
    BRACKET_SPACING = 2.0

    changes = 0
    total = 0
    per_city_changes = {}

    for _, event in df_stream.iterrows():
        station = event['station']
        edate = event['event_date']

        baseline_temp = event['baseline_ensemble_temp']
        ridge_temp = pred_lookup.get((station, edate))

        if pd.isna(baseline_temp) or ridge_temp is None or pd.isna(ridge_temp):
            continue

        total += 1
        # Which bracket would each prediction select?
        # For a "greater" bracket: bracket index = floor(temp / spacing) * spacing
        # This maps temp -> nearest bracket boundary below
        base_bracket = int(baseline_temp / BRACKET_SPACING)
        ridge_bracket = int(ridge_temp / BRACKET_SPACING)

        changed = base_bracket != ridge_bracket
        if changed:
            changes += 1

        if station not in per_city_changes:
            per_city_changes[station] = {'total': 0, 'changes': 0}
        per_city_changes[station]['total'] += 1
        if changed:
            per_city_changes[station]['changes'] += 1

    change_rate = changes / total * 100 if total > 0 else 0
    print(f"Overall bracket selection change: {changes}/{total} = {change_rate:.1f}%")
    print(f"  Threshold: 5%")
    print(f"  Pass: {'YES' if change_rate >= 5 else 'NO'}")

    # Per-city breakdown
    print("\nPer-city bracket selection change:")
    cities_pass = 0
    for station in sorted(per_city_changes.keys()):
        d = per_city_changes[station]
        rate = d['changes'] / d['total'] * 100 if d['total'] > 0 else 0
        if rate >= 5:
            cities_pass += 1
        print(f"  {station}: {d['changes']}/{d['total']} = {rate:.1f}% {'PASS' if rate >= 5 else ''}")

    print(f"\nCities with ≥5% change: {cities_pass}/{len(per_city_changes)}")

    # Save
    with open(OUTPUT_DIR / "bracket_selection_change.csv", 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['station', 'total_events', 'changes', 'change_rate_pct'])
        for station in sorted(per_city_changes.keys()):
            d = per_city_changes[station]
            w.writerow([station, d['total'], d['changes'],
                        round(d['changes'] / d['total'] * 100, 2)])

    return change_rate, changes, total


def main():
    print("=" * 60)
    print("H3: Intraday ML on Streaming Features")
    print("=" * 60)

    # Load all data
    obs_df = load_observations()
    ensemble_baseline = load_ensemble_baseline()
    market_df = load_market_data()

    meteo_dfs = {}
    for station in CORE_CITIES:
        mdf = load_meteo_features(station)
        if mdf is not None:
            meteo_dfs[station] = mdf
    print(f"Loaded meteo features for {len(meteo_dfs)} cities")

    # Build feature matrix
    df_stream = build_feature_matrix(obs_df, market_df, ensemble_baseline, meteo_dfs)
    df_stream.to_csv(OUTPUT_DIR / "streaming_features.csv", index=False)
    print(f"Saved feature matrix to {OUTPUT_DIR / 'streaming_features.csv'}")

    # Phase 2: Ridge analysis
    df_results, predictions = run_ridge_analysis(df_stream)

    # Phase 3: Bracket selection change
    change_rate, changes, total = estimate_bracket_selection_change(df_stream, predictions)

    # Final summary
    print("\n" + "=" * 60)
    print("FALSIFICATION CRITERIA")
    print("=" * 60)

    # C1: ≥5 cities improve by ≥0.05°F
    valid_results = df_results[~df_results['streaming_delta_vs_baseline'].isna()]
    n_improving = len(valid_results[valid_results['streaming_delta_vs_baseline'] >= 0.05])
    n_degrading = len(valid_results[valid_results['streaming_delta_vs_baseline'] < 0])
    mean_delta = valid_results['streaming_delta_vs_baseline'].mean() if len(valid_results) > 0 else np.nan

    print(f"\nC1 — Accuracy improvement (≥5/13 cities ≥0.05°F)")
    print(f"  Cities improving ≥0.05°F: {n_improving}/{len(valid_results)}")
    print(f"  Cities degrading: {n_degrading}/{len(valid_results)}")
    print(f"  Mean ΔMAE vs baseline: {mean_delta:+.4f}°F")
    c1 = n_improving >= 5
    print(f"  {'PASS' if c1 else 'FAIL'}")

    # C2: ≥5% bracket selection change
    print(f"\nC2 — Bracket selection change (≥5%)")
    c2 = change_rate >= 5
    print(f"  Change rate: {change_rate:.1f}%")
    print(f"  {'PASS' if c2 else 'FAIL'}")

    # C3: Correlation with actual temps
    if len(predictions) > 0:
        stream_preds = [p for p in predictions if p['variant'] == 'streaming_only']
        if len(stream_preds) > 0:
            corr = np.corrcoef(
                [p['actual_temp'] for p in stream_preds],
                [p['pred_temp'] for p in stream_preds]
            )[0, 1]
            print(f"\nC3 — Directional agreement (r > 0.90)")
            print(f"  Correlation with actual: r = {corr:.4f}")
            print(f"  {'PASS' if corr > 0.90 else 'FAIL'}")

    # Summary JSON
    summary = {
        'mode': 'New Direction',
        'hypothesis': 'H3: ML on streaming features for intraday daily max prediction',
        'n_total_events': len(df_stream),
        'n_cities_analyzed': len(valid_results),
        'n_cities_improving_0_05f': n_improving,
        'n_cities_degrading': n_degrading,
        'mean_delta_mae_f': float(mean_delta) if not np.isnan(mean_delta) else None,
        'bracket_selection_change_pct': change_rate,
        'C1_accuracy_improvement': bool(c1),
        'C2_bracket_selection_change': bool(c2),
    }

    with open(OUTPUT_DIR / "summary_results.json", 'w') as f:
        json.dump(summary, f, indent=2, default=str)

    print(f"\nSummary saved to {OUTPUT_DIR / 'summary_results.json'}")


if __name__ == '__main__':
    main()
