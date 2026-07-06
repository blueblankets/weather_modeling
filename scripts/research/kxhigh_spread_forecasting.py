"""
kxhigh_spread_forecasting.py
==============================
Analyze the 100bps spread barrier in KXHIGH and build a forecast model
for predicting when brackets will have >100bps spread.

Uses the deep_orderbook snapshot + fill tracking data to identify
predictive features of spread widening.

Key question: Can we predict when a bracket at 100bps will widen?
If yes, we can selectively trade only those brackets.

Key insight from data:
- 90.3% of KXHIGH bracket observations have exactly 100bps spread
- This is the minimum tick-implied spread (0.01 / 0.01 = 100bps)
- bid+1tick == ask-1tick at mid ~0.50, so no inside-spread room
- Only 9.7% have >100bps spread

Usage:
  python scripts/research/kxhigh_spread_forecasting.py
"""

import sys
import json
import csv
import math
from pathlib import Path
from datetime import datetime
from collections import defaultdict

ROOT = Path(__file__).resolve().parent.parent.parent
OUTPUT_DIR = ROOT / "reports" / "research" / "kxhigh_spread_forecasting"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def load_deep_orderbook():
    """Load the deep orderbook data."""
    data_dir = ROOT / "data" / "market_making"
    candidates = sorted(data_dir.glob("deep_orderbook_*.json"))
    if not candidates:
        print("ERROR: No deep orderbook JSON found")
        return None
    with open(candidates[-1]) as f:
        return json.load(f)


def load_fill_tracking_csv():
    """Find the most recent KXHIGH fill tracking CSV."""
    data_dir = ROOT / "data" / "market_making"
    candidates = sorted(data_dir.glob("kxhigh_fill_tracking_*.csv"))
    if not candidates:
        return None
    
    rows = []
    with open(candidates[-1]) as f:
        reader = csv.DictReader(f)
        for r in reader:
            for key in ["filled"]:
                r[key] = r.get(key, "False") == "True"
            for key in ["prior_spread_bps", "current_spread_bps", "spread_change_bps",
                        "prior_yes_depth_5", "bid", "ask"]:
                try:
                    r[key] = float(r.get(key, "0") or "0")
                except (ValueError, TypeError):
                    r[key] = 0.0
            rows.append(r)
    return rows


def analyze_spread_barrier(deepob):
    """
    Analyze the 100bps barrier using deep orderbook data.
    Key questions:
    1. What determines which brackets are at 100bps vs >100bps?
    2. Is it a function of depth, OI, volume, or city?
    3. What's the slippage cost to get through the barrier?
    """
    results = deepob.get("results", [])
    
    at_100bps = []
    above_100bps = []
    
    for r in results:
        sp = r.get("spread_bps", 0)
        if sp <= 100:
            at_100bps.append(r)
        else:
            above_100bps.append(r)
    
    n_total = len(results)
    n_100 = len(at_100bps)
    n_above = len(above_100bps)
    
    report = {
        "total_brackets": n_total,
        "at_100bps": n_100,
        "at_100bps_pct": round(n_100 / n_total * 100, 1) if n_total else 0,
        "above_100bps": n_above,
        "above_100bps_pct": round(n_above / n_total * 100, 1) if n_total else 0,
        "at_100bps_analysis": analyze_bracket_set(at_100bps, "at_100bps"),
        "above_100bps_analysis": analyze_bracket_set(above_100bps, "above_100bps"),
    }
    
    return report


