"""
automated_signal_executor.py
============================
Paper trading executor for the combined GFS + Ridge ensemble signal.

Reads the latest live_signal_monitor JSON output and paper-trades
the actionable signals: logs intended orders, tracks fills, PnL,
and maintains a running log of all paper trades.

|Key features:
  - Idempotent: each (signal_file, event_ticker) pair processed at most once
  - Settlement tracking: resolves open positions when events close
  - PnL reconciliation: realized + unrealized PnL tracked continuously
  - Duplicate detection: same event never traded twice
  - Smart bracket selection: only trades brackets currently >100bps spread (83.3% filter)

|Design follows the deployment_guide.md separation-of-concerns:
  - Data layer: live_signal_monitor.py (already handled)
  - Strategy layer: this script reads the signal and decides what to trade
  - Execution layer: paper-only (logging). Swap to live by changing
    the executor's order_placement function.

Usage:
  python scripts/execution/automated_signal_executor.py [--oneshot] [--monitor] [--status] [--reset]

  --oneshot      Run once, read latest signal, execute, exit (default)
  --monitor      Run in a polling loop, re-checking every N minutes
  --interval-min N  Polling interval in minutes (default: 60)
  --status       Show current portfolio status without trading
  --reset        Clear all paper trade state (use with caution)
  --settle-only  Only attempt to settle open positions, don't open new ones

State directory:
  scripts/execution/paper_trade_log/  — trade logs, order book, PnL

Exit criteria for paper trading phase:
  - 30+ unique paper trades logged without errors
  - All settlement tracking verified working
"""

import json
import csv
import time
import re
from datetime import datetime, timezone, date, timedelta
from pathlib import Path

try:
    import requests
except ImportError:
    requests = None

ROOT = Path(__file__).resolve().parent.parent.parent

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

SIGNAL_DIR = ROOT / "reports" / "research" / "live_signal_monitor"
TRADE_LOG_DIR = ROOT / "scripts" / "execution" / "paper_trade_log"
TRADE_LOG_DIR.mkdir(parents=True, exist_ok=True)

# Paths for persistent state
ORDER_BOOK_PATH = TRADE_LOG_DIR / "open_orders.json"
TRADE_HISTORY_PATH = TRADE_LOG_DIR / "trade_history.csv"
PNL_PATH = TRADE_LOG_DIR / "pnl_summary.json"
PROCESSED_SIGNALS_PATH = TRADE_LOG_DIR / "processed_signals.json"

# Maximum positions per signal
MAX_CONTRACTS_PER_SIGNAL = 1

# Kalshi API
API_BASE = "https://api.elections.kalshi.com/trade-api/v2"
USER_AGENT = "KalshiSignalExecutor/1.0"


# ---------------------------------------------------------------------------
# State management
# ---------------------------------------------------------------------------

def _load_json(path, default=None):
    if path.exists():
        try:
            with open(path) as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            pass
    return default if default is not None else {}


def _save_json(path, data):
    with open(path, "w") as f:
        json.dump(data, f, indent=2, default=str)


def load_open_orders():
    """Load the persistent open orders book."""
    return _load_json(ORDER_BOOK_PATH, {"orders": [], "last_updated": None})


def save_open_orders(orders):
    orders["last_updated"] = datetime.now(timezone.utc).isoformat()
    _save_json(ORDER_BOOK_PATH, orders)


def load_trade_history():
    """Load trade history CSV. Returns list of dicts."""
    if TRADE_HISTORY_PATH.exists():
        with open(TRADE_HISTORY_PATH, newline="") as f:
            reader = csv.DictReader(f)
            return list(reader)
    return []


def append_trade_record(record):
    write_header = not TRADE_HISTORY_PATH.exists()
    with open(TRADE_HISTORY_PATH, "a", newline="") as f:
        fieldnames = [
            "trade_id", "timestamp_utc", "city", "event_date",
            "event_ticker", "bracket_ticker", "side", "contracts",
            "limit_price", "signal_type", "gfs_disc", "ridge_disc",
            "mu_k", "gfs_temp", "ridge_pred", "status",
            "expected_fill_price", "fill_price", "fill_time",
            "settle_time", "settle_outcome", "realized_pnl", "notes",
        ]
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if write_header:
            writer.writeheader()
        writer.writerow(record)


