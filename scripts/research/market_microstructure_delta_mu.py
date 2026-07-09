"""
Market Microstructure Features for Delta_mu Prediction
======================================================
New Direction — Test whether market-observable microstructure features
(spread, volume, bid-ask, pricing coherence) at T-24h predict the
Kalshi market's implied temperature error (delta_mu).

Walk-forward Ridge regression across 13 KXHIGH cities.
"""

import os
import sys
import json
import math
from pathlib import Path
from datetime import datetime
from collections import defaultdict

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.linear_model import Ridge, RidgeCV
from sklearn.metrics import mean_absolute_error, r2_score

ROOT = Path(r"E:\Projects\kalshi_weather_agent_loops")

# Paths
MARKET_DATA = ROOT / "data" / "processed" / "kalshi_allcities_t24h_2026_with_ground_truth.csv"
OUTPUT_DIR = ROOT / "reports" / "research" / "market_microstructure_delta_mu"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# All 13 core KXHIGH cities
CORE_CITIES = ["KLAX", "KMIA", "KATL", "KBOS", "KHOU", "KNYC", "KDCA",
               "KSFO", "KPHX", "KSEA", "KPHL", "KORD", "KDEN"]

np.random.seed(42)


def get_bracket_center(row):
    """Get the center temperature of a bracket."""
    if row["strike_type"] == "between":
        if pd.notna(row.get("floor_strike")) and pd.notna(row.get("cap_strike")):
            return (float(row["floor_strike"]) + float(row["cap_strike"])) / 2
    elif row["strike_type"] == "greater":
        if pd.notna(row.get("floor_strike")):
            return float(row["floor_strike"]) + 0.5
    elif row["strike_type"] == "less":
        if pd.notna(row.get("cap_strike")):
            return float(row["cap_strike"]) - 0.5
    return None


def method_pw_mean(event_rows):
    """Probability-weighted mean mu_k."""
    total_weight = 0.0
    total_weighted_temp = 0.0
    for r in event_rows:
        center, mp = r.get("center"), r.get("midpoint")
        if center is None or mp is None or mp <= 0 or mp >= 1:
            continue
        total_weight += mp
        total_weighted_temp += center * mp
    if total_weight < 0.001:
        return None
    return total_weighted_temp / total_weight


def compute_gini(values):
    """Compute Gini coefficient from array of values."""
    if len(values) == 0 or np.sum(values) == 0:
        return 0.0
    sorted_v = np.sort(values)
    n = len(sorted_v)
    cumsum = np.cumsum(sorted_v)
    return (n + 1 - 2 * np.sum(cumsum) / cumsum[-1]) / n


