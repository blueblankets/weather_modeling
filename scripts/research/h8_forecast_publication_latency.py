"""
H8: Event-Time Forecast Publication Latency — Multi-City Full Analysis
Vectorized implementation with correct clock-time alignment.
"""
from pathlib import Path
import pandas as pd
import time
import numpy as np
import json

ROOT = Path("E:/Projects/kalshi_weather_agent_loops")
OUT_DIR = ROOT / "reports" / "research" / "h8_event_time_forecast_publication_latency"
OUT_DIR.mkdir(parents=True, exist_ok=True)
t0 = time.time()
RNG = np.random.default_rng(42)

# ICAO -> merged file stem
ICAO_MERGED = {
    "KATL": "KXHIGHTATL", "KBOS": "KXHIGHTBOS", "KDCA": "KXHIGHTDC",
    "KDEN": "KXHIGHDEN", "KHOU": "KXHIGHTHOU", "KLAX": "KXHIGHLAX",
    "KMIA": "KXHIGHMIA", "KNYC": "KXHIGHNYC", "KORD": "KXHIGHCHI",
    "KPHL": "KXHIGHPHIL", "KPHX": "KXHIGHTPHX", "KSEA": "KXHIGHTSEA",
    "KSFO": "KXHIGHTSFO",
}
CORE_CITIES = list(ICAO_MERGED.keys())

# === Load HRRR ===
print("Loading HRRR...", flush=True)
cs = pd.read_csv(ROOT / "data" / "intraday_weather_model_backfill" / "canonical_snapshots.csv",
    usecols=['model_key','station','model_init_time_utc','model_availability_time_utc',
             'target_date_utc','daily_max_temp_f_for_target_date'])
cs = cs[cs['model_key']=='hrrr_conus'].dropna(subset=['daily_max_temp_f_for_target_date'])
cs['init_time'] = pd.to_datetime(cs['model_init_time_utc'], utc=True)
cs['avail_time'] = pd.to_datetime(cs['model_availability_time_utc'], utc=True)
cs['target_date'] = pd.to_datetime(cs['target_date_utc']).dt.date
cs['avail_time'] = cs['avail_time'].fillna(cs['init_time'] + pd.Timedelta(hours=1, minutes=45))
print(f"  {len(cs)} HRRR rows ({time.time()-t0:.1f}s)", flush=True)

