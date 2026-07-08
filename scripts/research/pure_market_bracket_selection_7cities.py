"""
pure_market_bracket_selection_7cities.py
========================================
New Direction experiment: Can KXHIGH bracket outcomes be predicted from
pure market-observable features (price, volume, spread, bracket rank)
WITHOUT any weather model or temperature forecast?

Tested on the 7 "extra" cities that have NO ECMWF/HRRR model data:
  Austin (KAUS), Dallas (KDAL), Las Vegas (KLAS), Minneapolis (KMSP),
  New Orleans (KMSY), Oklahoma City (KOKC), San Antonio (KSAT)

Outputs:
  - reports/research/pure_market_bracket_selection_7cities/feature_analysis.csv
  - reports/research/pure_market_bracket_selection_7cities/classification_results.csv
  - reports/research/pure_market_bracket_selection_7cities/pnl_results.csv
  - reports/research/pure_market_bracket_selection_7cities/placebo_results.csv
  - reports/research/pure_market_bracket_selection_7cities/analysis_report.md
"""

import json
import sys
import math
import warnings
from pathlib import Path
from datetime import datetime, timedelta
from collections import defaultdict

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression, RidgeClassifier
from sklearn.ensemble import RandomForestClassifier, GradientBoostingClassifier
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import accuracy_score, roc_auc_score, f1_score
from scipy import stats as sp_stats

warnings.filterwarnings("ignore")
np.random.seed(42)

ROOT = Path(__file__).resolve().parent.parent.parent
MARKET_DATA = ROOT / "data" / "processed" / "kalshi_allcities_t24h_2026_with_ground_truth.csv"
OUT_DIR = ROOT / "reports" / "research" / "pure_market_bracket_selection_7cities"
OUT_DIR.mkdir(parents=True, exist_ok=True)

# 7 extra cities with no weather model data
EXTRA_CITIES = {
    "Austin": "KAUS", "Dallas": "KDAL", "Las Vegas": "KLAS",
    "Minneapolis": "KMSP", "New Orleans": "KMSY",
    "Oklahoma City": "KOKC", "San Antonio": "KSAT",
}

# EV pipeline parameters
SPREAD_THRESHOLD = 0.05
KALSHI_FEE_RATE = 0.005
MIN_EV_TO_TRADE = 0.08
KELLY_FRACTION = 0.25

MARKET_CITY_TO_STATION = {
    "Los Angeles": "KLAX", "Miami": "KMIA", "Atlanta": "KATL",
    "Boston": "KBOS", "Washington DC": "KDCA", "New York City": "KNYC",
    "Phoenix": "KPHX", "San Francisco": "KSFO", "Philadelphia": "KPHL",
    "Houston": "KHOU", "Denver": "KDEN", "Seattle": "KSEA",
    "Chicago": "KORD", "Austin": "KAUS", "Dallas": "KDAL",
    "Las Vegas": "KLAS", "Minneapolis": "KMSP", "New Orleans": "KMSY",
    "Oklahoma City": "KOKC", "San Antonio": "KSAT",
}


# =========================================================================
# Data Loading
# =========================================================================

def load_market_data():
    """Load market data for the 7 extra cities."""
    df = pd.read_csv(MARKET_DATA)
    extra = df[df["city"].isin(EXTRA_CITIES.keys())].copy()
    print(f"Loaded {len(extra)} rows for {extra['city'].nunique()} extra cities")
    print(f"  Events: {extra['event_ticker'].nunique()}")
    print(f"  Date range: {extra['event_date'].min()} to {extra['event_date'].max()}")
    return extra


# =========================================================================
# Feature Engineering
# =========================================================================

