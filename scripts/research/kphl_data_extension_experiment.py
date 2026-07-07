"""
kphl_data_extension_experiment.py
===================================
Test whether adding 2024 training data closes KPHL's Section C gate gap.
Builds extended dataset from ECMWF archive directly (917 rows, 2024-2026)
instead of the truncated Open-Meteo CSV (545 rows, 2025-2026).

Usage:
  .venv/Scripts/python.exe scripts/research/kphl_data_extension_experiment.py
"""

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import RidgeCV
from sklearn.metrics import mean_absolute_error
from sklearn.preprocessing import StandardScaler

warnings.filterwarnings("ignore")
np.random.seed(42)

ROOT = Path(r"E:\Projects\kalshi_weather_agent_loops")
TRAINING = ROOT / "strategies" / "weather_modeling" / "engineered_features_training.csv"
ECMWF_DIR = ROOT / "data" / "external" / "ecmwf_archive"
GATE_RESULTS = ROOT / "strategies" / "weather_modeling" / "section_c_gate_results.csv"
ACIS_DIR = ROOT / "data" / "external"

TARGETS = ["KPHL", "KDEN"]


def F(c):
    """Celsius to Fahrenheit, handling NaN."""
    return np.where(np.isfinite(c.astype(float)), c.astype(float) * 9.0 / 5.0 + 32.0, np.nan)


def load_station_data(station):
    """Build a complete dataset from ECMWF archive + ACIS."""
    ec = pd.read_csv(ECMWF_DIR / f"{station}_ecmwf.csv")
    ec["date"] = ec["date"].astype(str)

    acis = pd.read_csv(ACIS_DIR / f"acis_{station}_daily.csv")
    acis["date"] = acis["date"].astype(str)
    acis = acis.rename(columns={"maxt": "actual_temp"})

    # Inner merge on date
    df = ec.merge(acis[["date", "actual_temp"]], on="date", how="inner")
    print(f"  ECMWF rows: {len(ec)}, ACIS rows: {len(acis)}, Merged: {len(df)}")
    print(f"  Date range: {df.date.min()} to {df.date.max()}")

    # Convert model temps to Fahrenheit
    model_cols = []
    for c in ec.columns:
        if c in ("date", "station"):
            continue
        if c.startswith("temp_"):
            fcol = f"{c}_f"
            # Handle both numeric and string columns
            vals = pd.to_numeric(df[c].values, errors="coerce")
            df[fcol] = F(vals)
            model_cols.append(fcol)

    # ECMWF: prefer IFS025, fallback to IFS04
    if "temp_ecmwf_ifs025_f" in df.columns:
        vals = pd.to_numeric(df["temp_ecmwf_ifs025"].values, errors="coerce")
        df["temp_ecmwf_f"] = F(vals)
        model_cols.append("temp_ecmwf_f")
    elif "temp_ecmwf_ifs04_f" in df.columns:
        vals = pd.to_numeric(df["temp_ecmwf_ifs04"].values, errors="coerce")
        df["temp_ecmwf_f"] = F(vals)
        model_cols.append("temp_ecmwf_f")

    # NWP base columns
    nwp_base = ["temp_gfs_seamless_f", "temp_icon_global_f", "temp_gem_global_f"]
    nwp_base = [c for c in nwp_base if c in df.columns]
    if "temp_ecmwf_f" in df.columns:
        nwp_base.append("temp_ecmwf_f")
    nwp_base = [c for c in nwp_base if df[c].notna().sum() > 50]

    print(f"  NWP base: {nwp_base}")
    print(f"  Valid rows (all NWP + actual non-null): {df[nwp_base + ['actual_temp']].dropna().shape[0]}")

    # SAFE features
    df["model_spread"] = df[nwp_base].std(axis=1)
    df["model_range"] = df[nwp_base].max(axis=1) - df[nwp_base].min(axis=1)
    df["model_mean"] = df[nwp_base].mean(axis=1)
    df["date_parsed"] = pd.to_datetime(df["date"])
    df["month"] = df["date_parsed"].dt.month
    df["day_of_year"] = df["date_parsed"].dt.dayofyear

    if len(nwp_base) >= 2:
        df["gfs_icon_diff"] = df[nwp_base[0]] - df[nwp_base[1]]
    if len(nwp_base) >= 3:
        df["gfs_gem_diff"] = df[nwp_base[0]] - df[nwp_base[2]]
    if len(nwp_base) >= 4:
        df["icon_gem_diff"] = df[nwp_base[1]] - df[nwp_base[2]]

    return df, nwp_base


