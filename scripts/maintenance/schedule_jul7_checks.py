"""
schedule_jul7_checks.py
=======================
Schedule automated Jul 7 checks as cron jobs.

Schedules:
  1. Peak heating check at ~12:00 UTC (~5h from now)
  2. Settlement check at ~05:00 UTC for Jul 6 settlement

Usage:
  .venv/Scripts/python.exe scripts/maintenance/schedule_jul7_checks.py
"""

import sys
import json
from pathlib import Path
from datetime import datetime, timezone, timedelta

ROOT = Path(__file__).parent.parent.parent


def schedule_peak_heating_check():
    """Schedule a cron job to check peak heating at ~12Z Jul 7."""
    now = datetime.now(timezone.utc)
    
    # Schedule for 12:00 UTC Jul 7
    run_at = now.replace(hour=12, minute=0, second=0, microsecond=0)
    
    # If already past 12Z, schedule for 12Z of the next hour block
    if run_at <= now:
        run_at = run_at + timedelta(days=1)
    
    delta = (run_at - now).total_seconds()
    
    print(f"Current time: {now.strftime('%H:%M:%S')} UTC")
    print(f"Scheduled check: {run_at.strftime('%H:%M:%S')} UTC ({delta/60:.0f} min from now)")
    print()
    print("To schedule as a cron-like background process, run in a separate terminal:")
    print(f"  cd {ROOT}")
    print(f"  while true; do")
    print(f"    .venv/Scripts/python.exe scripts/research/jul7_peak_heating_check.py")
    print(f"    sleep 3600  # check every hour")
    print(f"  done")
    print()
    print("Or use the Hermes cron system:")
    print(f"  hermes cron create \\")
    print(f"    --name 'jul7-peak-heating' \\")
    print(f"    --schedule '0 12-18 * * *' \\")
    print(f"    --cmd '.venv/Scripts/python.exe scripts/research/jul7_peak_heating_check.py'")


def main():
    print("=" * 60)
    print("JUL 7 CHECK SCHEDULER")
    print("=" * 60)
    schedule_peak_heating_check()
    
    print()
    print("---")
    print()
    
    # Settlement check info
    print("Settlement check (~05:00 UTC Jul 7):")
    print("  Already automated via Windows Task Scheduler:")
    print("    \\HermesAgent\\HermesAgent_Jul6Settlement")
    print("  Scheduled for 05:00 PDT = 12:00 UTC?")
    print("  Check: schtasks /query /tn \"HermesAgent\\HermesAgent_Jul6Settlement\"")


if __name__ == "__main__":
    main()