def engineer_features(df):
    """Create market-only features that are observable at T-24h."""
    df = df.copy()
    df["spread"] = df["t24h_yes_ask"] - df["t24h_yes_bid"]
    df["spread_rel"] = df["spread"] / df["t24h_midpoint"].replace(0, np.nan)
    df["midpoint"] = df["t24h_midpoint"]
    
    # Parse bracket ranks from ticker
    def get_strike(ticker):
        """Extract numeric temperature strike from bracket ticker (e.g., T68 -> 68)."""
        try:
            parts = ticker.split("-")
            for p in parts:
                if p.startswith("T"):
                    return float(p[1:])
        except:
            return None
    
    df["strike_temp"] = df["bracket_ticker"].apply(get_strike)
    
    # Per-event features
    def add_event_features(group):
        group = group.sort_values("strike_temp")
        
        # Bracket rank within event
        group["bracket_rank"] = np.arange(len(group)) + 1
        group["bracket_rank_norm"] = group["bracket_rank"] / len(group)
        
        # Volume percentile within event
        if group["total_volume"].sum() > 0:
            group["vol_pctile"] = group["total_volume"].rank(pct=True)
        else:
            group["vol_pctile"] = 0.5
        
        # Distance from center (highest-midpoint bracket = market's consensus)
        center_rank = group.loc[group["midpoint"].idxmax(), "bracket_rank"]
        group["dist_from_center"] = (group["bracket_rank"] - center_rank).abs()
        group["dist_from_center_norm"] = group["dist_from_center"] / group["bracket_rank"].max()
        
        # Midpoint decay: residual from exponential fit
        # Fit log(midpoint) ~ bracket_rank for each event
        y = np.log(group["midpoint"].clip(lower=0.001))
        x = group["bracket_rank"].values.reshape(-1, 1)
        from sklearn.linear_model import LinearRegression
        lr = LinearRegression()
        lr.fit(x, y)
        y_pred = lr.predict(x)
        group["mid_decay_resid"] = np.exp(y) - np.exp(y_pred)
        
        # Price gap to adjacent brackets
        group["gap_to_prev"] = group["midpoint"].diff().fillna(0)
        group["gap_to_next"] = group["midpoint"].diff(-1).fillna(0)
        group["gap_abs"] = group[["gap_to_prev", "gap_to_next"]].abs().mean(axis=1)
        
        # Normalized gap
        group["gap_norm"] = group["gap_abs"] / group["midpoint"].replace(0, np.nan)
        
        # Midpoint vs bracket rank slope
        group["mid_slope"] = group["midpoint"].diff().fillna(0) / group["bracket_rank"].diff().fillna(1)
        
        # Is bracket in the top 3 by volume
        group["top3_vol"] = group["total_volume"].rank(ascending=False) <= 3
        
        # Is bracket in the bottom 3 by midpoint
        group["bottom3_mid"] = group["midpoint"].rank() <= 3
        
        # Left vs right of center
        group["is_left_of_center"] = (group["bracket_rank"] < center_rank).astype(int)
        
        # Midpoint * Volume interaction
        group["mid_vol_interaction"] = group["midpoint"] * np.log1p(group["total_volume"])
        
        # Has trade price
        group["has_trade"] = group["t24h_trade_price"].notna().astype(int)
        
        # Trade price deviation from midpoint
        group["trade_deviation"] = np.where(
            group["t24h_trade_price"].notna(),
            (group["t24h_trade_price"] - group["midpoint"]).abs() / group["spread"].replace(0, 0.01),
            0
        )
        
        # Volume concentration (HHI for volumes within event)
        vols = group["total_volume"].values
        vol_total = vols.sum()
        if vol_total > 0:
            shares = vols / vol_total
            group["vol_hhi"] = (shares ** 2).sum()
        else:
            group["vol_hhi"] = 0
        
        return group
    
    df = df.groupby("event_ticker", group_keys=False).apply(add_event_features)
    
    # Handle infinities and NaNs
    inf_cols = df.select_dtypes(include=[np.number]).columns
    df[inf_cols] = df[inf_cols].replace([np.inf, -np.inf], np.nan)
    
    return df


# =========================================================================
# Model Training & Evaluation
# =========================================================================