def compute_microstructure_features(event_rows):
    """
    Compute market microstructure features from a single event's bracket data.
    """
    valid = [r for r in event_rows if r.get("midpoint") is not None and r.get("bid") is not None and r.get("ask") is not None]
    if len(valid) < 3:
        return None

    centers = np.array([r["center"] for r in valid if r.get("center") is not None])
    midpoints = np.array([r["midpoint"] for r in valid])
    bids = np.array([r["bid"] for r in valid])
    asks = np.array([r["ask"] for r in valid])
    spreads = asks - bids
    volumes = np.array([r.get("volume", 0) or 0 for r in valid])

    features = {}

    # H1: Spread features
    features["spread_mean"] = float(np.mean(spreads))
    features["spread_std"] = float(np.std(spreads))
    features["spread_min"] = float(np.min(spreads))
    features["spread_max"] = float(np.max(spreads))
    features["spread_median"] = float(np.median(spreads))
    features["spread_cv"] = float(np.std(spreads) / max(np.mean(spreads), 0.001))
    features["spread_rel_to_mid"] = float(np.mean(spreads / np.maximum(midpoints, 0.01)))

    # H1: Volume features
    features["total_volume"] = float(np.sum(volumes))
    features["volume_mean"] = float(np.mean(volumes))
    features["volume_std"] = float(np.std(volumes))
    features["volume_cv"] = float(np.std(volumes) / max(np.mean(volumes), 0.001))
    features["volume_gini"] = float(compute_gini(volumes))
    sorted_vol = np.sort(volumes)[::-1]
    features["vol_top1_share"] = float(sorted_vol[0] / max(np.sum(volumes), 0.001))
    features["vol_top3_share"] = float(np.sum(sorted_vol[:min(3, len(sorted_vol))]) / max(np.sum(volumes), 0.001))

    # H2: Bid-Ask asymmetry
    features["bid_depth"] = float(np.sum(bids))
    features["ask_depth"] = float(np.sum(asks))
    features["ba_imbalance_ratio"] = float((np.sum(bids) - np.sum(asks)) / max(np.sum(bids) + np.sum(asks), 0.001))
    features["bid_mean"] = float(np.mean(bids))
    features["ask_mean"] = float(np.mean(asks))
    features["ba_mid_diff"] = float(np.mean(bids) - np.mean(asks))
    bid_spreads = midpoints - bids
    ask_spreads = asks - midpoints
    features["bid_spread_skew"] = float(np.mean(bid_spreads) - np.mean(ask_spreads))
    features["bid_spread_cv"] = float(np.std(bid_spreads) / max(np.mean(bid_spreads), 0.01))

    # H3: Bracket concentration
    features["midpoint_gini"] = float(compute_gini(midpoints))
    eps = np.finfo(float).eps
    features["midpoint_entropy"] = float(-np.sum(midpoints * np.log(np.maximum(midpoints, eps))))
    features["n_brackets"] = len(valid)
    features["n_active_brackets"] = int(np.sum(midpoints > 0.10))
    features["active_share"] = float(np.sum(midpoints > 0.10) / max(len(midpoints), 1))

    # H4: Pricing coherence
    if len(centers) >= 4:
        sort_idx = np.argsort(centers)
        sorted_mid = midpoints[sort_idx]
        price_diffs = np.diff(sorted_mid)
        features["adj_price_diff_mean"] = float(np.mean(np.abs(price_diffs)))
        features["adj_price_diff_std"] = float(np.std(np.abs(price_diffs)))
        n_increasing = np.sum(price_diffs > 0)
        features["monotonicity_ratio"] = float(n_increasing / max(len(price_diffs), 1))
        features["flat_price_ratio"] = float(np.sum(price_diffs == 0) / max(len(price_diffs), 1))
    else:
        features["adj_price_diff_mean"] = 0.0
        features["adj_price_diff_std"] = 0.0
        features["monotonicity_ratio"] = 1.0
        features["flat_price_ratio"] = 0.0

    # Strike-type features
    greater_prices = [r["midpoint"] for r in valid if r.get("strike_type") == "greater"]
    less_prices = [r["midpoint"] for r in valid if r.get("strike_type") == "less"]
    between_prices = [r["midpoint"] for r in valid if r.get("strike_type") == "between"]
    features["greater_mean_mid"] = float(np.mean(greater_prices)) if greater_prices else 0.5
    features["less_mean_mid"] = float(np.mean(less_prices)) if less_prices else 0.5
    features["between_mean_mid"] = float(np.mean(between_prices)) if between_prices else 0.5
    features["greater_less_diff"] = features["greater_mean_mid"] - features["less_mean_mid"]
    features["n_greater"] = len(greater_prices)
    features["n_less"] = len(less_prices)
    features["n_between"] = len(between_prices)

    return features


