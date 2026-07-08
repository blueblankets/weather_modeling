"""
ev_cdf_calibration_analysis_v4.py
=====================================
CDF Calibration Quality Analysis — FINAL CORRECTED VERSION.

Key fix: ECMWF archive data is in CELSIUS. Ridge coefficients were trained
on CELSIUS inputs. Do NOT convert to Fahrenheit before applying them.

Analysis:
1. Load ECMWF archive (model temps in Celsius)
2. Apply Ridge coefficients (Celsius-based) to get calibrated prediction
3. Both pred and actual are in Fahrenheit (actual from market data)
4. Convert Ridge pred C→F before comparing
5. Test CDF calibration: N(ridge_pred_f, sigma) vs actual outcomes
"""

import csv, json, math, os
from pathlib import Path
from datetime import datetime
from collections import defaultdict
from statistics import NormalDist, mean, stdev

import numpy as np
import pandas as pd

ROOT = Path(r"E:\Projects\kalshi_weather_agent_loops")
MARKET_DATA = ROOT / "data" / "processed" / "kalshi_allcities_t24h_2026_with_ground_truth.csv"
ECMWF_DIR = ROOT / "data" / "external" / "ecmwf_archive"
SIGMA_PATH = ROOT / "strategies" / "weather_modeling" / "section_c_sigma_estimates.json"
RIDGE_4MODEL = ROOT / "strategies" / "weather_modeling" / "ridge_coefficients_4model.json"
RIDGE_SAFE = ROOT / "strategies" / "weather_modeling" / "ridge_coefficients_safe.json"
OUTPUT_DIR = ROOT / "reports" / "research" / "ev_cdf_calibration"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

GATE_PASSING_CITIES = [
    "KLAX", "KMIA", "KATL", "KBOS", "KHOU", "KNYC", "KDCA",
    "KSFO", "KPHX", "KSEA", "KPHL", "KORD", "KDEN",
]

NORM = NormalDist(mu=0, sigma=1)

def norm_cdf(x, mu, sigma):
    if sigma <= 0: return 0.5
    return NORM.cdf((x - mu) / sigma)

def compute_bracket_p_hit(strike_type, floor, cap, mu_f, sigma_f):
    """mu_f and sigma_f in Fahrenheit."""
    try:
        mu = float(mu_f)
        sigma = float(sigma_f)
    except:
        return None
    if strike_type == "greater":
        try:
            f = float(floor) if floor and str(floor).strip() else None
            c = float(cap) if cap and str(cap).strip() else None
        except: return None
        if c is not None and f is not None:
            return norm_cdf(c, mu, sigma) - norm_cdf(f, mu, sigma)
        elif c is not None:
            return norm_cdf(c, mu, sigma)
        elif f is not None:
            return 1.0 - norm_cdf(f, mu, sigma)
    elif strike_type == "less":
        try:
            c = float(cap) if cap and str(cap).strip() else None
        except: return None
        if c is not None:
            return norm_cdf(c, mu, sigma)
    elif strike_type == "between":
        try:
            f = float(floor) if floor and str(floor).strip() else None
            c = float(cap) if cap and str(cap).strip() else None
        except: return None
        if f is not None and c is not None:
            return norm_cdf(c, mu, sigma) - norm_cdf(f, mu, sigma)
    return None