def train_and_evaluate(df, city_name, train_dates, test_dates):
    """Train models on train events, evaluate on test events. Returns results dict."""
    
    feature_cols = [
        "bracket_rank_norm", "vol_pctile", "spread", "spread_rel",
        "midpoint", "dist_from_center_norm", "gap_abs", "gap_norm",
        "mid_decay_resid", "mid_slope", "top3_vol", "bottom3_mid",
        "is_left_of_center", "mid_vol_interaction", "has_trade",
        "trade_deviation", "vol_hhi",
    ]
    
    city_df = df[df["city"] == city_name].copy()
    city_df["event_date_dt"] = pd.to_datetime(city_df["event_date"])
    
    train = city_df[city_df["event_date_dt"] <= train_dates[1]].copy()
    test = city_df[city_df["event_date_dt"] >= test_dates[0]].copy()
    
    print(f"\n  {city_name}: train={len(train)} brackets ({train['event_ticker'].nunique()} events), "
          f"test={len(test)} brackets ({test['event_ticker'].nunique()} events)")
    
    # Filter to features and target
    X_train = train[feature_cols].fillna(0)
    y_train = (train["result"] == "yes").astype(int)
    
    X_test = test[feature_cols].fillna(0)
    y_test = (test["result"] == "yes").astype(int)
    
    # Check class balance
    pos_ratio_train = y_train.mean()
    pos_ratio_test = y_test.mean()
    
    if pos_ratio_train < 0.01 or len(np.unique(y_train)) < 2:
        return {"city": city_name, "error": "insufficient positive class"}
    
    # Scale features
    scaler = StandardScaler()
    X_train_s = scaler.fit_transform(X_train)
    X_test_s = scaler.transform(X_test)
    
    models = {
        "LogisticRegression": LogisticRegression(max_iter=1000, random_state=42, class_weight="balanced"),
        "RidgeClassifier": RidgeClassifier(random_state=42, class_weight="balanced"),
        "RandomForest": RandomForestClassifier(n_estimators=100, max_depth=4, random_state=42, class_weight="balanced"),
        "GradientBoosting": GradientBoostingClassifier(n_estimators=100, max_depth=3, random_state=42),
    }
    
    results = {"city": city_name, "n_train_events": train["event_ticker"].nunique(),
               "n_test_events": test["event_ticker"].nunique(), "n_train": len(X_train),
               "n_test": len(X_test), "pos_ratio": float(pos_ratio_test)}
    
    for name, model in models.items():
        model.fit(X_train_s, y_train)
        y_pred = model.predict(X_test_s)
        y_prob = None
        
        if hasattr(model, "predict_proba"):
            try:
                y_prob = model.predict_proba(X_test_s)[:, 1]
                auc = roc_auc_score(y_test, y_prob)
            except Exception:
                auc = None
        elif hasattr(model, "decision_function"):
            try:
                y_score = model.decision_function(X_test_s)
                auc = roc_auc_score(y_test, y_score)
            except Exception:
                auc = None
        else:
            auc = None
        
        acc = accuracy_score(y_test, y_pred)
        f1 = f1_score(y_test, y_pred, zero_division=0)
        
        # Baseline:
        baseline_acc = max(pos_ratio_test, 1 - pos_ratio_test)
        
        results[f"{name}_acc"] = float(acc)
        results[f"{name}_baseline"] = float(baseline_acc)
        results[f"{name}_improvement"] = float(acc - baseline_acc)
        results[f"{name}_f1"] = float(f1)
        results[f"{name}_auc"] = float(auc) if auc is not None else None
    
    return results


# =========================================================================
# Trading Strategy Simulation
# =========================================================================

