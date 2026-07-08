"""
Extended permutation test and falsification analysis for LAX LOWT EV pipeline.
"""
import json
import numpy as np
import pandas as pd
from pathlib import Path

ROOT = Path("E:\\Projects\\kalshi_weather_agent_loops")
OUT = ROOT / "reports" / "research" / "lax_lowt_ev_pipeline_backtest"

trades = pd.read_csv(OUT / "lax_lowt_ev_trades_combined.csv")
summary = pd.read_csv(OUT / "lax_lowt_ev_summary.csv")
gate = pd.read_csv(OUT / "lax_lowt_gate_recheck.csv")
perm = pd.read_csv(OUT / "lax_lowt_permutation_test.csv")

print("=" * 60)
print("FALSIFICATION CHECK")
print("=" * 60)

falsifications = []
for label in ["GFS+HRRR", "4-model Ridge"]:
    df = trades[trades["model"] == label]
    if len(df) == 0:
        continue

    maker_pnl = df["maker_pnl"].sum()
    taker_pnl = df["taker_pnl"].sum()
    inside_pnl = df["inside_pnl"].sum()
    n_sell = (df["direction"] == "SELL_YES").sum()
    n_buy = (df["direction"] == "BUY_YES").sum()
    pval = perm[perm["model"] == label]["p_value"].values[0]
    gate_pass = gate[gate["model"].str.contains(label.split()[0])]["gate_pass"].values
    gh_gate = gate[gate["model"] == "GFS+HRRR direct mean"]["gate_pass"].values[0] if True else False
    r4_gate = gate[gate["model"].str.contains("4-model")]["gate_pass"].values[0] if True else False

    print(f"\n--- {label} ---")
    print(f"  Maker PnL: ${maker_pnl:.2f}")
    print(f"  Taker PnL: ${taker_pnl:.2f}")
    print(f"  Inside PnL: ${inside_pnl:.2f}")

    # F1: Negative maker PnL?
    f1 = maker_pnl <= 0
    print(f"  F1: Maker PnL <= 0? {'FAIL' if f1 else 'PASS'} (${maker_pnl:.2f})")
    falsifications.append({"model": label, "criterion": "F1: Negative maker PnL", "pass": not f1})

    # F2: Permutation test passes at p<0.05?
    f2 = pval >= 0.05
    print(f"  F2: Permutation p<0.05? {'FAIL' if f2 else 'PASS'} (p={pval:.4f})")
    falsifications.append({"model": label, "criterion": "F2: Permutation test p<0.05", "pass": not f2})

    # F3: Both taker and maker lose?
    f3 = maker_pnl <= 0 and taker_pnl <= 0
    print(f"  F3: Both models lose? {'FAIL' if f3 else 'PASS'}")
    falsifications.append({"model": label, "criterion": "F3: Both execution models lose", "pass": not f3})

    # F4: Section C gate re-check
    if label == "GFS+HRRR":
        f4 = not gh_gate
        print(f"  F4: Gate pass? {'FAIL' if f4 else 'PASS'} (gate={'PASS' if gh_gate else 'FAIL'})")
        falsifications.append({"model": label, "criterion": "F4: Section C gate passes", "pass": gh_gate})
    else:
        f4 = not r4_gate
        print(f"  F4: Gate pass? {'FAIL' if f4 else 'PASS'} (gate={'PASS' if r4_gate else 'FAIL'})")
        falsifications.append({"model": label, "criterion": "F4: Section C gate passes", "pass": r4_gate})

    # F5: Most profitable direction is BUY_YES?
    sell_pnl = df[df["direction"] == "SELL_YES"]["maker_pnl"].sum()
    buy_pnl = df[df["direction"] == "BUY_YES"]["maker_pnl"].sum()
    f5 = buy_pnl > sell_pnl
    print(f"  F5: BUY dominates SELL? {'FAIL' if f5 else 'PASS'} (buy=${buy_pnl:.2f}, sell=${sell_pnl:.2f})")
    falsifications.append({"model": label, "criterion": "F5: BUY_YES doesn't dominate SELL_YES", "pass": not f5})

    fails = sum(1 for f in falsifications if f["model"] == label and not f["pass"])
    print(f"\n  Total failures: {fails}/5")
    print(f"  Verdict: {'PASS (viable)' if fails < 2 else 'FAIL (not viable)'}")

# Write falsification check
fals_df = pd.DataFrame(falsifications)
fals_df.to_csv(OUT / "lax_lowt_falsification_check.csv", index=False)

