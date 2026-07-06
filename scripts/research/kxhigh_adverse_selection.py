"""
kxhigh_adverse_selection.py
============================
Adverse selection + spread forecasting analysis for KXHIGH fills.

Two analyses:

1. ADVERSE SELECTION: When a fill occurs, does the midpoint move in the
   maker's favor (spread tightens / price moves favorably) or against them?
   A filled maker bid means the market bought at our level — if the price
   subsequently drops, we got adverse selection (we were the exit liquidity).
   If the price rises, we got lucky (favorable selection).

2. SPREAD FORECASTING: Can we predict which brackets will have >100bps
   spread at the next 60s check? Look at features like depth, volatility,
   time-to-close, and prior spread.

Usage:
  python scripts/research/kxhigh_adverse_selection.py [--data <csv_path>]
"""

import sys
import csv
import json
import math
from pathlib import Path
from datetime import datetime
from collections import defaultdict

ROOT = Path(__file__).resolve().parent.parent.parent
OUTPUT_DIR = ROOT / "reports" / "research" / "kxhigh_adverse_selection"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def load_fill_data(csv_path):
    """Load a fill tracking CSV into a list of dicts."""
    rows = []
    with open(csv_path) as f:
        reader = csv.DictReader(f)
        for r in reader:
            # Parse booleans and floats
            for key in ["filled", "level_disappeared", "bid_crossed", "size_eroded"]:
                r[key] = r.get(key, "False") == "True"
            for key in [
                "prior_bid", "current_bid", "prior_ask", "current_ask",
                "prior_spread_bps", "current_spread_bps", "spread_change_bps",
                "virtual_level", "prior_yes_depth_5", "current_yes_depth_5",
                "prior_size_at_level", "cur_size_at_level",
                "projected_is_net_pnl", "actual_exit_pnl_if_filled",
            ]:
                r[key] = float(r.get(key, "0") or "0")
            rows.append(r)
    return rows


def analyze_adverse_selection(rows):
    """
    For each filled bracket, determine whether the subsequent price move
    was favorable or adverse to the maker.

    A maker bid fill means we entered at `virtual_level`. The price we'd
    exit at is the new ask. If the new ask is HIGHER than the old ask,
    the market moved in our favor (spread widened favorably or midpoint
    shifted up). If lower, adverse selection.
    """
    filled_rows = [r for r in rows if r["filled"]]
    unfilled_rows = [r for r in rows if not r["filled"]]

    results = {
        "total_checks": len(rows),
        "total_fills": len(filled_rows),
        "fill_rate_pct": round(len(filled_rows) / len(rows) * 100, 1) if rows else 0,
        "adverse_selection": {
            "favorable": 0,
            "adverse": 0,
            "neutral": 0,
            "details": [],
        },
        "adverse_vs_favorable": {},
        "spread_change_on_fill": [],
        "best_fill_scenarios": [],
        "worst_fill_scenarios": [],
    }

    for r in filled_rows:
        prior_ask = r["prior_ask"]
        current_ask = r["current_ask"]
        virtual_level = r["virtual_level"]
        prior_spread = r["prior_spread_bps"]
        current_spread = r["current_spread_bps"]
        spread_change = r["spread_change_bps"]

        # Calculate exit PnL direction
        # We entered at virtual_level (bid side). Exit would be at current ask.
        # If current_ask > prior_ask: market moved up (favorable for bid maker)
        # If current_ask < prior_ask: market moved down (adverse for bid maker)
        if current_ask > prior_ask:
            selection = "favorable"  # price went up after our fill
            pnl_est = (current_ask - virtual_level) * 10  # 10 contracts
        elif current_ask < prior_ask:
            selection = "adverse"  # price went down after our fill
            pnl_est = (current_ask - virtual_level) * 10
        else:
            selection = "neutral"
            pnl_est = 0.0

        results["adverse_selection"][selection] += 1

        detail = {
            "bracket": r["bracket_ticker"],
            "virtual_level": virtual_level,
            "prior_ask": prior_ask,
            "current_ask": current_ask,
            "prior_spread_bps": prior_spread,
            "current_spread_bps": current_spread,
            "spread_change_bps": spread_change,
            "selection": selection,
            "exit_pnl_est": round(pnl_est, 2),
            "bid_crossed": r["bid_crossed"],
            "level_disappeared": r["level_disappeared"],
        }
        results["adverse_selection"]["details"].append(detail)
        results["spread_change_on_fill"].append(spread_change)

    # Summarize
    n_fav = results["adverse_selection"]["favorable"]
    n_adv = results["adverse_selection"]["adverse"]
    n_neu = results["adverse_selection"]["neutral"]
    total_sel = n_fav + n_adv + n_neu
    if total_sel > 0:
        results["adverse_vs_favorable"] = {
            "favorable_pct": round(n_fav / total_sel * 100, 1),
            "adverse_pct": round(n_adv / total_sel * 100, 1),
            "neutral_pct": round(n_neu / total_sel * 100, 1),
            "net_outcome": "favorable" if n_fav > n_adv else "adverse" if n_adv > n_fav else "neutral",
            "favorable_count": n_fav,
            "adverse_count": n_adv,
            "neutral_count": n_neu,
            "total_non_neutral": n_fav + n_adv,
        }

    # Best/worst scenarios
    if filled_rows:
        details = results["adverse_selection"]["details"]
        details_sorted = sorted(details, key=lambda d: d["exit_pnl_est"], reverse=True)
        results["best_fill_scenarios"] = details_sorted[:3]
        results["worst_fill_scenarios"] = details_sorted[-3:]

    # Spread change distribution for filled vs unfilled
    spread_filled = [r["spread_change_bps"] for r in filled_rows]
    spread_unfilled = [r["spread_change_bps"] for r in unfilled_rows]

    results["spread_stats"] = {
        "filled_avg_spread_change_bps": round(sum(spread_filled) / len(spread_filled), 1) if spread_filled else 0,
        "unfilled_avg_spread_change_bps": round(sum(spread_unfilled) / len(spread_unfilled), 1) if spread_unfilled else 0,
        "filled_spread_changes": spread_filled,
        "unfilled_spread_changes": spread_unfilled,
    }

    return results