def simulate_trading(df, city_name, strategy_name, feature_col, direction="long", 
                     threshold=None, percentile_threshold=None):
    """
    Simple directional trading strategy based on a single feature.
    
    Args:
        df: Features DataFrame
        city_name: City filter
        strategy_name: Name for reporting
        feature_col: Column to filter on
        direction: "long" (buy low-midpoint, sell high-midpoint) or feature-based
        threshold: Absolute threshold on feature
        percentile_threshold: Percentile threshold (e.g., 0.25 = bottom 25%)
    """
    city_df = df[df["city"] == city_name].copy()
    city_df["maker_pnl"] = 0.0
    city_df["taker_pnl"] = 0.0
    city_df["trade_signal"] = 0
    
    events = city_df["event_ticker"].unique()
    
    total_maker = 0.0
    total_taker = 0.0
    n_trades = 0
    n_wins = 0
    trade_pnls = []
    
    for evt in events:
        evt_data = city_df[city_df["event_ticker"] == evt].copy()
        
        if strategy_name == "sell_top3_vol_rank3":
            # Replicate cross-city validation: sell rank-3 bracket (by midpoint)
            # on low-volume bracket (bottom 50% by volume within event)
            evt_data = evt_data.sort_values("midpoint", ascending=False)
            evt_data["mid_rank"] = np.arange(len(evt_data)) + 1
            target = evt_data[(evt_data["mid_rank"] == 3) & (evt_data["vol_pctile"] <= 0.5)]
            
        elif strategy_name == "buy_lowest_midpoint":
            # Buy the bracket with the lowest midpoint (deep tail)
            target = evt_data.nsmallest(1, "midpoint")
            
        elif strategy_name == "buy_highest_volume_bracket":
            # Buy the bracket with the most volume
            target = evt_data.nlargest(1, "total_volume")
            
        elif strategy_name == "sell_non_consensus":
            # Sell brackets far from the market's center
            center_bracket = evt_data.loc[evt_data["midpoint"].idxmax()]
            target = evt_data[evt_data["dist_from_center_norm"] > 0.5]
            if len(target) == 0:
                continue
                
        elif strategy_name == "highest_vol_pctile_tail":
            # Among bottom-3 midpoint brackets, buy the one with highest volume
            tails = evt_data.nsmallest(3, "midpoint")
            target = tails.nlargest(1, "total_volume")
            
        elif strategy_name == "gap_arb":
            # Find adjacent brackets where the price gap is unusually large.
            # Buy the cheaper one if its neighbor is close to the center.
            evt_data = evt_data.sort_values("strike_temp")
            large_gaps = evt_data[evt_data["gap_abs"] > evt_data["gap_abs"].quantile(0.75)]
            if len(large_gaps) == 0:
                continue
            # Pick the cheaper bracket of the largest gap pair
            if len(large_gaps) >= 2:
                # Find the pair with max combined gap
                max_gap_pair = large_gaps.nlargest(2, "gap_abs")["gap_abs"].iloc[0]
                target = large_gaps.nsmallest(1, "midpoint")
            else:
                target = large_gaps.nsmallest(1, "midpoint")
        
        elif strategy_name == "logistic_best":
            # Use the trained logistic regression best predictions
            # (handled separately)
            continue
            
        else:
            continue
        
        if len(target) == 0:
            continue
        
        for _, row in target.iterrows():
            midpoint = row["midpoint"]
            spread = max(row["spread"], 0.01)
            result = row["result"]
            
            # Maker: enter at bid/ask, exit at settlement
            # Selling: enter at bid, payout is $1 if NO, $0 if YES
            # Buying: enter at ask, payout is $1 if YES, $0 if NO
            if "sell" in strategy_name:
                # Selling YES (betting the bracket will lose)
                # Enter at bid price, gain spread
                entry_price = row["t24h_yes_bid"] if pd.notna(row["t24h_yes_bid"]) else max(midpoint - spread/2, 0)
                
                if result == "no":
                    # We sold YES at entry_price, it expired worthless => we keep entry_price
                    maker_pnl = entry_price * (1 - KALSHI_FEE_RATE)
                    taker_pnl = entry_price * (1 - KALSHI_FEE_RATE)  # same gross, taker pays extra spread
                else:
                    maker_pnl = -(1 - entry_price) - entry_price * KALSHI_FEE_RATE
                    taker_pnl = -(1 - entry_price) - entry_price * KALSHI_FEE_RATE
            else:
                # Buying YES (betting the bracket will win)
                entry_price = row["t24h_yes_ask"] if pd.notna(row["t24h_yes_ask"]) else min(midpoint + spread/2, 1)
                
                if result == "yes":
                    maker_pnl = (1 - entry_price) - entry_price * KALSHI_FEE_RATE
                    taker_pnl = (1 - entry_price) - entry_price * KALSHI_FEE_RATE
                else:
                    maker_pnl = -entry_price - entry_price * KALSHI_FEE_RATE
                    taker_pnl = -entry_price - entry_price * KALSHI_FEE_RATE
            
            total_maker += maker_pnl
            total_taker += taker_pnl
            n_trades += 1
            if maker_pnl > 0:
                n_wins += 1
            trade_pnls.append({"event": evt, "midpoint": midpoint, "maker_pnl": maker_pnl,
                               "taker_pnl": taker_pnl, "result": result})
    
    # Compute stats
    win_rate = n_wins / n_trades if n_trades > 0 else 0
    avg_maker = total_maker / n_trades if n_trades > 0 else 0
    avg_taker = total_taker / n_trades if n_trades > 0 else 0
    
    return {
        "city": city_name,
        "strategy": strategy_name,
        "n_trades": n_trades,
        "total_maker": round(total_maker, 2),
        "total_taker": round(total_taker, 2),
        "avg_maker": round(avg_maker, 4),
        "avg_taker": round(avg_taker, 4),
        "win_rate": round(win_rate, 4),
        "n_wins": n_wins,
    }, trade_pnls