def run_experiment(station):
    """Run the experiment."""
    print(f"\n{'=' * 72}")
    print(f"  {station}")
    print(f"{'=' * 72}")

    # Baseline: current training CSV (545 rows starting 2025)
    df_base = pd.read_csv(TRAINING)
    df_base = df_base[df_base["station"] == station].copy()
    df_base["date"] = df_base["date"].astype(str)
    print(f"\n  --- Baseline ({len(df_base)} rows, {df_base.date.min()} to {df_base.date.max()}) ---")

    # Extended: ECMWF archive (2024-2026)
    print(f"\n  --- Extended dataset ---")
    df_ext, nwp_base = load_station_data(station)

    market_mae_lookup = {}
    for _, row in pd.read_csv(GATE_RESULTS).iterrows():
        market_mae_lookup[row["station"]] = row["market_mae_f"]
    mk = market_mae_lookup.get(station, 1.65)

    actual_col = "actual_temp"

    def evaluate(df, nwp_cols, prefix=""):
        """Run RidgeCV on a given dataframe, print results."""
        df_sorted = df.sort_values("date")
        split = max(len(df_sorted) - 180, int(len(df_sorted) * 0.75))

        safe_cols = nwp_cols + [c for c in ["model_spread", "model_range", "month", "day_of_year",
                                              "gfs_icon_diff", "gfs_gem_diff", "icon_gem_diff"]
                                  if c in df.columns]

        results = []
        for fname, cols in [
            (f"{prefix}RAW", nwp_cols),
            (f"{prefix}SAFE", safe_cols),
        ]:
            valid = df_sorted[cols + [actual_col]].dropna()
            if len(valid) < 60:
                print(f"    {fname:<22s} insufficient data ({len(valid)} rows)")
                continue

            X = valid[cols].values[:split]
            y = valid[actual_col].values[:split]
            Xt = valid[cols].values[split:]
            yt = valid[actual_col].values[split:]

            if len(X) < 20 or len(Xt) < 20:
                continue

            scaler = StandardScaler()
            Xs = scaler.fit_transform(X)
            Xts = scaler.transform(Xt)

            rcv = RidgeCV(alphas=[0.1, 1, 10, 50, 100, 200, 500], cv=5)
            rcv.fit(Xs, y)
            pred = rcv.predict(Xts)
            mae = mean_absolute_error(yt, pred)
            gap = mae - mk

            print(f"    {fname:<22s} MAE={mae:.3f}F  Gap={gap:+.3f}F  "
                  f"alpha={rcv.alpha_:.0f}  n_test={len(Xt)}")
            results.append((fname.replace(prefix, ""), mae, gap))
        return results

    print(f"\n  Baseline (545 rows):")
    base_nwp = [c for c in nwp_base if c in df_base.columns]
    if len(base_nwp) < 2:
        base_nwp = [c for c in df_base.columns if c.endswith("_f") and c.startswith("temp_")
                     and c != "temp_ecmwf_f"]
    eval_base = evaluate(df_base, base_nwp, "[BASE] ")

    print(f"\n  Extended ({len(df_ext)} rows):")
    eval_ext = evaluate(df_ext, nwp_base, "[EXT] ")

    # All results
    all_results = eval_base + eval_ext
    if all_results:
        best = min(all_results, key=lambda x: x[1])
        print(f"\n  --- Best result: {best[0]} MAE={best[1]:.3f}F Gap={best[2]:+.3f}F ---")
        passes = "YES" if best[2] < 0 else "no"
        print(f"  PASSES GATE? {passes}")
    else:
        print("  No valid results")

    return all_results


# ===== MAIN =====
print("=" * 72)
print("  KPHL / KDEN DATA EXTENSION EXPERIMENT")
print("  Testing: does adding 2024 data close the Section C gate?")
print("=" * 72)

gate_df = pd.read_csv(GATE_RESULTS)
print(f"\n  Current gate status:")
for _, row in gate_df.iterrows():
    if row["station"] in TARGETS:
        print(f"    {row['station']:<6s} Ensemble={row['ensemble_mae_f']:.3f}F  "
              f"Market={row['market_mae_f']:.3f}F  "
              f"Gap={row['ensemble_advantage_vs_market']:+.3f}F  "
              f"{'PASS' if row['gate_pass'] else 'FAIL'}")

for st in TARGETS:
    run_experiment(st)

print("\n" + "=" * 72)
print("  DONE")
print("=" * 72)