# Extended permutation test: 2000 shuffles for GFS+HRRR
print("\n" + "=" * 60)
print("EXTENDED PERMUTATION TEST (2000 shuffles)")
print("=" * 60)

label_gh = "GFS+HRRR"
df_gh = trades[trades["model"] == label_gh]
actual_gh = df_gh["maker_pnl"].sum()
signs_gh = np.where(df_gh["bracket_hit"], 1, -1)
abs_pnl_gh = np.abs(df_gh["maker_pnl"].values)
base_signs = np.sign(df_gh["maker_pnl"].values).astype(float)
rng = np.random.default_rng(42)
perm_pnls_gh = []
for _ in range(2000):
    shuffled = rng.permutation(signs_gh)
    pnl = np.sum(abs_pnl_gh * shuffled * base_signs)
    perm_pnls_gh.append(pnl)
p_gh = (np.sum(np.abs(perm_pnls_gh) >= np.abs(actual_gh)) + 1) / (2000 + 1)
print(f"  GFS+HRRR: actual=${actual_gh:.2f}, p={p_gh:.4f} (2000 iters)")
print(f"    95th %ile null: ${np.percentile(perm_pnls_gh, 95):.2f}")
print(f"    99th %ile null: ${np.percentile(perm_pnls_gh, 99):.2f}")

# Also run for 4-model Ridge
label_r4 = "4-model Ridge"
df_r4 = trades[trades["model"] == label_r4]
actual_r4 = df_r4["maker_pnl"].sum()
signs_r4 = np.where(df_r4["bracket_hit"], 1, -1)
abs_pnl_r4 = np.abs(df_r4["maker_pnl"].values)
base_signs_r4 = np.sign(df_r4["maker_pnl"].values).astype(float)
rng = np.random.default_rng(42)
perm_pnls_r4 = []
for _ in range(2000):
    shuffled = rng.permutation(signs_r4)
    pnl = np.sum(abs_pnl_r4 * shuffled * base_signs_r4)
    perm_pnls_r4.append(pnl)
p_r4 = (np.sum(np.abs(perm_pnls_r4) >= np.abs(actual_r4)) + 1) / (2000 + 1)
print(f"  4-model Ridge: actual=${actual_r4:.2f}, p={p_r4:.4f} (2000 iters)")
print(f"    95th %ile null: ${np.percentile(perm_pnls_r4, 95):.2f}")
print(f"    99th %ile null: ${np.percentile(perm_pnls_r4, 99):.2f}")

# Write extended permutation results
ext_perm = pd.DataFrame([
    {"model": "GFS+HRRR", "actual_maker_pnl": round(actual_gh, 2), "p_value_2000": round(p_gh, 4), "significant_005": p_gh < 0.05},
    {"model": "4-model Ridge", "actual_maker_pnl": round(actual_r4, 2), "p_value_2000": round(p_r4, 4), "significant_005": p_r4 < 0.05},
])
ext_perm.to_csv(OUT / "lax_lowt_permutation_extended.csv", index=False)

# Analysis: Compare with KMDW/KSFO benchmark
print("\n" + "=" * 60)
print("COMPARISON WITH PRIOR LOWT RESULTS")
print("=" * 60)

# v91: KMDW+KSFO 3-model = +$36.60 maker, 81.0% WR, 126 trades
# v92: KSFO 4-model (HRRR) = +$18.53 maker, 61.9% WR, 105 trades
# v92: KMDW 3-model = +$9.95 maker, 48.0% WR, 198 trades

print(f"\nLAX GFS+HRRR:")
print(f"  212 trades, ${float(trades[trades['model']=='GFS+HRRR']['maker_pnl'].sum()):.2f} maker, " +
      f"{float(trades[trades['model']=='GFS+HRRR']['bracket_hit'].mean()*100):.1f}% WR, " +
      f"${float(trades[trades['model']=='GFS+HRRR']['maker_pnl'].mean()):.4f}/trade")
print(f"  (vs KSFO 4-model: 105 trades, +$18.53, 61.9% WR)")
print(f"  (vs KMDW 3-model: 198 trades, +$9.95, 48.0% WR)")
print(f"  (vs Combined: 303 trades, +$28.48, 52.8% WR)")

print(f"\nLAX 4-model Ridge:")
print(f"  228 trades, ${float(trades[trades['model']=='4-model Ridge']['maker_pnl'].sum()):.2f} maker, " +
      f"{float(trades[trades['model']=='4-model Ridge']['bracket_hit'].mean()*100):.1f}% WR, " +
      f"${float(trades[trades['model']=='4-model Ridge']['maker_pnl'].mean()):.4f}/trade")
