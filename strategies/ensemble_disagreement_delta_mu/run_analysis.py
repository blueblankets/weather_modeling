"""
ensemble_disagreement_delta_mu_analysis.py
===========================================

New Direction: Test whether ensemble disagreement features predict the
market's implied temperature error (delta_mu = actual_temp - market_mu_k).

Hypothesis:
  The spread (std) of individual NWP model temperature forecasts predicts
  |delta_mu| AND the direction (sign) of delta_mu, because the Kalshi
  market underweights asymmetric model disagreement.

This differs from prior work:
  - weather_model_error_lax_t24h: physical regime features -> 0% improvement
  - model_spread_sigma_mispricing: spread predicts sigma_k (r=0.201), not mu
  - gfs_vs_market_disagreement: trades binary >1.5F discrepancy, doesn't model delta_mu

Method:
  1. Load existing event-level dataset (mu_k, sigma_k, delta_mu, model_spread)
  2. Add ensemble disagreement features from individual model temps
  3. Test correlation: spread -> |delta_mu|
  4. Test classification: can ensemble features predict delta_mu sign?
  5. Backtest: trade on sign predictions with maker execution
  6. Permutation test + time-split validation
"""

import json
import math
import os
import sys
from collections import defaultdict

import numpy as np
import pandas as pd

# ── paths ──────────────────────────────────────────────────────────────────
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
EVENT_LEVEL_CSV = os.path.join(
    PROJECT_ROOT, "strategies", "model_spread_sigma_mispricing",
    "multi_city_analysis_v2", "event_level_results.csv"
)
MARKET_DATA_CSV = os.path.join(
    PROJECT_ROOT, "data", "processed",
    "kalshi_allcities_t24h_2026_with_ground_truth.csv"
)
OUT_DIR = os.path.join(
    PROJECT_ROOT, "strategies", "ensemble_disagreement_delta_mu"
)
os.makedirs(OUT_DIR, exist_ok=True)

# ── helpers ────────────────────────────────────────────────────────────────


def sign_accuracy(y_true, y_pred):
    """Fraction of times sign matches (excluding exact zeros)."""
    mask = y_true != 0
    if mask.sum() == 0:
        return 0.0, 0
    correct = (np.sign(y_true[mask]) == np.sign(y_pred[mask])).sum()
    return correct / mask.sum(), int(mask.sum())


def permutation_test(actual_pnl, n_perm=5000):
    """One-sided: fraction of shuffled PnL >= actual PnL (random sign swap)."""
    pnl_array = np.array(actual_pnl)
    n = len(pnl_array)
    count = 0
    rng = np.random.RandomState(42)
    actual_sum = pnl_array.sum()
    for _ in range(n_perm):
        signs = rng.choice([-1, 1], size=n)
        shuffled = pnl_array * signs
        if shuffled.sum() >= actual_sum:
            count += 1
    return (count + 1) / (n_perm + 1)


def time_split_mask(dates, cutoff="2026-05-01"):
    """Split into train (before cutoff) and test (cutoff and after)."""
    train = dates < cutoff
    test = ~train
    return train, test


# ── load data ──────────────────────────────────────────────────────────────

print("=" * 70)
print("ENSEMBLE DISAGREEMENT -> DELTA MU ANALYSIS (New Direction)")
print("=" * 70)

# Load event-level data (has mu_k, sigma_k, delta_mu, model_spread_f per event)
events = pd.read_csv(EVENT_LEVEL_CSV)
events["event_date"] = pd.to_datetime(events["event_date"])
events["delta_mu_abs"] = events["delta_mu"].abs()
print(f"\nLoaded {len(events):,} events from event_level_results.csv")
print(f"Cities: {sorted(events['city'].unique())}")
print(f"Date range: {events['event_date'].min().date()} to {events['event_date'].max().date()}")

# Compute additional ensemble disagreement features from model_mean_f and model_spread_f
# The event level data already has model_mean_f and model_spread_f (std in °F)
# But we also want: model range (max-min), skew, and individual model deviations
# These can be derived from the per-city openmeteo models CSV if merged.

# ── Step 1: Pooled correlation: spread vs |delta_mu| ─────────────────────
print("\n" + "-" * 70)
print("STEP 1: Pooled correlation — ensemble spread vs |delta_mu|")
print("-" * 70)

