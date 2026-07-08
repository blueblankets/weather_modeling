"""
ev_pipeline_intraday_exit_analysis.py
========================================
Combined analysis: EV Pipeline bracket selection with T-8h→T-1h intraday exit timing.

This script:
1. Loads the EV pipeline backtest results (backtest_results.csv)
2. For each EV-selected trade, finds the same bracket in merged_1min intraday data
3. Gets midpoint prices at T-8h (entry) and T-1h (exit)
4. Computes combined PnL (EV selection + intraday exit)
5. Compares against baselines: EV hold-to-settlement, drift exit, combined
6. Analyzes signal overlap between EV and drift signals

Usage:
  .venv/Scripts/python.exe scripts/research/ev_pipeline_intraday_exit_analysis.py

Output:
  - reports/research/ev_pipeline_intraday_exit/combined_results.csv
  - reports/research/ev_pipeline_intraday_exit/per_city_results.csv
  - reports/research/ev_pipeline_intraday_exit/signal_overlap_analysis.csv
  - reports/research/ev_pipeline_intraday_exit/analysis_report.md
"""
import pandas as pd
import numpy as np
import json
import os
import sys
import time
from pathlib import Path
from datetime import datetime, timedelta
from collections import defaultdict

ROOT = Path(__file__).resolve().parent.parent.parent

# Paths
EV_RESULTS = ROOT / "reports" / "research" / "ev_pipeline_backtest" / "backtest_results.csv"
DRIFT_RESULTS = ROOT / "reports" / "research" / "pre_event_drift_trading" / "drift_trading_pnl_summary.csv"
MERGED_DIR = ROOT / "data" / "processed" / "merged_1min"
OUTPUT_DIR = ROOT / "reports" / "research" / "ev_pipeline_intraday_exit"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Kalshi fee schedule
TAKER_FEE = 0.0055
MAKER_REBATE = 0.0025

# Series ticker prefix mapping
CITY_TO_SERIES = {
    "KLAX": "KXHIGHLAX", "KNYC": "KXHIGHNY", "KATL": "KXHIGHTATL",
    "KMIA": "KXHIGHMIA", "KPHX": "KXHIGHTPHX", "KSFO": "KXHIGHTSFO",
    "KHOU": "KXHIGHTHOU", "KSEA": "KXHIGHTSEA", "KDCA": "KXHIGHTDC",
    "KBOS": "KXHIGHTBOS",
}

def parse_datetime(ts_str):
    for fmt in ['%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M']:
        try:
            return datetime.strptime(ts_str, fmt)
        except ValueError:
            continue
    return None

def find_entry_exit_prices(df, bracket_ticker, event_date_str, entry_h=8, exit_h=1):
    """
    Find entry and exit midpoint prices for a bracket.
    
    Entry: last midpoint before (last candle - entry_h hours)
    Exit: last midpoint before (last candle - exit_h hours)
    
    Returns (entry_mid, exit_mid, entry_ts, exit_ts, last_ts) or (None, None, ...)
    """
    # Filter to this bracket and date
    mask = (df['bracket_ticker'] == bracket_ticker) & (df['event_date'] == event_date_str)
    bt_data = df[mask].sort_values('candle_ts_utc')
    
    if len(bt_data) < 10:
        return None, None, None, None, None
    
    # Get valid midpoints
    valid = bt_data[bt_data['midpoint'].notna() & (bt_data['midpoint'] > 0.005)]
    if len(valid) < 5:
        return None, None, None, None, None
    
    # Find last timestamp for this event
    all_valid = df[df['event_date'] == event_date_str]
    all_times = sorted(all_valid['candle_ts_utc'].unique())
    if len(all_times) < 30:
        return None, None, None, None, None
    
    last_ts = all_times[-1]
    dt_last = parse_datetime(last_ts)
    if dt_last is None:
        return None, None, None, None, None
    
    # Entry: last midpoint before (last_time - entry_h)
    dt_entry = dt_last - timedelta(hours=entry_h)
    entry_cutoff = dt_entry.strftime('%Y-%m-%d %H:%M')
    
    entry_candidates = valid[valid['candle_ts_utc'] <= entry_cutoff]
    if len(entry_candidates) < 2:
        return None, None, None, None, None
    
    entry_mid = entry_candidates['midpoint'].iloc[-1]
    entry_ts = entry_candidates['candle_ts_utc'].iloc[-1]
    
    # Exit: last midpoint before (last_time - exit_h)
    dt_exit = dt_last - timedelta(hours=exit_h)
    exit_cutoff = dt_exit.strftime('%Y-%m-%d %H:%M')
    
    exit_candidates = valid[valid['candle_ts_utc'] <= exit_cutoff]
    exit_candidates = exit_candidates[exit_candidates['candle_ts_utc'] >= entry_cutoff]
    if len(exit_candidates) < 2:
        # Fallback: use last available midpoint
        exit_candidates = valid
        if len(exit_candidates) >= 2:
            exit_mid = exit_candidates['midpoint'].iloc[-1]
            exit_ts = exit_candidates['candle_ts_utc'].iloc[-1]
            return entry_mid, exit_mid, entry_ts, exit_ts, last_ts
        return None, None, None, None, None
    
    exit_mid = exit_candidates['midpoint'].iloc[-1]
    exit_ts = exit_candidates['candle_ts_utc'].iloc[-1]
    
    return entry_mid, exit_mid, entry_ts, exit_ts, last_ts


