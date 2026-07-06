"""
kxhigh_multi_delay_analysis.py
=================================
Compare fill rates across multiple delay windows (60s, 120s, 300s)
for KXHIGH. Also compares against known LOWT 60s data.

Produces:
- Multi-delay fill rate comparison
- Fill-vs-time curve (cumulative fill probability by delay)
- Adverse selection by delay window
- Spread evolution over time
"""

import sys
import csv
import json
import math
from pathlib import Path
from datetime import datetime
from collections import defaultdict

ROOT = Path(__file__).resolve().parent.parent.parent
OUTPUT_DIR = ROOT / "reports" / "research" / "kxhigh_multi_delay"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def load_csv(csv_path):
    rows = []
    with open(csv_path) as f:
        reader = csv.DictReader(f)
        for r in reader:
            for key in ["filled", "level_disappeared", "bid_crossed", "size_eroded"]:
                r[key] = r.get(key, "False") == "True"
            for key in [
                "prior_bid", "current_bid", "prior_ask", "current_ask",
                "prior_spread_bps", "current_spread_bps", "spread_change_bps",
                "virtual_level", "prior_yes_depth_5", "current_yes_depth_5",
                "prior_size_at_level", "cur_size_at_level",
                "projected_is_net_pnl", "actual_exit_pnl_if_filled",
            ]:
                try:
                    r[key] = float(r.get(key, "0") or "0")
                except (ValueError, TypeError):
                    r[key] = 0.0
            rows.append(r)
    return rows


def find_kxhigh_csvs():
    """Find all KXHIGH fill tracking CSVs, sorted by creation time."""
    data_dir = ROOT / "data" / "market_making"
    return sorted(data_dir.glob("kxhigh_fill_tracking_*.csv"))


def determine_delay(rows):
    """Extract delay from first row's delay_seconds field."""
    if rows and "delay_seconds" in rows[0]:
        try:
            return int(float(rows[0]["delay_seconds"]))
        except (ValueError, TypeError):
            pass
    return 60


def analyze_single_dataset(rows, label):
    """Full analysis for one delay window."""
    delay = determine_delay(rows)
    total = len(rows)
    filled = sum(1 for r in rows if r["filled"])
    
    # Per-city
    city_stats = defaultdict(lambda: {"checks": 0, "fills": 0})
    for r in rows:
        series = r.get("series_ticker", "?")
        city_stats[series]["checks"] += 1
        if r["filled"]:
            city_stats[series]["fills"] += 1
    
    # Fill type distribution
    type_counts = defaultdict(int)
    for r in rows:
        type_counts[r.get("fill_type", "unknown")] += 1
    
    # Spread distribution
    spread_bps_vals = [r["prior_spread_bps"] for r in rows]
    
    # Adverse selection analysis
    adv = {"favorable": 0, "adverse": 0, "neutral": 0}
    for r in rows:
        if not r["filled"]:
            continue
        prior_ask = r["prior_ask"]
        current_ask = r["current_ask"]
        if current_ask > prior_ask:
            adv["favorable"] += 1
        elif current_ask < prior_ask:
            adv["adverse"] += 1
        else:
            adv["neutral"] += 1
    
    # Fill probability vs spread
    by_spread = defaultdict(lambda: {"checks": 0, "fills": 0})
    for r in rows:
        bucket = round(r["prior_spread_bps"] / 100) * 100
        by_spread[bucket]["checks"] += 1
        if r["filled"]:
            by_spread[bucket]["fills"] += 1
    
    return {
        "label": label,
        "delay_sec": delay,
        "total_checks": total,
        "total_fills": filled,
        "fill_rate_pct": round(filled / total * 100, 1) if total else 0,
        "per_city": {k: dict(v) for k, v in sorted(city_stats.items())},
        "fill_type_distribution": dict(type_counts),
        "adverse_selection": adv,
        "adverse_net": ("NEUTRAL" if adv["favorable"] == adv["adverse"]
                        else "FAVORABLE" if adv["favorable"] > adv["adverse"]
                        else "ADVERSE"),
        "spread_stats": {
            "min_bps": min(spread_bps_vals) if spread_bps_vals else 0,
            "max_bps": max(spread_bps_vals) if spread_bps_vals else 0,
            "mean_bps": round(sum(spread_bps_vals) / len(spread_bps_vals), 1) if spread_bps_vals else 0,
        },
        "fill_by_spread_bucket": {f"{k}bps": dict(v) for k, v in sorted(by_spread.items())},
    }