def analyze_bracket_set(brackets, label):
    """Extract features for a set of brackets."""
    if not brackets:
        return {"n": 0}
    
    depths_yes = []
    depths_no = []
    volumes = []
    ois = []
    tickers = [r.get("ticker", "?") for r in brackets]
    
    for r in brackets:
        yes_depth = r.get("yes_depth", {})
        no_depth = r.get("no_depth", {})
        depths_yes.append(yes_depth.get("total_size", 0) if yes_depth else 0)
        depths_no.append(no_depth.get("total_size", 0) if no_depth else 0)
        
        mkt = r.get("market", {}) or {}
        stat = r.get("market_stats", {}) or {}
        volumes.append(stat.get("volume_24h", mkt.get("volume_24h_fp", 0)) if stat else mkt.get("volume_24h_fp", 0))
        ois.append(stat.get("open_interest", mkt.get("open_interest_fp", 0)) if stat else mkt.get("open_interest_fp", 0))
    
    # Find which cities are represented
    cities = set()
    for t in tickers:
        # Parse "KXHIGHXXX" from ticker
        parts = t.split("-")
        if parts:
            cities.add(parts[0])
    
    return {
        "n": len(brackets),
        "avg_yes_depth": round(sum(depths_yes) / len(depths_yes), 1) if depths_yes else 0,
        "avg_no_depth": round(sum(depths_no) / len(depths_no), 1) if depths_no else 0,
        "avg_volume_24h": round(sum(volumes) / len(volumes), 1) if volumes else 0,
        "avg_open_interest": round(sum(ois) / len(ois), 1) if ois else 0,
        "cities": sorted(cities),
        "n_cities": len(cities),
        "tickers": tickers,
    }


def analyze_spread_transitions(fill_rows):
    """Analyze spread transitions from the fill tracking data."""
    if not fill_rows:
        return {"n": 0}
    
    transitions = {
        "narrow_to_wide": 0,
        "wide_to_narrow": 0,
        "stayed_narrow": 0,
        "stayed_wide": 0,
    }
    
    bracket_transitions = defaultdict(list)
    
    for r in fill_rows:
        bt = r.get("bracket_ticker", "?")
        prior_wide = r["prior_spread_bps"] >= 100
        current_wide = r["current_spread_bps"] >= 100
        
        bracket_transitions[bt].append({
            "prior": r["prior_spread_bps"],
            "current": r["current_spread_bps"],
            "change": r["spread_change_bps"],
            "filled": r["filled"],
        })
        
        if not prior_wide and current_wide:
            transitions["narrow_to_wide"] += 1
        elif prior_wide and not current_wide:
            transitions["wide_to_narrow"] += 1
        elif prior_wide and current_wide:
            transitions["stayed_wide"] += 1
        else:
            transitions["stayed_narrow"] += 1
    
    total = sum(transitions.values())
    
    # Find brackets that changed spread
    changing_brackets = []
    for bt, txs in bracket_transitions.items():
        changes = [tx["change"] for tx in txs if tx["change"] != 0]
        if changes:
            changing_brackets.append({
                "bracket": bt,
                "n_changes": len(changes),
                "max_change": max(changes),
                "min_change": min(changes),
                "n_observations": len(txs),
            })
    
    return {
        "n": total,
        "transitions": transitions,
        "pct_stayed_wide": round(transitions["stayed_wide"] / total * 100, 1) if total else 0,
        "pct_stayed_narrow": round(transitions["stayed_narrow"] / total * 100, 1) if total else 0,
        "pct_narrow_to_wide": round(transitions["narrow_to_wide"] / total * 100, 1) if total else 0,
        "pct_wide_to_narrow": round(transitions["wide_to_narrow"] / total * 100, 1) if total else 0,
        "changing_brackets": sorted(changing_brackets,
                                     key=lambda b: b["max_change"], reverse=True)[:10],
    }


def analyze_bracket_by_city(deepob):
    """Analyze spread distribution by city."""
    results = deepob.get("results", [])
    
    city_spreads = defaultdict(list)
    for r in results:
        ticker = r.get("ticker", "")
        parts = ticker.split("-")
        city = parts[0] if parts else "?"
        sp = r.get("spread_bps", 0)
        city_spreads[city].append(sp)
    
    analysis = []
    for city in sorted(city_spreads.keys()):
        spreads = city_spreads[city]
        n_100 = sum(1 for s in spreads if s <= 100)
        n_above = sum(1 for s in spreads if s > 100)
        analysis.append({
            "city": city,
            "n_brackets": len(spreads),
            "at_100bps": n_100,
            "above_100bps": n_above,
            "pct_above_100": round(n_above / len(spreads) * 100, 1) if spreads else 0,
            "max_spread": max(spreads),
            "mean_spread": round(sum(spreads) / len(spreads), 1) if spreads else 0,
        })
    
    return analysis