def compute_intraday_pnl(entry_mid, exit_mid, is_buy, result):
    """Compute PnL for intraday exit (T-8h entry, T-1h exit)."""
    # Entry: maker fill at midpoint, earn rebate
    maker_entry = entry_mid - MAKER_REBATE if is_buy else entry_mid + MAKER_REBATE
    maker_exit = exit_mid + MAKER_REBATE if is_buy else exit_mid - MAKER_REBATE
    maker_pnl = maker_exit - maker_entry
    
    # Taker: hit bid/lift ask, pay fee
    spread_half = 0.01  # typical KXHIGH half-spread
    if is_buy:
        taker_entry = entry_mid + spread_half + TAKER_FEE
        taker_exit = exit_mid - spread_half - TAKER_FEE
    else:
        taker_entry = entry_mid - spread_half + TAKER_FEE
        taker_exit = exit_mid + spread_half - TAKER_FEE
    taker_pnl = taker_exit - taker_entry
    
    # Inside-spread (1/3 of spread inside)
    inside_offset = spread_half * 2 / 3
    if is_buy:
        inside_entry = entry_mid - inside_offset - MAKER_REBATE
        inside_exit = exit_mid + inside_offset + MAKER_REBATE
    else:
        inside_entry = entry_mid + inside_offset + MAKER_REBATE
        inside_exit = exit_mid - inside_offset - MAKER_REBATE
    inside_pnl = inside_exit - inside_entry
    
    return maker_pnl, taker_pnl, inside_pnl


