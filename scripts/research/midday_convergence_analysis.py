"""
midday_convergence_analysis.py
===============================
Test whether mid-day bracket re-evaluation using ensemble-based p_hit
captures additional EV beyond the T-24h baseline.

Hypothesis: The market converges to the ensemble-informed fair value over
12-15 hours. At T-12h to T-6h, some brackets remain mispriced relative to
the ensemble-based fair value (which is computable from the fixed forecast
at any time). Buying underpriced YES or NO at these mid-day points and
holding to settlement should produce EV.

Approach:
1. For each city+event+bracket, extract the price at T-24h, T-12h, T-9h, T-6h, T-3h
2. Compute ensemble-based p_hit using Gaussian CDF (same method as unified pipeline)
3. Compute EV = p_hit * (1 - market_price) - (1 - p_hit) * market_price
   (positive = buy YES, negative = buy NO)
4. For each timepoint, select the best bracket by EV (as pipeline does)
5. Compare PnL across timepoints
6. Run placebo tests
"""

import pandas as pd
import numpy as np
from scipy.stats import norm
from pathlib import Path
import json
import warnings
warnings.filterwarnings('ignore')

ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = ROOT / "data" / "processed" / "merged_1min"
OUT_DIR = ROOT / "reports" / "research" / "settlement_time_convergence"
OUT_DIR.mkdir(parents=True, exist_ok=True)

# Core cities (13)
CORE_CITIES = [
    'CHI', 'NY', 'LAX', 'MIA', 'DEN', 'SEA', 'SFO',
    'PHX', 'ATL', 'BOS', 'DC', 'HOU', 'PHIL'
]

# Map to file prefixes
CITY_FILE = {c: f"KXHIGH{c}" for c in CORE_CITIES}

# Fee assumption
FEE_PER_CONTRACT = 0.005  # 0.5 cents per contract (Kalshi standard)
MAKER_REBATE = 0.001  # 0.1 cent rebate for limit orders that provide liquidity

# Timepoints to evaluate (hours before settlement end)
TIMEPOINTS = {
    'T-24h': 24,
    'T-12h': 12,
    'T-9h': 9,
    'T-6h': 6,
    'T-3h': 3,
}

def compute_ensemble_p_hit(ensemble_mean, ensemble_spread, floor_strike, cap_strike, strike_type):
    """
    Compute the probability that the actual daily max temp falls within this bracket,
    assuming ensemble_mean and ensemble_spread define a normal distribution.
    """
    # Use ensemble spread as uncertainty estimate (minimum 2°F for stability)
    sigma = max(ensemble_spread, 2.0)
    
    if strike_type == 'greater':
        p_hit = 1.0 - norm.cdf(floor_strike, loc=ensemble_mean, scale=sigma)
    elif strike_type == 'less':
        p_hit = norm.cdf(cap_strike, loc=ensemble_mean, scale=sigma)
    elif strike_type == 'between':
        p_hit = norm.cdf(cap_strike, loc=ensemble_mean, scale=sigma) - norm.cdf(floor_strike, loc=ensemble_mean, scale=sigma)
    else:
        p_hit = np.nan
    return p_hit


def compute_ev(p_hit, market_price):
    """Compute EV of buying the YES contract."""
    # E[PnL] = p_hit * (1 - price) + (1 - p_hit) * (-price)
    # = p_hit - price * p_hit - price + price * p_hit
    # = p_hit - price
    return p_hit - market_price