def analyze_spread_forecasting(rows):
    """
    Can we predict which brackets will have >100bps spread?

    For each bracket, look at features that predict next-period spread:
    - Prior spread (is it already >100bps?)
    - YES depth at 5 ticks
    - NO depth at 5 ticks
    - Time of day
    - How close to event close
    """
    results = {
        "total_observations": len(rows),
        "spread_barrier": {
            "already_wide_100bps": 0,
            "became_wide": 0,
            "stayed_narrow": 0,
            "widened_from_narrow": 0,
            "narrowed_from_wide": 0,
        },
        "viable_brackets": [],  # brackets with >100bps spread at any point
    }

    bracket_features = defaultdict(list)
    for r in rows:
        bt = r["bracket_ticker"]
        prior_wide = r["prior_spread_bps"] >= 100
        current_wide = r["current_spread_bps"] >= 100

        if prior_wide:
            results["spread_barrier"]["already_wide_100bps"] += 1
        if not prior_wide and current_wide:
            results["spread_barrier"]["widened_from_narrow"] += 1
        elif prior_wide and not current_wide:
            results["spread_barrier"]["narrowed_from_wide"] += 1
        elif prior_wide and current_wide:
            results["spread_barrier"]["became_wide"] += 1  # stayed wide
        elif not prior_wide and not current_wide:
            results["spread_barrier"]["stayed_narrow"] += 1

        bracket_features[bt].append({
            "prior_spread_bps": r["prior_spread_bps"],
            "current_spread_bps": r["current_spread_bps"],
            "prior_depth": r["prior_yes_depth_5"],
            "filled": r["filled"],
        })

    # Find which brackets are ever viable (>100bps)
    for bt, features in bracket_features.items():
        max_spread = max(f["prior_spread_bps"] for f in features)
        if max_spread >= 100:
            results["viable_brackets"].append({
                "bracket": bt,
                "max_spread_bps": max_spread,
                "n_observations": len(features),
                "n_fills": sum(1 for f in features if f["filled"]),
                "any_wide": True,
            })
        else:
            results["viable_brackets"].append({
                "bracket": bt,
                "max_spread_bps": max_spread,
                "n_observations": len(features),
                "n_fills": sum(1 for f in features if f["filled"]),
                "any_wide": False,
            })

    # Summary stats
    total = results["spread_barrier"]
    overall = sum(total.values())
    if overall > 0:
        results["spread_barrier_summary"] = {
            "pct_already_wide": round(total["already_wide_100bps"] / overall * 100, 1),
            "pct_widened_from_narrow": round(total["widened_from_narrow"] / overall * 100, 1),
            "pct_narrowed_from_wide": round(total["narrowed_from_wide"] / overall * 100, 1),
            "pct_stayed_narrow": round(total["stayed_narrow"] / overall * 100, 1),
        }

    # Fill rate by spread bracket
    wide_brackets_checks = [r for r in rows if r["prior_spread_bps"] >= 100]
    narrow_brackets_checks = [r for r in rows if r["prior_spread_bps"] < 100]
    results["fill_by_spread"] = {
        "wide_ge_100bps": {
            "checks": len(wide_brackets_checks),
            "fills": sum(1 for r in wide_brackets_checks if r["filled"]),
            "fill_rate_pct": round(sum(1 for r in wide_brackets_checks if r["filled"]) / len(wide_brackets_checks) * 100, 1) if wide_brackets_checks else 0,
        },
        "narrow_lt_100bps": {
            "checks": len(narrow_brackets_checks),
            "fills": sum(1 for r in narrow_brackets_checks if r["filled"]),
            "fill_rate_pct": round(sum(1 for r in narrow_brackets_checks if r["filled"]) / len(narrow_brackets_checks) * 100, 1) if narrow_brackets_checks else 0,
        },
    }

    # Fill rate by depth quartiles
    if rows:
        depths = sorted(r["prior_yes_depth_5"] for r in rows)
        n = len(depths)
        q1 = depths[n // 4] if n else 0
        q3 = depths[3 * n // 4] if n else 0
        shallow = [r for r in rows if r["prior_yes_depth_5"] <= q1]
        deep = [r for r in rows if r["prior_yes_depth_5"] >= q3]
        results["fill_by_depth"] = {
            "shallow_depth_bottom_quartile": {
                "threshold": q1,
                "checks": len(shallow),
                "fills": sum(1 for r in shallow if r["filled"]),
                "fill_rate_pct": round(sum(1 for r in shallow if r["filled"]) / len(shallow) * 100, 1) if shallow else 0,
            },
            "deep_depth_top_quartile": {
                "threshold": q3,
                "checks": len(deep),
                "fills": sum(1 for r in deep if r["filled"]),
                "fill_rate_pct": round(sum(1 for r in deep if r["filled"]) / len(deep) * 100, 1) if deep else 0,
            },
        }

    return results


def write_report(adverse, spread_forecast, delay_sec, output_path):
    """Write a readable markdown report."""
    lines = []
    lines.append(f"# KXHIGH Adverse Selection + Spread Analysis")
    lines.append(f"Delay: {delay_sec}s")
    lines.append(f"Generated: {datetime.now().isoformat()}")
    lines.append("")

    lines.append("## 1. Fill Summary")
    lines.append(f"- Total checks: {adverse['total_checks']}")
    lines.append(f"- Total fills: {adverse['total_fills']} ({adverse['fill_rate_pct']}%)")
    lines.append("")

    lines.append("## 2. Adverse Selection Analysis")
    as_ = adverse["adverse_selection"]
    lines.append(f"- Favorable fills: {as_['favorable']} (price moved UP after fill)")
    lines.append(f"- Adverse fills: {as_['adverse']} (price moved DOWN after fill)")
    lines.append(f"- Neutral fills: {as_['neutral']}")
    avf = adverse["adverse_vs_favorable"]
    if avf:
        lines.append(f"- Favorable rate: {avf['favorable_pct']}% of non-neutral fills")
        lines.append(f"- Adverse rate: {avf['adverse_pct']}%")
        lines.append(f"- Net outcome: {avf['net_outcome'].upper()}")
    lines.append("")

    lines.append("### Fill-by-fill detail:")
    for d in as_["details"]:
        lines.append(f"  {d['selection']:>10s} | {d['bracket']:40s} "
                      f"entry=${d['virtual_level']:.2f} "
                      f"ask {d['prior_ask']:.2f}→{d['current_ask']:.2f} "
                      f"spread {d['prior_spread_bps']:.0f}→{d['current_spread_bps']:.0f}bps "
                      f"PnL_est=${d['exit_pnl_est']:+.2f}")
    lines.append("")

    lines.append("### Best fill scenarios:")
    for d in adverse["best_fill_scenarios"]:
        lines.append(f"  +${d['exit_pnl_est']:+.2f} | {d['bracket']} entry=${d['virtual_level']:.2f}")
    lines.append("")
    lines.append("### Worst fill scenarios:")
    for d in adverse["worst_fill_scenarios"]:
        lines.append(f"  ${d['exit_pnl_est']:+.2f} | {d['bracket']} entry=${d['virtual_level']:.2f}")
    lines.append("")

    lines.append("## 3. Spread Forecasting")
    sf = spread_forecast
    sb = sf["spread_barrier"]
    sbs = sf["spread_barrier_summary"]
    if sbs:
        lines.append(f"- Already wide (>100bps): {sb['already_wide_100bps']} checks ({sbs['pct_already_wide']}%)")
        lines.append(f"- Widened from narrow: {sb['widened_from_narrow']} ({sbs['pct_widened_from_narrow']}%)")
        lines.append(f"- Narrowed from wide: {sb['narrowed_from_wide']} ({sbs['pct_narrowed_from_wide']}%)")
        lines.append(f"- Stayed narrow: {sb['stayed_narrow']} ({sbs['pct_stayed_narrow']}%)")
    lines.append("")

    lines.append("### Fill rate by spread width:")
    fb = sf["fill_by_spread"]
    lines.append(f"- Wide (≥100bps): {fb['wide_ge_100bps']['checks']} checks, "
                  f"{fb['wide_ge_100bps']['fills']} fills "
                  f"({fb['wide_ge_100bps']['fill_rate_pct']}%)")
    lines.append(f"- Narrow (<100bps): {fb['narrow_lt_100bps']['checks']} checks, "
                  f"{fb['narrow_lt_100bps']['fills']} fills "
                  f"({fb['narrow_lt_100bps']['fill_rate_pct']}%)")
    lines.append("")

    lines.append("### Fill rate by depth:")
    fd = sf["fill_by_depth"]
    if fd:
        lines.append(f"- Shallow depth (≤{fd['shallow_depth_bottom_quartile']['threshold']} contracts): "
                      f"{fd['shallow_depth_bottom_quartile']['checks']} checks, "
                      f"{fd['shallow_depth_bottom_quartile']['fills']} fills "
                      f"({fd['shallow_depth_bottom_quartile']['fill_rate_pct']}%)")
        lines.append(f"- Deep depth (≥{fd['deep_depth_top_quartile']['threshold']} contracts): "
                      f"{fd['deep_depth_top_quartile']['checks']} checks, "
                      f"{fd['deep_depth_top_quartile']['fills']} fills "
                      f"({fd['deep_depth_top_quartile']['fill_rate_pct']}%)")
    lines.append("")

    lines.append("### Viable brackets (ever >100bps spread):")
    viable = [b for b in sf["viable_brackets"] if b["any_wide"]]
    not_viable = [b for b in sf["viable_brackets"] if not b["any_wide"]]
    lines.append(f"**Viable ({len(viable)} brackets):**")
    for b in viable:
        lines.append(f"  {b['bracket']:40s} max_spread={b['max_spread_bps']:.0f}bps "
                      f"obs={b['n_observations']} fills={b['n_fills']}")
    lines.append(f"**Never viable ({len(not_viable)} brackets):**")
    for b in not_viable:
        lines.append(f"  {b['bracket']:40s} max_spread={b['max_spread_bps']:.0f}bps "
                      f"obs={b['n_observations']} fills={b['n_fills']}")
    lines.append("")

    lines.append("## 4. Key Conclusions")
    lines.append("")
    # Adverse selection conclusion
    if avf:
        if avf["net_outcome"] == "favorable":
            lines.append("✅ **No adverse selection detected** — filled brackets tend to move favorably "
                          f"({avf['favorable_pct']}% favorable vs {avf['adverse_pct']}% adverse). "
                          "Maker fills don't predict a price turn against us.")
        elif avf["net_outcome"] == "adverse":
            lines.append("⚠️ **Adverse selection detected** — filled brackets tend to move against the fill "
                          f"({avf['adverse_pct']}% adverse vs {avf['favorable_pct']}% favorable). "
                          "Maker fills may be getting picked off by informed traders.")
        else:
            lines.append("➖ **No clear adverse selection signal** — equal favorable and adverse fills.")

    # Spread conclusion
    wide_rate = fb['wide_ge_100bps']['fill_rate_pct']
    narrow_rate = fb['narrow_lt_100bps']['fill_rate_pct']
    if wide_rate > narrow_rate:
        lines.append(f"✅ **Spread barrier confirmed**: wider spreads (≥100bps) have higher fill rates "
                      f"({wide_rate}% vs {narrow_rate}% for narrow). Trading only brackets "
                      "with >100bps spread improves fill probability.")
    else:
        lines.append(f"➖ **Spread not a strong predictor**: narrow spread fills at {narrow_rate}% vs "
                      f"wide at {wide_rate}%.")

    n_viable = len(viable)
    n_total = len(sf["viable_brackets"])
    lines.append(f"- {n_viable}/{n_total} brackets ({n_viable/n_total*100:.0f}%) "
                  f"are ever viable (>100bps spread at some point)")

    lines.append("")
    lines.append("---")
    lines.append(f"_Report saved to: {output_path}_")

    return "\n".join(lines)


def main():
    import argparse

    parser = argparse.ArgumentParser(
        description="KXHIGH adverse selection + spread forecasting analysis"
    )
    parser.add_argument("--data", type=str, default=None,
                        help="Path to fill tracking CSV to analyze")
    parser.add_argument("--delay", type=int, default=60,
                        help="Delay in seconds for the report header")
    args = parser.parse_args()

    if args.data:
        csv_path = args.data
    else:
        # Find most recent kxhigh_fill_tracking CSV
        csv_dir = ROOT / "data" / "market_making"
        candidates = sorted(csv_dir.glob("kxhigh_fill_tracking_*.csv"))
        if not candidates:
            print("ERROR: No kxhigh fill tracking CSV found.")
            sys.exit(1)
        csv_path = candidates[-1]
        print(f"Using most recent data: {csv_path}")

    rows = load_fill_data(csv_path)
    print(f"\nLoaded {len(rows)} fill checks from {csv_path}")

    # Extract delay from filename or args
    if args.data:
        delay_sec = args.delay
    else:
        delay_sec = 60  # default
        # Try to get delay from the CSV itself (first row)
        if rows and "delay_seconds" in rows[0]:
            try:
                delay_sec = int(float(rows[0]["delay_seconds"]))
            except (ValueError, TypeError):
                pass

    print(f"\n{'='*70}")
    print(f"KXHIGH Adverse Selection + Spread Forecasting Analysis")
    print(f"Delay: {delay_sec}s")
    print(f"{'='*70}")

    # Run analyses
    adverse = analyze_adverse_selection(rows)
    spread_forecast = analyze_spread_forecasting(rows)

    # Print summary
    print(f"\n--- FILL SUMMARY ---")
    print(f"Total checks: {adverse['total_checks']}")
    print(f"Total fills: {adverse['total_fills']} ({adverse['fill_rate_pct']}%)")

    print(f"\n--- ADVERSE SELECTION ---")
    as_ = adverse["adverse_selection"]
    print(f"Favorable: {as_['favorable']} (price up after fill)")
    print(f"Adverse: {as_['adverse']} (price down after fill)")
    print(f"Neutral: {as_['neutral']}")
    avf = adverse["adverse_vs_favorable"]
    if avf:
        print(f"Net outcome: {avf['net_outcome'].upper()} "
              f"({avf['favorable_pct']}% fav / {avf['adverse_pct']}% adv)")

    print(f"\n--- SPREAD FORECASTING ---")
    sb = spread_forecast["spread_barrier"]
    print(f"Already wide: {sb['already_wide_100bps']} checks")
    print(f"Widened from narrow: {sb['widened_from_narrow']}")
    print(f"Narrowed from wide: {sb['narrowed_from_wide']}")
    print(f"Stayed narrow: {sb['stayed_narrow']}")

    fb = spread_forecast["fill_by_spread"]
    print(f"\nWide (>=100bps) fill rate: {fb['wide_ge_100bps']['fill_rate_pct']}%")
    print(f"Narrow (<100bps) fill rate: {fb['narrow_lt_100bps']['fill_rate_pct']}%")

    n_viable = sum(1 for b in spread_forecast["viable_brackets"] if b["any_wide"])
    n_total = len(spread_forecast["viable_brackets"])
    print(f"\nViable brackets (>100bps): {n_viable}/{n_total} ({n_viable/n_total*100:.0f}%)")

    # Save report
    csv_name = Path(csv_path).stem
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    report_path = OUTPUT_DIR / f"kxhigh_adverse_selection_report_{ts}.md"
    json_path = OUTPUT_DIR / f"kxhigh_adverse_selection_data_{ts}.json"

    report = write_report(adverse, spread_forecast, delay_sec, report_path)

    with open(report_path, "w") as f:
        f.write(report)
    print(f"\nReport saved: {report_path}")

    # Save JSON data
    json_data = {
        "timestamp": ts,
        "data_file": str(csv_path),
        "delay_sec": delay_sec,
        "adverse_selection": adverse,
        "spread_forecasting": spread_forecast,
    }
    with open(json_path, "w") as f:
        json.dump(json_data, f, indent=2, default=str)
    print(f"Data saved: {json_path}")

    print("\nDone.")


if __name__ == "__main__":
    main()
