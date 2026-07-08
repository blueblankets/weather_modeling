"""
multi_city_volatility_curve.py
===============================
Multi-city replication of the volatility curve trade (Buy R1, Sell R3+).

Strategy hypothesis:
  Market-implied sigma_k (volatility of temperature forecasts) is systematically
  wider than the realized sigma across multiple Kalshi KXHIGH cities. A short-vol
  trade (buy the modal bracket, sell the tail brackets) generates positive EV.

Data source: data/processed/merged_1min/KXHIGH*.csv (19 cities)

Outputs:
  - reports/research/volatility_curve_multi_city/results_summary.json
  - reports/research/volatility_curve_multi_city/multi_city_results.csv
  - reports/research/volatility_curve_multi_city/sigma_analysis.csv
"""

import pandas as pd
import numpy as np
from pathlib import Path
from scipy import stats
import json
import time
import warnings
warnings.filterwarnings('ignore')

ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = ROOT / "data" / "processed" / "merged_1min"
OUTPUT_DIR = ROOT / "reports" / "research" / "volatility_curve_multi_city"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Cities to test (all 19 KXHIGH cities)
CITIES = [
    "KXHIGHLAX", "KXHIGHNY", "KXHIGHCHI", "KXHIGHPHIL", "KXHIGHMIA",
    "KXHIGHDEN", "KXHIGHAUS", "KXHIGHTATL", "KXHIGHTBOS", "KXHIGHTDC",
    "KXHIGHTHOU", "KXHIGHTPHX", "KXHIGHTSFO", "KXHIGHTSEA",
    "KXHIGHTLV", "KXHIGHTMIN", "KXHIGHTDAL", "KXHIGHTNOLA", "KXHIGHTOKC",
]

# City display names
CITY_NAMES = {
    "KXHIGHLAX": "LA", "KXHIGHNY": "NYC", "KXHIGHCHI": "CHI",
    "KXHIGHPHIL": "PHL", "KXHIGHMIA": "MIA", "KXHIGHDEN": "DEN",
    "KXHIGHAUS": "AUS", "KXHIGHTATL": "ATL", "KXHIGHTBOS": "BOS",
    "KXHIGHTDC": "DCA", "KXHIGHTHOU": "HOU", "KXHIGHTPHX": "PHX",
    "KXHIGHTSFO": "SFO", "KXHIGHTSEA": "SEA", "KXHIGHTLV": "LV",
    "KXHIGHTMIN": "MIN", "KXHIGHTDAL": "DAL", "KXHIGHTNOLA": "NOLA",
    "KXHIGHTOKC": "OKC",
}


def extract_event_snapshot(city_file, target_hours_before_end=24):
    """
    Extract one snapshot per (event_date, bracket_ticker) pair at approximately
    T-n hours before settlement.
    
    The merged data contains 1-min candles. For each event, the data starts
    when the event becomes tradeable (~24h before settlement) and continues
    until settlement.
    
    Strategy: for each settled event, take the first candle of each bracket
    as the T-24h price (closest to actual T-24h).
    """
    rows = []
    print(f"  Processing {city_file.name}...", end="", flush=True)
    t0 = time.time()
    
    try:
        # Use chunked reading to handle large files
        chunks = []
        for chunk in pd.read_csv(city_file, chunksize=500000, 
                                  dtype={'end_period_ts': 'int64', 'candle_ts_utc': 'str',
                                         'actual_temp': 'float64', 'midpoint': 'float64',
                                         'yes_bid_close': 'float64', 'yes_ask_close': 'float64'}):
            # Only keep rows with a result (settled events)
            chunk = chunk[chunk['result'].notna() & (chunk['result'] != '')].copy()
            if len(chunk) == 0:
                continue
            
            # Parse candle_ts_utc once
            chunk['candle_dt'] = pd.to_datetime(chunk['candle_ts_utc'], errors='coerce')
            chunk['event_date'] = chunk['event_date'].astype(str)
            
            # For each (event_date, bracket_ticker), find the first candle
            # which is closest to T-24h before settlement
            idx = chunk.groupby(['event_date', 'bracket_ticker'], sort=False)['candle_dt'].idxmin()
            first_candles = chunk.loc[idx].copy()
            first_candles = first_candles.drop(columns=['candle_dt'], errors='ignore')
            chunks.append(first_candles)
        
        if not chunks:
            print(f" 0 events (no settled data)")
            return pd.DataFrame()
        
        result = pd.concat(chunks, ignore_index=True)
        elapsed = time.time() - t0
        print(f" {len(result)} rows ({result['event_date'].nunique()} events, {elapsed:.1f}s)")
        return result
    
    except Exception as e:
        print(f" ERROR: {e}")
        return pd.DataFrame()


