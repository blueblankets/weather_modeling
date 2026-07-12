"""
midday_momentum_analysis.py
============================
Test whether intraday price momentum (change in bracket price from T-24h to
mid-day) predicts the eventual winning bracket.

Hypothesis: Brackets that show the strongest price increase between T-24h and
T-12h are more likely to be the eventual winner. If we can exploit this
momentum signal with a simple rule (buy the bracket with the biggest price
increase at T-12h), it could form an intraday re-evaluation strategy.

This is a pure price-based test — no ensemble model needed.
"""

import pandas as pd
import numpy as np
from pathlib import Path
import json
import warnings
warnings.filterwarnings('ignore')

ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = ROOT / "data" / "processed" / "merged_1min"
OUT_DIR = ROOT / "reports" / "research" / "settlement_time_convergence"
OUT_DIR.mkdir(parents=True, exist_ok=True)

CITY_FILES = {
    'CHI': 'KXHIGHCHI',
    'NY': 'KXHIGHNY',
    'MIA': 'KXHIGHMIA',
    'DEN': 'KXHIGHDEN',
    'AUS': 'KXHIGHAUS',
    'PHIL': 'KXHIGHPHIL',
    'TSEA': 'KXHIGHTSEA',
    'TSFO': 'KXHIGHTSFO',
    'TPHX': 'KXHIGHTPHX',
    'TATL': 'KXHIGHTATL',
    'TBOS': 'KXHIGHTBOS',
    'TDC': 'KXHIGHTDC',
    'THOU': 'KXHIGHTHOU',
    'TLV': 'KXHIGHTLV',
    'TMIN': 'KXHIGHTMIN',
    'TNOLA': 'KXHIGHTNOLA',
    'TOKC': 'KXHIGHTOKC',
    'TDAL': 'KXHIGHTDAL',
}

FEE = 0.005

TIMEPOINTS = {
    'T-24h': 24,
    'T-12h': 12,
    'T-9h': 9,
    'T-6h': 6,
    'T-3h': 3,
}


def load_and_extract(city, fprefix):
    path = DATA_DIR / f"{fprefix}_merged.csv"
    if not path.exists():
        return None
    df = pd.read_csv(path, low_memory=False)
    df['dt'] = pd.to_datetime(df['datetime'])
    
    records = []
    for (event, ticker), grp in df.groupby(['event_date', 'bracket_ticker']):
        grp = grp.sort_values('dt')
        if len(grp) == 0:
            continue
        max_dt = grp['dt'].max()
        row = grp.iloc[0]
        
        rec = {
            'city': city,
            'event': event,
            'ticker': ticker,
            'strike_type': row['strike_type'],
            'floor_strike': row['floor_strike'],
            'cap_strike': row['cap_strike'],
            'result': grp['result'].iloc[-1],
        }
        for label, hours in TIMEPOINTS.items():
            target = max_dt - pd.Timedelta(hours=hours)
            idx = (grp['dt'] - target).abs().idxmin()
            rec[f'price_{label}'] = grp.loc[idx, 'midpoint']
            rec[f'tvol_{label}'] = grp.loc[idx, 'trade_volume']
        records.append(rec)
    return pd.DataFrame(records)


def test_momentum_strategy(prices_df, from_tp='T-24h', to_tp='T-12h', threshold='all'):
    """
    Strategy: For each event, buy the bracket whose price increased the MOST
    between `from_tp` and `to_tp`. Only trade if the increase exceeds a threshold.
    """
    src_col = f'price_{from_tp}'
    tgt_col = f'price_{to_tp}'
    
    trades = []
    for (city, event), grp in prices_df.dropna(subset=[src_col, tgt_col]).groupby(['city', 'event']):
        grp = grp.copy()
        grp['momentum'] = grp[tgt_col] - grp[src_col]
        
        best = grp.loc[grp['momentum'].idxmax()]
        
        # Apply threshold
        if threshold != 'all' and best['momentum'] < threshold:
            continue
        
        # Buy YES on the bracket with highest momentum
        price_paid = best[tgt_col]
        is_winner = best['result'] == 'yes'
        pnl = (1.0 - price_paid) if is_winner else -price_paid
        pnl -= FEE
        
        trades.append({
            'city': city,
            'event': event,
            'ticker': best['ticker'],
            f'momentum_{from_tp}_to_{to_tp}': best['momentum'],
            f'entry_price_{to_tp}': price_paid,
            'is_winner': is_winner,
            'pnl': pnl,
        })
    
    return pd.DataFrame(trades)