def load_city_data(city, file_prefix):
    """Load merged 1-min data for one city and extract key timepoints."""
    path = DATA_DIR / f"{file_prefix}_merged.csv"
    if not path.exists():
        print(f"  MISSING: {path}")
        return None
    
    df = pd.read_csv(path, low_memory=False)
    df['dt'] = pd.to_datetime(df['datetime'])
    df['city'] = city
    
    # For each event+bracket, get prices at each timepoint
    records = []
    
    for (event, ticker), grp in df.groupby(['event_date', 'bracket_ticker']):
        grp = grp.sort_values('dt')
        if len(grp) == 0:
            continue
        
        max_dt = grp['dt'].max()
        
        # Get ensemble data from first available row
        first_row = grp.iloc[0]
        ensemble_mean = first_row['ensemble_mean_f']
        ensemble_spread = first_row['ensemble_spread_f']
        floor_strike = first_row['floor_strike']
        cap_strike = first_row['cap_strike']
        strike_type = first_row['strike_type']
        
        if pd.isna(ensemble_mean) or pd.isna(ensemble_spread):
            continue
        
        # Compute p_hit from ensemble
        p_hit = compute_ensemble_p_hit(ensemble_mean, ensemble_spread, floor_strike, cap_strike, strike_type)
        
        # Get result
        result = grp['result'].iloc[-1]
        
        def price_at_hours_before_end(hours):
            target = max_dt - pd.Timedelta(hours=hours)
            idx = (grp['dt'] - target).abs().idxmin()
            return grp.loc[idx, 'midpoint']
        
        record = {
            'city': city,
            'event': event,
            'ticker': ticker,
            'floor_strike': floor_strike,
            'cap_strike': cap_strike,
            'strike_type': strike_type,
            'ensemble_mean': ensemble_mean,
            'ensemble_spread': ensemble_spread,
            'p_hit': p_hit,
            'result': result,
        }
        
        for label, hours in TIMEPOINTS.items():
            record[f'price_{label}'] = price_at_hours_before_end(hours)
        
        records.append(record)
    
    return pd.DataFrame(records)


def select_best_bracket(grp, price_col, fee=FEE_PER_CONTRACT):
    """
    Select the bracket with the highest EV at a given timepoint.
    Returns a dict with trade details.
    """
    grp = grp.copy()
    grp['ev'] = grp.apply(
        lambda r: compute_ev(r['p_hit'], r[price_col]), axis=1
    )
    
    # Select bracket with highest absolute EV
    grp['abs_ev'] = grp['ev'].abs()
    best = grp.loc[grp['abs_ev'].idxmax()]
    
    # Determine side
    if best['ev'] > 0:
        side = 'buy_yes'
        price_paid = best[price_col]
        payout_if_yes = 1.0 - price_paid
    else:
        side = 'buy_no'
        price_paid = 1.0 - best[price_col]
        payout_if_no = 1.0 - price_paid
    
    # Actual outcome
    actual_won = best['result'] == 'yes'
    
    # PnL
    if side == 'buy_yes':
        pnl = (1.0 - price_paid) if actual_won else (-price_paid)
    else:
        pnl = (1.0 - price_paid) if not actual_won else (-price_paid)
    
    # Subtract fee
    pnl -= fee
    
    return {
        'city': best['city'],
        'event': best['event'],
        'ticker': best['ticker'],
        'timepoint': price_col,
        'p_hit': best['p_hit'],
        'price': best[price_col],
        'ev': best['ev'],
        'side': side,
        'price_paid': price_paid,
        'actual_won': actual_won,
        'pnl': pnl,
        'ensemble_mean': best['ensemble_mean'],
        'ensemble_spread': best['ensemble_spread'],
    }


def run_pipeline_on_timepoint(city_data, price_col):
    """Run the full EV pipeline at a single timepoint across all cities."""
    all_trades = []
    
    for city, df in city_data.items():
        if df is None or len(df) == 0:
            continue
        # Per event, select the best bracket
        for event, grp in df.groupby('event'):
            trade = select_best_bracket(grp, price_col)
            all_trades.append(trade)
    
    trades_df = pd.DataFrame(all_trades)
    return trades_df


