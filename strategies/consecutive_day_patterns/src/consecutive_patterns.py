"""
consecutive_day_patterns.py
============================
Explore patterns in how the market prices consecutive days.

Ideas:
1. After a large delta_mu (market was very wrong), does the next day's
   pricing adjust too much or too little?
2. Streaks: do 3+ consecutive days of similar weather lead to 
   overconfidence in the pricing of the next day?
3. Weekend effect: are Monday prices less accurate (less trading on weekends)?
4. Holiday effect: similar to weekend

These are all microstructure effects that wouldn't be captured by
weather model features.
"""
import pandas as pd
import numpy as np
from pathlib import Path
from scipy import stats

ROOT = Path(__file__).parent.parent.parent.parent
DATA = ROOT / "strategies" / "weather_model_error_lax_t24h" / "data" / "processed"
ST = ROOT / "strategies" / "consecutive_day_patterns"

ml = pd.read_csv(DATA / "ml_dataset.csv")
ml['event_date'] = pd.to_datetime(ml['event_date'])
ml = ml.sort_values('event_date').reset_index(drop=True)
ml = ml.dropna(subset=['delta_mu', 'sigma_k', 'mu_k']).copy()

# Add calendar features
ml['day_of_week'] = ml['event_date'].dt.dayofweek
ml['month'] = ml['event_date'].dt.month
ml['is_weekend'] = ml['day_of_week'].isin([5, 6]).astype(int)
ml['is_monday'] = (ml['day_of_week'] == 0).astype(int)

# Add lag features
ml['prev_delta_mu'] = ml['delta_mu'].shift(1)
ml['prev_mu_k'] = ml['mu_k'].shift(1)
ml['prev_actual'] = ml['actual_temp'].shift(1)

# Streak: consecutive days where market error was in same direction
ml['error_sign'] = np.sign(ml['delta_mu'])
ml['streak'] = 0
for i in range(1, len(ml)):
    if ml['error_sign'].iloc[i] == ml['error_sign'].iloc[i-1]:
        ml.loc[ml.index[i], 'streak'] = ml['streak'].iloc[i-1] + 1
    else:
        ml.loc[ml.index[i], 'streak'] = 0

# Absolute error streak
ml['abs_error'] = ml['delta_mu'].abs()
ml['above_median_error'] = (ml['abs_error'] > ml['abs_error'].median()).astype(int)
ml['big_error_streak'] = 0
for i in range(1, len(ml)):
    if ml['above_median_error'].iloc[i] == 1 and ml['above_median_error'].iloc[i-1] == 1:
        ml.loc[ml.index[i], 'big_error_streak'] = ml['big_error_streak'].iloc[i-1] + 1
    else:
        ml.loc[ml.index[i], 'big_error_streak'] = 0

print("=" * 70)
print("CONSECUTIVE DAY PATTERNS")
print("=" * 70)

# 1. Weekend effect
print("\n1. WEEKEND EFFECT")
print("-" * 50)
for name, mask in [("Weekdays", ml['is_weekend'] == 0), ("Weekends", ml['is_weekend'] == 1)]:
    sub = ml[mask]
    if len(sub) < 5:
        continue
    print(f"  {name:15s}: N={len(sub):3d}  mean_dmu={sub['delta_mu'].mean():+.2f}F  "
          f"abs_error={sub['abs_error'].mean():.2f}F  sigma_k={sub['sigma_k'].mean():.2f}F")

# 2. Monday effect (first trading day after weekend)
print("\n2. MONDAY EFFECT")
print("-" * 50)
for name, mask in [("Mondays", ml['is_monday'] == 1), ("Tue-Fri", ml['is_monday'] == 0)]:
    sub = ml[mask]
    print(f"  {name:15s}: N={len(sub):3d}  mean_dmu={sub['delta_mu'].mean():+.2f}F  "
          f"abs_error={sub['abs_error'].mean():.2f}F  sigma_k={sub['sigma_k'].mean():.2f}F")

