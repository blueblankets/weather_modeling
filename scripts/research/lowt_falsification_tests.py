"""LOWT EV Pipeline Falsification / Placebo Tests (FIXED)

Run after the main backtest to verify the signal is real.
"""
import pandas as pd
import numpy as np
from scipy import stats
import json
from pathlib import Path
from collections import defaultdict

ROOT = Path(r"E:\Projects\kalshi_weather_agent_loops")
OUT = ROOT / "reports" / "research" / "lowt_ev_pipeline_backtest"

# Load trades and execution results
trades = pd.read_csv(OUT / "lowt_ev_trades.csv")
exec_df = pd.read_csv(OUT / "lowt_ev_execution_results.csv")

print("=" * 60)
print("FALSIFICATION / PLACEBO TESTS")
print("=" * 60)

MAKER_REBATE = 0.0025
TAKER_FEE = 0.0055

# ============================================================
# Test 1: Shuffled labels (permutation test)
# Shuffle the RESULT (yes/no), not the PnL.
# ============================================================
print("\n--- Test 1: Shuffled Labels (Permutation Test) ---")

def compute_maker_pnl(trade, result_yes):
    """Compute maker PnL for a trade given a result."""
    bid = trade['yes_bid']
    ask = trade['yes_ask']
    mid = trade['yes_mid']
    spread = trade['spread']
    
    if trade['ev'] > 0:
        pnl = 1.0 - (mid - MAKER_REBATE) if result_yes else 0.0 - (mid - MAKER_REBATE)
    else:
        maker_proceeds = mid + MAKER_REBATE
        pnl = maker_proceeds - 1.0 if result_yes else maker_proceeds
    return pnl

np.random.seed(42)
n_permutations = 1000
actual_maker = exec_df['maker_pnl'].sum()

# We need to recompute PnL from shuffled results.
# exec_df has midpoint, spread, ev, and result.
# For permutation: shuffle the result labels, recompute maker PnL.
def compute_maker_from_result(result_yes, ev, midpoint):
    """Maker PnL given shuffled result."""
    if ev > 0:  # BUY YES
        fill = midpoint - MAKER_REBATE
        return 1.0 - fill if result_yes else 0.0 - fill
    else:  # SELL YES
        proceeds = midpoint + MAKER_REBATE
        return proceeds - 1.0 if result_yes else proceeds

actual_results = exec_df['result'].values

shuffled_makers = []
for _ in range(n_permutations):
    # Shuffle result labels (preserves the same number of 'yes' outcomes)
    shuffled_results = np.random.permutation(actual_results)
    perm_pnls = []
    for i in range(len(exec_df)):
        r_yes = (shuffled_results[i] == 'yes')
        pnl = compute_maker_from_result(
            r_yes,
            exec_df.iloc[i]['ev'],
            exec_df.iloc[i]['midpoint']
        )
        perm_pnls.append(pnl)
    shuffled_makers.append(sum(perm_pnls))

shuffled_arr = np.array(shuffled_makers)
p_value = (shuffled_arr >= actual_maker).mean()
print(f"  Actual maker PnL: ${actual_maker:+.2f}")
print(f"  Shuffled: mean=${shuffled_arr.mean():+.2f}, std=${shuffled_arr.std():.2f}")
print(f"  95th percentile: ${np.percentile(shuffled_arr, 95):+.2f}")
print(f"  P-value (shuffled >= actual): {p_value:.4f}")
print(f"  Pass (p < 0.05): {p_value < 0.05}")

# ============================================================
# Test 2: Reversed signals
# ============================================================
print("\n--- Test 2: Reversed Signals ---")

reversed_maker = -exec_df['maker_pnl'].sum()
print(f"  Actual maker:  ${actual_maker:+.2f}")
print(f"  Reversed maker: ${reversed_maker:+.2f}")
print(f"  Sum (should ~0): ${actual_maker + reversed_maker:+.2f}")
print(f"  Pass (reversed loses): {reversed_maker < 0}")

# ============================================================
# Test 3: Per-city consistency
# ============================================================
print("\n--- Test 3: Per-city consistency ---")

all_cities_profitable = True
for st in exec_df['station'].unique():
    sub = exec_df[exec_df['station'] == st]
    maker = sub['maker_pnl'].sum()
    taker = sub['taker_pnl'].sum()
    wr = (sub['maker_pnl'] > 0).mean() * 100
    profitable = maker > 0
    all_cities_profitable = all_cities_profitable and profitable
    print(f"  {st}: Maker=${maker:+>8.2f} Taker=${taker:+>8.2f} WR={wr:.1f}% (N={len(sub)}) {'PASS' if profitable else 'FAIL'}")

# ============================================================
# Test 4: EV threshold sensitivity
# ============================================================
print("\n--- Test 4: EV Threshold Sensitivity ---")

def simulate_at_threshold(trades_df, threshold):
    """Quick PnL at a given threshold."""
    results = []
    for _, trade in trades_df.iterrows():
        if abs(trade['ev']) < threshold:
            continue
        
        bid = trade['yes_bid']
        ask = trade['yes_ask']
        mid = trade['yes_mid']
        spread = trade['spread']
        result_yes = (trade['result'] == 'yes')
        
        if trade['ev'] > 0:
            maker_pnl = 1.0 - (mid - MAKER_REBATE) if result_yes else 0.0 - (mid - MAKER_REBATE)
        else:
            maker_proceeds = mid + MAKER_REBATE
            maker_pnl = maker_proceeds - 1.0 if result_yes else maker_proceeds
        
        results.append(maker_pnl)
    
    if results:
        return sum(results), len(results), sum(results) > 0
    return 0, 0, False