def run_placebo_test(df, city_name, strategy_name, n_shuffles=500):
    """Shuffle result labels within each event, re-run strategy, return p-value."""
    city_data = df[df["city"] == city_name].copy()
    
    real_results = simulate_trading(city_data, city_name, strategy_name, None)
    real_pnl = 0
    if isinstance(real_results[0], dict) and "total_maker" in real_results[0]:
        real_pnl = real_results[0]["total_maker"]
    else:
        return {"city": city_name, "strategy": strategy_name, "real_pnl": 0, 
                "p_value": 1.0, "n_shuffles": n_shuffles}
    
    shuffled_pnls = []
    events = city_data["event_ticker"].unique()
    
    for s in range(n_shuffles):
        shuffled = city_data.copy()
        
        # Shuffle results within each event
        def shuffle_event(group):
            group = group.copy()
            original_results = group["result"].values.copy()
            np.random.shuffle(original_results)
            group["result"] = original_results
            return group
        
        shuffled = shuffled.groupby("event_ticker", group_keys=False).apply(shuffle_event)
        result = simulate_trading(shuffled, city_name, strategy_name, None)
        if isinstance(result[0], dict) and "total_maker" in result[0]:
            shuffled_pnls.append(result[0]["total_maker"])
        else:
            shuffled_pnls.append(0)
    
    p_value = (sum(1 for p in shuffled_pnls if p >= real_pnl) + 1) / (n_shuffles + 1)
    
    return {
        "city": city_name,
        "strategy": strategy_name,
        "real_pnl": real_pnl,
        "mean_null": round(float(np.mean(shuffled_pnls)), 2),
        "std_null": round(float(np.std(shuffled_pnls)), 2),
        "p_value": round(p_value, 4),
        "n_shuffles": n_shuffles,
    }


# =========================================================================
# Analysis Script
# =========================================================================