# 3. After big error: does the market over-correct?
print("\n3. AFTER A BIG ERROR (|delta_mu| > 2F)")
print("-" * 50)

ml['big_error'] = (ml['abs_error'] > 2.0).astype(int)
ml['day_after_big_error'] = ml['big_error'].shift(1).fillna(0).astype(int)

after_big = ml[ml['day_after_big_error'] == 1]
normal = ml[ml['day_after_big_error'] == 0]
print(f"  Day after big error:  N={len(after_big):3d}  mean_dmu={after_big['delta_mu'].mean():+.2f}F  "
      f"abs_error={after_big['abs_error'].mean():.2f}F")
print(f"  Normal days:          N={len(normal):3d}  mean_dmu={normal['delta_mu'].mean():+.2f}F  "
      f"abs_error={normal['abs_error'].mean():.2f}F")

# 4. Streak effect: do consecutive same-direction errors show anything?
print("\n4. ERROR STREAK EFFECT")
print("-" * 50)
for streak_len in [0, 1, 2, 3]:
    sub = ml[ml['streak'] == streak_len]
    if len(sub) < 5:
        continue
    # What happens on the NEXT day after this streak?
    next_day = ml[ml['streak'].shift(1).fillna(0) == streak_len]
    next_day = next_day[next_day.index != ml.index[0]]  # remove first row
    if len(next_day) < 5:
        continue
    # Direction: does the market tend to reverse after a streak?
    # If streak of positive errors, does next day have negative error?
    sign = 1 if streak_len > 0 else 0
    reversal = next_day['delta_mu'].mean() * (-1 if streak_len > 0 else 1)
    print(f"  {streak_len:2d}+ same-direction errors: "
          f"next_day_dmu={next_day['delta_mu'].mean():+.3f}F  "
          f"abs_error={next_day['abs_error'].mean():.2f}F  "
          f"N={len(next_day):3d}")

# 5. Does today's mu_k - yesterday's actual predict tomorrow's delta_mu?
print("\n5. MARKET EXTRAPOLATION FROM YESTERDAY'S WEATHER")
print("-" * 50)

# If yesterday was 75F and today's market says mu_k=72F, is that an under-reaction?
# Or if yesterday was 75F and mu_k=78F, is that over-extrapolation?
ml['yesterday_temp_gap'] = ml['mu_k'] - ml['prev_actual']
corr = ml['yesterday_temp_gap'].corr(ml['delta_mu'])
print(f"  Correlation (mu_k - prev_actual) vs delta_mu: {corr:.3f}")
print(f"  Interpretation: if correlation is positive, market under-reacts to yesterday")
print(f"  If negative, market over-extrapolates from yesterday")

# Split into quintiles
if ml['yesterday_temp_gap'].notna().sum() > 10:
    ml['gap_q'] = pd.qcut(ml['yesterday_temp_gap'], 5, labels=['Q1(low)','Q2','Q3','Q4','Q5(high)'], duplicates='drop')
    print(f"\n  Mean delta_mu by yesterday_temp_gap quintile:")
    for q, grp in ml.groupby('gap_q', observed=True):
        print(f"    {q:>10}: N={len(grp):3d}  gap={grp['yesterday_temp_gap'].mean():+.1f}F  "
              f"dmu={grp['delta_mu'].mean():+.2f}F  abs_err={grp['abs_error'].mean():.2f}F")

# 6. Monthly seasonality
print("\n\n6. MONTHLY SEASONALITY")
print("-" * 50)
monthly = ml.groupby('month').agg(
    n=('delta_mu', 'count'),
    mean_dmu=('delta_mu', 'mean'),
    abs_error=('abs_error', 'mean'),
    sigma_k=('sigma_k', 'mean')
)
for m, row in monthly.iterrows():
    print(f"  Month {m:2d}: N={int(row['n']):3d}  dmu={row['mean_dmu']:+.2f}F  "
          f"abs_err={row['abs_error']:.2f}F  sigma_k={row['sigma_k']:.2f}F")
