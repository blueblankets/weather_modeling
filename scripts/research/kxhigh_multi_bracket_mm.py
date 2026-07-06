"""
kxhigh_multi_bracket_mm.py
============================
YES-side vs NO-side simultaneous quoting analysis for KXHIGH.

When a bracket's midpoint is near 0.50, we can quote both sides:
  - Bid on YES side (buy YES at bid inside spread)
  - Bid on NO side (buy NO at bid inside spread = sell YES at ask)

This gives us ~100bps of spread to capture on both sides. Analyze
the frequency, viability, and PnL of dual-side quoting.

Usage:
  python scripts/research/kxhigh_multi_bracket_mm.py [--data <csv_path>]
"""

import sys
import csv
import json
from pathlib import Path
from datetime import datetime
from collections import defaultdict

ROOT = Path(__file__).resolve().parent.parent.parent
OUTPUT_DIR = ROOT / "reports" / "research" / "kxhigh_multi_bracket_mm"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

TICK_SIZE = 0.01


def load_orderbook_snapshots(csv_path=None):
    """Load orderbook snapshots CSV."""
    if csv_path is None:
        data_dir = ROOT / "data" / "market_making"
        candidates = sorted(data_dir.glob("orderbook_snapshots.csv"))
        if not candidates:
            print("ERROR: No orderbook_snapshots.csv found")
            sys.exit(1)
        csv_path = candidates[-1]
    
    rows = []
    with open(csv_path) as f:
        reader = csv.DictReader(f)
        for r in reader:
            for key in ["midpoint", "spread_bps", "yes_bid", "yes_ask",
                        "yes_bid_size_top", "yes_bid_size_top5",
                        "maker_net_cents", "taker_net_cents"]:
                try:
                    r[key] = float(r.get(key, "0") or "0")
                except (ValueError, TypeError):
                    r[key] = 0.0
            for key in ["maker_viable"]:
                r[key] = r.get(key, "False") == "True"
            rows.append(r)
    return rows


def analyze_dual_side_quoting(rows):
    """
    For each bracket, check whether we can quote both YES and NO sides:
    
    YES bid (maker entry) = best YES bid + 1 tick
    NO bid (maker entry)  = best NO bid + 1 tick
    
    To dual-side quote, need:
    1. Has inside room on both sides (bid+1tick < ask-1tick for both YES and NO)
    2. The two virtual levels don't overlap
    
    Since YES ask = 1 - NO bid, quoting NO bid is equivalent to selling YES.
    If we can enter both: buy YES at bid_inside + buy NO at (1-ask_inside) 
    we capture the spread on both sides.
    """
    results = {
        "total_brackets": len(rows),
        "kxhigh_only": [],
        "kxhigh_dual_viable": [],
    }
    
    kxhigh_brackets = [r for r in rows if "KXHIGH" in r.get("ticker", r.get("bracket_ticker", ""))]
    results["total_kxhigh"] = len(kxhigh_brackets)
    
    midpoints = []
    spreads_bps = []
    near_50 = []  # brackets with midpoint near 0.50
    
    for r in kxhigh_brackets:
        ticker = r.get("ticker", r.get("bracket_ticker", ""))
        midpoint = r.get("midpoint", 0)
        spread_bps = r.get("spread_bps", 0)
        yes_bid = r.get("yes_bid", 0)
        yes_ask = r.get("yes_ask", 0)
        maker_viable = r.get("maker_viable", False)
        depth_5 = r.get("yes_bid_size_top5", 0)
        
        midpoints.append(midpoint)
        spreads_bps.append(spread_bps)
        
        # NO bid = 1 - yes_ask
        no_bid = round(1.0 - yes_ask, 4)
        
        # YES entry = bid + 1 tick, YES exit = ask - 1 tick
        yes_entry = round(yes_bid + TICK_SIZE, 4)
        yes_exit = round(yes_ask - TICK_SIZE, 4)
        has_yes_room = yes_entry < yes_exit
        
        # NO entry = no_bid + 1 tick (buy NO below market)
        # NO exit = (1 - (bid + 1 tick)) ... effectively sell YES at bid+1tick
        no_entry = round(no_bid + TICK_SIZE, 4)
        no_exit = round((1.0 - (yes_bid + TICK_SIZE)), 4)
        has_no_room = no_entry < no_exit
        
        # Dual-side: quote both YES and NO
        dual_viable = has_yes_room and has_no_room
        
        # Near midpoint 0.50 (both sides roughly even)
        near_mid = abs(midpoint - 0.50) < 0.15
        
        # Inside-spread capture
        yes_is_spread = round((yes_exit - yes_entry) * 100, 2)  # in cents
        no_is_spread = round((no_exit - no_entry) * 100, 2)
        total_dual_spread = round(yes_is_spread + no_is_spread, 2)
        
        bracket_data = {
            "ticker": ticker,
            "midpoint": midpoint,
            "spread_bps": spread_bps,
            "yes_bid": yes_bid,
            "yes_ask": yes_ask,
            "no_bid": no_bid,
            "yes_entry": yes_entry,
            "yes_exit": yes_exit,
            "has_yes_room": has_yes_room,
            "no_entry": no_entry,
            "no_exit": no_exit,
            "has_no_room": has_no_room,
            "dual_viable": dual_viable,
            "near_mid_50": near_mid,
            "yes_is_spread_cents": yes_is_spread,
            "no_is_spread_cents": no_is_spread,
            "dual_spread_cents": total_dual_spread,
            "depth_5ticks": depth_5,
            "maker_viable": maker_viable,
        }
        
        results["kxhigh_only"].append(bracket_data)
        if dual_viable:
            results["kxhigh_dual_viable"].append(bracket_data)
        if near_mid:
            near_50.append(bracket_data)
    
    # Aggregate stats
    n_dual = len(results["kxhigh_dual_viable"])
    n_total = len(kxhigh_brackets)
    
    if n_dual > 0:
        dual_spreads = [b["dual_spread_cents"] for b in results["kxhigh_dual_viable"]]
        results["summary"] = {
            "total_kxhigh_brackets": n_total,
            "dual_viable_count": n_dual,
            "dual_viable_pct": round(n_dual / n_total * 100, 1) if n_total else 0,
            "n_near_mid_50": len(near_50),
            "avg_dual_spread_cents": round(sum(dual_spreads) / len(dual_spreads), 2) if dual_spreads else 0,
            "max_dual_spread_cents": max(dual_spreads) if dual_spreads else 0,
            "min_dual_spread_cents": min(dual_spreads) if dual_spreads else 0,
            "avg_midpoint": round(sum(midpoints) / len(midpoints), 3) if midpoints else 0,
        }
    else:
        results["summary"] = {
            "total_kxhigh_brackets": n_total,
            "dual_viable_count": 0,
            "dual_viable_pct": 0,
            "n_near_mid_50": len(near_50),
            "avg_dual_spread_cents": 0,
            "max_dual_spread_cents": 0,
            "min_dual_spread_cents": 0,
            "avg_midpoint": round(sum(midpoints) / len(midpoints), 3) if midpoints else 0,
        }
    
    # Sort by dual spread
    results["kxhigh_only"].sort(key=lambda b: b["dual_spread_cents"], reverse=True)
    results["kxhigh_dual_viable"].sort(key=lambda b: b["dual_spread_cents"], reverse=True)
    
    return results


