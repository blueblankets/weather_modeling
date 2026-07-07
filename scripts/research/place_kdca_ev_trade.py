import json
from pathlib import Path
import requests

ROOT = Path("E:/Projects/kalshi_weather_agent_loops")
TRADE_LOG_DIR = ROOT / "scripts" / "execution" / "paper_trade_log"

# Load open orders
orders_path = TRADE_LOG_DIR / "open_orders.json"
with open(orders_path) as f:
    orders = json.load(f)

# Check if we already have a KDCA July 7 trade
for o in orders["orders"]:
    if o.get("event_ticker") == "KXHIGHTDC-26JUL07":
        print(f"Already have a KDCA July 7 trade: {o['trade_id']}")
        exit()

# Load PnL
pnl_path = TRADE_LOG_DIR / "pnl_summary.json"
with open(pnl_path) as f:
    pnl = json.load(f)

# Check current price
url = "https://api.elections.kalshi.com/trade-api/v2/markets"
params = {"event_ticker": "KXHIGHTDC-26JUL07", "limit": 100}
r = requests.get(url, params=params, timeout=15)
markets = r.json().get("markets", [])
bracket_ticker = ""
midpoint = 0.115
for m in markets:
    if m.get("strike_type") == "between" and m.get("floor_strike") == 87 and m.get("cap_strike") == 88:
        bracket_ticker = m.get("ticker", "")
        bid = float(m.get("yes_bid_dollars", "0") or "0")
        ask = float(m.get("yes_ask_dollars", "0") or "0")
        midpoint = round((bid + ask) / 2, 3)
        print(f"KDCA 87-88F: bid={bid}, ask={ask}, midpoint={midpoint}")
        break

if not bracket_ticker:
    print("ERROR: Could not find bracket ticker for KDCA 87-88F")
    exit()

# Create trade
from datetime import datetime, timezone
now = datetime.now(timezone.utc)
trade_id = f"EV_PAPER_{now.strftime('%Y%m%d_%H%M%S_%f')}"

order = {
    "trade_id": trade_id,
    "timestamp_utc": now.isoformat(),
    "city": "KDCA",
    "event_date": "2026-07-07",
    "event_ticker": "KXHIGHTDC-26JUL07",
    "bracket_ticker": bracket_ticker,
    "side": "buy_yes",
    "contracts": 1,
    "limit_price": midpoint,
    "expected_fill_price": midpoint,
    "signal_type": "EV_PIPELINE",
    "gfs_disc": None,
    "ridge_disc": None,
    "mu_k": None,
    "gfs_temp": None,
    "ridge_pred": 87.5,
    "ev_p_hit": 0.242,
    "ev_net_cents": 12.64,
    "ev_sigma_f": 1.6,
    "status": "filled",
    "fill_price": midpoint,
    "fill_time": now.isoformat(),
    "settle_time": None,
    "settle_outcome": None,
    "realized_pnl": None,
    "signal_file": "signal_ev_live_scan",
    "notes": f"EV Pipeline signal: Buy YES 87-88F, P(hit)=24.2%, EV=+12.64¢"
}

orders["orders"].append(order)
orders["last_updated"] = now.isoformat()

with open(orders_path, "w") as f:
    json.dump(orders, f, indent=2, default=str)

# Update PnL
pnl["total_trades"] += 1
pnl["filled_trades"] += 1
pnl["open_positions"] += 1
pnl["trade_ids"].append(trade_id)
pnl["last_updated"] = now.isoformat()
with open(pnl_path, "w") as f:
    json.dump(pnl, f, indent=2, default=str)

# Also log to trade history CSV
import csv
history_path = TRADE_LOG_DIR / "trade_history.csv"
write_header = not history_path.exists()
with open(history_path, "a", newline="") as f:
    fieldnames = [
        "trade_id", "timestamp_utc", "city", "event_date",
        "event_ticker", "bracket_ticker", "side", "contracts",
        "limit_price", "signal_type", "gfs_disc", "ridge_disc",
        "mu_k", "gfs_temp", "ridge_pred", "status",
        "expected_fill_price", "notes"
    ]
    writer = csv.DictWriter(f, fieldnames=fieldnames)
    if write_header:
        writer.writeheader()
    writer.writerow({
        "trade_id": trade_id,
        "timestamp_utc": now.isoformat(),
        "city": "KDCA",
        "event_date": "2026-07-07",
        "event_ticker": "KXHIGHTDC-26JUL07",
        "bracket_ticker": bracket_ticker,
        "side": "buy_yes",
        "contracts": "1",
        "limit_price": str(midpoint),
        "signal_type": "EV_PIPELINE",
        "gfs_disc": "",
        "ridge_disc": "",
        "mu_k": "",
        "gfs_temp": "",
        "ridge_pred": "87.5",
        "status": "filled",
        "expected_fill_price": str(midpoint),
        "notes": f"EV Pipeline trade: Buy YES 87-88F, P(hit)=24.2%, EV=+12.64¢"
    })

print(f"✓ Trade placed: {trade_id}")
print(f"  KDCA 87-88F @ ${midpoint}")
print(f"  Open positions: {pnl['open_positions']}")