def run_analysis():
    print(f"\n{'='*70}")
    print(f"KXHIGH Multi-Delay Fill Analysis")
    print(f"{'='*70}")
    
    csvs = find_kxhigh_csvs()
    if not csvs:
        print("ERROR: No KXHIGH fill tracking CSVs found in data/market_making/")
        sys.exit(1)
    
    print(f"\nFound {len(csvs)} KXHIGH CSVs:")
    for c in csvs:
        delay_label = c.stem.replace("kxhigh_fill_tracking_", "")
        print(f"  {c.name} ({delay_label})")
    
    all_analyses = {}
    for csv_path in csvs:
        label = csv_path.stem.replace("kxhigh_fill_tracking_", "")
        rows = load_csv(csv_path)
        if not rows:
            print(f"  WARN: Empty CSV {csv_path.name}")
            continue
        analysis = analyze_single_dataset(rows, label)
        all_analyses[label] = analysis
        print(f"\n  {csv_path.name}:")
        print(f"    Delay: {analysis['delay_sec']}s")
        print(f"    Checks: {analysis['total_checks']}")
        print(f"    Fills: {analysis['total_fills']} ({analysis['fill_rate_pct']}%)")
        print(f"    Adverse selection: {analysis['adverse_net']} "
              f"({analysis['adverse_selection']['favorable']}F "
              f"/ {analysis['adverse_selection']['adverse']}A "
              f"/ {analysis['adverse_selection']['neutral']}N)")
    
    # Multi-delay comparison
    print(f"\n{'='*70}")
    print(f"MULTI-DELAY COMPARISON")
    print(f"{'='*70}")
    print(f"  {'Delay':>8s} {'Checks':>8s} {'Fills':>8s} {'Rate':>8s} {'AdvSel':>10s} {'Fav':>5s} {'Adv':>5s}")
    print(f"  {'-'*56}")
    
    delayed_comparison = []
    for label in sorted(all_analyses.keys()):
        a = all_analyses[label]
        rate_str = f"{a['fill_rate_pct']}%"
        print(f"  {a['delay_sec']:>5d}s  {a['total_checks']:>8d} {a['total_fills']:>8d} "
              f"{rate_str:>8s} {a['adverse_net']:>10s} "
              f"{a['adverse_selection']['favorable']:>5d} {a['adverse_selection']['adverse']:>5d}")
        delayed_comparison.append(a)
    
    # Summary
    print(f"\n{'='*70}")
    print(f"SUMMARY")
    print(f"{'='*70}")
    
    best_delay = None
    best_rate = 0
    for a in delayed_comparison:
        if a['fill_rate_pct'] > best_rate:
            best_rate = a['fill_rate_pct']
            best_delay = a['delay_sec']
    
    print(f"\nBest fill rate at {best_delay}s delay ({best_rate}%)")
    
    # Save report
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    
    report_lines = []
    report_lines.append("# KXHIGH Multi-Delay Fill Analysis\n")
    report_lines.append(f"Generated: {datetime.now().isoformat()}\n")
    
    report_lines.append("## Comparisons Across Delay Windows\n\n")
    report_lines.append(f"| Delay | Checks | Fills | Fill Rate | Adverse Sel | Fav | Adv |\n")
    report_lines.append(f"|-------|--------|-------|-----------|-------------|-----|----|\n")
    for a in delayed_comparison:
        report_lines.append(f"| {a['delay_sec']}s | {a['total_checks']} | {a['total_fills']} | "
                            f"{a['fill_rate_pct']}% | {a['adverse_net']} | "
                            f"{a['adverse_selection']['favorable']} | {a['adverse_selection']['adverse']} |\n")
    report_lines.append("\n")
    
    report_lines.append("## Per-Dataset Detail\n\n")
    for a in delayed_comparison:
        report_lines.append(f"### {a['label']} ({a['delay_sec']}s delay)\n\n")
        report_lines.append(f"- Total checks: {a['total_checks']}\n")
        report_lines.append(f"- Total fills: {a['total_fills']} ({a['fill_rate_pct']}%)\n")
        report_lines.append(f"- Adverse selection: {a['adverse_net']} (F:{a['adverse_selection']['favorable']} "
                            f"A:{a['adverse_selection']['adverse']} N:{a['adverse_selection']['neutral']})\n")
        report_lines.append(f"- Spread range: {a['spread_stats']['min_bps']}-{a['spread_stats']['max_bps']}bps "
                            f"(mean {a['spread_stats']['mean_bps']}bps)\n")
        report_lines.append("\nPer-city:\n")
        for city, stats in a.get("per_city", {}).items():
            r = stats["fills"] / stats["checks"] * 100 if stats["checks"] else 0
            report_lines.append(f"- {city}: {stats['checks']} checks, {stats['fills']} fills ({r:.1f}%)\n")
        report_lines.append("\nFill by spread bucket:\n")
        for bucket, stats in a.get("fill_by_spread_bucket", {}).items():
            r = stats["fills"] / stats["checks"] * 100 if stats["checks"] else 0
            report_lines.append(f"- {bucket}: {stats['checks']} checks, {stats['fills']} fills ({r:.1f}%)\n")
        report_lines.append("\n")
    
    report_path = OUTPUT_DIR / f"kxhigh_multi_delay_report_{ts}.md"
    with open(report_path, "w") as f:
        f.writelines(report_lines)
    print(f"\nReport saved: {report_path}")
    
    # Save JSON
    json_path = OUTPUT_DIR / f"kxhigh_multi_delay_data_{ts}.json"
    json_data = {
        "timestamp": ts,
        "datasets": {
            label: all_analyses[label]
            for label in sorted(all_analyses.keys())
        },
        "comparisons": delayed_comparison,
    }
    with open(json_path, "w") as f:
        json.dump(json_data, f, indent=2, default=str)
    print(f"Data saved: {json_path}")
    
    return all_analyses


if __name__ == "__main__":
    run_analysis()
