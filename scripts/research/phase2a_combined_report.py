"""
phase2a_combined_report.py
===========================
Phase 2a: Combined EV Pipeline + Market Making Simulator Report.

Runs both the EV pipeline (live scan) and the market making simulator
(with EV screen), then produces a side-by-side comparison report.

This is the paper-trail entry point for Phase 2a Hybrid Signal-Based
Market Making as defined in:
    reports/research/market_making/phase2_re_tooling_plan.md

Usage:
    uv run python scripts/research/phase2a_combined_report.py
        (default: all 16 KXHIGH cities, 1 round)
    uv run python scripts/research/phase2a_combined_report.py --all
        (all 18 KXHIGH + 3 LOWT cities)
    uv run python scripts/research/phase2a_combined_report.py --rounds 3
        (3 rounds for MM simulator)
"""

import sys
import json
import subprocess
from pathlib import Path
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent.parent.parent
EV_PIPELINE_LATEST = (
    ROOT / "strategies" / "weather_modeling" / "ev_pipeline" / "ev_pipeline_live_latest.csv"
)
OUTPUT_DIR = ROOT / "reports" / "research" / "market_making"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def run_ev_pipeline():
    """Run the EV pipeline live scan and return its exit code."""
    print("=" * 72)
    print("  PHASE 2a — STEP 1: EV PIPELINE (live scan)")
    print("=" * 72)
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "research" / "section_c_ev_pipeline.py"),
         "--mode", "live"],
        capture_output=False,
        cwd=str(ROOT),
    )
    return result.returncode


def count_ev_opportunities():
    """Count tradable opportunities in the latest EV pipeline output."""
    if not EV_PIPELINE_LATEST.exists():
        return 0, 0, {}
    try:
        import pandas as pd
        df = pd.read_csv(EV_PIPELINE_LATEST)
        total = len(df)
        tradable = df["tradable"].sum() if "tradable" in df.columns else 0
        # Model advantage distribution
        if "p_hit" in df.columns and "midpoint" in df.columns:
            df["advantage"] = (df["p_hit"] - df["midpoint"]).abs()
            by_city = {}
            for city in df["city"].unique():
                city_df = df[df["city"] == city]
                by_city[city] = {
                    "total": len(city_df),
                    "tradable": int(city_df["tradable"].sum()),
                    "avg_advantage": round(city_df["advantage"].mean(), 3),
                }
            return total, int(tradable), by_city
        return total, int(tradable), {}
    except Exception as e:
        print(f"  [WARN] Could not parse EV output: {e}")
        return 0, 0, {}


def run_mm_simulator(ev_screen=True, cities_flag=None, rounds=1):
    """Run the market making simulator with or without EV screen."""
    print()
    print("=" * 72)
    print(f"  PHASE 2a — STEP 2: MARKET MAKING SIMULATOR")
    if ev_screen:
        print(f"  (EV-screened — model advantage filter enabled)")
    else:
        print(f"  (unfiltered baseline — all brackets)")
    print("=" * 72)

    cmd = [
        sys.executable,
        str(ROOT / "scripts" / "research" / "market_making_simulator.py"),
    ]
    if ev_screen:
        cmd.append("--ev-screen")
    if cities_flag:
        cmd.extend(["--cities", cities_flag])
    if rounds > 1:
        cmd.extend(["--rounds", str(rounds)])
    if cities_flag is None and rounds == 1:
        cmd.append("--all")

    result = subprocess.run(cmd, capture_output=False, cwd=str(ROOT))
    return result.returncode