def ridge_predict_celsius(temps_c_dict, station, ridge_coefs_4model, safe_coefs=None):
    """Compute Ridge prediction from model temps in CELSIUS.
    Ridge coefficients expect Celsius inputs.
    Returns prediction in Celsius (convert to F after)."""
    gfs = temps_c_dict.get("gfs")
    icon = temps_c_dict.get("icon")
    gem = temps_c_dict.get("gem")
    ecmwf = temps_c_dict.get("ecmwf")
    
    # Try SAFE coefficients first (they're trained on scaled features in Fahrenheit)
    safe = safe_coefs.get(station) if safe_coefs else None
    if safe and safe.get("feature_set", "").startswith("SAFE"):
        # SAFE coefficients use scaled Fahrenheit features
        # Need: get raw model temps in F, then standardize, then predict
        # This is more complex — fall back to 4-model for now
        pass
    
    # Fall back to 4-model coefficients (trained on Celsius)
    coef = ridge_coefs_4model.get(station)
    if not coef:
        return None
    
    c_gfs = coef.get('gfs', 0)
    c_icon = coef.get('icon', 0)
    c_gem = coef.get('gem', 0)
    c_ecmwf = coef.get('ecmwf', 0)
    intercept = coef.get('intercept', 0)
    
    if gfs is None or icon is None or gem is None:
        return None
    
    pred_c = gfs * c_gfs + icon * c_icon + gem * c_gem
    if ecmwf is not None and abs(c_ecmwf) > 0.001:
        pred_c += ecmwf * c_ecmwf
    pred_c += intercept
    
    # Convert to Fahrenheit
    pred_f = pred_c * 9.0 / 5.0 + 32.0
    return pred_f

def ridge_predict_safe_fahrenheit(temps_f_dict, station, safe_coefs):
    """Compute SAFE Ridge prediction from model temps in FAHRENHEIT.
    Returns Fahrenheit prediction directly."""
    safe = safe_coefs.get(station)
    if not safe:
        return None
    
    feats = safe.get("features", [])
    coefs_raw = safe.get("coefs", [])
    intercept = safe.get("intercept", 0)
    feature_set = safe.get("feature_set", "")
    
    # Handle RAW_4MODEL (just uses model temps, same as 4-model)
    if feature_set == "RAW_4MODEL":
        # These coefficients might be Celsius-based
        return None  # fall through to celsius path
    
    # SAFE features use scaled Fahrenheit data
    scaler_mean = safe.get("scaler_mean", [])
    scaler_std = safe.get("scaler_std", [])
    
    if not scaler_mean or not scaler_std:
        return None
    
    # Build feature vector
    # Only include features we can compute from model temps
    # For full SAFE we'd need: temp_gfs_seamless_f, temp_icon_global_f, temp_gem_global_f,
    #   model_spread, model_std, model_range, gfs_icon_diff, gfs_gem_diff, icon_gem_diff,
    #   month, day_of_year, temp_ecmwf_f
    
    gfs_f = temps_f_dict.get("gfs")
    icon_f = temps_f_dict.get("icon")
    gem_f = temps_f_dict.get("gem")
    ecmwf_f = temps_f_dict.get("ecmwf")
    
    if gfs_f is None or icon_f is None or gem_f is None:
        return None
    
    model_spread = abs(max(gfs_f, icon_f, gem_f) - min(gfs_f, icon_f, gem_f))
    vals = [gfs_f, icon_f, gem_f]
    model_std = np.std(vals) if len(vals) > 1 else 0
    model_range = max(vals) - min(vals)
    gfs_icon_diff = gfs_f - icon_f
    gfs_gem_diff = gfs_f - gem_f
    icon_gem_diff = icon_f - gem_f
    month = 6  # default — will be inaccurate without event date
    day_of_year = 180
    
    ecmwf_feat = ecmwf_f if ecmwf_f is not None else (gfs_f + icon_f + gem_f) / 3.0
    
    raw_feats = [gfs_f, icon_f, gem_f, model_spread, model_std, model_range,
                 gfs_icon_diff, gfs_gem_diff, icon_gem_diff, month, day_of_year, ecmwf_feat]
    
    # Standardize
    scaled = [(raw_feats[i] - scaler_mean[i]) / max(scaler_std[i], 0.001) 
              for i in range(min(len(raw_feats), len(scaler_mean), len(coefs_raw)))]
    
    # Apply scaled coefficients
    coefs_scaled = safe.get("coefs_scaled", coefs_raw)
    pred = sum(scaled[i] * coefs_scaled[i] for i in range(len(scaled))) + safe.get("intercept_scaled", intercept)
    return pred

