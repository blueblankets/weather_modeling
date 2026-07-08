"""
signal_fusion_placebo.py
========================
Placebo test for signal fusion: shuffle volume within events 500 times
and recompute buy_highest_vol PnL. Test that the volume signal's contribution
to combined PnL is not due to random chance.
"""
import numpy as np
import pandas as pd
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
np.random.seed(42)

ROOT = Path(__file__).resolve().parent.parent.parent
MARKET_DATA = ROOT / "data" / "processed" / "kalshi_allcities_t24h_2026_with_ground_truth.csv"
OUT_DIR = ROOT / "reports" / "research" / "signal_fusion_ev_volume"

KALSHI_FEE_RATE = 0.005
CORE_13_CITIES = {
    "Los Angeles": "KLAX", "Miami": "KMIA", "Atlanta": "KATL",
    "Boston": "KBOS", "Washington DC": "KDCA", "New York City": "KNYC",
    "Phoenix": "KPHX", "San Francisco": "KSFO", "Philadelphia": "KPHL",
    "Houston": "KHOU", "Denver": "KDEN", "Seattle": "KSEA",
    "Chicago": "KORD",
}

print("=" * 70)
print("PLACEBO TEST: Shuffled Volume Signal")
print("=" * 70)

# Load data
df_market = pd.read_csv(MARKET_DATA)
df_market = df_market[df_market["city"].isin(CORE_13_CITIES.keys())].copy()
df_market["t24h_yes_ask"] = pd.to_numeric(df_market["t24h_yes_ask"], errors="coerce")
df_market["t24h_midpoint"] = pd.to_numeric(df_market["t24h_midpoint"], errors="coerce")
df_market["total_volume"] = pd.to_numeric(df_market["total_volume"], errors="coerce").fillna(0)

# Real volume PnL
max_vol_idx = df_market.groupby("event_ticker")["total_volume"].idxmax()
df_real = df_market.loc[max_vol_idx]
real_pnls = []
for _, row in df_real.iterrows():
    entry_price = row["t24h_yes_ask"] if pd.notna(row["t24h_yes_ask"]) and row["t24h_yes_ask"] > 0 else row["t24h_midpoint"]
    if pd.isna(entry_price) or entry_price <= 0:
        entry_price = 0.01
    if row["result"] == "yes":
        pnl = (1 - entry_price) - entry_price * KALSHI_FEE_RATE
    else:
        pnl = -entry_price - entry_price * KALSHI_FEE_RATE
    real_pnls.append(pnl)
real_pnl = sum(real_pnls)
print(f"Real buy_highest_vol PnL: ${real_pnl:+.2f}")

# Shuffle 500 times
n_shuffles = 500
shuffled_pnls = []

for s in range(n_shuffles):
    shuffled = df_market.copy()
    
    # Shuffle volume within each event independently
    def shuffle_vol(group):
        g = group.copy()
        vols = g["total_volume"].values.copy()
        np.random.shuffle(vols)
        g["total_volume"] = vols
        return g
    
    shuffled = shuffled.groupby("event_ticker", group_keys=False).apply(shuffle_vol)
    
    # Pick highest volume bracket in shuffled data
    max_vol_idx_shuf = shuffled.groupby("event_ticker")["total_volume"].idxmax()
    df_shuf = shuffled.loc[max_vol_idx_shuf]
    
    pnls = []
    for _, row in df_shuf.iterrows():
        entry_price = row["t24h_yes_ask"] if pd.notna(row["t24h_yes_ask"]) and row["t24h_yes_ask"] > 0 else row["t24h_midpoint"]
        if pd.isna(entry_price) or entry_price <= 0:
            entry_price = 0.01
        if row["result"] == "yes":
            pnl = (1 - entry_price) - entry_price * KALSHI_FEE_RATE
        else:
            pnl = -entry_price - entry_price * KALSHI_FEE_RATE
        pnls.append(pnl)
    
    shuffled_pnls.append(sum(pnls))
    
    if (s + 1) % 100 == 0:
        print(f"  Shuffle {s + 1}/{n_shuffles} complete")

# Compute statistics
shuffled_arr = np.array(shuffled_pnls)
null_mean = float(np.mean(shuffled_arr))
null_std = float(np.std(shuffled_arr))
n_exceed = int(np.sum(shuffled_arr >= real_pnl))
p_value = (n_exceed + 1) / (n_shuffles + 1)
z_score = (real_pnl - null_mean) / null_std if null_std > 0 else 0

print(f"\n{'='*50}")
print(f"PLACEBO RESULTS")
print(f"{'='*50}")
print(f"Real PnL:         ${real_pnl:+.2f}")
print(f"Null mean:        ${null_mean:+.2f}")
print(f"Null std:         ${null_std:.2f}")
print(f"p-value:          {p_value:.4f}")
print(f"Z-score:          {z_score:.2f}")
print(f"Exceedances:      {n_exceed}/{n_shuffles}")
print(f"Significant?      {'YES' if p_value < 0.05 else 'NO'}")

# Save
import json
results = {
    "real_pnl": round(real_pnl, 2),
    "null_mean": round(null_mean, 2),
    "null_std": round(null_std, 2),
    "p_value": round(p_value, 4),
    "z_score": round(z_score, 2),
    "n_shuffles": n_shuffles,
    "n_exceedances": n_exceed,
}
with open(OUT_DIR / "placebo_results.json", "w") as f:
    json.dump(results, f, indent=2)

# Save full distribution for analysis
with open(OUT_DIR / "placebo_distribution.csv", "w") as f:
    f.write("shuffle_num,shuffled_pnl\n")
    for i, p in enumerate(shuffled_pnls):
        f.write(f"{i+1},{p:.4f}\n")

print(f"\nSaved placebo_results.json and placebo_distribution.csv")
print(f"{'='*50}")
print("DONE")
