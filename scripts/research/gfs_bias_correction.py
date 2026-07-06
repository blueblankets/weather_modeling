"""
gfs_bias_correction.py
======================
Per-city, per-month additive bias correction on raw GFS predictions.

Hypothesis: GFS has a systematic warm/cold bias that varies by city and
month. Fitting a simple additive correction (per city, per month) should
reduce MAE to be competitive with the 4-model Ridge ensemble (~1.65F).

If competitive (within 0.1F), this is much simpler to maintain and deploy
than loading 4 models + ridge coefficients — just subtract the bias.

Data:
  - ECMWF archive: data/external/ecmwf_archive/{station}_ecmwf.csv (2024-01 to 2026-06)
    Contains GFS seamless temperature forecasts (temp_gfs_seamless, in Celsius)
  - ACIS ground truth: data/external/acis_{station}_daily.csv (maxt in Fahrenheit)

Outputs:
  - reports/research/gfs_bias_correction/bias_table.json  — Per-city per-month bias (F)
  - reports/research/gfs_bias_correction/results.csv      — Comparison vs Ridge baseline
"""

import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
np.random.seed(42)

ROOT = Path(__file__).resolve().parent.parent.parent
ECMWF_DIR = ROOT / "data" / "external" / "ecmwf_archive"
ACIS_DIR = ROOT / "data" / "external"
OUT_DIR = ROOT / "reports" / "research" / "gfs_bias_correction"
OUT_DIR.mkdir(parents=True, exist_ok=True)

# Cities to analyze — start with the strong 4 + all 14
STRONG_CITIES = ["KLAX", "KBOS", "KDCA", "KATL"]
ALL_CITIES = sorted([
    "KLAX", "KBOS", "KDCA", "KATL", "KSFO", "KNYC", "KPHL",
    "KHOU", "KPHX", "KMIA", "KDEN", "KSEA", "KORD",
])


def load_data(cities=None):
    """Load and merge GFS + ACIS data for requested cities.

    Returns DataFrame with columns:
      date, station, month, gfs_temp_f, actual_temp_f
    """
    if cities is None:
        cities = ALL_CITIES

    records = []
    for st in cities:
        # Load ECMWF archive
        ecmwf_path = ECMWF_DIR / f"{st}_ecmwf.csv"
        if not ecmwf_path.exists():
            print(f"  Warning: no ECMWF data for {st}")
            continue
        df_e = pd.read_csv(ecmwf_path)
        df_e["station"] = st
        df_e["date"] = pd.to_datetime(df_e["date"])

        # Convert GFS from Celsius to Fahrenheit
        if "temp_gfs_seamless" in df_e.columns:
            df_e["gfs_temp_f"] = df_e["temp_gfs_seamless"] * 9.0 / 5.0 + 32.0
        else:
            print(f"  Warning: no temp_gfs_seamless for {st}")
            continue

        # Load ACIS
        acis_path = ACIS_DIR / f"acis_{st}_daily.csv"
        if not acis_path.exists():
            print(f"  Warning: no ACIS data for {st}")
            continue
        df_a = pd.read_csv(acis_path)
        df_a["date"] = pd.to_datetime(df_a["date"])

        # Merge on date
        merged = df_e[["date", "station", "gfs_temp_f"]].merge(
            df_a[["date", "maxt"]], on="date", how="inner"
        )
        merged.rename(columns={"maxt": "actual_temp_f"}, inplace=True)
        merged["month"] = merged["date"].dt.month
        merged["year"] = merged["date"].dt.year
        records.append(merged)

    if not records:
        return pd.DataFrame()
    return pd.concat(records, ignore_index=True)


def compute_metrics(y_true, y_pred):
    """Return dict of regression metrics."""
    err = y_true - y_pred
    return {
        "mae": float(np.abs(err).mean()),
        "rmse": float(np.sqrt((err**2).mean())),
        "bias": float(err.mean()),
        "max_err": float(np.abs(err).max()),
        "n": len(y_true),
    }


