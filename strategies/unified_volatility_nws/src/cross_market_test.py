"""
cross_market_test.py
====================
Test if the unified volatility + NWS strategy generalizes to:
1. KXLOWTLAX (LAX low temperature) 
2. KXHIGHNY (NYC high temperature)

The NWS>METAR logic should apply to low temps too — NWS CLI captures
intra-hour extreme values that hourly METARs miss.
"""
import pandas as pd
import numpy as np
from pathlib import Path
from scipy import stats

ROOT = Path(__file__).parent.parent.parent.parent
RAW = ROOT / "data" / "raw"
EXT = ROOT / "data" / "external"
STRAT = ROOT / "strategies" / "unified_volatility_nws"

def maker_fee(price):
    return 0.25 * 0.07 * price * (1 - price)

def test_series(series_ticker, temp_type, station, label):
    """Test the unified strategy on a different series."""
    
    # Load Kalshi data
    csv_path = RAW / f"{series_ticker}_prices.csv"
    if not csv_path.exists():
        print(f"{label}: No price data found")
        return
    
    df = pd.read_csv(csv_path)
    
    # Need result column — check if it exists
    if 'result' not in df.columns or df['result'].isna().all():
        print(f"{label}: No result data (markets may not be settled yet)")
        return
    
    # Convert types
    df['event_date'] = pd.to_datetime(df['event_date'])
    df['kalshi_won'] = (df['result'] == 'yes').astype(int)
    
    for c in ['yes_bid', 'yes_ask', 'yes_mid']:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors='coerce')
    
    # Use yes_mid as midpoint if t24h_midpoint doesn't exist
    if 't24h_midpoint' not in df.columns and 'yes_mid' in df.columns:
        df['t24h_midpoint'] = df['yes_mid']
    
    df = df.dropna(subset=['t24h_midpoint', 'kalshi_won'])
    
    # Load ACIS for NWS temperatures
    acis = pd.read_csv(EXT / f"acis_{station}_daily.csv")
    acis['event_date'] = pd.to_datetime(acis['date'])
    
    # For low temps: use mint column
    # For high temps: use maxt column
    temp_col = 'mint' if temp_type == 'low' else 'maxt'
    
    acis = acis[['event_date', temp_col]].rename(columns={temp_col: 'actual_temp_acis'})
    df = df.merge(acis, on='event_date', how='left')
    
    # Fill actual_temp from ACIS if available
    if 'actual_temp' in df.columns:
        df['actual_temp'] = pd.to_numeric(df['actual_temp'], errors='coerce')
        df['actual_temp'] = df['actual_temp'].fillna(df['actual_temp_acis'])
    else:
        df['actual_temp'] = df['actual_temp_acis']
    
    df = df.dropna(subset=['actual_temp'])
    
    # Load METAR data for the station
    # We have KLAX METAR data. For NYC we'd need different METAR.
    # For now, skip NWS>METAR condition for non-LAX stations.
    if station == 'KLAX':
        metar = pd.read_csv(ROOT / "strategies" / "weather_model_error_lax_t24h" / "data" / "processed" / "iem_klax_metar.csv")
    else:
        print(f"{label}: No METAR data available for this station")
        nws_filter = slice(None)  # Don't filter, test unconditional
        has_nws = False
        df['nws_higher'] = 1  # All days
        return  # Skip for now
    
    metar['date'] = pd.to_datetime(metar['date'])
    metar_daily = metar.groupby('date').agg(max_temp_metar=('temp_f', 'max'), min_temp_metar=('temp_f', 'min')).reset_index()
    metar_daily.columns = ['event_date', 'max_temp_metar', 'min_temp_metar']
    
    # For low temps: compare NWS min to METAR min
    # For high temps: compare NWS max to METAR max
    if temp_type == 'low':
        metar_col = 'min_temp_metar'
        # NWS mint should be LOWER than METAR min on average (captures intra-hour dips)
        df = df.merge(metar_daily[['event_date', metar_col]], on='event_date', how='left')
        df['metar_extreme'] = df[metar_col]
        df['nws_minus_metar'] = df['actual_temp'] - df['metar_extreme']
    else:
        metar_col = 'max_temp_metar'
        df = df.merge(metar_daily[['event_date', metar_col]], on='event_date', how='left')
        df['metar_extreme'] = df[metar_col]
        df['nws_minus_metar'] = df['actual_temp'] - df['metar_extreme']
    
    df['nws_higher'] = (df['nws_minus_metar'] > 0).astype(int)
    has_nws = True
    
    # Rank brackets
    def rank_brackets(group):
        group = group.sort_values('t24h_midpoint', ascending=False)
        group['rank'] = range(1, len(group) + 1)
        return group
    
    df = df.groupby('event_date', group_keys=False).apply(rank_brackets)
    
    # Test: volatility trade, unconditional
    buy = df[df['rank'] == 1].copy()
    sell = df[df['rank'] >= 3].copy()
    
    buy['net'] = buy.apply(lambda r: (1 - r['yes_ask']) if 'yes_ask' in buy.columns and r['kalshi_won'] == 1 else -r['yes_ask'], axis=1) 
    buy['net'] -= buy['yes_ask'].apply(maker_fee)
    sell['net'] = sell.apply(lambda r: r['yes_bid'] if r['kalshi_won'] == 0 else -(1 - r['yes_bid']), axis=1)
    sell['net'] -= sell['yes_bid'].apply(maker_fee)
    
    combined = pd.concat([buy['net'], sell['net']])
    
    if has_nws:
        nws_days = df[df['nws_higher'] == 1]
        buy_nws = nws_days[nws_days['rank'] == 1].copy()
        sell_nws = nws_days[nws_days['rank'] >= 3].copy()
        buy_nws['net'] = buy_nws.apply(lambda r: (1 - r['yes_ask']) if r['kalshi_won'] == 1 else -r['yes_ask'], axis=1) - buy_nws['yes_ask'].apply(maker_fee)
        sell_nws['net'] = sell_nws.apply(lambda r: r['yes_bid'] if r['kalshi_won'] == 0 else -(1 - r['yes_bid']), axis=1) - sell_nws['yes_bid'].apply(maker_fee)
        combined_nws = pd.concat([buy_nws['net'], sell_nws['net']])
    
    print(f"\n{'=' * 70}")
    print(f"{label}")
    print(f"=" * 70)
    
    for cond_name, cond_data in [
        ("Unconditional", combined),
        ("On NWS>METAR days", combined_nws) if has_nws else (),
    ]:
        if isinstance(cond_data, str):
            continue
        total = cond_data.sum()
        mean_n = cond_data.mean()
        sh = mean_n / cond_data.std() * np.sqrt(365) if cond_data.std() > 0 else 0
        t, p = stats.ttest_1samp(cond_data, 0)
        n_events = df['event_date'].nunique()
        gross = cond_data[cond_data > 0].sum() + cond_data[cond_data < 0].sum()  # doesn't work, skip
        print(f"  {cond_name:25s}: N={len(cond_data):4d}  Net=${total*100:+8.2f}  Sharpe={sh:+.2f}  p={p:.4f}")
    
    # Show NWS discrepancy stats if available
    if has_nws:
        nws_gt = (df['nws_minus_metar'] > 0).mean()
        mean_disc = df['nws_minus_metar'].mean()
        print(f"  NWS discrepancy: mean={mean_disc:+.3f}F, NWS>METAR={nws_gt:.0%}")

# Test each series
test_series("KXHIGHLAX", "high", "KLAX", "LAX HIGH TEMP")
test_series("KXLOWTLAX", "low", "KLAX", "LAX LOW TEMP")
test_series("KXHIGHNY", "high", "KNYC", "NYC HIGH TEMP")
