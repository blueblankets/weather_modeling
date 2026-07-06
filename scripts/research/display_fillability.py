"""Print conditional fillability details for key cities."""
import json

with open('data/paper_trading/deep_fillability_analysis.json') as f:
    data = json.load(f)

CITIES = ['Los Angeles', 'New York', 'Chicago', 'Austin', 'Phoenix', 'Houston', 'Miami', 'Denver']

for city in CITIES:
    c = data.get(city)
    if not c:
        continue
    print(f'\n{"="*60}')
    print(f'{city}')
    print('='*60)

    # Bid-level (top 10 by frequency)
    bids = sorted([b for b in c['bid_bucket_fillability'] if b['n_minutes'] > 100],
                  key=lambda x: -x['n_minutes'])[:10]
    print('\n  BID-LEVEL FILLABILITY (top 10):')
    for b in bids:
        pct = b['pct_with_vol']
        print(f'    bid=${b["yes_bid_open"]:.4f}  n_min={b["n_minutes"]:>8,d}  pct_vol={pct:>6.1f}%  med_vol={b["median_vol"]:>6.0f}')

    # Rank detail
    print('\n  RANK FILLABILITY:')
    for r in c['rank_fillability']:
        print(f'    R{r["rank"]}:  n_min={r["n_minutes"]:>8,d}  pct_vol={r["pct_with_vol"]:>6.1f}%  med_bid=${r["median_bid"]:.4f}  med_ask=${r["median_ask"]:.4f}')

    # TTE
    print('\n  TIME-TO-EXPIRY:')
    for t in sorted(c['tte_fillability'], key=lambda x: str(x.get('tte_bucket', ''))):
        if t['n_minutes'] > 100 and t.get('tte_bucket'):
            print(f'    TTE={t["tte_bucket"]:<10s}  n_min={t["n_minutes"]:>8,d}  pct_vol={t["pct_with_vol"]:>6.1f}%  med_bid=${t["median_bid"]:.4f}')

    # Hour
    print('\n  HOUR OF DAY (UTC):')
    for h in sorted(c['hour_fillability'], key=lambda x: x['hour_utc']):
        print(f'    h{h["hour_utc"]:>3d}:00  n_min={h["n_minutes"]:>8,d}  pct_vol={h["pct_with_vol"]:>6.1f}%  spread={h["median_spread"]:.4f}  med_bid=${h["median_bid"]:.4f}')

    # R4+ stability
    s = c.get('r4plus_stability', {})
    if s:
        print(f'\n  R4+ STABILITY:')
        print(f'    Mean n minutes: {s["mean_n_minutes"]:.1f}')
        print(f'    Mean bid changes: {s["mean_n_bid_changes"]:.1f}')
        print(f'    Mean bid range: {s["mean_bid_range"]:.4f}')
        print(f'    Pct bucket unchanged: {s["pct_bid_unchanged"]:.1f}%')
        print(f'    Pct with any trade: {s["pct_with_any_trade"]:.1f}%')

print('\n\n=== ALL-CITY AGGREGATE ===')
# Cross-city summary of key conditional factors
for dim in ['bid_bucket_fillability', 'hour_fillability']:
    print(f'\n  Dimension: {dim}')
    # Aggregate across all cities
    agg = {}
    for city, c in data.items():
        for row in c.get(dim, []):
            key = str(row.get('yes_bid_open' if 'bid' in dim else 'hour_utc', ''))
            if key not in agg:
                agg[key] = {'n_min': 0, 'n_vol': 0}
            agg[key]['n_min'] += row['n_minutes']
            agg[key]['n_vol'] += row.get('n_with_vol', 0)
    for key in sorted(agg.keys(), key=lambda k: -agg[k]['n_min'])[:15]:
        pct = agg[key]['n_vol'] / agg[key]['n_min'] * 100 if agg[key]['n_min'] > 0 else 0
        print(f'    {key:<10s}  n_min={agg[key]["n_min"]:>10,d}  pct_vol={pct:>5.1f}%')