def run_bias_correction(df, cities=STRONG_CITIES):
    """Fit per-city, per-month additive bias and evaluate on 2026 test set.

    Train: 2024-2025
    Test:  2026
    Baseline: raw GFS (no correction)
    Bias-corrected: GFS_train_mean - ACIS_train_mean per city + month
    """
    print("=" * 72)
    print("  GFS PER-CITY PER-MONTH ADDITIVE BIAS CORRECTION")
    print("=" * 72)

    train = df[df["year"] < 2026].copy()
    test = df[df["year"] == 2026].copy()

    print(f"\n  Train data: {len(train)} rows ({train['date'].min().date()} to {train['date'].max().date()})")
    print(f"  Test  data: {len(test)} rows ({test['date'].min().date()} to {test['date'].max().date()})\n")

    # ---- Compute per-city per-month bias from training set ----
    bias_table = {}
    raw_metrics = {}
    corrected_metrics = {}

    for st in cities:
        train_st = train[train["station"] == st].dropna(subset=["gfs_temp_f", "actual_temp_f"])
        test_st = test[test["station"] == st].dropna(subset=["gfs_temp_f", "actual_temp_f"])

        if len(train_st) < 30 or len(test_st) < 5:
            print(f"  {st}: Skipping (train={len(train_st)}, test={len(test_st)})")
            continue

        bias_table[st] = {}
        for month in range(1, 13):
            train_m = train_st[train_st["month"] == month]
            if len(train_m) < 3:
                bias_table[st][str(month)] = None
                continue
            # Bias = GFS - actual (positive = GFS warm bias)
            bias = (train_m["gfs_temp_f"] - train_m["actual_temp_f"]).mean()
            bias_table[st][str(month)] = round(float(bias), 3)

        # --- Evaluate on test set ---

        # Raw GFS (no correction)
        raw = compute_metrics(test_st["actual_temp_f"], test_st["gfs_temp_f"])
        raw_metrics[st] = raw

        # Bias-corrected
        corrected_preds = []
        for _, row in test_st.iterrows():
            m = str(row["month"])
            bias_val = bias_table[st].get(m)
            if bias_val is not None:
                corrected_preds.append(row["gfs_temp_f"] - bias_val)
            else:
                corrected_preds.append(row["gfs_temp_f"])

        corrected = compute_metrics(
            test_st["actual_temp_f"].values,
            np.array(corrected_preds)
        )
        corrected_metrics[st] = corrected

        delta = corrected["mae"] - raw["mae"]
        delta_str = f"{delta:+.3f}F"
        if delta < -0.05:
            delta_str += " **BETTER**"
        elif delta > 0.05:
            delta_str += " WORSE"
        else:
            delta_str += " ~same"

        print(f"\n  {'─' * 68}")
        print(f"  {st}:")
        print(f"    Raw GFS:          MAE={raw['mae']:.3f}F, Bias={raw['bias']:+.3f}F, N={raw['n']}")
        print(f"    Bias-corrected:   MAE={corrected['mae']:.3f}F, Bias={corrected['bias']:+.3f}F")
        print(f"    Delta vs raw:     {delta_str}")

        # Per-month breakdown
        print("    Per-month bias (train) / correction effects:")
        for month in range(1, 13):
            bv = bias_table[st].get(str(month))
            if bv is None:
                continue
            test_m = test_st[test_st["month"] == month]
            if len(test_m) < 2:
                continue
            raw_m = compute_metrics(test_m["actual_temp_f"], test_m["gfs_temp_f"])
            corr_m = compute_metrics(
                test_m["actual_temp_f"],
                test_m["gfs_temp_f"] - bv
            )
            m_delta = corr_m["mae"] - raw_m["mae"]
            m_name = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
                       "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][month - 1]
            arrow = "▼" if m_delta < 0 else "▲" if m_delta > 0 else "—"
            print(f"      {m_name:6s}: bias={bv:+.3f}F  raw={raw_m['mae']:.3f}F  "
                  f"corr={corr_m['mae']:.3f}F  {arrow} {abs(m_delta):.3f}F")

    # ---- Overall summary ----
    print(f"\n\n  {'=' * 72}")
    print("  OVERALL COMPARISON")
    print(f"  {'=' * 72}")
    print(f"  {'City':6s} {'Raw MAE':>8s} {'Corr MAE':>9s} {'Delta':>8s} "
          f"{'Raw Bias':>9s} {'Corr Bias':>10s} {'N_test':>6s}")
    print(f"  {'-' * 60}")

    all_raw_mae = []
    all_corr_mae = []
    for st in cities:
        if st not in raw_metrics:
            continue
        r = raw_metrics[st]
        c = corrected_metrics[st]
        delta = c["mae"] - r["mae"]
        d = f"{delta:+.3f}"
        if delta < -0.05:
            d += " *"
        elif delta > 0.05:
            d += " !"
        print(f"  {st:6s} {r['mae']:>8.3f} {c['mae']:>9.3f} {d:>8s} "
              f"{r['bias']:>+9.3f} {c['bias']:>+10.3f} {r['n']:>6d}")
        all_raw_mae.append(r["mae"])
        all_corr_mae.append(c["mae"])

    if all_raw_mae:
        avg_raw = sum(all_raw_mae) / len(all_raw_mae)
        avg_corr = sum(all_corr_mae) / len(all_corr_mae)
        avg_delta = avg_corr - avg_raw
        print(f"  {'-' * 60}")
        print(f"  {'AVG':6s} {avg_raw:>8.3f} {avg_corr:>9.3f} {avg_delta:>+8.3f}")
        print(f"\n  Ridge baseline (from prior cycle): ~1.65F static, ~1.49F on 4-city set")

    # ---- Save outputs ----
    # Bias table
    with open(OUT_DIR / "bias_table.json", "w") as f:
        json.dump(bias_table, f, indent=2)
    print(f"\n  Bias table saved to {OUT_DIR / 'bias_table.json'}")

    # Results CSV
    rows = []
    for st in cities:
        if st not in raw_metrics:
            continue
        rows.append({
            "station": st,
            "raw_mae": raw_metrics[st]["mae"],
            "raw_rmse": raw_metrics[st]["rmse"],
            "raw_bias": raw_metrics[st]["bias"],
            "raw_max_err": raw_metrics[st]["max_err"],
            "raw_n": raw_metrics[st]["n"],
            "corr_mae": corrected_metrics[st]["mae"],
            "corr_rmse": corrected_metrics[st]["rmse"],
            "corr_bias": corrected_metrics[st]["bias"],
            "corr_max_err": corrected_metrics[st]["max_err"],
            "delta_mae": round(corrected_metrics[st]["mae"] - raw_metrics[st]["mae"], 4),
        })
    result_df = pd.DataFrame(rows)
    result_df.to_csv(OUT_DIR / "results.csv", index=False)
    print(f"  Results saved to   {OUT_DIR / 'results.csv'}")

    return bias_table, raw_metrics, corrected_metrics