def compute_moments(group):
    """Compute market-implied mu and sigma from bracket midpoint prices."""
    brackets = []
    for _, r in group.iterrows():
        mid = r['midpoint']
        st = r['strike_type']
        f = r['floor_strike']
        c = r['cap_strike']
        
        if pd.isna(mid) or mid <= 0:
            continue
        
        # Map bracket to a representative temperature point
        if st == 'between' and pd.notna(f) and pd.notna(c):
            midpoint = (f + c) / 2.0
        elif st == 'less' and pd.notna(c):
            midpoint = c - 2.0  # below the cap
        elif st == 'greater' and pd.notna(f):
            midpoint = f + 2.0  # above the floor
        else:
            continue
        
        brackets.append((midpoint, mid))
    
    if len(brackets) < 3:
        return None, None, None, 0
    
    prob_sum = sum(b for _, b in brackets)
    if prob_sum < 0.7 or prob_sum > 1.3:
        return None, None, prob_sum, len(brackets)
    
    mu = sum(m * p for m, p in brackets) / prob_sum
    var = sum(p * (m - mu) ** 2 for m, p in brackets) / prob_sum
    sigma = np.sqrt(var)
    
    return mu, sigma, prob_sum, len(brackets)


def compute_trade_pnl(event_group, maker_fee=0.0044, taker_fee=0.0175):
    """
    For a single event, compute volatility curve trade PnL.
    
    Trade: Buy 1 share of rank-1 bracket (highest probability / most expensive YES).
           Sell 1 share each of rank-3+ brackets (buy NO = sell YES).
    
    Returns dict with per-leg and aggregate PnL.
    """
    brackets = event_group.sort_values('midpoint', ascending=False).copy()
    brackets['rank'] = range(1, len(brackets) + 1)
    
    # Buy rank 1 (modal bracket)
    r1 = brackets[brackets['rank'] == 1]
    if len(r1) == 0:
        return None
    r1 = r1.iloc[0]
    
    if pd.isna(r1['midpoint']) or r1['midpoint'] <= 0:
        return None
    
    # Determine if it won: result='yes' means actual_temp was in bracket
    buy_won = r1['result'] == 'yes' if pd.notna(r1['result']) else False
    buy_pnl_gross = (1.0 - r1['yes_ask_close']) if buy_won else -r1['yes_ask_close']
    
    # Sell ranks 3+ (sell YES = collect bid, payout if NO wins)
    sell_brackets = brackets[brackets['rank'] >= 3]
    sell_pnls = []
    for _, r in sell_brackets.iterrows():
        if pd.isna(r['midpoint']) or r['midpoint'] <= 0:
            continue
        sell_won = r['result'] == 'yes' if pd.notna(r['result']) else False
        # Selling YES at bid: if it fails (NO wins), we keep the bid
        pnl = r['yes_bid_close'] if not sell_won else -(1.0 - r['yes_bid_close'])
        sell_pnls.append(pnl)
    
    if len(sell_pnls) < 2:
        return None
    
    n_legs = 1 + len(sell_pnls)
    all_pnls = [buy_pnl_gross] + sell_pnls
    total_gross = sum(all_pnls)
    
    # Apply fees
    maker_fees_total = n_legs * maker_fee * 100  # maker fee in cents
    taker_fees_total = n_legs * taker_fee * 100   # taker fee in cents
    
    maker_pnl = total_gross - maker_fees_total / 100  # convert cents to dollars
    taker_pnl = total_gross - taker_fees_total / 100
    
    return {
        'event_date': r1['event_date'],
        'bracket_ticker': r1['bracket_ticker'],
        'n_legs': n_legs,
        'n_sell_legs': len(sell_pnls),
        'buy_gross': buy_pnl_gross,
        'sell_gross_sum': sum(sell_pnls),
        'total_gross': total_gross,
        'maker_pnl': maker_pnl,
        'taker_pnl': taker_pnl,
        'n_brackets': len(brackets),
        'r1_midpoint': r1['midpoint'],
        'r1_rank': 1,
    }


def bootstrap_ratio(realized_sigma, implied_sigmas, n_bootstrap=10000):
    """Bootstrap test: is realized sigma significantly less than mean implied?"""
    boot_means = np.random.choice(implied_sigmas, (n_bootstrap, min(100, len(implied_sigmas))), replace=True).mean(axis=1)
    pct_less = np.mean(boot_means < realized_sigma)
    return pct_less, boot_means