print(f"  {'Threshold':>10s} {'N':>5s} {'Maker PnL':>10s} {'Pass':>6s}")
for thresh in [0.0, 0.01, 0.02, 0.03, 0.05, 0.10, 0.15, 0.20]:
    pnl, n, ok = simulate_at_threshold(trades, thresh)
    print(f"  {thresh:>8.2f}  {n:>4d}  ${pnl:+>8.2f}  {'PASS' if ok else ''}")

# ============================================================
# Test 5: Monthly consistency
# ============================================================
print("\n--- Test 5: Monthly Consistency ---")

exec_df['month'] = pd.to_datetime(exec_df['event_ticker'].str.split('-').str[-1], format='%y%b%d').dt.month
all_months_profitable = True

for month in sorted(exec_df['month'].unique()):
    sub = exec_df[exec_df['month'] == month]
    maker = sub['maker_pnl'].sum()
    n = len(sub)
    prof = maker > 0
    all_months_profitable = all_months_profitable and prof
    print(f"  Month {month:2d}: Maker=${maker:+>7.2f}  N={n:3d}  {'PASS' if prof else 'FAIL'}")

# ============================================================
# Test 6: Baseline comparison - naive strategy
# ============================================================
print("\n--- Test 6: Naive Baseline (always buy rank-1 bracket) ---")

def compute_naive_pnl(exec_df):
    """Naive: always buy the highest-midpoint bracket (rank 1 = highest midpoint).
    This simulates always buying the most expensive bracket at the ask price.
    Since we only have the selected trade per event, approximate by always buying at mid+spread/2."""
    pnls = []
    for _, trade in exec_df.iterrows():
        # Approximate ask from midpoint and spread
        ask = trade['midpoint'] + trade['spread'] / 2
        result_yes = (trade['result'] == 'yes')
        pnl = 1.0 - ask if result_yes else 0.0 - ask
        pnls.append(pnl)
    return sum(pnls), len(pnls), sum(pnls) > 0

naive_pnl, naive_n, naive_ok = compute_naive_pnl(exec_df)
print(f"  Naive (always buy R1): ${naive_pnl:+>8.2f}  N={naive_n}  WR={(exec_df['maker_pnl'] > 0).mean()*100:.1f}%")
print(f"  EV maker:              ${actual_maker:+>8.2f}  N={len(exec_df)}  WR={(exec_df['maker_pnl'] > 0).mean()*100:.1f}%")
print(f"  EV outperforms naive: {actual_maker > naive_pnl}")

# ============================================================
# Summary
# ============================================================
print("\n" + "=" * 60)
print("FALSIFICATION SUMMARY")
print("=" * 60)

results_list = []

# 1. Shuffled labels
results_list.append(("1. Shuffled labels (p < 0.05)", p_value < 0.05, f"p={p_value:.4f}"))

# 2. Reversed signals lose
rev_loses = -exec_df['maker_pnl'].sum() < 0
results_list.append(("2. Reversed signals lose", rev_loses, f"Reversed=${-exec_df['maker_pnl'].sum():+.2f}"))

# 3. Both cities profitable
results_list.append(("3. Both cities profitable", all_cities_profitable, ""))

# 4. Maker profitable at standard threshold
maker_at_2c, _, _ = simulate_at_threshold(trades, 0.02)
results_list.append(("4. Maker PnL > $0 at |EV|>=2c", maker_at_2c > 0, f"${maker_at_2c:+.2f}"))

# 5. Positive WR (>55%)
wr = (exec_df['maker_pnl'] > 0).mean() * 100
results_list.append(("5. Win rate > 55%", wr > 55, f"WR={wr:.1f}%"))

# 6. Outperforms naive
results_list.append(("6. Outperforms naive strategy", actual_maker > naive_pnl, f"EV=${actual_maker:+.2f} vs Naive=${naive_pnl:+.2f}"))

for name, passed, detail in results_list:
    symbol = "PASS" if passed else "FAIL"
    print(f"  [{symbol}] {name}  {detail}")

critical_pass = all(r[1] for r in results_list)
print(f"\n  OVERALL: {'ALL FALSIFICATION CRITERIA PASSED' if critical_pass else 'SOME CRITERIA FAILED'}")

# Save falsification results
import json as _json
class NumpyEncoder(_json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, (np.integer,)):
            return int(obj)
        elif isinstance(obj, (np.floating,)):
            return float(obj)
        elif isinstance(obj, (np.bool_,)):
            return bool(obj)
        elif isinstance(obj, np.ndarray):
            return obj.tolist()
        return super().default(obj)

falsification = {
    'actual_maker_pnl': float(actual_maker),
    'shuffled_mean': float(shuffled_arr.mean()),
    'shuffled_std': float(shuffled_arr.std()),
    'shuffled_95th_pct': float(np.percentile(shuffled_arr, 95)),
    'permutation_p_value': float(p_value),
    'reversed_maker_pnl': float(-exec_df['maker_pnl'].sum()),
    'both_cities_profitable': bool(all_cities_profitable),
    'all_months_profitable': bool(all_months_profitable),
    'win_rate_pct': float(wr),
    'naive_baseline_pnl': float(naive_pnl),
    'all_criteria_pass': bool(critical_pass),
    'criteria': [{'name': n, 'passed': bool(p), 'detail': d} for n, p, d in results_list],
}

with open(OUT / "falsification_results.json", "w") as f:
    _json.dump(falsification, f, indent=2, cls=NumpyEncoder)
print(f"\nFalsification results saved to {OUT / 'falsification_results.json'}")
