"""
build_master_dataset.py
=======================
Phase 1.1 + 1.3: Reconstruct mu_k / sigma_k from bracket midpoint prices,
merge with ACIS ground truth, compute delta_mu and z_squared.

Input:  data/master_kalshi_t24h.csv
        data/acis_lax_daily.csv
Output: data/ml_dataset_base.csv  (one row per event_date)
"""

import pandas as pd
import numpy as np
from pathlib import Path

DATA = Path(__file__).parent.parent / "data" / "processed"
KALSHI_CSV = DATA / "master_kalshi_t24h.csv"
ACIS_CSV   = DATA / "acis_lax_daily.csv"
OUTPUT     = DATA / "ml_dataset_base.csv"

TAIL_OFFSET = 3.0   # Â°F assumed midpoint offset for less/greater tails


def compute_moments(group, tail_offset=TAIL_OFFSET):
    """
    Given all 6 bracket rows for one event_date, reconstruct the
    market-implied mean (mu_k) and std (sigma_k).

    Look-ahead safety: uses t24h_midpoint (bid-ask midpoint at T-24h).
    actual_temp is NEVER used here.
    """
    mids, probs = [], []

    for _, row in group.iterrows():
        stype = row["strike_type"]
        floor_s = row["floor_strike"]
        cap_s   = row["cap_strike"]
        mid_p   = row["t24h_midpoint"]

        if pd.isna(mid_p):
            return pd.Series({"mu_k": np.nan, "sigma_k": np.nan,
                               "prob_sum_raw": np.nan, "n_brackets": len(group)})

        # Midpoint of the bracket's temperature range
        if stype == "less":
            temp_mid = float(cap_s if pd.notna(cap_s) else floor_s) - tail_offset
        elif stype == "greater":
            temp_mid = float(floor_s if pd.notna(floor_s) else cap_s) + tail_offset
        else:  # between
            temp_mid = (float(floor_s) + float(cap_s)) / 2.0

        mids.append(temp_mid)
        probs.append(float(mid_p))

    probs = np.array(probs)
    mids  = np.array(mids)
    prob_sum_raw = probs.sum()

    # Normalize so probabilities sum to 1
    if prob_sum_raw < 0.01:
        return pd.Series({"mu_k": np.nan, "sigma_k": np.nan,
                           "prob_sum_raw": prob_sum_raw, "n_brackets": len(group)})
    probs_norm = probs / prob_sum_raw

    mu_k    = np.dot(probs_norm, mids)
    sigma_k = np.sqrt(np.dot(probs_norm, mids**2) - mu_k**2)

    return pd.Series({
        "mu_k":         mu_k,
        "sigma_k":      sigma_k,
        "prob_sum_raw": prob_sum_raw,
        "n_brackets":   len(group),
    })


