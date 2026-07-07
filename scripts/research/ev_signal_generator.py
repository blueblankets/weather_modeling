"""
ev_signal_generator.py
======================
Automated EV signal generator: runs the daily live EV scan and generates
tradable signals in the signal_ev_*.json format that the executor can read.

This bridges the gap between the research pipeline (section_c_ev_pipeline.py)
and the execution layer (automated_signal_executor.py).

Output:
  - reports/research/ev_signal_generator/signal_ev_YYYYMMDD_HHMM.json
    Format compatible with automated_signal_executor.py

Usage:
  uv run python scripts/research/ev_signal_generator.py
    (one-shot: scan + generate signals)

  uv run python scripts/research/ev_signal_generator.py --monitor --interval-min 120
    (continuous: re-scan every 2 hours)
"""

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "research"))

from section_c_ev_pipeline import (
    run_live_scan,
    CITIES,
    MIN_EV_TO_TRADE,
    KALSHI_FEE_RATE,
    SAFETY_MARGIN,
    SPREAD_THRESHOLD,
    save_results,
)

OUTPUT_DIR = ROOT / "reports" / "research" / "ev_signal_generator"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Maximum number of trades to suggest per scan
MAX_SIGNALS_PER_SCAN = 5

# Only trade positive EV (buying YES at a discount)
# Negative EV signals (buying NO) are not generated yet
POSITIVE_EV_ONLY = True


def generate_signals(ev_results):
    """
    Convert pipeline EV results into signal format compatible
    with automated_signal_executor.py.

    Signal JSON format:
    {
      "generated_at": "2026-07-06T21:30:00+00:00",
      "pipeline": "section_c_ev_pipeline",
      "city_count": 7,
      "signals": [
        {
          "event_date": "2026-07-07",
          "event_ticker": "KXHIGHTATL-26JUL07",
          "bracket_ticker": "KXHIGHTATL-26JUL07-B95.5",
          "floor": 95,
          "cap": 96,
          "city": "KATL",
          "direction": "buy_yes",
          "limit_price": 0.04,
          "ridge_pred_f": 94.85,
          "sigma_f": 1.237,
          "p_hit": 0.281,
          "ev_cents": 24.07,
          "net_ev_cents": 24.07,
          "kelly_fraction": 1.0,
          "action": "Buy YES 95-96F @ $0.04 (P(hit)=28.1%, EV=+24.07¢, Kelly=100%)"
        }
      ]
    }
    """
    if not ev_results:
        return []

    # Filter to positive-EV, tradable signals
    signals = []
    for r in ev_results:
        if not r.get("tradable"):
            continue
        if POSITIVE_EV_ONLY and r.get("net_ev", 0) <= 0:
            continue
        if r.get("p_hit", 0) < 0.001:
            continue

        limit_price = r.get("yes_ask", 0)
        floor = int(r.get("floor", 0))
        cap = int(r.get("cap", 0))
        ev_net_cents = r.get("net_ev_cents", 0)
        p_hit = r.get("p_hit", 0)
        kelly = r.get("kelly_fraction", 0)

        signal = {
            "event_date": r.get("event_date"),
            "event_ticker": r.get("event_ticker"),
            "bracket_ticker": r.get("bracket_ticker"),
            "floor": floor,
            "cap": cap,
            "city": r.get("city"),
            "direction": "buy_yes",
            "limit_price": limit_price,
            "ridge_pred_f": r.get("ridge_pred_f"),
            "sigma_f": r.get("sigma_f"),
            "p_hit": round(p_hit, 3),
            "ev_cents": ev_net_cents,
            "net_ev_cents": ev_net_cents,
            "kelly_fraction": round(kelly, 3),
            "action": (
                f"Buy YES {floor}-{cap}F @ ${limit_price:.3f} "
                f"(P(hit)={p_hit:.1%}, EV=+{ev_net_cents:.2f}¢, Kelly={kelly:.1%})"
            ),
        }
        signals.append(signal)

    # Sort by EV descending
    signals.sort(key=lambda s: s.get("net_ev_cents", 0), reverse=True)

    # Cap at max signals
    signals = signals[:MAX_SIGNALS_PER_SCAN]

    return signals


def run_scan_and_generate():
    """Run the live EV scan, generate signals, save to disk."""
    print("=" * 72)
    print("  EV SIGNAL GENERATOR")
    print(f"  {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")
    print("=" * 72)

    # Step 1: Run live EV scan
    print("\n[1/3] Running live EV scan...")
    ev_results = run_live_scan()
    if not ev_results:
        print("  No EV results — cannot generate signals.")
        return []

    # Step 2: Generate signals
    print(f"\n[2/3] Generating signals from {len(ev_results)} EV records...")
    signals = generate_signals(ev_results)
    print(f"  Generated {len(signals)} actionable signal(s):")
    for s in signals:
        print(f"    {s['city']} {s['event_date']}: {s['action']}")

    # Step 3: Save
    print(f"\n[3/3] Saving signals...")
    timestamp = datetime.now().strftime("%Y%m%d_%H%M")

    signal_doc = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "pipeline": "section_c_ev_pipeline",
        "city_count": len(CITIES),
        "total_ev_records": len(ev_results),
        "signals": signals,
    }

    json_path = OUTPUT_DIR / f"signal_ev_{timestamp}.json"
    with open(json_path, "w") as f:
        json.dump(signal_doc, f, indent=2)
    print(f"  Saved: {json_path}")

    # Also save latest (overwrite)
    latest_path = OUTPUT_DIR / "signal_ev_latest.json"
    with open(latest_path, "w") as f:
        json.dump(signal_doc, f, indent=2)
    print(f"  Updated: {latest_path}")

    # Bridge to live_signal_monitor (executor reads from there)
    monitor_dir = ROOT / "reports" / "research" / "live_signal_monitor"
    monitor_dir.mkdir(parents=True, exist_ok=True)
    monitor_path = monitor_dir / f"signal_ev_{timestamp}.json"
    with open(monitor_path, "w") as f:
        json.dump(signal_doc, f, indent=2)
    print(f"  Synced: {monitor_path}")
    monitor_latest = monitor_dir / "latest_signal.json"
    with open(monitor_latest, "w") as f:
        json.dump(signal_doc, f, indent=2)
    print(f"  Synced latest: {monitor_latest}")

    # Also save pipeline results for reference
    save_results(ev_results, "live")

    return signals


def monitor_loop(interval_min=120):
    """Continuous polling: re-scan every N minutes."""
    print(f"\nStarting monitor loop (interval={interval_min} min)")
    iteration = 0
    try:
        while True:
            iteration += 1
            print(f"\n{'#' * 72}")
            print(f"  # Scan {iteration} — {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")
            print(f"{'#' * 72}")

            signals = run_scan_and_generate()

            if signals:
                print(f"\n  → {len(signals)} signal(s) available for execution.")
            else:
                print(f"\n  → No actionable signals this scan.")

            print(f"\n  Next scan in {interval_min} minutes...")
            time.sleep(interval_min * 60)

    except KeyboardInterrupt:
        print(f"\n  Monitor stopped after {iteration} scan(s).")


def main():
    parser = argparse.ArgumentParser(
        description="EV Signal Generator — run live EV scan and output signals"
    )
    parser.add_argument("--monitor", action="store_true",
                        help="Continuous polling mode")
    parser.add_argument("--interval-min", type=int, default=120,
                        help="Polling interval in minutes (default: 120)")
    args = parser.parse_args()

    if args.monitor:
        monitor_loop(args.interval_min)
    else:
        run_scan_and_generate()


if __name__ == "__main__":
    main()
