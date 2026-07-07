"""
settlement_watch.py
===================
Watches for settlement of Kalshi weather events and resolves paper trades.

This script polls the Kalshi API to check if events have settled, then:
1. For each open position whose event date has passed, checks settlement status
2. Records the outcome (WIN/LOSS) and realized PnL
3. Updates the paper trading system (trade log + PnL summary)

Settlement timing:
- Kalshi weather events close at 05:00 UTC the day after the event date
- Settlement typically occurs within minutes after close
- Run this script after 05:00 UTC each day for the previous day's events

Usage:
  uv run python scripts/execution/settlement_watch.py
    (single check)
  uv run python scripts/execution/settlement_watch.py --monitor
    (continuous polling until all events settle)
  uv run python scripts/execution/settlement_watch.py --interval-min 10
    (poll every 10 minutes)
  uv run python scripts/execution/settlement_watch.py --check-price
    (show current prices for open positions without settling)

The script delegates to automated_signal_executor.py for the actual
settlement logic (settle_all_open_positions), so the two are consistent.
"""

import argparse
import sys
import time
from datetime import datetime, timezone, date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "execution"))

from automated_signal_executor import (
    settle_all_open_positions, load_open_orders, load_pnl, show_status
)


def check_prices():
    """Show current prices for all open positions without settling or trading."""
    import requests
    
    orders = load_open_orders()
    open_positions = [o for o in orders.get("orders", [])
                      if o.get("status") == "filled"]
    
    if not open_positions:
        print("  No open positions.")
        return
    
    print(f"\n{'='*60}")
    print(f"  CURRENT PRICES FOR OPEN POSITIONS")
    print(f"  {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")
    print(f"{'='*60}")
    
    api_base = "https://api.elections.kalshi.com/trade-api/v2"
    total_value = 0.0
    total_cost = 0.0
    
    for o in sorted(open_positions, key=lambda x: (x["city"], x["event_date"])):
        ticker = o.get("bracket_ticker", "")
        city = o.get("city", "?")
        ev_date = o.get("event_date", "?")
        cost = o.get("fill_price", 0) or 0
        trade_id = o.get("trade_id", "?")
        
        if not ticker:
            print(f"  {city} {ev_date}: No bracket ticker — cost=${cost:.2f}")
            total_cost += cost
            continue
        
        url = f"{api_base}/markets"
        params = {"tickers": ticker, "limit": 1}
        try:
            r = requests.get(url, params=params, timeout=15)
            if r.status_code == 200:
                markets = r.json().get("markets", [])
                if markets:
                    m = markets[0]
                    bid = float(m.get("yes_bid_dollars", "0") or "0")
                    ask = float(m.get("yes_ask_dollars", "0") or "0")
                    midpoint = (bid + ask) / 2
                    current_value = midpoint  # per contract
                    unrealized = current_value - cost
                    total_value += current_value
                    total_cost += cost
                    
                    status = m.get("result", "open")
                    settled = status == "settled"
                    settle_val = m.get("settlement_value")
                    
                    status_str = f"SETTLED({settle_val}F)" if settled else f"{bid:.3f}/{ask:.3f}"
                    print(f"  {city:6s} {ev_date:12s} {status_str:22s} "
                          f"cost=${cost:.3f} → value=${current_value:.3f} "
                          f"({'+' if unrealized >= 0 else ''}${unrealized:.3f})")
                else:
                    print(f"  {city:6s} {ev_date:12s} No market data")
                    total_cost += cost
            else:
                print(f"  {city:6s} {ev_date:12s} API error: {r.status_code}")
                total_cost += cost
        except Exception as e:
            print(f"  {city:6s} {ev_date:12s} Error: {e}")
            total_cost += cost
    
    portfolio_pnl = total_value - total_cost
    print(f"\n  {'─'*50}")
    print(f"  Portfolio: cost=${total_cost:.3f}, value=${total_value:.3f}, "
          f"PnL={'+' if portfolio_pnl >= 0 else ''}${portfolio_pnl:.3f}")