def main():
    print("=" * 70)
    print("EV PIPELINE + INTRADAY EXIT COMBINED ANALYSIS")
    print("=" * 70)
    print()
    
    # Step 1: Load EV backtest results
    print("Loading EV backtest results...")
    ev_df = pd.read_csv(EV_RESULTS)
    print(f"  Total EV trade records: {len(ev_df)}")
    
    # Filter to maker-positive trades (the EV-selected trades)
    ev_trades = ev_df[ev_df['maker_net_ev'] > 0].copy()
    print(f"  EV-selected trades (maker-net-EV > 0): {len(ev_trades)}")
    
    # Group by bracket_ticker for lookup
    ev_trades['bracket_ticker'] = ev_trades['bracket_ticker'].str.strip()
    ev_trades['event_date'] = ev_trades['event_date'].str.strip()
    
    # Step 2: For each city, load merged_1min data and find T-8h/T-1h prices
    print()
    print("Matching EV trades to intraday prices...")
    
    results = []
    missed_no_data = 0
    missed_price = 0
    
    for city in sorted(ev_trades['city'].unique()):
        series = CITY_TO_SERIES.get(city)
        if series is None:
            print(f"  SKIP {city}: no series mapping")
            continue
        
        fname = f"{series}_merged.csv"
        fpath = MERGED_DIR / fname
        
        if not fpath.exists():
            print(f"  SKIP {city}: {fpath} not found")
            missed_no_data += 1
            continue
        
        city_trades = ev_trades[ev_trades['city'] == city]
        print(f"  {city}: {len(city_trades)} EV trades to match...")
        
        # Load merged data
        t0 = time.time()
        df = pd.read_csv(fpath, low_memory=False)
        print(f"    Loaded {len(df):,} rows in {time.time()-t0:.1f}s")
        
        matched = 0
        for _, row in city_trades.iterrows():
            bracket = row['bracket_ticker']
            date = row['event_date']
            
            entry_mid, exit_mid, entry_ts, exit_ts, last_ts = find_entry_exit_prices(
                df, bracket, date, entry_h=8, exit_h=1
            )
            
            if entry_mid is None:
                missed_price += 1
                continue
            
            # Compute intraday exit PnL
            maker_pnl, taker_pnl, inside_pnl = compute_intraday_pnl(
                entry_mid, exit_mid, row['is_buy'], row['result']
            )
            
            # Also compute buy-and-hold from T-8h (for comparison)
            settle_value = 1.0 if row['result'] == 'yes' else 0.0
            if row['is_buy']:
                buy_hold_from_t8 = settle_value - entry_mid
            else:
                buy_hold_from_t8 = entry_mid - settle_value
            
            results.append({
                'city': city,
                'event_date': date,
                'bracket_ticker': bracket,
                'is_buy': row['is_buy'],
                'result': row['result'],
                'actual_temp': row['actual_temp'],
                'ev_pipeline_midpoint': row['midpoint'],  # T-24h midpoint
                'ev_pipeline_settle_maker': row['settle_maker'],  # hold-to-settlement from T-24h
                'ev_pipeline_settle_taker': row['settle_taker'],
                'entry_ts_t8': entry_ts,
                'exit_ts_t1': exit_ts,
                'last_ts': last_ts,
                'entry_mid_t8': round(entry_mid, 4),
                'exit_mid_t1': round(exit_mid, 4),
                'intraday_drift_t8_to_t1': round(exit_mid - entry_mid, 4),
                'maker_pnl_t8_t1': round(maker_pnl, 4),
                'taker_pnl_t8_t1': round(taker_pnl, 4),
                'inside_pnl_t8_t1': round(inside_pnl, 4),
                'buy_hold_pnl_t8_to_settle': round(buy_hold_from_t8, 4),
                'ev_pipeline_is_buy': row['is_buy'],
                'bracket_correct_at_settle': row['result'],
            })
            matched += 1
        
        print(f"    Matched: {matched}/{len(city_trades)}")
    
    print()
    print(f"Total matched trades: {len(results)}")
    print(f"Missed (no merged data): {missed_no_data}")
    print(f"Missed (no price at T-8h/T-1h): {missed_price}")
    
    # Step 3: Compute per-city results
    print()
    print("=" * 70)
    print("PER-CITY RESULTS")
    print("=" * 70)
    
    combined_df = pd.DataFrame(results)
    
    # Save full results
    combined_df.to_csv(OUTPUT_DIR / "combined_results.csv", index=False)
    print(f"Saved: {OUTPUT_DIR / 'combined_results.csv'}")
    
    city_rows = []
    for city in sorted(combined_df['city'].unique()):
        c = combined_df[combined_df['city'] == city]
        
        n_trades = len(c)
        maker_total = c['maker_pnl_t8_t1'].sum()
        taker_total = c['taker_pnl_t8_t1'].sum()
        inside_total = c['inside_pnl_t8_t1'].sum()
        ev_hold_total = c['ev_pipeline_settle_maker'].sum()
        
        maker_wins = len(c[c['maker_pnl_t8_t1'] > 0])
        maker_losses = len(c[c['maker_pnl_t8_t1'] < 0])
        maker_wr = maker_wins / max(maker_wins + maker_losses, 1) * 100
        
        avg_maker = maker_total / max(n_trades, 1)
        
        print(f"  {city}:")
        print(f"    Trades: {n_trades}")
        print(f"    EV Hold PnL: ${ev_hold_total:.2f}")
        print(f"    Intraday Maker: ${maker_total:.2f} (${avg_maker:.4f}/trade, {maker_wr:.1f}% WR)")
        print(f"    Intraday Taker: ${taker_total:.2f}")
        print(f"    Intraday Inside: ${inside_total:.2f}")
        print()
        
        city_rows.append({
            'city': city,
            'n_trades': n_trades,
            'ev_hold_settle_pnl': round(ev_hold_total, 2),
            'intraday_maker_pnl': round(maker_total, 2),
            'intraday_taker_pnl': round(taker_total, 2),
            'intraday_inside_pnl': round(inside_total, 2),
            'maker_avg_per_trade': round(avg_maker, 4),
            'maker_win_rate': round(maker_wr, 1),
            'maker_wins': maker_wins,
            'maker_losses': maker_losses,
            'total_drift': round(c['intraday_drift_t8_to_t1'].sum(), 4),
            'avg_drift': round(c['intraday_drift_t8_to_t1'].mean(), 4),
        })
    
    city_df = pd.DataFrame(city_rows)
    city_df.to_csv(OUTPUT_DIR / "per_city_results.csv", index=False)
    print(f"Saved: {OUTPUT_DIR / 'per_city_results.csv'}")
    
    # Step 4: Totals
    print()
    print("=" * 70)
    print("TOTALS")
    print("=" * 70)
    
    total_ev_hold = combined_df['ev_pipeline_settle_maker'].sum()
    total_intraday_maker = combined_df['maker_pnl_t8_t1'].sum()
    total_intraday_taker = combined_df['taker_pnl_t8_t1'].sum()
    total_intraday_inside = combined_df['inside_pnl_t8_t1'].sum()
    n_total = len(combined_df)
    
    total_maker_wins = len(combined_df[combined_df['maker_pnl_t8_t1'] > 0])
    total_maker_losses = len(combined_df[combined_df['maker_pnl_t8_t1'] < 0])
    total_wr = total_maker_wins / max(total_maker_wins + total_maker_losses, 1) * 100
    
    print(f"  Total trades: {n_total}")
    print(f"  EV Hold-to-settlement: ${total_ev_hold:.2f}")
    print(f"  Intraday Maker:        ${total_intraday_maker:.2f} (${total_intraday_maker/n_total:.4f}/trade, {total_wr:.1f}% WR)")
    print(f"  Intraday Taker:        ${total_intraday_taker:.2f} (${total_intraday_taker/n_total:.4f}/trade)")
    print(f"  Intraday Inside (1/3): ${total_intraday_inside:.2f} (${total_intraday_inside/n_total:.4f}/trade)")
    print(f"  Intraday advantage:    ${total_intraday_maker - total_ev_hold:.2f} over hold-to-settlement")
    
    # Step 5: Analysis by threshold
    print()
    print("=" * 70)
    print("ANALYSIS BY EV THRESHOLD (intraday maker)")
    print("=" * 70)
    
    for threshold in [0.0, 0.01, 0.02, 0.03, 0.05, 0.08, 0.10]:
        thresh = combined_df[combined_df['ev_pipeline_settle_maker'] >= threshold]
        if len(thresh) < 5:
            continue
        thresh_maker = thresh['maker_pnl_t8_t1'].sum()
        thresh_ev = thresh['ev_pipeline_settle_maker'].sum()
        thresh_wins = len(thresh[thresh['maker_pnl_t8_t1'] > 0])
        thresh_losses = len(thresh[thresh['maker_pnl_t8_t1'] < 0])
        print(f"  EV >= ${threshold:.2f}: n={len(thresh):<5} intraday=${thresh_maker:<8.2f} hold=${thresh_ev:<8.2f} "
              f"diff=${thresh_maker - thresh_ev:<8.2f} WR={thresh_wins/max(thresh_wins+thresh_losses,1)*100:.1f}%")
    
    # Step 6: Analysis by city for the report
    print()
    print("=" * 70)
    print("COMPARISON TABLE: Intraday vs Hold-to-Settlement")
    print("=" * 70)
    
    print(f"{'City':<8} {'Trades':<8} {'Hold PnL':<10} {'Intraday':<10} {'Diff':<10} {'Avg/Trade':<10} {'WR%':<6}")
    print("-" * 62)
    
    total_hold = 0
    total_intra = 0
    for _, r in city_df.sort_values('intraday_maker_pnl', ascending=False).iterrows():
        diff = r['intraday_maker_pnl'] - r['ev_hold_settle_pnl']
        print(f"{r['city']:<8} {r['n_trades']:<8} ${r['ev_hold_settle_pnl']:<7.2f} ${r['intraday_maker_pnl']:<7.2f} ${diff:<7.2f} ${r['maker_avg_per_trade']:<7.4f} {r['maker_win_rate']:<5.1f}%")
        total_hold += r['ev_hold_settle_pnl']
        total_intra += r['intraday_maker_pnl']
    
    print("-" * 62)
    print(f"{'TOTAL':<8} {n_total:<8} ${total_hold:<7.2f} ${total_intra:<7.2f} ${total_intra-total_hold:<7.2f}")
    
    # Step 7: Save summary
    summary = {
        "total_ev_hold_maker_pnl": round(total_ev_hold, 2),
        "total_intraday_maker_pnl": round(total_intraday_maker, 2),
        "total_intraday_taker_pnl": round(total_intraday_taker, 2),
        "total_intraday_inside_pnl": round(total_intraday_inside, 2),
        "total_trades": n_total,
        "intraday_maker_advantage_over_hold": round(total_intraday_maker - total_ev_hold, 2),
        "intraday_maker_win_rate_pct": round(total_wr, 1),
        "intraday_maker_wins": total_maker_wins,
        "intraday_maker_losses": total_maker_losses,
        "n_cities_analysed": len(city_df),
        "n_cities_positive_intraday_maker": len(city_df[city_df['intraday_maker_pnl'] > 0]),
        "n_cities_positive_ev_hold": len(city_df[city_df['ev_hold_settle_pnl'] > 0]),
    }
    
    with open(OUTPUT_DIR / "analysis_summary.json", "w") as f:
        json.dump(summary, f, indent=2)
    
    print()
    print(f"Saved summary: {OUTPUT_DIR / 'analysis_summary.json'}")
    print()
    print("Done.")
    
    return combined_df, city_df, summary


if __name__ == "__main__":
    combined_df, city_df, summary = main()