def test_any_momentum_strategy(prices_df, from_tp='T-24h', to_tp='T-12h', method='biggest_increase'):
    """
    Strategy variants:
    - 'biggest_increase': buy the bracket with biggest price increase
    - 'biggest_decrease': buy NO on the bracket with biggest price decrease (sell YES = buy NO at 1-price)
    - 'most_volume': buy the bracket with most trade volume at target time
    - 'highest_price': buy the bracket with highest price at target time
    """
    src_col = f'price_{from_tp}'
    tgt_col = f'price_{to_tp}'
    vol_col = f'tvol_{to_tp}'
    
    trades = []
    for (city, event), grp in prices_df.dropna(subset=[src_col, tgt_col]).groupby(['city', 'event']):
        grp = grp.copy()
        grp['momentum'] = grp[tgt_col] - grp[src_col]
        grp['return'] = np.where(grp[src_col] > 0, grp['momentum'] / grp[src_col], 0)
        
        if method == 'biggest_increase':
            best = grp.loc[grp['momentum'].idxmax()]
        elif method == 'biggest_decrease':
            best = grp.loc[grp['momentum'].idxmin()]
        elif method == 'most_volume':
            best = grp.loc[grp[vol_col].idxmax()]
        elif method == 'highest_price':
            best = grp.loc[grp[tgt_col].idxmax()]
        else:
            continue
        
        # For biggest_increase and highest_price: buy YES
        # For biggest_decrease: buy NO (= sell YES)
        if method == 'biggest_decrease':
            # Buying NO = selling YES = price = 1 - current_midpoint
            price_paid = 1.0 - best[tgt_col]
            is_winner = best['result'] == 'no'
        else:
            price_paid = best[tgt_col]
            is_winner = best['result'] == 'yes'
        
        pnl = (1.0 - price_paid) if is_winner else -price_paid
        pnl -= FEE
        
        trades.append({
            'city': city,
            'event': event,
            'ticker': best['ticker'],
            'method': method,
            'momentum': best['momentum'],
            'entry_price': price_paid,
            'is_winner': is_winner,
            'pnl': pnl,
        })
    
    return pd.DataFrame(trades)