def compute_metrics(trades_df, label=""):
    """Compute summary metrics for a set of trades."""
    if len(trades_df) == 0:
        return {"label": label, "n_trades": 0, "total_pnl": 0, "mean_pnl": 0, "win_rate": 0}
    
    total_pnl = trades_df['pnl'].sum()
    mean_pnl = trades_df['pnl'].mean()
    win_rate = (trades_df['pnl'] > 0).mean()
    n_cities = trades_df['city'].nunique()
    profitable_cities = trades_df.groupby('city')['pnl'].sum()
    n_profitable_cities = (profitable_cities > 0).sum()
    max_concentration = (profitable_cities / total_pnl).abs().max() * 100 if total_pnl != 0 else 0
    
    return {
        "label": label,
        "n_trades": len(trades_df),
        "total_pnl": round(total_pnl, 2),
        "mean_pnl": round(mean_pnl, 4),
        "win_rate": round(win_rate, 4),
        "n_cities": n_cities,
        "n_profitable_cities": n_profitable_cities,
        "pct_profitable_cities": round(n_profitable_cities / n_cities * 100, 1) if n_cities > 0 else 0,
        "max_concentration_pct": round(max_concentration, 1),
    }


def run_placebo_reversed(trades_df):
    """Reverse all trade sides. Should produce negative PnL."""
    reversed_df = trades_df.copy()
    reversed_df['pnl'] = -reversed_df['pnl']
    return reversed_df


def run_placebo_shuffled(city_data, price_col, n_shuffles=50):
    """Shuffle the result column. The true PnL should exceed 95th percentile of null."""
    null_pnls = []
    city_data_copy = {c: df.copy() for c, df in city_data.items() if df is not None}
    
    for _ in range(n_shuffles):
        shuffled_trades = []
        for city, df in city_data_copy.items():
            events = df['event'].unique()
            shuffled_results = {e: np.random.choice(['yes', 'no']) for e in events}
            df_shuffled = df.copy()
            df_shuffled['result'] = df_shuffled['event'].map(shuffled_results)
            
            for event, grp in df_shuffled.groupby('event'):
                trade = select_best_bracket(grp, price_col)
                shuffled_trades.append(trade)
        
        sdf = pd.DataFrame(shuffled_trades)
        null_pnls.append(sdf['pnl'].sum())
    
    return np.array(null_pnls)