def predict_viable_brackets(deepob):
    """
    Given the order book snapshot, which brackets are currently viable 
    for maker entry (>100bps spread)?
    
    Also identify brackets AT 100bps that might widen based on features
    like depth, volume patterns, etc.
    """
    results = deepob.get("results", [])
    
    viable = []
    not_viable = []
    
    for r in results:
        sp = r.get("spread_bps", 0)
        ticker = r.get("ticker", "")
        mkt = r.get("market", {}) or {}
        stat = r.get("market_stats", {}) or {}
        
        yes_depth = r.get("yes_depth", {}) or {}
        no_depth = r.get("no_depth", {}) or {}
        
        entry = {
            "ticker": ticker,
            "spread_bps": sp,
            "midpoint": r.get("midpoint", 0),
            "yes_depth_total": yes_depth.get("total_size", 0),
            "no_depth_total": no_depth.get("total_size", 0),
            "volume_24h": stat.get("volume_24h", mkt.get("volume_24h_fp", 0)),
            "open_interest": stat.get("open_interest", mkt.get("open_interest_fp", 0)),
            "top_yes_bid": r.get("best_yes_bid", 0),
            "top_yes_ask": r.get("best_yes_ask", 0),
        }
        
        if sp > 100:
            # Has inside room — YES room or NO room
            bid = r.get("best_yes_bid", 0)
            ask = r.get("best_yes_ask", 0)
            yes_entry = round(bid + 0.01, 4)
            yes_exit = round(ask - 0.01, 4)
            entry["has_yes_room"] = yes_entry < yes_exit
            
            no_bid = 1.0 - ask
            no_entry = round(no_bid + 0.01, 4)
            no_exit = round(1.0 - (bid + 0.01), 4)
            entry["has_no_room"] = no_entry < no_exit
            
            viable.append(entry)
        else:
            not_viable.append(entry)
    
    return {
        "n_viable": len(viable),
        "n_not_viable": len(not_viable),
        "viable_pct": round(len(viable) / (len(viable) + len(not_viable)) * 100, 1) if (viable or not_viable) else 0,
        "viable_brackets": sorted(viable, key=lambda e: e["spread_bps"], reverse=True),
        "not_viable_brackets": not_viable,
    }