def main():
    print("="*70)
    print("MID-DAY MOMENTUM STRATEGY ANALYSIS")
    print("="*70)
    
    # Load all cities
    all_prices = {}
    for city, fprefix in CITY_FILES.items():
        prices = load_and_extract(city, fprefix)
        if prices is None:
            continue
        all_prices[city] = prices
        print(f"  {city:>6s}: {len(prices):>5d} brackets, {prices['event'].nunique():>3d} events")
    
    combined = pd.concat(all_prices.values(), ignore_index=True)
    print(f"\nTotal: {len(combined)} brackets across {combined['event'].nunique()} events")
    
    # Test each strategy variant for each timepoint transition
    methods = ['biggest_increase', 'biggest_decrease', 'highest_price', 'most_volume']
    transitions = [('T-24h', 'T-12h'), ('T-24h', 'T-9h'), ('T-12h', 'T-9h'), ('T-12h', 'T-6h')]
    
    all_results = []
    
    for method in methods:
        print(f"\n" + "="*70)
        print(f"STRATEGY: {method}")
        print("="*70)
        
        for from_tp, to_tp in transitions:
            trades = test_any_momentum_strategy(combined, from_tp, to_tp, method)
            if len(trades) == 0:
                continue
            total_pnl = trades['pnl'].sum()
            wr = (trades['pnl'] > 0).mean()
            city_pnls = trades.groupby('city')['pnl'].sum()
            profitable = (city_pnls > 0).sum()
            total_cities = city_pnls.count()
            top_win = (trades['is_winner']).mean()
            
            print(f"  {from_tp:>8s} -> {to_tp:<8s}: n={len(trades):>4d}, "
                  f"PnL=${total_pnl:>+7.2f}, WR={wr:>6.1%}, "
                  f"cities={profitable}/{total_cities}, "
                  f"correct={top_win:>6.1%}")
            
            all_results.append({
                'method': method,
                'from_tp': from_tp,
                'to_tp': to_tp,
                'n_trades': len(trades),
                'total_pnl': round(total_pnl, 2),
                'win_rate': round(wr, 4),
                'top_win_accuracy': round(top_win, 4),
                'profitable_cities': f"{profitable}/{total_cities}",
            })
    
    # Which method produces the best results at T-12h from T-24h?
    print("\n" + "="*70)
    print("BEST METHOD AT T-12h (from T-24h)")
    print("="*70)
    
    for method in methods:
        trades = test_any_momentum_strategy(combined, 'T-24h', 'T-12h', method)
        if len(trades) == 0:
            continue
        pnl = trades['pnl'].sum()
        wr = (trades['pnl'] > 0).mean()
        top_win = trades['is_winner'].mean()
        city_pnls = trades.groupby('city')['pnl'].sum()
        profitable = (city_pnls > 0).sum()
        print(f"  {method:>20s}: n={len(trades):>4d}, PnL=${pnl:>+7.2f}, WR={wr:>6.1%}, "
              f"correct={top_win:>6.1%}, cities={profitable}/{city_pnls.count()}")
    
    # Sanity check: what's the natural accuracy of "buy the bracket with highest price at T-X"?
    print("\n" + "="*70)
    print("BASELINE: Buy highest-priced bracket at each timepoint")
    print("(The market's own prediction of the winner)")
    print("="*70)
    for tp in TIMEPOINTS:
        trades = test_any_momentum_strategy(combined, 'T-24h', tp, 'highest_price')
        if len(trades) == 0:
            continue
        pnl = trades['pnl'].sum()
        wr = (trades['pnl'] > 0).mean()
        top_win = trades['is_winner'].mean()
        print(f"  {tp:>8s}: n={len(trades):>4d}, PnL=${pnl:>+7.2f}, WR={wr:>6.1%}, accuracy={top_win:>6.1%}")
    
    # Detailed check on CHI for the "biggest increase" method
    print("\n" + "="*70)
    print("DETAILED CHI ANALYSIS: Biggest price increase T-24h -> T-12h")
    print("="*70)
    chi = all_prices.get('CHI')
    if chi is not None:
        chi_trades = test_any_momentum_strategy(chi, 'T-24h', 'T-12h', 'biggest_increase')
        print(f"  Total trades: {len(chi_trades)}")
        print(f"  Total PnL: ${chi_trades['pnl'].sum():.2f}")
        print(f"  Win Rate: {(chi_trades['pnl'] > 0).mean():.1%}")
        print(f"  Accuracy (picked actual winner): {chi_trades['is_winner'].mean():.1%}")
        
        # Show top 5 and bottom 5 by PnL
        print("\n  Top 5 by PnL:")
        print(chi_trades.nlargest(5, 'pnl')[['event', 'ticker', 'entry_price', 'momentum', 'is_winner', 'pnl']].to_string())
        print("\n  Bottom 5 by PnL:")
        print(chi_trades.nsmallest(5, 'pnl')[['event', 'ticker', 'entry_price', 'momentum', 'is_winner', 'pnl']].to_string())
        
        # Scatter: momentum vs PnL
        print(f"\n  Momentum distribution: mean={chi_trades['momentum'].mean():.4f}, "
              f"median={chi_trades['momentum'].median():.4f}, "
              f"min={chi_trades['momentum'].min():.4f}, max={chi_trades['momentum'].max():.4f}")
        print(f"  Correlation (momentum vs PnL): {chi_trades['momentum'].corr(chi_trades['pnl']):.4f}")
    
    # Save
    out_path = OUT_DIR / 'midday_momentum_results.json'
    with open(out_path, 'w') as f:
        json.dump({'results': all_results}, f, indent=2)
    print(f"\nResults: {out_path}")


if __name__ == '__main__':
    main()