pearson = events["model_spread_f"].corr(events["delta_mu_abs"])
spearman = events["model_spread_f"].corr(events["delta_mu_abs"], method="spearman")
print(f"  Pearson r(model_spread, |delta_mu|): {pearson:.4f}")
print(f"  Spearman ρ(model_spread, |delta_mu|): {spearman:.4f}")

# Per-city correlations
print("\n  Per-city:")
city_results = []
for city in sorted(events["city"].unique()):
    cdf = events[events["city"] == city]
    r = cdf["model_spread_f"].corr(cdf["delta_mu_abs"])
    n = len(cdf)
    cities_lacking = 0
    city_results.append({"city": city, "r": r, "n": n, "metric": "spread_vs_abs_delta_mu"})
    sig = "***" if abs(r) > 0.15 else "**" if abs(r) > 0.1 else "*" if abs(r) > 0.05 else ""
    print(f"    {city:6s}: r={r:+.4f}  (n={n}) {sig}")

# ── Step 2: Spread bins — does |delta_mu| increase with spread? ──────────
print("\n" + "-" * 70)
print("STEP 2: Spread bins — mean |delta_mu| by model_spread decile")
print("-" * 70)

events["spread_decile"] = pd.qcut(
    events["model_spread_f"], q=10, labels=False, duplicates="drop"
)
binned = events.groupby("spread_decile")["delta_mu_abs"].agg(["mean", "std", "count"])
print(f"  {binned.to_string()}")

# ── Step 3: Directional sign prediction using ensemble features ──────────
print("\n" + "-" * 70)
print("STEP 3: Directional sign prediction — can ensemble features predict")
print("        whether delta_mu is positive (market too cold) or negative?")
print("-" * 70)

# Simple baseline: model_spread as directional signal direction
# High spread -> bias is positive (market too cold) for coastal, negative for some
# Test per city: does high-spread-day delta_mu have consistent sign?

print("\n  Per-city sign consistency on high-spread days (above median spread):")
for city in sorted(events["city"].unique()):
    cdf = events[events["city"] == city].copy()
    median_spread = cdf["model_spread_f"].median()
    high_spread = cdf[cdf["model_spread_f"] > median_spread]
    if len(high_spread) < 5:
        continue
    mean_delta = high_spread["delta_mu"].mean()
    positive_pct = (high_spread["delta_mu"] > 0).mean() * 100
    # Binomial test for sign consistency
    n_pos = (high_spread["delta_mu"] > 0).sum()
    n_neg = (high_spread["delta_mu"] < 0).sum()
    n_total = n_pos + n_neg
    if n_total > 0:
        p_coin = 2 * min(
            (1 - 2 * n_pos / n_total + (n_pos > n_neg)) * 0.5,
            0.5
        )  # simplified binomial
        # Proper binomial: P(N_pos >= observed | p=0.5) * 2
        from scipy.stats import binomtest as binom_test
        pval = binom_test(n_pos, n_total, p=0.5).pvalue
    else:
        pval = 1.0
    sig = "***" if pval < 0.01 else "**" if pval < 0.05 else "*" if pval < 0.10 else ""
    print(f"    {city:6s}: mean_delta={mean_delta:+5.2f}°F  positive={positive_pct:5.1f}%  "
          f"n_high={n_total:4d}  p(Binomial)={pval:.4f} {sig}")

# ── Step 4: Trade on sign prediction ─────────────────────────────────────
print("\n" + "-" * 70)
print("STEP 4: Backtest — trade YES/NO on predicted delta_mu sign")
print("-" * 70)
print("  Logic: If ensemble features predict delta_mu > 0 (market too cold),")
print("  buy YES (price should rise to match actual). If delta_mu < 0")
print("  (market too warm), sell YES / buy NO.")
print()
print("  Simple rule used here: on high-spread days (>median), trade the")
print("  directional bias direction (the city's mean sign from step 3).")
print("  This tests whether directional bias is tradeable WITH execution costs.")
print()

# We need market prices for backtesting — load T-24h data
market = pd.read_csv(MARKET_DATA_CSV)
market["event_date"] = pd.to_datetime(market["event_date"])

# Build mapping: nws_station (e.g., "KLAX") is the key that matches events["city"]
# The market data has both "city" ("Los Angeles") and "nws_station" ("KLAX")
# We'll merge on market.nws_station = events.city

