import csv
from pathlib import Path

root = Path("E:/Projects/kalshi_weather_agent_loops")

# Read current gate results
gate_file = root / "strategies" / "weather_modeling" / "section_c_gate_results.csv"
market_mae = {}
with open(gate_file, "r") as f:
    reader = csv.DictReader(f)
    for row in reader:
        market_mae[row["station"]] = float(row["market_mae_f"])

# Read HRRR ensemble results
results_file = root / "reports" / "research" / "hrrr_ensemble_integration" / "ensemble_results.csv"
hrrr_results = {}
with open(results_file, "r") as f:
    reader = csv.DictReader(f)
    for row in reader:
        hrrr_results[row["station"]] = {
            "baseline_mae": float(row["baseline_mae"]),
            "hrrr_mae": float(row["hrrr_mae"]),
            "gfs_hrrr_mae": float(row["gfs_hrrr_mae"]),
            "improvement": float(row["mae_improvement"]),
        }

print("Section C Gate Comparison: HRRR-Enhanced Ensemble vs Market MAE")
print("=" * 95)
print(f"{'City':<18} {'Market MAE':>11} {'4M-Ridge':>10} {'5M+HRRR':>10} {'GFS+HRRR':>10} {'Advantage':>10} {'Gate(HRRR)':>12}")
print("=" * 95)

new_gate = {}
for station in sorted(market_mae.keys()):
    mm = market_mae[station]
    r = hrrr_results.get(station, {})
    bm = r.get("baseline_mae", 0)
    hm = r.get("hrrr_mae", 0)
    gh = r.get("gfs_hrrr_mae", 0)
    advantage = mm - hm
    passes = advantage > 0
    new_gate[station] = {"passes": passes, "advantage": advantage}
    gate_str = f"PASS ✓" if passes else f"FAIL (gap={-advantage:.3f}F)"
    print(f"{station:<18} {mm:>10.3f}F {bm:>10.3f}F {hm:>10.3f}F {gh:>10.3f}F {advantage:>+9.3f}F {gate_str}")

print("=" * 95)

pass_count = sum(1 for v in new_gate.values() if v["passes"])
fail_count = sum(1 for v in new_gate.values() if not v["passes"])
print(f"\nHRRR-enhanced gate: {pass_count} PASS, {fail_count} FAIL (out of {len(new_gate)})")
print(f"Current gate (from section_c_gate_results.csv): 10 PASS, 3 FAIL")

# Which new cities pass?
current_pass = ["KLAX", "KMIA", "KATL", "KBOS", "KHOU", "KNYC", "KDCA", "KSFO", "KPHX", "KSEA"]
new_pass = [s for s in sorted(new_gate.keys()) if new_gate[s]["passes"] and s not in current_pass]
regressed = [s for s in sorted(new_gate.keys()) if not new_gate[s]["passes"] and s in current_pass]

print(f"\nNew cities passing with HRRR: {new_pass}")
for s in new_pass:
    print(f"  {s}: advantage = {new_gate[s]['advantage']:.3f}F")

if regressed:
    print(f"Previously passing cities that now FAIL: {regressed}")
    for s in regressed:
        print(f"  {s}: lost advantage, gap = {-new_gate[s]['advantage']:.3f}F")

# Save gate comparison
output = root / "reports" / "research" / "hrrr_ensemble_integration" / "gate_comparison.csv"
with open(output, "w", newline="") as f:
    writer = csv.writer(f)
    writer.writerow(["station", "city", "market_mae_f", "baseline_4model_mae_f", "hrrr_5model_mae_f", "gfs_hrrr_mae_f", "hrrr_advantage_vs_market", "gate_pass"])
    city_names = {
        "KLAX": "Los Angeles", "KNYC": "New York", "KMIA": "Miami", "KDEN": "Denver",
        "KPHL": "Philadelphia", "KHOU": "Houston", "KATL": "Atlanta", "KSEA": "Seattle",
        "KPHX": "Phoenix", "KBOS": "Boston", "KDCA": "Washington DC", "KSFO": "San Francisco",
        "KORD": "Chicago"
    }
    for station in sorted(market_mae.keys()):
        mm = market_mae[station]
        r = hrrr_results.get(station, {})
        hm = r.get("hrrr_mae", 0)
        bm = r.get("baseline_mae", 0)
        gh = r.get("gfs_hrrr_mae", 0)
        advantage = mm - hm
        passes = "TRUE" if advantage > 0 else "FALSE"
        writer.writerow([station, city_names.get(station, ""), round(mm, 4), round(bm, 4), round(hm, 4), round(gh, 4), round(advantage, 4), passes])

print(f"\nGate comparison saved to {output}")
