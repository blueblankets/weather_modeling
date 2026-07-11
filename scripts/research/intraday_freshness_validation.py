"""
intraday_freshness_validation.py
==================================
Three-phase validation of intraday fresh model forecasts for KXHIGH EV pipeline.

Phase 1: Do fresher forecasts differ from T-24h at the temperature-prediction level?
Phase 2: Do fresher forecasts change EV bracket selection?
Phase 3: Do fresher forecasts improve EV pipeline PnL?

Methodology (Phase 1, corrected):
- Compare the FRESHEST available HRRR daily_max against the STALE HRRR daily_max
  (the latest run available before T-24h).
- The "baseline" uses the latest HRRR daily_max that was available at ~T-24h (before
  the T-24h market close time).
- The "fresh" uses the latest available HRRR daily_max from any model run.
- This isolates the freshness effect: same model (HRRR), different init times.

Usage:
  .venv/Scripts/python.exe scripts/research/intraday_freshness_validation.py

Output:
  reports/research/intraday_freshness_validation/
    phase1_delta_stats.csv
    phase2_bracket_comparison.csv
    phase3_pnl_results.csv
    analysis_report.md
    summary_results.json
"""

import csv
import json
import sys
import math
import time
from pathlib import Path
from collections import defaultdict, Counter
from datetime import datetime, timedelta

ROOT = Path(__file__).resolve().parent.parent.parent
DATA = ROOT / "data"
MERGED_DIR = DATA / "processed" / "merged_1min"
CANONICAL_PATH = DATA / "intraday_weather_model_backfill" / "canonical_snapshots.csv"
OUTPUT_DIR = ROOT / "reports" / "research" / "intraday_freshness_validation"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# 13 core KXHIGH cities (series ticker -> nws_station)
CORE_CITIES = {
    "KXHIGHLAX": "KLAX",
    "KXHIGHNY": "KNYC",
    "KXHIGHATL": "KATL",
    "KXHIGHCHI": "KORD",
    "KXHIGHTSFO": "KSFO",
    "KXHIGHDEN": "KDEN",
    "KXHIGHSEA": "KSEA",
    "KXHIGHMIA": "KMIA",
    "KXHIGHBOS": "KBOS",
    "KXHIGHDCA": "KDCA",
    "KXHIGHPHIL": "KPHL",
    "KXHIGHTHOU": "KHOU",
    "KXHIGHTPHX": "KPHX",
}
STATION_TO_SERIES = {v: k for k, v in CORE_CITIES.items()}
SERIES_FILE_MAP = {
    "KXHIGHLAX": "KXHIGHLAX_merged.csv",
    "KXHIGHNY": "KXHIGHNY_merged.csv",
    "KXHIGHATL": "KXHIGHTATL_merged.csv",
    "KXHIGHCHI": "KXHIGHCHI_merged.csv",
    "KXHIGHTSFO": "KXHIGHTSFO_merged.csv",
    "KXHIGHDEN": "KXHIGHDEN_merged.csv",
    "KXHIGHSEA": "KXHIGHTSEA_merged.csv",
    "KXHIGHMIA": "KXHIGHMIA_merged.csv",
    "KXHIGHBOS": "KXHIGHTBOS_merged.csv",
    "KXHIGHDCA": "KXHIGHTDC_merged.csv",
    "KXHIGHPHIL": "KXHIGHPHIL_merged.csv",
    "KXHIGHTHOU": "KXHIGHTHOU_merged.csv",
    "KXHIGHTPHX": "KXHIGHTPHX_merged.csv",
}