def main():
    # â”€â”€ Load Kalshi bracket data â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    df_k = pd.read_csv(KALSHI_CSV, parse_dates=["event_date"])
    df_k["event_date"] = df_k["event_date"].dt.strftime("%Y-%m-%d")
    print(f"Loaded Kalshi CSV: {len(df_k)} rows, {df_k['event_date'].nunique()} unique dates")

    # â”€â”€ Reconstruct mu_k / sigma_k â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    moments = (
        df_k.groupby("event_date")
            .apply(compute_moments, include_groups=False)
            .reset_index()
    )
    print(f"Moments computed for {len(moments)} event dates")

    # â”€â”€ Load ACIS ground truth â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    df_acis = pd.read_csv(ACIS_CSV)
    df_acis["actual_temp"] = pd.to_numeric(df_acis["actual_temp"], errors="coerce")
    df_acis["precip"]      = pd.to_numeric(df_acis["precip"],      errors="coerce")
    print(f"Loaded ACIS CSV : {len(df_acis)} rows")

    # â”€â”€ Merge â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    df = moments.merge(df_acis[["event_date", "actual_temp", "precip"]],
                       on="event_date", how="left")

    # â”€â”€ Compute delta_mu and z_squared â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    df["delta_mu"]  = df["actual_temp"] - df["mu_k"]
    df["z_squared"] = (df["delta_mu"] / df["sigma_k"]) ** 2

    # â”€â”€ Save â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    df.to_csv(OUTPUT, index=False)
    print(f"\nWrote {len(df)} rows to {OUTPUT}")

    # â”€â”€ Integrity checks â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    print("\n=== INTEGRITY CHECKS ===")
    issues = []

    # Mu_k range
    valid = df.dropna(subset=["mu_k", "actual_temp"])
    print(f"Valid rows (mu_k + actual_temp both present): {len(valid)}")

    mu_range = valid["mu_k"].agg(["min", "max", "mean"])
    print(f"mu_k range:  {mu_range['min']:.1f} â€“ {mu_range['max']:.1f}Â°F  "
          f"(mean {mu_range['mean']:.1f}Â°F)")
    if mu_range["min"] < 45 or mu_range["max"] > 105:
        issues.append(f"mu_k out of plausible range: {mu_range['min']:.1f}â€“{mu_range['max']:.1f}")

    # Sigma_k range
    sig_range = valid["sigma_k"].agg(["min", "max", "mean"])
    print(f"sigma_k range: {sig_range['min']:.2f} â€“ {sig_range['max']:.2f}Â°F  "
          f"(mean {sig_range['mean']:.2f}Â°F)")
    bad_sigma = valid[(valid["sigma_k"] < 1) | (valid["sigma_k"] > 12)]
    if len(bad_sigma):
        issues.append(f"{len(bad_sigma)} rows with sigma_k outside [1,12]Â°F")
        print(f"  âš ï¸  Bad sigma_k dates: {bad_sigma['event_date'].tolist()}")

    # Delta_mu
    dm = valid["delta_mu"]
    print(f"delta_mu: mean={dm.mean():.2f}Â°F  std={dm.std():.2f}Â°F  "
          f"min={dm.min():.1f}  max={dm.max():.1f}")
    if dm.abs().max() > 20:
        issues.append(f"Extreme delta_mu: {dm.abs().max():.1f}Â°F")
    if abs(dm.mean()) > 3:
        issues.append(f"Systematic bias: mean delta_mu = {dm.mean():.2f}Â°F")

    # Prob sum
    ps = df["prob_sum_raw"].dropna()
    print(f"prob_sum_raw: mean={ps.mean():.3f}  min={ps.min():.3f}  max={ps.max():.3f}")
    bad_ps = df[(df["prob_sum_raw"] < 0.85) | (df["prob_sum_raw"] > 1.15)]
    if len(bad_ps):
        issues.append(f"{len(bad_ps)} events with prob_sum_raw outside [0.85, 1.15]")
        print(f"  âš ï¸  Suspicious prob sum dates: {bad_ps['event_date'].tolist()[:10]}")

    # z_squared null hypothesis check
    zs = valid["z_squared"].dropna()
    print(f"z_squared: mean={zs.mean():.3f}  (null expectation = 1.000)")
    if abs(zs.mean() - 1.0) > 0.3:
        issues.append(f"z_squared mean ({zs.mean():.3f}) far from 1.0 â€” check calibration")

    # Missing rates
    for col in ["mu_k", "sigma_k", "actual_temp", "delta_mu"]:
        null_pct = df[col].isnull().mean() * 100
        flag = "âš ï¸ " if null_pct > 20 else "  "
        print(f"  {flag}{col}: {null_pct:.1f}% missing")

    # Sensitivity check: tail offset Â±1Â°F
    print("\n--- Tail offset sensitivity (mu_k mean) ---")
    for offset in [2.0, 3.0, 4.0]:
        test_moments = (
            df_k.groupby("event_date")
                .apply(compute_moments, tail_offset=offset, include_groups=False)
                .reset_index()
        )
        test_df = test_moments.merge(df_acis[["event_date","actual_temp"]],
                                      on="event_date", how="left")
        test_df["dm"] = test_df["actual_temp"] - test_df["mu_k"]
        print(f"  offset={offset}: mean delta_mu = {test_df['dm'].mean():.3f}Â°F")

    # Sample output
    print("\n--- Sample rows ---")
    cols = ["event_date","mu_k","sigma_k","actual_temp","delta_mu","prob_sum_raw"]
    print(valid[cols].tail(10).to_string(index=False))

    if issues:
        print(f"\nWARNING: {len(issues)} issues found:")
        for iss in issues:
            print(f"   * {iss}")
    else:
        print("\nOK: All integrity checks passed.")


if __name__ == "__main__":
    main()




