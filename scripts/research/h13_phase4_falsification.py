"""
H13 Phase 4: Falsification tests — SELL maker on expansion.
Check F4 (placebo) and F5 (fee sensitivity).
"""
import pandas as pd, numpy as np, os, json, time
from scipy import stats

OUTPUT_DIR = "reports/research/h13_fair_value_gated_passive_execution"
TAKER_FEE = 0.007
DATA_DIR = "data/processed/merged_1min"

CITIES = [
    "KXHIGHAUS", "KXHIGHCHI", "KXHIGHDEN", "KXHIGHLAX", "KXHIGHMIA",
    "KXHIGHNY", "KXHIGHPHIL", "KXHIGHTATL", "KXHIGHTBOS", "KXHIGHTDAL",
    "KXHIGHTDC", "KXHIGHTHOU", "KXHIGHTLV", "KXHIGHTMIN", "KXHIGHTNOLA",
    "KXHIGHTOKC", "KXHIGHTSEA", "KXHIGHTSFO", "KXHIGHTPHX",
]

def get_pnls(city, fp, direction="SELL", hold=5, perc=0.05, fee=0.007):
    df = pd.read_csv(fp, usecols=["bracket_ticker","candle_ts_utc","event_date",
        "yes_bid_open","yes_ask_open","midpoint"],
        parse_dates=["candle_ts_utc","event_date"], low_memory=False)
    df = df[(df["yes_bid_open"]>0)&(df["yes_ask_open"]>0)&(df["midpoint"]>0)
        &(df["yes_ask_open"]>df["yes_bid_open"])]
    df = df.sort_values(["bracket_ticker","candle_ts_utc"]).reset_index(drop=True)
    
    out = pd.DataFrame(index=df.index)
    out["event_date"] = df["event_date"]
    out["bracket_ticker"] = df["bracket_ticker"]
    out["bid"] = df["yes_bid_open"]; out["ask"] = df["yes_ask_open"]
    out["spread"] = out["ask"] - out["bid"]
    gb = out.groupby("bracket_ticker")
    out["spread_change"] = gb["spread"].diff()
    
    train = out[out["event_date"] <= "2026-02-14"]
    test = out[out["event_date"] > "2026-02-14"]
    
    tr = train.dropna(subset=["spread_change", "spread"])
    thr = tr["spread_change"].quantile(perc)
    ethr = tr["spread_change"].quantile(1-perc)
    
    test_v = test.dropna(subset=["spread_change", "spread", "bid", "ask"]).reset_index(drop=True)
    
    if direction == "BUY":
        idxs = test_v.index[test_v["spread_change"] <= thr].tolist()
        ep_col = "bid"
    else:
        idxs = test_v.index[test_v["spread_change"] >= ethr].tolist()
        ep_col = "ask"
    
    pnls = []
    for idx in idxs:
        ex = idx + hold
        if ex >= len(test_v): continue
        e = test_v.iloc[ex]
        entry = test_v.iloc[idx]
        if e["bracket_ticker"] != entry["bracket_ticker"] or e["event_date"] != entry["event_date"]: continue
        
        if direction == "BUY":
            pnls.append((e["bid"] - entry["bid"]) - fee)
        else:
            pnls.append((entry["ask"] - e["ask"]) - fee)
    
    return np.array(pnls)

# ===== F4: PLACEBO TEST =====
# Shuffle the entry indices (randomize signal timing) — if the edge is real,
# shuffled signals should produce zero or negative PnL.
print("="*60)
print("F4: PLACEBO TEST — Shuffled entry times (SELL maker, h=5)")
print("="*60)

np.random.seed(42)
placebo_pnls_all = []
real_pnls_all = []

