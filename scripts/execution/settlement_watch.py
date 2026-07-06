"""
settlement_watch.py
====================
Lightweight settlement watcher for KXHIGH paper trades.

Runs --settle-only on the automated_signal_executor, retrying
until all open positions are settled. Designed to be called from
a cron job or supervisor loop on July 7+.

Usage:
  python scripts/execution/settlement_watch.py [--interval-min 60]

The script exits with code 0 when all positions are settled,
or code 1 if it gave up (too many retries without progress).
"""

import sys
import time
import json
import subprocess
from pathlib import Path
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent.parent.parent
VENV_PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"
EXECUTOR = ROOT / "scripts" / "execution" / "automated_signal_executor.py"
ORDER_BOOK_PATH = ROOT / "scripts" / "execution" / "paper_trade_log" / "open_orders.json"

DEFAULT_INTERVAL_MIN = 60
MAX_RETRIES = 48  # 48 hours at 60-min intervals
NO_PROGRESS_LIMIT = 6  # fail if no positions settle after this many checks


def count_active_positions():
    """Count open (filled, not settled) positions."""
    if not ORDER_BOOK_PATH.exists():
        return 0
    with open(ORDER_BOOK_PATH) as f:
        data = json.load(f)
    return sum(1 for o in data.get("orders", []) if o.get("status") == "filled")


def run_settle_check():
    """Run the executor's settle-only mode."""
    result = subprocess.run(
        [str(VENV_PYTHON), str(EXECUTOR), "--settle-only"],
        capture_output=True, text=True, timeout=60,
    )
    return result.stdout + result.stderr


def watch(interval_min=DEFAULT_INTERVAL_MIN):
    print(f"Settlement Watch — {datetime.now(timezone.utc).isoformat()}")
    print(f"Interval: {interval_min} min, Max retries: {MAX_RETRIES}")

    initial_count = count_active_positions()
    print(f"Initial open positions: {initial_count}")

    if initial_count == 0:
        print("No open positions. Nothing to settle.")
        return True

    last_count = initial_count
    no_progress_count = 0

    for attempt in range(1, MAX_RETRIES + 1):
        print(f"\n--- Attempt {attempt}/{MAX_RETRIES} ---")
        print(f"Time: {datetime.now(timezone.utc).isoformat()}")

        output = run_settle_check()
        print(output)

        current_count = count_active_positions()
        print(f"Open positions remaining: {current_count}")

        if current_count == 0:
            print("\n✓ All positions settled!")
            return True

        if current_count < last_count:
            no_progress_count = 0
            print(f"Progress: {last_count} -> {current_count} positions remaining")
        else:
            no_progress_count += 1
            print(f"No progress in {no_progress_count} check(s)")

        if no_progress_count >= NO_PROGRESS_LIMIT:
            print(f"\n✗ No progress after {NO_PROGRESS_LIMIT} checks. Giving up.")
            return False

        last_count = current_count

        if attempt < MAX_RETRIES:
            print(f"\nNext check in {interval_min} minutes...")
            time.sleep(interval_min * 60)

    print(f"\n✗ Max retries ({MAX_RETRIES}) reached. Some positions may still be open.")
    return False


def main():
    import argparse
    parser = argparse.ArgumentParser(
        description="Settlement watch — retries settlement until all positions close"
    )
    parser.add_argument("--interval-min", type=int, default=DEFAULT_INTERVAL_MIN,
                        help="Minutes between settlement checks (default: 60)")
    args = parser.parse_args()

    success = watch(interval_min=args.interval_min)
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