def analyze_city(icao: str) -> dict:
    """Run H8 analysis for one city."""
    start = time.time()
    
    # HRRR events for this city
    st = cs[cs['station']==icao].sort_values(["target_date","avail_time"]).copy()
    st["prev_daily_max"] = st.groupby("target_date")["daily_max_temp_f_for_target_date"].shift(1)
    st["prev_avail_time"] = st.groupby("target_date")["avail_time"].shift(1)
    st["daily_max_delta"] = st["daily_max_temp_f_for_target_date"] - st["prev_daily_max"]
    st["daily_max_abs_delta"] = st["daily_max_delta"].abs()
    events = st.dropna(subset=["prev_daily_max"]).reset_index(drop=True)
    
    if events.empty:
        return {"error": "no_events", "icao": icao}
    
    # Load merged data
    merged_file = ROOT / "data" / "processed" / "merged_1min" / f"{ICAO_MERGED[icao]}_merged.csv"
    if not merged_file.exists():
        return {"error": "no_merged_file", "icao": icao}
    
    mf = pd.read_csv(merged_file,
        usecols=['bracket_ticker','candle_ts_utc','yes_bid_open','yes_ask_open','midpoint','event_date'])
    mf['candle_ts'] = pd.to_datetime(mf['candle_ts_utc'], utc=True)
    mf['date_key'] = pd.to_datetime(mf['event_date']).dt.date
    mf = mf[(mf['yes_bid_open'] > 0) & (mf['yes_ask_open'] > 0)]
    
    # Build fast lookup
    bg_lookup = {}
    for (dk, bt), grp in mf.groupby(["date_key", "bracket_ticker"]):
        grp = grp.sort_values("candle_ts")
        bg_lookup[(dk, bt)] = {
            'ts': grp['candle_ts'].values.astype(np.int64),
            'mid': grp['midpoint'].values.astype(np.float64),
            'bid': grp['yes_bid_open'].values.astype(np.float64),
            'ask': grp['yes_ask_open'].values.astype(np.float64),
        }
    del mf
    
    # Find all unique date_keys for this city
    unique_dates = set(dk for dk, bt in bg_lookup)
    
    # Align events with bracket prices
    fifteen_m_ns = 15 * 60 * 1_000_000_000
    records = []
    
    for ev_idx in range(len(events)):
        ev = events.iloc[ev_idx]
        ev_date = ev['target_date']
        if ev_date not in unique_dates:
            continue
        
        ev_avail = ev['avail_time'].value  # nanoseconds
        
        matching = [(dk, bt) for (dk, bt) in bg_lookup if dk == ev_date]
        
        for dk, bt in matching:
            bg = bg_lookup[(dk, bt)]
            ts = bg['ts']
            
            pre_idx = (ts >= ev_avail - fifteen_m_ns) & (ts < ev_avail)
            post_idx = (ts >= ev_avail) & (ts <= ev_avail + fifteen_m_ns)
            
            n_pre = pre_idx.sum()
            n_post = post_idx.sum()
            
            if n_pre < 2 or n_post < 2:
                continue
            
            delta_mid = bg['mid'][post_idx].mean() - bg['mid'][pre_idx].mean()
            records.append({
                'daily_max_delta': ev['daily_max_delta'],
                'daily_max_abs_delta': ev['daily_max_abs_delta'],
                'delta_mid': delta_mid,
                'abs_delta_mid': abs(delta_mid),
                'pre_mid': bg['mid'][pre_idx].mean(),
                'post_mid': bg['mid'][post_idx].mean(),
                'pre_bid': bg['bid'][pre_idx].mean(),
                'post_bid': bg['bid'][post_idx].mean(),
                'pre_ask': bg['ask'][pre_idx].mean(),
                'post_ask': bg['ask'][post_idx].mean(),
                'first_post_bid': bg['bid'][post_idx][0],
                'first_post_ask': bg['ask'][post_idx][0],
            })
    
    if not records:
        return {"error": "no_aligned_records", "icao": icao}
    
    rdf = pd.DataFrame(records)
    
    # Compute metrics
    from scipy import stats as sp
    
    # C1
    t1, p1 = sp.ttest_1samp(rdf['delta_mid'].values, 0)
    
    # C2
    corr, cp = sp.pearsonr(rdf['daily_max_delta'].values, rdf['delta_mid'].values)
    
    # C3
    fsign = np.sign(rdf['daily_max_delta'].values)
    psign = np.sign(rdf['delta_mid'].values)
    nonzero = fsign != 0
    n_nz = int(nonzero.sum())
    if n_nz > 0:
        matches = (fsign[nonzero] == psign[nonzero])
        mr = matches.mean()
        n_m = int(matches.sum())
        bp = sp.binomtest(n_m, n=n_nz, p=0.5, alternative='greater')
    else:
        mr, n_m, n_nz, bp = 0, 0, 0, sp.binomtest(0, 1, p=0.5)
    
    # C4: Trade simulation
    pnls = []
    for _, row in rdf.iterrows():
        if row['daily_max_delta'] > 0:
            entry = row['first_post_ask']
            exit_ = row['post_mid']
        elif row['daily_max_delta'] < 0:
            entry = 1.0 - row['first_post_bid']
            exit_ = 1.0 - row['post_mid']
        else:
            continue
        if entry <= 0 or entry >= 1:
            continue
        g = exit_ - entry
        f = 0.007 if g > 0 else 0
        pnls.append(g - f)
    
    pnl_arr = np.array(pnls)
    total_pnl = pnl_arr.sum()
    mean_pnl = pnl_arr.mean() if len(pnl_arr) > 0 else 0
    wr = (pnl_arr > 0).mean() if len(pnl_arr) > 0 else 0
    
    if len(pnl_arr) >= 10:
        perm = np.array([RNG.choice([-1,1], size=len(pnl_arr)) * np.abs(pnl_arr) for _ in range(3000)])
        perm_sum = perm.sum(axis=1)
        perm_p = (perm_sum >= total_pnl).mean()
    else:
        perm_p = 1.0
    
    passes = 0
    
    c1_pass = "PASS" if p1 < 0.05 else "FAIL"
    if p1 < 0.05: passes += 1
    
    c2_pass = "PASS" if cp < 0.05 and abs(corr) > 0.05 else "FAIL"
    if cp < 0.05 and abs(corr) > 0.05: passes += 1
    
    c3_pass = "PASS" if bp.pvalue < 0.05 and mr > 0.52 else "FAIL"
    if bp.pvalue < 0.05 and mr > 0.52: passes += 1
    
    c4_pass = "PASS" if total_pnl > 0 and perm_p < 0.05 else "FAIL"
    if total_pnl > 0 and perm_p < 0.05: passes += 1
    
    elapsed = time.time() - start
    print(f"  {icao}: {len(events)} events, {len(records)} pairs, "
          f"PnL=${total_pnl:+.2f}, match={mr:.3f} "
          f"C1={c1_pass} C2={c2_pass} C3={c3_pass} C4={c4_pass} "
          f"({elapsed:.1f}s)", flush=True)
    
    return {
        "icao": icao,
        "n_hrrr_events": int(len(events)),
        "n_bracket_pairs": int(len(records)),
        "n_trades": int(len(pnl_arr)),
        "C1_delta_mid_mean": float(rdf['delta_mid'].mean()),
        "C1_abs_delta_mid_mean": float(rdf['abs_delta_mid'].mean()),
        "C1_t_stat": float(t1),
        "C1_p_value": float(p1),
        "C1_pass": c1_pass,
        "C2_corr": float(corr),
        "C2_p_value": float(cp),
        "C2_pass": c2_pass,
        "C3_match_rate": float(mr),
        "C3_n_matches": int(n_m),
        "C3_n_nonzero": int(n_nz),
        "C3_binom_p": float(bp.pvalue),
        "C3_pass": c3_pass,
        "C4_total_pnl": float(total_pnl),
        "C4_mean_pnl": float(mean_pnl),
        "C4_win_rate": float(wr),
        "C4_perm_p": float(perm_p),
        "C4_pass": c4_pass,
        "n_pass": passes,
        "elapsed_s": round(elapsed, 1),
    }

