"""
historical_collector.py — v2
============================
Collect historical Kalshi weather market data with correct field mapping.

The /historical/markets endpoint returns settled markets with:
  - "result": "yes" | "no" 
  - "expiration_value": temperature string (e.g. "66.00")
  - "close_time": ISO timestamp of market close
  - "yes_bid_dollars", "yes_ask_dollars", "no_bid_dollars", "no_ask_dollars"
  - "floor_strike", "cap_strike" for between brackets
  - "strike_type": "above" | "below" | "between"
  - "ticker": market ticker
"""
import requests, csv, time, sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

BASE_URL = "https://api.elections.kalshi.com/trade-api/v2"
DELAY = 0.5
OUTPUT = Path(__file__).parent.parent.parent / "data" / "raw"
OUTPUT.mkdir(parents=True, exist_ok=True)
MONTHS = ["JAN","FEB","MAR","APR","MAY","JUN","JUL","AUG","SEP","OCT","NOV","DEC"]

FIELDS = [
    "event_date", "series_ticker", "event_ticker", "bracket_ticker",
    "strike_type", "floor_strike", "cap_strike",
    "yes_bid", "yes_ask", "yes_mid",
    "no_bid", "no_ask", "no_mid",
    "expiration_value", "close_time", "result", "status",
    "open_interest_fp", "volume_fp", "last_price_dollars",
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
            if r.status_code == 200:
                return r.json()
            if r.status_code == 429:
                time.sleep(3 * (attempt + 1))
                continue
            if r.status_code in (400, 404, 500):
                return None
        except:
            time.sleep(3)
    return None

def sf(v):
    if v is None: return ""
    try: return float(v)
    except: return v

def collect_series(series):
    output_path = OUTPUT / f"{series}_historical.csv"
    
    # Skip if already fully collected (check last date)
    existing_dates = set()
    if output_path.exists():
        with open(output_path, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                if row.get("event_date"):
                    existing_dates.add(row["event_date"])
        print(f"  {series}: {len(existing_dates)} dates already collected", flush=True)
    
    start = datetime(2025, 2, 1)
    end = datetime.now()
    cur = start
    total = 0
    events = 0
    empty_streak = 0  # consecutive empty dates -> signal to stop early
    
    while cur <= end:
        date_str = cur.strftime("%Y-%m-%d")
        if date_str in existing_dates:
            cur += timedelta(days=1)
            continue
        
        ticker = make_ticker(series, cur)
        
        markets_data = None
        for prefix in ["/historical", ""]:
            data = api_get(f"{prefix}/markets", {"event_ticker": ticker, "limit": 50})
            if data and data.get("markets"):
                markets_data = data["markets"]
                break
        
        if not markets_data:
            empty_streak += 1
            # After 20 consecutive empty dates, assume we've hit the end of available history
            if empty_streak >= 20:
                print(f"  {series}: stopping after {empty_streak} empty dates ({date_str})", flush=True)
                break
            time.sleep(DELAY)
            cur += timedelta(days=1)
            continue
        
        empty_streak = 0
        events += 1
        
        rows = []
        for m in markets_data:
            bid_d = m.get("yes_bid_dollars")
            ask_d = m.get("yes_ask_dollars")
            no_bid_d = m.get("no_bid_dollars")
            no_ask_d = m.get("no_ask_dollars")
            strike = m.get("strike_type", "")
            # Map Kalshi strike_type to our standard types
            if strike == "above": st = "greater"
            elif strike == "below": st = "less"
            elif strike == "between": st = "between"
            else: st = strike
            
            mid_y = (float(sf(bid_d)) + float(sf(ask_d))) / 2 if (b := sf(bid_d)) != "" and (a := sf(ask_d)) != "" else ""
            mid_n = (float(sf(no_bid_d)) + float(sf(no_ask_d))) / 2 if (b := sf(no_bid_d)) != "" and (a := sf(no_ask_d)) != "" else ""
            
            rows.append({
                "event_date": date_str,
                "series_ticker": series,
                "event_ticker": ticker,
                "bracket_ticker": m.get("ticker", ""),
                "strike_type": st,
                "floor_strike": m.get("floor_strike", ""),
                "cap_strike": m.get("cap_strike", ""),
                "yes_bid": f"{float(sf(bid_d)):.4f}" if (b := sf(bid_d)) != "" else "",
                "yes_ask": f"{float(sf(ask_d)):.4f}" if (a := sf(ask_d)) != "" else "",
                "yes_mid": f"{float(mid_y):.4f}" if mid_y != "" else "",
                "no_bid": f"{float(sf(no_bid_d)):.4f}" if (b := sf(no_bid_d)) != "" else "",
                "no_ask": f"{float(sf(no_ask_d)):.4f}" if (a := sf(no_ask_d)) != "" else "",
                "no_mid": f"{float(mid_n):.4f}" if mid_n != "" else "",
                "expiration_value": m.get("expiration_value", ""),
                "close_time": m.get("close_time", ""),
                "result": m.get("result", ""),
                "status": m.get("status", ""),
                "open_interest_fp": m.get("open_interest_fp", ""),
                "volume_fp": m.get("volume_fp", ""),
                "last_price_dollars": m.get("last_price_dollars", ""),
            })
        
        total += len(rows)
        
        file_exists = output_path.exists()
        with open(output_path, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            if not file_exists:
                w.writeheader()
            w.writerows(rows)
        
        if events % 5 == 0 or events == 1:
            print(f"  [{series}] {date_str}: event #{events}, {total} rows total", flush=True)
        
        time.sleep(DELAY)
        cur += timedelta(days=1)
    
    return events, total

if __name__ == "__main__":
    print("=" * 60, flush=True)
    print("HISTORICAL KALSHI DATA COLLECTOR v2", flush=True)
    print("=" * 60, flush=True)
    print(f"Output: {OUTPUT}", flush=True)
    print(f"Fields: {FIELDS}", flush=True)
    print(f"Series: {SERIES_LIST}", flush=True)
    print(f"Delay: {DELAY}s", flush=True)
    print()
    
    grand_e = 0
    grand_r = 0
    
    for series in SERIES_LIST:
        print(f"\n--- {series} ---", flush=True)
        try:
            e, r = collect_series(series)
            print(f"  Done: {e} events, {r} rows", flush=True)
            grand_e += e
            grand_r += r
        except KeyboardInterrupt:
            print(f"\n  Interrupted on {series}", flush=True)
            break
        except Exception as ex:
            print(f"\n  Error on {series}: {ex}", flush=True)
    
    print(f"\n{'=' * 60}", flush=True)
    print(f"Total: {grand_e} events, {grand_r} rows across {len(SERIES_LIST)} series", flush=True)
    print(f"{'=' * 60}", flush=True)