def run_analysis():
    print("=" * 70)
    print("MARKET MICROSTRUCTURE FEATURES FOR DELTA_MU PREDICTION")
    print("=" * 70)
    print()

    print("Loading market data...")
    df = pd.read_csv(MARKET_DATA)
    print(f"  Total rows: {len(df)}")

    df = df[df["nws_station"].isin(CORE_CITIES)].copy()
    print(f"  Core city rows: {len(df)}")

    valid_types = ["between", "greater", "less"]
    df = df[df["strike_type"].isin(valid_types)].copy()
    print(f"  Valid bracket types: {len(df)}")

    df = df.dropna(subset=["t24h_yes_bid", "t24h_yes_ask", "t24h_midpoint"])
    print(f"  With valid prices: {len(df)}")

    df["center"] = df.apply(get_bracket_center, axis=1)
    df = df.dropna(subset=["center"])
    print(f"  With bracket centers: {len(df)}")

    df["event_date"] = pd.to_datetime(df["event_date"])
    groups = df.groupby(["nws_station", "event_date"])
    print(f"\n  Unique events: {len(groups)}")
    print()

    all_features = []
    all_targets = []
    all_info = []

    for (city, event_date), group in groups:
        actual_temp = group["actual_temp"].iloc[0]
        if pd.isna(actual_temp):
            continue

        event_rows = []
        for _, row in group.iterrows():
            event_rows.append({
                "center": row["center"],
                "midpoint": row["t24h_midpoint"],
                "bid": row["t24h_yes_bid"],
                "ask": row["t24h_yes_ask"],
                "volume": row["total_volume"] if pd.notna(row["total_volume"]) else 0,
                "strike_type": row["strike_type"],
            })

        mu_k = method_pw_mean(event_rows)
        if mu_k is None:
            continue

        delta_mu = actual_temp - mu_k
        feats = compute_microstructure_features(event_rows)
        if feats is None:
            continue

        all_features.append(feats)
        all_targets.append(delta_mu)
        all_info.append({"city": city, "event_date": str(event_date.date()),
                         "actual_temp": float(actual_temp), "mu_k": float(mu_k)})

    print(f"  Events with complete features: {len(all_features)}")
    print()

    feature_names = list(all_features[0].keys())
    X = pd.DataFrame(all_features, columns=feature_names)
    y = np.array(all_targets)
    info_df = pd.DataFrame(all_info)

    # =========================================================================
    # H1: Individual feature correlations
    # =========================================================================
    print("=" * 70)
    print("H1: INDIVIDUAL FEATURE CORRELATIONS WITH DELTA_MU")
    print("=" * 70)
    print()

    correlations = []
    for feat in feature_names:
        valid = ~np.isnan(X[feat].values)
        if valid.sum() < 10:
            continue
        r_p, _ = stats.pearsonr(X[feat].values[valid], y[valid])
        r_s, _ = stats.spearmanr(X[feat].values[valid], y[valid])
        correlations.append({
            "feature": feat,
            "pearson_r": round(r_p, 4),
            "spearman_r": round(r_s, 4),
        })

    corr_df = pd.DataFrame(correlations)
    corr_df["abs_r"] = corr_df["spearman_r"].abs()
    corr_df = corr_df.sort_values("abs_r", ascending=False)

    print(f"{'Feature':<30s} {'Pearson r':<12s} {'Spearman r':<12s}")
    print("-" * 54)
    for _, row in corr_df.head(20).iterrows():
        print(f"{row['feature']:<30s} {row['pearson_r']:<+12.4f} {row['spearman_r']:<+12.4f}")

    corr_df.to_csv(OUTPUT_DIR / "feature_correlations.csv", index=False)
    print(f"\n  Saved: {OUTPUT_DIR / 'feature_correlations.csv'}")
    print(f"  Features with |r| > 0.05: {sum(corr_df['abs_r'] > 0.05)}/{len(corr_df)}")
    print(f"  Features with |r| > 0.10: {sum(corr_df['abs_r'] > 0.10)}/{len(corr_df)}")

    # =========================================================================
    # H2: Per-city walk-forward Ridge
    # =========================================================================
    print("\n" + "=" * 70)
    print("H2: PER-CITY RIDGE REGRESSION (WALK-FORWARD)")
    print("=" * 70)
    print()

    info_df["event_date"] = pd.to_datetime(info_df["event_date"])
    all_dates = sorted(info_df["event_date"].unique())
    print(f"  Date range: {all_dates[0].date()} to {all_dates[-1].date()}")

    date_groups = defaultdict(list)
    for d in all_dates:
        date_groups[(d.year, d.month)].append(d)
    sorted_months = sorted(date_groups.keys())
    print(f"  Months in data: {len(sorted_months)}")
    print()

    per_city_results = []
    for city in CORE_CITIES:
        city_mask = info_df["city"].values == city
        city_X = X[city_mask].values
        city_y = y[city_mask]
        city_info = info_df[city_mask].copy()
        city_dates = city_info["event_date"].values

        if len(city_y) < 30:
            continue

        train_months = sorted_months[:3]
        preds_all = np.full(len(city_y), np.nan)
        actual_all = np.full(len(city_y), np.nan)

        for test_idx in range(3, len(sorted_months)):
            test_month = sorted_months[test_idx]
            test_dates_set = set(date_groups[test_month])

            train_dates_set = set()
            for tm in train_months:
                train_dates_set.update(date_groups[tm])

            train_idx = np.where([d in train_dates_set for d in city_dates])[0]
            test_idx_arr = np.where([d in test_dates_set for d in city_dates])[0]

            if len(train_idx) < 20 or len(test_idx_arr) < 3:
                train_months.append(test_month)
                continue

            X_tr = city_X[train_idx]
            X_te = city_X[test_idx_arr]
            y_tr = city_y[train_idx]
            y_te = city_y[test_idx_arr]

            mean_ = np.mean(X_tr, axis=0)
            std_ = np.std(X_tr, axis=0)
            std_[std_ == 0] = 1.0
            # Winsorize: clip to 5 std
            X_tr_clipped = np.clip(X_tr, mean_ - 5 * std_, mean_ + 5 * std_)
            X_te_clipped = np.clip(X_te, mean_ - 5 * std_, mean_ + 5 * std_)
            X_tr_s = (X_tr_clipped - mean_) / std_
            X_te_s = (X_te_clipped - mean_) / std_

            alphas = [0.1, 0.5, 1.0, 5.0, 10.0, 50.0, 100.0, 500.0]
            best_alpha = alphas[0]
            best_cv_r2 = -1e9
            for alpha in alphas:
                model = Ridge(alpha=alpha)
                model.fit(X_tr_s, y_tr)
                val_size = max(1, len(y_tr) // 5)
                val_pred = model.predict(X_tr_s[-val_size:])
                val_r2 = r2_score(y_tr[-val_size:], val_pred)
                if val_r2 > best_cv_r2:
                    best_cv_r2 = val_r2
                    best_alpha = alpha

            model = Ridge(alpha=best_alpha)
            model.fit(X_tr_s, y_tr)
            y_pred = model.predict(X_te_s)
            preds_all[test_idx_arr] = y_pred
            actual_all[test_idx_arr] = y_te
            train_months.append(test_month)

        valid = ~np.isnan(preds_all)
        if valid.sum() < 10:
            continue

        r2 = r2_score(actual_all[valid], preds_all[valid])
        dir_acc = np.mean(np.sign(actual_all[valid]) == np.sign(preds_all[valid])) * 100
        mae = mean_absolute_error(actual_all[valid], preds_all[valid])
        bias = np.mean(preds_all[valid] - actual_all[valid])

        n_perm = 500
        perm_r2s = []
        np.random.seed(42 + hash(city) % 1000)
        for _ in range(n_perm):
            perm_y = np.copy(actual_all[valid])
            np.random.shuffle(perm_y)
            perm_r2s.append(r2_score(perm_y, preds_all[valid]))
        p_value = (1 + sum(np.array(perm_r2s) >= r2)) / (1 + n_perm)

        per_city_results.append({
            "city": city,
            "n_OOS": int(valid.sum()),
            "r2": round(r2, 4),
            "dir_acc": round(dir_acc, 1),
            "mae": round(mae, 4),
            "bias": round(bias, 4),
            "best_alpha": best_alpha,
            "perm_p": round(p_value, 4),
        })

        print(f"  {city:<6s}: R²={r2:+.4f}  DirAcc={dir_acc:5.1f}%  MAE={mae:.4f}F  p={p_value:.4f}")

    city_df = pd.DataFrame(per_city_results)
    city_df.to_csv(OUTPUT_DIR / "per_city_ridge_results.csv", index=False)
    print(f"\n  Saved: {OUTPUT_DIR / 'per_city_ridge_results.csv'}")

    # =========================================================================
    # H3: Global feature importance
    # =========================================================================
    print("\n" + "=" * 70)
    print("H3: GLOBAL FEATURE IMPORTANCE (Ridge on pooled data)")
    print("=" * 70)
    print()

    X_pool = X.values
    y_pool = y
    mean_ = np.mean(X_pool, axis=0)
    std_ = np.std(X_pool, axis=0)
    std_[std_ == 0] = 1.0
    X_s = (X_pool - mean_) / std_

    split_idx = int(len(X_s) * 0.75)
    X_tr, X_te = X_s[:split_idx], X_s[split_idx:]
    y_tr, y_te = y_pool[:split_idx], y_pool[split_idx:]

    model = RidgeCV(alphas=[0.1, 0.5, 1.0, 5.0, 10.0, 50.0, 100.0, 500.0])
    model.fit(X_tr, y_tr)
    y_pred = model.predict(X_te)
    print(f"  Global Ridge R² (OOS): {r2_score(y_te, y_pred):+.4f}")
    print(f"  Global Ridge DirAcc: {np.mean(np.sign(y_te) == np.sign(y_pred)) * 100:.1f}%")
    print(f"  Best alpha: {model.alpha_}")
    print()

    coefs = model.coef_
    feat_imp = pd.DataFrame({
        "feature": feature_names,
        "coefficient": coefs,
        "abs_coef": np.abs(coefs),
    }).sort_values("abs_coef", ascending=False)

    print(f"{'Feature':<30s} {'Coefficient':<14s} {'Abs Coef':<12s}")
    print("-" * 56)
    for _, row in feat_imp.head(20).iterrows():
        print(f"{row['feature']:<30s} {row['coefficient']:<+14.6f} {row['abs_coef']:<12.6f}")

    feat_imp.to_csv(OUTPUT_DIR / "global_feature_importance.csv", index=False)
    print(f"\n  Saved: {OUTPUT_DIR / 'global_feature_importance.csv'}")

    # =========================================================================
    # H4: Sub-hypothesis tests
    # =========================================================================
    print("\n" + "=" * 70)
    print("H4: SUB-HYPOTHESIS TESTS")
    print("=" * 70)
    print()

    h_groups = {
        "H1: Spread/Volume Regimes": ["spread_mean", "spread_std", "spread_min", "spread_max",
                                       "spread_median", "spread_cv", "spread_rel_to_mid",
                                       "total_volume", "volume_mean", "volume_std", "volume_cv",
                                       "volume_gini", "vol_top1_share", "vol_top3_share"],
        "H2: Bid-Ask Asymmetry": ["bid_depth", "ask_depth", "ba_imbalance_ratio",
                                   "bid_mean", "ask_mean", "ba_mid_diff",
                                   "bid_spread_skew", "bid_spread_cv"],
        "H3: Bracket Concentration": ["midpoint_gini", "midpoint_entropy", "n_brackets",
                                       "n_active_brackets", "active_share"],
        "H4: Pricing Coherence": ["adj_price_diff_mean", "adj_price_diff_std",
                                   "monotonicity_ratio", "flat_price_ratio",
                                   "greater_less_diff"],
    }

    sub_results = []
    for h_name, h_feats in h_groups.items():
        valid_feats = [f for f in h_feats if f in feature_names]
        if len(valid_feats) < 2:
            continue
        idx = [feature_names.index(f) for f in valid_feats]
        X_h = X.values[:, idx]
        mean_h = np.mean(X_h, axis=0)
        std_h = np.std(X_h, axis=0)
        std_h[std_h == 0] = 1.0
        X_h_s = (X_h - mean_h) / std_h

        best_r2 = -1e9
        best_alpha = 1.0
        for alpha in [0.1, 0.5, 1.0, 5.0, 10.0, 50.0, 100.0]:
            m = Ridge(alpha=alpha)
            m.fit(X_h_s[:split_idx], y_pool[:split_idx])
            yp = m.predict(X_h_s[split_idx:])
            r2_h = r2_score(y_pool[split_idx:], yp)
            if r2_h > best_r2:
                best_r2 = r2_h
                best_alpha = alpha

        m = Ridge(alpha=best_alpha)
        m.fit(X_h_s[:split_idx], y_pool[:split_idx])
        dir_acc_h = np.mean(np.sign(y_pool[split_idx:]) == np.sign(m.predict(X_h_s[split_idx:]))) * 100
        sub_results.append({"hypothesis": h_name, "r2": round(best_r2, 4),
                            "dir_acc": round(dir_acc_h, 1), "best_alpha": best_alpha})
        print(f"  {h_name:<35s} R²={best_r2:+.4f}  DirAcc={dir_acc_h:5.1f}%")

    # =========================================================================
    # Falsification Criteria Summary
    # =========================================================================
    print("\n" + "=" * 70)
    print("FALSIFICATION CRITERIA SUMMARY")
    print("=" * 70)
    print()

    n_pos_r2 = sum(1 for r in per_city_results if r["r2"] > 0)
    n_sig = sum(1 for r in per_city_results if r["r2"] > 0 and r["perm_p"] < 0.10)
    best_r2 = max(r["r2"] for r in per_city_results) if per_city_results else 0
    best_corr_r = corr_df.iloc[0]["abs_r"] if len(corr_df) > 0 else 0
    best_dir = max(r["dir_acc"] for r in per_city_results) if per_city_results else 0

    print(f"  F1 (>=2 cities R²>0): {n_pos_r2}/{len(per_city_results)} positive  {'PASS' if n_pos_r2 >= 2 else 'FAIL'}")
    print(f"    {n_sig} cities with p<0.10")
    print(f"    Best city R² = {best_r2:+.4f}")
    print(f"  F2 (|r|>0.10): Best |r| = {best_corr_r:.4f}  {'PASS' if best_corr_r > 0.10 else 'FAIL'}")
    print(f"  F3 (Global R²>0): {r2_score(y_te, model.predict(X_te)):+.4f}  {'PASS' if r2_score(y_te, model.predict(X_te)) > 0 else 'FAIL'}")
    print(f"  F4 (DirAcc>55%): Best = {best_dir:.1f}%  {'PASS' if best_dir > 55 else 'FAIL'}")

    # Summary
    summary = {
        "n_events": len(all_features),
        "n_cities_analyzed": len(per_city_results),
        "n_features": len(feature_names),
        "n_cities_pos_r2": n_pos_r2,
        "n_cities_p_lt_01": n_sig,
        "best_city_r2": best_r2,
        "best_city": max(per_city_results, key=lambda r: r["r2"])["city"] if per_city_results else None,
        "best_feature": corr_df.iloc[0]["feature"] if len(corr_df) > 0 else None,
        "best_feature_spearman_r": round(float(corr_df.iloc[0]["spearman_r"]), 4) if len(corr_df) > 0 else 0,
        "global_ridge_r2": round(float(r2_score(y_te, model.predict(X_te))), 4),
        "global_dir_acc": round(float(np.mean(np.sign(y_te) == np.sign(model.predict(X_te)))) * 100, 1),
        "f1_pass": bool(n_pos_r2 >= 2),
        "f2_pass": bool(best_corr_r > 0.10),
        "f3_pass": bool(r2_score(y_te, model.predict(X_te)) > 0),
        "f4_pass": bool(best_dir > 55),
    }

    with open(OUTPUT_DIR / "summary_results.json", "w") as f:
        json.dump(summary, f, indent=2, default=str)
    print(f"\n  Saved: {OUTPUT_DIR / 'summary_results.json'}")

    # Save event-level dataset
    event_df = info_df.copy()
    event_df["delta_mu"] = y
    for i, feat in enumerate(feature_names):
        event_df[feat] = X.values[:, i]
    event_df.to_csv(OUTPUT_DIR / "microstructure_features_dataset.csv", index=False)
    print(f"  Saved: {OUTPUT_DIR / 'microstructure_features_dataset.csv'}")

    print("\nDone!")
    return summary


if __name__ == "__main__":
    run_analysis()