# Run all cities
print(f"\nRunning all {len(CORE_CITIES)} core cities...\n", flush=True)
results = {}
for icao in CORE_CITIES:
    results[icao] = analyze_city(icao)

# Summary
print(f"\n{'='*70}")
print(f"H8 SUMMARY — All Cities")
print(f"{'='*70}")
print(f"{'City':8s} {'Events':>7s} {'Pairs':>7s} {'C1':>4s} {'C2':>4s} {'C3':>4s} {'C4':>4s} {'Pass':>5s} {'PnL':>10s} {'Match':>6s} {'Corr':>6s}")
print("-" * 65)

passing_cities = 0
total_pnl = 0
for icao in CORE_CITIES:
    r = results[icao]
    if "error" in r:
        print(f"{icao:8s} ERROR: {r.get('error','?')}")
        continue
    total_pnl += r['C4_total_pnl']
    if r['n_pass'] >= 3:
        passing_cities += 1
    print(f"{icao:8s} {r['n_hrrr_events']:>7d} {r['n_bracket_pairs']:>7d} "
          f"{r['C1_pass']:>4s} {r['C2_pass']:>4s} {r['C3_pass']:>4s} {r['C4_pass']:>4s} "
          f"{r['n_pass']:>3d}/4 {r['C4_total_pnl']:>+10.2f} {r['C3_match_rate']:>6.3f} {r['C2_corr']:>6.3f}")

print("-" * 65)
print(f"{'TOTAL':8s} {'':>7s} {'':>7s} {'':>4s} {'':>4s} {'':>4s} {'':>4s} {passing_cities:>3d}/{len(CORE_CITIES)} {total_pnl:>+10.2f}")

summary = {
    "mode": "New Direction",
    "hypothesis": "H8: Event-Time Forecast Publication Latency",
    "n_cities": len(CORE_CITIES),
    "n_passing": passing_cities,
    "total_pnl_all_cities": total_pnl,
    "overall": "PASS" if passing_cities >= 10 and total_pnl > 0 else "FAIL",
    "results": results,
}

with open(OUT_DIR / "h8_results_summary.json", "w") as f:
    json.dump(summary, f, indent=2, default=str, sort_keys=True)

print(f"\nTotal time: {time.time()-t0:.1f}s")
print(f"Results saved to {OUT_DIR / 'h8_results_summary.json'}")