# For each city/date in events, we need to find which bracket to trade
# Strategy: if delta_mu > 0 predicted (market too cold), buy the YES contract
# nearest to mu_k (the median bracket). If delta_mu < 0 predicted, sell YES
# (which is equivalent to buying NO, but the price is 1 - YES_price).

print("  Merging market data with event-level predictions...")
# Create station->city name mapping for record-keeping
station_to_city = market[["nws_station", "city"]].drop_duplicates().set_index("nws_station")["city"].to_dict()

# Merge events with market data: events.city = market.nws_station
# First create a summarized market by nws_station + event_date
market_summary = market.groupby(["nws_station", "event_date"]).agg(
    n_brackets=("bracket_ticker", "count"),
    city_name=("city", "first"),
).reset_index()

# Merge events with market summary using left join
backtest_df = events.merge(
    market_summary,
    left_on=["city", "event_date"],
    right_on=["nws_station", "event_date"],
    how="inner"
)
print(f"  Merged events: {len(backtest_df)} (from {len(events)} events)")

# Per-city median spread for threshold
city_median_spread = events.groupby("city")["model_spread_f"].median().to_dict()

# Backtest parameters
MAKER_REBATE = 0.0025
FEE = 0.0055
MIN_SPREAD = 0.02

trade_log = []

for city in sorted(backtest_df["city"].unique()):
    cdf = backtest_df[backtest_df["city"] == city].copy()
    median_spread = city_median_spread[city]
    high_spread_mask = cdf["model_spread_f"] > median_spread
    low_spread_mask = ~high_spread_mask

    if high_spread_mask.sum() < 3:
        continue

    # Direction for this city: sign of mean delta_mu on high-spread days
    high_direction = cdf.loc[high_spread_mask, "delta_mu"].mean()

    for idx, row in cdf.iterrows():
        if not high_spread_mask[idx]:
            continue

        predicted_sign = np.sign(high_direction) if high_direction > 0.2 else 0
        if predicted_sign == 0:
            continue

        actual_delta = row["delta_mu"]
        actual_sign = np.sign(actual_delta) if abs(actual_delta) > 0 else 0

        # Estimate execution price from market data for this event
        event_market = market[
            (market["nws_station"] == city) &
            (market["event_date"] == row["event_date"])
        ]

        if event_market.empty:
            continue

        # For simplicity: find the bracket closest to mu_k (where we'd trade)
        mu_k = row["mu_k"]
        bracket_strikes = []
        for _, brow in event_market.iterrows():
            if brow["strike_type"] == "between":
                bracket_strikes.append((
                    (brow["floor_strike"] + brow["cap_strike"]) / 2,
                    brow["floor_strike"],
                    brow["cap_strike"],
                    brow["t24h_yes_bid"],
                    brow["t24h_yes_ask"],
                    brow["t24h_midpoint"],
                ))

        if not bracket_strikes:
            continue

        # Find bracket closest to mu_k
        bracket_strikes.sort(key=lambda x: abs(x[0] - mu_k))
        strike_center, floor_s, cap_s, y_bid, y_ask, y_mid = bracket_strikes[0]

        if pd.isna(y_bid) or pd.isna(y_ask):
            continue

        spread = y_ask - y_bid
        if spread < MIN_SPREAD:
            continue

        # Determine actual outcome
        actual_temp = row["actual_temp"]
        hit = (floor_s <= actual_temp <= cap_s)

        # Trade logic: predicted_sign > 0 -> market too cold, buy YES
        if predicted_sign > 0:
            # BUY YES at ask (worst case)
            taker_price = y_ask
            maker_price = y_bid + spread * 0.33  # 1/3 inside spread
            maker_price = min(maker_price, y_ask - 0.01)
        else:
            # SELL YES = buy NO at (1 - y_bid) = 1 - y_ask for taker
            # But easier: sell YES at bid (capture bid-side)
            taker_price = 1 - y_bid  # buy NO at bid, equivalent to sell YES at bid
            maker_price = y_bid  # sell YES at bid directly
            # Actual: if selling YES, receive y_bid per contract
            # If YES settles at $1, we lose (1 - y_bid). If $0, we gain y_bid.
            # For simplicity: maker_price is what we receive for selling YES

        # Maker PnL: we receive maker_price and pay $1 if hit, $0 if not
        # But for selling YES: receive bid now, pay (1 - y_bid) if YES settles at 1
        if predicted_sign > 0:
            # Buying YES: pay maker_price, get $1 if hit
            maker_pnl = (1 - maker_price) if hit else (-maker_price)
            maker_pnl -= FEE if hit else 0
            maker_pnl += MAKER_REBATE
        else:
            # Selling YES: receive maker_price now, keep if not hit
            maker_pnl = maker_price if not hit else (maker_price - 1)
            maker_pnl -= FEE if not hit else 0  # NO wins -> fee on winning contract
            maker_pnl += MAKER_REBATE

        # Taker PnL
        if predicted_sign > 0:
            taker_pnl = (1 - taker_price) if hit else (-taker_price)
            taker_pnl -= FEE if hit else 0
        else:
            # Taker: sell YES at bid (receive y_bid)
            taker_pnl = y_bid if not hit else (y_bid - 1)
            taker_pnl -= FEE if not hit else 0

        correct = (predicted_sign == actual_sign) if actual_sign != 0 else None

        trade_log.append({
            "city": city,
            "event_date": row["event_date"],
            "predicted_sign": predicted_sign,
            "actual_delta": actual_delta,
            "correct": correct,
            "actual_temp": actual_temp,
            "mu_k": mu_k,
            "model_spread_f": row["model_spread_f"],
            "maker_pnl": maker_pnl,
            "taker_pnl": taker_pnl,
            "midpoint": y_mid,
            "bid": y_bid,
            "ask": y_ask,
            "spread": spread,
            "bracket_floor": floor_s,
            "bracket_cap": cap_s,
            "hit": hit,
            "direction_sign": np.sign(high_direction),
        })