def analyze_city(city_ticker):
    """
    Full analysis pipeline for one city.
    """
    city_file = DATA_DIR / f"{city_ticker}_merged.csv"
    if not city_file.exists():
        print(f"  SKIP: {city_file.name} not found")
        return None
    
    city_name = CITY_NAMES.get(city_ticker, city_ticker)
    
    # Step 1: Extract T-24h snapshot
    df = extract_event_snapshot(city_file)
    if len(df) == 0:
        print(f"  -> {city_name}: no settled events")
        return None
    
    # Step 2: Compute moments for each event
    print(f"  Computing moments...", end="", flush=True)
    events = []
    for date, grp in df.groupby('event_date'):
        actual_temps = grp['actual_temp'].dropna()
        if len(actual_temps) == 0:
            continue
        actual_temp = actual_temps.iloc[0]
        
        mu_k, sigma_k, prob_sum, n_brackets = compute_moments(grp)
        if mu_k is None:
            continue
        
        delta_mu = actual_temp - mu_k
        events.append({
            'event_date': date,
            'city': city_name,
            'ticker': city_ticker,
            'mu_k': mu_k,
            'sigma_k': sigma_k,
            'actual_temp': actual_temp,
            'delta_mu': delta_mu,
            'prob_sum': prob_sum,
            'n_brackets': n_brackets,
        })
    
    event_df = pd.DataFrame(events)
    if len(event_df) < 10:
        print(f" -> {city_name}: too few events ({len(event_df)})")
        return None
    
    print(f" {len(event_df)} events", end="")
    
    # Step 3: Distribution-level analysis
    implied_sigma_mean = event_df['sigma_k'].mean()
    realized_sigma = event_df['delta_mu'].std()
    ratio = realized_sigma / implied_sigma_mean if implied_sigma_mean > 0 else 0
    pct_below, _ = bootstrap_ratio(realized_sigma, event_df['sigma_k'].values)
    
    # Step 4: Quantile analysis
    try:
        event_df['sigma_q'] = pd.qcut(event_df['sigma_k'], 4, 
                                       labels=['Q1(low)', 'Q2', 'Q3', 'Q4(high)'],
                                       duplicates='drop')
    except ValueError:
        event_df['sigma_q'] = pd.qcut(event_df['sigma_k'].rank(method='first'), 4,
                                       labels=['Q1(low)', 'Q2', 'Q3', 'Q4(high)'])
    
    quantile_ratios = {}
    for q, grp in event_df.groupby('sigma_q', observed=True):
        rs = grp['delta_mu'].std()
        ms = grp['sigma_k'].mean()
        qr = rs / ms if ms > 0 else 0
        quantile_ratios[q] = {'n': len(grp), 'mean_sigma': ms, 'realized_sigma': rs, 'ratio': qr}
    
    # Step 5: Trade simulation
    print(f" | Trading...", end="", flush=True)
    trades = []
    for date, grp in df.groupby('event_date'):
        if len(grp) < 4:
            continue
        result = compute_trade_pnl(grp)
        if result is not None:
            trades.append(result)
    
    trade_df = pd.DataFrame(trades)
    if len(trade_df) < 5:
        print(f" -> {city_name}: too few trades ({len(trade_df)})")
        return None
    
    # Trade stats
    trade_stats = {}
    for fee_label, pnl_col in [('gross', 'total_gross'), ('maker', 'maker_pnl'), ('taker', 'taker_pnl')]:
        pnls = trade_df[pnl_col].values
        n = len(pnls)
        total = pnls.sum()
        mean_pnl = pnls.mean()
        std_pnl = pnls.std()
        sharpe = mean_pnl / std_pnl * np.sqrt(365) if std_pnl > 0 else 0
        wr = (pnls > 0).mean()
        t_stat, p_value = stats.ttest_1samp(pnls, 0)
        
        trade_stats[fee_label] = {
            'n_trades': n,
            'n_legs': int(trade_df['n_legs'].sum()),
            'total_pnl': float(total),
            'mean_pnl': float(mean_pnl),
            'std_pnl': float(std_pnl),
            'sharpe': float(sharpe),
            'win_rate': float(wr),
            'p_value': float(p_value),
            'significant_5pct': bool(p_value < 0.05),
        }
    
    # Split by year
    trade_df['event_year'] = pd.to_datetime(trade_df['event_date']).dt.year
    for year, grp in trade_df.groupby('event_year'):
        if len(grp) < 5:
            continue
        pnls = grp['maker_pnl'].values
        total = pnls.sum()
        mean_pnl = pnls.mean()
        sharpe = mean_pnl / pnls.std() * np.sqrt(365) if pnls.std() > 0 else 0
        trade_stats[f'maker_{year}'] = {
            'n_trades': len(grp),
            'total_pnl': float(total),
            'mean_pnl': float(mean_pnl),
            'sharpe': float(sharpe),
        }
    
    print(f" done.")
    
    return {
        'city': city_name,
        'ticker': city_ticker,
        'n_events': len(event_df),
        'implied_sigma_mean': float(implied_sigma_mean),
        'realized_sigma': float(realized_sigma),
        'sigma_ratio': float(ratio),
        'sigma_bootstrap_p': float(pct_below),
        'quantile_ratios': quantile_ratios,
        'trade_stats': trade_stats,
    }