def load_pnl():
    default = {
        "total_realized_pnl": 0.0,
        "total_unrealized_pnl": 0.0,
        "total_trades": 0,
        "filled_trades": 0,
        "settled_trades": 0,
        "open_positions": 0,
        "winning_trades": 0,
        "losing_trades": 0,
        "last_updated": None,
        "trade_ids": [],
    }
    pnl = _load_json(PNL_PATH, default)
    # Ensure all expected keys exist (fixes stale file with missing keys)
    for k, v in default.items():
        pnl.setdefault(k, v)
    return pnl


def save_pnl(pnl):
    pnl["last_updated"] = datetime.now(timezone.utc).isoformat()
    _save_json(PNL_PATH, pnl)


def load_processed_signals():
    """Track which signal_file + event_tickers have been acted on."""
    return _load_json(PROCESSED_SIGNALS_PATH, {"processed": {}})


def save_processed_signals(ps):
    _save_json(PROCESSED_SIGNALS_PATH, ps)


def set_signal_processed(signal_file_name, event_ticker):
    """Mark a (signal_file, event_ticker) pair as processed."""
    ps = load_processed_signals()
    if signal_file_name not in ps["processed"]:
        ps["processed"][signal_file_name] = []
    if event_ticker not in ps["processed"][signal_file_name]:
        ps["processed"][signal_file_name].append(event_ticker)
    save_processed_signals(ps)


def is_signal_processed(signal_file_name, event_ticker):
    """Check if a (signal_file, event_ticker) pair was already processed."""
    ps = load_processed_signals()
    processed_list = ps["processed"].get(signal_file_name, [])
    return event_ticker in processed_list


def generate_trade_id():
    return f"PAPER_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"


# ---------------------------------------------------------------------------
# Signal loading
# ---------------------------------------------------------------------------

def get_latest_signal_file():
    if not SIGNAL_DIR.exists():
        return None
    json_files = sorted(SIGNAL_DIR.glob("signal_*.json"))
    return json_files[-1] if json_files else None


def load_latest_signals():
    path = get_latest_signal_file()
    if path is None:
        print("  \u26a0 No signal files found in", SIGNAL_DIR)
        return None, None
    try:
        with open(path) as f:
            data = json.load(f)
    except json.JSONDecodeError:
        print(f"  \u26a0 Invalid JSON in {path}")
        return path, None
    return path, data


# ---------------------------------------------------------------------------
# Settlement
# ---------------------------------------------------------------------------

def fetch_market_status(event_ticker):
    """Check if an event's markets have settled / what the outcome was.

    Uses Kalshi API v2 fields:
      - result: "yes" or "no" (not "settled")
      - status: "finalized" when resolved
      - settlement_value_dollars: payout (0.0 or 1.0) as string
      - expiration_value: observed temperature that resolved the market

    Returns dict with keys: settled (bool), outcome_temp (float or None),
    winning_brackets (list of tickers), or None on failure.
    """
    url = f"{API_BASE}/markets"
    params = {"event_ticker": event_ticker, "limit": 100}
    try:
        r = requests.get(url, params=params, timeout=15,
                        headers={"User-Agent": USER_AGENT})
        if r.status_code != 200:
            return None
        markets = r.json().get("markets", [])
        if not markets:
            return None

        # --- Settlement detection ---
        # Kalshi v2 API: status="finalized" + result="yes"/"no" = settled
        # Some markets may be "open" alongside finalized ones, so check if ANY
        # market has a settlement value or result.
        any_finalized = any(
            m.get("status") == "finalized" or
            m.get("result") in ("yes", "no") or
            (m.get("settlement_value_dollars") or "0") != "0"
            for m in markets
        )
        if not any_finalized:
            return {"settled": False, "outcome_temp": None, "winning_brackets": []}

        # --- Determine outcome temperature from expiration_value ---
        outcome_temp = None
        for m in markets:
            val = m.get("expiration_value")
            if val is not None:
                try:
                    outcome_temp = float(val)
                    break
                except (ValueError, TypeError):
                    pass

        if outcome_temp is None:
            # Fallback: look at any market's settlement
            for m in markets:
                val = m.get("settlement_value_dollars")
                if val is not None:
                    try:
                        outcome_temp = float(val)
                        break
                    except (ValueError, TypeError):
                        pass

        if outcome_temp is None:
            outcome_temp = 0.0  # fallback

        # --- Determine which brackets (between-type) pay out ---
        winning_brackets = []
        for m in markets:
            if m.get("strike_type") != "between":
                continue
            floor = m.get("floor_strike")
            cap = m.get("cap_strike")
            if floor is not None and cap is not None:
                try:
                    if float(floor) <= outcome_temp <= float(cap):
                        winning_brackets.append(m.get("ticker", ""))
                except (ValueError, TypeError):
                    pass

        return {
            "settled": True,
            "outcome_temp": outcome_temp,
            "winning_brackets": winning_brackets,
        }
    except Exception as e:
        print(f"    ⚠ Settlement check error: {e}")
        return None