def produce_comparison_report(ev_screen_rounds, unfiltered_rounds=None):
    """Print a structured comparison of EV-screen vs unfiltered (if available)."""
    now = datetime.now(timezone.utc)
    report = {
        "timestamp": now.isoformat(),
        "phase": "Phase 2a — Combined EV + MM Simulator Report",
        "ev_pipeline": {},
        "mm_simulator": {},
        "comparison": {},
    }

    # EV pipeline summary
    total_ev, tradable_ev, by_city_ev = count_ev_opportunities()
    report["ev_pipeline"] = {
        "total_brackets_scanned": total_ev,
        "tradable_opportunities": tradable_ev,
        "by_city": by_city_ev,
    }

    print()
    print("=" * 72)
    print("  PHASE 2a — COMBINED REPORT")
    print(f"  {now.strftime('%Y-%m-%d %H:%M UTC')}")
    print("=" * 72)

    print(f"\n── EV Pipeline ──")
    print(f"  Brackets scanned:     {total_ev}")
    print(f"  Tradable opportunities: {tradable_ev} "
          f"({tradable_ev / total_ev * 100:.1f}% of total)" if total_ev > 0 else "  (no data)")
    if by_city_ev:
        print(f"  By city:")
        for city in sorted(by_city_ev):
            info = by_city_ev[city]
            print(f"    {city:6s}: {info['total']:3d} brackets, "
                  f"{info['tradable']:2d} tradable, "
                  f"avg advantage={info['avg_advantage']:.1%}")

    # Model advantage summary
    if EV_PIPELINE_LATEST.exists():
        try:
            import pandas as pd
            df = pd.read_csv(EV_PIPELINE_LATEST)
            if "p_hit" in df.columns and "midpoint" in df.columns:
                df["advantage"] = (df["p_hit"] - df["midpoint"]).abs()
                over_10pct = (df["advantage"] >= 0.10).sum()
                over_15pct = (df["advantage"] >= 0.15).sum()
                over_20pct = (df["advantage"] >= 0.20).sum()
                mean_adv = df["advantage"].mean()
                max_adv = df["advantage"].max()
                print(f"\n  Model advantage distribution:")
                print(f"    Mean advantage:       {mean_adv:.1%}")
                print(f"    Max advantage:        {max_adv:.1%}")
                print(f"    |adv| >= 10%:         {over_10pct} brackets")
                print(f"    |adv| >= 15%:         {over_15pct} brackets")
                print(f"    |adv| >= 20%:         {over_20pct} brackets")
                report["ev_pipeline"]["advantage_distribution"] = {
                    "mean": round(mean_adv, 4),
                    "max": round(max_adv, 4),
                    "over_10pct": int(over_10pct),
                    "over_15pct": int(over_15pct),
                    "over_20pct": int(over_20pct),
                }
        except Exception:
            pass

    print(f"\n── Market Making Simulator ──")
    report["mm_simulator"]["ev_screen_enabled"] = True
    print(f"  EV screen: ON (threshold = |P(hit) - market| > 15%)")
    if ev_screen_rounds:
        print(f"  EV-screened rounds: {len(ev_screen_rounds)} simulated")

    print(f"\n── Next Steps ──")
    print(f"  1. Review this combined report for Phase 2a baseline")
    print(f"  2. Run `uv run python scripts/research/phase2a_combined_report.py` "
          f"after each EV pipeline refresh")
    print(f"  3. Track: fill rate, adverse selection, rebate-adjusted PnL "
          f"on EV-screened brackets")
    print()

    # Save report
    ts = now.strftime("%Y%m%d_%H%M%S")
    report_path = OUTPUT_DIR / f"phase2a_combined_{ts}.json"
    with open(report_path, "w") as f:
        json.dump(report, f, indent=2, default=str)
    print(f"  Report saved: {report_path}")

    return report


def main():
    import argparse

    parser = argparse.ArgumentParser(
        description="Phase 2a Combined Report — EV Pipeline + Market Making Simulator"
    )
    parser.add_argument(
        "--all", action="store_true",
        help="Scan all 18 KXHIGH + 3 LOWT cities (default: 16 gate cities)"
    )
    parser.add_argument(
        "--rounds", type=int, default=1,
        help="MM simulator rounds (default: 1)"
    )
    parser.add_argument(
        "--cities", type=str, default=None,
        help="Comma-separated city codes (e.g., PHX,LAX,CHI)"
    )
    parser.add_argument(
        "--ev-only", action="store_true",
        help="Only run EV pipeline, skip MM simulator"
    )
    parser.add_argument(
        "--mm-only", action="store_true",
        help="Only run MM simulator, skip EV pipeline"
    )
    parser.add_argument(
        "--report-only", action="store_true",
        help="Only produce comparison report from existing outputs"
    )
    args = parser.parse_args()

    if not args.report_only and not args.mm_only:
        # Step 1: EV Pipeline
        ev_ok = run_ev_pipeline()
        if ev_ok != 0:
            print("  [WARN] EV pipeline exited with code", ev_ok)

    if not args.report_only and not args.ev_only:
        # Step 2: MM Simulator with EV screen
        run_mm_simulator(
            ev_screen=True,
            cities_flag=args.cities,
            rounds=args.rounds,
        )

    # Step 3: Combined report
    produce_comparison_report(
        ev_screen_rounds=[],  # We could parse output files here
        unfiltered_rounds=None,
    )


if __name__ == "__main__":
    main()