def load_canonical_hrrr_all():
    """
    Load ALL canonical HRRR snapshots (not just the freshest per date).
    
    Returns: dict[(station, target_date)] -> list of {
        'daily_max_f': float,
        'model_init_time': str (ISO),
        'model_availability_time': str (ISO),
        'forecast_horizon_hour': int,
    }
    Sorted by model_init_time ascending (oldest first).
    """
    all_snapshots = defaultdict(list)
    stations_found = set()
    dates_found = set()

    with open(CANONICAL_PATH) as f:
        reader = csv.DictReader(f)
        for row in reader:
            model = row['model_key']
            if model != 'hrrr_conus':
                continue

            station = row['station']
            target_date = row['target_date_utc'][:10]
            daily_max = row.get('daily_max_temp_f_for_target_date', '')
            if not daily_max or daily_max == '':
                continue
            try:
                daily_max_f = float(daily_max)
            except (ValueError, TypeError):
                continue

            init_time = row['model_init_time_utc']
            avail_time = row.get('model_availability_time_utc', '')

            key = (station, target_date)
            all_snapshots[key].append({
                'daily_max_f': daily_max_f,
                'model_init_time': init_time,
                'model_availability_time': avail_time,
                'forecast_horizon_hour': int(row.get('forecast_horizon_hour', '0') or 0),
            })
            stations_found.add(station)
            dates_found.add(target_date)

    # Sort each list by init time ascending
    for key in all_snapshots:
        all_snapshots[key].sort(key=lambda x: x['model_init_time'])

    print(f"[Phase 0] Loaded ALL HRRR snapshots: {sum(len(v) for v in all_snapshots.values())} entries")
    print(f"[Phase 0]   (station,date) pairs: {len(all_snapshots)}")
    print(f"[Phase 0]   Stations: {len(stations_found)}")
    print(f"[Phase 0]   Dates: {len(dates_found)} range: {min(dates_found)} to {max(dates_found)}")
    return all_snapshots


def get_stale_and_fresh_hrrr(all_snapshots):
    """
    For each (station, target_date), find:
    - stale: latest HRRR run available BEFORE T-24h (model_availability_time < target_date - 24h)
    - fresh: the LATEST available HRRR run overall (any init time)
    
    T-24h for a next-day settlement event is approximately 08:00 UTC on the
    day before the target date. HRRR availability lag ~105 min.
    
    Returns: dict[(station, target_date)] -> {
        'stale_daily_max_f': float or None,
        'fresh_daily_max_f': float,
        'stale_init_time': str or None,
        'fresh_init_time': str,
        'n_runs_total': int,
    }
    """
    result = {}
    
    for (station, target_date), snapshots in all_snapshots.items():
        # Target date settlement typically ~04:00 UTC next day.
        # T-24h means ~04:00 UTC on the target_date day.
        # Wait - KXHIGH settlement is for the target_date's daily max.
        # The market closes at ~04:00 UTC on the target date (the event date).
        # T-24h is ~04:00 UTC on TARGET_DATE - 1 day.
        # 
        # Actually, from the merged_1min data, the T-24h candle timestamp is
        # typically around 08:00 UTC on the day BEFORE target_date.
        # So T-24h ≈ target_date - 1 day at 08:00 UTC.
        # But this varies by city (some candles start at 07:59, some at 09:01).
        
        # For simplicity: stale = the latest available model init time that
        # has availability before T-24h target.
        # The canonical data has init times like 2026-04-23T00:00:00Z with
        # availability at 2026-04-23T01:45:00Z (105 min lag).
        # For an event on 2026-04-23, T-24h is 2026-04-22 at ~08:00 UTC.
        
        # Parse target_date
        td = datetime.strptime(target_date, '%Y-%m-%d')
        t24h_cutoff = td - timedelta(hours=16)  # T-24h is ~16h before target date midnight? 
                                                # Actually let me use a simpler method.
        
        # KXHIGH events: settlement ~ 04:00 UTC on target_date.
        # T-24h snapshot: ~ 04:00 UTC on target_date - 1 day
        # The first candle in merged data is around 08:00 UTC on the day before target_date.
        # So T-24h ≈ target_date - 1 at 08:00 UTC.
        t24h_approx = td.replace(hour=8, minute=0, second=0) - timedelta(days=1)
        
        # Find the latest available stale run
        stale = None
        stale_init = None
        fresh = None
        fresh_init = None
        
        for snap in snapshots:
            init = snap['model_init_time']
            try:
                init_dt = datetime.strptime(init[:19], '%Y-%m-%dT%H:%M:%S')
            except ValueError:
                try:
                    init_dt = datetime.strptime(init[:16], '%Y-%m-%dT%H:%M')
                except ValueError:
                    continue
            
            # Availability: use model_availability_time if present, else init + 105 min
            avail = snap['model_availability_time']
            if avail:
                try:
                    avail_dt = datetime.strptime(avail[:19], '%Y-%m-%dT%H:%M:%S')
                except ValueError:
                    avail_dt = init_dt + timedelta(minutes=105)
            else:
                avail_dt = init_dt + timedelta(minutes=105)
            
            # Stale: available before T-24h cutoff
            if avail_dt <= t24h_approx:
                stale = snap['daily_max_f']
                stale_init = init
            
            # Fresh: always track the latest
            if fresh is None or init > fresh_init:
                fresh = snap['daily_max_f']
                fresh_init = init
        
        if fresh is not None:
            result[(station, target_date)] = {
                'stale_daily_max_f': stale,
                'fresh_daily_max_f': fresh,
                'stale_init_time': stale_init,
                'fresh_init_time': fresh_init,
                'n_runs_total': len(snapshots),
            }
    
    print(f"[Phase 0] Stale/fresh pairs computed: {len(result)}")
    n_with_stale = sum(1 for v in result.values() if v['stale_daily_max_f'] is not None)
    print(f"[Phase 0]   Pairs with both stale and fresh: {n_with_stale}")
    return result