def main():
    import argparse
    
    parser = argparse.ArgumentParser(
        description="KXHIGH YES/NO multi-bracket market making analysis"
    )
    parser.add_argument("--data", type=str, default=None,
                        help="Path to orderbook snapshots CSV")
    args = parser.parse_args()
    
    rows = load_orderbook_snapshots(args.data)
    print(f"\nLoaded {len(rows)} orderbook snapshots")
    
    results = analyze_dual_side_quoting(rows)
    
    s = results["summary"]
    print(f"\n{'='*70}")
    print(f"KXHIGH Dual-Side (YES+NO) Quoting Analysis")
    print(f"{'='*70}")
    print(f"\nTotal KXHIGH brackets: {s['total_kxhigh_brackets']}")
    print(f"Midpoint near 0.50: {s['n_near_mid_50']} brackets")
    print(f"Avg midpoint: {s['avg_midpoint']:.3f}")
    print(f"\nDual-side viable (YES+NO room): {s['dual_viable_count']}/{s['total_kxhigh_brackets']} "
          f"({s['dual_viable_pct']}%)")
    print(f"Avg dual inside-spread capture: {s['avg_dual_spread_cents']} cents")
    
    if results["kxhigh_dual_viable"]:
        print(f"\nDual-viable brackets (sorted by total spread capture):")
        print(f"  {'Ticker':35s} {'Mid':>5s} {'Sprd':>5s} {'YESroom':>8s} {'NOroom':>8s} "
              f"{'YES$':>6s} {'NO$':>6s} {'Dual$':>6s} {'Depth':>6s}")
        print(f"  {'-'*85}")
        for b in results["kxhigh_dual_viable"]:
            yes_room = "YES" if b["has_yes_room"] else "NO"
            no_room = "YES" if b["has_no_room"] else "NO"
            print(f"  {b['ticker']:35s} {b['midpoint']:>5.3f} {b['spread_bps']:>4.0f} "
                  f"{yes_room:>8s} {no_room:>8s} "
                  f"${b['yes_is_spread_cents']:>5.2f} ${b['no_is_spread_cents']:>5.2f} "
                  f"${b['dual_spread_cents']:>5.2f} {b['depth_5ticks']:>5.0f}")
    
    if not results["kxhigh_dual_viable"]:
        print(f"\n⚠️ NO dual-viable brackets found.")
        print(f"  Analyzing why...")
        yes_room_count = sum(1 for b in results["kxhigh_only"] if b["has_yes_room"])
        no_room_count = sum(1 for b in results["kxhigh_only"] if b["has_no_room"])
        print(f"  Brackets with YES room: {yes_room_count}/{len(results['kxhigh_only'])}")
        print(f"  Brackets with NO room: {no_room_count}/{len(results['kxhigh_only'])}")
        
        # Show the first few brackets with their room status
        print(f"\n  Sample brackets:")
        for b in results["kxhigh_only"][:5]:
            print(f"  {b['ticker']:35s} mid={b['midpoint']:.3f} sprd={b['spread_bps']:.0f} "
                  f"y_entry={b['yes_entry']:.3f} y_exit={b['yes_exit']:.3f} "
                  f"yes_rm={'✓' if b['has_yes_room'] else '✗'} "
                  f"n_entry={b['no_entry']:.3f} n_exit={b['no_exit']:.3f} "
                  f"no_rm={'✓' if b['has_no_room'] else '✗'}")
    
    # Save report
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    report_path = OUTPUT_DIR / f"kxhigh_multi_bracket_mm_report_{ts}.md"
    json_path = OUTPUT_DIR / f"kxhigh_multi_bracket_mm_data_{ts}.json"
    
    report_lines = []
    report_lines.append("# KXHIGH Dual-Side (YES+NO) Quoting Analysis\n\n")
    report_lines.append(f"Generated: {datetime.now().isoformat()}\n\n")
    report_lines.append(f"Total KXHIGH brackets: {s['total_kxhigh_brackets']}\n")
    report_lines.append(f"Brackets near midpoint 0.50: {s['n_near_mid_50']}\n")
    report_lines.append(f"Average midpoint: {s['avg_midpoint']:.3f}\n\n")
    report_lines.append(f"## Dual-Side Quoting\n\n")
    report_lines.append(f"Dual-side viable: {s['dual_viable_count']}/{s['total_kxhigh_brackets']} "
                        f"({s['dual_viable_pct']}%)\n")
    report_lines.append(f"Average dual inside-spread capture: {s['avg_dual_spread_cents']} cents\n\n")
    
    if results["kxhigh_dual_viable"]:
        report_lines.append("### Top 10 Dual-Viable Brackets\n\n")
        report_lines.append("| Ticker | Mid | Spread | YES room | NO room | YES$ | NO$ | Dual$ | Depth |\n")
        report_lines.append("|--------|-----|--------|----------|---------|------|-----|-------|-------|\n")
        for b in results["kxhigh_dual_viable"][:10]:
            report_lines.append(f"| {b['ticker']} | {b['midpoint']:.3f} | {b['spread_bps']:.0f}bps | "
                                f"{'✓' if b['has_yes_room'] else '✗'} | "
                                f"{'✓' if b['has_no_room'] else '✗'} | "
                                f"${b['yes_is_spread_cents']:.2f} | ${b['no_is_spread_cents']:.2f} | "
                                f"${b['dual_spread_cents']:.2f} | {b['depth_5ticks']:.0f} |\n")
        report_lines.append("\n")
    
    report_lines.append("## Key Insight\n\n")
    if s['dual_viable_count'] > 0:
        report_lines.append(f"- {s['dual_viable_pct']}% of KXHIGH brackets support dual-side quoting\n")
        report_lines.append(f"- Average dual spread: {s['avg_dual_spread_cents']} cents (vs ~{s['avg_dual_spread_cents']/2:.1f} cents single-side)\n")
        report_lines.append(f"- Dual-side MM roughly doubles the spread capture vs single-side\n")
    else:
        report_lines.append("- No KXHIGH brackets currently support dual-side quoting\n")
        report_lines.append(f"- This is because the 100bps spread barrier means bid+1tick == ask-1tick on most brackets\n")
        report_lines.append(f"- Only quotes with >100bps spread have room on one side\n")
        report_lines.append(f"- For dual-side quoting to work, we need spreads >200bps\n")
    
    report_path = OUTPUT_DIR / f"kxhigh_multi_bracket_mm_report_{ts}.md"
    with open(report_path, "w") as f:
        f.writelines(report_lines)
    print(f"\nReport saved: {report_path}")
    
    with open(json_path, "w") as f:
        json.dump(results, f, indent=2, default=str)
    print(f"Data saved: {json_path}")


if __name__ == "__main__":
    main()