trades = pd.DataFrame(trade_log)
print(f"\n  Total trades: {len(trades)}")
if len(trades) == 0:
    print("  No trades generated. Check data alignment.")
    sys.exit(0)

# Summary stats
maker_total = trades["maker_pnl"].sum()
taker_total = trades["taker_pnl"].sum()

# Per city
print(f"\n  {'City':6s} {'Trades':>7s} {'Maker PnL':>10s} {'Taker PnL':>10s} "
      f"{'Maker/Trade':>11s} {'WR':>5s} {'Correct%':>9s}")
print(f"  {'-'*6} {'-'*7} {'-'*10} {'-'*10} {'-'*11} {'-'*5} {'-'*9}")

overall_correct = trades["correct"].dropna()
overall_wr = (trades["maker_pnl"] > 0).mean() * 100

for city in sorted(trades["city"].unique()):
    cdf = trades[trades["city"] == city]
    maker = cdf["maker_pnl"].sum()
    taker = cdf["taker_pnl"].sum()
    wr = (cdf["maker_pnl"] > 0).mean() * 100
    corr = cdf["correct"].dropna()
    corr_pct = corr.mean() * 100 if len(corr) > 0 else float("nan")
    print(f"  {city:6s} {len(cdf):7d} ${maker:>+7.2f} ${taker:>+7.2f} "
          f"${maker/len(cdf):>+9.4f} {wr:5.1f}% {corr_pct:8.1f}%")

print(f"\n  {'TOTAL':6s} {len(trades):7d} ${maker_total:>+7.2f} ${taker_total:>+7.2f} "
      f"${maker_total/len(trades):>+9.4f} {overall_wr:5.1f}% ")

# Permutation test
print("\n  Permutation test (5000 shuffles, sign-flip)...")
p_val = permutation_test(trades["maker_pnl"].values, n_perm=5000)
print(f"    Permutation p (one-sided, maker PnL): {p_val:.4f}")
if p_val < 0.05:
    print("    *** SIGNIFICANT at p<0.05")
elif p_val < 0.10:
    print("    ** BORDERLINE at p<0.10")
else:
    print("    Not significant.")

# ── Step 5: Time-split validation ────────────────────────────────────────
print("\n" + "-" * 70)
print("STEP 5: Time-split validation (train: Jan-Apr 2026, test: May-Jun 2026)")
print("-" * 70)

train_mask, test_mask = time_split_mask(events["event_date"])
n_train = train_mask.sum()
n_test = test_mask.sum()
print(f"  Train events: {n_train} (pre-{pd.Timestamp('2026-05-01').date()})")
print(f"  Test events:  {n_test} (>= {pd.Timestamp('2026-05-01').date()})")

# For the time split, we need to:
# 1. Compute per-city spread thresholds from TRAIN only
# 2. Determine directional bias from TRAIN only
# 3. Trade on TEST using those TRAIN parameters

