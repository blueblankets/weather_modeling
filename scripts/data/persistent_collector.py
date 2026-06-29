"""
persistent_collector.py
=======================
Slow, rate-limit-safe Kalshi data collector.
Runs at 1.5s+ delays to avoid 429s.
Collects one series per day forward, incrementally.

Each run: processes a batch of ~10 events then exits.
Run this repeatedly to build up the dataset.
"""
import requests, csv, time, os, sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

BASE_URL = "https://api.elections.kalshi.com/trade-api/v2"
OUTPUT = Path(__file__).parent.parent.parent / "data" / "raw"
OUTPUT.mkdir(parents=True, exist_ok=True)
MONTHS = ["JAN","FEB","MAR","APR","MAY","JUN","JUL","AUG","SEP","OCT","NOV","DEC"]
DELAY = 1.5

FIELDS = [
    "event_date","series_ticker","event_ticker","bracket_ticker",
    "strike_type","floor_strike","cap_strike",
    "yes_bid","yes_ask","yes_mid","no_bid","no_ask",
    "actual_temp","result","close_time",
    "open_interest","volume_fp",
]

SERIES_LIST = [
    "KXHIGHLAX", "KXLOWTLAX",
    "KXHIGHNY", "KXLOWTNYC",
    "KXHIGHCHI", "KXLOWTCHI",
    "KXHIGHTSFO", "KXLOWTSFO",
    "KXHIGHTPHX", "KXLOWTPHX",
    "KXHIGHTDC", "KXLOWTDC",
]

def make_ticker(series, dt):
    return f"{series}-{dt.strftime('%y')}{MONTHS[dt.month-1]}{dt.strftime('%d')}"

def api_get(path, params=None):
    for attempt in range(5):
        try:
            r = requests.get(f"{BASE_URL}{path}", params=params, timeout=30)
            if r.status_code == 200: return r.json()
            if r.status_code == 429:
                wait = 5 * (attempt + 1)
                time.sleep(wait)
                continue
            if r.status_code in (400, 404, 500): return None
        except:
            time.sleep(3)
    return None


def collect_batch(series, batch_size=10):
    """Collect up to batch_size events for one series."""
    output_path = OUTPUT / f"{series}_prices.csv"
    
    # Find where we left off
    existing_dates = set()
    if output_path.exists():
        with open(output_path, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                if row.get("event_date"):
                    existing_dates.add(row["event_date"])
    
    # Start from Feb 2025 or continue from last collected date
    start = datetime(2025, 2, 1)
    if existing_dates:
        last_date = max(existing_dates)
        start = datetime.strptime(last_date, "%Y-%m-%d") + timedelta(days=1)
    
    end = datetime.now()
    cur = start
    batch_collected = 0
    
    while cur <= end and batch_collected < batch_size:
        date_str = cur.strftime("%Y-%m-%d")
        if date_str in existing_dates:
            cur += timedelta(days=1)
            continue
        
        ticker = make_ticker(series, cur)
        markets_data = api_get("/markets", {"event_ticker": ticker, "limit": 50})
        
        if not markets_data or not markets_data.get("markets"):
            time.sleep(DELAY)
            cur += timedelta(days=1)
            continue
        
        # Found an event
        actual_temp = None
        close_time_str = ""
        for m in markets_data["markets"]:
            if m.get("expiration_value"):
                try: actual_temp = float(m["expiration_value"])
                except: pass
            if not close_time_str: close_time_str = m.get("close_time", "")
        
        rows = []
        for m in markets_data["markets"]:
            bid_d = m.get("yes_bid_dollars")
            ask_d = m.get("yes_ask_dollars")
            no_bid = m.get("no_bid_dollars")
            no_ask = m.get("no_ask_dollars")
            
            # Safely convert to float (some values come as strings)
            def safe_float(v):
                if v is None: return None
                try: return float(v)
                except: return None
            
            bid_f = safe_float(bid_d)
            ask_f = safe_float(ask_d)
            no_bid_f = safe_float(no_bid)
            no_ask_f = safe_float(no_ask)
            
            mid = (bid_f + ask_f) / 2 if bid_f is not None and ask_f is not None else ""
            
            rows.append({
                "event_date": date_str, "series_ticker": series, "event_ticker": ticker,
                "bracket_ticker": m.get("ticker", ""), "strike_type": m.get("strike_type", ""),
                "floor_strike": str(m.get("floor_strike", "") or ""), "cap_strike": str(m.get("cap_strike", "") or ""),
                "yes_bid": f"{bid_f:.4f}" if bid_f is not None else "", "yes_ask": f"{ask_f:.4f}" if ask_f is not None else "",
                "yes_mid": f"{mid:.4f}" if mid != "" else "", "no_bid": f"{no_bid_f:.4f}" if no_bid_f is not None else "",
                "no_ask": f"{no_ask_f:.4f}" if no_ask_f is not None else "", "actual_temp": str(actual_temp) if actual_temp else "",
                "result": m.get("result", ""), "close_time": close_time_str,
                "open_interest": str(m.get("open_interest_fp", "")), "volume_fp": str(m.get("volume_fp", "")),
            })
        
        file_exists = output_path.exists()
        with open(output_path, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            if not file_exists: w.writeheader()
            w.writerows(rows)
        
        batch_collected += 1
        print(f"[{series}] {date_str}: {len(rows)} brackets (batch: {batch_collected}/{batch_size})", flush=True)
        time.sleep(DELAY)
        
        if batch_collected >= batch_size:
            break
        
        cur += timedelta(days=1)
    
    return batch_collected


if __name__ == "__main__":
    BATCH = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    
    total = 0
    for series in SERIES_LIST:
        n = collect_batch(series, BATCH)
        total += n
    
    print(f"\nCollected {total} events total across {len(SERIES_LIST)} series", flush=True)