def phase1_delta_analysis(stale_fresh_pairs):
    """
    Phase 1: Compare fresh HRRR daily_max against stale HRRR daily_max.
    
    For each (station, date) where both exist:
    - delta = fresh_daily_max - stale_daily_max
    - Mean absolute delta
    - Fraction of |delta| > 1F, 2F, 5F
    """
    rows = []
    station_deltas = defaultdict(list)
    
    for (station, target_date), rec in stale_fresh_pairs.items():
        if rec['stale_daily_max_f'] is None:
            continue
        
        fresh_temp = rec['fresh_daily_max_f']
        stale_temp = rec['stale_daily_max_f']
        delta = fresh_temp - stale_temp
        
        rows.append({
            'station': station,
            'series': STATION_TO_SERIES.get(station, ''),
            'event_date': target_date,
            'fresh_daily_max_f': fresh_temp,
            'stale_daily_max_f': stale_temp,
            'delta_f': delta,
            'abs_delta_f': abs(delta),
            'fresh_init_time': rec['fresh_init_time'],
            'stale_init_time': rec['stale_init_time'] or '',
            'n_runs_total': rec['n_runs_total'],
        })
        station_deltas[station].append(delta)
    
    # Save phase1 results
    outpath = OUTPUT_DIR / 'phase1_delta_stats.csv'
    with open(outpath, 'w', newline='') as f:
        if rows:
            writer = csv.DictWriter(f, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
    
    n = len(rows)
    if n == 0:
        print("\n[Phase 1] ERROR: No data points with both stale and fresh.")
        return rows, {}
    
    all_deltas = [r['delta_f'] for r in rows]
    all_abs = [r['abs_delta_f'] for r in rows]
    
    mean_abs = sum(all_abs) / n
    mean_delta = sum(all_deltas) / n
    frac_gt_1 = sum(1 for d in all_abs if d >= 1.0) / n
    frac_gt_2 = sum(1 for d in all_abs if d >= 2.0) / n
    frac_gt_5 = sum(1 for d in all_abs if d >= 5.0) / n
    
    # Per-city stats
    city_stats = {}
    for station, deltas in sorted(station_deltas.items()):
        nd = len(deltas)
        md = sum(deltas) / nd
        mad = sum(abs(d) for d in deltas) / nd
        f1 = sum(1 for d in deltas if abs(d) >= 1.0) / nd
        series = STATION_TO_SERIES.get(station, '?')
        city_stats[series] = {
            'station': station,
            'n': nd,
            'mean_delta': round(md, 4),
            'mean_abs_delta': round(mad, 4),
            'frac_gt_1F': round(f1, 4),
        }
    
    result = {
        'n_pairs': n,
        'n_cities': len(station_deltas),
        'mean_abs_delta_f': round(mean_abs, 4),
        'mean_delta_f': round(mean_delta, 4),
        'frac_gt_1F': round(frac_gt_1, 4),
        'frac_gt_2F': round(frac_gt_2, 4),
        'frac_gt_5F': round(frac_gt_5, 4),
        'min_abs_delta': round(min(all_abs), 4),
        'max_abs_delta': round(max(all_abs), 4),
        'pass_threshold_1': mean_abs >= 0.5,
        'pass_threshold_2': frac_gt_1 >= 0.20,
        'phase1_pass': mean_abs >= 0.5 or frac_gt_1 >= 0.20,
    }
    
    print(f"\n[Phase 1] Results:")
    print(f"  N pairs (stale + fresh available): {n}")
    print(f"  Mean |delta|: {result['mean_abs_delta_f']:.4f}F")
    print(f"  Mean delta: {result['mean_delta_f']:.4f}F")
    print(f"  Frac >1F: {result['frac_gt_1F']:.1%}")
    print(f"  Frac >2F: {result['frac_gt_2F']:.1%}")
    print(f"  Frac >5F: {result['frac_gt_5F']:.1%}")
    print(f"  |delta| range: [{result['min_abs_delta']:.1f}, {result['max_abs_delta']:.1f}]")
    print(f"  Threshold 1 (mean |delta| >= 0.5F): {result['pass_threshold_1']}")
    print(f"  Threshold 2 (frac >1F >= 20%): {result['pass_threshold_2']}")
    print(f"  PHASE 1 PASS: {result['phase1_pass']}")
    
    return rows, city_stats


def phase1_comparison_with_actual(stale_fresh_pairs, all_snapshots):
    """Compare both stale and fresh HRRR against actual ground truth temperatures."""
    # Load actual temps
    actual = {}
    gt_path = DATA / "processed" / "kalshi_allcities_t24h_2026_with_ground_truth.csv"
    with open(gt_path) as f:
        reader = csv.DictReader(f)
        for row in reader:
            station = row.get('nws_station', '')
            event_date = row['event_date']
            at = row.get('actual_temp', '')
            if at and at != '':
                try:
                    at_f = float(at)
                    key = (station, event_date)
                    if key not in actual:
                        actual[key] = at_f
                except:
                    pass
    
    accuracy_rows = []
    for (station, target_date), rec in stale_fresh_pairs.items():
        key = (station, target_date)
        if key not in actual:
            continue
        actual_temp = actual[key]
        
        error_fresh = abs(rec['fresh_daily_max_f'] - actual_temp)
        error_stale = abs(rec['stale_daily_max_f'] - actual_temp) if rec['stale_daily_max_f'] is not None else None
        
        accuracy_rows.append({
            'station': station,
            'event_date': target_date,
            'actual_temp_f': actual_temp,
            'fresh_daily_max_f': rec['fresh_daily_max_f'],
            'stale_daily_max_f': rec['stale_daily_max_f'],
            'fresh_abs_error': error_fresh,
            'stale_abs_error': error_stale,
            'fresh_init_time': rec['fresh_init_time'],
            'stale_init_time': rec['stale_init_time'] or '',
        })
    
    n = len(accuracy_rows)
    if n == 0:
        return
    
    avg_fresh_error = sum(r['fresh_abs_error'] for r in accuracy_rows) / n
    
    # Only count stale errors when stale data exists
    stale_rows = [r for r in accuracy_rows if r['stale_abs_error'] is not None]
    if stale_rows:
        avg_stale_error = sum(r['stale_abs_error'] for r in stale_rows) / len(stale_rows)
        print(f"\n[Phase 1 - Accuracy Check]")
        print(f"  N with actual temps: {n}")
        print(f"  Mean fresh HRRR abs error: {avg_fresh_error:.2f}F")
        print(f"  Mean stale HRRR abs error: {avg_stale_error:.2f}F (n={len(stale_rows)})")
        improvement = avg_stale_error - avg_fresh_error
        print(f"  Fresh HRRR improvement: {improvement:+.2f}F")
    else:
        print(f"\n[Phase 1 - Accuracy Check]")
        print(f"  N with actual temps: {n}")
        print(f"  Mean fresh HRRR abs error: {avg_fresh_error:.2f}F")
    
    # Save accuracy comparison
    acc_path = OUTPUT_DIR / 'phase1_accuracy_comparison.csv'
    with open(acc_path, 'w', newline='') as f:
        if accuracy_rows:
            writer = csv.DictWriter(f, fieldnames=accuracy_rows[0].keys())
            writer.writeheader()
            writer.writerows(accuracy_rows)
    print(f"[Phase 1] Accuracy comparison saved to {acc_path}")


def main():
    print("=" * 70)
    print("Intraday Freshness Validation - Phase 1 (Corrected)")
    print("=" * 70)
    start = time.time()
    
    # Load all HRRR snapshots
    print("\n--- Phase 0: Loading Data ---")
    all_snapshots = load_canonical_hrrr_all()
    
    # Compute stale vs fresh per event
    stale_fresh_pairs = get_stale_and_fresh_hrrr(all_snapshots)
    
    # Phase 1: stale vs fresh delta analysis
    print("\n" + "=" * 70)
    print("PHASE 1: Fresh HRRR vs Stale HRRR Temperature Delta Analysis")
    print("=" * 70)
    
    phase1_rows, phase1_city_stats = phase1_delta_analysis(stale_fresh_pairs)
    
    if not phase1_rows:
        print("\n[Phase 1] No data with both stale and fresh. Stopping.")
        sys.exit(1)
    
    # Save per-city stats
    city_stats_path = OUTPUT_DIR / 'phase1_city_stats.json'
    with open(city_stats_path, 'w') as f:
        json.dump(phase1_city_stats, f, indent=2)
    print(f"\n[Phase 1] Per-city stats saved to {city_stats_path}")
    
    # Accuracy comparison with actual temps
    phase1_comparison_with_actual(stale_fresh_pairs, all_snapshots)
    
    # Determine pass/fail
    all_deltas = [r['abs_delta_f'] for r in phase1_rows]
    mean_abs = sum(all_deltas) / len(all_deltas)
    frac_gt_1 = sum(1 for d in all_deltas if d >= 1.0) / len(all_deltas)
    overall_pass = mean_abs >= 0.5 or frac_gt_1 >= 0.20
    
    if not overall_pass:
        print("\n[Phase 1] FAILED: Fresh HRRR does not differ meaningfully from stale HRRR.")
        print("[Phase 1] Stopping.")
        print(f"\nTotal elapsed: {time.time() - start:.1f}s")
        sys.exit(0)
    
    print("\n[Phase 1] PASSED - Fresh HRRR differs meaningfully from stale HRRR.")
    print("[Phase 1] Proceeding to data quality checks.")
    
    # Summary
    summary = {
        'phase1': {
            'n_pairs': len(phase1_rows),
            'n_cities': len(phase1_city_stats),
            'mean_abs_delta_f': round(sum(abs(r['delta_f']) for r in phase1_rows) / len(phase1_rows), 4),
            'mean_delta_f': round(sum(r['delta_f'] for r in phase1_rows) / len(phase1_rows), 4),
            'frac_gt_1F': round(frac_gt_1, 4),
            'phase1_pass': overall_pass,
        },
        'data_quality': {
            'n_stale_fresh_pairs': len(phase1_rows),
            'n_total_station_date_pairs': len(stale_fresh_pairs),
            'n_pairs_without_stale': sum(1 for v in stale_fresh_pairs.values() if v['stale_daily_max_f'] is None),
        },
        'timestamp': datetime.utcnow().isoformat(),
    }
    
    summary_path = OUTPUT_DIR / 'summary_results.json'
    with open(summary_path, 'w') as f:
        json.dump(summary, f, indent=2)
    
    print(f"\n[Phase 1] Summary saved to {summary_path}")
    print(f"\nTotal elapsed: {time.time() - start:.1f}s")
    
    return summary


if __name__ == '__main__':
    result = main()
    print(f"\nFinal result: {json.dumps(result, indent=2)}")