def main():
    print("=" * 70)
    print("PURE MARKET BRACKET SELECTION — 7 NON-MODEL CITIES")
    print("=" * 70)
    
    # Step 1: Load data
    print("\n--- Step 1: Loading market data ---")
    df = load_market_data()
    
    # Step 2: Engineer features
    print("\n--- Step 2: Engineering features ---")
    df_feat = engineer_features(df)
    print(f"  Feature columns: {[c for c in df_feat.columns if c not in df.columns]}")
    
    # Save feature dataset
    feat_path = OUT_DIR / "feature_data.csv"
    df_feat.to_csv(feat_path, index=False)
    print(f"  Saved feature data to {feat_path}")
    
    # Step 3: Feature analysis
    print("\n--- Step 3: Feature analysis ---")
    # Check correlation between features and result
    feature_cols = [
        "bracket_rank_norm", "vol_pctile", "spread", "spread_rel",
        "midpoint", "dist_from_center_norm", "gap_abs", "gap_norm",
        "mid_decay_resid", "mid_slope", "mid_vol_interaction", "vol_hhi",
    ]
    
    feature_analysis = []
    for city in EXTRA_CITIES.keys():
        city_df = df_feat[df_feat["city"] == city]
        city_df["is_winner"] = (city_df["result"] == "yes").astype(int)
        
        for feat in feature_cols:
            if feat in city_df.columns:
                winner_vals = city_df[city_df["is_winner"] == 1][feat].dropna()
                loser_vals = city_df[city_df["is_winner"] == 0][feat].dropna()
                if len(winner_vals) > 5 and len(loser_vals) > 5:
                    t_stat, p_val = sp_stats.ttest_ind(winner_vals, loser_vals, equal_var=False)
                    feature_analysis.append({
                        "city": city, "feature": feat,
                        "winner_mean": float(winner_vals.mean()),
                        "loser_mean": float(loser_vals.mean()),
                        "diff": float(winner_vals.mean() - loser_vals.mean()),
                        "t_stat": float(t_stat),
                        "p_value": float(p_val),
                    })
    
    fa_df = pd.DataFrame(feature_analysis)
    if len(fa_df) > 0:
        fa_df["p_adjusted"] = np.minimum(fa_df["p_value"] * len(feature_analysis), 1.0)
        fa_df = fa_df.sort_values("p_value")
        
        # Print significant features
        sig = fa_df[fa_df["p_adjusted"] < 0.05]
        print(f"\n  Significant features (Bonferroni-adjusted p<0.05): {len(sig)}")
        for _, r in sig.iterrows():
            print(f"    {r['city']:15s} | {r['feature']:25s} | diff={r['diff']:+.4f} | p_adj={r['p_adjusted']:.4f}")
        
        if len(sig) == 0:
            print("  No features survive Bonferroni correction — examining unadjusted top features:")
            top10 = fa_df.head(10)
            for _, r in top10.iterrows():
                print(f"    {r['city']:15s} | {r['feature']:25s} | diff={r['diff']:+.4f} | p={r['p_value']:.4f}")
        
        fa_df.to_csv(OUT_DIR / "feature_analysis.csv", index=False)
    else:
        print("  Warning: No feature analysis results")
    
    # Step 4: Classification models
    print("\n--- Step 4: Classification models ---")
    train_cutoff = pd.Timestamp("2026-04-01")
    test_start = pd.Timestamp("2026-04-01")
    
    classification_results = []
    for city in EXTRA_CITIES.keys():
        result = train_and_evaluate(df_feat, city, 
                                    train_dates=(pd.Timestamp("2026-01-01"), train_cutoff),
                                    test_dates=(test_start, pd.Timestamp("2026-07-01")))
        classification_results.append(result)
    
    cr_df = pd.DataFrame(classification_results)
    cr_path = OUT_DIR / "classification_results.csv"
    cr_df.to_csv(cr_path, index=False)
    print(f"  Saved classification results to {cr_path}")
    
    print("\n  Classification summary (LogisticRegression):")
    if "LogisticRegression_acc" in cr_df.columns:
        print(f"    Mean accuracy: {cr_df['LogisticRegression_acc'].mean():.4f}")
        print(f"    Mean baseline: {cr_df['LogisticRegression_baseline'].mean():.4f}")
        print(f"    Mean improvement: {cr_df['LogisticRegression_improvement'].mean():.4f}")
        print(f"    Cities with improvement > 0: {(cr_df['LogisticRegression_improvement'] > 0).sum()}/{len(cr_df)}")
    
    print("\n  Classification summary (RandomForest):")
    if "RandomForest_acc" in cr_df.columns:
        print(f"    Mean accuracy: {cr_df['RandomForest_acc'].mean():.4f}")
        print(f"    Cities with improvement > 0: {(cr_df['RandomForest_improvement'] > 0).sum()}/{len(cr_df)}")
    
    print("\n  Classification summary (GradientBoosting):")
    if "GradientBoosting_acc" in cr_df.columns:
        print(f"    Mean accuracy: {cr_df['GradientBoosting_acc'].mean():.4f}")
        print(f"    Cities with improvement > 0: {(cr_df['GradientBoosting_improvement'] > 0).sum()}/{len(cr_df)}")
    
    # Step 5: Trading strategies
    print("\n--- Step 5: Trading strategy simulation ---")
    strategies = [
        "sell_top3_vol_rank3", "buy_lowest_midpoint", "buy_highest_volume_bracket",
        "sell_non_consensus", "highest_vol_pctile_tail", "gap_arb",
    ]
    
    all_pnl = []
    all_trades = []
    
    for city in EXTRA_CITIES.keys():
        print(f"\n  {city}:")
        for strat in strategies:
            result, trades = simulate_trading(df_feat, city, strat, None)
            all_pnl.append(result)
            all_trades.extend(trades)
            if result["n_trades"] > 0:
                print(f"    {strat:35s}: {result['n_trades']:4d} trades, "
                      f"maker={result['total_maker']:+.2f}, "
                      f"taker={result['total_taker']:+.2f}, "
                      f"WR={result['win_rate']:.1%}")
    
    pnl_df = pd.DataFrame(all_pnl)
    pnl_path = OUT_DIR / "pnl_results.csv"
    pnl_df.to_csv(pnl_path, index=False)
    print(f"\n  Saved PnL results to {pnl_path}")
    
    trades_df = pd.DataFrame(all_trades)
    trades_path = OUT_DIR / "all_trades.csv"
    if len(trades_df) > 0:
        trades_df.to_csv(trades_path, index=False)
        print(f"  Saved {len(trades_df)} trades to {trades_path}")
    
    # Step 6: Placebo tests (on aggregated best strategy)
    print("\n--- Step 6: Placebo tests ---")
    # Find best strategy overall
    if len(pnl_df) > 0:
        best_strat = pnl_df.loc[pnl_df["total_maker"].idxmax()] if len(pnl_df) > 0 else None
        
        if best_strat is not None and best_strat["n_trades"] >= 10:
            print(f"\n  Best single strategy: {best_strat['strategy']} on {best_strat['city']} "
                  f"(+${best_strat['total_maker']:.2f}, {best_strat['n_trades']} trades)")
            
            placebo_results = []
            for city in EXTRA_CITIES.keys():
                for strat in strategies:
                    pr = run_placebo_test(df_feat, city, strat, n_shuffles=200)
                    placebo_results.append(pr)
            
            placebo_df = pd.DataFrame(placebo_results)
            placebo_path = OUT_DIR / "placebo_results.csv"
            placebo_df.to_csv(placebo_path, index=False)
            print(f"  Saved placebo results to {placebo_path}")
            
            # Find significant placebos
            sig_placebos = placebo_df[placebo_df["p_value"] < 0.05]
            if len(sig_placebos) > 0:
                print(f"\n  Strategies surviving placebo (p<0.05):")
                for _, r in sig_placebos.iterrows():
                    print(f"    {r['city']:15s} | {r['strategy']:35s} | "
                          f"real={r['real_pnl']:+.2f} | null_mean={r['mean_null']:+.2f} | p={r['p_value']:.4f}")
            else:
                print("  No strategies survive placebo test (best p > 0.05)")
        else:
            print("  Best strategy has too few trades for meaningful placebo test")
    
    # Step 7: Aggregate results
    print("\n--- Step 7: Aggregate results ---")
    
    # By strategy
    if len(pnl_df) > 0:
        strat_summary = pnl_df.groupby("strategy").agg({
            "n_trades": "sum", "total_maker": "sum", "total_taker": "sum",
            "n_wins": "sum", "win_rate": "mean"
        }).reset_index()
        strat_summary["avg_maker_per_trade"] = strat_summary["total_maker"] / strat_summary["n_trades"]
        strat_summary = strat_summary.sort_values("total_maker", ascending=False)
        
        print("\n  Aggregate by strategy:")
        for _, r in strat_summary.iterrows():
            print(f"    {r['strategy']:35s}: {r['n_trades']:4d} trades, "
                  f"maker={r['total_maker']:+.2f}, "
                  f"avg={r['avg_maker_per_trade']:+.4f}, "
                  f"WR={r['win_rate']:.1%}")
        
        # By city
        city_summary = pnl_df.groupby("city").agg({
            "n_trades": "sum", "total_maker": "sum", "total_taker": "sum",
            "n_wins": "sum", "win_rate": "mean"
        }).reset_index()
        city_summary["avg_maker_per_trade"] = city_summary["total_maker"] / city_summary["n_trades"]
        city_summary = city_summary.sort_values("total_maker", ascending=False)
        
        print("\n  Aggregate by city:")
        for _, r in city_summary.iterrows():
            print(f"    {r['city']:15s}: {r['n_trades']:4d} trades, "
                  f"maker={r['total_maker']:+.2f}, "
                  f"avg={r['avg_maker_per_trade']:+.4f}")
    
    # Step 8: Final verdict
    print("\n" + "=" * 70)
    print("FINAL VERDICT")
    print("=" * 70)
    
    # Compute falsification criteria
    total_pnl = pnl_df["total_maker"].sum() if len(pnl_df) > 0 else 0
    n_positive_strats = len(pnl_df[pnl_df["total_maker"] > 0]) if len(pnl_df) > 0 else 0
    
    # Check if any strategy has positive PnL
    print(f"  Total maker PnL across all strategies: ${total_pnl:.2f}")
    
    # Best single strategy PnL
    if len(pnl_df) > 0:
        best_pnl = max(pnl_df["total_maker"]) if len(pnl_df) > 0 else 0
        print(f"  Best single strategy PnL: ${best_pnl:.2f}")
        print(f"  Strategies with positive PnL: {n_positive_strats}/{len(pnl_df)}")
    else:
        print("  No trading results available")
        best_pnl = 0
    
    # Falsification check
    if best_pnl > 10:
        print(f"\n  FALSIFICATION CHECK: FAILED (strategy PnL > +$10)")
        print(f"  Hypothesis PARTIALLY CONFIRMED: Pure-market bracket selection")
        print(f"  shows PnL > $10 for at least one city/strategy.")
    elif best_pnl > 0:
        print(f"\n  FALSIFICATION CHECK: PARTIAL — positive PnL exists but below $10 threshold")
        print(f"  Signal exists but is too small for standalone trading.")
    else:
        print(f"\n  FALSIFICATION CHECK: PASSED (no positive PnL)")
        print(f"  Hypothesis FALSIFIED: Pure-market bracket selection does not")
        print(f"  produce positive PnL on the 7 extra cities.")
    
    # Final result
    print(f"\n  Total events analyzed: {df_feat['event_ticker'].nunique()}")
    print(f"  Total brackets analyzed: {len(df_feat)}")
    print(f"  Cities: {len(EXTRA_CITIES)}")
    
    print("\n  Output files:")
    for f in OUT_DIR.glob("*"):
        print(f"    {f.name}")
    
    print("\nDone.")


if __name__ == "__main__":
    main()