def settle_once():
    """Single settlement check."""
    print(f"\n{'='*60}")
    print(f"  SETTLEMENT WATCH")
    print(f"  {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")
    print(f"{'='*60}")
    
    # Show open positions first
    orders = load_open_orders()
    open_positions = [o for o in orders.get("orders", [])
                      if o.get("status") == "filled"]
    
    if open_positions:
        print(f"\n  Open positions: {len(open_positions)}")
        for o in open_positions:
            ev_ticker = o.get("event_ticker", "?")
            # Parse event date from ticker
            import re
            m = re.search(r'(\d{2})([A-Z]{3})(\d{2})$', ev_ticker)
            ev_date_str = "?"
            if m:
                year = 2000 + int(m.group(1))
                months = {"JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
                          "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12}
                month = months.get(m.group(2).upper(), 1)
                ev_date = date(year, month, int(m.group(3)))
                today = datetime.now(timezone.utc).date()
                settled_by = date(year, month, int(m.group(3)) + 1)
                ready = today >= settled_by
                ev_date_str = ev_date.isoformat()
                print(f"    {o['city']:6s} {ev_date_str:12s} "
                      f"@{o['fill_price']:.3f} "
                      f"{'→ READY TO SETTLE' if ready else '(not yet — settles after 05:00 UTC ' + settled_by.isoformat() + ')'}")
    
    # Run settlement
    print(f"\n  {'─'*50}")
    print(f"  Checking settlement status...")
    settled = settle_all_open_positions()
    if settled == 0:
        print("  No positions settled on this check.")
    
    # Show updated status
    pnl = load_pnl()
    print(f"\n  {'─'*50}")
    print(f"  Portfolio summary:")
    print(f"    Open positions:            {pnl.get('open_positions', 0)}")
    print(f"    Settled:                   {pnl.get('settled_trades', 0)}")
    print(f"    Wins / Losses:             {pnl.get('winning_trades', 0)} / {pnl.get('losing_trades', 0)}")
    print(f"    Total realized PnL:        ${pnl.get('total_realized_pnl', 0):.3f}")
    
    return settled


def monitor_loop(interval_min=30):
    """Continuous polling until all open positions settle, then exit."""
    print(f"\n  Starting settlement monitor (interval={interval_min} min)")
    print(f"  Will check every {interval_min} minutes until all positions settle.")
    print("  Press Ctrl+C to stop.\n")
    
    iteration = 0
    try:
        while True:
            iteration += 1
            print(f"\n{'#'*60}")
            print(f"  # Check {iteration} — {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")
            print(f"{'#'*60}")
            
            settled = settle_once()
            
            # Check if all done
            pnl = load_pnl()
            orders = load_open_orders()
            open_positions = [o for o in orders.get("orders", [])
                              if o.get("status") == "filled"]
            
            if not open_positions:
                print(f"\n  ✓ All positions settled! Total realized PnL: ${pnl.get('total_realized_pnl', 0):.3f}")
                print(f"    Wins: {pnl.get('winning_trades', 0)}, Losses: {pnl.get('losing_trades', 0)}")
                break
            
            print(f"\n  {len(open_positions)} position(s) still open. "
                  f"Next check in {interval_min} minutes...")
            time.sleep(interval_min * 60)
            
    except KeyboardInterrupt:
        print(f"\n  Monitor stopped after {iteration} check(s).")


def main():
    parser = argparse.ArgumentParser(
        description="Settlement watch for Kalshi weather paper trades")
    parser.add_argument("--monitor", action="store_true",
                       help="Continuous polling until all settle")
    parser.add_argument("--interval-min", type=int, default=30,
                       help="Polling interval in minutes (default: 30)")
    parser.add_argument("--check-price", action="store_true",
                       help="Show current prices for open positions")
    args = parser.parse_args()
    
    if args.check_price:
        check_prices()
    elif args.monitor:
        monitor_loop(args.interval_min)
    else:
        settle_once()


if __name__ == "__main__":
    main()