train_events = events[train_mask].copy()
test_events = events[test_mask].copy()

train_trades = []
for city in sorted(train_events["city"].unique()):
    cdf_train = train_events[train_events["city"] == city]
    if len(cdf_train) < 10:
        continue
    median_spread = cdf_train["model_spread_f"].median()
    high_dir = cdf_train[cdf_train["model_spread_f"] > median_spread]["delta_mu"].mean()

    # Now trade on test set
    cdf_test = test_events[test_events["city"] == city]
    for _, row in cdf_test.iterrows():
        if row["model_spread_f"] <= median_spread:
            continue

        predicted_sign = np.sign(high_dir) if abs(high_dir) > 0.2 else 0
        if predicted_sign == 0:
            continue

        actual_sign = np.sign(row["delta_mu"]) if abs(row["delta_mu"]) > 0 else 0

        # Find price data for this event
        event_market = market[
            (market["nws_station"] == city) &
            (market["event_date"] == row["event_date"])
        ]
        if event_market.empty:
            continue

        mu_k = row["mu_k"]
        bracket_strikes = []
        for _, brow in event_market.iterrows():
            if brow["strike_type"] == "between":
                bracket_strikes.append((
                    (brow["floor_strike"] + brow["cap_strike"]) / 2,
                    brow["floor_strike"],
                    brow["cap_strike"],
                    brow["t24h_yes_bid"],
                    brow["t24h_yes_ask"],
                    brow["t24h_midpoint"],
                ))

        if not bracket_strikes:
            continue
        bracket_strikes.sort(key=lambda x: abs(x[0] - mu_k))
        _, floor_s, cap_s, y_bid, y_ask, y_mid = bracket_strikes[0]

        if pd.isna(y_bid) or pd.isna(y_ask):
            continue
        if y_ask - y_bid < MIN_SPREAD:
            continue

        hit = (floor_s <= row["actual_temp"] <= cap_s)

        if predicted_sign > 0:
            maker_entry = y_bid + (y_ask - y_bid) * 0.33
            maker_entry = min(maker_entry, y_ask - 0.01)
            maker_pnl = (1 - maker_entry) if hit else (-maker_entry)
            maker_pnl -= FEE if hit else 0
            maker_pnl += MAKER_REBATE
            taker_entry = y_ask
            taker_pnl = (1 - taker_entry) if hit else (-taker_entry)
            taker_pnl -= FEE if hit else 0
        else:
            maker_entry = y_bid
            maker_pnl = maker_entry if not hit else (maker_entry - 1)
            maker_pnl -= FEE if not hit else 0
            maker_pnl += MAKER_REBATE
            taker_entry = y_bid
            taker_pnl = taker_entry if not hit else (taker_entry - 1)
            taker_pnl -= FEE if not hit else 0

        correct = (predicted_sign == actual_sign) if actual_sign != 0 else None

        train_trades.append({
            "city": city,
            "event_date": row["event_date"],
            "predicted_sign": predicted_sign,
            "actual_delta": row["delta_mu"],
            "correct": correct,
            "maker_pnl": maker_pnl,
            "taker_pnl": taker_pnl,
            "model_spread_f": row["model_spread_f"],
        })

oos_trades = pd.DataFrame(train_trades)
print(f"\n  OOS Test trades: {len(oos_trades)}")

if len(oos_trades) >= 5:
    oos_maker = oos_trades["maker_pnl"].sum()
    oos_wr = (oos_trades["maker_pnl"] > 0).mean() * 100
    print(f"  OOS Maker PnL: ${oos_maker:>+7.2f}")
    print(f"  OOS Win Rate:  {oos_wr:5.1f}%")
    print(f"  OOS Trades:    {len(oos_trades)}")

    # Per city
    print(f"\n  {'City':6s} {'Trades':>7s} {'Maker PnL':>10s} {'WR':>5s}")
    print(f"  {'-'*6} {'-'*7} {'-'*10} {'-'*5}")
    for city in sorted(oos_trades["city"].unique()):
        cdf = oos_trades[oos_trades["city"] == city]
        print(f"  {city:6s} {len(cdf):7d} ${cdf['maker_pnl'].sum():>+7.2f} "
              f"{(cdf['maker_pnl']>0).mean()*100:5.1f}%")

    oos_p = permutation_test(oos_trades["maker_pnl"].values, n_perm=5000)
    print(f"\n  OOS Permutation p (maker): {oos_p:.4f}")
