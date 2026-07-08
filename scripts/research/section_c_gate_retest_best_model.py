#!/usr/bin/env python3
"""
section_c_gate_retest_best_model.py

Test whether using the per-city best single model (instead of equal-weight ensemble)
would push any currently-failing city past the Section C gate.

Unlike the Ridge-based ensemble in production, this tests:
1. Best single model per city (from above analysis)
2. GFS-only for all cities (since GFS wins most)
3. GFS-first with ICON fallback (GFS dominates 10/13 cities)

Compare against market MAE from prior work.
"""
import csv, json, warnings
from pathlib import Path
import numpy as np

warnings.filterwarnings('ignore')

ROOT = Path(__file__).resolve().parent.parent.parent
ENG_FILE = ROOT / "strategies" / "weather_modeling" / "engineered_features_training.csv"

# Market MAEs from prior Section C gate results (status.md + experiment_log.md)
MARKET_MAE = {
    "KATL": 1.760,
    "KBOS": 1.969,
    "KDCA": 1.860,
    "KDEN": 1.928,
    "KHOU": 1.299,
    "KLAX": 1.539,
    "KMIA": 1.172,
    "KNYC": 1.672,
    "KORD": 1.650,
    "KPHL": 1.617,
    "KPHX": 1.068,
    "KSEA": 1.524,
    "KSFO": 1.763,
}

# Individual model MAEs from the 3-model run (full dataset, all models in C -> F)
INDIVIDUAL_MAE_3M = {
    "KATL": {"GFS": 1.977, "ICON": 2.826, "GEM": 3.531},
    "KBOS": {"GFS": 1.901, "ICON": 2.325, "GEM": 3.335},
    "KDCA": {"GFS": 1.670, "ICON": 2.215, "GEM": 2.689},
    "KDEN": {"GFS": 3.595, "ICON": 3.292, "GEM": 3.858},
    "KHOU": {"GFS": 3.478, "ICON": 1.703, "GEM": 2.661},
    "KLAX": {"GFS": 1.038, "ICON": 2.619, "GEM": 2.011},
    "KMIA": {"GFS": 2.356, "ICON": 1.603, "GEM": 1.783},
    "KNYC": {"GFS": 1.629, "ICON": 2.039, "GEM": 2.584},
    "KORD": {"GFS": 1.919, "ICON": 2.482, "GEM": 3.147},
    "KPHL": {"GFS": 1.965, "ICON": 2.883, "GEM": 2.768},
    "KPHX": {"GFS": 1.946, "ICON": 2.512, "GEM": 2.614},
    "KSEA": {"GFS": 2.741, "ICON": 3.291, "GEM": 3.107},
    "KSFO": {"GFS": 2.360, "ICON": 4.089, "GEM": 3.714},
}

# Production ensemble MAE from the 3-model analysis above
ENSEMBLE_MAE_3M = {
    "KATL": 2.642, "KBOS": 2.189, "KDCA": 1.986, "KDEN": 3.065,
    "KHOU": 1.946, "KLAX": 1.500, "KMIA": 1.802, "KNYC": 1.783,
    "KORD": 2.365, "KPHL": 2.382, "KPHX": 2.306, "KSEA": 2.972,
    "KSFO": 2.591,
}

# Best model per city
BEST_MODEL = {}
for city in sorted(MARKET_MAE.keys()):
    models = INDIVIDUAL_MAE_3M[city]
    best = min(models, key=models.get)
    BEST_MODEL[city] = best

print("SECTION C GATE — BEST-SINGLE-MODEL vs MARKET MAE")
print("=" * 100)
print(f"{'City':<8} {'Ensemble':<10} {'BestModel':<10} {'BestM':<8} {'BestMAE':<10} {'Market':<10} {'Gap(E)':<10} {'Gap(B)':<10} {'GateB?':<8}")
print("-" * 100)

pass_ensemble = 0
pass_best = 0
pass_gfs_only = 0

for city in sorted(MARKET_MAE.keys()):
    mkt = MARKET_MAE[city]
    ens = ENSEMBLE_MAE_3M[city]
    bm = BEST_MODEL[city]
    bm_mae = INDIVIDUAL_MAE_3M[city][bm]
    gap_e = mkt - ens  # positive = ensemble beats market
    gap_b = mkt - bm_mae  # positive = best model beats market
    gfs_mae = INDIVIDUAL_MAE_3M[city]["GFS"]
    gap_g = mkt - gfs_mae

    gate_e = "PASS" if gap_e > 0 else "FAIL"
    gate_b = "PASS" if gap_b > 0 else "FAIL"
    gate_g = "PASS" if gap_g > 0 else "FAIL"

    if gate_e == "PASS": pass_ensemble += 1
    if gate_b == "PASS": pass_best += 1
    if gate_g == "PASS": pass_gfs_only += 1

    print(f"{city:<8} {ens:<10.3f} {bm:<10} {bm:<8} {bm_mae:<10.3f} {mkt:<10.3f} {gap_e:<+10.3f} {gap_b:<+10.3f} {gate_b:<8}")

print("-" * 100)
print(f"Gate passes with equal-weight ensemble: {pass_ensemble}/13")
print(f"Gate passes with best single model: {pass_best}/13")
print(f"Gate passes with GFS-only: {pass_gfs_only}/13")

print("\n\nDETAIL: Currently-failing cities")
fail_cities = ["KDEN", "KPHL", "KORD"]
for c in fail_cities:
    mkt = MARKET_MAE[c]
    ens = ENSEMBLE_MAE_3M[c]
    bm = BEST_MODEL[c]
    bm_mae = INDIVIDUAL_MAE_3M[c][bm]
    gfs = INDIVIDUAL_MAE_3M[c]["GFS"]
    print(f"\n{c}:")
    print(f"  Ensemble MAE={ens:.3f} vs Market={mkt:.3f} (gap={mkt-ens:+.3f})")
    print(f"  Best model: {bm} MAE={bm_mae:.3f} vs Market={mkt:.3f} (gap={mkt-bm_mae:+.3f})")
    print(f"  GFS-only MAE={gfs:.3f} vs Market={mkt:.3f} (gap={mkt-gfs:+.3f})")
    # Also check each individual model
    for m in ["GFS", "ICON", "GEM"]:
        gap = mkt - INDIVIDUAL_MAE_3M[c][m]
        print(f"    {m}: MAE={INDIVIDUAL_MAE_3M[c][m]:.3f}, gap={gap:+.3f}")


# Now analyze ensemble vs best model vs GFS-only for PASSING cities
print("\n\nPASSING CITIES: How much improvement from best model?")
pass_cities = [c for c in sorted(MARKET_MAE.keys()) if MARKET_MAE[c] - ENSEMBLE_MAE_3M[c] > 0]
for c in pass_cities:
    mkt = MARKET_MAE[c]
    ens = ENSEMBLE_MAE_3M[c]
    bm = BEST_MODEL[c]
    bm_mae = INDIVIDUAL_MAE_3M[c][bm]
    gfs = INDIVIDUAL_MAE_3M[c]["GFS"]
    margin_e = mkt - ens
    margin_b = mkt - bm_mae
    print(f"  {c}: ensemble edge={margin_e:+.3f}, {bm} edge={margin_b:+.3f}, GFS edge={mkt-gfs:+.3f}")