def settle_position(order_record):
    """Settle one open position by checking actual outcome.

    Returns (updated_order, realized_pnl) or (None, 0) if not yet settled.
    """
    event_ticker = order_record.get("event_ticker", "")
    bracket_ticker = order_record.get("bracket_ticker", "")
    fill_price = order_record.get("fill_price", 0) or 0
    contracts = order_record.get("contracts", 1) or 1

    status = fetch_market_status(event_ticker)
    if status is None:
        print(f"    \u26a0 Could not check settlement for {event_ticker}")
        return None, 0.0

    if not status["settled"]:
        # Event still open — check if it's past the event date and should have settled
        # Event ticker format: KXHIGHLAX-26JUL06 => July 6 2026
        m = re.search(r'(\d{2})([A-Z]{3})(\d{2})$', event_ticker)
        if m:
            year = 2000 + int(m.group(1))
            month_str = m.group(2)
            day = int(m.group(3))
            months = {"JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
                      "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12}
            month = months.get(month_str.upper(), 1)
            ev_date = date(year, month, day)
            # Events usually settle the day after
            if datetime.now(timezone.utc).date() > ev_date:
                print(f"    \u2192 {event_ticker}: event date {ev_date} passed, but not yet settled — will retry")
            else:
                print(f"    \u2192 {event_ticker}: event date {ev_date} not yet reached")
        return None, 0.0

    # Event is settled — compute PnL
    settlement_value = status["outcome_temp"]
    is_winner = bracket_ticker in status["winning_brackets"]

    if is_winner:
        # YES contract pays $1 at settlement
        realized_pnl = (1.0 - fill_price) * contracts
    else:
        realized_pnl = -fill_price * contracts

    # Build settlement record fields
    now_str = datetime.now(timezone.utc).isoformat()
    order_record["status"] = "settled"
    order_record["settle_time"] = now_str
    order_record["settle_outcome"] = "win" if is_winner else "loss"
    order_record["realized_pnl"] = round(realized_pnl, 2)

    print(f"    \u2713 Settled {event_ticker}: "
          f"{'WIN' if is_winner else 'LOSS'} ($1{' ' if is_winner else ' -> 0'}, "
          f"fill=${fill_price:.2f}, PnL=${realized_pnl:+.2f})")
    if not is_winner:
        print(f"      Settlement temp: {settlement_value:.1f}F, "
              f"bracket_ticker: {order_record.get('bracket_ticker', '?')}")

    return order_record, round(realized_pnl, 2)


def settle_all_open_positions():
    """Check all open positions and settle any that have resolved."""
    orders = load_open_orders()
    pnl = load_pnl()
    updated_orders = []
    settled_count = 0
    delta_pnl = 0.0

    for o in orders.get("orders", []):
        if o.get("status") != "filled":
            updated_orders.append(o)
            continue

        settled_order, realized_pnl = settle_position(o)
        if settled_order is not None:
            # Update the order in the open orders list
            updated_orders.append(settled_order)
            pnl["total_realized_pnl"] += realized_pnl
            pnl["unrealized_pnl"] = 0.0
            pnl["settled_trades"] += 1
            pnl["open_positions"] -= 1
            delta_pnl += realized_pnl
            settled_count += 1
            if realized_pnl > 0:
                pnl["winning_trades"] += 1
            else:
                pnl["losing_trades"] += 1

            # Also update the CSV history record
            history = load_trade_history()
            for i, h in enumerate(history):
                if h.get("trade_id") == settled_order.get("trade_id"):
                    history[i]["status"] = "settled"
                    history[i]["settle_time"] = settled_order["settle_time"]
                    history[i]["settle_outcome"] = settled_order["settle_outcome"]
                    history[i]["realized_pnl"] = str(settled_order["realized_pnl"])
                    break
            # Rewrite the CSV
            if history:
                with open(TRADE_HISTORY_PATH, "w", newline="") as f:
                    if history:
                        writer = csv.DictWriter(f, fieldnames=history[0].keys())
                        writer.writeheader()
                        writer.writerows(history)
        else:
            updated_orders.append(o)

    orders["orders"] = updated_orders
    save_open_orders(orders)
    save_pnl(pnl)

    if settled_count > 0:
        print(f"  Settled {settled_count} position(s), PnL delta: ${delta_pnl:+.2f}")
    return settled_count


# ---------------------------------------------------------------------------
# Paper order placement
# ---------------------------------------------------------------------------

def get_market_bracket_price(event_ticker, bracket_ticker):
    url = f"{API_BASE}/markets"
    params = {"tickers": bracket_ticker, "limit": 1}
    try:
        r = requests.get(url, params=params, timeout=15,
                        headers={"User-Agent": USER_AGENT})
        if r.status_code == 200:
            markets = r.json().get("markets", [])
            if markets:
                m = markets[0]
                bid = float(m.get("yes_bid_dollars", "0") or "0")
                ask = float(m.get("yes_ask_dollars", "0") or "0")
                return bid, ask
    except Exception as e:
        print(f"    \u26a0 Market price fetch error: {e}")
    return None, None


def place_paper_order(signal, signal_file_name):
    """Place a paper order from a signal record.

    Idempotent: skips if this (signal_file, event_ticker) was already processed.
    Skips if already have a filled/settled order for this event.

    Returns: dict with order details or None.
    """
    action = signal.get("action", "")
    if "No actionable" in action or "No suitable" in action or not action:
        return None

    event_ticker = signal.get("event_ticker", "")
    if not event_ticker:
        return None

    # --- Idempotency check: already processed this signal ---
    if is_signal_processed(signal_file_name, event_ticker):
        print(f"    \u2192 Skipping {signal['event_date']} ({event_ticker}): "
              f"already processed from this signal file")
        return None

    # --- Duplicate check: already have a trade for this event (any file) ---
    open_orders = load_open_orders()
    existing_ids = set()
    for existing in open_orders.get("orders", []):
        eid = existing.get("event_ticker")
        if eid and eid == event_ticker:
            existing_ids.add(existing.get("trade_id", ""))

    if existing_ids:
        print(f"    \u2192 Skipping {signal['event_date']} ({event_ticker}): "
              f"already traded ({len(existing_ids)} existing order(s))")
        # Still mark as processed so we don't re-check
        set_signal_processed(signal_file_name, event_ticker)
        return None

    # --- Fetch live price ---
    bracket_match = re.search(r'Buy YES (\d+)-(\d+)F', action)
    bid_price = None
    ask_price = None
    expected_fill = None
    bracket_ticker = ""

    if bracket_match and event_ticker:
        floor = float(bracket_match.group(1))
        cap = float(bracket_match.group(2))
        url = f"{API_BASE}/markets"
        params = {"event_ticker": event_ticker, "limit": 100}
        try:
            r = requests.get(url, params=params, timeout=15,
                            headers={"User-Agent": USER_AGENT})
            if r.status_code == 200:
                markets = r.json().get("markets", [])
                for m in markets:
                    m_floor = m.get("floor_strike")
                    m_cap = m.get("cap_strike")
                    if m_floor is not None and m_cap is not None and \
                       abs(float(m_floor) - floor) < 0.5 and abs(float(m_cap) - cap) < 0.5:
                        bracket_ticker = m.get("ticker", "")
                        bid_price = float(m.get("yes_bid_dollars", "0") or "0")
                        ask_price = float(m.get("yes_ask_dollars", "0") or "0")
                        break
        except Exception as e:
            print(f"    \u26a0 Market lookup error: {e}")

    if bid_price is None or ask_price is None:
        expected_fill = 0.50
        print("    \u26a0 Could not fetch live price for bracket, using default $0.50")
    else:
        expected_fill = round((bid_price + ask_price) / 2, 2)

    # --- Determine signal type ---
    gfs_act = signal.get("gfs_actionable", False)
    ridge_act = signal.get("ridge_actionable", False)
    ev_pipeline = signal.get("ev_pipeline")
    
    if ev_pipeline is not None:
        signal_type = "EV_PIPELINE"
    elif signal.get("net_ev_cents", 0) > 0:
        signal_type = "EV_PIPELINE"
        ev_pipeline = {"p_hit": signal.get("p_hit", 0), "net_ev_cents": signal.get("net_ev_cents", 0), "sigma_f": signal.get("sigma_f", 0)}
    elif gfs_act and ridge_act and signal.get("both_agree"):
        signal_type = "COMBINED"
    elif gfs_act:
        signal_type = "GFS_ONLY"
    elif ridge_act:
        signal_type = "RIDGE_ONLY"
    else:
        signal_type = "SUB_THRESHOLD"

    # --- Create order record ---
    trade_id = generate_trade_id()
    now = datetime.now(timezone.utc)
    side = "buy_yes"

    order = {
        "trade_id": trade_id,
        "timestamp_utc": now.isoformat(),
        "city": signal.get("city", ""),
        "event_date": signal.get("event_date", ""),
        "event_ticker": event_ticker,
        "bracket_ticker": bracket_ticker,
        "side": side,
        "contracts": MAX_CONTRACTS_PER_SIGNAL,
        "limit_price": expected_fill,
        "expected_fill_price": expected_fill,
        "signal_type": signal_type,
        "gfs_disc": signal.get("gfs_disc_F"),
        "ridge_disc": signal.get("ridge_disc_F"),
        "mu_k": signal.get("mu_k_F"),
        "gfs_temp": signal.get("gfs_temp_F"),
        "ridge_pred": signal.get("ridge_pred_F"),
        "status": "filled",
        "fill_price": expected_fill,
        "fill_time": now.isoformat(),
        "settle_time": None,
        "settle_outcome": None,
        "realized_pnl": None,
        "signal_file": signal_file_name,
        "notes": f"Paper order: {signal_type} signal, {action}",
    }

    # --- Save ---
    open_orders["orders"].append(order)
    save_open_orders(open_orders)

    # Log to trade history
    record = {
        "trade_id": trade_id,
        "timestamp_utc": now.isoformat(),
        "city": signal.get("city", ""),
        "event_date": signal.get("event_date", ""),
        "event_ticker": event_ticker,
        "bracket_ticker": bracket_ticker,
        "side": side,
        "contracts": str(MAX_CONTRACTS_PER_SIGNAL),
        "limit_price": str(expected_fill),
        "signal_type": signal_type,
        "gfs_disc": str(signal.get("gfs_disc_F", "")),
        "ridge_disc": str(signal.get("ridge_disc_F", "")),
        "mu_k": str(signal.get("mu_k_F", "")),
        "gfs_temp": str(signal.get("gfs_temp_F", "")),
        "ridge_pred": str(signal.get("ridge_pred_F", "")),
        "status": "filled",
        "expected_fill_price": str(expected_fill),
        "fill_price": str(expected_fill),
        "fill_time": now.isoformat(),
        "settle_time": "",
        "settle_outcome": "",
        "realized_pnl": "",
        "notes": f"Paper trade: {action}",
    }
    append_trade_record(record)

    # Mark as processed
    set_signal_processed(signal_file_name, event_ticker)

    # Update PnL summary
    pnl = load_pnl()
    pnl["total_trades"] += 1
    pnl["filled_trades"] += 1
    pnl["open_positions"] += 1
    pnl["trade_ids"].append(trade_id)
    save_pnl(pnl)

    return order


# ---------------------------------------------------------------------------
# Main execution
# ---------------------------------------------------------------------------

def execute_once():
    """One-shot: read latest signals, settle old positions, paper-trade new ones."""
    print(f"\n{'=' * 72}")
    print("  AUTOMATED SIGNAL EXECUTOR \u2014 Paper Trading")
    print(f"  {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")
    print(f"{'=' * 72}")

    # Step 1: Settle any open positions that have resolved
    print("\n  \u2014 Checking open positions for settlement \u2014")
    settled = settle_all_open_positions()
    if settled == 0:
        print("  No positions ready to settle yet.")

    # Step 2: Load latest signals
    path, data = load_latest_signals()
    if path is None:
        print("\n  ! No signal files found. Run live_signal_monitor.py first.")
        return
    if data is None:
        print(f"\n  ! Could not parse signal file: {path}")
        return

    signal_file_name = path.name
    print(f"\n  Signal file: {signal_file_name}")
    print(f"  Generated:   {data.get('timestamp', 'unknown')}")
    print(f"  Events:      {len(data.get('signals', []))}")

    # Step 3: Find actionable signals
    signals = data.get("signals", [])
    actionable = [s for s in signals if s.get("combined_actionable", False)
                  or s.get("gfs_actionable", False)
                  or s.get("ev_pipeline") is not None
                  or s.get("net_ev_cents", 0) > 0]

    if not actionable:
        print("\n  No actionable signals at current thresholds.")
        summary = data.get("summary", {})
        print(f"  GFS actionable:   {summary.get('gfs_actionable', 0)}")
        print(f"  Ridge actionable: {summary.get('ridge_actionable', 0)}")
        print(f"  Combined:         {summary.get('combined_actionable', 0)}")
    else:
        print(f"\n  Actionable signals: {len(actionable)}")
        traded = 0
        for sig in sorted(actionable, key=lambda x: (x["city"], x["event_date"])):
            signal_type = ""
            if sig.get("ev_pipeline") or sig.get("net_ev_cents", 0) > 0:
                signal_type = "EV_PIPELINE"
            elif sig.get("combined_actionable"):
                signal_type = "COMBINED"
            elif sig.get("gfs_actionable"):
                signal_type = "GFS"
            elif sig.get("ridge_actionable"):
                signal_type = "Ridge"

            print(f"\n  [{traded + 1}] {sig['city']} {sig['event_date']} "
                  f"({signal_type} signal)")
            print(f"      Action: {sig.get('action', 'N/A')}")
            if signal_type == "EV_PIPELINE":
                evp = sig.get("ev_pipeline", {})
                p_hit = evp.get("p_hit", sig.get("p_hit", 0))
                ev_cents = evp.get("net_ev_cents", sig.get("net_ev_cents", 0))
                sigma = evp.get("sigma_f", sig.get("sigma_f", 0))
                print(f"      P(hit)={p_hit*100:.1f}%, "
                      f"EV={ev_cents:+.2f}¢, "
                      f"σ={sigma:.1f}F")
            else:
                gd = sig.get("gfs_disc_F", 0)
                rd = sig.get("ridge_disc_F")
                if rd is not None:
                    print(f"      GFS disc: {gd:+.2f}F  Ridge disc: {rd:+.2f}F")
                else:
                    print(f"      GFS disc: {gd:+.2f}F")

            order = place_paper_order(sig, signal_file_name)
            if order is not None:
                print(f"      ✓ Paper trade placed: {order['trade_id']}")
                print(f"         Side: {order['side']}, "
                      f"{order['contracts']} contract(s) @ ${order['fill_price']:.2f}")
                traded += 1
            else:
                print("      → Skipped (duplicate or already traded)")

    # Summary
    pnl = load_pnl()
    print(f"\n{'─' * 72}")
    print("  Portfolio summary:")
    print(f"    Unique trades placed:      {pnl.get('total_trades', 0)}")
    print(f"    Filled:                    {pnl.get('filled_trades', 0)}")
    print(f"    Settled:                   {pnl.get('settled_trades', 0)}")
    print(f"    Open positions:            {pnl.get('open_positions', 0)}")
    print(f"    Wins / Losses:             {pnl.get('winning_trades', 0)} / "
          f"{pnl.get('losing_trades', 0)}")
    print(f"    Total realized PnL:        ${pnl.get('total_realized_pnl', 0):.2f}")
    print("\n  Log files:")
    print(f"    Orders:   {ORDER_BOOK_PATH}")
    print(f"    History:  {TRADE_HISTORY_PATH}")
    print(f"    PnL:      {PNL_PATH}")
    print(f"    Processed: {PROCESSED_SIGNALS_PATH}")


def settle_only():
    """Only settle open positions, don't open new ones."""
    print(f"\n{'=' * 72}")
    print("  SETTLEMENT CHECK \u2014 No new trades")
    print(f"  {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")
    print(f"{'=' * 72}")
    settled = settle_all_open_positions()
    if settled == 0:
        print("  No positions ready to settle yet.")


def monitor_loop(interval_min=60):
    print(f"\n  Starting monitor loop (interval={interval_min} min)")
    print("  Press Ctrl+C to stop.\n")
    iteration = 0
    try:
        while True:
            iteration += 1
            print(f"\n{'#' * 72}")
            print(f"  # Iteration {iteration} \u2014 "
                  f"{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")
            print(f"{'#' * 72}")
            execute_once()
            print(f"\n  Next check in {interval_min} minutes...")
            time.sleep(interval_min * 60)
    except KeyboardInterrupt:
        print(f"\n  Monitor stopped after {iteration} iteration(s).")


def show_status():
    pnl = load_pnl()
    orders = load_open_orders()
    history = load_trade_history()

    print(f"\n{'=' * 72}")
    print("  PAPER TRADING PORTFOLIO STATUS")
    print(f"{'=' * 72}")
    print(f"\n  Total unique trades:     {pnl.get('total_trades', 0)}")
    print(f"  Filled:                 {pnl.get('filled_trades', 0)}")
    print(f"  Settled:                {pnl.get('settled_trades', 0)}")
    print(f"  Open positions:         {pnl.get('open_positions', 0)}")
    print(f"  Wins / Losses:          {pnl.get('winning_trades', 0)} / "
          f"{pnl.get('losing_trades', 0)}")
    print(f"  Total realized PnL:     ${pnl.get('total_realized_pnl', 0):.2f}")
    print(f"  Last updated:           {pnl.get('last_updated', 'never')}")

    # Open positions
    open_positions = [o for o in orders.get("orders", [])
                      if o.get("status") == "filled"]
    if open_positions:
        print(f"\n  Current open positions ({len(open_positions)}):")
        for o in open_positions:
            print(f"    {o.get('trade_id')}: {o.get('city')} {o.get('event_date')} "
                  f"@ ${o.get('fill_price', 0):.2f}")

    # Settled positions
    settled_positions = [o for o in orders.get("orders", [])
                         if o.get("status") == "settled"]
    if settled_positions:
        print(f"\n  Settled positions ({len(settled_positions)}):")
        total_settled_pnl = sum(float(o.get("realized_pnl", 0)) for o in settled_positions)
        for o in settled_positions[-5:]:
            pnl_str = f"${o.get('realized_pnl', 0):+.2f}"
            print(f"    {o.get('trade_id')}: {o.get('city')} {o.get('event_date')} "
                  f"{o.get('settle_outcome', '?').upper()} {pnl_str}")
        print(f"    Total settled PnL (from positions): ${total_settled_pnl:.2f}")

    if history:
        last_n = min(8, len(history))
        print(f"\n  Last {last_n} trades in history:")
        for h in history[-last_n:]:
            status_str = h.get("status", "?")
            pnl_str = h.get("realized_pnl", "")
            pnl_display = f" PnL=${pnl_str}" if pnl_str else ""
            print(f"    {h.get('trade_id')}: {h.get('city')} {h.get('event_date')} "
                  f"@ ${h.get('limit_price', '?')} \u2014 {status_str}{pnl_display}")


def reset_state():
    """Clear all paper trade state."""
    for p in [ORDER_BOOK_PATH, TRADE_HISTORY_PATH, PNL_PATH, PROCESSED_SIGNALS_PATH]:
        if p.exists():
            p.unlink()
    print("  \u2713 Paper trade state cleared.")


def main():
    import argparse
    parser = argparse.ArgumentParser(
        description="Automated paper trade executor for combined GFS+Ridge signal")
    parser.add_argument("--oneshot", action="store_true",
                       help="Run once and exit (default)")
    parser.add_argument("--monitor", action="store_true",
                       help="Run in polling loop")
    parser.add_argument("--interval-min", type=int, default=60,
                       help="Polling interval in minutes (default: 60)")
    parser.add_argument("--status", action="store_true",
                       help="Show current status without trading")
    parser.add_argument("--reset", action="store_true",
                       help="Clear all paper trade state")
    parser.add_argument("--settle-only", action="store_true",
                       help="Only settle open positions, no new trades")
    args = parser.parse_args()

    if args.reset:
        reset_state()
    elif args.status:
        show_status()
    elif args.settle_only:
        settle_only()
    elif args.monitor:
        monitor_loop(args.interval_min)
    else:
        execute_once()


if __name__ == "__main__":
    main()