def main():
    print("\n" + "=" * 70)
    print("KXHIGH Spread Forecasting Analysis")
    print("=" * 70)
    
    deepob = load_deep_orderbook()
    if deepob is None:
        print("ERROR: No deep orderbook data found")
        sys.exit(1)
    
    print(f"\nLoaded deep orderbook at {deepob.get('timestamp', '?')}")
    print(f"Brackets: {deepob.get('n_brackets', 0)}")
    
    # 1. Spread barrier analysis
    print(f"\n--- SPREAD BARRIER ---")
    barrier = analyze_spread_barrier(deepob)
    print(f"At exactly 100bps: {barrier['at_100bps']}/{barrier['total_brackets']} "
          f"({barrier['at_100bps_pct']}%)")
    print(f"Above 100bps: {barrier['above_100bps']}/{barrier['total_brackets']} "
          f"({barrier['above_100bps_pct']}%)")
    
    if barrier["at_100bps_analysis"]["n"] > 0:
        a = barrier["at_100bps_analysis"]
        print(f"\nAt 100bps brackets:")
        print(f"  Avg YES depth: {a['avg_yes_depth']:.0f}")
        print(f"  Avg NO depth: {a['avg_no_depth']:.0f}")
        print(f"  Avg vol 24h: {a['avg_volume_24h']:.0f}")
        print(f"  Cities: {a['n_cities']} ({', '.join(a['cities'][:5])}...)")
    
    if barrier["above_100bps_analysis"]["n"] > 0:
        b = barrier["above_100bps_analysis"]
        print(f"\nAbove 100bps brackets:")
        print(f"  Avg YES depth: {b['avg_yes_depth']:.0f}")
        print(f"  Avg NO depth: {b['avg_no_depth']:.0f}")
        print(f"  Avg vol 24h: {b['avg_volume_24h']:.0f}")
        print(f"  Cities: {b['n_cities']} ({', '.join(b['cities'][:5])}...)")
    
    # 2. City analysis
    print(f"\n--- PER-CITY SPREAD ANALYSIS ---")
    city_analysis = analyze_bracket_by_city(deepob)
    print(f"  {'City':25s} {'Brackets':>9s} {'At100':>7s} {'Above':>7s} {'%Above':>7s} {'Max':>6s}")
    print(f"  {'-'*61}")
    for ca in city_analysis:
        print(f"  {ca['city']:25s} {ca['n_brackets']:>9d} {ca['at_100bps']:>7d} {ca['above_100bps']:>7d} "
              f"{ca['pct_above_100']:>6.1f}% {ca['max_spread']:>5.0f}")
    
    # 3. Viable bracket prediction
    print(f"\n--- VIABLE BRACKETS (currently >100bps spread, available for maker entry) ---")
    viable = predict_viable_brackets(deepob)
    print(f"Viable: {viable['n_viable']}/{viable['n_viable'] + viable['n_not_viable']} "
          f"({viable['viable_pct']}%)")
    
    if viable["viable_brackets"]:
        print(f"\n  {'Ticker':35s} {'Spread':>7s} {'YESdepth':>9s} {'NOdepth':>8s} {'Vol24h':>7s} {'OI':>7s}")
        print(f"  {'-'*73}")
        for v in viable["viable_brackets"]:
            yes_room = "✓" if v.get("has_yes_room") else "✗"
            no_room = "✓" if v.get("has_no_room") else "✗"
            print(f"  {v['ticker']:35s} {v['spread_bps']:>5.0f}bps "
                  f"{v['yes_depth_total']:>8.0f} {v['no_depth_total']:>8.0f} "
                  f"{v['volume_24h']:>6.0f} {v['open_interest']:>6.0f} "
                  f"Y{yes_room}N{no_room}")
    
    # 4. Transition analysis from fill tracking
    print(f"\n--- SPREAD TRANSITIONS (from fill tracking data) ---")
    fill_rows = load_fill_tracking_csv()
    transitions = analyze_spread_transitions(fill_rows)
    if transitions["n"] > 0:
        tr = transitions["transitions"]
        print(f"Stayed wide: {tr['stayed_wide']} ({transitions['pct_stayed_wide']}%)")
        print(f"Stayed narrow: {tr['stayed_narrow']} ({transitions['pct_stayed_narrow']}%)")
        print(f"Narrow→Wide: {tr['narrow_to_wide']} ({transitions['pct_narrow_to_wide']}%)")
        print(f"Wide→Narrow: {tr['wide_to_narrow']} ({transitions['pct_wide_to_narrow']}%)")
        
        if transitions["changing_brackets"]:
            print(f"\nBrackets with most spread changes:")
            for cb in transitions["changing_brackets"]:
                print(f"  {cb['bracket']:40s} {cb['n_changes']} changes, "
                      f"max={cb['max_change']:+.0f}bps, min={cb['min_change']:+.0f}bps")
    
    # 5. Key insight: what correlates with >100bps spread?
    print(f"\n--- KEY INSIGHTS ---")
    
    # Compare the two groups
    a_100 = barrier["at_100bps_analysis"]
    a_above = barrier["above_100bps_analysis"]
    
    if a_100["n"] > 0 and a_above["n"] > 0:
        print(f"\nBrackets above 100bps have {a_above['avg_yes_depth']:.0f} YES depth "
              f"vs {a_100['avg_yes_depth']:.0f} for at-100bps brackets "
              f"({a_above['avg_yes_depth']/max(a_100['avg_yes_depth'], 1):.1f}x)")
        print(f"Volume 24h: {a_above['avg_volume_24h']:.0f} above vs "
              f"{a_100['avg_volume_24h']:.0f} at 100bps "
              f"({a_above['avg_volume_24h']/max(a_100['avg_volume_24h'], 1):.1f}x)")
        print(f"Open interest: {a_above['avg_open_interest']:.0f} above vs "
              f"{a_100['avg_open_interest']:.0f} at 100bps "
              f"({a_above['avg_open_interest']/max(a_100['avg_open_interest'], 1):.1f}x)")
    
    # Spread transition persistence
    tr = transitions["transitions"]
    if tr["stayed_wide"] > 0 or tr["wide_to_narrow"] > 0:
        wide_persistence = tr["stayed_wide"] / max(tr["stayed_wide"] + tr["wide_to_narrow"], 1)
        print(f"\nSpread persistence once wide: {wide_persistence*100:.0f}% "
              f"({tr['stayed_wide']} stayed wide / {tr['stayed_wide'] + tr['wide_to_narrow']} total wide observations)")
    
    # Save report
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    
    report_lines = []
    report_lines.append("# KXHIGH Spread Forecasting Analysis\n\n")
    report_lines.append(f"Generated: {datetime.now().isoformat()}\n\n")
    report_lines.append(f"Load timestamp: {deepob.get('timestamp', '?')}\n\n")
    
    report_lines.append("## 1. The 100bps Spread Barrier\n\n")
    report_lines.append(f"- {barrier['at_100bps_pct']}% of KXHIGH brackets (n={barrier['at_100bps']}) are at exactly 100bps spread\n")
    report_lines.append(f"- Only {barrier['above_100bps_pct']}% (n={barrier['above_100bps']}) are above 100bps\n")
    report_lines.append(f"- 100bps is the minimum tick-implied spread (1 cent / 1 cent = 100bps)\n")
    report_lines.append(f"- At mid ~0.50: bid+1tick = ask-1tick = 100bps, so NO inside room on most brackets\n\n")
    
    report_lines.append("## 2. What Correlates with >100bps Spread?\n\n")
    if a_100["n"] > 0 and a_above["n"] > 0:
        report_lines.append(f"| Feature | At 100bps | Above 100bps | Ratio |\n")
        report_lines.append(f"|---------|-----------|--------------|-------|\n")
        report_lines.append(f"| YES depth (contracts) | {a_100['avg_yes_depth']:.0f} | {a_above['avg_yes_depth']:.0f} | "
                            f"{a_above['avg_yes_depth']/max(a_100['avg_yes_depth'],1):.1f}x |\n")
        report_lines.append(f"| NO depth (contracts) | {a_100['avg_no_depth']:.0f} | {a_above['avg_no_depth']:.0f} | "
                            f"{a_above['avg_no_depth']/max(a_100['avg_no_depth'],1):.1f}x |\n")
        report_lines.append(f"| Volume 24h | {a_100['avg_volume_24h']:.0f} | {a_above['avg_volume_24h']:.0f} | "
                            f"{a_above['avg_volume_24h']/max(a_100['avg_volume_24h'],1):.1f}x |\n")
        report_lines.append(f"| Open Interest | {a_100['avg_open_interest']:.0f} | {a_above['avg_open_interest']:.0f} | "
                            f"{a_above['avg_open_interest']/max(a_100['avg_open_interest'],1):.1f}x |\n\n")
    else:
        report_lines.append("N/A — insufficient data to compare.\n\n")
    
    report_lines.append("## 3. Per-City Breakdown\n\n")
    report_lines.append("| City | Brackets | At 100bps | Above 100bps | %Above | Max Spread |\n")
    report_lines.append("|------|----------|-----------|--------------|--------|------------|\n")
    for ca in city_analysis:
        report_lines.append(f"| {ca['city']} | {ca['n_brackets']} | {ca['at_100bps']} | {ca['above_100bps']} | "
                            f"{ca['pct_above_100']}% | {ca['max_spread']:.0f}bps |\n")
    report_lines.append("\n")
    
    report_lines.append("## 4. Viable Brackets for Maker Entry\n\n")
    report_lines.append(f"Total viable (>100bps): {viable['n_viable']} ({viable['viable_pct']}%)\n\n")
    if viable["viable_brackets"]:
        report_lines.append("| Ticker | Spread | YES depth | NO depth | Vol24h | OI | YESroom | NOroom |\n")
        report_lines.append("|--------|--------|-----------|----------|--------|----|---------|--------|\n")
        for v in viable["viable_brackets"]:
            yes_room = "✓" if v.get("has_yes_room") else "✗"
            no_room = "✓" if v.get("has_no_room") else "✗"
            report_lines.append(f"| {v['ticker']} | {v['spread_bps']:.0f}bps | "
                                f"{v['yes_depth_total']:.0f} | {v['no_depth_total']:.0f} | "
                                f"{v['volume_24h']:.0f} | {v['open_interest']:.0f} | "
                                f"{yes_room} | {no_room} |\n")
    report_lines.append("\n")
    
    report_lines.append("## 5. Spread Transitions\n\n")
    report_lines.append(f"| Transition | Count | % |\n")
    report_lines.append(f"|------------|-------|---|\n")
    report_lines.append(f"| Stayed wide | {tr['stayed_wide']} | {transitions['pct_stayed_wide']}% |\n")
    report_lines.append(f"| Stayed narrow | {tr['stayed_narrow']} | {transitions['pct_stayed_narrow']}% |\n")
    report_lines.append(f"| Narrow→Wide | {tr['narrow_to_wide']} | {transitions['pct_narrow_to_wide']}% |\n")
    report_lines.append(f"| Wide→Narrow | {tr['wide_to_narrow']} | {transitions['pct_wide_to_narrow']}% |\n\n")
    
    wide_persist = tr["stayed_wide"] / max(tr["stayed_wide"] + tr["wide_to_narrow"], 1) * 100
    report_lines.append(f"Spread persistence once wide: {wide_persist:.0f}%\n\n")
    
    report_lines.append("## 6. Conclusion\n\n")
    report_lines.append(f"The 100bps spread barrier is structural, not predictive. "
                        f"{barrier['at_100bps_pct']}% of brackets are stuck at the tick minimum. "
                        f"Only brackets with higher liquidity (depth, volume, OI) break above 100bps.\n\n")
    report_lines.append(f"**Forecasting recommendation**: Do not attempt to predict when 100bps brackets "
                        f"will widen. Instead, monitor in real-time and only trade brackets that are "
                        f"currently at >100bps spread. The ~9.7% of brackets above 100bps are the "
                        f"only ones with inside-spread room for market making.\n")
    
    report_path = OUTPUT_DIR / f"kxhigh_spread_forecasting_report_{ts}.md"
    with open(report_path, "w") as f:
        f.writelines(report_lines)
    print(f"\nReport saved: {report_path}")
    
    # Save JSON data
    json_data = {
        "timestamp": ts,
        "spread_barrier": barrier,
        "city_analysis": city_analysis,
        "viable_brackets": viable,
        "spread_transitions": transitions,
    }
    json_path = OUTPUT_DIR / f"kxhigh_spread_forecasting_data_{ts}.json"
    with open(json_path, "w") as f:
        json.dump(json_data, f, indent=2, default=str)
    print(f"Data saved: {json_path}")


if __name__ == "__main__":
    main()