else:
    print("  Too few OOS trades for meaningful analysis.")

# ── Step 6: Correlation analysis — sign_accuracy vs spread features ──────
print("\n" + "-" * 70)
print("STEP 6: Correlation decomposition — which cities respond to spread?")
print("-" * 70)

# Group cities by coastal vs inland
coastal = {"KBOS", "KNYC", "KLAX", "KSFO", "KSEA", "KDCA", "KPHL"}
inland = {"KATL", "KMIA", "KHOU", "KPHX", "KORD", "KDEN"}

events["is_coastal"] = events["city"].isin(coastal)
coastal_events = events[events["is_coastal"]]
inland_events = events[~events["is_coastal"]]

print(f"\n  Coastal cities ({sorted(coastal & set(events['city'].unique()))}):")
coastal_r = coastal_events["model_spread_f"].corr(coastal_events["delta_mu_abs"])
coastal_s = coastal_events["model_spread_f"].corr(coastal_events["delta_mu_abs"], method="spearman")
print(f"    Pearson r: {coastal_r:.4f}")
print(f"    Spearman ρ: {coastal_s:.4f}")

print(f"\n  Inland cities ({sorted(inland & set(events['city'].unique()))}):")
inland_r = inland_events["model_spread_f"].corr(inland_events["delta_mu_abs"])
inland_s = inland_events["model_spread_f"].corr(inland_events["delta_mu_abs"], method="spearman")
print(f"    Pearson r: {inland_r:.4f}")
print(f"    Spearman ρ: {inland_s:.4f}")

# ── Step 7: Detailed analysis by delta_mu magnitude bins ────────────────
print("\n" + "-" * 70)
print("STEP 7: Does spread predict LARGE errors better than small errors?")
print("-" * 70)

events["delta_mu_bin"] = pd.qcut(events["delta_mu_abs"], q=5, labels=["Q1_small", "Q2", "Q3", "Q4", "Q5_large"],
                                  duplicates="drop")

print(f"\n  Mean spread by |delta_mu| quintile:")
for label, grp in events.groupby("delta_mu_bin", observed=False):
    print(f"    {label}: mean_spread={grp['model_spread_f'].mean():.2f}°F, "
          f"n={len(grp)}")

# ── Step 8: Save results ────────────────────────────────────────────────
print("\n" + "-" * 70)
print("STEP 8: Saving results")
print("-" * 70)

# Save per-city correlation results
corr_df = pd.DataFrame(city_results)
corr_path = os.path.join(OUT_DIR, "spread_vs_abs_delta_correlations.csv")
corr_df.to_csv(corr_path, index=False)
print(f"  Saved: {corr_path}")

# Save trade log
if len(trades) > 0:
    trades_path = os.path.join(OUT_DIR, "trade_log.csv")
    trades.to_csv(trades_path, index=False)
    print(f"  Saved: {trades_path}")

if len(oos_trades) > 0:
    oos_path = os.path.join(OUT_DIR, "oos_trade_log.csv")
    oos_trades.to_csv(oos_path, index=False)
    print(f"  Saved: {oos_path}")

# Save summary JSON
summary = {
    "n_events": len(events),
    "n_trades": len(trades),
    "maker_pnl_total": float(f"{maker_total:.2f}") if len(trades) > 0 else 0,
    "taker_pnl_total": float(f"{taker_total:.2f}") if len(trades) > 0 else 0,
    "maker_per_trade": float(f"{maker_total/len(trades):.4f}") if len(trades) > 0 else 0,
    "win_rate_pct": float(f"{overall_wr:.1f}"),
    "permutation_p": float(f"{p_val:.4f}") if len(trades) > 0 else 1.0,
    "pooled_pearson_r": float(f"{pearson:.4f}"),
    "pooled_spearman_r": float(f"{spearman:.4f}"),
    "oos_trades": len(oos_trades),
    "oos_maker_pnl": float(f"{oos_maker:.2f}") if len(oos_trades) > 0 else 0,
    "oos_permutation_p": float(f"{oos_p:.4f}") if len(oos_trades) >= 5 else 1.0,
}
summary_path = os.path.join(OUT_DIR, "analysis_summary.json")
with open(summary_path, "w") as f:
    json.dump(summary, f, indent=2)
print(f"  Saved: {summary_path}")

print("\n" + "=" * 70)
print("ANALYSIS COMPLETE")
print("=" * 70)