def get_sigma_for_date(city_sigmas, event_date_str):
    if city_sigmas is None: return 1.5
    try:
        month = int(str(event_date_str).split("-")[1])
        monthly = city_sigmas.get("monthly_sigma", {})
        if str(month) in monthly:
            return monthly[str(month)].get("sigma_f", city_sigmas.get("sigma_all_f", 1.5))
        return city_sigmas.get("sigma_all_f", 1.5)
    except:
        return city_sigmas.get("sigma_all_f", 1.5)

def main():
    print("=" * 70)
    print("EV CDF CALIBRATION ANALYSIS V4 — CORRECTED (Celsius Coefficients)")
    print("=" * 70)
    
    print("\nLoading data...")
    with open(SIGMA_PATH) as f: sigmas = json.load(f)
    with open(RIDGE_4MODEL) as f: ridge_coefs = json.load(f)
    try:
        with open(RIDGE_SAFE) as f: safe_coefs = json.load(f)
    except: safe_coefs = {}
    
    print(f"  Sigma: {len(sigmas)} cities, 4-model Ridge: {len(ridge_coefs)}, SAFE: {len(safe_coefs)}")
    
    # Load ECMWF archive — model temps are in CELSIUS
    ecmwf_data = {}
    for fname in sorted(os.listdir(ECMWF_DIR)):
        if not fname.endswith("_ecmwf.csv"): continue
        st = fname.replace("_ecmwf.csv", "")
        df = pd.read_csv(ECMWF_DIR / fname)
        df["date"] = pd.to_datetime(df["date"])
        ecmwf_data[st] = df
    print(f"  ECMWF archive: {len(ecmwf_data)} city files")
    
    market_df = pd.read_csv(MARKET_DATA)
    print(f"  Market data: {len(market_df)} rows")
    
    # Build predictions for each gate-passing city
    station_to_ecmwf = {
        "KLAX": "KLAX", "KMIA": "KMIA", "KATL": "KATL", "KBOS": "KBOS",
        "KHOU": "KHOU", "KNYC": "KNYC", "KDCA": "KDCA",
        "KSFO": "KSFO", "KPHX": "KPHX", "KSEA": "KSEA",
        "KPHL": "KPHL", "KORD": "KORD", "KDEN": "KDEN",
    }
    
    all_cal_rows = []
    city_cal_rows = defaultdict(list)
    city_events = defaultdict(list)
    
    for city in GATE_PASSING_CITIES:
        ecmwf_key = station_to_ecmwf.get(city)
        if ecmwf_key not in ecmwf_data:
            print(f"  {city}: No ECMWF data")
            continue
        
        ecmwf_df = ecmwf_data[ecmwf_key]
        city_mask = market_df["nws_station"] == city
        city_df = market_df[city_mask].copy()
        city_df["date_str"] = city_df["event_date"]
        
        event_dates = city_df["date_str"].unique()
        date_to_pred = {}
        
        for d in event_dates:
            d_dt = pd.to_datetime(d)
            match = ecmwf_df[ecmwf_df["date"] == d_dt]
            if len(match) == 0: continue
            
            row = match.iloc[0]
            # Model temps are in CELSIUS
            temps_c = {
                "gfs": float(row["temp_gfs_seamless"]) if pd.notna(row["temp_gfs_seamless"]) else None,
                "icon": float(row["temp_icon_global"]) if pd.notna(row["temp_icon_global"]) else None,
                "gem": float(row["temp_gem_global"]) if pd.notna(row["temp_gem_global"]) else None,
                "ecmwf": float(row.get("temp_ecmwf_ifs025", row.get("temp_ecmwf_ifs04", np.nan))) if pd.notna(row.get("temp_ecmwf_ifs025", row.get("temp_ecmwf_ifs04", np.nan))) else None,
            }
            
            # 4-model Ridge prediction (trained on CELSIUS)
            pred_f = ridge_predict_celsius(temps_c, city, ridge_coefs, safe_coefs)
            
            # Also try SAFE using Fahrenheit
            temps_f = {k: v * 9/5 + 32 if v is not None else None for k, v in temps_c.items()}
            safe_pred_f = ridge_predict_safe_fahrenheit(temps_f, city, safe_coefs)
            
            if pred_f is not None:
                date_to_pred[d] = pred_f
            elif safe_pred_f is not None:
                date_to_pred[d] = safe_pred_f
        
        n_matched = len(date_to_pred)
        
        # Build calibration rows
        city_rows = []
        event_temps = []
        for _, r in city_df.iterrows():
            d = r["date_str"]
            if d not in date_to_pred: continue
            
            pred_f = date_to_pred[d]
            actual_temp = float(r["actual_temp"]) if pd.notna(r["actual_temp"]) else None
            if actual_temp is None: continue
            
            sigma = get_sigma_for_date(sigmas.get(city), d)
            
            strike_type = r["strike_type"]
            floor_strike = str(r.get("floor_strike", "") if pd.notna(r.get("floor_strike", np.nan)) else "")
            cap_strike = str(r.get("cap_strike", "") if pd.notna(r.get("cap_strike", np.nan)) else "")
            
            p_hit = compute_bracket_p_hit(strike_type, floor_strike, cap_strike, pred_f, sigma)
            if p_hit is None or not (0 <= p_hit <= 1): continue
            
            result = str(r.get("result", "")).strip().lower()
            actual_hit = 1.0 if result == "yes" else 0.0
            midpoint = float(r["t24h_midpoint"]) if pd.notna(r["t24h_midpoint"]) else 0.5
            
            rec = {
                "city": city, "event_date": d, "event_ticker": r["event_ticker"],
                "bracket_ticker": r["bracket_ticker"], "strike_type": strike_type,
                "ridge_pred_f": round(pred_f, 2), "sigma": sigma,
                "p_hit": round(p_hit, 4), "actual_hit": actual_hit,
                "actual_temp": actual_temp, "midpoint": midpoint,
            }
            city_rows.append(rec)
            all_cal_rows.append(rec)
        
        city_cal_rows[city] = city_rows
        
        # Collect unique events for PIT
        seen_events = set()
        for _, r in city_df.iterrows():
            d = r["date_str"]
            if d in date_to_pred:
                actual = float(r["actual_temp"]) if pd.notna(r["actual_temp"]) else None
                if actual is not None:
                    key = (d, date_to_pred[d], actual)
                    if key not in seen_events:
                        seen_events.add(key)
                        event_temps.append({
                            "date": d, "pred_f": date_to_pred[d], "actual_temp": actual
                        })
        city_events[city] = event_temps
        
        if n_matched == 0:
            print(f"  {city}: 0 events matched")
        else:
            rng = f"{min(r['ridge_pred_f'] for r in city_rows):.1f}-{max(r['ridge_pred_f'] for r in city_rows):.1f}F"
            print(f"  {city}: {len(city_rows)} brackets, {n_matched} events, "
                  f"ridge_pred range={rng}")
    
    print(f"\nTotal: {len(all_cal_rows)} calibration rows across {len(city_cal_rows)} cities")
    
    if len(all_cal_rows) < 100:
        print("Too few rows — aborting.")
        return
    
    # =============================================
    # 1. RELIABILITY DIAGRAMS
    # =============================================
    print("\n\n" + "=" * 60)
    print("1. RELIABILITY DIAGRAMS")
    print("=" * 60)
    
    city_reliability = {}
    
    for city in GATE_PASSING_CITIES:
        rows = city_cal_rows.get(city, [])
        if len(rows) < 20: continue
        
        bins = {i: [] for i in range(10)}
        for r in rows:
            idx = min(int(r["p_hit"] * 10), 9)
            bins[idx].append(r["actual_hit"])
        
        total_brier = 0.0
        n_total = 0
        bins_in_ci = 0
        bins_checked = 0
        
        print(f"\n  {city} ({len(rows)} brackets, "
              f"pred range={min(r['ridge_pred_f'] for r in rows):.1f}-{max(r['ridge_pred_f'] for r in rows):.1f}F, "
              f"actual range={min(r['actual_temp'] for r in rows):.1f}-{max(r['actual_temp'] for r in rows):.1f}F):")
        
        for bin_idx in range(10):
            hits = bins[bin_idx]
            if len(hits) == 0: continue
            p_forecast = (bin_idx + 0.5) / 10.0
            p_observed = mean(hits)
            se = math.sqrt(p_observed * (1 - p_observed) / len(hits)) if len(hits) > 0 else 0
            ci_lower = max(0, p_observed - 1.96 * se)
            ci_upper = min(1, p_observed + 1.96 * se)
            in_ci = ci_lower <= p_forecast <= ci_upper
            marker = "✓" if in_ci else "✗"
            print(f"    {p_forecast*100:5.0f}% (n={len(hits):4d}): "
                  f"obs={p_observed:.3f} [{ci_lower:.3f},{ci_upper:.3f}] {marker}")
            
            if len(hits) >= 10:
                bins_checked += 1
                if in_ci: bins_in_ci += 1
            
            for h in hits:
                total_brier += (p_forecast - h) ** 2
                n_total += 1
        
        brier = total_brier / n_total if n_total > 0 else 0
        base_rate = mean(r["actual_hit"] for r in rows)
        baseline = base_rate * (1 - base_rate)
        skill = 1 - brier / baseline if baseline > 0 else 0
        pct_cal = bins_in_ci / bins_checked if bins_checked > 0 else 0
        
        city_reliability[city] = {
            "n": len(rows), "brier": brier, "baseline": baseline, "skill": skill,
            "calibrated_frac": pct_cal,
        }
        
        # Also compute avg P(hit) vs base rate
        mean_p = mean(r["p_hit"] for r in rows)
        print(f"    Brier={brier:.4f}, base={baseline:.4f}, skill={skill:.3f}, "
              f"calibrated={pct_cal:.0%}, mean P(hit)={mean_p:.3f}, obs_rate={base_rate:.3f}")
    
    # =============================================
    # 2. PIT HISTOGRAM
    # =============================================
    print("\n\n" + "=" * 60)
    print("2. PIT HISTOGRAM")
    print("=" * 60)
    
    pit_pass = 0
    pit_fail = 0
    
    for city in GATE_PASSING_CITIES:
        events = city_events.get(city, [])
        if len(events) < 5: continue
        
        pits = []
        for e in events:
            sigma = get_sigma_for_date(sigmas.get(city), e["date"])
            if sigma <= 0: continue
            pit = norm_cdf(e["actual_temp"], e["pred_f"], sigma)
            if pit is not None and 0 <= pit <= 1:
                pits.append(pit)
        
        if len(pits) < 5: continue
        
        m_pit = mean(pits)
        std_pit = stdev(pits) if len(pits) > 1 else 0
        
        n_bins = 10
        counts = [0] * n_bins
        for p in pits:
            idx = min(int(p * n_bins), n_bins - 1)
            counts[idx] += 1
        expected = len(pits) / n_bins
        chi2 = sum((c - expected) ** 2 / expected for c in counts)
        uniform = chi2 < 16.92
        
        if uniform: pit_pass += 1
        else: pit_fail += 1
        
        bias = ""
        if m_pit < 0.45: bias = " (too WARM)"
        elif m_pit > 0.55: bias = " (too COLD)"
        
        status = "✓" if uniform else "✗"
        print(f"  {city}: N={len(pits)}, chi2={chi2:.1f}, "
              f"mean(PIT)={m_pit:.3f}, std={std_pit:.3f} — {status}{bias}")
        
        # Show bias in F
        mean_pred = mean(e["pred_f"] for e in events)
        mean_actual = mean(e["actual_temp"] for e in events)
        print(f"    Mean pred={mean_pred:.1f}F, mean actual={mean_actual:.1f}F, bias={mean_pred-mean_actual:+.1f}F")
    
    print(f"\n  PIT: {pit_pass}/{pit_pass+pit_fail} cities pass")
    
    # =============================================
    # 3. SIGMA SENSITIVITY
    # =============================================
    print("\n\n" + "=" * 60)
    print("3. SIGMA SENSITIVITY")
    print("=" * 60)
    
    sigma_mults = [0.6, 0.8, 1.0, 1.2, 1.5]
    overall_changes = defaultdict(int)
    overall_total = 0
    
    for city in GATE_PASSING_CITIES:
        rows = city_cal_rows.get(city, [])
        if len(rows) < 20: continue
        
        ev_groups = defaultdict(list)
        for r in rows:
            ev_groups[r["event_ticker"]].append(r)
        
        city_total = 0
        city_changes = defaultdict(int)
        
        for ev, ebs in ev_groups.items():
            if len(ebs) < 2: continue
            city_total += 1
            base_sigma = ebs[0]["sigma"]
            
            evs = {}
            for sm in sigma_mults:
                adj_sigma = base_sigma * sm
                max_ev = -999
                for b in ebs:
                    p = compute_bracket_p_hit(b["strike_type"], "", "", b["ridge_pred_f"], adj_sigma)
                    if p is not None:
                        ev = p * 1.0 - b["midpoint"]
                        if ev > max_ev: max_ev = ev
                if max_ev > -999: evs[sm] = max_ev
            
            if 1.0 in evs:
                base = evs[1.0]
                for sm in sigma_mults:
                    if sm != 1.0 and sm in evs and abs(evs[sm] - base) > 0.02:
                        city_changes[sm] += 1
                        overall_changes[sm] += 1
        
        overall_total += city_total
        
        print(f"  {city} ({city_total} events):")
        for sm in sorted(sigma_mults):
            if sm == 1.0: continue
            c = city_changes.get(sm, 0)
            print(f"    sigma x{sm}: {c}/{city_total} ({c/city_total*100:.1f}%)")
    
    # =============================================
    # 4. POOLED RESULTS
    # =============================================
    print("\n\n" + "=" * 60)
    print("4. POOLED RESULTS")
    print("=" * 60)
    
    if all_cal_rows:
        pooled_brier = mean((r["p_hit"] - r["actual_hit"])**2 for r in all_cal_rows)
        base_rate = mean(r["actual_hit"] for r in all_cal_rows)
        baseline = base_rate * (1 - base_rate)
        skill = 1 - pooled_brier / baseline if baseline > 0 else 0
        
        print(f"  Total rows: {len(all_cal_rows)}")
        print(f"  Pooled Brier: {pooled_brier:.4f} (baseline={baseline:.4f})")
        print(f"  Brier Skill Score: {skill:.3f}")
        print(f"  Mean P(hit): {mean(r['p_hit'] for r in all_cal_rows):.3f}")
        print(f"  Observed rate: {base_rate:.3f}")
    
    # =============================================
    # 5. FALSIFICATION
    # =============================================
    print("\n\n" + "=" * 60)
    print("5. FALSIFICATION")
    print("=" * 60)
    
    reliab_pass = sum(1 for c, r in city_reliability.items()
                      if r.get("calibrated_frac", 0) >= 0.6)
    print(f"  Criterion 1 (5+ cities calibrated): {reliab_pass}/{len(city_reliability)}")
    print(f"  Criterion 2 (5+ cities uniform PIT): {pit_pass}/{pit_pass+pit_fail}")
    
    if overall_total > 0:
        sens_20 = overall_changes.get(0.8, 0) + overall_changes.get(1.2, 0)
        sens_pct = sens_20 / max(overall_total * 2, 1) * 100
        print(f"  Criterion 3 (sigma±20% changes <15%): {sens_pct:.1f}%")
    
    # Save
    results = {"city_reliability": city_reliability, "pit_pass": pit_pass, "pit_fail": pit_fail,
               "sigma_sensitivity": dict(overall_changes)}
    with open(OUTPUT_DIR / "calibration_results.json", "w") as f:
        json.dump(results, f, indent=2, default=str)
    print(f"\nSaved to {OUTPUT_DIR / 'calibration_results.json'}")
    print("=== DONE ===")

if __name__ == "__main__":
    main()