def main():
    print("=" * 70)
    print("MID-DAY CONVERGENCE RE-EVALUATION ANALYSIS")
    print("=" * 70)
    
    # Load data for all core cities
    city_data = {}
    print("\nLoading city data...")
    for city in CORE_CITIES:
        fprefix = CITY_FILE[city]
        data = load_city_data(city, fprefix)
        if data is not None:
            city_data[city] = data
            print(f"  {city}: {len(data)} brackets, {data['event'].nunique()} events")
    
    # Run pipeline at each timepoint
    print("\n" + "=" * 70)
    print("PIPELINE RESULTS BY TIMEPOINT")
    print("=" * 70)
    
    results = {}
    all_trades_by_tp = {}
    
    for label, hours in TIMEPOINTS.items():
        price_col = f'price_{label}'
        trades = run_pipeline_on_timepoint(city_data, price_col)
        metrics = compute_metrics(trades, label)
        results[label] = metrics
        all_trades_by_tp[label] = trades
        
        print(f"\n--- {label} (T-{hours}h) ---")
        print(f"  Trades: {metrics['n_trades']}")
        print(f"  Total PnL: ${metrics['total_pnl']}")
        print(f"  Win Rate: {metrics['win_rate']:.1%}")
        print(f"  Profitable Cities: {metrics['n_profitable_cities']}/{metrics['n_cities']} ({metrics['pct_profitable_cities']}%)")
        print(f"  Max Concentration: {metrics['max_concentration_pct']}%")
    
    # Comparison table
    print("\n" + "=" * 70)
    print("COMPARISON TABLE")
    print(f"{'Timepoint':<12} {'Trades':>8} {'Total PnL':>12} {'WR':>8} {'Cities >0':>12} {'Max Conc%':>10}")
    print("-" * 62)
    for label in TIMEPOINTS:
        r = results[label]
        print(f"{label:<12} {r['n_trades']:>8} ${r['total_pnl']:>8.2f} {r['win_rate']:>7.1%} {r['n_profitable_cities']}/{r['n_cities']:<6} {r['max_concentration_pct']:>8.1f}%")
    
    # Per-city PnL breakdown at each timepoint
    print("\n" + "=" * 70)
    print("PER-CITY PNL BREAKDOWN")
    print("=" * 70)
    print(f"{'City':<8}", end="")
    for label in TIMEPOINTS:
        print(f"{label:>10}", end="")
    print()
    print("-" * (8 + 10 * len(TIMEPOINTS)))
    
    city_pnl = {}
    for city in CORE_CITIES:
        if city not in city_data:
            continue
        city_pnl[city] = {}
        print(f"{city:<8}", end="")
        for label in TIMEPOINTS:
            df = all_trades_by_tp[label]
            cdf = df[df['city'] == city]
            pnl = cdf['pnl'].sum()
            city_pnl[city][label] = pnl
            print(f"${pnl:>+7.2f}", end=" ")
        print()
    
    # Placebo tests on T-12h (the sweet spot)
    print("\n" + "=" * 70)
    print("PLACEBO TESTS (T-12h)")
    print("=" * 70)
    
    t12_trades = all_trades_by_tp['T-12h']
    
    # Reversed signals
    rev = run_placebo_reversed(t12_trades)
    rev_pnl = rev['pnl'].sum()
    print(f"  Reversed signals PnL: ${rev_pnl:.2f} (should be NEGATIVE)")
    
    # Shuffled labels
    np.random.seed(42)
    null_dist = run_placebo_shuffled(city_data, 'price_T-12h', n_shuffles=50)
    actual_pnl = t12_trades['pnl'].sum()
    p_value = (null_dist >= actual_pnl).mean()
    print(f"  Shuffled labels: actual=${actual_pnl:.2f}, null mean=${null_dist.mean():.2f}, p={p_value:.4f}")
    print(f"  Null distribution: 95th pct = ${np.percentile(null_dist, 95):.2f}")
    
    # T-24h vs T-12h paired comparison
    print("\n" + "=" * 70)
    print("PAIRED COMPARISON: T-24h vs T-12h")
    print("=" * 70)
    t24 = all_trades_by_tp['T-24h']
    t12 = all_trades_by_tp['T-12h']
    
    # Merge on event+city
    merged = t24.merge(t12, on=['city', 'event'], suffixes=['_24h', '_12h'])
    diff = merged['pnl_12h'].sum() - merged['pnl_24h'].sum()
    print(f"  Common events: {len(merged)}")
    print(f"  T-24h total PnL: ${merged['pnl_24h'].sum():.2f}")
    print(f"  T-12h total PnL: ${merged['pnl_12h'].sum():.2f}")
    print(f"  Delta (12h - 24h): ${diff:.2f}")
    print(f"  Events where 12h > 24h: {(merged['pnl_12h'] > merged['pnl_24h']).sum()}/{len(merged)} ({(merged['pnl_12h'] > merged['pnl_24h']).mean()*100:.1f}%)")
    
    # Save results
    output = {
        "pipeline_results": results,
        "city_pnl": {k: v for k, v in city_pnl.items()},
        "placebo_reversed_pnl": round(rev_pnl, 2),
        "placebo_shuffled_p_value": round(float(p_value), 4),
        "paired_comparison": {
            "common_events": len(merged),
            "t24_pnl": round(merged['pnl_24h'].sum(), 2),
            "t12_pnl": round(merged['pnl_12h'].sum(), 2),
            "delta": round(diff, 2),
            "pct_events_12h_better": round((merged['pnl_12h'] > merged['pnl_24h']).mean() * 100, 1),
        }
    }
    
    out_path = OUT_DIR / "midday_convergence_results.json"
    with open(out_path, 'w') as f:
        json.dump(output, f, indent=2, default=str)
    print(f"\nResults saved to: {out_path}")
    
    # Save trades CSV
    trades_out = OUT_DIR / "midday_convergence_trades.csv"
    all_trades = pd.concat([df.assign(timepoint=label) for label, df in all_trades_by_tp.items()])
    all_trades.to_csv(trades_out, index=False)
    print(f"Trades saved to: {trades_out}")


if __name__ == '__main__':
    main()