def main():
    all_results = {}
    all_trade_rows = []
    all_sigma_rows = []
    
    print("=" * 60)
    print("MULTI-CITY VOLATILITY CURVE TRADE ANALYSIS")
    print("=" * 60)
    print()
    
    for city_ticker in CITIES:
        result = analyze_city(city_ticker)
        if result is not None:
            all_results[city_ticker] = result
            
            # Build sigma analysis rows
            row = {
                'city': result['city'],
                'ticker': result['ticker'],
                'n_events': result['n_events'],
                'implied_sigma': result['implied_sigma_mean'],
                'realized_sigma': result['realized_sigma'],
                'sigma_ratio': result['sigma_ratio'],
                'bootstrap_p': result['sigma_bootstrap_p'],
            }
            # Add trade stats
            for fee in ['gross', 'maker', 'taker']:
                ts = result['trade_stats'].get(fee, {})
                row[f'{fee}_sharpe'] = ts.get('sharpe', 0)
                row[f'{fee}_pnl'] = ts.get('total_pnl', 0)
                row[f'{fee}_mean'] = ts.get('mean_pnl', 0)
                row[f'{fee}_wr'] = ts.get('win_rate', 0)
                row[f'{fee}_p'] = ts.get('p_value', 1.0)
                row[f'{fee}_sig'] = ts.get('significant_5pct', False)
            
            all_sigma_rows.append(row)
            print()
    
    # Summary
    print("\n" + "=" * 60)
    print("SUMMARY: CITY-LEVEL RESULTS")
    print("=" * 60)
    
    if all_sigma_rows:
        sigma_df = pd.DataFrame(all_sigma_rows)
        sigma_df = sigma_df.sort_values('maker_sharpe', ascending=False)
        
        print(f"\n{'City':>8} {'N':>5} {'Ratio':>7} {'BS-p':>6} {'MkrShp':>8} {'MkrPnL':>9} {'MkrWR':>7} {'TkrShp':>8} {'Sig':>5}")
        print("-" * 70)
        for _, r in sigma_df.iterrows():
            sig_mark = "***" if r['maker_sig'] else ("**" if r['maker_p'] < 0.10 else "")
            print(f"{r['city']:>8} {r['n_events']:5d} {r['sigma_ratio']:7.4f} {r['bootstrap_p']:6.4f} "
                  f"{r['maker_sharpe']:+8.2f} ${r['maker_pnl']*100:+7.2f} {r['maker_wr']:7.1%} "
                  f"{r['taker_sharpe']:+8.2f} {sig_mark:>5}")
        
        # Composite statistics
        print("\n" + "-" * 70)
        print("AGGREGATE (ALL CITIES POOLED)")
        print("-" * 70)
        
        # Positive sharpe count
        n_pos_sharpe = (sigma_df['maker_sharpe'] > 0).sum()
        n_neg_sharpe = (sigma_df['maker_sharpe'] <= 0).sum()
        n_sig = sigma_df['maker_sig'].sum()
        print(f"Cities with Sharpe>0: {n_pos_sharpe}/{len(sigma_df)}")
        print(f"Cities with Sharpe<0: {n_neg_sharpe}/{len(sigma_df)}")
        print(f"Cities significant (p<0.05): {n_sig}/{len(sigma_df)}")
        
        # Export
        sigma_df.to_csv(OUTPUT_DIR / "multi_city_results.csv", index=False)
        print(f"\nExported to {OUTPUT_DIR / 'multi_city_results.csv'}")
        
        # Write JSON summary
        summary = {
            'n_cities': len(sigma_df),
            'n_pos_sharpe_maker': int(n_pos_sharpe),
            'n_neg_sharpe_maker': int(n_neg_sharpe),
            'n_significant': int(n_sig),
            'results': {k: v for k, v in all_results.items()},
        }
        with open(OUTPUT_DIR / "results_summary.json", "w") as f:
            json.dump(summary, f, indent=2, default=str)
        print(f"Exported to {OUTPUT_DIR / 'results_summary.json'}")
    
    print("\nDone.")


if __name__ == "__main__":
    main()