def run_all_cities(df):
    """Run bias correction on ALL available cities and return summary."""
    bias_table, raw_metrics, corrected_metrics = run_bias_correction(df, ALL_CITIES)

    print(f"\n\n{'=' * 72}")
    print("  FULL CITY SET SUMMARY")
    print(f"{'=' * 72}")

    all_raw = []
    all_corr = []
    for st in sorted(raw_metrics.keys()):
        r = raw_metrics[st]
        c = corrected_metrics[st]
        delta = c["mae"] - r["mae"]
        tag = ""
        if delta < -0.05:
            tag = " **IMPROVED**"
        elif delta > 0.05:
            tag = " (worse)"
        print(f"  {st:6s}: Raw MAE={r['mae']:.3f}F  Corr MAE={c['mae']:.3f}F  "
              f"Delta={delta:+.4f}F{tag}")
        all_raw.append(r["mae"])
        all_corr.append(c["mae"])

    if all_raw:
        print(f"\n  Average across {len(all_raw)} cities:")
        print(f"    Raw GFS MAE:       {sum(all_raw)/len(all_raw):.3f}F")
        print(f"    Bias-corrected MAE: {sum(all_corr)/len(all_corr):.3f}F")
        print(f"    Improvement:        {sum(all_corr)/len(all_corr) - sum(all_raw)/len(all_raw):+.4f}F")


def main():
    print("Loading data...")
    df = load_data()  # all cities
    print(f"  Loaded {len(df)} rows across {df['station'].nunique()} cities")
    print(f"  Date range: {df['date'].min().date()} to {df['date'].max().date()}")

    # Run on strong 4 cities (primary comparison)
    print("\n" + "=" * 72)
    print("  PRIMARY ANALYSIS: 4 Strong Cities")
    print("  Compare vs Ridge baseline: static 4-model Ridge MAE ~1.65F")
    print("  If bias-corrected GFS is within 0.1F, it's a simpler deploy.")
    print("=" * 72)
    run_bias_correction(df, STRONG_CITIES)

    # Run full analysis
    print("\n" + "=" * 72)
    print("  FULL ANALYSIS: All 14 Cities")
    print("=" * 72)
    run_all_cities(df)


if __name__ == "__main__":
    main()