for city in CITIES:
    fp = os.path.join(DATA_DIR, f"{city}_merged.csv")
    if not os.path.exists(fp): continue
    
    real_pnls = get_pnls(city, fp, direction="SELL", hold=5)
    real_pnls_all.extend(real_pnls.tolist())
    
    # Placebo: shuffle the indices for each city
    df = pd.read_csv(fp, usecols=["bracket_ticker","candle_ts_utc","event_date",
        "yes_bid_open","yes_ask_open","midpoint"],
        parse_dates=["candle_ts_utc","event_date"], low_memory=False)
    df = df[(df["yes_bid_open"]>0)&(df["yes_ask_open"]>0)&(df["midpoint"]>0)
        &(df["yes_ask_open"]>df["yes_bid_open"])]
    df = df.sort_values(["bracket_ticker","candle_ts_utc"]).reset_index(drop=True)
    
    out = pd.DataFrame(index=df.index)
    out["event_date"] = df["event_date"]
    out["bracket_ticker"] = df["bracket_ticker"]
    out["bid"] = df["yes_bid_open"]; out["ask"] = df["yes_ask_open"]
    out["spread"] = out["ask"] - out["bid"]
    gb = out.groupby("bracket_ticker")
    out["spread_change"] = gb["spread"].diff()
    
    train = out[out["event_date"] <= "2026-02-14"]
    test = out[out["event_date"] > "2026-02-14"]
    tr = train.dropna(subset=["spread_change", "spread"])
    ethr = tr["spread_change"].quantile(0.95)
    
    test_v = test.dropna(subset=["spread_change", "spread", "bid", "ask"]).reset_index(drop=True)
    
    # Placebo: get all VALID indices (same dropna as test_v), then pick random ones
    test_v_all = test.dropna(subset=["spread_change", "spread", "bid", "ask"]).reset_index(drop=True)
    all_idx = test_v_all.index.tolist()
    n_to_sample = min(len(all_idx), sum(test_v["spread_change"] >= ethr))
    np.random.seed(42)  # Same seed for reproducibility
    placebo_idxs = np.random.choice(all_idx, n_to_sample, replace=False).tolist()
    
    pnls_p = []
    for idx in placebo_idxs:
        ex = idx + 5
        if ex >= len(test_v_all): continue
        e = test_v_all.iloc[ex]
        entry = test_v_all.iloc[idx]
        if e["bracket_ticker"] != entry["bracket_ticker"] or e["event_date"] != entry["event_date"]: continue
        pnls_p.append((entry["ask"] - e["ask"]) - TAKER_FEE)
    
    placebo_pnls_all.extend(pnls_p[:len(real_pnls)])  # Match count

real_arr = np.array(real_pnls_all)
placebo_arr = np.array(placebo_pnls_all)

print(f"\nReal SELL maker: trades={len(real_arr)}, total=${real_arr.sum():.2f}, mean=${real_arr.mean():.4f}")
print(f"Placebo SELL maker: trades={len(placebo_arr)}, total=${placebo_arr.sum():.2f}, mean=${placebo_arr.mean():.4f}")

# Statistical test: is real mean > placebo mean?
if len(real_arr) > 100 and len(placebo_arr) > 100:
    t_stat, p_val = stats.ttest_ind(real_arr, placebo_arr, equal_var=False)
    print(f"\nReal vs Placebo t-test: t={t_stat:.4f}, p={p_val:.6f}")
    print(f"  Real > Placebo: {'PASS ✓' if real_arr.mean() > placebo_arr.mean() and p_val < 0.05 else 'FAIL ✗'}")
    
    # Also permutation test
    combined = np.concatenate([real_arr, placebo_arr])
    n_real = len(real_arr)
    n_perm = 1000
    obs_diff = real_arr.mean() - placebo_arr.mean()
    perm_diffs = []
    for _ in range(n_perm):
        np.random.shuffle(combined)
        perm_diffs.append(combined[:n_real].mean() - combined[n_real:].mean())
    perm_p = (sum(1 for d in perm_diffs if d >= obs_diff) + 1) / (n_perm + 1)
    print(f"  Permutation p-value: {perm_p:.4f}")

# ===== F5: FEE SENSITIVITY =====
print("\n" + "="*60)
print("F5: FEE SENSITIVITY — SELL maker at ±20% fees")
print("="*60)

for fee_mult, label in [(0.8, "-20%"), (1.0, "base"), (1.2, "+20%")]:
    fee = TAKER_FEE * fee_mult
    total_pnl = 0
    total_trades = 0
    for city in CITIES[:6]:  # Sample subset
        fp = os.path.join(DATA_DIR, f"{city}_merged.csv")
        if not os.path.exists(fp): continue
        pnls = get_pnls(city, fp, direction="SELL", hold=5, fee=fee)
        total_pnl += float(pnls.sum())
        total_trades += len(pnls)
    print(f"  Fee {label} (${fee:.3f}): trades={total_trades}, PnL=${total_pnl:.2f}, "
          f"per=${total_pnl/total_trades:.4f}, "
          f"profitable={'YES ✓' if total_pnl > 0 else 'NO ✗'}")

# ===== F3: EV per trade consistency =====
print("\n" + "="*60)
print("F3: CONSISTENCY CHECK — Mean EV across cities")
print("="*60)
means = []
for city in CITIES:
    fp = os.path.join(DATA_DIR, f"{city}_merged.csv")
    if not os.path.exists(fp): continue
    pnls = get_pnls(city, fp, direction="SELL", hold=5)
    means.append(float(pnls.mean()))
    
means_arr = np.array(means)
print(f"  Mean EV across cities: {means_arr.mean():.4f}")
print(f"  Median EV: {np.median(means_arr):.4f}")
print(f"  Std EV: {means_arr.std():.4f}")
print(f"  Min EV: {means_arr.min():.4f}")
print(f"  Max EV: {means_arr.max():.4f}")
print(f"  All positive: {'YES ✓' if (means_arr > 0).all() else 'NO ✗'}")
print(f"  All positive t-test from zero: ", end="")
t, p = stats.ttest_1samp(means_arr, 0)
print(f"t={t:.3f}, p={p:.6f} {'PASS ✓' if p < 0.05 else 'FAIL ✗'}")

print("\nDone.")
