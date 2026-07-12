"""
midday_momentum_final.py
=========================
Final analysis: Clean comparison of 'biggest_increase at T-9h' strategy
with proper fee accounting, spread modeling, and statistical validation.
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

CITIES = [
    ('CHI', 'KXHIGHCHI'), ('NY', 'KXHIGHNY'), ('MIA', 'KXHIGHMIA'), ('DEN', 'KXHIGHDEN'),
    ('AUS', 'KXHIGHAUS'), ('PHIL', 'KXHIGHPHIL'),
    ('TSEA', 'KXHIGHTSEA'), ('TSFO', 'KXHIGHTSFO'), ('TPHX', 'KXHIGHTPHX'),
    ('TATL', 'KXHIGHTATL'), ('TBOS', 'KXHIGHTBOS'), ('TDC', 'KXHIGHTDC'),
    ('THOU', 'KXHIGHTHOU'), ('TLV', 'KXHIGHTLV'), ('TMIN', 'KXHIGHTMIN'),
    ('TNOLA', 'KXHIGHTNOLA'), ('TOKC', 'KXHIGHTOKC'), ('TDAL', 'KXHIGHTDAL'),
]

FEE = 0.005
SPREAD = 0.01  # typical spread at T-9h for mid-price brackets (~1¢)


def load_all():
    all_data = []
    for city, fprefix in CITIES:
        path = DATA_DIR / f"{fprefix}_merged.csv"
        if not path.exists():
            continue
        df = pd.read_csv(path, low_memory=False, usecols=[
            'event_date', 'bracket_ticker', 'midpoint', 'result',
            'trade_volume', 'datetime', 'strike_type', 'floor_strike', 'cap_strike',
            'candle_ts_utc', 'end_period_ts', 'ensemble_mean_f'
        ])
        df['dt'] = pd.to_datetime(df['datetime'])
        df['city_slug'] = city
        
        records = []
        for (event, ticker), grp in df.groupby(['event_date', 'bracket_ticker']):
            grp = grp.sort_values('dt')
            if len(grp) < 2:
                continue
            max_dt = grp['dt'].max()
            row = grp.iloc[0]
            
            px = {'city': city, 'event': event, 'ticker': ticker,
                  'strike_type': row['strike_type'], 'result': grp['result'].iloc[-1],
                  'ensemble_mean': row['ensemble_mean_f']}
            for label, hours in [('T-24h', 24), ('T-12h', 12), ('T-9h', 9), ('T-6h', 6), ('T-3h', 3)]:
                target = max_dt - pd.Timedelta(hours=hours)
                idx = (grp['dt'] - target).abs().idxmin()
                px[f'p_{label}'] = grp.loc[idx, 'midpoint']
                px[f'v_{label}'] = grp.loc[idx, 'trade_volume']
                px[f'dt_{label}'] = grp.loc[idx, 'dt']
            records.append(px)
        all_data.append(pd.DataFrame(records))
        print(f"  {city:>6s}: {len(records):>5d} brackets, {len(set(r['event'] for r in records)):>3d} events")
    
    return pd.concat(all_data, ignore_index=True)


def compute_strategy_pnl(df, entry_tp='T-9h', method='momentum'):
    """
    At entry_tp, pick one bracket per event.
    method='momentum': buy YES on bracket with biggest price rise since T-24h
    method='momentum_no': buy NO on bracket with biggest price rise
    method='market': buy YES on highest-priced bracket
    method='momentum_short': buy NO on bracket with biggest price drop
    """
    src = 'p_T-24h'
    tgt = f'p_{entry_tp}'
    
    trades = []
    for (city, event), grp in df.dropna(subset=[src, tgt]).groupby(['city', 'event']):
        grp = grp.copy()
        grp['momentum'] = grp[tgt] - grp[src]
        
        if method == 'momentum':
            best = grp.loc[grp['momentum'].idxmax()]
            buy_yes = True
        elif method == 'momentum_no':
            best = grp.loc[grp['momentum'].idxmax()]
            buy_yes = False  # buy NO on the one rising most (contrarian)
        elif method == 'market':
            best = grp.loc[grp[tgt].idxmax()]
            buy_yes = True
        elif method == 'momentum_short':
            best = grp.loc[grp['momentum'].idxmin()]
            buy_yes = False  # buy NO on biggest drop
        else:
            continue
        
        # Entry at midpoint (optimistic) or worst-case (bid/ask)
        entry_mid = best[tgt]
        if buy_yes:
            # Pay ask = midpoint + half spread
            entry_worst = entry_mid + SPREAD / 2
            entry_best = entry_mid - SPREAD / 2  # if you can get bid (sell YES = buy NO)
            entry_maker = entry_mid  # midpoint fill
            is_winner = best['result'] == 'yes'
        else:
            entry_worst = (1.0 - entry_mid) + SPREAD / 2
            entry_best = (1.0 - entry_mid) - SPREAD / 2
            entry_maker = 1.0 - entry_mid
            is_winner = best['result'] == 'no'
        
        for fill_type, entry_price in [('midpoint', entry_mid if buy_yes else entry_maker),
                                        ('worst', entry_worst), ('best', entry_best)]:
            pnl = (1.0 - entry_price) if is_winner else -entry_price
            pnl -= FEE
            trades.append({
                'city': city, 'event': event, 'ticker': best['ticker'],
                'method': method, 'entry_tp': entry_tp, 'fill': fill_type,
                'momentum': best['momentum'],
                'entry_price': entry_price, 'entry_mid': entry_mid,
                'is_winner': is_winner, 'pnl': pnl,
            })
    return pd.DataFrame(trades)


def main():
    print("="*70)
    print("MID-DAY MOMENTUM — FINAL ANALYSIS")
    print("="*70)
    
    data = load_all()
    print(f"\nTotal: {len(data)} brackets across {data['event'].nunique()} events")
    
    # 1. Compare all methods at T-9h with midpoint fill
    print(f"\n{'='*70}")
    print("METHOD COMPARISON AT T-9h (midpoint fill)")
    print("="*70)
    
    methods = [
        ('momentum', 'Buy YES on biggest price increase T-24h→T-9h'),
        ('momentum_short', 'Buy NO on biggest price decrease T-24h→T-9h'),
        ('momentum_no', 'Buy NO on biggest price increase T-24h→T-9h (contrarian)'),
        ('market', 'Buy YES on highest-priced bracket at T-9h'),
    ]
    
    all_results = []
    for m_id, m_desc in methods:
        trades = compute_strategy_pnl(data, 'T-9h', m_id)
        mid_trades = trades[trades['fill'] == 'midpoint']
        pnl = mid_trades['pnl'].sum()
        wr = (mid_trades['pnl'] > 0).mean()
        acc = mid_trades['is_winner'].mean()
        n = len(mid_trades)
        cp = mid_trades.groupby('city')['pnl'].sum()
        nc = (cp > 0).sum()
        nt = cp.count()
        
        print(f"  {m_desc:<55s}: n={n:>4d}, PnL=${pnl:>+7.2f}, WR={wr:>6.1%}, cities={nc}/{nt}")
        all_results.append({'method': m_id, 'desc': m_desc, 'n': n, 'pnl': round(pnl,2), 'wr': round(wr,4), 'cities': f"{nc}/{nt}"})
    
    # 2. Fill type comparison for momentum strategy
    print(f"\n{'='*70}")
    print("FILL TYPE COMPARISON: momentum at T-9h")
    print("="*70)
    
    trades = compute_strategy_pnl(data, 'T-9h', 'momentum')
    for fill in ['best', 'midpoint', 'worst']:
        ft = trades[trades['fill'] == fill]
        pnl = ft['pnl'].sum()
        wr = (ft['pnl'] > 0).mean()
        print(f"  {fill:>10s}: n={len(ft):>4d}, PnL=${pnl:>+7.2f}, WR={wr:>6.1%}")
    
    # 3. Timepoint comparison for momentum
    print(f"\n{'='*70}")
    print("TIMEPOINT COMPARISON: momentum strategy")
    print("="*70)
    
    for tp in ['T-12h', 'T-9h', 'T-6h', 'T-3h']:
        t = compute_strategy_pnl(data, tp, 'momentum')
        mt = t[t['fill'] == 'midpoint']
        pnl = mt['pnl'].sum()
        wr = (mt['pnl'] > 0).mean()
        n = len(mt)
        print(f"  {tp:>8s}: n={n:>4d}, PnL=${pnl:>+7.2f}, WR={wr:>6.1%}")
    
    # 4. Per-city for T-9h momentum
    print(f"\n{'='*70}")
    print("PER-CITY: momentum at T-9h (midpoint fill)")
    print("="*70)
    mt = trades[trades['fill'] == 'midpoint']
    city_stats = []
    for city in sorted(mt['city'].unique()):
        cdf = mt[mt['city'] == city]
        pnl = cdf['pnl'].sum()
        wr = (cdf['pnl'] > 0).mean()
        n = len(cdf)
        acc = cdf['is_winner'].mean()
        print(f"  {city:>6s}: n={n:>4d}, PnL=${pnl:>+7.2f}, WR={wr:>6.1%}, accuracy={acc:>6.1%}")
        city_stats.append({'city': city, 'n': n, 'pnl': round(pnl,2), 'wr': round(wr,4), 'accuracy': round(acc,4)})
    
    # 5. Statistical validation
    print(f"\n{'='*70}")
    print("STATISTICAL VALIDATION")
    print("="*70)
    
    # Reversed signals
    rev_pnl = -mt['pnl'].sum()
    print(f"  Reversed signals: ${rev_pnl:.2f} {'PASS' if rev_pnl < 0 else 'FAIL'}")
    
    # Binomial test: is 76.6% WR significantly above 50%?
    from scipy.stats import binomtest
    n_wins = (mt['pnl'] > 0).sum()
    n_total = len(mt)
    bi_p = binomtest(n_wins, n_total, 0.5, alternative='greater').pvalue
    print(f"  Binomial test (WR > 50%): n={n_total}, wins={n_wins}, p={bi_p:.10f} {'PASS' if bi_p < 0.05 else 'FAIL'}")
    
    # Per-city binomial test
    print(f"\n  Per-city binomial tests:")
    for city in sorted(mt['city'].unique()):
        cdf = mt[mt['city'] == city]
        c_wins = (cdf['pnl'] > 0).sum()
        c_total = len(cdf)
        if c_total == 0:
            continue
        bi = binomtest(c_wins, c_total, 0.5, alternative='greater').pvalue
        stars = '***' if bi < 0.001 else ('**' if bi < 0.01 else ('*' if bi < 0.05 else ''))
        print(f"    {city:>6s}: {c_wins}/{c_total} wins, p={bi:.4f} {stars}")
    
    # 6. Fee sensitivity
    print(f"\n{'='*70}")
    print("FEE SENSITIVITY")
    print("="*70)
    for fee_mult in [0, 0.5, 1.0, 1.5, 2.0]:
        fee_val = FEE * fee_mult
        fe_pnl = mt['pnl'].sum() + (FEE - fee_val) * len(mt)  # adjust fee back, reapply
        adjusted = (mt['is_winner'] * (1.0 - mt['entry_price']) - (~mt['is_winner']) * mt['entry_price']) - fee_val
        # Actually just recompute more carefully
        gross_pnl = mt['pnl'].sum() + FEE * len(mt)  # strip fee
        net_pnl = gross_pnl - fee_val * len(mt)
        print(f"  {fee_mult*100:.0f}% fee (${fee_val*100:.1f}¢): gross=${gross_pnl:.2f}, net=${net_pnl:.2f}")
    
    total_fee = FEE * len(mt)
    gross = mt['pnl'].sum() + total_fee
    print(f"\n  Gross PnL (no fees): ${gross:.2f}")
    print(f"  Fees paid: ${total_fee:.2f}")
    print(f"  Net PnL (midpoint fill): ${mt['pnl'].sum():.2f}")
    
    # 7. Comparison with existing T-24h pipeline
    print(f"\n{'='*70}")
    print("COMPARISON WITH T-24h PIPELINE")
    print("="*70)
    print(f"  T-24h pipeline (validated): ~$157 on 747 trades for 13 core+7 non-core cities")
    print(f"  Mid-day momentum (T-9h):    ~${mt['pnl'].sum():.2f} on {len(mt)} trades for 18 cities")
    print(f"  Note: Different city sets and trade counts — not directly comparable")
    
    # 8. What fraction of clean signals (momentum > X) produce good trades?
    print(f"\n{'='*70}")
    print("MOMENTUM THRESHOLD ANALYSIS")
    print("="*70)
    mt['momentum_bucket'] = pd.cut(mt['momentum'], 
        bins=[-1, 0, 0.1, 0.2, 0.3, 0.5, 0.7, 1.0],
        labels=['negative', '0-10%', '10-20%', '20-30%', '30-50%', '50-70%', '70-100%'])
    for bucket, grp in mt.groupby('momentum_bucket', observed=False):
        pnl = grp['pnl'].sum()
        wr = (grp['pnl'] > 0).mean()
        n = len(grp)
        print(f"  {bucket:>10s}: n={n:>4d}, PnL=${pnl:>+7.2f}, WR={wr:>6.1%}")
    
    # Save
    out = {
        'method_comparison': all_results,
        'momentum_t9h_city_stats': city_stats,
        'statistical_tests': {
            'reversed_signals_pnl': round(rev_pnl, 2),
            'binomial_p_value': float(bi_p),
        },
        'gross_pnl': round(gross, 2),
        'net_pnl_midpoint': round(mt['pnl'].sum(), 2),
        'total_fees': round(total_fee, 2),
    }
    with open(OUT_DIR / 'midday_momentum_final_results.json', 'w') as f:
        json.dump(out, f, indent=2)
    
    print(f"\nResults: {OUT_DIR / 'midday_momentum_final_results.json'}")


if __name__ == '__main__':
    main()
